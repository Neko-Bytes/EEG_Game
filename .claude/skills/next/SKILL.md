---
name: next
description: Build the next piece of EEG_Game from docs/ROADMAP.md - plan, build in small tested steps, have the owner try it, merge and log. Use when the owner says next, continue, build M2 (or any milestone), or asks what to do.
---

Work through one ROADMAP milestone (or one numbered part of it) per run.

1. **Pick.** Find the first milestone in `docs/PROJECT_CONTEXT.md` that is not "done" and read
   its section in `docs/ROADMAP.md`. If a branch for it already exists (`git branch -a`), carry on
   there; otherwise `git switch main && git pull` and create `m<N>-<short-name>`.
   If the milestone is big, split it into parts (one PR each) and say which part you are doing.
2. **Plan.** Write a short plan in the conversation: files to add or change, the tests you
   will add, which "Done when" lines this part covers, and anything you need from the owner.
   For CARLA APIs, check the CARLA plugin skills first. Only stop for the owner's OK if the plan
   changes a decision in PROJECT_CONTEXT; otherwise go ahead.
3. **Build in small steps.** After each step, run `ruff format . && ruff check . && pytest -q
   --tb=short` (or the `checker` subagent). Fix the code, never the test, unless the test is wrong.
   Commit each working step with a clear message.
4. **Try it on the PC.** Start CARLA with `python tools/start_carla.py` if it is not running,
   then run the feature yourself (short runs, with logs to `logs/`), and use `log-analyst` to read
   the logs. Fix what you can see before involving the owner.
5. **Owner test.** Ask the owner for only the human checks in "Done when", in 3 lines or fewer:
   the exact thing to do (for example "drive the route for 5 minutes") and what to look out for.
   Note their answer word for word in the work log.
6. **Review and PR.** Ask the `reviewer` subagent to check the diff. Fix what it finds. Then push
   and open the PR (`gh pr create`), saying what changed, how it was tested and how to undo it.
7. **Merge.** When the checks pass (`gh pr checks <n>`) and the owner's test is OK, run
   `gh pr merge <n> --merge --delete-branch`, then `git switch main && git pull && git fetch
   --prune`, and delete the local branch.
8. **Record.** Tick the "Done when" lines in ROADMAP. Update the milestone status and any
   decisions in PROJECT_CONTEXT. Add the WORKLOG entry (or run `/end-session`). Commit the docs on
   the same branch before merging when you can.
9. **Report** to the owner in 3 lines: what now works, the PR link, and what is next. Suggest
   `/clear` before the next part.
