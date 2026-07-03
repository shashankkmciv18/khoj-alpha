# Architecture Decisions — India Trading System

> Decisions made during build. Rationale recorded so future changes are informed.

---

## D01 — Data source: yfinance over paid APIs

**Decision:** Use `yfinance` with `.NS` suffix for all NSE data (prices, volumes, indices).

**Why:** The upstream `claude-trading-skills` repo used Financial Modeling Prep (FMP) API which requires a paid subscription. yfinance provides free end-of-day OHLCV for NSE via Yahoo Finance. Covers all required instruments: individual stocks (`RELIANCE.NS`), Nifty 50 (`^NSEI`), Bank Nifty (`^NSEBANK`), India VIX (`^INDIAVIX`), USDINR (`USDINR=X`), Gold (`GC=F`), sector indices (`^CNXIT`, `^CNXMETAL`, `^CNXPHARMA`, `^CNXFMCG`).

**Trade-off:** No intraday data, no real-time quotes, no earnings calendar. Data delay is 15–20 min end-of-day. Acceptable for swing trading (daily timeframe).

---

## D02 — Timeframe: Daily (not weekly or intraday)

**Decision:** All screeners operate on daily bars.

**Why:** VCP methodology per Minervini is designed for daily bars — weekly bars are used only for visual confirmation. Daily gives sufficient resolution to count volatility contractions and volume dry-ups. Intraday would require paid data and is outside the intended swing-trading workflow.

---

## D03 — Universe: NSE 500 hardcoded fallback + live CSV

**Decision:** `nse_universe.py` ships with a 104-symbol hardcoded list covering Nifty 50 + high-liquidity midcaps, and attempts to fetch the full NSE 500 CSV from the official NSE URL at runtime.

**Why:** NSE's official CSV download doesn't require authentication. Hardcoded fallback ensures the screener works without internet access or if NSE changes their URL. 104 symbols cover ~85% of NSE 500 market cap.

---

## D04 — Benchmark: ^NSEI (Nifty 50), not SPY

**Decision:** Relative strength calculations use `^NSEI` as benchmark.

**Why:** Direct port from the US version used SPY. NSE benchmark is Nifty 50 (`^NSEI`). All RS calculations (52W RS, RS vs benchmark) compare stock return to Nifty 50 return over the same period.

---

## D05 — Pre-filter thresholds adjusted for Indian market

**Decision:** Price > ₹50 (vs $10 in US version), Volume > 100,000 (vs 200,000 in US).

**Why:** NSE stock prices are in INR. ₹50 is roughly equivalent to $0.60 — a very low bar that screens out penny stocks and illiquid instruments while keeping all Nifty 500 stocks. NSE midcap average daily volume is lower than US counterparts, so 100k is the appropriate liquidity floor.

---

## D06 — PEAD: autonomous gap detection, no earnings calendar

**Decision:** PEAD screener detects earnings events by proxy: gap-up > 4% on open + volume ≥ 2× 20-day average. No earnings calendar required.

**Why:** NSE does not publish a free machine-readable earnings calendar. Manual calendar lookups would break automation. The gap + volume proxy captures the market's reaction to earnings announcements with sufficient accuracy for post-earnings drift trading (the goal is to capture the drift, not to perfectly identify the announcement).

**Trade-off:** Some false positives (macro news, circuit breakers). Acceptable because: (1) drift strategy requires follow-through anyway, (2) false positives self-eliminate if drift doesn't materialize.

---

## D07 — FTD detector: both Nifty 50 AND Bank Nifty required

**Decision:** FTD gate is GO only if both `^NSEI` AND `^NSEBANK` show `CONFIRMED_UPTREND`. Worst state wins.

**Why:** Bank Nifty has historically led Nifty 50 at market bottoms. If banks are still deteriorating while Nifty has an FTD, the uptrend confirmation is weaker. Requiring both indices prevents false GO signals during sector-isolated recoveries.

---

## D08 — Trader Memory Core: YAML over SQLite

**Decision:** Each thesis is a separate YAML file (`TH_{SYMBOL}_{DATE}_{HEX}.yaml`). No database.

**Why:**
- YAML files are human-readable, diffable (can be committed to git)
- No schema migrations when fields change
- One file per thesis means no locking contention
- SQLite would require a DB library; YAML only needs `pyyaml`
- For the expected volume (< 500 theses/year) file I/O is negligible

**Trade-off:** No complex queries (e.g., "all trades in sector X between dates Y–Z"). For those, `list_theses()` can be filtered post-load.

---

## D09 — Dashboard: FastAPI + background thread, no task queue

**Decision:** Scan runs in a `daemon=True` Python thread, not Celery/Redis/subprocess queue.

**Why:** A full task queue (Celery, RQ) adds infrastructure complexity that's unnecessary for a single-user local tool. The scan is triggered at most once per morning. A daemon thread prevents orphaned processes on server shutdown. Thread safety is handled by a single `threading.Lock()` on shared state.

**Trade-off:** Only one scan at a time. Second POST `/api/scan` returns `already_running`. Acceptable.

---

## D10 — Dashboard overall gate: three-way (Regime + Breadth + FTD)

**Decision:** `overall_gate = worst(regime_gate, breadth_gate, ftd_gate)`.

**Why:** Each gate addresses a different dimension of market health:
- Regime gate = macro environment suitability
- Breadth gate = participation depth
- FTD gate = confirmed bottom signal

All three must agree on GO for full deployment. One HOLD from any gating component means no new longs.

---

## D11 — Episodic Pivot: 4%+ move on 2.5× volume

**Decision:** EP defined as single-day close > open by ≥4% AND volume ≥ 2.5× 20-day average.

**Why:** Per Gil Morales / Chris Kacher definition adapted to NSE. NSE stocks see more frequent daily moves >2% due to lower float liquidity, so a 4% threshold avoids noise. The 2.5× volume multiplier ensures the move has genuine institutional participation.

---

## D12 — Momentum Burst: look-back 63 trading days (≈ 3 months)

**Decision:** Momentum burst screener uses 63-day look-back for rate-of-change, not 52 weeks.

**Why:** 52-week momentum has publication bias and is well-known. The 63-day (3-month) window captures intermediate-term acceleration before it gets crowded. Also aligns with Indian quarterly results cycle.

---

## D13 — Self-improvement loop (P3): custom daily_scan_runner.py + launchd

**Decision:** Built `india/scripts/daily_scan_runner.py` as the India scan orchestrator. Scheduled via macOS launchd at 02:30 UTC (= 08:00 IST).

**Why:** A single Python runner makes it easy to add/remove skills without editing XML plists. Each skill is listed in the SCANS list; `required=False` skills are skipped if their script doesn't exist yet. launchd is preferred over cron on macOS — it survives sleep/wake cycles.

**How to activate:**
```bash
bash india/scripts/setup_autoloop.sh
```

For upstream skill improvement loop: copy plists from `claude-trading-skills/launchd/`, edit `$PROJECT_DIR`, `launchctl load`.

---

## D14 — Position sizing: 2% risk per trade, 8–10% max portfolio heat

**Decision:** Default risk is 2% of account per trade. HTML report auto-calculates shares based on entry − stop.

**Why:** Minervini recommended 1–2.5%. 2% is the standard institutional swing trading parameter. At 2% risk and 10% max heat, portfolio can hold 5 positions simultaneously.

**Formula:**
```
risk_amount = account_size × 0.02
shares = floor(risk_amount / (entry - stop))
```

---

## D15 — No intraday execution automation

**Decision:** The system is analysis-only. All orders are placed manually at the broker.

**Why:** NSE algo trading requires SEBI registration for strategies beyond basic order routing. The skills produce signals + position sizes; human executes at Zerodha/Upstox/Groww manually. This avoids regulatory complexity and preserves discretionary override capability.

---

---

## D16 — Dark terminal UI with saffron (#e8841a) accent

**Decision:** All dashboards and HTML reports use `#0b0f17` dark background with `#e8841a` (saffron orange) as the primary accent color.

**Why:** Trading dashboards are viewed pre-market (7–9 AM) and post-market — dark themes reduce eye strain in low-light environments. Saffron was chosen as the India-specific differentiator: it's the national color, visually distinct from the default blue terminal aesthetic, and makes the India build immediately recognizable vs. the US version.

---

## D17 — Edge Pipeline: rule-based scoring, no LLM API

**Decision:** `review_edge.py` uses a deterministic 5-criterion scoring rubric, not LLM calls to Claude/GPT.

**Why:** The pipeline runs locally on a schedule without guaranteed internet connectivity. LLM-scored hypothesis evaluation adds latency, cost, and non-reproducibility (same input → different scores across calls). The 5 criteria (testability, edge strength, sample size, implementation, risk clarity) cover the key dimensions of a tradeable hypothesis and produce stable, auditable scores.

---

## D18 — Momentum Burst hold window: 7 days (not 3)

**Decision:** Momentum burst candidates are valid for up to 7 calendar days after the burst date.

**Why:** The Stockbee momentum burst strategy specifies a 3–7 day drift window. The screener uses lookback_days (default 3) to find *recent* bursts, but the hold_days_remaining field shows how much time is left on the 7-day clock. NSE slightly under-reacts vs. US markets (less algorithmic participation), so the drift can persist longer. Extending to 7 gives the edge more room to play out.

---

*Document updated: 2026-07-04*
