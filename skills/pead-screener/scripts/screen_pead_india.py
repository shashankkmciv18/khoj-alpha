#!/usr/bin/env python3
"""
PEAD Screener India — Post-Earnings Announcement Drift
Autonomously detects gap-up events on NSE stocks and classifies PEAD setup phase.
No API key required — uses yfinance.
"""

import argparse
import json
import os
import sys
from datetime import datetime, date
from typing import Optional

try:
    import yfinance as yf
except ImportError:
    print("ERROR: yfinance not installed. Run: pip install yfinance", file=sys.stderr)
    sys.exit(1)

from pathlib import Path as _Path
sys.path.insert(0, str(_Path(__file__).parent.parent.parent.parent / "dashboard"))
try:
    from price_cache import PriceCache as _PriceCache
    _disk_cache = _PriceCache()
except Exception:
    _disk_cache = None

NSE_LIQUID = [
    "RELIANCE.NS","TCS.NS","HDFCBANK.NS","INFY.NS","ICICIBANK.NS","HINDUNILVR.NS",
    "ITC.NS","SBIN.NS","BAJFINANCE.NS","BHARTIARTL.NS","KOTAKBANK.NS","LT.NS",
    "AXISBANK.NS","ASIANPAINT.NS","MARUTI.NS","SUNPHARMA.NS","ULTRACEMCO.NS",
    "WIPRO.NS","TITAN.NS","POWERGRID.NS","NTPC.NS","TECHM.NS","HCLTECH.NS",
    "BAJAJFINSV.NS","DRREDDY.NS","CIPLA.NS","DIVISLAB.NS","TATAMOTORS.NS",
    "JSWSTEEL.NS","TATASTEEL.NS","HINDALCO.NS","BPCL.NS","COALINDIA.NS",
    "HEROMOTOCO.NS","EICHERMOT.NS","APOLLOHOSP.NS","DABUR.NS","PIDILITIND.NS",
    "SBILIFE.NS","HDFCLIFE.NS","BRITANNIA.NS","LUPIN.NS","TORNTPHARM.NS",
    "SHREECEM.NS","VEDL.NS","SAIL.NS","NMDC.NS","BANDHANBNK.NS","UNIONBANK.NS",
    "SHRIRAMFIN.NS","INDUSINDBK.NS","WELCORP.NS","GRANULES.NS","PFC.NS",
    "IRCTC.NS","POLYCAB.NS","HAVELLS.NS","MOTHERSON.NS","ZENTEC.NS",
    "LAURUSLABS.NS","GLENMARK.NS",
]


def fetch_history(symbol: str, days: int = 60) -> list[dict]:
    if _disk_cache and _disk_cache.is_fresh(symbol):
        rows = _disk_cache.get_history(symbol, days)
        if rows:
            return rows
    try:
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
        records = records[:days]
        if _disk_cache and records:
            _disk_cache.upsert_history(symbol, records)
        return records
    except Exception as exc:
        print(f"  WARN: {symbol}: {exc}", file=sys.stderr)
        return []


def compute_avg_volume(bars: list[dict], end_idx: int, window: int = 20) -> float:
    start = end_idx + 1
    end = start + window
    subset = bars[start:end]
    if not subset:
        return 0.0
    return sum(b["volume"] for b in subset) / len(subset)


def compute_position_size(
    entry: float, stop: float, account_size: float, risk_pct: float
) -> dict:
    risk_amount = account_size * risk_pct / 100
    risk_per_share = entry - stop
    if risk_per_share <= 0:
        return {"shares": 0, "capital": 0, "actual_risk_pct": 0, "note": "Stop above entry"}
    shares = int(risk_amount / risk_per_share)
    if shares == 0:
        return {"shares": 0, "capital": 0, "actual_risk_pct": 0, "note": "Stock too expensive for account size — watchlist only"}
    capital = shares * entry
    actual_risk_pct = (shares * risk_per_share) / account_size * 100
    return {"shares": shares, "capital": round(capital, 0), "actual_risk_pct": round(actual_risk_pct, 2), "note": ""}


def score_setup(gap_pct: float, vol_ratio: float, close_loc: float, days_since: int) -> int:
    score = 0
    if gap_pct > 8:
        score += 25
    elif gap_pct > 5:
        score += 18
    elif gap_pct > 3:
        score += 12

    if vol_ratio > 3:
        score += 25
    elif vol_ratio > 2:
        score += 18
    elif vol_ratio > 1.5:
        score += 10

    if close_loc >= 0.75:
        score += 25
    elif close_loc >= 0.50:
        score += 15
    else:
        score += 5

    if days_since <= 3:
        score += 25
    elif days_since <= 7:
        score += 15
    elif days_since <= 14:
        score += 5

    return score


def classify_phase(
    current_price: float,
    event_close: float,
    event_open: float,
    event_high: float,
    bars_since_event: list[dict],
) -> str:
    if current_price < event_open:
        return "FAILED"

    above_high_pct = (current_price - event_high) / event_high * 100
    if above_high_pct > 10:
        return "EXTENDED"

    # Count red candles since event
    red_count = sum(1 for b in bars_since_event if b["close"] < b["open"])
    total = len(bars_since_event)

    if total >= 1 and red_count >= 1 and current_price > event_open:
        return "RED_CANDLE_PULLBACK"

    if current_price >= event_close:
        return "ACTIVE_DRIFT"

    return "BREAKOUT_HOLD"


def analyze_symbol(
    symbol: str,
    lookback_days: int,
    min_gap: float,
    account_size: float,
    risk_pct: float,
) -> Optional[dict]:
    bars = fetch_history(symbol, days=50)
    if len(bars) < 25:
        return None

    today_str = bars[0]["date"]

    # Scan for gap-up event in last lookback_days (bars[0] = most recent)
    # bars are most-recent-first; scan bars[0..lookback_days-1]
    for i in range(min(lookback_days, len(bars) - 1)):
        bar = bars[i]
        prev_bar = bars[i + 1]

        prior_close = prev_bar["close"]
        if prior_close <= 0:
            continue

        gap_pct = (bar["open"] - prior_close) / prior_close * 100
        if gap_pct < min_gap:
            continue

        # Must close positive
        if bar["close"] <= bar["open"]:
            continue

        # Volume check
        avg_vol = compute_avg_volume(bars, end_idx=i, window=20)
        if avg_vol <= 0:
            continue
        vol_ratio = bar["volume"] / avg_vol
        if vol_ratio < 2.0:
            continue

        # Found event
        event_date = bar["date"]
        event_open = bar["open"]
        event_close = bar["close"]
        event_high = bar["high"]
        initial_gap_pct = gap_pct
        event_day_gain = (event_close - prior_close) / prior_close * 100

        close_loc = (bar["close"] - bar["low"]) / (bar["high"] - bar["low"]) if (bar["high"] - bar["low"]) > 0 else 0.5

        # Days since event (i == 0 means event was today)
        days_since = i

        # Bars since event (bars[0..i-1]) — most recent first
        bars_since = bars[:i] if i > 0 else []

        current_price = bars[0]["close"]
        stop_price = event_open

        phase = classify_phase(current_price, event_close, event_open, event_high, bars_since)

        score = score_setup(initial_gap_pct, vol_ratio, close_loc, days_since)
        risk_from_entry = (current_price - stop_price) / current_price * 100
        position = compute_position_size(current_price, stop_price, account_size, risk_pct)

        return {
            "symbol": symbol,
            "event_date": event_date,
            "today": today_str,
            "days_since_event": days_since,
            "initial_gap_pct": round(initial_gap_pct, 1),
            "event_day_gain": round(event_day_gain, 1),
            "volume_ratio": round(vol_ratio, 2),
            "close_location": round(close_loc, 2),
            "phase": phase,
            "current_price": round(current_price, 1),
            "event_high": round(event_high, 1),
            "stop_price": round(stop_price, 1),
            "risk_pct": round(risk_from_entry, 1),
            "score": score,
            "position": position,
        }

    return None


def is_actionable(r: dict) -> bool:
    return r["phase"] in ("ACTIVE_DRIFT", "RED_CANDLE_PULLBACK") and r["risk_pct"] <= 15


def generate_markdown(results: list[dict], metadata: dict, output_path: str) -> None:
    account_size = metadata["account_size"]
    risk_pct = metadata["risk_pct"]
    actionable = [r for r in results if is_actionable(r)]
    watchlist = [r for r in results if not is_actionable(r)]

    lines = [
        "# India PEAD Screener — NSE",
        "",
        f"**Date:** {metadata['generated_at']} | **Account:** ₹{account_size:,.0f} | "
        f"**Risk/trade:** {risk_pct}% | **Candidates:** {len(results)}",
        "",
        "---",
        "",
    ]

    def fmt(r: dict) -> list[str]:
        sym = r["symbol"].replace(".NS", "")
        pos = r["position"]
        out = [
            f"### {sym} — {r['phase']} ({r['score']}/100)",
            f"**Price:** ₹{r['current_price']} | **Stop:** ₹{r['stop_price']} | "
            f"**Event date:** {r['event_date']} | **Days since:** {r['days_since_event']}",
            f"**Gap:** {r['initial_gap_pct']:+.1f}% | **Event gain:** {r['event_day_gain']:+.1f}% | "
            f"**Vol ratio:** {r['volume_ratio']:.2f}x | **Risk from entry:** {r['risk_pct']:.1f}%",
        ]
        if pos["note"]:
            out.append(f"**Position size:** {pos['note']}")
        elif pos["shares"] > 0:
            out.append(
                f"**Position size (₹{account_size:,.0f} account, {risk_pct}% risk):** "
                f"{pos['shares']} shares @ ₹{r['current_price']} = ₹{pos['capital']:,.0f} | "
                f"Actual risk: {pos['actual_risk_pct']:.2f}%"
            )
        out += ["", "---", ""]
        return out

    if actionable:
        lines += ["## Actionable — Enter Now", ""]
        for r in actionable:
            lines.extend(fmt(r))

    if watchlist:
        lines += ["## Watchlist — Not Yet Buyable", ""]
        for r in watchlist:
            lines.extend(fmt(r))

    lines += [
        "## Manual Review Checklist",
        "",
        "- [ ] Confirm fundamental catalyst (earnings beat, guidance raise, contract win)",
        "- [ ] Volume dry-up on pullback days (confirms accumulation)",
        "- [ ] No secondary gap-down since event day",
        "- [ ] Regime check green (market-breadth-analyzer)",
        "- [ ] Total portfolio heat within budget before placing order",
        "",
        "*Not financial advice. All decisions are yours.*",
    ]

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser(description="PEAD Screener India")
    parser.add_argument("--universe", nargs="+", help="NSE symbols (with .NS suffix)")
    parser.add_argument("--lookback-days", type=int, default=14)
    parser.add_argument("--min-gap", type=float, default=3.0, help="Min gap-up %% on event day")
    parser.add_argument("--account-size", type=float, default=500000)
    parser.add_argument("--risk-pct", type=float, default=2.0)
    parser.add_argument("--output-dir", default="reports/")
    args = parser.parse_args()

    symbols = args.universe or NSE_LIQUID
    print("=" * 70)
    print("India PEAD Screener — Post-Earnings Announcement Drift")
    print("=" * 70)
    print(f"\nUniverse: {len(symbols)} stocks | Lookback: {args.lookback_days} days | Min gap: {args.min_gap}%\n")

    results = []
    for i, sym in enumerate(symbols):
        print(f"  [{i+1}/{len(symbols)}] {sym}...", end=" ", flush=True)
        r = analyze_symbol(sym, args.lookback_days, args.min_gap, args.account_size, args.risk_pct)
        if r:
            print(f"FOUND — {r['phase']} score={r['score']}")
            results.append(r)
        else:
            print("no event")

    results.sort(key=lambda x: x["score"], reverse=True)

    os.makedirs(args.output_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    json_file = os.path.join(args.output_dir, f"pead_india_{timestamp}.json")
    md_file = os.path.join(args.output_dir, f"pead_india_{timestamp}.md")

    metadata = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "universe_size": len(symbols),
        "candidates_found": len(results),
        "account_size": args.account_size,
        "risk_pct": args.risk_pct,
        "lookback_days": args.lookback_days,
        "min_gap": args.min_gap,
    }

    payload = {**metadata, "candidates": results}
    with open(json_file, "w") as f:
        json.dump(payload, f, indent=2)

    generate_markdown(results, metadata, md_file)

    print(f"\n{'=' * 70}")
    print(f"PEAD Screening Complete — {len(results)} candidates found")
    actionable = [r for r in results if is_actionable(r)]
    print(f"Actionable now: {len(actionable)}")
    for r in results[:5]:
        print(f"  {r['symbol']:15} score={r['score']:3d}  phase={r['phase']}")
    print(f"\n  JSON: {json_file}")
    print(f"  MD:   {md_file}\n")


if __name__ == "__main__":
    main()
