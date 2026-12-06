# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""
技术指标计算模块
"""

from typing import Optional, Dict, Any
import pandas as pd
import numpy as np

from src.utils.logger import get_logger

logger = get_logger(__name__)


class TechnicalIndicators:
    """技术指标计算器"""

    @staticmethod
    def MA(df: pd.DataFrame, period: int = 5, price_col: str = "close") -> pd.Series:
        """
        计算简单移动平均线

        Args:
            df: 包含价格数据的DataFrame
            period: 周期
            price_col: 价格列名

        Returns:
            MA序列
        """
        return df[price_col].rolling(window=period).mean()

    @staticmethod
    def EMA(df: pd.DataFrame, period: int = 5, price_col: str = "close") -> pd.Series:
        """
        计算指数移动平均线

        Args:
            df: 包含价格数据的DataFrame
            period: 周期
            price_col: 价格列名

        Returns:
            EMA序列
        """
        return df[price_col].ewm(span=period, adjust=False).mean()

    @staticmethod
    def MACD(
        df: pd.DataFrame,
        fast_period: int = 12,
        slow_period: int = 26,
        signal_period: int = 9,
        price_col: str = "close"
    ) -> Dict[str, pd.Series]:
        """
        计算MACD指标

        Args:
            df: 包含价格数据的DataFrame
            fast_period: 快线周期
            slow_period: 慢线周期
            signal_period: 信号线周期
            price_col: 价格列名

        Returns:
            包含DIF、DEA、MACD柱的字典
        """
        ema_fast = df[price_col].ewm(span=fast_period, adjust=False).mean()
        ema_slow = df[price_col].ewm(span=slow_period, adjust=False).mean()

        dif = ema_fast - ema_slow
        dea = dif.ewm(span=signal_period, adjust=False).mean()
        macd = (dif - dea) * 2

        return {"DIF": dif, "DEA": dea, "MACD": macd}

    @staticmethod
    def KDJ(
        df: pd.DataFrame,
        n: int = 9,
        m1: int = 3,
        m2: int = 3
    ) -> Dict[str, pd.Series]:
        """
        计算KDJ指标

        Args:
            df: 包含OHLC数据的DataFrame
            n: RSV周期
            m1: K值平滑周期
            m2: D值平滑周期

        Returns:
            包含K、D、J值的字典
        """
        low_n = df["low"].rolling(window=n).min()
        high_n = df["high"].rolling(window=n).max()

        rsv = (df["close"] - low_n) / (high_n - low_n) * 100

        k = rsv.ewm(com=m1 - 1, adjust=False).mean()
        d = k.ewm(com=m2 - 1, adjust=False).mean()
        j = 3 * k - 2 * d

        return {"K": k, "D": d, "J": j}

    @staticmethod
    def RSI(
        df: pd.DataFrame,
        period: int = 14,
        price_col: str = "close"
    ) -> pd.Series:
        """
        计算RSI指标

        Args:
            df: 包含价格数据的DataFrame
            period: 周期
            price_col: 价格列名

        Returns:
            RSI序列
        """
        delta = df[price_col].diff()
        gain = delta.where(delta > 0, 0)
        loss = (-delta).where(delta < 0, 0)

        avg_gain = gain.rolling(window=period).mean()
        avg_loss = loss.rolling(window=period).mean()

        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))

        return rsi

    @staticmethod
    def BOLL(
        df: pd.DataFrame,
        period: int = 20,
        std_dev: float = 2.0,
        price_col: str = "close"
    ) -> Dict[str, pd.Series]:
        """
        计算布林带指标

        Args:
            df: 包含价格数据的DataFrame
            period: 周期
            std_dev: 标准差倍数
            price_col: 价格列名

        Returns:
            包含上轨、中轨、下轨的字典
        """
        mid = df[price_col].rolling(window=period).mean()
        std = df[price_col].rolling(window=period).std()

        upper = mid + std_dev * std
        lower = mid - std_dev * std

        return {"UPPER": upper, "MID": mid, "LOWER": lower}

    @staticmethod
    def ATR(df: pd.DataFrame, period: int = 14) -> pd.Series:
        """
        计算ATR指标（平均真实波幅）

        Args:
            df: 包含OHLC数据的DataFrame
            period: 周期

        Returns:
            ATR序列
        """
        high = df["high"]
        low = df["low"]
        close = df["close"].shift(1)

        tr1 = high - low
        tr2 = abs(high - close)
        tr3 = abs(low - close)

        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        atr = tr.rolling(window=period).mean()

        return atr

    @staticmethod
    def add_all_indicators(df: pd.DataFrame) -> pd.DataFrame:
        """
        添加所有常用技术指标

        Args:
            df: OHLC数据DataFrame

        Returns:
            添加了技术指标的DataFrame
        """
        df = df.copy()

        # 移动平均线
        df["MA5"] = TechnicalIndicators.MA(df, 5)
        df["MA10"] = TechnicalIndicators.MA(df, 10)
        df["MA20"] = TechnicalIndicators.MA(df, 20)
        df["MA60"] = TechnicalIndicators.MA(df, 60)

        # MACD
        macd = TechnicalIndicators.MACD(df)
        df["DIF"] = macd["DIF"]
        df["DEA"] = macd["DEA"]
        df["MACD"] = macd["MACD"]

        # KDJ
        kdj = TechnicalIndicators.KDJ(df)
        df["K"] = kdj["K"]
        df["D"] = kdj["D"]
        df["J"] = kdj["J"]

        # RSI
        df["RSI"] = TechnicalIndicators.RSI(df)

        # BOLL
        boll = TechnicalIndicators.BOLL(df)
        df["BOLL_UPPER"] = boll["UPPER"]
        df["BOLL_MID"] = boll["MID"]
        df["BOLL_LOWER"] = boll["LOWER"]

        # ATR
        df["ATR"] = TechnicalIndicators.ATR(df)

        return df