# free signals: https://194-242-56-10.sslip.io/m/gh
"""
AKShare 估值 / 财务 / 行业 采集器

填补数据仓库中三个历史缺口（均为免费数据源，无需 Tushare）：

1. 估值时间序列  —— 百度股市通（PE-TTM / PB），日粒度，可回溯 3 年
2. 财务指标      —— 新浪财经财务指标（ROE / 净利率 / 增长率 / 负债率等）
3. 行业分类      —— 申万一级行业（31 个行业 → 全市场成分股映射）

设计说明：
- 全部继承 BaseCollector，复用其限流 / 指数退避 / 文件缓存能力
- 每个方法返回**已标准化列名**的 DataFrame，调用方无需关心上游字段名
- 上游接口是爬虫封装，字段名和可用性会变（如 `stock_a_indicator_lg` 已在
  akshare 1.18.x 中移除）。因此调用方必须容忍异常并保留降级路径。
"""

from datetime import date, datetime
from typing import Dict, List, Optional

import pandas as pd

from src.data.collectors.base import BaseCollector
from src.utils.logger import get_logger

logger = get_logger(__name__)

# 百度估值的可用指标 → 标准列名
VALUATION_INDICATORS = {
    "市盈率(TTM)": "pe",
    "市净率": "pb",
}

# 财务指标原始列名 → 标准列名
FINANCIAL_COLUMN_MAP = {
    "日期": "report_date",
    "净资产收益率(%)": "roe",
    "加权净资产收益率(%)": "roe_weighted",
    "销售净利率(%)": "net_margin",
    "销售毛利率(%)": "gross_margin",
    "摊薄每股收益(元)": "eps",
    "每股净资产_调整后(元)": "bps",
    "主营业务收入增长率(%)": "revenue_growth",
    "净利润增长率(%)": "profit_growth",
    "资产负债率(%)": "debt_ratio",
    "流动比率": "current_ratio",
    "总资产增长率(%)": "asset_growth",
    "净资产增长率(%)": "equity_growth",
    "每股经营性现金流(元)": "ocf_per_share",
}


class AkShareValuationCollector(BaseCollector):
    """估值 / 财务 / 行业 数据采集器（AKShare 免费源）"""

    def __init__(
        self,
        max_retries: int = 3,
        base_delay: float = 1.0,
        request_interval: tuple = (0.2, 0.6),
        cache_dir: Optional[str] = None,
        cache_ttl_hours: float = 12.0,
    ):
        super().__init__(
            max_retries=max_retries,
            base_delay=base_delay,
            request_interval=request_interval,
            cache_dir=cache_dir,
            cache_ttl_hours=cache_ttl_hours,
        )

    # ------------------------------------------------------------------
    # 1. 估值时间序列
    # ------------------------------------------------------------------

    def get_valuation_history(
        self,
        code: str,
        period: str = "近三年",
        start_date: Optional[date] = None,
    ) -> pd.DataFrame:
        """
        获取个股 PE(TTM) / PB 历史序列

        Args:
            code: 6 位股票代码
            period: 百度支持的周期 —— 近一年 / 近三年 / 近五年 / 全部
                    注意：实测「近五年」和「全部」会被降采样（行数反而更少），
                    需要日粒度时请用「近一年」或「近三年」
            start_date: 起始日期过滤（仅保留 >= 该日期的记录）

        Returns:
            DataFrame[code, trade_date, pe, pb, source]，按日期升序
        """
        import akshare as ak

        code = str(code).zfill(6)
        frames = {}

        for indicator, col in VALUATION_INDICATORS.items():
            try:
                df = self._retry_with_backoff(
                    ak.stock_zh_valuation_baidu,
                    symbol=code,
                    indicator=indicator,
                    period=period,
                )
                if df is None or df.empty:
                    logger.debug(f"{code} {indicator} 返回空")
                    continue
                df = df.rename(columns={"date": "trade_date", "value": col})
                df = df[["trade_date", col]]
                df["trade_date"] = pd.to_datetime(df["trade_date"], errors="coerce")
                df[col] = pd.to_numeric(df[col], errors="coerce")
                frames[col] = df.dropna(subset=["trade_date"])
            except Exception as e:
                logger.debug(f"{code} 拉取 {indicator} 失败: {type(e).__name__}: {e}")

        if not frames:
            return pd.DataFrame()

        # 以 PE 与 PB 日期的并集为准，外连接后再排序
        merged = None
        for col, df in frames.items():
            merged = df if merged is None else merged.merge(
                df, on="trade_date", how="outer"
            )

        merged = merged.sort_values("trade_date").reset_index(drop=True)
        merged["code"] = code
        merged["source"] = "baidu_ttm"

        if start_date is not None:
            merged = merged[merged["trade_date"] >= pd.Timestamp(start_date)]

        return merged[["code", "trade_date", "pe", "pb", "source"]]

    # ------------------------------------------------------------------
    # 2. 财务指标
    # ------------------------------------------------------------------

    def get_financial_indicators(
        self,
        code: str,
        start_year: str = "2023",
    ) -> pd.DataFrame:
        """
        获取个股财务指标（季度粒度）

        Args:
            code: 6 位股票代码
            start_year: 起始年份，如 "2023"

        Returns:
            DataFrame[code, report_date, roe, roe_weighted, net_margin,
                      gross_margin, eps, bps, revenue_growth, profit_growth,
                      debt_ratio, current_ratio, asset_growth, equity_growth,
                      ocf_per_share, source]
        """
        import akshare as ak

        code = str(code).zfill(6)
        try:
            raw = self._retry_with_backoff(
                ak.stock_financial_analysis_indicator,
                symbol=code,
                start_year=start_year,
            )
        except Exception as e:
            logger.debug(f"{code} 财务指标拉取失败: {type(e).__name__}: {e}")
            return pd.DataFrame()

        if raw is None or raw.empty:
            return pd.DataFrame()

        # 只保留映射表中存在的列，并按标准名重命名
        present = {k: v for k, v in FINANCIAL_COLUMN_MAP.items() if k in raw.columns}
        if "日期" not in present:
            logger.debug(f"{code} 财务指标缺少日期列")
            return pd.DataFrame()

        df = raw[list(present.keys())].rename(columns=present)
        df["code"] = code
        df["report_date"] = pd.to_datetime(df["report_date"], errors="coerce")

        for col in df.columns:
            if col not in ("code", "report_date", "source"):
                df[col] = pd.to_numeric(df[col], errors="coerce")

        df["source"] = "akshare_sina"
        df = df.dropna(subset=["report_date"]).sort_values("report_date")

        # 补全缺失的标准列，保证写入时列对齐
        for col in FINANCIAL_COLUMN_MAP.values():
            if col not in df.columns:
                df[col] = pd.NA

        ordered = ["code", "report_date"] + [
            c for c in FINANCIAL_COLUMN_MAP.values() if c != "report_date"
        ] + ["source"]
        return df[ordered].reset_index(drop=True)

    # ------------------------------------------------------------------
    # 3. 行业分类
    # ------------------------------------------------------------------

    def get_sw_industry_map(self, level: int = 1) -> Dict[str, str]:
        """
        构建 股票代码 → 申万行业名称 的映射

        Args:
            level: 申万行业层级（当前仅支持 1，即 31 个一级行业）

        Returns:
            {code: industry_name}，未覆盖的股票不会出现在结果中
        """
        import akshare as ak

        if level != 1:
            raise ValueError("当前仅支持申万一级行业（level=1）")

        try:
            industries = self._retry_with_backoff(ak.sw_index_first_info)
        except Exception as e:
            logger.error(f"申万一级行业列表拉取失败: {e}")
            return {}

        if industries is None or industries.empty:
            return {}

        mapping: Dict[str, str] = {}
        total = len(industries)

        for idx, row in industries.iterrows():
            name = str(row["行业名称"]).strip()
            raw_code = str(row["行业代码"]).strip()
            # index_component_sw 需要不带 .SI 后缀的代码
            sw_code = raw_code.split(".")[0]

            try:
                members = self._retry_with_backoff(
                    ak.index_component_sw, symbol=sw_code
                )
            except Exception as e:
                logger.warning(f"行业【{name}】成分股拉取失败: {e}")
                continue

            if members is None or members.empty or "证券代码" not in members.columns:
                logger.warning(f"行业【{name}】无成分股数据")
                continue

            count = 0
            for c in members["证券代码"].astype(str):
                c = c.strip().zfill(6)
                if c.isdigit() and len(c) == 6:
                    mapping[c] = name
                    count += 1

            logger.info(f"[{idx + 1}/{total}] {name}: {count} 只")

        logger.info(f"申万行业映射构建完成，覆盖 {len(mapping)} 只股票")
        return mapping
