# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""
A股智能股票分析系统

基于多Agent + LLM的智能投资分析工具

架构层次:
    src/analysis/       - 纯量化分析（技术指标、形态、量价、策略）
    src/application/    - 应用编排（LLM分析、报告生成、管道）
    src/conversation/   - 对话式Agent（轻量级单Agent交互）
    src/agents/         - 多Agent系统（分析师团队、多空辩论、风险评估）
    src/orchestrator/   - 工作流编排（5步分析流水线）
    src/llm/            - LLM客户端抽象
    src/memory/         - 经验记忆系统
    src/data/           - 数据源（DuckDB仓库 + AKShare）
    src/web/            - Web 工作台（标准库 http.server + SSE）
    src/utils/          - 工具（日志、缓存、错误处理）
"""

__version__ = "2.5.0"
__author__ = "Su"

# 数据层
from src.data import AkShareCollector

# 核心分析层
from src.analysis import (
    PositionAnalyzer,
    StockAnalyzer,
    TechnicalIndicators,
    PatternRecognizer,
    VolumePriceAnalyzer,
    AnalysisContext,
)

# 应用编排层
from src.application import (
    LLMStockAnalyzer,
    LLMReportGenerator,
    AnalysisPipeline,
)

# LLM层
from src.llm import OpenAIClient, PromptManager

__all__ = [
    # 数据
    "AkShareCollector",
    # 核心分析
    "PositionAnalyzer",
    "StockAnalyzer",
    "TechnicalIndicators",
    "PatternRecognizer",
    "VolumePriceAnalyzer",
    "AnalysisContext",
    # 应用编排
    "LLMStockAnalyzer",
    "LLMReportGenerator",
    "AnalysisPipeline",
    # LLM
    "OpenAIClient",
    "PromptManager",
]
