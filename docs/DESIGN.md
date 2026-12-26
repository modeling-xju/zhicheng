# 智程提示词工坊 · 工程设计说明

> 面向实现与验收：说明原型如何把「双标准 × 13 Agent × 变更/反馈闭环」落到代码里，以及关键取舍、实测证据与已知限制。  
> 需求/给 AI 的完整稿见 [`AI-PROMPT.md`](AI-PROMPT.md)；接口契约见 [`API.md`](API.md)；内容规范见 [`SPEC.md`](SPEC.md)；界面规范见 [`UI-BRIEF.md`](UI-BRIEF.md)。

---

## 1. 总览

```
┌──────────────────────────── 浏览器（原生 ES Modules，无构建） ────────────────────────────┐
│ 工作台 │ 流水线+阅读器 │ 图纸工坊 │ 挣值体检 │ 变更感知 │ 反馈迭代 │ 项目档案            │
│  web/assets/{store,api,app,views/*,ui,form,constants,icons,markdown}.js + styles.css        │
└───────────────────────────────────────┬──────────────────────────────────────────────────┘
                                        │ JSON /api/*（同源）
┌───────────────────────────────────────▼──────────────────────────────────────────────────┐
│ app/server.py  ThreadingHTTPServer：静态站点 / + API 路由 / 下载头 / 错误封装               │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│ app/orchestrator.py  用例编排：新建/改档→变更→生成→闭环→反馈→采纳→重置                     │
│ app/presenter.py     API 展示层：脱敏、摘要、stale 原因、next_action、质检/历史/图纸/导出信息 │
│ app/exporter.py      ZIP 交付包（提示词/图纸/报告/档案）                                    │
├───────────────┬───────────────────────────────┬──────────────────────────────────────────┤
│ app/compiler.py│ app/validator.py              │ app/ai.py（可选 DeepSeek 润色，失败回退）  │
│ 上下文/指纹/预算│ 100 分制质检（10 类检查）      │                                          │
├───────────────┴───────────────────────────────┴──────────────────────────────────────────┤
│ app/content/* 13 个 Builder（纯函数）  ← app/registry.py 单一事实源                        │
│ app/engine/* masking 脱敏 / evm 挣值 / mermaid+drawio+diagrams 五图引擎                    │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│ app/store.py  SQLite（data/workshop.db）：projects / prompt_versions / changes / feedback  │
│ app/services.py 校验/设置/影响面/反馈建议/摘要   app/seed.py 种子与重置                     │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

- **无第三方 Python 依赖**；无 Node 构建；除可选 LLM 润色外不访问外网。
- **单一事实源**：`app/registry.py` 定义 Agent、字段、依赖、产物、评分点、门禁、选项、模板、交接、字段影响；后端、内容 Builder、前端（经 `/api/meta`）共同消费，避免「文档—代码—界面」三套口径。
- **确定性**：`content/*` 是纯函数；同一档案/偏好/变更/反馈状态 → 同一正文与指纹；生成时不使用随机数，时间只进元数据，不进正文指纹。

---

## 2. 核心数据流

### 2.1 生成管线

```
Store(project) ──► services.validate/mask ──► Compiler.prepare(project)
   {safe fields, settings, masking report, evm, changes, feedback}
        │
        ├─► BuildContext(flat/safe/settings/masking/evm/changes/feedback/upstream)
        ├─► content.BUILDERS[agent_key](ctx) ──► 提示词正文（三档）
        ├─► estimate_tokens(text) ──► tokens / budget
        ├─► validator.validate_prompt(record, key, compiled, prepared) ──► quality
        ├─► [可选] ai.polish(text) ──► source=ai / 失败回退 deterministic
        └─► Store.save_prompt(...) ──► 新版本 + 当前指针 + 审计元数据
```

- `Compiler.prepare` 先把原始项目脱敏成 `safe`，再为特定 Agent 组装 `flat`（只保留该 Agent 读取的字段 + 生成设置）。
- 上游摘要来自 `Store.get_current_prompt` 的版本与提取出的关键摘要（不整段复制旧提示词）；`upstream_versions` 进入指纹与 `generation_meta`。
- `context_hash` 覆盖：项目 ID/编号、本 Agent 读取字段（脱敏后）、生成偏好、脱敏计数/类型、上游当前版本、EVM 关键结果（若相关）、变更签名（A12/A13）、反馈签名（A13）。
- `ZC-BIND` 绑定注释写入正文头部（含项目编号/Agent/版本/指纹），质检 `no_cross_project` 校验绑定与项目一致，且不含其他项目编号/名称/指纹。

### 2.2 变更管线（含闭环）

```
PATCH /projects/{id}
  ├─ validate_data（类型/范围/必填/跨字段：elapsed≤planned；actual_cost≤budget）
  ├─ diff_fields → changed_fields（仅提交且实际变化的字段）
  ├─ metadata_version += 1；supersede 旧 open 变更
  ├─ create_change（impacted = direct ∪ descendants；有旧 open 则继承其影响面）
  ├─ update_project（新数据 + 新版本）
  └─ 现有提示词按新上下文重算 stale（前端/详情实时计算）

POST /changes/{cid}/regenerate 或 /generate（带/不带 change_id）
  ├─ 依赖校验（缺上游 → 409 DEPS_MISSING）
  ├─ 目标 = impacted − resolved（或指定子集）
  ├─ 闭环收尾：当剩余只有 A12/A13 且都在本次集合中：
  │     · 预标记 A12/A13 为已解决（使 A12/A13 以最终 resolved 状态生成）
  │     · 按序生成 A12 → A13（A13 失败则 A12 也回滚）
  │     · 任一步失败/跳过 → 回滚预标记，不误报闭环
  ├─ 每个成功 Agent：保存新版本 → add_resolved_agent → 全量覆盖自动 resolved
  └─ 返回 generated/skipped/failed/remaining/change
```

**为什么需要「预标记」**：A12/A13 的上下文包含变更状态与已解决 Agent 集合；若先生成再标记，A12 只能看到「尚未闭环」的自己，与最终状态不一致。预标记让它们按最终状态生成，但必须在所有非闭环项完成之后才允许开始；失败即回滚（`Store.rollback_resolved_agents`），从而兼顾「闭环结论一致」与「不误报」。

- 单条生成接入：若目标属于 open 变更影响面且闭环条件满足，单条 A12/A13 可触发收尾；否则非闭环项未完成时 A12/A13 可以生成（open 分支），但不会把变更标 resolved。
- 批量生成：只生非闭环影响项时**不**自动补 A12/A13（避免半成品闭环）；只有当本次集合已覆盖所有非闭环项时才自动补齐闭环尾部；全量生成同理。
- `resolved_agents` 仅记录实际重算的 Agent；`remaining = impacted − resolved_agents` 实时计算；全部覆盖 → `resolved` + `resolved_at`。
- 新变更 supersede 旧 open：旧变更保留审计，不再参与闭环；新变更继承影响面并从头闭环；已有提示词若上下文一致可跳过（`skipped`）。

### 2.3 反馈与采纳管线

```
POST /feedback
  ├─ 校验（agent/rating/outcome/tags/comment≤500）
  ├─ comment 先脱敏再入库；记录当前 prompt_version
  ├─ 重新计算 summary + suggestions（确定性规则）
  └─ 若已有 A13：a13_stale = (feedback_signature 变化)

POST /feedback/apply
  ├─ 校验 suggestion_ids（去重、存在）→ 合并 patch：
  │     detail_level/token_budget 更新；extra_checks 去重追加
  ├─ update_project（偏好写入；不产生档案字段变更单；metadata_version 不变？
  │     注：偏好变化走 settings 变更，但上下文/指纹变化 → 相关提示词 stale）
  ├─ regenerate（默认 true）：有 open 变更 → 只重算影响面；无 open → 全量
  ├─ 更新 A13（新的反馈/偏好/变更状态）；a13_stale 清除
  └─ 返回 applied/settings/生成结果/feedback/change
```

- 建议规则与优先级见 `services.compute_suggestions` 与 [`AI-PROMPT.md`](AI-PROMPT.md) §7.2；`EXTRA_CHECKS` 将补丁映射到 `extra_checks` 键（`stack`、`diagram`、`frontend_state`、`rubric`），由 `content/common.py` 的附加检查段追加到提示词，`validator` 校验对应门禁/评分点。
- 反馈签名覆盖：条数、平均分、结果分布、标签计数、已应用建议集合、评论与评分哈希；因此新增反馈、采纳建议、重生成 A13 都会改变签名。

---

## 3. 内容生成层

- 目录：`app/content/initiation.py`（A01–A03）、`design.py`（A04–A05）、`build.py`（A06–A09）、`assure.py`（A10–A11）、`retro.py`（A12–A13）、`common.py`（骨架、预算、上下文、附加检查、工具）。
- 每个 Builder：`build_xxx(ctx) -> str`，必须返回完整提示词（含固定骨架与绑定注释）；`BUILDERS` 映射由 `compiler.load_builders()` 汇总。
- 骨架顺序（`common.compose`）：标题头 → 角色 → 上下文 → 上游依据 → 任务与产出 → 评分点/门禁 → 硬约束 → 禁止项 → 验收标准 → 输出格式 → 下一步 → 绑定/收尾。实际实现按子类微调（如 A04 嵌 Mermaid 示例、A12 嵌变更摘要、A13 嵌反馈统计）。
- 三档：`concise` / `standard` / `detailed`。Builder 依据 `ctx.settings["detail_level"]` 切换任务/产出/验收的详略与示例；紧缩档仍保留全部 `produces` 标题、全部硬约束/禁止项、6 条验收与评分点。
- 预算：`registry.DETAIL_BUDGETS = {concise:3200, standard:5000, detailed:6800}`；范围 1800–7200。种子标准档：A01 4960、A02 4960、A03 4959、A04 4858、A05 4957、A06 4456、A07 4558、A08 4312、A09 4470、A10 4756、A11 4717、A12 4635、A13 4996；全部 pass（≤5000）。
- A12 压缩策略（content-b 实现）：状态事件保留完整块；历史 resolved 事件压缩单行（字段 diff 截断 + 直接/传递编号区间 + 重生成进度 + 闭环时间）；`_change_payload(ctx, cap)` 按档位收紧；标准档 >4975 时逐级收紧重 compose；最坏压力用例 4961（open 4 字段 + 2 历史）。
- A13：无反馈/未采纳/已采纳三分支；种子 4996/5000（余量 4 tokens）；后续加内容需同步压缩。
- 质量闸门由 `validator` 负责，Builder 不自行「放水」；`common._constraints_section` 会读取 `extra_checks` 把「技术栈强校验 / 图纸语法与异常分支 / 前端状态完备 / 评分点与追溯矩阵」写入硬约束与验收。

### 3.1 图纸引擎

- `app/engine/diagrams.py::build_diagrams(project)` 返回 5 个 key：`use_case`、`module`、`architecture`、`sequence`、`er`；每个含标题/问题/图例/Mermaid/DrawIO 文件名/校验/一致性说明。
- 输入是脱敏后的 `safe` 项目；从 `scope`、`entities`、`target_users`、技术栈、部署等动态抽取；空值/自定义输入给稳定兜底（不崩溃）。
- `mermaid.py::validate_mermaid`：按 Mermaid v11 规则做语法与结构检查（`flowchart`/`sequenceDiagram`/`erDiagram`/`gantt` 等；中文标签引号、保留字、未闭合子图/引号、非法箭头、空图等）；`drawio.py` 生成并校验可导入 XML（mxGraphModel/mxCell 结构）。
- 单图下载使用中文 DrawIO 文件名（`01-用例图.drawio` … `05-概念ER图.drawio`），走 RFC 5987 `filename*`；导出包为跨平台兼容使用 `D1-use-case.drawio` … `D5-er.drawio` 归档，`diagrams/DIAGRAMS.md` 记录原始中文文件名，`project.json` 保留 `drawio_filename` 字段。
- 前端通过 `/vendor/mermaid.min.js` 本地渲染；测试用 Playwright 实际渲染 35 张图（多项目 × 5 图）通过；种子 5/5 校验通过。

---

## 4. 领域与状态

### 4.1 Agent 顺序与依赖

`privacy → requirements → evm → diagrams → database → frontend → backend → version → logging → security → docs → change → feedback`。

- 阶段归属：`initiation`(A01–A03)、`design`(A04–A05)、`build`(A06–A09)、`assure`(A10–A11)、`retro`(A12–A13)。
- 依赖见 `registry.AGENTS[key]["deps"]`；`security` 依赖 privacy + 全链路；`docs` 依赖 A02–A10；`change` 依赖 A02–A11；`feedback` 依赖 docs + change。
- 依赖 DAG 校验由 `registry.validate_registry()` 在启动/测试时执行；执行顺序必须为拓扑序。
- 影响面：`field_impact`（直接命中）+ 传递闭包（依赖该 Agent 的下游）。跨阶段不改变串行生成顺序：受影响的 A04 可能依赖未受影响的 A02 最新版本（本来就最新），实际生成按执行顺序处理 `impacted`，前置依赖必定在影响集合内或保持最新（若依赖未被影响，其当前版本即可用）。
- 修改 `budget` 等仅影响部分 Agent：直接命中 `evm` 等 → 传递到其下游；`privacy`/`requirements` 只在范围/实体/背景等档案字段变化时受影响。种子 CHG-0001 影响 11 项；CHG-0002 影响 13 项。

### 4.2 提示词版本与状态

- 每次成功生成都新增 `(project_id, agent_key, version)` 行；旧版保留；`is_current` 由查询取最大版本或显式指针（实现：`get_current_prompt` 取 `MAX(version)`；当前版本即最新版本，回看历史不影响当前）。
- 状态在展示层实时派生（不落库）：
  - `locked`：缺上游（`missing_deps` 非空）；
  - `ready`：无 prompt 且无缺失依赖；
  - `stale`：有 prompt 但当前上下文 hash ≠ 生成时 hash（`presenter` 计算并给原因）；
  - `fresh`：有 prompt 且 hash 一致。
- `next_action` 优先级：导出（全 fresh）→ 生成薄弱环节（ready/未生成）→ 重算（stale）→ 生成（locked 且依赖将就绪）→ 反馈/重生成（有 open 变更）→ 完成。前端工作台/流水线按此引导。
- 质量对象随版本保存；stale 不改变质量分，但 UI 明确标记「待重算」。

### 4.3 变更状态

- `open`：有未闭环影响项；`resolved`：全部 impacted 已重算并写入 `resolved_agents`；`superseded`：被更新的变更覆盖。
- `resolved_at` 仅在 resolved 时写入；`resolved_agents` 按重算完成追加；`remaining` 实时计算（不落库）。
- 回滚：若闭环尾部生成失败，`rollback_resolved_agents` 撤销预标记的 A12/A13；已成功的非闭环项不回滚（其新版本有效，可继续重试剩余项）。
- 同一变更重复调用 regenerate 幂等：已 resolved 的跳过，失败的重试；不会因重试重复增版本（已成功者 skipped）。

### 4.4 脱敏

- `engine/masking.py`：模式覆盖手机号、邮箱、身份证、银行卡、学号、姓名（带称谓/字段上下文）、地址、密钥/Token/密码；保留可读结构与前后缀；支持 `raw_notes` 自由文本与档案字段；生成 `masking_report`（count、types、items 脱敏前后对照、fields）。
- 原始项目行只存 SQLite；`presenter`/`exporter` 只输出脱敏视图；`GET` 返回 `raw_notes` 为脱敏版本；前端仅显示脱敏值；`PATCH` 若回传脱敏后的 `raw_notes`（即用户未改），`orchestrator.update_project` 识别并沿用原值，避免把掩码写回库或产生伪变更。
- 测试覆盖：脱敏计数（种子 3 处：姓名/手机/邮箱；另有学号在 raw_notes 中作为测试数据——最终 `masking_count` 以实际报告为准）、提示词/图纸/导出包中不出现原始 PII、`no_pii` 质检与 API 响应检查。
- 边界：脱敏为规则级，不保证覆盖所有自由文本变体；真实生产需结合 NER/字段分类与密钥管理。

---

## 5. 质量、预算与提示词工程

- `validator.validate_prompt`：结构/角色/绑定（fail）、脱敏（fail）、跨项目（fail）、评分点覆盖（fail）、产物覆盖（fail）、上游引用（fail/warn）、预算/长度（pass/warn/fail）、技术栈（fail）、图纸语法（fail/warn）、AI 标注（pass/warn）。
- 评分：`max(0, 100 - 20*fail - 5*warn)`；状态：无 fail 无 warn → pass；仅 warn → warn；有 fail → fail。
- 预算：`tokens > budget*1.15` → length fail + budget warn；`> budget` → budget warn + length pass；否则 pass。`estimate_tokens` 为确定性估算（用于生成/预算/质检一致性；与真实 tokenizer 有偏差，按 15% 容差吸收）。
- 超预算处理：质量面板列出原因；阅读器提供「修正并重生成」；内容侧通过裁剪/收紧 payload/调整档位解决；不改用户设定时预算即建议值。
- 模板/内容迭代记录：
  - 初版骨架 + 13 Builder 超预算（2600–3800 档目标与 3200/5000/6800 不一致）→ 决策上调至 3200/5000/6800 并给 1800–7200 可调范围；随后内容侧压缩到标准档 ≤5000（A01/A03/A04/A05 与 A12 二次压缩；A12 5628→4635）。
  - A13 压到 4996 后仅余 4 tokens，文档注明后续扩展需先压缩。
  - 种子 5 条建议由 5 条反馈触发；S-DETAILED 因 `too_long>0` 被抑制，S-FRONTEND-STATE 由 A06 细节不足触发。
  - 质量评分对种子全部 pass（100）。

---

## 6. 反馈规则引擎

- 纯确定性函数 `services.compute_suggestions(items, settings)`；输入反馈 + 当前偏好；返回未应用建议列表（含 `patch`、`evidence`、`agents`、`priority`、`rationale`、`action`）。
- 规则：见 `AI-PROMPT.md` §7.2；实现中阈值均为 `>=1` 条标签（`too_long`、`off_stack`、`diagram_error`、`short_or_missing`、`frontend_detail`、`rubric_issue`），`S-DETAILED` 额外要求 `too_long == 0`，`S-CONCISE` 要求档位非 concise，`S-FRONTEND-STATE` 仅由 A06 反馈触发；`extra_checks` 已含则不重复建议。
- `apply_suggestion_patches`：校验 id → 合并（`detail_level`/`token_budget` 取补丁值；`extra_checks` 去重并保持顺序）；`suggestion_ids` 去重、保序；返回新 settings。
- `feedback_signature`：条数、评分/结果/标签分布、已应用建议、评论/评分哈希；用于 A13 指纹与 `a13_stale`。
- 已应用建议的审计：`extra_checks` 与 settings 当前值即事实来源；历史版本保留旧偏好生成的提示词；A13 正文记录已应用补丁与重生成范围；不另建「应用历史表」（首版取舍）。
- `a13_stale`：当项目已有 A13 且反馈签名变化，或偏好/变更变化导致 A13 上下文 hash 变化时，展示层标记；采纳后重生成可清除。

---

## 7. 演示数据与可复现性

- `app/seed.py`：`seed_demo(store, now=None)` 生成两项目；`ensure_seed` 空库自动种子；`reset_demo` 清空重建；`python -m app.seed --reset` 手动重置。
- 时间线（相对 `now`，保证任何时刻运行都呈现「最近更新/历史归档」）：
  - 主项目（p_demo_main, ZC-2601）：T−8d 建档+13 条 v1（初始预算 6000/实际 3600、无评价信用、raw_notes 含测试 PII）→ T−3d 5 条反馈 → T−2d CHG-0001（预算 6400/实际 4100）影响 11 项并重算 v2（A12/A13 闭环重算 v3）→ T−1h CHG-0002（范围/实体/背景加入评价信用与信用记录）影响 13 项并重算 v3；最终 A01/A02 v2、A03–A13 v3；CHG-0002 resolved 13/13。
  - 次项目（p_demo_lab, ZC-2602）：T−2d 建档+前两阶段 5 条 v1（A01–A05，`se` 档、Vue 3/Spring Boot/MySQL、预算 3200/实际 1500、8 周第 4 周 45%）；A06–A13 未生成；无变更/反馈/建议。
- 种子关键数值：
  - 主项目：EVM PV 4266.67、EV 3520、AC 4100、SV −746.67、CV −580、SPI 0.825、CPI 0.859、EAC 7454.55、ETC 3354.55、VAC −1054.55、TCPI 1.252、health risk；A13 4996 tokens；导出 52 项（约 287KB）。
  - 次项目：5 条；A06 `ready`（依赖已就绪，可继续生成），A07–A13 `locked`；导出 5 条提示词 + 5 图（A04 仍生成）。
- 测试：`tests/test_http_api.py` 生命周期用例会新建项目、改字段触发变更、按影响重生成、反馈/采纳、检查 A13 与闭环；`test_05` 最后调用 reset 保证套件结束后回到种子态。运行测试会重建 DB，因此**测试后若要演示，直接刷新即可（种子态）；自定义操作会重置**。

---

## 8. 测试与验收证据

| 层 | 文件 | 结果 |
|---|---|---|
| 内容 A01–A05 | `tests/test_content_a.py` | 6 tests OK；三档/产物/评分/预算/图纸示例/脱敏；标准档实测 ≤5000 |
| 内容 A06–A13 | `tests/test_content_b.py` | 7 tests OK；A12 三分支/三档/最坏预算/种子内容；A13 预算回归 |
| 图纸引擎 | `tests/test_diagrams.py` | 全绿；含 Mermaid 渲染（Playwright，35 张多项目图）与 DrawIO 校验 |
| HTTP API | `tests/test_http_api.py` | 5 tests OK：健康/meta/静态；种子详情/阅读/历史/回看；图纸/导出；完整生命周期（新建→生成→改档→变更→重生成→反馈→采纳→A13）；坏 JSON/重置 |
| 汇总 | `python -m unittest discover -s tests -p 'test_*.py'` | **101 tests OK**（3.2s） |
| 浏览器 QA | `tests/_qa_shots.js` + 前端 E2E 实测（真实 8787） | 桌面全链路 E2E **51/51 PASS**（新建→13 条生成→版本历史→删除；次项目补 A06；反馈→A13 stale；预算 6400→6100 触发 CHG-0003 影响 11 项→重生成闭环；采纳 S-CONCISE+S-STACK→13 条升版、建议 5→3；重置恢复）；移动端 **21/21 PASS**（7 视图 390 无横向溢出、5 图实渲、导航/历史/新建）；桌面终验 5/5；**0 pageerror / 0 console error / 0 失败请求 / 0 4xx/5xx**；66 张截图于 `docs/screenshots/` |
| 导出 | `tests/test_http_api.py::test_03` | ZIP 含 13 提示词 + 5 图（Mermaid/DrawIO）+ 报告；约 52 项；主项目 287KB |

关键缺陷修复记录（均为实测发现）：
1. **变更闭环预标记**：A12/A13 在闭环前生成会看到 open 状态，与最终 resolved 不一致；改为「其余项完成后预标记 → 生成 → 失败回滚」，并单测覆盖「生成成功→闭环」「A13 失败→回滚」「批量只生非闭环项不误报」。
2. **`raw_notes` 脱敏回显**：GET 返回脱敏值，PATCH 回传被误判为变更；`update_project` 识别「等于当前脱敏值」的 `raw_notes` 并忽略；修复后生命周期测试通过。
3. **跨字段校验**：补 `actual_cost ≤ budget`（与 `elapsed_weeks ≤ planned_weeks` 一致），非法返回 400 `VALIDATION_ERROR` + 字段 details。
4. **错误码对齐**：项目不存在/变更不存在统一 `NOT_FOUND`（与 API.md 一致）；`DEPS_MISSING` 409 带 `missing_deps`。
5. **A12 预算**：5628 → 4635（-993 tokens），保留全部要求；A13 4996。
6. **必填红点泄漏「必填」文字**：`.field__req` 的 5px 圆点未隐藏文本；修复为 `font-size:0; overflow:hidden;`（前端）。
7. **EVM 仪表游标标签与状态徽章重叠**：前端调整（详见提交/验收截图）。
8. **图标徽记对齐**：A01 脱 / A03 挣 / A09 日 / A11 档 / A12 变 / A13 馈 对齐 UI-BRIEF；`presenter.meta()` 与前端兜底一致。
9. **中文 DrawIO 文件名**：单图下载走 RFC 5987 `filename*` 中文名，导出 ZIP 采用 `D1-use-case.drawio` 等 ASCII 归档名（`DIAGRAMS.md` 对照中文原名）；A04 说明改为「平台图纸页/导出 5 份 `.drawio`」，不再声称仓库有 `docs/diagrams/`。

---

## 9. 安全、鲁棒性与边界

- 仅绑定 `127.0.0.1`（默认）；同源 API；POST/PATCH 限制请求体（2MB）；JSON 解析错误 → 400 `BAD_JSON`；未知路由/方法 → JSON 404；静态资源路径归一化并限制在 `web/` 内；不列目录。
- 错误响应统一 `{error:{code,message,details}}`；500 不返回堆栈（服务端日志记录）；`run.py` 处理端口占用提示。
- 下载：`Content-Disposition` + RFC 5987；`Content-Type` 正确；DrawIO 以附件下载；ZIP 文件名 `zhicheng-ZC-xxxx.zip`。
- 并发：SQLite 连接每请求/每线程独立；`ThreadingHTTPServer`；写操作按请求串行（Python GIL + SQLite 锁）；低并发本地场景足够；不做多用户并发冲突合并。
- 幂等/恢复：生成失败不破坏已有当前版本；变更闭环失败可重试；DB 初始化建表 `IF NOT EXISTS`；WAL/外键按需；种子重置为显式操作。
- 隐私：`raw_notes` 仅本地；脱敏报告可见；LLM 润色只发送脱敏后的提示词；未配置 Key 不发起任何外网请求；前端资源本地化，无外部字体/CDN 请求。
- 已知限制：见 `AI-PROMPT.md` §16 与 README；单机演示、安全扫描为提示词要求而非实际扫描、Mermaid/DrawIO 校验为语法/结构级、评分点模型非院校私有细则。

---

## 10. 关键设计取舍

| 议题 | 选择 | 理由 |
|---|---|---|
| 编排实现 | 本地确定性 Builder + 规则引擎，LLM 可选润色 | 可离线、可复现、质量稳定；LLM 仅改善表达，不污染事实/约束；符合「防提示词污染」要求 |
| 阶段 vs Agent | 5 阶段展示，13 Agent 串行拓扑 | 贴合「立绘造守炼」心智；依赖真实存在跨阶段汇合（安全/文档/变更/反馈） |
| 变更闭环 | 预标记 + 失败回滚 + 自动补齐闭环尾部 | 保证 A12/A13 的闭环结论与最终状态一致，又不让半成品误报 resolved |
| 变更期间 A12/A13 | 非闭环项未完成时不允许生成「闭环态」；可显式生成 open 态 | 防止「13/13 完成」的假象；A12 三分支覆盖演练/追踪场景 |
| 预算 | 三档 + 可调 1800–7200 + 15% 容差 | 避免硬截断破坏完整性；以 warn/fail 交给人/重生成决策；内容侧实测压到标准档 ≤5000 |
| 反馈落地 | 规则建议 + 写回 settings + 全链路重生成 | 闭环可执行、可审计；不依赖黑盒语义分析；评论只作证据 |
| 脱敏位置 | 入库前与展示前双重；原始值仅本地 | 满足「不上传、不串项、不进提示词/导出」；避免把脱敏当展示层装饰 |
| 技术栈 | Python 标准库 + SQLite + 原生前端 + 本地 Mermaid | 零依赖、零构建、离线可跑、交付稳定；适合课程与个人本地使用 |
| 图纸 | 双格式（Mermaid + DrawIO）+ 语法校验 + 示例 | 可渲染、可编辑、可导入；在提示词里嵌可执行示例，减少「画不出来」 |
| 种子 | 两项目 + 相对时间线 + 真实闭环 | 打开即有完整故事：13 条、2 变更、5 反馈、5 建议、5 图；同时留一个未完成项目验证依赖/空态 |
| 错误码 | `NOT_FOUND` 统一 404；`AGENT_UNKNOWN` 等特例 | 与 API.md 一致；前端按 code 做提示 |

---

## 11. 复现步骤

```powershell
# 1) 启动（首次自动建库并写入演示数据）
python run.py
# 浏览器打开 http://127.0.0.1:8787

# 2) 重置演示数据 / 命令行生成
python -m app.seed --reset
python -m app.seed --generate

# 3) 测试
python -m unittest discover -s tests -p "test_*.py"
python -m unittest tests.test_http_api -v

# 4) 可选：启用 DeepSeek 润色（不配置则默认本地规则引擎）
$env:ZC_LLM_API_KEY="sk-..."
$env:ZC_LLM_MODEL="deepseek-chat"
python run.py
```

> 若端口被占用：`python run.py --port 8788`；`--no-seed` 用于空库演示；`--host 0.0.0.0` 仅在你明确需要局域网访问时使用（默认 127.0.0.1，避免暴露本地敏感档案）。

---

## 12. 文档索引

- [`../README.md`](../README.md)：项目入口、快速开始、演示路线、截图。
- [`AI-PROMPT.md`](AI-PROMPT.md)：可直接喂给 AI 的系统设计稿（最终版）；含短版摘要与开工指令。
- [`DESIGN.md`](DESIGN.md)：本文件，工程设计与取舍。
- [`SPEC.md`](SPEC.md)：内容与图纸的详细规格（Builder 约定、预算与验收）。
- [`API.md`](API.md)：HTTP 契约与字段说明（前端/测试/导出的依据）。
- [`UI-BRIEF.md`](UI-BRIEF.md)：视觉、信息架构、7 视图与响应式规范（V1）。
- [`UI-BRIEF-V2.md`](UI-BRIEF-V2.md)：V2 编排画布、运行记录、工坊 Agent 的交互补充规范。
- [`API-V2.md`](API-V2.md)：V2 新增 HTTP 契约（画布、运行、助手会话与动作、工具/知识）。
- [`N8N-NOTES.md`](N8N-NOTES.md)：n8n 源码阅读笔记、吸收/不搬对照与后续方向（参考版本 `06cd6372`，不复制其代码）。
- [`screenshots/`](screenshots/)：1440/390 验收截图与交互实测。

---

## 13. V2 工程记录：从 n8n 借鉴到可验证的 HITL

### 13.1 边界与借鉴方式

- 提示词内容层（13 个 Builder、compiler、validator、EVM、脱敏、图纸引擎）**未改**；V2 只增加"看得见的关系、可追溯的执行、可审批的操作"三件事。
- 参考 n8n（commit `06cd6372`）的交互范式：Agent Builder 的 Build/Knowledge/Sessions/Settings 分工、held actions 的「先预览、再确认」、Run 的步骤/工具轨迹、画布节点与右侧检查器、聊天驱动的 builder。未引入 n8n 的运行时、Vue 工程、渠道接入、MCP、记忆与评测体系；本项目仍是零依赖 Python 标准库 + 原生 ES Modules。逐项对照见 [`N8N-NOTES.md`](N8N-NOTES.md)。

### 13.2 数据模型（SQLite 增量）

- 新增 5 张表：`ai_runs`（运行账本）、`ai_run_steps`（步骤/工具轨迹）、`assistant_sessions`、`assistant_messages`、`assistant_actions`。所有表在 `Store.__init__` 用 `CREATE TABLE IF NOT EXISTS` 幂等创建，老库可直接升级。
- `delete_project` 清理顺序：`assistant_actions` → `assistant_messages` → `assistant_sessions` → `ai_run_steps` → `ai_runs` → 既有提示词/反馈/变更/项目；`reset_schema` 先删后建全部表，避免种子重置残留半截会话。
- 运行与会话都不进导出包：导出只含档案脱敏视图、当前提示词、版本历史、图纸、反馈与变更日志、EVM 与 README；用户可把运行账本视为本机调试/审计数据。
- `Store.cancel_pending_actions(session_id, exclude_action_id=..., except_tools=...)` 用于两个场景：新提案替换同工具的旧 pending；确认/取消动作时清掉同会话其它过期 pending（`settings` 变更时保留 `propose_feedback`）。

### 13.3 画布与依赖边

- `agent_tools.edges()` 从 `registry.AGENTS[*].deps` 派生有向边，方向为**上游依赖 → 下游消费者**：`for to in order: for frm in order: if frm in deps[to]`。`kind="spine"` 当且仅当两端相邻（`index[to] == index[frm] + 1`），其余为 `extra`。
- 当前为 52 条：12 条主线 + 40 条引用；`edge_stats()` 返回 `{edge_count, spine_count, extra_count}`，供画布头部与验收测试使用。
- 曾出现"画布有边但主线为 0"的 bug：最初按 `to → from` 输出，spine 统计只认相邻偏序方向，导致 12 条主线全被归为 extra；`test_01` 用 `edges[0]` / `spine` 断言抓住后改为上游→下游并重新排序。教训：方向语义要写进 docstring 与测试，而不是靠调用方猜。
- 画布节点状态来自 `presenter` 现有分析（fresh/stale/ready/locked/pending），不是新算法；V2 只是把同一份 `project_detail` 复用并加上 `agent_tools`/`agent_knowledge` 展示。避免"画布显示一套、流水线显示另一套"。

### 13.4 运行账本与失败语义

- `runtime.RunRecorder` 负责一次运行的完整生命周期：`start(project_id, kind, trigger, change_id=..)` 写 `running` 行；`add_step(run_id, agent_key, item, ...)` 追加步骤并统计 `generated/skipped/failed`；`finish(run_id, status=..., error=...)` 写耗时、摘要与状态；`set_change(run_id, change_id)` 把批量重算与变更单关联。
- trigger 统一归一化为 `ui`、`assistant`、`seed`、`recalculate`（未知值回落 `ui`）；`run_public/run_detail` 从 `normalize_trigger` 读取。`GET /api/projects/{id}/runs?trigger=` 走同一函数，避免筛选口径不一致。
- `status` 由计数派生：有失败且无生成 → `failed`；有失败或跳过 → `partial`；全跳过且无失败 → `partial`；全部生成 → `success`。跳过项也保留 step（含 reason/counts），方便解释「为什么这次没重算」。
- 失败隔离：`generate_agent` 失败时 `RunRecorder` 仍收尾——批量生成捕获缺陷并写 `failed` 步骤；`recalculate` 在无待办时返回 `nothing_to_do` 但仍留下成功运行记录（`generated=0`）。`test_03` 通过 monkeypatch `_generate_one` 抛异常，验证运行收尾为 `failed` 且不留下半截状态。
- 步骤预算取自提示词记录（`tokens`/`budget`），而不是从设置重新推算；因此详细档/自定义预算下的步骤数字与实际提示词一致。`_generation_item` 在 V2 补了 `budget` 字段，修掉了 run 步骤 `budget=0` 的问题。
- 种子运行（3 + 1）：主项目 1 次全量生成（13 步）+ CHG-0001/CHG-0002 两次 `regenerate`；次项目 1 次 5 步生成。种子不改既有时间线，而是让运行时间与 `now` 对齐。

### 13.5 工坊 Agent：确定性规划 + 动作卡片 + 可选 LLM 兜底

- **规划器**：`assistant._deterministic_plan()` 按顺序识别只读/重算/提案意图；能处理"如果…会怎样"的假设问题（只算不写）、"能做什么"能力说明、"为什么/哪个"解释类问题。无法识别时才走可选 LLM；LLM 只生成自由问答文本（`engine="llm"`），**不创建动作、不写库**，失败回退规则引擎。因此系统在无网络、无 Key 时仍是完整可用的。
- **10 个工具**（见 `agent_tools.py`）：只读 5 个（`get_project_progress`、`find_stale_or_blocked`、`get_evm_brief`、`explain_readiness`、`list_templates`）、自动重算 1 个（`run_generation`，只读/重算低风险，触发即记录 run）、提案 4 个（`propose_patch`、`propose_generate_agent`、`propose_apply_suggestions`、`propose_feedback`）。工具调用写入消息 `meta.tools` 与 `assistant_messages.tool_calls`，前端用 chip 展示。
- **HITL 状态机**：`pending → done`（确认应用）、`pending → rejected`（取消）、`pending → superseded`（被同工具新提案替换或项目被删除/重置）、`pending → failed`（执行时校验失败）；`confirm` 对已决策动作返回 409 `ACTION_DECIDED`；`metadata_version` 不一致返回 409 `STALE_METADATA`。`cancel_pending_actions` 是 V2 修"同一句话重复发导致多张 pending 卡"时补的。
- **确认时重校验**：动作只保存"计划补丁"，不在预览时写库。`_execute_action` 在确认时重新跑 `services.validate_data`（含 AC≤BAC 跨字段校验）、重新计算影响面、重新生成变更摘要；若预算补丁导致 `token_budget` 越界则 `ApiError` 回滚（不写 settings、不建变更单）。这样即便前端/LLM 给了脏数据，最终仍由后端规则兜底。
- **raw_notes 回显陷阱**：GET 详情返回的是脱敏后的 `raw_notes`，用户/Agent 把整份档案回传 PATCH 时若不处理，会把脱敏值当新值写入并造成假变更。`update_project` 检测"提交的 raw_notes 等于旧值脱敏形态"时回退为原值；`test_04` 用一次完整档案回写验证。
- **动作确认后的重算**：`confirm` 只应用档案/偏好并开变更单（或应用建议），不自动跑生成；助手回复会提示"再说一句重算受影响提示词"。`_run_result_reply` 负责把重算结果写成 `assistant_message.meta`（含 `run_id`），并在 `send_message` 的顶层响应中尽量带上 `run_id`，前端据此跳运行记录。
- **取消/过期/并发**：确认前若 `metadata_version` 变了，返回 409 并让动作保持 pending 或标记失败；`--` 的边界是单进程单用户本地应用，不做分布式锁。HTTP 层按请求新建 `Store`（SQLite 连接不可跨线程共享），`ThreadingHTTPServer` 下依赖 SQLite 事务与 `metadata_version` 乐观校验。

### 13.6 V2 过程中修掉的真实缺陷（均有测试或手工验证）

- 依赖边方向反了导致画布 `spine_count=0`：修正 `agent_tools.edges()` 并测试 52/12/40。
- 重复提案产生多张 pending 动作卡：新增 `cancel_pending_actions` 并在新提案前清理同工具 pending。
- `ACTION_ALREADY_DECIDED` 协议误写：实现与文档统一为 `ACTION_DECIDED`；测试按 409 校验。
- run 步骤 `budget=0`：`_generation_item` 补 `budget`；`runtime` 同步修正。
- 版本历史测试误以为升序：`list_prompt_versions` 返回最新在前，测试改为按集合/降序校验。
- 新建项目返回结构是 `{project: {...}}` 而非扁平项目：HTTP 测试改为取 `data["project"]`，并走完整生成→重算闭环。
- 测试辅助模块 `tests/_preview_content_a.py` 被清理后又需要：恢复并保持内容侧 6 项自测通过；避免"跑全量测试缺模块"。
- 前端反馈的两处视觉缺陷：EVM 仪表数值与状态 badge 重叠；`label` 内必填徽标残留"必填"文字（改为纯圆点）。两处均在真实 8787 截图复核。

### 13.7 V2 测试与验收

- `tests/test_v2_core.py`（5 项）：画布边/工具/知识元数据；种子运行与详情；触发器/nothing-to-do/失败注入；助手 HITL 全流程（只读→草案→确认→取消→409→反馈→建议→并发）；只读事实与 EVM 解释。
- `tests/test_v2_http.py`（3 项）：`/api/meta` 扩展、画布、运行筛选/详情；助手 HTTP 会话全链路；新项目"生成 5 条→单条生成→依赖拦截→重算→取消→筛选"。
- 全量 `unittest discover`：**109 tests OK**（V1 101 + V2 8）；`test_http_api` 5 项仍通过（V1 回归）。V1 的 101 项未被删除或放宽，只做了少量契约对齐（如 `ACTION_DECIDED`）。
- 浏览器 E2E（frontend-artisan，真实 8787）：画布 26 节点/52 边、运行 3 条种子/13 步/58 次工具调用、助手只读问答与动作卡确认/取消/409、流水线重算待办、390 移动端；最终计数与截图清单见 README §14。

### 13.8 取舍与已知边界

- 不引入前端框架/构建链：换来了零构建与部署简单，代价是画布布局、SVG 边、抽屉状态都需手写；目前不支持拖拽节点、缩放平移与自动布局。
- 运行是同步的：本地 SQLite + 确定性生成使单次 13 条全量在 0.1 秒量级；若未来接 LLM 或工具执行，需要改成后台任务/队列；当前不假装异步（无轮询、无"进行中"占位）。
- 助手意图识别以规则为主：覆盖面受示例与句式影响；自由问答才交给 LLM，且不参与写操作。真正的"Agent 自主规划 + 工具调用"是后续方向（见 N8N-NOTES 的"不搬/后续"）。
- 单用户本地应用：无鉴权、无多租户、无限流；`--host 0.0.0.0` 仅用于可信局域网演示，默认 `127.0.0.1`。所有"敏感数据"边界仍是本机 SQLite + 导出脱敏；若上公网需重新做威胁建模。
- n8n 的渠道、MCP、Memory、Eval、人审队列、定时调度等能力未实现，仅在文档和后续路线中保留；不会为了"看起来像 n8n"引入无法验证的半成品。

---

## 14. V3：从单机提示词工坊到带账号、社区、钱包与 AI 执行的工坊

### 14.1 目标与边界

V3 把 V2 的「本地单用户 + 确定性生成」扩展成「多用户 + 社区 + 付费/自有模型 + 外部 AI 执行」：

- **账号与角色**：邮箱/手机号 + 密码、邮箱/手机验证码、微信/QQ 扫码；系统角色 `admin`/`user`，项目成员 `owner`/`editor`/`viewer`；会话 Cookie + CSRF + 登录限流。
- **文档导入建档**：上传 `.txt/.md/.docx/.doc/.pdf`（≤2MB；`.doc` = Word 97-2003 OLE，按魔数识别），确定性规则 + 可选大模型抽取 22 个档案字段，回填新建项目表单，用户确认后才落库。
- **社区**：公开/私有分享（提示词 + 成果两栏对照 + README）、Star/Fork、附件/成果节选、管理员下架；Fork 是真实复制一份项目（保留来源链接），不是收藏。
- **钱包与密钥**：充值套餐、订单、沙箱收银台（微信/QQ/支付宝/银行卡，二维码）、积分流水；平台 API Key（`zc_...`，只显示一次）与 BYOK Provider Key（DeepSeek/OpenAI/Moonshot/通义/自定义，加密存储）。
- **AI 同步执行**：两种路径——① 导出提示词/打开外部 AI 手动执行后回填结果；② 平台内异步执行（平台积分 / 用户自有 Key / 演示引擎），通过 Bridge API 或 MCP（7 个工具）让外部 AI 认领任务并回传结果；结果可发布为社区成果节选。
- **管理后台**：账号启停/角色、社区下架、订单与流水只读视图、平台统计。
- **明确不做的边界**：真实微信/QQ OAuth、真实微信/QQ/支付宝/银行卡支付、短信/邮件真实发送都需要外部商户号/应用凭据；本仓库提供**可完整演示的沙箱适配器**与**生产接入口**，不声称在无凭据环境下完成过真实交易或真实 OAuth。生产环境还需 HTTPS、密钥托管（KMS/Vault）、对象存储、风控与合规评估。

### 14.2 模块与数据归属

| 模块 | 职责 | 关键约束 |
|---|---|---|
| `app/secure.py` | PBKDF2-HMAC-SHA256 口令哈希、HMAC-SHA256 计数器模式加密（Encrypt-then-MAC，随机 nonce）、Token/邀请码哈希与脱敏 | 零第三方依赖；密钥 `ZC_SECRET_KEY` 或 `data/.secret_key`；注释明确「生产换 KMS/AES-GCM」 |
| `app/rbac.py` | 角色/成员权限矩阵（项目读/写、社区、钱包、管理）与统一断言 | 单一事实源，HTTP 与 service 都调用 |
| `app/auth.py` | 注册/登录/验证码/扫码沙箱/密码重置/会话/CSRF/个人资料/管理员用户管理 | 登录 5 次/5 分钟失败限流；会话 14 天；Cookie HttpOnly+SameSite=Lax；`token` 仅哈希入库 |
| `app/qr.py` + `app/vendor/qrcode/` | 纯 Python 生成二维码 SVG/PNG（vendored `qrcode` 8.3.1 + 自写 SVG） | 离线可用；不依赖 Node/外部图片服务 |
| `app/billing.py` | 套餐、订单、沙箱支付确认、积分扣减/充值、流水、钱包、平台 API Key、Provider Key、AI 设置 | 订单状态机 `pending→paid/cancelled/expired`；金额以「分」存储；充值按 1 元=100 积分（含赠送）；Key 仅显示一次、密文存库、掩码返回 |
| `app/llm.py` | Provider/模型目录、密钥解析、统一 chat 调用、token 估算与费用换算、执行内容规格 | BYOK 免费；平台额度扣积分；deterministic 演示引擎零成本；失败不伪造成功 |
| `app/community.py` | 发布/取消发布/编辑 README/附件/成果节选、公开列表与详情、我的分享、Star/Fork、管理员下架 | 只允许发布自己的项目；私有内容仅 owner/admin 可见；Fork 后项目归属 fork 用户；快照/成果节选为发布时冻结内容 |
| `app/intake.py` | 文本抽取（txt/md/docx/doc/pdf）、魔数识别（OLE↔doc/ZIP↔docx）、字段识别、置信度/缺失项、技术栈推断、原始约束归档 | 上传上限 2MB、文本截断 60k 字符；`.doc` 由 `legacy_doc.py` 解析；PDF 需可选 `pypdf`；不自动建项目，必须经表单确认 |
| `app/legacy_doc.py` | 旧版 `.doc`（Word 97-2003 OLE）纯 Python 解析：CFB、FIB、片段表、表格行；OLE 与 ZIP 嗅探 | 仅正文/表格/段落级；不还原图片/批注/修订/复杂分栏；加密/损坏 OLE 明确报错；不新增依赖 |
| `app/executor.py` | 执行记录、异步线程执行（平台/自有 Key/演示）、Bridge 任务（创建/列表/认领/提交/查询）、结果回填 | 平台扣费先预检余额、成功后按实际 token 扣费；任务认领用 run scope；认领返回 `prompt_text`；执行失败写 `failed` 不静默吞掉 |
| `tools/mcp_server.py` | stdio MCP Server，7 个工具：`zc_list_projects` / `zc_get_prompt` / `zc_create_task` / `zc_list_tasks` / `zc_claim_task` / `zc_submit_result` / `zc_get_execution` | 仅用标准库 + JSON-RPC；配置 `ZC_BASE_URL`、`ZC_API_KEY`；与 Bridge HTTP 共用契约 |
| `app/server.py` | 路由/鉴权中间件/CSRF/公开路由白名单/请求体上限/静态文件 | V2 路由保持兼容；新增 V3 路由见 `docs/API-V3.md`；请求体上限 12MB（文档 2MB + 附件 6MB 的 base64 余量） |
| `app/presenter.py` | V3 `meta`（auth 配置/导航/features）、项目归属与角色字段、社区/钱包/管理读模型 | 向后兼容 V2 的 `stages/agents` 字段；`nav` 新增社区/钱包与管理入口 |
| `app/orchestrator.py` | 建项归属 `user_id`、来源字段（`from_doc`）、BYOK/平台代次按设置解析 | 普通生成（A01–A13）默认仍走确定性；BYOK 仅润色；平台额度不用于批量生成，避免误扣 |
| `app/seed.py` | V3 演示账号、钱包/订单/流水、2 个公开分享、Star/Fork、5 条反馈、3 条种子运行 | 重置保留当前登录账号与会话；种子不含明文 API Key |

### 14.3 关键设计决策

- **认证与会话**：不引入 JWT，使用「随机 token（库内存哈希）+ HttpOnly Cookie」；CSRF 采用双提交 token（`zc_csrf` Cookie + `X-ZC-CSRF` 头，服务端比对会话中的 CSRF）；扫码登录走 `oauth_states` + 一次性 `login_code` 轮询：无真实微信/QQ 凭据时由沙箱适配器生成二维码指向本地确认页，确认后浏览器轮询拿 code 换会话；真实模式在 `ZC_WECHAT_APPID/SECRET`、`ZC_QQ_APPID/SECRET` 配置后走真实授权地址，但回调仍需公网域名，文档中明确说明。
- **角色与归属**：系统角色存 `users.role`（admin/user）；项目归属/成员存 `projects.user_id` + `project_members`（owner/editor/viewer）。`admin` 可读所有项目并下架社区内容，但不默认替用户改档案；`viewer` 只能读与导出，前端隐藏写操作、后端 403 兜底。旧 V2 项目全部归 `u_demo`；`/api/projects` 只返回可访问项目（`items` 新键 + `projects` 兼容旧键，故 demo 的列表是 2 个，admin 是全部）。
- **登录方式**：演示环境 `ZC_AUTH_SANDBOX=1` 时登录页提供「验证码登录」与「微信/QQ 扫码」；验证码不回显、只写日志/内存表；真实短信/邮件适配器留出接口并在文档标注未接入。`/api/auth/config` 返回登录方法、OAuth 应用是否配置、演示账号提示（仅 sandbox）。
- **文档导入**：不把整篇文档塞进 13 条提示词；只抽取 22 个档案字段与补充备注，前端回填表单由用户确认。`raw_notes` 汇总备注与扩展事实（约束/验收/风险/敏感字段/外部依赖/里程碑/交付物），`source_doc` 记录文件名/大小/摘要/抽取时间/警告。PDF 用可选 `pypdf`（未安装时返回 `UNSUPPORTED_FORMAT` 提示）；旧版 `.doc` 用自研纯 Python `legacy_doc.py`（不引入 antiword/LibreOffice/Word COM 等外部依赖）——不把重型依赖塞进核心运行。
- **社区**：Star 用唯一键（user, showcase）；Fork 复制项目、提示词当前版本、档案（含来源）；发布时冻结 README、成果节选与附件（附件 ≤6MB、只允许图片/文本/PDF/ZIP 等白名单）；私有分享不能出现在公开列表/搜索/详情中（仅 owner/admin 可见）；下架由 admin 执行并保留审计。两栏对照是「提示词清单（只读全文/复制/下载）」 vs 「项目成果（执行结果节选、图纸、导出 ZIP、README）」，不是只展示 README。
- **钱包与计费**：所有金额以分计、以积分记账；充值订单生成后由沙箱收银台确认（模拟扫码支付），真实支付只留适配器接口；平台额度扣费遵循「平台额度只用于 AI 执行，不用于批量生成」；BYOK 免费；演示引擎免费；生成失败/演示不扣费。流水与订单一致，重置时重建。
- **API Key 与 Provider Key**：平台 Key 只显示一次，库中只存哈希+前缀；Provider Key 用 `secure.encrypt` 加密存库，接口只返回掩码；两种 Key 都不能通过任何列表接口取回明文。Provider Key 的 `base_url` 只允许 http/https 且做 SSRF 风险提示；不在日志打印 Key。
- **AI 执行与 Bridge/MCP**：执行是后台线程 + 轮询（不伪装流式）；MCP 与 Bridge 是同一任务契约的两个入口：外部 AI 通过 `zc_create_task`（需要项目权限）拿任务，`zc_claim_task` 领取**提示词全文**与上下文，执行后 `zc_submit_result` 回传 `output` 与 token 用量，平台侧生成执行记录（BYOK 模式不扣平台额度，平台模式按 token 扣）。认领是独占的（`pending→running` 乐观更新），重复认领返回 `TASK_ALREADY_CLAIMED`；过期/失败任务可重新创建。
- **文档与实现顺序**：`docs/API-V3.md` 是 V3 唯一接口契约；`docs/V3-BRIEF.md` 是前端/验收任务书；`docs/DESIGN.md` 本节目记工程决策。实现顺序：secure/rbac → auth/billing/llm/community/intake/executor（并行）→ store/presenter/orchestrator/server/seed 集成 → 旧测试适配与 V3 HTTP/E2E → 前端联调。

### 14.4 安全与隐私边界（必须如实对外）

- 本机沙箱默认：口令 PBKDF2、会话 token 哈希、Provider Key 加密、CSRF、登录限流、权限校验、上传类型/大小限制；`.secret_key` 默认落在 `data/`，生产必须用环境变量注入并妥善保管。
- **没有做的**：HTTPS 终止/TLS、WAF、真实短信/邮件、真实第三方 OAuth 与支付、密钥托管 KMS、审计日志防篡改、IP 级风控/验证码、团队级配额、对象存储与 CDN、备份/容灾、个人信息保护合规评估。任何公网部署前需补齐。
- **沙箱 vs 真实**：`ZC_PAY_SANDBOX=0` 或真实 `ZC_WECHAT_*`/`ZC_QQ_*` 配置后对应适配器会尝试真实流程；但无商户/应用凭据时不可用。README 和 UI 明确标注「沙箱」「演示」，不把模拟支付/模拟 OAuth 描述成真实交易。
- 密钥与敏感信息：API Key 明文只在创建响应出现一次；Provider Key 不回显；用户密码不可逆；文档/附件/执行输出均按项目权限隔离。日志不打印 Key/密码/验证码。
- 测试与演示数据均为虚构；`data/workshop.db` 含测试用明文与密文，不要公开或提交。

### 14.5 V3 过程中修掉的真实缺陷

- 旧测试 `_Client` 未登录导致 V2 回归变 401 → 测试助手改为自动登录 demo 并带 Cookie/CSRF（同时保留匿名访问公开路由的用例）。
- `POST /api/projects` 在 V3 返回 500：`orchestrator.create_project` 返回 `{project: detail}`，HTTP 层误取 `out["project"]["id"]` → 改为直接返回 `out`；同时补 `RUN_NOT_FOUND` 映射（V2 契约）。
- 冒烟发现 `GET /api/admin/overview` 扁平字段（users/projects/showcases/orders）与任务书假定的 `{totals}` 不同 → 后端统一为扁平结构并在测试/前端对齐。
- 种子与 `API-V3.md` §5 不一致（admin 额度、demo 额度、社区数量、种子 Key）→ 以 `seed.py` 实际为准同步文档；社区种子改为 2 个公开分享（均 demo）、周屿 star/fork、无预置 API Key、无预置付费订单以外的复杂执行。
- 前端登录提示写死 `Demo@123456` 对管理员错误 → 改为按账号显示（admin 为 `Admin@123456`），并在演示账号卡上分别标注。
- 文档导入上传体积：服务端 `MAX_BODY` 原为 2MB，base64 后不足 → 提升到 12MB（仍限制业务文件 ≤2MB、附件 ≤6MB）。
- `seed` 在已有用户库上重置时 `get_user` 调用失败（`store.get_user` 在 auth 模块）→ 改为 `auth.get_user`；种子清库时保留当前登录用户/会话，其余重建。
- 社区附件/成果与执行关联：`artifact_execution_ids` 由服务端从执行记录校验归属，不信任前端提交的任意 ID。

### 14.6 V3 测试与验收

- 后端：`tests/test_v3_auth.py`（70）、`test_v3_billing.py`（123）、`test_v3_community.py`（40）、`test_v3_intake.py`（35，含真实 PDF/DOCX/加密文档与超限用例）、`test_v3_exec.py`（49，含 MCP 工具调用与 Bridge 任务流）—— 全量 `unittest discover` 共 **426 tests OK**（29.9 秒，2026-12-26 08:05 最终运行，输出 `tests/_out_all.txt`）。
- HTTP 集成：独立 `tests/_v3_smoke.py`（临时库/临时端口 + 真实 MCP 子进程，52 项，输出 `tests/_out_v3_smoke.txt`）：认证、CSRF、角色/成员、文档导入（txt/md/docx/pdf）、社区发布/star/fork/私有可见性与 PATCH/DELETE、钱包充值/支付/流水、API Key/Provider Key、AI 执行（demo/BYOK/平台）、Bridge 任务认领/提交、MCP 冒烟、管理后台与重置；浏览器全流程由 `tests/_v3_e2e.js` 覆盖。
- 浏览器 E2E：`tests/_v3_e2e.js` 在真实 8787 + V3 干净种子上完成 13 段全流程，**147/147 PASS**、0 console error / 0 pageerror / 0 network anomaly、46 张截图（`tests/_out_v3/e2e-report.json`）；收尾 reset 后复核 demo 2 项目 / 主 13 fresh / 社区 2 公开 / RUN 3 / 余额 3280。详见 README §14.2 与 `docs/V3-BRIEF.md` §14。
- 旧 V2 109 项测试全部保留并适配登录；`test_content_b` 等会读真实种子的用例仅在干净种子下稳定（执行前先重置）。

### 14.7 取舍与后续

- 不做真实支付/OAuth 的「假成功」：沙箱流程可点、可回滚、可核对流水，但真实通道需要凭据与合规，明确留给生产适配器。
- 后台执行用线程而非 Celery/Redis：单机演示足够、零依赖；多实例部署需要任务队列与幂等锁（Bridge 的认领已是乐观锁，可平滑替换）。
- 社区没有评论/关注/通知/相似推荐；Star/Fork 是核心。两栏详情把提示词全文与成果节选并排，README 做介绍；附件与成果节选冻结在发布时，避免后续项目变更让分享失真。
- 管理后台是「运维视角」的只读统计 + 账号状态/角色 + 内容下架，不做复杂 RBAC 配置器或财务对账；后续可加审计导出、举报队列、配额与套餐管理。
- MCP 仅标准库实现 stdio 传输；SSE/HTTP 传输与 OAuth 授权留作后续；Bridge API 已足够让任意语言/Agent 接入。

---

## 15. V3.1 工程记录：提示词缓存命中（`zc-cache-v1`）

> 需求（2026-12-26 08:36，用户原话）：「提示词考虑缓存命中」。口径与接口见 `docs/CACHE.md`；验收留档见 README §14.1 与 `docs/V3-VERIFY.md` §9。

### 15.1 判断与取舍

- 13 条提示词共享同一份项目档案，原版每条都把「项目背景/范围/实体/全局规则/验收/禁止项」整段重写，且**文首是生成时间、版本、上下文哈希**——任何一次重生成/切档都会改变开头字节，无法形成可复用前缀；执行记录也只有总 token、看不出缓存命中与节省。
- 设计原则：**不改变事实、约束、章节与质检**，只重排信息稳定性——「共享且稳定 → 文首逐字一致；Agent 独有 → 中间；每次易变 → 尾部」。缓存优化不是“把提示词写短”（实际前缀约 1.2k tokens 是固定成本，靠第 2 条起复用摊薄）。
- 关键取舍：
  1. **档位不进前缀**：`detail_level` 只影响正文与运行信息。切档时旧提示词正文过时需重算，但共享前缀仍逐字相同，前缀缓存继续可复用；若把档位写进前缀，切档会让 13 条前缀整体失效。
  2. **共享字段取 13 Agent 字段交集（7 个）**：`name/project_type/course_profile/description/scope/entities/extra_requirements`，全部脱敏后入前缀；`raw_notes`（可能含 PII）只留在需要它的 Agent 正文，不进共享前缀；`target_users/tech/EVM/团队` 等 Agent 私有信息不进（否则既泄题又破坏逐字一致）。
  3. **前缀哈希不含标记自身**：`prefix_hash` 只覆盖共享快照 + 全局规则的渲染文本；`prefix_tokens` 通过最多 8 轮迭代到固定点后写进 `ZC-CACHE` 注释；key = `zc1:<code>:<prefix_hash 前 10 位>`，由 `prompt_cache.cache_key` 单一实现。
  4. **对齐判定用键 + 文首 + 前缀解析**：`aligned` 只统计文首标记合法、key 等于当前期望键且前缀可解析的提示词；改共享字段后旧提示词 key 变旧 → `aligned=0`、`saved_* = 0`，重算后恢复 13/13。
  5. **旧提示词向后兼容**：V3.0 文本无合法前缀 → 仍可读/导出/执行，但缓存对齐为 0；`stale_reasons` 加“提示词版式已升级（新增共享缓存前缀），建议重新生成”；不自动重写历史版本。

### 15.2 版式与实现位置

```text
<!-- ZC-CACHE key=zc1:ZC-2601:bbfa82e76f prefix_tokens=1181 hash=bbfa82e76f157647 -->
## 共享缓存前缀
（适用 13 道工序 · 项目快照 7 字段 + 脱敏说明 + 全局强制约束 + 全局验收基线 + 全局禁止事项）
<!-- /ZC-CACHE -->

## A01 脱敏预检 Agent 提示词 · 拾光集市 · 校园二手交易平台
…角色 / 第 1–10 节（本 Agent 独有：上下文、上游、任务、交付、质量门禁、输出格式、附加验收与禁止…）…
## 运行信息（文末，易变）
- 版本 v2 ｜ 生成 … ｜ 标准档 ｜ 预算 ≤ 5000 tokens ｜ 元数据 v3 ｜ 缓存键 `zc1:…` ｜ 前缀 1181 tokens
- <!-- ZC-BIND project=… code=… prompt=… version=… context=… upstream=… detail=… cache=… -->
```

- `app/prompt_cache.py`：`CACHE_LAYOUT/CACHE_START_PREFIX/CACHE_END/SHARED_FIELDS`、`cache_key`、`parse_cache_prefix`、`extract_cache_prefix`、`starts_with_cache_prefix`、`cache_hit_rate`、`cache_savings`、`cache_summary`、`prompt_cache_info`、`project_cache_summary`、`cache_alignment` 等；纯函数，无 DB/网络依赖。`prompt_cache_info` 兼容旧调用；`cache_summary` 支持 `aligned` 参数（对齐数 = 可复用提示词条数，`prompts_ready` 仍为已生成数）。
- `app/content/common.py`：`build_cache_prefix(ctx)` 渲染并迭代 token；`compose(ctx, spec)` 改为「前缀 → 标题/角色 → 1–10 节（第 2/6/8/9 节只列本环节补充项并指向前缀）→ 运行信息 → `ZC-BIND`」；全局约束/验收/禁止项只在前缀出现一次；保留 `_context_section`/`_upstream_section` 等每 Agent 差异；gzip/预算不变。
- `app/compiler.py`：`_hash_payload` schema 升 `zc-ctx-v2`；生成后从文本解析 `cache`（`cacheable/key/prefix_hash/prefix_tokens/prefix_chars/shared_fields/detail`）写入编译结果与 `generation_meta`；`build_context` 保持 v2 语义。
- `app/validator.py`：角色检查放宽（名称/ID 可在前缀+标题+角色段内命中，不再只看前 600 字符）；新增 `cache_prefix` 检查（文首、标记闭合、key 合法、`prefix_tokens > 0`），`CHECK_LABELS` 变 17 项。
- `app/orchestrator.py`：`generation_meta` 增 `cache`；`_generation_item` 透传；其余闭环/版本/哈希逻辑未动。
- `app/presenter.py`：`meta.cache`、`health.features.prompt_cache`；`project_detail.cache`（`key/prefix_hash/prefix_tokens/prompts_ready/aligned/total_tokens/prefix_share/saved_tokens/saved_ratio/prompts[]/expected{key,prefix_hash,prefix_tokens,prefix_chars}/active/notice`）；`prompt.cache`；`_cache_view` 期望前缀用 `build_cache_prefix` 并补 `prefix_chars`（12:12 修复）。
- `app/seed.py`：重置时不再写静态提示词文本，改由 `orchestrator.generate_all` 按当前版式现场生成（一次 13 步运行）；种子时间线/版本（A01/A02 v2，A03–A13 v3）与缓存对齐由此自然成立。
- 执行/计费（cache-exec 协作）：`app/llm.py` `cache_usage_tokens`、`_extract_usage` 增 `cached_tokens/cache_miss_tokens`；`app/billing.py` `CACHE_HIT_DISCOUNT=0.1`、`usage_cost_credits`/`usage_cache_savings`/`charge_usage(usage=)`；`app/store.py` `ai_executions.cached_tokens` 原地迁移；`app/executor.py` demo 按真实前缀模拟命中、BYOK/platform 按厂商 usage、Bridge 回填与视图字段；`tools/mcp_server.py` 透传；`tests/test_v3_cache_exec.py` 45 项。
- 前端（frontend-artisan）：`web/assets/cacheui.js`（展示纯函数与降级）、`pipeline.js` 缓存带/行 chip/阅读器 pill、`canvas.js` 节点小标+检查器缓存卡、`execute.js`/`account.js` 执行与 Bridge 徽章、`styles.css` 响应式；`tests/_v31_e2e.js` 55 项、7 张 `v31-cache-*`。

### 15.3 预算收敛与问题记录

- 首轮版式实测：13×3 档多项目出现 19 个预算问题（标准/精简超 5000/3200），主因前缀重复了过多全局条目与快照提示、正文仍带旧提示。经三轮收敛（快照 ≤1200 字符、全局约束/验收/禁止压到短条目、正文第 2/6/8/9 节只留补充项、运行信息缩短、调换尾注）后：`test_content_a` 0 问题；主项目标准档 4,246–4,930；精简档三例 3,068/3,057/3,163，数据库约 3,16x；详尽档 ≤6,400；`test_content_b` 7/7；A13 由 4,996 降至 4,930（余量 70）。完整基准见 `docs/CACHE.md` §8。
- 变更/反馈联动未破坏：A12 哈希仍含 change 签名、A13 含 feedback 签名与历史；预标记闭环算法未改；A13 在反馈/建议变化时仍会重生成并保持前缀对齐。
- 生成后 `cache` 字段：prompt 记录、版本历史、执行/任务视图都带缓存信息；旧库迁移只加列不清库。
- 修复：① `presenter._cache_view` 期望 `prefix_chars=0`（构建函数未返回该键）→ 用前缀文本长度补齐，并在 `test_v3_cache_api` 加断言；② 旧截图 notice 文案未更新 → 重启 8787 + `--reset` 切新种子后重拍；③ `test_v2_core` 两处 token 断言更新（4960→4893、4558→4492）；④ `test_v3_billing` 4 处 usage 全等断言补新键（`cached_tokens/cache_miss_tokens`）。
- 测试：`unittest discover` **492 OK**；`test_v3_cache_exec` 45、`test_v3_cache_api` 6、`test_v2_core` 5、`test_content_a` 6、`test_content_b` 7；`tests/_v31_e2e.js` **55/55**（37.8s，0 console/pageerror/net）；独立冒烟 52 项不受影响。

### 15.4 边界与后续

- 真实命中由厂商决定；本项目保证“前缀逐字相同 + 键稳定 + 可核对”，并如实解析 DeepSeek/OpenAI 等缓存 usage；demo 命中为本地模拟，BYOK/platform 不伪造；折扣是平台演示口径非厂商真实价目。
- 未做：Anthropic 显式 `cache_control`、跨项目/团队前缀池、按模型自动切换版式、真实厂商 tokenizer/价目表、缓存趋势看板、提示词历史回滚。
- 相关文档：`docs/CACHE.md`（面向实现与验收的完整契约）、`docs/API-V3.md` §4.11/§5.6、`docs/V3-VERIFY.md` §9、README §15。

---

## 16. 补丁记录：旧版 `.doc` 与 OLE 伪装 `.docx`（2026-12-26 下午）

- **触发**：用户上传 WPS 生成的「乒乓球.docx」失败——文件实为 OLE Word 97-2003 二进制（`D0 CF 11 E0`），扩展名却是 `.docx`；旧 `intake` 按 ZIP 解包报 `INTAKE_FAILED`。
- **方案**：新增 `app/legacy_doc.py`（CFB/FIB/片段表/表格行，纯 Python，零新依赖）；`intake.extract_text` 按魔数识别 OLE/ZIP/RTF；`.docx` 遇 OLE 转 `.doc` 并 warning，`.doc` 遇 ZIP 转 `.docx` 并 warning；RTF/损坏/加密分别 422 明确错误。字段抽取同步增强（题目表格、模板标题排除、Tab 表格、面向/用户句式、范围/实体降级句式、复选框行排除、进度日期估算）。
- **UI**：`newproject.js` 接受 `.doc`；修 `.intake-detected` 从单行 pill 改两列卡片；真实上传 `乒乓球.docx` 结果 16/22 字段双列展示、回填正常；截图 `v3-intake-1440.png` 重拍。
- **验证**：`tests/test_legacy_doc.py` 15 + `test_v3_intake` 35；全量 **492 OK**；活体 API 200（16 字段/9 缺口/3 warning）；UI 0 console/pageerror。详见 README §14.4 / §16、`docs/V3-VERIFY.md` §10、`docs/API-V3.md` §2/§7。
- **边界**：正文/表格/段落级还原；不解析图片、批注、修订、文本框、复杂分栏、`.wps` 自有格式与加密 OLE；扫描版 PDF 仍无 OCR。
