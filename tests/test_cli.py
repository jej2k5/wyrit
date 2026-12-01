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
from unittest.mock import Mock, patch

from src.wyrit import cli
from src.wyrit.cli_clients import clients
from src.wyrit.cli_install import Installation
from src.wyrit.credentials import CredentialError, Credentials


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
            "CODEX_HOME": str(self.home / "codex home"),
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

    def fake_codex(self, *, standalone=True):
        if standalone:
            for path in [self.cursor, self.desktop, self.claude]:
                path.unlink()
            (self.bin / "claude").unlink()
        executable = self.bin / "codex"
        executable.write_text(f"#!{sys.executable}\n" + """\
import json, os, sys
from pathlib import Path

args = sys.argv[1:]
with open(os.environ["CLI_TEST_CALLS"], "a") as stream:
    stream.write(json.dumps(["codex", *args]) + "\\n")
state = Path(os.environ["CODEX_HOME"]) / "servers.json"
servers = json.loads(state.read_text())
if args == ["mcp", "get", "wyrit", "--json"]:
    if "wyrit" not in servers or os.environ.get("CLI_TEST_CODEX_NO_GET"):
        sys.exit(1)
    print(json.dumps(servers["wyrit"]))
elif args == ["mcp", "list", "--json"]:
    print(json.dumps(list(servers.values())))
elif args[:4] == ["mcp", "add", "wyrit", "--"]:
    servers["wyrit"] = {"name": "wyrit", "transport": {
        "type": "stdio", "command": args[4], "args": args[5:]}}
    state.write_text(json.dumps(servers))
elif args == ["mcp", "remove", "wyrit"]:
    del servers["wyrit"]
    state.write_text(json.dumps(servers))
else:
    sys.exit(2)
""", encoding="utf-8")
        executable.chmod(0o700)
        state = Path(os.environ["CODEX_HOME"]) / "servers.json"
        state.parent.mkdir()
        state.write_text(json.dumps({"other": {"name": "other"}}))
        return executable, state

    def test_codex_detection(self):
        executable, state = self.fake_codex()
        self.assertEqual([client.name for client in clients()], ["Codex"])
        executable.unlink()
        self.assertEqual(list(clients()), [])
        (state.parent / "config.toml").touch()
        self.assertEqual([client.name for client in clients()], ["Codex"])
        with patch.dict(os.environ, {"CODEX_HOME": ""}):
            self.assertEqual(list(clients()), [])
            default = self.home / ".codex"
            default.mkdir()
            (default / "config.toml").touch()
            self.assertEqual(next(clients()).skills, default / "skills")

    def test_codex_setup_consent_preview_and_repeat(self):
        _, state = self.fake_codex()
        codex_config = state.with_name("config.toml")
        codex_config.write_text("# existing config\n")
        skills = state.parent / "skills"
        with patch("src.wyrit.cli_clients.temporary_launcher", return_value=False):
            code, output = self.invoke("setup", "--print")
            self.assertEqual(code, 0, output)
            self.assertIn(f'codex mcp add wyrit -- {self.bin / "wyrit"} mcp --config \'{self.config}\' --tools-from codex\n', output)
            self.assertIn(str(skills / "record-a-worklet/SKILL.md"), output)
            self.assertFalse(self.config.exists())
            self.assertEqual(self.records(), [])
            with patch("builtins.input", side_effect=["n", "n"]) as prompt:
                self.assertEqual(self.invoke("setup", "--no-open")[0], 0)
            self.assertIn("Register Wyrit with Codex", prompt.call_args_list[0].args[0])
            self.assertFalse(skills.exists())
            self.assertNotIn("wyrit", json.loads(state.read_text()))
            with patch("builtins.input", side_effect=["y", "y"]):
                code, output = self.invoke("setup", "--no-open")
            self.assertEqual(code, 0, output)
            with patch("builtins.input", side_effect=AssertionError("unexpected prompt")):
                self.assertEqual(self.invoke("setup", "--no-open")[0], 0)
        self.assertEqual(codex_config.read_text(), "# existing config\n")
        self.assertEqual(list(state.parent.glob("config.toml*")), [codex_config])
        self.assertTrue((skills / "record-a-worklet/SKILL.md").is_file())
        self.assertTrue((skills / "make-a-worklet/SKILL.md").is_file())
        self.assertTrue((skills / "use-wyrit/SKILL.md").is_file())
        adds = [call for call in self.records() if call[:3] == ["codex", "mcp", "add"]]
        self.assertEqual(adds, [["codex", "mcp", "add", "wyrit", "--", str(self.bin / "wyrit"),
                                 "mcp", "--config", str(self.config), "--tools-from", "codex"]])

    def test_codex_conflict_and_list_fallback(self):
        _, state = self.fake_codex()
        state.write_text(json.dumps({"wyrit": {"name": "wyrit", "transport": {"type": "http"}}}))
        with patch.dict(os.environ, {"CLI_TEST_CODEX_NO_GET": "1"}):
            code, output = self.invoke("setup", "--no-open", "--yes")
        self.assertEqual(code, 1, output)
        self.assertIn("Run codex mcp remove wyrit", output)
        self.assertIn(["codex", "mcp", "list", "--json"], self.records())
        self.assertFalse(any(call[:3] == ["codex", "mcp", "add"] for call in self.records()))

    def test_codex_rejects_temporary_launcher(self):
        self.fake_codex()
        code, output = self.invoke("setup", "--no-open", "--yes")
        self.assertEqual(code, 1, output)
        self.assertIn("Codex needs a permanent Wyrit launcher.", output)
        self.assertFalse(any(call[:3] == ["codex", "mcp", "add"] for call in self.records()))

    def test_codex_doctor_update_and_uninstall(self):
        _, state = self.fake_codex()
        with patch("src.wyrit.cli.console_check", return_value=None):
            code, output = self.invoke("doctor")
            self.assertEqual(code, 1, output)
            self.assertIn("FAIL Wyrit is missing from Codex. Run wyrit setup", output)
            self.assertIn("FAIL Codex skill record-a-worklet is missing.", output)
        skills = state.parent / "skills"
        custom = skills / "make-a-worklet/SKILL.md"
        custom.parent.mkdir(parents=True)
        custom.write_text("Custom skill")
        with (patch("src.wyrit.cli_clients.temporary_launcher", return_value=False),
              patch("builtins.input", side_effect=AssertionError("unexpected prompt"))):
            code, output = self.invoke("setup", "--no-open", "--yes")
        self.assertEqual(code, 0, output)
        own = skills / "record-a-worklet/SKILL.md"
        with patch("src.wyrit.cli_clients.skill_text", return_value="Refreshed skill"):
            code, output = self.invoke("update")
        self.assertEqual(code, 0, output)
        self.assertEqual(own.read_text(), "Refreshed skill")
        self.assertEqual((skills / "use-wyrit/SKILL.md").read_text(), "Refreshed skill")
        with patch("src.wyrit.cli.console_check", return_value=None):
            self.assertIn("Wyrit is registered with Codex.", self.invoke("status")[1])
        with patch("builtins.input", side_effect=["n", "n"]):
            self.assertEqual(self.invoke("uninstall")[0], 0)
        self.assertIn("wyrit", json.loads(state.read_text()))
        self.assertTrue(own.is_file())
        with patch("builtins.input", side_effect=["y", "y"]):
            self.assertEqual(self.invoke("uninstall")[0], 0)
        self.assertIn(["codex", "mcp", "remove", "wyrit"], self.records())
        self.assertEqual(json.loads(state.read_text()), {"other": {"name": "other"}})
        self.assertFalse(own.parent.exists())
        self.assertFalse((skills / "use-wyrit").exists())
        self.assertEqual(custom.read_text(), "Custom skill")
        self.assertFalse(state.with_name("config.toml").exists())

    def test_codex_config_only_setup_status_and_doctor(self):
        executable, state = self.fake_codex()
        executable.unlink()
        config = state.with_name("config.toml")
        config.write_text("# existing config\n")
        skills = next(clients()).skill_paths()
        with (patch("src.wyrit.cli_clients.temporary_launcher", return_value=False),
              patch("builtins.input", return_value="y") as prompt):
            code, output = self.invoke("setup", "--no-open")
        self.assertEqual(code, 0, output)
        prompt.assert_called_once_with("Install Wyrit skills for Codex? [y/N] ")
        self.assertIn("Codex skills are installed.", output)
        self.assertIn("until codex is on PATH.", output)
        self.assertIn(
            f"codex mcp add wyrit -- {self.bin / 'wyrit'} mcp --config '{self.config}'", output
        )
        self.assertTrue(all(path.is_file() for path in skills))
        fix = "Wyrit registration is missing from Codex. Put codex on PATH, then run wyrit setup."
        with patch("src.wyrit.cli.console_check", return_value=None):
            for command, expected in (("status", 0), ("doctor", 1)):
                with self.subTest(command=command):
                    code, output = self.invoke(command)
                    self.assertEqual(code, expected, output)
                    prefix = "FAIL " if command == "doctor" else ""
                    self.assertIn(prefix + fix, output.splitlines())
                    prefix = "PASS " if command == "doctor" else ""
                    for path in skills:
                        self.assertIn(prefix + f"Installed skill at {path}.", output.splitlines())

        before = self.snapshot()
        with (patch("src.wyrit.cli_clients.temporary_launcher", return_value=False),
              patch("builtins.input", side_effect=AssertionError("unexpected prompt"))):
            code, output = self.invoke("setup", "--no-open")
        self.assertEqual(code, 0, output)
        after = self.snapshot()
        # Setup runs its Node check again. Its fake executable appends to this log.
        before.pop(self.calls.relative_to(self.home))
        after.pop(self.calls.relative_to(self.home))
        self.assertEqual(after, before)
        self.assertFalse(any(call[0] == "codex" for call in self.records()))

    def test_uninstall_without_client_commands(self):
        executable, state = self.fake_codex()
        codex_config = state.with_name("config.toml")
        codex_config.write_text('[mcp_servers.wyrit]\ncommand = "wyrit"\n')
        self.claude.write_text(json.dumps({"mcpServers": {"wyrit": {"command": "wyrit"}}}))
        self.cursor.write_text(json.dumps({"mcpServers": {"wyrit": {"command": "wyrit"}}}))
        for client in clients():
            client.change_skills("install", yes=True)
        executable.unlink()
        before = {path: path.read_bytes() for path in (codex_config, self.claude)}
        skills = [path for client in clients() for path in client.skill_paths()]
        self.assertEqual(len(skills), 6)
        self.assertTrue(all(path.is_file() for path in skills))
        code, output = self.invoke("uninstall", "--yes")
        self.assertEqual(code, 1, output)
        self.assertIn("registration may be left in Codex. Run codex mcp remove wyrit", output)
        self.assertIn("registration may be left in Claude Code. Run claude mcp remove", output)
        self.assertEqual({path: path.read_bytes() for path in before}, before)
        self.assertTrue(all(not path.parent.exists() for path in skills))
        self.assertEqual(json.loads(self.cursor.read_text()), {"mcpServers": {}})
        self.assertEqual(self.records(), [["uv", "tool", "uninstall", "wyrit"]])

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
            app = "claude-code" if path == self.claude else "claude-desktop"
            self.assertEqual(entry["args"], ["mcp", "--config", str(self.config), "--tools-from", app])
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

    def test_setup_does_not_copy_app_credentials_to_backups(self):
        secret = "ghp_" + "x" * 36
        current = {"mcpServers": {"other": {"command": "other", "env": {"EXAMPLE_SECRET": secret}}}}
        self.cursor.write_text(json.dumps(current))
        code, output = self.invoke("setup", "--no-open", "--yes")
        self.assertEqual(code, 0, output)
        self.assertNotIn(secret, output)
        self.assertEqual(json.loads(self.cursor.read_text())["mcpServers"]["other"], current["mcpServers"]["other"])
        for path, data in self.snapshot().items():
            if path != self.cursor.relative_to(self.home):
                self.assertNotIn(secret.encode(), data)

    def test_setup_upgrades_legacy_registrations_once(self):
        _, codex_state = self.fake_codex(standalone=False)
        launcher = str(self.bin / "wyrit")
        args = ["mcp", "--config", str(self.config)]
        old = {"command": launcher, "args": args}
        for path in (self.claude, self.desktop, self.cursor):
            data = json.loads(path.read_text())
            data["mcpServers"]["wyrit"] = old
            path.write_text(json.dumps(data))
        codex_state.write_text(json.dumps({"wyrit": {"name": "wyrit", "transport": dict(old, type="stdio")}}))
        with patch("src.wyrit.cli_clients.temporary_launcher", return_value=False):
            code, output = self.invoke("setup", "--no-open", "--yes")
            self.assertEqual(code, 0, output)
            before = [path.read_bytes() for path in (self.claude, self.desktop, self.cursor, codex_state)]
            adds = self.records().count(["codex", "mcp", "add", "wyrit", "--", launcher, *args, "--tools-from", "codex"])
            self.assertEqual(adds, 1)
            self.assertEqual(self.invoke("setup", "--no-open", "--yes")[0], 0)
            self.assertEqual(self.records().count(
                ["codex", "mcp", "add", "wyrit", "--", launcher, *args, "--tools-from", "codex"]), 1)
        for raw, app in zip(before, ("claude-code", "claude-desktop", "cursor", "codex"), strict=True):
            data = json.loads(raw)
            found = data["wyrit"]["transport"] if app == "codex" else data["mcpServers"]["wyrit"]
            self.assertEqual(found["args"], [*args, "--tools-from", app])
        self.assertEqual(before, [path.read_bytes() for path in (self.claude, self.desktop, self.cursor, codex_state)])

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
        for call in calls:
            self.assertEqual(call[:-1], ["uv", "tool", "install", "--reinstall", "--python", sys.executable])

    def test_update_without_current_python(self):
        with patch.object(sys, "executable", str(self.bin / "missing-python")):
            code, output = self.invoke("update")
        self.assertEqual(code, 0, output)
        self.assertIn("Wyrit could not find its current Python.", output)
        self.assertIn(["uv", "tool", "install", "--reinstall", self.info.source], self.records())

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
        with patch("builtins.input", side_effect=["y", "n", "n", "y", "y"]):
            code, output = self.invoke("uninstall", "--purge")
        self.assertEqual(code, 0, output)
        self.assertFalse(self.config.exists())
        self.assertFalse(self.config.with_suffix(".install.json").exists())
        self.assertIn("wyrit", json.loads(self.claude.read_text())["mcpServers"])
        self.assertEqual(json.loads(self.cursor.read_text()), self.other)

    def test_purge_lists_names_and_decline_leaves_everything(self):
        self.assertEqual(self.invoke("setup", "--no-open", "--yes")[0], 0)
        before = self.snapshot()
        value = "private test value " + str(13579)
        store = Mock()
        store.names.return_value = ("SECOND_NAME", "FIRST_NAME")
        store.get.return_value = value
        with patch.object(Credentials, "open", return_value=store), patch("builtins.input", return_value="n"):
            code, output = self.invoke("uninstall", "--purge")
        self.assertEqual(code, 0, output)
        self.assertIn("auto / FIRST_NAME", output)
        self.assertIn("auto / SECOND_NAME", output)
        self.assertNotIn(value, output)
        store.delete.assert_not_called()
        self.assertEqual(self.snapshot(), before)

        with patch.object(Credentials, "open", return_value=store):
            self.assertEqual(self.invoke("uninstall", "--purge", "--yes")[0], 0)
        self.assertEqual([args[0] for args, _ in store.delete.call_args_list], ["FIRST_NAME", "SECOND_NAME"])
        self.assertFalse(self.config.exists())

    def test_purge_with_unavailable_or_locked_store_changes_nothing(self):
        self.assertEqual(self.invoke("setup", "--no-open", "--yes")[0], 0)
        before = self.snapshot()
        error = CredentialError("Locked")
        store = Mock()
        store.names.return_value = ("FIRST_NAME",)
        store.get.side_effect = error
        for options in ({"side_effect": error}, {"return_value": store}):
            with self.subTest(options=options), patch.object(Credentials, "open", **options):
                code, output = self.invoke("uninstall", "--purge", "--yes")
                self.assertEqual(code, 1, output)
                self.assertIn("Unlock the credential store", output)
                self.assertEqual(self.snapshot(), before)
        store.delete.assert_not_called()

    def test_uninstall_preflight_leaves_everything_on_invalid_config_or_missing_uv(self):
        self.assertEqual(self.invoke("setup", "--no-open", "--yes")[0], 0)
        original = self.config.read_bytes()
        self.config.write_text("[broken")
        before = self.snapshot()
        code, output = self.invoke("uninstall", "--yes")
        self.assertEqual(code, 1, output)
        self.assertIn("Fix the TOML and retry.", output)
        self.assertEqual(self.snapshot(), before)

        self.config.write_bytes(original)
        (self.bin / "uv").unlink()
        before = self.snapshot()
        code, output = self.invoke("uninstall", "--yes")
        self.assertEqual(code, 1, output)
        self.assertIn("uv is missing from PATH.", output)
        self.assertEqual(self.snapshot(), before)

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
        self.assertIn("3 servers: 0 in wyrit.toml, 1 from Claude Code, 1 from Claude Desktop, 1 from Cursor", output)
        self.assertIn("3 not used yet", output)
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
