---
name: end-session
description: Close a work session on EEG_Game - run checks, commit on a branch, push, open or update the PR, and write the work log.
---

Do these in order:

1. Never work on `main`. If changes are on `main`, create a branch named after the milestone or fix
   (for example `m2-traffic` or `fix-wheel-axes`) and move them there.
2. Run `ruff format .`, `ruff check .` and `pytest -q`. Fix failures before going on.
3. If a ROADMAP item was finished, tick its "Done when" lines in `docs/ROADMAP.md`.
   Add an entry at the top of `docs/WORKLOG.md` (below the intro): today's date, branch/PR,
   what changed, what was tested on this PC (exact command and result: frame rate, PASS/FAIL,
   what the owner reported), and open problems. Facts only.
4. If a decision or milestone status changed, update `docs/PROJECT_CONTEXT.md`.
5. Commit with a clear message, push the branch (ask first), and open or update the pull request
   with `gh pr create` / `gh pr edit`. The PR description says what changed, how it was tested and
   how to undo it.
6. Merge when it is ready: checks pass (`gh pr checks <n>`) and the owner has tried the change on
   this PC and said it works (docs-only changes need no PC test). Merge with
   `gh pr merge <n> --merge --delete-branch`. If a PR is stacked on another branch, merge the
   lower one first. If `gh` is not logged in, run `gh auth login --hostname github.com
   --git-protocol ssh --web` once with the owner (they click through the browser page).
7. Tidy up: `git switch main`, `git pull`, `git fetch --prune`, delete local branches that are
   merged (`git branch -d <name>`), and delete any leftover merged branch on GitHub with
   `git push origin --delete <name>`. Never delete `main` or a branch with an open PR.
8. Tell the owner in 3 lines: what was done, the PR link (merged or waiting, and why), and what is
   next. Suggest `/clear` before starting the next piece of work (it keeps token use low).
