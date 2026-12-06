# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
数据源模块

提供统一的数据访问入口：
    from src.data import get_data_source
    data = get_data_source()
    df = data.get_stock_daily("000001")
"""

from src.data.collectors.akshare import AkShareCollector
from src.data.unified_data_source import UnifiedDataSource

# 单例
_data_source: UnifiedDataSource = None


def get_data_source(db_path: str = "./data/warehouse/stock.duckdb") -> UnifiedDataSource:
    """
    获取统一数据源单例

    首次调用时初始化，后续调用返回同一实例。
    """
    global _data_source
    if _data_source is None:
        _data_source = UnifiedDataSource(db_path=db_path)
    return _data_source


__all__ = [
    "get_data_source",
    "UnifiedDataSource",
    "AkShareCollector",
]
