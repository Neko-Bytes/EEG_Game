"""shocksim: a CARLA driving simulator with scripted shock events and LSL markers.

Package layers (see CLAUDE.md for the full rules):
    core/       pure Python: markers, sinks, schedule, clock, typed loading
    config.py   typed settings from config/*.yaml
    sim/        the only package that imports carla
    devices/    wheel, keyboard, display, sound (pygame)
    recording/  LSL and CSV outputs
    events/     one file per shock event
    session/    the main loop and the session phases
"""

__version__ = "0.1.0"
