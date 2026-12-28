"""提示词编译器公共骨架（V3.1 缓存命中版）。

13 个 Agent 的提示词共用同一套“可追溯、可脱敏、可验收、可缓存”的骨架：

    <!-- ZC-CACHE ... -->## 共享缓存前缀（共享快照 + 全局约束/验收/禁止）
    → # A01 … 标题 → 1 角色 → 2 项目上下文（本环节补充） → 3 上游依据 → 4 本阶段任务
    → 5 评分点与门禁 → 6 强制约束（附加） → 7 输出格式 → 8 验收清单（附加）
    → 9 禁止事项（补充） → 10 下一步衔接 →（详尽版）附录 A 示例 / 附录 B 扩展检查
    → 运行信息（易变：版本/时间/指纹/缓存键/预算）→ ZC-BIND

提示词对 LLM 前缀缓存（Prompt Caching）友好：
- 同一项目、共享快照不变时，13 条提示词的文首「共享缓存前缀」逐字相同，且与 Agent、档位、版本号、
  生成时间、上游版本、反馈/变更状态无关；重生成/迭代时复用缓存。
- 易变元数据统一放在文末「运行信息」与 ZC-BIND 注释中，不污染前缀。
- 共享快照只包含 13 个 Agent 共同读取的 7 个项目字段（见 prompt_cache.SHARED_FIELDS）。
- 前缀哈希只覆盖共享快照与共用规则渲染后的文本；仅非共享字段（目标用户、技术栈、EVM、
  团队、raw_notes 等）变化时，前缀与缓存键保持不变。

每个 Agent 的 builder 只需专注本阶段的专业内容（tasks / output / acceptance /
examples 等），共享前缀、上下文、脱敏、评分点、约束、追溯、指纹由本模块统一生成。
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any

from .. import prompt_cache, registry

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
        text = text[:limit].rstrip() + "…（已截断；完整内容见随附/导出包中的项目档案原文）"
    text = text.replace("|", "\\|").replace("\n", "<br>")
    return text or "—"


def _truncate(value: Any, limit: int) -> str:
    text = "" if value is None else str(value).strip()
    if len(text) > limit:
        return text[:limit].rstrip() + "…（已截断；完整内容见随附/导出包中的项目档案原文）"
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


def _masking_line(ctx: BuildContext) -> str:
    masking = ctx.masking or {}
    if masking.get("has_sensitive"):
        types = "、".join(f"{k}×{v}" for k, v in masking.get("types", {}).items())
        return f"已自动脱敏 {masking.get('count', 0)} 处（{types or '敏感信息'}），原文未进入本提示词；不得尝试还原。"
    raw = str(ctx.project.get("raw_notes", ""))
    if "源文档含" in raw and ("脱敏" in raw or "不写入" in raw):
        # 源文档里的身份信息在解析阶段已被拦截，不进入档案与上下文；不能让提示词误称“未检出”。
        return "项目档案字段未检出敏感信息；源文档中的身份信息（如姓名、学号、指导教师）已在解析阶段脱敏且原文未进入本提示词；仍须只使用虚构或已脱敏数据。"
    return "未检出敏感信息；仍须只使用虚构或已脱敏数据。"


def _shared_snapshot_rows(ctx: BuildContext) -> list[tuple[str, str]]:
    """13 个 Agent 共同读取的项目快照（进共享缓存前缀；顺序固定）。

    只能放入每个 Agent 的 fields 都包含的字段（见 prompt_cache.SHARED_FIELDS）；
    任何 Agent 专属字段（target_users / stacks / EVM / team / raw_notes 等）不得进入。
    """
    project = ctx.project
    return [
        ("项目名称", _cell(project.get("name", "—"))),
        ("项目类型", _cell(ctx.labels.get("project_type", "—"))),
        ("课程/标准", _cell(ctx.labels.get("course_profile", "—"))),
        ("项目背景", _cell(project.get("description", ""), 520)),
        ("核心范围", _cell(project.get("scope", ""), 360)),
        ("业务实体", _cell(project.get("entities", ""), 220)),
        ("额外要求", _cell(project.get("extra_requirements", ""), 360)),
        ("脱敏说明", _masking_line(ctx)),
    ]


def _context_section(ctx: BuildContext, extra_rows: list[tuple[str, str]] | None = None) -> str:
    """第 2 节只放本 Agent 额外读取的字段；共享快照/脱敏说明在文首缓存前缀。"""
    agent_fields = set(ctx.agent["fields"])
    project = ctx.project
    rows: list[tuple[str, str]] = []

    if "target_users" in agent_fields:
        rows.append(("目标用户 / 干系人", _cell(project.get("target_users", ""), 260)))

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
        # A12 已通过变更块展示字段 diff，补充信息只留摘录，避免长文本重复占预算。
        raw_cap = 160 if ctx.agent["key"] == "change" else 420
        rows.append(("补充信息（已脱敏）", _cell(raw_fields, raw_cap)))

    if extra_rows:
        for label, value in extra_rows:
            rows.append((label, _cell(value)))

    if not rows:
        return (
            "## 2. 项目上下文（本环节补充，已脱敏）\n\n"
            "> 本环节不额外读取项目字段；共享快照见文首共享缓存前缀。"
        )
    lines = ["## 2. 项目上下文（本环节补充，已脱敏）", "", "| 项 | 内容 |", "| --- | --- |"]
    for label, value in rows:
        lines.append(f"| {label} | {value} |")
    lines.append("")
    lines.append("> 以上为本环节额外读取的字段，同为唯一事实来源；缺失信息先列 `[假设]` 并在末尾待确认。")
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
    "**唯一事实来源**：只用本提示词的项目上下文与上游产物；不臆造业务规则、数据、接口、测试结果或合规结论；缺失信息标 `[假设]` 并列入待确认。",
    "**数据安全**：示例只用虚构/脱敏数据；严禁真实手机号、学号、身份证、邮箱、密钥、Token、生产连接串；示例用 `138****8000`、`example.edu.cn` 等占位值。",
    "**合规底线**：遵守等保 2.0 与《个人信息保护法》最小必要、最小授权；敏感字段不进日志、提示词、测试夹具与导出。",
    "**可回滚可验收**：关键设计可回滚、可迁移、可验收；写明决策理由、替代方案与风险，禁止只给不可执行的口号。",
    "**技术栈锁定**：对齐项目声明的框架、数据库与部署；新增依赖/外部服务须单列“新增依赖与理由”，不得静默替换。",
    "**ID 与追溯**：产物用稳定 ID，建立“上游 ID → 本阶段 ID”映射，下游交接回指需求/验收项。",
    "**课程与文档**：中文 Markdown、结构清晰、表格可复制，能直接进入课程文档或 AI 对话；评分点与门禁可定位。",
    "**边界与交接**：只完成当前阶段；下游只给交接摘要与约束，不越界写实现；重大范围/预算/合规变更走变更流程。",
]

_GLOBAL_CONSTRAINTS_CONCISE = [
    "**唯一事实来源**：只用上下文与上游；缺失标 `[假设]`，不臆造。",
    "**数据安全**：只用虚构/脱敏数据；禁止真实手机号、学号、身份证、邮箱、密钥与生产连接串。",
    "**合规可回滚**：遵守等保 2.0 与最小必要；敏感字段不进日志与提示词；设计可回滚、可验收。",
    "**技术栈锁定**：严格对齐声明技术栈与课程评分点；新增依赖须单列理由。",
    "**ID 与追溯**：产物带稳定 ID 并回指上游；输出中文 Markdown，可直接粘贴。",
]

_GLOBAL_FORBIDDEN_STANDARD = [
    "不得输出真实敏感信息、密钥或可还原原文；不得伪造测试通过、评分证据、参考文献或合规结论。",
    "不得忽略、改写或编造项目上下文的 EVM、技术栈、范围、实体与评分点。",
    "不得引入未声明依赖/外部服务；不得把上游未提供的信息当已确认事实。",
    "不得做破坏性、不可回滚操作（如直接 `DROP` 生产表、`git push --force` 主分支、无备份迁移）。",
    "不得只给泛泛建议；每条结论须落到本项目的字段、ID、表、接口、文件或示例。",
]

_GLOBAL_FORBIDDEN_CONCISE = [
    "不得输出真实敏感信息、密钥或原文；不得伪造测试、评分证据或合规结论。",
    "不得改写 EVM、技术栈、范围与评分点；不得编造事实或依赖。",
    "不得给出不可回滚操作；不得只给空泛建议。",
]

_GLOBAL_ACCEPTANCE = [
    "已按「输出格式」逐节交付，表格/清单/代码块完整，无未替换占位符。",
    "所有数字、ID、技术栈可回溯到项目上下文或上游；无真实敏感信息。",
    "第 5 节课程评分点与工程门禁均有落点，并在产物中用代码标注。",
    "文末附「交接摘要」：3–5 条关键结论、下游 ID/产物清单、待确认假设。",
]

_GLOBAL_ACCEPTANCE_CONCISE = [
    "按「输出格式」逐节交付，无占位符；数字、ID、技术栈可回溯，无真实敏感信息。",
    "覆盖第 5 节评分点/门禁并在文末给出「交接摘要」（结论 + 交接 ID/产物 + 假设）。",
]


def _cache_core(ctx: BuildContext) -> str:
    """共享缓存前缀的正文（不含 ZC-CACHE 标记，标记里的 prefix_tokens 不参与哈希）。"""
    lines = [
        prompt_cache.CACHE_PREFIX_HEADING,
        "",
        "### 项目快照（已脱敏）",
        "",
    ]
    for label, value in _shared_snapshot_rows(ctx):
        lines.append(f"- {label}：{value}")
    lines.extend([
        "",
        "> 唯一事实来源；缺失信息标 `[假设]` 待确认，勿把常识当事实。",
        "",
        "### 全局强制约束",
        "",
    ])
    base = _GLOBAL_CONSTRAINTS_CONCISE if ctx.detail == "concise" else _GLOBAL_CONSTRAINTS_STANDARD
    lines.extend(f"- {item}" for item in base)
    lines.extend(["", "### 全局验收基线", ""])
    accept = _GLOBAL_ACCEPTANCE_CONCISE if ctx.detail == "concise" else _GLOBAL_ACCEPTANCE
    lines.extend(f"- [ ] {item}" for item in accept)
    lines.extend(["", "### 全局禁止事项", ""])
    forbidden = _GLOBAL_FORBIDDEN_CONCISE if ctx.detail == "concise" else _GLOBAL_FORBIDDEN_STANDARD
    lines.extend(f"- {item}" for item in forbidden)
    lines.extend(["", "> 第 2/6/8/9 节只列本环节补充项；全局规则见本前缀。"])
    return "\n".join(lines)


def build_cache_prefix(ctx: BuildContext) -> tuple[str, dict]:
    """渲染共享缓存前缀，返回 (前缀文本, 缓存信息)。

    - prefix_hash 只覆盖共享快照 + 全局规则的渲染文本（不含 Agent/版本/时间/上游/反馈/变更）。
    - 标记里的 prefix_tokens 通过迭代估算稳定；标记本身不参与哈希，避免自引用。
    - 仅非共享字段变化（目标用户、技术栈、EVM、团队、raw_notes 等）时，缓存键不变。
    """
    core = _cache_core(ctx)
    prefix_hash = hashlib.sha256(core.encode("utf-8")).hexdigest()[:16]
    key = prompt_cache.cache_key(ctx.project.get("code", "ZC-0000"), prefix_hash)
    text = ""
    prefix_tokens = 0
    for _ in range(8):
        marker = (
            f"{prompt_cache.CACHE_START_PREFIX}key={key} "
            f"prefix_tokens={prefix_tokens} hash={prefix_hash} -->"
        )
        text = f"{marker}\n{core}\n{prompt_cache.CACHE_END}"
        tokens = estimate_tokens(text)
        if tokens == prefix_tokens:
            break
        prefix_tokens = tokens
    info = {
        "layout": prompt_cache.CACHE_LAYOUT,
        "key": key,
        "prefix_hash": prefix_hash,
        "prefix_tokens": prefix_tokens,
        "cacheable": True,
        "shared_fields": list(prompt_cache.SHARED_FIELDS),
        "detail": ctx.detail,
    }
    return text, info


def _constraints_section(ctx: BuildContext, extra: list[str] | None) -> str:
    lines = ["## 6. 强制约束"]
    if extra:
        lines.extend(["", "**本环节附加约束**"])
        lines.extend(f"- {item}" for item in extra)
    feedback_checks = [str(item).strip() for item in (ctx.settings.get("extra_checks") or []) if str(item).strip()]
    if feedback_checks:
        lines.extend(["", "**反馈迭代追加检查（来自历史效果复盘，必须逐条落实并在交付中回应）**"])
        lines.extend(f"- {item}" for item in feedback_checks)
    if not extra and not feedback_checks:
        lines.extend(["", "本环节无附加约束；全局约束见文首共享缓存前缀。"])
    return "\n".join(lines)


def _forbidden_section(ctx: BuildContext, extra: list[str] | None) -> str:
    lines = ["## 9. 禁止事项"]
    if extra:
        lines.append("")
        lines.extend(f"- {item}" for item in extra)
    else:
        lines.extend(["", "本环节无额外禁止项；全局禁止事项见文首共享缓存前缀。"])
    return "\n".join(lines)


def _acceptance_section(ctx: BuildContext, acceptance: list[str]) -> str:
    lines = ["## 8. 验收清单（完成后逐项自检）", ""]
    if acceptance:
        lines.append(_checkbox_list(acceptance))
    else:
        lines.append("本环节无额外验收项；全局验收基线见文首共享缓存前缀。")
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
        lines.append("本提示词是闭环终点，没有下游提示词。请把输出回填到项目档案（或随附的导出包），应用优化后将触发全链路重生成；如需回退，可在版本历史中恢复。")
    if next_note:
        lines.extend(["", next_note.strip()])
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 组合渲染
# ---------------------------------------------------------------------------


def _running_info(ctx: BuildContext, cache_info: dict) -> str:
    """文末易变元信息：不进入共享缓存前缀，避免版本/时间/指纹破坏缓存。"""
    lines = [
        "## 运行信息（不参与缓存）",
        "",
        f"- 版本 v{ctx.version} ｜ 生成 {ctx.now or '—'} ｜ {ctx.detail_label}档 ｜ 预算 ≤{ctx.effective_budget} tokens ｜ 元数据 v{ctx.metadata_version} ｜ 缓存键 `{cache_info['key']}` ｜ 前缀 {cache_info['prefix_tokens']} tokens",
        f"- 指纹 `{ctx.fingerprint}`；用法：整段复制；先上游或粘贴上游产物；指纹不符请停止。",
    ]
    return "\n".join(lines)


def compose(ctx: BuildContext, spec: dict) -> tuple[str, dict]:
    """根据 builder 返回的 spec 渲染完整提示词。

    版式：共享缓存前缀 → Agent 标题 → 1–10 节 → 附录 → 运行信息 → ZC-BIND。
    返回 (提示词全文, 元信息)，元信息含 tokens、sections 与 cache（缓存键/前缀/哈希）等。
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
    # 全局验收基线在共享缓存前缀中，本环节只渲染 spec 自己的验收项。

    cache_prefix, cache_info = build_cache_prefix(ctx)
    sections: list[str] = [cache_prefix, _title(ctx)]
    sections.append(f"## 1. 角色\n\n{role_text.strip()}")
    sections.append(_context_section(ctx, spec.get("context_extra")))
    sections.append(_upstream_section(ctx, spec.get("upstream_extra", "")))
    sections.append(f"## 4. 本阶段任务\n\n{tasks.strip()}")
    sections.append(_rubric_section(ctx, spec.get("rubric_notes")))

    constraints = [c for c in (spec.get("constraints") or []) if c]
    sections.append(_constraints_section(ctx, constraints))

    output_body = f"## 7. 输出格式\n\n{output.strip()}\n\n> **收尾强制**：在正文最后增加「交接摘要」小节（3–5 条关键结论 + 交给下游的 ID/产物清单 + 待确认假设）。"
    sections.append(output_body)

    sections.append(_acceptance_section(ctx, acceptance))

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

    sections.append(_running_info(ctx, cache_info))
    body = "\n\n".join(sections)
    marker = (
        f"\n\n<!-- ZC-BIND project={ctx.project_id} code={ctx.project.get('code', '')} "
        f"agent={ctx.agent['key']} ctx={ctx.context_hash} meta=v{ctx.metadata_version} prompt=v{ctx.version} -->\n"
    )
    text = body.rstrip() + marker
    meta = {
        "detail": detail,
        "tokens": estimate_tokens(text),
        "sections": len(sections) + 1,
        "cache": cache_info,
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
        return "- 项目档案字段自动扫描未发现手机号、邮箱、身份证、学号、姓名、密钥/凭证等高敏模式；源文档或上游中的身份信息由解析/脱敏环节处理，以「补充信息」脱敏备注为准；仍须按“虚构/脱敏数据”执行。"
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
