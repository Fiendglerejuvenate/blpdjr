# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""
行业分类回补脚本（申万一级行业）

背景：
    dim_stock.industry 原先全为 NULL，导致"找几只低估值的银行股"这类板块筛选
    只能依赖 screen_tool.py 里硬编码的 14 个板块字典（约 150 只股票）。
    本脚本用申万一级行业（31 个行业）为全市场股票建立行业映射。

用法:
    python scripts/backfill_industry.py
    python scripts/backfill_industry.py --dry-run
    python scripts/backfill_industry.py --overwrite   # 覆盖已有 industry 值
"""

import argparse
import json
import os
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

if sys.platform == "win32":
    os.system("chcp 65001 > nul")

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.data.collectors.akshare_valuation import AkShareValuationCollector
from src.data.warehouse.duckdb_client import DuckDBClient
from src.utils.logger import get_logger

logger = get_logger(__name__)

SOURCE_NAME = "sw"
TABLE_NAME = "dim_stock"


def parse_args():
    p = argparse.ArgumentParser(description="用申万一级行业回补 dim_stock.industry")
    p.add_argument("--db-path", default="./data/warehouse/stock.duckdb")
    p.add_argument("--dry-run", action="store_true", help="只拉取不写库")
    p.add_argument("--overwrite", action="store_true", help="覆盖已有的非空 industry 值")
    return p.parse_args()


def main():
    args = parse_args()

    print("\n" + "=" * 64)
    print("行业分类回补（申万一级行业 → dim_stock.industry）")
    print("=" * 64)
    if args.dry_run:
        print("模式: DRY-RUN（不写库）")
    print("=" * 64 + "\n")

    client = DuckDBClient(args.db_path)
    client.ensure_database()

    total_stocks = client.query_scalar("SELECT COUNT(*) FROM dim_stock") or 0
    print(f"dim_stock 股票数: {total_stocks}")

    # 1. 构建行业映射
    print("\n正在拉取申万一级行业成分股...")
    collector = AkShareValuationCollector(base_delay=1.0, request_interval=(0.3, 0.8))
    mapping = collector.get_sw_industry_map(level=1)

    if not mapping:
        print("行业映射为空，回补失败")
        client.close()
        return False

    print(f"\n映射构建完成: {len(mapping)} 只股票，{len(set(mapping.values()))} 个行业")

    # 2. 分布统计
    dist = Counter(mapping.values())
    print("\n各行业股票数:")
    for name, cnt in dist.most_common():
        print(f"  {name:<10} {cnt:>5}")

    # 3. 覆盖情况
    local_codes = set(
        client.query_df("SELECT code FROM dim_stock")["code"].astype(str).str.zfill(6)
    )
    covered = local_codes & set(mapping.keys())
    uncovered = sorted(local_codes - set(mapping.keys()))

    print(f"\n覆盖率: {len(covered)}/{len(local_codes)} "
          f"({len(covered) / max(len(local_codes), 1) * 100:.1f}%)")
    if uncovered:
        print(f"未被申万一级覆盖: {len(uncovered)} 只（多为新股/退市/北交所）")
        print(f"  样例: {', '.join(uncovered[:10])}")

    if args.dry_run:
        print("\n样本映射:")
        for c in list(covered)[:10]:
            print(f"  {c} → {mapping[c]}")
        print("\nDRY-RUN 结束，未写库")
        client.close()
        return True

    # 4. 写库
    print("\n正在写入 dim_stock.industry...")

    if args.overwrite:
        rows = [(mapping[c], c) for c in covered]
    else:
        # 只补空值，不动已有数据
        existing = client.query_df(
            "SELECT code FROM dim_stock WHERE industry IS NOT NULL AND industry <> ''"
        )
        already = set(existing["code"].astype(str).str.zfill(6)) if not existing.empty else set()
        rows = [(mapping[c], c) for c in covered if c not in already]
        if already:
            print(f"  已有 industry 值的股票 {len(already)} 只，跳过（--overwrite 可覆盖）")

    if not rows:
        print("  无需更新的记录")
        client.close()
        return True

    client.conn.executemany(
        "UPDATE dim_stock SET industry = ?, updated_at = current_timestamp WHERE code = ?",
        rows,
    )

    # 5. 水位线
    client.execute(
        "DELETE FROM source_watermarks WHERE source_name = ? AND table_name = ?",
        [SOURCE_NAME, TABLE_NAME],
    )
    client.execute(
        """
        INSERT INTO source_watermarks (source_name, table_name, last_success_date, updated_at)
        VALUES (?, ?, ?, ?)
        """,
        [SOURCE_NAME, TABLE_NAME, datetime.now().date(), datetime.now()],
    )

    # 6. 验证
    verify = client.query_df(
        """
        SELECT COALESCE(industry, '(空)') AS industry, COUNT(*) AS n
        FROM dim_stock GROUP BY 1 ORDER BY n DESC
        """
    )
    null_cnt = int(verify.loc[verify["industry"] == "(空)", "n"].sum()) if not verify.empty else 0

    print("\n" + "=" * 64)
    print("回补完成")
    print("=" * 64)
    print(f"更新行数:     {len(rows)}")
    print(f"行业数量:     {len(set(mapping.values()))}")
    print(f"仍为空值:     {null_cnt} 只")
    print("\n写库后行业分布（前 10）:")
    print(verify.head(10).to_string(index=False))

    # 保存未覆盖清单
    if uncovered:
        path = Path("data/backfill_industry_uncovered.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(uncovered, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"\n未覆盖清单已保存: {path}")

    client.close()
    return True


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
