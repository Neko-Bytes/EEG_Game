---
name: end-session
description: Close a work session on EEG_Game - run checks, commit on a branch, push, open or update the PR, and write the work log.
---

Do these in order:

1. Never work on `main`. If changes are on `main`, create a branch named after the milestone or
   fix (e.g. `m2b-route`, `fix-wheel-axes`) and move them there.
2. `python tools/check.py`. Fix failures before going on.
3. If a ROADMAP item was finished, tick its "Done when" lines in `docs/ROADMAP.md`. Add an entry
   at the top of `docs/WORKLOG.md` (below the intro), 10 lines at most: date, branch/PR, what
   changed, what was tested on this PC (exact command and result: frame rate, PASS/FAIL, the
   owner's words), open problems. Facts only.
4. If a decision or milestone status changed, update `docs/PROJECT_CONTEXT.md` (keep it under
   ~120 lines: replace outdated text instead of appending).
5. Commit, push the branch, and open or update the PR (`gh pr create` / `gh pr edit`): what
   changed, how it was tested, how to undo it.
6. Merge only when `gh pr checks <n>` passes and the owner has tried the change on this PC
   (docs-only changes need no PC test): `gh pr merge <n> --merge --delete-branch`. Merge a stacked
   PR's lower branch first. If `gh` is not logged in, ask the owner to type
   `! gh auth login --hostname github.com --git-protocol ssh --web`.
7. Tidy up: `python tools/status.py` lists merged branches; delete them locally and on GitHub.
   Never delete `main` or a branch with an open PR.
8. Tell the owner in 3 lines: what was done, the PR link (merged or waiting, and why), what is
   next. Suggest `/clear` before the next piece of work.
