#!/usr/bin/env python3
"""FTD Detector India — Follow-Through Day signal for Nifty 50 and Bank Nifty."""

import argparse
import json
import os
import sys
from datetime import datetime
from typing import Optional

try:
    import yfinance as yf
except ImportError:
    print("ERROR: yfinance not installed. Run: pip install yfinance", file=sys.stderr)
    sys.exit(1)


def fetch_history(symbol: str, days: int = 80) -> list[dict]:
    ticker = yf.Ticker(symbol)
    df = ticker.history(period=f"{days + 30}d", auto_adjust=True)
    if df is None or df.empty:
        return []
    records = []
    for idx, row in df.iterrows():
        c = float(row["Close"])
        if c != c:
            continue
        records.append({
            "date": idx.strftime("%Y-%m-%d"),
            "open": float(row["Open"]),
            "high": float(row["High"]),
            "low": float(row["Low"]),
            "close": c,
            "volume": int(row["Volume"]),
        })
    records.sort(key=lambda x: x["date"], reverse=True)
    return records[:days]


def find_swing_low(bars: list[dict], window: int = 60) -> tuple[int, float, str]:
    """Find the most recent significant swing low in last `window` bars.

    Returns (days_ago_index, low_close, low_date).
    Swing low = lowest close with at least 2 bars on each side being higher.
    Falls back to simple minimum if no clean swing is found.
    """
    candidates = bars[:window]
    best_idx = 0
    best_close = candidates[0]["close"]

    for i in range(2, len(candidates) - 2):
        c = candidates[i]["close"]
        if (c < candidates[i - 1]["close"] and c < candidates[i - 2]["close"]
                and c < candidates[i + 1]["close"] and c < candidates[i + 2]["close"]):
            if c < best_close:
                best_close = c
                best_idx = i

    if best_idx == 0:
        for i, b in enumerate(candidates):
            if b["close"] < best_close:
                best_close = b["close"]
                best_idx = i

    return best_idx, best_close, candidates[best_idx]["date"]


def count_distribution_days(bars: list[dict], n_sessions: int) -> int:
    """Count distribution days (close down 0.2%+ on higher volume) in last n_sessions."""
    count = 0
    for i in range(min(n_sessions, len(bars) - 1)):
        today = bars[i]
        yesterday = bars[i + 1]
        pct_change = (today["close"] - yesterday["close"]) / yesterday["close"] * 100
        if pct_change <= -0.2 and today["volume"] > yesterday["volume"]:
            count += 1
    return count


def find_recent_ftd(bars: list[dict], low_idx: int, lookback: int = 10) -> Optional[dict]:
    """Look for an FTD in the last `lookback` bars (after the swing low).

    FTD: day 4+ from low, close up 1.7%+, volume > prior day volume.
    bars[0] = most recent. low_idx = index of the swing low bar.
    Bars at index < low_idx are more recent than the low.
    """
    if low_idx < 4:
        return None

    for i in range(min(lookback, low_idx)):
        days_from_low = low_idx - i
        if days_from_low < 4:
            continue
        today = bars[i]
        yesterday = bars[i + 1]
        pct_change = (today["close"] - yesterday["close"]) / yesterday["close"] * 100
        if pct_change >= 1.7 and today["volume"] > yesterday["volume"]:
            return {
                "ftd_date": today["date"],
                "ftd_gain_pct": round(pct_change, 2),
                "days_from_low": days_from_low,
            }
    return None


def analyze_index(symbol: str, label: str, days: int = 80) -> dict:
    """Run full FTD analysis on one index."""
    print(f"  Fetching {label} ({symbol})...", end=" ", flush=True)
    bars = fetch_history(symbol, days=days)
    if not bars:
        print("FAILED")
        return {"error": f"No data for {symbol}", "state": "UNKNOWN", "ftd_gate": "HOLD"}
    print(f"OK ({len(bars)} bars)")

    current = bars[0]["close"]
    high_52w = max(b["close"] for b in bars)
    drawdown_pct = (current - high_52w) / high_52w * 100

    low_idx, low_close, low_date = find_swing_low(bars, window=60)
    days_since_low = low_idx
    rally_pct_from_low = (current - low_close) / low_close * 100

    dd_count_25 = count_distribution_days(bars, 25)
    dd_count_15 = count_distribution_days(bars, 15)
    dd_count_5 = count_distribution_days(bars, 5)

    ftd_info = find_recent_ftd(bars, low_idx, lookback=10) if days_since_low >= 4 else None
    ftd_detected = ftd_info is not None

    # State machine
    correction_threshold = 5.0
    in_correction = drawdown_pct <= -correction_threshold
    price_near_low = rally_pct_from_low < 3.0

    if ftd_detected and dd_count_25 <= 3:
        state = "CONFIRMED_UPTREND"
    elif price_near_low or current <= low_close:
        state = "CORRECTION"
    elif dd_count_25 >= 4 or dd_count_15 >= 3:
        state = "UNDER_PRESSURE"
    elif days_since_low >= 4:
        state = "RALLY_ATTEMPT"
    else:
        state = "EARLY_RALLY"

    gate_map = {
        "CONFIRMED_UPTREND": "GO",
        "RALLY_ATTEMPT": "CAUTION",
        "EARLY_RALLY": "CAUTION",
        "UNDER_PRESSURE": "CAUTION",
        "CORRECTION": "HOLD",
        "UNKNOWN": "HOLD",
    }

    result = {
        "current": round(current, 2),
        "high_52w": round(high_52w, 2),
        "drawdown_pct": round(drawdown_pct, 2),
        "recent_low": round(low_close, 2),
        "low_date": low_date,
        "days_since_low": days_since_low,
        "rally_pct_from_low": round(rally_pct_from_low, 2),
        "ftd_detected": ftd_detected,
        "ftd_date": ftd_info["ftd_date"] if ftd_info else None,
        "ftd_gain_pct": ftd_info["ftd_gain_pct"] if ftd_info else None,
        "state": state,
        "dd_count_25": dd_count_25,
        "dd_count_15": dd_count_15,
        "dd_count_5": dd_count_5,
        "ftd_gate": gate_map[state],
    }
    return result


GUIDANCE = {
    "CONFIRMED_UPTREND": "Full exposure. All setups valid. VCP and momentum buys are on.",
    "RALLY_ATTEMPT": "Build exposure cautiously — 50-75%. Wait for confirmed FTD before full deployment.",
    "EARLY_RALLY": "Light exposure only. Rally is too young (< Day 4). Wait for count to mature.",
    "UNDER_PRESSURE": "Reduce to 30-50%. Distribution accumulating — protect open profits.",
    "CORRECTION": "Capital preservation. No new longs. Raise cash. Wait for a new rally attempt.",
    "UNKNOWN": "Data unavailable. Treat as HOLD.",
}


def derive_overall_state(n50: dict, bnk: dict) -> str:
    """Overall state: both must agree on CONFIRMED_UPTREND; worst state wins otherwise."""
    order = ["CONFIRMED_UPTREND", "RALLY_ATTEMPT", "EARLY_RALLY", "UNDER_PRESSURE", "CORRECTION", "UNKNOWN"]
    s1 = n50.get("state", "UNKNOWN")
    s2 = bnk.get("state", "UNKNOWN")
    i1 = order.index(s1) if s1 in order else len(order) - 1
    i2 = order.index(s2) if s2 in order else len(order) - 1
    return order[max(i1, i2)]


def generate_markdown(nifty: dict, bank: dict, overall_state: str, timestamp: str) -> str:
    lines = [
        "# FTD Detector India — Follow-Through Day Report",
        "",
        f"**Date:** {timestamp}",
        "",
        "---",
        "",
        f"## Overall Market State: {overall_state}",
        "",
        f"> {GUIDANCE.get(overall_state, '')}",
        "",
        "---",
        "",
        "## Nifty 50 (^NSEI)",
        "",
        f"| Metric | Value |",
        f"|--------|-------|",
        f"| Current | {nifty.get('current', 'N/A'):,.0f} |" if isinstance(nifty.get("current"), float) else f"| Current | N/A |",
        f"| 52W High | {nifty.get('high_52w', 0):,.0f} |",
        f"| Drawdown from High | {nifty.get('drawdown_pct', 0):+.1f}% |",
        f"| Recent Low | {nifty.get('recent_low', 0):,.0f} on {nifty.get('low_date', 'N/A')} |",
        f"| Days Since Low | {nifty.get('days_since_low', 0)} |",
        f"| Rally from Low | +{nifty.get('rally_pct_from_low', 0):.1f}% |",
        f"| State | **{nifty.get('state', 'N/A')}** |",
        f"| FTD Detected | {'YES — ' + str(nifty.get('ftd_date', '')) + ' (+' + str(nifty.get('ftd_gain_pct', 0)) + '%)' if nifty.get('ftd_detected') else 'No'} |",
        "",
        "**Distribution Days:**",
        "",
        f"| Window | Count |",
        f"|--------|-------|",
        f"| Last 5 sessions | {nifty.get('dd_count_5', 0)} |",
        f"| Last 15 sessions | {nifty.get('dd_count_15', 0)} |",
        f"| Last 25 sessions | {nifty.get('dd_count_25', 0)} |",
        "",
        "---",
        "",
        "## Bank Nifty (^NSEBANK)",
        "",
    ]

    if "error" in bank:
        lines.append(f"*Data unavailable: {bank['error']}*")
    else:
        lines += [
            f"| Metric | Value |",
            f"|--------|-------|",
            f"| State | **{bank.get('state', 'N/A')}** |",
            f"| Current | {bank.get('current', 0):,.0f} |",
            f"| Drawdown from High | {bank.get('drawdown_pct', 0):+.1f}% |",
            f"| Days Since Low | {bank.get('days_since_low', 0)} |",
            f"| FTD | {'YES — ' + str(bank.get('ftd_date', '')) if bank.get('ftd_detected') else 'No'} |",
            f"| DD (25 sessions) | {bank.get('dd_count_25', 0)} |",
        ]

    lines += [
        "",
        "---",
        "",
        "## Exposure Guidance",
        "",
        f"**{overall_state}** — {GUIDANCE.get(overall_state, '')}",
        "",
        "*Not financial advice. All trading decisions are yours.*",
    ]

    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="FTD Detector India — Nifty 50 + Bank Nifty")
    parser.add_argument("--days", type=int, default=80, help="Days of history to fetch (default: 80)")
    parser.add_argument("--output-dir", default="reports/", help="Output directory")
    args = parser.parse_args()

    print("=" * 60)
    print("FTD Detector India")
    print("Follow-Through Day — Nifty 50 + Bank Nifty")
    print("=" * 60)
    print()

    nifty = analyze_index("^NSEI", "Nifty 50", args.days)
    bank = analyze_index("^NSEBANK", "Bank Nifty", args.days)

    overall_state = derive_overall_state(nifty, bank)
    gate_map = {
        "CONFIRMED_UPTREND": "GO",
        "RALLY_ATTEMPT": "CAUTION",
        "EARLY_RALLY": "CAUTION",
        "UNDER_PRESSURE": "CAUTION",
        "CORRECTION": "HOLD",
        "UNKNOWN": "HOLD",
    }

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    result = {
        "generated_at": timestamp,
        "nifty50": nifty,
        "bank_nifty": bank,
        "overall_state": overall_state,
        "exposure_guidance": GUIDANCE.get(overall_state, ""),
        "ftd_gate": gate_map.get(overall_state, "HOLD"),
    }

    os.makedirs(args.output_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    json_path = os.path.join(args.output_dir, f"ftd_india_{ts}.json")
    md_path = os.path.join(args.output_dir, f"ftd_india_{ts}.md")

    with open(json_path, "w") as f:
        json.dump(result, f, indent=2)
    with open(md_path, "w") as f:
        f.write(generate_markdown(nifty, bank, overall_state, timestamp))

    print()
    print("=" * 60)
    print(f"Overall State: {overall_state}")
    print(f"Gate:          {result['ftd_gate']}")
    print(f"Guidance:      {GUIDANCE.get(overall_state, '')}")
    print()
    print(f"JSON: {json_path}")
    print(f"MD:   {md_path}")


if __name__ == "__main__":
    main()
