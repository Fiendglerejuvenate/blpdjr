# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""新闻在报告里的作用：facts 提取、事件回填与渲染、下游注入"""

from src.agents.utils import facts

MULTI_FULL = {
    "code": "300308", "name": "中际旭创", "data_completeness": 3,
    "news": {"success": True, "news_count": 3, "news": [
        {"title": "中际旭创拟20亿元至40亿元回购A股股份", "source": "证券时报", "publish_time": "2026-11-24 10:10"},
        {"title": "中际旭创：股东拟减持不超过2%股份", "source": "中国证券报", "publish_time": "2026-11-18 09:00"},
        {"title": "易中天集体发声", "source": "财联社", "publish_time": "日期未知"},
    ]},
    "industry": {"success": True, "industry": "通信", "news_count": 2, "news": [
        {"title": "光模块板块景气度回升", "source": "上海证券报", "publish_time": "2026-11-23 09:00"},
        {"title": "运营商集采启动", "source": "证券日报", "publish_time": "2026-11-20 08:30"},
    ]},
    "notices": {"success": True, "total": 7,
                "high_priority": [{"title": "关于回购股份方案的公告", "type": "回购", "date": "2026-11-22"},
                                  {"title": "关于股东减持计划的公告", "type": "减持", "date": "2026-11-18"}],
                "medium_priority": [{"title": "三季度报告全文", "type": "三季度报告", "date": "2026-10-28"}],
                "low_count": 3},
    "reports": {"success": True, "count": 6, "rating_distribution": {"买入": 5, "增持": 1},
                "consensus_eps": 29.6, "consensus_eps_year": "2026", "attention_trend": "增加",
                "latest_reports": [{"title": "800G需求超预期，上调盈利预测",
                                    "institution": "中信证券", "rating": "买入", "date": "2026-10-28"}]},
}


def test_extract_news_facts_counts_dates_and_ratings():
    f = facts.extract_news_facts(MULTI_FULL)
    assert (f["news_count"], f["news_earliest"], f["news_latest"], f["news_undated_count"]) == \
        (3, "2026-11-18", "2026-11-24", 1)
    assert (f["industry_news_count"], f["notice_total"], f["notice_high_count"], f["notice_low_count"]) == \
        (2, 7, 2, 3)
    assert f["report_count"] == 6 and f["report_rating_distribution"] == "买入5、增持1"
    assert f["consensus_eps"] == 29.6 and f["consensus_eps_year"] == "2026"
    assert f["attention_trend"] == "增加" and f["data_completeness"] == 3
    text = facts.render_facts(f)
    assert "| 近期新闻条数 | 3 |" in text and "| 最新新闻日期 | 2026-11-24 |" in text
    assert "| 研报评级分布 | 买入5、增持1 |" in text and "| 一致预期EPS(元) | 29.60 |" in text


def test_news_facts_zero_is_zero_and_failed_source_is_na():
    data = {"data_completeness": 1,
            "news": {"success": True, "news_count": 1,
                     "news": [{"title": "t", "publish_time": "日期未知"}]},
            "industry": {"success": False, "message": "已关闭行业搜索"},
            "notices": {"success": True, "total": 0, "high_priority": [], "medium_priority": [], "low_count": 0},
            "reports": {"success": False, "message": "未获取到研报数据"}}
    f = facts.extract_news_facts(data)
    assert (f["news_count"], f["news_undated_count"], f["news_earliest"], f["news_latest"]) == (1, 1, None, None)
    assert (f["notice_total"], f["notice_high_count"], f["notice_low_count"]) == (0, 0, 0)
    assert f["industry_news_count"] is None and f["report_count"] is None
    assert f["consensus_eps"] is None and f["report_rating_distribution"] is None
    text = facts.render_facts(f)
    assert "| 近30天公告数 | 0 |" in text and "| 近90天研报篇数 | 数据不足 |" in text
    assert "None" not in text and "nan" not in text.lower()


# ==================== Task 2: 事件回填与渲染 ====================

from src.agents.utils import news_events as ne

KEY_EVENTS = [
    {"title": "拟20亿元至40亿元回购A股股份", "source": "news", "sentiment": "positive",
     "impact": "high", "duration": "short"},      # 是原标题的子串 → 命中
    {"title": "股东拟减持不超过2%股份", "source": "announcement", "sentiment": "negative",
     "impact": "medium", "duration": "short"},    # 命中新闻条目
    {"title": "推出大额回购计划", "source": "news", "sentiment": "positive",
     "impact": "high", "duration": "short"},      # 模型改写 → 未匹配
]


def test_collect_evidence_labels_and_dates():
    pairs = [(e["date"], e["source"]) for e in ne.collect_evidence(MULTI_FULL)]
    assert pairs[:3] == [("2026-11-24", "新闻·证券时报"), ("2026-11-18", "新闻·中国证券报"),
                         (None, "新闻·财联社")]
    assert ("2026-11-23", "行业·上海证券报") in pairs
    assert ("2026-11-22", "公告") in pairs and ("2026-10-28", "公告") in pairs
    assert ("2026-10-28", "研报·中信证券") in pairs


def test_collect_evidence_skips_failed_sources():
    data = {"news": {"success": False, "news": [{"title": "x"}]},
            "notices": {"success": True, "total": 1, "high_priority": [{"title": "公告甲", "date": "2026-11-20"}],
                        "medium_priority": []}}
    assert [(e["title"], e["date"], e["source"]) for e in ne.collect_evidence(data)] == \
        [("公告甲", "2026-11-20", "公告")]


def test_attach_evidence_grounds_fills_and_flags():
    events = ne.attach_evidence(KEY_EVENTS, ne.collect_evidence(MULTI_FULL))
    assert [e["grounded"] for e in events] == [True, True, False]
    assert events[0]["title"] == "中际旭创拟20亿元至40亿元回购A股股份"
    assert (events[0]["date"], events[0]["source"], events[0]["sentiment"], events[0]["impact"]) == \
        ("2026-11-24", "新闻·证券时报", "利好", "高")
    assert (events[2]["title"], events[2]["date"], events[2]["source"]) == ("推出大额回购计划", None, "新闻")


def test_attach_evidence_matches_paraphrase_by_shared_phrase():
    """改写过的标题靠 6 字以上的共同片段匹配到原文（"机构上调盈利预测" vs 研报原标题）"""
    events = ne.attach_evidence(
        [{"title": "机构上调盈利预测", "source": "report", "sentiment": "positive",
          "impact": "low", "duration": "long"}],
        ne.collect_evidence(MULTI_FULL),
    )
    assert events[0]["grounded"] is True
    assert events[0]["title"] == "800G需求超预期，上调盈利预测"
    assert events[0]["date"] == "2026-10-28" and events[0]["source"] == "研报·中信证券"


def test_attach_evidence_drops_duplicate_events_for_same_article():
    """同一篇文章被模型拆成两条事件时只保留第一条（实测 300308 把回购文章拆成两条）"""
    twice = [
        {"title": "完成近50亿元回购两个月，中际旭创再推最高40亿元回购方案", "source": "news",
         "sentiment": "positive", "impact": "high", "duration": "medium"},
        {"title": "再推最高40亿元回购方案", "source": "news",
         "sentiment": "positive", "impact": "medium", "duration": "short"},
    ]
    events = ne.attach_evidence(twice, ne.collect_evidence(MULTI_FULL))
    assert len(events) == 1
    assert events[0]["grounded"] is True and events[0]["impact"] == "高"


def test_attach_evidence_tolerates_malformed_model_output():
    assert ne.attach_evidence(None, []) == []
    assert ne.attach_evidence("不是列表", ne.collect_evidence(MULTI_FULL)) == []
    assert ne.attach_evidence([{"title": "甲"}, "garbage", 42], []) == [
        {"title": "甲", "date": None, "source": "未注明来源",
         "sentiment": "中性", "impact": "中", "duration": "短期", "grounded": False}]
    many = [{"title": f"事件标题编号{i}号"} for i in range(8)]
    assert len(ne.attach_evidence(many, [])) == 5


def test_render_events_sorts_escapes_and_marks_ungrounded():
    events = ne.attach_evidence(KEY_EVENTS, ne.collect_evidence(MULTI_FULL))
    text = ne.render_events(events, ["订单波动", "汇率"], ["下月财报"])
    lines = text.splitlines()
    table = lines[:lines.index("")]          # 表格在最前，到第一个空行为止
    assert table[0] == "| 日期 | 事件 | 来源 | 方向 | 影响 | 周期 |"
    assert table[2] == "| 2026-11-24 | 中际旭创拟20亿元至40亿元回购A股股份 | 新闻·证券时报 | 利好 | 高 | 短期 |"
    assert table[-1].startswith("| 未匹配到原文 | 推出大额回购计划 | 新闻 |")
    assert "**风险点**: 订单波动；汇率" in text and "**催化剂**: 下月财报" in text
    assert text.endswith("引用前请核对。")
    undated = [{"title": "易中天集体发声", "date": None, "source": "新闻·财联社", "sentiment": "中性",
                "impact": "中", "duration": "短期", "grounded": True}]
    assert ne.render_events(undated, [], []).splitlines()[2].startswith("| 日期未知 | 易中天集体发声 |")
    pipe = dict(undated[0], title="A|B\nC", grounded=False)
    assert ne.render_events([pipe], [], []).splitlines()[2] == \
        "| 未匹配到原文 | A\\|B C | 新闻·财联社 | 中性 | 中 | 短期 |"
    only_lists = ne.render_events([], ["订单波动"], [])
    assert "| 日期 |" not in only_lists and "**风险点**: 订单波动" in only_lists
    assert ne.render_events([], [], []) == ""


# ==================== Task 3: 新闻分析师接入 ====================

from tests.fakes import CapturingLLM, FakeAdapter
from src.agents.analysts.news_analyst import NewsAnalyst


class _AdapterWithIndustry(FakeAdapter):
    def get_stock_info(self, code, date_=None):
        return {**super().get_stock_info(code, date_), "industry": "通信"}


FENCE = "`" * 3      # 模型输出两侧的 json 围栏；用反引号拼出来，直接写会把本文档的代码块截断
REPLY_EVENTS = (FENCE + 'json\n{"overall_sentiment":"mixed","overall_score":60,"confidence":0.7,'
                '"dimension_scores":{"news":65,"announcement":40},'
                '"key_events":['
                '{"title":"拟20亿元至40亿元回购A股股份","source":"news","sentiment":"positive",'
                '"impact":"high","duration":"short"},'
                '{"title":"推出大额回购计划","source":"news","sentiment":"positive",'
                '"impact":"high","duration":"short"}],'
                '"risk_factors":["订单波动"],"catalysts":["下月财报"],"summary":"多空混杂"}\n' + FENCE)


def _run_news_analyst(monkeypatch, reply, multi=MULTI_FULL):
    import src.agents.analysts.news_analyst as mod
    monkeypatch.setattr(mod, "get_multi_source_news_data",
                        lambda code, stock_name="", industry="", **kwargs: multi)
    llm = CapturingLLM(reply)
    result = NewsAnalyst("x", llm, _AdapterWithIndustry()).execute(
        {"stock_code": "300308", "stock_name": "中际旭创"})
    return llm, result


def test_news_analyst_metadata_carries_facts_events_and_lists(monkeypatch):
    llm, result = _run_news_analyst(monkeypatch, REPLY_EVENTS)
    assert result.metadata["facts"]["news_count"] == 3
    assert result.metadata["facts"]["report_rating_distribution"] == "买入5、增持1"
    events = result.metadata["events"]
    assert [e["grounded"] for e in events] == [True, False] and events[0]["date"] == "2026-11-24"
    assert result.metadata["risk_factors"] == ["订单波动"]
    assert result.metadata["catalysts"] == ["下月财报"]
    assert "不可信的第三方文本" in NewsAnalyst.SYSTEM_PROMPT
    assert "评级分布：买入5、增持1" in llm.prompts[0]
    assert result.metadata["signals"]          # 原有键不受影响


def test_news_report_content_no_longer_renders_events(monkeypatch):
    _, result = _run_news_analyst(monkeypatch, REPLY_EVENTS)
    assert "#### 关键事件" not in result.content
    assert "#### 风险因素" not in result.content and "#### 潜在催化剂" not in result.content
    assert "数据完整度**: 3/3" in result.content and "#### 核心摘要" in result.content


def test_news_analyst_failed_parse_has_facts_but_no_events(monkeypatch):
    _, result = _run_news_analyst(monkeypatch, "模型这次没有输出 JSON")
    assert result.metadata["facts"]["notice_total"] == 7
    assert result.metadata["events"] == [] and result.metadata["risk_factors"] == []
    assert "未能形成可靠的结构化新闻判断" in result.content


# ==================== Task 4: 编排层透传与最终报告 ====================

from unittest.mock import patch

from src.agents.base import AgentResult
from src.agents.analysts.team import AnalystTeam
from src.agents.utils.reports import events_block, format_analyst_reports
from src.agents.researchers import BullResearcher, BearResearcher, ResearchManager
from src.agents.trader.trader import Trader
from src.agents.portfolio.portfolio_manager import PortfolioManager
from src.agents.risk import AggressiveAnalyst, ConservativeAnalyst, NeutralAnalyst, RiskManager
from src.conversation.tools.multi_agent_analyze_tool import MultiAgentAnalyzeTool
from src.orchestrator.states import WorkflowConfig
from src.orchestrator.workflow import AnalysisWorkflow

DOWNSTREAM = [BullResearcher, BearResearcher, ResearchManager, Trader, PortfolioManager,
              AggressiveAnalyst, ConservativeAnalyst, NeutralAnalyst, RiskManager]
EVENTS = [{"title": "回购", "date": "2026-11-24", "source": "新闻·证券时报",
           "sentiment": "利好", "impact": "高", "duration": "短期", "grounded": True}]
ROW = "| 2026-11-24 | 回购 | 新闻·证券时报 | 利好 | 高 | 短期 |"


def _agent_result(content="正文", **metadata):
    return AgentResult(agent_name="x", content=content, confidence=0.6, metadata=metadata)


def _workflow():
    cfg = WorkflowConfig(enable_memory=False, enable_reflection=False)
    return AnalysisWorkflow(llm_client=CapturingLLM(), config=cfg, adapter=FakeAdapter())


def test_run_analysts_carries_events_lists_and_warnings():
    wf = _workflow()
    results = {
        "news": _agent_result(facts={"news_count": 3}, events=EVENTS, risk_factors=["订单波动"],
                              catalysts=["下月财报"],
                              warnings=["新闻面偏多(65分)但资金面偏空(30分)"]),
        "technical": _agent_result(facts={"close": 417.0}),
    }
    with patch.object(wf.analyst_team, "analyze", return_value=results):
        out = wf._run_analysts({"stock_code": "300308", "stock_name": "中际旭创", "analysis_date": None})
    assert set(out["news_report"]) == {"content", "facts", "events", "risk_factors", "catalysts", "warnings"}
    assert out["news_report"]["events"] == EVENTS
    assert set(out["technical_report"]) == {"content", "facts"}      # 没有这些键的分析师不多出空键


def test_news_facts_enter_shared_snapshot():
    state = {"news_report": {"content": "正文", "facts": facts.extract_news_facts(MULTI_FULL)}}
    text = format_analyst_reports(state)
    assert "| 近期新闻条数 | 3 |" in text and "| 研报评级分布 | 买入5、增持1 |" in text
    assert "唯一真相源" in text and "近期关键事件" not in text      # 只有 facts、没有事件时不出事件区块


def test_events_block_empty_without_news_data():
    assert events_block({}) == ""
    assert events_block({"news_report": {"content": "正文"}}) == ""
    assert events_block({"news_report": "一段字符串"}) == ""


def test_every_downstream_agent_sees_events_untruncated():
    state = {"news_report": {"content": "甲" * 800, "events": EVENTS, "risk_factors": ["订单波动"],
                             "catalysts": []}}
    for cls in DOWNSTREAM:
        text = cls(CapturingLLM())._get_analyst_reports(state)
        assert ROW in text and "**风险点**: 订单波动" in text, cls.__name__
    pm_text = PortfolioManager(CapturingLLM())._get_analyst_reports(state)
    assert pm_text.startswith("### 新闻分析\n" + "甲" * 500 + "...")   # 正文确实被截断，事件仍在


def test_final_report_shows_events_and_divergence_note():
    tool = MultiAgentAnalyzeTool(CapturingLLM(), FakeAdapter())
    result = {"stock_code": "300308",
              "news_report": {"content": "新闻正文", "facts": {"news_count": 3}, "events": EVENTS,
                              "risk_factors": ["订单波动"], "catalysts": ["下月财报"],
                              "warnings": ["新闻面偏多(65分)但资金面偏空(30分)"]}}
    text = tool._format_result(result, 1.0)
    assert "## 近期关键事件与催化剂（新闻分析师提取）" in text and ROW in text
    assert "[!] 新闻面偏多(65分)但资金面偏空(30分)" in text
    assert "引用前请核对" in text and "| 近期新闻条数 | 3 |" in text


def test_final_report_without_news_events_has_no_empty_section():
    tool = MultiAgentAnalyzeTool(CapturingLLM(), FakeAdapter())
    text = tool._format_result(
        {"stock_code": "300308", "news_report": {"content": "新闻正文", "events": [], "risk_factors": []}}, 1.0)
    assert "近期关键事件" not in text and "[!]" not in text


def test_cross_validate_writes_warnings():
    team = AnalystTeam(CapturingLLM(), FakeAdapter())
    results = {"news": _agent_result(score=70), "sentiment": _agent_result(score=30)}
    team._cross_validate(results)
    assert results["news"].metadata["warnings"] == ["新闻面偏多(70分)但资金面偏空(30分)，需警惕利好出尽"]
    assert "cross_validation" not in results["news"].metadata
    small = {"news": _agent_result(score=55), "sentiment": _agent_result(score=40)}
    team._cross_validate(small)
    assert "warnings" not in small["news"].metadata
