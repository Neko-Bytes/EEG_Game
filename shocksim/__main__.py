"""Command line entry point.

    python -m shocksim plan --participant P01      # make and save the event plan
    python -m shocksim drive [--keyboard] [--windowed] [--minutes 10]   # free drive (M1)
    python -m shocksim run  --participant P01      # full session (from milestone M5)

For checking the PC setup, run:  python tools/check_setup.py
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .config import load_config
from .core.schedule import build_plan
from .core.typed import ConfigError


def _plan(args: argparse.Namespace) -> int:
    cfg = load_config(args.config_dir)
    s = cfg.session
    plan = build_plan(
        args.participant,
        list(s.schedule.event_types),
        s.session.blocks,
        s.schedule.slots_per_block,
        s.schedule.catch_per_block,
    )
    out = s.recording.data_path() / plan.participant_id / "schedule.json"
    if out.exists() and not args.overwrite:
        print(f"{out} already exists; use --overwrite to replace it", file=sys.stderr)
        return 1
    plan.save(out)
    for i, block in enumerate(plan.blocks, start=1):
        print(f"Block {i}: " + ", ".join(block))
    print(f"Saved to {out}")
    return 0


def _drive(args: argparse.Namespace) -> int:
    cfg = load_config(args.config_dir)
    if args.keyboard:
        from dataclasses import replace

        cfg = replace(
            cfg,
            session=replace(cfg.session, controls=replace(cfg.session.controls, device="keyboard")),
        )
    if args.windowed:
        from dataclasses import replace

        cfg = replace(
            cfg,
            session=replace(cfg.session, display=replace(cfg.session.display, fullscreen=False)),
        )
    from .session.runner import run_free_drive  # needs carla + pygame, so imported here

    run_free_drive(cfg, duration_s=args.minutes * 60 if args.minutes else None)
    return 0


def _run(args: argparse.Namespace) -> int:
    load_config(args.config_dir)  # fail fast on bad settings
    print("Full sessions arrive in milestone M5. For now try: python -m shocksim drive")
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="shocksim", description=(__doc__ or "").strip().split("\n")[0]
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config-dir", type=Path, default=None, help="folder with session.yaml")
    common.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    p_plan = sub.add_parser(
        "plan", parents=[common], help="create the event plan for a participant"
    )
    p_plan.add_argument("--participant", required=True)
    p_plan.add_argument("--overwrite", action="store_true")
    p_plan.set_defaults(func=_plan)

    p_drive = sub.add_parser("drive", parents=[common], help="free drive, no events (M1)")
    p_drive.add_argument("--keyboard", action="store_true", help="use the keyboard, not the wheel")
    p_drive.add_argument("--windowed", action="store_true", help="window instead of full screen")
    p_drive.add_argument("--minutes", type=float, default=None, help="stop after this long")
    p_drive.set_defaults(func=_drive)

    p_run = sub.add_parser("run", parents=[common], help="run a session")
    p_run.add_argument("--participant", required=True)
    p_run.set_defaults(func=_run)

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        return args.func(args)
    except ConfigError as exc:
        print(f"Settings error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
