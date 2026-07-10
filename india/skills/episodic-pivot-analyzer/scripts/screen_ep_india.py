#!/usr/bin/env python3
"""
Episodic Pivot Analyzer India — Stockbee-style Day 1/Day 2 EP detection for NSE.
Detects single-day moves 4%+ on 2.5x+ volume, grades A/B/C, computes entry windows.
No API key required — uses yfinance.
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
    "IRCTC.NS","POLYCAB.NS","HAVELLS.NS","MOTHERSON.NS","ZENTEC.NS",
    "LAURUSLABS.NS","GLENMARK.NS",
]

NSE_MIDCAP = [
    # Financials
    "ABCAPITAL.NS","AUBANK.NS","CANFINHOME.NS","CHOLAFIN.NS","CREDITACC.NS",
    "FEDERALBNK.NS","HDFCAMC.NS","IDFCFIRSTB.NS","M&MFIN.NS","MANAPPURAM.NS",
    "MFSL.NS","MUTHOOTFIN.NS","PNB.NS","UJJIVANSFB.NS","CAMS.NS","CDSL.NS",
    # IT / Tech
    "COFORGE.NS","CYIENT.NS","HAPPSTMNDS.NS","KPITTECH.NS","LTIM.NS","LTTS.NS",
    "MPHASIS.NS","OFSS.NS","PERSISTENT.NS","TANLA.NS","TATAELXSI.NS","ROUTE.NS",
    # Pharma / Healthcare
    "AJANTPHARM.NS","ALKEM.NS","APLLTD.NS","BIOCON.NS","LALPATHLAB.NS",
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
    "NOCIL.NS","SUDARSCHEM.NS",
    # Real estate / Infra / Logistics
    "BRIGADE.NS","GODREJPROP.NS","PRESTIGE.NS","DELHIVERY.NS","NAUKRI.NS",
    # Cement / Materials
    "JKCEMENT.NS","RAMCOCEM.NS","TRIDENT.NS","SUPREMEIND.NS","PRINCEPIPES.NS",
    # Diversified
    "ASTRAL.NS","BERGEPAINT.NS","DIXON.NS","INOXWIND.NS","JSWENERGY.NS",
    "JUBLFOOD.NS","KAJARIACER.NS","KANSAINER.NS","KEI.NS","TATACOMM.NS",
    "TATACHEM.NS","VGUARD.NS","VOLTAS.NS","BLUESTARCO.NS","CROMPTON.NS",
    "RAJESHEXPO.NS","INDUSTOWER.NS","IRFC.NS","CRISIL.NS","GICRE.NS",
]

NSE_UNIVERSE = list(dict.fromkeys(NSE_LIQUID + NSE_MIDCAP))


def fetch_history(symbol: str, days: int = 40) -> list[dict]:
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


def compute_atr(bars: list[dict], start_idx: int, window: int = 14) -> float:
    subset = bars[start_idx + 1: start_idx + 1 + window]
    if not subset:
        return 0.0
    ranges = [b["high"] - b["low"] for b in subset if b["high"] > b["low"]]
    return sum(ranges) / len(ranges) if ranges else 0.0


def compute_avg_volume(bars: list[dict], start_idx: int, window: int = 20) -> float:
    subset = bars[start_idx + 1: start_idx + 1 + window]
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


def grade_ep(day_gain: float, vol_ratio: float, close_loc: float, range_exp: float) -> str:
    if day_gain >= 7 and vol_ratio >= 4 and close_loc >= 0.75 and range_exp >= 2:
        return "A"
    if day_gain >= 5 and vol_ratio >= 3 and close_loc >= 0.65:
        return "B"
    return "C"


def score_ep(grade: str, days_since: int, close_loc: float, vol_ratio: float) -> int:
    base = {"A": 75, "B": 55, "C": 35}.get(grade, 30)

    if days_since == 0:
        base += 15
    elif days_since == 1:
        base += 10
    elif days_since <= 3:
        base += 5

    if close_loc >= 0.85:
        base += 5
    if vol_ratio >= 5:
        base += 5

    return min(100, base)


def classify_action(days_since: int, current_price: float, ep_close: float, ep_open: float, grade: str) -> str:
    if current_price < ep_open:
        return "FAILED"
    if days_since == 0:
        return "DAY1_ENTRY"
    if days_since == 1:
        return "DAY2_ENTRY" if current_price >= ep_close * 0.97 else "DAY2_PULLBACK_WATCH"
    if days_since <= 3:
        return "DAY3_PULLBACK_ENTRY" if current_price > ep_open else "FAILED"
    return "TOO_LATE"


def analyze_symbol(
    symbol: str,
    lookback_days: int,
    min_gain: float,
    account_size: float,
    risk_pct: float,
) -> Optional[dict]:
    bars = fetch_history(symbol, days=40)
    if len(bars) < 20:
        return None

    best: Optional[dict] = None

    for i in range(min(lookback_days, len(bars) - 2)):
        bar = bars[i]
        prev_bar = bars[i + 1]

        prior_close = prev_bar["close"]
        if prior_close <= 0:
            continue

        day_gain = (bar["close"] - prior_close) / prior_close * 100
        if day_gain < min_gain:
            continue

        avg_vol = compute_avg_volume(bars, start_idx=i, window=20)
        if avg_vol <= 0:
            continue
        vol_ratio = bar["volume"] / avg_vol
        if vol_ratio < 2.5:
            continue

        range_size = bar["high"] - bar["low"]
        close_loc = (bar["close"] - bar["low"]) / range_size if range_size > 0 else 0.5
        if close_loc < 0.60:
            continue

        atr = compute_atr(bars, start_idx=i, window=14)
        range_exp = range_size / atr if atr > 0 else 1.0

        grade = grade_ep(day_gain, vol_ratio, close_loc, range_exp)
        days_since = i
        current_price = bars[0]["close"]
        ep_day_low = bar["low"]
        stop_price = ep_day_low
        action = classify_action(days_since, current_price, bar["close"], bar["open"], grade)

        if action == "FAILED" or action == "TOO_LATE":
            if best is None:
                best = None
            continue

        score = score_ep(grade, days_since, close_loc, vol_ratio)
        risk_from_entry = (current_price - stop_price) / current_price * 100 if current_price > stop_price else 0
        position = compute_position_size(current_price, stop_price, account_size, risk_pct)

        candidate = {
            "symbol": symbol,
            "ep_date": bar["date"],
            "today": bars[0]["date"],
            "days_since_ep": days_since,
            "grade": grade,
            "day_gain_pct": round(day_gain, 1),
            "volume_ratio": round(vol_ratio, 2),
            "close_location": round(close_loc, 2),
            "range_expansion": round(range_exp, 2),
            "current_price": round(current_price, 1),
            "ep_day_low": round(ep_day_low, 1),
            "ep_day_close": round(bar["close"], 1),
            "ep_day_high": round(bar["high"], 1),
            "stop_price": round(stop_price, 1),
            "risk_pct": round(risk_from_entry, 1),
            "action": action,
            "score": score,
            "position": position,
        }

        if best is None or score > best["score"]:
            best = candidate

    return best


def is_actionable(r: dict) -> bool:
    return r["action"] in ("DAY1_ENTRY", "DAY2_ENTRY") and r["grade"] in ("A", "B")


def generate_markdown(results: list[dict], metadata: dict, output_path: str) -> None:
    account_size = metadata["account_size"]
    risk_pct = metadata["risk_pct"]

    grade_a = [r for r in results if r["grade"] == "A" and r["action"] not in ("FAILED", "TOO_LATE")]
    grade_b = [r for r in results if r["grade"] == "B" and r["action"] not in ("FAILED", "TOO_LATE")]
    grade_c = [r for r in results if r["grade"] == "C" and r["action"] not in ("FAILED", "TOO_LATE")]

    lines = [
        "# India Episodic Pivot Analyzer — NSE",
        "",
        f"**Date:** {metadata['generated_at']} | **Account:** ₹{account_size:,.0f} | "
        f"**Risk/trade:** {risk_pct}% | **EP events found:** {len(results)}",
        "",
        "---",
        "",
    ]

    def fmt(r: dict) -> list[str]:
        sym = r["symbol"].replace(".NS", "")
        pos = r["position"]
        out = [
            f"### {sym} — Grade {r['grade']} | {r['action']} ({r['score']}/100)",
            f"**EP date:** {r['ep_date']} | **Days since EP:** {r['days_since_ep']} | "
            f"**Day gain:** {r['day_gain_pct']:+.1f}% | **Vol ratio:** {r['volume_ratio']:.2f}x | **Close loc:** {r['close_location']:.2f}",
            f"**Current price:** ₹{r['current_price']} | **Stop (EP low):** ₹{r['stop_price']} | **Risk:** {r['risk_pct']:.1f}%",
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

    if grade_a:
        lines += ["## Grade A — Act Now", ""]
        for r in grade_a:
            lines.extend(fmt(r))

    if grade_b:
        lines += ["## Grade B — Consider Entry", ""]
        for r in grade_b:
            lines.extend(fmt(r))

    if grade_c:
        lines += ["## Grade C — Watch Only", ""]
        for r in grade_c:
            lines.extend(fmt(r))

    lines += [
        "## Manual Review Checklist",
        "",
        "- [ ] Identify the catalyst (earnings, SEBI approval, contract win, analyst upgrade)",
        "- [ ] Check NSE/BSE corporate announcements page to confirm catalyst",
        "- [ ] Day 2 entry: confirm stock held EP day close overnight (no gap-down)",
        "- [ ] Regime check green before entering Grade B/C",
        "",
        "*Not financial advice. All decisions are yours.*",
    ]

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser(description="Episodic Pivot Analyzer India")
    parser.add_argument("--universe", nargs="+")
    parser.add_argument("--lookback-days", type=int, default=5, help="Days to scan for EP events")
    parser.add_argument("--min-gain", type=float, default=4.0, help="Min single-day gain %%")
    parser.add_argument("--account-size", type=float, default=500000)
    parser.add_argument("--risk-pct", type=float, default=2.0)
    parser.add_argument("--output-dir", default="reports/")
    args = parser.parse_args()

    symbols = args.universe or NSE_UNIVERSE
    print("=" * 70)
    print("India Episodic Pivot Analyzer — Stockbee EP Style")
    print("=" * 70)
    print(f"\nUniverse: {len(symbols)} stocks | Lookback: {args.lookback_days} days | Min gain: {args.min_gain}%\n")

    results = []
    for i, sym in enumerate(symbols):
        print(f"  [{i+1}/{len(symbols)}] {sym}...", end=" ", flush=True)
        r = analyze_symbol(sym, args.lookback_days, args.min_gain, args.account_size, args.risk_pct)
        if r:
            print(f"Grade {r['grade']} | {r['action']} | score={r['score']}")
            results.append(r)
        else:
            print("no EP")

    results.sort(key=lambda x: (x["grade"], -x["score"]))

    os.makedirs(args.output_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    json_file = os.path.join(args.output_dir, f"ep_india_{timestamp}.json")
    md_file = os.path.join(args.output_dir, f"ep_india_{timestamp}.md")

    metadata = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "universe_size": len(symbols),
        "ep_events_found": len(results),
        "account_size": args.account_size,
        "risk_pct": args.risk_pct,
    }

    payload = {**metadata, "candidates": results}
    with open(json_file, "w") as f:
        json.dump(payload, f, indent=2)

    generate_markdown(results, metadata, md_file)

    actionable = [r for r in results if is_actionable(r)]
    print(f"\n{'=' * 70}")
    print(f"EP Scan Complete — {len(results)} events found | {len(actionable)} actionable")
    for r in results[:5]:
        print(f"  {r['symbol']:15} Grade {r['grade']} | {r['action']:25} | score={r['score']}")
    print(f"\n  JSON: {json_file}")
    print(f"  MD:   {md_file}\n")


if __name__ == "__main__":
    main()
