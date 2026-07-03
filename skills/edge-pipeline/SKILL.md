# Edge Pipeline — India

Systematic 5-stage framework for discovering, validating, and deploying new trading edges on NSE. Template-based — no LLM API required.

## Pipeline Stages

```
Stage 1: Observe  →  Stage 2: Synthesize  →  Stage 3: Score  →  Stage 4: Backtest  →  Stage 5: Deploy
observe.py           synthesize_edge.py      review_edge.py      (manual/yfinance)      (screeners)
```

## Stage 1 — Record Observations

```bash
# Interactive (prompts you)
python3 skills/edge-pipeline/scripts/observe.py

# One-liner
python3 skills/edge-pipeline/scripts/observe.py add \
    "VCP breakouts on Thursday pre-expiry ran harder last 3 weeks" \
    --category nse_microstructure \
    --tags fno expiry vcp

# List recorded observations
python3 skills/edge-pipeline/scripts/observe.py list
python3 skills/edge-pipeline/scripts/observe.py list --category sector_rotation
```

Categories: `breakout_timing`, `volume_pattern`, `sector_rotation`, `regime_signal`, `earnings_reaction`, `macro_cross_asset`, `nse_microstructure`, `other`

## Stage 2 — Synthesize to Hypotheses

```bash
python3 skills/edge-pipeline/scripts/synthesize_edge.py
```

- Seeds 5 pre-built India-specific hypotheses on first run
- Clusters user observations (≥2 per category/tag) into new hypotheses
- Marks promoted observations

## Stage 3 — Score and Review

```bash
python3 skills/edge-pipeline/scripts/review_edge.py
```

Scores each hypothesis 0–100 on 5 criteria:
- **Testability** (25pts) — can it be backtested on yfinance data?
- **Edge strength** (25pts) — why is the market wrong here?
- **Sample size** (20pts) — occurrences per year
- **Implementation** (20pts) — yfinance-only vs. needs scraping vs. paid data
- **Risk clarity** (10pts) — stop rule defined?

Verdicts: **PASS** ≥ 70, **REVISE** 45–69, **REJECT** < 45.

## Stage 4 — Backtest (Manual)

For PASS hypotheses:
```bash
# Use yfinance historical data, 3yr minimum, 20+ trade samples
# Measure: Win rate, avg R, expectancy, max drawdown
# Minimum bar: expectancy > 0.3R (positive after 0.5% round-trip slippage)
```

## Stage 5 — Deploy

Promote validated edges to new screeners under `india/skills/`.

## Pre-seeded Hypotheses

| Name | Type | Status |
|------|------|--------|
| fo_expiry_drift | NSE structural | PASS |
| fii_dii_divergence | Flow | REVISE |
| post_budget_sector_surge | Seasonal | REVISE |
| pead_india_amplified | Behavioral | PASS |
| monsoon_sector_rotation | Seasonal | REVISE |

## State Files

```
state/edge/
  observations/   ← YAML per observation
  hypotheses/     ← YAML per hypothesis (with scores)
```
