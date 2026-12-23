# Work log

Newest first. Every work session adds an entry: date, branch/PR, what changed, what was
tested on the work PC and the result, problems left open. Keep entries short and factual so
anyone (or any AI session) can see what happened and revert a change if needed.

## 2026-12-23 · branch sound-recorded (not merged, stacked on lsl-status)
- Sound packs built 2026-12-18 (`182e0a6`): recorded engine loops resampled per rpm, ambience, per-car
  traffic voices with distance and pan, menu sliders and sound set (`docs/SOUNDS.md`).
- Not tested with recordings: `assets/sounds` is still empty, a person must download them. The last
  play log used `synth` with the master volume at 0.
- Play logs today: Town12 ran at 2.6-2.8 fps (`world_step` ~365 ms); the 12:14 Town10HD log ends at
  FREE_DRIVE_START with no summary. Likely cause: a Python program of the other Windows login
  (`rptu-meas`, running since 2026-12-22 12:56) uses ~100% of the GPU and 11.5 GB of its memory, seen
  at 14:00 with CARLA closed. To confirm: drive again once it is stopped.
- Cloud Claude pushed a traffic rebuild plan and code today (`origin/claude/traffic-rebuild-plan`,
  `origin/claude/project-thread-emxtc0`). Both start from old `main` (7132b0d), without this stack; the
  code conflicts in config.py, drive.py and runner.py and never ran against CARLA. Not adopted yet.
- Open: owner's test of the whole stack, then merge; decision on the traffic rebuild; recordings.

## 2026-12-18 · branch lsl-status (not merged, stacked on m4a-logging)
- LSL streams now open at game start; status light in the launcher and the pause menu; test
  sender tool (`939afc5`).
- Accident events in free drive: six events, timing plan, reaction logging, menu choice
  "Accident events" (Normal / Often / Off), never on the big map; debris gap fix (`3645617`).
- Tested: autopilot runs earlier (see the 2026-12-15 entry); last play log 2026-12-17, 37 s,
  97.5% of frames at 29+ fps, 0 warnings. Owner has not yet judged the events on the G923.
- Open: owner test of events and traffic; photodiode timing test; real LabRecorder check.
- Next: branch `sound-recorded` (recorded engine and traffic sound instead of synthesis).

## 2026-12-15 · branches m2-fixes, m4a-logging (not merged, stacked on m2-sound)
- m2-fixes (owner's test report): fullscreen filled only a quarter of a 4K screen at 150% scaling
  -> `FULLSCREEN | SCALED`; launcher Start button had no text -> plain tk buttons; Esc menu has
  Restart; bus stops: not our code (Town12 props cannot be moved or listed from Python), asked the
  owner where. Traffic: "do not block the box" rule (`sim/traffic_rules.py`), 26 -> 13 cars sitting
  in junctions in a 200 s probe, 99.67% smooth; `carla.min_sun_altitude_deg` 40 (glare below 30);
  colour cannot be changed from CARLA 1.0 (suggest NVIDIA digital vibrance).
- m4a-logging: LSL outlets (markers, JSON log, 30 Hz telemetry) + per-drive files + incident
  detectors (collision by kind, hard brake, red light run, solid line) with `cause` driver or
  scenario; docs `RECORDING.md`, `EVENTS.md` (scenario catalogue). Tested with
  `tools/recording_test.py` (autopilot 40 s, LSL listeners, a barrier dropped in front): marker
  arrival delay 0.3 ms median, telemetry 1201 of 1201 frames, files equal to the stream, collision
  logged as COLLISION_OBJECT cause=driver, 99.92% of frames at 29+ fps.
- Later 2026-12-15 (m4a-logging): Town12 traffic/fps. Highway traffic: road-ahead spots + ring 120-380 m
  (13.5 -> 15.9 cars within 300 m). fps: caused by 40 walking people (CPU), not the new code
  (A/B runs); Town12 now 25 walkers + actors sleep beyond 300 m (94.5% in test). Lane sensor costs
  ~3 ms (`recording.lane_sensor`). Drivers differ (speed/gap spread). `traffic audit` logs every
  abrupt stop near the driver with its reason. `docs/TRAFFIC.md` has the research and numbers.
  Owner: player.yaml still says 40 walkers: press "Use recommended traffic".
- Accident events built (m4a-logging): `events/hazards.py` (lead_brake, ped_dash, debris, cut_in,
  oncoming_drift, cyclist_swerve), `core/free_plan.py` (timing), EventSystem with reaction logging,
  menu choice "Accident events" (Normal / Often / Off), never on Town12 (owner). Autopilot tests:
  all six fire at TTC and clean up; the collisions they caused were tagged `scenario:<type>`.
  Owner must judge believability and avoidability on the G923.
- Open: real LabRecorder + eego check on the EEG laptop; photodiode timing test (sets
  `marker_offset_s`); the laptop's `analyze_xdf.py` needs our marker names; events themselves
  (M3) are next; owner has not yet tried m2-fixes.

## 2026-12-11 · branches m2b-feel-spawning, m2c-game-menu, m2-city, m2-car-feel, m2-mirrors, m2-launcher, m2-sound (not merged, stacked)
- m2b/m2c (earlier today): pedals untouched read as released, GTA-style hidden spawning,
  pygame game menu and Esc pause. Owner test: not good enough (cars appearing/standing in
  view, brake weak, menu hard to use, wanted maps); replanned M2.
- m2-city: map profiles (Town10HD default, Town12); stuck-car repair with red-light queue
  detection (Town10HD 3 min: 21 really stuck, 13/13 moved cars drove off); TM reset + road
  height when moving cars; standing groups; mesh culling off after the owner saw pavements
  popping. Town10HD 36/6/70/20: 99.96% at 29+. Town12 28/5/40/12: 97.7%, people missing after
  a fresh map load (navmesh not streamed; search now ticks the world).
- m2-car-feel: brake reach (full at 72% of travel), R/N/D paddles, gear on screen; reverse
  and neutral checked in CARLA.
- m2-mirrors: inside + left mirror cameras; 86% smooth -> off (owner: both or none).
- m2-launcher: Tk launcher with tabs, tooltips, per-map defaults; smoke test found and fixed
  a slider that changed a default while building. Full flow tested with simulated keys.
- m2-sound: synthesised loops, 0.0 ms per frame; full flow 99.86% smooth.
- Not tested by the owner yet; the 30-minute drive is the owner's test.
- Open: G923 paddle button numbers (4 up / 5 down) unverified; Town12 traffic thinner;
  owner actions: `tools/windows/gpu_timeout_10s.reg`, desktop shortcut.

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
