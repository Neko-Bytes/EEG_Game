"""PostToolUse hook for Edit/Write: format a changed Python file and auto-fix lint.

Silent when the file is clean. If lint problems remain that ruff cannot fix, they are
sent back to Claude (exit code 2) in one short line each, so they are fixed straight
away instead of at the end.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

MAX_LINES = 15


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return 0
    path = (data.get("tool_input") or {}).get("file_path", "")
    if not path.endswith(".py") or not Path(path).exists():
        return 0
    py = sys.executable
    subprocess.run([py, "-m", "ruff", "format", "-q", path], capture_output=True, check=False)
    lint = subprocess.run(
        [py, "-m", "ruff", "check", "--fix", "-q", "--output-format", "concise", path],
        capture_output=True,
        text=True,
        check=False,
    )
    if lint.returncode != 0 and lint.stdout.strip():
        lines = lint.stdout.strip().splitlines()[:MAX_LINES]
        print("ruff found problems it cannot fix:\n" + "\n".join(lines), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
