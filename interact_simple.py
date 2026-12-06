#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
股票分析 Agent 命令行体验 - 直接传入参数
"""

import sys
import os
from dotenv import load_dotenv

load_dotenv()

if len(sys.argv) < 2:
    print("用法：python interact_simple.py \"你的问题\"")
    print("例如：python interact_simple.py \"分析平安银行\"")
    sys.exit(1)

user_input = sys.argv[1]

print("=" * 80)
print("股票分析 Agent")
print("=" * 80)
print(f"输入：{user_input}")
print("-" * 80)

# 初始化
print("正在初始化...")
try:
    from src.data import get_data_source
    from src.llm import create_llm_client
    from src.conversation import StockAnalysisAgent

    adapter = get_data_source()
    llm = create_llm_client()
    agent = StockAnalysisAgent(llm, adapter)
    print("初始化完成！")
    print()
except Exception as e:
    print(f"初始化失败：{e}")
    sys.exit(1)

# 处理对话
response = agent.chat(user_input)

# 清理输出
response_clean = response.encode(sys.stdout.encoding, 'ignore').decode(sys.stdout.encoding)
print(f"\nAI: {response_clean}\n")
print("=" * 80)

# 显示当前上下文
print(f"当前股票：{agent.context.get_current_stock()}")
