#!/usr/bin/env python3
"""
Edge Pipeline — Stage 1: Observation Collector.
Records trading observations to state/edge/observations/ as YAML.
Stage 2 (synthesize_edge.py) promotes patterns to hypotheses.
"""

import argparse
import os
import sys
from datetime import datetime

try:
    import yaml
except ImportError:
    print("pip install pyyaml", file=sys.stderr)
    sys.exit(1)

OBSERVE_DIR = os.path.join(os.path.dirname(__file__), "..", "state", "edge", "observations")
HYPO_DIR = os.path.join(os.path.dirname(__file__), "..", "state", "edge", "hypotheses")

CATEGORIES = [
    "breakout_timing",
    "volume_pattern",
    "sector_rotation",
    "regime_signal",
    "earnings_reaction",
    "macro_cross_asset",
    "nse_microstructure",
    "other",
]


def add_observation(text: str, category: str, tags: list[str], source: str) -> str:
    os.makedirs(OBSERVE_DIR, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    slug = text[:40].lower().replace(" ", "_").replace("/", "_")
    slug = "".join(c for c in slug if c.isalnum() or c == "_")
    filename = f"{ts}_{slug}.yaml"
    path = os.path.join(OBSERVE_DIR, filename)
    record = {
        "id": filename.replace(".yaml", ""),
        "date": datetime.now().strftime("%Y-%m-%d"),
        "category": category,
        "observation": text,
        "tags": tags,
        "source": source,
        "promoted": False,
    }
    with open(path, "w") as f:
        yaml.dump(record, f, default_flow_style=False, allow_unicode=True)
    return path


def list_observations(category: str = None, promoted: bool = None) -> list[dict]:
    if not os.path.isdir(OBSERVE_DIR):
        return []
    results = []
    for fn in sorted(os.listdir(OBSERVE_DIR)):
        if not fn.endswith(".yaml"):
            continue
        with open(os.path.join(OBSERVE_DIR, fn)) as f:
            rec = yaml.safe_load(f)
        if category and rec.get("category") != category:
            continue
        if promoted is not None and rec.get("promoted") != promoted:
            continue
        results.append(rec)
    return results


def list_hypotheses() -> list[dict]:
    if not os.path.isdir(HYPO_DIR):
        return []
    results = []
    for fn in sorted(os.listdir(HYPO_DIR)):
        if not fn.endswith(".yaml"):
            continue
        with open(os.path.join(HYPO_DIR, fn)) as f:
            results.append(yaml.safe_load(f))
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Edge Pipeline — Observation Collector")
    sub = parser.add_subparsers(dest="cmd")

    add_p = sub.add_parser("add", help="Record a new observation")
    add_p.add_argument("text", help="Observation text")
    add_p.add_argument("--category", choices=CATEGORIES, default="other")
    add_p.add_argument("--tags", nargs="+", default=[])
    add_p.add_argument("--source", default="manual")

    sub.add_parser("list", help="List observations")
    list_p = sub.add_parser("list", help="List observations")
    list_p.add_argument("--category", choices=CATEGORIES)
    list_p.add_argument("--unpromoted", action="store_true")

    sub.add_parser("hypotheses", help="List hypotheses")

    args = parser.parse_args()

    if args.cmd == "add":
        path = add_observation(args.text, args.category, args.tags, args.source)
        print(f"Saved: {path}")

    elif args.cmd == "list":
        obs = list_observations(
            category=getattr(args, "category", None),
            promoted=False if getattr(args, "unpromoted", False) else None,
        )
        if not obs:
            print("No observations found.")
            return
        for o in obs:
            prom = "[PROMOTED]" if o.get("promoted") else ""
            print(f"  {o['date']}  [{o['category']}]  {o['observation'][:80]}  {prom}")

    elif args.cmd == "hypotheses":
        hypos = list_hypotheses()
        if not hypos:
            print("No hypotheses yet. Run synthesize_edge.py.")
            return
        for h in hypos:
            print(f"  [{h.get('status','?')}] {h.get('name','?')} — {h.get('thesis','')[:80]}")

    else:
        # Interactive mode
        print("Edge Pipeline — Observation Recorder")
        print(f"Categories: {', '.join(CATEGORIES)}")
        print()
        text = input("Observation: ").strip()
        if not text:
            return
        print(f"Category [{'/'.join(CATEGORIES)}] (default: other): ", end="")
        cat = input().strip() or "other"
        if cat not in CATEGORIES:
            cat = "other"
        tags_raw = input("Tags (space-separated, optional): ").strip()
        tags = tags_raw.split() if tags_raw else []
        path = add_observation(text, cat, tags, "interactive")
        print(f"\nSaved: {path}")
        print("Run synthesize_edge.py to promote patterns to hypotheses.")


if __name__ == "__main__":
    main()
