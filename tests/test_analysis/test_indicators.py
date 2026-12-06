"""
分析模块测试
"""

import pytest
import pandas as pd
import numpy as np
from datetime import date

from src.analysis.indicators import TechnicalIndicators
from src.analysis.position import PositionAnalyzer, Position, Trade


class TestTechnicalIndicators:
    """技术指标测试"""

    @pytest.fixture
    def sample_data(self):
        """创建测试数据"""
        np.random.seed(42)
        n = 100
        dates = pd.date_range("2024-01-01", periods=n, freq="D")

        # 模拟价格数据
        close = 100 + np.cumsum(np.random.randn(n) * 0.5)
        high = close + np.random.rand(n) * 2
        low = close - np.random.rand(n) * 2
        open_price = close + np.random.randn(n) * 0.3
        volume = np.random.randint(1000, 10000, n)

        return pd.DataFrame({
            "date": dates,
            "open": open_price,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
        })

    def test_ma(self, sample_data):
        """测试移动平均线"""
        ma5 = TechnicalIndicators.MA(sample_data, period=5)

        assert len(ma5) == len(sample_data)
        # 前4个值应为NaN
        assert ma5.isna().sum() == 4

    def test_macd(self, sample_data):
        """测试MACD"""
        macd = TechnicalIndicators.MACD(sample_data)

        assert "DIF" in macd
        assert "DEA" in macd
        assert "MACD" in macd

    def test_kdj(self, sample_data):
        """测试KDJ"""
        kdj = TechnicalIndicators.KDJ(sample_data)

        assert "K" in kdj
        assert "D" in kdj
        assert "J" in kdj

    def test_rsi(self, sample_data):
        """测试RSI"""
        rsi = TechnicalIndicators.RSI(sample_data)

        assert len(rsi) == len(sample_data)
        # RSI应在0-100之间
        valid_rsi = rsi.dropna()
        assert (valid_rsi >= 0).all() and (valid_rsi <= 100).all()

    def test_boll(self, sample_data):
        """测试布林带"""
        boll = TechnicalIndicators.BOLL(sample_data)

        assert "UPPER" in boll
        assert "MID" in boll
        assert "LOWER" in boll

        # 上轨 > 中轨 > 下轨
        valid_data = sample_data.iloc[20:]
        assert (boll["UPPER"].iloc[20:] >= boll["MID"].iloc[20:]).all()
        assert (boll["MID"].iloc[20:] >= boll["LOWER"].iloc[20:]).all()

    def test_add_all_indicators(self, sample_data):
        """测试添加所有指标"""
        result = TechnicalIndicators.add_all_indicators(sample_data)

        assert "MA5" in result.columns
        assert "MA10" in result.columns
        assert "MA20" in result.columns
        assert "MACD" in result.columns
        assert "K" in result.columns
        assert "RSI" in result.columns


class TestPositionAnalyzer:
    """持仓分析器测试"""

    def test_position_class(self):
        """测试持仓类"""
        position = Position(
            code="600519",
            name="贵州茅台",
            shares=100,
            cost=1800.0,
            current_price=1900.0
        )

        assert position.market_value == 190000.0
        assert position.cost_value == 180000.0
        assert position.profit == 10000.0
        assert position.profit_pct == pytest.approx(1 / 18)

    def test_analyze_summary(self):
        """测试持仓概况分析"""
        analyzer = PositionAnalyzer()

        positions = [
            {
                "code": "600519",
                "name": "贵州茅台",
                "shares": 100,
                "cost": 1800.0,
                "current_price": 1900.0,
            },
            {
                "code": "000858",
                "name": "五粮液",
                "shares": 200,
                "cost": 150.0,
                "current_price": 160.0,
            },
        ]

        trades = [
            {
                "code": "600519",
                "name": "贵州茅台",
                "action": "buy",
                "shares": 100,
                "price": 1800.0,
                "date": date(2024, 1, 15),
                "fee": 10.0,
            },
        ]

        result = analyzer.analyze(
            positions=positions,
            trades=trades,
            period=(date(2024, 1, 1), date(2024, 3, 31))
        )

        assert "summary" in result
        assert result["summary"]["position_count"] == 2
        assert "profit_analysis" in result
        assert "risk_analysis" in result