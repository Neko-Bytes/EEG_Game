"""The helper scripts for AI sessions (tools/status.py, .claude/hooks/) work without CARLA."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load(rel: str):
    spec = importlib.util.spec_from_file_location(Path(rel).stem, ROOT / rel)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_venv_path_becomes_git_bash_form():
    hook = _load(".claude/hooks/session_start.py")
    assert hook.to_posix(Path("C:/Users/x/.venv/Scripts")) == "/c/Users/x/.venv/Scripts"
    assert hook.to_posix(Path("/home/x/.venv/bin")) == "/home/x/.venv/bin"


def test_status_shortens_long_lists():
    status = _load("tools/status.py")
    assert status._short(["a", "b"]) == "a, b"
    many = [str(i) for i in range(status.MAX_LIST + 3)]
    assert status._short(many).endswith("(+3 more)")


def test_carla_gone_matches_only_carla_connection_errors() -> None:
    from shocksim.__main__ import _carla_gone

    assert _carla_gone(
        RuntimeError("time-out of 20000ms while waiting for the simulator, make sure")
    )
    assert _carla_gone(
        RuntimeError("No connection could be made because the target machine actively refused it.")
    )
    assert not _carla_gone(RuntimeError("some other timeout in our code"))
