# V3.1 提示词缓存命中展示 — 交付摘要

日期：2026-12-26 · 前端：frontend-artisan · 后端：8787（3.1.0，真实数据，零 mock）

## 改动文件

| 文件 | 性质 | 内容 |
| --- | --- | --- |
| `web/assets/cacheui.js` | 新增 | 缓存展示纯函数：`fmtInt/fmtRatio/cacheKeyTail/cacheUsable/cacheSummary/cacheBandHtml/agentCacheChip/promptCacheChip/execCache/execCacheBadge/execCacheNote/execCacheTitle`；字段缺失时优雅降级 |
| `web/assets/views/pipeline.js` | 修改 | `render()` 顶部插入缓存带 `cacheBandHtml(detail.cache, meta.cache)`；`renderAgentRow(a, activeKey, cache)` 行内「前缀 1,181 · 已对齐」chip；`renderPromptMeta(prompt, agent, detail)` 阅读器「共享前缀 1,181 tok · 已对齐」pill；两处调用点传参 |
| `web/assets/views/canvas.js` | 修改 | 节点缓存小标 `[data-node-cache]`（`.cv-node__cache--ok/warn/muted`，title 含前缀与对齐）；检查器新增「共享缓存前缀」卡 `[data-insp-cache]`：chip、对齐 x/13、`zc1:…` 键、前缀 token、前缀字符、版本匹配、档位·布局；`stale_reasons` 含「缓存/版式」→ `[data-cache-upgrade]` 提示，键不一致 → `[data-cache-mismatch]`，已对齐不误报 |
| `web/assets/execute.js` | 修改 | 结果块新增缓存行 `[data-exe-cache]`：`缓存命中 1,181 tok · 24.3% · 理论省 1 积分` 徽章 + 说明（demo 注记「演示引擎按真实前缀标记模拟命中，未调用模型、不扣积分」；BYOK/平台为真实 usage 说明）；执行弹层目标提示追加「共享前缀 1,181 tok」 |
| `web/assets/views/account.js` | 修改 | 执行记录行首显示缓存命中徽章 `[data-exec-cache]`；Bridge 任务详情弹窗（`task.execution`）展示缓存徽章 `[data-task-cache]` |
| `web/assets/store.js` | 修改 | `normalizeMeta()` 透传 `cache: data.cache || null` |
| `web/assets/app.js` | 修改 | 用户菜单新增「项目成员」入口（移动端顶栏减负时仍可管理成员） |
| `web/assets/styles.css` | 追加 | V3.1 段：缓存带（「缓」宋体印章 + 金线统计 + 键 chip）、`.cache-chip`、`.cache-badge`、检查器缓存卡、节点小标、`@media ≤1080/720/600/420` 响应式；移动端隐藏 `.topbar__members/.topbar__exec` 避免面包屑被挤断 |
| `tests/_v31_e2e.js` | 新增 | V3.1 真后端最小 E2E（见下） |
| `tests/_out_v3/v31-report.json` | 产出 | E2E 机器报告 |
| `docs/screenshots/v31-cache-*.png` | 产出 | 7 张截图（见下） |

写作用域：`web/`、`docs/screenshots/`、`tests/_out_v3/`、`tests/_v31_e2e.js`、临时脚本（`%TEMP%\zc-mock\`）；未改 `app/`、`docs/`、`data/`；未覆盖既有 `v3-*` 截图。

## E2E 结果（真实 8787）

`node tests/_v31_e2e.js` → **PASS 55 / FAIL 0**，console errors 0、pageerrors 0、network anomalies 0，运行时长 **37.8 s**，结果 `ALL GREEN`（2026-12-26 12:22，后端 3.1.0 最新文案/字段）。

覆盖与关键断言：
1. **流水线**：缓存带 1 条（key `zc1:ZC-2601:bbfa82e76f`、aligned 13/13、prefix 1181；文案含 1,181 / 14,172 / 23.3% / 25.3% / 已对齐 13/13；提示含「共享字段或脱敏摘要变化会换新键」「切换档位只重算正文，共享前缀继续复用」）；13 个 Agent 行 chip 全部「前缀 1,181 · 已对齐」；阅读器 pill「共享前缀 1,181 tok · 已对齐」；切「原文」含 `<!-- ZC-CACHE key=… prefix_tokens=1181 hash=bbfa82e76f157647 -->`；API 核对 13 条提示词前 1200 字符逐字相同、`prompt.cache` 一致（`prefix_tokens=1181`、`prefix_chars=1480`）、无「版式升级」stale。
2. **画布**：26 个节点缓存小标（桌面+移动副本）全部已对齐；A01/A03 检查器缓存卡（前缀 1,181 tok · 已对齐 / 对齐 13/13 / 键 / 前缀 TOKEN 1,181 / **前缀字符 1,480** / 版本匹配=已匹配 / standard · zc-cache-v1）；无 upgrade/mismatch 误报；1440 无横向溢出。
3. **AI 执行（demo）**：弹层目标提示含「共享前缀 1,181」；结果徽章「缓存命中 1,181 tok · 24.3% · 理论省 1 积分」+ demo 注记；API `cached_tokens=1181, cache_hit=true, cache_hit_rate≈0.2431, cache_savings_credits=1, credits=0`；执行记录首行徽章。
4. **Bridge**：API Key 认领 → 回填（`cached_tokens=1181`）→ `task.execution` 缓存字段 → 任务详情徽章「缓存命中 1,181 tok · 24.1% · 理论省 1 积分」。
5. **回归**：V2 总览/运行记录/图纸（Mermaid SVG 正常）无错误页；390 流水线缓存带 + 13 行 chip、390 画布检查器缓存卡，均无横向溢出（doc=390 vw=390）。
6. **收尾**：`POST /api/demo/reset` → 200；demo 2 个项目；主项目 13 条已生成/最新、无 open 变更、缓存 13 对齐（key 不变）；社区 2 条公开分享；主项目 3 条 RUN；余额 3280；API Key 清空；admin 可登录。

## 截图（`docs/screenshots/`）

- `v31-cache-pipeline-1440.png` — 流水线缓存带 + 13 行 chip + 阅读器 pill + 用 AI 执行入口
- `v31-cache-pipeline-390.png` — 390 缓存带（3 统计卡）+ 移动端顶栏减负
- `v31-cache-canvas-1440.png` — 画布节点小标 + 检查器缓存卡（滚动至检查器）
- `v31-cache-canvas-390.png` — 390 检查器缓存卡
- `v31-cache-execution-1440.png` — 执行结果缓存徽章 + demo 注记
- `v31-cache-executions-1440.png` — 执行记录列表徽章
- `v31-cache-bridge-1440.png` — Bridge 任务详情缓存徽章

## 说明与已知边界

- **降级**：`detail.cache`/`prompt.cache` 缺失或 `cacheable:false` 时不渲染缓存带/缓存卡；执行记录缺 `cached_tokens` 时不渲染徽章，不影响其余 UI。
- **演示 vs 真实**：demo 执行使用真实前缀标记模拟命中（`cache_hit_rate=cached/input_tokens=24.3%`，`cache_savings_credits` 为理论值、`credits=0` 不扣费）；BYOK/平台以模型真实 usage 为准，注记文案不同。
- **画布「前缀字符」**：优先取 `prompt.cache.prefix_chars`，缺失时回退 `detail.cache.prompts[].prefix_chars`（后端 12:12 已补齐 → 现显示 **1,480**）；两者都缺失才显示「—」。
- **缓存提示文案**：以 `detail.cache.notice` / `meta.cache.notice` 为准（当前「前缀逐字相同才能命中缓存；共享字段或脱敏摘要变化会换新键；切换档位只重算正文，共享前缀继续复用」），前端不硬编码文案。
- **web/ 文件**：`web/` 共 35 个文件（34 个自维护 + `vendor/mermaid.min.js` 未改）；`tests/_v31_e2e.js` 属 tests/，不随 web 部署。
- **Bridge 徽章**：依赖 `task.execution`（`GET /api/ai/tasks/{id}` 内嵌）；外部回填未传 `cached_tokens`/usage 时无徽章（符合预期）。
- **移动端顶栏**：「成员」「用 AI 执行」图标在 ≤600px 隐藏，分别收进用户菜单「项目成员」与流水线/画布内「用 AI 执行」按钮；「发布」保留图标按钮。
- 校验：`tests/_out_v3/v31-report.json`、日志 `%TEMP%\zc-mock\v31e2e-run*.log`；跑测后已重置为干净种子。
