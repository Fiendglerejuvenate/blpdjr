# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
估值历史回补脚本（PE-TTM / PB 时间序列）

背景：
    原先 fact_stock_valuation 只有 pull_valuation.py 写入的**单日快照**，
    无法计算"当前 PE 处于历史百分位"这类分析。

    本脚本用 AKShare 的百度股市通接口回补每日估值序列，公司级 PE/PB 可回溯 3 年。
    数据源免费，不需要 Tushare。

用法:
    # 先小样本验证（10 只）
    python scripts/backfill_valuation.py --limit 10

    # 指定股票
    python scripts/backfill_valuation.py --codes 600036,000001

    # 全市场（默认从 2024-01-01 起，4 线程，中断可重跑自动续传）
    python scripts/backfill_valuation.py --workers 4

    # 仅看将拉取什么，不写库
    python scripts/backfill_valuation.py --limit 5 --dry-run
"""

import argparse
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime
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

TABLE_NAME = "fact_stock_valuation"

# 必须与采集器实际写入的 source 值一致（akshare_valuation.py 中写的是 baidu_ttm），
# 否则续传检查查不到已完成记录，会重复全量拉取。
SOURCE_NAME = "baidu_ttm"

# 单线程共享 Collector 不是线程安全的（限流状态共享），用 thread-local 隔离
_local = threading.local()


def get_collector(period: str) -> AkShareValuationCollector:
    """获取当前线程的采集器实例"""
    key = f"collector_{period}"
    collector = getattr(_local, key, None)
    if collector is None:
        collector = AkShareValuationCollector(
            max_retries=3,
            base_delay=1.0,
            request_interval=(0.3, 0.8),
        )
        setattr(_local, key, collector)
    return collector


def parse_args():
    p = argparse.ArgumentParser(description="回补 PE/PB 估值时间序列到 DuckDB")
    p.add_argument("--db-path", default="./data/warehouse/stock.duckdb")
    p.add_argument("--start", default="2024-01-01", help="起始日期（默认 2024-01-01）")
    p.add_argument("--end", default=None, help="结束日期（默认今天）")
    p.add_argument("--period", default="近三年",
                   choices=["近一年", "近三年", "近五年", "全部"],
                   help="百度接口周期。注意：近五年/全部会被降采样，日粒度请用近一年/近三年")
    p.add_argument("--codes", default=None, help="指定股票代码，逗号分隔")
    p.add_argument("--limit", type=int, default=None, help="只处理前 N 只（调试用）")
    p.add_argument("--workers", type=int, default=4, help="并发线程数（默认 4）")
    p.add_argument("--flush-every", type=int, default=100,
                   help="每处理 N 只就落库一次（默认 100，中断只损失最后一批）")
    p.add_argument("--dry-run", action="store_true", help="只拉取不写库")
    p.add_argument("--force", action="store_true", help="忽略续传检查，强制重拉")
    p.add_argument("--align-calendar", action="store_true",
                   help="只保留 fact_stock_daily 中存在的交易日（更严格，但会丢掉日K尚未回补的日期）")
    return p.parse_args()


def load_target_codes(client: DuckDBClient, args) -> list:
    """确定待回补的股票列表"""
    if args.codes:
        codes = [c.strip().zfill(6) for c in args.codes.split(",") if c.strip()]
        print(f"股票池: {len(codes)} 只（命令行指定）")
        return codes

    df = client.query_df("SELECT code FROM dim_stock ORDER BY code")
    if df.empty:
        print("dim_stock 为空，请先运行 scripts/init_warehouse.py 或 bootstrap")
        return []
    codes = df["code"].astype(str).str.zfill(6).tolist()

    if args.limit:
        codes = codes[: args.limit]

    print(f"股票池: {len(codes)} 只（来自 dim_stock）")
    return codes


def filter_resume(client: DuckDBClient, codes: list, start: date, force: bool) -> list:
    """
    续传过滤：跳过本地已有充足覆盖的股票

    判定标准：本地记录数 >= 该股票应有交易日的 80%
    """
    if force:
        return codes

    try:
        done_df = client.query_df(
            """
            SELECT code, COUNT(*) AS n, MAX(trade_date) AS max_d
            FROM fact_stock_valuation
            WHERE source = ? AND trade_date >= ?
            GROUP BY code
            """,
            [SOURCE_NAME, start],
        )
    except Exception:
        return codes

    if done_df.empty:
        return codes

    # 粗估应有交易日：工作日数量 × 0.92（扣除节假日）
    today = date.today()
    business_days = pd.bdate_range(start=start, end=today)
    expected = int(len(business_days) * 0.92)
    threshold = max(int(expected * 0.8), 20)

    complete = set(
        done_df.loc[done_df["n"] >= threshold, "code"].astype(str).str.zfill(6)
    )
    remaining = [c for c in codes if c not in complete]

    print(f"续传检查: 已完成 {len(complete)} 只（阈值 {threshold} 条），待处理 {len(remaining)} 只")
    return remaining


def align_to_calendar(client: DuckDBClient, df: pd.DataFrame, start: date) -> pd.DataFrame:
    """只保留真实交易日"""
    try:
        cal = client.query_df(
            "SELECT DISTINCT date FROM fact_stock_daily WHERE date >= ?", [start]
        )
        if cal.empty:
            return df
        valid = set(pd.to_datetime(cal["date"]).dt.date)
        return df[df["trade_date"].dt.date.isin(valid)]
    except Exception as e:
        logger.warning(f"交易日历对齐失败，保留原始日期: {e}")
        return df


def fetch_one(code: str, start: date, end: date, period: str) -> tuple:
    """拉取单只股票估值序列"""
    try:
        collector = get_collector(period)
        df = collector.get_valuation_history(code, period=period, start_date=start)
        if df.empty:
            return code, None, "空数据"
        df = df[df["trade_date"] <= pd.Timestamp(end)]
        # 去掉周末（百度返回自然日）
        df = df[df["trade_date"].dt.weekday < 5]
        return code, df, None
    except Exception as e:
        return code, None, f"{type(e).__name__}: {e}"


def main():
    args = parse_args()
    start = datetime.strptime(args.start, "%Y-%m-%d").date()
    end = datetime.strptime(args.end, "%Y-%m-%d").date() if args.end else date.today()

    print("\n" + "=" * 64)
    print("估值历史回补（AKShare 百度股市通 → fact_stock_valuation）")
    print("=" * 64)
    print(f"日期范围: {start} ~ {end}")
    print(f"周期参数: {args.period}   并发: {args.workers}   数据库: {args.db_path}")
    if args.dry_run:
        print("模式: DRY-RUN（不写库）")
    print("=" * 64)

    client = DuckDBClient(args.db_path)
    client.ensure_database()

    codes = load_target_codes(client, args)
    if not codes:
        return False

    codes = filter_resume(client, codes, start, args.force)
    if not codes:
        print("\n所有股票均已覆盖，无需回补（用 --force 可强制重拉）")
        client.close()
        return True

    # 并发拉取 + 分批落库
    # 关键：每 flush_every 只就写一次库。这样中断只损失最后一批，
    # 重跑时靠 filter_resume 自动跳过已完成部分（此前是全部拉完才写，中断即清零）。
    buffer, failures = [], []
    written = 0
    done = 0
    total = len(codes)
    t0 = datetime.now()
    date_min, date_max = None, None
    covered_codes = set()

    def flush(buf: list) -> int:
        """把缓冲区数据对齐交易日并写库，返回写入行数"""
        if not buf:
            return 0
        batch = pd.concat(buf, ignore_index=True)
        if args.align_calendar:
            batch = align_to_calendar(client, batch, start)
        if batch.empty:
            return 0
        return upsert_dataframe(client, TABLE_NAME, batch)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            pool.submit(fetch_one, c, start, end, args.period): c for c in codes
        }
        for fut in as_completed(futures):
            code, df, err = fut.result()
            done += 1
            if err:
                failures.append({"code": code, "error": err})
            else:
                buffer.append(df)
                covered_codes.add(code)
                d0, d1 = df["trade_date"].min(), df["trade_date"].max()
                date_min = d0 if date_min is None or d0 < date_min else date_min
                date_max = d1 if date_max is None or d1 > date_max else date_max

            # 攒够一批就落库（dry-run 不落库）
            if not args.dry_run and len(buffer) >= args.flush_every:
                written += flush(buffer)
                buffer.clear()

            if done % 25 == 0 or done == total:
                elapsed = (datetime.now() - t0).total_seconds()
                rate = done / elapsed if elapsed > 0 else 0
                eta = (total - done) / rate if rate > 0 else 0
                print(
                    f"  进度 {done}/{total} ({done / total * 100:.1f}%) "
                    f"| 成功 {len(covered_codes)} 失败 {len(failures)} "
                    f"| 已写入 {written} 行 "
                    f"| {rate:.1f} 只/秒 | 剩余约 {eta / 60:.1f} 分钟",
                    flush=True,
                )

    # 收尾 flush
    if not args.dry_run and buffer:
        written += flush(buffer)
        buffer.clear()

    if not covered_codes:
        print("\n全部失败，未获取到任何数据")
        print("前 5 条错误:")
        for f in failures[:5]:
            print(f"  {f['code']}: {f['error']}")
        client.close()
        return False

    if args.dry_run:
        print(f"\nDRY-RUN：本次可获取 {len(covered_codes)} 只股票、"
              f"{date_min.date()} ~ {date_max.date()}")
        client.close()
        return True

    # 更新水位线
    client.execute(
        "DELETE FROM source_watermarks WHERE source_name = ? AND table_name = ?",
        [SOURCE_NAME, TABLE_NAME],
    )
    client.execute(
        """
        INSERT INTO source_watermarks (source_name, table_name, last_success_date, updated_at)
        VALUES (?, ?, ?, ?)
        """,
        [SOURCE_NAME, TABLE_NAME, date_max.date(), datetime.now()],
    )

    # 汇总
    print("\n" + "=" * 64)
    print("回补完成")
    print("=" * 64)
    print(f"写入行数:     {written}")
    print(f"覆盖股票:     {len(covered_codes)} 只")
    print(f"日期范围:     {date_min.date()} ~ {date_max.date()}")
    if failures:
        print(f"失败股票:     {len(failures)} 只（可重跑续传）")

    stats = client.query_df(
        """
        SELECT source, COUNT(*) AS rows, COUNT(DISTINCT code) AS stocks,
               MIN(trade_date) AS d0, MAX(trade_date) AS d1
        FROM fact_stock_valuation GROUP BY source ORDER BY rows DESC
        """
    )
    print("\n表中现有数据分布:")
    print(stats.to_string(index=False))

    if failures:
        fail_path = Path("data/backfill_valuation_failed.json")
        fail_path.parent.mkdir(parents=True, exist_ok=True)
        fail_path.write_text(
            json.dumps(failures, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"\n失败明细已保存: {fail_path}")

    client.close()
    return True


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
