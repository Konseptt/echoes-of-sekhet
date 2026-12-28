#!/usr/bin/env python3
"""
Live EEG channel-amplitude monitor for an actiCHamp LSL stream.

Reports amplitude ranges only. It does not measure electrode impedance or prove
electrode contact quality.

Usage:
  python scripts/check_electrodes.py
  python scripts/check_electrodes.py --monitor
  python scripts/check_electrodes.py --stream "actiCHamp"
"""
from __future__ import annotations

import argparse
import sys
import time
from typing import List

import numpy as np

try:
    from pylsl import StreamInlet, resolve_streams
except ImportError:
    print("Install pylsl: pip install pylsl", file=sys.stderr)
    raise SystemExit(1)

from ap32_montage import compare_labels, scalp_labels

LABELS = scalp_labels()


def find_eeg_inlet(stream_name: str, timeout: float = 5.0) -> StreamInlet:
    print(f"[scan] Searching for active EEG stream (timeout {timeout:.0f}s)...")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        matches = [
            s for s in resolve_streams(wait_time=min(0.5, max(0.1, deadline - time.monotonic())))
            if (s.type() or "").strip().lower() == "eeg"
            and (not stream_name or stream_name.lower() in (s.name() or "").lower())
        ]
        if len(matches) > 1:
            names = ", ".join(s.name() or "<unnamed>" for s in matches)
            hint = ("Use a unique --stream name or disconnect duplicates."
                    if stream_name else "Use --stream to select one.")
            raise SystemExit(f"Multiple EEG streams match ({names}). {hint}")
        if matches:
            info = matches[0]
            print(f"[scan] Connected to: {info.name()} ({info.channel_count()} ch @ {info.nominal_srate():.0f} Hz)")
            return StreamInlet(info, max_buflen=10, processing_flags=0)

    print("\n[!] No live EEG stream found on the local network.", file=sys.stderr)
    print("    Make sure BrainVision LSL Connector for actiCHamp is running and broadcasting.", file=sys.stderr)
    raise SystemExit(1)


def read_live_labels(info) -> List[str]:
    labels = []
    ch = info.desc().child("channels").child("channel")
    for _ in range(info.channel_count()):
        labels.append((ch.child_value("label") or "").strip())
        ch = ch.next_sibling()
    return labels


def scan_channels(inlet: StreamInlet, n_ch: int, num_samples: int = 5000) -> List[dict]:
    collected = []
    sample_rate = float(inlet.info().nominal_srate() or 0)
    wait_seconds = max(2.0, num_samples / sample_rate + 1.0) if sample_rate > 0 else 2.0
    deadline = time.monotonic() + wait_seconds
    while len(collected) < num_samples and time.monotonic() < deadline:
        samples, _ = inlet.pull_chunk(timeout=0.2, max_samples=2048)
        if samples:
            collected.extend(samples)

    if not collected:
        return []
    if len(collected) < num_samples:
        print(f"[scan] Received {len(collected)}/{num_samples} requested samples.", file=sys.stderr)

    data = np.asarray(collected[:num_samples], dtype=float)
    results = []

    for ci in range(min(n_ch, data.shape[1])):
        raw_vals = data[:, ci]
        dc_offset = float(np.median(raw_vals))
        centered = raw_vals - dc_offset
        std_val = float(np.std(centered))
        rms_val = float(np.sqrt(np.mean(centered ** 2)))

        name = LABELS[ci] if ci < len(LABELS) else f"Ch{ci + 1}"

        # These display thresholds are not calibrated to electrode impedance.
        if not np.isfinite(raw_vals).all():
            status = "INVALID_SIGNAL"
            notes = "Non-finite samples; inspect the stream"
        elif rms_val < 0.5 or std_val < 0.2:
            status = "LOW_AMPLITUDE"
            notes = "Below amplitude threshold (check scaling and signal)"
        elif rms_val > 150.0 or std_val > 120.0:
            status = "HIGH_AMPLITUDE"
            notes = "Above amplitude threshold (inspect signal and artifacts)"
        else:
            status = "IN_RANGE"
            notes = "Within amplitude thresholds; contact is not verified"

        results.append({
            "index": ci,
            "name": name,
            "rms": rms_val,
            "std": std_val,
            "dc": dc_offset,
            "status": status,
            "notes": notes,
        })

    return results


def print_table(results: List[dict], srate: float) -> None:
    scalp_results = [r for r in results if r["index"] < 32]
    in_range_count = sum(1 for r in scalp_results if r["status"] == "IN_RANGE")
    low_count = sum(1 for r in scalp_results if r["status"] == "LOW_AMPLITUDE")
    high_count = sum(1 for r in scalp_results if r["status"] == "HIGH_AMPLITUDE")
    invalid_count = sum(1 for r in scalp_results if r["status"] == "INVALID_SIGNAL")

    print("\n" + "=" * 90)
    print(f" EEG Channel Amplitude Monitor ({srate:.0f} Hz; stream units)")
    print("=" * 90)
    print(f" {'Ch':<4} {'Electrode':<10} {'RMS':<10} {'Status':<16} {'Amplitude note'}")
    print("-" * 90)

    for r in results:
        status_tag = f"[{r['status']}]"
        print(f" {r['index']:<4} {r['name']:<10} {r['rms']:<10.1f} {status_tag:<12} {r['notes']}")

    print("=" * 90)
    print(f" First {len(scalp_results)} channels: {in_range_count} in range | {low_count} low | {high_count} high | {invalid_count} invalid")
    print("=" * 90)


def main() -> None:
    ap = argparse.ArgumentParser(description="Monitor EEG channel amplitude; does not measure impedance")
    ap.add_argument("--stream", default="", help="Stream name filter (e.g. actiCHamp)")
    ap.add_argument("--monitor", action="store_true", help="Re-scan continuously while gelling (each scan covers --samples)")
    ap.add_argument("--samples", type=int, default=5000, help="Samples to evaluate per scan (default: 5000)")
    args = ap.parse_args()
    if args.samples < 1:
        ap.error("--samples must be greater than zero")

    inlet = find_eeg_inlet(args.stream)
    info = inlet.info()
    n_ch = info.channel_count()
    srate = float(info.nominal_srate() or 500.0)

    live_labels = read_live_labels(info)
    mismatches = compare_labels(live_labels)
    if mismatches:
        print("[scan] LSL labels differ from AP-32-X2.bvef (fix Recorder workspace import):")
        for num, expected, live in mismatches[:16]:
            print(f"  Ch{num:02d} expected {expected}  live {live}")
        if len(mismatches) > 16:
            print(f"  ... {len(mismatches) - 16} more")
    else:
        print(f"[scan] LSL labels match AP-32-X2.bvef for first {min(32, len(live_labels))} channels.")
    print("[scan] Impedance / contact status: use BrainVision Recorder impedance mode.")

    if args.monitor:
        print("[scan] Live monitoring mode active. Gelling electrodes will update in real time.")
        print("[scan] Press Ctrl+C to stop.\n")
        try:
            while True:
                results = scan_channels(inlet, n_ch, num_samples=args.samples)
                if results:
                    print("\033[H\033[J", end="")
                    print_table(results, srate)
                time.sleep(1.0)
        except KeyboardInterrupt:
            print("\n[scan] Stopped live monitoring.")
    else:
        results = scan_channels(inlet, n_ch, num_samples=args.samples)
        if not results:
            print("[scan] Error: No samples received from amplifier.", file=sys.stderr)
            raise SystemExit(1)
        print_table(results, srate)


if __name__ == "__main__":
    main()
