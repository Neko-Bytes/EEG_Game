# EEG + driving game sync with Lab Streaming Layer (LSL)

> **What this folder is:** the EEG-laptop side of the study, built and tested on the lab
> laptop that runs the eego software: a stream checker, test stand-ins for the EEG and the
> game, and the XDF analysis script. It does not touch the game code (`shocksim/`). The game
> sends its own streams from `shocksim/recording/` (see the game's `docs/RECORDING.md`).

```
 GAME PC (shocksim)                         EEG LAPTOP
 ┌─────────────────────────┐   network    ┌───────────────────────────────────┐
 │ DrivingGameMarkers      │  (same LAN)  │ eego (acquiring) ─► EE225-... EEG │
 │ DrivingGameLog (JSON)   ├─────────────►│                         │         │
 │ DrivingGameTelemetry    │              │ LabRecorder ◄───────────┘         │
 │   (30 Hz car state)     │              │   └► session.xdf (all streams)    │
 └─────────────────────────┘              └───────────────────────────────────┘
```

LabRecorder saves all streams in one `.xdf` file and records the clock offset between the
two PCs, so the game's markers and telemetry line up with the EEG in the analysis.

## Files

| File | Runs on | What it does |
|---|---|---|
| `eeg_laptop/analyze_xdf.py` | Any | Shock-event epochs, reaction times from telemetry, average response per event type |
| `eeg_laptop/channel_labels.txt` | — | The 64 eego channel names (eego's LSL stream sends none), from the eego `.cnt` header |
| `eeg_laptop/check_streams.py` | EEG laptop | Lists the LSL streams it can see; `--watch` prints markers live |
| `eeg_laptop/fake_eeg.py` | EEG laptop | Test stand-in for the eego stream (66 ch @ 512 Hz, volts, no names) |
| `game_pc/fake_game.py` | Either | Test stand-in for the game's three streams, with shock events, a catch and braking |
| `game_pc/game_markers.py`, `GameMarkers.cs` | Game PC | Early stand-alone marker senders (old `disturbance_*` names); not needed with shocksim |

## What the analysis uses

| From | Used for |
|---|---|
| EEG (`EE225-...`, 64 ch) | Epochs from `--tmin` to `--tmax` around each onset (default −1 to +2 s), 0.5–40 Hz, baseline −0.5–0 s, epochs over 150 µV peak-to-peak rejected |
| `DrivingGameMarkers` | Onsets: every `<TYPE>_ONSET` (e.g. `PED_DASH_ONSET`); a type containing `catch` is a harmless look-alike. Incidents (`COLLISION_*`, `HARD_BRAKE`, `RED_LIGHT_RUN`, `LANE_INVASION`) are listed per epoch |
| `DrivingGameLog` | Details per marker (slot, `catch`, incident `cause`) |
| `DrivingGameTelemetry` | Speed at onset, brake reaction time (brake ≥ 0.10), steering reaction time (change ≥ 0.05), peak deceleration, within 3 s of onset |

Outputs next to the `.xdf` (or in `--out`): `<name>_onsets.csv` (one row per onset),
`<name>_onsets-epo.fif` (EEG epochs with that table as metadata, open with
`mne.read_epochs`) and `<name>_onsets_average.png` (average per event type at Fz, Cz, Pz).

```powershell
python eeg_laptop\analyze_xdf.py C:\DrivingEEG_Study\raw\sub-P01\ses-S001\eeg\<file>.xdf
```

Options: `--tmin/--tmax`, `--reject-uv` (0 keeps all), `--screen-delay-s` (marker-to-screen
delay, only if the game's `marker_offset_s` is still 0), `--rt-window-s`,
`--brake-threshold`, `--steer-threshold`. Old demo recordings (`disturbance_*`) still work.

> **To confirm in the first real recording:** `channel_labels.txt` assumes the LSL stream
> sends the channels in the same order as eego's `.cnt` file (both come from the same
> amplifier). Check with a blink: it should be largest on `EOG`, `Fp1`, `Fpz`, `Fp2`.

## One-time setup

**Both PCs**
1. Install Python 3.9+ and run `pip install pylsl`.
2. Put both PCs on the same network (a direct cable or a simple switch works best;
   university Wi-Fi often blocks the multicast LSL uses).
3. Allow LSL through Windows Firewall: UDP 16571 (discovery) and TCP/UDP 16572–16604
   (data), or allow `python.exe`, LabRecorder and the game.

**EEG laptop**
1. **EEG into LSL:** the eego software sends EEG over LSL itself; no separate app or SDK.
   As soon as eego is acquiring (from the impedance view on), the stream
   `EE225-000000-000546` switches from `idle` to **EEG: 66 channels at 512 Hz** (64 EEG in
   volts + trigger + sample counter). eego also publishes its own `Markers` stream.
2. LabRecorder 1.18.2 is installed in `C:\LSL\LabRecorder` (shortcut on the Desktop).
   `LabRecorder.cfg` sets the Study Root to `C:/DrivingEEG_Study/raw/` and the task to `driving`.
3. `pip install pyxdf mne numpy pandas matplotlib` (done on this laptop).

> Only one program can use the amplifier at a time: keep eego open and acquiring while
> LabRecorder records. If the `EE225-...` stream shows `idle` with 0 channels, eego isn't
> acquiring yet: start acquisition, then press **Update** in LabRecorder.

## Test run without participant or CARLA

1. `python eeg_laptop\fake_eeg.py`
2. Open LabRecorder.
3. `python game_pc\fake_game.py -n 6` (waits for LabRecorder).
4. In LabRecorder: **Update**, tick `FakeEEG` and the three `DrivingGame...` streams, **Start**.
5. When `fake_game.py` prints `FREE_DRIVE_END`, click **Stop**.
6. `python eeg_laptop\analyze_xdf.py <file>.xdf`: 6 onsets, the catch without a reaction.

## Each participant session

1. Fit the cap. In eego: **Acquire** → select the participant → **Next**, check impedances
   (aim below ~20 kΩ). Keep eego open and acquiring.
2. Start the game to its menu so its streams exist.
3. In LabRecorder: **Update**, tick the `EE225-...` streams and `DrivingGameMarkers`,
   `DrivingGameLog`, `DrivingGameTelemetry`; enter participant and session; click **Start**
   **before** the drive.
4. Run the session (baselines, practice, blocks). At the end click **Stop** in LabRecorder.
5. Run `analyze_xdf.py` on the file.

## One-window control (status + LabRecorder)

Double-click `Start_Study.bat` (or `python eeg_laptop/study_control.py`). One window shows
**CONNECT / DETECT / SYNC** for the game PC and the EEG, and below it the recording panel:
enter the participant ID, press **START RECORDING** (it opens LabRecorder, selects all streams,
names the file `raw/sub-<P>/ses-<S>/eeg/..._run-<n>_eeg.xdf` and starts), **STOP**, then
**Analyze last recording**. Start only unlocks when all three steps are green. It warns about
test streams (`FakeEEG`) or two senders with the same name, and raises an alert if a stream goes
quiet while recording. `eeg_laptop/sync_status.py` alone is the read-only status window;
`eeg_laptop/lab_recorder.py` is the LabRecorder remote-control wrapper.
