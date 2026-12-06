# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""
股票分析智能代理

通过自然语言对话执行股票分析任务
"""

from typing import Dict, Any, Optional, List, Callable
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
import inspect
import json
import re
import time
import atexit

from src.conversation.context import AgentContext
from src.conversation.tools.base import BaseTool, ToolResult, ToolRegistry
from src.conversation.tools.analyze_tool import AnalyzeStockTool
from src.conversation.tools.screen_tool import ScreenStocksTool
from src.conversation.tools.compare_tool import CompareStocksTool
from src.conversation.tools.info_tool import StockInfoTool
from src.conversation.tools.market_tool import MarketOverviewTool
from src.conversation.tools.search_tool import WebSearchTool
from src.conversation.utils.stock_resolver import StockResolver
from src.llm.base import BaseLLMClient
from src.application import LLMStockAnalyzer
from src.utils.logger import get_logger
from src.config import get_config

logger = get_logger(__name__)


# ============================================================
# 过程事件与结构化出口
# ============================================================

# 事件接收者：Web 层用它把过程事件写进 SSE 流
EventSink = Callable[[Dict[str, Any]], None]


@dataclass
class ChatOutcome:
    """一次对话的结构化结果

    Attributes:
        text: 给用户看的回复正文（与旧 chat() 的返回值逐字相同）
        tool: 本次调用的工具名，未调用工具时为 None
        intent: 意图解析结果
        result: 工具执行结果，未调用工具或抛出异常时为 None
        error: 异常原文，正常结束为 None
    """

    text: str
    tool: Optional[str] = None
    intent: Optional[Dict[str, Any]] = None
    result: Optional[ToolResult] = None
    error: Optional[str] = None


def _emit_event(
    sink: Optional[EventSink],
    stage: str,
    status: str,
    data: Any = None,
    message: str = "",
) -> None:
    """向外送出一条事件；事件字典固定含 stage/status/data/message/timestamp 五键

    外送失败不能影响分析本身：Web 端断连、事件队列满或序列化出错时，
    吞掉异常只记一条 warning —— 分析结果仍要正常返回。
    """
    if sink is None:
        return
    try:
        sink({
            "stage": stage,
            "status": status,
            "data": data,
            "message": message,
            "timestamp": time.time(),
        })
    except Exception as e:  # noqa: BLE001 - 事件通道故障不应中断分析
        logger.warning(f"事件外送失败（已忽略）: {type(e).__name__}: {e}")


# ============================================================
# 意图识别统计系统
# ============================================================

class IntentStats:
    """意图识别统计"""

    def __init__(self):
        self.total_requests = 0
        self.rule_match_count = 0
        self.llm_fallback_count = 0
        self.intent_distribution = defaultdict(int)
        self.rule_patterns = defaultdict(int)  # 规则模式匹配统计
        self.failed_inputs = []  # 规则匹配失败的输入样本
        self.max_failed_samples = 100  # 最多保存的失败样本数

    def record_rule_match(self, intent: str, pattern: str = ""):
        """记录规则匹配成功"""
        self.total_requests += 1
        self.rule_match_count += 1
        self.intent_distribution[intent] += 1
        if pattern:
            self.rule_patterns[pattern] += 1

    def record_llm_fallback(self, intent: str, user_input: str = ""):
        """记录 LLM 备用路径"""
        self.total_requests += 1
        self.llm_fallback_count += 1
        self.intent_distribution[intent] += 1
        # 保存失败样本（用于后续优化）
        if len(self.failed_inputs) < self.max_failed_samples:
            self.failed_inputs.append({
                "input": user_input,
                "intent": intent,
                "timestamp": datetime.now().isoformat()
            })

    def get_summary(self) -> Dict[str, Any]:
        """获取统计摘要"""
        rule_rate = self.rule_match_count / self.total_requests * 100 if self.total_requests > 0 else 0
        llm_rate = self.llm_fallback_count / self.total_requests * 100 if self.total_requests > 0 else 0

        return {
            "total_requests": self.total_requests,
            "rule_match_count": self.rule_match_count,
            "llm_fallback_count": self.llm_fallback_count,
            "rule_match_rate": f"{rule_rate:.1f}%",
            "llm_fallback_rate": f"{llm_rate:.1f}%",
            "intent_distribution": dict(self.intent_distribution),
            "top_rule_patterns": dict(sorted(
                self.rule_patterns.items(),
                key=lambda x: x[1],
                reverse=True
            )[:10]),
            "failed_samples_count": len(self.failed_inputs)
        }

    def export_report(self, filepath: str = "intent_stats_report.json"):
        """导出统计报告"""
        report = {
            "generated_at": datetime.now().isoformat(),
            "summary": self.get_summary(),
            "failed_samples": self.failed_inputs
        }
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        logger.info(f"意图统计报告已导出：{filepath}")
        return report


# 全局统计实例
_intent_stats = IntentStats()


def get_intent_stats() -> IntentStats:
    """获取全局统计实例"""
    return _intent_stats


def print_intent_stats():
    """打印统计信息到控制台"""
    stats = _intent_stats.get_summary()
    print("\n" + "=" * 60)
    print("意图识别统计")
    print("=" * 60)
    print(f"总请求数：{stats['total_requests']}")
    print(f"规则匹配：{stats['rule_match_count']} ({stats['rule_match_rate']})")
    print(f"LLM 备用：{stats['llm_fallback_count']} ({stats['llm_fallback_rate']})")
    print(f"\n意图分布:")
    for intent, count in stats['intent_distribution'].items():
        print(f"  - {intent}: {count}")
    print(f"\nTop 规则模式:")
    for pattern, count in stats['top_rule_patterns'].items():
        print(f"  - {pattern}: {count}")
    print(f"\n失败样本数：{stats['failed_samples_count']}")
    print("=" * 60)


# 程序退出时自动导出报告
@atexit.register
def _export_stats_on_exit():
    """程序退出时导出统计报告"""
    if _intent_stats.total_requests > 0:
        _intent_stats.export_report()


class StockAnalysisAgent:
    """
    股票分析智能代理

    功能：
    1. 理解自然语言意图
    2. 自动选择并执行工具
    3. 多轮对话支持
    4. 上下文记忆

    支持的操作：
    - 分析单只股票："分析平安银行"
    - 选股筛选："帮我找几只低估值的股票"
    - 股票对比："对比平安银行和招商银行"
    - 查询信息："平安银行的基本信息"
    - 市场概览："今天大盘怎么样"
    - 追问："适合长期持有吗"
    """

    # 系统提示模板
    SYSTEM_PROMPT = """你是一个专业的股票分析助手。你可以使用以下工具帮助用户：

{tools_description}

当前上下文：
{context_summary}

重要规则：
1. 股票代码必须是 6 位数字，如 '000001'
2. 如果用户提到股票名称，需要转换为代码
3. 分析结果后要给出简要解读
4. 始终提示投资风险

当用户提问时，请判断是否需要调用工具：
- 如果需要调用工具，输出 JSON 格式：{{"tool_call": {{"name": "工具名", "arguments": {{...}}}}}}
- 如果不需要工具，直接回复用户问题

请用中文回答。"""

    # 意图识别提示
    INTENT_PROMPT = """分析用户意图并提取参数。

用户消息：{user_message}

可用工具：
{tools_info}

当前上下文：
- 最近分析的股票：{recent_stocks}
- 当前股票：{current_stock}
- 最近筛选结果：{screen_result}

请分析用户意图：
1. 如果用户想分析股票，提取股票代码（必须是6位数字代码，如 600410、000001）
2. 如果用户想选股，提取策略类型和条件
3. 如果用户想对比，提取要对比的股票代码
4. 如果用户在追问，判断是基于哪只股票

重要规则：
- code 字段必须是6位数字代码（如 "600410"），绝对不能是股票名称
- 如果用户只说了名称（如"华胜天成"），你需要转换为对应的6位代码
- 如果无法确定代码，将 code 设为 null，不要填入名称
- 深度分析/全面分析/专业分析 → tool 为 "multi_agent_analyze"
- 普通分析/看看/诊断 → tool 为 "analyze_stock"
- 持仓分析/组合风险 → tool 为 "analyze_portfolio"，提取 positions 数组

示例：
- "深度分析华胜天成" → {{"intent": "analyze", "tool": "multi_agent_analyze", "arguments": {{"code": "600410"}}, "reasoning": "华胜天成代码为600410"}}
- "分析平安银行" → {{"intent": "analyze", "tool": "analyze_stock", "arguments": {{"code": "000001"}}, "reasoning": "平安银行代码为000001"}}
- "找几只低估值的股票" → {{"intent": "screen", "tool": "screen_stocks", "arguments": {{"strategy": "value"}}, "reasoning": "用户想选股"}}
- "分析我的持仓：000001 1000股 成本10.5，600519 100股 成本1800" → {{"intent": "portfolio", "tool": "analyze_portfolio", "arguments": {{"positions": [{{"code": "000001", "shares": 1000, "cost": 10.5}}, {{"code": "600519", "shares": 100, "cost": 1800}}]}}, "reasoning": "用户提供了持仓明细"}}
- "看看我持仓的风险" → {{"intent": "portfolio", "tool": "analyze_portfolio", "arguments": {{"positions": []}}, "reasoning": "用户想分析持仓但未提供具体数据"}}

输出 JSON 格式：
{{"intent": "意图类型", "tool": "工具名或null", "arguments": {{...}}, "reasoning": "判断理由"}}"""

    def __init__(
        self,
        llm_client: BaseLLMClient,
        adapter: Any,
        tools: Optional[List[BaseTool]] = None,
        deep_llm: Optional[BaseLLMClient] = None
    ):
        """
        初始化 Agent

        Args:
            llm_client: LLM 客户端（用作 quick_llm：意图识别、标准分析等）
            adapter: 数据适配器
            tools: 自定义工具列表（可选）
            deep_llm: 深度模型客户端（可选，用于多智能体决策角色）
        """
        self.llm = llm_client
        self.deep_llm = deep_llm
        self.adapter = adapter

        # 初始化上下文
        self.context = AgentContext()

        # 股票名称解析器（注入 LLM 用于智能解析）
        self.resolver = StockResolver(adapter, llm_client=llm_client)

        # LLM 分析器
        self.analyzer = LLMStockAnalyzer(llm_client, adapter)

        # 工具注册表
        self.registry = ToolRegistry()

        # 注册默认工具
        if tools:
            for tool in tools:
                self.registry.register(tool)
        else:
            self._register_default_tools()

        # 对话历史
        self.history: List[Dict[str, str]] = []

        # 本地统计引用
        self.stats = _intent_stats

        # 注册退出时导出
        atexit.register(self._export_stats_on_exit)

    def _export_stats_on_exit(self):
        """退出时导出统计"""
        if self.stats.total_requests > 0:
            self.stats.export_report()

    def _register_default_tools(self):
        """注册默认工具"""
        # 联网搜索工具
        tavily_api_key = get_config("search.tavily.api_key")
        auto_search = get_config("search.auto_search_on_analyze", True)
        search_tool = None

        if tavily_api_key:
            search_tool = WebSearchTool(api_key=tavily_api_key, llm_client=self.llm)
            self.registry.register(search_tool)
            logger.info("联网搜索工具已启用")
        else:
            logger.info("未配置 Tavily API Key，联网搜索功能已禁用")

        # 标准分析工具
        self.registry.register(AnalyzeStockTool(
            self.analyzer,
            search_tool=search_tool if auto_search else None,
            llm_client=self.llm
        ))

        # 多智能体深度分析工具
        from src.conversation.tools.multi_agent_analyze_tool import MultiAgentAnalyzeTool
        self.registry.register(MultiAgentAnalyzeTool(
            llm_client=self.llm,
            adapter=self.adapter,
            search_tool=search_tool if auto_search else None,
            deep_llm=self.deep_llm
        ))
        logger.info("多智能体分析工具已注册")

        # 其他工具
        self.registry.register(ScreenStocksTool(self.adapter, self.llm))
        self.registry.register(CompareStocksTool(self.analyzer, self.adapter, self.llm))
        self.registry.register(StockInfoTool(self.adapter))
        self.registry.register(MarketOverviewTool(self.adapter))

        # 持仓分析工具
        from src.conversation.tools.portfolio_tool import PortfolioAnalyzeTool
        self.registry.register(PortfolioAnalyzeTool(self.adapter))

    def chat(self, user_message: str) -> str:
        """
        处理用户消息

        Args:
            user_message: 用户输入

        Returns:
            AI 回复
        """
        return self.chat_with_trace(user_message).text

    def chat_with_trace(
        self,
        user_message: str,
        event_sink: Optional[EventSink] = None
    ) -> ChatOutcome:
        """
        处理用户消息，并把过程事件外送给调用方

        事件序列：
        - `intent`：意图解析完成，data 含 intent/tool/arguments/matched_pattern
        - `tool:<name>` started：工具开始执行，message 为工具描述首行
        - `tool:<name>` completed/failed：工具结束，message 为 result.message
        - 深度分析工具的 StreamEvent 原样转发（stage 由工作流决定）
        - `reply`：无需工具时直接回复

        Args:
            user_message: 用户输入
            event_sink: 事件接收者；为 None 时行为与旧 chat() 完全一致

        Returns:
            ChatOutcome
        """
        logger.info(f"用户消息：{user_message}")

        # 增加对话轮次
        self.context.increment_turn()

        intent_result: Dict[str, Any] = {}
        tool_name: Optional[str] = None
        result: Optional[ToolResult] = None
        terminal_emitted = False

        try:
            # 1. 解析意图
            intent_result = self._parse_intent(user_message)
            logger.info(f"意图解析：{intent_result}")

            _emit_event(event_sink, "intent", "completed", data={
                "intent": intent_result.get("intent"),
                "tool": intent_result.get("tool"),
                "arguments": intent_result.get("arguments") or {},
                "matched_pattern": intent_result.get("matched_pattern", "")
            })

            # 2. 根据意图执行操作
            if intent_result.get("tool"):
                # 执行工具
                tool_name = intent_result["tool"]
                _emit_event(
                    event_sink, f"tool:{tool_name}", "started",
                    message=self._tool_headline(tool_name)
                )
                result = self._execute_tool_from_intent(intent_result, event_sink=event_sink)
                _emit_event(
                    event_sink, f"tool:{tool_name}",
                    "completed" if result.success else "failed",
                    message=result.message
                )
                terminal_emitted = True
                response = self._format_response(result, user_message)
            else:
                # 直接回复
                response = self._chat_directly(user_message, intent_result)
                _emit_event(event_sink, "reply", "completed")

            # 3. 保存历史
            self.history.append({"role": "user", "content": user_message})
            self.history.append({"role": "assistant", "content": response})

            # 限制历史长度
            if len(self.history) > 20:
                self.history = self.history[-20:]

            return ChatOutcome(
                text=response,
                tool=tool_name,
                intent=intent_result,
                result=result
            )

        except Exception as e:
            logger.error(f"处理消息失败：{e}")
            # 已经开始执行工具且还没发过终态事件，才补 failed；
            # 否则会出现 completed 之后又 failed 的自相矛盾序列
            if tool_name and not terminal_emitted:
                _emit_event(event_sink, f"tool:{tool_name}", "failed", message=str(e))
            return ChatOutcome(
                text=f"抱歉，处理您的请求时出错：{str(e)}",
                tool=tool_name,
                intent=intent_result or None,
                error=str(e)
            )

    def _tool_headline(self, tool_name: str) -> str:
        """工具描述首行，作为 started 事件的说明文案"""
        tool = self.registry.get(tool_name)
        description = str(getattr(tool, "description", "") or "") if tool else ""
        lines = description.splitlines()
        headline = lines[0].strip() if lines else ""
        return headline or tool_name

    def _parse_intent(self, user_message: str) -> Dict[str, Any]:
        """
        解析用户意图（LLM-first 架构）

        流程：
        1. 快速路径：规则匹配能确定性解析的场景（6位代码、硬编码映射、无需代码的意图）
        2. LLM 路径：所有其他情况，一次调用完成意图识别 + 参数提取 + 代码解析

        Args:
            user_message: 用户消息

        Returns:
            意图解析结果
        """
        # === 快速路径：规则匹配能确定性解析的场景 ===
        rule_result = self._rule_based_intent(user_message)

        if rule_result.get("intent") != "unknown":
            code = rule_result.get("arguments", {}).get("code")

            # 快速路径条件：无需代码的意图，或代码已经是有效的6位数字
            if code is None or (code.isdigit() and len(code) == 6):
                self.stats.record_rule_match(
                    rule_result.get("intent", "unknown"),
                    rule_result.get("matched_pattern", "")
                )
                return rule_result

            # 代码不是6位数字（可能是名称），交给 LLM 解析
            logger.debug(f"规则匹配到意图但代码无效({code})，转 LLM 解析")

        # === LLM 路径：一次调用完成意图识别 + 参数提取 + 代码解析 ===
        llm_result = self._llm_parse_intent(user_message)

        if llm_result:
            # 验证并修正 LLM 返回的代码
            llm_result = self._validate_and_fix_code(llm_result)
            self.stats.record_llm_fallback(
                llm_result.get("intent", "unknown"),
                user_message
            )
            return llm_result

        # LLM 也失败了，返回规则结果（即使是 unknown）
        if rule_result.get("intent") != "unknown":
            self.stats.record_rule_match(
                rule_result.get("intent", "unknown"),
                rule_result.get("matched_pattern", "")
            )
        return rule_result

    def _llm_parse_intent(self, user_message: str) -> Optional[Dict[str, Any]]:
        """使用 LLM 进行意图识别和参数提取"""
        tools_info = self._get_tools_info()
        recent_stocks = self.context.get_recent_stocks(3)
        current_stock = self.context.get_current_stock()
        screen_result = self.context.get_last_screen_result()

        prompt = self.INTENT_PROMPT.format(
            user_message=user_message,
            tools_info=tools_info,
            recent_stocks=recent_stocks,
            current_stock=current_stock or "无",
            screen_result=f"{len(screen_result)}只" if screen_result else "无"
        )

        try:
            response = self.llm.chat_with_system(
                system_prompt="你是一个意图识别助手，请分析用户意图并输出 JSON 格式。只输出JSON，不要输出其他内容。",
                user_message=prompt
            )

            result = self._parse_json_response(response)
            logger.debug(f"LLM 意图识别结果：{result}")

            # 验证 LLM 返回的结果是否有效
            if result.get("intent") and result.get("tool"):
                result["matched_pattern"] = "llm_intent"
                return result

            # LLM 可能只返回了代码
            if result.get("code"):
                return {
                    "intent": "analyze",
                    "tool": "analyze_stock",
                    "arguments": {
                        "code": result["code"],
                        "depth": result.get("depth", "standard")
                    },
                    "matched_pattern": "llm_extracted_code"
                }

        except Exception as e:
            logger.warning(f"LLM 意图识别失败：{e}")

        return None

    def _validate_and_fix_code(self, intent_result: Dict[str, Any]) -> Dict[str, Any]:
        """
        验证意图结果中的股票代码，如果不是6位数字则尝试修正

        Args:
            intent_result: LLM 返回的意图结果

        Returns:
            修正后的意图结果
        """
        arguments = intent_result.get("arguments", {})
        code = arguments.get("code")

        if code is None:
            return intent_result

        code = str(code).strip()

        # 已经是有效的6位数字代码
        if code.isdigit() and len(code) == 6:
            return intent_result

        # 尝试通过 resolver 解析（包含 LLM 解析能力）
        resolved = self.resolver.resolve(code)
        if resolved:
            logger.info(f"代码修正：{code} -> {resolved}")
            intent_result["arguments"]["code"] = resolved
            return intent_result

        # 无法解析，将 code 设为 None 避免下游报错
        logger.warning(f"无法解析股票代码: {code}，将跳过代码参数")
        intent_result["arguments"]["code"] = None
        intent_result["_code_error"] = code
        return intent_result

    def _rule_based_intent(self, user_message: str) -> Dict[str, Any]:
        """基于规则的意图识别"""
        message = user_message.lower()
        logger.debug(f"规则匹配 - 原始消息：{repr(user_message)}, 小写：{repr(message)}")

        # 用于记录匹配的模式
        matched_pattern = ""

        # ===========================================
        # 选股结果引用相关 - 最高优先级
        # ===========================================

        # 1. 分析选股结果中的第 N 只（支持多种表达）
        # "详细分析第一只"、"看看第 2 个"、"分析第 3 只股票"、"第一支怎么样"
        # 使用 in 操作符代替正则表达式避免编码问题
        def has_screen_analyze_trigger(msg):
            """检查是否有选股分析触发词"""
            # 检查是否包含"详细"、"分析"、"看看"、"研究"、"诊断"
            triggers = ['详细', '分析', '看看', '研究', '诊断']
            for t in triggers:
                if t in msg:
                    return True
            return False

        def has_screen_info_trigger(msg):
            """检查是否有选股信息触发词"""
            triggers = ['信息', '资料', '查询']
            for t in triggers:
                if t in msg:
                    return True
            return False

        def has_screen_compare_trigger(msg):
            """检查是否有选股对比触发词"""
            triggers = ['对比', '比较']
            for t in triggers:
                if t in msg:
                    return True
            return False

        def extract_screen_index(msg):
            """提取选股结果序号（1-5）"""
            import re
            # 尝试匹配"第 X 只/个/条/支"
            match = re.search(r'第\s*([0-9 一二三四五])\s*[只个条支]', msg)
            if match:
                num_char = match.group(1).strip()
                num_map = {'一': 1, '二': 2, '三': 3, '四': 4, '五': 5, '1': 1, '2': 2, '3': 3, '4': 4, '5': 5}
                return num_map.get(num_char, 0)
            return 0

        def is_follow_up_question(msg):
            """检查是否是追问"""
            triggers = ['怎么', '如何', '好不好', '适合', '怎么样']
            for t in triggers:
                if t in msg:
                    return True
            return False

        # 检查是否是"第 X 只"格式
        has_index = extract_screen_index(message) > 0
        screen_result = self.context.get_last_screen_result()

        # 1. 查询选股结果中第 N 只的基本信息（优先级更高，因为更具体）
        if has_index and screen_result and has_screen_info_trigger(message):
            num = extract_screen_index(message)
            if num > 0 and len(screen_result) >= num:
                stock = screen_result[num - 1]
                code = stock.get('code') or stock.get('symbol') or stock.get('股票代码')
                if code:
                    return {
                        "intent": "info",
                        "tool": "get_stock_info",
                        "arguments": {"code": code},
                        "matched_pattern": "screen_info"
                    }

        # 2. 分析选股结果中的第 N 只
        if has_index and screen_result:
            if has_screen_analyze_trigger(message) or is_follow_up_question(message):
                num = extract_screen_index(message)
                if num > 0 and len(screen_result) >= num:
                    stock = screen_result[num - 1]
                    code = stock.get('code') or stock.get('symbol') or stock.get('股票代码')
                    logger.debug(f"选股详情：提取第{num}只股票，code={code}")
                    if code:
                        return {
                            "intent": "analyze",
                            "tool": "analyze_stock",
                            "arguments": {"code": code, "depth": "standard"},
                            "matched_pattern": "screen_analyze"
                        }

        # 3. 对比选股结果中的股票
        if has_screen_compare_trigger(message) and screen_result and len(screen_result) >= 2:
            # 检查是否是"对比第 X 只和第 Y 只"的格式
            import re
            specific_match = re.search(r'第\s*([ 一二三四五 12345])\s*[只个条支].{0,3}和.{0,3}第\s*([ 一二三四五 12345])\s*[只个条支]', message)
            if specific_match:
                num_map = {'一': 1, '二': 2, '三': 3, '四': 4, '五': 5, '1': 1, '2': 2, '3': 3, '4': 4, '5': 5, ' ': 1}
                num1 = num_map.get(specific_match.group(1).strip(), 1)
                num2 = num_map.get(specific_match.group(2).strip(), 2)
                num1 = min(max(num1, 1), len(screen_result))
                num2 = min(max(num2, 1), len(screen_result))
                stocks_to_compare = [screen_result[num1 - 1], screen_result[num2 - 1]]
            else:
                # 提取要对比的数量，默认 2 只
                num_match = re.search(r'([1-5])', message)
                num = int(num_match.group(1)) if num_match else 2
                num = min(num, len(screen_result))
                stocks_to_compare = screen_result[:num]

            codes = [stock.get('code') or stock.get('symbol') for stock in stocks_to_compare]
            codes = [c for c in codes if c]
            if len(codes) >= 2:
                return {
                    "intent": "compare",
                    "tool": "compare_stocks",
                    "arguments": {"codes": codes},
                    "matched_pattern": "screen_compare"
                }

        # 分析股票
        # 先检查是否需要多智能体深度分析
        deep_analyze_keywords = [
            "深度分析", "多角度分析", "全面分析", "详细分析",
            "多智能体分析", "深度研究", "全面研究", "专业分析"
        ]
        if any(kw in message for kw in deep_analyze_keywords):
            code = self._extract_stock_code(user_message)
            logger.debug(f"深度分析意图：提取代码={code}, 原始消息={user_message}")
            if code:
                return {
                    "intent": "analyze",
                    "tool": "multi_agent_analyze",
                    "arguments": {
                        "code": code,
                        "debate_rounds": 2,
                        "risk_rounds": 1
                    },
                    "matched_pattern": "multi_agent_analyze"
                }

        # 标准分析
        analyze_keywords = ["分析", "诊断", "看看", "研究", "评估"]
        if any(kw in message for kw in analyze_keywords):
            code = self._extract_stock_code(user_message)
            logger.debug(f"分析意图：提取代码={code}, 原始消息={user_message}")
            if code:
                return {
                    "intent": "analyze",
                    "tool": "analyze_stock",
                    "arguments": {"code": code, "depth": "standard"},
                    "matched_pattern": "analyze_stock"
                }
            else:
                logger.debug(f"未找到股票代码")

        # 选股
        screen_keywords = ["选股", "筛选", "找股票", "帮我找", "推荐", "找几", "哪些股票"]
        # 较弱动词：单独出现可能是别的话题（如"找出600036的问题"），
        # 因此要求同时出现"股"字才判定为选股
        weak_screen_keywords = ["找出", "挑出", "来几", "有什么好", "帮我选", "选一"]
        is_screen = any(kw in message for kw in screen_keywords) or (
            any(kw in message for kw in weak_screen_keywords) and "股" in message
        )
        if is_screen:
            strategy = "combined"
            if "低估" in message or "价值" in message:
                strategy = "value"
            elif "趋势" in message or "强势" in message:
                strategy = "trend"
            elif "成长" in message:
                strategy = "growth"

            # 识别板块关键词
            sector = None
            sector_keywords = {
                "银行": ["银行", "商业银行"],
                "电力": ["电力", "水电", "火电", "新能源发电"],
                "医药": ["医药", "医疗", "生物", "制药"],
                "白酒": ["白酒", "酒类"],
                "新能源": ["新能源", "光伏", "锂电", "储能"],
                "半导体": ["半导体", "芯片"],
                "地产": ["地产", "房地产"],
                "保险": ["保险"],
                "证券": ["证券", "券商"],
                "汽车": ["汽车", "新能源车"],
                "煤炭": ["煤炭"],
                "石油": ["石油", "油气"],
                "钢铁": ["钢铁"],
                "有色": ["有色", "铜", "铝"],
            }

            for sec, keywords in sector_keywords.items():
                if any(kw in message for kw in keywords):
                    sector = sec
                    break

            return {
                "intent": "screen",
                "tool": "screen_stocks",
                "arguments": {"strategy": strategy, "sector": sector, "top_n": 10},
                "matched_pattern": "screen_stocks"
            }

        # 对比
        compare_keywords = ["对比", "比较", "vs", "和...比"]
        if any(kw in message for kw in compare_keywords):
            codes = self._extract_multiple_stocks(user_message)
            if len(codes) >= 2:
                return {
                    "intent": "compare",
                    "tool": "compare_stocks",
                    "arguments": {"codes": codes},
                    "matched_pattern": "compare_stocks"
                }

        # 持仓分析
        portfolio_keywords = ["持仓分析", "持仓风险", "分析持仓", "组合风险", "仓位分析", "我的持仓"]
        if any(kw in message for kw in portfolio_keywords):
            # 如果消息中包含具体持仓数据（股票代码+数字），交给 LLM 提取
            import re
            has_position_data = bool(re.search(r'\d{6}.*\d+', user_message))
            if not has_position_data:
                return {
                    "intent": "portfolio",
                    "tool": "analyze_portfolio",
                    "arguments": {},
                    "matched_pattern": "portfolio_analyze"
                }
            # 有持仓数据时不返回，让 LLM 路径提取结构化 positions

        # 市场概览
        market_keywords = ["大盘", "市场", "行情", "整体"]
        if any(kw in message for kw in market_keywords):
            return {
                "intent": "market",
                "tool": "get_market_overview",
                "arguments": {},
                "matched_pattern": "market_overview"
            }

        # 追问 - 基于当前股票或最近分析的股票
        if self.context.get_current_stock():
            return {
                "intent": "follow_up",
                "tool": None,
                "arguments": {},
                "matched_pattern": "follow_up_context"
            }

        # 检查是否是追问（包含疑问词但没有明确股票）
        follow_up_keywords = ["吗", "呢", "适合", "可以", "能不能", "怎么样", "如何", "好不好"]
        if any(kw in message for kw in follow_up_keywords):
            # 尝试从上下文中获取最近的股票
            recent_stocks = self.context.get_recent_stocks(1)
            if recent_stocks:
                return {
                    "intent": "follow_up",
                    "tool": None,
                    "arguments": {"stock_code": recent_stocks[0]},
                    "matched_pattern": "follow_up_recent"
                }

        return {
            "intent": "unknown",
            "tool": None,
            "arguments": {},
            "matched_pattern": "none"
        }

    def _execute_tool_from_intent(
        self,
        intent: Dict[str, Any],
        event_sink: Optional[EventSink] = None
    ) -> ToolResult:
        """根据意图执行工具"""
        tool_name = intent.get("tool")
        arguments = intent.get("arguments") or {}

        # === 验证门控：确保 code 参数是有效的6位数字 ===
        code = arguments.get("code")
        if code is not None:
            code = str(code).strip()
            # 尝试最后一次解析
            if not (code.isdigit() and len(code) == 6):
                resolved = self.resolver.resolve(code)
                if resolved:
                    arguments["code"] = resolved
                else:
                    # 返回友好错误信息
                    original = intent.get("_code_error", code)
                    return ToolResult(
                        success=False,
                        message=f"无法识别股票「{original}」，请提供6位数字代码（如 600410）或更精确的股票名称"
                    )

        # code 为 None 且工具需要 code 参数时，给出提示
        if code is None and tool_name in ("analyze_stock", "multi_agent_analyze", "get_stock_info"):
            # 如果是解析失败导致的 None，提示原始名称
            original = intent.get("_code_error")
            if original:
                return ToolResult(
                    success=False,
                    message=f"无法识别股票「{original}」，请提供6位数字代码（如 600410）或更精确的股票名称"
                )
            return ToolResult(
                success=False,
                message="请告诉我要分析哪只股票，例如：'分析华胜天成' 或 '分析 600410'"
            )

        tool = self.registry.get(tool_name)
        if not tool:
            return ToolResult(success=False, message=f"未知工具：{tool_name}")

        # 剔除显式 None：LLM 可能输出 {"top_n": null, "sector": null}，
        # 直接透传会覆盖 execute() 的默认值 —— top_n=None 会让 head(None)
        # 退化成取全量，debate_rounds=None 则在 max(1, min(3, None)) 处抛 TypeError。
        if arguments:
            dropped = [k for k, v in arguments.items() if v is None]
            if dropped:
                logger.debug(f"忽略值为 None 的参数: {dropped}")
                arguments = {k: v for k, v in arguments.items() if v is not None}

        # 验证参数
        valid, error = tool.validate_parameters(**arguments)
        if not valid:
            return ToolResult(success=False, message=error)

        # 执行
        if event_sink is not None and self._accepts_event_sink(tool):
            # 工具发出的是 StreamEvent，外送前统一转成五键事件字典。
            # 转换层同样要容错：sink 由调用方提供，不能因它抛错而毁掉一次分析。
            def tool_sink(event):
                try:
                    event_sink(event.to_dict())
                except Exception as e:  # noqa: BLE001
                    logger.warning(f"流式事件外送失败（已忽略）: {type(e).__name__}: {e}")

            result = tool.execute(event_sink=tool_sink, **arguments)
        else:
            result = tool.execute(**arguments)

        # 更新上下文
        if result.success and result.context_update:
            self._update_context(result)

        return result

    @staticmethod
    def _accepts_event_sink(tool: BaseTool) -> bool:
        """工具是否支持过程事件外送（目前只有深度分析工具支持）"""
        try:
            return "event_sink" in inspect.signature(tool.execute).parameters
        except (TypeError, ValueError):
            return False

    def _update_context(self, result: ToolResult):
        """更新上下文"""
        update = result.context_update

        # 分析结果
        if "last_analysis" in update:
            info = update["last_analysis"]
            self.context.add_analysis(
                code=info["code"],
                name=info["name"],
                result=result.data,
                depth=info.get("depth", "standard")
            )
            logger.info(f"更新上下文：当前股票={info['code']} ({info['name']})")

        # 筛选结果
        if "screen_result" in update:
            info = update["screen_result"]
            self.context.add_screen_result(
                strategy=info["strategy"],
                conditions=info.get("conditions", {}),
                stocks=info["stocks"]
            )

    def _chat_directly(self, user_message: str, intent: Dict[str, Any]) -> str:
        """直接对话（不调用工具）"""
        # 获取当前分析上下文
        current_analysis = self.context.get_current_analysis()

        if not current_analysis and intent.get("arguments", {}).get("stock_code"):
            stock_code = intent["arguments"].get("stock_code")
            if stock_code:
                current_analysis = self.context.get_analysis(stock_code)

        if current_analysis and (intent.get("intent") == "follow_up" or self._is_follow_up_question(user_message)):
            return self._answer_follow_up(user_message, current_analysis)

        # 无 LLM 时给出明确提示，而不是抛异常或返回含糊文案
        if self.llm is None:
            return self._LLM_UNAVAILABLE_HINT

        system_prompt = self.SYSTEM_PROMPT.format(
            tools_description=self._get_tools_description(),
            context_summary=self.context.get_context_summary()
        )

        try:
            response = self.llm.chat_with_system(
                system_prompt=system_prompt,
                user_message=user_message
            )
            return response
        except Exception as e:
            logger.warning(f"直接对话调用 LLM 失败: {type(e).__name__}: {e}")
            return (
                "当前 LLM 服务不可用，无法进行开放式对话。\n"
                "以下离线功能仍可使用：\n"
                "1. 个股分析 —— 如'分析平安银行'\n"
                "2. 选股筛选 —— 如'找几只低估值的银行股'\n"
                "3. 股票对比 —— 如'对比平安银行和招商银行'\n"
                "4. 大盘概览 —— 如'今天大盘怎么样'\n"
                f"\n（错误详情：{type(e).__name__}）"
            )

    # 无 LLM 时面向用户的统一提示
    _LLM_UNAVAILABLE_HINT = (
        "该功能需要 LLM 支持，当前 LLM 服务不可用。\n"
        "可用的离线功能：个股分析、选股筛选、股票对比、大盘概览。"
    )

    def _is_follow_up_question(self, message: str) -> bool:
        """判断是否是追问"""
        follow_up_keywords = ["吗", "呢", "适合", "可以", "能不能", "怎么样", "如何", "好不好", "为什么"]
        return any(kw in message.lower() for kw in follow_up_keywords)

    def _answer_follow_up(self, user_message: str, analysis: Any) -> str:
        """回答追问"""
        # 尝试从不同位置获取上下文数据
        ctx = None
        code = analysis.code if hasattr(analysis, 'code') else None
        name = analysis.name if hasattr(analysis, 'name') else None

        if analysis.result:
            ctx = analysis.result.get("context")
            if not ctx and "context" in analysis.result:
                ctx = analysis.result["context"]

        # 如果没有 context 对象，尝试直接使用分析结果
        if not ctx and code:
            return self._answer_follow_up_simple(user_message, analysis, code, name)

        if not ctx:
            return "抱歉，没有找到相关的分析数据。"

        # 构建追问提示
        prompt = f"""用户针对 {ctx.name}({ctx.code}) 进行追问：
{user_message}

以下是该股票的分析数据：
{ctx.to_summary()}

请回答用户的问题，给出专业、实用的建议。"""

        try:
            response = self.llm.chat_with_system(
                system_prompt="你是一位专业的股票分析师，请基于数据分析回答用户问题。",
                user_message=prompt
            )
            return response
        except Exception as e:
            logger.warning(f"追问回答生成失败: {type(e).__name__}: {e}")
            return (
                "追问功能需要 LLM 支持，当前不可用。\n"
                "如需了解该股票，可重新发起标准分析（如'分析 600036'）。"
            )

    def _answer_follow_up_simple(self, user_message: str, analysis: Any, code: str, name: Optional[str]) -> str:
        """简化版追问回答（当没有 context 对象时使用）"""
        name_str = name or "该股票"

        prompt = f"""用户针对 {name_str}({code}) 进行追问：
{user_message}

以下是该股票的分析数据：
{analysis.result}

请回答用户的问题，给出专业、实用的建议。"""

        try:
            response = self.llm.chat_with_system(
                system_prompt="你是一位专业的股票分析师，请基于数据分析回答用户问题。",
                user_message=prompt
            )
            return response
        except Exception as e:
            logger.warning(f"追问回答生成失败: {type(e).__name__}: {e}")
            return (
                "追问功能需要 LLM 支持，当前不可用。\n"
                "如需了解该股票，可重新发起标准分析（如'分析 600036'）。"
            )

    def _format_response(self, result: ToolResult, user_message: str) -> str:
        """格式化响应"""
        if result.success:
            return result.display_text
        else:
            return f"操作失败：{result.message}"

    def _extract_stock_code(self, message: str) -> Optional[str]:
        """从消息中提取股票代码"""
        # 尝试提取 6 位数字代码（不使用单词边界，适配中文环境）
        code_pattern = r'(\d{6})'
        match = re.search(code_pattern, message)
        if match:
            return match.group(1)

        # 尝试提取股票名称
        # 1. 先查找硬编码映射（快速）- 优先匹配更长的名称
        sorted_names = sorted(self.resolver._name_map.items(), key=lambda x: -len(x[0]))
        for name, code in sorted_names:
            if name in message:
                return code

        # 2. 如果没找到，使用 resolve 方法从数据适配器中搜索
        # 先去除动作关键词前缀，避免把"深度分析华胜天成"整体当作股票名
        action_keywords = [
            "深度分析", "多角度分析", "全面分析", "详细分析",
            "多智能体分析", "深度研究", "全面研究", "专业分析",
            "分析", "诊断", "看看", "研究", "评估",
            "对比", "比较", "查询", "搜索",
        ]
        cleaned = message
        for kw in action_keywords:
            cleaned = cleaned.replace(kw, " ")

        # 提取中文片段（2-6个字符），按长度降序优先匹配
        chinese_pattern = r'[\u4e00-\u9fa5]{2,6}'
        potential_names = re.findall(chinese_pattern, cleaned)
        potential_names = sorted(set(potential_names), key=len, reverse=True)
        for potential_name in potential_names:
            resolved = self.resolver.resolve(potential_name)
            if resolved:
                logger.debug(f"股票名称解析：{potential_name} -> {resolved}")
                return resolved

        return None

    def _extract_multiple_stocks(self, message: str) -> List[str]:
        """从消息中提取多个股票代码"""
        codes = []

        # 提取所有 6 位代码（不使用单词边界，适配中文环境）
        code_pattern = r'(\d{6})'
        for match in re.finditer(code_pattern, message):
            codes.append(match.group(1))

        # 提取股票名称
        for name, code in self.resolver._name_map.items():
            if name in message and code not in codes:
                codes.append(code)

        return codes[:5]  # 最多 5 只

    def _get_tools_description(self) -> str:
        """获取工具描述"""
        descriptions = []
        for tool in self.registry.list_tools():
            descriptions.append(f"- {tool.name}: {tool.description[:100]}...")
        return "\n".join(descriptions)

    def _get_tools_info(self) -> str:
        """获取工具信息（JSON 格式）"""
        return json.dumps(
            self.registry.get_definitions(),
            ensure_ascii=False,
            indent=2
        )

    def _parse_json_response(self, response: str) -> Dict[str, Any]:
        """解析 JSON 响应"""
        # 尝试提取 JSON
        json_pattern = r'\{[^{}]*\}'
        match = re.search(json_pattern, response, re.DOTALL)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass

        return {"intent": "unknown", "tool": None, "arguments": {}}

    def reset(self):
        """重置对话"""
        self.context.clear()
        self.history = []

    def get_context_summary(self) -> str:
        """获取上下文摘要"""
        return self.context.get_context_summary()
