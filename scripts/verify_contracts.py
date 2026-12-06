#!/usr/bin/env python
# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""
G2 验收脚本：接口契约与失效工具

三项检查：
1. DataSourceProtocol 与实际实现的参数签名一致性（防止 date / target_date 类问题复发）
2. 关键工具的列名契约（code 而非 symbol）
3. 持仓分析、大盘分布、流水线筛选能否真正产出结果

用法:
    python scripts/verify_contracts.py [--db-path PATH]
"""

import argparse
import inspect
import os
import sys
from pathlib import Path

if sys.platform == "win32":
    os.system("chcp 65001 > nul")

sys.path.insert(0, str(Path(__file__).parent.parent))

PASS, FAIL = 0, 0
FAILURES = []


def ok(name: str, detail: str = ""):
    global PASS
    PASS += 1
    print(f"  [ OK ] {name}{(' — ' + detail) if detail else ''}")


def bad(name: str, detail: str):
    global FAIL
    FAIL += 1
    FAILURES.append((name, detail))
    print(f"  [FAIL] {name} — {detail}")


# ----------------------------------------------------------------------
# 1. 协议签名一致性
# ----------------------------------------------------------------------

def check_protocol_signatures():
    from src.types import DataSourceProtocol, ExtendedDataSourceProtocol
    from src.data.unified_data_source import UnifiedDataSource

    protocols = [DataSourceProtocol, ExtendedDataSourceProtocol]
    seen = set()
    mismatches = []

    for proto in protocols:
        for name, member in vars(proto).items():
            if name.startswith("_") or not callable(member) or name in seen:
                continue
            if not hasattr(UnifiedDataSource, name):
                mismatches.append(f"{name}: 协议声明了但实现缺失")
                continue
            seen.add(name)
            proto_params = list(inspect.signature(member).parameters)
            impl_params = list(inspect.signature(getattr(UnifiedDataSource, name)).parameters)
            if proto_params != impl_params:
                mismatches.append(f"{name}: 协议={proto_params} 实现={impl_params}")

    if mismatches:
        bad("协议/实现签名一致", "；".join(mismatches))
    else:
        ok("协议/实现签名一致", f"已核对 {len(seen)} 个方法")


# ----------------------------------------------------------------------
# 2. 列名契约
# ----------------------------------------------------------------------

def check_column_contract(db_path: str):
    from src.data.unified_data_source import UnifiedDataSource

    ds = UnifiedDataSource(db_path=db_path)

    market = ds.get_market_daily()
    required = {"code", "name", "close", "pct_change", "turnover", "pe", "pb", "industry"}
    missing = required - set(market.columns)
    if missing:
        bad("get_market_daily 列契约", f"缺少 {sorted(missing)}")
    else:
        ok("get_market_daily 列契约", f"{len(market)} 行 × {len(market.columns)} 列")

    stocks = ds.list_all_stocks()
    if "code" not in stocks.columns:
        bad("list_all_stocks 列契约", f"缺少 code，实际列 {list(stocks.columns)}")
    else:
        ok("list_all_stocks 列契约", f"{len(stocks)} 只")

    daily = ds.get_stock_daily("600036")
    if "date" not in daily.columns:
        bad("get_stock_daily 列契约", f"缺少 date，实际列 {list(daily.columns)}")
    else:
        ok("get_stock_daily 列契约", f"{len(daily)} 行")

    # 批量取数
    batch = ds.get_stocks_daily(["600036", "000001", "600519"])
    if not isinstance(batch, dict) or len(batch) < 2:
        bad("get_stocks_daily 批量取数", f"返回 {type(batch).__name__}，期望 {{code: df}}")
    else:
        ok("get_stocks_daily 批量取数", f"{len(batch)} 只")


# ----------------------------------------------------------------------
# 3. 功能验收
# ----------------------------------------------------------------------

def check_market_distribution(db_path: str):
    from src.data.unified_data_source import UnifiedDataSource
    from src.conversation.tools.market_tool import MarketOverviewTool

    ds = UnifiedDataSource(db_path=db_path)
    tool = MarketOverviewTool(ds)
    dist = tool._get_distribution()

    if not dist:
        bad("大盘涨跌分布", "返回空 dict（说明取数或阈值失败）")
        return

    total = sum(dist.values())
    limit_up, limit_down = dist.get("涨停", 0), dist.get("跌停", 0)

    problems = []
    if total < 1000:
        problems.append(f"样本仅 {total} 只，明显偏少")
    if limit_up > total * 0.2:
        problems.append(f"涨停 {limit_up} 家占比 {limit_up / total:.1%}，阈值疑似仍错")
    if limit_down > total * 0.2:
        problems.append(f"跌停 {limit_down} 家占比 {limit_down / total:.1%}")

    if problems:
        bad("大盘涨跌分布", "；".join(problems) + f" 明细={dist}")
    else:
        ok("大盘涨跌分布", f"{total} 只，涨停 {limit_up} / 跌停 {limit_down}")


def check_portfolio(db_path: str):
    from src.data.unified_data_source import UnifiedDataSource
    from src.conversation.tools.portfolio_tool import PortfolioAnalyzeTool

    ds = UnifiedDataSource(db_path=db_path)
    tool = PortfolioAnalyzeTool(ds, lookback_days=180)

    positions = [
        {"code": "600036", "name": "招商银行", "shares": 1000, "cost": 38.5},
        {"code": "000001", "name": "平安银行", "shares": 2000, "cost": 11.2},
    ]
    result = tool.execute(positions=positions)

    if not result.success:
        bad("持仓分析", f"失败: {result.message}")
        return

    text = result.display_text or ""
    if "600036" not in text and "招商银行" not in text:
        bad("持仓分析", f"输出未包含持仓股票，片段={text[:200]!r}")
        return

    has_risk = any(k in text for k in ("回撤", "波动", "夏普"))
    if not has_risk:
        bad("持仓分析", f"缺少风险指标，片段={text[:200]!r}")
        return

    ok("持仓分析", f"输出 {len(text)} 字符，含风险指标")


def check_pipeline(db_path: str):
    from src.application.pipeline import AnalysisPipeline
    from src.analysis.strategies.value_strategy import ValueStrategy
    from src.data.unified_data_source import UnifiedDataSource

    ds = UnifiedDataSource(db_path=db_path)
    pipe = AnalysisPipeline(ds)

    try:
        result = pipe.run(strategy=ValueStrategy(pe_max=20), top_n=5, analyze_top_n=2)
    except Exception as e:
        bad("分析流水线", f"{type(e).__name__}: {e}")
        return

    if not result.screened_codes:
        bad("分析流水线", "screened_codes 为空（symbol/code 列名问题未修好）")
    else:
        ok("分析流水线", f"筛出 {len(result.screened_codes)} 只 → {result.screened_codes[:3]}")


def main():
    global FAIL
    ap = argparse.ArgumentParser()
    ap.add_argument("--db-path", default="./data/warehouse/stock.duckdb")
    args = ap.parse_args()

    print("=" * 64)
    print("G2 验收：接口契约与失效工具")
    print(f"数据库: {args.db_path}")
    print("=" * 64)

    steps = [
        ("协议签名", check_protocol_signatures),
        ("列名契约", lambda: check_column_contract(args.db_path)),
        ("大盘分布", lambda: check_market_distribution(args.db_path)),
        ("持仓分析", lambda: check_portfolio(args.db_path)),
        ("分析流水线", lambda: check_pipeline(args.db_path)),
    ]

    for name, fn in steps:
        print(f"\n[{name}]")
        try:
            fn()
        except Exception as e:
            import traceback
            bad(name, f"执行异常 {type(e).__name__}: {e}")
            traceback.print_exc()

    print("\n" + "=" * 64)
    print(f"结果: {PASS} 通过 / {FAIL} 失败")
    print("=" * 64)
    for name, detail in FAILURES:
        print(f"  - {name}: {detail}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
