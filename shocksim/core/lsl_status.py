"""What the LSL link looks like to the person at the PC: one colour and one short line.

Pure logic: `recording/lsl_status.py` measures, the launcher and the pause menu show it."""

from __future__ import annotations

from dataclasses import dataclass

OFF, WAITING, READY = "off", "waiting", "ready"  # red, amber, green


@dataclass(frozen=True)
class LslStatus:
    streams_live: bool = False  # our marker/log/telemetry streams exist
    eeg_found: bool = False  # an EEG stream from another source is visible on the network
    recorder_connected: bool = False  # something (LabRecorder) is reading our streams
    eeg_name: str = ""
    error: str = ""  # why LSL could not start, if it could not

    def level(self) -> str:
        if self.error or not self.streams_live:
            return OFF
        if self.eeg_found and self.recorder_connected:
            return READY
        return WAITING

    def text(self) -> str:
        if self.error:
            return "LSL unavailable: markers are NOT sent"
        if not self.streams_live:
            return "LSL off"
        if self.level() == READY:
            eeg = f" ({self.eeg_name})" if self.eeg_name else ""
            return f"LSL ready: EEG{eeg} seen, recorder connected"
        missing = []
        if not self.eeg_found:
            missing.append("EEG stream")
        if not self.recorder_connected:
            missing.append("recorder")
        return "LSL streams live, waiting for " + " and ".join(missing)
