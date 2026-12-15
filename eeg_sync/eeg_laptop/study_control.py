"""
Study control: the whole EEG-laptop side in ONE window.

    python study_control.py
    (or double-click  Start_Study.bat  in the eeg_sync folder)

  header   overall state + what to do next
  steps    Connect (game PC) / Detect (EEG + game data) / Sync (clocks) / eego recording
  right    Recording: participant ID -> Start recording -> Stop -> Analyze

Start recording opens LabRecorder for you if needed, selects all streams, names the file
(<raw>/sub-<P>/ses-<S>/eeg/..._run-<n>_eeg.xdf) and starts. It only unlocks when Connect, Detect
and Sync are green (or "Record even if not ready" is ticked). Stop closes the file safely.
Analyze runs analyze_xdf.py on it and opens the results folder.
Participant data stays on this laptop (raw/ and results/ are git-ignored).

The drawing is in sync_view.py (look only); the checks are in sync_status.py;
LabRecorder control is in lab_recorder.py; this file connects them.
"""

import argparse
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

import sync_status
import sync_view
from lab_recorder import DEFAULT_ROOT, LabRecorder, RecorderError, VALID_ID
from sync_view import FlatButton

HERE = Path(__file__).resolve().parent
RESULTS = Path("C:/DrivingEEG_Study/results")
KIND_TEXT = {"real": "Real eego amplifier", "fake": "FAKE test signal",
             "unknown": "Unknown source", "none": "No EEG stream"}


def run(rec, mon, results_root):
    root = tk.Tk()
    root.title("EEG + Game Sync")
    st = dict(busy=False, msg="", msg_color="muted", last=None, started_markers=0,
              alerted=False, analysis="", prev_ready=None, snap=None)
    view = sync_view.SyncView(root, lambda: on_start(), lambda: on_stop())

    try:
        import winsound
        beep = lambda ok: winsound.Beep(1200 if ok else 500, 250 if ok else 500)
    except Exception:
        beep = lambda ok: None

    # extra buttons under Stop (the view itself stays untouched)
    view.message.config(wraplength=700, justify="left")
    foot = view.stop_btn.master
    analyze_b = FlatButton(foot, "Analyze last recording", lambda: on_analyze(),
                           "#5B6875", "#475360", view.f["bold"])
    analyze_b.pack(fill="x", pady=(10, 0))
    folder_b = FlatButton(foot, "Open recordings folder", lambda: on_folder(),
                          "#5B6875", "#475360", view.f["bold"])
    folder_b.pack(fill="x", pady=(6, 0))

    # ---- actions ----------------------------------------------------------
    def pid():
        return view.participant.get().strip()

    def do_start():
        s = st["snap"]
        meta = dict(sync_offset_ms=s["clock_offset"], sync_jitter_ms=s["jitter"],
                    eego_recording=s["eego_rec"]["state"] == "recording",
                    streams=[f"{n} @ {h}" for n, h, _, _ in s["streams"]])
        try:
            path = rec.start(pid(), view.session.get().strip() or "1",
                             view.task.get().strip() or "driving", meta)
            st["started_markers"], st["alerted"] = s["marker_count"], False
            st["msg"], st["msg_color"] = "", "muted"
        except RecorderError as exc:
            st["msg"], st["msg_color"] = f"Could not start: {exc}", "bad"
        finally:
            st["busy"] = False

    def do_stop():
        try:
            path = rec.stop()
            st["last"] = path
            st["msg"], st["msg_color"] = f"Saved {path.name} ({rec.size_mb():.1f} MB)", "ok"
        except RecorderError as exc:
            st["msg"], st["msg_color"] = f"Stop problem: {exc}", "bad"
        finally:
            st["busy"] = False

    def on_start():
        if st["busy"] or rec.recording or not view.start_btn.enabled:
            return
        st["busy"] = True
        st["msg"], st["msg_color"] = "Starting: opening LabRecorder, selecting streams...", "warn"
        threading.Thread(target=do_start, daemon=True).start()

    def on_stop():
        if st["busy"] or not rec.recording:
            return
        st["busy"] = True
        st["msg"], st["msg_color"] = "Stopping and closing the file safely...", "warn"
        threading.Thread(target=do_stop, daemon=True).start()

    def run_analysis(path):
        out = results_root / path.stem.replace("_eeg", "")
        st["analysis"] = f"Analyzing {path.name} ..."
        try:
            r = subprocess.run([sys.executable, str(HERE / "analyze_xdf.py"), str(path), "--out", str(out)],
                               capture_output=True, text=True, timeout=900)
            tail = "\n".join((r.stdout or r.stderr).strip().splitlines()[-4:])
            st["analysis"] = (f"Analysis done: {out}\n{tail}" if r.returncode == 0
                              else f"Analysis failed:\n{tail}")
            if r.returncode == 0:
                os.startfile(out)
        except Exception as exc:
            st["analysis"] = f"Analysis failed: {exc}"

    def on_analyze():
        p = st["last"] or rec.path
        if not p or rec.recording or not analyze_b.enabled:
            return
        threading.Thread(target=run_analysis, args=(Path(p),), daemon=True).start()

    def on_folder():
        rec.root.mkdir(parents=True, exist_ok=True)
        os.startfile(rec.root)

    def on_close():
        if rec.recording and not messagebox.askyesno(
                "Recording in progress",
                "A recording is running. Closing this window does NOT stop LabRecorder, but you "
                "will lose the Stop button. Close anyway?"):
            return
        root.destroy()
    root.protocol("WM_DELETE_WINDOW", on_close)

    # ---- state -> view ---------------------------------------------------
    def tick():
        s = mon.snapshot()
        st["snap"] = s
        rows, er = s["rows"], s["eego_rec"]
        ready = s["connect"] and s["detect"] and s["sync"]
        fake = s["eeg_kind"] == "fake"
        names = [n for n, _, _, _ in s["streams"]]
        kinds = [(n, ty) for n, _, ty, _ in s["streams"]]   # eego has an EEG and a Markers stream of the same name
        warns = []
        if "FakeEEG" in names:
            warns.append("Test stream 'FakeEEG' is on the network and would be recorded.")
        dup = sorted({n for n, ty in kinds if kinds.count((n, ty)) > 1})
        if dup:
            warns.append("Same stream from two computers: " + ", ".join(dup) + ".")

        # overall
        if rec.recording:
            if s["connect"] and s["detect"]:
                view.set_overall("ok", "Recording", "Recording in progress.")
            else:
                view.set_overall("bad", "Stream lost", "A stream went quiet: " + s["hint"])
                if not st["alerted"]:
                    st["alerted"] = True
                    beep(False)
        elif ready and fake:
            view.set_overall("warn", "Test mode", "EEG is a FAKE test signal, not your amplifier.")
        elif ready:
            view.set_overall("ok", "Ready", "In the Recording box: enter the participant ID, then Start.")
        elif s["connect"] or s["eeg_ok"]:
            view.set_overall("warn", "Almost", s["hint"])
        else:
            view.set_overall("bad", "Not ready", s["hint"])

        # steps
        view.set_step("connect", "ok" if s["connect"] else "bad",
                      "Connected" if s["connect"] else "Not found")
        game_live = bool(s["tele"] and s["tele"]["flowing"])
        if s["detect"]:
            view.set_step("detect", "ok", "Detected")
        elif s["eeg_ok"] or game_live:
            view.set_step("detect", "warn", "EEG only" if s["eeg_ok"] else "Game only")
        else:
            view.set_step("detect", "idle", "Waiting")
        view.set_step("sync", "ok" if s["sync"] else "idle", "Synced" if s["sync"] else "Waiting")
        view.set_step("eego", {"recording": "ok", "idle": "warn"}.get(er["state"], "idle"),
                      {"recording": "Recording", "idle": "Not recording"}.get(er["state"], "No folder"))

        # streams
        eeg = s["eeg"]
        if eeg and eeg["flowing"]:
            view.set_stream("eeg", "warn" if fake else "ok", "Fake" if fake else "Live",
                            f"{eeg['rate']:.0f} Hz, {eeg['host']}")
        elif eeg:
            view.set_stream("eeg", "warn", "No data yet", "Stream found")
        elif s["idle_eego"]:
            view.set_stream("eeg", "warn", "Idle", "eego open, not acquiring")
        else:
            view.set_stream("eeg", "bad", "Missing")
        tele = s["tele"]
        if tele and tele["flowing"]:
            view.set_stream("telemetry", "ok", "Live", f"{tele['rate']:.0f} Hz, {tele['host']}")
        elif tele:
            view.set_stream("telemetry", "warn", "No data yet", "Stream found")
        else:
            view.set_stream("telemetry", "bad", "Missing")
        mk = rows.get("DrivingGameMarkers")
        if mk:
            n = s["marker_count"]
            view.set_stream("markers", "ok", "Live",
                            f"{n} so far" if n else "Waiting for the first event")
        else:
            view.set_stream("markers", "bad", "Missing")
        view.set_stream("events", "ok" if "DrivingGameLog" in rows else "bad",
                        "Live" if "DrivingGameLog" in rows else "Missing",
                        "Stream found" if "DrivingGameLog" in rows else "")
        if er["state"] == "recording":
            view.set_stream("cnt", "ok", "Recording", f"{er['file']}, {er['size_mb']:.1f} MB")
        elif er["state"] == "idle":
            view.set_stream("cnt", "warn", "Off", "Press Record in eego")
        else:
            view.set_stream("cnt", "idle", "No folder", "eego recording folder not found")

        # details
        pc = ("this laptop (test)" if s["same_pc"] else ", ".join(s["game_hosts"])) or "–"
        off = s["clock_offset"]
        view.set_detail("source", KIND_TEXT[s["eeg_kind"]])
        view.set_detail("pc", pc)
        view.set_detail("offset", "–" if off is None else f"{off:.1f} ms")
        view.set_detail("jitter", "–" if s["jitter"] is None else f"{s['jitter']:.2f} ms")
        age = s["marker_age"]
        view.set_detail("marker", "–" if not s["marker"] else
                        f"{s['marker']}, {age:.0f} s ago" if age is not None else s["marker"])
        view.set_detail("labrecorder", "Open" if s["labrecorder"] else "Not open (opens on Start)")

        # recording box
        valid = bool(VALID_ID.match(pid()))
        can = (ready or view.force.get()) and valid and not st["busy"]
        secs = (time.time() - rec.started_at) if rec.recording else 0
        if rec.recording:
            got = s["marker_count"] - st["started_markers"]
            note = (f"Recording {pid()}, session {view.session.get()}\n"
                    f"{rec.size_mb():.1f} MB, {got} game markers. "
                    f"eego recording: {'yes' if er['state'] == 'recording' else 'NO'}")
        elif st["msg"]:
            note = st["msg"]
        elif not pid():
            note = "Enter a participant ID to start."
        elif pid() and not valid:
            note = "Use letters, digits, - or _ only (e.g. P01)."
        elif not ready and not view.force.get():
            note = "Waiting for Connect, Detect and Sync."
        else:
            note = "Ready to record." + (
                "\neego is not recording: press Record there first." if er["state"] != "recording" else "")
        if not rec.recording and warns:
            note += "\n" + "\n".join(warns)
        if st["analysis"]:
            note += "\n" + st["analysis"]
        view.set_recording(rec.recording, can and not rec.recording, note, secs)
        analyze_b.set_enabled(bool((st["last"] or rec.path) and not rec.recording and not st["busy"]))
        folder_b.set_enabled(True)

        if st["prev_ready"] is not None and st["prev_ready"] != ready and not rec.recording:
            beep(ready)
        st["prev_ready"] = ready
        root.title(("Recording" if rec.recording else "Ready" if ready else "Not ready")
                   + " - EEG + Game Sync")
        root.after(700, tick)

    root.update_idletasks()
    w = max(980, root.winfo_reqwidth())
    h = min(root.winfo_reqheight() + 150, root.winfo_screenheight() - 80)
    root.geometry(f"{w}x{h}+30+10")
    root.minsize(root.winfo_reqwidth(), min(h, 600))
    tick()
    root.mainloop()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=DEFAULT_ROOT, help="where recordings go (default: the study raw/ folder)")
    ap.add_argument("--results", default=str(RESULTS), help="where analysis output goes")
    ap.add_argument("--eego-dir", default=sync_status.EEGO_REC_DIR, help="folder where eego writes recordings")
    a = ap.parse_args()
    rec = LabRecorder(root=a.root)
    mon = sync_status.Monitor(a.eego_dir)
    mon.start()
    run(rec, mon, Path(a.results))


if __name__ == "__main__":
    main()
