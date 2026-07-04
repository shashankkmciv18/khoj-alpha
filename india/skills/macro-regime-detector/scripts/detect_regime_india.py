#!/usr/bin/env python3
"""
India Macro Regime Detector

Cross-asset ratio analysis to classify the current Indian equity market regime.
No API key required — uses yfinance.

Regimes: Broadening | Inflationary | Contraction | Concentration | Transitional

Usage:
    python3 detect_regime_india.py [--days 260] [--output-dir reports/]
"""

import argparse
import json
import os
import sys
from datetime import datetime
from typing import Optional

import yfinance as yf

ASSETS = {
    "nifty50":      "^NSEI",
    "nifty_bank":   "^NSEBANK",
    "nifty_it":     "^CNXIT",
    "nifty_metal":  "^CNXMETAL",
    "nifty_pharma": "^CNXPHARMA",
    "nifty_fmcg":   "^CNXFMCG",
    "india_vix":    "^INDIAVIX",
    "gold":         "GC=F",
    "usd_inr":      "USDINR=X",
}

PORTFOLIO_POSTURE = {
    "Broadening":    "Full deployment. VCP in any sector. Increase position size to 1.5x normal.",
    "Inflationary":  "Focus on Metal, Energy, PSU stocks. Reduce IT/FMCG VCPs.",
    "Contraction":   "Raise cash to 50%+. Only hold best performers. No new longs.",
    "Concentration": "Only large-cap IT/tech VCPs. Avoid mid/small cap.",
    "Transitional":  "Half position sizes. Wait for clarity. 2-3 days observation.",
}

VCP_SECTOR_FILTER = {
    "Broadening":    ["All"],
    "Inflationary":  ["Metals", "Energy", "PSU", "Infrastructure"],
    "Contraction":   [],
    "Concentration": ["IT", "Technology"],
    "Transitional":  ["Large-cap only"],
}

SCREENING_GATE = {
    "Broadening":    "GO",
    "Inflationary":  "GO",
    "Contraction":   "HOLD",
    "Concentration": "CAUTION",
    "Transitional":  "CAUTION",
}


def _fetch_closes(symbol: str, days: int) -> list[float]:
    """Fetch closing prices, most-recent-first. Returns empty list on failure."""
    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(period=f"{days + 30}d", auto_adjust=True)
        if df is None or df.empty:
            return []
        closes = df["Close"].dropna().tolist()
        closes.reverse()
        return closes
    except Exception as e:
        print(f"WARN: {symbol} fetch failed: {e}", file=sys.stderr)
        return []


def _momentum_20d(prices: list[float]) -> Optional[float]:
    """20-day price momentum as percentage change."""
    if len(prices) < 21:
        return None
    return (prices[0] - prices[20]) / prices[20] * 100


def _latest(prices: list[float]) -> Optional[float]:
    return prices[0] if prices else None


def compute_ratios(asset_prices: dict[str, list[float]]) -> dict:
    """Compute all cross-asset ratios."""
    nifty = asset_prices.get("nifty50", [])
    bank = asset_prices.get("nifty_bank", [])
    it = asset_prices.get("nifty_it", [])
    metal = asset_prices.get("nifty_metal", [])
    fmcg = asset_prices.get("nifty_fmcg", [])
    vix = asset_prices.get("india_vix", [])
    gold = asset_prices.get("gold", [])
    usdinr = asset_prices.get("usd_inr", [])

    def ratio_momentum(num: list[float], denom: list[float], window: int = 20) -> Optional[float]:
        """20d momentum of num/denom ratio."""
        if len(num) < window + 1 or len(denom) < window + 1:
            return None
        n_prices = min(len(num), len(denom), window + 5)
        ratios_current = num[0] / denom[0] if denom[0] else None
        ratios_prior = num[window] / denom[window] if denom[window] else None
        if ratios_current is None or ratios_prior is None or ratios_prior == 0:
            return None
        return (ratios_current - ratios_prior) / ratios_prior * 100

    bank_vs_market = ratio_momentum(bank, nifty)
    it_vs_market = ratio_momentum(it, nifty)
    metal_vs_market = ratio_momentum(metal, nifty)
    defensive_rotation = ratio_momentum(fmcg, nifty)
    gold_vs_equity = ratio_momentum(gold, nifty)

    vix_level = _latest(vix)
    inr_mom = None
    if usdinr and len(usdinr) > 20:
        # INR strength = 1/USDINR momentum; positive = INR strengthening
        inv_current = 1 / usdinr[0] if usdinr[0] else None
        inv_prior = 1 / usdinr[20] if usdinr[20] else None
        if inv_current and inv_prior and inv_prior != 0:
            inr_mom = (inv_current - inv_prior) / inv_prior * 100

    def vix_label(v: Optional[float]) -> str:
        if v is None:
            return "unknown"
        if v < 13:
            return "calm"
        if v < 17:
            return "normal"
        if v < 22:
            return "elevated"
        return "fear"

    return {
        "bank_vs_market": bank_vs_market,
        "it_vs_market": it_vs_market,
        "metal_vs_market": metal_vs_market,
        "defensive_rotation": defensive_rotation,
        "gold_vs_equity": gold_vs_equity,
        "inr_strength": inr_mom,
        "vix_level": vix_level,
        "vix_regime": vix_label(vix_level),
    }


def classify_regime(ratios: dict) -> dict:
    """Classify market regime from cross-asset ratios."""
    bank = ratios.get("bank_vs_market")
    it = ratios.get("it_vs_market")
    metal = ratios.get("metal_vs_market")
    defensive = ratios.get("defensive_rotation")
    gold = ratios.get("gold_vs_equity")
    inr = ratios.get("inr_strength")
    vix = ratios.get("vix_level")
    vix_label = ratios.get("vix_regime", "unknown")

    def safe(v: Optional[float], default: float = 0.0) -> float:
        return v if v is not None else default

    signals = []
    sector_leaders = []
    sector_laggards = []

    # Score each sector vs market
    if safe(bank) > 0:
        sector_leaders.append("Financials/Banking")
    else:
        sector_laggards.append("Financials/Banking")

    if safe(it) > 0:
        sector_leaders.append("IT/Technology")
    else:
        sector_laggards.append("IT/Technology")

    if safe(metal) > 0:
        sector_leaders.append("Metals")
    else:
        sector_laggards.append("Metals")

    if safe(defensive) > 0:
        sector_leaders.append("FMCG/Defensives")
    else:
        sector_laggards.append("FMCG/Defensives")

    # Regime classification — order matters; first strong match wins
    regime = "Transitional"
    confidence = 40.0
    primary_signal = "Mixed signals — no clear regime dominant"

    # Broadening: financials + IT both leading, low fear, INR stable/strong
    if (safe(bank) > 0 and safe(it) > 0
            and (vix is None or vix < 17)
            and safe(inr) > -0.5):
        regime = "Broadening"
        confidence_factors = [
            min(safe(bank) / 2 * 30, 30),
            min(safe(it) / 2 * 20, 20),
            20 if vix and vix < 13 else 10,
            10 if safe(inr) > 0 else 5,
        ]
        confidence = min(sum(confidence_factors), 95)
        leaders = [s for s in ["Financials/Banking", "IT/Technology"] if s in sector_leaders]
        primary_signal = f"{', '.join(leaders)} outperforming; VIX {vix_label}; broad participation"

    # Inflationary: metals strongly outperforming, gold rising
    elif safe(metal) > 2.0 and safe(gold) > 0:
        regime = "Inflationary"
        confidence = min(40 + safe(metal) * 5 + safe(gold) * 5, 90)
        primary_signal = f"Metal Nifty +{safe(metal):.1f}% vs market; Gold outperforming — inflation/commodity trade active"
        sector_leaders = [s for s in sector_leaders if "Metal" in s or "FMCG" not in s]

    # Contraction: high VIX or defensives + gold both rising (flight to safety)
    elif (vix is not None and vix > 20) or (safe(defensive) > 1.0 and safe(gold) > 1.0):
        regime = "Contraction"
        if vix and vix > 20:
            confidence = min(40 + (vix - 20) * 5, 90)
            primary_signal = f"India VIX {vix:.1f} — elevated fear; risk-off environment"
        else:
            confidence = min(40 + safe(defensive) * 10 + safe(gold) * 10, 85)
            primary_signal = f"Defensives +{safe(defensive):.1f}% & Gold +{safe(gold):.1f}% vs market — flight to safety"
        sector_leaders = ["FMCG/Defensives", "Gold"]
        sector_laggards = ["Financials/Banking", "IT/Technology", "Metals"]

    # Concentration: only IT leading, banks lagging — narrow tech rally
    elif safe(it) > 1.5 and safe(bank) < 0:
        regime = "Concentration"
        confidence = min(40 + safe(it) * 10, 80)
        primary_signal = f"IT Nifty +{safe(it):.1f}% vs market but Bank Nifty lagging — narrow rally"
        sector_leaders = ["IT/Technology"]

    return {
        "regime": regime,
        "confidence": round(confidence, 1),
        "primary_signal": primary_signal,
        "sector_leaders": sector_leaders,
        "sector_laggards": sector_laggards,
        "portfolio_posture": PORTFOLIO_POSTURE[regime],
        "vcp_sector_filter": VCP_SECTOR_FILTER[regime],
        "screening_gate": SCREENING_GATE[regime],
    }


def main():
    parser = argparse.ArgumentParser(description="India Macro Regime Detector")
    parser.add_argument("--days", type=int, default=260, help="Lookback days (default: 260)")
    parser.add_argument("--output-dir", default="reports/", help="Output directory")
    args = parser.parse_args()

    print("=" * 60)
    print("India Macro Regime Detector")
    print("=" * 60)
    print()

    # Fetch all assets
    asset_prices: dict[str, list[float]] = {}
    for name, symbol in ASSETS.items():
        print(f"  Fetching {name:15} ({symbol})...", end=" ", flush=True)
        closes = _fetch_closes(symbol, args.days)
        if closes:
            asset_prices[name] = closes
            print(f"OK ({len(closes)} bars)")
        else:
            print("WARN (skipped)")

    print()

    ratios = compute_ratios(asset_prices)
    classification = classify_regime(ratios)

    regime = classification["regime"]
    confidence = classification["confidence"]

    print(f"Regime: {regime} (confidence: {confidence:.0f}%)")
    print(f"Primary: {classification['primary_signal']}")
    print(f"Gate:    {classification['screening_gate']}")
    print()
    print(f"Portfolio: {classification['portfolio_posture']}")
    print(f"VCP Focus: {', '.join(classification['vcp_sector_filter']) or 'None — stay in cash'}")
    print()
    print("Cross-Asset Ratios (20d momentum):")
    ratio_labels = {
        "bank_vs_market":    "Bank Nifty vs Nifty 50",
        "it_vs_market":      "IT Nifty vs Nifty 50",
        "metal_vs_market":   "Metal Nifty vs Nifty 50",
        "defensive_rotation":"FMCG vs Nifty 50",
        "gold_vs_equity":    "Gold vs Nifty 50",
        "inr_strength":      "INR Strength (1/USDINR)",
    }
    for key, label in ratio_labels.items():
        val = ratios.get(key)
        if val is not None:
            arrow = "▲" if val > 0 else "▼"
            print(f"  {label:<30} {arrow} {val:+.2f}%")
        else:
            print(f"  {label:<30} N/A")
    vix = ratios.get("vix_level")
    print(f"  {'India VIX':<30} {vix:.1f} ({ratios.get('vix_regime', 'N/A')})" if vix else f"  {'India VIX':<30} N/A")

    # Build output
    result = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "regime": regime,
        "confidence": confidence,
        "primary_signal": classification["primary_signal"],
        "sector_leaders": classification["sector_leaders"],
        "sector_laggards": classification["sector_laggards"],
        "portfolio_posture": classification["portfolio_posture"],
        "vcp_sector_filter": classification["vcp_sector_filter"],
        "screening_gate": classification["screening_gate"],
        "ratios": {k: round(v, 3) if isinstance(v, (int, float)) else v for k, v in ratios.items() if k not in ("vix_level", "vix_regime")},
        "vix_level": ratios.get("vix_level"),
        "vix_regime": ratios.get("vix_regime"),
    }

    os.makedirs(args.output_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    json_path = os.path.join(args.output_dir, f"regime_india_{timestamp}.json")
    md_path = os.path.join(args.output_dir, f"regime_india_{timestamp}.md")

    with open(json_path, "w") as f:
        json.dump(result, f, indent=2)

    gate_emoji = {"GO": "✅", "CAUTION": "⚠️", "HOLD": "🚫"}.get(classification["screening_gate"], "")
    md_lines = [
        "# India Macro Regime Report",
        f"**Date:** {result['generated_at']}",
        "",
        f"## Regime: {regime}",
        f"**Confidence:** {confidence:.0f}%  |  **Gate:** {gate_emoji} `{classification['screening_gate']}`",
        "",
        f"> {classification['primary_signal']}",
        "",
        "## Portfolio Posture",
        f"> {classification['portfolio_posture']}",
        "",
        f"**VCP Sector Focus:** {', '.join(classification['vcp_sector_filter']) or 'None — stay in cash'}",
        "",
        "## Sector Leaders / Laggards",
        "",
        "| Leaders | Laggards |",
        "|---------|----------|",
        f"| {', '.join(classification['sector_leaders']) or '—'} | {', '.join(classification['sector_laggards']) or '—'} |",
        "",
        "## Cross-Asset Ratios (20-day momentum)",
        "",
        "| Signal | Value | Interpretation |",
        "|--------|-------|----------------|",
    ]

    interpretations = {
        "bank_vs_market":     ("Bank Nifty vs Nifty 50", "Financial leadership → risk-on" , "Financials lagging → selective"),
        "it_vs_market":       ("IT Nifty vs Nifty 50",   "Tech leading → growth appetite", "IT lagging → risk-off"),
        "metal_vs_market":    ("Metal Nifty vs Nifty 50", "Commodity/inflation trade active", "Metals underperforming"),
        "defensive_rotation": ("FMCG vs Nifty 50",        "Defensive strength → caution",   "FMCG lagging → risk-on"),
        "gold_vs_equity":     ("Gold vs Nifty 50",         "Flight to safety signal",        "Equity preferred over gold"),
        "inr_strength":       ("INR Strength",             "FII inflows, INR strengthening", "INR weakening, FII outflows"),
    }
    for key, (label, pos_interp, neg_interp) in interpretations.items():
        val = ratios.get(key)
        if val is not None:
            interp = pos_interp if val > 0 else neg_interp
            md_lines.append(f"| {label} | {val:+.2f}% | {interp} |")
        else:
            md_lines.append(f"| {label} | N/A | Insufficient data |")

    vix_interp = {"calm": "Low fear, favorable", "normal": "Normal conditions", "elevated": "Caution warranted", "fear": "Risk-off, avoid new longs"}.get(ratios.get("vix_regime", ""), "")
    vix_val = f"{vix:.1f}" if vix else "N/A"
    md_lines += [
        f"| India VIX | {vix_val} ({ratios.get('vix_regime', 'N/A')}) | {vix_interp} |",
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
