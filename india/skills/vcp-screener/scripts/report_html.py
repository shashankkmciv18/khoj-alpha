#!/usr/bin/env python3
"""HTML report generator for India VCP Screener."""

import html
from typing import Optional


def _fmt_inr(value: float) -> str:
    if value >= 1e7:
        return f"₹{value / 1e7:.1f}Cr"
    if value >= 1e5:
        return f"₹{value / 1e5:.1f}L"
    return f"₹{value:,.0f}"


def _score_badge(rating: str, score: float) -> str:
    colors = {
        "Textbook VCP": ("#166534", "#dcfce7"),
        "Strong VCP": ("#1e3a8a", "#dbeafe"),
        "Good VCP": ("#134e4a", "#ccfbf1"),
    }
    fg, bg = colors.get(rating, ("#374151", "#f3f4f6"))
    return (
        f'<span class="badge" style="background:{bg};color:{fg}">'
        f'{html.escape(rating)} {score:.1f}/100</span>'
    )


def _state_badge(state: str) -> str:
    colors = {
        "Breakout": ("#166534", "#dcfce7"),
        "Pre-breakout": ("#1e3a8a", "#dbeafe"),
        "Building Base": ("#374151", "#f3f4f6"),
        "Extended": ("#92400e", "#fef3c7"),
        "Overextended": ("#991b1b", "#fee2e2"),
        "Early-post-breakout": ("#5b21b6", "#ede9fe"),
    }
    fg, bg = colors.get(state, ("#374151", "#f3f4f6"))
    return (
        f'<span class="badge" style="background:{bg};color:{fg}">'
        f'{html.escape(state)}</span>'
    )


def _fmt_optional(value: Optional[float], fmt: str = "{:+.1f}%", fallback: str = "—") -> str:
    if value is None:
        return fallback
    return fmt.format(value)


def _stock_card(r: dict, account_size: float, risk_pct: float) -> str:
    sym = html.escape(r.get("symbol", ""))
    score = r.get("composite_score", 0)
    rating = r.get("rating_description", r.get("rating", ""))
    state = r.get("execution_state", "")

    vcp = r.get("vcp_pattern", {})
    vol = r.get("volume_pattern", {})
    piv = r.get("pivot_proximity", {})
    rs = r.get("relative_strength", {})

    price = r.get("price", 0)
    pivot = vcp.get("pivot_price")
    stop = piv.get("stop_price")
    contractions = vcp.get("contractions", [])
    n_cont = vcp.get("num_contractions", 0)
    last_depth = contractions[-1].get("depth_pct", 0) if contractions else 0
    dry_up = vol.get("dry_up_ratio")
    rs_vs_nifty = rs.get("rs_12m_vs_benchmark_pct")
    pivot_prox = piv.get("distance_from_pivot_pct")
    risk_from_entry = piv.get("risk_pct")

    pos = r.get("position_size", {})
    shares = pos.get("shares", 0)
    capital = pos.get("capital", 0)
    actual_risk = pos.get("actual_risk_pct", 0)
    pos_note = pos.get("note", "")

    pivot_str = f"₹{pivot:.1f}" if pivot is not None else "—"
    stop_str = f"₹{stop:.1f}" if stop is not None else "—"
    dry_up_str = f"{dry_up:.2f}x" if dry_up is not None else "—"
    rs_str = _fmt_optional(rs_vs_nifty)
    prox_str = _fmt_optional(pivot_prox)
    risk_entry_str = f"{risk_from_entry:.1f}%" if risk_from_entry is not None else "—"

    if pos_note:
        position_html = f'<div class="pos-note">{html.escape(pos_note)}</div>'
    elif shares > 0:
        position_html = (
            f'<div class="pos-size">'
            f'<strong>Position size (₹{account_size:,.0f} account, {risk_pct}% risk):</strong> '
            f'{shares} shares @ ₹{price:.1f} = ₹{capital:,.0f} | Actual risk: {actual_risk:.2f}%'
            f'</div>'
        )
    else:
        position_html = ""

    return f"""
    <div class="stock-card">
      <div class="card-header">
        <span class="symbol">{sym}</span>
        <span class="dash"> — </span>
        {_score_badge(rating, score)}
        {_state_badge(state)}
      </div>
      <div class="card-metrics">
        <span><strong>Price:</strong> ₹{price:.1f}</span>
        <span><strong>Pivot:</strong> {pivot_str}</span>
        <span><strong>Stop:</strong> {stop_str}</span>
        <span><strong>Contractions:</strong> {n_cont}</span>
        <span><strong>Depth last:</strong> {last_depth:.1f}%</span>
      </div>
      <div class="card-metrics">
        <span><strong>Vol dry-up:</strong> {dry_up_str}</span>
        <span><strong>RS vs Nifty:</strong> {rs_str}</span>
        <span><strong>Pivot proximity:</strong> {prox_str}</span>
        <span><strong>Risk from entry:</strong> {risk_entry_str}</span>
      </div>
      {position_html}
    </div>"""


def generate_html_report(results: list[dict], metadata: dict, output_path: str) -> str:
    """Generate HTML report matching the India VCP Screener PDF format."""
    account_size = metadata.get("account_size", 500000)
    risk_pct = metadata.get("risk_pct", 2.0)
    generated_at = metadata.get("generated_at", "")
    universe_desc = metadata.get("universe_description", "Nifty 500")
    funnel = metadata.get("funnel", {})

    actionable = [r for r in results if r.get("entry_ready")]
    watchlist = [r for r in results if not r.get("entry_ready")]

    stats_items = [
        ("Universe", str(funnel.get("universe", "—"))),
        ("Pre-filter passed", str(funnel.get("pre_filter_passed", "—"))),
        ("Trend filter passed", str(funnel.get("trend_template_passed", "—"))),
        ("VCP candidates", str(funnel.get("vcp_candidates", len(results)))),
        ("Actionable now", str(funnel.get("actionable", len(actionable)))),
    ]
    stats_html = "".join(
        f'<div class="stat"><div class="stat-val">{v}</div><div class="stat-lbl">{k}</div></div>'
        for k, v in stats_items
    )

    actionable_html = ""
    if actionable:
        cards = "".join(_stock_card(r, account_size, risk_pct) for r in actionable)
        actionable_html = f"""
    <section>
      <h2 class="section-header actionable-header">Actionable — Enter Now</h2>
      {cards}
    </section>"""

    watchlist_html = ""
    if watchlist:
        cards = "".join(_stock_card(r, account_size, risk_pct) for r in watchlist)
        watchlist_html = f"""
    <section>
      <h2 class="section-header watchlist-header">Watchlist — Not Yet Buyable</h2>
      {cards}
    </section>"""

    checklist_items = [
        "Confirm weekly chart — clean Stage 2 base?",
        "Volume dry-up visible on chart?",
        "No earnings within 2 weeks",
        "Regime check green (market-breadth-analyzer)",
        "Total portfolio heat within budget before placing order",
    ]
    checklist_html = "".join(
        f'<label class="check-item"><input type="checkbox"> {html.escape(item)}</label>'
        for item in checklist_items
    )

    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>India VCP Screener — Nifty 500</title>
<style>
  *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}

  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", system-ui, sans-serif;
    font-size: 14px;
    line-height: 1.6;
    color: #111827;
    background: #ffffff;
    max-width: 860px;
    margin: 0 auto;
    padding: 2rem 1.5rem 4rem;
  }}

  h1 {{
    font-size: 1.75rem;
    font-weight: 700;
    color: #1a2744;
    margin-bottom: 0.4rem;
  }}

  .meta {{
    font-size: 0.85rem;
    color: #6b7280;
    margin-bottom: 1.5rem;
  }}

  .meta strong {{ color: #374151; }}

  hr {{ border: none; border-top: 1px solid #e5e7eb; margin: 1.5rem 0; }}

  .stats-bar {{
    display: flex;
    flex-wrap: wrap;
    gap: 0.75rem;
    background: #f9fafb;
    border: 1px solid #e5e7eb;
    border-radius: 8px;
    padding: 1rem 1.25rem;
    margin-bottom: 2rem;
  }}

  .stat {{
    text-align: center;
    min-width: 90px;
    flex: 1;
  }}

  .stat-val {{
    font-size: 1.4rem;
    font-weight: 700;
    color: #1a2744;
  }}

  .stat-lbl {{
    font-size: 0.72rem;
    color: #6b7280;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    margin-top: 0.15rem;
  }}

  .section-header {{
    font-size: 1.2rem;
    font-weight: 600;
    padding: 0.5rem 0;
    margin: 1.5rem 0 1rem;
    border-bottom: 2px solid currentColor;
  }}

  .actionable-header {{ color: #15803d; border-color: #15803d; }}
  .watchlist-header  {{ color: #4b5563; border-color: #9ca3af; }}

  .stock-card {{
    border-bottom: 1px solid #e5e7eb;
    padding: 1rem 0;
  }}

  .stock-card:last-child {{ border-bottom: none; }}

  .card-header {{
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.5rem;
    margin-bottom: 0.4rem;
  }}

  .symbol {{
    font-size: 1rem;
    font-weight: 700;
    color: #1a2744;
  }}

  .dash {{ color: #9ca3af; }}

  .badge {{
    display: inline-block;
    font-size: 0.72rem;
    font-weight: 600;
    padding: 0.15rem 0.5rem;
    border-radius: 9999px;
    white-space: nowrap;
  }}

  .card-metrics {{
    display: flex;
    flex-wrap: wrap;
    gap: 0.25rem 1.25rem;
    font-size: 0.82rem;
    color: #374151;
    margin-bottom: 0.2rem;
  }}

  .card-metrics strong {{ color: #111827; }}

  .pos-size {{
    font-size: 0.82rem;
    color: #374151;
    margin-top: 0.3rem;
  }}

  .pos-note {{
    font-size: 0.82rem;
    color: #6b7280;
    font-style: italic;
    margin-top: 0.3rem;
  }}

  .checklist {{
    margin: 2rem 0 1rem;
    padding: 1.25rem 1.5rem;
    background: #f9fafb;
    border: 1px solid #e5e7eb;
    border-radius: 8px;
  }}

  .checklist h3 {{
    font-size: 1rem;
    font-weight: 600;
    margin-bottom: 0.75rem;
    color: #1a2744;
  }}

  .check-item {{
    display: flex;
    align-items: center;
    gap: 0.5rem;
    font-size: 0.85rem;
    color: #374151;
    margin-bottom: 0.4rem;
    cursor: pointer;
  }}

  .check-item input {{ cursor: pointer; }}

  footer {{
    margin-top: 2rem;
    font-size: 0.78rem;
    color: #9ca3af;
    font-style: italic;
    text-align: center;
  }}

  @media (max-width: 520px) {{
    body {{ padding: 1rem 1rem 3rem; }}
    h1 {{ font-size: 1.3rem; }}
    .stats-bar {{ gap: 0.5rem; }}
    .stat-val {{ font-size: 1.1rem; }}
  }}
</style>
</head>
<body>

<h1>India VCP Screener &mdash; {html.escape(universe_desc)}</h1>
<div class="meta">
  <strong>Date:</strong> {html.escape(generated_at)} &nbsp;|&nbsp;
  <strong>Account:</strong> ₹{account_size:,.0f} &nbsp;|&nbsp;
  <strong>Risk/trade:</strong> {risk_pct}%
  <strong>Candidates found:</strong> {len(results)}
</div>

<hr>

<div class="stats-bar">
  {stats_html}
</div>

{actionable_html}

{watchlist_html}

<div class="checklist">
  <h3>Manual Review Checklist</h3>
  {checklist_html}
</div>

<footer>Not financial advice. All decisions are yours.</footer>

</body>
</html>"""

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(page)

    return output_path
