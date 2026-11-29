"""Manage user-level MCP registrations."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile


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


@dataclass(frozen=True)
class Client:
    name: str
    path: Path
    command: str | None = None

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
        return [self.command, "mcp", "add", "--scope", "user", "--transport", "stdio",
                "wyrit", "--", entry["command"], *entry["args"]]

    def plan(self, entry):
        if self.command is not None:
            command = self.add_command(entry)
            command[0] = self.command or "claude"
            if sys.platform == "win32":
                return "& " + " ".join("'" + arg.replace("'", "''") + "'" for arg in command)
            return shlex.join(command)
        return json.dumps({"mcpServers": {"wyrit": entry}}, indent=2)

    def change(self, entry, *, yes):
        original, document = self.read()
        servers = document.setdefault("mcpServers", {})
        removing = entry is None
        if removing and "wyrit" not in servers:
            return
        if not removing and "wyrit" in servers:
            current = servers["wyrit"]
            if (isinstance(current, dict) and current.get("command") == entry["command"]
                    and current.get("args") == entry["args"]):
                return
            if self.command is not None:
                raise OperatorError("Claude Code has a different Wyrit entry. Run claude mcp remove --scope user wyrit and rerun setup.")
        action = "Remove Wyrit from" if removing else "Register Wyrit with"
        if not yes and not confirm(f"{action} {self.name}"):
            print(f"Kept the MCP settings in {self.name}.")
            return
        if self.command == "":
            raise OperatorError("Claude Code is missing from PATH. Restore the claude command and retry.")
        if original is not None:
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


def confirm(message):
    try:
        return input(f"{message}? [y/N] ").strip().lower() in {"y", "yes"}
    except EOFError:
        return False


def clients():
    home = Path.home()
    if sys.platform == "darwin":
        desktop = home / "Library" / "Application Support"
    elif sys.platform == "win32":
        desktop = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    else:
        desktop = None
    claude = shutil.which("claude")
    claude_home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home)
    path = claude_home / ".claude.json"
    if claude or path.is_file():
        yield Client("Claude Code", path.resolve(), claude or "")
    if desktop is not None:
        path = desktop / "Claude" / "claude_desktop_config.json"
        if path.is_file():
            yield Client("Claude Desktop", path.resolve())
    cursor = home / ".cursor" / "mcp.json"
    if cursor.is_file():
        yield Client("Cursor", cursor.resolve())
