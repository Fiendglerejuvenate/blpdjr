"""
结构化输出解析与兜底的回归测试；不触网，LLM 客户端用桩。

守的是 `src/llm/openai_client.py` 里 `extract_first_json_object` 与
`chat_with_system_structured` 的解析路径：模型在 JSON 之后追加任意文本时
仍要解析成功；完全不给 JSON 时返回 None 走调用方兜底，不抛异常。
"""

import types

from src.agents.schemas import TraderAction, TraderProposal, render_trader_proposal
from src.agents.trader.trader import Trader
from src.llm.openai_client import OpenAIClient, extract_first_json_object
from tests.fakes import CapturingLLM

# 交易员兜底路径用的最小状态：没有分析师报告也能跑通
STATE = {"stock_code": "000001", "stock_name": "测试股份", "investment_plan": "计划"}


class _StubCompletions:
    def __init__(self, content):
        self.content = content

    def create(self, **kwargs):
        return types.SimpleNamespace(
            choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=self.content))]
        )


class _StubClient:
    def __init__(self, content):
        self.chat = types.SimpleNamespace(completions=_StubCompletions(content))


def _client(content):
    client = OpenAIClient(api_key="k", model="m")
    client._client = _StubClient(content)
    return client


def test_extract_first_json_object_ignores_trailing_text():
    text = '{"action": "卖出"}\n\nFINAL TRANSACTION PROPOSAL: **SELL**'
    assert extract_first_json_object(text) == '{"action": "卖出"}'


def test_extract_first_json_object_skips_braces_inside_strings():
    text = '{"reasoning": "含 { 与 } 的文本", "confidence": 0.8}\n尾巴'
    assert extract_first_json_object(text) == '{"reasoning": "含 { 与 } 的文本", "confidence": 0.8}'


def test_extract_first_json_object_returns_none_without_json():
    assert extract_first_json_object("没有 JSON") is None


def test_chat_with_system_structured_tolerates_trailing_text():
    content = '{"action": "卖出", "reasoning": "理由", "confidence": 0.7}\n\nFINAL TRANSACTION PROPOSAL: **SELL**'
    result = _client(content).chat_with_system_structured("s", "u", TraderProposal)
    assert isinstance(result, TraderProposal)


def test_extract_first_json_object_handles_escaped_quotes_and_backslashes():
    """转义引号与转义反斜杠不能把扫描打断（否则会截到半个对象）。"""
    text = '{"a": "he said \\"}\\" and \\\\"}  TAIL'
    assert extract_first_json_object(text) == '{"a": "he said \\"}\\" and \\\\"}'


def test_extract_first_json_object_handles_nested_objects_and_arrays():
    """嵌套对象与数组里的对象都要算进同一层级，尾部垃圾不影响结果。"""
    text = '{"a": {"b": 1}, "c": [{"d": 2}]} garbage {{{'
    assert extract_first_json_object(text) == '{"a": {"b": 1}, "c": [{"d": 2}]}'


def test_chat_with_system_structured_returns_none_without_json():
    """模型完全不给 JSON 时返回 None 走调用方兜底，绝不能抛异常。"""
    result = _client("完全没有 JSON 的散文").chat_with_system_structured("s", "u", TraderProposal)
    assert result is None


# ---------------------------------------------------------------------------
# Task 2：交易员提示词去指令冲突、兜底方向不再靠英文子串、去掉英文尾巴
# ---------------------------------------------------------------------------


def test_trader_prompts_have_no_english_enum():
    """系统提示词与用户提示词里都不允许再出现英文枚举与英文尾巴指令。"""
    assert "BUY/HOLD/SELL" not in Trader.SYSTEM_PROMPT
    assert "FINAL TRANSACTION PROPOSAL" not in Trader.SYSTEM_PROMPT

    prompt = Trader(CapturingLLM())._build_prompt("000001", "测试股份", "报告", "计划", "")
    assert "FINAL TRANSACTION PROPOSAL" not in prompt


def test_render_trader_proposal_has_no_english_tail():
    """渲染结果不再带英文尾巴，但中文方向与置信度行必须保留。"""
    rendered = render_trader_proposal(
        TraderProposal(action=TraderAction.SELL, reasoning="理由", confidence=0.7)
    )
    assert "FINAL TRANSACTION PROPOSAL" not in rendered
    assert "**交易方向**: 卖出" in rendered
    assert "**置信度**" in rendered


def test_trader_fallback_ignores_english_noise():
    """自由文本里的英文单词不得影响方向判定，也不许编造置信度。"""
    llm = CapturingLLM("操作建议：观望为主。buying power 充足，不急于 sell。")
    result = Trader(llm).execute(STATE)
    assert result.metadata["decision"] == "hold"
    assert result.confidence is None


def test_trader_fallback_reads_declared_direction():
    """明确声明的「交易方向：X」优先，其余文字不参与投票。"""
    llm = CapturingLLM("交易方向：卖出\n理由：估值偏高。")
    result = Trader(llm).execute(STATE)
    assert result.metadata["decision"] == "sell"


def test_trader_fallback_ambiguous_is_hold():
    """同时出现买入与卖出时判为持有，不猜方向。"""
    llm = CapturingLLM("后续可能买入也可能卖出，取决于量能。")
    result = Trader(llm).execute(STATE)
    assert result.metadata["decision"] == "hold"


def test_trader_fallback_uses_last_declaration():
    """多处声明时以最后一个为准（模型常先复述再改口）。"""
    llm = CapturingLLM("方向：买入\n理由：技术面偏强。\n\n综合评估后修正：\n交易方向：卖出")
    result = Trader(llm).execute(STATE)
    assert result.metadata["decision"] == "sell"


def test_trader_fallback_ignores_direction_outside_tail():
    """末 500 字符之外的方向词不参与判定（正文开头提过买入不算）。"""
    llm = CapturingLLM("买入逻辑已充分讨论。" + "量能分析。" * 100 + "结论：继续观望。")
    result = Trader(llm).execute(STATE)
    assert result.metadata["decision"] == "hold"


def test_trader_fallback_ignores_negated_declaration():
    """否定句不是声明：「决策：不宜买入」不能判成买入。"""
    llm = CapturingLLM("决策：不宜买入\n操作：继续观望，等待量能确认。")
    result = Trader(llm).execute(STATE)
    assert result.metadata["decision"] == "hold"


def test_trader_fallback_ignores_negated_direction_in_tail():
    """末段里的否定方向词同样不参与统计。"""
    llm = CapturingLLM("当前不建议卖出，估值仍有吸引力。")
    result = Trader(llm).execute(STATE)
    assert result.metadata["decision"] == "hold"


def test_trader_fallback_ignores_echoed_instruction_line():
    """模型把提示词里的方向枚举原样抄进正文时，不得被当成声明。"""
    llm = CapturingLLM("最后一行明确写出交易方向：买入 / 持有 / 卖出 之一\n实际判断：观望")
    result = Trader(llm).execute(STATE)
    assert result.metadata["decision"] == "hold"


def test_trader_fallback_reads_render_style_declaration():
    """`render_trader_proposal` 的 `**交易方向**: 卖出` 写法必须能被识别为声明。"""
    llm = CapturingLLM("**交易方向**: 卖出\n**决策理由**: 估值偏高。")
    result = Trader(llm).execute(STATE)
    assert result.metadata["decision"] == "sell"


def test_trader_fallback_declaration_survives_crlf():
    """CRLF 行尾不能让声明丢失（否则会退回末段统计并被歧义规则判成 hold）。"""
    llm = CapturingLLM("交易方向：卖出\r\n理由：若反弹则买入。")
    result = Trader(llm).execute(STATE)
    assert result.metadata["decision"] == "sell"


def test_trader_fallback_keeps_direction_after_unrelated_negation():
    """远处的「不」不能吞掉合法方向（否定判定只认紧邻的否定词）。"""
    for reply in ("风险不大，可以买入。", "不追高，逢低买入。", "不改变买入判断。"):
        result = Trader(CapturingLLM(reply)).execute(STATE)
        assert result.metadata["decision"] == "buy", reply


def test_trader_fallback_negation_must_be_adjacent():
    """紧邻的否定才算否定：明确的否定词允许隔几个字，裸「不」必须紧贴。"""
    for reply in ("不建议现在买入。", "不买入。", "避免追高买入。"):
        result = Trader(CapturingLLM(reply)).execute(STATE)
        assert result.metadata["decision"] == "hold", reply


def test_trader_fallback_negation_allows_short_filler():
    """明确否定词与方向词之间隔几个字仍算否定（按分句判定，不设字数上限）。"""
    for reply in (
        "避免在高位买入。",
        "避免高位追涨买入。",
        "不要在此时买入。",
        "切勿在此位置买入。",
        "不建议此时追涨买入。",
        "不建议现在追高买入，观望。",
    ):
        result = Trader(CapturingLLM(reply)).execute(STATE)
        assert result.metadata["decision"] == "hold", reply


def test_trader_fallback_negation_does_not_cross_clause():
    """否定不能跨分句：「不建议追高，但可买入」里的买入没有被否定。"""
    result = Trader(CapturingLLM("不建议追高，但可买入。")).execute(STATE)
    assert result.metadata["decision"] == "buy"


def test_trader_fallback_bie_is_not_negation_inside_words():
    """「别」只在本身是否定词时生效，特别/分别/差别/识别 里的「别」不能吞掉方向。"""
    for reply in ("特别值得买入。", "差别在于买入时机。", "识别出买入信号。"):
        result = Trader(CapturingLLM(reply)).execute(STATE)
        assert result.metadata["decision"] == "buy", reply

    # 两个方向都出现时仍按歧义处理
    result = Trader(CapturingLLM("分别是买入和卖出。")).execute(STATE)
    assert result.metadata["decision"] == "hold"


def test_trader_fallback_declaration_allows_trailing_brackets():
    """声明行尾带收尾括号/引号时仍要识别为声明。"""
    for reply in ("交易方向：卖出）", "交易方向：“卖出”"):
        result = Trader(CapturingLLM(reply)).execute(STATE)
        assert result.metadata["decision"] == "sell", reply


def test_trader_fallback_declaration_allows_trailing_punctuation():
    """声明行尾是分号/叹号等标点时不能掉声明（掉了就可能被歧义规则吞成 hold）。"""
    reply = "前文提到逢低买入的交易计划。交易方向：卖出；"
    result = Trader(CapturingLLM(reply)).execute(STATE)
    assert result.metadata["decision"] == "sell"


def test_trader_fallback_negation_works_across_long_filler():
    """否定按分句判定而不是按字数窗口：隔 7 个字以上的否定句也要判 hold。"""
    for reply in (
        "不建议在当前这个位置买入。",
        "不建议在目前这个位置追涨买入。",
        "避免在当前这个相对高位买入。",
    ):
        result = Trader(CapturingLLM(reply)).execute(STATE)
        assert result.metadata["decision"] == "hold", reply


def test_trader_fallback_negation_stops_at_clause_boundary():
    """转折连词与换行都是分句边界：前一句的否定不能吞掉后一句的方向。"""
    for reply, expected in (
        ("不建议追高但可买入。", "buy"),
        ("不建议卖出\n可以买入", "buy"),
        ("不建议买入，但可以卖出。", "sell"),
    ):
        result = Trader(CapturingLLM(reply)).execute(STATE)
        assert result.metadata["decision"] == expected, reply


def test_trader_fallback_more_negation_words():
    """常见否定说法都算否定，不能判成方向。"""
    for reply in ("切忌追高买入。", "禁止买入。", "拒绝买入。", "并非买入时机。", "不打算买入。"):
        result = Trader(CapturingLLM(reply)).execute(STATE)
        assert result.metadata["decision"] == "hold", reply


def test_trader_fallback_bie_words_do_not_swallow_direction():
    """含「别」的常见词（类别/区别/辨别/别的…）不能被当成否定。"""
    for reply in (
        "类别属于买入。", "区别在于买入时机。", "辨别出买入信号。",
        "别的买入理由更充分。", "别人买入不影响判断。",
    ):
        result = Trader(CapturingLLM(reply)).execute(STATE)
        assert result.metadata["decision"] == "buy", reply


def test_trader_fallback_bare_bu_with_auxiliary_verb():
    """裸「不」+ 单字助动词也算否定（不该/不再/不能/不可/不必/不用/不想/不敢…）。"""
    for reply in (
        "不该买入。", "不再买入。", "不能买入。", "不可买入。", "不必买入。",
        "不用买入。", "不想买入。", "不敢买入。", "不太买入。", "不值买入。",
        "不该卖出。", "不再卖出。", "不能卖出。", "不必卖出。",
    ):
        result = Trader(CapturingLLM(reply)).execute(STATE)
        assert result.metadata["decision"] == "hold", reply


def test_trader_fallback_bare_bu_does_not_swallow_verb_phrases():
    """「不」+ 多字动词不算否定（不改变/不排除/不排除…），方向要保住。"""
    for reply in ("不改变买入判断。", "不排除买入可能。", "不排除买入机会。"):
        result = Trader(CapturingLLM(reply)).execute(STATE)
        assert result.metadata["decision"] == "buy", reply


def test_trader_fallback_boundary_covers_dash_ellipsis_brackets():
    """破折号/省略号是分句边界；括号是补充说明——括号内外的否定互不传播。"""
    for reply in ("不建议追高——可以买入。", "不建议追高……可以买入。"):
        result = Trader(CapturingLLM(reply)).execute(STATE)
        assert result.metadata["decision"] == "buy", reply

    # 方向词在括号内：只看组内前缀，前一句的否定不生效
    for reply in ("不建议追高（可以买入）。", "避免追高（逢低买入）。"):
        result = Trader(CapturingLLM(reply)).execute(STATE)
        assert result.metadata["decision"] == "buy", reply

    # 方向词在括号外：括号里的状语不能切断否定
    for reply in ("不建议（追高）买入。", "不要（追高）买入。", "切勿（追高）买入。",
                  "避免（追高）买入。", "避免(追高)买入。"):
        result = Trader(CapturingLLM(reply)).execute(STATE)
        assert result.metadata["decision"] == "hold", reply

    # 括号内的否定照常生效
    result = Trader(CapturingLLM("（不建议买入）")).execute(STATE)
    assert result.metadata["decision"] == "hold"


def test_trader_fallback_bie_negation_words_still_negate():
    """`别提/别看/别管/别无` 本身引导否定，不能被屏蔽掉。"""
    for reply in ("别看买入信号。", "别管买入时机。", "别提买入。", "别无他法买入。"):
        result = Trader(CapturingLLM(reply)).execute(STATE)
        assert result.metadata["decision"] == "hold", reply


def test_trader_fallback_fangbu_is_not_negation():
    """「不妨」是建议语气，不是对买入的否定。"""
    result = Trader(CapturingLLM("不妨买入。")).execute(STATE)
    assert result.metadata["decision"] == "buy"


def test_trader_fallback_declaration_allows_ellipsis_and_dash():
    """声明行尾是省略号/破折号时不能掉声明（掉了可能被歧义规则吞成 hold）。"""
    reply = "卖出条件已满足。\n交易方向：买入……"
    result = Trader(CapturingLLM(reply)).execute(STATE)
    assert result.metadata["decision"] == "buy"


# ---------------------------------------------------------------------------
# Task 3：组合经理兜底不再伪造置信度（界面「置信度」的上游）
# ---------------------------------------------------------------------------


def test_pm_fallback_does_not_invent_confidence():
    """兜底自由文本拿不到置信度时必须是 None，不能编一个 0.6~0.85 的数字。"""
    from src.agents.portfolio.portfolio_manager import PortfolioManager

    llm = CapturingLLM("**评级**：持有\n**建议仓位**：30-50%")
    result = PortfolioManager(llm).execute({"stock_code": "000001", "stock_name": "测试股份"})
    assert result.confidence is None
    assert result.metadata["rating"] == "持有"
    assert result.metadata["structured"] is False


def test_get_summary_handles_missing_confidence():
    """get_summary 遇到 confidence 为 None 时输出「数据不足」，不得抛 TypeError。"""
    from src.orchestrator.states import WorkflowConfig
    from src.orchestrator.workflow import AnalysisWorkflow

    workflow = AnalysisWorkflow(
        llm_client=CapturingLLM(),
        config=WorkflowConfig(
            max_debate_rounds=1,
            max_risk_rounds=1,
            enable_memory=False,
            enable_reflection=False,
        ),
        adapter=None,
    )
    summary = workflow.get_summary({
        "stock_code": "000001",
        "stock_name": "测试股份",
        "analysis_date": "2026-12-09",
        "final_decision": "决策正文",
        "final_rating": "持有",
        "final_action": "hold",
        "confidence": None,
    })
    assert "数据不足" in summary


def test_pm_fallback_reads_all_seven_ratings_with_bold_label():
    """`**评级**：X`（加粗在冒号前）必须能识别全部七档，不能退化成子串匹配。"""
    from src.agents.portfolio.portfolio_manager import PortfolioManager

    expected = {
        "强烈买入": "buy", "买入": "buy", "增持": "buy", "持有": "hold",
        "减持": "sell", "卖出": "sell", "强烈卖出": "sell",
    }
    for rating, action in expected.items():
        reply = f"**评级**：{rating}\n**建议仓位**：30-50%"
        result = PortfolioManager(CapturingLLM(reply)).execute(STATE)
        assert result.metadata["rating"] == rating, rating
        assert result.metadata["decision"] == action, rating
        assert result.confidence is None


def test_pm_fallback_tail_keeps_strong_sell_and_overweight():
    """没有声明时，末段统计不能把「强烈卖出」折叠成「卖出」，也不能漏掉「增持」。"""
    from src.agents.portfolio.portfolio_manager import PortfolioManager

    for reply, rating in (
        ("综合判断：强烈卖出，风险已到位。", "强烈卖出"),
        ("综合判断：建议增持，逢低加仓。", "增持"),
    ):
        result = PortfolioManager(CapturingLLM(reply)).execute(STATE)
        assert result.metadata["rating"] == rating, reply
