"""One test per bug I already fixed once and do not want to fix twice.

The practice-row and marker-name bugs are covered in verify-eeg-contract.py.
No amplifier needed.
"""
import socket
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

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

print("Regression checks passed")
