"""Live LSL EEG scroll plot (delegates to scripts/live_eeg_viewer.py).

Needs BrainVision LSL Connector (or simulate_eeg_stream) on the network.

Usage:
  .venv-eeg\\Scripts\\python.exe plot_live_eeg.py
  .venv-eeg\\Scripts\\python.exe plot_live_eeg.py --montage nback --window 8
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "scripts"))
from live_eeg_viewer import main  # noqa: E402

if __name__ == "__main__":
    main()
