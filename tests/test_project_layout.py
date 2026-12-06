# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""项目布局守卫：已清理的模块不得复活。"""
import importlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

# 每个删除任务把自己的路径追加到这里
DELETED_PATHS: list[str] = [
    "src/agent",
    "src/analysis/llm",
    "src/report",
    "src/analysis/market.py",
    "src/agents/types.py",
    "src/utils/helpers.py",
    "src/data/storage",
    "src/conversation/utils/formatter.py",
    "src/llm/claude_client.py",
    "src/llm/qwen_client.py",
    "src/application/chat_engine.py",
    # 2026-07-29 的一次性脚本（同职责已由 tests/ 与 verify_*.py 覆盖）
    "scripts/demo_analysis_depth.py",
    "scripts/test_akshare_data.py",
    "scripts/test_akshare_stability.py",
    "scripts/test_analysis_modules.py",
    "scripts/test_analyst_team.py",
    "scripts/test_analyst_team_v2.py",
    "scripts/test_baostock_conn.py",
    "scripts/test_enhanced_akshare.py",
    "scripts/test_indicator_apis.py",
    "scripts/test_llm_connection.py",
    "scripts/test_multi_agent_llm.py",
    "scripts/test_unified_data_source.py",
    "scripts/integrate_csmar_data.py",
    "scripts/process_data.py",
    "akshare_stability_report.json",
]


def test_package_imports():
    """门面导入链必须完好：任何 from src.xxx import 都会先执行它。"""
    importlib.import_module("src")


@pytest.mark.parametrize("rel", DELETED_PATHS)
def test_dead_paths_absent(rel):
    assert not (ROOT / rel).exists(), f"{rel} 应已删除，但文件仍在"


def test_no_stale_pyc_in_legacy_dirs():
    assert list(ROOT.glob("src/agent/**/*.pyc")) == []
    assert list(ROOT.glob("src/analysis/llm/**/*.pyc")) == []


def test_removed_providers_rejected(monkeypatch):
    from src.llm import create_llm_client

    # 这两个变量存在时 create_llm_client 会走"方式1"直接返回，不校验 provider
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)

    for provider in ("claude", "qwen"):
        with pytest.raises(ValueError, match="不支持的LLM提供商"):
            create_llm_client(provider=provider, api_key="x", model="y")


# requirements.txt 已移除的依赖：代码里不得再 import，否则装不回来（防回流）
REMOVED_DEPS = [
    "tushare", "aiohttp", "pandas_ta", "langchain", "sqlalchemy",
    "matplotlib", "plotly", "fastapi", "uvicorn", "streamlit",
    "apscheduler", "tqdm", "anthropic", "pytest_asyncio",
]


def test_removed_dependencies_not_imported():
    offenders = []
    for py in (ROOT / "src").rglob("*.py"):
        text = py.read_text(encoding="utf-8", errors="ignore")
        for dep in REMOVED_DEPS:
            if f"import {dep}" in text or f"from {dep}" in text:
                offenders.append(f"{py.relative_to(ROOT)}: {dep}")
    assert offenders == []
