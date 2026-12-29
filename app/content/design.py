# -*- coding: utf-8 -*-
"""A04–A05 提示词 Builder（阶段 2：图纸与数据库）。

A04：五图 Mermaid 为权威可渲染版；平台图纸页/导出提供 5 份 `.drawio` 可编辑副本，
校正只动布局/命名/遗漏，不改业务事实。角色、功能、模块、实体、技术栈全部来自
ctx.project / ctx.stacks，不写死业务域。
A05：表清单由实体列表推导（每个实体 1 表 + `[假设]` 辅助表），DDL/备份/事务按
ctx.project["database"] 目标方言与后端/部署栈生成；不写死 Nginx/Docker/电商表。
"""

from __future__ import annotations

import re

from .common import BuildContext, compose
from .initiation import (
    _clip,
    _has,
    _stack_key,
    acceptance_brief,
    acceptance_items,
    clean_text,
    constraint_items,
    phrase,
    project_entities,
    project_name,
    project_scope,
    project_users,
    stack_brief,
    stack_label,
    team_text,
    user_items,
)

# ---------------------------------------------------------------------------
# 领域识别与共享事实（数据驱动，不是内容模板）
# ---------------------------------------------------------------------------

_ADMIN_KEYS = ("后台", "管理", "审批", "审核", "导出", "权限", "门禁")


def _domain(ctx: BuildContext) -> str:
    """trade=订单/商品域；booking=设备/预约域；evaluation=评测/项目治理域；generic=其余。"""
    ents = project_entities(ctx)
    scope = project_scope(ctx)
    desc = clean_text(ctx.project.get("description"))
    et = "、".join(ents)
    st = "、".join(scope)
    text = f"{et}；{st}；{desc}"
    if any(k in et for k in ("订单", "商品", "库存")) or any(k in st for k in ("下单", "交易", "购物车", "支付", "售卖")):
        return "trade"
    if any(k in et for k in ("设备", "报修", "维修")) or any(k in st for k in ("设备", "报修", "借阅", "归还")):
        return "booking"
    if any(k in text for k in ("项目档案", "评分卡", "评测", "提示词", "样本库", "门禁")):
        return "evaluation"
    return "generic"


def _all_users(ctx: BuildContext) -> list[str]:
    return user_items(ctx)


def _role_kind(user: str) -> str:
    """把目标用户归为 business（业务使用者）/ governance（治理维护）/ reviewer（验收评阅）。"""
    u = clean_text(user)
    if any(k in u for k in ("评阅", "评审", "验收", "答辩")):
        return "reviewer"
    if "项目负责人" in u:
        return "governance"
    if any(k in u for k in ("指导教师", "指导老师", "课程教师", "任课教师")):
        return "reviewer"
    if any(k in u for k in ("管理员", "管理", "维护", "运维", "运营", "审核", "治理", "负责人", "工作人员", "干事", "助教", "教务")):
        return "governance"
    return "business"


def _uc_rule(ctx: BuildContext) -> str:
    """用例图角色连线规则：业务/治理/验收三类，解决“评阅教师不连业务用例”的矛盾。"""
    kinds = [(u, _role_kind(u)) for u in _all_users(ctx)]
    bus = [u for u, k in kinds if k == "business"]
    gov = [u for u, k in kinds if k == "governance"]
    rev = [u for u, k in kinds if k == "reviewer"]
    scope_text = "、".join(project_scope(ctx))
    admin_feat = any(k in scope_text for k in _ADMIN_KEYS)
    if admin_feat and not gov:
        gov = ["管理员（`[假设]`）"]
    bits = [f"业务使用者（{phrase(bus, '全体使用者')}）连各自业务用例"]
    if gov:
        bits.append(f"治理/维护角色（{'、'.join(gov)}）只连后台/审批/导出/审计/门禁/报告类用例")
    elif admin_feat:
        bits.append("范围含后台/审批类功能但未列管理员角色：`[假设]` 增补管理员并说明")
    else:
        bits.append("范围未含后台/审批/导出功能：不强行增补管理员")
    if rev:
        bits.append(f"验收/评阅角色（{'、'.join(rev)}）只连只读验收用例「查看验收报告 / 证据」，不连写操作业务用例")
    else:
        bits.append("无评阅/验收角色：不新增只读验收用例（范围含报告/导出时除外）")
    bits.append("全部范围功能均为用例，且每个用例至少被 1 个角色连接")
    return "；".join(bits)


def _uc_short(ctx: BuildContext) -> str:
    kinds = {_role_kind(u) for u in _all_users(ctx)}
    if "reviewer" in kinds and "governance" in kinds:
        return "治理角色连后台/审批/导出/报告类用例，验收/评阅角色只连只读验收用例，不连写操作业务用例"
    if "governance" in kinds:
        return "治理角色连后台/审批/导出/报告类用例，业务角色连业务用例"
    if "reviewer" in kinds:
        return "验收/评阅角色只连只读验收用例，不连写操作业务用例"
    return "业务角色按职责连各自用例"


# --- 功能模块动态归组 -------------------------------------------------------

_MODULE_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("评测与质量", ("评测", "评分", "样本", "基线", "校验", "门禁", "测试", "质量", "指标", "检查")),
    ("赛事与报名", ("赛事", "比赛", "报名", "参赛", "赛程", "运动员")),
    ("成绩与排名", ("成绩", "积分", "排名", "名次")),
    ("图书与流转", ("图书", "书籍", "漂流", "交换")),
    ("交易与订单", ("商品", "订单", "下单", "交易", "库存", "支付", "购物车", "购买", "售卖", "拍卖", "二手")),
    ("预约与设备", ("预约", "设备", "借阅", "归还", "报修", "维修", "时段", "场地", "座位")),
    ("消息与通知", ("消息", "通知", "提醒", "推送", "站内信", "邮件", "短信")),
    ("评价与信用", ("评价", "信用")),
    ("变更与反馈", ("变更", "反馈", "闭环", "版本", "迭代", "复盘")),
    ("模型与执行", ("模型", "执行", "对照", "推理", "调用", "AI")),
    ("检索与推荐", ("搜索", "筛选", "检索", "推荐", "分类")),
    ("数据与统计", ("统计", "报表", "数据", "分析", "看板")),
    ("基础信息", ("高校", "基础信息", "信息管理")),
    ("内容与文档", ("模板", "内容", "文档", "教程", "指南", "手册", "发布", "公告")),
    ("管理后台", ("后台", "管理", "审批", "审核", "运营", "导出")),
    ("用户与权限", ("用户", "登录", "注册", "权限", "角色", "账号", "认证", "鉴权")),
]


def _module_plan(ctx: BuildContext) -> list[tuple[str, list[str]]]:
    """按范围关键词把功能归组；每组 ≤5，超出拆 `（续）`；保持首次出现顺序。"""
    scope_items = project_scope(ctx)
    if not scope_items:
        return [("核心业务", ["核心业务（`[假设]`）"])]
    groups: dict[str, list[str]] = {}
    order: list[str] = []
    for feat in scope_items:
        name = "核心业务"
        for mod, keys in _MODULE_RULES:
            if any(k in feat for k in keys):
                name = mod
                break
        if name not in groups:
            groups[name] = []
            order.append(name)
        groups[name].append(feat)
    plan: list[tuple[str, list[str]]] = []
    for mod in order:
        items = groups[mod]
        while len(items) > 5:
            plan.append((mod, items[:5]))
            items = items[5:]
            mod = f"{mod}（续）"
        plan.append((mod, items))
    return plan


def _module_text(ctx: BuildContext) -> str:
    plan = _module_plan(ctx)
    return "；".join(f"{mod}（{'、'.join(items)}）" for mod, items in plan)


def _er_hints(ctx: BuildContext) -> str:
    ents = project_entities(ctx)
    if not ents:
        return "范围/实体为空：按 `[假设]` 给 2–3 个实体（用户 / 业务记录 / 操作日志）；用户 1—N 业务记录；全部标 `[假设]`"
    dom = _domain(ctx)
    if dom == "trade":
        return (
            "用户 1—N 商品（发布）、订单（买/卖）、评价、消息；商品 1—0..1 有效订单（按业务唯一规则，`||--o|`）；"
            "订单 1—N 评价（`order_id+reviewer_id` 唯一）；用户 1—N 消息（发送/接收）"
        )
    if dom == "booking":
        return "用户 1—N 预约、报修；设备 1—N 预约、报修；预约 1—0..1 归还登记；报修 1—0..1 维修处理（`[假设]`）；设备借用状态用 status 表达"
    est = "、".join(ents)
    hints: list[str] = []
    if any("项目档案" in e for e in ents):
        others = [e for e in ents if "项目档案" not in e and "反馈" not in e]
        tail = f"；项目档案 1—N {'、'.join(others)}（按归属）" if others else ""
        fb = "项目档案 1—N 反馈（提交/处理）" if any("反馈" in e for e in ents) else ""
        hints.append(f"用户/操作者 1—N 项目档案（创建/负责）" + (f"；{fb}" if fb else "") + tail)
    if any("图书" in e for e in ents):
        hints.append("用户 1—N 图书（发布）；图书 1—N 预约记录；用户 1—N 预约记录（发起）；用户 1—N 站内消息（发送/接收）")
    if any("赛事" in e for e in ents):
        hints.append("高校 1—N 赛事；赛事 1—N 报名；用户 1—N 报名；报名 1—0..1 比赛成绩；赛事 1—N 积分排名；赛事 1—N 公告")
    if hints:
        return "；".join(hints) + "；其余实体按语义补 1—N 关系，多对多必须拆关联实体；不臆造未声明的唯一约束"
    return (
        "按实体语义推导：用户/操作者 1—N 业务实体（创建/提交/负责）；主实体 1—N 从属记录（明细/反馈/状态变更）；"
        "多对多必须拆关联实体；每个实体至少 1 个 PK 与必要 FK/UK；不臆造未声明的唯一约束"
    )


# ---------------------------------------------------------------------------
# A04 图纸生成 Agent
# ---------------------------------------------------------------------------


def build_diagrams(ctx: BuildContext) -> str:
    scope_items = project_scope(ctx)
    ents = project_entities(ctx)
    scope = phrase(scope_items, "项目核心范围（未填写，按项目名称与背景推导并标 `[假设]`）")
    entities = phrase(ents, "用户 / 业务记录 / 操作日志（未填写，按项目名称与背景推导并标 `[假设]`）")
    users = phrase(_all_users(ctx), "用户（`[假设]`）")
    front = stack_label(ctx, "frontend_stack")
    back = stack_label(ctx, "backend_stack")
    db = stack_label(ctx, "database")
    dep = stack_label(ctx, "deployment")
    stacks = f"前端 {front}；后端 {back}；数据库 {db}；部署 {dep}"
    er_hints = _er_hints(ctx)
    uc_rule = _uc_rule(ctx)
    uc_short = _uc_short(ctx)
    module_text = _module_text(ctx)
    f1 = _clip(scope_items[0], 24) if scope_items else "登录与业务提交（`[假设]`）"
    user_list = _all_users(ctx)
    u1 = user_list[0] if user_list else "用户（`[假设]`）"

    role = (
        "你是系统分析师与可视化架构师，依 UML 2.5、C4 与 Mermaid/Draw.io 规范，"
        "把需求、实体与栈转成 5 张一致、可渲染、可追溯的图；只做图。"
    )

    tasks = f"""1. **`DRAW-SRC`/`LEGEND` 口径**：五图固定：D1 `flowchart LR`→`01-用例图.drawio`；D2 `flowchart TB`→`02-功能模块图.drawio`；D3 `flowchart TB`→`03-系统架构图.drawio`；D4 `sequenceDiagram`→`04-顺序图.drawio`；D5 `erDiagram`→`05-概念ER图.drawio`。Mermaid 权威；平台 5 份 `.drawio` 为可编辑副本，校正只动布局/命名/遗漏。
2. **`UC-D` 用例图**：`flowchart LR`+subgraph 边界+`classDef/class`；角色「{users}」保留括号；{uc_rule}；范围「{scope}」全为用例 +「登录 / 鉴权」；`include`/`extend` 仅真实复用。
3. **`MOD-D` 模块图**：`flowchart TB` 根→模块→功能；{module_text}；每组 ≤5，超出拆 `（续）`。
4. **`ARC-D` 架构图**：`flowchart TB` 四层：表现层（{front}）→接入与安全（鉴权/校验/脱敏/审计）→应用层（{back}+业务模块）→数据与基础设施（{db}；{dep}；日志/备份）；不出现未声明组件。
5. **`SEQ-D` 顺序图**：`sequenceDiagram`+`autonumber`；场景「{f1}」：{u1}→前端（{front}）→后端（{back}）→业务服务→{db}→日志/审计；含鉴权/校验、`alt` 成功/异常、脱敏 `Note`。
6. **`ER-D` 概念 ER**：`erDiagram`；实体取「{entities}」全部（原名，括号/斜杠加引号）；属性英文 snake_case 标 `PK/FK/UK`；基数：{er_hints}；未匹配实体补 `id/name/status/created_at` 注“需校准”。
7. **`LEGEND` 对照**：图例；ID 对照（图↔REQ/UC/实体/表/接口）；核 A02/A03/A05，冲突列待确认。
8. **`DRAW-SRC` 精修与交接**：5 份 `.drawio` 清单与导入；逐图校正（节点/连线/布局/命名）；只动布局/命名/遗漏；交接 A05–A08/A11 与 `[假设]`。"""

    output = """按 9 节输出，每图给完整 Mermaid（含首行声明）：
1. 口径：5 图 key/文件名/首行/图号；Mermaid 权威、`.drawio` 副本。
2. `UC-D`：`flowchart LR`+subgraph+classDef/class+REQ/UC 对照。
3. `MOD-D`：`flowchart TB`+归组表+≤5 校验。
4. `ARC-D`：四层+审计/备份/脱敏+栈检查。
5. `SEQ-D`：`autonumber`+alt+脱敏 Note+接口对照。
6. `ER-D`：`erDiagram` 全部实体+属性+PK/FK/UK+基数+A05 对照。
7. `LEGEND`：图例+ID 对照+一致性。
8. `DRAW-SRC`：5 份副本清单+校正+导入导出。
9. 校验与交接：语法/覆盖/一致性/脱敏；交 A05–A08/A11 与 `[假设]`。"""

    concise_tasks = f"""给 5 张完整 Mermaid：D1 用例图（`flowchart LR`，角色「{users}」分类连线 + 范围「{scope}」+ 登录/鉴权）、D2 模块图（`flowchart TB` 归组，每组 ≤5）、D3 架构图（四层，只取「{stacks}」）、D4 顺序图（`autonumber`，场景「{f1}」，alt/异常/脱敏日志）、D5 概念 ER（全部实体「{entities}」）；附 5 份 `.drawio` 可编辑副本校正清单、`LEGEND` 对照与校验、A05–A11 交接；标 `[SE-REQ][SE-HLD][SE-DLD][DIAGRAM][TRACE][STACK]`；空范围/实体 `[假设]`，无真实 PII。"""
    concise_output = """输出 8 节：1) 口径/文件名/图号（Mermaid 权威，`.drawio` 可编辑副本）；2–6) `UC-D`/`MOD-D`/`ARC-D`/`SEQ-D`/`ER-D`（完整 Mermaid）；7) `LEGEND` 对照；8) `DRAW-SRC` 校正清单+校验与交接。"""

    examples = _diagram_example(ctx)

    extended = [
        "逐图渲染自检：每段 Mermaid 粘到 Mermaid Live 或本地 v11；`flowchart` 节点文本含括号/斜杠/引号时用双引号包裹；`erDiagram` 中文实体名合法、属性名用英文；`sequenceDiagram` 消息不含未转义分号。",
        f"覆盖核对：全部角色「{users}」、范围功能「{scope}」、实体「{entities}」在图中出现；对照 A02 的 REQ/UC 与 A03 的 WBS/模块边界，缺失或多余项列“待确认”。",
        f"技术栈核对：架构图/顺序图只出现「{stacks}」中的技术；不出现未声明缓存/消息队列/微服务/集群；部署层与「{dep}」一致。",
        "业务事实核对：状态机与业务唯一约束与 A05 数据字典一致；ER 基数与 A05 外键/唯一约束一致，不把一对多画成多对多。",
        "DrawIO 可编辑副本校正：打开平台图纸页/导出的 5 份 `.drawio` 核对节点/连线/布局；只改布局/命名/遗漏；与 Mermaid 冲突时以 Mermaid 为准并记入 `LEGEND`。",
        "脱敏与交付：图中无真实姓名/手机号/学号/邮箱/密钥；导出 PNG/SVG 与答辩截图前复核；文件名/图标题/图号与文档引用一致。",
        "与 A05/A07 一致性：ER 实体/属性/关系与 A05 物理表/字段/外键对照；顺序图消息与 A07 接口路径/方法对照；差异写入交接。",
    ]

    rubric_notes = {
        "SE-REQ": "用例图覆盖 STK/REQ/UC。",
        "SE-HLD": "模块/架构分层与边界、栈一致。",
        "SE-DLD": "ER/顺序细化到属性、基数、异常。",
        "DIAGRAM": "5 图可渲染；`.drawio` 清单/文件名齐。",
        "TRACE": "LEGEND 含 ID 与 REQ/UC/实体/表/接口对照。",
        "STACK": "只用声明栈；数据库与 A05 一致。",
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
            "5 张图完整 Mermaid（首行声明正确）+ 5 个 `.drawio` 文件名；角色/范围/实体/栈全覆盖；验收只连只读验收用例、模块每组 ≤5、架构四层无未声明中间件、顺序含 `autonumber`/alt/脱敏 `Note`、ER 覆盖全部实体+PK/FK/UK+基数。",
            "`LEGEND` 与 `DRAW-SRC` 校正清单齐全；冲突列待确认；校验、A05–A11 交接与 `[假设]`；无真实 PII/占位符。",
        ],
        "acceptance": [
            "5 图给完整可渲染 Mermaid（首行 `flowchart LR`/`flowchart TB`/`sequenceDiagram`/`erDiagram`）+固定 5 个 `.drawio` 文件名；用例覆盖第 2 节全部角色与范围+「登录 / 鉴权」，模块每组 ≤5，架构四层只用第 2 节栈；顺序含 `autonumber`/`alt`/脱敏 `Note`；ER 覆盖全部实体+PK/FK/UK+基数。",
            "`LEGEND`/`DRAW-SRC` 齐全；校验覆盖渲染/覆盖/一致性/脱敏；交接 A05–A11 与 `[假设]`。",
        ],
        "constraints": [
            "Mermaid 为权威版；`.drawio` 为平台图纸页/导出的副本，校正只动布局/命名/遗漏，冲突以 Mermaid 为准。",
            "角色/功能/实体/栈严格取自第 2 节，不自造；验收/评阅角色不连写业务用例；模块每组 ≤5；ER 覆盖全部实体且基数一致；图中无真实 PII。",
        ],
        "forbidden": [
            f"不得引入第 2 节栈之外组件（缓存/消息队列/微服务/K8s）；不得把「{dep}」写成集群或云托管。",
            "不得改动角色/实体/状态机/业务事实；不得删减范围功能或把 P2 画成必做；不得截断/替换 ER 实体。",
            "不得只给文字/截图占位；每图给完整源码；空实体兜底标 `[假设]` 并用「用户 / 业务记录 / 操作日志」。",
        ],
    }
    return compose(ctx, spec)[0]


def _diagram_example(ctx: BuildContext) -> str:
    """详尽档示例：用本项目首批角色/功能/实体构造小型用例图 + 对照行 + 校正行。"""
    name = project_name(ctx)
    user_list = _all_users(ctx)
    scope_items = project_scope(ctx)
    ents = project_entities(ctx)
    kinds = [(u, _role_kind(u)) for u in user_list]
    bus = [u for u, k in kinds if k == "business"] or user_list[:1]
    gov = [u for u, k in kinds if k == "governance"]
    rev = [u for u, k in kinds if k == "reviewer"]
    u1 = bus[0] if bus else "用户（`[假设]`）"
    u2 = gov[0] if gov else (rev[0] if rev else (user_list[1] if len(user_list) > 1 else "管理员（`[假设]`）"))
    f1 = scope_items[0] if scope_items else "核心业务（`[假设]`）"
    f2 = scope_items[1] if len(scope_items) > 1 else "业务处理（`[假设]`）"
    e1 = ents[0] if ents else "用户"
    e2 = ents[1] if len(ents) > 1 else "业务记录"
    f1_label = f1.replace('"', "'")
    f2_label = f2.replace('"', "'")
    u1_label = u1.replace('"', "'")
    u2_label = u2.replace('"', "'")
    e1_label = e1.replace('"', "'")
    e2_label = e2.replace('"', "'")
    er = (
        "erDiagram\n"
        f'  "{e1_label}" ||--o{{ "{e2_label}" : "关联"\n'
        f'  "{e1_label}" {{\n    bigint id PK\n    varchar name\n  }}'
    )
    return f"""**示例片段（以「{name}」为背景，仅示意源码组织与校正粒度；其余图按第 2 节事实补全）**

`UC-D` 节选（完整文件须为 `flowchart LR`，此处仅示意结构）：
```mermaid
flowchart LR
  subgraph SYS["系统边界：{name}"]
    {("R1")}(["{u1_label}"])
    {("R2")}(["{u2_label}"])
    U1["{f1_label}"]
    U2["{f2_label}"]
    AUTH["登录 / 鉴权"]
  end
  R1 --> U1
  R1 --> U2
  R1 --> AUTH
  R2 --> U2
  classDef actor fill:#e8f1ff,stroke:#3b82f6,color:#1e3a8a
  classDef usecase fill:#f0fdf4,stroke:#16a34a,color:#14532d
  class R1,R2 actor
  class U1,U2,AUTH usecase
```

`LEGEND` 与校正清单节选：
| 图 | 图元/ID | 对应 REQ/UC/表 | 一致性结论 |
| --- | --- | --- | --- |
| 图 1 UC-D | R1、R2、U1、AUTH | REQ-01、UC-01、{f1_label} | 覆盖范围功能；登录为公共 include；角色按第 2 节分类连线 |
| 图 5 ER-D | {e1_label}、{e2_label} | A05 表 `{e1} 对应表`、`{e2} 对应表` | 基数与 A05 外键一致（`[假设]` 待 A05 回填） |

| 图 | 可编辑副本 | 节点校正 | 连线校正 | 布局/命名校正 |
| --- | --- | --- | --- | --- |
| 图 1 用例图 | `01-用例图.drawio` | 若缺「登录 / 鉴权」补 1 个用例节点；检查角色节点是否齐全 | 按第 2 节角色分类核对连线，验收/评阅角色不连写操作业务用例 | 角色左列、用例右列；用例名与范围项逐字一致 |
| 图 5 概念 ER | `05-概念ER图.drawio` | 全部实体保留原名，属性补 PK/FK/UK | 核对 `{e1_label}→{e2_label}` 基数与连线方向 | 属性 snake_case；避免连线交叉 |

ER 片段（仅示意属性写法，完整实体/属性清单见第 6 节）：
```mermaid
{er}
```"""


# ---------------------------------------------------------------------------
# A05 数据库 Agent
# ---------------------------------------------------------------------------


def _dialect(ctx: BuildContext) -> dict[str, str]:
    raw = clean_text(ctx.project.get("database")).lower()
    nice = clean_text((ctx.stacks or {}).get("database")) or "目标数据库"
    joined = f"{raw} {nice.lower()}"
    if "postgres" in joined or "pgsql" in joined:
        return {
            "key": "postgres",
            "name": nice if "postgres" in nice.lower() else "PostgreSQL 16",
            "ddl": "BIGINT GENERATED BY DEFAULT AS IDENTITY、TIMESTAMPTZ、NUMERIC(10,2)、COMMENT ON TABLE/COLUMN、部分唯一索引与表达式索引",
            "explain": "EXPLAIN (ANALYZE, BUFFERS)",
            "lock": "条件更新 `UPDATE ... WHERE 状态=?` 或 `SELECT ... FOR UPDATE`（按业务唯一与并发场景）",
            "isolation": "READ COMMITTED（默认）；关键状态流转用条件更新 + 唯一索引兜底，避免长事务与锁升级",
            "search": "前缀/模糊搜索（`ILIKE` 或 `LIKE 'x%'`）；数据量小可不建 GIN/pg_trgm；避免 `SELECT *`",
            "unique": "部分唯一索引（`WHERE 状态有效`）或唯一约束实现业务唯一；幂等键唯一索引",
            "backup": "`pg_dump -Fc` 逻辑备份 + `pg_restore` 到临时库校验；迁移前做快照/备份点",
            "mig": "每个迁移文件单事务；`CREATE INDEX CONCURRENTLY` 需在事务外（演示数据可接受普通 CREATE INDEX）",
        }
    if "mysql" in joined or "maria" in joined:
        return {
            "key": "mysql",
            "name": nice if "mysql" in nice.lower() else "MySQL 8.0",
            "ddl": "BIGINT UNSIGNED AUTO_INCREMENT、DATETIME(3)、DECIMAL(10,2)、ENGINE=InnoDB DEFAULT CHARSET=utf8mb4、COMMENT、CHECK（8.0.16+ 生效）",
            "explain": "EXPLAIN ANALYZE",
            "lock": "`SELECT ... FOR UPDATE` 或条件更新 `UPDATE ... WHERE 状态=?`（注意索引与行锁范围）",
            "isolation": "REPEATABLE READ（InnoDB 默认）；业务唯一索引 + 条件更新兜底，避免间隙锁死锁",
            "search": "`LIKE '%关键词%'` 无法走 B+Tree；数据量小可接受，或用前缀索引/FULLTEXT；避免 `SELECT *`",
            "unique": "生成列唯一索引（`CASE WHEN 状态有效 THEN 业务键 ELSE NULL END`）或唯一约束实现业务唯一；幂等键唯一索引",
            "backup": "`mysqldump --single-transaction --routines` 备份 + 还原到临时库校验；迁移前快照",
            "mig": "DDL 隐式提交，先在备份后执行；大表加索引用 `ALGORITHM=INPLACE, LOCK=NONE`（演示数据可忽略）",
        }
    if "sqlite" in joined:
        return {
            "key": "sqlite",
            "name": nice if "sqlite" in nice.lower() else "SQLite 3",
            "ddl": "INTEGER PRIMARY KEY AUTOINCREMENT、TEXT、NUMERIC(10,2)、CHECK、FOREIGN KEY；每连接 `PRAGMA foreign_keys=ON`、`journal_mode=WAL`",
            "explain": "EXPLAIN QUERY PLAN",
            "lock": "`BEGIN IMMEDIATE` 串行写；条件更新 `UPDATE ... WHERE 状态=?`；唯一索引兜底",
            "isolation": "单写者串行（WAL 下读写并发）；写事务用 `BEGIN IMMEDIATE`，避免长事务",
            "search": "前缀 `LIKE` 可用索引，前后模糊走全表；数据量小可接受；FTS5 可选",
            "unique": "部分唯一索引（`CREATE UNIQUE INDEX ... WHERE 状态有效`）或唯一约束/触发器实现业务唯一；幂等键唯一",
            "backup": "`sqlite3.Connection.backup()` 在线备份 + `PRAGMA integrity_check`（或停写复制数据库文件与 WAL）；迁移前备份",
            "mig": "SQLite 的 ALTER TABLE 能力有限：新增列/重建表须在事务内完成并校验行数；版本化 SQL 脚本按序执行",
        }
    return {
        "key": "generic",
        "name": nice,
        "ddl": "按目标数据库语法给主键、外键、唯一、CHECK、索引与注释；无方言细节时先声明假设",
        "explain": "EXPLAIN / 执行计划（按目标库调整）",
        "lock": "条件更新或 `SELECT ... FOR UPDATE`（按目标库能力调整）",
        "isolation": "默认隔离级别 + 条件更新/唯一索引兜底",
        "search": "按目标库选择前缀索引或全文索引；避免 `SELECT *`",
        "unique": "用唯一索引（含条件唯一）保证业务唯一与幂等",
        "backup": "迁移前逻辑备份并校验可恢复",
        "mig": "版本化脚本 + 事务（若支持）+ 回滚脚本",
    }


_TABLE_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("项目档案", "项目"), "projects"),
    (("反馈",), "feedbacks"),
    (("项目档案",), "projects"),
    (("提示词模板", "模板"), "prompt_templates"),
    (("提示词版本",), "prompt_versions"),
    (("评测样本",), "eval_cases"),
    (("样本",), "samples"),
    (("评测运行",), "eval_runs"),
    (("执行记录", "运行记录"), "executions"),
    (("评分卡",), "scorecards"),
    (("评分项",), "rubric_items"),
    (("缺陷单", "缺陷"), "defects"),
    (("模型凭据", "凭据", "密钥"), "provider_keys"),
    (("评测报告",), "eval_reports"),
    (("变更单", "变更"), "change_requests"),
    (("反馈",), "feedbacks"),
    (("用户", "账号", "成员"), "users"),
    (("商品",), "products"),
    (("订单",), "orders"),
    (("评价",), "reviews"),
    (("消息", "站内信"), "messages"),
    (("分类",), "categories"),
    (("设备",), "devices"),
    (("预约",), "reservations"),
    (("报修", "维修"), "repairs"),
    (("图书", "书籍"), "books"),
    (("高校", "学校"), "universities"),
    (("成绩",), "match_results"),
    (("赛事", "比赛"), "events"),
    (("报名",), "registrations"),
    (("积分", "排名"), "rankings"),
    (("公告",), "announcements"),
    (("审计", "操作日志"), "audit_logs"),
    (("附件", "文件"), "attachments"),
)


def _table_for(entity: str) -> tuple[str, str]:
    text = clean_text(entity)
    for keys, table in _TABLE_RULES:
        if any(k in text for k in keys):
            return table, ""
    return "", "未匹配内置映射：由 AI 命名英文 snake_case 表名并标 `[假设]`"


def _table_plan(ctx: BuildContext) -> tuple[list[tuple[str, str, str]], str]:
    """按实体推导表清单（每个实体 1 表 + `[假设]` 辅助表），返回 ([(实体, 表, 说明)], 总说明)。"""
    ents = project_entities(ctx)
    if not ents:
        return (
            [("用户（`[假设]`）", "users", "辅助表：账号/操作者"), ("业务记录（`[假设]`）", "business_records", "主业务表"), ("操作日志（`[假设]`）", "audit_logs", "辅助表：审计")],
            "实体为空：先给 `[假设]` 兜底表 users / business_records / audit_logs，落地前与 A02 确认",
        )
    rows: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for entity in ents:
        table, note = _table_for(entity)
        if not table:
            table = f"t_{len(rows) + 1}"
        if table in seen:
            continue
        seen.add(table)
        rows.append((entity, table, note))
    extra: list[str] = []
    if "users" not in seen:
        seen.add("users")
        rows.append(("用户/操作者（`[假设]`）", "users", "辅助表：账号/操作者；按项目是否需要登录/权限决定"))
        extra.append("users")
    est = "、".join(ents)
    if "商品" in est and "categories" not in seen and _domain(ctx) == "trade":
        seen.add("categories")
        rows.append(("分类（`[假设]`）", "categories", "可选辅助表：分类/标签"))
        extra.append("categories")
    if "audit_logs" not in seen:
        seen.add("audit_logs")
        rows.append(("审计日志（`[假设]`）", "audit_logs", "辅助表：操作/执行留痕"))
        extra.append("audit_logs")
    note = "`[假设]` 辅助表：" + "/".join(extra) if extra else "全部表均由实体映射"
    return rows, note


def _table_text(rows: list[tuple[str, str, str]]) -> str:
    bits = []
    for entity, table, note in rows:
        short = re.sub(r"[（(][^）)]*[）)]", "", entity).strip() or entity
        label = _clip(short, 14)
        bits.append(f"{table}（{label}）" if table.startswith("t_") else f"`{table}`（{label}）")
    return "、".join(bits)


def _biz_rules(ctx: BuildContext) -> list[str]:
    """按实体/范围动态推导业务唯一与幂等规则（不写死电商）。"""
    ents = project_entities(ctx)
    est = "、".join(ents)
    dom = _domain(ctx)
    rules: list[str] = []
    if dom == "trade" or ("订单" in est and "商品" in est):
        rules.append("同一商品仅一个有效订单（部分唯一索引 `WHERE status IN ('pending','confirmed')`，MySQL 用生成列唯一索引）")
        if "评价" in est:
            rules.append("同一订单同一评价人唯一（`order_id+reviewer_id`）")
    if dom == "booking":
        rules.append("同一设备同一时段不重叠（唯一约束/事务校验 + 条件更新）；预约号唯一")
    if "项目档案" in est:
        rules.append("项目档案编号唯一；反馈必须关联 `project_id`（`ON DELETE CASCADE` 或按留存策略）")
    if "评分卡" in est:
        rules.append("评分卡版本唯一（`project_id+version` 或 `scorecard_code`）")
    if "样本" in est:
        rules.append("评测样本与工序覆盖唯一（`project_id+stage+sample_id`）；样本编号唯一")
    if "执行记录" in est:
        rules.append("执行记录幂等键唯一（`run_id`/`idempotency_key`），重复提交返回原记录")
    if "变更" in est:
        rules.append("变更单编号唯一；同一反馈/项目可关联多条变更单（1—N）")
    if "报名" in est:
        rules.append("同一用户对同一赛事仅 1 次有效报名；报名编号唯一")
    if "成绩" in est:
        rules.append("同一报名/选手同一项目仅 1 条有效成绩")
    if "图书" in est or ("预约" in est and dom != "booking"):
        rules.append("同一图书/资源同一时段仅 1 条有效预约；预约编号唯一")
    if "预约" in est and dom == "generic":
        rules.append("同一用户同一时段预约幂等（幂等键 + 唯一约束）；预约编号唯一")
    rules.append("提交/执行/变更类接口幂等键唯一")
    rules.append("业务编号唯一；状态枚举 CHECK；外键 ON DELETE 按业务选 RESTRICT/SET NULL/CASCADE")
    return rules


def _biz_short(ctx: BuildContext) -> str:
    est = "、".join(project_entities(ctx))
    if "项目档案" in est and "评测样本" in est:
        # 避免把整条规则截断成半句；保留最关键的归属/唯一/幂等约束
        return "项目档案编号唯一；反馈/样本/执行/变更均关联 `project_id`；样本覆盖与 `run_id` 幂等唯一"
    return _clip("；".join(_biz_rules(ctx)[:2]), 80)


def _states(ctx: BuildContext) -> str:
    dom = _domain(ctx)
    if dom == "trade":
        return (
            "商品 `on_sale→locked→sold/off_shelf`；订单 `pending→confirmed→completed/cancelled`（单件交易，唯一有效订单）；"
            "评价 1–5 星且 `order_id+reviewer_id` 唯一；用户 `active/banned`；消息以 `read_at` 判已读/未读"
        )
    if dom == "booking":
        return (
            "预约 `pending→approved→rejected/cancelled/returned`；设备 `available/reserved/in_use/maintenance`；"
            "报修 `open→in_progress→resolved`；用户 `active/banned`；审批/归还留痕用 `audit_logs`（`[假设]`）"
        )
    ents = project_entities(ctx)
    est = "、".join(ents)
    if not ents:
        return "范围/实体为空：按 `[假设]` 业务给出用户 `active/banned` 与业务记录 `pending→confirmed→completed/cancelled`；所有枚举值标 `[假设]` 待 A02 确认"
    bits: list[str] = []
    if "项目档案" in est:
        bits.append("项目档案 `draft→active→archived`")
    if "反馈" in est:
        bits.append("反馈 `open→triaged→resolved/closed`")
    if "评分卡" in est:
        bits.append("评分卡 `draft→published→archived`")
    if "样本" in est:
        bits.append("样本 `active→retired`")
    if "执行记录" in est:
        bits.append("执行记录 `queued→running→succeeded/failed`")
    if "变更" in est:
        bits.append("变更单 `open→approved/rejected→resolved`")
    if "报名" in est:
        bits.append("报名 `pending→confirmed→cancelled`")
    if "图书" in est:
        bits.append("图书 `available→reserved→exchanged/off_shelf`")
    if "公告" in est:
        bits.append("公告 `draft→published→archived`")
    if not bits:
        bits.append(f"按「{'、'.join(ents[:3])}」的业务给出状态枚举")
    bits.append("用户/账号 `active/banned`")
    return "；".join(bits) + "（均为 `[假设]`，按 A02 状态机校准）"


def _queries(ctx: BuildContext) -> str:
    dom = _domain(ctx)
    if dom == "trade":
        return "商品列表（分类/关键词/价格/分页）、详情、买家/卖家订单、会话消息、评价列表、后台导出/统计"
    if dom == "booking":
        return "设备列表（实验室/状态/时段）、我的预约、审批待办、报修列表、后台统计/导出"
    ents = project_entities(ctx)
    scope = project_scope(ctx)
    if ents:
        e1 = ents[0]
        e2 = ents[1] if len(ents) > 1 else ents[0]
        f1 = f"「{_clip(scope[0], 16)}」" if scope else f"「{_clip(e1, 16)}」"
        return f"{f1}列表/详情与筛选、「{_clip(e2, 16)}」查询统计、角色/时间检索、后台管理与导出"
    return "业务记录列表/详情、我的记录、后台管理/导出（均为 `[假设]`，按 A02 确认）"


def _tx_scenes(ctx: BuildContext) -> str:
    dom = _domain(ctx)
    if dom == "trade":
        return "下单锁定→订单→消息→审计；评价提交；后台导出"
    if dom == "booking":
        return "预约锁定→审批→归还；报修；后台导出"
    ents = project_entities(ctx)
    scope = project_scope(ctx)
    est = "、".join(ents)
    bits: list[str] = []
    if "项目档案" in est or "反馈" in est:
        bits.append("项目档案创建/更新与反馈处理")
    if "评分卡" in est or "样本" in est:
        bits.append("评分卡发布/样本导入与版本切换")
    if "执行记录" in est:
        bits.append("执行记录幂等落库（同 `run_id` 重复提交返原记录）")
    if "报名" in est:
        bits.append("报名提交与名额并发控制")
    if "预约" in est:
        bits.append("预约提交与时段冲突")
    if scope:
        bits.append(f"「{_clip(scope[0], 16)}」主流程写入")
    else:
        bits.append("主实体写入与状态流转")
    bits.append("后台批量/导出")
    return "；".join(bits[:4])


def _sqlite_runtime_note(ctx: BuildContext) -> str:
    bkey = _stack_key(ctx, "backend_stack")
    dep = stack_label(ctx, "deployment")
    if bkey == "stdlib":
        return (
            f"运行栈为 Python 标准库 + SQLite 本地文件（{dep}）：用 `sqlite3` 直接执行版本化 SQL（无 ORM/迁移框架），"
            "每连接 `PRAGMA foreign_keys=ON`、`journal_mode=WAL`；备份用 `sqlite3.Connection.backup()` 或停写复制数据库文件；"
            "只监听本机/受控地址，无独立数据库服务、无需 Nginx/Docker。"
        )
    return (
        f"SQLite 本地文件库（后端 {stack_label(ctx, 'backend_stack')}；{dep}）：无独立数据库服务；"
        "每连接 `PRAGMA foreign_keys=ON`、`journal_mode=WAL`；备份用 `sqlite3.Connection.backup()` 或停写复制文件；不要求 Nginx/Docker。"
    )


def build_database(ctx: BuildContext) -> str:
    scope_items = project_scope(ctx)
    ents = project_entities(ctx)
    scope = phrase(scope_items, "项目核心范围（未填写，按项目名称与背景推导并标 `[假设]`）")
    entities = phrase(ents, "用户 / 业务记录 / 操作日志（未填写，按项目名称与背景推导并标 `[假设]`）")
    d = _dialect(ctx)
    # 提示词内用短库名（如 SQLite 3），完整说明只在上下文技术栈出现，避免重复占预算。
    db = {"sqlite": "SQLite 3", "mysql": "MySQL 8.0", "postgres": "PostgreSQL 16"}.get(d["key"], d["name"])
    rows, table_note = _table_plan(ctx)
    table_text = _table_text(rows)
    table_md = "；".join(f"`{t}`" for _, t, _ in rows)
    table_names = "、".join(f"`{t}`" for _, t, _ in rows)
    states = _states(ctx)
    queries = _queries(ctx)
    tx_scenes = _tx_scenes(ctx)
    biz_short = _biz_short(ctx)
    team, planned, elapsed, pct = team_text(ctx)
    raw_db = clean_text(ctx.project.get("database")) or "—"
    back = stack_label(ctx, "backend_stack")
    dep = stack_label(ctx, "deployment")
    ddl_scope = {
        "mysql": "字符集/引擎/时区",
        "postgres": "注释/时区",
        "sqlite": "SQLite 约束（无独立引擎/字符集；注释用 SQL 注释或数据字典替代）",
        "generic": "注释/时区",
    }.get(d["key"], "注释/时区")
    sqlite_note = _sqlite_runtime_note(ctx) if d["key"] == "sqlite" else ""
    stack_guard = (
        "SQLite 场景用 `sqlite3`/版本化 SQL 脚本，不引入 ORM/迁移框架，不要求 Nginx/Docker/独立数据库服务"
        if d["key"] == "sqlite"
        else "不引入目标库之外的数据库/ORM/迁移框架"
    )

    extra_rows = [
        ("数据表清单（实体→表）", f"{table_text}；{table_note}"),
    ]

    role = (
        "你是数据库架构师/DBA，按关系数据库理论、目标方言与等保 2.0/个保法，"
        "输出可执行 DDL、字典、索引、事务、迁移回滚与测试；只做数据库层。"
    )

    tasks = f"""1. **`ER-P` 物理 ER 与数据字典**：按第 2 节表清单/实体建表；逐表字段/类型/约束/默认/枚举/敏感/脱敏/来源；物理 `erDiagram`（PK/FK/UK+基数，覆盖全部实体表）；状态：{states}。
2. **`DDL`**：按「{db}」给可执行脚本（PK/FK/UNIQUE/CHECK/索引/注释）；业务唯一：{biz_short}；敏感字段密文+哈希+掩码，禁明文入日志/导出。
3. **`IDX`**：按查询（{queries}）给索引（列/类型/最左前缀/选择性/理由）；2–3 条慢查询+`{d['explain']}`+优化对比；分页/排序/模糊（{d['search']}）；阈值 200 ms `[假设]`。
4. **`NORM`**：逐表 1NF–3NF/BCNF；冗余反范式理由与一致性；不做无理由宽表。
5. **`TX`**：核心事务（{tx_scenes}）给边界/隔离（{d['isolation']}）/锁（{d['lock']}）/幂等键/重试补偿+并发或重复提交时序。
6. **`MIG`**：版本化迁移与校验；回滚顺序、备份恢复（{d['backup']}）、RPO/RTO `[假设]`、迁移注意/切换与回滚点。
7. **`TEST-DB`**：用例 `TC-ID|场景|前置|步骤|期望|证据`，覆盖幂等/并发/外键/CHECK/边界/迁移回滚/慢查询/脱敏/备份。
8. **种子与交接**：20–50 行可复现 seed（虚构/掩码、密码哈希、演示账号；覆盖各实体）；**seed 必须满足业务状态机：`draft`/`open` 赛事不得有 `match_results`/`rankings` 记录，需展示成绩的示例赛事设为 `ongoing`/`finished`**；交接 A06–A12；评分点落点与 `[假设]` 见第 9 节。"""

    output = f"""按 9 节输出；SQL 适配「{db}」并标 `sql`/`bash`，表/字段与字典一致：
1. `ER-P`：表清单（用途/实体/PK/FK/行数）+字典（`字段|类型|约束|默认|枚举|敏感|脱敏`）+物理 `erDiagram`（全部实体表）。
2. `DDL`：按依赖顺序给可执行脚本（PK/FK/UNIQUE/CHECK/索引/注释；敏感/幂等/业务唯一索引）。
3. `IDX`：索引清单+2–3 条慢查询/计划/优化对比/分页排序模糊/阈值。
4. `NORM`：逐表 1NF–3NF/BCNF+反范式理由。
5. `TX`：事务清单（边界/隔离/锁/幂等/补偿）+并发/重复提交时序。
6. `MIG`：迁移/顺序/校验、回滚、备份恢复、RPO/RTO、演练。
7. `TEST-DB`：`TC-ID|场景|前置|步骤|期望|证据`，标 A08。
8. 种子与脱敏：seed 脚本、演示账号/密码哈希、重置、虚构/掩码；无真实 PII。
9. 交接与追溯：A06–A12；评分点（`SE-DLD`/`SE-CODING`/`SE-TEST`/`SE-MAINT`/`TRACE`/`STACK`）落点与 `[假设]`。"""

    concise_tasks = f"""1. 按第 2 节表清单/实体给物理 ER/字典、{db} 可执行 DDL（PK/FK/UNIQUE/CHECK/索引/注释、敏感字段密文+哈希+掩码、业务唯一与幂等）、索引与慢查询（{d['explain']}）、1NF–3NF/BCNF、事务/隔离/幂等（{tx_scenes}）、迁移回滚（{d['backup']}）、一致性与边界测试、种子；标 `[SE-DLD][SE-CODING][SE-TEST][SE-MAINT]`。
2. 标 `[TRACE][STACK]`，交接 A06–A12 与 `[假设]`；SQL 按「{db}」方言，不混用；{stack_guard}。"""
    concise_output = f"""输出 9 节：`ER-P` 物理 ER+字典、`DDL`（{db}，{ddl_scope}）、`IDX`、`NORM`、`TX`、`MIG`、`TEST-DB`、种子与脱敏、交接。"""

    examples = _db_example(ctx)

    extended = [
        f"方言自检：所有 DDL/索引/事务/备份命令逐条对照目标方言（{db}）；不得混用其他方言关键字或交付不可执行伪 SQL。",
        f"约束闭环：业务唯一（{biz_short}）与幂等键唯一在 DDL/索引/TX 中前后呼应；CHECK 枚举与项目状态机逐值对应。",
        "敏感字段闭环：手机号/邮箱/姓名/业务正文等敏感字段的密文、哈希、掩码列与 A01 的 `SEC/MASK` 规则一致（实体无联系方式时集中在 users 表）；日志、导出、种子数据中不得出现明文或真实 PII。",
        "并发与回滚演练：重复提交同一幂等键返回原记录；并发写冲突（若有）仅 1 个成功；回滚后表结构/数据行数与迁移前一致；给出可复现命令与期望输出。",
        f"慢查询可验证：每条索引对应至少 1 条查询；`{d['explain']}` 输出中命中预期索引，避免全表扫描与临时排序（或说明数据量小可接受的理由）。",
        f"迁移与一致性：V1→V3 按顺序在空库执行成功且重复执行幂等，回滚脚本可回上一版本、备份/恢复可执行并校验；实体「{entities}」全部建表，表/字段与 A04 的 ER-D、A07 接口字段、A08 用例编号一致，冲突列待确认并回写 `LEGEND`。",
    ]

    rubric_notes = {
        "SE-DLD": "字典/ER/DDL 到字段级，覆盖全部实体表。",
        "SE-CODING": "DDL 适配方言、可执行可重复；种子可落地。",
        "SE-TEST": "TEST-DB 覆盖幂等/并发/边界/迁移/回滚/脱敏。",
        "SE-MAINT": "MIG 版本化/回滚/备份与 RPO/RTO 清晰。",
        "TRACE": "表/字段/约束回指实体/REQ 与 A04/A07/A08。",
        "STACK": f"SQL/备份命令匹配「{db}」与栈，不混用方言。",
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
            f"字典覆盖「{entities}」全部实体表与辅助表（{table_md}）关键字段；物理 ER 覆盖全部实体并与 A04 的 ER-D 一致。",
            f"DDL 可执行且适配「{db}」：PK/FK/UNIQUE/CHECK/索引/注释/{ddl_scope} 齐全；业务唯一与幂等明确；索引/慢查询、范式、事务、迁移回滚、测试与种子齐全；交接 A06–A12 与 `[假设]`。",
        ],
        "acceptance": [
            f"字典与物理 ER 覆盖表清单全部 {len(rows)} 张表与全部实体，与 A04 ER-D 一致；关键字段含类型/约束/默认/枚举/敏感/脱敏。",
            f"DDL 可执行且适配「{db}」：PK/FK/UNIQUE/CHECK/索引/注释齐全；业务唯一与幂等明确；`IDX` 含 2–3 条慢查询/计划/优化；`NORM`/`TX`/`MIG`/`TEST-DB` 齐全（含隔离/锁/幂等、回滚/备份/RPO-RTO、并发/边界/脱敏）。",
            "种子 20–50 行可复现、虚构/掩码且密码哈希；**seed 赛事状态与成绩/榜单数据一致（draft/open 不得有成绩或榜单）**；敏感字段全程密文/哈希/掩码；交接 A06–A12 并标 6 个评分点与 `[假设]`。",
        ],
        "constraints": [
            f"目标库固定「{db}」（第 2 节）；DDL/索引/事务/备份用该方言；{stack_guard}；资源 {team} 人/{planned} 周（第 {elapsed} 周/{pct}%），可落地可回滚优先。",
            "敏感字段不得明文落库/日志/导出/种子：密码/手机/学号/邮箱密文+哈希+掩码（同 A01 `SEC/MASK`）；示例只用 `138****8000`、`li***@example.edu.cn`。",
            "每表须有 PK；FK/UNIQUE/CHECK/非空齐全；状态枚举与 A04/A02 一致；反范式给理由；第 2 节实体全部建表；迁移先备份且可回滚；事务给隔离/锁/幂等/补偿；测试带证据。",
        ],
        "forbidden": [
            "SQL 必须使用本项目目标方言真实支持的语法；不得混用其他方言关键字，也不得交付不可执行伪 SQL。",
            "不得把手机号/学号/邮箱/正文/密码明文写入 DDL 默认值、日志、导出或种子；不得用真实 PII；不得省略回滚/备份校验/幂等/CHECK/唯一约束；不得增删实体表或改状态机。",
        ],
    }
    return compose(ctx, spec)[0]


# --- A05 方言 DDL 示例 ------------------------------------------------------

_USERS_DDL: dict[str, str] = {
    "postgres": """CREATE TABLE users (
  id            BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
  nickname      VARCHAR(40)  NOT NULL,
  phone_enc     VARCHAR(255) NOT NULL,
  phone_hash    CHAR(64)     NOT NULL,
  phone_mask    VARCHAR(20)  NOT NULL,
  password_hash VARCHAR(255) NOT NULL,
  role          VARCHAR(20)  NOT NULL DEFAULT 'student' CHECK (role IN ('student','admin')),
  status        VARCHAR(20)  NOT NULL DEFAULT 'active' CHECK (status IN ('active','banned')),
  created_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),
  updated_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),
  CONSTRAINT uk_users_phone_hash UNIQUE (phone_hash)
);
COMMENT ON COLUMN users.phone_enc IS '手机号密文，应用层加密；日志/导出只允许 phone_mask';
COMMENT ON COLUMN users.phone_mask IS '掩码展示，如 138****8000';""",
    "mysql": """CREATE TABLE users (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  nickname      VARCHAR(40)  NOT NULL,
  phone_enc     VARCHAR(255) NOT NULL COMMENT '手机号密文，应用层加密',
  phone_hash    CHAR(64)     NOT NULL COMMENT '手机号 SHA-256（加盐），用于登录查重',
  phone_mask    VARCHAR(20)  NOT NULL COMMENT '掩码展示，如 138****8000',
  password_hash VARCHAR(255) NOT NULL,
  role          VARCHAR(20)  NOT NULL DEFAULT 'student',
  status        VARCHAR(20)  NOT NULL DEFAULT 'active',
  created_at    DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at    DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uk_users_phone_hash (phone_hash),
  CONSTRAINT chk_users_role CHECK (role IN ('student','admin')),
  CONSTRAINT chk_users_status CHECK (status IN ('active','banned'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;""",
    "sqlite": """PRAGMA foreign_keys = ON;
CREATE TABLE users (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  nickname      TEXT NOT NULL,
  phone_enc     TEXT NOT NULL,
  phone_hash    TEXT NOT NULL UNIQUE,
  phone_mask    TEXT NOT NULL,
  password_hash TEXT NOT NULL,
  role          TEXT NOT NULL DEFAULT 'student' CHECK (role IN ('student','admin')),
  status        TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','banned')),
  created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);""",
}

_BIZ_DDL: dict[tuple[str, str], tuple[str, str]] = {
    ("postgres", "trade"): (
        "orders",
        """CREATE TABLE orders (
  id              BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
  order_no        VARCHAR(32)   NOT NULL,
  product_id      BIGINT        NOT NULL REFERENCES products(id),
  buyer_id        BIGINT        NOT NULL REFERENCES users(id),
  seller_id       BIGINT        NOT NULL REFERENCES users(id),
  product_title   VARCHAR(120)  NOT NULL,
  price_snapshot  NUMERIC(10,2) NOT NULL CHECK (price_snapshot > 0),
  status          VARCHAR(20)   NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending','confirmed','completed','cancelled')),
  idempotency_key VARCHAR(64)   NOT NULL,
  created_at      TIMESTAMPTZ   NOT NULL DEFAULT now(),
  updated_at      TIMESTAMPTZ   NOT NULL DEFAULT now(),
  CONSTRAINT uk_orders_no UNIQUE (order_no),
  CONSTRAINT uk_orders_idem UNIQUE (idempotency_key)
);
CREATE INDEX idx_orders_buyer_created ON orders (buyer_id, created_at DESC);
CREATE INDEX idx_orders_seller_status  ON orders (seller_id, status);
CREATE UNIQUE INDEX uk_orders_active_product ON orders (product_id)
  WHERE status IN ('pending','confirmed');""",
    ),
    ("mysql", "trade"): (
        "orders",
        """CREATE TABLE orders (
  id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  order_no        VARCHAR(32)   NOT NULL,
  product_id      BIGINT UNSIGNED NOT NULL,
  buyer_id        BIGINT UNSIGNED NOT NULL,
  seller_id       BIGINT UNSIGNED NOT NULL,
  product_title   VARCHAR(120)  NOT NULL,
  price_snapshot  DECIMAL(10,2) NOT NULL,
  status          VARCHAR(20)   NOT NULL DEFAULT 'pending',
  idempotency_key VARCHAR(64)   NOT NULL,
  active_product_id BIGINT UNSIGNED GENERATED ALWAYS AS
    (CASE WHEN status IN ('pending','confirmed') THEN product_id ELSE NULL END) STORED,
  created_at      DATETIME(3)   NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at      DATETIME(3)   NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uk_orders_no (order_no),
  UNIQUE KEY uk_orders_idem (idempotency_key),
  UNIQUE KEY uk_orders_active_product (active_product_id),
  KEY idx_orders_buyer_created (buyer_id, created_at),
  KEY idx_orders_seller_status (seller_id, status),
  CONSTRAINT fk_orders_product FOREIGN KEY (product_id) REFERENCES products(id),
  CONSTRAINT fk_orders_buyer FOREIGN KEY (buyer_id) REFERENCES users(id),
  CONSTRAINT fk_orders_seller FOREIGN KEY (seller_id) REFERENCES users(id),
  CONSTRAINT chk_orders_price CHECK (price_snapshot > 0),
  CONSTRAINT chk_orders_status CHECK (status IN ('pending','confirmed','completed','cancelled'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;""",
    ),
    ("sqlite", "trade"): (
        "orders",
        """CREATE TABLE orders (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  order_no        TEXT NOT NULL UNIQUE,
  product_id      INTEGER NOT NULL REFERENCES products(id),
  buyer_id        INTEGER NOT NULL REFERENCES users(id),
  seller_id       INTEGER NOT NULL REFERENCES users(id),
  product_title   TEXT NOT NULL,
  price_snapshot  NUMERIC(10,2) NOT NULL CHECK (price_snapshot > 0),
  status          TEXT NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending','confirmed','completed','cancelled')),
  idempotency_key TEXT NOT NULL UNIQUE,
  created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX idx_orders_buyer_created ON orders (buyer_id, created_at);
CREATE INDEX idx_orders_seller_status ON orders (seller_id, status);
CREATE UNIQUE INDEX uk_orders_active_product ON orders (product_id)
  WHERE status IN ('pending','confirmed');""",
    ),
    ("postgres", "booking"): (
        "reservations",
        """CREATE TABLE reservations (
  id              BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
  reservation_no  VARCHAR(32)  NOT NULL,
  device_id       BIGINT       NOT NULL REFERENCES devices(id),
  user_id         BIGINT       NOT NULL REFERENCES users(id),
  start_at        TIMESTAMPTZ  NOT NULL,
  end_at          TIMESTAMPTZ  NOT NULL,
  status          VARCHAR(20)  NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending','approved','rejected','cancelled','returned')),
  purpose         VARCHAR(200),
  idempotency_key VARCHAR(64)  NOT NULL,
  created_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
  updated_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
  CONSTRAINT uk_reservations_no UNIQUE (reservation_no),
  CONSTRAINT uk_reservations_idem UNIQUE (idempotency_key),
  CONSTRAINT chk_reservations_time CHECK (end_at > start_at)
);
CREATE INDEX idx_reservations_device_start ON reservations (device_id, start_at);
CREATE INDEX idx_reservations_user_status  ON reservations (user_id, status);""",
    ),
    ("mysql", "booking"): (
        "reservations",
        """CREATE TABLE reservations (
  id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  reservation_no  VARCHAR(32)  NOT NULL,
  device_id       BIGINT UNSIGNED NOT NULL,
  user_id         BIGINT UNSIGNED NOT NULL,
  start_at        DATETIME(3)  NOT NULL,
  end_at          DATETIME(3)  NOT NULL,
  status          VARCHAR(20)  NOT NULL DEFAULT 'pending',
  purpose         VARCHAR(200) NULL,
  idempotency_key VARCHAR(64)  NOT NULL,
  created_at      DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at      DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uk_reservations_no (reservation_no),
  UNIQUE KEY uk_reservations_idem (idempotency_key),
  KEY idx_reservations_device_start (device_id, start_at),
  KEY idx_reservations_user_status (user_id, status),
  CONSTRAINT fk_reservations_device FOREIGN KEY (device_id) REFERENCES devices(id),
  CONSTRAINT fk_reservations_user FOREIGN KEY (user_id) REFERENCES users(id),
  CONSTRAINT chk_reservations_time CHECK (end_at > start_at),
  CONSTRAINT chk_reservations_status CHECK (status IN ('pending','approved','rejected','cancelled','returned'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;""",
    ),
    ("sqlite", "booking"): (
        "reservations",
        """CREATE TABLE reservations (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  reservation_no  TEXT NOT NULL UNIQUE,
  device_id       INTEGER NOT NULL REFERENCES devices(id),
  user_id         INTEGER NOT NULL REFERENCES users(id),
  start_at        TEXT NOT NULL,
  end_at          TEXT NOT NULL,
  status          TEXT NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending','approved','rejected','cancelled','returned')),
  purpose         TEXT,
  idempotency_key TEXT NOT NULL UNIQUE,
  created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  CHECK (end_at > start_at)
);
CREATE INDEX idx_reservations_device_start ON reservations (device_id, start_at);
CREATE INDEX idx_reservations_user_status ON reservations (user_id, status);""",
    ),
}


_PROJECTS_FEEDBACKS: dict[str, str] = {
    "sqlite": """PRAGMA foreign_keys = ON;
CREATE TABLE projects (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  project_code  TEXT NOT NULL UNIQUE,
  name          TEXT NOT NULL,
  owner_id      INTEGER NOT NULL REFERENCES users(id),
  status        TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft','active','archived')),
  created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE TABLE feedbacks (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id      INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  title           TEXT NOT NULL,
  content         TEXT,
  status          TEXT NOT NULL DEFAULT 'open'
                  CHECK (status IN ('open','triaged','resolved','closed')),
  idempotency_key TEXT NOT NULL UNIQUE,
  created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX idx_feedbacks_project_status ON feedbacks (project_id, status);""",
    "mysql": """CREATE TABLE projects (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  project_code  VARCHAR(40)  NOT NULL,
  name          VARCHAR(120) NOT NULL,
  owner_id      BIGINT UNSIGNED NOT NULL,
  status        VARCHAR(20)  NOT NULL DEFAULT 'draft',
  created_at    DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at    DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uk_projects_code (project_code),
  CONSTRAINT fk_projects_owner FOREIGN KEY (owner_id) REFERENCES users(id),
  CONSTRAINT chk_projects_status CHECK (status IN ('draft','active','archived'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE feedbacks (
  id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  project_id      BIGINT UNSIGNED NOT NULL,
  title           VARCHAR(160) NOT NULL,
  content         TEXT NULL,
  status          VARCHAR(20)  NOT NULL DEFAULT 'open',
  idempotency_key VARCHAR(64)  NOT NULL,
  created_at      DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at      DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uk_feedbacks_idem (idempotency_key),
  KEY idx_feedbacks_project_status (project_id, status),
  CONSTRAINT fk_feedbacks_project FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
  CONSTRAINT chk_feedbacks_status CHECK (status IN ('open','triaged','resolved','closed'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;""",
    "postgres": """CREATE TABLE projects (
  id            BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
  project_code  VARCHAR(40)  NOT NULL UNIQUE,
  name          VARCHAR(120) NOT NULL,
  owner_id      BIGINT       NOT NULL REFERENCES users(id),
  status        VARCHAR(20)  NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft','active','archived')),
  created_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),
  updated_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE TABLE feedbacks (
  id              BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
  project_id      BIGINT       NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  title           VARCHAR(160) NOT NULL,
  content         TEXT,
  status          VARCHAR(20)  NOT NULL DEFAULT 'open'
                  CHECK (status IN ('open','triaged','resolved','closed')),
  idempotency_key VARCHAR(64)  NOT NULL UNIQUE,
  created_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
  updated_at      TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX idx_feedbacks_project_status ON feedbacks (project_id, status);""",
}


def _simple_table_ddl(key: str, table: str) -> str:
    if key == "mysql":
        return f"""CREATE TABLE {table} (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  name        VARCHAR(120) NOT NULL,
  status      VARCHAR(20)  NOT NULL DEFAULT 'active' CHECK (status IN ('active','archived')),
  created_at  DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at  DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;"""
    if key == "postgres":
        return f"""CREATE TABLE {table} (
  id          BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
  name        VARCHAR(120) NOT NULL,
  status      VARCHAR(20)  NOT NULL DEFAULT 'active' CHECK (status IN ('active','archived')),
  created_at  TIMESTAMPTZ  NOT NULL DEFAULT now(),
  updated_at  TIMESTAMPTZ  NOT NULL DEFAULT now()
);"""
    return f"""CREATE TABLE {table} (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  name        TEXT NOT NULL,
  status      TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','archived')),
  created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);"""


def _db_example(ctx: BuildContext) -> str:
    """详尽档示例：目标方言 DDL（按领域/实体动态选表）、数据字典与并发/回滚节选。"""
    d = _dialect(ctx)
    key = d["key"] if d["key"] in _USERS_DDL else "sqlite"
    dom = _domain(ctx)
    ents = project_entities(ctx)
    est = "、".join(ents)
    rows, _ = _table_plan(ctx)
    real = [(e, t) for e, t, _ in rows if t not in ("users", "audit_logs")]

    if dom in ("trade", "booking"):
        biz_table, biz_sql = _BIZ_DDL[(key, dom)]
        users_sql = _USERS_DDL[key]
        scope_items = project_scope(ctx)
        f1 = _clip(scope_items[0], 16) if scope_items else "核心业务"
        acc_first = _clip(acceptance_items(ctx)[0] if acceptance_items(ctx) else "P0 可演示且验收证据齐全（`[假设]`）", 34)
        if key == "postgres":
            users_note = "`BIGINT GENERATED BY DEFAULT AS IDENTITY` + `TIMESTAMPTZ` + `COMMENT ON`；手机号走“密文 + 哈希 + 掩码”三列"
            seq_note = "部分唯一索引 `WHERE status IN ('pending','confirmed')` 保证同一业务对象仅一个有效订单（按 A02 业务唯一规则校准）"
            test_scene = "两事务同时抢占同一商品/设备：条件更新 `UPDATE ... WHERE id=? AND status='on_sale'`，仅 1 个 affected=1"
            test_expect = f"仅 1 个事务成功建单；另一个 affected=0 返回 409，不产生第二条有效记录（{_clip(f1, 12)}）"
        elif key == "mysql":
            users_note = "`BIGINT UNSIGNED AUTO_INCREMENT` + `DATETIME(3)` + InnoDB/utf8mb4；手机号走“密文 + 哈希 + 掩码”三列"
            seq_note = "生成列 `active_product_id` + 唯一索引实现“同一业务对象仅一个有效订单”（MySQL 无部分索引）"
            test_scene = "两事务同时抢占同一商品/设备：`SELECT ... FOR UPDATE` 或条件更新 `UPDATE ... WHERE id=? AND status='on_sale'`，仅 1 个 affected=1"
            test_expect = f"仅 1 个事务成功建单；另一个 affected=0 返回 409，不产生第二条有效记录（{_clip(f1, 12)}）"
        else:
            users_note = "`INTEGER PRIMARY KEY AUTOINCREMENT` + `TEXT` + `PRAGMA foreign_keys=ON`；手机号走“密文 + 哈希 + 掩码”三列"
            seq_note = "部分唯一索引 `WHERE status IN ('pending','confirmed')` 保证同一业务对象仅一个有效订单"
            test_scene = "两连接 `BEGIN IMMEDIATE` 依次/并发抢占同一商品/设备：条件更新 `UPDATE ... WHERE id=? AND status='on_sale'`"
            test_expect = f"仅 1 个事务 affected=1 并成功建单；另一个 affected=0 返回 409，不产生第二条有效记录（{_clip(f1, 12)}）"
        note_rows = [
            ("users", "phone_enc", "VARCHAR(255)" if key != "sqlite" else "TEXT", "NOT NULL", "高敏", "应用层加密（AES-256-GCM）", "仅密文入库，密钥不入库/不进代码"),
            ("users", "phone_mask", "VARCHAR(20)" if key != "sqlite" else "TEXT", "NOT NULL", "敏感", "掩码展示", "前端/导出只展示此列，如 `138****8000`"),
            (biz_table, "idempotency_key", "VARCHAR(64)" if key != "sqlite" else "TEXT", "NOT NULL, UNIQUE", "内部", "无", "客户端/请求生成，重复提交返回原记录"),
        ]
        dict_table = "\n".join(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} | {r[5]} | {r[6]} |" for r in note_rows)
        return f"""**示例（目标方言：{d['name']}；按实体/范围识别为交易/预约类业务；仅示意字段/约束/脱敏/测试口径，请补全全部表）**

```sql
{users_sql}

{biz_sql}
```

- 方言落点：{users_note}。
- 业务唯一：{seq_note}。验收对齐：{acc_first}。
- 脱敏示例：数据字典里 `phone_mask` 用 `138****8000` 形式；`phone_enc` 只存密文、`phone_hash` 只用于等值查重，日志/导出/种子数据不得出现明文或真实号码。

数据字典节选：
| 表 | 字段 | 类型 | 约束 | 敏感级别 | 脱敏/加密 | 说明 |
| --- | --- | --- | --- | --- | --- | --- |
{dict_table}

一致性与并发测试节选：
| TC-ID | 场景 | 步骤（SQL/API） | 期望 | 证据 |
| --- | --- | --- | --- | --- |
| TC-DB-03 | 并发抢占同一业务对象 | {test_scene} | {test_expect} | 事务日志 + `{biz_table}` 计数 + 唯一索引冲突日志 |

回滚与备份节选：
- 迁移前：`{d['backup']}`；回滚顺序：先回滚应用/停写 → 执行 down 脚本（先删索引/外键再删表，或按版本前滚修复）→ 校验行数与约束 → 恢复备份并做一致性校验。"""

    # 其它领域：按实体生成 DDL（项目档案/反馈 或 首个实体表）
    if any("项目档案" in e for e in ents) or any("反馈" in e for e in ents):
        sql = _PROJECTS_FEEDBACKS.get(key, _PROJECTS_FEEDBACKS["sqlite"])
        table_names = "projects、feedbacks"
        note_rows = [
            ("projects", "project_code", "TEXT" if key == "sqlite" else "VARCHAR(40)", "NOT NULL, UNIQUE", "内部", "无", "项目档案编号唯一"),
            ("feedbacks", "idempotency_key", "TEXT" if key == "sqlite" else "VARCHAR(64)", "NOT NULL, UNIQUE", "内部", "无", "重复提交返回原反馈记录"),
            ("feedbacks", "content", "TEXT", "NULL", "敏感", "展示脱敏/不写日志", "反馈正文与截图只对相关方/管理员可见（A01 MASK 规则）"),
        ]
        scene = "同一 `idempotency_key` 重复/并发提交反馈"
        expect = "仅 1 条成功；另一次返回原记录或唯一冲突（不产生重复反馈）；外键 `project_id` 不存在时拒绝写入"
        rollback_table = "feedbacks/projects"
        extra_note = "反馈正文/截图等敏感字段按 A01 的 `MASK` 规则脱敏；`users` 表按同方言补 `id/username/phone_enc/phone_hash/phone_mask/password_hash/role/status/created_at`（如涉及联系方式）"
    elif real:
        t1 = real[0][1]
        sql = _simple_table_ddl(key, t1)
        table_names = t1
        note_rows = [
            (t1, "name", "TEXT" if key == "sqlite" else "VARCHAR(120)", "NOT NULL", "内部", "无", "实体名称（按 A02 字典细化字段）"),
            (t1, "status", "TEXT" if key == "sqlite" else "VARCHAR(20)", "NOT NULL, CHECK", "内部", "无", "状态枚举（`[假设]`，按 A02 状态机校准）"),
            ("users", "phone_mask", "TEXT" if key == "sqlite" else "VARCHAR(20)", "NOT NULL", "敏感", "掩码展示", "如 `138****8000`；日志/导出不得出现明文"),
        ]
        scene = f"同一 `idempotency_key` 重复提交「{_clip(real[0][0], 14)}」"
        expect = "仅 1 条成功；另一次返回原记录或唯一冲突（幂等）；无重复记录"
        rollback_table = t1
        extra_note = f"其余实体表（{'、'.join(t for _, t in real[1:]) or '按实体清单'}）按同方言与 A02 字典补全；`users` 表按同方言补（如涉及账号/联系方式）"
    else:
        users_sql = _USERS_DDL[key]
        sql = users_sql + "\n\n" + _simple_table_ddl(key, "business_records")
        table_names = "users、business_records"
        note_rows = [
            ("users", "phone_mask", "TEXT" if key == "sqlite" else "VARCHAR(20)", "NOT NULL", "敏感", "掩码展示", "如 `138****8000`"),
            ("business_records", "idempotency_key", "TEXT" if key == "sqlite" else "VARCHAR(64)", "NOT NULL, UNIQUE", "内部", "无", "重复提交返回原记录"),
            ("business_records", "status", "TEXT" if key == "sqlite" else "VARCHAR(20)", "NOT NULL, CHECK", "内部", "无", "状态枚举（`[假设]`）"),
        ]
        scene = "同一 `idempotency_key` 重复提交业务记录"
        expect = "仅 1 条成功；另一次返回原记录或唯一冲突（幂等）"
        rollback_table = "business_records"
        extra_note = "实体为空时按 `[假设]` 兜底表 users/business_records/audit_logs，落地前与 A02 确认"

    dict_table = "\n".join(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} | {r[5]} | {r[6]} |" for r in note_rows)
    return f"""**示例（目标方言：{d['name']}；示例表：{table_names}；仅示意字段/约束/脱敏/测试口径，请补全全部表）**

```sql
{sql}
```

- 方言落点：按「{d['name']}」语法建表（{d['ddl'][:60]}…）；{extra_note}。
- 业务唯一与幂等：{_biz_short(ctx)}；验收对齐：{_clip(acceptance_brief(ctx, 30), 42)}。
- 脱敏示例：`phone_mask` 用 `138****8000`；`phone_enc` 只存密文、`phone_hash` 只用于等值查重；日志/导出/种子数据不得出现明文或真实号码。

数据字典节选：
| 表 | 字段 | 类型 | 约束 | 敏感级别 | 脱敏/加密 | 说明 |
| --- | --- | --- | --- | --- | --- | --- |
{dict_table}

一致性与并发测试节选：
| TC-ID | 场景 | 步骤（SQL/API） | 期望 | 证据 |
| --- | --- | --- | --- | --- |
| TC-DB-01 | 幂等重复提交 | {scene}；并发执行 2 次 | {expect} | 唯一索引冲突日志 + `{rollback_table}` 行数 |
| TC-DB-02 | 外键/CHECK 边界 | 写入不存在的关联键或非法状态枚举 | 外键/CHECK 拒绝写入，返回明确错误 | `PRAGMA foreign_key_check`/错误码 + 测试日志 |

回滚与备份节选：
- 迁移前：`{d['backup']}`；回滚顺序：先回滚应用/停写 → 执行 down 脚本（先删索引/外键再删表，或按版本前滚修复）→ 校验行数与约束 → 恢复备份并做一致性校验。"""


BUILDERS = {
    "diagrams": build_diagrams,
    "database": build_database,
}
