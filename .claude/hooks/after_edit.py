"""PostToolUse hook for Edit/Write: format a changed Python file, auto-fix lint, type-check it.

Silent when the file is clean. If lint or type problems remain, they are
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
    problems = lint.stdout.strip().splitlines() if lint.returncode != 0 else []
    types = subprocess.run(
        [py, "-m", "pyright", "--pythonpath", py, path],
        capture_output=True,
        text=True,
        check=False,
    )
    problems += [ln.strip() for ln in types.stdout.splitlines() if " - error:" in ln]
    if problems:
        print("fix these (ruff/pyright):\n" + "\n".join(problems[:MAX_LINES]), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
