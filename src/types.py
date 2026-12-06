# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""
类型定义模块

定义数据源协议（Protocol）和分析结果类型（TypedDict），
为各层提供正式的接口契约，支持 IDE 补全和静态类型检查。
"""

from typing import (
    Any,
    Dict,
    List,
    Optional,
    Protocol,
    Tuple,
    Union,
    runtime_checkable,
)
from datetime import date

import pandas as pd
from typing_extensions import TypedDict


# =============================================================================
# 数据源协议
# =============================================================================


@runtime_checkable
class DataSourceProtocol(Protocol):
    """
    数据源协议

    所有数据适配器（UnifiedDataSource、IntegratedDataAdapter 等）
    都应满足此协议。上层代码应依赖此协议而非具体实现。
    """

    # --- 核心数据获取 ---

    def get_stock_daily(
        self,
        code: str,
        start_date: Optional[Union[str, date]] = None,
        end_date: Optional[Union[str, date]] = None,
    ) -> pd.DataFrame:
        """
        获取个股日K线数据

        Returns:
            DataFrame，列包含: date, open, high, low, close, volume, amount,
            pct_change, turnover
        """
        ...

    def get_stock_info(self, code: str, date_: Any = None) -> Dict[str, Any]:
        """
        获取股票基本信息（标准化输出）

        无论底层数据源是 DuckDB 还是 AKShare，返回值都保证为统一的英文键结构：
        {
            "code": str,              # 股票代码
            "name": str | None,       # 股票名称
            "pe": float | None,       # 市盈率（动态）
            "pb": float | None,       # 市净率
            "industry": str | None,   # 行业
            "exchange": str | None,   # 交易所 (SSE/SZSE)
            "circ_share": float | None,  # 流通股本
            "list_date": Any | None,  # 上市日期
            "status": str | None,     # 状态
            "total_market_cap": float | None,  # 总市值
        }
        """
        ...

    def get_latest_trading_date(self) -> Optional[date]:
        """获取最新交易日"""
        ...

    def list_all_stocks(self) -> pd.DataFrame:
        """
        获取全部股票列表

        Returns:
            DataFrame，列包含: code, name, exchange, industry
        """
        ...

    # --- 分析器适配 ---

    def get_data_for_stock_analyzer(
        self,
        code: str,
        start_date: Any = None,
        end_date: Any = None,
    ) -> Dict[str, Any]:
        """
        获取个股分析器所需的完整数据包

        Returns:
            {
                "daily_data": DataFrame,
                "stock_info": Dict,
                "financial_data": Dict,  # {"PE": ..., "PB": ...}
            }
        """
        ...

    # --- 市场数据 ---

    def get_stocks_daily(
        self,
        codes: List[str],
        start_date: Any = None,
        end_date: Any = None,
    ) -> Dict[str, pd.DataFrame]:
        """
        批量获取多只股票日K

        Returns:
            {code: DataFrame}，只包含有数据的股票
        """
        ...

    def get_market_daily(self, target_date: Any = None) -> pd.DataFrame:
        """获取某日全市场行情快照"""
        ...

    def get_market_statistics(self, target_date: Any = None) -> Dict[str, Any]:
        """
        获取市场统计数据

        Returns:
            {
                "total_count": int, "up_count": int, "down_count": int,
                "flat_count": int, "limit_up": int, "limit_down": int,
                "advance_decline_ratio": float, "avg_pct_change": float,
                "total_amount": float, "date": str
            }
        """
        ...


@runtime_checkable
class ExtendedDataSourceProtocol(DataSourceProtocol, Protocol):
    """
    扩展数据源协议

    在核心协议基础上，增加资金流、北向、龙虎榜等高级数据接口。
    多Agent分析系统中的 analyst 可能需要这些数据。
    """

    def get_index_daily(
        self,
        code: str,
        start_date: Optional[Union[str, date]] = None,
        end_date: Optional[Union[str, date]] = None,
    ) -> pd.DataFrame:
        """获取指数日K线数据"""
        ...

    def get_money_flow(self, code: str, days: int = 30) -> Dict[str, Any]:
        """获取个股资金流向"""
        ...

    def get_north_holding(self, code: str) -> Dict[str, Any]:
        """获取北向资金持股"""
        ...

    def get_north_flow(self) -> pd.DataFrame:
        """获取北向资金流入数据"""
        ...

    def get_lhb(self, code: str, days: int = 30) -> Dict[str, Any]:
        """获取龙虎榜数据"""
        ...

    def get_margin(self, code: str) -> Dict[str, Any]:
        """获取融资融券数据"""
        ...

    def get_financial(self, code: str, report_type: str = "main") -> Dict[str, Any]:
        """获取财务报表数据"""
        ...

    def get_data_for_market_analyzer(
        self, start_date: Any = None, end_date: Any = None
    ) -> Dict[str, Any]:
        """获取大盘分析器所需的完整数据包"""
        ...

    def get_date_range(self) -> Tuple[Optional[date], Optional[date]]:
        """获取数据可用的日期范围"""
        ...

    def clear_cache(self) -> None:
        """清除缓存"""
        ...


# =============================================================================
# 分析结果类型
# =============================================================================


class TrendInfo(TypedDict, total=False):
    """趋势信息"""
    short: str   # "up" | "down" | "sideways"
    medium: str
    long: str


class SignalInfo(TypedDict, total=False):
    """交易信号"""
    type: str
    direction: str  # "buy" | "sell" | "neutral"
    strength: str   # "strong" | "medium" | "weak"
    description: str


class MAData(TypedDict, total=False):
    """均线数据"""
    ma5: float
    ma10: float
    ma20: float
    ma60: float


class MACDData(TypedDict, total=False):
    """MACD数据"""
    dif: float
    dea: float
    macd: float


class KDJData(TypedDict, total=False):
    """KDJ数据"""
    k: float
    d: float
    j: float


class BOLLData(TypedDict, total=False):
    """布林带数据"""
    upper: float
    mid: float
    lower: float


class TechnicalResult(TypedDict, total=False):
    """技术面分析结果"""
    price: float
    change_pct: float
    volume: float
    ma: MAData
    macd: MACDData
    kdj: KDJData
    rsi: float
    boll: BOLLData
    atr: float
    trend: TrendInfo
    support: float
    resistance: float
    signals: List[SignalInfo]


class PatternItem(TypedDict, total=False):
    """单个K线形态"""
    name: str
    signal: str       # "buy" | "sell" | "neutral"
    strength: str     # "strong" | "medium" | "weak"
    description: str
    date: str


class PatternResult(TypedDict, total=False):
    """K线形态分析结果"""
    patterns: List[PatternItem]
    bullish_count: int
    bearish_count: int
    summary: str
    trend_bias: str


class VolumePriceResult(TypedDict, total=False):
    """量价分析结果"""
    volume_trend: str       # "increasing" | "decreasing" | "stable"
    volume_ma_ratio: float
    obv_trend: str          # "up" | "down" | "sideways"
    vwap: float
    vwap_position: str      # "above" | "below" | "near"
    volume_price_relation: str
    money_flow: Dict[str, Any]
    turnover_analysis: Dict[str, Any]
    signals: List[SignalInfo]
    summary: str


class EnhancedTrendResult(TypedDict, total=False):
    """增强趋势分析结果"""
    direction: str      # "up" | "down" | "sideways"
    strength: int       # 0-100
    description: str
    ma_alignment: Dict[str, Any]
    macd_status: Dict[str, Any]
    boll_status: Dict[str, Any]


class FundamentalResult(TypedDict, total=False):
    """基本面分析结果"""
    pe: float
    pb: float
    roe: float
    evaluation: str


class ScoreResult(TypedDict, total=False):
    """综合评分结果"""
    technical_score: float
    fundamental_score: float
    pattern_score: float
    volume_price_score: float
    overall_score: float
    rating: str  # "bullish"|"slightly_bullish"|"neutral"|"slightly_bearish"|"bearish"


class StockAnalysisResult(TypedDict, total=False):
    """
    个股分析完整结果

    StockAnalyzer.analyze() 的返回值类型
    """
    code: str
    name: str
    date: str
    basic_info: Dict[str, Any]
    technical: TechnicalResult
    patterns: PatternResult
    volume_price: VolumePriceResult
    enhanced_trend: EnhancedTrendResult
    fundamental: FundamentalResult
    news_sentiment: Dict[str, Any]
    score: ScoreResult
    suggestion: str


# =============================================================================
# 评分权重配置
# =============================================================================

DEFAULT_SCORE_WEIGHTS: Dict[str, float] = {
    "technical_score": 0.35,
    "fundamental_score": 0.25,
    "pattern_score": 0.20,
    "volume_price_score": 0.20,
}
"""默认评分权重，可在 Config 中覆盖"""
