# EEG_Game: rules for AI sessions

CARLA 1.0 driving simulator for an EEG "driver surprise" study. Participants drive a
city (Town10HD) with a Logitech G923 on a monitor; scripted shock events fire at route
slots; every event onset is sent as an LSL marker to the ANT Neuro eego mylab recording.
Sessions: baselines, 5 min practice, 3 x 10 min blocks, 0-5 surveys after each block.

Read `docs/PROJECT_CONTEXT.md` first (decisions, hardware, milestone status), then
`docs/ROADMAP.md` (what to build next and when it counts as done). Keep both current.

## You are the lead
The owner works only with you here and does not relay to any other Claude. Decide technical
questions yourself (ROADMAP has defaults for the open ones), write each decision in
PROJECT_CONTEXT, and keep going. Ask the owner only for what a person must do or judge.
Usual loop: `/start-session` → `/next` (build, verify, owner test, merge) → `/end-session`.

## The developer
The owner is a beginner. Claude Code runs on the work PC (Windows 11, PowerShell, Git Bash
available) next to CARLA, the G923 and the eego. Explain changes in plain language, run
what you can yourself, and ask the owner only for things a person must do or judge
(pressing pedals, how driving feels, wearing the EEG cap). Keep each branch to one milestone part.

## CARLA's agentic tools
The `carla` plugin (carla-simulator/carla-agentic-tools) gives step-by-step skills for
installing, running and scripting CARLA. Use its skills (list_skills / read_skill) before
inventing CARLA procedures, but keep this repo's architecture rules below.

## Architecture rules (enforced by tests/test_layering.py)
1. `shocksim/core/` is pure Python: never imports carla, pygame, pylsl or other shocksim layers.
2. Only `shocksim/sim/` (and `events/`, `tools/`) import carla. Import it inside functions
   so modules stay importable without CARLA.
3. Only `shocksim/devices/` imports pygame. Only `shocksim/recording/` imports pylsl.
4. `events/` may use core and sim, never devices, recording or session.
5. `session/` wires everything together; nothing imports session. Any layer may import
   `shocksim/config.py` (pure dataclasses).
6. No magic numbers: tunables go in `config/*.yaml` with the unit in the key name
   (`_s`, `_m`, `_px`, `_deg`, `_mps`) and a typed dataclass field in `config.py`
   or the event's `Params`.
7. Marker names come only from `shocksim/core/markers.py`. Emit via `ctx.emit(...)`.
8. One main loop (`session/loop.py`) owns time. New per-frame work = a new System with
   setup/tick/teardown, added to the ordered list in `session/runner.py`.
9. Events subclass `events/base.py:ShockEvent`, are registered with `@register("name")`,
   and pass every spawned actor to `self.track()`.
10. CARLA is always left clean: use `sim/connection.py:carla_session`.

## Change history (so every change can be checked and undone)
- No pull requests (owner's choice, 2026-12-11). Work on one branch per milestone part or fix,
  commit and push it as you go, then merge it into `main` yourself once checks pass and the
  owner has tried it on the PC (docs need no PC test):
  `git switch main && git pull && git merge --no-ff <branch> && git push`.
  Never squash or rebase (a merge commit per part keeps every part revertable with one revert).
- Keep GitHub tidy: after a merge, delete the branch on GitHub and locally
  (`git push origin --delete <branch>`, `git branch -d <branch>`). Only `main` and unmerged
  work branches should exist.
- Small commits with clear messages; never rewrite or force-push history.
- At the end of every work session, add an entry at the top of `docs/WORKLOG.md`: date,
  branch, what changed, what was tested on the PC and the result, open problems.
- Update `docs/PROJECT_CONTEXT.md` when a decision or milestone status changes.

## Checks
    python tools/check.py        # format + lint + types (pyright) + tests; one line when all pass
Run it after each step and before every commit. Hooks do the rest: after every Edit/Write the
changed .py file is formatted and lint problems are reported at once; the git pre-commit hook
(`.githooks/`, on via `git config core.hooksPath .githooks`) blocks commits that fail the checks.
Tests must run without CARLA, pygame or pylsl installed (CI has none of them).

## Working efficiently (quality first, then tokens)
- Start of a session: `python tools/status.py` gives git, environment and the newest log in
  one call. `python` means the repo's `.venv` (SessionStart hook; if status says it is not the
  .venv, use `.venv/Scripts/python`). Run commands from the repo root without a `cd ... &&` prefix so they match the allowed-command list.
- Plan before code for anything over ~50 lines: list the files you'll touch and the "Done when"
  checks, then build in small steps (pure logic + test first, CARLA/pygame glue second).
- Past sessions burned most tokens on: whole-file `cat`s of several modules at once, Reading big
  screenshots (up to 400 KB each, twice) and the CARLA `list_skills` dump (22 KB). Grep for the
  symbol first, shrink or crop a screenshot before Reading it (one per question), call
  `list_skills` with a `group` only when the skill name is not already known.
- Read only what you need: grep/glob first, then the lines you need (offset/limit), not whole
  files. Don't re-read files you just edited. Never paste whole logs or large diffs.
- Quiet output: `-q`, `--tb=short`, `| tail -30`. Short run logs: read their last lines;
  long ones (30-min drives, sessions): the `log-analyst` subagent.
- Subagents start cold and cost a lot: use `reviewer` once per branch before merging and `log-analyst` only for
  long logs; do everything else inline. CARLA questions: CARLA plugin skills first, then the web.
- No trial and error: if a fix fails twice, stop, find the root cause (logs, a small test that
  reproduces it), and say what it is before trying again.
- Write each newly verified CARLA fact or trap into `shocksim/sim/CLAUDE.md` on the same branch.
- One milestone (or part) per conversation. After merging, tell the owner to type `/clear`;
  if a conversation passes ~150k tokens (`/context`) mid-task, suggest `/compact`.

## Compact instructions
When compacting, keep: the current branch, the ROADMAP item and its unchecked
"Done when" lines, decisions made this session, failing tests and their errors, and what the
owner reported. Drop file contents that can be re-read.

## Data
Never commit anything under `data/` (participant recordings). Claude is set not to read `data/`
(see `.claude/settings.json`); put program run logs and debug output in `logs/` instead.
Both folders are git-ignored. The repo may be public.
