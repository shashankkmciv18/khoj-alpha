---
name: ftd-detector-india
description: Detect Follow-Through Day (FTD) signals for Nifty 50 and Bank Nifty to confirm market bottoms after corrections. Uses O'Neil methodology — tracks rally attempts, counts to Day 4+, confirms 1.7%+ gain on higher volume. Also tracks distribution days (0.2%+ down on higher volume). Outputs market state (CONFIRMED_UPTREND/RALLY_ATTEMPT/CORRECTION etc.), exposure guidance, and GO/CAUTION/HOLD gate. No API key required — yfinance only. Use when user asks if market has bottomed, about follow-through days, whether it's safe to buy again, or wants to know if a correction is over.
---

# FTD Detector India

Detect Follow-Through Day signals for Nifty 50 + Bank Nifty using William O'Neil's methodology. Confirms market bottoms after corrections — the offensive complement to the Market Breadth Analyzer.

## When to Use

- Market has corrected 5%+ and user asks "is it safe to buy?"
- User wants to know if a rally attempt has been confirmed
- User asks about follow-through days or market bottoming signals
- Daily morning routine: check FTD gate before scanning for setups
- Breadth score has been recovering — confirm with FTD

## Prerequisites

```bash
pip install yfinance pandas
```

No API keys required.

## Workflow

### Step 1: Run the script

```bash
python3 skills/ftd-detector/scripts/ftd_detector_india.py --output-dir reports/
```

### Step 2: Read the output

Outputs:
- `reports/ftd_india_YYYY-MM-DD_HHMMSS.json`
- `reports/ftd_india_YYYY-MM-DD_HHMMSS.md`

### Step 3: Apply the gate

| State | Gate | Action |
|-------|------|--------|
| CONFIRMED_UPTREND | GO | Run VCP screener, full deployment |
| RALLY_ATTEMPT | CAUTION | 50-75% exposure, wait for FTD |
| EARLY_RALLY | CAUTION | Light only, < Day 4 |
| UNDER_PRESSURE | CAUTION | Reduce positions |
| CORRECTION | HOLD | No new longs, raise cash |

## State Machine

```
UPTREND → CORRECTION (5%+ decline) → EARLY_RALLY (any bounce)
→ RALLY_ATTEMPT (Day 4+) → CONFIRMED_UPTREND (FTD: +1.7% on higher volume)

Invalidation: rally undercuts prior low → back to CORRECTION
Distribution days (dd_count_25 >= 4) → UNDER_PRESSURE
```

## Output Format

```json
{
  "overall_state": "CONFIRMED_UPTREND",
  "ftd_gate": "GO",
  "exposure_guidance": "Full exposure. All setups valid.",
  "nifty50": {
    "state": "CONFIRMED_UPTREND",
    "drawdown_pct": -6.8,
    "days_since_low": 6,
    "rally_pct_from_low": 3.2,
    "ftd_detected": true,
    "ftd_date": "2026-07-02",
    "dd_count_25": 2
  }
}
```

## Combining with Other Skills

- Run **before** market-breadth-analyzer-india — FTD is the offensive signal, breadth is confirmation
- If FTD gate is HOLD, skip VCP screener entirely
- If FTD gate is GO but breadth score < 50, treat as CAUTION (breadth overrides)
- FTD + breadth both GO → full deployment of VCP candidates
