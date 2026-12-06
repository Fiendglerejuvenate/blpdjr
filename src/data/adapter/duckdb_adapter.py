# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
DuckDB 数仓适配器

从本地 DuckDB 仓库读取数据，实现 DataSourceProtocol 核心方法。
作为 UnifiedDataSource 的主路径。
"""

from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple, Union

import pandas as pd

from src.data.warehouse.duckdb_client import DuckDBClient
from src.utils.logger import get_logger

logger = get_logger(__name__)


def _num(cell: Any) -> float:
    """SQL NULL（pandas 读成 NaN）归 0；注意 bool(nan) 是 True，不能只判真假。"""
    return 0.0 if cell is None or pd.isna(cell) else float(cell)


def _int(cell: Any) -> int:
    return 0 if cell is None or pd.isna(cell) else int(cell)


def _stats_from_frame(df: pd.DataFrame, target_date: Any) -> Dict[str, Any]:
    """把聚合查询的一行转成市场统计；零行聚合（COUNT=0）视为没有数据。

    DuckDB 在「当天没有行情」时仍返回一行：COUNT(*)=0、SUM(...)=NULL。
    这不是空 DataFrame，必须靠 total_count 判断，否则 SUM 的 NaN 会流到 int()。
    """
    if df is None or df.empty:
        return {}
    row = df.iloc[0]
    total = _int(row["total_count"])
    if total == 0:
        return {}
    up, down = _int(row["up_count"]), _int(row["down_count"])
    return {
        "total_count": total,
        "up_count": up,
        "down_count": down,
        "flat_count": _int(row["flat_count"]),
        "limit_up": _int(row["limit_up"]),
        "limit_down": _int(row["limit_down"]),
        "advance_decline_ratio": round(up / max(down, 1), 2),
        "avg_pct_change": round(_num(row["avg_pct_change"]), 2),
        "total_amount": _num(row["total_amount"]),
        "date": str(target_date),
    }


class DuckDBWarehouseAdapter:
    """DuckDB 数仓读取适配器"""

    def __init__(self, db_path: str = "./data/warehouse/stock.duckdb"):
        self.client = DuckDBClient(db_path)

    @property
    def available(self) -> bool:
        """检查数仓是否可用（文件存在且有数据）"""
        import os
        if not os.path.exists(self.client.db_path):
            return False
        try:
            count = self.client.table_count("dim_stock")
            return count > 0
        except Exception:
            return False

    def get_stock_daily(
        self,
        code: str,
        start_date: Optional[Union[str, date]] = None,
        end_date: Optional[Union[str, date]] = None,
    ) -> pd.DataFrame:
        """从数仓获取个股日K"""
        code = str(code).zfill(6)
        sql = "SELECT * FROM fact_stock_daily WHERE code = ?"
        params = [code]

        if start_date:
            sql += " AND date >= ?"
            params.append(str(start_date))
        if end_date:
            sql += " AND date <= ?"
            params.append(str(end_date))

        sql += " ORDER BY date"
        df = self.client.query_df(sql, params)

        if not df.empty:
            df["date"] = pd.to_datetime(df["date"])
        return df

    def get_stocks_daily(
        self,
        codes: List[str],
        start_date: Optional[Union[str, date]] = None,
        end_date: Optional[Union[str, date]] = None,
    ) -> Dict[str, pd.DataFrame]:
        """
        批量获取多只股票日K（一次 SQL，按 code 分组返回）

        Args:
            codes: 股票代码列表
            start_date: 起始日期
            end_date: 结束日期

        Returns:
            {code: DataFrame}，只包含有数据的股票
        """
        if not codes:
            return {}

        # 单个字符串会被下面的推导式逐字符迭代，'600519' 会变成
        # 6 个单字符再 zfill 成 000006/000000… → 返回完全无关的股票。
        if isinstance(codes, str):
            codes = [codes]

        # 去重，避免 IN 列表里出现重复占位符
        normalized = list(dict.fromkeys(str(c).zfill(6) for c in codes))
        placeholders = ",".join("?" * len(normalized))
        sql = f"SELECT * FROM fact_stock_daily WHERE code IN ({placeholders})"
        params: List[Any] = list(normalized)

        if start_date:
            sql += " AND date >= ?"
            params.append(str(start_date))
        if end_date:
            sql += " AND date <= ?"
            params.append(str(end_date))

        sql += " ORDER BY code, date"
        df = self.client.query_df(sql, params)

        if df.empty:
            return {}

        df["date"] = pd.to_datetime(df["date"])
        return {
            str(code): group.reset_index(drop=True)
            for code, group in df.groupby("code", sort=False)
        }

    def get_market_history(
        self,
        days: int = 120,
        codes: Optional[List[str]] = None,
    ) -> pd.DataFrame:
        """
        获取全市场（或指定股票池）近 N 个自然日的日K长表

        供趋势类策略计算 MA / MACD 等需要时间序列的指标使用。
        `get_market_daily` 只返回单日截面，不足以计算任何均线。

        Args:
            days: 回溯自然日数（120 日约等于 80 个交易日，足以支撑 MA60）
            codes: 限定股票池；None 表示全市场

        Returns:
            长表 DataFrame[code, date, open, high, low, close, volume, amount, pct_change, turnover]
        """
        where = [
            "date >= (SELECT MAX(date) FROM fact_stock_daily) - INTERVAL (?) DAY"
        ]
        params: List[Any] = [int(days)]

        if codes:
            # 同 get_stocks_daily：单个字符串必须包成列表，否则会被逐字符迭代
            if isinstance(codes, str):
                codes = [codes]
            normalized = list(dict.fromkeys(str(c).zfill(6) for c in codes))
            placeholders = ",".join("?" * len(normalized))
            where.append(f"code IN ({placeholders})")
            params.extend(normalized)

        sql = (
            "SELECT code, date, open, high, low, close, volume, amount, pct_change, turnover "
            "FROM fact_stock_daily WHERE " + " AND ".join(where) + " ORDER BY code, date"
        )

        df = self.client.query_df(sql, params)
        if not df.empty:
            df["date"] = pd.to_datetime(df["date"])
        return df

    def get_index_daily(
        self,
        code: str,
        start_date: Optional[Union[str, date]] = None,
        end_date: Optional[Union[str, date]] = None,
    ) -> pd.DataFrame:
        """从数仓获取指数日K"""
        sql = "SELECT * FROM fact_index_daily WHERE code = ?"
        params = [code]

        if start_date:
            sql += " AND date >= ?"
            params.append(str(start_date))
        if end_date:
            sql += " AND date <= ?"
            params.append(str(end_date))

        sql += " ORDER BY date"
        df = self.client.query_df(sql, params)

        if not df.empty:
            df["date"] = pd.to_datetime(df["date"])
        return df

    def get_stock_info(self, code: str, date_: Any = None) -> Dict[str, Any]:
        """从 dim_stock 获取股票信息"""
        code = str(code).zfill(6)
        df = self.client.query_df(
            "SELECT * FROM dim_stock WHERE code = ?", [code]
        )
        if df.empty:
            return {"code": code}

        row = df.iloc[0]
        info = {
            "code": code,
            "name": row.get("name"),
            "exchange": row.get("exchange"),
            "industry": row.get("industry"),
            "list_date": row.get("list_date"),
            "status": row.get("status"),
            "total_market_cap": row.get("total_market_cap"),
        }

        # 尝试从估值表补充 PE/PB
        val_df = self.client.query_df(
            "SELECT pe, pb FROM fact_stock_valuation WHERE code = ? ORDER BY trade_date DESC LIMIT 1",
            [code],
        )
        if not val_df.empty:
            info["pe"] = val_df.iloc[0].get("pe")
            info["pb"] = val_df.iloc[0].get("pb")
        else:
            info["pe"] = None
            info["pb"] = None

        return info

    def get_latest_financial(self, code: str, as_of: Any = None) -> Dict[str, Any]:
        """
        取最近一期财务指标

        Args:
            code: 股票代码
            as_of: 只取该日期或之前发布的报告期（None 表示最新）

        Returns:
            {roe, net_margin, revenue_growth, profit_growth, debt_ratio, report_date}
            无数据时返回 {}
        """
        code = str(code).zfill(6)
        sql = (
            "SELECT roe, net_margin, revenue_growth, profit_growth, debt_ratio, report_date "
            "FROM fact_financial_indicator WHERE code = ?"
        )
        params: List[Any] = [code]
        if as_of:
            sql += " AND report_date <= ?"
            params.append(str(as_of))
        sql += " ORDER BY report_date DESC LIMIT 1"

        try:
            df = self.client.query_df(sql, params)
        except Exception as e:
            logger.debug(f"读取 {code} 财务指标失败: {e}")
            return {}

        if df.empty:
            return {}

        row = df.iloc[0].to_dict()
        return {k: v for k, v in row.items() if not pd.isna(v)}

    def get_latest_trading_date(self) -> Optional[date]:
        """获取数仓中最新交易日"""
        result = self.client.query_scalar(
            "SELECT MAX(date) FROM fact_stock_daily"
        )
        if result:
            if isinstance(result, str):
                return datetime.strptime(result, "%Y-%m-%d").date()
            return result
        return None

    def list_all_stocks(self) -> pd.DataFrame:
        """获取全部股票列表"""
        return self.client.query_df(
            "SELECT code, name, exchange, industry FROM dim_stock ORDER BY code"
        )

    def get_market_daily(self, target_date: Any = None) -> pd.DataFrame:
        """
        获取某日全市场行情（含行业、当日最近 PE/PB 与最近一期财务指标）

        估值与财务均用 ASOF JOIN 取"该日期或之前最近一条"记录，
        避免这两张表只有部分日期（或只有季度粒度）时整列变 NULL。

        财务侧额外加了一段**披露滞后近似**：财报的 report_date 是报告期末，
        真实披露通常晚 1~4 个月。若直接用 report_date 做 ASOF，等于在报告期
        结束当天就"看到"了财报（未来函数）。由于表里没有真实披露日字段，
        这里按报告类型取法定披露截止期做近似（年报 +120 天、半年报 +62 天、
        一/三季报 +45 天）。做回测时应替换为真实披露日。

        财务指标（roe / revenue_growth / profit_growth）是成长策略与综合策略的
        必需输入；缺了它们，成长维度会静默退化为默认分。
        """
        if target_date is None:
            target_date = self.get_latest_trading_date()
        if target_date is None:
            return pd.DataFrame()

        df = self.client.query_df(
            """
            SELECT d.code, d.name, d.industry,
                   f.close, f.pct_change, f.volume, f.amount, f.turnover,
                   v.pe, v.pb,
                   fi.roe, fi.revenue_growth, fi.profit_growth, fi.debt_ratio
            FROM fact_stock_daily f
            JOIN dim_stock d ON f.code = d.code
            ASOF LEFT JOIN fact_stock_valuation v
                 ON f.code = v.code AND v.source = 'baidu_ttm' AND f.date >= v.trade_date
            ASOF LEFT JOIN fact_financial_indicator fi
                 ON f.code = fi.code
                AND f.date >= fi.report_date + INTERVAL (
                        CASE WHEN month(fi.report_date) = 12 THEN 120
                             WHEN month(fi.report_date) = 6  THEN 62
                             ELSE 45 END) DAY
            WHERE f.date = ?
            ORDER BY f.pct_change DESC
            """,
            [str(target_date)],
        )
        return df

    def get_market_statistics(self, target_date: Any = None) -> Dict[str, Any]:
        """获取市场统计"""
        if target_date is None:
            target_date = self.get_latest_trading_date()
        if target_date is None:
            return {}

        df = self.client.query_df(
            """
            SELECT
                COUNT(*) as total_count,
                SUM(CASE WHEN pct_change > 0 THEN 1 ELSE 0 END) as up_count,
                SUM(CASE WHEN pct_change < 0 THEN 1 ELSE 0 END) as down_count,
                SUM(CASE WHEN pct_change = 0 THEN 1 ELSE 0 END) as flat_count,
                SUM(CASE WHEN pct_change >= 9.9 THEN 1 ELSE 0 END) as limit_up,
                SUM(CASE WHEN pct_change <= -9.9 THEN 1 ELSE 0 END) as limit_down,
                AVG(pct_change) as avg_pct_change,
                SUM(amount) as total_amount
            FROM fact_stock_daily
            WHERE date = ?
            """,
            [str(target_date)],
        )

        return _stats_from_frame(df, target_date)

    def get_date_range(self) -> Tuple[Optional[date], Optional[date]]:
        """获取数据日期范围"""
        result = self.client.query_df(
            "SELECT MIN(date) as min_date, MAX(date) as max_date FROM fact_stock_daily"
        )
        if result.empty:
            return (None, None)
        row = result.iloc[0]
        min_d = row["min_date"]
        max_d = row["max_date"]
        if isinstance(min_d, str):
            min_d = datetime.strptime(min_d, "%Y-%m-%d").date()
        if isinstance(max_d, str):
            max_d = datetime.strptime(max_d, "%Y-%m-%d").date()
        return (min_d, max_d)

    def close(self):
        """关闭连接"""
        self.client.close()
