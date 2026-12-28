"""Synthetic checks for recording QC; no amplifier or participant data required."""
import copy
import json
from check_xdf_quality import inspect_stream


stream = {'info': {'name': ['actiCHamp'], 'type': ['EEG'],
                   'nominal_srate': ['500'], 'channel_count': ['2']},
          'time_stamps': [10, 10.002, 10.004],
          'time_series': [[1, 2], [2, 3], [3, 4]]}
assert not inspect_stream(stream)['issues']
broken = copy.deepcopy(stream)
broken['time_stamps'] = [10, 10.002, 10.020]
assert inspect_stream(broken)['gap_candidates'] == 1
broken['time_stamps'] = [10, 10, float('nan')]
broken['time_series'][0][0] = float('inf')
report = inspect_stream(broken)
assert 'duplicate or decreasing timestamps' in report['issues']
assert 'nonfinite timestamps' in report['issues']
assert 'nonfinite EEG values' in report['issues']
json.dumps(report, allow_nan=False)
markers = {'info': {'name': ['GLYPHMIND_Markers'], 'type': ['Markers'],
                    'nominal_srate': ['0'], 'channel_count': ['1']},
           'time_stamps': [10, 11], 'time_series': [['10'], ['20']]}
assert not inspect_stream(markers)['issues']
markers['time_series'][1] = ['stimulus']
assert inspect_stream(markers)['issues']
markers['time_series'] = [['10'], ['1']]
assert any('two-digit' in issue for issue in inspect_stream(markers)['issues'])
print('XDF quality checks passed')
