#!/usr/bin/env python3
"""
Daily India Scan Runner — P3 automation.
Runs: regime → breadth → VCP → momentum burst (→ PEAD/FTD if available).
Outputs to logs/daily/YYYY-MM-DD/ and logs summary to logs/scan_history.jsonl.
Designed to run at 08:00 IST via launchd.
"""

import json
import os
import subprocess
import sys
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS = os.path.join(BASE, "skills")
LOGS = os.path.join(BASE, "logs", "daily")

ACCOUNT_SIZE = os.environ.get("ACCOUNT_SIZE", "500000")
RISK_PCT = os.environ.get("RISK_PCT", "2.0")

SCANS = [
    {
        "name": "macro_regime",
        "script": os.path.join(SKILLS, "macro-regime-detector", "scripts", "detect_regime_india.py"),
        "args": ["--output-dir", "{output_dir}"],
        "required": True,
    },
    {
        "name": "market_breadth",
        "script": os.path.join(SKILLS, "market-breadth-analyzer", "scripts", "analyze_breadth_india.py"),
        "args": ["--output-dir", "{output_dir}"],
        "required": True,
    },
    {
        "name": "vcp_screener",
        "script": os.path.join(SKILLS, "vcp-screener", "scripts", "screen_vcp_india.py"),
        "args": [
            "--account-size", ACCOUNT_SIZE,
            "--risk-pct", RISK_PCT,
            "--max-candidates", "100",
            "--top", "20",
            "--output-dir", "{output_dir}",
        ],
        "required": True,
    },
    {
        "name": "momentum_burst",
        "script": os.path.join(SKILLS, "momentum-burst-screener", "scripts", "screen_momentum_burst.py"),
        "args": ["--account-size", ACCOUNT_SIZE, "--risk-pct", RISK_PCT, "--output-dir", "{output_dir}"],
        "required": False,
    },
    {
        "name": "pead_screener",
        "script": os.path.join(SKILLS, "pead-screener", "scripts", "screen_pead_india.py"),
        "args": ["--account-size", ACCOUNT_SIZE, "--risk-pct", RISK_PCT, "--output-dir", "{output_dir}"],
        "required": False,
    },
    {
        "name": "ftd_detector",
        "script": os.path.join(SKILLS, "ftd-detector", "scripts", "detect_ftd_india.py"),
        "args": ["--output-dir", "{output_dir}"],
        "required": False,
    },
]


def run_scan(scan: dict, output_dir: str) -> dict:
    script = scan["script"]
    if not os.path.isfile(script):
        return {"name": scan["name"], "status": "SKIPPED", "reason": "script not found"}

    args = [sys.executable, script] + [
        a.replace("{output_dir}", output_dir) for a in scan["args"]
    ]

    start = datetime.now()
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=300)
        elapsed = (datetime.now() - start).total_seconds()
        return {
            "name": scan["name"],
            "status": "OK" if result.returncode == 0 else "ERROR",
            "returncode": result.returncode,
            "elapsed_s": round(elapsed, 1),
            "stdout_tail": result.stdout[-500:] if result.stdout else "",
            "stderr_tail": result.stderr[-200:] if result.stderr else "",
        }
    except subprocess.TimeoutExpired:
        return {"name": scan["name"], "status": "TIMEOUT", "elapsed_s": 300}
    except Exception as exc:
        return {"name": scan["name"], "status": "EXCEPTION", "error": str(exc)}


def main() -> None:
    date_str = datetime.now().strftime("%Y-%m-%d")
    ts_str = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    output_dir = os.path.join(LOGS, date_str)
    os.makedirs(output_dir, exist_ok=True)

    print(f"[{ts_str}] India Daily Scan — {date_str}")
    print(f"Output: {output_dir}")
    print(f"Account: ₹{ACCOUNT_SIZE} | Risk: {RISK_PCT}%")
    print()

    results = []
    for scan in SCANS:
        print(f"  Running {scan['name']}...", end=" ", flush=True)
        r = run_scan(scan, output_dir)
        status = r["status"]
        elapsed = r.get("elapsed_s", "?")
        print(f"{status} ({elapsed}s)")
        if status == "ERROR" and scan["required"]:
            print(f"    STDERR: {r.get('stderr_tail','')}")
        results.append(r)

    summary = {
        "date": date_str,
        "ts": ts_str,
        "output_dir": output_dir,
        "account_size": ACCOUNT_SIZE,
        "risk_pct": RISK_PCT,
        "scans": results,
        "ok_count": sum(1 for r in results if r["status"] == "OK"),
        "error_count": sum(1 for r in results if r["status"] == "ERROR"),
        "skip_count": sum(1 for r in results if r["status"] == "SKIPPED"),
    }

    # Append to history log
    history_path = os.path.join(BASE, "logs", "scan_history.jsonl")
    os.makedirs(os.path.dirname(history_path), exist_ok=True)
    with open(history_path, "a") as f:
        f.write(json.dumps(summary) + "\n")

    # Save today's summary
    summary_path = os.path.join(output_dir, "scan_summary.json")
    with open(summary_path, "w") as f:
        json.dump(summary, f, indent=2)

    print()
    print(f"Done. OK={summary['ok_count']} ERROR={summary['error_count']} SKIP={summary['skip_count']}")
    print(f"Summary: {summary_path}")

    failed_required = [r for r in results if r["status"] == "ERROR" and
                       any(s["name"] == r["name"] and s["required"] for s in SCANS)]
    if failed_required:
        print(f"WARN: {len(failed_required)} required scan(s) failed: {[r['name'] for r in failed_required]}")
        sys.exit(1)


if __name__ == "__main__":
    main()
