---
name: pead-screener-india
description: Screen NSE stocks for Post-Earnings Announcement Drift (PEAD) setups. Autonomously detects gap-up events (>3% open gap + 2x volume) in the last 14 days without needing an earnings calendar, classifies setup phase (Active Drift / Red Candle Pullback / Extended / Failed), scores quality 0-100, and computes INR position size. No API key required — uses yfinance. Use when user asks about post-earnings drift, earnings gap follow-through, PEAD setups, or wants to find stocks that gapped up recently on results.
---

# PEAD Screener India — Post-Earnings Announcement Drift

## When to Use

- User asks for PEAD screening or post-earnings drift analysis on NSE stocks
- User wants to find stocks that gapped up on earnings/results in the last 2 weeks
- User wants to find "red candle pullback" setups after earnings gaps
- User asks "which stocks had big earnings moves recently?"
- Run after VCP screener as a complementary opportunity source

## Prerequisites

- Python 3.9+
- `yfinance` (`pip install yfinance`)
- No API keys required

## Workflow

### Step 1: Run the Screener

```bash
# Default: scan NSE_LIQUID universe (60 stocks), 14-day lookback
python3 skills/pead-screener/scripts/screen_pead_india.py \
  --account-size 500000 --risk-pct 2.0 --output-dir reports/

# Custom universe
python3 skills/pead-screener/scripts/screen_pead_india.py \
  --universe RELIANCE.NS TCS.NS HDFCBANK.NS \
  --lookback-days 21 --min-gap 4.0 \
  --account-size 500000 --risk-pct 2.0
```

### Step 2: Review Results

**Phase classifications:**
- `RED_CANDLE_PULLBACK` — Best entry: stock pulled back 1-3 days after gap, still above event open
- `ACTIVE_DRIFT` — Actionable: still drifting higher since gap day
- `EXTENDED` — Too extended (>10% above event high) — wait for base
- `BREAKOUT_HOLD` — Consolidating near event high — watch
- `FAILED` — Fell below event day open — avoid

**Score interpretation:**
- 80-100: High-quality event with strong setup — act on actionable phases
- 60-79: Good event, moderate setup
- 40-59: Weak event or stale setup — watchlist only
- <40: Skip

### Step 3: Apply Manual Checks Before Entry

- [ ] Was there an actual catalyst? (earnings, guidance, contract — verify on NSE/BSE announcements)
- [ ] Volume dried up on pullback days (confirms accumulation, not distribution)
- [ ] No secondary gap-down since event day
- [ ] Regime + breadth checks pass (run market-breadth-analyzer-india first)

## Output

- `reports/pead_india_YYYY-MM-DD_HHMMSS.json` — Full results with all metrics
- `reports/pead_india_YYYY-MM-DD_HHMMSS.md` — Human-readable report

## Combining with Other Skills

1. `market-breadth-analyzer-india` → confirm market healthy before buying any PEAD
2. `macro-regime-detector-india` → regime tells which sectors' PEAD events are worth chasing
3. `vcp-screener-india` → VCP + PEAD on same stock = very high conviction setup
4. `episodic-pivot-analyzer-india` → EP identifies Day 1; PEAD handles Day 2-10 drift
