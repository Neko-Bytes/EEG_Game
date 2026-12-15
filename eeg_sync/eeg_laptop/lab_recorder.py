"""
Controls LabRecorder from Python through its remote-control socket (port 22345), so the
study app can start and stop the recording with one button.

LabRecorder must have RCSEnabled=1 (set in C:\\LSL\\LabRecorder\\LabRecorder.cfg, already done).
Files are written by LabRecorder as  <root>/sub-<P>/ses-<S>/eeg/sub-<P>_ses-<S>_task-<T>_run-<R>_eeg.xdf
"""

import json
import re
import socket
import subprocess
import time
from pathlib import Path

DEFAULT_EXE = r"C:\LSL\LabRecorder\LabRecorder.exe"
DEFAULT_ROOT = "C:/DrivingEEG_Study/raw/"
PORT = 22345
VALID_ID = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


class RecorderError(Exception):
    pass


class LabRecorder:
    def __init__(self, root=DEFAULT_ROOT, exe=DEFAULT_EXE, port=PORT):
        self.root = Path(root)
        self.exe = exe
        self.port = port
        self.proc = None          # only set if WE launched it
        self.started_at = None
        self.path = None          # xdf path of the current/last recording
        self.recording = False

    # ---- connection ---------------------------------------------------------
    def is_up(self):
        try:
            with socket.create_connection(("127.0.0.1", self.port), timeout=0.3):
                return True
        except OSError:
            return False

    def ensure_running(self, wait_s=20):
        """Start LabRecorder (minimised) if it is not already open; return when it listens."""
        if self.is_up():
            return
        if not Path(self.exe).exists():
            raise RecorderError(f"LabRecorder not found at {self.exe}")
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 7  # SW_SHOWMINNOACTIVE
        self.proc = subprocess.Popen([self.exe], cwd=str(Path(self.exe).parent), startupinfo=si)
        end = time.time() + wait_s
        while time.time() < end:
            if self.is_up():
                return
            time.sleep(0.4)
        raise RecorderError("LabRecorder did not open its remote-control port (22345). "
                            "Check RCSEnabled=1 in LabRecorder.cfg.")

    def _send(self, commands, gap=0.4):
        try:
            s = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        except OSError as exc:
            raise RecorderError(f"Cannot reach LabRecorder: {exc}")
        replies = []
        with s:
            for c in commands:
                if isinstance(c, (int, float)):
                    time.sleep(c)
                    continue
                s.sendall((c + "\n").encode())
                time.sleep(gap)
                s.settimeout(0.3)
                try:
                    replies.append(s.recv(4096).decode(errors="replace").strip())
                except socket.timeout:
                    replies.append("")
        return replies

    # ---- naming ---------------------------------------------------------------
    def next_run(self, participant, session, task):
        folder = self.root / f"sub-{participant}" / f"ses-{session}" / "eeg"
        taken = []
        for f in folder.glob(f"sub-{participant}_ses-{session}_task-{task}_run-*_eeg.xdf") if folder.exists() else []:
            m = re.search(r"_run-(\d+)_", f.name)
            if m:
                taken.append(int(m.group(1)))
        return max(taken, default=0) + 1

    # ---- recording ------------------------------------------------------------
    def start(self, participant, session="1", task="driving", extra_meta=None):
        if not VALID_ID.match(participant or ""):
            raise RecorderError("Participant ID: letters, digits, - and _ only (e.g. P01).")
        if self.recording:
            raise RecorderError("Already recording.")
        self.ensure_running()
        run = self.next_run(participant, session, task)
        self.root.mkdir(parents=True, exist_ok=True)
        root = str(self.root).replace("\\", "/").rstrip("/") + "/"
        t0 = time.time()
        self._send(["update", 1.5, "select all",
                    "filename {root:%s} {participant:%s} {session:%s} {task:%s} {run:%d}"
                    % (root, participant, session, task, run),
                    "start"])
        # confirm: a new, growing .xdf must appear
        path = None
        for _ in range(20):
            time.sleep(0.5)
            found = [f for f in self.root.rglob("*.xdf") if f.stat().st_mtime >= t0 - 1]
            if found:
                path = max(found, key=lambda f: f.stat().st_mtime)
                if path.stat().st_size > 0:
                    break
        if not path:
            raise RecorderError("LabRecorder did not create a file. Open LabRecorder and check "
                                "that the streams are listed (Update) and a storage path is set.")
        self.path, self.started_at, self.recording = path, t0, True
        meta = dict(participant=participant, session=session, task=task, run=run,
                    started=time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t0)),
                    host=socket.gethostname(), **(extra_meta or {}))
        try:
            path.with_suffix(".session.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        except OSError:
            pass
        return path

    def size_mb(self):
        try:
            return self.path.stat().st_size / 1e6 if self.path else 0.0
        except OSError:
            return 0.0

    def stop(self):
        if not self.recording:
            return self.path
        self._send(["stop"], gap=0.8)
        self.recording = False
        # wait until LabRecorder has finished writing (size stable)
        last, stable = -1, 0
        for _ in range(30):
            time.sleep(0.5)
            size = self.path.stat().st_size if self.path and self.path.exists() else -1
            stable = stable + 1 if size == last else 0
            last = size
            if stable >= 3:
                break
        return self.path
