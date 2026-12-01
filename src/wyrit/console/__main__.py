"""Run the threaded console on the IPv4 loopback interface."""

import argparse
from collections import defaultdict
from hashlib import sha256
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
import json
import logging
from math import ceil
from pathlib import Path
import secrets
import time
from sqlite3 import Error as StorageError
from urllib.parse import parse_qs
import webbrowser

from ..capture import DEFAULT_SOURCE_SECONDS, CaptureStore, contains_credential
from ..configured_host import configured_host
from ..host_config import ConfigError, load_config
from ..ledger import read_ledger
from ..mcp_adapter import _contains_secret
from ..worklets import REVIEW_STATES
from ..recordings import Recordings, draft
from .configuration import Configuration
from .monitoring import Monitoring, WINDOWS, active_health, matching_runs
from .overview import overview


PAGES = {"/": "overview", "/overview": "overview", "/servers": "servers",
         "/credentials": "credentials", "/mcpxy": "mcpxy", "/capabilities": "capabilities",
         "/policy": "policy", "/runs": "monitor", "/monitor": "monitor", "/worklets": "worklets"}
ASSETS = files(__package__).joinpath("assets")
FONT = "/assets/jetbrains-mono-latin.woff2"
MAX_BODY = 256 * 1024


class ConsoleServer(ThreadingHTTPServer):
    daemon_threads = False
    allow_reuse_address = False

    def __init__(self, path, host, port, *, demo=False):
        self.change_token = secrets.token_urlsafe(32)
        self.demo = demo
        self.configuration = Configuration(path, host, self.change_token, demo=demo)
        self.monitor = None
        super().__init__(("127.0.0.1", port), ConsoleHandler)

    def server_close(self):
        super().server_close()
        self.configuration.credentials.close()
        if self.monitor is not None:
            self.monitor.close()

    def monitoring(self):
        path = self.configuration.host.ledger_path
        if self.monitor is None or self.monitor.path != path:
            if self.monitor is not None:
                self.monitor.close()
            self.monitor = Monitoring(path)
        return self.monitor

    def capture_servers(self):
        config = load_config(self.configuration.path)
        self.configuration.secrets.update(config.secrets)
        return [(server.name, server.namespace) for server in config.servers]

    def handle_error(self, request, address):
        # Tracebacks can contain downstream data or raw operator input.
        pass


class ConsoleHandler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(20)
        super().setup()

    def log_message(self, format, *args):
        pass

    def send_error(self, code, message=None, explain=None):
        self.reply(code, {"error": "Use a supported console request."})

    def parse_request(self):
        return super().parse_request() and self.valid_host()

    def reply(self, status, content, media="application/json; charset=utf-8", nonce=None, *,
              location=None, cache_control="no-store"):
        if self.request_version == "HTTP/0.9":
            self.request_version = "HTTP/1.0"
        nonce = nonce or secrets.token_urlsafe(24)
        if isinstance(content, dict):
            if (contains_credential(content)
                    or _contains_secret(content, self.server.configuration.secrets.copy()
                                        | self.server.configuration.host._secrets)):
                status, content = 400, {"error": "Remove sensitive data from the configuration or downstream metadata."}
            content = json.dumps(content).encode()
        self.send_response(status)
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(len(content)))
        if location is not None:
            self.send_header("Location", location)
        self.send_header("Content-Security-Policy",
                         f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                         "font-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.send_header("Cache-Control", cache_control)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        if self.command != "HEAD":
            self.wfile.write(content)

    def valid_host(self):
        port = self.server.server_port
        allowed = {f"127.0.0.1:{port}"}
        if port == 80:
            allowed.add("127.0.0.1")
        if len(self.headers.get_all("Host", [])) != 1 or self.headers["Host"] not in allowed:
            self.reply(403, {"error": f"Open the console at http://127.0.0.1:{port}."})
            return False
        return True

    def do_GET(self):
        page_path = self.path.partition("?")[0]
        if page_path == "/recipes":
            self.reply(301, b"", location="/worklets")
        elif page_path in PAGES:
            nonce = secrets.token_urlsafe(24)
            def asset(name):
                return ASSETS.joinpath(name).read_text(encoding="utf-8")

            html = (asset("index.html").replace("@PAGE@", PAGES[page_path])
                    .replace("@NONCE@", nonce).replace("@TOKEN@", self.server.change_token)
                    .replace("@STYLE@", asset("console.css")).replace("@SCRIPT@", asset("console.js")))
            self.reply(200, html.encode(), "text/html; charset=utf-8", nonce)
        elif self.path == "/assets/favicon.svg":
            self.reply(200, ASSETS.joinpath("favicon.svg").read_bytes(), "image/svg+xml")
        elif self.path == FONT:
            self.reply(200, ASSETS.joinpath(FONT.rsplit("/", 1)[1]).read_bytes(), "font/woff2",
                       cache_control="public, max-age=86400")
        elif self.path == "/api/cli-status":
            self.run_configuration(self.cli_status)
        elif self.path == "/api/overview":
            self.run_configuration(self.overview_state)
        elif self.path == "/api/worklets":
            self.run_configuration(self.worklet_state)
        elif self.path == "/api/state":
            self.run_configuration(self.server.configuration.state)
        elif self.path == "/api/credentials":
            self.run_configuration(self.server.configuration.credentials.state)
        elif self.path == "/api/mcpxy":
            self.run_configuration(self.server.configuration.mcpxy.state)
        else:
            path, _, query = self.path.partition("?")
            if path in {"/api/monitor", "/api/source", "/api/captures"}:
                self.run_configuration(lambda: self.monitor_request(path, parse_qs(query, max_num_fields=15)))
            else:
                self.reply(404, {"error": "Open the console Overview."})

    def cli_status(self):
        configuration = self.server.configuration
        config = load_config(configuration.path, resolve_environment=False)
        inventory = configuration.host.inventory()
        rows = []
        for server in config.servers:
            health, _ = inventory.get(server.name, (None, ()))
            rows.append({"name": server.name, "source": "wyrit.toml",
                         "health": health.status if health else ("pending" if server.enabled else "disabled"),
                         "reason": health.reason if health else None})
        return {"config": config_identity(configuration.path),
                "healthy": sum(row["health"] == "connected" for row in rows),
                **({"servers": rows} if rows else {})}

    def overview_state(self):
        configuration = self.server.configuration
        config = load_config(configuration.path, resolve_environment=False)
        configuration.secrets.update(config.secrets)
        _, credentials = configuration.credentials.rows(configuration.credentials.context())
        app_servers = configuration.app_servers(config)
        result = overview(self.server.monitoring(), configuration.host, config, now=time.time(),
                          app_servers=app_servers)
        enabled = {server.name for server in config.servers if server.enabled}
        for row in credentials:
            servers = sorted({use["server"] for use in row["uses"]} & enabled)
            if servers and row["state"] != "Passed":
                result["attention"].append({"kind": "credential", "name": row["name"], "store": row["store"],
                                            "state": row["state"], "servers": servers,
                                            **({"field": row["field"]} if row["field"] else {})})
        if configuration.mcpxy.needs_check():
            result["attention"].append({"kind": "mcpxy"})
        return result

    def worklet_state(self):
        host = self.server.configuration.host
        worklets = host.worklets(details=True)
        runs = defaultdict(list)
        names = {worklet["name"] for worklet in worklets}
        if names:
            for row in read_ledger(host.ledger_path):
                if row.get("type", "run") == "run" and row.get("worklet") in names:
                    runs[row["worklet"]].append(row)
        for worklet in worklets:
            rows = runs[worklet["name"]]
            durations = sorted(max(0, row["ended_at"] - row["started_at"]) for row in rows)
            worklet["stats"] = {
                "runs": len(rows),
                "success_rate": sum(row["outcome"] == "SUCCESS" for row in rows) / len(rows)
                if rows else None,
                "p50_duration": durations[ceil(len(rows) * .5) - 1] if rows else None,
                "p95_duration": durations[ceil(len(rows) * .95) - 1] if rows else None,
                "last_run": max((row["ended_at"] for row in rows), default=None),
                "average_duration": sum(durations) / len(rows) if rows else None,
            }
        return {"worklets": worklets}

    def monitor_request(self, path, query):
        monitor = self.server.monitoring()
        host = self.server.configuration.host
        store = CaptureStore(monitor.path)
        if path in {"/api/source", "/api/captures"}:
            ref, = query.get("ref", [""])
            epoch, = query.get("epoch", [""])
            record = self.monitor_record(monitor, ref, epoch)
            if path == "/api/source":
                return record
            if not ref.startswith("r"):
                raise ConfigError("Choose a run to view its captured payloads.")
            servers = self.server.capture_servers()
            run_id = record["record"]["run_id"]
            source = store.sources([run_id]).get(run_id)
            return {"payloads": store.payloads(run_id, servers), "source": source,
                    "can_save": source is not None and record["record"]["outcome"] == "SUCCESS"
                    and host.worklets_enabled}
        window, = query.get("window", ["hour"])
        cursor, = query.get("after", ["0"])
        epoch, = query.get("epoch", [""])
        if window not in WINDOWS or not 0 <= int(cursor):
            raise ConfigError("Choose an hour, day or week window.")
        filters = {}
        for key in ("outcome", "server", "capability", "worklet", "q", "period"):
            value, = query.get(key, [""])
            if value:
                filters[key] = value
        if filters.get("period") not in (None, "today", "hour"):
            raise ConfigError("Choose today or the last hour for the run period.")
        scope, = query.get("scope", [""])
        config_path = self.server.configuration.path
        config = load_config(config_path, resolve_environment=False)
        apps = self.server.configuration.app_servers(config)
        if filters.get("server") or scope == "connected":
            history = monitor.health.poll()
            names = defaultdict(set)
            for server in config.servers:
                names[server.namespace].add(server.name)
            for row in history:
                event = row["record"]
                if event.get("namespace"):
                    names[event["namespace"]].add(event["server"])
            # Older successful calls usually carry only a capability ID.
            filters["server_names"] = {key: next(iter(values)) for key, values in names.items()
                                       if len(values) == 1}
            if scope == "connected":
                active = active_health(history, host.monitor_id)
                filters["servers"] = {server.name for server in config.servers if server.enabled
                                      and active.get(server.name, {}).get("record", {}).get("status") == "connected"}
                filters["servers"].update(row["name"] for row in apps if row["health"] == "connected")
        if scope == "review":
            filters["worklets"] = {worklet["name"] for worklet in host.worklets() if worklet["state"] in REVIEW_STATES}
        elif scope not in ("", "connected"):
            raise ConfigError("Choose a group from the Runs page.")
        scope_key = (sorted(filters.get("servers", filters.get("worklets", []))),
                     sorted(filters.get("server_names", {}).items()))
        scope_revision = sha256(repr(scope_key).encode()).hexdigest()
        paused = query.get("paused") == ["1"]
        feed_reset = bool((scope or filters.get("server")) and epoch == monitor.epoch
                          and not paused and query.get("scope_revision", [scope_revision]) != [scope_revision])
        now = time.time()
        snapshot = monitor.snapshot(host.monitor_id, window, int(cursor), "" if feed_reset else epoch,
                                    paused=paused, filters=filters, now=now)
        health = snapshot["health"]
        connected_apps = [row for row in apps if row["health"] == "connected"]
        health["connected"] += len(connected_apps)
        health["exposed"] += sum(row.get("exposed", 0) for row in connected_apps)
        health["not_used"] = sum(row["health"] == "not_used" for row in apps)
        health["total"] = len(config.servers) + len(apps)
        snapshot.update(feed_reset=feed_reset, scope_revision=scope_revision)
        policies = sorted(store.source_policies().items())
        payload_policies = sorted(store.policies().items())
        revision = sha256(repr((policies, payload_policies)).encode()).hexdigest()
        start, = query.get("start", ["0"])
        if not feed_reset and epoch == monitor.epoch and query.get("source_revision") != [revision]:
            rows = monitor.runs.rows[int(start):] if 0 <= int(start) <= snapshot["cursor"] else []
            rows = list(matching_runs(rows, filters, now))
        else:
            rows = snapshot["feed"]
        previews = store.sources([row["record"]["run_id"] for row in rows], preview=True)
        snapshot["previews"] = {row["ref"]: previews[row["record"]["run_id"]]
                                for row in rows if row["record"]["run_id"] in previews}
        snapshot["source_revision"] = revision
        snapshot["capture_enabled"] = {
            "source_overrides": sum(seconds != DEFAULT_SOURCE_SECONDS for _, (seconds, _) in policies),
            "payload_servers": len(payload_policies),
        }
        recordings = Recordings(monitor.path)
        snapshot["recording_sessions"] = recordings.sessions()
        snapshot["finished_recordings"] = recordings.finished(
            host.capture_secrets | self.server.configuration.secrets)
        snapshot["health_record_error"] = host.health_record_error
        return snapshot

    @staticmethod
    def monitor_record(monitor, ref, epoch):
        if (not isinstance(ref, str) or len(ref) > 20 or ref[:1] not in {"r", "h"}
                or not ref[1:].isascii() or not ref[1:].isdigit()):
            raise ConfigError("Choose a recorded source.")
        if epoch != monitor.epoch:
            raise ConfigError("Refresh the console page to restore source links.")
        record = monitor.source(ref)
        if record is None:
            raise ConfigError("Choose a recorded source.")
        return record

    def save_captured_source(self, request):
        monitor = self.server.monitoring()
        ref = request.get("ref")
        row = self.monitor_record(monitor, ref, request.get("epoch"))
        record = row["record"]
        run_id = request.get("run_id")
        if not ref.startswith("r") or run_id != record.get("run_id") or record["outcome"] != "SUCCESS":
            raise ConfigError("Choose a successful run with retained source.")
        capture = CaptureStore(monitor.path).sources([run_id]).get(run_id)
        if capture is None:
            raise ConfigError("The source is no longer retained.")
        proposal = (request.get("name"), request.get("description"), request.get("input_schema"),
                    request.get("source", capture["text"]))
        configuration = self.server.configuration
        if _contains_secret(list(proposal), configuration.secrets):
            raise ConfigError("Remove sensitive data before submitting for review.")
        proposer = request.get("operator", "Console operator")
        if _contains_secret(proposer, configuration.secrets):
            raise ConfigError("Enter a proposer label without sensitive data.")
        source_run = {key: record[key] for key in ("outcome", "started_at", "ended_at")}
        return configuration.host.propose_worklet(*proposal, None, proposed_by=proposer, source_run=source_run)

    def recording_action(self, action, request):
        monitor = self.server.monitoring()
        configuration = self.server.configuration
        store = Recordings(monitor.path)
        secrets = configuration.secrets | configuration.host.capture_secrets
        if action == "record_selected":
            refs = request.get("refs")
            if not isinstance(refs, list) or not 1 <= len(refs) <= 100:
                raise ConfigError("Select between one and 100 runs.")
            rows = []
            for ref in refs:
                row = self.monitor_record(monitor, ref, request.get("epoch"))
                if not ref.startswith("r"):
                    raise ConfigError("Select runs from the Runs page.")
                rows.append(row["record"])
            runs = {row["run_id"]: row for row in rows}
            ordered = sorted(runs.values(), key=lambda row: row["started_at"])
            classes = {cap.id: cap.classification for cap, _ in configuration.host.catalog(None)}
            recording = store.select(ordered, secrets, classes=classes,
                                     capture_servers=self.server.capture_servers())
        elif action == "read_recording":
            recording = store.get(request.get("recording"), secrets)
        elif action == "start_recording":
            return store.start(request.get("session"), request.get("name"), request.get("goal"), secrets)
        elif action == "stop_recording":
            recording = store.close(request.get("session"), secrets=secrets)
        else:
            proposal = [request.get(key) for key in ("name", "description", "input_schema", "source")]
            proposer = request.get("operator", "Console operator")
            if _contains_secret([*proposal, proposer], secrets):
                raise ConfigError("Remove sensitive data before submitting for review.")
            if not isinstance(request.get("recording"), str):
                raise ConfigError("Choose a recording for this proposal.")
            return configuration.host.propose_worklet(*proposal, None, proposed_by=proposer,
                                                       recording=request["recording"])
        return {"recording": recording, "draft": draft(recording)}

    def do_POST(self):
        if self.path not in {"/api/config", "/api/credentials", "/api/mcpxy"}:
            self.reply(404, {"error": "Use a console change endpoint."})
            return
        origins = self.headers.get_all("Origin", [])
        expected = ["http://" + self.headers["Host"]]
        if ((origins or self.path in {"/api/credentials", "/api/mcpxy"}) and origins != expected
                or self.headers.get("Sec-Fetch-Site") not in {None, "same-origin"}):
            self.reply(403, {"error": "Submit changes from the console origin."})
            return
        tokens = self.headers.get_all("X-Wyrit-Token", [])
        if len(tokens) != 1 or not compare_digest(tokens[0].encode(), self.server.change_token.encode()):
            self.reply(403, {"error": "Refresh the console and try again."})
            return
        try:
            lengths = self.headers.get_all("Content-Length", [])
            if (self.headers.get_content_type() != "application/json" or self.headers.get("Transfer-Encoding")
                    or len(lengths) != 1 or not 0 < int(lengths[0]) <= MAX_BODY):
                raise ValueError
            request = json.loads(self.rfile.read(int(lengths[0])))
            if not isinstance(request, dict):
                raise ValueError
        except (ValueError, RecursionError, TimeoutError):
            self.reply(400, {"error": "Send a JSON object within the request size limit."})
            return
        if self.server.demo and self.path != "/api/config":
            self.reply(403, {"error": "Credential and MCPxy changes are disabled in the demo."})
        elif self.path == "/api/credentials":
            self.run_configuration(lambda: self.server.configuration.credentials.apply(request))
        elif self.path == "/api/mcpxy":
            self.run_configuration(lambda: self.server.configuration.mcpxy.apply(request))
        else:
            self.run_configuration(lambda: self.apply(request))

    def apply(self, request):
        action = request.get("action")
        if action in ("record_selected", "start_recording", "stop_recording", "read_recording",
                      "propose_recording"):
            return self.recording_action(action, request)
        if action == "save_captured_source":
            return self.save_captured_source(request)
        if action in {"approve_worklet", "reject_worklet", "retire_worklet", "restore_worklet",
                      "revoke_worklet", "delete_worklet"}:
            if action == "delete_worklet" and request.get("confirm") is not True:
                raise ConfigError("Confirm the deletion.")
            configuration = self.server.configuration
            configuration.host.change_worklet(
                action.removesuffix("_worklet"), request.get("name"), request.get("revision"),
                request.get("operator"), configuration.secrets,
            )
            return {"message": "File updated."}
        if request.get("action") == "capture_status":
            servers = self.server.capture_servers()
            store = CaptureStore(self.server.configuration.host.ledger_path)
            settings = store.settings()
            sources = store.source_policies()
            return {"servers": [{"name": key[0], "namespace": key[1], "seconds": settings.get(key, 0),
                                 "source_seconds": sources.get(key, (DEFAULT_SOURCE_SECONDS, None))[0]}
                                for key in servers]}
        if request.get("action") in {"capture", "capture_source"}:
            key = request.get("name"), request.get("namespace")
            if key not in self.server.capture_servers():
                raise ConfigError("Select a configured server.")
            store = CaptureStore(self.server.configuration.host.ledger_path)
            if request["action"] == "capture_source":
                store.configure_source(key, request.get("seconds"))
            else:
                store.configure(key, request.get("seconds"))
            return {"message": "Capture settings saved."}
        if self.server.demo and action != "write_policies":
            raise ConfigError("Only write settings can be changed for demo servers.")
        return self.server.configuration.apply(request)

    def run_configuration(self, operation):
        with self.server.configuration.lock:
            try:
                result = operation()
            except ConfigError as error:
                self.reply(400, {"error": str(error)})
            except (TypeError, ValueError, AttributeError, KeyError, OverflowError, RecursionError):
                self.reply(400, {"error": "Check the configuration fields and try again."})
            except (OSError, RuntimeError, StorageError):
                self.reply(500, {"error": "The console could not read or update its files. Check file access and try again."})
            else:
                self.reply(200, result)


def config_identity(path):
    return sha256(str(path.resolve()).encode()).hexdigest()


def main(argv=None, *, open_browser=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--port", type=int, default=4790)
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    # The downstream SDK can log URLs, protocol payloads and transport exceptions.
    logging.disable(logging.CRITICAL)
    try:
        path = args.config.resolve()
        with configured_host(path) as host, ConsoleServer(path, host, args.port) as server:
            print(f"Wyrit console at http://127.0.0.1:{args.port}", flush=True)
            if open_browser and not webbrowser.open(f"http://127.0.0.1:{args.port}", new=2):
                print(f"Open http://127.0.0.1:{args.port} in your browser.")
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except ConfigError:
        parser.exit(1, "Check the TOML configuration and required environment variables.\n")
    except OSError:
        parser.exit(1, "Could not start the console. Check the port and configuration path.\n")


if __name__ == "__main__":
    main()
