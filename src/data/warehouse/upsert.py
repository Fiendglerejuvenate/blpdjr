# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""
通用 Upsert 工具

DuckDB 原生不支持 INSERT ON CONFLICT，
这里用 DELETE + INSERT 模拟 upsert 语义。
"""

import pandas as pd

from src.data.warehouse.duckdb_client import DuckDBClient
from src.utils.logger import get_logger

logger = get_logger(__name__)

# 各表主键定义
TABLE_PRIMARY_KEYS = {
    "fact_stock_daily": ["code", "date"],
    "fact_index_daily": ["code", "date"],
    "dim_stock": ["code"],
    "fact_stock_valuation": ["code", "trade_date", "source"],
    "fact_financial_indicator": ["code", "report_date"],
    "source_watermarks": ["source_name", "table_name"],
}


def upsert_dataframe(
    client: DuckDBClient,
    table_name: str,
    df: pd.DataFrame,
    pk_columns: list = None,
) -> int:
    """
    Upsert DataFrame 到指定表

    策略：先按主键删除已存在的行，再全量插入。

    Args:
        client: DuckDB 客户端
        table_name: 目标表名
        df: 待写入数据
        pk_columns: 主键列名列表（默认从 TABLE_PRIMARY_KEYS 查找）

    Returns:
        实际写入行数
    """
    if df.empty:
        return 0

    if pk_columns is None:
        pk_columns = TABLE_PRIMARY_KEYS.get(table_name)
        if pk_columns is None:
            raise ValueError(
                f"表 {table_name} 未定义主键，请显式传入 pk_columns"
            )

    # 主键列必须都在 df 里，否则 DELETE 的 join 会报"column not found"，
    # 排查成本很高（错误信息指向 SQL 而非调用方漏列）
    missing = [c for c in pk_columns if c not in df.columns]
    if missing:
        raise ValueError(
            f"写入 {table_name} 的数据缺少主键列 {missing}，"
            f"实际列: {list(df.columns)}"
        )

    # 构造删除条件
    # 使用临时表做 anti-join 删除
    client.conn.register("_upsert_tmp", df)

    # 删除已存在的行
    join_cond = " AND ".join(
        [f"{table_name}.{col} = _upsert_tmp.{col}" for col in pk_columns]
    )
    client.conn.execute(
        f"DELETE FROM {table_name} WHERE EXISTS ("
        f"SELECT 1 FROM _upsert_tmp WHERE {join_cond})"
    )

    # 插入新数据
    columns = ", ".join(df.columns.tolist())
    client.conn.execute(
        f"INSERT INTO {table_name} ({columns}) SELECT {columns} FROM _upsert_tmp"
    )
    client.conn.unregister("_upsert_tmp")

    logger.debug(f"Upserted {len(df)} rows into {table_name}")
    return len(df)
