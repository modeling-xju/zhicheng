# 智程提示词工坊 · V3 前端简报（V3-BRIEF）

> 版本：V3（2026-12-26）｜前端负责人：frontend-artisan｜对应后端契约：`docs/API-V3.md`
> 说明：本文件记录 V3 前端的**信息架构、页面与路由、交互与组件、状态设计、验收与已知限制**。V1/V2 的 9 个视图与交互全部保留，见 `docs/UI-BRIEF.md`、`docs/UI-BRIEF-V2.md`。

## 1. 目标与原则

- **一个工坊，而不是一堆后台**：V3 在既有「纸本 · 墨绿 · 朱砂 · 宋体」编辑风上扩展账号、社区、钱包、AI 执行、导入与管治；不引入新设计体系、不出现通用 SaaS 蓝紫渐变感。
- **零构建、零外链**：原生 HTML/CSS/ES Modules；仅本地 `/vendor/mermaid.min.js`；字体用系统 Noto Serif/Sans SC 与等宽回退。
- **HITL 与安全**：写操作先预览后确认（工坊 Agent）；API Key 明文只显示一次；Markdown/README 全部安全渲染（`markdown.js` → HTML 转义 + 白名单标签，拒绝 `innerHTML` 注入）；CSRF 仅 Cookie 会话写请求需要；401 统一跳登录、403 显示无权限。
- **不臃肿的主导航**：侧栏主区保留 V2 九视图（工作台/项目画布/提示词流水线/图纸工坊/挣值体检/变更感知/反馈迭代/运行记录/项目档案）；社区、钱包与密钥、管理后台放在**侧栏底部「社区与账户」次级链接 + 顶栏项目动作 + 用户菜单**三处可达。

## 2. 路由与信息架构

| 路由 | 页面 | 访问控制 | 壳层 |
| --- | --- | --- | --- |
| `#/login`（`?next=`、`?mode=register`） | 全屏登录/注册/验证码/扫码 | 未登录；已登录自动回 next/总览 | 独立全屏（左品牌 + 右表单） |
| `#/community` | 社区作品集（列表：搜索/标签/排序/分页） | 公开浏览；Star/Fork/发布需登录 | 已登录=工坊壳；未登录=公开顶栏壳 |
| `#/community/:id` | 社区详情：**两栏对照**（左 13 条提示词，右 README/档案快照/成果产物） | 公开浏览；私有仅作者/管理员 | 同上 |
| `#/community/mine`（`?tab=shares|forks`） | 我的分享 / 我的 Fork | 需登录 | 工坊壳 |
| `#/account`（`?tab=wallet|keys|providers|ai|executions|bridge`） | 钱包与密钥（钱包充值、API Key、模型密钥、AI 设置、执行记录、Bridge 任务） | 需登录 | 工坊壳 |
| `#/admin`（`?tab=overview|users|orders|showcases`） | 管理后台（总览/用户/订单/社区内容） | 仅 admin；非 admin 显示「只对管理员开放」 | 工坊壳 |
| V2 九视图 | 工作台/画布/流水线/图纸/挣值/变更/反馈/运行/档案 | 需登录；viewer 只读 | 工坊壳 |
| `#/assistant` | 工坊 Agent 抽屉（保留 V2） | 需登录 | 工坊壳 + 抽屉 |

**顶栏（已登录）** 从左到右：面包屑 · 待处理变更胶囊（如有）· AI 模式 chip · **发布/已发布** · **成员**（带 owner/editor/viewer 角色徽章）· **AI 执行**（图标）· 工坊 Agent（待确认红点）· 导出 · 新建项目 · 用户菜单（头像色圆 + 昵称；下拉：我的项目 / 我的社区 / 钱包与密钥 / 管理后台 / 退出登录）· 回到顶部。窄屏下文字按钮自动收成图标/隐藏，核心入口（发布、成员、AI 执行、用户）保留到 390。
**侧栏**：品牌 → 项目切换器 → 九视图导航 → 底部「社区与账户」：社区 / 我的社区 / 钱包与密钥 / 管理后台（admin）→ 五阶段刻度 → AI 状态 + 新建/导出/重置演示。
**用户菜单**：头像色圆（按用户 id 取色）、昵称、邮箱、积分、角色徽章；我的项目（归 `#/overview`）、我的社区、钱包与密钥、管理后台（仅 admin）、退出登录。
**未登录**：访问受保护页 → `#/login?next=<原 hash>`；登录成功回原目标。社区列表/详情可匿名浏览，点 Star/Fork/发布 → 跳登录并带回跳。

## 3. 登录 / 注册 / 扫码

- 左栏品牌叙事：`FIELD NOTES · 写在纸上，炼成提示词`、五阶段刻度卡、能力清单、印章「炼」；右栏表单卡。
- Tab：**验证码登录 / 密码登录（默认）/ 微信扫码 / QQ 扫码**；注册入口（`?mode=register` 直达）。
- 密码登录：账号（邮箱或手机号）+ 密码；错误在当前表单内联提示（`[data-login-error]`），不弹原生 alert。
- 验证码登录：邮箱/手机号切换；发送验证码（`POST /api/auth/send-code`，沙箱 `dev_code` 在按钮下方提示）；提交 `POST /api/auth/code-login`。
- 注册：昵称、邮箱/手机号、验证码、密码 + 确认密码；内联校验（长度、二次密码一致）；`POST /api/auth/register` 成功自动登录（新用户赠 500 积分）。
- 微信/QQ 扫码：`POST /api/auth/oauth/start` → 后端返回 `qr_svg`（data URI）与 `state`，弹窗/面板展示二维码；每 1.5s 轮询 `GET /api/auth/oauth/poll?state=`；沙箱模式展示「模拟扫码确认」按钮（`POST /api/auth/oauth/sandbox/confirm`）→ 轮询到 `confirmed` 后 `POST /api/auth/oauth/exchange` 换会话；过期可刷新二维码。微信沙箱身份「拾光」、QQ「阿程」。
- 演示账号快捷登录卡：`/api/auth/config` 的 `demo_accounts`（逐账号显示密码：演示用户 `Demo@123456`、管理员 `Admin@123456`），一键 `POST /api/auth/login`。
- 状态：加载（按钮 spinner）、错误内联、验证码倒计时、扫码等待/过期；全部错误走 `api.js` 统一错误模型（`status/code/message`）。
- 已登录访问 `#/login` → 回 `next` 或 `#/overview`；退出登录 → 清会话并回到登录页。

## 4. 社区（GitHub 式信息层级 × 工坊编辑风）

### 4.1 列表 `#/community`
- 页头：`COMMUNITY SHOWCASE — 社区`、大标题「社区·作品集」、副文案、`我的分享 / Fork`、`发布我的项目`。
- 工具栏：搜索（标题/简介/标签/作者/README，回车提交）、排序（最多 Star / 最近发布 / 最多 Fork）、标签 chips（免登录可用）。
- 卡片（`sc-card`）：**两栏缩略封面**（左：纸面 PROMPTS 文本线 + 印章；右：墨绿 RESULT 图谱；按 id 取色 green/cinnabar/gold/dai/blue）；标题、摘要、作者头像 + 昵称 + 时间、可见性徽章（公开分享/私享）、标签、统计（提示词数/成果数/项目编号）、Star/Fork 按钮、Fork 来源、`提示词 ↔ 成果对照 →`。
- 分页（上一页/页码/下一页）；空态（无结果 / 无分享）、错误态（重试）、骨架/加载。
- Star/Fork 需登录；未登录点击 → `loginWithNext`。Star 乐观更新失败回滚；Fork 已存在/成功均有 toast 并给出「打开副本」入口。

### 4.2 详情 `#/community/:id`（核心：两栏对照）
- 头部：面包屑、kicker `SHOWCASE · ZC-2601 — 提示词 ↔ 成果对照`、大标题、副标题、作者（头像/昵称/发布时间）、可见性、标签、操作：**Star（计数）/ 复制链接 / 编辑分享（作者）/ 刷新快照（作者）/ 撤回分享（作者）/ 管理员下架**。
- 统计条：STARS / FORKS / 提示词 / 成果产物 / 项目快照（code · type · tech stack · duration 等）。
- **左栏「提示词清单（13）」**：按五阶段 立·绘·造·守·炼 分组；每条 `<details class="sc-prompt">`：工序徽记、id/英文名/阶段、一句话说明、版本、`查看/收起`；展开后为完整提示词全文（Markdown 安全渲染），有成果的工序标「已产出成果 →」锚点（`data-action="sc-jump-artifact"`）。点击提示词滚动并高亮右栏对应成果；点击右键成果跳回左侧提示词。
- **右栏「项目成果」**：筛选 chips（全部/提示词/执行/文本/链接/附件）；README 卡（发布者文档，Markdown 渲染，标题与正文去重）；项目档案快照（名称/类型/课程档位/技术栈/周期）；成果产物卡（`sc-artifact`）：
  - execution：执行记录快照（来源/模型/时间、输出正文、折叠、`查看执行记录`、`删除`）；
  - text：文本成果；link：安全外链（仅 http/https）；asset：图片/附件（受保护资产接口，下载/预览）。
  - 作者可 `上传附件`（`POST /api/community/showcases/{id}/assets`）；已发布后单条执行可追加（`POST .../artifacts`）。
- 作者/管理员可见操作；私有分享不可见时显示「这是一份私享分享」提示（非 owner 访问得到 403/404 → 空态说明，不崩溃）。
- 响应式：≤1080 两栏改单栏（提示词在前、成果在后）；390 可正常展开/锚点跳转；横向零溢出。

### 4.3 我的社区 `#/community/mine`
- Tab：我的分享 / 我的 Fork；分享卡含可见性、Star/Fork 数、编辑/查看/撤回；Fork 卡含来源与「打开副本」「查看原分享」。
- 发布入口：`发布我的项目` → 项目选择弹窗（仅自己可写/可发布项目的项目；已发布提示）。

### 4.4 发布弹窗（`publish.js`，`openPublishModal`）
- 两栏：主栏（标题、简介、标签、README 编辑 + 预览、关联执行成果勾选）；侧栏（可见性 公开/私享、成果产物勾选、发布前确认清单 `pub-checks`、说明）。
- 新建：`POST /api/projects/{id}/publish {title,tagline,tags,readme,visibility,artifact_execution_ids}`；已发布后再次打开为编辑：`PATCH /api/community/showcases/{id}`；已发布后从执行结果「发布到社区」：追加 `artifact`（`POST .../artifacts {kind:"execution", execution_id, title}`）。
- 校验：标题必填、标签数量、README 长度；错误内联；发布成功 toast + 刷新详情/我的社区；发布后项目顶栏显示「已发布」。

## 5. 钱包与密钥 `#/account`

六个 Tab（hash 同步 `?tab=`）：
1. **钱包充值**：余额大卡（积分、1 元=100 积分、沙箱说明、已支付订单/最近充值/待支付订单、印章「沙箱」）；充值套餐卡（起步/进阶/工作室，到账与赠送积分、价格、推荐角标）；支付方式（微信/QQ/支付宝/银行卡）；`生成订单` → 支付弹窗（订单号、金额、到账积分、沙箱二维码、倒计时、`模拟支付成功`、`取消订单`、刷新状态；`POST /api/wallet/orders` → 轮询/`POST /api/wallet/orders/{id}/sandbox-confirm`）；支付成功自动关闭并刷新余额/流水；流水表（类型/金额/余额/时间/备注）。
2. **API Key**：列表（名称、掩码 `zc_xxxx…xxxx`、scopes、创建时间、最近使用、已吊销徽章）；新建表单（名称、scopes 只读/执行）；创建成功一次性明文弹窗（复制/下载/我已保存；关闭后不可再查看）；吊销（`confirmDialog`）；安全提示 + Bridge/MCP 使用说明（base URL、`ZC_API_KEY`、`tools/mcp_server.py` 配置、curl 示例）。
3. **模型密钥（Provider Key）**：列表（provider 徽章、label、base_url、model、默认标记、掩码、密钥只显示末 4 位）；添加/编辑表单（provider：deepseek/openai/moonshot/qwen/custom；base_url、model、api_key password 输入、设为默认）；设默认、删除。
4. **AI 设置**：当前模式、模式卡（deterministic / byok / platform / demo，可用性由后端返回）、默认 provider 选择；保存 `PATCH /api/account/ai-settings`；byok 无可用 key 时后端 422，前端内联提示并引导去添加模型密钥。
5. **执行记录**：列表（来源/模型/状态/积分消耗/时间、提示词摘要），查看结果（复用 `openExecutionResult`）、复制/下载、删除、去发布。
6. **Bridge 任务**：任务列表（状态、来源、目标工序、创建/认领/完成时间）；新建任务表单（项目、工序、任务说明）；任务详情弹窗：任务 ID 可复制、提示词快照、结果回填（`POST /api/bridge/tasks/{id}/submit`）、认领（`claim`）、关联执行记录；MCP/外部 AI 使用说明（同 API Key 区）。

## 6. 项目内 AI 执行（`execute.js`）

- 入口：流水线阅读区工具条「用 AI 执行」（`data-action="execute-agent"`，仅已生成工序）、项目画布节点检查器「用 AI 执行」、顶栏「AI 执行」（工序选择器 `openExecutePicker`，按五阶段列出 13 工序）、执行记录/结果中的「再执行一次」。
- 执行弹层 `openExecuteModal`：
  - 工序头（徽记、A01…、名称、阶段）；执行方式单选（`auto/byok/platform/demo`，由 `/api/account/ai-settings` + `/api/provider-keys` + `/api/wallet` 决定可用性与积分预估；BYOK 无 key 时禁用并引导）；提示词摘要（版本、tokens、前几行 + 展开）；附加指令（≤1000 字）；开始执行。
  - 加载态（spinner + 阶段文案 + 「转入后台，去执行记录查看」）；错误内联（402 积分不足 → 去钱包充值、422、5xx）。
  - 结果态：来源/模型/消耗、输出 Markdown 安全渲染、`复制`、`下载 .md`、`发布到社区 / 添加成果`、`再执行一次`、`查看全部执行记录`；执行完成后发 `zc:project-changed`/`zc:runs-changed` 刷新画布/运行记录/流水。
- 未登录点击 → 登录带回跳；viewer 写操作拦截（只读横幅 + 捕获拦截）。
- 轮询：`POST /api/projects/{id}/executions` 后按状态轮询 `GET /api/executions/{id}`（等待/运行中），终态后展示结果；demo/byok/platform 三种来源均支持（byok 需已配置 provider key；platform 消耗积分；demo 不扣费）。

## 7. 文档导入建项（`newproject.js`）

- 新建项目弹窗内新增「从文档导入」区（保留模板 01/02 与从空白开始）：
  - 拖拽/点击上传 txt / md / docx / pdf（≤2MB，前端先校验大小与类型）+ 粘贴文本（自动识别格式）；解析中 loading；失败 inline 错误（413/422/网络）。
  - `POST /api/intake/analyze {filename, content_b64}`（或文本 `{text}`）→ 展示识别摘要：`filled/total_fields` 字段数（来自 `stats`，不硬编码）、字符数、小节数、摘要、已识别字段列表（字段名 + 值 + 置信/来源）、缺失提示、警告；`重新识别`。
  - 将识别字段回填到下方项目档案表单（可编辑；空值不覆盖用户已填内容）；缺失必填字段在创建校验时内联提示。
  - 创建：`POST /api/projects {data, settings, from_doc:{filename,format}}`；成功后跳流水线并保留来源；工作台/项目档案页显示「来源：《文件名》」；档案页可一键跳到文档导入重新识别。
  - 模板/空白创建会清除 `from_doc`；切换模板时按模板预填字段。
- 错误/边界：非支持格式、超 2MB、解析失败、空文档均有中文提示；移动端上传/结果区自适应；弹窗底部固定「取消/创建项目」。

## 8. 项目成员与角色（`members.js`）

- 入口：顶栏「成员」按钮（带当前角色徽章）；查看成员列表（owner/editor/viewer 徽章、昵称/邮箱、加入时间）；owner 邀请（邮箱/账号 + 角色）、改角色、移除；editor 可邀请/管理非 owner？——按后端权限，前端仅 owner（及 admin）显示管理操作；viewer 只读。
- `GET/POST /api/projects/{id}/members`、`PATCH/DELETE /api/projects/{id}/members/{user_id}`；错误（已是成员/用户不存在/不能移除 owner/最后一个 owner）内联或 toast。
- **viewer 只读**：项目视图顶部出现朱砂描边只读横幅「只读视图 · viewer 可浏览与导出，不能修改档案、生成、发布或执行」；顶栏隐藏 发布/AI 执行；写操作由捕获阶段拦截并 toast；新建项目/导出仍允许；切换项目后自动重新判定。非成员项目不出现在项目列表/切换器。
- 邀请后成员刷新即可见；owner 变更后顶栏角色徽章刷新。

## 9. 管理后台 `#/admin`

- 仅 admin：侧栏次级与用户菜单可见入口；非 admin 访问 → 403 无权限页（`这里只对管理员开放`，说明 + 返回工作台），不跳 404。
- 总览：统计卡（用户/今日新增/订单/收入/积分/内容等，兼容扁平与包裹结构）；最新用户/订单/内容摘要；`刷新`。
- 用户：搜索（昵称/邮箱/手机号）、分页；行内：角色下拉（user↔admin，`PATCH /api/admin/users/{id} {role}`）、禁用/启用（`{status}`；禁用会注销其会话）、项目数、最近登录、注册时间；不能禁用自己/降级自己（后端拒绝则 toast）。
- 订单：状态筛选（全部/待支付/已支付/已取消）、分页、金额/积分/用户/方式/时间。
- 社区内容：搜索 + 状态筛选（公开/已下架/全部）；`下架`/`恢复`（`PATCH /api/admin/showcases/{id} {status}`）；行内跳详情。
- 所有操作带确认（危险操作）→ 成功后局部刷新并 toast；错误内联/toast；横向表格在 390 以滚动容器呈现，不撑破页面。

## 10. 组件与视觉

- **复用既有**：`.panel`、`.btn`（primary/ghost/quiet/danger/icon）、`.field/.input/.select/.textarea`、`.tag/.pill/.kicker`、`.modal`（`openModal`/`confirmDialog`）、`toast`、`copyText`、`markdown.renderMarkdown`、`glyphSeal`（A01–A13 汉字徽记）、`seal` 印章、`avatar` 色圆、`emptyState`、`roleBadge`、`toneForSeed`（green/cinnabar/gold/dai/blue）。
- **新增 V3 样式段（styles.css 末尾 `Part 5`，以 `/* ===== V3-CSS-END ===== */` 收尾）**：登录/公开壳/用户菜单/次级导航/只读横幅；社区列表/封面/详情两栏/提示词/README/成果/我的社区/发布弹窗/项目选择/上传；钱包/套餐/支付弹窗/流水/API Key/Provider/AI 设置/执行记录/Bridge/任务弹窗；执行弹层/执行选择器；文档导入；成员；管理后台；以及 ≤1100 / ≤860 / ≤720 / ≤560 / ≤400 响应式。
- 纸张纹理（body 渐变/点阵）、细网格、朱砂印章、衬线大标题（Noto Serif SC 900）、等宽数据（元信息/编号）、大面积留白；表格用细线分隔而非卡片堆叠；凭证/密钥用等宽字体。
- 动效：`reveal` 入场、hover 抬升、toast 滑入、弹层淡入、聚焦圈（`:focus-visible` 朱砂）；尊重 `prefers-reduced-motion`。
- 无障碍：语义标签/`aria-*`、表单 label、弹层焦点陷阱（`ui.js` 现有）、图标按钮 aria-label、颜色对比度（正文 ink-2 于纸面 ≥ 4.5:1）。

## 11. 状态与错误处理

- 加载：登录页/社区/账户/后台均有骨架或 spinner；按钮 busy（`runBusy`）。
- 空态：社区无结果/我的社区为空/无 API Key/无模型密钥/无执行记录/无 Bridge 任务/无订单；均给出下一步 CTA。
- 错误：统一 `api.js`（`ApiError{status,code,message}`）；401 → 清会话并跳登录（保存 next）；403 → 无权限页/只读说明；404 → 空态；409 → 冲突 toast；413 → 文件过大；422 → 字段错误；网络 → 重试按钮。**禁止原生 alert/confirm**。
- 请求竞争：`app.js` `renderSeq` 丢弃过期视图加载；视图切换时 `runViewCleanup()` 解绑持久 `#view` 上的监听器，避免重复弹窗/重复提交。

## 12. 验收与自测

- 自检脚本：`tests/_v3_e2e.js`（Playwright + Chromium，真实 `http://127.0.0.1:8787`）。覆盖：种子核对、登录/注册/验证码/微信沙箱扫码、社区列表/搜索/排序/Star/详情两栏/Fork/我的社区、钱包充值沙箱支付与流水、API Key 一次性明文/打码/吊销、Provider Key、AI 设置、文档导入（txt/md/docx/pdf/超 2MB 413/UI 上传建项/生成）、AI 执行（demo/byok 配置/platform 扣费与不足）、Bridge 任务认领/回填/展示、成员邀请与 editor/viewer 权限/只读拦截、社区发布（公开/私享/编辑/追加成果/下架恢复）、管理后台（总览/用户角色状态/订单/内容）、移动端 390 全页无横向溢出、V2 画布/运行记录/助手回归、收尾 reset 与种子核对。
- 证据：`tests/_out_v3/e2e-report.json`、日志 `v3e2e-run*.log`（临时目录）；截图 `docs/screenshots/v3-*.png`（1440×900 桌面 + 390×844 移动关键页）。
- 截图清单（最终以 `docs/screenshots/` 为准）：登录、注册、扫码、社区列表、社区两栏详情、我的社区、Fork 列表、发布弹窗、钱包、支付、支付成功、API Key、密钥明文、模型密钥、AI 设置、执行记录、Bridge、Bridge 任务、AI 执行弹层、执行结果、文档导入、导入建项后工作台、成员管理、viewer 只读、管理后台（总览/用户/订单/内容）、无权限页、移动端（登录/社区/详情/钱包/密钥/导入/执行/成员/Bridge/后台）等。

## 13. 已知限制与契约说明

- **项目创建响应**：`POST /api/projects` 返回 `{project: ProjectDetail}`（顶层含 owner/role 等），前端兼容 `created.project.id` 与 `created.id`；创建后跳流水线。
- **`GET /api/runs` 不存在**：运行记录/种子核对一律走项目级 `GET /api/projects/{id}/runs`。
- **`GET /api/admin/overview`**：按 API-V3 §4.6 扁平结构实现，同时兼容 `{overview}` 包裹（Lead 05:15 已统一为扁平）。
- **无回滚端点**：提示词历史版本仍为只读（复制/下载）；V2 起即如此，V3 未新增回滚。
- **管理后台范围**：按 Lead 确认只做 `PATCH /api/admin/users/{id} {role?,status?}`、`GET /api/admin/orders`、`PATCH /api/admin/showcases/{id}`；不做调积分/重置密码/强制下线/删除/匿名化（不臆造接口）。
- **`/api/auth/oauth/*` 轮询**：按 API-V3 实现；沙箱确认后 exchange；真实 OAuth 未配置时仅沙箱可用。
- **Bridge 任务**：既有任务列表/新建/认领/回填/复制任务 ID；MCP 配置与 curl 示例为静态说明（来自 API-V3），不实际启动外部进程。
- **图片/附件**：`assets` 受保护接口需带 Cookie；README/成果 Markdown 渲染使用 `markdown.js`（转义 + 白名单），不执行脚本/内联事件。
- **附件/成果体积**：上传附件受后端大小与类型限制，前端展示后端错误。
- **移动端**：登录/社区/详情/钱包/密钥/导入/AI 执行/成员/Bridge/后台均适配 390；管理后台宽表在卡片内横向滚动，不改页面宽度；V2 图表（EVM SVG、画布）保持既有响应式策略。
- **演示账号密码提示**：按 `/api/auth/config` 的 `demo_accounts[].password` 逐账号显示（演示用户 `Demo@123456`、管理员 `Admin@123456`），不再写「密码均为 Demo@123456」。
- **数据重置**：`POST /api/demo/reset` 需登录（demo/admin），保留当前会话；E2E 结束会调用并核对干净种子（demo 2 项目、社区 2 分享、3 RUN、余额 3280）。

## 14. 最终自测记录（2026-12-26 07:51:42 – 07:55:42）

- **脚本**：`tests/_v3_e2e.js`（Playwright + Chromium 1248，真实 `http://127.0.0.1:8787`，V3 `3.0.0`，干净种子起步）。
- **结果**：**PASS 147 / FAIL 0**；console errors **0**；pageerrors **0**；network anomalies **0**；截图 **46** 张；`RESULT: ALL GREEN`（exit 0，约 4 分钟）。
- **证据**：`tests/_out_v3/e2e-report.json`；日志 `%TEMP%\zc-mock\v3e2e-run14.log`；截图 `docs/screenshots/v3-*.png`（桌面 34 + 移动 12）。
- **覆盖（13 段）**：0 重置与种子核对；1 登录/注册/验证码/微信+QQ 沙箱扫码/错误密码 401；2 社区列表/搜索/排序/Star/两栏详情/成果锚点/Fork；3 钱包沙箱下单→模拟支付→余额/流水；4 API Key 明文仅一次/打码/吊销、Provider Key、AI 设置；5 文档导入（md 上传→识别→建项→生成；txt/docx/pdf 解析；超 2MB 413）；6 AI 执行（demo）→发布→成果对照（含执行产物）；7 Bridge 任务创建/认领/回填 + MCP 展示；8 成员邀请→editor 可写→改 viewer 只读拦截→移除；9 管理后台（总览/用户禁用启用/角色/订单筛选/内容下架恢复/非管理员无权限）；10 发布选择器→私密发布→私有不可见→我的社区→编辑分享（PATCH）→撤回（DELETE）；11 V2 九视图回归 + Mermaid 5 + 画布 26 节点 + 工坊 Agent；12 移动端 390×844 全页无横向溢出；13 收尾 reset 并核对种子。
- **负向用例口径**：错误密码 401、非管理员后台 403、私有/已下架分享 403/404、被移除成员访问项目 403/404 属预期，按白名单核对后归零；其余 4xx/5xx、console error、pageerror 一律计入失败。
- **重置后核对**：demo 2 个项目（ZC-2601 拾光集市 / ZC-2602 实验室设备预约）；主项目 generated=13、fresh=13、stale=0、无 open 变更；社区公开分享 2 条；项目级 RUN 3 条（seed）；余额 3,280；curator 1 个种子 fork 项目；admin / curator 登录 200；无 E2E 残留项目/分享/密钥/订单/任务。
- **联调中修复的契约问题**：`PATCH/DELETE /api/community/showcases/{id}` 曾被 `GET` 详情分支遮蔽返回 405（`app/server.py` L536），由 Lead 修复后验证 200；`GET /api/runs` 非契约接口，统一走项目级 `/runs`；`newproject.js` 的识别统计改为 `stats.filled / stats.total_fields`（22 字段）。
- **遗留与边界**：MCP 配置与 curl 示例为静态说明（E2E 用真实 API Key 走 HTTP 认领/回填，不启动外部 MCP 进程）；管理后台范围按 Lead 确认收敛（用户 role/status、订单只读、分享下架/恢复）；提示词历史仍为只读（无回滚端点）；演示引擎不联网、不扣积分。

> **补丁说明（2026-12-26 下午）**：文档导入新增旧版 `.doc`（Word 97-2003 OLE）与魔数识别（OLE 伪装 `.docx` / ZIP 伪装 `.doc`）支持，结果卡改为双列字段卡片；解析实现 `app/legacy_doc.py`，测试 `tests/test_legacy_doc.py` 15 项。自动化总数从 477 → **492**；其余 V3/V3.1 契约不变。详见 `README.md` §14.4 / §16、`docs/API-V3.md` §2、`docs/V3-VERIFY.md` §10。
