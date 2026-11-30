"""File-backed reviewed scripts."""

from datetime import datetime, timezone
from difflib import unified_diff
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile

from .capabilities import _ID
from .capture import contains_credential
from .host_config import ConfigError
from .invocation import MESSAGE_BYTES, _check_value, _unique_object, encode
from .mcp_adapter import _contains_secret, _validator

_NAME = re.compile(r"[a-z][a-z0-9-]{0,63}")
_DIGEST = re.compile(r"[0-9a-f]{64}")
_FILE_BYTES = 256 * 1024
REVIEW_STATES = frozenset({"pending", "unapproved", "stale"})


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=True, allow_nan=False).encode()).hexdigest()


def source_digest(worklet):
    return digest([worklet[key] for key in ("source", "input_schema", "capabilities")])


def capability_record(capability):
    return {"schema_digest": digest(capability.input_schema), "class": capability.classification}


def _check_schema(schema):
    from jsonschema.exceptions import SchemaError

    try:
        _validator(schema)
    except SchemaError as error:
        raise ValueError("Invalid worklet schema") from error


def _content(data, name, secrets, check_schema):
    if (not isinstance(data, dict) or data.get("name") != name
            or not isinstance(data.get("description"), str) or not data["description"].strip()
            or not isinstance(data.get("source"), str) or not data["source"].strip()
            or len(encode(data["source"])) >= MESSAGE_BYTES
            or not isinstance(data.get("input_schema"), dict)
            or not isinstance(data.get("capabilities"), dict)):
        raise ValueError("Invalid worklet definition")
    data["description"].encode("utf-8")
    data["source"].encode("utf-8")
    _check_value(data)
    if contains_credential(data) or _contains_secret(data, secrets):
        raise ValueError("Worklet contains sensitive data")
    check_schema(data["input_schema"])
    for key, record in data["capabilities"].items():
        if (not _ID.fullmatch(key) or not isinstance(record, dict)
                or record.keys() != {"class", "schema_digest"}
                or record["class"] not in ("read", "write")
                or not isinstance(record["schema_digest"], str)
                or not _DIGEST.fullmatch(record["schema_digest"])):
            raise ValueError("Invalid worklet capability record")


def _read(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("Expected a regular worklet file")
        raw = stream.read(_FILE_BYTES + 1)
    if len(raw) > _FILE_BYTES:
        raise ValueError("Worklet file too large")
    return raw, json.loads(raw, object_pairs_hook=_unique_object)


def _approved(data):
    approval = data.get("approval")
    if not isinstance(approval, dict):
        return False
    operator = approval.get("approved_by")
    timestamp = approval.get("approved_at")
    if not isinstance(operator, str) or not operator.strip() or not isinstance(timestamp, str):
        return False
    try:
        checked = datetime.fromisoformat(timestamp)
    except ValueError:
        return False
    return checked.utcoffset() is not None and approval.get("source_digest") == source_digest(data)


def _state(data, capabilities):
    if "reviews" in data:
        reviews = data["reviews"]
        review = reviews[-1] if isinstance(reviews, list) and reviews else None
        if not isinstance(review, dict) or review.get("action") not in (
                "approve", "reject", "retire", "restore", "revoke"):
            return "unapproved", "Worklet review record is invalid."
        if review["action"] == "reject":
            return "rejected", "The operator rejected this worklet."
        if review["action"] == "retire":
            return "retired", "The operator retired this worklet."
        if review["action"] in {"restore", "revoke"}:
            return "pending", None
    if "approval" not in data:
        return "pending", None
    if not _approved(data):
        return "unapproved", "Worklet content or approval changed."
    changes = []
    for key, record in sorted(data["capabilities"].items()):
        if key not in capabilities:
            changes.append(f"Capability {key} is unavailable.")
            continue
        current = capability_record(capabilities[key])
        if current["class"] != record["class"]:
            changes.append(f"Capability {key} classification changed from {record['class']} to {current['class']}.")
        if current["schema_digest"] != record["schema_digest"]:
            changes.append(f"Capability {key} input schema changed.")
    if changes:
        return "stale", " ".join(changes)
    return "runnable", None


def scan(source, *, occurrences=False):
    node = shutil.which("node")
    if node is None:
        raise ConfigError("Node.js is required to validate worklet source.")
    try:
        checked = subprocess.run(
            [node, "--permission", "--expose-internals", "-e",
             Path(__file__).with_name("worklet_scan.cjs").read_text(encoding="utf-8")],
            input=source, text=True, capture_output=True, timeout=3, env={}, cwd="/",
        )
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        raise ConfigError("Could not validate worklet source.") from None
    if checked.returncode != 0:
        raise ConfigError('Use valid JavaScript with direct tools.call("literal-id", arguments) calls.')
    calls = json.loads(checked.stdout)
    return calls if occurrences else sorted(set(calls))


def _write(path, raw, *, new=False):
    if len(raw) > _FILE_BYTES:
        raise ConfigError("Worklet file is too large.")
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".wyrit-", delete=False) as stream:
        staged = Path(stream.name)
        try:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
            if new:
                os.link(staged, path)
            else:
                os.replace(staged, path)
        finally:
            staged.unlink(missing_ok=True)


def _review_revision(raw, data, capabilities):
    return digest([sha256(raw).hexdigest(), {
        key: capability_record(capabilities[key]) if key in capabilities else None
        for key in data["capabilities"]
    }])


def _pretty(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()


def _review_lines(raw):
    data = json.loads(raw)
    source = data.pop("source")
    data.pop("approval", None)
    data.pop("reviews", None)
    return [*_pretty(data).decode().splitlines(), "", "JavaScript", *source.split("\n")]


class Worklets:
    """Access the configured directory under the host's admission lock."""

    def __init__(self, directory=None, *, scanner=scan, check_schema=_check_schema):
        self.directory = directory
        self.reviewed = {}
        self.scan = scanner
        self.check_schema = check_schema

    def path(self, name):
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            raise ConfigError("Use a worklet name matching [a-z][a-z0-9-]{0,63}.")
        if self.directory is None:
            raise ConfigError("Configure worklets_path to use worklets.")
        return self.directory / (name + ".json")

    def get(self, name, capabilities, secrets):
        return self._entry(self.path(name), capabilities, secrets)

    def entries(self, capabilities, secrets, *, details=False):
        if self.directory is None:
            return []
        return [
            entry for path in sorted(self.directory.glob("*.json")) if _NAME.fullmatch(path.stem)
            if (entry := self._entry(path, capabilities, secrets, details=details)) is not None
        ]

    def _entry(self, path, capabilities, secrets, *, details=False):
        name = path.stem
        try:
            raw, data = _read(path)
            _content(data, name, secrets, self.check_schema)
            state, reason = _state(data, capabilities)
            if _approved(data):
                self.reviewed[name] = raw
            entry = {**data, "state": state, "reason": reason,
                     "revision": _review_revision(raw, data, capabilities)}
            if details:
                entry["current_capabilities"] = {
                    key: capability_record(capabilities[key]) if key in capabilities else None
                    for key in data["capabilities"]
                }
            if details and state == "unapproved":
                previous = self.reviewed.get(name)
                if previous is None:
                    try:
                        prior_raw, prior_data = _read(path.with_suffix(".json.approved"))
                        _content(prior_data, name, secrets, self.check_schema)
                        if _approved(prior_data):
                            previous = prior_raw
                    except (OSError, ValueError, RecursionError):
                        pass
                if previous is not None:
                    diff = "\n".join(unified_diff(_review_lines(previous), _review_lines(raw),
                                                  "approved", "current", lineterm=""))
                    if not contains_credential(diff) and not _contains_secret(diff, secrets):
                        entry["diff"] = diff
            return entry
        except FileNotFoundError:
            return None
        except (OSError, ValueError, RecursionError):
            return {"name": name, "state": "unapproved",
                    "reason": "Worklet file is invalid or contains sensitive data."}

    def propose(self, name, description, input_schema, source, capabilities, secrets, *,
                proposed_by="Unknown proposer", source_run=None, recording=None, proposer_note=None):
        path = self.path(name)
        if path.exists() or path.is_symlink():
            raise ConfigError("A worklet file with that name already exists.")
        data = {"name": name, "description": description, "input_schema": input_schema,
                "source": source, "capabilities": {}}
        if (not isinstance(proposed_by, str) or not proposed_by.strip()
                or len(proposed_by) > 200 or contains_credential(proposed_by)
                or _contains_secret(proposed_by, secrets)):
            raise ConfigError("Enter a proposer label without sensitive data.")
        data["proposal"] = {"proposed_by": proposed_by.strip(),
                            "proposed_at": datetime.now(timezone.utc).isoformat()}
        if source_run is not None:
            data["proposal"]["source_run"] = source_run
        if recording is not None:
            data["proposal"]["recording"] = recording
        if proposer_note is not None:
            if not isinstance(proposer_note, str) or len(proposer_note) > 2000:
                raise ConfigError("Enter a proposer's note of at most 2,000 characters.")
            data["proposal"]["proposer_note"] = proposer_note
        try:
            _content(data, name, secrets, self.check_schema)
        except (ValueError, RecursionError):
            raise ConfigError("Invalid worklet source, description or input schema.") from None
        for key in self.scan(source):
            if key not in capabilities:
                raise ConfigError("A declared call targets an unavailable capability.")
            data["capabilities"][key] = capability_record(capabilities[key])
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            _write(path, _pretty(data), new=True)
        except FileExistsError:
            raise ConfigError("A worklet file with that name already exists.") from None
        result = {"name": name, "state": "pending"}
        if recording is not None:
            result["recording"] = recording
        return result

    def change(self, action, name, revision, operator, capabilities, secrets):
        path = self.path(name)
        raw, data = _read(path)
        _content(data, name, secrets, self.check_schema)
        if _review_revision(raw, data, capabilities) != revision:
            raise ConfigError("The worklet changed. Reload the page and review it again.")
        if action == "delete":
            path.unlink()
            self.reviewed.pop(name, None)
            path.with_suffix(".json.approved").unlink(missing_ok=True)
            return
        state, _ = _state(data, capabilities)
        permitted = {
            "approve": REVIEW_STATES,
            "reject": REVIEW_STATES,
            "retire": {"runnable", "stale"},
            "restore": {"retired", "rejected"},
            "revoke": {"runnable", "stale", "unapproved"},
        }
        if state not in permitted.get(action, ()):
            raise ConfigError(f"Cannot {action} a worklet in state {state}.")
        if action != "revoke" or operator is not None:
            if (not isinstance(operator, str) or not operator.strip() or len(operator) > 200
                    or contains_credential(operator) or _contains_secret(operator, secrets)):
                raise ConfigError("Enter an operator label without sensitive data.")
        operator = operator.strip() if operator is not None else "Console operator"
        timestamp = datetime.now(timezone.utc).isoformat()
        reviews = data.get("reviews", [])
        if not isinstance(reviews, list):
            raise ConfigError("Repair the invalid worklet review history before making changes.")
        data["reviews"] = [*reviews, {
            "action": action, "operator": operator, "revision": revision, "at": timestamp,
        }]
        if action == "approve":
            if set(self.scan(data["source"])) != data["capabilities"].keys():
                raise ConfigError("Review the file and declare exactly the capabilities used by the source.")
            for key in data["capabilities"]:
                if key not in capabilities:
                    raise ConfigError(f"Capability {key} is unavailable.")
            data["capabilities"] = {key: capability_record(capabilities[key])
                                    for key in data["capabilities"]}
            data["approval"] = {"approved_at": timestamp, "approved_by": operator,
                                "revision": revision, "source_digest": source_digest(data)}
        else:
            data.pop("approval", None)
        current, _ = _read(path)
        if current != raw:
            raise ConfigError("The worklet changed. Reload the page and review it again.")
        updated = _pretty(data)
        _write(path.with_suffix(".json.bak"), raw)
        _write(path, updated)
        if action == "approve":
            self.reviewed[name] = updated
            try:
                _write(path.with_suffix(".json.approved"), updated)
            except OSError:
                # The approved file is already committed. Keep the diff baseline in memory.
                pass
