# free signals: https://194-242-56-10.sslip.io/m/gh
"""数据管道的写入契约测试（不需要网络）"""

import pandas as pd
import pytest


def test_update_indexes_trims_extra_columns(tmp_path, monkeypatch):
    """采集器多带的列（如 turnover）不能让整批写入失败。

    这是 fact_index_daily 从 2026-07-30 起停止更新的真实原因：
    upsert 按 df 全部列拼 INSERT，多一列就 Binder Error，
    而 bootstrap 把异常吞进了 warning。
    """
    from src.data.pipelines import bootstrap_pipeline as bp
    from src.data.pipelines.daily_update_pipeline import DailyUpdatePipeline

    monkeypatch.setattr(bp, "MAJOR_INDEXES", [("000001", "上证指数")])

    pipe = DailyUpdatePipeline(db_path=str(tmp_path / "t.duckdb"))
    pipe.client.ensure_database()

    frame = pd.DataFrame({
        "date": pd.to_datetime(["2026-11-26", "2026-11-27"]),
        "open": [3900.0, 3950.0],
        "high": [3920.0, 4080.0],
        "low": [3880.0, 3940.0],
        "close": [3900.55, 4063.06],
        "volume": [1e9, 2e9],
        "amount": [1e11, 2e11],
        "pct_change": [0.06, 4.17],
        "turnover": [1.0, 1.1],  # 表里没有这一列
    })

    class _StubCollector:
        def get_index_daily(self, code, start, end):
            return frame.copy()

    pipe.collector = _StubCollector()

    done = pipe._update_indexes("2026-11-27")

    assert done == 1
    rows = pipe.client.query_df(
        "SELECT code, date, close FROM fact_index_daily ORDER BY date"
    )
    assert rows["code"].tolist() == ["000001", "000001"]
    assert float(rows["close"].iloc[-1]) == pytest.approx(4063.06)
    pipe.client.close()
