---
name: end-session
description: Close a work session on EEG_Game - run checks, commit on a branch, push, merge into main when tested, and write the work log.
---

Do these in order:

1. Never work on `main`. If changes are on `main`, create a branch named after the milestone or
   fix (e.g. `m2b-route`, `fix-wheel-axes`) and move them there.
2. `python tools/check.py`. Fix failures before going on.
3. If a ROADMAP item was finished, tick its "Done when" lines in `docs/ROADMAP.md`. Add an entry
   at the top of `docs/WORKLOG.md` (below the intro), 10 lines at most: date, branch, what
   changed, what was tested on this PC (exact command and result: frame rate, PASS/FAIL, the
   owner's words), open problems. Facts only.
4. If a decision or milestone status changed, update `docs/PROJECT_CONTEXT.md` (keep it under
   ~120 lines: replace outdated text instead of appending).
5. Commit and push the branch (`git push -u origin <branch>`). No pull requests.
6. Merge only when checks pass and the owner has tried the change on this PC (docs-only changes
   need no PC test): `git switch main && git pull && git merge --no-ff <branch> && git push`.
7. Tidy up: `python tools/status.py` lists merged branches; delete them locally and on GitHub.
   Never delete `main` or an unmerged work branch.
8. Tell the owner in 3 lines: what was done, the branch (merged or waiting, and why), what is
   next. Suggest `/clear` before the next piece of work.
