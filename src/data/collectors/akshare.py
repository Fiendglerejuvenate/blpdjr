# free signals: https://194-242-56-10.sslip.io/m/gh
"""
AKShare 基础采集器

封装 akshare 库的常用接口，提供标准化输出。
"""

from datetime import datetime, date
from typing import Any, Dict, List, Optional, Union

import pandas as pd

from src.data.collectors.base import BaseCollector
from src.utils.logger import get_logger

logger = get_logger(__name__)


class AkShareCollector(BaseCollector):
    """AKShare 基础数据采集器"""

    def get_stock_list(self) -> pd.DataFrame:
        """
        获取全 A 股列表

        Returns:
            DataFrame: code, name, exchange, industry, list_date, status
        """
        import akshare as ak

        def _fetch():
            df = ak.stock_info_a_code_name()
            return df

        df = self._cached_fetch("stock_list", _fetch, cache_id="all")
        if df.empty:
            return df

        # 标准化列名
        result = pd.DataFrame()
        result["code"] = df["code"].astype(str).str.zfill(6)
        result["name"] = df["name"]

        # 判断交易所
        result["exchange"] = result["code"].apply(self._infer_exchange)
        result["industry"] = None
        result["list_date"] = None
        result["status"] = "active"

        return result

    def get_stock_daily(
        self,
        code: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> pd.DataFrame:
        """
        获取个股日K线数据（腾讯源）

        Returns:
            DataFrame: date, open, high, low, close, volume, amount, pct_change, turnover
        """
        import akshare as ak

        code = code.zfill(6)
        if not start_date:
            start_date = "20240101"
        if not end_date:
            end_date = datetime.now().strftime("%Y%m%d")

        # 格式化日期
        start_fmt = start_date.replace("-", "")
        end_fmt = end_date.replace("-", "")

        # 腾讯源代码格式: sh600519 / sz000001
        prefix = "sh" if code.startswith("6") else "sz"
        tx_symbol = f"{prefix}{code}"

        def _fetch():
            df = ak.stock_zh_a_hist_tx(
                symbol=tx_symbol,
                start_date=start_fmt,
                end_date=end_fmt,
            )
            return df

        df = self._cached_fetch("daily", _fetch, cache_id=f"{code}:{start_fmt}:{end_fmt}")
        if df.empty:
            return df

        return self._normalize_daily_tx(df)

    def get_index_daily(
        self,
        code: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> pd.DataFrame:
        """获取指数日K线（腾讯源）"""
        import akshare as ak

        if not start_date:
            start_date = "20240101"
        if not end_date:
            end_date = datetime.now().strftime("%Y%m%d")

        start_fmt = start_date.replace("-", "")
        end_fmt = end_date.replace("-", "")

        # 指数代码前缀：0 开头为上证，3 开头为深证
        prefix = "sh" if code.startswith("0") else "sz"
        tx_symbol = f"{prefix}{code}"

        def _fetch():
            df = ak.stock_zh_a_hist_tx(
                symbol=tx_symbol,
                start_date=start_fmt,
                end_date=end_fmt,
            )
            return df

        df = self._cached_fetch("index_daily", _fetch, cache_id=f"{code}:{start_fmt}:{end_fmt}")
        if df.empty:
            return df

        result = self._normalize_daily_tx(df)
        result["code"] = code
        return result

    def get_stock_info(self, code: str) -> Dict[str, Any]:
        """获取个股基本信息"""
        import akshare as ak

        code = code.zfill(6)

        def _fetch():
            df = ak.stock_individual_info_em(symbol=code)
            return df

        try:
            df = self._retry_with_backoff(_fetch)
        except Exception as e:
            logger.warning(f"获取 {code} 信息失败: {e}")
            return {"code": code}

        info = {"code": code}
        if df is not None and not df.empty:
            # stock_individual_info_em 返回 item/value 两列
            for _, row in df.iterrows():
                item = str(row.get("item", ""))
                value = row.get("value")
                if "名称" in item or "简称" in item:
                    info["name"] = str(value)
                elif "行业" in item:
                    info["industry"] = str(value)
                elif "上市时间" in item or "上市日期" in item:
                    info["list_date"] = str(value)
                elif "总市值" in item:
                    info["total_market_cap"] = float(value) if value else None
                elif "流通市值" in item:
                    info["circ_market_cap"] = float(value) if value else None

        info["exchange"] = self._infer_exchange(code)
        return info

    def get_money_flow(self, code: str, days: int = 30) -> Dict[str, Any]:
        """获取个股资金流向"""
        import akshare as ak

        code = code.zfill(6)

        def _fetch():
            df = ak.stock_individual_fund_flow(stock=code, market=self._infer_market(code))
            return df

        try:
            df = self._retry_with_backoff(_fetch)
        except Exception as e:
            return {"success": False, "message": str(e)}

        if df is None or df.empty:
            return {"success": False, "message": "无数据"}

        df = df.tail(days)

        # 解析资金流向
        result = {"success": True, "source": "akshare", "code": code}
        try:
            latest = df.iloc[-1]
            # 尝试获取主力净流入
            for col in df.columns:
                if "主力净流入" in str(col) and "净占比" not in str(col):
                    result["main_net_inflow"] = float(latest[col])
                elif "主力净流入" in str(col) and "净占比" in str(col):
                    result["main_net_ratio"] = float(latest[col])
        except (IndexError, ValueError, TypeError):
            pass

        return result

    def get_north_holding(self, code: str) -> Dict[str, Any]:
        """获取北向持股"""
        import akshare as ak

        code = code.zfill(6)

        def _fetch():
            df = ak.stock_hsgt_individual_em(symbol=code)
            return df

        try:
            df = self._retry_with_backoff(_fetch)
        except Exception as e:
            return {"success": False, "message": str(e)}

        if df is None or df.empty:
            return {"success": False, "message": "无数据"}

        latest = df.iloc[-1]
        result = {"success": True, "source": "akshare", "code": code}
        for col in df.columns:
            result[col] = latest[col]
        return result

    def get_north_flow(self) -> pd.DataFrame:
        """获取北向资金流入数据"""
        import akshare as ak

        def _fetch():
            df = ak.stock_hsgt_north_net_flow_in_em(symbol="北上")
            return df

        try:
            return self._retry_with_backoff(_fetch)
        except Exception as e:
            logger.warning(f"北向资金数据获取失败: {e}")
            return pd.DataFrame()

    def get_lhb(self, code: str, days: int = 30) -> Dict[str, Any]:
        """获取龙虎榜数据"""
        import akshare as ak

        code = code.zfill(6)

        def _fetch():
            df = ak.stock_lhb_detail_em(
                start_date=(datetime.now() - pd.Timedelta(days=days)).strftime("%Y%m%d"),
                end_date=datetime.now().strftime("%Y%m%d"),
            )
            return df

        try:
            df = self._retry_with_backoff(_fetch)
        except Exception as e:
            return {"success": False, "message": str(e)}

        if df is None or df.empty:
            return {"success": False, "message": "无数据"}

        # 过滤该股票
        code_col = None
        for col in df.columns:
            if "代码" in str(col):
                code_col = col
                break

        if code_col:
            stock_df = df[df[code_col].astype(str).str.contains(code)]
            if stock_df.empty:
                return {"success": True, "message": "近期无龙虎榜记录", "records": []}
            return {
                "success": True,
                "source": "akshare",
                "records": stock_df.to_dict("records")[:10],
            }

        return {"success": True, "records": df.to_dict("records")[:10]}

    def get_margin(self, code: str) -> Dict[str, Any]:
        """获取融资融券数据"""
        import akshare as ak

        code = code.zfill(6)

        def _fetch():
            df = ak.stock_margin_detail_szse(date=datetime.now().strftime("%Y%m%d"))
            return df

        try:
            df = self._retry_with_backoff(_fetch)
        except Exception as e:
            return {"success": False, "message": str(e)}

        if df is None or df.empty:
            return {"success": False, "message": "无数据"}

        return {"success": True, "source": "akshare"}

    def get_financial(self, code: str) -> Dict[str, Any]:
        """获取财务数据"""
        import akshare as ak

        code = code.zfill(6)

        def _fetch():
            df = ak.stock_financial_abstract_ths(symbol=code)
            return df

        try:
            df = self._retry_with_backoff(_fetch)
        except Exception as e:
            return {"success": False, "message": str(e)}

        if df is None or df.empty:
            return {"success": False, "message": "无数据"}

        return {"success": True, "source": "akshare", "data": df.to_dict("records")[:5]}

    def get_realtime_quotes(self) -> pd.DataFrame:
        """获取全市场实时行情快照"""
        import akshare as ak

        def _fetch():
            df = ak.stock_zh_a_spot_em()
            return df

        df = self._cached_fetch("realtime_all", _fetch, cache_id="snapshot")
        if df.empty:
            return df

        # 标准化
        result = pd.DataFrame()
        result["code"] = df["代码"].astype(str).str.zfill(6)
        result["name"] = df["名称"]
        result["close"] = pd.to_numeric(df["最新价"], errors="coerce")
        result["pct_change"] = pd.to_numeric(df["涨跌幅"], errors="coerce")
        result["volume"] = pd.to_numeric(df["成交量"], errors="coerce")
        result["amount"] = pd.to_numeric(df["成交额"], errors="coerce")
        result["turnover"] = pd.to_numeric(df.get("换手率"), errors="coerce")
        result["pe"] = pd.to_numeric(df.get("市盈率-动态"), errors="coerce")
        result["pb"] = pd.to_numeric(df.get("市净率"), errors="coerce")
        result["total_market_cap"] = pd.to_numeric(df.get("总市值"), errors="coerce")

        return result

    # --- 内部工具 ---

    def _normalize_daily_tx(self, df: pd.DataFrame) -> pd.DataFrame:
        """标准化腾讯源日K数据（列已为英文）"""
        result = pd.DataFrame()
        result["date"] = pd.to_datetime(df["date"])
        result["open"] = pd.to_numeric(df["open"], errors="coerce")
        result["high"] = pd.to_numeric(df["high"], errors="coerce")
        result["low"] = pd.to_numeric(df["low"], errors="coerce")
        result["close"] = pd.to_numeric(df["close"], errors="coerce")
        result["volume"] = pd.to_numeric(df["volume"], errors="coerce")
        result["amount"] = pd.to_numeric(df["amount"], errors="coerce")
        result["turnover"] = pd.to_numeric(df.get("turnover"), errors="coerce")
        # 计算涨跌幅
        result["pct_change"] = result["close"].pct_change() * 100
        return result.reset_index(drop=True)

    def _normalize_daily(self, df: pd.DataFrame) -> pd.DataFrame:
        """标准化日K数据列名"""
        result = pd.DataFrame()

        # 日期列
        date_col = "日期" if "日期" in df.columns else "date"
        if date_col in df.columns:
            result["date"] = pd.to_datetime(df[date_col])

        # 数值列映射
        col_map = {
            "开盘": "open", "最高": "high", "最低": "low", "收盘": "close",
            "成交量": "volume", "成交额": "amount", "涨跌幅": "pct_change",
            "换手率": "turnover",
        }
        for src_col, dst_col in col_map.items():
            if src_col in df.columns:
                result[dst_col] = pd.to_numeric(df[src_col], errors="coerce")

        # 如果已有英文列名
        for col in ["open", "high", "low", "close", "volume", "amount", "pct_change", "turnover"]:
            if col in df.columns and col not in result.columns:
                result[col] = pd.to_numeric(df[col], errors="coerce")

        return result.reset_index(drop=True)

    @staticmethod
    def _infer_exchange(code: str) -> str:
        """根据代码推断交易所"""
        if code.startswith("6"):
            return "SSE"
        elif code.startswith(("0", "3")):
            return "SZSE"
        elif code.startswith(("4", "8")):
            return "BSE"
        return "UNKNOWN"

    @staticmethod
    def _infer_market(code: str) -> str:
        """推断 akshare 所需的 market 参数"""
        if code.startswith("6"):
            return "sh"
        return "sz"
