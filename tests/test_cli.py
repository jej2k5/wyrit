import contextlib
import io
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from src.wyrit import cli
from src.wyrit.cli_install import Installation


@unittest.skipIf(os.name == "nt", "Fake executables use POSIX shebangs")
class CommandTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.home = Path(directory)
        self.bin = self.home / "bin"
        self.bin.mkdir()
        self.calls = self.home / "calls.jsonl"
        self.config = self.home / "config root" / "wyrit" / "wyrit.toml"
        self.enterContext(patch.dict(os.environ, {
            "HOME": directory, "USERPROFILE": directory, "XDG_CONFIG_HOME": str(self.config.parents[1]),
            "PATH": str(self.bin), "CLI_TEST_CALLS": str(self.calls),
            "CLAUDE_CONFIG_DIR": directory, "UV_CACHE_DIR": "", "XDG_CACHE_HOME": "",
        }))
        self.info = Installation("0.1.0", "uv tool", "git+https://example.org/wyrit@old", "abcdef")
        self.enterContext(patch("src.wyrit.cli.installation", return_value=self.info))
        self.enterContext(patch("src.wyrit.cli_install.installation", return_value=self.info))
        self.cursor = self.home / ".cursor/mcp.json"
        self.desktop = self.home / "Library/Application Support/Claude/claude_desktop_config.json"
        self.claude = self.home / ".claude.json"
        self.other = {"mcpServers": {"other": {"command": "other"}}, "otherSetting": True}
        for path in [self.cursor, self.desktop, self.claude]:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(self.other), encoding="utf-8")
        self.enterContext(patch("src.wyrit.cli_clients.sys.platform", "darwin"))
        fake = """\
import json, os, sys
from pathlib import Path

name = Path(sys.argv[0]).name
args = sys.argv[1:]
if name == "uv" and args == ["cache", "dir"]:
    sys.exit(1)
with open(os.environ["CLI_TEST_CALLS"], "a") as stream:
    stream.write(json.dumps([name, *args]) + "\\n")
if name == "node":
    print("v25.8.0")
if name == "claude":
    path = Path.home() / ".claude.json"
    data = json.loads(path.read_text())
    if args[1] == "add":
        command, *arguments = args[args.index("--") + 1:]
        data["mcpServers"]["wyrit"] = {"type": "stdio", "command": command, "args": arguments}
    if args[1] == "remove":
        del data["mcpServers"]["wyrit"]
    path.write_text(json.dumps(data))
"""
        for name in ("uv", "claude", "node", "git", "wyrit"):
            executable = self.bin / name
            executable.write_text(f"#!{sys.executable}\n" + fake, encoding="utf-8")
            executable.chmod(0o700)
        self.enterContext(patch("src.wyrit.runtime.run_javascript",
                                return_value=SimpleNamespace(status="SUCCESS", value=42)))

    def invoke(self, *args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = cli.main(args)
        return code or 0, output.getvalue()

    def records(self):
        return [json.loads(line) for line in self.calls.read_text().splitlines()] if self.calls.exists() else []

    def snapshot(self):
        return {path.relative_to(self.home): path.read_bytes()
                for path in self.home.rglob("*") if path.is_file()}

    def test_setup_previews_the_installed_uv_tool_link(self):
        tool = self.home / ".local/share/uv/tools/wyrit"
        executable = tool / "bin/wyrit"
        executable.parent.mkdir(parents=True)
        (self.bin / "wyrit").rename(executable)
        (tool / "CACHEDIR.TAG").write_text("Signature: 8a477f597d28d172789f06886806bc55\n", encoding="utf-8")
        link = self.home / ".local/bin/wyrit"
        link.parent.mkdir()
        try:
            link.symlink_to(executable)
        except (NotImplementedError, OSError) as error:
            self.skipTest(f"Cannot create the installed wyrit symlink: {error}")
        with patch.object(sys, "argv", [str(link)]):
            code, plan = self.invoke("setup", "--print")
        self.assertEqual(code, 0, plan)
        for name in ("Claude Code", "Claude Desktop", "Cursor"):
            self.assertIn(name, plan)
        self.assertEqual(plan.count(str(link)), 3)
        self.assertNotIn(str(executable), plan)

    def test_setup_refuses_cached_launchers(self):
        npm_cache = self.home / "custom npm cache"
        npm = self.bin / "npm"
        npm.write_text(
            f"#!{sys.executable}\nimport sys\n"
            "assert sys.argv[1:] == ['config', 'get', 'cache']\n"
            f"print({str(npm_cache)!r})\n",
            encoding="utf-8",
        )
        npm.chmod(0o700)
        uv_cache = self.home / "custom uv cache"
        with patch.dict(os.environ, {"UV_CACHE_DIR": str(uv_cache)}):
            for cache, location in [
                ("npm npx cache", npm_cache / "_npx" / "install/node_modules/.bin"),
                ("uv cache", uv_cache / "archive-v0/install/bin"),
            ]:
                with self.subTest(cache=cache):
                    executable = location / "wyrit"
                    location.mkdir(parents=True)
                    executable.touch()
                    with patch.object(sys, "argv", [str(executable)]):
                        code, output = self.invoke("setup", "--print")
                    self.assertEqual(code, 1)
                    self.assertEqual(
                        output,
                        f"Wyrit is running from the {cache}. Run uv tool install "
                        "git+https://github.com/jej2k5/wyrit, then run wyrit setup.\n",
                    )

    def test_setup_preview_consent_backup_and_repeat(self):
        before = self.snapshot()
        code, plan = self.invoke("setup", "--print")
        self.assertEqual(code, 0)
        for name in ("Claude Code", "Claude Desktop", "Cursor"):
            self.assertIn(name, plan)
        self.assertIn(str(self.bin / "wyrit"), plan)
        self.assertIn(str(self.config), plan)
        self.assertIn(str(self.home / "skills/record-a-worklet/SKILL.md"), plan)
        self.assertEqual(self.snapshot(), before)

        with patch("builtins.input", side_effect=["y", "y", "y", "n"]):
            code, output = self.invoke("setup", "--no-open")
        self.assertEqual(code, 0, output)
        example = Path(__file__).resolve().parents[1] / "wyrit.example.toml"
        self.assertEqual(self.config.read_text(), example.read_text())
        self.assertEqual(json.loads(self.cursor.read_text()), self.other)
        self.assertTrue((self.home / "skills/record-a-worklet/SKILL.md").is_file())
        for path in [self.claude, self.desktop]:
            data = json.loads(path.read_text())
            entry = data["mcpServers"].pop("wyrit")
            self.assertEqual(entry["command"], str(self.bin / "wyrit"))
            self.assertEqual(entry["args"], ["mcp", "--config", str(self.config)])
            self.assertEqual(data, self.other)
            backups = list(path.parent.glob(path.name + ".bak.*"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(json.loads(backups[0].read_text()), self.other)

        self.config.write_text("# preserve this edit\n[servers]\n", encoding="utf-8")
        self.assertEqual(self.invoke("setup", "--no-open", "--yes")[0], 0)
        self.assertIn("wyrit", json.loads(self.cursor.read_text())["mcpServers"])
        before = self.snapshot()
        self.assertEqual(self.invoke("setup", "--no-open", "--yes")[0], 0)
        after = self.snapshot()
        before.pop(self.calls.relative_to(self.home))
        after.pop(self.calls.relative_to(self.home))
        self.assertEqual(before, after)
        self.assertEqual(self.config.read_text(), "# preserve this edit\n[servers]\n")
        self.assertEqual(sum(call[:3] == ["claude", "mcp", "add"] for call in self.records()), 1)

    def test_update_uses_record_and_ref(self):
        custom = self.home / "custom.toml"
        self.assertEqual(self.invoke("setup", "--no-open", "--yes", "--config", str(custom))[0], 0)
        self.assertEqual(self.invoke("update", "--config", str(custom))[0], 0)
        self.assertEqual(self.invoke("update", "--config", str(custom), "--ref", "feature/next")[0], 0)
        self.assertEqual(self.invoke("update", "--config", str(custom))[0], 0)
        calls = [call for call in self.records() if call[0] == "uv"]
        self.assertEqual([call[-1] for call in calls],
                         [self.info.source, "git+https://example.org/wyrit@feature/next",
                          "git+https://example.org/wyrit@feature/next"])
        self.assertTrue(all(call[:4] == ["uv", "tool", "install", "--reinstall"] for call in calls))

    def test_uninstall_keeps_config_and_other_entries(self):
        self.assertEqual(self.invoke("setup", "--no-open", "--yes")[0], 0)
        own = self.home / "skills/record-a-worklet/SKILL.md"
        unrelated = own.parent.parent / "my-skill/SKILL.md"
        unrelated.parent.mkdir()
        unrelated.write_text("Custom skill")
        self.assertEqual(self.invoke("uninstall", "--yes")[0], 0)
        self.assertTrue(self.config.is_file())
        self.assertFalse(own.exists())
        self.assertEqual(unrelated.read_text(), "Custom skill")
        for path in [self.cursor, self.claude, self.desktop]:
            self.assertEqual(json.loads(path.read_text()), self.other)
        self.assertIn(["uv", "tool", "uninstall", "wyrit"], self.records())

    def test_uninstall_purge_and_declined_registration_removal(self):
        self.assertEqual(self.invoke("setup", "--no-open", "--yes")[0], 0)
        self.config.write_text(
            '[credentials]\ndefault = "external"\n[credentials.stores.external]\ntype = "env"\n',
            encoding="utf-8",
        )
        with patch("builtins.input", side_effect=["n", "n", "y", "y"]):
            code, output = self.invoke("uninstall", "--purge")
        self.assertEqual(code, 0, output)
        self.assertFalse(self.config.exists())
        self.assertFalse(self.config.with_suffix(".install.json").exists())
        self.assertIn("wyrit", json.loads(self.claude.read_text())["mcpServers"])
        self.assertEqual(json.loads(self.cursor.read_text()), self.other)

    def test_missing_uv_gives_a_plain_fix(self):
        (self.bin / "uv").unlink()
        code, output = self.invoke("update")
        self.assertEqual(code, 1)
        self.assertIn("uv is missing from PATH. Restore uv", output)

    def test_doctor_names_node_fix_and_status_shows_registration(self):
        self.assertEqual(self.invoke("setup", "--no-open", "--yes")[0], 0)
        (self.bin / "node").unlink()
        with patch("src.wyrit.cli.console_check", return_value=None):
            code, output = self.invoke("doctor")
            self.assertEqual(code, 1)
            self.assertIn("FAIL Node.js is missing. Install", output)
            code, output = self.invoke("status")
        self.assertEqual(code, 0)
        self.assertIn(self.info.label, output)
        self.assertIn("0 servers configured. 0 healthy.", output)
        self.assertIn("Wyrit is registered with Cursor.", output)

    def test_console_and_credentials_dispatch(self):
        self.config.parent.mkdir(parents=True)
        self.config.write_text("[servers]\n", encoding="utf-8")
        with patch("src.wyrit.console.__main__.main") as console:
            console.return_value = 0
            self.assertEqual(self.invoke("console", "--no-open")[0], 0)
            console.assert_called_once_with(["--config", str(self.config), "--port", "4790"], open_browser=False)
        code, output = self.invoke("credentials", "stores")
        self.assertEqual(code, 0, output)
        self.assertIn("auto", output)

    @unittest.skipIf(sys.platform == "win32", "Pipe readiness needs POSIX select")
    def test_mcp_stdout_is_quiet_before_client_input(self):
        self.config.parent.mkdir(parents=True)
        self.config.write_text("[servers]\n", encoding="utf-8")
        with subprocess.Popen([sys.executable, "-m", "src.wyrit.cli", "mcp"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
            try:
                ready, _, _ = select.select([process.stdout], [], [], 1)
                self.assertFalse(ready)
            finally:
                stdout, stderr = process.communicate(timeout=10)
        self.assertEqual(process.returncode, 0, stderr.decode())
        self.assertEqual(stdout, b"")
