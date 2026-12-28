"""Proves EEG is really being collected: samples arriving AND the recording file growing.

The bridge sends this to the game, and the game stays locked until both are true.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

from pylsl import StreamInlet, resolve_byprop

MARKER_STREAM = "GLYPHMIND_Markers"
FRESH_SECONDS = 3.0


def missing_streams(path: Path, names: set[str]) -> set[str]:
    """Names not in the XDF yet. XDF writes stream names at the top of the file."""
    try:
        with path.open("rb") as stream:
            head = stream.read(1_000_000)
    except OSError:
        return names
    return {name for name in names if name.encode() not in head}


def file_size(path: Path) -> int:
    # Seek instead of stat, Windows can report an old size while another app is still writing.
    try:
        with path.open("rb") as stream:
            return stream.seek(0, 2)
    except OSError:
        return 0


def is_live(samples: list) -> bool:
    """Real EEG always wiggles. If every sample is identical, nobody is home."""
    return any(row != samples[0] for row in samples[1:])


class EegWatch:
    def __init__(self, eeg_name: str = "", xdf: Path | None = None) -> None:
        self.eeg_name, self.xdf = eeg_name, xdf
        self.inlet = None
        self.names: set[str] = {eeg_name, MARKER_STREAM} - {""}
        self.last_eeg = self.last_growth = self.last_samples = float("-inf")
        self.size = 0

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        while True:
            try:
                self.check_eeg()
                self.check_recording()
            except Exception as exc:  # status() goes red by itself when checks stop passing
                print(f"[bridge] EEG check: {exc}", flush=True)
                self.inlet = None
            time.sleep(0.5)

    def check_eeg(self) -> None:
        if self.inlet is None:
            prop, value = ("name", self.eeg_name) if self.eeg_name else ("type", "EEG")
            found = resolve_byprop(prop, value, minimum=2, timeout=1.0)
            if len(found) != 1:  # two amps would be a guess, and we do not guess with data
                return
            self.inlet = StreamInlet(found[0], max_buflen=5)
            self.names.add(found[0].name())
            self.last_samples = time.monotonic()
        samples, _ = self.inlet.pull_chunk(timeout=0.0, max_samples=100_000)
        now = time.monotonic()
        if samples:
            self.last_samples = now
            if is_live(samples):
                self.last_eeg = now
        elif now - self.last_samples > FRESH_SECONDS:
            self.inlet = None  # stream went away, look for it again

    def check_recording(self) -> None:
        if self.xdf is None or self.inlet is None or missing_streams(self.xdf, self.names):
            return
        size = file_size(self.xdf)
        if size > self.size > 0:
            self.last_growth = time.monotonic()
        self.size = size

    def status(self) -> dict:
        now = time.monotonic()
        return {
            "type": "eeg-status",
            "eeg": now - self.last_eeg < FRESH_SECONDS,
            "recording": now - self.last_growth < FRESH_SECONDS,
        }
