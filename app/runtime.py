"""运行账本（runs / run_steps）：把生成、重算、采纳建议与助手的自动重算记为可回看的轨迹。

设计要点：
- 运行记录是**旁路**：记录层任何异常都吞掉并写 stderr，绝不影响生成主流程。
- `RunRecorder` 供 Orchestrator 与 Assistant 共用；seed 通过 `at` 注入历史时间。
- 每个 step 的 `tool_calls` 来自 `agent_tools.build_step_tool_calls`（真实计数与摘要）。
"""

from __future__ import annotations

import sys
import time
from typing import Any

from . import agent_tools, registry
from .store import Store, new_id, now_iso

TRIGGERS: dict[str, str] = {
    "ui": "界面操作",
    "canvas": "编排画布",
    "pipeline": "流水线",
    "changes": "变更感知",
    "feedback": "反馈迭代",
    "assistant": "工坊 Agent",
    "seed": "演示数据",
    "test": "自动化测试",
    "api": "接口调用",
}
DEFAULT_TRIGGER = "ui"

KINDS: dict[str, str] = {
    "generate_all": "生成全部",
    "generate_agent": "单节点生成",
    "regenerate": "变更重算",
    "recalculate": "待办重算",
    "feedback_apply": "采纳建议并重算",
}

RUN_STATUS_LABELS: dict[str, str] = {
    "success": "成功",
    "partial": "部分完成",
    "failed": "失败",
}

STEP_STATUS_LABELS: dict[str, str] = {
    "success": "已生成",
    "skipped": "跳过",
    "failed": "失败",
}

_STAGE_BY_AGENT: dict[str, dict] = {}
for _stage in registry.STAGES:
    for _key in _stage.get("agents", []):
        _STAGE_BY_AGENT[_key] = _stage


def normalize_trigger(value: Any) -> str:
    if isinstance(value, str) and value in TRIGGERS:
        return value
    return DEFAULT_TRIGGER


def _log(message: str) -> None:
    print(f"[runtime] {message}", file=sys.stderr)


class RunRecorder:
    def __init__(self, store: Store) -> None:
        self.store = store
        self._t0: dict[str, float] = {}
        self._seq: dict[str, int] = {}
        self._at: dict[str, str | None] = {}

    # ------------------------------------------------------------------
    def start(
        self,
        project_id: str,
        *,
        kind: str,
        trigger: str = "ui",
        change_id: str | None = None,
        at: str | None = None,
    ) -> str:
        run_id = new_id("run")
        started_at = at or now_iso()
        self._t0[run_id] = time.perf_counter()
        self._seq[run_id] = 0
        self._at[run_id] = at
        try:
            self.store.create_run(run_id, project_id, kind, normalize_trigger(trigger), started_at, change_id)
        except Exception as exc:  # noqa: BLE001
            _log(f"create_run 失败（不影响主流程）：{exc}")
        return run_id

    def set_change(self, run_id: str, change_id: str | None) -> None:
        try:
            self.store.set_run_change(run_id, change_id)
        except Exception as exc:  # noqa: BLE001
            _log(f"set_change 失败：{exc}")

    # ------------------------------------------------------------------
    def add_step(
        self,
        run_id: str,
        raw: dict,
        agent_key: str,
        *,
        status: str,
        item: dict | None = None,
        error: str | None = None,
        skip_reason: str | None = None,
        missing: list[str] | None = None,
        duration_ms: int = 0,
        at: str | None = None,
        change: dict | None = None,
    ) -> None:
        if not run_id:
            return
        try:
            agent = registry.AGENTS.get(agent_key, {})
            stage = _STAGE_BY_AGENT.get(agent_key, {})
            seq = int(self._seq.get(run_id, 0)) + 1
            self._seq[run_id] = seq
            at_value = at if at is not None else self._at.get(run_id)
            started_at = at_value or now_iso()
            finished_at = at_value or now_iso()
            duration = int(duration_ms or 0)
            if not duration and item:
                duration = int(item.get("elapsed_ms") or 0)

            prompt_version = tokens = budget = None
            source = None
            if status == "success" and item:
                prompt_version = item.get("version")
                tokens = item.get("tokens")
                budget = item.get("budget", agent.get("budget"))
                source = item.get("source")
                quality = item.get("quality") or {}
                score = quality.get("score", 0)
                summary = (
                    f"{agent.get('id', '')} {agent.get('name', agent_key)} · v{prompt_version} · "
                    f"{int(tokens or 0):,} tokens · 质检 {score}"
                ).strip()
                error = None
                skip_reason = None
            elif status == "skipped":
                summary = skip_reason or "跳过"
                prompt_version = tokens = budget = None
                source = None
                error = None
            else:
                summary = error or "生成失败"
                prompt_version = tokens = budget = None
                source = None
                skip_reason = None

            tool_calls = agent_tools.build_step_tool_calls(
                self.store,
                raw,
                agent_key,
                status=status,
                item=item,
                skip_reason=skip_reason,
                missing=missing,
                change=change,
            )
            self.store.add_run_step(
                run_id,
                seq=seq,
                agent_key=agent_key,
                agent_id=agent.get("id", ""),
                agent_name=agent.get("name", agent_key),
                agent_glyph=agent.get("glyph", ""),
                stage=stage.get("key", agent.get("stage", "")),
                stage_label=stage.get("label", ""),
                stage_verb=stage.get("verb", ""),
                status=status,
                started_at=started_at,
                finished_at=finished_at,
                duration_ms=duration,
                prompt_version=prompt_version,
                tokens=tokens,
                budget=budget,
                source=source,
                error=error,
                skip_reason=skip_reason,
                summary=summary,
                tool_calls=tool_calls,
            )
        except Exception as exc:  # noqa: BLE001
            _log(f"add_step 失败（不影响主流程）：{exc}")

    # ------------------------------------------------------------------
    def finish(
        self,
        run_id: str,
        *,
        status: str | None = None,
        error: str | None = None,
        summary: str | None = None,
        at: str | None = None,
        generated: int | None = None,
        skipped: int | None = None,
        failed: int | None = None,
        change: dict | None = None,
        nothing_to_do: bool = False,
    ) -> None:
        if not run_id:
            return
        try:
            run = self.store.get_run(run_id)
            steps = list((run or {}).get("steps") or [])
            g = sum(1 for step in steps if step.get("status") == "success") if generated is None else int(generated)
            s = sum(1 for step in steps if step.get("status") == "skipped") if skipped is None else int(skipped)
            f = sum(1 for step in steps if step.get("status") == "failed") if failed is None else int(failed)
            counts = {"generated": g, "skipped": s, "failed": f, "total": g + s + f}

            if status is None:
                if error and (g + s + f) == 0:
                    status = "failed"
                elif f > 0 and g == 0:
                    status = "failed"
                elif f > 0 or s > 0:
                    status = "partial"
                else:
                    status = "success"

            if not summary:
                if nothing_to_do:
                    summary = "没有待重算的工序。"
                else:
                    summary = f"生成 {g} 条，跳过 {s} 条，失败 {f} 条。"
                    if change:
                        change_id = change.get("id", "")
                        if change.get("status") == "resolved":
                            summary += f"变更 {change_id} 已闭环。"
                        elif change.get("status") == "open":
                            remaining = change.get("remaining") or []
                            summary += f"变更 {change_id} 尚未闭环（剩余 {len(remaining)} 项）。"

            if error is None and f > 0:
                first_error = next((step.get("error") for step in steps if step.get("status") == "failed"), None)
                error = first_error or "部分工序失败"

            at_value = at if at is not None else self._at.get(run_id)
            finished_at = at_value or now_iso()
            if at_value is not None:
                duration_ms = sum(int(step.get("duration_ms") or 0) for step in steps)
            else:
                t0 = self._t0.get(run_id)
                duration_ms = int((time.perf_counter() - t0) * 1000) if t0 else sum(
                    int(step.get("duration_ms") or 0) for step in steps
                )
            self.store.finish_run(
                run_id,
                status=status,
                finished_at=finished_at,
                duration_ms=duration_ms,
                summary=summary,
                error=error,
                counts=counts,
            )
        except Exception as exc:  # noqa: BLE001
            _log(f"finish 失败（不影响主流程）：{exc}")

    # ------------------------------------------------------------------
    def run_public(self, run: dict) -> dict:
        counts = run.get("counts") or {}
        generated = int(counts.get("generated") or 0)
        skipped = int(counts.get("skipped") or 0)
        failed = int(counts.get("failed") or 0)
        kind = run.get("kind", "")
        trigger = run.get("trigger", "")
        status = run.get("status", "")
        return {
            "id": run.get("id"),
            "project_id": run.get("project_id"),
            "kind": kind,
            "kind_label": KINDS.get(kind, kind),
            "trigger": trigger,
            "trigger_label": TRIGGERS.get(trigger, TRIGGERS[DEFAULT_TRIGGER]),
            "status": status,
            "status_label": RUN_STATUS_LABELS.get(status, status),
            "change_id": run.get("change_id"),
            "started_at": run.get("started_at"),
            "finished_at": run.get("finished_at"),
            "duration_ms": int(run.get("duration_ms") or 0),
            "counts": {"generated": generated, "skipped": skipped, "failed": failed, "total": generated + skipped + failed},
            "summary": run.get("summary") or "",
            "error": run.get("error"),
        }

    def step_public(self, step: dict) -> dict:
        status = step.get("status", "")
        return {
            "seq": step.get("seq"),
            "agent_key": step.get("agent_key"),
            "agent_id": step.get("agent_id", ""),
            "agent_name": step.get("agent_name", ""),
            "agent_glyph": step.get("agent_glyph", ""),
            "stage": step.get("stage", ""),
            "stage_label": step.get("stage_label", ""),
            "stage_verb": step.get("stage_verb", ""),
            "status": status,
            "status_label": STEP_STATUS_LABELS.get(status, status),
            "started_at": step.get("started_at"),
            "finished_at": step.get("finished_at"),
            "duration_ms": int(step.get("duration_ms") or 0),
            "prompt_version": step.get("prompt_version") if status == "success" else None,
            "tokens": step.get("tokens") if status == "success" else None,
            "budget": step.get("budget") if status == "success" else None,
            "source": step.get("source") if status == "success" else None,
            "error": step.get("error") if status == "failed" else None,
            "skip_reason": step.get("skip_reason") if status == "skipped" else None,
            "summary": step.get("summary", ""),
            "tool_calls": step.get("tool_calls") or [],
        }

    def run_detail(self, run: dict) -> dict:
        steps = run.get("steps") or []
        return {"run": self.run_public(run), "steps": [self.step_public(step) for step in steps]}
