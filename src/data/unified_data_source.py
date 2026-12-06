# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""
统一数据源管理器

两级降级策略：DuckDB 本地数仓（主路径）→ AKShare 网络（补缺）
提供统一的数据访问接口，上层代码只需依赖此入口。
"""

import time
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple, Union

import pandas as pd

from src.data.adapter.duckdb_adapter import DuckDBWarehouseAdapter
from src.data.collectors.akshare_enhanced import EnhancedAkShareCollector
from src.utils.logger import get_logger

logger = get_logger(__name__)

# 内存缓存 TTL（秒）
CACHE_TTL = 4 * 3600  # 4 小时


class UnifiedDataSource:
    """
    统一数据源

    自动选择最优数据源，提供降级和缓存能力。
    """

    def __init__(
        self,
        db_path: str = "./data/warehouse/stock.duckdb",
    ):
        # DuckDB 主路径
        self.duckdb = DuckDBWarehouseAdapter(db_path)
        self._duckdb_available: Optional[bool] = None

        # AKShare 网络补充
        self.akshare = EnhancedAkShareCollector(
            max_retries=3,
            base_delay=1.5,
            request_interval=(0.5, 1.5),
        )

        # 内存缓存
        self._cache: Dict[str, Tuple[float, Any]] = {}

        # 命中统计
        self._stats = {
            "duckdb_hits": 0,
            "akshare_hits": 0,
            "cache_hits": 0,
            "misses": 0,
        }

    @property
    def duckdb_available(self) -> bool:
        """延迟检测 DuckDB 可用性"""
        if self._duckdb_available is None:
            self._duckdb_available = self.duckdb.available
            if self._duckdb_available:
                logger.info("DuckDB 数仓可用（主路径）")
            else:
                logger.info("DuckDB 数仓不可用，将使用 AKShare 网络数据")
        return self._duckdb_available

    # --- 核心数据获取 ---

    def get_stock_daily(
        self,
        code: str,
        start_date: Optional[Union[str, date]] = None,
        end_date: Optional[Union[str, date]] = None,
    ) -> pd.DataFrame:
        """获取个股日K线（DuckDB > AKShare）"""
        cache_key = f"daily:{code}:{start_date}:{end_date}"
        cached = self._get_cache(cache_key)
        if cached is not None:
            return cached

        # 尝试 DuckDB
        if self.duckdb_available:
            try:
                df = self.duckdb.get_stock_daily(code, start_date, end_date)
                if not df.empty:
                    self._stats["duckdb_hits"] += 1
                    df.attrs["source"] = "duckdb"
                    self._set_cache(cache_key, df)
                    return df
            except Exception as e:
                logger.debug(f"DuckDB 查询失败 ({code}): {e}")

        # 降级到 AKShare
        try:
            sd = str(start_date) if start_date else None
            ed = str(end_date) if end_date else None
            df = self.akshare.get_stock_daily(code, sd, ed)
            if not df.empty:
                self._stats["akshare_hits"] += 1
                df.attrs["source"] = "akshare"
                self._set_cache(cache_key, df)
                return df
        except Exception as e:
            logger.warning(f"AKShare 获取 {code} 日K失败: {e}")

        self._stats["misses"] += 1
        return pd.DataFrame()

    def get_stocks_daily(
        self,
        codes: List[str],
        start_date: Optional[Union[str, date]] = None,
        end_date: Optional[Union[str, date]] = None,
    ) -> Dict[str, pd.DataFrame]:
        """
        批量获取多只股票日K

        Returns:
            {code: DataFrame}，按 code 分组；DuckDB 不可用时逐只走降级路径
        """
        if not codes:
            return {}

        if self.duckdb_available:
            try:
                data = self.duckdb.get_stocks_daily(codes, start_date, end_date)
                if data:
                    self._stats["duckdb_hits"] += 1
                    return data
            except Exception as e:
                logger.warning(f"DuckDB 批量取日K失败，降级逐只获取: {e}")

        result: Dict[str, pd.DataFrame] = {}
        for code in codes:
            try:
                df = self.get_stock_daily(code, start_date, end_date)
                if not df.empty:
                    result[str(code).zfill(6)] = df
            except Exception as e:
                logger.debug(f"批量降级获取 {code} 失败: {e}")
        return result

    def get_stock_info(self, code: str, date_: Any = None) -> Dict[str, Any]:
        """
        获取股票信息（DuckDB 为基础，AKShare 仅补充缺失字段）

        DuckDB 的 dim_stock + fact_stock_valuation 已包含基础信息和 PE/PB。
        旧逻辑要求 DuckDB 结果必须有 name 才返回，否则会丢弃已有 PE/PB 并转调
        AKShare/eastmoney；当 eastmoney 不可用时会退化为 {"code": code}。

        新逻辑采用合并策略：始终保留 DuckDB 结果，仅在 name 缺失时尝试用
        AKShare 补充 name/industry/exchange。AKShare 失败时返回 DuckDB 部分数据。
        """
        code = str(code).zfill(6)
        info: Dict[str, Any] = {}

        # 1. DuckDB 优先，作为基础数据源（含 PE/PB）
        if self.duckdb_available:
            try:
                info = self.duckdb.get_stock_info(code, date_) or {}
                if info and len(info) > 1:
                    self._stats["duckdb_hits"] += 1
            except Exception as e:
                logger.warning(f"DuckDB 获取 {code} 信息失败: {e}")
                info = {}

        # 2. 仅补充缺失字段，不覆盖 DuckDB 已有估值数据
        if not info.get("name"):
            try:
                ak_info = self.akshare.get_stock_info(code)
                if ak_info:
                    for key in ("name", "industry", "exchange", "list_date", "total_market_cap", "circ_market_cap"):
                        value = ak_info.get(key)
                        if value is not None and not info.get(key):
                            info[key] = value
                    self._stats["akshare_hits"] += 1
            except Exception as e:
                logger.warning(f"AKShare 补充 {code} 信息失败: {e}")

        info.setdefault("code", code)
        return info if info else {"code": code}

    def get_market_history(
        self,
        days: int = 120,
        codes: Optional[List[str]] = None,
    ) -> pd.DataFrame:
        """
        获取近 N 个自然日的日K长表（趋势类策略用）

        DuckDB 不可用时返回空表 —— 均线类指标无法用网络单点数据拼出。
        """
        if self.duckdb_available:
            try:
                df = self.duckdb.get_market_history(days=days, codes=codes)
                if not df.empty:
                    self._stats["duckdb_hits"] += 1
                return df
            except Exception as e:
                logger.warning(f"获取历史行情失败: {e}")
        return pd.DataFrame()

    def get_index_daily(
        self,
        code: str,
        start_date: Optional[Union[str, date]] = None,
        end_date: Optional[Union[str, date]] = None,
    ) -> pd.DataFrame:
        """获取指数日K"""
        if self.duckdb_available:
            try:
                df = self.duckdb.get_index_daily(code, start_date, end_date)
                if not df.empty:
                    self._stats["duckdb_hits"] += 1
                    return df
            except Exception as exc:
                # 本地仓读失败不应中断查询：记一笔后回落到在线源
                logger.debug(f"DuckDB 读取指数日K失败，回落在线源: {exc}")

        try:
            sd = str(start_date) if start_date else None
            ed = str(end_date) if end_date else None
            df = self.akshare.get_index_daily(code, sd, ed)
            self._stats["akshare_hits"] += 1
            return df
        except Exception as e:
            logger.warning(f"获取指数 {code} 失败: {e}")
            return pd.DataFrame()

    def get_latest_trading_date(self) -> Optional[date]:
        """获取最新交易日"""
        if self.duckdb_available:
            d = self.duckdb.get_latest_trading_date()
            if d:
                return d
        # 降级：假设今天是交易日（简化处理）
        return date.today()

    def list_all_stocks(self) -> pd.DataFrame:
        """获取全部股票列表"""
        if self.duckdb_available:
            df = self.duckdb.list_all_stocks()
            if not df.empty:
                return df
        return self.akshare.get_stock_list()

    # --- 市场数据 ---

    def get_market_daily(self, target_date: Any = None) -> pd.DataFrame:
        """获取全市场行情"""
        if self.duckdb_available:
            df = self.duckdb.get_market_daily(target_date)
            if not df.empty:
                return df
        # 降级：实时行情
        return self.akshare.get_realtime_quotes()

    def get_market_statistics(self, target_date: Any = None) -> Dict[str, Any]:
        """获取市场统计"""
        if self.duckdb_available:
            stats = self.duckdb.get_market_statistics(target_date)
            if stats:
                return stats
        return {}

    # --- 高级数据（仅 AKShare） ---

    def get_money_flow(self, code: str, days: int = 30) -> Dict[str, Any]:
        """获取资金流向"""
        return self.akshare.get_money_flow(code, days)

    def get_north_holding(self, code: str) -> Dict[str, Any]:
        """获取北向持股"""
        return self.akshare.get_north_holding(code)

    def get_north_flow(self) -> pd.DataFrame:
        """获取北向资金流入"""
        return self.akshare.get_north_flow()

    def get_lhb(self, code: str, days: int = 30) -> Dict[str, Any]:
        """获取龙虎榜"""
        return self.akshare.get_lhb(code, days)

    def get_margin(self, code: str) -> Dict[str, Any]:
        """获取融资融券"""
        return self.akshare.get_margin(code)

    def get_financial(self, code: str, report_type: str = "main") -> Dict[str, Any]:
        """获取财务数据"""
        return self.akshare.get_financial(code)

    # --- 分析器适配 ---

    def get_data_for_stock_analyzer(
        self,
        code: str,
        start_date: Any = None,
        end_date: Any = None,
    ) -> Dict[str, Any]:
        """获取个股分析器所需数据包"""
        daily = self.get_stock_daily(code, start_date, end_date)
        info = self.get_stock_info(code)

        financial_data: Dict[str, Any] = {}
        if info.get("pe"):
            financial_data["PE"] = info["pe"]
        if info.get("pb"):
            financial_data["PB"] = info["pb"]

        # 补财务指标。stock.py 的 _analyze_fundamental 读的是 ROE / revenue_growth 等，
        # 之前只填了 PE/PB，导致 roe>15 的加分、成长策略的成长维度全部空转。
        fin = self.get_latest_financial(code)
        if fin:
            mapping = {
                "roe": "ROE",
                "net_margin": "net_profit_margin",
                "revenue_growth": "revenue_growth",
                "profit_growth": "profit_growth",
                "debt_ratio": "debt_ratio",
            }
            for src_key, dst_key in mapping.items():
                value = fin.get(src_key)
                if value is not None:
                    financial_data[dst_key] = value

            # 财报 ROE 是报告期累计值（三季报 = 前 9 个月），直接与年化阈值比较会系统性偏低。
            # 额外给一个按月份折算的年化 ROE，供评分使用。
            roe = fin.get("roe")
            report_date = fin.get("report_date")
            if roe is not None and report_date is not None:
                months = {3: 3, 6: 6, 9: 9, 12: 12}.get(
                    getattr(report_date, "month", 12), 12
                )
                financial_data["ROE_annualized"] = round(roe * 12 / months, 2)

        return {
            "daily_data": daily,
            "stock_info": info,
            "financial_data": financial_data,
        }

    def get_latest_financial(self, code: str, as_of: Any = None) -> Dict[str, Any]:
        """取最近一期财务指标；DuckDB 不可用时返回空字典"""
        if self.duckdb_available:
            try:
                return self.duckdb.get_latest_financial(code, as_of)
            except Exception as e:
                logger.debug(f"读取 {code} 财务指标失败: {e}")
        return {}

    def get_data_for_market_analyzer(
        self, start_date: Any = None, end_date: Any = None
    ) -> Dict[str, Any]:
        """获取大盘分析器所需数据包"""
        stats = self.get_market_statistics()
        return {
            "market_statistics": stats,
            "market_breadth": {},
        }

    # --- 工具方法 ---

    def get_date_range(self) -> Tuple[Optional[date], Optional[date]]:
        """获取数据日期范围"""
        if self.duckdb_available:
            return self.duckdb.get_date_range()
        return (None, None)

    def get_statistics(self) -> Dict[str, Any]:
        """获取数据源统计信息"""
        return {
            "duckdb_available": self.duckdb_available,
            "akshare_available": True,
            "cache_size": len(self._cache),
            "stats": self._stats.copy(),
        }

    def clear_cache(self) -> None:
        """清除内存缓存"""
        self._cache.clear()
        logger.info("内存缓存已清除")

    # --- 内部缓存 ---

    def _get_cache(self, key: str) -> Any:
        """读取内存缓存"""
        if key in self._cache:
            ts, value = self._cache[key]
            if time.time() - ts < CACHE_TTL:
                self._stats["cache_hits"] += 1
                return value
            else:
                del self._cache[key]
        return None

    def _set_cache(self, key: str, value: Any) -> None:
        """写入内存缓存"""
        self._cache[key] = (time.time(), value)
        # 简单 LRU：缓存过大时清理一半
        if len(self._cache) > 200:
            keys = list(self._cache.keys())
            for k in keys[:100]:
                del self._cache[k]
