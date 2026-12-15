# Accident scenarios (shock events): catalogue and rules

Goal: sudden, believable, impactful hazards that produce a clean "surprise" response in the
EEG, without turning the drive into a crash simulator. Written 2026-12-15.
**Built 2026-12-15 (free drive, `events/hazards.py`): lead_brake, ped_dash, debris, cut_in, oncoming_drift,
cyclist_swerve. Only on the small map (Town10HD); the big map (Town12) never has accident events
(owner: it is used to record micro-sleep).** Not built yet: red_light, left_turn_across, door_open,
pull_out, lead_swerve_reveal, npc_crash_ahead, ambulance, reverse_out.

## Rules for every scenario
1. **Sudden, but avoidable.** The hazard becomes visible/starts moving with a time to collision
   (TTC) of 1.5-2.5 s at the driver's current speed. A driver who reacts in ~1 s and brakes
   hard can stop. Nothing is scripted to hit the driver; a crash happens only because the
   driver reacted late or wrongly. (Unavoidable crashes would cause rage and bad data.)
2. **Rare.** At most 5-6 per 10-minute block, at least 60 s apart, never the same type twice in
   a row, types balanced, plus 1 harmless look-alike ("catch") per block. Fixed per participant
   by the seeded plan (`core/schedule.py`).
3. **Fair conditions.** A scenario only fires when the driver is going 25-70 km/h on a straight
   stretch, not in a junction, not reversing, with no other scenario or crash aftermath going
   on. Otherwise it waits up to a time limit, then logs `<TYPE>_SKIPPED` with the reason.
4. **Out of sight until it starts.** Actors are armed 40-80 m ahead behind cover or beyond view
   and never appear in the driver's view while arming.
5. **Clean-up.** Every actor goes through `self.track()`; the world is left tidy.
6. **Free drive has no fixed route**, so hazards are placed dynamically on the lane ahead of the
   car (`waypoint.next(...)`), not at pre-recorded slots. (Decision 2026-12-15.)

## Catalogue
Real crash types, most common first. "Build" is the milestone; "How" is the CARLA method.

| Event (`type`) | What the driver sees | How (CARLA) | Build |
|---|---|---|---|
| `lead_brake` | Car ahead slams the brakes (rear-end crash) | Lead car spawned/captured ahead, TM speed -> 0 with hard brake lights | M3 |
| `ped_dash` | Person runs into the road from behind a parked car/bus | Walker + controller at kerb behind a parked vehicle, run speed across lane | M3 |
| `cyclist_swerve` | Cyclist swerves into the lane (obstacle, door, pothole) | Bike actor, lateral offset ramp via TM lane offset | M3 |
| `cut_in` | Car from the next lane cuts in with a short gap | TM forced lane change with the driver's speed, small gap | M5 |
| `red_light` | Cross traffic runs a red light at a junction (T-bone risk) | TM `ignore_lights` 100 % for one cross car timed to arrive with you | M5 |
| `left_turn_across` | Oncoming car turns left across your path (most common junction crash) | Oncoming TM car with a left-turn path, no yielding | M5 |
| `oncoming_drift` | Oncoming car drifts over the centre line (head-on) | Oncoming car, lane offset ramps to the driver's lane for ~1.5 s, then back | M5 |
| `door_open` | Parked car door swings open (dooring) | `vehicle.open_door()` on a parked car, if CARLA 1.0 supports it | M5 |
| `pull_out` | Parked car or side-street car pulls out in front | Parked car autopilot on at the trigger, accelerates into the lane | M5 |
| `debris` | Box/tyre/barrier appears in the lane (fell off a truck) | `static.prop.*` spawned 40 m ahead in lane, in a gap behind a lead truck | M5 |
| `lead_swerve_reveal` | Lead car swerves away and reveals a stopped car | Two cars: stopped one ahead, lead dodges late | M5 |
| `npc_crash_ahead` | Two cars collide ahead and block the road | Two cars driven into each other off to the side with a spin; lane left open | M5 |
| `ambulance` | Siren from behind, you must pull over | Ambulance blueprint + siren sound | M5 |
| `reverse_out` | Car backs out of a bay into your lane | Parked car, reverse control for 2 s | later |

Not planned (too unrealistic or too hard in CARLA 1.0 without custom animation): animals,
falling trees, landslides, weather jumps, vehicle fires.

## What is logged for each scenario
Markers (`core/markers.py`, sent over LSL, files and console):
`<TYPE>_ARMED` (hazard in place, out of sight), `<TYPE>_ONSET` (the hazard starts: the frame the
picture changes; the photodiode square flashes in the same picture), `<TYPE>_END`,
`<TYPE>_SKIPPED` (with reason). Details in the JSON log stream and `events.csv`: slot, speed
of the driver, distance and TTC at onset.
The reaction (first brake or steering past a threshold, with latency in ms) is logged after
onset (M3 part 4).

## Accidents caused by the driver (not by a scenario)
Logged automatically in every drive (`session/drive.py:IncidentSystem`), with `cause=driver`:
`COLLISION_VEHICLE`, `COLLISION_PERSON`, `COLLISION_OBJECT` (what was hit, ego speed, impulse),
`HARD_BRAKE`, `RED_LIGHT_RUN`, `LANE_INVASION` (solid line). If a scenario is under way (or ended
less than `recording.event_aftermath_s` ago) the same incident is tagged
`cause=scenario:<type>`, so crashes after a scenario are separate from bad driving.

## How it runs in the game (built 2026-12-15)
- Game menu, Drive tab: **Accident events** = Normal (first after 60 s, then every 70-110 s after the
  previous one ended: about 6 per 10 min) / Often (every 30-45 s, for testing) / Off.
  `session.yaml` `free_events` has the numbers; `allowed: false` on the big map overrides the menu.
- A moment is fair when the car does 25-75 km/h, the road ahead (5 s, at least 60 m) has no junction
  and no sharp bend; otherwise it looks again after 3 s. The event is placed ahead on the driver's lane
  (or the next / oncoming lane), starts when the driver would reach it in about 2.3 s (TTC), and is
  dropped if the driver never gets there (25 s). Same type never twice in a row.
- Logged: `<TYPE>_ARMED / _ONSET / _END / _SKIPPED` (onset details: ego km/h and gap in m),
  `REACTION_BRAKE` and `REACTION_STEER` with `latency_ms` after the onset, and any crash during or
  within 5 s after the event as `cause=scenario:<type>`.
- Tested in the autopilot (`tools/bench_drive.py --events test --event-type <name>`): every event armed,
  fired at TTC, ended and cleaned up. Not yet judged by a human driver: whether each looks believable
  and is avoidable. Known: hazards are placed 35-60 m ahead and can be seen appearing (debris pops in
  at ~2.6 s ahead; cars spawn out of sight only by distance, not by cover).
