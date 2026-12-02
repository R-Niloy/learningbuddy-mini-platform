"""Separate patient delivery labels from spoken dialogue."""
import re

PATIENT_EMOTIONS = frozenset({'NEUTRAL', 'SAD', 'HAPPY', 'DEPRESSED', 'ANGRY', 'TIRED'})
# ANXIOUS has appeared in provider replies despite the six-label prompt.
_DELIVERY_LABELS = PATIENT_EMOTIONS | {'ANXIOUS'}
_PREFIX = re.compile(
    r'^\s*(?:\(([A-Za-z]+)\)|\[([A-Za-z]+)\]|\*{1,2}([A-Za-z]+)\*{1,2}|([A-Za-z]+)(?=[.:!?])|([A-Z]+)(?=\s))[.:!?]?\s*'
)


def split_patient_delivery(text: str) -> tuple[str, str | None]:
    """Remove a recognized leading label only when spoken dialogue follows."""
    match = _PREFIX.match(text)
    if match:
        label = next(value for value in match.groups() if value).upper()
        dialogue = text[match.end():].strip()
        if label in _DELIVERY_LABELS and dialogue:
            return dialogue, label
    return text.strip(), None
