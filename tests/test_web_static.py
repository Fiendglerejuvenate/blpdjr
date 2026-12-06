# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""前端静态资源的守卫测试

前端没有 JS 测试框架，这里只守三件容易悄悄退化的事：

- 文件齐全；
- 零外链（离线可用，也不会把请求发给外部域名）；
- 脚本是经典 `<script src>`、按依赖顺序加载（`md.js` 先于 `app.js`）。

另外用 node 真跑一遍 `md.js`，守「模型输出里的 HTML 必须被转义」这条底线
（`app.js` 把渲染结果直接塞进 `innerHTML`，漏了转义就是可执行的 XSS）。
行为层面的其他验证靠计划里的人工清单。
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "web" / "static"


def test_static_files_present():
    for name in ("index.html", "styles.css", "md.js", "kline.js", "result.js", "app.js"):
        assert (STATIC / name).is_file(), name


def test_no_external_requests():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    assert not re.search(r"""(?:src|href)\s*=\s*['"]https?://""", html)
    assert "http://" not in css and "https://" not in css and "@import" not in css


def test_index_local_references_exist():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    refs = re.findall(r"""(?:src|href)="([^"#]+)""", html)
    assert refs and all((STATIC / ref.rsplit("/", 1)[-1]).is_file() for ref in refs)


def test_scripts_are_classic_and_ordered():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'type="module"' not in html
    order = [name.rsplit("/", 1)[-1] for name in re.findall(r"""<script src="([^"]+)""", html)]
    assert order.index("md.js") < order.index("kline.js") < order.index("result.js") < order.index("app.js")


def test_index_has_csp():
    """XSS 的第二道防线：即使渲染层漏了转义，内联脚本也起不来。"""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    match = re.search(
        r'''<meta http-equiv="Content-Security-Policy" content="([^"]+)"''', html
    )
    assert match, "index.html 缺少 CSP meta"
    policy = match.group(1)
    assert "default-src 'self'" in policy
    assert "script-src 'self'" in policy
    assert "connect-src 'self'" in policy


NODE_RENDER_SCRIPT = r"""
global.window = {};
var fs = require("fs");
eval(fs.readFileSync(process.argv[1], "utf8"));
var md = global.window.SA.md;
process.stdout.write(JSON.stringify({
  injected: md.render("<img src=x onerror=alert(1)>\n\n**加粗**"),
  table: md.render("| a | b |\n|---|---|\n| <script>x</script> | 1 |")
}));
"""


def test_markdown_renderer_escapes_html():
    """模型输出可以包含任意字符串，渲染结果里不能出现可执行的标签。"""
    node = shutil.which("node")
    if not node:
        import pytest

        pytest.skip("本机没有 node")

    proc = subprocess.run(
        [node, "-e", NODE_RENDER_SCRIPT, str(STATIC / "md.js")],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr

    out = json.loads(proc.stdout)

    # 段落里的原始标签被转义成文本，同时 `**` 语法照旧生效
    assert "<img" not in out["injected"]
    assert "&lt;img" in out["injected"]
    assert "<strong>加粗</strong>" in out["injected"]

    # 表格单元格同理
    assert "<script>" not in out["table"]
    assert "&lt;script&gt;" in out["table"]



# ── 结果区渲染契约（node 直跑 result.js，避免引入 jsdom）────────────────

def _bars(count=250):
    return [
        {
            "date": f"2025-{(i % 12) + 1:02d}-{(i % 27) + 1:02d}",
            "open": 10 + i * 0.01, "close": 10.05 + i * 0.01,
            "high": 10.1 + i * 0.01, "low": 9.95 + i * 0.01,
            "volume": 1_000_000 + i, "pct_change": 0.5,
        }
        for i in range(count)
    ]


DEEP_PAYLOAD = {
    "kind": "deep",
    "stock": {"code": "300308", "name": "中际旭创"},
    "analysis_date": "2026-11-28",
    "rating": {"label": "卖出", "action": "sell", "confidence": 0.85},
    "facts": [{"key": "close", "label": "收盘价", "value": "516.15", "missing": False}],
    "events": {"events": [{"date": "2026-11-25", "title": "控股股东减持", "source": "公告",
                           "sentiment": "利空", "grounded": True}], "risk_factors": [], "catalysts": []},
    "analysts": [{"key": "technical_report", "title": "技术分析", "content": "价格沿 MA20 上行。", "warnings": []}],
    "debate": {
        "rounds": 1,
        "bull": [{"round": 1, "text": "算力需求确定。"}],
        "bear": [{"round": 1, "text": "估值透支。"}],
        "judge_decision": "看跌方更有说服力。", "investment_plan": "减仓。",
        "decision": "sell", "confidence": 0.85,
    },
    "trader": {"plan": "FINAL TRANSACTION PROPOSAL: SELL"},
    "risk": {"rating": "sell", "rounds": 1, "aggressive": [], "conservative": [], "neutral": [],
             "judge_decision": "风险评级：卖出"},
    "final": {"decision": "卖出"},
    "quantitative_risk_metrics": {"volatility": 0.05, "max_drawdown": -0.31,
                                  "annualized_return": -0.12, "sharpe_ratio": -0.4, "data_days": 299},
    "text": "报告正文。",
}


NODE_RESULT_SCRIPT = r"""
var fs = require("fs");
var vm = require("vm");
var ctx = { console: console, JSON: JSON, Math: Math };
ctx.window = ctx;
vm.createContext(ctx);
["md.js", "kline.js", "result.js"].forEach(function (name) {
  vm.runInContext(fs.readFileSync(process.argv[1] + "/" + name, "utf8"), ctx);
});
var payload = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
var bars = payload.__bars || [];
var ws = { classList: { add: function(){}, remove: function(){} }, innerHTML: "", querySelectorAll: function(){ return []; } };
ctx.SA.result.render(ws, { status: "completed", result: { payload: payload } }, { onPick: function(){}, kline: ctx.SA.kline });
var slot = { innerHTML: "" };
ctx.SA.kline.render(slot, bars, {});
process.stdout.write(JSON.stringify({ html: ws.innerHTML, kline: slot.innerHTML }));
"""


def _render_result(payload):
    node = shutil.which("node")
    if not node:
        import pytest

        pytest.skip("本机没有 node")

    import tempfile

    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False)
        path = handle.name
    try:
        proc = subprocess.run(
            [node, "-e", NODE_RESULT_SCRIPT, str(STATIC), path],
            capture_output=True, text=True, timeout=30,
        )
    finally:
        Path(path).unlink(missing_ok=True)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_overview_stacks_decision_above_kline():
    """最终决策与日K线上下排列（并排会把 K 线压扁，卡片底部留白）。"""
    out = _render_result({**DEEP_PAYLOAD, "__bars": _bars()})
    html = out["html"]
    assert html.index("最终决策") < html.index("日K线")
    assert 'data-panel="overview"><div class="card card-pad"><h3>最终决策' in html


def test_risk_rating_is_chinese_and_kline_caption_not_duplicated():
    """风控评级不能把后端枚举直接印在界面上；K 线说明只留图内一处。"""
    out = _render_result({**DEEP_PAYLOAD, "__bars": _bars()})
    html = out["html"]
    assert ">卖出<" in html
    assert ">sell<" not in html
    assert "日K线<small>近" not in html
    assert html.count("近 250 个交易日") == 0
    assert out["kline"].count("近 250 个交易日") == 1

    # 缺数据：评级为空显示「数据不足」，K 线空数组有兜底，且不出现 None
    sparse = {"kind": "deep", "stock": {"code": "000001"}, "risk": {}, "debate": {}}
    empty_html = _render_result(sparse)["html"]
    assert "数据不足" in empty_html and ">None<" not in empty_html
    assert "K 线数据不足" in _render_result({**sparse, "__bars": []})["kline"]


def test_missing_confidence_renders_as_insufficient():
    """组合经理兜底给不出置信度（null）时，界面必须显示「数据不足」而不是数字或 None。"""
    payload = {
        **DEEP_PAYLOAD,
        "rating": {**DEEP_PAYLOAD["rating"], "confidence": None},
        "__bars": _bars(),
    }
    html = _render_result(payload)["html"]
    assert "置信度" in html
    assert "数据不足" in html
    assert ">None<" not in html


# ── 历史切换的竞态保护（源码契约；前端没有 JS 测试框架，禁止引入 jsdom）──


def _function_body(source, signature):
    """截取 `signature` 起、到下一个顶层 `function ` 之前的源码片段。"""
    start = source.index(signature)
    rest = source[start + len(signature):]
    nxt = re.search(r"\n  function ", rest)
    return source[start:] if not nxt else source[start:start + len(signature) + nxt.start()]


def test_history_open_is_guarded_and_workspace_not_stolen():
    """连点历史只留最后一次；运行中的 run 跑完不能把右侧抢回正在回看的那条。"""
    src = (STATIC / "app.js").read_text(encoding="utf-8")

    # 1. openRun 用自增序号做守卫：过期响应（then / catch）一律丢弃
    assert "openSeq" in src
    open_run = _function_body(src, "function openRun(")
    assert "++state.openSeq" in open_run
    assert "seq !== state.openSeq" in open_run

    # 2. hydrateTurn 只负责把详情落到 turn 上，不碰右侧工作区
    assert "function hydrateTurn(" in src
    hydrate = _function_body(src, "function hydrateTurn(")
    assert "renderWorkspace" not in hydrate

    # 3. finishTurn 刷右侧前必须先看是否正在回看历史
    finish = _function_body(src, "function finishTurn(")
    assert "if (!state.viewing)" in finish
    assert "renderWorkspace(run)" in finish


# ── 历史回看视图（源码契约；行为靠计划里的人工验收清单）──────────────


def test_history_view_rebuilds_conversation():
    """切换历史时中间对话流要跟着换成那条历史，并给出回到当前对话的出口。"""
    src = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "styles.css").read_text(encoding="utf-8")

    # 1. 进出历史视图的三个入口都在
    assert "function enterHistoryView(" in src
    assert "function exitHistoryView(" in src
    assert "function showHistoryTurn(" in src

    # 2. 只读横幅与回到当前对话的按钮
    assert 'data-action="back-live"' in src
    assert "正在回看历史分析" in src

    # 3. 用时只能来自 run.finished_at：老数据缺它就不显示，绝不能用 Date.now() 编造
    assert "run.finished_at" in src
    show = _function_body(src, "function showHistoryTurn(")
    assert "finishedAt = Date.now()" not in show

    # 4. 横幅样式
    assert ".hist-banner" in css


def test_overview_does_not_duplicate_facts_table():
    """概览页与「指标」页渲染的是同一份 facts，概览不该再重复一整张表。"""
    html = _render_result({**DEEP_PAYLOAD, "__bars": _bars()})["html"]

    # 只剩「指标」页那一份
    assert html.count("确定性指标") == 1

    overview = html[html.index('data-panel="overview"'):html.index('data-panel="analysts"')]
    assert '<table class="facts"' not in overview

    metrics = html[html.index('data-panel="metrics"'):html.index('data-panel="text"')]
    assert '<table class="facts"' in metrics
    assert "数字不经过模型" in metrics


def test_sidebar_is_collapsible_and_never_unreachable():
    """侧栏可收起/展开并持久化；窄屏也不能被藏死（否则历史、主题、新对话全不可达）。"""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    src = (STATIC / "app.js").read_text(encoding="utf-8")

    # 1. 切换按钮与可访问性属性
    assert 'id="btnSide"' in html
    assert 'id="sidebar"' in html
    assert 'aria-controls="sidebar"' in html

    # 2. 首屏预置：先于样式绘制写入 data-sidebar，避免闪一下宽栏
    assert "sa.sidebar" in html
    assert "data-sidebar" in html

    # 3. 窄屏不再把侧栏整列藏死
    assert not re.search(r"\.sidebar\s*\{[^}]*display:\s*none", css)
    assert 'data-sidebar="collapsed"' in css
    assert "56px" in css

    # 4. 交互入口
    assert "sa.sidebar" in src
    assert "function toggleSidebar(" in src


def test_chat_reply_is_inlined_and_keeps_workspace_untouched():
    """追问（没有结构化结果）的回答要直接在对话流里答，且不覆盖右侧分析结果。"""
    src = (STATIC / "app.js").read_text(encoding="utf-8")

    # 1. 按结果形态区分纯对话与分析结果（不是按有没有工具）
    assert "function isChatOnly(" in src
    chat_only = _function_body(src, "function isChatOnly(")
    assert "payload" in chat_only and "kind" in chat_only
    assert '"deep"' in chat_only and '"standard"' in chat_only and '"screen"' in chat_only

    # 2. 回答内联到 turn 里
    assert "function replyHtml(" in src
    assert 'class="card card-pad reply md"' in src
    assert "reply-wrap" in src
    hydrate = _function_body(src, "function hydrateTurn(")
    assert "turn.reply" in hydrate

    # 3. 纯对话不覆盖右侧：优先恢复上一份分析结果，没有才用占位
    finish = _function_body(src, "function finishTurn(")
    assert "turn.reply" in finish
    assert "state.lastRun" in finish
    assert "本次回答已在对话流中" in src

    # 4. 失败时不渲染半截正文
    reply = _function_body(src, "function replyHtml(")
    assert "turn.failed" in reply


def test_result_pane_collapses_to_a_single_toggle():
    """右侧结果区整列可收起，只留右上角常驻开关；两侧折叠可以叠加。"""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    src = (STATIC / "app.js").read_text(encoding="utf-8")

    assert 'id="btnWs"' in html
    assert 'aria-controls="ws"' in html
    assert "sa.ws" in html and "data-ws" in html

    css_no_space = re.sub(r"\s+", " ", css)
    assert 'data-ws="collapsed"' in css_no_space
    assert "232px minmax(0, 1fr) 0" in css_no_space
    assert 'html[data-sidebar="collapsed"][data-ws="collapsed"]' in css_no_space
    assert ".ws-toggle" in css_no_space

    assert "sa.ws" in src
    assert "function toggleWorkspace(" in src

    # 新结果不得自动弹开右侧：收尾与历史回看路径里不许出现 applyWorkspace
    for name in ("function finishTurn(", "function showHistoryTurn("):
        assert "applyWorkspace" not in _function_body(src, name)

    # 用户显式点「在结果区打开」时要先展开
    assert "applyWorkspace" in _function_body(src, "function openRun(")
