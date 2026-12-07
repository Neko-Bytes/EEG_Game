import pytest

from shocksim.config import load_config
from shocksim.core import markers
from shocksim.devices.mapping import apply_deadzone, pedal_fraction, step_towards
from shocksim.session.state import DriveState, PhotodiodeSink


def test_pedal_fraction_both_directions():
    assert pedal_fraction(1.0, 1.0, -1.0) == 0.0
    assert pedal_fraction(-1.0, 1.0, -1.0) == 1.0
    assert pedal_fraction(0.0, 1.0, -1.0) == pytest.approx(0.5)
    assert pedal_fraction(0.0, -1.0, 1.0) == pytest.approx(0.5)
    assert pedal_fraction(5.0, 1.0, -1.0) == 0.0  # clamped


def test_deadzone_keeps_full_lock():
    assert apply_deadzone(0.005, 0.01) == 0.0
    assert apply_deadzone(1.0, 0.1) == pytest.approx(1.0)
    assert apply_deadzone(-1.0, 0.1) == pytest.approx(-1.0)
    assert apply_deadzone(0.55, 0.1) == pytest.approx(0.5)


def test_step_towards():
    assert step_towards(0.0, 1.0, 0.25) == 0.25
    assert step_towards(0.9, 1.0, 0.25) == 1.0
    assert step_towards(0.0, -1.0, 0.25) == -0.25


def test_photodiode_flashes_on_onset(ctx):
    state = DriveState()
    pd = PhotodiodeSink(state, frames_on=2)
    ctx.markers = pd
    ctx.emit("BLOCK_1_START")
    assert not state.photodiode_on
    ctx.emit(markers.event_marker("ped_dash", markers.STAGE_ONSET))
    shown = []
    for _ in range(3):
        shown.append(state.photodiode_on)
        pd.frame_shown()
    assert shown == [True, True, False]


def test_camera_bytes_to_rgb():
    np = pytest.importorskip("numpy")
    from shocksim.sim.ego import bgra_to_rgb

    raw = bytes([10, 20, 30, 255] * 6)  # B, G, R, A
    rgb = bgra_to_rgb(raw, width=3, height=2)
    assert rgb.shape == (2, 3, 3)
    assert rgb[0, 0].tolist() == [30, 20, 10]
    assert isinstance(rgb, np.ndarray)


def test_photodiode_rect_corners():
    pytest.importorskip("pygame")
    from dataclasses import replace

    from shocksim.devices.display import photodiode_rect

    d = load_config().session.display
    assert photodiode_rect(replace(d, photodiode_corner="top_left"))[:2] == (0, 0)
    x, y, w, h = photodiode_rect(replace(d, photodiode_corner="bottom_right"))
    assert (x + w, y + h) == (d.width_px, d.height_px)


def test_ego_config_rejects_bad_color(tmp_path):
    import shutil

    import yaml

    from shocksim.config import DEFAULT_CONFIG_DIR
    from shocksim.core.typed import ConfigError

    d = tmp_path / "config"
    shutil.copytree(DEFAULT_CONFIG_DIR, d)
    data = yaml.safe_load((d / "session.yaml").read_text())
    data["ego"]["color"] = "red"
    (d / "session.yaml").write_text(yaml.safe_dump(data))
    with pytest.raises(ConfigError, match="color"):
        load_config(d)
