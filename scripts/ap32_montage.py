#!/usr/bin/env python3
"""Load Easycap AP-32-X2 channel order from montage/AP-32-X2.bvef.

BrainVision Recorder imports this BVEF into the workspace so physical channel
numbers and 10-20 labels match the cap. Do not apply the BVEF_ReadMe MR/BrainAmp
sampling settings to this actiCHamp setup.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

BVEF_PATH = Path(__file__).resolve().parent.parent / "montage" / "AP-32-X2.bvef"


def load_bvef(path: Path = BVEF_PATH) -> list[dict]:
    if not path.is_file():
        raise FileNotFoundError(f"Missing electrode file: {path}")
    root = ET.fromstring(path.read_text(encoding="utf-8-sig"))
    rows: list[dict] = []
    for el in root.findall("Electrode"):
        name = (el.findtext("Name") or "").strip()
        number = el.findtext("Number")
        if not name or number is None:
            continue  # GND / sites without amp channel numbers
        rows.append(
            {
                "number": int(number),
                "name": name,
                "theta": float(el.findtext("Theta") or 0),
                "phi": float(el.findtext("Phi") or 0),
                "radius": float(el.findtext("Radius") or 1),
            }
        )
    rows.sort(key=lambda r: r["number"])
    return rows


def scalp_labels(path: Path = BVEF_PATH) -> list[str]:
    return [r["name"] for r in load_bvef(path)]


def compare_labels(live_labels: list[str], path: Path = BVEF_PATH) -> list[tuple[int, str, str]]:
    """Return (1-based physical ch, expected, live) for mismatches."""
    expected = scalp_labels(path)
    n = min(len(expected), len(live_labels))
    bad = []
    for i in range(n):
        live = str(live_labels[i] or "").strip()
        if expected[i].lower() != live.lower():
            bad.append((i + 1, expected[i], live or "<empty>"))
    return bad


AP_32_X2 = scalp_labels()

if __name__ == "__main__":
    rows = load_bvef()
    print(f"Loaded {len(rows)} amp channels from {BVEF_PATH.name}")
    for r in rows:
        print(f"  Ch{r['number']:02d}  {r['name']:<5}  theta={r['theta']:>4}  phi={r['phi']:>4}")
