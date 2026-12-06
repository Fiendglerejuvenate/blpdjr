"""
BaoStock 采集器

作为 AKShare 的备用数据源，主要用于日K数据校验。
"""

from typing import Optional
from datetime import datetime

import pandas as pd

from src.data.collectors.base import BaseCollector
from src.utils.logger import get_logger

logger = get_logger(__name__)


class BaoStockCollector(BaseCollector):
    """BaoStock 数据采集器"""

    def __init__(self, **kwargs):
        kwargs.setdefault("cache_dir", "./data/cache/baostock")
        super().__init__(**kwargs)
        self._logged_in = False

    def _ensure_login(self):
        """确保已登录"""
        if not self._logged_in:
            import baostock as bs
            lg = bs.login()
            if lg.error_code != "0":
                raise ConnectionError(f"BaoStock login failed: {lg.error_msg}")
            self._logged_in = True

    def _logout(self):
        """登出"""
        if self._logged_in:
            import baostock as bs
            bs.logout()
            self._logged_in = False

    def get_stock_daily(
        self,
        code: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> pd.DataFrame:
        """
        获取个股日K线

        BaoStock 代码格式: sh.600519 / sz.000001
        """
        import baostock as bs

        code = code.zfill(6)
        bs_code = f"sh.{code}" if code.startswith("6") else f"sz.{code}"

        if not start_date:
            start_date = "2024-01-01"
        if not end_date:
            end_date = datetime.now().strftime("%Y-%m-%d")

        # 标准化日期格式
        start_date = start_date.replace("/", "-")
        end_date = end_date.replace("/", "-")
        if len(start_date) == 8 and "-" not in start_date:
            start_date = f"{start_date[:4]}-{start_date[4:6]}-{start_date[6:]}"
        if len(end_date) == 8 and "-" not in end_date:
            end_date = f"{end_date[:4]}-{end_date[4:6]}-{end_date[6:]}"

        def _fetch():
            self._ensure_login()
            rs = bs.query_history_k_data_plus(
                bs_code,
                "date,open,high,low,close,volume,amount,pctChg,turn",
                start_date=start_date,
                end_date=end_date,
                frequency="d",
                adjustflag="2",  # 前复权
            )
            rows = []
            while (rs.error_code == "0") and rs.next():
                rows.append(rs.get_row_data())
            return pd.DataFrame(rows, columns=rs.fields)

        df = self._cached_fetch("bs_daily", _fetch, cache_id=f"{code}:{start_date}:{end_date}")
        if df.empty:
            return df

        # 标准化
        result = pd.DataFrame()
        result["date"] = pd.to_datetime(df["date"])
        result["open"] = pd.to_numeric(df["open"], errors="coerce")
        result["high"] = pd.to_numeric(df["high"], errors="coerce")
        result["low"] = pd.to_numeric(df["low"], errors="coerce")
        result["close"] = pd.to_numeric(df["close"], errors="coerce")
        result["volume"] = pd.to_numeric(df["volume"], errors="coerce")
        result["amount"] = pd.to_numeric(df["amount"], errors="coerce")
        result["pct_change"] = pd.to_numeric(df.get("pctChg"), errors="coerce")
        result["turnover"] = pd.to_numeric(df.get("turn"), errors="coerce")

        return result.reset_index(drop=True)

    def __del__(self):
        try:
            self._logout()
        except Exception as exc:
            # 解释器退出阶段对象可能已半销毁，logout 失败无副作用，留 debug 即可
            logger.debug(f"BaoStock 退出登录失败（可忽略）: {exc}")
