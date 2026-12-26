"""领域服务：校验、设置、影响面、变更摘要、反馈规则引擎。

本模块不依赖 HTTP 与 SQLite，方便单元测试与复用。
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

from . import registry
from .engine import masking
from .errors import validation_error

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

TEXT_LIMITS: dict[str, int] = {
    "name": 60,
    "target_users": 300,
    "scope": 500,
    "entities": 300,
    "compliance": 500,
    "description": 3000,
    "raw_notes": 2000,
    "extra_requirements": 800,
}
DEFAULT_TEXT_LIMIT = 300

ENUM_FIELDS: dict[str, list[dict]] = {
    "project_type": registry.PROJECT_TYPES,
    "course_profile": registry.COURSE_PROFILES,
    "frontend_stack": registry.FRONTEND_STACKS,
    "backend_stack": registry.BACKEND_STACKS,
    "database": registry.DATABASES,
    "diagram_tool": registry.DIAGRAM_TOOLS,
    "deployment": registry.DEPLOYMENTS,
    "sensitivity_level": registry.SENSITIVITY_LEVELS,
}
ENUM_VALUES: dict[str, set[str]] = {
    field: {item["value"] for item in options} for field, options in ENUM_FIELDS.items()
}
ENUM_LABELS: dict[str, dict[str, str]] = {
    field: {item["value"]: item["label"] for item in options} for field, options in ENUM_FIELDS.items()
}

OPTIONAL_FIELDS = {"raw_notes", "extra_requirements"}
REQUIRED_FIELDS = [field for field in registry.PROJECT_META_FIELDS if field not in OPTIONAL_FIELDS]

INTEGER_RANGES = {
    "team_size": (1, 50, "团队人数"),
    "planned_weeks": (1, 104, "计划周数"),
    "elapsed_weeks": (0, 104, "当前周"),
    "percent_complete": (0, 100, "当前完成度"),
}
MONEY_RANGE = (0.0, 100_000_000.0)

DEFAULT_SETTINGS = {
    "detail_level": "standard",
    "token_budget": 5000,
    "include_examples": True,
    "extra_checks": [],
}
MAX_EXTRA_CHECKS = 8
MAX_EXTRA_CHECK_LEN = 160

# 反馈建议对应的追加检查文案（应用后写入 settings.extra_checks）
EXTRA_CHECKS = {
    "S-STACK": "技术栈强校验：代码、配置与命令必须严格使用档案声明的技术栈，禁止引入未声明的框架、语言、数据库或版本。",
    "S-DIAGRAM": "图纸语法强校验：Mermaid 与 Draw.io 必须通过语法校验，覆盖主流程、异常分支与边界条件，并附检查证据。",
    "S-FRONTEND-STATE": "前端状态完备性：逐页列出空态、加载态、错误态、无权限态与边界输入的处理。",
    "S-RUBRIC": "评分点对齐：逐条回应课程评分点，附需求→设计→代码→测试的追溯矩阵与证据位置。",
}

SUGGESTION_ORDER = ["S-CONCISE", "S-STACK", "S-DIAGRAM", "S-DETAILED", "S-FRONTEND-STATE", "S-RUBRIC"]


# ---------------------------------------------------------------------------
# 通用
# ---------------------------------------------------------------------------


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def settings_sig(settings: dict) -> str:
    return sha256_text(canonical_json(settings))[:16]


def masked_project(raw: dict) -> tuple[dict, dict]:
    return masking.mask_project(raw)


def mask_short(value: Any, limit: int = 300) -> str:
    """脱敏 + 截断长文本，用于变更事件展示。"""
    safe = masking.mask_any(value)
    text = "" if safe is None else str(safe).strip()
    if len(text) > limit:
        text = text[:limit].rstrip() + "…"
    return text


def field_label(field: str) -> str:
    return registry.FIELD_LABELS.get(field, field)


def option_label(field: str, value: Any) -> str:
    return ENUM_LABELS.get(field, {}).get(str(value), str(value))


def agent_name(key: str) -> str:
    agent = registry.AGENTS.get(key)
    return f"{agent['id']} {agent['name']}" if agent else key


# ---------------------------------------------------------------------------
# 数据校验
# ---------------------------------------------------------------------------


def _fail(errors: list[dict], field: str, message: str) -> None:
    errors.append({"field": field, "message": message})


def _parse_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value) or int(value) != value:
            return None
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            number = float(text)
        except ValueError:
            return None
        if not math.isfinite(number) or int(number) != number:
            return None
        return int(number)
    return None


def _parse_number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            number = float(text)
        except ValueError:
            return None
    else:
        return None
    if not math.isfinite(number):
        return None
    return number


def validate_data(payload: Any, *, existing: dict | None = None) -> dict:
    """校验并规范化项目字段。

    - existing 为 None：创建模式，必填字段必须齐全。
    - existing 不为 None：补丁模式，只返回本次提交且合法的字段。
    - 与 existing 合并后做跨字段校验（当前周 ≤ 计划周数）。
    """
    if not isinstance(payload, dict):
        raise validation_error("data 必须是一个 JSON 对象", [{"field": "data", "message": "应为对象"}])

    errors: list[dict] = []
    creating = existing is None
    merged: dict = dict(existing or {})
    cleaned: dict[str, Any] = {}

    if creating:
        for field in REQUIRED_FIELDS:
            if field not in payload or payload.get(field) is None or (
                isinstance(payload.get(field), str) and not payload.get(field).strip()
            ):
                _fail(errors, field, f"{field_label(field)}不能为空")
        for field in OPTIONAL_FIELDS:
            if field not in payload or payload.get(field) is None:
                payload = {**payload, field: ""}

    for field in registry.PROJECT_META_FIELDS:
        if field not in payload:
            continue
        value = payload.get(field)

        if field in registry.NUMERIC_FIELDS:
            if value is None or (isinstance(value, str) and not value.strip()):
                _fail(errors, field, f"{field_label(field)}不能为空")
                continue
            if field in INTEGER_RANGES:
                lo, hi, label = INTEGER_RANGES[field]
                number = _parse_int(value)
                if number is None:
                    _fail(errors, field, f"{label}必须是整数")
                    continue
                if not (lo <= number <= hi):
                    _fail(errors, field, f"{label}必须在 {lo}–{hi} 之间")
                    continue
                cleaned[field] = number
                merged[field] = number
            else:
                number = _parse_number(value)
                if number is None:
                    _fail(errors, field, f"{field_label(field)}必须是数字")
                    continue
                lo, hi = MONEY_RANGE
                if not (lo <= number <= hi):
                    _fail(errors, field, f"{field_label(field)}必须在 0–100000000 之间")
                    continue
                number = round(number, 2)
                cleaned[field] = number
                merged[field] = number
            continue

        if field in ENUM_FIELDS:
            if not isinstance(value, str) or value not in ENUM_VALUES[field]:
                allowed = "、".join(item["value"] for item in ENUM_FIELDS[field])
                _fail(errors, field, f"{field_label(field)}取值无效，应为：{allowed}")
                continue
            cleaned[field] = value
            merged[field] = value
            continue

        # 文本字段
        if value is None:
            value = ""
        if not isinstance(value, str):
            _fail(errors, field, f"{field_label(field)}必须是文本")
            continue
        text = value.replace("\r\n", "\n").replace("\r", "\n").strip()
        limit = TEXT_LIMITS.get(field, DEFAULT_TEXT_LIMIT)
        if len(text) > limit:
            _fail(errors, field, f"{field_label(field)}不能超过 {limit} 字（当前 {len(text)} 字）")
            continue
        if field in REQUIRED_FIELDS and not text:
            _fail(errors, field, f"{field_label(field)}不能为空")
            continue
        cleaned[field] = text
        merged[field] = text

    # 跨字段：当前周 ≤ 计划周数
    planned = merged.get("planned_weeks")
    elapsed = merged.get("elapsed_weeks")
    if (
        isinstance(planned, int)
        and isinstance(elapsed, int)
        and elapsed > planned
        and ("planned_weeks" in cleaned or "elapsed_weeks" in cleaned)
    ):
        message = "当前周不能大于计划周数"
        _fail(errors, "elapsed_weeks", message)
        _fail(errors, "planned_weeks", message)

    # 跨字段：实际成本 ≤ 预算（BAC），避免 EVM 出现负 CV 起始即不合理的输入
    budget = merged.get("budget")
    actual_cost = merged.get("actual_cost")
    if (
        isinstance(budget, (int, float))
        and not isinstance(budget, bool)
        and isinstance(actual_cost, (int, float))
        and not isinstance(actual_cost, bool)
        and actual_cost > budget
        and ("budget" in cleaned or "actual_cost" in cleaned)
    ):
        message = "实际成本（AC）不能大于项目预算（BAC）"
        _fail(errors, "actual_cost", message)
        _fail(errors, "budget", message)

    if errors:
        first = errors[0]["message"]
        raise validation_error(first, errors)
    return cleaned


# ---------------------------------------------------------------------------
# 生成偏好
# ---------------------------------------------------------------------------


def normalize_settings(patch: Any, base: dict | None = None) -> dict:
    """合并并校验 settings；patch 为 None 时返回 base/默认值。"""
    current = dict(DEFAULT_SETTINGS)
    if base:
        current.update(base)
    if patch is None:
        patch = {}
    if not isinstance(patch, dict):
        raise validation_error("settings 必须是一个 JSON 对象", [{"field": "settings", "message": "应为对象"}])

    errors: list[dict] = []
    next_settings = dict(current)
    detail_given = "detail_level" in patch and patch.get("detail_level") is not None
    budget_given = "token_budget" in patch and patch.get("token_budget") is not None

    if detail_given:
        detail = patch.get("detail_level")
        if not isinstance(detail, str) or detail not in registry.DETAIL_BUDGETS:
            _fail(errors, "detail_level", "详细度只能是 concise / standard / detailed")
        else:
            next_settings["detail_level"] = detail
            if not budget_given:
                # 仅切换档位时自动带出该档默认预算；显式 token_budget 优先
                next_settings["token_budget"] = registry.DETAIL_BUDGETS[detail]

    if budget_given:
        raw_budget = patch.get("token_budget")
        budget = _parse_int(raw_budget)
        if budget is None or isinstance(raw_budget, bool):
            _fail(errors, "token_budget", "token 预算必须是整数")
        elif not (registry.TOKEN_BUDGET_MIN <= budget <= registry.TOKEN_BUDGET_MAX):
            _fail(
                errors,
                "token_budget",
                f"token 预算必须在 {registry.TOKEN_BUDGET_MIN}–{registry.TOKEN_BUDGET_MAX} 之间",
            )
        else:
            next_settings["token_budget"] = budget

    if "include_examples" in patch:
        value = patch.get("include_examples")
        if not isinstance(value, bool):
            _fail(errors, "include_examples", "include_examples 必须是布尔值")
        else:
            next_settings["include_examples"] = value

    if "extra_checks" in patch:
        value = patch.get("extra_checks")
        if value is None:
            value = []
        if not isinstance(value, list):
            _fail(errors, "extra_checks", "extra_checks 必须是字符串数组")
        else:
            checks: list[str] = []
            for index, item in enumerate(value):
                if not isinstance(item, str):
                    _fail(errors, "extra_checks", "extra_checks 只能包含字符串")
                    break
                text = masking.mask_any(item).strip()
                if not text:
                    continue
                if len(text) > MAX_EXTRA_CHECK_LEN:
                    _fail(errors, "extra_checks", f"每条附加检查不能超过 {MAX_EXTRA_CHECK_LEN} 字")
                    break
                if text not in checks:
                    checks.append(text)
            if len(checks) > MAX_EXTRA_CHECKS:
                _fail(errors, "extra_checks", f"附加检查最多 {MAX_EXTRA_CHECKS} 条")
            if not errors:
                next_settings["extra_checks"] = checks

    if errors:
        raise validation_error(errors[0]["message"], errors)

    # 保证输出字段齐全、类型合法
    next_settings["detail_level"] = str(next_settings.get("detail_level", "standard"))
    next_settings["token_budget"] = int(next_settings.get("token_budget", registry.DETAIL_BUDGETS["standard"]))
    next_settings["include_examples"] = bool(next_settings.get("include_examples", True))
    next_settings["extra_checks"] = [
        str(item).strip() for item in (next_settings.get("extra_checks") or []) if str(item).strip()
    ]
    return next_settings


# ---------------------------------------------------------------------------
# 变更影响面
# ---------------------------------------------------------------------------


def field_impact_map() -> dict:
    result: dict[str, dict] = {}
    for field in registry.PROJECT_META_FIELDS:
        agents = [key for key in registry.AGENT_ORDER if field in registry.AGENT_FIELDS[key]]
        result[field] = {"label": field_label(field), "agents": agents}
    return result


def impacted_keys(changed_fields: list[str]) -> list[str]:
    fields = set(changed_fields)
    direct = [key for key in registry.AGENT_ORDER if fields & set(registry.AGENT_FIELDS[key])]
    return registry.descendants(direct)


def affected_fields_for(agent_key: str, changed_fields: list[str]) -> list[str]:
    allowed = set(registry.AGENT_FIELDS[agent_key])
    return [field for field in registry.PROJECT_META_FIELDS if field in changed_fields and field in allowed]


def build_impact(changed_fields: list[str]) -> list[dict]:
    """生成变更事件的 impacted 列表（含直接/传递影响、原因、字段）。"""
    fields = set(changed_fields)
    direct_keys = [key for key in registry.AGENT_ORDER if fields & set(registry.AGENT_FIELDS[key])]
    impacted = registry.descendants(direct_keys)
    direct_set = set(direct_keys)
    impacted_set = set(impacted)
    entries: list[dict] = []
    for key in impacted:
        agent = registry.AGENTS[key]
        stage = registry.STAGES_BY_KEY[agent["stage"]]
        own_fields = affected_fields_for(key, changed_fields)
        entry = {
            "agent_key": key,
            "agent_id": agent["id"],
            "agent_name": agent["name"],
            "stage": agent["stage"],
            "stage_label": stage["label"],
            "direct": key in direct_set,
            "reason": "",
            "fields": own_fields,
        }
        if key in direct_set:
            entry["reason"] = "直接读取字段：" + "、".join(field_label(f) for f in own_fields)
        else:
            upstreams = [k for k in registry.AGENT_ORDER if k in impacted_set and k in registry.ancestors([key])]
            names = "、".join(agent_name(k) for k in upstreams)
            entry["reason"] = f"上游 {names} 受影响"
            entry["fields"] = []
        entries.append(entry)
    return entries


def diff_fields(old: dict, new: dict, changed_fields: list[str]) -> list[dict]:
    """生成可展示的字段 diff（脱敏 + 长文本截断）。"""
    items = []
    for field in registry.PROJECT_META_FIELDS:
        if field not in changed_fields:
            continue
        old_value = old.get(field)
        new_value = new.get(field)
        if field in registry.NUMERIC_FIELDS:
            old_display = "" if old_value is None else str(old_value)
            new_display = "" if new_value is None else str(new_value)
        else:
            old_display = mask_short(old_value)
            new_display = mask_short(new_value)
        items.append(
            {
                "field": field,
                "label": field_label(field),
                "old": old_display,
                "new": new_display,
            }
        )
    return items


def summarize_change(changed_fields: list[str], new: dict) -> str:
    """自动生成变更摘要（简洁、可读）。"""
    labels = [field_label(f) for f in changed_fields]
    if changed_fields == ["scope", "entities", "description"] and "评价信用" in str(new.get("scope", "")):
        return "新增评价信用模块（范围 / 实体 / 描述）"
    if set(changed_fields) == {"scope", "entities", "description"}:
        return "调整核心范围、业务实体与项目背景"
    if len(changed_fields) == 1:
        return f"更新字段：{labels[0]}"
    return f"修改 {len(changed_fields)} 个字段：{'、'.join(labels)}"


def event_public(change: dict | None) -> dict | None:
    """把数据库变更行转换为对外事件结构（动态计算 remaining/resolved_count/total）。"""
    if not change:
        return None
    impacted = list(change.get("impacted") or [])
    impacted_keys_list = [item.get("agent_key") for item in impacted]
    resolved = [key for key in impacted_keys_list if key in set(change.get("resolved_agents") or [])]
    remaining = [key for key in impacted_keys_list if key not in set(resolved)]
    return {
        "id": change["id"],
        "seq": change["seq"],
        "project_id": change["project_id"],
        "created_at": change["created_at"],
        "from_version": change["from_version"],
        "to_version": change["to_version"],
        "summary": change["summary"],
        "source": "project_edit",
        "note": change.get("note", ""),
        "changes": change.get("changes", []),
        "changed_fields": change.get("changed_fields", []),
        "impacted": impacted,
        "total": len(impacted),
        "resolved_count": len(resolved),
        "resolved_agents": resolved,
        "remaining": remaining,
        "status": change.get("status", "open"),
        "resolved_at": change.get("resolved_at"),
    }


# ---------------------------------------------------------------------------
# 反馈规则引擎
# ---------------------------------------------------------------------------


def feedback_item_public(item: dict) -> dict:
    agent = registry.AGENTS.get(item.get("agent_key", ""), {})
    return {
        "id": item["id"],
        "project_id": item["project_id"],
        "agent_key": item["agent_key"],
        "agent_id": agent.get("id", ""),
        "agent_name": agent.get("name", item["agent_key"]),
        "rating": item["rating"],
        "outcome": item["outcome"],
        "outcome_label": registry.outcome_label(item["outcome"]),
        "issue_tags": list(item.get("issue_tags") or []),
        "issue_tag_labels": [registry.tag_label(tag) for tag in (item.get("issue_tags") or [])],
        "comment": item.get("comment", ""),
        "prompt_version": item.get("prompt_version"),
        "created_at": item["created_at"],
    }


def _agent_order_index(key: str) -> int:
    try:
        return registry.AGENT_ORDER.index(key)
    except ValueError:
        return 99


def _ordered_agents(keys: list[str]) -> list[str]:
    unique = {key for key in keys if key in registry.AGENTS}
    return sorted(unique, key=_agent_order_index)


def _evidence_agents(items: list[dict], predicate) -> list[str]:
    return _ordered_agents([item["agent_key"] for item in items if predicate(item)])


def compute_suggestions(items: list[dict], settings: dict) -> list[dict]:
    """确定性规则引擎：根据反馈标签 + 当前生成偏好给出尚未应用的建议。"""
    current = normalize_settings(None, settings) if settings else dict(DEFAULT_SETTINGS)
    extra_checks = current.get("extra_checks", [])
    detail = current.get("detail_level", "standard")

    tag_counts: dict[str, int] = {}
    for item in items:
        for tag in item.get("issue_tags") or []:
            tag_counts[tag] = tag_counts.get(tag, 0) + 1

    too_long = tag_counts.get("too_long", 0)
    short_or_missing = tag_counts.get("missing_detail", 0) + tag_counts.get("too_short", 0)
    off_stack = tag_counts.get("off_stack", 0)
    diagram_error = tag_counts.get("diagram_error", 0)
    rubric_issue = tag_counts.get("missing_rubric", 0) + tag_counts.get("unclear_output", 0)

    suggestions: list[dict] = []

    if too_long >= 1 and detail != "concise":
        agents = _evidence_agents(items, lambda it: "too_long" in (it.get("issue_tags") or []))
        suggestions.append(
            {
                "id": "S-CONCISE",
                "title": "默认档位切到精简",
                "priority": "high",
                "rationale": f"有 {too_long} 条反馈提到提示词过长；精简档保留硬约束与验收，预算约 3.2k tokens。",
                "action": "将生成偏好切换为「精简」，预算 3200 tokens。",
                "patch": {"detail_level": "concise", "token_budget": 3200},
                "evidence": [f"too_long×{too_long}"] + [agent_name(k) for k in agents],
                "agents": agents,
            }
        )

    if off_stack >= 1 and EXTRA_CHECKS["S-STACK"] not in extra_checks:
        agents = _evidence_agents(items, lambda it: "off_stack" in (it.get("issue_tags") or []))
        suggestions.append(
            {
                "id": "S-STACK",
                "title": "追加技术栈强校验",
                "priority": "high",
                "rationale": f"有 {off_stack} 条反馈指出生成内容偏离了档案声明的技术栈；在约束区追加逐项校验可直接抑制串栈。",
                "action": "在生成偏好中追加「技术栈强校验」附加检查。",
                "patch": {"extra_checks": [EXTRA_CHECKS["S-STACK"]]},
                "evidence": [f"off_stack×{off_stack}"] + [agent_name(k) for k in agents],
                "agents": agents,
            }
        )

    if diagram_error >= 1 and EXTRA_CHECKS["S-DIAGRAM"] not in extra_checks:
        agents = _evidence_agents(items, lambda it: "diagram_error" in (it.get("issue_tags") or []))
        suggestions.append(
            {
                "id": "S-DIAGRAM",
                "title": "追加图纸语法与异常分支检查",
                "priority": "high",
                "rationale": f"有 {diagram_error} 条反馈涉及图纸/语法错误；追加语法校验、异常分支与证据要求，可减少生成后画不出来的情况。",
                "action": "追加「图纸语法强校验」附加检查。",
                "patch": {"extra_checks": [EXTRA_CHECKS["S-DIAGRAM"]]},
                "evidence": [f"diagram_error×{diagram_error}"] + [agent_name(k) for k in agents],
                "agents": agents,
            }
        )

    if short_or_missing >= 1 and too_long == 0 and detail != "detailed":
        agents = _evidence_agents(
            items,
            lambda it: "missing_detail" in (it.get("issue_tags") or []) or "too_short" in (it.get("issue_tags") or []),
        )
        detail_evidence: list[str] = []
        if tag_counts.get("missing_detail"):
            detail_evidence.append(f"missing_detail×{tag_counts['missing_detail']}")
        if tag_counts.get("too_short"):
            detail_evidence.append(f"too_short×{tag_counts['too_short']}")
        detail_evidence += [agent_name(k) for k in agents]
        suggestions.append(
            {
                "id": "S-DETAILED",
                "title": "默认档位切到详尽",
                "priority": "medium",
                "rationale": f"有 {short_or_missing} 条反馈指出细节不足，且没有“过长”反馈；详尽档会追加示例与扩展检查，预算约 6.8k tokens。",
                "action": "将生成偏好切换为「详尽」，预算 6800 tokens。",
                "patch": {"detail_level": "detailed", "token_budget": 6800},
                "evidence": detail_evidence,
                "agents": agents,
            }
        )

    frontend_detail = any(
        item.get("agent_key") == "frontend"
        and ("missing_detail" in (item.get("issue_tags") or []) or "too_short" in (item.get("issue_tags") or []))
        for item in items
    )
    if frontend_detail and EXTRA_CHECKS["S-FRONTEND-STATE"] not in extra_checks:
        agents = ["frontend"]
        count = sum(
            1
            for item in items
            if item.get("agent_key") == "frontend"
            and ("missing_detail" in (item.get("issue_tags") or []) or "too_short" in (item.get("issue_tags") or []))
        )
        suggestions.append(
            {
                "id": "S-FRONTEND-STATE",
                "title": "补齐前端空态 / 错误态检查",
                "priority": "medium",
                "rationale": "前端反馈多次指向细节缺失；空态、加载态、错误态与边界输入是最容易漏掉的交付面，适合用附加检查固化。",
                "action": "追加「前端状态完备性」附加检查。",
                "patch": {"extra_checks": [EXTRA_CHECKS["S-FRONTEND-STATE"]]},
                "evidence": [f"missing_detail×{count}", "A06 前端开发 Agent"],
                "agents": agents,
            }
        )

    if rubric_issue >= 1 and EXTRA_CHECKS["S-RUBRIC"] not in extra_checks:
        agents = _evidence_agents(
            items,
            lambda it: "missing_rubric" in (it.get("issue_tags") or []) or "unclear_output" in (it.get("issue_tags") or []),
        )
        evidence = []
        if tag_counts.get("missing_rubric"):
            evidence.append(f"missing_rubric×{tag_counts['missing_rubric']}")
        if tag_counts.get("unclear_output"):
            evidence.append(f"unclear_output×{tag_counts['unclear_output']}")
        evidence += [agent_name(k) for k in agents]
        suggestions.append(
            {
                "id": "S-RUBRIC",
                "title": "追加评分点与追溯矩阵检查",
                "priority": "medium",
                "rationale": f"有 {rubric_issue} 条反馈涉及评分点或输出格式；用逐条回应与追溯矩阵把课程要求固化进每条提示词。",
                "action": "追加「评分点对齐」附加检查。",
                "patch": {"extra_checks": [EXTRA_CHECKS["S-RUBRIC"]]},
                "evidence": evidence,
                "agents": agents,
            }
        )

    suggestions.sort(key=lambda item: ({"high": 0, "medium": 1, "low": 2}.get(item["priority"], 9), SUGGESTION_ORDER.index(item["id"])))
    return suggestions


def build_feedback_summary(items: list[dict], settings: dict | None = None) -> dict:
    """反馈条目（最新在前）→ 摘要 + 建议。"""
    settings = normalize_settings(None, settings) if settings else dict(DEFAULT_SETTINGS)
    count = len(items)
    avg_rating = round(sum(item["rating"] for item in items) / count, 2) if count else 0.0
    outcomes = {item["value"]: 0 for item in registry.FEEDBACK_OUTCOMES}
    tags: dict[str, int] = {}
    groups: dict[str, list[dict]] = {}
    for item in items:
        outcomes[item["outcome"]] = outcomes.get(item["outcome"], 0) + 1
        for tag in item.get("issue_tags") or []:
            tags[tag] = tags.get(tag, 0) + 1
        groups.setdefault(item["agent_key"], []).append(item)

    by_agent = []
    for key in sorted(groups, key=_agent_order_index):
        group = groups[key]
        tag_counts: dict[str, int] = {}
        for item in group:
            for tag in item.get("issue_tags") or []:
                tag_counts[tag] = tag_counts.get(tag, 0) + 1
        top_tags = sorted(tag_counts, key=lambda tag: (-tag_counts[tag], tag))[:3]
        agent = registry.AGENTS.get(key, {})
        by_agent.append(
            {
                "agent_key": key,
                "agent_id": agent.get("id", ""),
                "agent_name": agent.get("name", key),
                "count": len(group),
                "avg_rating": round(sum(item["rating"] for item in group) / len(group), 2),
                "top_tags": top_tags,
            }
        )
    by_agent.sort(key=lambda item: (-item["count"], _agent_order_index(item["agent_key"])))

    public_items = [feedback_item_public(item) for item in items]
    return {
        "count": count,
        "avg_rating": avg_rating,
        "outcomes": outcomes,
        "tags": tags,
        "by_agent": by_agent,
        "items": public_items[:8],
        "suggestions": compute_suggestions(items, settings),
    }


def feedback_signature(items: list[dict]) -> str:
    """A13 反馈上下文指纹：覆盖全部反馈条目（不只摘要里的 8 条）。"""
    digest = [
        {
            "id": item["id"],
            "agent_key": item["agent_key"],
            "rating": item["rating"],
            "outcome": item["outcome"],
            "issue_tags": sorted(item.get("issue_tags") or []),
            "comment": item.get("comment", ""),
            "prompt_version": item.get("prompt_version"),
            "created_at": item["created_at"],
        }
        for item in items
    ]
    return sha256_text(canonical_json(digest))[:16]


def apply_suggestion_patches(selected: list[dict], settings: dict) -> dict:
    """合并多条建议的 patch → 新 settings（不落库）。"""
    next_settings = dict(settings)
    extra = list(next_settings.get("extra_checks") or [])
    detail_from_patch: str | None = None
    budget_from_patch: int | None = None
    include_examples: bool | None = None
    for suggestion in selected:
        patch = suggestion.get("patch") or {}
        if "detail_level" in patch and patch["detail_level"]:
            detail_from_patch = patch["detail_level"]
        if "token_budget" in patch and patch["token_budget"] is not None:
            budget_from_patch = patch["token_budget"]
        if "include_examples" in patch:
            include_examples = bool(patch["include_examples"])
        for item in patch.get("extra_checks") or []:
            if item not in extra:
                extra.append(item)
    if detail_from_patch:
        next_settings["detail_level"] = detail_from_patch
        next_settings["token_budget"] = registry.DETAIL_BUDGETS.get(detail_from_patch, next_settings.get("token_budget", 3800))
    if budget_from_patch is not None:
        next_settings["token_budget"] = budget_from_patch
    if include_examples is not None:
        next_settings["include_examples"] = include_examples
    next_settings["extra_checks"] = extra
    return normalize_settings(next_settings, base=None)


__all__ = [
    "TEXT_LIMITS",
    "DEFAULT_SETTINGS",
    "EXTRA_CHECKS",
    "validate_data",
    "normalize_settings",
    "settings_sig",
    "masked_project",
    "mask_short",
    "field_impact_map",
    "impacted_keys",
    "build_impact",
    "diff_fields",
    "summarize_change",
    "event_public",
    "feedback_item_public",
    "compute_suggestions",
    "build_feedback_summary",
    "feedback_signature",
    "apply_suggestion_patches",
]
