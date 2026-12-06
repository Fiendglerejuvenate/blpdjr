# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
DuckDB 本地数仓每日增量更新脚本。
"""

import sys
import os
from pathlib import Path
import argparse
from datetime import datetime
import json
import time

# 设置控制台编码
if sys.platform == 'win32':
    os.system('chcp 65001 > nul')

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.data.pipelines.daily_update_pipeline import DailyUpdatePipeline
from src.data.collectors.base import purge_expired_cache
from src.utils.paths import akshare_cache_dir
from src.utils.logger import get_logger

logger = get_logger(__name__)


def parse_args():
    """解析命令行参数"""
    parser = argparse.ArgumentParser(description="DuckDB 数据仓每日更新")
    parser.add_argument(
        "--stocks",
        type=str,
        default=None,
        help="股票代码列表，逗号分隔，如: 000001,600519,000002"
    )
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="股票池配置文件（每行一个代码）"
    )
    parser.add_argument(
        "--trade-date",
        type=str,
        default=None,
        help="指定更新日期，如 2026-07-16"
    )
    parser.add_argument(
        "--start-date",
        type=str,
        default=None,
        help="显式起始日期（用于补历史空档），如 2026-09-19。不传则只取 trade-date 前 5 天"
    )
    parser.add_argument(
        "--db-path",
        type=str,
        default="./data/warehouse/stock.duckdb",
        help="DuckDB 数据文件路径"
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=8,
        help="并发线程数（默认 8）"
    )
    return parser.parse_args()


def load_stock_list(config_file: str = None) -> list:
    """加载股票列表"""
    # 从配置文件加载
    if config_file:
        with open(config_file, 'r', encoding='utf-8') as f:
            return [line.strip() for line in f if line.strip()]

    # 默认股票池（可自定义）
    # 这里放一些常用股票作为默认值
    default_stocks = [
        # 银行
        "000001",  # 平安银行
        "600036",  # 招商银行
        "601398",  # 工商银行
        # 白酒
        "600519",  # 贵州茅台
        "000568",  # 泸州老窖
        # 科技
        "000063",  # 中兴通讯
        "002415",  # 海康威视
        # 新能源
        "300750",  # 宁德时代
        "002594",  # 比亚迪
        # 医药
        "600276",  # 恒瑞医药
        "000538",  # 云南白药
    ]
    return default_stocks


def main():
    """主函数"""
    args = parse_args()

    print("\n" + "="*60)
    print("DuckDB 本地数仓每日更新")
    print("="*60)
    print(f"运行时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    # 加载股票列表
    if args.stocks:
        stocks = [s.strip() for s in args.stocks.split(",")]
    elif args.config:
        stocks = load_stock_list(args.config)
    else:
        stocks = None  # 默认更新 dim_stock 中全部股票

    if stocks:
        print(f"股票池: {len(stocks)} 只股票")
        print(f"股票列表: {stocks[:10]}{'...' if len(stocks) > 10 else ''}")
    else:
        print("股票池: 全部股票（从 dim_stock 读取）")
    print("="*60)

    # 缓存只按 mtime 判过期，过期文件不会被复用，顺手清扫一次。
    # 但工作区对批量删除有保护（单轮 50 个），一次扫掉几千个会被拦下来、
    # 连更新一起失败——过期文件多了就跳过清扫，留给人工处理。
    cache_ttl_seconds = 4 * 3600
    cache_dir = akshare_cache_dir()
    expired = 0
    if cache_dir.is_dir():
        cutoff = time.time() - cache_ttl_seconds
        expired = sum(1 for f in cache_dir.glob("*.parquet") if f.stat().st_mtime < cutoff)
    if expired > 40:
        logger.warning(f"过期缓存 {expired} 个，超过单轮清理上限，本次跳过清扫（不影响更新）")
    else:
        removed = purge_expired_cache(cache_dir, ttl_seconds=cache_ttl_seconds)
        logger.info(f"清理过期缓存 {removed} 个")

    result = DailyUpdatePipeline(db_path=args.db_path).run(
        trade_date=args.trade_date,
        codes=stocks,
        workers=args.workers,
        start_date=args.start_date,
    )

    print("\n" + "="*60)
    print("更新结果汇总")
    print("="*60)
    print(json.dumps(result, ensure_ascii=False, default=str, indent=2))
    return bool(result.get("success"))


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
