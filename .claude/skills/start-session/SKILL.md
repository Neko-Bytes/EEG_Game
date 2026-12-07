---
name: start-session
description: Start a work session on EEG_Game - catch up on context, sync with GitHub, and propose the next step.
---

Do these in order, then stop and wait for the owner's go-ahead:

1. Read `docs/PROJECT_CONTEXT.md` and the newest 3 entries of `docs/WORKLOG.md`.
2. Run `git status` and `git fetch`. If there are uncommitted changes, list them and ask what to do.
   Switch to `main` and `git pull` unless a branch is mid-work (then stay on it and say so).
3. List open pull requests with `gh pr list` and their check status.
4. Check the environment quickly: `.venv` exists and is the Python in use; CARLA is installed at
   CARLA_ROOT (C:\CARLA by default); is the CARLA server running? (Do not start it without asking.)
5. Tell the owner, in 5 lines or fewer, in plain language:
   - where the project stands (current milestone, what was last tested),
   - what you propose to do next and roughly how long,
   - anything you need from them (a physical action, a decision).
