"""Serve the real console with a temporary, offline host and fictional state."""

from contextlib import contextmanager
from dataclasses import replace
import json
import os
from pathlib import Path
import signal
from tempfile import TemporaryDirectory
import time
from uuid import uuid4
import webbrowser

from .capabilities import Capability, RunAuthorization
from .capture import CaptureStore, RunCapture
from .configured_host import ConfiguredHost, _Server
from .console.__main__ import ConsoleServer
from .host_config import ConfigError, load_config
from .invocation import CallError, InvocationProtocol
from .ledger import append_record, open_ledger
from .recordings import Recordings, draft
from .worklets import Worklets


CONFIG = """ledger_path = "runs.jsonl"
worklets_path = "worklets"

[credentials]
default = "demo"

[credentials.stores.demo]
type = "file"
path = "references"

[servers.harbor-tickets]
namespace = "tickets"
transport = "http"
url = "https://harbor-tickets.invalid/mcp"
expose = "all"

[servers.harbor-tickets.headers]
Authorization = { secret = "harbor-reference" }

[servers.cedar-crm]
namespace = "crm"
transport = "http"
url = "https://cedar-crm.invalid/mcp"
expose = "all"
deny_writes = false
"""

SCHEMA = {"type": "object", "properties": {}, "additionalProperties": False}
TICKET_QUERY = {"queue": "Harbor support"}
TICKET_QUERY_SCHEMA = {
    "type": "object", "properties": {"queue": {"type": "string"}}, "additionalProperties": False,
}
TOOLS = {
    "tickets": (
        ("list-open", "List open Harbor Tickets", "read", {"tickets": ["HBR-17", "HBR-24"]}),
        ("close-ticket", "Close a Harbor ticket", "write", {"closed": "HBR-17"}),
        ("fetch-archive", "Fetch the Harbor ticket archive", "read", None),
    ),
    "crm": (
        ("list-accounts", "List Cedar CRM accounts", "read", {"accounts": ["Juniper Studio"]}),
        ("add-note", "Add a Cedar CRM note", "write", {"note": "Follow up with Juniper Studio"}),
    ),
}


class FictionalServer:
    def __init__(self, config):
        self.config = config
        self.results = {f"{config.namespace}.{name}": result
                        for name, _, _, result in TOOLS[config.namespace]}
        self.capabilities = tuple(
            Capability(f"{config.namespace}.{name}", description,
                       TICKET_QUERY_SCHEMA if name == "list-open" else SCHEMA, True,
                       {"tool_name": name}, classification=kind)
            for name, description, kind, _ in TOOLS[config.namespace]
        )
        self.discovered = self.capabilities

    def dispatch(self, capability_id, args, *, deadline, admit):
        capability = next(tool for tool in self.capabilities if tool.id == capability_id)
        tool = capability.adapter_metadata["tool_name"]
        denied = self.config.capabilities.get(tool, {}).get("deny_writes", self.config.deny_writes)
        if capability.classification == "write" and denied:
            raise CallError("DENIED", dispatched=False, audit_reason="WRITE_POLICY")
        if args != {} and (capability_id != "tickets.list-open" or args != TICKET_QUERY):
            raise CallError("INVALID_ARGUMENTS", dispatched=False)
        if time.monotonic() >= deadline:
            raise CallError("DISPATCH_UNAVAILABLE", dispatched=False)
        admit()
        result = self.results[capability_id]
        if result is None:
            raise CallError("TOOL_ERROR")
        return result


class DemoHost(ConfiguredHost):
    def __init__(self, path):
        super().__init__(None)
        config = load_config(path, resolve_environment=False)
        self._ledger_path = config.ledger_path
        self._worklets = Worklets(config.worklets_path, scanner=self.scan, check_schema=self.check_schema)
        self.scripts = {}
        for server in config.servers:
            slot = _Server(server, config.credentials)
            self._servers[server.name] = slot
            self._update(slot, "connected", adapter=FictionalServer(server))
            CaptureStore(self.ledger_path).configure((server.name, server.namespace), 3600)

    def reload(self, config):
        # Configuration.apply uses this for the fictional write settings and for rollback.
        if isinstance(config, Path):
            config = load_config(config, resolve_environment=False)
        with self._lock:
            servers = {server.name: server for server in config.servers}
            if servers.keys() != self._servers.keys():
                raise ConfigError("Only write settings can be changed for demo servers.")
            for name, slot in self._servers.items():
                current = slot.config
                unchanged = replace(servers[name], deny_writes=current.deny_writes,
                                    capabilities=current.capabilities)
                if unchanged != current:
                    raise ConfigError("Only write settings can be changed for demo servers.")
            for name, slot in self._servers.items():
                slot.config = slot.adapter.config = servers[name]

    def scan(self, source, *, occurrences=False):
        # The demo can review only its bundled scripts. It never executes source.
        if source not in self.scripts:
            raise ConfigError("Use a script from the demo recording.")
        ids = self.scripts[source]
        return list(ids) if occurrences else sorted(set(ids))

    @staticmethod
    def check_schema(schema):
        if schema != SCHEMA:
            raise ValueError("Use the bundled demo input schema.")

    def record_run(self, capability, *, recordings=None, session=None, worklet=None):
        run_id = uuid4().hex + uuid4().hex
        arguments = TICKET_QUERY if capability == "tickets.list-open" else {}
        source = f'return await tools.call("{capability}", {json.dumps(arguments)});'
        self.scripts[source] = [capability]
        capture = RunCapture(run_id, source, recordings=recordings, session=session)
        if worklet:
            granted, dispatch, _, path, _ = self.bind_run(worklet_name=worklet, capture_run=capture)
        else:
            granted, dispatch, _, path = self.bind_run(include_settings=True, capture_run=capture)
        capture.start(path)
        audit = []
        protocol = InvocationProtocol(run_id, RunAuthorization(run_id, granted), dispatch=dispatch,
                                      deadline=time.monotonic() + 5, audit=audit,
                                      capture_call=capture.called, local_echo=False, worklet=bool(worklet))
        started = time.time()
        reply = protocol.respond(protocol.envelope("call", call_id=1, capability=capability, args=arguments))
        reason = reply.get("code")
        outcome = "FAILED" if reason else "SUCCESS"
        capture.annotate_actions(audit)
        capture.finish(audit, outcome)
        row = {"run_id": run_id, "started_at": started, "ended_at": time.time(),
               "outcome": outcome, "reason": None if reason == "DENIED" else reason, "actions": audit}
        if worklet:
            row["worklet"] = worklet
        with open_ledger(path) as ledger:
            append_record(ledger, row)

    def seed(self):
        recordings = Recordings(self.ledger_path)
        session = uuid4().hex
        recordings.heartbeat(session)
        recordings.start(session, "Harbor ticket triage", "Read open tickets and check the close policy.")
        self.record_run("tickets.list-open", recordings=recordings, session=session)
        self.record_run("tickets.close-ticket", recordings=recordings, session=session)
        recording = recordings.close(session)
        recordings.close(session, ending=True)
        proposal = draft(recording)
        self.scripts[proposal["source"]] = list(proposal["capabilities"])
        self.propose_worklet("harbor-ticket-triage", "Review open Harbor tickets.",
                             SCHEMA, proposal["source"], None, proposed_by="Riley",
                             recording=recording["id"])

        for name, description, capability in (
            ("cedar-account-summary", "List active Cedar CRM accounts.", "crm.list-accounts"),
            ("harbor-daily-report", "List open tickets for the daily report.", "tickets.list-open"),
        ):
            source = f'return await tools.call("{capability}", {{}});'
            self.scripts[source] = [capability]
            self.propose_worklet(name, description, SCHEMA, source, None, proposed_by="Riley")
            revision = next(row["revision"] for row in self.worklets() if row["name"] == name)
            self.change_worklet("approve", name, revision, "Morgan", set())
        self.record_run("crm.list-accounts", worklet="cedar-account-summary")
        self.record_run("crm.add-note")
        self.record_run("tickets.fetch-archive")
        slot = self._servers["harbor-tickets"]
        adapter = FictionalServer(slot.config)
        adapter.capabilities = adapter.discovered = tuple(
            Capability(tool.id, tool.description, {"type": "object"}, True,
                       tool.adapter_metadata, classification=tool.classification)
            if tool.id == "tickets.list-open" else tool for tool in adapter.capabilities
        )
        self._update(slot, "connected", adapter=adapter)


def seed_demo(root):
    path = root / "wyrit.toml"
    path.write_text(CONFIG, encoding="utf-8")
    references = root / "references"
    references.mkdir(mode=0o700)
    reference = references / "harbor-reference"
    reference.touch(mode=0o600)
    reference.write_text("fictional demo marker", encoding="utf-8")
    host = DemoHost(path)
    host.seed()
    return path, host


@contextmanager
def stop_on_signal():
    def stop(signum, frame):
        raise KeyboardInterrupt

    previous = {number: signal.signal(number, stop) for number in (signal.SIGINT, signal.SIGTERM)}
    try:
        yield
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)


@contextmanager
def demo_home(root):
    paths = {name: str(root / folder) for name, folder in (
        ("HOME", "home"), ("USERPROFILE", "home"), ("CODEX_HOME", "codex"),
        ("CLAUDE_CONFIG_DIR", "claude"), ("APPDATA", "appdata"), ("XDG_CONFIG_HOME", "xdg"),
    )}
    for path in paths.values():
        Path(path).mkdir(exist_ok=True)
    prior = {name: os.environ.get(name) for name in paths}
    os.environ.update(paths)
    try:
        yield
    finally:
        for name, value in prior.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def demo(args):
    with stop_on_signal():
        try:
            with TemporaryDirectory(prefix="wyrit-demo-") as temp:
                with demo_home(Path(temp)):
                    path, host = seed_demo(Path(temp))
                    with ConsoleServer(path, host, args.port, demo=True) as server:
                        address = f"http://127.0.0.1:{server.server_port}/"
                        print(address, flush=True)
                        if not args.no_open:
                            webbrowser.open(address, new=2)
                        server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0
