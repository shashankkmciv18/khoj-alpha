---
name: episodic-pivot-analyzer-india
description: Detect Stockbee-style Episodic Pivot (EP) events in NSE stocks — single-day moves of 4%+ on 2.5x+ volume, graded A/B/C by gap size, volume shock, close location, and range expansion. Identifies Day 1 EP events and Day 2 entry opportunities with INR position sizing. No API key required — yfinance only. Use when user asks about episodic pivots, gap-up trades, Day 2 entries, catalyst-driven momentum, or wants to find stocks that made unusually large moves today or yesterday.
---

# Episodic Pivot Analyzer India

## When to Use

- User asks for episodic pivots or Day 1/Day 2 EP trades on NSE
- User wants to find stocks that made big moves (4%+) today or yesterday
- User asks "which stocks gapped up on high volume recently?"
- User wants fast 2-5 day momentum trades after fundamental catalysts
- Run alongside VCP screener for a complementary short-term edge

## Prerequisites

- Python 3.9+
- `yfinance` (`pip install yfinance`)
- No API keys required

## Workflow

### Step 1: Run the Screener

```bash
# Default: 60 NSE liquid stocks, last 5 days
python3 skills/episodic-pivot-analyzer/scripts/screen_ep_india.py \
  --account-size 500000 --risk-pct 2.0 --output-dir reports/

# Wider scan
python3 skills/episodic-pivot-analyzer/scripts/screen_ep_india.py \
  --lookback-days 5 --min-gain 4.0 \
  --account-size 500000 --risk-pct 2.0
```

### Step 2: Interpret Grades

| Grade | Criteria | Action |
|---|---|---|
| A | ≥7% gain, ≥4x volume, close location ≥0.75, range expansion ≥2x | Buy Day 2 open or same-day close |
| B | ≥5% gain, ≥3x volume, close location ≥0.65 | Buy Day 2 on pullback to VWAP/open |
| C | ≥4% gain, ≥2.5x volume | Watch only, do not chase |

### Step 3: Entry Timing by Action Label

- `DAY1_ENTRY` — EP day still open; entry at close or wait for Day 2
- `DAY2_ENTRY` — Strong Day 2; enter on any intraday pullback
- `DAY2_PULLBACK_WATCH` — Day 2 but price has faded; wait for reclaim
- `DAY3_PULLBACK_ENTRY` — 3rd day; only enter if above EP day open
- `FAILED` — Below EP day open; skip
- `TOO_LATE` — Day 4+; thesis stale

### Step 4: Manual Verification

Always verify the catalyst before entering:
- Check NSE/BSE corporate announcements (nseindia.com → Corporate Actions)
- Earnings beat, guidance raise, contract win, SEBI approval = valid EP
- Random price move without news = skip

## Output

- `reports/ep_india_YYYY-MM-DD_HHMMSS.json`
- `reports/ep_india_YYYY-MM-DD_HHMMSS.md`

## Risk Management

- Stop = EP day low (if price closes below this, EP thesis is broken, exit next open)
- Target = EP day gain × 1.5 as first partial target
- Hold max 5 days — EP is a short-term trade, not a position trade
- If no follow-through by Day 3 → exit

## Combining with Other Skills

- `pead-screener-india` → EP identifies the event (Day 1); PEAD monitors the drift (Day 2-10)
- `market-breadth-analyzer-india` → only chase Grade A EPs in HOLD/CAUTION regimes; all grades OK in GO
- `vcp-screener-india` → if a VCP stock also shows an EP, very high conviction setup
