#!/usr/bin/env python3
"""EEG calibration window: run before the participant starts the task.

Step 1 colours every electrode by live signal quality so bad ones can be fixed.
Steps 2-4 confirm the signal is really EEG: alpha should grow with eyes closed,
and blinks should show on Fp1/Fp2. Results are saved to logs/calibration_*.json.

This does not measure impedance. Use "Check Impedances" in the BrainVision
LSL Connector (or Recorder) for that, before streaming.

Usage:
  python scripts/calibrate_eeg.py
  python scripts/calibrate_eeg.py --eeg-name actiCHamp
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from ap32_montage import compare_labels, load_bvef, scalp_labels

LABELS = scalp_labels()
LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
EXPECTED_RATE = 500.0  # montage/actichamp_ap32_500hz.json
QUALITY_SECONDS = 4.0

# Limits in uV. I got these from our own recording (sub-P002): good channels sat at
# 5-20 uV (1-40 Hz) and 8-31 uV (mains), bad ones were way up above 150.
# n = 1, so recheck them with more people. And they are NOT impedance limits.
RAIL_UV = 400_000.0  # amplifier input range is about +/-409.6 mV
OFFSET_UV = 300_000.0
FLAT_UV = 0.5
NOISE_UV = 50.0
MAINS_UV = 50.0
BLINK_UV = 50.0
ALPHA_RATIO = 1.5

COLORS = {"OK": "#2a9d8f", "FLAT": "#6c757d", "OFFSET": "#7b2cbf", "NOISY": "#d90429", "MAINS": "#f48c06"}
STEPS = [
    ("eyes_open", "EYES OPEN", 15, "Look at one spot, relax, do not blink much."),
    ("eyes_closed", "EYES CLOSED", 15, "Close eyes, relax, stay awake. Tell them when it ends."),
    ("blinks", "BLINK", 10, "Blink firmly about 5 times, one per 2 seconds."),
]


def spectrum(x: np.ndarray, fs: float) -> tuple[np.ndarray, np.ndarray]:
    """Welch power density, x is samples by channels."""
    n = min(len(x), int(2 * fs))
    win = np.hanning(n)[:, None]
    parts = []
    for i in range(0, len(x) - n + 1, max(1, n // 2)):
        seg = x[i:i + n]
        parts.append(np.abs(np.fft.rfft((seg - seg.mean(axis=0)) * win, axis=0)) ** 2)
    return np.fft.rfftfreq(n, 1 / fs), 2 * np.mean(parts, axis=0) / (fs * (win ** 2).sum())


def band_rms(freqs: np.ndarray, power: np.ndarray, lo: float, hi: float) -> np.ndarray:
    return np.sqrt(power[(freqs >= lo) & (freqs <= hi)].sum(axis=0) * freqs[1])


def channel_status(x: np.ndarray, fs: float, mains_hz: float) -> list[str]:
    """One of OK/FLAT/OFFSET/NOISY/MAINS per channel."""
    status = np.full(x.shape[1], "OK", dtype=object)
    offset = np.abs(np.median(x, axis=0))
    status[offset > OFFSET_UV] = "OFFSET"
    status[~np.isfinite(x).all(axis=0) | (offset > RAIL_UV) | (x.std(axis=0) < FLAT_UV)] = "FLAT"
    usable = status == "OK"
    if not usable.any():
        return list(status)
    # The amp sends raw data with no reference, so first remove whatever all good electrodes share.
    centred = x[:, usable] - np.median(x[:, usable], axis=0)
    freqs, power = spectrum(centred - np.median(centred, axis=1, keepdims=True), fs)
    noisy = band_rms(freqs, power, 1, 40) > NOISE_UV
    mains = band_rms(freqs, power, mains_hz - 2, mains_hz + 2) > MAINS_UV
    status[usable] = np.where(noisy, "NOISY", np.where(mains, "MAINS", "OK"))
    return list(status)


def referenced(x: np.ndarray, names: list[str], status: list[str]) -> np.ndarray | None:
    """Named OK channels minus the average of all OK channels, or None if none are OK."""
    good = [i for i, s in enumerate(status) if s == "OK"]
    picks = [i for i in good if LABELS[i] in names]
    if not picks:
        return None
    return x[:, picks] - x[:, good].mean(axis=1, keepdims=True)


def alpha_ratio(open_x, closed_x, status, fs: float) -> float | None:
    """Occipital 8-13 Hz power, eyes closed divided by eyes open."""
    power = []
    for x in (open_x, closed_x):
        y = referenced(x, ["O1", "Oz", "O2"], status)
        if y is None:
            return None
        power.append(float(np.mean(band_rms(*spectrum(y, fs), 8, 13) ** 2)))
    return power[1] / power[0] if power[0] > 0 else None


def count_blinks(x: np.ndarray, status: list[str], fs: float, mains_hz: float) -> int | None:
    y = referenced(x, ["Fp1", "Fp2"], status)
    if y is None:
        return None

    def smooth(v, seconds):
        n = max(1, round(seconds * fs))
        padded = np.pad(v, (n // 2, n - 1 - n // 2), mode="edge")
        return np.convolve(padded, np.ones(n) / n, mode="valid")

    trace = smooth(y.mean(axis=1), 3 / mains_hz)  # averaging whole mains cycles cancels the hum, free filter
    trace = trace - smooth(trace, 1.5)
    above = np.flatnonzero(trace > BLINK_UV)
    return 0 if above.size == 0 else 1 + int(np.sum(np.diff(above) > 0.3 * fs))


class Recorder:
    """Keeps the most recent samples of the scalp channels."""

    def __init__(self, inlet, n_ch: int, fs: float, seconds: float):
        self.inlet, self.n_ch, self.fs = inlet, n_ch, fs
        self.keep = int(seconds * fs)
        self.chunks: list[np.ndarray] = []
        self.total = 0
        self.last_data = time.monotonic()

    def pull(self) -> int:
        new = 0
        while True:
            samples, _ = self.inlet.pull_chunk(timeout=0.0, max_samples=4096)
            if not samples:
                break
            chunk = np.asarray(samples, dtype=float)[:, :self.n_ch]
            self.chunks.append(chunk)
            new += len(chunk)
        if new:
            self.last_data = time.monotonic()
        self.total += new
        while self.chunks and sum(map(len, self.chunks[1:])) >= self.keep:
            self.chunks.pop(0)
        return new

    def last(self, n: int) -> np.ndarray:
        if not self.chunks or n <= 0:
            return np.empty((0, self.n_ch))
        return np.concatenate(self.chunks)[-n:]


def summarise(result: dict) -> list[str]:
    bad = {k: v for k, v in result["channels"].items() if v != "OK"}
    lines = [f"Electrodes: {len(result['channels']) - len(bad)} OK, {len(bad)} to fix"]
    if bad:
        lines.append("  " + ", ".join(f"{k} {v}" for k, v in bad.items()))
    ratio, blinks = result["alpha_ratio"], result["blinks"]
    if ratio is None:
        lines.append("Alpha: cannot check, O1/Oz/O2 are all bad")
    else:
        verdict = "seen" if ratio >= ALPHA_RATIO else "NOT seen (some people have little alpha)"
        lines.append(f"Alpha, closed / open: {ratio:.1f}x - {verdict}")
    if blinks is None:
        lines.append("Blinks: cannot check, Fp1 and Fp2 are bad")
    else:
        lines.append(f"Blinks found: {blinks}" + ("" if blinks >= 3 else " - expected about 5"))
    return lines


def main() -> None:
    ap = argparse.ArgumentParser(description="Guided EEG calibration window")
    ap.add_argument("--eeg-name", default="", help="Substring of the EEG stream name")
    ap.add_argument("--timeout", type=float, default=20.0, help="Seconds to wait for the stream")
    ap.add_argument("--mains-hz", type=float, choices=(50.0, 60.0), default=60.0)
    args = ap.parse_args()

    import matplotlib.pyplot as plt
    from matplotlib.widgets import Button

    from check_electrodes import find_eeg_inlet, read_live_labels

    inlet = find_eeg_inlet(args.eeg_name, args.timeout)
    info = inlet.info()
    fs = float(info.nominal_srate() or EXPECTED_RATE)
    n_ch = min(len(LABELS), info.channel_count())
    warnings = []
    if fs != EXPECTED_RATE:
        warnings.append(f"Sampling rate is {fs:.0f} Hz, expected {EXPECTED_RATE:.0f}.")
    if n_ch < len(LABELS):
        warnings.append(f"Only {n_ch} of {len(LABELS)} electrodes are streaming.")
    if compare_labels(read_live_labels(info)):
        warnings.append("Channel names do not match the cap.")
    if warnings:
        warnings.append("Load montage/actichamp_ap32_500hz.json in the Connector.")

    rec = Recorder(inlet, n_ch, fs, max(s[2] for s in STEPS) + 1)
    state = {"step": -1, "until": None, "status": ["FLAT"] * n_ch, "message": "", "done": False}
    data: dict[str, np.ndarray] = {}

    fig = plt.figure("GLYPHMIND - EEG calibration", figsize=(13, 7.5))
    head = fig.add_axes([0.02, 0.05, 0.52, 0.88])
    head.set_aspect("equal")
    head.axis("off")
    head.set_title("Electrodes, seen from above (nose at top)")
    head.add_patch(plt.Circle((0, 0), 100, fill=False, lw=2, color="#495057"))
    head.plot([-10, 0, 10], [99.5, 114, 99.5], color="#495057", lw=2)
    rows = load_bvef()[:n_ch]
    theta = np.array([r["theta"] for r in rows])
    phi = np.radians([r["phi"] for r in rows])
    dots = head.scatter(theta * np.cos(phi), theta * np.sin(phi), s=1300, c=COLORS["FLAT"])
    tags = [
        head.text(x, y, r["name"], ha="center", va="center", fontsize=8, color="white", fontweight="bold")
        for (x, y), r in zip(dots.get_offsets(), rows)
    ]
    head.set_xlim(-130, 130)
    head.set_ylim(-130, 130)
    title = fig.text(0.58, 0.90, "", fontsize=20, fontweight="bold", va="top")
    body = fig.text(0.58, 0.81, "", fontsize=11, va="top", linespacing=1.6, wrap=True)
    button = Button(fig.add_axes([0.58, 0.07, 0.25, 0.09]), "")

    def start_step(step: int) -> None:
        state.update(step=step, message="", until=rec.total + int(STEPS[step][2] * fs))

    def finish() -> None:
        ok_status = state["status"]
        result = {
            "time": datetime.now(timezone.utc).isoformat(),
            "stream": info.name(),
            "rate_hz": fs,
            "warnings": warnings,
            "channels": dict(zip(LABELS, ok_status)),
            "alpha_ratio": alpha_ratio(data["eyes_open"], data["eyes_closed"], ok_status, fs),
            "blinks": count_blinks(data["blinks"], ok_status, fs, args.mains_hz),
        }
        LOG_DIR.mkdir(exist_ok=True)
        path = LOG_DIR / f"calibration_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json"
        path.write_text(json.dumps(result, indent=2), encoding="utf-8")
        lines = summarise(result)
        print("[calibration] " + "\n[calibration] ".join(lines + [f"saved {path}"]), flush=True)
        state.update(done=True, message="\n".join(lines))

    def advance(_event=None) -> None:
        if state["until"] is not None or time.monotonic() - rec.last_data > 2:
            return
        if state["done"]:
            state.update(step=-1, done=False, message="")
            data.clear()
        else:
            start_step(state["step"] + 1)

    def tick() -> None:
        rec.pull()
        stalled = time.monotonic() - rec.last_data > 2
        if state["until"] is not None:
            key, _, seconds, _ = STEPS[state["step"]]
            if stalled:  # half a step of data is not data, make them redo it
                state.update(until=None, step=state["step"] - 1, message="EEG stopped. Repeat this step.")
            elif rec.total >= state["until"]:
                extra = rec.total - state["until"]
                wanted = int(seconds * fs)
                data[key] = rec.last(wanted + extra)[:wanted]
                state["until"] = None
                if state["step"] == len(STEPS) - 1:
                    finish()
        # Map is only live before the guided steps. Otherwise every blink turns Fp1 red and people panic.
        window = rec.last(int(QUALITY_SECONDS * fs))
        if state["step"] < 0 and len(window) >= int(QUALITY_SECONDS * fs):
            state["status"] = channel_status(window, fs, args.mains_hz)
        status = state["status"]
        dots.set_color([COLORS[s] for s in status])
        for tag, row, s in zip(tags, rows, status):
            tag.set_text(row["name"] if s == "OK" else f"{row['name']}\n{s}")

        label = "Next (Space)"
        if stalled:
            title.set_text("NO EEG DATA")
            text = "Check the amplifier and the LSL Connector."
            label = "Waiting"
        elif state["until"] is not None:
            _, name, _, hint = STEPS[state["step"]]
            title.set_text(name)
            left = max(0, state["until"] - rec.total) / fs
            text = f"{hint}\n\n{left:.0f} seconds left"
            label = "Recording"
        elif state["done"]:
            title.set_text("CALIBRATION DONE")
            text = "Close this window to continue."
            label = "Repeat (Space)"
        elif state["step"] < 0:
            title.set_text(f"1. FIX ELECTRODES  ({status.count('OK')}/{n_ch} OK)")
            text = (
                "FLAT: no signal or amplifier input full\nOFFSET: large DC offset, poor contact\n"
                "NOISY: movement or poor contact\nMAINS: picks up power-line hum\n\n"
                f"Fix coloured electrodes, then press Next.\nNext: {STEPS[0][1]}. {STEPS[0][3]}"
            )
        else:
            _, name, _, hint = STEPS[state["step"] + 1]
            title.set_text(f"{state['step'] + 2}. NEXT: {name}")
            text = hint
        parts = [state["message"], text]
        if warnings:
            parts.append("WARNING\n" + "\n".join(warnings))
        body.set_text("\n\n".join(p for p in parts if p))
        button.label.set_text(label)
        fig.canvas.draw_idle()

    button.on_clicked(advance)
    fig.canvas.mpl_connect("key_press_event", lambda e: advance() if e.key == " " else None)
    timer = fig.canvas.new_timer(interval=250)
    timer.add_callback(tick)
    timer.start()
    plt.show()


if __name__ == "__main__":
    main()
