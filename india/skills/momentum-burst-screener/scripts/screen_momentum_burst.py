#!/usr/bin/env python3
"""
NSE Momentum Burst Screener — Stockbee-style 4%+ single-day surge detection.
Three trigger families: 4% breakout, dollar breakout, range expansion.
Hold window: 3-7 days. No API key required — yfinance only.
"""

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
    "IRCTC.NS","POLYCAB.NS","HAVELLS.NS","MOTHERSON.NS","LAURUSLABS.NS","GLENMARK.NS",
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


def _avg_volume(bars: list[dict], n: int = 20) -> float:
    vols = [b["volume"] for b in bars[1 : n + 1] if b["volume"] > 0]
    return sum(vols) / len(vols) if vols else 1.0


def _avg_true_range(bars: list[dict], n: int = 14) -> float:
    trs = []
    for i in range(min(n, len(bars) - 1)):
        h, l, pc = bars[i]["high"], bars[i]["low"], bars[i + 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    return sum(trs) / len(trs) if trs else 1.0


def _position_size(entry: float, stop: float, account_size: float, risk_pct: float) -> dict:
    risk_per_share = entry - stop
    if risk_per_share <= 0:
        return {"shares": 0, "capital": 0, "actual_risk_pct": 0.0, "note": "Stop above entry"}
    risk_amount = account_size * risk_pct / 100
    shares = int(risk_amount / risk_per_share)
    if shares == 0:
        return {"shares": 0, "capital": 0, "actual_risk_pct": 0.0, "note": "Stock too expensive for account size"}
    capital = shares * entry
    actual_risk = (shares * risk_per_share) / account_size * 100
    return {"shares": shares, "capital": round(capital, 0), "actual_risk_pct": round(actual_risk, 2), "note": ""}


def detect_burst(
    symbol: str,
    bars: list[dict],
    lookback_days: int,
    min_gain: float,
    account_size: float,
    risk_pct: float,
) -> Optional[dict]:
    if len(bars) < 25:
        return None

    avg_vol = _avg_volume(bars, 20)
    avg_atr = _avg_true_range(bars, 14)

    best: Optional[dict] = None

    for i in range(min(lookback_days, len(bars) - 6)):
        bar = bars[i]
        prev = bars[i + 1]

        if prev["close"] <= 0:
            continue

        day_gain = (bar["close"] - prev["close"]) / prev["close"] * 100
        vol_ratio = bar["volume"] / avg_vol if avg_vol > 0 else 0
        hl_range = bar["high"] - bar["low"]
        close_loc = (bar["close"] - bar["low"]) / hl_range if hl_range > 0 else 0
        range_exp = hl_range / avg_atr if avg_atr > 0 else 0

        # Trigger detection
        trigger = None
        if day_gain >= min_gain and vol_ratio >= 1.5 and close_loc >= 0.60:
            trigger = "A"
        elif day_gain >= 3.0 and vol_ratio >= 2.0 and close_loc >= 0.65:
            trigger = "B"
        elif range_exp >= 2.0 and vol_ratio >= 1.5 and day_gain >= 2.5:
            trigger = "C"

        if trigger is None:
            continue

        # Failure filters
        prior_5_gain = 0.0
        if i + 6 < len(bars):
            prior_5_gain = (prev["close"] - bars[i + 6]["close"]) / bars[i + 6]["close"] * 100
        if prior_5_gain > 15.0:
            continue

        prior_5_ranges = [bars[j]["high"] - bars[j]["low"] for j in range(i + 1, min(i + 6, len(bars)))]
        if prior_5_ranges and max(prior_5_ranges) > avg_atr * 1.8:
            continue

        if vol_ratio < 1.2:
            continue

        # Prior contraction check
        prior_5_max_range = max(prior_5_ranges) if prior_5_ranges else avg_atr
        prior_contraction = prior_5_max_range < avg_atr * 0.6

        # Scoring
        trigger_pts = {"A": 30, "B": 22, "C": 15}[trigger]
        vol_pts = 25 if vol_ratio > 3 else (18 if vol_ratio > 2 else 12)
        contraction_pts = 20 if prior_contraction else (10 if prior_5_max_range < avg_atr else 0)
        loc_pts = 15 if close_loc > 0.80 else (10 if close_loc > 0.65 else (5 if close_loc > 0.50 else 0))

        current_price = bars[0]["close"]
        stop_price = bar["low"]
        risk_pct_trade = (current_price - stop_price) / current_price * 100 if current_price > stop_price else 999
        risk_pts = 10 if risk_pct_trade < 5 else (6 if risk_pct_trade < 8 else (2 if risk_pct_trade < 12 else 0))

        score = trigger_pts + vol_pts + contraction_pts + loc_pts + risk_pts
        rating = "A" if score >= 80 else ("B" if score >= 65 else ("C" if score >= 50 else "Watch"))

        days_since = i
        hold_remaining = max(0, 7 - days_since)

        pos = _position_size(current_price, stop_price, account_size, risk_pct)

        candidate = {
            "symbol": symbol,
            "burst_date": bar["date"],
            "days_since_burst": days_since,
            "trigger_type": trigger,
            "day_gain_pct": round(day_gain, 2),
            "volume_ratio": round(vol_ratio, 2),
            "close_location": round(close_loc, 2),
            "range_expansion": round(range_exp, 2),
            "prior_contraction": prior_contraction,
            "score": score,
            "rating": rating,
            "current_price": round(current_price, 2),
            "stop_price": round(stop_price, 2),
            "risk_pct": round(risk_pct_trade, 1),
            "hold_days_remaining": hold_remaining,
            "position": pos,
        }

        # Keep best burst (highest score) per symbol
        if best is None or score > best["score"]:
            best = candidate

    return best


def generate_markdown(results: list[dict], metadata: dict, output_path: str) -> None:
    account_size = metadata["account_size"]
    risk_pct = metadata["risk_pct"]

    lines = [
        f"# India Momentum Burst Screener",
        f"",
        f"**Date:** {metadata['generated_at']} | **Account:** ₹{account_size:,.0f} | **Risk/trade:** {risk_pct}%  "
        f"**Candidates found:** {metadata['candidates_found']}",
        f"",
        "---",
        "",
    ]

    by_rating: dict[str, list[dict]] = {"A": [], "B": [], "C": [], "Watch": []}
    for r in results:
        by_rating[r["rating"]].append(r)

    rating_labels = {
        "A": "Grade A — Strong Burst (Act Now)",
        "B": "Grade B — Good Burst (Consider Entry)",
        "C": "Grade C — Moderate Burst (Small Size)",
        "Watch": "Watch — Monitor Only",
    }

    for rating, label in rating_labels.items():
        group = by_rating[rating]
        if not group:
            continue
        lines += [f"## {label}", ""]
        for r in group:
            pos = r["position"]
            pos_line = (
                pos["note"] if pos.get("note")
                else f"{pos['shares']} shares @ ₹{r['current_price']:.1f} = ₹{pos['capital']:,.0f} | Actual risk: {pos['actual_risk_pct']:.2f}%"
            )
            lines += [
                f"### {r['symbol'].replace('.NS','')} — Trigger {r['trigger_type']} ({r['score']}/100) | {r['days_since_burst']}d ago",
                f"**Price:** ₹{r['current_price']:.1f} | **Stop:** ₹{r['stop_price']:.1f} | **Hold remaining:** {r['hold_days_remaining']}d",
                f"**Day gain:** {r['day_gain_pct']:+.1f}% | **Vol ratio:** {r['volume_ratio']:.2f}x | "
                f"**Close loc:** {r['close_location']:.2f} | **Range exp:** {r['range_expansion']:.2f}x | "
                f"**Prior contraction:** {'Yes' if r['prior_contraction'] else 'No'}",
                f"**Position size (₹{account_size:,.0f} account, {risk_pct}% risk):** {pos_line}",
                "",
                "---",
                "",
            ]

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser(description="NSE Momentum Burst Screener")
    parser.add_argument("--universe", nargs="+", help="Custom symbols (with .NS suffix)")
    parser.add_argument("--lookback-days", type=int, default=3)
    parser.add_argument("--min-gain", type=float, default=4.0)
    parser.add_argument("--account-size", type=float, default=500000)
    parser.add_argument("--risk-pct", type=float, default=2.0)
    parser.add_argument("--output-dir", default="reports/")
    args = parser.parse_args()

    symbols = args.universe or NSE_LIQUID
    print(f"NSE Momentum Burst Screener | {len(symbols)} symbols | lookback {args.lookback_days}d | min gain {args.min_gain}%")

    results = []
    for i, sym in enumerate(symbols):
        print(f"  [{i+1}/{len(symbols)}] {sym}...", end=" ", flush=True)
        bars = fetch_history(sym, days=60)
        if not bars:
            print("no data")
            continue
        candidate = detect_burst(sym, bars, args.lookback_days, args.min_gain, args.account_size, args.risk_pct)
        if candidate:
            print(f"BURST {candidate['trigger_type']} score={candidate['score']} ({candidate['rating']})")
            results.append(candidate)
        else:
            print("no burst")

    results.sort(key=lambda x: x["score"], reverse=True)

    os.makedirs(args.output_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    metadata = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "universe_size": len(symbols),
        "candidates_found": len(results),
        "account_size": args.account_size,
        "risk_pct": args.risk_pct,
        "lookback_days": args.lookback_days,
        "min_gain": args.min_gain,
    }

    json_path = os.path.join(args.output_dir, f"momentum_burst_india_{ts}.json")
    md_path = os.path.join(args.output_dir, f"momentum_burst_india_{ts}.md")

    with open(json_path, "w") as f:
        json.dump({"metadata": metadata, "results": results}, f, indent=2)
    generate_markdown(results, metadata, md_path)

    print(f"\nDone. Found {len(results)} candidates.")
    print(f"  JSON: {json_path}")
    print(f"  MD:   {md_path}")

    if results:
        print("\nTop 5:")
        for r in results[:5]:
            print(f"  {r['symbol']:15} Trigger {r['trigger_type']} Score {r['score']:3d} ({r['rating']}) {r['day_gain_pct']:+.1f}% {r['days_since_burst']}d ago")


if __name__ == "__main__":
    main()
