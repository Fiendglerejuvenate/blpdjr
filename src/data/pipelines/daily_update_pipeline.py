# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""
每日增量更新管道

从 DuckDB 中读取已有股票列表，拉取最新交易日数据追加写入。

性能方案（参考 BootstrapPipeline 验证过的配置）：
- ThreadPoolExecutor 6 线程并发
- 请求间隔 0.1-0.3s（盘后验证可用）
- 每 50 只批量写入 DuckDB
- 失败股票用 BaoStock 兜底
- 连续失败熔断保护
"""

import time
import random
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, date, timedelta
from typing import Dict, List, Optional, Tuple

import pandas as pd

from src.data.warehouse.duckdb_client import DuckDBClient
from src.data.warehouse.upsert import upsert_dataframe
from src.data.collectors.akshare import AkShareCollector
from src.data.collectors.baostock import BaoStockCollector
from src.data.processors.cleaner import DataCleaner
from src.data.processors.transformer import DataTransformer
from src.utils.logger import get_logger

logger = get_logger(__name__)

BATCH_WRITE_SIZE = 50  # 每 50 只批量写入一次

# 已知无法通过 AKShare/腾讯源获取的代码前缀（北交所等）
UNOBTAINABLE_PREFIXES = ("92", "4", "8")


def filter_obtainable_codes(codes: List[str]) -> List[str]:
    """过滤掉已知无法获取的股票（北交所 92/4/8 开头），避免尾部空转"""
    return [
        c for c in codes
        if not c.startswith(UNOBTAINABLE_PREFIXES)
    ]


class DailyUpdatePipeline:
    """每日增量更新管道（并发版，参考 Bootstrap 验证方案）"""

    MAX_CONSECUTIVE_FAILURES = 10
    CIRCUIT_BREAK_PAUSE = 30.0

    def __init__(
        self,
        db_path: str = "./data/warehouse/stock.duckdb",
        workers: int = 6,
    ):
        self.db_path = db_path
        self.workers = workers
        self.client = DuckDBClient(db_path)
        # 与 Bootstrap 相同的采集器配置（已验证可用）
        self.collector = AkShareCollector(
            max_retries=3,
            base_delay=1.0,
            request_interval=(0.1, 0.3),
            cache_ttl_hours=4.0,
        )
        # BaoStock 兜底
        self.bs_collector = BaoStockCollector(
            max_retries=3,
            base_delay=1.0,
            request_interval=(0.3, 0.8),
        )
        self.cleaner = DataCleaner()
        self.transformer = DataTransformer()
        self._db_lock = threading.Lock()
        self._write_buffer: List[pd.DataFrame] = []

    def _update_indexes(self, trade_date: str) -> int:
        """更新主要指数日线。

        此前只有 bootstrap 会写 fact_index_daily，每日更新完全不管，
        导致指数落后个股几个月（大盘概览、持仓超额收益都跟着失真）。
        upsert 按 (code, date) 幂等，所以只补最近 5 天足够。
        """
        from src.data.pipelines.bootstrap_pipeline import MAJOR_INDEXES

        end = trade_date
        start = (datetime.strptime(end, "%Y-%m-%d") - timedelta(days=5)).strftime("%Y-%m-%d")
        # 必须裁剪到表结构：upsert 按 df 全部列拼 INSERT，多带的列会整批失败
        cols = ["code", "date", "open", "high", "low", "close",
                "volume", "amount", "pct_change"]

        done = 0
        for idx_code, idx_name in MAJOR_INDEXES:
            try:
                df = self.collector.get_index_daily(idx_code, start, end)
                if df.empty:
                    logger.warning(f"指数无数据: {idx_name} ({idx_code})")
                    continue
                df["code"] = idx_code
                df = self.transformer.dataframe_to_duckdb_types(df)
                for col in cols:
                    if col not in df.columns:
                        df[col] = None
                with self._db_lock:
                    upsert_dataframe(self.client, "fact_index_daily", df[cols])
                done += 1
                logger.info(f"指数更新: {idx_name} ({idx_code}) {len(df)} 条")
            except Exception as e:
                logger.warning(f"指数更新失败 {idx_name} ({idx_code}): {e}")
        return done

    def run(
        self,
        trade_date: Optional[str] = None,
        codes: Optional[List[str]] = None,
        workers: int = None,  # 保留参数兼容性
        start_date: Optional[str] = None,
    ) -> Dict:
        """
        执行每日增量更新（并发）

        Args:
            trade_date: 指定更新日期（默认今天）
            codes: 指定股票列表（None=dim_stock 全部）
            workers: 忽略（使用构造函数的 workers）
            start_date: 显式指定拉取起始日期。为 None 时按"trade_date 前 5 天"拉取；
                        补历史空档时传此参数（如中断两个月后补齐）

        Returns:
            更新结果摘要
        """
        start_time = datetime.now()

        result = {
            "success": False,
            "trade_date": trade_date,
            "total": 0,
            "updated": 0,
            "skipped": 0,
            "failed": 0,
            "failed_codes": [],
            "errors": [],
        }

        try:
            self.client.ensure_database()

            # 确定股票列表
            if codes:
                stock_codes = [c.strip().zfill(6) for c in codes]
            else:
                df = self.client.query_df(
                    "SELECT code FROM dim_stock WHERE status = 'active' ORDER BY code"
                )
                stock_codes = df["code"].astype(str).str.zfill(6).tolist() if not df.empty else []

            # 过滤北交所等已知无法获取的股票
            stock_codes = filter_obtainable_codes(stock_codes)

            if not stock_codes:
                result["errors"].append("dim_stock 为空，请先运行 bootstrap")
                return result

            result["total"] = len(stock_codes)

            # 确定更新日期
            if not trade_date:
                trade_date = datetime.now().strftime("%Y-%m-%d")
            result["trade_date"] = trade_date

            # 拉取日期范围
            dt = datetime.strptime(trade_date, "%Y-%m-%d")
            if start_date:
                # 显式补档：从这个日期开始保留，覆盖中间所有交易日
                filter_start = start_date
            else:
                # 常规每日更新：往回取 5 天做重叠，防止漏数
                filter_start = (dt - timedelta(days=5)).strftime("%Y-%m-%d")

            # 实际拉取起点再往前推 10 天。原因：采集器的 pct_change 是拿
            # 本次返回窗口内的 close 做 diff 得到的，窗口第一行没有前收盘价，
            # 必然是 NaN。多取 10 天，让"要保留的第一天"也有前收盘价。
            fs_dt = datetime.strptime(filter_start, "%Y-%m-%d")
            fetch_start = (fs_dt - timedelta(days=10)).strftime("%Y-%m-%d")
            fetch_end = trade_date

            logger.info(
                f"开始每日更新: {len(stock_codes)} 只股票, "
                f"拉取 {fetch_start} ~ {fetch_end}（保留 {filter_start} 起）, "
                f"{self.workers} 线程并发"
            )

            updated = 0
            skipped = 0
            failed = 0
            failed_codes = []
            completed_count = 0
            consecutive_failures = 0

            def fetch_one(code: str) -> Tuple[str, Optional[pd.DataFrame], str]:
                """单只股票拉取（线程内执行）"""
                try:
                    df = self.collector.get_stock_daily(code, fetch_start, fetch_end)
                    if df is not None and not df.empty:
                        df = self.cleaner.clean_daily(df)
                        df["date"] = pd.to_datetime(df["date"])
                        # 保留区间的数据（原实现只留 trade_date 一天，
                        # 导致传 start_date 补历史空档时中间日期被全部丢弃）
                        target_df = df[
                            (df["date"] >= pd.Timestamp(filter_start))
                            & (df["date"] <= pd.Timestamp(trade_date))
                        ]
                        if target_df.empty:
                            return (code, None, "skip")
                        target_df = target_df.copy()
                        target_df["code"] = code
                        target_df = self.transformer.dataframe_to_duckdb_types(target_df)
                        return (code, target_df, "ok")
                    return (code, None, "skip")
                except Exception as e:
                    return (code, None, f"fail:{e}")

            with ThreadPoolExecutor(max_workers=self.workers) as executor:
                futures = {executor.submit(fetch_one, code): code for code in stock_codes}

                for future in as_completed(futures):
                    code, df, status = future.result()
                    completed_count += 1

                    if status == "ok" and df is not None:
                        with self._db_lock:
                            self._write_buffer.append(df)
                            updated += 1
                            consecutive_failures = 0
                            if len(self._write_buffer) >= BATCH_WRITE_SIZE:
                                self._flush_buffer()
                    elif status == "skip":
                        skipped += 1
                        consecutive_failures = 0
                    else:
                        # AKShare 失败，尝试 BaoStock 兜底
                        bs_df = self._try_baostock(
                            code, fetch_start, fetch_end, trade_date, filter_start
                        )
                        if bs_df is not None:
                            with self._db_lock:
                                self._write_buffer.append(bs_df)
                                updated += 1
                                consecutive_failures = 0
                        else:
                            failed += 1
                            failed_codes.append(code)
                            consecutive_failures += 1
                            if failed <= 20:
                                result["errors"].append(f"{code}: {status}")

                    # 熔断检查
                    if consecutive_failures >= self.MAX_CONSECUTIVE_FAILURES:
                        logger.warning(
                            f"连续失败 {consecutive_failures} 次，"
                            f"暂停 {self.CIRCUIT_BREAK_PAUSE}s..."
                        )
                        time.sleep(self.CIRCUIT_BREAK_PAUSE)
                        consecutive_failures = 0

                    # 进度报告
                    if completed_count % 200 == 0:
                        elapsed = (datetime.now() - start_time).total_seconds()
                        rate = completed_count / elapsed * 60
                        eta = (len(stock_codes) - completed_count) / max(rate, 1)
                        logger.info(
                            f"进度: {completed_count}/{len(stock_codes)} "
                            f"({completed_count/len(stock_codes)*100:.1f}%) "
                            f"成功={updated} 失败={failed} 跳过={skipped} "
                            f"速率: {rate:.0f} 只/分钟 "
                            f"预计剩余: {eta:.0f} 分钟"
                        )

            # 最终刷写
            with self._db_lock:
                self._flush_buffer()

            # 指数日线：独立失败不影响个股结果
            try:
                result["indexes"] = self._update_indexes(trade_date)
            except Exception as e:
                logger.warning(f"指数更新异常: {e}")
                result["indexes"] = 0

            result["updated"] = updated
            result["skipped"] = skipped
            result["failed"] = failed
            result["failed_codes"] = failed_codes
            result["success"] = failed == 0

            # 更新 watermark
            if updated > 0:
                self._update_watermark(trade_date)

            elapsed = (datetime.now() - start_time).total_seconds()
            result["elapsed_seconds"] = round(elapsed, 1)
            logger.info(
                f"每日更新完成: 成功 {updated}, 失败 {failed}, "
                f"跳过 {skipped}, 耗时 {elapsed:.0f}s ({elapsed/60:.1f}分钟)"
            )

        except Exception as e:
            result["errors"].append(str(e))
            logger.error(f"每日更新异常: {e}")
        finally:
            try:
                self.bs_collector._logout()
            except Exception as exc:
                logger.debug(f"BaoStock 退出登录失败（可忽略）: {exc}")
            self.client.close()

        return result

    def _flush_buffer(self) -> None:
        """批量写入缓冲的 DataFrame"""
        if not self._write_buffer:
            return
        combined = pd.concat(self._write_buffer, ignore_index=True)
        upsert_dataframe(self.client, "fact_stock_daily", combined)
        logger.debug(f"批量写入 {len(self._write_buffer)} 只股票, {len(combined)} 行")
        self._write_buffer = []

    def _try_baostock(
        self, code: str, start_date: str, end_date: str, trade_date: str,
        filter_start: Optional[str] = None,
    ) -> Optional[pd.DataFrame]:
        """
        BaoStock 兜底

        Args:
            start_date: 实际拉取起点（比 filter_start 更早，用于算首日 pct_change）
            filter_start: 要保留的起点，默认与 start_date 相同
        """
        keep_from = filter_start or start_date
        try:
            df = self.bs_collector.get_stock_daily(code, start_date, end_date)
            if df is not None and not df.empty:
                df = self.cleaner.clean_daily(df)
                df["date"] = pd.to_datetime(df["date"])
                target_df = df[
                    (df["date"] >= pd.Timestamp(keep_from))
                    & (df["date"] <= pd.Timestamp(trade_date))
                ]
                if not target_df.empty:
                    target_df = target_df.copy()
                    target_df["code"] = code
                    target_df = self.transformer.dataframe_to_duckdb_types(target_df)
                    return target_df
        except Exception as e:
            logger.debug(f"{code}: BaoStock 兜底失败: {e}")
        return None

    def _update_watermark(self, trade_date: str) -> None:
        """更新数据水位线"""
        try:
            self.client.execute(
                "DELETE FROM source_watermarks WHERE source_name = ? AND table_name = ?",
                ["akshare", "fact_stock_daily"],
            )
            self.client.execute(
                """INSERT INTO source_watermarks
                   (source_name, table_name, last_success_date, updated_at)
                   VALUES (?, ?, ?, ?)""",
                ["akshare", "fact_stock_daily", trade_date, datetime.now()],
            )
        except Exception as e:
            logger.warning(f"更新水位线失败: {e}")
