import pytest

from shocksim.sim.connection import MapNotFoundError, resolve_map_name

MAPS = ["/Game/Carla/Maps/Town10HD_Opt", "/Game/Carla/Maps/Town01", "/Game/Carla/Maps/Town01_Opt"]


def test_prefix_match():
    assert resolve_map_name("Town10HD", MAPS).endswith("Town10HD_Opt")


def test_exact_match_wins():
    assert resolve_map_name("Town01", MAPS).endswith("/Town01")


def test_missing_and_ambiguous():
    with pytest.raises(MapNotFoundError, match="not found"):
        resolve_map_name("Town99", MAPS)
    with pytest.raises(MapNotFoundError, match="ambiguous"):
        resolve_map_name("Town", MAPS)
