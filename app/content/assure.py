"""A10 安全与质量、A11 文档与验收（task-12 重写：按域/栈/版本/EVM 动态，去电商与下游引用）。"""
from __future__ import annotations

from typing import Any

from .. import registry
from .build import clean_text, db_kind, deploy_brief, domain, phrase, project_entities, project_name, project_scope, res_info, service_names, stack_name, stack_raw, test_cmd
from .common import BuildContext, compose

AI = "ai"


def _evm(ctx: BuildContext) -> dict[str, Any]:
    evm = ctx.evm or {}
    return evm if evm.get("valid") else {}


def _money(v: Any) -> str:
    try:
        return f"¥{float(v):,.2f}"
    except (TypeError, ValueError):
        return "—"


def _ratio(v: Any, digits: int = 3) -> str:
    try:
        return f"{float(v):.{digits}f}"
    except (TypeError, ValueError):
        return "—"


def _tcpi(evm: dict[str, Any]) -> str:
    if evm.get("tcpi") is None or evm.get("tcpi_unavailable"):
        return "N/A（剩余预算≤0，无定义）"
    return _ratio(evm.get("tcpi"))


def _evm_long(ctx: BuildContext) -> str:
    evm = _evm(ctx)
    if not evm:
        return "EVM 数据待完善（不得编造；以项目档案与 A03 为准）"
    return (
        f"BAC {_money(evm.get('bac'))}；AC {_money(evm.get('ac'))}；SPI {_ratio(evm.get('spi'))}；CPI {_ratio(evm.get('cpi'))}；"
        f"EAC ≈ {_money(evm.get('eac'))}；VAC {_money(evm.get('vac'))}；TCPI {_tcpi(evm)}"
    )


def _evm_short(ctx: BuildContext) -> str:
    evm = _evm(ctx)
    if not evm:
        return "EVM 待完善"
    return f"BAC {_money(evm.get('bac'))}、AC {_money(evm.get('ac'))}、SPI {_ratio(evm.get('spi'))}、CPI {_ratio(evm.get('cpi'))}、EAC {_money(evm.get('eac'))}、TCPI {_tcpi(evm)}"


def _version() -> str:
    app = getattr(registry, "APP", None)
    if isinstance(app, dict):
        return clean_text(app.get("version")) or "3.1.0"
    return clean_text(getattr(app, "version", "")) or "3.1.0"


def _project_version(ctx: BuildContext) -> str:
    """被交付项目自身的版本基线：优先档案 app_version，缺省 0.1.0，避免误把工坊版本写进交付物。"""
    return clean_text(ctx.project.get("app_version")) or "0.1.0"


def _cmd(ctx: BuildContext) -> str:
    be = stack_raw(ctx, "backend")
    if be == "stdlib":
        return "`python -m unittest discover -s tests`"
    if be == "spring":
        return "`mvn test`"
    if be == "express":
        return "`npm test`"
    return "`pytest -q`"


def _rubric_line(ctx: BuildContext) -> str:
    out = []
    for code in ctx.agent.get("rubric", []):
        name = registry.RUBRIC.get(code, {})
        label = name.get("name", "") if isinstance(name, dict) else ""
        out.append(f"{code}（{label}）" if label else code)
    return "、".join(out) or "课程评分点"


def _a10_ctx(ctx: BuildContext) -> dict[str, str]:
    d = domain(ctx)
    ri = res_info(ctx)
    api_svc, _web = service_names(ctx)
    db = db_kind(ctx)
    deploy = deploy_brief(ctx)
    be = stack_name(ctx, "backend")
    if d == AI:
        return {
            "role": f"你是安全与质量负责人（A10），为「{project_name(ctx)}」做资产/边界、STRIDE、OWASP/ASVS/等保控制、测试矩阵与门禁、容灾/降级/回滚演练、Go/No-Go 与风险联动。栈：{be}；数据库：{db}；部署：{deploy}。不引用下游产物，控制项须有证据。",
            "assets": f"用户与真实账号、项目档案、提示词模板/版本、评测样本/评测运行/评分项、缺陷单、模型凭据（API Key 密文）、执行记录、反馈、{db} 数据库文件、日志/审计、备份、本地进程与端口",
            "boundary": f"浏览器 ↔ `{api_svc}`（`/api`）↔ {db} 文件；模型 API 出站（BYOK）；跨项目隔离边界；无 Key 边界；日志/导出边界",
            "threats": "越权/跨项目读取项目档案与评测数据、模型凭据/API Key 泄漏、Prompt 注入与评测样本污染、评测重置误覆盖真实数据、日志/导出泄漏 PII（`138****8000`）、无 Key 时伪造评测通过、审计绕过、本地端口暴露/CSRF、缺陷单与评分被篡改",
            "controls": "登录与会话（HttpOnly+CSRF/限流）、RBAC 与资源归属、参数化 SQL、输出编码、上传/导入白名单、凭据只写不读/加密、评测与真实库隔离、审计只追加、错误信息脱敏、依赖与端口最小化",
            "gate": "评测门禁通过率、评分项回归、评测重置只影响隔离库、凭据/API Key 审计",
            "degrade": "无 Key 时只做静态规则/结构检查并标「未验证」，不伪造模型评测结果；模型超时降级为排队/缓存",
            "drill": f"备份 {db} 文件（全量+版本化）→ 恢复演练 → 评测/缺陷数据一致性核对；回滚触发为错误率/P95/数据错误/门禁失败",
            "evidence": "STRIDE 表、控制矩阵、评测与测试报告、门禁记录、Go/No-Go 签署、备份/恢复与回滚演练记录、缺陷单闭环记录",
        }
    assets = f"用户与真实账号、`{ri['p_cn']}`/`{ri['s_cn']}`/`{ri['t_cn']}` 业务记录、{db} 数据库、日志/审计、备份、部署进程与端口"
    return {
        "role": f"你是安全与质量负责人（A10），为「{project_name(ctx)}」做资产/边界、STRIDE、OWASP/ASVS/等保控制、测试矩阵与门禁、容灾/降级/回滚演练、Go/No-Go 与风险联动。栈：{be}；数据库：{db}；部署：{deploy}。不引用下游产物，控制项须有证据。",
        "assets": assets,
        "boundary": f"浏览器 ↔ `{api_svc}`（`/api`）↔ {db}；管理/导出入口；日志与备份边界",
        "threats": f"越权访问他人数据、`{ri['p_cn']}`/`{ri['s_cn']}` 状态篡改、会话劫持/CSRF、日志/导出泄漏 PII、注入与上传、审计绕过、部署端口暴露、备份泄漏",
        "controls": "登录与会话（HttpOnly+CSRF/限流）、RBAC 与资源归属、参数化 SQL、输出编码、上传白名单、敏感字段脱敏、审计只追加、错误信息脱敏、依赖与端口最小化",
        "gate": "核心流程回归、权限与越权用例、数据一致性、迁移/备份校验",
        "degrade": "只读模式、限流、关闭非核心功能并提示；不静默丢单或伪造成功",
        "drill": f"备份 {db}（全量+版本化）→ 恢复演练 → 关键数据一致性核对；回滚触发为错误率/P95/数据错误/门禁失败",
        "evidence": "STRIDE 表、控制矩阵、测试报告、门禁记录、Go/No-Go 签署、备份/恢复与回滚演练记录、缺陷闭环记录",
    }


def _a10_example(ctx: BuildContext, c: dict[str, str]) -> str:
    ai = domain(ctx) == AI
    rows = [
        "| S 仿冒 | 伪造会话/弱口令登录 | 登录接口 | 账号接管 | 会话令牌+限流+登录审计 | 中 |",
        f"| T 篡改 | 越权改 `{res_info(ctx)['p_cn']}` 或绕过归属校验 | `PATCH /api/...` | 数据被改 | RBAC+资源归属+事务校验 | 低 |",
        "| I 泄漏 | 日志/导出带完整 PII 或密钥 | 日志/导出 | 隐私与凭据泄漏 | 脱敏白名单+加密+审计 | 中 |",
    ]
    if ai:
        rows.append("| R 抵赖 | 评测重置/凭据轮换无记录 | 管理操作 | 无法追责 | 只追加审计+操作者+指纹 | 低 |")
    return (
        "**① STRIDE 示例（节选）**\n\n| 类别 | 场景 | 入口 | 影响 | 控制 | 残余风险 |\n| --- | --- | --- | --- | --- | --- |\n"
        + "\n".join(rows)
        + "\n\n**② 测试矩阵示例**\n\n| 层级 | 范围 | 命令/工具 | 通过标准 |\n| --- | --- | --- | --- |\n"
        + f"| 单元 | 规则/校验/权限 | {_cmd(ctx)} | 全部通过、无跳过 |\n"
        + "| 安全 | 越权/注入/脱敏/审计 | 越权用例 + 日志抽查 | 403 且无数据/PII 泄漏 |\n\n"
        + "**③ Go/No-Go 清单（节选）**：功能主流程通过；测试矩阵全绿；越权与脱敏通过；迁移/备份已演练；回滚可执行；文档与证据齐；未验证项已列明。"
    )


def _a10_extended(ctx: BuildContext, c: dict[str, str]) -> list[str]:
    ai = domain(ctx) == AI
    items = [
        "资产与信任边界覆盖全部数据、账号、凭据/配置、部署与备份，数据流箭头清晰。",
        "STRIDE 六类均有本项目场景，非模板套话；控制与残余风险对应到文件/接口/用例。",
        "OWASP Top 10 与 ASVS 条目逐项落到控制与证据；等保 2.0 二级控制项（身份鉴别/访问控制/安全审计/数据完整性/备份）可核对。",
        "测试矩阵覆盖单测/集成/契约/E2E/安全/性能/数据一致性/边界/并发，并写明命令与通过标准。",
        "RPO/RTO 有目标值、备份策略、恢复步骤与演练记录；降级/回滚有触发条件、决策人、验证与复盘。",
        "Go/No-Go 可签署；未验证项如实标注；无下游 下游产物 依赖，示例脱敏且无真实密钥。",
    ]
    if ai:
        items[2] = "OWASP/ASVS 与等保 2.0 控制项落到本项目：凭据/API Key 加密与只写不读、跨项目隔离、评测与真实库隔离、无 Key 降级、真实账号与已掩码 PII（`138****8000`）保护。"
    return items


def build_security(ctx: BuildContext) -> str:
    c = _a10_ctx(ctx)
    ai = domain(ctx) == AI
    name = project_name(ctx)
    role = c["role"]
    tasks = (
        f"1. **资产与信任边界**：资产={c['assets']}；边界={c['boundary']}；画数据流标入口/出站/信任级别。\n"
        f"2. **STRIDE 威胁表**：S/T/R/I/D/E 各≥1 条落到本项目：{c['threats']}；每条写场景、入口、影响、现有控制、残余风险。\n"
        f"3. **控制项落地**：OWASP Top 10 与 ASVS 条目→本项目控制；等保 2.0 二级（课程模拟）控制项（身份鉴别、访问控制、安全审计、数据完整性/备份、入侵防范）逐项落表并标证据文件；控制清单={c['controls']}。\n"
        f"4. **质量门禁与测试矩阵**：单测/集成/契约/E2E/安全/性能/数据一致性/边界/并发，每条写范围、命令（如 {_cmd(ctx)}）、通过标准、证据；门禁项={c['gate']}；给出 Go/No-Go 清单（功能、测试、安全、迁移/备份、日志告警、文档、回滚演练）。\n"
        f"5. **容灾备份与降级**：给出 RPO/RTO 目标与依据；备份策略与恢复演练；降级方案：{c['degrade']}；恢复演练含验证与负责人。\n"
        f"6. **回滚演练与风险联动**：{c['drill']}；风险登记结合 A03 EVM 偏差（SPI/CPI<0.95）与 A05/A07/A08/A09 风险；变更后按本清单复核（不引用下游产物）；写触发条件、决策人、15 分钟回滚目标、演练记录。\n"
        f"7. **证据与闭环**：{c['evidence']}；缺陷/问题闭环（发现→修复→回归→关闭）；未验证项如实标注。"
    )
    output = (
        "- `THREAT`：资产/边界图 + STRIDE 威胁表；`SEC-CTRL`：OWASP/ASVS/等保控制矩阵与证据。\n"
        "- `TEST-PLAN`：测试矩阵、质量门禁、命令与通过标准；`DR`：RPO/RTO、备份、恢复演练、降级。\n"
        "- `ROLLBACK`：回滚触发/步骤/验证/演练；`GATE`：Go/No-Go 清单与签署栏；证据清单与交接摘要。"
    )
    acceptance = [
        f"资产与信任边界完整（{c['assets']}），STRIDE 六类均有本项目场景与控制。",
        "OWASP/ASVS 与等保 2.0 控制项逐条落到本项目并附证据文件；越权与脱敏有可执行用例。",
        "测试矩阵覆盖 9 类并给命令/通过标准；质量门禁与 Go/No-Go 清单可签署。",
        f"RPO/RTO、备份、恢复演练、降级（{c['degrade'][:24]}…）与回滚演练有触发/步骤/验证/负责人。",
        "联动 A03 EVM 偏差与上游产物；不引用下游产物；证据与未验证项如实；示例脱敏无密钥。",
    ]
    constraints = [
        f"以本项目真实栈/部署为准：{stack_name(ctx, 'backend')} / {db_kind(ctx)} / {deploy_brief(ctx)}；不套用无关业务威胁模型。",
        "每条控制/测试/演练对应到文件、命令、用例或记录；禁止只写结论与口号。",
        "只引用 A01–A09 与项目档案；不依赖下游产物；变更后由变更流程复核本清单。",
        "示例只用虚构/脱敏数据；不写真实密钥、令牌或完整 PII。",
    ]
    forbidden = [
        "禁止把无关业务威胁或旧项目指标写进本项目；禁止无证据的“已安全/已测试”结论。",
        "禁止引用下游产物或假设其已完成；禁止编造测试、演练、RPO/RTO 结果。",
        "禁止写死 EVM/指标与真实密钥/PII；禁止把 Go/No-Go 写成形式化清单。",
    ]
    concise_tasks = (
        f"1. **`[THREAT]`+`[SEC-CTRL]`** 资产={c['assets']}；边界={c['boundary']}；STRIDE 六类落本项目（{c['threats']}）；OWASP/ASVS/等保 2.0 控制项→控制与证据（{c['controls']}）。\\n"
        f"2. **`[TEST-PLAN]`+`[DR]`** 9 类测试矩阵（单测/集成/契约/E2E/安全/性能/数据一致性/边界/并发）+ 命令 {_cmd(ctx)} + 门禁/Go-No-Go；RPO/RTO、备份/恢复演练、降级（{c['degrade']}）、回滚触发与演练；风险联动 A03 EVM 偏差与上游，证据/未验证项如实。"
    )
    concise_output = "`THREAT` 资产/边界+STRIDE、`SEC-CTRL` 控制矩阵与证据、`TEST-PLAN` 测试矩阵/门禁、`DR` RPO/RTO/备份/降级、`ROLLBACK` 回滚演练、`GATE` Go/No-Go、证据清单与交接摘要。"
    concise_acceptance = [
        "资产/边界/STRIDE 覆盖本项目；OWASP/ASVS/等保控制项有证据；越权/脱敏可测。",
        "测试矩阵 9 类 + Go/No-Go；RPO/RTO/备份/降级/回滚可执行；无下游 下游产物 依赖；示例无密钥/PII。",
    ]
    concise_constraints = [
        f"按真实栈/部署（{stack_name(ctx, 'backend')}/{db_kind(ctx)}/{deploy_brief(ctx)}）写，不套无关业务；只引用 A01–A09，不依赖下游 下游产物。",
        "控制/测试/演练须有证据；示例脱敏，不写真实密钥/PII。",
    ]
    concise_forbidden = [
        "禁止无关业务威胁/旧指标；禁止无证据结论、引用下游 下游产物、编造演练或写死 EVM；禁止真实密钥/PII。",
    ]
    notes = {
        "SE-TEST": "测试矩阵 9 类、门禁与 Go/No-Go 可执行，覆盖越权/脱敏/并发/数据一致性。",
        "SE-MAINT": "备份/恢复、降级、回滚演练与证据可维护，RPO/RTO 可验证。",
        "PM-QUALITY": "质量门禁与 Go/No-Go 清晰，缺陷闭环与未验证项如实。",
        "PM-RISK": "STRIDE 与风险登记结合 A03 EVM 偏差、上游风险与回滚触发。",
        "SEC": "资产/边界/STRIDE/OWASP/ASVS/等保控制项落到本项目并有证据。",
        "TRACE": "控制/测试/证据可追溯到文件、命令、用例与记录。",
    }
    concise_notes = {
        "SE-TEST": "测试矩阵/门禁/Go-No-Go 可执行。",
        "SE-MAINT": "备份/降级/回滚可验证。",
        "PM-QUALITY": "门禁与未验证项如实。",
        "PM-RISK": "STRIDE 与 EVM 风险联动。",
        "SEC": "控制项有证据。",
        "TRACE": "证据可追溯。",
    }
    spec = {
        "role": role, "tasks": tasks, "output": output,
        "acceptance": acceptance, "constraints": constraints, "forbidden": forbidden,
        "concise_tasks": concise_tasks, "concise_output": concise_output,
        "concise_acceptance": concise_acceptance,
        "examples": _a10_example(ctx, c), "extended": _a10_extended(ctx, c),
        "rubric_notes": concise_notes if ctx.detail == "concise" else notes,
        "next_note": "A11 收录威胁表、控制矩阵、测试矩阵、Go/No-Go 与演练证据；A12 在安全/质量/风险变化后按本清单复核并触发重生成。",
    }
    if ctx.detail == "concise":
        spec["constraints"] = concise_constraints
        spec["forbidden"] = concise_forbidden
    return compose(ctx, spec)[0]


# ---------------------------------------------------------------------------
# A11 文档与验收
# ---------------------------------------------------------------------------

def _a11_ctx(ctx: BuildContext) -> dict[str, str]:
    d = domain(ctx)
    ri = res_info(ctx)
    if d == AI:
        return {
            "docs": "README（运行/目录/贡献指南/复现步骤/API 文档入口）、贡献指南、评测方法与复现、API 文档（OpenAPI/接口说明）、需求说明书、概要设计、详细设计、测试报告、运维手册、用户手册、验收报告、项目总结",
            "eval": "评测方法与复现（样本、评分项、运行命令、报告解读）与缺陷单/评测报告的证据链",
            "defect": "缺陷单与评测运行记录",
            "gate": "评测/门禁与缺陷闭环",
        }
    return {
        "docs": "README（运行/目录/贡献指南/复现步骤/API 文档入口）、贡献指南、测试与复现、API 文档（OpenAPI/接口说明）、需求说明书、概要设计、详细设计、测试报告、运维手册、用户手册、验收报告、项目总结",
        "eval": "测试与复现（命令、数据准备、结果解读）",
        "defect": "问题/缺陷记录与回归记录",
        "gate": "测试/门禁与问题闭环",
    }


def _a11_example(ctx: BuildContext) -> str:
    ri = res_info(ctx)
    ai = domain(ctx) == AI
    p, s = ri["p_slug"], ri["s_slug"]
    evm = _evm(ctx)
    row = f"| 需求 R-01 | 设计 §3.2 / `docs/design.md` | `app/services/` + `PATCH /api/{s}/{{id}}/status` | `{_cmd(ctx)}` 用例 | 发布记录 | 验收记录 |"
    return (
        "**① 追溯矩阵示例**\n\n| 需求 | 设计 | 代码/接口 | 测试 | 部署 | 验收 |\n| --- | --- | --- | --- | --- | --- |\n"
        + row
        + "\n\n**② 评分点→证据表示例**\n\n| 评分点 | 证据 | 位置 | 状态 |\n| --- | --- | --- | --- |\n"
        + "| 文档完整性 | README/需求/设计/测试/运维/验收/总结 | `docs/` | 已有 |\n"
        + f"| 一致性 | EVM、实体、接口、版本 {_project_version(ctx)}、术语核对表 | `docs/consistency.md` | 已有 |\n\n"
        + "**③ 一致性核对示例**："
        + (f"BAC {_money(evm.get('bac'))}、AC {_money(evm.get('ac'))}、SPI {_ratio(evm.get('spi'))}、CPI {_ratio(evm.get('cpi'))}、EAC {_money(evm.get('eac'))}、TCPI {_tcpi(evm)} 与项目档案/A03 一致；未验证项单列。" if evm else "EVM 待完善，不写具体数字；未验证项单列。")
    )


def _a11_extended(ctx: BuildContext) -> list[str]:
    ai = domain(ctx) == AI
    items = [
        "文档包覆盖 README/贡献指南/复现/API 文档/需求/概要/详细设计/测试/运维/用户/验收/总结，且每类有章节与来源。",
        "章节-来源映射与追溯矩阵逐行对应到产物/文件/命令/记录；无“见附件”式悬空引用。",
        "评分点→证据表覆盖全部课程评分点与门禁；无证据项明确标「待补/未验证」。",
        "一致性检查含 EVM 数字（AC≥BAC 时 TCPI 为 `N/A（剩余预算≤0，无定义）`）、实体/接口（与 A05/A07 `DIFF-API`）、版本与术语。",
        "答辩 Q&A ≥8 问，回答有证据引用；未验证项与缺口如实列出并给补齐计划。",
        "只引用 A01–A10 与项目档案，不依赖下游产物；示例仅用脱敏/虚构数据。",
    ]
    if ai:
        items[3] = f"一致性检查含 EVM 数字（AC≥BAC 时 TCPI 为 `N/A（剩余预算≤0，无定义）`）、实体/接口（与 A05/A07 `DIFF-API`）、版本 `{_project_version(ctx)}`、术语，以及评测/缺陷单证据的对应关系。"
        items[0] = "文档包覆盖 README/贡献指南/评测方法与复现/API 文档/需求/概要/详细设计/测试/运维/用户/验收/总结，且每类有章节与来源。"
    return items


def build_docs(ctx: BuildContext) -> str:
    name = project_name(ctx)
    c = _a11_ctx(ctx)
    ri = res_info(ctx)
    ai = domain(ctx) == AI
    ver = _project_version(ctx)
    evm_long = _evm_long(ctx)
    evm_short = _evm_short(ctx)
    deploy = deploy_brief(ctx)
    role = (
        f"你是文档与验收负责人（A11），为「{name}」整合文档包、章节-来源映射、追溯矩阵、评分点证据、一致性检查、答辩 Q&A 与未验证项。"
        f"版本 `{ver}`；部署：{deploy}；EVM 以项目档案/A03 为准：{evm_short}。不引用下游产物；未验证项如实标注，不编造证据。"
    )
    tasks = (
        f"1. **文档包**：{c['docs']}；每类给章节清单、来源产物、负责人/状态；{c['eval']}纳入文档包。\n"
        f"2. **章节-来源映射**：每章→A01–A10 产物/文件/数据（需求→A01、ER/表→A05、接口→A07 `DIFF-API`、测试→A10、发布/回滚→A08）；标「已有/待补/未验证」。\n"
        f"3. **追溯矩阵**：需求→设计→代码→测试→部署→验收，逐行给 ID 与证据位置（文件/命令/记录）；覆盖核心需求与评分点。\n"
        f"4. **课程评分点→证据表**：覆盖 {_rubric_line(ctx)}；每个评分点给证据（章节/代码/测试/提交/演练）与自评；无证据标「待补」。\n"
        f"5. **一致性检查**：EVM 数字（BAC {_money(_evm(ctx).get('bac')) if _evm(ctx) else '—'}、AC {_money(_evm(ctx).get('ac')) if _evm(ctx) else '—'}、SPI {_ratio(_evm(ctx).get('spi')) if _evm(ctx) else '—'}、CPI {_ratio(_evm(ctx).get('cpi')) if _evm(ctx) else '—'}、EAC {_money(_evm(ctx).get('eac')) if _evm(ctx) else '—'}、TCPI {_tcpi(_evm(ctx)) if _evm(ctx) else '—'}）与项目档案/A03 一致；AC≥BAC 时 TCPI 写 `N/A（剩余预算≤0，无定义）`；实体/接口对齐 A05/A07 `DIFF-API`，版本 `{ver}`，术语统一；列冲突与修正建议。\n"
        f"6. **答辩 Q&A**：≥8 问（选题、范围、架构取舍、数据/事务、安全与隐私、{c['gate']}、EVM/进度、变更、不足与改进），每题给要点与证据引用。\n"
        f"7. **未验证项与风险**：如实列出未验证假设、缺口、待接入证据（{c['defect']}）、外部依赖；标「待验证/未验证」，不编造；给补齐计划与责任人。\n"
        f"8. **交付**：文档包目录、验收清单、答辩材料；变更后同步由变更流程触发；与 A08 版本/回滚、A09 运维、A10 证据对齐。"
    )
    output = (
        "- `DOC-MAP`：文档包清单 + 章节-来源映射；`TRACE-MX`：需求→设计→代码→测试→部署→验收追溯矩阵。\n"
        "- `EVIDENCE`：评分点→证据表（含状态）；`CONSIST`：EVM/实体/接口/版本/术语一致性核对。\n"
        "- `DEFENSE`：答辩 Q&A ≥8；`UNVERIFIED`：未验证项与补齐计划；证据清单与交接摘要。"
    )
    acceptance = [
        f"文档包覆盖 README/贡献指南/复现/API 文档/需求/概要/详细设计/测试/运维/用户/验收/总结（{c['docs'].split('、')[0]} 起），每类有章节与来源。",
        "章节-来源映射与追溯矩阵逐行对应到产物/文件/命令/记录；评分点证据表覆盖全部评分点并标状态。",
        f"一致性检查含 EVM（{evm_long}）、实体/接口/版本 `{ver}`/术语；AC≥BAC 时 TCPI 为 `N/A（剩余预算≤0，无定义）`；列冲突与修正。",
        f"答辩 Q&A ≥8 问且有证据引用；未验证项如实列出（含 {c['defect']} 等待接入项）并给补齐计划。",
        "只引用 A01–A10 与项目档案，不依赖下游产物；示例仅用脱敏/虚构数据。",
    ]
    constraints = [
        f"版本基线 `{ver}`、部署 {deploy}、接口 `/api` 与 A05/A07 产物一致；EVM 数字只取自项目档案/A03，不写死。",
        "每条结论/证据可追溯到文件、命令、提交或记录；无证据的标「待补/未验证」，不编造。",
        "只引用 A01–A10 与项目档案，不引用下游产物；变更后由变更流程触发同步；示例脱敏。",
    ]
    forbidden = [
        "禁止编造测试结果、EVM 数字、提交/tag/证据；禁止把未验证项写成已验证。",
        "禁止写死旧版本号或无关业务字段；禁止在正文引用下游产物。",
        "禁止用“见附件/略”代替章节-来源与追溯矩阵；禁止写入真实 PII/密钥。",
    ]
    concise_tasks = (
        f"1. **`[DOC-MAP]`+`[TRACE-MX]`** 文档包：README、贡献指南、{('评测方法与复现、' if ai else '')}API 文档、需求说明书、概要/详细设计、测试报告、运维手册、用户手册、验收报告、项目总结；章节-来源映射 + 需求→设计→代码→测试→部署→验收追溯矩阵。\n"
        f"2. **`[EVIDENCE]`+`[CONSIST]`+`[DEFENSE]`+`[UNVERIFIED]`** 评分点证据表；一致性：EVM {evm_short}（AC≥BAC 时 TCPI 写 `N/A（剩余预算≤0，无定义）`）、实体/接口/版本 `{ver}`/术语；答辩 Q&A ≥8；未验证项（含 {c['defect']}）如实列明；不引用下游产物。"
    )
    concise_output = "`DOC-MAP` 文档包/章节映射、`TRACE-MX` 追溯矩阵、`EVIDENCE` 评分点证据、`CONSIST` 一致性、`DEFENSE` 答辩 Q&A、`UNVERIFIED` 未验证项、证据清单与交接摘要。"
    concise_acceptance = [
        f"文档包覆盖 README/贡献/复现/API 文档/需求/设计/测试/运维/验收/总结；追溯矩阵与章节来源逐行可核对；评分点证据全覆盖。",
        f"一致性含 EVM（{evm_short}）且 TCPI 按 None 规则渲染；答辩 ≥8；未验证项如实；不引用下游产物。",
    ]
    concise_constraints = [
        f"版本 `{ver}`、部署 {deploy}、接口 `/api` 与 A05/A07 一致；EVM 只取项目档案/A03；只引用 A01–A10，不引用下游产物。",
        "证据可追溯；无证据标待补/未验证；示例脱敏，不写真实 PII/密钥。",
    ]
    concise_forbidden = [
        "禁止编造测试/EVM/证据、写死旧版本或无关业务字段；禁止正文引用下游 下游产物；禁止用“见附件”替代映射。",
    ]
    notes = {
        "SE-DOC": "文档包完整、章节-来源与追溯矩阵可核对、术语/版本一致。",
        "PM-COMMS": "答辩 Q&A 与验收材料面向评阅教师，重点突出、有证据。",
        "PM-QUALITY": "评分点证据表覆盖全部评分点；未验证项如实；一致性检查有冲突与修正。",
        "PM-STAKEHOLDER": "用户/验收/运维手册面向真实角色；验收清单可签署。",
        "TRACE": "需求→设计→代码→测试→部署→验收逐行可追溯；EVM/实体/接口/版本一致。",
    }
    concise_notes = {
        "SE-DOC": "文档包/映射/追溯完整。",
        "PM-COMMS": "答辩有证据。",
        "PM-QUALITY": "评分点证据全、未验证如实。",
        "PM-STAKEHOLDER": "验收/用户手册可签。",
        "TRACE": "矩阵与 EVM 一致。",
    }
    spec = {
        "role": role, "tasks": tasks, "output": output,
        "acceptance": acceptance, "constraints": constraints, "forbidden": forbidden,
        "concise_tasks": concise_tasks, "concise_output": concise_output,
        "concise_acceptance": concise_acceptance,
        "examples": _a11_example(ctx), "extended": _a11_extended(ctx),
        "rubric_notes": concise_notes if ctx.detail == "concise" else notes,
        "next_note": "A12 复用本提示词的追溯矩阵与一致性检查核对变更影响；A13 用答辩 Q&A、未验证项与评分点证据做复盘；变更后同步文档包。",
    }
    if ctx.detail == "concise":
        spec["constraints"] = concise_constraints
        spec["forbidden"] = concise_forbidden
    return compose(ctx, spec)[0]


BUILDERS = {"security": build_security, "docs": build_docs}
