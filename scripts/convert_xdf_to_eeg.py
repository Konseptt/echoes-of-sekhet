#!/usr/bin/env python3
"""
Convert LabRecorder .xdf to BrainVision, EEGLAB, EDF, or FIF.

Usage:
  python scripts/convert_xdf_to_eeg.py path/to/recording.xdf --format vhdr
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import numpy as np

try:
    import pyxdf
except ImportError:
    print("Install pyxdf: pip install pyxdf", file=sys.stderr)
    raise

try:
    import mne
except ImportError:
    print("Install mne: pip install mne", file=sys.stderr)
    raise

from ap32_montage import AP_32_X2


def marker_sample_text(sample) -> str:
    """Two-digit code only. Old files say 10:STIM_ONSET:b1:t2, so keep just the 10."""
    if isinstance(sample, (list, tuple)) or getattr(sample, "ndim", 0):
        sample = sample[0]
    text = str(sample).strip()
    code = re.match(r"(\d{1,2})(?::|$)", text)
    return code.group(1).zfill(2) if code else text


def select_marker_stream(streams):
    candidates = [s for s in streams if s["info"]["name"][0] == "GLYPHMIND_Markers"]
    if not candidates:
        candidates = [s for s in streams if "Marker" in s["info"]["type"][0]]
    if len(candidates) > 1:
        names = ", ".join(s["info"]["name"][0] for s in candidates)
        raise SystemExit(f"Multiple candidate marker streams found ({names}); cannot select safely.")
    return candidates[0] if candidates else None


def load_xdf_as_raw(xdf_path: Path, eeg_name: str = "") -> mne.io.RawArray:
    if not xdf_path.is_file():
        raise SystemExit(f"File not found: {xdf_path}")

    print(f"[convert] Loading XDF: {xdf_path.name}")
    streams, _ = pyxdf.load_xdf(str(xdf_path))
    for s in streams:
        print(f"  {s['info']['name'][0]} | {s['info']['type'][0]} | samples={len(s['time_stamps'])}")

    eeg_streams = [s for s in streams if s["info"]["type"][0] == "EEG"]
    if eeg_name:
        eeg_streams = [s for s in eeg_streams if s["info"]["name"][0] == eeg_name]
    if not eeg_streams:
        message = (f"No EEG stream named {eeg_name!r} found in this XDF."
                   if eeg_name else
                   "No EEG stream in this XDF. Markers-only recording "
                   "(BrainVision LSL Connector was not selected/recording).")
        raise SystemExit(message)
    if len(eeg_streams) > 1:
        names = ", ".join(s["info"]["name"][0] for s in eeg_streams)
        raise SystemExit(f"Multiple EEG streams found ({names}). Use --eeg-name to select one.")

    eeg = eeg_streams[0]
    data = np.asarray(eeg["time_series"]).T
    sfreq = float(eeg["info"]["nominal_srate"][0] or 0.0)
    if sfreq <= 0:
        raise SystemExit("Error: EEG stream nominal_srate is 0")

    n_ch = data.shape[0]

    stream_labels = []
    try:
        chans = eeg["info"]["desc"][0]["channels"][0]["channel"]
        stream_labels = [str(c.get("label", [""])[0]).strip() for c in chans]
    except Exception:
        pass

    ch_names = []
    for i in range(n_ch):
        fallback = AP_32_X2[i] if i < len(AP_32_X2) else f"AUX{i - 31}"
        ch_names.append(stream_labels[i] if i < len(stream_labels) and stream_labels[i] else fallback)

    print(f"[convert] {n_ch} channels @ {sfreq:.0f} Hz ({data.shape[1]} samples)")

    ch_types = ["ecg" if name.strip().upper() == "ECG" else "eeg" for name in ch_names]
    ch_types = ["misc" if name.upper().startswith("AUX") else kind for name, kind in zip(ch_names, ch_types)]
    info = mne.create_info(ch_names=ch_names, sfreq=sfreq, ch_types=ch_types)
    raw = mne.io.RawArray(data * 1e-6, info)

    gaps = np.diff(eeg["time_stamps"])
    gaps = gaps[gaps > 1.5 / sfreq]
    if gaps.size:
        print(f"[convert] WARNING: EEG has {gaps.size} gaps, longest {gaps.max():.3f} s")

    markers = select_marker_stream(streams)
    if markers is not None and len(markers["time_stamps"]):
        # Find each marker's place among the samples. Plain "time since start" goes wrong after
        # a dropout, because the lost samples are not in the data (ask me how I know).
        eeg_times = np.asarray(eeg["time_stamps"], dtype=float)
        marker_times = np.asarray(markers["time_stamps"], dtype=float)
        onset = np.interp(marker_times, eeg_times, np.arange(len(eeg_times))) / sfreq
        desc = [marker_sample_text(sample) for sample in markers["time_series"]]
        valid = (marker_times >= eeg_times[0]) & (marker_times <= eeg_times[-1])
        if not valid.all():
            print(f"[convert] WARNING: {np.sum(~valid)} markers are outside the EEG and were left out")
        raw.set_annotations(mne.Annotations(onset=onset[valid], duration=np.zeros(np.sum(valid)), description=np.asarray(desc)[valid]))
        print(f"[convert] Attached {np.sum(valid)} markers")
    else:
        print("[convert] No marker stream found in XDF")

    return raw


def main():
    ap = argparse.ArgumentParser(description="Convert LabRecorder .xdf to standard EEG formats")
    ap.add_argument("xdf_file", help="Path to input .xdf file")
    ap.add_argument("--format", choices=["vhdr", "set", "edf", "fif"], default="vhdr",
                    help="Target format: vhdr, set, edf, fif")
    ap.add_argument("-o", "--output", default="", help="Output filename")
    ap.add_argument("--eeg-name", default="", help="Exact EEG stream name when the XDF contains more than one")
    args = ap.parse_args()

    xdf_path = Path(args.xdf_file)
    raw = load_xdf_as_raw(xdf_path, args.eeg_name)

    stem = xdf_path.stem
    parent = xdf_path.parent

    def export_path(path: Path) -> Path:
        if path.resolve() == xdf_path.resolve():
            raise SystemExit("Output path must differ from the input XDF path.")
        if path.exists():
            raise SystemExit(f"Output already exists; refusing to overwrite: {path}")
        return path

    if args.format == "vhdr":
        out_path = export_path(Path(args.output) if args.output else parent / f"{stem}.vhdr")
        raw.export(str(out_path), fmt="brainvision", overwrite=False)
        print(f"[convert] Created {out_path}")
    elif args.format == "set":
        out_path = export_path(Path(args.output) if args.output else parent / f"{stem}.set")
        raw.export(str(out_path), fmt="eeglab", overwrite=False)
        print(f"[convert] Created {out_path}")
    elif args.format == "edf":
        out_path = export_path(Path(args.output) if args.output else parent / f"{stem}.edf")
        raw.export(str(out_path), fmt="edf", overwrite=False)
        print(f"[convert] Created {out_path}")
    elif args.format == "fif":
        out_path = export_path(Path(args.output) if args.output else parent / f"{stem}_raw.fif")
        raw.save(str(out_path), overwrite=False)
        print(f"[convert] Created {out_path}")


if __name__ == "__main__":
    main()
