#!/usr/bin/env python
# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""
审查整改验收脚本

覆盖本轮 6 个关键修复，防止回归：
1. 深度分析失败不得返回上一次的报告（跨股票串号）
2. get_stocks_daily 传单个字符串只返回该股票
3. 补档窗口首日 pct_change 不再整日为空
4. 持仓风险指标用完整区间，并标注基准覆盖天数
5. 估值表主键含 source，PE 统一取 baidu_ttm 口径
6. 工具参数传 None 不会覆盖函数默认值（top_n=None 不应退化取全量）

用法:
    python scripts/verify_review_fixes.py [--db-path PATH]
"""

import argparse
import os
import sys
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


class BrokenLLM:
    """模拟 403 的 LLM"""

    model = "broken"

    def chat_with_system(self, **kwargs):
        raise PermissionError("Error code: 403 - Access to model denied")

    def chat(self, *args, **kwargs):
        raise PermissionError("Error code: 403 - Access to model denied")

    def chat_with_system_structured(self, **kwargs):
        raise PermissionError("Error code: 403 - Access to model denied")


# ---------------------------------------------------------------- 1
def check_no_stale_report(adapter):
    from src.conversation.tools.multi_agent_analyze_tool import MultiAgentAnalyzeTool

    tool = MultiAgentAnalyzeTool(
        llm_client=BrokenLLM(), adapter=adapter,
        show_progress=True, verbose=False, deep_llm=BrokenLLM(),
    )

    # 注入"上一次成功分析过 000001"，工作流实例是缓存在工具上的
    wf = tool._get_streaming_workflow()
    wf._state = {
        "final_decision": "【旧报告】买入",
        "stock_name": "上一次的股票",
        "stock_code": "000001",
    }

    result = tool.execute(code="600036")
    text = result.display_text or ""

    problems = []
    if result.success:
        problems.append("失败场景却返回 success=True")
    if "上一次的股票" in text or "旧报告" in text:
        problems.append("输出中夹带了上一次的旧报告")
    if text:
        problems.append(f"失败时不应有报告正文，实际 {len(text)} 字符")

    if problems:
        bad("深度分析不串号", "；".join(problems))
    else:
        ok("深度分析不串号", "失败时返回 success=False 且无正文")


# ---------------------------------------------------------------- 2
def check_batch_string_input(adapter):
    result = adapter.get_stocks_daily("600519")
    keys = sorted(result.keys()) if isinstance(result, dict) else []

    if keys == ["600519"]:
        ok("批量接口字符串入参", f"返回 {keys}")
    else:
        bad("批量接口字符串入参", f"期望 ['600519']，实际 {keys}")

    history = adapter.get_market_history(days=30, codes="600519")
    codes = sorted(history["code"].unique().tolist()) if not history.empty else []
    if codes == ["600519"]:
        ok("历史行情字符串入参", f"返回 {codes}")
    else:
        bad("历史行情字符串入参", f"期望 ['600519']，实际 {codes}")


# ---------------------------------------------------------------- 3
def check_pct_change_not_null(adapter):
    client = adapter.duckdb.client
    row = client.query_df(
        """
        SELECT COUNT(*) AS n,
               SUM(CASE WHEN pct_change IS NULL THEN 1 ELSE 0 END) AS nulls
        FROM fact_stock_daily WHERE date = DATE '2026-09-21'
        """
    ).iloc[0]

    total, nulls = int(row["n"]), int(row["nulls"] or 0)
    if total == 0:
        bad("补档首日涨跌幅", "2026-09-21 无数据，无法判定")
        return

    ratio = 1 - nulls / total
    if ratio > 0.99:
        ok("补档首日涨跌幅", f"非空率 {ratio:.1%}（{total} 行）")
    else:
        bad("补档首日涨跌幅", f"非空率仅 {ratio:.1%}（{nulls}/{total} 为空）")


# ---------------------------------------------------------------- 4
def check_portfolio_coverage(adapter):
    from src.conversation.tools.portfolio_tool import PortfolioAnalyzeTool

    tool = PortfolioAnalyzeTool(adapter, lookback_days=250)
    result = tool.execute(positions=[
        {"code": "600036", "name": "招商银行", "shares": 1000, "cost": 38.5},
    ])

    if not result.success:
        bad("持仓指标区间", f"执行失败: {result.message}")
        return

    text = result.display_text or ""
    if "基准覆盖" in text or "超额收益仅基于" in text:
        ok("持仓指标区间", "输出已标注基准覆盖天数")
    else:
        bad("持仓指标区间", f"输出未标注基准覆盖，片段={text[:160]!r}")


# ---------------------------------------------------------------- 5
def check_valuation_pk(adapter):
    client = adapter.duckdb.client
    rows = client.conn.execute(
        """
        SELECT constraint_column_names FROM duckdb_constraints()
        WHERE table_name = 'fact_stock_valuation' AND constraint_type = 'PRIMARY KEY'
        """
    ).fetchall()

    if not rows:
        bad("估值表主键", "未找到主键定义")
        return

    cols = [str(c).lower() for c in rows[0][0]]
    if "source" not in cols:
        bad("估值表主键", f"主键 {cols} 不含 source")
    else:
        ok("估值表主键", str(cols))

    # PE 应来自 baidu_ttm：抽样比对
    # 用最新交易日而不是写死日期：行情表的 PE 是 "该日或之前最近一条" 估值，
    # 写死日期会随每日更新推进而和行情表取到不同日期的值（假失败）。
    target_date = adapter.get_latest_trading_date()
    market = adapter.get_market_daily(target_date)
    sample = market.dropna(subset=["pe"]).head(5)
    mismatch = []
    for _, row in sample.iterrows():
        got = client.query_scalar(
            """
            SELECT pe FROM fact_stock_valuation
            WHERE code = ? AND source = 'baidu_ttm' AND trade_date <= ?
            ORDER BY trade_date DESC LIMIT 1
            """,
            [row["code"], str(target_date)],
        )
        if got is None or abs(float(got) - float(row["pe"])) > 1e-6:
            mismatch.append(row["code"])

    if mismatch:
        bad("PE 口径来源", f"以下股票 PE 与 baidu_ttm 不一致: {mismatch}")
    else:
        ok("PE 口径来源", "抽样 5 只均来自 baidu_ttm")


# ---------------------------------------------------------------- 6
def check_none_not_override(adapter):
    from src.conversation.agent import StockAnalysisAgent

    agent = StockAnalysisAgent(llm_client=None, adapter=adapter)
    intent = {
        "tool": "screen_stocks",
        "arguments": {"strategy": "value", "top_n": None, "sector": None},
    }
    result = agent._execute_tool_from_intent(intent)

    if not result.success:
        bad("None 不覆盖默认值", f"执行失败: {result.message}")
        return

    count = len(result.data) if hasattr(result.data, "__len__") else 0
    if count == 0:
        bad("None 不覆盖默认值", "无结果，无法判定")
    elif count <= 10:
        ok("None 不覆盖默认值", f"top_n=None 时仍按默认取 {count} 只")
    else:
        bad("None 不覆盖默认值", f"top_n=None 退化为取全量（{count} 只）")


def main():
    global FAIL
    ap = argparse.ArgumentParser()
    ap.add_argument("--db-path", default="./data/warehouse/stock.duckdb")
    args = ap.parse_args()

    print("=" * 64)
    print("审查整改验收")
    print(f"数据库: {args.db_path}")
    print("=" * 64)

    from src.data.unified_data_source import UnifiedDataSource
    adapter = UnifiedDataSource(db_path=args.db_path)

    steps = [
        ("1 深度分析不串号", lambda: check_no_stale_report(adapter)),
        ("2 批量接口字符串入参", lambda: check_batch_string_input(adapter)),
        ("3 补档首日涨跌幅", lambda: check_pct_change_not_null(adapter)),
        ("4 持仓指标区间", lambda: check_portfolio_coverage(adapter)),
        ("5 估值表主键与口径", lambda: check_valuation_pk(adapter)),
        ("6 None 不覆盖默认值", lambda: check_none_not_override(adapter)),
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
