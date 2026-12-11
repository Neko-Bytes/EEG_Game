"""Run every repo check and print only what matters (keeps AI sessions cheap).

    python tools/check.py          # format, lint, types, tests
    python tools/check.py --no-fix # CI style: check formatting instead of applying it

All passing prints one line. A failure prints the check's name and its last lines.
Exit code 0 = all passed, 1 = something failed.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TAIL_LINES = 40  # lines of output shown for a failing check


def _run(name: str, args: list[str]) -> tuple[bool, str]:
    proc = subprocess.run(
        [sys.executable, "-m", *args], cwd=ROOT, capture_output=True, text=True, check=False
    )
    return proc.returncode == 0, (proc.stdout + proc.stderr).strip()


def main(argv: list[str]) -> int:
    fix = "--no-fix" not in argv
    checks = [
        ("format", ["ruff", "format", "-q", "."] if fix else ["ruff", "format", "--check", "."]),
        ("lint", ["ruff", "check", "-q", "--output-format", "concise", "."]),
        ("types", ["pyright", "--pythonpath", sys.executable]),
        ("tests", ["pytest", "-q", "--tb=short", "-p", "no:cacheprovider"]),
    ]
    summary, failed = [], False
    for name, args in checks:
        ok, out = _run(name, args)
        if ok:
            last = out.splitlines()[-1] if out and name == "tests" else ""
            summary.append(f"{name} ok" + (f" ({last.strip('= ')})" if last else ""))
        else:
            failed = True
            summary.append(f"{name} FAILED")
            print(f"--- {name} ---")
            print("\n".join(out.splitlines()[-TAIL_LINES:]))
    print("checks: " + ", ".join(summary))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
