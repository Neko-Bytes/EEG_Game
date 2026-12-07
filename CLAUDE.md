# EEG_Game: rules for AI sessions

CARLA 1.0 driving simulator for an EEG "driver surprise" study. Participants drive a
city (Town10HD) with a Logitech G923 on a monitor; scripted shock events fire at route
slots; every event onset is sent as an LSL marker to the ANT Neuro eego mylab recording.
Sessions: baselines, 5 min practice, 3 x 10 min blocks, 0-5 surveys after each block.

## The developer
The owner is a beginner who runs code on a separate work PC (no Claude there). Every
change must come with exact commands to run and what they should see. Keep PRs to one
milestone and explain them in plain language.

## Architecture rules (enforced by tests/test_layering.py)
1. `shocksim/core/` is pure Python: never imports carla, pygame, pylsl or other shocksim layers.
2. Only `shocksim/sim/` (and `events/`, `tools/`) import carla. Import it inside functions
   so modules stay importable without CARLA.
3. Only `shocksim/devices/` imports pygame. Only `shocksim/recording/` imports pylsl.
4. `events/` may use core and sim, never devices, recording or session.
5. `session/` wires everything together; nothing imports session. Any layer may import
   `shocksim/config.py` (pure dataclasses).
6. No magic numbers: tunables go in `config/*.yaml` with the unit in the key name
   (`_s`, `_m`, `_px`, `_deg`, `_mps`) and a typed dataclass field in `config.py`
   or the event's `Params`.
7. Marker names come only from `shocksim/core/markers.py`. Emit via `ctx.emit(...)`.
8. One main loop (`session/loop.py`) owns time. New per-frame work = a new System with
   setup/tick/teardown, added to the ordered list in `session/runner.py`.
9. Events subclass `events/base.py:ShockEvent`, are registered with `@register("name")`,
   and pass every spawned actor to `self.track()`.
10. CARLA is always left clean: use `sim/connection.py:carla_session`.

## Checks before every commit
    ruff format . && ruff check . && pytest -q
Tests must run without CARLA, pygame or pylsl installed (CI has none of them).

## Data
Never commit anything under `data/` (participant recordings). The repo may be public.
