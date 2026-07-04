#!/usr/bin/env python3
"""NSE universe loader for Nifty 500 stocks."""

import sys
from typing import Optional

HARDCODED_NIFTY500 = [
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS", "ICICIBANK.NS",
    "HINDUNILVR.NS", "ITC.NS", "SBIN.NS", "BAJFINANCE.NS", "BHARTIARTL.NS",
    "KOTAKBANK.NS", "LT.NS", "AXISBANK.NS", "ASIANPAINT.NS", "MARUTI.NS",
    "SUNPHARMA.NS", "ULTRACEMCO.NS", "WIPRO.NS", "TITAN.NS", "POWERGRID.NS",
    "NTPC.NS", "NESTLEIND.NS", "TECHM.NS", "HCLTECH.NS", "BAJAJFINSV.NS",
    "DRREDDY.NS", "CIPLA.NS", "DIVISLAB.NS", "ADANIPORTS.NS", "TATAMOTORS.NS",
    "JSWSTEEL.NS", "ONGC.NS", "TATASTEEL.NS", "M&M.NS", "INDUSINDBK.NS",
    "BAJAJ-AUTO.NS", "GRASIM.NS", "HINDALCO.NS", "BPCL.NS", "COALINDIA.NS",
    "HEROMOTOCO.NS", "EICHERMOT.NS", "APOLLOHOSP.NS", "DABUR.NS", "PIDILITIND.NS",
    "SBILIFE.NS", "ICICIPRULI.NS", "HDFCLIFE.NS", "BRITANNIA.NS", "GODREJCP.NS",
    "LUPIN.NS", "BIOCON.NS", "TORNTPHARM.NS", "MUTHOOTFIN.NS", "SHREECEM.NS",
    "AMBUJACEM.NS", "ACC.NS", "VEDL.NS", "SAIL.NS", "NMDC.NS",
    "NATIONALUM.NS", "WELCORP.NS", "GRANULES.NS", "RRKABEL.NS", "MOTHERSON.NS",
    "PFC.NS", "RECLTD.NS", "IRFC.NS", "IRCTC.NS", "POLYCAB.NS",
    "HAVELLS.NS", "CROMPTON.NS", "VOLTAS.NS", "WHIRLPOOL.NS", "HONASA.NS",
    "ZENTEC.NS", "LAURUSLABS.NS", "BANDHANBNK.NS", "UNIONBANK.NS", "SHRIRAMFIN.NS",
    "FEDERALBNK.NS", "IDFCFIRSTB.NS", "RBLBANK.NS", "GLENMARK.NS", "ALKEM.NS",
    "AUROPHARMA.NS", "SYNGENE.NS", "ABBOTINDIA.NS", "PFIZER.NS", "GLAXO.NS",
    "CHOLAFIN.NS", "BAJAJHFL.NS", "LTFH.NS", "CANFINHOME.NS", "LICHSGFIN.NS",
    "POONAWALLA.NS", "ANGELONE.NS", "NUVOCO.NS", "DELHIVERY.NS", "ZOMATO.NS",
    "PAYTM.NS", "NYKAA.NS", "POLICYBZR.NS", "MAPMYINDIA.NS",
]


def get_nifty500_symbols() -> list[str]:
    """Return Nifty 500 symbols with .NS suffix for yfinance.

    Attempts to fetch the live NSE list; falls back to the hardcoded set.
    """
    try:
        import io
        import urllib.request

        url = "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv"
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive",
        }
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read()
            encoding = resp.headers.get("Content-Encoding", "")
            if encoding == "gzip" or raw[:2] == b"\x1f\x8b":
                import gzip
                raw = gzip.decompress(raw)
            content = raw.decode("utf-8")

        import csv

        reader = csv.DictReader(io.StringIO(content))
        symbols = []
        for row in reader:
            sym = row.get("Symbol", "").strip()
            if sym:
                sym_ns = sym if sym.endswith(".NS") else f"{sym}.NS"
                symbols.append(sym_ns)

        if len(symbols) >= 100:
            print(f"  Fetched {len(symbols)} Nifty 500 symbols from NSE")
            return symbols

    except Exception as exc:
        print(f"  NSE symbol fetch failed ({exc}), using hardcoded list", file=sys.stderr)

    print(f"  Using hardcoded list ({len(HARDCODED_NIFTY500)} symbols)")
    return list(HARDCODED_NIFTY500)


def strip_ns(symbol: str) -> str:
    """Return symbol without .NS suffix for display."""
    return symbol.replace(".NS", "")
