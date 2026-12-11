"""
TESTING ONLY: publishes a fake 32-channel, 500 Hz EEG stream so you can rehearse
the whole pipeline (LabRecorder -> XDF -> analyze_xdf.py) without a participant.
Stop it before using the real eego LSL app.

    python fake_eeg.py

Requires:  pip install pylsl numpy
"""

import time

import numpy as np
from pylsl import StreamInfo, StreamOutlet, local_clock

SRATE = 500
N_CH = 32

info = StreamInfo("FakeEEG", "EEG", N_CH, SRATE, "float32", "fake_eeg_001")
chans = info.desc().append_child("channels")
for i in range(N_CH):
    c = chans.append_child("channel")
    c.append_child_value("label", f"Ch{i + 1}")
    c.append_child_value("unit", "microvolts")
    c.append_child_value("type", "EEG")
outlet = StreamOutlet(info, chunk_size=10)

print(f"Streaming fake EEG ({N_CH} ch @ {SRATE} Hz). Ctrl+C to stop.")
t0 = local_clock()
sent = 0
try:
    while True:
        due = int((local_clock() - t0) * SRATE) - sent
        if due > 0:
            t = (sent + np.arange(due)) / SRATE
            alpha = 10 * np.sin(2 * np.pi * 10 * t)[:, None]          # 10 Hz rhythm
            chunk = alpha + 5 * np.random.randn(due, N_CH)
            outlet.push_chunk(chunk.astype(np.float32).tolist())
            sent += due
        time.sleep(0.005)
except KeyboardInterrupt:
    pass
