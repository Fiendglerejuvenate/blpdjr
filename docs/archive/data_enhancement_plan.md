# AKShare 数据增强方案

> 版本：v1.0
> 日期：2026-03-24
> 目标：为多智能体分析师团队提供A股特色数据支持

---

## 一、当前数据架构

### 1.1 现有数据源

```
src/data/
├── collectors/
│   ├── akshare.py      # AkShare采集器（已有基础功能）
│   ├── tushare.py      # Tushare采集器
│   └── ...
└── adapter/
    └── integrated_adapter.py  # 整合数据适配器
```

### 1.2 AkShareCollector 已支持功能

| 方法 | 功能 | 分析师使用 |
|------|------|-----------|
| `get_stock_daily()` | 日K数据 | TechnicalAnalyst ✅ |
| `get_stock_info()` | 股票信息 | 全部 ✅ |
| `get_index_daily()` | 指数数据 | - |
| `get_realtime_quote()` | 实时行情 | - |
| `get_north_flow()` | 北向资金汇总 | SentimentAnalyst ⚠️ |
| `get_sector_list()` | 板块列表 | - |

### 1.3 分析师团队数据需求

| 分析师 | 需要的数据 | 优先级 |
|--------|-----------|--------|
| **TechnicalAnalyst** | 日K数据、技术指标 | ✅ 已满足 |
| **FundamentalAnalyst** | PE/PB、财务报表 | ⚠️ 部分满足 |
| **NewsAnalyst** | 新闻、公告 | ❌ 需外部工具 |
| **SentimentAnalyst** | 北向资金、龙虎榜、融资融券、资金流向 | ❌ 需增强 |

---

## 二、数据增强设计

### 2.1 新增数据接口

```python
# 扩展 AkShareCollector，新增方法：

class AkShareCollector(BaseCollector):
    # ===== 已有方法 =====
    get_stock_daily()
    get_stock_info()
    get_index_daily()
    get_realtime_quote()
    get_north_flow()
    get_sector_list()

    # ===== 新增方法 =====

    # 1. 资金流向（个股）
    def get_individual_money_flow(self, code: str, days: int = 30) -> pd.DataFrame

    # 2. 北向资金持股明细
    def get_north_holding_detail(self, code: str) -> Dict[str, Any]

    # 3. 龙虎榜数据
    def get_lhb_detail(self, code: str, days: int = 30) -> pd.DataFrame

    # 4. 融资融券数据
    def get_margin_data(self, code: str, days: int = 30) -> pd.DataFrame

    # 5. 财务报表
    def get_financial_report(self, code: str, report_type: str) -> Dict[str, Any]

    # 6. 业绩预告
    def get_earnings_forecast(self, code: str) -> pd.DataFrame

    # 7. 股东变动
    def get_shareholder_change(self, code: str) -> pd.DataFrame

    # 8. 机构调研
    def get_institution_research(self, code: str) -> pd.DataFrame
```

### 2.2 增强版数据适配器

```python
# src/data/adapter/enhanced_adapter.py

class EnhancedDataAdapter(IntegratedDataAdapter):
    """
    增强版数据适配器

    在整合表基础上，实时获取AKShare特色数据
    """

    def __init__(self, akshare_collector, integrated_path=None):
        super().__init__(integrated_path)
        self.akshare = akshare_collector

    # ===== 资金面数据（SentimentAnalyst）=====

    def get_money_flow(self, code: str, days: int = 30) -> Dict[str, Any]:
        """获取个股资金流向"""

    def get_north_holding(self, code: str) -> Dict[str, Any]:
        """获取北向资金持股"""

    def get_lhb_data(self, code: str, days: int = 30) -> Dict[str, Any]:
        """获取龙虎榜数据"""

    def get_margin_info(self, code: str, days: int = 30) -> Dict[str, Any]:
        """获取融资融券数据"""

    # ===== 基本面数据（FundamentalAnalyst）=====

    def get_financial_summary(self, code: str) -> Dict[str, Any]:
        """获取财务摘要"""

    def get_earnings_forecast(self, code: str) -> Dict[str, Any]:
        """获取业绩预告"""

    def get_shareholder_info(self, code: str) -> Dict[str, Any]:
        """获取股东信息"""

    # ===== 综合数据 =====

    def get_enhanced_stock_info(self, code: str) -> Dict[str, Any]:
        """获取增强版股票信息（整合所有数据源）"""
```

---

## 三、详细实现方案

### 3.1 AkShareCollector 扩展

```python
# src/data/collectors/akshare.py 扩展内容

def get_individual_money_flow(self, code: str, days: int = 30) -> pd.DataFrame:
    """
    获取个股资金流向

    AKShare接口: stock_individual_fund_flow
    数据包含: 主力净流入、小单净流入、中单净流入、大单净流入
    """
    ak = self._get_akshare()
    code = self._normalize_code(code)

    def _fetch():
        df = ak.stock_individual_fund_flow(stock=code, market="sh" if code.startswith("6") else "sz")
        return df

    df = self._retry_request(_fetch)
    if df is not None and not df.empty:
        df = df.rename(columns={
            "日期": "date",
            "主力净流入-净额": "main_net_inflow",
            "主力净流入-净占比": "main_net_ratio",
            "小单净流入-净额": "small_net_inflow",
            "中单净流入-净额": "medium_net_inflow",
            "大单净流入-净额": "large_net_inflow",
        })
        df["date"] = pd.to_datetime(df["date"])
        return df.tail(days)
    return pd.DataFrame()


def get_north_holding_detail(self, code: str) -> Dict[str, Any]:
    """
    获取北向资金持股明细

    AKShare接口: stock_hsgt_hold_stock_em
    数据包含: 持股数量、持股占比、变动情况
    """
    ak = self._get_akshare()
    code = self._normalize_code(code)

    def _fetch():
        df = ak.stock_hsgt_hold_stock_em(market="北向")
        return df

    df = self._retry_request(_fetch)
    if df is not None and not df.empty:
        row = df[df["代码"] == code]
        if not row.empty:
            r = row.iloc[0]
            return {
                "code": code,
                "holding_shares": r.get("持股数量"),
                "holding_ratio": r.get("持股占比"),
                "change_shares": r.get("持股变化量"),
                "change_ratio": r.get("持股变化比例"),
                "holding_value": r.get("持股市值"),
            }
    return {}


def get_lhb_detail(self, code: str, days: int = 30) -> pd.DataFrame:
    """
    获取龙虎榜数据

    AKShare接口: stock_lhb_detail_em
    数据包含: 上榜日期、买入金额、卖出金额、营业部信息
    """
    ak = self._get_akshare()
    code = self._normalize_code(code)

    def _fetch():
        df = ak.stock_lhb_detail_em(symbol=code)
        return df

    df = self._retry_request(_fetch)
    if df is not None and not df.empty:
        # 处理龙虎榜数据
        df = df.rename(columns={
            "日期": "date",
            "买入金额": "buy_amount",
            "卖出金额": "sell_amount",
            "净买额": "net_buy",
        })
        df["date"] = pd.to_datetime(df["date"])
        return df.head(days)
    return pd.DataFrame()


def get_margin_data(self, code: str, days: int = 30) -> pd.DataFrame:
    """
    获取融资融券数据

    AKShare接口: stock_margin_detail_szse / stock_margin_detail_sse
    数据包含: 融资余额、融券余额、融资买入额
    """
    ak = self._get_akshare()
    code = self._normalize_code(code)

    try:
        if code.startswith("6"):
            df = ak.stock_margin_detail_sse(date=datetime.now().strftime("%Y%m%d"))
        else:
            df = ak.stock_margin_detail_szse(date=datetime.now().strftime("%Y%m%d"))

        if df is not None and not df.empty:
            row = df[df["代码"] == code]
            if not row.empty:
                r = row.iloc[0]
                return pd.DataFrame([{
                    "date": datetime.now(),
                    "margin_balance": r.get("融资余额"),
                    "short_balance": r.get("融券余额"),
                    "margin_buy": r.get("融资买入额"),
                }])
    except Exception as e:
        logger.warning(f"获取融资融券数据失败: {e}")
    return pd.DataFrame()


def get_financial_report(self, code: str, report_type: str = "balance") -> Dict[str, Any]:
    """
    获取财务报表

    Args:
        code: 股票代码
        report_type: 报表类型 (balance/income/cashflow)

    Returns:
        财务数据字典
    """
    ak = self._get_akshare()
    code = self._normalize_code(code)

    try:
        if report_type == "balance":
            df = ak.stock_balance_sheet_by_report_em(symbol=code)
        elif report_type == "income":
            df = ak.stock_profit_statement_by_report_em(symbol=code)
        elif report_type == "cashflow":
            df = ak.stock_cash_flow_statement_by_report_em(symbol=code)
        else:
            return {}

        if df is not None and not df.empty:
            # 返回最近一期报告
            return dict(zip(df.columns, df.iloc[0]))
    except Exception as e:
        logger.warning(f"获取财务报表失败: {e}")
    return {}


def get_earnings_forecast(self, code: str) -> pd.DataFrame:
    """
    获取业绩预告

    AKShare接口: stock_em_yjyg
    """
    ak = self._get_akshare()
    code = self._normalize_code(code)

    try:
        df = ak.stock_em_yjyg(symbol=code)
        return df if df is not None else pd.DataFrame()
    except Exception as e:
        logger.warning(f"获取业绩预告失败: {e}")
    return pd.DataFrame()
```

### 3.2 增强版数据适配器

```python
# src/data/adapter/enhanced_adapter.py
"""
增强版数据适配器

整合本地数据 + AKShare实时数据
"""

from typing import Any, Dict, List, Optional, Union
from datetime import datetime, timedelta
import pandas as pd

from src.data.adapter.integrated_adapter import IntegratedDataAdapter
from src.data.collectors.akshare import AkShareCollector
from src.utils.logger import get_logger

logger = get_logger(__name__)


class EnhancedDataAdapter(IntegratedDataAdapter):
    """
    增强版数据适配器

    在整合表基础上，实时获取AKShare特色数据
    """

    def __init__(
        self,
        akshare_collector: AkShareCollector = None,
        data_path: str = "./data/integrated/stock_daily_integrated.parquet"
    ):
        super().__init__(data_path)

        # 初始化AKShare采集器
        if akshare_collector:
            self.akshare = akshare_collector
        else:
            self.akshare = AkShareCollector()

        # 数据缓存
        self._cache = {}
        self._cache_time = {}
        self._cache_ttl = 300  # 缓存有效期5分钟

    def _get_cached(self, key: str):
        """获取缓存数据"""
        if key in self._cache:
            if datetime.now().timestamp() - self._cache_time.get(key, 0) < self._cache_ttl:
                return self._cache[key]
        return None

    def _set_cache(self, key: str, value):
        """设置缓存"""
        self._cache[key] = value
        self._cache_time[key] = datetime.now().timestamp()

    # ==================== 资金面数据 ====================

    def get_money_flow(
        self,
        code: str,
        days: int = 30,
        end_date: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        获取个股资金流向

        Args:
            code: 股票代码
            days: 天数
            end_date: 结束日期

        Returns:
            资金流向数据
        """
        cache_key = f"money_flow_{code}_{days}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        try:
            df = self.akshare.get_individual_money_flow(code, days)

            if df.empty:
                return {"success": False, "message": "未获取到资金流向数据"}

            latest = df.iloc[-1]

            result = {
                "success": True,
                "code": code,
                "date": latest.get("date"),
                "main_net_inflow": latest.get("main_net_inflow"),
                "main_net_ratio": latest.get("main_net_ratio"),
                "small_net_inflow": latest.get("small_net_inflow"),
                "medium_net_inflow": latest.get("medium_net_inflow"),
                "large_net_inflow": latest.get("large_net_inflow"),
                "trend": self._analyze_money_flow_trend(df),
                "history": df.to_dict("records")[-5:],  # 最近5天
            }

            self._set_cache(cache_key, result)
            return result

        except Exception as e:
            logger.error(f"获取资金流向失败: {e}")
            return {"success": False, "message": str(e)}

    def _analyze_money_flow_trend(self, df: pd.DataFrame) -> Dict[str, Any]:
        """分析资金流向趋势"""
        if df.empty or len(df) < 3:
            return {"status": "unknown", "description": "数据不足"}

        # 计算最近几天的主力资金净流入
        recent = df.tail(5)
        main_inflow = recent["main_net_inflow"].sum() if "main_net_inflow" in recent.columns else 0

        if main_inflow > 0:
            status = "inflow"
            description = "主力资金持续流入"
        elif main_inflow < 0:
            status = "outflow"
            description = "主力资金持续流出"
        else:
            status = "balanced"
            description = "资金流向平衡"

        return {"status": status, "description": description, "total_inflow": main_inflow}

    def get_north_holding(self, code: str) -> Dict[str, Any]:
        """
        获取北向资金持股

        Args:
            code: 股票代码

        Returns:
            北向持股数据
        """
        cache_key = f"north_holding_{code}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        try:
            result = self.akshare.get_north_holding_detail(code)

            if not result:
                return {"success": False, "message": "未获取到北向持股数据"}

            result["success"] = True
            self._set_cache(cache_key, result)
            return result

        except Exception as e:
            logger.error(f"获取北向持股失败: {e}")
            return {"success": False, "message": str(e)}

    def get_lhb_data(self, code: str, days: int = 30) -> Dict[str, Any]:
        """
        获取龙虎榜数据

        Args:
            code: 股票代码
            days: 天数

        Returns:
            龙虎榜数据
        """
        cache_key = f"lhb_{code}_{days}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        try:
            df = self.akshare.get_lhb_detail(code, days)

            if df.empty:
                return {"success": False, "message": "近期未上龙虎榜"}

            # 分析龙虎榜数据
            total_buy = df["buy_amount"].sum() if "buy_amount" in df.columns else 0
            total_sell = df["sell_amount"].sum() if "sell_amount" in df.columns else 0
            net_buy = total_buy - total_sell

            result = {
                "success": True,
                "code": code,
                "lhb_count": len(df),
                "total_buy": total_buy,
                "total_sell": total_sell,
                "net_buy": net_buy,
                "net_status": "净买入" if net_buy > 0 else "净卖出",
                "latest_lhb": df.iloc[0].to_dict() if not df.empty else None,
                "history": df.to_dict("records"),
            }

            self._set_cache(cache_key, result)
            return result

        except Exception as e:
            logger.error(f"获取龙虎榜失败: {e}")
            return {"success": False, "message": str(e)}

    def get_margin_info(self, code: str, days: int = 30) -> Dict[str, Any]:
        """
        获取融资融券数据

        Args:
            code: 股票代码
            days: 天数

        Returns:
            融资融券数据
        """
        cache_key = f"margin_{code}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        try:
            df = self.akshare.get_margin_data(code, days)

            if df.empty:
                return {"success": False, "message": "未获取到融资融券数据"}

            latest = df.iloc[0]

            result = {
                "success": True,
                "code": code,
                "margin_balance": latest.get("margin_balance"),
                "short_balance": latest.get("short_balance"),
                "margin_buy": latest.get("margin_buy"),
            }

            self._set_cache(cache_key, result)
            return result

        except Exception as e:
            logger.error(f"获取融资融券失败: {e}")
            return {"success": False, "message": str(e)}

    # ==================== 基本面数据 ====================

    def get_financial_summary(self, code: str) -> Dict[str, Any]:
        """
        获取财务摘要

        Args:
            code: 股票代码

        Returns:
            财务摘要
        """
        cache_key = f"financial_{code}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        try:
            # 获取三类报表的关键指标
            balance = self.akshare.get_financial_report(code, "balance")
            income = self.akshare.get_financial_report(code, "income")

            result = {
                "success": True,
                "code": code,
                "total_assets": balance.get("总资产"),
                "total_liab": balance.get("总负债"),
                "net_assets": balance.get("净资产"),
                "revenue": income.get("营业收入"),
                "net_profit": income.get("净利润"),
                "gross_profit": income.get("营业成本"),
            }

            self._set_cache(cache_key, result)
            return result

        except Exception as e:
            logger.error(f"获取财务摘要失败: {e}")
            return {"success": False, "message": str(e)}

    def get_earnings_forecast(self, code: str) -> Dict[str, Any]:
        """
        获取业绩预告

        Args:
            code: 股票代码

        Returns:
            业绩预告
        """
        cache_key = f"earnings_{code}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        try:
            df = self.akshare.get_earnings_forecast(code)

            if df.empty:
                return {"success": False, "message": "无业绩预告"}

            latest = df.iloc[0]

            result = {
                "success": True,
                "code": code,
                "report_date": latest.get("报告日期"),
                "forecast_type": latest.get("预告类型"),
                "forecast_change": latest.get("业绩变动幅度"),
            }

            self._set_cache(cache_key, result)
            return result

        except Exception as e:
            logger.error(f"获取业绩预告失败: {e}")
            return {"success": False, "message": str(e)}

    # ==================== 综合数据 ====================

    def get_enhanced_stock_info(self, code: str) -> Dict[str, Any]:
        """
        获取增强版股票信息

        整合所有数据源，提供给分析师团队

        Args:
            code: 股票代码

        Returns:
            增强版股票信息
        """
        result = {
            "code": code,
            "basic": {},
            "fundamental": {},
            "money_flow": {},
            "north_holding": {},
            "lhb": {},
            "margin": {},
        }

        # 基本信息（从整合表）
        result["basic"] = self.get_stock_info(code)

        # 基本面数据
        fund_data = self.get_fundamental_data(code)
        if fund_data.get("success"):
            result["fundamental"] = fund_data

        # 资金流向
        money_flow = self.get_money_flow(code, days=10)
        if money_flow.get("success"):
            result["money_flow"] = money_flow

        # 北向持股
        north = self.get_north_holding(code)
        if north.get("success"):
            result["north_holding"] = north

        # 龙虎榜
        lhb = self.get_lhb_data(code, days=30)
        if lhb.get("success"):
            result["lhb"] = lhb

        # 融资融券
        margin = self.get_margin_info(code)
        if margin.get("success"):
            result["margin"] = margin

        return result

    def get_data_for_sentiment_analyst(
        self,
        code: str,
        days: int = 30
    ) -> Dict[str, Any]:
        """
        为情绪分析师获取数据

        Args:
            code: 股票代码
            days: 天数

        Returns:
            情绪分析所需数据
        """
        # 量价数据（从整合表）
        daily_data = self.get_stock_daily(code)

        # 资金流向
        money_flow = self.get_money_flow(code, days)

        # 北向持股
        north = self.get_north_holding(code)

        # 龙虎榜
        lhb = self.get_lhb_data(code, days)

        # 融资融券
        margin = self.get_margin_info(code, days)

        return {
            "code": code,
            "daily_data": daily_data,
            "money_flow": money_flow,
            "north_holding": north,
            "lhb": lhb,
            "margin": margin,
        }
```

---

## 四、分析师工具更新

### 4.1 更新 analyst_tools.py

```python
# src/agents/utils/analyst_tools.py 新增函数

def get_enhanced_money_flow(
    adapter,  # EnhancedDataAdapter
    code: str,
    days: int = 30
) -> Dict[str, Any]:
    """
    获取增强版资金流向数据

    包含：主力资金、北向资金、龙虎榜、融资融券
    """
    if not hasattr(adapter, 'get_money_flow'):
        return {"success": False, "message": "适配器不支持资金流向数据"}

    return adapter.get_money_flow(code, days)


def get_north_holding_data(
    adapter,
    code: str
) -> Dict[str, Any]:
    """获取北向资金持股数据"""
    if not hasattr(adapter, 'get_north_holding'):
        return {"success": False, "message": "适配器不支持北向持股数据"}

    return adapter.get_north_holding(code)


def get_lhb_data(
    adapter,
    code: str,
    days: int = 30
) -> Dict[str, Any]:
    """获取龙虎榜数据"""
    if not hasattr(adapter, 'get_lhb_data'):
        return {"success": False, "message": "适配器不支持龙虎榜数据"}

    return adapter.get_lhb_data(code, days)


def get_financial_summary(
    adapter,
    code: str
) -> Dict[str, Any]:
    """获取财务摘要"""
    if not hasattr(adapter, 'get_financial_summary'):
        return {"success": False, "message": "适配器不支持财务数据"}

    return adapter.get_financial_summary(code)
```

---

## 五、使用示例

### 5.1 初始化

```python
from src.data.collectors.akshare import AkShareCollector
from src.data.adapter.enhanced_adapter import EnhancedDataAdapter
from src.agents.analysts import AnalystTeam
from src.llm import create_llm_client

# 1. 创建AKShare采集器
akshare = AkShareCollector()

# 2. 创建增强版适配器
adapter = EnhancedDataAdapter(akshare)

# 3. 创建分析师团队
llm = create_llm_client()
team = AnalystTeam(llm, adapter)

# 4. 执行分析
results = team.analyze("000001")
```

### 5.2 单独获取增强数据

```python
# 资金流向
money_flow = adapter.get_money_flow("000001")
print(f"主力净流入: {money_flow.get('main_net_inflow')}")

# 北向持股
north = adapter.get_north_holding("000001")
print(f"北向持股比例: {north.get('holding_ratio')}%")

# 龙虎榜
lhb = adapter.get_lhb_data("000001")
print(f"近期上榜次数: {lhb.get('lhb_count')}")

# 综合数据
enhanced = adapter.get_enhanced_stock_info("000001")
```

---

## 六、数据接口对照表

| 分析师 | 数据需求 | AKShare接口 | 状态 |
|--------|---------|-------------|------|
| TechnicalAnalyst | 日K数据 | `stock_zh_a_hist` | ✅ 已有 |
| FundamentalAnalyst | PE/PB | `stock_individual_info_em` | ✅ 已有 |
| FundamentalAnalyst | 财务报表 | `stock_balance_sheet_by_report_em` | 🆕 新增 |
| FundamentalAnalyst | 业绩预告 | `stock_em_yjyg` | 🆕 新增 |
| NewsAnalyst | 新闻 | 需要外部搜索工具 | ⚠️ 外部 |
| SentimentAnalyst | 资金流向 | `stock_individual_fund_flow` | 🆕 新增 |
| SentimentAnalyst | 北向持股 | `stock_hsgt_hold_stock_em` | 🆕 新增 |
| SentimentAnalyst | 龙虎榜 | `stock_lhb_detail_em` | 🆕 新增 |
| SentimentAnalyst | 融资融券 | `stock_margin_detail_*` | 🆕 新增 |

---

## 七、实施步骤

### Phase 1: 扩展 AkShareCollector
1. 新增 `get_individual_money_flow()`
2. 新增 `get_north_holding_detail()`
3. 新增 `get_lhb_detail()`
4. 新增 `get_margin_data()`
5. 新增 `get_financial_report()`

### Phase 2: 创建 EnhancedDataAdapter
1. 继承 `IntegratedDataAdapter`
2. 整合 AKShare 实时数据
3. 实现缓存机制
4. 提供分析师专用接口

### Phase 3: 更新分析师工具
1. 更新 `analyst_tools.py`
2. 更新 `SentimentAnalyst` 使用新数据
3. 更新 `FundamentalAnalyst` 使用财务数据

### Phase 4: 测试验证
1. 单元测试各数据接口
2. 集成测试分析师团队
3. 性能测试（缓存有效性）

---

**文档版本**: v1.0
**最后更新**: 2026-03-24

---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
