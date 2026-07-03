#!/usr/bin/env python3
"""
Edge Pipeline — Stage 2+3: Pattern Synthesizer + Hypothesis Generator.
Groups observations by category/tag, promotes clusters to hypotheses.
No LLM required — template-based pattern matching.
"""

import os
import sys
from collections import defaultdict
from datetime import datetime

try:
    import yaml
except ImportError:
    print("pip install pyyaml", file=sys.stderr)
    sys.exit(1)

BASE = os.path.join(os.path.dirname(__file__), "..", "state", "edge")
OBSERVE_DIR = os.path.join(BASE, "observations")
HYPO_DIR = os.path.join(BASE, "hypotheses")

MIN_CLUSTER_SIZE = 2  # min observations to form a hypothesis

# Pre-seeded India-specific hypotheses
SEEDED_HYPOTHESES = [
    {
        "name": "fo_expiry_drift",
        "thesis": "NSE weekly Thursday F&O expiry creates forced short-covering. VCPs near expiry week may breakout sharper on Thursday.",
        "category": "nse_microstructure",
        "tags": ["fno", "expiry", "thursday", "vcp"],
        "edge_type": "structural",
        "testable_criteria": {
            "signal": "VCP breakout occurs Mon–Wed before expiry Thursday",
            "hold": "Hold through Thursday 3pm",
            "exit": "Exit at close Thursday or if stop hit",
            "backtest_years": 3,
            "min_samples": 20,
        },
        "status": "HYPOTHESIS",
        "confidence": 0,
        "notes": "NSE weekly options expiry every Thursday. F&O rollover pressure creates directional moves.",
    },
    {
        "name": "fii_dii_divergence",
        "thesis": "When FII net sell but DII net buy, PSU/midcap sectors outperform. Detectable from NSE provisional flow data.",
        "category": "regime_signal",
        "tags": ["fii", "dii", "flow", "psu", "midcap"],
        "edge_type": "flow",
        "testable_criteria": {
            "signal": "FII net < -500cr AND DII net > +500cr for 3 consecutive days",
            "hold": "5–10 days",
            "universe": "PSU banks, infra, defence",
            "backtest_years": 3,
            "min_samples": 15,
        },
        "status": "HYPOTHESIS",
        "confidence": 0,
        "notes": "NSE publishes FII/DII daily provisional data. Can scrape from NSEIndia.",
    },
    {
        "name": "post_budget_sector_surge",
        "thesis": "Budget allocations create 2–4 week momentum in beneficiary sectors (infra, defence, capex, agriculture).",
        "category": "macro_cross_asset",
        "tags": ["budget", "sector", "seasonal", "momentum"],
        "edge_type": "seasonal",
        "testable_criteria": {
            "signal": "Budget day +1 to +10 in beneficiary sector stocks",
            "hold": "15–20 trading days",
            "universe": "L&T, HAL, BHEL, SAIL, NMDC for infra/defence/metals",
            "backtest_years": 10,
            "min_samples": 10,
        },
        "status": "HYPOTHESIS",
        "confidence": 0,
        "notes": "Indian budget announced Feb 1 annually. Large fiscal allocations move sector prices.",
    },
    {
        "name": "pead_india_amplified",
        "thesis": "Post-earnings drift in India is larger and longer than US markets. 2–10 day window after Q results surprise worth holding.",
        "category": "earnings_reaction",
        "tags": ["pead", "earnings", "drift", "quarterly"],
        "edge_type": "behavioral",
        "testable_criteria": {
            "signal": "Gap-up > 5% on results day with 3x+ volume",
            "hold": "5–10 days",
            "filter": "Gap must not reverse in first 2 hours",
            "backtest_years": 3,
            "min_samples": 30,
        },
        "status": "HYPOTHESIS",
        "confidence": 0,
        "notes": "India has less analyst coverage per stock than US. Underreaction to earnings is amplified.",
    },
    {
        "name": "monsoon_sector_rotation",
        "thesis": "June–September monsoon season: FMCG, agri, rural-focused stocks outperform. Recurring seasonal breadth pattern.",
        "category": "sector_rotation",
        "tags": ["monsoon", "seasonal", "fmcg", "agri", "rural"],
        "edge_type": "seasonal",
        "testable_criteria": {
            "signal": "Enter June 1 in FMCG/agri sector ETF proxy",
            "hold": "Through September 30",
            "universe": "HUL, ITC, Dabur, Marico, Tata Consumer, Britannia",
            "backtest_years": 10,
            "min_samples": 10,
        },
        "status": "HYPOTHESIS",
        "confidence": 0,
        "notes": "Rural demand surge from good monsoon benefits FMCG. Poor monsoon does the opposite.",
    },
]


def load_observations() -> list[dict]:
    if not os.path.isdir(OBSERVE_DIR):
        return []
    results = []
    for fn in sorted(os.listdir(OBSERVE_DIR)):
        if not fn.endswith(".yaml"):
            continue
        with open(os.path.join(OBSERVE_DIR, fn)) as f:
            results.append(yaml.safe_load(f))
    return results


def load_existing_hypotheses() -> dict:
    if not os.path.isdir(HYPO_DIR):
        return {}
    existing = {}
    for fn in os.listdir(HYPO_DIR):
        if not fn.endswith(".yaml"):
            continue
        with open(os.path.join(HYPO_DIR, fn)) as f:
            h = yaml.safe_load(f)
            existing[h.get("name")] = fn
    return existing


def cluster_observations(observations: list[dict]) -> list[dict]:
    by_category: dict[str, list] = defaultdict(list)
    by_tag: dict[str, list] = defaultdict(list)

    for obs in observations:
        if obs.get("promoted"):
            continue
        by_category[obs["category"]].append(obs)
        for tag in obs.get("tags", []):
            by_tag[tag].append(obs)

    clusters = []

    for cat, obs_list in by_category.items():
        if len(obs_list) >= MIN_CLUSTER_SIZE:
            obs_ids = [o["id"] for o in obs_list]
            tags = []
            for o in obs_list:
                tags.extend(o.get("tags", []))
            clusters.append({
                "name": f"cluster_{cat}_{datetime.now().strftime('%Y%m%d')}",
                "thesis": f"Cluster of {len(obs_list)} observations in '{cat}' — review and refine manually",
                "category": cat,
                "tags": list(set(tags)),
                "source_observation_ids": obs_ids,
                "status": "HYPOTHESIS",
                "confidence": 0,
                "edge_type": "observed_cluster",
            })

    for tag, obs_list in by_tag.items():
        if len(obs_list) >= MIN_CLUSTER_SIZE + 1:
            obs_ids = [o["id"] for o in obs_list]
            clusters.append({
                "name": f"cluster_tag_{tag}_{datetime.now().strftime('%Y%m%d')}",
                "thesis": f"Tag cluster: {len(obs_list)} observations tagged '{tag}' — potential pattern",
                "category": obs_list[0]["category"],
                "tags": [tag],
                "source_observation_ids": obs_ids,
                "status": "HYPOTHESIS",
                "confidence": 0,
                "edge_type": "tag_cluster",
            })

    return clusters


def save_hypotheses(hypos: list[dict], existing: dict) -> int:
    os.makedirs(HYPO_DIR, exist_ok=True)
    saved = 0
    for h in hypos:
        name = h["name"]
        if name in existing:
            continue
        fn = f"{name}.yaml"
        h["created_at"] = datetime.now().strftime("%Y-%m-%d")
        with open(os.path.join(HYPO_DIR, fn), "w") as f:
            yaml.dump(h, f, default_flow_style=False, allow_unicode=True)
        saved += 1
    return saved


def mark_promoted(obs_ids: list[str]) -> None:
    if not os.path.isdir(OBSERVE_DIR):
        return
    for fn in os.listdir(OBSERVE_DIR):
        if not fn.endswith(".yaml"):
            continue
        fid = fn.replace(".yaml", "")
        if fid in obs_ids:
            path = os.path.join(OBSERVE_DIR, fn)
            with open(path) as f:
                rec = yaml.safe_load(f)
            rec["promoted"] = True
            with open(path, "w") as f:
                yaml.dump(rec, f, default_flow_style=False, allow_unicode=True)


def main() -> None:
    print("Edge Pipeline — Synthesizer")
    print()

    existing = load_existing_hypotheses()

    # Seed pre-built hypotheses
    seeded = save_hypotheses(SEEDED_HYPOTHESES, existing)
    if seeded > 0:
        print(f"Seeded {seeded} pre-built India hypotheses.")
        existing = load_existing_hypotheses()

    # Process user observations
    observations = load_observations()
    unpromoted = [o for o in observations if not o.get("promoted")]
    print(f"Observations: {len(observations)} total, {len(unpromoted)} unpromoted")

    if unpromoted:
        clusters = cluster_observations(unpromoted)
        if clusters:
            saved = save_hypotheses(clusters, existing)
            all_ids = [obs_id for c in clusters for obs_id in c.get("source_observation_ids", [])]
            mark_promoted(all_ids)
            print(f"Promoted {saved} new clusters to hypotheses.")
        else:
            print("No clusters large enough to promote (need ≥ 2 observations per category/tag).")

    # Summary
    final_existing = load_existing_hypotheses()
    print(f"\nTotal hypotheses: {len(final_existing)}")
    print("Run review_edge.py to score and prioritize.")

    for fn in sorted(final_existing.values()):
        path = os.path.join(HYPO_DIR, fn)
        with open(path) as f:
            h = yaml.safe_load(f)
        status = h.get("status", "?")
        name = h.get("name", fn)
        thesis = h.get("thesis", "")[:70]
        print(f"  [{status}] {name} — {thesis}")


if __name__ == "__main__":
    main()
