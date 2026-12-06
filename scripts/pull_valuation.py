# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
全市场 PE/PB 估值数据拉取脚本。

使用腾讯 qt.gtimg.cn 批量获取全 A 股估值快照，
写入 DuckDB fact_stock_valuation 表。

用法:
    python scripts/pull_valuation.py
    python scripts/pull_valuation.py --date 2026-07-25
"""

import sys
import os
from pathlib import Path
import argparse
from datetime import datetime, date

# 设置控制台编码
if sys.platform == "win32":
    os.system("chcp 65001 > nul")

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.data.collectors.tencent_kline import TencentKlineCollector
from src.data.warehouse.duckdb_client import DuckDBClient
from src.data.warehouse.upsert import upsert_dataframe
from src.utils.logger import get_logger

logger = get_logger(__name__)


def parse_args():
    parser = argparse.ArgumentParser(description="拉取全市场 PE/PB 估值快照到 DuckDB")
    parser.add_argument(
        "--date",
        type=str,
        default=None,
        help="指定日期（默认今天），如 2026-07-25",
    )
    parser.add_argument(
        "--db-path",
        type=str,
        default="./data/warehouse/stock.duckdb",
        help="DuckDB 数据文件路径",
    )
    return parser.parse_args()


def main():
    args = parse_args()

    trade_date = args.date or date.today().strftime("%Y-%m-%d")

    print("\n" + "=" * 60)
    print("全市场 PE/PB 估值数据拉取")
    print("=" * 60)
    print(f"目标日期: {trade_date}")
    print(f"数据库: {args.db_path}")
    print(f"运行时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)

    # 初始化
    client = DuckDBClient(args.db_path)
    client.ensure_database()
    collector = TencentKlineCollector(
        timeout=15,
        max_retries=3,
        base_delay=1.0,
        request_interval=(0.3, 0.8),
    )

    # 从 dim_stock 获取全部股票代码
    codes_df = client.query_df("SELECT code FROM dim_stock ORDER BY code")
    if codes_df.empty:
        print("❌ dim_stock 为空，请先运行 bootstrap 初始化股票列表")
        return False
    all_codes = codes_df["code"].astype(str).tolist()
    print(f"股票池: {len(all_codes)} 只（来自 dim_stock）")

    # 批量拉取估值快照
    print("\n正在通过腾讯接口批量拉取估值数据...")
    spot_df = collector.get_valuation_batch(all_codes)

    if spot_df.empty:
        print("❌ 拉取失败：未获取到数据")
        return False

    print(f"✓ 获取到 {len(spot_df)} 只股票估值数据")

    # 准备写入列（只保留表中存在的列）
    valuation_df = spot_df[["code", "pe", "pb"]].copy()
    valuation_df["trade_date"] = trade_date
    valuation_df["source"] = "tencent"

    # Upsert 到 DuckDB
    print("正在写入 DuckDB...")
    rows_written = upsert_dataframe(client, "fact_stock_valuation", valuation_df)

    # 更新 watermark
    client.execute(
        "DELETE FROM source_watermarks WHERE source_name = ? AND table_name = ?",
        ["tencent", "fact_stock_valuation"],
    )
    client.execute(
        """
        INSERT INTO source_watermarks (source_name, table_name, last_success_date, updated_at)
        VALUES (?, ?, ?, ?)
        """,
        ["tencent", "fact_stock_valuation", trade_date, datetime.now()],
    )

    # 统计
    pe_count = int(valuation_df["pe"].notna().sum())
    pb_count = int(valuation_df["pb"].notna().sum())

    print("\n" + "=" * 60)
    print("拉取完成")
    print("=" * 60)
    print(f"写入行数: {rows_written}")
    print(f"PE 非空: {pe_count} ({pe_count / len(valuation_df) * 100:.1f}%)")
    print(f"PB 非空: {pb_count} ({pb_count / len(valuation_df) * 100:.1f}%)")

    # 验证
    verify_df = client.query_df(
        "SELECT COUNT(*) AS total, COUNT(pe) AS pe_cnt, COUNT(pb) AS pb_cnt FROM fact_stock_valuation"
    )
    if not verify_df.empty:
        row = verify_df.iloc[0]
        print(f"\n数据库累计: {int(row['total'])} 行, PE={int(row['pe_cnt'])}, PB={int(row['pb_cnt'])}")

    client.close()
    return True


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
