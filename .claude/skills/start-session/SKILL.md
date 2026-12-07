---
name: start-session
description: Start a work session on EEG_Game - catch up on context, sync with GitHub and tidy branches, then carry on with the next ROADMAP item.
---

Do these in order. Keep it quick: no full-file reads beyond the ones named here.

1. Read `docs/PROJECT_CONTEXT.md`, the "Defaults" table and the current milestone in
   `docs/ROADMAP.md`, and the newest 2 entries of `docs/WORKLOG.md`.
2. Run `git status` and `git fetch --prune`. If there are uncommitted changes, say what they are
   and ask what to do. Otherwise switch to `main` and `git pull`, unless a branch is mid-work
   (then stay on it and say so).
3. Run `gh pr list` and check the status of each open PR. Tidy up: delete local branches already merged
   into main (`git branch --merged main`), and any remote branch that is merged and has no open PR
   (`git push origin --delete <name>`). Never delete `main`.
4. Quick environment check: the `.venv` Python is in use, `CARLA_ROOT` is set, and whether the
   CARLA server is running (`tools/start_carla.py` starts it).
5. Tell the owner in 4 lines or fewer: where the project stands, what you will do now, and
   anything you need from them. If you need nothing from them, carry straight on with `/next`.
