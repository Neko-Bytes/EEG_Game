"""SessionStart hook: make `python`, `pytest` and `ruff` mean the repo's .venv in every
shell command Claude runs (plain `python` on this PC is a different install).

Claude Code gives the hook a file (CLAUDE_ENV_FILE) whose exports apply to later Bash calls.
Prints nothing, so it costs no tokens.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path


def to_posix(path: Path) -> str:
    """C:\\Users\\x -> /c/Users/x (Git Bash form)."""
    s = str(path).replace("\\", "/")
    m = re.match(r"^([A-Za-z]):/(.*)$", s)
    return f"/{m.group(1).lower()}/{m.group(2)}" if m else s


def main() -> int:
    env_file = os.environ.get("CLAUDE_ENV_FILE")
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR", Path(__file__).resolve().parents[2]))
    venv = project / ".venv"
    scripts = venv / "Scripts" if (venv / "Scripts").exists() else venv / "bin"
    if not env_file or not scripts.exists():
        return 0
    with open(env_file, "a", encoding="utf-8") as f:
        f.write(f'export VIRTUAL_ENV="{to_posix(venv)}"\n')
        f.write(f'export PATH="{to_posix(scripts)}:$PATH"\n')
        f.write("export PYTHONUTF8=1\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
