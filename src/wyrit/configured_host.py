"""Own configured downstream transports and sessions in the trusted host."""

from contextlib import asynccontextmanager, contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import timedelta
import logging
from os import PathLike
import subprocess
import sys
from sqlite3 import Error as StorageError
from threading import Lock
import time
from uuid import uuid4

from .app_tools import (APP_HEARTBEAT_INTERVAL, app_config_revision, import_app_tools,
                        publish_app_inventory)
from .budgets import RunBudgets
from .capabilities import CapabilityRegistry, _TOKEN
from .capture import CaptureStore, contains_credential, sidecar
from .recordings import Recordings, redact, review_recording
from .credentials import REMOTE_TYPES, CloudCredentialError, CredentialError, Credentials, Reference
from .credentials import cloud
from .host_config import ConfigError, ServerConfig, load_config, validate_config
from .invocation import CallError
from .ledger import append_record, default_ledger_path, open_ledger
from .mcp_adapter import MCPAdapter, _contains_secret
from .worklets import Worklets


_credential_session = ContextVar("wyrit_credential_session", default=False)
_log_lock = Lock()
_log_factory = None


class _PrivateLogFields(dict):
    # Logger.makeRecord writes structured SDK extras after the record factory runs.
    # Ordinary attribute assignments by formatters still work.
    def __setitem__(self, key, value):
        pass


@contextmanager
def _private_transport():
    # The SDK can log raw wire data, including malformed replies. Its worker
    # tasks inherit this context when the credential-bearing session starts.
    global _log_factory
    with _log_lock:
        current = logging.getLogRecordFactory()
        if current is not _log_factory:
            def factory(name, level, path, line, message, args, exc_info, func=None, sinfo=None, **kwargs):
                private = _credential_session.get()
                if private:
                    message, args, exc_info, sinfo = "Credential session activity", (), None, None
                record = current(name, level, path, line, message, args, exc_info, func, sinfo, **kwargs)
                if private:
                    record.__dict__ = _PrivateLogFields(record.__dict__)
                return record

            _log_factory = factory
            logging.setLogRecordFactory(factory)
    scope = _credential_session.set(True)
    try:
        yield
    finally:
        _credential_session.reset(scope)


def _uses_store(server):
    return any(isinstance(value, Reference) for _, value in server.headers)


async def _resolve_headers(server, credentials):
    import anyio

    if not _uses_store(server):
        return server, frozenset(value for _, value in server.headers if value)

    headers, secrets = [], set()
    for name, value in server.headers:
        if isinstance(value, Reference):
            reference = value
            if credentials.selection(reference.store)[1] in REMOTE_TYPES:
                try:
                    with anyio.fail_after(cloud.LOOKUP_TIMEOUT):
                        raw, value = await anyio.to_thread.run_sync(
                            credentials.resolve, reference, abandon_on_cancel=True,
                        )
                except TimeoutError:
                    raise CloudCredentialError(f"{credentials.label(reference)}: unreachable") from None
            else:
                raw, value = await anyio.to_thread.run_sync(credentials.resolve, reference)
            secrets.add(raw)
        headers.append((name, value))
        secrets.add(value)
    return replace(server, headers=tuple(headers)), frozenset(secrets)


class ConnectionTestError(RuntimeError):
    """Report the transport error class without attaching the SDK message."""

    def __init__(self, error):
        while isinstance(error, BaseExceptionGroup) and len(error.exceptions) == 1:
            error = error.exceptions[0]
        self.error_class = type(error).__name__
        super().__init__(self.error_class)


async def _check_http_response(response):
    import httpx

    # HTTPX runs response hooks before either HTTPX or MCP can follow a redirect.
    if response.has_redirect_location:
        raise httpx.TransportError("Downstream HTTP redirects are disabled")
    if response.request.method == "POST" and response.status_code == 404:
        raise httpx.TransportError("Downstream HTTP endpoint or session is unavailable")


@asynccontextmanager
async def _http_streams(server):
    import anyio
    import httpx
    from mcp.client import streamable_http

    async with httpx.AsyncClient(
        follow_redirects=False, trust_env=False, timeout=httpx.Timeout(30, read=300),
        event_hooks={"response": [_check_http_response]},
    ) as client:
        headers = dict(server.headers)
        if hasattr(streamable_http, "streamable_http_client"):
            client.headers.update(headers)
            async with streamable_http.streamable_http_client(server.url, http_client=client) as streams:
                yield streams[:2]
            return

        transport = streamable_http.StreamableHTTPTransport(
            server.url, headers, timedelta(seconds=30), timedelta(seconds=300),
        )
        incoming, read = anyio.create_memory_object_stream(0)
        write, outgoing = anyio.create_memory_object_stream(0)
        async with incoming, read, write, outgoing, anyio.create_task_group() as tasks:
            def start_get():
                tasks.start_soon(transport.handle_get_stream, client, incoming)

            tasks.start_soon(transport.post_writer, client, outgoing, incoming, write, start_get)
            try:
                yield read, write
            finally:
                with anyio.move_on_after(2, shield=True):
                    await transport.terminate_session(client)
                tasks.cancel_scope.cancel()


class _Connection:
    """Make EOF visible to the supervisor and outstanding requests."""

    def __init__(self, read):
        import anyio

        self.read = read
        self.closed = False
        self.changed = anyio.Event()
        self.pending = set()

    async def __aenter__(self):
        await self.read.__aenter__()
        return self

    async def __aexit__(self, *exc):
        self.close()
        return await self.read.__aexit__(*exc)

    async def __aiter__(self):
        try:
            async for message in self.read:
                yield message
        finally:
            self.close()

    def close(self):
        self.closed = True
        self.changed.set()
        for scope in self.pending:
            scope.cancel()

    async def incoming(self, message):
        import httpx
        from mcp import types

        if isinstance(message, types.ServerNotification):
            if isinstance(message.root, types.ToolListChangedNotification):
                self.changed.set()
        elif isinstance(message, httpx.HTTPError):
            self.close()

    async def send_request(self, *args):
        return await self.request(self.session.send_request, *args)

    async def request(self, send, *args):
        import anyio

        if self.closed:
            raise CallError("DISPATCH_UNAVAILABLE", dispatched=False)
        with anyio.CancelScope() as scope:
            self.pending.add(scope)
            try:
                result = await send(*args)
                if not self.closed:
                    return result
            finally:
                self.pending.remove(scope)
        raise CallError("OUTCOME_UNKNOWN", audit_reason="CONNECTION_DROP")


STARTUP_TIMEOUT = 5
STDERR_LIMIT = 8192
STDOUT_LINE_LIMIT = 16 * 1024 * 1024
OVERSIZED_MESSAGE_REASON = "sent a message larger than 16 MB"


class _OversizedMessage(Exception):
    pass


class _ServerExit(Exception):
    def __init__(self, code, stderr):
        super().__init__(code)
        self.code = code
        self.stderr = stderr


@asynccontextmanager
async def _stdio_streams(server):
    import anyio
    from mcp import types
    from mcp.client.stdio import get_default_environment
    from mcp.shared.message import SessionMessage

    command = server.command
    options = {}
    if sys.platform == "win32":
        from mcp.client.stdio.win32 import get_windows_executable_command
        command = get_windows_executable_command(command)
        options["creationflags"] = subprocess.CREATE_NO_WINDOW
    process = await anyio.open_process(
        [command, *server.args], env={**get_default_environment(), **dict(server.env)}, **options,
    )
    incoming, read = anyio.create_memory_object_stream(0)
    write, outgoing = anyio.create_memory_object_stream(0)
    stderr = bytearray()
    stderr_done = anyio.Event()

    async def read_stderr():
        # Keep draining after the limit so a noisy server cannot block on stderr.
        try:
            async for chunk in process.stderr:
                stderr.extend(chunk[:STDERR_LIMIT + 1 - len(stderr)])
        finally:
            stderr_done.set()

    async def read_stdout():
        async with incoming:
            buffer = bytearray()
            async for chunk in process.stdout:
                lines = chunk.split(b"\n")
                for index, part in enumerate(lines):
                    if len(buffer) + len(part) > STDOUT_LINE_LIMIT:
                        raise _OversizedMessage
                    buffer.extend(part)
                    if index == len(lines) - 1:
                        break
                    try:
                        message = SessionMessage(types.JSONRPCMessage.model_validate_json(buffer))
                    except ValueError as error:
                        message = error
                    buffer.clear()
                    await incoming.send(message)

    async def write_stdin():
        async with outgoing:
            try:
                async for message in outgoing:
                    wire = message.message.model_dump_json(by_alias=True, exclude_none=True)
                    await process.stdin.send((wire + "\n").encode())
            except (anyio.BrokenResourceError, anyio.ClosedResourceError):
                # EOF on stdout or the startup deadline ends the session.
                pass

    async def report_exit():
        with anyio.move_on_after(0.1):
            await process.wait()
            await stderr_done.wait()
        if process.returncode is not None:
            excerpt = (stderr.decode(errors="replace")
                       if stderr_done.is_set() and len(stderr) <= STDERR_LIMIT else "")
            raise _ServerExit(process.returncode, excerpt)

    try:
        async with read, write, anyio.create_task_group() as tasks:
            tasks.start_soon(read_stderr)
            tasks.start_soon(read_stdout)
            tasks.start_soon(write_stdin)
            try:
                yield read, write
            except Exception:
                await report_exit()
                raise
            else:
                await report_exit()
            finally:
                tasks.cancel_scope.cancel()
    finally:
        with anyio.CancelScope(shield=True):
            try:
                if process.returncode is None:
                    process.terminate()
            except ProcessLookupError:
                pass
            with anyio.move_on_after(0.5) as grace:
                await process.wait()
            if grace.cancel_called:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
            await process.aclose()


def _connection_reason(error, secrets, fallback):
    while isinstance(error, BaseExceptionGroup) and len(error.exceptions) == 1:
        error = error.exceptions[0]
    if isinstance(error, _OversizedMessage):
        return OVERSIZED_MESSAGE_REASON
    if isinstance(error, _ServerExit):
        reason = f"Server exited with code {error.code}"
        excerpt = redact(error.stderr, secrets)[0]
        if excerpt is None:
            return reason + ". Stderr was redacted"
        excerpt = " ".join("".join(char if char.isprintable() else " " for char in excerpt).split())
        excerpt = redact(excerpt, secrets)[0]
        if excerpt is None:
            return reason + ". Stderr was redacted"
        if excerpt:
            return reason + ". Stderr said " + excerpt[:240]
        return reason
    if isinstance(error, FileNotFoundError):
        return "Server command was not found"
    if isinstance(error, PermissionError):
        return "Server command could not be run. Permission denied"
    if isinstance(error, TimeoutError) and not fallback.startswith("Downstream session lost"):
        return f"Server startup timed out after {STARTUP_TIMEOUT:g} seconds"
    return fallback


@asynccontextmanager
async def _session(server):
    import anyio
    from mcp import ClientSession

    deadline = anyio.current_time() + STARTUP_TIMEOUT
    transport = _stdio_streams(server) if server.transport == "stdio" else _http_streams(server)
    async with transport as (read, write):
        connection = _Connection(read)
        connection.startup_deadline = deadline
        async with ClientSession(connection, write, message_handler=connection.incoming) as session:
            connection.session = session
            try:
                with anyio.fail_after(max(0, deadline - anyio.current_time())):
                    await connection.request(session.initialize)
                yield connection
            finally:
                connection.close()


@dataclass(frozen=True)
class ServerHealth:
    status: str
    reason: str | None
    last_change: float


class _Server:
    def __init__(self, config: ServerConfig, credentials: Credentials):
        self.config = replace(config, capabilities={
            name: dict(policy) for name, policy in config.capabilities.items()
        })
        self.health = ServerHealth("connecting", None, time.time())
        self.adapter = None
        self.generation = 0
        self.known = None
        self.discovered = ()
        self.session_id = uuid4().hex
        self.health_record = None
        self.credentials = credentials
        self.active_secrets = frozenset()


class ConfiguredHost:
    """Supervise configured sessions inside the trusted host's portal."""

    def __init__(self, portal):
        self._portal = portal
        self._lock = Lock()
        self._reload_lock = Lock()
        self._servers = {}
        self._credentials = Credentials()
        self._worklet_write_lock = Lock()
        self._env_secrets = frozenset()
        self.app_context = None
        self.app_tools_notice = None
        self._app_tools_report = ()
        self._app_revision = None
        self._inventory_context = None
        self._app_heartbeat = None
        self._closed = False
        self._budgets = RunBudgets()
        self._ledger_path = None
        self._capture_paths = set()
        self._worklets = Worklets()
        self.monitor_id = uuid4().hex
        self.health_record_error = False

    @property
    def _secrets(self):
        slots = self._servers
        return self._env_secrets.union(*(slot.active_secrets for slot in slots.values()))

    @property
    def ledger_path(self):
        with self._lock:
            return self._ledger_path or default_ledger_path()

    def _purge_captures(self):
        with self._lock:
            paths = tuple(self._capture_paths)
        for path in paths:
            try:
                CaptureStore(path).purge()
            except (OSError, StorageError):
                pass

    def _record_health(self, slot, *, removed=False):
        name = slot.config.name
        if _contains_secret([name, slot.config.namespace], self._secrets):
            return
        record = {
            "host": self.monitor_id, "session": slot.session_id, "server": name,
            "namespace": slot.config.namespace, "status": "removed" if removed else slot.health.status,
            "reason": None if removed else slot.health.reason, "generation": slot.generation,
            "capabilities": len(self._safe_capabilities(slot.known.values())) if slot.adapter else 0,
        }
        if record == slot.health_record:
            return
        reconnect = (record["status"] == "connected" and slot.generation > 1
                     and slot.health_record is not None
                     and slot.health_record["generation"] != slot.generation)
        try:
            with open_ledger(sidecar(self._ledger_path, ".health.jsonl")) as ledger:
                append_record(ledger, {**record, "at": time.time(), "reconnect": reconnect})
        except OSError:
            self.health_record_error = True
        else:
            slot.health_record = record

    @property
    def health(self):
        with self._lock:
            return {name: slot.health for name, slot in self._servers.items()}

    def _update(self, slot, status, reason=None, adapter=None):
        with self._lock:
            if (status, reason) != (slot.health.status, slot.health.reason):
                slot.health = ServerHealth(status, reason, time.time())
            if adapter is not None:
                if slot.adapter is None:
                    slot.generation += 1
                slot.known = {cap.id: cap for cap in adapter.capabilities}
                slot.discovered = adapter.discovered
            slot.adapter = adapter
            if self._servers.get(slot.config.name) is slot:
                self._record_health(slot)
                if slot.config.source:
                    self._publish_app_inventory()

    def _publish_app_inventory(self, *, stopped=False):
        if self._inventory_context is None:
            return
        path, app, cwd, _ = self._inventory_context
        rows = []
        for name, slot in self._servers.items():
            source = slot.config.source
            if not source or _contains_secret(name, self._secrets) or contains_credential(name):
                continue
            live_tools = self._safe_capabilities(slot.known.values()) if slot.adapter and not stopped else ()
            writable = {cap.id for cap in live_tools
                        if cap.classification == "write" and not self._write_denied(slot, cap)}
            tools = [] if stopped else [{"name": cap.adapter_metadata["tool_name"], "classification": cap.classification,
                      "can_write": cap.id in writable,
                      "destructive": (cap.adapter_metadata.get("annotations") or {}).get("destructiveHint") is True}
                     for cap in self._safe_capabilities(slot.discovered)
                     if not contains_credential(cap.adapter_metadata["tool_name"])]
            exposed = len(live_tools)
            rows.append({"name": name, "source": source, "transport": slot.config.transport,
                         "health": "not_running" if stopped else slot.health.status,
                         "reason": None if stopped else slot.health.reason,
                         "credentials_in_app": bool(slot.config.env or slot.config.headers),
                         "tools": tools, "exposed": exposed})
        publish_app_inventory(path, self._ledger_path, app, cwd, self._app_revision,
                              self._app_tools_report, rows, host_id=self.monitor_id, stopped=stopped)

    async def _heartbeat_app_inventory(self):
        import anyio

        while True:
            await anyio.sleep(APP_HEARTBEAT_INTERVAL)
            with self._lock:
                if self._closed:
                    return
                self._publish_app_inventory()

    async def _refresh(self, slot, connection, ready, connection_secrets):
        import anyio
        from mcp import types

        server = slot.config
        first = True
        while not connection.closed:
            connection.changed = anyio.Event()
            timeout = (max(0, connection.startup_deadline - anyio.current_time())
                       if first else None)
            with anyio.fail_after(timeout):
                adapter = await MCPAdapter.discover(
                    server.namespace, connection, self._portal, exposed_tools=server.selected_tools,
                    excluded_tools=server.exclude,
                    secrets=lambda: connection_secrets | self._secrets, require_all=slot.known is None,
                    deny_writes=server.deny_writes, capability_policies=server.capabilities,
                    credential_pattern=contains_credential if server.source else None,
                    respect_destructive_hint=bool(server.source),
                )
            first = False
            if connection.closed:
                break
            self._update(slot, "connected", adapter=adapter)
            ready.set()
            while not connection.changed.is_set():
                if server.transport == "stdio":
                    await connection.changed.wait()
                    break
                # Stateless HTTP may have no persistent stream to report EOF.
                with anyio.move_on_after(5) as wait:
                    await connection.changed.wait()
                if wait.cancel_called:
                    with anyio.fail_after(2):
                        await connection.send_request(
                            types.ClientRequest(types.PingRequest()), types.EmptyResult,
                        )

    async def _supervise(self, slot, *, task_status):
        import anyio

        ready = anyio.Event()
        with anyio.CancelScope() as scope:
            task_status.started((scope, ready))
            delay = 0.25
            credential_delay = 1
            while True:
                reason = "Downstream connection failed"
                generation = slot.generation
                credential_failed = False
                try:
                    reason = await self._connect(slot, ready)
                except CredentialError as error:
                    credential_failed = True
                    reason = str(error)
                except Exception:
                    # Transport and SDK exceptions can contain credentials.
                    pass
                finally:
                    self._update(slot, "down", reason)
                    ready.set()
                if credential_failed:
                    await anyio.sleep(credential_delay)
                    credential_delay = min(60, credential_delay * 2)
                else:
                    credential_delay = 1
                    if slot.generation != generation:
                        delay = 0.25
                    await anyio.sleep(delay)
                    delay = min(2, delay * 2)
                self._update(slot, "connecting", reason)

    async def _connect(self, slot, ready):
        with _private_transport() if slot.config.headers or slot.config.env else nullcontext():
            server, secrets = await _resolve_headers(slot.config, slot.credentials)
            slot.active_secrets = secrets
            reason = "Server handshake failed"
            try:
                async with _session(server) as connection:
                    reason = "Downstream tool discovery failed"
                    try:
                        await self._refresh(slot, connection, ready, secrets)
                    finally:
                        if slot.health.status == "connected":
                            reason = "Downstream session lost or tool refresh failed"
            except Exception as error:
                detail = _connection_reason(error, secrets | self._secrets, reason)
                if (detail not in (reason, OVERSIZED_MESSAGE_REASON)
                        and reason.startswith("Downstream session lost")):
                    detail = "Downstream session lost. " + detail
                reason = detail
            finally:
                slot.active_secrets = frozenset()
            return reason

    def reload(self, config, *, refresh_credentials=(), refresh_name=None):
        """Apply a validated HostConfig or load and validate a TOML path."""
        with self._reload_lock:
            if isinstance(config, (str, PathLike)):
                config = load_config(config)
            app_context = self.app_context
            if app_context is not None:
                path, app, cwd, notice = app_context
                revision = app_config_revision(path, app, cwd)[1:]
                config = import_app_tools(config, app, cwd, notice)
            validate_config(config)
            if self._closed:
                raise RuntimeError("Configured host is closed")
            credentials = replace(config.credentials)
            retired_stores = credentials.reuse_remote_stores(self._credentials)
            credentials.clear_remote_cache(refresh_credentials)
            self._credentials = credentials
            with self._lock:
                if self._inventory_context is not None and (
                    app_context is None or self._inventory_context[:2] != app_context[:2]
                    or self._ledger_path != config.ledger_path
                ):
                    self._publish_app_inventory(stopped=True)
                old = self._servers
                new = {}
                for server in config.servers:
                    if not server.enabled:
                        continue
                    slot = old.get(server.name)
                    reusable = slot and slot.config == server and all(
                        slot.credentials.store_signature(ref.store) == credentials.store_signature(ref.store)
                        and (credentials.selection(ref.store)[0] not in refresh_credentials
                             or refresh_name is not None and ref.name != refresh_name)
                        for _, ref in server.headers if isinstance(ref, Reference)
                    )
                    if reusable:
                        slot.credentials = credentials
                    new[server.name] = slot if reusable else _Server(server, credentials)
                self._servers = new
                self._env_secrets = config.secrets
                self.app_tools_notice = config.app_tools_notice
                self._app_tools_report = config.app_tools_report
                self._inventory_context = app_context
                if app_context is not None:
                    self._app_revision = revision
                if self._worklets.directory != config.worklets_path:
                    self._worklets = Worklets(config.worklets_path)
                self._budgets = config.budgets()
                moved = self._ledger_path != config.ledger_path
                for name, slot in old.items():
                    if moved or new.get(name) is not slot:
                        self._record_health(slot, removed=True)
                self._ledger_path = config.ledger_path
                self._capture_paths.add(config.ledger_path or default_ledger_path())
                self._publish_app_inventory()
                for slot in new.values():
                    if moved:
                        slot.health_record = None
                    self._record_health(slot)
            if app_context is not None and self._app_heartbeat is None:
                self._app_heartbeat = self._portal.start_task_soon(self._heartbeat_app_inventory)
            self._stop(slot for name, slot in old.items() if new.get(name) is not slot)
            for store in retired_stores:
                store.close()
            ready = []
            for name, slot in new.items():
                if old.get(name) is not slot:
                    slot.task, (slot.scope, started) = self._portal.start_task(self._supervise, slot)
                    ready.append(started)
            for started in ready:
                self._portal.call(started.wait)
            self.worklets()

    def credential_users(self, kind, name):
        with self._lock:
            return {slot.config.name for slot in self._servers.values()
                    for _, ref in slot.config.headers if isinstance(ref, Reference)
                    and ref.name == name and slot.credentials.selection(ref.store)[1] == kind}

    def inventory(self):
        with self._lock:
            return {
                name: (slot.health, self._safe_capabilities(slot.discovered))
                for name, slot in self._servers.items()
            }

    def test_connection(self, server, secrets, credentials=None):
        import anyio

        credentials = replace(credentials) if credentials is not None else Credentials()
        credentials.reuse_remote_stores(Credentials())

        async def discover():
            with anyio.fail_after(15), (_private_transport() if server.headers else nullcontext()):
                resolved, active = await _resolve_headers(server, credentials)
                async with _session(resolved) as connection:
                    adapter = await MCPAdapter.discover(
                        server.namespace, connection, self._portal, exposed_tools=server.selected_tools,
                        excluded_tools=server.exclude,
                        secrets=lambda: secrets | self._secrets | active,
                        require_all=True, deny_writes=server.deny_writes,
                        capability_policies=server.capabilities,
                    )
                    return adapter.discovered

        try:
            return self._portal.call(discover)
        except CredentialError:
            raise
        except Exception as error:
            raise ConnectionTestError(error) from None
        finally:
            credentials.close_remote_stores()

    def _stop(self, slots):
        slots = tuple(slots)
        for slot in slots:
            self._portal.call(slot.scope.cancel)
        for slot in slots:
            slot.task.result()

    def close(self):
        with self._reload_lock:
            with self._lock:
                slots = tuple(self._servers.values())
                for slot in slots:
                    self._record_health(slot, removed=True)
                if not self._closed:
                    self._publish_app_inventory(stopped=True)
                self._servers = {}
                self._closed = True
            if self._app_heartbeat is not None:
                self._app_heartbeat.cancel()
            self._stop(slots)
            self._credentials.close_remote_stores()

    def _safe_capabilities(self, capabilities):
        if not self._secrets:
            return capabilities
        return tuple(capability for capability in capabilities
                     if not _contains_secret(capability.to_dict(), self._secrets))

    def _routes(self):
        return {
            capability.id: (capability, slot, slot.adapter, slot.generation)
            for slot in self._servers.values() if slot.adapter is not None
            for capability in self._safe_capabilities(slot.known.values())
        }

    @property
    def registry(self):
        with self._lock:
            return CapabilityRegistry(route[0] for route in self._routes().values())

    @staticmethod
    def _write_denied(slot, capability):
        name = capability.adapter_metadata["tool_name"]
        return slot.config.capabilities.get(name, {}).get("deny_writes", slot.config.deny_writes)

    def catalog(self, allowed):
        """Snapshot the agent-visible descriptors and effective write policy."""
        with self._lock:
            catalog = []
            for key, (capability, slot, _, _) in sorted(self._routes().items()):
                if allowed is not None and key not in allowed:
                    continue
                denied = capability.classification == "write" and self._write_denied(slot, capability)
                catalog.append((capability, denied))
            return tuple(catalog)

    @property
    def worklets_enabled(self):
        with self._lock:
            return self._worklets.directory is not None

    @staticmethod
    def _worklet_capabilities(routes, allowed=None):
        return {key: route[0] for key, route in routes.items()
                if allowed is None or key in allowed}

    @property
    def capture_secrets(self):
        with self._lock:
            return self._secrets

    def worklets(self, allowed=None, *, details=False):
        with self._lock:
            capabilities = self._worklet_capabilities(self._routes(), allowed)
            scanner = self._worklets.scan
            entries = self._worklets.entries(capabilities, self._secrets, details=details)
            path, secrets = self._ledger_path, self._secrets
        if details:
            for entry in entries:
                proposal = entry.get("proposal")
                recording = proposal.get("recording") if isinstance(proposal, dict) else None
                if recording:
                    try:
                        data = Recordings(path).get(recording, secrets)
                        entry["missing_recording_runs"] = data["missing_runs"]
                        entry["recording_steps"] = review_recording(data, entry["source"], scanner=scanner)
                    except ConfigError as error:
                        entry["recording_message"] = str(error)
        return entries

    def propose_worklet(self, name, description, input_schema, source, allowed, *,
                       proposed_by="Unknown proposer", source_run=None, recording=None, proposer_note=None):
        with self._worklet_write_lock:
            with self._lock:
                worklets = self._worklets
                capabilities = self._worklet_capabilities(self._routes(), allowed)
                secrets, path = self._secrets, self._ledger_path
            if recording is not None:
                Recordings(path).get(recording, secrets)
            return worklets.propose(name, description, input_schema, source, capabilities, secrets,
                                   proposed_by=proposed_by, source_run=source_run, recording=recording,
                                   proposer_note=proposer_note)

    def change_worklet(self, action, name, revision, operator, console_secrets):
        with self._worklet_write_lock:
            with self._lock:
                worklets = self._worklets
                capabilities = self._worklet_capabilities(self._routes())
                secrets = self._secrets | console_secrets
            worklets.change(action, name, revision, operator, capabilities, secrets)

    @property
    def ids(self):
        with self._lock:
            return tuple(self._routes())

    def search(self, query, *, limit=5, allowed=None):
        with self._lock:
            routes = self._routes()
            visible = CapabilityRegistry(route[0] for key, route in routes.items()
                                         if allowed is None or key in allowed)
            terms = set(_TOKEN.findall(query.casefold()))
            unavailable = []
            for name, slot in self._servers.items():
                if slot.adapter is not None or allowed is not None:
                    continue
                namespace = slot.config.namespace
                if _contains_secret([name, namespace], self._secrets):
                    continue
                known = CapabilityRegistry(self._safe_capabilities((slot.known or {}).values()))
                words = set(_TOKEN.findall(f"{name.casefold()} {namespace}"))
                if slot.config.expose is not None:
                    words.update(_TOKEN.findall(" ".join(slot.config.expose).casefold()))
                if terms & words or known.search(query, limit=1):
                    unavailable.append({
                        "server": name, "namespace": namespace, "status": slot.health.status,
                        "reason": slot.health.reason, "last_change": slot.health.last_change,
                    })
        matches = [visible.describe(match["id"]) for match in visible.search(query, limit=limit)]
        return matches, unavailable[:limit]

    def dispatch(self, capability_id, args, *, deadline):
        _, dispatch = self.bind_run()
        return dispatch(capability_id, args, deadline=deadline)

    def bind_run(self, *, include_settings=False, capture_run=None,
                 worklet_name=None, allowed=None):
        """Pin a run to the capabilities and connections present at admission."""
        with self._lock:
            routes = self._routes()
            budgets, ledger_path = self._budgets, self._ledger_path
            secrets = self._secrets
            if worklet_name is not None:
                capabilities = self._worklet_capabilities(routes, allowed)
                worklet = self._worklets.get(worklet_name, capabilities, secrets)
                if worklet is None:
                    raise ConfigError("Worklet does not exist.")
                if worklet["state"] != "runnable":
                    reason = worklet["reason"] or "Approval is required."
                    raise ConfigError(f"Worklet is {worklet['state']}. {reason}")
                if capture_run is not None:
                    capture_run.source = worklet["source"]
            if capture_run is not None:
                capture_run.classes = {name: route[0].classification for name, route in routes.items()}
                capture_run.routes = {
                    name: (slot.config.name, slot.config.namespace)
                    for name, (_, slot, _, _) in routes.items()
                }
                capture_run.secrets.update(secrets)
                capture_run.current_secrets = lambda: self._secrets

        def dispatch(capability_id, args, *, deadline, on_send=None):
            if capability_id not in routes:
                raise CallError("DENIED", dispatched=False)
            capability, slot, adapter, generation = routes[capability_id]
            key = (slot.config.name, slot.config.namespace)
            captured = None

            def admit():
                nonlocal captured
                with self._lock:
                    if (self._servers.get(slot.config.name) is not slot or slot.adapter is None
                            or slot.generation != generation or slot.known.get(capability_id) != capability
                            or not self._safe_capabilities((capability,))):
                        raise CallError("DISPATCH_UNAVAILABLE", dispatched=False)
                    if on_send is not None:
                        on_send()
                    if capture_run is not None:
                        captured = capture_run.sent(key, capability_id, args, secrets | self._secrets)

            try:
                with _private_transport() if _uses_store(slot.config) or slot.config.source else nullcontext():
                    result = adapter.dispatch(capability_id, args, deadline=deadline, admit=admit)
            except CallError as error:
                if error.audit_reason == "CONNECTION_DROP":
                    error.audit_server = slot.config.name
                raise
            if captured is not None:
                capture_run.completed(captured, result)
            return result

        if worklet_name is not None:
            return tuple(worklet['capabilities']), dispatch, budgets, ledger_path, worklet
        if include_settings:
            return tuple(routes), dispatch, budgets, ledger_path
        return tuple(routes), dispatch


@contextmanager
def configured_host(config):
    import anyio
    from anyio.from_thread import start_blocking_portal

    with start_blocking_portal() as portal:
        host = ConfiguredHost(portal)

        async def expire_capture():
            while True:
                await anyio.to_thread.run_sync(host._purge_captures)
                await anyio.sleep(1)

        expiry = None
        try:
            host.reload(config)
            expiry = portal.start_task_soon(expire_capture)
            yield host
        finally:
            if expiry is not None:
                expiry.cancel()
            host.close()


@contextmanager
def configured_capabilities(config):
    """Yield an initial registry snapshot and the live dispatcher."""
    with configured_host(config) as host:
        yield host.registry, host.dispatch
