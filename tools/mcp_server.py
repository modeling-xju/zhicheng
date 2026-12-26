#!/usr/bin/env python3
"""智程提示词工坊 V3 · MCP stdio 服务端（纯标准库，无第三方依赖）。

用法（由 AI 客户端以子进程方式启动）：
    ZC_BASE_URL=http://127.0.0.1:8787 ZC_API_KEY=zc_xxx python tools/mcp_server.py

协议：NDJSON（每行一条 JSON-RPC 2.0 消息）；stdout 只输出 JSON-RPC 响应，日志与诊断信息一律走 stderr。
支持：initialize / notifications/initialized / ping / tools/list / tools/call。
工具（7 个，与 docs/API-V3.md §4.5 对齐）：
    zc_list_projects, zc_get_prompt, zc_create_task, zc_list_tasks,
    zc_claim_task, zc_submit_result, zc_get_execution
所有工具通过 ZC_BASE_URL 指向的智程 REST API（Authorization: Bearer ZC_API_KEY）访问数据。
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "zhicheng-mcp"
SERVER_VERSION = "1.0.0"
DEFAULT_BASE_URL = "http://127.0.0.1:8787"
DEFAULT_TIMEOUT = 30

MAX_PROMPT_CHARS = 60000
MAX_RESULT_CHARS = 50000
MAX_ERROR_CHARS = 1000
MAX_TITLE_CHARS = 80
MAX_INSTRUCTION_CHARS = 1000


# ---------------------------------------------------------------------------
# 错误类型
# ---------------------------------------------------------------------------
class ToolError(Exception):
    """工具执行错误：转为 result.content[0].text + isError:true（不泄露 API Key）。"""

    def __init__(self, message: str, code: str = "", status: int = 0) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status


class InvalidParams(Exception):
    """工具参数无效：转为 JSON-RPC error -32602。"""


# ---------------------------------------------------------------------------
# 环境与 HTTP
# ---------------------------------------------------------------------------
def _log(message: str) -> None:
    try:
        print(f"[zhicheng-mcp] {message}", file=sys.stderr, flush=True)
    except Exception:  # pragma: no cover - stderr 不可用时的兜底
        pass


def _base_url() -> str:
    value = (os.environ.get("ZC_BASE_URL") or "").strip() or DEFAULT_BASE_URL
    if not value.startswith(("http://", "https://")):
        value = "http://" + value
    value = value.rstrip("/")
    if value.endswith("/api"):
        value = value[:-4]
    return value or DEFAULT_BASE_URL


def _api_key() -> str:
    return (os.environ.get("ZC_API_KEY") or "").strip()


def _redact(text: Any) -> str:
    """脱敏：任何错误文本都不得包含 ZC_API_KEY 原文。"""
    out = str(text)
    key = _api_key()
    if key and key in out:
        out = out.replace(key, "***")
    return out


def _api_request(
    method: str,
    path: str,
    *,
    query: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> Any:
    key = _api_key()
    if not key:
        raise ToolError(
            "未配置 ZC_API_KEY：请在 MCP 客户端环境变量中设置 ZC_API_KEY=zc_...（在智程「设置 → API Key」创建，"
            "需要 read + run 权限），然后重新连接 MCP 服务。",
            "MISSING_API_KEY",
        )
    base = _base_url()
    url = base + path
    if query:
        clean = {k: v for k, v in query.items() if v not in (None, "")}
        if clean:
            url += "?" + urllib.parse.urlencode(clean)
    headers = {
        "Authorization": "Bearer " + key,
        "Accept": "application/json",
        "User-Agent": f"zhicheng-mcp/{SERVER_VERSION}",
    }
    data: bytes | None = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        raw = b""
        try:
            raw = exc.read()
        except Exception:  # pragma: no cover - 读取错误体失败
            pass
        text = raw.decode("utf-8", "replace") if raw else ""
        code = ""
        message = ""
        try:
            payload = json.loads(text) if text else None
        except ValueError:
            payload = None
        if isinstance(payload, dict):
            err = payload.get("error")
            if isinstance(err, dict):
                code = str(err.get("code") or "")
                message = str(err.get("message") or "")
            elif isinstance(err, str):
                message = err
            if not message:
                message = str(payload.get("message") or "")
        if not message:
            stripped = " ".join(text.split())
            message = stripped[:300] if stripped else f"HTTP {exc.code}"
        message = _redact(message)
        prefix = f"{code}: " if code else ""
        hint = {
            401: "（请检查 ZC_API_KEY 是否有效或已过期）",
            403: "（当前 API Key 权限不足，或无权访问该资源）",
            404: "（资源不存在或无权访问）",
            409: "（任务状态冲突，请先 zc_list_tasks 查看最新状态）",
            410: "（任务已过期，请重新创建任务）",
        }.get(exc.code, "")
        raise ToolError(f"智程 API 错误 {exc.code}：{prefix}{message}{hint}", code or f"HTTP_{exc.code}", exc.code) from None
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        raise ToolError(
            f"无法连接智程服务端 {base}：{_redact(reason)}。请确认智程服务已启动，且 ZC_BASE_URL 配置正确。",
            "CONNECTION_ERROR",
        ) from None
    except (TimeoutError, OSError) as exc:
        raise ToolError(f"调用智程服务端超时或网络错误（{base}）：{_redact(exc)}", "CONNECTION_ERROR") from None
    if not raw or not raw.strip():
        return {}
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        raise ToolError("智程服务端返回了非 JSON 响应，请检查 ZC_BASE_URL 是否指向智程 API 服务。", "BAD_RESPONSE") from None


# ---------------------------------------------------------------------------
# 参数校验辅助
# ---------------------------------------------------------------------------
def _as_args(arguments: Any) -> dict[str, Any]:
    if arguments is None:
        return {}
    if not isinstance(arguments, dict):
        raise InvalidParams("arguments 必须是 JSON 对象")
    return arguments


def _opt_str(args: dict[str, Any], name: str, *, max_len: int | None = None) -> str:
    value = args.get(name)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise InvalidParams(f"参数 {name} 必须是字符串")
    value = value.strip()
    if max_len is not None and len(value) > max_len:
        raise InvalidParams(f"参数 {name} 过长（最多 {max_len} 字符）")
    return value


def _req_str(args: dict[str, Any], name: str, *, max_len: int | None = None) -> str:
    value = _opt_str(args, name, max_len=max_len)
    if not value:
        raise InvalidParams(f"缺少必填参数：{name}")
    return value


def _opt_text(args: dict[str, Any], name: str, *, max_len: int | None = None) -> str:
    """读取文本参数（保留首尾空白与换行，不 strip）。"""
    value = args.get(name)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise InvalidParams(f"参数 {name} 必须是字符串")
    if max_len is not None and len(value) > max_len:
        raise InvalidParams(f"参数 {name} 过长（最多 {max_len} 字符）")
    return value


def _req_text(args: dict[str, Any], name: str, *, max_len: int | None = None) -> str:
    value = _opt_text(args, name, max_len=max_len)
    if not value.strip():
        raise InvalidParams(f"缺少必填参数：{name}")
    return value


def _opt_int(args: dict[str, Any], name: str, *, default: int = 0) -> int:
    value = args.get(name)
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise InvalidParams(f"参数 {name} 必须是非负整数")
    if isinstance(value, int):
        out = value
    elif isinstance(value, float) and value.is_integer():
        out = int(value)
    elif isinstance(value, str):
        text = value.strip()
        try:
            out = int(text)
        except ValueError:
            raise InvalidParams(f"参数 {name} 必须是非负整数") from None
    else:
        raise InvalidParams(f"参数 {name} 必须是非负整数")
    if out < 0:
        raise InvalidParams(f"参数 {name} 必须是非负整数")
    return out


# ---------------------------------------------------------------------------
# 工具实现
# ---------------------------------------------------------------------------
def _unwrap(payload: Any, key: str) -> Any:
    if isinstance(payload, dict) and isinstance(payload.get(key), dict):
        return payload[key]
    return payload


def _project_brief(payload: Any) -> dict[str, Any]:
    """把 GET /api/projects/{id} 的响应压缩成适合外部 AI 阅读的摘要。"""
    data = payload if isinstance(payload, dict) else {}
    project = data.get("project") if isinstance(data.get("project"), dict) else {}
    pdata = project.get("data") if isinstance(project.get("data"), dict) else {}
    stages: list[dict[str, Any]] = []
    for stage in data.get("stages") or []:
        if not isinstance(stage, dict):
            continue
        agents: list[dict[str, Any]] = []
        for agent in stage.get("agents") or []:
            if not isinstance(agent, dict):
                continue
            prompt = agent.get("prompt") if isinstance(agent.get("prompt"), dict) else {}
            agents.append(
                {
                    "agent_key": agent.get("key", ""),
                    "agent_name": agent.get("name", ""),
                    "status": agent.get("status", ""),
                    "prompt_version": prompt.get("version"),
                    "prompt_tokens": prompt.get("tokens"),
                }
            )
        stages.append(
            {
                "stage_key": stage.get("key", ""),
                "stage_label": stage.get("label", ""),
                "agents": agents,
            }
        )
    # 字段命名兼容：新 registry 用 name/description/scope/frontend_stack…，
    # 旧版/文档示例用 project_name/background/goal/tech_stack；两套都输出，优先新字段。
    name = pdata.get("name") or pdata.get("project_name") or project.get("name") or project.get("code") or ""
    description = pdata.get("description") or pdata.get("background") or ""
    frontend = pdata.get("frontend_stack") or ""
    backend = pdata.get("backend_stack") or ""
    database = pdata.get("database") or ""
    deployment = pdata.get("deployment") or ""
    tech_stack = pdata.get("tech_stack") or " / ".join(
        str(part) for part in (frontend, backend, database, deployment) if part
    )
    return {
        "project_id": project.get("id", ""),
        "code": project.get("code", ""),
        "project_name": name,
        "name": name,
        "project_type": pdata.get("project_type", ""),
        "course_profile": pdata.get("course_profile", ""),
        "description": description,
        "background": description,
        "goal": pdata.get("goal", ""),
        "target_users": pdata.get("target_users", ""),
        "scope": pdata.get("scope") or pdata.get("scope_modules") or "",
        "frontend_stack": frontend,
        "backend_stack": backend,
        "database": database,
        "deployment": deployment,
        "tech_stack": tech_stack,
        "team_size": pdata.get("team_size"),
        "planned_weeks": pdata.get("planned_weeks"),
        "budget": pdata.get("budget"),
        "stages": stages,
        "next_action": data.get("next_action"),
        "generated_at": data.get("generated_at", ""),
        "hint": "调用 zc_get_prompt(project_id, agent_key) 获取某个 Agent 最新提示词全文；zc_create_task 可基于提示词创建 Bridge 任务。",
    }


def _tool_list_projects(args: dict[str, Any]) -> dict[str, Any]:
    project_id = _opt_str(args, "project_id", max_len=120)
    if project_id:
        payload = _api_request("GET", f"/api/projects/{urllib.parse.quote(project_id, safe='')}")
        return _project_brief(payload)
    payload = _api_request("GET", "/api/projects")
    raw_items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(raw_items, list):
        raw_items = payload.get("projects") if isinstance(payload, dict) and isinstance(payload.get("projects"), list) else []
    projects: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        stage = item.get("stage") if isinstance(item.get("stage"), dict) else {}
        projects.append(
            {
                "project_id": item.get("id", ""),
                "code": item.get("code", ""),
                "project_name": item.get("name", ""),
                "project_type": item.get("project_type_label") or item.get("project_type", ""),
                "course_profile": item.get("course_profile_label") or item.get("course_profile", ""),
                "stage": stage.get("label") or stage.get("key") or "",
                "progress": item.get("progress"),
                "role": item.get("role", ""),
                "updated_at": item.get("updated_at", ""),
            }
        )
    return {
        "projects": projects,
        "total": len(projects),
        "hint": "传入 project_id 可查看项目摘要与各阶段提示词版本；调用 zc_get_prompt 获取提示词全文。",
    }


def _tool_get_prompt(args: dict[str, Any]) -> dict[str, Any]:
    project_id = _req_str(args, "project_id", max_len=120)
    agent_key = _opt_str(args, "agent_key", max_len=80)
    quoted_pid = urllib.parse.quote(project_id, safe="")
    if not agent_key:
        payload = _api_request("GET", f"/api/projects/{quoted_pid}")
        brief = _project_brief(payload)
        agents: list[dict[str, Any]] = []
        for stage in brief.get("stages") or []:
            for agent in stage.get("agents") or []:
                item = dict(agent)
                item["stage_key"] = stage.get("stage_key", "")
                item["stage_label"] = stage.get("stage_label", "")
                agents.append(item)
        return {
            "project_id": project_id,
            "project_name": brief.get("project_name", ""),
            "agents": agents,
            "hint": "未指定 agent_key，已返回提示词清单；补传 agent_key 可获取该 Agent 最新版本全文。",
        }
    payload = _api_request(
        "GET",
        f"/api/projects/{quoted_pid}/prompts/{urllib.parse.quote(agent_key, safe='')}",
    )
    prompt = _unwrap(payload, "prompt")
    if not isinstance(prompt, dict):
        raise ToolError("提示词响应格式异常", "BAD_RESPONSE")
    return {
        "project_id": project_id,
        "agent_key": prompt.get("agent_key", agent_key),
        "agent_name": prompt.get("agent_name", ""),
        "stage": prompt.get("stage", ""),
        "version": prompt.get("version"),
        "text": prompt.get("text", ""),
        "tokens": prompt.get("tokens"),
        "budget": prompt.get("budget"),
        "detail": prompt.get("detail", ""),
        "detail_label": prompt.get("detail_label", ""),
        "generated_at": prompt.get("generated_at") or prompt.get("created_at"),
        "stale": prompt.get("stale"),
        "hint": "可把 text 作为任务提示词；zc_create_task(project_id, agent_key) 会在认领时返回最新提示词全文。",
    }


def _tool_create_task(args: dict[str, Any]) -> dict[str, Any]:
    project_id = _req_str(args, "project_id", max_len=120)
    agent_key = _req_str(args, "agent_key", max_len=80)
    title = _opt_text(args, "title", max_len=MAX_TITLE_CHARS).strip()
    instruction = _opt_text(args, "instruction", max_len=MAX_INSTRUCTION_CHARS).strip()
    prompt_text = _opt_text(args, "prompt_text", max_len=MAX_PROMPT_CHARS)
    body: dict[str, Any] = {"project_id": project_id, "agent_key": agent_key}
    if title:
        body["title"] = title
    if instruction:
        body["instruction"] = instruction
    if prompt_text.strip():
        body["prompt_text"] = prompt_text
    payload = _api_request("POST", "/api/ai/tasks", body=body)
    task = _unwrap(payload, "task")
    if not isinstance(task, dict):
        raise ToolError("任务响应格式异常", "BAD_RESPONSE")
    task = dict(task)
    task["hint"] = "任务已创建（pending，24 小时内有效）。调用 zc_claim_task(task_id) 认领并获取提示词全文，完成后用 zc_submit_result 提交结果。"
    return task


def _tool_list_tasks(args: dict[str, Any]) -> dict[str, Any]:
    status = _opt_str(args, "status", max_len=20)
    if status and status not in ("pending", "claimed", "done", "failed", "expired", "all"):
        raise InvalidParams("参数 status 只能是 pending / claimed / done / failed / expired / all")
    project_id = _opt_str(args, "project_id", max_len=120)
    limit = _opt_int(args, "limit", default=20)
    if limit < 1:
        raise InvalidParams("参数 limit 必须 ≥ 1")
    limit = min(limit, 50)
    payload = _api_request(
        "GET",
        "/api/ai/tasks",
        query={"status": status, "project_id": project_id, "limit": limit},
    )
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        items = []
    total = payload.get("total", len(items)) if isinstance(payload, dict) else len(items)
    return {
        "items": items,
        "total": total,
        "hint": "默认列出当前用户可见的 pending/claimed/done 未过期任务；status 可传 pending/claimed/done/failed/expired/all；认领任务用 zc_claim_task。",
    }


def _tool_claim_task(args: dict[str, Any]) -> dict[str, Any]:
    task_id = _req_str(args, "task_id", max_len=80)
    payload = _api_request(
        "POST",
        f"/api/ai/tasks/{urllib.parse.quote(task_id, safe='')}/claim",
        body={},
    )
    task = _unwrap(payload, "task")
    if not isinstance(task, dict):
        raise ToolError("认领响应格式异常", "BAD_RESPONSE")
    task = dict(task)
    task["hint"] = "已认领。请按 prompt_text 与 instruction 完成任务，然后调用 zc_submit_result(task_id, result_text=...) 提交结果。"
    return task


def _tool_submit_result(args: dict[str, Any]) -> dict[str, Any]:
    task_id = _req_str(args, "task_id", max_len=80)
    result_text = _opt_text(args, "result_text", max_len=MAX_RESULT_CHARS)
    output = _opt_text(args, "output", max_len=MAX_RESULT_CHARS)
    text = result_text if result_text.strip() else output
    if not text.strip():
        raise InvalidParams("缺少必填参数：result_text")
    status = _opt_str(args, "status", max_len=20) or "done"
    if status not in ("done", "failed"):
        raise InvalidParams("参数 status 只能是 done 或 failed")
    input_tokens = _opt_int(args, "input_tokens", default=0)
    if "input_tokens" not in args and "prompt_tokens" in args:
        input_tokens = _opt_int(args, "prompt_tokens", default=0)
    output_tokens = _opt_int(args, "output_tokens", default=0)
    if "output_tokens" not in args and "completion_tokens" in args:
        output_tokens = _opt_int(args, "completion_tokens", default=0)
    body: dict[str, Any] = {
        "status": status,
        "output": text,
        "output_tokens": output_tokens,
        "input_tokens": input_tokens,
        "model": _opt_str(args, "model", max_len=80),
        "provider": _opt_str(args, "provider", max_len=40),
    }
    if "cached_tokens" in args:
        body["cached_tokens"] = _opt_int(args, "cached_tokens", default=0)
    if status == "failed":
        err = _opt_text(args, "error", max_len=MAX_ERROR_CHARS).strip()
        body["error"] = err or "外部 AI 执行失败（未提供错误信息）"
    payload = _api_request(
        "POST",
        f"/api/ai/tasks/{urllib.parse.quote(task_id, safe='')}/result",
        body=body,
    )
    task = _unwrap(payload, "task") if isinstance(payload, dict) and "task" in payload else payload
    execution = payload.get("execution") if isinstance(payload, dict) else None
    out: dict[str, Any] = {"task": task, "execution": execution}
    if isinstance(task, dict) and task.get("execution_id"):
        out["hint"] = "结果已提交并生成执行记录；可用 zc_get_execution(execution_id) 查看完整记录。"
    return out


def _tool_get_execution(args: dict[str, Any]) -> dict[str, Any]:
    execution_id = _req_str(args, "execution_id", max_len=80)
    payload = _api_request("GET", f"/api/executions/{urllib.parse.quote(execution_id, safe='')}")
    execution = _unwrap(payload, "execution")
    if not isinstance(execution, dict):
        raise ToolError("执行记录响应格式异常", "BAD_RESPONSE")
    return execution


TOOLS: list[dict[str, Any]] = [
    {
        "name": "zc_list_projects",
        "description": "列出当前用户可见的项目；传入 project_id 时返回该项目的摘要（基本信息、各阶段 Agent 与提示词版本、下一步建议）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {
                    "type": "string",
                    "description": "可选。项目 ID；不传则列出所有可见项目。",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "zc_get_prompt",
        "description": "读取项目某个 Agent 的最新提示词全文；不传 agent_key 时返回该项目所有 Agent 的提示词清单与版本。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "项目 ID。"},
                "agent_key": {
                    "type": "string",
                    "description": "可选。Agent key（如 requirements、evm、backend 等）；不传则返回提示词清单。",
                },
            },
            "required": ["project_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "zc_create_task",
        "description": "基于项目提示词创建 Bridge 任务（pending，24 小时内有效）。不传 prompt_text 时，任务在认领时返回项目最新提示词全文。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "项目 ID。"},
                "agent_key": {"type": "string", "description": "Agent key（如 requirements、backend）。"},
                "title": {"type": "string", "description": "可选。任务标题（≤80 字），默认由项目名与 Agent 名生成。"},
                "instruction": {"type": "string", "description": "可选。给外部 AI 的补充指令（≤1000 字）。"},
                "prompt_text": {"type": "string", "description": "可选。自定义提示词全文；不传则认领时取项目最新提示词。"},
            },
            "required": ["project_id", "agent_key"],
            "additionalProperties": False,
        },
    },
    {
        "name": "zc_list_tasks",
        "description": "列出 Bridge 任务；默认只列当前用户可见的 pending/claimed/done 未过期任务，可按 status 过滤。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "enum": ["pending", "claimed", "done", "failed", "expired", "all"],
                    "description": "可选。任务状态过滤。",
                },
                "project_id": {"type": "string", "description": "可选。按项目过滤。"},
                "limit": {"type": "integer", "description": "可选。返回数量上限（1–50，默认 20）。"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "zc_claim_task",
        "description": "认领 Bridge 任务：pending→claimed，返回提示词全文与补充指令；任务过期、已被认领或已关闭时返回错误。",
        "inputSchema": {
            "type": "object",
            "properties": {"task_id": {"type": "string", "description": "任务 ID（t_ 开头）。"}},
            "required": ["task_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "zc_submit_result",
        "description": "提交 Bridge 任务结果（done 或 failed）：写入结果文本并生成一条计费为 0 的执行记录；可附带 tokens 与模型信息。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string", "description": "任务 ID（t_ 开头）。"},
                "result_text": {"type": "string", "description": "任务结果全文（≤50000 字符）；failed 时可留空并填 error。"},
                "output": {"type": "string", "description": "result_text 的别名。"},
                "status": {
                    "type": "string",
                    "enum": ["done", "failed"],
                    "description": "可选。默认 done。",
                },
                "error": {"type": "string", "description": "可选。失败原因（仅 status=failed 时使用）。"},
                "output_tokens": {"type": "integer", "description": "可选。输出 token 数。"},
                "input_tokens": {"type": "integer", "description": "可选。输入 token 数。"},
                "cached_tokens": {"type": "integer", "description": "可选。缓存命中的输入 token 数（用于统计/计费折扣）。"},
                "prompt_tokens": {"type": "integer", "description": "可选。输入 token 数（input_tokens 的别名）。"},
                "completion_tokens": {"type": "integer", "description": "可选。输出 token 数（output_tokens 的别名）。"},
                "model": {"type": "string", "description": "可选。实际使用的模型名。"},
                "provider": {"type": "string", "description": "可选。实际使用的服务商。"},
            },
            "required": ["task_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "zc_get_execution",
        "description": "查看 AI 执行记录（状态、输出全文、tokens、credits、错误信息等）。",
        "inputSchema": {
            "type": "object",
            "properties": {"execution_id": {"type": "string", "description": "执行记录 ID（exe_ 开头）。"}},
            "required": ["execution_id"],
            "additionalProperties": False,
        },
    },
]

TOOL_HANDLERS: dict[str, Any] = {
    "zc_list_projects": _tool_list_projects,
    "zc_get_prompt": _tool_get_prompt,
    "zc_create_task": _tool_create_task,
    "zc_list_tasks": _tool_list_tasks,
    "zc_claim_task": _tool_claim_task,
    "zc_submit_result": _tool_submit_result,
    "zc_get_execution": _tool_get_execution,
}


def _call_tool(name: Any, arguments: Any) -> dict[str, Any]:
    """执行工具；返回 MCP CallToolResult。参数错误抛 InvalidParams，执行错误转 isError 文本。"""
    if not isinstance(name, str) or not name.strip():
        raise InvalidParams("缺少工具名 name")
    handler = TOOL_HANDLERS.get(name.strip())
    if handler is None:
        raise InvalidParams(f"未知工具：{name}（可用：{', '.join(TOOL_HANDLERS)}）")
    args = _as_args(arguments)
    try:
        data = handler(args)
    except InvalidParams:
        raise
    except ToolError as exc:
        code = f"{exc.code}: " if exc.code else ""
        return {"content": [{"type": "text", "text": _redact(code + exc.message)}], "isError": True}
    except Exception as exc:  # noqa: BLE001 - 任何工具内部错误都必须转成文本结果
        _log(f"tool {name} crashed: {exc!r}")
        return {"content": [{"type": "text", "text": _redact(f"工具执行内部错误：{exc}")}], "isError": True}
    if isinstance(data, str):
        text = data
    else:
        try:
            text = json.dumps(data, ensure_ascii=False, indent=2)
        except (TypeError, ValueError):
            text = str(data)
    return {"content": [{"type": "text", "text": text}], "isError": False}


# ---------------------------------------------------------------------------
# JSON-RPC 2.0 分发
# ---------------------------------------------------------------------------
def _error_response(msg_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def _result_response(msg_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def handle_message(message: Any) -> dict[str, Any] | None:
    """处理单条 JSON-RPC 消息；返回响应 dict，通知（无 id）返回 None。"""
    if not isinstance(message, dict):
        return _error_response(None, -32600, "Invalid Request")
    has_id = "id" in message
    msg_id = message.get("id")
    method = message.get("method")
    if not isinstance(method, str) or not method:
        return _error_response(msg_id if has_id else None, -32600, "Invalid Request: 缺少 method")
    params = message.get("params")
    if params is None:
        params = {}
    if method == "initialize":
        if not has_id:
            return None
        return _result_response(
            msg_id,
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": (
                    "智程提示词工坊 MCP：用 zc_list_projects / zc_get_prompt 读取项目与提示词；"
                    "用 zc_create_task → zc_claim_task → zc_submit_result 完成外部 AI 任务；"
                    "zc_get_execution 查看执行记录。需配置 ZC_BASE_URL 与 ZC_API_KEY（read+run 权限）。"
                ),
            },
        )
    if method in ("notifications/initialized", "notifications/cancelled", "initialized"):
        return None
    if method == "ping":
        return _result_response(msg_id, {}) if has_id else None
    if method == "tools/list":
        if not has_id:
            return None
        return _result_response(msg_id, {"tools": TOOLS})
    if method == "tools/call":
        if not has_id:
            return None
        if not isinstance(params, dict):
            return _error_response(msg_id, -32602, "Invalid params: params 必须是对象")
        try:
            result = _call_tool(params.get("name"), params.get("arguments"))
        except InvalidParams as exc:
            return _error_response(msg_id, -32602, f"Invalid params: {exc}")
        except Exception as exc:  # noqa: BLE001
            _log(f"tools/call failed: {exc!r}")
            return _error_response(msg_id, -32603, "Internal error")
        return _result_response(msg_id, result)
    if not has_id:
        return None  # 未知通知按 JSON-RPC 规范忽略
    return _error_response(msg_id, -32601, f"Method not found: {method}")


def _write_line(stream: Any, text: str) -> None:
    try:
        stream.write(text)
        stream.flush()
    except TypeError:  # 二进制流（sys.stdout.buffer / BytesIO）
        stream.write(text.encode("utf-8"))
        stream.flush()


def serve(stdin: Any = None, stdout: Any = None, stderr: Any = None) -> None:
    """NDJSON 主循环：每行一条 JSON-RPC 消息，每条请求写回一行响应。"""
    in_stream = stdin if stdin is not None else sys.stdin.buffer
    out_stream = stdout if stdout is not None else sys.stdout.buffer
    err_stream = stderr if stderr is not None else sys.stderr
    while True:
        raw = in_stream.readline()
        if not raw:
            break
        if isinstance(raw, bytes):
            line = raw.decode("utf-8", "replace")
        else:
            line = raw
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            _write_line(out_stream, json.dumps(_error_response(None, -32700, "Parse error: 非法 JSON"), ensure_ascii=False) + "\n")
            continue
        try:
            response = handle_message(message)
        except Exception as exc:  # noqa: BLE001
            print(f"[zhicheng-mcp] handler crashed: {exc!r}", file=err_stream)
            if isinstance(message, dict) and "id" in message:
                response = _error_response(message.get("id"), -32603, "Internal error")
            else:
                response = None
        if response is not None:
            try:
                text = json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n"
            except (TypeError, ValueError):
                text = json.dumps(_error_response(response.get("id"), -32603, "Internal error"), ensure_ascii=False) + "\n"
            _write_line(out_stream, text)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--help" in args or "-h" in args:
        print(__doc__.strip(), file=sys.stderr)
        return 0
    if "--version" in args:
        print(f"{SERVER_NAME} {SERVER_VERSION}", file=sys.stderr)
        return 0
    _log(
        f"starting: base_url={_base_url()} api_key={'configured' if _api_key() else 'MISSING'} (stdio NDJSON)"
    )
    try:
        serve()
    except KeyboardInterrupt:
        pass
    except BrokenPipeError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
