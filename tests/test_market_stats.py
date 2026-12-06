# free signals: https://194-242-56-10.sslip.io/m/gh
"""市场统计的行转换：非交易日不能因为 NaN 转 int 而整块丢失。

DuckDB 聚合在「零行匹配」时仍返回一行：COUNT(*)=0、SUM(...)=NULL；
pandas 把 NULL 读成 NaN，而 bool(float("nan")) 是 True，旧代码因此抛
ValueError: cannot convert float NaN to integer，被上层吞成 warning，市场统计变 {}。
"""

import pandas as pd

from src.data.adapter.duckdb_adapter import _stats_from_frame

COLUMNS = ["total_count", "up_count", "down_count", "flat_count", "limit_up",
           "limit_down", "avg_pct_change", "total_amount"]


def _row(**overrides):
    base = {name: float("nan") for name in COLUMNS}
    base.update(overrides)
    return pd.DataFrame([base])


def test_zero_row_aggregate_returns_empty():
    assert _stats_from_frame(_row(total_count=0), "2026-11-28") == {}


def test_nan_cells_become_zero_and_keep_the_row():
    stats = _stats_from_frame(_row(total_count=10, up_count=6, down_count=4), "2026-11-27")
    assert stats["total_count"] == 10 and stats["up_count"] == 6 and stats["down_count"] == 4
    assert stats["flat_count"] == 0 and stats["limit_up"] == 0 and stats["limit_down"] == 0
    assert stats["avg_pct_change"] == 0 and stats["total_amount"] == 0
    assert stats["advance_decline_ratio"] == 1.5
    assert stats["date"] == "2026-11-27"
