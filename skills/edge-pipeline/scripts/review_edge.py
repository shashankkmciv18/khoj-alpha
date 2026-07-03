#!/usr/bin/env python3
"""
Edge Pipeline — Stage 4+5: Strategy Reviewer + Scorer.
Scores hypotheses on 5 criteria, assigns PASS/REVISE/REJECT, outputs ranked list.
No LLM required — rule-based scoring.
"""

import os
import sys
from datetime import datetime

try:
    import yaml
except ImportError:
    print("pip install pyyaml", file=sys.stderr)
    sys.exit(1)

HYPO_DIR = os.path.join(os.path.dirname(__file__), "..", "state", "edge", "hypotheses")

SCORE_RUBRIC = {
    "testability": {
        "description": "Can it be backtested on NSE yfinance data?",
        "scores": {3: "Clear signal+exit rules", 2: "Partial rules", 1: "Vague", 0: "Untestable"},
        "weight": 25,
    },
    "edge_strength": {
        "description": "Does the thesis explain WHY the market is wrong?",
        "scores": {3: "Strong structural/behavioral reason", 2: "Plausible", 1: "Weak", 0: "No reason"},
        "weight": 25,
    },
    "sample_size": {
        "description": "How many occurrences per year?",
        "scores": {3: ">20/yr", 2: "10-20/yr", 1: "5-10/yr", 0: "<5/yr"},
        "weight": 20,
    },
    "implementation": {
        "description": "How easy to implement in India?",
        "scores": {3: "Ready — yfinance only", 2: "Needs NSE scraping", 1: "Needs paid data", 0: "Impractical"},
        "weight": 20,
    },
    "risk_clarity": {
        "description": "Is the stop/risk clearly defined?",
        "scores": {3: "Exact stop rule", 2: "Approximate", 1: "Vague", 0: "No stop"},
        "weight": 10,
    },
}

AUTO_SCORES = {
    "fo_expiry_drift": {"testability": 2, "edge_strength": 3, "sample_size": 3, "implementation": 2, "risk_clarity": 2},
    "fii_dii_divergence": {"testability": 2, "edge_strength": 3, "sample_size": 2, "implementation": 2, "risk_clarity": 1},
    "post_budget_sector_surge": {"testability": 3, "edge_strength": 2, "sample_size": 1, "implementation": 3, "risk_clarity": 2},
    "pead_india_amplified": {"testability": 3, "edge_strength": 3, "sample_size": 3, "implementation": 3, "risk_clarity": 3},
    "monsoon_sector_rotation": {"testability": 3, "edge_strength": 2, "sample_size": 1, "implementation": 3, "risk_clarity": 2},
}


def score_hypothesis(h: dict) -> tuple[int, str, dict]:
    name = h.get("name", "")
    raw_scores = AUTO_SCORES.get(name, {})

    if not raw_scores:
        raw_scores = {k: 1 for k in SCORE_RUBRIC}

    weighted_total = 0
    breakdown = {}
    for criterion, cfg in SCORE_RUBRIC.items():
        raw = raw_scores.get(criterion, 1)
        pts = int(raw / 3 * cfg["weight"])
        weighted_total += pts
        breakdown[criterion] = {"raw": raw, "weighted": pts, "max": cfg["weight"]}

    if weighted_total >= 70:
        verdict = "PASS"
    elif weighted_total >= 45:
        verdict = "REVISE"
    else:
        verdict = "REJECT"

    return weighted_total, verdict, breakdown


def load_hypotheses() -> list[dict]:
    if not os.path.isdir(HYPO_DIR):
        return []
    results = []
    for fn in sorted(os.listdir(HYPO_DIR)):
        if not fn.endswith(".yaml"):
            continue
        with open(os.path.join(HYPO_DIR, fn)) as f:
            h = yaml.safe_load(f)
            h["_filename"] = fn
            results.append(h)
    return results


def update_hypothesis_score(h: dict, score: int, verdict: str, breakdown: dict) -> None:
    path = os.path.join(HYPO_DIR, h["_filename"])
    h_clean = {k: v for k, v in h.items() if not k.startswith("_")}
    h_clean["confidence"] = score
    h_clean["status"] = verdict
    h_clean["score_breakdown"] = breakdown
    h_clean["last_reviewed"] = datetime.now().strftime("%Y-%m-%d")
    with open(path, "w") as f:
        yaml.dump(h_clean, f, default_flow_style=False, allow_unicode=True)


def main() -> None:
    print("Edge Pipeline — Strategy Reviewer")
    print()

    hypos = load_hypotheses()
    if not hypos:
        print("No hypotheses found. Run synthesize_edge.py first.")
        sys.exit(0)

    scored = []
    for h in hypos:
        score, verdict, breakdown = score_hypothesis(h)
        update_hypothesis_score(h, score, verdict, breakdown)
        scored.append((score, verdict, h))

    scored.sort(key=lambda x: x[0], reverse=True)

    print(f"{'Name':<35} {'Score':>5} {'Verdict':<8} Thesis")
    print("-" * 90)
    for score, verdict, h in scored:
        verdict_icon = {"PASS": "✓", "REVISE": "~", "REJECT": "✗"}.get(verdict, "?")
        name = h.get("name", "?")[:34]
        thesis = h.get("thesis", "")[:50]
        print(f"{name:<35} {score:>4}%  {verdict_icon} {verdict:<6} {thesis}")

    print()
    passing = [(s, v, h) for s, v, h in scored if v == "PASS"]
    if passing:
        print(f"PASS ({len(passing)}) — Ready for backtesting:")
        for s, v, h in passing:
            name = h.get("name")
            criteria = h.get("testable_criteria", {})
            sig = criteria.get("signal", "?")
            hold = criteria.get("hold", "?")
            print(f"  {name}")
            print(f"    Signal: {sig}")
            print(f"    Hold:   {hold}")

    revise = [(s, v, h) for s, v, h in scored if v == "REVISE"]
    if revise:
        print(f"\nREVISE ({len(revise)}) — Need clearer rules before testing:")
        for s, v, h in revise:
            print(f"  {h.get('name')} ({s}%)")


if __name__ == "__main__":
    main()
