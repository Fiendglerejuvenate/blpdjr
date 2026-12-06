# 数据源架构设计

> 最后更新：2026-07-20

## 概述

本项目采用统一数据源管理器（UnifiedDataSource）来整合多个数据源，根据数据类型自动选择最优数据源。

**核心原则**：DuckDB 本地数仓为主路径，AKShare 网络数据为补充，Legacy CSMAR 仅作可选回退。

## 数据源优先级

```
┌─────────────────────────────────────────────────────────────┐
│                     数据源优先级策略                          │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  日K数据、股票信息、指数数据                                 │
│  ┌─────────────┐     ┌─────────────┐     ┌─────────────┐   │
│  │ DuckDB数仓  │ ──► │ AKShare网络 │ ──► │ Legacy CSMAR│   │
│  │ （主路径）   │     │ （降级补充） │     │ （默认关闭） │   │
│  └─────────────┘     └─────────────┘     └─────────────┘   │
│                                                             │
│  资金流向、北向持股、龙虎榜、融资融券、财务数据               │
│  ┌─────────────┐                                           │
│  │ AKShare网络 │                                           │
│  │ （唯一来源） │                                           │
│  └─────────────┘                                           │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

## 架构组件

### 1. UnifiedDataSource（统一数据源管理器）

**位置**: `src/data/unified_data_source.py`

**功能**:
- 自动选择最优数据源（按 DataType 配置优先级）
- 统一的数据访问接口
- 内存缓存管理（默认 4 小时过期）
- 数据源命中统计

**使用方式**:
```python
from src.data import get_data_source

data = get_data_source()

# 获取日K数据（自动选择 DuckDB 或 AKShare）
df = data.get_stock_daily("000001")

# 获取资金流向（仅 AKShare）
flow = data.get_money_flow("000001")

# 获取统计信息
stats = data.get_statistics()
```

### 2. DuckDB 本地数仓（DuckDBWarehouseAdapter）

**位置**: `src/data/adapter/duckdb_adapter.py`

**数据来源**: 通过 `EnhancedAkShareCollector` + `BaoStockCollector` 采集后写入 DuckDB

**包含数据**:
- `fact_stock_daily`: 个股日K（开高低收量额、涨跌幅、换手率）
- `fact_index_daily`: 指数日K
- `dim_stock`: 股票基本信息（代码、名称、交易所、行业、上市日期）

**数据准备**:
```bash
# 1. 初始化数仓（bootstrap，全量拉取）
python scripts/init_warehouse.py --start-date 2024-01-01

# 2. 每日增量更新
python scripts/daily_update.py

# 3. 指定股票更新
python scripts/daily_update.py --stocks 000001,600519
```

**存储位置**: `data/warehouse/stock.duckdb`

### 3. AKShare 网络数据（EnhancedAkShareCollector）

**位置**: `src/data/collectors/akshare_enhanced.py`

**包含数据**:
- 个股日K（DuckDB 不可用时的降级来源）
- 资金流向（主力、散户）
- 北向持股明细
- 龙虎榜数据
- 融资融券
- 财务报表

**稳定性特性**:
- 指数退避重试 + 随机抖动
- 请求间随机延时（限流保护）
- 本地文件缓存（4 小时）
- 分时段策略（盘中/盘后/周末不同间隔）
- 备用数据接口（东方财富、腾讯）

### 4. Legacy CSMAR 数据（IntegratedDataAdapter）

**位置**: `src/data/adapter/integrated_adapter.py`

**状态**: 默认关闭（`enable_legacy_csmar=False`），仅作兼容回退

**数据来源**: CSMAR 数据库下载的 Excel 文件，经脚本整合为 Parquet

**包含数据**:
- 日K数据（开高低收量额）
- PE、PB 估值数据
- 换手率、流通股本

## 接口说明

### 核心接口（UnifiedDataSource）

| 方法 | 数据源优先级 | 说明 |
|------|-------------|------|
| `get_stock_daily(code, start, end)` | DuckDB > AKShare > CSMAR | 日K数据 |
| `get_stock_info(code, date=None)` | DuckDB > AKShare > CSMAR | 股票信息 |
| `get_index_daily(code, start, end)` | DuckDB > AKShare > CSMAR | 指数数据 |
| `get_money_flow(code, days)` | AKShare | 资金流向 |
| `get_north_holding(code)` | AKShare | 北向持股 |
| `get_north_flow()` | AKShare | 北向资金汇总 |
| `get_lhb(code, days)` | AKShare | 龙虎榜 |
| `get_margin(code)` | AKShare | 融资融券 |
| `get_financial(code)` | AKShare | 财务数据 |
| `get_market_daily(date=None)` | DuckDB | 全市场快照 |
| `get_market_statistics(date=None)` | DuckDB | 市场概览统计 |
| `get_data_for_stock_analyzer(code)` | 组合接口 | 适配 StockAnalyzer |
| `get_data_for_market_analyzer()` | 组合接口 | 适配 MarketAnalyzer |

### 分析器适配接口

为兼容上层分析模块，UnifiedDataSource 提供以下组合接口：

- `get_data_for_stock_analyzer(code, start_date, end_date)` — 返回 `{daily_data, stock_info, financial_data}`
- `get_data_for_market_analyzer(start_date, end_date)` — 返回 `{market_statistics, market_breadth}`

## 目录结构

```
src/data/
├── __init__.py                    # 模块入口
├── unified_data_source.py         # 统一数据源管理器 ★
├── adapter/
│   ├── duckdb_adapter.py          # DuckDB 数仓适配器 ★（主路径）
│   ├── integrated_adapter.py      # CSMAR 适配器（legacy 回退）
│   └── enhanced_adapter.py        # 增强版适配器（已弃用，保留兼容）
├── collectors/
│   ├── base.py                    # 采集器基类
│   ├── akshare.py                 # AKShare 基础采集器
│   ├── akshare_enhanced.py        # AKShare 增强采集器 ★（生产主用）
│   ├── baostock.py                # BaoStock 采集器
│   └── market_data_collector.py   # 标准化市场数据采集器（pipeline 用）
├── warehouse/
│   ├── duckdb_client.py           # DuckDB 客户端
│   ├── schemas.py                 # 表结构定义
│   └── upsert.py                  # 数据写入
├── pipelines/
│   ├── bootstrap_pipeline.py      # 数仓初始化
│   └── daily_update_pipeline.py   # 每日增量更新
├── processors/
│   ├── cleaner.py                 # 数据清洗
│   └── transformer.py             # 数据转换
└── storage/
    └── akshare_storage.py         # AKShare Parquet 持久化

data/
├── warehouse/
│   └── stock.duckdb               # DuckDB 数仓 ★
├── merged/
│   └── stock_daily_integrated.parquet  # CSMAR 整合数据（legacy）
├── cache/
│   └── akshare/                   # AKShare 缓存
└── akshare/                       # 持久化存储
```

## 最佳实践

### 1. 数据获取

```python
# 推荐：使用统一数据源
from src.data import get_data_source

data = get_data_source()
df = data.get_stock_daily("000001")

# 不推荐：直接使用采集器（绕过缓存和降级逻辑）
from src.data.collectors import EnhancedAkShareCollector
collector = EnhancedAkShareCollector()
df = collector.get_stock_daily("000001")
```

### 2. 错误处理

```python
data = get_data_source()

# 数据源会自动降级，但仍需处理空数据
df = data.get_stock_daily("000001")
if df.empty:
    print("数据获取失败，使用默认值")
```

### 3. 缓存管理

```python
data = get_data_source()

# 查看统计信息
stats = data.get_statistics()
print(f"DuckDB命中: {stats['stats']['duckdb_hits']}")
print(f"AKShare命中: {stats['stats']['akshare_hits']}")

# 清除缓存
data.clear_cache()
```

## 迁移指南

### 从旧接口迁移

```python
# 旧代码
from src.data.adapter.integrated_adapter import IntegratedDataAdapter
adapter = IntegratedDataAdapter("./data/merged/stock_daily_integrated.parquet")
df = adapter.get_stock_daily("000001")

# 新代码
from src.data import get_data_source
data = get_data_source()
df = data.get_stock_daily("000001")  # 自动使用 DuckDB 数仓
```

### 已移除的组件

以下组件已在 v2.2 清理中移除：
- `EastMoneyCollector` — 未实现的占位代码
- `MultiSourceCollector` — 已被 UnifiedDataSource 的优先级机制取代
- `LocalFileCollector` — 仅支持 CSV/Excel，与 CSMAR Parquet 体系不兼容
- `TushareCollector` — 仅被 MultiSourceCollector 内部引用
- `DataStorage`（storage.py）— SQLAlchemy ORM 旧版存储，已被 DuckDB 数仓取代


---

[📡 free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
