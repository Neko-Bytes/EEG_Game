# Work log

Newest first. Every work session adds an entry: date, branch/PR, what changed, what was
tested on the work PC and the result, problems left open. Keep entries short and factual so
anyone (or any AI session) can see what happened and revert a change if needed.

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
