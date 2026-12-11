"""One-call snapshot for the start of a work session (replaces ~8 separate commands).

    python tools/status.py

Prints, in about 15 lines: git branch and sync state, uncommitted files, merged branches
that can be deleted, open pull requests, the Python and CARLA environment, whether the
CARLA server runs, and the summary of the newest run log. Read-only: changes nothing
except `git fetch --prune`.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAIN = "main"
MAX_LIST = 8  # most files/branches listed per line


def _sh(*args: str) -> tuple[int, str]:
    try:
        p = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return 127, ""
    return p.returncode, (p.stdout or p.stderr).strip()


def _short(items: list[str]) -> str:
    more = f" (+{len(items) - MAX_LIST} more)" if len(items) > MAX_LIST else ""
    return ", ".join(items[:MAX_LIST]) + more


def git_lines() -> list[str]:
    out = []
    _sh("git", "fetch", "--prune", "-q")
    _, branch = _sh("git", "branch", "--show-current")
    _, upstream = _sh("git", "rev-parse", "--abbrev-ref", "@{u}")
    sync = "not on GitHub yet"
    if upstream and "fatal" not in upstream:
        _, counts = _sh("git", "rev-list", "--left-right", "--count", "@{u}...HEAD")
        behind, ahead = (counts.split() + ["?", "?"])[:2]
        sync = f"{ahead} ahead / {behind} behind {upstream}"
    _, n_main = _sh("git", "rev-list", "--count", f"{MAIN}..HEAD")
    out.append(f"git: on {branch} ({sync}; {n_main} commit(s) not in {MAIN})")
    _, dirty = _sh("git", "status", "--porcelain")
    files = [line[3:] for line in dirty.splitlines()]
    out.append("uncommitted: " + (_short(files) if files else "none"))
    _, merged = _sh("git", "branch", "--merged", MAIN, "--format=%(refname:short)")
    stale = [b for b in merged.splitlines() if b and b not in (MAIN, branch)]
    if stale:
        out.append("merged local branches to delete: " + _short(stale))
    _, remote = _sh(
        "git", "branch", "-r", "--merged", f"origin/{MAIN}", "--format=%(refname:short)"
    )
    stale_r = [
        b for b in remote.splitlines() if b not in (f"origin/{MAIN}", "origin/HEAD", "origin")
    ]
    if stale_r:
        out.append("merged GitHub branches to delete: " + _short(stale_r))
    worklog = (ROOT / "docs" / "WORKLOG.md").read_text(encoding="utf-8")
    if branch and branch != MAIN and branch not in worklog:
        out.append(f"WORKLOG has no entry for {branch} yet")
    return out


def gh_lines() -> list[str]:
    if not shutil.which("gh"):
        return ["gh: not installed"]
    code, _ = _sh("gh", "auth", "status")
    if code != 0:
        return ["gh: NOT logged in (owner: type  ! gh auth login)"]
    _, prs = _sh(
        "gh",
        "pr",
        "list",
        "--json",
        "number,title,headRefName,isDraft",
        "--template",
        "{{range .}}#{{.number}} {{.headRefName}}: {{.title}}\n{{end}}",
    )
    return ["open PRs: " + ("; ".join(prs.splitlines()) if prs else "none")]


def env_lines() -> list[str]:
    venv = ROOT / ".venv"
    in_venv = Path(sys.prefix).resolve() == venv.resolve() if venv.exists() else False
    root = os.environ.get("CARLA_ROOT", "")
    _, tasks = _sh("tasklist", "/FI", "IMAGENAME eq CarlaUnreal*", "/NH")
    running = "CarlaUnreal" in tasks
    _, hooks = _sh("git", "config", "core.hooksPath")
    which = ".venv" if in_venv else "NOT the .venv: " + sys.executable
    return [
        f"python: {sys.version.split()[0]} ({which})",
        f"CARLA_ROOT: {root or 'NOT SET'}; server: {'running' if running else 'not running'}",
        "git hooks: "
        + ("on" if hooks == ".githooks" else "off (run: git config core.hooksPath .githooks)"),
    ]


def log_lines() -> list[str]:
    logs = sorted((ROOT / "logs").glob("*.log"), key=lambda p: p.stat().st_mtime)
    if not logs:
        return ["newest log: none"]
    newest = logs[-1]
    text = newest.read_text(encoding="utf-8", errors="replace").splitlines()
    keys = ("ended", "frame timing", "ERROR", "Traceback")
    hits = [line.split(": ", 1)[-1] for line in text if any(k in line for k in keys)]
    warns = sum("WARNING" in line for line in text)
    out = [f"newest log: logs/{newest.name} ({len(text)} lines, {warns} warnings)"]
    out += [f"  {h[:160]}" for h in hits[-3:]] or ["  no end summary (run was interrupted?)"]
    return out


def main() -> int:
    for line in git_lines() + gh_lines() + env_lines() + log_lines():
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
