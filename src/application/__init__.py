"""
应用编排层

提供基于LLM的智能分析、报告生成和选股-分析管道功能。
该层组合核心分析层（src/analysis）的量化能力与LLM的智能解读能力。
"""

from src.application.llm_analyzer import LLMStockAnalyzer
from src.application.report_generator import LLMReportGenerator
from src.application.pipeline import AnalysisPipeline, PipelineResult

__all__ = [
    "LLMStockAnalyzer",
    "LLMReportGenerator",
    "AnalysisPipeline",
    "PipelineResult",
]
