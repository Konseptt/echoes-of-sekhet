"""One test per bug I already fixed once and do not want to fix twice.

The practice-row and marker-name bugs are covered in verify-eeg-contract.py.
No amplifier needed.
"""
import csv
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from openpyxl import Workbook

import convert_xdf_to_eeg as converter
import eeg_watch
import live_eeg_viewer as viewer
import run_experiment as launcher

# Bug: shared 60 Hz hum plus a few dead electrodes hid the EEG in the live viewer.
FS = 500
t = np.arange(FS * 4) / FS
alpha = 10 * np.sin(2 * np.pi * 10 * t)
raw = np.tile(600 * np.sin(2 * np.pi * 60 * t) + 5_000, (32, 1))
raw[16] += alpha  # the only real "brain" in this file
raw[22] = 409_100  # dead channel
raw[0] = 200 * np.sin(2 * np.pi * 3 * t)  # drunk channel
shown = viewer.scalp_traces(raw, 2)
assert shown.shape == (32, len(t) // 2)
assert np.allclose(shown[16], alpha[::2], atol=1), "hum is back in the viewer"


# Bug: the viewer threw an error on every frame when the marker bridge was not running.
class FakeInlet:
    def info(self):
        return self

    def channel_count(self):
        return 32

    def nominal_srate(self):
        return float(FS)

    def pull_chunk(self, **_):
        return raw.T[:100].tolist(), t[:100].tolist()


drawn = []


def draw_one_frame():
    fig = plt.gcf()
    fig.canvas.draw()  # first draw starts the animation, so this runs update() for real
    drawn.extend(len(line.get_xdata()) for line in fig.axes[0].lines)


viewer.resolve_eeg = lambda *_: FakeInlet()
viewer.resolve_byprop = lambda *_, **__: []  # nobody home
plt.show = draw_one_frame
sys.argv = ["live_eeg_viewer.py"]
viewer.main()
assert drawn and all(n > 0 for n in drawn), "viewer drew nothing without a marker stream"

# Bug: a second launch quietly shared the game port with the old one.
with socket.socket() as busy:
    busy.bind(("127.0.0.1", 0))
    busy.listen()
    port = busy.getsockname()[1]
    assert launcher.port_in_use(port)
assert not launcher.port_in_use(port)

# Bug: after an EEG dropout every later marker landed late. Spike and marker share one timestamp here.
clock = np.arange(0, 20, 1 / FS)
clock = clock[(clock < 5) | (clock >= 7)] + 100  # 2 s of EEG went missing
spike = np.zeros((len(clock), 32))
spike[np.argmin(abs(clock - 115)), 0] = 100
converter.pyxdf.load_xdf = lambda *_: ([
    {"info": {"name": ["amp"], "type": ["EEG"], "nominal_srate": [str(FS)], "desc": [None]},
     "time_series": spike, "time_stamps": clock},
    {"info": {"name": ["GLYPHMIND_Markers"], "type": ["Markers"]},
     "time_series": [["10"], ["50"]], "time_stamps": np.array([115.0, 999.0])},
], {})
converted = converter.load_xdf_as_raw(Path(__file__))
assert len(converted.annotations) == 1, "a marker after the EEG ended was kept"
assert abs(converted.annotations.onset[0] - converted.times[converted._data[0].argmax()]) < 1 / FS

with tempfile.TemporaryDirectory() as temp:
    temp = Path(temp)

    # Bug: a restarted block's old answers were scored with the new answers.
    events = [(10, 2, 0, 1), (20, 2, 700, 1), (10, 2, 9000, 0), (21, 2, 9400, 0)]
    with (temp / "markers.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["code", "block", "trial", "perf_ms"])
        writer.writerows([code, 1, trial, ms] for code, trial, ms, _ in events)
    book = Workbook()
    book.active.title = "Trials"
    book.active.append(["block", "trial", "nback", "trialType", "Resp", "CRESP", "ACC", "RT"])
    book.active.append([1, 2, 1, "scored", 2, 2, 1, 400])
    sheet = book.create_sheet("Events")
    sheet.append(["code", "block", "trial", "perfMs", "delivered", "discarded", "trialType"])
    for code, trial, ms, discarded in events:
        sheet.append([code, 1, trial, ms, 1, discarded, "scored"])
    book.save(temp / "game.xlsx")
    subprocess.run(
        [sys.executable, str(Path(__file__).with_name("compact_eeg_events.py")), "--markers", str(temp / "markers.csv"),
         "--xlsx", str(temp / "game.xlsx"), "-o", str(temp / "out.csv")], check=True, capture_output=True,
    )
    with (temp / "out.csv").open(newline="") as stream:
        joined = list(csv.DictReader(stream))
    assert [(row["resp_code"], row["RT_behavioural"]) for row in joined] == [("21", "400")], joined

    # EEG check: green only with live samples AND a growing file that has both streams in it.
    xdf = temp / "rec.xdf"
    watch = eeg_watch.EegWatch("amp", xdf)

    class Amp:
        rows = [[1.0, 2.0], [1.5, 2.0]]

        def pull_chunk(self, **_):
            return self.rows, []

    def look():
        watch.check_eeg()
        watch.check_recording()
        now = watch.status()
        return now["eeg"], now["recording"]

    watch.inlet = Amp()
    assert look() == (True, False), "no file yet but it says recording"
    xdf.write_bytes(b"amp only")
    look()
    xdf.write_bytes(b"amp only, and bigger")
    assert look() == (True, False), "recording without the marker stream"
    xdf.write_bytes(b"amp GLYPHMIND_Markers and data")
    look()
    assert look() == (True, False), "file is not growing"
    xdf.write_bytes(b"amp GLYPHMIND_Markers and data, more data")
    assert look() == (True, True)
    watch.last_eeg = watch.last_growth = time.monotonic() - eeg_watch.FRESH_SECONDS - 1
    Amp.rows = [[1.0, 2.0], [1.0, 2.0]]
    assert look() == (False, False), "flat EEG and a stopped file must lock the game again"

print("Regression checks passed")
