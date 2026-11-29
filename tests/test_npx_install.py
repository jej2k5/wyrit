import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import unittest


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = json.loads((ROOT / "package.json").read_text())
SHIM = ROOT / PACKAGE["bin"]["wyrit"]
NODE = shutil.which("node")
REPOSITORY = "https://github.com/jej2k5/wyrit"


class PackageTests(unittest.TestCase):
    def test_npm_manifest(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
        self.assertEqual(PACKAGE["name"], "wyrit")
        self.assertEqual(PACKAGE["version"], project["version"])
        self.assertEqual(set(PACKAGE["bin"]), {"wyrit"})
        self.assertTrue(SHIM.is_file())
        for field in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
            self.assertFalse(PACKAGE.get(field))
        self.assertFalse(PACKAGE.get("scripts"))


@unittest.skipUnless(NODE, "Node.js is missing from PATH")
@unittest.skipIf(os.name == "nt", "Fake installer executables use POSIX shebangs")
class ShimTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.path = self.home / "path"
        self.path.mkdir()
        self.tools = self.home / "tool bin"
        self.tools.mkdir()
        self.log = self.home / "calls.jsonl"
        self.env = {
            "HOME": str(self.home),
            "PATH": str(self.path),
            "CALL_LOG": str(self.log),
            "TOOL_BIN": str(self.tools),
        }
        (self.path / "node").symlink_to(NODE)
        (self.path / "sh").symlink_to("/bin/sh")
        self.fake("git", """
if (args[0] === 'ls-remote') process.exitCode = Number(process.env.TAG_STATUS || '2');
""")
        self.fake("uv", """
if (args[1] === 'dir') console.log(process.env.TOOL_BIN);
""")
        self.fake("wyrit", "", self.tools)
        self.fake("wyrit", "process.exitCode = 99;")
        self.client = self.home / ".cursor" / "mcp.json"
        self.client.parent.mkdir()
        self.client.write_text('{"mcpServers": {}}\n')

    def fake(self, name, body, directory=None):
        target = (directory or self.path) / name
        target.write_text(
            "#!/usr/bin/env node\n"
            "const fs = require('node:fs');\n"
            "const args = process.argv.slice(2);\n"
            f"fs.appendFileSync(process.env.CALL_LOG, JSON.stringify([{name!r}, ...args]) + '\\n');\n"
            + body
        )
        target.chmod(0o755)

    def run_shim(self, *args, answer=""):
        return subprocess.run(
            [NODE, str(SHIM), *args], cwd=self.home, env=self.env,
            input=answer, text=True, capture_output=True, timeout=10,
        )

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def assert_installed_ref(self, ref):
        self.assertIn(["uv", "tool", "install", "--reinstall-package", "wyrit", f"git+{REPOSITORY}@{ref}"],
                      self.calls())

    def test_missing_git_stops_before_uv(self):
        (self.path / "git").unlink()
        result = self.run_shim("--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("https://git-scm.com/downloads", result.stderr)
        self.assertEqual(self.calls(), [])

    def fake_uv_bootstrap(self):
        (self.path / "uv").rename(self.home / "uv-source")
        self.fake("curl", """
console.log('/bin/mkdir -p "$HOME/.local/bin"');
console.log('/bin/cp "$HOME/uv-source" "$HOME/.local/bin/uv"');
""")

    def test_missing_uv_installs_after_consent(self):
        self.fake_uv_bootstrap()
        result = self.run_shim(answer="yes\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Install uv now? [y/N]", result.stdout)
        self.assertIn('curl -LsSf https://astral.sh/uv/install.sh | sh', result.stdout)
        self.assertIn(["curl", "-LsSf", "https://astral.sh/uv/install.sh"], self.calls())
        self.assert_installed_ref("main")

    def test_yes_skips_the_uv_prompt(self):
        self.fake_uv_bootstrap()
        result = self.run_shim("--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Install uv now?", result.stdout)
        self.assertIn(["curl", "-LsSf", "https://astral.sh/uv/install.sh"], self.calls())
        self.assertIn(["wyrit", "setup", "--yes"], self.calls())

    def test_declining_uv_leaves_home_untouched(self):
        self.fake_uv_bootstrap()
        result = self.run_shim(answer="no\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Install uv now? [y/N]", result.stdout)
        self.assertIn("https://docs.astral.sh/uv/getting-started/installation/", result.stdout)
        self.assertEqual(self.calls(), [["git", "--version"]])
        self.assertFalse((self.home / ".local").exists())

    def test_explicit_ref_and_setup_arguments(self):
        setup = ["--yes", "--print", "--no-open", "--config", str(self.home / "custom config.toml")]
        result = self.run_shim("--ref", "feature/install", *setup)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([call for call in self.calls() if call[0] == "git"], [["git", "--version"]])
        self.assert_installed_ref("feature/install")
        self.assertEqual(self.calls()[-1], ["wyrit", "setup", *setup])
        self.assertIn(str(self.tools), result.stdout)
        self.assertIn("uv tool update-shell", result.stdout)
        self.assertEqual(self.client.read_text(), '{"mcpServers": {}}\n')
        self.assertEqual(sorted(self.client.parent.iterdir()), [self.client])
        self.assertFalse((self.home / ".config").exists())
        self.assertFalse(Path(setup[-1]).exists())

    def test_matching_version_tag(self):
        self.env["TAG_STATUS"] = "0"
        tag = "v" + PACKAGE["version"]
        result = self.run_shim()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(["git", "ls-remote", "--exit-code", "--tags", REPOSITORY, f"refs/tags/{tag}"],
                      self.calls())
        self.assert_installed_ref(tag)
        self.assertIn(f"Installing Wyrit from {tag}.", result.stdout)

    def test_missing_tag_uses_main(self):
        result = self.run_shim()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_installed_ref("main")
        self.assertIn("Installing Wyrit from main.", result.stdout)

    def test_tag_lookup_failure_stops_install(self):
        self.env["TAG_STATUS"] = "128"
        result = self.run_shim()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Could not check GitHub", result.stderr)
        self.assertFalse(any(call[0] == "uv" for call in self.calls()))
