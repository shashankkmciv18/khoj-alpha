# Momentum Burst Screener — India (NSE)

Stockbee-style 4%+ single-day surge screener for NSE. Finds stocks immediately after a momentum burst when the hold window is still open (3–7 days).

## Three Trigger Families

| Trigger | Criteria | Strength |
|---------|----------|----------|
| **A** | Day gain ≥ 4%, vol ≥ 1.5x avg, close in top 60% of range | Strong |
| **B** | Day gain ≥ 3%, vol ≥ 2x avg, close in top 65% of range | Medium |
| **C** | Range expansion ≥ 2x ATR, vol ≥ 1.5x, gain ≥ 2.5% | Range burst |

Failure filters applied: no prior 15% run-up in 5 days, no prior high-range bars, must have vol ratio ≥ 1.2x.

## Scoring (0–100)

| Component | Max pts |
|-----------|---------|
| Trigger type (A/B/C) | 30 |
| Volume ratio | 25 |
| Prior contraction | 20 |
| Close location in bar | 15 |
| Risk from entry | 10 |

Ratings: **A** ≥ 80, **B** ≥ 65, **C** ≥ 50, **Watch** < 50.

## Usage

```bash
# Default: scan NSE liquid 60 stocks, lookback last 3 days
python3 skills/momentum-burst-screener/scripts/screen_momentum_burst.py \
    --account-size 500000 --risk-pct 2.0 --output-dir reports/

# Custom universe
python3 skills/momentum-burst-screener/scripts/screen_momentum_burst.py \
    --universe RELIANCE.NS TCS.NS INFY.NS --lookback-days 5

# All args
--universe          Custom symbol list (with .NS suffix)
--lookback-days     Days to look back for burst (default: 3)
--min-gain          Min % gain for Trigger A (default: 4.0)
--account-size      Portfolio size in INR (default: 500000)
--risk-pct          Risk per trade % (default: 2.0)
--output-dir        Output directory (default: reports/)
```

## Output

Saves `momentum_burst_india_YYYY-MM-DD_HHMMSS.json` and `.md` in output directory.

JSON structure:
```json
{
  "metadata": {"universe_size": 60, "candidates_found": 4, ...},
  "results": [
    {
      "symbol": "RELIANCE.NS",
      "burst_date": "2026-07-03",
      "days_since_burst": 1,
      "trigger_type": "A",
      "day_gain_pct": 5.2,
      "volume_ratio": 2.8,
      "score": 87,
      "rating": "A",
      "hold_days_remaining": 6,
      "position": {"shares": 14, "capital": 28000, "actual_risk_pct": 1.96}
    }
  ]
}
```

## Trading Rules

- Enter on same day if burst score ≥ 80 and market is still within 2 hours of open
- Enter next day (gap-up entry) if yesterday's burst score ≥ 65
- **Hold window: max 7 days** — exit if stock doesn't follow through
- Stop = burst day low
- Do NOT chase if stock already 5%+ above burst close
- Combine with breadth gate: only trade Grade A/B bursts when breadth score ≥ 50

## Edge Hypothesis

Market participants systematically underreact to single-day momentum events. The 3–7 day window after a qualified burst captures the drift as late buyers follow initial movers. Prior contraction (low volatility before the burst) amplifies the edge — it signals genuine accumulation vs. random noise.

Specific to NSE: FII momentum programs often take 2–3 days to fully position after an initial surge signal, creating persistent price drift.
