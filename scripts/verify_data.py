#!/usr/bin/env python
# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""
G4 验收脚本：数据完整性与新鲜度

检查三张核心表的覆盖情况：
1. fact_stock_daily     —— 日K是否追平到最近交易日
2. fact_stock_valuation —— PE/PB 时间序列覆盖与新鲜度
3. fact_financial_indicator —— 财务指标覆盖
4. dim_stock.industry   —— 行业填充率

用法:
    python scripts/verify_data.py [--db-path PATH] [--max-stale-days 7]
"""

import argparse
import os
import sys
from datetime import date, datetime
from pathlib import Path

if sys.platform == "win32":
    os.system("chcp 65001 > nul")

sys.path.insert(0, str(Path(__file__).parent.parent))

PASS, FAIL = 0, 0
FAILURES = []


def ok(name, detail=""):
    global PASS
    PASS += 1
    print(f"  [ OK ] {name}{(' — ' + detail) if detail else ''}")


def bad(name, detail):
    global FAIL
    FAIL += 1
    FAILURES.append((name, detail))
    print(f"  [FAIL] {name} — {detail}")


def main():
    global FAIL
    ap = argparse.ArgumentParser()
    ap.add_argument("--db-path", default="./data/warehouse/stock.duckdb")
    ap.add_argument("--max-stale-days", type=int, default=7,
                    help="日K距今最多允许落后几天（默认 7）")
    args = ap.parse_args()

    print("=" * 64)
    print("G4 验收：数据完整性与新鲜度")
    print(f"数据库: {args.db_path}")
    print("=" * 64)

    from src.data.warehouse.duckdb_client import DuckDBClient

    client = DuckDBClient(args.db_path)
    client.ensure_database()

    # ---------- 日K ----------
    print("\n[fact_stock_daily]")
    row = client.query_df(
        """
        SELECT COUNT(*) AS rows, COUNT(DISTINCT code) AS codes,
               COUNT(DISTINCT date) AS days, MIN(date) AS d0, MAX(date) AS d1
        FROM fact_stock_daily
        """
    ).iloc[0]
    print(f"  行数={int(row['rows']):,} 股票={int(row['codes'])} "
          f"交易日={int(row['days'])} 范围={row['d0']} ~ {row['d1']}")

    d1 = row["d1"].date() if hasattr(row["d1"], "date") else row["d1"]
    stale_days = (date.today() - d1).days if d1 else 9999
    if stale_days > args.max_stale_days:
        bad("日K新鲜度", f"最新数据 {row['d1']}，距今天 {stale_days} 天（阈值 {args.max_stale_days} 天）")
    else:
        ok("日K新鲜度", f"落后 {stale_days} 天")

    if int(row["codes"]) < 5000:
        bad("日K股票覆盖", f"仅 {int(row['codes'])} 只，期望 ≥5000")
    else:
        ok("日K股票覆盖", f"{int(row['codes'])} 只")

    # ---------- 估值 ----------
    print("\n[fact_stock_valuation]")
    stats = client.query_df(
        """
        SELECT source, COUNT(*) AS rows, COUNT(DISTINCT code) AS codes,
               COUNT(DISTINCT trade_date) AS days,
               MIN(trade_date) AS d0, MAX(trade_date) AS d1,
               AVG(CASE WHEN pe IS NOT NULL THEN 1.0 ELSE 0 END) AS pe_cov,
               AVG(CASE WHEN pb IS NOT NULL THEN 1.0 ELSE 0 END) AS pb_cov
        FROM fact_stock_valuation
        GROUP BY source ORDER BY rows DESC
        """
    )
    if stats.empty:
        bad("估值数据", "表为空")
    else:
        print(stats.to_string(index=False))

        ts = stats[stats["source"] == "baidu_ttm"]
        if ts.empty:
            bad("估值时间序列", "缺少 baidu_ttm 来源数据（仍只有单日快照）")
        else:
            r = ts.iloc[0]
            if int(r["days"]) < 200:
                bad("估值时间序列", f"仅 {int(r['days'])} 个日期，期望 ≥200（应为多年日序列）")
            else:
                ok("估值时间序列", f"{int(r['days'])} 个日期，{int(r['codes'])} 只股票")

            if float(r["pe_cov"]) < 0.95:
                bad("估值 PE 非空率", f"{float(r['pe_cov']):.1%} < 95%")
            else:
                ok("估值 PE 非空率", f"{float(r['pe_cov']):.1%}")

            v1 = r["d1"].date() if hasattr(r["d1"], "date") else r["d1"]
            val_stale = (date.today() - v1).days
            if val_stale > args.max_stale_days:
                bad("估值新鲜度", f"最新 {r['d1']}，落后 {val_stale} 天")
            else:
                ok("估值新鲜度", f"落后 {val_stale} 天")

    # ---------- 财务 ----------
    print("\n[fact_financial_indicator]")
    fi = client.query_df(
        """
        SELECT COUNT(*) AS rows, COUNT(DISTINCT code) AS codes,
               COUNT(DISTINCT report_date) AS periods,
               MIN(report_date) AS d0, MAX(report_date) AS d1,
               AVG(CASE WHEN roe IS NOT NULL THEN 1.0 ELSE 0 END) AS roe_cov
        FROM fact_financial_indicator
        """
    ).iloc[0]
    print(f"  行数={int(fi['rows']):,} 股票={int(fi['codes'])} "
          f"报告期={int(fi['periods'])} 范围={fi['d0']} ~ {fi['d1']}")

    if int(fi["codes"]) < 4000:
        bad("财务股票覆盖", f"仅 {int(fi['codes'])} 只，期望 ≥4000")
    else:
        ok("财务股票覆盖", f"{int(fi['codes'])} 只")

    if fi["roe_cov"] is None or float(fi["roe_cov"]) < 0.8:
        bad("财务 ROE 非空率", f"{(fi['roe_cov'] or 0):.1%} < 80%")
    else:
        ok("财务 ROE 非空率", f"{float(fi['roe_cov']):.1%}")

    # ---------- 行业 ----------
    print("\n[dim_stock.industry]")
    ind = client.query_df(
        """
        SELECT COUNT(*) AS total,
               COUNT(*) FILTER (WHERE industry IS NOT NULL AND industry <> '') AS filled,
               COUNT(DISTINCT industry) AS kinds
        FROM dim_stock
        """
    ).iloc[0]
    ratio = int(ind["filled"]) / max(int(ind["total"]), 1)
    print(f"  填充 {int(ind['filled'])}/{int(ind['total'])} ({ratio:.1%})，{int(ind['kinds'])} 个行业")
    if ratio < 0.85:
        bad("行业覆盖率", f"{ratio:.1%} < 85%")
    else:
        ok("行业覆盖率", f"{ratio:.1%}，{int(ind['kinds'])} 个行业")

    client.close()

    print("\n" + "=" * 64)
    print(f"结果: {PASS} 通过 / {FAIL} 失败")
    print("=" * 64)
    for name, detail in FAILURES:
        print(f"  - {name}: {detail}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
