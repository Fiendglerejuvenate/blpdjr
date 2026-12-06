# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""本地 HTTP 服务与 SSE 事件流

只用标准库 ``http.server``：本项目不引入 Web 框架（见 ``tests/test_project_layout.py``
对 ``fastapi`` / ``uvicorn`` / ``streamlit`` 的守卫）。

安全基线不是可选项——这是个能驱动真实分析、读取本地行情的本地服务：

- 只绑 ``127.0.0.1``；``Host`` 头必须是 ``127.0.0.1`` / ``localhost``，否则 403；
- ``Origin`` 头存在且不是本机来源 → 403（挡住别的网页向本机 POST 的 CSRF）；
- 静态文件名只允许 ``^[A-Za-z0-9._-]+$``，且 ``resolve()`` 后仍在 ``static_dir`` 内
  （先 ``unquote``，因此 ``/static/%2e%2e%2fxxx`` 同样被挡）；
- 请求体上限 1 MiB（413），非 JSON → 400，未知路由 → 404 JSON；
- 500 只回异常类型名，不回堆栈。

一次连接一条请求（响应后 ``Connection: close``）：本地单用户，简单比复用更稳。
"""

from __future__ import annotations

import json
import mimetypes
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlsplit

from loguru import logger

from src.web.runs import RunBusyError
from src.web.serialize import to_jsonable
from src.web.service import WebService

#: 请求体上限：JSON 里只放一句话，1 MiB 已经很宽松。
MAX_BODY_BYTES = 1024 * 1024
#: 单条消息上限：超长的「分析 600036」不是分析请求，是误粘贴
MAX_TEXT_CHARS = 32_000

#: 超限时最多再读掉这么多字节：不读干净就回 413 并断开，客户端往往只看到
#: "连接被重置" 而拿不到 413。超过这个量就放弃，直接断（本地服务，够用）。
MAX_DRAIN_BYTES = 8 * 1024 * 1024

#: 静态文件名白名单：不允许 ``/``、``%``、空白，路径穿越在解编码后也被挡。
STATIC_NAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")

#: 允许的来源主机名。端口不限（``127.0.0.1:8765`` 也是本机）。
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})

#: 静态资源兜底类型：``mimetypes`` 在部分系统上不认识 ``.js``/``.mjs``。
_FALLBACK_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


def _hostname(value: Optional[str]) -> Optional[str]:
    """``Host: 127.0.0.1:8765`` → ``127.0.0.1``"""
    if not value:
        return None
    try:
        return urlsplit("//" + value.strip()).hostname
    except ValueError:
        return None


def _origin_hostname(value: Optional[str]) -> Optional[str]:
    """``Origin: http://localhost:3000`` → ``localhost``；``null`` → ``None``"""
    if not value:
        return None
    try:
        return urlsplit(value.strip()).hostname
    except ValueError:
        return None


def _encode(payload: object) -> str:
    """严格 JSON：NaN/Inf 归一成 null（浏览器 JSON.parse 不认 NaN 字面量）。"""
    return json.dumps(to_jsonable(payload), ensure_ascii=False, allow_nan=False, default=str)


def _content_type(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in _FALLBACK_TYPES:
        return _FALLBACK_TYPES[suffix]
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "application/octet-stream"


class WebRequestHandler(BaseHTTPRequestHandler):
    """路由 + JSON 编解码 + SSE 写帧；业务判断都在 ``WebService`` 里。"""

    protocol_version = "HTTP/1.1"
    server_version = "StockAnalysisWeb/1.0"

    # -- 入口 ---------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802 - 基类约定的方法名
        self._handle(self._dispatch_get)

    def do_POST(self) -> None:  # noqa: N802
        self._handle(self._dispatch_post)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        """访问日志降到 DEBUG：终端留给启动提示与错误。"""
        logger.debug(f"{self.address_string()} - {format % args}")

    # -- 请求防护 -----------------------------------------------------
    def _handle(self, dispatch) -> None:
        self._response_started = False
        try:
            if not self._guard_request():
                return
            dispatch()
        except Exception as exc:  # noqa: BLE001 - 兜住所有路由异常
            logger.exception(f"处理请求失败: {self.command} {self.path}")
            if not self._response_started:
                try:
                    self._send_json(500, {"error": type(exc).__name__})
                except Exception:  # noqa: BLE001 - 连错误都发不出去就只能断开
                    logger.debug("回写 500 失败，直接断开连接")
            self.close_connection = True

    def _guard_request(self) -> bool:
        """``Host`` / ``Origin`` 校验；不通过时已经写好 403，返回 False。"""
        if _hostname(self.headers.get("Host")) not in LOCAL_HOSTS:
            self._send_json(403, {"error": "只接受本机访问"})
            return False

        origin = self.headers.get("Origin")
        if origin is not None and _origin_hostname(origin) not in LOCAL_HOSTS:
            self._send_json(403, {"error": "拒绝跨站请求"})
            return False
        return True

    # -- 路由 ---------------------------------------------------------
    def _dispatch_get(self) -> None:
        parts = urlsplit(self.path)
        path = parts.path
        query = parse_qs(parts.query)

        if path == "/":
            self._serve_index()
            return
        if path.startswith("/static/"):
            self._serve_static(path[len("/static/"):])
            return
        if path == "/api/health":
            self._send_json(200, self._service().health())
            return
        if path == "/api/runs":
            self._send_json(200, {"runs": self._service().list_runs()})
            return
        if path.startswith("/api/runs/"):
            self._serve_run(path[len("/api/runs/"):])
            return
        if path.startswith("/api/kline/"):
            self._serve_kline(path[len("/api/kline/"):], query)
            return
        self._send_json(404, {"error": "接口不存在"})

    def _dispatch_post(self) -> None:
        path = urlsplit(self.path).path
        if path == "/api/chat":
            self._serve_chat()
            return
        if path == "/api/session/reset":
            self._service().reset_session()
            self._send_json(200, {"ok": True})
            return
        self._send_json(404, {"error": "接口不存在"})

    # -- 静态资源 -----------------------------------------------------
    def _serve_index(self) -> None:
        index = self._static_dir() / "index.html"
        if not index.is_file():
            # Task 7 落地前端之前就是这个状态：不是 500，也不需要占位文件。
            self._send_json(404, {"error": "index.html 尚未生成"})
            return
        self._send_file(index)

    def _serve_static(self, raw_name: str) -> None:
        name = unquote(raw_name)
        if not STATIC_NAME_PATTERN.match(name):
            self._send_json(404, {"error": "资源不存在"})
            return

        root = self._static_dir().resolve()
        candidate = (root / name).resolve()
        # 双重校验：名字白名单已经挡掉分隔符，这里再确认一次没跑出 static 目录。
        if candidate.parent != root or not candidate.is_file():
            self._send_json(404, {"error": "资源不存在"})
            return
        self._send_file(candidate)

    def _serve_run(self, rest: str) -> None:
        run_id = rest
        want_events = False
        if rest.endswith("/events"):
            run_id = rest[: -len("/events")]
            want_events = True
        if not run_id or "/" in run_id:
            self._send_json(404, {"error": "run 不存在"})
            return

        service = self._service()
        if want_events:
            self._serve_events(run_id, service)
            return

        detail = service.get_run(run_id)
        if detail is None:
            self._send_json(404, {"error": "run 不存在"})
            return
        self._send_json(200, detail)

    def _serve_kline(self, code: str, query: Dict[str, Any]) -> None:
        raw_bars = (query.get("bars") or ["250"])[0]
        try:
            bars = int(raw_bars)
        except (TypeError, ValueError):
            self._send_json(400, {"error": "bars 必须是整数"})
            return
        try:
            payload = self._service().kline(unquote(code), bars)
        except ValueError as exc:
            self._send_json(400, {"error": str(exc)})
            return
        except Exception as exc:  # noqa: BLE001 - 行情源故障不该落成 500 带堆栈
            logger.exception("读取 K 线失败")
            self._send_json(500, {"error": type(exc).__name__})
            return
        self._send_json(200, payload)

    # -- 对话 ---------------------------------------------------------
    def _serve_chat(self) -> None:
        body, failure = self._read_body()
        if failure is not None:
            status, message = failure
            self._send_json(status, {"error": message})
            return

        data: Any = None
        if body:
            try:
                data = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                self._send_json(400, {"error": "请求体不是合法 JSON"})
                return
        if not isinstance(data, dict):
            self._send_json(400, {"error": "请求体必须是 JSON 对象"})
            return

        text = data.get("text")
        if not isinstance(text, str):
            self._send_json(400, {"error": "缺少 text 字段"})
            return
        if len(text) > MAX_TEXT_CHARS:
            self._send_json(400, {"error": f"消息过长（上限 {MAX_TEXT_CHARS} 字符）"})
            return

        try:
            run = self._service().chat(text)
        except RunBusyError as exc:
            self._send_json(409, {"error": str(exc)})
            return
        except ValueError as exc:
            self._send_json(400, {"error": str(exc)})
            return
        self._send_json(202, run)

    # -- SSE ----------------------------------------------------------
    def _serve_events(self, run_id: str, service: WebService) -> None:
        if service.get_run(run_id) is None:
            self._send_json(404, {"error": "run 不存在"})
            return

        self._response_started = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.close_connection = True

        stream = None
        try:
            stream = service.subscribe(run_id)
            for kind, payload in stream:
                if kind == "heartbeat":
                    # SSE 注释行：客户端忽略，但中间层与浏览器都知道连接还活着。
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    continue
                seq = payload.get("seq", -1) if isinstance(payload, dict) else -1
                data = _encode(payload)
                prefix = f"id: {seq}\n" if seq >= 0 else ""
                frame = f"{prefix}event: {kind}\ndata: {data}\n\n"
                self.wfile.write(frame.encode("utf-8"))
                self.wfile.flush()
                if kind == "done":
                    break
        except (BrokenPipeError, ConnectionResetError):
            # 浏览器关页面 / 刷新：分析照旧跑完，只是这个订阅者走了。
            logger.debug(f"SSE 订阅者断开: {run_id}")
        finally:
            if stream is not None:
                stream.close()

    # -- 响应 ---------------------------------------------------------
    def _read_body(self) -> Tuple[bytes, Optional[Tuple[int, str]]]:
        """按 ``Content-Length`` 读请求体；返回 ``(bytes, (状态码, 错误文案) | None)``。"""
        header = self.headers.get("Content-Length")
        if not header:
            return b"", None
        try:
            length = int(header)
        except (TypeError, ValueError):
            return b"", (400, "Content-Length 非法")
        if length < 0:
            return b"", (400, "Content-Length 非法")
        if length > MAX_BODY_BYTES:
            self._discard(min(length, MAX_DRAIN_BYTES))
            return b"", (413, f"请求体超过 {MAX_BODY_BYTES} 字节")
        try:
            return self.rfile.read(length), None
        except (OSError, ValueError):
            return b"", (400, "读取请求体失败")

    def _discard(self, length: int) -> None:
        """把超限的请求体读掉（分块、有上限），让 413 能真正送达。"""
        remaining = length
        while remaining > 0:
            chunk = min(remaining, 64 * 1024)
            try:
                if not self.rfile.read(chunk):
                    return
            except (OSError, ValueError):
                return
            remaining -= chunk

    def _send_json(self, status: int, payload: Any) -> None:
        body = _encode(payload).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8")

    def _send_file(self, path: Path) -> None:
        try:
            body = path.read_bytes()
        except OSError:
            logger.warning(f"静态资源读取失败: {path}")
            self._send_json(404, {"error": "资源不存在"})
            return
        self._send_bytes(200, body, _content_type(path))

    def _send_bytes(self, status: int, body: bytes, content_type: str) -> None:
        self._response_started = True
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        # 本地单用户服务，仍补齐基础安全头：禁止被嵌套进 iframe、禁止 MIME 嗅探、
        # 跨域时不带 Referer。页面自身另有 CSP meta 兜底。
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        # 一次连接一条请求：显式关闭，避免未读完的请求体污染下一条请求。
        self.close_connection = True
        if self.command != "HEAD":
            self.wfile.write(body)
            self.wfile.flush()

    # -- 便捷取用 -----------------------------------------------------
    def _service(self) -> WebService:
        return self.server.service  # type: ignore[attr-defined]

    def _static_dir(self) -> Path:
        return self.server.static_dir  # type: ignore[attr-defined]


class WebHTTPServer(ThreadingHTTPServer):
    """把 service 与 static_dir 挂在服务器上，handler 由 ``make_server`` 共享。"""

    daemon_threads = True
    # 不 join 处理线程：SSE 可能挂很久，退出时不能被它拖住。
    block_on_close = False
    allow_reuse_address = True

    def __init__(self, address: Tuple[str, int], service: WebService, static_dir: Path):
        self.service = service
        self.static_dir = Path(static_dir)
        super().__init__(address, WebRequestHandler)


def make_server(
    service: WebService,
    static_dir: Path,
    host: str = "127.0.0.1",
    port: int = 8765,
) -> ThreadingHTTPServer:
    """构造已绑定但未启动的服务器；调用方负责 ``serve_forever()``。"""
    return WebHTTPServer((host, port), service, static_dir)
