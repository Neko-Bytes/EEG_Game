# Work log

Newest first. Every work session adds an entry: date, branch/PR, what changed, what was
tested on the work PC and the result, problems left open. Keep entries short and factual so
anyone (or any AI session) can see what happened and revert a change if needed.

## 2026-12-23 · branch claude/traffic-rebuild-plan (not merged)
- Owner's decision: build our own traffic as in `docs/TRAFFIC_REBUILD.md`, on this branch.
- Merged claude/project-thread-emxtc0; built the lane map, driver model, junction rule, steering
  and pedals, config section `traffic_model`; repaired the CARLA test script; lights off by default.
- Tested offline only: 192 tests; 80 cars, 6 x 170 s with a participant (5 with traffic lights): no
  overlaps, no contact with the participant, no lasting jams, rare hard braking (47 car-frames).
  Earlier 8 x 5 min runs had neither lights nor participant and hid two reservation bugs, now fixed.
  Not run in CARLA: another Windows login's program was using the whole graphics card.
- Mistake, corrected: `config/player.yaml` (menu choices) was committed once; now ignored.
- Next: run `Traffic Spike.bat` when the card is free, then tune the steering of real cars, then
  spawning. Branch starts from old `main`, without the m2-* .. sound-recorded work.

## 2026-12-11 · branch m2a-traffic (merged to main)
- Big map: Town12 at High + DLSS 67% (camera `enable_dlss`), 10 cars, 2 bikes, 20 people,
  ClearNoon weather. `tools/bench_drive.py` (autopilot): 98.4-99.4% of frames at 29+ fps.
  More traffic is CPU-bound (37 vehicles 21 fps); Epic + DLSS 78%.
- Traffic bubble: cars/people left far behind move to junction-free, out-of-view spots;
  people only onto streamed navmesh points (spectator follows the car). Moved people walking
  afterwards: 6/6. Loop profiler names slow parts; leftover actors cleared at start.
- Crash safety: GPUCrash on Town12 (UE 5.8 Nanite/VSM hang) -> `tools/windows/gpu_timeout_10s.reg`
  (owner to apply), clear message when CARLA dies, start_carla restarts a frozen server.
- Brake 1800 Nm + gamma 0.5 (measured 60->0: 1500 Nm 12.8 m / 1.08 g).
- Owner test (Drive.bat): "Yes it is good" but: spawning should be GTA-like (hidden, not only
  behind), brake feels like a fixed deceleration, accelerator should feel like Forza/real.
- Open: owner's 14:34 fps dip unexplained; frames ~98.5-99.4% (goal 99%).

## 2026-12-11 · branch no-pr-workflow (merged to main)
- Owner's choice: no pull requests. Claude commits on a work branch, pushes, and merges into
  `main` itself with `--no-ff` once checks pass and the owner has tried it. Updated CLAUDE.md,
  PROJECT_CONTEXT, ROADMAP, the next/end-session/start-session/setup-pc skills and reviewer.
- `tools/status.py` no longer needs `gh` (no PR list). Merged `claude-setup` into main; deleted
  the old `EEG-software` and `claude-setup` branches on GitHub. Tested: check.py all ok.

## 2026-12-11 · branch claude-setup (Claude setup review on the PC)
- `tools/status.py`: one-call session snapshot (git, stale branches, PRs, venv, CARLA, newest
  log, missing WORKLOG entry). `tools/check.py`: format + lint + tests, one line when green;
  CI runs the same script with ruff pinned (0.17.6) in pyproject `dev`.
- Hooks: `.claude/hooks/session_start.py` points `python` at `.venv` (plain `python` on this PC
  is 3.15); `.claude/hooks/after_edit.py` formats edited .py files and reports lint at once;
  `.githooks/pre-commit` blocks failing commits (`git config core.hooksPath .githooks`, set).
- Removed the `checker` subagent (a cold subagent cost more than the one-line script).
  `log-analyst` only for long logs; `reviewer` reads diff hunks, not whole files.
- Skills: start-session uses status.py; next/end-session use check.py; setup-pc fixed
  (SSH login, CARLA path from PROJECT_CONTEXT, dev deps, git hooks).
- Type checking: pyright 1.1.414 (pinned) in check.py, CI and the edit hook; fixed its 12 errors
  (None checks, one dataclass check, test typing). No behaviour change.
- Context trimming and tools not added (RTK, Caveman, Ponytail, pyright-lsp): see
  docs/SETUP_CLAUDE_CODE.md. The settings for it are pasted by the owner.
- Not applied (Claude may not edit its own settings): hooks block for `.claude/settings.json`;
  the owner adds it. Tested: hook scripts run from another folder; check.py all ok.
- Found earlier today: the m2a-traffic branch had no WORKLOG entry; drive on 2026-12-11 ran
  26.7-28 fps for 40 s while driving, and Ctrl+C loses the frame-timing summary (fix in m2a).

## 2026-12-07 · branch claude-workflow (cloud Claude session)
- Claude Code on the PC is now the lead; the owner no longer reports back to the cloud Claude.
- Added `docs/ROADMAP.md`: M2-M6 steps, "Done when" checks, defaults for open questions.
- Added `/next` skill (plan, build in tested steps, owner test, review, merge, log) and three
  subagents in `.claude/agents/`: checker (haiku), log-analyst (haiku), reviewer (sonnet).
- CLAUDE.md: "You are the lead", "Working efficiently" and compact instructions;
  start-session tidies branches and continues into /next; end-session ticks ROADMAP.
- Not changed: settings.json still asks before `git push` (a cloud session may not widen
  permissions); the owner can pick "always allow" on the PC.
- Old merged branches on GitHub (m0-foundation, m1-drive, setup-pc-skill, setup-pc-results,
  driving-feel, branch-cleanup) are deleted by the PC at the next /start-session.

## 2026-12-07 · branch branch-cleanup (cloud Claude session)
- Merged PR #5 (driving feel) after owner's test drive. Rule added: Claude merges its own PRs
  once checks pass and the owner has tried the change, then deletes merged branches
  (CLAUDE.md, end-session skill, settings.json allows `gh pr merge` and branch deletes).
- Merged branches m0-foundation, m1-drive, setup-pc-skill, setup-pc-results, driving-feel
  still exist on GitHub (the cloud session cannot delete branches); the PC session deletes
  them at its next /end-session.

## 2026-12-07 · branch driving-feel (stacked on setup-pc-results)
- 30 Hz simulation (was 60 Hz target at 15 fps = world 4x slower than real time).
- `tools/start_carla.py`: CARLA offscreen, quality from `carla.server_quality` (High).
- Display draws CARLA's BGRA bytes directly (~6 ms saved per frame); `bgra_to_rgb` removed.
- `tools/calibrate_wheel.py`: one step per wheel-button press, per-pedal values, live test
  screen, saves into session.yaml keeping comments (`config.set_yaml_values`).
- Handling: 36 deg steering lock, flat steering curve, 1500 Nm brakes, brake_gamma 0.7.
- Tested on PC: calibration saved (steer -1.0/+1.0, centre -0.0003; brake emergency press
  -0.797). Drives of 3 min and 2 min: 30 fps throughout (worst 29.7), sim time = real time.
  Owner: steering, gas and smoothness feel right; brake right after the torque/curve change.
  103 tests pass.
- Open: force feedback (M6; G HUB centering spring for now); car's interior wheel static;
  GitHub CLI not logged in (pushes use SSH, PRs opened via link).

## 2026-12-07 · branch setup-pc-results (/setup-pc on the work PC)
- Installed: Python 3.12.10, Node.js 26.14.0, GitHub CLI 2.106.1 (Git 2.56.1 was present).
  NVIDIA driver 610.88 (RTX 5060 Ti). `.venv` with requirements; 96 tests pass.
- CARLA 1.0 at `C:\Users\EEG-Game\Downloads\CARLA_1.0\Carla-1.0-Win64-Shipping`
  (`CarlaUnreal.exe`); carla 1.0 cp312 wheel installed; CARLA_ROOT user variable set.
  Plugin `carla@carla-agentic-tools` installed (active after a Claude Code restart).
- check_setup: all PASS after changing the ego car to `vehicle.lincoln.mkz` (`mkz_2020`
  does not exist in CARLA 1.0). EEG LSL stream WARN (eego not streaming yet; expected).
- G923 axes (measured): steer 0, gas 1, brake 2, clutch 3; pedals +1 up, -1 down.
- Test drive: works, but only ~15 fps (target 60), so the world ran ~4x slower than real time.
  Profiling: CARLA render ~50 ms/frame with its preview window at Epic. With
  `-RenderOffScreen`: Epic 38 ms, High 23 ms, Medium/Low ~19 ms; our client ~8 ms.
- Owner feedback: calibration window too fast (wants one step at a time), gas weak, brake
  needs too much pressure, steering not 1:1, car's interior wheel does not turn (no CARLA
  car animates it from Python; owner chose to leave it as is).
- Owner decisions: 30 fps at High quality, realistic 900° steering. Git pushes over SSH,
  commits as "EEG-PC". GitHub CLI login not done (not needed with SSH; PRs opened by link).
- Next (new branch `driving-feel`): step-by-step calibration tool, 30 Hz real-time sim,
  CARLA launched offscreen at High, realistic steering ratio and pedal curves.

## 2026-12-07 · PR #1, #2 (cloud Claude session)
- M0 foundation and M1 free drive written; 96 tests pass in CI.
- Not yet run on the work PC: CARLA connection, G923 axes and driver camera untested.
- Next: Claude Code on the work PC runs tools/check_setup.py, tunes the G923 axes, then M2.
