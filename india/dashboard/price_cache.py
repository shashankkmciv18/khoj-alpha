#!/usr/bin/env python3
"""Shared SQLite price cache for all India screeners."""

import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

_DB_PATH = Path(__file__).parent.parent / "data" / "price_cache.db"


def _last_trading_day() -> date:
    """Last completed NSE trading day (weekday only; no holiday list)."""
    ist_now = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    d = ist_now.date()
    # If market not yet closed (before 15:30 IST) step back one day
    market_close = ist_now.replace(hour=15, minute=30, second=0, microsecond=0)
    if ist_now < market_close:
        d -= timedelta(days=1)
    # Walk to last weekday
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


class PriceCache:
    def __init__(self, db_path: Path = _DB_PATH) -> None:
        self.db = db_path
        self._ensure_schema()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db, timeout=30)
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _ensure_schema(self) -> None:
        self.db.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as cx:
            cx.execute("""
                CREATE TABLE IF NOT EXISTS ohlcv (
                    symbol  TEXT NOT NULL,
                    date    TEXT NOT NULL,
                    open    REAL,
                    high    REAL,
                    low     REAL,
                    close   REAL,
                    volume  INTEGER,
                    PRIMARY KEY (symbol, date)
                )
            """)
            cx.execute("""
                CREATE TABLE IF NOT EXISTS sync_log (
                    symbol      TEXT PRIMARY KEY,
                    last_synced TEXT,
                    row_count   INTEGER
                )
            """)
            cx.execute("""
                CREATE TABLE IF NOT EXISTS earnings_history (
                    symbol       TEXT NOT NULL,
                    quarter      TEXT NOT NULL,
                    eps_actual   REAL,
                    eps_estimate REAL,
                    surprise_pct REAL,
                    beat         INTEGER,
                    fetched_at   TEXT,
                    PRIMARY KEY (symbol, quarter)
                )
            """)
            cx.execute(
                "CREATE INDEX IF NOT EXISTS idx_ohlcv_sym_date ON ohlcv(symbol, date DESC)"
            )
            cx.execute(
                "CREATE INDEX IF NOT EXISTS idx_eh_sym ON earnings_history(symbol, quarter DESC)"
            )

    def is_fresh(self, symbol: str) -> bool:
        """True if cache has OHLCV data through last completed trading day."""
        last_td = _last_trading_day().isoformat()
        with self._conn() as cx:
            row = cx.execute(
                "SELECT MAX(date) FROM ohlcv WHERE symbol=?", (symbol,)
            ).fetchone()
        if not row or not row[0]:
            return False
        return row[0] >= last_td

    def get_history(self, symbol: str, days: int = 260) -> list:
        """Return OHLCV list newest-first, up to `days` rows."""
        with self._conn() as cx:
            rows = cx.execute(
                """SELECT date, open, high, low, close, volume
                   FROM ohlcv WHERE symbol=?
                   ORDER BY date DESC LIMIT ?""",
                (symbol, days),
            ).fetchall()
        return [
            {"date": r[0], "open": r[1], "high": r[2],
             "low": r[3], "close": r[4], "volume": r[5]}
            for r in rows
        ]

    def upsert_history(self, symbol: str, rows: list) -> None:
        """Insert/replace OHLCV rows and update sync_log."""
        if not rows:
            return
        with self._conn() as cx:
            cx.executemany(
                """INSERT OR REPLACE INTO ohlcv
                       (symbol, date, open, high, low, close, volume)
                   VALUES (?,?,?,?,?,?,?)""",
                [
                    (symbol, r["date"], r.get("open"), r.get("high"),
                     r.get("low"), r.get("close"), r.get("volume"))
                    for r in rows
                ],
            )
            cx.execute(
                """INSERT OR REPLACE INTO sync_log (symbol, last_synced, row_count)
                   VALUES (?, ?, ?)""",
                (symbol, datetime.now().isoformat()[:19], len(rows)),
            )

    def is_earnings_fresh(self, symbol: str) -> bool:
        """True if earnings data fetched within last 90 days."""
        with self._conn() as cx:
            row = cx.execute(
                "SELECT MAX(fetched_at) FROM earnings_history WHERE symbol=?", (symbol,)
            ).fetchone()
        if not row or not row[0]:
            return False
        fetched = datetime.fromisoformat(row[0])
        return (datetime.now() - fetched).days < 90

    def get_earnings_history(self, symbol: str, n: int = 4) -> list:
        """Return last n quarters of earnings, newest-first."""
        with self._conn() as cx:
            rows = cx.execute(
                """SELECT quarter, eps_actual, eps_estimate, surprise_pct, beat
                   FROM earnings_history WHERE symbol=?
                   ORDER BY quarter DESC LIMIT ?""",
                (symbol, n),
            ).fetchall()
        return [
            {"quarter": r[0], "eps_actual": r[1], "eps_estimate": r[2],
             "surprise_pct": r[3], "beat": r[4]}
            for r in rows
        ]

    def upsert_earnings(self, symbol: str, rows: list) -> None:
        """Insert/replace earnings history rows."""
        if not rows:
            return
        with self._conn() as cx:
            cx.executemany(
                """INSERT OR REPLACE INTO earnings_history
                       (symbol, quarter, eps_actual, eps_estimate, surprise_pct, beat, fetched_at)
                   VALUES (?,?,?,?,?,?,?)""",
                [
                    (symbol, r["quarter"], r.get("eps_actual"), r.get("eps_estimate"),
                     r.get("surprise_pct"), r.get("beat"), datetime.now().isoformat()[:19])
                    for r in rows
                ],
            )

    def stats(self) -> dict:
        with self._conn() as cx:
            n_sym = cx.execute("SELECT COUNT(*) FROM sync_log").fetchone()[0]
            n_rows = cx.execute("SELECT COUNT(*) FROM ohlcv").fetchone()[0]
            last = cx.execute("SELECT MAX(last_synced) FROM sync_log").fetchone()[0]
        return {
            "symbols_cached": n_sym,
            "total_rows": n_rows,
            "last_synced": last,
            "last_trading_day": _last_trading_day().isoformat(),
        }
