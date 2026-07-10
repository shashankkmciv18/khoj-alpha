#!/usr/bin/env python3
"""
India VCP Screener — Nifty 500

Screens NSE stocks for Mark Minervini's Volatility Contraction Pattern (VCP).
Uses yfinance for data — no API key required.

Usage:
    python3 screen_vcp_india.py
    python3 screen_vcp_india.py --universe RELIANCE.NS TCS.NS INFY.NS
    python3 screen_vcp_india.py --account-size 1000000 --risk-pct 1.5
    python3 screen_vcp_india.py --strict --output-dir reports/
"""

import argparse
import json
import os
import sys
from datetime import datetime
from typing import Optional

sys.path.insert(0, os.path.dirname(__file__))

from calculators.execution_state import compute_execution_state
from calculators.pattern_classifier import classify_pattern
from calculators.pivot_proximity_calculator import calculate_pivot_proximity
from calculators.relative_strength_calculator import (
    calculate_relative_strength,
    rank_relative_strength_universe,
)
from calculators.trend_template_calculator import calculate_trend_template
from calculators.vcp_pattern_calculator import calculate_vcp_pattern
from calculators.volume_pattern_calculator import calculate_volume_pattern
from data_collector import NSEDataCollector
from nse_universe import get_nifty500_symbols, strip_ns
from report_html import generate_html_report
from scorer import calculate_composite_score

NIFTY_BENCHMARK = "^NSEI"


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="India VCP Screener — NSE Nifty 500"
    )
    parser.add_argument(
        "--universe", nargs="+", help="Custom symbols (e.g. RELIANCE.NS TCS.NS)"
    )
    parser.add_argument(
        "--max-candidates", type=int, default=150,
        help="Max stocks for full VCP analysis after pre-filter (default: 150)"
    )
    parser.add_argument(
        "--top", type=int, default=30, help="Top results in report (default: 30)"
    )
    parser.add_argument(
        "--output-dir", default="reports/", help="Output directory (default: reports/)"
    )
    parser.add_argument(
        "--account-size", type=float, default=500000.0,
        help="Account size in INR for position sizing (default: 500000)"
    )
    parser.add_argument(
        "--risk-pct", type=float, default=2.0,
        help="Risk per trade as %% of account (default: 2.0)"
    )
    parser.add_argument(
        "--mode", choices=["all", "prebreakout"], default="all",
        help="Output mode (default: all)"
    )
    parser.add_argument(
        "--max-above-pivot", type=float, default=3.0,
        help="Max %% above pivot for entry_ready (default: 3.0)"
    )
    parser.add_argument(
        "--max-risk", type=float, default=15.0,
        help="Max risk %% for entry_ready (default: 15.0)"
    )
    parser.add_argument(
        "--min-atr-pct", type=float, default=0.5,
        help="Min avg daily range %% to exclude stale stocks (default: 0.5)"
    )
    parser.add_argument(
        "--ext-threshold", type=float, default=8.0,
        help="SMA50 distance %% where extended penalty starts (default: 8.0)"
    )
    parser.add_argument(
        "--min-contractions", type=int, default=2,
        help="Minimum contractions for valid VCP (default: 2)"
    )
    parser.add_argument(
        "--t1-depth-min", type=float, default=10.0,
        help="Minimum T1 depth %% (default: 10.0)"
    )
    parser.add_argument(
        "--breakout-volume-ratio", type=float, default=1.5,
        help="Breakout volume ratio vs 50d avg (default: 1.5)"
    )
    parser.add_argument(
        "--trend-min-score", type=float, default=85.0,
        help="Minimum trend template score (default: 85.0)"
    )
    parser.add_argument(
        "--atr-multiplier", type=float, default=1.5,
        help="ATR multiplier for ZigZag swing detection (default: 1.5)"
    )
    parser.add_argument(
        "--contraction-ratio", type=float, default=0.70,
        help="Max ratio for successive contractions (default: 0.70)"
    )
    parser.add_argument(
        "--min-contraction-days", type=int, default=5,
        help="Minimum days per contraction (default: 5)"
    )
    parser.add_argument(
        "--lookback-days", type=int, default=120,
        help="VCP pattern lookback window in days (default: 120)"
    )
    parser.add_argument(
        "--max-sma200-extension", type=float, default=50.0,
        help="Max %% above SMA200 before Overextended state (default: 50.0)"
    )
    parser.add_argument(
        "--wide-and-loose-threshold", type=float, default=15.0,
        help="Final contraction depth above which wide-and-loose flag triggers (default: 15.0)"
    )
    parser.add_argument(
        "--strict", action="store_true",
        help="Only include valid VCPs in Pre-breakout or Breakout state"
    )
    parser.add_argument(
        "--no-require-valid-vcp", action="store_true",
        help="Do not require valid_vcp=True for entry_ready"
    )

    args = parser.parse_args()

    if not (2 <= args.min_contractions <= 4):
        parser.error("--min-contractions must be 2-4")
    if not (1.0 <= args.t1_depth_min <= 50.0):
        parser.error("--t1-depth-min must be 1.0-50.0")
    if not (0.5 <= args.breakout_volume_ratio <= 10.0):
        parser.error("--breakout-volume-ratio must be 0.5-10.0")
    if not (0 <= args.trend_min_score <= 100):
        parser.error("--trend-min-score must be 0-100")
    if not (0.5 <= args.atr_multiplier <= 5.0):
        parser.error("--atr-multiplier must be 0.5-5.0")
    if not (0.1 <= args.contraction_ratio <= 1.0):
        parser.error("--contraction-ratio must be 0.1-1.0")
    if not (1 <= args.min_contraction_days <= 30):
        parser.error("--min-contraction-days must be 1-30")
    if not (30 <= args.lookback_days <= 365):
        parser.error("--lookback-days must be 30-365")
    if args.account_size <= 0:
        parser.error("--account-size must be positive")
    if not (0.1 <= args.risk_pct <= 10.0):
        parser.error("--risk-pct must be 0.1-10.0")

    return args


def pre_filter_stock(symbol: str, quote: dict) -> tuple[bool, float]:
    """Phase 1 pre-filter using quote data only."""
    price = quote.get("price", 0)
    year_high = quote.get("yearHigh", 0)
    year_low = quote.get("yearLow", 0)
    avg_volume = quote.get("avgVolume") or quote.get("volume", 0)

    if price <= 50:
        return False, 0
    if avg_volume < 100000:
        return False, 0
    if year_low <= 0:
        return False, 0

    pct_above_low = (price - year_low) / year_low
    if pct_above_low < 0.20:
        return False, 0

    if year_high <= 0:
        return False, 0
    pct_below_high = (year_high - price) / year_high
    if pct_below_high > 0.30:
        return False, 0

    capped_above_low = min(pct_above_low, 1.0)
    score = capped_above_low * 50 + (1 - pct_below_high) * 50
    return True, score


def is_stale_price(historical: list[dict], lookback: int = 10, threshold: float = 0.5) -> bool:
    if len(historical) < lookback:
        return False
    recent = historical[:lookback]
    ranges = []
    for bar in recent:
        high = bar.get("high", 0)
        low = bar.get("low", 0)
        close = bar.get("close", 0)
        if close > 0:
            ranges.append((high - low) / close * 100)
    if not ranges:
        return False
    return (sum(ranges) / len(ranges)) < threshold


def passes_trend_filter(tt_result: dict, trend_min_score: float = 85.0) -> bool:
    return tt_result.get("raw_score", 0) >= trend_min_score


def compute_position_size(
    price: float,
    stop_price: float,
    account_size: float,
    risk_pct: float,
) -> dict:
    risk_amount = account_size * risk_pct / 100
    risk_per_share = price - stop_price
    if risk_per_share <= 0:
        return {"shares": 0, "capital": 0.0, "actual_risk_pct": 0.0, "note": "Stop above price"}
    shares = int(risk_amount / risk_per_share)
    if shares == 0:
        return {
            "shares": 0,
            "capital": 0.0,
            "actual_risk_pct": 0.0,
            "note": "Stock too expensive for account size — watchlist only",
        }
    capital = shares * price
    actual_risk_pct = (shares * risk_per_share) / account_size * 100
    return {"shares": shares, "capital": capital, "actual_risk_pct": actual_risk_pct, "note": ""}


def _compute_breakout_date(historical: list[dict], pivot: Optional[float]) -> Optional[str]:
    """Date the stock most recently closed above the pivot (oldest bar of the current
    above-pivot streak). None if not yet above pivot. `historical` is newest-first."""
    if not pivot or not historical:
        return None
    if (historical[0].get("close") or 0) <= pivot:
        return None  # still pre-breakout
    bd = historical[0].get("date")
    for bar in historical:
        if (bar.get("close") or 0) > pivot:
            bd = bar.get("date")
        else:
            break
    return bd


def analyze_stock(
    symbol: str,
    historical: list[dict],
    quote: dict,
    nifty_history: list[dict],
    ext_threshold: float = 8.0,
    min_contractions: int = 2,
    t1_depth_min: float = 10.0,
    contraction_ratio: float = 0.70,
    atr_multiplier: float = 1.5,
    min_contraction_days: int = 5,
    lookback_days: int = 120,
    breakout_volume_ratio: float = 1.5,
    max_sma200_extension: float = 50.0,
    wide_and_loose_threshold: float = 15.0,
) -> Optional[dict]:
    price = quote.get("price", 0)
    market_cap = quote.get("marketCap", 0)
    display_symbol = strip_ns(symbol)

    rs_result = calculate_relative_strength(historical, nifty_history)
    rs_rank = rs_result.get("rs_rank_estimate", 0)

    tt_result = calculate_trend_template(
        historical,
        quote,
        rs_rank=rs_rank,
        ext_threshold=ext_threshold,
        max_sma200_extension=max_sma200_extension,
    )

    vcp_result = calculate_vcp_pattern(
        historical,
        lookback_days=lookback_days,
        atr_multiplier=atr_multiplier,
        min_contraction_days=min_contraction_days,
        min_contractions=min_contractions,
        t1_depth_min=t1_depth_min,
        contraction_ratio=contraction_ratio,
        wide_and_loose_threshold=wide_and_loose_threshold,
    )

    pivot_price = vcp_result.get("pivot_price")
    historical_lookback = historical[:lookback_days]
    vol_result = calculate_volume_pattern(
        historical_lookback,
        pivot_price=pivot_price,
        contractions=vcp_result.get("contractions"),
        breakout_volume_ratio=breakout_volume_ratio,
    )

    contractions = vcp_result.get("contractions", [])
    last_low = contractions[-1].get("low_price") if contractions else None

    piv_result = calculate_pivot_proximity(
        current_price=price,
        pivot_price=pivot_price,
        last_contraction_low=last_low,
        breakout_volume=vol_result.get("breakout_volume_detected", False),
    )

    sma200_tt = tt_result.get("sma200")
    sma200_distance_pct: Optional[float] = None
    if sma200_tt and sma200_tt > 0:
        sma200_distance_pct = (price - sma200_tt) / sma200_tt * 100

    exec_state_result = compute_execution_state(
        distance_from_pivot_pct=piv_result.get("distance_from_pivot_pct"),
        price=price,
        sma50=tt_result.get("sma50"),
        sma200=sma200_tt,
        sma200_distance_pct=sma200_distance_pct,
        last_contraction_low=last_low,
        breakout_volume=vol_result.get("breakout_volume_detected", False),
        max_sma200_extension=max_sma200_extension,
    )
    execution_state = exec_state_result["state"]

    valid_vcp = vcp_result.get("valid_vcp", False)
    wide_and_loose = vcp_result.get("wide_and_loose", False)
    final_depth = contractions[-1].get("depth_pct") if contractions else None

    pattern_type = classify_pattern(
        valid_vcp=valid_vcp,
        num_contractions=vcp_result.get("num_contractions", 0),
        final_contraction_depth=final_depth,
        execution_state=execution_state,
        dry_up_ratio=vol_result.get("dry_up_ratio"),
        wide_and_loose=wide_and_loose,
    )

    composite = calculate_composite_score(
        trend_score=tt_result.get("score", 0),
        contraction_score=vcp_result.get("score", 0),
        volume_score=vol_result.get("score", 0),
        pivot_score=piv_result.get("score", 0),
        rs_score=rs_result.get("score", 0),
        valid_vcp=valid_vcp,
        execution_state=execution_state,
        pattern_type=pattern_type,
        wide_and_loose=wide_and_loose,
        sma200_extension_pct=sma200_distance_pct,
    )

    return {
        "symbol": display_symbol,
        "symbol_ns": symbol,
        "price": price,
        "market_cap": market_cap,
        "composite_score": composite["composite_score"],
        "quality_rating": composite.get("quality_rating", composite["rating"]),
        "rating": composite["rating"],
        "rating_description": composite["rating_description"],
        "guidance": composite["guidance"],
        "valid_vcp": valid_vcp,
        "execution_state": execution_state,
        "execution_state_reasons": exec_state_result.get("reasons", []),
        "pattern_type": pattern_type,
        "wide_and_loose": wide_and_loose,
        "state_cap_applied": composite.get("state_cap_applied", False),
        "cap_reason": composite.get("cap_reason"),
        "sma200_distance_pct": round(sma200_distance_pct, 1) if sma200_distance_pct is not None else None,
        "distance_from_pivot_pct": piv_result.get("distance_from_pivot_pct"),
        "breakout_date": _compute_breakout_date(historical, pivot_price),
        "weakest_component": composite["weakest_component"],
        "weakest_score": composite["weakest_score"],
        "strongest_component": composite["strongest_component"],
        "strongest_score": composite["strongest_score"],
        "trend_template": tt_result,
        "vcp_pattern": vcp_result,
        "volume_pattern": vol_result,
        "pivot_proximity": piv_result,
        "relative_strength": rs_result,
    }


def compute_entry_ready(
    result: dict,
    max_above_pivot: float = 3.0,
    max_risk: float = 15.0,
    require_valid_vcp: bool = True,
) -> bool:
    state = result.get("execution_state")
    if state in ("Invalid", "Damaged", "Overextended", "Extended", "Early-post-breakout"):
        return False
    valid_vcp = result.get("valid_vcp", False)
    distance = result.get("distance_from_pivot_pct")
    dry_up_ratio = result.get("volume_pattern", {}).get("dry_up_ratio")
    risk_pct = result.get("pivot_proximity", {}).get("risk_pct")
    if require_valid_vcp and not valid_vcp:
        return False
    if distance is None:
        return False
    if not (-8.0 <= distance <= max_above_pivot):
        return False
    if dry_up_ratio is None or dry_up_ratio > 1.0:
        return False
    trade_status = result.get("pivot_proximity", {}).get("trade_status")
    if trade_status == "BELOW STOP LEVEL":
        return False
    if risk_pct is None or risk_pct <= 0 or risk_pct > max_risk:
        return False
    return True


def generate_markdown_report(
    results: list[dict],
    metadata: dict,
    output_path: str,
) -> None:
    account_size = metadata.get("account_size", 500000)
    risk_pct = metadata.get("risk_pct", 2.0)
    actionable = [r for r in results if r.get("entry_ready")]
    watchlist = [r for r in results if not r.get("entry_ready")]

    lines = [
        f"# India VCP Screener — Nifty 500",
        f"",
        f"**Date:** {metadata.get('generated_at', '')} | "
        f"**Account:** ₹{account_size:,.0f} | "
        f"**Risk/trade:** {risk_pct}% "
        f"**Candidates found:** {len(results)}",
        f"",
        "---",
        "",
    ]

    def fmt_stock(r: dict) -> list[str]:
        sym = r["symbol"]
        score = r.get("composite_score", 0)
        rt = r.get("rating_description", r.get("rating", ""))
        state = r.get("execution_state", "")
        vcp = r.get("vcp_pattern", {})
        vol = r.get("volume_pattern", {})
        piv = r.get("pivot_proximity", {})
        rs = r.get("relative_strength", {})
        price = r.get("price", 0)
        pivot = vcp.get("pivot_price")
        contractions = vcp.get("contractions", [])
        stop = piv.get("stop_price")
        n_cont = vcp.get("num_contractions", 0)
        last_depth = contractions[-1].get("depth_pct", 0) if contractions else 0
        dry_up = vol.get("dry_up_ratio")
        rs_vs_nifty = rs.get("rs_12m_vs_benchmark_pct")
        pivot_prox = piv.get("distance_from_pivot_pct")
        risk_from_entry = piv.get("risk_pct")

        pos = r.get("position_size", {})
        shares = pos.get("shares", 0)
        capital = pos.get("capital", 0)
        actual_risk = pos.get("actual_risk_pct", 0)
        pos_note = pos.get("note", "")

        pivot_str = f"₹{pivot:.1f}" if pivot is not None else "N/A"
        stop_str = f"₹{stop:.1f}" if stop is not None else "N/A"
        out = [
            f"## {sym} — {rt} ({score:.1f}/100)",
            f"**Price:** ₹{price:.1f} | **Pivot:** {pivot_str} | **Stop:** {stop_str} | "
            f"**State:** {state}  **Contractions:** {n_cont} | **Depth last:** {last_depth:.1f}%",
        ]

        metrics = []
        if dry_up is not None:
            metrics.append(f"**Vol dry-up:** {dry_up:.2f}x")
        if rs_vs_nifty is not None:
            metrics.append(f"**RS vs Nifty:** {rs_vs_nifty:+.1f}%")
        if pivot_prox is not None:
            metrics.append(f"**Pivot proximity:** {pivot_prox:+.1f}%")
        if risk_from_entry is not None:
            metrics.append(f"**Risk from entry:** {risk_from_entry:.1f}%")
        if metrics:
            out.append(" | ".join(metrics))

        if pos_note:
            out.append(f"**Position size:** {pos_note}")
        elif shares > 0:
            out.append(
                f"**Position size (₹{account_size:,.0f} account, {risk_pct}% risk):** "
                f"{shares} shares @ ₹{price:.1f} = ₹{capital:,.0f} | Actual risk: {actual_risk:.2f}%"
            )

        out.append("")
        out.append("---")
        out.append("")
        return out

    if actionable:
        lines.append("## Actionable — Enter Now")
        lines.append("")
        for r in actionable:
            lines.extend(fmt_stock(r))

    if watchlist:
        lines.append("## Watchlist — Not Yet Buyable")
        lines.append("")
        for r in watchlist:
            lines.extend(fmt_stock(r))

    lines += [
        "## Manual Review Checklist",
        "",
        "- [ ] Confirm weekly chart — clean Stage 2 base?",
        "- [ ] Volume dry-up visible on chart?",
        "- [ ] No earnings within 2 weeks",
        "- [ ] Regime check green (market-breadth-analyzer)",
        "- [ ] Total portfolio heat within budget before placing order",
        "",
        "*Not financial advice. All decisions are yours.*",
    ]

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main() -> None:
    args = parse_arguments()

    print("=" * 70)
    print("India VCP Screener — Nifty 500")
    print("Mark Minervini's Volatility Contraction Pattern")
    print("=" * 70)
    print()

    collector = NSEDataCollector()

    # =========================================================================
    # Phase 1: Pre-Filter
    # =========================================================================
    print("Phase 1: Pre-Filter")
    print("-" * 70)

    if args.universe:
        symbols = args.universe
        universe_desc = f"Custom ({len(symbols)} stocks)"
        print(f"  Custom universe: {len(symbols)} stocks")
    else:
        print("  Loading Nifty 500 symbols...", end=" ", flush=True)
        symbols = get_nifty500_symbols()
        universe_desc = f"Nifty 500 ({len(symbols)} stocks)"
        print(f"OK ({len(symbols)} symbols)")

    print("  Fetching quotes...", end=" ", flush=True)
    all_quotes = collector.get_batch_quotes(symbols)
    print(f"OK ({len(all_quotes)} quotes)")

    print("  Applying pre-filter...", end=" ", flush=True)
    pre_filtered: list[tuple[str, float, dict]] = []
    for sym in symbols:
        quote = all_quotes.get(sym)
        if not quote:
            continue
        passed, likelihood = pre_filter_stock(sym, quote)
        if passed:
            pre_filtered.append((sym, likelihood, quote))

    pre_filtered.sort(key=lambda x: x[1], reverse=True)
    max_candidates = args.max_candidates
    candidates = pre_filtered[:max_candidates]
    print(f"{len(pre_filtered)} passed, taking top {len(candidates)}")
    print()

    # =========================================================================
    # Phase 2: Trend Template
    # =========================================================================
    print("Phase 2: Trend Template Filter")
    print("-" * 70)

    print(f"  Fetching Nifty 50 ({NIFTY_BENCHMARK}) 260-day history...", end=" ", flush=True)
    nifty_data = collector.get_historical_prices(NIFTY_BENCHMARK, days=260)
    nifty_history = nifty_data.get("historical", [])
    print(f"OK ({len(nifty_history)} days)" if nifty_history else "WARN - unavailable")

    candidate_symbols = [c[0] for c in candidates]
    print(f"  Fetching 260-day histories for {len(candidate_symbols)} candidates...")

    candidate_histories: dict[str, list[dict]] = {}
    for i, sym in enumerate(candidate_symbols):
        if (i + 1) % 20 == 0 or i == len(candidate_symbols) - 1:
            print(f"    Progress: {i + 1}/{len(candidate_symbols)}", flush=True)
        data = collector.get_historical_prices(sym, days=260)
        if data and "historical" in data:
            candidate_histories[sym] = data["historical"]

    print("  Applying 7-point Trend Template...", end=" ", flush=True)
    trend_passed: list[tuple[str, dict]] = []
    for sym, likelihood, quote in candidates:
        hist = candidate_histories.get(sym, [])
        if not hist or len(hist) < 50:
            continue
        rs_result = calculate_relative_strength(hist, nifty_history)
        rs_rank = rs_result.get("rs_rank_estimate", 0)
        tt_result = calculate_trend_template(
            hist, quote, rs_rank=rs_rank, ext_threshold=args.ext_threshold
        )
        if passes_trend_filter(tt_result, args.trend_min_score):
            trend_passed.append((sym, quote))

    print(f"{len(trend_passed)} passed")
    print()

    # =========================================================================
    # Phase 3: VCP Detection
    # =========================================================================
    print("Phase 3: VCP Detection & Scoring")
    print("-" * 70)

    results: list[dict] = []
    for sym, quote in trend_passed:
        hist = candidate_histories.get(sym, [])
        if is_stale_price(hist, threshold=args.min_atr_pct):
            print(f"  Skipping {strip_ns(sym)} (stale price)")
            continue

        print(f"  Analyzing {strip_ns(sym)}...", end=" ", flush=True)
        analysis = analyze_stock(
            sym,
            hist,
            quote,
            nifty_history,
            ext_threshold=args.ext_threshold,
            min_contractions=args.min_contractions,
            t1_depth_min=args.t1_depth_min,
            contraction_ratio=args.contraction_ratio,
            atr_multiplier=args.atr_multiplier,
            min_contraction_days=args.min_contraction_days,
            lookback_days=args.lookback_days,
            breakout_volume_ratio=args.breakout_volume_ratio,
            max_sma200_extension=args.max_sma200_extension,
            wide_and_loose_threshold=args.wide_and_loose_threshold,
        )
        if analysis:
            score = analysis["composite_score"]
            print(f"Score: {score:.1f} ({analysis['rating']})")
            results.append(analysis)
        else:
            print("FAILED")

    print()

    # Re-rank RS across universe
    if results:
        rs_map = {r["symbol_ns"]: r["relative_strength"] for r in results}
        ranked_rs = rank_relative_strength_universe(rs_map)
        for r in results:
            r["relative_strength"] = ranked_rs[r["symbol_ns"]]
            composite = calculate_composite_score(
                trend_score=r["trend_template"].get("score", 0),
                contraction_score=r["vcp_pattern"].get("score", 0),
                volume_score=r["volume_pattern"].get("score", 0),
                pivot_score=r["pivot_proximity"].get("score", 0),
                rs_score=r["relative_strength"].get("score", 0),
                valid_vcp=r.get("valid_vcp", False),
                execution_state=r.get("execution_state"),
                pattern_type=r.get("pattern_type"),
                wide_and_loose=r.get("wide_and_loose", False),
                sma200_extension_pct=r.get("sma200_distance_pct"),
            )
            r["composite_score"] = composite["composite_score"]
            r["quality_rating"] = composite.get("quality_rating", composite["rating"])
            r["rating"] = composite["rating"]
            r["rating_description"] = composite["rating_description"]
            r["guidance"] = composite["guidance"]
            r["weakest_component"] = composite["weakest_component"]
            r["weakest_score"] = composite["weakest_score"]
            r["strongest_component"] = composite["strongest_component"]
            r["strongest_score"] = composite["strongest_score"]
            r["state_cap_applied"] = composite.get("state_cap_applied", False)
            r["cap_reason"] = composite.get("cap_reason")

    # Entry-ready flag
    require_vcp = not args.no_require_valid_vcp
    for r in results:
        r["entry_ready"] = compute_entry_ready(
            r,
            max_above_pivot=args.max_above_pivot,
            max_risk=args.max_risk,
            require_valid_vcp=require_vcp,
        )

    # Position sizing
    for r in results:
        price = r.get("price", 0)
        stop_price = r.get("pivot_proximity", {}).get("stop_price") or 0
        r["position_size"] = compute_position_size(
            price=price,
            stop_price=stop_price,
            account_size=args.account_size,
            risk_pct=args.risk_pct,
        )

    results.sort(key=lambda x: x["composite_score"], reverse=True)

    if args.mode == "prebreakout":
        total_before = len(results)
        results = [r for r in results if r.get("entry_ready")]
        print(f"  Pre-breakout filter: {total_before} -> {len(results)} candidates")
        print()

    if args.strict:
        total_before = len(results)
        results = [
            r for r in results
            if r.get("valid_vcp") and r.get("execution_state") in ("Pre-breakout", "Breakout")
        ]
        print(f"  Strict mode filter: {total_before} -> {len(results)} candidates")
        print()

    # =========================================================================
    # Reports
    # =========================================================================
    print("Generating Reports")
    print("-" * 70)

    os.makedirs(args.output_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    json_file = os.path.join(args.output_dir, f"vcp_india_{timestamp}.json")
    md_file = os.path.join(args.output_dir, f"vcp_india_{timestamp}.md")
    html_file = os.path.join(args.output_dir, f"vcp_india_{timestamp}.html")

    api_stats = collector.get_api_stats()
    metadata = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "universe_description": universe_desc,
        "account_size": args.account_size,
        "risk_pct": args.risk_pct,
        "funnel": {
            "universe": len(symbols),
            "pre_filter_passed": len(pre_filtered),
            "trend_template_passed": len(trend_passed),
            "vcp_candidates": len(results),
            "actionable": sum(1 for r in results if r.get("entry_ready")),
        },
        "tuning_params": {
            "min_contractions": args.min_contractions,
            "t1_depth_min": args.t1_depth_min,
            "breakout_volume_ratio": args.breakout_volume_ratio,
            "trend_min_score": args.trend_min_score,
            "atr_multiplier": args.atr_multiplier,
            "contraction_ratio": args.contraction_ratio,
            "min_contraction_days": args.min_contraction_days,
            "lookback_days": args.lookback_days,
            "max_sma200_extension": args.max_sma200_extension,
            "wide_and_loose_threshold": args.wide_and_loose_threshold,
            "strict": args.strict,
        },
        "api_stats": api_stats,
    }

    top_results = results[: args.top]

    with open(json_file, "w", encoding="utf-8") as f:
        json.dump({"results": top_results, "metadata": metadata}, f, indent=2, default=str)
    print(f"  JSON:     {json_file}")

    generate_markdown_report(top_results, metadata, md_file)
    print(f"  Markdown: {md_file}")

    generate_html_report(top_results, metadata, html_file)
    print(f"  HTML:     {html_file}")

    print()
    print("=" * 70)
    print("VCP Screening Complete")
    print("=" * 70)

    if results:
        print()
        print(f"Top {min(5, len(results))} Results:")
        for i, s in enumerate(results[:5], 1):
            pivot = s.get("vcp_pattern", {}).get("pivot_price")
            pivot_str = f"Pivot: ₹{pivot:.2f}" if pivot else ""
            print(
                f"  {i}. {s['symbol']:12} Score: {s['composite_score']:5.1f} "
                f"({s['rating']}) {pivot_str}"
            )
    else:
        print("\n  No VCP candidates found.")

    print()
    print(f"  API calls: {api_stats['api_calls_made']}")
    print(f"  Cache:     {api_stats['cache_entries']} entries")
    print()


if __name__ == "__main__":
    main()
