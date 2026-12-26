"""本地 HTTP 服务：静态前端 + JSON API（仅标准库）。

启动：``python run.py``（默认 127.0.0.1:8787）。
本模块也可被测试直接导入：``create_server(port=0)`` 获取随机端口。

V3：Cookie 会话 + CSRF + API Key Bearer 鉴权、RBAC、社区、钱包、文档导入、
AI 执行 / Bridge / MCP、管理后台。
"""

from __future__ import annotations

import base64
import binascii
import hmac
import json
import os
import sys
import traceback
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlsplit

from . import assistant, auth, billing, community, errors, executor, intake, llm, presenter, rbac, seed
from .errors import ApiError
from .orchestrator import Orchestrator
from .store import Store

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
MAX_BODY = 12 * 1024 * 1024

MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".map": "application/json; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".pdf": "application/pdf",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".drawio": "application/xml; charset=utf-8",
    ".mmd": "text/plain; charset=utf-8",
}

SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


class _Download(Exception):
    """内部信号：直接返回二进制附件，而不是 JSON。"""

    def __init__(
        self,
        data: bytes,
        content_type: str,
        filename: str,
        fallback: str,
        *,
        inline: bool = False,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(filename)
        self.data = data
        self.content_type = content_type
        self.filename = filename
        self.fallback = fallback
        self.inline = inline
        self.headers = headers or {}


class _Html(Exception):
    """内部信号：直接返回 HTML 页面（OAuth 沙箱确认页 / 支付沙箱页）。"""

    def __init__(self, html: str, status: int = 200) -> None:
        super().__init__("html")
        self.html = html
        self.status = status


def _content_disposition(filename: str, fallback: str, inline: bool = False) -> str:
    quoted = quote(filename, safe="")
    safe = fallback or "download.bin"
    safe = "".join(ch for ch in safe if ch.isascii() and ch not in '"\\\r\n')
    kind = "inline" if inline else "attachment"
    return f"{kind}; filename=\"{safe}\"; filename*=UTF-8''{quoted}"


def _pct(rate: float) -> str:
    return f"{rate:.1f}%"


class Handler(BaseHTTPRequestHandler):
    server_version = "ZhichengWorkshop/3.0"
    protocol_version = "HTTP/1.1"

    # ---------------------------------------------------------------- helpers
    @property
    def server_ref(self) -> "WorkshopServer":
        return self.server  # type: ignore[return-value]

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        if getattr(self.server, "quiet", False):
            return
        sys.stderr.write(f"[zhicheng] {self.address_string()} - {fmt % args}\n")

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        extra: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        extra = {"Cache-Control": "no-store"}
        for key, value in getattr(self, "_pending_headers", []):
            extra[key] = value
        self._send_bytes(status, body, "application/json; charset=utf-8", extra)

    def _send_error(self, err: ApiError) -> None:
        self._send_json(err.status, err.to_dict())

    def _read_json(self) -> dict:
        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            return {}
        try:
            length = int(raw_len)
        except ValueError:
            raise ApiError("BAD_REQUEST", "Content-Length 非法", 400) from None
        if length < 0:
            raise ApiError("BAD_REQUEST", "Content-Length 非法", 400)
        if length > MAX_BODY:
            raise ApiError("PAYLOAD_TOO_LARGE", "请求体过大（上限 12 MB）", 413)
        data = self.rfile.read(length) if length else b""
        if not data.strip():
            return {}
        try:
            parsed = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError("BAD_JSON", "请求体不是合法的 JSON", 400) from None
        if not isinstance(parsed, dict):
            raise ApiError("VALIDATION_ERROR", "请求体必须是 JSON 对象", 400)
        return parsed

    # ---------------------------------------------------------------- cookies
    def _cookie_token(self) -> str:
        raw = self.headers.get("Cookie") or ""
        if not raw:
            return ""
        try:
            jar = SimpleCookie()
            jar.load(raw)
            morsel = jar.get(auth.SESSION_COOKIE_NAME)
            return morsel.value if morsel is not None else ""
        except Exception:  # noqa: BLE001
            return ""

    def _set_cookie(self, token: str) -> None:
        max_age = auth.SESSION_TTL_DAYS * 86400
        parts = [
            f"{auth.SESSION_COOKIE_NAME}={token}",
            "Path=/",
            "HttpOnly",
            "SameSite=Lax",
            f"Max-Age={max_age}",
        ]
        if os.environ.get("ZC_COOKIE_SECURE", "").strip().lower() in ("1", "true", "yes"):
            parts.append("Secure")
        self._pending_headers.append(("Set-Cookie", "; ".join(parts)))

    def _clear_cookie(self) -> None:
        self._pending_headers.append(
            (
                "Set-Cookie",
                f"{auth.SESSION_COOKIE_NAME}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0",
            )
        )

    # ---------------------------------------------------------------- dispatch
    def do_GET(self) -> None:  # noqa: N802
        self._handle("GET")

    def do_HEAD(self) -> None:  # noqa: N802
        self._handle("HEAD")

    def do_POST(self) -> None:  # noqa: N802
        self._handle("POST")

    def do_PATCH(self) -> None:  # noqa: N802
        self._handle("PATCH")

    def do_PUT(self) -> None:  # noqa: N802
        self._handle("PUT")

    def do_DELETE(self) -> None:  # noqa: N802
        self._handle("DELETE")

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._send_bytes(204, b"", "text/plain; charset=utf-8", {"Allow": "GET, HEAD, POST, PATCH, PUT, DELETE, OPTIONS"})

    def _handle(self, method: str) -> None:
        parsed = urlsplit(self.path)
        try:
            path = unquote(parsed.path)
        except Exception:
            self._send_error(ApiError("BAD_REQUEST", "非法路径", 400))
            return

        if path.startswith("/api"):
            self._handle_api(method, path)
            return
        if method in ("GET", "HEAD"):
            self._handle_static(path)
            return
        self._send_error(ApiError("METHOD_NOT_ALLOWED", "不支持的请求方法", 405))

    def _handle_api(self, method: str, path: str) -> None:
        self._pending_headers: list[tuple[str, str]] = []
        try:
            body = self._read_json() if method in ("POST", "PATCH", "PUT") else {}
            status, payload = self._route(method, path, body)
            self._send_json(status, payload)
        except _Download as dl:
            try:
                headers = {
                    "Content-Disposition": _content_disposition(dl.filename, dl.fallback, dl.inline),
                    "Cache-Control": "no-store",
                    **dl.headers,
                }
                self._send_bytes(200, dl.data, dl.content_type, headers)
            except Exception:
                traceback.print_exc()
                self._send_error(ApiError("INTERNAL", "下载失败", 500))
        except _Html as page:
            try:
                self._send_bytes(
                    page.status,
                    page.html.encode("utf-8"),
                    "text/html; charset=utf-8",
                    {
                        "Cache-Control": "no-store",
                        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; script-src 'unsafe-inline'; connect-src 'self'; form-action 'self'; base-uri 'none'",
                    },
                )
            except Exception:
                traceback.print_exc()
                self._send_error(ApiError("INTERNAL", "页面渲染失败", 500))
        except ApiError as err:
            self._send_error(err)
        except Exception:
            traceback.print_exc()
            self._send_error(ApiError("INTERNAL", "服务内部错误，请稍后重试", 500))

    # ---------------------------------------------------------------- auth
    def _base_url(self) -> str:
        host = (self.headers.get("Host") or "").strip()
        if not host:
            host = f"127.0.0.1:{self.server.server_address[1]}"
        proto = (self.headers.get("X-Forwarded-Proto") or "http").strip() or "http"
        if proto not in ("http", "https"):
            proto = "http"
        return f"{proto}://{host}"

    def _resolve_auth(self, store: Store) -> dict[str, Any]:
        """解析 Cookie 会话或 API Key；返回 {user, via, token, csrf, session_id, bearer_present, bad_bearer}。"""
        result: dict[str, Any] = {
            "user": None,
            "via": "anon",
            "token": "",
            "csrf": None,
            "session_id": None,
            "bearer_present": False,
            "bad_bearer": False,
        }
        bearer = ""
        auth_header = (self.headers.get("Authorization") or "").strip()
        if auth_header.lower().startswith("bearer "):
            bearer = auth_header[7:].strip()
        if not bearer:
            bearer = (self.headers.get("X-API-Key") or "").strip()
        if bearer:
            result["bearer_present"] = True
            api_user = billing.authenticate_api_key(store, bearer)
            if api_user:
                result.update(
                    {
                        "user": api_user,
                        "via": "api_key",
                        "token": bearer,
                        "bad_bearer": False,
                    }
                )
                return result
            result["bad_bearer"] = True
            return result

        token = self._cookie_token()
        if token:
            sess = auth.get_session(store, token)
            if sess:
                result.update(
                    {
                        "user": sess["user"],
                        "via": "cookie",
                        "token": token,
                        "csrf": sess.get("csrf"),
                        "session_id": sess.get("session_id"),
                    }
                )
        return result

    def _csrf_header(self) -> str:
        return (self.headers.get("X-ZC-CSRF") or "").strip()

    def _auth_info(self, a: dict[str, Any]) -> dict[str, Any]:
        user = a.get("user")
        return {
            "required": True,
            "authenticated": bool(user),
            "sandbox": auth.sandbox_enabled(),
            "csrf_token": a.get("csrf") if a.get("via") == "cookie" else None,
            "login_methods": ["password", "code", "oauth"],
            "oauth_providers": auth.oauth_providers_config(),
            "via": a.get("via", "anon"),
        }

    def _require_user(self, a: dict[str, Any]) -> dict[str, Any]:
        user = a.get("user")
        if not user:
            if a.get("bad_bearer"):
                raise ApiError("UNAUTHENTICATED", "API Key 无效或已吊销，请重新登录", 401)
            raise ApiError("UNAUTHENTICATED", "请先登录", 401)
        return user

    def _require_cookie_or_admin(self, a: dict[str, Any], what: str = "此操作") -> dict[str, Any]:
        user = self._require_user(a)
        if a.get("via") != "cookie" and not rbac.is_admin(user):
            raise ApiError("FORBIDDEN", f"{what}需要登录会话，API Key 不支持", 403)
        return user

    def _require_admin(self, a: dict[str, Any]) -> dict[str, Any]:
        user = self._require_user(a)
        if not rbac.is_admin(user):
            raise ApiError("FORBIDDEN", "仅管理员可访问", 403)
        return user

    def _require_scope(self, a: dict[str, Any], user: dict[str, Any], scope: str = "read") -> None:
        self._require_user(a)
        rbac.require_scope(user, scope)

    # ---------------------------------------------------------------- route
    def _route(self, method: str, path: str, body: dict) -> tuple[int, Any]:
        parts = [p for p in path.split("/") if p]
        if not parts or parts[0] != "api":
            raise ApiError("NOT_FOUND", "接口不存在", 404)

        store = Store(self.server_ref.db_path)
        self._active_store = store
        query = parse_qs(urlsplit(self.path).query)
        try:
            orch = Orchestrator(store)
            a = self._resolve_auth(store)
            user = a.get("user")
            anon = not user
            rest = parts[1:]
            q = lambda key, default="": (query.get(key) or [default])[0]  # noqa: E731

            # ---------- 公开接口 ----------
            if rest == ["health"]:
                self._require_method(method, "GET")
                return 200, presenter.health(store)

            if rest == ["meta"]:
                self._require_method(method, "GET")
                su = None
                if user:
                    try:
                        su = auth.self_user(store, user)
                    except Exception:  # noqa: BLE001
                        su = None
                return 200, presenter.meta(auth_info=self._auth_info(a), self_user=su)

            if rest == ["auth", "config"]:
                self._require_method(method, "GET")
                return 200, self._auth_config()

            # 认证写接口（CSRF 豁免，因为会话尚未建立）
            if rest == ["auth", "send-code"]:
                self._require_method(method, "POST")
                return 200, auth.request_code(store, body.get("channel"), body.get("target"), body.get("purpose", "login"))

            if rest == ["auth", "register"]:
                self._require_method(method, "POST")
                u = auth.register_user(store, body)
                sess = auth.create_session(store, u["id"], self._ua())
                self._set_cookie(sess["token"])
                return 201, {
                    "user": auth.self_user(store, u),
                    "csrf_token": sess["csrf"],
                    "auth": {"via": "cookie"},
                }

            if rest == ["auth", "login"]:
                self._require_method(method, "POST")
                u = auth.login_password(store, body.get("account"), body.get("password"))
                sess = auth.create_session(store, u["id"], self._ua())
                self._set_cookie(sess["token"])
                return 200, {
                    "user": auth.self_user(store, u),
                    "csrf_token": sess["csrf"],
                    "auth": {"via": "cookie"},
                }

            if rest == ["auth", "code-login"]:
                self._require_method(method, "POST")
                u, created = auth.login_code(
                    store, body.get("channel"), body.get("target"), body.get("code")
                )
                sess = auth.create_session(store, u["id"], self._ua())
                self._set_cookie(sess["token"])
                return 200, {
                    "user": auth.self_user(store, u),
                    "csrf_token": sess["csrf"],
                    "created": bool(created),
                    "auth": {"via": "cookie"},
                }

            if rest == ["auth", "logout"]:
                self._require_method(method, "POST")
                self._clear_cookie()
                token = self._cookie_token()
                if token:
                    auth.delete_session(store, token)
                return 200, {"ok": True}

            if rest == ["auth", "oauth", "start"]:
                self._require_method(method, "POST")
                return 200, auth.oauth_start(store, body.get("provider"), self._base_url())

            if rest == ["auth", "oauth", "poll"]:
                self._require_method(method, "GET")
                return 200, auth.oauth_poll(store, q("state"))

            if rest == ["auth", "oauth", "sandbox"]:
                self._require_method(method, "GET")
                raise _Html(auth.oauth_sandbox_page(store, q("state")))

            if rest == ["auth", "oauth", "sandbox", "confirm"]:
                self._require_method(method, "POST")
                return 200, auth.oauth_sandbox_confirm(store, body.get("state"))

            if rest == ["auth", "oauth", "exchange"]:
                self._require_method(method, "POST")
                res = auth.oauth_exchange(store, body.get("state"), self._ua())
                sess = res["session"]
                self._set_cookie(sess["token"])
                return 200, {
                    "user": auth.self_user(store, res["user"]),
                    "csrf_token": sess["csrf"],
                    "auth": {"via": "cookie"},
                }

            if rest == ["auth", "oauth", "callback"]:
                self._require_method(method, "GET")
                provider = q("provider")
                res = auth.oauth_callback(store, provider or None, q("code"), q("state"), self._base_url())
                return 200, res

            if rest == ["payments", "sandbox"]:
                self._require_method(method, "GET")
                raise _Html(self._payment_sandbox_page(store, q("order_id")))

            if rest == ["payments", "sandbox", "confirm"]:
                self._require_method(method, "POST")
                return 200, billing.confirm_order_paid(
                    store, body.get("order_id"), provider="sandbox", txn=str(body.get("txn_id") or "")
                )

            if len(rest) == 3 and rest[0] == "payments" and rest[1] == "callback":
                self._require_method(method, "POST")
                provider = rest[2]
                txn = body.get("txn_id") or body.get("transaction_id") or ""
                return 200, billing.confirm_order_paid(
                    store, body.get("order_id"), provider=provider, txn=str(txn)
                )

            if rest == ["community", "showcases"]:
                self._require_method(method, "GET")
                try:
                    page = int(q("page", "1") or "1")
                except ValueError:
                    page = 1
                try:
                    limit = int(q("limit", "12") or "12")
                except ValueError:
                    limit = 12
                result = community.list_showcases(
                    store,
                    viewer=user,
                    q=q("q"),
                    tag=q("tag"),
                    sort=q("sort", "stars") or "stars",
                    page=max(1, page),
                    limit=max(1, min(50, limit)),
                    mine=q("mine") in ("1", "true", "yes"),
                    visibility=(q("visibility") or None),
                )
                return 200, result

            if len(rest) == 3 and rest[0] == "community" and rest[1] == "showcases" and method == "GET":
                return 200, community.get_showcase(store, rest[2], viewer=user)

            if len(rest) == 3 and rest[0] == "community" and rest[1] == "assets":
                self._require_method(method, "GET")
                found = community.get_asset(store, rest[2], viewer=user)
                asset = found["asset"]
                try:
                    data = Path(found["path"]).read_bytes()
                except OSError:
                    raise ApiError("NOT_FOUND", "附件文件已丢失", 404) from None
                mime = asset.get("mime") or "application/octet-stream"
                inline = bool(asset.get("inline"))
                raise _Download(
                    data,
                    mime,
                    asset.get("filename") or "attachment",
                    "attachment.bin",
                    inline=inline,
                    headers={"Content-Security-Policy": "sandbox"},
                )

            # ---------- 会话 / 账户 ----------
            if rest == ["auth", "me"]:
                if method in ("GET", "HEAD"):
                    u = self._require_user(a)
                    return 200, self._me_payload(store, a, u)
                if method == "PATCH":
                    self._require_csrf(a)
                    u = self._require_user(a)
                    updated = auth.update_self(store, u["id"], body)
                    return 200, {"user": updated}
                self._require_method(method, "GET")

            if rest == ["auth", "sessions"]:
                self._require_method(method, "GET")
                u = self._require_user(a)
                self._require_scope(a, u, "read")
                return 200, {"items": auth.list_sessions(store, u["id"], a.get("token") if a.get("via") == "cookie" else None)}

            if len(rest) == 3 and rest[0] == "auth" and rest[1] == "sessions":
                self._require_method(method, "DELETE")
                self._require_csrf(a)
                u = self._require_cookie_or_admin(a, "会话管理")
                auth.revoke_session(store, u["id"], rest[2])
                return 200, {"ok": True}

            # ---------- 文档导入 ----------
            if rest == ["intake", "analyze"]:
                self._require_method(method, "POST")
                self._require_user(a)
                self._require_scope(a, a["user"], "read")
                filename, raw = self._decode_intake(body)
                return 200, intake.analyze(filename, raw)

            # ---------- 项目 ----------
            if rest == ["projects"]:
                if method in ("GET", "HEAD"):
                    u = self._require_user(a)
                    self._require_scope(a, u, "read")
                    return 200, presenter.list_projects(store, viewer=u)
                if method == "POST":
                    u = self._require_user(a)
                    self._require_csrf(a)
                    self._require_scope(a, u, "run")
                    out = orch.create_project(body, user_id=u["id"])
                    return 201, out
                self._require_method(method, "GET")

            if len(rest) >= 2 and rest[0] == "projects":
                pid = rest[1]
                tail = rest[2:]
                if not tail:
                    if method in ("GET", "HEAD"):
                        u = self._require_user(a)
                        self._require_scope(a, u, "read")
                        rbac.require_project(store, pid, u, "read")
                        return 200, presenter.project_detail(store, pid, viewer=u)
                    if method == "PATCH":
                        u = self._require_user(a)
                        self._require_csrf(a)
                        self._require_scope(a, u, "run")
                        rbac.require_project(store, pid, u, "write")
                        out = orch.update_project(pid, body)
                        out["project"] = presenter.project_detail(store, pid, viewer=u)
                        return 200, out
                    if method == "DELETE":
                        u = self._require_user(a)
                        self._require_csrf(a)
                        self._require_scope(a, u, "run")
                        rbac.require_project(store, pid, u, "owner")
                        return 200, orch.delete_project(pid)
                    self._require_method(method, "GET")

                # 成员管理
                if tail[0] == "members":
                    return self._route_members(store, a, method, pid, tail, body)

                # 发布分享
                if tail == ["publish"]:
                    self._require_method(method, "POST")
                    u = self._require_user(a)
                    self._require_csrf(a)
                    self._require_scope(a, u, "run")
                    rbac.require_project(store, pid, u, "write")
                    return 201, community.publish(store, u["id"], pid, body)

                # AI 执行
                if tail == ["executions"]:
                    u = self._require_user(a)
                    self._require_csrf(a) if method != "GET" else None
                    if method in ("GET", "HEAD"):
                        self._require_scope(a, u, "read")
                        return 200, executor.list_executions(
                            store, u, pid, agent_key=(q("agent_key") or None), limit=self._int_param(q("limit"), 20, 1, 50)
                        )
                    if method == "POST":
                        self._require_scope(a, u, "run")
                        ex = executor.create_execution(store, u, pid, body)
                        return 202, {"execution": ex}
                    self._require_method(method, "GET")

                # V2 生成与流水线
                if tail == ["generate"]:
                    self._require_method(method, "POST")
                    u = self._require_ws(a, pid, "write")
                    return 200, orch.generate_all(pid, body)
                if tail == ["canvas"]:
                    self._require_method(method, "GET")
                    u = self._require_ws(a, pid, "read")
                    return 200, presenter.canvas_view(store, pid)
                if tail == ["recalculate"]:
                    self._require_method(method, "POST")
                    u = self._require_ws(a, pid, "write")
                    return 200, orch.recalculate(pid, body)
                if tail == ["runs"]:
                    self._require_method(method, "GET")
                    u = self._require_ws(a, pid, "read")
                    return 200, presenter.runs_view(
                        store,
                        pid,
                        limit=self._int_param(q("limit"), 20, 1, 100),
                        kind=(q("kind") or None),
                        trigger=(q("trigger") or None),
                    )
                if len(tail) == 3 and tail[0] == "agents" and tail[2] == "generate":
                    self._require_method(method, "POST")
                    u = self._require_ws(a, pid, "write")
                    return 200, orch.generate_agent(pid, tail[1], body)
                if tail[0] == "prompts" and len(tail) >= 2:
                    self._require_method(method, "GET")
                    self._require_ws(a, pid, "read")
                    agent_key = tail[1]
                    if len(tail) == 2:
                        return 200, presenter.prompt_record(store, pid, agent_key)
                    if len(tail) == 3 and tail[2] == "history":
                        return 200, presenter.prompt_history(store, pid, agent_key)
                    if len(tail) == 4 and tail[2] == "history":
                        try:
                            version = int(tail[3])
                        except ValueError:
                            version = 0
                        if version <= 0:
                            raise ApiError("NOT_FOUND", f"未找到提示词版本：{tail[3]}", 404)
                        return 200, presenter.prompt_record(store, pid, agent_key, version)
                if tail == ["changes"]:
                    self._require_method(method, "GET")
                    self._require_ws(a, pid, "read")
                    return 200, presenter.changes_view(store, pid)
                if len(tail) == 3 and tail[0] == "changes" and tail[2] == "regenerate":
                    self._require_method(method, "POST")
                    self._require_ws(a, pid, "write")
                    return 200, orch.regenerate_change(pid, tail[1], body)
                if tail == ["feedback"]:
                    if method in ("GET", "HEAD"):
                        self._require_ws(a, pid, "read")
                        return 200, presenter.feedback_view(store, pid)
                    if method == "POST":
                        self._require_ws(a, pid, "write")
                        return 201, orch.add_feedback(pid, body)
                    self._require_method(method, "GET")
                if tail == ["feedback", "apply"]:
                    self._require_method(method, "POST")
                    self._require_ws(a, pid, "write")
                    return 200, orch.apply_suggestions(pid, body)
                if tail == ["diagrams"]:
                    self._require_method(method, "GET")
                    self._require_ws(a, pid, "read")
                    return 200, presenter.diagrams_view(store, pid)
                if len(tail) == 3 and tail[0] == "diagrams" and tail[2] == "drawio":
                    self._require_method(method, "GET")
                    self._require_ws(a, pid, "read")
                    drawio, filename = presenter.diagram_drawio(store, pid, tail[1])
                    raise _Download(
                        drawio.encode("utf-8"),
                        "application/xml; charset=utf-8",
                        filename,
                        f"diagram-{tail[1]}.drawio",
                    )
                if tail == ["export"]:
                    self._require_method(method, "GET")
                    self._require_ws(a, pid, "read")
                    from . import exporter

                    payload, filename = exporter.export_project(store, pid)
                    raise _Download(payload, "application/zip", filename, filename)

            # ---------- V2 运行详情 / 助手 ----------
            if len(rest) == 2 and rest[0] == "runs":
                self._require_method(method, "GET")
                u = self._require_user(a)
                self._require_scope(a, u, "read")
                run = store.get_run(rest[1])
                if run is None:
                    raise ApiError("RUN_NOT_FOUND", f"运行记录不存在：{rest[1]}", 404, {"run_id": rest[1]})
                rbac.require_project(store, run["project_id"], u, "read")
                return 200, presenter.run_detail_view(store, rest[1])

            if rest and rest[0] == "assistant":
                if rest == ["assistant", "session"]:
                    project_id = q("project_id").strip()
                    if not project_id:
                        raise ApiError("VALIDATION_FAILED", "缺少 project_id", 422, {"field": "project_id"})
                    if method in ("GET", "HEAD"):
                        u = self._require_ws(a, project_id, "read")
                        return 200, presenter.assistant_session_view(store, project_id)
                    if method == "DELETE":
                        u = self._require_user(a)
                        self._require_csrf(a)
                        self._require_scope(a, u, "run")
                        rbac.require_project(store, project_id, u, "write")
                        return 200, assistant.reset_session(store, project_id)
                    self._require_method(method, "GET")
                if rest == ["assistant", "messages"]:
                    self._require_method(method, "POST")
                    u = self._require_user(a)
                    self._require_csrf(a)
                    self._require_scope(a, u, "run")
                    pid = str(body.get("project_id") or "").strip()
                    if not pid:
                        raise ApiError("VALIDATION_FAILED", "缺少 project_id", 422, {"field": "project_id"})
                    rbac.require_project(store, pid, u, "write")
                    return 200, assistant.send_message(store, body, orch=orch)
                if len(rest) == 4 and rest[1] == "actions" and rest[3] == "confirm":
                    self._require_method(method, "POST")
                    u = self._require_user(a)
                    self._require_csrf(a)
                    self._require_scope(a, u, "run")
                    act = store.get_action(rest[2])
                    if act is not None:
                        rbac.require_project(store, act["project_id"], u, "write")
                    return 200, assistant.confirm_action(store, rest[2], body, orch=orch)
                raise ApiError("NOT_FOUND", "接口不存在", 404)

            # ---------- V3 钱包 / 支付 ----------
            if rest == ["wallet"]:
                self._require_method(method, "GET")
                u = self._require_cookie_or_admin(a, "钱包")
                self._require_scope(a, u, "read")
                return 200, billing.wallet(store, u["id"])
            if rest == ["wallet", "orders"]:
                if method in ("GET", "HEAD"):
                    u = self._require_cookie_or_admin(a, "钱包")
                    return 200, {"items": billing.list_orders(store, uid=u["id"]), "total": 0}
                if method == "POST":
                    u = self._require_cookie_or_admin(a, "充值")
                    self._require_csrf(a)
                    order = billing.create_order(store, u["id"], body.get("package_id"), body.get("method"), self._base_url())
                    return 201, {"order": order}
                self._require_method(method, "GET")
            if len(rest) == 3 and rest[0] == "wallet" and rest[1] == "orders":
                if method in ("GET", "HEAD"):
                    u = self._require_cookie_or_admin(a, "钱包")
                    return 200, {"order": billing.get_order(store, rest[2], uid=None if rbac.is_admin(u) else u["id"], admin=rbac.is_admin(u))}
                if method == "DELETE":
                    u = self._require_cookie_or_admin(a, "钱包")
                    self._require_csrf(a)
                    return 200, {"order": billing.cancel_order(store, rest[2], u["id"])}
                self._require_method(method, "GET")
            if len(rest) == 4 and rest[0] == "wallet" and rest[1] == "orders" and rest[3] == "cancel":
                self._require_method(method, "POST")
                u = self._require_cookie_or_admin(a, "钱包")
                self._require_csrf(a)
                return 200, {"order": billing.cancel_order(store, rest[2], u["id"])}
            if rest == ["wallet", "transactions"]:
                self._require_method(method, "GET")
                u = self._require_cookie_or_admin(a, "钱包")
                limit = self._int_param(q("limit"), 30, 1, 100)
                return 200, billing.transactions(store, u["id"], limit)

            # ---------- 密钥 / AI 设置 ----------
            if rest and rest[0] == "account":
                if len(rest) >= 2 and rest[1] == "api-keys":
                    u = self._require_cookie_or_admin(a, "API 密钥")
                    return self._route_api_keys(store, a, method, rest, body)
                if len(rest) >= 2 and rest[1] == "provider-keys":
                    u = self._require_cookie_or_admin(a, "模型密钥")
                    return self._route_provider_keys(store, a, method, rest, body)
                if rest == ["account", "ai-settings"]:
                    u = self._require_cookie_or_admin(a, "AI 设置")
                    if method in ("GET", "HEAD"):
                        return 200, self._ai_settings_payload(store, u["id"])
                    if method == "PATCH":
                        self._require_csrf(a)
                        billing.set_ai_settings(store, u["id"], body)
                        return 200, self._ai_settings_payload(store, u["id"])
                    self._require_method(method, "GET")

            # ---------- AI 执行详情 / Bridge / MCP ----------
            if len(rest) == 2 and rest[0] == "executions":
                u = self._require_user(a)
                if method in ("GET", "HEAD"):
                    self._require_scope(a, u, "read")
                    return 200, {"execution": executor.get_execution(store, rest[1], u)}
                if method == "DELETE":
                    self._require_csrf(a)
                    self._require_scope(a, u, "run")
                    return 200, executor.delete_execution(store, u, rest[1])
                self._require_method(method, "GET")

            if rest and rest[0] == "ai":
                if rest == ["ai", "tasks"]:
                    u = self._require_user(a)
                    if method in ("GET", "HEAD"):
                        self._require_scope(a, u, "read")
                        return 200, executor.list_tasks(
                            store, u, status=(q("status") or None), project_id=(q("project_id") or None), limit=self._int_param(q("limit"), 50, 1, 100)
                        )
                    if method == "POST":
                        self._require_csrf(a)
                        self._require_scope(a, u, "run")
                        return 201, {"task": executor.create_task(store, u, body)}
                    self._require_method(method, "GET")
                if rest == ["ai", "mcp"]:
                    self._require_method(method, "GET")
                    self._require_user(a)
                    return 200, executor.mcp_config(self._base_url())
                if len(rest) >= 3 and rest[1] == "tasks":
                    u = self._require_user(a)
                    tid = rest[2]
                    if len(rest) == 3:
                        self._require_method(method, "GET")
                        self._require_scope(a, u, "read")
                        return 200, {"task": executor.get_task(store, u, tid)}
                    if len(rest) == 4 and rest[3] == "claim":
                        self._require_method(method, "POST")
                        self._require_csrf(a)
                        self._require_scope(a, u, "run")
                        return 200, {"task": executor.claim_task(store, u, tid)}
                    if len(rest) == 4 and rest[3] == "result":
                        self._require_method(method, "POST")
                        self._require_csrf(a)
                        self._require_scope(a, u, "run")
                        return 200, executor.submit_task_result(store, u, tid, body)
                if len(rest) == 2 and rest[0] == "ai" and rest[1] == "tasks":
                    pass

            # ---------- 社区写操作 ----------
            if len(rest) >= 3 and rest[0] == "community" and rest[1] == "showcases":
                sid = rest[2]
                tail = rest[3:]
                if not tail:
                    if method == "PATCH":
                        u = self._require_cookie_or_admin(a, "分享管理")
                        self._require_csrf(a)
                        return 200, community.update_showcase(store, u["id"], sid, body)
                    if method == "DELETE":
                        u = self._require_user(a)
                        self._require_csrf(a)
                        self._require_scope(a, u, "run")
                        return 200, community.delete_showcase(store, u["id"], sid)
                    self._require_method(method, "GET")
                if tail == ["refresh"]:
                    self._require_method(method, "POST")
                    u = self._require_cookie_or_admin(a, "分享管理")
                    self._require_csrf(a)
                    return 200, community.refresh_showcase(store, u["id"], sid)
                if tail == ["star"]:
                    u = self._require_user(a)
                    self._require_csrf(a) if method != "GET" else None
                    if method == "POST":
                        return 200, community.star(store, u["id"], sid)
                    if method == "DELETE":
                        return 200, community.unstar(store, u["id"], sid)
                    self._require_method(method, "POST")
                if tail == ["fork"]:
                    self._require_method(method, "POST")
                    u = self._require_user(a)
                    self._require_csrf(a)
                    self._require_scope(a, u, "run")
                    res = community.fork(store, u["id"], sid)
                    return (200 if res.get("already") else 201), res
                if tail == ["artifacts"]:
                    self._require_method(method, "POST")
                    u = self._require_user(a)
                    self._require_csrf(a)
                    return 201, community.add_artifact(store, u["id"], sid, body)
                if len(tail) == 2 and tail[0] == "artifacts":
                    self._require_method(method, "DELETE")
                    u = self._require_user(a)
                    self._require_csrf(a)
                    return 200, community.delete_artifact(store, u["id"], tail[1])
                if tail == ["assets"]:
                    self._require_method(method, "POST")
                    u = self._require_user(a)
                    self._require_csrf(a)
                    self._require_scope(a, u, "run")
                    return 201, community.upload_asset(store, u["id"], sid, body)

            if len(rest) == 3 and rest[0] == "community" and rest[1] == "artifacts":
                self._require_method(method, "DELETE")
                u = self._require_user(a)
                self._require_csrf(a)
                return 200, community.delete_artifact(store, u["id"], rest[2])

            # ---------- 管理后台 ----------
            if rest and rest[0] == "admin":
                return self._route_admin(store, a, method, rest, query, body)

            # ---------- 重置演示 ----------
            if rest == ["demo", "reset"]:
                self._require_method(method, "POST")
                u = self._require_cookie_or_admin(a, "重置演示数据")
                self._require_csrf(a)
                email = str((u.get("email") or "")).lower()
                if email != "demo@zhicheng.local" and not rbac.is_admin(u):
                    raise ApiError("FORBIDDEN", "仅演示账号或管理员可重置演示数据", 403)
                result = seed.reset_demo(store, keep_user_id=u["id"])
                projects = presenter.list_projects(store, viewer=u)["projects"]
                return 200, {"ok": True, "projects": projects, **result}

        finally:
            try:
                store.close()
            except Exception:
                pass

        raise ApiError("NOT_FOUND", "接口不存在", 404)

    # ---------------------------------------------------------------- sub-routes
    def _require_method(self, method: str, allowed: str) -> None:
        ok = method == allowed or (allowed == "GET" and method == "HEAD")
        if not ok:
            raise ApiError("METHOD_NOT_ALLOWED", "不支持的请求方法", 405)

    def _ua(self) -> str:
        return (self.headers.get("User-Agent") or "")[:300]

    def _require_csrf(self, a: dict[str, Any]) -> None:
        if a.get("via") != "cookie":
            return
        expected = a.get("csrf")
        given = self._csrf_header()
        if not expected or not given or not hmac.compare_digest(str(expected), str(given)):
            raise ApiError("CSRF_FAILED", "请求校验失败，请刷新页面后重试", 403)

    def _require_ws(self, a: dict[str, Any], pid: str, need: str) -> dict[str, Any]:
        """项目写/读的统一权限检查（含 API Key scope 与 CSRF）。"""
        u = self._require_user(a)
        if need == "read":
            self._require_scope(a, u, "read")
        else:
            self._require_scope(a, u, "run")
            if a.get("via") == "cookie":
                self._require_csrf(a)
        rbac.require_project(self._active_store, pid, user=u, need=need)
        return u

    def _int_param(self, raw: str, default: int, low: int, high: int) -> int:
        try:
            value = int(str(raw).strip()) if str(raw).strip() else default
        except (TypeError, ValueError):
            value = default
        return max(low, min(high, value))

    def _decode_intake(self, body: dict) -> tuple[str, bytes]:
        filename = str(body.get("filename") or "").strip()
        b64 = body.get("content_b64") if "content_b64" in body else body.get("data_b64")
        if not filename:
            raise ApiError("VALIDATION_FAILED", "缺少文件名", 422, {"field": "filename"})
        if not isinstance(b64, str) or not b64.strip():
            raise ApiError("VALIDATION_FAILED", "缺少文件内容", 422, {"field": "content_b64"})
        raw_b64 = b64.strip()
        if raw_b64.startswith("data:") and "," in raw_b64:
            raw_b64 = raw_b64.split(",", 1)[1]
        try:
            raw = base64.b64decode(raw_b64, validate=True)
        except (binascii.Error, ValueError):
            raise ApiError("VALIDATION_FAILED", "文件内容不是合法的 Base64", 422, {"field": "content_b64"}) from None
        if len(raw) > 2 * 1024 * 1024:
            raise ApiError("FILE_TOO_LARGE", "文件超过 2 MB 上限，请压缩或拆分后再导入", 413)
        if not raw:
            raise ApiError("VALIDATION_FAILED", "文件内容为空", 422, {"field": "content_b64"})
        return filename, raw

    def _auth_config(self) -> dict[str, Any]:
        sandbox = auth.sandbox_enabled()
        out: dict[str, Any] = {
            "sandbox": sandbox,
            "login_methods": ["password", "code", "oauth"],
            "oauth_providers": auth.oauth_providers_config(),
            "payment_methods": billing.methods(),
            "packages": billing.packages(),
            "features": {
                "doc_intake": True,
                "ai_execution": True,
                "community": True,
                "billing": True,
            },
            "code_ttl_seconds": 300,
            "code_cooldown_seconds": 30,
            "session_days": auth.SESSION_TTL_DAYS,
        }
        if sandbox:
            out["demo_accounts"] = auth.demo_accounts()
        else:
            out["demo_accounts"] = []
        return out

    def _me_payload(self, store: Store, a: dict[str, Any], u: dict[str, Any]) -> dict[str, Any]:
        ai_settings = billing.get_ai_settings(store, u["id"])
        provider_keys = billing.list_provider_keys(store, u["id"])
        ai = {
            "mode": ai_settings.get("mode", "deterministic"),
            "platform_available": bool(ai_settings.get("platform_available", llm.platform_available())),
            "has_provider_key": bool(provider_keys.get("items")),
        }
        return {
            "user": auth.self_user(store, u),
            "csrf_token": a.get("csrf") if a.get("via") == "cookie" else None,
            "auth": {"via": a.get("via", "cookie")},
            "ai": ai,
        }

    def _ai_settings_payload(self, store: Store, uid: str) -> dict[str, Any]:
        settings = billing.get_ai_settings(store, uid)
        provider_keys = billing.list_provider_keys(store, uid)
        settings["has_provider_key"] = bool(provider_keys.get("items"))
        settings["providers"] = llm.providers_public()
        return settings

    def _route_members(self, store: Store, a: dict[str, Any], method: str, pid: str, tail: list[str], body: dict) -> tuple[int, Any]:
        u = self._require_user(a)
        if len(tail) == 1:
            if method in ("GET", "HEAD"):
                self._require_scope(a, u, "read")
                project = rbac.require_project(store, pid, u, "read")
                role = rbac.project_role(store, pid, u)
                owner_row = auth.get_user(store, project.get("user_id") or "")
                members = []
                for m in store.list_project_members(pid):
                    mu = auth.get_user(store, m["user_id"])
                    if not mu:
                        continue
                    members.append(
                        {
                            "user": auth.public_user(mu),
                            "role": m["role"],
                            "created_at": m["created_at"],
                            "user_id": m["user_id"],
                        }
                    )
                return 200, {
                    "owner": auth.public_user(owner_row) if owner_row else None,
                    "members": members,
                    "my_role": role,
                    "can_manage": role in ("owner", "admin"),
                }
            if method == "POST":
                self._require_csrf(a)
                self._require_scope(a, u, "run")
                rbac.require_project(store, pid, u, "owner")
                return self._add_member(store, u, pid, body)
            self._require_method(method, "GET")

        target_uid = tail[1]
        if len(tail) == 2:
            if method == "PATCH":
                self._require_csrf(a)
                self._require_scope(a, u, "run")
                rbac.require_project(store, pid, u, "owner")
                project = store.get_project(pid)
                if project and project.get("user_id") == target_uid:
                    raise ApiError("VALIDATION_FAILED", "项目所有者角色不可修改", 422)
                role = str(body.get("role") or "").strip()
                if role not in ("editor", "viewer"):
                    raise ApiError("VALIDATION_FAILED", "角色只能为 editor 或 viewer", 422, {"field": "role"})
                existing = store.project_role(pid, target_uid)
                if not existing:
                    raise ApiError("MEMBER_NOT_FOUND", "该用户不是项目成员", 404)
                store.update_project_member_role(pid, target_uid, role)
                mu = auth.get_user(store, target_uid)
                return 200, {
                    "member": {
                        "user": auth.public_user(mu) if mu else None,
                        "role": role,
                        "user_id": target_uid,
                    }
                }
            if method == "DELETE":
                self._require_csrf(a)
                self._require_scope(a, u, "run")
                rbac.require_project(store, pid, u, "owner")
                project = store.get_project(pid)
                if project and project.get("user_id") == target_uid:
                    raise ApiError("VALIDATION_FAILED", "不能移除项目所有者", 422)
                if not store.project_role(pid, target_uid):
                    raise ApiError("MEMBER_NOT_FOUND", "该用户不是项目成员", 404)
                store.remove_project_member(pid, target_uid)
                return 200, {"ok": True}
            self._require_method(method, "PATCH")
        raise ApiError("NOT_FOUND", "接口不存在", 404)

    def _add_member(self, store: Store, u: dict[str, Any], pid: str, body: dict) -> tuple[int, Any]:
        target_uid = str(body.get("user_id") or "").strip()
        account = body.get("email") or body.get("phone") or body.get("account")
        target = auth.get_user(store, target_uid) if target_uid else None
        if target is None and account:
            target = auth.find_user(store, str(account).strip())
        if target is None:
            raise ApiError("USER_NOT_FOUND", "未找到该用户，请确认邮箱或手机号已注册", 404)
        role = str(body.get("role") or "editor").strip()
        if role not in ("editor", "viewer"):
            raise ApiError("VALIDATION_FAILED", "角色只能为 editor 或 viewer", 422, {"field": "role"})
        project = store.get_project(pid)
        if project is None:
            raise ApiError("NOT_FOUND", f"项目不存在：{pid}", 404)
        if project.get("user_id") == target["id"] or store.project_role(pid, target["id"]):
            raise ApiError("ALREADY_MEMBER", "该用户已经是项目成员", 409)
        row = store.add_project_member(pid, target["id"], role, invited_by=u["id"])
        return 201, {
            "member": {
                "user": auth.public_user(target),
                "role": role,
                "created_at": row.get("created_at", ""),
                "user_id": target["id"],
            }
        }

    def _route_api_keys(self, store: Store, a: dict[str, Any], method: str, rest: list[str], body: dict) -> tuple[int, Any]:
        u = self._require_user(a)
        if len(rest) == 2:
            if method in ("GET", "HEAD"):
                return 200, billing.list_api_keys(store, u["id"])
            if method == "POST":
                self._require_csrf(a)
                return 201, billing.create_api_key(store, u["id"], body.get("name"), body.get("scopes"))
            self._require_method(method, "GET")
        if len(rest) == 3:
            self._require_method(method, "DELETE")
            self._require_csrf(a)
            return 200, billing.revoke_api_key(store, u["id"], rest[2])
        raise ApiError("NOT_FOUND", "接口不存在", 404)

    def _route_provider_keys(self, store: Store, a: dict[str, Any], method: str, rest: list[str], body: dict) -> tuple[int, Any]:
        u = self._require_user(a)
        if len(rest) == 2:
            if method in ("GET", "HEAD"):
                data = billing.list_provider_keys(store, u["id"])
                data["providers"] = llm.providers_public()
                return 200, data
            if method == "POST":
                self._require_csrf(a)
                return 201, billing.add_provider_key(store, u["id"], body)
            self._require_method(method, "GET")
        if len(rest) == 3:
            if method == "PATCH":
                self._require_csrf(a)
                return 200, billing.update_provider_key(store, u["id"], rest[2], body)
            if method == "DELETE":
                self._require_csrf(a)
                return 200, billing.delete_provider_key(store, u["id"], rest[2])
            self._require_method(method, "PATCH")
        raise ApiError("NOT_FOUND", "接口不存在", 404)

    def _route_admin(self, store: Store, a: dict[str, Any], method: str, rest: list[str], query: dict, body: dict) -> tuple[int, Any]:
        self._require_user(a)
        self._require_admin(a)
        q = lambda key, default="": (query.get(key) or [default])[0]  # noqa: E731
        if rest == ["admin", "overview"]:
            self._require_method(method, "GET")
            users = auth.admin_overview_users(store)
            stats = billing.admin_stats(store)
            recent_users = auth.admin_list_users(store)[:5]
            overview = {
                **stats,
                "users": users["total"],
                "active_users": max(0, users["total"] - users["disabled"]),
                "today_new_users": users["new_today"],
                "new_users_today": users["new_today"],
                "admin_users": users["admin"],
                "disabled_users": users["disabled"],
                "online_today": users["online_today"],
                "recent_users": recent_users,
            }
            # 契约（docs/API-V3.md §4.6）：扁平 overview；admin.js 同时兼容扁平与 {overview} 包裹。
            return 200, overview
        if rest == ["admin", "users"]:
            self._require_method(method, "GET")
            items = auth.admin_list_users(store, q("q"))
            return 200, {"items": items, "total": len(items)}
        if len(rest) == 3 and rest[0] == "admin" and rest[1] == "users":
            self._require_method(method, "PATCH")
            self._require_csrf(a)
            actor = a["user"]
            updated = auth.admin_update_user(store, rest[2], body, actor)
            return 200, {"user": updated}
        if rest == ["admin", "orders"]:
            self._require_method(method, "GET")
            return 200, billing.admin_orders(store, status=(q("status") or None))
        if rest == ["admin", "showcases"]:
            self._require_method(method, "GET")
            return 200, community.admin_list_showcases(store, status=(q("status") or None), q=q("q"))
        if len(rest) == 3 and rest[0] == "admin" and rest[1] == "showcases":
            self._require_method(method, "PATCH")
            self._require_csrf(a)
            status = body.get("status")
            out = community.admin_set_status(store, rest[2], status)
            return 200, {"showcase": out}
        raise ApiError("NOT_FOUND", "接口不存在", 404)

    # ---------------------------------------------------------------- html pages
    def _payment_sandbox_page(self, store: Store, order_id: str) -> str:
        if not order_id:
            raise ApiError("VALIDATION_FAILED", "缺少订单号", 422, {"field": "order_id"})
        try:
            order = billing.get_order(store, order_id, admin=True)
        except ApiError:
            raise
        title = "智程提示词工坊 · 沙箱收银台"
        status = order.get("status")
        paid = status == "paid"
        amount = f"¥{(order.get('amount_cents') or 0) / 100:.2f}"
        qr = order.get("qr_svg") or ""
        qr_html = f'<img class="qr" src="{qr}" alt="支付二维码">' if qr else ""
        if paid:
            action = '<div class="done">✓ 订单已支付，积分已到账。</div>'
        else:
            action = (
                '<button id="payBtn" class="btn" type="button">模拟支付成功</button>'
                '<div id="msg" class="msg"></div>'
            )
        return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>
:root{{--ink:#1f2b25;--muted:#68766d;--paper:#f7f3e8;--card:#fffdf7;--line:#ded7c5;--cinnabar:#b4442e;--green:#245744}}
*{{box-sizing:border-box}}body{{margin:0;font-family:"Noto Sans SC","Microsoft YaHei",system-ui,sans-serif;background:var(--paper);color:var(--ink);display:min-height:100vh;display:flex;align-items:center;justify-content:center;padding:24px}}
.card{{max-width:420px;width:100%;background:var(--card);border:1px solid var(--line);border-radius:18px;padding:28px;box-shadow:0 18px 50px rgba(31,43,37,.12)}}
.kicker{{font:600 11px/1.4 ui-monospace,monospace;letter-spacing:.18em;color:var(--cinnabar)}}
h1{{font-size:24px;margin:8px 0 6px}}p{{color:var(--muted);font-size:14px;line-height:1.7;margin:0 0 16px}}
.order{{border-top:1px dashed var(--line);border-bottom:1px dashed var(--line);padding:14px 0;margin:14px 0;font-size:14px}}
.row{{display:flex;justify-content:space-between;gap:12px;padding:4px 0}}.row b{{font-weight:600}}
.amount{{font-size:30px;font-weight:700;margin:10px 0;color:var(--cinnabar)}}
.qr{{display:block;width:180px;height:180px;margin:12px auto;border:1px solid var(--line);border-radius:12px;background:#fff;padding:8px}}
.btn{{width:100%;border:0;border-radius:999px;padding:13px 18px;font:600 15px/1.2 inherit;background:var(--green);color:#fff;cursor:pointer}}
.btn:disabled{{opacity:.6;cursor:default}}
.done{{background:#e8f3ec;color:#1f5b3f;border-radius:12px;padding:12px 14px;font-size:14px}}
.msg{{min-height:22px;font-size:13px;margin-top:10px;color:var(--cinnabar)}}
.note{{font-size:12px;color:var(--muted);margin-top:14px;line-height:1.6}}
a{{color:var(--green)}}
</style></head><body>
<div class="card">
  <div class="kicker">SANDBOX CHECKOUT · 沙箱收银台</div>
  <h1>{'支付完成' if paid else '扫码支付'}</h1>
  <p>这是本地演示环境的模拟收银台，点击下方按钮等同于支付渠道回调，不会产生真实扣款。</p>
  <div class="amount">{amount}</div>
  <div class="order">
    <div class="row"><span>订单号</span><b>{order.get('id','')}</b></div>
    <div class="row"><span>套餐</span><b>{order.get('package_title') or order.get('title') or '积分套餐'}</b></div>
    <div class="row"><span>支付方式</span><b>{order.get('method_name') or order.get('method') or '沙箱'}</b></div>
    <div class="row"><span>到账积分</span><b>{order.get('credits', 0)}</b></div>
  </div>
  {qr_html}
  {action}
  <p class="note">返回 <a href="/">智程提示词工坊</a> · 订单状态以服务端为准。</p>
</div>
<script>
(function(){{
  const btn=document.getElementById('payBtn'); if(!btn) return;
  const msg=document.getElementById('msg');
  btn.addEventListener('click', async function(){{
    btn.disabled=true; msg.textContent='正在确认支付…';
    try{{
      const res=await fetch('/api/payments/sandbox/confirm',{{method:'POST',headers:{{'Content-Type':'application/json'}},credentials:'same-origin',body:JSON.stringify({{order_id:{json.dumps(order_id)}}})}});
      const data=await res.json();
      if(!res.ok) throw new Error((data.error&&data.error.message)||'确认失败');
      msg.textContent='支付成功，积分已到账。';
      location.reload();
    }}catch(e){{ btn.disabled=false; msg.textContent=e.message||'确认失败，请重试'; }}
  }});
}})();
</script>
</body></html>"""

    # ---------------------------------------------------------------- static
    def _handle_static(self, path: str) -> None:
        if path == "/favicon.ico":
            self._send_bytes(204, b"", "image/x-icon")
            return
        rel = path.lstrip("/")
        if not rel:
            rel = "index.html"
        if rel == "index.html":
            pass
        elif rel.startswith("assets/") or rel.startswith("vendor/"):
            pass
        else:
            self._send_error(ApiError("NOT_FOUND", "资源不存在", 404))
            return
        if "\x00" in rel or "\\" in rel:
            self._send_error(ApiError("NOT_FOUND", "资源不存在", 404))
            return
        web_root = WEB_DIR.resolve()
        target = (WEB_DIR / rel).resolve()
        if not target.is_relative_to(web_root) or not target.is_file():
            self._send_error(ApiError("NOT_FOUND", "资源不存在", 404))
            return
        try:
            data = target.read_bytes()
        except OSError:
            self._send_error(ApiError("NOT_FOUND", "资源不存在", 404))
            return
        content_type = MIME.get(target.suffix.lower(), "application/octet-stream")
        cache = "no-cache" if not rel.startswith("vendor/") else "public, max-age=3600"
        self._send_bytes(200, data, content_type, {"Cache-Control": cache})


class WorkshopServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        db_path: str | Path | None = None,
        *,
        ensure_demo: bool = True,
        quiet: bool = False,
    ) -> None:
        self.db_path = db_path
        self.quiet = quiet
        if ensure_demo:
            store = Store(db_path)
            try:
                seed.ensure_seed(store)
            finally:
                store.close()
        super().__init__(server_address, Handler)


def create_server(
    host: str = "127.0.0.1",
    port: int = 8787,
    db_path: str | Path | None = None,
    *,
    ensure_demo: bool = True,
    quiet: bool = False,
) -> WorkshopServer:
    return WorkshopServer((host, port), db_path, ensure_demo=ensure_demo, quiet=quiet)


def main(argv: list[str] | None = None) -> int:
    """直接运行 ``python -m app.server`` 的入口。"""
    import argparse

    parser = argparse.ArgumentParser(description="智程提示词工坊本地服务")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--db", default=None, help="SQLite 路径（默认 data/workshop.db）")
    parser.add_argument("--no-seed", action="store_true", help="启动时不自动写入演示数据")
    parser.add_argument("--quiet", action="store_true", help="关闭请求访问日志")
    args = parser.parse_args(argv)

    try:
        server = create_server(
            args.host,
            args.port,
            args.db,
            ensure_demo=not args.no_seed,
            quiet=args.quiet,
        )
    except OSError as exc:
        print(f"启动失败：{exc}", file=sys.stderr)
        print("端口可能已被占用，请换一个端口：python run.py --port 8788", file=sys.stderr)
        return 2

    url = f"http://{args.host}:{server.server_address[1]}"
    print(f"智程提示词工坊已启动：{url}")
    print("按 Ctrl+C 停止服务。")
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\n正在停止…")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
