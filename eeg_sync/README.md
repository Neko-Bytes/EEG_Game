# EEG + driving game sync with Lab Streaming Layer (LSL)

> **What this folder is:** the EEG-laptop side of the study, built and tested on the lab
> laptop that runs the eego software. It holds the stream checker, a fake EEG stream for
> rehearsals, the XDF analysis script and a stand-alone marker sender for testing. It does
> not touch `shocksim/`. The game will send its own markers from `shocksim/recording/` (M4).
> `analyze_xdf.py` still expects the demo marker names (`disturbance_*`) and will be updated
> to the game's names (`*_ONSET`, `BLOCK_*`).

```
 GAME PC                                EEG LAPTOP
 ┌────────────────────┐   network     ┌──────────────────────────────┐
 │ Driving game        │  (same LAN)   │ eego amplifier ─► eego LSL app│
 │  └ sends markers ───┼──────────────►│                    │          │
 │    "DrivingGame-    │               │ LabRecorder ◄──────┘          │
 │     Markers"        │               │   └► session.xdf (EEG+markers)│
 └────────────────────┘               └──────────────────────────────┘
```

LabRecorder saves both streams in one `.xdf` file and records the clock offset
between the two PCs, so the markers line up with the EEG in the analysis.

## Files

| File | Runs on | What it does |
|---|---|---|
| `game_pc/game_markers.py` | Game PC | Python marker sender (import it into a Python game, or `--demo` to test) |
| `game_pc/GameMarkers.cs` | Game PC | Same thing for a Unity game (needs LSL4Unity) |
| `eeg_laptop/check_streams.py` | EEG laptop | Lists the LSL streams it can see; `--watch` prints markers live |
| `eeg_laptop/fake_eeg.py` | EEG laptop | Fake EEG stream for rehearsing without the amplifier |
| `eeg_laptop/analyze_xdf.py` | Any | Epochs around disturbances, reaction times, average-response plot |

## One-time setup

**Both PCs**
1. Install Python 3.9+ and run `pip install pylsl`.
2. Put both PCs on the same network (a direct cable or a simple switch works best;
   university Wi-Fi often blocks the multicast LSL uses).
3. Allow LSL through Windows Firewall: UDP 16571 (discovery) and TCP/UDP 16572–16604
   (data), or allow `python.exe`, LabRecorder and the game.

**EEG laptop**
1. **EEG into LSL (confirmed working):** the eego software sends EEG over LSL itself, so
   no separate app or SDK is needed. As soon as eego is acquiring (from the impedance view
   on), the stream `EE225-000000-000546` switches from `idle` to **EEG: 66 channels at
   512 Hz**: 64 EEG channels in volts, plus a trigger channel and a sample counter. eego
   also publishes its own `Markers` stream under the same name.
   - eego sends no channel names. `analyze_xdf.py` calls them Ch1–Ch64 unless you put the
     64 labels (in eego's order, one per line) in `eeg_laptop/channel_labels.txt`.
   - `analyze_xdf.py` reads the unit (V) from the stream, so `--unit` is no longer needed.
2. LabRecorder 1.18.2 is installed in `C:\LSL\LabRecorder` (shortcut on the Desktop).
   `LabRecorder.cfg` sets the Study Root to `C:/DrivingEEG_Study/raw/` and the task to `driving`.
3. `pip install pyxdf mne numpy pandas matplotlib` (done on this laptop).

> In LabRecorder, tick both `EE225-...` streams (EEG and Markers) and `DrivingGameMarkers`.
> If eego isn't acquiring yet, the stream shows as `idle` with 0 channels: start eego
> acquisition first, then press **Update**. Always press **Start** in LabRecorder
> *before* starting the drive, or `game_start` is missed.

> **Important:** only one program can use the amplifier at a time. If eego's built-in LSL
> works, keep the eego app open and acquiring while LabRecorder records. If you need a
> separate eego LSL app instead, check impedances in the eego app, then close it before
> starting the LSL app.

**Game PC**
- If the game is in Python, import `game_markers.py` and call `markers.send(...)` at each event.
- If it's in Unity, add LSL4Unity and `GameMarkers.cs`, then call
  `GameMarkers.Instance.Disturbance("pedestrian")` in the frame the disturbance appears,
  plus `ReportBrake(pedalValue)` every frame.
- Marker names: `game_start`, `disturbance_<type>`, `brake_response`, `steer_response`, `game_end`.

## Test run (before the first participant)

1. EEG laptop: `python eeg_laptop/fake_eeg.py` (or the real eego LSL app).
2. Game PC: `python game_pc/game_markers.py --demo -n 5`.
3. EEG laptop: `python eeg_laptop/check_streams.py`. Both lines should say **OK**.
4. Open LabRecorder, click **Update**, tick both streams, set the file name, click **Start**.
   The demo starts sending once the recorder connects.
5. When the demo prints "Demo done", click **Stop** in LabRecorder.
6. `python eeg_laptop/analyze_xdf.py <your file>.xdf` (add `--unit uV` for the fake EEG).
   You should get 5 epochs and a reaction-time CSV.

## Each participant session

1. Fit the cap. In eego: **Acquire** → select the participant → **Next**, then check impedances.
   Keep eego open and acquiring. It streams the EEG to LSL.
2. Start LabRecorder, click **Update**, tick the `EE225-...` streams and `DrivingGameMarkers`,
   enter the participant and session, then click **Start**.
   (The marker stream only appears once the game is running. Start the game to its menu
   first, then press Update.)
3. Start the drive. The game sends `game_start`, every disturbance and every brake response.
4. At the end, the game sends `game_end`. Then click **Stop** in LabRecorder.
5. Run `analyze_xdf.py` on the file.

## Notes

- Send the disturbance marker in the **same frame** the event becomes visible. Screen
  refresh adds roughly 8–16 ms of fixed lag; measure it once with a photodiode if exact
  timing matters.
- `game_markers.py` also writes a CSV log on the game PC as a backup.
- Check the EEG unit coming out of the eego LSL app (V or µV) and pass `--unit` to match.
