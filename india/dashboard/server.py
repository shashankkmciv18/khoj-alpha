#!/usr/bin/env python3
"""India Trading Dashboard — FastAPI server."""

import json
import sqlite3
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Optional

try:
    import uvicorn
    from fastapi import FastAPI
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
    from pydantic import BaseModel
except ImportError:
    print("ERROR: Missing dependencies. Run: pip install fastapi uvicorn")
    sys.exit(1)


# ── Paths ──────────────────────────────────────────────────────────────────
BASE = Path(__file__).parent.parent
VCP_SCRIPT     = BASE / "skills/vcp-screener/scripts/screen_vcp_india.py"
BREADTH_SCRIPT = BASE / "skills/market-breadth-analyzer/scripts/analyze_breadth_india.py"
REGIME_SCRIPT  = BASE / "skills/macro-regime-detector/scripts/detect_regime_india.py"
FTD_SCRIPT     = BASE / "skills/ftd-detector/scripts/ftd_detector_india.py"
PEAD_SCRIPT    = BASE / "skills/pead-screener/scripts/screen_pead_india.py"
EP_SCRIPT      = BASE / "skills/episodic-pivot-analyzer/scripts/screen_ep_india.py"
MB_SCRIPT      = BASE / "skills/momentum-burst-screener/scripts/screen_momentum_burst.py"
DASHBOARD_DIR  = Path(__file__).parent
TMP_DIR        = Path("/tmp/india_dashboard")
TMP_DIR.mkdir(exist_ok=True)
DATA_DIR       = BASE / "data"
DATA_DIR.mkdir(exist_ok=True)
DB_PATH        = DATA_DIR / "india_trading.db"


# ── Database ────────────────────────────────────────────────────────────────
def _init_db() -> None:
    con = sqlite3.connect(DB_PATH)
    con.executescript("""
        CREATE TABLE IF NOT EXISTS scans (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            ts             TEXT    NOT NULL,
            account_size   REAL,
            risk_pct       REAL,
            universe_size  INTEGER,
            overall_gate   TEXT,
            regime         TEXT,
            regime_gate    TEXT,
            breadth_score  INTEGER,
            breadth_gate   TEXT,
            ftd_gate       TEXT,
            vcp_total      INTEGER DEFAULT 0,
            vcp_actionable INTEGER DEFAULT 0,
            pead_count     INTEGER DEFAULT 0,
            ep_count       INTEGER DEFAULT 0,
            mb_count       INTEGER DEFAULT 0,
            raw_json       TEXT    NOT NULL
        );
        CREATE TABLE IF NOT EXISTS vcp_daily (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            scan_id         INTEGER REFERENCES scans(id) ON DELETE CASCADE,
            ts              TEXT,
            symbol          TEXT,
            price           REAL,
            pivot           REAL,
            stop            REAL,
            score           REAL,
            execution_state TEXT,
            rs_rank         INTEGER,
            contractions    INTEGER,
            dry_up_ratio    REAL,
            risk_pct        REAL,
            entry_ready     INTEGER
        );
        CREATE INDEX IF NOT EXISTS idx_scans_ts       ON scans(ts DESC);
        CREATE INDEX IF NOT EXISTS idx_vcp_symbol     ON vcp_daily(symbol);
        CREATE INDEX IF NOT EXISTS idx_vcp_scan       ON vcp_daily(scan_id);

        CREATE TABLE IF NOT EXISTS trades (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol          TEXT NOT NULL,
            strategy        TEXT DEFAULT 'VCP',
            status          TEXT DEFAULT 'IDEA',
            thesis          TEXT,
            scan_id         INTEGER REFERENCES scans(id),
            pivot_price     REAL,
            stop_price      REAL,
            target_price    REAL,
            risk_pct        REAL,
            score           REAL,
            execution_state TEXT,
            rs_rank         INTEGER,
            entry_price     REAL,
            entry_date      TEXT,
            shares          INTEGER,
            exit_price      REAL,
            exit_date       TEXT,
            exit_reason     TEXT,
            pnl             REAL,
            pnl_pct         REAL,
            pnl_r           REAL,
            notes           TEXT DEFAULT '[]',
            created_at      TEXT NOT NULL,
            updated_at      TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_trades_symbol ON trades(symbol);
        CREATE INDEX IF NOT EXISTS idx_trades_status ON trades(status);
    """)
    con.commit()
    con.close()


def _save_scan(state: dict, account_size: float, risk_pct: float, universe_size: int) -> None:
    ts      = state.get("last_run") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    regime  = state.get("regime") or {}
    breadth = state.get("breadth") or {}
    ftd     = state.get("ftd") or {}
    vcp     = state.get("vcp") or {}
    pead    = state.get("pead") or {}
    ep      = state.get("episodic_pivot") or {}
    mb      = state.get("momentum_burst") or {}

    vcp_results    = vcp.get("results", vcp.get("candidates", []))
    pead_cands     = pead.get("candidates", pead.get("results", []))
    ep_cands       = ep.get("candidates",  ep.get("results", []))
    mb_cands       = mb.get("candidates",  mb.get("results", []))
    vcp_actionable = sum(1 for r in vcp_results if r.get("entry_ready"))

    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("""
        INSERT INTO scans
            (ts, account_size, risk_pct, universe_size, overall_gate,
             regime, regime_gate, breadth_score, breadth_gate, ftd_gate,
             vcp_total, vcp_actionable, pead_count, ep_count, mb_count, raw_json)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (
        ts, account_size, risk_pct, universe_size,
        state.get("overall_gate"),
        regime.get("regime"),
        regime.get("screening_gate"),
        breadth.get("composite_score"),
        breadth.get("regime_gate"),
        ftd.get("ftd_gate") if ftd else None,
        len(vcp_results), vcp_actionable,
        len(pead_cands), len(ep_cands), len(mb_cands),
        json.dumps(state),
    ))
    scan_id = cur.lastrowid

    for r in vcp_results:
        pp  = r.get("pivot_proximity") or {}
        vp  = r.get("vcp_pattern") or {}
        vol = r.get("volume_pattern") or {}
        rs  = r.get("relative_strength") or {}
        cur.execute("""
            INSERT INTO vcp_daily
                (scan_id, ts, symbol, price, pivot, stop, score,
                 execution_state, rs_rank, contractions, dry_up_ratio, risk_pct, entry_ready)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            scan_id, ts,
            r.get("symbol", "").replace(".NS", ""),
            r.get("price"),
            vp.get("pivot_price") or pp.get("pivot_price"),
            pp.get("stop_loss_price"),
            r.get("composite_score"),
            r.get("execution_state"),
            rs.get("rs_rank_estimate"),
            vp.get("num_contractions"),
            vol.get("dry_up_ratio"),
            pp.get("risk_pct"),
            1 if r.get("entry_ready") else 0,
        ))

    con.commit()
    con.close()
    return scan_id


def _extract_candidates(strategy: str, results: list) -> list[dict]:
    """Normalize raw scan results into a common shape for trade registration."""
    out = []
    for r in results:
        score = r.get("composite_score") or r.get("score") or 0
        if score < 50:
            continue

        sym = r.get("symbol", "").replace(".NS", "")

        if strategy == "VCP":
            state = r.get("execution_state", "")
            if state not in ("Pre-breakout", "Breakout", "Early-post-breakout"):
                continue
            pp    = r.get("pivot_proximity") or {}
            vp    = r.get("vcp_pattern") or {}
            rs    = r.get("relative_strength") or {}
            pivot = vp.get("pivot_price") or pp.get("pivot_price")
            stop  = pp.get("stop_loss_price")
            risk  = pp.get("risk_pct")
            rs_rank = rs.get("rs_rank_estimate")
            thesis = (
                f"Score {score}/100 · {state} · "
                f"{vp.get('num_contractions',0)} contractions · "
                f"Dry-up {r.get('volume_pattern',{}).get('dry_up_ratio','?')}x"
            )

        elif strategy == "PEAD":
            phase = r.get("phase", "")
            pivot = r.get("event_high") or r.get("current_price")
            stop  = r.get("stop_price")
            risk  = r.get("risk_pct")
            rs_rank = None
            sue_mod = r.get("sue_modifier", 0)
            interp  = r.get("earnings_interpretation", "")
            thesis = (
                f"Score {score}/100 · {phase} · "
                f"Gap {r.get('initial_gap_pct',0):.1f}% · "
                f"Vol {r.get('volume_ratio',0):.1f}x · "
                f"SUE {sue_mod:+d}"
                + (f" | {interp}" if interp else "")
            )
            state = phase

        elif strategy == "EP":
            action = r.get("action", "")
            pivot  = r.get("ep_day_high") or r.get("current_price")
            stop   = r.get("stop_price")
            risk   = r.get("risk_pct")
            rs_rank = None
            thesis = (
                f"Score {score}/100 · {action} · "
                f"Gap {r.get('day_gain_pct',0):.1f}% · "
                f"Vol {r.get('volume_ratio',0):.1f}x · "
                f"Grade {r.get('grade','?')}"
            )
            state = action

        elif strategy == "MB":
            rating = r.get("rating", "")
            pivot  = r.get("current_price")
            stop   = r.get("stop_price")
            risk   = r.get("risk_pct")
            rs_rank = None
            thesis = (
                f"Score {score}/100 · {rating} · "
                f"Burst {r.get('day_gain_pct',0):.1f}% · "
                f"Vol {r.get('volume_ratio',0):.1f}x · "
                f"{r.get('trigger_type','')}"
            )
            state = rating

        else:
            continue

        target = round(pivot * 1.20, 1) if pivot else None
        out.append({
            "symbol":   sym,
            "strategy": strategy,
            "score":    score,
            "state":    state,
            "pivot":    pivot,
            "stop":     stop,
            "target":   target,
            "risk":     risk,
            "rs_rank":  rs_rank,
            "thesis":   thesis,
        })
    return out


def _auto_register_ideas(scan_results: dict, scan_id: int) -> int:
    """Create IDEA trades for all strategies, score >= 50, not already open."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    vcp  = scan_results.get("vcp")  or {}
    pead = scan_results.get("pead") or {}
    ep   = scan_results.get("ep")   or {}
    mb   = scan_results.get("mb")   or {}

    candidates = []
    candidates += _extract_candidates("VCP",  vcp.get("results",  vcp.get("candidates",  [])))
    candidates += _extract_candidates("PEAD", pead.get("results", pead.get("candidates", [])))
    candidates += _extract_candidates("EP",   ep.get("results",   ep.get("candidates",   [])))
    candidates += _extract_candidates("MB",   mb.get("results",   mb.get("candidates",   [])))

    if not candidates:
        return 0

    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    new_count = 0
    for c in candidates:
        existing = cur.execute(
            "SELECT id FROM trades WHERE symbol=? AND strategy=? AND status IN ('IDEA','ENTRY_READY','ACTIVE')",
            (c["symbol"], c["strategy"])
        ).fetchone()
        if existing:
            continue
        cur.execute("""
            INSERT INTO trades
                (symbol, strategy, status, thesis, scan_id,
                 pivot_price, stop_price, target_price, risk_pct,
                 score, execution_state, rs_rank, notes, created_at, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            c["symbol"], c["strategy"], "IDEA", c["thesis"], scan_id,
            c["pivot"], c["stop"], c["target"], c["risk"],
            c["score"], c["state"], c["rs_rank"],
            json.dumps([{"ts": now, "text": f"Auto-registered from scan #{scan_id}"}]),
            now, now,
        ))
        new_count += 1
    con.commit()
    con.close()
    return new_count


def _db_trade(row) -> dict:
    d = dict(row)
    d["notes"] = json.loads(d.get("notes") or "[]")
    return d


def _trade_report() -> dict:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    closed = con.execute(
        "SELECT * FROM trades WHERE status='CLOSED' ORDER BY exit_date DESC"
    ).fetchall()
    con.close()
    trades = [_db_trade(r) for r in closed]
    if not trades:
        return {"total": 0, "wins": 0, "losses": 0, "win_rate": 0,
                "avg_pnl_pct": 0, "avg_r": 0, "expectancy_r": 0,
                "total_pnl": 0, "trades": []}
    wins   = [t for t in trades if (t.get("pnl") or 0) > 0]
    losses = [t for t in trades if (t.get("pnl") or 0) <= 0]
    win_rate   = len(wins) / len(trades) * 100
    avg_win_r  = sum(t.get("pnl_r") or 0 for t in wins)   / max(len(wins), 1)
    avg_loss_r = sum(t.get("pnl_r") or 0 for t in losses) / max(len(losses), 1)
    expectancy = (win_rate/100 * avg_win_r) + ((1 - win_rate/100) * avg_loss_r)
    return {
        "total":       len(trades),
        "wins":        len(wins),
        "losses":      len(losses),
        "win_rate":    round(win_rate, 1),
        "avg_pnl_pct": round(sum(t.get("pnl_pct") or 0 for t in trades) / len(trades), 2),
        "avg_r":       round(sum(t.get("pnl_r") or 0 for t in trades) / len(trades), 2),
        "expectancy_r": round(expectancy, 2),
        "total_pnl":   round(sum(t.get("pnl") or 0 for t in trades), 0),
        "trades":      trades,
    }


# ── Global state ───────────────────────────────────────────────────────────
_lock = threading.Lock()
_state: dict = {
    "last_run": None,
    "regime": None,
    "breadth": None,
    "ftd": None,
    "vcp": None,
    "pead": None,
    "episodic_pivot": None,
    "momentum_burst": None,
    "overall_gate": None,
    "running": False,
}
_logs: str = ""

# ── App ────────────────────────────────────────────────────────────────────
_init_db()

# Pre-load last scan into memory so dashboard isn't blank on restart
def _load_last_scan() -> None:
    try:
        con = sqlite3.connect(DB_PATH)
        row = con.execute("SELECT raw_json FROM scans ORDER BY ts DESC LIMIT 1").fetchone()
        con.close()
        if row:
            saved = json.loads(row[0])
            with _lock:
                for k in ("last_run","regime","breadth","ftd","vcp","pead",
                          "episodic_pivot","momentum_burst","overall_gate"):
                    if k in saved:
                        _state[k] = saved[k]
    except Exception:
        pass

_load_last_scan()
app = FastAPI(title="India Trading Dashboard")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)



# ── Helpers ────────────────────────────────────────────────────────────────
def _latest_json(prefix: str) -> Optional[dict]:
    files = sorted(TMP_DIR.glob(f"{prefix}_*.json"), reverse=True)
    if not files:
        return None
    try:
        return json.loads(files[0].read_text())
    except Exception:
        return None


def _derive_gate(regime: Optional[dict], breadth: Optional[dict], ftd: Optional[dict]) -> str:
    rg = (regime or {}).get("screening_gate", "GO")
    bg = (breadth or {}).get("regime_gate", "GO")
    fg = (ftd or {}).get("ftd_gate", "GO")
    gates = [rg, bg, fg]
    if "HOLD" in gates:
        return "HOLD"
    if "CAUTION" in gates:
        return "CAUTION"
    return "GO"


def _run_script(script: Path, args: list[str]) -> tuple[str, str]:
    result = subprocess.run(
        [sys.executable, str(script)] + args,
        capture_output=True,
        text=True,
        cwd=str(script.parent),
    )
    return result.stdout, result.stderr


def _scan_worker(account_size: float, risk_pct: float, universe_size: int) -> None:
    global _logs
    logs: list[str] = []

    try:
        out_dir = str(TMP_DIR)

        logs.append("=== REGIME DETECTOR ===")
        stdout, stderr = _run_script(REGIME_SCRIPT, ["--output-dir", out_dir])
        logs.append(stdout)
        if stderr:
            logs.append(f"STDERR: {stderr}")

        logs.append("\n=== BREADTH ANALYZER ===")
        stdout, stderr = _run_script(BREADTH_SCRIPT, ["--output-dir", out_dir])
        logs.append(stdout)
        if stderr:
            logs.append(f"STDERR: {stderr}")

        logs.append("\n=== FTD DETECTOR ===")
        stdout, stderr = _run_script(FTD_SCRIPT, ["--output-dir", out_dir])
        logs.append(stdout)
        if stderr:
            logs.append(f"STDERR: {stderr}")

        logs.append("\n=== VCP SCREENER ===")
        stdout, stderr = _run_script(
            VCP_SCRIPT,
            [
                "--max-candidates", str(universe_size * 4),
                "--top", str(universe_size),
                "--account-size", str(int(account_size)),
                "--risk-pct", str(risk_pct),
                "--output-dir", out_dir,
            ],
        )
        logs.append(stdout)
        if stderr:
            logs.append(f"STDERR: {stderr}")

        logs.append("\n=== PEAD SCREENER ===")
        stdout, stderr = _run_script(PEAD_SCRIPT, ["--output-dir", out_dir])
        logs.append(stdout)
        if stderr:
            logs.append(f"STDERR: {stderr}")

        logs.append("\n=== EPISODIC PIVOT SCREENER ===")
        stdout, stderr = _run_script(EP_SCRIPT, ["--output-dir", out_dir])
        logs.append(stdout)
        if stderr:
            logs.append(f"STDERR: {stderr}")

        logs.append("\n=== MOMENTUM BURST SCREENER ===")
        stdout, stderr = _run_script(MB_SCRIPT, ["--output-dir", out_dir])
        logs.append(stdout)
        if stderr:
            logs.append(f"STDERR: {stderr}")

        regime = _latest_json("regime_india")
        breadth = _latest_json("breadth_india")
        ftd = _latest_json("ftd_india")
        vcp = _latest_json("vcp_india")
        pead = _latest_json("pead_india")
        ep = _latest_json("ep_india")
        mb = _latest_json("momentum_burst_india")
        gate = _derive_gate(regime, breadth, ftd)

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with _lock:
            _state["last_run"]       = now
            _state["regime"]         = regime
            _state["breadth"]        = breadth
            _state["ftd"]            = ftd
            _state["vcp"]            = vcp
            _state["pead"]           = pead
            _state["episodic_pivot"] = ep
            _state["momentum_burst"] = mb
            _state["overall_gate"]   = gate
            _state["running"]        = False
            snapshot = dict(_state)

        try:
            scan_id = _save_scan(snapshot, account_size, risk_pct, universe_size)
            n_new = _auto_register_ideas(
                {"vcp": vcp, "pead": pead, "ep": ep, "mb": mb}, scan_id
            )
            if n_new:
                logs.append(f"\nAuto-registered {n_new} new trade idea(s) from scan.")
        except Exception as db_exc:
            logs.append(f"\nDB save error: {db_exc}")

    except Exception as exc:
        logs.append(f"\nERROR: {exc}")
        with _lock:
            _state["running"] = False

    _logs = "\n".join(logs)


# ── Routes ─────────────────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
async def index():
    html_file = DASHBOARD_DIR / "index.html"
    if html_file.exists():
        return HTMLResponse(html_file.read_text())
    return HTMLResponse("<h1>Dashboard not found — ensure index.html is in dashboard/</h1>")


@app.get("/api/status")
async def status():
    with _lock:
        return dict(_state)


class ScanRequest(BaseModel):
    account_size: float = 500000
    risk_pct: float = 2.0
    universe_size: int = 100


@app.post("/api/scan")
async def scan(req: ScanRequest):
    with _lock:
        if _state["running"]:
            return {"status": "already_running"}
        _state["running"] = True

    t = threading.Thread(
        target=_scan_worker,
        args=(req.account_size, req.risk_pct, req.universe_size),
        daemon=True,
    )
    t.start()
    return {"status": "started"}


@app.get("/api/logs", response_class=PlainTextResponse)
async def logs():
    return _logs or "No scan run yet."


@app.get("/api/history")
async def history(limit: int = 60):
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    rows = con.execute("""
        SELECT id, ts, overall_gate, regime, regime_gate,
               breadth_score, breadth_gate, ftd_gate,
               vcp_total, vcp_actionable, pead_count, ep_count, mb_count,
               account_size, risk_pct
        FROM scans ORDER BY ts DESC LIMIT ?
    """, (limit,)).fetchall()
    con.close()
    return [dict(r) for r in rows]


@app.get("/api/history/{scan_id}")
async def history_detail(scan_id: int):
    con = sqlite3.connect(DB_PATH)
    row = con.execute("SELECT raw_json FROM scans WHERE id=?", (scan_id,)).fetchone()
    con.close()
    if not row:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Scan not found")
    return json.loads(row[0])


@app.get("/api/history/{scan_id}/vcp")
async def history_vcp(scan_id: int):
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        "SELECT * FROM vcp_daily WHERE scan_id=? ORDER BY score DESC", (scan_id,)
    ).fetchall()
    con.close()
    return [dict(r) for r in rows]


# ── Trade lifecycle routes ──────────────────────────────────────────────────
from fastapi import HTTPException

@app.get("/api/trades")
async def list_trades(status: Optional[str] = None):
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    if status:
        rows = con.execute(
            "SELECT * FROM trades WHERE status=? ORDER BY updated_at DESC", (status,)
        ).fetchall()
    else:
        rows = con.execute(
            "SELECT * FROM trades ORDER BY updated_at DESC"
        ).fetchall()
    con.close()
    return [_db_trade(r) for r in rows]


@app.get("/api/trades/report")
async def trade_report():
    return _trade_report()


@app.get("/api/avwap")
async def avwap_scan():
    """Anchored-VWAP levels for the latest VCP scan universe. Pure calc on
    cached OHLCV — how far each stock is (%) from FY/YTD/52w AVWAP anchors."""
    import avwap as avwap_mod
    from price_cache import PriceCache
    with _lock:
        vcp = _state.get("vcp") or {}
    results = vcp.get("results") or vcp.get("candidates") or []
    pc = PriceCache()
    out = []
    for r in results:
        sym = r.get("symbol")
        if not sym:
            continue
        cache_sym = r.get("symbol_ns") or (sym if sym.endswith(".NS") else sym + ".NS")
        bars = pc.get_history(cache_sym, days=300)
        if not bars:
            continue
        price = r.get("price") or bars[0]["close"]
        lv = avwap_mod.avwap_levels(bars, current_price=price)
        if not lv:
            continue
        out.append({
            "symbol": sym.replace(".NS", ""),
            "price": price,
            "score": r.get("composite_score"),
            "state": r.get("execution_state"),
            "levels": lv,
        })
    return out


@app.get("/api/plan")
async def trade_plan(account_size: float = 500000, risk_pct: float = 2.0):
    """Breakout trade plans from the latest VCP scan + open positions, with
    portfolio-heat accounting. Pure calculation (no broker)."""
    import trade_planner
    with _lock:
        vcp = _state.get("vcp") or {}
    results = vcp.get("results") or vcp.get("candidates") or []
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    opens = [dict(r) for r in con.execute(
        "SELECT symbol, entry_price, stop_price, shares FROM trades WHERE status='ACTIVE'"
    ).fetchall()]
    con.close()
    return trade_planner.plan_trades(
        results, account_size=account_size, open_positions=opens, base_risk_pct=risk_pct
    )


@app.get("/api/trades/{trade_id}")
async def get_trade(trade_id: int):
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    row = con.execute("SELECT * FROM trades WHERE id=?", (trade_id,)).fetchone()
    con.close()
    if not row:
        raise HTTPException(status_code=404, detail="Trade not found")
    return _db_trade(row)


class TradeCreate(BaseModel):
    symbol: str
    strategy: str = "VCP"
    thesis: str = ""
    pivot_price: Optional[float] = None
    stop_price: Optional[float] = None
    target_price: Optional[float] = None

@app.post("/api/trades")
async def create_trade(req: TradeCreate):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("""
        INSERT INTO trades (symbol, strategy, status, thesis,
            pivot_price, stop_price, target_price, notes, created_at, updated_at)
        VALUES (?,?,?,?,?,?,?,?,?,?)
    """, (req.symbol.upper(), req.strategy, "IDEA", req.thesis,
          req.pivot_price, req.stop_price, req.target_price,
          json.dumps([{"ts": now, "text": "Manually created"}]), now, now))
    trade_id = cur.lastrowid
    con.commit()
    con.close()
    return {"id": trade_id, "status": "IDEA"}


class StatusUpdate(BaseModel):
    status: str
    note: Optional[str] = None

VALID_TRANSITIONS = {
    "IDEA":        ["ENTRY_READY", "CANCELLED"],
    "ENTRY_READY": ["IDEA", "ACTIVE", "CANCELLED"],
    "ACTIVE":      ["CLOSED", "CANCELLED"],
    "CLOSED":      [],
    "CANCELLED":   ["IDEA"],
}

@app.patch("/api/trades/{trade_id}/status")
async def update_status(trade_id: int, req: StatusUpdate):
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    row = con.execute("SELECT * FROM trades WHERE id=?", (trade_id,)).fetchone()
    if not row:
        con.close()
        raise HTTPException(status_code=404, detail="Trade not found")
    trade = _db_trade(row)
    allowed = VALID_TRANSITIONS.get(trade["status"], [])
    if req.status not in allowed:
        con.close()
        raise HTTPException(status_code=400, detail=f"Cannot transition {trade['status']} → {req.status}")
    now   = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    notes = trade["notes"]
    notes.append({"ts": now, "text": req.note or f"Status → {req.status}"})
    con.execute(
        "UPDATE trades SET status=?, notes=?, updated_at=? WHERE id=?",
        (req.status, json.dumps(notes), now, trade_id)
    )
    con.commit()
    con.close()
    return {"id": trade_id, "status": req.status}


class EntryUpdate(BaseModel):
    entry_price: float
    shares: int
    note: Optional[str] = None

@app.patch("/api/trades/{trade_id}/entry")
async def set_entry(trade_id: int, req: EntryUpdate):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    row = con.execute("SELECT * FROM trades WHERE id=?", (trade_id,)).fetchone()
    if not row:
        con.close()
        raise HTTPException(status_code=404, detail="Trade not found")
    trade = _db_trade(row)
    notes = trade["notes"]
    notes.append({"ts": now, "text": req.note or f"Entered {req.shares} shares @ ₹{req.entry_price}"})
    con.execute("""
        UPDATE trades SET status='ACTIVE', entry_price=?, entry_date=?, shares=?,
               notes=?, updated_at=? WHERE id=?
    """, (req.entry_price, now[:10], req.shares, json.dumps(notes), now, trade_id))
    con.commit()
    con.close()
    return {"id": trade_id, "status": "ACTIVE"}


class ExitUpdate(BaseModel):
    exit_price: float
    exit_reason: str = "MANUAL"
    note: Optional[str] = None

@app.patch("/api/trades/{trade_id}/exit")
async def set_exit(trade_id: int, req: ExitUpdate):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    row = con.execute("SELECT * FROM trades WHERE id=?", (trade_id,)).fetchone()
    if not row:
        con.close()
        raise HTTPException(status_code=404, detail="Trade not found")
    trade = _db_trade(row)
    entry  = trade.get("entry_price") or req.exit_price
    shares = trade.get("shares") or 1
    stop   = trade.get("stop_price") or entry * 0.92
    pnl     = (req.exit_price - entry) * shares
    pnl_pct = (req.exit_price - entry) / entry * 100
    risk_per_share = entry - stop
    pnl_r   = (req.exit_price - entry) / risk_per_share if risk_per_share > 0 else 0
    notes = trade["notes"]
    notes.append({"ts": now, "text": req.note or f"Exited @ ₹{req.exit_price} ({req.exit_reason}) | P&L ₹{pnl:+.0f} ({pnl_pct:+.1f}%) | {pnl_r:+.2f}R"})
    con.execute("""
        UPDATE trades SET status='CLOSED', exit_price=?, exit_date=?, exit_reason=?,
               pnl=?, pnl_pct=?, pnl_r=?, notes=?, updated_at=? WHERE id=?
    """, (req.exit_price, now[:10], req.exit_reason,
          round(pnl, 2), round(pnl_pct, 2), round(pnl_r, 2),
          json.dumps(notes), now, trade_id))
    con.commit()
    con.close()
    return {"id": trade_id, "status": "CLOSED", "pnl": round(pnl, 2), "pnl_r": round(pnl_r, 2)}


class TradeEdit(BaseModel):
    entry_price: Optional[float] = None
    exit_price: Optional[float] = None
    shares: Optional[int] = None
    entry_date: Optional[str] = None   # YYYY-MM-DD, user-set start date
    exit_date: Optional[str] = None    # YYYY-MM-DD, user-set end date
    note: Optional[str] = None

@app.patch("/api/trades/{trade_id}/edit")
async def edit_trade(trade_id: int, req: TradeEdit):
    """Manually edit entry/exit price, qty, and start/end dates. Recomputes P&L."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    row = con.execute("SELECT * FROM trades WHERE id=?", (trade_id,)).fetchone()
    if not row:
        con.close()
        raise HTTPException(status_code=404, detail="Trade not found")
    trade = _db_trade(row)

    entry      = req.entry_price if req.entry_price is not None else trade.get("entry_price")
    exit_p     = req.exit_price  if req.exit_price  is not None else trade.get("exit_price")
    shares     = req.shares      if req.shares      is not None else (trade.get("shares") or 1)
    entry_date = req.entry_date  if req.entry_date  is not None else trade.get("entry_date")
    exit_date  = req.exit_date   if req.exit_date   is not None else trade.get("exit_date")
    stop       = trade.get("stop_price") or (entry * 0.92 if entry else None)

    pnl = pnl_pct = pnl_r = None
    if entry and exit_p:
        pnl     = round((exit_p - entry) * shares, 2)
        pnl_pct = round((exit_p - entry) / entry * 100, 2)
        rps     = (entry - stop) if stop else 0
        pnl_r   = round((exit_p - entry) / rps, 2) if rps > 0 else 0

    notes = trade["notes"]
    notes.append({"ts": now, "text": req.note or (
        f"Edited: entry ₹{entry} · exit ₹{exit_p} · {shares} sh · "
        f"{entry_date or '—'}→{exit_date or '—'}" +
        (f" | P&L ₹{pnl:+.0f} ({pnl_pct:+.1f}%)" if pnl is not None else "")
    )})
    con.execute("""
        UPDATE trades SET entry_price=?, exit_price=?, shares=?,
               entry_date=?, exit_date=?, pnl=?, pnl_pct=?, pnl_r=?,
               notes=?, updated_at=? WHERE id=?
    """, (entry, exit_p, shares, entry_date, exit_date,
          pnl, pnl_pct, pnl_r, json.dumps(notes), now, trade_id))
    con.commit()
    con.close()
    return {"id": trade_id, "pnl": pnl, "pnl_pct": pnl_pct, "pnl_r": pnl_r}


class NoteAdd(BaseModel):
    text: str

@app.post("/api/trades/{trade_id}/note")
async def add_note(trade_id: int, req: NoteAdd):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    row = con.execute("SELECT notes FROM trades WHERE id=?", (trade_id,)).fetchone()
    if not row:
        con.close()
        raise HTTPException(status_code=404, detail="Trade not found")
    notes = json.loads(row["notes"] or "[]")
    notes.append({"ts": now, "text": req.text})
    con.execute("UPDATE trades SET notes=?, updated_at=? WHERE id=?",
                (json.dumps(notes), now, trade_id))
    con.commit()
    con.close()
    return {"ok": True}


@app.get("/api/stats/vcp-frequency")
async def vcp_frequency(days: int = 30):
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    rows = con.execute("""
        SELECT symbol, COUNT(*) as appearances,
               AVG(score) as avg_score,
               SUM(entry_ready) as times_actionable,
               MAX(ts) as last_seen,
               GROUP_CONCAT(DISTINCT execution_state) as states
        FROM vcp_daily
        WHERE ts >= datetime('now', ? || ' days')
        GROUP BY symbol ORDER BY appearances DESC LIMIT 30
    """, (-days,)).fetchall()
    con.close()
    return [dict(r) for r in rows]


# ── PEAD-only refresh ─────────────────────────────────────────────────────
@app.post("/api/scan/pead")
async def scan_pead_only():
    """Run only the PEAD screener and hot-reload its results into state."""
    def _worker():
        global _logs
        out_dir = str(TMP_DIR)
        stdout, stderr = _run_script(PEAD_SCRIPT, ["--output-dir", out_dir, "--lookback-days", "30"])
        pead = _latest_json("pead_india")
        with _lock:
            _state["pead"] = pead
        _logs = stdout + ("\nSTDERR: " + stderr if stderr else "")

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    return {"status": "started"}


# ── Cache endpoints ────────────────────────────────────────────────────────
@app.get("/api/cache/status")
def cache_status():
    try:
        from price_cache import PriceCache
        return PriceCache().stats()
    except Exception as e:
        return {"error": str(e)}


@app.post("/api/cache/populate")
def cache_populate():
    """Kick off background cache population for full Nifty 500."""
    import subprocess
    populate_script = BASE / "dashboard" / "populate_cache.py"
    if not populate_script.exists():
        return {"error": "populate_cache.py not found"}
    subprocess.Popen(
        [sys.executable, str(populate_script)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return {"status": "started", "script": str(populate_script)}


# ── Entry point ────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("India Trading Dashboard")
    print("=" * 40)
    print(f"  VCP script:     {VCP_SCRIPT}")
    print(f"  Breadth script: {BREADTH_SCRIPT}")
    print(f"  Regime script:  {REGIME_SCRIPT}")
    print(f"  FTD script:     {FTD_SCRIPT}")
    print(f"  PEAD script:    {PEAD_SCRIPT}")
    print(f"  Ep.Pivot script:{EP_SCRIPT}")
    print(f"  Mom.Burst:      {MB_SCRIPT}")
    print(f"  Temp output:    {TMP_DIR}")
    print()
    print("Open http://localhost:8000 in your browser")
    print("Press Ctrl+C to stop")
    print()
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="warning")
