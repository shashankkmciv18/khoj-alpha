"""Anchored VWAP (AVWAP) module.

Computes anchored volume-weighted average price from key anchors and how far
the current price sits from each level (in %). Pure calculation on OHLCV bars —
no new data dependency (reuses the same bars the screeners already have).

Anchors:
  fy_start   — Indian financial year start (1 Apr)
  ytd        — calendar year start (1 Jan)
  low_52w    — date of the 52-week lowest low
  high_52w   — date of the 52-week highest high

Each level reports: anchor_date, value, dist_pct (price vs AVWAP), above, and a
reclaim flag (price now above AVWAP after being below within a short lookback).

Bars are dicts with keys: date (YYYY-MM-DD), open, high, low, close, volume.
Input lists are newest-first (as returned by PriceCache.get_history).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional

TRADING_DAYS_52W = 252


def _to_date(s: str) -> date:
    return datetime.strptime(s[:10], "%Y-%m-%d").date()


def _fy_start(ref: date) -> date:
    """Indian financial year start (1 Apr). Jan-Mar belong to the prior FY."""
    year = ref.year if ref.month >= 4 else ref.year - 1
    return date(year, 4, 1)


def _typical(bar: dict) -> float:
    return (bar["high"] + bar["low"] + bar["close"]) / 3.0


def _avwap_series(bars_oldest_first: list[dict]) -> list[float]:
    """Running anchored VWAP aligned to each bar (oldest → newest)."""
    cum_pv = 0.0
    cum_v = 0.0
    out: list[float] = []
    for b in bars_oldest_first:
        v = b.get("volume") or 0
        tp = _typical(b)
        cum_pv += tp * v
        cum_v += v
        out.append(cum_pv / cum_v if cum_v > 0 else tp)
    return out


def compute_avwap(
    bars_oldest_first: list[dict],
    anchor_date: date,
    current_price: float,
    reclaim_lookback: int = 5,
) -> Optional[dict]:
    """AVWAP from anchor_date to the latest bar. None if no bars on/after anchor."""
    seg = [b for b in bars_oldest_first if _to_date(b["date"]) >= anchor_date]
    if not seg:
        return None
    series = _avwap_series(seg)
    value = round(series[-1], 2)
    dist_pct = round((current_price - value) / value * 100, 2) if value else None
    above = current_price >= value

    # reclaim: currently above, but some bar in the recent window closed below its AVWAP
    reclaim = False
    if above and len(series) > 1:
        k = min(reclaim_lookback, len(series))
        if any(b["close"] < s for b, s in zip(seg[-k:], series[-k:])):
            reclaim = True

    return {
        "anchor_date": seg[0]["date"][:10],
        "value": value,
        "dist_pct": dist_pct,
        "above": above,
        "reclaim": reclaim,
        "bars": len(seg),
    }


def avwap_levels(
    bars_newest_first: list[dict],
    current_price: Optional[float] = None,
    reclaim_lookback: int = 5,
) -> dict:
    """Compute all anchored-VWAP levels for one symbol.

    Returns a dict keyed by anchor name; each value is a compute_avwap() dict
    (or None if not enough history for that anchor).
    """
    if not bars_newest_first:
        return {}
    bars = list(reversed(bars_newest_first))  # oldest-first
    if current_price is None:
        current_price = bars_newest_first[0]["close"]

    latest = _to_date(bars[-1]["date"])

    # 52-week window for high/low anchors
    window = bars[-TRADING_DAYS_52W:] if len(bars) > TRADING_DAYS_52W else bars
    low_bar = min(window, key=lambda b: b["low"])
    high_bar = max(window, key=lambda b: b["high"])

    anchors: dict[str, date] = {
        "fy_start": _fy_start(latest),
        "ytd": date(latest.year, 1, 1),
        "low_52w": _to_date(low_bar["date"]),
        "high_52w": _to_date(high_bar["date"]),
    }

    out: dict[str, Optional[dict]] = {}
    for name, adate in anchors.items():
        out[name] = compute_avwap(bars, adate, current_price, reclaim_lookback)
    return out
