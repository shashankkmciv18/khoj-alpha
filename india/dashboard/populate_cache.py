#!/usr/bin/env python3
"""
Bulk-populate SQLite price cache for all Nifty 500 stocks.
Run once before first scan: python3 populate_cache.py
Subsequent runs skip already-fresh symbols.
"""

import sys
import time
from pathlib import Path

_HERE = Path(__file__).parent
_VCP = _HERE.parent / "skills" / "vcp-screener" / "scripts"
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_VCP))

from price_cache import PriceCache, _last_trading_day
from nse_universe import get_nifty500_symbols

try:
    import yfinance as yf
except ImportError:
    print("ERROR: yfinance not installed. Run: pip install yfinance")
    sys.exit(1)


def fetch_and_store(symbols: list, cache: PriceCache, batch_size: int = 50) -> dict:
    total = len(symbols)
    stored = 0
    skipped = 0
    failed = 0

    print(f"\nPopulating cache for {total} symbols in batches of {batch_size}")
    print(f"Last trading day: {_last_trading_day()}\n")

    n_batches = (total - 1) // batch_size + 1
    for i in range(0, total, batch_size):
        batch = symbols[i : i + batch_size]
        stale = [s for s in batch if not cache.is_fresh(s)]
        fresh_count = len(batch) - len(stale)
        skipped += fresh_count

        batch_num = i // batch_size + 1
        if not stale:
            print(f"  [{batch_num}/{n_batches}] all {len(batch)} fresh — skipped")
            continue

        print(
            f"  [{batch_num}/{n_batches}] fetching {len(stale)}"
            + (f" (skip {fresh_count} fresh)" if fresh_count else "")
            + " ...",
            end=" ",
            flush=True,
        )
        t0 = time.time()

        try:
            joined = " ".join(stale)
            df = yf.download(
                joined,
                period="1y",
                progress=False,
                group_by="ticker",
                auto_adjust=True,
                threads=True,
            )
            elapsed = time.time() - t0
            single = len(stale) == 1

            for sym in stale:
                try:
                    if single:
                        sym_close = df["Close"].dropna()
                        sym_open  = df["Open"].dropna()
                        sym_high  = df["High"].dropna()
                        sym_low   = df["Low"].dropna()
                        sym_vol   = df["Volume"].dropna()
                    else:
                        if sym not in df.columns.get_level_values(0):
                            failed += 1
                            continue
                        sym_close = df[sym]["Close"].dropna()
                        sym_open  = df[sym]["Open"].dropna()
                        sym_high  = df[sym]["High"].dropna()
                        sym_low   = df[sym]["Low"].dropna()
                        sym_vol   = df[sym]["Volume"].dropna()

                    if sym_close.empty:
                        failed += 1
                        continue

                    records = []
                    for idx in sym_close.index:
                        c = float(sym_close[idx])
                        if c != c:
                            continue
                        records.append({
                            "date":   idx.strftime("%Y-%m-%d"),
                            "open":   float(sym_open[idx]) if idx in sym_open.index else c,
                            "high":   float(sym_high[idx]) if idx in sym_high.index else c,
                            "low":    float(sym_low[idx])  if idx in sym_low.index  else c,
                            "close":  c,
                            "volume": int(sym_vol[idx]) if idx in sym_vol.index else 0,
                        })

                    records.sort(key=lambda x: x["date"], reverse=True)
                    cache.upsert_history(sym, records)
                    stored += 1
                except Exception as e:
                    print(f"\n    WARN {sym}: {e}")
                    failed += 1

            print(f"done ({elapsed:.1f}s)")
        except Exception as e:
            print(f"FAILED: {e}")
            failed += len(stale)

    return {"stored": stored, "skipped": skipped, "failed": failed}


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Populate NSE price cache")
    parser.add_argument("--symbols", nargs="+", help="Override: specific symbols only")
    parser.add_argument("--batch-size", type=int, default=50)
    args = parser.parse_args()

    cache = PriceCache()
    before = cache.stats()
    print(f"Cache before: {before['symbols_cached']} symbols, {before['total_rows']} rows")

    symbols = args.symbols if args.symbols else get_nifty500_symbols()
    print(f"Target: {len(symbols)} symbols")

    result = fetch_and_store(symbols, cache, batch_size=args.batch_size)

    after = cache.stats()
    print(f"\n=== Done ===")
    print(f"Stored: {result['stored']}  Skipped (fresh): {result['skipped']}  Failed: {result['failed']}")
    print(f"Cache after: {after['symbols_cached']} symbols, {after['total_rows']} rows")
    print(f"Last synced: {after['last_synced']}")


if __name__ == "__main__":
    main()
