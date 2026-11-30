"""Store session recordings and build worklet drafts."""

from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from functools import wraps
import json
import re
import sqlite3
from time import sleep
from uuid import uuid4

from .capture import CaptureStore, DEFAULT_SOURCE_SECONDS, contains_credential
from .host_config import ConfigError
from .ledger import open_ledger
from .mcp_adapter import _contains_secret
from .worklets import scan

LIMIT = 3600
LEASE = 20
STOP_NOTICES = {
    "idle limit": "Recording stopped after reaching the 60-minute limit.",
    "session ended": "Recording stopped because the session ended.",
}


def busy(error):
    code = getattr(error, "sqlite_errorcode", None)
    if code is not None:
        return code & 255 in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
    return str(error) in {"database is locked", "database table is locked", "database is busy"}


def retry_busy(method):
    @wraps(method)
    def attempt(*args, **kwargs):
        for delay in (0.02, 0.05, None):
            try:
                return method(*args, **kwargs)
            except sqlite3.OperationalError as error:
                if delay is None or not busy(error):
                    raise
                sleep(delay)
    return attempt


def redact(value, secrets):
    if isinstance(value, dict):
        cleaned = {}
        changed = False
        for key, item in value.items():
            if contains_credential(key) or _contains_secret(key, secrets):
                changed = True
                continue
            cleaned[key], removed = redact(item, secrets)
            changed |= removed
        return cleaned, changed
    if isinstance(value, list):
        items = [redact(item, secrets) for item in value]
        return [item for item, _ in items], any(removed for _, removed in items)
    if contains_credential(value) or _contains_secret(value, secrets):
        return None, True
    return value, False


class Recordings(CaptureStore):
    @contextmanager
    def _recovery(self, write=False):
        # Keep metadata available when the capture database is busy with a writer.
        path = self.path.with_suffix(".recovery.sqlite3")
        if not write and not path.exists():
            yield None
            return
        with open_ledger(path):
            with closing(sqlite3.connect(path, timeout=0.25)) as db, db:
                if write:
                    db.execute("PRAGMA secure_delete = ON")
                    db.execute("BEGIN IMMEDIATE")
                    db.execute("""CREATE TABLE IF NOT EXISTS events (
                        recording TEXT, kind TEXT, value TEXT, at REAL, expires REAL,
                        PRIMARY KEY (recording, kind, value))""")
                    db.execute("DELETE FROM events WHERE expires <= ?", (self.clock(),))
                if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'events'").fetchone():
                    yield db
                else:
                    yield None

    @retry_busy
    def _event(self, recording, kind, value, at, expires):
        with self._recovery(write=True) as db:
            return db.execute("INSERT OR IGNORE INTO events VALUES (?, ?, ?, ?, ?)",
                              (recording, kind, value, at, expires)).rowcount == 1

    def _events(self, recording, kind):
        with self._recovery() as db:
            if db is None:
                return []
            return db.execute("""SELECT value, at FROM events WHERE recording = ? AND kind = ?
                                 AND expires > ? ORDER BY at, rowid""",
                              (recording, kind, self.clock())).fetchall()

    def mark_missing(self, recording, run, position):
        self._event(recording, "missing", run, position, position + DEFAULT_SOURCE_SECONDS)

    @retry_busy
    def heartbeat(self, session):
        with self._database(create=True) as db:
            now = self.clock()
            db.execute("BEGIN IMMEDIATE")
            self._close_idle(db, now)
            db.execute("INSERT OR REPLACE INTO recording_sessions VALUES (?, ?)", (session, now + LEASE))

    def _close_idle(self, db, now):
        db.execute("""INSERT OR IGNORE INTO recording_closures
                   SELECT r.id, CASE WHEN r.started + ? <= coalesce(s.until, ?)
                   THEN 'idle limit' ELSE 'session ended' END
                   FROM recordings r LEFT JOIN recording_sessions s ON r.session = s.id
                   WHERE r.closed IS NULL AND (r.started + ? <= ? OR s.until IS NULL OR s.until <= ?)""",
                   (LIMIT, now, LIMIT, now, now))
        db.execute("""UPDATE recordings SET closed = min(started + ?, coalesce(
                       (SELECT until FROM recording_sessions WHERE id = session), ?), ?)
                       WHERE closed IS NULL AND (started + ? <= ? OR NOT EXISTS
                       (SELECT 1 FROM recording_sessions WHERE id = session AND until > ?))""",
                   (LIMIT, now, now, LIMIT, now, now))

    def _session_rows(self, db, session, now):
        return db.execute("""SELECT r.id, r.started, s.until, r.closed, r.expires
                FROM recordings r LEFT JOIN recording_sessions s ON r.session = s.id
                WHERE r.session = ? AND r.expires > ? ORDER BY r.started DESC, r.rowid DESC""",
                (session, now))

    def _closure(self, db, recording, started, until, closed, now):
        recovered = self._events(recording, "closed")
        if recovered:
            reason, at = recovered[0]
            return at, reason
        if closed is None:
            until = now if until is None else until
            cutoff = min(started + LIMIT, until)
            if cutoff > now:
                return None, None
            return cutoff, "idle limit" if started + LIMIT <= until else "session ended"
        if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'recording_closures'").fetchone():
            row = db.execute("SELECT reason FROM recording_closures WHERE recording = ?", (recording,)).fetchone()
            if row:
                return closed, row[0]
        return closed, "stopped"

    def _active(self, db, session, now):
        for recording, started, until, closed, expires in self._session_rows(db, session, now):
            if closed is None and self._closure(db, recording, started, until, closed, now)[0] is None:
                return recording, expires
        return None

    def _last_auto_closed(self, db, session, now):
        row = next(self._session_rows(db, session, now), None)
        if row:
            recording, started, until, closed, _ = row
            _, reason = self._closure(db, recording, started, until, closed, now)
            if reason in STOP_NOTICES:
                return recording
        return None

    def sessions(self):
        now = self.clock()
        with self._database() as db:
            if db is None or not db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name = 'recording_sessions'").fetchone():
                return []
            result = []
            for (session,) in db.execute("SELECT id FROM recording_sessions WHERE until > ? ORDER BY id", (now,)):
                active = self._active(db, session, now)
                result.append({"id": session, "recording": active[0] if active else None})
            return result

    def finished(self, secrets=()):
        now = self.clock()
        with self._database() as db:
            if db is None or not db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name = 'recordings'").fetchone():
                return []
            rows = db.execute("""SELECT r.id, r.name, r.started, s.until, r.closed
                    FROM recordings r LEFT JOIN recording_sessions s ON r.session = s.id
                    WHERE r.expires > ? ORDER BY r.started DESC, r.rowid DESC""", (now,))
            result = []
            for recording, name, started, until, closed in rows:
                if self._closure(db, recording, started, until, closed, now)[0] is not None:
                    result.append({"id": recording, "name": redact(name, secrets)[0]})
                    if len(result) == 20:
                        break
            return result

    @retry_busy
    def start(self, session, name, goal, secrets=()):
        if (not all(isinstance(value, str) and 0 < len(value.strip()) <= 1000 for value in (name, goal))
                or any(redact(value, secrets)[1] for value in (name, goal))):
            raise ConfigError("Enter a name and goal without sensitive data.")
        now, recording = self.clock(), uuid4().hex
        with self._database(create=True) as db:
            db.execute("BEGIN IMMEDIATE")
            self._close_idle(db, now)
            if not db.execute("SELECT 1 FROM recording_sessions WHERE id = ? AND until > ?",
                              (session, now)).fetchone():
                raise ConfigError("That session has ended.")
            if self._active(db, session, now):
                raise ConfigError("A recording is already open for this session.")
            db.execute("INSERT INTO recordings VALUES (?, ?, ?, ?, ?, NULL, ?)",
                       (recording, session, name, goal, now, now + DEFAULT_SOURCE_SECONDS))
        return {"id": recording, "name": name, "goal": goal}

    @retry_busy
    def _close(self, session, ending):
        now = self.clock()
        with self._database(create=True) as db:
            db.execute("BEGIN IMMEDIATE")
            self._close_idle(db, now)
            active = self._active(db, session, now)
            recording = active[0] if active else self._last_auto_closed(db, session, now)
            if active:
                db.execute("UPDATE recordings SET closed = ? WHERE id = ?", (now, active[0]))
                db.execute("INSERT INTO recording_closures VALUES (?, ?)",
                           (active[0], "session ended" if ending else "stopped"))
            if ending:
                db.execute("DELETE FROM recording_sessions WHERE id = ?", (session,))
        return recording

    def close(self, session, *, ending=False, secrets=()):
        try:
            recording = self._close(session, ending)
        except sqlite3.OperationalError as error:
            if not busy(error):
                raise
            now = self.clock()
            with self._database() as db:
                if db is None:
                    raise
                active = self._active(db, session, now)
                recording = active[0] if active else self._last_auto_closed(db, session, now)
            if active:
                self._event(recording, "closed", "session ended" if ending else "stopped", now, active[1])
        if ending:
            return None
        if recording is None:
            raise ConfigError("There is no open recording for this session.")
        return self.get(recording, secrets)

    @retry_busy
    def _admit(self, session, run):
        now = self.clock()
        with self._database(create=True) as db:
            db.execute("BEGIN IMMEDIATE")
            self._close_idle(db, now)
            active = self._active(db, session, now)
            if active:
                db.execute("INSERT INTO recording_links VALUES (?, ?, ?, 1)", (active[0], now, run))
        return now, active[0] if active else None

    def admit(self, session, run):
        try:
            return self._admit(session, run)
        except sqlite3.OperationalError as error:
            if not busy(error):
                raise
            now = self.clock()
            with self._database() as db:
                active = self._active(db, session, now) if db is not None else None
            if active:
                self.mark_missing(active[0], run, now)
            return None, None

    @retry_busy
    def notice(self, session, before=None):
        now = self.clock()
        with self._database() as db:
            if db is None or not db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name = 'recordings'").fetchone():
                return None
            for recording, started, until, closed, expires in self._session_rows(db, session, now):
                at, reason = self._closure(db, recording, started, until, closed, now)
                if (reason in STOP_NOTICES and (before is None or at <= before)
                        and self._event(recording, "notice", "", now, expires)):
                    return STOP_NOTICES[reason]
        return None

    @retry_busy
    def get(self, recording, secrets=(), *, allow_open=False):
        if not isinstance(recording, str) or not re.fullmatch(r"[a-f0-9]{32}", recording):
            raise ConfigError("The recording does not exist or has expired.")
        now = self.clock()
        with self._database() as db:
            row = None
            if db is not None and db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name = 'recordings'").fetchone():
                row = db.execute("""SELECT r.name, r.goal, r.started, s.until, r.closed FROM recordings r
                         LEFT JOIN recording_sessions s ON r.session = s.id
                         WHERE r.id = ? AND r.expires > ?""", (recording, now)).fetchone()
            if row is None:
                raise ConfigError("The recording does not exist or has expired.")
            name, goal, started, until, closed = row
            closed, reason = self._closure(db, recording, started, until, closed, now)
            if closed is None and not allow_open:
                raise ConfigError("Stop the recording before making a worklet.")
            links = {run: (at, data, pending) for run, at, data, pending in db.execute(
                """SELECT links.run, links.position, steps.data, links.pending FROM recording_links links
                LEFT JOIN recording_steps steps ON steps.run = links.run AND steps.expires > ?
                WHERE links.recording = ? ORDER BY links.position, links.rowid""", (now, recording))}
        for run, position in self._events(recording, "missing"):
            if run not in links or links[run][1] is None:
                links[run] = (position, None, False)
        steps, missing = [], []
        for run, (_, data, pending) in sorted(links.items(), key=lambda item: item[1][0]):
            if data:
                steps.append(self.safe_step(json.loads(data), secrets))
            else:
                pending = pending and closed is None
                if not pending:
                    missing.append(run)
                steps.append({"run_id": run, "outcome": "Pending" if pending else "Unavailable",
                              "source": None, "calls": []})
        return {"id": recording, "name": redact(name, secrets)[0], "goal": redact(goal, secrets)[0],
                "steps": steps, "started_at": started, "closed_at": closed, "close_reason": reason,
                "notice": STOP_NOTICES.get(reason), "incomplete": bool(missing), "missing_runs": missing}

    @staticmethod
    def safe_step(step, secrets):
        for call in step["calls"]:
            call["arguments"], removed = redact(call.get("arguments"), secrets)
            call["redacted"] = call.get("redacted", False) or removed
            call["capability"], hidden = redact(call.get("capability"), secrets)
            call["code"], hidden_code = redact(call.get("code"), secrets)
            call["redacted"] |= hidden or hidden_code
        step["source"], removed = redact(step["source"], secrets)
        step["redacted"] = step.get("redacted", False) or removed
        return step

    @retry_busy
    def save_step(self, step, servers, policies, payload_policies, recording, position, secrets):
        step = self.safe_step(step, secrets)
        now = self.clock()
        run = step["run_id"]
        with self._database(create=True) as db:
            db.execute("BEGIN IMMEDIATE")
            retention = DEFAULT_SOURCE_SECONDS
            for server in servers:
                if redact(list(server), secrets)[1]:
                    retention = 0
                    break
                key = json.dumps(server)
                current = db.execute("SELECT seconds, epoch FROM source_settings WHERE server = ?",
                                     (key,)).fetchone() or (DEFAULT_SOURCE_SECONDS, None)
                if current != policies.get(server, (DEFAULT_SOURCE_SECONDS, None)):
                    retention = 0
                retention = min(retention, current[0])
            if not recording:
                for server in servers:
                    current = db.execute("SELECT seconds, epoch FROM settings WHERE server = ?",
                                         (json.dumps(server),)).fetchone()
                    if current is not None and current == payload_policies.get(server):
                        retention = min(retention, max(0, position + current[0] - now))
                    else:
                        namespace = server[1]
                        for call in step["calls"]:
                            if (call["capability"] or "").rpartition(".")[0] == namespace:
                                call["arguments"] = None
                                call["arguments_available"] = False
            if retention:
                db.execute("INSERT INTO recording_steps VALUES (?, ?, ?, ?, ?, ?)",
                           (run, now, now + retention, json.dumps(step),
                            json.dumps(sorted(map(json.dumps, servers))), bool(recording)))
            if recording:
                db.execute("UPDATE recording_links SET pending = 0 WHERE recording = ? AND run = ?",
                           (recording, run))

    @retry_busy
    def select(self, rows, secrets=(), *, classes=None, capture_servers=()):
        classes = classes or {}
        server_keys = {json.dumps(server) for server in capture_servers}
        now, recording = self.clock(), uuid4().hex
        with self._database(create=True) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO recordings VALUES (?, NULL, ?, ?, ?, ?, ?)",
                       (recording, "Selected runs", "Make a worklet from these runs",
                        now, now, now + DEFAULT_SOURCE_SECONDS))
            for position, row in enumerate(rows):
                run = row["run_id"]
                source = db.execute("SELECT source, expires, servers FROM sources WHERE run = ? AND expires > ?",
                                    (run, now)).fetchone()
                if source and not redact(source[2], secrets)[1] and not db.execute(
                        "SELECT 1 FROM recording_steps WHERE run = ? AND expires > ?",
                        (run, now)).fetchone():
                    step = {"run_id": run, "source": source[0], "outcome": row["outcome"],
                            "calls": [{"capability": call.get("capability"), "code": call.get("code", call["outcome"]),
                                       "outcome": call["outcome"], "arguments_available": False}
                                      for call in row["actions"]]}
                    calls = defaultdict(list)
                    payloads = defaultdict(list)
                    for call in step["calls"]:
                        capability = call["capability"]
                        call["class"] = classes.get(capability)
                        calls[capability].append(call)
                    for server, expires, payload in db.execute(
                            "SELECT server, expires, data FROM payloads WHERE run = ? AND expires > ? ORDER BY id",
                            (run, now)):
                        if server in server_keys:
                            data = json.loads(payload)
                            if "arguments" in data:
                                payloads[data.get("capability")].append((expires, data))
                    expiry = source[1]
                    for capability, captured in payloads.items():
                        matching = calls[capability]
                        if len(matching) != len(captured) or any(
                            (call["outcome"] == "SUCCEEDED") != ("result" in data)
                            for call, (_, data) in zip(matching, captured)
                        ):
                            continue
                        for call, (expires, data) in zip(matching, captured):
                            call.update(arguments=data["arguments"], arguments_available=True)
                            expiry = min(expiry, expires)
                    db.execute("INSERT OR REPLACE INTO recording_steps VALUES (?, ?, ?, ?, ?, 0)",
                               (run, now, expiry, json.dumps(self.safe_step(step, secrets)), source[2]))
                db.execute("INSERT INTO recording_links VALUES (?, ?, ?, 0)", (recording, position, run))
        return self.get(recording, secrets)


_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean",
          list: "array", dict: "object", type(None): "null"}


def _js_literal(value):
    if isinstance(value, dict):
        # A computed key keeps "__proto__" as an own property.
        return "{" + ", ".join(
            ('["__proto__"]' if key == "__proto__" else json.dumps(key)) + ": " + _js_literal(item)
            for key, item in value.items()
        ) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(map(_js_literal, value)) + "]"
    return json.dumps(value, allow_nan=False)


def draft(recording):
    source, dropped = [], []
    candidates, capabilities = {}, {}
    write_reuse_blocked = recording.get("incomplete") or any(
        step["outcome"] == "Pending" for step in recording["steps"])
    uncertain = {call["capability"] for step in recording["steps"] for call in step["calls"]
                 if call["outcome"] == "UNKNOWN" or
                 (step["outcome"] != "SUCCESS" and call["outcome"] == "SUCCEEDED")}
    for number, step in enumerate(recording["steps"], 1):
        lines = []
        for call in step["calls"]:
            capability = call["capability"]
            arguments = call.get("arguments")
            if (step["outcome"] != "SUCCESS" or step.get("redacted") or call.get("redacted")
                    or call["outcome"] != "SUCCEEDED" or not call.get("arguments_available")
                    or not capability or call.get("class") not in {"read", "write"}
                    or (call["class"] == "write" and (capability in uncertain or write_reuse_blocked))):
                continue
            values = arguments.items() if isinstance(arguments, dict) else [("value", arguments)]
            for name, value in values:
                key = json.dumps(value, sort_keys=True)
                candidate = candidates.setdefault(key, {"name": name, "type": _TYPES[type(value)],
                                                        "values": [value], "steps": []})
                if number not in candidate["steps"]:
                    candidate["steps"].append(number)
            capabilities[capability] = call["class"]
            lines.append(f"await tools.call({json.dumps(capability)}, {_js_literal(arguments)});")
        if lines:
            source.extend([f"// Recorded step {number}", *lines])
        else:
            dropped.append(number)
    script = "\n".join(source) or "return null;"
    if contains_credential(script):
        script = "return null;"
        dropped = list(range(1, len(recording["steps"]) + 1))
        capabilities.clear()
        candidates.clear()
    return {"source": script, "candidate_inputs": list(candidates.values()),
            "capabilities": capabilities, "dropped_steps": dropped,
            "incomplete": recording.get("incomplete", False), "missing_runs": recording.get("missing_runs", [])}


def review_recording(recording, source, *, scanner=scan):
    remaining = Counter(scanner(source, occurrences=True))
    reviewed = []
    for number, step in enumerate(recording["steps"], 1):
        matched = False
        if step["outcome"] == "SUCCESS" and not step.get("redacted"):
            for call in step["calls"]:
                capability = call["capability"]
                if call["outcome"] == "SUCCEEDED" and not call.get("redacted") and remaining[capability]:
                    remaining[capability] -= 1
                    matched = True
        reviewed.append({**step, "number": number, "dropped": not matched})
    return reviewed
