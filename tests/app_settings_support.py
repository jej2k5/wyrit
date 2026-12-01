"""Keep app settings tests away from the operator's files."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def isolate_app_settings(test):
    home = Path(test.enterContext(TemporaryDirectory()))
    test.enterContext(patch.dict(os.environ, {
        "HOME": str(home), "USERPROFILE": str(home),
        "CODEX_HOME": str(home / ".codex"), "CLAUDE_CONFIG_DIR": str(home / ".claude"),
        "APPDATA": str(home / "AppData" / "Roaming"),
    }))
