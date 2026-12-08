"""Exact money handling using integer minor units (cents, paise, pence...)."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

ZERO_DECIMAL = {"JPY", "KRW", "VND", "CLP", "ISK", "UGX", "XAF", "XOF", "PYG", "RWF"}
THREE_DECIMAL = {"BHD", "KWD", "OMR", "JOD", "TND", "IQD", "LYD"}


class MoneyError(ValueError):
    pass


def decimals_for(currency: str | None) -> int:
    code = (currency or "").upper()
    if code in ZERO_DECIMAL:
        return 0
    if code in THREE_DECIMAL:
        return 3
    return 2


def parse_amount(text: str, decimals: int = 2) -> int:
    """'1,234.50' -> 123450. Rejects negatives, zero, and more precision than ``decimals``."""
    cleaned = re.sub(r"[\s_]", "", text.strip())
    cleaned = re.sub(r"^[^\d\-.]+|[^\d.]+$", "", cleaned)  # leading/trailing currency symbols/codes
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", cleaned):
        cleaned = cleaned.replace(",", "")
    try:
        value = Decimal(cleaned)
    except InvalidOperation as exc:
        raise MoneyError(f"not a valid amount: {text!r}") from exc
    if not value.is_finite() or value <= 0:
        raise MoneyError(f"amount must be positive: {text!r}")
    scaled = value * (10 ** decimals)
    if scaled != scaled.to_integral_value():
        raise MoneyError(f"{text!r} has more than {decimals} decimal places")
    return int(scaled)


def format_amount(minor: int, decimals: int = 2) -> str:
    sign = "-" if minor < 0 else ""
    minor = abs(minor)
    if decimals == 0:
        return f"{sign}{minor:,}"
    whole, frac = divmod(minor, 10 ** decimals)
    return f"{sign}{whole:,}.{frac:0{decimals}d}"
