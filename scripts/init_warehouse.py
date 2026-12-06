# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
Initialize the local DuckDB warehouse from free public data sources.
"""

import argparse
import json
import os
import sys
from pathlib import Path

# 设置控制台编码
if sys.platform == "win32":
    os.system("chcp 65001 > nul")

# 确保直接执行 scripts/*.py 时也能导入 src 包
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.data.pipelines.bootstrap_pipeline import BootstrapPipeline


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Initialize the local DuckDB warehouse")
    parser.add_argument("--start-date", default=None, help="Backfill start date, e.g. 2022-01-01")
    parser.add_argument("--end-date", default=None, help="Backfill end date, default today")
    parser.add_argument("--db-path", default="./data/warehouse/stock.duckdb")
    parser.add_argument(
        "--codes",
        default=None,
        help="Comma-separated stock codes to backfill, e.g. 600519,000001",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Limit the number of stocks for small-batch initialization",
    )
    parser.add_argument(
        "--skip-index",
        action="store_true",
        default=None,
        help="Skip index backfill to speed up small-batch stock tests",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume from the last bootstrap checkpoint",
    )
    parser.add_argument(
        "--checkpoint-path",
        default=None,
        help="Custom checkpoint file path for bootstrap resume",
    )
    parser.add_argument(
        "--failure-list-path",
        default=None,
        help="Custom failed-codes report file path",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not args.resume and not args.start_date:
        raise SystemExit("--start-date is required unless --resume is used")

    codes = None
    if args.codes:
        codes = [item.strip() for item in args.codes.split(",") if item.strip()]
    include_indexes = None if args.skip_index is None else not args.skip_index

    result = BootstrapPipeline(db_path=args.db_path).run(
        start_date=args.start_date,
        end_date=args.end_date,
        codes=codes,
        limit=args.limit,
        include_indexes=include_indexes,
        resume=args.resume,
        checkpoint_path=args.checkpoint_path,
        failure_list_path=args.failure_list_path,
    )
    print(json.dumps(result, ensure_ascii=False, default=str, indent=2))


if __name__ == "__main__":
    main()
