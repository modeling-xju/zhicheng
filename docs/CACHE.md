# 提示词缓存命中（Prompt Cache）设计与契约 · V3.1

> 版本：V3.1.0 ｜ 版式：`zc-cache-v1` ｜ 相关实现：`app/prompt_cache.py`、`app/content/common.py`、`app/compiler.py`、`app/validator.py`、`app/presenter.py`、`app/llm.py`、`app/billing.py`、`app/executor.py`

## 1. 为什么“提示词要考虑缓存命中”

13 条提示词读的是同一份项目档案。V3.0 之前，每条提示词都把项目背景、范围、实体、全局约束、验收与禁止项整段重复一遍，而且**文首**还放着生成时间、版本号、上下文指纹等每次都变的信息。

对 LLM 的前缀缓存（DeepSeek 自动上下文缓存、OpenAI 自动 Prompt Caching 等）来说，这等于每一道工序都在“改开头”：即使正文大段相同，前 1,000 多个 token 也逐字不同，缓存无法命中。结果就是：生成 13 条、重算 5 条、切档重生成，每条都要从第一个 token 重新 prefill。

V3.1 的改法不是“把提示词写短”，而是**重排信息的稳定性**：

> **共享且稳定的内容放文首，逐字一致；每个 Agent 独有的内容放中间；每次都会变的内容全部后置。**

## 2. 版式：稳定前缀 → 独有正文 → 易变尾部

```text
<!-- ZC-CACHE key=zc1:ZC-2601:bbfa82e76f prefix_tokens=1181 hash=bbfa82e76f157647 -->
## 共享缓存前缀
（适用 13 道工序 · 项目快照 7 字段 + 脱敏说明 + 全局强制约束 + 全局验收基线 + 全局禁止事项）
<!-- /ZC-CACHE -->

## A01 脱敏预检 Agent 提示词 · 拾光集市 · 校园二手交易平台
… 角色 / 第 1–10 节（本 Agent 独有：上下文、上游、任务、交付、质量门槛、输出格式、附加验收与禁止…）…

## 运行信息（文末，易变）
- 版本 v2 ｜ 生成 2026-12-26T… ｜ 标准档 ｜ 预算 ≤5000 tokens ｜ 元数据 v3 ｜ 缓存键 `zc1:…` ｜ 前缀 1181 tokens
…
<!-- ZC-BIND project=… code=… prompt=… version=… context=… upstream=… detail=… cache=… -->
```

- **共享缓存前缀**：`app/content/common.py` 的 `_cache_core()` / `build_cache_prefix()` 渲染；`app/validator.py` 的 `cache_prefix` 检查强制要求它位于文首、标记合法、`prefix_tokens > 0`。
- **易变信息**：版本、生成时间、档位、预算、元数据版本、缓存键、上游版本、运行信息、`ZC-BIND` 全部后置；不进入前缀哈希。
- **上游产物**：第 7 节“上游交付物”是每个 Agent 独有的（不同 Agent 依赖不同），天然无法共享，放在前缀之后、正文之内；不会影响前缀复用。
- **档位（detail_level）**：只影响正文和“输出要求”，**不改变共享前缀与缓存键**。切档后旧提示词的正文会标记待重算，但共享前缀继续对齐、可以复用。

## 3. 共享快照的 7 个字段

只把 **13 个 Agent 的 `fields` 交集**放入共享前缀，避免把某个 Agent 的私有信息写进别人的前缀（否则既泄题又破坏逐字一致）：

| 字段 | 说明 |
|---|---|
| `name` | 项目名称 |
| `project_type` | 项目类型 |
| `course_profile` | 课程 / 标准档位 |
| `description` | 项目背景与目标 |
| `scope` | 核心范围 / 模块 |
| `entities` | 核心业务实体 |
| `extra_requirements` | 额外要求 |

- 全部使用**脱敏后**的值；`raw_notes`（可能含 PII）不进入共享前缀，只在需要它的 Agent 的第 2 节上下文里出现。
- 共享前缀还包含脱敏条数（如“脱敏 3 条”），所以脱敏结果变化也会换新键。
- 共享字段清单唯一事实源：`app/prompt_cache.py` 的 `SHARED_FIELDS`；`/api/meta` 的 `cache.shared_fields` 由它生成。

## 4. 缓存键与变/不变规则

```text
key = zc1:<项目编号>:<sha256(版式 + 共享快照 + 脱敏摘要) 前 10 位>
```

| 变化 | 共享前缀 / key | 说明 |
|---|---|---|
| 共享 7 字段（脱敏后）变化 | **换新键** | 前缀内容变了，旧键不再对齐 |
| 敏感字段/脱敏条数变化 | **换新键** | 脱敏说明属于前缀 |
| 切档（标准/精简/详尽） | 键**不变** | 仅正文变化；旧提示词待重算但前缀仍可复用 |
| 单节点重生成、全量重生成 | 键**不变** | 前缀逐字不变；只替换该 Agent 正文与尾部运行信息 |
| 上游版本变化 | 键**不变** | 上游版本后置，只在正文引用 |
| EVM 数据、反馈、变更状态 | 键**不变** | 不在共享快照内；A12/A13 的上下文在正文 |
| 改项目名称/描述等后尚未重生成 | 键**换新**，aligned 变 0 | 旧提示词前缀仍与旧键一致，但不再等于当前期望键，不计入可复用 |

> 设计取舍：把 `detail_level` 排除出前缀是有意为之。切档时旧正文虽已过时，但旧提示词的开头仍然与“新档位提示词”的开头逐字相同；用户重生成后，服务端/模型侧的前缀缓存依然能命中。这也让“切档”不会造成 13 条前缀整体失效。

## 5. 项目级口径（`project_detail.cache` 与 `meta.cache`）

`GET /api/projects/{id}` 的 `cache`：

| 字段 | 含义 |
|---|---|
| `layout` | `zc-cache-v1` |
| `key` / `prefix_hash` | 当前期望缓存键 / 16 位前缀哈希 |
| `prefix_tokens` | 单条提示词开头的共享前缀 token 数 |
| `agents` | 13 |
| `prompts_ready` | 已生成的提示词条数 |
| `aligned` | 文首前缀与当前期望键一致、可复用的条数 |
| `total_tokens` | 已生成提示词 tokens 之和 |
| `prefix_share` | `prefix_tokens × aligned / total_tokens`（前缀占全部输入的比例） |
| `saved_tokens` | `prefix_tokens × (aligned − 1)`（第 1 条必须完整 prefill，其余可复用） |
| `saved_ratio` | `saved_tokens / total_tokens` |
| `prompts[]` | 逐 Agent：`agent_key/agent_id/agent_name/generated/key/prefix_hash/prefix_tokens/matches/stale/version` |
| `expected` | 当前期望的 `key/prefix_hash/prefix_tokens/prefix_chars` |
| `notice` | 口径提示：共享字段或脱敏摘要变化换新键；切档只重算正文、前缀继续复用 |

语义边界：

- `saved_tokens` 是**理论可复用输入**，不是供应商账单；真实命中以模型返回的缓存 token 为准（见 §7）。
- 前缀对齐只比较文首 `ZC-CACHE` 标记里的 key 与前缀是否逐字相同；`matches=false` 时说明该条还是旧前缀，不计入 `aligned`/`saved_*`。
- `prefix_share` 按 aligned 计；未对齐的旧提示词不计入分子，分母仍是全部已生成 tokens。

`GET /api/meta` 的 `cache`：`layout/heading/marker/shared_fields/shared_field_labels/agents/notice/savings_note`，供前端渲染缓存带与说明。

## 6. 单条提示词与生成结果

`project_detail.stages[*].agents[*].prompt.cache`：

```json
{
  "layout": "zc-cache-v1",
  "key": "zc1:ZC-2601:bbfa82e76f",
  "prefix_hash": "bbfa82e76f157647",
  "prefix_tokens": 1181,
  "prefix_chars": 1480,
  "cacheable": true,
  "shared_fields": ["name", "project_type", "course_profile", "description", "scope", "entities", "extra_requirements"],
  "detail": "standard"
}
```

提示词记录（版本历史）同样带 `cache`，方便对比“旧版本前缀是什么键”；`GET /api/projects/{id}/prompts/...` 等返回结构不变，只多 `cache` 字段。

交付物里仍保留 `ZC-BIND` 与缓存标记：复制提示词时会带上共享前缀（约 1.2k tokens），这是让下游 AI 命中前缀缓存的前提；如果只想要正文，可在阅读器的「原文」里自行截取（README §11 已注明）。

## 7. AI 执行与计费：把“缓存命中”落到 token 与积分

### 7.1 供应商 usage 解析（`app/llm.py`）

`cache_usage_tokens(usage, prompt_tokens=None) -> (cached, miss)` 兼容：

- DeepSeek：`prompt_cache_hit_tokens` / `prompt_cache_miss_tokens`
- OpenAI：`prompt_tokens_details.cached_tokens`
- 通用：`cached_tokens` / `cache_read_input_tokens`
- 嵌套 `prompt_cache_hit_tokens`、仅 miss 时反推；clamp 到 `[0, prompt]`；负值/非法忽略。

`_extract_usage()` 在原有 `prompt_tokens/completion_tokens/total_tokens` 上新增 `cached_tokens`、`cache_miss_tokens`，**原有字段语义不变**。演示引擎（demo）也返回 shape 一致的 usage（`cached=0` 或由服务端按实际前缀计算，见 7.2）。

### 7.2 执行侧（`app/executor.py`、`tools/mcp_server.py`）

- `create_execution` / `run_execution` / `get_execution` / 列表项 / `get_task.execution` 统一的执行视图新增：
  `cached_tokens`、`cache_hit`（`cached_tokens > 0`）、`cache_hit_rate`（`cached / input`，4 位小数）、`cache_savings_credits`（按本次 input/output/cached 重算的理论节省，int ≥ 0）。
- **demo**：只在提示词确实以完整合法共享前缀开头时，`cached = min(prefix_tokens, input_tokens)`；旧提示词、覆盖 prompt、标记不在文首均为 0。demo 本身不扣积分（0 积分），但会展示“若走平台计费可省多少积分”。
- **BYOK / platform**：只认真实供应商返回的缓存 token（`cache_usage_tokens(usage, prompt_tokens=input_tokens)`），不伪造；即使提示词带标记，供应商不报缓存也为 0。
- **Bridge**：`POST /api/ai/tasks/{id}/result` 支持 `cached_tokens`、`prompt_tokens`、`completion_tokens` 与 `usage`（原始 provider 字段）；`cached_tokens` 会被 clamp 到 `input_tokens`；未传时行为与 V3.0 相同。
- **MCP**：`zc_submit_result` 透传 `cached_tokens`（及 `prompt_tokens`/`completion_tokens` 别名），工具 schema 增加可选字段。

### 7.3 计费（`app/billing.py`）

- 正常输入单价：1 积分 / 千输入 tokens；输出：2 积分 / 千输出 tokens；最低 1 积分。
- 缓存命中输入：**按 10% 计价**（`CACHE_HIT_DISCOUNT = 0.1`）。
- 统一公式（整数 0.1-token 运算，无浮点边界误差）：
  `raw_tenths = 10*(prompt - cached) + cached + 20*completion`
  `credits = max(1, ceil(raw_tenths / 10000))`
- `cached = 0` 时与旧公式逐值一致；`credits` 可显式覆盖（兼容旧调用）；`usage_cost_without_cache` / `usage_cost_credits` / `usage_cache_savings` 为纯函数，便于测试与前端展示。
- 扣费流水 `credit_transactions` 记录实际扣费积分（`amount`，按折扣后的值）；执行记录 `ai_executions` 保存 `cached_tokens`，执行视图据此重算 `cache_savings_credits`（理论节省 = 不计缓存费用 − 计入缓存费用）。旧库自动迁移（`ALTER TABLE ... ADD COLUMN cached_tokens`，旧行默认 0）。

## 8. 种子数据的实测口径（干净种子，2026-12-26）

| 项目 | 提示词 | 前缀 tokens | 合计 tokens | 对齐 | 可复用 saved | 占全部输入 |
|---|---|---|---|---|---|---|
| 拾光集市 ZC-2601（标准档） | 13 | 1,181 | 60,732 | 13/13 | 14,172 | 23.34% |
| 实验室设备预约 ZC-2602（标准档） | 5 | 1,126 | 23,266 | 5/5 | 4,504 | 19.36% |

- 主项目 13 条 tokens：脱敏 4,893 / 需求 4,893 / 挣值 4,892 / 图纸 4,792 / 数据库 4,890 / 前端 4,390 / 后端 4,492 / 版本 4,246 / 日志 4,404 / 安全 4,690 / 文档 4,651 / 变更 4,569 / 反馈 4,930。
- 换档验证：`standard → detailed` 后 `key` 与 `prefix_tokens` 不变，`aligned` 仍 13，`saved_tokens` 仍 14,172；重生成后正文/总 tokens 变长，前缀保持不变。
- 改共享字段（如项目背景）后：`aligned=0`、`saved_tokens=0`；重算受影响提示词后恢复 13/13。
- 演示执行（A01，标准档，demo）：`input_tokens=4,859`、`cached_tokens=1,181`、`cache_hit_rate=0.2431`、`cache_savings_credits=1`、`credits=0`。

## 9. 验证与测试

| 测试 | 覆盖 |
|---|---|
| `tests/test_v3_cache_api.py`（6，临时 HTTP 服务） | `/api/meta` 与 health 契约、干净种子摘要与前缀逐字一致/键规则、切档保留对齐、字段变化破坏对齐、单节点重生成、demo 执行命中 |
| `tests/test_v3_cache_exec.py`（45） | usage 解析（多 provider/异常）、计费折扣与精度、demo/BYOK/platform 命中、失败保留、旧库迁移、Bridge/MCP 回填 |
| `tests/test_content_a.py`（6）、`tests/test_content_b.py`（7） | 内容预算：标准档 ≤5000、详尽档 ≤6800；正文压缩后仍保留硬约束/验收/质检锚点 |
| 全量 | `python -m unittest discover -s tests -t .` → **477 tests OK** |

V3.1 缓存相关验证记录见 [`docs/V3-VERIFY.md`](V3-VERIFY.md) §9；本仓库 V3.0 的完整验收记录保留在 §1–§8。

## 10. 边界与诚实说明

1. **“按缓存价计费”是平台侧承诺**：平台代执行（platform）按 `cached_tokens` 折扣计费；供应商是否真的缓存、缓存多久、何时失效，由供应商决定。平台不控制供应商的缓存 TTL/最小前缀长度，也不保证每次调用都命中。
2. **Anthropic 显式缓存未接入**：`llm.py` 目前只对接 OpenAI 兼容 Chat Completions 与 DeepSeek；未注入 Anthropic 的 `cache_control` 断点。若接入 Anthropic，需要在共享前缀末尾加显式断点，并把缓存读取/写入 token 分别映射进 usage。
3. **档位共享前缀**：为保证切档时前缀仍然逐字一致，共享前缀不含档位；详尽档的“详尽”只体现在正文与运行信息。若未来把档位写进前缀，切档会导致 13 条前缀整体失效（需重新 prefill），这是有意避免的。
4. **提示词体积**：共享前缀约 1.0–1.2k tokens，单条提示词因此增加约 1.2k tokens 的“固定成本”；换来的是第 2 条起可复用的 prefill。对只生成 1 条的极端场景，缓存收益为 0，成本略高——这是缓存设计的正常权衡。
5. **Demo 的缓存数字是模拟**：demo 执行不调用真实模型，`cached_tokens` 按提示词前缀与输入 token 估算，只用于演示交付结构与计费口径；BYOK/platform 才使用供应商真实 usage。
6. **系统提示词变化**：BYOK/platform 调用在用户消息前还有一段系统提示词；该段在供应商侧是否与用户前缀共同缓存取决于供应商实现。V3.1 只保证用户提示词本身的共享前缀逐字一致，不承诺系统提示词被缓存。
7. **旧提示词兼容**：升级到 V3.1 后，V3.0 生成的提示词缺少合法 `ZC-CACHE` 前缀，`aligned` 为 0；系统会标记“提示词版式已升级（新增共享缓存前缀），建议重新生成”，重生成后恢复对齐。旧版本仍保留在版本历史中，可追溯。
