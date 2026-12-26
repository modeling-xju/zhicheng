"""V3 AI 执行与 Bridge 任务（docs/API-V3.md §4.4 / §4.5 / §7）。

本模块只依赖 ``app.store`` / ``app.registry`` / ``app.rbac`` / ``app.errors`` /
``app.billing`` / ``app.llm``，不接触 HTTP 层：HTTP 层负责鉴权中间件与响应包装
（多数函数返回裸对象，由 server 包成 ``{"execution": ...}`` / ``{"task": ...}`` 等）。

数据表 ``ai_executions`` / ``ai_tasks`` 由 ``store`` 建表（无 title / error_code /
meta 列），因此：

- ``ai_executions.error`` 存 ``"CODE: 消息"``，视图派生 ``error_code``；
- ``ai_tasks`` 无 title 列：``title`` 按项目名 + Agent 名派生（``create_task``
  传入的 ``title`` 仅做长度校验，无法持久化，属已知取舍）；
- 任务过期（``expired``）在读时判定：``pending``/``claimed`` 且超过 ``expires_at``；
- Bridge 任务结果落一条 ``ai_executions``（``source="bridge"``、``credits=0``），
  关联 ``task.execution_id``，可用于社区发布；
- 删除执行记录为硬删（表无 ``deleted_at``）。
"""

from __future__ import annotations

import re
import secrets
import sys
import threading
import time
import traceback
from datetime import datetime, timedelta
from typing import Any

from . import billing, errors, llm, prompt_cache, rbac, registry
from .errors import ApiError
from .store import Store, new_id, now_iso

__all__ = [
    "create_execution",
    "run_execution",
    "get_execution",
    "list_executions",
    "delete_execution",
    "create_task",
    "list_tasks",
    "get_task",
    "claim_task",
    "submit_task_result",
    "mcp_config",
]

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = (
    "你是资深软件工程与项目管理助手。请严格遵循用户提供的提示词与项目约束，"
    "直接产出可落地、可验收的中文成果；结构清晰、结论有依据，不编造未提供的项目事实。"
)

_EXECUTION_SOURCES = ("auto", "byok", "platform", "demo", "deterministic")
_TASK_ACTIVE_STATUSES = ("pending", "claimed")
_TASK_VISIBLE_DEFAULT = ("pending", "claimed", "done")
_TASK_STATUS_FILTERS = ("pending", "claimed", "done", "failed", "expired", "all")

_MCP_TOOLS = [
    "zc_list_projects",
    "zc_get_prompt",
    "zc_create_task",
    "zc_list_tasks",
    "zc_claim_task",
    "zc_submit_result",
    "zc_get_execution",
]

_EXEC_COLUMNS = (
    "id",
    "project_id",
    "user_id",
    "agent_key",
    "agent_name",
    "prompt_version",
    "prompt_text",
    "instruction",
    "provider",
    "model",
    "source",
    "status",
    "output",
    "error",
    "input_tokens",
    "output_tokens",
    "cached_tokens",
    "credits",
    "provider_key_id",
    "api_key_id",
    "task_id",
    "created_at",
    "started_at",
    "finished_at",
    "duration_ms",
)

_TASK_COLUMNS = (
    "id",
    "user_id",
    "project_id",
    "agent_key",
    "agent_name",
    "prompt_version",
    "prompt_text",
    "instruction",
    "status",
    "api_key_id",
    "execution_id",
    "output",
    "error",
    "created_at",
    "expires_at",
    "claimed_at",
    "finished_at",
)

_ERROR_CODE_RE = re.compile(r"^([A-Z][A-Z0-9_]+):\s*(.*)$", re.S)

_TASK_TTL_HOURS = 24
_MAX_INSTRUCTION = 1000
_MAX_TITLE = 80
_MAX_OUTPUT = 50000
_MAX_MODEL = 80
_MAX_PROVIDER = 40
_MAX_ERROR = 2000
_PROMPT_EXCERPT = 120
_OUTPUT_EXCERPT = 200

_QUEUED = "queued"
_RUNNING = "running"
_DONE = "done"
_FAILED = "failed"


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------


def _body_dict(body: Any) -> dict:
    return body if isinstance(body, dict) else {}


def _clean_str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _excerpt(text: Any, limit: int) -> str:
    value = str(text or "").strip()
    if len(value) <= limit:
        return value
    return value[:limit].rstrip() + "…"


def _split_error(raw: Any) -> tuple[str, str]:
    """把存储的 ``"CODE: 消息"`` 拆成 ``(code, message)``；无 CODE 前缀则 code 为空。"""
    text = str(raw or "").strip()
    if not text:
        return "", ""
    match = _ERROR_CODE_RE.match(text)
    if match:
        return match.group(1), match.group(2).strip()
    return "", text


def _now_dt() -> datetime:
    return datetime.now().astimezone()


def _expires_at(now: datetime | None = None) -> str:
    base = now or _now_dt()
    return (base + timedelta(hours=_TASK_TTL_HOURS)).isoformat(timespec="seconds")


def _parse_dt(value: Any) -> datetime | None:
    text = _clean_str(value)
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_now_dt().tzinfo)
    return parsed


def _is_expired(row: dict, now: datetime | None = None) -> bool:
    if row.get("status") not in _TASK_ACTIVE_STATUSES:
        return False
    expires = _parse_dt(row.get("expires_at"))
    if expires is None:
        return False
    return (now or _now_dt()) > expires


def _effective_task_status(row: dict, now: datetime | None = None) -> str:
    if _is_expired(row, now):
        return "expired"
    return str(row.get("status") or "pending")


def _project_name(store: Store, project_id: str) -> str:
    if not project_id:
        return ""
    try:
        project = store.get_project(project_id)
    except Exception:  # pragma: no cover - 防御：项目读取失败不影响列表
        return ""
    if not project:
        return ""
    data = project.get("data") if isinstance(project.get("data"), dict) else {}
    for key in ("project_name", "name"):
        value = _clean_str(data.get(key)) or _clean_str(project.get(key))
        if value:
            return value
    return _clean_str(project.get("code")) or project_id


def _agent_name(agent_key: str) -> str:
    agent = registry.AGENTS.get(agent_key) or {}
    return _clean_str(agent.get("name")) or agent_key


def _user_api_key_id(user: dict) -> str:
    value = user.get("api_key_id") if isinstance(user, dict) else ""
    return _clean_str(value)


def _nonneg_int(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value if value > 0 else 0
    if isinstance(value, float):
        return int(value) if value > 0 else 0
    if isinstance(value, str):
        text = value.strip()
        if text.isdigit():
            return int(text)
    return 0


def _prompt_cache_prefix_tokens(prompt_text: str) -> int:
    """提示词文首共享缓存前缀声明的 token 数；无合法前缀标记时返回 0。

    仅认 ``prompt_cache.starts_with_cache_prefix`` 认可的完整标记（文首 + 闭合）；
    旧提示词或 prompt override 正文无标记时返回 0，不做任何猜测。
    """
    text = prompt_text or ""
    try:
        if not prompt_cache.starts_with_cache_prefix(text):
            return 0
        info = prompt_cache.parse_cache_prefix(text)
    except Exception:  # pragma: no cover - 防御：解析异常不应影响执行
        return 0
    if not isinstance(info, dict):
        return 0
    return max(0, int(info.get("prefix_tokens") or 0))


def _cache_view_fields(input_tokens: int, output_tokens: int, cached_tokens: int) -> dict:
    """执行视图的缓存命中派生字段（cached_tokens / cache_hit / rate / savings）。"""
    prompt = max(0, int(input_tokens or 0))
    completion = max(0, int(output_tokens or 0))
    cached = max(0, int(cached_tokens or 0))
    if prompt > 0:
        cached = min(cached, prompt)
    return {
        "cached_tokens": cached,
        "cache_hit": cached > 0,
        "cache_hit_rate": prompt_cache.cache_hit_rate(cached, prompt),
        "cache_savings_credits": billing.usage_cache_savings(
            {
                "prompt_tokens": prompt,
                "completion_tokens": completion,
                "cached_tokens": cached,
            }
        ),
    }


def _limit(value: Any, default: int, low: int = 1, high: int = 50) -> int:
    number = _nonneg_int(value)
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        number = value
    if number <= 0:
        number = default
    return max(low, min(high, number))


# ---------------------------------------------------------------------------
# 执行记录读取 / 视图
# ---------------------------------------------------------------------------


def _get_execution_row(store: Store, execution_id: str) -> dict | None:
    eid = _clean_str(execution_id)
    if not eid:
        return None
    with store._lock:
        row = store._conn.execute(
            "SELECT * FROM ai_executions WHERE id = ?", (eid,)
        ).fetchone()
    return dict(row) if row else None


def _execution_view(
    store: Store,
    row: dict,
    *,
    include_output: bool = True,
    project_name: str | None = None,
) -> dict:
    output = str(row.get("output") or "")
    prompt_text = str(row.get("prompt_text") or "")
    error_raw = str(row.get("error") or "")
    error_code, _error_message = _split_error(error_raw)
    name = project_name if project_name is not None else _project_name(store, row.get("project_id") or "")
    input_tokens = max(0, int(row.get("input_tokens") or 0))
    output_tokens = max(0, int(row.get("output_tokens") or 0))
    cache_fields = _cache_view_fields(
        input_tokens, output_tokens, int(row.get("cached_tokens") or 0)
    )
    view: dict[str, Any] = {
        "id": row.get("id", ""),
        "project_id": row.get("project_id") or "",
        "project_name": name,
        "agent_key": row.get("agent_key") or "",
        "agent_name": row.get("agent_name") or "",
        "prompt_version": int(row.get("prompt_version") or 0),
        "instruction": row.get("instruction") or "",
        "provider": row.get("provider") or "",
        "model": row.get("model") or "",
        "source": row.get("source") or "",
        "status": row.get("status") or "",
        "output_chars": len(output),
        "output_excerpt": _excerpt(output, _OUTPUT_EXCERPT),
        "error": error_raw,
        "error_code": error_code,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        **cache_fields,
        "credits": int(row.get("credits") or 0),
        "prompt_chars": len(prompt_text),
        "prompt_excerpt": _excerpt(prompt_text, _PROMPT_EXCERPT),
        "task_id": row.get("task_id") or "",
        "user_id": row.get("user_id") or "",
        "created_at": row.get("created_at"),
        "started_at": row.get("started_at"),
        "finished_at": row.get("finished_at"),
        "duration_ms": int(row.get("duration_ms") or 0),
    }
    if include_output:
        view["output"] = output
    return view


def _finish_execution(
    store: Store,
    execution_id: str,
    *,
    status: str,
    output: str | None = None,
    error: str | None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    cached_tokens: int | None = None,
    credits: int | None = None,
    provider: str | None = None,
    model: str | None = None,
    source: str | None = None,
    duration_ms: int | None = None,
) -> None:
    """把执行记录落为终态（done/failed）；未提供的字段保留原值。"""
    row = _get_execution_row(store, execution_id)
    if row is None:
        return
    now = now_iso()
    fields: dict[str, Any] = {
        "status": status,
        "error": error,
        "finished_at": now,
    }
    if output is not None:
        fields["output"] = output
    if input_tokens is not None:
        fields["input_tokens"] = max(0, int(input_tokens))
    if output_tokens is not None:
        fields["output_tokens"] = max(0, int(output_tokens))
    if cached_tokens is not None:
        fields["cached_tokens"] = max(0, int(cached_tokens))
    if credits is not None:
        fields["credits"] = max(0, int(credits))
    if provider is not None:
        fields["provider"] = provider
    if model is not None:
        fields["model"] = model
    if source is not None:
        fields["source"] = source
    if duration_ms is not None:
        fields["duration_ms"] = max(0, int(duration_ms))
    assignments = ", ".join(f"{key} = ?" for key in fields)
    values = list(fields.values()) + [execution_id]
    with store._lock:
        with store._conn:
            store._conn.execute(
                f"UPDATE ai_executions SET {assignments} WHERE id = ?", values
            )


# ---------------------------------------------------------------------------
# §4.4 执行：凭证 / 来源 / 调用
# ---------------------------------------------------------------------------


def _resolve_source(body: dict) -> str:
    raw: Any = None
    if "source" in body and body.get("source") is not None:
        raw = body.get("source")
    elif "mode" in body and body.get("mode") is not None:
        raw = body.get("mode")
    if raw is None:
        return "auto"
    if not isinstance(raw, str):
        raise ApiError(
            "VALIDATION_FAILED",
            "source 必须是字符串",
            422,
            {"field": "source", "allowed": list(_EXECUTION_SOURCES)},
        )
    source = raw.strip().lower()
    if not source or source in ("auto", "default"):
        return "auto"
    if source not in _EXECUTION_SOURCES:
        raise ApiError(
            "VALIDATION_FAILED",
            f"不支持的执行来源：{raw}",
            422,
            {"field": "source", "allowed": list(_EXECUTION_SOURCES)},
        )
    return source


def _credential_for(
    store: Store,
    user_id: str,
    source: str,
    provider_key_id: str = "",
    model_override: str = "",
) -> dict:
    """按来源解析一次执行的凭证（``auto`` / ``byok`` / ``platform`` / ``demo`` / ``deterministic``）。"""
    if source == "deterministic":
        credential = dict(llm.demo_credential())
        credential["source"] = "demo"
        return credential
    resolved = llm.credential_for_user(
        store, user_id, "auto" if source == "auto" else source, provider_key_id or None
    )
    if not resolved:
        # 理论上 auto/demo 不会为空；兜底到演示引擎，保证执行可完成。
        resolved = llm.demo_credential()
    credential = dict(resolved)
    if model_override and credential.get("source") in ("byok", "platform"):
        credential["model"] = model_override
    return credential


def _execution_messages(prompt_text: str, instruction: str) -> list[dict]:
    instruction = _clean_str(instruction)
    if instruction:
        user_text = (
            f"{prompt_text}\n\n【本次补充指令】\n{instruction}\n\n"
            "请基于以上提示词与补充指令，直接产出完整成果。"
        )
    else:
        user_text = f"{prompt_text}\n\n请基于以上提示词，直接产出完整成果。"
    return [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": user_text},
    ]


def _fail_run(
    store: Store,
    execution_id: str,
    *,
    code: str,
    message: str,
    started_at: str,
    started_mono: float,
    output: str | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    cached_tokens: int | None = None,
    provider: str | None = None,
    model: str | None = None,
    source: str | None = None,
) -> None:
    text = f"{code}: {message}" if code else message
    _finish_execution(
        store,
        execution_id,
        status=_FAILED,
        output=output,
        error=text[: max(_MAX_ERROR, 2000)],
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_tokens=cached_tokens,
        credits=0,
        provider=provider,
        model=model,
        source=source,
        duration_ms=int((time.monotonic() - started_mono) * 1000),
    )


def _run_in_thread(db_path: Any, execution_id: str) -> None:
    """后台线程入口：新开独立 Store 连接执行，避免与请求线程共享连接。"""
    own: Store | None = None
    try:
        own = Store(db_path)
        run_execution(own, execution_id)
    except Exception:  # pragma: no cover - 后台线程不得静默崩溃
        traceback.print_exc()
    finally:
        if own is not None:
            try:
                own.close()
            except Exception:  # pragma: no cover
                pass


def create_execution(
    store: Store,
    user: dict,
    pid: str,
    body: dict | None = None,
    *,
    async_run: bool = True,
) -> dict:
    """``POST /api/projects/{id}/executions``：创建一次 AI 执行（默认后台线程执行）。

    - 项目写权限（owner/editor/admin）+ API Key ``run`` scope；
    - 凭证来源：``source``/``mode`` 显式指定或用户 ``ai_mode`` 自动解析；
    - 平台计费：执行前余额须 ≥ 1，否则 402 ``INSUFFICIENT_CREDITS`` 且不建记录；
    - 返回完整执行视图；``async_run=False`` 时同步执行完毕再返回。
    """
    body = _body_dict(body)
    project = rbac.require_project(store, pid, user, "write")
    rbac.require_scope(user, "run")

    agent_key = _clean_str(body.get("agent_key"))
    if agent_key not in registry.AGENTS:
        raise ApiError(
            "VALIDATION_FAILED",
            "请选择有效的 Agent（agent_key 不存在）",
            422,
            {"field": "agent_key", "allowed": sorted(registry.AGENTS)},
        )
    agent_name = _agent_name(agent_key)

    instruction = ""
    if body.get("instruction") is not None:
        if not isinstance(body.get("instruction"), str):
            raise ApiError(
                "VALIDATION_FAILED",
                "instruction 必须是字符串",
                422,
                {"field": "instruction"},
            )
        instruction = body["instruction"].strip()
        if len(instruction) > _MAX_INSTRUCTION:
            raise ApiError(
                "VALIDATION_FAILED",
                f"instruction 不能超过 {_MAX_INSTRUCTION} 字",
                422,
                {"field": "instruction", "max": _MAX_INSTRUCTION, "chars": len(instruction)},
            )

    # 提示词：body.prompt 覆盖优先，否则取项目当前版本。
    current = store.get_current_prompt(pid, agent_key)
    prompt_override: str | None = None
    raw_prompt = body.get("prompt")
    if raw_prompt is not None:
        if not isinstance(raw_prompt, str):
            raise ApiError(
                "VALIDATION_FAILED", "prompt 必须是字符串", 422, {"field": "prompt"}
            )
        if raw_prompt.strip():
            prompt_override = raw_prompt.strip()
    if prompt_override is not None:
        prompt_text = prompt_override
        prompt_version = int(current.get("version") or 0) if current else 0
    else:
        if not current:
            raise ApiError(
                "PROMPT_NOT_FOUND",
                "尚未生成该 Agent 的提示词，请先生成后再创建执行",
                404,
                {"agent_key": agent_key},
            )
        prompt_text = str(current.get("text") or "")
        prompt_version = int(current.get("version") or 0)

    user_id = _clean_str(user.get("id"))
    source = _resolve_source(body)
    provider_key_id = _clean_str(body.get("provider_key_id"))
    model_override = _clean_str(body.get("model"))
    credential = _credential_for(store, user_id, source, provider_key_id, model_override)

    # 平台计费预检：余额 < 1 直接 402，不创建执行记录。
    if credential.get("billing") and credential.get("source") == "platform":
        wallet = billing.wallet(store, user_id)
        balance = int(wallet.get("balance") or 0)
        if balance < 1:
            raise ApiError(
                "INSUFFICIENT_CREDITS",
                "积分不足：平台 AI 执行至少需要 1 积分，请先充值或切换为自带 Key / 演示引擎",
                402,
                {"needed": 1, "balance": balance, "source": "platform"},
            )

    now = now_iso()
    eid = new_id("exe")
    status = _QUEUED if async_run else _RUNNING
    started_at = None if async_run else now
    row = {
        "id": eid,
        "project_id": pid,
        "user_id": user_id,
        "agent_key": agent_key,
        "agent_name": agent_name,
        "prompt_version": prompt_version,
        "prompt_text": prompt_text,
        "instruction": instruction,
        "provider": _clean_str(credential.get("provider")),
        "model": _clean_str(credential.get("model")),
        "source": _clean_str(credential.get("source")) or "demo",
        "status": status,
        "output": "",
        "error": None,
        "input_tokens": 0,
        "output_tokens": 0,
        "cached_tokens": 0,
        "credits": 0,
        "provider_key_id": _clean_str(credential.get("provider_key_id")),
        "api_key_id": _user_api_key_id(user),
        "task_id": "",
        "created_at": now,
        "started_at": started_at,
        "finished_at": None,
        "duration_ms": 0,
    }
    columns = ", ".join(_EXEC_COLUMNS)
    placeholders = ", ".join("?" for _ in _EXEC_COLUMNS)
    values = [row[col] for col in _EXEC_COLUMNS]
    with store._lock:
        with store._conn:
            store._conn.execute(
                f"INSERT INTO ai_executions ({columns}) VALUES ({placeholders})", values
            )

    if async_run:
        thread = threading.Thread(
            target=_run_in_thread,
            args=(store.db_path, eid),
            name=f"zc-exec-{eid}",
            daemon=True,
        )
        thread.start()
        return _execution_view(store, row, project_name=_project_name_from(project))

    return run_execution(store, eid)


def _project_name_from(project: dict | None) -> str:
    if not isinstance(project, dict):
        return ""
    data = project.get("data") if isinstance(project.get("data"), dict) else {}
    for key in ("project_name", "name"):
        value = _clean_str(data.get(key)) or _clean_str(project.get(key))
        if value:
            return value
    return _clean_str(project.get("code"))


def run_execution(store: Store, execution_id: str) -> dict:
    """执行（或重跑）一条已创建的 ``ai_executions`` 记录，返回完整执行视图。

    生成/计费/凭证错误都会落为 ``status='failed'`` 与 ``error="CODE: 消息"``，
    不向调用方抛出（仅记录不存在等结构性错误抛 ``ApiError``）。
    """
    row = _get_execution_row(store, execution_id)
    if row is None:
        raise ApiError("NOT_FOUND", "执行记录不存在", 404)

    existing_status = str(row.get("status") or "")
    if existing_status in (_DONE, _FAILED):
        return _execution_view(store, row)

    user_id = _clean_str(row.get("user_id"))
    eid = str(row["id"])
    started_at = _clean_str(row.get("started_at")) or now_iso()
    started_mono = time.monotonic()
    with store._lock:
        with store._conn:
            store._conn.execute(
                "UPDATE ai_executions SET status = ?, started_at = ?, error = NULL WHERE id = ?",
                (_RUNNING, started_at, eid),
            )

    stored_source = _clean_str(row.get("source")) or "demo"
    stored_model = _clean_str(row.get("model"))
    prompt_text = str(row.get("prompt_text") or "")
    instruction = str(row.get("instruction") or "")

    def fail(code: str, message: str) -> dict:
        _fail_run(
            store,
            eid,
            code=code,
            message=message,
            started_at=started_at,
            started_mono=started_mono,
            output="",
            input_tokens=0,
            output_tokens=0,
            cached_tokens=0,
            source=stored_source,
        )
        return _execution_view(store, _get_execution_row(store, eid) or row)

    # 1) 解析凭证
    try:
        if stored_source == "demo":
            credential = dict(llm.demo_credential())
        elif stored_source == "byok":
            credential = llm.credential_for_user(
                store, user_id, "byok", _clean_str(row.get("provider_key_id")) or None
            )
        elif stored_source == "platform":
            credential = llm.credential_for_user(store, user_id, "platform", None)
        else:
            return fail("EXECUTION_FAILED", f"不支持的执行来源：{stored_source}")
        if not credential:
            credential = dict(llm.demo_credential())
        credential = dict(credential)
        if stored_model and credential.get("source") in ("byok", "platform"):
            credential["model"] = stored_model
    except ApiError as exc:
        return fail(exc.code, exc.message)
    except Exception:  # pragma: no cover - 防御
        traceback.print_exc()
        return fail("EXECUTION_FAILED", "解析执行凭证时发生内部错误")

    # 2) 调用模型
    try:
        result = llm.chat(credential, _execution_messages(prompt_text, instruction))
        if not isinstance(result, dict):
            return fail("EXECUTION_FAILED", "模型返回了无法识别的结果")
        content = str(result.get("content") or "")
        usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
        usage = dict(usage)  # 复制一份，避免改动调用方/测试共享的 usage 对象
        input_tokens = max(0, int(usage.get("prompt_tokens") or 0))
        output_tokens = max(0, int(usage.get("completion_tokens") or 0))
        provider = _clean_str(result.get("provider")) or _clean_str(credential.get("provider"))
        model = _clean_str(result.get("model")) or _clean_str(credential.get("model"))
        source = _clean_str(result.get("source")) or _clean_str(credential.get("source")) or stored_source
        is_billing = bool(result.get("billing", credential.get("billing", False)))
        if source == "demo":
            # 演示引擎未调用真实模型：按提示词文首共享前缀标记演示“前缀缓存命中”，
            # 命中量不超过本次 prompt_tokens；无标记（旧提示词/覆盖 prompt）则为 0。
            prefix_tokens = _prompt_cache_prefix_tokens(prompt_text)
            cached_tokens = min(prefix_tokens, input_tokens)
        else:
            # BYOK / 平台：只采用 provider 返回的真实缓存用量（缺省 0），不伪造。
            cached_usage, _miss = llm.cache_usage_tokens(usage, prompt_tokens=input_tokens)
            cached_tokens = max(0, min(input_tokens, cached_usage))
        usage["cached_tokens"] = cached_tokens
        usage["cache_miss_tokens"] = max(0, input_tokens - cached_tokens)
    except ApiError as exc:
        return fail(exc.code, exc.message)
    except Exception:  # pragma: no cover - 防御
        traceback.print_exc()
        return fail("EXECUTION_FAILED", "执行过程中发生内部错误")

    # 3) 平台计费（按 token 折算积分；余额不足按余额封顶实扣）
    credits = 0
    if is_billing and source == "platform":
        try:
            # 缓存折扣：缓存命中的输入 token 按 10% 计价（cached_tokens=0 时与旧公式一致）
            credits_due = int(billing.credit_usage_for_tokens(usage))
            credits_due = max(1, credits_due)
            charge = billing.charge_usage(
                store,
                user_id,
                credits_due,
                title=f"AI 执行 · {row.get('agent_name') or row.get('agent_key') or 'AI'}",
                ref_type="execution",
                ref_id=eid,
                allow_partial=True,
                usage=usage,
            )
            if isinstance(charge, dict) and charge.get("charged") is not None:
                credits = max(0, int(charge.get("charged") or 0))
            else:
                credits = credits_due
        except ApiError as exc:
            _fail_run(
                store,
                eid,
                code=exc.code,
                message=exc.message,
                started_at=started_at,
                started_mono=started_mono,
                output=content,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cached_tokens=cached_tokens,
                provider=provider,
                model=model,
                source=source,
            )
            return _execution_view(store, _get_execution_row(store, eid) or row)
        except Exception:  # pragma: no cover - 防御
            traceback.print_exc()
            _fail_run(
                store,
                eid,
                code="BILLING_FAILED",
                message="扣费过程中发生内部错误",
                started_at=started_at,
                started_mono=started_mono,
                output=content,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cached_tokens=cached_tokens,
                provider=provider,
                model=model,
                source=source,
            )
            return _execution_view(store, _get_execution_row(store, eid) or row)

    _finish_execution(
        store,
        eid,
        status=_DONE,
        output=content,
        error=None,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_tokens=cached_tokens,
        credits=credits,
        provider=provider,
        model=model,
        source=source,
        duration_ms=int((time.monotonic() - started_mono) * 1000),
    )
    return _execution_view(store, _get_execution_row(store, eid) or row)


def get_execution(store: Store, eid: str, user: dict) -> dict:
    """``GET /api/executions/{id}``：owner/成员/admin 或对应 API Key 可读（含 output 全文）。"""
    rbac.require_scope(user, "read")
    row = _get_execution_row(store, eid)
    if row is None:
        raise ApiError("NOT_FOUND", "执行记录不存在", 404)
    pid = _clean_str(row.get("project_id"))
    if pid:
        rbac.require_project(store, pid, user, "read")
    elif not rbac.is_admin(user) and _clean_str(row.get("user_id")) != _clean_str(user.get("id")):
        raise ApiError("FORBIDDEN", "无权查看该执行记录", 403)
    return _execution_view(store, row)


def list_executions(
    store: Store,
    user: dict,
    pid: str,
    agent_key: str | None = None,
    limit: int = 20,
) -> dict:
    """``GET /api/projects/{id}/executions``：项目读权限；列表不含 output 全文。"""
    rbac.require_project(store, pid, user, "read")
    rbac.require_scope(user, "read")
    limit_n = _limit(limit, 20)
    agent = _clean_str(agent_key)
    where = "project_id = ?"
    params: list[Any] = [pid]
    if agent:
        where += " AND agent_key = ?"
        params.append(agent)
    with store._lock:
        rows = store._conn.execute(
            f"SELECT * FROM ai_executions WHERE {where} ORDER BY created_at DESC, rowid DESC",
            params,
        ).fetchall()
    total = len(rows)
    project_name = _project_name(store, pid)
    items = [
        _execution_view(store, dict(row), include_output=False, project_name=project_name)
        for row in rows[:limit_n]
    ]
    return {"items": items, "total": total}


def delete_execution(store: Store, user: dict, eid: str) -> dict:
    """``DELETE /api/executions/{id}``：项目写权限（owner/editor/admin）+ run scope；硬删。"""
    rbac.require_scope(user, "run")
    row = _get_execution_row(store, eid)
    if row is None:
        raise ApiError("NOT_FOUND", "执行记录不存在", 404)
    pid = _clean_str(row.get("project_id"))
    if pid:
        rbac.require_project(store, pid, user, "write")
    elif not rbac.is_admin(user) and _clean_str(row.get("user_id")) != _clean_str(user.get("id")):
        raise ApiError("FORBIDDEN", "无权删除该执行记录", 403)
    with store._lock:
        with store._conn:
            store._conn.execute("DELETE FROM ai_executions WHERE id = ?", (eid,))
    return {"ok": True}


# ---------------------------------------------------------------------------
# §4.5 Bridge 任务：读取 / 视图
# ---------------------------------------------------------------------------


def _get_task_row(store: Store, task_id: str) -> dict | None:
    tid = _clean_str(task_id)
    if not tid:
        return None
    with store._lock:
        row = store._conn.execute(
            "SELECT * FROM ai_tasks WHERE id = ?", (tid,)
        ).fetchone()
    return dict(row) if row else None


# 轻量项目名缓存（仅用于派生任务 title，避免每行重复 get_project）；键为 project_id。
_project_name_from_cache: dict[str, str] = {}


def _task_view(
    store: Store,
    row: dict,
    *,
    include_prompt: bool = True,
    include_output: bool = True,
    include_mcp: bool = False,
    now: datetime | None = None,
) -> dict:
    pid = _clean_str(row.get("project_id"))
    project_name = ""
    if pid:
        project_name = _project_name(store, pid)
        _project_name_from_cache[pid] = project_name
    agent_name = _clean_str(row.get("agent_name"))
    prompt_text = str(row.get("prompt_text") or "")
    output = str(row.get("output") or "")
    error_raw = str(row.get("error") or "")
    error_code, _message = _split_error(error_raw)
    status = _effective_task_status(row, now)
    title = f"{project_name} · {agent_name}"[:_MAX_TITLE] if (project_name and agent_name) else (
        agent_name[:_MAX_TITLE] if agent_name else ""
    )
    if not title:
        for line in prompt_text.splitlines():
            cleaned = line.strip().lstrip("#").strip()
            if cleaned:
                title = cleaned[:40]
                break
    title = title or "外部 AI 任务"
    view: dict[str, Any] = {
        "id": row.get("id", ""),
        "title": title,
        "status": status,
        "project_id": pid,
        "project_name": project_name,
        "agent_key": row.get("agent_key") or "",
        "agent_name": agent_name,
        "prompt_version": int(row.get("prompt_version") or 0),
        "instruction": row.get("instruction") or "",
        "prompt_chars": len(prompt_text),
        "prompt_excerpt": _excerpt(prompt_text, _PROMPT_EXCERPT),
        "output_chars": len(output),
        "output_excerpt": _excerpt(output, _OUTPUT_EXCERPT),
        "error": error_raw,
        "error_code": error_code,
        "execution_id": row.get("execution_id") or "",
        "user_id": row.get("user_id") or "",
        "created_at": row.get("created_at"),
        "expires_at": row.get("expires_at"),
        "claimed_at": row.get("claimed_at"),
        "finished_at": row.get("finished_at"),
    }
    if include_prompt:
        view["prompt_text"] = prompt_text
    if include_output:
        view["output"] = output
    if include_mcp:
        tid = row.get("id", "")
        view["mcp"] = {
            "hint": (
                "外部 AI 可通过 MCP 工具 zc_claim_task 认领任务并 zc_submit_result 回填结果，"
                "也可直接调用 REST 接口（Authorization: Bearer zc_...）。"
            ),
            "server": "tools/mcp_server.py",
            "tools": list(_MCP_TOOLS),
            "claim_path": f"/api/ai/tasks/{tid}/claim",
            "result_path": f"/api/ai/tasks/{tid}/result",
            "prompt_text_available_on": "claim",
        }
    return view


def _can_access_task(store: Store, user: dict, row: dict) -> bool:
    if rbac.is_admin(user):
        return True
    uid = _clean_str(user.get("id"))
    if uid and _clean_str(row.get("user_id")) == uid:
        return True
    pid = _clean_str(row.get("project_id"))
    if pid and store.project_role(pid, uid):
        return True
    return False


# ---------------------------------------------------------------------------
# §4.5 Bridge 任务：创建 / 列表 / 详情 / 认领 / 回填
# ---------------------------------------------------------------------------


def _new_task_id(store: Store) -> str:
    for _ in range(8):
        candidate = "t_" + secrets.token_hex(5)
        if _get_task_row(store, candidate) is None:
            return candidate
    return "t_" + secrets.token_hex(8)


def create_task(store: Store, user: dict, body: dict | None = None) -> dict:
    """``POST /api/ai/tasks``：创建 Bridge 任务。

    body：``{project_id?, agent_key?, instruction?, prompt_text?, title?, mode?}``。
    至少提供 ``project_id + agent_key``（服务端从项目当前提示词取全文）或
    ``prompt_text``（直传全文）；返回不含 ``prompt_text`` 的 task（认领时给全文）。
    """
    body = _body_dict(body)
    rbac.require_scope(user, "run")

    user_id = _clean_str(user.get("id"))
    project_id = _clean_str(body.get("project_id"))
    agent_key = _clean_str(body.get("agent_key"))
    prompt_text_in = body.get("prompt_text")
    prompt_override: str | None = None
    if prompt_text_in is not None:
        if not isinstance(prompt_text_in, str):
            raise ApiError(
                "VALIDATION_FAILED", "prompt_text 必须是字符串", 422, {"field": "prompt_text"}
            )
        if prompt_text_in.strip():
            prompt_override = prompt_text_in.strip()

    if not prompt_override and not (project_id and agent_key):
        raise ApiError(
            "VALIDATION_FAILED",
            "请提供 project_id + agent_key，或直接提供 prompt_text",
            422,
            {"fields": ["project_id", "agent_key", "prompt_text"]},
        )

    project_name = ""
    project: dict | None = None
    if project_id:
        project = rbac.require_project(store, project_id, user, "read")
        project_name = _project_name_from(project)
    if agent_key and agent_key not in registry.AGENTS:
        raise ApiError(
            "VALIDATION_FAILED",
            "请选择有效的 Agent（agent_key 不存在）",
            422,
            {"field": "agent_key", "allowed": sorted(registry.AGENTS)},
        )
    agent_name = _agent_name(agent_key) if agent_key else ""

    instruction = ""
    if body.get("instruction") is not None:
        if not isinstance(body.get("instruction"), str):
            raise ApiError(
                "VALIDATION_FAILED",
                "instruction 必须是字符串",
                422,
                {"field": "instruction"},
            )
        instruction = body["instruction"].strip()
        if len(instruction) > _MAX_INSTRUCTION:
            raise ApiError(
                "VALIDATION_FAILED",
                f"instruction 不能超过 {_MAX_INSTRUCTION} 字",
                422,
                {"field": "instruction", "max": _MAX_INSTRUCTION, "chars": len(instruction)},
            )

    title_in = ""
    if body.get("title") is not None:
        if not isinstance(body.get("title"), str):
            raise ApiError("VALIDATION_FAILED", "title 必须是字符串", 422, {"field": "title"})
        title_in = body["title"].strip()
        if len(title_in) > _MAX_TITLE:
            raise ApiError(
                "VALIDATION_FAILED",
                f"title 不能超过 {_MAX_TITLE} 字",
                422,
                {"field": "title", "max": _MAX_TITLE, "chars": len(title_in)},
            )

    current = store.get_current_prompt(project_id, agent_key) if (project_id and agent_key) else None
    if prompt_override is not None:
        prompt_text = prompt_override
        prompt_version = int(current.get("version") or 0) if current else 0
    else:
        if not current:
            raise ApiError(
                "PROMPT_NOT_FOUND",
                "尚未生成该 Agent 的提示词，请先生成后再创建任务",
                404,
                {"agent_key": agent_key},
            )
        prompt_text = str(current.get("text") or "")
        prompt_version = int(current.get("version") or 0)

    now_dt = _now_dt()
    now = now_iso()
    expires = _expires_at(now_dt)
    tid = _new_task_id(store)
    row = {
        "id": tid,
        "user_id": user_id,
        "project_id": project_id,
        "agent_key": agent_key,
        "agent_name": agent_name,
        "prompt_version": prompt_version,
        "prompt_text": prompt_text,
        "instruction": instruction,
        "status": "pending",
        "api_key_id": _user_api_key_id(user),
        "execution_id": "",
        "output": "",
        "error": None,
        "created_at": now,
        "expires_at": expires,
        "claimed_at": None,
        "finished_at": None,
    }
    columns = ", ".join(_TASK_COLUMNS)
    placeholders = ", ".join("?" for _ in _TASK_COLUMNS)
    values = [row[col] for col in _TASK_COLUMNS]
    with store._lock:
        with store._conn:
            store._conn.execute(
                f"INSERT INTO ai_tasks ({columns}) VALUES ({placeholders})", values
            )
    if project_name:
        _project_name_from_cache[project_id] = project_name
    return _task_view(store, row, include_prompt=False, include_output=False, include_mcp=True)


def list_tasks(
    store: Store,
    user: dict,
    status: str | None = None,
    project_id: str | None = None,
    limit: int = 50,
) -> dict:
    """``GET /api/ai/tasks``：默认只列未过期的 ``pending/claimed/done``；列表不含 prompt_text 全文。"""
    rbac.require_scope(user, "read")
    uid = _clean_str(user.get("id"))
    admin = rbac.is_admin(user)
    limit_n = _limit(limit, 50)

    pid = _clean_str(project_id)
    project_name = ""
    if pid:
        project = rbac.require_project(store, pid, user, "read")
        project_name = _project_name_from(project)
        _project_name_from_cache[pid] = project_name

    status_filter = _clean_str(status).lower()
    if status_filter and status_filter not in _TASK_STATUS_FILTERS:
        raise ApiError(
            "VALIDATION_FAILED",
            f"不支持的任务状态过滤：{status}",
            422,
            {"field": "status", "allowed": list(_TASK_STATUS_FILTERS)},
        )

    where = "1 = 1"
    params: list[Any] = []
    if pid:
        where += " AND project_id = ?"
        params.append(pid)

    now = _now_dt()
    with store._lock:
        rows = [
            dict(row)
            for row in store._conn.execute(
                f"SELECT * FROM ai_tasks WHERE {where} ORDER BY created_at DESC, rowid DESC",
                params,
            ).fetchall()
        ]

    accessible: set[str] | None = None
    if not admin:
        try:
            accessible = {
                str(p.get("id"))
                for p in store.list_accessible_projects(uid)
                if p.get("id")
            }
        except Exception:  # pragma: no cover - 防御
            accessible = set()

    items: list[dict] = []
    total = 0
    for row in rows:
        if not admin:
            row_pid = _clean_str(row.get("project_id"))
            if _clean_str(row.get("user_id")) != uid and not (row_pid and row_pid in (accessible or set())):
                continue
        effective = _effective_task_status(row, now)
        if status_filter:
            if status_filter != "all" and effective != status_filter:
                continue
        elif effective not in _TASK_VISIBLE_DEFAULT:
            continue
        total += 1
        if len(items) < limit_n:
            cached_name = project_name if (pid and row.get("project_id") == pid) else None
            if cached_name is not None:
                view = _task_view(store, row, include_prompt=False, include_output=False, now=now)
                if cached_name:
                    view["project_name"] = cached_name
                    if view.get("agent_name"):
                        view["title"] = f"{cached_name} · {view['agent_name']}"[:_MAX_TITLE]
            else:
                view = _task_view(store, row, include_prompt=False, include_output=False, now=now)
            items.append(view)
    return {"items": items, "total": total}


def get_task(store: Store, user: dict, tid: str) -> dict:
    """``GET /api/ai/tasks/{id}``：含 ``prompt_text``、``output``/``error``、``execution_id``。"""
    rbac.require_scope(user, "read")
    row = _get_task_row(store, tid)
    if row is None:
        raise ApiError("NOT_FOUND", "任务不存在", 404)
    if not _can_access_task(store, user, row):
        raise ApiError("FORBIDDEN", "无权查看该任务", 403)
    view = _task_view(store, row, include_prompt=True, include_output=True)
    # 任务详情内嵌 execution 时复用执行视图（含 cached_tokens / cache_hit / rate / savings）
    execution_id = _clean_str(row.get("execution_id"))
    if execution_id:
        execution_row = _get_execution_row(store, execution_id)
        if execution_row is not None:
            view["execution"] = _execution_view(store, execution_row)
    return view


def claim_task(store: Store, user: dict, tid: str) -> dict:
    """``POST /api/ai/tasks/{id}/claim``：原子认领 ``pending → claimed``，返回含提示词全文的任务。"""
    rbac.require_scope(user, "run")
    task_id = _clean_str(tid)
    with store._lock:
        row = _get_task_row(store, task_id)
        if row is None:
            raise ApiError("NOT_FOUND", "任务不存在", 404)
        if not _can_access_task(store, user, row):
            raise ApiError("FORBIDDEN", "无权认领该任务", 403)
        persisted = str(row.get("status") or "pending")
        now = _now_dt()
        if persisted in (_DONE, _FAILED):
            raise ApiError("TASK_CLOSED", "任务已结束，无法认领", 409, {"status": persisted})
        if _is_expired(row, now):
            raise ApiError(
                "TASK_EXPIRED",
                f"任务已过期（超过 {_TASK_TTL_HOURS} 小时），请重新创建",
                410,
                {"expires_at": row.get("expires_at")},
            )
        if persisted == "claimed":
            raise ApiError(
                "TASK_ALREADY_CLAIMED",
                "任务已被认领",
                409,
                {"claimed_at": row.get("claimed_at")},
            )
        if persisted != "pending":
            raise ApiError("TASK_CLOSED", "任务状态异常，无法认领", 409, {"status": persisted})
        now_iso_text = now_iso()
        with store._conn:
            cursor = store._conn.execute(
                "UPDATE ai_tasks SET status = 'claimed', claimed_at = ? WHERE id = ? AND status = 'pending'",
                (now_iso_text, task_id),
            )
        if cursor.rowcount != 1:  # pragma: no cover - 持锁下不应发生
            raise ApiError("TASK_ALREADY_CLAIMED", "任务已被认领", 409)
        row = _get_task_row(store, task_id) or row
    return _task_view(store, row, include_prompt=True, include_output=True)


def _bridge_usage_tokens(body: dict) -> tuple[int, int, int]:
    """解析 Bridge 回填的 ``(input_tokens, output_tokens, cached_tokens)``。

    兼容：``input_tokens``/``output_tokens``（既有字段）、``prompt_tokens``/
    ``completion_tokens``（别名）、``usage`` 字典（可含 ``cached_tokens`` 或
    provider 原始缓存字段如 ``prompt_cache_hit_tokens``）。``cached_tokens`` 在
    输入 token 已知时按输入 clamp；输入未知（0）时保留原值供视图展示。
    """
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}

    def _pick(*keys):
        for key in keys:
            value = body.get(key)
            if value is not None:
                return value
        return None

    input_raw = _pick("input_tokens", "prompt_tokens")
    if input_raw is None:
        input_raw = usage.get("prompt_tokens")
    output_raw = _pick("output_tokens", "completion_tokens")
    if output_raw is None:
        output_raw = usage.get("completion_tokens")
    input_tokens = _nonneg_int(input_raw)
    output_tokens = _nonneg_int(output_raw)

    cached_raw = body.get("cached_tokens")
    if cached_raw is None:
        cached_raw = usage.get("cached_tokens")
    if cached_raw is None and usage:
        cached_tokens, _miss = llm.cache_usage_tokens(usage, prompt_tokens=input_tokens)
    else:
        cached_tokens = _nonneg_int(cached_raw)
    if input_tokens > 0:
        cached_tokens = min(cached_tokens, input_tokens)
    return input_tokens, output_tokens, cached_tokens


def submit_task_result(
    store: Store, user: dict, tid: str, body: dict | None = None
) -> dict:
    """``POST /api/ai/tasks/{id}/result``：回填结果并生成一条 ``source='bridge'`` 的执行记录。

    body：``{output|result_text, status?: "done"|"failed", error?, input_tokens?,
    output_tokens?, cached_tokens?, prompt_tokens?, completion_tokens?, usage?,
    model?, provider?}``；``prompt_tokens``/``completion_tokens`` 为
    ``input_tokens``/``output_tokens`` 的别名，``usage`` 可整体传入（含
    ``cached_tokens`` 或 provider 原始缓存字段）。仅 ``pending``/``claimed`` 可提交。
    返回 ``{"task": task, "execution": execution}``。
    """
    body = _body_dict(body)
    rbac.require_scope(user, "run")
    task_id = _clean_str(tid)

    output_in: Any = None
    if "output" in body:
        output_in = body.get("output")
    elif "result_text" in body:
        output_in = body.get("result_text")

    result_status = _clean_str(body.get("status")).lower() or _DONE
    if result_status not in (_DONE, _FAILED):
        raise ApiError(
            "VALIDATION_FAILED",
            f"不支持的结果状态：{body.get('status')}",
            422,
            {"field": "status", "allowed": ["done", "failed"]},
        )

    output_text = ""
    error_text = ""
    if result_status == _DONE:
        if not isinstance(output_in, str) or not output_in.strip():
            raise ApiError(
                "VALIDATION_FAILED",
                "结果内容不能为空（output/result_text）",
                422,
                {"field": "output"},
            )
        output_text = output_in
        if len(output_text) > _MAX_OUTPUT:
            raise ApiError(
                "VALIDATION_FAILED",
                f"结果内容过长（最多 {_MAX_OUTPUT} 字）",
                422,
                {"field": "output", "max": _MAX_OUTPUT, "chars": len(output_text)},
            )
    else:
        if output_in is not None and not isinstance(output_in, str):
            raise ApiError(
                "VALIDATION_FAILED", "output 必须是字符串", 422, {"field": "output"}
            )
        output_text = ""
        raw_error = body.get("error")
        error_text = _clean_str(raw_error) if isinstance(raw_error, str) else ""
        if not error_text:
            error_text = "外部 AI 执行失败（未提供错误信息）"
        error_text = error_text[:_MAX_ERROR]

    input_tokens, output_tokens, cached_tokens = _bridge_usage_tokens(body)
    model = _clean_str(body.get("model"))[:_MAX_MODEL] or "external-ai"
    provider = _clean_str(body.get("provider"))[:_MAX_PROVIDER] or "external"

    user_id = _clean_str(user.get("id"))
    api_key_id = _user_api_key_id(user)

    with store._lock:
        row = _get_task_row(store, task_id)
        if row is None:
            raise ApiError("NOT_FOUND", "任务不存在", 404)
        if not _can_access_task(store, user, row):
            raise ApiError("FORBIDDEN", "无权提交该任务结果", 403)
        persisted = str(row.get("status") or "pending")
        now_dt = _now_dt()
        if persisted in (_DONE, _FAILED):
            raise ApiError(
                "TASK_CLOSED",
                "任务已结束，无法重复提交结果",
                409,
                {"status": persisted},
            )
        if _is_expired(row, now_dt):
            raise ApiError(
                "TASK_EXPIRED",
                f"任务已过期（超过 {_TASK_TTL_HOURS} 小时），请重新创建",
                410,
                {"expires_at": row.get("expires_at")},
            )
        if persisted not in _TASK_ACTIVE_STATUSES:
            raise ApiError("TASK_CLOSED", "任务状态异常，无法提交结果", 409, {"status": persisted})

        now = now_iso()
        exe_id = new_id("exe")
        execution_row = {
            "id": exe_id,
            "project_id": _clean_str(row.get("project_id")),
            "user_id": user_id,
            "agent_key": _clean_str(row.get("agent_key")),
            "agent_name": _clean_str(row.get("agent_name")),
            "prompt_version": int(row.get("prompt_version") or 0),
            "prompt_text": str(row.get("prompt_text") or ""),
            "instruction": str(row.get("instruction") or ""),
            "provider": provider,
            "model": model,
            "source": "bridge",
            "status": result_status,
            "output": output_text if result_status == _DONE else "",
            "error": error_text if result_status == _FAILED else None,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cached_tokens": cached_tokens,
            "credits": 0,
            "provider_key_id": "",
            "api_key_id": api_key_id,
            "task_id": task_id,
            "created_at": now,
            "started_at": now,
            "finished_at": now,
            "duration_ms": 0,
        }
        columns = ", ".join(_EXEC_COLUMNS)
        placeholders = ", ".join("?" for _ in _EXEC_COLUMNS)
        values = [execution_row[col] for col in _EXEC_COLUMNS]
        with store._conn:
            store._conn.execute(
                f"INSERT INTO ai_executions ({columns}) VALUES ({placeholders})", values
            )
            store._conn.execute(
                "UPDATE ai_tasks SET status = ?, output = ?, error = ?, execution_id = ?, "
                "finished_at = ? WHERE id = ?",
                (
                    result_status,
                    output_text if result_status == _DONE else "",
                    error_text if result_status == _FAILED else None,
                    exe_id,
                    now,
                    task_id,
                ),
            )
        task_row = _get_task_row(store, task_id) or row
        exec_row = _get_execution_row(store, exe_id) or execution_row

    return {
        "task": _task_view(store, task_row, include_prompt=True, include_output=True),
        "execution": _execution_view(store, exec_row),
    }


# ---------------------------------------------------------------------------
# MCP 配置
# ---------------------------------------------------------------------------


def mcp_config(base_url: str | None = None) -> dict:
    """返回 AI 客户端的 MCP 配置片段（``tools/mcp_server.py``，stdio）。"""
    url = _clean_str(base_url).rstrip("/") or "http://127.0.0.1:8787"
    if "://" not in url:
        url = "http://" + url
    return {
        "mcpServers": {
            "zhicheng": {
                "command": "python",
                "args": ["tools/mcp_server.py"],
                "env": {
                    "ZC_BASE_URL": url,
                    "ZC_API_KEY": "<your zc api key>",
                },
            }
        }
    }
