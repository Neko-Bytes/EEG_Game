"""
Analyse one session recorded by LabRecorder (.xdf):
  - loads the EEG + game marker streams (pyxdf aligns the two PCs' clocks)
  - puts the markers onto the EEG timeline
  - cuts EEG epochs around every disturbance (default -1 s .. +3 s)
  - computes reaction time (disturbance -> brake_response)
  - saves epochs (.fif), a reaction-time table (.csv) and an average-response plot (.png)

    python analyze_xdf.py sub-P001_ses-S001_task-Default_run-001_eeg.xdf
    python analyze_xdf.py session.xdf --unit uV --tmin -1 --tmax 3 --l-freq 1 --h-freq 40

--unit tells the script what unit the EEG stream uses (check the stream's
channel info or ANT's app docs). MNE works in volts.

Requires:  pip install pyxdf mne numpy pandas matplotlib
"""

import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import mne
import numpy as np
import pandas as pd
import pyxdf

UNIT_SCALE = {"V": 1.0, "mV": 1e-3, "uV": 1e-6}


GAME_MARKER_STREAM = "DrivingGameMarkers"


def pick_streams(streams):
    # skip empty streams (e.g. eego's 0-channel "idle" stream)
    eeg = [s for s in streams if s["info"]["type"][0].lower() == "eeg" and len(s["time_stamps"])]
    mrk = [s for s in streams if s["info"]["type"][0].lower() == "markers"]
    if not eeg:
        raise SystemExit("No EEG stream in file. Was the eego LSL stream ticked in LabRecorder?")
    # eego publishes its own Markers stream too: use the game's stream
    game = [s for s in mrk if s["info"]["name"][0] == GAME_MARKER_STREAM]
    if not game:
        raise SystemExit(f"No '{GAME_MARKER_STREAM}' stream in file. "
                         "Was the game stream ticked in LabRecorder?")
    return eeg[0], game[0]


def channel_info(stream):
    """Return (names, keep_mask, units). eego sends no labels and adds a trigger and a
    counter channel; those are dropped. Put real labels in channel_labels.txt
    (one per line, next to this script) to name the EEG channels."""
    n = int(stream["info"]["channel_count"][0])
    names, types, units = [f"Ch{i + 1}" for i in range(n)], ["eeg"] * n, ["uV"] * n
    try:
        chans = stream["info"]["desc"][0]["channels"][0]["channel"]
        for i, c in enumerate(chans[:n]):
            if c.get("label") and c["label"][0]:
                names[i] = c["label"][0]
            if c.get("type") and c["type"][0]:
                types[i] = c["type"][0].lower()
            if c.get("unit") and c["unit"][0]:
                units[i] = c["unit"][0]
    except (KeyError, IndexError, TypeError):
        pass
    keep = np.array([t not in ("trigger", "counter") for t in types])
    label_file = Path(__file__).with_name("channel_labels.txt")
    if label_file.exists():
        custom = [l.strip() for l in label_file.read_text().splitlines() if l.strip()]
        idx = np.flatnonzero(keep)
        if len(custom) == len(idx):
            for j, i in enumerate(idx):
                names[i] = custom[j]
        else:
            print(f"Warning: {label_file.name} has {len(custom)} labels, expected {len(idx)}; ignored.")
    return names, keep, units


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("xdf")
    ap.add_argument("--unit", default=None, choices=UNIT_SCALE,
                    help="override the unit; default: read it from the stream (eego sends V)")
    ap.add_argument("--tmin", type=float, default=-1.0)
    ap.add_argument("--tmax", type=float, default=3.0)
    ap.add_argument("--baseline", type=float, nargs=2, default=(-0.5, 0.0))
    ap.add_argument("--l-freq", type=float, default=1.0)
    ap.add_argument("--h-freq", type=float, default=40.0)
    a = ap.parse_args()

    xdf_path = Path(a.xdf)
    out = xdf_path.with_suffix("")
    streams, _ = pyxdf.load_xdf(str(xdf_path))   # clock sync + dejitter on by default
    eeg, mrk = pick_streams(streams)

    # --- EEG -> MNE Raw -------------------------------------------------------
    names, keep, units = channel_info(eeg)
    unit = a.unit or next((u for u, k in zip(units, keep) if k and u in UNIT_SCALE), "uV")
    data = np.asarray(eeg["time_series"], dtype=float).T[keep] * UNIT_SCALE[unit]
    names = [n for n, k in zip(names, keep) if k]
    eeg_ts = np.asarray(eeg["time_stamps"])
    sfreq = float(eeg["info"]["nominal_srate"][0]) or 1 / np.median(np.diff(eeg_ts))
    print(f"EEG unit: {unit}" + ("" if a.unit else " (from stream info)"))
    info = mne.create_info(names, sfreq, ch_types="eeg")
    raw = mne.io.RawArray(data, info)
    print(f"EEG: {len(names)} ch, {sfreq:.1f} Hz, {data.shape[1] / sfreq:.1f} s")

    # --- markers onto EEG timeline -------------------------------------------
    labels = [s[0] for s in mrk["time_series"]]
    mrk_ts = np.asarray(mrk["time_stamps"])
    onsets = mrk_ts - eeg_ts[0]                           # seconds from EEG start
    inside = (onsets >= 0) & (onsets <= data.shape[1] / sfreq)
    if not inside.all():
        print(f"Warning: {np.sum(~inside)} marker(s) fall outside the EEG recording and are skipped.")
    raw.set_annotations(mne.Annotations(onsets[inside], 0.0, np.array(labels)[inside]))
    print("Markers:", pd.Series(labels).value_counts().to_dict())

    # --- reaction times -------------------------------------------------------
    rows = []
    for i, (lab, t) in enumerate(zip(labels, mrk_ts)):
        if not lab.startswith("disturbance"):
            continue
        rt = np.nan
        for lab2, t2 in zip(labels[i + 1:], mrk_ts[i + 1:]):
            if lab2.startswith("disturbance"):
                break                                    # no brake before next disturbance
            if lab2 == "brake_response":
                rt = t2 - t
                break
        rows.append({"disturbance": lab, "time_s_from_eeg_start": t - eeg_ts[0],
                     "reaction_time_ms": rt * 1000})
    rt_df = pd.DataFrame(rows)
    rt_df.to_csv(f"{out}_reaction_times.csv", index=False)
    print(rt_df.to_string(index=False))

    # --- filter + epoch around disturbances ----------------------------------
    raw.filter(a.l_freq, a.h_freq)
    events, event_id = mne.events_from_annotations(raw)
    dist_ids = {k: v for k, v in event_id.items() if k.startswith("disturbance")}
    if not dist_ids:
        raise SystemExit("No disturbance markers inside the EEG recording.")
    epochs = mne.Epochs(raw, events, event_id=dist_ids, tmin=a.tmin, tmax=a.tmax,
                        baseline=tuple(a.baseline), preload=True)
    epochs.save(f"{out}_disturbance-epo.fif", overwrite=True)
    print(f"{len(epochs)} disturbance epochs saved.")

    # --- plot average response ------------------------------------------------
    evoked = epochs.average()
    fig = evoked.plot(spatial_colors=False, show=False,
                      titles=dict(eeg=f"Average response to disturbance (n={len(epochs)})"))
    fig.savefig(f"{out}_disturbance_average.png", dpi=150)
    plt.close("all")
    print(f"Saved: {out}_reaction_times.csv, {out}_disturbance-epo.fif, "
          f"{out}_disturbance_average.png")


if __name__ == "__main__":
    main()
