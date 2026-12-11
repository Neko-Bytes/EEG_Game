---
name: setup-pc
description: One-time setup of the work PC for EEG_Game - install tools, Python environment, GitHub login, CARLA package and plugin, then verify with check_setup. Run when the owner types /setup-pc or asks to set up the PC.
---

The owner is a beginner and does not want to type commands. Do every step yourself and only
ask them for things a person must do (approve an install, finish a browser login, press pedals).
Before each step, say in one short line what you are about to do. Re-running this skill must be
safe: check first, and skip anything that is already done.

## 1. Tools
Check each with its version command. Install only what is missing, with winget:

| Tool | Check | Install |
| --- | --- | --- |
| Git | `git --version` | `winget install -e --id Git.Git --accept-source-agreements --accept-package-agreements` |
| Python 3.12 | `py -3.12 --version` | `winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements` |
| Node.js LTS | `node --version` | `winget install -e --id OpenJS.NodeJS.LTS --accept-source-agreements --accept-package-agreements` |
| GitHub CLI | `gh --version` | `winget install -e --id GitHub.cli --accept-source-agreements --accept-package-agreements` |

A new install is not on PATH until a new terminal starts. If a fresh tool is "not recognized",
call it by its full path (for example `C:\Program Files\GitHub CLI\gh.exe`) or ask the owner to
restart Claude Code (`/exit`, then `claude`) and type `/setup-pc` again.

Also check the NVIDIA driver with `nvidia-smi` (driver 570 or newer is needed for CARLA 1.0 on
an RTX 50-series GPU). If it is older, tell the owner; do not update drivers yourself.

## 2. Python environment
In the repo folder:
1. `py -3.12 -m venv .venv` (skip if `.venv` exists and runs Python 3.12).
2. `.venv\Scripts\python -m pip install --upgrade pip`
3. `.venv\Scripts\python -m pip install -r requirements.txt -e .[dev]` (dev pins the ruff version CI uses)
4. `git config core.hooksPath .githooks` (pre-commit runs the checks)
5. `.venv\Scripts\python tools\check.py` must print all ok.
Use `.venv\Scripts\python` for every later Python command.

## 3. GitHub login
`gh auth status`. If not logged in, ask the owner to type
`! gh auth login --hostname github.com --git-protocol ssh --web` (git pushes use SSH on this PC;
the browser login is interactive, so the owner runs it) and approve the code in the browser.

## 4. CARLA
1. Find CARLA: check `CARLA_ROOT` and the path under Hardware in `docs/PROJECT_CONTEXT.md`.
   If neither exists, ask the owner where they unzipped it.
   If CARLA is not downloaded at all, use the carla plugin's `download-carla` skill if available,
   otherwise give the owner the link https://github.com/carla-simulator/carla/releases (CARLA 1.0
   Windows package + AdditionalMaps) and wait.
2. Install the CARLA Python package that ships with it: find `carla-*cp312*.whl` under the CARLA
   folder (usually `PythonAPI\carla\dist`) and `pip install` it into `.venv`. Confirm with
   `.venv\Scripts\python -c "import carla; print(carla.__file__)"`.
3. Find the server executable (an `.exe` in the CARLA root such as `CarlaUnreal.exe`). Record its
   path in `docs/PROJECT_CONTEXT.md` under Hardware.

## 5. CARLA agentic plugin
Try `claude plugin marketplace add carla-simulator/carla-agentic-tools` and
`claude plugin install carla@carla-agentic-tools` from the shell. If those commands do not exist,
ask the owner to type these two lines into Claude Code, then restart it:
`/plugin marketplace add carla-simulator/carla-agentic-tools` and `/plugin install carla@carla-agentic-tools`.
After restart, set its CARLA_ROOT to the CARLA folder and run its prerequisite check. If the
plugin does not work on Windows, note it in the work log and carry on without it.

## 6. Verify
1. Ask before starting CARLA, then start the server executable in the background and wait about
   30 s for it to load.
2. `.venv\Scripts\python tools\check_setup.py`. Fix every FAIL you can. The EEG stream line may
   WARN if the eego software is not streaming; that is fine for now.
3. Wheel: run `.venv\Scripts\python tools\wheel_test.py`, ask the owner to turn the wheel fully
   left and right and press each pedal, then read the window title/console output with them and
   set the `controls:` axes in `config/session.yaml`. (If you cannot see the window, ask the owner
   to tell you which axis numbers move.)
4. Short drive test: `.venv\Scripts\python -m shocksim drive --windowed --minutes 2`; ask the owner
   how steering and pedals feel and collect the frame-rate log lines.

## 7. Finish
Run the end-session skill: branch `setup-pc-results` (if config changed), work log entry with
every version installed, CARLA path, check_setup results, axis numbers and frame rate; commit, push, merge into main.
Give the owner a 5-line plain-language summary.
