#!/usr/bin/env python3
"""Trader Memory Core India — thesis state store (YAML-backed)."""

import os
import uuid
import sys
from datetime import datetime, date
from pathlib import Path
from typing import Optional

try:
    import yaml
except ImportError:
    print("ERROR: pyyaml not installed. Run: pip install pyyaml", file=sys.stderr)
    sys.exit(1)

VALID_STATES = ["IDEA", "ENTRY_READY", "ACTIVE", "PARTIALLY_CLOSED", "CLOSED"]
VALID_TRANSITIONS = {
    "IDEA": ["ENTRY_READY"],
    "ENTRY_READY": ["ACTIVE", "IDEA"],
    "ACTIVE": ["PARTIALLY_CLOSED", "CLOSED"],
    "PARTIALLY_CLOSED": ["CLOSED"],
    "CLOSED": [],
}
VALID_STRATEGY_TYPES = [
    "vcp_breakout", "pead_drift", "episodic_pivot", "momentum_burst", "sector_rotation", "other"
]
VALID_EXIT_REASONS = ["target_hit", "stop_hit", "manual", "timeout", "thesis_broken"]


def _state_dir_path(state_dir: str) -> Path:
    p = Path(state_dir)
    p.mkdir(parents=True, exist_ok=True)
    return p


def _thesis_path(thesis_id: str, state_dir: str) -> Path:
    return _state_dir_path(state_dir) / f"{thesis_id}.yaml"


def _generate_id(symbol: str) -> str:
    clean = symbol.replace(".NS", "").replace(".BO", "").upper()
    date_str = datetime.now().strftime("%Y%m%d")
    suffix = uuid.uuid4().hex[:4].upper()
    return f"TH_{clean}_{date_str}_{suffix}"


def _review_due_date() -> str:
    from datetime import timedelta
    return (date.today() + timedelta(days=7)).isoformat()


def create_thesis(
    symbol: str,
    strategy_type: str,
    thesis_text: str,
    source_skill: str,
    pivot: Optional[float] = None,
    stop: Optional[float] = None,
    tags: Optional[list] = None,
    state_dir: str = "state/theses",
) -> dict:
    if strategy_type not in VALID_STRATEGY_TYPES:
        raise ValueError(f"strategy_type must be one of {VALID_STRATEGY_TYPES}")

    thesis_id = _generate_id(symbol)
    thesis = {
        "id": thesis_id,
        "created_at": datetime.now().isoformat(),
        "symbol": symbol,
        "strategy_type": strategy_type,
        "state": "IDEA",
        "thesis_text": thesis_text,
        "source_skill": source_skill,
        "pivot_price": pivot,
        "stop_price": stop,
        "entry_price": None,
        "entry_date": None,
        "shares": None,
        "exit_price": None,
        "exit_date": None,
        "exit_reason": None,
        "realized_pnl_inr": None,
        "realized_pnl_r": None,
        "review_due": _review_due_date(),
        "notes": [],
        "tags": tags or [],
        "state_history": [
            {"state": "IDEA", "at": datetime.now().isoformat(), "reason": "created"}
        ],
    }
    save_thesis(thesis, state_dir)
    return thesis


def load_thesis(thesis_id: str, state_dir: str) -> dict:
    path = _thesis_path(thesis_id, state_dir)
    if not path.exists():
        raise FileNotFoundError(f"Thesis {thesis_id} not found in {state_dir}")
    with open(path) as f:
        return yaml.safe_load(f)


def save_thesis(thesis: dict, state_dir: str) -> None:
    path = _thesis_path(thesis["id"], state_dir)
    with open(path, "w") as f:
        yaml.dump(thesis, f, default_flow_style=False, allow_unicode=True)


def list_theses(
    state_dir: str,
    symbol: Optional[str] = None,
    state: Optional[str] = None,
    strategy_type: Optional[str] = None,
) -> list[dict]:
    p = _state_dir_path(state_dir)
    results = []
    for yaml_file in sorted(p.glob("TH_*.yaml")):
        with open(yaml_file) as f:
            t = yaml.safe_load(f)
        if symbol and t.get("symbol", "").upper() != symbol.upper():
            continue
        if state and t.get("state") != state:
            continue
        if strategy_type and t.get("strategy_type") != strategy_type:
            continue
        results.append(t)
    results.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return results


def transition(
    thesis_id: str,
    new_state: str,
    state_dir: str,
    reason: str = "",
    event_date: Optional[str] = None,
) -> dict:
    thesis = load_thesis(thesis_id, state_dir)
    current = thesis["state"]
    allowed = VALID_TRANSITIONS.get(current, [])
    if new_state not in allowed:
        raise ValueError(f"Cannot transition {current} → {new_state}. Allowed: {allowed}")

    thesis["state"] = new_state
    thesis.setdefault("state_history", []).append({
        "state": new_state,
        "at": event_date or datetime.now().isoformat(),
        "reason": reason,
    })
    save_thesis(thesis, state_dir)
    return thesis


def open_position(
    thesis_id: str,
    entry_price: float,
    entry_date: str,
    shares: int,
    state_dir: str,
) -> dict:
    thesis = load_thesis(thesis_id, state_dir)
    if thesis["state"] not in ("ENTRY_READY", "IDEA"):
        raise ValueError(f"Cannot open position from state {thesis['state']}")

    thesis["entry_price"] = entry_price
    thesis["entry_date"] = entry_date
    thesis["shares"] = shares
    thesis["state"] = "ACTIVE"
    thesis.setdefault("state_history", []).append({
        "state": "ACTIVE",
        "at": datetime.now().isoformat(),
        "reason": f"position opened @ ₹{entry_price:.2f} × {shares} shares",
    })
    save_thesis(thesis, state_dir)
    return thesis


def close_position(
    thesis_id: str,
    exit_price: float,
    exit_date: str,
    exit_reason: str,
    state_dir: str,
) -> dict:
    if exit_reason not in VALID_EXIT_REASONS:
        raise ValueError(f"exit_reason must be one of {VALID_EXIT_REASONS}")

    thesis = load_thesis(thesis_id, state_dir)
    if thesis["state"] not in ("ACTIVE", "PARTIALLY_CLOSED"):
        raise ValueError(f"Cannot close from state {thesis['state']}")

    entry = thesis.get("entry_price") or 0.0
    shares = thesis.get("shares") or 0
    stop = thesis.get("stop_price")

    pnl_inr = (exit_price - entry) * shares
    risk_per_share = (entry - stop) if stop else entry * 0.07
    pnl_r = pnl_inr / (risk_per_share * shares) if risk_per_share > 0 and shares > 0 else 0.0

    thesis["exit_price"] = exit_price
    thesis["exit_date"] = exit_date
    thesis["exit_reason"] = exit_reason
    thesis["realized_pnl_inr"] = round(pnl_inr, 2)
    thesis["realized_pnl_r"] = round(pnl_r, 2)
    thesis["state"] = "CLOSED"
    thesis.setdefault("state_history", []).append({
        "state": "CLOSED",
        "at": datetime.now().isoformat(),
        "reason": f"{exit_reason} @ ₹{exit_price:.2f}",
    })
    save_thesis(thesis, state_dir)
    return thesis


def add_note(thesis_id: str, note: str, state_dir: str) -> dict:
    thesis = load_thesis(thesis_id, state_dir)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    thesis.setdefault("notes", []).append(f"[{timestamp}] {note}")
    save_thesis(thesis, state_dir)
    return thesis


def get_summary(state_dir: str) -> dict:
    all_theses = list_theses(state_dir)
    closed = [t for t in all_theses if t["state"] == "CLOSED"]
    active = [t for t in all_theses if t["state"] == "ACTIVE"]

    winners = [t for t in closed if (t.get("realized_pnl_inr") or 0) > 0]
    losers = [t for t in closed if (t.get("realized_pnl_inr") or 0) <= 0]

    win_rate = len(winners) / len(closed) if closed else 0.0
    avg_win_r = sum(t.get("realized_pnl_r", 0) for t in winners) / len(winners) if winners else 0.0
    avg_loss_r = sum(t.get("realized_pnl_r", 0) for t in losers) / len(losers) if losers else 0.0
    expectancy = win_rate * avg_win_r + (1 - win_rate) * avg_loss_r

    best = max(closed, key=lambda t: t.get("realized_pnl_r", 0), default=None)
    worst = min(closed, key=lambda t: t.get("realized_pnl_r", 0), default=None)

    return {
        "total": len(all_theses),
        "active": len(active),
        "closed": len(closed),
        "winners": len(winners),
        "losers": len(losers),
        "win_rate": round(win_rate * 100, 1),
        "avg_win_r": round(avg_win_r, 2),
        "avg_loss_r": round(avg_loss_r, 2),
        "expectancy_r": round(expectancy, 2),
        "best": f"{best['symbol']} +{best.get('realized_pnl_r', 0):.2f}R" if best else None,
        "worst": f"{worst['symbol']} {worst.get('realized_pnl_r', 0):.2f}R" if worst else None,
    }


def generate_postmortem(thesis: dict) -> str:
    sym = thesis.get("symbol", "?")
    strat = thesis.get("strategy_type", "?")
    entry = thesis.get("entry_price")
    exit_p = thesis.get("exit_price")
    entry_date = thesis.get("entry_date", "?")
    exit_date = thesis.get("exit_date", "?")
    shares = thesis.get("shares", 0)
    stop = thesis.get("stop_price")
    pnl = thesis.get("realized_pnl_inr")
    pnl_r = thesis.get("realized_pnl_r")
    reason = thesis.get("exit_reason", "?").replace("_", " ").upper()

    hold_days = "?"
    if entry_date and entry_date != "?" and exit_date and exit_date != "?":
        try:
            d1 = date.fromisoformat(str(entry_date))
            d2 = date.fromisoformat(str(exit_date))
            hold_days = (d2 - d1).days
        except Exception:
            pass

    pnl_pct = ""
    if entry and exit_p:
        pnl_pct = f" ({(exit_p - entry) / entry * 100:+.1f}%)"

    risk_per_share = (entry - stop) if (entry and stop) else (entry * 0.07 if entry else None)

    lines = [
        f"# THESIS POSTMORTEM — {sym} ({strat})",
        "",
        f"**Entry:** ₹{entry:.2f} on {entry_date}  |  **Exit:** ₹{exit_p:.2f} on {exit_date}" if entry and exit_p else "Entry/exit data missing",
        f"**Realized P&L:** {'₹' + f'{pnl:+,.0f}' + pnl_pct if pnl is not None else 'N/A'}  |  **R-multiple:** {pnl_r:+.2f}R" if pnl_r is not None else "",
        f"**Hold duration:** {hold_days} days",
        f"**Stop was:** ₹{stop:.2f}  |  **Risk per share:** ₹{risk_per_share:.2f}" if stop and risk_per_share else "",
        f"**Shares:** {shares}",
        "",
        f"## OUTCOME: {reason}",
        "",
        "## Thesis",
        "",
        thesis.get("thesis_text", ""),
        "",
        "## Notes",
        "",
    ]
    for note in thesis.get("notes", []):
        lines.append(f"- {note}")
    if not thesis.get("notes"):
        lines.append("*(none)*")

    lines += [
        "",
        "## Lessons Learned",
        "",
        "*(fill in after reviewing the trade)*",
        "",
        "---",
        "*Not financial advice.*",
    ]
    return "\n".join(lines)
