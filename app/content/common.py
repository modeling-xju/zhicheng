"""提示词编译器公共骨架。

13 个 Agent 的提示词共用同一套“可追溯、可脱敏、可验收”的骨架，避免各写各的：
    1 角色 → 2 项目上下文 → 3 上游依据 → 4 本阶段任务 → 5 评分点与门禁
    → 6 强制约束 → 7 输出格式 → 8 验收清单 → 9 禁止事项 → 10 下一步衔接
    →（详尽版）附录 A 示例 / 附录 B 扩展检查

每个 Agent 的 builder 只需专注本阶段的专业内容（tasks / output / acceptance /
examples 等），上下文、脱敏、评分点、约束、追溯、指纹由本模块统一生成。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .. import registry

# ---------------------------------------------------------------------------
# 上下文对象
# ---------------------------------------------------------------------------


@dataclass
class BuildContext:
    """一次提示词编译所需的全部上下文（由 app.compiler 构造）。

    字段说明（内容开发只需关心这些）：
    - agent / stage：registry 中的注册信息。
    - project：**已脱敏**的项目元数据，含 id、code 与全部项目字段；不要尝试还原原文。
    - labels：选项中文标签（project_type、course_profile、frontend_stack、backend_stack、
      database、diagram_tool、deployment、sensitivity_level、detail_level、course_profile_short）。
    - stacks：带技术细节的栈描述：frontend / backend / database / deployment / diagram_tool。
    - evm：app.engine.evm.compute_evm 的完整结果（bac/pv/ev/ac/sv/cv/spi/cpi/eac/etc/vac/tcpi/
      status_label/health/insights/actions/formulas/as_of 等）。
    - masking：脱敏报告 {count, types, fields:[{field,label,count,types,previews}], items:[...], has_sensitive}。
    - upstream：{agent_key: {"version": int|None, "title": str}}，依赖的上游当前版本。
    - changes：最近变更事件列表（最多 5 条），结构见 SPEC；无变更时为空列表。
    - active_change：最新变更事件（可能 status=open/resolved/superseded），无则 None。
    - feedback：反馈汇总（count/avg_rating/outcomes/tags/by_agent/items/suggestions 等）；
      无反馈时 count=0。
    - context_hash：完整上下文指纹（hex）；visible 指纹取前 8 位。
    - version：本次将生成的提示词版本号；metadata_version：项目元数据版本。
    - detail：当前编译档位（concise/standard/detailed）；include_examples：是否带示例。
    - effective_budget：当前 token 预算。
    """

    agent: dict
    stage: dict
    project: dict
    labels: dict
    stacks: dict
    settings: dict
    evm: dict
    masking: dict
    upstream: dict = field(default_factory=dict)
    changes: list = field(default_factory=list)
    active_change: dict | None = None
    feedback: dict = field(default_factory=dict)
    context_hash: str = ""
    version: int = 1
    metadata_version: int = 1
    now: str = ""
    detail: str = "standard"
    include_examples: bool = True
    effective_budget: int = 3800

    @property
    def detail_label(self) -> str:
        return registry.detail_label(self.detail)

    @property
    def fingerprint(self) -> str:
        return f"{self.project.get('code', 'ZC-0000')} / {self.agent['id']} / {self.context_hash[:8]}"

    @property
    def project_id(self) -> str:
        return str(self.project.get("id", ""))

    def stack(self, key: str) -> str:
        return self.stacks.get(key, self.labels.get(key, "—"))


# ---------------------------------------------------------------------------
# Token 估算
# ---------------------------------------------------------------------------

_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_ASCII_WORD_RE = re.compile(r"[A-Za-z0-9_]+(?:[.\-+/:][A-Za-z0-9_]+)*")
_PUNCT_RE = re.compile(r"[^\sA-Za-z0-9_\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")


def estimate_tokens(text: str) -> int:
    """轻量 token 估算：中文约 1.05 token/字，英文/数字词约 1.3，标点约 0.5。"""
    if not text:
        return 0
    cjk = len(_CJK_RE.findall(text))
    words = len(_ASCII_WORD_RE.findall(text))
    punct = len(_PUNCT_RE.findall(text))
    marks = sum(text.count(ch) for ch in "。，、；：！？（）【】《》“”‘’…—")
    punct = max(0, punct - marks)
    return int(round(cjk * 1.05 + words * 1.3 + punct * 0.5 + marks * 0.8))


# ---------------------------------------------------------------------------
# Markdown / 文本工具
# ---------------------------------------------------------------------------


def _cell(value: Any, limit: int | None = None) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if limit and len(text) > limit:
        text = text[:limit].rstrip() + "…（已截断，完整内容见项目档案）"
    text = text.replace("|", "\\|").replace("\n", "<br>")
    return text or "—"


def _truncate(value: Any, limit: int) -> str:
    text = "" if value is None else str(value).strip()
    if len(text) > limit:
        return text[:limit].rstrip() + "…（已截断，完整内容见项目档案）"
    return text


def _bullet_list(items: list[str], ordered: bool = False) -> str:
    lines = []
    for index, item in enumerate(items, start=1):
        prefix = f"{index}." if ordered else "-"
        lines.append(f"{prefix} {item}")
    return "\n".join(lines)


def _checkbox_list(items: list[str]) -> str:
    return "\n".join(f"- [ ] {item}" for item in items)


# ---------------------------------------------------------------------------
# 各区块
# ---------------------------------------------------------------------------


def _title(ctx: BuildContext) -> str:
    return f"# {ctx.agent['id']} {ctx.agent['name']}提示词 · {ctx.project.get('name', '未命名项目')}"


def _header(ctx: BuildContext) -> str:
    lines = [
        _title(ctx),
        "",
        f"> **智程提示词工坊** ｜ {ctx.agent['id']} {ctx.agent['name']} ｜ 阶段 {ctx.stage['no']}「{ctx.stage['label']}」· {ctx.stage['verb']}",
        f"> 项目：{ctx.project.get('name', '—')}（{ctx.project.get('code', '—')}）｜ 上下文指纹：`{ctx.fingerprint}` ｜ 提示词版本：v{ctx.version}",
        f"> 生成时间：{ctx.now or '—'} ｜ 详细度：{ctx.detail_label} ｜ 预算：≤ {ctx.effective_budget} tokens ｜ 元数据版本：v{ctx.metadata_version}",
        "> 用法：整段复制给 AI；先完成上游，或在「上游依据」中粘贴上游产物。若上下文指纹与项目不符，请停止并提示串项。",
    ]
    return "\n".join(lines)


def _context_section(ctx: BuildContext, extra_rows: list[tuple[str, str]] | None = None) -> str:
    agent_fields = set(ctx.agent["fields"])
    project = ctx.project
    rows: list[tuple[str, str]] = []

    rows.append(("项目名称", _cell(project.get("name", "—"))))
    rows.append(("项目类型", _cell(ctx.labels.get("project_type", "—"))))
    rows.append(("课程 / 标准", _cell(ctx.labels.get("course_profile", "—"))))
    rows.append(("项目背景", _cell(project.get("description", ""), 520)))

    if "target_users" in agent_fields:
        rows.append(("目标用户 / 干系人", _cell(project.get("target_users", ""), 260)))
    if "scope" in agent_fields:
        rows.append(("核心范围 / 模块", _cell(project.get("scope", ""), 360)))
    if "entities" in agent_fields:
        rows.append(("核心业务实体", _cell(project.get("entities", ""), 220)))

    stack_bits = []
    if "frontend_stack" in agent_fields:
        stack_bits.append(f"前端：{ctx.stacks.get('frontend', '—')}")
    if "backend_stack" in agent_fields:
        stack_bits.append(f"后端：{ctx.stacks.get('backend', '—')}")
    if "database" in agent_fields:
        stack_bits.append(f"数据库：{ctx.stacks.get('database', '—')}")
    if "deployment" in agent_fields:
        stack_bits.append(f"部署：{ctx.stacks.get('deployment', '—')}")
    if stack_bits:
        rows.append(("技术栈", _cell("；".join(stack_bits))))
    if "diagram_tool" in agent_fields:
        rows.append(("绘图工具", _cell(ctx.stacks.get("diagram_tool", "—"))))

    plan_bits = []
    if "team_size" in agent_fields:
        plan_bits.append(f"团队 {project.get('team_size', '—')} 人")
    if "planned_weeks" in agent_fields:
        plan_bits.append(f"计划 {project.get('planned_weeks', '—')} 周")
    if "elapsed_weeks" in agent_fields:
        plan_bits.append(f"当前第 {project.get('elapsed_weeks', '—')} 周")
    if "percent_complete" in agent_fields:
        plan_bits.append(f"完成度 {project.get('percent_complete', '—')}%")
    if plan_bits:
        rows.append(("团队与周期", _cell("；".join(plan_bits))))

    evm_fields = {"planned_weeks", "elapsed_weeks", "percent_complete", "budget", "actual_cost"}
    if evm_fields & agent_fields:
        evm = ctx.evm or {}
        if evm.get("valid"):
            rows.append((
                "成本与挣值基线",
                _cell(
                    f"BAC ¥{evm['bac']:,.2f}；PV ¥{evm['pv']:,.2f}；EV ¥{evm['ev']:,.2f}；AC ¥{evm['ac']:,.2f}；"
                    f"SV ¥{evm['sv']:,.2f}；CV ¥{evm['cv']:,.2f}；SPI {evm['spi']:.3f}；CPI {evm['cpi']:.3f}；"
                    f"{evm['status_label']}。"
                ),
            ))
        elif "budget" in agent_fields or "actual_cost" in agent_fields:
            rows.append(("成本与挣值基线", "预算 / 计划周数等数据待完善，EVM 暂不可用；不得编造数字。"))

    if "compliance" in agent_fields:
        rows.append(("合规要求", _cell(project.get("compliance", ""), 300)))
    if "sensitivity_level" in agent_fields:
        rows.append(("敏感级别", _cell(ctx.labels.get("sensitivity_level", "—"))))

    raw_fields = project.get("raw_notes", "")
    if "raw_notes" in agent_fields and raw_fields:
        rows.append(("补充信息（已脱敏）", _cell(raw_fields, 420)))

    if "extra_requirements" in agent_fields:
        rows.append(("额外要求", _cell(project.get("extra_requirements", ""), 360)))

    masking = ctx.masking or {}
    if masking.get("has_sensitive"):
        types = "、".join(f"{k}×{v}" for k, v in masking.get("types", {}).items())
        rows.append(("脱敏说明", f"已自动脱敏 {masking.get('count', 0)} 处（{types or '敏感信息'}），原文未进入本提示词；不得尝试还原。"))
    else:
        rows.append(("脱敏说明", "未检出敏感信息；仍须只使用虚构或已脱敏数据。"))

    if extra_rows:
        for label, value in extra_rows:
            rows.append((label, _cell(value)))

    lines = ["## 2. 项目上下文（已脱敏）", "", "| 项 | 内容 |", "| --- | --- |"]
    for label, value in rows:
        lines.append(f"| {label} | {value} |")
    lines.append("")
    lines.append("> 以上为唯一事实来源。缺失信息先列为 `[假设]` 并在末尾待确认；不要把常识补成“已确认事实”。")
    return "\n".join(lines)


def _upstream_section(ctx: BuildContext, extra_note: str = "") -> str:
    deps = ctx.agent["deps"]
    agent_key = ctx.agent["key"]
    lines = ["## 3. 上游依据与追溯", ""]
    if not deps:
        lines.append("本提示词是流水线起点，无上游依赖。它的输出将作为后续所有 Agent 的安全与合规基线。")
        if extra_note:
            lines.extend(["", extra_note.strip()])
        return "\n".join(lines)

    rows = []
    for dep in deps:
        dep_agent = registry.AGENTS[dep]
        version = (ctx.upstream.get(dep) or {}).get("version")
        version_text = f"v{version}" if version else "待生成"
        what = registry.HANDOFFS[(dep, agent_key)]
        rows.append((f"{dep_agent['id']} {dep_agent['name']}", what, version_text))

    if ctx.detail == "concise" or len(rows) > 6:
        lines.append("执行前先读取以下上游输出。若上游尚未生成，请先回到上一步；若上游与当前上下文冲突，以本提示词的项目上下文与硬约束为准，并把冲突写入假设清单。")
        lines.append("")
        for name, what, version_text in rows:
            lines.append(f"- **{name}**（{version_text}）：{what}")
    else:
        lines.append("| 上游 Agent | 本提示词需复用的内容 | 当前版本 |")
        lines.append("| --- | --- | --- |")
        for name, what, version_text in rows:
            lines.append(f"| {name} | {_cell(what)} | {version_text} |")
        lines.append("")
        lines.append("> 执行前先读取以上上游输出；若某上游尚未生成，请先完成上游。若上游与当前上下文冲突，以本提示词的项目上下文与硬约束为准，并把冲突写入假设清单。")

    if extra_note:
        lines.extend(["", extra_note.strip()])
    return "\n".join(lines)


def _rubric_section(ctx: BuildContext, notes: dict[str, str] | None = None) -> str:
    notes = notes or {}
    course_items = registry.rubric_for_profile(ctx.project.get("course_profile", "dual"), ctx.agent["rubric"])
    gate_items = registry.gates_for(ctx.agent["gates"])
    lines = ["## 5. 评分点与门禁", ""]

    if course_items:
        lines.append("**课程评分点（当前档位）**")
        if ctx.detail == "concise":
            for item in course_items:
                lines.append(f"- **{item['code']} {item['title']}**：{notes.get(item['code'], item['align'])}")
        else:
            lines.append("| 代码 | 评分点 | 本提示词必须交付 |")
            lines.append("| --- | --- | --- |")
            for item in course_items:
                lines.append(f"| {item['code']} | {item['title']} | {_cell(notes.get(item['code'], item['align']))} |")
    else:
        lines.append(
            f"**课程评分点**：当前课程档位为「{ctx.labels.get('course_profile', '—')}」，本环节的评分点不计入课程评分；"
            "仍按工程门禁与下游交接要求执行。"
        )

    if gate_items:
        lines.append("")
        lines.append("**工程门禁（所有档位强制）**")
        if ctx.detail == "concise":
            for item in gate_items:
                lines.append(f"- **{item['code']} {item['title']}**：{notes.get(item['code'], item['align'])}")
        else:
            lines.append("| 代码 | 门禁 | 本提示词必须落实 |")
            lines.append("| --- | --- | --- |")
            for item in gate_items:
                lines.append(f"| {item['code']} | {item['title']} | {_cell(notes.get(item['code'], item['align']))} |")

    lines.append("")
    lines.append("> 请在输出的对应位置标注评分点代码（如 `[SE-REQ]`、`[PM-COST]`、`[SEC]`），便于文档对齐与评分证据检索。")
    return "\n".join(lines)


_GLOBAL_CONSTRAINTS_STANDARD = [
    "**唯一事实来源**：只使用本提示词的项目上下文与上游产物；不臆造业务规则、数据、接口、测试结果或合规结论；缺失信息用 `[假设]` 标注并列入待确认问题。",
    "**数据安全**：示例只使用虚构或已脱敏数据；严禁输出真实手机号、学号、身份证号、邮箱、密钥、Token 或生产连接串；需要示例时用 `138****8000`、`example.edu.cn` 等占位值。",
    "**合规底线**：遵守等保 2.0 与《个人信息保护法》最小必要原则；敏感字段不进入日志、提示词、测试夹具与导出文件；权限遵循最小授权。",
    "**可回滚与可验收**：关键设计必须可回滚、可迁移、可验收；写明决策理由、替代方案与风险，禁止只给不可执行的口号。",
    "**技术栈锁定**：严格对齐项目声明的框架、数据库与部署方式；确需新增依赖/外部服务时，单列“新增依赖与理由”，不得静默替换。",
    "**ID 与追溯**：所有产物使用稳定 ID，建立“上游 ID → 本阶段 ID”映射；下游交接必须能回指到需求/验收项。",
    "**课程与文档导向**：输出中文 Markdown，结构清晰、表格可复制，能直接进入课程文档或 AI 对话；评分点与门禁要求必须在产物中可定位。",
    "**边界与交接**：只完成当前阶段；下游工作只给交接摘要与约束，不越界写完整实现；涉及范围、预算、合规的重大变更提示走变更流程。",
]

_GLOBAL_CONSTRAINTS_CONCISE = [
    "**唯一事实来源**：只用本项目上下文与上游产物；缺失信息标 `[假设]`，不臆造事实。",
    "**数据安全**：只用虚构/脱敏数据；禁止真实手机号、学号、身份证、邮箱、密钥与生产连接串。",
    "**合规可回滚**：遵守等保 2.0 与最小必要；敏感字段不进日志与提示词；设计可回滚、可验收。",
    "**技术栈锁定**：严格对齐声明技术栈与课程评分点；新增依赖须单列理由。",
    "**ID 与追溯**：所有产物带稳定 ID 并回指上游；输出中文 Markdown，直接可粘贴使用。",
]

_GLOBAL_FORBIDDEN_STANDARD = [
    "不得输出真实敏感信息、密钥或可还原的脱敏原文；不得伪造测试通过、评分证据、参考文献或合规结论。",
    "不得忽略、改写或编造项目上下文中的 EVM 数字、技术栈、范围、实体与课程评分点。",
    "不得引入未经声明的外部服务、框架或数据库；不得把上游未提供的信息当成已确认事实。",
    "不得给出破坏性、不可回滚的操作（如直接 `DROP` 生产表、`git push --force` 主分支、无备份迁移）。",
    "不得只给泛泛而谈的建议；每条结论必须落到本项目的字段、ID、表、接口、文件或示例。",
]

_GLOBAL_FORBIDDEN_CONCISE = [
    "不得输出真实敏感信息、密钥或原文；不得伪造测试结果、评分证据或合规结论。",
    "不得改写 EVM 数字、技术栈、范围与评分点；不得编造未提供的事实或依赖。",
    "不得给出不可回滚的破坏性操作；不得只给空泛建议。",
]

_GLOBAL_ACCEPTANCE = [
    "已按「输出格式」逐节交付，表格、清单与代码块完整，没有未替换占位符。",
    "所有数字、ID、技术栈都能回溯到项目上下文或上游；未出现真实敏感信息。",
    "第 5 节的课程评分点与工程门禁均有对应落点，并在产物中用代码标注。",
    "文末附「交接摘要」：3–5 条关键结论、交给下游的 ID/产物清单、待确认假设。",
]

_GLOBAL_ACCEPTANCE_CONCISE = [
    "按「输出格式」逐节交付，无占位符；数字、ID、技术栈可回溯，无真实敏感信息。",
    "覆盖第 5 节评分点/门禁并在文末给出「交接摘要」（结论 + 交接 ID/产物 + 假设）。",
]


def _constraints_section(ctx: BuildContext, extra: list[str] | None) -> str:
    lines = ["## 6. 强制约束", ""]
    base = _GLOBAL_CONSTRAINTS_CONCISE if ctx.detail == "concise" else _GLOBAL_CONSTRAINTS_STANDARD
    for item in base:
        lines.append(f"- {item}")
    if extra:
        lines.append("")
        lines.append("**本环节附加约束**")
        for item in extra:
            lines.append(f"- {item}")
    feedback_checks = [str(item).strip() for item in (ctx.settings.get("extra_checks") or []) if str(item).strip()]
    if feedback_checks:
        lines.append("")
        lines.append("**反馈迭代追加检查（来自历史效果复盘，必须逐条落实并在交付中回应）**")
        for item in feedback_checks:
            lines.append(f"- {item}")
    return "\n".join(lines)


def _forbidden_section(ctx: BuildContext, extra: list[str] | None) -> str:
    lines = ["## 9. 禁止事项", ""]
    base = _GLOBAL_FORBIDDEN_CONCISE if ctx.detail == "concise" else _GLOBAL_FORBIDDEN_STANDARD
    for item in base:
        lines.append(f"- {item}")
    if extra:
        for item in extra:
            lines.append(f"- {item}")
    return "\n".join(lines)


def _next_section(ctx: BuildContext, next_note: str = "") -> str:
    feeds = ctx.agent["feeds"]
    lines = ["## 10. 下一步衔接", ""]
    if feeds:
        lines.append("本提示词产出将作为以下提示词/环节的直接上游：")
        for key in feeds:
            target = registry.AGENTS[key]
            what = registry.HANDOFFS[(ctx.agent["key"], key)]
            lines.append(f"- **{target['id']} {target['name']}**：将读取「{what}」。")
        lines.append("")
        lines.append("完成后请把输出（或关键摘要与 ID）保留在项目中，再运行下游提示词；若项目档案发生变更，工坊将按影响矩阵触发相关提示词重生成。")
    else:
        lines.append("本提示词是闭环终点，没有下游提示词。请把输出回填到复盘页，应用优化后将触发全链路重生成；如需回退，可在版本历史中恢复。")
    if next_note:
        lines.extend(["", next_note.strip()])
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 组合渲染
# ---------------------------------------------------------------------------


def compose(ctx: BuildContext, spec: dict) -> tuple[str, dict]:
    """根据 builder 返回的 spec 渲染完整提示词。

    返回 (提示词全文, 元信息)，元信息含 chosen_detail、notes 等，供校验与调试。
    """
    detail = ctx.detail
    role_text = spec.get("role") or _default_role(ctx)
    tasks = spec.get("tasks", "")
    output = spec.get("output", "")
    if detail == "concise":
        tasks = spec.get("concise_tasks") or tasks
        output = spec.get("concise_output") or output
    elif detail == "detailed":
        tasks = spec.get("detailed_tasks") or tasks
        output = spec.get("detailed_output") or output

    acceptance = list(spec.get("acceptance") or [])
    if detail == "concise":
        acceptance = list(spec.get("concise_acceptance") or acceptance)
    elif detail == "detailed":
        acceptance = list(spec.get("detailed_acceptance") or acceptance)
    acceptance.extend(_GLOBAL_ACCEPTANCE_CONCISE if detail == "concise" else _GLOBAL_ACCEPTANCE)

    sections: list[str] = []
    sections.append(_header(ctx))
    sections.append(f"## 1. 角色\n\n{role_text.strip()}")
    sections.append(_context_section(ctx, spec.get("context_extra")))
    sections.append(_upstream_section(ctx, spec.get("upstream_extra", "")))
    sections.append(f"## 4. 本阶段任务\n\n{tasks.strip()}")
    sections.append(_rubric_section(ctx, spec.get("rubric_notes")))

    constraints = [c for c in (spec.get("constraints") or []) if c]
    sections.append(_constraints_section(ctx, constraints))

    output_body = f"## 7. 输出格式\n\n{output.strip()}\n\n> **收尾强制**：在正文最后增加「交接摘要」小节（3–5 条关键结论 + 交给下游的 ID/产物清单 + 待确认假设）。"
    sections.append(output_body)

    sections.append(f"## 8. 验收清单（完成后逐项自检）\n\n{_checkbox_list(acceptance)}")

    forbidden = [f for f in (spec.get("forbidden") or []) if f]
    sections.append(_forbidden_section(ctx, forbidden))
    sections.append(_next_section(ctx, spec.get("next_note", "")))

    if detail == "detailed":
        examples = (spec.get("examples") or "").strip()
        if examples and ctx.include_examples:
            sections.append(f"## 附录 A：示例（可选）\n\n> 示例仅示意结构与颗粒度，请用本项目真实字段/ID 替换，不要照抄。\n\n{examples}")
        extended = spec.get("extended")
        if extended:
            if isinstance(extended, list):
                extended_text = _bullet_list(extended)
            else:
                extended_text = str(extended).strip()
            sections.append(f"## 附录 B：扩展检查（详尽版）\n\n请在交付前额外核对：\n\n{extended_text}")

    body = "\n\n---\n\n".join(sections)
    marker = (
        f"\n\n<!-- ZC-BIND project={ctx.project_id} code={ctx.project.get('code', '')} "
        f"agent={ctx.agent['key']} ctx={ctx.context_hash} meta=v{ctx.metadata_version} prompt=v{ctx.version} -->\n"
    )
    text = body.rstrip() + marker
    meta = {
        "detail": detail,
        "tokens": estimate_tokens(text),
        "sections": len(sections) + 1,
    }
    return text, meta


def _default_role(ctx: BuildContext) -> str:
    standards = "、".join(ctx.agent.get("standards", []))
    return (
        f"你是一名{ctx.agent['role']}，正在为「{ctx.project.get('name', '本项目')}」完成{ctx.stage['label']}阶段的"
        f"「{ctx.agent['name']}」工作。你的专业标准：{standards}。"
        f"你的职责是：{ctx.agent['mission']} 本环节的提示词目标：{ctx.agent['prompt_focus']} "
        "你只对当前阶段负责，不替下游写完整实现；结论必须可验收、可追溯、能直接进入课程文档或 AI 对话。"
    )


# ---------------------------------------------------------------------------
# 给 builder 复用的小工具
# ---------------------------------------------------------------------------


def masking_lines(ctx: BuildContext) -> str:
    """把脱敏报告渲染为可读清单（A01 专用，也适用于 A10/A11 引用）。"""
    masking = ctx.masking or {}
    if not masking.get("has_sensitive"):
        return "- 自动扫描未发现手机号、邮箱、身份证、学号、姓名、密钥/凭证等高敏模式；仍须按“虚构/脱敏数据”执行。"
    lines = []
    for item in masking.get("fields", []):
        types = "、".join(f"{k}×{v}" for k, v in item.get("types", {}).items())
        previews = "、".join(f"`{p}`" for p in item.get("previews", []))
        lines.append(f"- 字段「{item.get('label', item.get('field'))}」：{types}；脱敏预览 {previews or '—'}")
    return "\n".join(lines)


def masking_summary(ctx: BuildContext) -> str:
    masking = ctx.masking or {}
    if not masking.get("has_sensitive"):
        return "未检出敏感信息"
    types = "、".join(f"{k}×{v}" for k, v in masking.get("types", {}).items())
    return f"已脱敏 {masking.get('count', 0)} 处（{types}）"


def evm_bullets(ctx: BuildContext) -> list[str]:
    """给 A03 / A11 等 prompt 嵌入的 EVM 确定性数字。"""
    from ..engine.evm import evm_bullets as _bullets

    return _bullets(ctx.evm)


def evm_block(ctx: BuildContext) -> str:
    return "\n".join(f"- {line}" for line in evm_bullets(ctx))


def feedback_block(ctx: BuildContext) -> str:
    """A13 用的反馈摘要（Markdown 片段）。"""
    fb = ctx.feedback or {}
    if not fb.get("count"):
        return "当前尚无提示词使用反馈（0 条）。请按“无反馈”分支输出基线复盘与首轮反馈采集方案。"
    lines = [
        f"- 反馈总数：{fb['count']} 条；平均评分：{fb.get('avg_rating', 0):.2f} / 5。",
        f"- 使用结果分布：" + "、".join(f"{registry.outcome_label(k)} {v} 条" for k, v in fb.get("outcomes", {}).items() if v),
        f"- 问题标签分布：" + ("、".join(f"{registry.tag_label(k)} ×{v}" for k, v in fb.get("tags", {}).items() if v) or "暂无"),
    ]
    by_agent = fb.get("by_agent") or []
    if by_agent:
        lines.append("- Agent 维度：")
        for item in by_agent:
            lines.append(
                f"  - {item.get('agent_id', '')} {item.get('agent_name', '')}：{item.get('count', 0)} 条，均分 {item.get('avg_rating', 0):.2f}"
                + (f"，主要问题：{'、'.join(registry.tag_label(t) for t in item.get('top_tags', []))}" if item.get("top_tags") else "")
            )
    items = fb.get("items") or []
    if items:
        lines.append("- 最近反馈原文（已脱敏）：")
        for item in items[:8]:
            tags = "、".join(registry.tag_label(t) for t in item.get("issue_tags", [])) or "无标签"
            comment = item.get("comment") or "（无补充）"
            lines.append(f"  - {item.get('agent_id', '')} {item.get('agent_name', '')}：{item.get('rating', 0)}★，{registry.outcome_label(item.get('outcome', ''))}，{tags}；评论：{comment}")
    suggestions = fb.get("suggestions") or []
    if suggestions:
        lines.append("- 系统规则引擎给出的初步建议（请在复盘中验证/修正）：")
        for suggestion in suggestions:
            lines.append(f"  - [{suggestion.get('id', '')}] {suggestion.get('title', '')}：{suggestion.get('rationale', '')} → {suggestion.get('action', '')}")
    return "\n".join(lines)


def changes_block(ctx: BuildContext) -> str:
    """A12 用的变更摘要（Markdown 片段）。"""
    changes = ctx.changes or []
    active = ctx.active_change
    if not changes:
        return "当前没有任何变更记录（项目处于初始基线）。请按“无变更”分支输出监控与重生成预案。"
    lines = []
    for event in changes[-5:][::-1]:
        status_text = {"open": "待处理", "resolved": "已闭环", "superseded": "已被后续变更取代"}.get(event.get("status", ""), event.get("status", ""))
        lines.append(f"### 变更 {event.get('id', '')}（v{event.get('from_version')} → v{event.get('to_version')}，{status_text}）")
        lines.append(f"- 发生时间：{event.get('created_at', '—')}；影响 {len(event.get('impacted', []))} 个 Agent，已重生成 {event.get('resolved_count', 0)}/{event.get('total', 0)}。")
        for change in event.get("changes", []):
            lines.append(f"- 字段 `{change.get('label', change.get('field'))}`：`{change.get('old', '—')}` → `{change.get('new', '—')}`")
        impacted = event.get("impacted", [])
        if impacted:
            lines.append("- 影响矩阵：" + "；".join(f"{item.get('agent_id', '')} {item.get('agent_name', '')}（{'直接' if item.get('direct') else '传递'}：{item.get('reason', '')}）" for item in impacted))
        if event.get("status") == "open":
            lines.append("- **这是当前待处理变更**：请以它为本次变更单主对象。")
        lines.append("")
    if active and active.get("status") != "open":
        lines.append(f"> 最新变更 {active.get('id')} 当前状态为「{active.get('status')}」；若本次是重生成后的复盘，请说明闭环情况与遗留风险。")
    return "\n".join(lines).strip()
