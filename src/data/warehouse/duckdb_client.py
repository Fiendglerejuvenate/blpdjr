# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""
DuckDB 客户端封装

提供连接管理、DDL 初始化、查询和写入操作。
"""

import os
import threading
from pathlib import Path
from typing import Any, List, Optional

import duckdb
import pandas as pd

from src.data.warehouse.schemas import SCHEMAS
from src.utils.logger import get_logger

logger = get_logger(__name__)


class DuckDBClient:
    """DuckDB 数仓客户端"""

    def __init__(self, db_path: str = "./data/warehouse/stock.duckdb"):
        self.db_path = db_path
        self._conn: Optional[duckdb.DuckDBPyConnection] = None
        # DuckDBPyConnection 不是线程安全的：深度分析里 4 个分析师 + 新闻聚合共用一个客户端，
        # 并发 execute 会让 fetchdf() 返回 None（表现为 "'NoneType' object has no attribute 'empty'"）。
        self._lock = threading.RLock()

    @property
    def conn(self) -> duckdb.DuckDBPyConnection:
        if self._conn is None:
            self._connect()
        return self._conn

    def _connect(self) -> None:
        """建立连接，自动创建目录"""
        with self._lock:
            if self._conn is not None:
                return
            db_dir = os.path.dirname(self.db_path)
            if db_dir:
                os.makedirs(db_dir, exist_ok=True)
            self._conn = duckdb.connect(self.db_path)
            logger.debug(f"DuckDB connected: {self.db_path}")

    def ensure_database(self) -> None:
        """确保所有表结构存在"""
        for ddl in SCHEMAS:
            self.conn.execute(ddl)
        self._migrate_valuation_pk()
        logger.info("DuckDB schema ensured")

    def _migrate_valuation_pk(self) -> None:
        """
        估值表主键 (code, trade_date) → (code, trade_date, source)

        旧主键下腾讯动态 PE 与百度 TTM PE 会互相物理覆盖，同一条序列里
        PE 口径前后不一致。DuckDB 不支持 ALTER PRIMARY KEY，只能重建表。
        """
        table = "fact_stock_valuation"

        try:
            rows = self.conn.execute(
                """
                SELECT constraint_column_names FROM duckdb_constraints()
                WHERE table_name = ? AND constraint_type = 'PRIMARY KEY'
                """,
                [table],
            ).fetchall()
        except Exception as e:
            logger.debug(f"读取主键信息失败，跳过迁移检查: {e}")
            return

        if not rows:
            return
        existing_cols = [str(c).lower() for c in rows[0][0]]
        if "source" in existing_cols:
            return

        logger.warning(
            f"{table} 主键为 {existing_cols}，缺少 source，开始迁移"
        )
        tmp = f"{table}__migrating"
        self.conn.execute("BEGIN TRANSACTION")
        try:
            self.conn.execute(f"DROP TABLE IF EXISTS {tmp}")
            self.conn.execute(
                f"""
                CREATE TABLE {tmp} (
                    code        VARCHAR NOT NULL,
                    trade_date  DATE    NOT NULL,
                    pe          DOUBLE,
                    pb          DOUBLE,
                    source      VARCHAR NOT NULL DEFAULT 'tencent',
                    PRIMARY KEY (code, trade_date, source)
                )
                """
            )
            self.conn.execute(
                f"""
                INSERT INTO {tmp} (code, trade_date, pe, pb, source)
                SELECT code, trade_date, pe, pb, COALESCE(source, 'tencent')
                FROM {table}
                """
            )
            self.conn.execute(f"DROP TABLE {table}")
            self.conn.execute(f"ALTER TABLE {tmp} RENAME TO {table}")
            self.conn.execute("COMMIT")
            logger.warning(f"{table} 主键迁移完成")
        except Exception:
            self.conn.execute("ROLLBACK")
            logger.error(f"{table} 主键迁移失败，已回滚", exc_info=True)
            raise

    def execute(self, sql: str, params: Optional[List[Any]] = None) -> None:
        """执行写操作（INSERT/UPDATE/DELETE/DDL）"""
        with self._lock:
            if params:
                self.conn.execute(sql, params)
            else:
                self.conn.execute(sql)

    def query_df(self, sql: str, params: Optional[List[Any]] = None) -> pd.DataFrame:
        """执行查询，返回 DataFrame"""
        with self._lock:
            if params:
                df = self.conn.execute(sql, params).fetchdf()
            else:
                df = self.conn.execute(sql).fetchdf()
        if df is None:  # 并发把连接用坏时的兜底，给出可读的错误而不是 AttributeError
            raise RuntimeError("DuckDB 查询未返回结果对象（可能是并发访问连接）")
        return df

    def query_scalar(self, sql: str, params: Optional[List[Any]] = None) -> Any:
        """执行查询，返回单个标量值"""
        with self._lock:
            if params:
                result = self.conn.execute(sql, params).fetchone()
            else:
                result = self.conn.execute(sql).fetchone()
        return result[0] if result else None

    def write_dataframe(
        self,
        df: pd.DataFrame,
        table_name: str,
        if_exists: str = "append",
    ) -> int:
        """
        将 DataFrame 写入表

        Args:
            df: 数据
            table_name: 目标表名
            if_exists: 'append' | 'replace'

        Returns:
            写入行数
        """
        if df.empty:
            return 0

        with self._lock:
            if if_exists == "replace":
                self.conn.execute(f"DELETE FROM {table_name}")

            # 使用 DuckDB 的 register + INSERT 方式写入
            self.conn.register("_tmp_df", df)
            columns = ", ".join(df.columns.tolist())
            self.conn.execute(
                f"INSERT INTO {table_name} ({columns}) SELECT {columns} FROM _tmp_df"
            )
            self.conn.unregister("_tmp_df")

        return len(df)

    def table_count(self, table_name: str) -> int:
        """获取表行数"""
        return self.query_scalar(f"SELECT COUNT(*) FROM {table_name}") or 0

    def close(self) -> None:
        """关闭连接"""
        if self._conn is not None:
            self._conn.close()
            self._conn = None
            logger.debug("DuckDB connection closed")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
