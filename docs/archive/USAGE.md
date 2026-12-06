# 股票分析 Agent 使用指南

---

## 快速开始

### 1. 运行交互式命令行

```bash
python interact.py
```

进入交互式对话界面，输入自然语言即可使用。

### 2. 单次查询（脚本化使用）

```bash
python interact_simple.py "分析平安银行"
```

适用于快速获取单次分析结果。

---

## 功能详解

### 个股分析

支持股票代码或股票名称，自动识别并执行深度分析：

```
分析 000001
分析平安银行
分析一下贵州茅台
诊断一下 600036
详细分析宁德时代
```

**输出内容**:
- 技术面分析（均线、MACD、KDJ、布林带）
- 量价关系（OBV、VWAP、资金流向）
- K 线形态识别
- 关键价位（支撑位、压力位）
- 风险评估
- 投资建议

### 选股筛选

多策略选股功能：

```
# 综合选股（默认策略）
帮我选股
筛选一些股票
找几只股票

# 价值策略
找几只低估值的股票
筛选低 PE 股票

# 趋势策略
找出趋势向上的股票
筛选强势股

# 成长策略
找高成长股票
```

**输出内容**:
- 符合条件的股票列表（通常 10 只）
- 每只股票的关键指标
- 筛选条件说明

### 分析选股结果

选股后可以直接分析筛选结果中的股票：

```
第一只详细分析
看看排名第 2 的
分析第三只股票
对比前两只
```

**说明**: 系统会记住最近的选股结果，支持按序号引用。

### 股票对比

横向对比多只股票：

```
对比 000001 和 600036
对比平安银行和招商银行
比较这两只股票
对比第 1 只和第 2 只
```

**输出内容**:
- 多维度对比表格
- 优劣势分析
- 综合评分

### 市场概览

查看大盘整体情况：

```
今天大盘怎么样
市场情绪如何
行情好不好
大盘技术分析
```

**输出内容**:
- 市场整体走势
- 涨跌统计
- 成交量分析
- 市场情绪判断

### 信息查询

快速查询股票信息：

```
000001 股价多少
万科的 PE 是多少
查询 600000 的信息
贵州茅台市值多少
```

### 智能追问

基于上下文的连续对话：

```
>> 分析 000001
>> 适合长期持有吗？
>> 目标价位是多少？
>> 风险在哪里？
```

系统会自动记住当前分析的股票，无需重复输入。

---

## 命令参考

| 命令 | 说明 |
|------|------|
| `help` | 显示帮助信息和可用命令 |
| `stats` | 显示数据统计（日期范围、股票数量、记录数等） |
| `q` / `quit` / `exit` | 退出系统 |

---

## 意图识别说明

系统使用**双重意图识别**机制：

1. **规则匹配**（优先）: 快速匹配关键词和模式
2. **LLM 识别**（备用）: 当规则匹配失败时，使用 LLM 理解意图

### 规则匹配模式

| 模式 | 触发场景 |
|------|------|
| `analyze_stock` | 分析单只股票 |
| `screen_stocks` | 选股筛选 |
| `compare_stocks` | 股票对比 |
| `market_overview` | 市场概览 |
| `screen_analyze` | 分析选股结果中的第 N 只 |
| `follow_up` | 基于上下文的追问 |

系统会自动记录意图识别统计，退出时生成 `intent_stats_report.json`。

---

## 配置说明

### LLM API 配置

创建 `.env` 文件（在项目根目录）：

```bash
# LLM API 配置
LLM_API_KEY=your-api-key-here
LLM_BASE_URL=https://coding.dashscope.aliyuncs.com/v1
LLM_MODEL=kimi-k2.5
```

### 数据路径配置

系统默认从以下位置读取数据：

```
data/
├── merged/
│   └── stock_daily_integrated.parquet  # 主数据文件
└── processed/
    └── [年度数据文件]
```

如需修改数据路径，编辑 `interact.py` 中的初始化代码：

```python
adapter = IntegratedDataAdapter("./data/merged/stock_daily_integrated.parquet")
```

---

## 数据更新

### 每周更新流程

1. **从 CSMAR 导出增量数据**
   - 登录 CSMAR 数据库
   - 导出上周至本周的数据（Excel 格式）

2. **放入原始数据目录**
   ```
   将 Excel 文件复制到 data/raw/ 目录
   ```

3. **运行数据处理脚本**
   ```bash
   python scripts/process_data.py
   ```

4. **验证数据**
   ```bash
   python scripts/test_analysis.py
   ```

详细数据管理参考 `docs/ARCHITECTURE.md` 的数据层章节（本文档已归档，原链接 `data/README.md` 不存在）

---

## 目录结构

```
stock_analysis/
├── interact.py                     # 主入口（交互式命令行）
├── interact_simple.py              # 简化入口（单次查询）
├── .env                            # 环境配置（需创建）
├── config/
│   └── config.yaml                 # 系统配置
├── data/
│   ├── raw/                        # CSMAR 原始数据
│   ├── processed/                  # 按年度处理的数据
│   └── merged/                     # 合并数据
├── src/
│   ├── agent/                      # Agent 模块
│   ├── analysis/                   # 分析模块
│   ├── data/                       # 数据模块
│   └── llm/                        # LLM 客户端
└── scripts/
    ├── process_data.py             # 数据处理脚本
    ├── test_analysis.py            # 分析模块测试
    └── test_agent.py               # Agent 模块测试
```

---

## 测试

### 运行测试脚本

```bash
# 测试数据处理
python scripts/process_data.py

# 测试分析模块
python scripts/test_analysis.py

# 测试 Agent 模块
python scripts/test_agent.py
```

---

## 常见问题

### Q: 为什么显示"演示模式"？

**A**: 没有配置 LLM API 时，系统运行在演示模式，仅支持意图识别和基础数据分析。

配置 LLM API 后（创建 `.env` 文件并填入 API 密钥），即可使用完整的 AI 对话功能。

### Q: 数据如何更新？

**A**: 每周从 CSMAR 导出增量 Excel 数据，放入 `data/raw/` 后运行 `python scripts/process_data.py`

建议每学期进行一次全量数据重导，以修正可能的历史数据错误。

### Q: 支持哪些股票？

**A**: 支持 A 股所有上市公司股票（约 5500+ 只），包括：
- 主板（600xxx, 000xxx）
- 创业板（300xxx）
- 科创板（688xxx）
- 北交所（8xxxxx）

### Q: 数据时间范围？

**A**: 当前数据覆盖 2024-01-01 至最新交易日。

使用 `stats` 命令可以查看准确的日期范围和记录数。

### Q: 股票名称无法识别？

**A**: 系统优先从硬编码的常用股票映射中查找，未找到时会使用 LLM 识别。

如果 LLM 也无法识别，可能是：
1. 股票名称输入有误
2. 新股或更名股票，数据尚未更新

建议直接使用股票代码（6 位数字）。

### Q: 新股分析失败？

**A**: 新股（上市<20 天）由于数据不足，部分技术指标可能不可靠。

系统会给出中性评分和提示，建议等待更多数据后再分析。

---

## 技术支持

如有问题，请检查：

1. **Python 环境**: 确保 Python 3.8+ 且依赖已安装
2. **数据文件**: 确认 `data/merged/stock_daily_integrated.parquet` 存在
3. **配置文件**: 确认 `.env` 和 `config/config.yaml` 已正确配置
4. **API 状态**: 确认 LLM API 密钥有效且网络连接正常

---

**最后更新**: 2026-03-21


---

[📡 free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
