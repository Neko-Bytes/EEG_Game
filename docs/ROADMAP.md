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
| Map | Town10HD (dense, 30 fps measured) with Town12 as the big-map option; see M2 for the numbers | Town12 traffic gets cheap enough for a dense city at 29+ fps |
| Navigation | On-screen arrows plus a distance to the turn ("Turn left in 80 m") | The owner finds them distracting |
| Baselines | 2 min eyes closed + 2 min eyes open (already in session.yaml) | The owner or study lead asks for 30 s |
| Photodiode input | Square on screen now; input route decided in M4 with the owner | The owner says which device the eego has free (AUX channel or Arduino) |
| Repo visibility | Public while there is no participant data | Remind the owner to make it private before the first real participant (M5) |
| Sound | pygame mixer, free sounds only (CC0 or self-made), stored in `assets/sounds/` with their licence in `assets/sounds/LICENSES.md` | Never pay for assets without asking |

## M2: A playable driving game first (owner's priority, 2026-12-11)
Goal: a game that is good to drive for 30 minutes before any shock event is built: a dense,
believable city, a natural car feel, a clear menu, sound, mirrors, steady 30 fps. No event
work until this milestone is done. One branch per part, each tried by the owner.

Measured 2026-12-11 (autopilot, High + DLSS, `tools/bench_drive.py`): Town10HD with 30 cars,
5 bikes, 60 people: 99.89% of frames at 29+ fps, CARLA 1.8 ms per frame (room for more).
Town12: at most 10 / 2 / 20 (traffic costs CPU there), needs the teleport bubble, which the
owner still sees. Town15: 23.6 fps even empty (not usable). ClearNight costs 2-5 fps.

Parts, in this order:
- a. Maps: per-map profiles in config (start places, recommended traffic, which weathers).
  Town10HD and Town12 (owner: both need realistic dense traffic and pedestrians, so find
  out why Town12 traffic costs so much CPU and cut it). Town15 not offered.
- b. Living city: whole-map persistent traffic on Town10HD (nothing teleports, so nothing
  pops up), cars that never block junctions or stand still for no reason (find the cause in
  the log first), parked cars along the kerbs (physics off: cheap), more people incl.
  standing groups. Defaults = the densest measured smooth.
- c. Car feel: brake reaches full force before the stiff end of the G923 pedal (a "brake
  strength" setting), throttle as now; paddle gears D/N/R (right up, left down, only below
  ~5 km/h), gear on screen; no creeping at start.
- d. Mirrors (owner: only the inside rear-view and the left side mirror, only if they cost
  no fps or feel; else skip with the reason): small rear-facing cameras (lower size, maybe
  half rate, as racing games do); cost measured first; anything that appears must be hidden
  from the mirrors too.
- e. Game UI: easy menu with standard controls (tabs, sliders, drop-downs); every setting in
  one place: map, start place, weather/time, traffic, graphics, mirrors, sound, brake
  strength; each map's own defaults; Esc pause menu.
- f. Sound: engine, road and wind, tyre screech, city ambience, each with a volume.

Done when:
- [ ] Tests for every pure part (settings, profiles, gears, mapping) pass without CARLA.
- [ ] A 30-minute drive on the PC with the default settings: no crash, 29+ fps for 99% of
      frames (log in `logs/`), all actors removed afterwards.
- [ ] Owner checks: traffic looks natural (nothing appears in view, nobody blocks for no
      reason), the city feels lived in, brake/throttle/gears feel right, the menu is easy,
      mirrors and sound are OK.

## M3: First events
Goal: the event framework works end to end with three events, testable without a full session.
1. Route: `tools/route_recorder.py` drives the route once and saves waypoints to
   `config/routes/<name>.yaml` with candidate event **slots** (places where a hazard can
   appear from cover: parked cars, crossings, junctions); `sim/route.py` gives the distance
   along it and the next turn; navigation arrows with a distance ("Turn left in 80 m");
   `drive --route <name>`. (Moved here from M2: only events need a fixed route.)
2. `tools/event_sandbox.py`: drive to a chosen slot and fire one chosen event on demand (or keep
   firing the same event at each lap), for tuning distances.
3. Events in `shocksim/events/`, each with Params in `config/events.yaml`:
   `lead_brake`, `ped_dash` (walker runs out from behind a parked vehicle), `cyclist_swerve`.
   Arm about 150 m before the slot, out of the driver's sight. Trigger by distance or a 2.0 s
   time-to-collision. Send ONSET in the frame the action starts.
4. Reaction logging: the first brake press and the first steering change above a threshold after
   onset, with their latency in ms (thresholds go in config).
5. Catch versions (look-alikes with no danger), for example a walker who stops at the kerb.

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
