"""Command line entry point.

    python -m shocksim plan --participant P01      # make and save the event plan
    python -m shocksim play [--windowed]          # the game (menu, settings, no time limit)
    python -m shocksim drive [--keyboard] [--windowed] [--minutes 10] [--no-traffic]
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

    run_free_drive(
        cfg,
        duration_s=args.minutes * 60 if args.minutes else None,
        traffic=not args.no_traffic,
        autopilot=args.autopilot,
    )
    return 0


def _play(args: argparse.Namespace) -> int:
    cfg = load_config(args.config_dir)
    if args.windowed:
        from dataclasses import replace

        cfg = replace(
            cfg,
            session=replace(cfg.session, display=replace(cfg.session.display, fullscreen=False)),
        )
    from .session.runner import run_game  # needs carla + pygame, so imported here

    run_game(cfg, args.config_dir)
    return 0


def _run(args: argparse.Namespace) -> int:
    load_config(args.config_dir)  # fail fast on bad settings
    print("Full sessions arrive in milestone M5. For now try: python -m shocksim drive")
    return 2


def _log_path(command: str) -> Path:
    """logs/<command>_<date>_<time>.log (git-ignored; never participant data)."""
    from datetime import datetime

    from .config import REPO_ROOT

    folder = REPO_ROOT / "logs"
    folder.mkdir(exist_ok=True)
    return folder / f"{command}_{datetime.now():%Y-%m-%d_%H%M%S}.log"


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

    p_drive = sub.add_parser("drive", parents=[common], help="drive with traffic, no events")
    p_drive.add_argument("--keyboard", action="store_true", help="use the keyboard, not the wheel")
    p_drive.add_argument("--windowed", action="store_true", help="window instead of full screen")
    p_drive.add_argument("--minutes", type=float, default=None, help="stop after this long")
    p_drive.add_argument("--no-traffic", action="store_true", help="empty city (no cars, people)")
    p_drive.add_argument(
        "--autopilot", action="store_true", help="the car drives itself (performance tests)"
    )
    p_drive.set_defaults(func=_drive)

    p_play = sub.add_parser(
        "play", parents=[common], help="the game: menu, settings, drive without a time limit"
    )
    p_play.add_argument("--windowed", action="store_true", help="window instead of full screen")
    p_play.set_defaults(func=_play)

    p_run = sub.add_parser("run", parents=[common], help="run a session")
    p_run.add_argument("--participant", required=True)
    p_run.set_defaults(func=_run)

    args = parser.parse_args(argv)
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    log_file: Path | None = None
    if args.command in ("drive", "play", "run"):  # only simulator runs get a log file
        log_file = _log_path(args.command)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )
    if log_file is not None:
        logging.getLogger(__name__).info("run log: %s", log_file)
    try:
        return args.func(args)
    except ConfigError as exc:
        print(f"Settings error: {exc}", file=sys.stderr)
        return 1
    except RuntimeError as exc:
        if not _carla_gone(exc):
            raise
        logging.getLogger(__name__).error("CARLA stopped answering: %s", exc, exc_info=True)
        print(
            "\nCARLA stopped responding (it probably crashed). Start Drive.bat again:"
            " it restarts CARLA.",
            file=sys.stderr,
        )
        return 3


def _carla_gone(exc: BaseException) -> bool:
    """True for the errors CARLA's client raises when the server has died or hangs."""
    text = str(exc).lower()
    return "waiting for the simulator" in text or "actively refused" in text


if __name__ == "__main__":
    sys.exit(main())
