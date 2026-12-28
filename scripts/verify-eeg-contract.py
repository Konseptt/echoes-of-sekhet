"""Check the numeric LSL marker and XDF/workbook alignment contract."""
from __future__ import annotations

import argparse
import importlib.util
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bridge = load_module("lsl_marker_bridge", ROOT / "lsl_marker_bridge.py")
compactor = load_module("compact_eeg_events", ROOT / "compact_eeg_events.py")
labels = load_module("marker_labels", ROOT / "marker_labels.py")
montage = load_module("ap32_montage", ROOT / "ap32_montage.py")
launcher = load_module("run_experiment", ROOT / "run_experiment.py")
converter = load_module("convert_xdf_to_eeg", ROOT / "convert_xdf_to_eeg.py")
plotter = load_module("plot_xdf", ROOT.parent / "plot_xdf.py")
viewer = load_module("live_eeg_viewer", ROOT / "live_eeg_viewer.py")
electrodes = load_module("check_electrodes", ROOT / "check_electrodes.py")

ap_32_x2_order = montage.scalp_labels()
assert len(ap_32_x2_order) == 32
assert ap_32_x2_order[0] == "Fp1" and ap_32_x2_order[-1] == "Fp2"
assert converter.AP_32_X2 == ap_32_x2_order
assert callable(plotter.main)
assert electrodes.LABELS == ap_32_x2_order
assert viewer.LABELS == ap_32_x2_order
assert [viewer.get_channel_label(i) for i in viewer.NBACK_CHANNELS] == [
    "Fp1", "Fp2", "F3", "F4", "Fz", "Cz", "C3", "C4",
    "P3", "P4", "Pz", "O1", "O2", "Oz",
]
assert montage.compare_labels(ap_32_x2_order) == []
assert montage.compare_labels(["Fp1", "WRONG"] + ap_32_x2_order[2:])[0][1:] == ("Fz", "WRONG")

payload = {"code": 10, "label": "STIM_ONSET", "block": 2, "trial": 12, "nback": 3}
sample = bridge.format_marker(payload)
assert sample == "10" and len(sample) == 2 and sample.isdigit(), sample
assert bridge.format_marker({"code": 1}) == "01"
assert bridge.format_marker({"code": "01"}) == "01"
assert bridge.format_marker({"code": 61}) == "61"
assert compactor.parse_marker_fields(sample)["code"] == 10
assert compactor.parse_marker_fields("01")["code"] == 1
assert compactor.marker_label_for_code(10) == "STIM_ONSET"
assert compactor.xdf_sample_value(np.asarray(["10"])) == "10"
assert converter.marker_sample_text(np.asarray(["10"])) == "10"
assert converter.marker_sample_text(["1:SESSION_START:b1"]) == "01"
assert converter.marker_sample_text(["10:STIM_ONSET:b1:t2:n1:scored"]) == "10"
assert bridge.csv_safe_identifier("@SUM(1,1)") == "'@SUM(1,1)"
assert bridge.csv_safe_identifier(0) == "0"

with tempfile.TemporaryDirectory() as temp_dir:
    empty_log = Path(temp_dir) / "markers.csv"
    empty_log.touch()
    logger = bridge.MarkerLogger(empty_log)
    logger.write({"code": 10, "eventIndex": 3, "label": "=SUM(1,1)"}, "10")
    logger.close()
    assert ",event_index,code," in empty_log.read_text(encoding="utf-8").splitlines()[0]
    assert empty_log.read_text(encoding="utf-8").splitlines()[1].split(",")[1:3] == ["3", "10"]
    assert "'=SUM(1,1)" in empty_log.read_text(encoding="utf-8")

    existing_log = Path(temp_dir) / "prior.csv"
    existing_log.write_text("prior session\n", encoding="utf-8")
    try:
        bridge.MarkerLogger(existing_log)
    except FileExistsError:
        pass
    else:
        raise AssertionError("existing marker log was reused")

    marker_csv = Path(temp_dir) / "input.csv"
    marker_csv.write_text(
        "code,label,received_iso\n10,STIM_ONSET,2026-01-01T00:00:00Z\n",
        encoding="utf-8",
    )
    original = marker_csv.read_bytes()
    result = subprocess.run(
        [sys.executable, str(ROOT / "compact_eeg_events.py"), "--markers", str(marker_csv), "-o", str(marker_csv)],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0 and marker_csv.read_bytes() == original

    compact_csv = Path(temp_dir) / "compact.csv"
    compactor.write_csv(compact_csv, [{"stim_label": "=SUM(1,1)", "pid": "@participant"}])
    assert "'=SUM(1,1)" in compact_csv.read_text(encoding="utf-8")


class Stream:
    def __init__(self, name: str):
        self._name = name

    def type(self) -> str:
        return "EEG"

    def name(self) -> str:
        return self._name

    def channel_count(self) -> int:
        return 1

    def nominal_srate(self) -> float:
        return 500.0


unmatched, matched = Stream("first"), Stream("wanted amplifier")
simulated = Stream("actiCHamp_Simulated")
launcher.resolve_streams = lambda **_: [simulated]
assert launcher.find_eeg(0.01) is None
assert launcher.find_eeg(0.01, simulated=True) is simulated
launcher.resolve_streams = lambda **_: [simulated, matched]
assert launcher.find_eeg(0.1) is matched
launcher.resolve_streams = lambda **_: [matched]
assert launcher.find_eeg(0.1) is matched
launcher.resolve_streams = lambda **_: [unmatched, matched]
assert launcher.find_eeg(0.1, "wanted") is matched
try:
    launcher.find_eeg(0.1)
except ValueError as exc:
    assert "Multiple EEG streams" in str(exc)
else:
    raise AssertionError("ambiguous live EEG stream selection was accepted")


class MarkerStream(Stream):
    def type(self) -> str:
        return "Markers"


viewer.resolve_streams = lambda **_: [MarkerStream("wanted markers"), matched]
viewer.StreamInlet = lambda stream, **_: stream
assert viewer.resolve_eeg("wanted", "EEG", 0.1) is matched
assert labels.marker_name("01") == labels.marker_name(1) == "SESSION_START"
assert labels.marker_name("99") == ""
game_codes = re.search(r"const MARKER_CODES = \{(.*?)\};", (ROOT.parent / "index.html").read_text(encoding="utf-8"), re.S)
assert {f"{int(code):02d}": name for name, code in re.findall(r"(\w+): (\d+)", game_codes.group(1))} == labels.MARKER_LABELS
try:
    viewer.select_unique_stream([unmatched, matched], "EEG")
except SystemExit as exc:
    assert "Multiple EEG streams" in str(exc)
else:
    raise AssertionError("viewer selected an ambiguous EEG stream")
viewer.resolve_streams = lambda **_: [Stream("wanted one"), Stream("wanted two")]
try:
    viewer.resolve_eeg("wanted", "EEG", 0.1)
except SystemExit as exc:
    assert "Multiple EEG streams" in str(exc)
else:
    raise AssertionError("viewer selected an ambiguous EEG stream by name")
electrodes.resolve_streams = lambda **_: [MarkerStream("wanted markers"), matched]
electrodes.StreamInlet = lambda stream, **_: stream
assert electrodes.find_eeg_inlet("wanted", 0.1) is matched
electrodes.resolve_streams = lambda **_: [unmatched, matched]
try:
    electrodes.find_eeg_inlet("", 0.1)
except SystemExit as exc:
    assert "Multiple EEG streams" in str(exc)
else:
    raise AssertionError("electrode monitor chose an ambiguous EEG stream")

class InvalidSignalInlet:
    def info(self):
        return matched

    def pull_chunk(self, **_):
        return [[float("nan")], [0.0]], [0.0, 0.002]

assert electrodes.scan_channels(InvalidSignalInlet(), 1, num_samples=2)[0]["status"] == "INVALID_SIGNAL"

with tempfile.TemporaryDirectory() as temp_dir:
    fake_xdf = Path(temp_dir) / "recording.xdf"
    fake_xdf.touch()
    eeg_stream = {
        "info": {
            "type": ["EEG"],
            "name": ["synthetic EEG"],
            "nominal_srate": ["500"],
            "desc": [{"channels": [{"channel": [
                {"label": ["Cz"]}, {"label": [""]}, {"label": ["ECG"]},
            ]}]}],
        },
        "time_series": np.zeros((100, 3)),
        "time_stamps": np.arange(100) / 500,
    }
    marker_stream = {
        "info": {"type": ["Markers"], "name": ["GLYPHMIND_Markers"]},
        "time_stamps": np.asarray([0.01]),
        "time_series": np.asarray([["10"]]),
    }
    unrelated_marker = {
        "info": {"type": ["Markers"], "name": ["Other_Markers"]},
        "time_stamps": np.asarray([0.02]),
        "time_series": np.asarray([["999"]]),
    }
    select = converter.select_marker_stream
    assert select([unrelated_marker, marker_stream]) is marker_stream
    try:
        select([marker_stream, dict(marker_stream)])
    except SystemExit as exc:
        assert "Multiple candidate marker streams" in str(exc)
    else:
        raise AssertionError("duplicate XDF marker streams were selected arbitrarily")
    other_eeg = {**eeg_stream, "info": {**eeg_stream["info"], "name": ["other EEG"]}}
    converter.pyxdf.load_xdf = lambda _: ([other_eeg, eeg_stream, unrelated_marker, marker_stream], {})
    try:
        converter.load_xdf_as_raw(fake_xdf)
    except SystemExit as exc:
        assert "Multiple EEG streams" in str(exc)
    else:
        raise AssertionError("ambiguous EEG stream selection was accepted")
    raw = converter.load_xdf_as_raw(fake_xdf, "synthetic EEG")
    assert raw.ch_names == ["Cz", "Fz", "ECG"]
    assert raw.get_channel_types() == ["eeg", "eeg", "ecg"]
    assert raw.annotations.description.tolist() == ["10"], raw.annotations.description.tolist()
    assert list(raw.annotations.description) == ["10"]
    unlabeled_eeg = {
        **eeg_stream,
        "info": {
            **eeg_stream["info"],
            "name": ["unlabeled EEG"],
            "desc": [{"channels": [{"channel": [{"label": [""]} for _ in ap_32_x2_order]}]}],
        },
        "time_series": np.zeros((100, len(ap_32_x2_order))),
    }
    converter.pyxdf.load_xdf = lambda _: ([unlabeled_eeg, marker_stream], {})
    fallback_raw = converter.load_xdf_as_raw(fake_xdf, "unlabeled EEG")
    assert fallback_raw.ch_names == ap_32_x2_order
    assert set(fallback_raw.get_channel_types()) == {"eeg"}
    converter.pyxdf.load_xdf = lambda _: ([marker_stream, dict(marker_stream)], {})
    try:
        compactor.load_markers_xdf(fake_xdf)
    except ValueError as exc:
        assert "Multiple candidate marker streams" in str(exc)
    else:
        raise AssertionError("duplicate XDF marker streams were combined")

with tempfile.TemporaryDirectory() as temp_dir:
    launcher.STUDY_ROOT = Path(temp_dir)
    first = launcher.next_recording("P003", 2)
    assert first.name == "sub-P003_ses-S002_task-GLYPHMIND_run-001_eeg.xdf"
    first.parent.mkdir(parents=True)
    first.touch()
    assert launcher.next_recording("P003", 2).name.endswith("run-002_eeg.xdf")
    log = Path(temp_dir) / "log.csv"
    log.write_text("code,pid,session\n1,P003,2\n10,P003,2\n", encoding="utf-8")
    assert launcher.read_log(log) == ("P003", "2", False)
    log.write_text("code,pid,session\n1,P003,2\n50,P003,2\n", encoding="utf-8")
    assert launcher.read_log(log) == ("P003", "2", True)
for bad in ("", "../x", "a b", "x}{root:C:"):
    try:
        launcher.participant_id(bad)
    except argparse.ArgumentTypeError:
        pass
    else:
        raise AssertionError(f"unsafe participant ID accepted: {bad!r}")

try:
    bridge.format_marker({"code": "10:STIM_ONSET"})
except ValueError:
    pass
else:
    raise AssertionError("non-numeric marker code was accepted")

try:
    bridge.format_marker({"code": 100})
except ValueError:
    pass
else:
    raise AssertionError("three-digit marker code was accepted")

try:
    bridge.format_marker({"code": -1})
except ValueError:
    pass
else:
    raise AssertionError("negative marker code was accepted")

xdf_events = [{"code": 10}, {"code": 20}]
workbook_events = [
    {"code": 10, "block": 1, "trial": 2, "label": "STIM_ONSET"},
    {"code": 20, "block": 1, "trial": 2, "label": "RESP_MATCH"},
]
compactor.align_xdf_markers_to_events(xdf_events, workbook_events)
assert (xdf_events[0]["block"], xdf_events[0]["trial"]) == (1, 2)

delivered = [{"code": 10, "event_index": 2, "delivered": 1}]
aligned = [{"code": 10}]
compactor.align_xdf_markers_to_events(
    aligned,
    [{"code": 10, "event_index": 1, "delivered": 0}, *delivered],
)
assert aligned[0]["event_index"] == 2

missing_response = [
    {"idx": 0, "code": 10, "block": 1, "trial": 1, "time": 0.0},
    {"idx": 1, "code": 10, "block": 1, "trial": 2, "time": 1.0},
    {"idx": 2, "code": 20, "block": 1, "trial": 2, "time": 1.5},
]
pairs = compactor.pair_stim_resp(missing_response)
assert pairs[0]["resp_code"] == "" and pairs[1]["resp_code"] == 20

out_of_order = [
    {"idx": 0, "code": 20, "block": 1, "trial": 1, "time": 0.0},
    {"idx": 1, "code": 10, "block": 1, "trial": 1, "time": 1.0},
    {"idx": 2, "code": 11, "block": 1, "trial": 2, "time": 2.0},
    {"idx": 3, "code": 21, "block": 1, "trial": 2, "time": 2.5},
]
assert [p["resp_code"] for p in compactor.pair_stim_resp(out_of_order)] == ["", ""]

practice_and_scored = [
    {"stim_code": 10, "block": 1, "trial": 2, "trialType": "practice"},
    {"stim_code": 10, "block": 1, "trial": 2, "trialType": "scored"},
]
compactor.join_trials(practice_and_scored, {(1, 2): {"RT": 435, "ACC": 1, "trialType": "scored"}})
assert [p["RT_behavioural"] for p in practice_and_scored] == ["", 435]
assert [p["trialType"] for p in practice_and_scored] == ["practice", "scored"]

discarded_events = [
    {"idx": 0, "code": 10, "discarded": 1},
    {"idx": 1, "code": 20, "discarded": 1},
    {"idx": 2, "code": 10},
    {"idx": 3, "code": 21},
]
assert [p["resp_code"] for p in compactor.pair_stim_resp(discarded_events)] == [21]

try:
    compactor.align_xdf_markers_to_events(xdf_events, [{"code": 10}])
except ValueError:
    pass
else:
    raise AssertionError("mismatched event sequences were accepted")

print("EEG numeric-marker and alignment checks passed.")
