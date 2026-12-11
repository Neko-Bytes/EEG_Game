---
name: start-session
description: Start a work session on EEG_Game - catch up on context, sync with GitHub and tidy branches, then carry on with the next ROADMAP item.
---

Keep it quick: one status call, a few targeted reads, no full-file reads beyond these.

1. Run `python tools/status.py` (git sync, uncommitted files, stale branches, open PRs, venv,
   CARLA, newest run log: all in one call).
2. Read `docs/PROJECT_CONTEXT.md` (Milestones table and Open questions are what matter most),
   the current milestone's section of `docs/ROADMAP.md`, and the newest entry of `docs/WORKLOG.md`
   (`sed -n '/^## /,$p' docs/WORKLOG.md | head -25`).
3. Act on what status printed:
   - Uncommitted changes: say what they are and ask what to do.
   - On a branch with commits not in main: stay on it (mid-work) and say so. Otherwise
     `git switch main && git pull`.
   - Merged branches listed: delete them (`git branch -d <name>`, `git push origin --delete <name>`).
     Never delete `main` or a branch with an open PR.
   - "WORKLOG has no entry" for a finished branch: write the missing entry before new work.
   - Python not the .venv, CARLA_ROOT missing, gh not logged in, git hooks off: fix or ask.
4. Tell the owner in 4 lines or fewer: where the project stands, what you will do now, and
   anything you need from them. If you need nothing, carry straight on with `/next`.
