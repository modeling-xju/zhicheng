"""工具、知识输入与依赖边。

v2 把“每道工序用了哪些工具/读了哪些知识/工序之间怎么连”显式化：
- `AGENT_TOOLS`：每道工序的固定工具链（运行记录按实际执行生成 tool_calls）。
- `AGENT_KNOWLEDGE`：每道工序消费的项目字段/上游产物/基线/变更/反馈。
- `edges()`：由 `registry.AGENTS[*].deps` + `registry.HANDOFFS` 生成 52 条边。
- `ASSISTANT_TOOLS`：工坊 Agent 的 10 个工具（5 只读 + 1 自动重算 + 4 提案）。
"""

from __future__ import annotations

from typing import Any

from . import registry, services
from .engine import masking

# 工具 key -> 中文标签
TOOL_DEFS: dict[str, str] = {
    "project.read": "读取项目档案",
    "privacy.scan": "敏感字段扫描与掩码",
    "masking.safe": "读取脱敏后的上下文",
    "evm.compute": "挣值计算",
    "upstream.read": "读取上游产物",
    "changes.read": "读取变更单与影响矩阵",
    "feedback.read": "读取反馈与模板建议",
    "quality.validate": "质检与预算校验",
}

# 每道工序的固定工具链（顺序即展示顺序）
AGENT_TOOLS: dict[str, list[str]] = {
    "privacy": ["project.read", "privacy.scan", "masking.safe", "quality.validate"],
    "requirements": ["project.read", "masking.safe", "upstream.read", "quality.validate"],
    "evm": ["project.read", "evm.compute", "upstream.read", "quality.validate"],
    "diagrams": ["project.read", "masking.safe", "upstream.read", "quality.validate"],
    "database": ["project.read", "masking.safe", "upstream.read", "quality.validate"],
    "frontend": ["project.read", "masking.safe", "upstream.read", "quality.validate"],
    "backend": ["project.read", "masking.safe", "upstream.read", "quality.validate"],
    "version": ["project.read", "masking.safe", "upstream.read", "quality.validate"],
    "logging": ["project.read", "masking.safe", "upstream.read", "quality.validate"],
    "security": ["project.read", "privacy.scan", "masking.safe", "upstream.read", "changes.read", "quality.validate"],
    "docs": ["project.read", "masking.safe", "upstream.read", "changes.read", "quality.validate"],
    "change": ["project.read", "masking.safe", "upstream.read", "changes.read", "quality.validate"],
    "feedback": ["project.read", "masking.safe", "upstream.read", "changes.read", "feedback.read", "quality.validate"],
}

# 知识输入 key -> 标签
KNOWLEDGE_DEFS: dict[str, str] = {
    "project": "项目档案（脱敏后）",
    "masking": "敏感字段与掩码",
    "upstream": "上游提示词与版本",
    "evm": "挣值基线与健康结论",
    "changes": "变更单与影响矩阵",
    "feedback": "使用反馈与模板建议",
}

AGENT_KNOWLEDGE: dict[str, list[str]] = {
    "privacy": ["project", "masking"],
    "requirements": ["project", "masking", "upstream"],
    "evm": ["project", "evm", "upstream"],
    "diagrams": ["project", "upstream"],
    "database": ["project", "upstream"],
    "frontend": ["project", "upstream"],
    "backend": ["project", "upstream"],
    "version": ["project", "upstream"],
    "logging": ["project", "upstream"],
    "security": ["project", "upstream", "changes"],
    "docs": ["project", "upstream", "changes"],
    "change": ["project", "upstream", "changes"],
    "feedback": ["project", "upstream", "changes", "feedback"],
}

# 工坊 Agent 工具（/api/meta → assistant.tools）
ASSISTANT_TOOLS: list[dict[str, Any]] = [
    {
        "key": "get_project_progress",
        "label": "读取项目进度",
        "risk": "low",
        "auto": True,
        "description": "读取当前项目已落笔/待重算/待上游数量、下一步建议与最近一次运行记录。",
    },
    {
        "key": "find_stale_or_blocked",
        "label": "查找待重算与受阻工序",
        "risk": "low",
        "auto": True,
        "description": "列出 stale（待重算）与 locked（待上游）工序及原因，用于回答“哪些要重算/为什么卡住”。",
    },
    {
        "key": "get_evm_brief",
        "label": "读取挣值体检结论",
        "risk": "low",
        "auto": True,
        "description": "读取 SPI/CPI/SV/CV/EAC/VAC 与健康结论；数据缺失时如实说明。",
    },
    {
        "key": "explain_readiness",
        "label": "判断某道工序能否生成",
        "risk": "low",
        "auto": True,
        "description": "指定 agent_key，返回依赖、是否可生成、阻塞原因、当前状态与待重算原因。",
    },
    {
        "key": "list_templates",
        "label": "查看项目模板与档位",
        "risk": "low",
        "auto": True,
        "description": "列出两个项目模板、三档预算与当前项目的生成偏好。",
    },
    {
        "key": "run_generation",
        "label": "重算待办或全量重算",
        "risk": "low",
        "auto": True,
        "description": "mode=recalculate 重算待办并尝试闭环；mode=all 全部重算。自动执行并记录运行。",
    },
    {
        "key": "propose_patch",
        "label": "生成档案修改草案",
        "risk": "medium",
        "auto": False,
        "description": "解析档案字段/生成偏好改动，生成待确认动作（不落库）。",
    },
    {
        "key": "propose_generate_agent",
        "label": "生成单工序重算草案",
        "risk": "medium",
        "auto": False,
        "description": "指定工序生成待确认动作；依赖缺失时拒绝并说明。",
    },
    {
        "key": "propose_apply_suggestions",
        "label": "生成模板建议采纳草案",
        "risk": "medium",
        "auto": False,
        "description": "把当前反馈生成的模板建议打包成待确认动作。",
    },
    {
        "key": "propose_feedback",
        "label": "代拟一条使用反馈",
        "risk": "medium",
        "auto": False,
        "description": "解析 agent、评分、结果、标签与评论，生成待确认动作；评论入库前脱敏。",
    },
]

ASSISTANT_TOOL_MAP: dict[str, dict[str, Any]] = {tool["key"]: tool for tool in ASSISTANT_TOOLS}
READ_TOOLS = {tool["key"] for tool in ASSISTANT_TOOLS if tool["risk"] == "low"}
PROPOSAL_TOOLS = {tool["key"] for tool in ASSISTANT_TOOLS if tool["key"].startswith("propose_")}


def agent_label(agent_key: str) -> str:
    agent = registry.AGENTS.get(agent_key, {})
    return f"{agent.get('id', agent_key)} {agent.get('name', agent_key)}".strip()


def edges() -> list[dict]:
    """52 条依赖边：12 主线（相邻工序）+ 40 引用；按 from/to 的 AGENT_ORDER 排序。"""
    order = registry.AGENT_ORDER
    index = {key: i for i, key in enumerate(order)}
    result: list[dict] = []
    # 边方向：上游依赖 → 下游消费者；主链 = 相邻工序之间的依赖
    for to in order:
        deps = set(registry.AGENTS[to].get("deps") or [])
        for frm in order:
            if frm not in deps:
                continue
            label = registry.HANDOFFS.get((frm, to), "") or ""
            kind = "spine" if index[to] == index[frm] + 1 else "extra"
            result.append(
                {
                    "from": frm,
                    "from_id": registry.AGENTS[frm].get("id", ""),
                    "to": to,
                    "to_id": registry.AGENTS[to].get("id", ""),
                    "kind": kind,
                    "label": label,
                    "what": label,
                }
            )
    result.sort(key=lambda item: (index[item["from"]], index[item["to"]]))
    return result


def edge_stats() -> dict[str, int]:
    items = edges()
    spine = sum(1 for item in items if item["kind"] == "spine")
    return {"edge_count": len(items), "spine_count": spine, "extra_count": len(items) - spine}


def agent_tools_meta(agent_key: str) -> list[dict]:
    return [{"key": key, "label": TOOL_DEFS[key]} for key in AGENT_TOOLS.get(agent_key, [])]


def agent_knowledge_meta(agent_key: str) -> list[dict]:
    return [{"key": key, "label": KNOWLEDGE_DEFS[key]} for key in AGENT_KNOWLEDGE.get(agent_key, [])]


def assistant_tools_meta() -> list[dict]:
    return [dict(tool) for tool in ASSISTANT_TOOLS]


def tool_defs() -> list[dict]:
    return [{"key": key, "label": label} for key, label in TOOL_DEFS.items()]


def _count_fields(data: dict) -> int:
    return sum(1 for field in registry.PROJECT_META_FIELDS if field in data)


def build_step_tool_calls(
    store: Any,
    raw: dict,
    agent_key: str,
    *,
    status: str,
    item: dict | None = None,
    skip_reason: str | None = None,
    missing: list[str] | None = None,
    change: dict | None = None,
) -> list[dict]:
    """按实际执行生成 tool_calls。失败=[]；跳过=[上游检查]；成功=固定工具链 + 真实摘要。"""
    if status == "failed":
        return []
    if status == "skipped":
        summary = skip_reason or ("缺少上游" if missing else "跳过")
        return [{"tool": "upstream.read", "label": "上游检查", "summary": summary}]

    project_id = raw["id"]
    data = raw.get("data") or {}
    try:
        _safe, report = masking.mask_project(data)
        masked_count = int(report.get("count") or 0)
    except Exception:  # noqa: BLE001 - 工具摘要不得影响主流程
        masked_count = 0
    field_count = _count_fields(data)

    changes_loaded = False
    change_event: dict | None = None
    feedback_loaded = False
    feedback_count = 0
    suggestion_count = 0

    def get_change_event() -> dict | None:
        nonlocal changes_loaded, change_event
        if not changes_loaded:
            changes_loaded = True
            try:
                latest = change or store.latest_change(project_id)
                change_event = services.event_public(latest) if latest else None
            except Exception:  # noqa: BLE001
                change_event = None
        return change_event

    def get_feedback_counts() -> tuple[int, int]:
        nonlocal feedback_loaded, feedback_count, suggestion_count
        if not feedback_loaded:
            feedback_loaded = True
            try:
                settings = services.normalize_settings(None, raw.get("settings") or {})
                items = masking.mask_any(store.list_feedback(project_id))
                summary = services.build_feedback_summary(items, settings)
                feedback_count = len(items)
                suggestion_count = len(summary.get("suggestions") or [])
            except Exception:  # noqa: BLE001
                feedback_count, suggestion_count = 0, 0
        return feedback_count, suggestion_count

    calls: list[dict] = []
    for tool_key in AGENT_TOOLS.get(agent_key, []):
        label = TOOL_DEFS.get(tool_key, tool_key)
        summary = ""
        if tool_key == "project.read":
            summary = f"读取 {field_count} 个脱敏字段 · 脱敏 {masked_count} 处"
        elif tool_key == "privacy.scan":
            summary = f"扫描 {field_count} 个字段 · 命中 {masked_count} 处敏感信息"
        elif tool_key == "masking.safe":
            summary = f"载入脱敏上下文（{masked_count} 处已掩码）"
        elif tool_key == "evm.compute":
            summary = "计算 PV/EV/AC/SPI/CPI" if agent_key == "evm" else "读取挣值基线"
        elif tool_key == "upstream.read":
            deps = registry.AGENTS[agent_key].get("deps") or []
            summary = f"读取 {len(deps)} 份上游产物" if deps else "无上游依赖"
        elif tool_key == "changes.read":
            event = get_change_event()
            if not event:
                summary = "当前无变更单"
            else:
                state = "已闭环" if event.get("status") == "resolved" else "待处理"
                summary = f"读取当前变更 {event.get('id', '')}（{state}）"
        elif tool_key == "feedback.read":
            fb_count, sug_count = get_feedback_counts()
            summary = f"读取 {fb_count} 条反馈 · {sug_count} 条建议待应用"
        elif tool_key == "quality.validate":
            if item:
                quality = item.get("quality") or {}
                score = quality.get("score")
                score_text = "—" if score is None else str(score)
                summary = (
                    f"质检 {score_text} 分 · {int(item.get('tokens') or 0):,}/"
                    f"{int(item.get('budget') or 0):,} tokens"
                )
            else:
                summary = "待质检"
        calls.append({"tool": tool_key, "label": label, "summary": summary})
    return calls
