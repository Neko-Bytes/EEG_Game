"""
TESTING ONLY: stands in for the driving game (shocksim). It publishes the game's three LSL
streams with the same names, types and formats (see the game's docs/RECORDING.md):

  DrivingGameMarkers    string, irregular: plain marker name (PED_DASH_ONSET, HARD_BRAKE...)
  DrivingGameLog        string, irregular: the same marker as JSON details, same timestamp
  DrivingGameTelemetry  float32, 30 Hz: frame, sim_time_s, x_m ... brake, steer, gear, event_id

and drives a fake session: FREE_DRIVE_START, a few shock events (ARMED/ONSET/END) and one
harmless catch, with the brake and steering reacting a few hundred ms after each onset.
Use it to rehearse LabRecorder + analyze_xdf.py without CARLA.

    python fake_game.py            # 6 events, waits for LabRecorder to connect
    python fake_game.py -n 10

Requires:  pip install pylsl numpy
"""

import argparse
import json
import random
import time

import numpy as np
from pylsl import StreamInfo, StreamOutlet, local_clock

CHANNELS = ("frame", "sim_time_s", "x_m", "y_m", "z_m", "yaw_deg", "speed_kmh",
            "accel_long_mps2", "accel_lat_mps2", "yaw_rate_dps", "throttle", "brake",
            "steer", "gear", "event_id")
RATE_HZ = 30.0
EVENT_TYPES = ["cyclist_swerve", "lead_brake", "ped_dash", "ped_dash_catch"]


def outlet(name, kind, channels, rate, fmt, sid):
    info = StreamInfo(name, kind, len(channels), rate, fmt, sid)
    labels = info.desc().append_child("channels")
    for c in channels:
        labels.append_child("channel").append_child_value("label", c)
    return StreamOutlet(info)


class FakeGame:
    def __init__(self):
        sid = "fake_driving_game"
        self.marks = outlet("DrivingGameMarkers", "Markers", ["marker"], 0, "string", sid)
        self.log = outlet("DrivingGameLog", "Log", ["json"], 0, "string", sid + "_log")
        self.tel = outlet("DrivingGameTelemetry", "Telemetry", list(CHANNELS), RATE_HZ,
                          "float32", sid + "_telemetry")
        self.frame, self.speed, self.brake, self.steer, self.event_id = 0, 50.0, 0.0, 0.0, 0
        self.t0 = None
        self.pending = []  # (lsl_time, kind, value) reactions to apply

    def emit(self, name, **info):
        ts = local_clock()
        self.marks.push_sample([name], ts)
        detail = {"marker": name, "frame": self.frame,
                  "sim_time_s": round(self.frame / RATE_HZ, 4), "session": "fake", **info}
        self.log.push_sample([json.dumps(detail)], ts)
        print(f"[{ts:9.3f}] {name} {info if info else ''}")
        return ts

    def tick(self):
        now = local_clock()
        for item in [p for p in self.pending if p[0] <= now]:
            self.pending.remove(item)
            _, kind, value = item
            setattr(self, kind, value)
        accel = -9.0 * self.brake + (0.8 if self.brake == 0 and self.speed < 50 else 0.0)
        self.speed = max(0.0, self.speed + accel * 3.6 / RATE_HZ)
        row = [self.frame, self.frame / RATE_HZ, self.frame * 0.4, 0, 0, 0, self.speed, accel,
               0, 0, 0.3 if self.brake == 0 else 0.0, self.brake, self.steer, 1, self.event_id]
        self.tel.push_sample([float(v) for v in row], now)
        self.frame += 1

    def drive(self, seconds):
        end = local_clock() + seconds
        while local_clock() < end:
            self.tick()
            time.sleep(1 / RATE_HZ)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-n", type=int, default=6, help="number of events (one is a catch)")
    a = ap.parse_args()
    g = FakeGame()
    print("Waiting for LabRecorder to connect...")
    g.marks.wait_for_consumers(120)
    g.tel.wait_for_consumers(30)
    time.sleep(1)
    g.emit("FREE_DRIVE_START")
    types = [random.choice(EVENT_TYPES[:-1]) for _ in range(a.n - 1)] + [EVENT_TYPES[-1]]
    random.shuffle(types)
    for k, et in enumerate(types):
        g.drive(random.uniform(3, 5))
        g.emit(f"{et.upper()}_ARMED", slot=f"S{k + 1}")
        g.drive(random.uniform(2, 3))
        g.event_id = EVENT_TYPES.index(et) + 1
        t = g.emit(f"{et.upper()}_ONSET", slot=f"S{k + 1}", speed_kmh=round(g.speed, 1))
        if "catch" not in et:
            rt = random.uniform(0.45, 0.9)
            g.pending += [(t + rt, "brake", 0.8), (t + rt + 0.15, "steer", 0.12),
                          (t + rt + 1.5, "brake", 0.0), (t + rt + 1.2, "steer", 0.0)]
            if random.random() < 0.3:
                g.drive(rt + 0.3)
                g.emit("HARD_BRAKE", cause=f"scenario:{et}", decel_mps2=7.4)
        g.drive(3)
        g.event_id = 0
        g.emit(f"{et.upper()}_END", slot=f"S{k + 1}", timed_out=False)
    g.drive(2)
    g.emit("FREE_DRIVE_END", reason="quit")
    time.sleep(1)


if __name__ == "__main__":
    np.random.seed(0)
    main()
