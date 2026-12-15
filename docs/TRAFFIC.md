# Traffic: how real traffic behaves, what CARLA's Traffic Manager does, what we changed

Written 2026-12-15. Measured with `tools/traffic_probe.py` (Town10HD) and `tools/bench_drive.py`
(Town12). The in-game audit (`traffic.audit_*`, `traffic audit` line in the run log) says why
cars stop near the driver.

## What real drivers do (the rules we want to look like)
1. **Stop before the line, never inside the junction.** A car enters a junction only if there is
   room on the far side ("don't block the box").
2. **Yellow dilemma.** At yellow, a car that can stop comfortably stops; one that cannot carries on.
   Nobody brakes hard at the last metre.
3. **Car following** (Intelligent Driver Model): the gap grows with speed (~1.5-2 s time gap), braking
   is smooth (comfort 2-3 m/s2), only an emergency exceeds 5 m/s2.
4. **Drivers differ:** speed 90-120 % of the limit, gaps of 1-3 s. Identical cars bunch into platoons
   and brake in waves.
5. **Queue discharge:** the car at the front of a queue starts ~1-2 s after green, each next car a
   little later; everybody does not start at once.
6. **Give way:** turning cars yield to oncoming and crossing traffic and wait at the line or in the
   junction only for a gap, not for long.
7. **Pedestrians:** cars stop for people on a crossing, not for people on the pavement.
8. **Lane changes** (MOBIL): only when there is a safe gap behind and ahead.
9. **Cars do not stand still on the road** without a reason (light, queue, person, give way).

## CARLA 1.0 Traffic Manager: what it does and where it differs
- Has its own junction priority logic, not traffic law (docs: "work in progress"). Unsignalised junctions
  use a geodesic boundary: a car waits while another car is in it.
- A car enters a junction on green even if the exit lane is full, then sits in it (measured: 26 stops
  in 200 s with 60 cars on Town10HD). Fixed by our box rule (13 after).
- Stuck vehicles: the TM removes cars blocked for ~90 s and may start a K-turn recovery on a stuck
  timer (CARLA issue 10482). Our TrafficKeeper moves stuck cars away first, out of sight.
- Hybrid physics (cars beyond a radius move without physics): their snapshot velocity reads 0,
  so speed must come from the distance driven.
- All cars are alike by default (same speed difference, same gap): fixed by a per-driver spread.
- No way to change traffic law inside the TM; what we can do is set per-car parameters
  (`vehicle_percentage_speed_difference`, `distance_to_leading_vehicle`, ignore lights/signs/vehicles,
  lane changes, lane offset, target speed, path) and act from outside (hold a car, move it).

## Options considered
| Option | Verdict |
|---|---|
| Tune TM parameters + small rules on top (what we did) | cheap, keeps 30 fps, measurable |
| SUMO co-simulation (real traffic engine, signal plans) | accurate behaviour, but a second program, sync of 30 fps, big setup; revisit only if the TM stays unrealistic |
| Inverted AI (learned traffic via API, plugin skill `invertedai-traffic`) | needs an API key and network, paid; not for a lab PC |
| Own agents per car (BehaviorAgent) | too much CPU for 30+ cars (Town12 is CPU-bound) |

## What is in the code
| Rule | Where |
|---|---|
| Don't block the box | `sim/traffic_rules.py:JunctionClearer`, pure logic `core/junction_rules.py`, `traffic.box_*` |
| Drivers differ | `traffic.speed_spread_pct`, `follow_spread_m` (`CityTraffic.driver`) |
| Audit: every abrupt stop near the driver with its reason | `sim/traffic_rules.py:StopAudit`, `core/stop_reason.py` |
| Cars appear on highways and forest roads | `sim/traffic.py:ahead_road_spots` (spots from the road ahead) |

## Measured 2026-12-15
- Town10HD, 150 s autopilot, default traffic: abrupt stops within 60 m of the driver: 6 red light,
  1 person, 1 unexplained; 99.96% of frames at 29+ fps.
- Town12 highway (90 s each): fps depends mostly on walking people (CPU). 40 walking: 72-84%;
  20 walking: 87%; 20 walking + `actor_active_distance_m` 300: 94.5%. Box rule, speed/gap spread and
  road-ahead spots cost nothing measurable (D 72.8, box 71.3, spread 73.6, ahead spots 80.6).
- Cars and bikes within 300 m of the driver on the highway: 13.5 average before, 15.9 with road-ahead spots.
- Not done: yellow-light dilemma (would need per-car ignore-lights timing); no data shows it is the
  cause of the stops the owner sees. Next step: read the `audit:` lines of the owner's next drive.
