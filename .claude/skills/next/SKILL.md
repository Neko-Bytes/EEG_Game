---
name: next
description: Build the next piece of EEG_Game from docs/ROADMAP.md - plan, build in small tested steps, have the owner try it, merge and log. Use when the owner says next, continue, build M2 (or any milestone), or asks what to do.
---

Work through one ROADMAP milestone (or one numbered part of it) per run.

1. **Pick.** Find the first milestone in `docs/PROJECT_CONTEXT.md` that is not "done" and read
   only its section in `docs/ROADMAP.md`. If a branch for it exists (`git branch -a`), carry on
   there; otherwise `git switch main && git pull` and create `m<N><part>-<short-name>`.
   Split a big milestone into parts (one branch each) and say which part you are doing.
2. **Plan (the step that prevents rework).** Short plan in the conversation: files to add or
   change, tests to add, which "Done when" lines this part covers, and the measurable target
   (e.g. "29+ fps for 99% of frames", "fires within 1 m of the slot"). Read only the code you
   will touch (grep for the symbol first). For CARLA code, read `shocksim/sim/CLAUDE.md`, then
   the CARLA plugin skills (`list_skills`, `read_skill`), then the web; never guess an API.
   List the owner-facing choices (how something looks, feels or sounds) and ask them in ONE
   message before building, with a recommended default for each. Stop for the owner's OK only
   for those choices or a change to a decision in PROJECT_CONTEXT.
3. **Build in small steps.** Write the pure-Python logic and its test first, then the CARLA or
   pygame glue. The edit hook formats each file and reports lint at once. After each step run
   `python tools/check.py` (one line when green). Fix the code, never the test, unless the test
   is wrong. Commit each working step (the pre-commit hook blocks failing commits).
4. **Try it on the PC.** `python tools/start_carla.py` if CARLA is not running, then run the
   feature yourself with a short run (`python -m shocksim drive --windowed --minutes 1`). Read the
   end of the log (`python tools/status.py`, or `log-analyst` for long logs). Fix what you can
   see before involving the owner.
5. **Owner test.** Ask only for the human checks in "Done when", in 3 lines or fewer: the exact
   thing to do (e.g. "double-click Drive.bat, drive 5 minutes, end with Esc") and what to look
   for. Note their answer word for word for the work log.
6. **Review.** Ask the `reviewer` subagent (once per branch). Fix MUST findings. Push the branch.
   No pull requests (owner's choice).
7. **Record, then merge.** On the branch: tick the "Done when" lines in ROADMAP, update the
   milestone status and decisions in PROJECT_CONTEXT, add the WORKLOG entry; commit and push.
   When checks pass and the owner's test is OK: `git switch main && git pull &&
   git merge --no-ff <branch> && git push`, then `git push origin --delete <branch>`,
   `git branch -d <branch>`, `git fetch --prune`.
8. **Report** to the owner in 3 lines: what now works, that it is merged, what is next. Suggest
   `/clear` before the next part.
