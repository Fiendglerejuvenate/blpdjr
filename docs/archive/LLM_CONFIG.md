# LLM API 配置说明

本模块支持多种大语言模型，您可以选择最适合的模型进行股票分析。

---

## ⭐ 快速配置（CodingPlan等自定义服务）

如果您使用厂商提供的CodingPlan计划或有自定义的API服务，只需配置三个环境变量：

### 1. 创建 `.env` 文件

在项目根目录 `D:\Cursorcode\stock_analysis\` 创建 `.env` 文件：

```bash
# 您的API配置
LLM_API_KEY=your-api-key-here
LLM_BASE_URL=https://your-api-base-url/v1
LLM_MODEL=your-model-name
```

### 2. 使用

```python
from src.llm import create_llm_client

# 自动读取环境变量，无需额外配置
llm = create_llm_client()
```

就这么简单！

---

## 支持的配置方式

### 方式一：通用环境变量（推荐自定义服务）

创建 `.env` 文件：

```bash
LLM_API_KEY=your-api-key-here
LLM_BASE_URL=https://your-api-base-url/v1
LLM_MODEL=your-model-name
```

### 方式二：预设提供商

```bash
# DeepSeek
DEEPSEEK_API_KEY=sk-xxx

# 通义千问
QWEN_API_KEY=sk-xxx

# Kimi
KIMI_API_KEY=sk-xxx
```

### 方式三：代码中直接配置

```python
from src.llm import create_llm_client

# 自定义服务
llm = create_llm_client(
    api_key="your-api-key",
    base_url="https://your-api-url/v1",
    model="your-model"
)

# 或使用预设提供商
llm = create_llm_client("deepseek", api_key="sk-xxx")
```

---

## 支持的模型提供商

| 提供商 | 模型 | 特点 | 价格参考 |
|--------|------|------|----------|
| **自定义服务** | 您的模型 | CodingPlan等 | 按您的套餐 |
| **DeepSeek** | deepseek-chat | 性价比高、中文好 | ¥0.001/千tokens |
| **Qwen** | qwen-plus | 中文最强、有免费额度 | ¥0.004/千tokens |
| **Kimi** | moonshot-v1-8k | 长上下文(128K) | ¥0.012/千tokens |
| **OpenAI** | gpt-4 | 综合能力最强 | ¥0.21/千tokens |

---

## 使用示例

```python
from src.llm import create_llm_client, list_available_models
from src.analysis.llm import LLMStockAnalyzer
from src.data.adapter.integrated_adapter import IntegratedDataAdapter

# 查看已配置的模型
print(list_available_models())

# 创建LLM客户端（自动读取环境变量）
llm = create_llm_client()

# 创建数据适配器
adapter = IntegratedDataAdapter("./data/merged/stock_daily_integrated.parquet")

# 创建LLM增强分析器
analyzer = LLMStockAnalyzer(llm, adapter)

# 执行分析
result = analyzer.analyze("000001")

# 查看结果
print(result["interpretation"])  # LLM解读
print(result["advice"])          # 投资建议
```

---

## API Key 获取方式

### CodingPlan / 自定义服务
使用您厂商提供的API Key、Base URL和模型名称

### DeepSeek
1. 访问 https://platform.deepseek.com/
2. 注册账号并充值
3. 创建API Key

### 通义千问
1. 访问 https://dashscope.console.aliyun.com/
2. 开通服务
3. 创建API-KEY（有免费额度）

### Kimi
1. 访问 https://platform.moonshot.cn/
2. 创建API Key（新用户有免费额度）

---

## 故障排除

### 1. 未找到配置
```
ValueError: 未找到可用的LLM配置
```
**解决**：创建 `.env` 文件，设置 `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`

### 2. API Key 错误
```
ValueError: 请提供API Key
```
**解决**：检查环境变量或代码参数

### 3. 网络错误
**解决**：检查网络连接和Base URL是否正确

---

## 配置文件位置

```
D:\Cursorcode\stock_analysis\
├── .env              # 您的配置文件（需要创建）
├── .env.example      # 配置模板
└── ...
```

---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
