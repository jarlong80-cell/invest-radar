"""숫자 표기 도우미 (텔레그램 메시지용)."""
from __future__ import annotations

import math

MINUS = "−"


def _ok(x) -> bool:
    return isinstance(x, (int, float)) and math.isfinite(x)


def price_text(value, currency: str, kind: str) -> str:
    if not _ok(value):
        return "–"
    if kind in ("index", "fx"):
        return f"{value:,.2f}" if value < 100 else f"{value:,.1f}"
    if currency == "KRW":
        return f"{value:,.0f}원"
    if currency == "USD":
        return f"${value:,.0f}" if value >= 1000 else f"${value:,.2f}"
    return f"{value:,.2f} {currency}"


def signed_pct(x, nd: int = 1) -> str:
    if not _ok(x):
        return "–"
    sign = "+" if x > 0 else (MINUS if x < 0 else "")
    return f"{sign}{abs(x) * 100:.{nd}f}%"


def arrow_pct(x, nd: int = 1) -> str:
    if not _ok(x):
        return "–"
    mark = "▲" if x > 0 else ("▼" if x < 0 else "–")
    return f"{mark}{abs(x) * 100:.{nd}f}%"


def prob(p) -> str:
    return f"{p * 100:.0f}%" if _ok(p) else "–"
