"""Names for the two-digit marker codes.

One copy for every script. It has to match MARKER_CODES in index.html, and
verify-eeg-contract.py checks that so I do not have to remember.
"""

MARKER_LABELS = {
    "01": "SESSION_START",
    "10": "STIM_ONSET",
    "11": "STIM_OBSERVE",
    "20": "RESP_MATCH",
    "21": "RESP_NO_MATCH",
    "30": "BLOCK_PRACTICE_START",
    "31": "BLOCK_SCORED_START",
    "40": "BLOCK_END",
    "50": "SESSION_END",
    "60": "PAUSE_ON",
    "61": "PAUSE_OFF",
}


def marker_name(code: object) -> str:
    """Name for 1, "1" or "01"; empty when the code is unknown."""
    return MARKER_LABELS.get(str(code).strip().zfill(2), "")
