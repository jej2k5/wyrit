"""Credential management in the trusted console host."""

from collections import defaultdict
from hashlib import sha256
import os
import re
from time import monotonic, time

from ..capture import contains_credential
from ..configured_host import _private_transport
from ..credentials import DESKTOP_TYPES, REMOTE_TYPES, fingerprint, valid_name
from ..host_config import ConfigError, load_config


MANAGED = {
    "aws": "AWS Secrets Manager", "gcp": "Google Secret Manager", "azure": "Azure Key Vault",
    "vault": "HashiCorp Vault", "1password": "1Password", "env": "the host environment",
    "file": "the configured credential directory", "systemd": "the systemd service credentials",
}


class CredentialPage:
    def __init__(self, configuration):
        self.configuration = configuration
        self.credentials = None
        self.tests = {}
        self.observed = {}
        self.probes = {}
        self.written = set()

    def close(self):
        if self.credentials is not None:
            self.credentials.close_remote_stores()

    def context(self):
        content, data = self.configuration._read()
        config = load_config(self.configuration.path, resolve_environment=False)
        if self.credentials != config.credentials:
            self.close()
            self.credentials = config.credentials
            self.probes.clear()
            self.tests.clear()
            self.observed.clear()
            self.written.clear()
        aliases = {alias for alias, _ in self.credentials.stores} | {self.credentials.default}
        references = defaultdict(list)
        for server, settings in data.get("servers", {}).items():
            for header, ref in settings.get("headers", {}).items():
                if "env" in ref:
                    key = None, ref["env"], None
                else:
                    alias, _ = self.credentials.selection(ref.get("store"))
                    aliases.add(alias)
                    key = alias, ref["secret"], ref.get("field")
                references[key].append((server, header))
        return sha256(content).hexdigest(), data, references, aliases

    @_private_transport()
    def probe(self, alias, *, fresh=False):
        now = monotonic()
        cached = self.probes.get(alias)
        if not fresh and cached and now - cached[0] < 15:
            return cached[1]
        _, kind = self.credentials.selection(alias)
        try:
            store = self.credentials.open(alias)
            available, reason = store.available()
        except Exception:
            store, available, reason = None, False, None
        if kind in {"aws", "gcp", "azure"} and reason and "pip install" in reason:
            reason = f"{kind.upper()} extra not installed"
        row = {"alias": alias, "type": kind or "auto", "writable": kind in DESKTOP_TYPES,
               "available": available, "reason": None if available else reason or "Store is unavailable.",
               "managed": MANAGED.get(kind)}
        self.probes[alias] = now, (row, store)
        return row, store

    @_private_transport()
    def observe(self, key, store, kind):
        _, name, field = key
        digest, updated = None, None
        try:
            if kind in REMOTE_TYPES:
                value = store.get(name, field)
                if value:
                    digest = fingerprint(value)
            else:
                item = store.metadata(name)
                if item:
                    digest = item.fingerprint
                    updated = item.updated.isoformat() if item.updated else None
        except Exception:
            pass
        self.observed[key] = digest, updated
        return digest, updated

    @staticmethod
    def env_identity(name):
        value = os.environ.get(name)
        return sha256(value.encode(errors="surrogateescape")).digest() if value else None

    @staticmethod
    def signature(data, uses, identity):
        return identity, [(server, header, data["servers"][server]) for server, header in uses]

    def rows(self, context, *, detail=False):
        _, data, references, aliases = context
        keys = dict(references)
        stores = {alias: self.probe(alias) for alias in sorted(aliases)} if detail else {}
        if detail:
            for alias, (row, store) in stores.items():
                if row["available"] and row["writable"]:
                    try:
                        names = store.names() or ()
                    except Exception:
                        names = ()
                    for name in names:
                        if valid_name(name) and not contains_credential(name):
                            keys.setdefault((alias, name, None), [])
            for key in sorted(self.written):
                keys.setdefault(key, [])
        rows = []
        for key, uses in keys.items():
            alias, name, field = key
            present, digest, updated = None, None, None
            if alias is None:
                present = name in os.environ
                identity = self.env_identity(name)
                available = identity is not None
            else:
                row, store = stores.get(alias) or self.probe(alias)
                available = row["available"]
                observed = self.observed.get(key)
                if available and (detail or row["type"] not in REMOTE_TYPES):
                    observed = self.observe(key, store, row["type"])
                if observed is not None:
                    digest, updated = observed
                    available = available and digest is not None
                identity = digest, updated
            tested = self.tests.get(key)
            result = tested[1] if tested else None
            current = tested and tested[0] == self.signature(data, uses, identity)
            state = "Unavailable" if not available else result["result"] if current else "Never tested"
            rows.append({"store": alias, "name": name, "field": field, "present": present,
                         "fingerprint": digest, "updated": updated, "state": state, "test": result,
                         "uses": [{"server": server, "header": header} for server, header in uses]})
        return [row for row, _ in stores.values()], rows

    def state(self):
        context = self.context()
        stores, rows = self.rows(context, detail=True)
        return {"stores": stores, "credentials": rows, "revision": context[0]}

    def test(self, key, data, uses, store=None, kind=None):
        alias, name, _ = key
        identity = self.env_identity(name) if alias is None else self.observe(key, store, kind)
        failed = identity is None if alias is None else identity[0] is None
        if failed and not uses:
            raise ConfigError("Select an existing credential.")
        if not failed:
            for server in dict.fromkeys(server for server, _ in uses):
                try:
                    config = load_config(self.configuration.path, test_server=server)
                    target = next(item for item in config.servers if item.name == server)
                    self.configuration.host.test_connection(target, config.secrets, config.credentials)
                except Exception:
                    failed = True
        result = "Failed" if failed else "Passed"
        self.tests[key] = self.signature(data, uses, identity), {"result": result, "time": time()}
        return {"message": "Credential test " + result.lower() + "."}

    @_private_transport()
    def apply(self, request):
        revision, data, references, aliases = self.context()
        action = request.get("action")
        if action not in ("add", "rotate", "remove", "move", "test", "reload"):
            raise ConfigError("Choose a supported credential action.")
        if request.get("revision") != revision:
            raise ConfigError("The configuration changed. Refresh the credentials page.")
        alias, name, field = (request.get(key) for key in ("store", "name", "field"))
        if action == "test" and alias is None:
            key = None, name, None
            if not valid_name(name) or key not in references:
                raise ConfigError("Select a referenced environment variable.")
            return self.test(key, data, references[key])
        if not valid_name(alias) or alias not in aliases:
            raise ConfigError("Select a configured credential store.")
        row, store = self.probe(alias, fresh=True)
        kind = row["type"]
        if action in ("add", "rotate", "remove", "move") and (
            not row["writable"] or store is not None and not store.writable
        ):
            raise ConfigError("This credential store is read-only.")
        if action == "reload":
            if kind in REMOTE_TYPES and store is not None:
                store.clear()
            self.configuration.host.reload(self.configuration.path, refresh_credentials={alias})
            self.observed = {key: item for key, item in self.observed.items() if key[0] != alias}
            return {"message": "Credential store reloaded."}
        if not valid_name(name) or contains_credential(name) or (field is not None and not valid_name(field)):
            raise ConfigError("Enter a valid credential name.")
        key = alias, name, field
        if action == "test":
            if key not in references and not row["writable"]:
                raise ConfigError("Select a referenced credential.")
            return self.test(key, data, references.get(key, []), store if row["available"] else None, kind)
        if field is not None:
            raise ConfigError("Select a writable credential without a field.")
        if action == "remove":
            users = {server for (other, secret, _), uses in references.items()
                     if other is not None and self.credentials.selection(other)[1] == kind and secret == name
                     for server, _ in uses}
            users.update(self.configuration.host.credential_users(kind, name))
            if users:
                raise ConfigError("Change these servers before removing the credential: " + ", ".join(sorted(users)))
        if not row["available"]:
            raise ConfigError("The credential store is unavailable.")
        if action == "remove":
            try:
                store.delete(name)
            except Exception:
                raise ConfigError("Credential removal failed. Refresh the page to check the store.") from None
            self.invalidate(kind, name, removed=True)
            self.written = {item for item in self.written
                            if item[1] != name or self.credentials.selection(item[0])[1] != kind}
            return {"message": "Credential removed."}
        return self.write(request, revision, data, key, store, kind)

    def write(self, request, revision, data, key, store, kind):
        alias, name, _ = key
        action = request["action"]
        prefix = ""
        if action == "move":
            server, header = request.get("server"), request.get("header")
            if not isinstance(server, str) or not isinstance(header, str):
                raise ConfigError("Select a server and environment header.")
            ref = data.get("servers", {}).get(server, {}).get("headers", {}).get(header, {})
            value = os.environ.get(ref["env"]) if "env" in ref else None
            prefix = ref.get("prefix", "")
        else:
            value = request.get("value")
        if (not isinstance(value, str) or not re.fullmatch(r"[ -~]+", value)
                or value != value.rstrip() or value in alias or value in name
                or action == "move" and (prefix + value).startswith(" ")):
            raise ConfigError("Enter a credential suitable for an HTTP header.")
        try:
            exists = store.get(name) is not None
        except Exception:
            raise ConfigError("Credential lookup failed.") from None
        if exists != (action == "rotate"):
            raise ConfigError("Credential already exists." if exists else "Credential does not exist.")

        written = False

        def write_value():
            nonlocal written
            try:
                store.set(name, value)
            except Exception:
                raise ConfigError("Credential write failed. Refresh the page to check the store.") from None
            written = True
            self.invalidate(kind, name)
            self.written.add(key)

        if action == "move":
            try:
                self.configuration.apply({"action": "move_credential", "name": server, "header": header,
                                          "store": alias, "secret": name, "revision": revision},
                                         before_save=write_value)
            except Exception:
                if written:
                    raise ConfigError("Credential saved to the store. Check the configuration before retrying.") from None
                raise
            _, data, references, _ = self.context()
            result = self.test(key, data, references[key], store, kind)
            return {"message": "Credential moved. " + result["message"]}
        write_value()
        if action == "rotate":
            aliases = {alias for alias, config in self.credentials.stores if config.type == kind}
            if self.credentials.selection("auto")[1] == kind:
                aliases.add("auto")
            try:
                self.configuration.host.reload(self.configuration.path, refresh_credentials=aliases,
                                               refresh_name=name)
            except Exception:
                raise ConfigError("Credential rotated. Reload the configuration to refresh live connections.") from None
        return {"message": "Credential saved.", "fingerprint": fingerprint(value)}

    def invalidate(self, kind, name, *, removed=False):
        for key in self.observed.keys() | self.tests.keys():
            if key[0] is not None and key[1] == name and self.credentials.selection(key[0])[1] == kind:
                self.observed.pop(key, None)
                previous = self.tests.pop(key, None)
                if previous and not removed:
                    self.tests[key] = None, previous[1]
