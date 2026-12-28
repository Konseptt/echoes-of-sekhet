"""Report recording defects without altering the source XDF or EEG samples."""

import argparse
import json
import math
import re
from pathlib import Path


def inspect_stream(stream):
    info = stream['info']
    times = [float(value) for value in stream['time_stamps']]
    samples = stream['time_series']
    rate = float(info.get('nominal_srate', ['0'])[0])
    channels = int(info['channel_count'][0])
    issues = []
    if not times:
        issues.append('empty stream')
    if len(times) != len(samples):
        issues.append('sample/timestamp count mismatch')
    if any(not math.isfinite(value) for value in times):
        issues.append('nonfinite timestamps')
    intervals = [b - a for a, b in zip(times, times[1:])]
    if any(value <= 0 for value in intervals):
        issues.append('duplicate or decreasing timestamps')
    if any(len(row) != channels for row in samples):
        issues.append('sample channel count mismatch')
    is_eeg = info.get('type', [''])[0].lower() == 'eeg'
    is_markers = info.get('name', [''])[0] == 'GLYPHMIND_Markers'
    if is_eeg:
        if not math.isfinite(rate) or rate <= 0:
            issues.append('invalid EEG nominal sampling rate')
        try:
            if any(not math.isfinite(float(value)) for row in samples for value in row):
                issues.append('nonfinite EEG values')
        except (ValueError, TypeError):
            issues.append('nonnumeric EEG values')
    if is_markers and any(
        len(row) != 1 or re.fullmatch(r'[0-9]{2}', str(row[0])) is None
        for row in samples
    ):
        issues.append('markers must contain one two-digit text value (00-99)')
    # A gap candidate is descriptive; protocol-specific acceptance needs lab validation.
    gaps = [value for value in intervals if rate > 0 and value > 1.5 / rate]
    if is_eeg and gaps:
        issues.append('EEG timestamp gap candidates; inspect acquisition interruptions')
    duration = times[-1] - times[0] if len(times) > 1 else 0
    def finite_or_none(value):
        return value if value is not None and math.isfinite(value) else None

    return {
        'name': info.get('name', [''])[0], 'type': info.get('type', [''])[0],
        'samples': len(samples), 'channels': channels, 'nominal_srate_hz': finite_or_none(rate),
        'duration_seconds': finite_or_none(duration),
        'observed_srate_hz': finite_or_none((len(times) - 1) / duration if duration > 0 else None),
        'gap_candidates': len(gaps),
        'largest_interval_seconds': finite_or_none(max(intervals, default=None)),
        'issues': issues,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('xdf', type=Path)
    args = parser.parse_args()
    import pyxdf

    # Preserve gaps and timestamp jitter for QC while applying recorded clock offsets.
    streams, _ = pyxdf.load_xdf(str(args.xdf), synchronize_clocks=True, dejitter_timestamps=False)
    reports = [inspect_stream(stream) for stream in streams]
    issues = []
    if sum(report['type'].lower() == 'eeg' for report in reports) != 1:
        issues.append('expected exactly one EEG stream for this lab setup')
    if sum(report['name'] == 'GLYPHMIND_Markers' for report in reports) != 1:
        issues.append('expected exactly one GLYPHMIND_Markers stream')
    print(json.dumps({'streams': reports, 'issues': issues,
                      'timing_validation': 'Display onset and response latency require hardware measurement.'},
                     indent=2, allow_nan=False))
    return int(bool(issues or any(report['issues'] for report in reports)))


if __name__ == '__main__':
    raise SystemExit(main())
