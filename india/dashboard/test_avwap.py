"""Tests for the AVWAP module."""

from datetime import date

import avwap


def _bar(d, h, l, c, v):
    return {"date": d, "open": c, "high": h, "low": l, "close": c, "volume": v}


def test_avwap_series_known_value():
    # typical prices 10, 20, 30, equal volume -> running avwap 10, 15, 20
    bars = [_bar("2026-04-01", 10, 10, 10, 100),
            _bar("2026-04-02", 20, 20, 20, 100),
            _bar("2026-04-03", 30, 30, 30, 100)]
    series = avwap._avwap_series(bars)
    assert series == [10.0, 15.0, 20.0]


def test_compute_avwap_dist_and_above():
    bars = [_bar("2026-04-01", 10, 10, 10, 100),
            _bar("2026-04-02", 20, 20, 20, 100),
            _bar("2026-04-03", 30, 30, 30, 100)]
    r = avwap.compute_avwap(bars, date(2026, 4, 1), current_price=30)
    assert r["value"] == 20.0           # (10+20+30)/3 equal vol
    assert r["dist_pct"] == 50.0        # 30 is 50% above 20
    assert r["above"] is True
    assert r["bars"] == 3


def test_volume_weighting():
    # heavy volume at 10 pulls avwap down toward 10
    bars = [_bar("2026-04-01", 10, 10, 10, 900),
            _bar("2026-04-02", 20, 20, 20, 100)]
    r = avwap.compute_avwap(bars, date(2026, 4, 1), current_price=20)
    assert r["value"] == 11.0           # (10*900+20*100)/1000


def test_reclaim_flag():
    # dips below its avwap then closes above -> reclaim True
    bars = [_bar("2026-04-01", 10, 10, 10, 100),
            _bar("2026-04-02", 30, 30, 30, 100),
            _bar("2026-04-03", 5, 5, 5, 100),    # below running avwap
            _bar("2026-04-04", 40, 40, 40, 100)] # back above
    r = avwap.compute_avwap(bars, date(2026, 4, 1), current_price=40)
    assert r["above"] is True
    assert r["reclaim"] is True


def test_fy_start_indian_fy():
    assert avwap._fy_start(date(2026, 7, 9)) == date(2026, 4, 1)   # mid-year
    assert avwap._fy_start(date(2026, 2, 15)) == date(2025, 4, 1)  # Jan-Mar -> prior FY


def test_avwap_levels_keys():
    bars = [_bar(f"2026-{m:02d}-01", 100 + i, 90 + i, 95 + i, 1000)
            for i, m in enumerate(range(1, 8))]  # Jan..Jul, oldest-first
    levels = avwap.avwap_levels(list(reversed(bars)), current_price=101)
    assert set(levels) == {"fy_start", "ytd", "low_52w", "high_52w"}
    assert levels["ytd"] is not None
