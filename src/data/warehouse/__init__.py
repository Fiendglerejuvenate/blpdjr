# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""DuckDB 数仓基础设施"""

from src.data.warehouse.duckdb_client import DuckDBClient
from src.data.warehouse.schemas import SCHEMAS, ensure_tables
from src.data.warehouse.upsert import upsert_dataframe

__all__ = ["DuckDBClient", "SCHEMAS", "ensure_tables", "upsert_dataframe"]
