# A08 版本管理基线 · 基于 Spring Boot + Vue 的高校乒乓球赛事管理系统

> 指纹 `ZC-2608 / A08 / e90b4638` ｜ 标准档 ｜ 上游：A02 需求立项基线（`ZC-2608 / A02 / 4079ea40`）、A05 数据库设计基线（`ZC-2608 / A05 / f72054fa`）、A06 前端开发基线（`ZC-2608 / A06 / cf4dbe1a`）、A07 后端开发基线（`ZC-2608 / A07 / 28bf0ba6`）
> 唯一事实来源：第 2 节项目上下文 + A01/A02/A05/A06/A07 产物；缺失信息标 `[假设]` 并列入第 9 节待确认。
> 标注约定：`[SE-MAINT]` 运行维护、`[PM-CHANGE]` 变更管理、`[PM-INTEGRATION]` 整合管理、`[TRACE]` 全链路追溯、`[SEC]` 安全合规、`[STACK]` 技术栈适配。

---

## 0. 口径与裁决

| 项 | 裁决 | 依据 |
| --- | --- | --- |
| 版本基线 | 当前应用版本 `0.1.0`（项目起始版本）；SemVer 2.0 | 第 1 节、第 6 节 |
| 团队模型 | 1 人独立开发：作者自检 + 自审 PR 记录，**无独立评审人/评审签字** | 第 1 节、第 6 节 |
| 分支模型 | `main` 受保护 + 短生命周期 `feature/*`、`fix/*`、`hotfix/*`；**不设**长期 `develop`/`release` | 第 4 节任务 1 |
| 发布方式 | 本机单机进程：`java -jar target/*.jar` 或 `mvn spring-boot:run`，仅监听 `127.0.0.1:8080`；前端 `npm run build` 后由后端托管或本机静态服务 | 第 2 节、第 6 节 |
| 数据库 | MySQL 8.0，库名 `pingpong_league`，9 表（`universities`/`users`/`events`/`registrations`/`match_results`/`rankings`/`announcements`/`audit_logs`/`point_rules`） | A05 第 0 节 |
| 迁移脚本 | 以 A05 迁移脚本为准，命名 `V<版本>__<描述>.sql` 与 `U<版本>__<描述>.sql`（down） | A05；`[假设]` ASM-A08-01 |
| 接口契约 | 以 A07 第 2 节为唯一契约；A06 `API-01~37` 以 A07 `DIFF-API` 定稿为准 | A07 第 0 节 |
| 日志/埋点 | 以 A09 字段与告警为准；本文件只给同步触发点，不定义字段 | 第 4 节任务 6；`[假设]` ASM-A08-02 |
| 密钥 | 全部从环境变量读取（`DB_PASSWORD`、`APP_SESSION_SECRET`、`APP_PII_AES_KEY`、`APP_PII_HMAC_KEY`），仓库/日志/响应零明文 | A07 第 0 节；`[SEC]` |
| 新增依赖 | **无**（本环节不引入任何新依赖或外部服务） | 第 6 节；`[STACK]` |

---

## 1. `BRANCH` 分支模型 `[SE-MAINT][PM-CHANGE]`

### 1.1 分支表

| 分支 | 来源 | 合并目标 | 保护规则 | 生命周期 | 命名示例 |
| --- | --- | --- | --- | --- | --- |
| `main` | — | — | 禁止直推；仅允许 PR 合并（squash 或 rebase，保持线性历史）；合并前必须：① 作者自检清单全勾 ② 自审 PR 记录已填 ③ CI 等价本地检查通过（`mvn test` + `npm run build`）；禁止 `force push`、禁止删除 | 永久 | `main` |
| `feature/<scope>-<简述>` | `main` | `main`（PR） | 允许作者推送；合并后删除 | ≤ 5 个工作日，合并即删 | `feature/event-registration`、`feature/ranking-recalc` |
| `fix/<scope>-<简述>` | `main` | `main`（PR） | 同上 | ≤ 3 个工作日，合并即删 | `fix/score-validate`、`fix/user-mask` |
| `hotfix/v<X.Y.Z>` | `main` 上发布 tag | `main`（PR）+ 打新 tag | 同上；必须附回滚演练记录 | 发布完成即删 | `hotfix/v0.1.1` |

> **scope 取值**（与 A05 表名/A02 实体对齐）：`university`、`user`、`event`、`registration`、`score`、`ranking`、`announcement`、`auth`、`stats`、`infra`、`docs`、`test`。`[TRACE]`

### 1.2 合并规则（1 人团队适配）

1. **禁止直推 `main`**：本地用 `git config branch.main.pushRemote no_push` 或仓库设置保护；所有变更经 PR。
2. **合并方式**：`Squash and merge`（一个 PR 一个提交，提交信息用 PR 标题的 Conventional Commits 格式）或 `Rebase and merge`；**禁止** merge commit 造成非线性历史。
3. **合并前门禁**（本地等价 CI，逐条可执行）：
   ```bash
   # 在分支上执行
   mvn -q test
   cd frontend && npm ci && npm run build && cd ..
   git status --porcelain   # 必须为空（无未提交改动）
   ```
4. **自审 PR 记录**：PR 描述中「作者自检」与「自审记录」两节必须填写；无独立评审人，**不设** `Approved` 签字栏，改为「自审结论：通过/不通过 + 自检时间」。
5. **冲突处理**：分支落后 `main` 时，在分支上 `git rebase main`（不 merge），解决冲突后 `git push --force-with-lease` 到**功能分支**（`main` 仍禁止 force push）；冲突涉及 A05 迁移脚本或 A07 接口契约时，先更新对应上游产物再 rebase。
6. **删除规则**：PR 合并后立即删除源分支（本地 `git branch -d`，远端 `git push origin --delete <branch>`）；`hotfix/*` 在 tag 打完后删除。
7. **回滚规则**：见第 4 节 `ROLLBACK`；代码回滚优先 `git revert <merge-commit>`（保留历史），紧急时切回上一 tag 并重新构建。

---

## 2. `COMMIT` 提交与 PR 规范 `[SE-MAINT][TRACE]`

### 2.1 Conventional Commits 约定

格式：`<type>(<scope>): <subject>`，subject ≤ 50 字符，正文说明「为什么」与关联 ID。

| type | 用途 | 示例 |
| --- | --- | --- |
| `feat` | 新功能 | `feat(event): 新增赛事创建与报名截止校验` |
| `fix` | 缺陷修复 | `fix(score): 修正比分校验边界 REQ-08` |
| `docs` | 文档 | `docs(changelog): 补充 v0.2.0 迁移说明` |
| `refactor` | 重构（不改行为） | `refactor(ranking): 抽取积分计算服务` |
| `test` | 测试 | `test(auth): 补充登录失败统一文案用例 UC-01` |
| `chore` | 构建/配置/依赖 | `chore(infra): 固定 Maven 插件版本` |

- **scope** 必须取自 1.1 节 scope 列表；跨模块用 `infra` 或 `docs`。
- **破坏性变更**：`feat!:` 或正文 `BREAKING CHANGE: <说明>`，触发主版本号 `1.0.0`。
- **追溯**：正文必须含 `Refs: REQ-xx / UC-xx / ACC-xx`（取自 A02）与 `Change: CHG-xx`（A12 变更单号，`[假设]` ASM-A08-03）。

### 2.2 PR 模板（`.github/pull_request_template.md`）

```markdown
## 关联
- 需求/评分点：REQ-xx / UC-xx / ACC-xx / [SE-MAINT] / [PM-CHANGE]
- 变更单：CHG-xx（A12）
- 上游产物：A05 迁移 V__ / A07 接口 API-xx / A06 页面 PAGE-xx

## 变更点
- （逐条列出改了什么，含文件/表/接口）

## 测试证据
- [ ] `mvn test` 通过（附输出摘要或截图路径）
- [ ] `npm run build` 通过
- [ ] 手工验证路径：登录 → 核心页面 → 关键操作（列出步骤与结果）
- [ ] 迁移脚本：V__ 已执行 / 未涉及；down 脚本 U__ 已备

## 影响面
- 数据库：表/字段/索引变化（无则写“无”）
- 接口：新增/修改/废弃（对应 A07 DIFF-API）
- 前端：页面/路由/权限变化
- 日志/埋点：是否触发 A09 字段变更
- 文档：是否触发 A11 更新

## 回滚方式
- 代码：`git revert <commit>` 或切回 tag `vX.Y.Z`
- 数据：备份文件路径 + `U__` down 脚本
- 前端：回退 `dist` 备份目录

## 作者自检（合并前逐项勾选）
- [ ] 无真实个人信息/密钥/连接串入库
- [ ] 日志无 L3 明文（姓名/手机/邮箱/学号/令牌）
- [ ] 未直推 main，未 force push 受保护分支
- [ ] 版本号三处一致（CHANGELOG / tag / 关于页）
- [ ] 迁移前已备份，down 脚本存在

## 自审记录（1 人团队，无独立评审人）
- 自审人：<作者代号>
- 自审时间：YYYY-MM-DD HH:mm
- 自审结论：通过 / 不通过（不通过须列整改项）
- 自审要点：需求覆盖 / 边界与异常 / 权限与脱敏 / 回滚可行性
```

### 2.3 评审清单（自审用，逐项可判定）

| 编号 | 检查项 | 判定标准 |
| --- | --- | --- |
| RV-01 | 需求覆盖 | PR 关联的 REQ/UC 均有对应实现或测试 |
| RV-02 | 权限与脱敏 | 接口按角色鉴权；响应只含 `*_masked` 字段（A01 MASK） |
| RV-03 | 数据一致性 | 涉及表变更时 A05 DDL 与迁移脚本一致 |
| RV-04 | 回滚可行 | 回滚方式可执行，数据变更附备份与 down |
| RV-05 | 测试证据 | `mvn test`、`npm run build` 输出可查 |
| RV-06 | 版本一致 | 若为发布 PR，CHANGELOG/tag/关于页三处一致 |

---

## 3. `REL` SemVer 与 CHANGELOG `[SE-MAINT][PM-CHANGE]`

### 3.1 SemVer 规则（从 `0.1.0` 起）

| 变更类型 | 版本推演 | 触发条件 | 示例 |
| --- | --- | --- | --- |
| 特性（向后兼容新增） | `0.1.0 → 0.2.0` | 新增功能模块/接口/页面 | 新增积分排名重算 |
| 修复（向后兼容） | `0.1.0 → 0.1.1` | 缺陷修复、文案/校验修正 | 修正比分校验 |
| 破坏性变更 | `0.x.y → 1.0.0` | 接口不兼容、表结构破坏性变更、字段删除 | 响应结构变更 |
| 预发布（可选） | `0.2.0-rc.1` | 答辩前候选版本 | `[假设]` ASM-A08-04 |

> `0.x` 阶段：`0.2.0` 表示特性，`0.1.1` 表示修复；**不**使用 `0.1.0.1` 等非 SemVer 格式。`[TRACE]`

### 3.2 版本号三处一致方案

| 位置 | 载体 | 取值方式 | 校验命令 |
| --- | --- | --- | --- |
| ① CHANGELOG | `CHANGELOG.md` 顶部 `## [X.Y.Z] - YYYY-MM-DD` | 手工维护 | `head -5 CHANGELOG.md` |
| ② Git tag | `vX.Y.Z`（附注 tag） | `git tag -a vX.Y.Z -m "release vX.Y.Z"` | `git describe --tags --exact-match` |
| ③ 关于页/健康检查 | `/api/healthz` 返回 `version` 字段；前端关于页读取同一值 | 后端从 `pom.xml` `<version>` 注入（`@Value("${app.version}")` 或 `build-info`） | `curl -s http://127.0.0.1:8080/api/healthz` |

> 一致性门禁：发布后执行
> ```bash
> TAG=$(git describe --tags --exact-match)
> API=$(curl -s http://127.0.0.1:8080/api/healthz | grep -o '"version":"[^"]*"' | cut -d'"' -f4)
> CL=$(grep -m1 '^## \[' CHANGELOG.md | sed -E 's/^## \[([^]]+)\].*/\1/')
> echo "tag=$TAG api=$API changelog=$CL"   # 三者必须相同（tag 去掉前缀 v）
> ```
> `[TRACE][PM-INTEGRATION]`

### 3.3 CHANGELOG 模板（Keep a Changelog）

```markdown
# Changelog

所有重要变更记录于此。格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [SemVer 2.0](https://semver.org/lang/zh-CN/)。

## [Unreleased]

## [0.2.0] - 2026-XX-XX
### Added
- 积分排名重算（REQ-10/11，API-xx）
### Changed
- 赛事列表分页参数调整（API-xx）
### Fixed
- 修正比分校验边界（REQ-08）
### Migration
- 数据库：`V0.2.0__add_point_rule_version.sql`；回滚：`U0.2.0__add_point_rule_version.sql`
- 配置：新增环境变量 `APP_xxx`（无则写“无”）
### Evidence
- PR：#xx；tag：`v0.2.0`；测试：`mvn test` 通过（N 用例）；演练记录：`docs/release/2026-XX-XX-v0.2.0.md`

## [0.1.0] - 2026-XX-XX
### Added
- 初始版本：登录与权限、高校信息、赛事与报名、成绩、积分排名、公告与统计
```

### 3.4 发布步骤（本机单机，逐条可执行）

**发布前检查（Pre-Release）**

```bash
# 1. 确认在 main 且工作区干净
git checkout main && git pull --ff-only && git status --porcelain

# 2. 后端测试
mvn -q test

# 3. 前端构建
cd frontend && npm ci && npm run build && cd ..

# 4. 数据库备份（必须先备份）
mysqldump -h 127.0.0.1 -u root -p pingpong_league \
  > backup/pingpong_league_$(date +%Y%m%d_%H%M%S).sql

# 5. 执行迁移（A05 脚本，按版本顺序）
mysql -h 127.0.0.1 -u root -p pingpong_league < db/migration/V0.2.0__xxx.sql

# 6. 同步检查（见第 5 节 SYNC 清单）
# 7. 更新 CHANGELOG.md 与 pom.xml <version>，提交并合并 PR
```

**发布（Release）**

```bash
# 8. 打附注 tag
git tag -a v0.2.0 -m "release v0.2.0"
git push origin main --tags

# 9. 重启后端进程（先停旧进程）
# 方式 A：java -jar
pkill -f 'pingpong.*\.jar' || true
nohup java -jar target/pingpong-league-0.2.0.jar \
  --server.address=127.0.0.1 --server.port=8080 \
  > logs/app.log 2>&1 &
# 方式 B：mvn spring-boot:run
# nohup mvn -q spring-boot:run -Dspring-boot.run.arguments="--server.address=127.0.0.1 --server.port=8080" > logs/app.log 2>&1 &

# 10. 部署前端 dist（由后端托管则复制到 static；否则本机静态服务）
cp -r frontend/dist/* src/main/resources/static/   # 若由后端托管
# 或：npx serve -s frontend/dist -l 5173
```

**发布后检查（Post-Release）**

```bash
# 11. 健康检查
curl -s http://127.0.0.1:8080/api/healthz
# 期望：{"code":0,"data":{"status":"UP","version":"0.2.0"}}

# 12. 版本三处一致校验（见 3.2 节命令）

# 13. 关键路径冒烟：登录 → 高校列表 → 赛事列表 → 成绩录入 → 排名榜 → 公告
# 14. 观察日志 10 分钟：grep -E 'ERROR|WARN' logs/app.log
# 15. 记录发布证据到 docs/release/<date>-v0.2.0.md
```

> 发布前检查项：测试 `mvn test`、迁移脚本、备份、日志字段/告警同步（A09）、文档同步（A11）。发布后检查项：`/api/healthz`、关键路径、错误率与日志。`[PM-INTEGRATION]`

---

## 4. `ROLLBACK` 回滚与热修 Runbook `[SE-MAINT][PM-CHANGE]`

### 4.1 触发条件与决策

| 触发条件 | 阈值/判定 | 决策人 | 动作 |
| --- | --- | --- | --- |
| 健康检查失败 | `/api/healthz` 非 200 或 `status != UP` 持续 2 分钟 | 作者（唯一决策人） | 立即回滚 |
| 关键路径不可用 | 登录/赛事/成绩/排名任一失败 | 作者 | 立即回滚 |
| 错误率 | 日志 `ERROR` 占比 > 5%（10 分钟窗口） | 作者 | 回滚或热修 |
| P95 响应 | 核心接口 P95 > 2s 持续 5 分钟 | 作者 | 评估后回滚 |
| 数据错误 | 成绩/积分/排名与预期不符 | 作者 | 停止写入 → 回滚数据 |
| 门禁失败 | `mvn test`/`npm run build` 失败仍被合并 | 作者 | 回滚该 PR |

> 目标：**15 分钟内完成回滚**（代码 + 数据 + 前端）。`[PM-CHANGE]`

### 4.2 回滚步骤（代码 + 数据 + 前端）

```bash
# ===== 1. 代码回滚 =====
# 方式 A：revert 合并提交（保留历史，推荐）
git checkout main
git revert --no-edit <merge-commit-sha>
git push origin main

# 方式 B：切回上一 tag（紧急）
git checkout v0.1.0
# 重新构建并启动
mvn -q -DskipTests package
pkill -f 'pingpong.*\.jar' || true
nohup java -jar target/pingpong-league-0.1.0.jar \
  --server.address=127.0.0.1 --server.port=8080 > logs/app.log 2>&1 &

# ===== 2. 数据回滚（必须先停写） =====
# 2.1 停止后端进程，避免写入
pkill -f 'pingpong.*\.jar' || true
# 2.2 执行迁移 down（A05 脚本，逆序）
mysql -h 127.0.0.1 -u root -p pingpong_league < db/migration/U0.2.0__xxx.sql
# 2.3 用发布前备份恢复（若 down 不足或数据已污染）
mysql -h 127.0.0.1 -u root -p pingpong_league < backup/pingpong_league_<timestamp>.sql
# 2.4 验证表结构与行数
mysql -h 127.0.0.1 -u root -p -e "USE pingpong_league; SHOW TABLES; SELECT COUNT(*) FROM events;"

# ===== 3. 前端回滚 =====
# 恢复上一版 dist 备份
rm -rf src/main/resources/static/*
cp -r backup/dist_v0.1.0/* src/main/resources/static/
# 或本机静态服务切回旧目录

# ===== 4. 重启并验证 =====
nohup java -jar target/pingpong-league-0.1.0.jar \
  --server.address=127.0.0.1 --server.port=8080 > logs/app.log 2>&1 &
curl -s http://127.0.0.1:8080/api/healthz
# 冒烟：登录 → 核心页面 → 关键操作
```

> **禁止**：无备份回滚、直接改库、`DROP` 生产表、`force push` 受保护分支。`[SEC]`

### 4.3 回滚验证与通知

| 项 | 验证方式 | 记录 |
| --- | --- | --- |
| 健康检查 | `curl /api/healthz` 返回 `UP` 且版本为回滚后版本 | 写入演练记录 |
| 关键路径 | 登录、赛事、成绩、排名、公告逐项通过 | 截图/日志 |
| 数据一致性 | 表行数与备份一致；无脏数据 | SQL 查询结果 |
| 通知 | 1 人项目：在 `docs/release/` 记录回滚原因、时间、影响、后续动作；答辩前同步指导教师（STK-05） | 记录文件 |

### 4.4 热修流程（Hotfix）

```bash
# 1. 从 main 上发布 tag 拉分支
git checkout -b hotfix/v0.1.1 v0.1.0
# 2. 修复并提交（fix(scope): ...）
# 3. 本地门禁
mvn -q test && (cd frontend && npm run build)
# 4. 开 PR 到 main，填自检 + 自审记录（无独立评审人）
# 5. 合并后打 tag
git tag -a v0.1.1 -m "hotfix v0.1.1"
git push origin main --tags
# 6. 按 3.4 节发布步骤重启与验证
# 7. 更新 CHANGELOG [0.1.1] Fixed 段
# 8. 复盘：记录根因、修复、预防措施到 docs/release/
```

> 热修分支命名 `hotfix/v0.1.1`；1 人团队：作者自检 + 自审 PR 记录，无独立评审人；发布后必须复盘。`[PM-CHANGE]`

---

## 5. `SYNC` 迁移与同步清单 `[PM-INTEGRATION][TRACE]`

| 类别 | 负责产物 | 检查命令 | 失败处理 | 上游/下游 |
| --- | --- | --- | --- | --- |
| 数据库迁移 | A05 `V<版本>__*.sql` / `U<版本>__*.sql` | `mysql ... < V*.sql`；`SHOW TABLES`；`SELECT COUNT(*)` | 停止发布，执行 `U*.sql` 或备份恢复 | A05 → A08 → A12 |
| 备份 | `backup/pingpong_league_<ts>.sql` | `ls -l backup/`；`head -1 backup/*.sql` | 无备份禁止迁移 | A08 |
| 日志/埋点 | A09 字段与告警配置 | `grep -E 'traceId|version|batch' logs/app.log` | 字段缺失则回滚并通知 A09 | A09 → A08 |
| 接口契约 | A07 第 2 节 `DIFF-API` | 对照 A06 `API-01~37` 逐项核对 | 不一致则阻断合并 | A06/A07 → A08 |
| 文档 | A11 版本记录/CHANGELOG/发布说明 | `grep -n '0.2.0' CHANGELOG.md docs/` | 文档未同步不发布 | A11 → A08 |
| 配置/密钥 | 环境变量清单（`DB_PASSWORD` 等） | `env | grep -E 'DB_PASSWORD|APP_'`（不打印值） | 缺失则启动失败，补配置 | A07 → A08 |
| 课程证据 | 提交/PR/tag/CHANGELOG/演练记录 | `git log --oneline -5`；`git tag -l`；`ls docs/release/` | 缺证据则补录 | A08 → A12 |

> 每项均须在发布 PR 的「影响面」与「回滚方式」中表态；未涉及写“无”。`[PM-INTEGRATION]`

---

## 6. 课程证据清单 `[SE-MAINT][TRACE]`

| 证据 | 载体 | 采集命令/位置 | 对应评分点 |
| --- | --- | --- | --- |
| 提交记录 | Git 历史 | `git log --oneline --graph -20` | SE-MAINT |
| PR 记录 | 平台 PR 列表 | PR 编号 + 自检/自审记录 | PM-CHANGE |
| tag | `v0.2.0` / `v0.1.1` | `git tag -l -n1` | TRACE |
| CHANGELOG | `CHANGELOG.md` | 顶部版本段 | SE-MAINT |
| 发布记录 | `docs/release/<date>-vX.Y.Z.md` | 发布前/后检查输出 | PM-CHANGE |
| 回滚演练记录 | `docs/release/<date>-rollback-drill.md` | 演练命令与结果 | SE-MAINT |
| 自检/自审记录 | PR 模板两节 | 逐项勾选 + 结论 | PM-CHANGE |
| 迁移脚本 | `db/migration/V*.sql`、`U*.sql` | 与 A05 一致 | PM-INTEGRATION |

---

## 7. 验收自检

- [x] 分支模型适配 1 人独立开发（作者自检 + 自审 PR 记录，无独立评审人），`main` 保护规则可执行；分支命名与实体对应，生命周期明确。
- [x] SemVer 与 CHANGELOG 从 `0.1.0` 推演（`0.2.0`/`0.1.1`/`1.0.0`），版本号三处一致方案含校验命令。
- [x] 发布流程仅使用本机单机进程（`java -jar` / `mvn spring-boot:run`，`127.0.0.1:8080`；前端 `npm run build` 后托管或静态服务），发布前/后检查齐全。
- [x] 回滚 Runbook 含代码、数据、迁移、验证与通知；热修流程独立；演练命令可复现。
- [x] `[SYNC]` 与 A05 迁移、A09 日志/告警、A06/A07 接口、A11 文档逐项对应；含课程证据。
- [x] 无不可执行假设步骤；不重置/覆盖既有项目或演示数据。

---

## 8. 待确认假设

| 编号 | 假设 | 影响 | 确认人 |
| --- | --- | --- | --- |
| ASM-A08-01 | 迁移脚本命名 `V<版本>__<描述>.sql` / `U<版本>__<描述>.sql`，目录 `db/migration/` | 发布/回滚命令路径 | A05 作者 / STK-01 |
| ASM-A08-02 | A09 日志字段含 `version`、`batch`、`traceId`，告警阈值按 4.1 节 | 发布后观察与回滚触发 | A09 作者 |
| ASM-A08-03 | A12 变更单号格式 `CHG-xx`，PR 正文引用 | 追溯链 | A12 作者 |
| ASM-A08-04 | 预发布版本 `0.2.0-rc.1` 可选，答辩前使用 | 版本推演 | STK-04 |
| ASM-A08-05 | 前端由后端托管（`src/main/resources/static/`）或本机静态服务二选一，以 A06/A07 最终配置为准 | 发布步骤 10 | A06/A07 作者 |

---

## 9. 交接摘要

**关键结论**
1. 采用 `main` 受保护 + 短生命周期 `feature/*`/`fix/*`/`hotfix/*` 分支模型，1 人团队以「作者自检 + 自审 PR 记录」替代独立评审，合并前本地门禁 `mvn test` + `npm run build`。`[SE-MAINT][PM-CHANGE]`
2. 版本从 `0.1.0` 起按 SemVer 推演：特性 `0.2.0`、修复 `0.1.1`、破坏性 `1.0.0`；CHANGELOG/tag/健康检查三处一致并附校验命令。`[TRACE]`
3. 发布仅走本机单机进程（`java -jar` 或 `mvn spring-boot:run`，`127.0.0.1:8080`），发布前必须备份 + 迁移 + 同步检查，发布后健康检查与冒烟。`[PM-INTEGRATION]`
4. 回滚目标 15 分钟内完成，含代码 revert/切 tag、MySQL 备份恢复 + down 脚本、前端 dist 回退；热修走 `hotfix/v0.1.1` 独立流程并复盘。`[SE-MAINT]`
5. `[SYNC]` 清单逐项对齐 A05 迁移、A09 日志/告警、A06/A07 接口、A11 文档，变更由 A12 记录。`[PM-INTEGRATION]`

**下游 ID/产物清单**
- A09：读取版本号、发布批次、回滚点、分支信息（日志定位维度）；按 `[SYNC]` 更新埋点/告警。
- A10：读取发布/回滚预案、依赖版本与制品清单（供应链审计）。
- A11：读取版本记录、CHANGELOG、发布与回滚说明。
- A12：读取版本基线与发布批次，变更时按本流程发起重生成、发布与回滚。
- 本环节产物：`BRANCH`、`COMMIT`、`REL`、`ROLLBACK`、`SYNC`、证据清单、假设清单（ASM-A08-01~05）。

**待确认假设**：ASM-A08-01~05（见第 8 节），确认后更新本文件并同步下游。