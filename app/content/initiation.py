# -*- coding: utf-8 -*-
"""A01–A03 提示词 Builder（阶段 1：立项与规划）。

只负责组装各 Agent 的 spec 并交给 common.compose 渲染；公共骨架、脱敏报告与 EVM
数字均来自冻结模块，本文件不修改任何契约。

内容全部由项目事实（scope/target_users/entities/acceptance/constraints/raw_notes/
ctx.stacks/ctx.evm）动态推导，不写死具体业务域、技术栈或验收口径。
"""

from __future__ import annotations

import re
from typing import Any

from .common import BuildContext, compose, masking_lines

# ---------------------------------------------------------------------------
# 共享事实提取（design.py 也复用这些纯函数）
# ---------------------------------------------------------------------------


def clean_text(value: Any) -> str:
    """把可能为 None / 空串的字段安全转成文本；不把 None/undefined 带入正文。"""
    if value is None:
        return ""
    text = str(value).strip()
    if text.lower() in {"none", "undefined", "null"}:
        return ""
    return text


def split_items(value: Any, limit: int = 0) -> list[str]:
    """按中文/英文顿号、逗号、分号、换行拆分清单；保留括号内的斜杠（如“买家/卖家”）。"""
    text = clean_text(value)
    if not text:
        return []
    parts = [part.strip() for part in re.split(r"[、，,;；\n]+", text) if part.strip()]
    return parts[:limit] if limit else parts


def project_name(ctx: BuildContext) -> str:
    return clean_text(ctx.project.get("name")) or "本项目"


def project_users(ctx: BuildContext) -> list[str]:
    return split_items(ctx.project.get("target_users"))


def project_scope(ctx: BuildContext) -> list[str]:
    return split_items(ctx.project.get("scope"))


def project_entities(ctx: BuildContext) -> list[str]:
    return split_items(ctx.project.get("entities"))


def phrase(items: list[str], fallback: str) -> str:
    return "、".join(items) if items else fallback


def _brief(items: list[str], limit: int = 2, unit: str = "项") -> str:
    """压缩列举：取前 limit 项并标总数，避免在提示词里重复整段范围/实体/角色清单。"""
    clean = [str(x).strip() for x in items if str(x).strip()]
    if not clean:
        return ""
    head = "、".join(clean[:limit])
    return f"{head} 等 {len(clean)} {unit}" if len(clean) > limit else head


def team_text(ctx: BuildContext) -> tuple[str, str, str, str]:
    project = ctx.project
    team = clean_text(project.get("team_size")) or "—"
    planned = clean_text(project.get("planned_weeks")) or "—"
    elapsed = clean_text(project.get("elapsed_weeks")) or "—"
    pct = clean_text(project.get("percent_complete")) or "—"
    return team, planned, elapsed, pct


def stacks_text(ctx: BuildContext) -> str:
    stacks = ctx.stacks or {}
    return (
        f"前端：{clean_text(stacks.get('frontend')) or '—'}；"
        f"后端：{clean_text(stacks.get('backend')) or '—'}；"
        f"数据库：{clean_text(stacks.get('database')) or '—'}；"
        f"部署：{clean_text(stacks.get('deployment')) or '—'}"
    )


def format_money(value: float) -> str:
    sign = "−" if value < 0 else ""
    return f"{sign}¥{abs(float(value)):,.2f}"


def _g(value: float) -> str:
    return f"{float(value):g}"


def _clip(text: Any, limit: int = 40) -> str:
    clean = clean_text(text).replace("\n", " ").replace("|", "／")
    if len(clean) <= limit:
        return clean
    return clean[:limit].rstrip("，、；：,;: ") + "…"


def _remaining_weeks(ctx: BuildContext) -> str:
    project = ctx.project
    try:
        planned = float(project.get("planned_weeks") or 0)
        elapsed = float(project.get("elapsed_weeks") or 0)
    except (TypeError, ValueError):
        return "—"
    if planned <= 0:
        return "—"
    left = planned - elapsed
    if left <= 0:
        return "0（已到/超过计划周期）"
    return _g(left)


# --- 项目原始输入解析（验收标准 / 关键约束 / 里程碑 / 敏感字段）------------

_SECTION_NAMES = (
    "研发联系人",
    "联系人",
    "数据敏感字段",
    "敏感字段",
    "外部依赖",
    "里程碑",
    "关键约束",
    "约束条件",
    "交付物",
    "验收标准",
    "验收要求",
)
_HEADING_RE = re.compile(r"(?:^|\n|[；;])\s*(?P<h>" + "|".join(_SECTION_NAMES) + r")\s*[：:]")


def _split_clauses(value: Any) -> list[str]:
    text = clean_text(value)
    if not text:
        return []
    out: list[str] = []
    for part in re.split(r"[；;\n]+", text):
        item = re.sub(r"^(?:[-*•]+|\d+[.)、])\s*", "", part.strip()).strip(" 。")
        if item:
            out.append(item)
    return out


def _section_map(value: Any) -> dict[str, list[str]]:
    """把“验收标准：…；关键约束：…”式原始文本切成 {段名: [条目]}。"""
    text = clean_text(value)
    if not text:
        return {}
    matches = list(_HEADING_RE.finditer(text))
    out: dict[str, list[str]] = {}
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[start:end].strip(" \n；;。")
        if body:
            out.setdefault(match.group("h"), []).extend(_split_clauses(body))
    return out


def _section_items(ctx: BuildContext, *names: str) -> list[str]:
    """依次从 raw_notes / extra_requirements / description 的命名段落取条目。"""
    for field in ("raw_notes", "extra_requirements", "description"):
        sections = _section_map(ctx.project.get(field))
        for name in names:
            if sections.get(name):
                return sections[name]
    return []


def acceptance_items(ctx: BuildContext) -> list[str]:
    """项目验收标准：优先 acceptance_criteria 字段，其次 raw_notes/extra_requirements。"""
    direct = _split_clauses(ctx.project.get("acceptance_criteria"))
    if direct:
        return direct
    return _section_items(ctx, "验收标准", "验收要求")


def constraint_items(ctx: BuildContext) -> list[str]:
    """项目关键约束：优先 constraints 字段，其次 raw_notes/extra_requirements。"""
    direct = _split_clauses(ctx.project.get("constraints"))
    if direct:
        return direct
    return _section_items(ctx, "关键约束", "约束条件")


def milestone_items(ctx: BuildContext) -> list[str]:
    return _section_items(ctx, "里程碑")


def data_sensitive_items(ctx: BuildContext) -> list[str]:
    return _section_items(ctx, "数据敏感字段", "敏感字段")


def constraint_heads(ctx: BuildContext, limit: int = 4) -> list[str]:
    """把关键约束压成短标题（保留否定/边界语义），供不做清单与扩展检查引用。"""
    heads: list[str] = []
    for item in constraint_items(ctx):
        head = re.split(r"[：:，,。；;]", item, maxsplit=1)[0].strip()
        if not head:
            continue
        heads.append(_clip(head, 30))
    return heads[:limit]


def _project_text(ctx: BuildContext) -> str:
    keys = (
        "description",
        "scope",
        "entities",
        "target_users",
        "extra_requirements",
        "compliance",
        "acceptance_criteria",
        "constraints",
    )
    parts = [clean_text(ctx.project.get(key)) for key in keys]
    sections = _section_map(ctx.project.get("raw_notes"))
    parts.extend("；".join(items) for items in sections.values())
    return "；".join(part for part in parts if part)


def _has(ctx: BuildContext, *words: str) -> bool:
    text = _project_text(ctx)
    return any(word in text for word in words)


def user_items(ctx: BuildContext) -> list[str]:
    return project_users(ctx) or ["用户（`[假设]`）", "管理员（`[假设]`）"]


def acceptance_count_text(ctx: BuildContext) -> str:
    items = acceptance_items(ctx)
    return f"共 {len(items)} 条" if items else "项目未单列验收标准（按 `[假设]` 给出可验收口径）"


def acceptance_brief(ctx: BuildContext, limit: int = 32) -> str:
    items = acceptance_items(ctx)
    if not items:
        return "P0 可演示且有证据、无真实 PII、EVM 与基线一致、字段与 A05/A07 对齐（`[假设]`）"
    return "；".join(_clip(item, limit) for item in items[:2])


# --- 技术栈与周期 -----------------------------------------------------------


def stack_raw(ctx: BuildContext, field: str) -> str:
    raw = clean_text(ctx.project.get(field)).lower()
    if raw:
        return raw
    key = field.replace("_stack", "")
    return clean_text((ctx.stacks or {}).get(key)).lower()


def stack_label(ctx: BuildContext, field: str) -> str:
    label = clean_text((ctx.labels or {}).get(field))
    if label:
        return label
    key = field.replace("_stack", "")
    return clean_text((ctx.stacks or {}).get(key)) or "—"


def _stack_key(ctx: BuildContext, field: str) -> str:
    raw = stack_raw(ctx, field)
    for key in ("stdlib", "fastapi", "flask", "spring", "express", "vue", "react", "vanilla", "sqlite", "postgres", "mysql", "local", "docker", "server", "serverless"):
        if key in raw:
            return key
    return raw or "generic"


def stack_brief(ctx: BuildContext) -> str:
    return (
        f"前端 {stack_label(ctx, 'frontend_stack')}；后端 {stack_label(ctx, 'backend_stack')}；"
        f"数据库 {stack_label(ctx, 'database')}；部署 {stack_label(ctx, 'deployment')}"
    )


def week_plan(ctx: BuildContext) -> tuple[str, str, str]:
    """返回 (已完成周次, 剩余周次, 当前周说明)，已完成与剩余不重叠。"""
    try:
        planned = int(round(float(ctx.project.get("planned_weeks") or 0)))
        elapsed = int(round(float(ctx.project.get("elapsed_weeks") or 0)))
    except (TypeError, ValueError):
        return "周次待确认（`[假设]`）", "周次待确认（`[假设]`）", "周次待确认"
    if planned <= 0:
        return "周次待确认（`[假设]`）", "周次待确认（`[假设]`）", "周次待确认"
    done_end = min(max(elapsed - 1, 0), planned)
    done = f"W1–W{done_end}" if done_end >= 1 else "无整周完成"
    rem = f"W{min(max(elapsed, 1), planned)}–W{planned}" if elapsed < planned else "无（已到/超过计划周期）"
    current = f"当前第 {elapsed} 周进行中" if elapsed >= 1 else "尚未开始"
    return done, rem, current


def _next_week(ctx: BuildContext) -> str:
    try:
        planned = int(round(float(ctx.project.get("planned_weeks") or 0)))
        elapsed = int(round(float(ctx.project.get("elapsed_weeks") or 0)))
    except (TypeError, ValueError):
        return "下一周"
    if planned <= 0:
        return "W+1"
    return f"W{min(max(elapsed + 1, 1), planned)}"


# ---------------------------------------------------------------------------
# EVM 渲染（数字全部取自 ctx.evm，不改数；TCPI 无定义时输出 N/A）
# ---------------------------------------------------------------------------


def _tcpi_state(ctx: BuildContext) -> tuple[bool, str, str]:
    """返回 (是否不适用, 显示值, 说明)。AC ≥ BAC 时引擎给 tcpi=None / tcpi_unavailable。"""
    evm = ctx.evm or {}
    if not evm.get("valid"):
        return True, "—", "EVM 数据不完整"
    raw = evm.get("tcpi")
    note = clean_text(evm.get("tcpi_text"))
    if raw is None or evm.get("tcpi_unavailable"):
        return True, "N/A", note or "剩余预算≤0，无定义"
    try:
        return False, f"{float(raw):.3f}", note
    except (TypeError, ValueError):
        return True, "N/A", note or "剩余预算≤0，无定义"


def tcpi_label(ctx: BuildContext) -> str:
    """TCPI 的统一显示：数值或 `N/A（剩余预算≤0，无定义）`（带 tcpi_text 时优先其说明）。"""
    na, value, note = _tcpi_state(ctx)
    if not na:
        return value
    if not (ctx.evm or {}).get("valid"):
        return "—"
    text = note or "剩余预算≤0，无定义"
    if "N/A" in text or "不适用" in text or "无定义" in text:
        return text if "N/A" in text else f"N/A（{text}）"
    return f"N/A（{text}）"


def _tcpi_na_note(ctx: BuildContext) -> str:
    na, _, _ = _tcpi_state(ctx)
    return na


def evm_pair(ctx: BuildContext) -> str:
    evm = ctx.evm or {}
    if not evm.get("valid"):
        return "EVM 数据待完善"
    return f"SPI {evm['spi']:.3f} / CPI {evm['cpi']:.3f}"


def evm_formula_full(ctx: BuildContext) -> str:
    """标准/详尽档：逐项公式代入（数字全部取自 ctx.evm，不重算替代）。"""
    evm = ctx.evm or {}
    if not evm.get("valid"):
        return (
            "当前 EVM 不可用（预算/完成度等输入不完整）：列出数据缺口与补数清单（BAC、计划周数、"
            "已过周数、完成度、实际成本），全部标 `[假设]`，不得编造或套用示例数字。"
        )
    inp = evm.get("inputs") or {}
    bac = float(evm["bac"])
    pv = float(evm["pv"])
    ev = float(evm["ev"])
    ac = float(evm["ac"])
    sv = float(evm["sv"])
    cv = float(evm["cv"])
    spi = float(evm["spi"])
    cpi = float(evm["cpi"])
    eac = float(evm["eac"])
    etc = float(evm["etc"])
    vac = float(evm["vac"])
    planned = float(inp.get("planned_weeks") or 0)
    elapsed = float(inp.get("elapsed_weeks") or 0)
    pct = float(inp.get("percent_complete") or 0)
    if planned > 0 and elapsed < planned:
        pv_part = f"PV=BAC×{_g(elapsed)}/{_g(planned)}={format_money(pv)}"
    else:
        pv_part = f"PV=BAC×min(已过周/计划周,1)={format_money(pv)}"
    tcpi = tcpi_label(ctx)
    if _tcpi_na_note(ctx):
        tcpi_part = f"TCPI=(BAC−EV)/(BAC−AC)={tcpi}（AC≥BAC，不适用）"
    else:
        tcpi_part = f"TCPI=(BAC−EV)/(BAC−AC)=({_g(bac)}−{_g(ev)})/({_g(bac)}−{_g(ac)})={tcpi}"
    return (
        f"BAC={format_money(bac)}；{pv_part}；EV=BAC×{_g(pct)}%={format_money(ev)}；"
        f"AC={format_money(ac)}；SV=EV−PV={format_money(sv)}；CV=EV−AC={format_money(cv)}；"
        f"SPI=EV/PV={spi:.3f}；CPI=EV/AC={cpi:.3f}；"
        f"EAC=BAC/CPI={_g(bac)}÷({_g(ev)}/{_g(ac)})≈{format_money(eac)}；"
        f"ETC=EAC−AC≈{format_money(etc)}；VAC=BAC−EAC≈{format_money(vac)}；{tcpi_part}。"
    )


def evm_formula_compact(ctx: BuildContext) -> str:
    """精简档：复用第 2 节已有数字，只补公式与 EAC/ETC/VAC/TCPI 的关键代入。"""
    evm = ctx.evm or {}
    if not evm.get("valid"):
        return "EVM 不可用：列数据缺口与补数清单并标 `[假设]`，不得编造数字"
    inp = evm.get("inputs") or {}
    bac = float(evm["bac"])
    ev = float(evm["ev"])
    ac = float(evm["ac"])
    eac = float(evm["eac"])
    etc = float(evm["etc"])
    vac = float(evm["vac"])
    planned = float(inp.get("planned_weeks") or 0)
    elapsed = float(inp.get("elapsed_weeks") or 0)
    pct = float(inp.get("percent_complete") or 0)
    tcpi_part = f"TCPI=(BAC−EV)/(BAC−AC)={tcpi_label(ctx)}"
    if _tcpi_na_note(ctx):
        tcpi_part += "（AC≥BAC，不适用；说明追加预算/缩范围）"
    return (
        f"PV=BAC×{_g(elapsed)}/{_g(planned)}、EV=BAC×{_g(pct)}%、SV=EV−PV、CV=EV−AC、"
        f"SPI=EV/PV={evm['spi']:.3f}、CPI=EV/AC={evm['cpi']:.3f}、"
        f"EAC=BAC/CPI={_g(bac)}÷({_g(ev)}/{_g(ac)})≈{format_money(eac)}、ETC=EAC−AC≈{format_money(etc)}、"
        f"VAC=BAC−EAC≈{format_money(vac)}、{tcpi_part}"
    )


def evm_actions_full(ctx: BuildContext) -> str:
    """原样呈现引擎给出的纠偏动作（不新增/不改写数字）。"""
    evm = ctx.evm or {}
    actions = [clean_text(a) for a in (evm.get("actions") or []) if clean_text(a)]
    if not evm.get("valid"):
        return "待补齐 EVM 输入后，按 SPI<0.95 或 CPI<0.95 触发范围止损、关键路径重排、每周复核与变更单（`[假设]`）。"
    if not actions:
        return "无预置纠偏动作；按 SPI/CPI 偏差自行给出可执行动作。"
    if _tcpi_na_note(ctx):
        # TCPI 已不适用时，"EAC 高于 BAC 走变更单"与 TCPI 说明重复，省略避免冗余。
        actions = [a for a in actions if "EAC 明显高于 BAC" not in a]
    marks = "①②③④⑤⑥⑦⑧"
    return "；".join(f"{marks[i] if i < len(marks) else str(i + 1) + '.'}{action}" for i, action in enumerate(actions))


def evm_actions_compact(ctx: BuildContext) -> str:
    evm = ctx.evm or {}
    if not evm.get("valid"):
        return "补数后按 SPI/CPI 阈值给纠偏动作（`[假设]`）"
    spi = float(evm.get("spi", 0) or 0)
    cpi = float(evm.get("cpi", 0) or 0)
    vac = float(evm.get("vac", 0) or 0)
    short: list[str] = []
    if spi < 0.95:
        short.append("范围止损：冻结/后移非核心功能，资源压回主流程与答辩必演路径")
    if cpi < 0.95:
        short.append("核对成本台账，区分一次性/持续成本，优先削减持续成本")
    short.append("重排关键路径：剩余工作拆到 1 周粒度，识别可并行项并留缓冲")
    short.append("每周按实际完成度复核 EVM，不以工时充抵 EV")
    short.append("偏差写入 A12 变更单并同步 A03/A11 基线")
    if vac < 0:
        short.append("EAC 高于 BAC 时走变更单申请追加预算或缩范围/延后里程碑")
    marks = "①②③④⑤⑥"
    return "；".join(f"{marks[i] if i < len(marks) else str(i + 1) + '.'}{item}" for i, item in enumerate(short))


def spi_cpi_plain(ctx: BuildContext) -> tuple[str, str]:
    evm = ctx.evm or {}
    if not evm.get("valid"):
        return "—", "—"
    return f"{evm['spi']:.3f}", f"{evm['cpi']:.3f}"


# ---------------------------------------------------------------------------
# A01 脱敏预检 Agent
# ---------------------------------------------------------------------------


def _sensitive_type_text(ctx: BuildContext) -> str:
    text = _project_text(ctx)
    types = ["手机号", "邮箱", "姓名"]
    if any(word in text for word in ("学生", "校园", "课程", "评阅", "教师", "学号")):
        types.append("学号")
    types.append("凭据/密钥")
    return "、".join(types)


def _privacy_landing(ctx: BuildContext) -> str:
    """按 ctx.stacks 生成脱敏落点（不写死具体框架；stdlib/local 有专门说明）。"""
    front = stack_label(ctx, "frontend_stack")
    back = stack_label(ctx, "backend_stack")
    db = stack_label(ctx, "database")
    dep = stack_label(ctx, "deployment")
    fkey, bkey, dkey, pkey = (
        _stack_key(ctx, "frontend_stack"),
        _stack_key(ctx, "backend_stack"),
        _stack_key(ctx, "database"),
        _stack_key(ctx, "deployment"),
    )
    bits: list[str] = []
    if fkey in ("vue", "react"):
        bits.append(f"前端 {front}：组件状态/缓存/URL 不存明文，页面只渲染脱敏字段")
    else:
        bits.append(f"前端 {front}：只渲染脱敏字段，不写 DOM/URL/console")
    if bkey == "stdlib":
        bits.append(f"后端 {back}：日志/异常/审计过滤手机号、邮箱与正文，入口鉴权/限流/导出校验")
    else:
        bits.append(f"后端 {back}：日志/异常栈/审计过滤敏感字段，服务端鉴权与导出校验")
    if dkey == "sqlite":
        bits.append(f"数据库 {db}：敏感列密文/哈希/掩码，库/WAL/备份限权，导出走脱敏视图")
    else:
        bits.append(f"数据库 {db}：敏感列密文/哈希/掩码，备份加密，导出走脱敏视图")
    if pkey == "local":
        bits.append(f"部署 {dep}：只监听本机/受控地址，真实凭据不入库不进代码，演示库隔离")
    elif pkey == "docker":
        bits.append(f"部署 {dep}：编排/环境变量不含真实密钥，演示数据脱敏，日志/备份卷限权")
    else:
        bits.append(f"部署 {dep}：配置不含真实密钥，演示与真实数据隔离，日志/备份限权")
    return "；".join(bits)


def _entity_field_hint(entity: str) -> str:
    rules = (
        ("项目档案", "项目名称、负责人/成员、验收材料与评测证据"),
        ("反馈", "反馈人联系方式、反馈正文与截图/附件"),
        ("评分卡", "评分维度、权重与规则说明"),
        ("样本", "样本正文、来源与标注"),
        ("执行记录", "模型输出、trace 与成本记录"),
        ("用户", "手机号/邮箱/姓名/登录凭据"),
        ("账号", "手机号/邮箱/姓名/登录凭据"),
        ("成员", "手机号/邮箱/姓名/登录凭据"),
        ("商品", "卖家联系方式、商品描述与图片"),
        ("订单", "买卖双方、交易金额、状态与备注"),
        ("评价", "评价正文、评分与评价人"),
        ("消息", "消息正文、收发双方"),
        ("设备", "设备编号、借用人与使用记录"),
        ("预约", "预约人联系方式、时段与用途"),
        ("报名", "报名人信息、参赛/参与信息"),
        ("成绩", "成绩、名次与录入人"),
        ("积分", "积分、排名与统计周期"),
        ("公告", "公告正文与发布范围"),
        ("高校", "学校名称、联系人与联系方式"),
        ("赛事", "赛事名称、时间、地点与负责人"),
        ("图书", "发布者联系方式、图书描述与图片"),
        ("审计", "操作者、时间、对象与 traceId"),
        ("操作日志", "操作者、时间、对象与 traceId"),
    )
    clean = clean_text(entity)
    for key, hint in rules:
        if key in clean:
            return hint
    return f"「{clean}」业务字段（按 A02 数据字典）"


def build_privacy(ctx: BuildContext) -> str:
    name = project_name(ctx)
    scope_items = project_scope(ctx)
    ents = project_entities(ctx)
    scope = phrase(scope_items, "项目核心范围（未填写，按项目名称与背景推导并标 `[假设]`）")
    entities = phrase(ents, "用户、业务记录（未填写，按项目名称与背景推导并标 `[假设]`）")
    users = phrase(project_users(ctx), "目标用户（未填写，按项目名称与背景推导并标 `[假设]`）")
    compliance = clean_text(ctx.project.get("compliance")) or "等保 2.0 二级（课程模拟）与《个人信息保护法》最小必要原则（`[假设]`）"
    sensitivity = clean_text((ctx.labels or {}).get("sensitivity_level")) or clean_text(ctx.project.get("sensitivity_level")) or "内部"
    scan = masking_lines(ctx)
    landing = _privacy_landing(ctx)
    scope_brief = _brief(scope_items) or "项目核心范围（未填写，按项目名称与背景推导并标 `[假设]`）"
    ents_brief = _brief(ents) or "业务记录（未填写，按项目名称与背景推导并标 `[假设]`）"
    users_brief = _brief(project_users(ctx)) or "目标用户（未填写，按项目名称与背景推导并标 `[假设]`）"
    sensitive_types = _sensitive_type_text(ctx)
    extra_rows: list[tuple[str, str]] = [("自动脱敏扫描结果", scan)]
    if ctx.detail != "concise":
        extra_rows.append(("脱敏落点（按本项目技术栈）", landing))

    role = (
        "你是数据合规官与安全前置审查员，负责敏感盘点、脱敏基线与等保/个保法红线；"
        "只输出安全基线与交接，不替代下游完成需求、设计或实现。"
    )

    tasks = f"""1. **敏感盘点与分级（`SEC-BASE`）**：覆盖「{scope_brief}」、实体「{ents_brief}」与角色「{users_brief}」；按角色盘点采集/展示/导出/留痕字段：账号与联系方式（{sensitive_types}）、凭据/密钥、业务数据、内容/反馈、审计/导出；逐项给 `SEC-ID`、字段、类型、用途、最小必要、处理、可见角色、分级；结合扫描与敏感级别「{sensitivity}」；不采集身份证/银行卡/精确住址，学号/证件仅在范围需要时论证。
2. **脱敏与展示规则（`MASK-MAP`）**：逐字段定义页面/接口/日志/夹具/提示词/导出/截图形态与掩码（`138****8000`、`li***@example.edu.cn`、`王**`）；说明本人/相关方/管理员/评阅教师可见范围；内部 ID 不可反推；按第 2 节技术栈覆盖前端/后端/数据库/部署。
3. **安全红线（`SAFE-RULES`）**：把合规要求与等保 2.0 二级/个保法落成逐条红线：身份鉴别、访问控制/越权、安全审计、备份、日志脱敏、导出审批、密钥管理、演示数据脱敏；每条给 `RULE-ID`、来源、硬红线、落点、验证证据、违反处置；写明课程边界（不接真实支付/不采集非必要身份信息，凭据缺失标「未验证」）。
4. **泄漏应急与上报**：P0/P1/P2 分级（真实联系方式/凭据进演示库或截图、密钥入库、越权、日志明文）+ 发现→止血→上报→排查→修复→复盘→通知、时限、责任人（`[假设]`：课程负责人/PM/安全审核）与证据留存；联动 A09/A10/A11/A12。
5. **交接与追溯**：给 A02 字段/可见范围/基线、给 A10 红线/检查项/应急；`SEC/MASK/RULE` ID 回指实体、角色、条款；标 `[SEC][TRACE]`，列 `[假设]`（保留期、导出审批、日志留存）。"""

    output = f"""按 7 节输出中文 Markdown（带 ID）：
1. **数据使用边界**：总述 + 表（分级|可见角色|可入载体|禁止事项），覆盖「{scope_brief}」与全部角色。
2. **`SEC-BASE`**：`SEC-ID|实体|字段|敏感类型|用途|最小必要|处理|可见角色|分级`。
3. **`MASK-MAP`**：`MASK-ID|字段|掩码样例|页面/接口|日志|夹具|提示词|导出/截图|可见角色|禁止`；附可入提示词/禁外带清单。
4. **`SAFE-RULES`**：`RULE-ID|来源|硬红线|落点|验证证据|违反处置`；单列课程边界。
5. **泄漏应急**：分级表（级别|触发|时限|上报对象|止血动作）+ 步骤 + 证据留存 + A10/A11/A12 联动。
6. **假设与待确认**：`[假设]`（保留期、导出审批、日志留存）+ 确认人 + 影响。
7. **交接摘要**：3–5 条结论 + 给 A02 字段/可见范围/基线 + 给 A10 红线/应急 + 待确认。"""

    concise_tasks = """1. 按第 2 节角色/范围/实体盘点：`SEC-BASE`（类型/用途/最小必要/处理/可见角色/分级）、`MASK-MAP`（掩码+载体+技术栈落点）、`SAFE-RULES`（等保 2.0 二级+个保法红线/落点/证据/课程边界）、P0/P1/P2 应急；交接 A02/A10。
2. 标 `[SEC][TRACE]`、`[假设]`；不还原、不输出真实 PII。"""
    concise_output = """按 6 节输出：1) 数据使用边界；2) `SEC-BASE`；3) `MASK-MAP`；4) `SAFE-RULES`；5) 泄漏应急分级与步骤；6) 交接摘要（A02/A10 + `[假设]`）。"""

    other = [e for e in ents if e not in ("用户", "账号", "成员")]
    e1 = other[0] if other else ("业务记录" if not ents else ents[0])
    e2 = other[1] if len(other) > 1 else ("操作日志" if e1 != "操作日志" else "审计记录")
    f1 = scope_items[0] if scope_items else "核心业务"
    f2 = scope_items[1] if len(scope_items) > 1 else "业务处理"
    examples = f"""**示例片段（以「{name}」为背景，仅示意表结构与颗粒度；请用第 2 节事实补全，不要照抄行数）**

`SEC-BASE` 节选（`[SEC]`）：
| SEC-ID | 所属实体 | 字段 | 敏感类型 | 业务用途 | 最小必要 | 处理方式 | 可见角色 | 数据分级 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SEC-01 | 用户/账号 | 手机号、邮箱 | 联系方式 | 登录、通知、联系 | 必采（最小化） | 加密存储、展示掩码、日志脱敏 | 本人/管理员 | 敏感 |
| SEC-02 | 用户/账号 | 登录密码 | 账号凭据 | 身份鉴别 | 必采 | 仅存哈希；日志/导出禁止 | 系统校验 | 高敏 |
| SEC-03 | {e1} | {_entity_field_hint(e1)} | 业务数据 | 「{f1}」等 | 必采 | 按字段分级：密文/哈希/掩码；最小授权 | 本人/相关方/管理员 | 敏感 |
| SEC-04 | {e2} | {_entity_field_hint(e2)} | 内容/业务数据 | 「{f2}」等 | 必采 | 脱敏后展示；不写日志/不进导出 | 相关方/管理员 | 敏感 |

`MASK-MAP` 与 `SAFE-RULES` 节选：
| MASK-ID | 字段 | 脱敏展示样例 | 页面/接口 | 日志 | 测试夹具 | 提示词 | 导出/截图 | 可见角色 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MASK-01 | 手机号 | `138****8000` | 掩码 | 禁止 | 只用虚构号 | 仅掩码 | 掩码+审批 | 本人/管理员 |
| MASK-02 | 姓名 | `王**` | 掩码 | 禁止 | 虚构名 | 仅掩码 | 掩码 | 本人/管理员 |
| MASK-03 | 邮箱 | `li***@example.edu.cn` | 掩码 | 禁止 | 虚构邮箱 | 仅掩码 | 掩码 | 本人/管理员 |

- `[SEC]` RULE-03（等保 2.0 二级·安全审计）：登录、「{f1}」与后台导出写审计日志（操作者、时间、对象、traceId），不得记录明文手机号、邮箱或业务正文；验证：抽查审计表与日志样例。
- `[SEC]` RULE-05（个保法·最小必要）：只采集完成「{f1}」所必需的联系方式与账号字段，不采集身份证、银行卡、精确住址；验证：对照 `SEC-BASE` 与表单字段。
- 应急 P0：发现真实联系方式/凭据进入演示库或答辩截图 → 立即撤下并替换为掩码数据，2 小时内上报项目负责人（`[假设]`），保留截图与处置记录，24 小时内完成同类数据排查。"""

    extended = [
        f"逐角色复核可见性：{phrase(project_users(ctx)[:5], users)} × 「{scope}」，列“应可见/应脱敏/应拒绝”三列，确认无越权。",
        "逐层复核落点：前端不落明文、不留 console/URL；后端日志/异常栈/审计脱敏；数据库敏感列加密/哈希/掩码、备份加密；部署配置与备份不含真实密钥（按第 2 节脱敏落点逐项演练）。",
        f"检查“可还原性”：脱敏后的联系方式/内容能否通过编号 + 昵称 + 时间等组合反推；若可反推，收紧展示规则（隐藏部分编号、限制搜索/导出）。",
        "检查业务必要性与替代方案：评阅教师/管理员是否必须看到原始字段（建议只看脱敏数据或汇总指标）；导出能否用脱敏报表替代。",
        "检查密钥与演示数据：演示账号、通知渠道、模型调用凭据均用模拟/占位；配置只放占位值；泄漏应急含轮换、失效与审计。",
        f"检查与下游一致性：A02 的 REQ/UC 是否引用 SEC/MASK ID；A04 图纸与 A05 DDL 是否遵循可见角色与字段分级；A10 检查项是否覆盖本清单。",
    ]

    rubric_notes = {
        "SE-MAINT": "日志/导出/备份/密钥脱敏可维护。",
        "PM-RISK": "PII 泄漏/越权/脱敏失效入风险与应急。",
        "SEC": "等保 2.0/个保法红线落到字段/角色/载体。",
        "TRACE": "同 ID 回指实体/角色/条款。",
    }

    spec = {
        "role": role,
        "context_extra": extra_rows,
        "tasks": tasks,
        "output": output,
        "concise_tasks": concise_tasks,
        "concise_output": concise_output,
        "examples": examples,
        "extended": extended,
        "rubric_notes": rubric_notes,
        "concise_acceptance": [
            f"`SEC-BASE`/`MASK-MAP`/`SAFE-RULES` 覆盖角色、范围与「{ents_brief}」；掩码合规、按栈给落点与可见角色、红线引等保 2.0 二级/个保法并含证据与课程边界。",
            "P0/P1/P2 应急、A02/A10 交接与 `[SEC][TRACE]`/`[假设]` 齐全；无真实 PII、不还原原文。",
        ],
        "acceptance": [
            f"`SEC-BASE` 覆盖全部角色与「{ents_brief}」相关数据（账号/联系方式、凭据/密钥、业务数据、内容/反馈、审计/导出），每条有类型/用途/最小必要/处理/可见/分级并引用扫描与合规。",
            "`MASK-MAP` 覆盖页面/接口/日志/夹具/提示词/导出/截图与掩码样例；按第 2 节技术栈给前端/后端/数据库/部署落点与可见角色，无原文。",
            "`SAFE-RULES` 覆盖等保 2.0 二级与个保法最小必要/告知/泄露通知，逐条给落点、验证证据、违反处置与课程边界。",
            "泄漏应急含 P0/P1/P2、触发、时限、上报、止血/复盘与 A10/A11/A12 联动；给 A02/A10 交接与 `[假设]`。",
            "标 `[SEC][TRACE]` 并附交接摘要；无真实 PII、占位符或他项目业务字段。",
        ],
        "constraints": [
            "只基于第 2 节脱敏上下文与扫描盘点；不得还原/猜测/索取原文，缺失标 `[假设]` 并给确认人；绑定本项目实体/角色/字段，不套他项目分类。",
            "脱敏落点覆盖前端/后端/数据库/部署与全部载体并说明可见角色；只写“注意脱敏”不算完成。",
            "合规引等保 2.0 二级与《个人信息保护法》原则/条款；课程边界按校内演示+评阅教师查看+不接真实支付/不采集非必要身份信息。",
        ],
        "forbidden": [
            "不得输出/索要真实手机号、学号、姓名、邮箱、身份证、密钥/令牌，不得写 `raw_notes` 原文或脱敏前内容。",
            "不得把敏感字段明文写入日志、URL、夹具、导出或示例。",
            "不得用空话替代可执行红线、责任人与应急步骤。",
        ],
    }
    return compose(ctx, spec)[0]


# ---------------------------------------------------------------------------
# A02 需求立项 Agent
# ---------------------------------------------------------------------------


def build_requirements(ctx: BuildContext) -> str:
    name = project_name(ctx)
    scope_items = project_scope(ctx)
    ents = project_entities(ctx)
    user_list = project_users(ctx)
    scope = phrase(scope_items, "项目核心范围（未填写，按项目名称与背景推导并标 `[假设]`）")
    entities = phrase(ents, "用户、业务记录（未填写，按项目名称与背景推导并标 `[假设]`）")
    users = phrase(user_list, "目标用户（未填写，按项目名称与背景推导并标 `[假设]`）")
    team, planned, elapsed, pct = team_text(ctx)
    remaining = _remaining_weeks(ctx)
    spi, cpi = spi_cpi_plain(ctx)
    extra = clean_text(ctx.project.get("extra_requirements"))
    short = getattr(ctx, "detail", "standard") == "concise"
    acc_items = acceptance_items(ctx)
    cons_items = constraint_items(ctx)
    acc_n, cons_n = len(acc_items), len(cons_items)
    acc_short = acceptance_brief(ctx, 30)
    acc_count = acceptance_count_text(ctx)
    cheads = constraint_heads(ctx, 4)
    chead_text = "、".join(cheads) if cheads else "真实支付/资金清算、生产数据、未授权外部服务（按需 `[假设]`）"
    f1 = scope_items[0] if scope_items else "核心业务（`[假设]`）"
    e1 = ents[0] if ents else "业务记录（`[假设]`）"
    u1 = user_list[0] if user_list else "用户（`[假设]`）"
    u2 = user_list[1] if len(user_list) > 1 else "管理员（`[假设]`）"

    # 验收/约束只提炼关键条目进上下文；完整原文由 raw_notes 行（截断）与随附 project.json 承载。
    def _tiny(items: list[str], take: int, cap: int) -> str:
        shown = [_clip(it.strip("。；; "), cap) for it in items[:take]]
        shown = [s for s in shown if s]
        out = "；".join(shown)
        if len(items) > len(shown):
            out += f"（共 {len(items)} 条）"
        return out

    if acc_items:
        acc_brief = _tiny(acc_items, 2, 18 if short else 22)
    else:
        acc_brief = "未单列：按 `[假设]` 给可验收口径并请评阅方确认，不套用他项目"
    if cons_items:
        cons_brief = _tiny(cons_items, 2, 14 if short else 18)
    else:
        cons_brief = "未单列：按课程边界（真实支付、生产数据、未授权外部服务）与 `[假设]` 给出"
    extra_rows: list[tuple[str, str]] = []
    if acc_items or not short:
        extra_rows.append(("验收基线（提炼）", acc_brief))
    if cons_items or not short:
        extra_rows.append(("关键约束（提炼）", cons_brief))

    role = (
        f"你是需求立项与验收工程师，服务「{name}」；把范围、干系人、约束与验收基线转为可验收 REQ、用例、NFR 与范围边界，"
        f"供 A03/A12 作基线。"
    )

    tasks = f"""1. 干系人/角色：覆盖「{users}」；列诉求、关注、参与方式、冲突裁决、RACI（唯一 A）。
2. REQ：`REQ-01`…，含 P0/P1/P2、来源、验收标准、模块/实体/用例；覆盖「{scope}」并映射「{entities}」。
3. 量化 NFR：取本项目可度量项（性能/容量/安全/可用/可维护），给目标值、度量、验证证据、`[假设]`；不套电商指标。
4. 用例：`UC-01`…，主成功 + 异常/边界流（权限、校验、冲突、依赖失败、重复提交、敏感暴露）；覆盖 P0 与关键 P1。
5. 范围/不做：按「关键约束」与 {team} 人/{planned} 周（第 {elapsed} 周、已用 {pct}%）裁剪；不做给理由/替代（真实支付/凭据、生产库、未声明服务）。
6. 验收口径：对「验收基线（提炼）」→ `ACC-01`…，给验证/证据/责任；未单列按 `[假设]` 请评阅方确认。
7. RISK 风险与假设：按补充/约束/周期列风险、概率、影响、应对、责任人、触发条件；假设单列。
8. 变更/追溯：REQ↔验收↔用例↔WBS/测试；变更触发、评审、A03 同步与 A12 联动。"""

    output = f"""按节输出 Markdown 表格：
1. 结论摘要（3–5 条：范围/验收/风险/待确认）。
2. STK 干系人表：角色|诉求|关注|参与方式|冲突裁决。
3. REQ 表：ID|需求|优先级|来源|模块/实体|验收标准|用例。
4. NFR 表：指标|目标值|度量|验证|依据。
5. 用例表：ID|角色|主成功|异常/边界|关联 REQ。
6. 范围（本期/下期/不做+理由）与验收表：ACC-ID|项|验证|证据|责任。
7. RISK 风险/假设表、追溯矩阵、待确认清单（`[假设]`/确认人）。
标 `[REQ-xx]`/`[ACC-xx]`/`[假设]`；示例用 138****8000 等脱敏值。"""

    examples = [
        "### 示例（节选：演示“输入→映射→验收”的方法，不是本项目模板）",
        f"假设项目「{name}」的关键约束含“不接真实支付”，验收基线含“核心流程可演示且有证据”。`[假设]`",
        f"- 干系人：{u1}（诉求：{f1} 可完成）、{u2}（关注：权限与审计）→ RACI：{u1} 为 R，{u2} 为 A，评阅教师为 C。",
        f"- REQ：`REQ-01` 完成「{f1}」（P0；来源：用户诉求/验收基线；实体：{e1}；验收：3 步内完成且结果可复现 `[假设]`；用例 `UC-01`）。",
        f"- NFR：关键操作响应 ≤2 秒（本机演示、20 并发 `[假设]`；度量：接口 P95；验证：A13 脚本记录）。",
        f"- UC-01：主成功={u1} 进入「{f1}」→ 填写/选择 → 校验 → 保存 → 看到结果；异常=必填缺失提示、无权限 403、重复提交幂等、存储失败回滚。",
        f"- 范围/不做：本期做「{f1}」；不做真实支付（课程演示用模拟状态）；替代=演示数据 + `[假设]`。",
        "- 验收：`ACC-01` 对应验收基线第 1 条，验证=演示录像 + 用例通过记录，责任=后端/测试。",
    ]

    extended = [
        f"覆盖检查：REQ 覆盖「{scope}」每项（{len(scope_items) or '未填写，按 `[假设]` 列'}）；每条 REQ 有 P0/P1/P2、验收标准与 ACC 映射；P0 均有用例。",
        (f"验收核对：{acc_count}（{acc_short}）逐条落到 `ACC-01`…并给证据/责任。" if acc_items else "验收核对：项目未单列验收标准，按 `[假设]` 给可验收口径并请评阅方确认。"),
        f"约束核对：关键约束（{chead_text}）落到范围/不做清单/NFR/风险；与 A01 脱敏红线一致。",
        f"周期适配：{team} 人、总计 {planned} 周、当前第 {elapsed} 周（已用 {pct}%）、剩余约 {remaining} 周；范围按剩余周期裁剪，不做项给替代。",
        f"风险与变更：SPI {spi} / CPI {cpi} 偏差列入风险与变更控制；范围变更走 A12 并同步 A03 基线。",
        "待确认：缺失字段、外部事实与全部 `[假设]` 汇总为确认清单交 A11；不把未验证事实写成已确认，不虚构用户规模或性能数据。",
    ]

    concise_tasks = f"""1. 干系人/角色：覆盖「{users}」，列诉求、关注、参与方式与 RACI。
2. REQ：P0/P1/P2、来源、验收标准、模块/实体/用例；覆盖「{scope}」，映射「{entities}」。
3. 量化 NFR：目标值、度量与验证、`[假设]`；不套电商指标。
4. 用例：主成功 + 异常/边界流；覆盖 P0。
5. 范围/不做：按「关键约束」与 {team} 人/{planned} 周（第 {elapsed} 周、已用 {pct}%）裁剪，不做给理由/替代。
6. 验收口径：对验收基线（或 `[假设]`）给验证/证据/责任；风险假设与变更控制。"""

    concise_output = "按节输出：摘要；STK 干系人/角色；REQ 表（ID|需求|优先级|来源|模块/实体|验收|用例）；NFR 表；用例表（角色|主成功|异常）；范围/不做与验收表（ACC|项|验证|证据|责任）；RISK 风险/假设/待确认。标 `[REQ][ACC]`。"

    rubric_notes = {
        "SE-REQ": "REQ 有优先级/验收/来源，NFR 量化。",
        "PM-SCOPE": "范围/不做引约束与验收基线，含理由/替代。",
        "PM-STAKEHOLDER": "角色表含诉求/RACI。",
        "PM-COMMS": "验收有责任/证据与待确认。",
        "TRACE": "REQ↔验收↔用例↔WBS 回指，A03/A12 联动。",
    }

    spec = {
        "role": role,
        "context_extra": extra_rows,
        "tasks": tasks,
        "output": output,
        "concise_tasks": concise_tasks,
        "concise_output": concise_output,
        "examples": "\n".join(examples),
        "extended": extended,
        "rubric_notes": rubric_notes,
        "concise_acceptance": [
            f"REQ/UC/NFR/范围/不做/验收齐全，覆盖「{scope}」与「{entities}」，验收基线逐条有落点；无电商模板。",
            "范围按团队与周期裁剪、不做有理由/替代；无真实 PII、占位符或空话。",
        ],
        "acceptance": [
            f"REQ 覆盖「{scope}」每项，含优先级/来源/验收/用例/模块实体映射；无电商或他项目模块名。",
            "NFR 量化并给度量/验证；用例含主成功与异常/边界流，P0 全覆盖。",
            "范围/不做引「关键约束」与验收基线，按团队与周期裁剪并给理由/替代，可交 A03。",
            "验收逐条对基线（或 `[假设]`）给验证/证据/责任；风险、假设、变更控制与 A11/A12/A13 联动。",
            "标 `[REQ][ACC][ASSUME]`；无真实 PII、占位符或他项目字段。",
        ],
        "constraints": [
            "需求/验收来自第 2 节或标 `[假设]` 并给确认人；不套用他项目业务/模块/指标。",
            "每条 REQ 可验收、有优先级/来源；NFR 量化并给度量/验证；用例覆盖 P0 主成功与异常。",
            "范围适配小团队与课程周期，不做给理由/替代；不承诺真实支付、生产数据、未声明服务。",
            "变更走 A12，同步 A03/A11/A13；A01 脱敏优先。",
        ],
        "forbidden": [
            "不得把范围/验收/指标写成电商模板（如商品/订单/库存或 200 商品/50 用户）。",
            "不得编造用户规模、性能数据或未提供的验收结论；无依据标 `[假设]`。",
            "不得输出真实 PII、凭据或写死他项目名称/实体/角色。",
        ],
    }
    return compose(ctx, spec)[0]


# ---------------------------------------------------------------------------
# A03 挣值分析 Agent
# ---------------------------------------------------------------------------


def _procurement_items(ctx: BuildContext) -> str:
    items = [
        f"运行：{stack_label(ctx, 'deployment')}",
        f"后端：{stack_label(ctx, 'backend_stack')}",
        f"数据库：{stack_label(ctx, 'database')}",
        f"前端：{stack_label(ctx, 'frontend_stack')}",
        "协作：Git/任务板/周报；图表：Mermaid/Draw.io",
    ]
    if _has(ctx, "模型", "评测", "评分卡", "凭据", "Token", "token", "AI"):
        items.append("真实模型/评测凭据：显式选择、计费隔离；无凭据标「未验证」")
    if _has(ctx, "第三方前端构建链"):
        items.append("前端不引入第三方构建链")
    if _has(ctx, "通知", "消息", "短信", "推送", "邮件"):
        items.append("通知渠道：站内/邮件模拟，不接真实短信")
    return "；".join(items)


def _milestone_text(ctx: BuildContext) -> str:
    items = milestone_items(ctx)
    if items:
        return "；".join(_clip(item, 24) for item in items[:4])
    return ""


def build_evm(ctx: BuildContext) -> str:
    name = project_name(ctx)
    scope_items = project_scope(ctx)
    scope = phrase(scope_items, "项目核心范围（未填写，按项目名称与背景推导并标 `[假设]`）")
    team, planned, elapsed, pct = team_text(ctx)
    remaining = _remaining_weeks(ctx)
    done_weeks, remain_weeks, current_week = week_plan(ctx)
    scope_short = phrase(scope_items[:2], "核心功能")
    evm = ctx.evm or {}
    valid = bool(evm.get("valid"))
    bac_text = format_money(float(evm["bac"])) if valid else "—"
    cash_cap = bac_text if valid else "待补数（`[假设]`）"
    status = clean_text(evm.get("status_label")) or clean_text(evm.get("status"))
    if not status and valid:
        lag: list[str] = []
        if isinstance(evm.get("spi"), (int, float)) and evm["spi"] < 1:
            lag.append("进度滞后")
        if isinstance(evm.get("cpi"), (int, float)) and evm["cpi"] < 1:
            lag.append("成本超支")
        status = "、".join(lag) or "进度与成本正常"
    if not status:
        status = "数据不足"
    health_raw = clean_text(evm.get("health_label"))
    health = {
        "good": "健康",
        "watch": "需关注",
        "warning": "预警",
        "risk": "高风险",
        "critical": "严重",
        "bad": "高风险",
    }.get(health_raw.lower(), health_raw) or "待评估"
    spi = f"{evm['spi']:.3f}" if valid else "—"
    cpi = f"{evm['cpi']:.3f}" if valid else "—"
    tcpi_na = _tcpi_na_note(ctx)
    formula_full = evm_formula_full(ctx)
    actions_full = evm_actions_full(ctx)
    extra = clean_text(ctx.project.get("extra_requirements"))
    extra_note = f"；额外要求「{_clip(extra, 80)}」纳入进度/质量与验收" if extra else ""
    invalid_note = (
        "当前 EVM 输入不完整（见第 2 节警告）：禁止编造 BAC/PV/EV/AC 或比率；先输出数据缺口、补数清单与 `[假设]`，"
        "再给“补数后的分析模板”，补数前不得给出 SPI/CPI 结论。"
        if not valid
        else ""
    )
    tcpi_task_note = (
        "TCPI 不适用：写 `N/A（剩余预算≤0，无定义）`，并解释追加预算/缩范围/变更单路径，不得写 0.000。"
        if tcpi_na and valid
        else ""
    )
    milestones = _milestone_text(ctx)
    if milestones:
        sched_task = (
            f"M1–M{min(len(milestone_items(ctx)), 6)}：按第 2 节里程碑（{milestones}）校准为 5–7 个（周次/里程碑/交付物/验收/负责人）；"
            "里程碑表+Mermaid gantt（`dateFormat YYYY-MM-DD`，W1 起始 `[假设]`，`done/active/crit`）或周次表；"
        )
    else:
        sched_task = "M1–M7（周次/里程碑/交付物/验收/负责人）+ Mermaid gantt（`dateFormat YYYY-MM-DD`，W1 起始 `[假设]`，`done/active/crit`）或周次表；"
    risk_extra = ""
    if _has(ctx, "评测", "评分卡", "模型"):
        risk_extra = "、评测样本/评分卡争议、真实模型凭据缺失"
    elif _has(ctx, "通知", "消息", "短信"):
        risk_extra = "、通知渠道/外部依赖失败"
    proc_text = _procurement_items(ctx)

    role = (
        "你是项目经理（PMBOK），负责整合/范围/进度/成本/质量/资源/沟通/风险/采购/干系人管理；"
        "输出计划、EVM 解读与纠偏，不改基线、不替下游设计。"
    )

    tasks = f"""1. **`EVM-BASE`**：原样引用第 2 节数字并展示公式：{formula_full} 判定 {status}（{health}），解读对剩余 {remaining} 周的影响。{tcpi_task_note}{invalid_note}
2. **`WBS`**：3 级 WBS 覆盖「{scope}」+ 全生命周期；每包 `WP-xx`、负责人（{team} 人，见 RACI `[假设]`）、工期、依赖、交付物、验收、REQ/模块；标已完成（{done_weeks}）/剩余（{remain_weeks}）。
3. **`SCHED`**：{sched_task}关键路径（需求→ER/接口→{scope_short}→联调→测试→验收）与缓冲；按{current_week}、剩余 {remaining} 周重排。
4. **`RISK-REG`**：8–10 条 `RISK-xx`：范围蔓延、进度（SPI {spi}）、成本（CPI {cpi}）、口径、接口、脱敏、迁移、答辩、缺席{risk_extra}；给概率/影响/等级/触发/应对/责任人/残余。
5. **`RACI`**：角色（PM/后端/前端/测试文档/评阅教师 `[假设]`）× 活动（需求/设计/开发/测试/EVM/变更/答辩）给 R/A/C/I 与投入；每活动唯一 A。
6. **`COMM-PLAN`**：周站会 15 min、周五 EVM 复盘 30 min、里程碑评审；Git/任务板/周报同步；SPI/CPI<0.90 或里程碑延期>3 天→24h 升级 `[假设]`；干系人矩阵。
7. **`PROC-PLAN`**：按第 2 节栈列外部资源（{proc_text}），给用途/获取/成本/许可/退出；预算 {cash_cap} 上限 `[假设]`；不启用真实支付/短信（走 A12）。
8. **`CHG-CTRL`**：变更单 `CHG-xx`（提出/内容/理由/影响/审批/回滚）；基线重生成 A02→A03→A04→A05→A06/A07→A08–A12；纠偏落负责人/截止周/验收指标，覆盖：{actions_full}；A12 触发与 A11 同步，交 A04/A10–A12。"""

    output = """按 9 节输出；EVM 数字与第 2 节逐位一致（金额 2 位；SPI/CPI 3 位；TCPI 适用 3 位、不适用写 `N/A`），表头用稳定 ID：
1. `EVM-BASE`：公式表 `指标|公式|代入|结果|解读`（PV/EV/AC/SV/CV/SPI/CPI/EAC/ETC/VAC/TCPI）+健康度/3–4 条偏差结论；口径确认或数据缺口清单。
2. `WBS`：3 级表 `ID|层级|工作包|负责人|工期|依赖|交付物|验收|REQ/模块`，标已完成/剩余周。
3. `SCHED`：里程碑表+Mermaid gantt 或周次表+关键路径与缓冲。
4. `RISK-REG`：`RISK-ID|风险|概率|影响|等级|触发|应对|责任人|残余风险`，8–10 条。
5. `RACI`；6. `COMM-PLAN`；7. `PROC-PLAN`（`项目|用途|获取|成本|许可|退出`）；8. `CHG-CTRL`（变更单/审批/基线重生成/回滚 + `ACTION-ID|指标|动作|负责人|截止周|验收` 覆盖第 4 节）；9. 交接 A04/A10–A12 与 `[假设]`。"""

    concise_tasks = f"""1. 按第 2 节 EVM 数字展示公式并判定：{evm_formula_compact(ctx)}；状态 {status}。纠偏：{evm_actions_compact(ctx)}。
2. 按「{scope}」出 3 级 WBS（工作包/负责人/交付物/依赖）、里程碑+甘特+关键路径（{planned} 周/已第 {elapsed} 周，{done_weeks}/{remain_weeks} 重排）、`RISK-REG`、`RACI`、`COMM-PLAN`、`PROC-PLAN`（按第 2 节栈）、`CHG-CTRL`（变更单+回滚）；交接 A04/A10–A12，标 PM 评分点与 `[TRACE]`。"""
    concise_output = """输出 9 节：1) `EVM-BASE`（公式表+解读）；2) `WBS` 表；3) `SCHED`（里程碑+甘特+关键路径）；4) `RISK-REG`；5) `RACI`；6) `COMM-PLAN`；7) `PROC-PLAN`；8) `CHG-CTRL`（变更单+纠偏表）；9) 交接摘要与 `[假设]`。"""

    examples = _evm_example(ctx)

    extended = [
        "公式复核：逐项用 EVM 输入重算 PV/EV/AC/SV/CV/SPI/CPI/EAC/ETC/VAC，确认与第 2 节一致；TCPI 仅在 AC<BAC 时计算，否则写 `N/A（剩余预算≤0，无定义）`；不一致时以第 2 节为唯一基线并注明“以系统基线为准”。",
        "纠偏可执行性：每条纠偏动作有负责人、截止周、验收指标与复核方式；不得只写“加强管理/提高效率”；AC≥BAC 时须给追加预算/缩范围/变更单路径。",
        f"WBS 覆盖：全部范围项 + 需求/设计/测试/部署/文档/答辩；每个工作包有交付物与验收标准；无“无主”工作包；已完成（{done_weeks}）与剩余（{remain_weeks}）不重叠。",
        f"关键路径与剩余周：{current_week}、剩余 {remaining} 周，检查关键路径能否在剩余周期完成；不能则给范围裁剪或延期变更单，并留 ≥ 1 周缓冲（`[假设]`）。",
        f"RACI 检查：每项活动唯一 A；PM/后端/前端/测试文档投入合计与 {team} 人团队一致；评阅教师只做 C/I，不承担执行 R。",
        f"风险-纠偏联动：SPI/CPI 风险（当前 {status}）是否有触发条件、应对动作、责任人与残余风险；与 A12 变更单、A11 文档基线同步。",
        "预算与外部资源：不虚构云资源费用；未提供费用标 `[假设]`；新增现金支出须走变更；不启用真实支付/短信。",
    ]

    rubric_notes = {
        "PM-INTEGRATION": "EVM/变更整合基线。",
        "PM-SCOPE": "WBS 覆盖范围与不做。",
        "PM-SCHEDULE": "里程碑/甘特/关键路径。",
        "PM-COST": "引用 EVM 数字/公式+纠偏。",
        "PM-QUALITY": "工作包验收与证据。",
        "PM-RESOURCE": "每项唯一 A、投入匹配。",
        "PM-COMMS": "会议/同步/升级。",
        "PM-RISK": "触发/责任人/残余。",
        "PM-PROCUREMENT": "按栈给成本边界与退出。",
        "PM-STAKEHOLDER": "参与/验收/升级。",
        "TRACE": "ID 回指与 A04/A10–A12。",
    }

    spec = {
        "role": role,
        "tasks": tasks,
        "output": output,
        "concise_tasks": concise_tasks,
        "concise_output": concise_output,
        "examples": examples,
        "extended": extended,
        "rubric_notes": rubric_notes,
        "acceptance": [
            "原样引用第 2 节 EVM 数字并展示公式；各项与基线一致；TCPI 给数值或 `N/A（剩余预算≤0，无定义）`，不改数、不写 0.000。",
            f"`WBS` 覆盖「{scope}」+ 全生命周期，含负责人/工期/交付物/验收与已完成/剩余周；`SCHED` 含里程碑、甘特、关键路径/缓冲，按{current_week}、余 {remaining} 周重排；`RISK-REG` 8–10 条含触发/应对/责任人/残余；`RACI` 每项唯一 A 且投入与 {team} 人匹配；`COMM-PLAN`/`PROC-PLAN`/`CHG-CTRL` 齐全。",
            "标 PM 评分点与 `[TRACE]`，交接 A04/A10–A12；`[假设]`/待确认齐全，无占位符/真实 PII。",
        ],
        "constraints": [
            "EVM 以第 2 节为唯一基线：原样引用并展示公式，不改数/重算/改写；TCPI 无定义写 `N/A（剩余预算≤0，无定义）` 并解释追加预算/缩范围/变更路径。",
            f"计划适配 {team} 人/{planned} 周（第 {elapsed} 周/{pct}%）：{done_weeks} 已完成、{remain_weeks} 剩余、余 {remaining} 周可交付；纠偏落负责人/截止周/验收指标。",
            f"WBS 覆盖「{scope}」+ 全生命周期；不虚构费用/合同/供应商/成员，未提供标 `[假设]`；采购仅用第 2 节栈，不引入真实支付/短信/付费服务；只做项目管理。",
        ],
        "forbidden": [
            "不得改数/重算/改写 EVM 数字；TCPI 不适用不得写 0.000 或错误分母；不得按工时充抵 EV；不得无授权追加预算/延后里程碑，须给追加预算/缩范围/变更单路径。",
            "不得伪造完成证据/会议记录/审批；不得只写空话，不得漏 SPI/CPI 纠偏与责任人。",
        ],
    }
    return compose(ctx, spec)[0]


def _evm_example(ctx: BuildContext) -> str:
    """详尽档示例：主项目用真实 EVM 数字；EVM 不可用时用虚拟数字并明确标注。"""
    evm = ctx.evm or {}
    if evm.get("valid"):
        inp = evm.get("inputs") or {}
        bac = float(evm["bac"])
        ev = float(evm["ev"])
        ac = float(evm["ac"])
        planned = float(inp.get("planned_weeks") or 0)
        elapsed = float(inp.get("elapsed_weeks") or 0)
        pct = float(inp.get("percent_complete") or 0)
        na, tcpi_val, _ = _tcpi_state(ctx)

        def m(key: str) -> str:
            return format_money(float(evm[key]))

        rows = [
            ("PV", "BAC × 已过周/计划周", f"{_g(bac)} × {_g(elapsed)}/{_g(planned)}", m("pv")),
            ("EV", "BAC × 完成度", f"{_g(bac)} × {_g(pct)}%", m("ev")),
            ("AC", "实际成本", "—", m("ac")),
            ("SV", "EV − PV", f"{format_money(ev)} − {m('pv')}", m("sv")),
            ("CV", "EV − AC", f"{format_money(ev)} − {m('ac')}", m("cv")),
            ("SPI", "EV / PV", f"{format_money(ev)} / {m('pv')}", f"{evm['spi']:.3f}"),
            ("CPI", "EV / AC", f"{format_money(ev)} / {m('ac')}", f"{evm['cpi']:.3f}"),
            ("EAC", "BAC / CPI", f"{_g(bac)} ÷ ({_g(ev)}/{_g(ac)})", m("eac")),
            ("ETC", "EAC − AC", f"{m('eac')} − {m('ac')}", m("etc")),
            ("VAC", "BAC − EAC", f"{_g(bac)} − {m('eac')}", m("vac")),
        ]
        if na:
            rows.append(("TCPI", "(BAC − EV)/(BAC − AC)", "AC ≥ BAC，分母 ≤ 0", "N/A（无定义）"))
        else:
            rows.append(("TCPI", "(BAC − EV)/(BAC − AC)", f"({_g(bac)} − {_g(ev)})/({_g(bac)} − {_g(ac)})", tcpi_val))
        table = "\n".join(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} |" for r in rows)

        scope_items = project_scope(ctx)
        ents = project_entities(ctx)
        f1 = _clip(scope_items[0], 18) if scope_items else "核心业务（`[假设]`）"
        e1 = _clip(ents[0], 12) if ents else "业务记录（`[假设]`）"
        acc_first = acceptance_items(ctx)[0] if acceptance_items(ctx) else "P0 可演示且验收证据齐全（`[假设]`）"
        acc_brief = _clip(acc_first, 30)
        next_w = _next_week(ctx)
        tcpi_line = (
            "\n> 本项目 AC ≥ BAC：TCPI 不适用，写 `N/A（剩余预算≤0，无定义）` 并解释追加预算/缩范围/变更单路径，不得写 0.000。\n"
            if na
            else ""
        )
        return f"""**示例（使用本项目第 2 节真实 EVM 数字；仅示意表结构与纠偏粒度，禁止改数）**

| 指标 | 公式 | 代入 | 结果 |
| --- | --- | --- | --- |
{table}
{tcpi_line}
纠偏与工作包节选：
| ACTION-ID | 针对指标 | 动作 | 负责人 | 截止周 | 验收指标 |
| --- | --- | --- | --- | --- | --- |
| ACT-01 | SPI/CPI | 冻结/后移非核心范围，资源压回主流程与答辩必演路径 | 项目经理 | {next_w} | 范围冻结清单签字；P0 覆盖率 100% |
| ACT-02 | SPI | 剩余工作拆到 1 周粒度，识别可并行项并留缓冲 | 项目经理 + 后端 | {next_w} | 周计划完成率 ≥ 90% |

| WBS-ID | 工作包 | 负责人 | 工期 | 交付物 | 验收标准 |
| --- | --- | --- | --- | --- | --- |
| WP-3.2 | {f1}（{e1}） | 后端 | 1–2 周 | 可演示增量 + 测试/验收证据 | {acc_brief} |"""

    return """**示例（虚拟数字，仅示意输出格式；本项目 EVM 当前不可用，禁止照抄示例数字）**

| 指标 | 公式 | 代入 | 结果 |
| --- | --- | --- | --- |
| PV | BAC × 已过周/计划周 | 10000 × 5/10 | 5000.00 |
| EV | BAC × 完成度 | 10000 × 40% | 4000.00 |
| AC | 实际成本 | — | 4500.00 |
| SV | EV − PV | 4000.00 − 5000.00 | −1000.00 |
| CV | EV − AC | 4000.00 − 4500.00 | −500.00 |
| SPI | EV / PV | 4000.00 / 5000.00 | 0.800 |
| CPI | EV / AC | 4000.00 / 4500.00 | 0.889 |
| EAC | BAC / CPI | 10000 ÷ (4000/4500) | 11250.00 |
| ETC | EAC − AC | 11250.00 − 4500.00 | 6750.00 |
| VAC | BAC − EAC | 10000.00 − 11250.00 | −1250.00 |
| TCPI | (BAC − EV)/(BAC − AC) | (10000 − 4000)/(10000 − 4500) | 1.091 |

本项目 EVM 不可用时，第 1 节应改为：数据缺口（缺失字段）+ 补数清单（找谁补、何时补）+ `[假设]` + 补数后的分析模板；不得给出 SPI/CPI 结论。"""


BUILDERS = {
    "privacy": build_privacy,
    "requirements": build_requirements,
    "evm": build_evm,
}
