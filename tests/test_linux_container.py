"""Offline checks for the Docker Linux verifier."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CONTAINER = ROOT / "examples/container"
GENERATOR = ROOT / "scripts/docker-seccomp-profile.py"
VERIFIER = ROOT / "scripts/verify-linux-container.sh"
READINESS_RULES = json.loads((CONTAINER / "seccomp-readiness-rules.json").read_text())


class LinuxContainerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.baseline = {
            "defaultAction": "SCMP_ACT_ERRNO",
            "defaultErrnoRet": 1,
            "syscalls": [{"names": ["read"], "action": "SCMP_ACT_ALLOW"}],
        }
        self.baseline_path = self.directory / "default profile.json"
        self.baseline_path.write_text(json.dumps(self.baseline))

    def generate(self, *extra):
        return subprocess.run(
            [sys.executable, GENERATOR, self.baseline_path, *extra],
            cwd=self.directory, capture_output=True, text=True,
        )

    def test_profile_appends_only_readiness_rules(self):
        expected_rules = [
            {
                "names": ["clone"],
                "action": "SCMP_ACT_ALLOW",
                "args": [{"index": 0, "value": 2080505873, "op": "SCMP_CMP_EQ"}],
            },
            {
                "names": ["unshare"],
                "action": "SCMP_ACT_ALLOW",
                "args": [{"index": 0, "value": 268435456, "op": "SCMP_CMP_EQ"}],
            },
            {
                "names": ["mount", "umount2", "pivot_root", "sethostname"],
                "action": "SCMP_ACT_ALLOW",
            },
        ]
        self.assertEqual(READINESS_RULES, expected_rules)
        result = self.generate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {
            **self.baseline,
            "syscalls": self.baseline["syscalls"] + expected_rules,
        })

    def test_profile_refuses_extra_rules(self):
        extra = self.directory / "extra.json"
        extra.write_text(json.dumps([{"names": ["mount"], "action": "SCMP_ACT_ALLOW"}]))
        result = self.generate(extra)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")

    def test_profile_refuses_allow_by_default(self):
        self.baseline_path.write_text(json.dumps({**self.baseline, "defaultAction": "SCMP_ACT_ALLOW"}))
        result = self.generate()
        self.assertEqual(result.returncode, 1)
        self.assertIn("default-deny", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_profile_refuses_missing_baseline(self):
        self.baseline_path.unlink()
        result = self.generate()
        self.assertEqual(result.returncode, 1)
        self.assertIn(self.baseline_path.name, result.stderr)
        self.assertEqual(result.stdout, "")

    def test_narrow_mode_runs_full_verifier_with_the_generated_profile(self):
        docker = self.directory / "docker"
        docker.write_text(f"""#!{sys.executable}
import json
import os
from pathlib import Path
import sys

args = sys.argv[1:]
with open(os.environ["DOCKER_CALLS"], "a") as log:
    print(json.dumps(args), file=log)
if args[0] == "info":
    print("linux")
elif args[0] == "run":
    profile = next(arg.split("=", 1)[1] for arg in args if arg.startswith("seccomp="))
    Path(os.environ["DOCKER_PROFILE"]).write_text(Path(profile).read_text())
    sys.exit(23)
""")
        docker.chmod(0o755)
        calls_path = self.directory / "calls.jsonl"
        profile_path = self.directory / "profile.json"
        result = subprocess.run(
            ["sh", VERIFIER, "--narrow", self.baseline_path.name],
            cwd=self.directory, capture_output=True, text=True,
            env={**os.environ, "PATH": f"{self.directory}{os.pathsep}{os.environ['PATH']}",
                 "TMPDIR": str(self.directory),
                 "DOCKER_CALLS": str(calls_path), "DOCKER_PROFILE": str(profile_path)},
        )
        self.assertEqual(result.returncode, 23, result.stderr)
        calls = [json.loads(line) for line in calls_path.read_text().splitlines()]
        self.assertEqual([args[0] for args in calls], ["info", "build", "run"])
        for args in calls:
            self.assertNotIn("--privileged", args)
            self.assertNotIn("seccomp=unconfined", args)
        run = calls[-1]
        seccomp = run[3]
        self.assertTrue(seccomp.startswith("seccomp="), run)
        self.assertEqual(run, [
            "run", "--rm", "--security-opt", seccomp, "--security-opt",
            "systempaths=unconfined", "wyrit-linux-verification", "scripts/verify-linux.sh",
        ])
        self.assertIn(f"{seccomp} and systempaths=unconfined", result.stdout)
        self.assertEqual(json.loads(profile_path.read_text()), {
            **self.baseline,
            "syscalls": self.baseline["syscalls"] + READINESS_RULES,
        })
        self.assertFalse(Path(seccomp.split("=", 1)[1]).exists())

    def test_dockerfile_copies_suite_inputs(self):
        # Includes files opened by the doc link check and this verifier test.
        inputs = {
            ".github/", "README.md", "bench/", "bin/", "docs/", "examples/",
            "package.json", "prompts/", "pyproject.toml", "scripts/demo.py",
            "scripts/docker-seccomp-profile.py", "scripts/verify-linux-container.sh",
            "scripts/verify-linux.sh", "src/", "tests/", "wyrit.example.toml",
        }
        sources = set()
        for line in (CONTAINER / "Dockerfile").read_text().splitlines():
            if line.startswith("COPY ") and not line.startswith("COPY --from="):
                sources.update(line.split()[1:-1])
        self.assertEqual(inputs - sources, set())
