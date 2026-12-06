# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""
AKShare 增强采集器

在基础采集器之上增加：
- 分时段限流策略（盘中/盘后/周末）
- 更激进的退避策略
- 批量拉取优化
"""

import time
import random
from datetime import datetime, date
from typing import Any, Optional

import pandas as pd

from src.data.collectors.akshare import AkShareCollector
from src.data.collectors.base import _DEFAULT_CACHE
from src.utils.logger import get_logger

logger = get_logger(__name__)


def get_trading_period() -> str:
    """
    判断当前交易时段

    Returns:
        'pre_market' | 'trading' | 'lunch_break' | 'after_hours' | 'weekend'
    """
    now = datetime.now()
    if now.weekday() >= 5:
        return "weekend"

    hour, minute = now.hour, now.minute
    t = hour * 60 + minute

    if t < 9 * 60 + 15:
        return "pre_market"
    elif t < 11 * 60 + 30:
        return "trading"
    elif t < 13 * 60:
        return "lunch_break"
    elif t < 15 * 60:
        return "trading"
    else:
        return "after_hours"


# 各时段的请求间隔策略
PERIOD_INTERVALS = {
    "pre_market": (0.3, 0.8),
    "trading": (1.0, 2.5),      # 盘中严格限流
    "lunch_break": (0.5, 1.2),
    "after_hours": (0.3, 0.8),  # 盘后宽松
    "weekend": (0.2, 0.5),      # 周末最宽松
}


class EnhancedAkShareCollector(AkShareCollector):
    """增强版 AKShare 采集器"""

    def __init__(
        self,
        max_retries: int = 4,
        base_delay: float = 1.5,
        request_interval: tuple = None,
        cache_dir: Any = _DEFAULT_CACHE,
        cache_ttl_hours: float = 4.0,
        adaptive_throttle: bool = True,
    ):
        # 如果未指定 interval，使用自适应策略
        if request_interval is None:
            period = get_trading_period()
            request_interval = PERIOD_INTERVALS.get(period, (0.5, 1.5))
            logger.debug(f"交易时段: {period}, 请求间隔: {request_interval}")

        super().__init__(
            max_retries=max_retries,
            base_delay=base_delay,
            request_interval=request_interval,
            cache_dir=cache_dir,
            cache_ttl_hours=cache_ttl_hours,
        )
        self.adaptive_throttle = adaptive_throttle
        self._consecutive_failures = 0

    def _throttle(self) -> None:
        """自适应限流：连续失败时自动加大间隔"""
        if self.adaptive_throttle and self._consecutive_failures > 0:
            # 连续失败时额外等待
            extra = min(self._consecutive_failures * 2.0, 30.0)
            time.sleep(extra + random.uniform(0, 1))

        super()._throttle()

    def _retry_with_backoff(self, func, *args, **kwargs):
        """增强重试：跟踪连续失败次数"""
        try:
            result = super()._retry_with_backoff(func, *args, **kwargs)
            self._consecutive_failures = 0
            return result
        except Exception as e:
            self._consecutive_failures += 1
            raise

    def batch_get_stock_daily(
        self,
        codes: list,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        progress_callback=None,
    ) -> dict:
        """
        批量获取多只股票日K数据

        Args:
            codes: 股票代码列表
            start_date: 起始日期
            end_date: 结束日期
            progress_callback: 进度回调 fn(done, total, code, success)

        Returns:
            {code: DataFrame} 成功字典 + 失败列表通过 callback 报告
        """
        results = {}
        total = len(codes)

        for i, code in enumerate(codes):
            try:
                df = self.get_stock_daily(code, start_date, end_date)
                if not df.empty:
                    results[code] = df
                    success = True
                else:
                    success = False
            except Exception as e:
                logger.warning(f"批量拉取 {code} 失败: {e}")
                success = False

            if progress_callback:
                progress_callback(i + 1, total, code, success)

        return results
