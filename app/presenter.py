"""对外聚合视图：把 store 原始数据 + compiler 编译上下文整理为 API 契约结构。

本模块只做「读」与「呈现」，不写入数据库、不调用大模型；所有对外展示的
项目字段、变更内容、反馈内容均已脱敏。原始敏感数据仅保留在 SQLite 中。
"""

from __future__ import annotations

from typing import Any

from . import agent_tools
from . import ai as ai_module
from . import compiler as compiler_module
from . import errors, prompt_cache, registry, runtime, services, validator
from .content.common import build_cache_prefix
from .engine import diagrams as diagrams_engine
from .store import now_iso

NAV_ORDER = ["overview", "canvas", "pipeline", "diagrams", "evm", "changes", "feedback", "runs", "profile"]

V3_NAV = [
    ("overview", "工作台"),
    ("canvas", "项目画布"),
    ("pipeline", "提示词流水线"),
    ("diagrams", "图纸工坊"),
    ("evm", "挣值体检"),
    ("changes", "变更感知"),
    ("feedback", "反馈迭代"),
    ("runs", "运行记录"),
    ("profile", "项目档案"),
    ("community", "社区"),
    ("account", "钱包与密钥"),
    ("admin", "管理后台"),
]

HEALTH_LABELS = {"good": "健康", "watch": "关注", "risk": "风险", "unknown": "待评估"}


# ---------------------------------------------------------------------------
# 元数据
# ---------------------------------------------------------------------------
def meta(*, auth_info: dict[str, Any] | None = None, self_user: dict[str, Any] | None = None) -> dict[str, Any]:
    """GET /api/meta：registry 元数据 + 影响面 + AI 状态 + 默认偏好 + v2/v3 扩展。

    ``auth_info`` / ``self_user`` 由 server 根据当前 Cookie 会话注入；未登录时
    ``self`` 为 None，``auth`` 仍返回登录方式与 CSRF 占位，保证登录页可用。
    """
    payload = registry.meta_payload()
    payload["field_impact"] = services.field_impact_map()
    ai_info = ai_module.public_info()
    payload["ai"] = ai_info
    payload["defaults"] = {"settings": dict(registry.SETTINGS_DEFAULTS)}
    payload["demo_reset_available"] = True
    # v2：每个 Agent 的工具链与知识输入
    payload["agents"] = [
        {
            **agent,
            "tools": agent_tools.agent_tools_meta(agent["key"]),
            "knowledge": agent_tools.agent_knowledge_meta(agent["key"]),
        }
        for agent in payload.get("agents") or []
    ]
    payload["edges"] = agent_tools.edges()
    payload["assistant"] = {
        "name": "工坊 Agent",
        "short_name": "小工",
        "engine": "llm" if ai_info.get("enabled") else "deterministic",
        "model": ai_info.get("model"),
        "notice": "低风险自动执行 · 中风险先确认 · 敏感原文不出本机",
        "examples": ["现在最该做什么？", "如果预算改成 6800 会怎样？", "把预算改成 6800", "重算受影响提示词"],
        "tools": agent_tools.assistant_tools_meta(),
        "hold_policy": "低风险自动执行，中风险先确认",
    }
    payload["run_kinds"] = [{"key": key, "label": label} for key, label in runtime.KINDS.items()]
    payload["run_triggers"] = [{"key": key, "label": label} for key, label in runtime.TRIGGERS.items()]
    payload["run_statuses"] = [{"key": key, "label": label} for key, label in runtime.RUN_STATUS_LABELS.items()]
    payload["canvas"] = {**agent_tools.edge_stats(), "nav": list(NAV_ORDER)}
    payload["tool_defs"] = agent_tools.tool_defs()
    # v3：登录态、导航与功能开关（公开可读；不泄露任何用户敏感字段）
    if auth_info is None:
        try:
            from . import auth as auth_module

            auth_info = {
                "required": True,
                "authenticated": False,
                "sandbox": auth_module.sandbox_enabled(),
                "csrf_token": None,
                "login_methods": ["password", "code", "oauth"],
                "oauth_providers": auth_module.oauth_providers_config(),
            }
        except Exception:  # noqa: BLE001 - 元数据接口不因认证模块异常而失败
            auth_info = {
                "required": True,
                "authenticated": False,
                "sandbox": False,
                "csrf_token": None,
                "login_methods": ["password", "code", "oauth"],
                "oauth_providers": [],
            }
    payload["auth"] = auth_info
    payload["self"] = self_user or None
    payload["nav"] = [
        {"key": key, "label": label, "hash": f"#/{key}"} for key, label in V3_NAV
    ]
    payload["features"] = {
        "doc_intake": True,
        "ai_execution": True,
        "community": True,
        "billing": True,
        "prompt_cache": True,
    }
    payload["cache"] = {
        "layout": prompt_cache.CACHE_LAYOUT,
        "heading": prompt_cache.CACHE_PREFIX_HEADING,
        "marker": "<!-- ZC-CACHE key=... prefix_tokens=... hash=... -->",
        "shared_fields": list(prompt_cache.SHARED_FIELDS),
        "shared_field_labels": [
            registry.FIELD_LABELS.get(field, field) for field in prompt_cache.SHARED_FIELDS
        ],
        "agents": len(registry.AGENT_ORDER),
        "notice": "同项目共享快照不变时，13 条提示词共用逐字相同的文首前缀；切档与重生成仍可复用，易变信息后置",
        "savings_note": "第 1 条完整 prefill，后续每条可复用前缀；实际命中以模型返回的缓存 token 为准",
    }
    return payload


def ai_public() -> dict[str, Any]:
    return ai_module.public_info()


# ---------------------------------------------------------------------------
# 基础加载
# ---------------------------------------------------------------------------
def _raw_project(store, project_id: str) -> dict[str, Any]:
    raw = store.get_project(project_id)
    if not raw:
        raise errors.not_found("项目不存在或已被删除")
    return raw


def _owner_public(store, user_id: str | None) -> dict[str, Any]:
    """项目所有者公开视图；用户行缺失时回退到演示用户，避免列表因脏数据失败。"""
    uid = user_id or "u_demo"
    try:
        from . import auth as auth_module

        user = auth_module.get_user(store, uid)
        if user:
            public = auth_module.public_user(user)
            return {
                "id": public.get("id") or uid,
                "name": public.get("name") or "演示用户",
                "avatar_color": public.get("avatar_color") or "#1F5F55",
            }
    except Exception:  # noqa: BLE001 - 展示层兜底
        pass
    return {"id": uid, "name": "演示用户", "avatar_color": "#1F5F55"}


def _project_v3_fields(store, raw: dict[str, Any], viewer: dict[str, Any] | None = None) -> dict[str, Any]:
    """V3 项目归属/角色/分享/文档导入扩展字段（不修改数据库）。"""
    owner_id = raw.get("user_id") or "u_demo"
    viewer_id = None
    if isinstance(viewer, dict):
        viewer_id = viewer.get("id") or viewer.get("user_id")
    role: str | None
    if viewer_id:
        role = store.project_role(raw["id"], viewer_id)
        if not role and viewer.get("role") == "admin":
            role = "admin"
    else:
        role = "owner"
    try:
        members_count = 1 + len(store.list_project_members(raw["id"]))
    except Exception:  # noqa: BLE001
        members_count = 1

    forked_from = None
    source_id = raw.get("source_showcase_id") or ""
    source_title = raw.get("source_showcase_title") or ""
    source_author = raw.get("source_author_name") or ""
    if source_id or source_title:
        show_title = source_title
        show_author = source_author
        if source_id and (not show_title or not show_author):
            try:
                with store._lock:
                    row = store._conn.execute(
                        "SELECT title, owner_id FROM showcases WHERE id = ?", (source_id,)
                    ).fetchone()
                if row:
                    show_title = show_title or row["title"] or ""
                    if not show_author:
                        show_author = _owner_public(store, row["owner_id"]).get("name") or ""
            except Exception:  # noqa: BLE001
                pass
        forked_from = {
            "showcase_id": source_id,
            "title": show_title,
            "author_name": show_author or "未知作者",
        }

    published = None
    try:
        with store._lock:
            row = store._conn.execute(
                "SELECT id, visibility FROM showcases WHERE project_id = ? AND status = 'published' "
                "ORDER BY updated_at DESC LIMIT 1",
                (raw["id"],),
            ).fetchone()
        if row:
            published = {"showcase_id": row["id"], "visibility": row["visibility"]}
    except Exception:  # noqa: BLE001
        pass

    source_doc = raw.get("source_doc") or {}
    from_doc = None
    if isinstance(source_doc, dict) and source_doc.get("filename"):
        from_doc = {"filename": source_doc.get("filename", ""), "format": source_doc.get("format", "")}

    return {
        "owner": _owner_public(store, owner_id),
        "role": role,
        "members_count": members_count,
        "forked_from": forked_from,
        "published": published,
        "from_doc": from_doc,
    }


def _agent_meta_map() -> dict[str, dict[str, Any]]:
    return {agent["key"]: agent for agent in registry.meta_payload()["agents"]}


def _stage_brief(stage: dict[str, Any]) -> dict[str, Any]:
    return {
        "no": stage.get("no"),
        "key": stage.get("key"),
        "label": stage.get("label"),
        "verb": stage.get("verb"),
    }


# ---------------------------------------------------------------------------
# stale 计算：重算上下文指纹 + 生成元信息，给出可读原因
# ---------------------------------------------------------------------------
def _stale_reasons(
    record: dict[str, Any],
    agent_key: str,
    prompt: dict[str, Any],
    prepared: dict[str, Any],
    comp: compiler_module.Compiler,
    settings: dict[str, Any],
) -> list[str]:
    agent = registry.AGENTS[agent_key]
    reasons: list[str] = []

    # 说明：metadata_version 只记录生成时的档案版本，不直接作为陈旧依据；
    # 是否陈旧由“生成偏好 / 上游版本 / 上下文指纹”共同判定，避免把未受影响的
    # 提示词（如只改预算时的 A01/A02）误报为 stale。

    # 1) 生成偏好变化
    meta = prompt.get("generation_meta") or {}
    gen_settings = meta.get("settings") if isinstance(meta, dict) else None
    if isinstance(gen_settings, dict) and gen_settings:
        if services.settings_sig(gen_settings) != services.settings_sig(settings):
            reasons.append("生成偏好已变化")
    else:
        if (
            prompt.get("detail") != settings.get("detail_level")
            or int(prompt.get("budget") or 0) != int(settings.get("token_budget") or 0)
        ):
            reasons.append("生成偏好已变化")

    # 2b) 提示词版式升级（V3.1：新增共享缓存前缀；旧版提示词需重生成一次）
    gen_cache = meta.get("cache") if isinstance(meta, dict) else None
    if not isinstance(gen_cache, dict) or gen_cache.get("layout") != prompt_cache.CACHE_LAYOUT:
        reasons.append("提示词版式已升级（新增共享缓存前缀），建议重新生成")

    # 3) 上游版本变化
    try:
        current_upstream = comp.upstream_versions(record["id"], agent_key)
    except Exception:  # noqa: BLE001 - 陈旧判断不应中断详情读取
        current_upstream = {}
    stored_upstream = meta.get("upstream_versions") if isinstance(meta, dict) else None
    if not isinstance(stored_upstream, dict):
        stored_upstream = {}
    for dep in agent.get("deps", []):
        dep_agent = registry.AGENTS[dep]
        cur = current_upstream.get(dep)
        old = stored_upstream.get(dep)
        try:
            changed = int(old or 0) != int(cur or 0)
        except (TypeError, ValueError):
            changed = True
        if changed:
            if cur:
                reasons.append(f"上游 {dep_agent['id']} {dep_agent['name']} 已升级到 v{cur}")
            else:
                reasons.append(f"上游 {dep_agent['id']} {dep_agent['name']} 尚未生成")

    # 4) 上下文指纹变化（覆盖变更闭环状态、反馈记录等）
    try:
        current_hash = comp.context_hash(
            record, agent_key, prepared=prepared, upstream_versions=current_upstream
        )
    except Exception:  # noqa: BLE001
        current_hash = ""
    if current_hash and current_hash != prompt.get("context_hash"):
        if agent_key == "feedback":
            gen_fb_sig = meta.get("feedback_sig") if isinstance(meta, dict) else None
            try:
                cur_fb_sig = services.feedback_signature(prepared.get("feedback") or [])
            except Exception:  # noqa: BLE001
                cur_fb_sig = ""
            if gen_fb_sig and gen_fb_sig != cur_fb_sig:
                reasons.append("反馈记录已变化，需重新综合反馈")
            elif not reasons:
                reasons.append("变更闭环状态或关联上下文已变化")
        elif agent_key == "change":
            reasons.append("变更记录或闭环状态已变化")
        else:
            # 尽量指出是哪些关联字段变化触发了陈旧，而不是只给泛化提示。
            agent_fields = set(agent.get("fields") or [])
            related: list[str] = []
            for event in prepared.get("changes") or []:
                for field in event.get("changed_fields") or []:
                    if field in agent_fields and field not in related:
                        related.append(field)
            if related:
                labels = "、".join(services.field_label(f) for f in related[:4])
                reasons.append(f"关联字段已变更：{labels}")
            elif not reasons:
                reasons.append("项目档案或关联上下文已变化")

    return reasons


# ---------------------------------------------------------------------------
# 分析：状态、next_action、进度、当前阶段
# ---------------------------------------------------------------------------
def _analyze(store, raw: dict[str, Any]) -> dict[str, Any]:
    project_id = raw["id"]
    prepared = compiler_module.prepare(store, raw)
    comp = compiler_module.Compiler(store)
    settings = prepared["settings"]

    raw_changes = store.list_changes(project_id)
    events = [services.event_public(change) for change in raw_changes]
    events = [event for event in events if event]
    open_event = next((event for event in events if event.get("status") == "open"), None)

    raw_prompts = {prompt["agent_key"]: prompt for prompt in store.list_current_prompts(project_id)}

    states: dict[str, dict[str, Any]] = {}
    for key in registry.AGENT_ORDER:
        agent = registry.AGENTS[key]
        missing_deps = [dep for dep in agent.get("deps", []) if dep not in raw_prompts]
        prompt = raw_prompts.get(key)
        state: dict[str, Any] = {
            "key": key,
            "missing_deps": missing_deps,
            "ready": not missing_deps,
            "stale_reasons": [],
            "stale": False,
            "prompt": None,
        }
        if prompt:
            reasons = _stale_reasons(raw, key, prompt, prepared, comp, settings)
            state["stale_reasons"] = reasons
            state["stale"] = bool(reasons)
            state["status"] = "stale" if reasons else "fresh"
            state["prompt"] = prompt
        else:
            state["status"] = "locked" if missing_deps else "ready"
        states[key] = state

    # is_next：存在 open 变更时不强调单条；否则按 ready → stale 的执行顺序选第一个
    is_next_key: str | None = None
    if not open_event:
        for key in registry.AGENT_ORDER:
            if states[key]["status"] == "ready":
                is_next_key = key
                break
        if is_next_key is None:
            for key in registry.AGENT_ORDER:
                if states[key]["status"] == "stale":
                    is_next_key = key
                    break

    # next_action：open 变更 → ready → stale → done
    next_action: dict[str, Any]
    if open_event:
        remaining = list(open_event.get("remaining") or [])
        first_key = remaining[0] if remaining else None
        first_agent = registry.AGENTS.get(first_key or "", {})
        next_action = {
            "type": "change",
            "label": "有变更待重算",
            "message": (
                f"变更单 {open_event['id']} 尚未闭环，{len(remaining)} 条提示词待重算"
                + (f"（从 {first_agent.get('id', '')} {first_agent.get('name', '')} 开始）。" if first_key else "。")
            ),
            "agent_key": first_key,
            "change_id": open_event["id"],
        }
    else:
        ready_key = next((key for key in registry.AGENT_ORDER if states[key]["status"] == "ready"), None)
        stale_key = next((key for key in registry.AGENT_ORDER if states[key]["status"] == "stale"), None)
        if ready_key:
            agent = registry.AGENTS[ready_key]
            next_action = {
                "type": "generate",
                "label": "下一步",
                "message": f"下一步建议生成 {agent['id']} {agent['name']}，上游已就绪。",
                "agent_key": ready_key,
                "change_id": None,
            }
        elif stale_key:
            agent = registry.AGENTS[stale_key]
            next_action = {
                "type": "generate",
                "label": "待重算",
                "message": f"{agent['id']} {agent['name']} 的上下文已变化，建议重新生成。",
                "agent_key": stale_key,
                "change_id": None,
            }
        else:
            next_action = {
                "type": "done",
                "label": "导出项目包",
                "message": f"{len(registry.AGENT_ORDER)} 条提示词均已生成且为最新；可体检、反馈或导出交付包。",
                "agent_key": None,
                "change_id": None,
            }

    # 当前阶段：open 变更的下一项 → 下一步 Agent → 最后一个阶段
    target_key: str | None = None
    if open_event:
        remaining = list(open_event.get("remaining") or [])
        target_key = remaining[0] if remaining else None
    elif is_next_key:
        target_key = is_next_key
    if target_key and target_key in registry.AGENTS:
        current_stage = registry.STAGES_BY_KEY[registry.AGENTS[target_key]["stage"]]
    else:
        current_stage = registry.STAGES[-1]

    # 进度
    counts = {"generated": 0, "total": len(registry.AGENT_ORDER), "stale": 0, "fresh": 0, "ready": 0, "locked": 0}
    for key in registry.AGENT_ORDER:
        status = states[key]["status"]
        if status in ("fresh", "stale"):
            counts["generated"] += 1
        counts[status] = counts.get(status, 0) + 1
    counts["percent"] = round((counts["generated"] / counts["total"]) * 100) if counts["total"] else 0

    stage_progress: list[dict[str, Any]] = []
    for stage in registry.STAGES:
        keys = list(stage.get("agents") or [])
        generated = sum(1 for key in keys if states[key]["status"] in ("fresh", "stale"))
        stale = sum(1 for key in keys if states[key]["status"] == "stale")
        total = len(keys)
        percent = round((generated / total) * 100) if total else 0
        if total and generated == total and stale == 0:
            status = "done"
        elif generated:
            status = "active"
        else:
            status = "pending"
        stage_progress.append(
            {"key": stage["key"], "generated": generated, "total": total, "percent": percent, "status": status}
        )
    counts["stage_progress"] = stage_progress

    return {
        "raw": raw,
        "prepared": prepared,
        "compiler": comp,
        "settings": settings,
        "events": events,
        "open_event": open_event,
        "states": states,
        "is_next_key": is_next_key,
        "next_action": next_action,
        "current_stage": current_stage,
        "progress": counts,
        "raw_prompts": raw_prompts,
    }


# ---------------------------------------------------------------------------
# 项目摘要
# ---------------------------------------------------------------------------
def _evm_brief(evm: dict[str, Any]) -> dict[str, Any]:
    evm = evm or {}
    health = evm.get("health", "unknown")
    return {
        "spi": evm.get("spi"),
        "cpi": evm.get("cpi"),
        "health": health,
        "health_label": evm.get("health_label") or HEALTH_LABELS.get(health, "待评估"),
        "status_label": evm.get("status_label") or "",
        "eac": evm.get("eac"),
        "vac": evm.get("vac"),
    }


def _latest_change_brief(events: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not events:
        return None
    latest = events[0]
    return {
        "id": latest.get("id"),
        "status": latest.get("status"),
        "created_at": latest.get("created_at"),
        "summary": latest.get("summary", ""),
    }


def project_summary(
    store,
    raw: dict[str, Any] | None = None,
    *,
    project_id: str | None = None,
    viewer: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if raw is None:
        raw = _raw_project(store, project_id or "")
    analysis = _analyze(store, raw)
    prepared = analysis["prepared"]
    safe = prepared["safe"]
    settings = prepared["settings"]
    feedback = analysis["feedback_summary"] if "feedback_summary" in analysis else prepared["feedback_summary"]
    masking = prepared["masking"]
    v3 = _project_v3_fields(store, raw, viewer)

    return {
        "id": raw["id"],
        "code": raw.get("code", ""),
        "name": safe.get("name", ""),
        "project_type": safe.get("project_type", ""),
        "project_type_label": registry.option_label("project_type", safe.get("project_type", "")),
        "course_profile": safe.get("course_profile", ""),
        "course_profile_label": registry.option_label("course_profile", safe.get("course_profile", "")),
        "progress": analysis["progress"],
        "stage": _stage_brief(analysis["current_stage"]),
        "open_changes": 1 if analysis["open_event"] else 0,
        "latest_change": _latest_change_brief(analysis["events"]),
        "evm": _evm_brief(prepared["evm"]),
        "feedback": {"count": feedback.get("count", 0), "avg_rating": feedback.get("avg_rating", 0.0)},
        "masking": {"count": masking.get("count", 0), "has_sensitive": bool(masking.get("has_sensitive", False))},
        "created_at": raw.get("created_at"),
        "updated_at": raw.get("updated_at"),
        "settings": settings,
        "owner": v3["owner"],
        "role": v3["role"],
        "forked_from": v3["forked_from"],
        "published": v3["published"],
    }


def list_projects(store, viewer: dict[str, Any] | None = None) -> dict[str, Any]:
    if isinstance(viewer, dict) and (viewer.get("id") or viewer.get("user_id")):
        raw_projects = store.list_accessible_projects(
            viewer.get("id") or viewer.get("user_id"), include_all=viewer.get("role") == "admin"
        )
    else:
        raw_projects = store.list_projects()
    summaries = [project_summary(store, raw, viewer=viewer) for raw in raw_projects]
    summaries.sort(key=lambda item: item.get("updated_at") or "", reverse=True)
    # V3 契约用 items；保留 projects 兼容 V2 调用方与旧测试。
    return {"items": summaries, "projects": summaries}


# ---------------------------------------------------------------------------
# 项目详情
# ---------------------------------------------------------------------------
def _prompt_cache_info(prompt: dict[str, Any]) -> dict[str, Any] | None:
    """取提示词生成时记录的共享缓存前缀信息（旧版提示词返回 None）。"""
    meta = prompt.get("generation_meta") or {}
    cache = (meta.get("cache") if isinstance(meta, dict) else None) or prompt.get("cache")
    if not isinstance(cache, dict) or not cache.get("key"):
        return None
    return {
        "layout": cache.get("layout", prompt_cache.CACHE_LAYOUT),
        "key": cache.get("key"),
        "prefix_hash": cache.get("prefix_hash"),
        "prefix_tokens": int(cache.get("prefix_tokens") or 0),
        "prefix_chars": int(cache.get("prefix_chars") or 0),
        "cacheable": bool(cache.get("cacheable", True)),
        "shared_fields": list(cache.get("shared_fields") or prompt_cache.SHARED_FIELDS),
        "detail": cache.get("detail"),
    }


def _prompt_public(prompt: dict[str, Any], *, stale: bool, stale_reasons: list[str], is_current: bool = True) -> dict[str, Any]:
    return {
        "version": prompt.get("version"),
        "detail": prompt.get("detail", ""),
        "detail_label": prompt.get("detail_label", ""),
        "tokens": prompt.get("tokens", 0),
        "budget": prompt.get("budget", 0),
        "quality": validator.quality_brief(prompt.get("quality")),
        "stale": bool(stale),
        "stale_reasons": list(stale_reasons) if stale else [],
        "generated_at": prompt.get("created_at"),
        "metadata_version": prompt.get("metadata_version"),
        "source": prompt.get("source") or {},
        "context_hash": prompt.get("context_hash", ""),
        "fingerprint": prompt.get("fingerprint", ""),
        "change_id": prompt.get("change_id"),
        "is_current": bool(is_current),
        "cache": _prompt_cache_info(prompt),
    }


def _agent_detail(
    base: dict[str, Any],
    state: dict[str, Any],
    *,
    is_next: bool,
) -> dict[str, Any]:
    out = dict(base)
    out.update(
        {
            "ready": bool(state["ready"]),
            "missing_deps": list(state["missing_deps"]),
            "is_next": bool(is_next),
            "status": state["status"],
            "stale_reasons": list(state["stale_reasons"]),
            "tools": agent_tools.agent_tools_meta(base["key"]),
            "knowledge": agent_tools.agent_knowledge_meta(base["key"]),
            "prompt": (
                _prompt_public(
                    state["prompt"],
                    stale=state["stale"],
                    stale_reasons=state["stale_reasons"],
                )
                if state["prompt"]
                else None
            ),
        }
    )
    return out


def _cache_view(store, raw: dict[str, Any], prepared: dict[str, Any], analysis: dict[str, Any], comp) -> dict[str, Any]:
    """项目级缓存命中摘要：期望前缀 + 13 条提示词的复用情况。

    - 期望前缀：按当前项目共享字段实时渲染（与生成时同一确定性函数；切档不影响前缀）；
    - aligned：已生成提示词中，文首前缀与当前期望键一致的条数（可直接复用）；
    - saved_tokens / saved_ratio：按缓存前缀口径估算的“第 2 条起可复用”输入 token；
    - prompts：逐条列出键、前缀 token、是否对齐、是否 stale，供画布/流水线展示。
    """
    detail = prepared["settings"]["detail_level"]
    expected: dict[str, Any] | None = None
    try:
        ctx, _ = comp.build_context(raw, "privacy", version=1, prepared=prepared)
        expected_text, expected = build_cache_prefix(ctx)
        expected = dict(expected, prefix_chars=len(expected_text))
    except Exception:  # noqa: BLE001 - 缓存摘要失败不影响详情读取
        expected = None

    expected_key = expected.get("key", "") if expected else ""
    prompts: list[dict[str, Any]] = []
    total_tokens = 0
    generated = 0
    aligned = 0
    for key in registry.AGENT_ORDER:
        agent = registry.AGENTS[key]
        state = analysis["states"].get(key) or {}
        prompt = state.get("prompt")
        parsed = prompt_cache.parse_cache_prefix(prompt.get("text", "")) if prompt else None
        matches = bool(expected_key and parsed and parsed.get("at_start") and parsed.get("key") == expected_key)
        item = {
            "agent_key": key,
            "agent_id": agent.get("id", ""),
            "agent_name": agent.get("name", key),
            "generated": bool(prompt),
            "key": parsed.get("key") if parsed else None,
            "prefix_hash": parsed.get("prefix_hash") if parsed else None,
            "prefix_tokens": int(parsed.get("prefix_tokens") or 0) if parsed else 0,
            "prefix_chars": int(parsed.get("prefix_chars") or 0) if parsed else 0,
            "matches": matches,
            "stale": bool(state.get("stale")),
            "version": prompt.get("version") if prompt else None,
        }
        prompts.append(item)
        if prompt:
            generated += 1
            total_tokens += int(prompt.get("tokens") or 0)
            if matches:
                aligned += 1

    summary = prompt_cache.cache_summary(
        key=expected_key,
        prefix_hash=expected.get("prefix_hash", "") if expected else "",
        prefix_tokens=int(expected.get("prefix_tokens") or 0) if expected else 0,
        total_tokens=total_tokens,
        agents=len(registry.AGENT_ORDER),
        detail=detail,
        ready=generated,
        aligned=aligned,
        shared_fields=list(prompt_cache.SHARED_FIELDS),
    )
    summary.update(
        {
            "aligned": aligned,
            "prompts": prompts,
            "expected": {
                "key": expected_key,
                "prefix_hash": expected.get("prefix_hash", "") if expected else "",
                "prefix_tokens": int(expected.get("prefix_tokens") or 0) if expected else 0,
                "prefix_chars": int(expected.get("prefix_chars") or 0) if expected else 0,
            },
            "active": bool(generated),
            "notice": "前缀逐字相同才能命中缓存；共享字段或脱敏摘要变化会换新键；切换档位只重算正文，共享前缀继续复用",
        }
    )
    return summary


def project_detail(store, project_id: str, viewer: dict[str, Any] | None = None) -> dict[str, Any]:
    raw = _raw_project(store, project_id)
    analysis = _analyze(store, raw)
    prepared = analysis["prepared"]
    safe = prepared["safe"]
    report = prepared["masking"]
    settings = prepared["settings"]
    v3 = _project_v3_fields(store, raw, viewer)

    data = {field: safe.get(field) for field in registry.PROJECT_META_FIELDS if field in safe}
    project = {
        "id": raw["id"],
        "code": raw.get("code", ""),
        "data": data,
        "settings": settings,
        "metadata_version": raw.get("metadata_version", 1),
        "masking": report,
        "created_at": raw.get("created_at"),
        "updated_at": raw.get("updated_at"),
    }

    base_agents = _agent_meta_map()
    states = analysis["states"]
    stages: list[dict[str, Any]] = []
    for stage in registry.STAGES:
        keys = list(stage.get("agents") or [])
        agents: list[dict[str, Any]] = []
        stats = {"total": len(keys), "generated": 0, "fresh": 0, "stale": 0, "ready": 0, "locked": 0}
        for key in keys:
            state = states[key]
            status = state["status"]
            if status in ("fresh", "stale"):
                stats["generated"] += 1
            stats[status] = stats.get(status, 0) + 1
            base = base_agents.get(key) or {k: v for k, v in registry.AGENTS[key].items() if not k.startswith("_")}
            agents.append(_agent_detail(base, state, is_next=(key == analysis["is_next_key"])))
        stats["percent"] = round((stats["generated"] / stats["total"]) * 100) if stats["total"] else 0
        stages.append(
            {
                "key": stage["key"],
                "no": stage.get("no"),
                "verb": stage.get("verb"),
                "label": stage.get("label"),
                "english": stage.get("english"),
                "subtitle": stage.get("subtitle"),
                "description": stage.get("description"),
                "stats": stats,
                "agents": agents,
            }
        )

    events = analysis["events"]
    feedback_summary = prepared["feedback_summary"]
    cache_view = _cache_view(store, raw, prepared, analysis, compiler_module.Compiler(store))
    return {
        "project": project,
        "stages": stages,
        "cache": cache_view,
        "progress": analysis["progress"],
        "evm": prepared["evm"],
        "changes": {
            "count": len(events),
            "latest": events[0] if events else None,
            "open": analysis["open_event"],
        },
        "feedback": feedback_summary,
        "ai": ai_module.public_info(),
        "next_action": analysis["next_action"],
        "generated_at": now_iso(),
        # V3：归属、角色、分享与文档导入（顶层字段，与 project/stages 并列）
        "owner": v3["owner"],
        "role": v3["role"],
        "members_count": v3["members_count"],
        "forked_from": v3["forked_from"],
        "published": v3["published"],
        "from_doc": v3["from_doc"],
    }


# ---------------------------------------------------------------------------
# 单条提示词 / 版本历史
# ---------------------------------------------------------------------------
def _ensure_agent(agent_key: str) -> dict[str, Any]:
    agent = registry.AGENTS.get(agent_key)
    if not agent:
        raise errors.ApiError("AGENT_UNKNOWN", f"未知 Agent：{agent_key}", 404)
    return agent


def _prompt_upstream(store, project_id: str, agent_key: str, comp: compiler_module.Compiler) -> dict[str, Any]:
    agent = registry.AGENTS[agent_key]
    try:
        versions = comp.upstream_versions(project_id, agent_key)
    except Exception:  # noqa: BLE001
        versions = {}
    upstream: dict[str, Any] = {}
    for dep in agent.get("deps", []):
        dep_agent = registry.AGENTS[dep]
        upstream[dep] = {
            "version": versions.get(dep),
            "title": f"{dep_agent['id']} {dep_agent['name']}",
        }
    return upstream


def prompt_record(store, project_id: str, agent_key: str, version: int | None = None) -> dict[str, Any]:
    """当前提示词（version=None）或指定历史版本的完整记录。"""
    raw = _raw_project(store, project_id)
    agent = _ensure_agent(agent_key)
    prepared = compiler_module.prepare(store, raw)
    comp = compiler_module.Compiler(store)
    settings = prepared["settings"]

    history = store.list_prompt_versions(project_id, agent_key)
    current = store.get_current_prompt(project_id, agent_key)
    if version is None:
        prompt = current
        if not prompt:
            raise errors.ApiError(
                "PROMPT_NOT_GENERATED",
                f"请先生成 {agent['id']} {agent['name']} 的提示词",
                404,
                {"agent_key": agent_key},
            )
    else:
        prompt = store.get_prompt_version(project_id, agent_key, version)
        if not prompt:
            raise errors.ApiError("NOT_FOUND", f"未找到 {agent['id']} {agent['name']} 的 v{version} 历史版本", 404)

    reasons = _stale_reasons(raw, agent_key, prompt, prepared, comp, settings)
    is_current = bool(current and current.get("version") == prompt.get("version"))
    stage = registry.STAGES_BY_KEY[agent["stage"]]
    return {
        "agent_key": agent_key,
        "agent_id": agent["id"],
        "agent_name": agent["name"],
        "stage": {"key": stage["key"], "no": stage.get("no"), "verb": stage.get("verb"), "label": stage.get("label")},
        "text": prompt.get("text", ""),
        "tokens": prompt.get("tokens", 0),
        "budget": prompt.get("budget", 0),
        "detail": prompt.get("detail", ""),
        "detail_label": prompt.get("detail_label", ""),
        "version": prompt.get("version"),
        "context_hash": prompt.get("context_hash", ""),
        "fingerprint": prompt.get("fingerprint", ""),
        "metadata_version": prompt.get("metadata_version"),
        "quality": prompt.get("quality") or {},
        "stale": bool(reasons),
        "stale_reasons": reasons,
        "generated_at": prompt.get("created_at"),
        "updated_at": prompt.get("created_at"),
        "source": prompt.get("source") or {},
        "upstream": _prompt_upstream(store, project_id, agent_key, comp),
        "change_id": prompt.get("change_id"),
        "history_count": len(history),
        "is_current": is_current,
        "cache": _prompt_cache_info(prompt),
    }


def prompt_history(store, project_id: str, agent_key: str) -> dict[str, Any]:
    _raw_project(store, project_id)
    agent = _ensure_agent(agent_key)
    items = []
    for item in store.list_prompt_versions(project_id, agent_key):
        items.append(
            {
                "version": item.get("version"),
                "detail": item.get("detail", ""),
                "detail_label": item.get("detail_label", ""),
                "tokens": item.get("tokens", 0),
                "budget": item.get("budget", 0),
                "created_at": item.get("created_at"),
                "source": item.get("source") or {},
                "quality": item.get("quality") or validator.quality_brief(None),
                "change_id": item.get("change_id"),
                "is_current": bool(item.get("is_current")),
            }
        )
    return {"agent_key": agent_key, "items": items}


# ---------------------------------------------------------------------------
# 变更 / 反馈 / 图纸
# ---------------------------------------------------------------------------
def changes_view(store, project_id: str) -> dict[str, Any]:
    raw = _raw_project(store, project_id)
    events = [services.event_public(change) for change in store.list_changes(raw["id"])]
    events = [event for event in events if event]
    open_event = next((event for event in events if event.get("status") == "open"), None)
    return {
        "project_id": raw["id"],
        "changes": events,
        "open_change": open_event,
        "impact_rules": services.field_impact_map(),
    }


def feedback_view(store, project_id: str) -> dict[str, Any]:
    raw = _raw_project(store, project_id)
    prepared = compiler_module.prepare(store, raw)
    safe_items = prepared["feedback"]
    items = [services.feedback_item_public(item) for item in safe_items]
    return {
        "items": items,
        "summary": prepared["feedback_summary"],
        "settings": prepared["settings"],
    }


def diagrams_view(store, project_id: str) -> dict[str, Any]:
    raw = _raw_project(store, project_id)
    prepared = compiler_module.prepare(store, raw)
    safe = prepared["safe"]
    try:
        built = diagrams_engine.build_diagrams(safe)
    except Exception as exc:  # noqa: BLE001 - 图纸引擎内部异常转为可展示错误
        raise errors.ApiError("INTERNAL", f"图纸生成失败：{exc}", 500) from exc
    return {
        "project_id": raw["id"],
        "generated_at": now_iso(),
        "source": "deterministic",
        "tool": "both",
        "stacks": {
            "frontend": registry.option_label("frontend_stack", safe.get("frontend_stack", "")),
            "backend": registry.option_label("backend_stack", safe.get("backend_stack", "")),
            "database": registry.option_label("database", safe.get("database", "")),
        },
        "diagrams": built,
    }


def diagram_drawio(store, project_id: str, diagram_key: str) -> tuple[str, str]:
    """返回单张 DrawIO 的 (xml, filename)。"""
    view = diagrams_view(store, project_id)
    for diagram in view["diagrams"]:
        if diagram.get("key") == diagram_key:
            return diagram.get("drawio", ""), diagram.get("drawio_filename", f"{diagram_key}.drawio")
    raise errors.ApiError("NOT_FOUND", f"未找到图纸：{diagram_key}", 404)


# ---------------------------------------------------------------------------
# v2：编排画布 / 运行记录 / 工坊 Agent
# ---------------------------------------------------------------------------
def _video_brief(prompt: dict[str, Any] | None) -> dict[str, Any] | None:
    if not prompt:
        return None
    return {
        "version": prompt.get("version"),
        "tokens": prompt.get("tokens", 0),
        "budget": prompt.get("budget", 0),
        "detail": prompt.get("detail", ""),
        "detail_label": prompt.get("detail_label", ""),
        "generated_at": prompt.get("generated_at") or prompt.get("created_at"),
        "source": prompt.get("source") or {},
        "quality": validator.quality_brief(prompt.get("quality")),
    }


def canvas_view(store, project_id: str) -> dict[str, Any]:
    """GET /api/projects/{id}/canvas：DAG 画布数据（不含提示词正文）。"""
    raw = _raw_project(store, project_id)
    analysis = _analyze(store, raw)
    prepared = analysis["prepared"]
    safe = prepared["safe"]
    settings = prepared["settings"]
    states = analysis["states"]
    events = analysis["events"]
    base_agents = _agent_meta_map()
    dependents_map: dict[str, list[str]] = {key: [] for key in registry.AGENT_ORDER}
    for other in registry.AGENT_ORDER:
        for dep in registry.AGENTS[other].get("deps", []):
            if dep in dependents_map:
                dependents_map[dep].append(other)

    stages: list[dict[str, Any]] = []
    for stage in registry.STAGES:
        keys = list(stage.get("agents") or [])
        agents: list[dict[str, Any]] = []
        stats = {"total": len(keys), "generated": 0, "fresh": 0, "stale": 0, "ready": 0, "locked": 0}
        for key in keys:
            state = states[key]
            status = state["status"]
            if status in ("fresh", "stale"):
                stats["generated"] += 1
            stats[status] = stats.get(status, 0) + 1
            base = base_agents.get(key) or {k: v for k, v in registry.AGENTS[key].items() if not k.startswith("_")}
            agents.append(
                {
                    "key": key,
                    "id": base.get("id", ""),
                    "name": base.get("name", key),
                    "glyph": base.get("glyph", ""),
                    "en": base.get("en", ""),
                    "role": base.get("role", ""),
                    "tagline": base.get("tagline", ""),
                    "stage": stage.get("key"),
                    "stage_label": stage.get("label"),
                    "stage_verb": stage.get("verb"),
                    "status": status,
                    "is_next": key == analysis["is_next_key"],
                    "deps": list(registry.AGENTS[key].get("deps") or []),
                    "dependents": dependents_map.get(key, []),
                    "missing_deps": list(state["missing_deps"]),
                    "stale_reasons": list(state["stale_reasons"]),
                    "prompt": _video_brief(state.get("prompt")),
                    "tools": agent_tools.agent_tools_meta(key),
                    "knowledge": agent_tools.agent_knowledge_meta(key),
                }
            )
        stats["percent"] = round((stats["generated"] / stats["total"]) * 100) if stats["total"] else 0
        stages.append(
            {
                "key": stage["key"],
                "no": stage.get("no"),
                "verb": stage.get("verb"),
                "label": stage.get("label"),
                "english": stage.get("english"),
                "subtitle": stage.get("subtitle"),
                "description": stage.get("description"),
                "stats": stats,
                "agents": agents,
            }
        )

    progress = analysis["progress"]
    next_action = analysis["next_action"]
    agent_key = next_action.get("agent_key")
    next_action_out = {
        **next_action,
        "reason": next_action.get("message") or next_action.get("reason") or "",
        "agents": [agent_key] if agent_key else [],
    }
    versions = 0
    for key in registry.AGENT_ORDER:
        try:
            versions += len(store.list_prompt_versions(raw["id"], key))
        except Exception:  # noqa: BLE001 - 画布统计不因单条历史失败
            continue
    edge_stats = agent_tools.edge_stats()
    return {
        "project_id": raw["id"],
        "code": raw.get("code", ""),
        "name": safe.get("name", ""),
        "project_type_label": registry.option_label("project_type", safe.get("project_type", "")),
        "course_profile_label": registry.option_label("course_profile", safe.get("course_profile", "")),
        "stacks": {
            "frontend": registry.option_label("frontend_stack", safe.get("frontend_stack", "")),
            "backend": registry.option_label("backend_stack", safe.get("backend_stack", "")),
            "database": registry.option_label("database", safe.get("database", "")),
        },
        "settings": settings,
        "generated_at": now_iso(),
        "progress": {
            "total": progress.get("total", 0),
            "generated": progress.get("generated", 0),
            "fresh": progress.get("fresh", 0),
            "stale": progress.get("stale", 0),
            "ready": progress.get("ready", 0),
            "locked": progress.get("locked", 0),
            "percent": progress.get("percent", 0),
        },
        "next_action": next_action_out,
        "stats": {
            "total": progress.get("total", 0),
            "generated": progress.get("generated", 0),
            "fresh": progress.get("fresh", 0),
            "stale": progress.get("stale", 0),
            "ready": progress.get("ready", 0),
            "locked": progress.get("locked", 0),
            "versions": versions,
            "edges": edge_stats["edge_count"],
            "spine": edge_stats["spine_count"],
            "extra": edge_stats["extra_count"],
        },
        "changes": {"count": len(events), "open": analysis["open_event"]},
        "stages": stages,
        "edges": agent_tools.edges(),
    }


def runs_view(
    store,
    project_id: str,
    *,
    limit: int = 20,
    kind: str | None = None,
    trigger: str | None = None,
) -> dict[str, Any]:
    """GET /api/projects/{id}/runs：运行列表（不含 steps）。"""
    raw = _raw_project(store, project_id)
    total, runs = store.list_runs(raw["id"], limit=limit, kind=kind, trigger=trigger)
    recorder = runtime.RunRecorder(store)
    return {"project_id": raw["id"], "total": total, "items": [recorder.run_public(run) for run in runs]}


def run_detail_view(store, run_id: str) -> dict[str, Any]:
    """GET /api/runs/{run_id}：运行详情（含 steps 与 tool_calls）。"""
    run = store.get_run(str(run_id or ""))
    if not run:
        raise errors.ApiError("RUN_NOT_FOUND", f"运行记录不存在：{run_id}", 404, {"run_id": run_id})
    return runtime.RunRecorder(store).run_detail(run)


def assistant_session_view(store, project_id: str) -> dict[str, Any]:
    """GET /api/assistant/session：工坊 Agent 会话（含消息与动作）。"""
    raw = _raw_project(store, project_id)
    session = store.get_assistant_session(raw["id"])
    if not session:
        return {"session": None}
    sid = session["id"]
    messages = store.list_assistant_messages(sid)
    actions = store.list_actions(raw["id"], session_id=sid)
    pending = sum(1 for action in actions if action.get("state") == "pending")
    return {
        "session": {
            **session,
            "pending_count": pending,
            "messages": messages,
            "actions": actions,
        }
    }


# ---------------------------------------------------------------------------
# 健康检查 / 演示数据摘要
# ---------------------------------------------------------------------------
def health(store) -> dict[str, Any]:
    ai_info = ai_module.public_info()
    db_ok = False
    project_count = 0
    try:
        db_ok = bool(store.ping())
        project_count = len(store.list_projects())
    except Exception:  # noqa: BLE001 - 健康检查不抛异常
        db_ok = False
    return {
        "ok": bool(db_ok),
        "app": "智程提示词工坊",
        "version": registry.APP.get("version", "1.0.0"),
        "db": "ok" if db_ok else "error",
        "projects": project_count,
        "ai": {"enabled": ai_info.get("enabled", False), "provider": ai_info.get("provider", "deterministic"), "model": ai_info.get("model")},
        "version_2": True,
        "v2": True,
        "version_3": True,
        "v3": True,
        "features": {"auth": True, "community": True, "billing": True, "intake": True, "ai_execution": True, "prompt_cache": True},
        "assistant": {
            "name": "工坊 Agent",
            "engine": "llm" if ai_info.get("enabled") else "deterministic",
        },
        "runs": True,
        "time": now_iso(),
    }
