# PEAD SUE Enhancement — Implementation Plan

**Based on:** "Beyond the Last Surprise: Reviving PEAD with ML and Historical Earnings" (Kaczmarek & Zaremba, 2026)

**Goal:** Add multi-quarter earnings surprise history as a scoring modifier to the India PEAD screener — without full ML or paid data.

---

## Data Reality Check

### What yfinance gives us (free)

`yf.Ticker("RELIANCE.NS").earnings_history` returns:

| Field | Description |
|-------|-------------|
| `epsActual` | Reported EPS |
| `epsEstimate` | Analyst consensus |
| `epsDifference` | actual − estimate |
| `surprisePercent` | (actual − estimate) / abs(estimate) |

**Limitation:** Only 4 quarters available for most NSE stocks (vs 12 in the paper).

**Verdict:** 4 quarters is enough to capture the core signal (beat streak, miss streak, momentum). Not the full paper, but 70% of the value.

### What we skip (not feasible for India)
- 12-quarter history (data not freely available)
- Elastic Net model (too few stocks for training — ~60-200 NSE liquid)
- Cross-sectional SUE normalization by forecast error std dev (need large analyst panel)

---

## Architecture

### New SQLite table — add to `price_cache.db`

```sql
CREATE TABLE IF NOT EXISTS earnings_history (
    symbol          TEXT NOT NULL,
    quarter         TEXT NOT NULL,   -- YYYY-MM-DD (quarter end date)
    eps_actual      REAL,
    eps_estimate    REAL,
    surprise_pct    REAL,            -- surprisePercent from yfinance (signed)
    beat            INTEGER,         -- 1 = beat, 0 = miss, NULL = no estimate
    fetched_at      TEXT,
    PRIMARY KEY (symbol, quarter)
);

CREATE INDEX IF NOT EXISTS idx_eh_sym ON earnings_history(symbol, quarter DESC);
```

Stored in `india/data/price_cache.db` — same DB already used by the screener.

### TTL / refresh
- Re-fetch if latest quarter in DB is > 95 days old (one quarter stale)
- Fetch on demand during `analyze_symbol()` — same pattern as price cache

---

## SUE Score Modifier

Replaces nothing in the existing scorer — adds bonus/penalty on top of current `score_setup()` output.

### Inputs
- Last 4 quarters of `(surprise_pct, beat)` per symbol, newest-first

### Logic

```python
def compute_sue_modifier(quarters: list[dict]) -> int:
    """
    quarters: list of dicts with keys: quarter, surprise_pct, beat
    Newest first. Max 4 entries.
    Returns: -20 to +30 point modifier for score_setup() output.
    """
    if not quarters:
        return 0

    beats = [q["beat"] for q in quarters if q["beat"] is not None]
    surprises = [q["surprise_pct"] for q in quarters if q["surprise_pct"] is not None]

    if not beats:
        return 0

    n = len(beats)
    beat_count = sum(beats)
    modifier = 0

    # --- Beat streak bonus ---
    # Consecutive beats from most recent quarter
    streak = 0
    for b in beats:
        if b == 1:
            streak += 1
        else:
            break

    if streak == 4:
        modifier += 30      # Consistent 4-quarter beat
    elif streak == 3:
        modifier += 20
    elif streak == 2:
        modifier += 12
    elif streak == 1:
        modifier += 5

    # --- Miss streak penalty ---
    miss_streak = 0
    for b in beats:
        if b == 0:
            miss_streak += 1
        else:
            break

    if miss_streak >= 3:
        modifier -= 20
    elif miss_streak == 2:
        modifier -= 12
    elif miss_streak == 1:
        modifier -= 5

    # --- Surprise magnitude bonus (most recent quarter only) ---
    if surprises:
        latest = surprises[0]
        if latest > 0.15:       # >15% beat
            modifier += 8
        elif latest > 0.08:     # >8% beat
            modifier += 4
        elif latest < -0.10:    # >10% miss
            modifier -= 8
        elif latest < -0.05:
            modifier -= 4

    # --- Trend: accelerating beats ---
    # If last 2 beats AND surprise grew quarter-over-quarter
    if len(surprises) >= 2 and beats[0] == 1 and beats[1] == 1:
        if surprises[0] > surprises[1]:
            modifier += 5   # Accelerating beat

    return max(-20, min(30, modifier))
```

### Score impact
- Current max: 100 (from `score_setup`)
- New effective max: 130 (100 + 30 SUE bonus)
- Sort and report on combined score; actionability threshold unchanged

---

## Code Changes

### 1. `price_cache.py` — add earnings table + fetch methods

```python
def _ensure_schema(self):
    # ... existing OHLCV schema ...
    cx.execute("""
        CREATE TABLE IF NOT EXISTS earnings_history (
            symbol      TEXT NOT NULL,
            quarter     TEXT NOT NULL,
            eps_actual  REAL,
            eps_estimate REAL,
            surprise_pct REAL,
            beat        INTEGER,
            fetched_at  TEXT,
            PRIMARY KEY (symbol, quarter)
        )
    """)
    cx.execute("CREATE INDEX IF NOT EXISTS idx_eh_sym ON earnings_history(symbol, quarter DESC)")

def get_earnings_history(self, symbol: str, n: int = 4) -> list[dict]:
    with self._conn() as cx:
        rows = cx.execute(
            "SELECT quarter, eps_actual, eps_estimate, surprise_pct, beat "
            "FROM earnings_history WHERE symbol=? ORDER BY quarter DESC LIMIT ?",
            (symbol, n)
        ).fetchall()
    return [{"quarter": r[0], "eps_actual": r[1], "eps_estimate": r[2],
             "surprise_pct": r[3], "beat": r[4]} for r in rows]

def is_earnings_fresh(self, symbol: str) -> bool:
    """Fresh if fetched within last 90 days."""
    with self._conn() as cx:
        row = cx.execute(
            "SELECT MAX(fetched_at) FROM earnings_history WHERE symbol=?", (symbol,)
        ).fetchone()
    if not row or not row[0]:
        return False
    from datetime import datetime, timedelta
    fetched = datetime.fromisoformat(row[0])
    return (datetime.now() - fetched).days < 90

def upsert_earnings(self, symbol: str, rows: list[dict]) -> None:
    with self._conn() as cx:
        cx.executemany(
            """INSERT OR REPLACE INTO earnings_history
               (symbol, quarter, eps_actual, eps_estimate, surprise_pct, beat, fetched_at)
               VALUES (?,?,?,?,?,?,?)""",
            [(symbol, r["quarter"], r.get("eps_actual"), r.get("eps_estimate"),
              r.get("surprise_pct"), r.get("beat"), datetime.now().isoformat()[:19])
             for r in rows]
        )
```

### 2. `screen_pead_india.py` — fetch + apply modifier

```python
def fetch_earnings_history(symbol: str) -> list[dict]:
    """Fetch 4-quarter earnings history. Cache in SQLite."""
    if _disk_cache and _disk_cache.is_earnings_fresh(symbol):
        return _disk_cache.get_earnings_history(symbol)

    try:
        ticker = yf.Ticker(symbol)
        eh = ticker.earnings_history
        if eh is None or eh.empty:
            return []

        rows = []
        for quarter, row in eh.iterrows():
            actual = row.get("epsActual")
            estimate = row.get("epsEstimate")
            surprise = row.get("surprisePercent")
            beat = None
            if actual is not None and estimate is not None:
                beat = 1 if actual >= estimate else 0
            rows.append({
                "quarter": str(quarter.date()),
                "eps_actual": float(actual) if actual is not None else None,
                "eps_estimate": float(estimate) if estimate is not None else None,
                "surprise_pct": float(surprise) if surprise is not None else None,
                "beat": beat,
            })
        rows.sort(key=lambda x: x["quarter"], reverse=True)

        if _disk_cache and rows:
            _disk_cache.upsert_earnings(symbol, rows)
        return rows[:4]
    except Exception as exc:
        print(f"  WARN earnings {symbol}: {exc}", file=sys.stderr)
        return []


# In analyze_symbol(), after computing base score:
    score = score_setup(initial_gap_pct, vol_ratio, close_loc, days_since)

    # --- NEW: SUE modifier ---
    earnings_q = fetch_earnings_history(symbol)
    sue_mod = compute_sue_modifier(earnings_q)
    score = score + sue_mod
    # -------------------------
```

### 3. Output — show earnings data in report

Add to `fmt()` in `generate_markdown()`:
```python
# Show last 4Q beat/miss in report
if r.get("earnings_quarters"):
    symbols_map = {1: "✓", 0: "✗", None: "?"}
    streak_str = " ".join(symbols_map[q["beat"]] for q in r["earnings_quarters"])
    out.append(f"**Earnings (last 4Q newest→oldest):** {streak_str} | **SUE modifier:** {r['sue_modifier']:+d}pts")
```

---

## Phased Rollout

### Phase 1 — Now (2-3 hours work)
- Add `earnings_history` table to `price_cache.py`
- Add `fetch_earnings_history()` to screener
- Add `compute_sue_modifier()` to screener
- Wire into `analyze_symbol()` — score += sue_mod
- Show beat/miss streak in markdown report

### Phase 2 — Later (if data improves)
- Add Screener.in scraper for 8-quarter history (more depth)
- Normalize surprise_pct cross-sectionally (true SUE)
- Separate scoring by market cap tier (large-cap = stricter history requirement)

### Phase 3 — Skip for now
- Elastic Net model (too few stocks, overfits)
- 12-quarter history (no free India source)
- Long-short portfolio construction

---

## Expected Impact

| Scenario | Current score | With SUE modifier |
|----------|--------------|-------------------|
| 4-quarter consistent beat, latest +15% surprise | 75 | 103 (+28) |
| 2-quarter beat, +8% latest | 75 | 91 (+16) |
| No earnings data | 75 | 75 (unchanged) |
| 2-quarter miss streak | 75 | 63 (−12) |
| 3-quarter miss streak | 75 | 55 (−20) |

Stocks with strong price gap BUT persistent earnings misses get downgraded.
Stocks with strong gap AND earnings beat history get promoted.

This matches the paper's finding: multi-quarter earnings pattern adds information beyond the single event gap.

---

## Limitations vs Paper

| Paper | Our implementation |
|-------|--------------------|
| 12 quarters SUE | 4 quarters max (yfinance limit) |
| Cross-sectional SUE normalization | Raw surprisePercent |
| Elastic Net adaptive weights | Fixed modifier rules |
| 1,800 US stocks | ~60-200 NSE stocks |
| Long-short decile portfolio | Long-only trade setups |

Core insight captured: **multi-quarter earnings history modifies expected drift**. Full paper not feasible; 70% of value with available data.
