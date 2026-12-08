"""Small password-check helper for the single-owner hosted demo."""

from __future__ import annotations

import hmac


def verify_password(candidate: str, expected: str) -> bool:
    """Compare configured credentials without leaking comparison timing."""
    return bool(candidate and expected) and hmac.compare_digest(candidate, expected)
