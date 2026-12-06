"""
数据转换

列名映射、格式标准化。
"""

from datetime import date, datetime
from typing import Union

import pandas as pd


class DataTransformer:
    """数据格式转换器"""

    @staticmethod
    def normalize_date(val: Union[str, date, datetime, pd.Timestamp]) -> date:
        """将各种日期格式统一为 date 对象"""
        if isinstance(val, date) and not isinstance(val, datetime):
            return val
        if isinstance(val, (datetime, pd.Timestamp)):
            return val.date()
        if isinstance(val, str):
            val = val.strip().replace("/", "-")
            if len(val) == 8 and "-" not in val:
                val = f"{val[:4]}-{val[4:6]}-{val[6:]}"
            return datetime.strptime(val, "%Y-%m-%d").date()
        return val

    @staticmethod
    def normalize_code(code: Union[str, int]) -> str:
        """标准化股票代码为 6 位字符串"""
        return str(code).strip().zfill(6)

    @staticmethod
    def dataframe_to_duckdb_types(df: pd.DataFrame) -> pd.DataFrame:
        """
        将 DataFrame 列类型转换为 DuckDB 兼容格式

        主要处理：date 列转为字符串（DuckDB 自动解析）
        """
        df = df.copy()
        if "date" in df.columns:
            df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
        if "trade_date" in df.columns:
            df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.strftime("%Y-%m-%d")
        if "list_date" in df.columns:
            df["list_date"] = pd.to_datetime(df["list_date"], errors="coerce").dt.strftime("%Y-%m-%d")
        return df
