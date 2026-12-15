"""Short, repeatable frame-rate test: the car drives itself for a fixed time.

    python tools/bench_drive.py --map Town12 --seconds 60 --vehicles 40 --walkers 60

Settings not given come from config/session.yaml. Prints one result line (also in the
run log in logs/): share of frames at 29+ fps and which part of the loop was slow
(world_wait = CARLA simulating = CPU; world_step = waiting for the picture = GPU).
CARLA must already run with the wanted quality (tools/start_carla.py --quality ...).
"""

from __future__ import annotations

import argparse
import logging
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shocksim.config import load_config  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    p.add_argument("--map", help="a map profile of session.yaml (Town12, Town10HD)")
    p.add_argument("--seconds", type=float, default=60.0)
    p.add_argument("--vehicles", type=int)
    p.add_argument("--cyclists", type=int)
    p.add_argument("--walkers", type=int)
    p.add_argument("--standing", type=int, help="standing people")
    p.add_argument("--start", help="start place of the map")
    p.add_argument("--mirrors", help="comma list of mirrors to use, or none")
    p.add_argument("--mirror-every", type=int, help="a mirror picture every N frames")
    p.add_argument("--hybrid-m", type=float, help="hybrid physics radius (0 = off)")
    p.add_argument("--spawn-radius-m", type=float, help="traffic only within this distance")
    p.add_argument("--recycle-far-m", type=float, help="traffic bubble distance (0 = off)")
    p.add_argument("--dlss-pct", type=float, help="DLSS render size in %% (0 = DLSS off)")
    p.add_argument("--tile-m", type=float, help="big maps: tile stream distance (0 = CARLA's)")
    p.add_argument("--active-m", type=float, help="big maps: actor active distance (0 = CARLA's)")
    p.add_argument("--cull-m", type=float, help="small objects culled beyond this (0 = never)")
    p.add_argument("--lane-sensor", choices=["on", "off"], help="lane-invasion sensor on the car")
    p.add_argument("--box", choices=["on", "off"], help="do-not-block-the-box rule")
    p.add_argument("--incidents", choices=["on", "off"], help="collision etc. logging")
    p.add_argument(
        "--set", action="append", default=[], help="traffic.key=value or recording.key=value"
    )
    p.add_argument(
        "--events", choices=["off", "normal", "test"], help="accident events (autopilot driver)"
    )
    p.add_argument("--event-type", help="only this accident event, often (with --events)")
    p.add_argument("--no-record", action="store_true", help="no LSL, no files")
    args = p.parse_args()

    cfg = load_config()
    if args.map:
        cfg = cfg.with_map(args.map)
    s = cfg.session
    if args.start:
        s = replace(s, ego=replace(s.ego, start_place=args.start))
    if args.mirrors is not None:
        names = [n for n in args.mirrors.split(",") if n and n != "none"]
        views = {n: v for n, v in s.mirrors.views.items() if n in names}
        s = replace(s, mirrors=replace(s.mirrors, enabled=bool(views), views=views))
    if args.mirror_every:
        s = replace(s, mirrors=replace(s.mirrors, every_frames=args.mirror_every))
    carla_cfg = s.carla
    for arg, field in (
        ("tile_m", "tile_stream_distance_m"),
        ("active_m", "actor_active_distance_m"),
        ("cull_m", "max_culling_distance_m"),
    ):
        if getattr(args, arg) is not None:
            carla_cfg = replace(carla_cfg, **{field: getattr(args, arg)})
    t = s.traffic
    t = replace(
        t,
        vehicles=t.vehicles if args.vehicles is None else args.vehicles,
        cyclists=t.cyclists if args.cyclists is None else args.cyclists,
        walkers=t.walkers if args.walkers is None else args.walkers,
        standing_people=t.standing_people if args.standing is None else args.standing,
        hybrid_physics_radius_m=t.hybrid_physics_radius_m
        if args.hybrid_m is None
        else args.hybrid_m,
        recycle_far_m=t.recycle_far_m if args.recycle_far_m is None else args.recycle_far_m,
        max_spawn_distance_m=(
            t.max_spawn_distance_m if args.spawn_radius_m is None else args.spawn_radius_m
        ),
    )
    d = replace(s.display, fullscreen=False)
    if args.dlss_pct is not None:
        d = replace(d, dlss_enabled=args.dlss_pct > 0, dlss_screen_pct=args.dlss_pct or 100.0)
    rec = s.recording
    if args.lane_sensor:
        rec = replace(rec, lane_sensor=args.lane_sensor == "on")
    if args.incidents:
        rec = replace(rec, incidents=args.incidents == "on")
    if args.box == "off":
        t = replace(t, box_look_m=0.0)
    for item in args.set:
        path, _, raw = item.partition("=")
        section, _, key = path.partition(".")
        target = {"traffic": t, "recording": rec}[section]
        current = getattr(target, key)
        value = (raw == "true") if isinstance(current, bool) else type(current)(raw)
        if section == "traffic":
            t = replace(t, **{key: value})
        else:
            rec = replace(rec, **{key: value})
    if args.no_record:
        rec = replace(rec, lsl=False, csv=False)
    fe = replace(
        s.free_events, mode=args.events or ("test" if args.event_type else s.free_events.mode)
    )
    if args.event_type:
        fe = replace(
            fe,
            types=[args.event_type],
            mode="test",
            test_first_s=8.0,
            test_gap_min_s=10.0,
            test_gap_max_s=12.0,
        )
    cfg = replace(
        cfg,
        session=replace(s, carla=carla_cfg, traffic=t, display=d, recording=rec, free_events=fe),
    )

    logs = Path(__file__).resolve().parents[1] / "logs"
    logs.mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(logs / "bench.log", encoding="utf-8"),
        ],
    )
    logging.getLogger(__name__).info("bench: %s", vars(args))
    from shocksim.session.runner import run_free_drive

    run_free_drive(
        cfg,
        duration_s=args.seconds,
        autopilot=True,
        events_with_autopilot=bool(args.events or args.event_type),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
