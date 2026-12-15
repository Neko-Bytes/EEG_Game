"""Send test data on the game's LSL streams so another PC can check it sees and syncs them.

    python tools/lsl_test_sender.py --seconds 120

Publishes the three game streams (markers, log, telemetry) with the same names the game
uses: a TEST marker every 2 s and telemetry at 20 Hz. Prints whether a recorder is
connected. Close the game first, or the other PC sees two sets of streams.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shocksim.config import load_config  # noqa: E402
from shocksim.core.markers import Marker  # noqa: E402
from shocksim.core.telemetry import CHANNELS  # noqa: E402

RATE_HZ = 20.0


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--seconds", type=float, default=120)
    a = p.parse_args()
    rc = load_config().session.recording
    from shocksim.recording.lsl import LslMarkerSink, LslTelemetry, lsl_clock

    marks = LslMarkerSink(rc, session_id="lsl_test")
    tele = LslTelemetry(rc, RATE_HZ)
    start = time.time()
    n = 0
    names = f"{rc.marker_stream}, {rc.log_stream}, {rc.telemetry_stream}"
    print(f"sending for {a.seconds:.0f} s on {names}")
    while time.time() - start < a.seconds:
        now = lsl_clock()
        tele.push([float(n % 100)] + [0.0] * (len(CHANNELS) - 1), now)
        if n % int(RATE_HZ * 2) == 0:
            marks.write(Marker("LSL_TEST", n, n / RATE_HZ, time.perf_counter(), now))
        n += 1
        time.sleep(1 / RATE_HZ)
    print("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
