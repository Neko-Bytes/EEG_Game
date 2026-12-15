"""
Live status window for the EEG + driving-game sync.  Run it on the EEG laptop.

    python sync_status.py            # window
    python sync_status.py --text     # same checks printed to the console (no window)

Three steps, each turns green when it is true:
  1 CONNECT  the game PC is on the network and its LSL streams are visible
  2 DETECT   data is actually flowing: EEG amplifier AND the game's markers/telemetry
  3 SYNC     the two PCs' clocks are measured and stable, so timelines line up

It only listens (never writes to the streams), so it is safe to leave open while
LabRecorder records.  Needs:  pip install pylsl   (tkinter ships with Python)
"""

import argparse
import socket
import statistics
import threading
import time

from pylsl import StreamInlet, local_clock, resolve_streams

GAME_STREAMS = ("DrivingGameMarkers", "DrivingGameLog", "DrivingGameTelemetry")
FLOW_TIMEOUT_S = 3.0      # no data for this long -> stream counts as "not flowing"
SYNC_JITTER_MS = 5.0      # clock offset must be stable within this to count as synced
LABRECORDER_PORT = 22345  # LabRecorder remote-control port (RCSEnabled)


EEGO_REC_DIR = r"C:\Users\neuro\Documents\Eego\recording"
REC_ACTIVE_S = 6.0   # a recording file changed within this many seconds = eego is recording


class EegoRecWatcher:
    """Is eego writing a recording (.cnt) right now?  eego has no API, so we watch its
    recording folder: a file that is created or grows while we watch means 'recording'."""

    def __init__(self, folder=EEGO_REC_DIR):
        self.folder = folder
        self.t0 = time.time()
        self.seen = {}        # path -> (size, last time we saw it change)
        self.current = None   # newest file that changed while we watched
        self.known = False
        self.result = dict(state="unknown", file="", size_mb=0.0, age=None)

    def poll(self):
        import os
        now = time.time()
        try:
            names = [e for e in os.scandir(self.folder) if e.is_file() and e.name.lower().endswith(".cnt")]
        except OSError:
            self.result = dict(state="unknown", file="", size_mb=0.0, age=None)
            return
        for e in names:
            try:
                st = os.stat(e.path)  # real size even while eego holds the file open
            except OSError:
                continue
            size, mtime = st.st_size, st.st_mtime
            prev = self.seen.get(e.path)
            if prev is None:
                # first look: only counts as a live recording if it is clearly fresh
                self.seen[e.path] = (size, now if (now - mtime) < REC_ACTIVE_S or (mtime > self.t0) else 0.0)
            elif size != prev[0] or mtime > self.t0 and (now - mtime) < REC_ACTIVE_S:
                self.seen[e.path] = (size, now)
            if self.seen[e.path][1] and (self.current is None or self.seen[e.path][1] >= self.seen.get(self.current, (0, 0))[1]):
                self.current = e.path
        if self.current and self.current in self.seen:
            size, changed = self.seen[self.current]
            age = now - changed
            state = "recording" if age < REC_ACTIVE_S else "idle"
            self.result = dict(state=state, file=os.path.basename(self.current),
                               size_mb=size / 1e6, age=age)
        else:
            self.result = dict(state="idle", file="", size_mb=0.0, age=None)


class Monitor(threading.Thread):
    """Background thread: finds streams, pulls data, measures clock offsets."""

    def __init__(self, eego_dir=EEGO_REC_DIR):
        super().__init__(daemon=True)
        self.eego = EegoRecWatcher(eego_dir)
        self.lock = threading.Lock()
        self.me = socket.gethostname()
        self.inlets = {}      # uid -> dict(inlet, info, last_data, rate, count, offsets)
        self.seen = {}        # uid -> info (current resolve result)
        self.last_marker = ("", 0.0)   # (text, local time received)
        self.marker_count = 0
        self.idle_eego = False
        self.labrecorder = False
        self.running = True

    # ---- helpers --------------------------------------------------------
    def _is_eeg(self, info):
        return (info.type().lower() == "eeg" and info.channel_count() > 0
                and not info.name().startswith("DrivingGame"))

    def _port_open(self, port):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return True
        except OSError:
            return False

    # ---- main loop ------------------------------------------------------
    def run(self):
        last_lr = 0.0
        while self.running:
            try:
                infos = resolve_streams(0.7)
            except Exception:
                infos = []
            now = time.time()
            self.eego.poll()
            with self.lock:
                self.seen = {i.uid(): i for i in infos}
                self.idle_eego = any(i.type().lower() == "idle" for i in infos)
                for uid, info in self.seen.items():
                    if uid in self.inlets:
                        continue
                    if info.name() in GAME_STREAMS or self._is_eeg(info):
                        try:
                            self.inlets[uid] = dict(
                                inlet=StreamInlet(info, max_buflen=20, recover=False),
                                info=info, last_data=0.0, rate=0.0, count=0,
                                offsets=[], t_prev=now)
                        except Exception:
                            pass
                for uid in [u for u in self.inlets if u not in self.seen]:
                    try:
                        self.inlets[uid]["inlet"].close_stream()
                    except Exception:
                        pass
                    del self.inlets[uid]
                items = list(self.inlets.items())
            if now - last_lr > 3:
                self.labrecorder = self._port_open(LABRECORDER_PORT)
                last_lr = now
            for uid, d in items:
                self._pull(d, time.time())

    def _pull(self, d, now):
        inlet, info = d["inlet"], d["info"]
        try:
            if info.channel_format() == 3:   # cf_string: markers
                samples, _ = inlet.pull_chunk(0.0, max_samples=256)
                n = len(samples)
                if n:
                    with self.lock:
                        if info.name() == "DrivingGameMarkers":
                            self.last_marker = (samples[-1][0], now)
                            self.marker_count += n
            else:
                _, ts = inlet.pull_chunk(0.0, max_samples=4096)
                n = len(ts)
            dt = max(now - d["t_prev"], 1e-3)
            with self.lock:
                if n:
                    d["last_data"] = now
                    d["count"] += n
                    d["rate"] = 0.6 * d["rate"] + 0.4 * (n / dt) if d["rate"] else n / dt
                elif now - d["last_data"] > FLOW_TIMEOUT_S:
                    d["rate"] = 0.0
                d["t_prev"] = now
            off = inlet.time_correction(0.3) * 1000.0
            with self.lock:
                d["offsets"] = (d["offsets"] + [off])[-12:]
        except Exception:
            pass

    # ---- snapshot for the UI -------------------------------------------
    def snapshot(self):
        now = time.time()
        with self.lock:
            rows = {}
            for uid, d in self.inlets.items():
                info = d["info"]
                key = info.name() if info.name() in GAME_STREAMS else "EEG"
                flowing = d["last_data"] and now - d["last_data"] < FLOW_TIMEOUT_S
                rows[key] = dict(name=info.name(), host=info.hostname(),
                                 flowing=bool(flowing), rate=d["rate"],
                                 nominal=info.nominal_srate(), offsets=list(d["offsets"]),
                                 channels=info.channel_count(), source=info.source_id())
            game_hosts = {r["host"] for k, r in rows.items() if k in GAME_STREAMS}
            visible_game = [i.name() for i in self.seen.values() if i.name() in GAME_STREAMS]
            marker, mtime = self.last_marker
            snap = dict(rows=rows, visible_game=visible_game,
                        game_hosts=sorted(game_hosts), me=self.me,
                        idle_eego=self.idle_eego, labrecorder=self.labrecorder,
                        marker=marker, marker_age=(now - mtime) if mtime else None,
                        marker_count=self.marker_count, eego_rec=dict(self.eego.result),
                        streams=[(i.name(), i.hostname(), i.type(), i.channel_count())
                                 for i in self.seen.values()])
        return evaluate(snap)


def evaluate(s):
    """Turn raw facts into the three step states + a plain-language hint."""
    rows = s["rows"]
    eeg = rows.get("EEG")
    game_rows = [rows[k] for k in GAME_STREAMS if k in rows]

    eeg_kind = "none"
    if eeg:
        nm, src = eeg["name"], (eeg.get("source") or "")
        eeg_kind = ("fake" if "fake" in nm.lower() or "fake" in src.lower()
                    else "real" if nm.upper().startswith("EE") else "unknown")

    connect = len(s["visible_game"]) > 0
    same_pc = connect and set(s["game_hosts"] or [s["me"]]) <= {s["me"]}
    eeg_ok = bool(eeg and eeg["flowing"])
    mk = rows.get("DrivingGameMarkers")
    tele = rows.get("DrivingGameTelemetry")
    game_ok = bool(tele and tele["flowing"]) or bool(mk and (s["marker_age"] is not None))
    # markers are irregular, so a live telemetry stream (30 Hz) is the real "game is running" signal
    detect = eeg_ok and bool(tele and tele["flowing"])

    offs = []
    for r in [eeg] + game_rows:
        if r and len(r["offsets"]) >= 3:
            offs.append(r["offsets"])
    jitter = max((statistics.pstdev(o) for o in offs), default=None)
    clock_offset = None
    if tele and tele["offsets"]:
        clock_offset = statistics.median(tele["offsets"])
    sync = detect and len(offs) >= 2 and jitter is not None and jitter <= SYNC_JITTER_MS

    if not connect:
        hint = ("Game PC not found. On the gaming PC start the game (or "
                "`python tools/recording_test.py --seconds 60`). Check both PCs "
                "are on the same switch and the LSL firewall rules are on.")
    elif not eeg_ok:
        hint = ("Game is visible. EEG is not streaming: in eego choose Acquire, "
                "enter the participant, and open the impedance view."
                if s["idle_eego"] else
                "Game is visible. No EEG stream: open the eego app and start Acquire.")
    elif not (tele and tele["flowing"]):
        hint = "EEG is live. The game's telemetry is not flowing yet: start the drive."
    elif not sync:
        hint = "Both live. Measuring clock offset between the two PCs... (a few seconds)"
    else:
        hint = ("All good. Open LabRecorder, press Update, tick the 4 streams, "
                "press Start, then start the drive."
                if not s["labrecorder"] else
                "All good. LabRecorder is open: Update, tick the 4 streams, Start.")
    return dict(s, eeg_kind=eeg_kind, connect=connect, detect=detect, sync=sync, same_pc=same_pc,
                jitter=jitter, clock_offset=clock_offset, hint=hint,
                eeg=eeg, tele=tele, mk=mk, eeg_ok=eeg_ok, game_ok=game_ok)


# --------------------------------------------------------------------------
def run_text(mon):
    while True:
        s = mon.snapshot()
        f = lambda b: "OK " if b else "-- "
        print(f"[{time.strftime('%H:%M:%S')}] CONNECT {f(s['connect'])}DETECT {f(s['detect'])}"
              f"SYNC {f(s['sync'])} | EEG {s['eeg']['rate']:.0f} Hz" if s["eeg"] else
              f"[{time.strftime('%H:%M:%S')}] CONNECT {f(s['connect'])}DETECT {f(s['detect'])}"
              f"SYNC {f(s['sync'])} | EEG none", end="")
        print(f" | game host {','.join(s['game_hosts']) or 'none'}"
              f" | offset {s['clock_offset'] if s['clock_offset'] is None else round(s['clock_offset'], 2)} ms"
              f" | eego rec {s['eego_rec']['state']} {s['eego_rec']['size_mb']:.1f}MB"
              f" | last marker {s['marker'] or '-'} | {s['hint']}", flush=True)
        time.sleep(1.5)


def run_window(mon, extra=None):
    """extra(root, GREEN, AMBER, RED, beep) -> callable(snapshot) adds a panel under the status."""
    import tkinter as tk
    try:
        import winsound
        beep = lambda ok: winsound.Beep(1200 if ok else 500, 250 if ok else 500)
    except Exception:
        beep = lambda ok: None

    GREEN, AMBER, RED, GREY = "#2e9e4f", "#e0a100", "#c0392b", "#9aa0a6"
    root = tk.Tk()
    root.title("EEG + Game sync status")
    want_h = 560 if not extra else 840
    root.geometry(f"640x{min(want_h, max(400, root.winfo_screenheight() - 90))}+40+20")
    root.configure(bg="white")
    root.attributes("-topmost", True)

    # scrollable body: the window can be shorter than the content (mouse wheel or scrollbar)
    canvas = tk.Canvas(root, bg="white", highlightthickness=0)
    vbar = tk.Scrollbar(root, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=vbar.set)
    vbar.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)
    body = tk.Frame(canvas, bg="white")
    body_id = canvas.create_window((0, 0), window=body, anchor="nw")
    body.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.bind("<Configure>", lambda e: canvas.itemconfigure(body_id, width=e.width))
    root.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(-1 * (e.delta // 120), "units"))

    banner = tk.Label(body, text="Starting...", font=("Segoe UI", 20, "bold"),
                      fg="white", bg=GREY, pady=14)
    banner.pack(fill="x")
    hint = tk.Label(body, text="", font=("Segoe UI", 11), bg="white", fg="#202124",
                    wraplength=580, justify="left", pady=10)
    hint.pack(fill="x", padx=16)

    steps = tk.Frame(body, bg="white")
    steps.pack(fill="x", padx=16, pady=4)
    step_w = {}
    for i, (key, title, sub) in enumerate([
            ("connect", "1  CONNECT", "game PC found on network"),
            ("detect", "2  DETECT", "EEG + game data flowing"),
            ("sync", "3  SYNC", "clocks aligned"),
            ("eego", "4  EEGO REC", "eego recording")]):
        box = tk.Frame(steps, bg="white", highlightthickness=2, highlightbackground=GREY)
        box.grid(row=0, column=i, padx=5, sticky="nsew")
        steps.columnconfigure(i, weight=1)
        dot = tk.Label(box, text="●", font=("Segoe UI", 30), fg=GREY, bg="white")
        dot.pack(pady=(8, 0))
        tk.Label(box, text=title, font=("Segoe UI", 12, "bold"), bg="white").pack()
        tk.Label(box, text=sub, font=("Segoe UI", 9), fg="#5f6368", bg="white").pack(pady=(0, 4))
        state = tk.Label(box, text="waiting", font=("Segoe UI", 10, "bold"), fg=GREY, bg="white")
        state.pack(pady=(0, 8))
        step_w[key] = (box, dot, state)

    table = tk.Frame(body, bg="white")
    table.pack(fill="x", padx=16, pady=(12, 0))
    tk.Label(table, text="Streams", font=("Segoe UI", 11, "bold"), bg="white").grid(
        row=0, column=0, sticky="w", columnspan=3)
    names = [("EEG", "EEG amplifier (eego)"), ("DrivingGameTelemetry", "Game telemetry"),
             ("DrivingGameMarkers", "Game markers"), ("DrivingGameLog", "Game event log"),
             ("EEGO_REC", "eego recording (.cnt)")]
    srow = {}
    for r, (key, label) in enumerate(names, start=1):
        d = tk.Label(table, text="●", font=("Segoe UI", 14), fg=GREY, bg="white")
        d.grid(row=r, column=0, sticky="w")
        tk.Label(table, text=label, font=("Segoe UI", 10), bg="white").grid(row=r, column=1, sticky="w", padx=6)
        v = tk.Label(table, text="not found", font=("Segoe UI", 10), fg="#5f6368", bg="white")
        v.grid(row=r, column=2, sticky="w", padx=6)
        srow[key] = (d, v)

    info = tk.Label(body, text="", font=("Consolas", 10), bg="#f1f3f4", fg="#202124",
                    justify="left", anchor="w", padx=10, pady=8)
    info.pack(fill="x", padx=16, pady=14)

    extra_tick = extra(body, GREEN, AMBER, RED, beep) if extra else None
    prev = {"all": None}

    def paint(box_dot_state, ok, label_ok, label_no):
        box, dot, st = box_dot_state
        c = GREEN if ok else GREY
        box.configure(highlightbackground=c)
        dot.configure(fg=c)
        st.configure(text=label_ok if ok else label_no, fg=c)

    def tick():
        s = mon.snapshot()
        paint(step_w["connect"], s["connect"], "connected", "waiting")
        paint(step_w["detect"], s["detect"], "detected", "waiting")
        paint(step_w["sync"], s["sync"], "synced", "waiting")
        er = s["eego_rec"]["state"]
        ebox, edot, est = step_w["eego"]
        ec = GREEN if er == "recording" else (AMBER if er == "idle" else GREY)
        ebox.configure(highlightbackground=ec)
        edot.configure(fg=ec)
        est.configure(fg=ec, text={"recording": "recording", "idle": "not recording"}.get(er, "no folder"))
        for key, (d, v) in srow.items():
            if key == "EEGO_REC":
                er = s["eego_rec"]
                if er["state"] == "recording":
                    d.configure(fg=GREEN)
                    v.configure(text=f"RECORDING  {er['file']}  {er['size_mb']:.1f} MB", fg="#202124")
                elif er["state"] == "idle":
                    d.configure(fg=AMBER)
                    v.configure(text="NOT recording: press Record in eego (backup copy)", fg="#5f6368")
                else:
                    d.configure(fg=GREY)
                    v.configure(text="eego recording folder not found", fg="#5f6368")
                continue
            r = s["rows"].get(key)
            vis = key in s["visible_game"] or (key == "EEG" and r)
            if r and r["flowing"]:
                d.configure(fg=GREEN)
                tag = ""
                if key == "EEG":
                    tag = {"fake": "   FAKE TEST SIGNAL, not your amplifier",
                           "real": "   REAL eego amplifier",
                           "unknown": "   (unknown source)"}[s["eeg_kind"]]
                v.configure(text=(f"{r['rate']:.0f} Hz" if key != "DrivingGameMarkers" and key != "DrivingGameLog"
                                  else "live") + f"  ({r['host']})" + tag,
                            fg=(RED if key == "EEG" and s["eeg_kind"] == "fake" else "#202124"))
            elif vis:
                d.configure(fg=AMBER)
                v.configure(text="found, no data yet" if r else "found", fg="#5f6368")
            else:
                d.configure(fg=GREY)
                v.configure(text="not found", fg="#5f6368")
        allok = s["connect"] and s["detect"] and s["sync"]
        if allok and s["eeg_kind"] == "fake":
            banner.configure(text="TEST MODE: EEG is FAKE", bg=AMBER)
        elif allok:
            banner.configure(text="READY: connected, detected, synced", bg=GREEN)
        elif s["connect"] or s["eeg_ok"]:
            banner.configure(text="ALMOST: waiting for the rest", bg=AMBER)
        else:
            banner.configure(text="NOT CONNECTED", bg=RED)
        hint.configure(text=s["hint"])
        off = "-" if s["clock_offset"] is None else f"{s['clock_offset']:+.1f} ms"
        jit = "-" if s["jitter"] is None else f"{s['jitter']:.2f} ms"
        age = "-" if s["marker_age"] is None else f"{s['marker_age']:.0f} s ago"
        pc = ("this laptop (test mode)" if s["same_pc"] else ", ".join(s["game_hosts"]) or "-")
        info.configure(text=(
            f"EEG source         {({'real':'REAL eego amplifier','fake':'FAKE test signal','unknown':'unknown','none':'none'})[s['eeg_kind']]}\n"
            f"Game PC            {pc}\n"
            f"Clock offset       {off}   (jitter {jit}, must be < {SYNC_JITTER_MS:.0f} ms)\n"
            f"Last game marker   {s['marker'] or '-'}  ({age}),  {s['marker_count']} so far\n"
            f"LabRecorder        {'open' if s['labrecorder'] else 'not open'}"))
        if prev["all"] is not None and prev["all"] != allok:
            beep(allok)
        prev["all"] = allok
        if extra_tick:
            extra_tick(s)
        root.title(("READY" if allok else "NOT READY") + " - EEG + Game sync")
        root.after(700, tick)

    tick()
    root.mainloop()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--text", action="store_true", help="console output instead of a window")
    ap.add_argument("--eego-dir", default=EEGO_REC_DIR, help="folder where eego writes its recordings")
    a = ap.parse_args()
    m = Monitor(a.eego_dir)
    m.start()
    try:
        (run_text if a.text else run_window)(m)
    except KeyboardInterrupt:
        pass
