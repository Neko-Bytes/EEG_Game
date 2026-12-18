# Project context (read this first)

Background and decisions for any AI or human picking up this project. Keep it current:
when a decision changes, update this file in the same branch.

## The study
- EEG "driver surprise" experiment. Reference: Tayama & Kameda, APMAR 2023 (Unity, VR, 30 s turns,
  frontal beta power). Our version: monitor (no VR), sessions of at least 30 minutes of driving.
- Participants drive a city while scripted shock events happen; every event onset must be
  time-locked to the EEG via an LSL marker.
- Survey after each block, 0-5 scale: how surprised, how nervous, how close to real-life surprise.

## Hardware (work PC)
- i7-14700, RTX 5060 Ti 16 GB, 32 GB RAM, Windows 11.
- Logitech G923 wheel + pedals (G HUB, PC mode).
- EEG: ANT Neuro eego mylab. Supports LSL in both directions: "Enable LSL EEG streaming" and
  "Network Events" (string or int32 markers). Recording with LabRecorder (XDF).
- CARLA 1.0 server: `C:\Users\EEG-Game\Downloads\CARLA_1.0\Carla-1.0-Win64-Shipping\CarlaUnreal.exe`
  (CARLA_ROOT = that `Carla-1.0-Win64-Shipping` folder). NVIDIA driver 610.88.
- Photodiode on the screen corner square to measure display delay (input route still open).

## Decisions made (Dec 2026)
- **Platform: CARLA 1.0** (Unreal Engine 5.8, supports RTX 50-series with driver 570+).
  Chosen over Unity because the owner wants no paid assets and the most realistic city;
  CARLA ships free towns, traffic, walkers and cyclists. Events limited to what CARLA can do
  without custom animation (no falling pedestrian).
- **Map:** start on Town10HD. Custom maps only later (needs source build + Unreal Editor;
  CARLA's Unreal MCP can help with that).
- **Language:** Python only; CARLA itself is not modified.
- **No paid assets** unless essential.
- **Branches, no PRs** (2026-12-11, owner): Claude commits on a work branch, pushes, and merges
  it into `main` itself (`--no-ff`) once checks pass and the owner has tried it; then deletes
  the branch. No pull requests.
- **Claude Code on the PC is the lead** (2026-12-07): the owner works only with it and does not
  report back to the cloud Claude. It decides technical questions using ROADMAP defaults.
- **Claude Code runs on the work PC** in this repo, with CARLA's agentic plugin
  (`carla@carla-agentic-tools`).
- **30 Hz at High quality** (2026-12-07): 60 fps at 1080p is not reachable on the RTX 5060 Ti
  (render ~23 ms at High, ~38 ms at Epic). Simulation step 1/30 s, so the world moves at
  real-time speed. CARLA always starts offscreen via `tools/start_carla.py`.
- **Driving feel** (2026-12-07, owner tested): G HUB 900 deg / sensitivity 50 / centering
  spring on; 36 deg road-wheel lock (12.5:1), no steering reduction at speed; brakes
  1500 Nm/wheel (~1 g), brake_gamma 0.7, emergency-stop press = 100% brake. Calibrate with
  `tools/calibrate_wheel.py`. Car's interior steering wheel does not turn (CARLA limit;
  owner chose to leave it).

- **Map: Town12, big map** (2026-12-11, owner: "a huge map with whatever traffic works";
  replaces Town10HD). Measured with `tools/bench_drive.py` (autopilot, 60-90 s): Town12 at
  High + DLSS 67% with 10 cars, 2 bikes, 20 people: 30.0 fps, 99.0-99.4% of frames at 29+.
  More traffic is CPU-bound (37 vehicles: 21 fps; + 60 people: 17 fps). Epic + DLSS: 78%,
  too heavy. Town10HD_Opt (40/6/60 traffic) stays available by changing `carla.map`.
- **DLSS on** (2026-12-11): the CARLA camera's `enable_dlss` halves render time at High
  (16 -> 8.6 ms on Town12). Without it Town12 reached only 98%.
- **Traffic bubble** (2026-12-11): CARLA 1.0 has no dormant-actor respawn, so
  `sim/traffic.py:TrafficBubble` moves cars, bikes and people left >300 m behind to free spots
  120-250 m from the driver (3 per 2 s, 0.2 ms per frame).
- **Crash safety** (2026-12-11): Town12 crashed once with an NVIDIA "GPUCrash" (UE 5.8
  Nanite/shadow GPU hang after map load, known UE issue; Windows resets the GPU after 2 s).
  Fixes: `tools/windows/gpu_timeout_10s.reg` (owner applies), leftover actors removed at
  start, clear message when CARLA dies, `start_carla.py` restarts a frozen CARLA.
- **Pipelined world step** (2026-12-07): CARLA simulates step k+1 while rendering the
  picture of step k (`sim/stepper.py`). Full traffic: 45 ms -> 26 ms per frame. Cost: one
  frame (33 ms) more between wheel and screen. Events reach the screen 2 loop frames after
  they act; the photodiode square skips the one draw in between so it lights up in the
  event's picture. M4's timing test must confirm this with the real photodiode.
- **Traffic types** (2026-12-07): cars/vans/trucks/buses/motorbikes, cyclists, pedestrians,
  seeded; ambulance, fire truck and police car kept for events.

- **Playable game before events** (2026-12-11, owner): M2 is now "a playable driving game"
  (dense city, car feel, menu, mirrors, sound, 30 fps); events start in M3 only after it.
  The fixed route moved to M3.
- **Map measurements** (2026-12-11, autopilot, High + DLSS): Town10HD 30 cars / 5 bikes /
  60 people 99.89% smooth (CARLA 1.8 ms); Town12 max ~10 / 2 / 20, its teleport bubble is
  visible to the owner; Town15 23.6 fps empty (dropped). ClearNight costs 2-5 fps.

- **Owner choices for M2** (2026-12-11): maps Town10HD and Town12, BOTH with realistic dense
  traffic and pedestrians (Town12 must get cheaper, not just sparse); a launcher window with
  standard controls before the drive, Esc pause menu in the game; mirrors: only the inside
  rear-view mirror and the left side mirror, and only if they cost no fps or feel; otherwise
  skip them and tell the owner why.

- **M2 build decisions (2026-12-11).** Default map Town10HD: whole-map traffic is natural and
  smooth (99.9%); Town12 stays as the "big map" with the bubble, which is fragile by nature
  (teleports, late navmesh streaming), so no more time goes into it unless the owner asks.
  No mesh culling (pavements popped). Mirrors measured too expensive (86%), off (owner: both
  or none). Launcher in Tk (ships with Python, native widgets), pygame only for the drive,
  loading screen and pause. Sounds synthesised (no asset licences). Own test runs are short;
  the owner's drive is the long test.
- **Recording and incidents (2026-12-15).** Direct EEG integration = LSL into the laptop's
  LabRecorder (one XDF, clock offset recorded by LabRecorder). Stream `DrivingGameMarkers` keeps the
  laptop's name and carries the plain marker name; `DrivingGameLog` has the same marker as JSON
  (same timestamp); `DrivingGameTelemetry` 30 Hz float32. Every marker is stamped once with the LSL
  clock in `LoopContext.emit`; the screen delay (2 frames) is measured by the M4 photodiode test and
  goes in `recording.marker_offset_s`, not guessed. Files per drive in `data/<date>_<kind>/`
  (events.csv, timeline.txt, telemetry.csv, meta.json). Incidents (collision vehicle/person/object,
  hard brake, red light run, solid line) are logged in every drive with `cause=driver` or
  `scenario:<type>` (event under way or ended < 5 s ago). Details: `docs/RECORDING.md`.
- **Scenarios (2026-12-15).** Catalogue, fairness rules and rate limit in `docs/EVENTS.md`. Free
  drive has no route, so hazards are placed dynamically on the lane ahead, not at recorded slots.

- **Accident events only on the small map (2026-12-15, owner).** Town12 stays free of accident scenes
  (micro-sleep recording); `free_events.allowed: false` there. Free drive places events dynamically
  (see `docs/EVENTS.md`).

## Planned events (no custom animation needed)
lead_brake, ped_dash (walker runs out from behind a parked vehicle), cyclist_swerve, red_light
(car runs a red light), cut_in, oncoming_drift, ambulance (siren played by our audio, CARLA has
no sound), door_open. Plus harmless "catch" look-alikes.

## Session design
Setup check -> eyes-closed baseline -> eyes-open baseline -> 5 min practice -> 3 x 10 min blocks
(5-6 event slots each, one catch) -> survey after each block. At least 60 s between onsets,
no event type twice in a row, types balanced; plan seeded by participant ID.

## Milestones
| # | Goal | Status |
|---|------|--------|
| M0 | Foundation: config, markers, schedule, loop, event base, setup check | done: PR #1 |
| M1 | Free drive with G923, driver camera, display, photodiode square | done: PR #2, #4 (PC setup), #5 (driving feel; tested 30 fps, owner OK) |
| M2 | A playable driving game: maps, living city, car feel + gears, mirrors, menu, sound | built 2026-12-11 on stacked branches m2-city .. m2-sound; waiting for the owner's test, then merge |
| M3 | Event framework in use + first events + event sandbox tool | |
| M4 | LSL markers and telemetry, photodiode timing test | part a built 2026-12-15 (branch m4a-logging: LSL + files + incident log, tested with listeners); photodiode timing test and the real LabRecorder check are open |
| M5 | Remaining events, sounds, scheduler wiring, baselines, blocks, surveys | |
| M6 | Force feedback, tuning, pilot, analysis starter | |

## Open questions
- Map size: decided Town12 (see Decisions). The M2b route on a 10 x 10 km map can be long
  without repeating streets.
- Navigation: on-screen arrows (planned) or spoken directions?
- Photodiode input: eego AUX channel or Arduino LSL stream?
- Baseline lengths: 2 min each or 30 s?
- Repo is public; make private before recording participants.

## Links
- Roadmap with "Done when" checks and defaults for open questions: `docs/ROADMAP.md`
- Implementation plan (living doc): https://claude.ai/artifact/X2tG76Ri8P9xn4Fbsdg6KJ
- Platform research: https://claude.ai/artifact/Xa8DMiJCnov2UJQy4EMqtT
- Agentic CARLA docs: https://carla-ue5.readthedocs.io/en/latest/agent_skills/

## Decision 2026-12-18: recorded car and traffic sound
Synthesised engine sounded bad. Sound now comes from packs (`assets/sounds/<pack>/pack.yaml`,
see `docs/SOUNDS.md`): recorded interior engine loops resampled per rpm, one city ambience,
and per-car traffic voices (6 nearest cars, distance + panning). `pack: synth` stays as the
fallback. Small CC0/CC-BY packs may be committed with credits. Waiting for the owner to
download the recordings (Freesound needs a login) and judge the sound on the G923.
