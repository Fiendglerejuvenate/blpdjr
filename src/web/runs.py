# free signals: https://194-242-56-10.sslip.io/m/gh
"""运行管理——后台执行对话、缓存事件、落盘

- 一次只允许一个 run（单会话，共享同一个 Agent 上下文），第二个提交抛 ``RunBusyError``；
- run 的事件带单调 ``seq``，订阅者先拿快照再收增量，两者无缝无重复；
- 结束时把整条 run 原子写入 ``data/runs/<run_id>.json``，历史与刷新恢复都靠它。
"""

from __future__ import annotations

import json
import logging
import os
import queue
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

logger = logging.getLogger(__name__)

#: run_id 形如 ``20261127-153012-a1b2c3``；校验后才拼路径，防止路径穿越。
RUN_ID_PATTERN = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{6}$")

#: 订阅者多久没收到事件就让上层写一行心跳（SSE 注释行）。
HEARTBEAT_SECONDS = 15.0

#: ``data/runs/`` 最多保留多少条落盘记录。深度分析一次约 200 KB，
#: 不设上限会随使用无限增长；超出后按时间删最旧的。
MAX_PERSISTED_RUNS = 50

EventSink = Callable[[Dict[str, Any]], None]
Work = Callable[[EventSink], Dict[str, Any]]

_TERMINAL_STATUSES = ("completed", "failed")


@dataclass
class Run:
    """一次对话运行的内存表示。"""

    id: str
    kind: str = "chat"
    status: str = "queued"
    request: Dict[str, Any] = field(default_factory=dict)
    events: List[Dict[str, Any]] = field(default_factory=list)
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    finished_at: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "status": self.status,
            "request": dict(self.request),
            "events": list(self.events),
            "result": self.result,
            "error": self.error,
            "created_at": self.created_at,
            "finished_at": self.finished_at,
        }

    def summary(self) -> Dict[str, Any]:
        text = str(self.request.get("text") or "")
        return {
            "id": self.id,
            "kind": self.kind,
            "status": self.status,
            "created_at": self.created_at,
            "finished_at": self.finished_at,
            "title": text[:40],
        }


class RunBusyError(RuntimeError):
    """已有未结束的 run 时再次提交。"""


class RunStore:
    """把 run 以单个 JSON 文件落到 ``root/<run_id>.json``。"""

    def __init__(self, root: Path):
        self.root = Path(root)

    # -- 路径与序列化 -------------------------------------------------
    def _path(self, run_id: str) -> Path:
        if not RUN_ID_PATTERN.match(run_id or ""):
            raise ValueError(f"非法 run_id: {run_id!r}")
        return self.root / f"{run_id}.json"

    def save(self, run: Run) -> Path:
        path = self._path(run.id)
        self.root.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(run.to_dict(), ensure_ascii=False, default=str, indent=2)
        # 同目录临时文件 + os.replace：读者永远看不到写了一半的文件。
        tmp = path.with_name(
            f".{run.id}.{os.getpid()}.{threading.get_ident()}.tmp"
        )
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:  # pragma: no cover - 清理失败不影响结果
                    logger.warning("清理临时文件失败: %s", tmp)
        return path

    def load(self, run_id: str) -> Optional[Run]:
        if not RUN_ID_PATTERN.match(run_id or ""):
            return None
        path = self.root / f"{run_id}.json"
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            logger.warning("读取 run 失败: %s", path)
            return None
        if not isinstance(data, dict):
            return None

        events = data.get("events")
        request = data.get("request")
        result = data.get("result")
        return Run(
            id=run_id,
            kind=str(data.get("kind") or "chat"),
            status=str(data.get("status") or "completed"),
            request=dict(request) if isinstance(request, dict) else {},
            events=list(events) if isinstance(events, list) else [],
            result=result if isinstance(result, dict) else None,
            error=data.get("error"),
            created_at=float(data.get("created_at") or 0.0),
            finished_at=(
                float(data["finished_at"])
                if data.get("finished_at") is not None
                else None
            ),
        )

    def summaries(self) -> List[Dict[str, Any]]:
        if not self.root.is_dir():
            return []
        out: List[Dict[str, Any]] = []
        for path in self.root.glob("*.json"):
            run = self.load(path.stem)
            if run is not None:
                out.append(run.summary())
        out.sort(key=_newest_first, reverse=True)
        return out

    def prune(self, keep: int = MAX_PERSISTED_RUNS) -> int:
        """只保留最新的 ``keep`` 条落盘记录，返回删除条数。

        只删已落盘的 JSON，不动内存中的 run；正在进行的 run 不会被删，
        因为它尚未写入终态文件（即便写了也是最新的一条）。
        """
        if keep <= 0 or not self.root.is_dir():
            return 0
        files = sorted(
            self.root.glob("*.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        removed = 0
        for path in files[keep:]:
            try:
                path.unlink()
                removed += 1
            except OSError:
                logger.warning("清理旧 run 失败: %s", path)
        if removed:
            logger.info("已清理 %d 条旧运行记录（保留最近 %d 条）", removed, keep)
        return removed


def _newest_first(item: Dict[str, Any]) -> Tuple[float, str]:
    return (float(item.get("created_at") or 0.0), str(item.get("id") or ""))


class RunManager:
    """后台线程执行一次对话，缓存事件并对外提供快照 + 增量订阅。"""

    def __init__(self, store: Optional[RunStore] = None):
        self._store = store
        self._lock = threading.RLock()
        self._runs: Dict[str, Run] = {}
        self._active_id: Optional[str] = None
        self._subscribers: Dict[str, List[queue.Queue]] = {}
        self._finished: Dict[str, threading.Event] = {}
        self._closed: set = set()
        self._recover_orphaned()

    def _recover_orphaned(self) -> None:
        """把上次进程遗留的 queued/running 落成 failed。

        没有这一步，重启后前端会把它们当成"仍在进行"：订阅只收到 snapshot 和心跳、
        永不 done，输入框与新对话按钮一直禁用，只能手动删 `data/runs/*.json`。
        """
        if self._store is None:
            return
        for item in self._store.summaries():
            if item.get("status") not in ("queued", "running"):
                continue
            run = self._store.load(item["id"])
            if run is None:
                continue
            run.status = "failed"
            run.error = "服务重启，运行中断（事件流已断，结果未保存）"
            run.finished_at = run.finished_at or time.time()
            try:
                self._store.save(run)
            except Exception:  # noqa: BLE001 - 启动阶段不能因单个坏文件起不来
                logger.exception("标记中断 run 失败: %s", run.id)
            else:
                logger.warning("上次运行被中断，已标记失败: %s", run.id)

    # -- 提交与执行 ---------------------------------------------------
    def submit(self, request: Dict[str, Any], work: Work) -> Run:
        """登记并启动一次后台运行；已有未结束 run 时抛 ``RunBusyError``。"""
        with self._lock:
            current = self._runs.get(self._active_id) if self._active_id else None
            if current is not None and current.status not in _TERMINAL_STATUSES:
                raise RunBusyError("已有分析在进行中，请等待当前任务结束")

            run = Run(
                id=_new_run_id(),
                kind=str((request or {}).get("kind") or "chat"),
                status="queued",
                request=dict(request or {}),
                created_at=time.time(),
            )
            self._runs[run.id] = run
            self._active_id = run.id
            self._subscribers[run.id] = []
            self._finished[run.id] = threading.Event()
            # 线程在锁内启动：run 已登记、订阅者容器已就绪，不会出现
            # "事件先于订阅者列表存在"的窗口。
            thread = threading.Thread(
                target=self._execute,
                args=(run, work),
                name=f"run-{run.id}",
                daemon=True,
            )
            thread.start()
        return run

    def _execute(self, run: Run, work: Work) -> None:
        with self._lock:
            run.status = "running"

        ok = True
        result: Optional[Dict[str, Any]] = None
        error: Optional[str] = None
        try:
            result = work(self._make_sink(run))
        except BaseException as exc:  # noqa: BLE001 - 后台线程必须释放槽位
            ok = False
            error = f"{type(exc).__name__}: {exc}"

        with self._lock:
            run.status = "completed" if ok else "failed"
            run.result = result if ok else None
            run.error = error
            run.finished_at = time.time()

        # 落盘放在锁外，避免 JSON 写盘阻塞订阅者；此刻状态已置为终态。
        if self._store is not None:
            try:
                self._store.save(run)
                self._store.prune()
            except Exception:  # noqa: BLE001 - 落盘失败不应让订阅者永久等待
                logger.exception("保存 run 失败: %s", run.id)
        self._finish(run)

    def _finish(self, run: Run) -> None:
        with self._lock:
            if run.id in self._closed:
                return
            self._closed.add(run.id)
            if self._active_id == run.id:
                self._active_id = None
            for q in self._subscribers.get(run.id, []):
                q.put(None)  # 哨兵：排在所有事件之后
        event = self._finished.get(run.id)
        if event is not None:
            event.set()

    def _make_sink(self, run: Run) -> EventSink:
        def sink(event: Dict[str, Any]) -> None:
            payload = dict(event or {})
            with self._lock:
                if run.status in _TERMINAL_STATUSES:
                    return
                seq = len(run.events)
                normalized = {
                    "seq": seq,
                    "stage": str(payload.get("stage") or ""),
                    "status": str(payload.get("status") or ""),
                    "data": payload.get("data"),
                    "message": str(payload.get("message") or ""),
                    "timestamp": (
                        payload["timestamp"]
                        if payload.get("timestamp") is not None
                        else time.time()
                    ),
                }
                run.events.append(normalized)
                for q in self._subscribers.get(run.id, []):
                    q.put(normalized)

        return sink

    # -- 查询 ---------------------------------------------------------
    def get(self, run_id: str) -> Optional[Run]:
        with self._lock:
            run = self._runs.get(run_id)
        if run is not None:
            return run
        if self._store is None:
            return None
        return self._store.load(run_id)

    def list(self) -> List[Dict[str, Any]]:
        with self._lock:
            memory = [run.summary() for run in self._runs.values()]
        merged: Dict[str, Dict[str, Any]] = {}
        if self._store is not None:
            for item in self._store.summaries():
                merged[item["id"]] = item
        for item in memory:
            merged[item["id"]] = item
        ordered = sorted(merged.values(), key=_newest_first, reverse=True)
        return ordered[:100]

    def active(self) -> Optional[Run]:
        with self._lock:
            if not self._active_id:
                return None
            run = self._runs.get(self._active_id)
            if run is None or run.status in _TERMINAL_STATUSES:
                return None
            return run

    def join(self, run_id: str, timeout: float) -> bool:
        with self._lock:
            event = self._finished.get(run_id)
        if event is not None:
            return bool(event.wait(timeout))
        run = self.get(run_id)
        return bool(run is not None and run.status in _TERMINAL_STATUSES)

    # -- 订阅 ---------------------------------------------------------
    def subscribe(self, run_id: str) -> Iterator[Tuple[str, Dict[str, Any]]]:
        """``snapshot`` → ``event``* → ``done``；空档期发 ``heartbeat``。"""
        return self._subscribe(run_id)

    def _subscribe(self, run_id: str) -> Iterator[Tuple[str, Dict[str, Any]]]:
        q: "queue.Queue[Any]" = queue.Queue()
        with self._lock:
            run = self._runs.get(run_id)
            if run is None and self._store is not None:
                run = self._store.load(run_id)
            if run is None:
                raise KeyError(run_id)

            # 快照与注册在同一把锁内完成：快照之前的事件都在 events 里，
            # 之后的事件一定进 q，二者之间没有空窗。
            snapshot = run.to_dict()
            subscribers = self._subscribers.setdefault(run.id, [])
            subscribers.append(q)
            if run.id in self._closed or run.status in _TERMINAL_STATUSES:
                q.put(None)

        yield ("snapshot", snapshot)
        last_seq = snapshot["events"][-1]["seq"] if snapshot["events"] else -1
        try:
            while True:
                try:
                    item = q.get(timeout=HEARTBEAT_SECONDS)
                except queue.Empty:
                    yield ("heartbeat", {})
                    continue
                if item is None:
                    with self._lock:
                        status = run.status
                    yield ("done", {"status": status})
                    return
                if item["seq"] <= last_seq:
                    continue  # 快照已包含，去重
                last_seq = item["seq"]
                yield ("event", item)
        finally:
            with self._lock:
                registered = self._subscribers.get(run.id)
                if registered is not None and q in registered:
                    registered.remove(q)


def _new_run_id() -> str:
    return f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
