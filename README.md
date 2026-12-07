# EEG_Game: driving shock simulator

A CARLA 1.0 driving simulator for an EEG study of driver surprise. The participant
drives a city with a Logitech G923 while scripted shock events happen (a car braking
hard, a pedestrian running out, a cyclist swerving...). Every event onset is sent as a
marker over Lab Streaming Layer (LSL) to the EEG recording.

**Status:** milestone M1. You can check the PC setup, generate event plans and drive
the city with the G923 (no traffic or events yet).

Using Claude Code on the work PC? Follow [docs/SETUP_CLAUDE_CODE.md](docs/SETUP_CLAUDE_CODE.md).

## 1. One-time setup on the work PC (Windows 11)

1. **NVIDIA driver** 570 or newer (needed for RTX 50-series with CARLA 1.0).
2. **CARLA 1.0**: download the Windows package `CARLA_1.0.zip` (and `AdditionalMaps`)
   from the [CARLA releases page](https://github.com/carla-simulator/carla/releases),
   unzip to a short path such as `C:\CARLA`. Install the Visual C++ Redistributable if asked.
3. **Python 3.12** from python.org (tick "Add python.exe to PATH").
4. **Git** from git-scm.com.
5. **Logitech G HUB**, with the G923 switched to PC mode.
6. **LabRecorder** from the LSL project, and in the eego software turn on
   *LSL EEG streaming* and *Network Events*.

Then, in a terminal (PowerShell):

```powershell
cd C:\
git clone https://github.com/Neko-Bytes/EEG_Game.git
cd EEG_Game
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
# install the CARLA Python package that ships with the server (pick the cp312 file):
pip install (Get-ChildItem C:\CARLA\PythonAPI\carla\dist\carla-*cp312*.whl).FullName
```

If the wheel is not in that folder, search the CARLA folder for `carla-*.whl`.

## 2. Check the setup

Start CARLA (double-click the `.exe` in `C:\CARLA`), wait for the city to appear, then:

```powershell
.\.venv\Scripts\Activate.ps1
python tools/check_setup.py
```

Every required line should say `PASS`. `WARN` lines are optional for now
(for example, the EEG stream only shows when the eego software is streaming).

From the laptop, with CARLA running on the work PC and both on the same network:

```powershell
python tools/check_setup.py --host <work-PC-IP-address>
```

## 3. Make an event plan

```powershell
python -m shocksim plan --participant P01
```

This prints which event happens in which slot of each block and saves it to
`data/P01/schedule.json`. The same participant ID always gives the same plan.

## 4. Drive (milestone M1)

First find the wheel's axis numbers (only needed once):

```powershell
python tools/wheel_test.py
```

Turn the wheel and press each pedal. If the `steer`, `throttle` and `brake` labels sit
on the wrong axes, or "mapped" shows the pedals backwards, change the `controls:` values
in `config/session.yaml`.

Then, with CARLA running:

```powershell
python -m shocksim drive              # full screen, G923
python -m shocksim drive --windowed   # in a window, easier while testing
python -m shocksim drive --keyboard   # W/S/A/D or arrow keys, no wheel needed
```

Press **Esc** to stop. Every 10 seconds the terminal prints the frame rate; it should
stay at 60. The camera position (`ego:` in `session.yaml`) can be tuned so the view
sits at the driver's eyes.

Tip: CARLA's own window also renders the city, which costs GPU time. If the frame rate
drops, start CARLA with the `-RenderOffScreen` option; the driver view still works.

## Project layout

| Folder | What it holds |
| --- | --- |
| `config/` | All settings (`session.yaml`) and event numbers (`events.yaml`) |
| `shocksim/core/` | Pure Python: markers, schedule, clock, settings loading |
| `shocksim/sim/` | Talking to CARLA |
| `shocksim/devices/` | Wheel, keyboard, screen, sound |
| `shocksim/recording/` | LSL and CSV outputs |
| `shocksim/events/` | One file per shock event |
| `shocksim/session/` | Main loop and session phases |
| `tools/` | Setup check and test tools |
| `tests/` | Automatic tests (`pytest`) |
| `data/` | Participant recordings, never uploaded to GitHub |

## For developers

```powershell
pip install pytest ruff
ruff format . ; ruff check . ; pytest -q
```

See `CLAUDE.md` for the architecture rules.
