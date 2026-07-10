"""India breakout trade planner.

Thin wrapper over the ported (tested) risk/order math in `risk_calculator.py`
and `order_builder.py`. Consumes India VCP screener results + open positions and
produces actionable orders, watchlist, rejections, and portfolio-heat accounting.

Currency is INR; the underlying math is currency-agnostic. Sector caps are
effectively disabled while the India VCP feed lacks a `sector` field.
"""

from __future__ import annotations

from typing import Optional

from risk_calculator import (
    derive_trade_prices,
    calculate_risks,
    calculate_r_multiples,
    get_rating_band,
    get_sizing_multiplier,
    calculate_position_size,
)
from order_builder import (
    build_pre_place_template,
    build_revalidation_advisory,
    build_entry_condition,
)

_ACTIONABLE_BANDS = ("textbook", "strong", "good")


def _open_position_risk(pos: dict) -> float:
    """Risk (INR) still on the table for one open position.

    risk = (entry - stop) * shares. Falls back to an 8% notional stop when the
    position has no explicit stop.
    """
    entry = pos.get("entry_price") or 0
    shares = pos.get("shares") or 0
    if entry <= 0 or shares <= 0:
        return 0.0
    stop = pos.get("stop_price")
    if not stop or stop <= 0 or stop >= entry:
        stop = entry * 0.92  # assume 8% worst-case if no valid stop recorded
    return round((entry - stop) * shares, 2)


def plan_trades(
    vcp_results: list[dict],
    account_size: float,
    open_positions: Optional[list[dict]] = None,
    base_risk_pct: float = 0.5,
    max_position_pct: float = 10.0,
    max_sector_pct: float = 100.0,       # disabled: no sector data in India feed yet
    max_portfolio_heat_pct: float = 6.0,
    max_risk_pct_worst: float = 8.0,
    target_r_multiple: float = 2.0,
    pivot_buffer_pct: float = 0.1,
    max_chase_pct: float = 2.0,
    stop_buffer_pct: float = 1.0,
) -> dict:
    """Build trade plans from India VCP results.

    Returns dict: {orders, watchlist, rejected, heat}.
    - orders: actionable pre-breakout with full ticket + sizing (heat-capped)
    - watchlist: valid VCP, score 60-69 (developing) or breakout-revalidation
    - rejected: with reasons
    - heat: portfolio risk accounting
    """
    open_positions = open_positions or []
    existing_risk = round(sum(_open_position_risk(p) for p in open_positions), 2)
    heat_budget = account_size * max_portfolio_heat_pct / 100
    remaining_budget = heat_budget - existing_risk

    orders: list[dict] = []
    watchlist: list[dict] = []
    rejected: list[dict] = []

    # Highest score first so the best setups claim heat budget first.
    ranked = sorted(vcp_results, key=lambda r: r.get("composite_score") or 0, reverse=True)

    planned_risk = 0.0
    for r in ranked:
        symbol = (r.get("symbol") or "").replace(".NS", "")
        score = r.get("composite_score") or 0
        state = r.get("execution_state") or ""
        valid = bool(r.get("valid_vcp"))
        price = r.get("price") or 0
        band = get_rating_band(score)

        vp = r.get("vcp_pattern") or {}
        pivot = vp.get("pivot_price")
        contractions = vp.get("contractions") or []
        last_low = contractions[-1].get("low_price") if contractions else None

        # Only Pre-breakout / Breakout are candidates; everything else is watch/reject.
        if state not in ("Pre-breakout", "Breakout"):
            if valid and 60 <= score < 70 and state == "Early-post-breakout":
                watchlist.append({"symbol": symbol, "score": score, "state": state,
                                  "reason": "developing VCP"})
            else:
                rejected.append({"symbol": symbol, "score": score, "state": state,
                                 "reasons": [f"state={state}"]})
            continue

        if pivot is None or not last_low:
            rejected.append({"symbol": symbol, "score": score, "state": state,
                             "reasons": ["missing pivot / contraction low"]})
            continue

        try:
            signal_entry, worst_entry, stop_loss = derive_trade_prices(
                pivot, last_low, pivot_buffer_pct, max_chase_pct, stop_buffer_pct
            )
        except ValueError as e:
            rejected.append({"symbol": symbol, "score": score, "state": state,
                             "reasons": [str(e)]})
            continue

        risk_signal, risk_worst = calculate_risks(signal_entry, worst_entry, stop_loss)
        targets = calculate_r_multiples(worst_entry, stop_loss, (1.0, target_r_multiple, 3.0))
        take_profit = targets[f"{target_r_multiple}R"]

        # ---- Gate ----
        # Gate on signal (at-pivot) risk — that's the intended entry. worst_entry
        # (2% chase) is only the limit ceiling and is used for conservative sizing.
        reasons = []
        if not valid:
            reasons.append("valid_vcp=False")
        if band not in _ACTIONABLE_BANDS:
            reasons.append(f"rating={band}")
        if risk_signal > max_risk_pct_worst:
            reasons.append(f"risk={risk_signal}%>{max_risk_pct_worst}%")

        if state == "Breakout":
            breakout_vol = bool((r.get("volume_pattern") or {}).get("breakout_volume_detected"))
            dist = (r.get("pivot_proximity") or {}).get("distance_from_pivot_pct")
            if not breakout_vol:
                reasons.append("no breakout volume")
            if dist is not None and price > worst_entry:
                reasons.append(f"price {price}>worst_entry {worst_entry} (chased)")

        if reasons:
            if valid and 60 <= score < 70:
                watchlist.append({"symbol": symbol, "score": score, "state": state,
                                  "pivot": pivot, "stop": stop_loss, "reason": "developing VCP"})
            else:
                rejected.append({"symbol": symbol, "score": score, "state": state,
                                 "reasons": reasons})
            continue

        # ---- Sizing ----
        multiplier = get_sizing_multiplier(band)
        size = calculate_position_size(
            worst_entry, stop_loss, account_size, base_risk_pct, multiplier,
            max_position_pct=max_position_pct, max_sector_pct=max_sector_pct,
        )
        shares = size["shares"]
        trade_risk = size["risk_dollars"]

        base = {
            "symbol": symbol,
            "score": score,
            "state": state,
            "rating_band": band,
            "signal_entry": signal_entry,
            "worst_entry": worst_entry,
            "stop_loss": stop_loss,
            "pivot": pivot,
            "targets": targets,
            "take_profit": take_profit,
            "reward_risk": round((take_profit - worst_entry) / (worst_entry - stop_loss), 2)
                            if worst_entry > stop_loss else None,
            "risk_pct_signal": risk_signal,
            "risk_pct_worst": risk_worst,
            "shares": shares,
            "position_value": size["position_value"],
            "trade_risk": trade_risk,
            "trade_risk_pct": round(trade_risk / account_size * 100, 2),
            "binding_constraint": size["binding_constraint"],
            "current_price": price,
        }

        if shares <= 0:
            rejected.append({**base, "reasons": [size["binding_constraint"] or "zero size"]})
            continue

        # ---- Portfolio heat cap ----
        if planned_risk + trade_risk > remaining_budget:
            base["deferred"] = "portfolio heat budget reached"
            watchlist.append(base)
            continue
        planned_risk = round(planned_risk + trade_risk, 2)

        # Breakout already crossed pivot → advisory (revalidate live); Pre-breakout → order ticket.
        if state == "Breakout":
            base["order"] = build_revalidation_advisory(symbol, pivot, price, worst_entry)
        else:
            base["order"] = build_pre_place_template(
                symbol, shares, signal_entry, worst_entry, stop_loss, take_profit
            )
            base["entry_condition"] = build_entry_condition(pivot, max_chase_pct=max_chase_pct)

        orders.append(base)

    total_risk = round(existing_risk + planned_risk, 2)
    return {
        "orders": orders,
        "watchlist": watchlist,
        "rejected": rejected,
        "heat": {
            "account_size": account_size,
            "budget_pct": max_portfolio_heat_pct,
            "budget_amount": round(heat_budget, 2),
            "existing_risk": existing_risk,
            "existing_positions": len(open_positions),
            "planned_risk": planned_risk,
            "planned_orders": len(orders),
            "total_risk": total_risk,
            "total_risk_pct": round(total_risk / account_size * 100, 2),
            "remaining": round(heat_budget - total_risk, 2),
        },
    }
