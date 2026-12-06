# free signals: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""
多智能体分析工具

提供深度多智能体协作分析功能
"""

from typing import Dict, Any, Optional, List, Callable
from datetime import datetime

from src.conversation.tools.base import BaseTool, ToolResult
from src.agents.utils.reports import events_block, facts_block
from src.orchestrator.workflow import AnalysisWorkflow, WorkflowConfig
from src.orchestrator.streaming import StreamingWorkflow, StreamEvent, StageStatus
from src.orchestrator.progress_display import RichProgressDisplay, SimpleProgressDisplay
from src.utils.logger import get_logger

logger = get_logger(__name__)


def _last_speech(history: Any, limit: int) -> str:
    """从多空历史里取最后一段发言，截断到 limit。

    DebateCoordinator 的 bull_history / bear_history 是**字符串**（逐轮 ``+=`` 拼接），
    不是列表；按列表取 ``[-1]`` 只会拿到最后一个换行符，摘要就变成空行。
    这里同时兼容字符串与列表两种形状。
    """
    if isinstance(history, (list, tuple)):
        history = history[-1] if history else ""
    text = str(history or "")
    # 只展示最后一轮，避免把历史全量塞进摘要
    idx = text.rfind("[Round ")
    if idx > 0:
        text = text[idx:]
    text = text.strip()
    if len(text) > limit:
        text = text[:limit].rstrip() + "..."
    return text


class MultiAgentAnalyzeTool(BaseTool):
    """
    多智能体分析工具

    特点：
    - 4个专业分析师并行分析
    - 多空辩论决策机制
    - 风险评估团队
    - 经验记忆学习

    与标准分析的区别：
    - 标准分析：单一分析器，快速响应
    - 多智能体分析：多角色协作，深度分析
    """

    def __init__(
        self,
        llm_client,
        adapter,
        search_tool=None,
        config: WorkflowConfig = None,
        show_progress: bool = True,
        verbose: bool = True,
        deep_llm=None
    ):
        """
        初始化工具

        Args:
            llm_client: LLM客户端（quick_llm，用于分析师和辩论者）
            adapter: 数据适配器
            search_tool: 联网搜索工具（用于新闻分析）
            config: 工作流配置
            show_progress: 是否显示进度条
            verbose: 进度条是否显示详细信息
            deep_llm: 深度模型客户端（用于研究经理和投资组合经理）
        """
        self.llm = llm_client
        self.deep_llm = deep_llm
        self.adapter = adapter
        self.search_tool = search_tool
        self.config = config or WorkflowConfig()
        self.show_progress = show_progress
        self.verbose = verbose

        # 工作流实例（延迟初始化）
        self._workflow = None
        self._streaming_workflow = None

    @property
    def name(self) -> str:
        return "multi_agent_analyze"

    @property
    def description(self) -> str:
        return """多智能体协作深度分析股票，提供全面的投资决策报告。

特点：
- 4个专业分析师（技术/基本面/新闻/资金面）并行分析
- 多空辩论机制，避免单一视角偏见
- 风险评估团队，多维度风险分析
- 经验记忆系统，持续学习改进

适用场景：
- 需要深度分析的重要投资决策
- 需要多角度验证的投资机会
- 复杂市场环境下的风险评估

比标准分析更全面，但耗时更长（约60秒）。"""

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "股票代码，6位数字，如'000001'"
                },
                "debate_rounds": {
                    "type": "integer",
                    "default": 2,
                    "description": "多空辩论轮数(1-3)，轮数越多分析越深入"
                },
                "risk_rounds": {
                    "type": "integer",
                    "default": 1,
                    "description": "风险辩论轮数(0-2)"
                },
                "analysts": {
                    "type": "array",
                    "items": {
                        "type": "string",
                        "enum": ["technical", "fundamental", "news", "sentiment"]
                    },
                    "description": "选择参与的分析师类型，默认全部参与"
                },
                "save_memory": {
                    "type": "boolean",
                    "default": True,
                    "description": "是否保存分析经验到记忆系统"
                }
            },
            "required": ["code"]
        }

    @property
    def triggers(self) -> list:
        return [
            "深度分析", "多角度分析", "全面分析", "详细分析",
            "多智能体分析", "深度研究", "全面研究", "专业分析"
        ]

    def _get_workflow(self) -> AnalysisWorkflow:
        """获取或创建工作流实例（延迟初始化）"""
        if self._workflow is None:
            self._workflow = AnalysisWorkflow(
                quick_llm=self.llm,
                deep_llm=self.deep_llm,
                config=self.config,
                adapter=self.adapter,
                search_tool=self.search_tool
            )
        return self._workflow

    def _get_streaming_workflow(self) -> StreamingWorkflow:
        """获取或创建流式工作流实例"""
        if self._streaming_workflow is None:
            self._streaming_workflow = StreamingWorkflow(
                llm_client=self.llm,
                quick_llm=self.llm,
                deep_llm=self.deep_llm,
                config=self.config,
                adapter=self.adapter,
                search_tool=self.search_tool
            )
        return self._streaming_workflow

    def execute(
        self,
        code: str,
        debate_rounds: int = 2,
        risk_rounds: int = 1,
        analysts: List[str] = None,
        save_memory: bool = True,
        event_sink: Optional[Callable[[StreamEvent], None]] = None
    ) -> ToolResult:
        """
        执行多智能体分析

        Args:
            code: 股票代码
            debate_rounds: 辩论轮数 (1-3)
            risk_rounds: 风险辩论轮数 (0-2)
            analysts: 选择的分析师列表
            save_memory: 是否保存记忆
            event_sink: 过程事件接收者；传入时不再占用终端进度条（Web 层用它写 SSE）
        """
        try:
            # 标准化代码
            code = self._normalize_code(code)

            # LLM 前置检查：多智能体全流程依赖 LLM，缺失时直接给出明确提示，
            # 避免用户等待后只看到一条晦涩的"分析失败"
            if self.llm is None:
                return ToolResult(
                    success=False,
                    message=(
                        "深度分析需要 LLM 支持，当前 LLM 服务不可用。\n"
                        "可改用标准分析（'分析 600036'），该功能为量化引擎，无需 LLM。"
                    )
                )

            # 参数校验
            debate_rounds = max(1, min(3, debate_rounds))
            risk_rounds = max(0, min(2, risk_rounds))

            logger.info(f"开始多智能体分析: {code}")
            logger.info(f"配置: 辩论轮数={debate_rounds}, 风险轮数={risk_rounds}, 分析师={analysts}")

            # 更新配置
            self.config.max_debate_rounds = debate_rounds
            self.config.max_risk_rounds = risk_rounds
            self.config.selected_analysts = analysts
            self.config.save_memory = save_memory

            # 获取股票名称
            stock_name = ""
            try:
                stock_info = self.adapter.get_stock_info(code)
                stock_name = stock_info.get("name", "")
            except Exception as exc:
                # 名称只是展示用，取不到就留空，不影响分析主流程
                logger.debug(f"获取股票名称失败 {code}: {exc}")

            start_time = datetime.now()

            # 选择执行模式：流式或阻塞
            # 有 event_sink 时必须走流式路径——过程事件由工作流的 run_streaming 产出；
            # 此时进度显示交给调用方，不再创建终端进度条。
            if event_sink is not None or self.show_progress:
                # 流式执行 + 进度显示
                result = self._execute_with_progress(code, stock_name, event_sink=event_sink)
            else:
                # 阻塞执行（无进度显示）
                workflow = self._get_workflow()
                result = workflow.run(code)

            elapsed = (datetime.now() - start_time).total_seconds()

            logger.info(f"多智能体分析完成，耗时 {elapsed:.1f} 秒")

            # 工作流内部会把异常吞进 state（不向上抛），这里显式检查，
            # 避免把半成品或上一次的报告当成成功结果返回。
            run_error = str(result.get("error") or "")

            # 硬防护：状态里的代码与本次请求不一致 → 一定是陈旧状态
            # （流式工作流实例被缓存在工具上，跨轮复用）
            result_code = str(result.get("stock_code") or "")
            if not run_error and result_code and result_code != code:
                run_error = f"分析状态错配（期望 {code}，实际 {result_code}）"

            if run_error:
                from src.utils.llm_error import classify_llm_error, llm_error_hint

                category = classify_llm_error(run_error)
                if category in ("auth", "quota", "rate_limit"):
                    return ToolResult(
                        success=False,
                        message=(
                            f"深度分析失败：{llm_error_hint(run_error)}。\n"
                            "可改用无需 LLM 的标准分析（'分析 600036'）。"
                        )
                    )
                return ToolResult(
                    success=False,
                    message=f"深度分析未完成：{run_error}"
                )

            # 没有最终决策说明流程没跑完，不能当成功返回
            if not result.get("final_decision"):
                return ToolResult(
                    success=False,
                    message=(
                        "深度分析未产出最终决策（分析师或辩论环节未完成），请重试。\n"
                        "若持续失败，可改用标准分析（'分析 600036'）。"
                    )
                )

            # 格式化输出
            display_text = self._format_result(result, elapsed)

            # 上下文更新
            context_update = {
                "last_analysis": {
                    "code": code,
                    "name": result.get("stock_name", ""),
                    "type": "multi_agent",
                    "timestamp": datetime.now().isoformat(),
                    "elapsed_seconds": elapsed,
                    "final_decision": self._extract_decision(result.get("final_decision", ""))
                }
            }

            return ToolResult(
                success=True,
                data=result,
                display_text=display_text,
                context_update=context_update
            )

        except ValueError as e:
            logger.error(f"参数错误: {e}")
            return ToolResult(success=False, message=str(e))

        except Exception as e:
            logger.error(f"多智能体分析失败: {type(e).__name__}: {e}", exc_info=True)
            from src.utils.llm_error import classify_llm_error, llm_error_hint

            if classify_llm_error(e) in ("auth", "quota", "rate_limit"):
                return ToolResult(
                    success=False,
                    message=(
                        f"深度分析失败：{llm_error_hint(e)}。\n"
                        "可改用无需 LLM 的标准分析（'分析 600036'）。"
                    )
                )
            return ToolResult(success=False, message=f"分析失败: {str(e)}")

    def _execute_with_progress(
        self,
        code: str,
        stock_name: str,
        event_sink: Optional[Callable[[StreamEvent], None]] = None
    ) -> Dict[str, Any]:
        """
        使用进度显示执行分析

        Args:
            code: 股票代码
            stock_name: 股票名称
            event_sink: 过程事件接收者；传入时不创建 RichProgressDisplay

        Returns:
            分析结果
        """
        # 创建进度显示器（事件外送模式下由调用方负责展示，终端不再抢输出）
        display = None
        if event_sink is None:
            display = RichProgressDisplay(verbose=self.verbose)

        # 获取流式工作流
        workflow = self._get_streaming_workflow()

        # 开始进度显示
        if display is not None:
            display.start(code, stock_name)

        # 执行流式分析，同时收集结果
        result = {}
        events = []
        failed_message = None

        try:
            for event in workflow.run_streaming(code, stock_name):
                # 先外送，再走原有收集逻辑
                if event_sink is not None:
                    event_sink(event)
                events.append(event)
                if display is not None:
                    display.update(event)

                # 收集最终结果
                if event.stage == "workflow" and event.status == StageStatus.COMPLETED:
                    result = event.data or {}
                # 记录失败事件：workflow._state 只在成功路径更新，
                # 失败时上层会读到空/旧状态，必须靠事件判断
                if event.stage == "workflow" and event.status == StageStatus.FAILED:
                    failed_message = event.message or "分析失败"

            # 从事件中提取完整结果
            # 如果 workflow.run_streaming 有返回值（生成器的 return）
            # 需要通过 StopIteration 获取
            # 这里我们从 workflow 的状态获取

        except Exception as e:
            logger.error(f"流式执行失败: {e}")
            if display is not None:
                display.error_message = str(e)
                display.finish()
            raise

        # 从 workflow 获取完整状态（内部状态）
        # StreamingWorkflow 会保存状态
        if hasattr(workflow, '_state'):
            result = workflow._state
        elif hasattr(workflow, 'state'):
            result = workflow.state
        else:
            # 从事件数据构建结果
            result = self._build_result_from_events(events, code, stock_name)

        # 失败时把错误注入结果，供 execute() 判断并给出明确提示。
        # 不再用 `not final_decision` 做守卫：本次已收到 FAILED 事件就说明失败是确定的，
        # 若此时状态里还残留 final_decision，那一定是陈旧状态，必须覆盖而不是放过。
        if failed_message:
            result = dict(result or {})
            result["error"] = failed_message
            result["stock_code"] = code
            result["stock_name"] = stock_name

        # 设置结果并完成显示
        if display is not None:
            display.set_result(result)
            display.finish()

        return result

    def _build_result_from_events(
        self,
        events: List[StreamEvent],
        code: str,
        stock_name: str
    ) -> Dict[str, Any]:
        """
        从事件构建结果字典

        Args:
            events: 事件列表
            code: 股票代码
            stock_name: 股票名称

        Returns:
            分析结果
        """
        result = {
            "stock_code": code,
            "stock_name": stock_name,
        }

        for event in events:
            if event.data and isinstance(event.data, dict):
                # 合并事件数据
                if event.stage.startswith("analyst_") and event.stage.endswith("_report"):
                    result[event.stage] = event.data
                elif event.stage == "debate":
                    result["debate_state"] = event.data
                elif event.stage == "risk":
                    result["risk_state"] = event.data
                elif event.stage == "final":
                    result["final_decision"] = event.data.get("decision", "")
                    result["final_rating"] = event.data.get("rating", "持有")
                    result["confidence"] = event.data.get("confidence", 0.5)

        return result

    def _normalize_code(self, code: str) -> str:
        """标准化股票代码"""
        code = str(code).strip().upper()

        # 移除市场前缀
        for prefix in ["SH", "SZ", "BJ"]:
            if code.startswith(prefix):
                code = code[len(prefix):]
                break

        # 移除市场后缀
        code = code.split(".")[0]

        # 补齐6位
        if code.isdigit() and len(code) < 6:
            code = code.zfill(6)

        if not (code.isdigit() and len(code) == 6):
            raise ValueError(f"无效的股票代码: {code}")

        return code

    def _extract_decision(self, text: str) -> str:
        """从决策文本中提取关键决策"""
        text = text.lower()
        if "强烈买入" in text or "重仓" in text:
            return "strong_buy"
        elif "买入" in text or "增持" in text:
            return "buy"
        elif "卖出" in text or "减持" in text:
            return "sell"
        elif "观望" in text or "持有" in text:
            return "hold"
        return "unknown"

    def _format_result(self, result: Dict[str, Any], elapsed: float) -> str:
        """格式化分析结果"""
        lines = []

        # 标题
        stock_name = result.get("stock_name", "")
        stock_code = result.get("stock_code", "")
        lines.append("=" * 60)
        lines.append(f"[AGENT] {stock_name}({stock_code}) 多智能体分析报告")
        lines.append("=" * 60)
        lines.append(f"[TIME] 分析耗时: {elapsed:.1f}秒")

        # 最终决策
        if result.get("final_decision"):
            lines.append("\n## [DECISION] 最终决策")
            lines.append("-" * 40)
            lines.append(result["final_decision"])

        # 多空辩论摘要
        debate_state = result.get("debate_state", {})
        if debate_state:
            lines.append("\n## [DEBATE] 多空辩论摘要")
            lines.append("-" * 40)
            # round_count 记的是发言次数（多空各发一次算一轮）
            speeches = debate_state.get("round_count") or 0
            lines.append(f"辩论轮数: {max(1, (speeches + 1) // 2) if speeches else 0}")

            # 看涨观点摘要
            last_bull = _last_speech(debate_state.get("bull_history"), 200)
            if last_bull:
                lines.append("\n**看涨观点**:")
                lines.append(last_bull)

            # 看跌观点摘要
            last_bear = _last_speech(debate_state.get("bear_history"), 200)
            if last_bear:
                lines.append("\n**看跌观点**:")
                lines.append(last_bear)

            # 研究主管判断
            if debate_state.get("judge_decision"):
                lines.append("\n**研究主管判断**:")
                judge_text = str(debate_state["judge_decision"])
                if len(judge_text) > 300:
                    judge_text = judge_text[:300] + "..."
                lines.append(judge_text)

        # 风险评估摘要
        risk_state = result.get("risk_state", {})
        if risk_state:
            lines.append("\n## [RISK] 风险评估摘要")
            lines.append("-" * 40)

            # 风险辩论观点：协调器写回的是逐轮拼接的字符串，不是列表。
            # 按列表取 [-1] 只会拿到最后一个换行，摘要就成了空行——与多空观点同一类形状不匹配。
            for key, title in (
                ("aggressive_history", "激进观点"),
                ("conservative_history", "保守观点"),
                ("neutral_history", "中性观点"),
            ):
                speech = _last_speech(risk_state.get(key), 150)
                if speech:
                    lines.append(f"\n**{title}**:")
                    lines.append(speech)

            if risk_state.get("judge_decision"):
                lines.append("\n**风险经理判断**:")
                risk_text = risk_state["judge_decision"]
                if len(risk_text) > 200:
                    risk_text = risk_text[:200] + "..."
                lines.append(risk_text)

        # 分析师报告摘要
        lines.append("\n## [ANALYSIS] 分析师观点汇总")
        lines.append("-" * 40)

        analyst_names = {
            "technical_report": "技术分析师",
            "fundamental_report": "基本面分析师",
            "news_report": "新闻分析师",
            "sentiment_report": "资金面分析师"
        }

        has_report = False
        for key, name in analyst_names.items():
            report = result.get(key)
            if report:
                has_report = True
                lines.append(f"\n**{name}**:")
                if isinstance(report, dict):
                    content = report.get("content", str(report))
                else:
                    content = str(report)
                if len(content) > 150:
                    content = content[:150] + "..."
                lines.append(content)
                if isinstance(report, dict):
                    for note in report.get("warnings") or []:
                        lines.append(f"[!] {note}")

        if not has_report:
            lines.append("\n暂无分析师报告")

        # 关键事件与催化剂（新闻分析师提取）：放在正文之外，不受 150 字截断影响
        block = events_block(result)
        if block:
            lines.append("\n" + block)

        # 确定性指标快照（程序计算）：报告里的数字应能在这里核对
        block = facts_block(result)
        if block:
            lines.append("\n" + block)

        # 投资计划
        if result.get("investment_plan"):
            lines.append("\n## [PLAN] 投资计划")
            lines.append("-" * 40)
            lines.append(result["investment_plan"])

        # 免责声明
        lines.append("\n" + "=" * 60)
        lines.append("[WARNING] 以上分析仅供参考，投资需谨慎")
        lines.append("本报告由多智能体系统生成，不构成投资建议")

        return "\n".join(lines)