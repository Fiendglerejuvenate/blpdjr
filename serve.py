#!/usr/bin/env python
# free signals: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""本地 Web 对话工作台入口

    python serve.py            # http://127.0.0.1:8765
    python serve.py --port 9000

与 ``interact.py`` 的区别：这里是常驻进程，启动时自己探一次模型连通性并通过
``/api/health`` 暴露给页面；不自动打开浏览器，也不 import ``interact.py``
（后者有模块级副作用，会直接跑起一个 CLI 循环）。

单进程、只绑 ``127.0.0.1``、同一时刻只允许一个分析——与 CLI 互斥（DuckDB 文件锁）。
"""

import argparse
import os
import sys
from pathlib import Path

# loguru 在 import 时读这个变量；访问日志与调试信息都不该刷屏。
os.environ.setdefault("LOGURU_LEVEL", "WARNING")

from dotenv import load_dotenv  # noqa: E402 - 必须早于 src 的模块导入

PROJECT_ROOT = Path(__file__).resolve().parent
STATIC_DIR = PROJECT_ROOT / "src" / "web" / "static"


def _banner() -> None:
    print("=" * 80)
    print("股票分析 Web 工作台")
    print("=" * 80)


def _build_service():
    """初始化数据源、模型与 Agent；失败时返回 ``(None, 错误提示)``。"""
    try:
        from src.conversation import StockAnalysisAgent
        from src.data import get_data_source
        from src.llm import create_llm_pair
        from src.web.service import WebService

        adapter = get_data_source()
        quick_llm, deep_llm = create_llm_pair()
        agent = StockAnalysisAgent(quick_llm, adapter, deep_llm=deep_llm)
        return WebService(agent, adapter), (quick_llm, deep_llm)
    except Exception as exc:  # noqa: BLE001 - 启动失败要给用户一句话
        print(f"初始化失败：{exc}")
        print(
            "请检查 .env 配置以及依赖安装情况；"
            "如需初始化本地数据仓可先运行 scripts/init_warehouse.py"
        )
        return None, None


def _report_llm(service, quick, deep) -> None:
    """探活两次并把结果写进 service，让页面侧栏显示真实可用状态。"""
    from src.llm.health import probe_llm

    quick_ok, quick_info = probe_llm(quick)
    deep_ok, deep_info = probe_llm(deep)
    service.set_llm_status(quick_ok, deep_ok)

    for label, ok, info in (
        ("Quick 模型", quick_ok, quick_info),
        ("Deep 模型", deep_ok, deep_info),
    ):
        if ok:
            print(f"[检查] {label} 连通正常（{info}）")
        else:
            print(f"[警告] {label} 不可用 —— {info}")

    for ok, text in (
        (
            quick_ok,
            "当前 Quick 模型不可用：深度分析、开放式追问、新闻分析都会失败。\n"
            "  纯量化功能（个股分析、选股、对比、大盘概览）仍可使用。",
        ),
        (
            deep_ok,
            "Deep 模型不可用：'深度分析' 会在研究经理 / 组合经理环节失败。",
        ),
    ):
        if not ok:
            print()
            print("!" * 80)
            print(f"  {text}")
            print("!" * 80)
            print()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="启动本地股票分析 Web 工作台")
    parser.add_argument("--port", type=int, default=8765, help="监听端口（默认 8765）")
    args = parser.parse_args(argv)

    _banner()
    load_dotenv()

    print("正在初始化...")
    service, llms = _build_service()
    if service is None:
        return 1
    print("初始化完成！")

    print("正在检查 LLM 连通性...")
    _report_llm(service, llms[0], llms[1])

    from src.web.server import make_server

    try:
        httpd = make_server(service, STATIC_DIR, port=args.port)
    except OSError as exc:
        print(f"启动失败：端口 {args.port} 不可用（{exc}）")
        print("换一个端口重试：python serve.py --port 9000")
        return 1

    host, port = httpd.server_address[0], httpd.server_address[1]
    print()
    print(f"访问地址：http://{host}:{port}")
    print("提示：运行 Web 期间不要同时打开 CLI 或 scripts/（DuckDB 文件锁）")
    print("按 Ctrl+C 停止")
    print("=" * 80)
    print()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n正在停止...")
    finally:
        httpd.shutdown()
        httpd.server_close()
    print("再见！")
    return 0


if __name__ == "__main__":
    sys.exit(main())
