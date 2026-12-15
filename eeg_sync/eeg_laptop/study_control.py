"""
Study control: the whole EEG-laptop side in ONE window.

    python study_control.py
    (or double-click  Start_Study.bat  in the eeg_sync folder)

  top    status of the link: 1 CONNECT game PC, 2 DETECT EEG + game data, 3 SYNC clocks
  bottom recording: participant ID -> START RECORDING -> STOP -> ANALYZE

START RECORDING opens LabRecorder for you if needed, selects all streams, names the file
(<raw>/sub-<P>/ses-<S>/eeg/..._run-<n>_eeg.xdf) and starts. It only unlocks when the three steps
are green, so a recording can't be started with a missing stream or unsynced clocks.
STOP closes the file safely. ANALYZE runs analyze_xdf.py on it and opens the results folder.
Participant data stays on this laptop (raw/ and results/ are git-ignored).
"""

import argparse
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import sync_status
from lab_recorder import DEFAULT_ROOT, LabRecorder, RecorderError, VALID_ID

HERE = Path(__file__).resolve().parent
RESULTS = Path("C:/DrivingEEG_Study/results")


def build_panel(rec, results_root):
    def build(root, GREEN, AMBER, RED, beep):
        import tkinter as tk
        from tkinter import messagebox

        GREY = "#9aa0a6"
        top = root.winfo_toplevel()
        st = dict(busy=False, msg="", msg_color="#5f6368", last=None, started_markers=0,
                  alerted=False, analysis="")

        panel = tk.Frame(root, bg="white", highlightthickness=1, highlightbackground="#dadce0")
        panel.pack(fill="x", padx=16, pady=(0, 12))
        tk.Label(panel, text="Recording", font=("Segoe UI", 12, "bold"), bg="white").grid(
            row=0, column=0, sticky="w", padx=10, pady=(8, 2), columnspan=4)

        def field(row, col, label, default, width):
            tk.Label(panel, text=label, bg="white", font=("Segoe UI", 10)).grid(
                row=row, column=col, sticky="w", padx=(10, 4))
            v = tk.StringVar(value=default)
            e = tk.Entry(panel, textvariable=v, width=width, font=("Segoe UI", 11))
            e.grid(row=row, column=col + 1, sticky="w", pady=2)
            return v, e

        pid, pid_e = field(1, 0, "Participant ID", "", 10)
        ses, _ = field(1, 2, "Session", "1", 4)
        task, _ = field(2, 0, "Task", "driving", 10)
        force = tk.BooleanVar(value=False)
        tk.Checkbutton(panel, text="record even if not ready", variable=force, bg="white",
                       font=("Segoe UI", 9), fg="#5f6368").grid(row=2, column=2, columnspan=2, sticky="w")

        btn_row = tk.Frame(panel, bg="white")
        btn_row.grid(row=3, column=0, columnspan=4, sticky="we", padx=10, pady=8)
        start_b = tk.Button(btn_row, text="START RECORDING", font=("Segoe UI", 13, "bold"),
                            bg=GREEN, fg="white", activebackground=GREEN, relief="flat", padx=14, pady=8)
        stop_b = tk.Button(btn_row, text="STOP", font=("Segoe UI", 13, "bold"),
                           bg=RED, fg="white", activebackground=RED, relief="flat", padx=14, pady=8)
        start_b.pack(side="left")
        stop_b.pack(side="left", padx=8)

        state = tk.Label(panel, text="Not recording", font=("Segoe UI", 12, "bold"), bg="white", fg=GREY,
                         anchor="w")
        state.grid(row=4, column=0, columnspan=4, sticky="we", padx=10)
        detail = tk.Label(panel, text="", font=("Consolas", 10), bg="white", fg="#202124", anchor="w",
                          justify="left")
        detail.grid(row=5, column=0, columnspan=4, sticky="we", padx=10)
        warn = tk.Label(panel, text="", font=("Segoe UI", 10), bg="white", fg=AMBER, anchor="w",
                        justify="left", wraplength=560)
        warn.grid(row=6, column=0, columnspan=4, sticky="we", padx=10)

        after_row = tk.Frame(panel, bg="white")
        after_row.grid(row=7, column=0, columnspan=4, sticky="we", padx=10, pady=(4, 8))
        analyze_b = tk.Button(after_row, text="Analyze last recording", font=("Segoe UI", 10))
        folder_b = tk.Button(after_row, text="Open recordings folder", font=("Segoe UI", 10))
        analyze_b.pack(side="left")
        folder_b.pack(side="left", padx=8)
        analysis = tk.Label(panel, text="", font=("Segoe UI", 9), bg="white", fg="#5f6368",
                            anchor="w", justify="left", wraplength=580)
        analysis.grid(row=8, column=0, columnspan=4, sticky="we", padx=10, pady=(0, 8))

        snap = {"s": None}

        def set_msg(text, color="#5f6368"):
            st["msg"], st["msg_color"] = text, color

        def do_start():
            s = snap["s"]
            meta = dict(sync_offset_ms=s["clock_offset"], sync_jitter_ms=s["jitter"],
                        streams=[f"{n} @ {h}" for n, h, _, _ in s["streams"]])
            try:
                path = rec.start(pid.get().strip(), ses.get().strip() or "1",
                                 task.get().strip() or "driving", meta)
                st["started_markers"] = s["marker_count"]
                st["alerted"] = False
                set_msg(f"Recording to {path.name}", GREEN)
            except RecorderError as exc:
                set_msg(f"Could not start: {exc}", RED)
            finally:
                st["busy"] = False

        def do_stop():
            try:
                path = rec.stop()
                st["last"] = path
                set_msg(f"Saved {path.name}  ({rec.size_mb():.1f} MB)", GREEN)
            except RecorderError as exc:
                set_msg(f"Stop problem: {exc}", RED)
            finally:
                st["busy"] = False

        def on_start():
            if st["busy"] or rec.recording:
                return
            if not VALID_ID.match(pid.get().strip()):
                set_msg("Enter a participant ID first (letters/digits/-/_, e.g. P01).", RED)
                return
            st["busy"] = True
            set_msg("Starting: opening LabRecorder, selecting streams...", AMBER)
            threading.Thread(target=do_start, daemon=True).start()

        def on_stop():
            if st["busy"] or not rec.recording:
                return
            st["busy"] = True
            set_msg("Stopping and closing the file safely...", AMBER)
            threading.Thread(target=do_stop, daemon=True).start()

        def run_analysis(path):
            out = results_root / path.stem.replace("_eeg", "")
            st["analysis"] = f"Analyzing {path.name} ..."
            try:
                r = subprocess.run([sys.executable, str(HERE / "analyze_xdf.py"), str(path), "--out", str(out)],
                                   capture_output=True, text=True, timeout=900)
                tail = "\n".join((r.stdout or r.stderr).strip().splitlines()[-6:])
                st["analysis"] = (f"Done. Results in {out}\n{tail}" if r.returncode == 0
                                  else f"Analysis failed:\n{tail}")
                if r.returncode == 0:
                    os.startfile(out)
            except Exception as exc:
                st["analysis"] = f"Analysis failed: {exc}"

        def on_analyze():
            p = st["last"] or rec.path
            if not p or rec.recording:
                st["analysis"] = "Nothing to analyze yet (finish a recording first)."
                return
            threading.Thread(target=run_analysis, args=(Path(p),), daemon=True).start()

        def on_folder():
            rec.root.mkdir(parents=True, exist_ok=True)
            os.startfile(rec.root)

        start_b.configure(command=on_start)
        stop_b.configure(command=on_stop)
        analyze_b.configure(command=on_analyze)
        folder_b.configure(command=on_folder)

        def on_close():
            if rec.recording and not messagebox.askyesno(
                    "Recording in progress",
                    "A recording is running. Closing this window does NOT stop LabRecorder, but you "
                    "will lose the Stop button here. Close anyway?"):
                return
            top.destroy()
        top.protocol("WM_DELETE_WINDOW", on_close)

        def tick(s):
            snap["s"] = s
            ready = s["connect"] and s["detect"] and s["sync"]
            valid = bool(VALID_ID.match(pid.get().strip()))
            warns = []
            names = [n for n, _, _, _ in s["streams"]]
            if "FakeEEG" in names:
                warns.append("Test stream 'FakeEEG' is on the network and would be recorded.")
            dup = sorted({n for n in names if names.count(n) > 1})
            if dup:
                warns.append("Same stream name from two computers: " + ", ".join(dup)
                             + " (close the extra sender).")
            warn.configure(text="\n".join(warns))
            can = (ready or force.get()) and valid and not st["busy"] and not rec.recording
            start_b.configure(state="normal" if can else "disabled",
                              bg=GREEN if can else "#b7c9bc")
            stop_b.configure(state="normal" if rec.recording and not st["busy"] else "disabled",
                             bg=RED if rec.recording and not st["busy"] else "#d9b4af")
            analyze_b.configure(state="normal" if (st["last"] or rec.path) and not rec.recording else "disabled")
            if rec.recording:
                el = int(time.time() - rec.started_at)
                mk = s["marker_count"] - st["started_markers"]
                state.configure(text=f"●  RECORDING   {el // 60:02d}:{el % 60:02d}", fg=RED)
                detail.configure(text=f"file  {rec.size_mb():.1f} MB    game markers captured  {mk}\n{rec.path}")
                if not (s["connect"] and s["detect"]):
                    if not st["alerted"]:
                        st["alerted"] = True
                        beep(False)
                    warn.configure(fg=RED, text="A STREAM WENT QUIET during the recording: "
                                   + s["hint"] + "\n" + warn.cget("text"))
                else:
                    warn.configure(fg=AMBER)
            else:
                state.configure(text="Not recording" if not st["busy"] else "Working...", fg=GREY)
                detail.configure(text=(str(st["last"]) if st["last"] else ""))
                warn.configure(fg=AMBER)
                if not ready and not force.get():
                    st["msg"] = st["msg"] or "Start unlocks when CONNECT, DETECT and SYNC are all green."
            if not st["busy"] and not rec.recording and not st["msg"]:
                set_msg("Ready: enter the participant ID and press START." if ready else "", "#5f6368")
            analysis.configure(text=(st["msg"] + ("\n" if st["analysis"] else "") + st["analysis"]).strip(),
                               fg=st["msg_color"])
        return tick
    return build


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=DEFAULT_ROOT, help="where recordings go (default: the study raw/ folder)")
    ap.add_argument("--results", default=str(RESULTS), help="where analysis output goes")
    a = ap.parse_args()
    rec = LabRecorder(root=a.root)
    mon = sync_status.Monitor()
    mon.start()
    sync_status.run_window(mon, extra=build_panel(rec, Path(a.results)))


if __name__ == "__main__":
    main()
