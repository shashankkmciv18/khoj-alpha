#!/usr/bin/env python3
"""NSE market breadth data collector using yfinance."""

import sys
from datetime import datetime, timedelta
from typing import Optional

import yfinance as yf

NIFTY500_SAMPLE = [
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS", "ICICIBANK.NS",
    "HINDUNILVR.NS", "ITC.NS", "SBIN.NS", "BAJFINANCE.NS", "BHARTIARTL.NS",
    "KOTAKBANK.NS", "LT.NS", "AXISBANK.NS", "ASIANPAINT.NS", "MARUTI.NS",
    "SUNPHARMA.NS", "ULTRACEMCO.NS", "WIPRO.NS", "TITAN.NS", "POWERGRID.NS",
    "NTPC.NS", "TECHM.NS", "HCLTECH.NS", "BAJAJFINSV.NS", "DRREDDY.NS",
    "CIPLA.NS", "DIVISLAB.NS", "TATAMOTORS.NS", "JSWSTEEL.NS", "TATASTEEL.NS",
    "HINDALCO.NS", "BPCL.NS", "COALINDIA.NS", "HEROMOTOCO.NS", "EICHERMOT.NS",
    "APOLLOHOSP.NS", "DABUR.NS", "PIDILITIND.NS", "SBILIFE.NS", "HDFCLIFE.NS",
    "BRITANNIA.NS", "LUPIN.NS", "BIOCON.NS", "TORNTPHARM.NS", "SHREECEM.NS",
    "VEDL.NS", "SAIL.NS", "NMDC.NS", "BANDHANBNK.NS", "UNIONBANK.NS",
]


def _df_to_bars(df, symbol: str) -> list[dict]:
    """Convert yfinance DataFrame to list of OHLCV dicts, most-recent-first."""
    if df is None or df.empty:
        return []
    bars = []
    for ts, row in df.iterrows():
        try:
            bars.append({
                "date": ts.strftime("%Y-%m-%d"),
                "open": float(row["Open"]),
                "high": float(row["High"]),
                "low": float(row["Low"]),
                "close": float(row["Close"]),
                "volume": int(row["Volume"]),
            })
        except Exception:
            continue
    bars.sort(key=lambda x: x["date"], reverse=True)
    return bars


def _sma(prices: list[float], period: int) -> Optional[float]:
    if len(prices) < period:
        return None
    return sum(prices[:period]) / period


class IndiaBreadthCollector:
    def get_nifty_components_data(self, days: int = 260) -> dict[str, list[dict]]:
        """Fetch OHLCV for representative Nifty 500 stocks. Returns {symbol: [bars...]}."""
        period_str = f"{days + 30}d"
        result: dict[str, list[dict]] = {}

        # batch download
        try:
            raw = yf.download(
                NIFTY500_SAMPLE,
                period=period_str,
                progress=False,
                group_by="ticker",
                auto_adjust=True,
                threads=True,
            )
        except Exception as e:
            print(f"WARN: batch download failed: {e}", file=sys.stderr)
            return result

        for sym in NIFTY500_SAMPLE:
            try:
                if len(NIFTY500_SAMPLE) == 1:
                    df = raw
                else:
                    df = raw[sym] if sym in raw.columns.get_level_values(0) else None
                bars = _df_to_bars(df, sym)
                if bars:
                    result[sym] = bars
            except Exception as e:
                print(f"WARN: {sym} parse failed: {e}", file=sys.stderr)

        return result

    def get_index_history(self, symbol: str = "^NSEI", days: int = 260) -> list[dict]:
        """Fetch index OHLCV history, most-recent-first."""
        try:
            ticker = yf.Ticker(symbol)
            df = ticker.history(period=f"{days + 30}d", auto_adjust=True)
            return _df_to_bars(df, symbol)
        except Exception as e:
            print(f"WARN: index {symbol} fetch failed: {e}", file=sys.stderr)
            return []

    def compute_breadth_metrics(
        self,
        components_data: dict[str, list[dict]],
        as_of_date: Optional[str] = None,
    ) -> dict:
        """Compute breadth metrics from component OHLCV data."""
        above_200 = 0
        above_50 = 0
        above_20 = 0
        new_highs = 0
        new_lows = 0
        analyzed = 0

        for sym, bars in components_data.items():
            if not bars or len(bars) < 20:
                continue

            # optionally slice to as_of_date
            if as_of_date:
                bars = [b for b in bars if b["date"] <= as_of_date]
            if not bars:
                continue

            closes = [b["close"] for b in bars]
            current = closes[0]
            analyzed += 1

            sma200 = _sma(closes, 200)
            sma50 = _sma(closes, 50)
            sma20 = _sma(closes, 20)

            if sma200 and current > sma200:
                above_200 += 1
            if sma50 and current > sma50:
                above_50 += 1
            if sma20 and current > sma20:
                above_20 += 1

            # 52w high/low: use up to 252 bars
            window_52w = closes[:252]
            if window_52w:
                high_52w = max(window_52w)
                low_52w = min(window_52w)
                if current >= high_52w * 0.98:
                    new_highs += 1
                if current <= low_52w * 1.02:
                    new_lows += 1

        pct_200 = (above_200 / analyzed * 100) if analyzed else 0.0
        pct_50 = (above_50 / analyzed * 100) if analyzed else 0.0
        pct_20 = (above_20 / analyzed * 100) if analyzed else 0.0
        total_hl = new_highs + new_lows
        hi_lo_ratio = (new_highs / total_hl) if total_hl > 0 else 0.5

        return {
            "pct_above_200ma": round(pct_200, 2),
            "pct_above_50ma": round(pct_50, 2),
            "pct_above_20ma": round(pct_20, 2),
            "new_highs_52w": new_highs,
            "new_lows_52w": new_lows,
            "hi_lo_ratio": round(hi_lo_ratio, 3),
            "stocks_analyzed": analyzed,
        }
