---
name: macro-regime-detector-india
description: Detect India equity market macro regime using cross-asset ratio analysis. Classifies current regime as Broadening/Inflationary/Contraction/Concentration/Transitional using Nifty Bank, IT, Metal, FMCG vs Nifty 50 ratios, India VIX, Gold, and USD/INR. No API key required — uses yfinance. Outputs portfolio posture, sector focus for VCP screening, and screening gate (GO/CAUTION/HOLD). Use when user asks about market regime, macro environment, sector rotation, which sectors to focus on, or wants to know if it's a good time to be in the market.
---

# India Macro Regime Detector

Classify the current Indian equity market regime using 7 cross-asset signals. Tells you *what type* of market you're in — which sectors work, what posture to take, and whether to scan for VCPs at all.

## When to Use

- Start of daily morning routine — Step 1 before breadth check
- User asks "What's the current market regime?"
- User wants to know which sectors to focus VCP scanning on
- User asks about FII flows, VIX, sector rotation
- Market feels off — diagnose what's happening

## Prerequisites

- Python 3.9+ with `yfinance`: `pip install yfinance`
- Internet access
- No API keys required

## Workflow

### Step 1: Run the script

```bash
python3 skills/macro-regime-detector/scripts/detect_regime_india.py \
  --output-dir reports/
```

Optional:
- `--days 260` — lookback for ratio computation (default: 260)
- `--output-dir reports/` — output directory

### Step 2: Read the regime

```
Regime: Broadening (confidence: 82%)
Gate:   GO
Primary: Bank Nifty + IT both outperforming; VIX calm at 12.4
Portfolio: Full deployment. VCP in any sector. 1.5x position size.
VCP Focus: All
```

### Step 3: Apply posture

| Regime | Gate | Action |
|--------|------|--------|
| Broadening | GO | Full deployment. All sectors. 1.5x size. |
| Inflationary | GO | Metal/Energy/PSU VCPs. Avoid IT/FMCG. |
| Contraction | HOLD | Raise cash. No new longs. |
| Concentration | CAUTION | Large-cap IT only. Half size. |
| Transitional | CAUTION | Half size. Wait 2-3 sessions. |

## Output Files

- `reports/regime_india_YYYY-MM-DD_HHMMSS.json` — full data
- `reports/regime_india_YYYY-MM-DD_HHMMSS.md` — human-readable report

## JSON Keys Used Downstream

```json
{
  "regime": "Broadening",
  "screening_gate": "GO",
  "vcp_sector_filter": ["All"],
  "portfolio_posture": "Full deployment..."
}
```

## Combining With Other Skills

**Daily workflow:**
1. **This skill** → regime + sector focus + gate
2. `market-breadth-analyzer-india` → breadth health + exposure level
3. `vcp-screener-india` → candidates filtered to `vcp_sector_filter`

**Gate logic:** `screening_gate == "HOLD"` → stop. Do not run breadth or VCP screener. Preserve capital.

## Resources

- `references/regime_methodology.md` — signal definitions, regime examples, India market history
