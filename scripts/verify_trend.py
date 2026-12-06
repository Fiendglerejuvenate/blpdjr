#!/usr/bin/env python
# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""
G3 验收脚本：趋势类策略

检查项：
1. trend / ma / macd 三个策略均能产出非空结果
2. 附挂的技术指标（MA20 / DIF / DEA）与独立手算结果一致
3. 单次全市场筛选耗时在可接受范围（< 60 秒）

用法:
    python scripts/verify_trend.py [--db-path PATH]
"""

import argparse
import os
import sys
import time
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
    ap.add_argument("--max-seconds", type=float, default=60.0)
    args = ap.parse_args()

    print("=" * 64)
    print("G3 验收：趋势类策略")
    print(f"数据库: {args.db_path}")
    print("=" * 64)

    from src.data.unified_data_source import UnifiedDataSource
    from src.conversation.tools.screen_tool import ScreenStocksTool
    from src.analysis.indicators import TechnicalIndicators

    ds = UnifiedDataSource(db_path=args.db_path)
    tool = ScreenStocksTool(ds, llm_client=None)

    # --- 1. 三个策略均非空 ---
    print("\n[策略产出]")
    elapsed = {}
    for strategy in ["trend", "ma", "macd"]:
        t0 = time.time()
        result = tool.execute(strategy=strategy, top_n=5)
        elapsed[strategy] = time.time() - t0
        text = result.display_text or ""
        if not result.success:
            bad(f"{strategy} 策略", f"执行失败: {result.message}")
        elif "共筛选出 5 只" not in text:
            bad(f"{strategy} 策略", f"结果为空或数量异常，片段={text[:120]!r}")
        else:
            ok(f"{strategy} 策略", f"{elapsed[strategy]:.1f}s")

    # --- 2. 指标数值核对 ---
    print("\n[指标数值核对]")
    sample = ["600036", "000001", "601318"]
    market = tool._get_market_data()
    if "code" not in market.columns:
        bad("指标核对", "市场数据缺少 code 列")
    else:
        subset = market[market["code"].isin(sample)].copy()
        attached = tool._attach_technical_indicators(subset)

        for code in sample:
            row = attached[attached["code"] == code]
            if row.empty:
                bad(f"{code} 指标", "未附挂指标（可能历史数据不足）")
                continue

            raw = ds.get_stock_daily(code)
            manual = TechnicalIndicators.add_all_indicators(raw.copy())

            checks = {
                "MA20": (row["MA20"].iloc[0], raw["close"].tail(20).mean()),
                "DIF": (row["DIF"].iloc[0], manual["DIF"].iloc[-1]),
                "DEA": (row["DEA"].iloc[0], manual["DEA"].iloc[-1]),
            }
            diffs = {k: abs(a - b) for k, (a, b) in checks.items()}
            worst = max(diffs.items(), key=lambda kv: kv[1])

            # 容差 1e-4：EMA 递推 250 步累积的浮点误差量级约 1e-6，
            # 对 40 元价位而言相对误差 < 1e-7，属正常范围
            if worst[1] > 1e-4:
                bad(f"{code} 指标", f"{worst[0]} 偏差 {worst[1]:.6f}，逐项={diffs}")
            else:
                ok(f"{code} 指标", "MA20/DIF/DEA 与手算完全一致")

    # --- 3. 性能 ---
    print("\n[性能]")
    slowest = max(elapsed.items(), key=lambda kv: kv[1]) if elapsed else ("-", 0)
    if slowest[1] > args.max_seconds:
        bad("筛选耗时", f"{slowest[0]} 用时 {slowest[1]:.1f}s > 阈值 {args.max_seconds}s")
    else:
        ok("筛选耗时", f"最慢 {slowest[0]} {slowest[1]:.1f}s（阈值 {args.max_seconds}s）")

    print("\n" + "=" * 64)
    print(f"结果: {PASS} 通过 / {FAIL} 失败")
    print("=" * 64)
    for name, detail in FAILURES:
        print(f"  - {name}: {detail}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
