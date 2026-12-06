# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""
选股筛选工具

根据策略或条件筛选股票
"""

from typing import Dict, Any, Optional, List
from datetime import datetime
import pandas as pd

from src.conversation.tools.base import BaseTool, ToolResult
from src.analysis.strategies.base import BaseStrategy
from src.analysis.strategies.value_strategy import ValueStrategy, LowPEStrategy, LowPBStrategy
from src.analysis.strategies.trend_strategy import TrendStrategy, MAStrategy, MACDStrategy
from src.analysis.strategies.growth_strategy import GrowthStrategy
from src.analysis.strategies.screener import StockScreener, CombinedStrategy
from src.utils.logger import get_logger

logger = get_logger(__name__)


class ScreenStocksTool(BaseTool):
    """
    选股筛选工具

    支持多种选股策略：
    - 价值策略：低PE、低PB、高股息
    - 趋势策略：均线多头、MACD金叉
    - 综合策略：多维度综合评分
    """

    # 策略映射
    STRATEGY_MAP = {
        "value": ("价值策略", ValueStrategy),
        "low_pe": ("低PE策略", LowPEStrategy),
        "low_pb": ("低PB策略", LowPBStrategy),
        "trend": ("趋势策略", TrendStrategy),
        "ma": ("均线策略", MAStrategy),
        "macd": ("MACD策略", MACDStrategy),
        "growth": ("成长策略", GrowthStrategy),
        "combined": ("综合策略", CombinedStrategy),
    }

    # 需要历史日K序列才能算指标的策略（其余策略走单日截面的轻路径）
    # combined（综合策略）内部含趋势评分，同样需要 MA/MACD 列，否则该维度静默失效
    HISTORY_STRATEGIES = {"trend", "ma", "macd", "combined"}

    def __init__(self, adapter: Any, llm_client=None):
        """
        初始化工具

        Args:
            adapter: 数据适配器
            llm_client: LLM客户端（用于板块筛选）
        """
        self.adapter = adapter
        self.screener = StockScreener(adapter)
        self.llm = llm_client

    @property
    def name(self) -> str:
        return "screen_stocks"

    @property
    def description(self) -> str:
        return """根据策略或条件筛选股票。
支持策略：
- value: 价值策略（低PE、低PB）
- trend: 趋势策略（均线多头、MACD金叉）
- combined: 综合策略（多维度评分）

也可以指定自定义筛选条件如PE范围、PB范围等。"""

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "strategy": {
                    "type": "string",
                    "enum": list(self.STRATEGY_MAP.keys()),
                    "default": "combined",
                    "description": "选股策略类型"
                },
                "sector": {
                    "type": "string",
                    "description": "板块名称，如银行、电力、医药、白酒等"
                },
                "pe_max": {
                    "type": "number",
                    "description": "PE上限"
                },
                "pb_max": {
                    "type": "number",
                    "description": "PB上限"
                },
                "top_n": {
                    "type": "integer",
                    "default": 10,
                    "description": "返回股票数量"
                }
            }
        }

    @property
    def triggers(self) -> list:
        return ["选股", "筛选", "找股票", "低估值", "强势股", "帮我找", "推荐股票", "哪些股票"]

    def execute(
        self,
        strategy: str = "combined",
        sector: Optional[str] = None,
        pe_max: Optional[float] = None,
        pb_max: Optional[float] = None,
        top_n: int = 10
    ) -> ToolResult:
        """
        执行选股筛选

        Args:
            strategy: 策略类型
            sector: 板块名称（如银行、电力等）
            pe_max: PE上限
            pb_max: PB上限
            top_n: 返回数量

        Returns:
            筛选结果
        """
        try:
            logger.info(f"开始选股筛选: 策略={strategy}, 板块={sector}, PE<={pe_max}, PB<={pb_max}")

            # 获取市场数据
            market_data = self._get_market_data()
            if market_data.empty:
                return ToolResult(success=False, message="无法获取市场数据")

            # 如果指定了板块，先把股票池收敛到该板块。
            # 必须在策略筛选之前做：否则策略可能从全市场选出前 N 只，
            # 其中一只银行股都没有，再过滤板块就必然为空。
            sector_applied = False
            if sector:
                restricted = self._filter_by_sector(market_data, sector)
                if restricted.empty:
                    return ToolResult(
                        success=True,
                        display_text=f"未找到【{sector}板块】的股票，请检查板块名称。"
                    )
                market_data = restricted
                sector_applied = True
                logger.info(f"股票池已收敛到【{sector}】: {len(market_data)} 只")

            # 趋势类策略需要每股历史序列算 MA/MACD，单日截面算不出来，
            # 因此在筛选前补挂技术指标（重路径）。
            if strategy in self.HISTORY_STRATEGIES:
                market_data = self._attach_technical_indicators(market_data)
                if market_data.empty:
                    return ToolResult(
                        success=False,
                        message="无法获取足够的历史行情用于计算技术指标（趋势策略需要日K序列）",
                    )

            # 创建策略实例
            strategy_instance = self._create_strategy(strategy, pe_max, pb_max)

            # 执行筛选
            result = self.screener.screen(strategy_instance, market_data)

            if result.empty:
                hint = "建议放宽筛选条件。" if not sector else f"建议放宽【{sector}板块】内的筛选条件。"
                return ToolResult(
                    success=True,
                    display_text=f"未找到符合条件的股票，{hint}"
                )

            # 兜底：板块未在股票池阶段生效时，再对结果集过滤一次
            if sector and not sector_applied:
                result = self._filter_by_sector(result, sector)
                if result.empty:
                    return ToolResult(
                        success=True,
                        display_text=f"在【{sector}板块】中未找到符合条件的股票。"
                    )

            # 格式化输出
            result = result.head(top_n)
            display_text = self._format_result(result, strategy, sector)

            # 上下文更新
            stocks_list = self._extract_stocks_list(result)
            context_update = {
                "screen_result": {
                    "strategy": strategy,
                    "sector": sector,
                    "conditions": {"pe_max": pe_max, "pb_max": pb_max},
                    "stocks": stocks_list,
                    "timestamp": datetime.now().isoformat()
                }
            }

            return ToolResult(
                success=True,
                data=result,
                display_text=display_text,
                context_update=context_update
            )

        except Exception as e:
            logger.error(f"选股失败: {e}")
            return ToolResult(success=False, message=f"选股过程中出错: {str(e)}")

    def _get_market_data(self) -> pd.DataFrame:
        """
        获取市场数据

        注意：UnifiedDataSource 与 DuckDBWarehouseAdapter 的签名是
        get_market_daily(target_date=None)，不是 date=。早期版本传 date= 会抛
        TypeError 并被吞掉，导致选股功能静默返回空结果。
        """
        try:
            latest_date = self.adapter.get_latest_trading_date()
            try:
                return self.adapter.get_market_daily(target_date=latest_date)
            except TypeError:
                # 兼容自定义 adapter 的旧签名
                return self.adapter.get_market_daily(latest_date)
        except Exception as e:
            logger.error(f"获取市场数据失败: {e}")
            return pd.DataFrame()

    def _create_strategy(
        self,
        strategy: str,
        pe_max: Optional[float],
        pb_max: Optional[float]
    ) -> BaseStrategy:
        """创建策略实例"""
        strategy_name, strategy_class = self.STRATEGY_MAP.get(
            strategy, ("综合策略", CombinedStrategy)
        )

        # 根据策略类型和条件创建实例
        if strategy == "value" and (pe_max or pb_max):
            return ValueStrategy(
                pe_max=pe_max or 20,
                pb_max=pb_max or 2.0
            )
        elif strategy == "low_pe" and pe_max:
            return LowPEStrategy(pe_max=pe_max)
        elif strategy == "low_pb" and pb_max:
            return LowPBStrategy(pb_max=pb_max)
        else:
            return strategy_class()

    def _format_result(self, result: "pd.DataFrame", strategy: str, sector: str = None) -> str:
        """格式化筛选结果"""
        lines = []

        strategy_name = self.STRATEGY_MAP.get(strategy, ("综合策略",))[0]

        if sector:
            lines.append(f"[SCREEN] {sector}板块 {strategy_name}筛选结果")
        else:
            lines.append(f"[SCREEN] {strategy_name}筛选结果")
        lines.append("=" * 60)
        lines.append(f"共筛选出 {len(result)} 只股票\n")

        for i, (idx, row) in enumerate(result.iterrows(), 1):
            name = row.get("name", "")
            code = row.get("code", idx)
            score = row.get("strategy_score", row.get("combined_score", 0))

            # 基本信息
            close = row.get("close", 0)
            pe = row.get("pe", "N/A")
            pb = row.get("pb", "N/A")
            pct_change = row.get("pct_change", 0)

            # 格式化输出
            pe_str = f"{pe:.1f}" if isinstance(pe, (int, float)) else str(pe)
            pb_str = f"{pb:.2f}" if isinstance(pb, (int, float)) else str(pb)

            lines.append(f"{i}. {name}({code})")
            # pct_change 本身已是百分数（20.02 表示 +20.02%），不要再乘 100
            lines.append(f"   价格: {close:.2f}元 | 涨跌: {pct_change:+.2f}%")
            lines.append(f"   PE: {pe_str} | PB: {pb_str}")
            if score:
                lines.append(f"   评分: {score:.1f}分")
            lines.append("")

        lines.append("-" * 60)
        lines.append("提示: 输入序号可查看详细分析，如 '详细分析第1只'")

        return "\n".join(lines)

    def _extract_stocks_list(self, result: "pd.DataFrame") -> List[Dict]:
        """提取股票列表"""
        stocks = []
        for idx, row in result.iterrows():
            stocks.append({
                "code": row.get("code", idx),
                "name": row.get("name", ""),
                "score": row.get("strategy_score", row.get("combined_score", 0))
            })
        return stocks

    # 本地板块映射（作为LLM失败的备用方案）
    SECTOR_STOCKS = {
        "银行": ["平安银行", "招商银行", "兴业银行", "浦发银行", "民生银行", "工商银行",
                 "建设银行", "农业银行", "中国银行", "交通银行", "华夏银行", "北京银行",
                 "南京银行", "宁波银行", "中信银行", "光大银行", "浦发银行", "贵阳银行"],
        "电力": ["长江电力", "华能国际", "国电电力", "大唐发电", "华电国际", "浙能电力",
                 "申能股份", "粤电力A", "广州发展", "川投能源", "国投电力", "桂冠电力",
                 "湖北能源", "甘肃能源", "内蒙华电", "京能电力", "建投能源"],
        "医药": ["恒瑞医药", "云南白药", "片仔癀", "药明康德", "康美药业", "复星医药",
                 "华东医药", "同仁堂", "白云山", "华北制药", "天士力", "以岭药业"],
        "白酒": ["贵州茅台", "五粮液", "泸州老窖", "洋河股份", "山西汾酒", "古井贡酒",
                 "今世缘", "迎驾贡酒", "口子窖", "水井坊", "舍得酒业", "酒鬼酒"],
        "新能源": ["宁德时代", "比亚迪", "隆基绿能", "通威股份", "阳光电源", "天合光能",
                   "晶澳科技", "晶科能源", "锦浪科技", "固德威", "德业股份", "禾迈股份"],
        "半导体": ["中芯国际", "北方华创", "韦尔股份", "兆易创新", "紫光国微", "澜起科技",
                   "寒武纪", "海光信息", "龙芯中科", "复旦微电", "中微公司", "拓荆科技"],
        "地产": ["万科A", "保利发展", "招商蛇口", "金地集团", "新城控股", "龙湖集团",
                 "华润置地", "中国海外发展", "碧桂园", "融创中国"],
        "保险": ["中国平安", "中国人寿", "中国太保", "新华保险", "中国人保", "中国太平"],
        "证券": ["中信证券", "海通证券", "国泰君安", "华泰证券", "招商证券", "东方证券",
                 "广发证券", "中金公司", "中国银河", "申万宏源", "光大证券", "兴业证券"],
        "汽车": ["比亚迪", "长城汽车", "上汽集团", "广汽集团", "长安汽车", "吉利汽车",
                 "理想汽车", "蔚来", "小鹏汽车", "赛力斯", "江淮汽车", "一汽解放"],
        "煤炭": ["中国神华", "陕西煤业", "兖矿能源", "中煤能源", "潞安环能", "山西焦煤",
                 "淮北矿业", "平煤股份", "冀中能源", "兰花科创"],
        "石油": ["中国石油", "中国石化", "中海油", "荣盛石化", "恒力石化", "东方盛虹"],
        "钢铁": ["宝钢股份", "河钢股份", "鞍钢股份", "马钢股份", "太钢不锈", "华菱钢铁",
                 "首钢股份", "山东钢铁", "包钢股份", "新钢股份"],
        "有色": ["紫金矿业", "中国铝业", "江西铜业", "铜陵有色", "云南铜业", "洛阳钼业",
                 "华友钴业", "天齐锂业", "赣锋锂业", "北方稀土", "盛和资源"],
    }

    def _attach_technical_indicators(
        self, market_data: pd.DataFrame, days: int = 250
    ) -> pd.DataFrame:
        """
        给单日截面补挂技术指标列（MA5/MA10/MA20/MA60/DIF/DEA/MACD/KDJ/RSI/BOLL）

        做法：
        1. 取市场数据中所有股票近 N 个自然日的日K长表
        2. 按 code 分组算指标，只保留每只股票最后一行
        3. 把指标列 merge 回截面（截面的 close/pe/pb 等保持权威，不被历史行覆盖）

        Args:
            market_data: 单日截面（需含 code 列）
            days: 回溯自然日数

        Returns:
            附挂技术指标的截面；历史数据不足时返回原截面
        """
        if market_data.empty or "code" not in market_data.columns:
            return market_data

        codes = market_data["code"].astype(str).str.zfill(6).unique().tolist()

        try:
            history = self.adapter.get_market_history(days=days, codes=codes)
        except Exception as e:
            logger.warning(f"获取历史行情失败，趋势策略将无法计算指标: {e}")
            return market_data.iloc[0:0]

        if history is None or history.empty:
            logger.warning("历史行情为空，趋势策略将无法计算指标")
            return market_data.iloc[0:0]

        # 按股票分组计算指标 → 每股最后一行
        from src.analysis.indicators import TechnicalIndicators

        frames = []
        for code, group in history.groupby("code", sort=False):
            if len(group) < 20:      # 少于 20 根 K 线算不出 MA20，直接跳过
                continue
            g = group.sort_values("date").copy()
            g = TechnicalIndicators.add_all_indicators(g)
            frames.append(g.iloc[[-1]])

        if not frames:
            logger.warning("没有股票具备足够历史数据（需 ≥20 个交易日）")
            return market_data.iloc[0:0]

        indicator_df = pd.concat(frames, ignore_index=True)

        # 只取指标列，避免覆盖截面里的 close/volume 等权威字段
        base_cols = {"code", "date", "open", "high", "low", "close",
                     "volume", "amount", "pct_change", "turnover"}
        indicator_cols = [c for c in indicator_df.columns if c not in base_cols]
        indicator_df = indicator_df[["code"] + indicator_cols]
        indicator_df["code"] = indicator_df["code"].astype(str).str.zfill(6)

        merged = market_data.copy()
        merged["code"] = merged["code"].astype(str).str.zfill(6)
        # 用 left 而不是 inner：历史不足的股票（次新股/长期停牌）只是算不出指标，
        # 不该被从股票池里删掉 —— 综合策略的价值/涨跌维度不依赖指标。
        merged = merged.merge(indicator_df, on="code", how="left")

        total = len(market_data)
        attached = int(merged["MA20"].notna().sum()) if "MA20" in merged.columns else 0
        dropped = total - attached

        logger.info(
            f"已为 {attached}/{total} 只股票附挂技术指标（回溯 {days} 自然日）"
        )
        if total and dropped / total > 0.10:
            logger.warning(
                f"{dropped} 只股票历史数据不足，技术指标为空"
                f"（{dropped / total:.1%}），趋势类策略会将其剔除"
            )
        return merged

    def _filter_by_sector(self, result: "pd.DataFrame", sector: str) -> "pd.DataFrame":
        """
        按板块过滤，三级降级：

        1. dim_stock.industry（申万一级行业，覆盖全市场 ~94%）
        2. 本地硬编码映射（14 个板块，作为行业字段缺失时的兜底）
        3. LLM 语义判断（仅在前两级都无结果时使用）

        Args:
            result: 筛选结果DataFrame
            sector: 板块名称

        Returns:
            过滤后的DataFrame
        """
        if result.empty or not sector:
            return result

        # 1. 优先使用行业字段（需 dim_stock.industry 已回补）
        industry_result = self._filter_by_industry(result, sector)
        if not industry_result.empty:
            return industry_result

        # 2. 本地映射兜底
        local_result = self._filter_by_local_mapping(result, sector)
        if not local_result.empty:
            return local_result

        # 3. LLM 兜底
        if self.llm:
            try:
                return self._filter_by_llm(result, sector)
            except Exception as e:
                logger.error(f"LLM板块筛选失败: {e}")

        # 都失败时返回空结果（而不是未过滤的结果）
        logger.warning(f"板块筛选失败，未找到【{sector}板块】的股票")
        return result.iloc[0:0]

    # 板块名的常见别名 → 申万一级行业名称
    SECTOR_ALIASES = {
        "银行": "银行",
        "券商": "非银金融",
        "证券": "非银金融",
        "保险": "非银金融",
        "非银": "非银金融",
        "金融": "非银金融",
        "白酒": "食品饮料",
        "食品": "食品饮料",
        "饮料": "食品饮料",
        "医药": "医药生物",
        "医疗": "医药生物",
        "生物医药": "医药生物",
        "半导体": "电子",
        "芯片": "电子",
        "消费电子": "电子",
        "新能源": "电力设备",
        "光伏": "电力设备",
        "锂电池": "电力设备",
        "风电": "电力设备",
        "储能": "电力设备",
        "电力": "公用事业",
        "公用": "公用事业",
        "燃气": "公用事业",
        "地产": "房地产",
        "房地产": "房地产",
        "建筑": "建筑装饰",
        "建材": "建筑材料",
        "水泥": "建筑材料",
        "煤炭": "煤炭",
        "石油": "石油石化",
        "石化": "石油石化",
        "化工": "基础化工",
        "有色": "有色金属",
        "钢铁": "钢铁",
        "汽车": "汽车",
        "家电": "家用电器",
        "计算机": "计算机",
        "软件": "计算机",
        "通信": "通信",
        "传媒": "传媒",
        "游戏": "传媒",
        "军工": "国防军工",
        "国防": "国防军工",
        "机械": "机械设备",
        "设备": "机械设备",
        "农业": "农林牧渔",
        "养殖": "农林牧渔",
        "交运": "交通运输",
        "交通运输": "交通运输",
        "物流": "交通运输",
        "纺织": "纺织服饰",
        "服装": "纺织服饰",
        "零售": "商贸零售",
        "商贸": "商贸零售",
        "社服": "社会服务",
        "旅游": "社会服务",
        "环保": "环保",
        "美容": "美容护理",
        "轻工": "轻工制造",
    }

    def _query_industry_map(self, codes: List[str]) -> Optional["pd.DataFrame"]:
        """
        回查股票所属行业

        兼容三种 adapter 形态：UnifiedDataSource / DuckDBWarehouseAdapter / DuckDBClient
        """
        if not codes:
            return None

        sql = (
            "SELECT code, industry FROM dim_stock WHERE code IN ("
            + ",".join("?" * len(codes))
            + ")"
        )

        candidates = [
            getattr(self.adapter, "query_df", None),
            getattr(getattr(self.adapter, "duckdb", None), "query_df", None),
            getattr(getattr(getattr(self.adapter, "duckdb", None), "client", None), "query_df", None),
            getattr(getattr(self.adapter, "client", None), "query_df", None),
        ]

        for fn in candidates:
            if callable(fn):
                try:
                    return fn(sql, codes)
                except Exception as e:
                    logger.debug(f"行业回查失败({type(fn).__name__}): {e}")
                    continue

        logger.debug("当前 adapter 不支持直接查询，无法回查行业字段")
        return None

    def _filter_by_industry(self, result: "pd.DataFrame", sector: str) -> "pd.DataFrame":
        """
        使用 dim_stock.industry（申万一级行业）过滤

        若结果集没有 industry 列，则回查一次数据库补齐。
        """
        if "industry" not in result.columns and "code" in result.columns:
            try:
                codes = result["code"].astype(str).str.zfill(6).tolist()
                df = self._query_industry_map(codes)
                if df is not None and not df.empty:
                    df = df.copy()
                    df["code"] = df["code"].astype(str).str.zfill(6)
                    result = result.copy()
                    result["code"] = result["code"].astype(str).str.zfill(6)
                    result = result.merge(df, on="code", how="left")
            except Exception as e:
                logger.debug(f"行业字段回查失败: {e}")

        if "industry" not in result.columns:
            return result.iloc[0:0]

        target = self.SECTOR_ALIASES.get(sector, sector)

        # 先精确匹配，再模糊包含（支持"机械设备"匹配"机械"这类输入）
        # regex=False：板块名来自用户/LLM，含 ( [ * 等字符时按正则解析会抛 re.error
        filtered = result[result["industry"] == target]
        if filtered.empty:
            filtered = result[
                result["industry"].notna()
                & result["industry"].astype(str).str.contains(sector, na=False, regex=False)
            ]

        if not filtered.empty:
            logger.info(
                f"行业字段筛选: {sector}(→{target}) -> 从 {len(result)} 只中筛出 {len(filtered)} 只"
            )
        return filtered

    def _filter_by_local_mapping(self, result: "pd.DataFrame", sector: str) -> "pd.DataFrame":
        """使用本地映射过滤板块股票"""
        if sector not in self.SECTOR_STOCKS:
            return result.iloc[0:0]  # 返回空DataFrame

        sector_names = self.SECTOR_STOCKS[sector]
        filtered = result[result["name"].isin(sector_names)]

        if not filtered.empty:
            logger.info(f"本地映射板块筛选: {sector} -> 从 {len(result)} 只中筛选出 {len(filtered)} 只")

        return filtered

    def _filter_by_llm(self, result: "pd.DataFrame", sector: str) -> "pd.DataFrame":
        """使用LLM过滤板块股票"""
        # 获取更多候选股票（扩大到100只，避免遗漏）
        candidate_count = min(len(result), 100)
        candidates = result.head(candidate_count)

        # 构建股票列表
        stocks_info = []
        for _, row in candidates.iterrows():
            name = row.get("name", "")
            code = row.get("code", "")
            stocks_info.append(f"{name}({code})")

        # 调用LLM识别板块
        prompt = f"""请从以下股票中筛选出属于【{sector}板块】的股票。

股票列表：
{chr(10).join(stocks_info)}

要求：
1. 只输出属于该板块的股票名称（不含代码）
2. 每行一个股票名称
3. 不要输出任何解释或其他内容
4. 如果没有匹配的股票，输出"无"
"""

        response = self.llm.chat(prompt)
        logger.debug(f"LLM板块筛选响应: {response}")

        # 解析LLM响应
        sector_stocks = []
        for line in response.strip().split('\n'):
            line = line.strip()
            if line and line != "无":
                sector_stocks.append(line)

        if not sector_stocks or sector_stocks == ["无"]:
            logger.info(f"LLM未找到属于【{sector}板块】的股票")
            return result.iloc[0:0]

        # 过滤DataFrame
        filtered = candidates[candidates["name"].isin(sector_stocks)]
        logger.info(f"LLM板块筛选: {sector} -> 从 {len(candidates)} 只中筛选出 {len(filtered)} 只")

        return filtered