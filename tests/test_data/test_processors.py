# free signals: https://194-242-56-10.sslip.io/m/gh
"""
数据模块测试
"""

import pytest
import pandas as pd

from src.data.processors.cleaner import DataCleaner


class TestDataCleaner:
    """数据清洗器测试"""

    def test_clean_ohlc_data(self):
        """测试OHLC数据清洗"""
        # 创建测试数据
        df = pd.DataFrame({
            "date": ["2024-01-01", "2024-01-02", "2024-01-02", "2024-01-03"],
            "open": [10.0, 11.0, 11.0, 12.0],
            "high": [11.0, 12.0, 12.0, 13.0],
            "low": [9.0, 10.0, 10.0, 11.0],
            "close": [10.5, 11.5, 11.5, 12.5],
            "volume": [1000, 1100, 1100, 1200],
        })

        result = DataCleaner.clean_daily(df)

        # 检查重复数据已移除
        assert len(result) == 3
        # 检查已排序
        assert result["date"].tolist() == ["2024-01-01", "2024-01-02", "2024-01-03"]

    def test_clean_ohlc_data_with_zeros(self):
        """测试包含零值的OHLC数据清洗"""
        df = pd.DataFrame({
            "date": ["2024-01-01", "2024-01-02"],
            "open": [10.0, 0.0],
            "high": [11.0, 12.0],
            "low": [9.0, 10.0],
            "close": [10.5, 11.5],
            "volume": [1000, 1100],
        })

        result = DataCleaner.clean_daily(df)

        # 零值价格用前值填充，行保留
        assert len(result) == 2
        assert result["open"].iloc[1] == pytest.approx(10.0)
