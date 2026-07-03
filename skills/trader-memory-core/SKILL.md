---
name: trader-memory-core-india
description: YAML-backed thesis tracking system for Indian equities. Register trade ideas (IDEA→ENTRY_READY→ACTIVE→CLOSED), record entry/exit with INR P&L and R-multiples, add notes, generate postmortems, and track performance summary (win rate, expectancy). No API keys. Use when user wants to track a trade idea, log a position, record an exit, review open trades, or see their performance stats.
---

# Trader Memory Core India

Persistent thesis-tracking system for NSE trades. Captures each trade as a lifecycle from idea to postmortem. Required step 7 of the Phase 3 execution protocol.

## When to Use

- After VCP screener / Episodic Pivot / PEAD flags a candidate — register a thesis
- When entering a position — record entry price, date, shares
- When exiting — record exit price, reason, see P&L in INR + R
- Saturday review — run `review-due` + `postmortem` on closed trades
- Monthly — run `summary` to check expectancy and win rate

## Prerequisites

```bash
pip install pyyaml
```

No API keys required. All data stored locally as YAML files.

## CLI Reference

All commands run from the `scripts/` directory or via `python3 skills/trader-memory-core/scripts/thesis_cli.py`.

### Register a new thesis

```bash
python3 thesis_cli.py register RELIANCE.NS vcp_breakout \
  "Stage 2 uptrend. VCP with 3 contractions. Volume dry-up complete. Sector: energy, matches regime." \
  --source vcp_screener \
  --pivot 2850.00 \
  --stop 2720.00 \
  --tags sector:energy nifty50
```

### List all theses

```bash
python3 thesis_cli.py list
python3 thesis_cli.py list --state ACTIVE
python3 thesis_cli.py list --symbol RELIANCE.NS
python3 thesis_cli.py list --strategy vcp_breakout
```

### Show full detail

```bash
python3 thesis_cli.py show TH_RELIANCE_20260704_A3B1
```

### Transition state manually

```bash
python3 thesis_cli.py transition TH_RELIANCE_20260704_A3B1 ENTRY_READY --reason "setup confirmed, waiting for breakout"
```

### Record position entry

```bash
python3 thesis_cli.py open TH_RELIANCE_20260704_A3B1 \
  --price 2855.00 --date 2026-07-05 --shares 35
```

### Record position exit (computes P&L)

```bash
python3 thesis_cli.py close TH_RELIANCE_20260704_A3B1 \
  --price 3090.00 --date 2026-07-18 --reason target_hit
```

Exit reasons: `target_hit | stop_hit | manual | timeout | thesis_broken`

### Add a note

```bash
python3 thesis_cli.py note TH_RELIANCE_20260704_A3B1 "Market breadth turned HOLD — considering reducing to half"
```

### Generate postmortem

```bash
# Print to terminal
python3 thesis_cli.py postmortem TH_RELIANCE_20260704_A3B1

# Save to state/postmortems/
python3 thesis_cli.py postmortem TH_RELIANCE_20260704_A3B1 --save
```

### Review-due list

```bash
python3 thesis_cli.py review-due
```

### Performance summary

```bash
python3 thesis_cli.py summary
```

---

## State Machine

```
IDEA ──────────────→ ENTRY_READY ──→ ACTIVE ──→ PARTIALLY_CLOSED ──→ CLOSED
  ↑_____________________|                └──────────────────────────→ CLOSED
```

| State | Meaning |
|-------|---------|
| IDEA | Flagged by screener; not yet confirmed |
| ENTRY_READY | Setup confirmed; order ready to place |
| ACTIVE | Position open |
| PARTIALLY_CLOSED | Scaled out but still holding |
| CLOSED | Fully exited; P&L locked |

## File Layout

```
state/
  theses/
    TH_RELIANCE_20260704_A3B1.yaml
    TH_TATAMOTORS_20260702_F9E2.yaml
    ...
  postmortems/
    TH_RELIANCE_20260704_A3B1_postmortem.md
    ...
```

Each thesis ID: `TH_{SYMBOL}_{YYYYMMDD}_{4HEX}` — unique, sortable, human-readable.

## P&L Calculation

```
pnl_inr = (exit_price - entry_price) × shares
risk_per_share = entry_price - stop_price   # falls back to 7% if no stop
pnl_r = pnl_inr / (risk_per_share × shares)
```

Expectancy = `win_rate × avg_win_R + loss_rate × avg_loss_R`

Minimum bar: expectancy ≥ 0.3R to keep a strategy active.

## Integration with Other Skills

| Step | Skill | Action |
|------|-------|--------|
| 1 | VCP / PEAD / Episodic Pivot | Flags candidate |
| 2 | Trader Memory Core | `register` thesis with pivot + stop |
| 3 | Market Breadth + FTD | Both GO → `transition` to ENTRY_READY |
| 4 | You execute at broker | `open` position |
| 5 | Position exits | `close` with reason |
| 6 | Saturday review | `postmortem --save`, fill "Lessons Learned" |
| 7 | Monthly | `summary` → adjust strategy allocations |
