"""The telemetry row: one line per frame with the car's state, in the same order in the
LSL telemetry stream and the CSV file."""

from __future__ import annotations

from dataclasses import dataclass

CHANNELS = (
    "frame",
    "sim_time_s",
    "x_m",
    "y_m",
    "z_m",
    "yaw_deg",
    "speed_kmh",
    "accel_long_mps2",  # + speeding up, - braking
    "accel_lat_mps2",  # + to the left
    "yaw_rate_dps",
    "throttle",  # 0-1, as sent to the car
    "brake",  # 0-1
    "steer",  # -1..1
    "gear",  # -1 R, 0 N, 1 D
    "event_id",  # 0 = no shock event under way, otherwise 1 + index of its type
)
GEARS = {"R": -1.0, "N": 0.0, "D": 1.0}


@dataclass(frozen=True)
class Telemetry:
    frame: int
    sim_time_s: float
    x_m: float
    y_m: float
    z_m: float
    yaw_deg: float
    speed_kmh: float
    accel_long_mps2: float
    accel_lat_mps2: float
    yaw_rate_dps: float
    throttle: float
    brake: float
    steer: float
    gear: str
    event_id: int

    def row(self) -> list[float]:
        values = [
            float(self.frame),
            self.sim_time_s,
            self.x_m,
            self.y_m,
            self.z_m,
            self.yaw_deg,
            self.speed_kmh,
            self.accel_long_mps2,
            self.accel_lat_mps2,
            self.yaw_rate_dps,
            self.throttle,
            self.brake,
            self.steer,
            GEARS.get(self.gear, 0.0),
            float(self.event_id),
        ]
        assert len(values) == len(CHANNELS)
        return values
