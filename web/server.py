#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
M3 · B/S 客户端网关（web/server.py）

一句话：浏览器只连这一个端口（8080）。它做两件事——
  1) 静态服务：把 web/ 下的页面（index.html / app.js / style.css / catalog.js）发出去；
  2) 接口路由：/api/* 按《接口契约 v1.1》的 6 个接口（含 v1.1 新增 discard）路由到后端，
     先做参数校验，再把 JSON 原样回给前端。

为什么只用标准库（答辩必问）：
  VM 上只有 python3（没有 pip3、不能装 Flask/FastAPI，磁盘只剩 ~600MB），
  标准库的 http.server + json + urllib 足够扛住 3 人演示，不需要装任何东西。

数据从哪来（答辩必问）：
  前端不连 MongoDB。真实模式下，本文件在进程内加载 M2 的 server/api_query.py 并调用它
  （对应契约 §5 的 MOCK=1 并行约定）；也可以用 API_UPSTREAM 反代到 M2 的独立 HTTP 服务。
  只有 MOCK=1（或真实后端尚不存在时自动降级）时，才用 web/mock_backend.py 这份"内存假后端"，
  页面顶部会明确标出"MOCK 演示数据"，不会把假数据装成真数据。

启动：
  python3 web/server.py --mock        # 不等 M2，直接跑（MOCK=1 也可，Windows 用 --mock 更省事）
  python3 web/server.py               # 自动探测：server/api_query.py -> 否则降级 MOCK 并提示
  API_UPSTREAM=http://127.0.0.1:8001 python3 web/server.py   # 反代到 M2 独立服务
  python3 web/server.py --port 8080 --host 0.0.0.0
"""
import argparse
import importlib.util as importlib_util
import json
import os
import re
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

WEB_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(WEB_DIR)
WEB_DIR_REAL = os.path.realpath(WEB_DIR)

MAX_BODY_BYTES = 64 * 1024       # 请求体上限：6 个接口里最大的也就几十字节
API_TIMEOUT_SEC = 15             # 反代模式下的上游超时
LOG_LIMIT_DEFAULT = 50
LOG_LIMIT_MAX = 200
ENHANCE_DELTA_MAX = 10

# 静态服务白名单：只发这几类文件。.py / .json / .md 一律 404（mock_backend.py、mock_data.json 不对外暴露）
STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}

# 路由表： (名字, 正则, 允许的方法)。路径是 URL 解码后的路径
ROUTES = [
    ("health",      re.compile(r"^/api/health$"),                   "GET"),
    ("characters",  re.compile(r"^/api/characters$"),               "GET"),
    ("class_stats", re.compile(r"^/api/class/stats$"),              "GET"),
    ("char_get",    re.compile(r"^/api/char/([^/]+)$"),             "GET"),
    ("enhance",     re.compile(r"^/api/char/([^/]+)/enhance$"),     "POST"),
    ("settle",      re.compile(r"^/api/char/([^/]+)/settle$"),      "POST"),
    ("discard",     re.compile(r"^/api/char/([^/]+)/discard$"),     "POST"),
    ("logs",        re.compile(r"^/api/logs/([^/]+)$"),             "GET"),
]


def log_line(msg):
    """Windows 控制台可能是 GBK，打印失败不能把服务弄崩。"""
    try:
        print(msg, flush=True)
    except Exception:
        pass


def now_iso():
    from datetime import datetime, timedelta, timezone
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)  # True/False 在 Python 里是 int，要排除


def err_payload(code, msg):
    return {"ok": False, "code": code, "msg": msg}


def validate_name(raw):
    """角色名：1–32 个字符，不含控制字符 / 斜杠 / 反斜杠，首尾不能有空白。返回 (name, 错误信息)。"""
    if not isinstance(raw, str) or not raw:
        return None, "角色名不能为空"
    if raw != raw.strip():
        return None, "角色名首尾不能有空白"
    if len(raw) > 32:
        return None, "角色名过长"
    for ch in raw:
        if ch in "/\\" or ord(ch) < 32 or ord(ch) == 127:
            return None, "角色名含非法字符"
    return raw, None


# ============================================================================
# 后端适配层：同一套 5 个方法，三种后端（MOCK / 进程内 api_query / HTTP 反代）
# ============================================================================
class MockBackendAdapter:
    """MOCK=1 或自动降级时使用；实现见 web/mock_backend.py。"""

    def __init__(self, mock, mode):
        self._mock = mock
        self.mode = mode  # "mock" | "mock-fallback"

    @property
    def label(self):
        if self.mode == "mock":
            return "MOCK 模式（内存假后端，不连 MongoDB；数据取自 gen_chars.py 真实输出）"
        return "降级 MOCK（%s）" % (self._mock.fallback_reason or "未探测到真实后端")

    @property
    def fallback_reason(self):
        return self._mock.fallback_reason

    def list_characters(self):
        return self._mock.list_characters()

    def get_char(self, name):
        return self._mock.get_char(name)

    def enhance(self, name, instance_id, delta):
        return self._mock.enhance(name, instance_id, delta)

    def settle(self, name, template_id, version):
        return self._mock.settle(name, template_id, version)

    def discard(self, name, instance_id, version):
        return self._mock.discard(name, instance_id, version)

    def class_stats(self):
        return self._mock.class_stats()

    def logs(self, name, limit):
        return self._mock.logs(name, limit)


class ModuleBackend:
    """进程内调用 M2 的 server/api_query.py（真实模式）。

    兼容两种入口（M2 二选一即可，不用改我们这边）：
      A) 推荐：handle_api(method, path, query, body) -> (http_status, payload)
               method="GET"/"POST"；path 是解码后的完整路径如 "/api/char/影歌"；
               query 是 dict[str, str]（同名参数取最后一个）；POST 的 body 是 dict。
      B) 六个函数：get_char(name) / enhance(name, instance_id, delta) /
               settle(name, template_id, version) / discard(name, instance_id, version) /
               class_stats() / logs(name, limit)
         返回值统一为 (http_status, payload) 或 payload dict（ok=true 视作 200）。
    """

    mode = "live"

    def __init__(self, mod, origin):
        self.mod = mod
        self.origin = origin

    @property
    def label(self):
        return "真实后端：进程内调用 server/api_query.py"

    @staticmethod
    def _norm(res):
        if isinstance(res, tuple) and len(res) == 2 and isinstance(res[0], int):
            return res[0], res[1]
        if isinstance(res, dict):
            return (200 if res.get("ok", False) else 500), res
        raise TypeError("api_query 返回值必须是 (status, payload) 或 payload dict")

    def _entry(self):
        for fn_name in ("handle_api", "dispatch"):
            fn = getattr(self.mod, fn_name, None)
            if callable(fn):
                return fn
        return None

    def _call(self, method, path, query, body, fn_name, *args):
        entry = self._entry()
        if entry is not None:
            return self._norm(entry(method, path, query, body))
        fn = getattr(self.mod, fn_name, None)
        if callable(fn):
            return self._norm(fn(*args))
        raise LookupError("server/api_query.py 里既没有 handle_api/dispatch，也没有 %s()" % fn_name)

    def list_characters(self):
        return self._call("GET", "/api/characters", {}, None, "list_characters")

    def get_char(self, name):
        # 与类文档一致：传给 api_query 的 path 是 URL 解码后的完整路径
        return self._call("GET", "/api/char/" + name, {}, None, "get_char", name)

    def enhance(self, name, instance_id, delta):
        body = {"instance_id": instance_id, "delta": delta}
        return self._call("POST", "/api/char/%s/enhance" % name, {}, body,
                          "enhance", name, instance_id, delta)

    def settle(self, name, template_id, version):
        body = {"instance_id": template_id, "version": version}
        return self._call("POST", "/api/char/%s/settle" % name, {}, body,
                          "settle", name, template_id, version)

    def discard(self, name, instance_id, version):
        body = {"instance_id": instance_id, "version": version}
        return self._call("POST", "/api/char/%s/discard" % name, {}, body,
                          "discard", name, instance_id, version)

    def class_stats(self):
        return self._call("GET", "/api/class/stats", {}, None, "class_stats")

    def logs(self, name, limit):
        return self._call("GET", "/api/logs/" + name, {"limit": str(limit)}, None,
                          "logs", name, limit)


class UpstreamBackend:
    """把 /api/* 反向代理到 M2 的独立 HTTP 服务（M2 若把 api_query.py 写成 http.server 就走这条）。"""

    mode = "live"

    def __init__(self, base):
        self.base = base.rstrip("/")

    @property
    def label(self):
        return "真实后端：反向代理 -> %s" % self.base

    def _req(self, method, path, body=None):
        url = self.base + path
        headers = {"Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=API_TIMEOUT_SEC) as resp:
                raw = resp.read()
                return resp.status, json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                return exc.code, json.loads(raw.decode("utf-8"))
            except Exception:
                return 500, err_payload("INTERNAL", "上游返回非 JSON（HTTP %d）" % exc.code)
        except Exception as exc:
            return 500, err_payload("INTERNAL", "上游接口不可达：%s" % exc)

    def list_characters(self):
        return self._req("GET", "/api/characters")

    def get_char(self, name):
        return self._req("GET", "/api/char/" + urllib.parse.quote(name))

    def enhance(self, name, instance_id, delta):
        return self._req("POST", "/api/char/%s/enhance" % urllib.parse.quote(name),
                         {"instance_id": instance_id, "delta": delta})

    def settle(self, name, template_id, version):
        return self._req("POST", "/api/char/%s/settle" % urllib.parse.quote(name),
                         {"instance_id": template_id, "version": version})

    def discard(self, name, instance_id, version):
        return self._req("POST", "/api/char/%s/discard" % urllib.parse.quote(name),
                         {"instance_id": instance_id, "version": version})

    def class_stats(self):
        return self._req("GET", "/api/class/stats")

    def logs(self, name, limit):
        return self._req("GET", "/api/logs/%s?limit=%d" % (urllib.parse.quote(name), limit))


def resolve_backend(force_mock, upstream):
    """决定这次启动用哪个后端。返回 (backend, mode, 说明)。"""
    if force_mock:
        mock = MockBackend()
        return MockBackendAdapter(mock, "mock"), "mock", "MOCK 模式（内存假后端，不连 MongoDB）"
    if upstream:
        return UpstreamBackend(upstream), "live", "反向代理 -> %s" % upstream

    api_py = os.path.join(ROOT, "server", "api_query.py")
    reason = "未找到 server/api_query.py（M2 尚未提交）"
    if os.path.isfile(api_py):
        try:
            spec = importlib_util.spec_from_file_location("api_query", api_py)
            mod = importlib_util.module_from_spec(spec)
            sys.modules["api_query"] = mod
            spec.loader.exec_module(mod)
            has_entry = any(callable(getattr(mod, n, None)) for n in ("handle_api", "dispatch", "get_char"))
            if has_entry:
                return ModuleBackend(mod, api_py), "live", "进程内调用 server/api_query.py"
            reason = "server/api_query.py 里没找到 handle_api / dispatch / get_char 入口"
        except Exception as exc:
            reason = "加载 server/api_query.py 失败：%s" % exc
    mock = MockBackend(fallback_reason=reason)
    return MockBackendAdapter(mock, "mock-fallback"), "mock-fallback", "自动降级 MOCK（%s）" % reason


# ============================================================================
# HTTP 处理器
# ============================================================================
class Handler(BaseHTTPRequestHandler):
    server_version = "db-course-web/1.0"
    protocol_version = "HTTP/1.1"
    # 让 BaseHTTPRequestHandler 自带的 stderr 日志安静点，我们自己打一行简洁的
    def log_message(self, fmt, *args):
        pass

    # ---------- 方法入口 ----------
    def do_GET(self):
        self._dispatch("GET")

    def do_HEAD(self):
        self._dispatch("HEAD")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def do_PATCH(self):
        self._dispatch("PATCH")

    def do_OPTIONS(self):
        self._dispatch("OPTIONS")

    def _dispatch(self, method):
        t0 = time.perf_counter()
        status = 500
        try:
            split = urllib.parse.urlsplit(self.path)
            if split.path == "/api" or split.path.startswith("/api/"):
                status = self._handle_api(method, split)
            else:
                status = self._handle_static(method, split)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            status = 499  # 客户端提前断开，不算服务端错误
        except Exception as exc:  # 兜底：任何没预料到的异常都必须回一个合法 JSON，不能让连接裸断
            log_line("[ERROR] %s %s -> %s" % (method, self.path, traceback.format_exc()))
            try:
                status = self._send_json(500, err_payload("INTERNAL", "服务器内部错误：%s" % exc))
            except Exception:
                status = 500
        ms = (time.perf_counter() - t0) * 1000.0
        log_line("%s  %-4s %-46s -> %s  %.1fms" % (now_iso()[11:19], method, self._display_path(), status, ms))

    def _display_path(self):
        try:
            p = urllib.parse.unquote(self.path)
            return p if len(p) <= 46 else p[:43] + "..."
        except Exception:
            return "-"

    # ---------- 发送工具 ----------
    def _send_bytes(self, status, body, content_type, extra_headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        return status

    def _send_json(self, status, payload, extra_headers=None):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        return self._send_bytes(status, body, "application/json; charset=utf-8", extra_headers)

    # ---------- 静态文件 ----------
    def _handle_static(self, method, split):
        if method not in ("GET", "HEAD"):
            return self._send_json(405, err_payload("METHOD_NOT_ALLOWED", "静态资源只支持 GET/HEAD"),
                                   {"Allow": "GET, HEAD"})
        raw = urllib.parse.unquote(split.path)
        if raw in ("", "/"):
            raw = "/index.html"
        # 目录穿越防护（4 层）：
        #  1) 拒绝 NUL / 反斜杠 / 任何 .. 或隐藏文件（.gitignore 等）
        #  2) 只允许 web/ 下的一层文件名，出现子路径直接 404
        #  3) 扩展名白名单，.py/.json/.md 不对外
        #  4) realpath 之后再确认父目录就是 WEB_DIR（防符号链接逃逸）
        if "\x00" in raw or "\\" in raw:
            return self._not_found_text()
        rel = raw[1:] if raw.startswith("/") else raw
        if (not rel) or ("/" in rel) or rel in (".", "..") or rel.startswith(".") or ".." in rel:
            return self._not_found_text()
        ext = os.path.splitext(rel)[1].lower()
        ctype = STATIC_TYPES.get(ext)
        if not ctype:
            return self._not_found_text()
        full = os.path.realpath(os.path.join(WEB_DIR, rel))
        if os.path.normcase(os.path.dirname(full)) != os.path.normcase(WEB_DIR_REAL) or not os.path.isfile(full):
            return self._not_found_text()
        try:
            with open(full, "rb") as f:
                data = f.read()
        except OSError:
            return self._not_found_text()
        return self._send_bytes(200, data, ctype)

    def _not_found_text(self):
        return self._send_bytes(404, b"404 Not Found\n", "text/plain; charset=utf-8")

    # ---------- /api/* ----------
    def _handle_api(self, method, split):
        decoded_path = urllib.parse.unquote(split.path)
        query = {}
        for k, vals in urllib.parse.parse_qs(split.query, keep_blank_values=True).items():
            query[k] = vals[-1] if vals else ""
        backend = self.server.backend

        matched = None
        for name, pattern, allowed in ROUTES:
            m = pattern.match(decoded_path)
            if m:
                matched = (name, m, allowed)
                break
        if not matched:
            return self._send_json(404, err_payload("NOT_FOUND", "接口不存在：%s" % decoded_path))

        route, m, allowed = matched
        if method != allowed:
            return self._send_json(405, err_payload("METHOD_NOT_ALLOWED",
                                                    "该接口只支持 %s" % allowed),
                                   {"Allow": allowed})

        try:
            # ----- GET /api/health（演示台自检：前端用它显示"当前是 MOCK 还是真实库"）-----
            if route == "health":
                mode = getattr(backend, "mode", "live")
                data = {
                    "mode": mode,
                    "mock": mode.startswith("mock"),
                    "backend": backend.label,
                    "contract": "v1.1",
                    "time": now_iso(),
                }
                if mode == "mock-fallback":
                    data["reason"] = getattr(backend, "fallback_reason", None) or ""
                return self._send_json(200, {"ok": True, "data": data})

            # ----- GET /api/characters（角色选择器）-----
            if route == "characters":
                status, payload = backend.list_characters()
                return self._send_json(status, payload)

            # ----- GET /api/class/stats（F3）-----
            if route == "class_stats":
                status, payload = backend.class_stats()
                return self._send_json(status, payload)

            # ----- 需要角色名的三个接口 -----
            name, name_err = validate_name(m.group(1))
            if name_err:
                return self._send_json(400, err_payload("BAD_PARAM", name_err))

            # ----- GET /api/char/<name>（F1）-----
            if route == "char_get":
                status, payload = backend.get_char(name)
                return self._send_json(status, payload)

            # ----- GET /api/logs/<name>?limit=（F7）-----
            if route == "logs":
                limit_raw = query.get("limit")
                if limit_raw is None or limit_raw == "":
                    limit = LOG_LIMIT_DEFAULT
                else:
                    try:
                        limit = int(limit_raw)
                    except ValueError:
                        return self._send_json(400, err_payload("BAD_PARAM", "limit 必须为整数"))
                    if limit < 1:
                        return self._send_json(400, err_payload("BAD_PARAM", "limit 必须 >= 1"))
                    if limit > LOG_LIMIT_MAX:
                        limit = LOG_LIMIT_MAX  # 契约：超过按 200 处理，不报错
                status, payload = backend.logs(name, limit)
                return self._send_json(status, payload)

            # ----- 下面是两个 POST：先读并校验 JSON body -----
            body, body_err = self._read_json_body()
            if body_err:
                return self._send_json(400, err_payload("BAD_PARAM", body_err))

            # ----- POST /api/char/<name>/enhance（F2）-----
            if route == "enhance":
                instance_id = body.get("instance_id")
                if not isinstance(instance_id, str) or not instance_id.strip():
                    return self._send_json(400, err_payload("BAD_PARAM", "instance_id 必填且必须是字符串"))
                if len(instance_id) > 64:
                    return self._send_json(400, err_payload("BAD_PARAM", "instance_id 过长"))
                delta = body.get("delta")
                if not is_int(delta):
                    return self._send_json(400, err_payload("BAD_PARAM", "delta 必填且必须为整数"))
                if delta == 0:
                    return self._send_json(400, err_payload("BAD_PARAM", "delta 不能为 0"))
                if abs(delta) > ENHANCE_DELTA_MAX:
                    return self._send_json(400, err_payload("BAD_PARAM",
                                                            "delta 超出范围（-%d..%d）" % (ENHANCE_DELTA_MAX, ENHANCE_DELTA_MAX)))
                status, payload = backend.enhance(name, instance_id.strip(), delta)
                return self._send_json(status, payload)

            # ----- POST /api/char/<name>/settle（F5 + F6）-----
            if route == "settle":
                template_id = body.get("instance_id")  # 契约：这里的 instance_id 传的是模板 id
                if not isinstance(template_id, str) or not template_id.strip():
                    return self._send_json(400, err_payload("BAD_PARAM", "instance_id 必填且必须是模板 id 字符串"))
                if len(template_id) > 64:
                    return self._send_json(400, err_payload("BAD_PARAM", "instance_id 过长"))
                version = body.get("version")
                if not is_int(version):
                    return self._send_json(400, err_payload("BAD_PARAM", "version 必填且必须为整数"))
                if version < 0:
                    return self._send_json(400, err_payload("BAD_PARAM", "version 不能为负数"))
                status, payload = backend.settle(name, template_id.strip(), version)
                return self._send_json(status, payload)

            # ----- POST /api/char/<name>/discard（v1.1 新增：删除一件装备，实例 id）-----
            if route == "discard":
                instance_id = body.get("instance_id")  # 这里是背包里的实例 id（不是模板 id）
                if not isinstance(instance_id, str) or not instance_id.strip():
                    return self._send_json(400, err_payload("BAD_PARAM", "instance_id 必填且必须是实例 id 字符串"))
                if len(instance_id) > 64:
                    return self._send_json(400, err_payload("BAD_PARAM", "instance_id 过长"))
                version = body.get("version")
                if not is_int(version):
                    return self._send_json(400, err_payload("BAD_PARAM", "version 必填且必须为整数"))
                if version < 0:
                    return self._send_json(400, err_payload("BAD_PARAM", "version 不能为负数"))
                status, payload = backend.discard(name, instance_id.strip(), version)
                return self._send_json(status, payload)

            return self._send_json(404, err_payload("NOT_FOUND", "接口不存在：%s" % decoded_path))
        except Exception as exc:
            log_line("[ERROR] api %s: %s" % (decoded_path, traceback.format_exc()))
            return self._send_json(500, err_payload("INTERNAL", "服务器内部错误：%s" % exc))

    def _read_json_body(self):
        """读请求体并解析 JSON 对象。返回 (dict, None) 或 (None, 错误说明)。"""
        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            return None, "缺少请求体（需要 Content-Length + JSON 对象）"
        try:
            n = int(raw_len)
        except ValueError:
            return None, "Content-Length 不合法"
        if n <= 0:
            return None, "请求体为空，需要 JSON 对象"
        if n > MAX_BODY_BYTES:
            self.close_connection = True  # 不读完就直接回，避免大请求占着连接
            return None, "请求体过大（上限 %d 字节）" % MAX_BODY_BYTES
        raw = self.rfile.read(n)
        if len(raw) != n:
            self.close_connection = True
            return None, "请求体读取不完整"
        try:
            obj = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return None, "请求体不是合法的 UTF-8 JSON"
        if not isinstance(obj, dict):
            return None, "请求体必须是 JSON 对象"
        return obj, None


class AppServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr, handler, backend):
        super().__init__(addr, handler)
        self.backend = backend


# ============================================================================
# 入口
# ============================================================================
def main():
    parser = argparse.ArgumentParser(description="M3 B/S 演示台网关：静态页面 + /api 路由（只用标准库）")
    parser.add_argument("--mock", action="store_true", help="强制 MOCK 模式：不连库，用内存假后端（等价 MOCK=1）")
    parser.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"), help="监听地址，默认 0.0.0.0")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8080")), help="监听端口，默认 8080")
    parser.add_argument("--upstream", default=os.environ.get("API_UPSTREAM", ""),
                        help="反代到 M2 独立 HTTP 服务，如 http://127.0.0.1:8001")
    args = parser.parse_args()

    # 兼容契约里写的 MOCK=1 环境变量写法（Git Bash / Linux）
    env_mock = os.environ.get("MOCK", "").strip().lower() in ("1", "true", "yes", "on")
    force_mock = bool(args.mock or env_mock)

    backend, mode, desc = resolve_backend(force_mock, args.upstream.strip())
    # 延迟 import，避免 MOCK 模式依赖 mock_backend 的加载顺序问题
    try:
        server = AppServer((args.host, args.port), Handler, backend)
    except OSError as exc:
        log_line("[启动失败] 无法监听 %s:%d -> %s" % (args.host, args.port, exc))
        log_line("        端口被占用？换一个：python3 web/server.py --port 8081")
        sys.exit(1)

    log_line("=" * 66)
    log_line(" MMORPG 角色装备演示台 · M3 网关 (web/server.py)")
    log_line(" 数据源 : [%s] %s" % (mode, desc))
    log_line(" 监听   : http://%s:%d" % (args.host, args.port))
    log_line(" 本机   : http://127.0.0.1:%d" % args.port)
    log_line(" 路径   : 静态=%s  (只放行 html/css/js/svg/png/ico)" % WEB_DIR)
    log_line(" 提示   : 永远用 IP，不要写 localhost；Ctrl+C 停止")
    log_line("=" * 66)
    if mode == "mock":
        log_line(" [MOCK] 页面顶部会显示「MOCK 演示数据」；核对真实数据请去掉 --mock / MOCK=1")
    try:
        server.serve_forever(poll_interval=0.4)
    except KeyboardInterrupt:
        log_line("\n[停止] 收到 Ctrl+C，正在关闭...")
    finally:
        server.server_close()


if __name__ == "__main__":
    try:
        from mock_backend import MockBackend  # noqa: E402  （与 server.py 同目录，直接运行时在 sys.path 里）
    except Exception:
        # 以 `python3 -m web.server` 之类方式运行时，补一下路径
        sys.path.insert(0, WEB_DIR)
        from mock_backend import MockBackend  # noqa: E402

    main()
