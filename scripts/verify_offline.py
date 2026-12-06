#!/usr/bin/env python
# free signals: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""
G5 验收脚本：无 LLM 降级与端到端

两种场景各跑一遍 README 命令清单：
  A. llm=None        —— 完全没有 LLM（模拟未配置）
  B. llm=BrokenStub  —— LLM 存在但调用失败（模拟 403 / 额度不足）

判定标准：
  - 不抛异常（无 traceback 逃逸到调用方）
  - 输出非空且不是错误堆栈
  - 依赖 LLM 的功能给出可读的不可用提示

用法:
    python scripts/verify_offline.py [--db-path PATH]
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

# README 命令清单：(指令, 是否依赖 LLM, 期望出现的关键内容)
COMMANDS = [
    ("分析 600036", False, ["综合评分", "技术面"]),
    ("分析平安银行", False, ["综合评分", "技术面"]),
    ("找几只低估值的银行股", False, ["筛选出", "银行"]),
    ("对比 600036 和 000001", False, ["对比", "PE"]),
    ("今天大盘怎么样", False, ["涨跌", "上涨"]),
    ("找出趋势向上的股票", False, ["筛选出", "趋势"]),
    ("深度分析 600036", True, []),
]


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
    """模拟鉴权失败 / 额度不足的 LLM 客户端"""

    model = "broken-model"

    def chat_with_system(self, system_prompt="", user_message="", **kwargs):
        raise PermissionError("Error code: 403 - Access to model denied")

    def chat(self, message, **kwargs):
        raise PermissionError("Error code: 403 - Access to model denied")

    def chat_with_system_structured(self, **kwargs):
        raise PermissionError("Error code: 403 - Access to model denied")


def run_suite(label: str, llm, adapter):
    """用给定的 LLM 配置跑一遍命令清单"""
    print(f"\n{'=' * 64}")
    print(f"场景 {label}")
    print("=" * 64)

    from src.conversation.agent import StockAnalysisAgent

    try:
        agent = StockAnalysisAgent(llm_client=llm, adapter=adapter, deep_llm=llm)
    except Exception as e:
        bad(f"{label} · 构造 Agent", f"{type(e).__name__}: {e}")
        return

    for cmd, needs_llm, expect in COMMANDS:
        tag = f"{label} · {cmd}"
        try:
            out = agent.chat(cmd)
        except Exception as e:
            bad(tag, f"抛出异常 {type(e).__name__}: {e}")
            continue

        if out is None:
            bad(tag, "返回 None")
            continue

        text = str(out).strip()
        if not text:
            bad(tag, "返回空字符串")
            continue

        if "Traceback" in text:
            bad(tag, "输出中含 traceback")
            continue

        head = text.replace("\n", " ")[:70]
        if needs_llm:
            # 应给出明确的不可用提示，而不是含糊的失败
            if any(k in text for k in ("LLM", "不可用", "需要 LLM", "鉴权")):
                ok(tag, head)
            else:
                bad(tag, f"未给出 LLM 不可用提示，输出={head!r}")
        else:
            # 离线功能必须产出实质内容（不只是致歉语或新闻链接）
            if len(text) < 60:
                bad(tag, f"输出过短，疑似失败: {head!r}")
            elif any(k in text for k in ("出错", "失败:", "Traceback")):
                bad(tag, head)
            else:
                missing = [k for k in expect if k not in text]
                if missing:
                    bad(tag, f"缺少关键内容 {missing}，输出={head!r}")
                else:
                    ok(tag, head)


def main():
    global FAIL
    ap = argparse.ArgumentParser()
    ap.add_argument("--db-path", default="./data/warehouse/stock.duckdb")
    args = ap.parse_args()

    print("=" * 64)
    print("G5 验收：无 LLM 降级与端到端")
    print(f"数据库: {args.db_path}")
    print("=" * 64)

    from src.data.unified_data_source import UnifiedDataSource

    # 场景 A：完全没有 LLM
    run_suite("A·无 LLM", None, UnifiedDataSource(db_path=args.db_path))

    # 场景 B：LLM 存在但 403
    run_suite("B·LLM 403", BrokenLLM(), UnifiedDataSource(db_path=args.db_path))

    print("\n" + "=" * 64)
    print(f"结果: {PASS} 通过 / {FAIL} 失败")
    print("=" * 64)
    for name, detail in FAILURES:
        print(f"  - {name}: {detail}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
