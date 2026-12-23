# Traffic rebuild: findings, design and build plan

Written 2026-12-23 by a cloud Claude session (no CARLA, no PC) for Claude Code on the work PC,
which takes over detailed planning and the build from here. Read after `PROJECT_CONTEXT.md`
and `ROADMAP.md`. Where this file disagrees with ROADMAP's M2 traffic lines, this file wins
for traffic; update ROADMAP when you adopt it.

**Evidence labels used below**
- **[code]** read in the repo (true of `main` at 7132b0d).
- **[measured]** a number already recorded in `shocksim/sim/CLAUDE.md` / `PROJECT_CONTEXT.md`.
- **[owner]** reported by Teja while driving, 2026-12-23.
- **[docs]** from CARLA API docs or public articles, not run by us.
- **[guess]** my hypothesis. Nothing in this file has been run on the PC.

## 1. What the owner wants

The owner (Teja) judges the current traffic "too bad and beyond fixing" and wants a full
rebuild with good fps and neat traffic. Problems reported **[owner]**:

1. Cars stop randomly at intersections (after the signal) and only move when it is green.
2. Cars "drop from the air" at a noticeable distance; the driver must never notice spawning.
3. Bad graphics near the tyres; movement is artificial and jagged.
4. Too many signals and red lights on the route. Wanted: mostly green for the driver,
   occasionally red.

Plus (from the 2026-12-11 owner test, WORKLOG): spawning should be GTA-like, hidden in all
directions, not only behind.

Experiment constraints that matter here: scripted shock events fire at route slots
(lead_brake, ped_dash, cyclist_swerve, red_light ...), so traffic near a slot should be the
same for every participant, and an event must be able to take over a nearby car. 30 fps,
99% of frames at 29+ is the standing goal.

## 2. How games do traffic (research)

Sources: [GTA path-node format](https://www.grandtheftwiki.com/PATH) (Vice City file format,
the older sibling of GTA V's; V's internals are not public), [AI traffic in Unreal
Engine](https://store.algosyntax.com/blog/ai-traffic-in-unreal-engine), [MassTraffic
overview](https://www.strayspark.studio/blog/crowd-traffic-simulation-ue5-mass-ai),
[Intelligent Driver Model](https://en.wikipedia.org/wiki/Intelligent_driver_model).
Forza and NFS internals are not public; the list below is what these sources agree on and is
standard practice **[docs]**:

1. A **lane graph**, not free driving: nodes/lanes with direction, speed limit, successors;
   junctions as connector lanes with a right-of-way rule; spawn rate per node.
2. **Cheap background cars**: only the player and cars right next to it get full physics;
   the rest move along lanes without physics (MassTraffic quotes ~0.005 ms per car vs ~0.3 ms
   for a conventional AI car).
3. **IDM car following**: accelerate to the lane speed, keep `s0 + v*T` gap, brake smoothly.
4. **Simulation bubble** around the player: cars exist in a ring, are created just outside
   what the player can see **already at lane speed with a safe gap**, and are removed once
   far or hidden. Density per road type.
5. **LOD**: far cars update rarely; the switch is never visible.
6. Authored ambient life: parked cars, pavement pedestrians with crossings cars respect,
   traffic lights that cycle.

## 3. Diagnosis of the current traffic

All of this is **[code]** unless marked. Files: `shocksim/sim/traffic.py` (`CityTraffic`,
`TrafficBubble`), `session/drive.py:TrafficBubbleSystem`, `config/session.yaml` `traffic:`.

| Owner problem | Most likely cause | Evidence |
|---|---|---|
| 1 Cars stop at junctions | Cars are CARLA Traffic Manager (TM) autopilots. `TrafficBubble._move_car` does `set_target_velocity(0)` + `set_transform`, so TM keeps stale route/queue state; cars obey CARLA's fixed light timers and queue behind each other. | **[guess]**: mechanism from code; not reproduced. |
| 2 Cars drop from the air | (a) `set_transform(spot)` uses the spawn point's own z, which sits slightly above the road. (b) hidden cone is only `fov/2 + 25 deg` around the heading, so mirrors/side streets/curves are exposed. (c) recycle ring 120-250 m is within sight on a straight. (d) hybrid-physics cars switch to physics at 70 m and can visibly snap. | (a),(b),(c) **[code]**; (d) **[guess]**. |
| 3 Tyres and jagged movement | `hybrid_physics_radius_m: 70`: beyond 70 m the TM moves cars without wheel physics (no wheel spin, no suspension, per-step hops). DLSS at 67% (`enable_dlss`) may shimmer on thin moving parts. 30 fps adds judder. | hybrid **[docs]** + config **[code]**; DLSS **[guess]**. Needs the A/B test in section 6. |
| 4 Too many reds | Default CARLA light timers, ignoring the driver. | **[code]**: nothing in the repo touches lights. |
| General: empty city | Each TM car is a full physics actor; 37 vehicles gave 21 fps, 10 cars is the ceiling for 30 fps. | **[measured]** (CLAUDE.md, PROJECT_CONTEXT). |
| Repeatability | TM reacts to the participant's driving, so traffic around an event slot differs per run; seeding does not fix that. | **[guess]**, reasoning only. |
| Pedestrians | `walker_cross_factor: 0` so nobody crosses; 20 people; moving them needs navmesh points (one 10 ms draw per 0.5 s). | **[code]** + **[measured]** costs. |

Decision for Claude Code to confirm or reverse after the spike: a **full replacement** of
TM-driven cars, not another round of tuning. Keep the old path behind a config switch until the
owner approves the new one.

## 4. Target design

Principle: we own the traffic simulation, CARLA only draws it. Fits the architecture rules
(CLAUDE.md): pure logic in `core/`, CARLA glue in `sim/`, one new System in `session/runner.py`,
tunables in `config/session.yaml` with units in key names, events subclass `ShockEvent`.

1. **Lane graph** built once at session start from the map (`map.get_topology()` /
   `generate_waypoints`), stored as `core.lanes.Lane` objects (length, speed limit,
   successors) plus a `sim/` side table lane -> list of waypoints for placing cars. Junction
   lanes are connectors. Straight-line lanes are what `core/lanes.py` models; curved lanes
   need a polyline per lane (to add).
2. **Car following**: IDM (`core/idm.py`), closed lane end = stopped leader (red light, stop
   sign).
3. **Two physics tiers** (the decision that follows from owner problem 3):
   - *Near tier*, about 100 m around the driver (target 15-25 cars): real physics actors with
     wheels and suspension, steered by **our** controller (`VehicleControl` from IDM +
     pure-pursuit steering along the lane polyline), not by the TM.
   - *Far tier*: cars beyond that exist as positions on lanes (a number, or a physics-off
     actor if the spike shows it is cheap). Far cars are too small for tyres to matter.
   - *Handover* near->far and far->near at a distance chosen so it is unseen, with matched
     speed and lane position, never when the car is in view and close.
   The earlier idea "all cars physics-off" is **withdrawn**: it would remove wheel spin and
   suspension, which is probably the cause of problem 3.
4. **Spawn/despawn bubble**: new cars are created on lanes in a ring (start 200-300 m, set in
   yaml) out of view in **all** directions (camera frustum, mirrors, side streets: test
   visibility against the lane geometry, or require distance beyond view range on straights),
   at the lane's speed, with a gap >= the IDM wanted gap to the car behind. Removal: far and
   not visible. Fix z by projecting to the waypoint plus the lowest accepted lift.
5. **Signal manager (built, section 5)**: lights ahead of the driver mostly green; our cars
   obey real light states.
6. **Per-slot determinism**: traffic near an event slot is generated from `seed + slot id`,
   so every participant meets the same scene; events can take over a near car (`self.track()`
   rule applies if the event spawns anything).
7. **Pedestrians (later)**: keep CARLA walker AI, only near the driver, with crossings tied
   to the same light plan; raise cross factor only when cars reliably stop for them.
8. **Performance budget**: sim step is CPU-bound; ceiling today 10 cars. The new design's
   target (near 20 + far 60-100 virtual) is a **[guess]** until the spike and a bench run.

## 5. What already exists (branch `claude/project-thread-emxtc0`, pushed)

Three commits on top of main 7132b0d. Checks at the last commit: `python tools/check.py`
all ok, 154 passed (ruff 0.17.6, pyright 1.1.414). **None of it has run against CARLA.**

| Piece | Files | State |
|---|---|---|
| Green-biased signals, pure logic | `shocksim/core/signals.py`, `tests/test_signals.py` | Done and unit-tested: seeded `SignalPlan` (red probability, min greens between reds), `distance_ahead_m` (which stop line controls the driver's lane), `ManagedLight` (red held until the driver has stopped near the line for `red_hold_s`, never longer than `red_max_s`). |
| Signals, CARLA glue | `shocksim/sim/signals.py` (`SignalManager`), `SignalSystem` in `session/drive.py`, wired in `session/runner.py` | Written; tested only with fake lights. **Unverified API use:** `TrafficLight.freeze()` on one light, `get_stop_waypoints()`, `get_group_traffic_lights()`, whether set_state holds while frozen, stop-waypoint yaw matching the driving direction. Decision at 160 m ahead, release 25 m behind. Group members that do not control the driver's lane get the opposite state. |
| Config | `SignalConfig` in `config.py`, `signals:` in `config/session.yaml` | Done; `enabled: true` by default. |
| IDM | `shocksim/core/idm.py` | Done; formula and parameters standard (`DELTA=4`, brake capped at 9 m/s^2). Parameters (`IdmParams`) are not yet in yaml/config. |
| Lane network | `shocksim/core/lanes.py`, `tests/test_lanes.py` | Done for straight lanes: cars on lanes, leader lookahead 2 lanes, closed lane end, successor routes (seeded), no-overlap test. Not yet: curved lanes, multi-lane/lane change, junction conflict rules, density/spawn logic. |
| PC spike | `tools/traffic_spike.py`, `Traffic Spike.bat` | Written, never run. Tests: (1) light freeze/set/stop-waypoints, (2) does a physics-off car still stop the ego car (collision sensor), (3) cost of moving 80 physics-off cars per frame; then two 40 s `bench_drive.py` runs, hybrid physics 70 m vs 0, for the owner to compare tyres and movement. Output: `logs/traffic_spike.log`. |

I did not touch `traffic.py` (old system), `ROADMAP.md` or `PROJECT_CONTEXT.md`.
Claude Code should merge or cherry-pick this branch as one milestone part after the spike, per
the repo's own rules (no PR, `--no-ff` merge after owner test).

## 5b. Status on the work PC (2026-12-23, Claude Code)

Owner chose this rebuild and this branch. The other branch is merged in here. Built and tested
**offline only** (the graphics card was in use by another login); nothing has run in CARLA yet.

| Piece | Files | State |
|---|---|---|
| Lane shapes | `core/lane_graph.py`, `sim/lane_map.py` | Polylines, bends, crossing lanes, lanes that split; built from a `carla.Map` in 0.9 s for 1885 lanes. Works without a server from an `.xodr` file. |
| Driver model | `core/lanes.py`, `core/idm.py` | Sees the participant and event actors (`Obstacle`), bends, limits, red lights, tails of turning cars; junction reservations; own random stream per car. |
| Steering and pedals | `core/car_control.py` | Tested on a simple bicycle model; pedal gains need tuning in CARLA. |
| Settings | `traffic_model:` in `config/session.yaml` | Not used by the game yet. |
| Offline stress test | `tools/lane_sim.py` | CARLA's sample map TownBig (not one of our maps), 80 cars. Final rules, 6 x 170 s with a participant who never yields at junctions (5 of them with made-up traffic lights): no overlaps, no contact with the participant, no lasting jam (longest wait 83 s, at lights), 47 single car-frames of braking over 4 m/s2 in total, about 1 ms per step. |
| CARLA test | `tools/traffic_spike.py` | Repaired: checks if freeze() stops all lights, and what 10/20/30 self-steered real cars cost. Saves the road map to `logs/maps/`. |

Corrections to the text above:
- CARLA's API docs say `TrafficLight.freeze()` stops **all** lights in the scene. `sim/signals.py`
  relies on it freezing one, so `signals.enabled` is false until the test decides.
- Sections 3 and 4 describe `main` at 7132b0d. Branches m2-* .. sound-recorded have later traffic
  fixes (hidden spawning, box rule, Town10HD at 30+ cars). This branch does not contain them;
  config.py, drive.py and runner.py will conflict when the two lines are joined.

**Pass limit for the CARLA test, set before measuring:** 20 self-steered real cars may add at most
10 ms to the median world step compared with 0 cars (same map). If not, use fewer real cars or
shrink the near circle. The test has no driver camera, so a normal drive must confirm the fps.

Still open: the rare hard braking above; `CarController` has only been tested alone, not together
with `LaneNetwork` (`driven=True` cars) on a real map.

Known limits of the driver model: no lane changes; unprotected left turns are first come, first
served; cars that start too close to a junction to stop are let through (never spawn there).

## 6. Build order and "Done when"

0. **Spike (PC, owner double-clicks `Traffic Spike.bat`, answers one question: do the tyres
   and movement look better with hybrid physics off?).** Done when `logs/traffic_spike.log`
   exists and the four open questions are answered and written into `shocksim/sim/CLAUDE.md`:
   light freeze works; physics-off cars are solid or not; batch cost per frame; hybrid on/off
   verdict. If the hybrid-off drive already fixes problem 3, record fps cost and decide
   whether the two-tier design is still needed.
1. **Signals on the PC.** Done when driving a 10-minute route shows mostly green, a stopped red
   turns green about `red_hold_s` after the stop, nothing changes within ~100 m of the car,
   and `signals: driver met N green and M red` appears in the log.
2. **Lane graph from CARLA** (`sim/` builder + `core` graph with polylines). Done when the
   graph for Town12 loads in under a few seconds (cache it) and a test places cars on it.
3. **Our controller for near cars** (IDM speed + steering along lane polyline, junction
   rule from light state). Done when 15-25 cars drive a lap of the route without the TM, no
   stalls at junctions, 99% of frames at 29+ fps.
4. **Bubble: spawn/despawn/handover.** Done when the owner cannot find a car appearing or
   snapping while driving 10 minutes, including looking in the mirrors and down side streets.
   Include a debug counter of spawns that were inside any visible region (must be 0).
5. **Event hooks + per-slot determinism.** Done when two runs with different driving give the
   same cars at a slot, and an event can take over a near car.
6. **Pedestrians, parked cars, bikes**, then tuning with the owner's feedback.
7. Remove the TM traffic path, or leave it behind `traffic.mode` until the owner says so.

Each step: pure logic + tests first, CARLA glue second, `python tools/check.py` before every
commit, new CARLA facts into `shocksim/sim/CLAUDE.md`.

## 7. Open questions and risks (decide yourself using the defaults, per CLAUDE.md)

- Does the owner's tyre/jagged problem come from hybrid physics, DLSS, or fps judder? The
  spike separates the first; to test DLSS use `bench_drive.py --dlss-pct 0` for 40 s.
- Can our own `VehicleControl` driving look as smooth as the TM's? Default: yes if the
  steering uses lookahead (pure pursuit) and speed changes are IDM-smooth.
- Junction right-of-way for cars without TM: start by obeying lights only; unsignalled
  junctions use a simple "yield to the car already in the junction" rule.
- Lane changes: skip for v1 (fewer failure modes); multi-lane roads just keep lanes.
- The sensor-based hidden-spawn test (frustum + mirrors) is the piece most likely to need
  iteration; default ring 200-300 m, never in view cone, beyond 120 m behind the car.
- Spawn height: use the waypoint transform plus a small lift and let physics settle only for
  near-tier cars; far-tier cars have no height problem.

## 8. Notes for the owner-facing explanation

The owner is a beginner: explain changes in plain language and ask only for what a person
must do or judge (running the spike bat file, saying how tyres and movement look, driving a
route and saying whether any car popped in).
