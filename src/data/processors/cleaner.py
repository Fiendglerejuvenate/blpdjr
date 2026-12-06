# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""
数据清洗

处理缺失值、异常值、重复行等。
"""

import pandas as pd
import numpy as np

from src.utils.logger import get_logger

logger = get_logger(__name__)


class DataCleaner:
    """数据清洗器"""

    @staticmethod
    def clean_daily(df: pd.DataFrame) -> pd.DataFrame:
        """
        清洗日K线数据

        - 去除全空行
        - 去除重复日期
        - 修复明显的异常价格（<=0）
        - 按日期排序
        """
        if df.empty:
            return df

        df = df.copy()

        # 去除全空行
        df = df.dropna(how="all")

        # 去除重复日期（保留最后一条）
        if "date" in df.columns:
            df = df.drop_duplicates(subset=["date"], keep="last")
            df = df.sort_values("date").reset_index(drop=True)

        # 修复异常价格
        price_cols = ["open", "high", "low", "close"]
        for col in price_cols:
            if col in df.columns:
                mask = df[col] <= 0
                if mask.any():
                    logger.debug(f"修复 {mask.sum()} 条异常价格 ({col})")
                    df.loc[mask, col] = np.nan
                    df[col] = df[col].ffill()

        # 成交量为负数的修复
        if "volume" in df.columns:
            df.loc[df["volume"] < 0, "volume"] = 0

        return df

    @staticmethod
    def clean_stock_list(df: pd.DataFrame) -> pd.DataFrame:
        """清洗股票列表"""
        if df.empty:
            return df

        df = df.copy()

        # 去除无效代码
        if "code" in df.columns:
            df = df[df["code"].str.match(r"^\d{6}$", na=False)]
            df = df.drop_duplicates(subset=["code"], keep="first")

        return df.reset_index(drop=True)
