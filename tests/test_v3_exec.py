"""V3 AI 执行 / Bridge 任务 / MCP 单测（app/executor.py + tools/mcp_server.py）。

覆盖：
- 执行：演示模式（同步/异步）、平台计费成功/部分扣费/余额不足 402/上游失败落 failed、
  BYOK 计费为 0、auto 解析、prompt 覆盖与 PROMPT_NOT_FOUND、权限（viewer/outsider/管理员/API Key scope）、
  get/list/delete 与输出裁剪。
- Bridge 任务：create/list/get/claim/submit 的包装与状态机、过期 410、重复认领 409、关闭 409、
  独立 prompt_text 任务、任务与执行记录关联、执行记录 source='bridge' credits=0。
- MCP：mcp_config；真实子进程 `python tools/mcp_server.py` 的 initialize / notifications/initialized /
  tools/list / tools/call 全链路（假 HTTP 服务端，不联网）；缺 Key、错误 Key（脱敏）、连接失败、未知 method。

不联网：平台/BYOK 的 HTTP 入口 `llm._urlopen` 被替换为假响应；MCP 走本机临时端口的假 REST 服务。
运行：python -m unittest tests.test_v3_exec -v
"""

from __future__ import annotations

import json
import os
import queue
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from app import billing, executor, llm, registry
from app.errors import ApiError
from app.store import Store, now_iso

ROOT = Path(__file__).resolve().parents[1]
PLATFORM_ENV_KEYS = (
    "ZC_PLATFORM_LLM_API_KEY",
    "ZC_PLATFORM_LLM_BASE_URL",
    "ZC_PLATFORM_LLM_MODEL",
    "ZC_PLATFORM_LLM_PROVIDER",
    "ZC_LLM_API_KEY",
    "ZC_LLM_BASE_URL",
    "ZC_LLM_MODEL",
)
PLATFORM_KEY = "sk-platform-test-key-123456"
BYOK_KEY = "sk-byok-test-key-1234567890"
FAKE_MCP_KEY = "zc_test_key_1234567890"
MCP_TOOL_NAMES = [
    "zc_list_projects",
    "zc_get_prompt",
    "zc_create_task",
    "zc_list_tasks",
    "zc_claim_task",
    "zc_submit_result",
    "zc_get_execution",
]

PROMPT_TEXT = "【需求立项提示词 v1】请为「拾光集市」产出需求规格说明书。\n# 角色：资深需求分析师"
PROMPT_TEXT_V2 = "【需求立项提示词 v2】请为「拾光集市」产出需求规格说明书与验收标准。\n# 角色：资深需求分析师"
BACKEND_PROMPT = "【后端提示词】实现 FastAPI 接口与 PostgreSQL 数据模型。\n# 角色：后端工程师"
RESULT_TEXT = "## 需求规格说明书\n\n1. 项目背景与目标\n2. 干系人与角色\n3. 功能需求清单\n4. 验收标准"
DEMO_CONTENT = "## 需求规格说明书（演示引擎）\n\n本项目为校园闲置交易平台，范围覆盖发布、搜索、订单与评价。\n"


def _user(uid="u_owner", role="user", auth_via="cookie", scopes=None):
    return {
        "id": uid,
        "name": uid,
        "role": role,
        "status": "active",
        "auth_via": auth_via,
        "scopes": list(scopes) if scopes is not None else ["read", "run"],
        "credits": 0,
    }


def _parse_iso(value):
    return datetime.fromisoformat(str(value))


def _assert_api(testcase, fn, *args, code, status, **kwargs):
    with testcase.assertRaises(ApiError) as ctx:
        fn(*args, **kwargs)
    err = ctx.exception
    testcase.assertEqual(err.code, code, "error code mismatch: %s (%s)" % (err.code, err.message))
    testcase.assertEqual(err.status, status, "http status mismatch: %s (%s)" % (err.status, err.message))
    testcase.assertTrue(err.message)
    return err


# ---------------------------------------------------------------------------
# 假 LLM HTTP 响应（替换 llm._urlopen）与假 MCP REST 服务
# ---------------------------------------------------------------------------


class _FakeHTTPResponse:
    def __init__(self, payload: dict):
        self._body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def read(self, *args, **kwargs):
        return self._body

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _fake_urlopen(
    captured=None,
    *,
    content=DEMO_CONTENT,
    prompt_tokens=1200,
    completion_tokens=800,
    model="deepseek-chat",
):
    """构造 llm._urlopen 的替身：记录请求并返回 OpenAI 兼容响应。"""
    payload = {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        },
    }

    def _open(request, timeout=None):
        body = None
        raw = getattr(request, "data", None)
        if isinstance(raw, (bytes, bytearray)):
            try:
                body = json.loads(bytes(raw).decode("utf-8"))
            except ValueError:
                body = None
        if captured is not None:
            captured.append(
                {
                    "url": getattr(request, "full_url", ""),
                    "authorization": request.get_header("Authorization") or "",
                    "body": body,
                    "timeout": timeout,
                }
            )
        return _FakeHTTPResponse(payload)

    return _open


PROJECT_SUMMARY = {
    "id": "p_test",
    "code": "P-001",
    "name": "拾光集市",
    "project_type": "course",
    "project_type_label": "课程设计",
    "course_profile": "dual",
    "course_profile_label": "软件工程 + 项目管理（双标准）",
    "stage": {"key": "initiation", "label": "立项"},
    "progress": 20,
    "role": "owner",
    "updated_at": "2026-12-26T00:00:00+08:00",
}
PROJECT_DETAIL = {
    "project": {
        "id": "p_test",
        "code": "P-001",
        "data": {
            "name": "拾光集市",
            "project_type": "course",
            "course_profile": "dual",
            "description": "校园闲置交易效率低",
            "target_users": "在校学生、学院管理员",
            "scope": "商品发布、订单、评价",
            "frontend_stack": "vue3",
            "backend_stack": "fastapi",
            "database": "postgres",
            "deployment": "docker",
            "team_size": 4,
            "planned_weeks": 12,
            "budget": 6400.0,
        },
    },
    "stages": [
        {
            "key": "initiation",
            "label": "立项",
            "agents": [
                {
                    "key": "requirements",
                    "name": "需求立项 Agent",
                    "status": "ready",
                    "prompt": {"version": 2, "tokens": 120},
                }
            ],
        }
    ],
    "next_action": "生成需求规格说明书",
    "generated_at": "2026-12-26T00:00:00+08:00",
}
PROMPT_DETAIL = {
    "agent_key": "requirements",
    "agent_name": "需求立项 Agent",
    "stage": "initiation",
    "version": 2,
    "text": PROMPT_TEXT_V2,
    "tokens": 120,
    "budget": 2000,
    "detail": "提示词摘要",
    "detail_label": "摘要",
    "generated_at": "2026-12-26T00:00:00+08:00",
    "stale": False,
}
TASK_PENDING = {
    "id": "t_0123456789",
    "title": "拾光集市 · 需求立项 Agent",
    "status": "pending",
    "project_id": "p_test",
    "project_name": "拾光集市",
    "agent_key": "requirements",
    "agent_name": "需求立项 Agent",
    "prompt_version": 2,
    "prompt_chars": len(PROMPT_TEXT_V2),
    "prompt_excerpt": PROMPT_TEXT_V2[:60],
    "instruction": "只输出目录",
    "created_at": "2026-12-26T00:00:00+08:00",
    "expires_at": "2026-12-27T00:00:00+08:00",
}
TASK_CLAIMED = dict(
    TASK_PENDING,
    status="claimed",
    claimed_at="2026-12-26T00:05:00+08:00",
    prompt_text=PROMPT_TEXT_V2,
)
EXEC_VIEW = {
    "id": "exe_mcp1",
    "project_id": "p_test",
    "project_name": "拾光集市",
    "agent_key": "requirements",
    "agent_name": "需求立项 Agent",
    "prompt_version": 2,
    "provider": "gpt-x",
    "model": "gpt-x",
    "source": "bridge",
    "status": "done",
    "output": RESULT_TEXT,
    "output_chars": len(RESULT_TEXT),
    "output_excerpt": RESULT_TEXT[:80],
    "error": "",
    "error_code": "",
    "input_tokens": 123,
    "output_tokens": 321,
    "credits": 0,
    "prompt_chars": len(PROMPT_TEXT_V2),
    "prompt_excerpt": PROMPT_TEXT_V2[:60],
    "task_id": "t_0123456789",
    "user_id": "u_owner",
    "created_at": "2026-12-26T00:06:00+08:00",
    "started_at": "2026-12-26T00:06:00+08:00",
    "finished_at": "2026-12-26T00:06:00+08:00",
    "duration_ms": 0,
}
TASK_DONE = dict(
    TASK_PENDING,
    status="done",
    output=RESULT_TEXT,
    output_chars=len(RESULT_TEXT),
    output_excerpt=RESULT_TEXT[:80],
    execution_id="exe_mcp1",
    claimed_at="2026-12-26T00:05:00+08:00",
    finished_at="2026-12-26T00:06:00+08:00",
)


class _FakeApiHandler(BaseHTTPRequestHandler):
    """MCP 测试用的假智程 REST 服务（固定响应 + 记录请求）。"""

    def log_message(self, format, *args):  # noqa: A002 - 测试期间保持静默
        pass

    def _send(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _record(self, body=None):
        self.server.requests.append(
            {
                "method": self.command,
                "path": self.path,
                "auth": self.headers.get("Authorization", ""),
                "body": body,
            }
        )

    def _authorized(self):
        return self.headers.get("Authorization", "") == "Bearer " + self.server.expected_key

    def _unauthorized(self):
        self._send(401, {"error": {"code": "UNAUTHORIZED", "message": "未登录或登录已过期"}})

    def do_GET(self):
        self._record()
        if not self._authorized():
            self._unauthorized()
            return
        path = urllib.parse.urlsplit(self.path).path
        if path == "/api/projects":
            self._send(200, {"items": [PROJECT_SUMMARY], "total": 1})
        elif path == "/api/projects/p_test":
            self._send(200, PROJECT_DETAIL)
        elif path == "/api/projects/p_missing":
            self._send(404, {"error": {"code": "NOT_FOUND", "message": "项目不存在"}})
        elif path == "/api/projects/p_forbidden":
            self._send(403, {"error": {"code": "FORBIDDEN", "message": "无权访问该项目"}})
        elif path == "/api/projects/p_test/prompts/requirements":
            self._send(200, {"prompt": PROMPT_DETAIL})
        elif path.startswith("/api/projects/p_forbidden/"):
            self._send(403, {"error": {"code": "FORBIDDEN", "message": "无权访问该项目"}})
        elif path == "/api/ai/tasks":
            self._send(200, {"items": [TASK_DONE], "total": 1})
        elif path == "/api/executions/exe_mcp1":
            self._send(200, {"execution": EXEC_VIEW})
        elif path == "/api/executions/exe_missing":
            self._send(404, {"error": {"code": "NOT_FOUND", "message": "执行记录不存在"}})
        else:
            self._send(404, {"error": {"code": "NOT_FOUND", "message": "接口不存在"}})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw.decode("utf-8")) if raw else {}
        except ValueError:
            body = {"_raw": raw.decode("utf-8", "replace")}
        self._record(body)
        if not self._authorized():
            self._unauthorized()
            return
        path = urllib.parse.urlsplit(self.path).path
        if path == "/api/ai/tasks":
            self._send(200, {"task": TASK_PENDING})
        elif path.startswith("/api/ai/tasks/") and path.endswith("/claim"):
            tid = path.split("/")[4]
            if tid == "t_missing":
                self._send(
                    409,
                    {"error": {"code": "TASK_ALREADY_CLAIMED", "message": "任务已被认领"}},
                )
            else:
                task = dict(TASK_CLAIMED)
                task["id"] = tid
                self._send(200, {"task": task})
        elif path.startswith("/api/ai/tasks/") and path.endswith("/result"):
            tid = path.split("/")[4]
            self._send(200, {"task": dict(TASK_DONE, id=tid), "execution": EXEC_VIEW})
        else:
            self._send(404, {"error": {"code": "NOT_FOUND", "message": "接口不存在"}})


def _start_fake_api(expected_key=FAKE_MCP_KEY):
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeApiHandler)
    server.expected_key = expected_key  # type: ignore[attr-defined]
    server.requests = []  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = "http://127.0.0.1:%d" % server.server_address[1]
    return server, base_url


def _free_port():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]
    finally:
        sock.close()


class _McpProcess:
    """以子进程方式驱动 `python tools/mcp_server.py`（NDJSON over stdio）。"""

    def __init__(self, env_overrides):
        env = os.environ.copy()
        for key in ("ZC_BASE_URL", "ZC_API_KEY"):
            env.pop(key, None)
        env.update(env_overrides)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        self.proc = subprocess.Popen(
            [sys.executable, str(ROOT / "tools" / "mcp_server.py")],
            cwd=str(ROOT),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        self._queue: queue.Queue = queue.Queue()
        self._stderr_lines: list[str] = []
        self._stdout_thread = threading.Thread(target=self._read_stdout, daemon=True)
        self._stderr_thread = threading.Thread(target=self._read_stderr, daemon=True)
        self._stdout_thread.start()
        self._stderr_thread.start()
        self._closed = False

    def _read_stdout(self):
        try:
            for line in self.proc.stdout:
                self._queue.put(line)
        except Exception:  # pragma: no cover - 管道关闭
            pass

    def _read_stderr(self):
        try:
            for line in self.proc.stderr:
                self._stderr_lines.append(line)
        except Exception:  # pragma: no cover
            pass

    def send(self, message):
        self.proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    def recv(self, timeout=20):
        try:
            line = self._queue.get(timeout=timeout)
        except queue.Empty:
            raise AssertionError(
                "等待 MCP 响应超时；stderr=%r" % "".join(self._stderr_lines)
            )
        return json.loads(line)

    def call(self, msg_id, name, arguments):
        self.send(
            {
                "jsonrpc": "2.0",
                "id": msg_id,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            }
        )
        return self.recv()

    def stderr_text(self):
        return "".join(self._stderr_lines)

    def close(self):
        if self._closed:
            return self.proc.returncode
        self._closed = True
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        except Exception:
            pass
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=5)
        try:
            self._stdout_thread.join(timeout=2)
            self._stderr_thread.join(timeout=2)
        except Exception:
            pass
        for stream in (self.proc.stdout, self.proc.stderr):
            try:
                stream.close()
            except Exception:
                pass
        return self.proc.returncode


# ---------------------------------------------------------------------------
# 基类：临时 Store + 用户 / 项目 / 成员 / 提示词
# ---------------------------------------------------------------------------


class ExecCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.db_path = Path(self._tmp.name) / "v3_exec_test.db"
        self.store = Store(self.db_path)
        self.addCleanup(self.store.close)
        self._env_backup = {key: os.environ.get(key) for key in PLATFORM_ENV_KEYS}
        for key in PLATFORM_ENV_KEYS:
            os.environ.pop(key, None)
        self.addCleanup(self._restore_env)
        self._seed()

    def _restore_env(self):
        for key, value in self._env_backup.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _seed(self):
        now = now_iso()
        users = [
            ("u_owner", "项目负责人", "user", 0),
            ("u_editor", "协作者", "user", 0),
            ("u_viewer", "只读成员", "user", 0),
            ("u_other", "其他用户", "user", 0),
            ("u_admin", "管理员", "admin", 0),
        ]
        with self.store._conn:
            for uid, name, role, credits in users:
                self.store._conn.execute(
                    "INSERT INTO users (id, name, email, password_hash, role, status, credits, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (uid, name, uid + "@test.local", "x", role, "active", credits, now),
                )
        self.store.create_project(
            "p_test", "P-001", {"name": "拾光集市", "project_type": "course"}, {}, now, user_id="u_owner"
        )
        self.store.add_project_member("p_test", "u_editor", "editor", invited_by="u_owner")
        self.store.add_project_member("p_test", "u_viewer", "viewer", invited_by="u_owner")
        self.store.create_project("p_other", "P-002", {"name": "其他项目"}, {}, now, user_id="u_other")
        self._prompt("p_test", "requirements", PROMPT_TEXT, now)
        self._prompt("p_test", "requirements", PROMPT_TEXT_V2, now)
        self._prompt("p_test", "backend", BACKEND_PROMPT, now)

    def _prompt(self, project_id, agent_key, text, created_at=None):
        self.store.save_prompt(
            project_id,
            agent_key,
            text=text,
            detail="提示词摘要",
            detail_label="摘要",
            tokens=120,
            budget=2000,
            context_hash="ctx",
            fingerprint="fp",
            metadata_version=1,
            quality={"score": 80},
            source={},
            generation_meta={},
            created_at=created_at or now_iso(),
        )

    # -- 用户与凭证 ---------------------------------------------------------

    def owner(self):
        return _user("u_owner")

    def editor(self):
        return _user("u_editor")

    def viewer(self):
        return _user("u_viewer")

    def other(self):
        return _user("u_other")

    def admin(self):
        return _user("u_admin", role="admin")

    def _api_user(self, uid="u_owner", scopes=("read", "run")):
        created = billing.create_api_key(self.store, uid, "测试 Key", list(scopes))
        user = billing.authenticate_api_key(self.store, created["secret"])
        self.assertIsNotNone(user, "API Key 认证应成功")
        self.assertEqual(user["auth_via"], "api_key")
        return user

    def _use_platform_env(self):
        os.environ["ZC_PLATFORM_LLM_API_KEY"] = PLATFORM_KEY
        os.environ["ZC_PLATFORM_LLM_BASE_URL"] = "https://api.deepseek.com/v1"
        os.environ["ZC_PLATFORM_LLM_MODEL"] = "deepseek-chat"

    def _add_provider_key(self, uid="u_owner", api_key=BYOK_KEY):
        result = billing.add_provider_key(
            self.store, uid, {"provider": "deepseek", "api_key": api_key, "label": "我的 DeepSeek"}
        )
        return result["provider_key"]

    def _set_credits(self, uid, credits):
        with self.store._conn:
            self.store._conn.execute("UPDATE users SET credits = ? WHERE id = ?", (int(credits), uid))

    def _balance(self, uid):
        return int(billing.wallet(self.store, uid)["balance"])

    def _exec_row(self, eid):
        with self.store._lock:
            row = self.store._conn.execute("SELECT * FROM ai_executions WHERE id = ?", (eid,)).fetchone()
        return dict(row) if row else None

    def _task_row(self, tid):
        with self.store._lock:
            row = self.store._conn.execute("SELECT * FROM ai_tasks WHERE id = ?", (tid,)).fetchone()
        return dict(row) if row else None

    def _count_executions(self):
        with self.store._lock:
            row = self.store._conn.execute("SELECT COUNT(*) AS c FROM ai_executions").fetchone()
        return int(row["c"])

    def _usage_txns(self, uid):
        with self.store._lock:
            rows = self.store._conn.execute(
                "SELECT * FROM credit_transactions WHERE user_id = ? AND kind = 'usage' "
                "ORDER BY created_at DESC, rowid DESC",
                (uid,),
            ).fetchall()
        return [dict(r) for r in rows]

    def _expire_task(self, tid):
        with self.store._conn:
            self.store._conn.execute(
                "UPDATE ai_tasks SET expires_at = ? WHERE id = ?",
                ("2020-01-01T00:00:00+08:00", tid),
            )

    def _mk_task(self, body, user=None):
        return executor.create_task(self.store, user or self.owner(), body)


# ---------------------------------------------------------------------------
# 执行：演示 / 同步 / 异步 / 提示词
# ---------------------------------------------------------------------------


class DemoExecutionTests(ExecCase):
    def test_demo_sync_execution(self):
        exe = executor.create_execution(
            self.store, self.owner(), "p_test", {"agent_key": "requirements", "mode": "demo"}, async_run=False
        )
        self.assertRegex(exe["id"], r"^exe_[0-9a-f]{12}$")
        self.assertEqual(exe["project_id"], "p_test")
        self.assertEqual(exe["project_name"], "拾光集市")
        self.assertEqual(exe["agent_key"], "requirements")
        self.assertEqual(exe["agent_name"], "需求立项 Agent")
        self.assertEqual(exe["status"], "done")
        self.assertEqual(exe["source"], "demo")
        self.assertEqual(exe["provider"], "demo")
        self.assertEqual(exe["model"], "demo-engine")
        self.assertEqual(exe["credits"], 0)
        self.assertEqual(exe["prompt_version"], 2)
        self.assertEqual(exe["prompt_chars"], len(PROMPT_TEXT_V2))
        self.assertTrue(exe["prompt_excerpt"].startswith("【需求立项提示词 v2】"))
        self.assertEqual(exe["instruction"], "")
        self.assertEqual(exe["error"], "")
        self.assertEqual(exe["error_code"], "")
        self.assertEqual(exe["task_id"], "")
        self.assertEqual(exe["user_id"], "u_owner")
        self.assertGreater(exe["input_tokens"], 0)
        self.assertGreater(exe["output_tokens"], 0)
        self.assertTrue(exe["output"])
        self.assertIn("演示引擎", exe["output"])
        self.assertEqual(exe["output_chars"], len(exe["output"]))
        self.assertIsNotNone(exe["started_at"])
        self.assertIsNotNone(exe["finished_at"])
        self.assertGreaterEqual(exe["duration_ms"], 0)
        # 落库一致
        row = self._exec_row(exe["id"])
        self.assertEqual(row["status"], "done")
        self.assertEqual(row["output"], exe["output"])
        self.assertEqual(row["prompt_text"], PROMPT_TEXT_V2)
        self.assertEqual(row["credits"], 0)
        self.assertEqual(self._usage_txns("u_owner"), [])

    def test_default_mode_and_deterministic_and_source_alias(self):
        for body in (
            {"agent_key": "backend"},
            {"agent_key": "backend", "mode": "default"},
            {"agent_key": "backend", "mode": "deterministic"},
            {"agent_key": "backend", "source": "demo"},
            {"agent_key": "backend", "mode": "demo"},
        ):
            with self.subTest(body=body):
                exe = executor.create_execution(self.store, self.owner(), "p_test", body, async_run=False)
                self.assertEqual(exe["status"], "done", exe.get("error"))
                self.assertEqual(exe["source"], "demo")
                self.assertEqual(exe["credits"], 0)
                self.assertEqual(exe["agent_key"], "backend")
                self.assertEqual(exe["prompt_version"], 1)
                self.assertEqual(exe["prompt_chars"], len(BACKEND_PROMPT))
        self.assertEqual(self._balance("u_owner"), 0)
        self.assertEqual(self._usage_txns("u_owner"), [])

    def test_async_execution_runs_in_background(self):
        exe = executor.create_execution(
            self.store, self.owner(), "p_test", {"agent_key": "requirements", "mode": "demo"}, async_run=True
        )
        self.assertIn(exe["status"], ("queued", "running", "done"))
        deadline = time.time() + 20
        current = exe
        while time.time() < deadline:
            current = executor.get_execution(self.store, exe["id"], self.owner())
            if current["status"] in ("done", "failed"):
                break
            time.sleep(0.05)
        else:  # pragma: no cover - 极端慢机器
            self.fail("后台执行超时未完成，status=%s" % current["status"])
        self.assertEqual(current["status"], "done", current.get("error"))
        self.assertTrue(current["output"])
        self.assertEqual(current["source"], "demo")
        self.assertIsNotNone(current["finished_at"])
        self.assertEqual(current["error_code"], "")

    def test_prompt_assembly_and_instruction(self):
        captured = []

        def fake_chat(credential, messages, **kwargs):
            captured.append({"credential": dict(credential), "messages": messages, "kwargs": kwargs})
            return {
                "content": "## 交付成果\n\n已按提示词与补充指令产出。",
                "usage": {"prompt_tokens": 111, "completion_tokens": 222, "total_tokens": 333},
                "provider": "demo",
                "model": "demo-engine",
                "source": "demo",
                "billing": False,
            }

        with mock.patch.object(llm, "chat", side_effect=fake_chat):
            exe = executor.create_execution(
                self.store,
                self.owner(),
                "p_test",
                {
                    "agent_key": "requirements",
                    "mode": "demo",
                    "instruction": "补充验收标准，突出双标准要求",
                },
                async_run=False,
            )
        self.assertEqual(exe["status"], "done")
        self.assertEqual(exe["output"], "## 交付成果\n\n已按提示词与补充指令产出。")
        self.assertEqual(exe["input_tokens"], 111)
        self.assertEqual(exe["output_tokens"], 222)
        self.assertEqual(exe["instruction"], "补充验收标准，突出双标准要求")
        self.assertEqual(len(captured), 1)
        messages = captured[0]["messages"]
        self.assertEqual([m["role"] for m in messages], ["system", "user"])
        system = messages[0]["content"]
        self.assertIn("资深软件工程与项目管理助手", system)
        self.assertIn("直接产出可落地、可验收的中文成果", system)
        user = messages[1]["content"]
        self.assertIn(PROMPT_TEXT_V2, user)
        self.assertIn("【本次补充指令】", user)
        self.assertIn("补充验收标准，突出双标准要求", user)
        self.assertIn("直接产出完整成果", user)

    def test_prompt_override_uses_current_version_or_zero(self):
        captured = []

        def fake_chat(credential, messages, **kwargs):
            captured.append(messages)
            return {
                "content": "覆盖产物",
                "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
                "provider": "demo",
                "model": "demo-engine",
                "source": "demo",
                "billing": False,
            }

        override = "【临时提示词】只输出目录结构。"
        with mock.patch.object(llm, "chat", side_effect=fake_chat):
            # 项目已有该 agent 提示词：版本号沿用当前版本 2
            exe = executor.create_execution(
                self.store,
                self.owner(),
                "p_test",
                {"agent_key": "requirements", "mode": "demo", "prompt": override},
                async_run=False,
            )
            self.assertEqual(exe["status"], "done")
            self.assertEqual(exe["prompt_version"], 2)
            self.assertEqual(exe["prompt_chars"], len(override))
            self.assertIn(override, captured[0][1]["content"])
            self.assertNotIn(PROMPT_TEXT_V2, captured[0][1]["content"])
            row = self._exec_row(exe["id"])
            self.assertEqual(row["prompt_text"], override)

            # 项目没有该 agent 提示词，但传了 prompt 覆盖：版本号 0，可执行
            exe2 = executor.create_execution(
                self.store,
                self.owner(),
                "p_test",
                {"agent_key": "diagrams", "mode": "demo", "prompt": "【临时】画架构图"},
                async_run=False,
            )
            self.assertEqual(exe2["status"], "done")
            self.assertEqual(exe2["prompt_version"], 0)
            self.assertEqual(exe2["prompt_chars"], len("【临时】画架构图"))
            self.assertEqual(exe2["agent_name"], "图纸生成 Agent")
            self.assertEqual(self._exec_row(exe2["id"])["prompt_text"], "【临时】画架构图")

    def test_no_prompt_and_no_override_returns_404_and_creates_nothing(self):
        before = self._count_executions()
        err = _assert_api(
            self,
            executor.create_execution,
            self.store,
            self.owner(),
            "p_test",
            {"agent_key": "diagrams", "mode": "demo"},
            async_run=False,
            code="PROMPT_NOT_FOUND",
            status=404,
        )
        self.assertEqual(err.details.get("agent_key"), "diagrams")
        self.assertEqual(self._count_executions(), before)

    def test_validation_errors(self):
        before = self._count_executions()
        _assert_api(
            self, executor.create_execution, self.store, self.owner(), "p_test",
            {"agent_key": "nope"}, async_run=False, code="VALIDATION_FAILED", status=422,
        )
        _assert_api(
            self, executor.create_execution, self.store, self.owner(), "p_test",
            {}, async_run=False, code="VALIDATION_FAILED", status=422,
        )
        _assert_api(
            self, executor.create_execution, self.store, self.owner(), "p_test",
            {"agent_key": "requirements", "mode": "bogus"}, async_run=False,
            code="VALIDATION_FAILED", status=422,
        )
        _assert_api(
            self, executor.create_execution, self.store, self.owner(), "p_test",
            {"agent_key": "requirements", "instruction": "x" * 1001}, async_run=False,
            code="VALIDATION_FAILED", status=422,
        )
        _assert_api(
            self, executor.create_execution, self.store, self.owner(), "p_test",
            {"agent_key": "requirements", "prompt": 123}, async_run=False,
            code="VALIDATION_FAILED", status=422,
        )
        _assert_api(
            self, executor.create_execution, self.store, self.owner(), "p_missing",
            {"agent_key": "requirements"}, async_run=False, code="NOT_FOUND", status=404,
        )
        self.assertEqual(self._count_executions(), before)

    def test_instruction_too_long_checks_before_credential(self):
        err = _assert_api(
            self, executor.create_execution, self.store, self.owner(), "p_test",
            {"agent_key": "requirements", "instruction": "长" * 1001}, async_run=False,
            code="VALIDATION_FAILED", status=422,
        )
        self.assertEqual(err.details.get("max"), 1000)


# ---------------------------------------------------------------------------
# 执行：权限
# ---------------------------------------------------------------------------


class ExecutionPermissionTests(ExecCase):
    def test_viewer_cannot_execute(self):
        before = self._count_executions()
        _assert_api(
            self, executor.create_execution, self.store, self.viewer(), "p_test",
            {"agent_key": "requirements", "mode": "demo"}, async_run=False,
            code="FORBIDDEN", status=403,
        )
        self.assertEqual(self._count_executions(), before)

    def test_outsider_cannot_execute(self):
        _assert_api(
            self, executor.create_execution, self.store, self.other(), "p_test",
            {"agent_key": "requirements", "mode": "demo"}, async_run=False,
            code="FORBIDDEN", status=403,
        )

    def test_editor_and_admin_can_execute(self):
        exe = executor.create_execution(
            self.store, self.editor(), "p_test", {"agent_key": "requirements", "mode": "demo"}, async_run=False
        )
        self.assertEqual(exe["status"], "done")
        self.assertEqual(exe["user_id"], "u_editor")
        exe2 = executor.create_execution(
            self.store, self.admin(), "p_test", {"agent_key": "requirements", "mode": "demo"}, async_run=False
        )
        self.assertEqual(exe2["status"], "done")
        self.assertEqual(exe2["user_id"], "u_admin")

    def test_api_key_scope_enforcement(self):
        read_key = self._api_user("u_owner", ("read",))
        before = self._count_executions()
        _assert_api(
            self, executor.create_execution, self.store, read_key, "p_test",
            {"agent_key": "requirements", "mode": "demo"}, async_run=False,
            code="FORBIDDEN", status=403,
        )
        self.assertEqual(self._count_executions(), before)

        run_key = self._api_user("u_owner", ("read", "run"))
        exe = executor.create_execution(
            self.store, run_key, "p_test", {"agent_key": "requirements", "mode": "demo"}, async_run=False
        )
        self.assertEqual(exe["status"], "done")
        row = self._exec_row(exe["id"])
        self.assertEqual(row["api_key_id"], run_key["api_key_id"])
        self.assertEqual(row["user_id"], "u_owner")

    def test_get_execution_permissions(self):
        exe = executor.create_execution(
            self.store, self.owner(), "p_test", {"agent_key": "requirements", "mode": "demo"}, async_run=False
        )
        # owner / editor / viewer（成员可读，含 output 全文）/ admin 均可查看
        for user in (self.owner(), self.editor(), self.viewer(), self.admin()):
            with self.subTest(uid=user["id"]):
                got = executor.get_execution(self.store, exe["id"], user)
                self.assertEqual(got["id"], exe["id"])
                self.assertEqual(got["output"], exe["output"])
                self.assertEqual(got["status"], "done")
        # 非成员不可查看
        _assert_api(
            self, executor.get_execution, self.store, exe["id"], self.other(),
            code="FORBIDDEN", status=403,
        )
        # 只读 API Key 可读
        read_key = self._api_user("u_owner", ("read",))
        self.assertEqual(executor.get_execution(self.store, exe["id"], read_key)["id"], exe["id"])
        # 其他用户的只读 Key 不可读
        other_key = self._api_user("u_other", ("read",))
        _assert_api(
            self, executor.get_execution, self.store, exe["id"], other_key,
            code="FORBIDDEN", status=403,
        )
        _assert_api(
            self, executor.get_execution, self.store, "exe_missing", self.owner(),
            code="NOT_FOUND", status=404,
        )

    def test_list_executions_shape_filters_and_limits(self):
        exe1 = executor.create_execution(
            self.store, self.owner(), "p_test", {"agent_key": "requirements", "mode": "demo"}, async_run=False
        )
        exe2 = executor.create_execution(
            self.store, self.editor(), "p_test", {"agent_key": "backend", "mode": "demo"}, async_run=False
        )
        exe3 = executor.create_execution(
            self.store, self.owner(), "p_test", {"agent_key": "requirements", "mode": "demo"}, async_run=False
        )
        data = executor.list_executions(self.store, self.owner(), "p_test")
        self.assertEqual(set(data.keys()), {"items", "total"})
        self.assertEqual(data["total"], 3)
        self.assertEqual([item["id"] for item in data["items"]], [exe3["id"], exe2["id"], exe1["id"]])
        for item in data["items"]:
            self.assertNotIn("output", item, "列表不应包含 output 全文")
            self.assertNotIn("prompt_text", item)
            self.assertIn("output_excerpt", item)
            self.assertIn("prompt_excerpt", item)
            self.assertIn("error_code", item)
            self.assertEqual(item["project_name"], "拾光集市")

        filtered = executor.list_executions(self.store, self.owner(), "p_test", agent_key="backend")
        self.assertEqual(filtered["total"], 1)
        self.assertEqual(filtered["items"][0]["id"], exe2["id"])
        self.assertEqual(filtered["items"][0]["user_id"], "u_editor")

        limited = executor.list_executions(self.store, self.owner(), "p_test", limit=1)
        self.assertEqual(limited["total"], 3)
        self.assertEqual(len(limited["items"]), 1)
        self.assertEqual(limited["items"][0]["id"], exe3["id"])

        # 成员（viewer/editor）可读、非成员 403、管理员可读
        self.assertEqual(executor.list_executions(self.store, self.viewer(), "p_test")["total"], 3)
        self.assertEqual(executor.list_executions(self.store, self.editor(), "p_test")["total"], 3)
        self.assertEqual(executor.list_executions(self.store, self.admin(), "p_test")["total"], 3)
        _assert_api(
            self, executor.list_executions, self.store, self.other(), "p_test",
            code="FORBIDDEN", status=403,
        )
        _assert_api(
            self, executor.list_executions, self.store, self.owner(), "p_missing",
            code="NOT_FOUND", status=404,
        )
        read_key = self._api_user("u_owner", ("read",))
        self.assertEqual(executor.list_executions(self.store, read_key, "p_test")["total"], 3)

    def test_delete_execution_permissions_and_hard_delete(self):
        exe = executor.create_execution(
            self.store, self.owner(), "p_test", {"agent_key": "requirements", "mode": "demo"}, async_run=False
        )
        _assert_api(
            self, executor.delete_execution, self.store, self.viewer(), exe["id"],
            code="FORBIDDEN", status=403,
        )
        _assert_api(
            self, executor.delete_execution, self.store, self.other(), exe["id"],
            code="FORBIDDEN", status=403,
        )
        read_key = self._api_user("u_owner", ("read",))
        _assert_api(
            self, executor.delete_execution, self.store, read_key, exe["id"],
            code="FORBIDDEN", status=403,
        )
        self.assertEqual(self._exec_row(exe["id"])["id"], exe["id"])

        # editor（项目写权限）可删；返回 {"ok": True}；硬删后 404
        self.assertEqual(executor.delete_execution(self.store, self.editor(), exe["id"]), {"ok": True})
        self.assertIsNone(self._exec_row(exe["id"]))
        _assert_api(
            self, executor.get_execution, self.store, exe["id"], self.owner(),
            code="NOT_FOUND", status=404,
        )
        _assert_api(
            self, executor.delete_execution, self.store, self.owner(), exe["id"],
            code="NOT_FOUND", status=404,
        )

        # 管理员可删除；run scope Key 可删除
        exe2 = executor.create_execution(
            self.store, self.owner(), "p_test", {"agent_key": "requirements", "mode": "demo"}, async_run=False
        )
        self.assertEqual(executor.delete_execution(self.store, self.admin(), exe2["id"]), {"ok": True})
        exe3 = executor.create_execution(
            self.store, self.owner(), "p_test", {"agent_key": "requirements", "mode": "demo"}, async_run=False
        )
        run_key = self._api_user("u_owner", ("read", "run"))
        self.assertEqual(executor.delete_execution(self.store, run_key, exe3["id"]), {"ok": True})
        self.assertIsNone(self._exec_row(exe3["id"]))


# ---------------------------------------------------------------------------
# 执行：平台计费
# ---------------------------------------------------------------------------


class PlatformBillingTests(ExecCase):
    def test_platform_billing_success(self):
        self._use_platform_env()
        self._set_credits("u_owner", 10)
        captured = []
        fake = _fake_urlopen(captured, content=RESULT_TEXT, prompt_tokens=1200, completion_tokens=800)
        with mock.patch.object(llm, "_urlopen", side_effect=fake):
            exe = executor.create_execution(
                self.store,
                self.owner(),
                "p_test",
                {"agent_key": "requirements", "mode": "platform", "instruction": "补充验收标准"},
                async_run=False,
            )
        self.assertEqual(exe["status"], "done", exe.get("error"))
        self.assertEqual(exe["source"], "platform")
        self.assertEqual(exe["provider"], "deepseek")
        self.assertEqual(exe["model"], "deepseek-chat")
        self.assertEqual(exe["credits"], 3)  # ceil((1200 + 2*800)/1000) = 3
        self.assertEqual(exe["input_tokens"], 1200)
        self.assertEqual(exe["output_tokens"], 800)
        self.assertEqual(exe["output"], RESULT_TEXT)
        self.assertEqual(exe["error"], "")
        self.assertEqual(exe["error_code"], "")

        self.assertEqual(self._balance("u_owner"), 7)
        txns = self._usage_txns("u_owner")
        self.assertEqual(len(txns), 1)
        self.assertEqual(txns[0]["amount"], -3)
        self.assertEqual(txns[0]["ref_type"], "execution")
        self.assertEqual(txns[0]["ref_id"], exe["id"])
        self.assertEqual(txns[0]["title"], "AI 执行 · 需求立项 Agent")

        # 发往模型服务的请求：system + user（提示词全文 + 补充指令），平台 Key 不泄漏到执行记录
        self.assertEqual(len(captured), 1)
        req = captured[0]
        self.assertEqual(req["url"], "https://api.deepseek.com/v1/chat/completions")
        self.assertEqual(req["authorization"], "Bearer " + PLATFORM_KEY)
        body = req["body"]
        self.assertEqual(body["model"], "deepseek-chat")
        self.assertIs(body["stream"], False)
        messages = body["messages"]
        self.assertEqual([m["role"] for m in messages], ["system", "user"])
        self.assertIn("资深软件工程与项目管理助手", messages[0]["content"])
        self.assertIn("直接产出可落地、可验收的中文成果", messages[0]["content"])
        self.assertIn(PROMPT_TEXT_V2, messages[1]["content"])
        self.assertIn("【本次补充指令】", messages[1]["content"])
        self.assertIn("补充验收标准", messages[1]["content"])
        self.assertNotIn(PLATFORM_KEY, json.dumps(exe, ensure_ascii=False))
        self.assertNotIn(PLATFORM_KEY, json.dumps(self._exec_row(exe["id"]), ensure_ascii=False, default=str))

    def test_platform_insufficient_credits_returns_402_without_record(self):
        self._use_platform_env()
        self._set_credits("u_owner", 0)
        captured = []
        before = self._count_executions()
        with mock.patch.object(llm, "_urlopen", side_effect=_fake_urlopen(captured)):
            err = _assert_api(
                self,
                executor.create_execution,
                self.store,
                self.owner(),
                "p_test",
                {"agent_key": "requirements", "mode": "platform"},
                async_run=False,
                code="INSUFFICIENT_CREDITS",
                status=402,
            )
        self.assertEqual(err.details.get("balance"), 0)
        self.assertEqual(err.details.get("needed"), 1)
        self.assertEqual(err.details.get("source"), "platform")
        self.assertEqual(self._count_executions(), before, "余额不足不应创建执行记录")
        self.assertEqual(captured, [], "余额不足不应调用模型服务")
        self.assertEqual(self._balance("u_owner"), 0)
        self.assertEqual(self._usage_txns("u_owner"), [])

    def test_platform_partial_charge_caps_at_balance(self):
        self._use_platform_env()
        self._set_credits("u_owner", 2)  # 应付 3，余额仅 2 → 按余额封顶实扣 2
        captured = []
        with mock.patch.object(llm, "_urlopen", side_effect=_fake_urlopen(captured, prompt_tokens=1200, completion_tokens=800)):
            exe = executor.create_execution(
                self.store, self.owner(), "p_test", {"agent_key": "requirements", "mode": "platform"}, async_run=False
            )
        self.assertEqual(exe["status"], "done", exe.get("error"))
        self.assertEqual(exe["credits"], 2)
        self.assertEqual(self._balance("u_owner"), 0)
        txns = self._usage_txns("u_owner")
        self.assertEqual(len(txns), 1)
        self.assertEqual(txns[0]["amount"], -2)
        self.assertEqual(txns[0]["ref_id"], exe["id"])

    def test_platform_llm_failure_marks_execution_failed(self):
        self._use_platform_env()
        self._set_credits("u_owner", 10)
        before_txns = len(self._usage_txns("u_owner"))
        timeout = ApiError("LLM_TIMEOUT", "模型服务响应超时", 504, {"provider": "deepseek", "model": "deepseek-chat"})
        with mock.patch.object(llm, "_urlopen", side_effect=timeout):
            exe = executor.create_execution(
                self.store, self.owner(), "p_test", {"agent_key": "requirements", "mode": "platform"}, async_run=False
            )
        self.assertEqual(exe["status"], "failed")
        self.assertEqual(exe["error_code"], "LLM_TIMEOUT")
        self.assertEqual(exe["error"], "LLM_TIMEOUT: 模型服务响应超时")
        self.assertEqual(exe["output"], "")
        self.assertEqual(exe["credits"], 0)
        self.assertEqual(exe["input_tokens"], 0)
        self.assertEqual(exe["output_tokens"], 0)
        self.assertIsNotNone(exe["finished_at"])
        self.assertEqual(self._balance("u_owner"), 10, "模型失败不应扣费")
        self.assertEqual(len(self._usage_txns("u_owner")), before_txns)
        row = self._exec_row(exe["id"])
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["error"], "LLM_TIMEOUT: 模型服务响应超时")
        self.assertEqual(row["credits"], 0)

    def test_platform_not_configured_returns_503(self):
        self._set_credits("u_owner", 10)
        before = self._count_executions()
        err = _assert_api(
            self, executor.create_execution, self.store, self.owner(), "p_test",
            {"agent_key": "requirements", "mode": "platform"}, async_run=False,
            code="PLATFORM_AI_NOT_CONFIGURED", status=503,
        )
        self.assertEqual(err.details.get("source"), "platform")
        self.assertEqual(self._count_executions(), before)
        self.assertEqual(self._balance("u_owner"), 10)

    def test_auto_mode_with_platform_env_resolves_to_platform(self):
        self._use_platform_env()
        self._set_credits("u_owner", 10)
        captured = []
        with mock.patch.object(llm, "_urlopen", side_effect=_fake_urlopen(captured, prompt_tokens=1000, completion_tokens=500)):
            exe = executor.create_execution(
                self.store, self.owner(), "p_test", {"agent_key": "requirements"}, async_run=False
            )
        self.assertEqual(exe["status"], "done", exe.get("error"))
        self.assertEqual(exe["source"], "platform")
        self.assertEqual(exe["credits"], 2)  # ceil((1000 + 2*500)/1000) = 2
        self.assertEqual(self._balance("u_owner"), 8)
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0]["authorization"], "Bearer " + PLATFORM_KEY)

    def test_auto_mode_without_platform_falls_back_to_demo(self):
        self._set_credits("u_owner", 10)
        exe = executor.create_execution(
            self.store, self.owner(), "p_test", {"agent_key": "requirements"}, async_run=False
        )
        self.assertEqual(exe["status"], "done", exe.get("error"))
        self.assertEqual(exe["source"], "demo")
        self.assertEqual(exe["credits"], 0)
        self.assertEqual(self._balance("u_owner"), 10)


# ---------------------------------------------------------------------------
# 执行：BYOK
# ---------------------------------------------------------------------------


class ByokExecutionTests(ExecCase):
    def test_byok_charges_zero(self):
        self._set_credits("u_owner", 10)
        key = self._add_provider_key("u_owner")
        captured = []
        with mock.patch.object(llm, "_urlopen", side_effect=_fake_urlopen(captured, content=RESULT_TEXT)):
            exe = executor.create_execution(
                self.store, self.owner(), "p_test", {"agent_key": "requirements", "mode": "byok"}, async_run=False
            )
        self.assertEqual(exe["status"], "done", exe.get("error"))
        self.assertEqual(exe["source"], "byok")
        self.assertEqual(exe["provider"], "deepseek")
        self.assertEqual(exe["model"], "deepseek-chat")
        self.assertEqual(exe["credits"], 0)
        self.assertEqual(exe["output"], RESULT_TEXT)
        self.assertEqual(self._balance("u_owner"), 10, "BYOK 不应扣积分")
        self.assertEqual(self._usage_txns("u_owner"), [])
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0]["authorization"], "Bearer " + BYOK_KEY)
        self.assertTrue(captured[0]["url"].endswith("/chat/completions"))
        self.assertIn("deepseek", captured[0]["url"])
        row = self._exec_row(exe["id"])
        self.assertEqual(row["provider_key_id"], key["id"])
        self.assertEqual(row["source"], "byok")
        self.assertEqual(row["credits"], 0)
        dumped = json.dumps({"exe": exe, "row": row}, ensure_ascii=False, default=str)
        self.assertNotIn(BYOK_KEY, dumped, "BYOK Key 不得落入执行记录/返回值")

    def test_byok_explicit_key_id_and_model_override(self):
        self._add_provider_key("u_owner")
        key2 = self._add_provider_key("u_owner", api_key="sk-byok-second-key-987654321")
        captured = []
        with mock.patch.object(llm, "_urlopen", side_effect=_fake_urlopen(captured, content="ok")):
            exe = executor.create_execution(
                self.store,
                self.owner(),
                "p_test",
                {
                    "agent_key": "requirements",
                    "mode": "byok",
                    "provider_key_id": key2["id"],
                    "model": "deepseek-reasoner",
                },
                async_run=False,
            )
        self.assertEqual(exe["status"], "done", exe.get("error"))
        self.assertEqual(exe["source"], "byok")
        self.assertEqual(exe["model"], "deepseek-reasoner")
        self.assertEqual(exe["credits"], 0)
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0]["body"]["model"], "deepseek-reasoner")
        self.assertEqual(captured[0]["authorization"], "Bearer sk-byok-second-key-987654321")
        self.assertEqual(self._exec_row(exe["id"])["provider_key_id"], key2["id"])

    def test_byok_without_key_returns_422(self):
        before = self._count_executions()
        err = _assert_api(
            self, executor.create_execution, self.store, self.editor(), "p_test",
            {"agent_key": "requirements", "mode": "byok"}, async_run=False,
            code="PROVIDER_KEY_REQUIRED", status=422,
        )
        self.assertEqual(err.details.get("source"), "byok")
        self.assertEqual(self._count_executions(), before)

    def test_byok_unknown_key_id_returns_422(self):
        self._add_provider_key("u_owner")
        before = self._count_executions()
        _assert_api(
            self, executor.create_execution, self.store, self.owner(), "p_test",
            {"agent_key": "requirements", "mode": "byok", "provider_key_id": "pk_missing"},
            async_run=False, code="PROVIDER_KEY_REQUIRED", status=422,
        )
        self.assertEqual(self._count_executions(), before)


# ---------------------------------------------------------------------------
# Bridge 任务
# ---------------------------------------------------------------------------


class BridgeTaskTests(ExecCase):
    def test_create_task_doc_path(self):
        self._set_credits("u_owner", 5)
        task = self._mk_task({"project_id": "p_test", "agent_key": "requirements"})
        self.assertRegex(task["id"], r"^t_[0-9a-f]{10}$")
        self.assertEqual(task["status"], "pending")
        self.assertEqual(task["project_id"], "p_test")
        self.assertEqual(task["project_name"], "拾光集市")
        self.assertEqual(task["agent_key"], "requirements")
        self.assertEqual(task["agent_name"], "需求立项 Agent")
        self.assertEqual(task["prompt_version"], 2)
        self.assertEqual(task["prompt_chars"], len(PROMPT_TEXT_V2))
        self.assertTrue(task["prompt_excerpt"].startswith("【需求立项提示词 v2】"))
        self.assertEqual(task["instruction"], "")
        self.assertEqual(task["title"], "拾光集市 · 需求立项 Agent")
        self.assertEqual(task["user_id"], "u_owner")
        self.assertEqual(task["claimed_at"], None)
        self.assertEqual(task["finished_at"], None)
        self.assertEqual(task["execution_id"], "")
        self.assertEqual(task["error"], "")
        self.assertEqual(task["error_code"], "")
        self.assertNotIn("prompt_text", task, "创建响应不含 prompt_text（认领时给全文）")
        self.assertNotIn("output", task)

        created = _parse_iso(task["created_at"])
        expires = _parse_iso(task["expires_at"])
        self.assertEqual(expires - created, timedelta(hours=24))

        mcp = task["mcp"]
        self.assertEqual(mcp["server"], "tools/mcp_server.py")
        self.assertEqual(mcp["tools"], MCP_TOOL_NAMES)
        self.assertEqual(mcp["claim_path"], "/api/ai/tasks/%s/claim" % task["id"])
        self.assertEqual(mcp["result_path"], "/api/ai/tasks/%s/result" % task["id"])
        self.assertEqual(mcp["prompt_text_available_on"], "claim")
        self.assertTrue(mcp["hint"])

        row = self._task_row(task["id"])
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["prompt_text"], PROMPT_TEXT_V2)
        self.assertEqual(row["user_id"], "u_owner")
        self.assertEqual(row["execution_id"], "")
        self.assertEqual(self._balance("u_owner"), 5, "创建任务不应扣费")
        self.assertEqual(self._count_executions(), 0)

    def test_create_task_standalone_prompt_and_title(self):
        task = self._mk_task({"prompt_text": "# 独立任务\n请分析项目风险并给出缓解措施", "title": "风险分析"})
        self.assertRegex(task["id"], r"^t_[0-9a-f]{10}$")
        self.assertEqual(task["project_id"], "")
        self.assertEqual(task["project_name"], "")
        self.assertEqual(task["agent_key"], "")
        self.assertEqual(task["agent_name"], "")
        self.assertEqual(task["prompt_version"], 0)
        self.assertEqual(task["prompt_chars"], len("# 独立任务\n请分析项目风险并给出缓解措施"))
        # 无项目名/Agent 名时，标题取提示词首个非空行（去 #）
        self.assertEqual(task["title"], "独立任务")
        self.assertNotIn("prompt_text", task)
        self.assertEqual(task["mcp"]["claim_path"], "/api/ai/tasks/%s/claim" % task["id"])
        row = self._task_row(task["id"])
        self.assertEqual(row["prompt_text"], "# 独立任务\n请分析项目风险并给出缓解措施")
        self.assertEqual(row["project_id"], "")

    def test_create_task_prompt_override(self):
        override = "【覆盖提示词】只输出验收标准清单"
        # 已有提示词：版本号沿用当前 2
        task = self._mk_task(
            {"project_id": "p_test", "agent_key": "requirements", "prompt_text": override, "instruction": "只输出验收标准"}
        )
        self.assertEqual(task["prompt_version"], 2)
        self.assertEqual(task["prompt_chars"], len(override))
        self.assertEqual(task["instruction"], "只输出验收标准")
        self.assertEqual(task["title"], "拾光集市 · 需求立项 Agent")
        self.assertNotIn("prompt_text", task)
        self.assertEqual(self._task_row(task["id"])["prompt_text"], override)

        # 无已有提示词 + 覆盖：版本号 0
        task2 = self._mk_task({"project_id": "p_test", "agent_key": "diagrams", "prompt_text": "【临时】画架构图"})
        self.assertEqual(task2["prompt_version"], 0)
        self.assertEqual(task2["agent_name"], "图纸生成 Agent")
        self.assertEqual(task2["title"], "拾光集市 · 图纸生成 Agent")
        self.assertEqual(self._task_row(task2["id"])["prompt_text"], "【临时】画架构图")

        # prompt_text 为空白：视为未传，回退项目当前提示词
        task3 = self._mk_task({"project_id": "p_test", "agent_key": "requirements", "prompt_text": "   "})
        self.assertEqual(task3["prompt_chars"], len(PROMPT_TEXT_V2))
        self.assertEqual(task3["prompt_version"], 2)

    def test_create_task_validation_and_errors(self):
        before = self._count_executions()
        _assert_api(
            self, executor.create_task, self.store, self.owner(), {},
            code="VALIDATION_FAILED", status=422,
        )
        _assert_api(
            self, executor.create_task, self.store, self.owner(), {"project_id": "p_test"},
            code="VALIDATION_FAILED", status=422,
        )
        _assert_api(
            self, executor.create_task, self.store, self.owner(), {"agent_key": "requirements"},
            code="VALIDATION_FAILED", status=422,
        )
        _assert_api(
            self, executor.create_task, self.store, self.owner(), {"prompt_text": "   "},
            code="VALIDATION_FAILED", status=422,
        )
        _assert_api(
            self, executor.create_task, self.store, self.owner(),
            {"project_id": "p_test", "agent_key": "nope"},
            code="VALIDATION_FAILED", status=422,
        )
        _assert_api(
            self, executor.create_task, self.store, self.owner(),
            {"project_id": "p_test", "agent_key": "requirements", "instruction": "x" * 1001},
            code="VALIDATION_FAILED", status=422,
        )
        _assert_api(
            self, executor.create_task, self.store, self.owner(),
            {"project_id": "p_test", "agent_key": "requirements", "title": "x" * 81},
            code="VALIDATION_FAILED", status=422,
        )
        _assert_api(
            self, executor.create_task, self.store, self.owner(),
            {"project_id": "p_test", "agent_key": "requirements", "prompt_text": 123},
            code="VALIDATION_FAILED", status=422,
        )
        # 项目存在但没有该 agent 提示词，且未覆盖 → 404 PROMPT_NOT_FOUND
        _assert_api(
            self, executor.create_task, self.store, self.owner(),
            {"project_id": "p_test", "agent_key": "diagrams"},
            code="PROMPT_NOT_FOUND", status=404,
        )
        # 无项目权限 → 403；项目不存在 → 404
        _assert_api(
            self, executor.create_task, self.store, self.owner(),
            {"project_id": "p_other", "agent_key": "requirements"},
            code="FORBIDDEN", status=403,
        )
        _assert_api(
            self, executor.create_task, self.store, self.owner(),
            {"project_id": "p_missing", "agent_key": "requirements"},
            code="NOT_FOUND", status=404,
        )
        with self.store._lock:
            count = self.store._conn.execute("SELECT COUNT(*) AS c FROM ai_tasks").fetchone()["c"]
        self.assertEqual(int(count), 0, "校验失败不应创建任务")
        self.assertEqual(self._count_executions(), before)

    def test_create_task_scope(self):
        read_key = self._api_user("u_owner", ("read",))
        _assert_api(
            self, executor.create_task, self.store, read_key,
            {"project_id": "p_test", "agent_key": "requirements"},
            code="FORBIDDEN", status=403,
        )
        run_key = self._api_user("u_owner", ("read", "run"))
        task = executor.create_task(
            self.store, run_key, {"project_id": "p_test", "agent_key": "requirements"}
        )
        self.assertEqual(task["id"], self._task_row(task["id"])["id"])
        self.assertEqual(task["user_id"], "u_owner")
        self.assertEqual(self._task_row(task["id"])["api_key_id"], run_key["api_key_id"])

    def test_list_tasks_visibility_filters_and_order(self):
        t_req = self._mk_task({"project_id": "p_test", "agent_key": "requirements"})
        t_backend = self._mk_task({"project_id": "p_test", "agent_key": "backend"})
        executor.claim_task(self.store, self.owner(), t_backend["id"])
        t_done = self._mk_task({"prompt_text": "# 已完成任务\n输出需求文档"})
        executor.claim_task(self.store, self.owner(), t_done["id"])
        executor.submit_task_result(self.store, self.owner(), t_done["id"], {"result_text": "done 结果"})
        t_failed = self._mk_task({"prompt_text": "# 失败任务\n外部调用失败"})
        executor.submit_task_result(self.store, self.owner(), t_failed["id"], {"status": "failed", "error": "上游超时"})
        t_expired = self._mk_task({"project_id": "p_test", "agent_key": "requirements"})
        self._expire_task(t_expired["id"])
        t_other = self._mk_task({"prompt_text": "其他用户的任务"}, user=self.other())
        t_editor = self._mk_task({"project_id": "p_test", "agent_key": "requirements"}, user=self.editor())

        # owner 默认：可见项目任务 + 自己的独立任务；排除 failed / expired / 他人的独立任务
        data = executor.list_tasks(self.store, self.owner())
        self.assertEqual(set(data.keys()), {"items", "total"})
        self.assertEqual(data["total"], 4)
        self.assertEqual(
            [item["id"] for item in data["items"]],
            [t_editor["id"], t_done["id"], t_backend["id"], t_req["id"]],
            "按创建时间/插入顺序倒序",
        )
        for item in data["items"]:
            self.assertNotIn("prompt_text", item)
            self.assertNotIn("output", item)
            self.assertIn("output_excerpt", item)
            self.assertIn("prompt_excerpt", item)
            self.assertIn("title", item)
            self.assertIn("expires_at", item)

        # 状态过滤
        self.assertEqual(
            [item["id"] for item in executor.list_tasks(self.store, self.owner(), status="pending")["items"]],
            [t_editor["id"], t_req["id"]],
        )
        claimed = executor.list_tasks(self.store, self.owner(), status="claimed")
        self.assertEqual(claimed["total"], 1)
        self.assertEqual(claimed["items"][0]["id"], t_backend["id"])
        self.assertEqual(claimed["items"][0]["status"], "claimed")
        done = executor.list_tasks(self.store, self.owner(), status="done")
        self.assertEqual(done["total"], 1)
        self.assertEqual(done["items"][0]["id"], t_done["id"])
        self.assertEqual(done["items"][0]["output_excerpt"], "done 结果")
        failed = executor.list_tasks(self.store, self.owner(), status="failed")
        self.assertEqual(failed["total"], 1)
        self.assertEqual(failed["items"][0]["id"], t_failed["id"])
        self.assertEqual(failed["items"][0]["error"], "上游超时")
        expired = executor.list_tasks(self.store, self.owner(), status="expired")
        self.assertEqual(expired["total"], 1)
        self.assertEqual(expired["items"][0]["id"], t_expired["id"])
        self.assertEqual(expired["items"][0]["status"], "expired")
        all_tasks = executor.list_tasks(self.store, self.owner(), status="all")
        self.assertEqual(all_tasks["total"], 6)
        self.assertEqual(
            {item["id"] for item in all_tasks["items"]},
            {t_req["id"], t_backend["id"], t_done["id"], t_failed["id"], t_expired["id"], t_editor["id"]},
        )

        # 项目过滤
        proj = executor.list_tasks(self.store, self.owner(), project_id="p_test")
        self.assertEqual({item["id"] for item in proj["items"]}, {t_req["id"], t_backend["id"], t_editor["id"]})
        proj_all = executor.list_tasks(self.store, self.owner(), project_id="p_test", status="all")
        self.assertEqual(
            {item["id"] for item in proj_all["items"]},
            {t_req["id"], t_backend["id"], t_editor["id"], t_expired["id"]},
        )

        # limit 只截断 items，不影响 total
        lim = executor.list_tasks(self.store, self.owner(), limit=2)
        self.assertEqual(lim["total"], 4)
        self.assertEqual(len(lim["items"]), 2)

        # 其他用户：只看自己的（无项目权限，看不到 p_test 的任务）
        other_list = executor.list_tasks(self.store, self.other())
        self.assertEqual(other_list["total"], 1)
        self.assertEqual(other_list["items"][0]["id"], t_other["id"])
        self.assertEqual(executor.list_tasks(self.store, self.other(), status="all")["total"], 1)

        # 协作者/只读成员：项目任务可见，看不到 owner 的独立任务
        for user in (self.editor(), self.viewer()):
            with self.subTest(uid=user["id"]):
                got = executor.list_tasks(self.store, user)
                self.assertEqual({item["id"] for item in got["items"]}, {t_req["id"], t_backend["id"], t_editor["id"]})

        # 管理员：全部可见
        admin_default = executor.list_tasks(self.store, self.admin())
        self.assertEqual(
            {item["id"] for item in admin_default["items"]},
            {t_req["id"], t_backend["id"], t_done["id"], t_editor["id"], t_other["id"]},
        )
        admin_all = executor.list_tasks(self.store, self.admin(), status="all")
        self.assertEqual(admin_all["total"], 7)

        # 只读 API Key 可列（默认与 owner 一致）
        read_key = self._api_user("u_owner", ("read",))
        self.assertEqual(executor.list_tasks(self.store, read_key)["total"], 4)

        # 非法 status / 不存在项目（status 是 list_tasks 的位置参数，避免与断言函数的 status 关键字冲突）
        _assert_api(
            self, executor.list_tasks, self.store, self.owner(), "unknown",
            code="VALIDATION_FAILED", status=422,
        )
        _assert_api(
            self, executor.list_tasks, self.store, self.owner(), None, "p_missing",
            code="NOT_FOUND", status=404,
        )
        _assert_api(
            self, executor.list_tasks, self.store, self.other(), project_id="p_test",
            code="FORBIDDEN", status=403,
        )

    def test_get_task_shapes_and_access(self):
        t = self._mk_task({"project_id": "p_test", "agent_key": "requirements"})
        # 项目成员/管理员可读全文，非成员 403
        for user in (self.owner(), self.editor(), self.viewer(), self.admin()):
            with self.subTest(uid=user["id"]):
                got = executor.get_task(self.store, user, t["id"])
                self.assertEqual(got["id"], t["id"])
                self.assertEqual(got["prompt_text"], PROMPT_TEXT_V2, "详情应含 prompt_text 全文")
                self.assertEqual(got["output"], "")
                self.assertEqual(got["title"], "拾光集市 · 需求立项 Agent")
        _assert_api(
            self, executor.get_task, self.store, self.other(), t["id"],
            code="FORBIDDEN", status=403,
        )
        _assert_api(
            self, executor.get_task, self.store, self.owner(), "t_missing",
            code="NOT_FOUND", status=404,
        )
        read_key = self._api_user("u_owner", ("read",))
        self.assertEqual(executor.get_task(self.store, read_key, t["id"])["prompt_text"], PROMPT_TEXT_V2)

        # 独立任务：作者/管理员可读，其他普通用户不可读
        t2 = self._mk_task({"prompt_text": "独立任务正文"})
        self.assertEqual(executor.get_task(self.store, self.owner(), t2["id"])["prompt_text"], "独立任务正文")
        self.assertEqual(executor.get_task(self.store, self.admin(), t2["id"])["id"], t2["id"])
        _assert_api(
            self, executor.get_task, self.store, self.other(), t2["id"],
            code="FORBIDDEN", status=403,
        )
        _assert_api(
            self, executor.get_task, self.store, self.viewer(), t2["id"],
            code="FORBIDDEN", status=403,
        )

    def test_claim_flow(self):
        t = self._mk_task({"project_id": "p_test", "agent_key": "requirements"})
        claimed = executor.claim_task(self.store, self.owner(), t["id"])
        self.assertEqual(claimed["status"], "claimed")
        self.assertIsNotNone(claimed["claimed_at"])
        self.assertEqual(claimed["prompt_text"], PROMPT_TEXT_V2, "认领时返回提示词全文")
        self.assertEqual(claimed["output"], "")
        self.assertEqual(claimed["execution_id"], "")
        self.assertEqual(claimed["title"], "拾光集市 · 需求立项 Agent")
        row = self._task_row(t["id"])
        self.assertEqual(row["status"], "claimed")
        self.assertEqual(row["claimed_at"], claimed["claimed_at"])

        # 重复认领 → 409 TASK_ALREADY_CLAIMED
        err = _assert_api(
            self, executor.claim_task, self.store, self.owner(), t["id"],
            code="TASK_ALREADY_CLAIMED", status=409,
        )
        self.assertIn("claimed_at", err.details)

        # 非项目成员不可认领；不存在 404
        t2 = self._mk_task({"project_id": "p_test", "agent_key": "backend"})
        _assert_api(
            self, executor.claim_task, self.store, self.other(), t2["id"],
            code="FORBIDDEN", status=403,
        )
        _assert_api(
            self, executor.claim_task, self.store, self.owner(), "t_missing",
            code="NOT_FOUND", status=404,
        )
        # 只读 Key 不可认领（需要 run scope）；run Key 可认领
        read_key = self._api_user("u_owner", ("read",))
        _assert_api(
            self, executor.claim_task, self.store, read_key, t2["id"],
            code="FORBIDDEN", status=403,
        )
        run_key = self._api_user("u_owner", ("read", "run"))
        claimed2 = executor.claim_task(self.store, run_key, t2["id"])
        self.assertEqual(claimed2["status"], "claimed")
        self.assertEqual(claimed2["prompt_text"], BACKEND_PROMPT)

        # 项目成员（协作者）可认领项目任务
        t3 = self._mk_task({"project_id": "p_test", "agent_key": "backend"})
        claimed3 = executor.claim_task(self.store, self.editor(), t3["id"])
        self.assertEqual(claimed3["status"], "claimed")
        self.assertEqual(self._task_row(t3["id"])["user_id"], "u_owner", "认领不改变任务作者")

        # 已完成/已失败任务不可认领 → 409 TASK_CLOSED
        t_done = self._mk_task({"prompt_text": "完成任务"})
        executor.submit_task_result(self.store, self.owner(), t_done["id"], {"result_text": "done"})
        _assert_api(
            self, executor.claim_task, self.store, self.owner(), t_done["id"],
            code="TASK_CLOSED", status=409,
        )
        t_failed = self._mk_task({"prompt_text": "失败任务"})
        executor.submit_task_result(
            self.store, self.owner(), t_failed["id"], {"status": "failed", "error": "上游超时"}
        )
        _assert_api(
            self, executor.claim_task, self.store, self.owner(), t_failed["id"],
            code="TASK_CLOSED", status=409,
        )

    def test_claim_expired_task(self):
        t = self._mk_task({"project_id": "p_test", "agent_key": "requirements"})
        self._expire_task(t["id"])
        err = _assert_api(
            self, executor.claim_task, self.store, self.owner(), t["id"],
            code="TASK_EXPIRED", status=410,
        )
        self.assertEqual(err.details.get("expires_at"), "2020-01-01T00:00:00+08:00")
        row = self._task_row(t["id"])
        self.assertEqual(row["status"], "pending", "过期认领失败不应改状态")
        self.assertIsNone(row["claimed_at"])
        self.assertEqual(executor.get_task(self.store, self.owner(), t["id"])["status"], "expired")

    def test_submit_done_creates_bridge_execution(self):
        self._set_credits("u_owner", 7)
        t = self._mk_task({"project_id": "p_test", "agent_key": "requirements", "instruction": "只输出目录"})
        executor.claim_task(self.store, self.owner(), t["id"])
        result = executor.submit_task_result(
            self.store,
            self.owner(),
            t["id"],
            {
                "result_text": RESULT_TEXT,
                "output_tokens": 321,
                "input_tokens": 123,
                "model": "gpt-x",
                "provider": "external",
            },
        )
        self.assertEqual(set(result.keys()), {"task", "execution"})
        task = result["task"]
        exe = result["execution"]
        self.assertEqual(task["id"], t["id"])
        self.assertEqual(task["status"], "done")
        self.assertEqual(task["output"], RESULT_TEXT)
        self.assertEqual(task["output_chars"], len(RESULT_TEXT))
        self.assertEqual(task["error"], "")
        self.assertEqual(task["error_code"], "")
        self.assertRegex(task["execution_id"], r"^exe_[0-9a-f]{12}$")
        self.assertIsNotNone(task["finished_at"])
        self.assertIsNotNone(task["claimed_at"])
        self.assertEqual(task["prompt_text"], PROMPT_TEXT_V2, "回填响应仍含提示词全文")
        self.assertEqual(task["title"], "拾光集市 · 需求立项 Agent")

        self.assertEqual(exe["id"], task["execution_id"])
        self.assertEqual(exe["source"], "bridge")
        self.assertEqual(exe["status"], "done")
        self.assertEqual(exe["output"], RESULT_TEXT)
        self.assertEqual(exe["output_chars"], len(RESULT_TEXT))
        self.assertEqual(exe["error"], "")
        self.assertEqual(exe["error_code"], "")
        self.assertEqual(exe["credits"], 0)
        self.assertEqual(exe["input_tokens"], 123)
        self.assertEqual(exe["output_tokens"], 321)
        self.assertEqual(exe["model"], "gpt-x")
        self.assertEqual(exe["provider"], "external")
        self.assertEqual(exe["task_id"], t["id"])
        self.assertEqual(exe["project_id"], "p_test")
        self.assertEqual(exe["project_name"], "拾光集市")
        self.assertEqual(exe["agent_key"], "requirements")
        self.assertEqual(exe["agent_name"], "需求立项 Agent")
        self.assertEqual(exe["prompt_version"], 2)
        self.assertEqual(exe["prompt_chars"], len(PROMPT_TEXT_V2))
        self.assertEqual(exe["instruction"], "只输出目录")
        self.assertEqual(exe["user_id"], "u_owner")
        self.assertEqual(exe["started_at"], exe["finished_at"])
        self.assertEqual(exe["duration_ms"], 0)
        self.assertEqual(self._balance("u_owner"), 7, "Bridge 回填不扣积分")
        self.assertEqual(self._usage_txns("u_owner"), [])

        row = self._exec_row(exe["id"])
        self.assertEqual(row["source"], "bridge")
        self.assertEqual(row["task_id"], t["id"])
        self.assertEqual(row["status"], "done")
        self.assertEqual(row["credits"], 0)
        self.assertEqual(self._task_row(t["id"])["execution_id"], exe["id"])
        self.assertEqual(self._task_row(t["id"])["finished_at"], task["finished_at"])

        # 可通过 get_execution 取回完整记录
        got = executor.get_execution(self.store, exe["id"], self.owner())
        self.assertEqual(got["output"], RESULT_TEXT)
        self.assertEqual(got["source"], "bridge")
        self.assertEqual(executor.get_execution(self.store, exe["id"], self.viewer())["id"], exe["id"])
        self.assertEqual(executor.get_execution(self.store, exe["id"], self.editor())["id"], exe["id"])
        self.assertEqual(executor.get_execution(self.store, exe["id"], self.admin())["id"], exe["id"])
        _assert_api(
            self, executor.get_execution, self.store, exe["id"], self.other(),
            code="FORBIDDEN", status=403,
        )

    def test_submit_accepts_output_alias_and_pending_direct(self):
        # ① output 别名；待认领（pending）可直接提交 done
        t = self._mk_task({"prompt_text": "直接提交任务"})
        result = executor.submit_task_result(self.store, self.owner(), t["id"], {"output": "别名结果文本"})
        self.assertEqual(result["task"]["status"], "done")
        self.assertEqual(result["task"]["output"], "别名结果文本")
        self.assertIsNone(result["task"]["claimed_at"], "未认领直接提交时 claimed_at 保持为空")
        self.assertEqual(result["execution"]["source"], "bridge")
        self.assertEqual(result["execution"]["output"], "别名结果文本")
        self.assertEqual(result["execution"]["model"], "external-ai")
        self.assertEqual(result["execution"]["provider"], "external")
        self.assertEqual(result["execution"]["input_tokens"], 0)
        self.assertEqual(result["execution"]["output_tokens"], 0)

        # ② 已完成的再提交 → 409 TASK_CLOSED
        err = _assert_api(
            self, executor.submit_task_result, self.store, self.owner(), t["id"],
            {"result_text": "再交一次"}, code="TASK_CLOSED", status=409,
        )
        self.assertEqual(err.details.get("status"), "done")

    def test_submit_failed_and_closed(self):
        t = self._mk_task({"project_id": "p_test", "agent_key": "requirements"})
        executor.claim_task(self.store, self.owner(), t["id"])
        result = executor.submit_task_result(
            self.store, self.owner(), t["id"], {"status": "failed", "error": "上游超时", "model": "gpt-x"}
        )
        task = result["task"]
        exe = result["execution"]
        self.assertEqual(task["status"], "failed")
        self.assertEqual(task["output"], "")
        self.assertEqual(task["error"], "上游超时")
        self.assertEqual(task["error_code"], "")
        self.assertIsNotNone(task["finished_at"])
        self.assertEqual(exe["status"], "failed")
        self.assertEqual(exe["source"], "bridge")
        self.assertEqual(exe["error"], "上游超时")
        self.assertEqual(exe["error_code"], "")
        self.assertEqual(exe["output"], "")
        self.assertEqual(exe["credits"], 0)

        # 失败任务：认领/再次提交均 409 TASK_CLOSED
        _assert_api(
            self, executor.claim_task, self.store, self.owner(), t["id"],
            code="TASK_CLOSED", status=409,
        )
        _assert_api(
            self, executor.submit_task_result, self.store, self.owner(), t["id"],
            {"result_text": "x"}, code="TASK_CLOSED", status=409,
        )

        # failed 未给 error：使用默认错误文案
        t2 = self._mk_task({"prompt_text": "失败无原因"})
        result2 = executor.submit_task_result(self.store, self.owner(), t2["id"], {"status": "failed"})
        self.assertEqual(result2["task"]["status"], "failed")
        self.assertEqual(result2["task"]["error"], "外部 AI 执行失败（未提供错误信息）")
        self.assertEqual(result2["execution"]["status"], "failed")
        self.assertEqual(result2["execution"]["error"], "外部 AI 执行失败（未提供错误信息）")

    def test_submit_validation_errors(self):
        t = self._mk_task({"prompt_text": "校验任务"})
        _assert_api(
            self, executor.submit_task_result, self.store, self.owner(), t["id"], {},
            code="VALIDATION_FAILED", status=422,
        )
        _assert_api(
            self, executor.submit_task_result, self.store, self.owner(), t["id"],
            {"result_text": "   "}, code="VALIDATION_FAILED", status=422,
        )
        _assert_api(
            self, executor.submit_task_result, self.store, self.owner(), t["id"],
            {"result_text": "x" * 50001}, code="VALIDATION_FAILED", status=422,
        )
        _assert_api(
            self, executor.submit_task_result, self.store, self.owner(), t["id"],
            {"result_text": 123}, code="VALIDATION_FAILED", status=422,
        )
        _assert_api(
            self, executor.submit_task_result, self.store, self.owner(), t["id"],
            {"result_text": "ok", "status": "cancelled"}, code="VALIDATION_FAILED", status=422,
        )
        self.assertEqual(self._task_row(t["id"])["status"], "pending", "校验失败不应改变任务状态")
        self.assertEqual(self._count_executions(), 0)
        _assert_api(
            self, executor.submit_task_result, self.store, self.owner(), "t_missing",
            {"result_text": "ok"}, code="NOT_FOUND", status=404,
        )

    def test_submit_permissions_and_scope(self):
        t = self._mk_task({"project_id": "p_test", "agent_key": "requirements"})
        _assert_api(
            self, executor.submit_task_result, self.store, self.other(), t["id"],
            {"result_text": "外部结果"}, code="FORBIDDEN", status=403,
        )
        read_key = self._api_user("u_owner", ("read",))
        _assert_api(
            self, executor.submit_task_result, self.store, read_key, t["id"],
            {"result_text": "外部结果"}, code="FORBIDDEN", status=403,
        )
        self.assertEqual(self._task_row(t["id"])["status"], "pending")

        # 协作者（项目成员 + run scope）可回填
        result = executor.submit_task_result(
            self.store, self.editor(), t["id"], {"result_text": "协作者提交的结果"}
        )
        self.assertEqual(result["task"]["status"], "done")
        self.assertEqual(result["task"]["user_id"], "u_owner")
        self.assertEqual(result["execution"]["user_id"], "u_editor")

        # run scope API Key 回填：记录 api_key_id
        t2 = self._mk_task({"prompt_text": "API Key 任务"})
        run_key = self._api_user("u_owner", ("read", "run"))
        result2 = executor.submit_task_result(
            self.store, run_key, t2["id"], {"result_text": "Key 提交的结果"}
        )
        row = self._exec_row(result2["execution"]["id"])
        self.assertEqual(row["api_key_id"], run_key["api_key_id"])
        self.assertEqual(row["user_id"], "u_owner")
        self.assertEqual(result2["task"]["user_id"], "u_owner")

    def test_submit_expired_task(self):
        t = self._mk_task({"project_id": "p_test", "agent_key": "requirements"})
        self._expire_task(t["id"])
        _assert_api(
            self, executor.submit_task_result, self.store, self.owner(), t["id"],
            {"result_text": "过期结果"}, code="TASK_EXPIRED", status=410,
        )
        self.assertEqual(self._task_row(t["id"])["status"], "pending")
        self.assertEqual(self._count_executions(), 0)

    def test_standalone_bridge_execution_permissions(self):
        # 独立任务（无 project_id）回填产生的执行记录：作者/管理员可读，其他普通用户 403
        t = self._mk_task({"prompt_text": "独立任务正文"})
        result = executor.submit_task_result(
            self.store, self.owner(), t["id"], {"result_text": "独立任务结果"}
        )
        eid = result["execution"]["id"]
        self.assertEqual(result["execution"]["project_id"], "")
        self.assertEqual(result["execution"]["project_name"], "")
        self.assertEqual(executor.get_execution(self.store, eid, self.owner())["output"], "独立任务结果")
        self.assertEqual(executor.get_execution(self.store, eid, self.admin())["id"], eid)
        _assert_api(
            self, executor.get_execution, self.store, eid, self.other(),
            code="FORBIDDEN", status=403,
        )
        # 非作者普通用户也不能删除；作者可删（硬删）
        _assert_api(
            self, executor.delete_execution, self.store, self.other(), eid,
            code="FORBIDDEN", status=403,
        )
        self.assertEqual(executor.delete_execution(self.store, self.owner(), eid), {"ok": True})
        self.assertIsNone(self._exec_row(eid))


# ---------------------------------------------------------------------------
# mcp_config
# ---------------------------------------------------------------------------


class McpConfigTests(unittest.TestCase):
    def _expected(self, base_url):
        return {
            "mcpServers": {
                "zhicheng": {
                    "command": "python",
                    "args": ["tools/mcp_server.py"],
                    "env": {"ZC_BASE_URL": base_url, "ZC_API_KEY": "<your zc api key>"},
                }
            }
        }

    def test_default_base_url(self):
        self.assertEqual(executor.mcp_config(), self._expected("http://127.0.0.1:8787"))
        self.assertEqual(executor.mcp_config(None), self._expected("http://127.0.0.1:8787"))
        self.assertEqual(executor.mcp_config(""), self._expected("http://127.0.0.1:8787"))
        self.assertEqual(executor.mcp_config("   "), self._expected("http://127.0.0.1:8787"))

    def test_base_url_normalization(self):
        self.assertEqual(
            executor.mcp_config("http://127.0.0.1:8787/"),
            self._expected("http://127.0.0.1:8787"),
        )
        self.assertEqual(
            executor.mcp_config("http://localhost:9000"),
            self._expected("http://localhost:9000"),
        )
        self.assertEqual(
            executor.mcp_config("127.0.0.1:9000"),
            self._expected("http://127.0.0.1:9000"),
        )
        self.assertEqual(
            executor.mcp_config("https://zc.example.com/"),
            self._expected("https://zc.example.com"),
        )

    def test_config_shape(self):
        cfg = executor.mcp_config("http://127.0.0.1:8787")
        self.assertEqual(set(cfg.keys()), {"mcpServers"})
        self.assertEqual(set(cfg["mcpServers"].keys()), {"zhicheng"})
        entry = cfg["mcpServers"]["zhicheng"]
        self.assertEqual(set(entry.keys()), {"command", "args", "env"})
        self.assertEqual(entry["command"], "python")
        self.assertEqual(entry["args"], ["tools/mcp_server.py"])
        self.assertEqual(set(entry["env"].keys()), {"ZC_BASE_URL", "ZC_API_KEY"})
        # 真实 Key 不应出现在配置模板中
        self.assertNotIn("zc_", entry["env"]["ZC_API_KEY"])


# ---------------------------------------------------------------------------
# MCP server 子进程：握手 / 工具调用 / 错误映射
# ---------------------------------------------------------------------------


class McpServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fake_api, cls.base_url = _start_fake_api()

    @classmethod
    def tearDownClass(cls):
        cls.fake_api.shutdown()
        cls.fake_api.server_close()

    def setUp(self):
        self.fake_api.requests.clear()  # type: ignore[attr-defined]

    def _start(self, env_overrides):
        client = _McpProcess(env_overrides)
        self.addCleanup(client.close)
        return client

    def _initialize(self, client):
        client.send(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "unittest", "version": "1.0"},
                },
            }
        )
        init = client.recv()
        self.assertEqual(init["id"], 1)
        self.assertEqual(init["jsonrpc"], "2.0")
        self.assertNotIn("error", init)
        result = init["result"]
        self.assertEqual(result["protocolVersion"], "2024-11-05")
        self.assertIn("tools", result["capabilities"])
        self.assertEqual(result["serverInfo"]["name"], "zhicheng-mcp")
        self.assertTrue(result["serverInfo"]["version"])
        self.assertIn("zc_get_prompt", result["instructions"])

        # notifications/initialized 不应产生响应；紧随其后的 tools/list 必须是下一条响应
        client.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        client.send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        listed = client.recv()
        self.assertEqual(listed["id"], 2, "notifications/initialized 不应产生响应")
        self.assertNotIn("error", listed)
        tools = listed["result"]["tools"]
        self.assertEqual([tool["name"] for tool in tools], MCP_TOOL_NAMES)
        self.assertEqual(len(tools), 7)
        required = {
            "zc_list_projects": [],
            "zc_get_prompt": ["project_id"],
            "zc_create_task": ["project_id", "agent_key"],
            "zc_list_tasks": [],
            "zc_claim_task": ["task_id"],
            "zc_submit_result": ["task_id"],
            "zc_get_execution": ["execution_id"],
        }
        for tool in tools:
            with self.subTest(tool=tool["name"]):
                self.assertEqual(tool["inputSchema"]["type"], "object")
                self.assertTrue(tool["description"])
                self.assertEqual(tool["inputSchema"].get("required", []), required[tool["name"]])
                self.assertIs(tool["inputSchema"].get("additionalProperties"), False)
        return tools

    def _tool_json(self, response, msg_id):
        self.assertEqual(response["id"], msg_id)
        self.assertEqual(response["jsonrpc"], "2.0")
        self.assertNotIn("error", response, "工具调用不应返回 JSON-RPC error：%r" % (response,))
        result = response["result"]
        self.assertIs(result.get("isError"), False, "工具执行失败：%r" % (result,))
        content = result["content"]
        self.assertEqual(len(content), 1)
        self.assertEqual(content[0]["type"], "text")
        return json.loads(content[0]["text"])

    def _tool_error(self, response, msg_id):
        self.assertEqual(response["id"], msg_id)
        self.assertNotIn("error", response, "工具执行错误应返回 isError 结果而非 JSON-RPC error")
        result = response["result"]
        self.assertIs(result.get("isError"), True)
        content = result["content"]
        self.assertEqual(content[0]["type"], "text")
        return content[0]["text"]

    def test_full_handshake_and_tool_flow(self):
        client = self._start({"ZC_BASE_URL": self.base_url + "/", "ZC_API_KEY": FAKE_MCP_KEY})
        tools = self._initialize(client)
        self.assertEqual(len(tools), 7)

        # 1) 列项目
        resp = client.call(10, "zc_list_projects", {})
        data = self._tool_json(resp, 10)
        self.assertEqual(data["total"], 1)
        project = data["projects"][0]
        self.assertEqual(project["project_id"], "p_test")
        self.assertEqual(project["project_name"], "拾光集市")
        self.assertEqual(project["project_type"], "课程设计")
        self.assertIn("zc_get_prompt", data["hint"])
        req = self.fake_api.requests[-1]  # type: ignore[attr-defined]
        self.assertEqual((req["method"], req["path"]), ("GET", "/api/projects"))
        self.assertEqual(req["auth"], "Bearer " + FAKE_MCP_KEY)

        # 2) 项目摘要
        resp = client.call(11, "zc_list_projects", {"project_id": "p_test"})
        brief = self._tool_json(resp, 11)
        self.assertEqual(brief["project_id"], "p_test")
        self.assertEqual(brief["project_name"], "拾光集市")
        self.assertEqual(brief["name"], "拾光集市")
        self.assertEqual(brief["description"], "校园闲置交易效率低")
        self.assertEqual(brief["background"], "校园闲置交易效率低")
        self.assertEqual(brief["scope"], "商品发布、订单、评价")
        self.assertEqual(brief["target_users"], "在校学生、学院管理员")
        self.assertEqual(brief["tech_stack"], "vue3 / fastapi / postgres / docker")
        self.assertEqual(brief["project_type"], "course")
        self.assertEqual(brief["stages"][0]["stage_key"], "initiation")
        agents = brief["stages"][0]["agents"]
        self.assertEqual(agents[0]["agent_key"], "requirements")
        self.assertEqual(agents[0]["prompt_version"], 2)
        self.assertNotIn("text", agents[0])

        # 3) 取提示词全文
        resp = client.call(12, "zc_get_prompt", {"project_id": "p_test", "agent_key": "requirements"})
        prompt = self._tool_json(resp, 12)
        self.assertEqual(prompt["agent_key"], "requirements")
        self.assertEqual(prompt["version"], 2)
        self.assertEqual(prompt["text"], PROMPT_TEXT_V2)
        self.assertEqual(prompt["agent_name"], "需求立项 Agent")
        self.assertEqual(prompt["tokens"], 120)

        # 4) 不传 agent_key → 提示词清单
        resp = client.call(13, "zc_get_prompt", {"project_id": "p_test"})
        listing = self._tool_json(resp, 13)
        self.assertEqual(listing["project_id"], "p_test")
        self.assertEqual(listing["agents"][0]["agent_key"], "requirements")
        self.assertNotIn("text", listing["agents"][0])

        # 5) 创建 Bridge 任务（不传 prompt_text → 认领时给全文）
        resp = client.call(
            14,
            "zc_create_task",
            {
                "project_id": "p_test",
                "agent_key": "requirements",
                "title": "外部任务",
                "instruction": "只输出目录",
            },
        )
        created = self._tool_json(resp, 14)
        self.assertEqual(created["id"], "t_0123456789")
        self.assertEqual(created["status"], "pending")
        self.assertNotIn("prompt_text", created)
        self.assertIn("zc_claim_task", created["hint"])
        req = self.fake_api.requests[-1]  # type: ignore[attr-defined]
        self.assertEqual((req["method"], req["path"]), ("POST", "/api/ai/tasks"))
        self.assertEqual(
            req["body"],
            {
                "project_id": "p_test",
                "agent_key": "requirements",
                "title": "外部任务",
                "instruction": "只输出目录",
            },
        )
        self.assertNotIn("prompt_text", req["body"])

        # 6) 认领任务（返回提示词全文）
        resp = client.call(15, "zc_claim_task", {"task_id": "t_0123456789"})
        claimed = self._tool_json(resp, 15)
        self.assertEqual(claimed["status"], "claimed")
        self.assertEqual(claimed["prompt_text"], PROMPT_TEXT_V2)
        self.assertIn("zc_submit_result", claimed["hint"])
        req = self.fake_api.requests[-1]  # type: ignore[attr-defined]
        self.assertEqual((req["method"], req["path"]), ("POST", "/api/ai/tasks/t_0123456789/claim"))

        # 7) 回填结果
        resp = client.call(
            16,
            "zc_submit_result",
            {
                "task_id": "t_0123456789",
                "result_text": RESULT_TEXT,
                "output_tokens": 321,
                "input_tokens": 123,
                "model": "gpt-x",
                "provider": "external",
            },
        )
        submitted = self._tool_json(resp, 16)
        self.assertEqual(submitted["task"]["status"], "done")
        self.assertEqual(submitted["execution"]["id"], "exe_mcp1")
        self.assertEqual(submitted["execution"]["output"], RESULT_TEXT)
        self.assertIn("zc_get_execution", submitted["hint"])
        req = self.fake_api.requests[-1]  # type: ignore[attr-defined]
        self.assertEqual((req["method"], req["path"]), ("POST", "/api/ai/tasks/t_0123456789/result"))
        self.assertEqual(req["body"]["output"], RESULT_TEXT)
        self.assertEqual(req["body"]["status"], "done")
        self.assertEqual(req["body"]["output_tokens"], 321)
        self.assertEqual(req["body"]["input_tokens"], 123)
        self.assertEqual(req["body"]["model"], "gpt-x")
        self.assertEqual(req["body"]["provider"], "external")
        self.assertNotIn("error", req["body"])

        # 8) 查询执行记录
        resp = client.call(17, "zc_get_execution", {"execution_id": "exe_mcp1"})
        execution = self._tool_json(resp, 17)
        self.assertEqual(execution["id"], "exe_mcp1")
        self.assertEqual(execution["source"], "bridge")
        self.assertEqual(execution["output"], RESULT_TEXT)

        # 9) 列任务（带 status 查询参数）
        resp = client.call(18, "zc_list_tasks", {"status": "pending"})
        tasks = self._tool_json(resp, 18)
        self.assertEqual(tasks["total"], 1)
        self.assertEqual(tasks["items"][0]["id"], "t_0123456789")
        req = self.fake_api.requests[-1]  # type: ignore[attr-defined]
        self.assertEqual(req["method"], "GET")
        self.assertEqual(req["path"], "/api/ai/tasks?status=pending&limit=20")

        resp = client.call(19, "zc_list_tasks", {})
        self._tool_json(resp, 19)
        self.assertEqual(self.fake_api.requests[-1]["path"], "/api/ai/tasks?limit=20")  # type: ignore[attr-defined]

        # 10) 工具业务错误 → isError:true 文本（含 code / message，不泄露 Key）
        resp = client.call(20, "zc_list_projects", {"project_id": "p_missing"})
        text = self._tool_error(resp, 20)
        self.assertIn("404", text)
        self.assertIn("NOT_FOUND", text)
        self.assertIn("项目不存在", text)
        self.assertNotIn(FAKE_MCP_KEY, text)

        resp = client.call(21, "zc_get_prompt", {"project_id": "p_forbidden", "agent_key": "requirements"})
        text = self._tool_error(resp, 21)
        self.assertIn("403", text)
        self.assertIn("FORBIDDEN", text)
        self.assertIn("无权访问该项目", text)

        resp = client.call(22, "zc_claim_task", {"task_id": "t_missing"})
        text = self._tool_error(resp, 22)
        self.assertIn("409", text)
        self.assertIn("TASK_ALREADY_CLAIMED", text)
        self.assertIn("任务已被认领", text)

        resp = client.call(23, "zc_get_execution", {"execution_id": "exe_missing"})
        text = self._tool_error(resp, 23)
        self.assertIn("404", text)
        self.assertIn("执行记录不存在", text)

        # 11) 参数无效 → JSON-RPC -32602；未知工具 → -32602；未知 method → -32601
        resp = client.call(30, "zc_nope", {})
        self.assertEqual(resp["id"], 30)
        self.assertEqual(resp["error"]["code"], -32602)
        self.assertIn("zc_nope", resp["error"]["message"])

        resp = client.call(31, "zc_get_prompt", {})
        self.assertEqual(resp["id"], 31)
        self.assertEqual(resp["error"]["code"], -32602)
        self.assertIn("project_id", resp["error"]["message"])

        resp = client.call(32, "zc_claim_task", {"task_id": "   "})
        self.assertEqual(resp["id"], 32)
        self.assertEqual(resp["error"]["code"], -32602)

        resp = client.call(33, "zc_submit_result", {"task_id": "t_0123456789"})
        self.assertEqual(resp["id"], 33)
        self.assertEqual(resp["error"]["code"], -32602)
        self.assertIn("result_text", resp["error"]["message"])

        resp = client.call(34, "zc_list_tasks", {"status": "bogus"})
        self.assertEqual(resp["id"], 34)
        self.assertEqual(resp["error"]["code"], -32602)
        self.assertIn("status", resp["error"]["message"])

        client.send({"jsonrpc": "2.0", "id": 40, "method": "resources/list"})
        resp = client.recv()
        self.assertEqual(resp["id"], 40)
        self.assertEqual(resp["error"]["code"], -32601)
        self.assertIn("resources/list", resp["error"]["message"])

        # 12) 未知通知无响应；ping 有响应
        client.send({"jsonrpc": "2.0", "method": "notifications/whatever"})
        client.send({"jsonrpc": "2.0", "id": 41, "method": "ping"})
        resp = client.recv()
        self.assertEqual(resp["id"], 41)
        self.assertEqual(resp["result"], {})

        # 13) 退出：stdin 关闭后进程正常退出；stdout 全部是 JSON-RPC 行；stderr 不含 Key
        code = client.close()
        self.assertEqual(code, 0)
        stderr = client.stderr_text()
        self.assertIn("zhicheng-mcp", stderr)
        self.assertNotIn(FAKE_MCP_KEY, stderr)
        # 所有发往假服务端的请求都带了 Bearer Key
        self.assertTrue(self.fake_api.requests)  # type: ignore[attr-defined]
        self.assertTrue(
            all(req["auth"] == "Bearer " + FAKE_MCP_KEY for req in self.fake_api.requests)  # type: ignore[attr-defined]
        )

    def test_missing_api_key_initialize_works_but_tools_fail_clearly(self):
        client = self._start({"ZC_BASE_URL": self.base_url})
        self._initialize(client)
        resp = client.call(10, "zc_list_projects", {})
        self.assertEqual(resp["id"], 10)
        result = resp["result"]
        self.assertIs(result.get("isError"), True)
        text = result["content"][0]["text"]
        self.assertIn("MISSING_API_KEY", text)
        self.assertIn("ZC_API_KEY", text)
        self.assertIn("read + run", text)
        self.assertEqual(self.fake_api.requests, [], "缺少 Key 时不应发起 HTTP 请求")  # type: ignore[attr-defined]
        self.assertEqual(client.close(), 0)

    def test_wrong_api_key_error_is_redacted(self):
        wrong = "zc_wrong_key_abcdef1234567890"
        client = self._start({"ZC_BASE_URL": self.base_url, "ZC_API_KEY": wrong})
        self._initialize(client)
        resp = client.call(10, "zc_list_projects", {})
        result = resp["result"]
        self.assertIs(result.get("isError"), True)
        text = result["content"][0]["text"]
        self.assertIn("401", text)
        self.assertIn("UNAUTHORIZED", text)
        self.assertNotIn(wrong, text, "错误文本不得泄露 API Key")
        self.assertNotIn(wrong, json.dumps(resp, ensure_ascii=False))
        self.assertEqual(client.close(), 0)
        self.assertNotIn(wrong, client.stderr_text())

    def test_connection_error_is_reported_as_tool_error(self):
        port = _free_port()
        client = self._start({"ZC_BASE_URL": "http://127.0.0.1:%d" % port, "ZC_API_KEY": FAKE_MCP_KEY})
        self._initialize(client)
        resp = client.call(10, "zc_list_projects", {})
        result = resp["result"]
        self.assertIs(result.get("isError"), True)
        text = result["content"][0]["text"]
        self.assertIn("CONNECTION_ERROR", text)
        self.assertIn("无法连接智程服务端", text)
        self.assertIn("127.0.0.1:%d" % port, text)
        self.assertNotIn(FAKE_MCP_KEY, text)
        self.assertEqual(client.close(), 0)


if __name__ == "__main__":
    unittest.main()
