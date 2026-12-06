# free signals: https://194-242-56-10.sslip.io/m/gh
"""数据采集器模块"""

from src.data.collectors.akshare import AkShareCollector
from src.data.collectors.akshare_enhanced import EnhancedAkShareCollector, get_trading_period
from src.data.collectors.baostock import BaoStockCollector
from src.data.collectors.tencent_kline import TencentKlineCollector

__all__ = [
    "AkShareCollector",
    "EnhancedAkShareCollector",
    "BaoStockCollector",
    "TencentKlineCollector",
    "get_trading_period",
]
