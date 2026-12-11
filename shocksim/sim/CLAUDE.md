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
- The car's interior steering wheel does not animate from Python (owner accepted).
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
  timed runs. A real drive on 2026-12-11 dipped to 26.7-28 fps for 40 s (to investigate).
- Town12 / Town15 with traffic: ~21 fps, CPU-bound (Medium quality same). Not usable.
- Sequential tick: 45 ms per frame; pipelined: 26 ms.

## How to test without the owner
- Start the server: `python tools/start_carla.py` (offscreen, quality from session.yaml).
- Short run: `python -m shocksim drive --windowed --minutes 1`; read the end of the log via
  `python tools/status.py`. Ending with Esc or `--minutes` writes the frame-timing summary.
