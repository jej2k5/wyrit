#!/bin/sh
# Run from the checkout or from an installed Wyrit environment.
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
PYTHONPATH="$root/src${PYTHONPATH:+:$PYTHONPATH}" "${PYTHON:-python3}" - <<'PY'
import hashlib
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

platform = {"darwin": "Keychain", "linux": "Secret Service"}.get(sys.platform)
if platform is None:
    print("FAIL: this checkpoint supports macOS and Linux desktop hosts.")
    sys.exit(1)

with tempfile.TemporaryDirectory() as directory:
    config = Path(directory) / "wyrit.toml"
    config.write_text('[credentials]\ndefault = "auto"\n', encoding="utf-8")
    base = [sys.executable, "-m", "wyrit.credentials", "--config", str(config)]
    name = "wyrit-checkpoint-" + secrets.token_hex(12)
    value = secrets.token_urlsafe(32).encode()
    expected = hashlib.sha256(value).hexdigest()[:8]

    def run(*args, value=None):
        return subprocess.run(base + list(args), input=value if value is not None else b"",
                              capture_output=True, timeout=60)

    stage = "write"
    passed = False
    try:
        if run("set", name, value=value).returncode == 0:
            stage = "read and fingerprint"
            listed = run("list", "--store", "auto")
            rows = [line.split("\t") for line in listed.stdout.decode().splitlines()]
            passed = listed.returncode == 0 and any(
                row[:3] == [name, "auto", expected] for row in rows
            )
    except (OSError, subprocess.SubprocessError, UnicodeError):
        pass
    finally:
        try:
            removed = run("rm", name)
            if passed:
                stage = "remove and verify"
                listed = run("list", "--store", "auto")
                passed = (removed.returncode == 0 and listed.returncode == 0
                          and (name + "\t").encode() not in listed.stdout)
        except (OSError, subprocess.SubprocessError):
            stage, passed = "remove and verify", False
    print(f"PASS: {platform} credential round trip." if passed else f"FAIL: {platform} ({stage}).")
    if not passed:
        print(f"Check desktop store access. If cleanup failed, remove the test entry {name}.")
    sys.exit(0 if passed else 1)
PY
