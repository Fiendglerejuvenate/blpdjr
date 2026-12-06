#!/usr/bin/env python
# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""
G1 验收脚本：数值单位与阈值

验证数据库中的百分数字段（pct_change / turnover / roe）在进入展示层时
不再被二次放大 100 倍。

用法:
    python scripts/verify_units.py
退出码 0 表示全部通过。
"""

import os
import sys
from pathlib import Path

if sys.platform == "win32":
    os.system("chcp 65001 > nul")

sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd

PASS, FAIL = 0, 0
FAILURES = []


def check(name: str, text: str, forbidden: list, expected: list = None):
    """断言文本不包含被放大后的数值，且包含期望数值"""
    global PASS, FAIL
    problems = []
    for bad in forbidden:
        if bad in text:
            problems.append(f"出现异常放大值 {bad!r}")
    if expected:
        for good in expected:
            if good not in text:
                problems.append(f"缺少期望值 {good!r}")

    if problems:
        FAIL += 1
        FAILURES.append((name, problems, text))
        print(f"  [FAIL] {name}: {'; '.join(problems)}")
    else:
        PASS += 1
        print(f"  [ OK ] {name}")


def test_info_tool():
    """个股信息：pct_change=20.02 应显示 +20.02%"""
    from src.conversation.tools.info_tool import StockInfoTool

    tool = StockInfoTool(adapter=None)
    info = {"name": "测试股", "code": "600036", "pe": 6.64, "pb": 0.9, "industry": "银行"}
    latest = pd.Series({
        "close": 23.02, "open": 19.5, "high": 23.5, "low": 19.3,
        "pct_change": 20.02,      # 百分数
        "volume": 48520400.0,     # 股
        "amount": 1972732200.0,
        "turnover": 0.0024,       # 小数比率 = 0.24%
    })
    text = tool._format_info(info, latest)
    check("info_tool 涨跌幅", text, ["2002", "2002.0"], ["+20.02%"])
    check("info_tool 换手率", text, ["240.0", "0.00%"], ["0.24%"])
    check("info_tool 成交量", text, ["4852.04"], ["48.52万手"])


def test_volume_price():
    """量价分析：turnover=2.5 应判 normal，文案 2.50%"""
    from src.analysis.volume_price import VolumePriceAnalyzer

    analyzer = VolumePriceAnalyzer()
    df = pd.DataFrame({
        "close": [10.0] * 30,
        "volume": [1e6] * 30,
        "turnover": [0.025] * 30,   # 小数比率 = 2.5%
    })
    result = analyzer.turnover_analysis(df)
    desc = result.get("description", "") or ""
    status = result.get("turnover_status", "")
    check("volume_price 换手率文案", desc, ["0.03%"], ["2.50%"])
    check("volume_price 换手率状态", f"status={status}", [], ["status=normal"])


def test_context():
    """分析上下文：三点均不该被放大"""
    from src.analysis.context import AnalysisContext

    ctx = AnalysisContext(code="600036", name="测试股")
    ctx.technical = {"price": 23.02, "change_pct": 20.02, "ma": {}, "macd": {}, "kdj": {}, "boll": {}}
    ctx.volume_price = {"turnover": {"current_turnover": 0.0024}}
    ctx.fundamental = {"pe": 6.64, "pb": 0.9, "roe": 12.3}   # 百分数

    prompt = ctx.to_prompt_data()
    check("context.to_prompt_data 涨跌幅", str(prompt.get("change_pct", "")), ["2002.00"], ["20.02"])
    check("context.to_prompt_data 换手率", str(prompt.get("turnover_rate", "")), ["240.00"], ["0.24%"])
    check("context.to_prompt_data ROE", str(prompt.get("roe", "")), ["1230.00"], ["12.30"])

    brief = ctx.to_summary()
    check("context.to_summary 涨跌幅", brief, ["2002.00"], ["+20.02%"])

    detail = ctx.to_detailed_text()
    check("context.to_detailed_text 涨跌幅", detail, ["2002.00"], ["+20.02%"])


def test_compare_tool():
    """对比工具：涨跌幅取 change_pct"""
    from src.conversation.tools.compare_tool import CompareStocksTool
    from src.analysis.context import AnalysisContext

    ctx = AnalysisContext(code="600036", name="招商银行")
    ctx.technical = {"price": 40.5, "change_pct": 1.25}
    ctx.fundamental = {"pe": 6.6, "pb": 0.9}
    ctx.scores = {"overall_score": 78, "rating": "good"}
    ctx.enhanced_trend = {"description": "震荡向上"}

    tool = CompareStocksTool(analyzer=None, adapter=None, llm=None)
    results = [{"context": ctx}]

    data_text = tool._build_comparison_data(results)
    check("compare_tool 明细涨跌幅", data_text, ["125.00", "0.00%"], ["+1.25%"])

    table_text = tool._format_result(results, "（对比分析文本）")
    check("compare_tool 表格涨跌幅", table_text, ["125.00", "+0.00%"], ["+1.25%"])


def test_market_thresholds():
    """大盘分布阈值必须是百分数口径"""
    from src.conversation.tools.market_tool import MarketOverviewTool

    class FakeAdapter:
        def get_latest_trading_date(self):
            return "2026-11-23"

        def get_market_daily(self, target_date=None):
            # 300 只：100 只 +10%（涨停）100 只 +3% 100 只 -2%
            return pd.DataFrame({
                "code": [f"{i:06d}" for i in range(300)],
                "pct_change": [10.0] * 100 + [3.0] * 100 + [-2.0] * 100,
            })

    tool = MarketOverviewTool(FakeAdapter())
    dist = tool._get_distribution()
    expect = {"涨停": 100, "涨幅0-5%": 100, "跌幅0-5%": 100, "跌停": 0}
    problems = [f"{k} 期望 {v} 实际 {dist.get(k)}" for k, v in expect.items() if dist.get(k) != v]
    global PASS, FAIL
    if problems:
        FAIL += 1
        FAILURES.append(("market_tool 涨跌分布", problems, str(dist)))
        print(f"  [FAIL] market_tool 涨跌分布: {'; '.join(problems)}")
    else:
        PASS += 1
        print(f"  [ OK ] market_tool 涨跌分布 {dist}")

    # 平均涨幅不该被放大
    text = tool._format_overview({"date": "2026-11-23", "total_count": 300, "up_count": 200,
                                  "down_count": 100, "flat_count": 0, "limit_up": 100,
                                  "limit_down": 0, "advance_decline_ratio": 2.0,
                                  "avg_pct_change": 4.33}, dist)
    check("market_tool 平均涨幅", text, ["433.00"], ["+4.33%"])


def main():
    global FAIL
    print("=" * 64)
    print("G1 验收：数值单位与阈值")
    print("=" * 64)

    for fn in [test_info_tool, test_volume_price, test_context,
               test_compare_tool, test_market_thresholds]:
        print(f"\n[{fn.__name__}]")
        try:
            fn()
        except Exception as e:
            import traceback
            FAIL += 1
            FAILURES.append((fn.__name__, [f"{type(e).__name__}: {e}"], ""))
            print(f"  [FAIL] 执行异常: {type(e).__name__}: {e}")
            traceback.print_exc()

    print("\n" + "=" * 64)
    print(f"结果: {PASS} 通过 / {FAIL} 失败")
    print("=" * 64)
    if FAILURES:
        print("\n失败明细:")
        for name, problems, snippet in FAILURES:
            print(f"\n- {name}")
            for p in problems:
                print(f"    · {p}")
            if snippet:
                print(f"    输出片段: {snippet[:300]!r}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
