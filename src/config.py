"""
配置管理模块
"""

from typing import Any, Dict, Optional
from pathlib import Path
import os
import yaml
from dotenv import load_dotenv

from src.utils.logger import get_logger

logger = get_logger(__name__)


class Config:
    """配置管理类"""

    _instance = None
    _config: Dict[str, Any] = {}

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if not self._config:
            self._load_config()

    def _load_config(self):
        """加载配置文件"""
        # 先加载 .env 文件
        load_dotenv()

        # 默认配置文件路径
        config_paths = [
            Path("config/config.yaml"),
            Path("config/config.yml"),
            Path.home() / ".stock_analysis" / "config.yaml",
        ]

        # 查找配置文件
        config_file = None
        for path in config_paths:
            if path.exists():
                config_file = path
                break

        if config_file:
            try:
                with open(config_file, "r", encoding="utf-8") as f:
                    self._config = yaml.safe_load(f) or {}
                logger.info(f"加载配置文件: {config_file}")
            except Exception as e:
                logger.error(f"加载配置文件失败: {e}")
                self._config = {}
        else:
            logger.warning("未找到配置文件，使用默认配置")
            self._config = self._default_config()

        # 加载环境变量
        self._load_env()

    def _default_config(self) -> Dict[str, Any]:
        """默认配置"""
        return {
            "data_sources": {
                "eastmoney": {"enabled": True},
                "akshare": {"enabled": True},
            },
            "llm": {
                "provider": "openai",
                "openai": {
                    "model": "gpt-4",
                    "temperature": 0.7,
                    "max_tokens": 4000,
                },
            },
            "analysis": {
                "position": {
                    "benchmark": "000300",
                    "risk_free_rate": 0.03,
                },
            },
            "storage": {
                "type": "duckdb",
                "duckdb": {"path": "./data/warehouse/stock.duckdb"},
            },
            "logging": {
                "level": "INFO",
            },
        }

    def _load_env(self):
        """加载环境变量覆盖配置"""
        # 双层 LLM 环境变量（参考 TradingAgents 的 quick_think/deep_think 模式）
        # Quick LLM
        if os.getenv("LLM_QUICK_MODEL"):
            self._config.setdefault("llm", {}).setdefault("quick", {})
            self._config["llm"]["quick"]["model"] = os.getenv("LLM_QUICK_MODEL")
        if os.getenv("LLM_QUICK_BASE_URL"):
            self._config.setdefault("llm", {}).setdefault("quick", {})
            self._config["llm"]["quick"]["base_url"] = os.getenv("LLM_QUICK_BASE_URL")
        if os.getenv("LLM_QUICK_API_KEY"):
            self._config.setdefault("llm", {}).setdefault("quick", {})
            self._config["llm"]["quick"]["api_key"] = os.getenv("LLM_QUICK_API_KEY")

        # Deep LLM
        if os.getenv("LLM_DEEP_MODEL"):
            self._config.setdefault("llm", {}).setdefault("deep", {})
            self._config["llm"]["deep"]["model"] = os.getenv("LLM_DEEP_MODEL")
        if os.getenv("LLM_DEEP_BASE_URL"):
            self._config.setdefault("llm", {}).setdefault("deep", {})
            self._config["llm"]["deep"]["base_url"] = os.getenv("LLM_DEEP_BASE_URL")
        if os.getenv("LLM_DEEP_API_KEY"):
            self._config.setdefault("llm", {}).setdefault("deep", {})
            self._config["llm"]["deep"]["api_key"] = os.getenv("LLM_DEEP_API_KEY")

        # OpenAI
        if os.getenv("OPENAI_API_KEY"):
            self._config.setdefault("llm", {}).setdefault("openai", {})
            self._config["llm"]["openai"]["api_key"] = os.getenv("OPENAI_API_KEY")

        # Tushare
        if os.getenv("TUSHARE_TOKEN"):
            self._config.setdefault("data_sources", {}).setdefault("tushare", {})
            self._config["data_sources"]["tushare"]["token"] = os.getenv("TUSHARE_TOKEN")

        # Tavily
        if os.getenv("TAVILY_API_KEY"):
            self._config.setdefault("search", {}).setdefault("tavily", {})
            self._config["search"]["tavily"]["api_key"] = os.getenv("TAVILY_API_KEY")

        # 新闻搜索（DeepSeek Search API）
        if os.getenv("DEEPSEEK_API_KEY"):
            self._config.setdefault("news", {}).setdefault("search", {})
            self._config["news"]["search"]["api_key"] = os.getenv("DEEPSEEK_API_KEY")

    def get(self, key: str, default: Any = None) -> Any:
        """
        获取配置项

        Args:
            key: 配置键，支持点分隔符
            default: 默认值

        Returns:
            配置值
        """
        keys = key.split(".")
        value = self._config

        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default

        return value

    def set(self, key: str, value: Any):
        """
        设置配置项

        Args:
            key: 配置键，支持点分隔符
            value: 配置值
        """
        keys = key.split(".")
        config = self._config

        for k in keys[:-1]:
            config = config.setdefault(k, {})

        config[keys[-1]] = value

    def reload(self):
        """重新加载配置"""
        self._config = {}
        self._load_config()

    @property
    def all(self) -> Dict[str, Any]:
        """获取所有配置"""
        return self._config.copy()


# 全局配置实例
config = Config()


def get_config(key: str, default: Any = None) -> Any:
    """
    获取配置项的便捷函数

    Args:
        key: 配置键
        default: 默认值

    Returns:
        配置值
    """
    return config.get(key, default)