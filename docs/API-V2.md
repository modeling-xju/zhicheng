# 智程提示词工坊 · API 契约 v2（编排画布 / 运行记录 / 工坊 Agent）

> 本文是 v2 的唯一接口契约；与 `docs/API.md` 冲突处，以本文为准。旧接口全部保留、向后兼容。
> 实现位置：`app/server.py`（路由）、`app/orchestrator.py`（生成/重算/闭环）、`app/presenter.py`（读模型）、`app/runtime.py`（运行记录）、`app/assistant.py`（工坊 Agent）、`app/agent_tools.py`（工具与边）。
> 所有响应 `Content-Type: application/json; charset=utf-8`；错误统一 `{"error": {"code", "message", "details"}}`，HTTP 状态见各节。

## 0. 总则

### 0.1 运行（Run）与触发来源

每次“生成/重算/采纳建议并重算”都会产生一条 **run**（运行记录），包含 steps（工序轨迹）与 tool_calls（工具调用，用于“看得见”的轨迹）。`GET /api/projects/{id}/runs` 与 `GET /api/runs/{run_id}` 返回之。

- `kind`（固定 5 种）：
  - `generate_all` 生成全部
  - `generate_agent` 单节点生成
  - `regenerate` 变更重算（`POST /changes/{cid}/regenerate`）
  - `recalculate` 待办重算（`POST /recalculate`；含“无变更时的待办重算”）
  - `feedback_apply` 采纳建议并重算（`POST /feedback/apply`）
- `trigger`（白名单，按来源标记；未知/缺省归为 `ui`）：
  `ui` 界面操作、`canvas` 编排画布、`pipeline` 流水线、`changes` 变更感知、`feedback` 反馈迭代、`assistant` 工坊 Agent、`seed` 演示数据、`test` 自动化测试、`api` 接口调用。
- 旧接口请求体新增可选 `trigger` 字段（`POST /generate`、`POST /agents/{key}/generate`、`POST /changes/{cid}/regenerate`、`POST /feedback/apply`、`POST /recalculate`）；不传默认 `ui`。服务端对白名单外的值回退为 `ui`（不报错）。
- 旧接口响应新增 `run_id` 字段（`generate_all` / `generate_agent` / `regenerate` / `apply_suggestions`），旧字段不变。
- 运行记录写入失败**不得**影响生成主流程：记录层吞掉自身异常并写 `stderr` 日志，生成仍成功（测试可断言）。

### 0.2 数据与脱敏

- 档案原始值仍只落本地 SQLite；所有接口（含 canvas/runs/assistant）只返回脱敏后的项目字段，不回传 `raw_notes` 原文。
- 助手动作 `propose_patch` 的 `before/after` 使用脱敏后的可读值；`add_feedback` 评论入库前脱敏。
- 助手/运行记录不改变现有“项目元数据 + 提示词版本 + 变更单 + 反馈”语义；`run` 只是旁路账本。
- `project.metadata_version` 语义不变：只有档案字段变化才 +1；仅修改 settings（档位/预算/示例）不产生变更单（`change: null`），但会导致提示词待重算（由 `recalculate` 处理）。

### 0.3 后端模块接口（给并行开发者）

```python
# app/runtime.py
TRIGGERS: dict[str, str]        # key -> label
KINDS: dict[str, str]           # key -> label
DEFAULT_TRIGGER = "ui"
def normalize_trigger(value) -> str
class RunRecorder:
    def __init__(self, store): ...
    def start(self, project_id, *, kind, trigger="ui", change_id=None, at=None) -> str
    def set_change(self, run_id, change_id) -> None
    def add_step(self, run_id, raw, agent_key, *, status, item=None, error=None, skip_reason=None,
                 missing=None, duration_ms=0, at=None) -> None
    def finish(self, run_id, *, status=None, error=None, summary=None) -> None
    def run_public(self, run: dict) -> dict
    def run_detail(self, run: dict) -> dict
```

- `run_public` 字段：`id, project_id, kind, kind_label, trigger, trigger_label, status, status_label, change_id, started_at, finished_at, duration_ms, counts{generated,skipped,failed,total}, summary, error`。
- `status`：`success` 成功 / `partial` 部分完成 / `failed` 失败。规则：有 failed 且无 success → failed；有 failed 或 skipped 且 success>0 → partial；全 success → success；无步骤且 error → failed。
- `step` 字段：`seq, agent_key, agent_id, agent_name, agent_glyph, stage, stage_label, stage_verb, status, status_label, started_at, finished_at, duration_ms, prompt_version, tokens, budget, source, error, skip_reason, summary, tool_calls`。
  - `status`：`success` 已生成 / `skipped` 跳过 / `failed` 失败；`source` 为生成来源 `{engine, provider, model, ...}` 或 `null`；失败/跳过时 `prompt_version/tokens/budget/source` 为 `null`。
  - `tool_calls`：`[{"tool": "...", "label": "...", "summary": "..."}]`（见 0.4）。
  - 成功 step 的 `summary`：`A01 脱敏预检 Agent · v2 · 4,960 tokens · 质检 100`；跳过：`skip_reason`；失败：`error`。
- `run_detail`：`{"run": run_public, "steps": [step, ...]}`；`runs` 列表只返回 `run_public`（不含 steps）。

### 0.4 工具链（Tool Calls，运行时可见轨迹）

每道工序有固定的 `AGENT_TOOLS`（见 `/api/meta` → `agents[*].tools`）；成功运行的 step 按实际执行生成 `tool_calls`：

| 工具 key | 标签 | 成功 step 的 summary 示例 |
| --- | --- | --- |
| `project.read` | 读取项目档案 | `读取 12 个脱敏字段 · 脱敏 3 处` |
| `privacy.scan` | 敏感字段扫描与掩码 | `扫描 12 个字段 · 命中 3 处敏感信息` |
| `masking.safe` | 读取脱敏后的上下文 | `载入脱敏上下文（3 处已掩码）` |
| `evm.compute` | 挣值计算 | `计算 PV/EV/AC/SPI/CPI`（A03）/ `读取挣值基线`（其他） |
| `upstream.read` | 读取上游产物 | `读取 3 份上游产物`；无上游：`无上游依赖` |
| `changes.read` | 读取变更单与影响矩阵 | `读取当前变更 CHG-0002（已闭环）` / `当前无变更单` |
| `feedback.read` | 读取反馈与模板建议 | `读取 5 条反馈 · 5 条建议待应用` |
| `quality.validate` | 质检与预算校验 | `质检 100 分 · 4,960/5,000 tokens` |

- 跳过 step：`tool_calls = [{"tool": "upstream.read", "label": "上游检查", "summary": "<skip_reason>"}]`；失败 step：`tool_calls = []`。
- 实现位置：`app/agent_tools.py` 提供 `AGENT_TOOLS`、`AGENT_KNOWLEDGE`、`assistant_tools_meta()`、`edges()`；`app/runtime.py` 的 `add_step` 接受 `item`/`skip_reason`/`missing` 并生成 tool_calls（调用 agent_tools 的 label 映射与当前档案的计数/变更/反馈摘要；不读提示词正文）。

### 0.5 知识输入（Knowledge）

`/api/meta` 的 `agents[*].knowledge` 与 `/api/projects/{id}` 的 `stages[*].agents[*].knowledge` 为 `[{"key": "...", "label": "..."}]`，说明该工序消费的项目字段/上游产物/基线；与 `produces`（输出）对应。实现：`agent_tools.AGENT_KNOWLEDGE`，presenter 合并进 agent 元数据。

### 0.6 边（Edges）

`/api/meta` → `edges` 与 `GET /api/projects/{id}/canvas` → `edges`：`[{"from": "privacy", "from_id": "A01", "to": "requirements", "to_id": "A02", "kind": "spine"|"extra", "label": "脱敏后的项目上下文与安全红线", "what": "..."}]`。

- 来源：`registry.AGENTS[*].deps`（依赖）与 `handoffs`（主/引用分类），共 52 条 = 12 条主线（`AGENT_ORDER` 相邻工序）+ 40 条引用。`kind=spine` 仅当 `to` 是 `from` 在 `AGENT_ORDER` 中的紧邻后继。
- 不要在前端硬编码边；节点位置按 `stages` 列排布，SVG 坐标按 DOM 实测计算。

### 0.7 错误码

| HTTP | code | 场景 |
| --- | --- | --- |
| 404 | `NOT_FOUND` | 项目/提示词不存在（旧约定保留） |
| 404 | `RUN_NOT_FOUND` | run 不存在 |
| 404 | `SESSION_NOT_FOUND` | 助手会话不存在 |
| 404 | `ACTION_NOT_FOUND` | 助手动作不存在 |
| 409 | `ACTION_DECIDED` | 动作已处理（已应用/已取消/已失败） |
| 409 | `DEPS_MISSING` | 上游未就绪（旧） |
| 409 | `CHANGE_NOT_OPEN` | 变更不可重生成（旧） |
| 422 | `VALIDATION_FAILED` | 请求体不合法（消息为空/过长、decision 非 apply/cancel、候选字段非法等） |
| 500 | `INTERNAL` | 未预期异常（带 request_id 可选） |

---

## 1. 编排画布

### `GET /api/projects/{id}/canvas`

返回画布所需的全部数据（无提示词正文）。404 `NOT_FOUND`。

```json
{
  "project_id": "p_demo_main",
  "code": "ZC-2601",
  "name": "拾光集市",
  "project_type_label": "课程设计",
  "course_profile_label": "软件工程 + 项目管理（双标准）",
  "stacks": {"frontend": "Vue 3", "backend": "Python · FastAPI", "database": "PostgreSQL 16"},
  "settings": {"detail_level": "standard", "token_budget": 5000},
  "generated_at": "2026-12-25T18:00:00+08:00",
  "progress": {"total": 13, "generated": 13, "fresh": 13, "stale": 0, "ready": 0, "locked": 0, "percent": 100},
  "next_action": {"type": "done", "label": "全部就绪", "reason": "...", "agent_key": null, "agents": []},
  "stats": {"total": 13, "generated": 13, "fresh": 13, "stale": 0, "ready": 0, "locked": 0, "versions": 35, "edges": 52, "spine": 12, "extra": 40},
  "changes": {"count": 2, "open": null},
  "stages": [
    {
      "key": "initiation", "no": 1, "verb": "立", "label": "立项与规划", "english": "INITIATE",
      "subtitle": "...", "description": "...",
      "stats": {"total": 3, "generated": 3, "fresh": 3, "stale": 0, "ready": 0, "locked": 0, "percent": 100},
      "agents": [
        {
          "key": "privacy", "id": "A01", "name": "脱敏预检 Agent", "glyph": "脱", "en": "Privacy Preflight",
          "role": "数据合规官与安全前置审查员", "tagline": "先给敏感信息上锁，再让提示词出门",
          "stage": "initiation", "stage_label": "立项与规划", "stage_verb": "立",
          "status": "fresh", "is_next": false,
          "deps": [], "dependents": ["requirements", "security"],
          "missing_deps": [], "stale_reasons": [],
          "prompt": {"version": 2, "tokens": 4960, "budget": 5000, "detail": "standard", "detail_label": "标准档", "source": {"ai": false, "provider": "deterministic", "label": "本地规则引擎"}, "quality": {"status": "pass", "score": 100, "warnings": 0, "failed": 0}},
          "tools": [{"key": "project.read", "label": "读取项目档案"}, {"key": "privacy.scan", "label": "敏感字段扫描与掩码"}, {"key": "quality.validate", "label": "质检与预算校验"}],
          "knowledge": [{"key": "project", "label": "项目档案（脱敏后）"}, {"key": "masking", "label": "敏感字段与掩码"}]
        }
      ]
    }
  ],
  "edges": [
    {"from": "privacy", "from_id": "A01", "to": "requirements", "to_id": "A02", "kind": "spine", "label": "脱敏后的项目上下文与安全红线", "what": "脱敏后的项目上下文、敏感字段清单与数据安全红线"}
  ]
}
```

- `status`：`fresh` 最新 / `stale` 待重算 / `ready` 可生成 / `locked` 待上游（来自 presenter 状态机）。
- `prompt` 无提示词时为 `null`；`is_next` 标出建议下一步。
- `dependents` = 直接下游（`deps` 包含本节点的 agent 列表）；`edges` 已足够画线，`dependents` 供检查器显示。
- `stats.versions` = 该项目全部提示词版本总数（含历史版本）；`stats.spine/extra` 为边计数（服务端计算）。
- 顺序：`stages` 按 `registry.STAGES`，`agents` 按阶段内顺序，`edges` 按 `AGENT_ORDER` 的 from 排序、同 from 按 to 顺序。
- `stacks` 键缺失时返回 `""`；不要抛错。

### `POST /api/projects/{id}/recalculate`

“重算待办”：有未闭环变更时，重算其全部受影响工序并尝试闭环（等价于对该变更的 `regenerate`，请求带 `trigger`）；没有未闭环变更时，只重算当前 `stale` 的工序（如 A13 因新反馈待重算、或设置变化后全部待重算）；没有待办则**不产生任何步骤**，直接返回 `nothing_to_do: true`（仍会记录一条“无事可做”的 run，`counts` 全 0，`status` 由服务端置为 success，`summary` 为“没有待重算的工序”）。

请求：`{"use_ai": null, "trigger": "canvas"}`（均可选）
响应（200）：

```json
{
  "generated": [{"agent_key": "evm", "id": "A03", "name": "挣值分析 Agent", "version": 3, "tokens": 4959, "quality": {"status": "pass", "score": 100}, "source": {...}, "elapsed_ms": 32}],
  "skipped": [], "failed": [],
  "change": {"id": "CHG-0002", "status": "resolved", "remaining": [], "...": "..."},
  "remaining": [],
  "run_id": "run_...",
  "nothing_to_do": false
}
```

- 变更仍 open 但本轮部分失败：返回 200，`change.status="open"`、`remaining` 非空、`failed` 非空；run 状态 `partial`/`failed`。前端可提示“部分工序失败，可重试”。
- 若传入 `use_ai` 且 AI 未启用，回退规则引擎（旧行为）。
- 404 项目不存在；不会因 `DEPS_MISSING` 抛错（内部跳过并计 skipped）。

---

## 2. 运行记录

### `GET /api/projects/{id}/runs`

查询：`limit`（默认 20，1–100）、`kind`（可选，5 种之一；非法值忽略或 422—实现取忽略）、`trigger`（可选过滤；忽略非法）。按 `started_at DESC, rowid DESC` 排序（最新在前）。

```json
{
  "project_id": "p_demo_main",
  "total": 5,
  "items": [
    {
      "id": "run_...", "project_id": "p_demo_main",
      "kind": "regenerate", "kind_label": "变更重算",
      "trigger": "changes", "trigger_label": "变更感知",
      "status": "success", "status_label": "成功",
      "change_id": "CHG-0002",
      "started_at": "2026-12-25T14:46:10+08:00", "finished_at": "2026-12-25T14:46:11+08:00", "duration_ms": 842,
      "counts": {"generated": 13, "skipped": 0, "failed": 0, "total": 13},
      "summary": "重算 13 条；变更 CHG-0002 已闭环。", "error": null
    }
  ]
}
```

- `total` = 满足过滤条件的运行总数；`items` 受 `limit` 限制。
- 旧数据/无步骤的运行可用；`counts.total = generated + skipped + failed`。
- 404 项目不存在。

### `GET /api/runs/{run_id}`

```json
{
  "run": { "...": "同 run_public" },
  "steps": [
    {
      "seq": 1, "agent_key": "privacy", "agent_id": "A01", "agent_name": "脱敏预检 Agent", "agent_glyph": "脱",
      "stage": "initiation", "stage_label": "立项与规划", "stage_verb": "立",
      "status": "success", "status_label": "已生成",
      "started_at": "2026-12-25T14:46:10+08:00", "finished_at": "2026-12-25T14:46:10+08:00", "duration_ms": 28,
      "prompt_version": 2, "tokens": 4960, "budget": 5000,
      "source": {"ai": false, "provider": "deterministic", "label": "本地规则引擎"},
      "error": null, "skip_reason": null,
      "summary": "A01 脱敏预检 Agent · v2 · 4,960 tokens · 质检 100",
      "tool_calls": [
        {"tool": "project.read", "label": "读取项目档案", "summary": "读取 12 个脱敏字段 · 脱敏 3 处"},
        {"tool": "privacy.scan", "label": "敏感字段扫描与掩码", "summary": "扫描 12 个字段 · 命中 3 处敏感信息"},
        {"tool": "quality.validate", "label": "质检与预算校验", "summary": "质检 100 分 · 4,960/5,000 tokens"}
      ]
    }
  ]
}
```

- 404 `RUN_NOT_FOUND`；`steps` 按 `seq ASC`。

---

## 3. 工坊 Agent（Assistant）

全局对话助手：读项目事实、做假设推演、把“改档案/生成/采纳/反馈”变成**待确认动作**（中风险先确认），只读与重算类工具低风险自动执行。会话按项目隔离（每项目至多一个活跃会话；`DELETE` 后新会话）。

### 3.1 工具（10 个，`/api/meta` → `assistant.tools`）

| key | 标签 | 风险 | 说明 |
| --- | --- | --- | --- |
| `get_project_progress` | 读取项目进度 | low | 已落笔/待重算/待上游、下一步、最近运行 |
| `find_stale_or_blocked` | 查找待重算与受阻工序 | low | stale/ready/locked 列表与原因 |
| `get_evm_brief` | 读取挣值体检结论 | low | SPI/CPI/SV/CV/VAC 与健康结论；数据缺失时说明 |
| `explain_readiness` | 判断某道工序能否生成 | low | 指定 agent：依赖、阻塞、是否可生成、为何待重算 |
| `list_templates` | 查看项目模板与档位 | low | 两个模板、三档预算、当前档位 |
| `run_generation` | 重算待办或全量重算 | low | `mode`: `recalculate`（待办/闭环）或 `all`（全部重算）；自动执行 |
| `propose_patch` | 生成档案修改草案 | medium | 解析字段改动/偏好改动 → **pending 动作**（不落库） |
| `propose_generate_agent` | 生成单工序重算草案 | medium | 指定 agent → **pending 动作** |
| `propose_apply_suggestions` | 生成模板建议采纳草案 | medium | 当前建议 → **pending 动作** |
| `propose_feedback` | 代拟一条使用反馈 | medium | agent/评分/结果/标签/评论 → **pending 动作** |

- 动作工具（`propose_*`）**绝不**直接改库；必须经 `POST /assistant/actions/{id}/confirm` 且 `decision="apply"` 才执行。`run_generation` 低风险自动执行并在回复里报 `run_id`。
- 助手回复必须引用**当前项目真实数字**（状态计数、SPI/CPI、影响工序、版本等）；不得编造未发生的结果。
- 每轮消息 `meta.tools` 记录实际调用的工具：`[{"key","label","summary","auto": true|false, "ok": true}]`；`meta.action_ids` 指向本轮新增动作；`quick_replies` 可给 2–4 个建议追问。

### 3.2 会话与消息

`GET /api/assistant/session?project_id=p_demo_main`

```json
{
  "session": {
    "id": "as_...", "project_id": "p_demo_main", "created_at": "...", "updated_at": "...",
    "pending_count": 1,
    "messages": [
      {"id": "msg_...", "session_id": "as_...", "role": "user", "content": "如果预算改成 6800 会怎样？", "created_at": "...", "quick_replies": [], "meta": {}},
      {
        "id": "msg_...", "session_id": "as_...", "role": "assistant", "content": "把预算从 ¥6,400 提到 ¥6,800 会……", "created_at": "...",
        "quick_replies": ["把预算改成 6800", "重算受影响提示词"],
        "meta": {
          "engine": "deterministic", "model": null, "fallback": false,
          "tools": [{"key": "get_evm_brief", "label": "读取挣值体检结论", "summary": "SPI 0.825 / CPI 0.859 · 预警", "auto": true, "ok": true}],
          "action_ids": []
        }
      }
    ],
    "actions": [
      {
        "id": "act_...", "session_id": "as_...", "project_id": "p_demo_main", "message_id": "msg_...",
        "tool": "propose_patch", "title": "调整项目预算：¥6,400 → ¥6,800", "summary": "保存后将生成变更单，受影响工序标记为待重算。",
        "risk": "medium", "state": "pending", "decision": null,
        "payload": {"patch": {"budget": 6800}, "settings_patch": {}, "note": "...", "preview": [{"field": "budget", "label": "项目预算", "before": "¥6,400", "after": "¥6,800", "scope": "project"}], "impacted": ["evm", "diagrams", "..."], "impacted_labels": ["A03 挣值分析 Agent", "..."]},
        "result": null, "error": null, "run_id": null,
        "created_at": "...", "decided_at": null
      }
    ]
  }
}
```

- 无会话时返回 `{"session": null}`（200）。`project_id` 缺失/项目不存在：422 `VALIDATION_FAILED` / 404 `NOT_FOUND`。
- 消息 `role`: `user` | `assistant`；`quick_replies` 仅 assistant 可能有；`meta` 结构如上（user 为 `{}`）。
- `actions` 按创建顺序（旧→新）；消息 `meta.action_ids` 引用对应动作；`pending_count` = 当前 `state=="pending"` 数量。
- `DELETE /api/assistant/session?project_id=...`：删除会话，所有 pending 动作置为 `cancelled` 后一并删除；返回 `{"ok": true, "deleted": true|false}`（无会话也 200）。404 仅当项目不存在。

### 3.3 发送消息

`POST /api/assistant/messages`

请求：`{"project_id": "p_demo_main", "session_id": "as_..."|null, "content": "把预算改成 6800"}`
- `content` 必填，去首尾空白后 1–500 字；超限 422。
- `session_id` 可省略/null：复用该项目现有会话；没有则新建。若给了不属于该项目的 session → 404 `SESSION_NOT_FOUND`。
- 服务端在同一事务/顺序内：追加 user 消息 → 执行工具 → 追加 assistant 消息（含 pending 动作）→ 更新 session.updated_at。

响应（200）：

```json
{
  "session": {"id": "as_...", "project_id": "p_demo_main", "pending_count": 1, "messages": ["全部消息"], "actions": ["全部动作"], "created_at": "...", "updated_at": "..."},
  "user_message": {"...": "同上消息结构"},
  "assistant_message": {"...": "同上消息结构；meta.action_ids 指向本轮新增动作"},
  "actions": ["全部动作（同 session.actions）"]
}
```

- 若服务端异常：返回标准错误；**不要**留下半截消息（先完成工具计算，再追加消息；或失败时回滚）。`assistant_message` 必须存在（工具异常时也应给出可读失败说明，除非是请求校验错误）。
- 动作工具创建的 pending 动作不执行任何写操作；`run_generation` 会创建 run 并在 assistant_message 的 `meta.tools` 中给出 summary，`meta` 可加 `run_id`（可选；建议加 `"run_id": "run_..."` 便于前端提示“查看运行记录”）。

#### 3.3.1 意图与确定性解析（`engine = "deterministic"` 时）

> 本地规则引擎（无 LLM Key）必须支持以下全部意图；无法识别时给“能力说明 + 示例”，不可发呆或报错。金额/预算为整数元；周数为整数；百分比 0–100。字段可读名见 `/api/meta` → `project_fields`（若有；否则用 `field_labels`）。解析要容忍中文标点、全角数字、空格、`¥`/`元` 后缀。

| 意图 | 触发示例 | 行为 |
| --- | --- | --- |
| 进度/下一步 | “现在最该做什么？”“进度怎么样”“还差什么” | `get_project_progress`；回答列出已落笔/待重算/待上游、`next_action`、最近运行；若全部就绪则明确“全部最新，可体检/反馈/导出”。 |
| 待重算/受阻 | “哪些待重算？”“为什么卡住了？” | `find_stale_or_blocked`；列 stale 与 locked（含缺失上游）列表；无则说明无待办。 |
| EVM | “挣值怎么样？”“SPI/CPI 是多少？”“为什么会预警？” | `get_evm_brief`；引用真实 SPI/CPI/SV/CV/EAC/VAC 与健康结论；数据不足时说明缺什么，不编数。 |
| 就绪判断 | “A07 为什么还不能生成？”“后端能生成了吗” | `explain_readiness`；给出依赖、是否就绪、阻塞原因、当前状态。 |
| 模板/档位 | “有什么模板？”“三档预算多少？” | `list_templates`；列模板、档位、当前设置。 |
| 假设推演 | “如果预算改成 6800 会怎样？”“假如完成度调到 70%？” | **不建动作、不落库**；引用 `get_evm_brief` 前后对比 + 影响工序 + 待重算数量；`quick_replies` 给“把预算改成 6800”“重算受影响提示词”。 |
| 改档案 | “把预算改成 6800”“预算调整为 6800 元”“把范围加上评价信用”“把完成度改成 60%” | `propose_patch` 创建 pending 动作；预览 before→after、受影响工序（A 编号+名称）、不改库；回复明确“待确认，未保存”。 |
| 改偏好 | “默认档位改成精简”“篇幅预算改成 4200 tokens” | `propose_patch`（`settings_patch`：`detail_level` / `token_budget`）pending 动作；预览字段 scope=`settings`；说明“不改档案、不建变更单，但全部工序将待重算”。 |
| 单工序生成 | “把 A07 重新生成”“重新生成后端提示词”“生成版本管理 Agent” | `propose_generate_agent` pending（若依赖缺失 → 拒绝并说明缺哪些上游；若已最新 → 允许，注明“旧版归档”）；预览当前版本→新版本；不落库。 |
| 采纳建议 | “采纳模板建议”“把 5 条建议都应用” | `propose_apply_suggestions` pending；列出将应用的 5 条标题与偏好变更；若当前无建议 → 说明“暂无建议可采纳”。 |
| 记录反馈 | “记录反馈：A07 很好用，5 分，有效”“反馈 A04 太长，给 2 分” | `propose_feedback` pending；解析 agent（A0x/名称/别名）、评分 1–5、结果（有效/部分可用/效果不佳）、标签（按 `/api/meta` 的 `feedback_tags` 关键词）、评论（余下文本，≤240 字，脱敏）；信息不足时说明缺什么（需 agent + 1–5 分）。 |
| 重算待办 | “重算受影响提示词”“把待办重算一下”“刷新待办” | `run_generation` mode=`recalculate`，自动执行；回复 run 结果（生成/跳过/失败、变更是否闭环、无待办则说明）。 |
| 全部重算 | “全部重新生成”“全量重算”“把所有提示词刷新一遍” | `run_generation` mode=`all`，自动执行；回复结果。 |
| 帮助/问候 | “你好”“你能做什么？”“怎么用？” | 能力说明 + 4 个示例 + 工具/风险提示；不调用工具。 |

**字段解析规则（确定性，至少支持）**：
- `budget`：含“预算”+ 数字；`actual_cost`：含“实际成本/已花成本/成本”（且非“预算”句）；`planned_weeks`：“计划工期/总工期/计划周数 + N 周”；`elapsed_weeks`：“已用/已过/到第 + N 周”；`percent_complete`：“完成度/完成率/进度 + N%”；`name`：“项目名称/项目名/名字 + 改为/改成/换成 + 文本”；`description`：“项目背景/背景/目标 + 改为/改成/调整为/换成 + 文本”或“把项目背景改成…”；`target_users`/`scope`/`entities`：支持“加上/新增/增加/补充 + 项（、，, 分隔）”与“去掉/移除/删除 + 项”；`frontend_stack`/`backend_stack`/`database`：“前端/后端/数据库 + 改为/换成/改成 + 文本”。
- 金额支持 `¥`/`元`/`块钱`；`6800`、`6,800`、`６８００` 归一为整数；不接受负数/非数字；字段未知或值非法 → 回复“暂不支持/值不合法”，不建动作。
- 修改无变化（与当前值相同）→ 回复“当前已是该值，无需修改”，不建动作。
- `settings_patch`：`detail_level`（精简/标准/详细 → concise/standard/detailed）；`token_budget`（需含“token/篇幅/预算 tokens/字数预算”且数字在 1800–7200，否则提示范围）。
- 业务规则：`update_project` 负责校验与变更单；助手不绕过。`propose_patch` 预览应使用 `services.validate_data` + `services.build_impact`，保证与实际保存一致；动作 `apply` 时重新调用 orchestrator（若期间档案被改，以真实校验/结果为准，失败则动作 failed 并解释）。

#### 3.3.2 LLM 模式（`ZC_LLM_API_KEY` 存在时启用；可选/实验）

- 人设：工坊 Agent（克制、具体、有数字）；只能通过工具读写；只读/重算可自动，`propose_*` 必须先确认；禁止编造数据；回答用中文、短段落/列表。
- 循环：系统提示（角色 + 当前项目摘要 + 工具 JSON schema + 风险规则）→ 最多 4 轮；模型返回 tool_calls 则执行并回填；否则输出最终文本。工具执行结果以 JSON 回填；`propose_*` 创建 pending 动作并在消息 `meta.action_ids` 中返回。
- 失败/超时/无 Key：尝试确定性解析（若命中）或返回友好降级说明；`meta.engine` 标记实际使用引擎，`meta.fallback=true` 可标。
- 测试：不依赖真实 LLM；Mock 可选；无 Key 下全部走确定性。文档需说明环境变量与“LLM 仅做润色/调度，事实来自工具”。

### 3.4 确认动作

`POST /api/assistant/actions/{action_id}/confirm`

请求：`{"decision": "apply" | "cancel", "project_id": "p_demo_main"}`（`project_id` 可选；若给出且与动作项目不符 → 404 `ACTION_NOT_FOUND`）
- `decision` 非法 → 422 `VALIDATION_FAILED`；动作不存在 → 404 `ACTION_NOT_FOUND`；已非 pending（done/cancelled/failed）→ 409 `ACTION_DECIDED`（`details.action` 返回当前动作，前端据此同步）。
- 并发：同一动作只允许一次生效；重复/并发确认仅第一个成功，其余 409。
- `cancel`：动作 `state="cancelled"`、`decision="cancel"`、`decided_at`、`result={"message":"已取消，未改动档案。"}`；追加一条 assistant 消息（如“已取消，不会改动档案。需要的话我可以重新起草。”）；不改项目；返回 200。
- `apply`：按 `tool` 执行：

| tool | 执行（复用现有 orchestrator） | 成功 result 要点 | assistant 消息示例 |
| --- | --- | --- | --- |
| `propose_patch` | `update_project(project_id, {"data": patch(若有), "settings": settings_patch(若有), "change_note": note})` | `change` 事件（无字段变更时 null）、`changed_fields`、`settings_changed`、`impacted`、`message`；`run_id=null` | “已保存：预算 ¥6,400 → ¥6,800，生成变更单 CHG-0003。受影响 11 道工序已标记待重算。要我重算受影响提示词吗？”（settings-only：“已更新生成偏好；全部 13 道工序待重算，未生成变更单。”） |
| `propose_generate_agent` | `generate_agent(project_id, agent_key, {"use_ai": ..., "trigger": "assistant"})`；若期间状态变化导致 409 DEPS_MISSING 等 → 动作 failed | `prompt`（简述 version/tokens/quality）、`generation`、`change`（若受影响且有变更）、`run_id`、`message` | “已重新生成 A07 后端开发 Agent v4 · 4,6xx tokens · 质检 100。旧版 v3 已归档。” |
| `propose_apply_suggestions` | `apply_suggestions(project_id, {"suggestion_ids": ids, "regenerate": true, "trigger": "assistant"})` | `applied`（id/title）、`settings`、`generated/skipped/failed`、`change`、`summary`、`run_id`、`message` | “已采纳 5 条建议并重算 13 道工序（1 条建议应用后已自动消失/…）。” |
| `propose_feedback` | `add_feedback(project_id, {...})` | `item`、`summary`、`a13_stale`、`message` | “已记录 A07 的反馈（5 分，有效）。A13 已标记待重算，可让我重算。” |

- 成功：动作 `state="done"`、`decision="apply"`、`result`、`run_id`（若有）、`decided_at`；更新会话 `updated_at`；追加 assistant 消息（`meta.tools` 记录执行的工具与摘要；如产生 run，`meta.run_id` 可选）。
- 执行失败（校验/生成/内部错误）：**HTTP 200**，动作 `state="failed"`、`error="可读原因"`、`result={"message": "..."}`、`decided_at`；追加 assistant 消息说明失败与下一步（如“改动没有应用：预算必须是 1000–100000 的整数。请告诉我新的数值。”）；不抛 500。`change`/`run_id` 等按实际成功部分返回（失败时通常 null）。若部分成功（如生成成功但闭环失败）需如实记录：`state="failed"` 或 `done`？——以“是否达成用户确认的目标”为准：单工序生成成功但闭环失败时动作可 `done` 且 result 说明“已生成，但变更仍未闭环”，`error` 为空；或标记 failed 并保留已生成结果；实现取**结果如实 + 可读说明**，并在 `details`/`result` 中标明。
- 响应（200，成功/失败均同形）：

```json
{
  "action": {"...": "action_public（state=done|cancelled|failed）"},
  "session": {"...": "session_public（含新消息/动作）"},
  "assistant_message": {"...": "追加的 assistant 消息"},
  "actions": ["全部动作"],
  "run_id": "run_..." | null,
  "change": {"...": "event_public"} | null,
  "run": {"...": "run_public"} | null
}
```

- 追加消息的 `meta.action_ids` 为 `[]`（动作结果已在卡片上）；`quick_replies` 视结果给（如 patch 后：`["重算受影响提示词", "查看变更"]`；注意前端点击会作为消息发送，服务端需能识别“查看变更”等只读意图 → 可返回链接说明/quick_reply 建议用 `"重算受影响提示词"`、`"现在最该做什么？"` 等可解析语句；避免无法识别的纯 UI 指令）。
- 409 `ACTION_DECIDED` 的 `details.action` 供前端同步状态。

### 3.5 动作 payload / preview 约定

- `propose_patch`：
  ```json
  {"patch": {"budget": 6800}, "settings_patch": {}, "note": "将项目预算调整为 ¥6,800",
   "preview": [{"field": "budget", "label": "项目预算", "before": "¥6,400", "after": "¥6,800", "scope": "project"}],
   "impacted": ["evm", "diagrams", "database", "frontend", "backend", "version", "logging", "security", "docs", "change", "feedback"],
   "impacted_labels": ["A03 挣值分析 Agent", "A04 图纸生成 Agent", "..."],
   "settings_before": {"detail_level": "standard", "token_budget": 5000},
   "settings_after": {"detail_level": "standard", "token_budget": 5000},
   "note_after_change": "保存后生成新变更单；非复盘项重算后，A12/A13 在闭环时一并重算。"}
  ```
  - `impacted` 为受影响（待重算）的 agent key 列表；`impacted_labels` 与之同序（`A03 挣值分析 Agent` 形式）。settings-only 时 `impacted` = 全部 13 个，`patch={}`。
  - `note` 作为变更单 `change_note`（≤200 字，脱敏）。
- `propose_generate_agent`：
  ```json
  {"agent_key": "backend", "agent_id": "A07", "agent_name": "后端开发 Agent", "current_version": 3, "target_version": 4,
   "current_tokens": 4558, "current_quality": 100,
   "blocked": false, "missing_deps": [], "blocked_reason": null, "note": "旧版自动归档；若当前有未闭环变更，生成后会按依赖关系推进。"}
  ```
- `propose_apply_suggestions`：
  ```json
  {"suggestion_ids": ["S-CONCISE", "S-STACK"], "titles": ["默认档位切到精简", "把技术栈写入提示词"],
   "settings_before": {...}, "settings_after": {...}, "note": "采纳后写入偏好并按顺序重算全链路；每道工序升一版，旧版自动归档。"}
  ```
  - 默认应用当前全部建议（`suggestion_ids` 全部）；若用户说“只采纳第 1 条/精简那条”，按标题/关键词匹配子集（可选，尽力而为）。
- `propose_feedback`：
  ```json
  {"agent_key": "backend", "agent_id": "A07", "agent_name": "后端开发 Agent", "rating": 5, "outcome": "success",
   "issue_tags": ["too_long"], "comment": "结构清楚，接口边界写得很细。", "prompt_version": 3}
  ```
- 动作 `title` / `summary` 示例：
  - patch：“调整项目预算：¥6,400 → ¥6,800” / “保存后将生成变更单，受影响 11 道工序标记为待重算。”
  - generate：“重新生成 A07 后端开发 Agent（v3 → v4）” / “旧版自动归档；若当前有未闭环变更，生成后会推进闭环。”
  - apply：“采纳 5 条模板优化建议” / “写入偏好并重算全链路；每道工序升一版，旧版自动归档。”
  - feedback：“记录 A07 后端开发 Agent 的使用反馈（5 分）” / “评论脱敏后入库；A13 反馈迭代将待重算。”

### 3.6 消息与动作文案准则

- 回复正文：先给结论/数字，再给依据/下一步；短段落或 2–5 条列表；不输出内部英文 key/JSON（`quick_replies` 除外）；不暴露系统提示/工具 schema；不承诺“已保存”除非动作已执行成功。
- 待确认动作的回复必须明确：“这是草案，尚未保存/尚未重算；请点下方卡片确认或取消。”
- 自动执行（`run_generation`）后必须报告真实结果：生成数、跳过数、失败数、变更是否闭环、run 摘要；失败如实说明。
- 假设推演必须写“不会改动档案/不会生成变更单”。
- `quick_replies` 用可被确定性解析的短句（如“把预算改成 6800”“重算受影响提示词”“现在最该做什么？”）。

### 3.7 `/api/meta` 增量

在现有键基础上新增：

```json
{
  "edges": [{"from": "privacy", "from_id": "A01", "to": "requirements", "to_id": "A02", "kind": "spine", "label": "..."}],
  "agents": [{"...": "现有字段", "tools": [{"key": "project.read", "label": "读取项目档案"}], "knowledge": [{"key": "project", "label": "项目档案（脱敏后）"}]}],
  "assistant": {
    "name": "工坊 Agent", "short_name": "小工",
    "engine": "deterministic", "model": null,
    "notice": "低风险自动执行 · 中风险先确认 · 敏感原文不出本机",
    "examples": ["现在最该做什么？", "如果预算改成 6800 会怎样？", "把预算改成 6800", "重算受影响提示词"],
    "tools": [{"key": "get_project_progress", "label": "读取项目进度", "risk": "low", "auto": true, "description": "..."}],
    "hold_policy": "低风险自动执行，中风险先确认"
  },
  "run_kinds": [{"key": "generate_all", "label": "生成全部"}],
  "run_triggers": [{"key": "ui", "label": "界面操作"}],
  "run_statuses": [{"key": "success", "label": "成功"}, {"key": "partial", "label": "部分完成"}, {"key": "failed", "label": "失败"}],
  "canvas": {"spine_count": 12, "extra_count": 40, "edge_count": 52, "nav": ["overview", "canvas", "pipeline", "diagrams", "evm", "changes", "feedback", "runs", "profile"]},
  "tool_defs": [{"key": "project.read", "label": "读取项目档案"}]
}
```

- 现有键（`agents/stages/field_impact/project_templates/...`）保持兼容；`agents` 保留所有旧字段，只新增 `tools`/`knowledge`。
- `assistant.engine` 根据 `ai.enabled()` 返回 `"llm"`/`"deterministic"`；`model` 为模型名或 null。
- `/api/health` 保持旧字段；可选加 `"assistant": {"engine": ...}` 不破坏现有。

### 3.8 `/api/projects/{id}` 增量（流水线检查器）

- `stages[*].agents[*]` 增加 `tools`、`knowledge`（同上）；现有字段不动。
- 不改现有 `data/stages/progress/evm/changes/feedback/next_action/generated_at` 结构。

### 3.9 前端约定（详见 UI-BRIEF-V2）

- 动作卡片确认/取消后，用响应里的 `session`/`action`/`assistant_message` 更新抽屉；409 时读 `details.action` 并重载会话；404 会话时重建。
- 运行记录展开时调 `GET /api/runs/{run_id}`；生成/重算响应里的 `run_id` 可用于“查看运行记录”提示。
- 画布/运行/助手都使用 `trigger`：画布 `canvas`、流水线 `pipeline`、变更 `changes`、反馈 `feedback`、助手由后端置 `assistant`；运行记录页重算用 `ui`。

---

## 4. 兼容性检查清单（后端自测）

1. 旧 101 测试 + 5 条 HTTP 测试全绿（旧响应只增 `run_id`；旧错误码不变；`/api/projects/{id}` 只增字段）。
2. 种子后：`runs` ≥ 3 条（初始生成全部 + CHG-0001 变更重算 + CHG-0002 变更重算 + 可选 A13 待办重算），展开含 13 步、每步 ≥ 2 个 tool_calls；`canvas.stats.edges=52`、`spine=12`、`extra=40`。
3. `recalculate` 在种子项目上：无待办 → `nothing_to_do=true`、无步骤、run summary“没有待重算的工序”；新反馈后 → A13 重算；新变更后 → 全受影响重算并闭环。
4. 助手：假设推演不建动作/不改库；改档案 pending → 确认后产生变更单 + 待重算；取消无副作用；重复确认 409；重算自动 → 变更闭环 + run；会话持久化；新对话清空并取消 pending；`project_id` 隔离；空/超长消息 422。
5. 安全：所有响应/工具摘要/动作标题不出现 `raw_notes` 原文或未脱敏 PII；`propose_patch`/`add_feedback` 评论脱敏。
6. 并发/异常：动作只生效一次；生成失败时 run 标 failed/partial 且不吞项目错误；运行记录层异常不影响生成。
