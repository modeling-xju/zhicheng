# 金凤鸣开题报告 · 真实项目建档 + 13 条提示词全链路验收报告

- 日期：2026-12-28
- 项目：`ZC-2608` / `p_4c4cdc059213`（真实库 `data/workshop.db`，服务 `http://127.0.0.1:8787`）
- 输入文档：`docs/projectdoc-samples/23-11-金凤鸣-开题报告.docx`（实际为 Word 97-2003 `.doc` 二进制改扩展名）
- 对照项目：`ZC-2601`–`ZC-2607` 未改动；`ZC-2604`、`ZC-2605` 与任务前备份逐项哈希一致。
- 备份：`D:\Projects\_backups\workshop-20261228-1602-before-jinfengming.db`（任务前）、`...-1755-before-jfm-fixes.db`、`...-2152-before-final-jfm.db`。
- 断言：**本报告中的所有「质检」均为本地规则质检（validator + QC），不是真实 LLM 评阅；AI 执行验证到「演示引擎」层，未调用真实模型。** 详见第 8 节。

---

## 1. 结论摘要

1. 以附件为输入，真实走完 **文档导入 → 解析 → 建档 → 生成 13 条提示词**；项目档案与 13 条提示词全部来自开题报告真实信息，没有 demo 电商/预约内容、没有其他项目实体/模块、没有 `{占位符}`、没有字面 `\n`、没有源文档 PII。
2. 最终 13 条提示词 **全部通过自动质检（13×100 分）且全部在 5,000 token 预算内**：4,280–4,967 tokens，合计 61,593 tokens（v6）。
3. 解析阶段补齐了 9 个文档未提供字段（均按「假设」写入档案并在报告中披露）；修复了真实文档暴露的 8 类解析/映射/模板问题（带单位标签、`BAC/AC` 标签、负向技术栈、脱敏星号、签名噪声、`当前周` 误入里程碑、PII 透明报告、团队/版本/部署硬编码，以及新引入的角色逐字渲染回归）。
4. 回归：**507 个单元/HTTP 测试全过**；**V3 E2E 147/147**、**V3.1 E2E 55/55**（均跑在独立临时库，不碰真库）；`ZC-2604/2605` 未改动。
5. 关键边界：文档本身**没有预算、实际成本、团队人数、当前进度、部署方式、绘图工具**；这些字段为建档假设，EVM 在预算=0 时按规则显示「暂不可用，不得编造数字」。**没有真实 LLM Key，因此「提示词在真实模型上的效果」未验证。**

---

## 2. 输入文档解析

### 2.1 文件识别

| 项 | 结果 |
| --- | --- |
| 文件 | `23-11-金凤鸣-开题报告.docx`（51,712 B） |
| 实际格式 | OLE2 / Word 97-2003 `.doc`（magic `d0cf11e0`）；扩展名伪装为 `.docx` |
| 解析路径 | `legacy_doc.extract()` 按 `.doc` 文本抽取；intake 返回 `format=doc` 并给出提示「建议用 Word 另存为 .docx 以保留完整版式」 |
| 抽取结果 | 3,993 字符 / 2,678 词 / 63 行 / 10 个小节；旧版 `.doc` 仅能抽文本，版式、表格网格与勾选框丢失 |
| PII | 检测 3 处：姓名×2（`学生姓名：金**`、`指导老师：卢**`）、学号×1（`学 号：20***63`）；解析层脱敏，**不写入**档案字段/提示词 |
| 自动填入 | 13 / 22 字段（姓名、类型、课程档位、背景、目标用户、范围、实体、前端、后端、数据库、计划周、里程碑、验收/约束/交付物等） |
| 待补充 | 9 字段：绘图工具、部署方式、团队人数、当前周、完成度、预算 BAC、实际成本 AC、合规要求、敏感级别 |

解析结果留档：`intake-analysis.json`（含 `stats`、`fields`、`missing`、`warnings`、`pii`）。

### 2.2 文档里真实存在的关键信息

- 项目名称：**基于 Spring Boot + Vue 的高校乒乓球赛事管理系统的设计与实现**
- 角色：系统管理员、赛事工作人员、普通用户（运动员）
- 5 个功能模块：高校信息管理、参赛人员与赛事管理、比赛成绩管理、积分与排名管理、赛事公告与数据统计
- 7 个核心实体：高校、用户、赛事、报名、比赛成绩、积分排名、公告
- 技术栈：前端 Vue、后端 Spring Boot、数据库 MySQL；浏览器访问，明确「不涉及复杂算法、微服务、大数据」
- 计划工期：进度表从 **2026 年 10 月下旬** 到 **2027 年 5 月**（约 30 周）；分 6 个阶段
- 约束/验收：MySQL 建表、主键/关联/基础约束、减少重复；浏览器可用、功能完整、主要流程经测试可运行、完成毕业论文
- 明确不包含：预算/成本、团队人数、部署方式、绘图工具、手机号/邮箱

---

## 3. 项目档案（ZC-2608）

| 字段 | 最终值 | 来源 |
| --- | --- | --- |
| 项目名称 | 基于 Spring Boot + Vue 的高校乒乓球赛事管理系统的设计与实现 | 文档「项目名称」 |
| 项目类型 | `capstone`（毕业设计） | 「毕业设计」关键词；文档选题类型勾选框为空 |
| 课程/标准档位 | `dual`（软件工程 + 项目管理双标准） | 文本含「软件工程」；「项目管理」仅出现在参考文献书名中，属工坊口径假设，见缺口 |
| 项目背景与目标 | 文档「研究目标」+ 任务 1–5 摘要 | 文档正文 |
| 目标用户/干系人 | 系统管理员、赛事工作人员、普通用户（运动员） | 文档角色段 |
| 核心范围/模块 | 5 个模块 | 文档任务 4 |
| 业务实体 | 高校、用户、赛事、报名、比赛成绩、积分排名、公告 | 文档任务 2 |
| 前端/后端/数据库 | `vue3` / `spring` / `mysql` | 文档技术栈 |
| 绘图工具 | `both`（Mermaid + DrawIO） | **假设**（文档未写） |
| 部署方式 | `local`（本地/单机） | **假设**（课程设计场景；文档未写） |
| 团队人数 | 1 | **假设**（开题报告为个人毕业设计） |
| 计划周数 | 30 | 进度表日期推算（intake 警告，已核对） |
| 当前周 / 完成度 | 10 / 33% | **假设**（按 2026-10 下旬至当前 2026-12-28 估算） |
| 预算 BAC / 实际成本 AC | 0 / 0 | 文档未提供；EVM 暂不可用，不得编造数字 |
| 合规要求 | 毕业设计课程项目；仅模拟数据；遵守《个人信息保护法》最小必要；不采集真实个人信息；关键操作可回滚 | **假设**（工坊口径） |
| 敏感级别 | `internal` | **假设**（不公开发布） |
| 里程碑 | 6 个阶段，日期与任务来自进度表；**已清除**「学生签名： 年 月 日」等版式噪声 | 文档进度表 |
| 补充信息（脱敏备注） | 来源文档、格式说明、PII 已识别脱敏、假设清单 | 建档补充 |
| 额外要求 | 验收标准、关键约束、交付物（可运行系统/数据库脚本/测试用例/毕业论文） | 文档「指导教师意见」与任务段 |
| 源文档 PII | `masking.count=0`，`has_sensitive=false`（解析层已脱敏，不落字段）；检查结果见 `pii` 报告 | 解析/脱敏层 |

> 数据形状说明：`after/project.json` 里 `acceptance_criteria`/`constraints`/`milestones` 顶层键为 `null`，其内容实际存放在 `raw_notes` 与 `extra_requirements`（intake 的字段映射结果），提示词渲染读取的是后者，不影响生成。

---

## 4. 13 条提示词全文、token 与自动质检

**全文目录**：`docs/acceptance/jinfengming/after/prompts/`（每条一个 Markdown 文件，可直接复制）
**索引**：`docs/acceptance/jinfengming/after/prompts-index.json`（含 token、预算、QC、缓存信息）
**文本读取版**：`docs/acceptance/jinfengming/after/detail-summary.json`（含全文与摘要）

| # | 文件 | 版本 | Token / 预算 | 自动质检 | 字符数 | 本项目的关键校验点（人工抽查） |
| --- | --- | --- | --- | --- | --- | --- |
| A01 脱敏预检 | [`A01-privacy.md`](after/prompts/A01-privacy.md) | v6 | 4,870 / 5,000 | pass · 100 | 6,317 | 说明源文档 3 处 PII 已由解析层脱敏、不写入；敏感字段清单覆盖 `users` 手机号/学号；未误称「无敏感信息」 |
| A02 需求立项 | [`A02-requirements.md`](after/prompts/A02-requirements.md) | v6 | 4,792 / 5,000 | pass · 100 | 6,397 | 5 模块、7 实体、3 角色、乒乓球赛事范围；需求/用例/NFR/验收均可判定；未混入电商/预约流程 |
| A03 挣值分析 | [`A03-evm.md`](after/prompts/A03-evm.md) | v6 | 4,812 / 5,000 | pass · 100 | 6,751 | 预算=0、AC=0 时明示「EVM 暂不可用，不得编造数字」；TCPI 不除零；当前第 10 周/33% 作为假设 |
| A04 图纸生成 | [`A04-diagrams.md`](after/prompts/A04-diagrams.md) | v6 | 4,609 / 5,000 | pass · 100 | 6,685 | 用例/功能模块/系统架构/顺序图/ER 五图；ER 覆盖 7 个真实实体；Mermaid 语法校验；角色不矛盾；`{users}`/`{scope}` 字面量已清除 |
| A05 数据库设计 | [`A05-database.md`](after/prompts/A05-database.md) | v6 | 4,797 / 5,000 | pass · 100 | 6,867 | 7 张表 `universities/users/events/registrations/match_results/rankings/announcements`；MySQL 8.0；校正了「比赛成绩」误映射到 `events` 的缺陷 |
| A06 前端开发 | [`A06-frontend.md`](after/prompts/A06-frontend.md) | v6 | 4,873 / 5,000 | pass · 100 | 7,164 | Vue 3；三端角色正确（系统管理员/赛事工作人员/普通用户）；页面覆盖 5 模块与 7 实体；最小闭环为真实主流程 |
| A07 后端开发 | [`A07-backend.md`](after/prompts/A07-backend.md) | v6 | 4,732 / 5,000 | pass · 100 | 7,328 | Spring Boot；三端角色正确；越权/横向访问校验替代了泛化的「跨项目」；最小闭环为真实主流程；未残留 3.1.0/通用模板角色 |
| A08 版本管理 | [`A08-version.md`](after/prompts/A08-version.md) | v6 | 4,833 / 5,000 | pass · 100 | 7,045 | 1 人团队=作者自检+自审 PR；本地部署 `mvn spring-boot:run` / `java -jar`；MySQL 8 回滚；版本 `0.1.0` 而非 3.1.0 |
| A09 日志规范 | [`A09-logging.md`](after/prompts/A09-logging.md) | v6 | 4,503 / 5,000 | pass · 100 | 6,583 | 日志分级/字段/埋点覆盖 5 模块；审计事件含登录、报名、成绩修改、权限、公告；修正了不存在的「库存/时段」场景 |
| A10 安全质量 | [`A10-security.md`](after/prompts/A10-security.md) | v6 | 4,814 / 5,000 | pass · 100 | 6,601 | 三端权限矩阵；7 实体数据安全；JSON 样例真实换行（修复字面 `\n`）；无凭据未验证不得上线 |
| A11 文档对齐 | [`A11-docs.md`](after/prompts/A11-docs.md) | v6 | 4,711 / 5,000 | pass · 100 | 6,431 | 8 类课程文档；版本统一 `0.1.0`；EVM 0/0 与 A03 边界一致；范围 A01–A10 对齐 |
| A12 变更感知 | [`A12-change.md`](after/prompts/A12-change.md) | v6 | 4,967 / 5,000 | pass · 100 | 6,989 | 当前无待处理变更（CHG-0006 已闭环）；变更 diff 压缩后不超预算；保留回滚与影响矩阵 |
| A13 反馈迭代 | [`A13-feedback.md`](after/prompts/A13-feedback.md) | v6 | 4,280 / 5,000 | pass · 100 | 5,742 | 当前 0 条反馈；以缺陷单/评测运行/评分卡为证据源并标「待接入」；无编造反馈；收尾回填到「项目/导出包」而非「复盘页」 |

**人工/脚本复核结果**（`evidence/verify_final.txt`）：

- 13 条均出现真实项目名（合计 35 次）；A04 覆盖 7 实体；A05 覆盖 `match_results` 等 7 表；A06/A07 含 3 个真实角色；A08 含 `mvn spring-boot:run`、`0.1.0`、MySQL；A11 含 `0.1.0`。
- 未出现：`拾光集市`、`实验室设备预约`、`商品发布`、`购物车`、`秒杀`、`收货地址`、`二手交易`；未出现 `金凤鸣`、`20232501063`、`卢鑫培`、源手机号/邮箱；未出现 `{占位符}`、字面 `\n`、`3.1.0`、`pg`、`python run.py`、`4 人`、`小团队`。
- 模板在 A01/A02/A10 等安全提示中保留的 `138****8000`、`example.edu.cn` 是**通用占位示例**（提示词要求「示例只用虚构/脱敏数据」），不是源文档 PII；`verify_final.txt` 的 `pii:138****8000` 属于此类的预期命中。
- A07 未显式列出 `match_results` 表名，因其职责是接口/服务层，按契约读取 A05（A05 已覆盖表结构）；抽查其资源/接口与 A05 表对应，未见矛盾。

### 4.1 上下游与阶段顺序

生成链路按「立 → 绘 → 造 → 守 → 炼」串行，实际依赖边：

- A01 → A02、A10（脱敏预检是所有环节的前置；A10 安全质量消费 A01/A02/A04/A05/A06/A07/A08/A09）
- A02 → A03/A04/A05/A06/A07/A08/A09/A10/A11/A12（需求立项是全链路依据）
- A03 → A04/A10/A11/A12；A04 → A05/A06/A07/A10/A11/A12
- A05 → A06/A07/A08/A09/A10/A11/A12；A06 → A07/A08/A09/A10/A11/A12；A07 → A08/A09/A10/A11/A12
- A08 → A09/A10/A11/A12；A09 → A10/A11/A12；A10 → A11/A12；A11 → A12/A13；A12 → A13；A13 为闭环终点

逐条提示词均包含「上游依据/输入」与「下一步衔接」，并绑定项目上下文指纹与上游版本；抽查 A04/A05/A06/A07/A08/A11 的上下游引用、`v6` 版本号、产物名（`API-REQ`、`ER-P`、`DDL`、`[DIFF-API]` 等）与依赖边一致，未发现阶段顺序倒置或引用不存在的上游。

### 4.2 验收标准可判定性

- A02 的验收项均带可核验对象（页面/接口/权限/测试）；A04 要求五图覆盖 7 实体并校验 Mermaid 语法；A05 要求可执行 DDL + 7 表 + 索引/范式/事务/迁移回滚；A06/A07 以 3 角色 × 5 模块验收；A08 以分支/提交/PR/回滚与 `0.1.0` 验收；A10 以权限矩阵、凭据与敏感数据门禁验收；A11 以 8 类文档与评分点验收；A13 以证据源与复盘输出验收。闭环节点均可在项目/导出包中回填，非空泛表述。

---

## 5. 暴露的问题与代码改动

### P0（影响真实性/正确性，已修复）

| # | 问题（真实文档/受控样例复现） | 根因 | 修复 |
| --- | --- | --- | --- |
| 1 | `预算 BAC（元）：6400`、`实际成本 AC（元）：4100` 等**带单位/括号/BAC/AC 标签**的字段抽不到 | `_lookup_label` 只做精确标签匹配，不剥离括号、单位与 BAC/AC | `intake.py`：`_compact_label` + 标签归一（去括号/全角半角/单位/BAC/AC），`预算`/`实际成本`/`团队人数`/`当前周`/`目标用户` 均兼容 |
| 2 | 负向技术栈误判：`不使用 React，采用 Vue 3` 抽成 `react`；`不使用 FastAPI、Flask，采用 Python 标准库` 抽不到后端；`从 React 迁移到 Vue 3` 抽成 React；数据库同类问题 | 仅按正向关键词命中，未识别否定/迁移语境，分句不含逗号/顿号 | `intake.py`：`_STACK_NEGATION`、`_is_negated_stack`、`_first_unnegated`、`_STACK_MIGRATION`；`_STACK_CLAUSE_BREAK` 增补 `，,、`；负向首个命中跳过；补 `标准库`、`本地/单机` 选项（`registry.py` 同步） |
| 3 | 脱敏手机号/学号被解析破坏：`138****8000` → `138**8000`、`2023***063` → `2023*063` | `_strip_md` 把 `*` 当 Markdown 强调清理 | `intake.py`：`_strip_md` 用占位保护后只去成对 Markdown；验证 4 种脱敏格式保持原样 |
| 4 | 源文档姓名/学号/指导教师未识别（`学生姓名: | 金凤鸣` 带管道符；`学 号` 带空格）；解析层也不报告 PII | 脱敏正则只认 `姓名：` 连续格式，学号不容忍空格/管道 | `app/engine/masking.py`：姓名/学号/指导教师正则支持管道、空格、前缀；`intake.analyze` 增加 `pii`（count/types/previews）与「已脱敏且不写入提示词」警告；A01 与 `common.py` 的「未检出敏感信息」文案改为如实说明 |
| 5 | 开题报告版式噪声进档案：`学生签名： 年 月 日` 进入里程碑/补充信息；`当前周：第 6 周` 被当作里程碑 | `_section_bodies` 未清签名栏；`_extract_milestones` 把所有「…周」行当里程碑 | `intake.py`：`_strip_doc_noise` 清签名/日期/空栏；`_extract_milestones` 排除 `当前周`/`第 N 周` 元信息行 |
| 6 | A06/A07 角色被渲染成「系、统、管、理、员…」（本次新引入的回归） | `role_phrase` 直接遍历 `ctx.project["target_users"]`（字符串），逐字符输出 | `app/content/build.py`：`role_phrase()` 改用 `project_users(ctx)` 拆分；重生成后恢复 3 个真实角色 |
| 7 | A05 表清单把「比赛成绩」错映射为 `events`，缺 `match_results`；「不写 MySQL/PG 专属语法」在 MySQL 项目里自相矛盾 | `_TABLE_RULES` 顺序先匹配「比赛」→ events；A05 方言句硬写 MySQL/PG | `app/content/design.py`：`成绩` 规则前置；SQL 约束改为「使用本项目目标方言真实支持的语法，不混用其他方言」 |
| 8 | A08 硬编码 `4 人团队`/`小团队 1 人评审`、`python run.py`/`127.0.0.1:8787`、版本 `3.1.0`、`重置真实试用数据`；A11 版本 `3.1.0` | 模板按 demo 项目写死；`app_version` 未使用 | `app/content/build.py` + `assure.py` + `registry.py`：团队模式 1/≤4/>4 动态生成；本地部署/发布/回滚按技术栈生成（`mvn spring-boot:run`、`java -jar`、MySQL 8 回滚）；`_project_version`（默认 `0.1.0`）贯穿 A08/A11；`local` 部署说明改为通用；`真实试用` 改为「既有项目或演示数据」 |
| 9 | 真实文档 A12 因 raw_notes 变更 diff 过长超预算（5,622） | 变更 diff 与 raw_notes 上下文未按预算压缩 | `app/content/retro.py`：变更 diff 值裁剪至 72 字符；`common.py`：A12 的 raw_notes 上限 160；重生成 4,967 |
| 10 | A10/A11 出现字面 `\n`（JSON 示例未换行） | 模板字符串转义错误 | `app/content/assure.py`：`{db}` f-string + 真实换行；全文扫描 0 命中 |
| 11 | 解析/落档边界：`elapsed_weeks` 在样本项目被默认成已完成周数；`raw_notes` 截断文案指「项目档案」可能误导 | 默认值与截断后缀 | `common.py` 截断后缀改「完整内容见随附/导出包」；真实文档 `当前周` 由建档人填写（假设 10） |

### P1（可维护性/一致性，已修复）

| # | 问题 | 修复 |
| --- | --- | --- |
| 12 | A05 物理表名 `t_2`…`t_12`（未映射表名）且表名/说明过长 | `_TABLE_RULES` 补 `users/events/registrations/match_results/rankings/announcements` 等；表名去英文括号；`_biz_short` 换短句 |
| 13 | A04 验收含字面 `「{users}」「{scope}」`，约束重复罗列 7 实体 | 验收改「第 2 节全部角色与范围」；约束改短句 |
| 14 | A05 中「表清单」「状态机」「验收」重复展开过长 | 状态机假设合并；验收行精简；A05 由 5,240 降至 4,797 |
| 15 | A06/A07/A08/A10/A11 缺项目专属角色/部署/版本，沿用通用模板 | 随 #8 一并模板化；角色来自实际 `target_users`，部署来自 `deployment`，版本来自 `app_version`（默认 0.1.0） |
| 16 | A13 收尾语指向不存在的「复盘页」 | `common.py` 改「项目/导出包」；A13 evidence 以缺陷单/评测运行/评分卡为源并标「待接入」 |
| 17 | 测试断言与真实值漂移：A07 token、缓存比例随模板变化 | `tests/test_v2_core.py` 4094；`tests/_v31_e2e.js` 比例区间 26.3–26.4% / 28.4–28.6%；`tests/test_v3_intake.py` 补 `pii` 键 |

> 上述改动涉及文件：`app/intake.py`、`app/engine/masking.py`、`app/registry.py`、`app/content/{common,build,design,assure,retro}.py`、`tests/test_v2_core.py`、`tests/test_v3_intake.py`、`tests/_v31_e2e.js`；另含本轮生成的验收产物与回归截图。

---

## 6. 回归验证

| 验证 | 命令/入口 | 结果 |
| --- | --- | --- |
| 单元 + HTTP 测试 | `python -m unittest discover -s tests -p "test_*.py"` | **Ran 507 tests — OK**（`evidence/full_final.txt`） |
| V3 E2E（账号/社区/钱包/导入/执行/旧版 .doc） | `node tests/_v3_e2e.js`，独立临时库 `tests/_out_acceptance/e2e_jfm_final.db`，端口 8788 | **147 PASS / 0 FAIL**；console/page/network 0（`evidence/e2e_v3_final.txt`）；46 张截图刷新 |
| V3.1 前缀缓存 E2E | 同上临时库/8788 | **55 PASS / 0 FAIL**；console/page/network 0（`evidence/e2e_v31_final.txt`） |
| 真实库健康 | `GET http://127.0.0.1:8787/api/health` | `ok`，`projects=8`，版本 `3.1.0` |
| 已有真实项目保护 | 对比 `...-1602-before-jinfengming.db` 与当前库的 `ZC-2604/2605` 项目行 + 全部提示词哈希 | **ZC-2604 UNCHANGED（26 条版本）、ZC-2605 UNCHANGED（13 条版本）** |
| 临时库清理 | 停止 8788 进程（pid 25280），删除 `tests/_out_acceptance/e2e_jfm*.db` | 完成；真库不受 E2E 影响 |
| 提示词断言扫描 | `evidence/verify_final.txt` | 13 条预算/QC/PII/demo/占位符/角色/表名检查全部符合预期（`138****8000` 为模板通用示例） |
| 回归后重生成 | v6 生成 + 自动 QC | 13/13 pass·100，tokens 4,280–4,967 |

> 回归顺序：改码 → 备份 → 重生成 v6 → 单测 → V3 E2E（临时库）→ V3.1 E2E（临时库）→ 真库只读健康检查；**E2E 的 reset 只作用于临时库**，真库仅通过受控生成/建档操作更新。

---

## 7. 测试/验证入口

- 端到端操作与脚本：`evidence/_jfm_regenerate.py`（生成/导出）、`evidence/_jfm_scan.py`（内容扫描）、`evidence/_jfm_edge.py`（带单位/负向栈/脱敏样例）、`evidence/verify_final.py`。
- 结果文件：`evidence/regen_v6.txt`、`evidence/full_final.txt`、`evidence/e2e_v3_final.txt`、`evidence/e2e_v31_final.txt`、`evidence/verify_final.txt`。
- 解析留档：`intake-analysis.json`、`source-extract.masked.txt`（脱敏后抽取文本）。
- 项目与提示词：`after/project.json`、`after/prompts-index.json`、`after/prompts/*.md`。
- 数据库备份：`D:\Projects\_backups\workshop-20261228-1602-before-jinfengming.db` 等 3 份。

---

## 8. 真实 LLM Key 边界（如实说明）

- 运行环境**未配置真实 LLM Key**；`/api/settings` 显示 `engine=local`，`/api/executions` 的执行走**本地演示引擎**（`demo-engine` / `demo`），按真实前缀标记模拟缓存命中，**不联网、不扣积分、不代表真实模型生成质量**。
- 本次完成的是：规则解析、档案、13 条提示词生成、token 预算与自动 QC、前缀缓存命中统计、导入/建档/生成/变更/反馈/演示执行/导出全链路、真实文档解析边界（OLE `.doc`、脱敏、单位、负向栈、带管道符 PII）与回归。
- 本次**未完成**：把 13 条提示词喂给真实大模型（BYOK / 平台 AI）后的人工评阅、真实任务成功率与对话轮次测量、生成代码/图表/文档的实际质量。自动质检 100 分只表示满足本地规则，不等于真实模型效果。
- 报告中的「提示词质量」结论来自：真实数据填充正确性、逐条内容人工抽查、上下游/验收逻辑核对、预算/QC 规则；不包含 LLM 生成结果。
- 建议接入真实 Key 后做 A/B：同项目同 13 条提示词，对比「本轮 v6」与「历史基线」，记录返工轮次、人工修改比例与验收通过率；当前 `BYOK` / 平台 AI 执行入口已存在，可在「钱包与密钥 → 模型密钥/AI 设置」配置。

---

## 9. 仍然存在的缺口

1. **真实模型效果未测**（最大缺口）：见第 8 节；本次只能证明「提示词内容正确、规则合规、结构可执行」，不能证明「真实模型会产出好结果」。
2. **文档未提供的字段均为假设**：预算/AC=0、团队 1 人、当前第 10 周/33%、部署 local、绘图 both、合规/敏感级别、`app_version=0.1.0`。其中 EVM 因 0/0 显示「暂不可用」，A03 提示不得编造数字；如用于真实答辩，建议在档案中补真实预算/AC/进度后重生成（会触发 CHG + 重算）。
3. **课程档位 `dual` 是工坊口径**：开题报告仅明确「软件工程」；「项目管理」只出现在参考文献书名中。若老师按纯软件工程评分，需在档案切换档位后重生成。
4. **项目类型 `capstone` 为推断**：文档「选题类型」勾选框为空；按「毕业设计」推断为 capstone，若学校口径不同需改为「其他项目」。
5. **旧版 `.doc` 仅文本抽取**：表格网格、勾选框、页眉页脚、版式未保留；`学生签名` 等噪声已清理，但若后续改用标准 `.docx` 可减少信息损失。当前文档中无预算/团队/进度等关键数字，无法凭空恢复。
6. **`acceptance_criteria`/`constraints`/`milestones` 顶层字段为 null**：实际内容在 `raw_notes`/`extra_requirements` 中并被提示词读取；若后续前端/导出按字段名单独取用，需补映射或在 intake 中同时写入顶层。
7. **A07 未逐表列出 `match_results` 等表名**：通过 A05 契约引用，人工抽查无矛盾；若希望 A07 自带表名对照，可在 A07 的 A05 交接段增加一行表清单。
8. **PII 处理边界**：源文档的姓名/学号/教师已脱敏且不写入提示词，但 `pii.previews` 与 `source-extract.masked.txt` 保留了遮罩后的片段（`金**`、`20***63` 等）作为验收证据；如部署到共享环境，应限制 `docs/acceptance` 访问。`138****8000` 是模板通用示例而非源 PII，可能让自动扫描告警，属于已知误报。
9. **A12/A13 的当前状态依赖**：本项目的变更已闭环、反馈为 0；A12 的「无待处理变更」与 A13 的「无反馈」分支是常态，但带变更 diff / 带反馈的完整路径仅在其它项目与 V3.1 E2E 中覆盖，金凤鸣报告未重跑带反馈场景。
10. **未做真实 SQL 执行 / Mermaid 渲染 / 前端编译**：A05 的 DDL、A04 的 Mermaid 只经过模板与规则校验；实际执行需在真实 MySQL/浏览器环境跑一遍（提示词本身要求模型自检并修错，但本次未代跑）。
11. **前端未改代码**：本轮刷新了 E2E 截图（`docs/screenshots/`），但 UI 展示新增 `pii` 警告/字段的渲染效果未做专门的视觉走查（接口/测试已覆盖）；`pii` 仅在导入弹窗/API 返回中可见（若有 UI 未消费则为展示层缺口）。
12. **旧版本与历史**：项目保留 v1–v6 版本（可追溯），v1–v5 含已修复缺陷；交付使用 v6；`docs/acceptance/jinfengming/after/` 已更新为 v6。
13. **真实试用/评审**：未邀请第三方用户按提示词实际完成一次乒乓球赛事系统开发；「可用性」判断基于内容审计与规则分数，缺真实使用时长/返工率数据。

---

## 10. 交付物索引

| 交付物 | 位置 |
| --- | --- |
| 本报告 | `docs/acceptance/jinfengming/REPORT.md` |
| 项目档案 | `after/project.json`；`intake-analysis.json` |
| 13 条提示词全文 | **单文件版** [`PROMPTS-FULL.md`](PROMPTS-FULL.md)（19.5 万字符，按 A01–A13 顺序，含 token/QC 标注）；逐条文件 `after/prompts/A01-privacy.md` … `A13-feedback.md` |
| 提示词索引（token/QC/版本） | `after/prompts-index.json`、`after/detail-summary.json` |
| 回归证据 | `evidence/full_final.txt`、`e2e_v3_final.txt`、`e2e_v31_final.txt`、`verify_final.txt`、`regen_v6.txt`、`edge-probe.json` |
| 复现脚本 | `evidence/_jfm_regenerate.py`、`_jfm_scan.py`、`_jfm_edge.py`、`verify_final.py` |
| 脱敏抽取文本 | `source-extract.masked.txt` |
| 数据库备份 | `D:\Projects\_backups\workshop-20261228-1602-before-jinfengming.db`、`...-1755-before-jfm-fixes.db`、`...-2152-before-final-jfm.db` |

> 所有提示词全文均可在 `after/prompts/` 直接打开；本报告不重复粘贴 13 份全文（合计约 8.8 万字符），避免与文件版本产生双份漂移。
