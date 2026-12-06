# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""
腾讯行情采集器

通过 qt.gtimg.cn 批量获取全 A 股估值快照（PE/PB/市值等）。
适用于全市场估值数据的快速拉取。
"""

import time
import random
from typing import List, Optional
from datetime import datetime

import pandas as pd
import requests

from src.data.collectors.base import BaseCollector
from src.utils.logger import get_logger

logger = get_logger(__name__)


class TencentKlineCollector(BaseCollector):
    """腾讯行情数据采集器"""

    BASE_URL = "http://qt.gtimg.cn/q="

    def __init__(
        self,
        timeout: int = 15,
        max_retries: int = 3,
        base_delay: float = 1.0,
        request_interval: tuple = (0.3, 0.8),
        batch_size: int = 50,
    ):
        super().__init__(
            max_retries=max_retries,
            base_delay=base_delay,
            request_interval=request_interval,
            cache_dir=None,  # 实时数据不缓存
        )
        self.timeout = timeout
        self.batch_size = batch_size
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
            "Referer": "http://finance.qq.com",
        })

    def get_valuation_batch(self, codes: List[str]) -> pd.DataFrame:
        """
        批量获取估值快照

        Args:
            codes: 股票代码列表

        Returns:
            DataFrame: code, name, close, pe, pb, total_market_cap, circ_market_cap
        """
        all_records = []
        total = len(codes)
        batches = [codes[i:i + self.batch_size] for i in range(0, total, self.batch_size)]

        logger.info(f"开始批量拉取估值: {total} 只股票, {len(batches)} 批次")

        for batch_idx, batch in enumerate(batches):
            try:
                records = self._fetch_batch(batch)
                all_records.extend(records)
                if (batch_idx + 1) % 20 == 0:
                    logger.info(f"进度: {min((batch_idx + 1) * self.batch_size, total)}/{total}")
            except Exception as e:
                logger.warning(f"批次 {batch_idx + 1} 失败: {e}")
                continue

        if not all_records:
            return pd.DataFrame()

        df = pd.DataFrame(all_records)
        logger.info(f"估值拉取完成: {len(df)} 只股票")
        return df

    def _fetch_batch(self, codes: List[str]) -> List[dict]:
        """拉取一批股票的行情数据"""
        # 构造腾讯格式代码: sh600519, sz000001
        tencent_codes = []
        for code in codes:
            code = code.zfill(6)
            prefix = "sh" if code.startswith("6") else "sz"
            tencent_codes.append(f"{prefix}{code}")

        url = self.BASE_URL + ",".join(tencent_codes)

        def _do_request():
            resp = self.session.get(url, timeout=self.timeout)
            resp.raise_for_status()
            return resp.text

        text = self._retry_with_backoff(_do_request)
        return self._parse_response(text, codes)

    def _parse_response(self, text: str, codes: List[str]) -> List[dict]:
        """解析腾讯行情响应"""
        records = []
        lines = text.strip().split(";")

        for line in lines:
            line = line.strip()
            if not line or "=" not in line:
                continue

            try:
                # 格式: v_sh600519="1~贵州茅台~600519~..."
                data_str = line.split('"')[1] if '"' in line else ""
                if not data_str:
                    continue

                fields = data_str.split("~")
                if len(fields) < 50:
                    continue

                record = {
                    "code": fields[2] if len(fields) > 2 else "",
                    "name": fields[1] if len(fields) > 1 else "",
                    "close": self._safe_float(fields[3]),
                    "pct_change": self._safe_float(fields[32]),
                    "pe": self._safe_float(fields[39]),
                    "pb": self._safe_float(fields[46]),
                    "total_market_cap": self._safe_float(fields[45]),
                    "circ_market_cap": self._safe_float(fields[44]),
                    "turnover": self._safe_float(fields[38]),
                    "volume": self._safe_float(fields[6]),
                    "amount": self._safe_float(fields[37]),
                }
                if record["code"]:
                    records.append(record)
            except (IndexError, ValueError) as e:
                continue

        return records

    @staticmethod
    def _safe_float(val: str) -> Optional[float]:
        """安全转换浮点数"""
        try:
            f = float(val)
            return f if f != 0 else None
        except (ValueError, TypeError):
            return None
