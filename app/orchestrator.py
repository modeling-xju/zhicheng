"""业务编排层：生成、变更闭环、反馈迭代与项目生命周期。

设计要点：
- 所有对外的写操作集中在这里，HTTP 层只负责解析与序列化。
- 生成统一走 `_generate_one`：查依赖 → 编译 → 可选 AI 润色 → 质检 → 落库。
- 变更闭环：先补 `resolved_agents` 再生成 A12/A13，使提示词指纹与最终闭环状态一致；
  任何复盘类 Agent 失败则回滚预登记，使变更保持 open 可重试。
- 生成入口接受内部 `at` 时间参数，供 seed 构造可复现的历史时间线。
"""

from __future__ import annotations

import time
from typing import Any

from . import ai, compiler as compiler_module, presenter, registry, runtime, services, validator
from .engine import masking as masking_engine
from .errors import ApiError
from .store import Store, new_id, now_iso

RETRO_KEYS = ("change", "feedback")
SETTINGS_KEYS = ("detail_level", "token_budget", "include_examples", "extra_checks")
CHANGE_NOTE_LIMIT = 200
FEEDBACK_COMMENT_LIMIT = 1000
RETRO_SKIP_REASON = "变更尚未闭环，待其余受影响 Agent 处理完成后再生成复盘类提示词"
RETRO_RETRY_REASON = "变更闭环未完成，待重试后再生成复盘类提示词"


class Orchestrator:
    def __init__(self, store: Store) -> None:
        self.store = store
        self.compiler = compiler_module.Compiler(store)
        self.recorder = runtime.RunRecorder(store)

    # ------------------------------------------------------------------
    # v2：运行记录辅助
    # ------------------------------------------------------------------
    def _trigger(self, body: dict) -> str:
        return runtime.normalize_trigger(body.get("trigger"))

    def _begin_run(
        self,
        project_id: str,
        kind: str,
        trigger: str,
        *,
        change_id: str | None = None,
        at: str | None = None,
    ) -> str:
        return self.recorder.start(project_id, kind=kind, trigger=trigger, change_id=change_id, at=at)

    def _finish_run(
        self,
        run_id: str,
        result: dict,
        *,
        at: str | None = None,
        change: dict | None = None,
        summary: str | None = None,
        error: str | None = None,
        nothing_to_do: bool = False,
    ) -> None:
        self.recorder.finish(
            run_id,
            at=at,
            generated=len(result.get("generated") or []),
            skipped=len(result.get("skipped") or []),
            failed=len(result.get("failed") or []),
            change=change,
            summary=summary,
            error=error,
            nothing_to_do=nothing_to_do,
        )

    # ------------------------------------------------------------------
    # 基础工具
    # ------------------------------------------------------------------
    def _project(self, project_id: str) -> dict:
        raw = self.store.get_project(project_id)
        if not raw:
            raise ApiError("NOT_FOUND", "项目不存在或已被删除", 404, {"project_id": project_id})
        return raw

    def _agent(self, agent_key: str) -> dict:
        agent = registry.AGENTS.get(agent_key)
        if not agent:
            raise ApiError("AGENT_UNKNOWN", f"未知 Agent：{agent_key}", 404, {"agent_key": agent_key})
        return agent

    def _body(self, payload: Any) -> dict:
        if payload is None:
            return {}
        if not isinstance(payload, dict):
            raise ApiError("BAD_REQUEST", "请求体必须是 JSON 对象", 400)
        return payload

    def _missing_deps(self, project_id: str, agent_key: str) -> list[str]:
        missing: list[str] = []
        for dep in registry.AGENTS[agent_key].get("deps", []):
            if not self.store.get_current_prompt(project_id, dep):
                missing.append(dep)
        return missing

    def _deps_reason(self, missing: list[str]) -> str:
        labels = []
        for key in missing:
            agent = registry.AGENTS.get(key, {})
            labels.append(f"{agent.get('id', key)} {agent.get('name', key)}".strip())
        return "依赖未生成：" + "、".join(labels)

    def _iter_impacted(self, change: dict | None) -> set[str]:
        if not change:
            return set()
        return {item["agent_key"] for item in (change.get("impacted") or [])}

    def _event(self, change: dict | str | None) -> dict | None:
        if not change:
            return None
        if isinstance(change, str):
            change = self.store.get_change(change)
        return services.event_public(change)

    def _ordered(self, keys: list[str]) -> list[str]:
        wanted = set(keys)
        return [key for key in registry.AGENT_ORDER if key in wanted]

    def _skip_entry(self, key: str, reason: str, missing: list[str] | None = None) -> dict:
        agent = registry.AGENTS[key]
        return {
            "agent_key": key,
            "id": agent.get("id", ""),
            "name": agent.get("name", key),
            "reason": reason,
            "missing_deps": list(missing or []),
        }

    def _fail_entry(self, key: str, exc: Exception) -> dict:
        agent = registry.AGENTS[key]
        message = getattr(exc, "message", None) or str(exc) or "生成失败"
        return {
            "agent_key": key,
            "id": agent.get("id", ""),
            "name": agent.get("name", key),
            "error": message,
        }

    def _generation_item(self, key: str, prompt: dict, source: dict, elapsed_ms: int) -> dict:
        agent = registry.AGENTS[key]
        item = {
            "agent_key": key,
            "id": agent.get("id", ""),
            "name": agent.get("name", key),
            "version": prompt.get("version"),
            "tokens": prompt.get("tokens", 0),
            "budget": prompt.get("budget", 0),
            "quality": validator.quality_brief(prompt.get("quality")),
            "source": source or prompt.get("source") or {},
            "elapsed_ms": elapsed_ms,
        }
        cache = prompt.get("cache") or (prompt.get("generation_meta") or {}).get("cache")
        if cache:
            item["cache"] = cache
        return item

    # ------------------------------------------------------------------
    # v3：BYOK 润色凭据
    # ------------------------------------------------------------------
    def _generation_credential(self, raw: dict) -> dict | None:
        """仅当项目 owner 的 AI 设置是 byok 且存在可用 Provider Key 时返回凭据。

        任何异常/未配置一律返回 None，让生成回退本地规则引擎，不阻断流水线。
        凭据只在这一层短暂存在，绝不写日志、响应或 generation_meta。
        """
        try:
            from . import billing, llm

            uid = str(raw.get("user_id") or "u_demo")
            settings = billing.get_ai_settings(self.store, uid)
            if not settings or settings.get("mode") != "byok":
                return None
            credential = llm.resolve_generation_credential(self.store, uid)
            if not isinstance(credential, dict) or not credential.get("api_key"):
                return None
            return credential
        except Exception:  # noqa: BLE001 - 凭据解析失败不影响规则生成
            return None

    # ------------------------------------------------------------------
    # 单条生成内核
    # ------------------------------------------------------------------
    def _generate_one(
        self,
        raw: dict,
        agent_key: str,
        *,
        use_ai: Any = None,
        change_id: str | None = None,
        at: str | None = None,
    ) -> dict:
        """生成并落库单条提示词，返回 generation item。不处理复盘类 premark。"""
        started = time.perf_counter()
        project_id = raw["id"]
        agent = self._agent(agent_key)
        missing = self._missing_deps(project_id, agent_key)
        if missing:
            raise ApiError(
                "DEPS_MISSING",
                "请先生成上游提示词：" + "、".join(
                    f"{registry.AGENTS[d]['id']} {registry.AGENTS[d]['name']}" for d in missing
                ),
                409,
                {"missing_deps": missing, "agent_key": agent_key},
            )

        compiled = self.compiler.build(raw, agent_key)
        prepared = compiled["prepared"]
        safe_name = (prepared.get("safe") or {}).get("name", "")
        # V3：仅 byok 模式且显式未禁用时使用用户自己的模型凭据润色；否则沿用 V2 行为
        credential = self._generation_credential(raw) if use_ai is not False else None
        text, source = ai.polish(
            compiled["text"],
            agent=agent,
            project_name=safe_name,
            use_ai=use_ai,
            credential=credential,
        )
        tokens = compiler_module.estimate_tokens(text)
        compiled_for_quality = {**compiled, "text": text, "tokens": tokens}
        quality = validator.validate_prompt(
            raw,
            agent_key,
            compiled_for_quality,
            prepared,
            source=source,
            store=self.store,
        )

        settings = prepared["settings"]
        upstream_versions = self.compiler.upstream_versions(project_id, agent_key)
        generation_meta: dict[str, Any] = {
            "spec": "zc-v2",
            "settings": settings,
            "upstream_versions": upstream_versions,
            "change_sig": None,
            "feedback_sig": None,
            "use_ai": use_ai,
            "ai": bool(source.get("ai")),
            "provider": source.get("provider"),
            "model": source.get("model"),
            "cache": compiled.get("cache"),
        }
        if agent_key in RETRO_KEYS:
            generation_meta["change_sig"] = compiler_module.change_signature(prepared.get("changes") or [])
        if agent_key == "feedback":
            generation_meta["feedback_sig"] = services.feedback_signature(prepared.get("feedback") or [])

        created_at = at or now_iso()
        version = self.store.save_prompt(
            project_id,
            agent_key,
            text=text,
            detail=str(compiled.get("detail") or settings.get("detail_level") or "standard"),
            detail_label=str(compiled.get("detail_label") or registry.detail_label(compiled.get("detail"))),
            tokens=tokens,
            budget=int(compiled.get("budget") or settings.get("token_budget") or 0),
            context_hash=str(compiled.get("context_hash") or ""),
            fingerprint=str(compiled.get("fingerprint") or ""),
            metadata_version=int(raw.get("metadata_version") or 1),
            quality=quality,
            source=source,
            generation_meta=generation_meta,
            created_at=created_at,
            change_id=change_id,
        )
        prompt = {
            "version": version,
            "text": text,
            "tokens": tokens,
            "budget": int(compiled.get("budget") or settings.get("token_budget") or 0),
            "quality": quality,
            "source": source,
            "cache": compiled.get("cache"),
            "generation_meta": generation_meta,
        }
        # 非复盘类：生成成功后自动把该 Agent 加入变更已处理集合（复盘类由闭环逻辑统一预登记）
        if change_id and agent_key not in RETRO_KEYS:
            change = self.store.get_change(change_id)
            if change and agent_key in self._iter_impacted(change):
                self.store.add_resolved_agent(change_id, agent_key, when=created_at)
        self.store.touch_project(project_id, created_at)
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return self._generation_item(agent_key, prompt, source, elapsed_ms)

    # ------------------------------------------------------------------
    # 批量生成内核（含变更闭环）
    # ------------------------------------------------------------------
    def _run_ordered(
        self,
        raw: dict,
        ordered: list[str],
        *,
        use_ai: Any = None,
        focus: dict | None = None,
        premark: list[str] | None = None,
        retro_allowed: bool = False,
        at: str | None = None,
        run_id: str | None = None,
    ) -> dict:
        project_id = raw["id"]
        impacted = self._iter_impacted(focus)

        def record(key: str, status: str, **kwargs: Any) -> None:
            if run_id:
                self.recorder.add_step(run_id, raw, key, status=status, at=at, **kwargs)
        focus_open = bool(focus and focus.get("status") == "open")
        premark_list = [key for key in (premark or []) if key in RETRO_KEYS]
        premark_pending = list(premark_list)
        pre_added: list[str] = []
        closure_started = False
        closure_aborted = False
        closure_failed = False
        generated: list[dict] = []
        skipped: list[dict] = []
        failed: list[dict] = []

        for key in ordered:
            is_retro = key in RETRO_KEYS
            if is_retro and focus_open:
                if premark_pending:
                    # 闭环闸门：所有非复盘 impacted 必须已处理，且复盘类的外部依赖就绪
                    cur = self.store.get_change(focus["id"])
                    cur_event = services.event_public(cur) if cur else None
                    cur_remaining = list((cur_event or {}).get("remaining") or [])
                    non_retro_left = [item for item in cur_remaining if item not in RETRO_KEYS]
                    external_missing: dict[str, list[str]] = {}
                    for rk in premark_pending:
                        miss = [
                            dep
                            for dep in registry.AGENTS[rk].get("deps", [])
                            if dep not in RETRO_KEYS and not self.store.get_current_prompt(project_id, dep)
                        ]
                        if miss:
                            external_missing[rk] = miss
                    if non_retro_left or external_missing:
                        closure_aborted = True
                        premark_pending = []
                    else:
                        for rk in premark_pending:
                            before = set((self.store.get_change(focus["id"]) or {}).get("resolved_agents") or [])
                            self.store.add_resolved_agent(focus["id"], rk, when=at)
                            if rk not in before:
                                pre_added.append(rk)
                        premark_pending = []
                        closure_started = True
                if closure_aborted:
                    entry = self._skip_entry(key, RETRO_SKIP_REASON)
                    skipped.append(entry)
                    record(key, "skipped", skip_reason=RETRO_SKIP_REASON)
                    continue
                if not closure_started and not retro_allowed:
                    entry = self._skip_entry(key, RETRO_SKIP_REASON)
                    skipped.append(entry)
                    record(key, "skipped", skip_reason=RETRO_SKIP_REASON)
                    continue
                if closure_failed:
                    entry = self._skip_entry(key, RETRO_RETRY_REASON)
                    skipped.append(entry)
                    record(key, "skipped", skip_reason=RETRO_RETRY_REASON)
                    continue

            missing = self._missing_deps(project_id, key)
            if missing:
                entry = self._skip_entry(key, self._deps_reason(missing), missing)
                skipped.append(entry)
                record(key, "skipped", skip_reason=entry["reason"], missing=missing)
                if key in premark_list:
                    closure_failed = True
                continue

            change_id = focus["id"] if (focus and key in impacted) else None
            started = time.perf_counter()
            try:
                item = self._generate_one(raw, key, use_ai=use_ai, change_id=change_id, at=at)
                generated.append(item)
                record(key, "success", item=item, duration_ms=item.get("elapsed_ms", 0))
            except Exception as exc:  # noqa: BLE001 - 单条失败不阻断批次
                failed.append(self._fail_entry(key, exc))
                record(
                    key,
                    "failed",
                    error=str(exc),
                    duration_ms=int((time.perf_counter() - started) * 1000),
                )
                if key in premark_list:
                    closure_failed = True

        # 收尾：预登记的回滚 / 自动闭环确认
        if focus:
            gen_keys = {item["agent_key"] for item in generated}
            if pre_added and not set(pre_added).issubset(gen_keys):
                self.store.rollback_resolved_agents(focus["id"], pre_added)
            else:
                current = self.store.get_change(focus["id"])
                event = services.event_public(current) if current else None
                if event and event.get("status") == "open" and not event.get("remaining"):
                    self.store.mark_change_resolved(focus["id"], when=at)

        current = self.store.get_change(focus["id"]) if focus else None
        return {
            "generated": generated,
            "skipped": skipped,
            "failed": failed,
            "change": services.event_public(current) if current else None,
        }

    # ------------------------------------------------------------------
    # 生成入口
    # ------------------------------------------------------------------
    def generate_agent(self, project_id: str, agent_key: str, payload: Any = None, *, at: str | None = None) -> dict:
        raw = self._project(project_id)
        key = str(agent_key or "")
        agent = self._agent(key)
        body = self._body(payload)
        use_ai = body.get("use_ai")
        trigger = self._trigger(body)

        missing = self._missing_deps(project_id, key)
        if missing:
            raise ApiError(
                "DEPS_MISSING",
                "请先生成上游提示词：" + "、".join(
                    f"{registry.AGENTS[d]['id']} {registry.AGENTS[d]['name']}" for d in missing
                ),
                409,
                {"missing_deps": missing, "agent_key": key},
            )

        focus = self.store.open_change(project_id)
        focus_impacted = self._iter_impacted(focus)
        remaining = list((self._event(focus) or {}).get("remaining") or [])
        non_retro_remaining = [item for item in remaining if item not in RETRO_KEYS]
        is_retro = key in RETRO_KEYS

        # 情形 A：复盘类 Agent，且当前 open 变更的非复盘项已全部处理 → 一次闭环生成全部剩余复盘项
        if focus and is_retro and not non_retro_remaining:
            # 闭环时同时重生成 A12 与 A13：即使 A12 已以 open 态预登记生成，
            # 也需要在最终 resolved 状态下再生成一版，否则闭环后 A12 立即陈旧。
            ordered = self._ordered(list(remaining) + list(RETRO_KEYS))
            if key not in ordered:
                ordered = self._ordered(ordered + [key])
            run_id = self._begin_run(project_id, "generate_agent", trigger, change_id=focus["id"], at=at)
            try:
                result = self._run_ordered(
                    raw,
                    ordered,
                    use_ai=use_ai,
                    focus=focus,
                    premark=[item for item in remaining],
                    retro_allowed=True,
                    at=at,
                    run_id=run_id,
                )
            except Exception as exc:
                self.recorder.finish(
                    run_id, at=at, status="failed", error=str(exc), generated=0, skipped=0, failed=1,
                    change=self._event(self.store.get_change(focus["id"])),
                )
                raise
            self._finish_run(run_id, result, at=at, change=result.get("change"))
            generated_keys = {item["agent_key"] for item in result["generated"]}
            if key not in generated_keys:
                reason = ""
                for item in result["failed"]:
                    if item["agent_key"] == key:
                        reason = item.get("error", "")
                for item in result["skipped"]:
                    if item["agent_key"] == key:
                        reason = item.get("reason", "")
                event = result["change"] or {}
                if event.get("status") == "open" and result["generated"]:
                    raise ApiError(
                        "CLOSURE_FAILED",
                        f"{agent['id']} {agent['name']} 已生成，但变更闭环未完成：{reason or '请重试'}",
                        500,
                        {"failed": result["failed"], "skipped": result["skipped"], "change": event},
                    )
                raise ApiError(
                    "GENERATION_FAILED",
                    f"{agent['id']} {agent['name']} 生成失败：{reason or '未知错误'}",
                    500,
                    {"failed": result["failed"], "skipped": result["skipped"], "change": event},
                )
            if result["change"] and result["change"].get("status") != "resolved":
                raise ApiError(
                    "CLOSURE_FAILED",
                    f"{agent['id']} {agent['name']} 已生成，但变更 {focus['id']} 仍未闭环（剩余 {len(result['change'].get('remaining') or [])} 项）",
                    500,
                    {"failed": result["failed"], "skipped": result["skipped"], "change": result["change"]},
                )
            prompt = presenter.prompt_record(self.store, project_id, key)
            item = next((g for g in result["generated"] if g["agent_key"] == key), None)
            return {
                "prompt": prompt,
                "generation": item or self._generation_item(key, prompt, prompt.get("source") or {}, 0),
                "change": result["change"],
                "run_id": run_id,
            }

        # 情形 B：复盘类 Agent 在变更未闭环时单独生成 → 先预登记自身，避免生成后指纹立即失效
        if focus and is_retro:
            run_id = self._begin_run(project_id, "generate_agent", trigger, change_id=focus["id"], at=at)
            pre_added: list[str] = []
            if key in focus_impacted and key in remaining:
                before = set(focus.get("resolved_agents") or [])
                self.store.add_resolved_agent(focus["id"], key, when=at)
                if key not in before:
                    pre_added.append(key)
            try:
                item = self._generate_one(raw, key, use_ai=use_ai, change_id=focus["id"], at=at)
            except Exception as exc:  # noqa: BLE001
                if pre_added:
                    self.store.rollback_resolved_agents(focus["id"], pre_added)
                event = self._event(self.store.get_change(focus["id"]))
                self.recorder.add_step(run_id, raw, key, status="failed", error=str(exc), at=at)
                self.recorder.finish(
                    run_id, at=at, status="failed", error=str(exc), generated=0, skipped=0, failed=1, change=event
                )
                if isinstance(exc, ApiError):
                    raise
                raise ApiError(
                    "GENERATION_FAILED",
                    f"{agent['id']} {agent['name']} 生成失败：{exc}",
                    500,
                    {"agent_key": key},
                ) from exc
            event = self._event(self.store.get_change(focus["id"]))
            self.recorder.add_step(run_id, raw, key, status="success", item=item, at=at)
            self.recorder.finish(run_id, at=at, generated=1, skipped=0, failed=0, change=event)
            prompt = presenter.prompt_record(self.store, project_id, key)
            return {
                "prompt": prompt,
                "generation": item,
                "change": event,
                "run_id": run_id,
            }

        # 情形 C：普通单条（或非复盘类 Agent）
        run_id = self._begin_run(project_id, "generate_agent", trigger, change_id=focus["id"] if focus else None, at=at)
        try:
            result = self._run_ordered(
                raw, [key], use_ai=use_ai, focus=focus, premark=[], retro_allowed=False, at=at, run_id=run_id
            )
        except Exception as exc:
            self.recorder.finish(
                run_id, at=at, status="failed", error=str(exc), generated=0, skipped=0, failed=1,
                change=self._event(self.store.get_change(focus["id"])) if focus else None,
            )
            raise
        self._finish_run(run_id, result, at=at, change=result.get("change"))
        if result["failed"]:
            entry = next((f for f in result["failed"] if f["agent_key"] == key), result["failed"][0])
            raise ApiError(
                "GENERATION_FAILED",
                f"{agent['id']} {agent['name']} 生成失败：{entry.get('error') or '未知错误'}",
                500,
                {"agent_key": key, "failed": result["failed"]},
            )
        if result["skipped"]:
            entry = next((s for s in result["skipped"] if s["agent_key"] == key), result["skipped"][0])
            missing = entry.get("missing_deps") or []
            if missing:
                raise ApiError(
                    "DEPS_MISSING",
                    "请先生成上游提示词：" + "、".join(
                        f"{registry.AGENTS[d]['id']} {registry.AGENTS[d]['name']}" for d in missing
                    ),
                    409,
                    {"missing_deps": missing, "agent_key": key},
                )
            raise ApiError("GENERATION_FAILED", entry.get("reason") or "生成失败", 500, {"agent_key": key})
        prompt = presenter.prompt_record(self.store, project_id, key)
        item = next((g for g in result["generated"] if g["agent_key"] == key), None)
        affected = bool(focus and key in focus_impacted and not is_retro)
        return {
            "prompt": prompt,
            "generation": item or self._generation_item(key, prompt, prompt.get("source") or {}, 0),
            "change": result["change"] if affected else None,
            "run_id": run_id,
        }

    def generate_all(self, project_id: str, payload: Any = None, *, at: str | None = None) -> dict:
        raw = self._project(project_id)
        body = self._body(payload)
        use_ai = body.get("use_ai")
        trigger = self._trigger(body)
        requested_keys = body.get("agent_keys")
        if requested_keys is not None:
            if not isinstance(requested_keys, list) or any(not isinstance(item, str) for item in requested_keys):
                raise ApiError("VALIDATION_ERROR", "agent_keys 必须是 Agent key 数组", 400)
            for item in requested_keys:
                if item not in registry.AGENTS:
                    raise ApiError("AGENT_UNKNOWN", f"未知 Agent：{item}", 404, {"agent_key": item})
        explicit_change_id = body.get("change_id")
        focus: dict | None = None
        if explicit_change_id:
            change = self.store.get_change(str(explicit_change_id))
            if not change or change.get("project_id") != project_id:
                raise ApiError("NOT_FOUND", f"变更事件不存在：{explicit_change_id}", 404)
            if change.get("status") == "open":
                focus = change
                keys = self._ordered([item["agent_key"] for item in (change.get("impacted") or [])])
            else:
                focus = self.store.open_change(project_id)
                keys = self._ordered(requested_keys) if requested_keys is not None else list(registry.AGENT_ORDER)
        else:
            focus = self.store.open_change(project_id)
            keys = self._ordered(requested_keys) if requested_keys is not None else list(registry.AGENT_ORDER)

        premark: list[str] = []
        closure_mode = False
        retro_allowed = False
        if focus:
            event = self._event(focus) or {}
            remaining = list(event.get("remaining") or [])
            retro_rem = [item for item in remaining if item in RETRO_KEYS]
            non_retro_rem = [item for item in remaining if item not in RETRO_KEYS]
            requested = set(keys)
            # 只有本批次显式包含复盘类 Agent、且所有非复盘剩余项都在本批次内时，
            # 才进入闭环模式（补齐 A12+A13 并在生成前预登记）；只生成非复盘项时保持 open。
            closure_mode = (
                bool(retro_rem)
                and bool(requested & set(RETRO_KEYS))
                and set(non_retro_rem).issubset(requested)
            )
            retro_allowed = closure_mode
            if closure_mode:
                premark = list(retro_rem)
                keys = self._ordered(list(keys) + list(RETRO_KEYS))
        run_id = self._begin_run(
            project_id, "generate_all", trigger, change_id=focus["id"] if focus else None, at=at
        )
        try:
            result = self._run_ordered(
                raw,
                keys,
                use_ai=use_ai,
                focus=focus,
                premark=premark,
                retro_allowed=retro_allowed,
                at=at,
                run_id=run_id,
            )
        except Exception as exc:
            self.recorder.finish(
                run_id, at=at, status="failed", error=str(exc), generated=0, skipped=0, failed=1,
                change=self._event(self.store.get_change(focus["id"])) if focus else None,
            )
            raise
        self._finish_run(run_id, result, at=at, change=result.get("change"))
        result["run_id"] = run_id
        return result

    def regenerate_change(self, project_id: str, change_id: str, payload: Any = None, *, at: str | None = None) -> dict:
        raw = self._project(project_id)
        body = self._body(payload)
        use_ai = body.get("use_ai")
        trigger = self._trigger(body)
        change = self.store.get_change(str(change_id or ""))
        if not change or change.get("project_id") != project_id:
            raise ApiError("NOT_FOUND", f"变更事件不存在：{change_id}", 404)
        if change.get("status") != "open":
            raise ApiError(
                "CHANGE_NOT_OPEN",
                f"变更事件 {change['id']} 当前状态为 {change.get('status')}，仅待处理变更可重生成",
                409,
                {"change_id": change["id"], "status": change.get("status")},
            )
        keys = self._ordered([item["agent_key"] for item in (change.get("impacted") or [])])
        event = self._event(change) or {}
        remaining = list(event.get("remaining") or [])
        retro_rem = [item for item in remaining if item in RETRO_KEYS]
        keys = self._ordered(list(keys) + list(RETRO_KEYS))
        premark = list(retro_rem)
        run_id = self._begin_run(project_id, "regenerate", trigger, change_id=change["id"], at=at)
        try:
            result = self._run_ordered(
                raw,
                keys,
                use_ai=use_ai,
                focus=change,
                premark=premark,
                retro_allowed=True,
                at=at,
                run_id=run_id,
            )
        except Exception as exc:
            self.recorder.finish(
                run_id, at=at, status="failed", error=str(exc), generated=0, skipped=0, failed=1,
                change=self._event(self.store.get_change(change["id"])),
            )
            raise
        self._finish_run(run_id, result, at=at, change=result.get("change"))
        latest = self.store.get_change(change["id"])
        latest_event = services.event_public(latest) if latest else result["change"]
        return {
            "change": latest_event,
            "generated": result["generated"],
            "skipped": result["skipped"],
            "failed": result["failed"],
            "remaining": list((latest_event or {}).get("remaining") or []),
            "run_id": run_id,
        }

    def recalculate(self, project_id: str, payload: Any = None, *, at: str | None = None) -> dict:
        """重算当前待办：有 open 变更 → 按受影响链重算并闭环；否则重算所有 stale 提示词。"""
        raw = self._project(project_id)
        body = self._body(payload)
        use_ai = body.get("use_ai")
        trigger = self._trigger(body)
        focus = self.store.open_change(project_id)
        generated: list[dict] = []
        skipped: list[dict] = []
        failed: list[dict] = []
        change_event: dict | None = None
        remaining: list[str] = []
        nothing_to_do = False

        if focus:
            event = self._event(focus) or {}
            remaining = list(event.get("remaining") or [])
            retro_rem = [item for item in remaining if item in RETRO_KEYS]
            keys = self._ordered(
                [item["agent_key"] for item in (focus.get("impacted") or [])] + list(RETRO_KEYS)
            )
            premark = list(retro_rem)
            run_id = self._begin_run(project_id, "recalculate", trigger, change_id=focus["id"], at=at)
            try:
                result = self._run_ordered(
                    raw,
                    keys,
                    use_ai=use_ai,
                    focus=focus,
                    premark=premark,
                    retro_allowed=True,
                    at=at,
                    run_id=run_id,
                )
            except Exception as exc:
                self.recorder.finish(
                    run_id, at=at, status="failed", error=str(exc), generated=0, skipped=0, failed=1,
                    change=self._event(self.store.get_change(focus["id"])),
                )
                raise
            self._finish_run(run_id, result, at=at, change=result.get("change"))
            latest = self.store.get_change(focus["id"])
            change_event = services.event_public(latest) if latest else result["change"]
            remaining = list((change_event or {}).get("remaining") or [])
            generated = result["generated"]
            skipped = result["skipped"]
            failed = result["failed"]
        else:
            detail = presenter.project_detail(self.store, project_id)
            stale_keys: list[str] = []
            for stage in detail.get("stages") or []:
                for agent in stage.get("agents") or []:
                    if agent.get("status") == "stale":
                        stale_keys.append(agent["key"])
            if not stale_keys:
                run_id = self._begin_run(project_id, "recalculate", trigger, change_id=None, at=at)
                self.recorder.finish(
                    run_id, at=at, generated=0, skipped=0, failed=0, nothing_to_do=True,
                    summary="没有待重算的工序。",
                )
                return {
                    "generated": [],
                    "skipped": [],
                    "failed": [],
                    "change": None,
                    "remaining": [],
                    "nothing_to_do": True,
                    "run_id": run_id,
                }
            ordered = self._ordered(stale_keys)
            run_id = self._begin_run(project_id, "recalculate", trigger, change_id=None, at=at)
            try:
                result = self._run_ordered(
                    raw,
                    ordered,
                    use_ai=use_ai,
                    focus=None,
                    premark=[],
                    retro_allowed=False,
                    at=at,
                    run_id=run_id,
                )
            except Exception as exc:
                self.recorder.finish(run_id, at=at, status="failed", error=str(exc), generated=0, skipped=0, failed=1)
                raise
            self._finish_run(run_id, result, at=at, change=None)
            generated = result["generated"]
            skipped = result["skipped"]
            failed = result["failed"]

        return {
            "generated": generated,
            "skipped": skipped,
            "failed": failed,
            "change": change_event,
            "remaining": remaining,
            "nothing_to_do": nothing_to_do,
            "run_id": run_id,
        }

    # ------------------------------------------------------------------
    # 项目生命周期
    # ------------------------------------------------------------------
    def create_project(
        self,
        payload: Any,
        *,
        at: str | None = None,
        code: str | None = None,
        project_id: str | None = None,
        user_id: str = "u_demo",
        source_doc: dict | None = None,
    ) -> dict:
        body = self._body(payload)
        data = services.validate_data(body.get("data"))
        settings = services.normalize_settings(body.get("settings"))
        created_at = at or now_iso()
        pid = project_id or new_id("p")
        project_code = code or self.store.next_project_code(created_at)
        doc = source_doc if isinstance(source_doc, dict) else body.get("from_doc")
        source = {}
        if isinstance(doc, dict) and doc.get("filename"):
            source = {
                "filename": str(doc.get("filename") or "")[:200],
                "format": str(doc.get("format") or "")[:16],
            }
        self.store.create_project(
            pid,
            project_code,
            data,
            settings,
            created_at,
            created_at,
            user_id=user_id or "u_demo",
            source_doc=source,
        )
        return {"project": presenter.project_detail(self.store, pid)}

    def update_project(self, project_id: str, payload: Any, *, at: str | None = None) -> dict:
        raw = self._project(project_id)
        body = self._body(payload)
        now = at or now_iso()
        old_data = raw.get("data") or {}
        old_settings = services.normalize_settings(None, raw.get("settings") or {})
        old_mv = int(raw.get("metadata_version") or 1)

        data_given = "data" in body and body.get("data") is not None
        settings_given = "settings" in body and body.get("settings") is not None
        cleaned: dict[str, Any] = {}
        if data_given:
            incoming = body.get("data")
            # GET 返回的原始备注是脱敏后的文本；客户端把整份 data 原样 PATCH 回来时，
            # 不应把已脱敏文本当作新备注覆盖原始备注，也不应误报 raw_notes 变更。
            if isinstance(incoming, dict) and "raw_notes" in incoming and isinstance(incoming.get("raw_notes"), str):
                old_raw = old_data.get("raw_notes") or ""
                masked_old, _ = masking_engine.mask_text(old_raw)
                if incoming["raw_notes"].strip() == masked_old.strip():
                    incoming = dict(incoming)
                    incoming.pop("raw_notes", None)
            cleaned = services.validate_data(incoming, existing=old_data)
        new_data = {**old_data, **cleaned}
        changed_fields = [
            field for field in registry.PROJECT_META_FIELDS if field in cleaned and old_data.get(field) != new_data.get(field)
        ]

        new_settings = old_settings
        settings_changed = False
        if settings_given:
            new_settings = services.normalize_settings(body.get("settings"), base=old_settings)
            settings_changed = services.settings_sig(new_settings) != services.settings_sig(old_settings)

        if not changed_fields and not settings_changed:
            return {
                "project": presenter.project_detail(self.store, project_id),
                "change": None,
                "changed_fields": [],
                "settings_changed": False,
            }

        new_mv = old_mv
        change_event: dict | None = None
        if changed_fields:
            new_mv = old_mv + 1
            diff = services.diff_fields(old_data, new_data, changed_fields)
            summary = services.summarize_change(changed_fields, new_data)
            note_raw = body.get("change_note")
            note = ""
            if isinstance(note_raw, str) and note_raw.strip():
                masked, _ = masking_engine.mask_text(note_raw.strip())
                note = masked[:CHANGE_NOTE_LIMIT]
            impacted = services.build_impact(changed_fields)
            self.store.supersede_open_changes(project_id)
            change_event = self.store.create_change(
                project_id,
                from_version=old_mv,
                to_version=new_mv,
                summary=summary,
                changes=diff,
                changed_fields=changed_fields,
                impacted=impacted,
                note=note,
                created_at=now,
            )
        self.store.update_project(project_id, new_data, new_settings, new_mv, now)
        return {
            "project": presenter.project_detail(self.store, project_id),
            "change": services.event_public(change_event),
            "changed_fields": [{"field": f, "label": services.field_label(f)} for f in changed_fields],
            "settings_changed": bool(settings_changed),
        }

    def delete_project(self, project_id: str) -> dict:
        self._project(project_id)
        self.store.delete_project(project_id)
        return {"ok": True, "deleted": project_id}

    # ------------------------------------------------------------------
    # 反馈迭代
    # ------------------------------------------------------------------
    def add_feedback(self, project_id: str, payload: Any, *, at: str | None = None) -> dict:
        raw = self._project(project_id)
        body = self._body(payload)
        errors: list[dict] = []
        agent_key = body.get("agent_key")
        if not isinstance(agent_key, str) or agent_key not in registry.AGENTS:
            errors.append({"field": "agent_key", "message": "请选择有效的 Agent"})
        rating = body.get("rating")
        if isinstance(rating, bool) or not isinstance(rating, int) or not (1 <= rating <= 5):
            errors.append({"field": "rating", "message": "评分必须是 1–5 的整数"})
        outcome = body.get("outcome")
        outcomes = [item["value"] for item in registry.FEEDBACK_OUTCOMES]
        if not isinstance(outcome, str) or outcome not in outcomes:
            errors.append({"field": "outcome", "message": "使用结果取值无效"})
        issue_tags = body.get("issue_tags")
        if issue_tags is None:
            issue_tags = []
        if not isinstance(issue_tags, list) or any(not isinstance(t, str) for t in issue_tags):
            errors.append({"field": "issue_tags", "message": "问题标签必须是字符串数组"})
        else:
            allowed = {item["value"] for item in registry.FEEDBACK_TAGS}
            bad = [t for t in issue_tags if t not in allowed]
            if bad:
                errors.append({"field": "issue_tags", "message": "包含未知问题标签：" + "、".join(bad)})
            issue_tags = list(dict.fromkeys(issue_tags))
        comment = body.get("comment", "")
        if comment is None:
            comment = ""
        if not isinstance(comment, str):
            errors.append({"field": "comment", "message": "补充说明必须是文本"})
            comment = ""
        else:
            comment = comment.strip()
            if len(comment) > FEEDBACK_COMMENT_LIMIT:
                errors.append({"field": "comment", "message": f"补充说明不能超过 {FEEDBACK_COMMENT_LIMIT} 字（当前 {len(comment)} 字）"})
        if errors:
            raise ApiError("VALIDATION_ERROR", errors[0]["message"], 400, errors)

        # 入库前脱敏
        masked_comment, _ = masking_engine.mask_text(comment) if comment else ("", [])
        current_prompt = self.store.get_current_prompt(project_id, agent_key)
        prompt_version = int(current_prompt["version"]) if current_prompt else None
        created_at = at or now_iso()
        item = self.store.add_feedback(
            project_id,
            agent_key,
            rating,
            outcome,
            issue_tags,
            masked_comment,
            prompt_version,
            created_at=created_at,
        )
        self.store.touch_project(project_id, created_at)
        view = presenter.feedback_view(self.store, project_id)
        public = next((it for it in view["items"] if it["id"] == item["id"]), None) or services.feedback_item_public(item)
        a13 = self.store.get_current_prompt(project_id, "feedback")
        return {"item": public, "summary": view["summary"], "a13_stale": bool(a13)}

    def apply_suggestions(self, project_id: str, payload: Any, *, at: str | None = None) -> dict:
        raw = self._project(project_id)
        body = self._body(payload)
        trigger = self._trigger(body)
        ids = body.get("suggestion_ids")
        if not isinstance(ids, list) or any(not isinstance(item, str) for item in ids):
            raise ApiError("VALIDATION_ERROR", "suggestion_ids 必须是建议 id 数组", 400)
        raw_feedback = self.store.list_feedback(project_id)
        masked_feedback = masking_engine.mask_any(raw_feedback)
        settings = services.normalize_settings(None, raw.get("settings") or {})
        summary = services.build_feedback_summary(masked_feedback, settings)
        suggestions = list(summary.get("suggestions") or [])
        wanted = set(ids)
        selected = [s for s in suggestions if s.get("id") in wanted]
        if not selected:
            raise ApiError("NO_VALID_SUGGESTION", "未选到可应用的建议（可能已被应用或已失效）", 400)
        new_settings = services.apply_suggestion_patches(selected, settings)
        self.update_project(project_id, {"settings": new_settings}, at=at)

        regenerate = body.get("regenerate", True)
        if regenerate is None:
            regenerate = True
        generated: list[dict] = []
        skipped: list[dict] = []
        failed: list[dict] = []
        change_event: dict | None = None
        run_id = self._begin_run(
            project_id,
            "feedback_apply",
            trigger,
            change_id=(self.store.open_change(project_id) or {}).get("id"),
            at=at,
        )
        if regenerate:
            raw2 = self._project(project_id)
            focus = self.store.open_change(project_id)
            keys = list(registry.AGENT_ORDER)
            premark: list[str] = []
            retro_allowed = False
            if focus:
                event = self._event(focus) or {}
                remaining = list(event.get("remaining") or [])
                retro_rem = [item for item in remaining if item in RETRO_KEYS]
                non_retro_rem = [item for item in remaining if item not in RETRO_KEYS]
                if bool(retro_rem) and set(non_retro_rem).issubset(set(keys)):
                    premark = list(retro_rem)
                    retro_allowed = True
            try:
                result = self._run_ordered(
                    raw2,
                    keys,
                    use_ai=body.get("use_ai"),
                    focus=focus,
                    premark=premark,
                    retro_allowed=retro_allowed,
                    at=at,
                    run_id=run_id,
                )
            except Exception as exc:
                self.recorder.finish(
                    run_id, at=at, status="failed", error=str(exc), generated=0, skipped=0, failed=1,
                    change=self._event(self.store.get_change(focus["id"])) if focus else None,
                )
                raise
            self._finish_run(run_id, result, at=at, change=result.get("change"))
            generated = result["generated"]
            skipped = result["skipped"]
            failed = result["failed"]
            change_event = result["change"]
        else:
            change_event = self._event(self.store.open_change(project_id))
            self.recorder.finish(
                run_id,
                at=at,
                generated=0,
                skipped=0,
                failed=0,
                change=change_event,
                summary="已采纳建议并写入生成偏好（未重算提示词）。" + (
                    f"变更 {change_event['id']} 尚未闭环。" if change_event and change_event.get("status") == "open" else ""
                ),
            )
        view = presenter.feedback_view(self.store, project_id)
        return {
            "applied": [{"id": s.get("id"), "title": s.get("title", "")} for s in selected],
            "settings": new_settings,
            "generated": generated,
            "skipped": skipped,
            "failed": failed,
            "summary": view["summary"],
            "change": change_event,
            "run_id": run_id,
        }

    # ------------------------------------------------------------------
    # 重置演示数据 / 健康检查
    # ------------------------------------------------------------------
    def reset_demo(self) -> dict:
        from . import seed  # 延迟导入，避免 seed ↔ orchestrator 循环依赖

        seed.reset_demo(self.store)
        return {"ok": True, "projects": presenter.list_projects(self.store)["projects"]}

    def health(self) -> dict:
        return presenter.health(self.store)
