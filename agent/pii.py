"""PII (Personally Identifiable Information) masking utilities for customer memory."""

from __future__ import annotations

import re

_PII_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"), "[PHONE_REDACTED]"),
    (re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"), "[ID_REDACTED]"),
    (re.compile(r"(?<!\d)\d{16,19}(?!\d)"), "[CARD_REDACTED]"),
    (re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+"), "[EMAIL_REDACTED]"),
)


def mask_pii(text: str) -> str:
    """Redact common PII (phone, national ID, bank card, email) from text."""
    if not text:
        return text
    masked = text
    for pattern, placeholder in _PII_PATTERNS:
        masked = pattern.sub(placeholder, masked)
    return masked
