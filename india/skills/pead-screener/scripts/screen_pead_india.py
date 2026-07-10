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

# Nifty Midcap 150 — where PEAD edge is strongest (thin coverage, slow repricing)
NSE_MIDCAP = [
    # Financials
    "ABCAPITAL.NS","AUBANK.NS","CANFINHOME.NS","CHOLAFIN.NS","CREDITACC.NS",
    "FEDERALBNK.NS","HDFCAMC.NS","IDFCFIRSTB.NS","M&MFIN.NS","MANAPPURAM.NS",
    "MFSL.NS","MUTHOOTFIN.NS","PNB.NS","UJJIVANSFB.NS","CAMS.NS","CDSL.NS",
    # IT / Tech
    "COFORGE.NS","CYIENT.NS","HAPPSTMNDS.NS","KPITTECH.NS","LTIM.NS","LTTS.NS",
    "MPHASIS.NS","OFSS.NS","PERSISTENT.NS","TANLA.NS","TATAELXSI.NS","ROUTE.NS",
    # Pharma / Healthcare
    "AJANTPHARM.NS","ALKEM.NS","APLLTD.NS","BIOCON.NS","GLENMARK.NS","LALPATHLAB.NS",
    "MAXHEALTH.NS","METROPOLIS.NS","NATCOPHARM.NS","NAVINFLUOR.NS","SANOFI.NS",
    "SUVENPHAR.NS","THYROCARE.NS","ZYDUSLIFE.NS","IPCA.NS","JBCHEPHARM.NS",
    # Auto / Auto ancillary
    "APOLLOTYRE.NS","BALKRISIND.NS","BHARATFORG.NS","ESCORTS.NS","EXIDEIND.NS",
    "SONACOMS.NS","TIINDIA.NS","TIMKEN.NS","TVSMOTORS.NS","UNOMINDA.NS",
    # Consumer / FMCG
    "BATAINDIA.NS","EMAMILTD.NS","MARICO.NS","PAGEIND.NS","RADICO.NS",
    "RELAXO.NS","UBL.NS","VAIBHAVGBL.NS","WHIRLPOOL.NS","VSTIND.NS",
    # Capital goods / Industrials
    "CUMMINSIND.NS","ENGINERSIN.NS","HONAUT.NS","SKFINDIA.NS","THERMAX.NS",
    "NBCC.NS","RITES.NS","SCHNEIDER.NS","TRITURBINE.NS","GRINDWELL.NS",
    # Chemicals
    "ATUL.NS","DEEPAKNTR.NS","FLUOROCHEM.NS","GNFC.NS","GSFC.NS","SUMICHEM.NS",
    "PIDILITIND.NS","VINDHYATEL.NS","NOCIL.NS","SUDARSCHEM.NS",
    # Real estate / Infra
    "BRIGADE.NS","GODREJPROP.NS","PRESTIGE.NS","DELHIVERY.NS","NAUKRI.NS",
    # Materials / Cement
    "JKCEMENT.NS","RAMCOCEM.NS","TRIDENT.NS","SUPREMEIND.NS","PRINCEPIPES.NS",
    # Diversified
    "ASTRAL.NS","BERGEPAINT.NS","DIXON.NS","INOXWIND.NS","JSWENERGY.NS",
    "JUBLFOOD.NS","KAJARIACER.NS","KANSAINER.NS","KEI.NS","TATACOMM.NS",
    "TATACHEM.NS","VGUARD.NS","VOLTAS.NS","BLUESTARCO.NS","CROMPTON.NS",
    "RAJESHEXPO.NS","INDUSTOWER.NS","IRFC.NS","CRISIL.NS","GICRE.NS",
]

NSE_UNIVERSE = list(dict.fromkeys(NSE_LIQUID + NSE_MIDCAP))  # deduplicated, large+mid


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


def fetch_earnings_history(symbol: str) -> list[dict]:
    """Fetch last 4 quarters of earnings surprise data. Cached 90 days."""
    if _disk_cache and _disk_cache.is_earnings_fresh(symbol):
        return _disk_cache.get_earnings_history(symbol)
    try:
        ticker = yf.Ticker(symbol)
        eh = ticker.earnings_history
        if eh is None or eh.empty:
            return []
        rows = []
        for quarter, row in eh.iterrows():
            actual = row.get("epsActual")
            estimate = row.get("epsEstimate")
            surprise = row.get("surprisePercent")
            beat = None
            if actual is not None and estimate is not None and str(actual) != "nan" and str(estimate) != "nan":
                beat = 1 if float(actual) >= float(estimate) else 0
            rows.append({
                "quarter": str(quarter.date()),
                "eps_actual": float(actual) if actual is not None and str(actual) != "nan" else None,
                "eps_estimate": float(estimate) if estimate is not None and str(estimate) != "nan" else None,
                "surprise_pct": float(surprise) if surprise is not None and str(surprise) != "nan" else None,
                "beat": beat,
            })
        rows.sort(key=lambda x: x["quarter"], reverse=True)
        rows = rows[:4]
        if _disk_cache and rows:
            _disk_cache.upsert_earnings(symbol, rows)
        return rows
    except Exception as exc:
        print(f"  WARN earnings {symbol}: {exc}", file=sys.stderr)
        return []


def compute_sue_modifier(quarters: list[dict]) -> int:
    """
    Returns -20 to +30 point modifier based on multi-quarter earnings surprise history.
    quarters: newest-first list of dicts with keys: beat, surprise_pct
    """
    if not quarters:
        return 0

    beats = [q["beat"] for q in quarters if q["beat"] is not None]
    surprises = [q["surprise_pct"] for q in quarters if q["surprise_pct"] is not None]

    if not beats:
        return 0

    modifier = 0

    # Beat streak (consecutive from most recent)
    streak = 0
    for b in beats:
        if b == 1:
            streak += 1
        else:
            break
    if streak == 4:
        modifier += 30
    elif streak == 3:
        modifier += 20
    elif streak == 2:
        modifier += 12
    elif streak == 1:
        modifier += 5

    # Miss streak penalty
    miss_streak = 0
    for b in beats:
        if b == 0:
            miss_streak += 1
        else:
            break
    if miss_streak >= 3:
        modifier -= 20
    elif miss_streak == 2:
        modifier -= 12
    elif miss_streak == 1:
        modifier -= 5

    # Magnitude of most recent surprise
    if surprises:
        latest = surprises[0]
        if latest > 0.15:
            modifier += 8
        elif latest > 0.08:
            modifier += 4
        elif latest < -0.10:
            modifier -= 8
        elif latest < -0.05:
            modifier -= 4

    # Accelerating beat: latest surprise bigger than prior
    if len(surprises) >= 2 and len(beats) >= 2 and beats[0] == 1 and beats[1] == 1:
        if surprises[0] > surprises[1]:
            modifier += 5

    return max(-20, min(30, modifier))


def earnings_interpretation(quarters: list[dict], sue_mod: int) -> str:
    """Human-readable one-liner for the earnings history."""
    if not quarters:
        return "No earnings estimate data available."

    beats = [q["beat"] for q in quarters if q["beat"] is not None]
    surprises = [q["surprise_pct"] for q in quarters if q["surprise_pct"] is not None]
    if not beats:
        return "No analyst estimates to compare against."

    n = len(beats)
    beat_count = sum(beats)

    # Consecutive streak from most recent
    streak = 0
    for b in beats:
        if b == 1:
            streak += 1
        else:
            break
    miss_streak = 0
    for b in beats:
        if b == 0:
            miss_streak += 1
        else:
            break

    latest_pct = f"{surprises[0]*100:+.1f}%" if surprises else "?"

    if miss_streak >= 3:
        return (
            f"{miss_streak} consecutive misses (latest {latest_pct}) — "
            "serial earnings disappointer. Gap likely sentiment/news-driven, not fundamental. "
            "Exit fast if price fails event open."
        )
    if miss_streak == 2:
        return (
            f"2 consecutive misses (latest {latest_pct}) — "
            "earnings trend working against drift. Use tighter stop, smaller size."
        )
    if miss_streak == 1 and beat_count == 0:
        return (
            f"All {n} quarters missed (latest {latest_pct}) — "
            "no fundamental support. Trade price action only, not drift thesis."
        )
    if streak == 4:
        accel = surprises[0] > surprises[1] if len(surprises) >= 2 else False
        return (
            f"4 consecutive beats (latest {latest_pct}"
            f"{', accelerating' if accel else ''}) — "
            "strong fundamental momentum. Classic PEAD setup. Full position warranted."
        )
    if streak == 3:
        return (
            f"3 consecutive beats (latest {latest_pct}) — "
            "solid earnings trend supports drift. Good setup."
        )
    if streak == 2:
        accel = surprises[0] > surprises[1] if len(surprises) >= 2 else False
        return (
            f"2 consecutive beats (latest {latest_pct}"
            f"{', accelerating' if accel else ''}) — "
            "improving earnings trend. Standard size."
        )
    if streak == 1:
        return (
            f"Beat last quarter ({latest_pct}) after prior miss — "
            "recovery, not yet confirmed trend. Reduced size, watch next result."
        )
    if beat_count > n // 2:
        return (
            f"{beat_count}/{n} quarters beat (latest {latest_pct}) — "
            "mixed but leaning positive. Standard setup."
        )
    return (
        f"{beat_count}/{n} quarters beat (latest {latest_pct}) — "
        "mixed earnings record. Treat as price-action trade, not PEAD drift."
    )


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


def compute_entry(
    phase: str,
    current_price: float,
    event_close: float,
    event_open: float,
    bars_since: list[dict],
) -> dict:
    """
    Returns entry_price, entry_type, entry_note for the current phase.
    RED_CANDLE_PULLBACK → stop-limit above most recent red candle high.
    ACTIVE_DRIFT        → market order at open next session.
    Others              → no actionable entry.
    """
    if phase == "RED_CANDLE_PULLBACK":
        # Find highest red candle high among bars since event (newest first)
        red_bars = [b for b in bars_since if b["close"] < b["open"]]
        if red_bars:
            # Use most recent red candle's high as trigger
            trigger = red_bars[0]["high"]
            return {
                "entry_price": round(trigger, 1),
                "entry_type": "STOP_LIMIT",
                "entry_note": f"Buy stop above ₹{trigger:.1f} (most recent red candle high). Place stop-limit order.",
            }
        # Fallback: no red candle found (phase mismatch edge case)
        return {
            "entry_price": round(current_price, 1),
            "entry_type": "MARKET",
            "entry_note": "No clear red candle — enter at market if price holds above event open.",
        }

    if phase == "ACTIVE_DRIFT":
        return {
            "entry_price": round(current_price, 1),
            "entry_type": "MARKET",
            "entry_note": "Drift active. Market order at open next session or limit near current price.",
        }

    return {
        "entry_price": None,
        "entry_type": "WAIT",
        "entry_note": f"Phase {phase} — not yet actionable. No entry.",
    }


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

        base_score = score_setup(initial_gap_pct, vol_ratio, close_loc, days_since)
        earnings_q = fetch_earnings_history(symbol)
        sue_mod = compute_sue_modifier(earnings_q)
        score = base_score + sue_mod
        interpretation = earnings_interpretation(earnings_q, sue_mod)

        entry = compute_entry(phase, current_price, event_close, event_open, bars_since)
        entry_price = entry["entry_price"] or current_price
        risk_from_entry = (entry_price - stop_price) / entry_price * 100 if entry_price > stop_price else 0.0
        position = compute_position_size(entry_price, stop_price, account_size, risk_pct)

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
            "entry_price": round(entry_price, 1),
            "entry_type": entry["entry_type"],
            "entry_note": entry["entry_note"],
            "risk_pct": round(risk_from_entry, 1),
            "base_score": base_score,
            "sue_modifier": sue_mod,
            "score": score,
            "earnings_quarters": earnings_q,
            "earnings_interpretation": interpretation,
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
        sue_mod = r.get("sue_modifier", 0)
        score_str = f"{r['score']} (base {r.get('base_score', r['score'])}{sue_mod:+d} SUE)"
        out = [
            f"### {sym} — {r['phase']} (score: {score_str})",
            f"**Price:** ₹{r['current_price']} | **Stop:** ₹{r['stop_price']} | "
            f"**Event date:** {r['event_date']} | **Days since:** {r['days_since_event']}",
            f"**Gap:** {r['initial_gap_pct']:+.1f}% | **Event gain:** {r['event_day_gain']:+.1f}% | "
            f"**Vol ratio:** {r['volume_ratio']:.2f}x | **Risk from entry:** {r['risk_pct']:.1f}%",
        ]
        # Earnings streak line
        eq = r.get("earnings_quarters", [])
        if eq:
            beat_map = {1: "BEAT", 0: "MISS", None: "?"}
            pct_map = lambda q: f"{q['surprise_pct']*100:+.1f}%" if q.get("surprise_pct") is not None else "?"
            streak_parts = [f"{beat_map[q['beat']]}({pct_map(q)})" for q in eq]
            out.append(f"**Earnings last {len(eq)}Q (newest→oldest):** {' | '.join(streak_parts)}")
        else:
            out.append("**Earnings history:** not available")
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

    symbols = args.universe or NSE_UNIVERSE
    print("=" * 70)
    print("India PEAD Screener — Post-Earnings Announcement Drift")
    print("=" * 70)
    print(f"\nUniverse: {len(symbols)} stocks | Lookback: {args.lookback_days} days | Min gap: {args.min_gap}%\n")

    results = []
    for i, sym in enumerate(symbols):
        print(f"  [{i+1}/{len(symbols)}] {sym}...", end=" ", flush=True)
        r = analyze_symbol(sym, args.lookback_days, args.min_gap, args.account_size, args.risk_pct)
        if r:
            sue_mod = r.get("sue_modifier", 0)
            print(f"FOUND — {r['phase']} score={r['score']} (base={r.get('base_score', r['score'])}, SUE={sue_mod:+d})")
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
