# free signals: https://194-242-56-10.sslip.io/m/gh
"""
财务指标回补脚本（ROE / 净利率 / 增长率 / 负债率等）

背景：
    原来基本面分析只有 PE/PB，ROE、销售净利率、营收增长率、资产负债率全为 null，
    "基本面分析师"实际上只有一半能力。本脚本用 AKShare 的新浪财务指标接口
    回补季度财务指标到 fact_financial_indicator 表。

用法:
    python scripts/backfill_financials.py --limit 10
    python scripts/backfill_financials.py --codes 600036,000001
    python scripts/backfill_financials.py --workers 4 --start-year 2023
"""

import argparse
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

if sys.platform == "win32":
    os.system("chcp 65001 > nul")

sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd

from src.data.collectors.akshare_valuation import AkShareValuationCollector
from src.data.warehouse.duckdb_client import DuckDBClient
from src.data.warehouse.upsert import upsert_dataframe
from src.utils.logger import get_logger

logger = get_logger(__name__)

SOURCE_NAME = "akshare_sina"
TABLE_NAME = "fact_financial_indicator"

_local = threading.local()


def get_collector() -> AkShareValuationCollector:
    """获取当前线程的采集器实例"""
    collector = getattr(_local, "collector", None)
    if collector is None:
        collector = AkShareValuationCollector(
            max_retries=3,
            base_delay=1.0,
            request_interval=(0.3, 0.8),
        )
        _local.collector = collector
    return collector


def parse_args():
    p = argparse.ArgumentParser(description="回补财务指标到 DuckDB fact_financial_indicator")
    p.add_argument("--db-path", default="./data/warehouse/stock.duckdb")
    p.add_argument("--start-year", default="2023", help="起始年份（默认 2023）")
    p.add_argument("--codes", default=None, help="指定股票代码，逗号分隔")
    p.add_argument("--limit", type=int, default=None, help="只处理前 N 只（调试用）")
    p.add_argument("--workers", type=int, default=4, help="并发线程数（默认 4）")
    p.add_argument("--batch-size", type=int, default=200, help="每批写库股票数")
    p.add_argument("--dry-run", action="store_true", help="只拉取不写库")
    p.add_argument("--force", action="store_true", help="忽略续传检查，强制重拉")
    return p.parse_args()


def load_target_codes(client: DuckDBClient, args) -> list:
    """确定待回补的股票列表"""
    if args.codes:
        codes = [c.strip().zfill(6) for c in args.codes.split(",") if c.strip()]
        print(f"股票池: {len(codes)} 只（命令行指定）")
        return codes

    df = client.query_df("SELECT code FROM dim_stock ORDER BY code")
    if df.empty:
        print("dim_stock 为空，请先初始化股票列表")
        return []

    codes = df["code"].astype(str).str.zfill(6).tolist()
    if args.limit:
        codes = codes[: args.limit]

    print(f"股票池: {len(codes)} 只（来自 dim_stock）")
    return codes


def filter_resume(client: DuckDBClient, codes: list, start_year: str, force: bool) -> list:
    """续传过滤：跳过已有近期财报的股票"""
    if force:
        return codes

    try:
        done_df = client.query_df(
            "SELECT code, MAX(report_date) AS max_d FROM fact_financial_indicator GROUP BY code"
        )
    except Exception:
        return codes

    if done_df.empty:
        return codes

    # 2023 年起的股票，最新报告期应 >= 当年一季报
    cutoff = pd.Timestamp(f"{start_year}-03-31")
    complete = set(
        done_df.loc[done_df["max_d"] >= cutoff, "code"].astype(str).str.zfill(6)
    )
    remaining = [c for c in codes if c not in complete]

    print(f"续传检查: 已完成 {len(complete)} 只，待处理 {len(remaining)} 只")
    return remaining


def fetch_one(code: str, start_year: str) -> tuple:
    """拉取单只股票财务指标"""
    try:
        collector = get_collector()
        df = collector.get_financial_indicators(code, start_year=start_year)
        if df.empty:
            return code, None, "空数据"
        return code, df, None
    except Exception as e:
        return code, None, f"{type(e).__name__}: {e}"


def main():
    args = parse_args()

    print("\n" + "=" * 64)
    print("财务指标回补（AKShare 新浪财务指标 → fact_financial_indicator）")
    print("=" * 64)
    print(f"起始年份: {args.start_year}   并发: {args.workers}   数据库: {args.db_path}")
    if args.dry_run:
        print("模式: DRY-RUN（不写库）")
    print("=" * 64)

    client = DuckDBClient(args.db_path)
    client.ensure_database()

    codes = load_target_codes(client, args)
    if not codes:
        return False

    codes = filter_resume(client, codes, args.start_year, args.force)
    if not codes:
        print("\n所有股票均已有财务数据，无需回补（--force 可强制重拉）")
        client.close()
        return True

    results, failures = [], []
    done, total = 0, len(codes)
    t0 = datetime.now()

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(fetch_one, c, args.start_year): c for c in codes}
        for fut in as_completed(futures):
            code, df, err = fut.result()
            done += 1
            if err:
                failures.append({"code": code, "error": err})
            else:
                results.append(df)

            if done % 25 == 0 or done == total:
                elapsed = (datetime.now() - t0).total_seconds()
                rate = done / elapsed if elapsed > 0 else 0
                eta = (total - done) / rate if rate > 0 else 0
                print(
                    f"  进度 {done}/{total} ({done / total * 100:.1f}%) "
                    f"| 成功 {len(results)} 失败 {len(failures)} "
                    f"| {rate:.1f} 只/秒 | 剩余约 {eta / 60:.1f} 分钟"
                )

    if not results:
        print("\n全部失败，未获取到任何数据")
        for f in failures[:5]:
            print(f"  {f['code']}: {f['error']}")
        client.close()
        return False

    merged = pd.concat(results, ignore_index=True)
    print(f"\n合计 {len(merged)} 行财务数据，覆盖 {merged['code'].nunique()} 只股票")

    if args.dry_run:
        print("\n样本:")
        print(merged.head(5).to_string())
        print("\nDRY-RUN 结束，未写库")
        client.close()
        return True

    print("\n写入 DuckDB...")
    written = 0
    codes_in_result = merged["code"].unique().tolist()
    for i in range(0, len(codes_in_result), args.batch_size):
        batch_codes = codes_in_result[i: i + args.batch_size]
        batch = merged[merged["code"].isin(batch_codes)]
        written += upsert_dataframe(client, TABLE_NAME, batch)
        print(f"  已写入 {written} 行 / {min(i + args.batch_size, len(codes_in_result))} 只")

    max_date = merged["report_date"].max().date()
    client.execute(
        "DELETE FROM source_watermarks WHERE source_name = ? AND table_name = ?",
        [SOURCE_NAME, TABLE_NAME],
    )
    client.execute(
        """
        INSERT INTO source_watermarks (source_name, table_name, last_success_date, updated_at)
        VALUES (?, ?, ?, ?)
        """,
        [SOURCE_NAME, TABLE_NAME, max_date, datetime.now()],
    )

    print("\n" + "=" * 64)
    print("回补完成")
    print("=" * 64)
    print(f"写入行数:     {written}")
    print(f"覆盖股票:     {merged['code'].nunique()} 只")
    print(f"报告期范围:   {merged['report_date'].min().date()} ~ {max_date}")

    print("\n字段非空率:")
    for col in ["roe", "net_margin", "revenue_growth", "profit_growth", "debt_ratio"]:
        if col in merged.columns:
            print(f"  {col:<16} {merged[col].notna().mean() * 100:>5.1f}%")

    if failures:
        print(f"\n失败股票: {len(failures)} 只（可重跑续传）")
        path = Path("data/backfill_financials_failed.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(failures, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"失败明细已保存: {path}")

    client.close()
    return True


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
