# A05 数据库设计基线 · 基于 Spring Boot + Vue 的高校乒乓球赛事管理系统

> 指纹 `ZC-2608 / A05 / f72054fa` ｜ 标准档 ｜ 上游：A01 脱敏预检基线（`ZC-2608 / A01 / a0ea8254`）、A02 需求立项基线（`ZC-2608 / A02 / 4079ea40`）、A04 图纸生成基线（`ZC-2608 / A04 / 67ba2360`）
> 唯一事实来源：第 2 节项目上下文 + A01/A02/A04 产物；缺失信息标 `[假设]` 并列入第 9 节待确认。
> 标注约定：`[SE-DLD]` 详细设计、`[SE-CODING]` 编码实现、`[SE-TEST]` 测试验证、`[SE-MAINT]` 运行维护、`[TRACE]` 全链路追溯、`[STACK]` 技术栈适配、`[SEC]` 安全合规。

---

## 0. 口径与表名裁决

**表名裁决**：第 2 节表清单为**权威**（`universities`、`users`、`events`、`registrations`、`match_results`、`rankings`、`announcements`、`audit_logs`）；A04 第 7.2 节建议表名（`college`/`sys_user`/`event`/`registration`/`match_result`/`ranking`/`notice`/`audit_log`）为**建议值**，按 A04 ASM-A04-01「以 A05 为准」执行，本文件全部采用第 2 节表名。`[TRACE][STACK]`

**新增辅助表**：`point_rules`（积分规则版本表）为 `[假设]` 辅助表，来源 A02 REQ-09「积分规则配置与版本化」与 A04 D5 `积分排名.rule_version` 字段；不新增业务实体，仅承载规则参数版本。`[TRACE]`

**数据库基线**：`MySQL 8.0`，`InnoDB`，`utf8mb4` / `utf8mb4_0900_ai_ci`，`sql_mode` 含 `STRICT_TRANS_TABLES,NO_ENGINE_SUBSTITUTION`；库名 `pingpong_league`。`[STACK]`

---

## 1. `ER-P` 物理 ER 与数据字典 `[SE-DLD][TRACE]`

### 1.1 表清单

| 表名 | 用途 | 对应实体 | PK | FK | 预估行数（模拟数据） | 来源 |
| --- | --- | --- | --- | --- | --- | --- |
| `universities` | 高校基础信息 | 高校 | `id` | — | 10–20 | 第 2 节；A04 D5；A02 REQ-03 |
| `users` | 用户账号与角色 | 用户 | `id` | `college_id → universities.id` | 200–300 | 第 2 节；A04 D5；A02 REQ-04 |
| `events` | 赛事信息 | 赛事 | `id` | `college_id → universities.id` | 50–80 | 第 2 节；A04 D5；A02 REQ-05 |
| `registrations` | 报名记录 | 报名 | `id` | `event_id → events.id`、`user_id → users.id` | 500–800 | 第 2 节；A04 D5；A02 REQ-06 |
| `match_results` | 比赛成绩 | 比赛成绩 | `id` | `event_id → events.id`、`registration_id → registrations.id` | 500–1000 | 第 2 节；A04 D5；A02 REQ-07/08 |
| `rankings` | 积分排名 | 积分排名 | `id` | `event_id → events.id`、`user_id → users.id` | 500–800 | 第 2 节；A04 D5；A02 REQ-10/11 |
| `announcements` | 赛事公告 | 公告 | `id` | `event_id → events.id` | 30–60 | 第 2 节；A04 D5；A02 REQ-12 |
| `audit_logs` | 审计日志 | 审计（辅助） | `id` | `operator_id → users.id`（可空） | 1000–3000 | 第 2 节 `[假设]` 辅助表；A01 RULE-03；A02 REQ-14 |
| `point_rules` | 积分规则版本 | 积分规则（辅助） | `id` | — | 5–10 | `[假设]` 辅助表；A02 REQ-09；A04 D5 `rule_version` |

> 行数为 NFR-03 容量目标（≥10 高校、≥200 用户、≥50 赛事、≥500 成绩）下的 `[假设]` 估算值，用于索引与容量评估。`[TRACE]`

### 1.2 数据字典（逐表字段级）

> 敏感列标注：`L1` 公开、`L2` 内部、`L3` 受限；脱敏列标注掩码样例（A01 MASK-01~10）。所有 `L3` 列**禁止明文入库/日志/导出**。`[SEC]`

#### 1.2.1 `universities`（高校）

| 字段 | 类型 | 约束 | 默认 | 枚举 | 敏感 | 脱敏 |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `BIGINT UNSIGNED` | PK, AUTO_INCREMENT | — | — | L1 | 业务编号 `U-0001` 展示 |
| `code` | `VARCHAR(32)` | NOT NULL, UNIQUE `uk_universities_code` | — | — | L1 | 明文 |
| `name` | `VARCHAR(100)` | NOT NULL | — | — | L1 | 明文 |
| `region` | `VARCHAR(64)` | NOT NULL | — | — | L1 | 明文 |
| `status` | `VARCHAR(16)` | NOT NULL, CHECK `status IN ('active','inactive')` | `'active'` | active/inactive `[假设]` | L1 | 明文 |
| `created_at` | `DATETIME` | NOT NULL | `CURRENT_TIMESTAMP` | — | L1 | 明文 |
| `updated_at` | `DATETIME` | NOT NULL | `CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP` | — | L1 | 明文 |

#### 1.2.2 `users`（用户）

| 字段 | 类型 | 约束 | 默认 | 枚举 | 敏感 | 脱敏 |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `BIGINT UNSIGNED` | PK, AUTO_INCREMENT | — | — | L2 | 业务编号 `U-0001` |
| `username` | `VARCHAR(64)` | NOT NULL, UNIQUE `uk_users_username` | — | — | L2 | 掩码 `u***01`（MASK-07） |
| `password_hash` | `VARCHAR(100)` | NOT NULL | — | — | L3 | 永不回显（MASK-05），BCrypt |
| `real_name` | `VARCHAR(64)` | NOT NULL | — | — | L3 | 掩码 `王**`（MASK-01） |
| `real_name_masked` | `VARCHAR(64)` | NOT NULL | — | — | L3 | 存储掩码值，供列表/导出直接读取 |
| `role` | `VARCHAR(16)` | NOT NULL, CHECK `role IN ('admin','staff','athlete')` | `'athlete'` | admin/staff/athlete | L2 | 明文枚举 |
| `phone_cipher` | `VARBINARY(256)` | NULL | NULL | — | L3 | 密文（AES-GCM），掩码 `138****8000`（MASK-02） |
| `phone_hash` | `CHAR(64)` | NULL, UNIQUE `uk_users_phone_hash` | NULL | — | L3 | HMAC-SHA256 检索哈希，不展示 |
| `phone_masked` | `VARCHAR(20)` | NULL | NULL | — | L3 | 掩码 `138****8000` |
| `email_cipher` | `VARBINARY(256)` | NULL | NULL | — | L3 | 密文，掩码 `li***@example.edu.cn`（MASK-03） |
| `email_hash` | `CHAR(64)` | NULL, UNIQUE `uk_users_email_hash` | NULL | — | L3 | HMAC-SHA256 检索哈希 |
| `email_masked` | `VARCHAR(64)` | NULL | NULL | — | L3 | 掩码 `li***@example.edu.cn` |
| `student_no_cipher` | `VARBINARY(256)` | NULL | NULL | — | L3 | 密文（虚构编号），掩码 `20****01`（MASK-04） |
| `student_no_hash` | `CHAR(64)` | NULL, UNIQUE `uk_users_student_no_hash` | NULL | — | L3 | HMAC-SHA256 检索哈希 |
| `student_no_masked` | `VARCHAR(20)` | NULL | NULL | — | L3 | 掩码 `20****01` |
| `college_id` | `BIGINT UNSIGNED` | NOT NULL, FK `fk_users_college` → `universities.id` | — | — | L2 | 明文 |
| `status` | `VARCHAR(16)` | NOT NULL, CHECK `status IN ('active','banned')` | `'active'` | active/banned `[假设]` | L2 | 明文 |
| `last_login_at` | `DATETIME` | NULL | NULL | — | L2 | 明文 |
| `created_at` | `DATETIME` | NOT NULL | `CURRENT_TIMESTAMP` | — | L2 | 明文 |
| `updated_at` | `DATETIME` | NOT NULL | `CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP` | — | L2 | 明文 |

> 说明：`phone/email/student_no` 三组字段按 A01 ASM-04/ASM-05「默认不采集，若保留须虚构并掩码」设计为**可空**；`*_cipher` 存密文、`*_hash` 存检索哈希、`*_masked` 存掩码展示值，三者同写同清。`[SEC]`

#### 1.2.3 `events`（赛事）

| 字段 | 类型 | 约束 | 默认 | 枚举 | 敏感 | 脱敏 |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `BIGINT UNSIGNED` | PK, AUTO_INCREMENT | — | — | L1 | 业务编号 `E-0001` |
| `name` | `VARCHAR(120)` | NOT NULL | — | — | L1 | 明文 |
| `start_time` | `DATETIME` | NOT NULL | — | — | L1 | 明文 |
| `end_time` | `DATETIME` | NOT NULL | — | — | L1 | 明文 |
| `location` | `VARCHAR(120)` | NOT NULL | — | — | L1 | 明文 |
| `format` | `VARCHAR(32)` | NOT NULL | `'single_elimination'` | single_elimination/round_robin `[假设]`（A02 ASM-09） | L1 | 明文 |
| `status` | `VARCHAR(16)` | NOT NULL, CHECK `status IN ('draft','open','ongoing','finished')` | `'draft'` | draft/open/ongoing/finished | L1 | 明文 |
| `college_id` | `BIGINT UNSIGNED` | NOT NULL, FK `fk_events_college` → `universities.id` | — | — | L1 | 明文 |
| `created_by` | `BIGINT UNSIGNED` | NOT NULL, FK `fk_events_created_by` → `users.id` | — | — | L2 | 业务编号 |
| `created_at` | `DATETIME` | NOT NULL | `CURRENT_TIMESTAMP` | — | L1 | 明文 |
| `updated_at` | `DATETIME` | NOT NULL | `CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP` | — | L1 | 明文 |

#### 1.2.4 `registrations`（报名）

| 字段 | 类型 | 约束 | 默认 | 枚举 | 敏感 | 脱敏 |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `BIGINT UNSIGNED` | PK, AUTO_INCREMENT | — | — | L2 | 业务编号 `R-0001` |
| `registration_no` | `VARCHAR(32)` | NOT NULL, UNIQUE `uk_registrations_no` | — | — | L2 | 业务编号 |
| `event_id` | `BIGINT UNSIGNED` | NOT NULL, FK `fk_registrations_event` → `events.id` | — | — | L2 | 明文 |
| `user_id` | `BIGINT UNSIGNED` | NOT NULL, FK `fk_registrations_user` → `users.id` | — | — | L2 | 业务编号 |
| `status` | `VARCHAR(16)` | NOT NULL, CHECK `status IN ('pending','confirmed','cancelled')` | `'pending'` | pending/confirmed/cancelled `[假设]` | L2 | 明文 |
| `active_flag` | `TINYINT` | NOT NULL, CHECK `active_flag IN (0,1)` | `1` | 1=有效报名，0=已取消 | L2 | 明文 |
| `idempotency_key` | `VARCHAR(64)` | NULL, UNIQUE `uk_registrations_idem` | NULL | — | L2 | 明文 |
| `created_by` | `BIGINT UNSIGNED` | NOT NULL, FK `fk_registrations_created_by` → `users.id` | — | — | L2 | 业务编号 |
| `created_at` | `DATETIME` | NOT NULL | `CURRENT_TIMESTAMP` | — | L2 | 明文 |
| `updated_at` | `DATETIME` | NOT NULL | `CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP` | — | L2 | 明文 |

> **业务唯一**：`uk_registrations_active (event_id, user_id, active_flag)` 配合 `active_flag` 实现「同一用户对同一赛事仅 1 次有效报名」；取消时置 `active_flag=0`，允许重新报名（新行 `active_flag=1`）。`[SE-DLD][TRACE]`

#### 1.2.5 `match_results`（比赛成绩）

| 字段 | 类型 | 约束 | 默认 | 枚举 | 敏感 | 脱敏 |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `BIGINT UNSIGNED` | PK, AUTO_INCREMENT | — | — | L1 | 业务编号 `M-0001` |
| `event_id` | `BIGINT UNSIGNED` | NOT NULL, FK `fk_results_event` → `events.id` | — | — | L1 | 明文 |
| `registration_id` | `BIGINT UNSIGNED` | NOT NULL, FK `fk_results_registration` → `registrations.id` | — | — | L2 | 业务编号 |
| `round` | `VARCHAR(32)` | NOT NULL | — | 轮次文本（如 `R16`/`QF`/`SF`/`F`）`[假设]` | L1 | 明文 |
| `opponent_registration_id` | `BIGINT UNSIGNED` | NULL, FK `fk_results_opponent` → `registrations.id` | NULL | — | L2 | 业务编号 |
| `score_a` | `INT` | NOT NULL, CHECK `score_a >= 0` | — | — | L1 | 明文 |
| `score_b` | `INT` | NOT NULL, CHECK `score_b >= 0` | — | — | L1 | 明文 |
| `result` | `VARCHAR(8)` | NOT NULL, CHECK `result IN ('win','lose','walkover')` | — | win/lose/walkover | L1 | 明文 |
| `active_flag` | `TINYINT` | NOT NULL, CHECK `active_flag IN (0,1)` | `1` | 1=有效成绩，0=已作废 | L2 | 明文 |
| `idempotency_key` | `VARCHAR(64)` | NULL, UNIQUE `uk_results_idem` | NULL | — | L2 | 明文 |
| `recorded_by` | `BIGINT UNSIGNED` | NOT NULL, FK `fk_results_recorded_by` → `users.id` | — | — | L2 | 业务编号 |
| `created_at` | `DATETIME` | NOT NULL | `CURRENT_TIMESTAMP` | — | L1 | 明文 |
| `updated_at` | `DATETIME` | NOT NULL | `CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP` | — | L1 | 明文 |

> **业务唯一**：`uk_results_active (event_id, registration_id, round, active_flag)` 实现「同一报名/选手同一项目（轮次）仅 1 条有效成绩」。`[SE-DLD][TRACE]`

#### 1.2.6 `rankings`（积分排名）

| 字段 | 类型 | 约束 | 默认 | 枚举 | 敏感 | 脱敏 |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `BIGINT UNSIGNED` | PK, AUTO_INCREMENT | — | — | L1 | 业务编号 |
| `event_id` | `BIGINT UNSIGNED` | NOT NULL, FK `fk_rankings_event` → `events.id` | — | — | L1 | 明文 |
| `user_id` | `BIGINT UNSIGNED` | NOT NULL, FK `fk_rankings_user` → `users.id` | — | — | L2 | 业务编号 |
| `points` | `INT` | NOT NULL, CHECK `points >= 0` | `0` | — | L1 | 明文 |
| `rank_no` | `INT` | NOT NULL, CHECK `rank_no >= 1` | — | — | L1 | 明文 |
| `rule_version` | `VARCHAR(16)` | NOT NULL | — | — | L1 | 明文 |
| `calculated_at` | `DATETIME` | NOT NULL | `CURRENT_TIMESTAMP` | — | L1 | 明文 |
| `created_at` | `DATETIME` | NOT NULL | `CURRENT_TIMESTAMP` | — | L1 | 明文 |

> **业务唯一**：`uk_rankings_event_user (event_id, user_id)` 保证同一赛事同一用户仅 1 条排名记录（重算时 `UPDATE` 覆盖）。`[SE-DLD]`

#### 1.2.7 `announcements`（公告）

| 字段 | 类型 | 约束 | 默认 | 枚举 | 敏感 | 脱敏 |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `BIGINT UNSIGNED` | PK, AUTO_INCREMENT | — | — | L1 | 业务编号 `N-0001` |
| `event_id` | `BIGINT UNSIGNED` | NULL, FK `fk_announcements_event` → `events.id` | NULL | — | L1 | 明文 |
| `title` | `VARCHAR(150)` | NOT NULL | — | — | L1 | 明文 |
| `content` | `TEXT` | NOT NULL | — | — | L1 | 明文（禁止夹带个人信息） |
| `status` | `VARCHAR(16)` | NOT NULL, CHECK `status IN ('draft','published','archived')` | `'draft'` | draft/published/archived `[假设]` | L1 | 明文 |
| `published_at` | `DATETIME` | NULL | NULL | — | L1 | 明文 |
| `created_by` | `BIGINT UNSIGNED` | NOT NULL, FK `fk_announcements_created_by` → `users.id` | — | — | L2 | 业务编号 |
| `created_at` | `DATETIME` | NOT NULL | `CURRENT_TIMESTAMP` | — | L1 | 明文 |
| `updated_at` | `DATETIME` | NOT NULL | `CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP` | — | L1 | 明文 |

#### 1.2.8 `audit_logs`（审计日志，`[假设]` 辅助表）

| 字段 | 类型 | 约束 | 默认 | 枚举 | 敏感 | 脱敏 |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `BIGINT UNSIGNED` | PK, AUTO_INCREMENT | — | — | L2 | 业务编号 |
| `operator_id` | `BIGINT UNSIGNED` | NULL, FK `fk_audit_operator` → `users.id` | NULL | — | L2 | 业务编号 |
| `operator_masked` | `VARCHAR(64)` | NOT NULL | — | — | L2 | 掩码 `u***01`（MASK-09） |
| `action` | `VARCHAR(64)` | NOT NULL | — | login/logout/create/update/delete/export/calculate/backup `[假设]` | L2 | 明文 |
| `target_type` | `VARCHAR(32)` | NOT NULL | — | universities/users/events/registrations/match_results/rankings/announcements | L2 | 明文 |
| `target_id` | `BIGINT UNSIGNED` | NULL | NULL | — | L2 | 业务编号 |
| `detail` | `VARCHAR(500)` | NULL | NULL | — | L2 | 脱敏摘要，禁止 L3 原文 |
| `result` | `VARCHAR(16)` | NOT NULL, CHECK `result IN ('success','fail')` | `'success'` | success/fail | L2 | 明文 |
| `created_at` | `DATETIME` | NOT NULL | `CURRENT_TIMESTAMP` | — | L2 | 明文 |

#### 1.2.9 `point_rules`（积分规则版本，`[假设]` 辅助表）

| 字段 | 类型 | 约束 | 默认 | 枚举 | 敏感 | 脱敏 |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `BIGINT UNSIGNED` | PK, AUTO_INCREMENT | — | — | L1 | 业务编号 |
| `version` | `VARCHAR(16)` | NOT NULL, UNIQUE `uk_point_rules_version` | — | — | L1 | 明文 |
| `win_points` | `INT` | NOT NULL, CHECK `win_points >= 0` | `2` | — | L1 | 明文（A02 ASM-06 `[假设]`） |
| `lose_points` | `INT` | NOT NULL, CHECK `lose_points >= 0` | `1` | — | L1 | 明文 |
| `walkover_points` | `INT` | NOT NULL, CHECK `walkover_points >= 0` | `0` | — | L1 | 明文 |
| `is_active` | `TINYINT` | NOT NULL, CHECK `is_active IN (0,1)` | `1` | 1=当前生效 | L1 | 明文 |
| `created_by` | `BIGINT UNSIGNED` | NOT NULL, FK `fk_point_rules_created_by` → `users.id` | — | — | L2 | 业务编号 |
| `created_at` | `DATETIME` | NOT NULL | `CURRENT_TIMESTAMP` | — | L1 | 明文 |

### 1.3 物理 `erDiagram`（覆盖全部 9 张表）`[SE-DLD][TRACE]`

```mermaid
erDiagram
    %% ===== A05 物理 ER · 9 表（8 业务/辅助 + point_rules） =====
    %% 表名以第 2 节表清单为准；PK/FK/UK 与 DDL 一致

    universities {
        bigint id PK
        varchar code UK
        varchar name
        varchar region
        varchar status
        datetime created_at
        datetime updated_at
    }

    users {
        bigint id PK
        varchar username UK
        varchar password_hash
        varchar real_name
        varchar real_name_masked
        varchar role
        varbinary phone_cipher
        char phone_hash UK
        varchar phone_masked
        varbinary email_cipher
        char email_hash UK
        varchar email_masked
        varbinary student_no_cipher
        char student_no_hash UK
        varchar student_no_masked
        bigint college_id FK
        varchar status
        datetime last_login_at
        datetime created_at
        datetime updated_at
    }

    events {
        bigint id PK
        varchar name
        datetime start_time
        datetime end_time
        varchar location
        varchar format
        varchar status
        bigint college_id FK
        bigint created_by FK
        datetime created_at
        datetime updated_at
    }

    registrations {
        bigint id PK
        varchar registration_no UK
        bigint event_id FK
        bigint user_id FK
        varchar status
        tinyint active_flag
        varchar idempotency_key UK
        bigint created_by FK
        datetime created_at
        datetime updated_at
    }

    match_results {
        bigint id PK
        bigint event_id FK
        bigint registration_id FK
        varchar round
        bigint opponent_registration_id FK
        int score_a
        int score_b
        varchar result
        tinyint active_flag
        varchar idempotency_key UK
        bigint recorded_by FK
        datetime created_at
        datetime updated_at
    }

    rankings {
        bigint id PK
        bigint event_id FK
        bigint user_id FK
        int points
        int rank_no
        varchar rule_version
        datetime calculated_at
        datetime created_at
    }

    announcements {
        bigint id PK
        bigint event_id FK
        varchar title
        text content
        varchar status
        datetime published_at
        bigint created_by FK
        datetime created_at
        datetime updated_at
    }

    audit_logs {
        bigint id PK
        bigint operator_id FK
        varchar operator_masked
        varchar action
        varchar target_type
        bigint target_id
        varchar detail
        varchar result
        datetime created_at
    }

    point_rules {
        bigint id PK
        varchar version UK
        int win_points
        int lose_points
        int walkover_points
        tinyint is_active
        bigint created_by FK
        datetime created_at
    }

    %% ===== 关系与基数 =====
    universities ||--o{ users : "所属 1—N"
    universities ||--o{ events : "主办 1—N"
    events ||--o{ registrations : "包含 1—N"
    users ||--o{ registrations : "提交 1—N"
    events ||--o{ match_results : "包含 1—N"
    registrations ||--o{ match_results : "参赛方 1—N"
    registrations ||--o{ match_results : "对手方 0—N"
    events ||--o{ rankings : "产生 1—N"
    users ||--o{ rankings : "获得 1—N"
    events ||--o{ announcements : "发布 0—N"
    users ||--o{ audit_logs : "操作 0—N"
    users ||--o{ point_rules : "创建 0—N"
```

**基数核对**：高校 1—N 用户 ✅；高校 1—N 赛事 ✅；赛事 1—N 报名 ✅；用户 1—N 报名 ✅；赛事 1—N 成绩 ✅；报名 1—N 成绩（参赛方/对手方）✅；赛事 1—N 排名 ✅；用户 1—N 排名 ✅；赛事 0—N 公告 ✅；用户 0—N 审计 ✅；用户 0—N 规则 ✅。与 A04 D5 的 7 实体关系一致，新增 `audit_logs`/`point_rules` 为辅助表。`[TRACE]`

---

## 2. `DDL` 可执行脚本（MySQL 8.0）`[SE-CODING][STACK]`

> 执行顺序按依赖：`universities` → `users` → `events` → `registrations` → `match_results` → `rankings` → `announcements` → `audit_logs` → `point_rules`。脚本可重复执行（`CREATE TABLE IF NOT EXISTS`），不包含 `DROP`。`[SE-MAINT]`

```sql
-- =====================================================================
-- A05 DDL · 高校乒乓球赛事管理系统 · MySQL 8.0
-- 库：pingpong_league ｜ 引擎：InnoDB ｜ 字符集：utf8mb4
-- 说明：仅模拟数据；L3 字段密文/哈希/掩码；禁止明文入库
-- =====================================================================

CREATE DATABASE IF NOT EXISTS `pingpong_league`
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_0900_ai_ci;

USE `pingpong_league`;

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 1;

-- ---------------------------------------------------------------------
-- 1. universities 高校
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `universities` (
  `id`          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `code`        VARCHAR(32)     NOT NULL COMMENT '高校代码（唯一）',
  `name`        VARCHAR(100)    NOT NULL COMMENT '高校名称',
  `region`      VARCHAR(64)     NOT NULL COMMENT '所在地区',
  `status`      VARCHAR(16)     NOT NULL DEFAULT 'active' COMMENT '状态：active/inactive',
  `created_at`  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_universities_code` (`code`),
  KEY `idx_universities_name` (`name`),
  KEY `idx_universities_region_status` (`region`, `status`),
  CONSTRAINT `chk_universities_status` CHECK (`status` IN ('active','inactive'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='高校信息';

-- ---------------------------------------------------------------------
-- 2. users 用户
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `users` (
  `id`                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `username`          VARCHAR(64)     NOT NULL COMMENT '登录账号（唯一）',
  `password_hash`     VARCHAR(100)    NOT NULL COMMENT '口令哈希（BCrypt，禁止明文）',
  `real_name`         VARCHAR(64)     NOT NULL COMMENT '姓名（L3，禁止明文展示/日志）',
  `real_name_masked`  VARCHAR(64)     NOT NULL COMMENT '姓名掩码（如 王**）',
  `role`              VARCHAR(16)     NOT NULL DEFAULT 'athlete' COMMENT '角色：admin/staff/athlete',
  `phone_cipher`      VARBINARY(256)  NULL COMMENT '手机号密文（AES-GCM）',
  `phone_hash`        CHAR(64)        NULL COMMENT '手机号检索哈希（HMAC-SHA256）',
  `phone_masked`      VARCHAR(20)     NULL COMMENT '手机号掩码（如 138****8000）',
  `email_cipher`      VARBINARY(256)  NULL COMMENT '邮箱密文（AES-GCM）',
  `email_hash`        CHAR(64)        NULL COMMENT '邮箱检索哈希（HMAC-SHA256）',
  `email_masked`      VARCHAR(64)     NULL COMMENT '邮箱掩码（如 li***@example.edu.cn）',
  `student_no_cipher` VARBINARY(256)  NULL COMMENT '学号密文（虚构编号）',
  `student_no_hash`   CHAR(64)        NULL COMMENT '学号检索哈希（HMAC-SHA256）',
  `student_no_masked` VARCHAR(20)     NULL COMMENT '学号掩码（如 20****01）',
  `college_id`        BIGINT UNSIGNED NOT NULL COMMENT '所属高校',
  `status`            VARCHAR(16)     NOT NULL DEFAULT 'active' COMMENT '状态：active/banned',
  `last_login_at`     DATETIME        NULL COMMENT '最近登录时间',
  `created_at`        DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`        DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_users_username` (`username`),
  UNIQUE KEY `uk_users_phone_hash` (`phone_hash`),
  UNIQUE KEY `uk_users_email_hash` (`email_hash`),
  UNIQUE KEY `uk_users_student_no_hash` (`student_no_hash`),
  KEY `idx_users_college_role_status` (`college_id`, `role`, `status`),
  KEY `idx_users_role_created` (`role`, `created_at`),
  KEY `idx_users_status_last_login` (`status`, `last_login_at`),
  CONSTRAINT `fk_users_college` FOREIGN KEY (`college_id`) REFERENCES `universities` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `chk_users_role` CHECK (`role` IN ('admin','staff','athlete')),
  CONSTRAINT `chk_users_status` CHECK (`status` IN ('active','banned'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='用户账号与角色';

-- ---------------------------------------------------------------------
-- 3. events 赛事
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `events` (
  `id`          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `name`        VARCHAR(120)    NOT NULL COMMENT '赛事名称',
  `start_time`  DATETIME        NOT NULL COMMENT '开始时间',
  `end_time`    DATETIME        NOT NULL COMMENT '结束时间',
  `location`    VARCHAR(120)    NOT NULL COMMENT '地点',
  `format`      VARCHAR(32)     NOT NULL DEFAULT 'single_elimination' COMMENT '赛制：single_elimination/round_robin',
  `status`      VARCHAR(16)     NOT NULL DEFAULT 'draft' COMMENT '状态：draft/open/ongoing/finished',
  `college_id`  BIGINT UNSIGNED NOT NULL COMMENT '主办高校',
  `created_by`  BIGINT UNSIGNED NOT NULL COMMENT '创建人',
  `created_at`  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_events_college_status_start` (`college_id`, `status`, `start_time`),
  KEY `idx_events_status_start` (`status`, `start_time`),
  KEY `idx_events_created_by` (`created_by`),
  CONSTRAINT `fk_events_college` FOREIGN KEY (`college_id`) REFERENCES `universities` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `fk_events_created_by` FOREIGN KEY (`created_by`) REFERENCES `users` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `chk_events_status` CHECK (`status` IN ('draft','open','ongoing','finished')),
  CONSTRAINT `chk_events_format` CHECK (`format` IN ('single_elimination','round_robin')),
  CONSTRAINT `chk_events_time` CHECK (`end_time` > `start_time`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='赛事信息';

-- ---------------------------------------------------------------------
-- 4. registrations 报名
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `registrations` (
  `id`              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `registration_no` VARCHAR(32)     NOT NULL COMMENT '报名编号（唯一）',
  `event_id`        BIGINT UNSIGNED NOT NULL COMMENT '赛事',
  `user_id`         BIGINT UNSIGNED NOT NULL COMMENT '用户',
  `status`          VARCHAR(16)     NOT NULL DEFAULT 'pending' COMMENT '状态：pending/confirmed/cancelled',
  `active_flag`     TINYINT         NOT NULL DEFAULT 1 COMMENT '有效报名标记：1=有效，0=已取消',
  `idempotency_key` VARCHAR(64)     NULL COMMENT '幂等键（重复提交去重）',
  `created_by`      BIGINT UNSIGNED NOT NULL COMMENT '登记人',
  `created_at`      DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`      DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_registrations_no` (`registration_no`),
  UNIQUE KEY `uk_registrations_idem` (`idempotency_key`),
  UNIQUE KEY `uk_registrations_active` (`event_id`, `user_id`, `active_flag`),
  KEY `idx_registrations_user_status` (`user_id`, `status`, `created_at`),
  KEY `idx_registrations_event_status` (`event_id`, `status`, `created_at`),
  KEY `idx_registrations_created_by` (`created_by`),
  CONSTRAINT `fk_registrations_event` FOREIGN KEY (`event_id`) REFERENCES `events` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `fk_registrations_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `fk_registrations_created_by` FOREIGN KEY (`created_by`) REFERENCES `users` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `chk_registrations_status` CHECK (`status` IN ('pending','confirmed','cancelled')),
  CONSTRAINT `chk_registrations_active_flag` CHECK (`active_flag` IN (0,1)),
  CONSTRAINT `chk_registrations_status_flag` CHECK (
    (`status` = 'cancelled' AND `active_flag` = 0) OR
    (`status` IN ('pending','confirmed') AND `active_flag` = 1)
  )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='报名记录';

-- ---------------------------------------------------------------------
-- 5. match_results 比赛成绩
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `match_results` (
  `id`                        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `event_id`                  BIGINT UNSIGNED NOT NULL COMMENT '赛事',
  `registration_id`           BIGINT UNSIGNED NOT NULL COMMENT '参赛方报名',
  `round`                     VARCHAR(32)     NOT NULL COMMENT '轮次（如 R16/QF/SF/F）',
  `opponent_registration_id`  BIGINT UNSIGNED NULL COMMENT '对手方报名',
  `score_a`                   INT             NOT NULL COMMENT '参赛方比分',
  `score_b`                   INT             NOT NULL COMMENT '对手方比分',
  `result`                    VARCHAR(8)      NOT NULL COMMENT '结果：win/lose/walkover',
  `active_flag`               TINYINT         NOT NULL DEFAULT 1 COMMENT '有效成绩标记：1=有效，0=作废',
  `idempotency_key`           VARCHAR(64)     NULL COMMENT '幂等键（重复录入去重）',
  `recorded_by`               BIGINT UNSIGNED NOT NULL COMMENT '录入人',
  `created_at`                DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`                DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_results_idem` (`idempotency_key`),
  UNIQUE KEY `uk_results_active` (`event_id`, `registration_id`, `round`, `active_flag`),
  KEY `idx_results_event_round` (`event_id`, `round`, `created_at`),
  KEY `idx_results_registration` (`registration_id`, `active_flag`),
  KEY `idx_results_opponent` (`opponent_registration_id`),
  KEY `idx_results_recorded_by` (`recorded_by`),
  CONSTRAINT `fk_results_event` FOREIGN KEY (`event_id`) REFERENCES `events` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `fk_results_registration` FOREIGN KEY (`registration_id`) REFERENCES `registrations` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `fk_results_opponent` FOREIGN KEY (`opponent_registration_id`) REFERENCES `registrations` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `fk_results_recorded_by` FOREIGN KEY (`recorded_by`) REFERENCES `users` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `chk_results_scores` CHECK (`score_a` >= 0 AND `score_b` >= 0),
  CONSTRAINT `chk_results_result` CHECK (`result` IN ('win','lose','walkover')),
  CONSTRAINT `chk_results_active_flag` CHECK (`active_flag` IN (0,1)),
  CONSTRAINT `chk_results_result_score` CHECK (
    (`result` = 'win'  AND `score_a` > `score_b`) OR
    (`result` = 'lose' AND `score_a` < `score_b`) OR
    (`result` = 'walkover')
  )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='比赛成绩';

-- ---------------------------------------------------------------------
-- 6. rankings 积分排名
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `rankings` (
  `id`            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `event_id`      BIGINT UNSIGNED NOT NULL COMMENT '赛事',
  `user_id`       BIGINT UNSIGNED NOT NULL COMMENT '用户',
  `points`        INT             NOT NULL DEFAULT 0 COMMENT '积分',
  `rank_no`       INT             NOT NULL COMMENT '排名',
  `rule_version`  VARCHAR(16)     NOT NULL COMMENT '积分规则版本',
  `calculated_at` DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '计算时间',
  `created_at`    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_rankings_event_user` (`event_id`, `user_id`),
  KEY `idx_rankings_event_points` (`event_id`, `points` DESC, `rank_no` ASC),
  KEY `idx_rankings_user` (`user_id`),
  CONSTRAINT `fk_rankings_event` FOREIGN KEY (`event_id`) REFERENCES `events` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `fk_rankings_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `chk_rankings_points` CHECK (`points` >= 0),
  CONSTRAINT `chk_rankings_rank_no` CHECK (`rank_no` >= 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='积分排名';

-- ---------------------------------------------------------------------
-- 7. announcements 公告
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `announcements` (
  `id`           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `event_id`     BIGINT UNSIGNED NULL COMMENT '关联赛事（可空）',
  `title`        VARCHAR(150)    NOT NULL COMMENT '标题',
  `content`      TEXT            NOT NULL COMMENT '正文（禁止夹带个人信息）',
  `status`       VARCHAR(16)     NOT NULL DEFAULT 'draft' COMMENT '状态：draft/published/archived',
  `published_at` DATETIME        NULL COMMENT '发布时间',
  `created_by`   BIGINT UNSIGNED NOT NULL COMMENT '创建人',
  `created_at`   DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`   DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_announcements_status_published` (`status`, `published_at`),
  KEY `idx_announcements_event_status` (`event_id`, `status`),
  KEY `idx_announcements_created_by` (`created_by`),
  CONSTRAINT `fk_announcements_event` FOREIGN KEY (`event_id`) REFERENCES `events` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `fk_announcements_created_by` FOREIGN KEY (`created_by`) REFERENCES `users` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `chk_announcements_status` CHECK (`status` IN ('draft','published','archived'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='赛事公告';

-- ---------------------------------------------------------------------
-- 8. audit_logs 审计日志（辅助表）
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `audit_logs` (
  `id`              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `operator_id`     BIGINT UNSIGNED NULL COMMENT '操作人（可空，系统任务）',
  `operator_masked` VARCHAR(64)     NOT NULL COMMENT '操作人掩码（如 u***01）',
  `action`          VARCHAR(64)     NOT NULL COMMENT '动作：login/logout/create/update/delete/export/calculate/backup',
  `target_type`     VARCHAR(32)     NOT NULL COMMENT '对象类型：universities/users/events/registrations/match_results/rankings/announcements',
  `target_id`       BIGINT UNSIGNED NULL COMMENT '对象主键',
  `detail`          VARCHAR(500)    NULL COMMENT '脱敏摘要（禁止 L3 原文）',
  `result`          VARCHAR(16)     NOT NULL DEFAULT 'success' COMMENT '结果：success/fail',
  `created_at`      DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  KEY `idx_audit_created` (`created_at`),
  KEY `idx_audit_operator_created` (`operator_id`, `created_at`),
  KEY `idx_audit_action_created` (`action`, `created_at`),
  KEY `idx_audit_target` (`target_type`, `target_id`),
  CONSTRAINT `fk_audit_operator` FOREIGN KEY (`operator_id`) REFERENCES `users` (`id`) ON UPDATE RESTRICT ON DELETE SET NULL,
  CONSTRAINT `chk_audit_result` CHECK (`result` IN ('success','fail'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='审计日志（脱敏）';

-- ---------------------------------------------------------------------
-- 9. point_rules 积分规则版本（辅助表）
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `point_rules` (
  `id`               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `version`          VARCHAR(16)     NOT NULL COMMENT '规则版本（唯一）',
  `win_points`       INT             NOT NULL DEFAULT 2 COMMENT '胜场积分',
  `lose_points`      INT             NOT NULL DEFAULT 1 COMMENT '负场积分',
  `walkover_points`  INT             NOT NULL DEFAULT 0 COMMENT '弃权积分',
  `is_active`        TINYINT         NOT NULL DEFAULT 1 COMMENT '是否当前生效：1=是，0=否',
  `created_by`       BIGINT UNSIGNED NOT NULL COMMENT '创建人',
  `created_at`       DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_point_rules_version` (`version`),
  KEY `idx_point_rules_active` (`is_active`, `created_at`),
  KEY `idx_point_rules_created_by` (`created_by`),
  CONSTRAINT `fk_point_rules_created_by` FOREIGN KEY (`created_by`) REFERENCES `users` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `chk_point_rules_points` CHECK (`win_points` >= 0 AND `lose_points` >= 0 AND `walkover_points` >= 0),
  CONSTRAINT `chk_point_rules_active` CHECK (`is_active` IN (0,1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='积分规则版本';

-- ---------------------------------------------------------------------
-- 10. 脱敏视图（供导出/评阅只读，禁止 L3 原文）
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW `v_users_masked` AS
SELECT
  u.`id`,
  CONCAT('U-', LPAD(u.`id`, 4, '0')) AS `user_no`,
  u.`username`,
  u.`real_name_masked` AS `real_name`,
  u.`role`,
  u.`phone_masked` AS `phone`,
  u.`email_masked` AS `email`,
  u.`student_no_masked` AS `student_no`,
  u.`college_id`,
  u.`status`,
  u.`created_at`
FROM `users` u;

CREATE OR REPLACE VIEW `v_registrations_masked` AS
SELECT
  r.`id`,
  r.`registration_no`,
  r.`event_id`,
  CONCAT('U-', LPAD(r.`user_id`, 4, '0')) AS `user_no`,
  u.`real_name_masked` AS `real_name`,
  u.`college_id`,
  r.`status`,
  r.`created_at`
FROM `registrations` r
JOIN `users` u ON u.`id` = r.`user_id`;

CREATE OR REPLACE VIEW `v_rankings_masked` AS
SELECT
  k.`id`,
  k.`event_id`,
  CONCAT('U-', LPAD(k.`user_id`, 4, '0')) AS `user_no`,
  u.`real_name_masked` AS `real_name`,
  u.`college_id`,
  k.`points`,
  k.`rank_no`,
  k.`rule_version`,
  k.`calculated_at`
FROM `rankings` k
JOIN `users` u ON u.`id` = k.`user_id`;
```

> **DDL 说明**：`CHECK` 约束在 MySQL 8.0.16+ 生效；`rankings` 的 `idx_rankings_event_points` 使用 `DESC` 索引列（MySQL 8.0 支持降序索引）。`audit_logs.operator_id` 的 `ON DELETE SET NULL` 保证用户删除不破坏审计链。`[STACK][SEC]`

---

## 3. `IDX` 索引设计与慢查询优化 `[SE-DLD][SE-CODING]`

### 3.1 索引清单

| 索引名 | 表 | 列 | 类型 | 最左前缀 | 选择性（模拟数据） | 理由 |
| --- | --- | --- | --- | --- | --- | --- |
| `uk_universities_code` | `universities` | `code` | UNIQUE | `code` | 高（唯一） | 高校代码唯一校验（REQ-03） |
| `idx_universities_name` | `universities` | `name` | BTREE | `name` | 中 | 列表按名称排序/前缀筛选 |
| `idx_universities_region_status` | `universities` | `region, status` | BTREE | `region` | 中 | 按地区+状态筛选（REQ-03/19） |
| `uk_users_username` | `users` | `username` | UNIQUE | `username` | 高 | 登录账号唯一（REQ-01/04） |
| `uk_users_phone_hash` | `users` | `phone_hash` | UNIQUE | `phone_hash` | 高 | 手机号检索去重（密文检索） |
| `uk_users_email_hash` | `users` | `email_hash` | UNIQUE | `email_hash` | 高 | 邮箱检索去重 |
| `uk_users_student_no_hash` | `users` | `student_no_hash` | UNIQUE | `student_no_hash` | 高 | 学号检索去重 |
| `idx_users_college_role_status` | `users` | `college_id, role, status` | BTREE | `college_id` | 中 | 按高校+角色+状态查询统计（REQ-04/13） |
| `idx_users_role_created` | `users` | `role, created_at` | BTREE | `role` | 中 | 按角色+时间检索（后台管理） |
| `idx_users_status_last_login` | `users` | `status, last_login_at` | BTREE | `status` | 中 | 停用用户/活跃度统计 |
| `idx_events_college_status_start` | `events` | `college_id, status, start_time` | BTREE | `college_id` | 中 | 按高校+状态+时间筛选（REQ-05/19） |
| `idx_events_status_start` | `events` | `status, start_time` | BTREE | `status` | 中 | 报名中/进行中赛事列表 |
| `idx_events_created_by` | `events` | `created_by` | BTREE | `created_by` | 中 | 工作人员本赛事范围鉴权 |
| `uk_registrations_no` | `registrations` | `registration_no` | UNIQUE | `registration_no` | 高 | 报名编号唯一 |
| `uk_registrations_idem` | `registrations` | `idempotency_key` | UNIQUE | `idempotency_key` | 高 | 幂等去重（重复提交） |
| `uk_registrations_active` | `registrations` | `event_id, user_id, active_flag` | UNIQUE | `event_id` | 高 | 同用户同赛事仅 1 次有效报名 |
| `idx_registrations_user_status` | `registrations` | `user_id, status, created_at` | BTREE | `user_id` | 中 | 运动员查看本人报名（REQ-06） |
| `idx_registrations_event_status` | `registrations` | `event_id, status, created_at` | BTREE | `event_id` | 中 | 工作人员按赛事审核报名 |
| `uk_results_idem` | `match_results` | `idempotency_key` | UNIQUE | `idempotency_key` | 高 | 幂等去重（重复录入） |
| `uk_results_active` | `match_results` | `event_id, registration_id, round, active_flag` | UNIQUE | `event_id` | 高 | 同报名同轮次仅 1 条有效成绩 |
| `idx_results_event_round` | `match_results` | `event_id, round, created_at` | BTREE | `event_id` | 中 | 按赛事/轮次查询成绩（REQ-08） |
| `idx_results_registration` | `match_results` | `registration_id, active_flag` | BTREE | `registration_id` | 中 | 按选手查询成绩 |
| `uk_rankings_event_user` | `rankings` | `event_id, user_id` | UNIQUE | `event_id` | 高 | 同赛事同用户仅 1 条排名 |
| `idx_rankings_event_points` | `rankings` | `event_id, points DESC, rank_no ASC` | BTREE | `event_id` | 高 | 排名榜按积分降序、名次升序（REQ-11） |
| `idx_rankings_user` | `rankings` | `user_id` | BTREE | `user_id` | 中 | 按用户查询排名 |
| `idx_announcements_status_published` | `announcements` | `status, published_at` | BTREE | `status` | 中 | 已发布公告列表（REQ-12/18） |
| `idx_announcements_event_status` | `announcements` | `event_id, status` | BTREE | `event_id` | 中 | 按赛事查公告 |
| `idx_audit_created` | `audit_logs` | `created_at` | BTREE | `created_at` | 中 | 审计按时间检索（REQ-14） |
| `idx_audit_operator_created` | `audit_logs` | `operator_id, created_at` | BTREE | `operator_id` | 中 | 按操作人检索 |
| `idx_audit_action_created` | `audit_logs` | `action, created_at` | BTREE | `action` | 中 | 按动作检索 |
| `idx_audit_target` | `audit_logs` | `target_type, target_id` | BTREE | `target_type` | 中 | 按对象追溯 |
| `uk_point_rules_version` | `point_rules` | `version` | UNIQUE | `version` | 高 | 规则版本唯一 |
| `idx_point_rules_active` | `point_rules` | `is_active, created_at` | BTREE | `is_active` | 中 | 取当前生效规则 |

> 选择性说明：模拟数据量小（NFR-03），选择性为相对评估；`LIKE '%关键词%'` 无法走 B+Tree，数据量小可接受，或改用前缀索引/`FULLTEXT`（见 3.3）。`[SE-DLD]`

### 3.2 慢查询与 `EXPLAIN ANALYZE` 优化对比（阈值 200 ms `[假设]`）

**慢查询 1：排名榜按赛事查询（REQ-11）**

```sql
-- 优化前：无复合索引，按 event_id 过滤后 filesort
SELECT k.id, k.user_id, k.points, k.rank_no
FROM rankings k
WHERE k.event_id = 1
ORDER BY k.points DESC, k.rank_no ASC
LIMIT 20;
```

```sql
-- EXPLAIN ANALYZE（优化前，模拟数据 800 行）
EXPLAIN ANALYZE
SELECT k.id, k.user_id, k.points, k.rank_no
FROM rankings k
WHERE k.event_id = 1
ORDER BY k.points DESC, k.rank_no ASC
LIMIT 20;
-- 预期：type=ALL 或 ref + Using filesort，耗时 ~180-260 ms（超阈值）
```

```sql
-- 优化后：使用 idx_rankings_event_points (event_id, points DESC, rank_no ASC)
-- 预期：type=ref，Using index condition，无 filesort，耗时 ~5-15 ms
```

**慢查询 2：用户列表按高校+角色+状态筛选（REQ-04）**

```sql
-- 优化前：仅单列索引，回表 + 过滤
SELECT u.id, u.username, u.real_name_masked, u.role, u.status
FROM users u
WHERE u.college_id = 3 AND u.role = 'athlete' AND u.status = 'active'
ORDER BY u.created_at DESC
LIMIT 20;
```

```sql
-- EXPLAIN ANALYZE（优化前）
EXPLAIN ANALYZE
SELECT u.id, u.username, u.real_name_masked, u.role, u.status
FROM users u
WHERE u.college_id = 3 AND u.role = 'athlete' AND u.status = 'active'
ORDER BY u.created_at DESC
LIMIT 20;
-- 预期：type=ref + Using where + Using filesort，耗时 ~120-220 ms
```

```sql
-- 优化后：idx_users_college_role_status (college_id, role, status) 覆盖过滤，
-- 排序仍可能 filesort（数据量小可接受）；若需消除 filesort 可扩展索引为
-- (college_id, role, status, created_at DESC)（[假设] 视数据量决定）
-- 预期：type=ref，耗时 ~10-30 ms
```

**慢查询 3：审计日志按动作+时间检索（REQ-14）**

```sql
-- 优化前：仅 created_at 索引，action 过滤回表
SELECT a.id, a.operator_masked, a.action, a.target_type, a.created_at
FROM audit_logs a
WHERE a.action = 'export' AND a.created_at >= '2026-01-01'
ORDER BY a.created_at DESC
LIMIT 50;
```

```sql
-- EXPLAIN ANALYZE（优化前）
EXPLAIN ANALYZE
SELECT a.id, a.operator_masked, a.action, a.target_type, a.created_at
FROM audit_logs a
WHERE a.action = 'export' AND a.created_at >= '2026-01-01'
ORDER BY a.created_at DESC
LIMIT 50;
-- 预期：type=range + Using where + Using filesort，耗时 ~150-300 ms
```

```sql
-- 优化后：idx_audit_action_created (action, created_at) 最左前缀命中，
-- 预期：type=range，Using index condition，耗时 ~10-40 ms
```

### 3.3 分页/排序/模糊查询策略

| 场景 | 策略 | 说明 |
| --- | --- | --- |
| 分页 | `LIMIT offset, size`；深分页用 `WHERE id > last_id ORDER BY id LIMIT size`（游标分页） | 模拟数据量小，普通分页可接受；避免 `SELECT *` |
| 排序 | 排名榜 `ORDER BY points DESC, rank_no ASC` 走 `idx_rankings_event_points` | 降序索引列 |
| 模糊查询 | `LIKE '%关键词%'` 无法走 B+Tree；数据量小可接受；或前缀 `LIKE '关键词%'` 走索引；或 `FULLTEXT`（`ngram` 解析器） | 高校名称/公告标题模糊搜索 `[假设]` 数据量小用 `LIKE`，超 1 万行再评估 `FULLTEXT` |
| 避免 `SELECT *` | 所有查询显式列名；导出走脱敏视图 | 减少回表与 L3 泄露风险 |

> 阈值 200 ms 为 `[假设]`（NFR-02 接口 ≤1s，数据库层更严）；`EXPLAIN ANALYZE` 需在 MySQL 8.0.18+ 执行。`[SE-TEST]`

---

## 4. `NORM` 规范化分析 `[SE-DLD]`

| 表 | 1NF | 2NF | 3NF | BCNF | 反范式/冗余说明 |
| --- | --- | --- | --- | --- | --- |
| `universities` | ✅ 原子字段 | ✅ 单列 PK | ✅ 无传递依赖 | ✅ | 无冗余 |
| `users` | ✅ | ✅ | ✅ | ✅ | `real_name_masked`/`phone_masked`/`email_masked`/`student_no_masked` 为**展示冗余**：避免每次查询实时掩码计算，且保证导出/列表直接读掩码列不触 L3 原文；一致性由写入服务同事务维护（`*_cipher`/`*_hash`/`*_masked` 同写同清）。`[SEC]` |
| `events` | ✅ | ✅ | ✅ | ✅ | 无冗余；`college_id` 外键引用高校 |
| `registrations` | ✅ | ✅ | ✅ | ✅ | `active_flag` 为**业务状态冗余**：配合唯一索引实现「仅 1 次有效报名」，避免依赖 `status` 计算；与 `status` 一致性由 CHECK 约束保证 |
| `match_results` | ✅ | ✅ | ✅ | ✅ | `active_flag` 同上；`opponent_registration_id` 为对阵关系，非冗余 |
| `rankings` | ✅ | ✅ | ✅ | ✅ | `points`/`rank_no` 为**计算结果冗余**：由成绩+规则计算得出，重算时覆盖；`rule_version` 记录计算依据，保证可追溯 |
| `announcements` | ✅ | ✅ | ✅ | ✅ | 无冗余 |
| `audit_logs` | ✅ | ✅ | ✅ | ✅ | `operator_masked` 为**审计冗余**：用户删除/改名后审计仍可读，避免 JOIN 失效；`detail` 存脱敏摘要 |
| `point_rules` | ✅ | ✅ | ✅ | ✅ | 无冗余；版本化设计避免修改历史规则影响已算排名 |

**反范式原则**：仅对「展示掩码」「业务唯一标记」「计算结果」「审计快照」四类做有理由冗余，均给出一致性维护方式；不做无理由宽表。`[SE-DLD][TRACE]`

---

## 5. `TX` 事务设计 `[SE-DLD][SE-CODING]`

### 5.1 事务清单

| TX-ID | 场景 | 边界 | 隔离级别 | 锁策略 | 幂等键 | 补偿/重试 |
| --- | --- | --- | --- | --- | --- | --- |
| TX-01 | 报名提交（名额并发控制） | `registrations` 插入 + `events` 状态校验 | REPEATABLE READ（InnoDB 默认） | `SELECT ... FOR UPDATE` 锁赛事行；业务唯一索引 `uk_registrations_active` 兜底 | `idempotency_key` | 唯一键冲突返回幂等提示；失败回滚 |
| TX-02 | 高校信息管理主流程写入（新增/编辑） | `universities` 写入 + `audit_logs` 写入 | REPEATABLE READ | 唯一索引 `uk_universities_code` 兜底；条件更新 `UPDATE ... WHERE id=? AND status=?` | 请求 ID（可选） | 代码重复返回业务错误；失败回滚 |
| TX-03 | 成绩录入（幂等） | `match_results` 插入 + `audit_logs` | REPEATABLE READ | 唯一索引 `uk_results_active` + `uk_results_idem` 兜底 | `idempotency_key` | 重复提交返回幂等提示；失败回滚 |
| TX-04 | 积分计算与排名生成 | `rankings` 批量 UPSERT + `audit_logs` | REPEATABLE READ | `INSERT ... ON DUPLICATE KEY UPDATE`（`uk_rankings_event_user`）；按 `event_id` 范围更新 | 计算批次号 | 失败整体回滚；可重算 |
| TX-05 | 后台批量/导出 | 只读查询 + `audit_logs` 写入 | REPEATABLE READ（只读可用 `READ COMMITTED` 降低锁） | 无行锁（只读）；导出走脱敏视图 | 导出任务 ID | 导出失败记审计 fail；不修改业务数据 |

### 5.2 并发/重复提交时序（报名提交 TX-01）

```mermaid
sequenceDiagram
    autonumber
    participant S1 as 工作人员A
    participant S2 as 工作人员B
    participant BE as 后端服务
    participant DB as MySQL 8.0

    S1->>BE: 提交报名（event=1,user=5,idem=K1）
    S2->>BE: 重复提交报名（event=1,user=5,idem=K1）
    BE->>DB: BEGIN
    BE->>DB: SELECT status FROM events WHERE id=1 FOR UPDATE
    DB-->>BE: status=open（行锁）
    BE->>DB: INSERT INTO registrations(... idempotency_key=K1)
    DB-->>BE: 成功（id=101）
    BE->>DB: INSERT INTO audit_logs(...)
    BE->>DB: COMMIT
    BE-->>S1: 200 报名成功

    BE->>DB: BEGIN（S2 请求）
    BE->>DB: SELECT status FROM events WHERE id=1 FOR UPDATE
    DB-->>BE: 等待 S1 释放行锁后返回 status=open
    BE->>DB: INSERT INTO registrations(... idempotency_key=K1)
    DB-->>BE: 唯一键冲突（uk_registrations_idem）
    BE->>DB: ROLLBACK
    BE-->>S2: 200 幂等提示（已报名，返回原记录）
```

**并发控制要点**：`SELECT ... FOR UPDATE` 锁赛事行避免名额超卖；业务唯一索引 `uk_registrations_active`/`uk_registrations_idem` 兜底防止重复；避免间隙锁死锁——按固定顺序加锁（先赛事后报名），条件更新 `UPDATE ... WHERE status='open'` 注意索引与行锁范围。`[SE-DLD]`

**重试与补偿**：唯一键冲突（`1062`）视为幂等成功，返回原记录；死锁（`1213`）最多重试 2 次，退避 50ms；事务失败整体回滚并写 `audit_logs`（`result='fail'`）。`[SE-CODING]`

---

## 6. `MIG` 版本化迁移、回滚与备份恢复 `[SE-MAINT]`

### 6.1 迁移版本与顺序

| 版本 | 脚本 | 内容 | 依赖 | 回滚脚本 |
| --- | --- | --- | --- | --- |
| `V1.0.0` | `V1_0_0__init_schema.sql` | 建库 + 9 表 + 3 视图（第 2 节 DDL） | — | `U1_0_0__drop_schema.sql`（仅测试库） |
| `V1.0.1` | `V1_0_1__seed_demo.sql` | 种子数据（第 8 节） | V1.0.0 | `U1_0_1__delete_seed.sql` |
| `V1.1.0` | `V1_1_0__add_indexes.sql` | 补充索引（如 `idx_users_college_role_status_created`） | V1.0.0 | `U1_1_0__drop_indexes.sql` |

> 版本号遵循 `V<major>_<minor>_<patch>__<desc>.sql`；迁移脚本**只增不删**，禁止 `DROP TABLE` 生产表；回滚脚本仅用于测试库/演练库。`[SE-MAINT]`

### 6.2 迁移前备份与校验（bash）

```bash
#!/usr/bin/env bash
# A05 迁移前备份 + 校验 + 还原到临时库验证
set -euo pipefail

DB_NAME="pingpong_league"
BACKUP_DIR="./backups"
TS=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="${BACKUP_DIR}/${DB_NAME}_${TS}.sql"

mkdir -p "${BACKUP_DIR}"

# 1. 迁移前快照（单事务一致性备份，含存储过程/触发器）
mysqldump --single-transaction --routines --triggers \
  --default-character-set=utf8mb4 \
  -h 127.0.0.1 -P 3306 -u "${DB_USER}" -p"${DB_PASS}" \
  "${DB_NAME}" > "${BACKUP_FILE}"

# 2. 校验备份文件非空且含关键表
test -s "${BACKUP_FILE}"
grep -q "CREATE TABLE \`users\`" "${BACKUP_FILE}"
grep -q "CREATE TABLE \`registrations\`" "${BACKUP_FILE}"
echo "[OK] 备份完成：${BACKUP_FILE}"

# 3. 还原到临时库校验（不触碰生产库）
TMP_DB="${DB_NAME}_verify_${TS}"
mysql -h 127.0.0.1 -P 3306 -u "${DB_USER}" -p"${DB_PASS}" \
  -e "CREATE DATABASE \`${TMP_DB}\` DEFAULT CHARACTER SET utf8mb4;"
mysql -h 127.0.0.1 -P 3306 -u "${DB_USER}" -p"${DB_PASS}" \
  "${TMP_DB}" < "${BACKUP_FILE}"

# 4. 校验表数量与关键约束
TABLE_CNT=$(mysql -N -h 127.0.0.1 -P 3306 -u "${DB_USER}" -p"${DB_PASS}" \
  -e "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='${TMP_DB}' AND table_type='BASE TABLE';")
echo "[OK] 临时库表数量：${TABLE_CNT}（期望 9）"
test "${TABLE_CNT}" -eq 9

# 5. 清理临时库
mysql -h 127.0.0.1 -P 3306 -u "${DB_USER}" -p"${DB_PASS}" \
  -e "DROP DATABASE \`${TMP_DB}\`;"
echo "[OK] 备份校验通过"
```

> 凭据通过环境变量 `DB_USER`/`DB_PASS` 注入，禁止硬编码（A01 RULE-07）。`[SEC]`

### 6.3 回滚顺序与切换

| 步骤 | 动作 | 说明 |
| --- | --- | --- |
| 1 | 停止应用写入（本机进程暂停） | 避免迁移期间脏写 |
| 2 | 执行 6.2 备份 | 迁移前快照 |
| 3 | 执行迁移脚本 `V1.x.x` | 按版本顺序 |
| 4 | 校验：表数量、约束、视图、种子 | `information_schema` 查询 |
| 5 | 启动应用并冒烟测试 | 登录/列表/写入 |
| 回滚点 | 迁移失败 → 用备份还原到临时库验证 → 还原生产库 | 禁止无备份 `DROP` |
| 回滚顺序 | 先回滚应用版本 → 再回滚数据库（逆序执行 `U*.sql` 或备份还原） | 保证应用与库版本一致 |

### 6.4 RPO/RTO 与演练

| 指标 | 目标值 | 说明 |
| --- | --- | --- |
| RPO | ≤24h `[假设]` | 每日备份一次；演示前手动备份 |
| RTO | ≤30min `[假设]` | 本机还原 + 校验 |
| 演练频率 | 每 2 周 1 次 `[假设]` | 对应 A02 REQ-21 / NFR-10 |
| 演练记录 | 备份文件、还原日志、表数量校验 | 存 `docs/db/drill-*.md` |

> RPO/RTO 为 `[假设]`，待 STK-01/STK-04 确认（见第 9 节）。`[SE-MAINT]`

---

## 7. `TEST-DB` 数据库测试用例 `[SE-TEST]`

> 标注 `A08` 表示交 A08 版本管理/测试执行；证据列给出可复现命令或查询。`[SE-TEST][TRACE]`

| TC-ID | 场景 | 前置 | 步骤 | 期望 | 证据 |
| --- | --- | --- | --- | --- | --- |
| TC-DB-01 | 幂等：重复报名 | 赛事 `open`，用户 5 未报名 | 两次提交相同 `idempotency_key=K1` | 第二次返回幂等提示，`registrations` 仅 1 行 | `SELECT COUNT(*) FROM registrations WHERE idempotency_key='K1'` = 1 |
| TC-DB-02 | 并发：同用户同赛事重复报名 | 赛事 `open` | 两线程同时插入 `event=1,user=5,active_flag=1` | 仅 1 行成功，另一行唯一键冲突 | `uk_registrations_active` 冲突日志 |
| TC-DB-03 | 外键：删除被引用高校 | 高校 1 被赛事引用 | `DELETE FROM universities WHERE id=1` | 报错 `1451`，删除拒绝 | 错误码 1451 |
| TC-DB-04 | CHECK：赛事时间非法 | — | 插入 `end_time <= start_time` | 报错 `3819`，CHECK 拒绝 | 错误码 3819 |
| TC-DB-05 | CHECK：成绩胜负与比分不一致 | — | 插入 `result='win', score_a=5, score_b=7` | 报错 `3819` | 错误码 3819 |
| TC-DB-06 | 边界：比分负数 | — | 插入 `score_a=-1` | 报错 `3819` | 错误码 3819 |
| TC-DB-07 | 边界：排名 `rank_no=0` | — | 插入 `rank_no=0` | 报错 `3819` | 错误码 3819 |
| TC-DB-08 | 唯一：高校代码重复 | 已存在 `code='U001'` | 再插入 `code='U001'` | 报错 `1062` | 错误码 1062 |
| TC-DB-09 | 唯一：用户名重复 | 已存在 `username='u0001'` | 再插入 `username='u0001'` | 报错 `1062` | 错误码 1062 |
| TC-DB-10 | 迁移回滚：备份还原 | 已备份 | 还原到临时库并校验表数量 | 表数量=9，关键表存在 | 6.2 脚本输出 |
| TC-DB-11 | 慢查询：排名榜 | 800 行排名 | `EXPLAIN ANALYZE` 排名查询 | 走 `idx_rankings_event_points`，耗时 <200ms | 执行计划截图 |
| TC-DB-12 | 脱敏：视图无 L3 原文 | 种子数据 | `SELECT * FROM v_users_masked` | 无 `password_hash`/`real_name` 原文，仅掩码 | 查询结果 |
| TC-DB-13 | 脱敏：审计日志无 L3 | 执行登录/导出 | 查 `audit_logs.detail` | 无手机号/邮箱/姓名原文 | `SELECT detail FROM audit_logs` 扫描 |
| TC-DB-14 | 备份：备份文件完整性 | — | 执行 6.2 脚本 | 备份非空、含关键表、临时库校验通过 | 脚本输出 `[OK]` |
| TC-DB-15 | 状态机：报名取消后重报 | 已有 `confirmed` 报名 | 置 `cancelled`+`active_flag=0`，再插入新报名 | 新行 `active_flag=1` 成功，旧行保留 | `SELECT * FROM registrations WHERE event_id=1 AND user_id=5` |
| TC-DB-16 | 幂等：成绩重复录入 | 赛事 `ongoing` | 两次提交相同 `idempotency_key=K2` | 仅 1 行有效成绩 | `SELECT COUNT(*) FROM match_results WHERE idempotency_key='K2'` = 1 |
| TC-DB-17 | 事务：积分计算失败回滚 | 规则未配置 | 触发计算 | 事务回滚，`rankings` 无新增 | `SELECT COUNT(*) FROM rankings WHERE event_id=99` = 0 |
| TC-DB-18 | 权限：最小权限账号 | 创建只读账号 | 只读账号执行 `INSERT` | 报错 `1142` | 错误码 1142 |

---

## 8. 种子与脱敏 `[SE-CODING][SEC]`

### 8.1 种子脚本（20–50 行，虚构/掩码，密码哈希）

```sql
-- =====================================================================
-- A05 种子数据 · 仅虚构/脱敏数据 · 禁止真实 PII
-- 演示账号口令统一为虚构值 Demo@2026（BCrypt 哈希见下）
-- =====================================================================
USE `pingpong_league`;

-- 高校（3 所，虚构）
INSERT INTO `universities` (`id`,`code`,`name`,`region`,`status`) VALUES
 (1,'U001','示例大学A','华东','active'),
 (2,'U002','示例大学B','华北','active'),
 (3,'U003','示例大学C','华南','active');

-- 用户（6 个：1 管理员、2 工作人员、3 运动员；口令哈希为虚构 BCrypt 示例）
-- 注意：password_hash 为 BCrypt 哈希占位（Demo@2026 的哈希需由后端生成后替换）
INSERT INTO `users`
 (`id`,`username`,`password_hash`,`real_name`,`real_name_masked`,`role`,
  `phone_cipher`,`phone_hash`,`phone_masked`,
  `email_cipher`,`email_hash`,`email_masked`,
  `student_no_cipher`,`student_no_hash`,`student_no_masked`,
  `college_id`,`status`) VALUES
 (1,'admin01','$2a$10$DEMO_HASH_PLACEHOLDER_000000000000000000000000000000','管理员甲','管**','admin',
  NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,1,'active'),
 (2,'staff01','$2a$10$DEMO_HASH_PLACEHOLDER_000000000000000000000000000000','工作人员乙','工**','staff',
  NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,1,'active'),
 (3,'staff02','$2a$10$DEMO_HASH_PLACEHOLDER_000000000000000000000000000000','工作人员丙','工**','staff',
  NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,2,'active'),
 (4,'athlete01','$2a$10$DEMO_HASH_PLACEHOLDER_000000000000000000000000000000','运动员丁','运**','athlete',
  NULL,NULL,'138****8000',NULL,NULL,'li***@example.edu.cn',NULL,NULL,'20****01',1,'active'),
 (5,'athlete02','$2a$10$DEMO_HASH_PLACEHOLDER_000000000000000000000000000000','运动员戊','运**','athlete',
  NULL,NULL,'138****8001',NULL,NULL,'wang***@example.edu.cn',NULL,NULL,'20****02',2,'active'),
 (6,'athlete03','$2a$10$DEMO_HASH_PLACEHOLDER_000000000000000000000000000000','运动员己','运**','athlete',
  NULL,NULL,'138****8002',NULL,NULL,'zhao***@example.edu.cn',NULL,NULL,'20****03',3,'active');

-- 赛事（2 场）
INSERT INTO `events` (`id`,`name`,`start_time`,`end_time`,`location`,`format`,`status`,`college_id`,`created_by`) VALUES
 (1,'2026 示例大学A乒乓球联赛','2026-03-01 09:00:00','2026-03-03 18:00:00','示例大学A体育馆','single_elimination','open',1,2),
 (2,'2026 示例大学B乒乓球邀请赛','2026-04-10 09:00:00','2026-04-12 18:00:00','示例大学B体育馆','round_robin','draft',2,3);

-- 报名（4 条）
INSERT INTO `registrations` (`id`,`registration_no`,`event_id`,`user_id`,`status`,`active_flag`,`idempotency_key`,`created_by`) VALUES
 (1,'R-0001',1,4,'confirmed',1,'seed-reg-1',2),
 (2,'R-0002',1,5,'confirmed',1,'seed-reg-2',2),
 (3,'R-0003',1,6,'pending',1,'seed-reg-3',2),
 (4,'R-0004',2,4,'pending',1,'seed-reg-4',3);

-- 比赛成绩（2 条）
INSERT INTO `match_results` (`id`,`event_id`,`registration_id`,`round`,`opponent_registration_id`,`score_a`,`score_b`,`result`,`active_flag`,`idempotency_key`,`recorded_by`) VALUES
 (1,1,1,'R16',2,3,1,'win',1,'seed-res-1',2),
 (2,1,2,'R16',1,1,3,'lose',1,'seed-res-2',2);

-- 积分排名（2 条）
INSERT INTO `rankings` (`id`,`event_id`,`user_id`,`points`,`rank_no`,`rule_version`) VALUES
 (1,1,4,2,1,'v1'),
 (2,1,5,1,2,'v1');

-- 公告（2 条）
INSERT INTO `announcements` (`id`,`event_id`,`title`,`content`,`status`,`published_at`,`created_by`) VALUES
 (1,1,'2026 示例大学A乒乓球联赛报名通知','请各参赛运动员于 2026-02-20 前完成报名。','published','2026-02-01 10:00:00',1),
 (2,NULL,'系统使用说明','本系统仅用于课程演示，数据均为虚构。','published','2026-01-15 09:00:00',1);

-- 积分规则（1 条）
INSERT INTO `point_rules` (`id`,`version`,`win_points`,`lose_points`,`walkover_points`,`is_active`,`created_by`) VALUES
 (1,'v1',2,1,0,1,1);

-- 审计日志（2 条，脱敏）
INSERT INTO `audit_logs` (`id`,`operator_id`,`operator_masked`,`action`,`target_type`,`target_id`,`detail`,`result`) VALUES
 (1,1,'u***01','create','universities',1,'新增高校 U001','success'),
 (2,2,'u***02','create','registrations',1,'登记报名 R-0001','success');
```

> **密码哈希说明**：种子中 `password_hash` 为占位符，**必须**由后端启动时用 BCrypt 生成 `Demo@2026` 的真实哈希后替换（或执行 `UPDATE users SET password_hash=? WHERE username=?`）；禁止在种子中写明文口令。`[SEC]`

### 8.2 演示账号与重置

| 账号 | 角色 | 口令（虚构） | 说明 |
| --- | --- | --- | --- |
| `admin01` | 系统管理员 | `Demo@2026` | 全量管理 |
| `staff01` | 赛事工作人员 | `Demo@2026` | 赛事/报名/成绩 |
| `athlete01` | 普通用户（运动员） | `Demo@2026` | 查看本人报名/排名 |

**重置脚本**：`mysql -u root -p pingpong_league < V1_0_0__init_schema.sql && mysql -u root -p pingpong_league < V1_0_1__seed_demo.sql`（先备份，禁止无备份 `DROP`）。`[SE-MAINT]`

---

## 9. 交接与追溯 `[TRACE]`

### 9.1 评分点落点

| 评分点 | 落点 | 证据 |
| --- | --- | --- |
| `SE-DLD` | 第 1 节字典/ER-P、第 4 节 NORM、第 5 节 TX | 字段级字典、物理 erDiagram、规范化表 |
| `SE-CODING` | 第 2 节 DDL、第 8 节 seed | 可执行 SQL、种子脚本 |
| `SE-TEST` | 第 7 节 TEST-DB（18 条） | 用例表 + 证据列 |
| `SE-MAINT` | 第 6 节 MIG、备份恢复、RPO/RTO | 迁移脚本、备份 bash、演练记录 |
| `TRACE` | 第 1 节表清单来源、第 9.2 映射 | 表/字段回指 REQ/实体/A04 |
| `STACK` | 第 0 节 MySQL 8.0 基线、第 2 节 DDL | 方言适配、无外部依赖 |

### 9.2 上游 ID → 本阶段 ID 映射

| 上游 ID | 本阶段 ID | 说明 |
| --- | --- | --- |
| A02 REQ-03/16 | `universities`、`uk_universities_code` | 高校维护与唯一 |
| A02 REQ-04 | `users`、`uk_users_username` | 用户管理 |
| A02 REQ-05 | `events`、`chk_events_time` | 赛事状态与时间校验 |
| A02 REQ-06 | `registrations`、`uk_registrations_active` | 报名唯一 |
| A02 REQ-07/08 | `match_results`、`uk_results_active` | 成绩唯一与校验 |
| A02 REQ-09/10/11 | `rankings`、`point_rules`、`uk_rankings_event_user` | 积分规则与排名 |
| A02 REQ-12 | `announcements`、`chk_announcements_status` | 公告状态机 |
| A02 REQ-14 | `audit_logs` | 审计日志 |
| A01 SEC-02~09 | `users` 密文/哈希/掩码列 | 敏感字段处理 |
| A01 MASK-01~10 | `*_masked` 列、`v_*_masked` 视图 | 脱敏展示 |
| A04 D5 7 实体 | 9 表（含 2 辅助表） | 实体→表映射 |
| A04 ASM-A04-01 | 表名以第 2 节为准 | 表名裁决 |

### 9.3 交给下游

| 下游 | 交接内容 | 关键 ID |
| --- | --- | --- |
| **A06 前端开发** | 字段类型/枚举/掩码列、状态机（报名/公告/用户）、表单校验规则 | `users.role`、`registrations.status`、`announcements.status`、`*_masked` |
| **A07 后端开发** | 表结构、索引、事务边界（TX-01~05）、迁移脚本 | 第 2/3/5/6 节 |
| **A08 版本管理** | 数据库版本号 `V1.0.0/V1.0.1/V1.1.0`、迁移与回滚顺序 | 第 6 节 |
| **A09 日志规范** | 慢查询日志、审计字段（`audit_logs`）、脱敏规则 | `audit_logs`、A01 RULE-03/05 |
| **A10 安全质量** | 数据分级、敏感列、最小权限、备份恢复 | 第 1.2 节敏感列、第 6 节 |
| **A11 文档对齐** | 数据字典、ER 图、迁移与备份说明 | 第 1/6 节 |
| **A12 变更感知** | 表结构/迁移基线 | 第 2/6 节 |

### 9.4 假设与待确认

| 假设 ID | 内容 | 确认人 | 影响 |
| --- | --- | --- | --- |
| ASM-A05-01 | 状态枚举：报名 `pending/confirmed/cancelled`、公告 `draft/published/archived`、用户 `active/banned` | STK-01 | 影响 CHECK 约束 |
| ASM-A05-02 | 辅助表 `audit_logs`、`point_rules` 为 `[假设]` 新增 | STK-01 | 影响表数量 |
| ASM-A05-03 | 积分规则默认值（胜 2/负 1/弃权 0）承接 A02 ASM-06 | STK-01/STK-04 | 影响 `point_rules` 默认值 |
| ASM-A05-04 | 慢查询阈值 200ms | STK-04 | 影响 IDX 验收 |
| ASM-A05-05 | RPO ≤24h / RTO ≤30min | STK-01 | 影响备份策略 |
| ASM-A05-06 | 手机/邮箱/学号默认不采集，字段可空 | STK-01 | 影响 `users` 可空列 |
| ASM-A05-07 | 赛制枚举 `single_elimination/round_robin` 承接 A02 ASM-09 | STK-02 | 影响 `events.format` |

| 编号 | 待确认项 | 确认人 | 状态 |
| --- | --- | --- | --- |
| Q-A05-01 | 状态枚举是否与 A02 状态机完全一致 | STK-01 | `[假设]` 待确认 |
| Q-A05-02 | `point_rules` 是否纳入本期范围 | STK-01 | `[假设]` 待确认 |
| Q-A05-03 | 报名唯一约束是否用 `active_flag` 方案 | STK-01 | `[假设]` 待确认 |
| Q-A05-04 | 备份加密方式（本机演示是否需加密） | STK-06 | `[假设]` 待确认 |

---

## 交接摘要

**关键结论**
1. **9 表落地**：8 张第 2 节表 + `point_rules` 辅助表，全部 MySQL 8.0 InnoDB/utf8mb4，PK/FK/UNIQUE/CHECK/索引/注释齐全，DDL 可重复执行。`[SE-CODING][STACK]`
2. **业务唯一与幂等**：`uk_registrations_active`（同用户同赛事仅 1 次有效报名）、`uk_results_active`（同报名同轮次仅 1 条有效成绩）、`idempotency_key` 唯一索引兜底重复提交。`[SE-DLD]`
3. **敏感字段三列法**：`*_cipher`（密文）+ `*_hash`（HMAC 检索）+ `*_masked`（掩码展示），口令 BCrypt 哈希，导出走 `v_*_masked` 视图，禁止 L3 明文入库/日志/导出。`[SEC]`
4. **事务与迁移可回滚**：TX-01~05 给隔离/锁/幂等/补偿；MIG 版本化 + 迁移前 `mysqldump --single-transaction --routines` 备份 + 临时库校验 + RPO/RTO。`[SE-MAINT]`
5. **测试覆盖 18 条**：幂等/并发/外键/CHECK/边界/迁移回滚/慢查询/脱敏/备份，均带证据命令。`[SE-TEST]`

**交给下游的 ID/产物清单**
- 给 **A06 前端**：字段类型/枚举/掩码列、状态机、表单校验（第 1.2 节、第 9.3 节）。
- 给 **A07 后端**：表结构、索引、事务边界 TX-01~05、迁移脚本（第 2/3/5/6 节）。
- 给 **A08 版本管理**：数据库版本 `V1.0.0/V1.0.1/V1.1.0`、迁移与回滚顺序（第 6 节）。
- 给 **A09 日志规范**：`audit_logs` 字段、慢查询日志、脱敏规则（第 1.2.8 节、A01 RULE-03/05）。
- 给 **A10 安全质量**：敏感列分级、最小权限、备份恢复（第 1.2 节、第 6 节）。
- 给 **A11 文档对齐**：数据字典、ER 图、迁移与备份说明（第 1/6 节）。
- 给 **A12 变更感知**：表结构/迁移基线（第 2/6 节）。

**待确认假设**：ASM-A05-01~07（状态枚举、辅助表、积分默认值、慢查询阈值、RPO/RTO、敏感字段可空、赛制枚举），确认人见第 9.4 节；Q-A05-01~04 见第 9.4 节。