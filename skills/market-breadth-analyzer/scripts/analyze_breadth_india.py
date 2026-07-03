#!/usr/bin/env python3
"""
India Market Breadth Analyzer

Computes a 0-100 composite breadth score for NSE markets using yfinance data.
No API key required.

Usage:
    python3 analyze_breadth_india.py [--days 260] [--output-dir reports/]
"""

import argparse
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))
from breadth_data_collector import IndiaBreadthCollector


def score_breadth_level(pct: float) -> int:
    if pct > 70:
        return 20
    elif pct > 60:
        return 16
    elif pct > 50:
        return 12
    elif pct > 40:
        return 8
    elif pct > 30:
        return 4
    return 0


def score_breadth_trend(current_pct: float, prior_pct: float) -> int:
    delta = current_pct - prior_pct
    if delta >= 5:
        return 15
    elif delta >= 2:
        return 10
    elif delta >= -2:
        return 5
    return 0


def score_ma_stack(pct_above_50: float) -> int:
    if pct_above_50 > 65:
        return 20
    elif pct_above_50 > 55:
        return 15
    elif pct_above_50 > 45:
        return 10
    elif pct_above_50 > 35:
        return 5
    return 0


def score_hi_lo(ratio: float) -> int:
    if ratio > 0.75:
        return 20
    elif ratio > 0.60:
        return 15
    elif ratio > 0.45:
        return 10
    elif ratio > 0.30:
        return 5
    return 0


def score_divergence(nifty_20d_ret: float, breadth_20d_delta: float) -> int:
    if nifty_20d_ret > 0 and breadth_20d_delta > 0:
        return 15
    elif nifty_20d_ret > 0 and abs(breadth_20d_delta) <= 2:
        return 5
    return 0


def score_short_term_momentum(pct_above_20: float) -> int:
    if pct_above_20 > 65:
        return 10
    elif pct_above_20 > 55:
        return 7
    elif pct_above_20 > 45:
        return 4
    return 0


def get_exposure_guidance(score: int) -> str:
    if score >= 80:
        return "Aggressive — deploy 90-100% planned capital. All VCP signals valid."
    elif score >= 65:
        return "Constructive — deploy 70-80% capital. Focus on highest-quality VCPs."
    elif score >= 50:
        return "Cautious — deploy 40-60% capital. Only Textbook VCP (90+) setups."
    elif score >= 35:
        return "Defensive — deploy 20-30% capital. Cash is a position."
    return "Capital preservation — raise cash, reduce all positions."


def get_regime_gate(score: int) -> tuple[str, bool]:
    if score >= 50:
        return "GO", True
    elif score >= 35:
        return "CAUTION", True
    return "HOLD", False


def ascii_gauge(score: int, width: int = 25) -> str:
    filled = int(score / 100 * width)
    empty = width - filled
    return f"[{'█' * filled}{'░' * empty}] {score}%"


def _get_20d_prior_pct(components_data: dict, collector: IndiaBreadthCollector) -> float:
    """Recompute breadth metrics from 20 days ago using sliced data."""
    from breadth_data_collector import _sma

    above_200_prior = 0
    analyzed_prior = 0

    for sym, bars in components_data.items():
        if len(bars) < 220:
            continue
        bars_20d_ago = bars[20:]
        if not bars_20d_ago:
            continue
        closes_prior = [b["close"] for b in bars_20d_ago]
        current_prior = closes_prior[0]
        analyzed_prior += 1
        sma200 = _sma(closes_prior, 200)
        if sma200 and current_prior > sma200:
            above_200_prior += 1

    return (above_200_prior / analyzed_prior * 100) if analyzed_prior else 0.0


def main():
    parser = argparse.ArgumentParser(description="India Market Breadth Analyzer")
    parser.add_argument("--days", type=int, default=260, help="Lookback days (default: 260)")
    parser.add_argument("--output-dir", default="reports/", help="Output directory")
    args = parser.parse_args()

    print("=" * 60)
    print("India Market Breadth Analyzer")
    print("=" * 60)
    print()

    collector = IndiaBreadthCollector()

    print("Fetching Nifty component data...", end=" ", flush=True)
    components_data = collector.get_nifty_components_data(days=args.days)
    print(f"OK ({len(components_data)} stocks)")

    print("Fetching Nifty 50 index history...", end=" ", flush=True)
    nifty_bars = collector.get_index_history("^NSEI", days=args.days)
    print(f"OK ({len(nifty_bars)} bars)")

    print("Computing breadth metrics...", end=" ", flush=True)
    metrics = collector.compute_breadth_metrics(components_data)
    print("OK")
    print()

    # Nifty 20-day return
    nifty_20d_ret = 0.0
    if len(nifty_bars) >= 21:
        nifty_20d_ret = (nifty_bars[0]["close"] - nifty_bars[20]["close"]) / nifty_bars[20]["close"] * 100

    # 20-day prior breadth
    prior_pct_200 = _get_20d_prior_pct(components_data, collector)
    breadth_20d_delta = metrics["pct_above_200ma"] - prior_pct_200

    # Score components
    s_level = score_breadth_level(metrics["pct_above_200ma"])
    s_trend = score_breadth_trend(metrics["pct_above_200ma"], prior_pct_200)
    s_stack = score_ma_stack(metrics["pct_above_50ma"])
    s_hilo = score_hi_lo(metrics["hi_lo_ratio"])
    s_div = score_divergence(nifty_20d_ret, breadth_20d_delta)
    s_momentum = score_short_term_momentum(metrics["pct_above_20ma"])

    composite = s_level + s_trend + s_stack + s_hilo + s_div + s_momentum
    exposure_guidance = get_exposure_guidance(composite)
    regime_gate, vcp_allowed = get_regime_gate(composite)

    components_scored = {
        "breadth_level": s_level,
        "breadth_trend": s_trend,
        "ma_stack": s_stack,
        "hi_lo_ratio": s_hilo,
        "divergence": s_div,
        "short_term_momentum": s_momentum,
    }

    result = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "composite_score": composite,
        "exposure_guidance": exposure_guidance,
        "components": components_scored,
        "raw_metrics": {
            **metrics,
            "nifty_20d_return_pct": round(nifty_20d_ret, 2),
            "breadth_20d_delta": round(breadth_20d_delta, 2),
            "prior_pct_above_200ma": round(prior_pct_200, 2),
        },
        "regime_gate": regime_gate,
        "vcp_screening_allowed": vcp_allowed,
    }

    # Print summary
    print(f"Breadth Score: {composite}/100")
    print(ascii_gauge(composite))
    print(f"Gate: {regime_gate} | {exposure_guidance}")
    print()
    print("Components:")
    for k, v in components_scored.items():
        print(f"  {k:<25} {v:>3} pts")
    print()
    print("Raw Metrics:")
    print(f"  % Above 200MA: {metrics['pct_above_200ma']:.1f}% (prior 20d: {prior_pct_200:.1f}%, delta: {breadth_20d_delta:+.1f}%)")
    print(f"  % Above  50MA: {metrics['pct_above_50ma']:.1f}%")
    print(f"  % Above  20MA: {metrics['pct_above_20ma']:.1f}%")
    print(f"  52W Highs: {metrics['new_highs_52w']}  Lows: {metrics['new_lows_52w']}  H/L Ratio: {metrics['hi_lo_ratio']:.2f}")
    print(f"  Nifty 20d return: {nifty_20d_ret:+.2f}%")
    print(f"  Stocks analyzed: {metrics['stocks_analyzed']}")

    # Write reports
    os.makedirs(args.output_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    json_path = os.path.join(args.output_dir, f"breadth_india_{timestamp}.json")
    md_path = os.path.join(args.output_dir, f"breadth_india_{timestamp}.md")

    with open(json_path, "w") as f:
        json.dump(result, f, indent=2)

    md_lines = [
        "# India Market Breadth Report",
        f"**Date:** {result['generated_at']}",
        "",
        f"## Breadth Score: {composite}/100",
        f"`{ascii_gauge(composite)}`",
        "",
        f"**Gate:** `{regime_gate}` | **VCP Screening:** {'✅ Allowed' if vcp_allowed else '🚫 Hold'}",
        "",
        f"> {exposure_guidance}",
        "",
        "## Component Scores",
        "",
        "| Component | Score | Max |",
        "|-----------|------:|----:|",
        f"| Breadth Level (% above 200MA) | {s_level} | 20 |",
        f"| Breadth Trend (20d improvement) | {s_trend} | 15 |",
        f"| MA Stack (% above 50MA) | {s_stack} | 20 |",
        f"| Hi-Lo Ratio | {s_hilo} | 20 |",
        f"| Nifty vs Breadth Divergence | {s_div} | 15 |",
        f"| Short-term Momentum (% above 20MA) | {s_momentum} | 10 |",
        f"| **Total** | **{composite}** | **100** |",
        "",
        "## Raw Metrics",
        "",
        f"| Metric | Value |",
        f"|--------|-------|",
        f"| % Stocks above 200MA | {metrics['pct_above_200ma']:.1f}% |",
        f"| % Stocks above 50MA | {metrics['pct_above_50ma']:.1f}% |",
        f"| % Stocks above 20MA | {metrics['pct_above_20ma']:.1f}% |",
        f"| 52W New Highs | {metrics['new_highs_52w']} |",
        f"| 52W New Lows | {metrics['new_lows_52w']} |",
        f"| Hi-Lo Ratio | {metrics['hi_lo_ratio']:.2f} |",
        f"| Nifty 50 20d Return | {nifty_20d_ret:+.2f}% |",
        f"| Breadth 20d Delta | {breadth_20d_delta:+.2f}% |",
        f"| Stocks Analyzed | {metrics['stocks_analyzed']} |",
        "",
        "---",
        "*Not financial advice. All decisions are yours.*",
    ]
    with open(md_path, "w") as f:
        f.write("\n".join(md_lines))

    print()
    print(f"JSON: {json_path}")
    print(f"MD:   {md_path}")


if __name__ == "__main__":
    main()
