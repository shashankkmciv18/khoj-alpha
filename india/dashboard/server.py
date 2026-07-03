#!/usr/bin/env python3
"""India Trading Dashboard — FastAPI server."""

import json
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
                "--max-candidates", str(universe_size),
                "--top", "20",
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

        with _lock:
            _state["last_run"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            _state["regime"] = regime
            _state["breadth"] = breadth
            _state["ftd"] = ftd
            _state["vcp"] = vcp
            _state["pead"] = pead
            _state["episodic_pivot"] = ep
            _state["momentum_burst"] = mb
            _state["overall_gate"] = gate
            _state["running"] = False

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
    universe_size: int = 50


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
