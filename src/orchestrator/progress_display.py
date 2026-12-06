# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
# src/orchestrator/progress_display.py
"""
Rich 进度显示器

使用 Rich 库实现美观的进度条显示
"""

import time
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field
from enum import Enum

from rich.progress import Progress, SpinnerColumn, BarColumn, TextColumn, TimeElapsedColumn, TaskProgressColumn
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.live import Live

from src.orchestrator.streaming import StreamEvent, StageStatus
from src.utils.logger import get_logger

logger = get_logger(__name__)


class RichProgressDisplay:
    """
    Rich 进度显示器

    功能：
    - 总体进度条 (0-100%)
    - 当前阶段指示器
    - 子任务状态（分析师并行状态）
    - 耗时统计
    - 最终结果摘要

    Example:
        >>> display = RichProgressDisplay()
        >>> display.start("000001", "平安银行")
        >>> for event in workflow.run_streaming("000001"):
        ...     display.update(event)
        >>> display.finish()
    """

    # 阶段定义（名称、权重、显示名）
    STAGES = [
        ("analysts", 4, "分析师团队"),
        ("debate", 2, "研究员辩论"),
        ("trader", 1, "交易员决策"),
        ("risk", 3, "风险评估"),
        ("final", 1, "最终决策"),
    ]

    # 子任务定义
    ANALYST_SUBTASKS = ["technical", "fundamental", "news", "sentiment"]
    DEBATE_SUBTASKS = ["bull", "bear"]
    RISK_SUBTASKS = ["aggressive", "conservative", "neutral"]

    def __init__(self, verbose: bool = True):
        """
        初始化

        Args:
            verbose: 是否显示详细信息
        """
        self.verbose = verbose
        self.console = Console()

        # 进度条
        self.progress = Progress(
            SpinnerColumn(),
            TextColumn("[bold blue]{task.description}", justify="left"),
            BarColumn(bar_width=40),
            TaskProgressColumn(),
            TimeElapsedColumn(),
            console=self.console,
            refresh_per_second=4,
        )

        # 状态追踪
        self.stock_code = ""
        self.stock_name = ""
        self.start_time = None
        self.current_stage = 0
        self.stage_status: Dict[str, StageStatus] = {}
        self.subtask_status: Dict[str, StageStatus] = {}
        self.final_result: Dict[str, Any] = {}
        self.error_message: str = ""

        # 任务 ID
        self.main_task_id = None
        self.stage_task_ids: Dict[str, int] = {}

        # 分析师子任务 ID
        self.analyst_task_ids: Dict[str, int] = {}

    def start(self, stock_code: str, stock_name: str = ""):
        """
        开始显示

        Args:
            stock_code: 股票代码
            stock_name: 股票名称
        """
        self.stock_code = stock_code
        self.stock_name = stock_name or stock_code
        self.start_time = time.time()

        # 初始化所有阶段状态为待执行
        for stage_name, _, _ in self.STAGES:
            self.stage_status[stage_name] = StageStatus.STARTED

        # 初始化子任务状态
        for subtask in self.ANALYST_SUBTASKS:
            self.subtask_status[f"analyst_{subtask}"] = StageStatus.STARTED
        for subtask in self.DEBATE_SUBTASKS:
            self.subtask_status[f"debate_{subtask}"] = StageStatus.STARTED
        for subtask in self.RISK_SUBTASKS:
            self.subtask_status[f"risk_{subtask}"] = StageStatus.STARTED

        # 启动进度条
        self.progress.start()

        # 主任务
        display_name = f"分析 {self.stock_name}"
        self.main_task_id = self.progress.add_task(
            display_name, total=100, completed=0
        )

        # 打印标题
        if self.verbose:
            self.console.print("")
            self.console.print(Panel(
                f"[bold]正在分析: {self.stock_name} ({self.stock_code})[/bold]",
                style="blue"
            ))

    def update(self, event: StreamEvent):
        """
        更新进度

        Args:
            event: 流式事件
        """
        stage = event.stage
        status = event.status

        # 更新阶段状态
        if stage in self.stage_status:
            self.stage_status[stage] = status

        # 更新子任务状态
        if stage in self.subtask_status:
            self.subtask_status[stage] = status

        # 计算进度
        progress_percent = self._calculate_progress()

        # 更新主进度条
        self.progress.update(self.main_task_id, completed=progress_percent)

        # 显示详细状态（可选）
        if self.verbose and status in [StageStatus.STARTED, StageStatus.COMPLETED]:
            self._print_stage_status(stage, status, event.message)

        # 保存错误信息
        if status == StageStatus.FAILED:
            self.error_message = event.message

    def _calculate_progress(self) -> float:
        """计算总体进度百分比"""
        total_weight = sum(w for _, w, _ in self.STAGES)

        completed_weight = 0
        for i, (stage_name, weight, _) in enumerate(self.STAGES):
            status = self.stage_status.get(stage_name)

            if status == StageStatus.COMPLETED:
                completed_weight += weight
            elif status == StageStatus.IN_PROGRESS:
                # 当前阶段，按子任务进度计算
                subtask_progress = self._get_subtask_progress(stage_name)
                completed_weight += weight * subtask_progress
            elif status == StageStatus.STARTED and i == 0:
                # 第一阶段刚开始
                completed_weight += 0

        return min(100, (completed_weight / total_weight) * 100)

    def _get_subtask_progress(self, stage_name: str) -> float:
        """获取子任务进度"""
        if stage_name == "analysts":
            subtasks = self.ANALYST_SUBTASKS
        elif stage_name == "debate":
            subtasks = self.DEBATE_SUBTASKS
        elif stage_name == "risk":
            subtasks = self.RISK_SUBTASKS
        else:
            return 0.5  # 默认50%

        completed = sum(
            1 for st in subtasks
            if self.subtask_status.get(f"{stage_name}_{st}") == StageStatus.COMPLETED
        )

        return completed / len(subtasks) if subtasks else 0.5

    def _print_stage_status(self, stage: str, status: StageStatus, message: str):
        """打印阶段状态"""
        status_icons = {
            StageStatus.STARTED: "[yellow]→[/yellow]",
            StageStatus.IN_PROGRESS: "[yellow]→[/yellow]",
            StageStatus.COMPLETED: "[green]✓[/green]",
            StageStatus.FAILED: "[red]✗[/red]",
        }

        icon = status_icons.get(status, "[dim]○[/dim]")

        # 获取显示名称
        display_name = stage
        for s_name, _, s_display in self.STAGES:
            if s_name == stage:
                display_name = s_display
                break

        # 子任务特殊处理
        if stage.startswith("analyst_"):
            subtask = stage.replace("analyst_", "")
            name_map = {"technical": "技术", "fundamental": "基本面", "news": "新闻", "sentiment": "资金"}
            display_name = f"  {name_map.get(subtask, subtask)}分析"
        elif stage.startswith("debate_"):
            subtask = stage.replace("debate_", "")
            name_map = {"bull": "看涨", "bear": "看跌"}
            display_name = f"  {name_map.get(subtask, subtask)}观点"
        elif stage.startswith("risk_"):
            subtask = stage.replace("risk_", "")
            name_map = {"aggressive": "激进", "conservative": "保守", "neutral": "中性"}
            display_name = f"  {name_map.get(subtask, subtask)}观点"

        if message:
            self.console.print(f"  {icon} {display_name}: {message}")
        else:
            self.console.print(f"  {icon} {display_name}")

    def set_result(self, result: Dict[str, Any]):
        """
        设置最终结果

        Args:
            result: 分析结果
        """
        self.final_result = result

    def finish(self):
        """完成显示"""
        # 停止进度条
        self.progress.stop()

        # 计算总耗时
        elapsed = time.time() - self.start_time if self.start_time else 0

        # 显示结果摘要
        if self.verbose:
            self._print_summary(elapsed)

    def _print_summary(self, elapsed: float):
        """打印结果摘要"""
        self.console.print("")
        # 有错误时不要再显示绿色的"分析完成"，避免与失败状态自相矛盾
        if self.error_message:
            self.console.print(Panel(
                f"[bold red]分析中止[/bold red] - 耗时 {elapsed:.1f} 秒",
                style="red"
            ))
            self.console.print(f"[red]错误: {self.error_message}[/red]")
            return

        self.console.print(Panel(
            f"[bold]分析完成[/bold] - 耗时 {elapsed:.1f} 秒",
            style="green"
        ))

        # 显示关键结果
        if self.final_result:
            table = Table(show_header=True, header_style="bold")
            table.add_column("项目", style="cyan")
            table.add_column("结果", style="green")

            # 评级
            rating = self.final_result.get("final_rating", "持有")
            table.add_row("最终评级", rating)

            # 置信度
            confidence = self.final_result.get("confidence", 0)
            if confidence:
                table.add_row("置信度", f"{confidence:.1%}")

            # 辩论轮数
            debate_state = self.final_result.get("debate_state", {})
            if debate_state:
                rounds = debate_state.get("round_count", 0)
                table.add_row("辩论轮数", str(rounds))

            self.console.print(table)

    def get_status_text(self) -> str:
        """获取当前状态文本（用于非 Rich 环境）"""
        progress = self._calculate_progress()
        elapsed = time.time() - self.start_time if self.start_time else 0

        # 当前阶段
        current_stage_name = "准备中"
        for stage_name, _, display_name in self.STAGES:
            status = self.stage_status.get(stage_name)
            if status in [StageStatus.IN_PROGRESS, StageStatus.STARTED]:
                current_stage_name = display_name
                break

        return f"[{progress:.0f}%] {current_stage_name} ({elapsed:.0f}s)"


class SimpleProgressDisplay:
    """
    简单进度显示器

    用于不支持 Rich 的环境
    """

    STAGES = RichProgressDisplay.STAGES

    def __init__(self):
        self.stock_code = ""
        self.stock_name = ""
        self.start_time = None
        self.stage_status: Dict[str, StageStatus] = {}
        self.events: List[StreamEvent] = []

    def start(self, stock_code: str, stock_name: str = ""):
        """开始"""
        self.stock_code = stock_code
        self.stock_name = stock_name or stock_code
        self.start_time = time.time()

        print(f"\n开始分析: {self.stock_name} ({self.stock_code})")
        print("-" * 50)

    def update(self, event: StreamEvent):
        """更新"""
        self.events.append(event)
        self.stage_status[event.stage] = event.status

        # 打印状态
        status_icons = {
            StageStatus.STARTED: "→",
            StageStatus.IN_PROGRESS: "*",
            StageStatus.COMPLETED: "✓",
            StageStatus.FAILED: "✗",
        }

        icon = status_icons.get(event.status, "-")
        print(f"  [{icon}] {event.stage}: {event.message}")

    def finish(self):
        """完成"""
        elapsed = time.time() - self.start_time if self.start_time else 0
        print("-" * 50)
        print(f"分析完成，耗时 {elapsed:.1f} 秒")


def create_progress_display(verbose: bool = True) -> RichProgressDisplay:
    """
    创建进度显示器

    Args:
        verbose: 是否显示详细信息

    Returns:
        进度显示器实例
    """
    return RichProgressDisplay(verbose=verbose)