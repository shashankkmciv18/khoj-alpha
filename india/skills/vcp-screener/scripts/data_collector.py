#!/usr/bin/env python3
"""NSE data collector using yfinance, returning FMP-compatible format."""

import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

try:
    import yfinance as yf
except ImportError:
    print("ERROR: yfinance not installed. Run: pip install yfinance", file=sys.stderr)
    raise

_DASH = Path(__file__).parent.parent.parent.parent / "dashboard"
sys.path.insert(0, str(_DASH))
try:
    from price_cache import PriceCache as _PriceCache
    _disk_cache: Optional["_PriceCache"] = _PriceCache()
except Exception:
    _disk_cache = None


class NSEDataCollector:
    """Fetches NSE stock data via yfinance in FMP-compatible format."""

    def __init__(self) -> None:
        self._hist_cache: dict[str, list[dict]] = {}
        self._quote_cache: dict[str, dict] = {}
        self._api_calls: int = 0

    def get_historical_prices(self, symbol: str, days: int = 260) -> dict:
        """Return OHLCV history in FMP format, most-recent-first."""
        cache_key = f"{symbol}:{days}"
        if cache_key in self._hist_cache:
            return {"historical": self._hist_cache[cache_key]}

        # Check persistent disk cache before hitting Yahoo
        if _disk_cache and _disk_cache.is_fresh(symbol):
            rows = _disk_cache.get_history(symbol, days)
            if rows:
                self._hist_cache[cache_key] = rows
                return {"historical": rows}

        try:
            period_days = days + 60
            ticker = yf.Ticker(symbol)
            df = ticker.history(period=f"{period_days}d", auto_adjust=True)
            self._api_calls += 1

            if df is None or df.empty:
                print(f"  WARN: no data for {symbol}", file=sys.stderr)
                return {}

            records: list[dict] = []
            for idx, row in df.iterrows():
                date_str = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
                records.append(
                    {
                        "date": date_str,
                        "open": float(row["Open"]),
                        "high": float(row["High"]),
                        "low": float(row["Low"]),
                        "close": float(row["Close"]),
                        "volume": int(row["Volume"]),
                    }
                )

            # Drop bars with NaN OHLC (partial intraday bar, no-trade day)
            records = [r for r in records if r["close"] == r["close"] and r["open"] == r["open"]]
            records.sort(key=lambda x: x["date"], reverse=True)
            records = records[:days]

            self._hist_cache[cache_key] = records
            if _disk_cache and records:
                _disk_cache.upsert_history(symbol, records)
            return {"historical": records}

        except Exception as exc:
            print(f"  WARN: history fetch failed for {symbol}: {exc}", file=sys.stderr)
            return {}

    def get_batch_quotes(self, symbols: list[str]) -> dict[str, dict]:
        """Return quote dict keyed by symbol in FMP-compatible format."""
        result: dict[str, dict] = {}

        # Serve fresh symbols directly from disk cache (no Yahoo call needed)
        need_fetch = []
        for sym in symbols:
            if sym in self._quote_cache:
                result[sym] = self._quote_cache[sym]
            elif _disk_cache and _disk_cache.is_fresh(sym):
                q = self._quote_from_cache(sym)
                if q:
                    self._quote_cache[sym] = q
                    result[sym] = q
                else:
                    need_fetch.append(sym)
            else:
                need_fetch.append(sym)

        chunk_size = 50
        for i in range(0, len(need_fetch), chunk_size):
            chunk = need_fetch[i : i + chunk_size]
            self._fetch_quote_chunk(chunk, result)

        return result

    def _quote_from_cache(self, symbol: str) -> Optional[dict]:
        """Build a quote dict from cached OHLCV rows — no API call."""
        try:
            rows = _disk_cache.get_history(symbol, 252)  # type: ignore[union-attr]
            if not rows:
                return None
            price    = rows[0]["close"]
            year_high = max(r["high"] for r in rows if r["high"])
            year_low  = min(r["low"]  for r in rows if r["low"] and r["low"] > 0)
            last_vol  = rows[0]["volume"] or 0
            avg_vol   = int(sum(r["volume"] or 0 for r in rows[:50]) / min(50, len(rows)))
            return {
                "price":     price,
                "yearHigh":  year_high,
                "yearLow":   year_low,
                "volume":    last_vol,
                "avgVolume": avg_vol,
                "marketCap": 0,  # not in OHLCV; pre-filter doesn't require it
            }
        except Exception:
            return None

    def _fetch_quote_chunk(self, symbols: list[str], result: dict[str, dict]) -> None:
        cached = [s for s in symbols if s in self._quote_cache]
        uncached = [s for s in symbols if s not in self._quote_cache]

        for sym in cached:
            result[sym] = self._quote_cache[sym]

        if not uncached:
            return

        try:
            joined = " ".join(uncached)
            df = yf.download(
                joined,
                period="1y",
                progress=False,
                group_by="ticker",
                auto_adjust=True,
                threads=True,
            )
            self._api_calls += 1
        except Exception as exc:
            print(f"  WARN: batch quote fetch failed: {exc}", file=sys.stderr)
            return

        for sym in uncached:
            try:
                quote = self._extract_quote(sym, df, len(uncached) == 1)
                if quote:
                    self._quote_cache[sym] = quote
                    result[sym] = quote
            except Exception as exc:
                print(f"  WARN: quote extraction failed for {sym}: {exc}", file=sys.stderr)

    def _extract_quote(self, symbol: str, df, single_ticker: bool) -> Optional[dict]:
        try:
            if single_ticker:
                close_col = "Close"
                high_col = "High"
                low_col = "Low"
                vol_col = "Volume"
                sym_df_close = df[close_col].dropna()
                sym_df_high = df[high_col].dropna()
                sym_df_low = df[low_col].dropna()
                sym_df_vol = df[vol_col].dropna()
            else:
                if symbol not in df.columns.get_level_values(0):
                    return None
                sym_df_close = df[symbol]["Close"].dropna()
                sym_df_high = df[symbol]["High"].dropna()
                sym_df_low = df[symbol]["Low"].dropna()
                sym_df_vol = df[symbol]["Volume"].dropna()

            if sym_df_close.empty:
                return None

            price = float(sym_df_close.iloc[-1])
            year_high = float(sym_df_high.max())
            year_low = float(sym_df_low.min())
            last_volume = int(sym_df_vol.iloc[-1]) if not sym_df_vol.empty else 0
            avg_volume = int(sym_df_vol.mean()) if not sym_df_vol.empty else 0

            ticker_obj = yf.Ticker(symbol)
            info = ticker_obj.fast_info
            market_cap = getattr(info, "market_cap", 0) or 0

            return {
                "price": price,
                "yearHigh": year_high,
                "yearLow": year_low,
                "volume": last_volume,
                "avgVolume": avg_volume,
                "marketCap": float(market_cap),
            }
        except Exception:
            return None

    def get_api_stats(self) -> dict:
        return {
            "api_calls_made": self._api_calls,
            "cache_entries": len(self._hist_cache) + len(self._quote_cache),
        }


def fetch_historical(symbol: str, days: int = 260) -> list[dict]:
    """Convenience wrapper — returns bare list of OHLCV dicts, most-recent-first."""
    collector = NSEDataCollector()
    data = collector.get_historical_prices(symbol, days=days)
    return data.get("historical", [])
