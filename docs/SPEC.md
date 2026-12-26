# 智程提示词工坊 · 内部开发规范（SPEC）

> 面向团队协作者：产品口径、模块边界、内容契约、图纸接口与验收要求。
> 项目根目录：`D:\Projects\zhicheng-prompt-workshop`。运行环境：Python 3.14 标准库 + SQLite + 原生 HTML/CSS/JS，无外部网络、无 npm 构建、无第三方 Python 包。

## 0. 一句话产品

**智程提示词工坊**：面向软件工程 + 项目管理（PMBOK）双标准的 AI 项目全流程提示词编排工作台。输入项目档案，沿「立 → 绘 → 造 → 守 → 炼」五阶段串行生成 13 份可直接喂给 AI 的提示词，并输出 5 张图纸、EVM 挣值体检、变更影响矩阵与反馈迭代闭环。

核心原则：
- **确定性规则引擎**：串行编排、依赖门禁、上下文绑定、脱敏、校验、图纸、EVM 全部本地确定性计算；不把 Agent 协同交给自由发挥的大模型（防提示词互相污染）。
- **本地优先**：数据只存本机 SQLite；无账号、无遥测、无外网请求；mermaid 本地化。
- **证据可追溯**：每份提示词有上下文指纹、上游版本、版本历史、质检报告；每个课程评分点/工程门禁可定位。

## 1. 目录与所有权

```
app.py                     入口（Lead）
app/
  registry.py              阶段/Agent/评分点/选项/字段/交接（Lead，已冻结）
  store.py                 SQLite（Lead）
  compiler.py              BuildContext、上下文指纹、候选档位编译（Lead）
  services.py              项目规范化/校验/变更影响/状态/反馈分析（Lead）
  orchestrator.py          串行生成、依赖门禁、重生成、反馈联动（Lead）
  server.py                HTTP API + 静态文件（Lead）
  seed.py                  种子数据（Lead）
  content/
    common.py              提示词骨架与 compose（Lead，已冻结）
    initiation.py          A01 privacy / A02 requirements / A03 evm（content-a）
    design.py              A04 diagrams / A05 database（content-a）
    build.py               A06 frontend / A07 backend / A08 version / A09 logging（content-b）
    assure.py              A10 security / A11 docs（content-b）
    retro.py               A12 change / A13 feedback（content-b）
    __init__.py            BUILDERS 映射（Lead）
  engine/
    masking.py             脱敏（Lead，已冻结）
    evm.py                 挣值（Lead，已冻结）
    mermaid.py             Mermaid 基础校验（diagram-engineer）
    drawio.py              DrawIO 构建与校验（diagram-engineer）
    diagrams.py            五张图纸总入口（diagram-engineer）
    validator.py           提示词质检（Lead）
    exporter.py            导出 ZIP（Lead）
web/                       index.html + assets + vendor（frontend-artisan）
docs/                      AI 设计稿、系统说明、API、UI brief（Lead）
tests/                     自动化测试（Lead + 各自测试）
```

**写作用域纪律**：只改自己名下的文件；需要改公共文件时先告知 Lead。不要删除或重写他人文件。

## 2. Agent 清单与内容要求

阶段：1 立项与规划「立」、2 规划设计「绘」、3 开发实现「造」、4 测试运维「守」、5 复盘迭代「炼」。
精确的 deps / produces / rubric / gates / fields 以 `app/registry.py` 为准（不要重复写死）。每个 builder 必须让提示词**真正覆盖本 Agent 的 produces**，并显式标注课程评分点与门禁代码。

| ID | key | 名称 | 阶段 | 核心内容要求 |
|---|---|---|---|---|
| A01 | privacy | 脱敏预检 Agent | 1 | 敏感信息盘点（字段/类型/用途/最小必要/处理方式）、脱敏与展示规则、等保/个保法硬红线、泄漏应急、给 A02/A10 的交接。只看到已脱敏预览，禁止还原。标注 `[SEC][TRACE]`。 |
| A02 | requirements | 需求立项 Agent | 1 | 角色/干系人 STK、功能需求 REQ（含优先级、验收标准）、非功能需求 NFR（量化：性能/安全/可用/可维护/兼容）、用例 UC（主成功/异常）、范围边界与“不做”清单、初期风险与假设、验收口径。ID 可追溯，结合团队规模/周期做范围收敛。 |
| A03 | evm | 挣值分析 Agent | 1 | 先引用 `ctx.evm` 给定数字（禁止改数，必须展示公式与计算）；WBS + 工作包 + 负责人/交付物；里程碑/甘特图（Mermaid gantt 或表格）与关键路径；风险登记册；RACI；沟通计划；采购/外部资源；变更控制；针对 SPI/CPI 的纠偏动作。 |
| A04 | diagrams | 图纸生成 Agent | 2 | 五张图：用例图、功能模块图、架构图、顺序图、概念 ER 图；每张给完整 **Mermaid 源码**（可直接渲染）；给出与 REQ/实体/模块的一致性对照；DrawIO 精修清单（平台已预生成 5 份 `.drawio` 草稿，说明如何校正节点/连线/布局；可选给出用例图与 ER 图两份 mxfile 片段）；校验清单。 |
| A05 | database | 数据库设计 Agent | 2 | 物理 ER/数据字典、目标数据库方言 DDL、约束、索引与慢查询、范式检查与反范式理由、事务边界/隔离级别/并发幂等、迁移与回滚脚本、数据一致性/边界测试、敏感字段与脱敏、种子数据、交接。 |
| A06 | frontend | 前端开发 Agent | 3 | 页面地图/信息架构、路由与 RBAC、组件树、状态管理、**前端 API 需求清单**（交给 A07 定稿，标 `[待后端确认]`）、表单校验对齐 ER、TDD 用例、加载/空/错误态、可访问性、埋点与错误边界、可运行代码骨架（声明的前端栈）。 |
| A07 | backend | 后端开发 Agent | 3 | 承接并**定稿**前端 API 需求（DIFF-API：采纳/修改/新增及理由）、接口契约（REST/OpenAPI、错误码、分页、幂等、鉴权/RBAC）、分层与目录、数据访问与事务（对齐 A05）、统一异常、TDD 测试、日志 traceId、可运行代码骨架（声明的后端栈）、配置与密钥安全。 |
| A08 | version | 版本管理 Agent | 3 | 适配小团队的分支模型与保护规则、Commit/PR/Review 规范、SemVer 与发布流程、CHANGELOG（Keep a Changelog）、发布/回滚/热修 Runbook、数据库迁移与日志埋点同步清单、课程证据（提交/PR/发布记录）。 |
| A09 | logging | 日志规范 Agent | 3 | 日志分级与触发场景、JSON 字段标准（traceId/requestId/服务/模块/错误码/耗时）、前后端埋点清单、敏感字段脱敏与采样、数据库慢查询/审计日志、告警阈值与通知、排障 Runbook、日志测试用例、与 A08 版本/回滚联动。 |
| A10 | security | 安全质量 Agent | 4 | 资产/信任边界与 STRIDE 威胁模型；OWASP Top 10 / ASVS / 等保 2.0 控制项落到本项目；质量门禁与测试矩阵（单测/集成/契约/E2E/安全/性能/数据一致性/边界/并发）；TDD 与测试数据；容灾备份 RPO/RTO、降级；回滚与演练；上线 Go/No-Go 检查单；风险联动；证据清单。 |
| A11 | docs | 文档对齐 Agent | 4 | 文档包：需求说明书、概要/详细设计文档、测试报告、运维手册、用户/验收文档、项目总结；章节与来源产物映射；需求→设计→代码→测试→部署→验收追溯矩阵；课程评分点→证据表（每项评分点对应产物/截图/记录）；一致性检查（EVM 数字、实体、接口、版本、术语）；答辩演示与 Q&A 要点；未验证项如实标注。 |
| A12 | change | 变更感知 Agent | 5 | 读取 `ctx.changes` / `ctx.active_change`：有 open 变更时输出变更单、字段 diff（脱敏）、直接/传递影响矩阵、重生成顺序、图纸/迁移/接口/日志/版本/文档同步清单、回归与回滚、审批沟通、审计；无变更时输出监控/触发规则/影响映射；最新已 resolved 时输出闭环复核。 |
| A13 | feedback | 反馈迭代 Agent | 5 | 读取 `ctx.feedback`：总体复盘、按问题标签做根因诊断（过长→预算/详细度、栈不适配→上下文、评分点缺失→rubric 等）、逐 Agent/逐段落的模板修订建议、生成偏好调整（详细度/预算/示例/额外检查）、迭代优先级与效果指标、防止过拟合；无反馈时给采集方案与基线。 |

### 2.1 Builder 契约（content-a / content-b 必读）

文件内函数：
```python
from .common import BuildContext, compose, masking_lines, evm_block, feedback_block, changes_block

def build_privacy(ctx: BuildContext) -> str:
    spec = {
        "role": "...",                # 2–4 句，第一人称“你是一名…”，含专业标准与边界
        "tasks": "...markdown...",     # 标准档；编号任务 + 必要子项；明确逐项交付物
        "output": "...markdown...",    # 标准档；逐节输出结构，尽量给表格列/字段/代码块要求
        "acceptance": ["...", ...],    # 4–7 条本 Agent 专属验收项
        "constraints": ["...", ...],   # 3–5 条本环节附加硬约束
        "forbidden": ["...", ...],     # 2–4 条本环节专属禁止项
        "concise_tasks": "...",        # 精简档（必须有，约为标准档 50–65%）
        "concise_output": "...",       # 精简档输出（压缩为一屏可执行结构）
        "examples": "...",             # 详尽档附录 A；1 个高质量小示例（表格/代码片段/片段对照）
        "extended": ["...", ...],      # 详尽档附录 B；4–6 条额外检查
        "rubric_notes": {"SE-REQ": "...", ...},  # 可选；覆盖 composer 默认 align，强调本 Agent 怎么交付
        "context_extra": [("标签", "值"), ...],  # 可选；补充上下文行（如 A03 的 EVM 明细、A12 的变更摘要）
        "upstream_extra": "...",        # 可选；接口/图纸草稿等额外衔接说明
        "next_note": "...",            # 可选；下一步特别提醒
    }
    text, _meta = compose(ctx, spec)
    return text
```
- 不要自己写上下文/评分点/约束/验收/禁止的通用骨架（由 `compose` 统一生成）；`acceptance`、`constraints`、`forbidden` 只写**本 Agent 特有**的条目，通用条目 composer 会追加。
- 可用 helper：`masking_lines(ctx)`、`evm_block(ctx)`、`feedback_block(ctx)`、`changes_block(ctx)`、`ctx.evm`、`ctx.labels`、`ctx.stacks`、`ctx.masking`、`ctx.feedback`、`ctx.changes`、`ctx.active_change`、`ctx.upstream`、`ctx.project`（已脱敏）。
- **确定性**：只能依赖 `ctx`；不读当前时间/随机数/文件/环境变量；同样的 ctx 必须产出同样的文本。
- **禁用占位符**：正文不得出现 `{{`、`}}`、`[待填写]`、`[请填写]`、`undefined`、`None`；需要假设时写 `[假设]` 并在任务中要求列出。
- **禁止真实敏感数据**：示例统一用 `138****8000`、`li***@example.edu.cn` 等；不得把 `ctx.project.raw_notes` 原文当示例（它已脱敏，但仍不要照抄个人姓名）。
- **必须引用项目真实信息**：至少出现项目名称、技术栈标签、核心范围/实体中的若干具体词，禁止写成通用模板；A04 必须出现具体角色/功能/实体；A03 必须出现精确 EVM 数字；A12 必须基于 `ctx.changes` 的具体字段；A13 必须基于 `ctx.feedback` 的统计与标签。
- **评分点落点**：除 composer 第 5 节表格外，建议在 tasks 中用 `[SE-REQ]`、`[PM-COST]` 等标注交付物；输出格式中要求 AI 也在产物中标注。不要遗漏本 Agent 的 `produces` 任何一项。
- **档位与预算**（`estimate_tokens` 估算）：精简 ≤ 2400；标准 ≤ 3800；详尽 ≤ 5600。目标：精简 1900–2350；标准 3100–3700；详尽 4400–5400（留缓冲）。若某档超预算，先压缩重复措辞，不要砍掉硬约束/评分点/验收。`examples` 仅在详尽 + `include_examples` 时出现。
- **结构**：tasks/output 用 Markdown；输出格式要具体到“表格列 / 每节必含元素 / 代码块语言”，让 AI 的输出能直接进文档；避免“请详细分析”这类空话。
- 每个 builder 在模块末尾提供 `BUILDERS = {"privacy": build_privacy, ...}`（便于测试）；`app/content/__init__.py` 由 Lead 汇总，不要改。
- 请自测：构造真实 ctx（可临时写脚本读取两个模板项目，手工设 upstream 版本），检查三档 token、每个 `produces` 是否被提及、无占位符、无真实性敏感串。Lead 后续提供 `tools/check_prompts.py` 做全量检查。

### 2.2 内容质量红线
- 专业、可执行、面向 AI 下指令；不写“这个提示词的作用是…”之类的元说明。
- 每份提示词必须解决“AI 拿到后知道**做什么、怎么做、按什么格式交、怎么算过**”，而不是只列知识点。
- 平衡“详尽”和“不臃肿”：优先可验收的表格字段、ID 规则、边界场景；示例只放在详尽档附录。
- 与上下游互补：不重复替下游写完整内容；只给交接摘要与约束。
- 面向课程作业：明确指出可直接用于需求说明书/设计文档/测试报告/答辩的产物与证据；同时尊重真实项目约束（小团队、课程周期）。

## 3. 图纸引擎契约（diagram-engineer）

文件：`app/engine/mermaid.py`、`app/engine/drawio.py`、`app/engine/diagrams.py`、`tests/test_diagrams.py`。不要改 `evm.py` / `registry.py` / `common.py`。

```python
# app/engine/diagrams.py
def build_diagrams(project: dict) -> list[dict]: ...
```
- 入参 `project` 为**已脱敏**的项目字典（含 id/code/name/description/target_users/scope/entities/frontend_stack/backend_stack/database/diagram_tool/deployment 等）；不得读取外部状态；确定性输出。
- 返回 5 张，固定顺序与 key：
  1. `use_case` 用例图（Mermaid `flowchart LR` + subgraph 系统边界，角色与用例节点，`classDef`/`class` 点缀；至少覆盖 scope 的全部功能与 target_users 角色）
  2. `module` 功能模块图（`flowchart TB`；根 → 按关键词归组的功能模块 → 功能；模块名可参考：商品中心/交易中心/消息中心/评价与信用/管理后台/用户与权限/预约中心/设备与借阅/报修与运维/数据与统计；未匹配归“核心业务”；全部功能必须出现）
  3. `architecture` 架构图（`flowchart TB`；表现层 → 接入与安全层 → 应用层（按功能模块）→ 数据与基础设施；标签使用真实前端/后端/数据库/部署技术；包含安全、日志、备份/回滚等运维要素；不要发明未声明的中间件如 Redis/Kafka，除非作为可选标注）
  4. `sequence` 顺序图（`sequenceDiagram`；以第一个核心功能为主线：用户 → 前端（真实栈）→ 后端（真实栈）→ 业务/服务 → 数据库 → 日志/审计；包含鉴权/参数校验、事务、异常 `alt` 分支、脱敏日志 `Note`；用中文角色名与准确技术名；`autonumber`）
  5. `er` 概念 ER 图（`erDiagram`；中文实体名 + 英文字段/类型；已知实体用内置属性库：用户 USER、商品 PRODUCT、订单 ORDER、评价 REVIEW、消息 MESSAGE、分类 CATEGORY、设备 DEVICE、预约 RESERVATION、报修 REPAIR、审批 APPROVAL；未知实体使用通用字段并在 notes 标注“草稿，需按业务校准”；至少覆盖 project.entities 全部实体；关系标签中文；Mermaid ER 属性语法 `类型 字段名 PK/FK "注释"`）
- 每项返回：
```python
{
  "key": "use_case", "id": "D1", "no": 1, "title": "用例图", "kind": "use_case",
  "caption": "一句话说明这张图回答什么问题",
  "mermaid": "flowchart LR\n...",
  "drawio": "<mxfile ...>...</mxfile>" | None,
  "drawio_filename": "01-用例图.drawio",
  "validation": {"ok": True, "issues": []},     # 含 mermaid + drawio 校验结果
  "notes": ["口径说明/校准提示", ...],
  "entities": [...], "features": [...],          # 供追溯/测试（可选）
}
```
- 所有 Mermaid 源码必须能被本地 mermaid v11 实际渲染（Lead/QA 会在 Chromium 中验证）；使用安全语法：节点/标签用双引号包裹，避免未转义 `[]{}()`；`erDiagram` 实体名含中文已验证可行；属性行格式 `string title "标题"`、`int id PK "主键"`。不要使用 `%%{init}%%` 等可能出问题的指令；不要依赖外链图片。
- DrawIO：生成完整可导入的 `<mxfile host="app.diagrams.net" ...><diagram ...><mxGraphModel ...><root>...</root></mxGraphModel></diagram></mxfile>`，每个 cell 有唯一 id、vertex 有 geometry、edge 的 source/target 存在且在同一 diagram；中文标签 `html=1` 时避免裸 `<`/`&`（做 XML 转义）；5 张图都尽量提供 DrawIO（顺序图可用 lifeline 节点 + 按 y 比例连线；如实在不稳，可退化为“消息序号表格 + 角色泳道”的可编辑布局，但必须在 notes 说明）。文件名中文可含 `01-用例图.drawio` 等；`drawio_filename` 由你给。
- `mermaid.py`：至少提供 `validate_mermaid(code) -> {"ok": bool, "issues": [...]}`：检查首个非空行为 `flowchart`/`sequenceDiagram`/`erDiagram` 等、括号/引号配对、`subgraph` 与 `end` 数量、箭头/节点结构基本完整、无 `{{`/`}}`、长度合理。不要假装做完整解析，但能拦住明显错误。
- `drawio.py`：`build_drawio(diagram_key, model) -> str` 或等价实现 + `validate_drawio(xml) -> {"ok": bool, "issues": [...]}`：XML 可解析、mxfile/diagram/mxGraphModel/root 存在、cell id 唯一、edge source/target 有效、vertex 有 geometry、至少 N 个节点；不得使用 `<script>` / 外链。
- 视觉质量：Mermaid 预览是主展示，节点别超过 ~40 个；长标签可截断；层级清晰；配色在 `%%{init}%%` 不使用的前提下通过 CSS/主题统一（由前端给图容器配色；Mermaid 用 `theme: base` variables 配置）。图内不要渲染 HTML 标签（除 `<br/>` 如确需；尽量用短标签）。
- 测试（`tests/test_diagrams.py`，unittest）：
  - 两个种子项目（可用 registry.PROJECT_TEMPLATES 的 data，补 id/code）均返回 5 图且 key 顺序正确、validation.ok、Mermaid 首行正确、DrawIO XML 可解析、边引用有效；
  - 第二项目（Spring/MySQL）架构图中出现 Spring Boot / MySQL；第一项目出现 FastAPI / PostgreSQL / Vue 3；
  - ER 覆盖 entities；用例/模块覆盖 scope 全部功能；顺序图含 `alt` 与 traceId/日志；
  - 边界：空 scope/entities/target_users 不崩溃且有兜底；超长/带括号/英文名称不破坏 Mermaid；未知实体出现通用字段与 notes 提示；
  - 不泄露 raw_notes（即使传入带 PII 的 project，图中不出现 raw_notes 内容）。
- 交付前自测；若能用 Playwright 验证 Mermaid 渲染更好（可选，Lead/QA 会最终验证）。完成后消息 Lead 汇报：文件、5 图 key、已知限制、测试命令与结果。

## 4. 后端 / API / 前端
见 `docs/API.md` 与 `docs/UI-BRIEF.md`（Lead 维护）。前端只消费 `http://127.0.0.1:8787/api`，全部本地资源（mermaid 在 `web/vendor/mermaid.min.js`），不引用任何 CDN/外链字体/图片。

## 5. 验收与质量门禁
- 注册表自检 0 错误；13 份提示词三档全部可编译，标准档无预算 warning（允许个别 ≤ +2% 的合理误差，目标 0）；每份提示词质检 pass（无 fail；warn 仅允许“个性化提醒”类，预算/绑定/结构/评分点/追溯/敏感必须通过）。
- 两个种子项目可展示：主项目全链路 + 变更 + 反馈；第二项目只完成前两阶段；切换不串项。
- 全部 API 冒烟通过；导出 ZIP 可解压且内容完整；浏览器无 console error；1440×900 与 390×844 无横向溢出；Mermaid 5 图实际渲染成功。
- 文档：`docs/AI-系统设计稿.md` 可直接复制喂给 AI（含最终名字、13 Agent、规则引擎、变更/反馈、课程适配、落地路线、验收用例）；README 可让用户一条命令启动。
