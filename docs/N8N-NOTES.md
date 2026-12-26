# n8n 参考笔记：前端与 Agent 设计如何进入 V2

> 对应本轮需求（m02302）：参考 [n8n-io/n8n](https://github.com/n8n-io/n8n) 的前端与 Agent 设计。
> 参考仓库以 sparse clone 方式放在 `../../_refs/n8n`，只读，未修改；本项目的代码仍全部在
> `D:\Projects\zhicheng-prompt-workshop`。参考时的 `HEAD` 为 `06cd6372`（`git rev-parse --short HEAD`）。
> 下面的路径都相对 n8n 仓库根目录，便于按 commit 复核。

## 1. 我们实际看了什么

| 主题 | 文件 / 目录 | 关键事实 |
| --- | --- | --- |
| Agents 工作台 | `packages/frontend/editor-ui/src/features/agents/views/AgentBuilderView.vue`、`agents/agents-design-language.md` | n8n 的 Agents 不是拓扑画布，而是「配置 + 助手 + 试跑」：Build / Knowledge / Sessions / Settings 四个 tab；未发布的 Agent 每次进入默认打开 builder 助手；右侧测试面板宽度约为主区域 30%，且「测试可用」受助手运行态约束；草稿与已发布分离。 |
| 会话与待确认动作 | `.../features/agents/components/chatMode/AgentHeldActionsTray.vue`、`AgentRunHeldActionsModal.vue`、`useAgentHeldActions.ts`、`components/interactive/N8nChatActionCard.vue`、`@n8n/design-system/src/components/N8nApprovalCard/ApprovalCard.vue` | 模型遇到需要审批的工具调用时，不直接执行：工具调用进入 held action 队列，托盘浮在输入框上方；待确认卡片可以**替换 composer** 占据输入区，会话与后台运行不被阻塞；用户在卡片上确认或取消。 |
| 运行记录 | `.../features/agents/components/runs/AgentRunTile.vue`、`AgentRunRows.vue`、`AgentRunSidePane.vue`、`composables/useAgentRunSidePane.ts` | 一次运行被压成一行 tile（阶段、耗时、结果/判定），点击后在侧栏展开成时间线；运行记录与日志详情分离，可回到对应会话。 |
| 执行日志与步骤 | `.../features/execution/logs/components/LogDetailsPanel.vue`、`features/execution/logs/logs.store.ts`、`.../features/ai/assistant/components/Agent/AskAssistantBuild.vue`、`builder.store.ts`、`AIBuilderDiffModal.vue` | 左侧日志时间线 + 右侧详情；详情按 Input / Output / Details 分块，列出 token 用量、迭代次数、耗时；助手侧有工具调用折叠组、活动步骤组、版本卡与差异确认。 |
| 画布与检查器 | `.../features/workflows/canvas/components/Canvas.vue`、`WorkflowCanvas.vue`、`CanvasNode.vue`、`.../features/ndv/` | 节点带运行状态（运行中 / 成功 / 错误 / 未执行 / 已禁用）与主/次连接点；运行按钮与更新/删除图标条悬停在节点旁；右侧 NDV 以 Input / Output / Settings 分栏检查节点。 |
| Agent 编排内核 | `packages/@n8n/ai-workflow-builder.ee/src/agents/{planner,responder,supervisor}.agent.ts`、`src/tools/`、`src/validation/`；`packages/@n8n/nodes-langchain/nodes/agents/Agent/Agent.node.ts`、`AgentTool.node.ts` | 编排器把「规划 / 回应」拆成不同 agent，工具是独立、有 schema 的能力单元；工具支持审批与 guardrails；LLM 负责选择与组织，真正执行由运行时托管。 |
| 实例级助手 | `.../features/ai/instanceAi/embed/InstanceAiChatPanel.vue`、`.../features/ai/instanceAi/` | 嵌入侧的聊天面板包含会话历史、工具调用轨迹与可回放的执行步骤；错误与执行态在消息流内可展开。 |

> 说明：实际核对时发现 `agents/components/AgentHeldActionsTray.vue` 与 `packages/nodes-langchain/nodes/agents/Agent` 这两个路径不存在；正确位置是上表的 `chatMode/` 与 `packages/@n8n/nodes-langchain/nodes/agents/Agent/`。

## 2. 吸收进「智程提示词工坊」V2 的设计

V2 的目标不是把 n8n 的前端搬过来，而是借它的**交互范式**，补上 v1 最大的缺口：
v1 能生成 13 条提示词，但用户看不到「它们为什么这样连、系统做过什么、助手能替用户改什么」。
V2 因此新增三个相互咬合的部分：

### 2.1 编排画布（`#/canvas`）——借 n8n 的「节点状态 + 检查器 + 弱化连线」

- 13 个 Agent 按 5 阶段（立 → 绘 → 造 → 守 → 炼）排成 5 列；节点显示汉字徽记、名称、当前版本、fresh / stale / 未生成状态环。
- 摘要区展示 13 个节点、52 条依赖边（12 条主链 + 40 条跨阶段依赖）、版本数、待重算数。
- 点击节点：Canvas 高亮它的 **上游 / 下游热路径**，右侧检查器显示该 Agent 的字段、上游/下游、工具调用、知识来源、当前提示词摘要、生成时间、质量与「生成 / 查看 / 重算」入口。这对应 n8n 的 NDV 三栏检查器，但把 Input/Output 换成了「上下文来源 / 输出提示词 / 工具与知识」。
- 关键区别：n8n 的 workflow 是自由拖拽图；智程的 13 步依赖是**确定的软件工程 + 项目管理课程流程**，所以边不是用户连的，而是由 `app/registry.py` 的领域依赖算出来的。画布是**只读拓扑 + 操作入口**，不做拖拽，避免让用户「连错流程」。
- 节点操作条对应 n8n 节点旁悬浮的运行/更新/删除图标；在智程里只保留「重算此节点」「打开提示词」，不提供删除节点（13 个工序是固定方法论）。

### 2.2 运行记录（`#/runs`）——借 n8n 的运行 tile + 时间线 + 步骤详情

- 每次批量生成、单节点生成、变更重算、待办重算、采纳建议后的重算，都会落一条 `ai_runs`；每个 Agent 生成是 `ai_run_steps`，记录输入摘要、输出提示词（agent/version/tokens/质量）、工具调用、耗时、状态。
- 列表页用 run tile 的密度：kind 筛选 + 状态/触发来源标签 + 生成/跳过/失败计数 + 剩余待办；展开后是时间线（每步一个节点，可点开看工具调用与输出），对应 n8n 的 `AgentRunRows` + `AgentRunSidePane`。
- 「工具调用」是真实的后端事件，不是为了截图造的数据：`agent_tools.py` 为每个 Agent 声明 6 类工具，编译器在生成时实际执行 `project.read`、`masking.safe`、`upstream.read`、`quality.validate` 等，再写入 run step。这对应 n8n 的 tool call 轨迹，让「系统到底做了什么」可审计。
- 失败可追踪：运行有 `running / success / partial / failed` 状态；单步失败会出现在 steps，批量生成会汇总 `failed`，不再静默吞掉。

### 2.3 工坊 Agent（顶栏「工坊 Agent」抽屉）——借 n8n 的会话 + held actions + 动作卡

- 常驻右侧抽屉（桌面 420px，移动端全屏）；有历史会话、欢迎页快捷问题、消息流、工具调用折叠组、快捷追问。
- 只读问题（「现在最该做什么？」「解释挣值」「为什么 A13 是旧的？」）由确定性规划器 + 真实工具回答；不调用 LLM 也能工作。
- 写操作**不直接执行**，先生成「待确认动作卡」：
  - `propose_patch`：改哪些字段、改成什么、影响几个 Agent；确认后走真实的 `PATCH` 变更闭环。
  - `draft_feedback`：为某条提示词起草反馈；确认后落 `POST /feedback`，并标 A13 待重算。
- 待确认卡出现在消息流中，输入框上方有「待确认 N 项」托盘（对应 n8n 的 `AgentHeldActionsTray`）；确认/取消按钮与 409 过期保护都在服务端完成（`assistant_actions` 状态机 `pending → applied / rejected / superseded / failed`）。
- 卡片确认后**回复先用确定性链接总结执行结果**，再让可选 LLM（`ZC_LLM_API_KEY`）润色；未配置 LLM 时仍是完整可用的本地规则引擎。LLM 只负责措辞，不能直接执行工具或改数据；确认必须由用户点击。
- 这吸收了 n8n 的核心安全范式：**LLM 提议、用户确认、服务端执行**；但把 n8n 的「工具调用审批」落成了更贴近本项目的两类业务动作：改档案 / 写反馈。

### 2.4 工具与知识可见——借 n8n 的 Agent 配置与 guardrails

- Agent 检查器展示 6 类工具（读档案、读上游、脱敏、校验、检索知识、生成/导出），并显示每个 Agent 的 4 个知识来源（课程评分点、规范约束、字段/上游、反馈偏好）。
- 未配置外部 LLM 时，运行记录和助手会明确标注「本地规则引擎」；配置后标注 provider/model。这对应 n8n 对工具、审批、guardrails 的显式建模——不是黑盒「AI 自动完成」。

## 3. 明确没有照搬的部分

| n8n 能力 | 为什么不搬 | 智程的替代 |
| --- | --- | --- |
| 自由拖拽拓扑（Vue Flow、@xyflow） | 13 步流程是课程方法论，不允许用户重连；且会模糊「依赖为什么存在」 | registry 固定依赖 + 只读画布；点节点看上下游热路径 |
| 渠道 / 触发器 / 子 Agent / MCP / 记忆 / 评测 | 与「生成提示词」无关，会把 1 人课程项目做成运维平台 | 保留 13 个强绑定场景 Agent；工具与知识显式但轻量 |
| 草稿 / 发布双态、版本回滚到 n8n 级 | 提示词已有 `prompt_versions` 历史；加发布态会与「生成即用」冲突 | 每个 Agent 保留版本历史；用 `fresh / stale / 待重算` 表达可用状态 |
| SSE 流式、长时后台 run | 单机 SQLite、本地演示；同步 JSON 足够，且便于静态部署与测试 | 同步生成 + `ai_runs` 完整留痕；助手即时响应 |
| Vue / Element Plus / 深色侧栏设计 | 智程是「宣纸 + 墨绿 + 朱砂」的视觉语言，且为原生 ES Modules 零构建 | 保留原生 JS + 自有设计系统；交互密度参考 n8n，皮肤不复刻 |
| 工具级审批路由、企业审计 | 项目无多租户/多人审批场景 | 动作级 HITL（改档案 / 写反馈），动作状态机 + 409 防重复 |

## 4. 从 n8n 到智程的对照速查

| n8n 观察 | 智程 V2 落点 | 代码入口 |
| --- | --- | --- |
| Canvas + NDV 三栏 | 编排画布 + 节点检查器（上下文 / 提示词 / 工具知识） | `web/assets/views/canvas.js`、`app/presenter.py:canvas_view`、`app/registry.py` |
| Run tile / run side pane / logs details | 运行记录 + 步骤时间线 + 工具调用 | `web/assets/views/runs.js`、`app/runtime.py`、`app/presenter.py:runs_view/run_detail_view` |
| Held actions tray & approval card | 待确认动作卡 + 输入框上方托盘 + 409 | `web/assets/assistant.js`、`app/assistant.py`、`assistant_actions` 表 |
| Ask assistant build / builder store / diff modal | 工坊 Agent 抽屉 + 动作草案预览 + 确认后真实变更 | `web/assets/assistant.js`、`app/assistant.py` |
| Tool call trajectory / input-output details | 每步 `tool_calls`、输入摘要、输出提示词摘要 | `app/agent_tools.py`、`app/runtime.py` |
| Agent 配置 + guardrails | Agent 检查器的工具与知识；服务端规则与 HITL 守卫 | `app/agent_tools.py`、`app/assistant.py` |

## 5. 如果继续迭代

- 把运行触发做成异步、SSE 渐进输出，对应 n8n 的长时 run 体验；
- 把 `assistant_actions` 的「改档案」扩展为「改模板/改偏好/批量重算」，形成更完整的 action 目录；
- 在画布上提供「模拟影响」：点击节点临时勾选字段，预览会重算的 Agent 与版本，而不真改档案（类似 n8n 的 dry-run）；
- 把知识来源（评分点/模板）做成可编辑文件，让 Agent 检查器与导出文档同源；
- 保留 `agent_tools.py` 的「工具调用 → 运行步骤」契约，未来接真实 LLM 时无需重写审计层。

---

参考仓库：`D:\Projects\_refs\n8n`（`git rev-parse --short HEAD` = `06cd6372`）。本文件只记录读到的设计与决策；n8n 代码未复制进本项目。
