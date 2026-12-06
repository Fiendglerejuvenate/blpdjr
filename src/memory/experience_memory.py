# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# src/memory/experience_memory.py
"""
经验记忆系统

基于BM25的经验记忆，支持：
- 存储交易经验
- 相似度检索
- 持久化存储
"""

from rank_bm25 import BM25Okapi
from typing import List, Dict, Any, Optional
import re
import json
import os
from datetime import datetime


class ExperienceMemory:
    """
    基于BM25的经验记忆系统

    功能：
    1. 存储交易经验和反思
    2. 基于相似度检索历史经验
    3. 支持增量学习和持久化

    Example:
        >>> memory = ExperienceMemory("bull", "memory/bull_memory.json")
        >>> memory.add_experience(
        ...     situation="MACD金叉，股价突破MA20，成交量放大",
        ...     recommendation="买入，目标涨幅10%",
        ...     outcome="收益8%",
        ...     reflection="金叉信号有效，但要注意止损"
        ... )
        >>> similar = memory.get_similar_experiences("MACD出现金叉信号")
    """

    def __init__(self, name: str, storage_path: Optional[str] = None):
        """
        初始化记忆系统

        Args:
            name: 记忆实例名称（如 "bull", "bear", "trader"）
            storage_path: 持久化存储路径（可选）
        """
        self.name = name
        self.storage_path = storage_path

        # 存储结构
        self.situations: List[str] = []      # 市场情境描述
        self.recommendations: List[str] = []  # 建议/决策
        self.outcomes: List[str] = []         # 实际结果
        self.reflections: List[str] = []      # 反思总结
        self.timestamps: List[str] = []       # 时间戳

        # BM25索引
        self.bm25: Optional[BM25Okapi] = None

        # 加载历史记忆
        if storage_path:
            self._load_from_disk()

    def _tokenize(self, text: str) -> List[str]:
        """
        中文友好的分词

        Args:
            text: 输入文本

        Returns:
            分词结果列表
        """
        # 混合分词：中文字符 + 英文单词 + 数字
        tokens = re.findall(r'[\u4e00-\u9fa5]+|[a-zA-Z]+|\d+', text.lower())
        return tokens

    def _rebuild_index(self):
        """重建BM25索引"""
        if self.situations:
            tokenized = [self._tokenize(s) for s in self.situations]
            self.bm25 = BM25Okapi(tokenized)
        else:
            self.bm25 = None

    def add_experience(
        self,
        situation: str,
        recommendation: str,
        outcome: Optional[str] = None,
        reflection: Optional[str] = None
    ) -> int:
        """
        添加交易经验

        Args:
            situation: 市场情境描述
            recommendation: 当时的建议/决策
            outcome: 实际结果（可选）
            reflection: 反思总结（可选）

        Returns:
            int: 当前经验数量
        """
        self.situations.append(situation)
        self.recommendations.append(recommendation)
        self.outcomes.append(outcome or "")
        self.reflections.append(reflection or "")
        self.timestamps.append(datetime.now().isoformat())

        self._rebuild_index()

        if self.storage_path:
            self._save_to_disk()

        return len(self.situations)

    def get_similar_experiences(
        self,
        current_situation: str,
        n_matches: int = 3
    ) -> List[Dict[str, Any]]:
        """
        检索相似历史经验

        Args:
            current_situation: 当前市场情境
            n_matches: 返回数量

        Returns:
            相似经验列表，每个元素包含：
            - situation: 情境描述
            - recommendation: 建议
            - outcome: 结果
            - reflection: 反思
            - similarity: 相似度分数
            - timestamp: 时间戳
        """
        if not self.situations or self.bm25 is None:
            return []

        query_tokens = self._tokenize(current_situation)
        scores = self.bm25.get_scores(query_tokens)

        # 获取top-n索引
        top_indices = sorted(
            range(len(scores)),
            key=lambda i: scores[i],
            reverse=True
        )[:n_matches]

        results = []
        max_score = max(scores) if max(scores) > 0 else 1

        for idx in top_indices:
            normalized_score = scores[idx] / max_score if max_score > 0 else 0
            results.append({
                "situation": self.situations[idx],
                "recommendation": self.recommendations[idx],
                "outcome": self.outcomes[idx],
                "reflection": self.reflections[idx],
                "similarity": round(normalized_score, 3),
                "timestamp": self.timestamps[idx]
            })

        return results

    def get_all_experiences(self) -> List[Dict[str, Any]]:
        """
        获取所有经验

        Returns:
            所有经验列表
        """
        return [
            {
                "situation": s,
                "recommendation": r,
                "outcome": o,
                "reflection": ref,
                "timestamp": t
            }
            for s, r, o, ref, t in zip(
                self.situations,
                self.recommendations,
                self.outcomes,
                self.reflections,
                self.timestamps
            )
        ]

    def _save_to_disk(self):
        """持久化存储"""
        if not self.storage_path:
            return

        # 确保目录存在
        os.makedirs(os.path.dirname(self.storage_path), exist_ok=True)

        data = {
            "name": self.name,
            "updated_at": datetime.now().isoformat(),
            "count": len(self.situations),
            "experiences": self.get_all_experiences()
        }

        with open(self.storage_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def _load_from_disk(self):
        """从磁盘加载"""
        if not self.storage_path or not os.path.exists(self.storage_path):
            return

        try:
            with open(self.storage_path, 'r', encoding='utf-8') as f:
                data = json.load(f)

            for exp in data.get("experiences", []):
                self.situations.append(exp.get("situation", ""))
                self.recommendations.append(exp.get("recommendation", ""))
                self.outcomes.append(exp.get("outcome", ""))
                self.reflections.append(exp.get("reflection", ""))
                self.timestamps.append(exp.get("timestamp", ""))

            self._rebuild_index()
        except Exception as e:
            print(f"加载记忆失败: {e}")

    def clear(self):
        """清空记忆"""
        self.situations.clear()
        self.recommendations.clear()
        self.outcomes.clear()
        self.reflections.clear()
        self.timestamps.clear()
        self.bm25 = None

        if self.storage_path and os.path.exists(self.storage_path):
            os.remove(self.storage_path)

    def __len__(self) -> int:
        return len(self.situations)

    def __repr__(self) -> str:
        return f"<ExperienceMemory: {self.name}, {len(self)} experiences>"


if __name__ == "__main__":
    # 测试代码
    memory = ExperienceMemory("test")

    # 添加示例经验
    memory.add_experience(
        situation="MACD金叉，股价突破MA20，成交量放大",
        recommendation="买入，目标涨幅10%",
        outcome="收益8%",
        reflection="金叉信号有效，但要注意止损位设置"
    )

    memory.add_experience(
        situation="RSI超买，股价高位滞涨",
        recommendation="减仓观望",
        outcome="避免回调损失",
        reflection="超买信号要及时止盈"
    )

    # 检索相似经验
    similar = memory.get_similar_experiences("MACD出现金叉，可以买入吗")
    print(f"找到 {len(similar)} 条相似经验:")
    for s in similar:
        print(f"  - {s['recommendation']} (相似度: {s['similarity']})")