"""Manage user-level MCP registrations."""

from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib

from .app_tools import APPS, desktop_config
from .capture import contains_credential
from .worklet_skills import SKILLS, skill_text


class OperatorError(Exception):
    pass


def replace_text(path, content, *, original=None):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
        if original is not None:
            if path.read_bytes() != original:
                raise OperatorError(f"{path} changed. Run the command again.")
            temporary.chmod(path.stat().st_mode & 0o777)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _has_server_credentials(document):
    scopes = [document]
    projects = document.get("projects")
    if isinstance(projects, dict):
        scopes.extend(project for project in projects.values() if isinstance(project, dict))
    for scope in scopes:
        servers = scope.get("mcpServers")
        if isinstance(servers, dict) and any(
            isinstance(server, dict) and (server.get("env") or server.get("headers"))
            for server in servers.values()
        ):
            return True
    return contains_credential(document)


@dataclass(frozen=True)
class Client:
    name: str
    path: Path
    command: str | None = None
    skills: Path | None = None

    def registration_entry(self, entry):
        app = next(key for key, name in APPS.items() if name == self.name)
        return dict(entry, args=[*entry["args"], "--tools-from", app])

    def skill_paths(self):
        return [self.skills / name / "SKILL.md" for name in SKILLS] if self.skills else []

    @staticmethod
    def owns_skill(path):
        marker = path.with_name(".wyrit-installed")
        return (not path.parent.is_symlink() and not path.is_symlink() and not marker.is_symlink()
                and path.is_file() and marker.is_file()
                and sha256(path.read_bytes()).hexdigest() == marker.read_text(encoding="ascii"))

    def change_skills(self, action, *, yes=False):
        paths = self.skill_paths()
        if action == "install":
            paths = [path for path in paths if not os.path.lexists(path) and not os.path.lexists(path.parent)]
            if paths and not yes and not confirm(f"Install Wyrit skills for {self.name}"):
                return
        else:
            paths = [path for path in paths if self.owns_skill(path)]
            if paths and action == "remove" and not yes and not confirm(f"Remove Wyrit skills from {self.name}"):
                return
        for path in paths:
            marker = path.with_name(".wyrit-installed")
            if action == "remove":
                path.unlink()
                marker.unlink()
                if not any(path.parent.iterdir()):
                    path.parent.rmdir()
                continue
            content = skill_text(path.parent.name)
            if action == "install":
                path.parent.mkdir(parents=True, exist_ok=False)
            elif path.read_text(encoding="utf-8") == content:
                continue
            replace_text(path, content)
            replace_text(marker, sha256(path.read_bytes()).hexdigest())

    def read(self):
        try:
            original = self.path.read_bytes()
        except FileNotFoundError:
            return None, {}
        try:
            document = json.loads(original)
            if not isinstance(document, dict) or not isinstance(document.get("mcpServers", {}), dict):
                raise ValueError
        except (ValueError, RecursionError):
            raise OperatorError(f"{self.name} config is invalid. Fix the JSON in {self.path}.") from None
        return original, document

    def add_command(self, entry):
        return [self.command or "claude", "mcp", "add", "--scope", "user", "--transport", "stdio",
                "wyrit", "--", entry["command"], *entry["args"]]

    def registered(self):
        return "wyrit" in self.read()[1].get("mcpServers", {})

    def plan(self, entry):
        if self.command is not None:
            command = self.add_command(entry)
            if sys.platform == "win32":
                return "& " + " ".join("'" + arg.replace("'", "''") + "'" for arg in command)
            return shlex.join(command)
        return json.dumps({"mcpServers": {"wyrit": entry}}, indent=2)

    def change(self, entry, *, yes):
        if entry is None and self.command == "":
            if self.registered():
                raise OperatorError("Claude Code is missing from PATH. Restore the claude command and retry.")
            return
        original, document = self.read()
        servers = document.setdefault("mcpServers", {})
        removing = entry is None
        if removing and "wyrit" not in servers:
            return
        upgrading = False
        if not removing and "wyrit" in servers:
            current = servers["wyrit"]
            same_launcher = (isinstance(current, dict) and current.get("command") == entry["command"]
                             and current.get("type", "stdio") == "stdio")
            plain = (same_launcher and current.keys() <= {"command", "args", "type", "env"}
                     and not current.get("env"))
            if plain and current.get("args") == entry["args"]:
                return
            upgrading = plain and current.get("args") == entry["args"][:-2]
            if not upgrading:
                action = ("Run claude mcp remove --scope user wyrit" if self.command is not None
                          else f"Remove the Wyrit entry from {self.name}")
                raise OperatorError(f"{self.name} has a different Wyrit entry. {action} and rerun setup.")
        action = "Remove Wyrit from" if removing else "Register Wyrit with"
        if not yes and not confirm(f"{action} {self.name}"):
            print(f"Kept the MCP settings in {self.name}.")
            return
        if self.command == "":
            raise OperatorError("Claude Code is missing from PATH. Restore the claude command and retry.")
        if upgrading:
            current["args"] = entry["args"]
            replace_text(self.path, json.dumps(document, indent=2, ensure_ascii=False) + "\n",
                         original=original)
            print(f"Updated Wyrit registration for {self.name}.")
            return
        if original is not None and not _has_server_credentials(document):
            with tempfile.NamedTemporaryFile(dir=self.path.parent,
                                             prefix=self.path.name + ".bak.", delete=False) as backup:
                backup.write(original)
        if self.command:
            command = ([self.command, "mcp", "remove", "--scope", "user", "wyrit"]
                       if removing else self.add_command(entry))
            if self.read()[0] != original:
                raise OperatorError(f"{self.path} changed. Run the command again.")
            result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
            saved = self.read()[1].get("mcpServers", {})
            if result.returncode or ("wyrit" in saved) == removing:
                raise OperatorError(f"Could not change {self.name}. Check its MCP settings and run again.")
        else:
            if removing:
                del servers["wyrit"]
            else:
                servers["wyrit"] = entry
            replace_text(self.path, json.dumps(document, indent=2, ensure_ascii=False) + "\n",
                         original=original)
        print(f"Wyrit {'removed from' if removing else 'registered with'} {self.name}.")


def temporary_launcher(path):
    roots = [Path(tempfile.gettempdir()).resolve()]
    if os.name != "nt":
        roots.extend(Path(root).resolve() for root in ("/tmp", "/var/tmp"))
    return any(path.is_relative_to(root) for root in roots)


class CodexClient(Client):
    def add_command(self, entry):
        launcher = Path(entry["command"])
        resolved = launcher.resolve()
        if (temporary_launcher(launcher) or temporary_launcher(resolved)
                or resolved.name.lower() in {"npx", "npx.cmd", "npx.exe"}):
            raise OperatorError("Codex needs a permanent Wyrit launcher. Run uv tool install git+https://github.com/jej2k5/wyrit and rerun setup.")
        return ["codex", "mcp", "add", "wyrit", "--",
                entry["command"], *entry["args"]]

    def run_mcp(self, *args):
        if not self.command:
            raise OperatorError("Codex is missing from PATH. Restore the codex command.")
        return subprocess.run([self.command, "mcp", *args], stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=30)

    def registration(self):
        result = self.run_mcp("get", "wyrit", "--json")
        try:
            if result.returncode == 0:
                server = json.loads(result.stdout)
                if isinstance(server, dict) and server.get("name") == "wyrit":
                    return server
            result = self.run_mcp("list", "--json")
            if result.returncode == 0:
                servers = json.loads(result.stdout)
                if isinstance(servers, list) and all(
                    isinstance(server, dict) and isinstance(server.get("name"), str)
                    for server in servers
                ):
                    return next((server for server in servers if server["name"] == "wyrit"), None)
        except ValueError:
            pass
        raise OperatorError("Could not read Codex MCP settings. Run codex mcp list to check them.")

    def registered(self):
        return self.registration() is not None

    def change(self, entry, *, yes):
        if entry is None and not self.command:
            try:
                with self.path.open("rb") as stream:
                    if "wyrit" not in tomllib.load(stream).get("mcp_servers", {}):
                        return
            except FileNotFoundError:
                return
            except (ValueError, TypeError):
                raise OperatorError("Could not read Codex MCP settings. Check config.toml.") from None
            raise OperatorError("Codex is missing from PATH. Restore the codex command.")
        current = self.registration()
        removing = entry is None
        if removing and current is None:
            return
        if not removing and current is not None:
            transport = current.get("transport")
            same_launcher = (isinstance(transport, dict) and transport.get("type") == "stdio"
                             and transport.get("command") == entry["command"])
            plain = (same_launcher and all(not transport.get(field) for field in ("env", "env_vars", "cwd"))
                     and current.get("enabled", True) is True and not current.get("required")
                     and all(current.get(field) is None for field in
                             ("enabled_tools", "disabled_tools", "startup_timeout_sec", "tool_timeout_sec")))
            try:
                with self.path.open("rb") as stream:
                    saved = tomllib.load(stream).get("mcp_servers", {}).get("wyrit")
            except FileNotFoundError:
                saved = None
            except (OSError, ValueError, AttributeError):
                raise OperatorError("Could not read Codex MCP settings. Check config.toml and run setup again.") from None
            if saved is not None:
                plain = plain and saved == {"command": transport["command"], "args": transport["args"]}
            if plain and transport.get("args") == entry["args"]:
                return
            if not (plain and transport.get("args") == entry["args"][:-2]):
                raise OperatorError("Codex has a different Wyrit entry. Run codex mcp remove wyrit and rerun setup.")
        action = "Remove Wyrit from" if removing else "Register Wyrit with"
        if not yes:
            if not confirm(f"{action} {self.name}"):
                print(f"Kept the MCP settings in {self.name}.")
                return
        if self.registration() != current:
            raise OperatorError("Codex MCP settings changed. Run the command again.")
        command = ["remove", "wyrit"] if removing else self.add_command(entry)[2:]
        if self.run_mcp(*command).returncode:
            raise OperatorError("Could not change Codex MCP settings. Run codex mcp list to check them.")
        print(f"Wyrit {'removed from' if removing else 'registered with'} {self.name}.")


def confirm(message):
    try:
        return input(f"{message}? [y/N] ").strip().lower() in {"y", "yes"}
    except EOFError:
        return False


def clients():
    home = Path.home()
    claude = shutil.which("claude")
    claude_home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home)
    path = claude_home / ".claude.json"
    if claude or path.is_file():
        skills = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude") / "skills"
        yield Client("Claude Code", path.resolve(), claude or "", skills)
    path = desktop_config(home)
    if path is not None and path.is_file():
        yield Client("Claude Desktop", path.resolve())
    cursor = home / ".cursor" / "mcp.json"
    if cursor.is_file():
        yield Client("Cursor", cursor.resolve())
    codex = shutil.which("codex")
    codex_home = Path(os.environ.get("CODEX_HOME") or home / ".codex").expanduser()
    path = codex_home / "config.toml"
    if codex or path.is_file():
        yield CodexClient("Codex", path.absolute(), codex or "", codex_home / "skills")
