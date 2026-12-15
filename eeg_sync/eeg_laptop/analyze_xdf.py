"""
Analyse one session recorded by LabRecorder (.xdf): the eego EEG plus the driving game's
streams (DrivingGameMarkers, DrivingGameLog, DrivingGameTelemetry).

What it does
  - loads all streams (pyxdf aligns the two PCs' clocks)
  - names the 64 EEG channels from channel_labels.txt (eego sends no names), EOG as 'eog'
  - finds every shock-event onset (<TYPE>_ONSET, e.g. PED_DASH_ONSET); "catch" types are
    the harmless look-alikes
  - per onset, from the telemetry: speed at onset, brake and steering reaction times,
    peak deceleration, and any driver incident (collision, hard brake...) in the window
  - cuts EEG epochs around the onsets, rejects very noisy ones, saves them and plots the
    average response per event type at Fz, Cz and Pz

Outputs, next to the .xdf (or in --out):
  <name>_onsets.csv          one row per onset: type, catch, times, reactions, kept/rejected
  <name>_onsets-epo.fif      the EEG epochs (open with mne.read_epochs)
  <name>_onsets_average.png  average response per event type at Fz / Cz / Pz

    python analyze_xdf.py session.xdf
    python analyze_xdf.py session.xdf --tmin -1 --tmax 2 --reject-uv 150 --screen-delay-s 0.066

Older demo recordings (game_markers.py: disturbance_* / brake_response) still work.

Requires:  pip install pyxdf mne numpy pandas matplotlib
"""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import mne  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pyxdf  # noqa: E402

UNIT_SCALE = {"V": 1.0, "mV": 1e-3, "uV": 1e-6, "microvolts": 1e-6}
MARKER_STREAM = "DrivingGameMarkers"
LOG_STREAM = "DrivingGameLog"
TELEMETRY_STREAM = "DrivingGameTelemetry"
ONSET_SUFFIX = "_ONSET"
NOT_SHOCK_ONSETS = {"PHOTODIODE_TEST"}
INCIDENTS = ("COLLISION_VEHICLE", "COLLISION_PERSON", "COLLISION_OBJECT", "HARD_BRAKE",
             "RED_LIGHT_RUN", "LANE_INVASION")
LEGACY_PREFIX, LEGACY_BRAKE = "disturbance_", "brake_response"


# ----------------------------------------------------------------------------- streams
def stream_name(s):
    return s["info"]["name"][0]


def stream_type(s):
    return s["info"]["type"][0].lower()


def pick_streams(streams):
    by_name = {stream_name(s): s for s in streams}
    # EEG: non-empty EEG stream with the most samples (skips eego's 0-channel "idle" stream)
    eeg = [s for s in streams if stream_type(s) == "eeg" and len(s["time_stamps"])]
    if not eeg:
        raise SystemExit("No EEG stream with data in the file. Was eego acquiring and its "
                         "EE225-... stream ticked in LabRecorder?")
    eeg = max(eeg, key=lambda s: len(s["time_stamps"]))
    markers = by_name.get(MARKER_STREAM)
    if markers is None:
        raise SystemExit(f"No '{MARKER_STREAM}' stream in the file. "
                         "Was the game running and its streams ticked in LabRecorder?")
    return eeg, markers, by_name.get(LOG_STREAM), by_name.get(TELEMETRY_STREAM)


def channel_info(stream):
    """(names, types, keep, unit). Drops eego's trigger/counter channels; names from
    channel_labels.txt next to this script when the stream has none."""
    n = int(stream["info"]["channel_count"][0])
    names, kinds, units = [f"Ch{i + 1}" for i in range(n)], ["eeg"] * n, [""] * n
    try:
        for i, c in enumerate(stream["info"]["desc"][0]["channels"][0]["channel"][:n]):
            if c.get("label") and c["label"][0]:
                names[i] = c["label"][0]
            if c.get("type") and c["type"][0]:
                kinds[i] = c["type"][0].lower()
            if c.get("unit") and c["unit"][0]:
                units[i] = c["unit"][0]
    except (KeyError, IndexError, TypeError):
        pass
    keep = np.array([k not in ("trigger", "counter") for k in kinds])
    idx = np.flatnonzero(keep)
    label_file = Path(__file__).with_name("channel_labels.txt")
    if label_file.exists() and all(names[i].startswith("Ch") for i in idx):
        labels = [ln.strip() for ln in label_file.read_text().splitlines() if ln.strip()]
        if len(labels) == len(idx):
            for j, i in enumerate(idx):
                names[i] = labels[j]
        else:
            print(f"Warning: {label_file.name} has {len(labels)} names for {len(idx)} "
                  "channels; using Ch1..ChN.")
    unit = next((u for u, k in zip(units, keep) if k and u in UNIT_SCALE), "uV")
    names = [names[i] for i in idx]
    types = ["eog" if nm.upper().startswith("EOG") else "eeg" for nm in names]
    return names, types, keep, unit


def load_log(log_stream):
    """Details for each marker from DrivingGameLog, keyed by (rounded time, marker)."""
    details = {}
    if log_stream is None:
        return details
    for (line,), ts in zip(log_stream["time_series"], log_stream["time_stamps"]):
        try:
            d = json.loads(line)
            details[(round(float(ts), 4), d.get("marker", ""))] = d
        except (ValueError, TypeError):
            pass
    return details


# ----------------------------------------------------------------------------- behaviour
def reactions(tel, t0, args):
    """Reaction measures from the telemetry around one onset at LSL time t0."""
    out = dict(speed_kmh_at_onset=np.nan, rt_brake_ms=np.nan, rt_steer_ms=np.nan,
               peak_decel_mps2=np.nan, peak_brake=np.nan)
    if tel is None:
        return out
    t, cols = tel
    if not len(t):
        return out
    i0 = int(np.clip(np.searchsorted(t, t0), 0, len(t) - 1))
    win = (t >= t0) & (t <= t0 + args.rt_window_s)
    out["speed_kmh_at_onset"] = cols["speed_kmh"][i0]
    if not win.any():
        return out
    tw = t[win]
    brake, steer = cols["brake"][win], cols["steer"][win]
    hit = np.flatnonzero(brake >= args.brake_threshold)
    if hit.size:
        out["rt_brake_ms"] = (tw[hit[0]] - t0) * 1000
    hit = np.flatnonzero(np.abs(steer - cols["steer"][i0]) >= args.steer_threshold)
    if hit.size:
        out["rt_steer_ms"] = (tw[hit[0]] - t0) * 1000
    out["peak_decel_mps2"] = max(0.0, -float(cols["accel_long_mps2"][win].min()))
    out["peak_brake"] = float(brake.max())
    return out


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("xdf")
    ap.add_argument("--out", help="output folder (default: next to the .xdf)")
    ap.add_argument("--tmin", type=float, default=-1.0)
    ap.add_argument("--tmax", type=float, default=2.0)
    ap.add_argument("--baseline", type=float, nargs=2, default=(-0.5, 0.0))
    ap.add_argument("--l-freq", type=float, default=0.5)
    ap.add_argument("--h-freq", type=float, default=40.0)
    ap.add_argument("--reject-uv", type=float, default=150.0,
                    help="drop epochs whose EEG peak-to-peak exceeds this (0 = keep all)")
    ap.add_argument("--screen-delay-s", type=float, default=0.0,
                    help="shift onsets by the marker-to-screen delay, unless the game "
                         "already applies it (recording.marker_offset_s)")
    ap.add_argument("--rt-window-s", type=float, default=3.0)
    ap.add_argument("--brake-threshold", type=float, default=0.10, help="brake pedal 0..1")
    ap.add_argument("--steer-threshold", type=float, default=0.05, help="steer change -1..1")
    ap.add_argument("--unit", choices=UNIT_SCALE, help="override the EEG unit")
    a = ap.parse_args()

    xdf = Path(a.xdf)
    out_dir = Path(a.out) if a.out else xdf.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / xdf.stem
    streams, _ = pyxdf.load_xdf(str(xdf))  # clock sync + dejitter on by default
    eeg, mrk, log_s, tel_s = pick_streams(streams)
    print("Streams:", ", ".join(f"{stream_name(s)} ({len(s['time_stamps'])})" for s in streams))

    # --- EEG -> MNE Raw --------------------------------------------------------------
    names, types, keep, unit = channel_info(eeg)
    unit = a.unit or unit
    data = np.asarray(eeg["time_series"], dtype=float).T[keep] * UNIT_SCALE[unit]
    eeg_ts = np.asarray(eeg["time_stamps"])
    sfreq = float(eeg["info"]["nominal_srate"][0]) or 1 / np.median(np.diff(eeg_ts))
    raw = mne.io.RawArray(data, mne.create_info(names, sfreq, types), verbose="error")
    raw.set_montage("standard_1005", on_missing="ignore")
    t_end = eeg_ts[0] + data.shape[1] / sfreq
    print(f"EEG: {stream_name(eeg)}, {len(names)} ch, {sfreq:.0f} Hz, "
          f"{data.shape[1] / sfreq:.1f} s, unit {unit}")

    # --- markers ---------------------------------------------------------------------
    labels = [s[0] for s in mrk["time_series"]]
    mrk_ts = np.asarray(mrk["time_stamps"])
    details = load_log(log_s)
    print("Markers:", pd.Series(labels).value_counts().to_dict() if labels else "none")
    legacy = not any(lb.endswith(ONSET_SUFFIX) for lb in labels)

    tel = None
    if tel_s is not None and len(tel_s["time_stamps"]):
        chans = tel_s["info"]["desc"][0]["channels"][0]["channel"]
        tnames = [c["label"][0] for c in chans]
        arr = np.asarray(tel_s["time_series"], dtype=float)
        tel = (np.asarray(tel_s["time_stamps"]), {n: arr[:, i] for i, n in enumerate(tnames)})
        print(f"Telemetry: {len(tel[0])} rows ({tel[0][-1] - tel[0][0]:.1f} s)")
    else:
        print("Telemetry: none (reaction times from brake_response markers only)")

    # --- one row per onset -----------------------------------------------------------
    rows = []
    for i, (lab, t) in enumerate(zip(labels, mrk_ts)):
        if legacy:
            if not lab.startswith(LEGACY_PREFIX):
                continue
            etype = lab[len(LEGACY_PREFIX):]
        else:
            if not lab.endswith(ONSET_SUFFIX) or lab in NOT_SHOCK_ONSETS:
                continue
            etype = lab[: -len(ONSET_SUFFIX)].lower()
        d = details.get((round(float(t), 4), lab), {})
        catch = "catch" in etype or bool(d.get("catch", False))
        onset = t + a.screen_delay_s
        row = dict(marker=lab, event_type=etype, catch=catch, slot=d.get("slot", ""),
                   lsl_time_s=t, time_s_from_eeg_start=onset - eeg_ts[0])
        row.update(reactions(tel, onset, a))
        if tel is None:  # legacy demo: brake_response marker
            for lab2, t2 in zip(labels[i + 1:], mrk_ts[i + 1:]):
                if lab2.startswith(LEGACY_PREFIX) or lab2.endswith(ONSET_SUFFIX):
                    break
                if lab2 == LEGACY_BRAKE:
                    row["rt_brake_ms"] = (t2 - onset) * 1000
                    break
        near = [(lb, details.get((round(float(tt), 4), lb), {}).get("cause", ""))
                for lb, tt in zip(labels, mrk_ts)
                if lb in INCIDENTS and onset + a.tmin <= tt <= onset + a.tmax]
        row["incidents_in_epoch"] = "; ".join(f"{lb}({c})" if c else lb for lb, c in near)
        row["in_eeg"] = eeg_ts[0] - a.tmin <= onset <= t_end - a.tmax
        rows.append(row)

    table = pd.DataFrame(rows)
    if table.empty:
        print("No shock-event onsets (<TYPE>_ONSET) in this recording. Driver incidents only:",
              [lb for lb in labels if lb in INCIDENTS])
        return

    # --- epochs ------------------------------------------------------------------------
    raw.filter(a.l_freq, a.h_freq, picks=["eeg", "eog"], verbose="error")
    ok = table[table["in_eeg"]].copy()
    types_ = sorted(ok["event_type"].unique())
    event_id = {et: k + 1 for k, et in enumerate(types_)}
    samples = np.round(ok["time_s_from_eeg_start"].to_numpy() * sfreq).astype(int)
    events = np.column_stack([samples, np.zeros(len(ok), int),
                              ok["event_type"].map(event_id).to_numpy()])
    reject = dict(eeg=a.reject_uv * 1e-6) if a.reject_uv > 0 else None
    epochs = mne.Epochs(raw, events, event_id, tmin=a.tmin, tmax=a.tmax,
                        baseline=tuple(a.baseline), reject=reject, preload=True,
                        metadata=ok.reset_index(drop=True), verbose="error")
    kept = set(epochs.selection)
    table["epoch_kept"] = False
    table.loc[ok.index[[j for j in range(len(ok)) if j in kept]], "epoch_kept"] = True
    table.to_csv(f"{out}_onsets.csv", index=False)
    epochs.save(f"{out}_onsets-epo.fif", overwrite=True, verbose="error")

    summary = table.groupby(["event_type", "catch"]).agg(
        n=("marker", "size"), kept=("epoch_kept", "sum"),
        rt_brake_ms=("rt_brake_ms", "median"), rt_steer_ms=("rt_steer_ms", "median"))
    print(summary.round(0).to_string())

    # --- average response per type at Fz / Cz / Pz -------------------------------------
    picks = [c for c in ("Fz", "Cz", "Pz") if c in epochs.ch_names] or epochs.ch_names[:3]
    fig, axes = plt.subplots(1, len(picks), figsize=(5 * len(picks), 3.5), sharey=True)
    axes = np.atleast_1d(axes)
    for et in types_:
        if len(epochs[et]) == 0:
            continue
        ev = epochs[et].average(picks=picks)
        for ax, ch in zip(axes, picks):
            ax.plot(ev.times, ev.copy().pick([ch]).data[0] * 1e6, label=f"{et} (n={ev.nave})")
    for ax, ch in zip(axes, picks):
        ax.axvline(0, color="k", lw=0.8)
        ax.axhline(0, color="k", lw=0.5)
        ax.set(title=ch, xlabel="time from onset (s)")
    axes[0].set_ylabel("µV")
    if axes[-1].get_legend_handles_labels()[0]:
        axes[-1].legend(fontsize=8)
    else:
        axes[-1].text(0.5, 0.5, "no epochs kept", ha="center", transform=axes[-1].transAxes)
    fig.tight_layout()
    fig.savefig(f"{out}_onsets_average.png", dpi=150)
    plt.close(fig)
    print(f"{len(epochs)}/{len(ok)} epochs kept. Saved: {out}_onsets.csv, "
          f"{out}_onsets-epo.fif, {out}_onsets_average.png")


if __name__ == "__main__":
    main()
