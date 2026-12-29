# 真实模型生成实验报告 · 提示词 → 可运行项目 → 反哺工坊

> 日期：2026-12-29 ｜ 输入：ZC-2608（金凤鸣开题报告）13 条提示词（A01–A13） ｜ 模型：DeepSeek `deepseek-chat`（真实调用，非 demo）
> 产出：`generated/jinfengming-pingpong/`（Vue 3 + Spring Boot + MySQL 8，可运行） ｜ 本报告与工坊侧 [`../../docs/acceptance/jinfengming/REPORT.md`](../../docs/acceptance/jinfengming/REPORT.md) 配套

## 1. 结论

1. **真实模型可用并已跑通**：使用 DB 中已有的 BYOK Provider Key（`deepseek` / `deepseek-chat`，用户 `u_7519742e5ac3`，key id `pk_d51c85633b87`；密钥未写入仓库/日志）调用真实 API 成功（探针 `OK`，14 prompt + 1 completion tokens）。因此本轮**不是**只交付脚本，而是真实驱动了生成。
2. **13 条提示词全部由真实模型执行**：A01–A13 共 29 次调用，raw 输出 538,279 字符；prompt 1,007,102 / completion 168,733 / total 1,175,835 / cached 812,928 tokens（`../../docs/acceptance/jinfengming/realrun/phase1-usage.json`）。
3. **产物可运行**：后端 58 个 Java 文件（56 主代码 + 2 测试；12 Controller / 11 Service / 9 Entity / 9 Mapper）、前端 13 视图 + 3 组件，MySQL 8.0.46 实库 9 表，`0.1.0` 本地部署；JUnit **8/8**、API 验收 **38/38**、Playwright 浏览器验收 **27 visits / 0 issues**（32 张截图）。
4. **真实产物暴露了 8 类提示词/契约缺陷**，其中 3 类回灌工坊模板并重生成 v9（13/13 `pass·100`，4,280–4,967 tokens，合计 61,755）；其余属于「提示词自身未裁决清楚」或「生成项目实现取舍」，已逐条记录、不假装不存在。
5. **边界**：真实模型只有 DeepSeek 单模型、每条提示词执行 1 次；测试/验收脚本由同一模型生成，属于「模型自测 + 规则复核 + 人工抽查」，不等同独立第三方评审或生产级验证；没有做多模型对比、真实用户可用性实验与安全渗透。

## 2. 真实模型驱动过程

### 2.1 接入与调用

- 运行环境：Java 17、Maven 3.9.16（`D:\tools\maven\apache-maven-3.9.16`）、Node 24、MySQL 8.0.46（Docker 容器 `jfm-mysql`，3307）。
- 模型路由：`app.llm.chat(provider, model, messages, ...)`，provider 为 `deepseek`，base_url `https://api.deepseek.com/v1`，模型 `deepseek-chat`；Key 从工坊 DB 读取并只在内存使用。
- 执行器：`tools/realrun/common.py`、`tools/realrun/phase1.py`；A01–A07 注入了**完整上游产物**（full_upstream=True），A08–A13 因上下文预算注入上游 2,200 字符摘录；单轮 `max_tokens=8000`，`finish_reason=length` 时自动续写（最多 4 轮），续写标记 `<<<CONTINUE>>>`。

### 2.2 13 条输出规模

| Key | Agent | raw 字符 | 工具/备注 |
|---|---|---|---|
| A01 | 脱敏预检 | 8,488 | 1 轮 |
| A02 | 需求立项 | 12,480 | 1 轮 |
| A03 | 挣值分析 | 15,504 | 2 轮 |
| A04 | 图纸生成 | 24,756 | 2 轮；5 图 Mermaid（用例/模块/架构/顺序/ER），已抽取到 `docs/diagrams/` |
| A05 | 数据库设计 | 57,278 | 3 轮；DDL + 种子 + 测试数据；已落库 |
| A06 | 前端开发 | 54,607 | 3 轮；13 视图实现依据 |
| A07 | 后端开发 | 122,687 | 5 轮；接口与实体实现依据 |
| A08 | 版本管理 | 14,337 | 1 轮；`0.1.0`、本地发布/回滚 |
| A09 | 日志规范 | 23,532 | 2 轮；traceId + 审计日志依据 |
| A10 | 安全质量 | 19,692 | 2 轮；RBAC/IDOR/BCrypt/掩码依据 |
| A11 | 文档对齐 | 16,187 | 2 轮；文档结构依据 |
| A12 | 变更感知 | 11,018 | 1 轮；本轮无变更（工坊侧闭环） |
| A13 | 反馈迭代 | 7,757 | 1 轮；本轮无反馈数据（工坊侧闭环） |

> 原始输出：`../../docs/acceptance/jinfengming/realrun/raw/<key>.md`；`phase1-usage.json` 记录每次调用的 in/out/cached/耗时。

## 3. 产物与「提示词 → 代码」映射

| 提示词 | 落地产物 | 证据 |
|---|---|---|
| A04 | `docs/diagrams/*.mmd`（5 图）与 `docs/A04-diagrams.md` | 已抽取 Mermaid：flowchart×3、sequence、er |
| A05 | `tools/ddl.local.sql`（9 表 + `v_*` 视图）、`tools/seed.local.sql`（BCrypt 哈希已替换） | MySQL `SHOW TABLES` = 9；种子 6 账号可登录 |
| A06 | `frontend/src/views/*.vue` 13 个、`components/*` 3 个、`api.ts`/`store.ts`/`router.ts` | Playwright 27 visits；截图 `../../docs/acceptance/jinfengming/realrun/shots/` |
| A07 | `backend/src/main/java/edu/example/pingpong/**` 56 个主代码文件 + 2 测试（12 Controller / 11 Service / 9 Entity / 9 Mapper） | JUnit 8/8；`tools/acceptance-api.json` 38/38 |
| A08 | `pom.xml` / `package.json` / `/api/healthz` 版本 `0.1.0`；README 启动/回滚说明 | `ApplicationSmokeTest` |
| A09 | `TraceIdFilter`（MDC + X-Trace-Id）、`audit_logs` 审计、控制台日志格式 | `/api/audit-logs`、审计页 |
| A10 | `TokenStore` + `AuthInterceptor` + `Authz`（RBAC/IDOR）、BCrypt 口令、`Masks`（掩码 + SHA-256）、统一错误码 | JUnit 8/8、API 越权用例 |
| A11 | 本 README、`REALRUN-REPORT.md`、验收脚本与证据 | 本目录 + `docs/acceptance` |
| A12/A13 | 未在生成项目落代码（工坊自身变更/反馈闭环） | 见工坊报告 |

## 4. 真实产物 vs 提示词：契约偏差与处理

| # | 偏差 | 涉及提示词 | 性质 | 处理 |
|---|---|---|---|---|
| 1 | 表数量：任务约束 7 表；A05 落 9 表（+`audit_logs`、`point_rules` 两张 `[假设]` 辅助表） | A05 / 任务约束 | 提示词自身冲突：A05 为审计与积分规则增表且已标 `[假设]`，但验收仍写「7 张表」 | 项目按 A05 落 9 表；报告如实披露；下轮应在 A05 明确「7 核心 + 允许辅助表」或由 A07 裁决 |
| 2 | `point_rules`：A05 建表；A07 §0 写「`point_rules` 不建表（A05 第 0 节已裁决）」 | A05 ↔ A07 | 提示词内部矛盾（A07 引用了不存在的裁决） | 项目按 A05 建 `point_rules`；已记录，待回灌 A07 |
| 3 | A05 种子：赛事 1 为 `open`（报名中）却有成绩与榜单 | A05 种子 ↔ A05 状态机 | 提示词非约束性内容自相矛盾 | 后端仅限制「录入/重算」必须在 `ongoing/finished`，读取放行；**已回灌工坊 A05 模板**（种子状态须符合状态机） |
| 4 | 端点命名：A06 初稿 `/api/universities`；A07 最终 `/api/colleges` | A06 ↔ A07 | A07 的 DIFF-API 已裁决 `/api/colleges`，但 A06 模板/自查未统一 | 实现采用 A07 `/api/colleges`；**已回灌工坊 A06 提示词**（明确以 A07 裁决端点为准） |
| 5 | 列表结构：A06 初版按数组消费；A07 返回 `PageData{list,total,page,pageSize}` | A06 ↔ A07 | A07 契约明确，A06 初稿未对齐 | 前端按 `PageData` 消费；**已回灌工坊 A06 提示词**（分页对象） |
| 6 | 成绩接口：A07 未定义 `player/opponent` 参与方结构，A06 页面需要展示参赛方/对手/院校 | A06 ↔ A07 | A07 响应契约缺字段 | 后端补充 `player`/`opponent`（`userNo/realNameMasked/collegeName/registrationNo`）；**已回灌工坊 A07 提示词** |
| 7 | 口令接口：A07 文档写 `PUT /api/users/{id}/password`；实现与前端为 `POST /api/users/{id}/reset-password` | A07 文档内部 | 提示词内部不一致 | 实现保留 `POST /reset-password` 并注明与 A07 路径偏差 |
| 8 | `Idempotency-Key`：A07 写「必填」；实现按可选（缺失则按无幂等键处理） | A07 文档 | 提示词要求与实现/前端未完全对齐 | 记录为偏差；下轮可改为强制或更新 A07 |
| 9 | `/api/healthz` 响应形状：A07 给 `{status,version,time}` 描述，A06 自查命令期望 `service/version/db`；实现返回 `service/version/db/time` | A06 / A07 | 两边自查口径不同 | 采用 `service/version/db/time`，并在 A07 偏差表记录 |
| 10 | A06 写「沿用仓库现有构建配置，不新增未声明构建/测试工具」，但项目从零新建且要求 Vitest + Playwright | A06 | 提示词模板默认前提与真实空仓库不符 | 新建 Vite 工程；测试由 `tools/verify_ui.cjs` 承担；记录为 A06 可改进点 |
| 11 | A04 图纸按 7 实体绘制；A05 落 9 表（2 张辅助表未进 ER） | A04 ↔ A05 | 与 #1 同源 | 图纸保留 7 核心实体；A05 辅助表在 A05 文档说明 |

## 5. 反哺工坊的修改（只改有证据的部分）

| 文件 | 修改 | 触发证据 |
|---|---|---|
| `app/content/design.py` | A05 模板新增硬约束：种子数据状态必须符合业务状态机（`open` 赛事不得有成绩/榜单） | 偏差 #3 |
| `app/content/build.py` | A06 明确列表接口按 `PageData{list,total,page,pageSize}` 消费 | 偏差 #5 |
| `app/content/build.py` | A07 响应示例补充成绩列表 `player/opponent` 参与方字段（`userNo/realNameMasked/collegeName/registrationNo`） | 偏差 #6 |
| `tests/test_v2_core.py` | 单节点重生成 token 断言随模板增长更新（4094 → 4144） | 模板改动回归 |
| `tests/_v31_e2e.js` | 缓存节省比例断言随三项目总 token 更新（26.4% → 26.2%） | 模板改动回归 |

- 重生成 ZC-2608：13/13 `pass·100`，tokens **4,280–4,967**（合计 61,755），缓存前缀 1,181 tok 仍 13/13 对齐；`PROMPTS-FULL.md`/`after/` 已更新为 v9。
- 回归：`python -m unittest discover -s tests -p "test_*.py"` → **507 OK**；V3 E2E **147/147**；V3.1 E2E **55/55**（独立临时库 8788）；`ZC-2604/2605` 哈希与备份一致，未被改动。

## 6. 验证记录

| 验证 | 命令/入口 | 结果 | 证据 |
|---|---|---|---|
| 后端编译 | `mvn -q -DskipTests compile` | 通过 | 本报告 |
| JUnit | `mvn -q test` | **8/8**（ApplicationSmokeTest 2、MasksTest 6） | 运行输出 |
| API 验收 | `python tools/acceptance_api.py` | **38/38** | `tools/acceptance-api.json` |
| 浏览器验收 | `node tools/verify_ui.cjs`（Playwright + Edge） | **27 visits / 0 issues**，32 张截图 | `tools/ui-check.json`、`../docs/acceptance/jinfengming/realrun/shots/` |
| 前端构建 | `npm run build` | 通过（`vue-tsc --noEmit` + Vite；主包 115.25 KB） | `frontend/dist/` |
| 工坊单测 | `python -m unittest discover -s tests -p "test_*.py"` | **507 OK** | `../../docs/acceptance/jinfengming/evidence/full_v9.txt` |
| V3 E2E | `ZC_BASE=http://127.0.0.1:8788 node tests/_v3_e2e.js` | **147 PASS / 0 FAIL** | `.../evidence/e2e_v3_realrun.txt` |
| V3.1 E2E | 同上，`_v31_e2e.js` | **55 PASS / 0 FAIL** | `.../evidence/e2e_v31_realrun.txt` |
| 数据保护 | 与 `...-0115-before-realrun.db`/`...-1602` 对比 ZC-2604/2605 | **未改动** | 哈希核对输出 |

## 7. 仍然存在的缺口

1. **单模型单次**：只用了 DeepSeek `deepseek-chat`，每条提示词 1 次生成；未比较不同模型/温度/多次采样的稳定性，不能外推为「提示词对所有模型都有效」。
2. **自测偏差**：JUnit/API/Playwright 脚本由同一模型依据 A10/A11 生成，且验收标准来自提示词本身；存在「按自己写的标准自测」的循环，需要独立评审/真实用户试用补齐。
3. **A05 表数与约束**：9 表 vs 7 表、`point_rules` 矛盾、A04 未画辅助表，是提示词本身的契约问题；工坊 v9 只修了种子状态机，未强制「7 表」或统一辅助表口径。
4. **A07 文档内部不一致**：密码路径、`Idempotency-Key`、`/api/healthz` 形状仍待下轮 A07 提示词统一。
5. **前端测试脚本**：`package.json` 的 `test:e2e` 指向的 `e2e/smoke.mjs` 缺失；实际浏览器验收由 `tools/verify_ui.cjs` 承担。
6. **生产化**：本地 Docker MySQL（3307、实验口令）、无迁移工具/无生产部署/无并发压测/无渗透测试；仅验证了本地演示可用。
7. **A04/A08/A09/A11 的落地程度**：A04 图纸已抽取为 Mermaid 并保留对照文档，但未渲染成图片/未生成 drawio；A08 只落了版本号与启动/回滚说明，未建独立 git 仓库；A09 只有控制台日志与审计表，未落文件日志切割/告警；A11 文档以 README/报告为主。
8. **未改动 ZC-2604/2605**；数据库改动前已备份（`D:\Projects\_backups\`），真库 8787 服务保留 8 个项目（ZC-2601–2608）。

## 8. 复现

```powershell
# 1) 模型调用（需 DeepSeek Key；本机通过工坊 DB 的 BYOK Provider Key 读取，未写入命令/仓库）
python tools\realrun\phase1.py            # 13 条提示词 → ../../docs/acceptance/jinfengming/realrun/raw/

# 2) 数据库（MySQL 容器 jfm-mysql，3307）
docker start jfm-mysql
# 已导入 tools/ddl.local.sql + tools/seed.local.sql；如需重建见 README §2

# 3) 后端（DB_PASSWORD=JfmLocal@2026）
cd backend
D:\tools\maven\apache-maven-3.9.16\bin\mvn.cmd -q test
$env:DB_PASSWORD="JfmLocal@2026"; D:\tools\maven\apache-maven-3.9.16\bin\mvn.cmd spring-boot:run

# 4) 前端
cd ..\frontend; npm install; npm run build; npm run preview -- --port 4173 --host 127.0.0.1

# 5) 验收
cd ..; python tools\acceptance_api.py
NODE_PATH=D:\tools\browser-tools\node_modules node tools\verify_ui.cjs
```

> 证据目录：`../../docs/acceptance/jinfengming/realrun/`（`raw/`、`shots/`、`phase1-usage.json`）；工坊修改与回归：`../../docs/acceptance/jinfengming/REPORT.md` §11。
