# -*- coding: utf-8 -*-
"""A01–A03 提示词 Builder（阶段 1：立项与规划）。

只负责组装各 Agent 的 spec 并交给 common.compose 渲染；公共骨架、脱敏报告与 EVM
数字均来自冻结模块，本文件不修改任何契约。
"""

from __future__ import annotations

import re
from typing import Any

from .common import BuildContext, compose, evm_block, masking_lines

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
    tcpi = float(evm["tcpi"])
    planned = float(inp.get("planned_weeks") or 0)
    elapsed = float(inp.get("elapsed_weeks") or 0)
    pct = float(inp.get("percent_complete") or 0)
    if planned > 0 and elapsed < planned:
        pv_part = f"PV=BAC×{_g(elapsed)}/{_g(planned)}={format_money(pv)}"
    else:
        pv_part = f"PV=BAC×min(已过周/计划周,1)={format_money(pv)}"
    return (
        f"BAC={format_money(bac)}；{pv_part}；EV=BAC×{_g(pct)}%={format_money(ev)}；"
        f"AC={format_money(ac)}；SV=EV−PV={format_money(sv)}；CV=EV−AC={format_money(cv)}；"
        f"SPI=EV/PV={spi:.3f}；CPI=EV/AC={cpi:.3f}；"
        f"EAC=BAC/CPI={_g(bac)}÷({_g(ev)}/{_g(ac)})≈{format_money(eac)}；"
        f"ETC=EAC−AC≈{format_money(etc)}；VAC=BAC−EAC≈{format_money(vac)}；"
        f"TCPI=(BAC−EV)/(BAC−AC)=({_g(bac)}−{_g(ev)})/({_g(bac)}−{_g(ac)})={tcpi:.3f}。"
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
    tcpi = float(evm["tcpi"])
    planned = float(inp.get("planned_weeks") or 0)
    elapsed = float(inp.get("elapsed_weeks") or 0)
    pct = float(inp.get("percent_complete") or 0)
    return (
        f"PV=BAC×{_g(elapsed)}/{_g(planned)}、EV=BAC×{_g(pct)}%、SV=EV−PV、CV=EV−AC、"
        f"SPI=EV/PV={evm['spi']:.3f}、CPI=EV/AC={evm['cpi']:.3f}、"
        f"EAC=BAC/CPI={_g(bac)}÷({_g(ev)}/{_g(ac)})≈{format_money(eac)}、ETC=EAC−AC≈{format_money(etc)}、"
        f"VAC=BAC−EAC≈{format_money(vac)}、TCPI=(BAC−EV)/(BAC−AC)={tcpi:.3f}"
    )


def evm_actions_full(ctx: BuildContext) -> str:
    """原样呈现引擎给出的纠偏动作（主项目 5 条；第二项目 3 条）。"""
    evm = ctx.evm or {}
    actions = [clean_text(a) for a in (evm.get("actions") or []) if clean_text(a)]
    if not actions or not evm.get("valid"):
        if not evm.get("valid"):
            return "待补齐 EVM 输入后，按 SPI<0.95 或 CPI<0.95 触发范围止损、关键路径重排、每周复核与变更单（`[假设]`）。"
        return "无预置纠偏动作；按 SPI/CPI 偏差自行给出可执行动作。"
    marks = "①②③④⑤⑥⑦⑧"
    return "；".join(f"{marks[i] if i < len(marks) else str(i + 1) + '.'}{action}" for i, action in enumerate(actions))


def evm_actions_compact(ctx: BuildContext) -> str:
    evm = ctx.evm or {}
    if not evm.get("valid"):
        return "补数后按 SPI/CPI 阈值给纠偏动作（`[假设]`）"
    short = [
        "范围止损：冻结非核心功能，资源压回主流程与答辩必演路径",
        "重排关键路径：剩余工作拆到 1 周粒度，识别可并行项并留缓冲",
        "每周按实际完成度复核 EVM，不以工时充抵 EV",
        "偏差写入 A12 变更单并同步 A03/A11 基线",
    ]
    if float(evm.get("vac", 0)) < 0:
        short.append("EAC 高于 BAC 时走变更单申请追加预算或延后里程碑")
    marks = "①②③④⑤"
    return "；".join(f"{marks[i]}{item}" for i, item in enumerate(short))


def spi_cpi_plain(ctx: BuildContext) -> tuple[str, str]:
    evm = ctx.evm or {}
    if not evm.get("valid"):
        return "—", "—"
    return f"{evm['spi']:.3f}", f"{evm['cpi']:.3f}"


# ---------------------------------------------------------------------------
# A01 脱敏预检 Agent
# ---------------------------------------------------------------------------


def build_privacy(ctx: BuildContext) -> str:
    name = project_name(ctx)
    scope = phrase(project_scope(ctx), "项目核心范围（未填写，按项目名称与背景推导并标 `[假设]`）")
    entities = phrase(project_entities(ctx), "用户、业务记录（未填写，按项目名称与背景推导并标 `[假设]`）")
    users = phrase(project_users(ctx), "目标用户（未填写，按项目名称与背景推导并标 `[假设]`）")
    compliance = clean_text(ctx.project.get("compliance")) or "等保 2.0 二级（课程模拟）与《个人信息保护法》最小必要原则（`[假设]`）"
    sensitivity = clean_text(ctx.labels.get("sensitivity_level")) or clean_text(ctx.project.get("sensitivity_level")) or "内部"
    stacks = stacks_text(ctx)
    scan = masking_lines(ctx)

    extra_rows = [
        ("技术栈（脱敏落点）", stacks),
        ("自动脱敏扫描结果", scan),
    ]

    role = (
        "你是数据合规官与安全前置审查员，负责在项目最前端完成敏感信息盘点与脱敏基线；"
        "依据《个人信息保护法》、等保 2.0 二级（课程模拟）与最小必要原则，只输出安全基线与交接清单，"
        "不替代下游完成需求、设计或实现。"
    )

    tasks = f"""1. **敏感盘点与分级（`SEC-BASE`）**：围绕「{scope}」与实体「{entities}」，按「{users}」逐角色盘点采集、展示、导出、留痕字段，至少覆盖用户身份、联系方式、学号、交易/订单、评价、消息、后台导出与审计记录；逐项给 `SEC-ID`、所属实体、字段、敏感类型（身份标识/联系方式/学号/交易信息/内容数据/凭证/位置）、业务用途、最小必要判断（必采/可裁剪/禁止采集）、处理方式（明文/掩码/哈希/加密/不落库/不写日志）、可见角色与数据分级（公开/内部/敏感/高敏）。结合第 2 节自动脱敏扫描结果、敏感级别「{sensitivity}」与「{compliance}」判定，不要只写通用字段表。
2. **脱敏与展示规则（`MASK-MAP`）**：逐字段定义页面展示、接口返回、日志、测试夹具、提示词、导出/截图/答辩中的形态；给出具体掩码样例（手机号 `138****8000`、邮箱 `li***@example.edu.cn`、学号 `2023***56`、姓名 `王**`）；说明本人、交易对方、管理员、评阅教师各自可见范围；内部 `user_id` 可关联但禁止用脱敏字段反推；把规则落到本项目技术栈：{stacks}。
3. **安全红线与合规检查（`SAFE-RULES`）**：把「{compliance}」落成逐条可验证的硬红线：身份鉴别、访问控制与越权、安全审计、数据完整性与备份、日志脱敏、导出审批、密钥/凭证管理、演示数据脱敏；每条给 `RULE-ID`、来源（等保 2.0 二级/个保法原则）、硬红线、本项目落点（前端/后端/数据库/部署）、验证方式与证据、违反处置；明确课程项目边界（不采集身份证、银行卡、精确住址等非必要信息；不接真实支付）。
4. **泄漏应急与上报**：定义 P0/P1/P2 分级（如真实手机号/学号进入演示库或截图、密钥入库、越权查看全量用户、日志落明文消息），给发现→止血→上报→排查→修复→复盘→通知的步骤、时限、责任人（`[假设]`：课程负责人/PM/安全审核）与证据留存；说明与 A10/A11/A12 的联动。
5. **交接与追溯**：给 A02 脱敏字段/可见范围/安全基线，给 A10 红线/检查项/应急流程；用 `SEC-xx`、`MASK-xx`、`RULE-xx` 稳定 ID 回指实体、角色与条款；产物标注 `[SEC]`、`[TRACE]`；列 `[假设]` 与待确认项（保留期、导出审批人、日志留存等）。"""

    output = f"""按以下顺序输出中文 Markdown；章节带 ID，便于直接进入《需求规格说明书》安全章节与《测试报告》安全用例：
1. **数据使用边界**：一段总述 + 表（数据分级 | 可见角色 | 可进入载体 | 禁止事项），覆盖「{scope}」全部范围项与「{users}」全部角色。
2. **`SEC-BASE` 敏感信息盘点与分级**：表列 `SEC-ID | 所属实体 | 字段 | 敏感类型 | 业务用途 | 最小必要 | 处理方式 | 可见角色 | 数据分级`；至少覆盖用户身份/联系方式/学号、交易、评价、消息、后台与审计数据。
3. **`MASK-MAP` 脱敏对照与展示规则**：表列 `MASK-ID | 字段 | 脱敏展示样例 | 页面/接口 | 日志 | 测试夹具 | 提示词 | 导出/截图 | 可见角色 | 禁止事项`；样例只用掩码格式，不得出现可还原原文；另给“可入提示词/禁止外带”清单。
4. **`SAFE-RULES` 安全红线与合规检查**：表列 `RULE-ID | 来源 | 硬红线 | 本项目落点（前端/后端/数据库/部署） | 验证方式与证据 | 违反处置`；至少覆盖等保 2.0 二级的身份鉴别/访问控制/安全审计/数据备份，以及个保法最小必要/告知/泄露通知；单列“课程项目适用边界”。
5. **泄漏应急与上报**：分级表（级别 | 触发条件 | 时限 | 上报对象 | 止血动作）+ 处置步骤 + 证据留存 + 与 A10/A11/A12 联动。
6. **假设与待确认**：`[假设]` 列表（保留期、导出审批、日志留存等）+ 建议确认人 + 影响。
7. **交接摘要**：3–5 条结论 + 给 A02 的字段/可见范围/基线清单 + 给 A10 的红线/应急清单 + 待确认项。"""

    concise_tasks = f"""1. 按「{users}」与「{scope}」（实体「{entities}」）盘点：`SEC-BASE`（类型/用途/最小必要/处理/可见角色/分级）、`MASK-MAP`（掩码样例 + 页面/接口/日志/夹具/提示词/导出/截图，落到 {stacks}）、`SAFE-RULES`（等保 2.0 二级 + 个保法硬红线、落点、验证证据、课程边界）、P0/P1/P2 泄漏应急；给 A02/A10 交接。
2. 标 `[SEC][TRACE]`，列 `[假设]` 与待确认；不还原、不输出真实 PII。"""

    concise_output = """按 6 节输出：1) 数据使用边界；2) `SEC-BASE` 表；3) `MASK-MAP` 表（样例/载体/可见角色/禁止事项）；4) `SAFE-RULES` 表（来源/红线/落点/证据/处置）；5) 泄漏应急分级与步骤；6) 交接摘要（A02/A10 + `[假设]`）。"""

    examples = f"""**示例片段（以「{name}」为背景，仅示意表结构与颗粒度；请用第 2 节事实补全，不要照抄行数）**

`SEC-BASE` 节选（`[SEC]`）：
| SEC-ID | 所属实体 | 字段 | 敏感类型 | 业务用途 | 最小必要 | 处理方式 | 可见角色 | 数据分级 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SEC-01 | 用户 | 手机号 | 联系方式 | 登录、交易通知 | 必采 | 加密存储、展示掩码、日志脱敏 | 本人/管理员 | 敏感 |
| SEC-02 | 用户 | 学号 | 身份标识 | 校园身份核验 | 必采 | 哈希/加密存储，仅管理员可见 | 管理员 | 敏感 |
| SEC-03 | 订单 | 交易金额与状态 | 交易信息 | 订单履约与对账 | 必采 | 仅交易双方与管理员可见 | 买家/卖家/管理员 | 内部 |
| SEC-04 | 消息 | 聊天内容 | 内容数据 | 买卖沟通 | 必采 | 仅会话双方可见，不写日志/不进导出 | 会话双方 | 敏感 |

`MASK-MAP` 节选：
| MASK-ID | 字段 | 脱敏展示样例 | 页面/接口 | 日志 | 测试夹具 | 提示词 | 导出/截图 | 可见角色 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MASK-01 | 手机号 | `138****8000` | 掩码 | 禁止 | 只用虚构号 | 仅掩码 | 掩码+审批 | 本人/管理员 |
| MASK-02 | 姓名 | `王**` | 掩码 | 禁止 | 虚构名 | 仅掩码 | 掩码 | 本人/管理员 |

`SAFE-RULES` 与应急节选：
- `[SEC]` RULE-03（等保 2.0 二级·安全审计）：登录、订单状态变更、后台导出写审计日志（操作者、时间、对象、traceId），不得记录明文手机号或消息内容；验证：抽查审计表与日志样例。
- `[SEC]` RULE-05（个保法·最小必要）：只采集手机号与学号用于登录与校园身份核验，不采集身份证、银行卡、精确住址；验证：对照 `SEC-BASE` 与表单字段。
- 应急 P0：发现真实手机号/学号进入演示库或答辩截图 → 立即撤下并替换为掩码数据，2 小时内上报课程负责人（`[假设]`），保留截图与处置记录，24 小时内完成同类数据排查。"""

    extended = [
        "逐角色复核可见性：买家、卖家、学院管理员、课程评阅教师 × 商品/订单/消息/评价/后台导出，列“应可见/应脱敏/应拒绝”三列，确认无越权。",
        "逐技术落点复核：Vue 3 组件与 Pinia 不落明文、不写 console/URL；FastAPI 请求日志/异常栈/审计日志过滤敏感字段；PostgreSQL 敏感列加密或哈希、备份文件加密；Docker Compose 与环境变量不含真实密钥。",
        "检查“可还原性”：掩码后的手机号/学号能否通过订单号 + 昵称 + 时间等组合反推；若可反推，收紧展示规则（隐藏部分订单号、限制搜索）。",
        "检查业务必要性与替代方案：评阅教师是否必须看到真实手机号（建议只看脱敏数据或汇总指标）；管理员导出能否用脱敏报表替代。",
        "检查密钥与演示数据：演示账号、通知渠道均用模拟；配置只放占位值；密钥泄漏应急含轮换、失效与审计。",
        "检查与下游一致性：A02 的 REQ/UC 是否引用 SEC/MASK ID；A04 图纸与 A05 DDL 是否遵循可见角色与字段分级；A10 检查项是否覆盖本清单。",
    ]

    rubric_notes = {
        "SE-MAINT": "日志/导出/备份/密钥的脱敏与留存规则可运行维护，能被 A09/A10 直接引用。",
        "PM-RISK": "把 PII 泄漏、越权、脱敏失效列入风险与应急，给触发条件、责任人与时限。",
        "SEC": "等保 2.0 二级与个保法硬红线逐条落到本项目字段/角色/载体，不出现真实 PII 或可还原原文。",
        "TRACE": "用 SEC/MASK/RULE 稳定 ID 回指实体、角色与条款，交接给 A02/A10。",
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
        "acceptance": [
            "`SEC-BASE` 至少覆盖用户身份、联系方式、学号、交易/订单、评价、消息、后台与审计 8 类数据，每条含敏感类型、用途、最小必要、处理方式、可见角色与分级。",
            "`MASK-MAP` 给出页面/接口/日志/夹具/提示词/导出/截图全部载体规则与掩码样例，样例只用 `138****8000`、`li***@example.edu.cn`、`2023***56`、`王**` 等格式，不出现可还原原文。",
            "`SAFE-RULES` 引用等保 2.0 二级控制项与个保法原则/条款，逐条给出前端/后端/数据库/部署落点与验证证据，并写清课程项目适用边界。",
            "泄漏应急含 P0/P1/P2 分级、触发条件、时限、上报对象、止血与复盘步骤，且与 A10/A11/A12 联动。",
            "交接给 A02 的字段/可见范围清单、给 A10 的红线/应急清单与 `[假设]`/待确认项齐全，结论绑定本项目实体/角色/范围。",
            "产物以 `[SEC]`、`[TRACE]` 标注并在文末附交接摘要；无通用模板套话、无未替换占位符。",
        ],
        "constraints": [
            "只基于第 2 节已脱敏上下文与自动扫描结果盘点；不得还原、猜测或向用户索取被遮蔽原文；缺失信息用 `[假设]` 并给确认人。",
            f"脱敏规则必须同时落到本项目技术栈（{stacks}）与页面/接口/日志/夹具/提示词/导出/截图，并说明可见角色；只写“注意脱敏”不算完成。",
            "合规要求必须引用等保 2.0 二级控制项与《个人信息保护法》原则/条款，禁止只写“遵守法律法规”。",
            "课程项目按“校内演示 + 评阅教师查看 + 不接真实支付/不采集非必要身份信息”的边界设计；需要个人信息时一律用虚构或掩码数据。",
            "输出可直接粘贴进课程文档与下游提示词，表列齐全；结论必须绑定本项目实体、角色与字段。",
        ],
        "forbidden": [
            "不得输出、索要或暗示任何真实手机号、学号、姓名、邮箱、身份证号、密钥/令牌，也不得写入 `raw_notes` 原文或脱敏前内容。",
            "不得把手机号、学号、消息内容、评价内容等敏感字段明文写入日志、URL、测试夹具、导出文件或提示词示例。",
            "不得用“建议加强安全”“注意保护隐私”等空话替代可执行红线、责任人与应急步骤。",
        ],
    }
    return compose(ctx, spec)[0]


# ---------------------------------------------------------------------------
# A02 需求立项 Agent
# ---------------------------------------------------------------------------


def build_requirements(ctx: BuildContext) -> str:
    name = project_name(ctx)
    scope_items = project_scope(ctx)
    scope = phrase(scope_items, "项目核心范围（未填写，按项目名称与背景推导并标 `[假设]`）")
    entities = phrase(project_entities(ctx), "用户、业务记录（未填写，按项目名称与背景推导并标 `[假设]`）")
    users = phrase(project_users(ctx), "目标用户（未填写，按项目名称与背景推导并标 `[假设]`）")
    compliance = clean_text(ctx.project.get("compliance")) or "等保 2.0 二级（课程模拟）与《个人信息保护法》最小必要原则"
    stacks = stacks_text(ctx)
    team, planned, elapsed, pct = team_text(ctx)
    spi, cpi = spi_cpi_plain(ctx)
    extra = clean_text(ctx.project.get("extra_requirements"))
    extra_note = f"；额外要求「{extra}」必须落到 REQ/验收标准" if extra else ""
    scope_short = phrase(scope_items[:3], "核心功能")

    role = (
        "你是需求分析师兼产品负责人（课程项目立项人），依据 SWEBOK 需求工程、PMBOK 范围与干系人管理、"
        "用户故事与验收标准，把项目想法收敛为可验收、可追溯的需求基线与范围边界；只输出需求、用例、范围、"
        "风险与验收口径，不替下游做设计或实现。"
    )

    tasks = f"""1. **干系人与角色（`STK`）**：为「{users}」与团队、评阅/指导教师（`[假设]`）出 5–6 条：类型（使用者/项目）、关注点、影响力、参与策略、沟通节奏、验收职责；标明谁有验收/签字权（`[假设]`）。
2. **功能需求（`REQ`）**：把「{scope}」拆 18–24 条 `REQ-xx`，每条含模块、角色、可测描述、优先级（P0/P1/P2+MoSCoW）、验收标准（正常+异常，Given/When/Then）、依赖、来源。P0 覆盖：登录与角色权限、商品发布/编辑/下架、搜索筛选与详情、下单交易与订单状态（在售→锁定→已售出/取消，单件二手）、站内消息、评价信用、后台管理（用户/商品/订单/评价/导出）；接口字段一致、关键操作幂等/可回滚落到 REQ 与验收标准{extra_note}。
3. **量化 NFR**：8–12 条 `NFR-xx`：性能（列表/搜索 P95 ≤ 2 s、下单 ≤ 3 s，`[假设]` 4 核 8G）、可用性（答辩核心流程成功率 100%、RPO ≤ 24 h、RTO ≤ 2 h `[假设]`）、安全（密码哈希、鉴权/越权、脱敏、审计、等保 2.0 二级）、可维护（模块化、接口文档、核心路径自动化覆盖 ≥ 70% `[假设]`）、兼容（Chrome/Edge 最新两版、1440/390 宽）、数据规模（200 商品/50 用户/100 订单 `[假设]`）；每项给指标、目标值、测量方法、验证阶段。
4. **用例（`UC`）**：8–10 个 `UC-xx`，覆盖全部使用者与 P0；含角色、前置、主成功流（编号）、异常流（≥1：未登录/越权、商品已锁/重复下单、重复评价、消息失败、无权限导出）、后置、关联 REQ；下单与后台导出各 2 条异常。
5. **范围与不做清单**：做（P0/P1）/不做/延期（P2）三栏，按 {team} 人 {planned} 周、当前第 {elapsed} 周（{pct}%）裁剪；不做：真实支付/资金清算、真实物流、第三方登录、AI 推荐/审核、多校区/多语言、实时推送、原生 App（`[假设]`）；超范围走 A12 变更。
6. **风险与假设（`RISK`）**：7–9 条（范围蔓延、需求歧义、前后端字段不一致、EVM 偏差 {spi}/{cpi}、测试数据脱敏、依赖上游、评阅标准误解、成员缺席 `[假设]`），含概率/影响/应对/触发/责任人；另列假设与待确认（问题/影响/假设值/确认人/截止周）。
7. **验收口径（`ACC`）**：交付物、方式（评审+演示+测试证据+追溯矩阵）、通过条件（P0 可演示且有证据、P1 可延后、无真实 PII、EVM 与基线一致、字段与 A05/A07 对齐）、验收角色（评阅教师/管理员 `[假设]`）、评分证据映射。
8. **追溯与交接**：ID 规则 `STK/REQ/NFR/UC/RISK/ACC`；REQ 回指 STK/合规/额外要求，UC 回指 REQ，ACC 回指 P0；标 `[SE-REQ][PM-SCOPE][PM-STAKEHOLDER][PM-COMMS][TRACE]`；给 A03–A12 交接摘要。"""

    output = f"""按 8 节输出；表头用稳定 ID，标评分点/门禁，可直接进需求说明书、用例文档与答辩材料：
1. **`STK` 干系人登记册**：`STK-ID | 角色 | 类型（使用者/项目） | 关注点 | 影响力 | 参与策略 | 沟通节奏 | 验收职责`。
2. **`REQ` 与 NFR**：REQ 表 `REQ-ID | 模块 | 角色 | 需求描述 | 优先级 | 验收标准（正常/异常） | 依赖 | 来源`；NFR 表 `NFR-ID | 类别 | 指标 | 目标值 | 测量方法 | 验证阶段`。
3. **`UC` 用例清单**：`UC-ID | 角色 | 用例名 | 前置 | 主成功流 | 异常流 | 后置 | 关联 REQ`；主成功与异常用编号步骤，不合并成段。
4. **范围与不做清单**：做（P0/P1）/不做/延期（P2）+ 超范围变更触发 + 按 {team} 人 {planned} 周、第 {elapsed} 周（{pct}%）的裁剪说明。
5. **`RISK` 与假设**：`RISK-ID | 描述 | 概率 | 影响 | 应对 | 触发 | 责任人`；假设表 `问题 | 假设值 | 确认人 | 截止周`。
6. **`ACC` 验收口径**：交付物、验收方式、通过条件、验收角色、评分证据（评分点→章节/表）。
7. **追溯矩阵**：`STK→REQ→UC→ACC→门禁` 与 `[SE-REQ][PM-SCOPE][PM-STAKEHOLDER][PM-COMMS][TRACE]` 落点。
8. **交接摘要**：给 A03–A12 的输入（范围基线/REQ/UC/STK/ACC/RISK ID 清单）+ 待确认假设。"""

    concise_tasks = f"""1. 为「{users}」与团队/评阅方建 `STK`；按「{scope}」拆 `REQ`（P0/P1/P2、可测验收标准、来源）与量化 NFR；给 `UC` 主成功+异常、范围/不做清单、`RISK`/假设、`ACC`；按 {team} 人 {planned} 周（已第 {elapsed} 周/{pct}%）裁剪，P0 锁答辩必演路径。
2. 标 `[SE-REQ][PM-SCOPE][PM-STAKEHOLDER][PM-COMMS][TRACE]`，ID 回指并交接 A03–A12。"""

    concise_output = """输出 8 节：`STK` 表；`REQ`+NFR 表；`UC` 表（主成功+异常）；范围与不做；`RISK`/假设；`ACC`；追溯矩阵；交接摘要（A03–A12）。"""

    examples = f"""**示例片段（以「{name}」为背景，仅示意表结构与颗粒度；请补全其余行，数值与假设按第 2 节校准）**

`STK` 节选：
| STK-ID | 角色 | 类型 | 关注点 | 影响力 | 参与策略 | 沟通节奏 |
| --- | --- | --- | --- | --- | --- | --- |
| STK-01 | 在校学生（买家/卖家） | 使用者 | 商品真实、下单顺畅、隐私不外泄 | 高 | 参与试用与验收演示，确认关键需求 | 每周站会代表 + 验收评审 |
| STK-02 | 学院管理员 | 使用者/治理 | 商品合规、越权与导出可控 | 高 | 后台需求评审与权限确认 | 里程碑评审 |
| STK-03 | 课程评阅教师 | 验收方 | 文档完整、EVM 与图纸可追溯 | 高 | 阶段评审与答辩 | 里程碑评审 + 答辩 |

`REQ` 与 `NFR` 节选：
| REQ-ID | 模块 | 角色 | 需求描述 | 优先级 | 验收标准 | 来源 |
| --- | --- | --- | --- | --- | --- | --- |
| REQ-07 | 下单交易 | 买家 | 买家对在售商品发起下单，系统锁定商品并生成待确认订单 | P0 | Given 商品在售且买家已登录，When 提交下单，Then 商品为“已锁定”、订单为“待确认”，并发下单仅 1 人成功；重复提交返回 409/原订单 | STK-01 / A01 脱敏基线 |
| NFR-01 | 性能 | 商品搜索 P95 | ≤ 2 s | 20 并发压测脚本 + 浏览器计时（`[假设]` 4 核 8G） | 测试阶段 |
| NFR-05 | 安全 | 越权访问 | 0 例成功 | 用买家 token 访问他人订单/后台接口，须返回 403 | 测试阶段 |

`UC-03` 下单交易（节选）：
- 前置：买家已登录；商品为在售；卖家未下架。
- 主成功：1) 买家在商品详情点击“立即下单”；2) 前端校验登录并提交 `product_id` + 幂等键；3) 后端校验商品状态并原子锁定（`UPDATE ... WHERE status='on_sale'`）；4) 创建“待确认”订单并写脱敏审计日志；5) 返回订单号与面交提示；6) 买卖双方收到站内消息。
- 异常：E1 商品已被锁定/售出 → 409 + “手慢了”提示，不生成订单；E2 同一幂等键重复提交 → 返回原订单；E3 未登录/越权 → 401/403。
- 后置：商品 `locked`、订单 `pending`、审计与消息落库；关联 REQ-07、REQ-10。

不做清单与 `ACC` 节选：
- 不做：真实支付/资金清算、真实物流、第三方登录、AI 推荐/审核、原生 App（`[假设]`）。
- `ACC`：P0 全部可演示且每条有测试证据；P1 可延后；演示数据不含真实 PII（引用 `SEC/MASK` ID）；评阅教师按验收清单签字（`[假设]`）。"""

    extended = [
        "逐条 P0 做“可测性”复核：验收标准能否直接写成测试用例或演示步骤；不可测的改为指标或删掉。",
        "按角色走查 UC：买家、卖家、管理员、评阅教师各至少 1 个用例；越权与异常覆盖商品已锁、重复下单、重复评价、无权限导出、消息失败。",
        "范围裁剪复核：4 人 12 周、当前第 8 周/55%，若 P0 仍超出剩余 4 周，继续按 MoSCoW 砍 P1/P2 并写进不做清单与变更触发。",
        "接口字段一致性：把 REQ/UC 中出现的字段（商品标题、价格、状态、订单号、评价、消息）与 A05 数据字典、A07 接口字段对照，不一致列待确认。",
        "与 A01 脱敏基线对齐：涉及手机号/学号/姓名/消息内容的 REQ/UC 是否引用 `SEC/MASK` 规则；示例与测试数据只用虚构或掩码值。",
        "评分证据复核：每条 STK/REQ/UC/RISK/ACC 是否能定位到需求说明书/答辩材料章节；核对 EVM 数字与 A03 一致（当前 SPI/CPI 见第 2 节与 A03）。",
    ]

    rubric_notes = {
        "SE-REQ": "REQ/NFR/UC 可测可验收，带验收标准与来源，P0 锁答辩必演路径。",
        "PM-SCOPE": "范围基线、不做清单与 4 人 12 周裁剪依据；超范围走 A12。",
        "PM-STAKEHOLDER": "STK 区分使用者/项目干系人，明确验收签字角色与参与策略。",
        "PM-COMMS": "沟通节奏与升级路径对齐 STK，交接 A03–A12。",
        "TRACE": "STK→REQ→UC→ACC 全链 ID 回指，标评分点与门禁。",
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
        "concise_acceptance": [
            f"`STK` 覆盖「{users}」与团队/评阅方；`REQ` 覆盖「{scope}」并含优先级、正常+异常验收标准、来源；NFR 量化到目标值与测量方法。",
            f"`UC` 覆盖全部使用者与 P0，含主成功+≥1 异常（下单/导出各 2 条）；范围按 {team} 人 {planned} 周、已第 {elapsed} 周裁剪并给不做清单。",
            "`RISK`/假设、`ACC`、追溯矩阵齐全；`STK→REQ→UC→ACC` 可核对，标评分点与 `[TRACE]`。",
            "交接 A03–A12 并列出 `[假设]` 与待确认；无占位符、无真实 PII、不替下游写 WBS/EVM/DDL/接口。",
        ],
        "acceptance": [
            "`STK` 覆盖全部使用者角色与团队/评阅方，每条含关注点、影响力、参与策略、沟通节奏与验收职责。",
            "`REQ` 覆盖全部范围项与 3 类核心角色，每条含优先级、可测验收标准（正常+异常）、依赖与来源；NFR 量化到目标值与测量方法。",
            "`UC` 覆盖全部 P0 与使用者角色，每个含主成功流与至少 1 条异常流；下单交易与后台导出各含 2 条异常。",
            "范围给做/不做/延期三栏与超范围变更触发，裁剪与团队人数、课程周次、完成度一致；`RISK` 覆盖范围/需求/接口/EVM/数据/依赖/评阅/人员并有假设与待确认。",
            "`ACC` 给出交付物、验收方式、通过条件与验收角色；`STK→REQ→NFR→UC→ACC` 追溯链可核对，标 `[SE-REQ][PM-SCOPE][PM-STAKEHOLDER][PM-COMMS][TRACE]`，交接 A03–A12。",
        ],
        "constraints": [
            f"P0 必须在 {team} 人 {planned} 周（当前第 {elapsed} 周、完成 {pct}%）内交付：先保答辩必演路径，P1/P2 给延期条件，超范围走 A12，不得把“想做”写成 P0。",
            "每条 REQ 给可测验收标准（正常+异常），每条 NFR 给量化目标值与测量方法；禁止“响应快/安全可靠/体验好”等不可测表述。",
            f"引用 A01 敏感字段清单、脱敏规则与可见角色；REQ/UC 不得出现真实手机号、学号、姓名、邮箱，示例只用掩码/虚构值；锁定技术栈（{stacks}）与接口字段一致。",
            "不替 A03–A12 输出 WBS/EVM、ER/DDL、接口契约或测试实现，只给交接摘要与约束；产物表格可复制、ID 稳定、评分点可检索。",
        ],
        "forbidden": [
            "不得把“可选/视情况/后续再说”当需求；不得把 P0 扩到剩余周期无法交付；不得省略不做清单或验收口径。",
            "不得臆造真实用户、真实交易/评价数据、真实合规结论或未提供的评分标准；不得输出真实 PII。",
            "不得替下游写 WBS/EVM、ER/DDL、API 契约或测试代码；不得改写 A01 的脱敏结论。",
        ],
    }
    return compose(ctx, spec)[0]


# ---------------------------------------------------------------------------
# A03 挣值分析 Agent
# ---------------------------------------------------------------------------


def build_evm(ctx: BuildContext) -> str:
    name = project_name(ctx)
    scope_items = project_scope(ctx)
    scope = phrase(scope_items, "项目核心范围（未填写，按项目名称与背景推导并标 `[假设]`）")
    entities = phrase(project_entities(ctx), "用户、业务记录（未填写，按项目名称与背景推导并标 `[假设]`）")
    users = phrase(project_users(ctx), "目标用户（未填写，按项目名称与背景推导并标 `[假设]`）")
    team, planned, elapsed, pct = team_text(ctx)
    remaining = _remaining_weeks(ctx)
    scope_short = phrase(scope_items[:2], "核心功能")
    evm = ctx.evm or {}
    valid = bool(evm.get("valid"))
    bac_text = format_money(float(evm["bac"])) if valid else "—"
    status = clean_text(evm.get("status_label")) or "数据不足"
    health = clean_text(evm.get("health_label")) or "数据待完善"
    spi = f"{evm['spi']:.3f}" if valid else "—"
    cpi = f"{evm['cpi']:.3f}" if valid else "—"
    formula_full = evm_formula_full(ctx)
    formula_compact = evm_formula_compact(ctx)
    actions_full = evm_actions_full(ctx)
    actions_compact = evm_actions_compact(ctx)
    extra = clean_text(ctx.project.get("extra_requirements"))
    extra_note = f"；额外要求「{extra}」纳入进度/质量与验收" if extra else ""
    invalid_note = (
        "当前 EVM 输入不完整（见第 2 节警告）：禁止编造 BAC/PV/EV/AC 或比率；先输出数据缺口、补数清单与 `[假设]`，"
        "再给“补数后的分析模板”，并说明补数前不得给出 SPI/CPI 结论。"
        if not valid
        else ""
    )

    role = (
        "你是项目经理（PMP/PMBOK 实践者），依据 PMBOK 十大知识领域、挣值管理与关键路径法，负责整合、范围、"
        "进度、成本、质量、资源、沟通、风险、采购与干系人管理，输出计划、EVM 解读与纠偏；"
        "不改 EVM 基线数字，也不替下游做设计或实现。"
    )

    tasks = f"""1. **EVM 基线与偏差（`EVM-BASE`）**：原样引用第 2 节数字并逐项展示公式：{formula_full} 判定状态（{status}，健康度 {health}），解释 SPI/CPI/EAC/VAC/TCPI 对「{name}」剩余 {remaining} 周与答辩的影响。{invalid_note}
2. **WBS 与工作包（`WBS`）**：3 级 WBS（阶段→工作包→任务），覆盖「{scope}」模块 + 需求/设计/测试/部署/文档/答辩；每包给 `WP-xx`、负责人（{team} 人：PM/后端/前端/测试文档 `[假设]`）、工期、依赖、交付物、验收标准、对应 REQ/模块；标已完成（W1–W{elapsed}）/剩余（W{elapsed}–W{planned}）。
3. **里程碑、甘特与关键路径（`SCHED`）**：M1–M7（周次/里程碑/交付物/验收标准/负责人）+ Mermaid gantt（`dateFormat YYYY-MM-DD`，W1 起始日 `[假设]`，`done/active/crit` 标状态/关键任务）或“周次×任务”表；关键路径（需求→ER/接口→{scope_short}→联调→测试→验收）与缓冲；按第 {elapsed} 周/剩余 {remaining} 周重排。
4. **风险登记册（`RISK-REG`）**：8–10 条 `RISK-xx`：范围蔓延、进度滞后（SPI {spi}）、成本超支（CPI {cpi}）、EVM 口径失真、前后端字段不一致、数据脱敏、迁移回滚、答辩演示、成员缺席；给概率/影响/等级/触发/应对/责任人/残余风险。
5. **RACI 与资源（`RACI`）**：角色（项目经理/后端/前端/测试文档/评阅教师 `[假设]`）× 活动（需求/设计/开发/测试/EVM 复核/变更/部署答辩）给 R/A/C/I、投入比例与边界；每活动唯一 A。
6. **沟通计划（`COMM-PLAN`）**：周站会 15 min、周五 EVM 复盘 30 min、里程碑评审；文档同步（Git/任务板/周报）；升级：SPI/CPI < 0.90、里程碑延期 > 3 天 → 24 h 内升级（`[假设]`）；干系人矩阵与沟通模板。
7. **采购/外部资源（`PROC-PLAN`）**：工具/平台/云资源/外部服务（Git、Mermaid/Draw.io、Docker Compose、课程服务器、短信/对象存储等）给用途、获取方式、成本边界、许可/合规、退出替代；总预算 {bac_text} 现金支出上限 `[假设]`；不启用真实支付/短信。
8. **变更控制与纠偏（`CHG-CTRL`）**：变更单 `CHG-xx`（提出人/来源/内容/理由/影响/审批/回滚/基线更新）；基线项（范围/WBS/进度/成本/EVM/ER/接口）与重生成顺序（A02→A03→A04→A05→A06/A07→A08→A09→A10/A11→A12）；纠偏落到负责人/截止周/验收指标，覆盖：{actions_full}；给 A12 触发与 A11 同步。
9. **追溯与交接**：标 PM 评分点（整合/范围/进度/成本/质量/资源/沟通/风险/采购/干系人）与 `[TRACE]`；交 A04（WBS/里程碑/模块边界）、A10、A11、A12 与 `[假设]`。"""

    output = """按 9 节输出；EVM 数字与第 2 节逐位一致（金额 2 位小数，SPI/CPI/TCPI 3 位），表头用稳定 ID：
1. **`EVM-BASE`**：公式表 `指标|公式|代入|结果|解读`（PV/EV/AC/SV/CV/SPI/CPI/EAC/ETC/VAC/TCPI）；健康度、3–4 条偏差结论、口径与输入确认；不可用时交数据缺口与补数清单。
2. **`WBS`**：3 级表 `WBS-ID|层级|工作包/任务|负责人|工期(周)|依赖|交付物|验收标准|对应 REQ/模块`；标已完成/剩余周。
3. **`SCHED`**：M1–M7 表 + Mermaid gantt 或周次表 + 关键路径与缓冲 + 剩余周重排。
4. **`RISK-REG`**：`RISK-ID|风险|概率|影响|等级|触发条件|应对|责任人|残余风险`，8–10 条。
5. **`RACI`**：RACI 表 + 投入比例 + 唯一 A 说明。
6. **`COMM-PLAN`**：会议/文档/升级/干系人表 + 沟通模板。
7. **`PROC-PLAN`**：`项目|用途|获取方式|成本边界|许可/合规|退出/替代` + 现金支出边界。
8. **`CHG-CTRL`**：变更单模板、审批/影响、基线项与重生成顺序、回滚口径；纠偏表 `ACTION-ID|针对指标|动作|负责人|截止周|验收指标` 覆盖第 4 节。
9. **交接摘要**：给 A04/A10/A11/A12 + `[假设]`/待确认。"""

    concise_tasks = f"""1. 按第 2 节 EVM 数字展示公式并判定：{formula_compact}；状态 {status}。纠偏动作：{actions_compact}。
2. 按「{scope}」出 3 级 WBS（工作包/负责人/交付物/依赖）、里程碑+甘特+关键路径（{planned} 周、已第 {elapsed} 周，剩余 {remaining} 周重排）、`RISK-REG`、`RACI`、`COMM-PLAN`、`PROC-PLAN`、`CHG-CTRL`（变更单+回滚）；给 A04/A10/A11/A12 交接，标 PM 评分点与 `[TRACE]`。"""

    concise_output = """输出 9 节：1) `EVM-BASE`（公式表+解读）；2) `WBS` 表；3) `SCHED`（里程碑+甘特+关键路径）；4) `RISK-REG`；5) `RACI`；6) `COMM-PLAN`；7) `PROC-PLAN`；8) `CHG-CTRL`（变更单+纠偏动作表）；9) 交接摘要与 `[假设]`。"""

    examples = _evm_example(ctx)

    extended = [
        "公式复核：逐项用 EVM 输入重算 PV/EV/AC/SV/CV/SPI/CPI/EAC/ETC/VAC/TCPI，确认与第 2 节一致；不一致时以第 2 节为唯一基线并标注“以系统基线为准”。",
        "纠偏可执行性：每条纠偏动作有负责人、截止周、验收指标与复核方式；不得只写“加强管理/提高效率”。",
        "WBS 覆盖：是否覆盖全部范围项 + 需求/设计/测试/部署/文档/答辩；每个工作包有交付物与验收标准；是否存在“无主”工作包。",
        f"关键路径与剩余周：当前第 {elapsed} 周、剩余 {remaining} 周，检查关键路径能否在剩余周期完成；不能则给范围裁剪或延期变更单，并留 ≥ 1 周缓冲（`[假设]`）。",
        f"RACI 检查：每项活动唯一 A；PM/后端/前端/测试文档投入合计与 {team} 人团队一致；评阅教师只做 C/I，不承担执行 R。",
        f"风险-纠偏联动：SPI/CPI 风险（当前 {status}）是否有触发条件、应对动作、责任人与残余风险；与 A12 变更单、A11 文档基线同步。",
        "预算与外部资源：不虚构云资源费用；未提供费用标 `[假设]`；现金支出不超过总预算，且不启用真实支付/短信。",
    ]

    rubric_notes = {
        "PM-INTEGRATION": "以 EVM 基线与变更控制整合范围/进度/成本，含基线同步。",
        "PM-SCOPE": "WBS 覆盖全部范围项与不做清单，含交付物/验收标准。",
        "PM-SCHEDULE": "里程碑+甘特+关键路径，按当前周次与剩余周重排。",
        "PM-COST": "原样引用 EVM 数字与公式，解读 EAC/VAC/TCPI 并给成本纠偏。",
        "PM-QUALITY": "工作包/里程碑带验收标准与证据，质量门禁可查。",
        "PM-RESOURCE": "RACI 每项唯一 A，投入与团队人数匹配。",
        "PM-COMMS": "会议节奏、文档同步与 SPI/CPI 升级路径。",
        "PM-RISK": "风险登记册覆盖进度/成本/范围/数据/答辩，含触发与责任人。",
        "PM-PROCUREMENT": "外部资源成本边界与退出方案，不虚构费用。",
        "PM-STAKEHOLDER": "干系人参与/验收与升级路径。",
        "TRACE": "稳定 ID 回指 REQ，交接 A04/A10/A11/A12。",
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
            "原样引用第 2 节 EVM 数字并逐项展示公式；BAC/PV/EV/AC/SV/CV/SPI/CPI/EAC/ETC/VAC/TCPI 全部出现且与基线一致，不改数。",
            f"`WBS` 覆盖「{scope}」+需求/设计/测试/部署/文档/答辩；每包含负责人/工期/依赖/交付物/验收标准并标已完成/剩余周。",
            f"`SCHED` 含 M1–M7、甘特或周次表、关键路径与缓冲，按第 {elapsed} 周/剩余 {remaining} 周重排；`RISK-REG` 8–10 条含触发/应对/责任人/残余风险。",
            f"`RACI` 每项唯一 A 且投入与 {team} 人匹配；`COMM-PLAN` 有节奏/同步/升级；`PROC-PLAN` 有成本边界与退出；`CHG-CTRL` 含变更单、基线项、重生成顺序、回滚与纠偏表（覆盖第 4 节）。",
            "标 PM 评分点与 `[TRACE]`，交接 A04/A10/A11/A12，`[假设]` 与待确认齐全；无占位符/真实 PII。",
        ],
        "constraints": [
            "EVM 数字以第 2 节为唯一基线：原样引用并展示公式代入，不得改数、重算或改写；发现矛盾列矛盾点并保留原值。",
            f"计划适配 {team} 人/{planned} 周/第 {elapsed} 周（{pct}%）：剩余 {remaining} 周可交付，纠偏落到负责人/截止周/验收指标。",
            f"WBS 覆盖「{scope}」+全生命周期；不虚构外部费用/合同/供应商/成员，未提供信息标 `[假设]` 并给确认人；不引入真实支付/短信/付费服务。",
            "只做项目管理与 EVM 分析，不替 A04–A11 写图纸/DDL/接口/测试实现；把基线、范围边界与纠偏作为交接约束。",
        ],
        "forbidden": [
            "不得修改、重算或改写 EVM 数字（含 PV/EV/AC/SV/CV/SPI/CPI/EAC/ETC/VAC/TCPI）；不得按工时/投入充抵 EV。",
            "不得伪造已完成工作、测试证据、会议记录或审批；不得只写“加强沟通/提高效率/控制成本”等空话，不得漏 SPI/CPI 纠偏与责任人。",
            "不得无授权追加预算或延后里程碑；超基线须走 A12 变更单并说明回滚/重生成。",
        ],
    }
    return compose(ctx, spec)[0]


def _evm_example(ctx: BuildContext) -> str:
    """详尽档示例：主/第二项目用真实 EVM 数字；EVM 不可用时用虚拟数字并明确标注。"""
    evm = ctx.evm or {}
    if evm.get("valid"):
        inp = evm.get("inputs") or {}
        bac = float(evm["bac"])
        ev = float(evm["ev"])
        ac = float(evm["ac"])
        planned = float(inp.get("planned_weeks") or 0)
        elapsed = float(inp.get("elapsed_weeks") or 0)
        pct = float(inp.get("percent_complete") or 0)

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
            ("TCPI", "(BAC − EV)/(BAC − AC)", f"({_g(bac)} − {_g(ev)})/({_g(bac)} − {_g(ac)})", f"{evm['tcpi']:.3f}"),
        ]
        table = "\n".join(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} |" for r in rows)
        return f"""**示例（使用本项目第 2 节真实 EVM 数字；仅示意表结构与纠偏粒度，禁止改数）**

| 指标 | 公式 | 代入 | 结果 |
| --- | --- | --- | --- |
{table}

纠偏与工作包节选：
| ACTION-ID | 针对指标 | 动作 | 负责人 | 截止周 | 验收指标 |
| --- | --- | --- | --- | --- | --- |
| ACT-01 | SPI/CPI | 冻结后台报表/个性化等非核心功能，资源压回主流程与答辩必演路径 | 项目经理 | W9 | 范围冻结清单签字；P0 覆盖率 100% |
| ACT-02 | SPI | 剩余工作拆到 1 周粒度，识别可并行项，用“够用即可”替代完美方案 | 项目经理 + 后端 | W9 | 周计划完成率 ≥ 90% |

| WBS-ID | 工作包 | 负责人 | 工期 | 交付物 | 验收标准 |
| --- | --- | --- | --- | --- | --- |
| WP-3.2 | 下单交易（锁定商品、订单状态、幂等） | 后端 | 2 周 | 订单接口 + 事务 + 测试 | 并发下单仅 1 单成功；重复提交返回原订单 |"""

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
