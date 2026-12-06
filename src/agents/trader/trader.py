# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
# src/agents/trader/trader.py
"""
交易员

职责：
1. 制定交易计划
2. 确定仓位和时机
3. 设置止损止盈
4. 利用历史经验优化决策

改进（参考 TradingAgents）：
- 结构化输出：优先使用 Pydantic schema + JSON mode，失败时 fallback 到正则解析
- 防幻觉注入：注入确定性市场数据快照，防止编造价格
"""

from typing import Dict, Any, Optional
import re
from src.agents.base import BaseAgent, AgentResult
from src.agents.utils.reports import format_analyst_reports
from src.agents.schemas import TraderProposal, render_trader_proposal
from src.utils.logger import get_logger

logger = get_logger(__name__)


# 兜底解析用：明确声明必须整行以方向词结尾（后面只允许空白、*、收尾标点/引号/括号/省略号/破折号、\r），
# 这样模型把提示词里"买入 / 持有 / 卖出 之一"原样抄进正文时不会被当成声明；
# 标签与方向词之间只允许冒号/空白/星号/成对引号括号，所以"决策：不宜买入"这类否定句天然匹配不上。
# 兼容 render_trader_proposal 的 `**交易方向**: 卖出` 写法与 CRLF 行尾。
_DECLARED_DIRECTION = re.compile(
    r"(?:交易方向|方向|决策)\*{0,2}[：:]?[ \t]*[“「（(]?\*{0,2}"
    r"(买入|持有|卖出)[ \t*]*[。.；;！!？?、,，…—～~·)）)》」』”\"'\]]*[ \t\r]*$",
    re.MULTILINE,
)

# 末段兜底统计用：**按分句**判断否定，而不是按字数窗口——
# 窗口调大会吞掉"不建议追高但可买入"，调小又漏掉"不建议在当前这个位置买入"。
# 规则：
# - 以标点、破折号/省略号、斜杠与转折连词（但/却/反而/不过）切分成分句，
#   否定词只影响**同一分句**内的方向词；
# - 括号是补充说明而不是分句边界：方向词落在括号组**内部**时只看该组内的前缀
#   （`不建议追高（可以买入）` → buy），落在括号**外部**时前缀要跨过括号
#   （`不建议（追高）买入` → hold）；
# - 分句内方向词之前出现强否定词（不宜/不建议/避免/切勿/禁止/并非/…）即算否定；
# - 裸「不」需紧贴方向词，可带一个单字助动词（不该/不再/不能/不可/不必/不用/不想/
#   不敢/不肯/不太/不是/不值…），避免"不改变买入判断"这类被吞；
# - 含「别」的常见词（特别/分别/差别/识别/类别/区别/辨别/别的/别人…）先屏蔽，
#   避免把"特别值得买入"读成否定；`别提/别看/别管/别无` 本身引导否定，不屏蔽。
# 宁可判成 hold，也不错给方向；但不因为另一个分句里的否定就丢掉方向。
_CLAUSE_BOUNDARY = re.compile(r"[，。；、：:！!？?\n\r／/…—]|但|却|反而|不过")
_STRONG_NEGATION = re.compile(
    r"不宜|不建议|不要|不应|无需|避免|切勿|切忌|禁止|拒绝|并非|不打算|勿|别|没有"
)
# 裸「不」+ 可选单字助动词，且必须紧贴方向词（位于分句前缀末尾）
_BARE_BU_NEGATION = re.compile(r"不(?:该|再|能|可|必|用|想|敢|肯|太|够|足|算|当|是|值)?$")
_BIE_WORDS = (
    "特别", "分别", "差别", "识别", "级别", "个别", "告别", "类别", "性别",
    "区别", "甄别", "辨别", "别家", "永别", "离别", "派别", "国别", "别扭",
    "别的", "别人", "别处", "别致", "别样", "别称", "别号",
)
_OPEN_TO_CLOSE = {"（": "）", "(": ")", "「": "」", "『": "』", "《": "》", "[": "]", "【": "】"}
_CLOSE_BRACKETS = set(_OPEN_TO_CLOSE.values())


def _clause_prefix(text: str, index: int) -> str:
    """取方向词（位于 text[index]）之前、同一分句内的文字。

    括号不算分句边界：方向词在括号组内部时只看组内前缀，在外部时前缀跨过括号。
    """
    start = 0
    for match in _CLAUSE_BOUNDARY.finditer(text, 0, index):
        start = match.end()

    stack: list = []
    for pos, char in enumerate(text[:index]):
        if char in _OPEN_TO_CLOSE:
            stack.append(pos)
        elif char in _CLOSE_BRACKETS and stack:
            stack.pop()
    if stack:
        start = max(start, stack[-1] + 1)
    return text[start:index]


def _is_negated(text: str, index: int) -> bool:
    """方向词（位于 text[index]）是否被同一分句内的否定词否定。"""
    prefix = _clause_prefix(text, index)
    for word in _BIE_WORDS:
        prefix = prefix.replace(word, "　")
    if _STRONG_NEGATION.search(prefix):
        return True
    return bool(_BARE_BU_NEGATION.search(prefix))


def _mentions(text: str, word: str) -> bool:
    """统计 text 里**未被否定**的 word 出现（用于末 500 字符的兜底判定）。"""
    for match in re.finditer(word, text):
        if _is_negated(text, match.start()):
            continue
        return True
    return False


class Trader(BaseAgent):
    """
    交易员

    任务：基于研究员辩论结果，制定具体交易计划
    """

    SYSTEM_PROMPT = """你是一位专业交易员，负责将投资分析和辩论结果转化为具体交易决策。

**决策要素**：
1. **交易方向**：买入/卖出/持有
2. **仓位大小**：基于风险承受能力（建议范围）
3. **入场时机**：技术信号确认条件
4. **止损止盈**：风险控制位设置

**风险评估**：
- 考虑当前市场环境
- 评估不确定因素
- 设定风险预案

**重要规则**：
- 所有价格引用必须基于"确定性市场数据快照"中的数值
- 如果分析师报告中的价格与快照冲突，以快照为准
- 不得编造未在快照中出现的价格或点位

**输出要求**：
必须按顺序给出以下五项：
1. 交易方向
2. 建议仓位
3. 入场条件
4. 止损止盈
5. 主要风险

最后一行明确写出交易方向：买入 / 持有 / 卖出 之一

请基于分析师报告和辩论结果，给出具体可执行的交易决策。用中文输出。"""

    def __init__(self, llm_client, memory=None, adapter=None):
        """
        初始化交易员

        Args:
            llm_client: LLM客户端
            memory: 记忆系统（可选）
            adapter: 数据适配器（可选，用于防幻觉快照）
        """
        super().__init__(name="Trader", llm_client=llm_client, memory=memory, adapter=adapter)

    @property
    def system_prompt(self) -> str:
        return self.SYSTEM_PROMPT

    def execute(self, state: Dict[str, Any]) -> AgentResult:
        """
        执行交易决策

        Args:
            state: 包含分析师报告和辩论结果的状态

        Returns:
            AgentResult: 交易决策和计划
        """
        # 获取股票信息
        stock_code = state.get("stock_code", "未知")
        stock_name = state.get("stock_name", "未知股票")

        # 获取投资计划（来自研究员辩论）
        investment_plan = state.get("investment_plan", "")

        # 获取分析师报告
        reports = self._get_analyst_reports(state)

        # 获取历史经验
        past_lessons = ""
        if self.memory:
            experiences = self.memory.get_similar_experiences(
                self._build_situation(reports, investment_plan),
                n_matches=2
            )
            past_lessons = "\n\n".join([
                f"历史经验{i+1}: {e.get('reflection', '')}"
                for i, e in enumerate(experiences)
                if e.get("reflection")
            ])

        # 构建prompt（确定性数值随分析师报告一起进入 prompt，见 format_analyst_reports）
        prompt = self._build_prompt(
            stock_code=stock_code,
            stock_name=stock_name,
            reports=reports,
            investment_plan=investment_plan,
            past_lessons=past_lessons
        )

        # 优先尝试结构化输出（参考 TradingAgents 的 invoke_structured_or_freetext）
        structured_result = self.llm.chat_with_system_structured(
            system_prompt=self.SYSTEM_PROMPT,
            user_message=prompt,
            schema=TraderProposal
        )

        if structured_result is not None:
            # 结构化输出成功
            content = render_trader_proposal(structured_result)
            action_map = {"买入": "buy", "持有": "hold", "卖出": "sell"}
            action = action_map.get(structured_result.action.value, "hold")

            logger.info(f"Trader 结构化输出成功: action={action}, confidence={structured_result.confidence:.2f}")

            return AgentResult(
                agent_name="Trader",
                content=content,
                confidence=structured_result.confidence,
                metadata={
                    "decision": action,
                    "stock_code": stock_code,
                    "structured": True
                },
                structured=structured_result
            )

        # Fallback: 自由文本 + 正则解析（原有逻辑）
        logger.info("Trader 结构化输出失败，fallback 到自由文本模式")
        content = self.llm.chat_with_system(
            system_prompt=self.SYSTEM_PROMPT,
            user_message=prompt
        )

        # 解析交易方向
        decision = self._parse_decision(content)

        return AgentResult(
            agent_name="Trader",
            content=content,
            confidence=None,
            metadata={
                "decision": decision.get("action", "hold"),
                "stock_code": stock_code,
                "structured": False
            }
        )

    def _build_prompt(
        self,
        stock_code: str,
        stock_name: str,
        reports: str,
        investment_plan: str,
        past_lessons: str,
    ) -> str:
        """构建交易决策prompt"""
        prompt_parts = [
            f"## 股票信息\n股票代码: {stock_code}\n股票名称: {stock_name}",
        ]

        prompt_parts.append("\n## 分析师报告摘要\n")
        prompt_parts.append(reports)

        if investment_plan:
            prompt_parts.append("\n## 投资计划（来自研究员辩论）\n")
            prompt_parts.append(investment_plan)

        if past_lessons:
            prompt_parts.append("\n## 历史经验教训\n")
            prompt_parts.append(past_lessons)
            prompt_parts.append("\n请吸取这些教训，优化你的交易决策。")

        prompt_parts.append("""
---

请基于以上分析，制定具体的交易决策：
1. 交易方向（买入/卖出/持有）
2. 建议仓位范围
3. 入场条件（必须引用确定性快照中的具体价格）
4. 止损止盈设置（必须引用确定性快照中的具体价格）
5. 主要风险提示

最后一行明确写出交易方向：买入 / 持有 / 卖出 之一
""")

        return "\n".join(prompt_parts)

    def _get_analyst_reports(self, state: Dict) -> str:
        """提取分析师报告（含确定性指标快照）"""
        return format_analyst_reports(state)

    def _build_situation(self, reports: str, investment_plan: str) -> str:
        """构建情境描述（用于记忆检索）"""
        combined = f"{reports}\n{investment_plan}"
        return combined[:1200]

    def _parse_decision(self, content: str) -> Dict[str, Any]:
        """解析交易方向（fallback 用）

        规则固定，不猜方向、不编造置信度：
        1. 先找明确声明「交易方向/方向/决策：买入|持有|卖出」，取最后一个匹配。
           声明必须**整行以方向词结尾**（后面只允许空白、`*`、收尾标点/引号/括号），
           标签与方向词之间只允许冒号/空白/星号/成对引号括号——所以模型把提示词里
           "买入 / 持有 / 卖出 之一"原样抄进正文、或写成"决策：不宜买入"这类否定句，
           都匹配不上声明。
        2. 没有声明时只看末 500 字符——同时含"买入"与"卖出"判 hold（歧义不猜），
           只含其一判该方向，都不含判 hold；被**同一分句内**否定词否定的方向词不参与
           统计（见 `_is_negated`：宁可 hold 也不错给方向，但别的分句里的否定不影响）。

        绝不匹配任何英文子串，也不返回 confidence 键。
        """
        declared = [match.group(1) for match in _DECLARED_DIRECTION.finditer(content)]
        if declared:
            action_map = {"买入": "buy", "持有": "hold", "卖出": "sell"}
            return {"action": action_map.get(declared[-1], "hold")}

        tail = content[-500:]
        has_buy = _mentions(tail, "买入")
        has_sell = _mentions(tail, "卖出")
        if has_buy and has_sell:
            return {"action": "hold"}
        if has_buy:
            return {"action": "buy"}
        if has_sell:
            return {"action": "sell"}
        return {"action": "hold"}
