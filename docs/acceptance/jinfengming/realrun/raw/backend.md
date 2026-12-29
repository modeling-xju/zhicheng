# A07 后端开发基线 · 基于 Spring Boot + Vue 的高校乒乓球赛事管理系统

> 指纹 `ZC-2608 / A07 / 28bf0ba6` ｜ 标准档 ｜ 上游：A01 脱敏预检基线（`ZC-2608 / A01 / a0ea8254`）、A02 需求立项基线（`ZC-2608 / A02 / 4079ea40`）、A04 图纸生成基线（`ZC-2608 / A04 / 67ba2360`）、A05 数据库设计基线（`ZC-2608 / A05 / f72054fa`）、A06 前端开发基线（`ZC-2608 / A06 / cf4dbe1a`）
> 唯一事实来源：第 2 节项目上下文 + A01/A02/A04/A05/A06 产物；缺失信息标 `[假设]` 并列入第 12 节待确认。
> 标注约定：`[SE-HLD]` 概要设计、`[SE-DLD]` 详细设计、`[SE-CODING]` 编码实现、`[SE-TEST]` 测试验证、`[TRACE]` 全链路追溯、`[STACK]` 技术栈适配、`[SEC]` 安全合规、`[LOG-BE]` 后端日志埋点。

---

## 0. 口径与裁决

| 项 | 裁决 | 依据 |
| --- | --- | --- |
| 技术栈 | Java 17 + Spring Boot 3 + MyBatis-Plus + Maven；MySQL 8.0；本机单机进程，仅监听 `127.0.0.1:8080` | 第 2 节技术栈锁定；`[STACK]` |
| ORM 选型 | **MyBatis-Plus**（非 Spring Data JPA）；理由：A05 已给出 9 表 DDL、复合唯一索引与 `SELECT ... FOR UPDATE` 并发控制，MyBatis-Plus 对显式 SQL/锁语句控制更直接，且避免 JPA 实体映射与 `active_flag` 业务唯一索引的隐式冲突 | 第 2 节「MyBatis-Plus / Spring Data JPA」二选一；`[STACK]` |
| 表名/字段 | 以 A05 为准：`universities`/`users`/`events`/`registrations`/`match_results`/`rankings`/`announcements`/`audit_logs`/`point_rules` | A05 第 0 节表名裁决 |
| 角色 | `admin`（系统管理员）、`staff`（赛事工作人员）、`athlete`（普通用户/运动员）；评阅教师为只读验收角色，不建业务账号 | A02 STK-01~03、A04 ASM-A04-03、A06 ASM-A06-04 |
| 会话令牌 | **Bearer Token**（`Authorization: Bearer <token>`），服务端内存会话存储（`ConcurrentHashMap` + 过期清理），不落库、不入日志；理由：A06 已按 Bearer 实现 `http.ts`，且本机单机无 Redis，内存会话满足 REQ-17「退出即失效」 | A06 第 4.9 节；`[SEC]` |
| 统一响应 | `{code, message, data, traceId}`；成功 `code=0`；错误码见第 2.3 节 | A06 第 4 节；`[TRACE]` |
| 接口契约 | 以本文件第 2 节为**唯一契约**，A06 `API-01~37` 逐项在 `DIFF-API` 表态；A08/A09/A11 以本文件为准 | 第 4 节任务 1；`[TRACE]` |
| 密钥 | 数据库口令、会话签名密钥、AES/HMAC 密钥全部从环境变量读取（`DB_PASSWORD`、`APP_SESSION_SECRET`、`APP_PII_AES_KEY`、`APP_PII_HMAC_KEY`），代码/仓库/响应/日志零明文 | A01 RULE-07；`[SEC]` |
| 新增依赖 | 仅 `spring-boot-starter-web`、`spring-boot-starter-validation`、`spring-boot-starter-security`（仅用 `BCryptPasswordEncoder`，不启用默认过滤器链）、`mybatis-plus-spring-boot3-starter`、`mysql-connector-j`、`spring-boot-starter-test`、`spring-security-test`；**不引入** Redis、JWT 库、Swagger UI 运行时、Lombok 以外的代码生成器 | 第 6 节「不引入未声明依赖」；`[STACK]` |

---

## 1. `DIFF-API` 裁决表 `[SE-DLD][TRACE]`

> 逐项响应 A06 第 4 节 `API-01~37`（全部标 `[待后端确认]`）。裁决：**采纳**=路径/字段/错误码与 A06 一致；**修改**=路径或字段变化并写明影响；**新增**=A06 未列但后端必需。所有修改项已同步到第 2 节契约与 `docs/openapi.yaml`。

| A06 API-ID | A06 方法/路径 | 裁决 | 定稿方法/路径 | 变化说明与理由 | 影响（A06/A08/A11） |
| --- | --- | --- | --- | --- | --- |
| API-01 | POST `/api/auth/login` | 采纳 | POST `/api/auth/login` | 响应增加 `expiresIn`（秒）与 `traceId`；`user` 增加 `collegeId` | A06 `LoginResult` 增加 `expiresIn`；A11 文档同步 |
| API-02 | POST `/api/auth/logout` | 采纳 | POST `/api/auth/logout` | 无变化；服务端删除会话 | — |
| API-03 | GET `/api/auth/me` | 采纳 | GET `/api/auth/me` | 响应字段与 A06 一致 | — |
| API-04 | GET `/api/users` | 修改 | GET `/api/users` | 增加排序白名单 `sort`（`createdAt,username,role`）与 `order`（`asc,desc`）；`keyword` 仅匹配 `username`/`real_name_masked`，不匹配 L3 原文 | A06 列表页可传 `sort`；A11 分页章节同步 |
| API-05 | GET `/api/users/{id}` | 采纳 | GET `/api/users/{id}` | 响应仅返回 `*Masked` 字段，**不返回** `passwordHash`/`*Cipher`/`*Hash` | A06 掩码渲染一致；`[SEC]` |
| API-06 | POST `/api/users` | 修改 | POST `/api/users` | 请求 `password` 必填（8–64，含字母+数字）；响应仅返回 `id` 与掩码字段；`Idempotency-Key` 必填 | A06 表单已含 `password`；A11 幂等章节同步 |
| API-07 | PUT `/api/users/{id}` | 采纳 | PUT `/api/users/{id}` | 不允许修改 `username`/`password`（口令走独立接口，见 API-38 新增） | A06 用户编辑表单移除口令字段 |
| API-08 | PATCH `/api/users/{id}/status` | 采纳 | PATCH `/api/users/{id}/status` | 停用后该用户所有会话立即失效 | A06 提示文案一致 |
| API-09 | GET `/api/colleges` | 修改 | GET `/api/colleges` | 增加 `sort` 白名单（`name,code,createdAt`）、`order`；默认 `name asc` | A06 列表页可传 `sort` |
| API-10 | GET `/api/colleges/{id}` | 采纳 | GET `/api/colleges/{id}` | — | — |
| API-11 | POST `/api/colleges` | 采纳 | POST `/api/colleges` | `Idempotency-Key` 必填；`code` 重复返回 `40901` | A06 已传 `crypto.randomUUID()` |
| API-12 | PUT `/api/colleges/{id}` | 采纳 | PUT `/api/colleges/{id}` | — | — |
| API-13 | DELETE `/api/colleges/{id}` | 采纳 | DELETE `/api/colleges/{id}` | 被 `events`/`users` 引用返回 `42201`（业务规则不满足），非 `40901` | A06 错误处理按 `42201` 提示 |
| API-14 | GET `/api/events` | 修改 | GET `/api/events` | 增加 `sort` 白名单（`startTime,endTime,createdAt`）、`order`；默认 `startTime desc` | A06 列表页可传 `sort` |
| API-15 | GET `/api/events/{id}` | 采纳 | GET `/api/events/{id}` | — | — |
| API-16 | POST `/api/events` | 采纳 | POST `/api/events` | `Idempotency-Key` 必填；`endTime <= startTime` 返回 `42201` | A06 已传幂等键 |
| API-17 | PUT `/api/events/{id}` | 采纳 | PUT `/api/events/{id}` | 已结束赛事关键字段（`startTime/endTime/collegeId`）不可改，返回 `42201` | A06 表单禁用逻辑一致 |
| API-18 | PATCH `/api/events/{id}/status` | 采纳 | PATCH `/api/events/{id}/status` | 非法流转返回 `42201`；状态机见第 4.3 节 | A06 状态按钮按状态机显示 |
| API-19 | GET `/api/registrations` | 修改 | GET `/api/registrations` | `athlete` 角色强制 `userId=当前用户`（忽略传入值）；增加 `sort` 白名单（`createdAt,status`） | A06 无需传 `userId`；`[SEC]` |
| API-20 | POST `/api/registrations` | 采纳 | POST `/api/registrations` | `Idempotency-Key` 必填；重复有效报名返回 `40901`；赛事非 `open` 返回 `42201` | A06 已传幂等键 |
| API-21 | PATCH `/api/registrations/{id}/status` | 采纳 | PATCH `/api/registrations/{id}/status` | 取消时 `active_flag=0`；已结束赛事不可审核 | A06 状态按钮一致 |
| API-22 | GET `/api/results` | 修改 | GET `/api/results` | 增加 `sort` 白名单（`createdAt,round`）；默认 `createdAt desc` | A06 列表页可传 `sort` |
| API-23 | POST `/api/results` | 采纳 | POST `/api/results` | `Idempotency-Key` 必填；同报名同轮次重复返回 `40901`；胜负与比分不一致返回 `42201` | A06 已传幂等键 |
| API-24 | PUT `/api/results/{id}` | 采纳 | PUT `/api/results/{id}` | 修改留痕写入 `audit_logs`（`detail` 含前后值，脱敏） | A06 修改弹窗一致 |
| API-25 | DELETE `/api/results/{id}` | 采纳 | DELETE `/api/results/{id}` | 逻辑作废 `active_flag=0`，不物理删除 | A06 删除确认文案一致 |
| API-26 | GET `/api/point-rules` | 采纳 | GET `/api/point-rules` | 仅 `admin` 可访问 | — |
| API-27 | POST `/api/point-rules` | 采纳 | POST `/api/point-rules` | `version` 重复返回 `40901`；`Idempotency-Key` 必填 | A06 已传幂等键 |
| API-28 | PATCH `/api/point-rules/{id}/activate` | 采纳 | PATCH `/api/point-rules/{id}/activate` | 激活时同事务将其余版本 `is_active=0` | — |
| API-29 | POST `/api/rankings/calculate` | 采纳 | POST `/api/rankings/calculate` | `Idempotency-Key` 必填（批次号）；无成绩/无生效规则返回 `42201`；失败整体回滚 | A06 已传幂等键 |
| API-30 | GET `/api/rankings` | 修改 | GET `/api/rankings` | 增加 `sort` 白名单（`points,rankNo`）、`order`；默认 `points desc, rank_no asc`；响应含 `userNo`/`realNameMasked`/`collegeName` | A06 排名榜列增加 `collegeName` |
| API-31 | GET `/api/announcements` | 修改 | GET `/api/announcements` | 非 `admin` 强制 `status=published`（忽略传入值）；增加 `sort` 白名单（`publishedAt,createdAt`） | A06 公告列表无需传 `status`；`[SEC]` |
| API-32 | GET `/api/announcements/{id}` | 采纳 | GET `/api/announcements/{id}` | 非 `admin` 访问非 `published` 公告返回 `40401`（不泄露存在性） | A06 错误提示一致 |
| API-33 | POST `/api/announcements` | 采纳 | POST `/api/announcements` | 正文含手机号/邮箱/身份证模式返回 `42201`；`Idempotency-Key` 必填 | A06 已做 PII 前端校验 |
| API-34 | PUT `/api/announcements/{id}` | 采纳 | PUT `/api/announcements/{id}` | — | — |
| API-35 | PATCH `/api/announcements/{id}/status` | 采纳 | PATCH `/api/announcements/{id}/status` | 下架后非 `admin` 不可见 | — |
| API-36 | GET `/api/statistics` | 采纳 | GET `/api/statistics` | 响应字段与 A06 一致；仅聚合值，不下钻 L3 | — |
| API-37 | GET `/api/audit-logs` | 修改 | GET `/api/audit-logs` | 增加 `sort` 白名单（`createdAt,action`）；`from`/`to` 为 ISO-8601 日期时间；仅 `admin` | A06 筛选表单一致 |
| **API-38** | — | **新增** | PUT `/api/users/{id}/password` | 管理员重置用户口令（请求 `{newPassword}`，8–64 含字母+数字）；理由：API-07 不允许改口令后需独立入口；写审计 | A06 用户管理页增加「重置口令」按钮；A11 同步 |
| **API-39** | — | **新增** | GET `/api/healthz` | 健康检查（公开，返回 `{status:'UP',timestamp}`）；理由：第 4 节任务 9 要求 | A11 运行说明；A08 发布检查 |
| **API-40** | — | **新增** | GET `/api/colleges/options` | 高校下拉选项（`id,code,name`，仅 `active`）；理由：用户/赛事/统计表单需下拉，避免前端拉全量分页 | A06 表单下拉改用此接口 |
| **API-41** | — | **新增** | GET `/api/events/{id}/registrations/options` | 指定赛事已通过报名下拉（`id,registrationNo,userNo,realNameMasked`）；理由：成绩录入需选参赛方，避免前端跨页拉取 | A06 成绩表单下拉改用此接口 |
| **API-42** | — | **新增** | GET `/api/point-rules/active` | 当前生效规则（`version,winPoints,losePoints,walkoverPoints`）；理由：排名计算与规则页需读取生效版本 | A06 规则页展示当前生效版本 |

**DIFF-API 汇总**：采纳 27 项、修改 11 项、新增 5 项（API-38~42）；无删除项。修改项集中在「排序白名单」「角色强制过滤」「错误码统一为 `42201`」「响应字段补充」，均已写入第 2 节契约与 OpenAPI 片段。`[TRACE]`

---

## 2. `API` 契约（唯一契约）`[SE-DLD][TRACE][SEC]`

### 2.1 统一响应与分页

```json
// 成功响应
{ "code": 0, "message": "OK", "data": { }, "traceId": "3f2a9c1e8b7d4a6f" }

// 错误响应
{ "code": 40901, "message": "高校代码已存在", "data": null, "traceId": "3f2a9c1e8b7d4a6f" }

// 分页响应 data
{ "list": [], "total": 0, "page": 1, "pageSize": 10 }
```

| 项 | 规则 |
| --- | --- |
| 请求头 | `Authorization: Bearer <token>`（除 `/api/auth/login`、`/api/healthz`）；`X-Trace-Id`（可选，客户端透传）；`Idempotency-Key`（写操作必填，UUID，≤64 字符） |
| 响应头 | `X-Trace-Id`（服务端生成或透传，必返） |
| 分页参数 | `page`（≥1，默认 1）、`pageSize`（1–100，默认 10）；超限返回 `40001` |
| 排序白名单 | 每资源独立白名单（见 2.2 表）；非白名单字段返回 `40001`；`order` 仅 `asc`/`desc` |
| 时间格式 | ISO-8601 `yyyy-MM-dd'T'HH:mm:ss`（无时区，本机演示统一东八区 `[假设]`） |
| 幂等 | 写操作（POST/PUT/PATCH/DELETE）携带 `Idempotency-Key`；服务端以 `(userId, method, path, key)` 为键缓存结果 24h `[假设]`；重复请求返回首次结果并置 `code=0`，`message="重复提交，已返回首次结果"`；键冲突但请求体不同返回 `40902` |
| 脱敏 | 响应中 L3 字段仅返回 `*Masked`；`passwordHash`/`*Cipher`/`*Hash` 永不返回；`traceId` 不含用户信息 |

### 2.2 资源 × 方法 × 路径 × 权限 × 幂等 × 排序白名单

| 资源 | 方法 | 路径 | 权限（角色） | 幂等键 | 排序白名单 | 对应 API-ID |
| --- | --- | --- | --- | --- | --- | --- |
| 认证 | POST | `/api/auth/login` | 公开 | 否 | — | API-01 |
| 认证 | POST | `/api/auth/logout` | A/S/T | 否 | — | API-02 |
| 认证 | GET | `/api/auth/me` | A/S/T | 否 | — | API-03 |
| 健康 | GET | `/api/healthz` | 公开 | 否 | — | API-39 |
| 用户 | GET | `/api/users` | A/S（S 只读） | 否 | `createdAt,username,role` | API-04 |
| 用户 | GET | `/api/users/{id}` | A/S | 否 | — | API-05 |
| 用户 | POST | `/api/users` | A | 是 | — | API-06 |
| 用户 | PUT | `/api/users/{id}` | A | 是 | — | API-07 |
| 用户 | PATCH | `/api/users/{id}/status` | A | 是 | — | API-08 |
| 用户 | PUT | `/api/users/{id}/password` | A | 是 | — | API-38 |
| 高校 | GET | `/api/colleges` | A/S/T | 否 | `name,code,createdAt` | API-09 |
| 高校 | GET | `/api/colleges/{id}` | A/S/T | 否 | — | API-10 |
| 高校 | GET | `/api/colleges/options` | A/S | 否 | — | API-40 |
| 高校 | POST | `/api/colleges` | A | 是 | — | API-11 |
| 高校 | PUT | `/api/colleges/{id}` | A | 是 | — | API-12 |
| 高校 | DELETE | `/api/colleges/{id}` | A | 是 | — | API-13 |
| 赛事 | GET | `/api/events` | A/S/T | 否 | `startTime,endTime,createdAt` | API-14 |
| 赛事 | GET | `/api/events/{id}` | A/S/T | 否 | — | API-15 |
| 赛事 | GET | `/api/events/{id}/registrations/options` | A/S | 否 | — | API-41 |
| 赛事 | POST | `/api/events` | A/S | 是 | — | API-16 |
| 赛事 | PUT | `/api/events/{id}` | A/S（本赛事） | 是 | — | API-17 |
| 赛事 | PATCH | `/api/events/{id}/status` | A/S（本赛事） | 是 | — | API-18 |
| 报名 | GET | `/api/registrations` | A/S（本赛事）/T（仅本人） | 否 | `createdAt,status` | API-19 |
| 报名 | POST | `/api/registrations` | A/S（本赛事） | 是 | — | API-20 |
| 报名 | PATCH | `/api/registrations/{id}/status` | A/S（本赛事） | 是 | — | API-21 |
| 成绩 | GET | `/api/results` | A/S/T | 否 | `createdAt,round` | API-22 |
| 成绩 | POST | `/api/results` | A/S（本赛事） | 是 | — | API-23 |
| 成绩 | PUT | `/api/results/{id}` | A/S（本赛事） | 是 | — | API-24 |
| 成绩 | DELETE | `/api/results/{id}` | A/S（本赛事） | 是 | — | API-25 |
| 积分规则 | GET | `/api/point-rules` | A | 否 | `createdAt,version` | API-26 |
| 积分规则 | GET | `/api/point-rules/active` | A/S | 否 | — | API-42 |
| 积分规则 | POST | `/api/point-rules` | A | 是 | — | API-27 |
| 积分规则 | PATCH | `/api/point-rules/{id}/activate` | A | 是 | — | API-28 |
| 排名 | POST | `/api/rankings/calculate` | A/S（本赛事） | 是 | — | API-29 |
| 排名 | GET | `/api/rankings` | A/S/T | 否 | `points,rankNo` | API-30 |
| 公告 | GET | `/api/announcements` | A/S/T（非 A 强制 published） | 否 | `publishedAt,createdAt` | API-31 |
| 公告 | GET | `/api/announcements/{id}` | A/S/T | 否 | — | API-32 |
| 公告 | POST | `/api/announcements` | A | 是 | — | API-33 |
| 公告 | PUT | `/api/announcements/{id}` | A | 是 | — | API-34 |
| 公告 | PATCH | `/api/announcements/{id}/status` | A | 是 | — | API-35 |
| 统计 | GET | `/api/statistics` | A/S | 否 | — | API-36 |
| 审计 | GET | `/api/audit-logs` | A | 否 | `createdAt,action` | API-37 |

> 「本赛事」= `staff` 仅可操作 `events.created_by = 当前用户` 的赛事及其报名/成绩/排名；`admin` 全量。越权返回 `40301`。`[SEC]`

### 2.3 错误码表（集中定义，`ErrorCode.java`）

| code | HTTP | 含义 | 触发示例 | 响应 message（示例） |
| --- | --- | --- | --- | --- |
| 0 | 200 | 成功 | — | `OK` |
| 40001 | 400 | 参数校验失败 | 必填为空、类型错误、长度超限、排序字段不在白名单 | `参数校验失败：code 不能为空` |
| 40101 | 401 | 未登录/令牌失效/令牌过期 | 无 `Authorization`、令牌不存在、已退出 | `登录已失效，请重新登录` |
| 40301 | 403 | 无权限/越权 | 运动员访问 `/api/users`、工作人员操作非本赛事 | `无权限访问该资源` |
| 40401 | 404 | 资源不存在 | 高校/赛事/报名/成绩/公告 ID 不存在 | `资源不存在` |
| 40901 | 409 | 唯一冲突 | 高校代码重复、用户名重复、重复有效报名、同报名同轮次重复成绩、规则版本重复 | `高校代码已存在` |
| 40902 | 409 | 幂等键冲突（同键不同请求体） | 同 `Idempotency-Key` 但 body 不同 | `幂等键已被不同请求使用` |
| 42201 | 422 | 业务规则不满足 | 赛事时间非法、状态非法流转、被引用删除、胜负与比分不一致、公告含 PII、无成绩/无规则计算 | `赛事结束时间必须晚于开始时间` |
| 42901 | 429 | 请求过于频繁 | 登录失败 5 次/分钟 `[假设]` | `请求过于频繁，请稍后再试` |
| 50001 | 500 | 系统异常 | 未捕获异常、数据库异常 | `系统繁忙，请稍后重试` |

> 错误响应**不返回**堆栈、SQL、表名、字段原文；`traceId` 用于日志关联。`[SEC]`

### 2.4 请求/响应 schema 与示例（核心资源）

**登录 `POST /api/auth/login`**

```json
// 请求
{ "username": "admin01", "password": "Demo@2026" }
// 响应 data
{
  "token": "tok_****",
  "expiresIn": 7200,
  "user": { "id": 1, "username": "u***01", "role": "admin", "realNameMasked": "管**", "collegeId": 1 }
}
```

**高校 `POST /api/colleges`**

```json
// 请求（Header: Idempotency-Key: 6f1c...）
{ "code": "U004", "name": "示例大学D", "region": "西南", "status": "active" }
// 响应 data
{ "id": 4, "code": "U004", "name": "示例大学D", "region": "西南", "status": "active", "createdAt": "2026-12-28T10:00:00" }
```

**用户 `GET /api/users/{id}` 响应 data（仅掩码）**

```json
{
  "id": 4, "userNo": "U-0004", "username": "u***01", "realNameMasked": "运**",
  "role": "athlete", "collegeId": 1, "collegeName": "示例大学A",
  "phoneMasked": "138****8000", "emailMasked": "li***@example.edu.cn", "studentNoMasked": "20****01",
  "status": "active", "lastLoginAt": "2026-12-28T09:00:00", "createdAt": "2026-01-01T09:00:00"
}
```

**赛事 `PATCH /api/events/{id}/status`**

```json
// 请求
{ "status": "open" }
// 响应 data
{ "id": 1, "status": "open", "updatedAt": "2026-12-28T10:05:00" }
```

**报名 `POST /api/registrations`**

```json
// 请求（Header: Idempotency-Key: ...）
{ "eventId": 1, "userId": 5 }
// 响应 data
{ "id": 5, "registrationNo": "R-0005", "eventId": 1, "userId": 5, "userNo": "U-0005", "realNameMasked": "运**", "status": "pending", "createdAt": "2026-12-28T10:10:00" }
```

**成绩 `POST /api/results`**

```json
// 请求
{ "eventId": 1, "registrationId": 1, "round": "R16", "opponentRegistrationId": 2, "scoreA": 3, "scoreB": 1, "result": "win" }
// 响应 data
{ "id": 3, "eventId": 1, "registrationId": 1, "round": "R16", "scoreA": 3, "scoreB": 1, "result": "win", "createdAt": "2026-12-28T10:20:00" }
```

**排名计算 `POST /api/rankings/calculate`**

```json
// 请求（Header: Idempotency-Key: batch-20261228-01）
{ "eventId": 1 }
// 响应 data
{ "eventId": 1, "ruleVersion": "v1", "calculatedCount": 6, "calculatedAt": "2026-12-28T10:30:00" }
```

**排名榜 `GET /api/rankings?eventId=1&page=1&pageSize=10` 响应 data**

```json
{
  "list": [
    { "rankNo": 1, "userNo": "U-0004", "realNameMasked": "运**", "collegeName": "示例大学A", "points": 2, "ruleVersion": "v1" },
    { "rankNo": 2, "userNo": "U-0005", "realNameMasked": "运**", "collegeName": "示例大学B", "points": 1, "ruleVersion": "v1" }
  ],
  "total": 2, "page": 1, "pageSize": 10
}
```

**公告 `POST /api/announcements`**

```json
// 请求
{ "eventId": 1, "title": "报名通知", "content": "请于 2026-02-20 前完成报名。", "status": "published" }
// 响应 data
{ "id": 3, "eventId": 1, "title": "报名通知", "status": "published", "publishedAt": "2026-12-28T10:40:00" }
```

**统计 `GET /api/statistics?collegeId=1` 响应 data**

```json
{ "participantCount": 120, "eventCount": 12, "collegeCount": 3, "matchCount": 86, "winLose": { "win": 43, "lose": 43, "walkover": 0 } }
```

**审计 `GET /api/audit-logs?action=export&from=2026-01-01T00:00:00&to=2026-12-31T23:59:59` 响应 data**

```json
{
  "list": [
    { "id": 10, "operatorMasked": "u***01", "action": "export", "targetType": "registrations", "targetId": 1, "detail": "导出报名表（脱敏）", "result": "success", "createdAt": "2026-12-28T11:00:00" }
  ],
  "total": 1, "page": 1, "pageSize": 10
}
```

### 2.5 OpenAPI 3.1 片段（`docs/openapi.yaml`）

```yaml
openapi: 3.1.0
info:
  title: 高校乒乓球赛事管理系统 API
  version: 1.0.0
  description: 唯一契约（A07 定稿）；统一响应 {code,message,data,traceId}；Bearer 鉴权；写操作需 Idempotency-Key。
servers:
  - url: http://127.0.0.1:8080
security:
  - bearerAuth: []
components:
  securitySchemes:
    bearerAuth:
      type: http
      scheme: bearer
      bearerFormat: opaque
  parameters:
    TraceId:
      name: X-Trace-Id
      in: header
      required: false
      schema: { type: string, maxLength: 64 }
    IdempotencyKey:
      name: Idempotency-Key
      in: header
      required: true
      schema: { type: string, maxLength: 64 }
    Page:
      name: page
      in: query
      schema: { type: integer, minimum: 1, default: 1 }
    PageSize:
      name: pageSize
      in: query
      schema: { type: integer, minimum: 1, maximum: 100, default: 10 }
    Sort:
      name: sort
      in: query
      schema: { type: string }
    Order:
      name: order
      in: query
      schema: { type: string, enum: [asc, desc], default: desc }
  schemas:
    ApiResponse:
      type: object
      required: [code, message, traceId]
      properties:
        code: { type: integer, example: 0 }
        message: { type: string, example: OK }
        data: {}
        traceId: { type: string, example: 3f2a9c1e8b7d4a6f }
    PageData:
      type: object
      required: [list, total, page, pageSize]
      properties:
        list: {```yaml
          type: array
          items: {}
        total: { type: integer, example: 0 }
        page: { type: integer, example: 1 }
        pageSize: { type: integer, example: 10 }
    LoginRequest:
      type: object
      required: [username, password]
      properties:
        username: { type: string, maxLength: 64 }
        password: { type: string, minLength: 8, maxLength: 64 }
    LoginData:
      type: object
      required: [token, expiresIn, user]
      properties:
        token: { type: string, example: "tok_****" }
        expiresIn: { type: integer, example: 7200 }
        user:
          type: object
          properties:
            id: { type: integer }
            username: { type: string, example: "u***01" }
            role: { type: string, enum: [admin, staff, athlete] }
            realNameMasked: { type: string, example: "管**" }
            collegeId: { type: integer }
    CollegeUpsert:
      type: object
      required: [code, name, region]
      properties:
        code: { type: string, maxLength: 32, pattern: "^[A-Za-z0-9_-]+$" }
        name: { type: string, maxLength: 100 }
        region: { type: string, maxLength: 64 }
        status: { type: string, enum: [active, inactive], default: active }
    UserCreate:
      type: object
      required: [username, password, realName, role, collegeId]
      properties:
        username: { type: string, maxLength: 64, pattern: "^[A-Za-z0-9_]+$" }
        password: { type: string, minLength: 8, maxLength: 64 }
        realName: { type: string, maxLength: 64 }
        role: { type: string, enum: [admin, staff, athlete] }
        collegeId: { type: integer }
        phone: { type: string, pattern: "^1[3-9]\\d{9}$" }
        email: { type: string, format: email }
        studentNo: { type: string, maxLength: 20 }
    EventUpsert:
      type: object
      required: [name, startTime, endTime, location, format, collegeId]
      properties:
        name: { type: string, maxLength: 120 }
        startTime: { type: string, format: date-time }
        endTime: { type: string, format: date-time }
        location: { type: string, maxLength: 120 }
        format: { type: string, enum: [single_elimination, round_robin] }
        collegeId: { type: integer }
    RegistrationCreate:
      type: object
      required: [eventId, userId]
      properties:
        eventId: { type: integer }
        userId: { type: integer }
    ResultCreate:
      type: object
      required: [eventId, registrationId, round, scoreA, scoreB, result]
      properties:
        eventId: { type: integer }
        registrationId: { type: integer }
        round: { type: string, maxLength: 32 }
        opponentRegistrationId: { type: integer }
        scoreA: { type: integer, minimum: 0 }
        scoreB: { type: integer, minimum: 0 }
        result: { type: string, enum: [win, lose, walkover] }
    PointRuleCreate:
      type: object
      required: [version, winPoints, losePoints, walkoverPoints]
      properties:
        version: { type: string, maxLength: 16, pattern: "^v\\d+(\\.\\d+)?$" }
        winPoints: { type: integer, minimum: 0 }
        losePoints: { type: integer, minimum: 0 }
        walkoverPoints: { type: integer, minimum: 0 }
    AnnouncementUpsert:
      type: object
      required: [title, content, status]
      properties:
        eventId: { type: integer }
        title: { type: string, maxLength: 150 }
        content: { type: string, maxLength: 5000 }
        status: { type: string, enum: [draft, published, archived] }
paths:
  /api/healthz:
    get:
      summary: 健康检查
      security: []
      responses:
        "200":
          description: UP
          content:
            application/json:
              schema: { $ref: "#/components/schemas/ApiResponse" }
  /api/auth/login:
    post:
      summary: 登录
      security: []
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: "#/components/schemas/LoginRequest" }
      responses:
        "200":
          description: 登录成功
          content:
            application/json:
              schema: { $ref: "#/components/schemas/ApiResponse" }
        "400": { description: 参数校验失败（40001） }
        "401": { description: 凭据错误（40101） }
        "403": { description: 账号停用（40301） }
        "429": { description: 登录过于频繁（42901） }
  /api/auth/logout:
    post:
      summary: 退出登录（令牌立即失效）
      responses:
        "200": { description: 成功 }
        "401": { description: 未登录（40101） }
  /api/auth/me:
    get:
      summary: 当前登录用户
      responses:
        "200": { description: 成功 }
        "401": { description: 未登录（40101） }
  /api/colleges:
    get:
      summary: 高校分页列表
      parameters:
        - $ref: "#/components/parameters/Page"
        - $ref: "#/components/parameters/PageSize"
        - $ref: "#/components/parameters/Sort"
        - $ref: "#/components/parameters/Order"
        - { name: name, in: query, schema: { type: string } }
        - { name: region, in: query, schema: { type: string } }
        - { name: status, in: query, schema: { type: string, enum: [active, inactive] } }
      responses:
        "200": { description: 成功 }
        "400": { description: 排序字段不在白名单（40001） }
        "401": { description: 未登录（40101） }
    post:
      summary: 新增高校（仅 admin）
      parameters:
        - $ref: "#/components/parameters/IdempotencyKey"
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: "#/components/schemas/CollegeUpsert" }
      responses:
        "200": { description: 成功 }
        "400": { description: 参数校验失败（40001） }
        "403": { description: 无权限（40301） }
        "409": { description: 代码重复（40901）/幂等键冲突（40902） }
  /api/colleges/{id}:
    get:
      summary: 高校详情
      parameters:
        - { name: id, in: path, required: true, schema: { type: integer } }
      responses:
        "200": { description: 成功 }
        "404": { description: 不存在（40401） }
    put:
      summary: 编辑高校（仅 admin）
      parameters:
        - { name: id, in: path, required: true, schema: { type: integer } }
        - $ref: "#/components/parameters/IdempotencyKey"
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: "#/components/schemas/CollegeUpsert" }
      responses:
        "200": { description: 成功 }
        "404": { description: 不存在（40401） }
        "409": { description: 代码重复（40901） }
    delete:
      summary: 删除高校（被引用拒绝）
      parameters:
        - { name: id, in: path, required: true, schema: { type: integer } }
        - $ref: "#/components/parameters/IdempotencyKey"
      responses:
        "200": { description: 成功 }
        "404": { description: 不存在（40401） }
        "422": { description: 被赛事/用户引用（42201） }
  /api/colleges/options:
    get:
      summary: 高校下拉选项（active）
      responses:
        "200": { description: 成功 }
  /api/users:
    get:
      summary: 用户分页列表（admin/staff）
      parameters:
        - $ref: "#/components/parameters/Page"
        - $ref: "#/components/parameters/PageSize"
        - $ref: "#/components/parameters/Sort"
        - $ref: "#/components/parameters/Order"
        - { name: keyword, in: query, schema: { type: string } }
        - { name: role, in: query, schema: { type: string, enum: [admin, staff, athlete] } }
        - { name: collegeId, in: query, schema: { type: integer } }
        - { name: status, in: query, schema: { type: string, enum: [active, banned] } }
      responses:
        "200": { description: 成功 }
        "403": { description: 运动员无权访问（40301） }
    post:
      summary: 新增用户（仅 admin）
      parameters:
        - $ref: "#/components/parameters/IdempotencyKey"
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: "#/components/schemas/UserCreate" }
      responses:
        "200": { description: 成功 }
        "409": { description: 用户名重复（40901） }
  /api/users/{id}:
    get:
      summary: 用户详情（仅掩码字段）
      parameters:
        - { name: id, in: path, required: true, schema: { type: integer } }
      responses:
        "200": { description: 成功 }
        "404": { description: 不存在（40401） }
    put:
      summary: 编辑用户（仅 admin，不含口令）
      parameters:
        - { name: id, in: path, required: true, schema: { type: integer } }
        - $ref: "#/components/parameters/IdempotencyKey"
      responses:
        "200": { description: 成功 }
        "404": { description: 不存在（40401） }
  /api/users/{id}/status:
    patch:
      summary: 启用/停用用户（仅 admin）
      parameters:
        - { name: id, in: path, required: true, schema: { type: integer } }
        - $ref: "#/components/parameters/IdempotencyKey"
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [status]
              properties:
                status: { type: string, enum: [active, banned] }
      responses:
        "200": { description: 成功 }
  /api/users/{id}/password:
    put:
      summary: 重置用户口令（仅 admin）
      parameters:
        - { name: id, in: path, required: true, schema: { type: integer } }
        - $ref: "#/components/parameters/IdempotencyKey"
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [newPassword]
              properties:
                newPassword: { type: string, minLength: 8, maxLength: 64 }
      responses:
        "200": { description: 成功 }
        "400": { description: 口令强度不足（40001） }
  /api/events:
    get:
      summary: 赛事分页列表
      parameters:
        - $ref: "#/components/parameters/Page"
        - $ref: "#/components/parameters/PageSize"
        - $ref: "#/components/parameters/Sort"
        - $ref: "#/components/parameters/Order"
        - { name: keyword, in: query, schema: { type: string } }
        - { name: status, in: query, schema: { type: string, enum: [draft, open, ongoing, finished] } }
        - { name: collegeId, in: query, schema: { type: integer } }
      responses:
        "200": { description: 成功 }
    post:
      summary: 创建赛事（admin/staff）
      parameters:
        - $ref: "#/components/parameters/IdempotencyKey"
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: "#/components/schemas/EventUpsert" }
      responses:
        "200": { description: 成功 }
        "422": { description: 时间非法（42201） }
  /api/events/{id}:
    get:
      summary: 赛事详情
      parameters:
        - { name: id, in: path, required: true, schema: { type: integer } }
      responses:
        "200": { description: 成功 }
        "404": { description: 不存在（40401） }
    put:
      summary: 编辑赛事（本赛事 staff/admin）
      parameters:
        - { name: id, in: path, required: true, schema: { type: integer } }
        - $ref: "#/components/parameters/IdempotencyKey"
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: "#/components/schemas/EventUpsert" }
      responses:
        "200": { description: 成功 }
        "403": { description: 非本赛事（40301） }
        "422": { description: 已结束赛事不可改关键字段（42201） }
  /api/events/{id}/status:
    patch:
      summary: 赛事状态流转
      parameters:
        - { name: id, in: path, required: true, schema: { type: integer } }
        - $ref: "#/components/parameters/IdempotencyKey"
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [status]
              properties:
                status: { type: string, enum: [draft, open, ongoing, finished] }
      responses:
        "200": { description: 成功 }
        "422": { description: 非法流转（42201） }
  /api/events/{id}/registrations/options:
    get:
      summary: 指定赛事已通过报名下拉
      parameters:
        - { name: id, in: path, required: true, schema: { type: integer } }
      responses:
        "200": { description: 成功 }
  /api/registrations:
    get:
      summary: 报名分页列表（athlete 强制本人）
      parameters:
        - $ref: "#/components/parameters/Page"
        - $ref: "#/components/parameters/PageSize"
        - $ref: "#/components/parameters/Sort"
        - $ref: "#/components/parameters/Order"
        - { name: eventId, in: query, schema: { type: integer } }
        - { name: status, in: query, schema: { type: string, enum: [pending, confirmed, cancelled] } }
        - { name: userId, in: query, schema: { type: integer } }
      responses:
        "200": { description: 成功 }
    post:
      summary: 登记报名（admin/staff 本赛事）
      parameters:
        - $ref: "#/components/parameters/IdempotencyKey"
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: "#/components/schemas/RegistrationCreate" }
      responses:
        "200": { description: 成功 }
        "409": { description: 重复有效报名（40901） }
        "422": { description: 赛事非 open（42201） }
  /api/registrations/{id}/status:
    patch:
      summary: 审核/取消报名
      parameters:
        - { name: id, in: path, required: true, schema: { type: integer } }
        - $ref: "#/components/parameters/IdempotencyKey"
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [status]
              properties:
                status: { type: string, enum: [confirmed, cancelled] }
      responses:
        "200": { description: 成功 }
        "422": { description: 状态非法（42201） }
  /api/results:
    get:
      summary: 成绩分页列表
      parameters:
        - $ref: "#/components/parameters/Page"
        - $ref: "#/components/parameters/PageSize"
        - $ref: "#/components/parameters/Sort"
        - $ref: "#/components/parameters/Order"
        - { name: eventId, in: query, schema: { type: integer } }
        - { name: round, in: query, schema: { type: string } }
        - { name: registrationId, in: query, schema: { type: integer } }
      responses:
        "200": { description: 成功 }
    post:
      summary: 录入成绩（admin/staff 本赛事）
      parameters:
        - $ref: "#/components/parameters/IdempotencyKey"
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: "#/components/schemas/ResultCreate" }
      responses:
        "200": { description: 成功 }
        "409": { description: 同报名同轮次重复（40901） }
        "422": { description: 胜负与比分不一致（42201） }
  /api/results/{id}:
    put:
      summary: 修改成绩（留痕）
      parameters:
        - { name: id, in: path, required: true, schema: { type: integer } }
        - $ref: "#/components/parameters/IdempotencyKey"
      responses:
        "200": { description: 成功 }
        "422": { description: 校验失败（42201） }
    delete:
      summary: 逻辑作废成绩
      parameters:
        - { name: id, in: path, required: true, schema: { type: integer } }
        - $ref: "#/components/parameters/IdempotencyKey"
      responses:
        "200": { description: 成功 }
  /api/point-rules:
    get:
      summary: 积分规则版本列表（仅 admin）
      parameters:
        - $ref: "#/components/parameters/Page"
        - $ref: "#/components/parameters/PageSize"
        - { name: isActive, in: query, schema: { type: integer, enum: [0, 1] } }
      responses:
        "200": { description: 成功 }
    post:
      summary: 新增规则版本（仅 admin）
      parameters:
        - $ref: "#/components/parameters/IdempotencyKey"
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: "#/components/schemas/PointRuleCreate" }
      responses:
        "200": { description: 成功 }
        "409": { description: 版本重复（40901） }
  /api/point-rules/active:
    get:
      summary: 当前生效规则
      responses:
        "200": { description: 成功 }
  /api/point-rules/{id}/activate:
    patch:
      summary: 激活规则版本（仅 admin）
      parameters:
        - { name: id, in: path, required: true, schema: { type: integer } }
        - $ref: "#/components/parameters/IdempotencyKey"
      responses:
        "200": { description: 成功 }
  /api/rankings/calculate:
    post:
      summary: 触发积分计算与排名生成
      parameters:
        - $ref: "#/components/parameters/IdempotencyKey"
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [eventId]
              properties:
                eventId: { type: integer }
      responses:
        "200": { description: 成功 }
        "422": { description: 无成绩/无生效规则（42201） }
  /api/rankings:
    get:
      summary: 排名榜
      parameters:
        - $ref: "#/components/parameters/Page"
        - $ref: "#/components/parameters/PageSize"
        - $ref: "#/components/parameters/Sort"
        - $ref: "#/components/parameters/Order"
        - { name: eventId, in: query, schema: { type: integer } }
        - { name: collegeId, in: query, schema: { type: integer } }
      responses:
        "200": { description: 成功 }
  /api/announcements:
    get:
      summary: 公告分页列表（非 admin 强制 published）
      parameters:
        - $ref: "#/components/parameters/Page"
        - $ref: "#/components/parameters/PageSize"
        - $ref: "#/components/parameters/Sort"
        - $ref: "#/components/parameters/Order"
        - { name: eventId, in: query, schema: { type: integer } }
        - { name: status, in: query, schema: { type: string, enum: [draft, published, archived] } }
      responses:
        "200": { description: 成功 }
    post:
      summary: 发布公告（仅 admin）
      parameters:
        - $ref: "#/components/parameters/IdempotencyKey"
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: "#/components/schemas/AnnouncementUpsert" }
      responses:
        "200": { description: 成功 }
        "422": { description: 正文含 PII（42201） }
  /api/announcements/{id}:
    get:
      summary: 公告详情
      parameters:
        - { name: id, in: path, required: true, schema: { type: integer } }
      responses:
        "200": { description: 成功 }
        "404": { description: 不存在或不可见（40401） }
    put:
      summary: 编辑公告（仅 admin）
      parameters:
        - { name: id, in: path, required: true, schema: { type: integer } }
        - $ref: "#/components/parameters/IdempotencyKey"
      responses:
        "200": { description: 成功 }
  /api/announcements/{id}/status:
    patch:
      summary: 发布/下架公告（仅 admin）
      parameters:
        - { name: id, in: path, required: true, schema: { type: integer } }
        - $ref: "#/components/parameters/IdempotencyKey"
      responses:
        "200": { description: 成功 }
  /api/statistics:
    get:
      summary: 聚合统计（admin/staff）
      parameters:
        - { name: collegeId, in: query, schema: { type: integer } }
        - { name: eventId, in: query, schema: { type: integer } }
      responses:
        "200": { description: 成功 }
  /api/audit-logs:
    get:
      summary: 审计日志（仅 admin）
      parameters:
        - $ref: "#/components/parameters/Page"
        - $ref: "#/components/parameters/PageSize"
        - $ref: "#/components/parameters/Sort"
        - $ref: "#/components/parameters/Order"
        - { name: action, in: query, schema: { type: string } }
        - { name: targetType, in: query, schema: { type: string } }
        - { name: from, in: query, schema: { type: string, format: date-time } }
        - { name: to, in: query, schema: { type: string, format: date-time } }
      responses:
        "200": { description: 成功 }
```

---

## 3. `AUTH` 登录态 / RBAC / 归属 / 审计 `[SEC][SE-DLD]`

### 3.1 登录态与令牌

| 项 | 设计 | 依据 |
| --- | --- | --- |
| 令牌形态 | 不透明随机串 `tok_` + 32 字节 `SecureRandom` Base64URL；**非 JWT**（避免引入 JWT 库与密钥轮换复杂度） | 第 0 节；`[STACK]` |
| 存储 | 服务端内存 `ConcurrentHashMap<String, Session>`；`Session{userId, role, expiresAt, traceId}`；不落库、不入日志 | A01 RULE-10；`[SEC]` |
| 时效 | 7200 秒（2h）`[假设]`；每次请求滑动续期 30 分钟 `[假设]`；过期返回 `40101` | REQ-17 |
| 退出 | `POST /api/auth/logout` 删除会话；旧令牌立即 `40101` | REQ-17 |
| 停用 | `PATCH /api/users/{id}/status` 置 `banned` 时，遍历会话删除该用户全部令牌 | REQ-04 |
| 传递 | `Authorization: Bearer <token>`；**禁止** URL query 传令牌 | A01 MASK-06 |
| 口令 | BCrypt（`BCryptPasswordEncoder`，strength 10）；`password_hash` 列存哈希；登录失败统一文案「账号或口令错误」 | A01 RULE-01 |
| 登录限流 | 同账号 5 次失败/分钟 → `42901`（内存计数，`[假设]`） | 第 2.3 节 |

### 3.2 权限矩阵（角色 × 资源 × 操作）

| 资源 | 操作 | admin | staff | athlete | 归属/范围规则 |
| --- | --- | --- | --- | --- | --- |
| 认证 | 登录/退出/me | ✅ | ✅ | ✅ | — |
| 高校 | 读（列表/详情/选项） | ✅ | ✅ | ✅（列表/详情） | 选项仅 A/S |
| 高校 | 写（增/改/删） | ✅ | ❌ | ❌ | — |
| 用户 | 读（列表/详情） | ✅ | ✅ | ❌ | 仅掩码字段 |
| 用户 | 写（增/改/状态/口令） | ✅ | ❌ | ❌ | — |
| 赛事 | 读 | ✅ | ✅ | ✅ | — |
| 赛事 | 写（增/改/状态） | ✅ | ✅ | ❌ | staff 仅 `created_by = 本人` |
| 报名 | 读 | ✅ | ✅ | ✅ | staff 仅本赛事；athlete 强制 `user_id = 本人` |
| 报名 | 写（登记/审核/取消） | ✅ | ✅ | ❌ | staff 仅本赛事 |
| 成绩 | 读 | ✅ | ✅ | ✅ | — |
| 成绩 | 写（录入/修改/作废） | ✅ | ✅ | ❌ | staff 仅本赛事 |
| 积分规则 | 读（列表/生效） | ✅ | ✅（仅生效） | ❌ | — |
| 积分规则 | 写（新增/激活） | ✅ | ❌ | ❌ | — |
| 排名 | 计算 | ✅ | ✅ | ❌ | staff 仅本赛事 |
| 排名 | 读 | ✅ | ✅ | ✅ | 公开榜单 |
| 公告 | 读 | ✅ | ✅ | ✅ | 非 admin 强制 `published` |
| 公告 | 写（增/改/状态） | ✅ | ❌ | ❌ | — |
| 统计 | 读 | ✅ | ✅ | ❌ | 仅聚合值 |
| 审计 | 读 | ✅ | ❌ | ❌ | — |

### 3.3 资源归属与越权判定（`AuthzService`）

```java
// src/main/java/edu/example/pingpong/service/AuthzService.java
package edu.example.pingpong.service;

import edu.example.pingpong.entity.Event;
import edu.example.pingpong.entity.Registration;
import edu.example.pingpong.exception.BusinessException;
import edu.example.pingpong.exception.ErrorCode;
import edu.example.pingpong.mapper.EventMapper;
import edu.example.pingpong.mapper.RegistrationMapper;
import org.springframework.stereotype.Service;

@Service
public class AuthzService {

    private final EventMapper eventMapper;
    private final RegistrationMapper registrationMapper;

    public AuthzService(EventMapper eventMapper, RegistrationMapper registrationMapper) {
        this.eventMapper = eventMapper;
        this.registrationMapper = registrationMapper;
    }

    /** 赛事写权限：admin 全量；staff 仅本人创建（created_by） */
    public void requireEventWrite(Long eventId, Long userId, String role) {
        if ("admin".equals(role)) {
            return;
        }
        if (!"staff".equals(role)) {
            throw new BusinessException(ErrorCode.FORBIDDEN, "无权限访问该资源");
        }
        Event event = eventMapper.selectById(eventId);
        if (event == null) {
            throw new BusinessException(ErrorCode.NOT_FOUND, "资源不存在");
        }
        if (!userId.equals(event.getCreatedBy())) {
            throw new BusinessException(ErrorCode.FORBIDDEN, "无权限访问该资源");
        }
    }

    /** 报名读权限：athlete 仅本人；staff 仅本赛事 */
    public void requireRegistrationRead(Long registrationId, Long userId, String role) {
        Registration reg = registrationMapper.selectById(registrationId);
        if (reg == null) {
            throw new BusinessException(ErrorCode.NOT_FOUND, "资源不存在");
        }
        if ("athlete".equals(role) && !userId.equals(reg.getUserId())) {
            throw new BusinessException(ErrorCode.FORBIDDEN, "无权限访问该资源");
        }
        if ("staff".equals(role)) {
            requireEventWrite(reg.getEventId(), userId, role);
        }
    }
}
```

> 越权统一抛 `BusinessException(ErrorCode.FORBIDDEN)` → `40301`；不区分「无权限」与「不存在」的细节泄露（对 athlete 访问他人报名返回 `40301`，对不存在 ID 返回 `40401`）。`[SEC]`

### 3.4 敏感操作审计（`AuditService`）

| 动作 `action` | 触发点 | `target_type` | `detail` 脱敏摘要示例 |
| --- | --- | --- | --- |
| `login` | 登录成功/失败 | `users` | `登录成功` / `登录失败：凭据错误` |
| `logout` | 退出 | `users` | `退出登录` |
| `create`/`update`/`delete` | 高校/用户/赛事/报名/成绩/公告写操作 | 对应表名 | `新增高校 U004`、`修改成绩 M-0003：3:1→3:2` |
| `status` | 用户停用、赛事状态流转、报名审核、公告发布/下架 | 对应表名 | `赛事 E-0001 状态 open→ongoing` |
| `password_reset` | 重置口令 | `users` | `重置用户 U-0004 口令`（不含口令值） |
| `calculate` | 积分计算 | `rankings` | `赛事 E-0001 计算排名，规则 v1，6 人` |
| `export` | 导出（本期仅预留，见 ASM-A07-05） | `registrations`/`match_results`/`rankings` | `导出报名表（脱敏）` |

```java
// src/main/java/edu/example/pingpong/service/AuditService.java
package edu.example.pingpong.service;

import edu.example.pingpong.entity.AuditLog;
import edu.example.pingpong.mapper.AuditLogMapper;
import edu.example.pingpong.security.MaskUtil;
import org.springframework.stereotype.Service;

@Service
public class AuditService {

    private final AuditLogMapper auditLogMapper;

    public AuditService(AuditLogMapper auditLogMapper) {
        this.auditLogMapper = auditLogMapper;
    }

    /** 审计写入：detail 必须已脱敏；禁止传入口令/令牌/完整 PII */
    public void record(Long operatorId, String operatorUsername, String action,
                       String targetType, Long targetId, String detail, boolean success) {
        AuditLog log = new AuditLog();
        log.setOperatorId(operatorId);
        log.setOperatorMasked(MaskUtil.maskUsername(operatorUsername));
        log.setAction(action);
        log.setTargetType(targetType);
        log.setTargetId(targetId);
        log.setDetail(detail == null ? null : truncate(detail, 500));
        log.setResult(success ? "success" : "fail");
        auditLogMapper.insert(log);
    }

    private String truncate(String s, int max) {
        return s.length() <= max ? s : s.substring(0, max);
    }
}
```

> 审计写入与业务写入**同事务**（见第 5 节 TX）；审计失败不阻断主流程时改为 `REQUIRES_NEW` 并记 `[LOG-BE]` 告警（`[假设]` ASM-A07-06）。`[SEC][TRACE]`

---

## 4. `LAYER` 分层与目录 `[SE-HLD][SE-CODING][STACK]`

### 4.1 目录结构（完整）

```
backend/
├─ pom.xml
├─ src/main/java/edu/example/pingpong/
│  ├─ PingpongApplication.java
│  ├─ controller/
│  │  ├─ AuthController.java
│  │  ├─ HealthController.java
│  │  ├─ CollegeController.java
│  │  ├─ UserController.java
│  │  ├─ EventController.java
│  │  ├─ RegistrationController.java
│  │  ├─ ResultController.java
│  │  ├─ PointRuleController.java
│  │  ├─ RankingController.java
│  │  ├─ AnnouncementController.java
│  │  ├─ StatisticsController.java
│  │  └─ AuditLogController.java
│  ├─ service/
│  │  ├─ AuthService.java
│  │  ├─ AuthzService.java
│  │  ├─ AuditService.java
│  │  ├─ CollegeService.java
│  │  ├─ UserService.java
│  │  ├─ EventService.java
│  │  ├─ RegistrationService.java
│  │  ├─ ResultService.java
│  │  ├─ PointRuleService.java
│  │  ├─ RankingService.java
│  │  ├─ AnnouncementService.java
│  │  ├─ StatisticsService.java
│  │  └─ IdempotencyService.java
│  ├─ mapper/
│  │  ├─ CollegeMapper.java
│  │```java
│  │  ├─ UserMapper.java
│  │  ├─ EventMapper.java
│  │  ├─ RegistrationMapper.java
│  │  ├─ ResultMapper.java
│  │  ├─ PointRuleMapper.java
│  │  ├─ RankingMapper.java
│  │  ├─ AnnouncementMapper.java
│  │  ├─ AuditLogMapper.java
│  │  └─ StatisticsMapper.java
│  ├─ entity/
│  │  ├─ College.java
│  │  ├─ User.java
│  │  ├─ Event.java
│  │  ├─ Registration.java
│  │  ├─ MatchResult.java
│  │  ├─ PointRule.java
│  │  ├─ Ranking.java
│  │  ├─ Announcement.java
│  │  └─ AuditLog.java
│  ├─ dto/
│  │  ├─ ApiResponse.java
│  │  ├─ PageResult.java
│  │  ├─ LoginRequest.java
│  │  ├─ LoginResponse.java
│  │  ├─ UserCreateRequest.java
│  │  ├─ UserUpdateRequest.java
│  │  ├─ UserView.java
│  │  ├─ CollegeUpsertRequest.java
│  │  ├─ CollegeView.java
│  │  ├─ EventUpsertRequest.java
│  │  ├─ EventView.java
│  │  ├─ RegistrationCreateRequest.java
│  │  ├─ RegistrationView.java
│  │  ├─ ResultCreateRequest.java
│  │  ├─ ResultUpdateRequest.java
│  │  ├─ ResultView.java
│  │  ├─ PointRuleCreateRequest.java
│  │  ├─ PointRuleView.java
│  │  ├─ RankingView.java
│  │  ├─ AnnouncementUpsertRequest.java
│  │  ├─ AnnouncementView.java
│  │  ├─ StatisticsView.java
│  │  └─ AuditLogView.java
│  ├─ config/
│  │  ├─ WebConfig.java
│  │  ├─ SecurityConfig.java
│  │  ├─ MybatisPlusConfig.java
│  │  ├─ JacksonConfig.java
│  │  └─ SpaFallbackConfig.java
│  ├─ exception/
│  │  ├─ ErrorCode.java
│  │  ├─ BusinessException.java
│  │  └─ GlobalExceptionHandler.java
│  ├─ filter/
│  │  ├─ TraceIdFilter.java
│  │  └─ AuthFilter.java
│  ├─ security/
│  │  ├─ SessionStore.java
│  │  ├─ Session.java
│  │  ├─ CurrentUser.java
│  │  ├─ CurrentUserHolder.java
│  │  ├─ MaskUtil.java
│  │  ├─ PiiCrypto.java
│  │  └─ PiiPatternDetector.java
│  └─ util/
│     ├─ PageQuery.java
│     ├─ SortWhitelist.java
│     └─ BizNoGenerator.java
├─ src/main/resources/
│  ├─ application.yml
│  ├─ application-dev.yml
│  ├─ logback-spring.xml
│  └─ db/migration/
│     ├─ V1_0_0__init_schema.sql
│     ├─ V1_0_1__seed_demo.sql
│     └─ V1_1_0__add_indexes.sql
└─ src/test/java/edu/example/pingpong/
   ├─ PingpongApplicationTests.java
   ├─ controller/
   │  ├─ AuthControllerTest.java
   │  ├─ CollegeControllerTest.java
   │  ├─ RegistrationControllerTest.java
   │  ├─ ResultControllerTest.java
   │  └─ RankingControllerTest.java
   ├─ service/
   │  ├─ RankingServiceTest.java
   │  └─ IdempotencyServiceTest.java
   └─ support/
      ├─ TestDataFactory.java
      └─ MockMvcSupport.java
```

### 4.2 分层职责与依赖方向

| 层 | 包 | 职责 | 禁止 | 依赖方向 |
| --- | --- | --- | --- | --- |
| 接入层 | `controller` | 路由、参数绑定、`@Valid` 校验、调用 service、包装 `ApiResponse` | 不写 SQL、不写业务规则、不直接调 mapper | → service |
| 业务层 | `service` | 业务规则、事务边界、归属校验、幂等、审计、脱敏组装 | 不直接操作 `HttpServletRequest`（除 `CurrentUserHolder`） | → mapper、security、util |
| 持久层 | `mapper` | MyBatis-Plus `BaseMapper` + 显式 SQL（`@Select`/XML） | 不写业务判断 | → entity |
| 实体 | `entity` | 与 A05 表一一映射（`@TableName`） | 不暴露给 controller（用 DTO） | — |
| 传输 | `dto` | 请求/响应对象、校验注解 | 不含 `passwordHash`/`*Cipher`/`*Hash` | — |
| 配置 | `config` | Web、Security（仅 BCrypt）、MyBatis-Plus、Jackson、SPA fallback | 不写业务 | — |
| 异常 | `exception` | `ErrorCode`、`BusinessException`、`@RestControllerAdvice` | 不返回堆栈/SQL | — |
| 过滤器 | `filter` | `TraceIdFilter`（MDC）、`AuthFilter`（令牌解析→`CurrentUserHolder`） | 不写业务 | → security |
| 安全 | `security` | 会话存储、掩码、PII 加解密、PII 模式检测 | 不写业务 | — |

> 依赖单向：`controller → service → mapper → entity`；`filter → security`；`exception` 被全局引用。`[SE-HLD]`

### 4.3 关键配置与入口代码

**`pom.xml`（完整）**

```xml
<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 https://maven.apache.org/xsd/maven-4.0.0.xsd">
  <modelVersion>4.0.0</modelVersion>
  <parent>
    <groupId>org.springframework.boot</groupId>
    <artifactId>spring-boot-starter-parent</artifactId>
    <version>3.3.4</version>
    <relativePath/>
  </parent>
  <groupId>edu.example</groupId>
  <artifactId>pingpong-league-backend</artifactId>
  <version>1.0.0</version>
  <name>pingpong-league-backend</name>
  <description>高校乒乓球赛事管理系统后端</description>
  <properties>
    <java.version>17</java.version>
    <mybatis-plus.version>3.5.7</mybatis-plus.version>
  </properties>
  <dependencies>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-web</artifactId>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-validation</artifactId>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-security</artifactId>
    </dependency>
    <dependency>
      <groupId>com.baomidou</groupId>
      <artifactId>mybatis-plus-spring-boot3-starter</artifactId>
      <version>${mybatis-plus.version}</version>
    </dependency>
    <dependency>
      <groupId>com.mysql</groupId>
      <artifactId>mysql-connector-j</artifactId>
      <scope>runtime</scope>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-test</artifactId>
      <scope>test</scope>
    </dependency>
    <dependency>
      <groupId>org.springframework.security</groupId>
      <artifactId>spring-security-test</artifactId>
      <scope>test</scope>
    </dependency>
  </dependencies>
  <build>
    <plugins>
      <plugin>
        <groupId>org.springframework.boot</groupId>
        <artifactId>spring-boot-maven-plugin</artifactId>
      </plugin>
    </plugins>
  </build>
</project>
```

> 依赖说明：`spring-boot-starter-security` 仅用于 `BCryptPasswordEncoder`，`SecurityConfig` 中禁用默认过滤器链（`permitAll` + `csrf.disable()`），鉴权由 `AuthFilter` 自实现，避免与 A06 Bearer 方案冲突。`[STACK]`

**`application.yml`（完整，密钥全部环境变量）**

```yaml
server:
  port: 8080
  address: 127.0.0.1
  servlet:
    encoding:
      charset: UTF-8
      force: true

spring:
  application:
    name: pingpong-league-backend
  datasource:
    url: jdbc:mysql://127.0.0.1:3306/pingpong_league?useUnicode=true&characterEncoding=utf8&serverTimezone=Asia/Shanghai&useSSL=false&allowPublicKeyRetrieval=true
    username: ${DB_USERNAME:pingpong_app}
    password: ${DB_PASSWORD}
    driver-class-name: com.mysql.cj.jdbc.Driver
    hikari:
      maximum-pool-size: 10
      minimum-idle: 2
      connection-timeout: 30000
  jackson:
    date-format: yyyy-MM-dd'T'HH:mm:ss
    time-zone: Asia/Shanghai
    default-property-inclusion: non_null
  servlet:
    multipart:
      max-file-size: 2MB
      max-request-size: 2MB

mybatis-plus:
  configuration:
    map-underscore-to-camel-case: true
    log-impl: org.apache.ibatis.logging.nologging.NoLoggingImpl
  global-config:
    banner: false
    db-config:
      id-type: auto

app:
  session:
    ttl-seconds: 7200
    sliding-seconds: 1800
  idempotency:
    ttl-hours: 24
  login:
    max-fail-per-minute: 5
  pii:
    aes-key: ${APP_PII_AES_KEY}
    hmac-key: ${APP_PII_HMAC_KEY}
  cors:
    allowed-origins: http://127.0.0.1:5173

logging:
  level:
    root: INFO
    edu.example.pingpong: INFO
  pattern:
    console: "%d{yyyy-MM-dd HH:mm:ss.SSS} [%thread] %-5level %logger{36} traceId=%X{traceId} - %msg%n"
```

> `DB_PASSWORD`、`APP_PII_AES_KEY`、`APP_PII_HMAC_KEY` 无默认值，缺失时启动失败（`@Value` 必填），确保不写明文密钥。`[SEC]`

**`PingpongApplication.java`**

```java
package edu.example.pingpong;

import org.mybatis.spring.annotation.MapperScan;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication
@MapperScan("edu.example.pingpong.mapper")
public class PingpongApplication {
    public static void main(String[] args) {
        SpringApplication.run(PingpongApplication.class, args);
    }
}
```

**`SecurityConfig.java`（仅 BCrypt，禁用默认链）**

```java
package edu.example.pingpong.config;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.web.SecurityFilterChain;

@Configuration
public class SecurityConfig {

    @Bean
    public PasswordEncoder passwordEncoder() {
        return new BCryptPasswordEncoder(10);
    }

    /** 鉴权由 AuthFilter 自实现；此处仅放行全部，避免默认表单/CSRF 干扰 */
    @Bean
    public SecurityFilterChain securityFilterChain(HttpSecurity http) throws Exception {
        http
            .csrf(AbstractHttpConfigurer::disable)
            .httpBasic(AbstractHttpConfigurer::disable)
            .formLogin(AbstractHttpConfigurer::disable)
            .logout(AbstractHttpConfigurer::disable)
            .authorizeHttpRequests(auth -> auth.anyRequest().permitAll());
        return http.build();
    }
}
```

**`WebConfig.java`（CORS 仅本机前端）**

```java
package edu.example.pingpong.config;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.config.annotation.CorsRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

@Configuration
public class WebConfig implements WebMvcConfigurer {

    @Value("${app.cors.allowed-origins}")
    private String allowedOrigins;

    @Override
    public void addCorsMappings(CorsRegistry registry) {
        registry.addMapping("/api/**")
                .allowedOrigins(allowedOrigins.split(","))
                .allowedMethods("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
                .allowedHeaders("Authorization", "Content-Type", "Idempotency-Key", "X-Trace-Id")
                .exposedHeaders("X-Trace-Id")
                .allowCredentials(false)
                .maxAge(3600);
    }
}
```

**`SpaFallbackConfig.java`（A06 ASM-A06-01 的 fallback）**

```java
package edu.example.pingpong.config;

import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.config.annotation.ViewControllerRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

/**
 * 仅当后端同时托管前端 dist 时生效：/api/** 走接口，其余非静态路径回退 index.html。
 * 本机开发默认前端独立 5173，此配置不拦截 /api。
 */
@Configuration
public class SpaFallbackConfig implements WebMvcConfigurer {

    @Override
    public void addViewControllers(ViewControllerRegistry registry) {
        registry.addViewController("/{path:[^\\.]*}").setViewName("forward:/index.html");
        registry.addViewController("/**/{path:[^\\.]*}").setViewName("forward:/index.html");
    }
}
```

**`MybatisPlusConfig.java`**

```java
package edu.example.pingpong.config;

import com.baomidou.mybatisplus.annotation.DbType;
import com.baomidou.mybatisplus.extension.plugins.MybatisPlusInterceptor;
import com.baomidou.mybatisplus.extension.plugins.inner.PaginationInnerInterceptor;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
public class MybatisPlusConfig {

    @Bean
    public MybatisPlusInterceptor mybatisPlusInterceptor() {
        MybatisPlusInterceptor interceptor = new MybatisPlusInterceptor();
        PaginationInnerInterceptor pagination = new PaginationInnerInterceptor(DbType.MYSQL);
        pagination.setMaxLimit(100L);
        interceptor.addInnerInterceptor(pagination);
        return interceptor;
    }
}
```

**`JacksonConfig.java`**

```java
package edu.example.pingpong.config;

import com.fasterxml.jackson.datatype.jsr310.deser.LocalDateTimeDeserializer;
import com.fasterxml.jackson.datatype.jsr310.ser.LocalDateTimeSerializer;
import org.springframework.boot.autoconfigure.jackson.Jackson2ObjectMapperBuilderCustomizer;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;

@Configuration
public class JacksonConfig {

    private static final DateTimeFormatter FMT = DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss");

    @Bean
    public Jackson2ObjectMapperBuilderCustomizer jacksonCustomizer() {
        return builder -> {
            builder.serializerByType(LocalDateTime.class, new LocalDateTimeSerializer(FMT));
            builder.deserializerByType(LocalDateTime.class, new LocalDateTimeDeserializer(FMT));
        };
    }
}
```

---

## 5. `TX` 事务 / 并发 / 迁移 `[SE-DLD][SE-CODING][SE-MAINT]`

### 5.1 事务边界（与 A05 TX-01~05 对齐）

| TX-ID | 用例 | 事务边界（`@Transactional`） | 隔离级别 | 锁/唯一索引 | 幂等 | 回滚条件 |
| --- | --- | --- | --- | --- | --- | --- |
| TX-01 | 报名提交 | `RegistrationService.create`：`SELECT ... FOR UPDATE` 锁赛事行 → 校验 `status=open` → 插入报名 → 写审计 | `REPEATABLE_READ` | `SELECT ... FOR UPDATE` + `uk_registrations_active` + `uk_registrations_idem` | `Idempotency-Key` | 唯一键冲突/状态非法/审计失败 |
| TX-02 | 高校写 | `CollegeService.create/update/delete`：写高校 → 写审计 | `REPEATABLE_READ` | `uk_universities_code`；删除前查引用 | `Idempotency-Key` | 代码重复/被引用/审计失败 |
| TX-03 | 成绩录入 | `ResultService.create`：校验赛事 `ongoing` → 插入成绩 → 写审计 | `REPEATABLE_READ` | `uk_results_active` + `uk_results_idem` | `Idempotency-Key` | 重复/比分不一致/审计失败 |
| TX-04 | 积分计算 | `RankingService.calculate`：读生效规则 → 聚合成绩 → 批量 UPSERT `rankings` → 写审计 | `REPEATABLE_READ` | `uk_rankings_event_user` + `INSERT ... ON DUPLICATE KEY UPDATE` | `Idempotency-Key`（批次号） | 无成绩/无规则/计算异常 |
| TX-05 | 导出/统计 | `StatisticsService` 只读 + 审计（导出本期预留） | `READ_COMMITTED`（只读） | 无行锁 | — | 查询异常 |

### 5.2 并发控制代码（报名 TX-01）

```java
// src/main/java/edu/example/pingpong/service/RegistrationService.java（节选）
package edu.example.pingpong.service;

import edu.example.pingpong.dto.RegistrationCreateRequest;
import edu.example.pingpong.dto.RegistrationView;
import edu.example.pingpong.entity.Event;
import edu.example.pingpong.entity.Registration;
import edu.example.pingpong.exception.BusinessException;
import edu.example.pingpong.exception.ErrorCode;
import edu.example.pingpong.mapper.EventMapper;
import edu.example.pingpong.mapper.RegistrationMapper;
import edu.example.pingpong.security.CurrentUser;
import edu.example.pingpong.util.BizNoGenerator;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

@Service
public class RegistrationService {

    private final EventMapper eventMapper;
    private final RegistrationMapper registrationMapper;
    private final AuthzService authzService;
    private final AuditService auditService;
    private final IdempotencyService idempotencyService;

    public RegistrationService(EventMapper eventMapper, RegistrationMapper registrationMapper,
                               AuthzService authzService, AuditService auditService,
                               IdempotencyService idempotencyService) {
        this.eventMapper = eventMapper;
        this.registrationMapper = registrationMapper;
        this.authzService = authzService;
        this.auditService = auditService;
        this.idempotencyService = idempotencyService;
    }

    @Transactional(isolation = Isolation.REPEATABLE_READ, rollbackFor = Exception.class)
    public RegistrationView create(RegistrationCreateRequest req, CurrentUser user, String idempotencyKey) {
        // 1) 幂等：同键同体返回首次结果；同键异体 40902
        RegistrationView cached = idempotencyService.lookup(user.id(), "POST:/api/registrations", idempotencyKey, req, RegistrationView.class);
        if (cached != null) {
            return cached;
        }
        // 2) 归属：staff 仅本赛事
        authzService.requireEventWrite(req.eventId(), user.id(), user.role());
        // 3) 锁赛事行，校验状态
        Event event = eventMapper.selectByIdForUpdate(req.eventId());
        if (event == null) {
            throw new BusinessException(ErrorCode.NOT_FOUND, "资源不存在");
        }
        if (!"open".equals(event.getStatus())) {
            throw new BusinessException(ErrorCode.UNPROCESSABLE, "赛事当前状态不可报名");
        }
        // 4) 插入（唯一索引兜底）
        Registration reg = new Registration();
        reg.setRegistrationNo(BizNoGenerator.registrationNo());
        reg.setEventId(req.eventId());
        reg.setUserId(req.userId());
        reg.setStatus("pending");
        reg.setActiveFlag(1);
        reg.setIdempotencyKey(idempotencyKey);
        reg.setCreatedBy(user.id());
        try {
            registrationMapper.insert(reg);
        } catch (DuplicateKeyException e) {
            throw new BusinessException(ErrorCode.CONFLICT, "该用户已报名该赛事");
        }
        // 5) 审计（同事务）
        auditService.record(user.id(), user.username(), "create", "registrations", reg.getId(),
                "登记报名 " + reg.getRegistrationNo(), true);
        // 6) 缓存幂等结果
        RegistrationView view = RegistrationView.from(reg, null);
        idempotencyService.save(user.id(), "POST:/api/registrations", idempotencyKey, req, view);
        return view;
    }
}
```

```java
// src/main/java/edu/example/pingpong/mapper/EventMapper.java（节选）
package edu.example.pingpong.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import edu.example.pingpong.entity.Event;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;

public interface EventMapper extends BaseMapper<Event> {

    @Select("SELECT * FROM events WHERE id = #{id} FOR UPDATE")
    Event selectByIdForUpdate(@Param("id") Long id);
}
```

> 并发要点：`SELECT ... FOR UPDATE` 锁赛事行串行化同赛事报名；`uk_registrations_active` 兜底同用户同赛事；`uk_registrations_idem` 兜底重复提交；死锁（`1213`）由 `GlobalExceptionHandler` 捕获后返回 `50001` 并记 `[LOG-BE]`，不自动重试（本机演示规模，`[假设]` ASM-A07-07）。`[SE-DLD]`

### 5.3 积分计算事务（TX-04）

```java
// src/main/java/edu/example/pingpong/service/RankingService.java（节选）
package edu.example.pingpong.service;

import edu.example.pingpong.entity.MatchResult;
import edu.example.pingpong.entity.PointRule;
import edu.example.pingpong.entity.Ranking;
import edu.example.pingpong.exception.BusinessException;
import edu.example.pingpong.exception.ErrorCode;
import edu.example.pingpong.mapper.MatchResultMapper;
import edu.example.pingpong.mapper.PointRuleMapper;
import edu.example.pingpong.mapper.RankingMapper;
import edu.example.pingpong.security.CurrentUser;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

@Service
public class RankingService {

    private final MatchResultMapper resultMapper;
    private final PointRuleMapper ruleMapper;
    private final RankingMapper rankingMapper;
    private final AuthzService authzService;
    private final AuditService auditService;

    public RankingService(MatchResultMapper resultMapper, PointRuleMapper ruleMapper,
                          RankingMapper rankingMapper, AuthzService authzService,
                          AuditService auditService) {
        this.resultMapper = resultMapper;
        this.ruleMapper = ruleMapper;
        this.rankingMapper = rankingMapper;
        this.authzService = authzService;
        this.auditService = auditService;
    }

    @Transactional(isolation = Isolation.REPEATABLE_READ, rollbackFor = Exception.class)
    public int calculate(Long eventId, CurrentUser user) {
        authzService.requireEventWrite(eventId, user.id(), user.role());
        PointRule rule = ruleMapper.selectActive();
        if (rule == null) {
            throw new BusinessException(ErrorCode.UNPROCESSABLE, "未配置生效的积分规则");
        }
        List<MatchResult> results = resultMapper.selectActiveByEvent(eventId);
        if (results.isEmpty()) {
            throw new BusinessException(ErrorCode.UNPROCESSABLE, "该赛事暂无有效成绩");
        }
        // 聚合：按 registration -> user 计算积分
        Map<Long, Integer> pointsByUser = new HashMap<>();
        for (MatchResult r : results) {
            int pts = switch (r.getResult()) {
                case "win" -> rule.getWinPoints();
                case "lose" -> rule.getLosePoints();
                default -> rule.getWalkoverPoints();
            };
            pointsByUser.merge(r.getUserId(), pts, Integer::sum);
        }
        // 排序：积分降序，同分按 userId 升序（[假设] ASM-A07-08）
        List<Map.Entry<Long, Integer>> ordered = pointsByUser.entrySet().stream()
                .sorted(Comparator.<Map.Entry<Long, Integer>>comparingInt(Map.Entry::getValue).reversed()
                        .thenComparingLong(Map.Entry::getKey))
                .toList();
        int rank = 1;
        for (Map.Entry<Long, Integer> e : ordered) {
            Ranking rk = new Ranking();
            rk.setEventId(eventId);
            rk.setUserId(e.getKey());
            rk.setPoints(e.getValue());
            rk.setRankNo(rank++);
            rk.setRuleVersion(rule.getVersion());
            rk.setCalculatedAt(LocalDateTime.now());
            rankingMapper.upsert(rk);
        }
        auditService.record(user.id(), user.username(), "calculate", "rankings", eventId,
                "赛事 " + eventId + " 计算排名，规则 " + rule.getVersion() + "，" + ordered.size() + " 人", true);
        return ordered.size();
    }
}
```

```java
// src/main/java/edu/example/pingpong/mapper/RankingMapper.java（节选）
package edu.example.pingpong.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import edu.example.pingpong.entity.Ranking;
import org.apache.ibatis.annotations.Insert;

public interface RankingMapper extends BaseMapper<Ranking> {

    @Insert("INSERT INTO rankings (event_id, user_id, points, rank_no, rule_version, calculated_at, created_at) " +
            "VALUES (#{eventId}, #{userId}, #{points}, #{rankNo}, #{ruleVersion}, #{calculatedAt}, NOW()) " +
            "ON DUPLICATE KEY UPDATE points = VALUES(points), rank_no = VALUES(rank_no), " +
            "rule_version = VALUES(rule_version), calculated_at = VALUES(calculated_at)")
    int upsert(Ranking ranking);
}
```

> 说明：`MatchResult` 需冗余 `userId`（由 `registration_id` 关联得到）用于聚合；A05 `match_results` 无 `user_id` 列，聚合时通过 `registration_id` 查 `registrations.user_id`（`selectActiveByEvent` 联表返回 `userId`）。`[TRACE]`

### 5.4 迁移与回滚（交 A08）

| 版本 | 脚本 | 内容 | 回滚 |
| --- | --- | --- | --- |
| `V1.0.0` | `V1_0_0__init_schema.sql` | A05 第 2 节 DDL（9 表 + 3 视图） | `U1_0_0__drop_schema.sql`（仅测试库） |
| `V1.0.1` | `V1_0_1__seed_demo.sql` | A05 第 8 节种子（口令哈希由启动时 `DataInitializer` 生成替换） | `U1_0_1__delete_seed.sql` |
| `V1.1.0` | `V1_1_0__add_indexes.sql` | 补充 `idx_users_college_role_status_created`（`college_id, role, status, created_at DESC`） | `U1_1_0__drop_indexes.sql` |

> 迁移前必须执行 A05 第 6.2 节备份脚本；禁止无备份 `DROP`。`[SE-MAINT]`

---

## 6. 异常与校验 `[SE-CODING][SEC]`

### 6.1 `ErrorCode.java`

```java
package edu.example.pingpong.exception;

import org.springframework.http.HttpStatus;

public enum ErrorCode {
    OK(0, HttpStatus.OK, "OK"),
    BAD_REQUEST(40001, HttpStatus.BAD_REQUEST, "参数校验失败"),
    UNAUTHORIZED(40101, HttpStatus.UNAUTHORIZED, "登录已失效，请重新登录"),
    FORBIDDEN(40301, HttpStatus.FORBIDDEN, "无权限访问该资源"),
    NOT_FOUND(40401, HttpStatus.NOT_FOUND, "资源不存在"),
    CONFLICT(40901, HttpStatus.CONFLICT, "数据已存在"),
    IDEMPOTENCY_CONFLICT(40902, HttpStatus.CONFLICT, "幂等键已被不同请求使用"),
    UNPROCESSABLE(42201, HttpStatus.UNPROCESSABLE_ENTITY, "业务规则不满足"),
    TOO_MANY_REQUESTS(42901, HttpStatus.TOO_MANY_REQUESTS, "请求过于频繁，请稍后再试"),
    INTERNAL_ERROR(50001, HttpStatus.INTERNAL_SERVER_ERROR, "系统繁忙，请稍后重试");

    private final int code;
    private final HttpStatus status;
    private final String defaultMessage;

    ErrorCode(int code, HttpStatus status, String defaultMessage) {
        this.code = code;
        this.status = status;
        this.defaultMessage = defaultMessage;
    }

    public int code() { return code; }
    public HttpStatus status() { return status; }
    public String defaultMessage() { return defaultMessage; }
}
```

### 6.2 `BusinessException.java`

```java
package edu.example.pingpong.exception;

public class BusinessException extends RuntimeException {

    private final ErrorCode errorCode;

    public BusinessException(ErrorCode errorCode) {
        super(errorCode.defaultMessage());
        this.errorCode = errorCode;
    }

    public BusinessException(ErrorCode errorCode, String message) {
        super(message);
        this.errorCode = errorCode;
    }

    public ErrorCode getErrorCode() {
        return errorCode;
    }
}
```

### 6.3 `GlobalExceptionHandler.java`

```java
package edu.example.pingpong.exception;

import edu.example.pingpong.dto.ApiResponse;
import edu.example.pingpong.filter.TraceIdFilter;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.validation.FieldError;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.MissingRequestHeaderException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;

import java.util.stream.Collectors;

@RestControllerAdvice
public class GlobalExceptionHandler {

    private static final Logger log = LoggerFactory.getLogger(GlobalExceptionHandler.class);

    @ExceptionHandler(BusinessException.class)
    public ResponseEntity<ApiResponse<Void>> handleBusiness(BusinessException ex) {
        ErrorCode ec = ex.getErrorCode();
        log.warn("business_error code={} message={}", ec.code(), ex.getMessage());
        return ResponseEntity.status(ec.status())
                .body(ApiResponse.error(ec.code(), ex.getMessage(), TraceIdFilter.currentTraceId()));
    }

    @ExceptionHandler(MethodArgumentNotValidException.class)
    public ResponseEntity<ApiResponse<Void>> handleValidation(MethodArgumentNotValidException ex) {
        String msg = ex.getBindingResult().getFieldErrors().stream()
                .map(this::formatFieldError)
                .collect(Collectors.joining("；"));
        return ResponseEntity.status(ErrorCode.BAD_REQUEST.status())
                .body(ApiResponse.error(ErrorCode.BAD_REQUEST.code(),
                        "参数校验失败：" + msg, TraceIdFilter.currentTraceId()));
    }

    @ExceptionHandler({HttpMessageNotReadableException.class, MethodArgumentTypeMismatchException.class})
    public ResponseEntity<ApiResponse<Void>> handleBadRequest(Exception ex) {
        return ResponseEntity.status(ErrorCode.BAD_REQUEST.status())
                .body(ApiResponse.error(ErrorCode.BAD_REQUEST.code(),
                        "参数校验失败：请求格式错误", TraceIdFilter.currentTraceId()));
    }

    @ExceptionHandler(MissingRequestHeaderException.class)
    public ResponseEntity<ApiResponse<Void>> handleMissingHeader(MissingRequestHeaderException ex) {
        return ResponseEntity.status(ErrorCode.BAD_REQUEST.status())
                .body(ApiResponse.error(ErrorCode.BAD_REQUEST.code(),
                        "参数校验失败：缺少请求头 " + ex.getHeaderName(), TraceIdFilter.currentTraceId()));
    }

    @ExceptionHandler(Exception.class)
    public ResponseEntity<ApiResponse<Void>> handleUnknown(Exception ex) {
        // 不返回堆栈/SQL；仅日志记录异常类型与 traceId
        log.error("unhandled_error type={} message={}", ex.getClass().getSimpleName(), ex.getMessage());
        return ResponseEntity.status(ErrorCode.INTERNAL_ERROR.status())
                .body(ApiResponse.error(ErrorCode.INTERNAL_ERROR.code(),
                        ErrorCode.INTERNAL_ERROR.defaultMessage(), TraceIdFilter.currentTraceId()));
    }

    private String formatFieldError(FieldError fe) {
        return fe.getField() + " " + fe.getDefaultMessage();
    }
}
```

### 6.4 入参校验（DTO 注解示例）

```java
// src/main/java/edu/example/pingpong/dto/CollegeUpsertRequest.java
package edu.example.pingpong.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

public class CollegeUpsertRequest {

    @NotBlank(message = "不能为空")
    @Size(max = 32, message = "长度不能超过 32")
    @Pattern(regexp = "^[A-Za-z0-9_-]+$", message = "仅允许字母、数字、下划线、短横线")
    private String code;

    @NotBlank(message = "不能为空")
    @Size(max = 100, message = "长度不能超过 100")
    private String name;

    @NotBlank(message = "不能为空")```java
    @Size(max = 64, message = "长度不能超过 64")
    private String region;

    @Pattern(regexp = "^(active|inactive)$", message = "必须为 active 或 inactive")
    private String status;

    public String getCode() { return code; }
    public void setCode(String code) { this.code = code; }
    public String getName() { return name; }
    public void setName(String name) { this.name = name; }
    public String getRegion() { return region; }
    public void setRegion(String region) { this.region = region; }
    public String getStatus() { return status; }
    public void setStatus(String status) { this.status = status; }
}
```

```java
// src/main/java/edu/example/pingpong/dto/ResultCreateRequest.java
package edu.example.pingpong.dto;

import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

public class ResultCreateRequest {

    @NotNull(message = "不能为空")
    private Long eventId;

    @NotNull(message = "不能为空")
    private Long registrationId;

    @NotBlank(message = "不能为空")
    @Size(max = 32, message = "长度不能超过 32")
    private String round;

    private Long opponentRegistrationId;

    @NotNull(message = "不能为空")
    @Min(value = 0, message = "必须为非负整数")
    private Integer scoreA;

    @NotNull(message = "不能为空")
    @Min(value = 0, message = "必须为非负整数")
    private Integer scoreB;

    @NotBlank(message = "不能为空")
    @Pattern(regexp = "^(win|lose|walkover)$", message = "必须为 win/lose/walkover")
    private String result;

    public Long getEventId() { return eventId; }
    public void setEventId(Long eventId) { this.eventId = eventId; }
    public Long getRegistrationId() { return registrationId; }
    public void setRegistrationId(Long registrationId) { this.registrationId = registrationId; }
    public String getRound() { return round; }
    public void setRound(String round) { this.round = round; }
    public Long getOpponentRegistrationId() { return opponentRegistrationId; }
    public void setOpponentRegistrationId(Long opponentRegistrationId) { this.opponentRegistrationId = opponentRegistrationId; }
    public Integer getScoreA() { return scoreA; }
    public void setScoreA(Integer scoreA) { this.scoreA = scoreA; }
    public Integer getScoreB() { return scoreB; }
    public void setScoreB(Integer scoreB) { this.scoreB = scoreB; }
    public String getResult() { return result; }
    public void setResult(String result) { this.result = result; }
}
```

### 6.5 业务校验（service 层，与 A05 CHECK 对齐）

| 校验 | 位置 | 规则 | 错误码 |
| --- | --- | --- | --- |
| 高校代码唯一 | `CollegeService.create/update` | 查 `uk_universities_code` | `40901` |
| 高校被引用禁删 | `CollegeService.delete` | 查 `events.college_id`/`users.college_id` 计数 > 0 | `42201` |
| 用户名唯一 | `UserService.create` | 查 `uk_users_username` | `40901` |
| 赛事时间 | `EventService.create/update` | `endTime > startTime` | `42201` |
| 赛事状态流转 | `EventService.changeStatus` | 仅 `draft→open→ongoing→finished`，不可回退 | `42201` |
| 已结束赛事不可改关键字段 | `EventService.update` | `status=finished` 时禁改 `startTime/endTime/collegeId` | `42201` |
| 报名赛事状态 | `RegistrationService.create` | 赛事 `status=open` | `42201` |
| 报名唯一 | `RegistrationService.create` | `uk_registrations_active` | `40901` |
| 成绩赛事状态 | `ResultService.create` | 赛事 `status=ongoing` | `42201` |
| 成绩胜负与比分 | `ResultService.create/update` | `win→A>B`、`lose→A<B`、`walkover` 不限 | `42201` |
| 成绩唯一 | `ResultService.create` | `uk_results_active` | `40901` |
| 规则版本唯一 | `PointRuleService.create` | `uk_point_rules_version` | `40901` |
| 公告 PII | `AnnouncementService.create/update` | `PiiPatternDetector.containsPii(content)` | `42201` |
| 排序白名单 | `SortWhitelist.validate` | 字段不在白名单 | `40001` |
| 分页边界 | `PageQuery.validate` | `page≥1`、`1≤pageSize≤100` | `40001` |

---

## 7. `TDD-BE` 测试设计 `[SE-TEST][TRACE]`

> 先写失败测试（红）→ 实现 → 通过（绿）→ 重构。`mvn test` 执行；MockMvc + `@Transactional` 测试方法回滚；并发用唯一索引/`SELECT ... FOR UPDATE`。≥8 条用例与文件。

### 7.1 用例清单（12 条）

| TC-ID | 类型 | Given | When | Then | 覆盖 REQ/UC | 文件 |
| --- | --- | --- | --- | --- | --- | --- |
| TC-BE-01 | 正常 | 种子 `admin01`/`Demo@2026` | `POST /api/auth/login` | 200，`code=0`，返回 `token` 与 `user.role=admin` | REQ-01/UC-01 | `AuthControllerTest` |
| TC-BE-02 | 错误码 | 错误口令 | `POST /api/auth/login` | 401，`code=40101`，message 统一「账号或口令错误」 | REQ-01 | `AuthControllerTest` |
| TC-BE-03 | 权限 | `athlete01` 令牌 | `GET /api/users` | 403，`code=40301` | REQ-02/UC-02 | `AuthControllerTest` |
| TC-BE-04 | 正常 | `admin01` 令牌 | `POST /api/colleges`（`U004`） | 200，`code=0`，返回 `id` | REQ-03/UC-03 | `CollegeControllerTest` |
| TC-BE-05 | 唯一冲突 | 已存在 `U001` | `POST /api/colleges`（`U001`） | 409，`code=40901` | REQ-03/16 | `CollegeControllerTest` |
| TC-BE-06 | 被引用删除 | 高校 1 被赛事引用 | `DELETE /api/colleges/1` | 422，`code=42201` | REQ-03/16 | `CollegeControllerTest` |
| TC-BE-07 | 幂等 | `staff01` 令牌，`Idempotency-Key=K1` | 两次 `POST /api/registrations`（同体） | 两次均 200，`registrations` 仅 1 行 | REQ-06/UC-06 | `RegistrationControllerTest` |
| TC-BE-08 | 并发 | 赛事 `open`，两线程同 `eventId/userId` | 并发 `POST /api/registrations` | 仅 1 行成功，另一返回 `40901` | REQ-06/16 | `RegistrationControllerTest` |
| TC-BE-09 | 业务校验 | 赛事 `ongoing` | `POST /api/results`（`win` 但 `scoreA<scoreB`） | 422，`code=42201` | REQ-07/UC-07 | `ResultControllerTest` |
| TC-BE-10 | 幂等 | `staff01` 令牌，`Idempotency-Key=K2` | 两次 `POST /api/results`（同体） | 两次均 200，`match_results` 仅 1 行 | REQ-07 | `ResultControllerTest` |
| TC-BE-11 | 计算回滚 | 赛事无成绩 | `POST /api/rankings/calculate` | 422，`code=42201`，`rankings` 无新增 | REQ-10/UC-10 | `RankingControllerTest` |
| TC-BE-12 | 脱敏/无密钥 | 登录后查 `/api/users/4` | 响应体 | 不含 `passwordHash`/`phoneCipher`/`realName` 原文；含 `realNameMasked` | A01 RULE-05/`[SEC]` | `AuthControllerTest` |

### 7.2 测试基类（`MockMvcSupport.java`）

```java
// src/test/java/edu/example/pingpong/support/MockMvcSupport.java
package edu.example.pingpong.support;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.transaction.annotation.Transactional;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
@Transactional
public abstract class MockMvcSupport {

    @Autowired
    protected MockMvc mockMvc;

    @Autowired
    protected ObjectMapper objectMapper;

    protected String login(String username, String password) throws Exception {
        String body = objectMapper.writeValueAsString(
                java.util.Map.of("username", username, "password", password));
        MvcResult result = mockMvc.perform(post("/api/auth/login")
                        .contentType("application/json")
                        .content(body))
                .andExpect(status().isOk())
                .andReturn();
        String json = result.getResponse().getContentAsString();
        return objectMapper.readTree(json).path("data").path("token").asText();
    }
}
```

### 7.3 `AuthControllerTest.java`（TC-BE-01/02/03/12）

```java
// src/test/java/edu/example/pingpong/controller/AuthControllerTest.java
package edu.example.pingpong.controller;

import edu.example.pingpong.support.MockMvcSupport;
import org.junit.jupiter.api.Test;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class AuthControllerTest extends MockMvcSupport {

    @Test
    void tcBe01_loginSuccess() throws Exception {
        mockMvc.perform(post("/api/auth/login")
                        .contentType("application/json")
                        .content("{\"username\":\"admin01\",\"password\":\"Demo@2026\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(0))
                .andExpect(jsonPath("$.data.token").isNotEmpty())
                .andExpect(jsonPath("$.data.user.role").value("admin"))
                .andExpect(jsonPath("$.traceId").isNotEmpty());
    }

    @Test
    void tcBe02_loginWrongPassword() throws Exception {
        mockMvc.perform(post("/api/auth/login")
                        .contentType("application/json")
                        .content("{\"username\":\"admin01\",\"password\":\"Wrong@123\"}"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value(40101))
                .andExpect(jsonPath("$.message").value("账号或口令错误"));
    }

    @Test
    void tcBe03_athleteForbiddenUsers() throws Exception {
        String token = login("athlete01", "Demo@2026");
        mockMvc.perform(get("/api/users").header("Authorization", "Bearer " + token))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.code").value(40301));
    }

    @Test
    void tcBe12_userDetailMaskedNoSecret() throws Exception {
        String token = login("admin01", "Demo@2026");
        mockMvc.perform(get("/api/users/4").header("Authorization", "Bearer " + token))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.realNameMasked").value("运**"))
                .andExpect(jsonPath("$.data.passwordHash").doesNotExist())
                .andExpect(jsonPath("$.data.phoneCipher").doesNotExist())
                .andExpect(jsonPath("$.data.realName").doesNotExist());
    }
}
```

### 7.4 `CollegeControllerTest.java`（TC-BE-04/05/06）

```java
// src/test/java/edu/example/pingpong/controller/CollegeControllerTest.java
package edu.example.pingpong.controller;

import edu.example.pingpong.support.MockMvcSupport;
import org.junit.jupiter.api.Test;

import java.util.UUID;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class CollegeControllerTest extends MockMvcSupport {

    @Test
    void tcBe04_createCollege() throws Exception {
        String token = login("admin01", "Demo@2026");
        mockMvc.perform(post("/api/colleges")
                        .header("Authorization", "Bearer " + token)
                        .header("Idempotency-Key", UUID.randomUUID().toString())
                        .contentType("application/json")
                        .content("{\"code\":\"U004\",\"name\":\"示例大学D\",\"region\":\"西南\",\"status\":\"active\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(0))
                .andExpect(jsonPath("$.data.code").value("U004"));
    }

    @Test
    void tcBe05_duplicateCode() throws Exception {
        String token = login("admin01", "Demo@2026");
        mockMvc.perform(post("/api/colleges")
                        .header("Authorization", "Bearer " + token)
                        .header("Idempotency-Key", UUID.randomUUID().toString())
                        .contentType("application/json")
                        .content("{\"code\":\"U001\",\"name\":\"重复高校\",\"region\":\"华东\"}"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40901));
    }

    @Test
    void tcBe06_deleteReferencedCollege() throws Exception {
        String token = login("admin01", "Demo@2026");
        mockMvc.perform(delete("/api/colleges/1")
                        .header("Authorization", "Bearer " + token)
                        .header("Idempotency-Key", UUID.randomUUID().toString()))
                .andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.code").value(42201));
    }
}
```

### 7.5 `RegistrationControllerTest.java`（TC-BE-07/08）

```java
// src/test/java/edu/example/pingpong/controller/RegistrationControllerTest.java
package edu.example.pingpong.controller;

import edu.example.pingpong.support.MockMvcSupport;
import org.junit.jupiter.api.Test;

import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class RegistrationControllerTest extends MockMvcSupport {

    @Test
    void tcBe07_idempotentRegistration() throws Exception {
        String token = login("staff01", "Demo@2026");
        String key = UUID.randomUUID().toString();
        String body = "{\"eventId\":1,\"userId\":6}";
        for (int i = 0; i < 2; i++) {
            mockMvc.perform(post("/api/registrations")
                            .header("Authorization", "Bearer " + token)
                            .header("Idempotency-Key", key)
                            .contentType("application/json")
                            .content(body))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.code").value(0));
        }
    }

    @Test
    void tcBe08_concurrentDuplicateRegistration() throws Exception {
        String token = login("staff01", "Demo@2026");
        int threads = 2;
        ExecutorService pool = Executors.newFixedThreadPool(threads);
        CountDownLatch start = new CountDownLatch(1);
        AtomicInteger success = new AtomicInteger();
        AtomicInteger conflict = new AtomicInteger();
        for (int i = 0; i < threads; i++) {
            pool.submit(() -> {
                try {
                    start.await();
                    String key = UUID.randomUUID().toString();
                    mockMvc.perform(post("/api/registrations")
                                    .header("Authorization", "Bearer " + token)
                                    .header("Idempotency-Key", key)
                                    .contentType("application/json")
                                    .content("{\"eventId\":1,\"userId\":6}"))
                            .andDo(result -> {
                                int status = result.getResponse().getStatus();
                                if (status == 200) success.incrementAndGet();
                                else if (status == 409) conflict.incrementAndGet();
                            });
                } catch (Exception ignored) {
                }
            });
        }
        start.countDown();
        pool.shutdown();
        pool.awaitTermination(10, java.util.concurrent.TimeUnit.SECONDS);
        assertEquals(1, success.get());
        assertEquals(1, conflict.get());
    }
}
```

### 7.6 `ResultControllerTest.java`（TC-BE-09/10）

```java
// src/test/java/edu/example/pingpong/controller/ResultControllerTest.java
package edu.example.pingpong.controller;

import edu.example.pingpong.support.MockMvcSupport;
import org.junit.jupiter.api.Test;

import java.util.UUID;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class ResultControllerTest extends MockMvcSupport {

    @Test
    void tcBe09_resultScoreMismatch() throws Exception {
        String token = login("staff01", "Demo@2026");
        mockMvc.perform(post("/api/results")
                        .header("Authorization", "Bearer " + token)
                        .header("Idempotency-Key", UUID.randomUUID().toString())
                        .contentType("application/json")
                        .content("{\"eventId\":1,\"registrationId\":1,\"round\":\"QF\",\"scoreA\":1,\"scoreB\":3,\"result\":\"win\"}"))
                .andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.code").value(42201));
    }

    @Test
    void tcBe10_idempotentResult() throws Exception {
        String token = login("staff01", "Demo@2026");
        String key = UUID.randomUUID().toString();
        String body = "{\"eventId\":1,\"registrationId\":1,\"round\":\"QF\",\"opponentRegistrationId\":2,\"scoreA\":3,\"scoreB\":1,\"result\":\"win\"}";
        for (int i = 0; i < 2; i++) {
            mockMvc.perform(post("/api/results")
                            .header("Authorization", "Bearer " + token)
                            .header("Idempotency-Key", key)
                            .contentType("application/json")
                            .content(body))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.code").value(0));
        }
    }
}
```

### 7.7 `RankingControllerTest.java`（TC-BE-11）

```java
// src/test/java/edu/example/pingpong/controller/RankingControllerTest.java
package edu.example.pingpong.controller;

import edu.example.pingpong.support.MockMvcSupport;
import org.junit.jupiter.api.Test;

import java.util.UUID;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class RankingControllerTest extends MockMvcSupport {

    @Test
    void tcBe11_calculateWithoutResults() throws Exception {
        String token = login("admin01", "Demo@2026");
        mockMvc.perform(post("/api/rankings/calculate")
                        .header("Authorization", "Bearer " + token)
                        .header("Idempotency-Key", UUID.randomUUID().toString())
                        .contentType("application/json")
                        .content("{\"eventId\":2}"))
                .andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.code").value(42201));
    }
}
```

### 7.8 测试配置（`src/test/resources/application-test.yml`）

```yaml
spring:
  datasource:
    url: jdbc:mysql://127.0.0.1:3306/pingpong_league_test?useUnicode=true&characterEncoding=utf8&serverTimezone=Asia/Shanghai&useSSL=false&allowPublicKeyRetrieval=true
    username: ${DB_USERNAME:pingpong_app}
    password: ${DB_PASSWORD}
app:
  pii:
    aes-key: ${APP_PII_AES_KEY:test-aes-key-32bytes-0000000000}
    hmac-key: ${APP_PII_HMAC_KEY:test-hmac-key-0000000000000000}
logging:
  level:
    edu.example.pingpong: WARN
```

> 测试库 `pingpong_league_test` 由 A05 迁移脚本初始化；`@Transactional` 回滚保证用例隔离；并发用例（TC-BE-08）因跨线程不共享测试事务，需在测试库执行后清理（`@Sql` 或 `TestDataFactory` 重置）。`[SE-TEST]`

---

## 8. `LOG-BE` traceId 与日志安全 `[LOG-BE][SEC][TRACE]`

### 8.1 `TraceIdFilter.java`

```java
// src/main/java/edu/example/pingpong/filter/TraceIdFilter.java
package edu.example.pingpong.filter;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.MDC;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.UUID;

@Component
@Order(Ordered.HIGHEST_PRECEDENCE)
public class TraceIdFilter extends OncePerRequestFilter {

    public static final String TRACE_ID_HEADER = "X-Trace-Id";
    public static final String MDC_KEY = "traceId";

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response,
                                    FilterChain filterChain) throws ServletException, IOException {
        String traceId = request.getHeader(TRACE_ID_HEADER);
        if (traceId == null || traceId.isBlank() || traceId.length() > 64) {
            traceId = UUID.randomUUID().toString().replace("-", "").substring(0, 16);
        }
        MDC.put(MDC_KEY, traceId);
        response.setHeader(TRACE_ID_HEADER, traceId);
        long start = System.currentTimeMillis();
        try {
            filterChain.doFilter(request, response);
        } finally {
            long duration = System.currentTimeMillis() - start;
            // 仅记录方法、路径（不含 query 敏感值）、状态、耗时；不记请求体/响应体
            org.slf4j.LoggerFactory.getLogger(TraceIdFilter.class)
                    .info("request method={} path={} status={} durationMs={}",
                            request.getMethod(), request.getRequestURI(), response.getStatus(), duration);
            MDC.remove(MDC_KEY);
        }
    }

    public static String currentTraceId() {
        String id = MDC.get(MDC_KEY);
        return id == null ? "" : id;
    }
}
```

### 8.2 `AuthFilter.java`

```java
// src/main/java/edu/example/pingpong/filter/AuthFilter.java
package edu.example.pingpong.filter;

import edu.example.pingpong.dto.ApiResponse;
import edu.example.pingpong.exception.ErrorCode;
import edu.example.pingpong.security.CurrentUser;
import edu.example.pingpong.security.CurrentUserHolder;
import edu.example.pingpong.security.Session;
import edu.example.pingpong.security.SessionStore;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.Set;

@Component
@Order(Ordered.HIGHEST_PRECEDENCE + 10)
public class AuthFilter extends OncePerRequestFilter {

    private static final Set<String> PUBLIC_PATHS = Set.of(
            "/api/auth/login", "/api/healthz"
    );

    private final SessionStore sessionStore;
    private final ObjectMapper objectMapper;

    public AuthFilter(SessionStore sessionStore, ObjectMapper objectMapper) {
        this.sessionStore = sessionStore;
        this.objectMapper = objectMapper;
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response,
                                    FilterChain filterChain) throws ServletException, IOException {
        String path = request.getRequestURI();
        if (PUBLIC_PATHS.contains(path) || "OPTIONS".equalsIgnoreCase(request.getMethod())) {
            filterChain.doFilter(request, response);
            return;
        }
        String header = request.getHeader("Authorization");
        if (header == null || !header.startsWith("Bearer ")) {
            writeUnauthorized(response);
            return;
        }
        String token = header.substring(7).trim();
        Session session = sessionStore.get(token);
        if (session == null) {
            writeUnauthorized(response);
            return;
        }
        CurrentUser user = new CurrentUser(session.userId(), session.username(), session.role());
        CurrentUserHolder.set(user);
        try {
            filterChain.doFilter(request, response);
        } finally {
            CurrentUserHolder.clear();
        }
    }

    private void writeUnauthorized(HttpServletResponse response) throws IOException {
        response.setStatus(ErrorCode.UNAUTHORIZED.status().value());
        response.setContentType("application/json;charset=UTF-8");
        ApiResponse<Void> body = ApiResponse.error(ErrorCode.UNAUTHORIZED.code(),
                ErrorCode.UNAUTHORIZED.defaultMessage(), TraceIdFilter.currentTraceId());
        response.getWriter().write(objectMapper.writeValueAsString(body));
    }
}
```

### 8.3 日志字段与脱敏规则

| 字段 | 来源 | 示例 | 禁止 |
| --- | --- | --- | --- |
| `traceId` | MDC（`TraceIdFilter`） | `3f2a9c1e8b7d4a6f` | 不含用户信息 |
| `requestId` | 同 `traceId`（本机单请求） | 同上 | — |
| `service` | `spring.application.name` | `pingpong-league-backend` | — |
| `module` | 日志 logger 名 | `CollegeService` | — |
| `errorCode` | `ErrorCode.code()` | `40901` | — |
| `durationMs` | `TraceIdFilter` 计时 | `12` | — |
| 操作人 | `MaskUtil.maskUsername` | `u***01` | 不记明文账号 |
| 手机号 | `MaskUtil.maskPhone` | `138****8000` | 不记明文 |
| 邮箱 | `MaskUtil.maskEmail` | `li***@example.edu.cn` | 不记明文 |
| 姓名 | `MaskUtil.maskName` | `王**` | 不记明文 |
| 口令/令牌 | — | — | **永不记录** |
| SQL | MyBatis-Plus `NoLoggingImpl` | — | 不记 SQL 参数 |

```java
// src/main/java/edu/example/pingpong/security/MaskUtil.java
package edu.example.pingpong.security;

public final class MaskUtil {

    private MaskUtil() {}

    public static String maskUsername(String username) {
        if (username == null || username.isEmpty()) return "";
        if (username.length() <= 2) return username.charAt(0) + "***";
        return username.charAt(0) + "***" + username.substring(username.length() - 2);
    }

    public static String maskName(String name) {
        if (name == null || name.isEmpty()) return "";
        return name.charAt(0) + "**";
    }

    public static String maskPhone(String phone) {
        if (phone == null || phone.length() < 7) return "";
        return phone.substring(0, 3) + "****" + phone.substring(phone.length() - 4);
    }

    public static String maskEmail(String email) {
        if (email == null || !email.contains("@")) return "";
        int at = email.indexOf('@');
        String local = email.substring(0, at);
        String domain = email.substring(at);
        if (local.length() <= 2) return local.charAt(0) + "***" + domain;
        return local.substring(0, 2) + "***" + domain;
    }

    public static String maskStudentNo(String no) {
        if (no == null || no.length() < 4) return "";
        return no.substring(0, 2) + "****" + no.substring(no.length() - 2);
    }
}
```

### 8.4 PII 加解密与检测（`PiiCrypto` / `PiiPatternDetector`）

```java
// src/main/java/edu/example/pingpong/security/PiiCrypto.java
package edu.example.pingpong.security;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import javax.crypto.Cipher;
import javax.crypto.Mac;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.Base64;

@Component
public class PiiCrypto {

    private final SecretKeySpec aesKey;
    private final SecretKeySpec hmacKey;
    private final SecureRandom random = new SecureRandom();

    public PiiCrypto(@Value("${app.pii.aes-key}") String aesKeyBase64,
                     @Value("${app.pii.hmac-key}") String hmacKeyBase64) {
        this.aesKey = new SecretKeySpec(Base64.getDecoder().decode(aesKeyBase64), "AES");
        this.hmacKey = new SecretKeySpec(Base64.getDecoder().decode(hmacKeyBase64), "HmacSHA256");
    }

    public byte[] encrypt(String plain) {
        try {
            byte[] iv = new byte[12];
            random.nextBytes(iv);
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.ENCRYPT_MODE, aesKey, new GCMParameterSpec(128, iv));
            byte[] cipherText = cipher.doFinal(plain.getBytes(StandardCharsets.UTF_8));
            byte[] out = new byte[iv.length + cipherText.length];
            System.arraycopy(iv, 0, out, 0, iv.length);
            System.arraycopy(cipherText, 0, out, iv.length, cipherText.length);
            return out;
        } catch (Exception e) {
            throw new IllegalStateException("PII 加密失败");
        }
    }

    public String decrypt(byte[] data) {
        try {
            byte[] iv = new byte[12];
            System.arraycopy(data, 0, iv, 0, 12);
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.DECRYPT_MODE, aesKey, new GCMParameterSpec(128, iv));
            return new String(cipher.doFinal(data, 12, data.length - 12), StandardCharsets.UTF_8);
        } catch (Exception e) {
            throw new IllegalStateException("PII 解密失败");
        }
    }

    public String hmac(String plain) {
        try {
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init(hmacKey);
            byte[] digest = mac.doFinal(plain.getBytes(StandardCharsets.UTF_8));
            StringBuilder sb = new StringBuilder();
            for (byte b : digest) sb.append(String.format("%02x", b));
            return sb.toString();
        } catch (Exception e) {
            throw new IllegalStateException("PII 哈希失败");
        }
    }
}
```

```java
// src/main/java/edu/example/pingpong/security/PiiPatternDetector.java
package edu.example.pingpong.security;

import java.util.regex.Pattern;

public final class PiiPatternDetector {

    private static final Pattern PHONE = Pattern.compile("1[3-9]\\d{9}");
    private static final Pattern EMAIL = Pattern.compile("[\\w.+-]+@[\\w-]+\\.[\\w.]+");
    private static final Pattern ID_CARD = Pattern.compile("\\d{17}[\\dXx]");

    private PiiPatternDetector() {}

    public static boolean containsPii(String text) {
        if (text == null || text.isEmpty()) return false;
        return PHONE.matcher(text).find()
                || EMAIL.matcher(text).find()
                || ID_CARD.matcher(text).find();
    }
}
```

> 密钥从环境变量读取（Base64 编码 32 字节）；`PiiCrypto` 仅用于 `users` 的 `*_cipher`/`*_hash` 列；响应永不返回密文/哈希。`[SEC]`

---

## 9. 可运行骨架与最小闭环 `[SE-CODING][STACK]`

### 9.1 启动与健康检查

| 步骤 | 命令 | 说明 |
| --- | --- | --- |
| 初始化数据库 | `mysql -u root -p < src/main/resources/db/migration/V1_0_0__init_schema.sql` | 建库建表| 初始化种子 | `mysql -u root -p pingpong_league < src/main/resources/db/migration/V1_0_1__seed_demo.sql` | 种子数据（口令哈希由启动时替换） |
| 设置环境变量 | `export DB_PASSWORD=*** APP_PII_AES_KEY=*** APP_PII_HMAC_KEY=***` | 禁止写入代码/仓库 |
| 启动 | `mvn spring-boot:run` | 监听 `127.0.0.1:8080` |
| 健康检查 | `curl http://127.0.0.1:8080/api/healthz` | 返回 `{"code":0,"data":{"status":"UP",...}}` |
| 打包 | `mvn -DskipTests package && java -jar target/pingpong-league-backend-1.0.0.jar` | 本机单机进程 |
| 测试 | `mvn test` | 12 条用例，MockMvc + 事务回滚 |

### 9.2 最小闭环（登录 → 高校 → 赛事 → 报名 → 成绩 → 排名 → 公告 → 统计）

```bash
# 1) 登录（admin01 / Demo@2026）
TOKEN=$(curl -s -X POST http://127.0.0.1:8080/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin01","password":"Demo@2026"}' | jq -r '.data.token')

# 2) 新增高校
curl -s -X POST http://127.0.0.1:8080/api/colleges \
  -H "Authorization: Bearer $TOKEN" -H "Idempotency-Key: $(uuidgen)" \
  -H 'Content-Type: application/json' \
  -d '{"code":"U004","name":"示例大学D","region":"西南","status":"active"}'

# 3) 创建赛事（staff01 登录后）
STAFF_TOKEN=$(curl -s -X POST http://127.0.0.1:8080/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"staff01","password":"Demo@2026"}' | jq -r '.data.token')
curl -s -X POST http://127.0.0.1:8080/api/events \
  -H "Authorization: Bearer $STAFF_TOKEN" -H "Idempotency-Key: $(uuidgen)" \
  -H 'Content-Type: application/json' \
  -d '{"name":"2026 示例大学A联赛","startTime":"2026-03-01T09:00:00","endTime":"2026-03-03T18:00:00","location":"示例大学A体育馆","format":"single_elimination","collegeId":1}'

# 4) 赛事发布（draft → open）
curl -s -X PATCH http://127.0.0.1:8080/api/events/1/status \
  -H "Authorization: Bearer $STAFF_TOKEN" -H "Idempotency-Key: $(uuidgen)" \
  -H 'Content-Type: application/json' -d '{"status":"open"}'

# 5) 登记报名
curl -s -X POST http://127.0.0.1:8080/api/registrations \
  -H "Authorization: Bearer $STAFF_TOKEN" -H "Idempotency-Key: $(uuidgen)" \
  -H 'Content-Type: application/json' -d '{"eventId":1,"userId":6}'

# 6) 审核通过
curl -s -X PATCH http://127.0.0.1:8080/api/registrations/5/status \
  -H "Authorization: Bearer $STAFF_TOKEN" -H "Idempotency-Key: $(uuidgen)" \
  -H 'Content-Type: application/json' -d '{"status":"confirmed"}'

# 7) 赛事进行中（open → ongoing）
curl -s -X PATCH http://127.0.0.1:8080/api/events/1/status \
  -H "Authorization: Bearer $STAFF_TOKEN" -H "Idempotency-Key: $(uuidgen)" \
  -H 'Content-Type: application/json' -d '{"status":"ongoing"}'

# 8) 录入成绩
curl -s -X POST http://127.0.0.1:8080/api/results \
  -H "Authorization: Bearer $STAFF_TOKEN" -H "Idempotency-Key: $(uuidgen)" \
  -H 'Content-Type: application/json' \
  -d '{"eventId":1,"registrationId":1,"round":"R16","opponentRegistrationId":2,"scoreA":3,"scoreB":1,"result":"win"}'

# 9) 计算排名
curl -s -X POST http://127.0.0.1:8080/api/rankings/calculate \
  -H "Authorization: Bearer $STAFF_TOKEN" -H "Idempotency-Key: $(uuidgen)" \
  -H 'Content-Type: application/json' -d '{"eventId":1}'

# 10) 查看排名榜
curl -s "http://127.0.0.1:8080/api/rankings?eventId=1&page=1&pageSize=10" \
  -H "Authorization: Bearer $TOKEN"

# 11) 发布公告
curl -s -X POST http://127.0.0.1:8080/api/announcements \
  -H "Authorization: Bearer $TOKEN" -H "Idempotency-Key: $(uuidgen)" \
  -H 'Content-Type: application/json' \
  -d '{"eventId":1,"title":"报名通知","content":"请于 2026-02-20 前完成报名。","status":"published"}'

# 12) 统计
curl -s "http://127.0.0.1:8080/api/statistics?collegeId=1" \
  -H "Authorization: Bearer $TOKEN"
```

### 9.3 关键控制器示例（`CollegeController.java`）

```java
// src/main/java/edu/example/pingpong/controller/CollegeController.java
package edu.example.pingpong.controller;

import edu.example.pingpong.dto.ApiResponse;
import edu.example.pingpong.dto.CollegeUpsertRequest;
import edu.example.pingpong.dto.CollegeView;
import edu.example.pingpong.dto.PageResult;
import edu.example.pingpong.filter.TraceIdFilter;
import edu.example.pingpong.security.CurrentUser;
import edu.example.pingpong.security.CurrentUserHolder;
import edu.example.pingpong.service.CollegeService;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.*;

import java.util.List;

@RestController
@RequestMapping("/api/colleges")
public class CollegeController {

    private final CollegeService collegeService;

    public CollegeController(CollegeService collegeService) {
        this.collegeService = collegeService;
    }

    @GetMapping
    public ApiResponse<PageResult<CollegeView>> list(
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "10") int pageSize,
            @RequestParam(required = false) String name,
            @RequestParam(required = false) String region,
            @RequestParam(required = false) String status,
            @RequestParam(required = false) String sort,
            @RequestParam(required = false) String order) {
        return ApiResponse.ok(collegeService.list(page, pageSize, name, region, status, sort, order),
                TraceIdFilter.currentTraceId());
    }

    @GetMapping("/options")
    public ApiResponse<List<CollegeView>> options() {
        return ApiResponse.ok(collegeService.options(), TraceIdFilter.currentTraceId());
    }

    @GetMapping("/{id}")
    public ApiResponse<CollegeView> detail(@PathVariable Long id) {
        return ApiResponse.ok(collegeService.detail(id), TraceIdFilter.currentTraceId());
    }

    @PostMapping
    public ApiResponse<CollegeView> create(@Valid @RequestBody CollegeUpsertRequest req,
                                           @RequestHeader("Idempotency-Key") String idempotencyKey) {
        CurrentUser user = CurrentUserHolder.get();
        return ApiResponse.ok(collegeService.create(req, user, idempotencyKey), TraceIdFilter.currentTraceId());
    }

    @PutMapping("/{id}")
    public ApiResponse<CollegeView> update(@PathVariable Long id,
                                           @Valid @RequestBody CollegeUpsertRequest req,
                                           @RequestHeader("Idempotency-Key") String idempotencyKey) {
        CurrentUser user = CurrentUserHolder.get();
        return ApiResponse.ok(collegeService.update(id, req, user, idempotencyKey), TraceIdFilter.currentTraceId());
    }

    @DeleteMapping("/{id}")
    public ApiResponse<Void> delete(@PathVariable Long id,
                                    @RequestHeader("Idempotency-Key") String idempotencyKey) {
        CurrentUser user = CurrentUserHolder.get();
        collegeService.delete(id, user, idempotencyKey);
        return ApiResponse.ok(null, TraceIdFilter.currentTraceId());
    }
}
```

### 9.4 `ApiResponse.java` 与 `PageResult.java`

```java
// src/main/java/edu/example/pingpong/dto/ApiResponse.java
package edu.example.pingpong.dto;

public class ApiResponse<T> {

    private int code;
    private String message;
    private T data;
    private String traceId;

    public ApiResponse() {}

    public ApiResponse(int code, String message, T data, String traceId) {
        this.code = code;
        this.message = message;
        this.data = data;
        this.traceId = traceId;
    }

    public static <T> ApiResponse<T> ok(T data, String traceId) {
        return new ApiResponse<>(0, "OK", data, traceId);
    }

    public static <T> ApiResponse<T> error(int code, String message, String traceId) {
        return new ApiResponse<>(code, message, null, traceId);
    }

    public int getCode() { return code; }
    public void setCode(int code) { this.code = code; }
    public String getMessage() { return message; }
    public void setMessage(String message) { this.message = message; }
    public T getData() { return data; }
    public void setData(T data) { this.data = data; }
    public String getTraceId() { return traceId; }
    public void setTraceId(String traceId) { this.traceId = traceId; }
}
```

```java
// src/main/java/edu/example/pingpong/dto/PageResult.java
package edu.example.pingpong.dto;

import java.util.List;

public class PageResult<T> {

    private List<T> list;
    private long total;
    private int page;
    private int pageSize;

    public PageResult() {}

    public PageResult(List<T> list, long total, int page, int pageSize) {
        this.list = list;
        this.total = total;
        this.page = page;
        this.pageSize = pageSize;
    }

    public List<T> getList() { return list; }
    public void setList(List<T> list) { this.list = list; }
    public long getTotal() { return total; }
    public void setTotal(long total) { this.total = total; }
    public int getPage() { return page; }
    public void setPage(int page) { this.page = page; }
    public int getPageSize() { return pageSize; }
    public void setPageSize(int pageSize) { this.pageSize = pageSize; }
}
```

### 9.5 `HealthController.java`

```java
// src/main/java/edu/example/pingpong/controller/HealthController.java
package edu.example.pingpong.controller;

import edu.example.pingpong.dto.ApiResponse;
import edu.example.pingpong.filter.TraceIdFilter;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.time.LocalDateTime;
import java.util.Map;

@RestController
@RequestMapping("/api")
public class HealthController {

    @GetMapping("/healthz")
    public ApiResponse<Map<String, Object>> healthz() {
        return ApiResponse.ok(Map.of("status", "UP", "timestamp", LocalDateTime.now().toString()),
                TraceIdFilter.currentTraceId());
    }
}
```

### 9.6 幂等与排序白名单工具

```java
// src/main/java/edu/example/pingpong/util/SortWhitelist.java
package edu.example.pingpong.util;

import edu.example.pingpong.exception.BusinessException;
import edu.example.pingpong.exception.ErrorCode;

import java.util.Map;
import java.util.Set;

public final class SortWhitelist {

    private static final Map<String, Set<String>> WHITELIST = Map.of(
            "colleges", Set.of("name", "code", "createdAt"),
            "users", Set.of("createdAt", "username", "role"),
            "events", Set.of("startTime", "endTime", "createdAt"),
            "registrations", Set.of("createdAt", "status"),
            "results", Set.of("createdAt", "round"),
            "point-rules", Set.of("createdAt", "version"),
            "rankings", Set.of("points", "rankNo"),
            "announcements", Set.of("publishedAt", "createdAt"),
            "audit-logs", Set.of("createdAt", "action")
    );

    private static final Map<String, String> COLUMN_MAP = Map.ofEntries(
            Map.entry("name", "name"), Map.entry("code", "code"),
            Map.entry("createdAt", "created_at"), Map.entry("username", "username"),
            Map.entry("role", "role"), Map.entry("startTime", "start_time"),
            Map.entry("endTime", "end_time"), Map.entry("status", "status"),
            Map.entry("round", "round"), Map.entry("version", "version"),
            Map.entry("points", "points"), Map.entry("rankNo", "rank_no"),
            Map.entry("publishedAt", "published_at"), Map.entry("action", "action")
    );

    private SortWhitelist() {}

    public static String resolve(String resource, String sort, String order) {
        if (sort == null || sort.isBlank()) {
            return null;
        }
        Set<String> allowed = WHITELIST.get(resource);
        if (allowed == null || !allowed.contains(sort)) {
            throw new BusinessException(ErrorCode.BAD_REQUEST, "参数校验失败：排序字段不在白名单");
        }
        String column = COLUMN_MAP.get(sort);
        String dir = "asc".equalsIgnoreCase(order) ? "ASC" : "DESC";
        return column + " " + dir;
    }
}
```

```java
// src/main/java/edu/example/pingpong/service/IdempotencyService.java
package edu.example.pingpong.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import edu.example.pingpong.exception.BusinessException;
import edu.example.pingpong.exception.ErrorCode;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

@Service
public class IdempotencyService {

    private record Entry(String bodyHash, String responseJson, long expiresAt) {}

    private final Map<String, Entry> store = new ConcurrentHashMap<>();
    private final ObjectMapper objectMapper;
    private final long ttlMillis;

    public IdempotencyService(ObjectMapper objectMapper,
                              @Value("${app.idempotency.ttl-hours:24}") long ttlHours) {
        this.objectMapper = objectMapper;
        this.ttlMillis = ttlHours * 3600_000L;
    }

    public <T> T lookup(Long userId, String op, String key, Object request, Class<T> type) {
        if (key == null || key.isBlank()) {
            throw new BusinessException(ErrorCode.BAD_REQUEST, "参数校验失败：缺少 Idempotency-Key");
        }
        String cacheKey = userId + "|" + op + "|" + key;
        Entry entry = store.get(cacheKey);
        if (entry == null) {
            return null;
        }
        if (entry.expiresAt() < System.currentTimeMillis()) {
            store.remove(cacheKey);
            return null;
        }
        String bodyHash = hash(request);
        if (!entry.bodyHash().equals(bodyHash)) {
            throw new BusinessException(ErrorCode.IDEMPOTENCY_CONFLICT, "幂等键已被不同请求使用");
        }
        try {
            return objectMapper.readValue(entry.responseJson(), type);
        } catch (Exception e) {
            throw new BusinessException(ErrorCode.INTERNAL_ERROR, "幂等缓存解析失败");
        }
    }

    public void save(Long userId, String op, String key, Object request, Object response) {
        String cacheKey = userId + "|" + op + "|" + key;
        try {
            String json = objectMapper.writeValueAsString(response);
            store.put(cacheKey, new Entry(hash(request), json, System.currentTimeMillis() + ttlMillis));
        } catch (Exception e) {
            // 缓存失败不阻断主流程
        }
    }

    private String hash(Object request) {
        try {
            String json = objectMapper.writeValueAsString(request);
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            byte[] digest = md.digest(json.getBytes(StandardCharsets.UTF_8));
            StringBuilder sb = new StringBuilder();
            for (byte b : digest) sb.append(String.format("%02x", b));
            return sb.toString();
        } catch (Exception e) {
            return "";
        }
    }
}
```

> 幂等缓存为内存实现（本机单机，`[假设]` ASM-A07-09）；重启后失效，可接受。`[SE-DLD]`

---

## 10. 评分点与门禁落点 `[TRACE]`

| 代码 | 落点 | 证据 |
| --- | --- | --- |
| `SE-HLD` | 第 4 节分层/目录、第 5 节事务边界、第 3 节鉴权架构 | 目录树、TX 表、权限矩阵 |
| `SE-DLD` | 第 1 节 `DIFF-API`、第 2 节契约/错误码/分页/幂等、第 3 节 RBAC/归属、第 5 节并发 | DIFF-API 表、OpenAPI 片段、`AuthzService`、`RegistrationService` |
| `SE-CODING` | 第 4 节配置/入口、第 6 节异常/校验、第 8 节 traceId/脱敏、第 9 节骨架/最小闭环 | 完整代码块、`pom.xml`、`application.yml` |
| `SE-TEST` | 第 7 节 12 条用例（MockMvc + 事务回滚 + 并发） | 测试类、`MockMvcSupport`、`application-test.yml` |
| `STACK` | 第 0 节技术栈裁决、`pom.xml` 依赖、MyBatis-Plus 配置 | 仅声明栈，无 Redis/JWT 库 |
| `TRACE` | 第 1 节 DIFF-API、第 8 节 traceId 贯穿、第 11 节映射 | API-ID、`TraceIdFilter`、映射表 |
| `SEC` | 第 3 节 RBAC/归属/审计、第 6 节校验、第 8 节脱敏/密钥、第 9 节无明文密钥 | `AuthFilter`、`MaskUtil`、`PiiCrypto`、环境变量 |

---

## 11. 上游 ID → 本阶段 ID 映射 `[TRACE]`

| 上游 ID | 本阶段 ID | 说明 |
| --- | --- | --- |
| A06 API-01~37 | 第 1 节 `DIFF-API` 逐项裁决；第 2 节契约 | 采纳/修改/新增 |
| A06 API-38~42（新增） | 第 2.2 节资源表 | 重置口令/健康检查/下拉/生效规则 |
| A02 REQ-01/17/22 | `AuthController`、`AuthService`、`SessionStore` | 登录/退出/首页 |
| A02 REQ-02/20 | `AuthFilter`、`AuthzService`、`GlobalExceptionHandler` | RBAC/越权/异常 |
| A02 REQ-03/16 | `CollegeController/Service`、`uk_universities_code` | 高校管理 |
| A02 REQ-04 | `UserController/Service`、`PiiCrypto` | 用户管理/掩码 |
| A02 REQ-05 | `EventController/Service`、状态机 | 赛事管理 |
| A02 REQ-06 | `RegistrationController/Service`、`selectByIdForUpdate` | 报名/并发 |
| A02 REQ-07/08 | `ResultController/Service`、胜负校验 | 成绩管理 |
| A02 REQ-09/10/11 | `PointRuleController/Service`、`RankingController/Service` | 规则/计算/排名 |
| A02 REQ-12/18 | `AnnouncementController/Service`、`PiiPatternDetector` | 公告 |
| A02 REQ-13/19 | `StatisticsController/Service` | 统计 |
| A02 REQ-14 | `AuditLogController/Service`、`AuditService` | 审计 |
| A04 D3 四层 | 第 4 节分层 | 架构对齐 |
| A04 D4 顺序图 | 第 5 节 TX-01、第 9.2 最小闭环 | 交互时序 |
| A05 表/字段/约束/索引 | 第 5 节 TX、第 6 节校验、`entity`/`mapper` | 数据库对齐 |
| A05 TX-01~05 | 第 5.1 节 TX 表 | 事务边界 |
| A01 RULE-01~10 | 第 3/6/8 节 | 安全落点 |
| A01 MASK-01~10 | `MaskUtil`、DTO 仅掩码字段 | 脱敏展示 |

---

## 12. 假设与待确认 `[TRACE]`

| 假设 ID | 内容 | 确认人 | 影响 |
| --- | --- | --- | --- |
| ASM-A07-01 | 会话令牌 TTL 7200s、滑动续期 1800s | STK-01/STK-04 | 影响 `SessionStore` 配置 |
| ASM-A07-02 | 登录失败限流 5 次/分钟（内存计数） | STK-01 | 影响 `AuthService` |
| ASM-A07-03 | 幂等缓存 TTL 24h（内存实现，重启失效） | STK-01 | 影响 `IdempotencyService` |
| ASM-A07-04 | 时间统一东八区、ISO-8601 无时区 | STK-01 | 影响 Jackson 配置 |
| ASM-A07-05 | 导出功能（REQ-15）本期仅预留审计动作，不实现文件导出接口 | STK-01/STK-04 | 影响 API 范围 |
| ASM-A07-06 | 审计写入与业务同事务；审计失败回滚主流程 | STK-01 | 影响 TX 边界 |
| ASM-A07-07 | 死锁不自动重试，返回 `50001` | STK-01 | 影响并发策略 |
| ASM-A07-08 | 排名同分按 `userId` 升序 | STK-01/STK-04 | 影响 `RankingService` |
| ASM-A07-09 | 幂等缓存内存实现（无 Redis） | STK-01 | 影响部署 |
| ASM-A07-10 | 评阅教师不建业务账号（承接 A02 ASM-13） | STK-04 | 影响角色 |
| ASM-A07-11 | 口令强度 8–64 含字母+数字 | STK-01 | 影响校验 |
| ASM-A07-12 | `staff` 赛事范围 = `events.created_by = 本人` | STK-01/STK-02 | 影响 `AuthzService` |

| 编号 | 待确认项 | 确认人 | 状态 |
| --- | --- | --- | --- |
| Q-A07-01 | 会话令牌 TTL/滑动续期是否合适 | STK-01 | `[假设]` 待确认 |
| Q-A07-02 | 导出功能是否本期实现（ASM-A07-05） | STK-01/STK-04 | `[假设]` 待确认 |
| Q-A07-03 | 排名同分排序规则（ASM-A07-08） | STK-01/STK-04 | `[假设]` 待确认 |
| Q-A07-04 | `staff` 赛事范围口径（ASM-A07-12） | STK-02 | `[假设]` 待确认 |
| Q-A07-05 | 审计失败是否回滚主流程（ASM-A07-06） | STK-01 | `[假设]` 待确认 |

---

## 交接摘要

**关键结论**
1. **DIFF-API 定稿**：A06 `API-01~37` 逐项裁决（采纳 27、修改 11、新增 5：API-38~42），修改集中在排序白名单、角色强制过滤、错误码统一 `42201`、响应字段补充；第 2 节为唯一契约，OpenAPI 3.1 片段已给出。`[SE-DLD][TRACE]`
2. **鉴权/RBAC 落地**：Bearer 不透明令牌 + 内存会话（TTL 7200s、退出即失效、停用即失效）；三角色权限矩阵 + 资源归属（staff 本赛事、athlete 仅本人）；越权 `40301`、未登录 `40101`；敏感操作审计同事务写入 `audit_logs`。`[SEC]`
3. **分层与事务对齐 A05**：`controller → service → mapper → entity` 单向依赖；TX-01~05 与 A05 一致，报名用 `SELECT ... FOR UPDATE` + `uk_registrations_active`/`uk_registrations_idem`，成绩用 `uk_results_active`，排名用 `INSERT ... ON DUPLICATE KEY UPDATE`。`[SE-HLD][SE-DLD]`
4. **异常/traceId/脱敏**：`@RestControllerAdvice` 统一 `{code,message,data,traceId}`，不返回堆栈/SQL；`TraceIdFilter` 生成/透传 `X-Trace-Id` 写入 MDC；`MaskUtil`/`PiiCrypto`/`PiiPatternDetector` 保证 L3 不进日志/响应；密钥全部环境变量。`[SE-CODING][SEC][LOG-BE]`
5. **TDD 与骨架**：12 条用例（正常/错误码/权限/唯一/被引用/幂等/并发/业务校验/回滚/脱敏）先失败后通过，`mvn test` + MockMvc + 事务回滚；`mvn spring-boot:run` 启动，`GET /api/healthz` 健康检查，第 9.2 节最小闭环覆盖登录→高校→赛事→报名→成绩→排名→公告→统计。`[SE-TEST][STACK]`

**交给下游的 ID/产物清单**
- 给 **A08 版本管理**：后端模块与依赖（`pom.xml`）、接口版本基线（第 2 节契约 + `docs/openapi.yaml`）、迁移脚本 `V1.0.0/V1.0.1/V1.1.0` 与回滚顺序（第 5.4 节）、发布/回滚单元（后端 jar + 数据库迁移）。
- 给 **A09 日志规范**：`TraceIdFilter`/`AuthFilter` 字段（traceId/requestId/service/module/errorCode/durationMs）、`AuditService` 动作清单（第 3.4 节）、`MaskUtil` 脱敏规则（第 8.3 节）、`logback-spring.xml` 模式。
- 给 **A10 安全质量**：鉴权/RBAC/归属（第 3 节）、输入校验（第 6 节）、事务/并发（第 5 节）、异常处理（第 6 节）、接口清单（第 2.2 节）、密钥环境变量（第 4.3 节）、PII 加解密（第 8.4 节）。
- 给 **A11 文档对齐**：`DIFF-API`（第 1 节）、OpenAPI 片段（第 2.5 节）、运行说明（第 9.1 节）、测试用例与证据（第 7 节）、错误码表（第 2.3 节）。
- 给 **A12 变更感知**：接口/服务契约基线（第 1/2 节）、表结构/迁移基线（第 5.4 节）、角色权限基线（第 3.2 节）。

**待确认假设**：ASM-A07-01~12（令牌 TTL、登录限流、幂等缓存、时区、导出范围、审计事务、死锁策略、同分排序、内存幂等、评阅角色、口令强度、staff 赛事范围），确认人见第 12 节；Q-A07-01~05 见第 12 节。