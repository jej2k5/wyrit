"""Pair and verify a downstream MCP server from the console."""

from dataclasses import asdict, replace
from hashlib import sha256
import json
import re
import time
from urllib.parse import urlsplit
from uuid import uuid4

from ..capabilities import RunAuthorization
from ..capture import contains_credential
from ..configured_host import configured_host
from ..host_config import ConfigError, _valid_url, load_config
from ..ledger import append_record, open_ledger, read_ledger
from ..mcp_adapter import _contains_secret
from ..runtime import run_javascript


SERVER = "mcpxy-pairing"
SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
STEPS = ("Discovery", "Read through Wyrit", "Downstream write denial", "Guest isolation")


def _pairing(data):
    server = data.get("servers", {}).get(SERVER, {})
    if not isinstance(server, dict) or server.get("transport") != "http":
        return None
    url = server.get("url")
    headers = server.get("headers", {})
    ref = headers.get("Authorization") if isinstance(headers, dict) else None
    if not isinstance(url, str) or not isinstance(ref, dict):
        return None
    base, _, upstream = url.rpartition("/mcp/")
    stores = data.get("credentials", {}).get("stores", {})
    store = ref.get("store")
    if not (SLUG.fullmatch(upstream) and isinstance(store, str) and isinstance(stores, dict)
            and store in stores and isinstance(ref.get("secret"), str)):
        return None
    fingerprint = sha256(json.dumps([server, stores[store]], sort_keys=True).encode()).hexdigest()
    return {"base_url": base, "url": url, "upstream": upstream,
            "store": store, "secret": ref["secret"], "fingerprint": fingerprint}


class MCPxyPage:
    def __init__(self, configuration):
        self.configuration = configuration
        path = configuration.path
        self.reports = path.with_name(path.name + ".mcpxy.jsonl")

    def _history(self, pairing):
        latest, passed = None, False
        for report in read_ledger(self.reports):
            if report.get("type") == "pairing_changed":
                passed = False
                continue
            latest = report
            if pairing and report["fingerprint"] == pairing["fingerprint"]:
                passed |= all(step["status"] == "pass" for step in report["steps"])
        return latest, passed

    def needs_check(self):
        _, data = self.configuration._read()
        pairing = _pairing(data)
        return pairing is not None and not self._history(pairing)[1]

    def state(self):
        content, data = self.configuration._read()
        pairing = _pairing(data)
        latest, passed = self._history(pairing)
        health, tools = self.configuration.host.inventory().get(SERVER, (None, ()))
        return {
            "pairing": pairing, "revision": sha256(content).hexdigest(),
            "stores": sorted(data.get("credentials", {}).get("stores", {})),
            "health": health.status if pairing and health else "pending",
            "tools": [{"name": tool.adapter_metadata["tool_name"],
                       "classification": tool.classification, "input_schema": tool.input_schema} for tool in tools] if pairing else [],
            "latest": latest, "passed": passed,
        }

    def apply(self, request):
        content, data = self.configuration._read()
        revision = sha256(content).hexdigest()
        if request.get("revision") != revision:
            raise ConfigError("The configuration changed. Refresh the MCPxy page.")
        if request.get("action") == "pair":
            return self._save_pairing(request, data, revision)
        if request.get("action") == "check":
            pairing = _pairing(data)
            if not pairing:
                raise ConfigError("Save an MCPxy pairing first.")
            if request.get("confirm") is not True:
                raise ConfigError("Confirm that the write check is safe to dispatch once.")
            config = load_config(self.configuration.path, test_server=SERVER)
            if sha256(self.configuration.path.read_bytes()).hexdigest() != revision:
                raise ConfigError("The configuration changed. Refresh the MCPxy page.")
            check = LiveCheck(config, pairing, self.configuration.secrets | self.configuration.host._secrets)
            with open_ledger(self.reports) as fd:
                report = check.run(request)
                if contains_credential(report) or _contains_secret(report, check.secrets):
                    raise ConfigError("Sensitive data was detected in pairing metadata. Review the pairing.")
                append_record(fd, report)
            return {"report": report}
        raise ConfigError("Choose pairing or a live check.")

    def _save_pairing(self, request, data, revision):
        base, slug = request.get("base_url"), request.get("upstream")
        if not _valid_url(base) or urlsplit(base).scheme != "https" or "?" in base:
            raise ConfigError("Enter an HTTPS base URL without a query, fragment or user information.")
        if not isinstance(slug, str) or not SLUG.fullmatch(slug):
            raise ConfigError("Enter an upstream slug using letters, digits, underscores or hyphens.")
        stores = data.get("credentials", {}).get("stores", {})
        store, secret = request.get("store"), request.get("secret")
        if not isinstance(store, str) or store not in stores:
            raise ConfigError("Choose a configured credential store.")
        existing = SERVER in data.get("servers", {})
        if existing and _pairing(data) is None:
            raise ConfigError("The reserved MCPxy server entry is already in use. Review it on Servers.")
        settings = {
            "namespace": SERVER, "transport": "http", "expose": "all", "deny_writes": True,
            "url": base.rstrip("/") + "/mcp/" + slug,
            "headers": {"Authorization": {"secret": secret, "store": store, "prefix": "Bearer "}},
        }
        return self.configuration.apply({
            "action": "save", "revision": revision, "name": SERVER,
            "previous": SERVER if existing else None, "settings": settings,
        })

    def pairing_changed(self, before, after):
        if _pairing(before) != _pairing(after):
            with open_ledger(self.reports) as fd:
                append_record(fd, {"type": "pairing_changed"})


class LiveCheck:
    def __init__(self, config, pairing, secrets):
        self.config = replace(config, worklets_path=None)
        self.server = next(server for server in config.servers if server.name == SERVER)
        self.secrets = secrets
        self.observed = []
        self.report = {
            "time": time.time(), "url": pairing["url"], "upstream": pairing["upstream"],
            "fingerprint": pairing["fingerprint"], "run_ids": {}, "steps": [],
        }

    def step(self, status, evidence):
        steps = self.report["steps"]
        steps.append({"name": STEPS[len(steps)], "status": status, "evidence": evidence})

    def execute(self, kind, source, host=None, capability=None):
        dispatch, budgets, path = None, self.config.budgets(), self.config.ledger_path
        if host is not None:
            ids, dispatch, budgets, path = host.bind_run(include_settings=True)
            if capability not in ids:
                return None
            self.secrets.update(host._secrets)
        run_id = uuid4().hex
        self.report["run_ids"][kind] = run_id
        result = run_javascript(
            source, run_id=run_id, dispatch=dispatch, budgets=budgets, ledger_path=path,
            authorization=RunAuthorization(run_id, [capability] if capability else []),
            tracks_send=True, local_echo=False, context_id="console-mcpxy",
        )
        if host is not None:
            self.secrets.update(host._secrets)
        self.observed.append(asdict(result))
        return result

    def select(self, discovered, choice, classification):
        if choice is None:
            self.step("skipped", "No tool selected.")
            return None
        tool = discovered.get(choice["tool"])
        if tool is None:
            self.step("fail", "The selected tool is missing from MCP discovery.")
        elif tool.classification != classification:
            self.step("fail", f"The selected tool is classified as {tool.classification}.")
        elif contains_credential(choice["args"]) or _contains_secret(choice["args"], self.secrets):
            self.step("fail", "Tool arguments contain sensitive data.")
        else:
            return tool
        return None

    def probe(self, host, tool, args):
        kind = tool.classification
        catalog = host.catalog({tool.id})
        if not catalog or catalog[0][0].classification != kind:
            self.step("fail", "The selected tool is unavailable or its classification changed.")
            return
        if _contains_secret(args, self.secrets | host._secrets):
            self.step("fail", "Tool arguments contain sensitive data.")
            return
        call = "await tools.call(" + json.dumps(tool.id) + ", JSON.parse(" + json.dumps(
            json.dumps(args, allow_nan=False),
        ) + "))"
        source = "return " + call + ";"
        if kind == "write":
            source = (
                "try { " + call + "; } catch (error) { "
                "return error.code === 'DENIED' && error.reason === 'WRITE_POLICY'; } return false;"
            )
        result = self.execute(kind, source, host, tool.id)
        if result is None:
            self.step("fail", "The tool became unavailable before execution.")
            return
        if result.ledger_error or result.status != "SUCCESS":
            self.step("fail", "Wyrit could not complete or record the guest run. Inspect the run for details.")
            return
        action, = result.actions if len(result.actions) == 1 else (None,)
        if kind == "read" and action and action.status == "SUCCEEDED":
            self.step("pass", "Wyrit recorded a successful read and the guest returned its result.")
        elif kind == "write" and result.value is True and action and action.status == "DENIED":
            self.step("pass", "Wyrit recorded a dispatched DENIED / WRITE_POLICY response.")
        elif kind == "write":
            self.step("fail", "Wyrit did not confirm a downstream WRITE_POLICY denial. Inspect the run before retrying.")
        else:
            self.step("fail", "The selected read did not return a successful result.")

    def run(self, request):
        read, write = (request.get(name) for name in ("read", "write"))
        for choice in (read, write):
            if choice is not None and (not isinstance(choice, dict)
                    or not isinstance(choice.get("tool"), str)
                    or not isinstance(choice.get("args"), dict)):
                raise ConfigError("Select a tool and provide its arguments as a JSON object.")
            if choice is not None:
                json.dumps(choice["args"], allow_nan=False)
        # Keep the temporary policy in a private host used by this check alone.
        discovery = replace(self.server, expose=None, exclude=(), deny_writes=True,
                            capabilities={name: {"classification": policy["classification"]}
                                          for name, policy in self.server.capabilities.items()
                                          if "classification" in policy})
        with configured_host(replace(self.config, servers=(discovery,))) as host:
            health, tools = host.inventory().get(SERVER, (None, ()))
            self.secrets.update(host._secrets)
            discovered = {tool.adapter_metadata["tool_name"]: tool for tool in tools}
            self.observed.extend(tool.to_dict() for tool in tools)
            connected = health is not None and health.status == "connected"
            if connected:
                self.step("pass", f"MCP discovery returned {len(tools)} tools.")
                selected = self.select(discovered, read, "read")
                if selected:
                    self.probe(host, selected, read["args"])
            else:
                reason = ("MCP discovery failed. Check the endpoint and credential store."
                          if discovery.enabled else "Enable the paired server before checking discovery.")
                self.step("fail", reason)
                self.step("skipped", "MCP discovery did not succeed.")

        if connected:
            selected = self.select(discovered, write, "write")
            if selected:
                name = write["tool"]
                temporary = replace(discovery, expose=(name,),
                                    capabilities={name: {"deny_writes": False,
                                                         **discovery.capabilities.get(name, {})}})
                with configured_host(replace(self.config, servers=(temporary,))) as host:
                    self.probe(host, selected, write["args"])
        else:
            self.step("skipped", "MCP discovery did not succeed.")

        guest = self.execute("guest", "return typeof process;")
        run_ids = set(self.report["run_ids"].values())
        recorded = {row["run_id"]: row for row in read_ledger(self.config.ledger_path)
                    if row.get("run_id") in run_ids}
        isolated = (connected and guest.status == "SUCCESS" and guest.value == "undefined"
                    and run_ids == recorded.keys()
                    and not _contains_secret(json.loads(json.dumps([self.observed, recorded])), self.secrets))
        self.step("pass" if isolated else "fail", "Passed" if isolated else "Failed")
        return self.report
