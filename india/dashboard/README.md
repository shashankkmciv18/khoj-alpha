# India Trading Dashboard

Local web dashboard for the India VCP trading system.

## Setup

```bash
pip install fastapi uvicorn
```

## Run

```bash
cd india/dashboard
python3 server.py
# or
./run.sh
```

Open http://localhost:8000

## Usage

1. Set **Account ₹**, **Risk %**, and **Universe** size in the header
2. Click **▶ SCAN** or press **S** to run all three scans sequentially:
   - Macro Regime Detector (~30s)
   - Market Breadth Analyzer (~60s)
   - VCP Screener (~2–5 min depending on universe size)
3. Panels update automatically when scan completes
4. Press **L** to show/hide raw scan logs

## Gate logic

- **GO** — both regime and breadth gates are GO → run full VCP scan, deploy capital
- **CAUTION** — either is CAUTION → reduce position size, Textbook VCPs only
- **HOLD** — either is HOLD → no new longs, raise cash

## API endpoints

- `GET /api/status` — current state (regime, breadth, vcp, gate, running flag)
- `POST /api/scan` — start a scan (`{"account_size": 500000, "risk_pct": 2.0, "universe_size": 50}`)
- `GET /api/logs` — raw stdout/stderr from last scan
