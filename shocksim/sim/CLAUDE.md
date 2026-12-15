# CARLA 1.0 facts verified on the work PC (read before writing CARLA code)

Loaded only when working in `shocksim/sim/`. Add every new verified fact or trap here in the
same PR, so no session has to rediscover it. Facts only, with the date measured.

## API facts
- Blueprint `vehicle.lincoln.mkz_2020` does not exist in CARLA 1.0; use `vehicle.lincoln.mkz`.
- Map names come back as full paths (`/Game/Carla/Maps/Town10HD_Opt`); match with
  `connection.resolve_map_name`, never by string equality.
- A freshly spawned actor reports location (0,0,0) until the world has stepped once: tick
  before reading positions (traffic spawn distance bug, 2026-12-07).
- CARLA 1.0's Traffic Manager has no dormant-vehicle respawn API (large-map feature missing).
- Walkers: spawning at pavement height collides; spawn `traffic.walker_spawn_height_m` above
  and let them settle a few frames. Pedestrians hit by cars may be removed by CARLA itself, so
  cleanup must tolerate actors that are already gone.
- In sync mode `world.get_actors()` is EMPTY until the world has ticked once after connecting
  (2026-12-11). Tick first, then list actors.
- A run killed before cleanup (window closed while frozen, process stopped) leaves all its
  actors in the server; the next drive then has double traffic, cars frozen at spawn points in
  junctions and a lower frame rate. `carla_session` now removes them at start (2026-12-11).
- `controller.ai.walker.stop()` raises "not attached to walker" if its walker is gone; when
  clearing, just destroy (controllers first, then walkers).
- The car's interior steering wheel does not animate from Python (owner accepted).
- Town12 (2026-12-11): 5161 of 10422 vehicle spawn points are inside junctions; cars placed
  there block the junction. Use `traffic.road_spawn_points()` (junction-free).
- Pedestrian navmesh on big maps is streamed around the SPECTATOR (+-1 km), not the whole map;
  the spectator idles at (0, 0). `EgoVehicle.bring_spectator()` parks it on the car (start and
  every bubble round). `get_random_location_from_navigation()` costs ~17 ms async, ~9.5 ms
  sync: never call it many times in one frame (`NavPool` samples one every 0.5 s).
- TRAP (2026-12-11): `bring_spectator()` right after spawning parked the spectator at (0, 0, 0)
  (the new car's reported position), so Town12 downtown had NO navmesh: 0 pedestrians found,
  respawned people not walking. `EgoVehicle.spawn` now parks it at the known start.
- Town12 world settings defaults: tile_stream_distance 3000 m, actor_active_distance 2000 m,
  max_culling_distance 0 (never cull). With 28 cars + 5 bikes (no people) Town12 holds 97.6%
  of frames at 29+; tile 1000 m + cull 200 m: 98.9%, worst frame 83 -> 60 ms (2026-12-11).
- `max_culling_distance` is a max DRAW distance for every mesh, not only small ones: at 200 m
  pavements and props further away popped in and out while driving (owner, 2026-12-11). Keep 0.
  Town10HD with it 0: 99.93% of frames at 29+ (36 cars, 6 bikes, 70 walking, 20 standing).
- Town10HD_Opt already has parked cars (47 car + 30 truck static meshes, `get_environment_objects`);
  Town12 reports none (its buildings neither: world partition) and has no Parking lanes.
- `vehicle.is_at_traffic_light()` is true only for the FIRST car at a red light; the queue behind
  it reads as standing still for no reason. `world.get_traffic_lights_from_waypoint(wp, 60)`
  finds the light ahead (TrafficKeeper treats a non-green one as queueing). Town10HD, 3 min,
  36 cars: 33 cars still >= 40 s, 12 of them only queueing (2026-12-11).
- Teleporting a TM car: autopilot off, set_transform at road height (waypoint z + 0.2), autopilot
  on. Town10HD: 13 of 13 moved cars drove off; Town12: 39 of 52 (2026-12-11).
- Spawn points float 0.5 m (Town12) / 0.6-0.9 m (Town10HD) above the lane; a car placed there drops.
- Town12 right after `load_world`: the navmesh near the start is not streamed yet (1 of 45
  pavement spots in 2000 draws); minutes later ~40% of draws land within 450 m of the
  spectator. Tick the world during the search (`near_navigation_points(tick=...)`).
- Moving a pedestrian off the navmesh (e.g. onto a sidewalk waypoint) leaves the AI unable to
  steer; such people fall over or lie flat. Only move them onto navmesh points, 1 m above.
- A walker `controller.start()` after `stop()` can be dropped; verify by displacement (velocity
  reads ~0 while walking) and re-issue once (TrafficBubble does this).
- Weather resets on map load; the Town12 default is 75% cloud (grey). `carla.weather` preset
  is applied after every load (`connection.apply_weather`).
- RGB camera `post_process_profile` has no presets in 1.0 (empty string only).
- Brakes (lincoln.mkz, 60->0 km/h, full brake): 1500 Nm 12.8 m (1.08 g), 2500 Nm 8.2 m
  (1.64 g), 4000 Nm 7.1 m (1.82 g). Above ~1.2 g feels unrealistic; tune the pedal curve.
- Ambulance, fire truck and police car blueprints are excluded from traffic (kept for events).

## Timing and threading (most bugs will be here)
- Synchronous mode, `fixed_delta_s` = 1/30 s; the Traffic Manager must also be in sync mode.
  `carla_session` sets both and restores the original settings on exit; always use it.
- Pipelined step (`sim/stepper.py`): CARLA calls are only safe between `WorldWaitSystem` and
  `WorldStepSystem` in a frame. After `stepper.start()` nothing may call CARLA until the next
  `wait()`. Events and controls therefore run between those two systems.
- An action in loop frame k shows on screen in frame k+2; the photodiode square already
  accounts for it (`PIPELINE_DELAY_FRAMES`). Do not add extra delays elsewhere.
- Per-frame cost budget: ~33 ms total, CARLA render ~23 ms at High. Avoid per-frame
  `world.get_actors()`, `get_map()` or waypoint searches; cache them in setup.

## Performance (measured 2026-12-07, RTX 5060 Ti, 1080p, High)
- Town10HD with 40 vehicles, 6 bikes, 60 walkers: 30 fps, 99.6% of frames at 29+ fps in
  timed runs. Autopilot runs on 2026-12-11 after 15:46 had leftover actors (up to double
  traffic), so their 61-90% are not valid. The owner's 14:34 drive dip (26.7-28 fps) is
  still unexplained. Profiling a slow run: the loop profile line in the log names the part
  (world_step = waiting for CARLA's camera picture = render-bound).
- Town12 / Town15 with traffic: ~21 fps, CPU-bound (Medium quality same). Not usable.
- Town12 (2026-12-11, `tools/bench_drive.py`, autopilot, High): empty map: sim 2.7 ms, render
  21 ms, 89% of frames at 29+, but 1.5-1.7 s stalls when new map tiles stream in. 32 cars +
  5 bikes + 60 walkers (hybrid physics 70 m): sim 32 ms -> 17 fps. Cars + bikes only: sim 23 ms
  -> 21 fps. Hybrid physics does not save enough. Traffic costs CPU, not GPU.
- Town12 GPU crash (2026-12-11 16:13): CARLA died with CrashType GPUCrash (NVIDIA Aftermath dump
  in %LOCALAPPDATA%/CarlaUnreal/Saved/Crashes) right after 1.5 s streaming stalls; likely
  Windows TDR (GPU reset after 2 s). Client side sees "time-out while waiting for the simulator".
- In sync mode a hung/crashed server blocks `world.tick()` for `timeout_s`; the pygame window
  shows "not responding" meanwhile. CARLA writes no log in Shipping; crashes go to Saved/Crashes.
- Sequential tick: 45 ms per frame; pipelined: 26 ms.
- Extra RGB cameras (mirrors) cost a full scene render each, almost regardless of size: two
  ~450x124 / 294x156 cameras on Town10HD took CARLA's wait per frame from 1.6 to 20 ms and the
  smooth share from 99.9% to 86% (2026-12-11). Mirrors are off (`mirrors.enabled`).
- Stopping a sync-mode client without its cleanup (killed process) leaves the SERVER in
  synchronous mode: the next async client freezes. `carla_session` sets the mode itself.

## How to test without the owner
- Start the server: `python tools/start_carla.py` (offscreen, quality from session.yaml).
- Short run: `python -m shocksim drive --windowed --minutes 1`; read the end of the log via
  `python tools/status.py`. Ending with Esc or `--minutes` writes the frame-timing summary.
- Town12 bus stops/shelters are not in `get_environment_objects` (only poles, signs, lights,
  vegetation, ~30 highway lights) and not actors, so code cannot move or even list them.
  Town10HD_Opt has 11 `BP_BusStop*` objects. Our code never transforms map props (2026-12-15).
- Fullscreen on a scaled Windows desktop (4K at 150%): plain `pygame.FULLSCREEN` at 1920x1080
  covers only a quarter of the screen. Use `FULLSCREEN | SCALED` in both menu and display.
- Traffic (2026-12-15, `tools/traffic_probe.py`, Town10HD_Opt, 60 cars, 200 s): TM cars enter a
  junction on green even when the lane after it is full and then sit in it until the queue
  ahead moves (26 such stops). `sim/traffic_rules.py:JunctionClearer` holds cars before such a
  junction (`vehicle_percentage_speed_difference` 100 = stop): 13 stops, 99.67% smooth.
  The rest wait for crossing traffic inside the junction. `vehicle.get_traffic_light()` is None
  inside a junction. Positions via `world.get_snapshot().find(id)` cost no server call.
- Weather (2026-12-15, `tools/weather_probe.py`): ClearNoon's sun is already 45 deg (azimuth
  -1 = unset). Sun at 30 deg or lower, facing it, glares; 40+ does not. Scattering, cloudiness
  and sun height 40-75 barely change the grey look (mean brightness 100-106 of 255): colour
  must come from outside CARLA (NVIDIA digital vibrance). `carla.min_sun_altitude_deg` lifts
  low-sun presets (sunsets) to 40.
- Sensors `sensor.other.collision` and `sensor.other.lane_invasion` exist in CARLA 1.0 (2026-12-15).
  Collision `other_actor.type_id` for walls/props is `static.prop.*` etc. A car pushing against a
  barrier fires hits again and again: merge with a sliding window (core/incidents.Cooldown).
  Marker-to-listener delay over LSL on the same PC: 0.3 ms median.
- Cars beyond the hybrid-physics radius (`traffic.hybrid_physics_radius_m`, 70 m) report velocity 0
  in the world snapshot because they are moved without physics (2026-12-15): a "stop at 70 m
  from the driver" in a log is this, not a real stop. Use the distance driven (`DrivenSpeed`).
- Lane-invasion sensor on the ego costs ~3 ms of CARLA time per frame on Town12 (52% vs 70%
  of frames at 29+, 90 s highway drive, 2026-12-15); `recording.lane_sensor` switches it off.
- Town12 highway/forest roads have very few vehicle spawn points, so a bubble that only uses
  spawn points leaves them empty. `traffic.ahead_road_spots` makes spots from the road ahead.
