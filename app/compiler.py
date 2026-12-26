"""上下文构建与提示词编译。

一次编译 = 脱敏项目/变更/反馈 → 计算 EVM 与反馈摘要 → 构建 BuildContext → 调用内容 Builder
→ 得到完整提示词、token 估算与上下文指纹。

上下文指纹（context_hash）决定“提示词是否过期（stale）”：
- 只包含该 Agent 实际读取的字段、生成偏好、EVM（若读取）、脱敏摘要、上游版本；
- A12 额外包含变更事件签名；A13 额外包含反馈签名；
- 不包含 metadata_version / 版本号 / 时间，避免无关变化导致误报过期。
"""

from __future__ import annotations

import hashlib
import importlib
import json
from dataclasses import dataclass
from typing import Any

from . import prompt_cache, registry, services
from .content.common import BuildContext, estimate_tokens, feedback_block
from .engine import evm as evm_engine
from .engine import masking as masking_engine
from .errors import ApiError
from .store import now_iso

CONTENT_MODULES = ("initiation", "design", "build", "assure", "retro")
EVM_FIELDS = {"planned_weeks", "elapsed_weeks", "percent_complete", "budget", "actual_cost"}
META_AGENTS = ("change", "feedback")
EXTRA_FIELD_LABELS = {
    "change_note": "变更说明",
    "change_diff": "变更字段值",
    "feedback_comment": "反馈内容",
}

_BUILDERS: dict[str, Any] | None = None


class CompileError(Exception):
    """内容 Builder 缺失或执行失败。"""


def load_builders() -> dict[str, Any]:
    """延迟加载全部内容 Builder（方便前端/测试在内容未齐时先启动服务）。"""
    global _BUILDERS
    if _BUILDERS is None:
        builders: dict[str, Any] = {}
        for module_name in CONTENT_MODULES:
            try:
                module = importlib.import_module(f".content.{module_name}", package=__package__)
            except ModuleNotFoundError as exc:
                if exc.name and exc.name.endswith(f".content.{module_name}"):
                    continue
                raise
            for key, func in (getattr(module, "BUILDERS", {}) or {}).items():
                builders[key] = func
        _BUILDERS = builders
    return _BUILDERS


def reset_builders_cache() -> None:
    global _BUILDERS
    _BUILDERS = None


def builders_available() -> set[str]:
    """当前已就绪的 Builder key 集合。"""
    return set(load_builders().keys())


# ---------------------------------------------------------------------------
# 项目 / 脱敏准备
# ---------------------------------------------------------------------------


def flatten_project(record: dict) -> dict:
    """store 的项目记录 → 扁平项目数据（id/code + data 字段）。"""
    data = record.get("data") or {}
    flat = {"id": record.get("id", ""), "code": record.get("code", "")}
    for field in registry.PROJECT_META_FIELDS:
        if field in data:
            flat[field] = data[field]
    return flat


def _collect_extra_texts(project_id: str, changes: list[dict], feedback: list[dict]) -> list[tuple[str, str]]:
    """收集需要脱敏/扫描的变更与反馈文本（仅用于构造上下文与报告）。"""
    texts: list[tuple[str, str]] = []
    for change in changes:
        if change.get("note"):
            texts.append(("change_note", str(change["note"])))
        for diff in change.get("changes") or []:
            for key in ("old", "new"):
                value = diff.get(key)
                if value not in (None, "", "—"):
                    texts.append(("change_diff", str(value)))
    for item in feedback:
        if item.get("comment"):
            texts.append(("feedback_comment", str(item["comment"])))
    return texts


def _raw_extra_values(project_id: str, changes: list[dict], feedback: list[dict]) -> list[str]:
    texts = _collect_extra_texts(project_id, changes, feedback)
    values: list[str] = []
    for _, text in texts:
        values.extend(masking_engine.extract_sensitive_values(text))
    return values


def _merge_extra_masking(report: dict, texts: list[tuple[str, str]]) -> dict:
    """把变更/反馈文本中的敏感项并入脱敏报告；返回新的报告（不修改入参）。"""
    merged = {
        "count": report.get("count", 0),
        "types": dict(report.get("types") or {}),
        "fields": [dict(item) for item in report.get("fields") or []],
        "items": list(report.get("items") or []),
        "has_sensitive": report.get("has_sensitive", False),
    }
    if not texts:
        return merged
    grouped: dict[str, dict] = {}
    for field, text in texts:
        masked, findings = masking_engine.mask_text(text)
        if not findings:
            continue
        label = EXTRA_FIELD_LABELS.get(field, field)
        bucket = grouped.setdefault(field, {"field": field, "label": label, "count": 0, "types": {}, "previews": []})
        for finding in findings:
            merged["count"] += 1
            merged["types"][finding["type"]] = merged["types"].get(finding["type"], 0) + 1
            bucket["count"] += 1
            bucket["types"][finding["type"]] = bucket["types"].get(finding["type"], 0) + 1
            if finding["masked"] not in bucket["previews"]:
                bucket["previews"].append(finding["masked"])
            if len(merged["items"]) < 40:
                merged["items"].append({
                    "field": field,
                    "label": label,
                    "type": finding["type"],
                    "masked": finding["masked"],
                })
    for field in ("change_note", "change_diff", "feedback_comment"):
        if field in grouped:
            bucket = grouped[field]
            bucket["previews"] = bucket["previews"][:6]
            merged["fields"].append(bucket)
    merged["has_sensitive"] = merged["count"] > 0
    return merged


def prepare(store, record: dict) -> dict:
    """准备一次编译所需的脱敏上下文（含原始敏感值用于泄漏扫描）。"""
    flat = flatten_project(record)
    safe, report = masking_engine.mask_project(flat)
    settings = services.normalize_settings(None, record.get("settings") or {})

    raw_changes_desc = store.list_changes(record["id"])  # 最新在前
    raw_changes = list(reversed(raw_changes_desc))  # 时间升序
    raw_feedback = store.list_feedback(record["id"])  # 最新在前
    extra_texts = _collect_extra_texts(record["id"], raw_changes, raw_feedback)
    report = _merge_extra_masking(report, extra_texts)

    events = [services.event_public(change) for change in raw_changes]
    events = [event for event in events if event]
    safe_changes = masking_engine.mask_any(events)
    safe_feedback = masking_engine.mask_any(raw_feedback)

    feedback_summary = services.build_feedback_summary(safe_feedback, settings)
    evm = evm_engine.compute_evm(safe)

    raw_values = set(masking_engine.raw_sensitive_values(flat))
    raw_values.update(_raw_extra_values(record["id"], raw_changes, raw_feedback))

    return {
        "flat": flat,
        "safe": safe,
        "settings": settings,
        "masking": report,
        "evm": evm,
        "changes": safe_changes,
        "feedback": safe_feedback,
        "feedback_summary": feedback_summary,
        "raw_values": sorted((v for v in raw_values if v), key=len, reverse=True),
    }


# ---------------------------------------------------------------------------
# 指纹与 BuildContext
# ---------------------------------------------------------------------------


def _labels_for(safe: dict, settings: dict) -> dict:
    labels: dict[str, str] = {}
    for kind in registry.OPTION_KINDS:
        labels[kind] = registry.option_label(kind, str(safe.get(kind, "")))
    labels["detail_level"] = registry.detail_label(settings.get("detail_level", "standard"))
    labels["course_profile_short"] = labels["course_profile"]
    for item in registry.COURSE_PROFILES:
        if item["value"] == safe.get("course_profile"):
            labels["course_profile_short"] = item.get("short", labels["course_profile"])
    return labels


def _stacks_for(safe: dict) -> dict:
    return {
        "frontend": registry.option_detail("frontend_stack", str(safe.get("frontend_stack", ""))),
        "backend": registry.option_detail("backend_stack", str(safe.get("backend_stack", ""))),
        "database": registry.option_detail("database", str(safe.get("database", ""))),
        "deployment": registry.option_detail("deployment", str(safe.get("deployment", ""))),
        "diagram_tool": registry.option_detail("diagram_tool", str(safe.get("diagram_tool", ""))),
    }


def _change_signature(changes: list[dict]) -> list[dict]:
    """A12 上下文签名：任何变更内容/状态/闭环进度变化都会改变指纹。"""
    return [
        {
            "id": c.get("id"),
            "seq": c.get("seq"),
            "status": c.get("status"),
            "from_version": c.get("from_version"),
            "to_version": c.get("to_version"),
            "changes": c.get("changes") or [],
            "changed_fields": c.get("changed_fields") or [],
            "impacted": [item.get("agent_key") for item in (c.get("impacted") or [])],
            "resolved_agents": c.get("resolved_agents") or [],
            "note": c.get("note") or "",
            "summary": c.get("summary") or "",
        }
        for c in changes
    ]


def _canonical(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def change_signature(changes: list[dict]) -> str:
    """当前变更签名的稳定摘要（用于 stale 原因说明与 generation_meta）。"""
    return _sha(_canonical(_change_signature(changes)))


class Compiler:
    """把项目档案编译为 13 个 Agent 的提示词。"""

    def __init__(self, store) -> None:
        self.store = store

    # -- 上游版本 ----------------------------------------------------------
    def upstream_versions(self, project_id: str, agent_key: str) -> dict[str, int | None]:
        agent = registry.AGENTS[agent_key]
        versions: dict[str, int | None] = {}
        for dep in agent["deps"]:
            current = self.store.get_current_prompt(project_id, dep)
            versions[dep] = int(current["version"]) if current else None
        return versions

    def _upstream_map(self, project_id: str, agent_key: str) -> tuple[dict[str, dict], dict[str, int | None]]:
        versions = self.upstream_versions(project_id, agent_key)
        detail: dict[str, dict] = {}
        for dep in registry.AGENTS[agent_key]["deps"]:
            dep_agent = registry.AGENTS[dep]
            detail[dep] = {
                "version": versions[dep],
                "title": f"{dep_agent['id']} {dep_agent['name']}",
            }
        return detail, versions

    # -- 指纹 --------------------------------------------------------------
    def _hash_payload(
        self,
        prepared: dict,
        agent_key: str,
        version: int,
        upstream_versions: dict[str, int | None] | None = None,
    ) -> dict:
        agent = registry.AGENTS[agent_key]
        safe = prepared["safe"]
        settings = prepared["settings"]
        fields = set(agent["fields"])
        field_part = {field: safe.get(field) for field in registry.PROJECT_META_FIELDS if field in fields}
        payload: dict[str, Any] = {
            "schema": "zc-ctx-v2",
            "cache_layout": prompt_cache.CACHE_LAYOUT,
            "project_id": safe.get("id"),
            "code": safe.get("code"),
            "agent": agent_key,
            "fields": field_part,
            "settings": {
                "detail_level": settings["detail_level"],
                "token_budget": settings["token_budget"],
                "include_examples": settings["include_examples"],
                "extra_checks": settings["extra_checks"],
            },
            "masking": {
                "count": prepared["masking"].get("count", 0),
                "types": prepared["masking"].get("types", {}),
            },
            "upstream": upstream_versions if upstream_versions is not None else {},
        }
        if fields & EVM_FIELDS:
            evm = prepared["evm"] or {}
            payload["evm"] = {
                key: evm.get(key)
                for key in (
                    "valid", "bac", "pv", "ev", "ac", "sv", "cv", "spi", "cpi",
                    "eac", "etc", "vac", "tcpi", "status", "status_label", "health",
                )
            }
        if agent_key in ("change", "feedback"):
            # 变更内容/状态/闭环进度变化会同步刷新 A12 与 A13 的上下文指纹；
            # 闭环生成前会先补全 resolved_agents，因此生成后的指纹与最终状态一致。
            payload["changes"] = _change_signature(prepared["changes"])
        if agent_key == "feedback":
            payload["feedback_sig"] = services.feedback_signature(prepared["feedback"])
        return payload

    def context_hash(
        self,
        record: dict,
        agent_key: str,
        *,
        prepared: dict | None = None,
        upstream_versions: dict[str, int | None] | None = None,
    ) -> str:
        """计算当前上下文指纹；不构造提示词正文。"""
        if agent_key not in registry.AGENTS:
            raise ApiError("AGENT_UNKNOWN", f"未知 Agent：{agent_key}", 404)
        prepared = prepared or prepare(self.store, record)
        if upstream_versions is None:
            upstream_versions = self.upstream_versions(record["id"], agent_key)
        payload = self._hash_payload(prepared, agent_key, 1, upstream_versions)
        return _sha(_canonical(payload))

    def build_context(
        self,
        record: dict,
        agent_key: str,
        *,
        version: int | None = None,
        prepared: dict | None = None,
    ) -> tuple[BuildContext, dict]:
        """构造 BuildContext（同时返回 prepared，便于复用）。"""
        if agent_key not in registry.AGENTS:
            raise ApiError("AGENT_UNKNOWN", f"未知 Agent：{agent_key}", 404)
        agent = registry.AGENTS[agent_key]
        prepared = prepared or prepare(self.store, record)
        safe = prepared["safe"]
        settings = prepared["settings"]
        upstream_detail, upstream_versions = self._upstream_map(record["id"], agent_key)
        metadata_version = int(record.get("metadata_version", 1))
        detail = settings["detail_level"]
        budget = int(settings["token_budget"])
        context_hash = _sha(_canonical(self._hash_payload(prepared, agent_key, version or 1, upstream_versions)))
        changes = prepared["changes"]
        active_change = changes[-1] if changes else None
        ctx = BuildContext(
            agent=agent,
            stage=registry.STAGES_BY_KEY[agent["stage"]],
            project=safe,
            labels=_labels_for(safe, settings),
            stacks=_stacks_for(safe),
            settings=dict(settings),
            evm=prepared["evm"],
            masking=prepared["masking"],
            upstream=upstream_detail,
            changes=changes[-5:],
            active_change=active_change,
            feedback=prepared["feedback_summary"],
            context_hash=context_hash,
            version=int(version or 1),
            metadata_version=metadata_version,
            now=now_iso(),
            detail=detail,
            include_examples=bool(settings.get("include_examples", True)),
            effective_budget=budget,
        )
        return ctx, prepared

    # -- 编译 --------------------------------------------------------------
    def build(
        self,
        record: dict,
        agent_key: str,
        *,
        version: int | None = None,
        prepared: dict | None = None,
    ) -> dict:
        """编译单条提示词。返回 {agent_key, text, meta, prepared, ctx}。"""
        builders = load_builders()
        if agent_key not in builders:
            raise CompileError(f"Agent {agent_key} 的内容 Builder 尚未就绪")
        agent = registry.AGENTS[agent_key]
        # 版本号：未指定时按当前最大版本 + 1 预估（真正的版本号由 store.save_prompt 分配）
        if version is None:
            history = self.store.list_prompt_versions(record["id"], agent_key)
            version = (history[0]["version"] + 1) if history else 1
        ctx, prepared = self.build_context(record, agent_key, version=version, prepared=prepared)
        try:
            text = builders[agent_key](ctx)
        except Exception as exc:  # noqa: BLE001 - 内容 Builder 异常统一转编译错误
            raise CompileError(f"Agent {agent_key} 编译失败：{exc}") from exc
        if not isinstance(text, str) or not text.strip():
            raise CompileError(f"Agent {agent_key} 内容 Builder 返回空文本")
        tokens = estimate_tokens(text)
        agent_meta = agent.get("_meta", {})
        parsed = prompt_cache.parse_cache_prefix(text)
        cache_info = None
        if parsed and parsed.get("at_start"):
            cache_info = {
                "layout": parsed["layout"],
                "key": parsed["key"],
                "prefix_hash": parsed["prefix_hash"],
                "prefix_tokens": parsed["prefix_tokens"],
                "prefix_chars": parsed["prefix_chars"],
                "cacheable": True,
                "shared_fields": list(prompt_cache.SHARED_FIELDS),
                "detail": ctx.detail,
            }
        return {
            "agent_key": agent_key,
            "text": text,
            "tokens": tokens,
            "budget": ctx.effective_budget,
            "detail": ctx.detail,
            "detail_label": registry.detail_label(ctx.detail),
            "context_hash": ctx.context_hash,
            "fingerprint": ctx.fingerprint,
            "meta": agent_meta,
            "cache": cache_info,
            "ctx": ctx,
            "prepared": prepared,
        }


# 供外部直接复用的辅助
__all__ = [
    "Compiler",
    "CompileError",
    "builders_available",
    "load_builders",
    "prepare",
    "flatten_project",
    "feedback_block",
]
