# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
数仓初始化管道（Bootstrap）

全量拉取 A 股数据写入 DuckDB：
1. 获取全 A 股列表 → dim_stock
2. 并发拉取日K数据 → fact_stock_daily（支持断点续传）
3. 拉取主要指数日K → fact_index_daily

支持：
- checkpoint/resume（每 N 只保存进度）
- 失败列表导出
- ThreadPoolExecutor 并发拉取
- 批量写入 DuckDB
"""

import json
import time
import random
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd

from src.data.warehouse.duckdb_client import DuckDBClient
from src.data.warehouse.upsert import upsert_dataframe
from src.data.collectors.akshare import AkShareCollector
from src.data.processors.cleaner import DataCleaner
from src.data.processors.transformer import DataTransformer
from src.utils.logger import get_logger

logger = get_logger(__name__)

# 主要指数代码
MAJOR_INDEXES = [
    ("000001", "上证指数"),
    ("399001", "深证成指"),
    ("399006", "创业板指"),
    ("000300", "沪深300"),
    ("000905", "中证500"),
    ("000852", "中证1000"),
]

CHECKPOINT_INTERVAL = 100  # 每 100 只保存一次 checkpoint
BATCH_WRITE_SIZE = 50     # 每 50 只批量写入一次


class BootstrapPipeline:
    """数仓全量初始化管道（并发版）"""

    def __init__(
        self,
        db_path: str = "./data/warehouse/stock.duckdb",
        workers: int = 6,
    ):
        self.db_path = db_path
        self.workers = workers
        self.client = DuckDBClient(db_path)
        # 腾讯源响应快，无需过度限流
        self.collector = AkShareCollector(
            max_retries=3,
            base_delay=1.0,
            request_interval=(0.1, 0.3),
            cache_ttl_hours=4.0,
        )
        self.cleaner = DataCleaner()
        self.transformer = DataTransformer()
        self._db_lock = threading.Lock()
        self._write_buffer: List[pd.DataFrame] = []

    def run(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        codes: Optional[List[str]] = None,
        limit: Optional[int] = None,
        include_indexes: Optional[bool] = True,
        resume: bool = False,
        checkpoint_path: Optional[str] = None,
        failure_list_path: Optional[str] = None,
    ) -> Dict:
        """
        执行全量初始化

        Args:
            start_date: 回填起始日期 (YYYY-MM-DD)
            end_date: 回填结束日期（默认今天）
            codes: 指定股票列表（None=全部）
            limit: 限制数量（小批量测试用）
            include_indexes: 是否包含指数
            resume: 是否从 checkpoint 恢复
            checkpoint_path: checkpoint 文件路径
            failure_list_path: 失败列表输出路径

        Returns:
            执行结果摘要
        """
        start_time = datetime.now()
        checkpoint_file = Path(checkpoint_path or "./data/warehouse/.bootstrap_checkpoint.json")
        failure_file = Path(failure_list_path or "./data/warehouse/.bootstrap_failures.json")

        self.client.ensure_database()

        result = {
            "success": False,
            "start_time": start_time.isoformat(),
            "stocks_total": 0,
            "stocks_done": 0,
            "stocks_failed": 0,
            "indexes_done": 0,
            "errors": [],
        }

        try:
            # Step 1: 股票列表
            logger.info("=" * 60)
            logger.info("Step 1: 获取全 A 股列表")
            logger.info("=" * 60)

            if codes:
                stock_codes = codes
            else:
                stock_codes = self._init_stock_list()

            if limit:
                stock_codes = stock_codes[:limit]

            result["stocks_total"] = len(stock_codes)
            logger.info(f"股票池: {len(stock_codes)} 只, 并发: {self.workers} 线程")

            # Step 2: 并发日K回填
            logger.info("=" * 60)
            logger.info(f"Step 2: 日K数据回填 ({self.workers} 线程并发)")
            logger.info("=" * 60)

            done_codes = set()
            if resume and checkpoint_file.exists():
                checkpoint = json.loads(checkpoint_file.read_text())
                done_codes = set(checkpoint.get("done_codes", []))
                logger.info(f"从 checkpoint 恢复: 已完成 {len(done_codes)} 只")

            pending_codes = [c for c in stock_codes if c not in done_codes]
            failed_codes = []
            completed_count = 0

            def fetch_one(code: str) -> Tuple[str, Optional[pd.DataFrame], Optional[str]]:
                """单只股票拉取（线程内执行）"""
                try:
                    df = self.collector.get_stock_daily(code, start_date, end_date)
                    if not df.empty:
                        df = self.cleaner.clean_daily(df)
                        df["code"] = code
                        df = self.transformer.dataframe_to_duckdb_types(df)
                        return (code, df, None)
                    return (code, None, "empty_data")
                except Exception as e:
                    return (code, None, str(e))

            with ThreadPoolExecutor(max_workers=self.workers) as executor:
                futures = {executor.submit(fetch_one, code): code for code in pending_codes}

                for future in as_completed(futures):
                    code, df, error = future.result()
                    completed_count += 1

                    if df is not None:
                        with self._db_lock:
                            self._write_buffer.append(df)
                            done_codes.add(code)
                            # 批量写入
                            if len(self._write_buffer) >= BATCH_WRITE_SIZE:
                                self._flush_buffer()
                    else:
                        failed_codes.append({"code": code, "reason": error or "unknown"})

                    # 进度报告
                    if completed_count % 200 == 0:
                        elapsed = (datetime.now() - start_time).total_seconds()
                        rate = completed_count / elapsed * 60
                        eta = (len(pending_codes) - completed_count) / max(rate, 1)
                        logger.info(
                            f"进度: {completed_count}/{len(pending_codes)} "
                            f"({completed_count/len(pending_codes)*100:.1f}%) "
                            f"速率: {rate:.0f} 只/分钟 "
                            f"预计剩余: {eta:.0f} 分钟"
                        )

                    # Checkpoint
                    if completed_count % CHECKPOINT_INTERVAL == 0:
                        with self._db_lock:
                            self._flush_buffer()
                        self._save_checkpoint(checkpoint_file, list(done_codes))

            # 最终刷写
            with self._db_lock:
                self._flush_buffer()

            result["stocks_done"] = len(done_codes)
            result["stocks_failed"] = len(failed_codes)

            # 保存失败列表
            if failed_codes:
                failure_file.parent.mkdir(parents=True, exist_ok=True)
                failure_file.write_text(
                    json.dumps(failed_codes, ensure_ascii=False, indent=2)
                )
                logger.warning(f"失败列表已保存: {failure_file} ({len(failed_codes)} 只)")

            # Step 3: 指数回填
            if include_indexes:
                logger.info("=" * 60)
                logger.info("Step 3: 指数数据回填")
                logger.info("=" * 60)
                idx_done = self._backfill_indexes(start_date, end_date)
                result["indexes_done"] = idx_done

            # 最终 checkpoint
            self._save_checkpoint(checkpoint_file, list(done_codes))
            self._update_watermark(start_date, end_date)

            result["success"] = True
            result["end_time"] = datetime.now().isoformat()
            elapsed = (datetime.now() - start_time).total_seconds()
            result["elapsed_seconds"] = round(elapsed, 1)
            logger.info(
                f"Bootstrap 完成! 耗时 {elapsed:.0f}s ({elapsed/60:.1f}分钟), "
                f"成功 {result['stocks_done']}, 失败 {result['stocks_failed']}"
            )

        except Exception as e:
            result["errors"].append(str(e))
            logger.error(f"Bootstrap 异常: {e}")
            self._save_checkpoint(checkpoint_file, list(done_codes))

        finally:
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

    def _init_stock_list(self) -> List[str]:
        """获取并写入全 A 股列表"""
        df = self.collector.get_stock_list()
        if df.empty:
            raise RuntimeError("获取股票列表失败")

        df = self.cleaner.clean_stock_list(df)
        df = self.transformer.dataframe_to_duckdb_types(df)

        for col in ["industry", "list_date", "status", "total_market_cap", "circ_market_cap"]:
            if col not in df.columns:
                df[col] = None

        upsert_dataframe(self.client, "dim_stock", df)
        logger.info(f"dim_stock 写入 {len(df)} 只股票")
        return df["code"].tolist()

    def _backfill_indexes(self, start_date: str, end_date: str) -> int:
        """回填主要指数"""
        # upsert 是按 df 的全部列拼 INSERT，采集器多带的列（如 turnover）
        # 会让整批写入报 Binder Error，所以这里必须显式裁剪到表结构
        index_cols = ["code", "date", "open", "high", "low", "close",
                      "volume", "amount", "pct_change"]
        done = 0
        for idx_code, idx_name in MAJOR_INDEXES:
            try:
                df = self.collector.get_index_daily(idx_code, start_date, end_date)
                if not df.empty:
                    df["code"] = idx_code
                    df = self.transformer.dataframe_to_duckdb_types(df)
                    for col in index_cols:
                        if col not in df.columns:
                            df[col] = None
                    df = df[index_cols]
                    upsert_dataframe(self.client, "fact_index_daily", df)
                    done += 1
                    logger.info(f"  ✓ {idx_name} ({idx_code}): {len(df)} 条")
                else:
                    logger.warning(f"  ✗ {idx_name} ({idx_code}): 无数据")
            except Exception as e:
                logger.warning(f"  ✗ {idx_name} ({idx_code}): {e}")
        return done

    def _save_checkpoint(self, path: Path, done_codes: List[str]) -> None:
        """保存 checkpoint"""
        path.parent.mkdir(parents=True, exist_ok=True)
        checkpoint = {
            "done_codes": done_codes,
            "count": len(done_codes),
            "updated_at": datetime.now().isoformat(),
        }
        path.write_text(json.dumps(checkpoint, ensure_ascii=False))

    def _update_watermark(self, start_date: str, end_date: str) -> None:
        """更新数据水位线"""
        wm_date = end_date or datetime.now().strftime("%Y-%m-%d")
        self.client.execute(
            "DELETE FROM source_watermarks WHERE source_name = ? AND table_name = ?",
            ["akshare", "fact_stock_daily"],
        )
        self.client.execute(
            """INSERT INTO source_watermarks (source_name, table_name, last_success_date, updated_at)
               VALUES (?, ?, ?, ?)""",
            ["akshare", "fact_stock_daily", wm_date, datetime.now()],
        )
