# A10 安全质量基线 · 基于 Spring Boot + Vue 的高校乒乓球赛事管理系统

> 指纹 `ZC-2608 / A10 / 50ca7e96` ｜ 标准档 ｜ 上游：A01 `a0ea8254`、A02 `4079ea40`、A03 `473e38c6`、A04 `67ba2360`、A05 `f72054fa`、A06 `cf4dbe1a`、A07 `28bf0ba6`、A08 `e90b4638`、A09 `774c9832`
> 唯一事实来源：第 2 节项目上下文 + A01–A09 产物；缺失信息标 `[假设]` 并列入第 8 节待确认。
> 标注约定：`[SEC]` 安全合规、`[TRACE]` 全链路追溯、`[SE-TEST]` 测试验证、`[SE-MAINT]` 运行维护、`[PM-QUALITY]` 质量管理、`[PM-RISK]` 风险管理、`[STACK]` 技术栈适配。

---

## 0. 口径与裁决

| 项 | 裁决 | 依据 |
| --- | --- | --- |
| 部署形态 | 本机单机进程：`mvn spring-boot:run` 或 `java -jar target/*.jar`（默认 8080），**仅监听 `127.0.0.1`**；无 Nginx、无容器、无云服务 | 第 2 节；`[STACK]` |
| 服务名 | `zc-2608-api`（后端）、`zc-2608-web`（前端） | A09 第 0 节 |
| 数据库 | MySQL 8.0，库 `pingpong_league`，9 表（`universities`/`users`/`events`/`registrations`/`match_results`/`rankings`/`announcements`/`audit_logs`/`point_rules`） | A05 第 0 节 |
| 角色 | `admin`/`staff`/`athlete`；评阅教师为只读验收角色，不建业务账号 | A02、A06、A07 |
| 鉴权 | Bearer Token（`Authorization: Bearer <token>`），服务端内存会话（`ConcurrentHashMap` + 过期清理），不落库、不入日志 | A07 第 0 节 |
| 密钥 | `DB_PASSWORD`、`APP_SESSION_SECRET`、`APP_PII_AES_KEY`、`APP_PII_HMAC_KEY` 全部环境变量读取，代码/仓库/响应/日志零明文 | A07 第 0 节；`[SEC]` |
| 日志 | 单行 JSON 落 `logs/zc-2608-api.log`；告警落 `logs/zc-2608-alert.log`；无外部日志平台 | A09 第 0 节 |
| 新增依赖 | **无**（本环节不引入任何新依赖或外部服务；安全测试使用 A07 已声明的 `spring-boot-starter-test`、`spring-security-test`） | 第 6 节；`[STACK]` |
| 证据口径 | 本文件所有「证据」均为**待执行后回填的路径/命令/记录**；未执行项一律标 `未验证`，不写「已通过」 | 第 9 节禁止事项；`[PM-QUALITY]` |

---

## 1. `THREAT` 资产、信任边界与 STRIDE 威胁表 `[SEC][TRACE][PM-RISK]`

### 1.1 资产清单（`ASSET-01~10`）

| ASSET-ID | 资产 | 载体 | 分级（A01） | 归属/责任 | 关联上游 |
| --- | --- | --- | --- | --- | --- |
| ASSET-01 | 用户与真实账号（`users.username`、口令哈希、角色） | MySQL `users` + 内存会话 | L2/L3 | 系统管理员 | A01 SEC-02/06；A05 `users` |
| ASSET-02 | `高校` 业务记录（`universities`） | MySQL | L1 | 系统管理员 | A01 SEC-01；A05 `universities` |
| ASSET-03 | `用户` 业务记录（姓名/手机/邮箱/学号掩码列） | MySQL | L3 | 系统管理员 | A01 SEC-03~05；A05 `users` |
| ASSET-04 | `赛事`/`报名`/`比赛成绩`/`积分排名`/`公告` 记录 | MySQL 5 表 | L1/L2 | 赛事工作人员 | A05 `events`/`registrations`/`match_results`/`rankings`/`announcements` |
| ASSET-05 | MySQL 8 数据库实例与连接凭据 | 本机 3306（`[假设]` 仅本机） | L2/L3 | 系统管理员 | A05；A07 第 0 节 |
| ASSET-06 | 审计日志（`audit_logs` 表 + `logs/zc-2608-api.log`） | MySQL + 本地文件 | L2 | 系统管理员 | A09；A05 `audit_logs` |
| ASSET-07 | 备份文件（`backup/*.sql`、`backup/*.sql.gz`） | 本机磁盘 | L2/L3 | 系统管理员 | A05 备份方案；`[SE-MAINT]` |
| ASSET-08 | 部署进程与端口（`zc-2608-api` 8080、Vite 5173） | 本机进程 | L1 | 系统管理员 | 第 2 节；A08 第 0 节 |
| ASSET-09 | 环境变量密钥（`DB_PASSWORD` 等 4 项） | 进程环境 | L3 | 系统管理员 | A07 第 0 节 |
| ASSET-10 | 前端内存会话（Pinia `session` store） | 浏览器内存 | L3 | 本人 | A06 第 0 节 |

### 1.2 信任边界与数据流（`TB-01~05`）

```mermaid
flowchart LR
    subgraph Z1["Z1 浏览器（不可信区）"]
        B1["Vue 3 SPA<br/>zc-2608-web<br/>令牌仅存内存"]
    end

    subgraph Z2["Z2 应用进程（zc-2608-api，127.0.0.1:8080）"]
        F1["TraceIdFilter / 鉴权拦截器"]
        F2["Controller + 校验"]
        F3["Service（事务/归属校验）"]
        F4["Mapper（参数化 SQL）"]
        F5["审计写入（只追加）"]
    end

    subgraph Z3["Z3 数据区（本机）"]
        D1[("MySQL 8<br/>pingpong_league")]
        D2["logs/zc-2608-api.log<br/>logs/zc-2608-alert.log"]
        D3["backup/*.sql.gz"]
    end

    B1 -->|"TB-01 HTTPS? 否，本机 HTTP<br/>Bearer Token + X-Trace-Id"| F1
    F1 --> F2 --> F3 --> F4 --> D1
    F3 --> F5 --> D1
    F2 --> D2
    F3 --> D2
    D1 -->|"TB-04 mysqldump"| D3
    D3 -->|"TB-05 恢复演练"| D1
    F1 -.->|"TB-02 管理/导出入口<br/>/api/admin/**、/api/export/**"| F3
    D2 -.->|"TB-03 日志边界<br/>禁止 L3 明文"| B1
```

| TB-ID | 边界 | 入口/出站 | 信任级别 | 控制要点 |
| --- | --- | --- | --- | --- |
| TB-01 | 浏览器 ↔ `zc-2608-api` `/api/**` | 入站：全部 REST 接口 | 低→中 | Bearer 鉴权、RBAC、归属校验、限流、输入校验、统一错误脱敏 |
| TB-02 | 管理/导出入口 | 入站：`/api/admin/**`、`/api/export/**` | 低→高 | 仅 `admin`；导出脱敏列；导出写审计；导出文件不落盘明文 |
| TB-03 | 日志与审计边界 | 出站：`logs/*.log`、`audit_logs` | 中→中 | 日志脱敏（A09 MASK-LOG）、审计只追加、日志文件权限最小化 |
| TB-04 | 备份边界 | 出站：`mysqldump` → `backup/` | 中→中 | 备份文件权限 600、含 L3 密文列、备份不提交仓库 |
| TB-05 | 恢复边界 | 入站：`mysql < backup.sql` | 中→高 | 恢复前全量备份、恢复后一致性核对、演练记录留痕 |

### 1.3 STRIDE 威胁表（`THR-S/T/R/I/D/E-01~12`）

| THR-ID | 类别 | 场景（本项目） | 入口 | 影响 | 现有控制（上游） | 残余风险 | 处置 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| THR-S-01 | S 仿冒 | 攻击者用他人账号口令登录，或伪造 Bearer Token 访问 `/api/**` | `POST /api/auth/login`、任意 `/api/**` | 越权读写赛事/成绩 | A07：BCrypt 校验、内存会话、令牌随机不可预测、退出即失效 | 本机 HTTP 明文传输，同机抓包可窃取令牌 | 仅监听 127.0.0.1；演示环境不接公网；`[假设]` ASM-A10-01 |
| THR-S-02 | S 仿冒 | 会话固定/会话劫持：登录后令牌未轮换 | `POST /api/auth/login` | 冒用身份 | A07：登录成功生成新令牌，不复用旧令牌 | 令牌存内存，刷新页面需重登（可用性影响，非安全） | 保持；前端不落 localStorage（A06） |
| THR-T-01 | T 篡改 | 赛事工作人员篡改**非本赛事**的成绩或报名状态 | `PUT /api/scores/{id}`、`PUT /api/registrations/{id}` | 成绩失真、排名错误 | A07：Service 层归属校验（`event_id` 归属） | 归属校验漏写某接口即越权 | 用例 `TC-AUTHZ-02` 覆盖全部写接口 |
| THR-T-02 | T 篡改 | 篡改 `高校`/`用户` 状态（停用/启用、角色变更）绕过管理员 | `PUT /api/users/{id}`、`PUT /api/universities/{id}` | 权限提升、数据污染 | A07：RBAC 仅 `admin` 可写；审计记录 | 1 人项目无独立评审，代码漏检 | 用例 `TC-AUTHZ-01`；审计核对 |
| THR-T-03 | T 篡改 | 审计日志被删除/改写以掩盖操作 | `audit_logs` 表、`logs/*.log` | 无法追溯 | A05：`audit_logs` 只追加（无 UPDATE/DELETE 接口）；A09 日志滚动 | 数据库直连可改（本机管理员权限） | 备份留痕；`[假设]` ASM-A10-02 数据库账号最小权限 |
| THR-R-01 | R 抵赖 | 工作人员否认录入过某成绩 | `POST /api/scores` | 责任不清 | A09：审计事件含 `operator_id`、`traceId`、时间 | 审计字段缺失则无法定位 | 用例 `TC-AUDIT-01` 校验审计字段完整 |
| THR-I-01 | I 泄漏 | 日志/异常栈/导出文件泄漏 L3（手机号、邮箱、学号、口令哈希） | `logs/zc-2608-api.log`、`/api/export/**` | 违反 PIPL 最小必要 | A01 MASK-01~10；A09 MASK-LOG；A07 统一错误脱敏 | 新增字段未登记掩码规则 | 用例 `TC-MASK-01/02`；导出仅 `*_masked` |
| THR-I-02 | I 泄漏 | 普通用户（运动员）越权读取他人报名/成绩/个人信息 | `GET /api/users/{id}`、`GET /api/registrations?userId=` | 隐私泄漏 | A07：归属校验，`athlete` 仅本人 | 查询参数可枚举 ID | 用例 `TC-AUTHZ-03` 枚举他人 ID 应 403 |
| THR-I-03 | I 泄漏 | 备份文件含 L3 密文列被复制外传 | `backup/*.sql.gz` | 批量泄漏 | A05：L3 列密文/哈希存储；备份权限 600 | 备份文件未加密 | `[假设]` ASM-A10-03 备份文件加密待确认 |
| THR-D-01 | D 拒绝服务 | 登录接口暴力尝试或高频请求耗尽内存会话 | `POST /api/auth/login` | 服务不可用 | A07：登录失败统一文案；`[假设]` 限流未实现 | 无限流则本机可被脚本打满 | 用例 `TC-PERF-02`；限流列为门禁项 |
| THR-D-02 | D 拒绝服务 | 慢查询/大结果集导出拖垮 MySQL | `/api/export/**`、统计接口 | 响应超时 | A05 索引；A09 慢查询线索 | 无分页上限则内存溢出 | 用例 `TC-PERF-01` 分页上限校验 |
| THR-E-01 | E 提权 | 普通用户通过参数篡改角色（`role=admin`）注册或改自身资料 | `POST /api/users`、`PUT /api/users/me` | 权限提升 | A07：角色字段服务端白名单，忽略客户端传入 | 批量赋值（mass assignment）漏检 | 用例 `TC-AUTHZ-04` 传 `role=admin` 应被忽略/拒绝 |
| THR-E-02 | E 提权 | SQL 注入 / 上传恶意文件 / 端口暴露到非本机 | 查询参数、上传接口、8080 绑定 | 数据泄漏、远程控制 | A07：MyBatis-Plus 参数化；A06 上传白名单；第 2 节仅监听 127.0.0.1 | 动态排序字段拼接风险 | 用例 `TC-INJ-01`、`TC-UPLOAD-01`、`TC-PORT-01` |

> 覆盖自检：S(2)、T(3)、R(1)、I(3)、D(2)、E(2)，六类均 ≥1 条且落到本项目表/接口。`[SEC][TRACE]`

---

## 2. `SEC-CTRL` 控制矩阵（OWASP / ASVS / 等保 2.0）`[SEC][TRACE]`

### 2.1 OWASP Top 10（2021）→ 本项目控制

| OWASP | 风险 | 本项目控制 | 证据文件/命令 | 状态 |
| --- | --- | --- | --- | --- |
| A01 | 失效的访问控制 | RBAC（`admin`/`staff`/`athlete`）+ Service 层资源归属校验；`/api/admin/**` 仅 `admin` | `src/main/java/**/security/AuthInterceptor.java`；`TC-AUTHZ-01~04` | 待执行 |
| A02 | 加密机制失效 | 口令 BCrypt；L3 列 AES/HMAC（`APP_PII_AES_KEY`/`APP_PII_HMAC_KEY`）；密钥环境变量 | A07 第 0 节；`TC-CRYPTO-01` | 待执行 |
| A03 | 注入 | MyBatis-Plus 参数化 `#{}`；禁止 `${}` 拼接；排序字段白名单 | `src/main/resources/mapper/*.xml`；`TC-INJ-01` | 待执行 |
| A04 | 不安全设计 | 威胁建模（本文件第 1 节）；最小权限；只追加审计 | 本文件 `THREAT`；`audit_logs` DDL | 已完成（设计） |
| A05 | 安全配置错误 | 仅监听 `127.0.0.1`；`logging.level.root=INFO`；错误响应不含栈 | `application.yml`；`TC-PORT-01`、`TC-ERR-01` | 待执行 |
| A06 | 易受攻击组件 | 依赖清单锁定（A08 制品清单）；不引入未声明依赖 | A08 第 0 节；`mvn dependency:tree` | 待执行 |
| A07 | 身份鉴别失效 | 登录失败统一文案；会话过期清理；退出即失效 | `AuthService`；`TC-AUTH-01~03` | 待执行 |
| A08 | 软件与数据完整性 | 迁移脚本版本化 `V*/U*`；备份校验 | A05 迁移脚本；`DR` 第 2 节 | 待执行 |
| A09 | 日志与监控失效 | 单行 JSON 日志 + `traceId`；告警写 `zc-2608-alert.log`；日志脱敏 | A09；`TC-LOG-01` | 待执行 |
| A10 | SSRF | 本项目无外部 HTTP 调用（无云服务/无回调），不适用；若后续新增须走变更 | 第 2 节部署形态 | N/A（已说明） |

### 2.2 ASVS 4.0 条目 → 本项目控制（选取适用项）

| ASVS | 条目 | 本项目控制 | 证据 | 状态 |
| --- | --- | --- | --- | --- |
| V2.1.1 | 口令长度 ≥12（或等效） | `[假设]` ASM-A10-04：课程项目口令策略 ≥8 位含字母数字，待确认 | `RegisterValidator`；`TC-AUTH-04` | 待确认 |
| V2.2.1 | 防暴力破解 | 登录失败计数 + 限流（`[假设]` 未实现，列门禁） | `TC-PERF-02` | 未实现 |
| V3.2.1 | 会话令牌不可预测 | `SecureRandom` 生成，内存存储 | `SessionStore`；`TC-AUTH-02` | 待执行 |
| V3.3.1 | 退出即失效 | `POST /api/auth/logout` 移除会话 | `TC-AUTH-03` | 待执行 |
| V4.1.1 | 对象级访问控制 | 归属校验（`event_id`/`user_id`） | `TC-AUTHZ-02/03` | 待执行 |
| V4.2.1 | 功能级访问控制 | 拦截器按角色白名单 | `TC-AUTHZ-01` | 待执行 |
| V5.1.1 | 输入校验 | Bean Validation + 服务端二次校验 | `TC-VALID-01` | 待执行 |
| V5.3.4 | 输出编码（XSS） | Vue 默认转义；禁止 `v-html` 渲染用户输入 | A06；`TC-XSS-01` | 待执行 |
| V7.1.1 | 错误信息脱敏 | 统一 `{code,message,traceId}`，不含栈/SQL | `TC-ERR-01` | 待执行 |
| V8.3.1 | 敏感数据不落日志 | A09 MASK-LOG；日志断言无 L3 | `TC-MASK-01` | 待执行 |
| V12.1.1 | 文件上传白名单 | 扩展名 + MIME + 大小限制 | `TC-UPLOAD-01` | 待执行 |
| V14.2.1 | 依赖清单 | A08 制品清单 | `mvn dependency:tree` | 待执行 |

### 2.3 等保 2.0 二级（课程模拟）控制项 → 本项目

| 等保控制项 | 要求 | 本项目落地 | 证据文件 | 状态 |
| --- | --- | --- | --- | --- |
| 身份鉴别 | 唯一标识、复杂度、登录失败处理 | 账号唯一（`users.username` 唯一索引）；BCrypt；失败统一文案；限流 `[假设]` 未实现 | `users` DDL；`TC-AUTH-01/04` | 部分待执行 |
| 访问控制 | 最小授权、角色分离 | `admin`/`staff`/`athlete` 三角色；`/api/admin/**` 仅 `admin`；归属校验 | `AuthInterceptor`；`TC-AUTHZ-01~04` | 待执行 |
| 安全审计 | 审计记录不可删改、含时间/主体/事件 | `audit_logs` 只追加；字段 `operator_id`/`action`/`target`/`trace_id`/`created_at` | A05 `audit_logs`；`TC-AUDIT-01` | 待执行 |
| 数据完整性 | 传输/存储完整性、备份 | 本机 HTTP（`[假设]` ASM-A10-01）；L3 列 HMAC 校验；`mysqldump` 全量备份 | `DR` 第 2 节；`TC-CRYPTO-01` | 待执行 |
| 数据备份恢复 | 定期备份、可恢复 | 全量 + 版本化备份；恢复演练记录 | `DR` 第 2/3 节 | 待执行 |
| 入侵防范 | 端口最小化、漏洞修补 | 仅监听 `127.0.0.1:8080`；依赖版本锁定 | `TC-PORT-01`；A08 制品清单 | 待执行 |

### 2.4 控制清单（`CTRL-01~12`，逐条可执行）

| CTRL-ID | 控制 | 实现位置 | 验证用例 | 证据 |
| --- | --- | --- | --- | --- |
| CTRL-01 | 登录与会话：Bearer Token、HttpOnly 不适用（内存存储）、退出失效、登录限流 | `AuthService`/`SessionStore` | `TC-AUTH-01~03`、`TC-PERF-02` | 测试报告 |
| CTRL-02 | RBAC 与资源归属 | `AuthInterceptor` + Service 归属校验 | `TC-AUTHZ-01~04` | 测试报告 |
| CTRL-03 | 参数化 SQL | MyBatis-Plus `#{}`，排序白名单 | `TC-INJ-01` | 测试报告 |
| CTRL-04 | 输出编码（XSS） | Vue 转义，禁 `v-html` | `TC-XSS-01` | 测试报告 |
| CTRL-05 | 上传白名单 | 扩展名/MIME/大小 | `TC-UPLOAD-01` | 测试报告 |
| CTRL-06 | 敏感字段脱敏 | `*_masked` 字段；日志 MASK-LOG | `TC-MASK-01/02` | 测试报告 |
| CTRL-07 | 审计只追加 | `audit_logs` 无 UPDATE/DELETE 接口 | `TC-AUDIT-01` | 测试报告 |
| CTRL-08 | 错误信息脱敏 | 统一响应体，无栈/SQL | `TC-ERR-01` | 测试报告 |
| CTRL-09 | 依赖与端口最小化 | 仅 `127.0.0.1`；依赖清单 | `TC-PORT-01`、`mvn dependency:tree` | 命令输出 |
| CTRL-10 | 密钥环境变量化 | 4 个环境变量，仓库零明文 | `grep -r "password" src/` 无命中 | 命令输出 |
| CTRL-11 | 备份与恢复 | `mysqldump` 全量 + 版本化 | `DR` 第 2/3 节 | 演练记录 |
| CTRL-12 | 降级与限流 | 只读模式开关、限流、关闭非核心功能并提示 | `DR` 第 4 节 | 演练记录 |

---

## 3. `TEST-PLAN` 测试矩阵、质量门禁与 Go/No-Go `[SE-TEST][PM-QUALITY][TRACE]`

### 3.1 测试矩阵（9 类）

| 类别 | 范围 | 命令 | 通过标准 | 证据 |
| --- | --- | --- | --- | --- |
| 单元测试 | Service 层：积分计算、归属校验、掩码工具 | `mvn -q test -Dtest=*ServiceTest` | 全部通过，行覆盖 ≥60%（`[假设]` ASM-A10-05） | `target/surefire-reports/` |
| 集成测试 | Controller + MySQL（测试库 `pingpong_league_test`） | `mvn -q verify -Pintegration` | 全部通过，事务回滚无脏数据 | `target/failsafe-reports/` |
| 契约测试 | A07 第 2 节接口契约：路径/字段/错误码 | `mvn -q test -Dtest=*ContractTest` | 37 项接口契约一致 | 契约测试报告 |
| E2E | 登录→建赛事→报名→录成绩→排名→公告 | 手工/Playwright（`[假设]` 未引入，手工执行） | 主流程 6 步全通 | `docs/test/e2e-record.md` |
| 安全测试 | 越权、注入、XSS、上传、脱敏、端口 | `mvn -q test -Dtest=*SecurityTest` + `ss -ltnp \| grep 8080` | 越权 403、注入无效、日志无 L3、仅 127.0.0.1 | 安全测试报告 |
| 性能测试 | 登录、列表分页、导出 | `ab -n 200 -c 10 http://127.0.0.1:8080/api/events`（`[假设]` 工具可用） | P95 < 500ms（`[假设]` ASM-A10-06） | 性能记录 |
| 数据一致性 | 报名→成绩→排名联动；外键/唯一索引 | `mvn -q test -Dtest=*ConsistencyTest` | 排名与成绩一致，无孤儿记录 | 一致性报告 |
| 边界测试 | 空值、超长、非法枚举、分页越界 | `mvn -q test -Dtest=*BoundaryTest` | 返回 400 且无 500 | 边界报告 |
| 并发测试 | 同一赛事成绩并发录入、报名并发 | `mvn -q test -Dtest=*ConcurrencyTest` | 无重复排名、无死锁超时 | 并发报告 |

### 3.2 质量门禁（`GATE-Q1~Q6`）

| 门禁 | 条件 | 命令/检查 | 阻断级别 |
| --- | --- | --- | --- |
| GATE-Q1 核心流程回归 | E2E 6 步全通 | `docs/test/e2e-record.md` | 阻断 |
| GATE-Q2 权限与越权 | `TC-AUTHZ-01~04` 全通过 | `mvn -q test -Dtest=*SecurityTest` | 阻断 |
| GATE-Q3 数据一致性 | `*ConsistencyTest` 全通过 | `mvn -q test -Dtest=*ConsistencyTest` | 阻断 |
| GATE-Q4 迁移/备份校验 | 迁移脚本可执行 + 备份可恢复 | `DR` 第 2/3 节演练记录 | 阻断 |
| GATE-Q5 日志与告警 | 日志无 L3、告警文件可写 | `TC-LOG-01`、`TC-MASK-01` | 阻断 |
| GATE-Q6 依赖与端口 | 无未声明依赖、仅 127.0.0.1 | `mvn dependency:tree`、`ss -ltnp` | 阻断 |

### 3.3 Go/No-Go 清单（`GNG-01~07`）

| GNG-ID | 检查项 | 通过标准 | 证据 | 签署 |
| --- | --- | --- | --- | --- |
| GNG-01 | 功能 | 5 模块 + 登录权限可用，E2E 通过 | `e2e-record.md` | ☐ |
| GNG-02 | 测试 | 9 类测试执行，阻断项全通过 | 测试报告 | ☐ |
| GNG-03 | 安全 | STRIDE 控制落地，越权/脱敏用例通过 | 安全测试报告 | ☐ |
| GNG-04 | 迁移/备份 | 迁移脚本 + 备份恢复演练通过 | `DR` 演练记录 | ☐ |
| GNG-05 | 日志告警 | 日志脱敏、告警可写 | `TC-LOG-01` | ☐ |
| GNG-06 | 文档 | 论文/测试用例/数据库脚本齐备 | 交付物清单 | ☐ |
| GNG-07 | 回滚演练 | 回滚演练记录完整，15 分钟目标达成 | `ROLLBACK` 演练记录 | ☐ |

> 签署栏：决策人 `STK-01 系统管理员`（`[假设]` ASM-A10-07 最终签署人待确认）；日期 `____`；结论 `Go / No-Go`。`[PM-QUALITY]`

---

## 4. `DR` 容灾备份、恢复演练与降级 `[SE-MAINT][PM-RISK]`

### 4.1 RPO/RTO 目标与依据

| 指标 | 目标 | 依据 | 验证方式 |
| --- | --- | --- | --- |
| RPO | ≤ 24 小时（每日全量备份） | 课程项目模拟数据，1 人维护，日更频率低 | 备份文件时间戳检查 |
| RTO | ≤ 30 分钟（本机恢复） | 单机 MySQL 8，数据量 ≤ 3000 行 | 恢复演练计时 |

> 目标为 `[假设]` ASM-A10-08，待评阅方确认；不编造实测结果。

### 4.2 备份策略

| 项 | 内容 |
| --- | --- |
| 方式 | `mysqldump --single-transaction --routines --triggers pingpong_league > backup/pingpong_league_$(date +%Y%m%d_%H%M).sql` |
| 频率 | 每日 1 次全量 + 每次迁移前 1 次 |
| 版本化 | 文件名含时间戳；保留最近 7 份（`[假设]` ASM-A10-09） |
| 权限 | `chmod 600 backup/*.sql`；`backup/` 加入 `.gitignore` |
| 校验 | 备份后 `gzip -t` 或 `wc -l` 非空；记录 SHA-256 |

### 4.3 恢复演练步骤（`DR-R1~R6`）

| 步骤 | 操作 | 验证 | 负责人 |
| --- | --- | --- | --- |
| DR-R1 | 停止 `zc-2608-api` 进程 | 端口 8080 无监听 | 系统管理员 |
| DR-R2 | 备份当前库（回滚点） | 文件非空 | 系统管理员 |
| DR-R3 | `mysql -u root -p pingpong_league < backup/xxx.sql` | 无报错 | 系统管理员 |
| DR-R4 | 启动应用，登录验证 | 登录成功、列表可读 | 系统管理员 |
| DR-R5 | 一致性核对：`SELECT COUNT(*)` 对比 9 表行数；抽查排名与成绩 | 行数一致、排名一致 | 系统管理员 |
| DR-R6 | 记录演练耗时与结果 | 记录表回填 | 系统管理员 |

### 4.4 降级方案（`DEG-01~03`）

| DEG-ID | 触发 | 降级动作 | 用户提示 | 不静默丢单保证 |
| --- | --- | --- | --- | --- |
| DEG-01 | 数据库连接失败/慢查询超时 | 只读模式：写接口返回 `503` + `code=50301` | 前端提示「系统维护中，当前仅可查看」 | 写请求明确失败，不返回成功 |
| DEG-02 | 登录/接口高频 | 限流：返回 `429` + `code=42901` | 提示「请求过于频繁，请稍后重试」 | 不排队伪造成功 |
| DEG-03 | 非核心功能异常（统计/导出） | 关闭统计/导出入口，保留核心流程 | 提示「统计功能暂不可用」 | 核心流程不受影响 |

---

## 5. `ROLLBACK` 回滚触发、步骤、验证与演练 `[SE-MAINT][PM-RISK]`

### 5.1 触发条件（`RB-T1~T4`）

| 触发 | 阈值 | 决策人 | 动作 |
| --- | --- | --- | --- |
| RB-T1 错误率 | 5xx 比例 > 5%（连续 5 分钟） | 系统管理员 | 回滚至上一版本 + 恢复备份 |
| RB-T2 P95 | 核心接口 P95 > 2s（连续 5 分钟） | 系统管理员 | 降级 DEG-01/03，必要时回滚 |
| RB-T3 数据错误 | 排名/成绩一致性核对失败 | 系统管理员 | 立即停止写入，恢复备份 |
| RB-T4 门禁失败 | GATE-Q1~Q6 任一阻断项失败 | 系统管理员 | 禁止发布，回滚变更 |

### 5.2 回滚步骤（`RB-S1~S5`，目标 ≤ 15 分钟）

| 步骤 | 操作 | 验证 |
| --- | --- | --- |
| RB-S1 | 停止当前进程 | 端口释放 |
| RB-S2 | 切回上一版本制品（`git checkout <tag>` 或保留的 `target/*.jar`） | 版本号核对 |
| RB-S3 | 恢复 MySQL 备份（`DR-R3`） | 无报错 |
| RB-S4 | 启动并执行一致性核对（`DR-R5`） |行数一致 |
| RB-S5 | 记录回滚耗时与结果 | 演练记录回填 |

### 5.3 回滚演练记录（`RB-DRILL-01`，模板待回填）

| 项 | 内容 |
| --- | --- |
| 演练日期 | `____`（待执行） |
| 触发场景 | 模拟 RB-T3 数据错误（人为改错 1 条 `match_results`） |
| 执行步骤 | RB-S1 → RB-S5 |
| 耗时 | `____` 分钟（目标 ≤15） |
| 验证结果 | 9 表行数一致 ☐；排名一致 ☐；登录可用 ☐ |
| 结论 | `通过 / 不通过`（待执行后填写） |
| 负责人 | 系统管理员（`[假设]` ASM-A10-07） |

### 5.4 风险联动（结合 A03 EVM 偏差与上游风险）`[PM-RISK]`

| 风险 ID | 来源 | 描述 | 联动触发 | 应对 |
| --- | --- | --- | --- | --- |
| RISK-A10-01 | A03 GAP-01~03 | EVM 数据不足（BAC/PV/AC 缺失），SPI/CPI 无法计算；若补数后 SPI<0.95 或 CPI<0.95 | 补数后判定 | 缩范围（P2 需求延后）、加测回归、走变更单 |
| RISK-A10-02 | A03 进度压缩 | 剩余 20 周覆盖 5 模块 + 测试 + 论文 | 周报偏差 > 1 周 | 优先保 P0 需求与 GATE-Q1/Q2 |
| RISK-A10-03 | A01/A07 | 越权与脱敏失效 | `TC-AUTHZ-*`/`TC-MASK-*` 失败 | 阻断发布，修复后回归 |
| RISK-A10-04 | A05/A08 | 单机数据丢失/迁移失败 | 备份校验失败或迁移报错 | 恢复备份，回滚迁移脚本 `U*.sql` |
| RISK-A10-05 | A09 | 日志泄漏 L3 或告警不可写 | `TC-LOG-01` 失败 | 修复掩码规则，阻断发布 |
| RISK-A10-06 | A07 | 登录无限流（THR-D-01） | `TC-PERF-02` 失败 | 实现限流或降级 DEG-02 |

> 说明：A03 当前判定为「数据不足」，本文件**不给出 SPI/CPI 数值**；仅登记联动规则，待 GAP-01~03 补数后按 `SPI/CPI < 0.95` 触发复核。`[PM-RISK][TRACE]`

---

## 6. `GATE` 证据清单与缺陷闭环 `[PM-QUALITY][TRACE]`

### 6.1 证据清单（`EVID-01~12`）

| EVID-ID | 证据 | 路径/命令 | 状态 |
| --- | --- | --- | --- |
| EVID-01 | STRIDE 威胁表 | 本文件第 1.3 节 | 已完成（设计） |
| EVID-02 | 控制矩阵 | 本文件第 2 节 | 已完成（设计） |
| EVID-03 | 单元/集成测试报告 | `target/surefire-reports/`、`target/failsafe-reports/` | 未验证 |
| EVID-04 | 安全测试报告 | `mvn -q test -Dtest=*SecurityTest` 输出 | 未验证 |
| EVID-05 | 端口检查 | `ss -ltnp \| grep 8080` | 未验证 |
| EVID-06 | 依赖清单 | `mvn dependency:tree` | 未验证 |
| EVID-07 | 密钥零明文检查 | `grep -rn "DB_PASSWORD\|APP_SESSION_SECRET" src/` 无硬编码 | 未验证 |
| EVID-08 | 备份文件与校验 | `backup/*.sql` + SHA-256 记录 | 未验证 |
| EVID-09 | 恢复演练记录 | `docs/dr/restore-drill.md` | 未验证 |
| EVID-10 | 回滚演练记录 | `docs/dr/rollback-drill.md` | 未验证 |
| EVID-11 | Go/No-Go 签署 | 本文件第 3.3 节签署栏 | 未签署 |
| EVID-12 | 缺陷闭环记录 | `docs/test/defect-log.md` | 未验证 |

### 6.2 缺陷闭环流程（`DEF-01~`）

| 阶段 | 动作 | 记录字段 |
| --- | --- | --- |
| 发现 | 测试/演练/评审发现问题 | `DEF-ID`、发现日期、来源用例、严重级别 |
| 修复 | 定位并修复，关联提交 | 修复提交、影响文件 |
| 回归 | 执行关联用例 + 门禁项 | 回归用例、结果 |
| 关闭 | 确认通过并关闭 | 关闭日期、关闭人 |

> 缺陷记录模板（`docs/test/defect-log.md`）：

```markdown
| DEF-ID | 发现日期 | 来源用例 | 严重级别 | 描述 | 修复提交 | 回归用例 | 回归结果 | 关闭日期 | 关闭人 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DEF-001 | ____ | TC-AUTHZ-02 | 高 | ____ | ____ | TC-AUTHZ-02 | 通过/不通过 | ____ | ____ |
```

### 6.3 未验证项如实清单

| 项 | 状态 | 原因 |
| --- | --- | --- |
| 全部测试用例执行结果 | 未验证 | 本阶段为设计基线，测试尚未执行 |
| 备份/恢复/回滚演练 | 未验证 | 待系统可运行后执行 |
| 限流实现（THR-D-01） | 未实现 | A07 未声明限流，列为门禁项 |
| 备份文件加密（THR-I-03） | 待确认 | `[假设]` ASM-A10-03 |
| 传输加密（THR-S-01） | 不适用/待确认 | 本机 HTTP，`[假设]` ASM-A10-01 |
| 口令策略强度（ASVS V2.1.1） | 待确认 | `[假设]` ASM-A10-04 |

---

## 7. 验收自检

- [x] 资产与信任边界完整（ASSET-01~10、TB-01~05），STRIDE 六类均有本项目场景与控制（THR-S/T/R/I/D/E）。
- [x] OWASP Top 10、ASVS 适用项、等保 2.0 二级控制项逐条落到本项目并附证据路径；越权与脱敏有可执行用例（TC-AUTHZ-01~04、TC-MASK-01/02）。
- [x] 测试矩阵覆盖 9 类并给命令/通过标准；质量门禁 GATE-Q1~Q6 与 Go/No-Go GNG-01~07 可签署。
- [x] RPO/RTO、备份、恢复演练、降级（只读模式、限流、关闭非核心功能并提示；不静默丢单）与回滚演练有触发/步骤/验证/负责人。
- [x] 联动 A03 EVM 偏差（数据不足，不编造 SPI/CPI）与上游产物；不引用下游产物；证据与未验证项如实；示例脱敏无密钥。

---

## 8. 待确认假设

| ASM-ID | 假设 | 确认人 | 截止 |
| --- | --- | --- | --- |
| ASM-A10-01 | 本机 HTTP 明文传输可接受（仅 127.0.0.1，不接公网） | STK-01/STK-06 | W11 |
| ASM-A10-02 | MySQL 账号最小权限（应用账号仅 DML，不含 DDL/DROP） | STK-01 | W11 |
| ASM-A10-03 | 备份文件是否需要加密 | STK-01/STK-06 | W12 |
| ASM-A10-04 | 口令策略 ≥8 位含字母数字（课程项目裁剪） | STK-01 | W11 |
| ASM-A10-05 | 单元测试行覆盖 ≥60% | STK-01 | W12 |
| ASM-A10-06 | 性能目标 P95 < 500ms（本机模拟数据） | STK-01 | W12 |
| ASM-A10-07 | Go/No-Go 最终签署人为系统管理员 | STK-04/STK-06 | W11 |
| ASM-A10-08 | RPO ≤24h、RTO ≤30min | STK-01 | W11 |
| ASM-A10-09 | 备份保留最近 7 份 | STK-01 | W12 |

---

## 交接摘要

**关键结论（3–5 条）**

1. 本项目安全基线已落到真实栈：`zc-2608-api`（Spring Boot 3，127.0.0.1:8080）+ MySQL 8 `pingpong_league` 9 表 + Vue 3 内存会话；资产 10 项、信任边界 5 条、STRIDE 12 条威胁（S2/T3/R1/I3/D2/E2）全部对应到表/接口/用例。`[SEC][TRACE]`
2. 控制矩阵覆盖 OWASP Top 10（A10 SSRF 说明不适用）、ASVS 适用 12 项、等保 2.0 二级 6 项，控制清单 `CTRL-01~12` 每条有实现位置与验证用例；越权（`TC-AUTHZ-01~04`）与脱敏（`TC-MASK-01/02`）为阻断门禁。`[SEC]`
3. 测试矩阵 9 类、质量门禁 `GATE-Q1~Q6`、Go/No-Go `GNG-01~07` 可执行可签署；当前全部测试/演练结果为**未验证**，未编造通过结论。`[SE-TEST][PM-QUALITY]`
4. 容灾：RPO ≤24h、RTO ≤30min（`[假设]`），备份 `mysqldump` 全量+版本化，恢复演练 `DR-R1~R6`，降级 `DEG-01~03`（只读/限流/关非核心，均明确失败不伪造成功）；回滚触发 `RB-T1~T4`、步骤 `RB-S1~S5`、15 分钟目标。`[SE-MAINT]`
5. 风险联动：A03 EVM 数据不足不计算 SPI/CPI，仅登记 `SPI/CPI<0.95` 触发规则；`RISK-A10-01~06` 关联 A01/A03/A05/A07/A08/A09。`[PM-RISK]`

**交给下游的 ID/产物清单**

- 给 A11 文档对齐：本文件 `THREAT`（ASSET-01~10、TB-01~05、THR-*）、`SEC-CTRL`（CTRL-01~12）、`TEST-PLAN`（GATE-Q1~Q6、GNG-01~07）、`DR`（RPO/RTO、DR-R1~R6、DEG-01~03）、`ROLLBACK`（RB-T1~T4、RB-S1~S5、RB-DRILL-01）、`EVID-01~12`、`DEF-01~` 模板。
- 给 A12 变更感知：门禁 `GATE-Q1~Q6`、风险 `RISK-A10-01~06`、控制 `CTRL-01~12`、未验证项清单（第 6.3 节）为变更回归范围；变更后按本清单复核并触发重生成。
- 上游追溯：A01 `a0ea8254`、A02 `4079ea40`、A03 `473e38c6`、A04 `67ba2360`、A05 `f72054fa`、A06 `cf4dbe1a`、A07 `28bf0ba6`、A08 `e90b4638`、A09 `774c9832`。

**待确认假设**：ASM-A10-01~09（见第 8 节），其中 ASM-A10-01（HTTP 明文）、ASM-A10-03（备份加密）、ASM-A10-07（签署人）影响门禁判定，需在 W11 前确认。