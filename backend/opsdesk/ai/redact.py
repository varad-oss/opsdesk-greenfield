"""Masks personal identifiers before text leaves for a hosted model (contract §14).

Booking refs (TBOH-123456), ticket numbers, PNRs, dates and amounts are kept: the agent needs them.
"""

import re

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[email]"),
    # card-like: 13-19 digits, optional single spaces or dashes between digits
    (re.compile(r"(?<![\w-])\d(?:[ -]?\d){12,18}(?![\w-])"), "[card]"),
    # phone-like (and 12-digit national IDs): optional +, 10-12 digits with separators
    (re.compile(r"(?<![\w-])\+?\d(?:[ -]?\d){9,11}(?![\w-])"), "[phone]"),
    # PAN (AAAAA9999A) and passport-like (A1234567) document numbers
    (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[doc-number]"),
    (re.compile(r"\b[A-Z]\d{7}\b"), "[doc-number]"),
]


def redact(text: str) -> str:
    for pattern, mask in _PATTERNS:
        text = pattern.sub(mask, text)
    return text
