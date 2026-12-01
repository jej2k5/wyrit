"""The agent-facing MCP tools over a host-configured capability set."""

import argparse
from contextlib import asynccontextmanager
from contextvars import ContextVar
import json
import logging
from pathlib import Path
from sqlite3 import Error as StorageError
from uuid import uuid4
from typing import Any

from anyio import BrokenResourceError, ClosedResourceError, CancelScope, Lock, create_task_group, sleep, to_thread
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from .app_tools import APPS, app_config_revision, select_app
from .capabilities import Capability, CapabilityRegistry
from .capture import RunCapture
from .catalog import _EXECUTE_DESCRIPTION, _execute_description, _worklet_class, _worklet_description
from .configured_host import ConfiguredHost, configured_host
from .host_config import ConfigError, load_config
from .embed import Host, RunContext, _RunBinding
from .invocation import CallError
from .recordings import Recordings, draft
from .worklet_skills import skill_text


def create_server(registry, dispatch=None, *, allowed_capability_ids=None,
                  budgets=None, ledger_path=None, config_path=None, tools_from=None):
    """Build a server for one trust scope using an operator-selected allowlist."""
    live = isinstance(registry, ConfiguredHost)
    allowed = None if allowed_capability_ids is None else frozenset(allowed_capability_ids)
    if not live:
        if allowed is None:
            raise ValueError("Static servers require an explicit capability allowlist")
        visible = CapabilityRegistry(registry.resolve(name) for name in allowed)

    def dispatch_read(capability_id, args, *, deadline):
        if visible.resolve(capability_id).classification == "write":
            raise CallError("DENIED", dispatched=False, audit_reason="WRITE_POLICY")
        return dispatch(capability_id, args, deadline=deadline)

    def catalog_provider(_context):
        if live:
            return (cap for cap, _ in registry.catalog(allowed))
        return (visible.resolve(name) for name in visible.ids)

    session_scope = ContextVar("recording_session", default=None)

    class ProxyHost(Host):
        async def _bind_run(self, context, run_id, source, worklet_name):
            scope = session_scope.get()
            capture = RunCapture(run_id, source, recordings=scope[0] if scope else None,
                                 session=scope[1] if scope else None)
            if not live:
                capture.classes = {name: visible.resolve(name).classification for name in visible.ids}
                return _RunBinding(allowed, dispatch_read if dispatch is not None else None,
                                   budgets, ledger_path=ledger_path, capture=capture if scope else None)
            if worklet_name is not None:
                ids, route, limits, path, worklet = await to_thread.run_sync(
                    lambda: registry.bind_run(capture_run=capture, worklet_name=worklet_name,
                                              allowed=allowed),
                )
            else:
                ids, route, limits, path = registry.bind_run(
                    include_settings=True, capture_run=capture,
                )
                ids = ids if allowed is None else allowed.intersection(ids)
                worklet = None
            return _RunBinding(ids, route, limits, ledger_path=path, tracks_send=True,
                               capture=capture, worklet=worklet, notice=registry.app_tools_notice)

    # Configured transports mark the send boundary at downstream admission.
    host = ProxyHost(catalog_provider=catalog_provider)
    proxy_context = RunContext("mcp", "mcp", "mcp")
    static_store = Recordings(ledger_path)

    @asynccontextmanager
    async def lifespan(_server):
        state = {"watching": False, "session": uuid4().hex, "store": None, "app_lock": Lock(), "app_revision": None}
        try:
            async with create_task_group() as tasks:
                state["tasks"] = tasks
                try:
                    yield state
                finally:
                    tasks.cancel_scope.cancel()
        finally:
            if state["store"] is not None:
                with CancelScope(shield=True):
                    try:
                        await to_thread.run_sync(lambda: state["store"].close(state["session"], ending=True))
                    except (OSError, StorageError):
                        pass

    async def keep_session(state):
        while True:
            await sleep(5)
            try:
                await to_thread.run_sync(state["store"].heartbeat, state["session"])
            except (OSError, StorageError):
                pass

    async def recording_scope(ctx):
        state = ctx.request_context.lifespan_context
        if state["store"] is None:
            store = Recordings(registry.ledger_path) if live else static_store
            try:
                await to_thread.run_sync(store.heartbeat, state["session"])
            except (OSError, StorageError):
                return None
            if state["store"] is None:
                state["store"] = store
                state["tasks"].start_soon(keep_session, state)
        return state["store"], state["session"]

    async def recorded_run(ctx, run):
        scope = await recording_scope(ctx)
        token = session_scope.set(scope)
        try:
            context = RunContext(scope[1], "mcp", "mcp") if scope else proxy_context
            started = scope[0].clock() if scope else None
            result = await run(context)
            if scope:
                try:
                    notice = await to_thread.run_sync(scope[0].notice, scope[1], started)
                except (OSError, StorageError):
                    notice = None
                if notice:
                    result["recording_notice"] = notice
            return result
        finally:
            session_scope.reset(token)

    def runnable_worklets():
        return [worklet for worklet in registry.worklets(allowed) if worklet["state"] == "runnable"]

    def tool_catalog():
        catalog = registry.catalog(allowed)
        description = _worklet_description(
            _execute_description(cap for cap, _ in catalog), runnable_worklets(),
        )
        return catalog, description, registry.worklets_enabled

    async def watch_catalog(session, previous):
        while True:
            await sleep(0.1)
            current = await to_thread.run_sync(tool_catalog)
            if current != previous:
                previous = current
                try:
                    await session.send_tool_list_changed()
                except (BrokenResourceError, ClosedResourceError):
                    return

    class WyritMCP(FastMCP):
        async def list_tools(self):
            tools = await super().list_tools()
            try:
                state = self._mcp_server.request_context
            except LookupError:
                pass
            else:
                await recording_scope(Context(request_context=state))
            if live:
                snapshot = await to_thread.run_sync(tool_catalog)
                try:
                    context = self._mcp_server.request_context
                except LookupError:
                    pass
                else:
                    state = context.lifespan_context
                    if not state["watching"]:
                        state["watching"] = True
                        state["tasks"].start_soon(watch_catalog, context.session, snapshot)
                _, description, worklets_enabled = snapshot
                if not worklets_enabled:
                    tools = [tool for tool in tools if tool.name not in {"run_worklet", "propose_worklet"}]
                for tool in tools:
                    if tool.name == "execute":
                        tool.description = description
            return tools

    server = WyritMCP("wyrit", lifespan=lifespan)
    if live and config_path is not None:
        handle_message = server._mcp_server._handle_message
        cwd = Path.cwd()

        async def load_client_tools(message, session, state, *args):
            if session.client_params is not None:
                async with state["app_lock"]:
                    app, notice = select_app(tools_from, session.client_params.clientInfo.name)
                    revision = app_config_revision(config_path, app, cwd)
                    if revision != state["app_revision"]:
                        registry.app_context = (config_path, app, cwd, notice)
                        try:
                            await to_thread.run_sync(registry.reload, config_path)
                        except ConfigError:
                            # Keep serving the last validated configuration during an incomplete edit.
                            pass
                        else:
                            state["app_revision"] = revision
            return await handle_message(message, session, state, *args)

        server._mcp_server._handle_message = load_client_tools

    if live:
        get_capabilities = server._mcp_server.get_capabilities

        def advertise_changes(notification_options, experimental_capabilities):
            capabilities = get_capabilities(notification_options, experimental_capabilities)
            capabilities.tools.listChanged = True
            return capabilities

        server._mcp_server.get_capabilities = advertise_changes

    @server.prompt()
    def record_a_worklet() -> str:
        return skill_text("record-a-worklet")

    @server.prompt()
    def make_a_worklet() -> str:
        return skill_text("make-a-worklet")

    @server.prompt()
    def use_wyrit() -> str:
        return skill_text("use-wyrit")

    @server.tool()
    async def start_recording(name: str, goal: str, ctx: Context) -> dict[str, Any]:
        """Start recording runs in this session."""
        scope = await recording_scope(ctx)
        if scope is None:
            raise ToolError("The recording store is unavailable.")
        store, session = scope
        try:
            return await to_thread.run_sync(store.start, session, name, goal,
                                            registry.capture_secrets if live else ())
        except ConfigError as error:
            raise ToolError(str(error)) from None
        except (OSError, StorageError):
            raise ToolError("Could not start the recording.") from None

    @server.tool()
    async def stop_recording(ctx: Context) -> dict[str, Any]:
        """Stop recording and return the recorded steps and a draft."""
        scope = await recording_scope(ctx)
        if scope is None:
            raise ToolError("The recording store is unavailable.")
        store, session = scope
        try:
            recording = await to_thread.run_sync(
                lambda: store.close(session, secrets=registry.capture_secrets if live else ()))
            return {"recording": recording, "draft": draft(recording)}
        except ConfigError as error:
            raise ToolError(str(error)) from None
        except (OSError, StorageError):
            raise ToolError("Could not stop the recording.") from None

    @server.tool()
    async def get_recording(recording: str) -> dict[str, Any]:
        """Read a retained recording by ID and get its worklet draft."""
        store = Recordings(registry.ledger_path) if live else static_store
        try:
            data = await to_thread.run_sync(
                lambda: store.get(recording, registry.capture_secrets if live else (), allow_open=True))
            return {"recording": data, "draft": draft(data)}
        except ConfigError as error:
            raise ToolError(str(error)) from None
        except (OSError, StorageError):
            raise ToolError("Could not read the recording.") from None

    @server.tool()
    async def search(query: str) -> dict[str, Any]:
        """Find up to five relevant capabilities with schemas and JavaScript usage."""
        if live:
            descriptors, unavailable = registry.search(query, allowed=allowed)
        else:
            descriptors = [visible.describe(match["id"]) for match in visible.search(query, limit=5)]
            unavailable = []
        response = {"matches": [
            {**item, "javascript": "await tools.call(" + json.dumps(item["id"])
             + ", args)"}
            for item in descriptors
        ]}
        if live:
            terms = query.casefold().split()
            worklets = await to_thread.run_sync(runnable_worklets)
            for worklet in [item for item in worklets if terms and all(
                term in (item["name"] + " " + item["description"]).casefold() for term in terms
            )][:5]:
                response["matches"].append({
                    "id": worklet["name"], "name": worklet["name"], "kind": "worklet",
                    "description": worklet["description"], "classification": _worklet_class(worklet),
                    "input_schema": worklet["input_schema"], "tool": "run_worklet",
                })
        if unavailable:
            response["unavailable"] = unavailable
        return response

    @server.tool(description=_EXECUTE_DESCRIPTION if live else host.catalog_text(proxy_context))
    async def execute(source: str, ctx: Context) -> dict[str, Any]:
        """Run a JavaScript async function body. Use return to produce a JSON value."""
        return await recorded_run(ctx, lambda context: host.execute(source, context))

    if live:
        @server.tool()
        async def propose_worklet(name: str, description: str, input_schema: dict[str, Any],
                                  source: str, ctx: Context, recording: str | None = None,
                                  proposer_note: str | None = None) -> dict[str, Any]:
            """Save a new pending worklet for operator review."""
            try:
                params = ctx.session.client_params
                proposer = params.clientInfo.name if params is not None else "MCP client"
                return await to_thread.run_sync(
                    lambda: registry.propose_worklet(name, description, input_schema, source, allowed,
                                                     proposed_by=proposer, recording=recording,
                                                     proposer_note=proposer_note),
                )
            except ConfigError as error:
                raise ToolError(str(error)) from None
            except (OSError, StorageError):
                raise ToolError("Could not save worklet.") from None

        @server.tool()
        async def run_worklet(name: str, arguments: dict[str, Any], ctx: Context) -> dict[str, Any]:
            """Run an approved worklet with validated arguments. Undeclared calls fail with WORKLET_UNDECLARED."""
            try:
                return await recorded_run(ctx, lambda context: host.run_worklet(name, arguments, context))
            except ConfigError as error:
                raise ToolError(str(error)) from None

    return server


def _run_demo():
    """Serve a pair of local demonstration capabilities over stdio."""
    row = {
        "type": "object",
        "properties": {"value": {"type": "integer"}},
        "required": ["value"],
        "additionalProperties": False,
    }
    capabilities = (
        Capability("demo.increment", "Add one to an integer value", row, row, classification="read"),
        Capability("demo.format", "Format an integer value as text", row, {"type": "string"},
                   classification="read"),
    )

    def dispatch(capability_id, args, *, deadline):
        if not isinstance(args, dict) or args.keys() != {"value"} or type(args["value"]) is not int:
            raise CallError("INVALID_ARGUMENTS", dispatched=False)
        if capability_id == "demo.increment":
            return {"value": args["value"] + 1}
        if capability_id == "demo.format":
            return f'value={args["value"]}'
        raise CallError("DENIED", dispatched=False)

    create_server(
        CapabilityRegistry(capabilities), dispatch,
        allowed_capability_ids=[capability.id for capability in capabilities],
    ).run(transport="stdio")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Serve Wyrit's MCP tools over stdio.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--config", metavar="PATH", help="load downstream server configuration from TOML")
    mode.add_argument("--demo", action="store_true", help="serve the local demonstration capabilities")
    parser.add_argument("--tools-from", choices=APPS)
    args = parser.parse_args(argv)
    if args.demo:
        _run_demo()
        return

    # SDK diagnostics can include raw downstream messages and HTTP metadata.
    previous_level = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        config = load_config(args.config)
        with configured_host(config) as host:
            server = create_server(host, config_path=Path(args.config).resolve(), tools_from=args.tools_from)
            server.run(transport="stdio")
    except ConfigError as exc:
        parser.exit(2, f"wyrit: {exc}\n")
    except Exception:
        parser.exit(1, "wyrit: configured host failed\n")
    finally:
        logging.disable(previous_level)


if __name__ == "__main__":
    main()
