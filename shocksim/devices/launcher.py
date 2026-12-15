"""The launcher: a normal Windows window (Tk) with tabs, drop-downs, sliders and switches
for every setting, a hint under each, tooltips on hover, and a big Start button.

    choice, player = Launcher(model).run(player)    # START or QUIT

What the settings mean (options, recommended values, warnings) comes from
core/launcher_model.py; this file only draws it and reports the choices.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from tkinter import ttk
from typing import Any

from ..config import PlayerSettings
from ..core.launcher_model import WARN, Choice, Control, LauncherModel, Slider, Toggle
from ..core.lsl_status import OFF, READY, LslStatus

START, QUIT = "start", "quit"

TITLE = "EEG Drive"
GREEN = "#2e7d32"
ORANGE = "#c25e00"
GREY = "#5f6368"
RED = "#c62828"
STATUS_COLORS = {OFF: RED, READY: GREEN}  # anything else (waiting) is ORANGE
STATUS_EVERY_MS = 1000


def _dpi_aware() -> None:
    """Sharp text on scaled Windows screens (else Tk is drawn blurry)."""
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # type: ignore[attr-defined]
    except Exception:
        pass


class Tooltip:
    """A small yellow note that appears while the mouse rests on a widget."""

    def __init__(self, widget: tk.Widget, text: str) -> None:
        self.widget = widget
        self.text = text
        self._tip: tk.Toplevel | None = None
        widget.bind("<Enter>", self._show, add="+")
        widget.bind("<Leave>", self._hide, add="+")

    def _show(self, _event: Any = None) -> None:
        if self._tip is not None or not self.text:
            return
        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self._tip = tip = tk.Toplevel(self.widget)
        tip.wm_overrideredirect(True)
        tip.wm_geometry(f"+{x}+{y}")
        tk.Label(
            tip,
            text=self.text,
            background="#fff8d6",
            relief="solid",
            borderwidth=1,
            wraplength=420,
            justify="left",
            padx=8,
            pady=5,
        ).pack()

    def _hide(self, _event: Any = None) -> None:
        if self._tip is not None:
            self._tip.destroy()
            self._tip = None


class Launcher:
    def __init__(self, model: LauncherModel, status: Callable[[], LslStatus] | None = None) -> None:
        self.model = model
        self._status = status
        self._lsl_dot: tk.Label | None = None
        self._lsl_text: ttk.Label | None = None
        self._player: PlayerSettings | None = None
        self._choice = QUIT
        self._root: tk.Tk | None = None
        self._notes: dict[str, ttk.Label] = {}
        self._vars: dict[str, tk.Variable] = {}
        self._tab = 0

    def run(self, player: PlayerSettings) -> tuple[str, PlayerSettings]:
        """Show the window until Start or Quit (or closing it). Returns the choice and the
        settings as they are then."""
        _dpi_aware()
        self._player = player
        self._choice = QUIT
        root = self._root = tk.Tk()
        root.title(TITLE)
        root.minsize(760, 560)
        root.protocol("WM_DELETE_WINDOW", self._quit)
        root.bind("<Return>", lambda _e: self._start())
        style = ttk.Style(root)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Title.TLabel", font=("Segoe UI", 20, "bold"))
        style.configure("Note.TLabel", font=("Segoe UI", 9), foreground=GREY)
        style.configure("Warn.TLabel", font=("Segoe UI", 9, "bold"), foreground=ORANGE)
        style.configure("Ok.TLabel", font=("Segoe UI", 9), foreground=GREEN)
        style.configure("Big.TButton", font=("Segoe UI", 13, "bold"), padding=(22, 10))
        style.configure("TNotebook.Tab", font=("Segoe UI", 11), padding=(16, 6))
        style.configure("TLabel", font=("Segoe UI", 11))
        style.configure("TCheckbutton", font=("Segoe UI", 11))
        self._build()
        self._tick_status()
        root.update_idletasks()
        w, h = 820, 600
        x = (root.winfo_screenwidth() - w) // 2
        y = (root.winfo_screenheight() - h) // 3
        root.geometry(f"{w}x{h}+{x}+{y}")
        root.lift()
        root.focus_force()
        root.mainloop()
        assert self._player is not None
        return self._choice, self._player

    def _tick_status(self) -> None:
        """Refresh the LSL light (green = EEG seen and recorder connected, amber = waiting,
        red = LSL not working) once a second while the window is open."""
        root = self._root
        if root is None or self._status is None:
            return
        if self._lsl_dot is not None and self._lsl_text is not None:
            st = self._status()
            self._lsl_dot.configure(fg=STATUS_COLORS.get(st.level(), ORANGE))
            self._lsl_text.configure(text=st.text())
        root.after(STATUS_EVERY_MS, self._tick_status)

    # building --------------------------------------------------------------------------

    def _build(self) -> None:
        """(Re)draw everything from the model; called again when the map changes."""
        root = self._root
        assert root is not None and self._player is not None
        for child in root.winfo_children():
            child.destroy()
        self._notes.clear()
        self._vars.clear()
        p = self._player

        head = ttk.Frame(root, padding=(20, 14, 20, 4))
        head.pack(fill="x")
        ttk.Label(head, text=TITLE, style="Title.TLabel").pack(side="left")
        ttk.Label(
            head,
            text="Choose your settings, then press Start (Esc while driving pauses).",
            style="Note.TLabel",
        ).pack(side="left", padx=16, pady=(8, 0))

        if self._status is not None:
            row = ttk.Frame(root, padding=(20, 0, 20, 0))
            row.pack(fill="x")
            self._lsl_dot = tk.Label(row, text="●", font=("Segoe UI", 16))
            self._lsl_dot.pack(side="left")
            self._lsl_text = ttk.Label(row, text="", font=("Segoe UI", 11, "bold"))
            self._lsl_text.pack(side="left", padx=6)

        book = ttk.Notebook(root)
        book.pack(fill="both", expand=True, padx=16, pady=8)
        for name, controls in self.model.tabs(p):
            page = ttk.Frame(book, padding=(18, 16))
            page.columnconfigure(1, weight=1)
            book.add(page, text=f"  {name}  ")
            for row, control in enumerate(controls):
                self._add(page, row, control)
            if name == "Traffic":
                reset = ttk.Button(page, text="Use recommended traffic", command=self._recommended)
                reset.grid(row=len(controls) * 2, column=1, sticky="w", pady=(14, 0))
                Tooltip(reset, "The densest traffic measured to stay smooth on this map.")
        book.select(min(self._tab, len(book.tabs()) - 1))
        book.bind("<<NotebookTabChanged>>", lambda _e: self._remember_tab(book))

        foot = ttk.Frame(root, padding=(20, 6, 20, 16))
        foot.pack(fill="x")
        # plain tk buttons: the themed ttk button showed no text on this PC
        start = tk.Button(
            foot,
            text="Start driving",
            command=self._start,
            font=("Segoe UI", 14, "bold"),
            bg="#2e7d32",
            fg="white",
            activebackground="#1b5e20",
            activeforeground="white",
            padx=24,
            pady=8,
        )
        start.pack(side="right")
        tk.Button(
            foot, text="Quit", command=self._quit, font=("Segoe UI", 12), padx=14, pady=6
        ).pack(side="right", padx=12)
        self._warning = ttk.Label(foot, text="", style="Warn.TLabel", wraplength=480)
        self._warning.pack(side="left", fill="x", expand=True)
        self._refresh_notes()

    def _add(self, page: ttk.Frame, row: int, control: Control) -> None:
        assert self._player is not None
        value = getattr(self._player, control.key)
        r = row * 2
        if isinstance(control, Toggle):
            var: tk.Variable = tk.BooleanVar(value=value)
            widget: tk.Widget = ttk.Checkbutton(
                page,
                text=control.label,
                variable=var,
                command=lambda k=control.key, v=var: self._set(k, bool(v.get())),
            )
            widget.grid(row=r, column=0, columnspan=2, sticky="w", pady=(10, 0))
        else:
            label = ttk.Label(page, text=control.label)
            label.grid(row=r, column=0, sticky="w", padx=(0, 18), pady=(10, 0))
            Tooltip(label, control.tooltip)
            if isinstance(control, Choice):
                texts = [t for _, t in control.options]
                values = [v for v, _ in control.options]
                shown = texts[values.index(value)] if value in values else str(value)
                var = tk.StringVar(value=shown)
                widget = ttk.Combobox(
                    page, textvariable=var, values=texts, state="readonly", width=46
                )
                widget.bind(
                    "<<ComboboxSelected>>",
                    lambda _e, k=control.key, v=var, vs=values, ts=texts: self._set(
                        k, vs[ts.index(v.get())]
                    ),
                )
                widget.grid(row=r, column=1, sticky="w", pady=(10, 0))
            else:
                assert isinstance(control, Slider)
                var = tk.IntVar(value=value)
                box = ttk.Frame(page)
                box.grid(row=r, column=1, sticky="we", pady=(10, 0))
                shown = ttk.Label(box, text=str(value), width=4, anchor="e")
                scale = ttk.Scale(
                    box, from_=control.low, to=control.high, orient="horizontal", length=380
                )
                scale.set(value)  # before the callback: building must not change a setting
                scale.configure(
                    command=lambda raw, k=control.key, c=control, v=var, s=shown: self._slide(
                        k, c, v, s, raw
                    )
                )
                scale.pack(side="left")
                shown.pack(side="left", padx=8)
                widget = scale
        Tooltip(widget, control.tooltip)
        self._vars[control.key] = var
        note = ttk.Label(page, text="", style="Note.TLabel")
        note.grid(row=r + 1, column=1, sticky="w")
        self._notes[control.key] = note

    # reacting --------------------------------------------------------------------------

    def _slide(
        self, key: str, control: Slider, var: tk.Variable, shown: ttk.Label, raw: str
    ) -> None:
        step = control.step
        value = int(round(float(raw) / step) * step)
        value = max(control.low, min(control.high, value))
        if var.get() != value:
            var.set(value)
        shown.configure(text=str(value))
        assert self._player is not None
        if getattr(self._player, key) != value:
            self._set(key, value)

    def _set(self, key: str, value: Any) -> None:
        assert self._player is not None
        before = self._player
        self._player = self.model.change(before, key, value)
        if key == "map" and self._player.map != before.map:
            self._build()  # start places and traffic are the new map's
        else:
            self._refresh_notes()

    def _recommended(self) -> None:
        assert self._player is not None
        self._player = self.model.recommended(self._player)
        self._build()

    def _refresh_notes(self) -> None:
        assert self._player is not None
        for key, label in self._notes.items():
            text, level = self.model.note(self._player, key)
            label.configure(text=text, style="Warn.TLabel" if level == WARN else "Ok.TLabel")
        problems = self.model.problems(self._player)
        self._warning.configure(
            text=("Heads-up: " + problems[0]) if problems else "",
        )

    def _remember_tab(self, book: ttk.Notebook) -> None:
        try:
            self._tab = book.index(book.select())
        except tk.TclError:
            pass

    def _start(self) -> None:
        self._choice = START
        self._close()

    def _quit(self) -> None:
        self._choice = QUIT
        self._close()

    def _close(self) -> None:
        if self._root is not None:
            self._root.destroy()
            self._root = None
