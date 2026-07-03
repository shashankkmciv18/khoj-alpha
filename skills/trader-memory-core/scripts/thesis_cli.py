#!/usr/bin/env python3
"""Trader Memory Core India — CLI frontend for thesis_store."""

import argparse
import json
import os
import sys
from pathlib import Path

# Allow running from any directory
_SCRIPT_DIR = Path(__file__).resolve().parent
_SKILL_ROOT = _SCRIPT_DIR.parent
DEFAULT_STATE_DIR = str(_SKILL_ROOT / "state" / "theses")

try:
    from thesis_store import (
        create_thesis,
        load_thesis,
        list_theses,
        transition,
        open_position,
        close_position,
        add_note,
        get_summary,
        generate_postmortem,
        VALID_STATES,
        VALID_STRATEGY_TYPES,
        VALID_EXIT_REASONS,
        VALID_TRANSITIONS,
    )
except ImportError:
    sys.path.insert(0, str(_SCRIPT_DIR))
    from thesis_store import (
        create_thesis,
        load_thesis,
        list_theses,
        transition,
        open_position,
        close_position,
        add_note,
        get_summary,
        generate_postmortem,
        VALID_STATES,
        VALID_STRATEGY_TYPES,
        VALID_EXIT_REASONS,
        VALID_TRANSITIONS,
    )


# ─── formatting helpers ────────────────────────────────────────────────────────

STATE_COLOR = {
    "IDEA": "\033[90m",
    "ENTRY_READY": "\033[93m",
    "ACTIVE": "\033[92m",
    "PARTIALLY_CLOSED": "\033[96m",
    "CLOSED": "\033[37m",
}
RESET = "\033[0m"
BOLD = "\033[1m"
SAFFRON = "\033[38;5;214m"

def _c(text: str, code: str) -> str:
    return f"{code}{text}{RESET}"


def _state_badge(state: str) -> str:
    return _c(f"[{state}]", STATE_COLOR.get(state, ""))


def _pnl_str(pnl_inr, pnl_r) -> str:
    if pnl_inr is None:
        return ""
    sign = "+" if pnl_inr >= 0 else ""
    r_sign = "+" if pnl_r >= 0 else ""
    color = "\033[92m" if pnl_inr >= 0 else "\033[91m"
    return _c(f"₹{sign}{pnl_inr:,.0f}  ({r_sign}{pnl_r:.2f}R)", color)


def _fmt_thesis_line(t: dict) -> str:
    sym = _c(t.get("symbol", "?"), SAFFRON + BOLD)
    state = _state_badge(t.get("state", "?"))
    strat = t.get("strategy_type", "?")
    tid = t.get("id", "?")
    pivot = t.get("pivot_price")
    stop = t.get("stop_price")
    pnl = _pnl_str(t.get("realized_pnl_inr"), t.get("realized_pnl_r") or 0)
    pivot_s = f"pivot ₹{pivot:.1f}" if pivot else ""
    stop_s = f"stop ₹{stop:.1f}" if stop else ""
    parts = [sym, state, strat, tid]
    if pivot_s:
        parts.append(pivot_s)
    if stop_s:
        parts.append(stop_s)
    if pnl:
        parts.append(pnl)
    return "  ".join(parts)


def _print_thesis_detail(t: dict) -> None:
    print()
    print(_c(f"{'─'*60}", "\033[90m"))
    print(f"{BOLD}{t.get('symbol', '?')}{RESET}  {_state_badge(t.get('state', '?'))}  {t.get('strategy_type', '?')}")
    print(f"ID:          {t.get('id', '?')}")
    print(f"Created:     {t.get('created_at', '?')[:19]}")
    print(f"Source:      {t.get('source_skill', '?')}")
    print(f"Pivot:       {'₹' + str(t.get('pivot_price', '')) if t.get('pivot_price') else 'N/A'}")
    print(f"Stop:        {'₹' + str(t.get('stop_price', '')) if t.get('stop_price') else 'N/A'}")
    if t.get("entry_price"):
        print(f"Entry:       ₹{t['entry_price']}  ×  {t.get('shares', 0)} shares  on {t.get('entry_date', '?')}")
    if t.get("exit_price"):
        print(f"Exit:        ₹{t['exit_price']}  on {t.get('exit_date', '?')}  ({t.get('exit_reason', '?').replace('_', ' ')})")
    if t.get("realized_pnl_inr") is not None:
        print(f"P&L:         {_pnl_str(t['realized_pnl_inr'], t.get('realized_pnl_r') or 0)}")
    print(f"Review due:  {t.get('review_due', '?')}")
    tags = t.get("tags", [])
    if tags:
        print(f"Tags:        {', '.join(tags)}")
    print()
    print(f"Thesis:")
    for line in (t.get("thesis_text") or "").splitlines():
        print(f"  {line}")
    notes = t.get("notes", [])
    if notes:
        print()
        print("Notes:")
        for n in notes:
            print(f"  • {n}")
    print()
    print("State history:")
    for h in t.get("state_history", []):
        ts = h.get("at", "?")[:19]
        print(f"  {ts}  {h.get('state', '?')}  {h.get('reason', '')}")
    print(_c(f"{'─'*60}", "\033[90m"))


# ─── subcommand handlers ───────────────────────────────────────────────────────

def cmd_register(args) -> None:
    thesis = create_thesis(
        symbol=args.symbol,
        strategy_type=args.strategy,
        thesis_text=args.thesis,
        source_skill=args.source or "manual",
        pivot=args.pivot,
        stop=args.stop,
        tags=args.tags or [],
        state_dir=args.state_dir,
    )
    print(f"Thesis registered: {_c(thesis['id'], SAFFRON + BOLD)}")
    print(f"  {thesis['symbol']}  {_state_badge(thesis['state'])}  {thesis['strategy_type']}")
    if thesis.get("pivot_price"):
        print(f"  Pivot: ₹{thesis['pivot_price']:.2f}  Stop: ₹{thesis.get('stop_price', 0):.2f}")
    print(f"  Review due: {thesis.get('review_due', '?')}")


def cmd_list(args) -> None:
    theses = list_theses(
        state_dir=args.state_dir,
        symbol=args.symbol,
        state=args.state,
        strategy_type=args.strategy,
    )
    if not theses:
        print("No theses found.")
        return
    print(f"\n{'─'*60}")
    for t in theses:
        print(_fmt_thesis_line(t))
    print(f"{'─'*60}")
    print(f"Total: {len(theses)}")


def cmd_open(args) -> None:
    thesis = open_position(
        thesis_id=args.id,
        entry_price=args.price,
        entry_date=args.date,
        shares=args.shares,
        state_dir=args.state_dir,
    )
    print(f"Position opened: {thesis['id']}")
    print(f"  {thesis['symbol']}  {_state_badge(thesis['state'])}")
    print(f"  Entry: ₹{thesis['entry_price']:.2f}  ×  {thesis['shares']} shares")
    capital = thesis['entry_price'] * thesis['shares']
    print(f"  Capital deployed: ₹{capital:,.0f}")
    if thesis.get("stop_price"):
        risk = (thesis['entry_price'] - thesis['stop_price']) * thesis['shares']
        print(f"  Risk at stop: ₹{risk:,.0f}")


def cmd_close(args) -> None:
    thesis = close_position(
        thesis_id=args.id,
        exit_price=args.price,
        exit_date=args.date,
        exit_reason=args.reason,
        state_dir=args.state_dir,
    )
    pnl_inr = thesis.get("realized_pnl_inr", 0)
    pnl_r = thesis.get("realized_pnl_r", 0)
    print(f"Position closed: {thesis['id']}")
    print(f"  {thesis['symbol']}  {_state_badge(thesis['state'])}")
    print(f"  {_pnl_str(pnl_inr, pnl_r)}")
    print(f"  Reason: {thesis.get('exit_reason', '?').replace('_', ' ').upper()}")


def cmd_transition(args) -> None:
    thesis = transition(
        thesis_id=args.id,
        new_state=args.to,
        state_dir=args.state_dir,
        reason=args.reason or "",
    )
    print(f"Transitioned: {thesis['id']} → {_state_badge(thesis['state'])}")


def cmd_show(args) -> None:
    thesis = load_thesis(args.id, args.state_dir)
    _print_thesis_detail(thesis)


def cmd_note(args) -> None:
    thesis = add_note(args.id, args.note, args.state_dir)
    print(f"Note added to {thesis['id']}: {args.note}")


def cmd_postmortem(args) -> None:
    thesis = load_thesis(args.id, args.state_dir)
    pm = generate_postmortem(thesis)
    if args.save:
        out = Path(args.state_dir).parent / "postmortems" / f"{thesis['id']}_postmortem.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(pm)
        print(f"Postmortem saved: {out}")
    else:
        print(pm)


def cmd_review_due(args) -> None:
    from datetime import date as date_cls
    today = date_cls.today().isoformat()
    theses = list_theses(state_dir=args.state_dir)
    due = [t for t in theses if t.get("review_due", "9999") <= today and t["state"] not in ("CLOSED",)]
    if not due:
        print("No theses due for review today.")
        return
    print(f"\n{BOLD}Theses due for review:{RESET}\n")
    for t in due:
        print(_fmt_thesis_line(t))
    print(f"\nTotal: {len(due)}")


def cmd_summary(args) -> None:
    s = get_summary(args.state_dir)
    print()
    print(f"{BOLD}{'─'*40}{RESET}")
    print(f"{BOLD}  TRADER MEMORY CORE — SUMMARY{RESET}")
    print(f"{'─'*40}")
    print(f"  Total theses:    {s['total']}")
    print(f"  Active:          {s['active']}")
    print(f"  Closed:          {s['closed']}")
    print(f"  Win rate:        {s['win_rate']}%  ({s['winners']}W / {s['losers']}L)")
    print(f"  Avg win:         {s['avg_win_r']:+.2f}R")
    print(f"  Avg loss:        {s['avg_loss_r']:+.2f}R")
    print(f"  Expectancy:      {_c(f'{s[\"expectancy_r\"]:+.2f}R', SAFFRON)}")
    if s.get("best"):
        print(f"  Best trade:      {s['best']}")
    if s.get("worst"):
        print(f"  Worst trade:     {s['worst']}")
    print(f"{'─'*40}")
    print()


# ─── main ─────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        prog="thesis_cli",
        description="Trader Memory Core India — track stock theses, P&L, and postmortems",
    )
    parser.add_argument(
        "--state-dir", default=DEFAULT_STATE_DIR,
        help=f"Directory for YAML thesis files (default: {DEFAULT_STATE_DIR})",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    # register
    reg = sub.add_parser("register", help="Register a new thesis")
    reg.add_argument("symbol", help="NSE symbol, e.g. RELIANCE.NS")
    reg.add_argument("strategy", choices=VALID_STRATEGY_TYPES)
    reg.add_argument("thesis", help="One-paragraph thesis text")
    reg.add_argument("--source", help="Source skill that flagged this (e.g. vcp_breakout)")
    reg.add_argument("--pivot", type=float, help="Pivot/entry price ₹")
    reg.add_argument("--stop", type=float, help="Stop loss price ₹")
    reg.add_argument("--tags", nargs="+", help="Arbitrary tags e.g. sector:banks")

    # list
    ls = sub.add_parser("list", help="List theses, optionally filtered")
    ls.add_argument("--symbol", help="Filter by symbol")
    ls.add_argument("--state", choices=VALID_STATES, help="Filter by state")
    ls.add_argument("--strategy", choices=VALID_STRATEGY_TYPES, help="Filter by strategy")

    # show
    sh = sub.add_parser("show", help="Show full thesis detail")
    sh.add_argument("id", help="Thesis ID (TH_...)")

    # transition
    tr = sub.add_parser("transition", help="Manually move thesis to a new state")
    tr.add_argument("id", help="Thesis ID")
    tr.add_argument("to", choices=VALID_STATES, help="Target state")
    tr.add_argument("--reason", default="", help="Reason for transition")

    # open
    op = sub.add_parser("open", help="Record position opening (sets ACTIVE)")
    op.add_argument("id", help="Thesis ID")
    op.add_argument("--price", type=float, required=True, help="Entry price ₹")
    op.add_argument("--date", required=True, help="Entry date YYYY-MM-DD")
    op.add_argument("--shares", type=int, required=True, help="Number of shares")

    # close
    cl = sub.add_parser("close", help="Record position closing (computes P&L)")
    cl.add_argument("id", help="Thesis ID")
    cl.add_argument("--price", type=float, required=True, help="Exit price ₹")
    cl.add_argument("--date", required=True, help="Exit date YYYY-MM-DD")
    cl.add_argument("--reason", choices=VALID_EXIT_REASONS, required=True)

    # note
    nt = sub.add_parser("note", help="Add a timestamped note to a thesis")
    nt.add_argument("id", help="Thesis ID")
    nt.add_argument("note", help="Note text")

    # postmortem
    pm = sub.add_parser("postmortem", help="Generate a markdown postmortem")
    pm.add_argument("id", help="Thesis ID")
    pm.add_argument("--save", action="store_true", help="Save to state/postmortems/ instead of stdout")

    # review-due
    sub.add_parser("review-due", help="List theses whose review date is today or past")

    # summary
    sub.add_parser("summary", help="Print performance summary (win rate, R, expectancy)")

    args = parser.parse_args()
    dispatch = {
        "register": cmd_register,
        "list": cmd_list,
        "show": cmd_show,
        "transition": cmd_transition,
        "open": cmd_open,
        "close": cmd_close,
        "note": cmd_note,
        "postmortem": cmd_postmortem,
        "review-due": cmd_review_due,
        "summary": cmd_summary,
    }
    try:
        dispatch[args.cmd](args)
    except (FileNotFoundError, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
