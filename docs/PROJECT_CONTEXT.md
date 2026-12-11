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
| M2 | Traffic, walkers, cyclists, recorded route with arrows, engine sound | next |
| M3 | Event framework in use + first events + event sandbox tool | |
| M4 | LSL markers and telemetry, photodiode timing test | |
| M5 | Remaining events, sounds, scheduler wiring, baselines, blocks, surveys | |
| M6 | Force feedback, tuning, pilot, analysis starter | |

## Open questions
- Map size: Town10HD loops repeat over 30 min; try Town12/Town13 in M2?
- Navigation: on-screen arrows (planned) or spoken directions?
- Photodiode input: eego AUX channel or Arduino LSL stream?
- Baseline lengths: 2 min each or 30 s?
- Repo is public; make private before recording participants.

## Links
- Roadmap with "Done when" checks and defaults for open questions: `docs/ROADMAP.md`
- Implementation plan (living doc): https://claude.ai/artifact/X2tG76Ri8P9xn4Fbsdg6KJ
- Platform research: https://claude.ai/artifact/Xa8DMiJCnov2UJQy4EMqtT
- Agentic CARLA docs: https://carla-ue5.readthedocs.io/en/latest/agent_skills/
