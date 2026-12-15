# Recording: how the game's log reaches the EEG recording

```
 GAME PC (this repo)                         EEG LAPTOP
  markers + details + telemetry               eego -> LSL EEG stream
  (LSL outlets, same names as the     LAN     LabRecorder saves EEG + game streams
   laptop's eeg_sync README)  ─────────────►  in ONE session.xdf, aligned by LSL
  + files in data/<drive>/                    (clock offset between the PCs recorded)
```

The direct route is LSL: nothing is copied by hand and no clocks are set by us. LabRecorder
records our streams next to the EEG and stores the clock offset, so the markers and the EEG
share one timeline. The files are a backup and a readable log.

## Streams (names in `config/session.yaml`, `recording:`)
| Stream | Type | Content |
|---|---|---|
| `DrivingGameMarkers` | Markers, string, irregular | the plain marker name, e.g. `PED_DASH_ONSET`, `COLLISION_VEHICLE` |
| `DrivingGameLog` | Log, string, irregular | the same marker as one JSON line with all details, **same timestamp** |
| `DrivingGameTelemetry` | Telemetry, float32, 30 Hz | one row per frame, channels in `core/telemetry.py` (also the stream's channel labels) |

Tick all three next to the eego streams in LabRecorder.

## Timing
- Every marker is stamped once, in the frame it is sent, with the LSL clock (`pylsl.local_clock()`),
  and the same number is used for the LSL sample, `events.csv` and `timeline.txt`.
  Pushing it costs well under a millisecond.
- The picture shows the event 2 frames (~66 ms at 30 fps) after the marker, because the world
  step is pipelined. The photodiode square lights in that same picture. The M4 timing test
  measures marker-to-screen delay with the photodiode; put the result in `marker_offset_s`.
- Telemetry is stamped when read, one row per frame.

## Files per drive: `data/<date_time>_<kind>/` (git-ignored)
| File | Use |
|---|---|
| `events.csv` | every marker: LSL time, sim time, frame, name, cause, details JSON |
| `timeline.txt` | the same, one readable line per marker |
| `telemetry.csv` | the car's state every frame |
| `meta.json` | start time, LSL time at start, git commit, map, weather, clock used |

## Reading the log
- `cause=driver` is bad driving; `cause=scenario:<type>` is a crash during or just after a
  scenario (`recording.event_aftermath_s`).
- Incident markers: `COLLISION_VEHICLE | COLLISION_PERSON | COLLISION_OBJECT` (details: `other`,
  `speed_kmh`, `impulse_ns`), `HARD_BRAKE` (`decel_mps2`), `RED_LIGHT_RUN`, `LANE_INVASION`.
- Telemetry `event_id` is 0 when no scenario is active, otherwise 1 + the event type's index in
  alphabetical order (listed in `events.csv` details once events exist).

## Before a session
1. Start the game to the menu or the drive so the streams exist, then in LabRecorder press
   Update, tick the EEG, Markers and the three Driving streams, press **Start before** the drive.
2. `python tools/recording_test.py --seconds 60` checks the whole chain without the EEG
   (listeners stand in for LabRecorder).
3. The laptop's `analyze_xdf.py` still looks for the old `disturbance_*` names: it needs updating
   to our `*_ONSET` / `COLLISION_*` names (that file is on the `eeg-laptop-sync` branch and is
   not touched from here).

## LSL status light (2026-12-15)

The game opens its three LSL streams the moment it starts (before the launcher shows), so the
recording PC can connect while the participant is still choosing settings. The launcher and the
Esc menu show one status line: green = an EEG stream is visible and a recorder is reading our
streams, amber = streams live but still waiting for the EEG stream and/or the recorder, red =
LSL could not start. `lsl_api.cfg` (`KnownPeers`) in the home folder lists the other PC when
multicast does not cross the switch. To test the link without the game:
`python tools/lsl_test_sender.py --seconds 120` (close the game first: same stream names).
