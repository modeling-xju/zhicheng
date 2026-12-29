# 球弈 · 高校乒乓球赛事管理系统

> 由「智程提示词工坊」真实模型生成实验产出：以 ZC-2608（金凤鸣开题报告）的 13 条提示词（v9）为唯一契约，用真实 DeepSeek 模型逐条生成，再由人工/规则落地与验收。
> 技术栈：**Vue 3 + Vite + TypeScript + Pinia** ｜ **Spring Boot 3.3.5 + MyBatis-Plus 3.5.7 + Spring Security + MySQL 8.0.46** ｜ 本地部署 ｜ 版本 `0.1.0`

## 1. 它是什么

面向高校乒乓球赛事的完整前后端项目：**5 个业务模块、7 个核心实体、9 张表（7 核心 + `audit_logs` + `point_rules`）、3 个角色（系统管理员 / 赛事工作人员 / 普通用户·运动员）**。

- 前端 13 个视图：登录、工作台、赛事、报名、成绩、积分排名、公告、高校、数据统计、用户、积分规则、审计日志、个人中心。
- 后端 12 个 Controller、11 个 Service、9 个 Entity、9 个 Mapper，统一响应 `{code, message, data, traceId}`，Bearer Token + 角色授权，PII 仅存掩码（`管**`）与 SHA-256 哈希，口令 BCrypt。
- 种子数据：3 所高校、6 个账号、2 场赛事、4 条报名、2 条成绩、2 条榜单、2 条公告、2 条积分规则、审计日志若干。

## 2. 快速启动

前置：MySQL 8、JDK 17、Maven 3.9、Node 20+。

```powershell
# 1) 数据库（本机实验使用 Docker 容器；端口 3307，库名 pingpong_league）
#    容器：jfm-mysql，root / JfmLocal@2026；已有 DDL 与种子在 tools/ 下
docker start jfm-mysql
# 如需重建：
#   docker exec -i jfm-mysql mysql -uroot -pJfmLocal@2026 < tools/ddl.local.sql
#   docker exec -i jfm-mysql mysql -uroot -pJfmLocal@2026 pingpong_league < tools/seed.local.sql

# 2) 后端（默认 127.0.0.1:8080，数据库默认连 127.0.0.1:3307/pingpong_league）
cd backend
$env:DB_PASSWORD = "JfmLocal@2026"      # 必填；可用 DB_URL / DB_USERNAME 覆盖
D:\tools\maven\apache-maven-3.9.16\bin\mvn.cmd spring-boot:run
# 健康检查：GET http://127.0.0.1:8080/api/healthz
#   期望：{"service":"pingpong-backend","version":"0.1.0","db":"up",...}

# 3) 前端（开发：5173；预览：4173，已配置 /api 代理到 8080）
cd ..\frontend
npm install
npm run dev          # 或 npm run build && npm run preview
```

登录账号（种子口令统一 `Demo@2026`）：

| 账号 | 角色 | 说明 |
|---|---|---|
| `admin01` | 系统管理员 | 用户/高校/规则/审计等全量管理 |
| `staff01`、`staff02` | 赛事工作人员 | 赛事推进、报名确认、成绩录入、榜单重算 |
| `athlete01`–`athlete03` | 普通用户（运动员） | 报名、查看本人报名/成绩 |

公开页：`/events`、`/rankings`、`/announcements`（只读）。

## 3. 目录结构

```
backend/
  src/main/java/edu/example/pingpong/
    common/        ApiResponse、PageData、BusinessException、GlobalExceptionHandler、Masks、Req
    config/        WebConfig（CORS）
    filter/        TraceIdFilter（MDC traceId + X-Trace-Id）
    security/      TokenStore、AuthInterceptor、AuthContext、Authz、SecurityConfig
    entity/ mapper/ 9 张表对应实体与 Mapper
    service/       Auth/User/College/Event/Registration/Result/Ranking/Announcement/Statistics/Audit
    controller/    12 个 REST 控制器
  src/test/java/   8 个 JUnit 用例（上下文/健康检查/脱敏/PII 不回传）
  src/main/resources/application.yml
frontend/
  src/views/       13 个视图；src/components/ 3 个通用组件；src/api.ts、store.ts、router.ts
  dist/            已构建产物（npm run build）
  preview.log      本地 preview 启动日志（非源码）
docs/
  A04-diagrams.md  真实模型生成的 A04 完整图纸基线（5 图 + 追溯）
  diagrams/        由 A04 抽取的 5 份 Mermaid 源文件（01-usecase … 05-er）
tools/
  ddl.local.sql / seed.local.sql   落盘后的 DDL 与种子（来自 A05，BCrypt 占位已替换）
  prepare_seed.py                  生成可执行种子（BCrypt 哈希）
  acceptance_api.py / acceptance-api.json  API 验收 38/38
  verify_ui.cjs / ui-check.json    浏览器验收 27 visits / 0 issues
```

## 4. 提示词 → 产物映射

| 提示词 | 落地产物 | 证据 |
|---|---|---|
| A01 脱敏预检 | 入库前掩码/哈希策略（`Masks`、PII 字段只存 `管**` 与 SHA-256） | `MasksTest`、用户接口不回传敏感字段 |
| A02 需求立项 | 5 模块、7 实体、3 角色、验收口径 | 本 README §1、前端 13 视图 |
| A03 挣值分析 | 预算 0 时不编造 PV/EV/AC（本系统不展示 EVM） | 与 A03 边界一致 |
| A04 图纸 | `docs/diagrams/01-usecase…05-er.mmd`（真实模型生成） | `docs/A04-diagrams.md` |
| A05 数据库 | `tools/ddl.local.sql`（9 表 + 视图）、`tools/seed.local.sql`；8 类表均落地 | `SHOW TABLES` 9 行；种子账号可登录 |
| A06 前端 | 13 视图 + 3 组件 + `api.ts`/`store.ts`/`router.ts` | Playwright 27 visits 截图 `docs/acceptance/jinfengming/realrun/shots/` |
| A07 后端 | 12 Controller / 11 Service / 9 Entity / 9 Mapper | JUnit 8/8、API 验收 38/38 |
| A08 版本管理 | 版本号 `0.1.0`（pom/package/healthz），本地启动与回滚说明 | 本 README §2 |
| A09 日志规范 | `TraceIdFilter` 注入 traceId；业务审计写 `audit_logs`；控制台日志模式 | 审计日志页、`/api/audit-logs` |
| A10 安全质量 | RBAC（admin/staff/athlete）、IDOR 校验、口令 BCrypt、PII 掩码、参数校验、错误码表 | JUnit + API 越权用例 |
| A11 文档对齐 | 本 README + 验收证据链 | `docs/acceptance/jinfengming/` |
| A12 变更感知 | 工坊侧闭环（非本生成项目范围） | 见工坊报告 |
| A13 反馈迭代 | 工坊侧闭环（非本生成项目范围） | 见工坊报告 |

## 5. 验证结果（2026-12-29）

- JUnit：**8/8**（`ApplicationSmokeTest` 2 + `MasksTest` 6）
- API 验收：**38/38**（`tools/acceptance_api.py` → `tools/acceptance-api.json`）
- 浏览器验收（Playwright + Edge）：**27 visits / 0 issues**，32 张截图在 `docs/acceptance/jinfengming/realrun/shots/`
- 前端构建：`npm run build` 通过（`vue-tsc --noEmit` + Vite）
- 真实生成：DeepSeek `deepseek-chat` 逐条执行 A01–A13（见 `docs/acceptance/jinfengming/realrun/phase1-usage.json`：prompt 1,007,102 / completion 168,733 / cached 812,928）

## 6. 已知缺口（真实产物暴露，已写入报告）

1. **表数量**：A05 实际落 9 张表（7 核心 + `audit_logs` + `point_rules`）；任务约束写 7 张。A07 §0 又写「`point_rules` 不建表」，与 A05 矛盾。
2. **A05 种子与状态机冲突**：种子中赛事 1 为 `open`（报名中）却已有成绩与榜单；后端仅限制「录入/重算」必须在 `ongoing/finished`，读取放行。
3. **接口契约偏差**：A06 初稿用 `/api/universities`、把列表当数组；A07 用 `/api/colleges`、`PageData`；已由 A07 裁决并回灌 A06 提示词。A07 文档写 `PUT /users/{id}/password`，实现与前端统一为 `POST /users/{id}/reset-password`；`Idempotency-Key` 文档写必须、实现按可选处理；`/api/healthz` 形状与 A06 自查命令不完全一致。
4. **A04 与 A05 口径**：A04 图纸按 7 实体绘制，A05 落 9 表（2 张辅助表未进 ER）。
5. **测试边界**：JUnit/API/UI 验收脚本由同一模型生成并由模型自测，不等同独立第三方评审；未做生产级压力/并发/安全渗透测试。
6. **前端测试脚本**：`package.json` 的 `test:e2e` 指向的 `e2e/smoke.mjs` 暂缺；浏览器验收由 `tools/verify_ui.cjs` 承担。
7. **MySQL 环境**：数据库为本机 Docker 容器（端口 3307，root 口令仅本地实验用）；生产部署前需替换凭据、补齐迁移与备份策略。

更完整的「真实产物 vs 提示词」偏差清单、工坊侧改动与回归见本目录 [`REALRUN-REPORT.md`](REALRUN-REPORT.md) 与仓库根 [`docs/acceptance/jinfengming/REPORT.md`](../../docs/acceptance/jinfengming/REPORT.md)（路径均相对仓库根 `zhicheng-prompt-workshop/`）。
