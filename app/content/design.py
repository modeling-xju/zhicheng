# -*- coding: utf-8 -*-
"""A04–A05 提示词 Builder（阶段 2：图纸与数据库）。

A04 与平台图纸引擎（app/engine/diagrams.py 的 5 份 .drawio 草稿）保持同一口径：
Mermaid 为权威可渲染版本，DrawIO 为可编辑草稿，校正只动布局/命名/遗漏。
A05 按 ctx.project["database"] 的目标方言生成 DDL 要求与示例。
"""

from __future__ import annotations

from typing import Any

from .common import BuildContext, compose
from .initiation import (
    clean_text,
    phrase,
    project_entities,
    project_name,
    project_scope,
    project_users,
    stacks_text,
    team_text,
)

# ---------------------------------------------------------------------------
# 领域识别与共享事实
# ---------------------------------------------------------------------------


def _domain(ctx: BuildContext) -> str:
    """trade=二手交易；booking=设备预约；generic=范围/实体缺失的兜底项目。"""
    text = "、".join(project_entities(ctx) + project_scope(ctx) + [clean_text(ctx.project.get("description"))])
    if any(k in text for k in ("订单", "下单", "交易")):
        return "trade"
    if any(k in text for k in ("预约", "设备", "借阅", "报修")):
        return "booking"
    return "generic"


def _er_hints(ctx: BuildContext) -> str:
    dom = _domain(ctx)
    if dom == "trade":
        return (
            "用户 1—N 商品（发布）、订单（买/卖）、评价、消息；商品 1—0..1 订单（单件二手，`||--o|`）；"
            "订单 1—N 评价（买卖双方各一条，`order_id+reviewer_id` 唯一）；用户 1—N 消息（发送/接收）"
        )
    if dom == "booking":
        return (
            "用户 1—N 预约、报修；设备 1—N 预约、报修；预约 1—0..1 归还登记；"
            "报修 1—0..1 维修处理记录（`[假设]`）；设备可借出状态用 status 表达"
        )
    return (
        "范围/实体未填写：按项目名称与背景先给 2–3 个 `[假设]` 实体（如 用户、预约/订单、业务记录），"
        "用户 1—N 业务记录；空实体时按平台口径兜底「用户 / 业务记录 / 操作日志」并标 `[假设]`"
    )


def _all_users(ctx: BuildContext) -> list[str]:
    users = project_users(ctx)
    if users:
        return users
    return ["用户（`[假设]`）", "管理员（`[假设]`）"]


def _seq_scene(ctx: BuildContext) -> str:
    dom = _domain(ctx)
    if dom == "trade":
        return "下单交易（买家→前端→后端→订单/商品服务→PostgreSQL→日志/审计；含商品锁定、订单状态与幂等）"
    if dom == "booking":
        return "预约申请（学生→前端→后端→预约服务→MySQL→日志/审计；含时段冲突、审批状态与幂等）"
    return "平台草稿按范围关键词选定的首个核心功能；范围为空时用 `[假设]` 的“登录 + 业务提交”场景（以草稿为准）"


def _second_core(ctx: BuildContext) -> str:
    dom = _domain(ctx)
    if dom == "trade":
        return "评价提交（订单完成→写评价→更新信用汇总）"
    if dom == "booking":
        return "审批流转（管理员审批→设备状态变更→通知）"
    return "后台管理（`[假设]`）"


# ---------------------------------------------------------------------------
# A04 图纸生成 Agent
# ---------------------------------------------------------------------------


def build_diagrams(ctx: BuildContext) -> str:
    name = project_name(ctx)
    scope_items = project_scope(ctx)
    scope = phrase(scope_items, "项目核心范围（未填写，按项目名称与背景推导并标 `[假设]`）")
    entities = phrase(project_entities(ctx), "用户 / 业务记录 / 操作日志（未填写，按项目名称与背景推导并标 `[假设]`）")
    users = phrase(_all_users(ctx), "用户（`[假设]`）")
    stacks = stacks_text(ctx)
    er_hints = _er_hints(ctx)
    seq_scene = _seq_scene(ctx)
    team, planned, elapsed, pct = team_text(ctx)
    compliance = clean_text(ctx.project.get("compliance")) or "等保 2.0 二级（课程模拟）与《个人信息保护法》最小必要原则"

    extra_rows = [
        ("平台草稿（已生成）", "平台图纸页/导出 5 份 `.drawio`（01–05；Mermaid 权威，以下为校正口径）"),
    ]

    role = (
        "你是系统分析师与可视化架构师，依据 UML 2.5、C4 与 Mermaid/Draw.io 规范，"
        "把需求、实体与技术栈转成 5 张一致、可渲染、可追溯的图；只做图与对照，不新增范围、不改业务事实。"
    )

    tasks = f"""1. **统一口径（`DRAW-SRC`/`LEGEND`）**：五图固定：D1 `flowchart LR`→`01-用例图.drawio`；D2 `flowchart TB`→`02-功能模块图.drawio`；D3 `flowchart TB`→`03-系统架构图.drawio`；D4 `sequenceDiagram`→`04-顺序图.drawio`；D5 `erDiagram`→`05-概念ER图.drawio`。Mermaid 为权威可渲染版，DrawIO 为平台 `diagrams.py` 草稿；先声明“平台草稿已生成，以下为校正口径”，不得与草稿角色/功能/实体/技术/命名矛盾。
2. **`UC-D` 用例图**：`flowchart LR`+`subgraph` 系统边界+`classDef/class`；角色取「{users}」（括号内保留）；范围功能「{scope}」全为用例+公共「登录 / 鉴权」；管理员类角色连后台/审批用例，普通用户连业务用例；`include`/`extend` 仅用于登录/权限校验、消息通知等真实复用；评阅教师不连业务用例。
3. **`MOD-D` 功能模块图**：`flowchart TB` 根→关键词归组模块→功能；模块沿用平台规则（商品中心/交易中心/消息中心/评价与信用/管理后台/用户与权限/预约中心/设备与借阅/报修与运维/数据与统计，未匹配归「核心业务」）；每组 ≤5，超出分拆；功能全覆盖。
4. **`ARC-D` 架构图**：`flowchart TB` 四层：表现层→接入与安全→应用层（运行时+模块）→数据与基础设施；技术只取「{stacks}」；含日志审计、备份回滚、脱敏与参数校验；无未声明中间件。
5. **`SEQ-D` 顺序图**：`sequenceDiagram`+`autonumber`；场景按草稿（{seq_scene}）；用户→前端→后端→业务服务→数据库→日志/审计；含鉴权校验、事务 `alt` 成功/异常、脱敏 `Note`（traceId）；不画不存在的组件。
6. **`ER-D` 概念 ER**：`erDiagram`；实体取「{entities}」保留原名（括号/斜杠加引号）；属性英文 snake_case，标 `PK/FK/UK`；基数：{er_hints}；未匹配实体用 `id/name/status/created_at` 并注“草稿，需按业务校准”；空实体兜底「用户 / 业务记录 / 操作日志」`[假设]`。
7. **`LEGEND` 一致性对照与校验**：ID 对照（UC-D↔REQ/UC、MOD-D↔REQ/范围、ARC-D↔栈/部署、SEQ-D↔UC/接口、ER-D↔实体/A05 表）；核 A02/A03/A05，冲突列“待确认”；校验可渲染、覆盖、脱敏与导出。
8. **`DRAW-SRC` 精修与交接**：5 份草稿清单与导入方式；逐图校正（节点：缺角色/功能/实体；连线：方向/基数/漏连；布局：分层/对齐/少交叉；命名：中文一致、属性 snake_case）；只动布局/命名/遗漏；可选附用例图/ER mxfile；交接 A05/A06/A07/A08/A11 与 `[假设]`。"""

    output = """按 9 节输出；每图给完整 Mermaid（含首行声明，可直接渲染）；DrawIO 以草稿为基线：
1. 制图口径：5 图 key/标题/文件名/首行声明/图号；声明“平台草稿已生成，以下为校正口径”；角色/功能/实体/技术来源。
2. `UC-D`：完整 Mermaid（`flowchart LR`+subgraph+classDef/class）+ 角色-用例覆盖 + include/extend 说明 + REQ/UC 对照。
3. `MOD-D`：完整 Mermaid（`flowchart TB`）+ 模块归组表（模块/功能/REQ）+ 每组 ≤5 校验。
4. `ARC-D`：完整 Mermaid（四层+审计/备份/脱敏）+ 分层职责与技术标签 + 未声明中间件检查。
5. `SEQ-D`：完整 Mermaid（`autonumber`+alt+脱敏 Note/traceId）+ 场景/消息说明 + UC/接口对照。
6. `ER-D`：完整 Mermaid（`erDiagram`，中文实体+英文属性+PK/FK/UK+基数）+ 实体/关系说明 + A05 对照。
7. `LEGEND`：图例；ID 对照（图→REQ/UC/实体/表/接口）；A02/A03/A05 一致性结论与待确认项。
8. `DRAW-SRC`：5 份草稿清单；逐图校正（节点/连线/布局/命名/遗漏）；导入导出；最小 mxfile（可选）。
9. 校验与交接：语法/渲染、覆盖、一致性、脱敏、导出；交接 A05/A06/A07/A08/A11 与 `[假设]`。"""

    concise_tasks = f"""按草稿口径给 5 张完整 Mermaid：D1 用例图（`flowchart LR`，角色「{users}」+范围「{scope}」+登录/鉴权）、D2 模块图（`flowchart TB` 归组）、D3 架构图（四层，只取「{stacks}」）、D4 顺序图（`autonumber`，{seq_scene}，alt/异常/脱敏日志）、D5 概念 ER（实体「{entities}」）；附 5 份 `.drawio` 校正清单（只动布局/命名/遗漏）、`LEGEND` 对照与校验、A05–A11 交接；标 `[SE-REQ][SE-HLD][SE-DLD][DIAGRAM][TRACE][STACK]`；空范围/实体 `[假设]`，无真实 PII。"""

    concise_output = """输出 8 节：1) 口径/文件名/图号；2–6) `UC-D`/`MOD-D`/`ARC-D`/`SEQ-D`/`ER-D`（各给完整 Mermaid）；7) `LEGEND` 对照；8) `DRAW-SRC` 校正清单+校验与交接。"""

    examples = _diagram_example(ctx)

    extended = [
        "逐图渲染自检：把每段 Mermaid 粘到 Mermaid Live 或本地 v11 渲染；`flowchart` 节点文本含括号/斜杠/引号时用双引号包裹；`erDiagram` 中文实体名合法、属性名用英文；`sequenceDiagram` 消息不含未转义分号。",
        "覆盖核对：全部角色、全部范围功能、全部实体在图中出现；对照 A02 的 REQ/UC 与 A03 的 WBS/模块边界，缺失或多余项列“待确认”。",
        f"技术栈核对：架构图/顺序图只出现「{stacks}」中的技术；不出现 Redis/Kafka/微服务等未声明组件；部署层与项目部署方式一致。",
        "业务事实核对：状态机（在售→锁定→已售出/取消；预约 pending→approved→已归还等）与 A05 数据字典一致；ER 基数与订单/评价唯一约束一致，不把一对多画成多对多。",
        "DrawIO 草稿校正：在平台图纸页/导出打开 5 份 `.drawio` 核对节点/连线/布局；只改布局/命名/遗漏；与 Mermaid 冲突时以 Mermaid 为准并记录在 `LEGEND`；保留草稿节点 ID 便于追溯。",
        "脱敏与交付：图中不得出现真实姓名/手机号/学号/邮箱/密钥；导出 PNG/SVG 与答辩截图前复核；文件名、图标题、图号与文档引用一致。",
        "与 A05/A07 一致性：ER 实体/属性/关系与 A05 物理表/字段/外键对照；顺序图消息与 A07 接口路径/方法对照；差异写入交接。",
    ]

    rubric_notes = {
        "SE-REQ": "用例图角色/用例覆盖 STK/REQ/UC，include/extend 对应真实复用。",
        "SE-HLD": "模块图与架构图体现分层/模块边界，与 WBS 和项目技术栈一致。",
        "SE-DLD": "ER/顺序图细化到实体、属性、基数、消息与异常分支，可指导 A05/A07。",
        "DIAGRAM": "5 张图 Mermaid 可渲染，DrawIO 草稿有逐图校正清单，文件命名齐全。",
        "TRACE": "LEGEND 给图中 ID 与 REQ/UC/实体/表/接口对照，交接可追溯。",
        "STACK": "架构/顺序/部署只出现项目声明的栈；数据库与 A05 目标方言一致。",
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
            "5 张图完整 Mermaid（首行声明正确）+ 5 个 `.drawio` 文件名；角色/范围功能/实体/技术全覆盖；用例含登录/鉴权、模块每组 ≤5、架构四层无未声明中间件、顺序含 `autonumber`/alt/脱敏 `Note`、ER 含 PK/FK/UK 与基数。",
            "`LEGEND` 对照与 `DRAW-SRC` 5 份草稿校正清单齐全；冲突列待确认，只动布局/命名/遗漏；校验清单、A05–A11 交接与 `[假设]`；无真实 PII/占位符。",
        ],
        "acceptance": [
            "5 张图均给完整可渲染 Mermaid（首行声明正确：`flowchart LR`/`flowchart TB`/`flowchart TB`/`sequenceDiagram`/`erDiagram`），对应固定 5 个 `.drawio` 文件名。",
            "用例图覆盖全部角色与范围功能 + 公共「登录 / 鉴权」，管理员连后台/审批类用例；模块图按平台规则归组且每组 ≤5；架构图四层且只出现声明技术。",
            "顺序图含 `autonumber`、鉴权/校验、事务 `alt` 成功/异常与脱敏 `Note`（traceId）；ER 图含全部实体、英文属性、PK/FK/UK 与业务基数。",
            "`LEGEND` 给图例、图号/ID 对照与 A02/A03/A05 一致性结论，冲突列待确认；`DRAW-SRC` 给 5 份草稿逐图校正清单与导入导出说明，只动布局/命名/遗漏。",
            "校验清单覆盖 Mermaid 可渲染、角色/功能/实体/技术覆盖、一致性、脱敏（无真实 PII）与 PNG/SVG 导出；交接 A05/A06/A07/A08/A11 与 `[假设]`。",
        ],
        "constraints": [
            "Mermaid 是权威版，DrawIO 是平台草稿；校正只动布局/命名/遗漏/连线，不改业务事实，冲突记“待确认”。",
            "角色/功能/实体/技术严格取自第 2 节列出的用户、范围、实体与技术栈；不自造角色、模块、实体或中间件。",
            "用例图覆盖全部范围功能与角色；模块图每组 ≤5；顺序图含事务/异常/脱敏日志；ER 基数与业务一致；不把“核心业务/其他”当实体。",
            "图中不得出现真实姓名/手机号/学号/邮箱/密钥；交付物含图号/标题/文件名/图例/对照/校验清单，并交接 A05–A11。",
        ],
        "forbidden": [
            "不得使用 Redis、Kafka、消息队列、微服务、Kubernetes 等未声明组件；不得把 Docker Compose 单机写成集群部署。",
            "不得改动草稿/需求中的角色、功能、实体、状态机与业务事实；不得删减范围功能，不得把 P2/延期项画成必做。",
            "不得只给文字描述、截图占位或“自行补全”的片段；每张图给完整可渲染源码；不把“核心业务/其他”当 ER 实体，空实体兜底标 `[假设]` 并用「用户 / 业务记录 / 操作日志」。",
        ],
    }
    return compose(ctx, spec)[0]


def _diagram_example(ctx: BuildContext) -> str:
    """详尽档示例：用本项目首批角色/功能/实体构造小型用例图 + 对照行 + 校正行。"""
    name = project_name(ctx)
    users = _all_users(ctx)
    scope_items = project_scope(ctx)
    ents = project_entities(ctx)
    u1 = users[0]
    u2 = users[1] if len(users) > 1 else "管理员"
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
    f1_id = "U1"
    f2_id = "U2"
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
    {f1_id}["{f1_label}"]
    {f2_id}["{f2_label}"]
    AUTH["登录 / 鉴权"]
  end
  {("R1")}(["{u1_label}"]) --> {f1_id}
  {("R1")} --> {f2_id}
  {("R1")} --> AUTH
  {("R2")}(["{u2_label}"]) --> {f2_id}
  classDef actor fill:#e8f1ff,stroke:#3b82f6,color:#1e3a8a
  classDef usecase fill:#f0fdf4,stroke:#16a34a,color:#14532d
  class R1,R2 actor
  class {f1_id},{f2_id},AUTH usecase
```

`LEGEND` 与校正清单节选：
| 图 | 图元/ID | 对应 REQ/UC/表 | 一致性结论 |
| --- | --- | --- | --- |
| 图 1 UC-D | R1、{f1_id}、AUTH | REQ-01、UC-01、{f1_label} | 覆盖范围功能；登录为公共 include |
| 图 5 ER-D | {e1_label}、{e2_label} | A05 表 `{e1} 对应表`、`{e2} 对应表` | 基数与 A05 外键一致（`[假设]` 待 A05 回填） |

| 图 | 草稿文件 | 节点校正 | 连线校正 | 布局/命名校正 |
| --- | --- | --- | --- | --- |
| 图 1 用例图 | `01-用例图.drawio` | 若缺「登录 / 鉴权」补 1 个用例节点 | 管理员角色补连后台/审批用例 | 角色左列、用例右列；用例名与范围项逐字一致 |
| 图 5 概念 ER | `05-概念ER图.drawio` | 实体名保留原名，属性补 PK/FK/UK | 核对 `{e1_label}→{e2_label}` 基数与连线方向 | 属性 snake_case；避免连线交叉 |

ER 片段（仅示意属性写法，完整实体/属性清单见第 6 节）：
```mermaid
{er}
```"""


# ---------------------------------------------------------------------------
# A05 数据库 Agent
# ---------------------------------------------------------------------------


def _dialect(ctx: BuildContext) -> dict[str, str]:
    raw = clean_text(ctx.project.get("database")).lower()
    nice = clean_text(ctx.stacks.get("database")) or "目标数据库"
    joined = f"{raw} {nice.lower()}"
    if "postgres" in joined or "pgsql" in joined:
        return {
            "key": "postgres",
            "name": nice if "postgres" in nice.lower() else "PostgreSQL 16",
            "ddl": "BIGINT GENERATED BY DEFAULT AS IDENTITY、TIMESTAMPTZ、NUMERIC(10,2)、COMMENT ON TABLE/COLUMN、部分唯一索引与表达式索引",
            "explain": "EXPLAIN (ANALYZE, BUFFERS)",
            "lock": "UPDATE ... WHERE status='on_sale' RETURNING 或 SELECT ... FOR UPDATE SKIP LOCKED",
            "isolation": "READ COMMITTED（默认）；下单锁定用条件更新避免长事务与锁升级",
            "search": "ILIKE 前缀/模糊；数据量小可不建 GIN/pg_trgm，先用 btree+前缀并避免 SELECT *",
            "unique": "部分唯一索引：CREATE UNIQUE INDEX uk_orders_active_product ON orders(product_id) WHERE status IN ('pending','confirmed')",
            "backup": "pg_dump -Fc 逻辑备份 + pg_restore 到临时库校验；迁移前做快照/备份点",
            "mig": "每个迁移文件单事务；CREATE INDEX CONCURRENTLY 需在事务外（演示数据可接受普通 CREATE INDEX）",
        }
    if "mysql" in joined or "maria" in joined:
        return {
            "key": "mysql",
            "name": nice if "mysql" in nice.lower() else "MySQL 8.0",
            "ddl": "BIGINT UNSIGNED AUTO_INCREMENT、DATETIME(3)、DECIMAL(10,2)、ENGINE=InnoDB DEFAULT CHARSET=utf8mb4、COMMENT、CHECK（8.0.16+ 生效）",
            "explain": "EXPLAIN ANALYZE",
            "lock": "SELECT ... FOR UPDATE 或 UPDATE ... WHERE status='on_sale'（注意索引与行锁范围）",
            "isolation": "REPEATABLE READ（InnoDB 默认）；业务唯一索引 + 条件更新兜底，避免间隙锁死锁",
            "search": "LIKE '%关键词%' 无法走 B+Tree；数据量小可接受，或前缀索引/FULLTEXT；避免 SELECT *",
            "unique": "生成列唯一索引：active_product_id BIGINT GENERATED ALWAYS AS (CASE WHEN status IN ('pending','confirmed') THEN product_id ELSE NULL END) STORED + UNIQUE KEY uk_orders_active_product (active_product_id)",
            "backup": "mysqldump --single-transaction --routines 备份 + 还原到临时库校验；迁移前快照",
            "mig": "DDL 隐式提交，先在备份后执行；大表加索引用 ALGORITHM=INPLACE, LOCK=NONE（演示数据可忽略）",
        }
    if "sqlite" in joined:
        return {
            "key": "sqlite",
            "name": nice if "sqlite" in nice.lower() else "SQLite 3",
            "ddl": "INTEGER PRIMARY KEY AUTOINCREMENT、TEXT、NUMERIC(10,2)、CHECK、FOREIGN KEY；每连接 PRAGMA foreign_keys=ON、journal_mode=WAL",
            "explain": "EXPLAIN QUERY PLAN",
            "lock": "BEGIN IMMEDIATE 串行写；UPDATE ... WHERE status='on_sale'",
            "isolation": "单写者串行（WAL 下读写并发）；写事务用 BEGIN IMMEDIATE，避免长事务",
            "search": "LIKE 前缀可用索引，前后模糊走全表；数据量小可接受，FTS5 可选",
            "unique": "部分唯一索引：CREATE UNIQUE INDEX uk_orders_active_product ON orders(product_id) WHERE status IN ('pending','confirmed')",
            "backup": "sqlite3 .backup 在线备份 + PRAGMA integrity_check；迁移前复制数据库文件",
            "mig": "SQLite 的 ALTER TABLE 能力有限：新增列/重建表须在事务内完成并校验行数",
        }
    return {
        "key": "generic",
        "name": nice,
        "ddl": "按目标数据库语法给主键、外键、唯一、CHECK、索引与注释；无方言细节时先声明假设",
        "explain": "EXPLAIN / 执行计划（按目标库调整）",
        "lock": "条件更新或 SELECT ... FOR UPDATE（按目标库能力调整）",
        "isolation": "默认隔离级别 + 条件更新/唯一索引兜底",
        "search": "按目标库选择前缀索引或全文索引；避免 SELECT *",
        "unique": "用唯一索引（含条件唯一）保证幂等与业务唯一",
        "backup": "迁移前逻辑备份并校验可恢复",
        "mig": "版本化脚本 + 事务（若支持）+ 回滚脚本",
    }


def _tables(ctx: BuildContext) -> tuple[list[str], str]:
    """按实体推导表清单（含 [假设] 辅助表），返回 (tables, 说明)。"""
    dom = _domain(ctx)
    if dom == "trade":
        tables = ["users", "categories", "products", "orders", "reviews", "messages", "reports", "audit_logs"]
        note = "`[假设]` 辅助表 categories/reports/audit_logs（分类/举报/审计，可裁剪）"
    elif dom == "booking":
        tables = ["users", "devices", "reservations", "repairs", "reports", "audit_logs"]
        note = "`[假设]` 辅助表 reports/audit_logs（举报/审计，可裁剪）"
    else:
        tables = ["users", "business_records", "audit_logs"]
        note = "实体/范围未填写：先给 `[假设]` 表 users/business_records/audit_logs，落地前与 A02 确认"
    return tables, note


def _states(ctx: BuildContext) -> str:
    dom = _domain(ctx)
    if dom == "trade":
        return (
            "商品 `on_sale→locked→sold/off_shelf`；订单 `pending→confirmed→completed/cancelled`（单件二手，唯一有效订单）；"
            "评价 1–5 星且 `order_id+reviewer_id` 唯一；用户 `active/banned`；消息以 `read_at` 判已读/未读"
        )
    if dom == "booking":
        return (
            "预约 `pending→approved→rejected/cancelled/returned`；设备 `available/reserved/in_use/maintenance`；"
            "报修 `open→in_progress→resolved`；用户 `active/banned`；审批/归还留痕用 `audit_logs`（`[假设]`）"
        )
    return (
        "范围未填写：按 `[假设]` 业务给出用户 `active/banned` 与业务记录 `pending→confirmed→completed/cancelled`；"
        "所有枚举值标 `[假设]` 待 A02 确认"
    )


def _queries(ctx: BuildContext) -> str:
    dom = _domain(ctx)
    if dom == "trade":
        return "商品列表（分类/关键词/价格/分页）、详情、买家/卖家订单、会话消息、评价列表、后台导出/统计"
    if dom == "booking":
        return "设备列表（实验室/状态/时段）、我的预约、审批待办、报修列表、后台统计/导出"
    return "业务记录列表/详情、我的记录、后台管理/导出（均为 `[假设]`，按 A02 确认）"


def build_database(ctx: BuildContext) -> str:
    name = project_name(ctx)
    scope_items = project_scope(ctx)
    scope = phrase(scope_items, "项目核心范围（未填写，按项目名称与背景推导并标 `[假设]`）")
    entities = phrase(project_entities(ctx), "用户 / 业务记录 / 操作日志（未填写，按项目名称与背景推导并标 `[假设]`）")
    users = phrase(_all_users(ctx), "用户（`[假设]`）")
    stacks = stacks_text(ctx)
    d = _dialect(ctx)
    db = d["name"]
    tables, table_note = _tables(ctx)
    table_text = "、".join(f"`{t}`" for t in tables)
    states = _states(ctx)
    queries = _queries(ctx)
    second = _second_core(ctx)
    compliance = clean_text(ctx.project.get("compliance")) or "等保 2.0 二级（课程模拟）与《个人信息保护法》最小必要原则"
    team, planned, elapsed, pct = team_text(ctx)
    raw_db = clean_text(ctx.project.get("database")) or "—"

    role = (
        "你是数据库架构师/DBA，按关系数据库理论与目标方言、等保 2.0 二级/个保法，"
        "输出可执行 DDL、字典、索引、事务、迁移回滚与测试；只做数据库层。"
    )

    extra_rows = [
        ("目标数据库与方言", f"{db}（database={raw_db}）"),
        ("数据表清单", f"{table_text}；{table_note}"),
    ]

    tasks = f"""1. **`ER-P` 物理 ER 与数据字典**：按实体「{entities}」/范围给表清单（主表+`[假设]` 辅助表）；逐表给字段/类型/约束/默认/枚举/敏感级别/脱敏/来源；附物理 `erDiagram`（PK/FK/UK+基数）。状态：{states}。
2. **`DDL` 建表与约束**：按「{db}」方言给可执行脚本：PK/FK（ON DELETE）/UNIQUE/CHECK/索引/注释；要点：{d['ddl']}。业务唯一：同一商品仅一个有效订单、同订单同评价人唯一、幂等键唯一（{d['unique']}）；手机/学号/邮箱密文+哈希+掩码，禁明文落库/日志/导出。
3. **`IDX` 索引与慢查询**：按查询（{queries}）给索引清单（表/列/类型/最左前缀/选择性/理由）；2–3 条慢查询与 `{d['explain']}`、优化对比、分页/排序/模糊搜索（{d['search']}）；阈值 `[假设]` 200 ms。
4. **`NORM` 范式检查**：逐表 1NF–3NF/BCNF；订单快照/评价汇总/消息冗余等反范式理由与一致性保障；不做无理由大宽表。
5. **`TX` 事务/隔离/幂等**：核心事务（下单锁定→订单→消息→审计；{second}；后台导出）给边界、隔离（{d['isolation']}）、锁（{d['lock']}）、幂等键、重试与补偿；并发下单/重复评价/重复提交给时序或伪代码。
6. **`MIG` 迁移与回滚**：版本化迁移（V1 init/V2 seed/V3 index…）、顺序与校验；回滚顺序（先索引/外键再表或前滚）、备份恢复（{d['backup']}）、RPO/RTO `[假设]`、迁移注意（{d['mig']}）、切换与回滚点。
7. **`TEST-DB` 一致性、边界与并发测试**：可执行用例（编号/前置/步骤/期望/证据），覆盖并发下单仅 1 成功、重复评价/幂等、外键/CHECK/边界、迁移重复执行与回滚校验、慢查询、脱敏不落日志/导出、备份恢复；关联 A08。
8. **种子数据与交接**：20–50 行可复现 seed（虚构/掩码 `138****8000`、`li***@example.edu.cn`、密码哈希、演示账号）；交接 A06–A12（字段/状态、接口/幂等、测试数据、日志/备份、安全、迁移/变更）；标 `[SE-DLD][SE-CODING][SE-TEST][SE-MAINT][TRACE][STACK]` 与 `[假设]`。"""

    output = f"""按 9 节输出；SQL 适配「{db}」并标 `sql`/`bash`，表/字段名与字典一致：
1. `ER-P`：表清单（用途/来源/PK/FK/行数预估）+ 字典（`字段|类型|约束|默认|枚举|敏感|脱敏/加密`）+ 物理 `erDiagram`。
2. `DDL`：按依赖顺序给可执行脚本（PK/FK/UNIQUE/CHECK/索引/注释/字符集/引擎/时区；敏感字段密文/哈希/掩码列；幂等/业务唯一索引）。
3. `IDX`：索引清单（表/列/类型/最左前缀/选择性/理由/查询）+ 2–3 条慢查询与执行计划、优化对比、分页/排序/模糊搜索、阈值与监控。
4. `NORM`：逐表 1NF–3NF/BCNF + 反范式字段/一致性保障 + 不采纳反例。
5. `TX`：事务清单（边界/隔离/锁/幂等键/补偿）+ 并发下单/重复评价/重复提交时序 + 死锁预防/重试。
6. `MIG`：版本迁移/顺序/校验、回滚脚本、备份恢复、RPO/RTO `[假设]`、演练与回滚后校验。
7. `TEST-DB`：`TC-ID|场景|前置|步骤|期望|证据`，覆盖并发/幂等/唯一/CHECK/边界/迁移/回滚/慢查询/脱敏/备份，标 A08 对应。
8. 种子与脱敏：seed 脚本、演示账号/密码哈希、重置方式、虚构/掩码；无真实 PII。
9. 交接与追溯：A06–A12；`[SE-DLD][SE-CODING][SE-TEST][SE-MAINT][TRACE][STACK]` 落点与 `[假设]`/待确认（保留期、归档、导出审批、备份频率）。"""

    concise_tasks = f"""1. 按实体「{entities}」/范围「{scope}」给物理 ER/字典、「{db}」可执行 DDL 与约束（PK/FK/UNIQUE/CHECK/枚举/敏感字段密文+哈希+掩码）、索引与慢查询（{d['explain']}、最左前缀）、1NF–3NF/BCNF 与反范式、事务/隔离/幂等（下单锁定/重复评价/幂等键）、迁移回滚（{d['backup']}）、一致性与边界测试、种子（虚构/掩码 `138****8000`）；标 `[SE-DLD][SE-CODING][SE-TEST][SE-MAINT]`。
2. 标 `[TRACE][STACK]`，交接 A06–A12 与 `[假设]`；SQL 按「{db}」方言，不混用。"""

    concise_output = f"""输出 9 节：`ER-P` 物理 ER+字典、`DDL`（{db}）、`IDX` 索引与慢查询、`NORM`、`TX` 事务/幂等、`MIG` 迁移回滚、`TEST-DB` 一致性/边界、种子与脱敏、交接。"""

    examples = _db_example(ctx)

    extended = [
        f"方言自检：所有 DDL/索引/事务/备份命令逐条对照目标方言（{db}）；不得混用 `AUTO_INCREMENT` 与 `IDENTITY`、`DATETIME` 与 `TIMESTAMPTZ`、`COMMENT ON` 与 MySQL 内联 `COMMENT`。",
        "约束闭环：同一商品仅一个有效订单、同一订单同一评价人唯一、幂等键唯一三类约束在 DDL/索引/TX 中必须前后呼应；CHECK 枚举与项目状态机逐值对应。",
        "敏感字段闭环：手机号/学号/邮箱的密文、哈希、掩码列与 A01 的 `SEC/MASK` 规则一致；日志、导出、种子数据中不得出现明文手机号/学号/真实姓名。",
        "并发与回滚演练：两个事务同时抢同一商品时仅 1 个成功；重复提交同一幂等键返回原订单；回滚后表结构/数据行数与迁移前一致；给出可复现命令与期望输出。",
        f"慢查询可验证：每条索引对应至少 1 条查询；`{d['explain']}` 输出中命中预期索引，避免全表扫描与 filesort/临时表（或说明数据量小可接受的理由）。",
        "迁移与一致性：V1→V3 按顺序在空库执行成功且重复执行幂等，回滚脚本可回上一版本、备份/恢复可执行并校验；表/字段与 A04 的 ER-D、A07 接口字段、A08 用例编号一致，冲突列待确认并回写 `LEGEND`。",
    ]

    rubric_notes = {
        "SE-DLD": "字典/物理 ER/DDL 细化到字段/类型/约束/基数，可直接建库并指导 A07。",
        "SE-CODING": "DDL 适配目标方言、可执行可重复；种子与敏感字段处理可落地。",
        "SE-TEST": "`TEST-DB` 覆盖并发/幂等/唯一/CHECK/边界/迁移/回滚/慢查询/脱敏，带期望与证据。",
        "SE-MAINT": "`MIG` 版本化迁移、回滚、备份恢复与 RPO/RTO 清晰可恢复。",
        "TRACE": "表/字段/约束回指实体、REQ 与 A04/A07/A08，交接可追溯。",
        "STACK": f"SQL/备份命令匹配「{db}」，不混用方言。",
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
            "数据字典覆盖全部表与关键字段（类型/约束/默认/枚举/敏感/脱敏）；物理 ER 与 A04 的 ER-D 一致。",
            f"DDL 可执行且适配「{db}」：PK/FK（ON DELETE）/UNIQUE/CHECK/索引/注释/字符集/时区齐全；业务唯一与幂等明确。",
            "`IDX` 含索引/慢查询/计划/优化对比；`NORM` 含 1NF–3NF/BCNF 与反范式理由；`TX` 含隔离/锁/幂等/重试/补偿与并发下单、重复评价、重复提交。",
            "`MIG` 含迁移/回滚/备份/RPO-RTO；`TEST-DB` 覆盖并发/幂等/唯一/CHECK/边界/迁移/回滚/慢查询/脱敏/备份；种子虚构掩码且哈希；交接 A06–A12、`[假设]` 与 `[SE-DLD][SE-CODING][SE-TEST][SE-MAINT][TRACE][STACK]` 齐全。",
        ],
        "acceptance": [
            "数据字典覆盖全部表与关键字段（类型/约束/默认/枚举/敏感/脱敏/来源）；物理 ER 与 A04 的 ER-D 一致。",
            f"DDL 可执行且适配「{db}」：PK/FK（ON DELETE）/UNIQUE/CHECK/索引/注释/字符集/时区齐全；业务唯一与幂等约束明确。",
            "`IDX` 含索引清单与 2–3 条慢查询/计划/优化对比；`NORM` 逐表 1NF–3NF/BCNF 与反范式理由；`TX` 含隔离/锁/幂等键/重试/补偿与并发下单/重复评价/重复提交。",
            "`MIG` 含版本迁移/校验/回滚顺序/备份恢复/RPO-RTO；`TEST-DB` 覆盖并发/幂等/唯一/CHECK/边界/迁移/回滚/慢查询/脱敏/备份恢复，带期望与证据。",
            "种子 20–50 行可复现、虚构/掩码且密码哈希；敏感字段全程密文/哈希/掩码；交接 A06–A12 并标 `[SE-DLD][SE-CODING][SE-TEST][SE-MAINT][TRACE][STACK]` 与 `[假设]`。",
        ],
        "constraints": [
            f"目标库固定「{db}」（第 2 节）；DDL/索引/事务/备份用该方言；资源有限（{team} 人 {planned} 周、第 {elapsed} 周/{pct}%），可落地可回滚优先。",
            "敏感字段不得明文落库/日志/导出/种子：手机/学号/邮箱密文+哈希+掩码（同 A01 `SEC/MASK`）；示例只用 `138****8000`、`li***@example.edu.cn`。",
            "每表须有 PK；FK/UNIQUE/CHECK/非空齐全；状态枚举与 A04/A02 状态机一致；反范式给理由与一致性保障。",
            "迁移可回滚并先备份；事务给隔离级别、锁、幂等键与补偿；测试带步骤与期望证据；只做数据库层。",
        ],
        "forbidden": [
            f"不得混用其他方言（PostgreSQL 写 `AUTO_INCREMENT`/MySQL 写 `IDENTITY`/SQLite 写 `COMMENT ON`）；不得交付不可执行伪 SQL。",
            "不得把手机号/学号/邮箱/消息评价/密码明文写入 DDL 默认值、日志、导出或种子；不得用真实 PII。",
            "不得省略回滚脚本、备份校验、并发幂等与 CHECK/唯一约束；不得用“加索引即可”“注意事务”等空话替代 SQL/计划；不得擅自新增表或改状态机（辅助表标 `[假设]`）。",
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
    ("postgres", "generic"): (
        "business_records",
        """CREATE TABLE business_records (
  id          BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
  user_id     BIGINT       NOT NULL REFERENCES users(id),
  title       VARCHAR(120) NOT NULL,
  detail      TEXT,
  status      VARCHAR(20)  NOT NULL DEFAULT 'pending'
              CHECK (status IN ('pending','confirmed','completed','cancelled')),
  created_at  TIMESTAMPTZ  NOT NULL DEFAULT now(),
  updated_at  TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX idx_business_records_user_created ON business_records (user_id, created_at DESC);""",
    ),
    ("mysql", "generic"): (
        "business_records",
        """CREATE TABLE business_records (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id     BIGINT UNSIGNED NOT NULL,
  title       VARCHAR(120) NOT NULL,
  detail      TEXT NULL,
  status      VARCHAR(20)  NOT NULL DEFAULT 'pending',
  created_at  DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at  DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  KEY idx_business_records_user_created (user_id, created_at),
  CONSTRAINT fk_business_records_user FOREIGN KEY (user_id) REFERENCES users(id),
  CONSTRAINT chk_business_records_status CHECK (status IN ('pending','confirmed','completed','cancelled'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;""",
    ),
    ("sqlite", "generic"): (
        "business_records",
        """CREATE TABLE business_records (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id     INTEGER NOT NULL REFERENCES users(id),
  title       TEXT NOT NULL,
  detail      TEXT,
  status      TEXT NOT NULL DEFAULT 'pending'
              CHECK (status IN ('pending','confirmed','completed','cancelled')),
  created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX idx_business_records_user_created ON business_records (user_id, created_at);""",
    ),
}


def _db_example(ctx: BuildContext) -> str:
    """详尽档示例：目标方言的 users + 主业务表 DDL、数据字典与并发测试节选。"""
    d = _dialect(ctx)
    key = d["key"] if d["key"] in _USERS_DDL else "sqlite"
    dom = _domain(ctx)
    if dom not in ("trade", "booking"):
        dom = "generic"
    biz_table, biz_sql = _BIZ_DDL[(key, dom)]
    users_sql = _USERS_DDL[key]
    dom_label = {"trade": "二手交易", "booking": "设备预约", "generic": "兜底业务（`[假设]`）"}[dom]
    if key == "postgres":
        users_note = "`BIGINT GENERATED BY DEFAULT AS IDENTITY` + `TIMESTAMPTZ` + `COMMENT ON`；手机号走“密文 + 哈希 + 掩码”三列"
        safe_user = "`138****8000`"
        seq_note = "部分唯一索引 `WHERE status IN ('pending','confirmed')` 保证同一商品仅一个有效订单"
    elif key == "mysql":
        users_note = "`BIGINT UNSIGNED AUTO_INCREMENT` + `DATETIME(3)` + InnoDB/utf8mb4；手机号走“密文 + 哈希 + 掩码”三列"
        safe_user = "`138****8000`"
        seq_note = "生成列 `active_product_id` + 唯一索引实现“同一商品仅一个有效订单”（MySQL 无部分索引）"
    else:
        users_note = "`INTEGER PRIMARY KEY AUTOINCREMENT` + `TEXT` + `PRAGMA foreign_keys=ON`；手机号走“密文 + 哈希 + 掩码”三列"
        safe_user = "`138****8000`"
        seq_note = "部分唯一索引 `WHERE status IN ('pending','confirmed')` 保证同一商品仅一个有效订单"
    return f"""**示例（目标方言：{d['name']}；领域：{dom_label}；仅示意字段/约束/脱敏/测试口径，请补全全部表）**

```sql
{users_sql}

{biz_sql}
```

- 方言落点：{users_note}。
- 并发/唯一约束：{seq_note}。
- 脱敏示例：数据字典里 `phone_mask` 用 `{safe_user}` 形式；`phone_enc` 只存密文、`phone_hash` 只用于等值查重，日志/导出/种子数据不得出现明文或真实号码。

数据字典节选：
| 表 | 字段 | 类型 | 约束 | 敏感级别 | 脱敏/加密 | 说明 |
| --- | --- | --- | --- | --- | --- | --- |
| users | phone_enc | VARCHAR(255) | NOT NULL | 高敏 | 应用层加密（AES-256-GCM） | 仅密文入库，密钥不入库/不进代码 |
| users | phone_mask | VARCHAR(20) | NOT NULL | 敏感 | 掩码展示 | 前端/导出只展示此列，如 `{safe_user}` |
| {biz_table} | idempotency_key | VARCHAR(64) | NOT NULL, UNIQUE | 内部 | 无 | 客户端/网关生成，重复提交返回原记录 |

一致性与并发测试节选：
| TC-ID | 场景 | 步骤（SQL/API） | 期望 | 证据 |
| --- | --- | --- | --- | --- |
| TC-DB-03 | 两买家并发抢同一商品 | 两事务同时执行条件更新（`UPDATE ... WHERE id=? AND status='on_sale'`），后各自建单 | 仅 1 个事务 affected=1 并成功建单；另一个 affected=0 返回 409，不产生第二条有效记录 | 事务日志 + `{biz_table}` 计数 + 唯一索引冲突日志 |

回滚与备份节选：
- 迁移前：`{d['backup']}`；回滚顺序：先回滚应用/停写 → 执行 down 脚本（先删索引/外键再删表，或按版本前滚修复）→ 校验行数与约束 → 恢复备份并做一致性校验。"""


BUILDERS = {
    "diagrams": build_diagrams,
    "database": build_database,
}
