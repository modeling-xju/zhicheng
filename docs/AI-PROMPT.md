# 智程提示词工坊 · AI 开发稿（可直接喂给 AI）

> 版本：v1.0（2026-12-25）  
> 用途：把整篇文档粘贴给 AI（Claude / GPT / DeepSeek 等），让它在「软件工程 + 项目管理」双标准下，生成或复刻一套**全流程提示词自动生成多 Agent 编排平台**。  
> 本稿与仓库中的可运行原型一一对应；文末附「短版摘要」与「喂给 AI 的开工指令」，时间紧时可只贴第 0、4、6、7、15、16、18 节与附录 A。

---

## 0. 一句话定位

**智程提示词工坊（Zhicheng Prompt Atelier）** 是一个本地运行、可回溯、可闭环的「AI 项目提示词编排台」：输入项目档案，按「立 → 绘 → 造 → 守 → 炼」五阶段，串行驱动 13 个专属 Agent，生成覆盖软件工程全生命周期与项目管理十大知识领域的**可直接复制给 AI 的高质量提示词**；项目档案一改，系统自动算出影响面、生成变更单、按依赖顺序重生成，并用反馈反向迭代模板与偏好。

- 不是「让 AI 直接写项目」，而是「让 AI 在正确阶段拿到正确、完整、合规、不串项的提示词」。
- 不是又一个通用聊天壳，而是把**提示词工程**做成可追踪的工程流水线：有版本、有依赖、有质检、有变更影响分析、有反馈闭环、有导出交付。
- 默认纯本地规则引擎（确定性、离线、可复现）；配置 `ZC_LLM_API_KEY` 后可选用 DeepSeek 做「润色」，失败自动回退规则引擎。

---

## 1. 背景、目标与边界

### 1.1 要解决的痛点

用 AI 做课程项目或实战项目时，80% 的时间耗在「凑提示词」而非写代码：

1. 提示词散落在多个对话里，需求、数据库、前后端、图纸、日志、版本管理各说各话，接口和字段对不上。
2. 每次做新项目都要重写一遍「需求分析、ER 图、接口设计、测试用例、运维手册、课程评分点」的提示词，重复劳动。
3. 改了一个需求字段（比如加「评价信用」），不知道哪些提示词过期了，只能全量重来或漏改。
4. 生成的提示词没有约束和验收标准，AI 输出缺评分点、偏离技术栈、画不出图、泄露敏感信息。
5. 跑完项目后不知道哪条提示词好用，经验无法沉淀，下一次仍然从零开始。
6. 软件工程与项目管理两门课的要求混在一起，作业评分点（需求、概设、详设、测试、文档、PMBOK）容易漏。

### 1.2 目标（可验收）

- 输入 22 个项目字段 + 3 项生成偏好，生成 13 条、每条 3000–7000 token 级别的结构化提示词。
- 每条提示词：绑定项目上下文、覆盖本 Agent 全部 `produces` 产物、对齐 SE/PM 评分点与门禁、列出上游依据与下游交接、含 6 条以上验收标准与硬约束、可直接复制执行。
- 支持三档详略（精简 3200 / 标准 5000 / 详尽 6800 tokens，范围 1800–7200），三档均满足硬约束与验收，不做「精简档就缩水」。
- 支持五张图纸（用例图、功能模块图、系统架构图、顺序图、概念 ER 图）：Mermaid 实时渲染 + DrawIO 可编辑下载 + 语法与一致性校验。
- 元数据一改，自动计算直接命中 + 传递影响 → 生成变更单 → 按依赖拓扑重生成；旧版本保留；变更可闭环、可回退。
- 反馈（五档评分 + 问题标签 + 结果 + 评论）→ 确定性规则生成模板建议 → 一键采纳 → 写回偏好 → 全链路升级版本 → A13 反馈迭代 Agent 复盘。
- 提示词质检 100 分制（fail −20 / warn −5），覆盖脱敏泄漏、跨项目串数据、结构/角色、评分点、产物、上游、预算、技术栈、图纸语法。
- 一键导出交付包 ZIP：13 条提示词 + 版本说明 + 图纸（Mermaid + DrawIO）+ 变更/反馈报告 + 档案快照。
- 全流程本地运行：Python 3.11+ 标准库 + SQLite，无 Node 构建、无外部 CDN、无 API Key 也可用；`python run.py` 一条命令启动。

### 1.3 非目标（明确不做，避免跑偏）

- 不做多人协作/账号体系/权限后台（本地单用户；数据仅在本机 SQLite）。
- 不直接替用户写完整业务系统代码；只生成「喂给 AI 的提示词」与配套图纸/报告。
- 不接入真实漏洞扫描器、真实云资源或真实支付；安全、容灾、采购等以「可执行的提示词要求」形式交付。
- 不做在线大模型训练/微调；反馈闭环通过**规则引擎 + 偏好/附加检查 + 模板版本**落地，LLM 只做可选润色。
- 评分点模型内置 SE 7 项 + PM 11 项 + 门禁 6 项，允许按课程扩展，但不内置某所学校的私有评分细则。

---

## 2. 名称与视觉定位

- 中文名：**智程提示词工坊**；英文：**Zhicheng Prompt Atelier**；缩写：ZC。
- 关键词：立 · 绘 · 造 · 守 · 炼；「智程」= 智能化项目全流程，「工坊」= 可拆可装的提示词工艺。
- 视觉：东方编辑台 / 档案工坊。深松绿 `#1f4d3d` 侧栏、宣纸米白 `#f3efe4` 纸面、朱砂红 `#c4472d` 印章、墨黑正文、宋体大标题 + 无衬线正文、细线表格。避免赛博霓虹与通用 SaaS 紫。
- 语言：中文界面；提示词正文中文；保留英文技术术语（API、ER、SPI、CPI、RACI、WBS 等）。

---

## 3. 方法论：双标准 + 门禁 + 三档

### 3.1 软件工程 7 项（SE）

| 代码 | 名称 | 提示词必须落到 |
|---|---|---|
| SE-REQ | 需求分析 | 可验收功能/非功能需求、用例、需求 ID 与假设 |
| SE-HLD | 概要设计 | 分层架构、模块边界、接口/数据流、选型理由 |
| SE-DLD | 详细设计 | 表结构、ER/顺序图、事务边界、异常与回滚 |
| SE-CODING | 编码实现 | 可运行、分层清晰、命名规范、严格对齐声明技术栈 |
| SE-TEST | 测试验证 | 用例、TDD 顺序、缺陷修复路径、可复核证据 |
| SE-MAINT | 运行维护 | 日志、版本、部署、回滚、监控与迭代 |
| SE-DOC | 文档规范 | 需求/设计/测试/运维/验收文档 + 追溯矩阵 |

### 3.2 项目管理 11 项（PMBOK 十大知识领域 + 变更）

`PM-INTEGRATION` 整合、`PM-SCOPE` 范围、`PM-SCHEDULE` 进度、`PM-COST` 成本、`PM-QUALITY` 质量、`PM-RESOURCE` 资源、`PM-COMMS` 沟通、`PM-RISK` 风险、`PM-PROCUREMENT` 采购、`PM-STAKEHOLDER` 干系人、`PM-CHANGE` 变更。

### 3.3 六道门禁（Gates）

| 代码 | 名称 | 含义 |
|---|---|---|
| SEC | 安全与隐私合规 | 最小必要、脱敏、鉴权、审计、等保 2.0；不输出真实敏感信息 |
| TRACE | 全链路追溯 | 稳定 ID，建立「上游 → 本阶段 → 下游」交接 |
| DIAGRAM | 图纸可执行 | Mermaid/DrawIO 可渲染，图例/实体与档案一致 |
| STACK | 技术栈适配 | 严格对齐声明的前后端、数据库、部署，不静默替换 |
| CHANGE | 变更可重生成 | 可定位、影响可计算、重生成有顺序、结果可回滚 |
| FEEDBACK | 反馈可迭代 | 反馈可归因、建议可应用、效果可验证且可回退 |

### 3.4 课程档位（course_profile）

- `dual`：软件工程 + 项目管理双标准（默认，覆盖最全，评分点与证据要求最多）。
- `se`：软件工程为主，弱化 PM 文档但保留进度/风险。
- `pm`：项目管理为主，弱化代码细节但保留架构/测试验收口径。
- 每个 Agent 有 `rubric`（评分点代码）与 `gates`（门禁代码）；提示词必须逐条回应，并在质检中核对覆盖率。
- 输出包含「课程评分证据清单」：每个评分点对应到哪条提示词、哪份文档、哪张图、哪段测试证据（A11 文档对齐 Agent 汇总）。

### 3.5 三档详略（detail_level）

| 档位 | 默认预算 | 目标 | 说明 |
|---|---|---|---|
| 精简 concise | 3200 | 约 2.9k–3.2k | 保全部硬约束、产出、验收；合并解释与示例 |
| 标准 standard | 5000 | 约 4.3k–5.0k | 默认；完整结构 + 必要示例 |
| 详尽 detailed | 6800 | 约 5.5k–6.8k | 追加扩展检查、反例、完整示例与更细的交付模板 |

- `token_budget` 可手动覆盖（1800–7200，步进 200）；三档只是初始值，最终以质检的预算/长度检查为准。
- 预算约束：`tokens ≤ budget` 为 pass；超出 ≤15% 记 warn；超出 >15% 记 fail（`length`）。
- 三档都必须含：角色、项目上下文、上游摘要、评分点、任务/产出、硬约束、禁止项、验收标准、输出格式、下一步交接、绑定注释。不得因精简而丢硬要求。

### 3.6 每条提示词的固定骨架

1. **标题与版本头**：项目、Agent、档位、版本、生成时间、上下文指纹、绑定注释。
2. **角色设定**：以「本环节专家 + 交付负责人」口吻工作，明确不做越界的事。
3. **项目上下文**：只含脱敏后的档案事实（名称、类型、课程档位、背景、用户、范围、实体、技术栈、数据库、部署、团队、周期、预算/成本、合规、额外要求）。
4. **上游依据**：上游 Agent 的产出摘要 + 版本号 + 稳定 ID；不整段粘贴旧提示词，避免污染。
5. **本环节任务与产出**：逐条列出 `produces`（编号、名称、必须包含的字段/小节），每条都可勾选验收。
6. **评分点与门禁**：逐项写出本 Agent 的 SE/PM 评分点与 gate 要求，并说明如何证明。
7. **硬约束**：技术栈、数据库、合规、脱敏、可回滚、不触碰敏感数据、引用上游事实、保持 ID 稳定、输出必须可执行。
8. **禁止项**：不得编造未声明字段/实体、不得切换技术栈、不得输出真实 PII、不得用占位符 `{{}}`、不得只给原则不给可执行模板、不得省略验收标准等。
9. **全局验收标准**：6 条以上可核对的验收项（含课程评分点、证据、格式、可运行性、安全、回滚）。
10. **输出格式**：Markdown 标题层级、表格列、代码块语言、ID 命名（如 `REQ-01`、`API-01`、`TC-01`、`RISK-01`）。
11. **下一步交接**：告诉 AI 执行完本提示词后，把哪些内容交给下游 Agent（附下游清单）。
12. **绑定与结束注释**：`<!-- ZC-BIND project=... code=... agent=... v=... -->` + 固定收尾（「先复述约束与假设，再开始；不确定处标 `[假设]`，不要编造」）。

---

## 4. 五阶段 × 十三 Agent 编排

> 执行顺序严格串行（拓扑排序 + 上游锁）：`privacy → requirements → evm → diagrams → database → frontend → backend → version → logging → security → docs → change → feedback`。  
> 阶段归属仅用于界面分组；A10 安全依赖 privacy 与全链路产物、A12/A13 依赖全链路，属于自然的跨阶段汇合，不改变串行顺序。

| 阶段 | 序号 | ID | 徽记 | Agent | Key | 依赖（上游） | 核心产物（produces） |
|---|---|---|---|---|---|---|---|
| 立 · 立项与规划 | 01 | A01 | 脱 | 脱敏预检 Agent | privacy | — | 敏感信息盘点与分级；脱敏对照与展示规则；安全红线与合规检查 |
| 立 · 立项与规划 | 02 | A02 | 需 | 需求立项 Agent | requirements | privacy | 需求规格清单；角色与用例清单；干系人登记册；初期风险与假设；验收标准与范围边界 |
| 立 · 立项与规划 | 03 | A03 | 挣 | 挣值分析 Agent | evm | requirements | WBS 与工作包；里程碑与甘特图；EVM 基线与偏差；风险登记册；RACI 与资源计划；沟通与干系人计划；采购/外部资源计划；变更控制与基线 |
| 绘 · 规划设计 | 04 | A04 | 图 | 图纸生成 Agent | diagrams | requirements, evm | 用例图；功能模块图；架构图；顺序图；概念 ER 图；可导入源码；图例与一致性说明 |
| 绘 · 规划设计 | 05 | A05 | 库 | 数据库设计 Agent | database | requirements, diagrams | 物理 ER 与数据字典；建表 DDL 与约束；索引与查询优化；范式检查与权衡；事务边界与锁；迁移与回滚脚本；数据一致性测试 |
| 造 · 开发实现 | 06 | A06 | 前 | 前端开发 Agent | frontend | requirements, diagrams, database | 页面地图与信息架构；路由与权限守卫；组件树与状态设计；前端 API 需求清单；前端 TDD 与测试；前端埋点与错误边界 |
| 造 · 开发实现 | 07 | A07 | 后 | 后端开发 Agent | backend | requirements, diagrams, database, frontend | 接口契约；分层与模块目录；事务与一致性；鉴权与异常；后端 TDD 与测试；日志与 traceId；前后端差异清单 |
| 造 · 开发实现 | 08 | A08 | 版 | 版本管理 Agent | version | requirements, database, frontend, backend | 分支策略与保护规则；Commit 与评审规范；版本号与发布流程；变更日志模板；回滚与热修复预案；数据库/日志同步清单 |
| 造 · 开发实现 | 09 | A09 | 日 | 日志规范 Agent | logging | requirements, database, frontend, backend, version | 日志分级与字段标准；埋点清单；日志脱敏规则；慢查询与审计日志；告警规则与阈值；排障 Runbook |
| 守 · 测试运维 | 10 | A10 | 安 | 安全质量 Agent | security | privacy, requirements, evm, diagrams, database, frontend, backend, version, logging | 威胁模型与信任边界；安全与合规控制清单；质量门禁与测试矩阵；容灾备份与 RPO/RTO；回滚预案与演练；上线检查单与风险联动 |
| 守 · 测试运维 | 11 | A11 | 档 | 文档对齐 Agent | docs | requirements, evm, diagrams, database, frontend, backend, version, logging, security | 文档清单与章节映射；全链路追溯矩阵；评分证据清单；文档一致性检查；验收与答辩要点 |
| 炼 · 复盘迭代 | 12 | A12 | 变 | 变更感知 Agent | change | requirements, evm, diagrams, database, frontend, backend, version, logging, security, docs | 变更单摘要；影响矩阵；重生成顺序；同步清单；回归与回滚；变更审计与闭环 |
| 炼 · 复盘迭代 | 13 | A13 | 馈 | 反馈迭代 Agent | feedback | docs, change | 复盘报告；模板修订建议；个人偏好更新；迭代计划；效果指标 |

### 4.1 各阶段生成要点（给 AI 的硬要求）

**立｜A01 脱敏预检**
- 先于一切：识别 `raw_notes` 与档案里的手机号、邮箱、身份证、真实姓名、住址、学号、密钥等；生成「可入提示词 / 仅本地 / 禁止外带」三级清单与脱敏对照。
- 之后所有 Agent 只看到脱敏后的上下文；A01 提示词自身也绝不能回显原始敏感值。

**立｜A02 需求立项**
- 输出 5 类成果：功能需求（FR-xx）与非功能需求（NFR-xx）、角色与用例（UC-xx）、干系人登记册、初期风险与假设、验收标准与范围边界。
- 需求必须可测试；范围外事项要显式列出；每个需求要有优先级（MoSCoW）与验收口径。

**立｜A03 挣值分析**
- 用档案里的计划周数、当前周、完成度、预算（BAC）、实际成本（AC）计算 PV、EV、AC、SV、CV、SPI、CPI、EAC、ETC、VAC、TCPI。
- 本项目口径下：`PV = BAC × min(当前周/计划周, 1)`，`EV = BAC × 完成度`，`AC = 实际成本`；`EAC = BAC / CPI`，`ETC = EAC − AC`，`VAC = BAC − EAC`，`TCPI = (BAC − EV)/(BAC − AC)`。
- 偏差判定：SPI/CPI < 0.95 落后/超支，> 1.05 超前/节余；健康度：SPI 或 CPI < 0.90 → 风险；< 0.95 或 > 1.10 → 关注；否则健康。
- 必须生成 WBS、里程碑/甘特图（Mermaid gantt 或 Markdown 表）、RACI、风险登记册、沟通与采购计划、变更控制基线。
- 禁止编造与档案不符的预算/进度；数据不足时明确「数据缺口 + 补数清单」，不要硬算。

**绘｜A04 图纸生成**
- 固定 5 张：D1 用例图、D2 功能模块图、D3 系统架构图、D4 顺序图、D5 概念 ER 图。
- 同时输出 Mermaid 源码（v11 可渲染）与 DrawIO 可编辑源码；图中实体/角色/模块/技术栈/流程必须来自当前档案与上游。
- 必须给图例与一致性说明；A04 提示词需嵌 2 段示例（Mermaid 语法校验用）；不得包含 `raw_notes` 原文与未脱敏数据。
- 图上模块对应 A06/A07 分层、实体对应 A05 数据模型、关键流程对应 A09 日志埋点、交付范围对应 A08 分支/版本。

**绘｜A05 数据库设计**
- 从 D5 概念 ER 落物理模型：表、字段、类型、主键、外键、唯一/检查约束、默认值；数据字典逐字段说明。
- 范式检查（至少 3NF，说明反范式权衡）；索引与查询优化（高频查询、联合索引、EXPLAIN 口径）；事务边界与锁策略；迁移与回滚脚本（up/down 成对）；数据一致性测试（边界值、空值、并发、级联）。
- 严格使用档案声明的数据库（PostgreSQL/MySQL/SQLite），DDL 方言不得混用；审计字段（created_at/updated_at/deleted_at）与软删除策略明确。

**造｜A06 前端开发**
- 页面地图/信息架构、路由表与权限守卫（角色→路由）、组件树与状态管理、加载/空/错误/边界态、可访问性与移动端断点。
- 输出「前端 API 需求清单」（方法、路径、入参、响应、错误码、分页/排序），供 A07 对齐。
- TDD：先写组件/交互测试再实现；埋点事件与错误边界；`traceId` 透传；不得偏离声明前端栈（Vue 3 / React / uni-app / 原生）。
- 附加检查（若启用）：空态、错误态、加载态、长文本、无权限、断网、并发点击等边界。

**造｜A07 后端开发**
- 先读 A06 的 API 需求清单，输出正式接口契约（OpenAPI 风格或表格）：方法、路径、鉴权、请求/响应、错误码、幂等与分页。
- 分层与目录（router/service/repository/model/schema）、数据库交互、事务边界、鉴权与 RBAC、统一异常与错误码、输入校验、日志与 traceId、文件/外部服务边界。
- 必须输出「前后端差异清单」：A06 需求 vs A07 契约的每一处差异（字段名、类型、错误码、分页）及裁定；未裁决项标 `[假设]`。
- 后端 TDD 与测试；严格使用声明后端栈（FastAPI / Spring Boot / Express / Flask）；不得静默换框架。

**造｜A08 版本管理**
- 分支策略：main/develop/feature/release/hotfix，命名规则、保护规则、合并策略（squash/rebase）、Code Review 清单与最少审批。
- Commit 规范：Conventional Commits（feat/fix/docs/refactor/test/chore），scope 与关联需求/缺陷 ID；版本号 SemVer；CHANGELOG 模板（Keep a Changelog）。
- 发布流程、回滚与热修复预案；数据库迁移与日志埋点的版本同步清单（与 A05/A09 联动）；回滚必须包含「代码回退 + 迁移回滚 + 日志/开关处置 + 数据补偿」。

**造｜A09 日志规范**
- 分级（DEBUG/INFO/WARN/ERROR/FATAL）与使用边界；字段标准：timestamp、level、service、traceId、spanId、userId（脱敏）、event、errorCode、durationMs、ip（脱敏）、extra。
- 埋点清单：关键业务动作 + 异常分支 + 性能耗时；日志脱敏（手机号/邮箱/身份证/令牌/密码/银行卡）；慢查询日志与应用日志关联；审计日志留存与不可抵赖。
- 告警规则与阈值（错误率、P95 延迟、队列积压、慢查询数、登录失败）；排障 Runbook（症状→排查→定位→止血→复盘）；日志字段与 A05 数据字典、A07 traceId 对齐。

**守｜A10 安全质量**
- 威胁模型与信任边界（STRIDE 或等价）、资产清单、攻击面；安全控制：认证/会话、RBAC、最小权限、输入校验、CSRF/XSS/SQL 注入、SSRF、文件上传、速率限制、密钥管理、依赖与供应链。
- 合规：个保法/等保 2.0 基线、隐私政策与授权撤回、数据保留/删除、日志审计；质量门禁与测试矩阵（单元/集成/E2E/性能/安全/兼容/验收）；缺陷分级与准入准出。
- 容灾备份：RPO/RTO、备份频率、恢复演练、降级/熔断/限流；回滚预案与演练；上线检查单；与风险登记册联动。
- 强制嵌入：不触碰敏感数据、可回滚、符合等保；不得只给清单不给可执行检查命令/表格。

**守｜A11 文档对齐**
- 文档清单与章节映射：需求规格说明书、概要设计、详细设计、数据库设计、测试报告、部署运维手册、用户手册、验收/答辩 PPT 大纲、README。
- 全链路追溯矩阵：需求 ID → 设计/接口 → 代码/分支 → 测试用例 → 日志/监控 → 文档章节 → 评分点；发现断链要标注。
- 评分证据清单：SE 7 项 + PM 11 项 + 课程档位要求，逐项对应「证据位置 + 生成方式 + 验收口径」。
- 文档一致性检查（术语、字段、接口、版本号、图编号）；验收与答辩要点（3 分钟版/10 分钟版）。

**炼｜A12 变更感知**
- 三分支：`open`（有未闭环变更）、`resolved`（最近变更已闭环）、`none`（无变更）。
- 输出：变更单摘要（谁、何时、改了什么字段、旧值→新值、变更说明）；影响矩阵（直接命中 + 传递影响）；重生成顺序（拓扑）；同步清单（数据库迁移/日志埋点/接口/文档/图纸/版本）；回归与回滚；审计与闭环结论。
- 闭环语义：受影响 Agent 全部按新档案重新生成后，变更才转为 resolved；A12/A13 作为闭环尾部，必须在其余影响项全部完成后才能按最终状态生成；若失败，不得把未完成项误标为已闭环。

**炼｜A13 反馈迭代**
- 汇总反馈：条数、平均分、成功/部分/失败分布、问题标签频次、逐条摘录（脱敏评论）。
- 三分支：无反馈 / 有反馈未采纳 / 已采纳建议并重生成。
- 输出：复盘报告；模板修订建议（对应 S-* 建议与证据）；个人偏好更新（档位、预算、附加检查）；下一轮迭代计划；效果指标（采纳前后反馈对比、预算变化、质检分数、stale 收敛）。
- 不编造反馈；不得把「未采纳」写成「已生效」；无反馈时给「如何收集第一批反馈」的轻量计划。

---

## 5. 生成、编排与质检机制

### 5.1 三层分离，防提示词污染

1. **事实层**：项目档案 + 脱敏结果 + 上游产物摘要 + 当前变更/反馈摘要（结构化、带版本与 ID）。
2. **规则层**：本地确定性引擎负责路由、依赖锁、模板拼装、预算控制、脱敏、变更影响计算、反馈建议、质检；LLM 不参与规则判断。
3. **生成层**：本地模板/Builder 产出提示词正文；可选 LLM 只做「润色」而不改事实、不改约束、不加新事实；润色后重新质检；失败回退本地文本。

防污染细则：
- 上游只传**结构化摘要 + 版本号 + 关键 ID**，不把上游整篇提示词塞进下游（避免旧提示词里的示例/口吻污染）。
- 每个项目独立元数据与上下文缓存，提示词头部写入 `ZC-BIND` 绑定注释与项目编号；渲染前校验项目 ID 与指纹，禁止跨项目复用；质检 `no_cross_project` 会拦截其他项目编号/名称/实体。
- 提示词正文只使用脱敏后的上下文；`raw_notes` 原文只留在本机 SQLite，API 只返回脱敏文本；质检 `no_pii` 检测原始敏感值回显。
- 下游生成前校验依赖版本；任一上游重生成，下游自动标 stale，需要按拓扑重算。

### 5.2 上下文指纹与 stale 判定

- `context_hash`：对「项目 ID/编号 + 本 Agent 读取的字段（脱敏后）+ 生成偏好 + 脱敏计数/类型 + 上游当前版本号 +（A12/A13 的变更签名）+（A13 的反馈签名）+ EVM 关键结果（若本 Agent 引用 EVM）」做稳定哈希。
- 当当前上下文的 hash ≠ 该提示词生成时的 hash，提示词标 `stale`，并给出原因：
  - 档案字段已变更（列出字段标签）；
  - 生成偏好已变更；
  - 上游已更新（列出 Agent 名与新版本）；
  - 变更事件状态/闭环进度变化；
  - 反馈签名变化（仅 A13）。
- 下游依赖上游版本号；变更后受影响的 Agent 集合 = 直接命中字段的 Agent ∪ 其所有传递下游（按 DAG 求闭包）。
- 手动重新生成某个 Agent 时，若上游未更新且上下文一致，版本号 +1 但不影响下游（内容等价）；若内容 hash 变化，下游 stale 自动体现。
- 版本历史保留全部版本（文本、指纹、质检、来源、变更 ID、时间），当前版本只是指针；回滚/回看旧版不删除新版本。

### 5.3 质检与评分

| 检查 | 说明 | 级别 |
|---|---|---|
| 结构/角色/绑定 | 固定骨架齐全、角色明确、`ZC-BIND` 与项目编号一致 | fail |
| 脱敏 `no_pii` | 不得回显原始敏感值；档案敏感项应已脱敏 | fail |
| 跨项目 `no_cross_project` | 不出现其他项目的编号/名称/指纹 | fail |
| 评分点 `rubric_coverage` | 本 Agent 的 SE/PM 评分点代码全部出现并回应 | fail |
| 产物 `produces_coverage` | `produces` 逐项有对应章节/清单 | fail |
| 上游 `upstream` | 引用了全部直接依赖（有则列出，无则声明起点） | fail/warn |
| 预算/长度 `budget` / `length` | ≤预算 pass；≤115% warn；>115% fail；未设预算 warn | pass/warn/fail |
| 技术栈 `stack` | 本环节涉及技术栈时不得出现冲突框架/数据库 | fail |
| 图纸语法 `diagram_syntax` | Mermaid/DrawIO 语法与可渲染性（A04 等） | fail/warn |
| AI 标注 `ai` | 若经 LLM 润色，提示中注明来源；不得冒充纯本地 | pass/warn |

- 评分：`100 − fail×20 − warn×5`（最低 0）。无 fail 且无 warn → `pass`；仅 warn → `warn`；有 fail → `fail`。
- 质检结果写入版本记录，并在阅读器/流水线展示；预算超限时提供「修正并重生成」入口。
- 每次生成后自动质检；不通过不阻止保存（保留诊断与迭代），但 UI 明确标红并计入统计。

### 5.4 可选 AI 润色（默认关闭）

- 环境变量：`ZC_LLM_API_KEY`（必填启用）、`ZC_LLM_BASE_URL`（默认 `https://api.deepseek.com`）、`ZC_LLM_MODEL`（默认 `deepseek-chat`）、`ZC_LLM_TIMEOUT`（默认 60s）。兼容 OpenAI Chat Completions 协议。
- 仅润色正文（不传原始敏感数据；传已脱敏的提示词与约束），system 提示要求：保持全部事实、ID、评分点、约束、验收、绑定注释不变，只改善表达与结构；不得新增未声明事实。
- 失败（超时/429/5xx/空响应/长度异常）自动回退本地文本；`source` 记为 `ai` 或 `deterministic`，`generation_meta` 记录模型与回退原因。
- 接口/界面展示当前模式：「本地规则引擎」或「DeepSeek 润色」；错误信息不暴露 API Key。

---

## 6. 变更感知与重生成（核心闭环）

### 6.1 触发

`PATCH /api/projects/{id}`：只有**档案字段或生成偏好**实际变化才触发；仅备注/无变化返回 `changed_fields=[]`，不产生变更单。

- 校验：类型、范围、必填、跨字段（当前周 ≤ 计划周；实际成本 ≤ 预算 BAC）；非法返回 400 `VALIDATION_ERROR` 与字段级 details。
- 复用当前 `metadata_version + 1`；若已有未闭环变更（open），新变更会将其标为 `superseded`，新变更继承完整影响面；新变更记录 `from_version → to_version`、`changed_fields`、旧/新值（脱敏展示）、说明（≤200 字）、来源。
- 影响面：`direct = ⋃ field_impact[field]`；`impacted = direct ∪ descendants(direct)`（拓扑闭包）；顺序按执行顺序。示例：改范围/实体/背景 → 13 个全部；只改预算/实际成本 → 11 个（A03、A04、A05、A06、A07、A08、A09、A10、A11、A12、A13），A01/A02 不动。
- 所有 impacted Agent 的现有提示词立即标 stale（若其 context_hash 已变化）；仍可阅读，但流水线/工作台提示「待重算」，并禁止把 stale 视为最新交付。

### 6.2 重生成

- `POST /api/projects/{id}/changes/{change_id}/regenerate`：仅允许 open 变更；按执行顺序生成 `impacted` 中尚未在当前变更下重算的 Agent（`remaining`）；也可带 `agent_keys` 显式指定子集。
- `POST /api/projects/{id}/generate`：`agent_keys` 省略 = 全部；带 `change_id` 时必须是 open 变更；实际生成集合会**自动补齐**受影响的 A12/A13（闭环尾部），但仅当所有非闭环受影响项都在本次生成集合内时才补齐（避免生成半成品闭环结论）。
- `POST /api/projects/{id}/agents/{key}/generate`：单条生成；若目标属于 open 变更影响面且其依赖已满足，支持「只生 A13 / 只生 A12」的闭环收尾；若非闭环项未完成，A12/A13 会以 open 状态生成（允许），但不得把变更标为 resolved。
- 依赖未满足：409 `DEPS_MISSING`，`details.missing_deps` 列出缺的 Agent；前端显示「去生成上游」。
- 每次生成：更新版本、context_hash、质检、变更归属（`change_id` 记录该版本是为哪次变更生成）；若该 Agent 属于变更影响面，则记录到变更的 `resolved_agents`。
- 闭环完成条件：`resolved_agents` 覆盖全部 impacted → 变更 `status=resolved` + `resolved_at`；A12/A13 本身也属于 impacted 时，必须在其余项完成后按最终状态生成，生成完成才计入。
- 失败/跳过回滚：生成过程中若 A12/A13 失败或跳过，预标记的闭环项要回滚，不能误报 resolved；`remaining` 保留未完成项。
- 幂等/重试：同一 open 变更可按影响顺序重复调用；已完成的跳过（`skipped`），失败的进入 `failed`，返回 `remaining`；不重复升级版本。
- 新变更 supersede 旧 open 时，旧变更的 `resolved_agents` 保留为审计记录，但不再参与闭环；新变更从 fresh 状态开始，已有提示词若上下文一致可跳过（`skipped`）。

### 6.3 A12 的分支与闭环状态

- `open`：写「当前变更未闭环」、剩余 Agent、下一步顺序；不得写闭环结论。
- `resolved`：写闭环复盘、遗留风险、复核项、闭环时间、13/13 覆盖；历史已闭环事件可作为参考。
- `none`：无变更时写「当前无未闭环变更」，给轻量变更演练/基线维护建议。
- A12 的上下文包含变更事件（状态、影响面、已重生成、变更字段旧/新值、闭环时间），但**不包含 resolved_at 参与哈希**（只含状态与已闭环 Agent 集合），保证预闭环前后文本一致。

---

## 7. 反馈迭代闭环

### 7.1 反馈录入

`POST /api/projects/{id}/feedback`：
- `agent_key`（必填，合法 Agent）、`rating`（1–5 整数）、`outcome`（`success` / `partial` / `failed`）、`issue_tags`（可选多选：`too_long` 过长、`too_short` 过短、`missing_detail` 缺细节、`off_stack` 偏离技术栈、`missing_rubric` 缺评分点、`unclear_output` 输出不清、`weak_constraints` 约束弱、`diagram_error` 图纸/语法错误、`generic` 太泛、`other` 其他）、`comment`（≤500 字，入库前脱敏）。
- 记录 `prompt_version`（当时当前版本）与时间；返回 `item`、更新后的 `summary`、`a13_stale`（已有 A13 时提示其已过期）。
- 重复反馈允许；不修改旧反馈，不删除；按时间倒序展示。

### 7.2 确定性规则 → 模板建议（5 条）

| ID | 触发条件 | 补丁（写入偏好） | 证据 |
|---|---|---|---|
| S-CONCISE | 存在 `too_long` 且当前档位非 concise | `detail_level=concise`，`token_budget=3200` | too_long×N + 相关 Agent |
| S-DETAILED | 存在 `too_short`/`missing_detail` 且无 `too_long` 且当前非 detailed | `detail_level=detailed`，`token_budget=6800` | 对应标签计数 + Agent |
| S-STACK | 存在 `off_stack` 且未启用技术栈强校验 | `extra_checks += ["stack"]` | off_stack×N + Agent |
| S-DIAGRAM | 存在 `diagram_error` 且未启用图纸语法强校验 | `extra_checks += ["diagram"]` | diagram_error×N + Agent |
| S-FRONTEND-STATE | 存在前端反馈 `missing_detail`/`too_short` 且未启用前端状态检查 | `extra_checks += ["frontend_state"]` | 前端反馈计数 + A06 |
| S-RUBRIC | 存在 `missing_rubric`/`unclear_output` 且未启用评分点检查 | `extra_checks += ["rubric"]` | 对应标签计数 + Agent |

- 附加检查会追加到所有后续提示词的「约束/验收」区（例如技术栈逐项校验、图纸语法与异常分支、前端空/错/加载态、评分点逐条回应 + 追溯矩阵），并在 `extra_checks` 中显示。
- 仅返回「尚未应用」的建议；按优先级（high → medium）与固定顺序排序。

### 7.3 采纳与重生成

`POST /api/projects/{id}/feedback/apply`：
- 入参：`suggestion_ids`（必填非空，去重，校验存在）、`regenerate`（默认 true）、`use_ai`（可选）。
- 动作：合并补丁得到新 settings（保留未涉及项；`extra_checks` 去重并保持顺序）→ 更新项目（不产生「档案字段变更」；但偏好变化会改变 context_hash，使相关提示词 stale）→ 若 `regenerate` 则全链路重生成（有 open 变更则只重算影响面并按闭环规则；无 open 则全部）→ 返回 `applied`（建议 id/标题/补丁）、`settings`、生成结果、更新后的反馈摘要、`change`。
- 采纳后 A13 以新偏好/新反馈/新变更状态重新生成；`a13_stale` 清空。
- 回退：旧版本保留在历史中；若需完全回退偏好，可手动改回设置并重新生成（首版不做「一键撤销采纳」的额外表，保留版本历史作为审计）。

### 7.4 A13 反馈迭代

- 无反馈：说明「尚无反馈」，给收集首批反馈的 3 步计划与建议样本，不编造统计。
- 有反馈未采纳：展示统计、高频标签、逐条评论摘录，给出建议但标注「尚未应用」。
- 已采纳：写出已应用补丁、重生成范围与版本变化、A12/闭环状态、下一轮观察指标；评论逐条脱敏。
- 反馈签名（条数、平均分、标签计数、每个建议是否已应用、评论哈希）纳入 A13 的 context_hash；因此新反馈/采纳会令 A13 stale 并可重算。

---

## 8. 隐私脱敏与合规

- 敏感来源：`raw_notes`（用户补充信息）与档案自由文本；典型模式：手机号、邮箱、身份证号、银行卡号、学号、真实姓名、地址、密钥/Token、`password=` 等。
- 脱敏规则：按类型用 `*` 掩码（如手机号 `138****8000`、邮箱 `li***@example.edu.cn`、姓名保留姓氏 `林**`、证件保留部分位）；对自由文本保留可读结构；不得把原始值写入提示词、图纸、反馈评论、日志、导出包。
- 存储：原始档案仅在本机 SQLite；`GET /api/projects/{id}` 返回脱敏视图；反馈评论入库前脱敏；导出包只含脱敏数据。
- 展示：工作台/档案页显式提示「本地规则引擎 · 数据仅存本机」「敏感信息在入库与展示前脱敏，原始值仅留在本机 SQLite」；显示「脱敏记录 N 条」与字段对照（仅脱敏后）。
- 安全红线（写入所有相关提示词与 A10/A01）：不触碰敏感数据、不把密钥/口令写入代码或日志、最小权限、可回滚、符合等保 2.0 与个保法；LLM 润色只接收脱敏文本。
- 边界：本地单机演示不等于生产合规；真实项目需接入密钥管理、访问审计、加密存储与合规评审。

---

## 9. 图纸引擎

### 9.1 五张图与数据来源

| 编号 | 名称 | 回答的问题 | 关键来源 |
|---|---|---|---|
| D1 | 用例图 | 谁在用、用哪些功能 | 目标用户/干系人、核心范围、需求角色用例 |
| D2 | 功能模块图 | 系统由哪些模块组成 | 范围/模块、功能清单、分层 |
| D3 | 系统架构图 | 技术如何分层、部署/数据/外部依赖 | 前后端、数据库、部署、A06/A07 分层 |
| D4 | 顺序图 | 下单/预约等主线如何交互 | 核心流程、接口契约、事务/日志 traceId |
| D5 | 概念 ER 图 | 业务有哪些实体、如何关联 | 实体、范围、A05 数据模型 |

### 9.2 输出与校验

- 每张图：Mermaid 源码（v11 可渲染）、DrawIO XML（可编辑）、标题/一句话问题、图例、一致性说明、校验结果（`ok` + issues）。
- 校验：Mermaid 语法规则（节点/边/中文标签引号、保留字、括号、子图闭合等）与 DrawIO XML 结构；A04 提示词里的 2 段 Mermaid 示例也需通过校验；前端用本地 `mermaid.min.js` 实渲，并能复制/下载 `.mmd` / `.drawio`；全量导出 ZIP 含 5 份 `.mmd` 与 5 份 `.drawio`。
- 文件名：中文语义文件名（如 `01-用例图.drawio`），下载头用 RFC 5987 `filename*` 兼容中文；不要强制 ASCII 文件名。
- 一致性：D5 实体必须对应 A05 的数据字典与物理表；D1 角色/用例对应 A02；D3 分层/技术栈对应 A06/A07 与档案；D4 主线流程对应 A07 接口与 A09 埋点；D2 模块对应 A08 分支/交付范围与 A11 文档章节。图中不得出现 `raw_notes` 原文与真实敏感值；实体/模块为空时给稳定兜底（如通用角色/核心模块），不崩溃。
- 无变更时仍可生成图纸；变更后图纸属于 A04 影响面，需重算；前端顶部显示「校验通过 5/5」与生成时间。

---

## 10. 专项硬要求速查

- **EVM**：公式见 §4.1；输入缺计划周/预算/完成度时 `valid=false`，不得给 SPI/CPI 结论；EVM 页展示结论卡（健康/关注/风险/数据待完善）、SPI/CPI 仪表、PV/EV/AC 三条线、差异、预测（EAC/ETC/VAC/TCPI）、人话解读与纠偏动作；A03 提示词必须带入当前真实 EVM 数字并要求先算后写。
- **数据库**：3NF、DDL、约束、索引、事务/锁、迁移回滚、一致性测试；A05 产物是 A06/A07/A08 的上游。
- **日志**：分级/字段/traceId/脱敏/慢查询/审计/告警/Runbook；A09 依赖 A08 的版本与发布规范，A10 依赖 A09。
- **版本**：分支/Commit/CR/SemVer/CHANGELOG/回滚/DB+日志同步；回滚必须含迁移回滚与数据补偿。
- **安全/鲁棒**：威胁模型、RBAC、输入校验、注入/CSRF/XSS/SSRF、限流、密钥、备份 RPO/RTO、熔断降级、回滚演练、上线检查单；强制「不触碰敏感数据、可回滚、符合等保」。
- **文档**：需求/概设/详设/数据库/测试/部署运维/用户/验收/README + 追溯矩阵 + 评分证据；A11 在 A10 之后、A12 之前。
- **TDD**：A06/A07 都要求先列测试用例与红绿重构顺序；A05 给数据一致性测试；A10 汇总测试矩阵；A11 对齐测试报告。
- **课程作业开关**：`course_profile` 与 A11 评分证据清单联动；A04 图纸命名/文档章节按课程模板建议；前端档案页显示「对齐课程评分点、答辩与文档模板」。
- **多技术栈**：`frontend_stack`（Vue 3/React/uni-app/原生）、`backend_stack`（FastAPI/Spring Boot/Express/Flask）、`database`（PostgreSQL/MySQL/SQLite）、`deployment`（Docker/服务器/云/Serverless）、`diagram_tool`（Mermaid/DrawIO/两者）；所有提示词与图纸必须跟随声明，不静默替换；A07 做前后端差异裁定。
- **提示词精简**：三档 + 预算 + 15% 容差 + 精简档硬约束不缩水；A12 历史事件压缩为单行摘要（字段 diff 截断 + 编号区间 + 闭环时间），保留状态事件完整块；预算是「建议预算」而非硬截断，超过时质检给出 warn/fail 与重生成入口。

---

## 11. 数据模型（SQLite）

- `projects`：`id`（如 `p_demo_main`）、`code`（ZC-2601 顺序编号）、`name`、`project_type`、`course_profile`、`description`、`target_users`、`scope`、`entities`、`frontend_stack`、`backend_stack`、`database`、`diagram_tool`、`deployment`、`team_size`、`planned_weeks`、`elapsed_weeks`、`percent_complete`、`budget`、`actual_cost`、`compliance`、`sensitivity_level`、`raw_notes`（仅本机）、`extra_requirements`、`settings_json`、`metadata_version`、`created_at`、`updated_at`。
- `prompt_versions`：`project_id`、`agent_key`、`version`、`text`、`detail_level`、`tokens`、`budget`、`context_hash`、`fingerprint`、`metadata_version`、`quality_json`、`source`（deterministic/ai）、`generation_meta_json`、`change_id`（nullable）、`created_at`、`is_current`。唯一键 `(project_id, agent_key, version)`；当前版本按 `is_current` 指针查询，不删除历史。
- `changes`：`id`（CHG-0001 顺序）、`seq`、`project_id`、`status`（open/resolved/superseded）、`from_version`、`to_version`、`summary`、`note`、`changes_json`（`[{field,label,old,new}]`）、`changed_fields_json`、`impacted_json`（有序 Agent key）、`resolved_agents_json`（已重生成 key）、`source`（project_edit 等）、`created_at`、`resolved_at`。
- `feedback`：`id`、`project_id`、`agent_key`、`rating`、`outcome`、`issue_tags_json`、`comment`（脱敏后）、`prompt_version`、`created_at`。
- 元数据：`meta` 表可存 demo_seed 标记（可选）；种子/重置通过 `seed.reset_demo` 清空并重建。
- 事件/审计：changes + prompt_versions + feedback 构成基本审计链；A12/A13 从这些表计算摘要。

### API 摘要（详见 `docs/API.md`）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/meta` | 阶段、Agent、评分点/门禁、字段/选项、模板、交接、影响面、AI 状态 |
| GET | `/api/health` | 服务/DB/种子/AI 模式状态 |
| GET/POST | `/api/projects` | 列表/新建（22 字段 + settings 校验） |
| GET/PATCH/DELETE | `/api/projects/{id}` | 详情（脱敏）/改档案（生成变更单）/删除 |
| POST | `/api/projects/{id}/agents/{key}/generate` | 单条生成（含闭环收尾规则） |
| POST | `/api/projects/{id}/generate` | 批量生成（可按受影响/指定集合，自动闭环尾部） |
| GET | `/api/projects/{id}/prompts/{key}` | 当前提示词（全量正文 + 版本/质检/stale） |
| GET | `/api/projects/{id}/prompts/{key}/history` | 历史版本列表（不含全文） |
| GET | `/api/projects/{id}/prompts/{key}/history/{version}` | 指定版本全文（含质检/指纹） |
| GET | `/api/projects/{id}/changes` | 变更列表（摘要） |
| POST | `/api/projects/{id}/changes/{cid}/regenerate` | 按影响顺序重生成 |
| GET/POST | `/api/projects/{id}/feedback` | 反馈列表/新增 |
| POST | `/api/projects/{id}/feedback/apply` | 采纳建议 → 改偏好 → 重生成 → A13 |
| GET | `/api/projects/{id}/diagrams` | 5 张图 Mermaid + DrawIO + 校验 |
| GET | `/api/projects/{id}/diagrams/{key}/drawio` | 下载 `.drawio`（中文文件名 RFC 5987） |
| GET | `/api/projects/{id}/export` | 导出交付包 ZIP |
| POST | `/api/demo/reset` | 重置演示数据（两项目+种子闭环） |

错误：`{"error":{"code","message","details"}}`；`VALIDATION_ERROR`(400)、`BAD_JSON`(400)、`NOT_FOUND`(404)、`PROMPT_NOT_GENERATED`(404)、`AGENT_UNKNOWN`(404)、`DEPS_MISSING`(409)、`CHANGE_NOT_OPEN`(409)、`CONFLICT`(409)、`INTERNAL`(500)。

---

## 12. 页面与交互

7 个视图（hash 路由，无刷新）：

1. **工作台 `#/overview`**：项目主视觉 + 当前阶段印章 + 13/13 进度 + 下一步动作 + 五阶段刻度 + 挣值/变更/反馈/脱敏/图纸摘要 + 最近版本；全量就绪显示「导出项目包」。
2. **提示词流水线 `#/pipeline`**（`#/pipeline/{agentKey}` 可直达）：左侧五阶段与 Agent 列表（最新/待重算/可生成/待上游）；中间当前 Agent 列表与阶段重生成；右侧提示词阅读器（阅读/原文、复制、下载 `.md`、重新生成、版本历史、历史版本回看/复制/下载、质检明细、stale 原因、依赖与交接、变更提示）。
3. **图纸工坊 `#/diagrams`**：左侧图纸目录 + 校验状态 + 一致性清单；右侧 5 张图 Mermaid 实渲、图例、复制/下载 Mermaid、下载 DrawIO、全量复制/导出。
4. **挣值体检 `#/evm`**：结论卡（健康/关注/风险）、SPI/CPI 仪表、PV/EV/AC 三条线、偏差/预测表、公式与人话解读、纠偏动作、风险/关注提示、跳转 A03/档案。
5. **变更感知 `#/changes`**（`#/changes/{id}`）：当前闭环状态（全清/进行中）、本次改了什么（字段 diff 旧→新）、影响矩阵（直接/传递/不受影响）、重生成进度（13 格）、按影响顺序重生成、A12 摘要、历史变更列表、回归/回滚/审计。
6. **反馈迭代 `#/feedback`**：KPI（条数/均分/结果分布/闭环）、A13 卡、模板优化建议（证据、补丁、勾选、采纳并重生成）、反馈列表与写反馈表单（选 Agent/评分/结果/标签/评论）、已生效摘要。
7. **项目档案 `#/profile`**：分组表单（基本盘/目标与范围/技术栈与交付/团队与计划/成本与合规/补充信息），每字段显示影响的 Agent chips；右侧保存前影响预览、当前 EVM 快照、脱敏记录、危险区（重置演示数据/新建项目）；保存后跳转/提示变更。

通用组件：确认弹窗、Toast、空态/错误态/加载态、模态（新建项目模板+空白、历史版本、移动端导航抽屉）、可访问性（focus、aria、键盘关闭模态、对比度）、响应式（≥1440/1024/768/390，无横向溢出）。视觉细节见 `docs/UI-BRIEF.md`；API 字段以 `docs/API.md` 为准。

导出包 ZIP 包含（主项目约 52 个条目）：
- `README.md`（交付说明与使用方式）、`project.json`（脱敏档案与偏好）、`prompts/01-A01-...md`（13 条 + 版本头）、`prompts/00-索引.md`、`diagrams/01-用例图.mmd/.drawio` … 5 套、`reports/变更报告.md`、`reports/脱敏报告.md`、`reports/反馈与迭代报告.md`、`reports/质检与版本报告.md`、`files/`（附件等，按需）。

---

## 13. 推荐技术实现（本原型即如此）

- 后端：Python 3.11+ 标准库：`http.server.ThreadingHTTPServer`、`sqlite3`、`json`、`hashlib`、`urllib`、`zipfile`；零第三方依赖。
- 前端：原生 HTML + CSS + ES Modules（无构建、无框架）；`web/vendor/mermaid.min.js` 本地化（v11）；不请求外部 CDN。
- 运行：`python run.py`（默认 `127.0.0.1:8787`，自动建库/种子；`--port`、`--host`、`--no-seed`；`python -m app.seed --reset` 可重置）。
- 目录：
  ```
  app/            registry.py services.py store.py compiler.py validator.py ai.py
                  presenter.py orchestrator.py exporter.py server.py seed.py
                  content/   common.py initiation.py design.py build.py assure.py retro.py
                  engine/    evm.py masking.py mermaid.py drawio.py diagrams.py
  web/            index.html assets/{app,api,store,constants,form,newproject,ui,icons,markdown,view-utils}.js
                  assets/views/*.js assets/styles.css vendor/mermaid.min.js
  docs/           AI-PROMPT.md DESIGN.md SPEC.md API.md UI-BRIEF.md screenshots/
  tests/          test_*.py（101 用例）+ HTTP 集成 + 截图脚本
  data/workshop.db
  run.py README.md
  ```
- 模块职责：`registry` 单一事实源（Agent/字段/评分/选项/模板/影响面）；`services` 校验/脱敏摘要/反馈规则/建议；`content` 13 个 Builder（纯函数，仅依赖 `BuildContext`）；`compiler` 组装上下文、指纹、调用 Builder；`validator` 质检；`ai` 可选润色；`store` SQLite 持久化；`orchestrator` 生成/变更/反馈/闭环；`presenter` API 展示层（脱敏、摘要、stale、next_action）；`exporter` ZIP；`server` 路由与静态站点；`seed` 演示数据。
- 确定性：同一档案 + 偏好 + 版本 + 变更/反馈状态 → 同一提示词（内容 hash 稳定）；时间只出现在头部/元数据，不参与指纹；无随机数。
- 性能：13 条生成 + 质检 < 1s；图纸 5 张 < 0.5s；SQLite 单文件；页面首屏 < 1.5s（本地）。
- 安全：仅监听 127.0.0.1；无 CORS 通配；请求体大小限制；错误不泄露堆栈/密钥；静态目录防止路径穿越；下载文件名转义；原始档案仅本地。

---

## 14. 种子数据与验收用例

### 14.1 主项目：拾光集市 · 校园二手交易平台（ZC-2601）

- 档案：课程设计；`dual`；Vue 3 + Python · FastAPI + PostgreSQL 16；Docker；4 人；12 周/第 8 周/完成 55%；预算 6400 元、实际 4100 元；内部敏感级；`raw_notes` 含测试用 PII（林晓雨 / 13800138000 / lin.xiaoyu@example.edu.cn / 学号 2023040117）用于演示脱敏。
- 种子时间线（相对 `now`）：
  1. T−8d：新建并生成全部 13 条 v1（初始档案：预算 6000/实际 3600、无「评价信用」）。
  2. T−3d：写入 5 条反馈（A04 3★/partial/too_long、A06 2★/failed/missing_detail+too_short、A07 2★/partial/off_stack、A04 2★/partial/diagram_error、A11 4★/partial/missing_rubric+unclear_output，均带脱敏评论）。
  3. T−2d：变更 CHG-0001 改预算 6000→6400、实际成本 3600→4100 → 影响 11 个（A03–A13，除 A01/A02）→ 生成 v2（A12/A13 按已闭环生成）；随后重算 A12/A13 为 v3 以纳入闭环。
  4. T−1h：变更 CHG-0002 改范围/实体/背景（加入「评价信用」「信用记录」）→ 影响全部 13 个 → 按序重生成 v3（A01/A02 为 v2；A03–A13 为 v3），闭环 13/13；A12/A13 在这一版体现 CHG-0002 闭环。
- 最终验收：13 条全部 `fresh`；`quality.status=pass`、`score=100`；A01 4960、A02 4960、A03 4959、A04 4858、A05 4957、A06 4456、A07 4558、A08 4312、A09 4470、A10 4756、A11 4717、A12 4635、A13 4996 tokens（均 ≤5000）；EVM：PV 4266.67、EV 3520、AC 4100、SV −746.67、CV −580、SPI 0.825、CPI 0.859、EAC 7454.55、ETC 3354.55、VAC −1054.55、TCPI 1.252，health=risk；候选建议 = S-CONCISE / S-STACK / S-DIAGRAM / S-FRONTEND-STATE / S-RUBRIC；脱敏 3 处；图纸 5/5 校验通过；变更 2 条均 resolved；导出 ZIP 约 52 个文件（约 287KB）。

### 14.2 次项目：实验室设备预约系统（ZC-2602）

- 档案：`se`；Vue 3 + Spring Boot + MySQL；预算 3200/实际 1500；计划 8 周/第 4 周/完成 45%；无 `raw_notes` 敏感信息。
- 种子：只生成前两阶段 5 条（A01–A05）v1；A06 等待上游、A06–A13 未生成；用于验证依赖锁、未生成态、新建项目与「从零生成」路径；建议与变更均为空。

### 14.3 自动化验收（本仓库实测）

- `python -m unittest discover -s tests -p 'test_*.py'` → 101 tests OK。
- `python -m unittest tests.test_http_api -v` → 5 tests OK（健康/meta/静态；种子详情/阅读/历史；图纸/导出；完整项目生命周期：新建→生成→改档案→变更→按影响重生成→反馈→采纳→A13；坏 JSON/重置）。
- 浏览器 QA（Playwright）：7 视图 × 1440/390 无 console/pageerror；Mermaid 5 张实渲；新建项目、生成、历史、变更、反馈、采纳、导出、DrawIO 下载可走通；截图见 `docs/screenshots/`。
- 手工验收清单：
  - [ ] 打开 `http://127.0.0.1:8787`，工作台显示 13/13、当前阶段「复盘迭代」、5 条待应用建议、EVM 预警。
  - [ ] 流水线任选 Agent：阅读/原文切换、复制、下载 `.md`、查看版本历史与 v1 回看。
  - [ ] 图纸工坊：5 张图实际渲染，可复制 Mermaid、下载 `.mmd`/`.drawio`。
  - [ ] 挣值体检：结论卡、SPI/CPI、三条线、公式、纠偏动作与档案数字一致。
  - [ ] 变更感知：CHG-0002 字段 diff、影响矩阵 13 格、已闭环；CHG-0001 影响 11 个。
  - [ ] 反馈迭代：5 条反馈、2.8 均分、5 条建议；采纳 → 重生成 → A13 更新；A13 未采纳时为旧版本可回看。
  - [ ] 档案页：改预算并保存 → 生成新变更单 → 流水线标 stale → 按影响重生成 → 闭环；改实际成本 > 预算应 400。
  - [ ] 新建项目（模板/空白）→ 生成 A01/A02/A03→…；依赖未满足时显示「先生成上游」；导出 ZIP 可打开。
  - [ ] 重启服务：数据仍在（SQLite）；重置演示数据回到种子态；`--no-seed` 空库启动健康。
  - [ ] 移动端 390：侧栏抽屉、无横向滚动、阅读器/表格可用。

---

## 15. 验收清单（给实现方的 Definition of Done）

1. 13 个 Agent 全部有 Builder + 产出 + 评分点 + 门禁，三档可生成；标准档全部 ≤ 预算（或明确 warn 且可解释）。
2. 单条/批量/按变更重生成/闭环四种路径正确；依赖锁、幂等、失败回滚、剩余项可见。
3. 改档案 → 变更单 → 影响矩阵 → stale → 重生成 → 闭环 → A12/A13 一致；不误报闭环。
4. 反馈 → 建议 → 采纳 → 偏好写回 → 全链路重生成 → A13 反映已采纳；a13_stale 正确。
5. 敏感信息不出现在提示词/图纸/API 响应/导出包/日志；脱敏计数与对照可见；`raw_notes` 仅本地。
6. 质检 10 类检查生效；分数/状态与正文一致；stale 原因准确可解释。
7. 图纸 5/5 Mermaid 可渲染、DrawIO 可打开、内容与档案一致；无敏感原文。
8. 导出 ZIP 内容完整、文件名正确、UTF-8、无临时文件；下载头兼容中文。
9. 7 视图在 1440/1024/768/390 可用；无 console 错误、无横向溢出；空/错/加载态完整；可访问性基本达标。
10. 一键启动/重置/种子/测试/README/文档齐全；无外部网络依赖即可演示。

---

## 16. 风险、限制与后续路线

- **LLM 润色非默认**：默认本地确定性生成，质量稳定可复现；接入 LLM 后需评估时延、成本与漂移，建议仅对「详尽档」或人工触发使用。
- **规则建议是确定性映射**：能覆盖常见反馈，但不理解语义；评论只作为证据摘录，不做语义情感分析。后续可加 LLM 归类（带人工确认）。
- **单机单用户**：无并发写锁冲突/多租户隔离；SQLite 写入串行；真实团队使用需加认证、项目权限、审计与备份。
- **不替用户写业务代码**：生成的是提示词与图纸/报告，实际代码仍由用户喂给 AI 执行。
- **评分模型可扩展**：SE 7 + PM 11 + 6 gates 是课程通用抽象，具体院校评分细则可映射；后续支持自定义 rubric 与课程模板包。
- **图纸引擎**：覆盖常见用例/模块/架构/顺序/ER；复杂布局、泳道、BPMN 不在首版；Mermaid/DrawIO 校验是语法级而非语义级。
- **反馈闭环**：保留版本与偏好审计，但不做「一键回滚偏好」；后续可加设置版本表与 A/B 对比。
- **演进路线**：模板市场/课程包 → 团队协作与项目空间 → 提示词 A/B 与效果指标看板 → LLM 语义建议与自动归类 → 导出可编辑 Word/PPT 交付模板 → 接入 MCP 工具直接执行阶段任务。

---

## 17. 给 AI 的开工指令（复制这一段 + 上文）

```
你是资深全栈架构师 + 提示词工程师。请基于《智程提示词工坊 · AI 开发稿》实现一个可本地运行的 Web 原型。

工作方式：
1) 先复述：系统目标、13 个 Agent 的依赖与产物、变更闭环规则、反馈建议规则、脱敏与质检红线；列出你识别到的歧义与取舍（≤8 条），再开始。
2) 按里程碑交付，每步都能运行：
   M1 领域层：registry（Agent/字段/评分点/门禁/模板/影响面）+ services + 脱敏；
   M2 生成层：13 个 Builder + compiler + validator + 种子数据，先跑通命令行生成；
   M3 状态层：SQLite store + 变更/闭环/反馈建议 + 导出 ZIP + HTTP API；
   M4 前端：7 视图 + 阅读器/历史/图纸/挣值/变更/反馈/档案 + 响应式；
   M5 验收：自动化测试（领域/内容/图纸/HTTP 生命周期）+ 浏览器冒烟 + 截图 + README。
3) 硬性约束：
   - 不得省略三步闭环：改档案→变更影响→按序重生成→A12/A13 按最终状态收尾；不得把未完成项标成已闭环；
   - 不得让敏感原文进入提示词/图纸/API/导出；不得跨项目串数据；
   - 提示词必须含固定骨架、全部 produces、评分点、门禁、上游、验收、绑定注释；
   - 提示词默认标准档 ≤5000 tokens（15% 容差 warn）；三档均保留硬要求；
   - 反馈建议只由确定性规则产生，采纳后才写回偏好并重生成；
   - 无网络依赖运行；Python 标准库 + SQLite + 原生前端 + 本地 mermaid；
   - 关键交互必须真实走后端，不用 mock 冒充完成。
4) 交付：可运行代码、种子演示数据、测试结果（命令+输出摘要）、截图、README、已知限制；先给我里程碑与文件清单，再逐项实现。
```

---

## 附录 A · 短版摘要（可直接粘贴给 AI，约 1 屏）

> 请设计并实现「智程提示词工坊」：面向软件工程 + 项目管理双标准的全流程提示词自动生成多 Agent 编排平台。输入项目档案（22 字段：名称、类型、课程档位、背景、用户、范围、实体、前后端/DB/部署技术栈、团队、计划/当前周、完成度、预算/实际成本、合规、敏感级、补充信息、额外要求），按「立·绘·造·守·炼」五阶段串行驱动 13 个 Agent：A01 脱敏预检→A02 需求立项→A03 挣值分析→A04 图纸生成→A05 数据库设计→A06 前端→A07 后端→A08 版本管理→A09 日志规范→A10 安全质量→A11 文档对齐→A12 变更感知→A13 反馈迭代。每个 Agent 有固定依赖、产物 produces、SE/PM 评分点（SE 7 + PM 11）与 6 门禁（SEC/TRACE/DIAGRAM/STACK/CHANGE/FEEDBACK）；每条提示词含固定骨架（角色/脱敏上下文/上游摘要/任务与产物/评分点/硬约束/禁止项/验收/输出格式/下一步/绑定注释），三档 3200/5000/6800 tokens，可执行、可验证、不串项、不泄敏。规则引擎本地确定性生成，可选 LLM 润色且失败回退；脱敏前置，原始敏感信息仅本机；A04 产出 5 张图（用例/功能模块/架构/顺序/概念 ER）的 Mermaid + DrawIO 并校验；A05 物理 ER/DDL/索引/事务/迁移回滚；A03 按 PV=BAC×min(当前周/计划周,1)、EV=BAC×完成度、AC=实际成本计算 SV/CV/SPI/CPI/EAC/ETC/VAC/TCPI；A08 分支/Commit/SemVer/回滚；A09 日志分级/字段/traceId/脱敏/告警/Runbook；A10 威胁模型/安全质量门禁/容灾备份/回滚/上线检查单；A11 文档清单/追溯矩阵/课程评分证据；A12 输出变更摘要/影响矩阵/重生成顺序/闭环审计；A13 汇总反馈/模板建议/个人偏好/迭代计划。改档案触发变更单：计算直接+传递影响面→标 stale→按依赖重生成→A12/A13 在其余影响项全部完成后按最终状态生成，全部完成才 resolved，失败/跳过回滚不误报；旧版本保留、可回看。反馈（1–5 星 + 结果 + 问题标签 + 评论）由确定性规则生成 5 类建议（精简档/详尽档/技术栈强校验/图纸语法校验/前端状态检查/评分点检查），采纳后写回偏好并全链路重生成、升级 A13；A13 反映未采纳/已采纳与效果。质检 100 分制（fail−20/warn−5），检查结构、脱敏泄漏、跨项目、评分点、产物、上游、预算、技术栈、图纸语法；超预算 15% 容差 warn/fail。界面 7 视图（工作台/流水线+阅读器+历史/图纸工坊/挣值体检/变更感知/反馈迭代/项目档案），东方编辑台视觉、1440 与 390 适配、本地 Mermaid 实渲；导出 ZIP 含 13 提示词+版本/变更/脱敏/反馈报告+5 套 Mermaid/DrawIO。技术：Python 标准库 + SQLite + 原生 ES Modules，无构建无外网，`python run.py` 启动；种子两项目：拾光集市（13 条、2 变更、5 反馈、5 建议、EVM 预警、5 图）与实验室预约（5 条前两阶段）用于验证依赖锁与闭环。请按 M1 领域层→M2 生成层→M3 状态/API→M4 前端→M5 测试/截图/文档 的顺序实现，先给出里程碑与验收清单，关键规则不得省略。
