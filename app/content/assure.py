# -*- coding: utf-8 -*-
"""A10–A11 提示词 Builder（阶段 3：守——安全质量、文档对齐）。

只负责组装 spec 并交给 common.compose 渲染；项目事实、资源映射与栈提示复用
build.py 的纯函数，保证 8 个 Builder 口径一致。
"""

from __future__ import annotations

from .build import (
    clean_text,
    extra_note,
    phrase,
    project_entities,
    project_name,
    project_scope,
    project_users,
    res_info,
    stack_name,
    team_text,
)
from .common import BuildContext, compose, masking_summary

# ---------------------------------------------------------------------------
# 共享小工具
# ---------------------------------------------------------------------------


def _evm(ctx: BuildContext) -> dict:
    evm = ctx.evm or {}
    return evm if evm.get("valid") else {}


def _evm_short(ctx: BuildContext) -> str:
    """A11 一致性检查用的一行 EVM 数字（BAC/SPI/CPI/EAC/VAC）；无数据时不编造。"""
    evm = _evm(ctx)
    if not evm:
        return "以 A03 为准（EVM 数据待完善，不得编造数字）"
    return (
        f"BAC ¥{evm['bac']:,.2f}、SPI {evm['spi']:.3f}、CPI {evm['cpi']:.3f}、"
        f"EAC ≈ ¥{evm['eac']:,.2f}、VAC = ¥{evm['vac']:,.2f}"
    )


def _evm_full(ctx: BuildContext) -> str:
    evm = _evm(ctx)
    if not evm:
        return "EVM 数据待完善（不得编造 BAC/SPI/CPI/EAC 等数字）"
    return (
        f"BAC ¥{evm['bac']:,.2f}、PV ¥{evm['pv']:,.2f}、EV ¥{evm['ev']:,.2f}、AC ¥{evm['ac']:,.2f}、"
        f"SV ¥{evm['sv']:,.2f}、CV ¥{evm['cv']:,.2f}、SPI {evm['spi']:.3f}、CPI {evm['cpi']:.3f}、"
        f"EAC ≈ ¥{evm['eac']:,.2f}、ETC ≈ ¥{evm['etc']:,.2f}、VAC = ¥{evm['vac']:,.2f}、"
        f"TCPI {evm['tcpi']:.3f}（{evm['status_label']}）"
    )


# ---------------------------------------------------------------------------
# A10 安全质量 Agent
# ---------------------------------------------------------------------------


def build_security(ctx: BuildContext) -> str:
    name = project_name(ctx)
    users = phrase(project_users(ctx), "各类用户")
    entities = phrase(project_entities(ctx), "核心业务实体")
    scope = phrase(project_scope(ctx), "核心业务流程")
    fe = stack_name(ctx, "frontend_stack")
    be = stack_name(ctx, "backend_stack")
    db = stack_name(ctx, "database")
    team, planned, elapsed, pct = team_text(ctx)
    r = res_info(ctx)
    p_cn, p_slug, s_slug, s_cn, t_cn = r["p_cn"], r["p_slug"], r["s_slug"], r["s_cn"], r["t_cn"]
    sec_action, sec_error, create_path = r["sec_action"], r["sec_error"], r["create_path"]
    sensitivity = clean_text(ctx.project.get("sensitivity_level")) or "内部（仅模拟数据）"
    compliance = clean_text(ctx.project.get("compliance")) or "等保 2.0 二级（课程模拟）"
    masking = masking_summary(ctx)
    extra = extra_note(ctx)

    role = (
        f"你是安全与质量保障 Agent（A10），把「{name}」的资产/信任边界、STRIDE、OWASP/ASVS/等保控制项、"
        f"九类测试与门禁、容灾回滚、Go / No-Go 落成可执行方案。未执行的扫描/压测/演练标「未验证」+ 补做计划，不得编造；"
        f"联动 A01 脱敏、A05 数据、A09 审计告警、A11 证据、A12 变更与 A03 EVM 风险。"
    )

    tasks = "\n".join(
        [
            f"1. **资产与信任边界** `[SEC]`：列资产（{users} 角色数据、{entities}、{db} 库、日志/审计、密钥、部署环境），"
            f"数据流：前端（{fe}）→接入（HTTPS/鉴权/限流）→后端（{be}）→{db}→日志/备份；给 ≥4 条信任边界与最敏感资产；"
            f"按「{sensitivity}」与「{compliance}」定保护要求，脱敏遵循 A01（{masking}）。",
            f"2. **STRIDE** `[SEC]`：对登录/鉴权、{p_cn}发布、{sec_action}、{t_cn}互动、后台、文件/依赖逐项分析 S/T/R/I/D/E，≥8 行；"
            f"每行给威胁场景（绑定实体/接口/入口）、攻击面、控制（标 A06/A07 责任方）、残余风险（高/中/低+依据）、验证方式；"
            f"须覆盖越权、并发超卖/重复提交、注入、日志泄漏、后台越权、依赖/上传风险。",
            f"3. **控制项落地** `[SEC]`：OWASP Top 10 2021、ASVS 5.0、等保 2.0 二级（身份鉴别/访问控制/安全审计/数据完整性保密性/备份恢复）"
            f"逐项落到本项目：JWT/Session+RBAC（{users}）、输入校验、参数化查询、CORS/CSRF、限流、密钥环境变量、依赖扫描、"
            f"审计日志（A09）、脱敏（A01）；给「控制项/威胁/实现/责任 Agent/验证证据」。",
            f"4. **质量门禁与测试矩阵** `[TEST]` `[QUALITY]`：九类（单测/集成/契约/E2E/安全/性能/数据一致性/边界/并发）逐类给对象"
            f"（{p_cn}/{s_cn}/{t_cn} 与错误码）、工具（按 {fe}/{be} 栈）、量化阈值（覆盖 ≥70%、契约 100%、P95<500ms、并发 20 仅 1 单成功、"
            f"错误码 100% 一致）、证据；TDD 红-绿-重构与测试数据（正常/边界/401/403/404/`{sec_error}`/重复提交/并发），与 A06/A07 用例编号互引；"
            f"CI 门禁（lint、单测、依赖漏洞、密钥扫描、契约 diff、迁移 dry-run、性能基线）。",
            f"5. **DR/降级/回滚** `[RISK]`：按 {db} 给备份（全量/增量/日志、频率、保留、副本）与 RPO/RTO（{s_slug} 交易 ≤1h/≤4h，"
            f"其余 ≤24h/≤8h，可调但须量化）；恢复演练（备份→恢复→对账→耗时→签字）与记录模板；降级（只读、关 {t_cn}/报表、限流、静态页）"
            f"含触发与回退；回滚（应用、{db} down 迁移、配置、静态资源）对齐 A08 Runbook。",
            f"6. **Go / No-Go 与风险联动** `[RISK]` `[QUALITY]`：逐项判定（功能验收、安全控制项、测试通过率、性能、备份回滚点、监控告警、文档证据、"
            f"变更审批）给 Go / 有条件 Go / No-Go、依据证据、责任人、例外处理；风险登记表（等级/触发/应对/负责人/证据）；"
            f"联动 A03 EVM（SPI/CPI < 0.95 时收缩范围、分阶段或走 A12 变更）；列证据清单支撑 A11 文档与答辩。{extra}",
        ]
    )

    output = "\n".join(
        [
            "按六节输出，表格优先：",
            "1. **THREAT**：资产表（资产/位置/敏感级别/保护要求）+ 信任边界与数据流 + STRIDE 表（≥8 行：类别/威胁场景/攻击面/控制/残余风险/验证）；",
            "2. **SEC-CTRL**：控制项映射表（控制项/威胁/实现/责任 Agent/证据）；",
            "3. **TEST-PLAN**：九类测试矩阵（类型/范围/工具/阈值/证据）+ TDD/测试数据 + CI 门禁；",
            "4. **DR**：RPO/RTO 表 + 备份保留 + 恢复演练与记录模板；",
            "5. **ROLLBACK**：降级预案 + 回滚步骤 + 演练计划；",
            "6. **GATE**：Go / No-Go 检查单 + 风险登记 + 证据清单 + 未验证项。",
            "每节标 `[SEC]`/`[TEST]`/`[QUALITY]`/`[RISK]`/`[TRACE]`；未验证项写「未验证」，结论可回溯产物/测试/记录。",
        ]
    )

    concise_tasks = "\n".join(
        [
            f"1. `[SEC]` 资产/信任边界 + STRIDE ≥6 行（登录、{sec_action}、{t_cn}、后台、日志、依赖），绑定 {entities} 与 {users}。",
            f"2. `[SEC]` OWASP/ASVS/等保 2.0 关键控制项落到实现（鉴权/RBAC、输入校验、参数化、限流、密钥、审计、脱敏），给责任 Agent 与证据。",
            f"3. `[TEST]` 九类测试矩阵 + 量化阈值 + CI 门禁 + TDD 数据（`{sec_error}`、401/403/404、并发幂等）；与 A06/A07 互引。",
            f"4. `[RISK]` 备份、RPO/RTO、恢复演练、降级与回滚（对齐 A08 Runbook）；Go / No-Go + 风险登记（联动 A03 EVM 与 A12）+ 证据清单支撑 A11；未验证项标「未验证」+ 补做计划。{extra}",
        ]
    )
    concise_output = (
        "输出 THREAT/SEC-CTRL/TEST-PLAN/DR/ROLLBACK/GATE 六节表格；标评分点与证据；"
        "未验证项标「未验证」+ 补做计划。"
    )

    acceptance = [
        f"STRIDE 覆盖 6 类、≥8 行，绑定 {users}、{entities}、具体接口/入口与真实栈；残余风险有等级依据。",
        "OWASP/ASVS/等保关键控制项映射到实现、责任 Agent 与证据，并与 A01/A05/A09 口径一致。",
        f"九类测试矩阵齐全，每类有范围、工具、量化阈值与证据；TDD 覆盖 401/403/404、`{sec_error}`、并发幂等。",
        "RPO/RTO、备份保留、恢复演练、降级与回滚可执行，与 A08 Runbook、A09 告警对齐；未验证项标「未验证」+ 补做计划。",
        "Go / No-Go 逐项判定并联动 A03 EVM 偏差与 A12 变更；风险登记与证据清单可支撑 A11 文档与答辩。",
    ]
    concise_acceptance = [
        f"STRIDE ≥6 行覆盖 6 类并绑定项目实体/接口；OWASP/ASVS/等保控制项落到实现、责任 Agent 与证据。",
        f"九类测试矩阵有量化阈值与证据；TDD 覆盖 `{sec_error}`、401/403/404、并发幂等。",
        "RPO/RTO、备份、演练、降级与回滚可执行，联动 A08/A09。",
        "Go / No-Go 逐项判定，联动 A03 EVM 与 A12；未验证项如实标注+补做计划。",
    ]

    constraints = [
        f"资产/威胁/控制项/测试须落到 {name} 的 {users}、{entities}、{scope} 与声明栈（{fe}/{be}/{db}）；未声明中间件只作“可选、需评估”。",
        "未执行的扫描/压测/渗透/恢复演练标「未验证」+ 补做计划与负责人，不得编造结果；阈值量化并与 A06/A07 TDD、A09 告警、A08 Runbook 对齐。",
        f"强度按 {team} 人/{planned} 周（当前 {elapsed} 周、{pct}%）可达成；敏感数据按 A01 脱敏基线（{masking}）处理，不写真实密钥/PII。",
    ]
    concise_constraints = [
        f"威胁/控制项/测试须落到 {name} 的 {entities} 与 {fe}/{be}/{db}；未声明中间件只作“可选、需评估”。",
        "未执行的扫描/压测/演练标「未验证」+ 补做计划，不得编造；阈值量化并与 A06/A07/A09 对齐。",
        f"按 {team} 人/{planned} 周（当前 {elapsed} 周、{pct}%）可落地；敏感数据按 A01 脱敏基线处理，不写真实密钥/PII。",
    ]

    forbidden = [
        "不得写“加强安全意识/定期备份/做好测试”式空话；不得省略责任 Agent、阈值或证据。",
        "不得把未验证的测试/扫描/演练写成已通过，不得伪造截图、日志或签字记录。",
        "不得建议关闭鉴权/审计、明文存密钥或跳过迁移回滚点等危险“捷径”。",
    ]
    concise_forbidden = [
        "不写空泛建议；不省略责任 Agent/阈值/证据；不建议关闭鉴权/审计或明文存密钥。",
        "不把未验证测试/扫描/演练写成已通过；不伪造截图/日志/签字。",
    ]

    notes = {
        "SE-TEST": "九类测试矩阵/TDD/量化阈值，可执行可判",
        "SE-MAINT": "备份/演练、降级回滚与排障可交接，对齐 A08/A09",
        "PM-QUALITY": "门禁+Go / No-Go+证据，结论可核查",
        "PM-RISK": "STRIDE/风险登记+EVM 偏差+RPO/RTO 容灾",
    }
    concise_notes = {
        "SE-TEST": "九类测试/TDD/量化阈值",
        "SE-MAINT": "备份/演练/回滚，对齐 A08/A09",
        "PM-QUALITY": "门禁+Go / No-Go+证据",
        "PM-RISK": "STRIDE/风险+EVM 偏差+RPO/RTO",
    }

    examples = "\n".join(
        [
            "**示例 1：STRIDE 表行（按项目资源替换）**",
            "| 类别 | 威胁场景 | 攻击面 | 控制 | 残余风险 | 验证 |",
            f"| T 篡改 | {sec_action} 时改价/改量，或重放幂等键重复提交 | `POST {create_path}` 与幂等头 | 按 `{p_slug}` 现价重算、库存校验、`Idempotency-Key` 唯一索引 | 中 | 改价返回 400；并发 20 请求仅 1 成功、其余 `{sec_error}` |",
            f"| E 越权 | 改他人 `{s_cn}` 或访问后台 | `PATCH {create_path}/:id`、`/admin/*` | 归属校验 + RBAC + 403 | 低 | 非本人/非管理员 403、未登录 401 |",
            "",
            "**示例 2：Go / No-Go 表行**",
            "| 检查项 | 判定 | 依据与证据 | 责任人 | 例外处理 |",
            "| 安全控制项 | 有条件 Go | 越权/注入/鉴权/脱敏用例通过；ZAP 基线未执行 → 未验证 | A10+A07 | 上线前 24h 补扫，未过转 No-Go |",
            "",
            "**示例 3：DR 表行**",
            "| 数据 | 备份方式 | RPO | RTO | 恢复演练 |",
            f"| `{s_slug}` 交易数据 | 每日全量+增量/日志备份，保留 7 天 | ≤1h | ≤4h | 备份→恢复→与源表对账→记录耗时 |",
        ]
    )

    extended = [
        "信任边界是否含用户/后台/数据库/日志备份/部署节点与 ≥4 条边界，并标最敏感资产？",
        "STRIDE 是否 ≥8 行、覆盖 6 类，且含越权、并发超卖/重复提交、注入、日志泄漏、后台越权、依赖/上传中至少 4 类？",
        "控制项是否逐条给“威胁→实现→责任 Agent→验证证据”，且只用声明栈（不出现未声明中间件）？",
        f"九类测试是否齐全、阈值量化，并把 `{sec_error}`、401/403/404 与并发幂等落到具体用例？",
        "RPO/RTO、备份保留、恢复演练、降级触发与回滚步骤是否可执行，并与 A08 Runbook、A09 告警对齐？",
        "Go / No-Go 是否逐项判定、联动 A03 EVM 与 A12 变更，并把未验证项列入补做计划与证据清单？",
    ]

    spec = {
        "role": role,
        "tasks": tasks,
        "output": output,
        "concise_tasks": concise_tasks,
        "concise_output": concise_output,
        "acceptance": acceptance,
        "concise_acceptance": concise_acceptance,
        "constraints": concise_constraints if ctx.detail == "concise" else constraints,
        "forbidden": concise_forbidden if ctx.detail == "concise" else forbidden,
        "examples": examples,
        "extended": extended,
        "rubric_notes": concise_notes if ctx.detail == "concise" else notes,
        "context_extra": [("A01 脱敏基线", masking)],
        "next_note": "A11 收录本提示词的测试矩阵、DR/回滚与 Go / No-Go 为文档证据；A12 在安全/质量或风险变化后要求同步；`THREAT`/`SEC-CTRL`/`TEST-PLAN`/`DR`/`ROLLBACK`/`GATE` 编号保持稳定，便于 A08/A09/A11 互引。",
    }
    return compose(ctx, spec)[0]


# ---------------------------------------------------------------------------
# A11 文档对齐 Agent
# ---------------------------------------------------------------------------


def build_docs(ctx: BuildContext) -> str:
    name = project_name(ctx)
    entities = phrase(project_entities(ctx), "核心业务实体")
    scope = phrase(project_scope(ctx), "核心业务流程")
    r = res_info(ctx)
    s_cn, s_slug, t_cn = r["s_cn"], r["s_slug"], r["t_cn"]
    sec_error, create_path = r["sec_error"], r["create_path"]
    course = clean_text((ctx.labels or {}).get("course_profile")) or "软件工程 + 项目管理"
    if course == "—":
        course = "软件工程 + 项目管理"
    evm_short, evm_full = _evm_short(ctx), _evm_full(ctx)
    evm = _evm(ctx)
    extra = extra_note(ctx)
    if evm:
        evm_core = f"BAC ¥{evm['bac']:,.2f}、SPI {evm['spi']:.3f}、CPI {evm['cpi']:.3f}、EAC ≈ ¥{evm['eac']:,.2f}"
        evm_lead = f"SPI {evm['spi']:.3f}、CPI {evm['cpi']:.3f}"
    else:
        evm_core = "EVM 数据待完善，不得编造"
        evm_lead = "EVM 数据待完善，不得编造"

    role = (
        "你是文档对齐与验收证据 Agent（A11），把 A01–A10 产物整合为可提交的课程文档包与证据链："
        "章节映射、追溯矩阵、评分点证据、一致性检查、答辩 Q&A、未验证项；"
        "结论落到具体产物/章节/测试/提交/记录，未验证项如实标注、不编造。"
    )

    tasks = "\n".join(
        [
            "1. **文档包与章节映射** `[DOC]` `[TRACE]`：8 类文档——需求说明书、概要设计、详细设计、测试报告、运维手册、用户手册、验收报告、项目总结；"
            "每份给目标读者、≥6 章大纲、各章来源产物（A01–A10）、必含项目事实与验收点；缺证据章节标「待补」。",
            f"2. **全链路追溯矩阵** `[TRACE]`：按“需求（A02）→设计（A04/A05）→代码（A06/A07）→测试（TDD/A10）→部署（A08/A09）→验收（A11）”"
            f"每条需求一行；覆盖 {scope} 与 {entities}；给需求 ID、设计项、接口、测试用例、部署项、验收证据。",
            f"3. **评分点→证据** `[DOC]` `[QUALITY]`：按课程档案「{course}」与常见维度（需求/设计/编码/测试/项目管理 EVM/文档/答辩）逐项给评分点、"
            f"产物与章节、证据形式（文件/命令/截图/运行记录/提交与 tag/告警样例）、状态、缺口与补做；证据须来自真实产物；"
            f"无法确认的评分点标 `[假设]`。",
            f"4. **一致性检查** `[TRACE]`：逐项核对并给“以谁为准/差异/修正动作与责任人”：EVM 数字（{evm_short}，以 A03 为准）、实体（{entities}）、"
            f"接口与错误码（`API-F-xx`、`{sec_error}`、401/403/404、幂等键）、版本与迁移（A08）、术语（EVM、SPI/CPI、RBAC、traceId、幂等、脱敏）；"
            f"核对 A05–A10/A12 引用关系，列差异清单。",
            f"5. **答辩与演示** `[COMMS]` `[STAKEHOLDER]`：8–10 个高频问题（架构与选型取舍、EVM 偏差与纠偏、安全越权、测试与门禁、变更与回滚、"
            f"分工协作、创新与不足、演示路径），每题给要点 3–4 条、证据定位、可能追问；5–8 分钟演示脚本按“问题→方案→现场演示→数据→复盘”"
            f"走通 {name} 的 {scope} 主流程（含 {s_cn} 与 {t_cn}），标演示数据与回退。",
            f"6. **未验证项** `[QUALITY]`：单列未执行的测试、扫描、压测、恢复演练、真实部署；给原因、替代证据、影响、补做计划与负责人、答辩口径；"
            f"不得把计划写成结果；联动 A10 Go / No-Go 例外与 A12 未闭环变更，写入验收报告与遗留风险。{extra}",
        ]
    )

    output = "\n".join(
        [
            "按六节输出，表格优先：",
            "1. **DOC-MAP**：文档包总表（文档/读者/章节数/来源产物/证据形式/负责人）+ 章节-来源映射（文档/章节/来源产物/必含事实/验收点/状态）；",
            "2. **TRACE-MX**：追溯矩阵（需求 ID/设计项/代码与接口/测试用例/部署与运维/验收证据）；",
            "3. **EVIDENCE**：评分点→证据表（评分点/权重/产物与章节/证据形式/状态/缺口与补做）；",
            "4. **CONSIST**：一致性检查（检查项/以谁为准/差异/修正动作与责任人）+ 差异汇总；",
            "5. **DEFENSE**：演示脚本（时间轴+页面/接口/数据）+ 答辩 Q&A（问题/要点/证据定位/可能追问）；",
            "6. **UNVERIFIED**：未验证项（事项/原因/替代证据/影响/补做计划与负责人/答辩口径）+ 遗留风险。",
            "每节标 `[DOC]`/`[TRACE]`/`[COMMS]`/`[QUALITY]`/`[STAKEHOLDER]`；EVM 与关键数字以 A03 为准；引用 A01–A10、A12 的产物 ID。",
        ]
    )

    concise_tasks = "\n".join(
        [
            "1. `[DOC]` `[TRACE]` 8 类文档（需求说明书、概要/详细设计、测试报告、运维手册、用户/验收、项目总结）的章节-来源映射与验收点，缺证据标「待补」。",
            f"2. `[TRACE]` 追溯矩阵：需求→设计→代码→测试→部署→验收，覆盖 {scope}；接口/错误码用 `{create_path}`、`{sec_error}` 等具体值。",
            f"3. `[DOC]` `[QUALITY]` 评分点→证据表（产物/章节/截图/记录/提交与 tag），按「{course}」标缺口与补做。",
            f"4. `[TRACE]` 一致性检查：EVM（{evm_core}，以 A03 为准）、实体、接口/错误码、版本/迁移、术语，列差异与修正。",
            f"5. `[COMMS]` `[QUALITY]` 答辩 Q&A（≥8 题）+ 5–8 分钟演示脚本；「未验证」清单联动 A10 Go / No-Go 例外与 A12 变更。{extra}",
        ]
    )
    concise_output = (
        "输出 DOC-MAP/TRACE-MX/EVIDENCE/CONSIST/DEFENSE 五节，UNVERIFIED 单列；"
        "表格优先，标评分点与证据定位，未验证项如实标注。"
    )

    acceptance = [
        "8 类文档齐全，每份 ≥6 章并逐章给来源产物、必含事实与验收点。",
        "章节-来源映射覆盖 A01–A10 关键产物与 A12 变更；缺证据标「待补」，无通用段落。",
        f"追溯矩阵覆盖 {scope} 与 {entities}，每条需求六段（需求→设计→代码→测试→部署→验收）不断链，接口/错误码可定位。",
        f"评分点→证据表按「{course}」逐项给定位与状态，与 A10 门禁/测试、A08 提交/tag 证据一致；缺口如实列出。",
        f"一致性检查覆盖 EVM 数字（{evm_short}）、实体、接口/错误码、版本/迁移、术语，逐项给“以谁为准/差异/修正”与责任人。",
        "答辩 Q&A ≥8 题、演示脚本 5–8 分钟覆盖主流程；未验证项单列、如实标注，给补做计划与答辩口径，联动 A10 Go / No-Go 例外与 A12 未闭环变更。",
    ]
    concise_acceptance = [
        "8 类文档齐全，逐章标来源产物与验收点；缺证据标「待补」。",
        f"追溯矩阵覆盖 {scope}，六段不断链；评分点→证据可定位。",
        f"EVM 与 A03 一致（{evm_core}），实体/接口/版本/术语无冲突，差异有修正与责任人。",
        "答辩 Q&A 有要点与证据定位；未验证项单列，不把计划写成结果。",
    ]

    constraints = [
        f"数字与事实以 A03 与上游为准（{evm_short}）" if evm else "数字与事实以 A03 与上游为准（EVM 数据待完善，不得编造）",
        f"实体/接口/错误码取自 A05/A06/A07（如 `{create_path}`、`{sec_error}`），版本/迁移取自 A08，日志/告警取自 A09；不得改数、造接口或造错误码。",
        f"评分点以「{course}」为准；无法确认的评分点标 `[假设]` 并列入待确认，不编造课程要求或权重。",
        f"未验证项单列并如实标注（原因/替代证据/影响/补做计划/答辩口径）；不得把计划、模板、示例写成结果或截图。",
        f"每份文档给读者、章节、来源、证据形式与负责人；不写与 {name} 无关的通用段落或真实 PII；联动 A10 例外与 A12 未闭环 CHG。",
    ]
    concise_constraints = [
        f"数字与事实以 A03 与上游为准（{evm_core}）；接口用 `{create_path}`、`{sec_error}`；不得改数或造接口/错误码/版本。",
        f"评分点以「{course}」为准，无法确认标 `[假设]`；不编造课程要求/截图/测试结果；未验证项单列标注。",
        "文档给读者/章节/来源/证据形式；不写通用段落或真实 PII；联动 A10 例外与 A12 未闭环。",
    ]

    forbidden = [
        "不得编造课程评分点、权重、截图、测试结果、EVM 数字或答辩记录；",
        "不得把未验证/未执行的测试、扫描、部署写成“已通过/已完成”，不得省略未验证项；",
        f"不得输出与 {name} 的范围、实体、技术栈无关的通用文档模板。",
    ]
    concise_forbidden = [
        "不编造评分点/截图/测试/EVM 数字或答辩记录；不把未验证项写成已通过。",
        "不输出与项目无关的通用模板；不省略未验证项。",
    ]

    notes = {
        "SE-DOC": "8 类文档/章节来源/可提交大纲",
        "PM-COMMS": "答辩 Q&A/演示/沟通证据",
        "PM-QUALITY": "证据可定位、一致性、未验证如实",
        "PM-STAKEHOLDER": "用户/验收文档面向干系人",
    }
    concise_notes = {
        "SE-DOC": "8 类文档/章节来源",
        "PM-COMMS": "答辩 Q&A/演示",
        "PM-QUALITY": "证据定位/一致性/未验证如实",
        "PM-STAKEHOLDER": "用户/验收面向干系人",
    }

    evm_row = (
        f"| EVM 数字 | A03：{evm_short} | 项目总结写“进度正常” | 改为“{evm['status_label']}（SPI {evm['spi']:.3f} < 0.95）”，引用 A03 偏差表 |"
        if evm
        else "| EVM 数字 | A03（EVM 数据待完善，不得编造） | 项目总结写“进度正常” | 改为“EVM 数据待完善”，补全档案后引用 A03 |"
    )
    examples = "\n".join(
        [
            "**示例 1：章节-来源映射行**",
            "| 文档 | 章节 | 来源产物 | 必含项目事实 | 验收点 |",
            f"| 详细设计 | 4 接口设计 | A07 API-F-01..06 + OpenAPI + DIFF-API | `POST {create_path}`、`{sec_error}`、幂等键、RBAC | 每接口含入参/出参/错误码/权限/幂等 |",
            "",
            "**示例 2：追溯矩阵行**",
            "| 需求 | 设计 | 代码/接口 | 测试 | 部署/运维 | 验收证据 |",
            f"| REQ-03 {s_cn}主流程 | A05 `{s_slug}` 表与行锁 | A07 `POST {create_path}`；A06 {s_cn}页 | 并发 20 仅 1 成功、`{sec_error}` | A08 v0.8.0；A09 埋点与告警 | 测试报告 §4 + 数据快照 |",
            "",
            "**示例 3：一致性检查行**",
            "| 检查项 | 以谁为准 | 差异 | 修正动作 |",
            evm_row,
        ]
    )

    extended = [
        "8 类文档是否齐全、每份 ≥6 章，并给读者、来源产物与验收点？",
        f"追溯矩阵是否覆盖 {scope} 与 {entities}，每条需求六段不断链、接口/错误码可定位？",
        "评分点→证据表是否每条证据可定位（文件+章节/命令/截图/提交/tag），并与 A10 门禁、A08 证据一致？",
        "一致性检查是否覆盖 EVM 数字、实体、接口/错误码、版本/迁移、术语，并逐项给“以谁为准/差异/修正”？",
        "答辩 Q&A 是否 8–10 题、每题有要点+证据+追问？演示脚本是否 5–8 分钟覆盖主流程并含回退？",
        "未验证项是否单列、如实标注、给补做计划与答辩口径，并与 A10 例外项、A12 未闭环变更联动？",
    ]

    spec = {
        "role": role,
        "tasks": tasks,
        "output": output,
        "concise_tasks": concise_tasks,
        "concise_output": concise_output,
        "acceptance": acceptance,
        "concise_acceptance": concise_acceptance,
        "constraints": concise_constraints if ctx.detail == "concise" else constraints,
        "forbidden": concise_forbidden if ctx.detail == "concise" else forbidden,
        "examples": examples,
        "extended": extended,
        "rubric_notes": concise_notes if ctx.detail == "concise" else notes,
        "context_extra": (
            [
                (
                    "EVM 外推与健康度（以 A03 为准）",
                    (
                        f"EAC ≈ ¥{evm['eac']:,.2f}；ETC ≈ ¥{evm['etc']:,.2f}；VAC = ¥{evm['vac']:,.2f}；"
                        f"TCPI = {evm['tcpi']:.3f}；{evm['status_label']}（{evm['health_label']}）"
                        if evm
                        else "EVM 数据待完善（预算/计划周数缺失，不得编造数字）"
                    ),
                )
            ]
            if ctx.detail == "detailed"
            else []
        ),
        "next_note": "A12 用本提示词的追溯矩阵与一致性检查核对变更后的文档同步；A13 据反馈迭代；`DOC-MAP`/`TRACE-MX`/`EVIDENCE`/`CONSIST`/`DEFENSE` 编号保持稳定。",
    }
    return compose(ctx, spec)[0]


BUILDERS = {
    "security": build_security,
    "docs": build_docs,
}
