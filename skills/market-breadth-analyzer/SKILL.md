---
name: market-breadth-analyzer-india
description: Analyze NSE market breadth health for India equity markets. Computes 6-component breadth score (0-100) from Nifty 500 component data via yfinance. Outputs exposure guidance (how much capital to deploy) and regime gate (GO/CAUTION/HOLD) for use before running VCP screener. Use when user asks about market health, breadth, how many stocks are in uptrend, whether it's safe to buy, or wants to know exposure level.
---

# India Market Breadth Analyzer

Quantify NSE market health using a 6-component scoring system (0-100). Measures how broadly the market is participating in any move. No API key required — uses yfinance.

## When to Use

- User asks "Is the market healthy enough to buy?"
- User wants to know advance-decline breadth for NSE
- User asks how many Nifty 500 stocks are in Stage 2 uptrend
- User wants exposure guidance before running VCP screener
- Daily morning routine: Step 2 after macro regime check

## Prerequisites

- Python 3.9+ with `yfinance` installed: `pip install yfinance`
- Internet access
- No API keys required

## Workflow

### Step 1: Run the script

```bash
python3 skills/market-breadth-analyzer/scripts/analyze_breadth_india.py \
  --output-dir reports/
```

Optional arguments:
- `--days 260` — lookback period in trading days (default: 260)
- `--output-dir reports/` — output directory

### Step 2: Read the score

```
Breadth Score: 72/100
[████████████████████░░░░░] 72%
Gate: GO | Constructive — deploy 70-80% capital.
```

### Step 3: Apply exposure guidance

| Score | Gate | Action |
|-------|------|--------|
| 80-100 | GO | Deploy 90-100% planned capital. All VCPs valid. |
| 65-79 | GO | Deploy 70-80%. High-quality VCPs only. |
| 50-64 | GO | Deploy 40-60%. Textbook VCPs (90+ score) only. |
| 35-49 | CAUTION | Deploy 20-30%. Cash is a position. |
| 0-34 | HOLD | Capital preservation. No new longs. |

## Output Files

- `reports/breadth_india_YYYY-MM-DD_HHMMSS.json` — full data for downstream use
- `reports/breadth_india_YYYY-MM-DD_HHMMSS.md` — human-readable report

## JSON Keys Used Downstream

```json
{
  "composite_score": 72,
  "regime_gate": "GO",
  "vcp_screening_allowed": true,
  "exposure_guidance": "Constructive — deploy 70-80% capital..."
}
```

## Combining With Other Skills

**Daily workflow order:**
1. `macro-regime-detector-india` → determine regime and sector focus
2. **This skill** → confirm market health and set capital deployment level
3. `vcp-screener-india` → only if `vcp_screening_allowed == true`

**Gate logic:** If `regime_gate == "HOLD"` from either regime detector or this skill, do not proceed to VCP screening.

## Resources

- `references/breadth_methodology.md` — component definitions, warning signs, interpretation guide
