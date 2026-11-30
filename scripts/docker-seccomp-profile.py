#!/usr/bin/env python3
"""Append Wyrit's fixed readiness rules to a Docker default seccomp profile."""

import argparse
import json
from pathlib import Path
import sys


RULES = Path(__file__).resolve().parents[1] / "examples/container/seccomp-readiness-rules.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, help="Docker default seccomp JSON")
    args = parser.parse_args()

    try:
        profile = json.loads(args.baseline.read_text(encoding="utf-8"))
        if not isinstance(profile, dict) or profile.get("defaultAction") != "SCMP_ACT_ERRNO":
            raise ValueError("Expected a Docker default-deny seccomp baseline (SCMP_ACT_ERRNO)")
        if not isinstance(profile.get("syscalls"), list):
            raise ValueError("Expected a syscalls list in the Docker seccomp baseline")
        profile["syscalls"].extend(json.loads(RULES.read_text(encoding="utf-8")))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Could not build the narrow seccomp profile. {error}\n")
    json.dump(profile, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
