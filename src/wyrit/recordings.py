"""Store session recordings and build worklet drafts."""

from collections import defaultdict
import json
import re
from uuid import uuid4

from .capture import CaptureStore, DEFAULT_SOURCE_SECONDS, contains_credential
from .host_config import ConfigError
from .mcp_adapter import _contains_secret

LIMIT = 3600
LEASE = 20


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
    def heartbeat(self, session):
        with self._database(create=True) as db:
            now = self.clock()
            db.execute("BEGIN IMMEDIATE")
            self._close_idle(db, now)
            db.execute("INSERT OR REPLACE INTO recording_sessions VALUES (?, ?)", (session, now + LEASE))

    def _close_idle(self, db, now):
        db.execute("""UPDATE recordings SET closed = min(started + ?, coalesce(
                       (SELECT until FROM recording_sessions WHERE id = session), ?), ?)
                       WHERE closed IS NULL AND (started + ? <= ? OR NOT EXISTS
                       (SELECT 1 FROM recording_sessions WHERE id = session AND until > ?))""",
                   (LIMIT, now, now, LIMIT, now, now))

    def sessions(self):
        now = self.clock()
        with self._database() as db:
            if db is None or not db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name = 'recording_sessions'").fetchone():
                return []
            self._close_idle(db, now)
            return [{"id": sid, "recording": rid} for sid, rid in db.execute(
                """SELECT s.id, r.id FROM recording_sessions s LEFT JOIN recordings r
                   ON r.session = s.id AND r.closed IS NULL WHERE s.until > ? ORDER BY s.id""", (now,))]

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
            if db.execute("SELECT 1 FROM recordings WHERE session = ? AND closed IS NULL",
                          (session,)).fetchone():
                raise ConfigError("A recording is already open for this session.")
            db.execute("INSERT INTO recordings VALUES (?, ?, ?, ?, ?, NULL, ?)",
                       (recording, session, name, goal, now, now + DEFAULT_SOURCE_SECONDS))
        return {"id": recording, "name": name, "goal": goal}

    def close(self, session, *, ending=False, secrets=()):
        now = self.clock()
        with self._database(create=True) as db:
            db.execute("BEGIN IMMEDIATE")
            self._close_idle(db, now)
            row = db.execute("SELECT id FROM recordings WHERE session = ? AND closed IS NULL",
                             (session,)).fetchone()
            if row:
                if not ending and db.execute(
                        "SELECT 1 FROM recording_links WHERE recording = ? AND pending = 1",
                        (row[0],)).fetchone():
                    raise ConfigError("A run is still being captured. Stop recording after it finishes.")
                db.execute("UPDATE recordings SET closed = ? WHERE id = ?", (now, row[0]))
            if ending:
                db.execute("DELETE FROM recording_sessions WHERE id = ?", (session,))
                return None
        if row is None:
            raise ConfigError("There is no open recording for this session.")
        return self.get(row[0], secrets)

    def admit(self, session, run):
        now = self.clock()
        with self._database(create=True) as db:
            db.execute("BEGIN IMMEDIATE")
            self._close_idle(db, now)
            row = db.execute("SELECT id FROM recordings WHERE session = ? AND closed IS NULL",
                             (session,)).fetchone()
            if row:
                db.execute("INSERT INTO recording_links VALUES (?, ?, ?, 1)", (row[0], now, run))
        return now, row[0] if row else None

    def get(self, recording, secrets=()):
        if not isinstance(recording, str) or not re.fullmatch(r"[a-f0-9]{32}", recording):
            raise ConfigError("The recording does not exist or has expired.")
        now = self.clock()
        with self._database(create=True) as db:
            self._close_idle(db, now)
            row = db.execute("""SELECT name, goal, closed FROM recordings
                                WHERE id = ? AND expires > ?""", (recording, now)).fetchone()
            if row is None:
                raise ConfigError("The recording does not exist or has expired.")
            if row[2] is None:
                raise ConfigError("Stop the recording before making a worklet.")
            steps = [self.safe_step(json.loads(data), secrets) if data else {
                "run_id": run, "outcome": "Unavailable", "source": None, "calls": [],
            } for run, data in db.execute("""SELECT links.run, steps.data FROM recording_links links
                LEFT JOIN recording_steps steps ON steps.run = links.run AND steps.expires > ?
                WHERE links.recording = ? ORDER BY links.position, links.rowid""", (now, recording))]
        return {"id": recording, "name": redact(row[0], secrets)[0],
                "goal": redact(row[1], secrets)[0], "steps": steps}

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
                            "calls": [{"capability": call.get("capability"), "code": call["outcome"],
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


def draft(recording):
    source, dropped = [], []
    candidates, capabilities = {}, {}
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
                    or (call["class"] == "write" and capability in uncertain)):
                continue
            values = arguments.items() if isinstance(arguments, dict) else [("value", arguments)]
            for name, value in values:
                key = json.dumps(value, sort_keys=True)
                candidate = candidates.setdefault(key, {"name": name, "type": _TYPES[type(value)],
                                                        "values": [value], "steps": []})
                if number not in candidate["steps"]:
                    candidate["steps"].append(number)
            capabilities[capability] = call["class"]
            # JSON.parse preserves an own "__proto__" property.
            lines.append(f"await tools.call({json.dumps(capability)}, JSON.parse({json.dumps(json.dumps(arguments))}));")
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
            "capabilities": capabilities, "dropped_steps": dropped}


def review_recording(recording, source):
    referenced = {int(match) for match in re.findall(r"^\s*// Recorded step (\d{1,9})\s*$", source, re.M)}
    return [{**step, "number": number, "dropped": step["outcome"] != "SUCCESS" or number not in referenced}
            for number, step in enumerate(recording["steps"], 1)]
