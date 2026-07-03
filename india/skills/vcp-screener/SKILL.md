---
name: vcp-screener-india
description: Screen NSE Nifty 500 stocks for Mark Minervini's Volatility Contraction Pattern (VCP). Identifies Stage 2 uptrend stocks forming tight bases with contracting volatility near breakout pivot points. Uses yfinance — no API key required. Benchmarks relative strength against Nifty 50. Outputs JSON, Markdown, and interactive HTML report with INR position sizing. Use when user requests VCP screening on Indian stocks, NSE/Nifty 500 setups, Minervini-style patterns in India, or breakout candidates with defined risk in INR.
---

# India VCP Screener — Nifty 500

Screen NSE Nifty 500 stocks for Mark Minervini's Volatility Contraction Pattern (VCP), identifying Stage 2 uptrend stocks with contracting volatility near breakout pivot points. Benchmarks RS against Nifty 50 (`^NSEI`). No API key required.

## When to Use

- User asks for VCP screening on Indian/NSE stocks
- User wants Minervini-style setups in the Nifty 500 universe
- User requests Stage 2 momentum stock scanning for India
- User asks for breakout candidates with INR-denominated risk
- User wants tight base / volatility contraction patterns on NSE

## Prerequisites

- Python 3.10+
- `pip install yfinance` (only dependency beyond stdlib)
- No API key required

## Workflow

### Step 1: Install dependency

```bash
pip install yfinance
```

### Step 2: Run the screener

```bash
# Default: Nifty 500, top 30 results, ₹5L account, 2% risk/trade
python3 skills/vcp-screener/scripts/screen_vcp_india.py --output-dir reports/

# Custom account size and risk
python3 skills/vcp-screener/scripts/screen_vcp_india.py \
  --account-size 1000000 --risk-pct 1.5 --output-dir reports/

# Custom universe
python3 skills/vcp-screener/scripts/screen_vcp_india.py \
  --universe RELIANCE.NS TCS.NS INFY.NS HDFCBANK.NS

# Strict mode — only Pre-breakout or Breakout with valid VCP
python3 skills/vcp-screener/scripts/screen_vcp_india.py --strict --output-dir reports/
```

### Step 3: Review Results

Open the generated HTML report in a browser for the best experience. Also read the JSON and Markdown reports.

### Step 4: Present Analysis

For each top candidate, present:
- **Quality** (`composite_score` / rating) — how well-formed is the VCP?
- **Execution State** — is it buyable now? (Pre-breakout / Breakout = actionable)
- **Pattern Type** — Textbook VCP / VCP-adjacent / Post-breakout / Extended / Damaged
- Contraction details (depths and ratios)
- Trade setup: pivot price, stop-loss, risk percentage
- Volume dry-up ratio
- Relative strength vs Nifty 50
- **Position size** in INR based on account size and risk %

### Step 5: Provide Actionable Guidance

**By Execution State (primary filter):**
- **Pre-breakout / Breakout:** Active entry window — apply rating-based sizing
- **Building Base:** Pattern forming — add to watchlist
- **Extended / Overextended:** Trade missed — wait for next base
- **Damaged / Invalid:** Setup invalidated — do not enter

**By Rating (secondary):**
- **Textbook VCP (90+):** Buy at pivot, aggressive sizing (1.5-2x)
- **Strong VCP (80-89):** Buy at pivot, standard sizing (1x)
- **Good VCP (70-79):** Buy on volume confirmation (0.75x)
- **Developing (60-69):** Watchlist, wait for tighter contraction
- **Weak/No VCP (<60):** Skip

## Key Arguments

| Argument | Default | Description |
|---|---|---|
| `--account-size` | 500000 | Account size in INR |
| `--risk-pct` | 2.0 | Risk per trade as % of account |
| `--universe` | Nifty 500 | Custom symbols list (with .NS suffix) |
| `--max-candidates` | 150 | Max stocks for full VCP analysis |
| `--top` | 30 | Results to include in report |
| `--strict` | off | Only Pre-breakout + Breakout states |
| `--min-contractions` | 2 | Minimum contractions (2-4) |
| `--lookback-days` | 120 | VCP pattern lookback window |
| `--trend-min-score` | 85.0 | Minimum trend template score |

## 3-Phase Pipeline

1. **Pre-Filter** — Price > ₹50, volume > 100k, 20% above 52w low, within 30% of 52w high
2. **Trend Template** — 7-point Stage 2 filter with 260-day histories vs Nifty 50 benchmark
3. **VCP Detection** — Pattern analysis, scoring, position sizing, report generation

## Output

- `vcp_india_YYYY-MM-DD_HHMMSS.json` — Structured results
- `vcp_india_YYYY-MM-DD_HHMMSS.md` — Human-readable report
- `vcp_india_YYYY-MM-DD_HHMMSS.html` — Interactive HTML report (open in browser)

## Resources

- `references/vcp_methodology.md` — VCP theory and Trend Template explanation
- `scripts/calculators/` — Core pattern detection math (shared with US version)
- `scripts/nse_universe.py` — Nifty 500 symbol list
- `scripts/data_collector.py` — yfinance data layer
