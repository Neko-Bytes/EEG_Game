"""
LSL marker sender for the driving game (runs on the GAME PC).

Use it from a Python game:
    from game_markers import GameMarkers
    markers = GameMarkers()
    markers.send("game_start")
    markers.send("disturbance_pedestrian")
    markers.send("brake_response")
    markers.send("game_end")

Or test it on its own (sends a fake drive with disturbances):
    python game_markers.py --demo

Requires:  pip install pylsl
"""

import argparse
import csv
import random
import time
from datetime import datetime

from pylsl import StreamInfo, StreamOutlet, local_clock

# Marker names used throughout the pipeline. The analysis script looks for
# names that START with "disturbance" and the exact name "brake_response".
GAME_START = "game_start"
GAME_END = "game_end"
DISTURBANCE_PREFIX = "disturbance_"   # e.g. disturbance_pedestrian, disturbance_car_cut_in
BRAKE = "brake_response"
STEER = "steer_response"


class GameMarkers:
    def __init__(self, stream_name="DrivingGameMarkers", source_id="driving_game_pc1",
                 log_csv=True):
        # irregular rate (0), one string channel per marker
        info = StreamInfo(name=stream_name, type="Markers", channel_count=1,
                          nominal_srate=0, channel_format="string", source_id=source_id)
        self.outlet = StreamOutlet(info)
        self.log_path = None
        self._log = None
        if log_csv:
            self.log_path = f"game_markers_{datetime.now():%Y%m%d_%H%M%S}.csv"
            self._log_file = open(self.log_path, "w", newline="")
            self._log = csv.writer(self._log_file)
            self._log.writerow(["lsl_time", "wall_clock", "marker"])

    def wait_for_recorder(self, timeout=None):
        """Block until LabRecorder (or any consumer) is connected to this stream."""
        print("Waiting for LabRecorder to connect to the marker stream...")
        ok = self.outlet.wait_for_consumers(timeout if timeout is not None else 3600)
        print("Recorder connected." if ok else "No recorder connected (timeout).")
        return ok

    def send(self, marker, timestamp=None):
        """Send a marker. Pass `timestamp=local_clock()` captured at the exact
        moment the event appeared on screen if you send it later."""
        ts = local_clock() if timestamp is None else timestamp
        self.outlet.push_sample([marker], ts)
        if self._log:
            self._log.writerow([f"{ts:.6f}", datetime.now().isoformat(), marker])
            self._log_file.flush()
        print(f"[{ts:.3f}] {marker}")

    def close(self):
        if self._log:
            self._log_file.close()


def demo(n_disturbances=10):
    m = GameMarkers()
    m.wait_for_recorder(timeout=60)
    time.sleep(2)
    m.send(GAME_START)
    kinds = ["pedestrian", "car_cut_in", "obstacle", "sudden_brake_ahead"]
    for _ in range(n_disturbances):
        time.sleep(random.uniform(6, 12))          # normal driving
        m.send(DISTURBANCE_PREFIX + random.choice(kinds))
        time.sleep(random.uniform(0.4, 1.2))       # simulated reaction time
        m.send(BRAKE)
    time.sleep(3)
    m.send(GAME_END)
    m.close()
    print(f"Demo done. Local log: {m.log_path}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--demo", action="store_true", help="send a fake drive with disturbances")
    p.add_argument("-n", type=int, default=10, help="number of disturbances in demo")
    a = p.parse_args()
    if a.demo:
        demo(a.n)
    else:
        p.print_help()
