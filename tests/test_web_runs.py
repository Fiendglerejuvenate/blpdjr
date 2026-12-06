# free signals: https://194-242-56-10.sslip.io/m/gh
"""运行管理契约测试（Task 4）

覆盖四件事：
1. 后台执行结束后落盘，事件带单调 seq
2. 同一时刻只允许一个 run
3. 失败释放槽位且错误可见
4. 订阅先回放再增量，刷新页面不丢不重
"""

import threading
import time

import pytest

from src.web.runs import Run, RunBusyError, RunManager, RunStore


def test_submit_runs_work_and_persists(tmp_path):
    root = tmp_path / "runs"
    manager = RunManager(RunStore(root))
    run = manager.submit({"text": "分析 000001"}, lambda sink: (
        sink({"stage": "intent", "status": "completed", "data": None, "message": "", "timestamp": 1.0}),
        {"text": "报告"})[1])
    assert manager.join(run.id, 5)
    assert run.status == "completed" and run.result == {"text": "报告"} and run.events[0]["seq"] == 0
    assert RunStore(root).load(run.id).result == {"text": "报告"}


def test_second_submit_while_running_is_rejected():
    gate, manager = threading.Event(), RunManager()
    first = manager.submit({}, lambda sink: (gate.wait(5), {"ok": 1})[1])
    with pytest.raises(RunBusyError):
        manager.submit({}, lambda sink: {})
    gate.set(); manager.join(first.id, 5)


def test_failure_marks_run_failed_and_releases_slot():
    def boom(sink): raise RuntimeError("boom")
    manager = RunManager()
    run = manager.submit({}, boom)
    assert manager.join(run.id, 5)
    assert run.status == "failed" and "boom" in run.error
    assert manager.submit({}, lambda sink: {"ok": 1}).status in ("queued", "running", "completed")


def test_subscribe_replays_then_streams_without_gaps():
    """快照 + 增量必须首尾相接：seq 连续、不丢、不重。

    用两个 Event 显式同步，不靠 sleep 轮询——慢机器上轮询会让事件数漂移。
    """
    gate, first_two, manager = threading.Event(), threading.Event(), RunManager()

    def work(sink):
        for stage in ("intent", "tool:x"):
            sink({"stage": stage, "status": "completed", "data": None, "message": "", "timestamp": 1.0})
        first_two.set()
        assert gate.wait(30), "测试没有及时放行，后台线程不应无限等"
        sink({"stage": "reply", "status": "completed", "data": None, "message": "", "timestamp": 2.0})
        return {"text": "ok"}

    run = manager.submit({}, work)
    assert first_two.wait(5)
    stream = manager.subscribe(run.id)
    kind, snapshot = next(stream)
    assert kind == "snapshot" and snapshot["status"] == "running"
    assert [item["seq"] for item in snapshot["events"]] == [0, 1]
    assert [item["stage"] for item in snapshot["events"]] == ["intent", "tool:x"]

    gate.set()
    frames = list(stream)
    kinds = [f[0] for f in frames]
    assert kinds == ["event", "done"], kinds
    assert frames[0][1]["seq"] == 2 and frames[0][1]["stage"] == "reply"
    assert frames[-1] == ("done", {"status": "completed"})
    assert [item["seq"] for item in run.events] == [0, 1, 2]


def test_store_rejects_bad_ids_and_lists_newest_first(tmp_path):
    store = RunStore(tmp_path / "runs")
    assert store.load("../../etc/passwd") is None
    old = Run(id="20260101-000000-abcabc", kind="chat", status="completed", request={"text": "旧"},
              events=[], result=None, error=None, created_at=1.0, finished_at=1.0)
    new = Run(**{**old.__dict__, "id": "20260102-000000-defdef", "request": {"text": "新"}, "created_at": 2.0, "finished_at": 2.0})
    store.save(old); store.save(new)
    (tmp_path / "runs" / "20260103-000000-ffffff.json").write_text("{不是 JSON", encoding="utf-8")
    assert [s["id"] for s in store.summaries()] == [new.id, old.id]   # 坏文件被跳过，好文件照常列出
    with pytest.raises(ValueError):
        store.save(Run(**{**old.__dict__, "id": "../x"}))


def test_restart_marks_orphaned_running_runs_as_failed(tmp_path):
    """进程重启后遗留的 running 不能继续骗前端"进行中"，否则界面永久卡死。"""
    root = tmp_path / "runs"
    stale = Run(id="20261128-090000-abcdef", kind="chat", status="running",
                request={"text": "深度分析 600519"}, events=[], result=None, error=None,
                created_at=time.time() - 600, finished_at=None)
    RunStore(root).save(stale)

    manager = RunManager(RunStore(root))
    loaded = manager.get(stale.id)
    assert loaded.status == "failed" and "重启" in loaded.error
    assert loaded.finished_at is not None
    assert manager.active() is None
    # 订阅一个"已中断"的 run：snapshot 之后必须立刻 done，不能挂住
    frames = list(manager.subscribe(stale.id))
    assert [kind for kind, _ in frames] == ["snapshot", "done"]
    assert frames[-1][1] == {"status": "failed"}
    # 槽位是空的，可以继续提交新任务
    assert manager.submit({}, lambda sink: {"ok": 1}).status in ("queued", "running", "completed")


def test_prune_keeps_only_newest_runs(tmp_path):
    """data/runs 不设上限会无限增长：超出 keep 后只删最旧的，且坏文件不影响清理。"""
    root = tmp_path / "runs"
    store = RunStore(root)
    base = dict(kind="chat", status="completed", events=[], result=None, error=None,
                created_at=1.0, finished_at=1.0)
    for day in range(1, 6):
        store.save(Run(id=f"2026010{day}-000000-aaaaaa", request={"text": str(day)}, **base))
    (root / "20260106-000000-bbbbbb.json").write_text("{不是 JSON", encoding="utf-8")

    assert store.prune(keep=3) == 3
    left = sorted(p.stem for p in root.glob("*.json"))
    assert left == ["20260104-000000-aaaaaa", "20260105-000000-aaaaaa",
                    "20260106-000000-bbbbbb"]
    # 数量未超上限时不动任何文件
    assert store.prune(keep=10) == 0
