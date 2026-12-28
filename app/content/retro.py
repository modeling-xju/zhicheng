"""A12 变更感知 / A13 复盘与反馈迭代 提示词构建。

A12：严格读取 `ctx.changes` / `ctx.active_change` 与影响矩阵，按 open / 无变更 / resolved 三分支输出；
A13：严格读取 `ctx.feedback`（统计/标签/评论/系统建议），无反馈时给采集方案与基线复盘。

两个 Agent 均不写真实 PII、不编造变更/反馈/审批记录。A12 的变更数据：std/detailed 注入本模块的紧凑
变更摘要（保留字段 diff、直接/传递矩阵、进度与闭环信息；不逐 Agent 展开长原因，以控预算），concise 用
更短摘要；A13 的反馈数据：std/detailed 注入 `app.content.common.feedback_block`，concise 用紧凑摘要。
"""

from __future__ import annotations

from typing import Any

from app import registry
from .build import (
    clean_text,
    phrase,
    project_entities,
    project_name,
    project_scope,
    project_users,
)
from .common import BuildContext, compose, estimate_tokens, feedback_block

_STATE_CN = {"open": "待处理", "resolved": "已闭环", "none": "无变更"}

# A12 标准档变更摘要的 token 上限：只对状态事件保留完整块，历史事件压成单行。
_PAYLOAD_TOKEN_CAP = 880
# 标准档总 token 目标（预算 5000；留余量，超限时逐级收紧变更摘要）。
_CHANGE_STD_TARGET = 4975
_CHANGE_STD_BUDGET = 5000
_PAYLOAD_CAPS = (640, 460, 300, 160, 0)

# 标签 → (根因, 修订落点)；A13 根因诊断与示例按实际标签动态取用。
_TAG_ROOT: dict[str, tuple[str, str]] = {
    "missing_detail": (
        "任务/验收未强制逐条对账与具体交付物，模型只给清单",
        "任务段增补具体交付物与对账要求，验收加「无遗漏/可核对」",
    ),
    "missing_rubric": (
        "约束与输出格式未逐条标注课程评分点",
        "输出格式加评分点标注，验收要求逐条回应评分点",
    ),
    "too_long": (
        "任务项与示例过多，挤占硬约束与验收的注意力",
        "合并任务、示例压到 1 段，预算内优先保硬约束与验收",
    ),
    "too_short": (
        "任务/验收过简，缺少具体字段、角色与示例",
        "补关键任务项与验收条目，示例加 1 段最小可运行片段",
    ),
    "off_stack": (
        "示例/代码未按档案声明栈生成，混入未声明框架",
        "示例按声明栈动态生成 + 追加技术栈强校验约束",
    ),
    "generic": (
        "任务与示例未强制绑定项目范围、实体与角色",
        "任务/示例强制引用范围与实体，验收要求出现项目具体词",
    ),
    "unclear_output": (
        "输出结构未给节名、顺序与表格模板",
        "输出格式固定节名与表格模板，收尾强制交接摘要",
    ),
    "weak_constraints": (
        "约束缺少可验证口径，验收不可勾选",
        "约束改为可核对条目，验收改可判定阈值",
    ),
    "diagram_error": (
        "图纸语法/布局未校验，同步清单未含 A04",
        "A04 图纸入同步清单，增语法校验与回退动作",
    ),
    "other": ("原始反馈需人工复核后再归类", "逐条人工确认后落到对应 Agent 与段落"),
}

_TAG_DEFAULT = ("反馈未归入标准标签，需二次归类", "人工复核评论后归到对应 Agent 与段落")


# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------


def _clip(value: Any, limit: int = 80) -> str:
    text = clean_text(value).replace("|", "/").replace("\n", " ")
    if limit <= 0 or len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def _short_list(items: list[str], count: int = 2, limit: int = 30) -> str:
    if not items:
        return ""
    text = "、".join(items[:count])
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _fmt_avg(value: Any) -> str:
    try:
        return f"{float(value):.2f}"
    except (TypeError, ValueError):
        return "—"


# ---------------------------------------------------------------------------
# A12 变更状态 / 影响矩阵 / 紧凑摘要
# ---------------------------------------------------------------------------


def _change_state(ctx: BuildContext) -> tuple[str, dict | None]:
    """返回 (state, event)：open / resolved / none。以 active_change 为准，缺省取最近一条。"""
    events = [item for item in (ctx.changes or []) if isinstance(item, dict)]
    active = ctx.active_change if isinstance(ctx.active_change, dict) else None
    event = active or (events[-1] if events else None)
    if not event:
        return "none", None
    status = str(event.get("status") or "").lower()
    if status == "resolved":
        return "resolved", event
    if status == "open":
        return "open", event
    return "none", None


def _impact_info(event: dict) -> dict:
    impacted = [item for item in (event.get("impacted") or []) if isinstance(item, dict)]
    direct = [item for item in impacted if item.get("direct")]
    trans = [item for item in impacted if not item.get("direct")]
    total = int(event.get("total") or len(impacted) or 0)
    resolved_count = int(event.get("resolved_count") or 0)
    remaining = event.get("remaining")
    if isinstance(remaining, list):
        remaining_count = len(remaining)
    elif remaining is None:
        remaining_count = max(total - resolved_count, 0)
    else:
        try:
            remaining_count = int(remaining)
        except (TypeError, ValueError):
            remaining_count = max(total - resolved_count, 0)
    resolved_agents = [str(item) for item in (event.get("resolved_agents") or [])]
    return {
        "impacted": impacted,
        "direct": direct,
        "trans": trans,
        "total": total,
        "resolved_count": resolved_count,
        "resolved_agents": resolved_agents,
        "remaining_count": remaining_count,
    }


def _agents_brief(items: list[dict]) -> str:
    labels: list[str] = []
    for item in items:
        aid = str(item.get("agent_id") or "").strip()
        name = str(item.get("agent_name") or "").strip()
        if aid or name:
            labels.append(f"{aid} {name}".strip())
    if not labels:
        return "无"
    if len(labels) >= 6:
        first = labels[0].split(" ")[0]
        last = labels[-1].split(" ")[0]
        return f"{first}–{last}"
    return "、".join(labels)


def _impact_brief(event: dict) -> str:
    info = _impact_info(event)
    return (
        f"直接 {len(info['direct'])} 个（{_agents_brief(info['direct'])}）、"
        f"传递 {len(info['trans'])} 个（{_agents_brief(info['trans'])}）"
    )


def _change_digest(ctx: BuildContext) -> str:
    """concise 档紧凑变更摘要（仅替换 common.changes_block 时使用）。"""
    state, event = _change_state(ctx)
    if state == "none" or not event:
        return "当前无变更记录（初始基线）；按「无变更」分支输出监控/触发规则、影响映射与重生成预案，不编造具体变更编号。"
    info = _impact_info(event)
    state_cn = _STATE_CN[state]
    head = (
        f"- 变更 `{event.get('id', '')}`（v{event.get('from_version', '—')}→v{event.get('to_version', '—')}，{state_cn}）："
        f"影响 {info['total']} 个 Agent（直接 {len(info['direct'])} / 传递 {len(info['trans'])}），"
        f"已重生成 {info['resolved_count']}/{info['total']}"
    )
    if state == "resolved" and event.get("resolved_at"):
        head += f"，闭环于 {event['resolved_at']}"
    head += "。"
    lines = [head]
    for item in (event.get("changes") or []):
        if not isinstance(item, dict):
            continue
        label = clean_text(item.get("label") or item.get("field") or "字段")
        old = _clip(item.get("old", ""), 80) or "—"
        new = _clip(item.get("new", ""), 80) or "—"
        lines.append(f"- 字段 `{label}`：`{old}` → `{new}`")
    return "\n".join(lines)


def _ids_brief(items: list[dict]) -> str:
    """受影响 Agent 编号的紧凑写法：连续 3 个及以上用区间（A04–A10），零散编号逐个列出。"""
    ids: list[str] = []
    for item in items:
        aid = str(item.get("agent_id") or "").strip()
        if aid:
            ids.append(aid)
    if not ids:
        return "无"
    nums: list[int] = []
    for aid in ids:
        if not (aid.startswith("A") and aid[1:].isdigit()):
            return "、".join(ids)
        nums.append(int(aid[1:]))
    ordered = sorted(set(nums))
    parts: list[str] = []
    i = 0
    while i < len(ordered):
        j = i
        while j + 1 < len(ordered) and ordered[j + 1] == ordered[j] + 1:
            j += 1
        run = ordered[i : j + 1]
        if len(run) >= 3:
            parts.append(f"A{run[0]:02d}–A{run[-1]:02d}")
        else:
            parts.extend(f"A{num:02d}" for num in run)
        i = j + 1
    return "、".join(parts)


def _solved_brief(info: dict) -> str:
    """把 resolved_agents 的 key 列表映射为紧凑编号（如 A01–A13）。"""
    solved_ids = [
        {"agent_id": (registry.AGENTS.get(key) or {}).get("id", "")}
        for key in info["resolved_agents"]
    ]
    return _ids_brief(solved_ids) if solved_ids else "以重生成记录为准"


def _history_line(ev: dict, info: dict, status_cn: dict[str, str]) -> str:
    """历史变更单行摘要：保留字段 diff（截 36 字）、直接/传递编号与重生成进度。"""
    status = str(ev.get("status") or "").lower()
    st = status_cn.get(status, str(ev.get("status") or "—"))
    diffs: list[str] = []
    for change in (ev.get("changes") or []):
        if not isinstance(change, dict):
            continue
        label = clean_text(change.get("label") or change.get("field") or "字段")
        old = _clip(clean_text(change.get("old", "")), 36) or "—"
        new = _clip(clean_text(change.get("new", "")), 36) or "—"
        diffs.append(f"`{label}` `{old}`→`{new}`")
    direct, trans = info["direct"], info["trans"]
    tail = (
        f"直接 {len(direct)}（{_ids_brief(direct)}）/传递 {len(trans)}"
        f"（{_ids_brief(trans) if trans else '无，已逐项核对待补判'}）"
    )
    if status == "resolved":
        tail += f"；已重生成 {info['resolved_count']}/{info['total']}"
        if info["remaining_count"]:
            tail += f"，剩余 {info['remaining_count']} 个"
    else:
        tail += f"；已重生成 {info['resolved_count']}/{info['total']}，剩余 {info['remaining_count']} 个"
        if status == "open":
            tail += "；**待处理**"
    return (
        f"- 历史 {ev.get('id', '')}（v{ev.get('from_version', '—')}→v{ev.get('to_version', '—')}，{st}）："
        f"{'；'.join(diffs) if diffs else '（无字段级 diff）'}；{tail}。"
    )


def _state_lines(
    ev: dict, info: dict, status_cn: dict[str, str], val_clip: int | None = None
) -> list[str]:
    """当前状态变更的完整块：字段 diff 保留原值（`val_clip` 仅作为超预算时的兜底截断）。"""
    status = str(ev.get("status") or "").lower()
    st = status_cn.get(status, str(ev.get("status") or "—"))
    lines: list[str] = []
    head = f"### 变更 {ev.get('id', '')}（v{ev.get('from_version', '—')} → v{ev.get('to_version', '—')}，{st}"
    if status == "resolved" and ev.get("resolved_at") and ev.get("resolved_at") != ev.get("created_at"):
        head += f"，闭环于 {ev['resolved_at']}"
    head += "）"
    lines.append(head)
    meta = f"- 发生时间：{ev.get('created_at', '—')}"
    if ev.get("note"):
        meta += f"；原因：{_clip(ev.get('note'), 60).rstrip('。；; ')}"
    meta += "。"
    lines.append(meta)
    for change in (ev.get("changes") or []):
        if not isinstance(change, dict):
            continue
        label = clean_text(change.get("label") or change.get("field") or "字段")
        # 变更清单只用于闭环对账，长字段（如补充信息）保留代表性前缀即可；
        # 完整旧/新值由项目档案与变更记录承载，避免把整段长文本塞进 A12 预算。
        old = _clip(clean_text(change.get("old", "")), 72) or "—"
        new = _clip(clean_text(change.get("new", "")), 72) or "—"
        if val_clip:
            old = _clip(old, val_clip)
            new = _clip(new, val_clip)
        lines.append(f"- 字段 `{label}`：`{old}` → `{new}`")
    direct, trans = info["direct"], info["trans"]
    impact = f"- 影响矩阵：直接 {len(direct)} 个（{_ids_brief(direct)}）；传递 {len(trans)} 个"
    impact += f"（{_ids_brief(trans) if trans else '无，已逐项核对待补判'}）。"
    lines.append(impact)
    if status == "resolved":
        solved = _solved_brief(info)
        closed = (
            f"，闭环于 {ev['resolved_at']}"
            if ev.get("resolved_at") and ev.get("resolved_at") != ev.get("created_at")
            else ""
        )
        left = f"；剩余 {info['remaining_count']} 个待重生成" if info["remaining_count"] else ""
        lines.append(
            f"- 解决记录：已闭环，已重生成 {info['resolved_count']}/{info['total']}（{solved}）{closed}{left}。"
        )
    else:
        lines.append(
            f"- 进度：已重生成 {info['resolved_count']}/{info['total']}，剩余 {info['remaining_count']} 个待重生成。"
        )
    if status == "open":
        lines.append(
            "- **这是当前待处理变更**：请以它为本次变更单主对象，给下一批门禁与完成判据，不写闭环结论。"
        )
    lines.append("")
    return lines


def _assemble_payload(
    state_lines: list[str], hist_lines: list[str], archived: int, event: dict
) -> list[str]:
    """拼接状态块 + 历史单行 + 归档提示/闭环提示，供 token 预算判断与最终输出复用。"""
    out = list(state_lines) + list(hist_lines)
    trailers: list[str] = []
    if archived > 0:
        trailers.append(f"> 另有 {archived} 条更早变更已归档，不逐一展开；如需引用请以变更记录为准。")
    if str(event.get("status") or "").lower() == "resolved":
        trailers.append(
            f"> 最新变更 {event.get('id')} 当前状态为「已闭环」；本次为闭环复盘，请说明闭环情况与遗留风险，不以待处理口吻重排未完成任务。"
        )
    if trailers:
        if out and out[-1] != "":
            out.append("")
        out.extend(trailers)
    return out


def _change_payload(ctx: BuildContext, cap: int = _PAYLOAD_TOKEN_CAP) -> str:
    """A12 std/detailed 的紧凑变更数据：只对状态事件保留完整块，历史事件压成单行摘要。

    相比 `common.changes_block` 的逐 Agent 长原因矩阵，可显著降低标准档 token；同时保留
    open/resolved 分支、字段 diff、进度（已重生成 x/y、剩余）、闭环时间与“当前待处理”提示。
    `cap` 为变更摘要的 token 预算：超出时先减少历史条目，仍超出再逐级截断字段值（仅兜底）。
    """
    state, event = _change_state(ctx)
    if state == "none" or not event:
        return "当前没有任何变更记录（项目处于初始基线）。请按「无变更」分支输出监控与重生成预案，不写具体变更编号。"
    events = [item for item in (ctx.changes or []) if isinstance(item, dict)]
    ordered: list[dict] = [event]
    for item in reversed(events):
        if item is event or item.get("id") == event.get("id"):
            continue
        ordered.append(item)
    status_cn = {"open": "待处理", "resolved": "已闭环", "superseded": "已被后续变更取代"}
    state_info = _impact_info(event)
    hist_all = ordered[1:]
    state_lines: list[str] = []
    hist_lines: list[str] = []
    archived = len(hist_all)
    for val_clip in (None, 120, 64, 36):
        candidate_state = _state_lines(event, state_info, status_cn, val_clip)
        if cap > 0 and estimate_tokens("\n".join(candidate_state)) > cap:
            continue
        state_lines = candidate_state
        hist_lines = []
        archived = len(hist_all)
        if cap > 0:
            for ev in hist_all[:2]:
                candidate_hist = hist_lines + [_history_line(ev, _impact_info(ev), status_cn)]
                candidate = _assemble_payload(state_lines, candidate_hist, archived - 1, event)
                if estimate_tokens("\n".join(candidate).strip()) <= cap:
                    hist_lines = candidate_hist
                    archived -= 1
                else:
                    break
        break
    else:
        state_lines = _state_lines(event, state_info, status_cn, 36)
        hist_lines = []
        archived = len(hist_all)
    lines = _assemble_payload(state_lines, hist_lines, archived, event)
    return "\n".join(lines).strip()


def _branch_text(state: str, event: dict | None, info: dict) -> str:
    if state == "open" and event:
        return (
            f"当前为待处理变更 `{event.get('id', '')}`（v{event.get('from_version', '—')}→v{event.get('to_version', '—')}，open）："
            f"影响 {info['total']} 个 Agent（{_impact_brief(event)}），已重生成 {info['resolved_count']}/{info['total']}，"
            f"剩余 {info['remaining_count']} 个待重生成；按「待处理」分支输出。"
        )
    if state == "resolved" and event:
        return (
            f"当前最新变更 `{event.get('id', '')}` 已 resolved（已闭环，{info['resolved_count']}/{info['total']} 已重生成）："
            f"按「已闭环」分支做闭环复核，核对重生成完整性、同步项与遗留风险，不以待处理口吻重排未完成任务。"
        )
    return "当前无变更记录（初始基线）：按「无变更」分支输出监控指标/触发阈值/字段→Agent 影响映射与重生成预案，不出现具体变更编号、不编造变更单。"


def _branch_tail(state: str, event: dict | None, info: dict) -> str:
    if state == "open" and event:
        return f"待处理：确认 `{event.get('id', '')}` 影响无遗漏，给下一批门禁与完成判据，不写闭环结论。"
    if state == "resolved" and event:
        return f"已闭环：核对 `{event.get('id', '')}` 的 {info['resolved_count']}/{info['total']} 已重生成与闭环时间，复核同步项、回滚点与遗留风险，给闭环结论与遗留清单。"
    return "无变更：给监控指标/触发规则/影响映射/重生成预案，不写变更编号与闭环结论。"


def _change_example(ctx: BuildContext, state: str, event: dict | None, info: dict) -> str:
    scope_short = _short_list(project_scope(ctx)) or "核心业务范围"
    if state == "open" and event:
        diff = "；".join(
            f"`{clean_text(item.get('label') or item.get('field') or '字段')}` "
            f"`{_clip(item.get('old', ''), 56)}`→`{_clip(item.get('new', ''), 56)}`"
            for item in (event.get("changes") or [])
            if isinstance(item, dict)
        ) or "（本单无字段级 diff）"
        rows = [
            ("变更单", f"`{event.get('id', '')}`（v{event.get('from_version', '—')}→v{event.get('to_version', '—')}，待处理）："
                      f"原因=项目档案更新；字段 diff：{diff}；审批=变更评审通过（组长+指导教师，模拟留痕）；生效版本=下次发布（示例 `v0.9.0`）。"),
            ("影响矩阵", f"{_impact_brief(event)}；传递判定：未直接读字段但上游产物变化需重生成（A08 依赖 A05/A09、A10 依赖 A03/A05/A09、A11 依赖全部上游）；"
                      f"本次无传递项时须写「已逐项核对待补判」。"),
            ("重生成顺序", f"第 1 批 A01→A02→A03→A04→A05；第 2 批 A06、A07 并行（`DIFF-API` 对账）；第 3 批 A08、A09、A10；第 4 批 A11→A12→A13；"
                       f"当前 {info['resolved_count']}/{info['total']}，每批过门禁再进下一批。"),
            ("回滚与回归", f"回归：{scope_short} + 接口与错误码 + 权限 + 数据一致性 + 审计日志；回滚：`MIG` 先备份再 down + 应用回上一稳定 tag + 清缓存；"
                       f"触发：5xx>5% 或核心流程失败率>10%；决策人：发布经理。"),
        ]
        note = f"**示例（以当前变更 `{event.get('id', '')}` 为例；字段值来自上下文、已脱敏，实际数字以本次数据为准）**"
    elif state == "resolved" and event:
        rows = [
            ("闭环复核", f"`{event.get('id', '')}`（v{event.get('from_version', '—')}→v{event.get('to_version', '—')}，已闭环）："
                      f"影响 {_impact_brief(event)}；已重生成 {info['resolved_count']}/{info['total']}，闭环时间 {event.get('resolved_at') or '以变更记录为准'}。"),
            ("遗留风险", "R-01：本次新纳入的用户/角色是否同步到 A11 验收清单与 A10 权限矩阵（待复核）；R-02：旧口径测试数据是否清理（待 A05 确认）。"),
            ("回滚点", "上一稳定 tag 的回滚点保留至验收后；若验收发现越权，回滚应用并恢复 `MIG` 备份，通知干系人。"),
            ("结论", f"已闭环：{info['resolved_count']}/{info['total']} 已重生成，同步项与遗留项已登记；A13 下轮复采反馈并核对是否消除。"),
        ]
        note = f"**示例（以当前已闭环变更 `{event.get('id', '')}` 为例；字段值来自上下文、已脱敏，实际以本次输出为准）**"
    else:
        rows = [
            ("监控指标", f"字段 diff（范围/实体/目标用户）、EVM（SPI/CPI）、接口 5xx 与 P95、迁移失败与回滚次数、评审记录；覆盖 {scope_short}。"),
            ("触发规则", "任一需求字段变更 → 生成变更单（编号 `CHG-xx`）并复算影响映射；SPI<0.95 或 CPI<0.95 → A03 复算 + A12 范围止损；"
                      "接口/DB 变更 → A05 迁移 + A07 `DIFF-API` + A08 回滚点。"),
            ("影响映射", "字段→Agent 示例：范围/实体→A01–A13 直接；目标用户→A01–A07、A09–A13 直接、A08 传递；数据库→A05 直接，A06/A07/A09/A10/A11 传递（按实际矩阵复算）。"),
            ("重生成预案", "触发后从 0/13 起算：第 1 批 A01→A05，第 2 批 A06/A07，第 3 批 A08/A09/A10，第 4 批 A11→A12→A13；每批过门禁再进下一批，失败回退快照。"),
        ]
        note = "**示例（无变更分支的监控/触发/影响映射写法；以下为建议规则，实际以项目字段与矩阵为准）**"
    body = "\n".join(f"| {name} | {text} |" for name, text in rows)
    return f"{note}\n\n| 项 | 示例写法 |\n| --- | --- |\n{body}"


def _change_extended(ctx: BuildContext, state: str, event: dict | None, info: dict) -> list[str]:
    chg_ref = f"`{event.get('id', '')}`" if event else "变更编号"
    if state == "open" and event:
        branch_item = (
            f"分支正确：当前为「待处理」分支，是否以 `{event.get('id', '')}` 为主对象、覆盖 {info['total']} 个受影响 Agent，"
            f"并给 0/{info['total']} → {info['total']}/{info['total']} 的推进门禁；是否误写闭环结论。"
        )
        impact_item = (
            f"影响判定：直接/传递逐项给依据；本次矩阵为{_impact_brief(event)}，传递项按上游依赖/共享实体/共享接口补判"
            "（如 A08 依赖 A05/A09、A10 依赖 A03/A05/A09、A11 依赖全部上游），无传递项时是否说明已逐项核对待补判。"
        )
        order_item = f"重生成顺序：是否按 A01→A02→A03→A04→A05→A06/A07→A08/A09→A10→A11→A12/A13 给批次、并行点、阻塞点与门禁；当前 {info['resolved_count']}/{info['total']} 进度与剩余清单是否一致。"
        audit_item = f"审计与复盘：审批/沟通/证据（评审记录、通知、变更/REQ/API/MIG/tag 编号）是否可复核；A13 是否被要求引用 `{event.get('id', '')}` 与闭环结论；是否编造签字/聊天记录。"
    elif state == "resolved" and event:
        branch_item = (
            f"分支正确：当前为「已闭环」分支，是否以 `{event.get('id', '')}` 做闭环复核、{info['resolved_count']}/{info['total']} 已重生成、"
            "列遗留风险与回滚点，不以待处理口吻重排未完成任务。"
        )
        impact_item = (
            f"影响复核：直接/传递逐项核对；本次矩阵为{_impact_brief(event)}，重点核对传递链（如 A08 依赖 A05/A09、A10 依赖 A03/A05/A09），"
            "确认无遗漏 Agent 与无未重生成项。"
        )
        order_item = f"重生成核对：{info['resolved_count']}/{info['total']} 是否与变更记录一致、顺序是否按依赖拓扑且未跳步；闭环时间与未完成项是否如实标注。"
        audit_item = f"审计与复盘：闭环结论、遗留清单、审批/沟通留痕与证据索引是否可复核；A13 是否引用 `{event.get('id', '')}`、遗留风险与回滚点；是否编造签字/记录。"
    else:
        branch_item = "分支正确：当前为「无变更」分支，是否不出现任何具体变更编号、不编造变更单/审批记录，并给监控指标、触发阈值与重生成预案。"
        impact_item = (
            "影响映射：字段→Agent 的直接/传递判定规则是否完整（范围/实体/目标用户/数据库/技术栈等），是否说明触发后如何复算矩阵"
            "（如 A08 依赖 A05/A09、A10 依赖 A03/A05/A09、A11 依赖全部上游）。"
        )
        order_item = "重生成预案：触发后是否给出 A01→A13 的批次、并行点、阻塞点、门禁与失败回退；是否给出每批完成判据。"
        audit_item = "审计与复盘：无变更时是否给监控/采集留痕、触发后的审计字段与 A13 基线复盘衔接；是否编造变更记录或审批签字。"
    return [
        branch_item,
        impact_item,
        order_item,
        f"同步闭环：A04 图纸、A05 表结构与迁移（备份与 down）、A06/A07 接口与 `DIFF-API`/错误码、A09 日志与埋点、A08 版本/CHANGELOG/tag、A11 文档与追溯是否逐项给动作/负责 Agent/验收。",
        f"回归与回滚：回归是否覆盖受影响模块、接口契约、权限、数据一致性与日志；回滚是否含代码/迁移/配置/缓存四层、触发阈值、验证与决策人；RTO 是否与 A10 一致。",
        audit_item,
    ]


# ---------------------------------------------------------------------------
# A12 变更感知 Agent
# ---------------------------------------------------------------------------


def build_change(ctx: BuildContext) -> str:
    name = project_name(ctx)
    state, event = _change_state(ctx)
    info = _impact_info(event) if event else {"total": 0, "direct": [], "trans": [], "resolved_count": 0, "remaining_count": 0, "impacted": [], "resolved_agents": []}
    state_cn = _STATE_CN[state]
    chg_id = str(event.get("id", "")) if event else "CHG-xxxx"
    scope = phrase(project_scope(ctx), "核心业务范围")
    entities = phrase(project_entities(ctx), "核心业务实体")
    users = phrase(project_users(ctx), "目标用户")
    scope_short = _short_list(project_scope(ctx)) or "核心业务范围"
    branch = _branch_text(state, event, info)
    tail = _branch_tail(state, event, info)
    impact_brief = _impact_brief(event) if event else "直接/传递待按字段映射"

    role = (
        f"你是变更感知 Agent（A12），负责「{name}」的变更单、影响矩阵、重生成顺序与同步/回归/审计，按「{state_cn}」分支输出。"
    )

    if state == "open" and event:
        note_task = (
            f"`CHG-NOTE`：变更单摘要：编号/时间/原因/审批结论/影响等级/沟通记录/生效版本 + 逐字段 diff（脱敏，标签+旧值→新值）；"
            f"本单 `{chg_id}` 当前待处理。"
        )
        impact_task = (
            f"`IMPACT`：影响矩阵：直接 vs 传递，逐 Agent 给依据（读取字段/上游产物/共享实体/共享接口）；本次矩阵：{impact_brief}；"
            "传递判定：未直读字段但上游产物变化需重生成（如 A08 依赖 A05/A09、A10 依赖 A03/A05/A09、A11 依赖全部上游）；"
            + ("无传递项时写「已逐项核对待补判」。" if not info["trans"] else "逐项说明传递链与补判方法。")
        )
        order_task = (
            f"`ORDER`：重生成顺序：按依赖拓扑（A01→A02→A03→A04→A05→A06/A07→A08/A09→A10→A11→A12/A13）给批次、并行点、阻塞点与门禁；"
            f"当前 {info['resolved_count']}/{info['total']} 已重生成。"
        )
        concise_one = (
            f"`CHG-NOTE`+`IMPACT`：变更单（编号/原因/diff 脱敏/审批沟通/生效版本）；"
            f"直接/传递影响矩阵（{impact_brief}）与依据。"
        )
        concise_two = (
            f"`ORDER`：重生成顺序（A01→A05→A06/A07→A08/A09→A10→A11→A12/A13）与批次/门禁；"
            f"当前 {info['resolved_count']}/{info['total']} 已重生成。"
        )
        output = (
            "输出 7 节：`CHG-NOTE`（变更单）/`IMPACT`/`ORDER`/`SYNC`/`REGRESS`/`AUDIT`/分支结论与交接摘要；"
            "表格优先，编号、进度、阈值与责任人可核对。"
        )
        concise_output = (
            f"输出 6 节：变更单/影响矩阵/重生成顺序/同步清单/回归与回滚/审计与结论；"
            f"须含 `{chg_id}`、直接/传递判定与 {info['resolved_count']}/{info['total']} 进度，末尾交接摘要。"
        )
    elif state == "resolved" and event:
        resolved_at = clean_text(event.get("resolved_at")) or "以变更记录为准"
        note_task = (
            f"`CHG-NOTE`：闭环变更单摘要：编号/时间/原因/字段 diff（脱敏）/审批与沟通留痕/生效版本；"
            f"`{chg_id}` 已闭环（{info['resolved_count']}/{info['total']} 已重生成，闭环时间 {resolved_at}），复核结论写「已闭环」。"
        )
        impact_task = (
            f"`IMPACT`：闭环影响复核：直接 vs 传递与本次矩阵（{impact_brief}）对账，重点核对传递链（A08 依赖 A05/A09、A10 依赖 A03/A05/A09、A11 依赖全部上游）；"
            "确认无遗漏 Agent、无未重生成项，并与重生成清单/证据对账。"
        )
        order_task = (
            f"`ORDER`：重生成核对：按依赖拓扑（A01→A02→A03→A04→A05→A06/A07→A08/A09→A10→A11→A12/A13）核对 {info['resolved_count']}/{info['total']} 已重生成与闭环时间，"
            "标出跳步/返工/补跑项及门禁结论。"
        )
        concise_one = (
            f"`CHG-NOTE`+`IMPACT`：闭环变更单（编号/字段 diff 脱敏/审批沟通/闭环时间）；"
            f"直接/传递矩阵（{impact_brief}）复核无遗漏、无未重生成项。"
        )
        concise_two = (
            f"`ORDER`：按依赖拓扑核对 {info['resolved_count']}/{info['total']} 已重生成与闭环时间，标跳步/补跑项。"
        )
        output = (
            "输出 7 节：`CHG-NOTE`（闭环变更单）/`IMPACT`/`ORDER`/`SYNC`/`REGRESS`/`AUDIT`/闭环结论与交接摘要；"
            "表格优先，编号、进度、回滚点与遗留风险可核对。"
        )
        concise_output = (
            f"输出 6 节：闭环变更单/影响矩阵/重生成核对/同步清单/回归与回滚/审计与闭环结论；"
            f"须含 `{chg_id}`、{info['resolved_count']}/{info['total']} 进度与遗留风险，末尾交接摘要。"
        )
    else:
        note_task = (
            f"`CHG-NOTE`：无变更说明（不写具体变更编号）：给监控指标（字段 diff、EVM、接口 5xx/P95、迁移失败、评审记录）、触发阈值与基线快照；范围 {scope}；实体 {entities}。"
        )
        impact_task = (
            "`IMPACT`：字段→Agent 影响映射（范围/实体/目标用户/数据库/技术栈分别触发哪些直接/传递 Agent）；"
            "传递判定：未直读字段但上游变化需重生成（如 A08 依赖 A05/A09、A10 依赖 A03/A05/A09、A11 依赖全部上游），给触发后复算方法。"
        )
        order_task = (
            "`ORDER`：重生成预案：触发后按 A01→A02→A03→A04→A05→A06/A07→A08/A09→A10→A11→A12/A13 分批，"
            "标并行点/阻塞点/门禁与每批完成判据。"
        )
        concise_one = (
            f"`CHG-NOTE`+`IMPACT`：无变更说明（不写编号）+ 监控指标/触发阈值；"
            f"字段→Agent 影响映射（覆盖 {scope}；实体：{entities}；用户：{users}）与传递判定规则。"
        )
        concise_two = "`ORDER`：重生成预案：触发后按 A01→…→A12/A13 分批，标并行点、门禁与完成判据。"
        output = (
            "输出 7 节：`CHG-NOTE`（无变更说明与监控/触发规则）/`IMPACT`/`ORDER`/`SYNC`/`REGRESS`/`AUDIT`/结论与交接摘要；"
            "表格优先，监控指标、触发阈值与负责 Agent 可核对。"
        )
        concise_output = (
            "输出 6 节：无变更说明/影响映射/重生成预案/同步清单/回归与回滚准备/审计与结论；"
            "须含监控指标、触发阈值与 A01–A13 影响映射，不含具体变更编号，末尾交接摘要。"
        )

    tasks = [
        note_task,
        impact_task,
        order_task,
        "`SYNC`：同步清单（逐项：动作/负责 Agent/验收）：A03 EVM 复算（预算/进度/成本变更时重算 SPI/CPI/偏差）、A04 图纸、A05 表结构/迁移（备份/down）、A06/A07 契约与 `DIFF-API`/错误码、A09 日志埋点、A08 版本/CHANGELOG/tag、A11 文档/追溯矩阵。",
        "`REGRESS`：回归与回滚：回归范围（受影响模块+接口契约+权限+数据一致性+日志）、回滚方案（代码/迁移/配置/缓存四层，含备份恢复）、触发阈值、验证方法与决策人；RTO 与 A10 对齐。",
        "`AUDIT`：审计与沟通：评审/审批记录（角色、时间、结论）、干系人通知、审计条目（变更/REQ/API/MIG/版本/tag 编号）、证据索引与未决事项；联动 A13 复采反馈与 A11 留痕。",
        f"分支收尾：{tail}",
    ]
    concise_tasks = [
        concise_one,
        concise_two,
        "`SYNC`+`REGRESS`：A03 EVM 复算（预算/进度变更时）、A04 图纸、A05 迁移（备份/down）、A06/A07 接口与 `DIFF-API`、A09 日志、A08 版本/回滚、A11 文档；回归、四层回滚、阈值与决策人。",
        f"`AUDIT`+收尾：审批/沟通/审计/证据索引；{tail}",
    ]

    acceptance = [
        f"`CHG-NOTE` 含编号/原因/字段 diff（脱敏）/审批与沟通/生效版本，数据与当前变更一致（{chg_id}，{state_cn}）。",
        "`IMPACT` 区分直接/传递并逐项给依据；本次影响（" + (impact_brief if event else "字段→Agent 映射规则") + "）无遗漏，传递判定规则说明清楚。",
        f"`ORDER` 重生成顺序遵循依赖拓扑并标批次/并行点/门禁；当前进度与变更记录一致（{info['resolved_count']}/{info['total']} 已重生成）。",
        "`SYNC` 覆盖 A04/A05/A06/A07/A08/A09/A11 与 `DIFF-API`/`MIG`，逐项给动作、负责 Agent 与验收。",
        "`REGRESS` 含回归范围、四层回滚、触发阈值、验证与决策人；`AUDIT` 含评审/通知/审计/证据与未决事项。",
        {
            "open": f"分支结论为「待处理」：给下一批门禁与完成判据，不写闭环结论；已核 {chg_id} 全部 {info['total']} 个受影响 Agent。",
            "resolved": f"分支结论为「已闭环」：复核 {chg_id} 的 {info['resolved_count']}/{info['total']} 已重生成、同步项、回滚点与遗留风险，给闭环结论与遗留清单。",
            "none": "分支为「无变更」：不给具体变更编号、不编造变更单；监控指标/触发阈值/影响映射/重生成预案齐全。",
        }[state],
    ]
    concise_acceptance = [
        f"`CHG-NOTE`+`IMPACT` 含 {chg_id if event else '无变更说明'}、diff 脱敏与直接/传递判定。",
        f"`ORDER` 顺序遵循依赖并标批次/门禁，进度与记录一致（{info['resolved_count']}/{info['total']}）。",
        "`SYNC`+`REGRESS` 覆盖 A04/A05/A06/A07/A08/A09/A11 与 `DIFF-API`/`MIG`；回归/回滚/阈值/决策人齐全。",
        f"`AUDIT` 含审批/沟通/审计/证据；分支结论为「{state_cn}」且与当前状态一致，有交接摘要。",
    ]

    constraints = [
        f"以当前 `changes`/`active_change` 与影响矩阵为准：编号、字段、旧值/新值、进度（{info['resolved_count']}/{info['total']}）不得改写或臆造；{state_cn} 分支不得混用其他分支结论。",
        "diff 仅写字段标签与脱敏值；不出现真实姓名/学号/手机号/密钥；审批与沟通只给角色、模板与留痕字段，不编造真实签字或聊天记录。",
        "重生成顺序遵循依赖拓扑；迁移含备份与 down，回滚含代码/迁移/配置/缓存四层与验证；回归覆盖接口契约、权限、数据一致性与日志。",
        "与 A03 EVM、A05 迁移、A08 版本/回滚、A09 日志埋点、A11 文档/追溯、A13 复盘互指；预算/进度/成本字段变更必须联动 A03 复算 SPI/CPI/偏差并写入审计；未验证项与未决事项如实标注。",
    ]
    concise_constraints = [
        f"以当前变更与影响矩阵为准，不臆造编号/字段/进度；按「{state_cn}」分支输出。",
        "diff 脱敏、不写真实 PII/密钥；审批/沟通给角色/模板/留痕，不编造签字与聊天记录。",
        "顺序遵循依赖；回滚/迁移可执行；联动 A05/A08/A09/A11/A13，未验证项如实标注。",
    ]

    forbidden = [
        "禁止不读当前变更字段就套通用影响矩阵；禁止把传递影响写成直接或省略传递判定。",
        "禁止编造审批签字/通知记录/证据链接；禁止在无变更分支输出任何具体变更编号或虚构变更单。",
        "禁止跳过回归、回滚、审计或闭环复核；禁止只列受影响 Agent 而不给重生成顺序与同步动作。",
    ]
    concise_forbidden = [
        "禁止套用无关矩阵；禁止把传递写成直接或省略判定。",
        "禁止编造审批/沟通记录与变更编号；禁止跳过回滚、回归、审计与闭环复核。",
    ]

    notes = {
        "PM-CHANGE": "变更单/diff/审批沟通/审计闭环",
        "PM-INTEGRATION": "影响矩阵、重生成顺序与图纸-迁移-接口-日志-版本-文档同步",
        "SE-MAINT": "回归、回滚、热修与可复现",
        "CHANGE": "按 open/无变更/resolved 分支，影响完整、可回滚、闭环可验",
        "TRACE": "CHG/REQ/API/MIG/版本/tag 互指",
    }
    concise_notes = {
        "PM-CHANGE": "变更单/diff/审批沟通/审计",
        "PM-INTEGRATION": "影响/顺序/同步闭环",
        "SE-MAINT": "回归/回滚/热修",
        "CHANGE": "影响完整、可回滚、按状态分支",
        "TRACE": "CHG/REQ/API/MIG 互指",
    }

    next_note = (
        "下游：A13 复盘（变更单、影响矩阵、闭环结论与遗留风险必读）；"
        "A11/A08/A09/A05 按 `SYNC` 同步并回填证据。"
    )

    def _spec(payload_text: str) -> dict[str, Any]:
        return {
            "role": role,
            "tasks": "\n".join(f"{idx}. {item}" for idx, item in enumerate(tasks, start=1)),
            "output": output,
            "acceptance": acceptance,
            "constraints": concise_constraints if ctx.detail == "concise" else constraints,
            "forbidden": concise_forbidden if ctx.detail == "concise" else forbidden,
            "concise_tasks": "\n".join(f"{idx}. {item}" for idx, item in enumerate(concise_tasks, start=1)),
            "concise_output": concise_output,
            "concise_acceptance": concise_acceptance,
            "examples": _change_example(ctx, state, event, info),
            "extended": _change_extended(ctx, state, event, info),
            "rubric_notes": concise_notes if ctx.detail == "concise" else notes,
            "next_note": next_note,
            "upstream_extra": payload_text,
        }

    if ctx.detail == "concise":
        return compose(ctx, _spec(_change_digest(ctx)))[0]
    payload = _change_payload(ctx)
    text, meta = compose(ctx, _spec(payload))
    # 标准档安全阀：历史变更/字段值较多时逐级收紧摘要，确保不超预算（尽量留余量）。
    if ctx.detail == "standard":
        for cap in _PAYLOAD_CAPS:
            if int(meta.get("tokens") or 0) <= _CHANGE_STD_TARGET:
                break
            payload = _change_payload(ctx, cap)
            text, meta = compose(ctx, _spec(payload))
    return text


# ---------------------------------------------------------------------------
# A13 反馈视图 / 紧凑摘要
# ---------------------------------------------------------------------------


def _feedback_view(ctx: BuildContext) -> dict:
    fb = ctx.feedback if isinstance(ctx.feedback, dict) else {}
    items = [item for item in (fb.get("items") or []) if isinstance(item, dict)]
    count = int(fb.get("count") or len(items) or 0)
    has = count > 0
    tags = {str(k): int(v) for k, v in (fb.get("tags") or {}).items() if v}
    outcomes = {str(k): int(v) for k, v in (fb.get("outcomes") or {}).items() if v}
    by_agent = [item for item in (fb.get("by_agent") or []) if isinstance(item, dict)]
    suggestions = [item for item in (fb.get("suggestions") or []) if isinstance(item, dict)] if has else []
    avg = _fmt_avg(fb.get("avg_rating")) if has else "—"
    tag_items = sorted(tags.items(), key=lambda kv: (-kv[1], kv[0]))
    tag_text = "、".join(f"{registry.tag_label(k)}×{v}" for k, v in tag_items)
    tag_short = "、".join(f"{registry.tag_label(k)}（{v}）" for k, v in tag_items[:4])
    outcome_text = "、".join(f"{registry.outcome_label(k)} {v} 条" for k, v in outcomes.items())
    by_agent_text = "、".join(
        f"{item.get('agent_id', '')} {_fmt_avg(item.get('avg_rating'))}" for item in by_agent if item.get("agent_id")
    )
    agent_ids = "、".join(str(item.get("agent_id", "")) for item in by_agent if item.get("agent_id"))
    sug_text = "、".join(f"{item.get('id', '')}（{item.get('title', '')}）" for item in suggestions)
    sug_ids = "、".join(str(item.get("id", "")) for item in suggestions)
    low_items = sorted(
        [item for item in items if clean_text(item.get("comment"))],
        key=lambda item: (int(item.get("rating") or 5), str(item.get("agent_id") or "")),
    )[:2]
    comment_brief = "；".join(
        f"{item.get('agent_id', '')}「{_clip(item.get('comment', ''), 26)}」" for item in low_items
    )
    return {
        "count": count,
        "has": has,
        "avg": avg,
        "tags": tags,
        "tag_items": tag_items,
        "tag_text": tag_text or "无",
        "tag_short": tag_short or "无",
        "outcome_text": outcome_text or "—",
        "by_agent": by_agent,
        "by_agent_text": by_agent_text or "—",
        "agent_ids": agent_ids or "待采集",
        "suggestions": suggestions,
        "sug_text": sug_text or "无",
        "sug_ids": sug_ids or "无",
        "items": items,
        "low_items": low_items,
        "comment_brief": comment_brief or "无",
    }


def _feedback_digest(fb: dict) -> str:
    if not fb["has"]:
        return "当前尚无反馈（0 条）；按「无反馈」分支输出基线复盘、采集方案与首轮验证计划，不编造均分、标签或系统建议。"
    sug_brief = "、".join(
        f"{item.get('id', '')}（{_clip(item.get('title', ''), 12)}）" for item in fb["suggestions"]
    ) or "无"
    return "\n".join(
        [
            f"- {fb['count']} 条，均分 {fb['avg']} / 5；结果：{fb['outcome_text']}。",
            f"- 问题标签：{fb['tag_text']}。",
            f"- 按 Agent：{fb['by_agent_text']}。",
            f"- 系统建议：{sug_brief}。",
            f"- 低分评论：{fb['comment_brief']}。",
        ]
    )


def _loop_state(ctx: BuildContext) -> tuple[str, dict | None]:
    state, event = _change_state(ctx)
    return state, event


def _loop_short(ctx: BuildContext) -> str:
    state, event = _loop_state(ctx)
    if state == "resolved" and event:
        return f"引用 A12 已闭环记录（`{event.get('id', '')}`）与遗留风险，核对相关反馈是否消除。"
    if state == "open" and event:
        return f"`{event.get('id', '')}` 待重生成：相关 Agent 反馈标注「待重生成后复采」。"
    return ""


def _feedback_example(ctx: BuildContext, fb: dict) -> str:
    scope_short = _short_list(project_scope(ctx)) or "核心业务范围"
    fe = clean_text(ctx.stacks.get("frontend")) or "声明的前端栈"
    if fb["has"]:
        low_lines = "；".join(
            f"{item.get('agent_id', '')} {item.get('rating', 0)}★「{_clip(item.get('comment', ''), 32)}」"
            for item in fb["low_items"]
        )
        root_parts: list[str] = []
        for tag, _cnt in fb["tag_items"][:2]:
            root, fix = _TAG_ROOT.get(tag, _TAG_DEFAULT)
            root_parts.append(f"{registry.tag_label(tag)}：{root} → 落点：{fix}")
        root_text = "；".join(root_parts) or "无标签时按评论人工归类"
        template_parts: list[str] = []
        for item in fb["low_items"][:2]:
            aid = str(item.get("agent_id") or "")
            tags = [str(t) for t in (item.get("issue_tags") or [])]
            tag = tags[0] if tags else "other"
            _root, fix = _TAG_ROOT.get(tag, _TAG_DEFAULT)
            template_parts.append(f"{aid}（{registry.tag_label(tag)}）→ {fix}；给改写后的示例句与验收")
        template_text = "；".join(template_parts) or "按被反馈 Agent 逐段落给出保留/改写/新增/删除"
        by_agent_sorted = sorted(
            fb["by_agent"], key=lambda item: (float(item.get("avg_rating") or 5), str(item.get("agent_id") or ""))
        )
        p0 = by_agent_sorted[0] if by_agent_sorted else {}
        p1 = by_agent_sorted[1] if len(by_agent_sorted) > 1 else {}
        plan_text = (
            f"P0：{p0.get('agent_id', '—')}（均分 {_fmt_avg(p0.get('avg_rating'))}）；"
            f"P1：{p1.get('agent_id', '—')}（{_fmt_avg(p1.get('avg_rating'))}）；P2：其余被反馈 Agent；"
            "指标：均分 ≥3.50、标签频次下降 ≥50%、复采 ≥3 条/Agent；时间盒 1 周，未达阈值回退模板。"
        )
        rows = [
            ("`REVIEW`", f"{fb['count']} 条，均分 {fb['avg']}；结果：{fb['outcome_text']}；标签：{fb['tag_text']}；"
                       f"按 Agent：{fb['by_agent_text']}；项目范围：{scope_short}；低分评论：{low_lines}。"),
            ("根因", root_text),
            ("`TEMPLATE`", f"{template_text}；示例按声明栈（{fe}）生成，涉及评分点时在输出格式逐条标注。"),
            ("`PREF`", f"系统建议：{fb['sug_text']}；逐条给采纳/修正/驳回与理由（如切精简须保留对账与示例，避免丢细节）；"
                     "偏好项：详细度、预算（3200/5000/6800）、示例与扩展检查、额外检查、上下文范围。"),
            ("`ITER-PLAN`", plan_text),
        ]
        note = f"**示例（基于当前 {fb['count']} 条反馈的写法；数字、标签与评论以本次上下文为准）**"
    else:
        rows = [
            ("基线", "当前反馈 0 条。基线：三档预算 3200/5000/6800、默认档位 standard、示例开启、评分点覆盖以 A11 追溯矩阵为准；目标：首轮采集 ≥3 条/项目。"),
            ("采集方案", f"渠道：生成后一键评分+标签+可选评论；字段：Agent、档位、评分 1–5、结果（有效/部分/失败）、问题标签、评论、版本；"
                     f"频率：每次生成后即采、每周汇总；范围：{scope_short} 相关 Agent 优先。"),
            ("复盘节奏", "第 1 周基线测量；第 2 周选 2 个 Agent 试点模板修订；第 3 周复采对比均分与标签；无改善则回退模板。"),
        ]
        note = "**示例（无反馈时的基线复盘与采集方案；以下为建议基线，实际以项目预算与评分点为准）**"
    body = "\n".join(f"| {name} | {text} |" for name, text in rows)
    return f"{note}\n\n| 项 | 示例写法 |\n| --- | --- |\n{body}"


def _feedback_extended(ctx: BuildContext, fb: dict) -> list[str]:
    if fb["has"]:
        sug_ref = fb["sug_ids"] if fb["suggestions"] else "无系统建议"
        pref_item = (
            f"偏好与建议：逐条评估系统建议（{sug_ref}）的采纳/修正/驳回、理由与副作用；详细度/预算/示例/额外检查调整须匹配内容缺口，"
            "不能用降预算或删示例掩盖缺内容；调整后是否保持评分点与硬约束。"
        )
    else:
        pref_item = (
            "偏好与建议：当前 0 条反馈，不引用或编造不存在的系统建议；给偏好基线（档位/预算 3200/5000/6800/示例/额外检查）与采集后的调整触发规则，"
            "并说明不能用降预算或删示例掩盖内容缺口。"
        )
    return [
        "数据一致：复盘数字（条数/均分/结果分布/标签/按 Agent 均分）与上下文一致；空反馈时明确 0 条，不出现虚构均分、标签或系统建议。",
        "根因深度：每个出现标签有现象→根因→修订落点，区分模板缺口/约束缺失/示例缺失/上下文不足/预算错配；不把单条评论泛化为普遍问题。",
        "模板修订：逐 Agent、逐段落（角色/任务/约束/验收/示例/输出格式/上下文）给可执行改法（保留/改写/新增/删除+示例句），并标对应评分点与验收变化。",
        pref_item,
        "迭代与指标：P0/P1/P2 按影响×成本排序；指标含均分、一次通过率、返工率、标签频次、平均 token、时延及阈值；含时间盒、复采与回退。",
        "防过拟合与联动：样本量/置信度标注、保留反例、跨项目/档位验证；引用 A12 变更闭环与遗留风险（如有）、A11 文档留痕；不写真实 PII 或虚构评价人。",
    ]


def _loop_extra(ctx: BuildContext) -> str:
    state, event = _loop_state(ctx)
    if state == "resolved" and event:
        return (
            f"当前变更 `{event.get('id', '')}` 已闭环（{event.get('resolved_count', 0)}/{event.get('total', 0)} 已重生成）："
            f"复盘须引用 A12 已闭环记录与遗留风险，核对相关反馈是否已消除。"
        )
    if state == "open" and event:
        return (
            f"当前变更 `{event.get('id', '')}` 待处理（{event.get('resolved_count', 0)}/{event.get('total', 0)} 已重生成）："
            "受影响 Agent 的反馈标注「待重生成后复采」，不与本轮根因混淆。"
        )
    return ""


# ---------------------------------------------------------------------------
# A13 复盘与反馈迭代 Agent
# ---------------------------------------------------------------------------


def build_feedback(ctx: BuildContext) -> str:
    name = project_name(ctx)
    fb = _feedback_view(ctx)
    loop_extra = _loop_extra(ctx)
    loop_short = _loop_short(ctx)
    scope = phrase(project_scope(ctx), "核心业务范围")
    entities = phrase(project_entities(ctx), "核心业务实体")
    users = phrase(project_users(ctx), "目标用户")
    scope_short = _short_list(project_scope(ctx)) or "核心业务范围"
    entities_short = _short_list(project_entities(ctx)) or "核心业务实体"

    role = (
        f"你是复盘与反馈迭代 Agent（A13），基于「{name}」反馈做复盘、标签根因、逐 Agent/逐段落修订、偏好调整与迭代计划；"
        "用统计与标签说话、防过拟合，为 A11、A12 与下一轮生成提供依据。"
    )

    _ai_domain = any(w in " ".join([name, *project_scope(ctx), *project_entities(ctx)]) for w in ("提示词", "评测", "模型", "Prompt", "Eval"))
    evidence = (
        "证据源：缺陷单（Defect）、评测运行（EvalRun）、评分卡（RubricItem）；无数据标注「待接入」，不编造。"
        if _ai_domain
        else "证据源：问题/缺陷记录、测试运行记录、评分项；无数据标注「待接入」，不编造。"
    )
    if fb["has"]:
        review_task = (
            f"`REVIEW`：总体复盘：结合范围（{scope}），用样本量/均分/结果分布/标签分布/按 Agent 均分"
            f"（{fb['by_agent_text']}）与低分评论（{fb['comment_brief']}）给总体结论、亮点与问题；结论必须引用具体反馈；{evidence}"
        )
        root_task = (
            f"标签根因：逐标签（{fb['tag_short']}）写 现象→根因（模板缺口/约束缺失/示例缺失/上下文不足/预算错配）→影响 Agent→修订落点"
            "（角色/任务/约束/验收/示例/输出格式/上下文）；未出现标签不硬凑。"
        )
        template_task = (
            f"`TEMPLATE`：逐 Agent、逐段落给修订（保留/改写/新增/删除+理由+示例句）；优先被反馈 Agent（{fb['agent_ids']}），"
            "标对应评分点与验收变化；不为单条评论逐字打补丁。"
        )
        pref_task = (
            f"`PREF`：偏好调整：详细度、预算（3200/5000/6800）、示例与扩展检查、额外检查（技术栈强校验/评分点对齐等）、上下文范围；"
            f"逐条评估系统建议（{fb['sug_text']}）采纳/修正/驳回及副作用（如切精简是否丢细节）。"
        )
        concise_review = (
            f"`REVIEW`+根因：{fb['count']} 条 / 均分 {fb['avg']} / 标签（{fb['tag_short']}）/ 按 Agent（{fb['by_agent_text']}）；"
            f"结合 {scope_short} 与低分评论，逐标签给现象→根因→落点。"
        )
        concise_template = (
            f"`TEMPLATE`：逐 Agent、逐段落给修订（覆盖 {fb['agent_ids']}），标评分点与示例句；{loop_short or '优先修高影响项。'}"
        )
        concise_pref = (
            f"`PREF`：逐条评估 {fb['sug_ids']}（采纳/修正/驳回+理由）；含详细度/预算/示例/额外检查，不以降预算掩盖缺口。"
        )
        concise_plan = "`ITER-PLAN`+`METRIC`：P0/P1/P2、指标阈值、时间盒与回退、防过拟合；联动 A12 闭环与 A11 留痕。"
    else:
        review_task = (
            f"`REVIEW`：空反馈基线复盘：说明 0 条反馈；给基线指标（三档预算 3200/5000/6800、默认档位、评分点覆盖）与首轮采集方案"
            f"（渠道/字段/频率/样本量），采集范围优先覆盖 {scope} 与 {entities}；{evidence}不编造均分、标签或系统建议。"
        )
        root_task = (
            evidence + "标签根因方法：给标签字典与根因分析模板（现象→根因→修订落点），作为首轮采集后的分析框架；"
            "不预判具体标签或 Agent 问题。"
        )
        template_task = (
            "`TEMPLATE`：模板修订预备：给最可能出问题的段落检查清单（评分点对齐/技术栈/约束/验收/示例）与试点 Agent 选择规则；"
            "待首轮采集后落到具体 Agent 与段落，不预判具体缺陷。"
        )
        pref_task = (
            "`PREF`：偏好基线：给默认档位、预算（3200/5000/6800）、示例与扩展检查、额外检查的建议基线与调整触发规则"
            "（如均分低或标签集中时切换）；不引用不存在的系统建议。"
        )
        concise_review = (
            f"`REVIEW`：空反馈基线复盘：说明 0 条反馈；给基线指标（三档预算/默认档位/评分点覆盖）与首轮采集方案"
            f"（渠道/字段/频率/样本量），范围覆盖 {scope_short}；不编造均分/标签/建议。"
        )
        concise_template = (
            "`TEMPLATE`：给段落检查清单与试点 Agent 选择规则，首轮复采后落到具体 Agent 与段落；不预判具体问题。"
        )
        concise_pref = (
            "`PREF`：给偏好基线（档位/预算/示例/额外检查）与调整触发规则；不引用不存在的系统建议。"
        )
        concise_plan = "`ITER-PLAN`+`METRIC`：采集→基线→试点修订→复采；指标、负责人、时间盒与回退；含防过拟合与 A12 闭环/遗留风险（如有）。"

    loop_task = f"变更闭环：{loop_extra}" if loop_extra else ""
    tasks = [item for item in [review_task, root_task, template_task, pref_task] if item]
    tasks.extend(
        [
            "`ITER-PLAN`：迭代优先级（P0/P1/P2 × 影响 × 成本）与排期；每项含改动→回归→复采→指标阈值、负责人/时间盒/回退；先用 1–2 个 Agent 试点再推广。",
            "`METRIC`+防过拟合：建立基线与目标指标（均分、一次通过率、返工率、标签频次、平均 token、时延）；样本量<3 或单条反馈只作线索、标置信度；保留反例与跨项目/档位验证；联动 A12 变更闭环与 A11 文档留痕。",
        ]
    )
    if loop_task:
        tasks.append(loop_task)

    concise_tasks = [concise_review, concise_template, concise_pref, concise_plan]
    if loop_extra:
        concise_tasks.append(f"闭环联动：{loop_short}")

    output = (
        "输出 7 节：`REVIEW`/标签根因/`TEMPLATE`/`PREF`/`ITER-PLAN`/`METRIC`/交接摘要；"
        "表格优先，统计数字、反馈条目、Agent、段落与评分点一一对应。"
    )
    concise_output = (
        "输出 6 节：复盘/标签根因/模板修订/偏好调整/迭代计划+指标/交接摘要；"
        "每个结论给数据依据与落点（Agent+段落）。"
    )

    if fb["has"]:
        acceptance = [
            f"`REVIEW` 基于当前反馈统计（{fb['count']} 条、均分 {fb['avg']}、结果分布、标签分布、按 Agent 均分），引用具体评论；不编造反馈。",
            f"标签根因覆盖出现的问题标签（{fb['tag_short']}），每条含现象→根因→修订落点；未出现标签不硬凑。",
            f"`TEMPLATE` 逐 Agent、逐段落给修订，覆盖被反馈 Agent（{fb['agent_ids']}），标对应评分点与验收变化。",
            f"`PREF` 对系统建议（{fb['sug_ids']}）逐条采纳/修正/驳回并给理由；含详细度/预算/示例/额外检查；不以降预算掩盖缺口。",
            "`ITER-PLAN` 含 P0/P1/P2、指标阈值、时间盒与回退；`METRIC` 含基线与防过拟合（样本量/置信度/反例）。",
        ]
        concise_acceptance = [
            f"`REVIEW`+根因：基于 {fb['count']} 条、均分 {fb['avg']} 与标签分布，覆盖出现标签（{fb['tag_short']}）的现象→根因→落点，引用具体评论。",
            f"`TEMPLATE`：逐 Agent、逐段落修订（覆盖 {fb['agent_ids']}），标评分点与示例句。",
            f"`PREF`：逐条评估 {fb['sug_ids']}（采纳/修正/驳回+理由），含详细度/预算/示例/额外检查，不以降预算掩盖缺口。",
            "`ITER-PLAN`+`METRIC`：P0/P1/P2、指标阈值、时间盒与回退；含防过拟合与 A12 闭环/遗留风险（如有）。",
        ]
    else:
        acceptance = [
            "`REVIEW` 说明当前 0 条反馈，给基线指标与首轮采集方案（渠道/字段/频率/样本量）；不编造均分、标签或系统建议。",
            "标签根因方法：给标签字典与根因分析模板（现象→根因→修订落点），作为首轮采集后的分析框架，不预判具体标签。",
            "`TEMPLATE` 给待验证的段落检查清单与试点 Agent 选择规则，首轮复采后落到具体 Agent 与段落。",
            "`PREF` 给偏好基线（档位/预算/示例/额外检查）与调整触发规则（如均分低或标签集中时切换）；不引用不存在的系统建议。",
            "`ITER-PLAN` 含采集→基线测量→试点修订→复采的节奏、指标、负责人与回退；`METRIC` 含 0 条基线说明与防过拟合规则。",
        ]
        concise_acceptance = [
            "`REVIEW`：说明 0 条反馈；给基线指标与首轮采集方案（渠道/字段/频率/样本量），范围覆盖项目，不编造均分/标签/建议。",
            "标签根因方法：给标签字典与「现象→根因→落点」分析模板，不预判具体标签。",
            "`TEMPLATE`+`PREF`：给段落检查清单、试点选择规则、偏好基线与调整触发规则；不引用不存在的系统建议。",
            "`ITER-PLAN`+`METRIC`：采集→基线→试点修订→复采；指标、负责人、时间盒与回退；含防过拟合与 A12 闭环/遗留风险（如有）。",
        ]

    if loop_extra and fb["has"]:
        acceptance.append(f"变更闭环：{loop_extra}")

    constraints = [
        "只基于 `ctx.feedback` 的统计/标签/评论与 `active_change` 状态；不编造反馈、均分、标签或系统建议；0 条或样本<3 时如实标注低置信。",
        f"模板修订落到 Agent 与段落并给可执行改法；尊重三档预算 3200/5000/6800 与课程评分点（{clean_text(ctx.labels.get('course_profile')) or '课程要求'}），不以空话代替。",
        "防过拟合：单条反馈仅作线索，至少跨 2 轮或跨项目/档位验证；保留反例与回退方案，不逐字打补丁。",
        "与 A12 变更闭环、A11 文档留痕联动；偏好调整说明对详细度/预算/示例/额外检查的影响；不写真实 PII 或虚构评价人。",
    ]
    concise_constraints = [
        "只基于反馈统计/标签/评论与变更状态；不编造反馈、均分、标签或系统建议；0 条或样本<3 标低置信。",
        "修订落到具体 Agent 与段落；尊重三档预算 3200/5000/6800 与评分点；不以空话或降预算代替内容修补。",
        "单条反馈仅作线索、跨轮验证防过拟合；联动 A12 闭环与 A11 留痕；不写真实 PII 或虚构评价人。",
    ]

    forbidden = [
        "禁止编造反馈条目、均分、标签或系统建议；禁止把单条评论当普遍结论。",
        "禁止空泛建议与不落到 Agent/段落的修订；禁止用降预算或删示例掩盖内容缺口。",
        "禁止忽略 A12 变更闭环与遗留风险；禁止无验证的偏好变更与真实 PII/虚构评价人。",
    ]
    concise_forbidden = [
        "禁止编造反馈数据、均分、标签或系统建议；禁止把单条评论当普遍结论。",
        "禁止空泛修订与无验证偏好变更；禁止忽略 A12 闭环/遗留风险与真实 PII。",
    ]

    notes = {
        "PM-QUALITY": "复盘有数据与根因，模板修订可执行、指标可验证",
        "PM-INTEGRATION": "联动 A12 闭环、A11 文档、偏好与预算",
        "PM-COMMS": "逐 Agent/逐段落表达清晰，优先级与责任明确",
        "FEEDBACK": "用足反馈统计/标签/评论与系统建议；空反馈有采集与基线",
        "TRACE": "修订与指标可追溯到反馈条目、评分点与版本",
    }
    concise_notes = {
        "PM-QUALITY": "复盘有数据与根因，修订可执行",
        "PM-INTEGRATION": "联动 A12 闭环/偏好/预算",
        "FEEDBACK": "统计/标签/评论用足，空反馈有采集",
    }

    next_note = (
        "下游：下一轮 A01–A13 按修订模板与偏好生成；A12 闭环、A11 留痕与复采反馈形成 PDCA 闭环。"
    )

    spec: dict[str, Any] = {
        "role": role,
        "tasks": "\n".join(f"{idx}. {item}" for idx, item in enumerate(tasks, start=1)),
        "output": output,
        "acceptance": acceptance,
        "constraints": concise_constraints if ctx.detail == "concise" else constraints,
        "forbidden": concise_forbidden if ctx.detail == "concise" else forbidden,
        "concise_tasks": "\n".join(f"{idx}. {item}" for idx, item in enumerate(concise_tasks, start=1)),
        "concise_output": concise_output,
        "concise_acceptance": concise_acceptance,
        "examples": _feedback_example(ctx, fb),
        "extended": _feedback_extended(ctx, fb),
        "rubric_notes": concise_notes if ctx.detail == "concise" else notes,
        "next_note": next_note,
        "upstream_extra": feedback_block(ctx) if ctx.detail != "concise" else _feedback_digest(fb),
    }
    return compose(ctx, spec)[0]


BUILDERS = {
    "change": build_change,
    "feedback": build_feedback,
}
