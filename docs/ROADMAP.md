# Roadmap (what to build next, and when it counts as done)

This is the work plan for Claude Code on the work PC. Take the first milestone whose status in
`docs/PROJECT_CONTEXT.md` is not "done", build it in the steps below, and check every
"Done when" line before you merge. Each milestone part is one branch, merged into `main` without a PR (split a big one into
numbered parts, for example `m3a-event-sandbox`, `m3b-lead-brake`).

The owner does not relay anything to another Claude. You are the lead on this repo: decide
technical questions yourself using the defaults below, write down the decision in
PROJECT_CONTEXT, and ask the owner only for things a person must do or judge.

## Defaults for open questions (use these unless the owner says otherwise)
| Question | Default | Change it when |
|---|---|---|
| Map | Town10HD, with a route that visits as many different streets as possible | In M2, measure fps and the route length on Town12 (or Town13). Switch only if it holds 29+ fps at High and gives a loop of at least 4 km without repeats. Tell the owner the numbers. |
| Navigation | On-screen arrows plus a distance to the turn ("Turn left in 80 m") | The owner finds them distracting |
| Baselines | 2 min eyes closed + 2 min eyes open (already in session.yaml) | The owner or study lead asks for 30 s |
| Photodiode input | Square on screen now; input route decided in M4 with the owner | The owner says which device the eego has free (AUX channel or Arduino) |
| Repo visibility | Public while there is no participant data | Remind the owner to make it private before the first real participant (M5) |
| Sound | pygame mixer, free sounds only (CC0 or self-made), stored in `assets/sounds/` with their licence in `assets/sounds/LICENSES.md` | Never pay for assets without asking |

## M2: City life and route
Goal: a living city and a fixed route the driver follows, stable for 30 minutes.
1. `sim/traffic.py`: Traffic Manager cars (`traffic.vehicles`), walkers with the AI controller
   (`traffic.walkers`), and cyclists (bike blueprints driven by the Traffic Manager). Seeded with
   `traffic.seed`, so it is reproducible. Everything is registered in the ActorRegistry. Use the CARLA
   plugin's skills for spawning walkers and the Traffic Manager in sync mode.
2. `tools/route_recorder.py`: drive the route once and save the waypoints to
   `config/routes/<name>.yaml`, with candidate event **slots** (places where a hazard can appear from
   cover: parked cars, crossings, junctions). `sim/route.py` loads the route, gives the distance along
   it, and gives the next turn.
3. Navigation arrows in `devices/display.py` (a small arrow and distance at the top of the screen).
   Leaving the route shows "Turn around when safe", and a re-route takes the driver back.
4. Engine sound in `devices/audio.py` (pitch follows speed) as a System.
5. `drive` command gains `--route <name>`; a run log goes to `logs/` with fps statistics.
6. Map check (see Defaults table): measure, write the result in PROJECT_CONTEXT.

Done when:
- [ ] Tests for the route maths, slot loading and traffic config pass without CARLA.
- [ ] A 30-minute drive on the PC: no crash, fps at 29+ for 99% of frames (log in `logs/`),
      all actors removed afterwards (check with a fresh `check_setup`).
- [ ] Owner checks: the traffic looks natural, the arrows are easy to follow, the engine sound is OK.

## M3: First events
Goal: the event framework works end to end with three events, testable without a full session.
1. `tools/event_sandbox.py`: drive to a chosen slot and fire one chosen event on demand (or keep
   firing the same event at each lap), for tuning distances.
2. Events in `shocksim/events/`, each with Params in `config/events.yaml`:
   `lead_brake`, `ped_dash` (walker runs out from behind a parked vehicle), `cyclist_swerve`.
   Arm about 150 m before the slot, out of the driver's sight. Trigger by distance or a 2.0 s
   time-to-collision. Send ONSET in the frame the action starts.
3. Reaction logging: the first brake press and the first steering change above a threshold after
   onset, with their latency in ms (thresholds go in config).
4. Catch versions (look-alikes with no danger), for example a walker who stops at the kerb.

Done when:
- [ ] Event lifecycle tests with a fake world pass; every spawned actor is tracked and cleaned up.
- [ ] In the sandbox each event fires at the right spot 10 times out of 10, and never in view
      while arming.
- [ ] Owner checks: each event looks believable and is avoidable at the speed limit.

## M4: EEG sync
Goal: markers and driving data land in the same recording as the EEG, with known timing.
1. `recording/lsl.py`: a marker outlet (string markers, irregular rate) and a telemetry outlet
   (speed, steer, throttle, brake, position, at the frame rate). `recording/csv_log.py` does the same to CSV
   under `data/<participant>/` (never read or committed).
2. `tools/timing_test.py`: flashes the photodiode square N times with PHOTODIODE_TEST markers so the
   delay between marker and screen can be measured in the recording.
3. A short guide in `docs/RECORDING.md`: start the eego LSL stream, start LabRecorder, select the
   streams, and record.

Done when:
- [ ] Tests for marker formatting and sinks pass without pylsl (the outlet is behind an interface).
- [ ] Owner checks: LabRecorder shows the EEG, markers and telemetry streams together. The XDF opens with
      pyxdf (`analysis/load_xdf.py`). The measured screen delay (mean and spread) is written in
      PROJECT_CONTEXT.

## M5: Full session
Goal: `python -m shocksim run --participant P01` runs the whole study.
1. The remaining events: `red_light`, `cut_in`, `oncoming_drift`, `ambulance` (with a siren sound), and
   `door_open` if CARLA can open a parked car's door from Python (otherwise replace it and say why).
2. `session/phases.py`: setup check, baselines (dark screen or fixation cross, with a tone), practice,
   3 blocks with the seeded plan, and a survey after each block (three 0-5 questions answered with the wheel
   buttons). A clean abort with Esc sends SESSION_ABORTED.
3. Save the plan to `data/<participant>/schedule.json` before driving.

Done when:
- [ ] Phase-order and schedule tests pass. A dry run with `--minutes-scale 0.1` (short phases)
      finishes without errors.
- [ ] Owner checks: a full dry run with the eego recording, and all markers present in the XDF.
- [ ] Reminder sent to the owner: make the repo private before real participants.

## M6: Polish and pilot
1. Force feedback on the G923 (road feel, centring) as a device System. Use the G HUB spring until then.
2. Tuning from the pilot drivers: distances, speeds, traffic density.
3. `analysis/`: load the XDF, epoch the EEG around ONSET markers, and a frontal beta power starter notebook or script.

Done when:
- [ ] Owner checks: 2-3 pilot drivers complete sessions; the recordings are reviewed together.
