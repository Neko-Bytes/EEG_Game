---
name: end-session
description: Close a work session on EEG_Game - run checks, commit on a branch, push, open or update the PR, and write the work log.
---

Do these in order:

1. Never work on `main`. If changes are on `main`, create a branch named after the milestone or fix
   (for example `m2-traffic` or `fix-wheel-axes`) and move them there.
2. Run `ruff format .`, `ruff check .` and `pytest -q`. Fix failures before going on.
3. Add an entry at the top of `docs/WORKLOG.md` (below the intro): today's date, branch/PR,
   what changed, what was tested on this PC (exact command and result: frame rate, PASS/FAIL,
   what the owner reported), and open problems. Facts only.
4. If a decision or milestone status changed, update `docs/PROJECT_CONTEXT.md`.
5. Commit with a clear message, push the branch (ask first), and open or update the pull request
   with `gh pr create` / `gh pr edit`. The PR description says what changed, how it was tested and
   how to undo it. Never merge it yourself unless the owner says so.
6. Tell the owner in 3 lines: what was done, the PR link, and what is next.
