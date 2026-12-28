"""Synthetic checks for the calibration maths; no amplifier needed."""
import numpy as np
from calibrate_eeg import LABELS, alpha_ratio, channel_status, count_blinks

FS = 500.0
rng = np.random.default_rng(1)
t = np.arange(int(10 * FS)) / FS
hum = 600 * np.sin(2 * np.pi * 60 * t)[:, None]  # shared by all electrodes, as on the real amp


def eeg():
    return rng.normal(0, 8, (len(t), 32)) + hum + 10_000


x = eeg()
assert set(channel_status(x, FS, 60)) == {"OK"}
x[:, 0] = 409_100
x[:, 1] += 340_000
x[:, 2] += 200 * np.sin(2 * np.pi * 3 * t)
x[:, 3] -= hum[:, 0]
x[5, 4] = np.nan
status = channel_status(x, FS, 60)
assert status[:5] == ["FLAT", "OFFSET", "NOISY", "MAINS", "FLAT"], status[:5]
assert set(status[5:]) == {"OK"}, status

ok = ["OK"] * 32
occipital = [LABELS.index(n) for n in ("O1", "Oz", "O2")]
closed = eeg()
closed[:, occipital] += 20 * np.sin(2 * np.pi * 10 * t)[:, None]
assert alpha_ratio(eeg(), closed, ok, FS) > 3
assert 0.6 < alpha_ratio(eeg(), eeg(), ok, FS) < 1.6
bad_back = ["FLAT" if i in occipital else "OK" for i in range(32)]
assert alpha_ratio(eeg(), closed, bad_back, FS) is None

frontal = [LABELS.index(n) for n in ("Fp1", "Fp2")]
blink = eeg()
for start in (1, 3, 5, 7, 9):
    blink[:, frontal] += 150 * np.exp(-((t - start) / 0.08) ** 2)[:, None]
assert count_blinks(blink, ok, FS, 60) == 5
assert count_blinks(eeg(), ok, FS, 60) == 0
assert count_blinks(blink, ["FLAT" if i in frontal else "OK" for i in range(32)], FS, 60) is None
print("Calibration checks passed")
