# A09 日志规范基线 · 基于 Spring Boot + Vue 的高校乒乓球赛事管理系统

> 指纹 `ZC-2608 / A09 / 774c9832` ｜ 标准档 ｜ 上游：A01 脱敏预检基线（`ZC-2608 / A01 / a0ea8254`）、A02 需求立项基线（`ZC-2608 / A02 / 4079ea40`）、A05 数据库设计基线（`ZC-2608 / A05 / f72054fa`）、A06 前端开发基线（`ZC-2608 / A06 / cf4dbe1a`）、A07 后端开发基线（`ZC-2608 / A07 / 28bf0ba6`）、A08 版本管理基线（`ZC-2608 / A08 / e90b4638`）
> 唯一事实来源：第 2 节项目上下文 + 上游产物；缺失信息标 `[假设]` 并列入第 9 节待确认。
> 标注约定：`[SE-MAINT]` 运行维护、`[SE-TEST]` 测试验证、`[PM-RISK]` 风险管理、`[SEC]` 安全合规、`[TRACE]` 全链路追溯、`[STACK]` 技术栈适配、`[LOG-SPEC]` 字段标准、`[EVENT]` 埋点、`[MASK-LOG]` 脱敏采样、`[DB-LOG]` 慢查询审计、`[ALERT]` 告警、`[RUNBOOK]` 排障。

---

## 0. 口径与裁决

| 项 | 裁决 | 依据 |
| --- | --- | --- |
| 服务名 | `zc-2608-api`（Spring Boot 后端）、`zc-2608-web`（Vue 前端） | 第 1 节；`[STACK]` |
| 部署形态 | 本机单机进程：`mvn spring-boot:run` 或 `java -jar target/*.jar`（默认 8080），仅监听 `127.0.0.1`；**无 Nginx、无容器、无云服务、无日志平台/代理** | 第 2 节、第 6 节；`[STACK]` |
| 日志落盘 | 后端 Logback 写本地文件 `logs/zc-2608-api.log`（滚动）；前端不落盘，仅 `console` + 上报后端 `/api/logs/fe`（`[假设]` ASM-A09-01，见第 9 节） | 第 6 节「不引入未声明日志平台」；`[STACK]` |
| 日志格式 | 单行 JSON（JSON Lines），UTF-8，时间 ISO 8601 带时区（`+08:00`） | 第 6 节；`[LOG-SPEC]` |
| traceId 生成 | 后端 `TraceIdFilter` 生成/透传 `X-Trace-Id`；前端 `http.ts` 为每次请求生成 `X-Trace-Id`（`crypto.randomUUID()`），响应回写 `traceId` 与统一响应体一致 | A06 第 4 节、A07 第 0 节；`[TRACE]` |
| 表名/字段 | 以 A05 为准：`universities`/`users`/`events`/`registrations`/`match_results`/`rankings`/`announcements`/`audit_logs`/`point_rules` | A05 第 0 节 |
| 角色 | `admin`/`staff`/`athlete`；评阅教师只读验收角色不建业务账号 | A02、A06、A07 |
| 密钥 | `DB_PASSWORD`、`APP_SESSION_SECRET`、`APP_PII_AES_KEY`、`APP_PII_HMAC_KEY` 全部环境变量读取，**日志零明文** | A07 第 0 节；`[SEC]` |
| 新增依赖 | **无**（仅使用 Spring Boot 自带 Logback + Micrometer 可选；不引入 ELK/Loki/Sentry/Prometheus 等外部平台） | 第 6 节；`[STACK]` |
| 告警通道 | 本机无外部通知服务：告警写 `logs/zc-2608-alert.log` + 控制台 `ERROR` 输出 + 工作台「系统告警」只读页（`[假设]` ASM-A09-02） | 第 6 节；`[PM-RISK]` |

---

## 1. `LOG-SPEC` 日志级别与字段标准 `[LOG-SPEC][SE-MAINT][TRACE]`

### 1.1 级别定义与用途

| 级别 | 用途 | 典型场景 | 采样 | 保留 |
| --- | --- | --- | --- | --- |
| `DEBUG` | 开发/排障细节，生产默认关闭（`logging.level.root=INFO`） | SQL 参数、缓存命中、分支判断、前端组件生命周期 | 关闭（仅本地排障临时开启） | 7 天（开启时） |
| `INFO` | 正常业务与请求生命周期 | 请求进入/完成、业务事件成功、启动/关闭、定时任务 | 10%–20%（见 3.2） | 30 天 |
| `WARN` | 可恢复异常、降级、接近阈值 | 参数校验失败、登录失败、慢查询、锁等待、重试 | 100% | 90 天 |
| `ERROR` | 业务失败、未捕获异常、依赖失败 | 接口 5xx、数据库异常、审计写入失败、导出失败 | 100% | 180 天 |
| `FATAL` | 进程无法继续 | 启动失败（端口占用/DB 连接失败）、关键配置缺失 | 100% | 180 天 + 控制台 |

> 级别使用纪律：`ERROR` 必须带 `errorCode` 与 `traceId`；禁止用 `ERROR` 记录业务校验失败（用 `WARN`）；禁止在循环内打 `INFO` 全量日志。`[SE-MAINT]`

### 1.2 JSON 必填与可选字段

| 字段 | 类型 | 必填 | 说明 | 示例 |
| --- | --- | --- | --- | --- |
| `ts` | string | 是 | ISO 8601 带时区 | `2026-12-28T22:15:00.123+08:00` |
| `level` | string | 是 | `DEBUG/INFO/WARN/ERROR/FATAL` | `INFO` |
| `service` | string | 是 | `zc-2608-api` / `zc-2608-web` | `zc-2608-api` |
| `module` | string | 是 | 业务模块：`auth`/`university`/`user`/`event`/`registration`/`score`/`ranking`/`announcement`/`stats`/`audit`/`system` | `university` |
| `traceId` | string | 是 | 全链路追踪 ID（UUID） | `3f2a9c1e-7b4d-4a6e-9c2f-1a2b3c4d5e6f` |
| `requestId` | string | 是 | 单次请求 ID（后端生成，前端透传） | `req-7c1d2e3f` |
| `errorCode` | string | 是 | 成功为 `0`，失败为 A07 第 2.3 节错误码 | `0` / `E-AUTH-401` |
| `durationMs` | number | 是 | 耗时（毫秒）；非请求类事件填 `0` | `42` |
| `userId` | string | 否 | 脱敏用户标识（`u***01`），禁止明文账号 | `u***01` |
| `role` | string | 否 | `admin`/`staff`/`athlete`/`anonymous` | `admin` |
| `action` | string | 否 | 业务动作名（见第 2 节事件名） | `university.create` |
| `result` | string | 否 | `success`/`fail`/`deny` | `success` |
| `extra` | object | 否 | 扩展字段，仅允许白名单键（见 3.4） | `{"itemId":"U004","userId":"u***01"}` |

> `extra` 白名单键：`itemId`、`userId`、`eventId`、`registrationId`、`matchResultId`、`rankingId`、`announcementId`、`universityId`、`page`、`httpMethod`、`httpPath`、`httpStatus`、`clientIp`（仅 `127.0.0.1` 或掩码）、`sqlCostMs`、`rowCount`、`ruleVersion`。**禁止** `password`、`token`、`authorization`、`cookie`、`session`、`apiKey`、`secret`、`phone`、`email`、`idCard`、`studentNo` 等键。`[SEC]`

### 1.3 示例（2 行，虚构脱敏）

```json
{"ts":"2026-12-28T22:15:00.123+08:00","level":"INFO","service":"zc-2608-api","module":"university","traceId":"3f2a9c1e-7b4d-4a6e-9c2f-1a2b3c4d5e6f","requestId":"req-7c1d2e3f","errorCode":"0","durationMs":42,"userId":"u***01","role":"admin","action":"university.create","result":"success","extra":{"itemId":"U004","universityId":"U004","httpMethod":"POST","httpPath":"/api/universities","httpStatus":200}}
{"ts":"2026-12-28T22:15:01.456+08:00","level":"ERROR","service":"zc-2608-api","module":"score","traceId":"9a8b7c6d-5e4f-4a3b-8c2d-1e2f3a4b5c6d","requestId":"req-8d2e3f4a","errorCode":"E-SCORE-500","durationMs":318,"userId":"u***02","role":"staff","action":"score.create","result":"fail","extra":{"eventId":"E-2026-001","matchResultId":"M-0001","httpMethod":"POST","httpPath":"/api/match-results","httpStatus":500,"sqlCostMs":210}}
```

> 说明：示例中 `userId` 为掩码值，`clientIp` 未出现（本机场景可省略或写 `127.0.0.1`）；`errorCode` 与 A07 第 2.3 节对齐（`E-SCORE-500` 为 `[假设]` 示例码，最终以 A07 错误码表为准）。`[TRACE][SEC]`

---

## 2. `EVENT` 前后端埋点清单 `[EVENT][TRACE][SEC]`

### 2.1 `[LOG-FE]` 前端埋点（`zc-2608-web`）

> 上报方式：`src/utils/logger.ts` 统一封装，`console` 输出 + `POST /api/logs/fe`（`[假设]` ASM-A09-01）；每条带 `traceId`（与当前请求一致）与 `requestId`。前端**不落盘**，由后端统一落盘与保留。`[STACK]`

| 事件名 | 级别 | 触发 | 字段（除必填外） | 保留期 |
| --- | --- | --- | --- | --- |
| `fe.page.view` | INFO | 路由 `afterEach` 页面曝光 | `action=page.view`、`extra.page`、`extra.httpPath`、`role` | 30 天 |
| `fe.click` | INFO | 关键按钮点击（新增/保存/提交/导出/删除） | `action=click`、`extra.itemId`、`extra.page` | 30 天 |
| `fe.form.submit` | INFO | 表单提交前校验通过 | `action=form.submit`、`extra.page`、`result=success/fail` | 30 天 |
| `fe.api.fail` | WARN | `http.ts` 捕获非 2xx 或 `code!=0` | `action=api.fail`、`errorCode`、`extra.httpStatus`、`extra.httpPath`、`durationMs` | 90 天 |
| `fe.js.error` | ERROR | `window.onerror` / `unhandledrejection` | `action=js.error`、`errorCode=E-FE-JS`、`extra.page` | 180 天 |
| `fe.error.boundary` | ERROR | Vue `errorCaptured` / 错误边界组件 | `action=error.boundary`、`errorCode=E-FE-BOUNDARY`、`extra.page` | 180 天 |

> 前端埋点**禁止**携带表单字段值、令牌、Cookie、完整 PII；仅允许页面路径、按钮标识、错误码、耗时。`[SEC]`

### 2.2 `[LOG-BE]` 后端埋点（`zc-2608-api`）

| 事件名 | 级别 | 触发 | 字段（除必填外） | 保留期 |
| --- | --- | --- | --- | --- |
| `http.request` | INFO | `TraceIdFilter` 请求进入/完成 | `action=http.request`、`extra.httpMethod`、`extra.httpPath`、`extra.httpStatus`、`durationMs` | 30 天（采样 10%–20%） |
| `auth.login` | INFO/WARN | 登录成功 INFO / 失败 WARN | `action=auth.login`、`result`、`errorCode`、`userId`（掩码） | 90 天 |
| `auth.logout` | INFO | 退出登录 | `action=auth.logout`、`userId` | 30 天 |
| `auth.deny` | WARN | 权限校验失败（越权） | `action=auth.deny`、`errorCode=E-AUTH-403`、`extra.httpPath` | 180 天 |
| `university.create` | INFO | 高校创建成功 | `action=university.create`、`extra.universityId`、`result=success` | 30 天 |
| `university.update` | INFO | 高校修改 | `action=university.update`、`extra.universityId` | 30 天 |
| `university.status.change` | WARN | 高校状态流转（启用/停用） | `action=university.status.change`、`extra.universityId`、`result` | 180 天 |
| `university.export` | INFO | 高校数据导出 | `action=university.export`、`extra.rowCount`、`result` | 180 天 |
| `user.create` | INFO | 用户创建成功 | `action=user.create`、`extra.userId`（掩码）、`role` | 30 天 |
| `user.update` | INFO | 用户修改 | `action=user.update`、`extra.userId` | 30 天 |
| `user.status.change` | WARN | 用户状态流转（启用/停用/锁定） | `action=user.status.change`、`extra.userId`、`result` | 180 天 |
| `user.export` | INFO | 用户数据导出（脱敏） | `action=user.export`、`extra.rowCount`、`result` | 180 天 |
| `event.create` / `event.update` | INFO | 赛事创建/修改 | `action=event.*`、`extra.eventId` | 30 天 |
| `registration.create` / `registration.update` | INFO | 报名创建/修改 | `action=registration.*`、`extra.registrationId`、`extra.eventId` | 30 天 |
| `score.create` / `score.update` | INFO | 成绩录入/修改 | `action=score.*`、`extra.matchResultId`、`extra.eventId` | 30 天 |
| `ranking.recalc` | INFO | 积分排名重算 | `action=ranking.recalc`、`extra.eventId`、`extra.ruleVersion`、`durationMs` | 90 天 |
| `announcement.publish` | INFO | 公告发布 | `action=announcement.publish`、`extra.announcementId` | 30 天 |
| `stats.query` | INFO | 统计查询 | `action=stats.query`、`durationMs` | 30 天 |
| `audit.write.fail` | ERROR | 审计写入失败 | `action=audit.write.fail`、`errorCode=E-AUDIT-500` | 180 天 |
| `system.error` | ERROR | 未捕获异常/全局异常处理器 | `action=system.error`、`errorCode`、`extra.httpPath` | 180 天 |
| `system.startup` / `system.shutdown` | INFO/FATAL | 启动成功 INFO / 启动失败 FATAL | `action=system.*`、`errorCode` | 180 天 |

> 业务事件与审计事件**双写**：业务事件进应用日志（可采样），审计事件进 `audit_logs` 表（不采样、只追加，见第 4 节）。`[SEC][TRACE]`

### 2.3 traceId 前后端贯通

```
浏览器 http.ts 生成 X-Trace-Id
   → 请求头 X-Trace-Id: <uuid>
   → 后端 TraceIdFilter 读取/生成，写入 MDC(traceId, requestId)
   → 统一响应体 {code,message,data,traceId} 回写
   → 前端 logger 使用响应 traceId 上报 fe.* 事件
   → 后端日志 / audit_logs.trace_id / 告警 / A08 回滚记录 全部引用同一 traceId
```

> 若请求头缺失 `X-Trace-Id`，后端生成并在响应头 `X-Trace-Id` 返回；`requestId` 由后端每次请求生成，前端不生成。`[TRACE]`

---

## 3. `MASK-LOG` 脱敏、采样与保留 `[MASK-LOG][SEC][SE-MAINT]`

### 3.1 禁止落日志清单（硬红线）

| 类别 | 禁止字段/内容 | 处理 |
| --- | --- | --- |
| 凭据 | `password`、`passwd`、`pwd`、`token`、`accessToken`、`refreshToken`、`Authorization`、`Bearer`、`Cookie`、`Set-Cookie`、`JSESSIONID`、`session`、`apiKey`、`secret`、`APP_SESSION_SECRET`、`APP_PII_AES_KEY`、`APP_PII_HMAC_KEY`、`DB_PASSWORD` | 日志框架 `MaskingConverter` 正则替换为 `***`；请求/响应体白名单过滤；异常栈不打印请求体 |
| PII | 完整姓名、手机号、邮箱、学号、身份证号 | 仅允许掩码：姓名 `王**`、手机 `138****8000`、邮箱 `li***@example.edu.cn`、学号 `20****01`；禁止原文 |
| 会话 | 会话令牌、登录后 `Authorization` 头 | 不记录；`http.request` 仅记录方法/路径/状态/耗时 |
| 数据库 | 连接串、口令、SQL 参数中的 PII | 慢查询日志仅记录 SQL 模板与耗时，参数脱敏 |

> 实现落点：`logback-spring.xml` 注册 `MaskingConverter`（正则：`(?i)(password|token|authorization|cookie|secret|apiKey)\s*[:=]\s*\S+` → `$1=***`；手机号 `1[3-9]\d{9}` → 前3后4掩码；邮箱 `([\w.]+)@([\w.]+)` → 首2字符+`***@`+域名）。`[SEC]`

### 3.2 采样策略

| 级别/类型 | 采样率 | 说明 |
| --- | --- | --- |
| `DEBUG` | 0%（默认关闭） | 仅本地排障临时开启，不落生产文件 |
| `INFO`（`http.request`、`fe.page.view`、`fe.click`） | 10%–20%（`[假设]` 取 15%） | 按 `traceId` 哈希取模，保证同一 trace 一致采样 |
| `INFO`（业务事件 `*.create/update/publish`） | 100% | 业务关键动作不采样 |
| `WARN` | 100% | 不采样 |
| `ERROR` / `FATAL` | 100% | 不采样 |
| 审计事件（`audit_logs`） | **不采样** | 全量写入，只追加 |
| 告警事件（`zc-2608-alert.log`） | 100% | 不采样 |

> 采样实现：`SamplingFilter` 对 `INFO` 且 `action` 属于高频类（`http.request`/`fe.page.view`/`fe.click`）按 `Math.abs(traceId.hashCode()) % 100 < 15` 放行；其余 `INFO` 全量。`[SE-MAINT]`

### 3.3 轮转与保留

| 文件 | 轮转策略 | 保留 | 访问控制 |
| --- | --- | --- | --- |
| `logs/zc-2608-api.log` | 按天 + 按大小（100MB）滚动，`maxHistory=180`，`totalSizeCap=2GB` | INFO 30 天 / WARN 90 天 / ERROR 180 天（按级别分文件：`api-info.log`、`api-warn.log`、`api-error.log`） | 仅本机运行用户可读（`chmod 600`），目录 `chmod 700` |
| `logs/zc-2608-alert.log` | 按天滚动，`maxHistory=180` | 180 天 | 同上 |
| `logs/zc-2608-fe.log` | 按天滚动，`maxHistory=90` | 90 天 | 同上 |
| `audit_logs` 表 | 数据库表，按 `created_at` 分区/归档（`[假设]` 单表 + 定期归档脚本） | ≥180 天 | 仅 `admin` 可查；应用账号仅 `INSERT`/`SELECT`，无 `UPDATE`/`DELETE` 权限 |

> 保留期与 A01 第 1 节「审计日志 L2」、A05 `audit_logs` 表一致；日志文件保留 ≥30 天满足第 4 节要求，ERROR/审计 ≥180 天。`[SEC][SE-MAINT]`

### 3.4 请求/响应体字段白名单

| 方向 | 允许记录字段 | 禁止记录 |
| --- | --- | --- |
| 请求体 | `username`（掩码）、`role`、`universityId`、`eventId`、`registrationId`、`matchResultId`、`announcementId`、`page`、`size`、`keyword`（仅长度） | `password`、`token`、`phone`、`email`、`studentNo`、`idCard`、任意 `*_masked` 原文 |
| 响应体 | `code`、`message`（错误码文案）、`traceId`、`data.total`、`data.page` | `data` 中的 PII 字段、令牌、会话信息 |
| 请求头 | `X-Trace-Id`、`X-Request-Id`、`User-Agent`（截断 100 字符） | `Authorization`、`Cookie`、`Set-Cookie` |

> 实现：`RequestLoggingFilter` 仅记录白名单字段；`@JsonIgnore`/`@JsonProperty(access=WRITE_ONLY)` 保护敏感字段；日志序列化使用 `ObjectMapper` 白名单视图。`[SEC]`

---

## 4. `DB-LOG` 慢查询与审计 `[DB-LOG][SE-MAINT][SEC][TRACE]`

### 4.1 慢查询阈值与定位

| 项 | 阈值/规则 | 定位手段 |
| --- | --- | --- |
| 慢 SQL | `> 200ms`（`[假设]` 与第 4 节一致） | MySQL `slow_query_log=ON`，`long_query_time=0.2`，`slow_query_log_file=logs/mysql-slow.log`；应用侧 MyBatis-Plus 拦截器记录 `sqlCostMs` |
| 锁等待 | `innodb_lock_wait_timeout=10`（秒）；等待 `> 5s` 记 WARN | `SHOW ENGINE INNODB STATUS`、`performance_schema.data_lock_waits` |
| 慢查询复核 | 每条慢 SQL 执行 `EXPLAIN` 复核索引；未命中索引记 `WARN` 并附 `extra.sqlCostMs` | `EXPLAIN SELECT ...`；索引清单见 A05 |
| 慢查询日志字段 | `ts`、`level=WARN`、`module`、`traceId`、`requestId`、`durationMs`、`extra.sqlCostMs`、`extra.rowCount`、`extra.httpPath` | 与 `http.request` 通过 `traceId` 关联 |

> 慢查询日志**不记录 SQL 参数原文**，仅记录 SQL 模板（`?` 占位）与耗时；参数中的 PII 不落盘。`[SEC]`

### 4.2 审计事件清单（写入 `audit_logs` 表，只追加）

| 审计事件 | 触发 | 操作者 | 对象 | 前后摘要 | 结果 | traceId |
| --- | --- | --- | --- | --- | --- | --- |
| `AUDIT-LOGIN` | 登录成功/失败 | `userId`（掩码） | `users` | 无 | `success`/`fail` | 是 |
| `AUDIT-LOGOUT` | 退出登录 | `userId` | `users` | 无 | `success` | 是 |
| `AUDIT-AUTH-DENY` | 越权访问 | `userId` | 请求路径 | 无 | `deny` | 是 |
| `AUDIT-UNIV-STATUS` | 高校状态变更 | `userId` | `universities.id` | `{before:{status},after:{status}}` | `success`/`fail` | 是 |
| `AUDIT-USER-STATUS` | 用户状态变更 | `userId` | `users.id` | `{before:{status},after:{status}}` | `success`/`fail` | 是 |
| `AUDIT-EXPORT` | 高校/用户/成绩导出 | `userId` | 导出类型 + 行数 | `{type,rowCount}` | `success`/`fail` | 是 |
| `AUDIT-ADMIN-OP` | 后台管理操作（规则配置、重算、公告发布） | `userId` | 对象 ID | `{action,itemId}` | `success`/`fail` | 是 |

> 审计表字段（对齐 A05 `audit_logs`）：`id`、`operator_id`、`operator_role`、`action`、`target_type`、`target_id`、`before_summary`、`after_summary`、`result`、`trace_id`、`request_id`、`created_at`。`before_summary`/`after_summary` 仅存脱敏摘要（状态、ID、行数），**不存 PII 原文**。`[SEC][TRACE]`

### 4.3 审计只追加与防篡改

| 措施 | 实现 |
| --- | --- |
| 只追加 | 应用数据库账号对 `audit_logs` 仅授予 `INSERT`、`SELECT`；**无 `UPDATE`/`DELETE`**；禁止应用层提供修改/删除接口 |
| 防篡改 | 每条记录写 `prev_hash` + `record_hash`（`SHA-256(prev_hash + 规范化字段)`），形成哈希链；`admin` 查询时可校验链完整性（`[假设]` ASM-A09-03） |
| 保留期 | ≥180 天；到期归档到 `logs/audit-archive/`（只读），不物理删除 |
| 访问控制 | 仅 `admin` 可查审计；查询本身记 `AUDIT-ADMIN-OP`；导出审计需二次确认 |
| 写入失败 | 记 `ERROR` `audit.write.fail` + 告警 `ALERT-08`；业务操作回滚（`[假设]` 强一致要求，见第 9 节） |

> 防篡改哈希链为 `[假设]` 增强项；若课程要求简化，可退化为「只追加 + 数据库账号权限 + 定期备份校验」，但**不得**允许 `UPDATE`/`DELETE`。`[SEC]`

---

## 5. `ALERT` 告警阈值表 `[ALERT][PM-RISK][SE-MAINT]`

> 告警输出：`logs/zc-2608-alert.log`（JSON）+ 控制台 `ERROR` + 工作台「系统告警」只读页（`[假设]` ASM-A09-02）；无外部通知服务。告警记录带 `traceId`、`metric`、`threshold`、`window`、`level`、`action`。`[TRACE]`

| ALERT-ID | 指标 | 阈值 | 窗口 | 级别 | 通知 | 处置（可执行） |
| --- | --- | --- | --- | --- | --- | --- |
| `ALERT-01` | 5xx 错误率 | `> 1%` | 5 分钟 | ERROR | 告警日志 + 控制台 + 工作台 | 查 `api-error.log` 按 `errorCode` 聚合；定位 `traceId`；若为发布引入，触发 A08 回滚（见 RUNBOOK-04） |
| `ALERT-02` | 接口 P95 延迟 | `> 800ms` | 5 分钟 | WARN | 告警日志 + 工作台 | 查 `http.request` 慢请求；关联 `sqlCostMs`；`EXPLAIN` 复核索引；必要时限流/降级 |
| `ALERT-03` | 单接口 5xx | 连续 `≥3` 次 | 1 分钟 | ERROR | 告警日志 + 控制台 | 查该接口 `traceId` 与异常栈；检查 DB 连接；修复后验证 |
| `ALERT-04` | 锁等待 | `> 5s` 或 `innodb_lock_wait_timeout` 触发 | 1 分钟 | WARN | 告警日志 | `SHOW ENGINE INNODB STATUS`；查长事务；终止阻塞会话（需备份/确认） |
| `ALERT-05` | 登录失败 | 同一账号 `≥5` 次 / 5 分钟 或 全局 `≥20` 次 / 5 分钟 | 5 分钟 | WARN | 告警日志 + 工作台 | 查 `auth.login` 失败 `traceId`；临时锁定账号；核查是否越权探测（联动 A10） |
| `ALERT-06` | 慢查询数 | `> 10` 条 / 5 分钟 | 5 分钟 | WARN | 告警日志 | 查 `mysql-slow.log`；`EXPLAIN` 复核；补索引或优化 SQL |
| `ALERT-07` | 审计写入失败 | `≥1` 次 | 1 分钟 | ERROR | 告警日志 + 控制台 | 查 `audit.write.fail`；检查 DB 权限/磁盘；恢复后补写并校验哈希链 |
| `ALERT-08` | 磁盘/日志增长 | 日志目录 `> 80%` 或单文件 `> 100MB` 未轮转 | 5 分钟 | WARN | 告警日志 | 检查轮转配置；清理过期日志（保留期内不删）；扩容或归档 |
| `ALERT-09` | 应用启动失败 | `FATAL` 事件 | 即时 | FATAL | 控制台 + 告警日志 | 查端口占用/DB 连接/环境变量；修复后重启；记录 A08 回滚点 |

> 降噪：同一 `ALERT-ID` + 同一 `module` 在 10 分钟内只记 1 条告警日志（计数汇总到 `extra.suppressedCount`）；`WARN` 连续 3 个窗口未恢复升级为 `ERROR`；`ERROR` 持续 15 分钟未恢复升级为 `FATAL` 并触发 A08 回滚评估。`[PM-RISK]`

---

## 6. `RUNBOOK` 排障手册 `[RUNBOOK][SE-MAINT][PM-RISK][TRACE]`

### RUNBOOK-01 核心流程失败（登录/报名/成绩录入）

| 项 | 内容 |
| --- | --- |
| 现象 | 用户反馈登录失败、报名提交失败、成绩录入 500；工作台告警 `ALERT-01/03` |
| 定位 | ① 取用户提供的 `traceId`（响应体 `traceId`）② `grep <traceId> logs/zc-2608-api.log` ③ 查 `api-error.log` 中 `errorCode` ④ 查 `audit_logs` 同 `trace_id` ⑤ 查 `http.request` 的 `httpStatus`/`durationMs` |
| 止血 | 若为单接口 5xx：回滚最近发布（A08 回滚点）或临时关闭该功能入口；若为 DB 连接失败：检查 MySQL 进程与 `DB_PASSWORD` 环境变量；若为数据问题：用备份恢复受影响表（先备份） |
| 恢复 | 修复后重放该 `traceId` 对应操作；确认 `result=success`；检查 `audit_logs` 写入成功 |
| 验证 | 执行对应测试用例（TC-LOG-01/02）；确认 5xx 率回落 `<1%`；P95 `<800ms` |
| 复盘 | 记录 `traceId`、根因、修复提交、是否触发回滚；更新 A08 发布记录与 A10 安全事件（若涉及越权） |
| 回滚触发 | 发布后 30 分钟内 5xx 率 `>1%` 或核心流程连续失败 `≥3` 次 → 按 A08 回滚到上一 tag；回滚后核对日志/告警同步清单 |

### RUNBOOK-02 慢查询 / 锁等待

| 项 | 内容 |
| --- | --- |
| 现象 | 接口 P95 `>800ms`（`ALERT-02`）；慢查询数 `>10/5min`（`ALERT-06`）；锁等待 `>5s`（`ALERT-04`） |
| 定位 | ① 查 `logs/mysql-slow.log` 与 `api-warn.log` 中 `sqlCostMs` ② 按 `traceId` 关联 `http.request` ③ 对慢 SQL 执行 `EXPLAIN` 复核索引（对照 A05 索引清单）④ `SHOW ENGINE INNODB STATUS` / `performance_schema.data_lock_waits` 查阻塞事务 |
| 止血 | 慢 SQL：临时加索引（走 A05 迁移脚本 `V<版本>__add_index.sql`，可回滚 `U<版本>__drop_index.sql`）或限流；锁等待：定位长事务，确认后 `KILL <session_id>`（先记录 `traceId` 与 SQL） |
| 恢复 | 重跑 `EXPLAIN` 确认命中索引；观察 P95 回落 `<800ms`；锁等待消失 |
| 验证 | 执行 TC-LOG-06 慢查询识别用例；确认 `ALERT-02/04/06` 恢复 |
| 复盘 | 记录慢 SQL 模板、索引变更、锁等待根因；更新 A05 索引建议 |
| 回滚触发 | 加索引导致写入性能下降或锁表超时 → 执行 `U<版本>__drop_index.sql` 回滚；若为发布引入的 SQL 变更 → A08 回滚 |

### RUNBOOK-03 登录失败 / 越权

| 项 | 内容 |
| --- | --- |
| 现象 | 登录失败告警 `ALERT-05`；`auth.deny` 增多；用户反馈无法登录或看到越权数据 |
| 定位 | ① 查 `auth.login` 失败日志（`result=fail`、`errorCode`）② 查 `auth.deny` 的 `userId`/`role`/`httpPath` ③ 查 `audit_logs` 中 `AUDIT-LOGIN`/`AUDIT-AUTH-DENY` ④ 核对 `traceId` 与请求来源（本机 `127.0.0.1`） |
| 止血 | 同一账号 `≥5` 次失败：临时锁定该账号（`users.status=locked`，走审计 `AUDIT-USER-STATUS`）；越权：确认角色权限配置，必要时回滚权限变更；若疑似令牌泄露：清空内存会话（重启进程，`[假设]` 会话不落库） |
| 恢复 | 解锁账号；修复权限配置；确认 `auth.deny` 回落 |
| 验证 | 执行 TC-LOG-03 脱敏断言与 TC-LOG-07 越权审计用例；确认登录成功且无越权 |
| 复盘 | 记录失败账号（掩码）、越权路径、是否需 A10 安全事件上报；检查日志中无明文口令/令牌 |
| 回滚触发 | 权限变更导致正常用户被拒 → 回滚权限配置（A08 回滚点）；会话异常 → 重启进程并通知用户重新登录 |

### RUNBOOK-04 回滚联动（A08）

| 项 | 内容 |
| --- | --- |
| 现象 | 发布后 `ALERT-01/03/09` 触发；核心流程失败；审计写入失败 `ALERT-07` |
| 定位 | ① 取 A08 发布记录中的版本号/tag/回滚点 ② 查 `system.startup` 与 `http.request` 的 `traceId` ③ 对比发布前后 `errorCode` 分布 ④ 查 `audit_logs` 是否连续 |
| 止血 | 按 A08 回滚流程：`git checkout <上一tag>` → `mvn clean package` → 重启 `java -jar target/*.jar`；数据库变更按 A05 `U<版本>__*.sql` 回滚（先备份） |
| 恢复 | 重启后确认 `system.startup` INFO；核心流程冒烟通过；`ALERT-01` 恢复 |
| 验证 | 执行 TC-LOG-08 告警触发/恢复与 TC-LOG-09 回滚演练；核对日志/告警/审计 `traceId` 贯通 |
| 复盘 | 记录回滚原因、影响范围、回滚耗时；更新 A08 发布检查清单（日志与告警同步项） |
| 回滚触发 | 5xx 率 `>1%`（5 分钟）或 P95 `>800ms` 持续 15 分钟或 `FATAL` 启动失败 → 立即回滚；回滚后 10 分钟内未恢复 → 升级至人工排查并冻结发布 |

### RUNBOOK-05 审计写入失败 / 防篡改校验失败

| 项 | 内容 |
| --- | --- |
| 现象 | `ALERT-07` 触发；`audit.write.fail` ERROR；哈希链校验失败 |
| 定位 | ① 查 `audit.write.fail` 的 `traceId` 与异常栈 ② 检查 DB 账号对 `audit_logs` 的 `INSERT` 权限 ③ 检查磁盘空间 ④ 运行哈希链校验脚本（`[假设]` ASM-A09-03） |
| 止血 | 恢复 DB 权限/磁盘；暂停相关业务写操作（`[假设]` 强一致要求）；若哈希链断裂，隔离受影响记录并保留现场 |
| 恢复 | 补写失败审计记录（从应用日志 `audit.*` 事件重建，带原 `traceId`）；重新校验哈希链 |
| 验证 | 执行 TC-LOG-05 审计只追加/防篡改用例；确认 `ALERT-07` 恢复 |
| 复盘 | 记录失败原因、补写条数、是否需 A10 安全事件；检查审计表无 `UPDATE`/`DELETE` 痕迹 |
| 回滚触发 | 审计表被误改且无法校验 → 从备份恢复 `audit_logs`（先备份当前）；回滚期间冻结审计查询 |

### RUNBOOK-06 日志磁盘增长 / 轮转失败

| 项 | 内容 |
| --- | --- |
| 现象 | `ALERT-08` 触发；日志目录 `>80%`；单文件未轮转 |
| 定位 | ① `du -sh logs/` ② 检查 `logback-spring.xml` 轮转配置 ③ 查 `api-error.log` 是否异常刷屏 |
| 止血 | 修复轮转配置并重启；清理**超出保留期**的日志（保留期内不删）；临时压缩归档 |
| 恢复 | 确认日志目录 `<80%`；轮转正常 |
| 验证 | 执行 TC-LOG-10 轮转/保留验证；确认 `ALERT-08` 恢复 |
| 复盘 | 记录增长原因（如 ERROR 刷屏）；优化日志级别或采样 |
| 回滚触发 | 清理误删保留期内日志 → 从备份恢复；轮转配置变更导致日志丢失 → 回滚 `logback-spring.xml` |

---

## 7. 测试用例 `[SE-TEST][SEC][TRACE]`

> 测试文件建议：`src/test/java/.../logging/LoggingSpecTest.java`（后端）、`src/utils/__tests__/logger.spec.ts`（前端）；命令：`mvn -Dtest=LoggingSpecTest test`、`npm run test -- logger.spec.ts`。测试数据全部虚构脱敏。`[SE-TEST]`

| TC-ID | 用例 | 步骤 | 预期 | 覆盖 |
| --- | --- | --- | --- | --- |
| `TC-LOG-01` | 字段校验 | 调用 `POST /api/universities` 创建高校 `U004`；抓取 `logs/zc-2608-api.log` 最后一行 | JSON 含 `ts/level/service/module/traceId/requestId/errorCode/durationMs`；`service=zc-2608-api`；`ts` 为 ISO 8601 带 `+08:00`；`traceId` 与响应体一致 | `[LOG-SPEC][TRACE]` |
| `TC-LOG-02` | 脱敏断言 | 登录请求携带 `password=Test@1234`、`Authorization: Bearer <虚构令牌>`；触发异常；检查日志/异常栈 | 日志中无 `Test@1234`、无 `Bearer`、无令牌原文；手机号 `138****8000` 仅掩码；`extra` 无禁止键 | `[SEC][MASK-LOG]` |
| `TC-LOG-03` | 采样验证 | 连续发起 100 次 `GET /api/universities`（INFO `http.request`）；统计落盘条数 | 落盘约 10–20 条（15% 采样）；同一 `traceId` 采样一致；`WARN/ERROR` 100% 落盘 | `[MASK-LOG][SE-MAINT]` |
| `TC-LOG-04` | 告警触发/恢复 | 注入 5xx（模拟 DB 异常）使 5 分钟内 5xx 率 `>1%`；随后恢复 | `ALERT-01` 写入 `zc-2608-alert.log`（含 `traceId`/阈值/窗口/处置）；恢复后告警停止；降噪生效（10 分钟内同告警 1 条） | `[ALERT][PM-RISK]` |
| `TC-LOG-05` | 审计只追加/防篡改 | 执行高校状态变更；尝试 `UPDATE audit_logs`；校验哈希链 | 审计记录写入成功；应用账号 `UPDATE` 被拒；哈希链校验通过；`before_summary/after_summary` 无 PII 原文 | `[SEC][DB-LOG]` |
| `TC-LOG-06` | 慢查询识别 | 执行无索引查询（`[假设]` 测试表）耗时 `>200ms` | `mysql-slow.log` 记录；应用 `WARN` 含 `sqlCostMs`；`EXPLAIN` 复核提示缺索引；`ALERT-06` 触发 | `[DB-LOG][SE-MAINT]` |
| `TC-LOG-07` | 越权审计 | `athlete` 调用 `POST /api/universities` | 返回 403；`auth.deny` WARN；`audit_logs` 记 `AUDIT-AUTH-DENY`；`traceId` 贯通 | `[SEC][TRACE]` |
| `TC-LOG-08` | 回滚演练 | 按 RUNBOOK-04 模拟发布失败并回滚 | 回滚后 `system.startup` INFO；`ALERT-01` 恢复；日志/告警/审计 `traceId` 可关联；回滚记录写入 A08 | `[PM-RISK][SE-MAINT]` |
| `TC-LOG-09` | 前端埋点 | 打开 `/colleges` 页面并点击「新增」；检查 `fe.page.view`/`fe.click` | 事件上报含 `traceId`/`requestId`/`page`；无表单值/PII；`fe.api.fail` 在 4xx/5xx 时触发 | `[LOG-FE][SEC]` |
| `TC-LOG-10` | 轮转/保留 | 检查 `logback-spring.xml` 与 `logs/` 文件 | 按天/100MB 轮转；`maxHistory=180`；INFO 30 天、WARN 90 天、ERROR 180 天；目录权限 `700`/文件 `600` | `[SE-MAINT][SEC]` |

---

## 8. 交付与联动 `[TRACE][SEC][SE-MAINT]`

| 交付物 | 内容 | 下游 |
| --- | --- | --- |
| `LOG-SPEC` | 第 1 节级别与字段标准、2 行示例 | A11 运维手册、A12 基线 |
| `EVENT` | 第 2 节前后端埋点清单、traceId 贯通 | A10 安全测试、A11、A12 |
| `MASK-LOG` | 第 3 节脱敏/采样/保留/白名单 | A10 安全审计、A11 |
| `DB-LOG` | 第 4 节慢查询/审计/防篡改 | A10、A11 |
| `ALERT` | 第 5 节 9 条告警阈值与处置 | A08 回滚联动、A11 |
| `RUNBOOK` | 第 6 节 6 场景排障 | A11 运维手册、A08 发布检查 |
| 测试用例 | 第 7 节 TC-LOG-01~10 | A10 测试矩阵 |

**与 A08 对齐**：发布/回滚检查清单增加「日志级别与告警阈值同步」「`logback-spring.xml` 变更随版本」「回滚后核对 `traceId` 贯通」三项；回滚触发条件见 RUNBOOK-04。`[PM-RISK]`
**与 A10 对齐**：审计事件、越权 `auth.deny`、登录失败、脱敏断言作为安全测试输入；审计防篡改与保留期作为合规证据。`[SEC]`
**与 A11 对齐**：第 1/3/5/6 节直接收录为运维手册「日志规范」「告警处置」「排障 Runbook」章节。`[SE-MAINT]`

---

## 9. 待确认假设

| 假设 ID | 内容 | 影响 | 确认人 |
| --- | --- | --- | --- |
| `ASM-A09-01` | 前端埋点通过 `POST /api/logs/fe` 上报后端统一落盘；若 A07 未提供该接口，则前端仅 `console` 输出、不落盘 | 前端日志保留与检索 | A07 / STK-01 |
| `ASM-A09-02` | 告警通道为本机 `zc-2608-alert.log` + 控制台 + 工作台只读页；无外部通知 | 告警触达时效 | STK-01 / STK-04 |
| `ASM-A09-03` | 审计表采用 `prev_hash` + `record_hash` 哈希链防篡改；若课程简化可退化为只追加 + 权限 + 备份校验 | 审计防篡改实现复杂度 | STK-04 |
| `ASM-A09-04` | 审计写入失败时业务操作回滚（强一致）；若允许最终一致则改为异步补写 | 业务可用性 | STK-01 |
| `ASM-A09-05` | INFO 采样率取 15%（10%–20% 区间中值）；可按演示需要调整 | 日志量 | STK-01 |
| `ASM-A09-06` | 慢查询阈值 `200ms`、锁等待 `5s`、P95 `800ms`、5xx `1%` 为课程演示基线，非生产 SLA | 告警灵敏度 | STK-04 |

---

## 交接摘要

1. **字段与追溯**：统一 JSON 日志必填 `ts/level/service/module/traceId/requestId/errorCode/durationMs`，`service` 固定 `zc-2608-api`/`zc-2608-web`；`traceId` 由前端 `X-Trace-Id` 生成、后端 `TraceIdFilter` 透传，贯通日志、审计、告警与 A08 回滚记录。`[TRACE]`
2. **埋点覆盖**：`[LOG-FE]` 6 类（页面曝光/点击/表单提交/API 失败/JS 错误/错误边界）、`[LOG-BE]` 覆盖请求日志与 `高校`/`用户` 的创建、状态流转、导出及成绩/排名/公告/审计事件，均给出级别、触发、字段与保留期。`[EVENT]`
3. **脱敏与审计**：密码/令牌/API Key/Authorization/Cookie/会话零落日志；PII 仅掩码（`138****8000`、`王**`、`li***@example.edu.cn`）；INFO 采样 15%、WARN/ERROR 100%、审计不采样；审计只追加、≥180 天、哈希链防篡改、仅 `admin` 可查。`[SEC][MASK-LOG][DB-LOG]`
4. **告警与排障**：9 条告警（5xx>1%/5min、P95>800ms、单接口 5xx、锁等待、登录失败、慢查询、审计写入失败、磁盘增长、启动失败）均带阈值/窗口/级别/处置与降噪升级；6 个 Runbook 场景含定位/止血/恢复/验证/复盘与 A08 回滚触发。`[ALERT][RUNBOOK][PM-RISK]`
5. **下游交接**：交 A10 的输入为审计事件、越权/登录失败线索、脱敏断言与 TC-LOG-01~10；交 A11 的输入为第 1/3/5/6 节（日志规范、脱敏采样、告警表、Runbook）；交 A12 的基线为事件名与字段清单；交 A08 的同步项为发布/回滚检查清单三项。待确认假设 `ASM-A09-01~06` 见第 9 节。`[TRACE][SE-MAINT]`