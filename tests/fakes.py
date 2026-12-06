# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""测试共用替身：确定性 adapter + 记录 prompt 的假 LLM

不依赖 DuckDB、网络与真实 LLM，供 facts 相关测试使用。
"""

import math

import pandas as pd

FINANCIAL = {
    "roe": 23.57,
    "net_margin": 20.11,
    "revenue_growth": 12.5,
    "profit_growth": 30.2,
    "debt_ratio": 40.3,
    "report_date": "2026-09-30",
}


def make_daily(bars: int = 300) -> pd.DataFrame:
    """构造确定性的日线数据（有趋势、有波动，指标可算）"""
    rows = []
    for i in range(bars):
        close = 100 + 0.5 * i + 5 * math.sin(i / 7)
        rows.append({
            "open": close - 0.5,
            "high": close + 1.0,
            "low": close - 1.2,
            "close": close,
            "volume": 1_000_000 + 10_000 * (i % 13),
        })
    df = pd.DataFrame(rows)
    df["date"] = pd.date_range("2025-01-01", periods=bars, freq="D")
    df["pct_change"] = df["close"].pct_change() * 100
    df["amount"] = df["close"] * df["volume"]
    return df


class FakeAdapter:
    """确定性 adapter：不依赖 DuckDB 与网络"""

    def __init__(self, bars: int = 300, with_financial: bool = True):
        self.daily = make_daily(bars)
        self.with_financial = with_financial

    def get_stock_daily(self, code, start_date=None, end_date=None):
        return self.daily.copy()

    def get_stock_info(self, code, date_=None):
        return {
            "code": str(code).zfill(6),
            "name": "测试股份",
            "pe": 18.97,
            "pb": 5.21,
            "circ_share": 1.1e9,
        }

    def get_market_statistics(self, end_date=None):
        return {}

    def get_latest_trading_date(self):
        return self.daily["date"].max().date()

    def get_latest_financial(self, code, as_of=None):
        return dict(FINANCIAL) if self.with_financial else {}


class ScriptedLLM:
    """按 system_prompt 关键词返回固定文本的假 LLM

    供「流式路径与 run() 对齐」的测试使用：既记录调用，又能让各角色返回
    可区分的确定性文本。关键词按声明顺序匹配，命中即返回。
    """

    # (关键词, 固定回复)，前面的命中即返回。
    # 角色名要排在泛词前面：看涨研究员的 prompt 里会提到「看跌」，反之亦然，
    # 只按「看涨/看跌」匹配会让两个角色拿到同一段文本，测试就失去了区分度。
    SCRIPT = (
        ("研究经理", "决策：持有。"),
        ("看涨研究员", "看涨观点：建议买入。"),
        ("看跌研究员", "看跌观点：建议观望。"),
        ("激进分析师", "激进观点：积极建仓。"),
        ("保守分析师", "保守观点：谨慎观望。"),
        ("中性分析师", "中性观点：平衡配置。"),
        ("风险经理", "**评级**：持有\n**风险提示**：关注波动"),
        ("投资组合", "**评级**：持有\n**建议仓位**：30-50%"),
        ("交易员", "FINAL TRANSACTION PROPOSAL: **HOLD**\n操作建议：观望"),
        ("保守", "保守观点：谨慎观望。"),
        ("中性", "中性观点：平衡配置。"),
        ("激进", "激进观点：积极建仓。"),
        ("看涨", "看涨观点：建议买入。"),
        ("看跌", "看跌观点：建议观望。"),
    )

    def __init__(self, name: str = "scripted"):
        self.name = name
        self.calls = []
        self.model = f"scripted-{name}"

    def _reply(self, system_prompt: str) -> str:
        for keyword, reply in self.SCRIPT:
            if keyword in system_prompt:
                return reply
        return "决策：持有。"

    def chat_with_system(self, system_prompt="", user_message="", **kwargs):
        self.calls.append((system_prompt, user_message))
        return self._reply(system_prompt)

    def chat(self, *args, **kwargs):
        system_prompt = kwargs.get("system_prompt", "")
        if not system_prompt and args:
            system_prompt = str(args[0])
        return self._reply(system_prompt)

    def chat_with_system_structured(self, **kwargs):
        return None


class FakeChatAgent:
    """假 Agent：不解析意图、不落盘，只按脚本返回一次对话结果

    供 Web 服务层与 HTTP 层测试共用（所以不依赖 pytest fixture）：
    - ``calls`` 记录收到的每条消息；
    - ``gate`` 用于把一次对话挂在后台，模拟"正在分析"；
    - ``error`` 让对话以异常结束，模拟 LLM 鉴权失败等。
    """

    llm = object()
    deep_llm = None

    def __init__(self):
        self.calls = []
        self.reset_count = 0
        self.error = None
        self.gate = None

    # 真正的导入放在方法里：fakes 被大量轻量单测引用，
    # 在模块级拉 src.conversation.agent 会顺带加载配置与 LLM 客户端。
    def chat_with_trace(self, text, event_sink=None):
        from src.conversation.agent import ChatOutcome
        from src.conversation.tools.base import ToolResult

        self.calls.append(text)

        def emit(stage, status, data=None, message=""):
            if event_sink is not None:
                event_sink({
                    "stage": stage,
                    "status": status,
                    "data": data,
                    "message": message,
                    "timestamp": 1.0,
                })

        emit("intent", "completed", {"intent": "analyze_stock", "tool": "get_market_overview"})
        emit("tool:get_market_overview", "started", message="大盘温度与涨跌分布")
        if self.gate is not None:
            self.gate.wait(5)
        if self.error is not None:
            emit("tool:get_market_overview", "failed", message=str(self.error))
            raise self.error
        emit("tool:get_market_overview", "completed", message="ok")
        return ChatOutcome(
            text=f"回复 {text}",
            tool="get_market_overview",
            result=ToolResult(success=True, data={"x": 1}, display_text=f"回复 {text}"),
        )

    def reset(self):
        self.reset_count += 1


class CapturingLLM:
    """记录每次 user_message 的假 LLM；结构化输出一律返回 None（走 fallback）"""

    model = "fake"

    def __init__(self, reply: str = "占位"):
        self.prompts = []
        self.reply = reply

    def chat_with_system(self, system_prompt="", user_message="", **kwargs):
        self.prompts.append(user_message)
        return self.reply

    def chat(self, *args, **kwargs):
        return self.reply

    def chat_with_system_structured(self, **kwargs):
        return None
