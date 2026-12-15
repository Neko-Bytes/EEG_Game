"""
TESTING ONLY: publishes a fake EEG stream shaped like the eego's built-in LSL stream
(66 channels at 512 Hz: 64 EEG in volts without names, then a trigger and a sample
counter), so you can rehearse LabRecorder -> XDF -> analyze_xdf.py without a participant.
Do not run it while eego is streaming.

    python fake_eeg.py

Requires:  pip install pylsl numpy
"""

import time

import numpy as np
from pylsl import StreamInfo, StreamOutlet, local_clock

SRATE = 512
N_EEG = 64

info = StreamInfo("FakeEEG", "EEG", N_EEG + 2, SRATE, "float32", "fake_eeg_001")
chans = info.desc().append_child("channels")
for i in range(N_EEG + 2):
    c = chans.append_child("channel")
    c.append_child_value("index", str(i))
    c.append_child_value("unit", "V" if i < N_EEG else "none")
    c.append_child_value("type", "ref" if i < N_EEG else ("trigger" if i == N_EEG else "counter"))
outlet = StreamOutlet(info, chunk_size=16)

print(f"Streaming fake eego-like EEG ({N_EEG} + 2 ch @ {SRATE} Hz). Ctrl+C to stop.")
t0 = local_clock()
sent = 0
try:
    while True:
        due = int((local_clock() - t0) * SRATE) - sent
        if due > 0:
            t = (sent + np.arange(due)) / SRATE
            alpha = 10e-6 * np.sin(2 * np.pi * 10 * t)[:, None]  # 10 Hz rhythm, volts
            eeg = alpha + 5e-6 * np.random.randn(due, N_EEG)
            extra = np.column_stack([np.zeros(due), sent + np.arange(due)])
            outlet.push_chunk(np.hstack([eeg, extra]).astype(np.float32).tolist())
            sent += due
        time.sleep(0.005)
except KeyboardInterrupt:
    pass
