"""Make `src/` importable for scripts run as `.venv/bin/python scripts/<name>.py`, plus a local-path sanitizer for any
subprocess output (pytest, lsof, server logs) that is written into evidence."""

import getpass
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

_HOME_DIR = re.compile(r"/(?:Users|home)/[^/\s:]+")


def sanitize_local(text: str) -> str:
    """Replace this machine's identifiers in captured output: the project root → `<project_root>`, the home directory → `~`,
    any other macOS / Linux home-directory prefix → `~`, and the OS username (read at run time, never hard-coded) →
    `<user>`. Nothing else in the text changes."""
    if not text:
        return text
    text = text.replace(str(ROOT), "<project_root>").replace(str(Path.home()), "~")
    text = _HOME_DIR.sub("~", text)
    try:
        user = getpass.getuser()
    except Exception:  # noqa: BLE001 - no username available: nothing to replace
        user = ""
    if user:
        text = re.sub(rf"(?<![\w.-]){re.escape(user)}(?![\w-])", "<user>", text)
    return text
