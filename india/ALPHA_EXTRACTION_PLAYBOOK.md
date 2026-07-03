# India Alpha Extraction Playbook

> Universe: NSE 500 · Benchmark: Nifty 50 · Tools: yfinance + Claude Code · Time/day: 20–30 min

---

## System Architecture — 5 Layers of Alpha

| Layer | Purpose | Tools |
|---|---|---|
| **Timing** | When to trade | Macro Regime Detector, Market Breadth Analyzer, FTD Detector, IBD Distribution Day Monitor |
| **Opportunity** | What to trade | VCP Screener, Momentum Burst, Episodic Pivot, PEAD Screener, Exhaustion Hammer |
| **Execution** | How to trade it | Breakout Trade Planner, Position Sizer, Options Advisor, Trader Memory Core |
| **Edge Research** | Discover new edges | Edge Pipeline (5-stage), Backtest Expert, Signal Postmortem |
| **Improvement** | Get better over time | Monthly Review, Performance Coach, Skill Self-Improvement Loop (launchd) |

---

## Phase 1 — Infrastructure Setup (One-time, 2–3 hours)

```bash
pip install yfinance pandas numpy requests

# Smoke-test the India data pipeline
cd /Users/shashank/VCP_Trading/india
python3 skills/vcp-screener/scripts/data_collector.py

# Test screener on small universe first
python3 skills/vcp-screener/scripts/screen_vcp_india.py \
    --universe RELIANCE.NS TCS.NS HDFCBANK.NS INFY.NS ICICIBANK.NS \
              SBIN.NS BAJFINANCE.NS TITAN.NS SUNPHARMA.NS MARUTI.NS \
    --account-size 500000 --risk-pct 2.0 --output-dir reports/test/
```

**Config checklist:**
- [ ] Set `--account-size` to actual INR trading capital
- [ ] Verify yfinance `.NS` data downloads correctly
- [ ] Confirm HTML report generates and opens
- [ ] No API keys required for core workflow

---

## Phase 2 — Daily Morning Scan (20–30 min, 8:00–9:15 AM IST)

### Decision tree

```
08:00  MACRO REGIME DETECTOR
         │
         ├─ Broadening / Concentration ──── GO → Step 2
         ├─ Inflationary ─────────────────── SECTOR FILTER → Step 2 (metals/energy only)
         ├─ Transitional ─────────────────── HALF SIZE → Step 2
         └─ Contraction ──────────────────── STOP. Raise cash. No new longs.

08:10  MARKET BREADTH ANALYZER
         │
         ├─ Score ≥ 65  ──── GO  Deploy 80–100% planned capital
         ├─ Score 50–64 ──── CAUTION  Deploy 50–60%. Textbook VCPs only.
         ├─ Score 35–49 ──── HOLD  20–30% max. Cash is a position.
         └─ Score < 35  ──── STOP. Preserve capital.

08:20  VCP SCREENER — NSE 500
         │
         ├─ Filter candidates by regime.vcp_sector_filter
         ├─ Actionable (Pre-breakout / Breakout) — review first
         ├─ Watchlist — upcoming setups
         └─ Manual checklist before any order

09:00  POSITION SIZING (auto-calculated in HTML report)
         ├─ Risk/trade: 2% account
         ├─ Max single position: 15% account
         └─ Max total portfolio heat: 8–10%

09:15  MARKET OPENS → Execute manually at broker
```

### Commands

```bash
python3 skills/macro-regime-detector/scripts/detect_regime_india.py --output-dir reports/
python3 skills/market-breadth-analyzer/scripts/analyze_breadth_india.py --output-dir reports/
python3 skills/vcp-screener/scripts/screen_vcp_india.py \
    --account-size 500000 --risk-pct 2.0 \
    --max-candidates 100 --top 20 \
    --output-dir reports/
# HTML report auto-saved at reports/vcp_india_*.html
```

---

## Phase 3 — Trade Execution Protocol (Per trade)

| # | Check | Tool | Gate |
|---|---|---|---|
| 1 | Weekly chart confirms Stage 2 base | Technical Analyst (chart image) | MUST PASS |
| 2 | Volume dry-up visible (dry_up_ratio < 1.0x) | VCP report | MUST PASS |
| 3 | No earnings within 2 weeks | NSE earnings calendar | MUST PASS |
| 4 | Risk from entry ≤ 10% | VCP pivot proximity | Prefer < 8% |
| 5 | Portfolio heat after trade < 10% | Exposure Coach | MUST PASS |
| 6 | Sector matches regime.vcp_sector_filter | Macro Regime report | Soft gate |
| 7 | Register thesis in Trader Memory Core | trader-memory-core CLI | Required |

**Position sizing formula:**
```
risk_amount = account_size × 0.02
shares = int(risk_amount / (entry_price - stop_price))
capital = shares × entry_price
```
HTML report calculates this automatically. Use those numbers.

---

## Phase 4 — Edge Research Loop (Weekly, Saturday, 2–3 hours)

### The 5-stage Edge Pipeline

```
Edge Candidate Agent → hints.yaml
        ↓
Hint Extractor → edge_concepts.yaml
        ↓
Concept Synthesizer → strategy_drafts/*.yaml
        ↓
Strategy Designer → review.yaml (PASS/REVISE/REJECT)
        ↓
Strategy Reviewer + Backtest Expert → trade or discard
```

### India-specific edge hypotheses to research

1. **F&O expiry drift** — NSE weekly Thursday expiry creates forced covering. VCPs forming before expiry week may breakout sharper.
2. **FII/DII flow divergence** — When FIIs sell but DIIs buy aggressively, PSU/midcap sectors hold. Detectable via NSE flow data.
3. **Post-budget sector surge** — Budget creates 2–4 week momentum in beneficiary sectors (infra, defence, capex). Seasonal edge.
4. **PEAD in India** — Post-earnings drift is larger and longer than US markets. 2–10 day hold window after Q results surprise.
5. **Monsoon sector rotation** — June–Sept: agri/FMCG/rural leads. Recurring seasonal breadth pattern.
6. **RBI rate cycle timing** — Rate cut cycles historically precede Bank Nifty outperformance by 3–6 months.

### Backtesting requirements before trading any new edge

- Minimum 3 years of NSE data
- Minimum 20 trade sample size
- Positive expectancy after 0.5% round-trip slippage (NSE midcap standard)
- Run via Backtest Expert on yfinance historical data

---

## Phase 5 — Review & Improvement Loop

### Per closed trade
- **Signal Postmortem** — why did it work / fail? Entry timing, regime misread, stop placement, position size, behavioral bias.

### Weekly
- **Weekly Performance Digest** — P&L vs expectancy benchmark, win rate, avg R, which setups worked.
- **Trade Performance Coach** — behavioral pattern detection (cutting winners early? holding losers? over-trading?).

### Monthly
- **Monthly Performance Review** — regime-conditional P&L, setup type breakdown, MAE/MFE analysis.
- **Edge Strategy Reviewer** — re-score active strategies. Retire edges with declining performance.

**Key metric:** `Expectancy = (Win rate × Avg win) − (Loss rate × Avg loss)`
Minimum bar: positive expectancy above ₹500/trade (or 0.3R) to keep a strategy active.

---

## Phase 6 — Automated Self-Improvement (launchd, zero effort)

Three launchd agents from the upstream repo auto-improve skills daily.

| Job | Schedule | What it does |
|---|---|---|
| Skill Improvement Loop | Daily 05:00 | Auto-scores one skill, applies improvements via Claude CLI, creates PR if score improves |
| Skill Generation (weekly) | Saturday 06:00 | Mines Claude Code session logs for new skill ideas, scores and adds to backlog |
| Skill Generation (daily) | Daily 07:00 | Designs full skill from highest-scoring backlog idea, creates PR if PASS-rated |

```bash
# Setup (from claude-trading-skills directory)
cp launchd/com.trade-analysis.skill-improvement.plist ~/Library/LaunchAgents/
cp launchd/com.trade-analysis.skill-generation-daily.plist ~/Library/LaunchAgents/
cp launchd/com.trade-analysis.skill-generation-weekly.plist ~/Library/LaunchAgents/

# Edit each plist: replace $PROJECT_DIR with /Users/shashank/VCP_Trading/claude-trading-skills

# Load
launchctl load ~/Library/LaunchAgents/com.trade-analysis.skill-improvement.plist
launchctl load ~/Library/LaunchAgents/com.trade-analysis.skill-generation-daily.plist
launchctl load ~/Library/LaunchAgents/com.trade-analysis.skill-generation-weekly.plist

# Verify
launchctl list | grep skill
```

**Prerequisites:** git repo with clean working tree on `main`, `gh` CLI authenticated, `uv sync --extra dev && pre-commit install` run once.

---

## Build Roadmap

| Priority | What to build | Alpha unlocked | Status |
|---|---|---|---|
| P0 | VCP Screener NSE 500 | Primary setup identification | Done |
| P0 | Market Breadth Analyzer (India) | Market timing gate | Done |
| P0 | Macro Regime Detector (India) | Sector focus + sizing multiplier | Done |
| P1 | NSE PEAD Screener | Post-earnings drift, high win rate | Done |
| P1 | NSE Episodic Pivot Analyzer | Gap-up on earnings/news | Done |
| P1 | Trader Memory Core (India) | Thesis tracking → postmortem loop | Done |
| P1 | FTD Detector (Nifty) | Market bottom confirmation | Done |
| P2 | Edge Pipeline (India) | Systematic new edge discovery | Done |
| P2 | Momentum Burst Screener (NSE) | 4%+ single-day breakouts | Done |
| P3 | Self-improvement loop setup | Skills auto-improve daily | **Done** |
| P3 | Web Dashboard (all tools) | Single-pane unified view | **Done** |
| P3 | Decisions document | Architecture rationale | **Done** |

---

*Not financial advice. All trading decisions are yours.*
