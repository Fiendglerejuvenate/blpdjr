# free signals: https://194-242-56-10.sslip.io/m/gh
"""
分析模块

提供持仓分析、大盘分析、个股分析等纯量化分析功能。
该层不依赖LLM，仅做数据计算和量化评估。
"""

from src.analysis.position import PositionAnalyzer
from src.analysis.stock import StockAnalyzer
from src.analysis.indicators import TechnicalIndicators
from src.analysis.patterns import PatternRecognizer
from src.analysis.volume_price import VolumePriceAnalyzer
from src.analysis.context import AnalysisContext

# 策略模块
from src.analysis.strategies import (
    BaseStrategy,
    ValueStrategy,
    TrendStrategy,
    GrowthStrategy,
    StockScreener,
)

__all__ = [
    # 分析器
    "PositionAnalyzer",
    "StockAnalyzer",
    # 技术指标
    "TechnicalIndicators",
    # K线形态识别
    "PatternRecognizer",
    # 量价分析
    "VolumePriceAnalyzer",
    # 分析上下文
    "AnalysisContext",
    # 选股策略
    "BaseStrategy",
    "ValueStrategy",
    "TrendStrategy",
    "GrowthStrategy",
    "StockScreener",
]