"""
Run on the EEG LAPTOP to confirm both streams are visible before recording.

    python check_streams.py            # list all LSL streams on the network
    python check_streams.py --watch    # also print game markers live as they arrive

Requires:  pip install pylsl
"""

import argparse

from pylsl import StreamInlet, resolve_streams, resolve_byprop


def list_streams(wait=3.0):
    streams = resolve_streams(wait_time=wait)
    if not streams:
        print("No LSL streams found. Check: same network, firewall, apps running.")
        return []
    print(f"Found {len(streams)} stream(s):")
    for s in streams:
        print(f"  - name={s.name()!r:28} type={s.type()!r:10} "
              f"channels={s.channel_count():3} rate={s.nominal_srate():7.1f} Hz  host={s.hostname()}")
    types = {s.type() for s in streams}
    print()
    print("EEG stream:    ", "OK" if "EEG" in types else "MISSING (start the eego LSL app)")
    print("Marker stream: ", "OK" if "Markers" in types else "MISSING (start the game / game_markers.py)")
    return streams


def watch_markers():
    print("Waiting for a Markers stream...")
    found = resolve_byprop("type", "Markers", timeout=30)
    if not found:
        print("No marker stream found.")
        return
    inlet = StreamInlet(found[0])
    offset = inlet.time_correction()
    print(f"Connected to {found[0].name()} on {found[0].hostname()}; "
          f"clock offset to this laptop = {offset * 1000:.2f} ms. Ctrl+C to stop.")
    while True:
        sample, ts = inlet.pull_sample()
        print(f"[{ts + inlet.time_correction():.3f}] {sample[0]}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--watch", action="store_true")
    a = p.parse_args()
    list_streams()
    if a.watch:
        try:
            watch_markers()
        except KeyboardInterrupt:
            pass
