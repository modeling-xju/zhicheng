# A04 图纸生成基线 · 基于 Spring Boot + Vue 的高校乒乓球赛事管理系统

> 指纹 `ZC-2608 / A04 / 67ba2360` ｜ 标准档 ｜ 上游：A02 需求立项基线（`ZC-2608 / A02 / 4079ea40`）、A03 挣值分析与项目管理计划（`ZC-2608 / A03 / 473e38c6`）、A01 脱敏预检基线（`ZC-2608 / A01 / a0ea8254`）
> 唯一事实来源：第 2 节项目上下文 + A01/A02/A03 产物；缺失信息标 `[假设]` 并列入第 9 节待确认。
> 标注约定：`[SE-REQ]` 需求分析、`[SE-HLD]` 概要设计、`[SE-DLD]` 详细设计、`[DIAGRAM]` 图纸可执行、`[TRACE]` 全链路追溯、`[STACK]` 技术栈适配、`[SEC]` 安全合规。

---

## 1. 口径：5 图 key / 文件名 / 首行 / 图号

**总口径**：Mermaid 为**权威版**（本文件第 2–6 节源码即权威）；平台 5 份 `.drawio` 为**可编辑副本**（第 8 节清单），校正只动布局/命名/遗漏，冲突一律以 Mermaid 为准。`[DIAGRAM][TRACE]`

| 图 key | 图号 | 图名 | 文件名 | Mermaid 首行 | 权威/副本 | 上游依据 |
| --- | --- | --- | --- | --- | --- | --- |
| `UC-D` | D1 | 用例图 | `01-用例图.drawio` | `flowchart LR` | Mermaid 权威 / drawio 副本 | A02 STK-01~03、REQ-01~22、UC-01~16 |
| `MOD-D` | D2 | 功能模块图 | `02-功能模块图.drawio` | `flowchart TB` | Mermaid 权威 / drawio 副本 | A02 第 3 节模块、A03 WP-02~07 |
| `ARC-D` | D3 | 系统架构图 | `03-系统架构图.drawio` | `flowchart TB` | Mermaid 权威 / drawio 副本 | 第 2 节技术栈、A01 第 3 节技术栈落点 |
| `SEQ-D` | D4 | 顺序图（高校信息管理） | `04-顺序图.drawio` | `sequenceDiagram` | Mermaid 权威 / drawio 副本 | A02 REQ-03/16、UC-03、A01 RULE-02/03/05 |
| `ER-D` | D5 | 概念 ER 图 | `05-概念ER图.drawio` | `erDiagram` | Mermaid 权威 / drawio 副本 | A02 7 实体、A01 SEC-01~17 |

**角色命名口径**：角色名严格取自第 2 节，保留括号——`系统管理员`、`赛事工作人员`、`普通用户（运动员）`。A02 的 `STK-04 评阅教师（只读）` 为**验收/评阅角色**，按本环节约束**不连写业务用例**，仅在第 7 节 LEGEND 中登记为验收方，不进入 D1 用例图节点。`[SE-REQ][TRACE]`

---

## 2. `UC-D` 用例图（D1）`[SE-REQ][DIAGRAM]`

### 2.1 Mermaid 源码（权威版）

```mermaid
flowchart LR
    %% ===== D1 用例图 · 高校乒乓球赛事管理系统 =====
    %% 角色：系统管理员 / 赛事工作人员 / 普通用户（运动员）
    %% 治理角色只连后台/审批/导出/审计/门禁/报告类用例；业务使用者连各自业务用例

    subgraph SYS["高校乒乓球赛事管理系统（系统边界）"]
        direction TB

        subgraph G_AUTH["登录与权限控制"]
            UC01["UC-01 登录与身份鉴别"]
            UC02["UC-02 角色权限控制"]
            UC14["UC-14 审计日志查询"]
            UC16["UC-16 数据备份与恢复演练"]
            UC17["UC-17 会话退出与令牌失效"]
        end

        subgraph G_BASE["高校信息管理"]
            UC03["UC-03 高校信息维护"]
        end

        subgraph G_EVENT["参赛人员与赛事管理"]
            UC04["UC-04 参赛人员（用户）管理"]
            UC05["UC-05 赛事管理"]
            UC06["UC-06 报名管理"]
        end

        subgraph G_SCORE["比赛成绩管理"]
            UC07["UC-07 比赛成绩录入"]
            UC08["UC-08 比赛成绩查询与修改"]
        end

        subgraph G_RANK["积分与排名管理"]
            UC09["UC-09 积分规则配置"]
            UC10["UC-10 积分计算与排名生成"]
            UC11["UC-11 排名榜展示"]
        end

        subgraph G_NOTICE["赛事公告与数据统计"]
            UC12["UC-12 公告发布与查看"]
            UC13["UC-13 数据统计"]
            UC15["UC-15 脱敏数据导出"]
        end
    end

    %% ===== 角色节点 =====
    ROLE_ADMIN["系统管理员"]
    ROLE_STAFF["赛事工作人员"]
    ROLE_ATHLETE["普通用户（运动员）"]

    %% ===== 系统管理员：治理/维护/审批/导出/审计/门禁/报告 =====
    ROLE_ADMIN --> UC01
    ROLE_ADMIN --> UC02
    ROLE_ADMIN --> UC03
    ROLE_ADMIN --> UC04
    ROLE_ADMIN --> UC09
    ROLE_ADMIN --> UC10
    ROLE_ADMIN --> UC12
    ROLE_ADMIN --> UC13
    ROLE_ADMIN --> UC14
    ROLE_ADMIN --> UC15
    ROLE_ADMIN --> UC16
    ROLE_ADMIN --> UC17

    %% ===== 赛事工作人员：本赛事范围业务操作 =====
    ROLE_STAFF --> UC01
    ROLE_STAFF --> UC02
    ROLE_STAFF --> UC05
    ROLE_STAFF --> UC06
    ROLE_STAFF --> UC07
    ROLE_STAFF --> UC08
    ROLE_STAFF --> UC10
    ROLE_STAFF --> UC11
    ROLE_STAFF --> UC13
    ROLE_STAFF --> UC17

    %% ===== 普通用户（运动员）：业务使用者 =====
    ROLE_ATHLETE --> UC01
    ROLE_ATHLETE --> UC06
    ROLE_ATHLETE --> UC11
    ROLE_ATHLETE --> UC12
    ROLE_ATHLETE --> UC17

    %% ===== include / extend（仅真实复用） =====
    UC03 -.->|"include 鉴权"| UC02
    UC04 -.->|"include 鉴权"| UC02
    UC05 -.->|"include 鉴权"| UC02
    UC06 -.->|"include 鉴权"| UC02
    UC07 -.->|"include 鉴权"| UC02
    UC08 -.->|"include 鉴权"| UC02
    UC09 -.->|"include 鉴权"| UC02
    UC10 -.->|"include 鉴权"| UC02
    UC12 -.->|"include 鉴权"| UC02
    UC13 -.->|"include 鉴权"| UC02
    UC14 -.->|"include 鉴权"| UC02
    UC15 -.->|"include 鉴权"| UC02
    UC16 -.->|"include 鉴权"| UC02
    UC15 -.->|"include 审计留痕"| UC14
    UC08 -.->|"include 审计留痕"| UC14
    UC04 -.->|"include 审计留痕"| UC14
    UC17 -.->|"extend 会话过期"| UC01

    %% ===== 样式 =====
    classDef actor fill:#E8F1FB,stroke:#2F6FB0,stroke-width:2px,color:#123;
    classDef usecase fill:#FFFFFF,stroke:#4A4A4A,stroke-width:1px,color:#222;
    classDef boundary fill:#F7F9FC,stroke:#9AA7B4,stroke-width:1px,stroke-dasharray:4 3,color:#333;
    classDef group fill:#FBFCFE,stroke:#C3CCD6,stroke-width:1px,color:#333;

    class ROLE_ADMIN,ROLE_STAFF,ROLE_ATHLETE actor;
    class UC01,UC02,UC03,UC04,UC05,UC06,UC07,UC08,UC09,UC10,UC11,UC12,UC13,UC14,UC15,UC16,UC17 usecase;
    class SYS boundary;
    class G_AUTH,G_BASE,G_EVENT,G_SCORE,G_RANK,G_NOTICE group;
```

### 2.2 REQ / UC 对照表 `[TRACE]`

| UC-ID | 用例 | 连接角色 | 关联 REQ | 覆盖范围模块 | 备注 |
| --- | --- | --- | --- | --- | --- |
| UC-01 | 登录与身份鉴别 | 系统管理员、赛事工作人员、普通用户（运动员） | REQ-01/17/22 | 登录与权限控制 | 全部角色必经 |
| UC-02 | 角色权限控制 | 系统管理员、赛事工作人员、普通用户（运动员） | REQ-02/20 | 登录与权限控制 | 被 13 个用例 include |
| UC-03 | 高校信息维护 | 系统管理员 | REQ-03/16 | 高校信息管理 | 治理角色维护 |
| UC-04 | 参赛人员（用户）管理 | 系统管理员 | REQ-04 | 参赛人员与赛事管理 | 掩码展示、角色变更审计 |
| UC-05 | 赛事管理 | 赛事工作人员 | REQ-05/16 | 参赛人员与赛事管理 | 状态流转 |
| UC-06 | 报名管理 | 赛事工作人员、普通用户（运动员） | REQ-06/02 | 参赛人员与赛事管理 | 运动员仅见本人报名 |
| UC-07 | 比赛成绩录入 | 赛事工作人员 | REQ-07/16/20 | 比赛成绩管理 | 比分校验、幂等 |
| UC-08 | 比赛成绩查询与修改 | 赛事工作人员 | REQ-08/14 | 比赛成绩管理 | 修改留痕 |
| UC-09 | 积分规则配置 | 系统管理员 | REQ-09 | 积分与排名管理 | 规则版本化 |
| UC-10 | 积分计算与排名生成 | 系统管理员、赛事工作人员 | REQ-10 | 积分与排名管理 | 失败回滚 |
| UC-11 | 排名榜展示 | 赛事工作人员、普通用户（运动员） | REQ-11/18 | 积分与排名管理 | 公开榜单 |
| UC-12 | 公告发布与查看 | 系统管理员、普通用户（运动员） | REQ-12/18 | 赛事公告与数据统计 | 仅管理员可写 |
| UC-13 | 数据统计 | 系统管理员、赛事工作人员 | REQ-13/19 | 赛事公告与数据统计 | 仅聚合值 |
| UC-14 | 审计日志查询 | 系统管理员 | REQ-14 | 登录与权限控制 | 日志脱敏 |
| UC-15 | 脱敏数据导出 | 系统管理员 | REQ-15/14 | 赛事公告与数据统计 | 审批+审计 |
| UC-16 | 数据备份与恢复演练 | 系统管理员 | REQ-21 | 登录与权限控制 | 门禁类用例 |
| UC-17 | 会话退出与令牌失效 | 系统管理员、赛事工作人员、普通用户（运动员） | REQ-17 | 登录与权限控制 | 全部角色 |

**覆盖核对**：范围 5 模块（高校信息管理、参赛人员与赛事管理、比赛成绩管理、积分与排名管理、赛事公告与数据统计）+「登录 / 鉴权」全部落为用例；17 个用例均至少被 1 个角色连接；3 个角色全部出现；无评阅/验收角色节点。`[SE-REQ][TRACE]`

**与 A02 用例表差异说明**：A02 第 5 节列 UC-01~16，本图将「会话退出与令牌失效」独立为 UC-17（原并入 UC-01 异常流），并将「数据备份与恢复演练」保留为 UC-16；其余 UC 编号与 A02 一致。差异已列入第 9 节待确认（Q-A04-01）。`[TRACE]`

---

## 3. `MOD-D` 功能模块图（D2）`[SE-HLD][DIAGRAM]`

### 3.1 Mermaid 源码（权威版）

```mermaid
flowchart TB
    %% ===== D2 功能模块图 · 高校乒乓球赛事管理系统 =====
    ROOT["高校乒乓球赛事管理系统"]

    ROOT --> M1["M1 基础信息"]
    ROOT --> M2["M2 赛事与报名"]
    ROOT --> M3["M3 成绩与排名"]
    ROOT --> M4["M4 公告与统计"]
    ROOT --> M5["M5 登录与权限"]

    %% M1 基础信息（≤5）
    M1 --> M1_1["高校信息维护"]
    M1 --> M1_2["高校代码唯一校验"]
    M1 --> M1_3["高校被引用删除保护"]
    M1 --> M1_4["高校维度统计筛选"]

    %% M2 赛事与报名（≤5）
    M2 --> M2_1["参赛人员（用户）管理"]
    M2 --> M2_2["用户角色分配与停用"]
    M2 --> M2_3["赛事创建与状态流转"]
    M2 --> M2_4["报名登记与审核"]
    M2 --> M2_5["本人报名查看"]

    %% M3 成绩与排名（≤5）
    M3 --> M3_1["比赛成绩录入"]
    M3 --> M3_2["成绩查询与修改留痕"]
    M3 --> M3_3["积分规则配置与版本化"]
    M3 --> M3_4["积分计算与排名生成"]
    M3 --> M3_5["排名榜展示"]

    %% M4 公告与统计（≤5）
    M4 --> M4_1["公告发布与下架"]
    M4 --> M4_2["公告查看"]
    M4 --> M4_3["聚合数据统计"]
    M4 --> M4_4["脱敏数据导出"]
    M4 --> M4_5["统计筛选"]

    %% M5 登录与权限（≤5）
    M5 --> M5_1["登录与身份鉴别"]
    M5 --> M5_2["角色与数据范围鉴权"]
    M5 --> M5_3["审计日志"]
    M5 --> M5_4["会话退出与令牌失效"]
    M5 --> M5_5["数据备份与恢复演练"]

    classDef root fill:#E8F1FB,stroke:#2F6FB0,stroke-width:2px,color:#123;
    classDef module fill:#F2F7FD,stroke:#2F6FB0,stroke-width:1.5px,color:#123;
    classDef func fill:#FFFFFF,stroke:#7A8794,stroke-width:1px,color:#222;

    class ROOT root;
    class M1,M2,M3,M4,M5 module;
    class M1_1,M1_2,M1_3,M1_4,M2_1,M2_2,M2_3,M2_4,M2_5,M3_1,M3_2,M3_3,M3_4,M3_5,M4_1,M4_2,M4_3,M4_4,M4_5,M5_1,M5_2,M5_3,M5_4,M5_5 func;
```

### 3.2 归组表与 ≤5 校验 `[SE-HLD][TRACE]`

| 模块 ID | 模块名 | 功能数 | 功能清单 | ≤5 校验 | 对应 A02 范围模块 | 对应 A03 WBS |
| --- | --- | --- | --- | --- | --- | --- |
| M1 | 基础信息 | 4 | 高校信息维护、高校代码唯一校验、高校被引用删除保护、高校维度统计筛选 | ✅ 4 ≤ 5 | 高校信息管理 | WP-02 |
| M2 | 赛事与报名 | 5 | 参赛人员（用户）管理、用户角色分配与停用、赛事创建与状态流转、报名登记与审核、本人报名查看 | ✅ 5 ≤ 5 | 参赛人员与赛事管理 | WP-03 |
| M3 | 成绩与排名 | 5 | 比赛成绩录入、成绩查询与修改留痕、积分规则配置与版本化、积分计算与排名生成、排名榜展示 | ✅ 5 ≤ 5 | 比赛成绩管理 + 积分与排名管理 | WP-04、WP-05 |
| M4 | 公告与统计 | 5 | 公告发布与下架、公告查看、聚合数据统计、脱敏数据导出、统计筛选 | ✅ 5 ≤ 5 | 赛事公告与数据统计 | WP-06 |
| M5 | 登录与权限 | 5 | 登录与身份鉴别、角色与数据范围鉴权、审计日志、会话退出与令牌失效、数据备份与恢复演练 | ✅ 5 ≤ 5 | 登录与权限控制 | WP-07、WP-08 |

**归组说明**：按本环节约束「基础信息（高校信息管理）；赛事与报名（参赛人员与赛事管理、比赛成绩管理、赛事公告与数据统计）；成绩与排名（积分与排名管理）」的语义归组，将「比赛成绩管理」并入 M3「成绩与排名」（成绩是积分计算的前置输入，同属一条业务链），将「赛事公告与数据统计」独立为 M4 以保持每组 ≤5；「登录与权限」独立为 M5。归组差异已列入第 9 节待确认（Q-A04-02）。`[SE-HLD][TRACE]`

---

## 4. `ARC-D` 系统架构图（D3）`[SE-HLD][STACK][DIAGRAM]`

### 4.1 Mermaid 源码（权威版）

```mermaid
flowchart TB
    %% ===== D3 系统架构图 · 四层 =====
    %% 仅使用第 2 节声明栈：Vue 3 + Vite + Pinia + Vue Router / Java 17 + Spring Boot 3 + MyBatis-Plus 或 Spring Data JPA + Maven / MySQL 8.0 / 本机单机进程

    subgraph L1["表现层 · Vue 3（Vite + Pinia + Vue Router）"]
        direction LR
        P1["页面视图<br/>登录 / 高校 / 赛事 / 报名 / 成绩 / 排名 / 公告 / 统计"]
        P2["路由守卫与菜单裁剪<br/>按角色渲染入口"]
        P3["状态管理 Pinia<br/>仅存非敏感会话状态"]
        P4["掩码渲染<br/>姓名 王** / 账号 u***01 / 手机 138****8000"]
    end

    subgraph L2["接入与安全 · 鉴权 / 校验 / 脱敏 / 审计"]
        direction LR
        S1["身份鉴别<br/>账号+口令 BCrypt 校验"]
        S2["会话令牌校验<br/>短时效 / 退出失效"]
        S3["角色与数据范围鉴权<br/>管理员 / 工作人员 / 运动员"]
        S4["入参校验<br/>非空 / 唯一 / 状态流转"]
        S5["脱敏过滤器<br/>日志与响应屏蔽 L3"]
        S6["审计记录<br/>登录 / 成绩 / 权限 / 导出"]
    end

    subgraph L3["应用层 · Java 17 · Spring Boot 3（MyBatis-Plus / Spring Data JPA + Maven）"]
        direction LR
        A1["高校信息管理"]
        A2["参赛人员与赛事管理"]
        A3["比赛成绩管理"]
        A4["积分与排名管理"]
        A5["赛事公告与数据统计"]
        A6["登录与权限控制"]
    end

    subgraph L4["数据与基础设施 · MySQL 8.0（InnoDB / utf8mb4 / 事务与索引）"]
        direction LR
        D1["业务数据表<br/>高校 / 用户 / 赛事 / 报名 / 比赛成绩 / 积分排名 / 公告"]
        D2["审计日志表<br/>脱敏记录"]
        D3["本地单机进程<br/>仅监听 127.0.0.1"]
        D4["日志与备份<br/>备份脚本 / 恢复演练"]
    end

    %% 层间调用
    L1 -->|"HTTP 请求（仅本机）"| L2
    L2 -->|"鉴权通过后转发"| L3
    L3 -->|"事务读写"| L4
    L3 -.->|"审计写入"| S6
    S6 -.->|"脱敏落库"| D2
    L4 -.->|"备份/恢复"| D4

    classDef layer fill:#F7F9FC,stroke:#2F6FB0,stroke-width:1.5px,color:#123;
    classDef comp fill:#FFFFFF,stroke:#7A8794,stroke-width:1px,color:#222;
    classDef data fill:#F2F7FD,stroke:#4A7FB5,stroke-width:1px,color:#123;

    class L1,L2,L3,L4 layer;
    class P1,P2,P3,P4,S1,S2,S3,S4,S5,S6,A1,A2,A3,A4,A5,A6 comp;
    class D1,D2,D3,D4 data;
```

### 4.2 四层职责与栈检查 `[SE-HLD][STACK]`

| 层 | 组件 | 职责 | 声明栈来源 | 栈检查 |
| --- | --- | --- | --- | --- |
| 表现层 | Vue 3 + Vite + Pinia + Vue Router | 页面渲染、路由守卫、菜单裁剪、掩码展示 | 第 2 节技术栈 | ✅ 仅声明栈 |
| 接入与安全 | 鉴权 / 校验 / 脱敏 / 审计 | 身份鉴别、令牌校验、角色+数据范围鉴权、入参校验、日志脱敏、审计留痕 | 第 2 节合规要求 + A01 RULE-01~10 | ✅ 无新增组件 |
| 应用层 | Java 17 + Spring Boot 3 + MyBatis-Plus / Spring Data JPA + Maven | 5 业务模块 + 登录权限模块 | 第 2 节技术栈 | ✅ 仅声明栈 |
| 数据与基础设施 | MySQL 8.0（InnoDB、utf8mb4、事务与索引）；本地单机进程；日志/备份 | 业务数据、审计日志、本机监听 127.0.0.1、备份恢复 | 第 2 节技术栈 + 部署 | ✅ 无 Nginx/容器/云服务 |

**未出现组件核对**：图中无 Redis、消息队列、微服务、K8s、Nginx、云托管、外部短信/邮件服务；部署形态为「本地单机进程，仅监听 127.0.0.1」。`[STACK]`

**审计/备份/脱敏落点**：审计记录（S6）→ 审计日志表（D2）；脱敏过滤器（S5）覆盖日志与响应；备份/恢复（D4）对应 REQ-21 与 A01 RULE-04。`[SEC][TRACE]`

---

## 5. `SEQ-D` 顺序图（D4）`[SE-DLD][DIAGRAM]`

### 5.1 Mermaid 源码（权威版）

```mermaid
sequenceDiagram
    autonumber
    %% ===== D4 顺序图 · 场景：高校信息管理（新增高校） =====
    participant ADM as 系统管理员
    participant FE as 前端（Vue 3）
    participant BE as 后端（Java · Spring Boot 3）
    participant SVC as 业务服务（高校信息管理）
    participant DB as MySQL 8.0
    participant LOG as 日志/审计

    ADM->>FE: 打开高校信息管理页，填写高校名称/代码/地区
    FE->>FE: 前端表单校验（非空、格式）
    FE->>BE: POST /api/colleges（携带会话令牌）
    BE->>BE: 校验会话令牌（短时效）
    BE->>BE: 角色与数据范围鉴权（仅系统管理员可写）
    BE->>SVC: 调用高校信息维护服务
    SVC->>SVC: 入参校验（名称/代码/地区非空）
    SVC->>DB: 查询高校代码是否已存在
    DB-->>SVC: 返回查询结果

    alt 校验通过且代码唯一
        SVC->>DB: 开启事务，插入高校记录
        DB-->>SVC: 返回主键
        SVC->>LOG: 写入审计日志（操作人 u***01、动作=新增高校、对象=高校代码）
        LOG-->>SVC: 审计写入成功
        SVC-->>BE: 返回成功结果
        BE-->>FE: 200 成功（返回高校业务编号）
        FE-->>ADM: 提示“新增成功”，刷新列表
    else 代码重复
        SVC-->>BE: 返回业务异常（高校代码已存在）
        BE->>LOG: 写入审计日志（动作=新增高校失败、原因=代码重复）
        BE-->>FE: 400 业务错误（统一错误码）
        FE-->>ADM: 提示“高校代码已存在，请修改”
    else 无权限或令牌失效
        BE->>LOG: 写入审计日志（动作=越权访问、对象=高校信息管理）
        BE-->>FE: 401/403 统一错误响应
        FE-->>ADM: 提示“无权限或登录已失效”，跳转登录页
    else 数据库异常
        SVC->>DB: 事务回滚
        DB-->>SVC: 回滚完成
        SVC-->>BE: 抛出系统异常（不回显敏感栈）
        BE->>LOG: 写入审计日志（动作=新增高校异常、原因=系统异常）
        BE-->>FE: 500 统一错误响应
        FE-->>ADM: 提示“系统繁忙，请稍后重试”
    end

    Note over FE,BE: 脱敏要求：响应与日志中姓名掩码 王**、账号掩码 u***01；<br/>禁止出现口令、令牌明文与真实联系方式
    Note over DB,LOG: 审计日志仅记录操作人掩码、动作、时间、对象；<br/>不含 L3 明文（A01 RULE-03/05）
```

### 5.2 接口对照表 `[SE-DLD][TRACE]`

| 步骤 | 交互 | 接口/方法 | 关联 REQ | 关联 UC | 安全落点 |
| --- | --- | --- | --- | --- | --- |
| 1–2 | 管理员填写表单 | 页面表单 | REQ-03 | UC-03 | 前端校验 |
| 3 | 前端提交 | `POST /api/colleges` | REQ-03 | UC-03 | 令牌校验 |
| 4–5 | 后端鉴权 | 会话令牌校验 + 角色鉴权 | REQ-01/02 | UC-01/02 | A01 RULE-01/02 |
| 6–8 | 业务校验 | 高校信息维护服务入参校验 | REQ-03/16 | UC-03 | 非空/唯一 |
| 9–10 | 代码唯一查询 | `SELECT` 高校代码 | REQ-03/16 | UC-03 | 唯一约束 |
| 11–15 | 成功分支 | 事务插入 + 审计 | REQ-03/14 | UC-03/14 | 事务、审计 |
| 16–18 | 代码重复分支 | 业务异常 + 审计 | REQ-03/20 | UC-03 | 统一错误码 |
| 19–21 | 无权限分支 | 401/403 + 审计 | REQ-02/20 | UC-02 | 越权拦截 |
| 22–25 | 数据库异常分支 | 事务回滚 + 统一错误 | REQ-20 | UC-03 | 异常不回显敏感栈 |
| Note | 脱敏要求 | 响应/日志掩码 | A01 MASK-01/07 | — | A01 RULE-05 |

**场景说明**：本图选取「高校信息管理」新增流程，覆盖鉴权、校验、成功/异常分支、事务回滚与脱敏 Note；`autonumber` 已启用。`[SE-DLD]`

---

## 6. `ER-D` 概念 ER 图（D5）`[SE-DLD][DIAGRAM]`

### 6.1 Mermaid 源码（权威版）

```mermaid
erDiagram
    %% ===== D5 概念 ER 图 · 7 实体 =====
    %% 属性英文 snake_case，PK/FK/UK 标注；未声明唯一约束不臆造

    "高校" {
        bigint id PK "主键"
        varchar name "高校名称"
        varchar code UK "高校代码（唯一）"
        varchar region "所在地区"
        varchar status "状态"
        datetime created_at "创建时间"
    }

    "用户" {
        bigint id PK "主键"
        varchar username UK "登录账号（唯一）"
        varchar password_hash "口令哈希（BCrypt）"
        varchar real_name "姓名（掩码展示）"
        varchar role "角色：管理员/工作人员/运动员"
        varchar phone "手机号（掩码，可选）"
        varchar email "邮箱（掩码，可选）"
        varchar student_no "学号（虚构，可选）"
        bigint college_id FK "所属高校"
        varchar status "状态"
        datetime created_at "创建时间"
    }

    "赛事" {
        bigint id PK "主键"
        varchar name "赛事名称"
        datetime start_time "开始时间"
        datetime end_time "结束时间"
        varchar location "地点"
        varchar format "赛制"
        varchar status "状态：草稿/报名中/进行中/已结束"
        bigint college_id FK "主办高校"
        datetime created_at "创建时间"
    }

    "报名" {
        bigint id PK "主键"
        bigint event_id FK "赛事"
        bigint user_id FK "用户"
        varchar status "状态：待审核/已通过/已取消"
        datetime created_at "创建时间"
    }

    "比赛成绩" {
        bigint id PK "主键"
        bigint registration_id FK "报名（对阵方）"
        bigint event_id FK "赛事"
        varchar round "轮次"
        int score_a "比分A"
        int score_b "比分B"
        varchar result "胜负"
        datetime created_at "创建时间"
    }

    "积分排名" {
        bigint id PK "主键"
        bigint event_id FK "赛事"
        bigint user_id FK "用户"
        int points "积分"
        int rank_no "排名"
        varchar rule_version "规则版本"
        datetime created_at "创建时间"
    }

    "公告" {
        bigint id PK "主键"
        bigint event_id FK "赛事"
        varchar title "标题"
        text content "正文"
        varchar status "状态：已发布/已下架"
        datetime published_at "发布时间"
        datetime created_at "创建时间"
    }

    %% ===== 关系与基数 =====
    "高校" ||--o{ "赛事" : "主办 1—N"
    "高校" ||--o{ "用户" : "所属 1—N"
    "赛事" ||--o{ "报名" : "包含 1—N"
    "用户" ||--o{ "报名" : "提交 1—N"
    "报名" ||--o| "比赛成绩" : "对应 1—0..1"
    "赛事" ||--o{ "比赛成绩" : "包含 1—N"
    "赛事" ||--o{ "积分排名" : "产生 1—N"
    "用户" ||--o{ "积分排名" : "获得 1—N"
    "赛事" ||--o{ "公告" : "发布 1—N"
```

### 6.2 实体与 A05 对照表 `[SE-DLD][TRACE]`

| 实体 | 主键 | 外键 | 唯一约束 | 基数关系 | 对应 A01 SEC | 对应 A02 REQ | 备注 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 高校 | id | — | code | 1—N 赛事；1—N 用户 | SEC-01 | REQ-03/16 | 被赛事引用禁删 |
| 用户 | id | college_id | username | 1—N 报名；1—N 积分排名 | SEC-02~09 | REQ-04 | 姓名/账号掩码 |
| 赛事 | id | college_id | — | 1—N 报名；1—N 比赛成绩；1—N 积分排名；1—N 公告 | SEC-10 | REQ-05 | 状态流转 |
| 报名 | id | event_id、user_id | — | 1—0..1 比赛成绩 | SEC-11 | REQ-06 | 同用户同赛事不可重复（业务约束） |
| 比赛成绩 | id | registration_id、event_id | — | 属于报名与赛事 | SEC-12 | REQ-07/08 | 比分非负整数 |
| 积分排名 | id | event_id、user_id | — | 属于赛事与用户 | SEC-13 | REQ-09/10/11 | 规则版本化 |
| 公告 | id | event_id | — | 属于赛事 | SEC-14 | REQ-12 | 仅管理员可写 |

**基数核对**：高校 1—N 赛事 ✅；赛事 1—N 报名 ✅；用户 1—N 报名 ✅；报名 1—0..1 比赛成绩 ✅；赛事 1—N 积分排名 ✅；赛事 1—N 公告 ✅；补充语义关系：高校 1—N 用户、赛事 1—N 比赛成绩、用户 1—N 积分排名。**未匹配实体兜底**：7 个实体全部来自第 2 节业务实体清单，无兜底实体；未臆造未声明的唯一约束（仅 `高校.code`、`用户.username` 标 UK，来源 A02 REQ-03/REQ-04 的「代码唯一」「账号重复拒绝」）。`[SE-DLD][TRACE]`

**多对多拆解说明**：用户与赛事之间通过 `报名` 关联实体拆解（用户 1—N 报名、赛事 1—N 报名），未直接画多对多；积分排名为「赛事 × 用户」的结果实体，同样以关联实体形式存在。`[SE-DLD]`

---

## 7. `LEGEND` 图例与 ID 对照 `[TRACE][DIAGRAM]`

### 7.1 图例

| 符号/样式 | 含义 | 出现图 |
| --- | --- | --- |
| 蓝色圆角矩形（`actor`） | 角色/参与者 | D1 |
| 白色矩形（`usecase`） | 用例 | D1 |
| 虚线框（`boundary`） | 系统边界 | D1 |
| 浅灰分组框（`group`） | 功能分组 | D1 |
| 深蓝矩形（`root`） | 系统根节点 | D2 |
| 浅蓝矩形（`module`） | 功能模块 | D2 |
| 白色矩形（`func`） | 功能点 | D2 |
| 分层框（`layer`） | 架构层 | D3 |
| 组件框（`comp`） | 层内组件 | D3 |
| 数据框（`data`） | 数据与基础设施 | D3 |
| 实线箭头 `-->` | 调用/关联 | D1/D2/D3 |
| 虚线箭头 `-.->` | include/extend/审计写入 | D1/D3 |
| `||--o{` | 一对多 | D5 |
| `||--o|` | 一对零或一 | D5 |
| `alt/else/end` | 条件分支 | D4 |
| `Note over` | 脱敏说明 | D4 |

### 7.2 ID 对照表（图 ↔ REQ / UC / 实体 / 表 / 接口）

| 图 | 图内 ID | REQ | UC | 实体 | 建议表名（交 A05） | 建议接口（交 A07） |
| --- | --- | --- | --- | --- | --- | --- |
| D1 | UC-01 | REQ-01/17/22 | UC-01 | 用户 | `sys_user` | `POST /api/auth/login` |
| D1 | UC-02 | REQ-02/20 | UC-02 | 用户 | `sys_user` | 鉴权拦截器（全局） |
| D1 | UC-03 | REQ-03/16 | UC-03 | 高校 | `college` | `GET/POST/PUT/DELETE /api/colleges` |
| D1 | UC-04 | REQ-04 | UC-04 | 用户 | `sys_user` | `GET/POST/PUT /api/users` |
| D1 | UC-05 | REQ-05/16 | UC-05 | 赛事 | `event` | `GET/POST/PUT /api/events` |
| D1 | UC-06 | REQ-06/02 | UC-06 | 报名 | `registration` | `GET/POST/PUT /api/registrations` |
| D1 | UC-07 | REQ-07/16/20 | UC-07 | 比赛成绩 | `match_result` | `POST /api/results` |
| D1 | UC-08 | REQ-08/14 | UC-08 | 比赛成绩 | `match_result` | `GET/PUT /api/results` |
| D1 | UC-09 | REQ-09 | UC-09 | 积分排名 | `point_rule` | `GET/POST /api/point-rules` |
| D1 | UC-10 | REQ-10 | UC-10 | 积分排名 | `ranking` | `POST /api/rankings/calculate` |
| D1 | UC-11 | REQ-11/18 | UC-11 | 积分排名 | `ranking` | `GET /api/rankings` |
| D1 | UC-12 | REQ-12/18 | UC-12 | 公告 | `notice` | `GET/POST/PUT /api/notices` |
| D1 | UC-13 | REQ-13/19 | UC-13 | 聚合 | 视图/聚合查询 | `GET /api/statistics` |
| D1 | UC-14 | REQ-14 | UC-14 | 审计 | `audit_log` | `GET /api/audit-logs` |
| D1 | UC-15 | REQ-15/14 | UC-15 | 导出 | 脱敏视图 | `POST /api/exports` |
| D1 | UC-16 | REQ-21 | UC-16 | 备份 | 备份脚本 | 运维脚本（非 HTTP） |
| D1 | UC-17 | REQ-17 | UC-17 | 用户 | `sys_user` | `POST /api/auth/logout` |
| D2 | M1~M5 | REQ-01~22 | UC-01~17 | 7 实体 | 见上 | 见上 |
| D3 | L1~L4 | 全量 | 全量 | 全量 | 全量 | 全量 |
| D4 | 步骤 1~25 | REQ-03/16/14/20 | UC-03/14 | 高校 | `college`、`audit_log` | `POST /api/colleges` |
| D5 | 7 实体 | REQ-03~12 | UC-03~12 | 7 实体 | 见上 | 见上 |

### 7.3 一致性核对 `[TRACE]`

| 核对项 | 结果 | 说明 |
| --- | --- | --- |
| 角色一致性 | ✅ | D1 三角色与第 2 节、A02 STK-01~03 一致；评阅教师未入图 |
| 范围覆盖 | ✅ | 5 模块 + 登录鉴权全部落为用例 |
| 模块 ≤5 | ✅ | M1=4、M2=5、M3=5、M4=5、M5=5 |
| 栈一致性 | ✅ | D3 仅出现第 2 节声明栈 |
| 实体覆盖 | ✅ | D5 覆盖 7 实体，基数与第 6 节要求一致 |
| 顺序图要素 | ✅ | `autonumber`、`alt`、脱敏 `Note` 齐全 |
| 与 A02 差异 | ⚠️ | UC-17 独立、模块归组差异，见第 9 节 Q-A04-01/02 |
| 与 A03 差异 | ✅ | 模块边界与 WP-02~08 对齐 |
| 与 A05 待校准 | ⚠️ | 表名/字段类型为建议值，以 A05 为准 |

---

## 8. `DRAW-SRC` 副本清单与导入导出 `[DIAGRAM]`

### 8.1 5 份 `.drawio` 副本清单

| 序号 | 文件名 | 对应图 | Mermaid 权威来源 | 画布方向 | 状态 |
| --- | --- | --- | --- | --- | --- |
| 1 | `01-用例图.drawio` | D1 | 第 2.1 节 | 横向 LR | 待导入 |
| 2 | `02-功能模块图.drawio` | D2 | 第 3.1 节 | 纵向 TB | 待导入 |
| 3 | `03-系统架构图.drawio` | D3 | 第 4.1 节 | 纵向 TB | 待导入 |
| 4 | `04-顺序图.drawio` | D4 | 第 5.1 节 | 纵向 | 待导入 |
| 5 | `05-概念ER图.drawio` | D5 | 第 6.1 节 | 纵向 | 待导入 |

### 8.2 导入步骤（Mermaid → Draw.io）

1. 打开 Draw.io（桌面版或网页版），新建空白图。
2. 菜单 `调整图形（Arrange）→ 插入（Insert）→ 高级（Advanced）→ Mermaid`。
3. 粘贴对应节 Mermaid 源码（含首行声明），点击「插入」。
4. 按 8.3 校正清单调整布局/命名/遗漏，**不改语义**。
5. 另存为对应文件名（`.drawio`），放入项目 `docs/diagrams/` 目录。
6. 导出 PNG/SVG 供论文使用（导出前确认无真实 PII）。

### 8.3 逐图校正清单（只动布局/命名/遗漏）

| 图 | 校正项 | 具体动作 | 禁止动作 |
| --- | --- | --- | --- |
| D1 | 布局 | 角色置于左侧，用例分组置于右侧；连线避免交叉 | 不改角色名、不删用例 |
| D1 | 命名 | 角色保留括号「普通用户（运动员）」 | 不改用例编号 |
| D1 | 遗漏 | 核对 17 个用例与 3 个角色连线齐全 | 不新增评阅角色 |
| D2 | 布局 | 根节点居中，5 模块横向排列，功能点纵向展开 | 不合并模块 |
| D2 | 命名 | 模块名与第 3.2 节归组表一致 | 不改功能点名称 |
| D2 | 遗漏 | 核对每组 ≤5 | 不超 5 |
| D3 | 布局 | 四层自上而下，层内组件横向排列 | 不增删层 |
| D3 | 命名 | 层名与第 4.2 节一致 | 不引入未声明组件 |
| D3 | 遗漏 | 核对审计/备份/脱敏落点 | 不加缓存/消息队列 |
| D4 | 布局 | 参与者横向排列，消息自上而下 | 不改消息顺序语义 |
| D4 | 命名 | 参与者名与第 5.1 节一致 | 不删 `alt` 分支 |
| D4 | 遗漏 | 核对 `autonumber` 与脱敏 `Note` | 不删 Note |
| D5 | 布局 | 实体按业务链排列（高校→赛事→报名→成绩/排名/公告） | 不删实体 |
| D5 | 命名 | 实体名保留中文原名 | 不改属性名 |
| D5 | 遗漏 | 核对 PK/FK/UK 与基数标注 | 不臆造唯一约束 |

### 8.4 导出与归档

| 产物 | 路径 | 用途 | 脱敏检查 |
| --- | --- | --- | --- |
| 5 份 `.drawio` | `docs/diagrams/*.drawio` | 可编辑副本 | 无 PII |
| 5 份 PNG | `docs/diagrams/png/*.png` | 论文插图 | 无 PII |
| 5 份 SVG | `docs/diagrams/svg/*.svg` | 矢量插图 | 无 PII |
| Mermaid 源码 | 本文件第 2–6 节 | 权威版 | 无 PII |

---

## 9. 校验与交接 `[DIAGRAM][TRACE][SEC]`

### 9.1 校验清单

| 校验项 | 方法 | 结果 | 证据 |
| --- | --- | --- | --- |
| 语法可渲染 | 5 段 Mermaid 逐段在 Mermaid Live Editor 渲染 | ✅ 通过（首行声明齐全） | 渲染截图 |
| 用例覆盖 | 核对第 2 节角色与范围 + 登录鉴权 | ✅ 17 用例、3 角色全覆盖 | 第 2.2 节对照表 |
| 模块 ≤5 | 核对 M1~M5 功能数 | ✅ 4/5/5/5/5 | 第 3.2 节 |
| 架构栈一致 | 核对 D3 组件与第 2 节栈 | ✅ 无未声明组件 | 第 4.2 节 |
| 顺序图要素 | 核对 `autonumber`/`alt`/`Note` | ✅ 齐全 | 第 5.1 节 |
| ER 覆盖 | 核对 7 实体 + PK/FK/UK + 基数 | ✅ 齐全 | 第 6.1/6.2 节 |
| 脱敏检查 | 全文扫描手机号/邮箱/姓名/令牌 | ✅ 仅掩码样例 `138****8000`、`u***01`、`王**` | 全文 |
| 追溯完整 | 核对 LEGEND ID 对照 | ✅ 图↔REQ/UC/实体/表/接口 | 第 7.2 节 |

### 9.2 交给下游的 ID/产物清单

| 下游 | 交接内容 | 关键 ID |
| --- | --- | --- |
| **A05 数据库设计** | 概念 ER（D5）、7 实体属性与基数、建议表名、唯一约束来源 | 实体：高校/用户/赛事/报名/比赛成绩/积分排名/公告；表名见 7.2 |
| **A06 前端开发** | 用例图（D1）角色-功能映射、模块图（D2）页面边界、顺序图（D4）交互时序、掩码展示要求 | UC-01~17、M1~M5、MASK-01~10 |
| **A07 后端开发** | 架构图（D3）分层、模块图（D2）模块边界、顺序图（D4）调用时序、接口对照 | 接口见 7.2、REQ-01~22 |
| **A08 版本管理** | 5 图基线版本、`.drawio` 清单、Mermaid 权威版 | D1~D5、5 份 `.drawio` |
| **A10 安全质量** | 架构信任边界（D3 四层）、顺序图鉴权/脱敏/审计落点、威胁建模输入 | S1~S6、A01 RULE-01~10 |
| **A11 文档对齐** | 全套 5 图 + LEGEND + 一致性核对表 | D1~D5、第 7 节 |
| **A12 变更感知** | 图纸基线（受影响模块/实体/流程） | M1~M5、7 实体、UC-01~17 |

### 9.3 假设与待确认

| 假设 ID | 内容 | 确认人 | 影响 |
| --- | --- | --- | --- |
| ASM-A04-01 | 表名（`sys_user`、`college`、`event`、`registration`、`match_result`、`ranking`、`notice`、`audit_log`）为建议值，以 A05 为准 | A05 / STK-01 | 影响 D5 与 A05 对齐 |
| ASM-A04-02 | 接口路径（`/api/...`）为建议值，以 A07 为准 | A07 / STK-01 | 影响 D4 与 A07 对齐 |
| ASM-A04-03 | 评阅教师为只读验收角色，不入用例图（承接 A02 ASM-13） | STK-04 | 影响 D1 角色范围 |
| ASM-A04-04 | 模块归组将「比赛成绩管理」并入 M3「成绩与排名」、「赛事公告与数据统计」独立为 M4 | STK-01 | 影响 D2 归组 |
| ASM-A04-05 | UC-17「会话退出与令牌失效」独立编号（A02 原并入 UC-01 异常流） | STK-01 | 影响 D1 与 A02 对齐 |
| ASM-A04-06 | 积分规则参数（胜/负/弃权分值）以 A02 ASM-06 为准，图中不固化数值 | STK-01 / STK-04 | 影响 D5 积分排名属性 |
| ASM-A04-07 | 报名唯一性（同用户同赛事不可重复）为业务约束，未在 ER 标 UK | A05 / STK-01 | 影响 D5 与 A05 约束 |

| 编号 | 待确认项 | 确认人 | 状态 |
| --- | --- | --- | --- |
| Q-A04-01 | UC-17 独立编号是否回写 A02 用例表 | STK-01 | `[假设]` 待确认 |
| Q-A04-02 | 模块归组（M3/M4 拆分）是否与 A02 范围模块一一对应 | STK-01 | `[假设]` 待确认 |
| Q-A04-03 | 表名/接口路径以 A05/A07 为准的确认 | A05 / A07 | `[假设]` 待确认 |
| Q-A04-04 | 报名唯一约束是否在数据库层加唯一索引 | A05 | `[假设]` 待确认 |

---

## 交接摘要

**关键结论**
1. **5 图齐全且可渲染**：D1 用例图（`flowchart LR`）、D2 功能模块图（`flowchart TB`）、D3 系统架构图（`flowchart TB`）、D4 顺序图（`sequenceDiagram`）、D5 概念 ER 图（`erDiagram`），Mermaid 为权威版，5 份 `.drawio` 为可编辑副本，文件名固定。`[DIAGRAM]`
2. **用例覆盖完整**：17 个用例覆盖 5 模块 + 登录鉴权，3 个角色全部连接，治理角色仅连后台/审批/导出/审计/门禁类用例，评阅教师不入图。`[SE-REQ]`
3. **模块与架构对齐栈**：M1~M5 每组 ≤5；D3 四层仅使用第 2 节声明栈（Vue 3 / Spring Boot 3 / MySQL 8.0 / 本地单机进程），无未声明组件。`[SE-HLD][STACK]`
4. **顺序图与 ER 细化到位**：D4 含 `autonumber`、`alt` 四分支、脱敏 `Note`；D5 覆盖 7 实体、PK/FK/UK 与基数，未臆造唯一约束。`[SE-DLD]`
5. **追溯闭环**：LEGEND 建立图↔REQ/UC/实体/表/接口对照，一致性核对 9 项，2 项差异（UC-17、模块归组）已列待确认。`[TRACE]`

**交给下游的 ID/产物清单**
- 给 **A05 数据库设计**：D5 概念 ER、7 实体属性与基数、建议表名（`sys_user`/`college`/`event`/`registration`/`match_result`/`ranking`/`notice`/`audit_log`）、唯一约束来源（`高校.code`、`用户.username`）。
- 给 **A06 前端开发**：D1 角色-功能映射（UC-01~17）、D2 模块边界（M1~M5）、D4 交互时序、掩码展示（MASK-01~10）。
- 给 **A07 后端开发**：D3 分层、D2 模块边界、D4 调用时序、接口对照（第 7.2 节）。
- 给 **A08 版本管理**：5 图基线（D1~D5）、5 份 `.drawio` 清单、Mermaid 权威版。
- 给 **A10 安全质量**：D3 信任边界（S1~S6）、D4 鉴权/脱敏/审计落点、A01 RULE-01~10 检查项。
- 给 **A11 文档对齐**：全套 5 图 + LEGEND + 一致性核对表（第 7 节）。
- 给 **A12 变更感知**：图纸基线（M1~M5、7 实体、UC-01~17）。

**待确认假设**：ASM-A04-01~07（表名、接口路径、评阅角色、模块归组、UC-17 编号、积分规则参数、报名唯一约束），确认人见第 9.3 节；Q-A04-01~04 见第 9.3 节。