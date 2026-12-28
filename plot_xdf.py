"""Plot EEG from a LabRecorder .xdf (pyxdf + MNE) with named game markers.

Usage:
  python plot_xdf.py path/to/recording.xdf
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent / "scripts"))
from convert_xdf_to_eeg import load_xdf_as_raw  # noqa: E402
from marker_labels import marker_name  # noqa: E402


def name_markers(raw) -> Counter:
    """Show marker names in the plot; the XDF keeps its numeric codes."""
    codes = set(raw.annotations.description)
    raw.annotations.rename({str(c): marker_name(c) for c in codes if marker_name(c)})
    return Counter(str(d) for d in raw.annotations.description)


def main() -> None:
    parser = argparse.ArgumentParser(description="Plot EEG from a LabRecorder XDF file")
    parser.add_argument("xdf_file", type=Path, help="Path to the recording XDF")
    parser.add_argument("--eeg-name", default="", help="Exact EEG stream name when the XDF contains more than one")
    args = parser.parse_args()

    raw = load_xdf_as_raw(args.xdf_file, args.eeg_name)
    counts = name_markers(raw)
    for name, count in sorted(counts.items()):
        print(f"[plot] {name}: {count}")
    if not counts:
        print("[plot] WARNING: no game markers in this file.")
    # Only changes what you see, the XDF stays as is. No reference on this amp, so take out the
    # DC offset and then whatever all scalp channels share (mostly the wall outlet saying hi).
    raw._data -= np.median(raw._data, axis=1, keepdims=True)
    scalp = [i for i, kind in enumerate(raw.get_channel_types()) if kind == "eeg"]
    raw._data[scalp] -= np.median(raw._data[scalp], axis=0)
    print(raw)
    raw.plot(
        duration=10,
        n_channels=min(32, raw.info["nchan"]),
        scalings=dict(eeg=40e-6),
        highpass=1.0,
        lowpass=40.0,
        title=f"{args.xdf_file.name} - 1-40 Hz, median-referenced (display only)",
        block=True,
    )


if __name__ == "__main__":
    main()
