# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
Prompt管理器
"""

from typing import Dict, List, Optional, Any
from pathlib import Path
import os

from src.utils.logger import get_logger

logger = get_logger(__name__)


class PromptManager:
    """Prompt模板管理器"""

    # 内置模板
    DEFAULT_TEMPLATES = {
        "position_review": """你是一位专业的A股投资顾问，具有丰富的股票分析经验。请根据以下持仓数据进行专业的复盘分析。

## 持仓概况
{position_summary}

## 交易记录
{trade_records}

## 市场环境
{market_environment}

请从以下维度进行分析：

### 1. 整体收益分析
- 计算总收益、超额收益
- 分析收益来源

### 2. 收益归因分析
- 择时贡献：分析买入卖出时机的把握
- 选股贡献：分析个股选择的优劣
- 行业配置：分析行业配置的贡献

### 3. 风险评估
- 最大回撤分析
- 持仓集中度风险
- 波动率分析

### 4. 操作建议
- 针对当前持仓的具体建议
- 后续操作方向

请使用专业的语言，数据驱动的方式进行分析。输出格式要求清晰、有条理。""",

        "market_analysis": """你是一位专业的A股市场分析师。请根据以下市场数据进行综合分析。

## 市场数据
{market_data}

## 技术面分析
{technical_analysis}

## 资金面分析
{capital_flow}

## 市场情绪
{market_sentiment}

请从以下维度进行分析：

### 1. 技术面分析
- 主要指数走势判断
- 关键技术位分析
- 量价关系解读

### 2. 资金面分析
- 北向资金流向解读
- 主力资金动向
- 市场流动性评估

### 3. 市场情绪
- 涨跌停分析
- 板块轮动特征
- 市场热度判断

### 4. 综合研判与建议
- 短期走势预判
- 操作建议
- 风险提示

请使用专业的语言，给出明确的观点和建议。""",

        "stock_analysis": """你是一位专业的股票分析师。请根据以下数据进行个股分析。

## 股票基本信息
{stock_info}

## 技术分析数据
{technical_data}

## 基本面数据
{fundamental_data}

## 新闻资讯
{news_data}

请从以下维度进行分析：

### 1. 技术面分析
- 趋势判断（短期/中期/长期）
- 关键技术指标解读
- 支撑位和压力位分析
- 买卖信号分析

### 2. 基本面分析
- 估值评估
- 财务健康度
- 成长性分析

### 3. 消息面分析
- 近期重要公告
- 行业动态
- 市场情绪

### 4. 综合评估
- 投资价值评估
- 风险提示
- 操作建议

请给出明确的分析结论和操作建议。""",

        "trade_suggestion": """你是一位专业的投资顾问。根据用户当前的持仓情况，请给出具体的操作建议。

## 当前持仓
{positions}

## 市场环境
{market_environment}

## 用户需求
{user_request}

请给出：
1. 对当前持仓的评价
2. 具体的调仓建议（如需）
3. 新开仓建议（如需）
4. 风险提示

建议要具体、可操作，并说明理由。""",
    }

    def __init__(self, template_dir: Optional[str] = None):
        """
        初始化Prompt管理器

        Args:
            template_dir: 自定义模板目录
        """
        self.templates = self.DEFAULT_TEMPLATES.copy()
        self.template_dir = template_dir

        if template_dir:
            self._load_custom_templates(template_dir)

    def _load_custom_templates(self, template_dir: str):
        """加载自定义模板"""
        template_path = Path(template_dir)

        if not template_path.exists():
            logger.warning(f"模板目录不存在: {template_dir}")
            return

        for file_path in template_path.glob("*.txt"):
            template_name = file_path.stem
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    self.templates[template_name] = f.read()
                logger.info(f"加载自定义模板: {template_name}")
            except Exception as e:
                logger.error(f"加载模板失败 {template_name}: {e}")

    def get_template(self, name: str) -> Optional[str]:
        """
        获取模板

        Args:
            name: 模板名称

        Returns:
            模板内容，如果不存在返回None
        """
        return self.templates.get(name)

    def render(
        self,
        template_name: str,
        **kwargs
    ) -> str:
        """
        渲染模板

        Args:
            template_name: 模板名称
            **kwargs: 模板变量

        Returns:
            渲染后的Prompt
        """
        template = self.get_template(template_name)

        if template is None:
            raise ValueError(f"模板不存在: {template_name}")

        try:
            return template.format(**kwargs)
        except KeyError as e:
            logger.error(f"模板变量缺失: {e}")
            raise

    def add_template(self, name: str, content: str):
        """
        添加自定义模板

        Args:
            name: 模板名称
            content: 模板内容
        """
        self.templates[name] = content
        logger.info(f"添加自定义模板: {name}")

    def list_templates(self) -> List[str]:
        """
        列出所有可用模板

        Returns:
            模板名称列表
        """
        return list(self.templates.keys())

    def save_template(self, name: str, file_path: str):
        """
        保存模板到文件

        Args:
            name: 模板名称
            file_path: 文件路径
        """
        template = self.get_template(name)

        if template is None:
            raise ValueError(f"模板不存在: {name}")

        Path(file_path).parent.mkdir(parents=True, exist_ok=True)

        with open(file_path, "w", encoding="utf-8") as f:
            f.write(template)

        logger.info(f"模板已保存: {file_path}")
