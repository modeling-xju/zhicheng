"""工坊 Agent：确定性意图 + 只读工具 + 待确认动作（HITL）+ 可选 LLM 兜底。

设计原则（与 docs/API-V2.md §3 对齐）：
- 只读/重算类工具低风险自动执行；改档案 / 单工序重算 / 采纳建议 / 记录反馈
  统一走 `propose_*` 创建 pending 动作，必须经 `confirm(decision="apply")` 才写库。
- 事实一律来自真实 store / presenter / orchestrator；无 Key 时走本地规则引擎，
  不依赖任何外部服务。LLM 仅在有 Key 且意图未命中时兜底自由问答（不创建动作）。
- 所有消息、摘要、动作标题与评论入库/返回前脱敏；raw_notes 永不出现在回复中。
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from . import agent_tools, ai as ai_module, errors, orchestrator, presenter, registry, services
from .engine import masking
from .engine import evm as evm_engine
from .store import new_id, now_iso

MAX_MESSAGE = 500
MAX_COMMENT = 240
ACTIONS_BY_ID = {tool["key"]: tool for tool in agent_tools.ASSISTANT_TOOLS}

_AGENT_IDS = {agent["id"]: key for key, agent in registry.AGENTS.items()}
_AGENT_WORDS: list[tuple[str, str]] = [
    ("脱敏", "privacy"),
    ("隐私", "privacy"),
    ("需求", "requirements"),
    ("立项", "requirements"),
    ("挣值", "evm"),
    ("图纸", "diagrams"),
    ("数据库", "database"),
    ("后端", "backend"),
    ("前端", "frontend"),
    ("版本", "version"),
    ("日志", "logging"),
    ("安全", "security"),
    ("文档", "docs"),
    ("变更", "change"),
    ("反馈", "feedback"),
]

_FIELD_VERBS = "改为|改成|改到|调整为|调整到|调整成|调到|调成|设为|设置为|设成|换成|换为|提到|提高到|增加到|加到|变成|变为|修改为|修改成|更新为|更新成"

_FIELD_HELP = {
    "budget": "预算（1000–100000 元）",
    "actual_cost": "实际成本（可大于预算，体现超支）",
    "planned_weeks": "计划周数（1–104）",
    "elapsed_weeks": "当前周（0–104，且不超过计划周数）",
    "percent_complete": "完成度（0–100%）",
    "team_size": "团队人数（1–50）",
    "name": "项目名称",
    "description": "项目背景与目标",
    "target_users": "目标用户 / 干系人",
    "scope": "核心范围 / 模块",
    "entities": "核心业务实体",
    "frontend_stack": "前端技术栈",
    "backend_stack": "后端技术栈",
    "database": "数据库",
}


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------
def _norm(text: Any) -> str:
    return unicodedata.normalize("NFKC", str(text or "")).strip()


def _masked(text: str, limit: int = 0) -> str:
    safe, _ = masking.mask_text(text or "")
    if limit and len(safe) > limit:
        safe = safe[: max(0, limit - 1)] + "…"
    return safe


def _short(value: Any, limit: int = 80) -> str:
    text = str(value if value is not None else "")
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _project(store, project_id: str) -> dict[str, Any]:
    raw = store.get_project(str(project_id or ""))
    if not raw:
        raise errors.ApiError("NOT_FOUND", f"项目不存在：{project_id}", 404, {"project_id": project_id})
    return raw


def _agent_states(detail: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for stage in detail.get("stages") or []:
        for agent in stage.get("agents") or []:
            out[agent["key"]] = agent
    return out


def _agent_meta(key: str) -> dict[str, Any]:
    agent = registry.AGENTS[key]
    return {"key": key, "id": agent["id"], "name": agent["name"], "label": f"{agent['id']} {agent['name']}"}


def _resolve_agent(text: str) -> str | None:
    norm = _norm(text)
    match = re.search(r"[aA]\s*0?(\d{1,2})", norm)
    if match:
        key = _AGENT_IDS.get(f"A{int(match.group(1)):02d}")
        if key:
            return key
    for word, key in _AGENT_WORDS:
        if word in norm:
            return key
    for key, agent in registry.AGENTS.items():
        if agent["name"] in norm:
            return key
    return None


def _tool_entry(key: str, summary: str, *, auto: bool | None = None, ok: bool = True) -> dict[str, Any]:
    meta = ACTIONS_BY_ID.get(key, {})
    return {
        "key": key,
        "label": meta.get("label", key),
        "summary": _short(summary, 120),
        "auto": bool(meta.get("auto", True)) if auto is None else auto,
        "ok": ok,
    }


def _fmt_value(field: str, value: Any) -> str:
    if field in ("budget", "actual_cost"):
        try:
            number = float(value)
            return f"¥{number:,.0f}" if abs(number - round(number)) < 1e-9 else f"¥{number:,.2f}"
        except (TypeError, ValueError):
            return str(value)
    if field in ("planned_weeks", "elapsed_weeks"):
        return f"{value} 周"
    if field == "percent_complete":
        return f"{value}%"
    if field == "team_size":
        return f"{value} 人"
    if field in registry.FIELD_LABELS and field in ("frontend_stack", "backend_stack", "database"):
        return services.option_label(field, value)
    text = str(value if value is not None else "")
    return _short(text, 60)


def _field_label(field: str) -> str:
    return services.field_label(field)


def _money(text: str) -> int | None:
    cleaned = _norm(text).replace(",", "").replace("，", "")
    try:
        value = float(cleaned)
    except ValueError:
        return None
    if value != int(value):
        return None
    return int(value)


def _num(text: str) -> float | None:
    cleaned = _norm(text).replace(",", "").replace("，", "")
    try:
        return float(cleaned)
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# 确定性字段解析
# ---------------------------------------------------------------------------
_ADD_WORDS = "加上|新增|增加|补充|添加|加入|加"
_REMOVE_WORDS = "去掉|移除|删除|删掉|剔除|减去|移除掉"


def _split_items(text: str) -> list[str]:
    raw = re.sub(r"[。.!！?？]+$", "", text.strip())
    parts = re.split(r"[、,，;；/]|以及|和|及", raw)
    return [part.strip(" 「」“”\"'") for part in parts if part.strip(" 「」“”\"'")]


def _enum_match(field: str, text: str) -> str | None:
    norm = _norm(text).lower()
    aliases = {
        "frontend_stack": [("react", "react"), ("vue", "vue3"), ("uni", "uni"), ("小程序", "uni"), ("h5", "uni"), ("原生", "vanilla"), ("vanilla", "vanilla"), ("html", "vanilla")],
        "backend_stack": [("fastapi", "fastapi"), ("spring", "spring"), ("java", "spring"), ("express", "express"), ("node", "express"), ("flask", "flask"), ("python", "fastapi")],
        "database": [("postgres", "postgres"), ("pg", "postgres"), ("mysql", "mysql"), ("sqlite", "sqlite")],
    }
    for word, value in aliases.get(field, []):
        if word in norm:
            return value
    for item in {"frontend_stack": registry.FRONTEND_STACKS, "backend_stack": registry.BACKEND_STACKS, "database": registry.DATABASES}.get(field, []):
        if item["value"].lower() in norm or item["label"].lower() in norm:
            return item["value"]
    return None


def _parse_settings(norm: str) -> dict[str, Any]:
    patch: dict[str, Any] = {}
    # 档位：默认档位切到精简 / 生成偏好改成详细 / 档位 标准
    if re.search(r"(默认档位|档位|详细程度|详细度|生成偏好|篇幅档)", norm) and not re.search(r"三档|档位预算", norm):
        m = re.search(r"(精简|标准|详细)", norm)
        if m:
            patch["detail_level"] = {"精简": "concise", "标准": "standard", "详细": "detailed"}[m.group(1)]
    # token 预算：篇幅预算改成 4200 tokens / 预算调到 4200 tokens
    m = re.search(r"(?:篇幅预算|token\s*预算|预算\s*tokens?|字数预算|token|tokens|篇幅)[^0-9]{0,12}?([0-9][0-9,]*)", norm, re.I)
    if m and re.search(r"token|篇幅|字数", norm, re.I):
        patch["token_budget"] = int(m.group(1).replace(",", ""))
    return patch


def _parse_fields(norm: str) -> tuple[dict[str, Any], str | None]:
    """返回 (patch, 错误提示)。只处理明确可解析的字段改动。"""
    patch: dict[str, Any] = {}

    # 1) 名称
    m = re.search(rf"(?:项目名称|项目名|名字|名称)[^，。；,\n]{{0,10}}?(?:{_FIELD_VERBS})\s*[「『“\"']?([^，。；,\n」』”\"']+)", norm)
    if not m:
        m = re.search(rf"把(?:项目名称|项目名|名字|名称)\s*(?:{_FIELD_VERBS})\s*[「『“\"']?([^，。；,\n」』”\"']+)", norm)
    if m:
        patch["name"] = m.group(1).strip(" 「」『』“”\"'")

    # 2) 背景/目标
    m = re.search(rf"(?:项目背景|项目目标|背景|目标|描述)[^，。；,\n]{{0,10}}?(?:{_FIELD_VERBS})\s*[：:]?\s*(.+)", norm)
    if m:
        patch["description"] = m.group(1).strip(" 「」『』“”\"'")

    # 3) 列表字段：目标用户 / 范围 / 实体
    list_specs = [
        ("target_users", r"(?:目标用户|用户|干系人)"),
        ("scope", r"(?:核心范围|范围|模块)"),
        ("entities", r"(?:核心业务实体|业务实体|实体|数据对象)"),
    ]
    for field, head in list_specs:
        add = re.search(rf"{head}[^，。；,\n]{{0,8}}?(?:{_ADD_WORDS})\s*([^。；;\n]+)", norm)
        rem = re.search(rf"{head}[^，。；,\n]{{0,8}}?(?:{_REMOVE_WORDS})\s*([^。；;\n]+)", norm)
        # 替换：“把范围改成 商品发布、下单”“目标用户改为 在校学生”
        rep = re.search(rf"{head}[^，。；,\n]{{0,8}}?(?:改成|改为|换成|替换为|设为|设置为)\s*[「『“\"']?([^。；;\n]+)", norm)
        if add:
            patch[field] = {"__op__": "add", "items": _split_items(add.group(1))}
        elif rem:
            patch[field] = {"__op__": "remove", "items": _split_items(rem.group(1))}
        elif rep:
            patch[field] = "、".join(_split_items(rep.group(1)))

    # 4) 数值字段
    # 预算（支持“从 6400 提到 6800”取目标值；剔除“篇幅预算/token 预算”等偏好语境）
    budget_ctx = re.sub(r"(?:篇幅预算|字数预算|token\s*预算|预算\s*tokens?)", " ", norm, flags=re.I)
    if "预算" in budget_ctx:
        m = re.search(r"预算[^0-9]{0,14}?[¥￥]?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:元|块)?\s*(?:提到|提高到|调到|调整到|改到|涨到|增加到|增至|变为|变成|到)\s*[¥￥]?\s*([0-9][0-9,]*(?:\.[0-9]+)?)", budget_ctx)
        if m:
            val = _money(m.group(2))
            if val is not None:
                patch["budget"] = val
        else:
            m = re.search(r"预算[^0-9]{0,14}?[¥￥]?\s*([0-9][0-9,]*(?:\.[0-9]+)?)", budget_ctx)
            if m:
                val = _money(m.group(1))
                if val is not None:
                    patch["budget"] = val
    # 实际成本（不含“预算”语境）
    if "实际成本" in norm or "已花成本" in norm or ("成本" in norm and "预算" not in norm):
        m = re.search(r"(?:实际成本|已花成本|已花费|成本)[^0-9]{0,14}?[¥￥]?\s*([0-9][0-9,]*(?:\.[0-9]+)?)", norm)
        if m:
            val = _money(m.group(1))
            if val is not None:
                patch["actual_cost"] = val
    # 计划周数
    m = re.search(r"(?:计划工期|总工期|计划周数|工期)[^0-9]{0,10}?([0-9]+)\s*周?", norm)
    if m and ("周" in norm or "工期" in norm):
        patch["planned_weeks"] = int(m.group(1))
    # 当前周
    m = re.search(r"(?:已用|已过|当前|现在|到第|进行到|进度到)[^0-9]{0,8}?([0-9]+)\s*周", norm)
    if m:
        patch["elapsed_weeks"] = int(m.group(1))
    # 完成度
    m = re.search(r"(?:完成度|完成率|进度)[^0-9]{0,10}?([0-9]+(?:\.[0-9]+)?)\s*%?", norm)
    if m and ("%" in norm or "完成" in norm or "进度" in norm):
        raw_value = m.group(1)
        patch["percent_complete"] = int(round(float(raw_value)))
    # 团队人数
    m = re.search(r"(?:团队人数|团队规模|团队)[^0-9]{0,10}?([0-9]+)\s*人?", norm)
    if m and ("团队" in norm or "人数" in norm):
        patch["team_size"] = int(m.group(1))

    # 5) 技术栈枚举
    for field, head in (("frontend_stack", "前端"), ("backend_stack", "后端"), ("database", "数据库")):
        m = re.search(rf"{head}[^，。；,\n]{{0,12}}?(?:{_FIELD_VERBS})[^，。；,\n]{{0,6}}?([^，。；,\n]+)", norm)
        if m:
            value = _enum_match(field, m.group(1))
            if value:
                patch[field] = value
            else:
                return {}, f"没认出{_field_label(field)}的取值；可以说 Vue/React、FastAPI/Spring/Express/Flask、PostgreSQL/MySQL/SQLite。"

    return patch, None


def _apply_list_ops(raw_data: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """把 add/remove 列表指令落到完整文本值；返回替换后的 patch。"""
    out: dict[str, Any] = {}
    for field, value in patch.items():
        if isinstance(value, dict) and value.get("__op__"):
            current = str(raw_data.get(field) or "")
            items = [part.strip() for part in re.split(r"[、,，;；/]", current) if part.strip()]
            for item in value.get("items") or []:
                if value["__op__"] == "add":
                    if item not in items:
                        items.append(item)
                else:
                    items = [existing for existing in items if existing != item and item not in existing]
            out[field] = "、".join(items)
        else:
            out[field] = value
    return out


# ---------------------------------------------------------------------------
# 只读事实与文案片段
# ---------------------------------------------------------------------------
def _run_line(store, project_id: str) -> str:
    total, runs = store.list_runs(project_id, limit=1)
    if not runs:
        return "暂无运行记录"
    run = runs[0]
    kind = dict(registry.RUN_KIND_LABELS).get(run["kind"], run["kind"]) if hasattr(registry, "RUN_KIND_LABELS") else run["kind"]
    return f"{kind} · {run.get('started_at', '')[:16].replace('T', ' ')} · {run.get('summary') or run.get('status')}"


def _progress_data(store, raw: dict[str, Any]) -> dict[str, Any]:
    detail = presenter.project_detail(store, raw["id"])
    states = _agent_states(detail)
    progress = detail.get("progress") or {}
    stale = [agent for agent in states.values() if agent.get("status") == "stale"]
    ready = [agent for agent in states.values() if agent.get("status") == "ready"]
    locked = [agent for agent in states.values() if agent.get("status") == "locked"]
    open_change = (detail.get("changes") or {}).get("open")
    return {
        "detail": detail,
        "states": states,
        "progress": progress,
        "stale": stale,
        "ready": ready,
        "locked": locked,
        "open_change": open_change,
        "next_action": detail.get("next_action") or {},
    }


def _reply_progress(store, raw: dict[str, Any]) -> dict[str, Any]:
    data = _progress_data(store, raw)
    progress = data["progress"]
    states = data["states"]
    next_action = data["next_action"]
    stale = data["stale"]
    locked = data["locked"]
    open_change = data["open_change"]
    latest_run = _run_line(store, raw["id"])
    lines = [
        f"**项目进度：{progress.get('generated', 0)}/{progress.get('total', 0)} 已落笔**"
        f"（最新 {progress.get('fresh', 0)} · 待重算 {progress.get('stale', 0)} · 可生成 {progress.get('ready', 0)} · 待上游 {progress.get('locked', 0)}）"
    ]
    if open_change:
        lines.append(
            f"- 未闭环变更：{open_change.get('id')}「{_short(open_change.get('summary', ''), 28)}」仍待 {len(open_change.get('remaining') or [])} 道工序收口。"
        )
    if stale:
        lines.append("- 待重算：" + "、".join(agent_tools.agent_label(agent["key"]) for agent in stale[:6]) + ("…" if len(stale) > 6 else ""))
    if locked:
        lines.append("- 待上游：" + "、".join(f"{agent_tools.agent_label(agent['key'])}（缺 {len(agent.get('missing_deps') or [])} 项）" for agent in locked[:4]))
    if data["ready"]:
        lines.append("- 可立即生成：" + "、".join(agent_tools.agent_label(agent["key"]) for agent in data["ready"][:5]))
    lines.append(f"- 下一步：{next_action.get('message', '全部最新，可体检、反馈或导出。')}")
    lines.append(f"- 最近运行：{latest_run}")
    summary = f"已落笔 {progress.get('generated', 0)}/{progress.get('total', 0)} · 待重算 {progress.get('stale', 0)} · 待上游 {progress.get('locked', 0)}"
    quick: list[str] = []
    if next_action.get("agent_key") and next_action["agent_key"] in registry.AGENTS:
        quick.append(f"把 {_agent_meta(next_action['agent_key'])['id']} 重新生成")
    if stale or open_change:
        quick.append("重算受影响提示词")
    quick += ["挣值怎么样？", "哪些待重算？"]
    return {
        "reply": "\n".join(lines),
        "quick_replies": list(dict.fromkeys(quick))[:4],
        "tools": [_tool_entry("get_project_progress", summary)],
        "actions": [],
        "run_id": None,
        "engine": "deterministic",
    }


def _reply_stale(store, raw: dict[str, Any]) -> dict[str, Any]:
    data = _progress_data(store, raw)
    stale = data["stale"]
    locked = data["locked"]
    if not stale and not locked:
        reply = "目前没有待重算或受阻的工序；13 道工序都已是最新（或暂无）。可以直接体检、写反馈或导出。"
    else:
        lines: list[str] = []
        if stale:
            lines.append("**待重算（已生成但关联字段或上游已变化）**")
            for agent in stale:
                reasons = "；".join(agent.get("stale_reasons") or []) or "上游或字段变化"
                lines.append(f"- {agent_tools.agent_label(agent['key'])}：{reasons}")
        if locked:
            lines.append("**待上游（依赖未就绪，暂不能生成）**")
            for agent in locked:
                missing = "、".join(agent_tools.agent_label(dep) for dep in (agent.get("missing_deps") or [])) or "上游未生成"
                lines.append(f"- {agent_tools.agent_label(agent['key'])}：缺 {missing}")
        reply = "\n".join(lines)
    summary = f"待重算 {len(stale)} · 待上游 {len(locked)}"
    quick = ["重算受影响提示词", "现在最该做什么？"] if (stale or locked) else ["现在最该做什么？", "挣值怎么样？"]
    return {
        "reply": reply,
        "quick_replies": quick,
        "tools": [_tool_entry("find_stale_or_blocked", summary)],
        "actions": [],
        "run_id": None,
        "engine": "deterministic",
    }


def _evm_facts(evm: dict[str, Any]) -> str:
    if not evm or not evm.get("valid"):
        return "EVM 数据不足（缺少预算/周数/完成度/实际成本中的部分字段），暂不能给出 SPI/CPI 结论。"
    tcpi = evm.get("tcpi")
    tcpi_text = "N/A（剩余预算 ≤ 0，无定义）" if tcpi is None else str(tcpi)
    return (
        f"健康结论：{evm.get('health_label', '')} · {evm.get('status_label', '')}。"
        f"SPI {evm.get('spi')}，CPI {evm.get('cpi')}，SV {_fmt_value('budget', evm.get('sv', 0))}，CV {_fmt_value('budget', evm.get('cv', 0))}，"
        f"EAC {_fmt_value('budget', evm.get('eac', 0))}，VAC {_fmt_value('budget', evm.get('vac', 0))}，TCPI {tcpi_text}。"
    )


def _reply_evm(store, raw: dict[str, Any]) -> dict[str, Any]:
    detail = presenter.project_detail(store, raw["id"])
    evm = detail.get("evm") or {}
    lines = ["**挣值体检结论**", _evm_facts(evm)]
    if evm.get("valid"):
        lines.append(
            f"- 进度：第 {evm.get('inputs', {}).get('elapsed_weeks', '?')} / {evm.get('inputs', {}).get('planned_weeks', '?')} 周；"
            f"计划完成 {evm.get('percent_planned')}%，实际完成 {evm.get('percent_complete')}%。"
        )
        for insight in (evm.get("insights") or [])[:3]:
            lines.append(f"- {insight}")
        actions = evm.get("actions") or []
        if actions:
            lines.append(f"- 建议先做：{actions[0]}")
    summary = (
        f"SPI {evm.get('spi')} / CPI {evm.get('cpi')} · {evm.get('health_label', '')}"
        if evm.get("valid")
        else "EVM 数据不足"
    )
    return {
        "reply": "\n".join(lines),
        "quick_replies": ["如果预算改成 6800 会怎样？", "现在最该做什么？"],
        "tools": [_tool_entry("get_evm_brief", summary)],
        "actions": [],
        "run_id": None,
        "engine": "deterministic",
    }


def _reply_readiness(store, raw: dict[str, Any], key: str) -> dict[str, Any]:
    data = _progress_data(store, raw)
    agent = data["states"].get(key)
    meta = _agent_meta(key)
    if not agent:
        return _fallback_reply("没找到这道工序。可以说 A07、后端开发 Agent 等。")
    status = agent.get("status")
    deps = agent.get("deps") or []
    missing = agent.get("missing_deps") or []
    reasons = agent.get("stale_reasons") or []
    lines = [f"**{meta['label']} · 就绪判断**"]
    lines.append(f"- 当前状态：{_STATUS_LABEL.get(status, status)}")
    lines.append(f"- 上游依赖（{len(deps)}）：" + ("、".join(agent_tools.agent_label(dep) for dep in deps) or "无"))
    if missing:
        lines.append("- 缺失上游：" + "、".join(agent_tools.agent_label(dep) for dep in missing))
    if reasons:
        lines.append("- 待重算原因：" + "；".join(reasons))
    if status == "ready":
        lines.append("- 结论：可以生成；依赖已齐，只差落笔。")
    elif status == "locked":
        lines.append("- 结论：暂不能生成；先把缺失的上游补齐。")
    elif status == "stale":
        lines.append("- 结论：可以重算；旧版会自动归档。")
    else:
        lines.append("- 结论：当前已是最新；仍可再升一版。")
    quick: list[str] = []
    if status in ("ready", "stale", "fresh"):
        quick.append(f"把 {meta['id']} 重新生成")
    quick += ["现在最该做什么？", "哪些待重算？"]
    return {
        "reply": "\n".join(lines),
        "quick_replies": quick[:4],
        "tools": [_tool_entry("explain_readiness", f"{meta['id']} · {_STATUS_LABEL.get(status, status)}")],
        "actions": [],
        "run_id": None,
        "engine": "deterministic",
    }


_STATUS_LABEL = {"fresh": "最新", "stale": "待重算", "ready": "可生成", "locked": "待上游"}


def _reply_templates(store, raw: dict[str, Any]) -> dict[str, Any]:
    settings = services.normalize_settings(None, raw.get("settings") or {})
    lines = ["**可用的项目模板与档位**"]
    for template in registry.PROJECT_TEMPLATES:
        data = template.get("data") or {}
        budget = _fmt_value("budget", data.get("budget", 0))
        lines.append(
            f"- 模板 {template.get('id')} · {data.get('name', '')}：{data.get('project_type', '')} / "
            f"{services.option_label('course_profile', data.get('course_profile', ''))}，预算 {budget}，{data.get('planned_weeks', '?')} 周。"
        )
    lines.append("- 三档篇幅：精简 3200 tokens · 标准 5000 tokens · 详细 6800 tokens（可自定义 1800–7200）。")
    lines.append(
        f"- 当前项目：{services.option_label('detail_level', settings.get('detail_level', 'standard'))} · "
        f"{settings.get('token_budget')} tokens。"
    )
    return {
        "reply": "\n".join(lines),
        "quick_replies": ["默认档位改成精简", "现在最该做什么？"],
        "tools": [_tool_entry("list_templates", f"2 个模板 · 当前 {settings.get('detail_level')} / {settings.get('token_budget')}")],
        "actions": [],
        "run_id": None,
        "engine": "deterministic",
    }


# ---------------------------------------------------------------------------
# 改动解析：档案字段 / 偏好 / 假设推演
# ---------------------------------------------------------------------------
def _build_change_spec(store, raw: dict[str, Any], norm: str) -> dict[str, Any]:
    """解析改动，返回 {ok, patch, settings_patch, preview, title, summary, note, impacted, impacted_labels, error, unchanged, settings_changed}。"""
    raw_data = raw.get("data") or {}
    settings_before = services.normalize_settings(None, raw.get("settings") or {})
    settings_patch = _parse_settings(norm)
    fields_patch, parse_error = _parse_fields(norm)
    if parse_error:
        return {"ok": False, "error": parse_error}
    if not fields_patch and not settings_patch:
        return {"ok": False, "error": ""}
    patch = _apply_list_ops(raw_data, fields_patch) if fields_patch else {}

    # 档案字段校验（与实际保存同源）
    cleaned: dict[str, Any] = {}
    if patch:
        try:
            cleaned = services.validate_data(patch, existing=raw_data)
        except errors.ApiError as exc:
            return {"ok": False, "error": exc.message, "validation": True}
    changed_fields = [field for field in cleaned if raw_data.get(field) != cleaned[field]]
    if patch and not changed_fields:
        # 列表 add 重复项等导致无变化
        if not settings_patch:
            return {"ok": False, "error": "当前已是该值，无需修改。", "unchanged": True}

    settings_after = settings_before
    settings_changed = False
    if settings_patch:
        try:
            settings_after = services.normalize_settings(settings_patch, settings_before)
        except errors.ApiError as exc:
            return {"ok": False, "error": exc.message, "validation": True}
        settings_changed = services.settings_sig(settings_after) != services.settings_sig(settings_before)
        if not settings_changed and not changed_fields:
            return {"ok": False, "error": "当前已是该设置，无需修改。", "unchanged": True}

    # 合并后的完整数据（预览/推演/影响面）
    merged = dict(raw_data)
    merged.update(cleaned)
    preview: list[dict[str, Any]] = []
    for field in changed_fields:
        preview.append(
            {
                "field": field,
                "label": _field_label(field),
                "before": _short(_fmt_value(field, raw_data.get(field, "")), 80),
                "after": _short(_fmt_value(field, cleaned.get(field, "")), 80),
                "scope": "project",
            }
        )
    if settings_changed:
        level_labels = {"concise": "精简", "standard": "标准", "detailed": "详细"}
        if settings_before.get("detail_level") != settings_after.get("detail_level"):
            preview.append(
                {
                    "field": "detail_level",
                    "label": "默认档位",
                    "before": level_labels.get(settings_before.get("detail_level"), str(settings_before.get("detail_level"))),
                    "after": level_labels.get(settings_after.get("detail_level"), str(settings_after.get("detail_level"))),
                    "scope": "settings",
                }
            )
        if settings_before.get("token_budget") != settings_after.get("token_budget"):
            preview.append(
                {
                    "field": "token_budget",
                    "label": "篇幅预算",
                    "before": f"{settings_before.get('token_budget')} tokens",
                    "after": f"{settings_after.get('token_budget')} tokens",
                    "scope": "settings",
                }
            )
        # 其余设置（如 include_examples）不在此暴露；如被改动仅以设置变更计数

    if changed_fields:
        impacted = [item["agent_key"] for item in services.build_impact(changed_fields)]
    else:
        impacted = list(registry.AGENT_ORDER)
    impacted_labels = [agent_tools.agent_label(key) for key in impacted]

    # 标题 / 摘要 / 变更单备注
    notes: list[str] = []
    for item in preview:
        notes.append(f"{item['label']} {item['before']} → {item['after']}" if item["before"] != item["after"] else f"{item['label']} 已调整")
    if not notes:
        for field in changed_fields:
            notes.append(f"{_field_label(field)} 已调整")
    note = _masked("；".join(notes), 200)

    if len(preview) == 1:
        item = preview[0]
        title = f"调整{item['label']}：{item['before']} → {item['after']}"
    elif preview:
        title = f"调整{'项目档案' if changed_fields else '生成偏好'}（{len(preview)} 项）"
    else:
        title = "调整生成偏好"

    if changed_fields:
        summary = f"保存后将生成变更单，受影响 {len(impacted)} 道工序标记为待重算。"
    else:
        summary = f"不改档案、不建变更单；保存后全部 {len(impacted)} 道工序将待重算。"
    return {
        "ok": True,
        "patch": cleaned,
        "settings_patch": {key: settings_after[key] for key in ("detail_level", "token_budget") if settings_patch.get(key) is not None},
        "preview": preview,
        "title": title,
        "summary": summary,
        "note": note,
        "impacted": impacted,
        "impacted_labels": impacted_labels,
        "changed_fields": changed_fields,
        "settings_changed": settings_changed,
        "settings_before": settings_before,
        "settings_after": settings_after,
        "merged": merged,
        "note_after_change": (
            "保存后生成新变更单；非复盘项重算后，A12/A13 在闭环时一并重算。"
            if changed_fields
            else "保存后不改档案、不建变更单；全部工序将待重算。"
        ),
    }


def _command_for_patch(patch: dict[str, Any], settings_patch: dict[str, Any], raw_data: dict[str, Any]) -> str:
    """把 patch 转成一句可被确定性解析的指令（供假设推演的 quick_replies）。"""
    parts: list[str] = []
    for field, value in patch.items():
        if field == "budget":
            parts.append(f"把预算改成 {int(value)}")
        elif field == "actual_cost":
            parts.append(f"把实际成本改成 {int(value)}")
        elif field == "planned_weeks":
            parts.append(f"把计划工期改成 {int(value)} 周")
        elif field == "elapsed_weeks":
            parts.append(f"把当前周改成 {int(value)} 周")
        elif field == "percent_complete":
            parts.append(f"把完成度改成 {int(value)}%")
        elif field == "team_size":
            parts.append(f"把团队人数改成 {int(value)} 人")
        elif field == "name":
            parts.append(f"把项目名称改成 {value}")
        elif field == "description":
            parts.append(f"把项目背景改成 {value}")
        elif field == "target_users":
            parts.append(f"把目标用户改成 {value}")
        elif field == "scope":
            parts.append(f"把范围改成 {value}")
        elif field == "entities":
            parts.append(f"把实体改成 {value}")
        elif field == "frontend_stack":
            parts.append(f"把前端改成 {services.option_label('frontend_stack', value)}")
        elif field == "backend_stack":
            parts.append(f"把后端改成 {services.option_label('backend_stack', value)}")
        elif field == "database":
            parts.append(f"把数据库改成 {services.option_label('database', value)}")
    if settings_patch.get("detail_level"):
        level = {"concise": "精简", "standard": "标准", "detailed": "详细"}.get(settings_patch["detail_level"], settings_patch["detail_level"])
        parts.append(f"默认档位改成{level}")
    if settings_patch.get("token_budget"):
        parts.append(f"篇幅预算改成 {settings_patch['token_budget']} tokens")
    return "；".join(parts) if len(parts) > 1 else (parts[0] if parts else "现在最该做什么？")


def _reply_change_draft(store, raw: dict[str, Any], norm: str) -> dict[str, Any]:
    spec = _build_change_spec(store, raw, norm)
    if not spec.get("ok"):
        error = spec.get("error") or "没听懂要改哪个字段；可以说“把预算改成 6800”“默认档位改成精简”。"
        return _fallback_reply(error, tool_key="propose_patch", ok=False)
    data = raw.get("data") or {}
    payload = {
        "patch": spec["patch"],
        "settings_patch": spec["settings_patch"],
        "note": spec["note"],
        "preview": spec["preview"],
        "impacted": spec["impacted"],
        "impacted_labels": spec["impacted_labels"],
        "settings_before": spec["settings_before"],
        "settings_after": spec["settings_after"],
        "note_after_change": spec["note_after_change"],
        "base_metadata_version": raw.get("metadata_version"),
    }
    changed = spec["changed_fields"]
    lines = [f"**已起草改动：{spec['title']}**"]
    for item in spec["preview"]:
        scope = "（偏好）" if item["scope"] == "settings" else ""
        lines.append(f"- {item['label']}{scope}：{item['before']} → {item['after']}")
    lines.append(f"- 影响工序：{len(spec['impacted'])} 道（{'、'.join(spec['impacted_labels'][:5])}{'…' if len(spec['impacted']) > 5 else ''}）")
    if changed:
        lines.append(f"- 保存后：生成变更单，{len(spec['impacted'])} 道工序标记为待重算；不会自动重算。")
    else:
        lines.append(f"- 保存后：只更新生成偏好，不建变更单；全部 {len(spec['impacted'])} 道工序待重算。")
    lines.append("这是草案，尚未保存；请点下方卡片确认或取消。")
    return {
        "reply": "\n".join(lines),
        "quick_replies": [],
        "tools": [_tool_entry("propose_patch", f"草案：{spec['title']}", auto=False)],
        "actions": [
            {
                "tool": "propose_patch",
                "title": spec["title"],
                "summary": spec["summary"],
                "payload": payload,
            }
        ],
        "run_id": None,
        "engine": "deterministic",
    }


def _reply_hypothetical(store, raw: dict[str, Any], norm: str) -> dict[str, Any]:
    """假设推演：不建动作、不落库；基于合并后的数据算影响面与 EVM 前后对比。"""
    spec = _build_change_spec(store, raw, norm)
    if not spec.get("ok"):
        error = spec.get("error") or "没听懂要假设改什么；可以说“如果预算改成 6800 会怎样？”"
        return _fallback_reply(error, tool_key="get_evm_brief", ok=False)
    data = raw.get("data") or {}
    detail = presenter.project_detail(store, raw["id"])
    states = _agent_states(detail)
    before_evm = detail.get("evm") or {}
    after_evm = evm_engine.compute_evm(spec["merged"])
    impacted = spec["impacted"]
    affected_generated = [key for key in impacted if states.get(key, {}).get("status") in ("fresh", "stale")]
    lines = [f"**如果{spec['title'].replace('调整', '', 1)}（假设，不会改动档案，也不会生成变更单）**"]
    for item in spec["preview"]:
        scope = "（偏好）" if item["scope"] == "settings" else ""
        lines.append(f"- {item['label']}{scope}：{item['before']} → {item['after']}")
    lines.append(
        f"- 影响工序：{len(impacted)} 道；其中 {len(affected_generated)} 道已有版本会变成待重算，"
        f"{len(impacted) - len(affected_generated)} 道尚未生成/待上游。"
    )
    if before_evm.get("valid") and after_evm.get("valid"):
        lines.append(
            f"- EVM 对比：SPI {before_evm.get('spi')} → {after_evm.get('spi')}，CPI {before_evm.get('cpi')} → {after_evm.get('cpi')}；"
            f"EAC {_fmt_value('budget', before_evm.get('eac', 0))} → {_fmt_value('budget', after_evm.get('eac', 0))}，"
            f"VAC {_fmt_value('budget', before_evm.get('vac', 0))} → {_fmt_value('budget', after_evm.get('vac', 0))}。"
        )
        lines.append(f"- 健康结论：{before_evm.get('health_label', '')} → {after_evm.get('health_label', '')}。")
    else:
        lines.append("- EVM：改动后数据不足，暂无法给出 SPI/CPI 对比。")
    command = _command_for_patch(spec["patch"], spec["settings_patch"], data)
    lines.append(f"如果确认要改，可以说“{command}”；那会先起草待确认动作，确认后才保存并生成变更单。")
    tool_summary = f"假设：{spec['title']} · 影响 {len(impacted)} 道"
    return {
        "reply": "\n".join(lines),
        "quick_replies": [command, "现在最该做什么？"],
        "tools": [_tool_entry("get_evm_brief", _evm_facts(before_evm)[:100]), _tool_entry("get_project_progress", tool_summary)],
        "actions": [],
        "run_id": None,
        "engine": "deterministic",
    }


# ---------------------------------------------------------------------------
# 动作草案：单工序 / 采纳建议 / 反馈
# ---------------------------------------------------------------------------
def _reply_generate_draft(store, raw: dict[str, Any], key: str) -> dict[str, Any]:
    meta = _agent_meta(key)
    data = _progress_data(store, raw)
    agent = data["states"].get(key) or {}
    status = agent.get("status")
    missing = agent.get("missing_deps") or []
    if missing or status == "locked":
        labels = "、".join(agent_tools.agent_label(dep) for dep in missing) or "上游依赖"
        return {
            "reply": f"{meta['label']} 目前还不能生成：缺上游 {labels}。先把它们生成出来，再回来重算这一道。",
            "quick_replies": ["现在最该做什么？", "哪些待重算？"],
            "tools": [_tool_entry("explain_readiness", f"{meta['id']} · 缺 {len(missing)} 项上游")],
            "actions": [],
            "run_id": None,
            "engine": "deterministic",
        }
    prompt = agent.get("prompt") or {}
    current_version = int(prompt.get("version") or 0)
    target_version = current_version + 1 if current_version else 1
    current_tokens = prompt.get("tokens")
    current_quality = prompt.get("quality") or {}
    payload = {
        "agent_key": key,
        "agent_id": meta["id"],
        "agent_name": meta["name"],
        "current_version": current_version,
        "target_version": target_version,
        "current_tokens": current_tokens,
        "current_quality": current_quality.get("score") if isinstance(current_quality, dict) else None,
        "blocked": False,
        "missing_deps": [],
        "blocked_reason": None,
        "note": "旧版自动归档；若当前有未闭环变更，生成后会按依赖关系推进闭环。",
        "base_metadata_version": raw.get("metadata_version"),
    }
    if current_version:
        title = f"重新生成 {meta['id']} {meta['name']}（v{current_version} → v{target_version}）"
    else:
        title = f"生成 {meta['id']} {meta['name']}（v{target_version}）"
    summary = "旧版自动归档；若当前有未闭环变更，生成后会推进闭环。"
    freshness = "当前已是最新，确认后会再升一版" if status == "fresh" else ("当前待重算，确认后重算" if status == "stale" else "当前可生成")
    lines = [
        f"**已起草单工序重算：{meta['label']}**",
        f"- 版本：v{current_version or '—'} → v{target_version}；{freshness}。",
        f"- 当前体积：{current_tokens if current_tokens is not None else '—'} tokens；质检：{payload['current_quality'] if payload['current_quality'] is not None else '—'}。",
        "这是草案，尚未生成；请点下方卡片确认或取消。",
    ]
    return {
        "reply": "\n".join(lines),
        "quick_replies": [],
        "tools": [_tool_entry("propose_generate_agent", f"草案：{title}", auto=False)],
        "actions": [{"tool": "propose_generate_agent", "title": title, "summary": summary, "payload": payload}],
        "run_id": None,
        "engine": "deterministic",
    }


def _reply_apply_draft(store, raw: dict[str, Any], norm: str) -> dict[str, Any]:
    items = masking.mask_any(store.list_feedback(raw["id"]))
    settings_before = services.normalize_settings(None, raw.get("settings") or {})
    summary_obj = services.build_feedback_summary(items, settings_before)
    suggestions = list(summary_obj.get("suggestions") or [])
    if not suggestions:
        return _fallback_reply("目前没有待应用的模板建议；先写几条反馈，规则引擎会生成建议。", tool_key="propose_apply_suggestions", ok=False)
    selected = suggestions
    # 支持“只采纳第 1 条”“采纳 S-CONCISE”“精简那条”
    wanted_ids: set[str] = set()
    for index, suggestion in enumerate(suggestions, start=1):
        if re.search(rf"第\s*{index}\s*条", norm):
            wanted_ids.add(suggestion["id"])
    for suggestion in suggestions:
        if suggestion["id"].lower() in norm.lower():
            wanted_ids.add(suggestion["id"])
    if wanted_ids:
        selected = [s for s in suggestions if s["id"] in wanted_ids]
    elif "精简" in norm and any(s["id"] == "S-CONCISE" for s in suggestions):
        selected = [s for s in suggestions if s["id"] == "S-CONCISE"]
    settings_after = services.apply_suggestion_patches(selected, settings_before)
    try:
        settings_after = services.normalize_settings(settings_after, settings_before)
    except errors.ApiError as exc:
        return _fallback_reply(f"建议与当前偏好冲突：{exc.message}", tool_key="propose_apply_suggestions", ok=False)
    titles = [s.get("title", "") for s in selected]
    payload = {
        "suggestion_ids": [s["id"] for s in selected],
        "titles": titles,
        "settings_before": settings_before,
        "settings_after": settings_after,
        "note": "采纳后写入偏好并按顺序重算全链路；每道工序升一版，旧版自动归档。",
        "base_metadata_version": raw.get("metadata_version"),
    }
    title = f"采纳 {len(selected)} 条模板优化建议"
    lines = [f"**已起草采纳建议：{len(selected)} 条**"]
    for index, item in enumerate(selected, start=1):
        lines.append(f"{index}. {item.get('title', '')}")
    if settings_before.get("detail_level") != settings_after.get("detail_level"):
        levels = {"concise": "精简", "standard": "标准", "detailed": "详细"}
        lines.append(f"- 默认档位：{levels.get(settings_before.get('detail_level'), '')} → {levels.get(settings_after.get('detail_level'), '')}")
    if settings_before.get("token_budget") != settings_after.get("token_budget"):
        lines.append(f"- 篇幅预算：{settings_before.get('token_budget')} → {settings_after.get('token_budget')} tokens")
    extra_added = [item for item in (settings_after.get("extra_checks") or []) if item not in (settings_before.get("extra_checks") or [])]
    if extra_added:
        lines.append(f"- 追加检查：{len(extra_added)} 条（写入偏好后对所有工序生效）")
    lines.append("这是草案，尚未写入偏好；确认后会重算全链路。请点下方卡片确认或取消。")
    return {
        "reply": "\n".join(lines),
        "quick_replies": [],
        "tools": [_tool_entry("propose_apply_suggestions", f"草案：{title}", auto=False)],
        "actions": [
            {
                "tool": "propose_apply_suggestions",
                "title": title,
                "summary": "写入偏好并重算全链路；每道工序升一版，旧版自动归档。",
                "payload": payload,
            }
        ],
        "run_id": None,
        "engine": "deterministic",
    }


_TAG_WORDS: list[tuple[str, str]] = [
    ("太长", "too_long"),
    ("冗长", "too_long"),
    ("啰嗦", "too_long"),
    ("太短", "too_short"),
    ("细节不足", "too_short"),
    ("缺细节", "missing_detail"),
    ("缺关键", "missing_detail"),
    ("关键细节", "missing_detail"),
    ("技术栈", "off_stack"),
    ("不适配", "off_stack"),
    ("评分", "missing_rubric"),
    ("评分点", "missing_rubric"),
    ("格式", "unclear_output"),
    ("输出乱", "unclear_output"),
    ("约束", "weak_constraints"),
    ("验收", "weak_constraints"),
    ("图", "diagram_error"),
    ("语法", "diagram_error"),
    ("太泛", "generic"),
    ("不贴合", "generic"),
]
_OUTCOME_WORDS: list[tuple[str, str]] = [
    ("部分可用", "partial"),
    ("部分", "partial"),
    ("需要修改", "partial"),
    ("效果不佳", "failed"),
    ("不好用", "failed"),
    ("需要重做", "failed"),
    ("重做", "failed"),
    ("无效", "failed"),
    ("失败", "failed"),
    ("有效", "success"),
    ("可直接用", "success"),
    ("很好用", "success"),
]
_OUTCOME_LABEL = {item["value"]: item.get("short", item["label"]) for item in registry.FEEDBACK_OUTCOMES}
_TAG_LABEL = {item["value"]: item["label"] for item in registry.FEEDBACK_TAGS}


def _reply_feedback_draft(store, raw: dict[str, Any], norm: str) -> dict[str, Any]:
    key = _resolve_agent(norm)
    meta = _agent_meta(key) if key else None
    rating_match = re.search(r"(?:评分\s*)?([1-5])\s*(?:分|/\s*5)", norm) or re.search(r"([1-5])\s*分", norm)
    rating = int(rating_match.group(1)) if rating_match else None
    if not key or rating is None:
        missing = []
        if not key:
            missing.append("哪道工序（如 A07 / 后端开发 Agent）")
        if rating is None:
            missing.append("1–5 的评分")
        return _fallback_reply(
            "要代拟反馈，还需要：" + "、".join(missing) + "。例：“记录反馈：A07 很好用，5 分，有效”。",
            tool_key="propose_feedback",
            ok=False,
        )
    outcome: str | None = None
    for word, value in _OUTCOME_WORDS:
        if word in norm:
            outcome = value
            break
    if outcome is None:
        outcome = "success" if rating >= 4 else ("partial" if rating == 3 else "failed")
    tags: list[str] = []
    for word, value in _TAG_WORDS:
        if word in norm and value not in tags:
            tags.append(value)
    # 移除“评分/有效”等误命中：有效/很好用/部分 等词不应触发标签；上面词表里“图”易误伤“意图”，做一次清理
    if "意图" in norm and "diagram_error" in tags:
        tags = [tag for tag in tags if tag != "diagram_error"]
    if "评分" in norm and "missing_rubric" in tags and not re.search(r"评分点|课程|作业|rubric", norm):
        tags = [tag for tag in tags if tag != "missing_rubric"]

    # 评论：去掉 agent/评分/结果/标签后的剩余文本
    comment_src = re.sub(r"^(?:请|帮我)?(?:记录|记一条|记个|写一条|写个|代拟)?反馈\s*[:：]?\s*", "", norm)
    segments = re.split(r"[，,；;。\n]+", comment_src)
    kept: list[str] = []
    for segment in segments:
        seg = segment.strip()
        if not seg:
            continue
        if re.fullmatch(r"(?:请|帮我)?(?:记一条|记录|写|代拟)?\s*(?:反馈)?\s*", seg):
            continue
        if re.fullmatch(r"(?:关于|针对|给)?\s*(?:A0?\d{1,2}|" + "|".join(re.escape(agent["name"]) for agent in registry.AGENTS.values()) + r")\s*(?:的)?\s*(?:反馈)?", seg, re.I):
            continue
        if re.fullmatch(r"(?:评分\s*)?[1-5]\s*(?:分|/\s*5)", seg) or re.fullmatch(r"(?:效果)?(?:有效|部分可用|部分|效果不佳|不好用|无效|失败)", seg):
            continue
        stripped = re.sub(r"a0?\d{1,2}\s*", "", seg, flags=re.I)
        stripped = re.sub(r"(?:给|打)\s*[1-5]\s*分", "", stripped)
        stripped = re.sub(r"(?:评分\s*)?[1-5]\s*分", "", stripped)
        stripped = re.sub(r"(?:效果|结果)?(?:有效|部分可用|效果不佳|不好用|无效|失败)", "", stripped)
        stripped = re.sub(r"^(?:这个|它|这条|该)?(?:提示词)?(?:的)?(?:反馈|评价)?[是为：:\s]+", "", stripped)
        stripped = stripped.strip(" ，,；;。：:")
        if stripped and stripped in {word for word, _ in _TAG_WORDS}:
            continue
        if stripped:
            kept.append(stripped)
    if not kept:
        # 评语可能只有“太长/结构清楚”这类词：保留非标签的短评
        for word, _ in _TAG_WORDS:
            if word in norm:
                break
        if "结构" in norm:
            kept.append("结构清楚")
        elif "清楚" in norm:
            kept.append("表达清楚")
    comment = _masked("；".join(kept), MAX_COMMENT)
    current_prompt = store.get_current_prompt(raw["id"], key)
    prompt_version = int(current_prompt["version"]) if current_prompt else None
    payload = {
        "agent_key": key,
        "agent_id": meta["id"],
        "agent_name": meta["name"],
        "rating": rating,
        "outcome": outcome,
        "issue_tags": tags,
        "comment": comment,
        "prompt_version": prompt_version,
    }
    title = f"记录 {meta['id']} {meta['name']} 的使用反馈（{rating} 分）"
    lines = [
        f"**已代拟一条使用反馈：{meta['id']} {meta['name']}**",
        f"- 评分：{rating} / 5；使用结果：{_OUTCOME_LABEL.get(outcome, outcome)}。",
        f"- 问题标签：{'、'.join(_TAG_LABEL.get(tag, tag) for tag in tags) if tags else '无'}。",
        f"- 评论：{comment if comment else '（未填写）'}；记录版本：v{prompt_version if prompt_version else '—'}。",
        "这是草案，尚未入库；确认后 A13 反馈迭代会标记待重算。请点下方卡片确认或取消。",
    ]
    return {
        "reply": "\n".join(lines),
        "quick_replies": [],
        "tools": [_tool_entry("propose_feedback", f"草案：{meta['id']} · {rating} 分", auto=False)],
        "actions": [
            {
                "tool": "propose_feedback",
                "title": title,
                "summary": "评论脱敏后入库；A13 反馈迭代将待重算。",
                "payload": payload,
            }
        ],
        "run_id": None,
        "engine": "deterministic",
    }


# ---------------------------------------------------------------------------
# 自动执行：重算 / 全量 / 回复文案
# ---------------------------------------------------------------------------
def _run_result_reply(result: dict[str, Any], *, mode: str) -> dict[str, Any]:
    generated = result.get("generated") or []
    skipped = result.get("skipped") or []
    failed = result.get("failed") or []
    change = result.get("change")
    remaining = result.get("remaining") or []
    run_id = result.get("run_id")
    nothing = bool(result.get("nothing_to_do"))
    if nothing:
        reply = (
            "当前没有待重算的工序，已生成 0 条；本次只留下一条空运行记录"
            f"（{run_id}），13 条提示词保持最新。可直接体检、写反馈或导出。"
        )
        tool = _tool_entry("run_generation", f"无待办 · run {run_id}")
        return {
            "reply": reply,
            "quick_replies": ["现在最该做什么？", "挣值怎么样？"],
            "tools": [tool],
            "actions": [],
            "run_id": run_id,
            "engine": "deterministic",
        }
    lines = [f"**{'全量重算' if mode == 'all' else '重算待办'}完成：生成 {len(generated)} · 跳过 {len(skipped)} · 失败 {len(failed)}**"]
    if generated:
        versions = []
        for item in generated[:4]:
            label = item.get("id") or item.get("agent_key") or ""
            versions.append(f"{label} v{item.get('version', '?')}" if item.get("version") else str(label))
        lines.append("- 已生成：" + "、".join(versions) + ("…" if len(generated) > 4 else ""))
    if skipped:
        reasons = sorted({str(item.get("reason") or "跳过") for item in skipped})
        lines.append(f"- 跳过 {len(skipped)} 条：" + "；".join(reasons[:3]) + ("…" if len(reasons) > 3 else ""))
    if failed:
        lines.append("- 失败：" + "；".join(_short(item.get("message") or item.get("reason") or "执行失败", 60) for item in failed[:3]))
    if change:
        state = "已闭环" if change.get("status") == "resolved" else "仍未闭环"
        lines.append(
            f"- 变更 {change.get('id')}：{state}"
            + (f"（仍待 {len(remaining)} 道：{'、'.join(agent_tools.agent_label(key) for key in remaining[:5])}）" if remaining else "，全部受影响工序已收口")
        )
    lines.append(f"- 运行记录：{run_id}")
    summary = f"生成 {len(generated)} · 跳过 {len(skipped)} · 失败 {len(failed)} · run {run_id}"
    quick = ["重算受影响提示词", "现在最该做什么？"] if remaining else ["现在最该做什么？", "挣值怎么样？"]
    return {
        "reply": "\n".join(lines),
        "quick_replies": quick,
        "tools": [_tool_entry("run_generation", summary)],
        "actions": [],
        "run_id": run_id,
        "engine": "deterministic",
    }


def _reply_run(store, raw: dict[str, Any], mode: str, orch) -> dict[str, Any]:
    if mode == "all":
        result = orch.generate_all(raw["id"], {"trigger": "assistant"})
        return _run_result_reply(result, mode="all")
    result = orch.recalculate(raw["id"], {"trigger": "assistant"})
    return _run_result_reply(result, mode="recalculate")


# ---------------------------------------------------------------------------
# 确定性路由
# ---------------------------------------------------------------------------
_HELP_WORDS = ("你好", "您好", "hi", "hello", "嗨", "在吗", "你能做什么", "你会什么", "怎么用", "帮助", "能帮我什么", "介绍一下")
_HYPO_WORDS = ("如果", "假如", "假设", "要是", "若把", "如果预算", "如果完成度")


def _fallback_reply(message: str, *, tool_key: str | None = None, ok: bool = True) -> dict[str, Any]:
    tools = [_tool_entry(tool_key, message, ok=ok)] if tool_key else []
    return {
        "reply": message,
        "quick_replies": ["现在最该做什么？", "如果预算改成 6800 会怎样？", "把预算改成 6800", "重算受影响提示词"],
        "tools": tools,
        "actions": [],
        "run_id": None,
        "engine": "deterministic",
    }


def _help_reply() -> dict[str, Any]:
    reply = (
        "我是工坊 Agent（小工）。我可以：\n"
        "- 读项目事实：进度、待重算/受阻工序、挣值体检、模板与档位；\n"
        "- 做假设推演：如“如果预算改成 6800 会怎样？”，会给出影响面与 EVM 对比，但不会改档案；\n"
        "- 起草待确认动作：改档案、重生成某道工序、采纳模板建议、记录反馈——都要你点卡片确认才执行；\n"
        "- 自动执行低风险重算：“重算受影响提示词”“全部重新生成”。\n"
        "低风险自动执行 · 中风险先确认 · 敏感原文不出本机。"
    )
    return {
        "reply": reply,
        "quick_replies": ["现在最该做什么？", "如果预算改成 6800 会怎样？", "把预算改成 6800", "重算受影响提示词"],
        "tools": [],
        "actions": [],
        "run_id": None,
        "engine": "deterministic",
    }


def _deterministic_plan(store, raw: dict[str, Any], norm: str, orch) -> dict[str, Any] | None:
    """按意图优先级返回计划；完全无法识别返回 None（交给 LLM 兜底/帮助）。"""
    text = norm.strip()
    if not text:
        return _help_reply()
    lowered = text.lower()

    # 1) 帮助 / 问候
    if len(text) <= 12 and any(word in lowered for word in _HELP_WORDS):
        return _help_reply()
    if any(word in text for word in ("你能做什么", "你会什么", "怎么用", "能帮我什么", "帮助")):
        return _help_reply()

    # 2) 反馈草案（“记录反馈…”“反馈 A04…”）
    if re.search(r"(记录|记一条|记个|写一条|写个|代拟|提交)?\s*反馈", text) and (
        _resolve_agent(text) or re.search(r"[1-5]\s*分", text)
    ):
        return _reply_feedback_draft(store, raw, text)

    # 3) 采纳建议
    if ("采纳" in text and "建议" in text) or ("应用" in text and "建议" in text) or re.search(r"把\s*\d+\s*条建议", text):
        return _reply_apply_draft(store, raw, text)

    # 4) 全量重算 / 重算待办（放在单工序之前，避免“全部重新生成”被识别成某道工序）
    if re.search(r"全部(重新)?生成|全量(重算|重新生成|刷新)|所有(提示词|工序).*(重新|刷新|重算|生成)|全部(重新)?刷新|把全部.*(重算|生成|刷新)", text):
        return _reply_run(store, raw, "all", orch)
    if re.search(r"重算(受影响|待办|一下|所有|全部)|把待办.*(重算|刷新)|刷新待办|重算提示词|重算受影响提示词", text):
        return _reply_run(store, raw, "recalculate", orch)
    if text in ("重算", "重算一下", "刷新一下"):
        return _reply_run(store, raw, "recalculate", orch)

    # 5) 单工序重算草案
    agent_key = _resolve_agent(text)
    if re.search(r"重新生成|重生成|再生成|重算|生成", text) and agent_key and not re.search(r"为什么|为何|能生成|可以生成|还能|怎么|如何", text):
        if not re.search(r"全部|全量|所有", text):
            return _reply_generate_draft(store, raw, agent_key)

    # 6) 假设推演（必须早于普通改档案）
    has_hypo = any(word in text for word in _HYPO_WORDS) or ("会怎样" in text) or ("会怎么样" in text) or ("会如何" in text)
    if has_hypo:
        # 假设 + 改动意图（字段/偏好）
        probe = _parse_fields(text)[0] or _parse_settings(text)
        if probe:
            return _reply_hypothetical(store, raw, text)

    # 7) 就绪判断
    if agent_key and re.search(r"为什么|为何|还不能|不能生成|能生成|可以生成|能生成了吗|就绪|卡住|卡在|缺什么|缺哪|依赖", text):
        return _reply_readiness(store, raw, agent_key)

    # 8) 改档案 / 改偏好草案（有明确修改意图/字段）
    fields_probe, _ = _parse_fields(text)
    settings_probe = _parse_settings(text)
    if fields_probe or settings_probe:
        if re.search(r"改|调|换|设|变|加|增|补|去|删|移|提到|提高|增加|更新", text) or re.search(r"默认档位|档位|篇幅预算|token", text, re.I):
            return _reply_change_draft(store, raw, text)

    # 9) 进度 / 下一步
    if re.search(r"最该做什么|下一步|接下来|进度怎么样|进度如何|还差什么|还缺什么|现在.*(该|做|干)|项目状态|概况|总览", text):
        return _reply_progress(store, raw)

    # 10) 待重算 / 受阻
    if re.search(r"待重算|哪些.*重算|哪些.*待办|待办|受阻|卡住|阻塞|为什么卡|待上游|锁定", text):
        return _reply_stale(store, raw)

    # 11) EVM
    if re.search(r"挣值|SPI|CPI|SV|CV|EAC|VAC|TCPI|预警|成本超支|进度滞后|体检", text, re.I):
        return _reply_evm(store, raw)

    # 12) 模板 / 档位
    if re.search(r"模板|三档|档位|篇幅预算|有哪些项目", text):
        return _reply_templates(store, raw)

    # 13) 只读：变更 / 反馈
    if re.search(r"变更|CHG|闭环", text):
        data = _progress_data(store, raw)
        detail = data["detail"]
        changes = detail.get("changes") or {}
        latest = changes.get("latest")
        open_change = changes.get("open")
        lines = [f"**变更记录：共 {changes.get('count', 0)} 条**"]
        if open_change:
            lines.append(
                f"- 未闭环：{open_change.get('id')}「{_short(open_change.get('summary', ''), 30)}」，仍待 {len(open_change.get('remaining') or [])} 道工序。"
            )
        if latest:
            state = "已闭环" if latest.get("status") == "resolved" else "未闭环"
            lines.append(f"- 最近：{latest.get('id')}「{_short(latest.get('summary', ''), 30)}」· {state} · {len(latest.get('resolved_agents') or [])}/{latest.get('total', 0)} 道已重算。")
        if not latest:
            lines.append("- 暂无变更单；改档案字段并保存后会自动生成。")
        lines.append("想看每一步的字段差异，可到「变更感知」查看，或使用运行记录里的触发信息。")
        return {
            "reply": "\n".join(lines),
            "quick_replies": ["重算受影响提示词", "现在最该做什么？"] if open_change else ["现在最该做什么？", "挣值怎么样？"],
            "tools": [_tool_entry("get_project_progress", f"变更 {changes.get('count', 0)} 条 · 未闭环 {1 if open_change else 0}")],
            "actions": [],
            "run_id": None,
            "engine": "deterministic",
        }
    if "反馈" in text or "建议" in text:
        detail = presenter.project_detail(store, raw["id"])
        fb = detail.get("feedback") or {}
        lines = [
            f"**反馈与建议**",
            f"- 已收集 {fb.get('count', 0)} 条反馈，平均 {fb.get('avg_rating', 0)} 分；待应用建议 {len((fb.get('summary') or {}).get('suggestions') or [])} 条。",
        ]
        suggestions = (fb.get("summary") or {}).get("suggestions") or []
        for item in suggestions[:4]:
            lines.append(f"- {item.get('title', '')}（{_short(item.get('reason', ''), 40)}）")
        if not suggestions:
            lines.append("- 暂无待应用建议；写几条反馈后规则引擎会给出建议。")
        return {
            "reply": "\n".join(lines),
            "quick_replies": ["采纳模板建议", "现在最该做什么？"],
            "tools": [_tool_entry("get_project_progress", f"反馈 {fb.get('count', 0)} 条 · 建议 {len(suggestions)} 条")],
            "actions": [],
            "run_id": None,
            "engine": "deterministic",
        }

    return None


def _llm_general_answer(raw: dict[str, Any], content: str) -> dict[str, Any] | None:
    """可选 LLM 兜底：仅自由问答；所有动作仍走确定性工具。失败返回 None。"""
    cfg = ai_module.config()
    if not cfg.get("enabled"):
        return None
    try:
        safe_data, report = masking.mask_project(raw.get("data") or {})
        settings = services.normalize_settings(None, raw.get("settings") or {})
        facts = {
            "项目": safe_data.get("name", ""),
            "类型": safe_data.get("project_type", ""),
            "预算": safe_data.get("budget", 0),
            "实际成本": safe_data.get("actual_cost", 0),
            "计划周数": safe_data.get("planned_weeks", 0),
            "当前周": safe_data.get("elapsed_weeks", 0),
            "完成度": safe_data.get("percent_complete", 0),
            "范围": safe_data.get("scope", ""),
            "实体": safe_data.get("entities", ""),
            "设置": {key: settings.get(key) for key in ("detail_level", "token_budget")},
            "脱敏条数": report.get("count", 0),
            "说明": "13 道工序由 A01-A13 组成，按阶段串行；未闭环变更与待重算由服务端计算，不要编造数字。",
        }
        system = (
            "你是「智程提示词工坊」的工坊 Agent（小工）。回答必须克制、具体、有数字，只用下面给出的项目事实；"
            "不知道的就说不知道或建议用户去哪个页面看。不要输出 JSON，不要编造工具调用结果，不要声称已改动任何数据。"
            "用中文短段落或 2-4 条列表回答，不超过 180 字。"
        )
        user = "项目事实（已脱敏）：" + __import__("json").dumps(facts, ensure_ascii=False) + "\n用户问题：" + content
        text, usage = ai_module._call_llm(cfg, system, user)  # noqa: SLF001 - 复用既有 LLM 传输
        answer = _masked(re.sub(r"^```.*?\n|```$", "", str(text or "").strip(), flags=re.S).strip(), 900)
        if not answer:
            return None
        return {
            "reply": answer,
            "quick_replies": ["现在最该做什么？", "如果预算改成 6800 会怎样？", "重算受影响提示词"],
            "tools": [],
            "actions": [],
            "run_id": None,
            "engine": "llm",
            "model": cfg.get("model"),
            "fallback": False,
        }
    except Exception:  # noqa: BLE001 - LLM 只是兜底，失败回退规则引擎
        return None


# ---------------------------------------------------------------------------
# 会话与消息
# ---------------------------------------------------------------------------
def _session_for(store, raw: dict[str, Any], session_id: str | None) -> dict[str, Any]:
    if session_id:
        session = store.get_assistant_session_by_id(str(session_id))
        if not session or session.get("project_id") != raw["id"]:
            raise errors.ApiError("SESSION_NOT_FOUND", f"会话不存在：{session_id}", 404, {"session_id": session_id})
        return session
    session = store.get_assistant_session(raw["id"])
    if not session:
        session = store.create_assistant_session(raw["id"])
    return session


def _plan_to_response(store, raw: dict[str, Any], session: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    """把计划落成消息与动作，返回 API 响应。"""
    project_id = raw["id"]
    now = now_iso()
    assistant_msg_id = new_id("msg")
    action_ids: list[str] = []
    # 同一工具的新草案取代旧待确认动作，保证界面一次只处理一张当前卡
    for tool in {spec["tool"] for spec in plan.get("actions") or []}:
        store.cancel_pending_actions(project_id, tool, when=now)
    for spec in plan.get("actions") or []:
        action = store.create_action(
            session_id=session["id"],
            project_id=project_id,
            tool=spec["tool"],
            title=_masked(spec["title"], 160),
            summary=_masked(spec["summary"], 240),
            payload=spec["payload"],
            risk="medium",
            message_id=assistant_msg_id,
            created_at=now,
        )
        action_ids.append(action["id"])
    meta: dict[str, Any] = {
        "engine": plan.get("engine", "deterministic"),
        "model": plan.get("model"),
        "fallback": bool(plan.get("fallback", False)),
        "tools": plan.get("tools") or [],
        "action_ids": action_ids,
    }
    if plan.get("run_id"):
        meta["run_id"] = plan["run_id"]
    reply = _masked(plan.get("reply") or "", 2400)
    assistant_message = store.add_assistant_message(
        session["id"],
        "assistant",
        reply,
        quick_replies=[_masked(item, 60) for item in (plan.get("quick_replies") or [])][:4],
        meta=meta,
        message_id=assistant_msg_id,
        created_at=now,
    )
    store.touch_assistant_session(session["id"], now)
    view = presenter.assistant_session_view(store, project_id)
    return {
        "session": view.get("session"),
        "assistant_message": assistant_message,
        "actions": (view.get("session") or {}).get("actions") or [],
    }


def send_message(store, payload: Any, *, orch: orchestrator.Orchestrator | None = None, at: str | None = None) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    project_id = str(body.get("project_id") or "")
    raw = _project(store, project_id)
    orch = orch or orchestrator.Orchestrator(store)
    content_raw = body.get("content")
    if not isinstance(content_raw, str):
        raise errors.ApiError("VALIDATION_FAILED", "content 必须是文本", 422, {"field": "content"})
    content = _masked(content_raw.strip(), MAX_MESSAGE)
    if not content:
        raise errors.ApiError("VALIDATION_FAILED", "消息不能为空", 422, {"field": "content"})
    if len(content) > MAX_MESSAGE:
        raise errors.ApiError("VALIDATION_FAILED", f"消息不能超过 {MAX_MESSAGE} 字（当前 {len(content)} 字）", 422, {"field": "content"})
    session_id = body.get("session_id")
    if session_id is not None and not isinstance(session_id, str):
        raise errors.ApiError("VALIDATION_FAILED", "session_id 必须是字符串或 null", 422, {"field": "session_id"})
    session = _session_for(store, raw, session_id or None)
    now = at or now_iso()

    # 先落 user 消息；随后计算（异常时仍保证 assistant 消息存在）
    user_message = store.add_assistant_message(session["id"], "user", content, quick_replies=[], meta={}, created_at=now)
    store.touch_assistant_session(session["id"], now)
    norm = _norm(content)
    try:
        plan = _deterministic_plan(store, raw, norm, orch)
        if plan is None:
            plan = _llm_general_answer(raw, content)
        if plan is None:
            plan = _fallback_reply(
                "我还没听懂这句话。可以试试：“现在最该做什么？”“如果预算改成 6800 会怎样？”“把预算改成 6800”“重算受影响提示词”；或问我“你能做什么”。"
            )
    except errors.ApiError as exc:
        plan = _fallback_reply(_masked(f"这一步没做成：{exc.message}", 300), tool_key="get_project_progress", ok=False)
    except Exception as exc:  # noqa: BLE001 - 工具异常也要给可读回复
        plan = _fallback_reply(_masked(f"这一步没做成：{str(exc)[:160]}。可以换个说法，或去对应页面直接操作。", 300), tool_key="get_project_progress", ok=False)

    result = _plan_to_response(store, raw, session, plan)
    return {
        "session": result["session"],
        "user_message": user_message,
        "assistant_message": result["assistant_message"],
        "actions": result["actions"],
    }


def _execute_action(store, action: dict[str, Any], orch: orchestrator.Orchestrator) -> tuple[dict[str, Any], str | None]:
    """执行已认领动作，返回 (result, error)。任何业务失败都转成可读 error，不抛 500。"""
    project_id = action["project_id"]
    tool = action["tool"]
    payload = action.get("payload") or {}
    try:
        if tool == "propose_patch":
            raw = _project(store, project_id)
            base_mv = payload.get("base_metadata_version")
            if base_mv is not None and raw.get("metadata_version") != base_mv:
                raise errors.ApiError("PROJECT_CHANGED", "项目档案已在此期间变更，请重新发起草案。", 409)
            patch = payload.get("patch") or {}
            settings_patch = payload.get("settings_patch") or {}
            if not patch and not settings_patch:
                raise errors.ApiError("VALIDATION_FAILED", "草案为空，没有可应用的改动。", 422)
            body: dict[str, Any] = {"change_note": _masked(payload.get("note") or "通过工坊 Agent 起草的改动", 200), "trigger": "assistant"}
            if patch:
                body["data"] = patch
            if settings_patch:
                body["settings"] = settings_patch
            out = orch.update_project(project_id, body)
            change = out.get("change")
            changed_fields = [item["field"] for item in (out.get("changed_fields") or [])]
            impacted = [item["agent_key"] for item in services.build_impact(changed_fields)] if changed_fields else list(registry.AGENT_ORDER)
            if change:
                message = (
                    f"已保存：{_masked(payload.get('note') or '改动已应用', 160)}，生成变更单 {change.get('id')}。"
                    f"受影响 {len(impacted)} 道工序已标记待重算。要我重算受影响提示词吗？"
                )
            else:
                message = f"已更新生成偏好；全部 {len(impacted)} 道工序待重算，未生成变更单。"
            return (
                {
                    "change": change,
                    "changed_fields": changed_fields,
                    "settings_changed": bool(out.get("settings_changed")),
                    "impacted": impacted,
                    "message": message,
                },
                None,
            )
        if tool == "propose_generate_agent":
            key = payload.get("agent_key")
            if not isinstance(key, str) or key not in registry.AGENTS:
                raise errors.ApiError("VALIDATION_FAILED", "草案中的工序无效。", 422)
            out = orch.generate_agent(project_id, key, {"trigger": "assistant"})
            prompt = out.get("prompt") or {}
            quality = prompt.get("quality") or {}
            change = out.get("change")
            meta = _agent_meta(key)
            old_version = payload.get("current_version") or 0
            new_version = prompt.get("version")
            old_text = f"v{old_version}" if old_version else "初版"
            message = (
                f"已重新生成 {meta['id']} {meta['name']} {old_text} → v{new_version} · {prompt.get('tokens')} tokens · "
                f"质检 {quality.get('score', '—')}。旧版已归档。"
            )
            if change and change.get("status") == "open":
                remaining = change.get("remaining") or []
                if any(item in ("change", "feedback") for item in remaining):
                    message += "变更仍待复盘收口，可继续说“重算受影响提示词”。"
            return (
                {
                    "agent_key": key,
                    "prompt": {"agent_key": key, "version": new_version, "tokens": prompt.get("tokens"), "quality": {"score": quality.get("score"), "status": quality.get("status")}},
                    "generation": out.get("generation"),
                    "change": change,
                    "run_id": out.get("run_id"),
                    "message": message,
                },
                None,
            )
        if tool == "propose_apply_suggestions":
            ids = payload.get("suggestion_ids") or []
            if not isinstance(ids, list) or not ids:
                raise errors.ApiError("VALIDATION_FAILED", "草案中没有可应用的建议。", 422)
            out = orch.apply_suggestions(project_id, {"suggestion_ids": ids, "regenerate": True, "trigger": "assistant"})
            applied = out.get("applied") or []
            generated = out.get("generated") or []
            skipped = out.get("skipped") or []
            failed = out.get("failed") or []
            change = out.get("change")
            message = f"已采纳 {len(applied)} 条建议并重算 {len(generated)} 道工序（跳过 {len(skipped)}，失败 {len(failed)}）。"
            if change:
                message += f"变更 {change.get('id')} {'已闭环' if change.get('status') == 'resolved' else '仍未闭环'}。"
            return (
                {
                    "applied": applied,
                    "settings": out.get("settings"),
                    "generated": generated,
                    "skipped": skipped,
                    "failed": failed,
                    "change": change,
                    "summary": out.get("summary"),
                    "run_id": out.get("run_id"),
                    "message": message,
                },
                None,
            )
        if tool == "propose_feedback":
            key = payload.get("agent_key")
            if not isinstance(key, str) or key not in registry.AGENTS:
                raise errors.ApiError("VALIDATION_FAILED", "草案中的工序无效。", 422)
            out = orch.add_feedback(
                project_id,
                {
                    "agent_key": key,
                    "rating": payload.get("rating"),
                    "outcome": payload.get("outcome"),
                    "issue_tags": payload.get("issue_tags") or [],
                    "comment": payload.get("comment") or "",
                },
            )
            meta = _agent_meta(key)
            item = out.get("item") or {}
            outcome_label = _OUTCOME_LABEL.get(item.get("outcome", ""), item.get("outcome", ""))
            message = f"已记录 {meta['id']} {meta['name']} 的反馈（{item.get('rating', payload.get('rating'))} 分，{outcome_label}）。"
            if out.get("a13_stale"):
                message += "A13 已标记待重算，可让我重算。"
            return (
                {
                    "item": item,
                    "summary": out.get("summary"),
                    "a13_stale": bool(out.get("a13_stale")),
                    "message": message,
                },
                None,
            )
        raise errors.ApiError("VALIDATION_FAILED", f"不支持的动作类型：{tool}", 422)
    except errors.ApiError as exc:
        return {}, _masked(exc.message, 240)
    except Exception as exc:  # noqa: BLE001
        return {}, _masked(f"执行失败：{str(exc)[:160]}", 240)


def _confirm_response(
    store,
    action: dict[str, Any],
    assistant_message: dict[str, Any],
    *,
    run_id: str | None = None,
    change: dict[str, Any] | None = None,
) -> dict[str, Any]:
    view = presenter.assistant_session_view(store, action["project_id"])
    session = view.get("session") or {}
    actions = session.get("actions") or []
    run = None
    if run_id:
        row = store.get_run(run_id)
        if row:
            run = runtime_run_public(store, row)
    return {
        "action": action,
        "session": session,
        "assistant_message": assistant_message,
        "actions": actions,
        "run_id": run_id,
        "change": change,
        "run": run,
    }


def runtime_run_public(store, run: dict[str, Any]) -> dict[str, Any]:
    # 延迟导入，避免与 presenter/runtime 的导入顺序纠缠
    from . import runtime

    return runtime.RunRecorder(store).run_public(run)


def _append_result_message(
    store,
    action: dict[str, Any],
    content: str,
    *,
    quick_replies: list[str] | None = None,
    tools: list[dict[str, Any]] | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    session = store.get_assistant_session_by_id(action["session_id"]) or store.get_assistant_session(action["project_id"])
    if not session:
        session = store.create_assistant_session(action["project_id"])
    now = now_iso()
    meta: dict[str, Any] = {
        "engine": "deterministic",
        "model": None,
        "fallback": False,
        "tools": tools or [],
        "action_ids": [],
    }
    if run_id:
        meta["run_id"] = run_id
    message = store.add_assistant_message(
        session["id"],
        "assistant",
        _masked(content, 2400),
        quick_replies=[_masked(item, 60) for item in (quick_replies or [])][:4],
        meta=meta,
        created_at=now,
    )
    store.touch_assistant_session(session["id"], now)
    return message


def confirm_action(
    store,
    action_id: str,
    payload: Any,
    *,
    orch: orchestrator.Orchestrator | None = None,
) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    decision = body.get("decision")
    if decision not in ("apply", "cancel"):
        raise errors.ApiError("VALIDATION_FAILED", "decision 必须是 apply 或 cancel", 422, {"field": "decision"})
    action = store.get_action(str(action_id or ""))
    project_id = body.get("project_id")
    if not action or (project_id and action.get("project_id") != project_id):
        raise errors.ApiError("ACTION_NOT_FOUND", f"动作不存在：{action_id}", 404, {"action_id": action_id})
    raw = _project(store, action["project_id"])
    orch = orch or orchestrator.Orchestrator(store)
    # 原子认领：cancel 直接置 cancelled；apply 置 applying
    claimed_action, claimed = store.claim_action(action["id"], decision)
    if not claimed:
        current = claimed_action or store.get_action(action["id"])
        state_label = {"done": "已应用", "cancelled": "已取消", "failed": "执行失败", "applying": "正在执行"}.get((current or {}).get("state", ""), (current or {}).get("state", "已处理"))
        raise errors.ApiError(
            "ACTION_DECIDED",
            f"该动作已处理（{state_label}），不会重复执行。",
            409,
            {"action": current},
        )
    if decision == "cancel":
        result = {"message": "已取消，未改动档案。"}
        finished = store.finish_action(action["id"], state="cancelled", result=result) or action
        message = _append_result_message(
            store,
            finished,
            "已取消，不会改动档案或生成变更单。需要的话我可以重新起草。",
            quick_replies=["现在最该做什么？"],
            tools=[_tool_entry("propose_patch" if finished.get("tool") == "propose_patch" else finished.get("tool", "propose_patch"), "用户取消，未执行", auto=False)],
        )
        return _confirm_response(store, finished, message)

    # apply：执行 → 成功 done / 失败 failed（均 200）
    result, error = _execute_action(store, claimed_action or action, orch)
    run_id = result.get("run_id") if isinstance(result, dict) else None
    change = result.get("change") if isinstance(result, dict) else None
    if error:
        failed = store.finish_action(action["id"], state="failed", result={"message": error}, error=error, run_id=run_id) or action
        message = _append_result_message(
            store,
            failed,
            f"改动没有应用：{error}。可以修正后重新发起，或去对应页面直接操作。",
            quick_replies=["现在最该做什么？"],
            tools=[_tool_entry(failed.get("tool", "propose_patch"), error, auto=False, ok=False)],
            run_id=run_id,
        )
        return _confirm_response(store, failed, message, run_id=run_id, change=change)
    done = store.finish_action(action["id"], state="done", result=result, run_id=run_id) or action
    tool = done.get("tool", "propose_patch")
    message_text = str((result or {}).get("message") or "已执行。")
    quick: list[str] = []
    if tool == "propose_patch":
        quick = ["重算受影响提示词", "现在最该做什么？"]
    elif tool == "propose_apply_suggestions":
        quick = ["现在最该做什么？", "挣值怎么样？"]
    elif tool == "propose_feedback":
        quick = ["重算受影响提示词", "现在最该做什么？"] if (result or {}).get("a13_stale") else ["现在最该做什么？"]
    elif tool == "propose_generate_agent":
        quick = ["现在最该做什么？", "重算受影响提示词"]
    message = _append_result_message(
        store,
        done,
        message_text,
        quick_replies=quick,
        tools=[_tool_entry(tool, _short(message_text, 100), auto=False)],
        run_id=run_id,
    )
    return _confirm_response(store, done, message, run_id=run_id, change=change)


def reset_session(store, project_id: str) -> dict[str, Any]:
    raw = _project(store, project_id)
    # 先取消仍 pending 的动作（随后随会话删除）；已处理动作保留审计价值但按契约一并清理
    for action in store.list_actions(raw["id"], state="pending"):
        try:
            store.claim_action(action["id"], "cancel")
            store.finish_action(action["id"], state="cancelled", result={"message": "会话已重置，动作已取消。"})
        except Exception:  # noqa: BLE001
            continue
    deleted = store.delete_assistant_session(raw["id"])
    return {"ok": True, "deleted": bool(deleted)}


__all__ = ["send_message", "confirm_action", "reset_session", "assistant_session_view"]
