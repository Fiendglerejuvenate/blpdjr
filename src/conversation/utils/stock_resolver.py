# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""
股票名称解析器

将股票名称转换为股票代码
"""

import re
from typing import Dict, Optional, List, Any
import pandas as pd

from src.utils.logger import get_logger

logger = get_logger(__name__)


# 常用股票名称映射
COMMON_STOCKS = {
    # 银行
    "平安银行": "000001",
    "招商银行": "600036",
    "工商银行": "601398",
    "建设银行": "601939",
    "农业银行": "601288",
    "中国银行": "601988",
    "交通银行": "601328",
    "浦发银行": "600000",
    "民生银行": "600016",
    "兴业银行": "601166",
    "光大银行": "601818",
    "中信银行": "601998",

    # 白酒
    "贵州茅台": "600519",
    "五粮液": "000858",
    "泸州老窖": "000568",
    "洋河股份": "002304",
    "山西汾酒": "600809",

    # 科技
    "宁德时代": "300750",
    "比亚迪": "002594",
    "隆基绿能": "601012",
    "中芯国际": "688981",
    "海康威视": "002415",
    "立讯精密": "002475",
    "京东方": "000725",
    "京东方A": "000725",

    # 互联网
    "腾讯": "00700",
    "阿里巴巴": "09988",
    "美团": "03690",
    "京东": "09618",

    # 其他蓝筹
    "中国平安": "601318",
    "中国人寿": "601628",
    "中国石油": "601857",
    "中国石化": "600028",
    "中国神华": "601088",
    "长江电力": "600900",
    "中国建筑": "601668",
    "中国中铁": "601390",
    "中国铁建": "601186",
    "中国交建": "601800",

    # 券商
    "中信证券": "600030",
    "海通证券": "600837",
    "国泰君安": "601211",
    "华泰证券": "601688",
    "东方财富": "300059",

    # 知名公司简称
    "茅台": "600519",
    "平安": "601318",
    "招行": "600036",
    "宁德": "300750",
    "比亚迪": "002594",
    "东财": "300059",
    "隆基": "601012",
}


class StockResolver:
    """
    股票名称解析器

    将股票名称或简称转换为标准6位代码。
    解析优先级：硬编码映射 → 数据适配器搜索 → LLM 解析
    """

    # LLM 解析股票的 prompt
    RESOLVE_PROMPT = """请将以下股票名称或简称转换为A股6位数字代码。

股票名称：{name}

规则：
- 只输出6位数字代码，不要输出任何其他内容
- 如果是港股（如腾讯、阿里巴巴），输出5位港股代码
- 如果无法确定对应代码，输出 null

代码："""

    def __init__(self, adapter: Optional[Any] = None, llm_client: Optional[Any] = None):
        """
        初始化解析器

        Args:
            adapter: 数据适配器（用于从数据中搜索）
            llm_client: LLM 客户端（用于智能解析股票名称）
        """
        self.adapter = adapter
        self.llm = llm_client
        self._name_map = COMMON_STOCKS.copy()
        self._cache: Dict[str, str] = {}

    def resolve(self, name_or_code: str) -> Optional[str]:
        """
        解析股票名称或代码

        Args:
            name_or_code: 股票名称或代码

        Returns:
            标准6位股票代码，如果无法解析则返回None
        """
        if not name_or_code:
            return None

        name_or_code = str(name_or_code).strip()

        # 检查缓存
        if name_or_code in self._cache:
            return self._cache[name_or_code]

        # 1. 如果已经是6位数字代码
        if len(name_or_code) == 6 and name_or_code.isdigit():
            self._cache[name_or_code] = name_or_code
            return name_or_code

        # 2. 处理带市场前缀的代码
        code = self._normalize_code(name_or_code)
        if code:
            self._cache[name_or_code] = code
            return code

        # 3. 查找常用映射
        if name_or_code in self._name_map:
            code = self._name_map[name_or_code]
            self._cache[name_or_code] = code
            return code

        # 4. 从数据适配器搜索
        if self.adapter:
            code = self._search_from_adapter(name_or_code)
            if code:
                self._cache[name_or_code] = code
                return code

        # 5. 使用 LLM 智能解析
        if self.llm:
            code = self._resolve_from_llm(name_or_code)
            if code:
                self._cache[name_or_code] = code
                return code

        logger.warning(f"无法解析股票: {name_or_code}")
        return None

    def resolve_batch(self, names_or_codes: List[str]) -> Dict[str, Optional[str]]:
        """
        批量解析

        Args:
            names_or_codes: 名称或代码列表

        Returns:
            映射字典 {原始值: 代码}
        """
        return {item: self.resolve(item) for item in names_or_codes}

    def _normalize_code(self, code: str) -> Optional[str]:
        """标准化代码"""
        code = code.upper().strip()

        # 移除市场前缀
        for prefix in ["SH", "SZ", "BJ", "HK"]:
            if code.startswith(prefix):
                code = code[len(prefix):]
                break

        # 移除市场后缀
        if "." in code:
            code = code.split(".")[0]

        # 补齐6位
        if code.isdigit():
            if len(code) <= 6:
                return code.zfill(6)

        return None

    def _search_from_adapter(self, name: str) -> Optional[str]:
        """从数据适配器搜索股票"""
        try:
            stocks = self.adapter.list_all_stocks()
            if stocks.empty:
                return None

            # 尝试精确匹配
            match = stocks[stocks["name"] == name]
            if not match.empty:
                return str(match.iloc[0]["code"])

            # 尝试模糊匹配
            match = stocks[stocks["name"].str.contains(name, na=False)]
            if not match.empty:
                return str(match.iloc[0]["code"])

        except Exception as e:
            logger.warning(f"搜索股票失败: {e}")

        return None

    def _resolve_from_llm(self, name: str) -> Optional[str]:
        """使用 LLM 智能解析股票名称"""
        try:
            prompt = self.RESOLVE_PROMPT.format(name=name)
            response = self.llm.chat_with_system(
                system_prompt="你是一个股票代码查询助手，只输出代码或null。",
                user_message=prompt
            )

            # 清理响应，提取代码
            response = response.strip().strip('"').strip("'").strip()

            # 检查是否为 null
            if response.lower() in ("null", "none", "无", ""):
                return None

            # 提取数字代码（支持5-6位）
            code_match = re.search(r'(\d{5,6})', response)
            if code_match:
                code = code_match.group(1)
                logger.info(f"LLM 解析股票: {name} -> {code}")
                return code

            logger.debug(f"LLM 无法解析股票: {name}, 响应: {response}")
            return None

        except Exception as e:
            logger.warning(f"LLM 解析股票失败: {e}")
            return None

    def get_name(self, code: str) -> Optional[str]:
        """
        根据代码获取名称

        Args:
            code: 股票代码

        Returns:
            股票名称
        """
        # 反向查找常用映射
        for name, c in self._name_map.items():
            if c == code:
                return name

        # 从适配器获取
        if self.adapter:
            try:
                info = self.adapter.get_stock_info(code)
                return info.get("name")
            except Exception as exc:
                # 查不到名称时返回 None，由上层决定是否只用代码展示
                logger.debug(f"查询股票名称失败 {code}: {exc}")

        return None

    def add_mapping(self, name: str, code: str):
        """
        添加映射

        Args:
            name: 股票名称
            code: 股票代码
        """
        self._name_map[name] = code
        self._cache[name] = code