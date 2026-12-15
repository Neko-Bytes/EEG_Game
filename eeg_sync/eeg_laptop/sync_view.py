"""EEG + Game Sync: restyled window (standard-library Tkinter only).

This file only draws the screen. It contains no LSL, sync or recording logic.
Run it directly to see it with sample data:
    python sync_view.py            ready
    python sync_view.py recording  recording in progress
    python sync_view.py fault      game PC lost
"""
import sys
import tkinter as tk
from tkinter import font as tkfont

BG, CARD, LINE = "#F3F5F7", "#FFFFFF", "#DCE1E7"
INK, MUTED, FIELD = "#17212B", "#5B6875", "#F8F9FB"
NAVY, NAVY_HI = "#1D3A5F", "#284D7C"
# state -> (strong colour for text and marks, pale background)
STATES = {
    "ok":   ("#1B7A46", "#E4F3EA"),
    "warn": ("#946000", "#FCF1D8"),
    "bad":  ("#B3261E", "#FBE6E4"),
    "idle": ("#5B6875", "#E9EDF1"),
}
MARKS = {"ok": "✓", "warn": "!", "bad": "×", "idle": "–"}


class FlatButton(tk.Label):
    """Flat button that keeps its colours on every platform."""

    def __init__(self, parent, text, command, bg, hover, font):
        super().__init__(parent, text=text, font=font, pady=11, takefocus=1,
                         highlightthickness=2, highlightbackground=CARD,
                         highlightcolor="#7FA6D6")
        self.command, self.bg, self.hover = command, bg, hover
        self.enabled = True
        for event in ("<Button-1>", "<Return>", "<space>"):
            self.bind(event, self._click)
        self.bind("<Enter>", lambda e: self.enabled and self.config(bg=self.hover))
        self.bind("<Leave>", lambda e: self.set_enabled(self.enabled))
        self.set_enabled(True)

    def _click(self, _event):
        if self.enabled:
            self.focus_set()
            self.command()

    def set_enabled(self, enabled):
        self.enabled = bool(enabled)
        self.config(bg=self.bg if enabled else "#E6EAEE",
                    fg="white" if enabled else "#75818D",
                    cursor="hand2" if enabled else "arrow",
                    takefocus=1 if enabled else 0)


class SyncView(tk.Frame):
    STEPS = [("connect", "Connect", "Game PC on network"),
             ("detect", "Detect", "EEG and game data"),
             ("sync", "Sync", "Clocks aligned"),
             ("eego", "eego recording", "Backup .cnt file")]
    STREAMS = [("eeg", "EEG amplifier"), ("telemetry", "Game telemetry"),
               ("markers", "Game markers"), ("events", "Game event log"),
               ("cnt", "eego recording (.cnt)")]
    DETAILS = [("source", "EEG source"), ("pc", "Game PC"),
               ("offset", "Clock offset"), ("jitter", "Jitter (limit 5 ms)"),
               ("marker", "Last game marker"), ("labrecorder", "LabRecorder")]

    def __init__(self, root, on_start, on_stop):
        super().__init__(root, bg=BG, padx=24, pady=20)
        self.pack(fill="both", expand=True)
        root.configure(bg=BG)
        family = next((f for f in ("Segoe UI", "Helvetica Neue", "Open Sans",
                                   "DejaVu Sans") if f in tkfont.families()),
                      "TkDefaultFont")
        self.f = {"title": (family, 17, "bold"), "head": (family, 12, "bold"),
                  "body": (family, 10), "bold": (family, 10, "bold"),
                  "small": (family, 9), "timer": (family, 24, "bold")}
        # Values your app reads
        self.participant = tk.StringVar()
        self.session = tk.StringVar(value="1")
        self.task = tk.StringVar(value="driving")
        self.force = tk.BooleanVar(value=False)

        self.columnconfigure(0, weight=3, uniform="c")
        self.columnconfigure(1, weight=2, uniform="c")
        self.rowconfigure(2, weight=1)
        self._header()
        self._steps()
        self._streams()
        self._details()
        self._recording(on_start, on_stop)

    # ---- building blocks -------------------------------------------------
    def _label(self, parent, text="", font="body", fg=INK, **kw):
        kw.setdefault("bg", parent["bg"])
        return tk.Label(parent, text=text, font=self.f[font], fg=fg,
                        anchor=kw.pop("anchor", "w"), **kw)

    def _card(self, title, **grid):
        card = tk.Frame(self, bg=CARD, padx=20, pady=16,
                        highlightthickness=1, highlightbackground=LINE)
        card.grid(sticky="nsew", **grid)
        self._label(card, title, "head").pack(fill="x", pady=(0, 8))
        return card

    def _header(self):
        bar = tk.Frame(self, bg=BG)
        bar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 16))
        left = tk.Frame(bar, bg=BG)
        left.pack(side="left", fill="x", expand=True)
        self._label(left, "EEG + Game Sync", "title").pack(fill="x")
        self.message = self._label(left, fg=MUTED)
        self.message.pack(fill="x")
        self.badge = self._label(bar, font="head", padx=18, pady=9)
        self.badge.pack(side="right")

    def _steps(self):
        strip = tk.Frame(self, bg=CARD, highlightthickness=1,
                         highlightbackground=LINE)
        strip.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 16))
        self.steps = {}
        for i, (key, name, hint) in enumerate(self.STEPS):
            strip.columnconfigure(i * 2, weight=1, uniform="s")
            if i:
                tk.Frame(strip, bg=LINE, width=1).grid(
                    row=0, column=i * 2 - 1, sticky="ns", pady=14)
            cell = tk.Frame(strip, bg=CARD, padx=16, pady=14)
            cell.grid(row=0, column=i * 2, sticky="ew")
            mark = self._label(cell, font="head", width=3, pady=5, anchor="center")
            mark.pack(side="left", padx=(0, 12))
            text = tk.Frame(cell, bg=CARD)
            text.pack(side="left", fill="x")
            self._label(text, name, "bold").pack(fill="x")
            state = self._label(text, font="bold")
            state.pack(fill="x")
            self._label(text, hint, "small", MUTED).pack(fill="x")
            self.steps[key] = (mark, state)

    def _streams(self):
        card = self._card("Streams", row=2, column=0, padx=(0, 16), pady=(0, 16))
        table = tk.Frame(card, bg=CARD)
        table.pack(fill="x")
        table.columnconfigure(1, weight=1)
        self.streams = {}
        for i, (key, name) in enumerate(self.STREAMS):
            tk.Frame(table, bg=LINE, height=1).grid(
                row=i * 2, column=0, columnspan=3, sticky="ew")
            self._label(table, name, "bold").grid(
                row=i * 2 + 1, column=0, sticky="w", pady=8)
            info = self._label(table, fg=MUTED)
            info.grid(row=i * 2 + 1, column=1, sticky="w", padx=16)
            tag = self._label(table, font="small", padx=9, pady=2)
            tag.grid(row=i * 2 + 1, column=2, sticky="e")
            self.streams[key] = (info, tag)

    def _details(self):
        card = self._card("Sync details", row=3, column=0, padx=(0, 16))
        grid = tk.Frame(card, bg=CARD)
        grid.pack(fill="x")
        self.details = {}
        for i, (key, name) in enumerate(self.DETAILS):
            grid.columnconfigure(i % 2, weight=1, uniform="d")
            cell = tk.Frame(grid, bg=CARD)
            cell.grid(row=i // 2, column=i % 2, sticky="ew", pady=5)
            self._label(cell, name, "small", MUTED).pack(fill="x")
            self.details[key] = self._label(cell, font="body")
            self.details[key].pack(fill="x")

    def _field(self, parent, name, var):
        box = tk.Frame(parent, bg=CARD)
        self._label(box, name, "small", MUTED).pack(fill="x", pady=(0, 3))
        edge = tk.Frame(box, bg="#B6C0CA", padx=1, pady=1)
        edge.pack(fill="x")
        inner = tk.Frame(edge, bg=FIELD, padx=9)
        inner.pack(fill="x")
        entry = tk.Entry(inner, textvariable=var, font=self.f["body"], width=8,
                         bg=FIELD, fg=INK, insertbackground=INK, relief="flat",
                         disabledbackground="#E9EDF1", disabledforeground=MUTED,
                         highlightthickness=0, bd=0)
        entry.bind("<FocusIn>", lambda e: edge.config(bg=NAVY))
        entry.bind("<FocusOut>", lambda e: edge.config(bg="#B6C0CA"))
        entry.pack(fill="x", ipady=6)
        self.entries.append(entry)
        return box

    def _recording(self, on_start, on_stop):
        card = self._card("Recording", row=2, column=1, rowspan=2)
        self.entries = []
        self._field(card, "Participant ID", self.participant).pack(
            fill="x", pady=(0, 12))
        row = tk.Frame(card, bg=CARD)
        row.pack(fill="x", pady=(0, 10))
        row.columnconfigure(0, weight=2)
        row.columnconfigure(1, weight=1)
        self._field(row, "Task", self.task).grid(row=0, column=0, sticky="ew",
                                                 padx=(0, 12))
        self._field(row, "Session", self.session).grid(row=0, column=1, sticky="ew")
        self.force_box = tk.Checkbutton(
            card, text="Record even if not ready", variable=self.force,
            font=self.f["body"], bg=CARD, fg=INK, activebackground=CARD,
            selectcolor=CARD, anchor="w", bd=0, highlightthickness=0)
        self.force_box.pack(fill="x")
        # Pinned to the bottom so the controls never scroll out of view
        foot = tk.Frame(card, bg=CARD)
        foot.pack(side="bottom", fill="x")
        self.timer = self._label(foot, "00:00:00", "timer", MUTED)
        self.timer.pack(fill="x")
        self.rec_note = self._label(foot, fg=MUTED, justify="left")
        self.rec_note.pack(fill="x", pady=(0, 12))
        self.rec_note.bind("<Configure>", lambda e: self.rec_note.config(
            wraplength=max(e.width - 4, 80)))
        self.start_btn = FlatButton(foot, "Start recording", on_start, NAVY,
                                    NAVY_HI, self.f["head"])
        self.start_btn.pack(fill="x", pady=(0, 6))
        self.stop_btn = FlatButton(foot, "Stop", on_stop, "#B3261E", "#CB3A31",
                                   self.f["head"])
        self.stop_btn.pack(fill="x")

    # ---- call these from your app ------------------------------------------
    def set_overall(self, state, badge, message):
        fg, bg = STATES[state]
        self.badge.config(text=f"{MARKS[state]}  {badge}", fg="white", bg=fg)
        self.message.config(text=message)

    def set_step(self, key, state, text):
        mark, label = self.steps[key]
        fg, bg = STATES[state]
        mark.config(text=MARKS[state], fg=fg, bg=bg)
        label.config(text=text, fg=fg)

    def set_stream(self, key, state, tag, info=""):
        info_label, tag_label = self.streams[key]
        fg, bg = STATES[state]
        info_label.config(text=info)
        tag_label.config(text=tag, fg=fg, bg=bg)

    def set_detail(self, key, text):
        self.details[key].config(text=text)

    def set_recording(self, active, can_start=False, note="", seconds=0):
        h, rest = divmod(int(seconds), 3600)
        self.timer.config(text=f"{h:02d}:{rest // 60:02d}:{rest % 60:02d}",
                          fg="#B3261E" if active else MUTED)
        self.rec_note.config(text=note)
        self.start_btn.set_enabled(can_start and not active)
        self.stop_btn.set_enabled(active)
        for widget in (*self.entries, self.force_box):
            widget.config(state="disabled" if active else "normal")
        for entry in self.entries:
            entry.master.config(bg="#E9EDF1" if active else FIELD)


def demo(mode="ready"):
    root = tk.Tk()
    root.title("EEG + Game Sync (sample data)")
    run = {"on": mode == "recording", "sec": 754 if mode == "recording" else 0}

    def refresh(*_):
        pid, ok = view.participant.get().strip(), mode != "fault"
        if run["on"]:
            note = f"Recording {pid}, session {view.session.get()}"
        elif not pid:
            note = "Enter a participant ID to start."
        elif not ok and not view.force.get():
            note = "Reconnect the game PC to start."
        else:
            note = "Ready to record."
        view.set_recording(run["on"], bool(pid) and (ok or view.force.get()),
                           note, run["sec"])

    def start():
        run.update(on=True, sec=0)
        refresh()

    def stop():
        run["on"] = False
        refresh()

    def tick():
        if run["on"]:
            run["sec"] += 1
            refresh()
        root.after(1000, tick)

    view = SyncView(root, start, stop)
    if mode == "recording":
        view.participant.set("P07")
    for var in (view.participant, view.force):
        var.trace_add("write", refresh)
    lost, rec = mode == "fault", mode == "recording"
    if rec:
        view.set_overall("ok", "Ready", "All streams found and clocks aligned.")
    elif lost:
        view.set_overall("bad", "Not ready", "Game PC not found. Check that it is on and on the same network.")
    else:
        view.set_overall("ok", "Ready", "In LabRecorder: press Update, tick the 4 streams, then Start.")
    view.set_step("connect", "bad" if lost else "ok", "Not found" if lost else "Connected")
    view.set_step("detect", "warn" if lost else "ok", "EEG only" if lost else "Detected")
    view.set_step("sync", "idle" if lost else "ok", "Waiting" if lost else "Synced")
    view.set_step("eego", "ok" if rec else "warn", "Recording" if rec else "Not recording")
    view.set_stream("eeg", "ok", "Live", "517 Hz, MININT-BOKLNOF")
    if lost:
        for key in ("telemetry", "markers", "events"):
            view.set_stream(key, "bad", "Missing")
    else:
        view.set_stream("telemetry", "ok", "Live", "30 Hz, DESKTOP-LH0OK1A")
        view.set_stream("markers", "warn", "No data yet", "Stream found")
        view.set_stream("events", "warn", "No data yet", "Stream found")
    view.set_stream("cnt", "ok" if rec else "warn", "Recording" if rec else "Off",
                    "" if rec else "Press Record in eego")
    for key, text in {"source": "Real eego amplifier",
                      "pc": "–" if lost else "DESKTOP-LH0OK1A",
                      "offset": "–" if lost else "-2450212.2 ms",
                      "jitter": "–" if lost else "0.03 ms",
                      "marker": "–" if lost else "COLLISION_OBJECT, 32 s ago",
                      "labrecorder": "Open"}.items():
        view.set_detail(key, text)
    refresh()
    root.update_idletasks()
    w, h = max(980, root.winfo_reqwidth()), root.winfo_reqheight()
    root.geometry(f"{w}x{h}")
    root.minsize(root.winfo_reqwidth(), h)
    root.after(1000, tick)
    root.mainloop()


if __name__ == "__main__":
    demo(sys.argv[1] if len(sys.argv) > 1 else "ready")
