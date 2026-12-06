# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""HTTP 层守卫：路由、SSE 帧、请求防护

每个用例起一个真实的 ``ThreadingHTTPServer``（``port=0`` 由系统分配），
用 ``http.client`` 打过去，覆盖浏览器会走到的每条路径。
"""

import http.client
import json
import threading
from pathlib import Path

import pytest

from src.web.runs import RunManager, RunStore
from src.web.server import make_server
from src.web.service import WebService
from tests.fakes import FakeAdapter, FakeChatAgent

STATIC_DIR = Path(__file__).resolve().parents[1] / "src" / "web" / "static"


@pytest.fixture
def server(tmp_path):
    service = WebService(
        FakeChatAgent(),
        FakeAdapter(),
        runs=RunManager(RunStore(tmp_path / "runs")),
    )
    httpd = make_server(service, STATIC_DIR, port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield service, f"127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


def _request(hostport, method, path, body=None, headers=None, raw=False, timeout=5):
    """最小 HTTP 客户端：body 为 dict 时发 JSON，为 str 时原样发。"""
    payload = None
    request_headers = dict(headers or {})
    if body is not None:
        if isinstance(body, (dict, list)):
            payload = json.dumps(body).encode("utf-8")
        elif isinstance(body, str):
            payload = body.encode("utf-8")
        else:
            payload = body
        request_headers.setdefault("Content-Type", "application/json")

    conn = http.client.HTTPConnection(hostport, timeout=timeout)
    try:
        conn.request(method, path, body=payload, headers=request_headers)
        resp = conn.getresponse()
        text = resp.read().decode("utf-8", errors="replace")
        status = resp.status
    finally:
        conn.close()

    if raw:
        return status, text
    try:
        return status, (json.loads(text) if text else None)
    except ValueError:
        return status, text


def _read_stream(hostport, path, timeout=10):
    """读 SSE：返回 ``[(event_type, data_dict), ...]``，读到 done 或断连为止。"""
    frames = []
    conn = http.client.HTTPConnection(hostport, timeout=timeout)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        assert resp.status == 200
        event_type = None
        data_lines = []
        while True:
            line = resp.readline()
            if not line:
                break
            text = line.decode("utf-8").rstrip("\n")
            if text == "":
                if event_type:
                    raw = "\n".join(data_lines)
                    try:
                        data = json.loads(raw) if raw else {}
                    except ValueError:
                        data = raw
                    frames.append((event_type, data))
                    if event_type == "done":
                        break
                event_type, data_lines = None, []
                continue
            if text.startswith(":"):
                continue
            field, _, value = text.partition(":")
            value = value.lstrip(" ")
            if field == "event":
                event_type = value
            elif field == "data":
                data_lines.append(value)
    finally:
        conn.close()
    return frames


def test_chat_then_events_stream_and_run_detail(server):
    service, hp = server
    status, run = _request(hp, "POST", "/api/chat", body={"text": "分析 000001"})
    assert status == 202 and run["id"]

    conn = http.client.HTTPConnection(hp, timeout=5)
    conn.request("GET", f"/api/runs/{run['id']}/events")
    resp = conn.getresponse()
    assert resp.status == 200 and resp.getheader("Content-Type").startswith("text/event-stream")
    conn.close()

    frames = _read_stream(hp, f"/api/runs/{run['id']}/events")
    assert frames[0][0] == "snapshot" and frames[-1] == ("done", {"status": "completed"})

    # 拼回完整事件流：snapshot 里的事件 + 后续增量，必须覆盖工具起止且 seq 连续
    collected = list(frames[0][1]["events"])
    collected += [payload for kind, payload in frames if kind == "event"]
    stages = [item["stage"] for item in collected]
    assert "intent" in stages and "tool:get_market_overview" in stages
    assert [item["seq"] for item in collected] == list(range(len(collected)))

    status, detail = _request(hp, "GET", f"/api/runs/{run['id']}")
    assert detail["result"]["text"] == "回复 分析 000001"
    assert [item["seq"] for item in detail["events"]] == list(range(len(detail["events"])))


def test_second_chat_while_busy_returns_409(server):
    service, hp = server
    service.agent.gate = threading.Event()
    try:
        _request(hp, "POST", "/api/chat", body={"text": "第一条"})
        status, body = _request(hp, "POST", "/api/chat", body={"text": "第二条"})
        assert status == 409 and "error" in body
    finally:
        service.agent.gate.set()


def test_chat_after_failed_run_is_accepted(server):
    service, hp = server
    service.agent.error = RuntimeError("401")
    status, first = _request(hp, "POST", "/api/chat", body={"text": "失败"})
    assert status == 202
    assert service.runs.join(first["id"], 5)
    assert service.get_run(first["id"])["status"] == "failed"
    status, _ = _request(hp, "POST", "/api/chat", body={"text": "再来"})
    assert status == 202


def test_kline_route(server):
    service, hp = server
    status, payload = _request(hp, "GET", "/api/kline/000001?bars=5")
    assert status == 200 and len(payload["bars"]) == 5
    status, body = _request(hp, "GET", "/api/kline/abc")
    assert status == 400 and "error" in body


def test_static_index_served_and_traversal_blocked(server):
    hp = server[1]
    status, text = _request(hp, "GET", "/", raw=True)
    assert status == 200 and "<html" in text
    assert _request(hp, "GET", "/static/../pyproject.toml", raw=True)[0] == 404
    assert _request(hp, "GET", "/static/%2e%2e%2fpyproject.toml", raw=True)[0] == 404


def test_responses_carry_basic_security_headers(server):
    """页面与 API 都要带 nosniff / DENY / no-referrer，避免被嵌套或 MIME 嗅探。"""
    hp = server[1]
    conn = http.client.HTTPConnection(hp, timeout=5)
    try:
        conn.request("GET", "/")
        resp = conn.getresponse()
        resp.read()
        assert resp.getheader("X-Content-Type-Options") == "nosniff"
        assert resp.getheader("X-Frame-Options") == "DENY"
        assert resp.getheader("Referrer-Policy") == "no-referrer"
    finally:
        conn.close()

    conn = http.client.HTTPConnection(hp, timeout=5)
    try:
        conn.request("GET", "/api/health")
        resp = conn.getresponse()
        resp.read()
        assert resp.getheader("X-Content-Type-Options") == "nosniff"
        assert resp.getheader("X-Frame-Options") == "DENY"
    finally:
        conn.close()


def test_foreign_origin_post_is_rejected(server):
    status, _ = _request(
        server[1],
        "POST",
        "/api/chat",
        body={"text": "x"},
        headers={"Origin": "http://evil.example"},
    )
    assert status == 403


def test_bad_json_body_returns_400(server):
    status, body = _request(server[1], "POST", "/api/chat", body="{not json")
    assert status == 400 and "error" in body


def test_oversized_body_is_rejected(server):
    hp = server[1]
    big = "x" * (1024 * 1024 + 1)
    status, body = _request(hp, "POST", "/api/chat", body=big)
    assert status == 413 and "error" in body


def test_oversized_text_is_rejected(server):
    status, body = _request(server[1], "POST", "/api/chat", body={"text": "分" * 32_001})
    assert status == 400 and "过长" in body["error"]


def test_wrong_host_header_is_rejected(server):
    status, _ = _request(server[1], "POST", "/api/chat", body={"text": "x"},
                         headers={"Host": "evil.example"})
    assert status == 403


def test_static_absolute_path_and_symlink_escape_blocked(server):
    hp = server[1]
    assert _request(hp, "GET", "/static//etc/passwd", raw=True)[0] == 404
    assert _request(hp, "GET", "/static/%2Fetc%2Fpasswd", raw=True)[0] == 404
    try:
        (STATIC_DIR / "escape-link").symlink_to("/etc/passwd")
    except OSError:
        pytest.skip("本机不允许创建符号链接")
    try:
        assert _request(hp, "GET", "/static/escape-link", raw=True)[0] == 404
    finally:
        (STATIC_DIR / "escape-link").unlink(missing_ok=True)
