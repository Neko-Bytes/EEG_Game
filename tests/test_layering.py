"""Enforce the architecture rules: which packages may import carla, pygame and pylsl."""

import ast
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parent.parent / "shocksim"

FORBIDDEN = {
    "core": {
        "carla",
        "pygame",
        "pylsl",
        "shocksim.sim",
        "shocksim.devices",
        "shocksim.recording",
        "shocksim.events",
        "shocksim.session",
    },
    "sim": {"pygame", "pylsl", "shocksim.devices", "shocksim.recording", "shocksim.session"},
    "devices": {"carla", "shocksim.sim", "shocksim.events", "shocksim.session"},
    "recording": {
        "carla",
        "pygame",
        "shocksim.sim",
        "shocksim.devices",
        "shocksim.events",
        "shocksim.session",
    },
    "events": {"pygame", "pylsl", "shocksim.devices", "shocksim.recording", "shocksim.session"},
    "config.py": {"carla", "pygame", "pylsl"},
}


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    rel_pkg = ".".join(("shocksim",) + path.relative_to(PKG).parent.parts)
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = rel_pkg.split(".")
                base = base[: len(base) - (node.level - 1)]
                mod = ".".join(base + ([node.module] if node.module else []))
            else:
                mod = node.module or ""
            found.add(mod)
    return found


def _files(area: str) -> list[Path]:
    target = PKG / area
    return [target] if target.is_file() else sorted(target.rglob("*.py"))


@pytest.mark.parametrize("area", sorted(FORBIDDEN))
def test_layer_rules(area):
    bad = []
    for f in _files(area):
        for mod in _imports(f):
            for banned in FORBIDDEN[area]:
                if mod == banned or mod.startswith(banned + "."):
                    bad.append(f"{f.relative_to(PKG)} imports {mod}")
    assert not bad, "layer rule broken:\n" + "\n".join(bad)
