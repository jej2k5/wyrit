"""Edit unresolved TOML and apply validated configuration to the live host."""

from hashlib import sha256
import json
import os
import re
from pathlib import Path
import tempfile
import tomllib
from threading import Lock

from ..capture import contains_credential
from ..credentials import CloudCredentialError
from ..app_tools import app_inventories, app_server_rows
from ..host_config import ConfigError, _ENV_NAME, load_config, validate_config
from ..mcp_adapter import _contains_secret
from .credential_page import CredentialPage
from .mcpxy import MCPxyPage


def _literal(value):
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False).replace(chr(127), r"\u007f")
    if isinstance(value, list):
        return "[" + ", ".join(map(_literal, value)) + "]"
    if type(value) in (bool, int, float):
        return json.dumps(value)
    raise ConfigError("TOML values must be strings, numbers, booleans, lists or tables.")


def _key(value):
    return value if re.fullmatch(r"[A-Za-z0-9_-]+", value) else _literal(value)


def _toml(data, *, omit_empty=True):
    blocks = []

    def table(path, values):
        lines = []
        children = []
        headers = len(path) == 3 and path[0] == "servers" and path[2] == "headers"
        for key, value in values.items():
            if not isinstance(value, dict):
                lines.append(f"{_key(key)} = {_literal(value)}")
            elif headers:
                fields = ", ".join(f"{_key(k)} = {_literal(v)}" for k, v in value.items())
                inline = f"{{ {fields} }}" if fields else "{}"
                lines.append(f"{_key(key)} = {inline}")
            elif value or not omit_empty or path == ("servers",):
                children.append(((*path, key), value))
        if lines or (path and not omit_empty) or (len(path) == 2 and path[0] == "servers"):
            if path:
                lines.insert(0, "[" + ".".join(map(_key, path)) + "]")
            blocks.append("\n".join(lines))
        for child, value in children:
            table(child, value)

    table((), data)
    return ("\n\n".join(blocks) + ("\n" if blocks else "")).encode()


def _stage(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".wyrit-", delete=False) as stream:
        staged = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            staged.unlink()
            raise
    return staged


class Configuration:
    def __init__(self, path, host, change_token, *, demo=False):
        self.path = Path(path).resolve()
        self.host = host
        self.demo = demo
        self.lock = Lock()
        self.secrets = {change_token}
        self.credentials = CredentialPage(self)
        self.mcpxy = MCPxyPage(self)

    def _read(self):
        content = self.path.read_bytes()
        try:
            data = tomllib.loads(content.decode())
        except ValueError:
            raise ConfigError("Fix invalid TOML in the configuration file.") from None
        self._remember_secrets(data)
        return content, data

    def _remember_secrets(self, data):
        servers = data.get("servers")
        if not isinstance(servers, dict):
            return
        for server in servers.values():
            headers = server.get("headers") if isinstance(server, dict) else None
            if not isinstance(headers, dict):
                continue
            for reference in headers.values():
                env = reference.get("env") if isinstance(reference, dict) else None
                value = os.environ.get(env) if isinstance(env, str) else None
                if value:
                    self.secrets.add(value)

    def app_servers(self, config):
        if self.demo:
            return [{"name": "harbor-calendar", "source": "Claude Code", "transport": "stdio", "health": "not_used",
                     "reason": None, "tools": [], "exposed": 0, "credentials_in_app": False}]
        return app_server_rows(config, app_inventories(self.path, config))

    def state(self):
        content, data = self._read()
        config = load_config(self.path, resolve_environment=False)
        inventory = self.host.inventory()
        _, credentials = self.credentials.rows(self.credentials.context())
        write_policy = {cap.id: not denied for cap, denied in self.host.catalog(None)
                        if cap.classification == "write"}
        servers = []
        for server in config.servers:
            settings = data["servers"][server.name]
            health, tools = inventory.get(server.name, (None, ()))
            definitions = {cap.adapter_metadata["tool_name"]: cap for cap in tools}
            names = sorted(definitions.keys() | set(server.expose or ()) | set(server.exclude))
            servers.append({
                "name": server.name,
                "settings": settings,
                "health": health.status if health else ("pending" if server.enabled else "disabled"),
                "reason": health.reason if health else None,
                "credentials": [{"store": row["store"], "state": row["state"], "name": row["name"]}
                                for row in credentials if any(use["server"] == server.name for use in row["uses"])],
                "write_tools": sum(cap.id in write_policy for cap in tools),
                "headers": {name: bool(os.environ.get(ref["env"])) if "env" in ref else None
                            for name, ref in settings.get("headers", {}).items()},
                "tools": [
                    dict(definitions[name].to_dict() if name in definitions else {},
                         name=name, can_write=name in definitions and write_policy.get(definitions[name].id, False),
                         exposed=name not in server.exclude
                         and (server.expose is None or name in server.expose))
                    for name in names
                ],
            })
        app_servers = self.app_servers(config)
        for server in app_servers:
            settings = config.app_tools_policy.get(server["name"], {})
            for tool in server["tools"]:
                tool["marked_read"] = settings.get(tool["name"], {}).get("classification") == "read"
        used = {(server["name"], tool["name"]) for server in app_servers for tool in server["tools"]}
        return {
            "servers": servers,
            "app_servers": app_servers,
            "unused_app_policy": [
                {"server": name, "tool": tool, "classification": settings["classification"]}
                for name, tools in config.app_tools_policy.items() for tool, settings in tools.items()
                if "classification" in settings and (name, tool) not in used
            ],
            "limits": config.budgets().report(),
            "overrides": config.limits,
            "revision": sha256(content).hexdigest(),
        }

    def apply(self, request, *, before_save=None):
        original, data = self._read()
        action = request.get("action")
        if action == "header_status":
            env = request.get("env")
            if not isinstance(env, str) or not _ENV_NAME.fullmatch(env):
                raise ConfigError("Enter a valid environment variable name.")
            return {"present": bool(os.environ.get(env))}
        if action == "reload":
            self.host.reload(self.path)
            return {"message": "Configuration reloaded."}
        revision = request.get("revision")
        if revision is not None and revision != sha256(original).hexdigest():
            raise ConfigError("The file changed since this page loaded. Reload the file and reopen the editor.")
        name = request.get("name")
        servers = data.setdefault("servers", {})
        if not isinstance(servers, dict):
            raise ConfigError("Fix the servers table in the configuration file.")
        if action == "app_tools_read":
            config = load_config(self.path, resolve_environment=False)
            rows = self.app_servers(config)
            source = request.get("source")
            eligible = {tool["name"] for row in rows if row["name"] == name and row["source"] == source
                        for tool in row["tools"] if not tool.get("destructive")}
            tools = request.get("tools")
            if (not isinstance(tools, list) or not tools
                    or any(not isinstance(tool, str) or tool not in eligible for tool in tools)):
                raise ConfigError("Select app tools that can be marked read-only.")
            app = data.setdefault("app_tools", {}).setdefault("policy", {})
            policies = app.setdefault(name, {}).setdefault("tools", {})
            for tool in tools:
                policies.setdefault(tool, {})["classification"] = "read"
        elif action == "limits":
            if name is None:
                data["limits"] = request.get("limits")
            else:
                self._server(servers, name)["limits"] = request.get("limits")
        elif action in {"save", "test"}:
            if not isinstance(name, str) or not name.strip():
                raise ConfigError("Enter a server name.")
            previous = request.get("previous")
            if name in servers and previous != name:
                raise ConfigError("A server with that name already exists.")
            if previous is not None and previous != name:
                self._server(servers, previous)
                del servers[previous]
            servers[name] = request.get("settings")
        elif action == "move_credential" and before_save is not None:
            server = self._server(servers, name)
            header = request["header"]
            previous = server.get("headers", {}).get(header, {})
            if "env" not in previous:
                raise ConfigError("Select a server header using an environment variable.")
            replacement = {"secret": request["secret"], "store": request["store"]}
            if "prefix" in previous:
                replacement["prefix"] = previous["prefix"]
            server["headers"][header] = replacement
        else:
            server = self._server(servers, name)
            self._edit_server(action, request, name, servers, server)

        self._remember_secrets(data)
        secrets = self.secrets | self.host._secrets
        if contains_credential(data) or _contains_secret(data, secrets) or _contains_secret(original.decode(), secrets):
            raise ConfigError("Remove literal credentials and use credential or environment references.")
        if action == "test":
            server = self._server(servers, name)
            if server.get("enabled") is False:
                server["enabled"] = True
        candidate = _stage(self.path, _toml(data, omit_empty=False))
        try:
            config = load_config(candidate)
            validate_config(config)
            if action == "test":
                server = next(server for server in config.servers if server.name == name)
                try:
                    tools = self.host.test_connection(server, config.secrets, config.credentials)
                except CloudCredentialError as error:
                    raise ConfigError(str(error)) from None
                except Exception:
                    raise ConfigError("Connection test failed. Check the transport, credentials and exposed tool names.") from None
                return {"message": f"Connection succeeded. Discovered {len(tools)} tools."}

            if self.path.read_bytes() != original:
                raise ConfigError("The file changed during the edit. Refresh and try again.")
            saved = _toml(data)
            canonical = _stage(self.path, saved)
            try:
                os.replace(canonical, candidate)
            finally:
                canonical.unlink(missing_ok=True)
            backup = self.path.with_name(self.path.name + ".bak")
            staged_backup = _stage(self.path, original)
            try:
                if before_save is not None:
                    before_save()
                if self.path.read_bytes() != original:
                    raise ConfigError("The file changed during the edit. Refresh and try again.")
                os.replace(staged_backup, backup)
                os.replace(candidate, self.path)
            finally:
                staged_backup.unlink(missing_ok=True)
            try:
                self.host.reload(config)
                self.mcpxy.pairing_changed(tomllib.loads(original.decode()), data)
            except Exception:
                rollback = _stage(self.path, original)
                try:
                    os.replace(rollback, self.path)
                finally:
                    rollback.unlink(missing_ok=True)
                self.host.reload(self.path)
                raise
            return {"message": "Configuration saved.", "revision": sha256(saved).hexdigest()}
        finally:
            candidate.unlink(missing_ok=True)

    @staticmethod
    def _server(servers, name):
        if not isinstance(name, str) or not isinstance(servers.get(name), dict):
            raise ConfigError("Select an existing server.")
        return servers[name]

    def _edit_server(self, action, request, name, servers, server):
        if action == "remove":
            del servers[name]
        elif action == "enabled":
            server["enabled"] = request.get("enabled")
        elif action == "policy":
            self._set_write_policy(server, request.get("tool"), request.get("deny_writes"))
        elif action == "write_policies":
            changes = request.get("changes")
            if (not isinstance(changes, list) or not changes
                    or any(not isinstance(change, dict) or "deny_writes" not in change
                           or (change.get("tool") is not None and not isinstance(change["tool"], str))
                           or (change["deny_writes"] is not None and type(change["deny_writes"]) is not bool)
                           for change in changes)):
                raise ConfigError("Select valid write settings.")
            if len({change.get("tool") for change in changes}) != len(changes):
                raise ConfigError("Set writes once per tool or server.")
            for change in changes:
                tool, denied = change.get("tool"), change["deny_writes"]
                if tool is None and denied is None:
                    server.pop("deny_writes", None)
                else:
                    self._set_write_policy(server, tool, denied)
        elif action == "exposure":
            tool, exposed = request.get("tool"), request.get("exposed")
            if not isinstance(tool, str) or type(exposed) is not bool:
                raise ConfigError("Select a capability and whether to expose it.")
            current = server["expose"]
            excluded = set(server.get("exclude", []))
            if exposed:
                excluded.discard(tool)
                if current != "all":
                    server["expose"] = sorted(set(current) | {tool})
            else:
                excluded.add(tool)
            if excluded:
                server["exclude"] = sorted(excluded)
            else:
                server.pop("exclude", None)
        else:
            raise ConfigError("Choose a supported configuration action.")

    @staticmethod
    def _set_write_policy(server, tool, denied):
        if tool is None:
            server["deny_writes"] = denied
        elif isinstance(tool, str):
            if denied is None:
                policies = server.get("capabilities", {})
                policy = policies.get(tool)
                if policy is not None:
                    policy.pop("deny_writes", None)
                    if not policy:
                        del policies[tool]
            else:
                server.setdefault("capabilities", {}).setdefault(tool, {})["deny_writes"] = denied
        else:
            raise ConfigError("Select a tool.")
