# 智程提示词工坊 · HTTP API 契约（v1）

- Base URL：`http://127.0.0.1:8787/api`（同源，无 CORS 需求）。
- 请求/响应均为 UTF-8 JSON；导出接口返回 ZIP。
- 成功：HTTP 200/201，响应体为资源 JSON（**不套 `{data: ...}`**）；错误：HTTP 4xx/5xx，响应体统一为：
  ```json
  {"error": {"code": "VALIDATION_ERROR", "message": "可展示给用户的中文说明", "details": [{"field": "name", "message": "项目名称不能为空"}]}}
  ```
- 错误码：`VALIDATION_ERROR`(400)、`BAD_JSON`(400)、`NOT_FOUND`(404)、`PROMPT_NOT_GENERATED`(404)、`DEPS_MISSING`(409)、`CHANGE_NOT_OPEN`(409)、`AGENT_UNKNOWN`(404)、`CONFLICT`(409)、`INTERNAL`(500)。
- 日期时间：ISO 8601 带时区，如 `2026-12-25T04:10:00+08:00`。
- **原始敏感数据**：只保存在本机 SQLite；任何 API 响应、提示词、图纸、导出包都只出现已脱敏数据（`masking.mask_project`）。`project.data` 永远是脱敏后的字段。
- AI 增强：默认本地规则引擎；当服务端环境变量配置了 `ZC_LLM_API_KEY`（或 `DEEPSEEK_API_KEY`）时启用 DeepSeek 润色。`use_ai` 可按请求关闭。AI 失败自动回退规则引擎，不阻塞生成。

## 0. 元数据 / 健康 / 演示数据

### GET `/api/meta`
```json
{
  "app": {"name":"智程提示词工坊","english":"ZHICHENG PROMPT WORKSHOP","tagline":"...","subtitle":"...","version":"1.0.0","port":8787},
  "stages": [ {key,no,verb,label,english,subtitle,description,agents:[agentKey...]} ],
  "agents": [ {key,id,stage,name,glyph,en,role,tagline,mission,prompt_focus,standards,handoff?,produces:[{id,label,desc}],rubric:[...],gates:[...],deps:[...],feeds:[...],inputs,outputs,stage_no,stage_label,stage_verb,fields_count} ],
  "execution_order": ["privacy", ..., "feedback"],
  "rubric": {"se":[{code,title,short,align}], "pm":[...], "gates":[...]},
  "options": {"project_types":[...], "course_profiles":[...], "frontend_stacks":[...], "backend_stacks":[...], "databases":[...], "diagram_tools":[...], "deployments":[...], "sensitivity_levels":[...], "detail_levels":[{value,label,budget,desc}], "outcomes":[...], "issue_tags":[...]},
  "detail_budgets": {"concise":2400,"standard":3800,"detailed":5600},
  "token_budget_range": [1800, 6400],
  "field_labels": {...},
  "project_templates": [{id,name,tagline,data:{...}}],
  "feedback_tag_map": {"too_long":"太长 / 抓不住重点", ...},
  "feedback_outcome_map": {"success":"有效，可直接使用", ...},
  "handoffs": [{from,to,what}],
  "ai": {"enabled": false, "provider": "deterministic", "model": null, "mode_label": "本地规则引擎", "note": "设置 ZC_LLM_API_KEY 后可启用 DeepSeek 润色；失败会自动回退规则引擎。"},
  "defaults": {"settings": {"detail_level":"standard","token_budget":3800,"include_examples":true,"extra_checks":[]}},
  "field_impact": {"scope": {"label":"核心范围 / 模块","agents":["privacy","requirements",...]}, ...},
  "demo_reset_available": true
}
```
- 代理信息取 `app.registry`；`agents` 顺序即执行顺序。`agents[].stage` 为阶段 key（同时有 `stage_no/stage_label/stage_verb`）。
- `field_impact`：每个项目字段 → 直接读取它的 Agent key 列表（用于表单提示“会影响哪些提示词”）。

### GET `/api/health`
```json
{"ok": true, "app": "智程提示词工坊", "version": "1.0.0", "db": "ok", "projects": 2, "ai": {"enabled": false, "provider": "deterministic", "model": null}, "time": "..."}
```

### POST `/api/demo/reset`
请求体 `{}`。清空并重建演示数据（主项目 13 Agent 全链路 + 2 个已闭环变更 + 5 条反馈；次项目完成前两阶段）。返回 `{"ok": true, "projects": [summary...]}`（同列表接口的 summary 结构）。**危险操作**，前端必须二次确认。

## 1. 项目

### 项目摘要 summary（列表/重置返回）
```json
{
  "id": "p_xxx", "code": "ZC-2601", "name": "拾光集市 · 校园二手交易平台",
  "project_type": "course", "project_type_label": "课程设计",
  "course_profile": "dual", "course_profile_label": "软件工程 + 项目管理（双标准）",
  "progress": {"generated": 13, "total": 13, "stale": 0, "fresh": 13, "percent": 100},
  "stage": {"no": 5, "key": "retro", "label": "复盘迭代", "verb": "炼"},
  "open_changes": 0, "latest_change": {"id":"CHG-0002","status":"resolved","created_at":"...","summary":"新增评价信用模块（范围/实体/描述）"} ,
  "evm": {"spi": 0.825, "cpi": 0.859, "health": "risk", "health_label": "风险", "status_label": "进度滞后 · 成本超支", "eac": 7454.55, "vac": -1054.55},
  "feedback": {"count": 5, "avg_rating": 3.0},
  "masking": {"count": 0, "has_sensitive": false},
  "created_at": "...", "updated_at": "..."
}
```
- 列表按 `updated_at` 倒序；`progress.percent = round(generated/total*100)`；`stale` 为已生成但需重生成的条数。

### GET `/api/projects`
返回 `{"projects": [summary, ...]}`。无项目时 `[]`。

### POST `/api/projects`
请求体：`{"data": {字段...}, "settings": {可选}}`。
- 必填：`name, project_type, course_profile, description, target_users, scope, entities, frontend_stack, backend_stack, database, diagram_tool, deployment, team_size, planned_weeks, elapsed_weeks, percent_complete, budget, actual_cost, compliance, sensitivity_level`；可选：`raw_notes, extra_requirements`。
- 枚举值必须属于 registry 选项；数字范围：`team_size 1–50`、`planned_weeks 1–104`、`elapsed_weeks 0–planned_weeks`、`percent_complete 0–100`、`budget/actual_cost 0–100000000`。
- 文本上限：name 60、target_users 300、scope 500、entities 300、compliance 500、description 3000、raw_notes 2000、extra_requirements 800、其余 300 字；超限返回 400。
- 自动分配 `code`（如 `ZC-2603`，年份+序号由服务端生成）、`metadata_version=1`、`settings` 按 registry 默认值补全并校验。
- 返回 **201** `{"project": <project detail>}`。

### GET `/api/projects/{id}`
返回项目聚合详情（前端主要数据源）：
```json
{
  "project": {
    "id": "p_xxx", "code": "ZC-2601",
    "data": { "name": "...", "project_type": "course", "...": "全部字段均为脱敏后的值", "raw_notes": "已脱敏补充信息" },
    "settings": {"detail_level":"standard","token_budget":3800,"include_examples":true,"extra_checks":[]},
    "metadata_version": 3,
    "masking": {"count": 0, "types": {}, "fields": [{"field":"raw_notes","label":"补充信息（自动脱敏）","count":1,"types":{"手机号":1},"previews":["138****8000"]}], "has_sensitive": false},
    "created_at": "...", "updated_at": "..."
  },
  "stages": [
    {
      "key": "initiation", "no": 1, "verb": "立", "label": "立项与规划", "english": "INITIATE", "subtitle": "...", "description": "...",
      "stats": {"total": 3, "generated": 3, "fresh": 3, "stale": 0, "ready": 0, "locked": 0, "percent": 100},
      "agents": [ <agent detail> ]
    }
  ],
  "progress": {"generated": 13, "total": 13, "stale": 0, "fresh": 13, "ready": 0, "locked": 0, "percent": 100, "stage_progress": [{"key":"initiation","generated":3,"total":3,"percent":100,"status":"done"}]},
  "evm": { <app.engine.evm.compute_evm 完整结果> },
  "changes": {"count": 2, "latest": <change event|null>, "open": <change event|null>},
  "feedback": { <feedback summary，含 suggestions> },
  "ai": {"enabled": false, "provider": "deterministic", "model": null, "mode_label": "本地规则引擎"},
  "next_action": {"type": "done", "label": "导出项目包", "message": "...", "agent_key": null, "change_id": null},
  "generated_at": "..."
}
```
`agent detail`：
```json
{
  "key": "requirements", "id": "A02", "name": "需求立项 Agent", "glyph": "需", "en": "Requirements",
  "role": "...", "tagline": "...", "mission": "...", "prompt_focus": "...",
  "produces": [{"id":"REQ","label":"需求清单","desc":"..."}], "rubric": ["SE-REQ","PM-SCOPE",...], "gates": ["TRACE"],
  "deps": ["privacy"], "feeds": ["evm","diagrams",...], "inputs": [{"from":"privacy","agent_id":"A01","agent_name":"...","what":"..."}], "outputs": [...],
  "ready": true, "missing_deps": [], "is_next": false,
  "status": "fresh",           // fresh | stale | ready | locked
  "stale_reasons": [],
  "prompt": {                  // 未生成时为 null
    "version": 3, "detail": "standard", "detail_label": "标准", "tokens": 3400, "budget": 3800,
    "quality": {"status":"pass","score":100,"warnings":0,"failed":0},
    "stale": false, "generated_at": "...", "metadata_version": 3,
    "source": {"provider":"deterministic","model":null,"ai":false,"requested_ai":false,"fallback_reason":null},
    "context_hash": "…", "fingerprint": "ZC-2601 / A02 / abcd1234", "change_id": null,
    "is_current": true
  }
}
```
- `status` 计算：已有提示词 → `stale`（存在过期原因）或 `fresh`；无提示词 → 依赖已生成则 `ready`，否则 `locked`。
- `is_next`：按执行顺序第一个 `stale` 或 `ready` 的 Agent（若存在 open 变更则为空/不强调）。
- `next_action`：优先级 open 变更 → 可生成的 ready Agent → 可重生成的 stale Agent → done。

### PATCH `/api/projects/{id}`
请求体：`{"data": {只传要改的字段...}, "settings": {可选}, "change_note": "可选说明"}`。
- `data` 与现有**原始值**比较；有字段变化则：`metadata_version+1`；旧的 open 变更标记 `superseded`；新建变更事件（见 §3）并返回；不会自动重生成提示词。修订后的提示词上下文与指纹会变化，旧提示词变为 `stale`，直到重生成。
- 仅 `settings` 变化：不产生变更单，但偏好变化会进入上下文指纹，使提示词变为 `stale`。
- `change_note` 会脱敏后存入变更事件（≤200 字）。
- 返回：`{"project": <detail>, "change": <event|null>, "changed_fields": [{"field","label"}], "settings_changed": bool}`。
- 校验同 POST；不存在的字段忽略；不得修改 `id/code/metadata_version` 等系统字段。

### DELETE `/api/projects/{id}`
删除项目及其提示词/版本/变更/反馈。返回 `{"ok": true, "deleted": "<id>"}`。

## 2. 提示词

### 生成（单条）
`POST /api/projects/{id}/agents/{key}/generate`
请求体：`{"use_ai": true|false|null}`（null/省略 = 按服务端配置）。
- 若依赖未生成：**409** `{"error":{"code":"DEPS_MISSING","message":"请先生成上游提示词：A01 脱敏预检 Agent","details":{"missing_deps":["privacy"]}}}`。
- 返回：
```json
{
  "prompt": <prompt record，同 GET prompt>,
  "generation": {"agent_key":"requirements","version":3,"tokens":3400,"quality":{...},"source":{...},"elapsed_ms":123},
  "change": <event|null，若该 Agent 属于当前 open 变更且因此闭环，返回更新后的变更事件>
}
```
- 生成时会自动尝试闭环当前 open 变更中属于该 Agent 的项（若 Agent 在 impacted 中）。

### 批量 / 全链路生成
`POST /api/projects/{id}/generate`
请求体：`{"agent_keys": ["privacy","requirements"], "use_ai": null, "change_id": null}`；`agent_keys` 省略/null = 全部 13 个按执行顺序生成（已存在的会重新生成并升版本）。
```json
{
  "generated": [{"agent_key":"privacy","id":"A01","name":"...","version":4,"tokens":2100,"quality":{"status":"pass","score":100,"warnings":0,"failed":0},"source":{"provider":"deterministic","ai":false,"fallback_reason":null},"elapsed_ms":12}],
  "skipped": [{"agent_key":"feedback","id":"A13","name":"...","reason":"依赖未生成：A11, A12","missing_deps":["docs","change"]}],
  "failed": [],
  "change": <更新后的 open/latest 变更事件|null>
}
```
- 按 `AGENT_ORDER` 串行；同一批次中先生成的上游可供后续使用；被跳过的 Agent 记入 `skipped` 并继续后面能生成的项。
- 若传 `change_id` 且该变更为 open：仅生成 impacted 中的 Agent，并标记闭环；否则仍按 `agent_keys`。

### 获取当前提示词
`GET /api/projects/{id}/prompts/{key}`
```json
{
  "agent_key": "requirements", "agent_id": "A02", "agent_name": "需求立项 Agent",
  "stage": {"key":"initiation","no":1,"verb":"立","label":"立项与规划"},
  "text": "# A02 需求立项 Agent 提示词 · ...\n...",
  "tokens": 3400, "budget": 3800, "detail": "standard", "detail_label": "标准",
  "version": 3, "context_hash": "…", "fingerprint": "ZC-2601 / A02 / abcd1234", "metadata_version": 3,
  "quality": {"status":"pass","score":100,"warnings":0,"failed":0,"checks":[{"code":"structure","label":"结构完整","status":"pass","message":"..."}], "checked_at":"...", "tokens":3400, "budget":3800, "engine":"deterministic"},
  "stale": false, "stale_reasons": [],
  "generated_at": "...", "updated_at": "...",
  "source": {"provider":"deterministic","model":null,"ai":false,"requested_ai":false,"fallback_reason":null,"usage":null,"elapsed_ms":12},
  "upstream": {"privacy": {"version": 3, "title": "A01 脱敏预检 Agent"}},
  "change_id": null,
  "history_count": 3,
  "is_current": true
}
```
- 未生成：404 `PROMPT_NOT_GENERATED`。
- `quality.checks[]` 的 `code`：`structure, role, context_binding, no_pii, no_cross_project, rubric_coverage, produces_coverage, trace, upstream, budget, stack, course_alignment, placeholders, diagram_syntax, length, ai`。
- `quality.status`：`pass`（无 fail 且无 warn）| `warn`（无 fail 但有 warn）| `fail`。`score` 0–100。`stale_reasons` 例如 `["项目元数据已从 v2 更新到 v3","上游 A01 已升级到 v4","生成偏好已变化"]`。

### 版本历史
- `GET /api/projects/{id}/prompts/{key}/history` → `{"agent_key":"requirements","items":[{"version":3,"detail":"standard","detail_label":"标准","tokens":3400,"created_at":"...","source":{...},"quality":{"status":"pass","score":100},"change_id":null,"is_current":true}]}`（version 倒序；不含全文）。
- `GET /api/projects/{id}/prompts/{key}/history/{version}` → 在 history item 基础上加 `text, context_hash, metadata_version, quality(完整), stale`；不存在 → 404。

## 3. 变更

### 变更事件 event
```json
{
  "id": "CHG-0002", "seq": 2, "project_id": "p_xxx",
  "created_at": "...", "from_version": 2, "to_version": 3,
  "summary": "新增评价信用模块（范围 / 实体 / 描述）",
  "source": "project_edit", "note": "",
  "changes": [{"field":"scope","label":"核心范围 / 模块","old":"商品发布、搜索筛选、下单交易、站内消息、后台管理","new":"商品发布、搜索筛选、下单交易、站内消息、评价信用、后台管理"}],
  "changed_fields": ["description","scope","entities"],
  "impacted": [
    {"agent_key":"requirements","agent_id":"A02","agent_name":"需求立项 Agent","stage":"initiation","stage_label":"立项与规划","direct":true,"reason":"直接读取字段：核心范围 / 模块、核心业务实体","fields":["scope","entities"]},
    {"agent_key":"frontend","agent_id":"A06","agent_name":"前端开发 Agent","stage":"build","stage_label":"开发实现","direct":false,"reason":"上游 A02 需求立项 Agent、A04 图纸生成 Agent 受影响","fields":[]}
  ],
  "total": 13, "resolved_count": 0, "resolved_agents": [],
  "remaining": ["requirements", ...],
  "status": "open", "resolved_at": null
}
```
- `impacted` 按执行顺序；`direct=true` 表示直接读取变更字段；否则为传递影响（上游受影响）。`remaining` 动态计算 = impacted 中未在 resolved_agents 的 key。
- `status`：`open`（待处理）| `resolved`（全部 impacted 已重生成）| `superseded`（被更新的变更取代）。
- 变更事件中的 `old/new` 永远为**脱敏后**文本（长文本截断至 300 字，尾加 `…`）；`summary` 自动生成，如 `修改 2 个字段：预算 BAC（元）、实际成本 AC（元）`，若含 scope/entities/description 且新增内容含“评价信用”等可保留人工 note；实现可简化为 `更新字段：预算 BAC（元）、实际成本 AC（元）`。
- 只有项目初始状态无变更事件；`POST /projects` 不生成事件；`PATCH` 产生字段变化时生成。

### GET `/api/projects/{id}/changes`
```json
{"project_id":"p_xxx","changes":[<event 最新在前>],"open_change":<event|null>,"impact_rules":{"scope":{"label":"核心范围 / 模块","agents":["privacy","requirements",...]}, ...}}
```

### POST `/api/projects/{id}/changes/{cid}/regenerate`
请求体：`{"use_ai": null}`。
- 仅允许 `status=open`；否则 409 `CHANGE_NOT_OPEN`。
- 按执行顺序重生成该事件 `impacted` 中的 Agent；依赖未生成的记入 `skipped`；生成成功的自动加入 `resolved_agents`；全部完成 → `status=resolved`、`resolved_at=now`。返回：
```json
{"change": <event>, "generated": [...], "skipped": [...], "failed": [], "remaining": ["feedback"]}
```
- 若 `remaining` 非空（例如次项目尚未完成前序阶段），事件保持 open，前端应提示“完成前置阶段后继续”。

## 4. 反馈迭代

### 反馈条目 item
```json
{"id":"fb_xxx","project_id":"p_xxx","agent_key":"diagrams","agent_id":"A04","agent_name":"图纸生成 Agent","rating":2,"outcome":"failed","outcome_label":"效果不佳，需要重做","issue_tags":["diagram_error","missing_detail"],"issue_tag_labels":["图纸 / 语法有问题","缺少关键细节"],"comment":"Mermaid 顺序图……（已脱敏，≤1000 字）","prompt_version":2,"created_at":"..."}
```

### 反馈摘要 summary
```json
{
  "count": 5, "avg_rating": 3.0,
  "outcomes": {"success": 1, "partial": 3, "failed": 1},
  "tags": {"too_long": 1, "missing_detail": 2, "diagram_error": 1, "off_stack": 1, "missing_rubric": 1, "unclear_output": 1},
  "by_agent": [{"agent_key":"diagrams","agent_id":"A04","agent_name":"图纸生成 Agent","count":1,"avg_rating":2.0,"top_tags":["diagram_error","missing_detail"]}],
  "items": [<最近 8 条 item>],
  "suggestions": [
    {
      "id": "S-CONCISE", "title": "默认档位切到精简", "priority": "high",
      "rationale": "有 1 条反馈提到提示词过长；精简档保留硬约束与验收，平均约 2.0k tokens。",
      "action": "将生成偏好切换为「精简」，预算 2400 tokens。",
      "patch": {"detail_level": "concise", "token_budget": 2400},
      "evidence": ["too_long×1", "A02 需求立项 Agent"],
      "agents": ["requirements"]
    }
  ]
}
```
- `suggestions` 由确定性规则引擎根据反馈 + 当前偏好生成，只返回**尚未应用**的建议；可能出现的 id：`S-CONCISE`（过长 → 精简档）、`S-DETAILED`（过短/缺细节且无过长 → 详尽档）、`S-STACK`（技术栈不适配 → 追加技术栈强校验）、`S-DIAGRAM`（图纸错误 → 追加图纸语法/异常分支检查）、`S-FRONTEND-STATE`（缺细节涉及 A06 → 补空态/错误态检查）、`S-RUBRIC`（评分点/输出格式 → 追加评分证据与追溯矩阵检查）。`patch` 字段只含 `detail_level/token_budget/include_examples/extra_checks` 中的若干项。
- 反馈新增/删除后，A13 提示词因上下文哈希变化变为 `stale`。

### GET `/api/projects/{id}/feedback`
返回 `{"items": [item 最新在前], "summary": {...}, "settings": {...}}`。

### POST `/api/projects/{id}/feedback`
请求体：`{"agent_key":"diagrams","rating":2,"outcome":"failed","issue_tags":["diagram_error"],"comment":"..."}`。
- `agent_key` ∈ 13 Agent；`rating` 1–5 整数；`outcome` ∈ `success/partial/failed`；`issue_tags` ⊆ registry.FEEDBACK_TAGS；`comment` ≤ 1000 字，入库前脱敏。`prompt_version` 服务端取该 Agent 当前版本（可为 null）。
- 返回 **201** `{"item": <item>, "summary": <summary>, "a13_stale": true}`。

### POST `/api/projects/{id}/feedback/apply`
请求体：`{"suggestion_ids": ["S-STACK","S-DIAGRAM"], "regenerate": true, "use_ai": null}`。
- 从当前 `suggestions` 中取选中项，合并 patch（`extra_checks` 取并集去重；`detail_level` 附带其默认预算；`token_budget` 若显式给出则覆盖）；更新 `settings`，`regenerate` 默认 true → 按执行顺序重生成全部可生成 Agent（并可能闭环 open 变更）；未选到任何有效建议 → 400。
- 返回：
```json
{"applied":[{"id":"S-STACK","title":"..."}],"settings":{...},"generated":[...],"skipped":[...],"failed":[],"summary":{...},"change":<event|null>}
```

## 5. 图纸

### GET `/api/projects/{id}/diagrams`
```json
{
  "project_id":"p_xxx","generated_at":"...","source":"deterministic","tool":"both",
  "stacks": {"frontend":"Vue 3 + Vite + Pinia + Vue Router","backend":"Python 3.11+ + FastAPI + SQLAlchemy 2.0 + Pydantic v2","database":"PostgreSQL 16，支持 JSONB、事务与行级锁"},
  "diagrams": [
    {"key":"use_case","id":"D1","no":1,"title":"用例图","kind":"use_case","caption":"谁在用系统、系统为他们提供哪些能力",
     "mermaid":"flowchart LR\n...", "drawio":"<mxfile ...>...</mxfile>", "drawio_filename":"D1-use-case.drawio",
     "validation":{"ok":true,"issues":[]}, "notes":["..."], "entities":[], "features":["商品发布", ...]}
  ]
}
```
- 5 张固定顺序：`use_case, module, architecture, sequence, er`；`validation` 同时包含 Mermaid 与 DrawIO 校验。
- 图纸由 `app.engine.diagrams.build_diagrams` 基于**脱敏后**档案确定性生成；不会使用 `raw_notes`。
- `drawio_filename` 建议 ASCII：`D1-use-case.drawio` … `D5-er.drawio`。

### GET `/api/projects/{id}/diagrams/{key}/drawio`
下载单张 `.drawio` 文件：`Content-Type: application/xml; charset=utf-8`，`Content-Disposition: attachment; filename="D1-use-case.drawio"`。key 不存在 404。

## 6. 导出

### GET `/api/projects/{id}/export`
返回 ZIP（`Content-Type: application/zip`，`Content-Disposition: attachment; filename="zhicheng-<code>.zip"`）。内容：
```
README.md                     项目与使用说明、免责声明
project.json                  脱敏后的项目档案 + settings + masking 摘要 + evm 摘要
REPORT.md                     项目报告：阶段进度、EVM、变更、反馈、质检、交接与追溯
prompts/A01-privacy-v3.md     …每个 Agent 当前提示词（含隐藏绑定注释）
prompts/history/A01-privacy-v2.md  …历史版本（非当前版本）
diagrams/D1-use-case.mmd / D1-use-case.drawio …（5 张图，Mermaid + DrawIO）
diagrams/DIAGRAMS.md          图纸说明、校验结果、一致性对照
quality/QUALITY-REPORT.json   当前提示词质检结果汇总
```
- 导出内容不得包含原始未脱敏数据；不得包含任何服务端密钥。

## 7. 前端约定（摘要）

- 路由（hash）：`#/overview`、`#/pipeline`、`#/pipeline/{agentKey}`、`#/diagrams`、`#/evm`、`#/changes`、`#/changes/{changeId}`、`#/feedback`、`#/profile`。
- 页面切换用 hash；复制提示词必须复制 `prompt.text` 原始全文（含绑定注释），不要复制渲染后的 HTML。
- 图表渲染用本地 `/vendor/mermaid.min.js`，禁止访问外网/CDN。
- 全局状态：`projectId`（localStorage 记忆最近项目）、meta、当前 project detail；每次写操作后重新拉取 detail。
- 错误统一 toast + 行内提示；409 依赖错误要展示缺失上游并提供跳转。
- 所有对用户展示的“原始数据”均为脱敏后值。
