# 智程提示词工坊 · V3 接口与模块契约

> V3 在 V2 的 13 Agent 流水线 / 画布 / 运行账本 / 工坊 Agent 之上增加：
> 账号与角色、多方式登录、文档导入建档、BYOK 与 AI 执行桥（Bridge + MCP）、
> GitHub 式社区（两栏对照 / public·private / star / fork / README）、
> 钱包充值与 API / Provider 密钥。
>
> **实现边界（诚实声明）**：微信 / QQ 扫码登录与微信 / QQ / 支付宝 / 银行卡支付
> 默认运行在 **沙箱**（可完整演示扫码与到账）；真实 OAuth 与真实商户收款需要
> 外部 appid / 商户号 / 证书，本仓库提供适配器与配置位，但**未在无凭据环境
> 验证真实交易**。平台 AI 需要 `ZC_PLATFORM_LLM_API_KEY`；不存在时平台 AI
> 不可用，用户可改用「我的模型（BYOK）」或「演示引擎」。

## 0. 约定

- 所有接口以 `/api` 开头；JSON 请求/响应；错误统一
  `{"error": {"code": "...", "message": "...", "details": {...}}}`。
- 版本：`GET /api/health` 与 `GET /api/meta` 的 `version` 为 `"3.0.0"`。
- 时间：ISO 8601 带时区（`2026-12-25T23:30:00+08:00`）。
- 金额：人民币分（`amount_cents`）；积分：`credits`，**1 元 = 100 积分**。
- 鉴权：会话 Cookie `zc_session`（HttpOnly、SameSite=Lax、Path=/、14 天）。
  登录/注册/交换响应返回 `csrf_token`；所有 Cookie 会话的写请求
  （POST/PATCH/PUT/DELETE）必须带 `X-ZC-CSRF: <csrf_token>`；GET 不需要。
  - 外部 AI 使用 `Authorization: Bearer zc_...`（平台 API Key）调用 Bridge
    接口，不需要 CSRF。
  - 公开路由（无需登录）：`GET /api/health`、`GET /api/meta`、
    `GET /api/auth/config`、`POST /api/auth/send-code`、`POST /api/auth/register`、
    `POST /api/auth/login`、`POST /api/auth/code-login`、`POST /api/auth/logout`、
    `POST /api/auth/oauth/start`、`GET /api/auth/oauth/poll`、
    `POST /api/auth/oauth/exchange`、`GET /api/auth/oauth/sandbox`、
    `POST /api/auth/oauth/sandbox/confirm`、`GET /api/auth/oauth/callback`、
    `GET /api/community/showcases`、`GET /api/community/showcases/{id}`、
    `GET /api/community/assets/{id}`、`GET /api/payments/sandbox`、
    `POST /api/payments/sandbox/confirm`、`POST /api/payments/callback/{provider}`。
    其余接口未登录返回 `401 UNAUTHENTICATED`。
- 角色：
  - 系统角色：`admin`（管理后台 + 全部项目可见）、`user`。
  - 项目角色：`owner`（创建者/管理员）、`editor`（可改档案、生成、发布、邀请？否——
    只有 owner/admin 管理成员）、`viewer`（只读）。
  - 读权限：owner / editor / viewer / admin；写权限：owner / editor / admin；
    成员管理、删除项目、删除分享：owner / admin。
- 禁用账号（`status='disabled'`）：已有会话失效；密码/验证码/OAuth 登录返回
  `403 ACCOUNT_DISABLED`。
- 分页：`page` 从 1 开始；`limit` 默认 12（社区）/ 20（其它），上限 50。

## 1. 认证 `/api/auth`

### 1.1 配置与当前用户
- `GET /api/auth/config` →
  ```
  {
    "sandbox": true,                  # 沙箱模式（验证码回显、模拟扫码、模拟支付）
    "demo_accounts": [                # 仅沙箱返回，登录页一键填充
      {"role":"demo","label":"演示用户","email":"demo@zhicheng.local","password":"Demo@123456"},
      {"role":"admin","label":"管理员","email":"admin@zhicheng.local","password":"Admin@123456"}
    ],
    "oauth_providers": [
      {"key":"wechat","label":"微信","sandbox":true,"configured":false},
      {"key":"qq","label":"QQ","sandbox":true,"configured":false}
    ],
    "payment_methods": [ {"key":"wechat","name":"微信支付","kind":"qr"}, ... ],
    "packages": [ ... ],
    "features": {"doc_intake": true, "ai_execution": true, "community": true, "billing": true}
  }
  ```
- `GET /api/auth/me`（需登录）→
  ```
  {"user": SelfUser, "csrf_token": "...", "auth": {"via":"cookie"},
   "ai": {"mode":"deterministic","platform_available":false,"has_provider_key":false}}
  ```
  `SelfUser` = `{id,name,email,phone,role,status,avatar_color,bio,credits,created_at,
  last_login_at,has_password,identities:[{"provider":"wechat","label":"微信","bound_at":"..."}]}`。
  `PublicUser`（社区作者等）= `{id,name,avatar_color,bio}`。

### 1.2 验证码、注册、登录
- `POST /api/auth/send-code` `{channel:"email"|"phone", target, purpose:"login"|"register"}` →
  `{ok:true, channel, target_masked:"138****8000", expires_in:300, delivery:"sandbox",
  dev_code:"123456"}`。沙箱必回 `dev_code`；真实通道未配置时返回 `503 DELIVERY_NOT_CONFIGURED`。
  同目标+用途 30 秒内重复发送返回 `429 CODE_TOO_FREQUENT`。
  - email 校验基本格式；phone 为 11 位中国大陆手机号（`1[3-9]\d{9}`）。
- `POST /api/auth/register` `{name, email?, phone?, password, code}` → `201 {user, csrf_token, auth}`：
  邮箱/手机二选一；`password` ≥ 8 位且含字母与数字；`code` 为对应通道 `purpose=register` 的验证码；
  已存在 → `409 ACCOUNT_EXISTS`；校验失败 `422 VALIDATION_FAILED`。
- `POST /api/auth/login` `{account, password}`（account 可为邮箱或手机）→ `{user, csrf_token, auth}`；
  失败统一 `401 INVALID_CREDENTIALS`；无密码账号（纯扫码用户）同样返回该错误。
- `POST /api/auth/code-login` `{channel, target, code}` → `{user, csrf_token, auth, created:bool}`；
  验证码正确但用户不存在时自动创建用户（名字 `用户` + 手机/邮箱后 4 位；`password_hash=''`）。
  验证码错误/过期/已用 → `401 CODE_INVALID`。
- `POST /api/auth/logout` → `{ok:true}`（清除 Cookie、删除会话）。
- `PATCH /api/auth/me` `{name?, bio?, avatar_color?}` → `{user}`；name 2–24 字；bio ≤ 120；
  avatar_color 从固定色板 `["#C4472D","#1F5F55","#7A5C2E","#4A5D7A","#8A5A7A","#3E6B48"]`。
- `GET /api/auth/sessions` → `{items:[{id,current,created_at,last_seen_at,expires_at,user_agent}]}`；
  `DELETE /api/auth/sessions/{id}` 注销指定会话（不能删当前？允许）。

### 1.3 微信 / QQ 扫码登录
- `POST /api/auth/oauth/start` `{provider:"wechat"|"qq"}` →
  ```
  {"state":"...", "provider":"wechat", "mode":"qr", "sandbox":true,
   "qr_svg":"data:image/svg+xml;base64,...",   # 前端 <img src> 即可
   "qr_payload":"http://127.0.0.1:8787/api/auth/oauth/sandbox?state=...",
   "authorize_url":"...",                       # 真实模式为微信/QQ 授权地址；沙箱同 qr_payload
   "poll_after_ms":1500, "expires_in":300,
   "demo_identity":{"nickname":"微信用户·拾光","avatar_color":"#3E6B48"}}
  ```
  - 沙箱：`qr_payload` 指向本地模拟确认页，手机扫码可打开；前端另有「模拟扫码确认」按钮。
  - 真实模式：若配置 `ZC_WECHAT_APPID/SECRET`、`ZC_QQ_APPID/SECRET` 则 `sandbox=false`，
    `qr_payload`/`authorize_url` 为 provider 授权页；回调 `/api/auth/oauth/callback`。
- `GET /api/auth/oauth/poll?state=...` → `{status:"pending"|"confirmed"|"expired", provider}`（公开）。
- `POST /api/auth/oauth/sandbox/confirm` `{state}`（沙箱公开）→ `{ok:true, status:"confirmed"}`；
  等价于「手机已扫码确认」。`GET /api/auth/oauth/sandbox?state=...` 返回一个可点的 HTML 页，
  点击后完成确认并提示回到电脑。
- `POST /api/auth/oauth/exchange` `{state}` → `{user, csrf_token, auth}`；仅 confirmed 可换；
  一次性消费；未确认 `409 OAUTH_PENDING`；过期 `410 OAUTH_EXPIRED`。
- 沙箱身份：`wechat` → 微信用户·拾光；`qq` → QQ用户·阿程；首次自动建号并送 500 积分
  （流水标题「新用户 · 扫码礼」）；可按 provider 绑定到已登录账号？V3 不做绑定，仅登录。
- 真实模式说明：适配器负责 `authorize_url` 与 `callback`（code→token→openid/昵称/头像）；
  需公网回调地址 `ZC_OAUTH_REDIRECT_BASE`。未配置时 `configured=false`、走沙箱。

## 2. 项目权限、成员与文档导入

- `GET /api/projects` → `{items:[ProjectSummary]}`：仅返回当前用户可读的项目
  （owner/editor/viewer；admin 全部）。`ProjectSummary` 在 V2 字段上增加：
  `owner:{id,name,avatar_color}`, `role:"owner"|"editor"|"viewer"|"admin"`,
  `forked_from:{showcase_id,title,author_name}|null`, `published:{showcase_id,visibility}|null`。
- `POST /api/projects` `{data, settings}` → `201 ProjectDetail`；`owner = 当前用户`。
- `GET /api/projects/{id}`：读权限；`PATCH`：写权限；`DELETE`：owner/admin。
  `ProjectDetail` 在 V2 结构上增加 `owner`, `role`, `members_count`,
  `forked_from`, `published`。
- `POST /api/intake/analyze` `{filename, content_b64}`（需登录）→
  ```
  {"filename":"需求说明.md", "format":"md", "stats":{"chars":1234,"words":320,"lines":45,"sections":4,"filled":9,"total_fields":22},
   "fields": {"name":"...","tagline":"...","project_type":"课程设计","course_track":"...",
              "background":"...","scope_modules":"...","target_users":"...",
              "tech_stack":"...","duration_weeks":12,"team_size":4,"budget":6400,
              "raw_notes":""},
   "detected":[{"field":"name","label":"项目名称","value":"...","source":"一级标题","display":"..."}],
   "missing":[{"field":"budget","label":"预算 BAC（元）"}],
   "warnings":["..."], "summary":"从《...》识别 9/22 个字段，可继续编辑后创建。"}
  ```
  - 支持 `.md`/`.txt`/`.csv`/`.tsv`（UTF-8/GBK）、`.docx`（标准库解包解析）、
    `.doc`（Word 97-2003 OLE，纯 Python 解析，无需 Word/WPS/LibreOffice）、`.pdf`
    （pypdf，环境无该库时 `422 UNSUPPORTED_FORMAT` 并提示改用 DOCX/TXT/MD）。原始文件 ≤ 2 MB。
  - 按魔数而非扩展名识别真实格式：OLE 冒充 `.docx` 时按 `.doc` 解析并在 `warnings` 提示；
    ZIP 冒充 `.doc` 时按 `.docx` 解析并提示；RTF 或损坏 OLE 返回 `422 UNSUPPORTED_FORMAT` /
    `422 INTAKE_FAILED`，错误信息给出“请另存为标准 .docx 或 .txt”的指引。
  - `.doc` 解析保留正文、表格行（`标签 | 值`）、段落与换行；开题报告里的“论文题目 / 课题名称”
    表格、选题复选框行、进度日期范围也能用于字段抽取（进度安排无“共 N 周”时按起止年月估算
    `planned_weeks` 并给出 warning）。
  - 只做本地规则抽取，不调用外部模型；识别结果由用户核对后再创建项目。
- 成员（owner/admin 可管理；成员可读）：
  - `GET /api/projects/{id}/members` → `{owner:PublicUser, members:[{user:PublicUser,role,created_at}], my_role, can_manage}`
  - `POST /api/projects/{id}/members` `{email|phone|user_id, role:"editor"|"viewer"}` → `201 {member}`；
    用户不存在 `404 USER_NOT_FOUND`；重复 `409 ALREADY_MEMBER`；不能加 owner `422`。
  - `PATCH /api/projects/{id}/members/{user_id}` `{role}` → `{member}`
  - `DELETE /api/projects/{id}/members/{user_id}` → `{ok:true}`

## 3. 社区 `/api/community`

一个项目至多一个分享（1:1，`showcases.project_id UNIQUE`）。发布时把当前 13/5 条提示词、
项目脱敏快照、README 与选定执行结果固化为快照；之后项目继续迭代不影响已发布快照，
重新 `publish` 才刷新（并更新 `updated_at`）。`private` 仅自己（与 admin）可见。
`status`: `published`（正常）/ `hidden`（管理员下架，仅 owner 与 admin 可见；不可 fork/star）。

- 卡片 `ShowcaseCard`：
  ```
  {"id":"sc_...", "title":"拾光集市 · 校园二手交易平台", "tagline":"...",
   "tags":["校园","二手交易","课程设计"], "cover_seed":"3f9a",
   "author":PublicUser, "visibility":"public"|"private", "status":"published"|"hidden",
   "stars":12, "forks":2, "prompt_count":13, "artifact_count":2,
   "readme_excerpt":"...", "project_code":"ZC-2601",
   "source_showcase": {"id":"sc_...","title":"...","author_name":"..."}|null,
   "starred":false, "is_mine":false, "forked":false,
   "created_at":"...", "updated_at":"...", "published_at":"..."}
  ```
- `GET /api/community/showcases?q=&tag=&sort=stars|recent|forks&page=1&limit=12&mine=0|1&visibility=`
  → `{items:[ShowcaseCard], total, page, limit, tags:[{tag,count}], mine:bool}`。
  - 默认只返回 `status=published AND visibility=public`；`mine=1` 需登录，返回自己的全部
    （含 private/hidden），可加 `visibility` 过滤。搜索覆盖标题、简介、标签、README、作者名。
- `GET /api/community/showcases/{id}` → `ShowcaseDetail`：卡片字段 + `readme` +
  `prompts:[{agent_key, agent_name, glyph, stage, stage_label, title, text, detail,
  tokens, version, quality, source, created_at}]`（按流水线顺序）+
  `artifacts:[{id, kind:"execution"|"text"|"link"|"asset", title, agent_key, provider,
  model, content, url, filename, mime, size, created_at}]` +
  `project_snapshot:{code,name,tagline,project_type,tech_stack,duration_weeks,stage}` +
  `forked_from_project_id`（当前用户已 fork 的项目 id）与 `can_edit`。
  - 非公开且非 owner/admin → `404 SHOWCASE_NOT_FOUND`（不泄露存在性）。
- `POST /api/projects/{id}/publish`（写权限）`{visibility:"public"|"private", title?, tagline?,
  tags?:[str], readme?, artifact_execution_ids?:[exec_id]}` → `201 {showcase: ShowcaseCard}`：
  - upsert 当前项目的分享；`title` 默认项目名；`readme` 缺省时自动生成（项目简介、五阶段、
    提示词清单、技术栈、成果说明）；`tags` ≤ 5 个、每个 ≤ 12 字；`artifact_execution_ids`
    必须属于该项目且已完成；会替换既有 `kind=execution` 产物（text/link/asset 保留）。
  - 直接 `visibility:"public"` 即发布；`private` 为仅自己可见草稿/私藏。
- `PATCH /api/community/showcases/{id}`（owner/admin）`{visibility?, title?, tagline?, tags?, readme?}` → `{showcase}`；
  `POST /api/community/showcases/{id}/refresh`（owner/admin）→ 重新快照当前项目提示词与 README（若 README 为自动生成）→ `{showcase}`。
- `DELETE /api/community/showcases/{id}`（owner/admin）→ `{ok:true}`（取消分享，不影响项目）。
- `POST /api/community/showcases/{id}/star`（登录）→ `{starred:true, stars}`；幂等。
  `DELETE .../star` → `{starred:false, stars}`；幂等。hidden 不可 star（404/409）。
- `POST /api/community/showcases/{id}/fork`（登录）→ `201 {project:{id,code,name}, showcase_id, already:false}`；
  已 fork 过返回 `200 {..., already:true}`（不重复创建）；不能 fork 私有/下架/自己的分享
  （`422 CANNOT_FORK`，自己的公开分享允许 fork？**不允许**，返回 `422 CANNOT_FORK`）；
  新项目：owner=当前用户、`forked_from` 指向来源、完整复制快照提示词（版本从 1 开始，
  `generation_meta.source='fork'`）、数据为脱敏快照、无变更历史/反馈/运行记录；`source_showcase_id`。
- 产物：
  - `POST /api/community/showcases/{id}/artifacts`（owner/admin）`{kind, title, content?, execution_id?, url?, asset_id?}` →
    `201 {artifact}`；`text`：content ≤ 20000；`execution`：execution 必须属于该项目且 done，
    固化 output/provider/model/agent_key；`link`：http(s) URL；`asset`：先上传资产；总数 ≤ 12。
  - `DELETE /api/community/artifacts/{id}`（owner/admin）→ `{ok:true}`。
  - `POST /api/community/showcases/{id}/assets`（owner/admin）`{filename, mime, data_b64}` →
    `201 {asset:{id,filename,mime,size,url:"/api/community/assets/{id}"}}`；
    解码后 ≤ 6 MB；仅允许 png/jpg/jpeg/webp/gif/pdf/zip/md/txt/mmd/drawio；≤ 8 个。
  - `GET /api/community/assets/{id}`：公开分享可匿名下载；私有仅 owner/admin。图片/PDF 可
    inline，其余 `Content-Disposition: attachment`；返回 `X-Content-Type-Options: nosniff`。
- 管理：`GET /api/admin/showcases?status=&q=` → `{items:[...含 owner 信息], total}`；
  `PATCH /api/admin/showcases/{id}` `{status:"published"|"hidden"}` → `{showcase}`（下架/恢复）。

## 4. 钱包、支付、密钥与 AI 设置

### 4.1 套餐与支付方式（`GET /api/wallet` 内返回）
- 积分：**1 元 = 100 积分**。
- `packages`：`[{id:"p_start",name:"起步包",price_cents:1000,credits:1000,bonus:0},
  {id:"p_pro",name:"进阶包",price_cents:3000,credits:3000,bonus:200,tag:"最受欢迎"},
  {id:"p_studio",name:"工作室包",price_cents:5000,credits:5000,bonus:500},
  {id:"p_team",name:"团队包",price_cents:10000,credits:10000,bonus:1500,tag:"最划算"}]`
  （`credits` 为到账总数，含赠送 `bonus`）。
- `methods`：微信支付 `wechat`、QQ 钱包 `qq`、支付宝 `alipay`（均为 `kind:"qr"`）与
  银行卡 `bank`（`kind:"bank"`，返回演示收款信息）；全部默认沙箱。
- `GET /api/wallet`（登录）→ `{balance, packages, methods, sandbox, recent_transactions:[...], recent_orders:[...]}`。
- `POST /api/wallet/orders` `{package_id, method}` → `201 {order}`：
  `order = {id:"ord_...", package_id, title, amount_cents, credits, method, status:"pending",
  qr_svg?, qr_payload?, pay_hint, bank?, sandbox, created_at, expires_at, paid_at?, provider_txn?}`；
  `qr_payload` 为沙箱支付页 URL 或真实预下单码串；二维码用 `qr_svg`（data URI）。
  有效期 30 分钟。
- `GET /api/wallet/orders/{id}`（owner/admin）→ `{order}`（前端轮询）。
- `POST /api/wallet/orders/{id}/cancel`（owner）→ `{order}`（仅 pending）。
- 沙箱确认（公开，仅 `ZC_PAY_SANDBOX=1`）：`POST /api/payments/sandbox/confirm` `{order_id}` →
  `{ok:true, order, balance}`；幂等（已支付直接返回当前状态）；过期/取消 → `409 ORDER_NOT_PAYABLE`。
  `GET /api/payments/sandbox?order_id=...` 返回可点的 HTML 支付确认页（手机扫码用）。
- 生产回调占位：`POST /api/payments/callback/{provider}`（微信/QQ/支付宝/银行）→ 校验签名后
  入账；未配置商户/证书时返回 `501 PAYMENT_NOT_CONFIGURED`。沙箱下拒绝回调。
- 记账：`credit_transactions`：`{id, kind:"recharge"|"consume"|"refund"|"grant", amount,
  balance_after, title, ref_type, ref_id, created_at}`。
- `GET /api/wallet/transactions?limit=30` → `{items, total}`。

### 4.2 平台 API Key（外部 AI / Bridge / MCP）
- `GET /api/account/api-keys` → `{items:[{id,name,prefix,key_hint,scopes,created_at,last_used_at,revoked_at}]}`。
- `POST /api/account/api-keys` `{name?, scopes?:"read,run"}` → `201 {key:{...}, secret:"zc_<32hex>"}`；
  `secret` **仅此一次返回**；库里只存 SHA-256 哈希与 `key_hint`（如 `zc_a1b2…9f3c`）。
- `DELETE /api/account/api-keys/{id}` → `{ok:true}`（吊销，保留记录）。
- `scopes`：`read`（列项目/读提示词/查执行/看任务）、`run`（创建任务/认领/提交结果/创建执行）。
  默认 `read,run`。每个用户 ≤ 10 个活跃 Key。
- 鉴权：`Authorization: Bearer zc_...`；无效/吊销/用户禁用 → `401 UNAUTHENTICATED`。

### 4.3 Provider Key（导入你的模型）
- `GET /api/account/provider-keys` → `{items:[{id,provider,label,base_url,model,key_hint,
  status,created_at,last_used_at}], providers:[{key,label,default_base_url,models,doc_url}]}`。
- `POST /api/account/provider-keys` `{provider:"deepseek"|"openai"|"moonshot"|"qwen"|"custom",
  api_key, label?, base_url?, model?}` → `201 {provider_key}`；密钥用 `secure.encrypt_secret`
  加密存储，任何接口/日志不回显明文；`key_hint` 只留前 6 后 4。`custom` 必须给
  `base_url`（http/https）与 `model`；每个用户 ≤ 8 个。
- `PATCH /api/account/provider-keys/{id}` `{label?, model?, base_url?, api_key?}`；
  `DELETE /api/account/provider-keys/{id}` → `{ok:true}`（删除并清理默认引用）。
- 默认模型：deepseek `deepseek-chat`；openai `gpt-4o-mini`；moonshot `moonshot-v1-8k`；
  qwen `qwen-plus`。
- `GET /api/account/ai-settings` → `{mode:"deterministic"|"byok", provider_key_id:"",
  platform_available:bool, generation_modes:[...], note}`。
  `PATCH /api/account/ai-settings` `{mode, provider_key_id?}`：`byok` 时必须有可用 provider
  key，否则 `422 PROVIDER_KEY_REQUIRED`；保存到 `users.settings` JSON。
  `mode=byok` 时流水线生成会用**用户自己的 Token 调模型润色提示词**（失败/校验不通过
  自动回退本地规则引擎，不扣积分）；`deterministic` 为默认，不调用任何模型。

### 4.4 AI 执行与执行记录
- `POST /api/projects/{id}/executions`（写权限）`{agent_key, instruction?, source?:"auto"|"byok"|"platform"|"demo", provider_key_id?, model?}` →
  `202 {execution}`；异步执行。
  - 来源解析：显式指定优先；`auto`：`provider_key_id` → byok；用户 `ai_mode=byok` 且有 key → byok；
    平台 key 可用 → platform；否则 demo。`platform` 需 `ZC_PLATFORM_LLM_API_KEY`，否则
    `503 PLATFORM_AI_NOT_CONFIGURED`；`byok` 无 key → `422 PROVIDER_KEY_REQUIRED`。
  - 计费：`byok`、`demo` 免费；`platform` 按 token：`credits = max(1, ceil((in + 2*out)/1000))`
    （1 积分/千输入 token + 2 积分/千输出 token，向上取整，最低 1）；开始前余额须 ≥ 1，
    否则 `402 INSUFFICIENT_CREDITS`；成功后扣费（不足部分按余额封顶，流水备注）。
  - 提示词取当前版本；不存在 `404 PROMPT_NOT_FOUND`；`instruction` ≤ 1000 字。
  - `execution = {id:"exe_...", project_id, agent_key, agent_name, prompt_version,
    instruction, provider, model, source, status:"queued"|"running"|"done"|"failed",
    output, error, input_tokens, output_tokens, credits, created_at, started_at,
    finished_at, duration_ms, prompt_chars}`。
- `GET /api/projects/{id}/executions?agent_key=&limit=20`（读权限）→ `{items:[execution（不含 output 全文，output_excerpt）], total}`。
- `GET /api/executions/{id}`（读权限：owner/成员/admin）→ `{execution}`（含 output 全文）。
- `DELETE /api/executions/{id}`（owner/editor）→ `{ok:true}`。
- `demo` 引擎：本地直接生成结构化示例交付物，明确标注「演示引擎 · 未调用真实模型」；
  不联网、不扣费。

### 4.5 Bridge API（外部 AI 拉取并回填）
- 需登录或 API Key；状态：`pending`（待认领）→ `claimed`（已认领）→ `done`/`failed`；
  `expired`（超过 24h 未认领/未完成，读时判定）。用户/Key 仅能操作可访问项目（owner/成员；admin 全部）。
- `POST /api/ai/tasks` `{project_id, agent_key, instruction?}` → `201 {task}`（含 `id`,
  `status`, `prompt_excerpt`, `prompt_chars`, `agent_name`, `project_name`, `prompt_version`,
  `created_at`, `expires_at`, `mcp` 提示）——`prompt_text` 在认领时返回。
- `GET /api/ai/tasks?status=&project_id=&limit=50` → `{items:[task（不含 prompt_text）], total}`。
- `GET /api/ai/tasks/{id}` → `{task}`（`status` 为 `pending|claimed|done|failed|expired`；
  含 `prompt_text`、`output`/`error`、`execution_id`；仅 owner/成员/admin 或对应 API Key）。
- `POST /api/ai/tasks/{id}/claim` → `{task}`：原子认领；`pending→claimed`；已被认领
  `409 TASK_ALREADY_CLAIMED`；过期 `410 TASK_EXPIRED`；已结束 `409 TASK_CLOSED`。
  认领后返回 `prompt_text` 与 `instruction`。
- `POST /api/ai/tasks/{id}/result` `{output, status:"done"|"failed", error?, model?}` →
  `{task, execution}`：仅 pending/claimed 可提交（`409 TASK_CLOSED` 若已结束；owner/admin 或
  对应 API Key 可提交）；`output` ≤ 50,000 字；生成一条 `ai_executions`（`source:"bridge"`,
  `provider:"external"`, `model:"external-ai"` 或传入值）并关联 `task.execution_id`，
  可用于社区发布；`status=failed` 时只记错误。
- 外部 AI 也可直接通过 `POST /api/projects/{id}/executions` 触发服务端执行（需 `run` scope）。
- MCP：`tools/mcp_server.py`（stdio，零第三方依赖）暴露 `zc_list_projects`、`zc_get_prompt`、
  `zc_create_task`、`zc_list_tasks`、`zc_claim_task`、`zc_submit_result`、`zc_get_execution`；
  环境变量 `ZC_BASE_URL`（默认 `http://127.0.0.1:8787`）、`ZC_API_KEY`。配置示例见 README。

### 4.6 管理后台 `/api/admin`（仅 `admin`）
- `GET /api/admin/overview` → `{users, active_users, projects, showcases, published_showcases,
  orders, paid_orders, revenue_cents, credits_outstanding, executions, recent_users:[...],
  recent_orders:[...]}`。
- `GET /api/admin/users?q=` → `{items:[{...SelfUser, project_count, last_login_at}], total}`；
  `PATCH /api/admin/users/{id}` `{role?:"user"|"admin", status?:"active"|"disabled"}` →
  `{user}`；禁止修改自己的 role/status；至少保留 1 个 active admin；禁用时注销该用户全部会话。
- `GET /api/admin/orders?status=` → `{items:[{...order, user:{id,name,email}}], total, revenue_cents}`。
- `GET /api/admin/showcases?status=&q=` / `PATCH /api/admin/showcases/{id}`（见 §3）。

### 4.11 V3.1 缓存字段（`meta.cache` / `project.cache` / `prompt.cache`）
- `GET /api/meta` 与 `GET /api/health` 增加 `features.prompt_cache: true`；`meta.cache`：
  `{layout:"zc-cache-v1", heading, marker, notice, savings_note, shared_fields:[...7 字段], shared_field_labels:[...], agents:[{key,id,name}]}`。
  其中 `meta.cache.notice` 为全局口径，项目级 `project.cache.notice` 会按当前 project 给出同样口径的说明。
- `GET /api/projects/{id}` 增加顶层 `cache`：
  - `key`（如 `zc1:ZC-2601:bbfa82e76f`）、`prefix_hash`、`prefix_tokens`、`prefix_chars`、`layout`、`detail`、`active`、`cacheable`；
  - `aligned` / `prompts_ready` / `agents`（13）、`total_tokens`、`saved_tokens`、`saved_ratio`、`prefix_share`、`shared_fields`；
  - `expected`：当前项目共享字段渲染出的期望前缀 `{key, prefix_hash, prefix_tokens, prefix_chars}`（`prefix_chars` 为前缀实际字符数）；
  - `prompts`：逐 Agent 的 `{agent_key, agent_id, agent_name, generated, key, prefix_hash, prefix_tokens, prefix_chars, matches, stale, version}`；
  - `notice`：共享字段/脱敏摘要变化换新键；切换档位只重算正文，共享前缀继续复用。
- 每条 `prompt`（`stages[*].agents[*].prompt`）增加 `cache`：`{key, prefix_hash, prefix_tokens, prefix_chars, layout, aligned, expected_key}`（`aligned=false` 表示旧版式或键不一致，前端显示“待对齐/建议重新生成”）；`generation_meta.cache` 保存同一份生成时快照。
- 显示口径：`saved_tokens = prefix_tokens × (aligned - 1)`（第 2 条起才可省）；`prefix_share = prefix_tokens × aligned / total_tokens`；`aligned` 仅统计文首 `ZC-CACHE` 标记且 `key == expected.key` 的提示词；估算 token 与真实 tokenizer 存在偏差，详见 `docs/CACHE.md`。

### 4.12 V3.1 缓存 × AI 执行、Bridge 与计费
- `execution` 增加缓存字段：`cached_tokens`、`cache_hit`、`cache_hit_rate`（`cached_tokens/prompt_tokens` 或估算比值）、`cache_savings_credits`（理论节省积分）；demo 引擎按真实前缀标记模拟命中（`credits=0`），BYOK/demo 不扣积分。
- `POST /api/projects/{id}/executions` 与 `POST /api/ai/tasks` 认领/提交结果时，`usage` 支持缓存字段：
  DeepSeek `prompt_cache_hit_tokens`、OpenAI `prompt_tokens_details.cached_tokens`、通用 `cached_tokens` / `cache_read_input_tokens`；`cached_tokens` 上限为 prompt tokens。
- 平台积分计费：普通输入 1 积分/千 token、输出 2 积分/千 token、最低 1 积分；**缓存命中输入按 10% 计费**（`credits=max(1, ceil((uncached + 0.1×cached + 2×output)/1000))`），记录 `credits` 为实际扣费；BYOK 与 demo 不扣分，仅记录缓存命中。理论节省 `cache_savings_credits` 只作展示，不冲正已扣积分。
- Bridge：`GET /api/ai/tasks`、`claim`、`submit` 的 `task.execution` 与 `GET /api/executions/{id}` 均返回同一组缓存字段；MCP 7 工具透传 `usage`。

## 5. 种子数据（V3 演示）

账号（沙箱，均在 `GET /api/auth/config` 可见）：
- 管理员 `admin@zhicheng.local` / `Admin@123456`（课程助教），角色 admin，500 积分。
- 演示用户 `demo@zhicheng.local` / `Demo@123456`（林同学），角色 user，3280 积分；
  拥有主项目 `p_demo_main`（ZC-2601，拾光集市，13 条已落笔，2 次变更全闭环，3 条运行）
  与次项目 `p_demo_lab`（ZC-2602，实验室设备预约，5 条已落笔，A11–A13 待上游）。
- 社区互动用户 `zhouyu@example.edu` / `Demo@123456`（周屿），角色 user，200 积分。
- 扫码演示：微信 →「微信用户·拾光」，QQ →「QQ用户·阿程」（首次扫码建号 +500 积分）。
- 社区种子：2 个公开分享，均由 demo 发布——拾光集市（13 条提示词、2 条成果节选、
  README 1208 字）与实验室设备预约系统（5 条提示词，自动 README）；无私有分享。
  周屿 + admin 给拾光集市 star（2），周屿给实验室 star（1）；周屿 fork 拾光集市
  （复制项目 ZC-2603，带 `forked_from`）；无 execution 产物、无附件。
- 钱包种子：demo 已支付订单 `ord_seed_demo`（进阶包 p_pro，微信 ¥30 → 3000 积分 + 200 赠送），
  另含注册礼 200、使用消耗 −120，净余额 3280；无待支付订单。
- Bridge / 执行种子：无预置任务与执行记录；要演示 Bridge/MCP，先用 demo 生成一条 API Key，
  再 `POST /api/ai/tasks` 建任务。
- 种子 API Key：不预置（无明文 Key 入库）；Provider Key 亦不预置。
- 重置：`POST /api/demo/reset` 需登录（demo/admin），重置后回到上述状态（保留登录会话与
  账号，不删除当前用户；重建所有用户/projects/showcases/orders/executions/keys/tasks）。

### 5.6 缓存种子（V3.1）
- 种子生成时已用 V3.1 版式（`zc-cache-v1`），`POST /api/demo/reset` 也会按 V3.1 重新生成全部提示词。
- 主项目 ZC-2601：`key=zc1:ZC-2601:bbfa82e76f`，`prefix_tokens=1181`、`prefix_chars=1480`、`aligned=13/13`、`total_tokens=60732`、`saved_tokens=14172`（23.34%）、`prefix_share=25.28%`；单条 4,246–4,930（A01 4893、A02 4893、A03 4892、A04 4792、A05 4890、A06 4390、A07 4492、A08 4246、A09 4404、A10 4690、A11 4651、A12 4569、A13 4930）。
- 次项目 ZC-2602：`key=zc1:ZC-2602:…`、`prefix_tokens=1126`、`aligned=5/5`、`total_tokens=23266`、`saved_tokens=4504`（19.36%）；A06 待生成、A07–A13 待上游。
- 种子 CHG-0002 影响 13 项的最终版本为 A01/A02 v2、A03–A13 v3；缓存键在变更重算后保持不变，全部对齐。

## 6. 前端路由与页面（详见 `docs/V3-BRIEF.md`）

- `#/login`（未登录时全屏；不进入导航）
- `#/overview`, `#/canvas`, `#/pipeline`, `#/diagrams`, `#/evm`, `#/changes`,
  `#/feedback`, `#/runs`, `#/profile`（V2 保留，全部需登录 + CSRF）
- `#/community`、`#/community/{id}`
- `#/account`（钱包充值 / API Key / 模型 Key / AI 设置 / 执行记录）
- `#/admin`（仅 admin）

## 7. 模块契约（内部实现，供并行开发对接）

新增文件：`app/secure.py`、`app/rbac.py`、`app/auth.py`、`app/qr.py`、`app/vendor/qrcode/`、
`app/billing.py`、`app/llm.py`、`app/community.py`、`app/intake.py`、`app/legacy_doc.py`、`app/executor.py`、
`tools/mcp_server.py`。

> 2026-12-26 下午补丁：`intake.py` 增加旧版 `.doc`（OLE）与魔数识别，解析实现位于 `app/legacy_doc.py`；`legacy_doc.py` 仅被 `intake.py` 调用，无独立 HTTP 路由。下表为主要函数（`store` 为 `app.store.Store`；模块可直接用
`store._conn` / `store._lock` 访问自己的表；表结构在 `app/store.py` 的 `SCHEMA` 中）：

| 模块 | 函数（签名要点） |
|---|---|
| `secure.py`（lead） | `hash_password(pw)->str`, `verify_password(pw, stored)->bool`, `encrypt_secret(s)->str`, `decrypt_secret(t)->str`, `hash_token(s)->str`, `mask_secret(s)->str`, `new_secret(prefix)->str`, `random_code()->str`, `mask_email(s)`, `mask_phone(s)` |
| `rbac.py`（lead） | `is_admin(user)`, `project_role(store, pid, user)->str|None`, `require_project(store, pid, user, need="read")->project`, `scopes_allow(user, scope)->bool`, `require_scope(user, scope)` |
| `auth.py`（v3-auth） | `get_user(store, uid)`, `find_user(store, account)`, `public_user(u)`, `self_user(store,u)`, `ensure_oauth_demo_users(store)`, `request_code(store, channel, target, purpose)->dict`, `register_user(store, body)->user`, `login_password(store, account, password)->user`, `login_code(store, channel, target, code)->(user, created)`, `create_session(store, uid, ua="")->{token,csrf,session_id,expires_at}`, `get_session(store, token)->{user,csrf,session_id}|None`, `delete_session(store, token)`, `oauth_start(store, provider, base_url="")->dict`, `oauth_poll(store, state)`, `oauth_sandbox_confirm(store, state)`, `oauth_exchange(store, state)->{user, session}`, `oauth_callback(store, provider, code, state, base_url)`, `admin_list_users(store, q="")`, `admin_update_user(store, target_id, patch, actor)->user`, `admin_overview_users(store)` |
| `billing.py`（v3-commerce） | `config()`, `wallet(store, uid)->dict`, `create_order(store, uid, package_id, method, base_url)->order`, `get_order(store, oid, uid=None, admin=False)`, `list_orders(store, uid=None, status=None, admin=False)`, `confirm_order_paid(store, oid, provider="sandbox", txn="")->{order,balance,transaction}`, `cancel_order(store, oid, uid)`, `transactions(store, uid, limit=30)`, `charge_usage(store, uid, credits, title, ref_type, ref_id, allow_partial=False)->dict`, `credit_usage_for_tokens(usage)->int`, `create_api_key(store, uid, name, scopes)`, `list_api_keys(store, uid)`, `revoke_api_key(store, uid, key_id)`, `authenticate_api_key(store, token)->user|None`, `list_provider_keys(store, uid)`, `add_provider_key(store, uid, body)`, `update_provider_key(store, uid, kid, body)`, `delete_provider_key(store, uid, kid)`, `get_provider_credential(store, uid, key_id=None)->dict`, `get_ai_settings(store, uid)->dict`, `set_ai_settings(store, uid, body)->dict`, `admin_orders(store, status=None)`, `admin_stats(store)` |
| `llm.py`（v3-commerce） | `PROVIDERS`, `chat(credential, messages, *, temperature=0.3, max_tokens=2000, timeout=60)->{content, usage, provider, model, elapsed_ms}`, `resolve_generation_credential(store, uid)->dict|None`, `credential_for_user(store, uid, source, provider_key_id=None)->dict`, `demo_credential()`, `platform_credential()->dict|None`, `platform_available()->bool`；`credential` 形如 `{provider, base_url, model, api_key, source:"byok"|"platform"|"demo", billing:bool, provider_key_id?}`；demo 输出必须明确标注未调用真实模型 |
| `community.py`（v3-community） | `publish(store, uid, pid, body)->showcase`, `list_showcases(store, viewer=None, q="", tag="", sort="stars", page=1, limit=12, mine=False, visibility=None)->dict`, `get_showcase(store, sid, viewer=None)->detail`, `update_showcase(store, uid, sid, body)`, `refresh_showcase(store, uid, sid)`, `delete_showcase(store, uid, sid)`, `star(store, uid, sid)`, `unstar(store, uid, sid)`, `fork(store, uid, sid)->dict`, `add_artifact(store, uid, sid, body)`, `delete_artifact(store, uid, aid)`, `upload_asset(store, uid, sid, body)->asset`, `get_asset(store, aid, viewer=None)->{asset, path}`, `admin_list_showcases(store, status=None, q="")`, `admin_set_status(store, sid, status)`, `generate_readme(project)->str` |
| `intake.py`（v3-intake-exec） | `analyze(filename, raw: bytes)->dict`（纯函数；返回 §2 的 `filename/format/stats/fields/detected/missing/warnings/summary`），`extract_text(filename, raw)->{text, format, warnings}`；可选 `apply_to_project` 不需要 |
| `legacy_doc.py`（2026-12-26 补丁） | `is_ole(raw)`, `is_zip(raw)`, `extract_doc_text(raw)->str`（Word 97-2003 OLE：CFB/FIB/片段表/表格行），异常 `LegacyDocError`；由 `intake.extract_text` 按魔数调用 |
| `executor.py`（v3-intake-exec） | `create_execution(store, user, pid, body, *, async_run=True)->execution`, `run_execution(store, execution_id)`, `get_execution(store, eid, user)->execution`, `list_executions(store, user, pid, agent_key=None, limit=20)->dict`, `delete_execution(store, user, eid)`, `create_task(store, user, body)->task`, `list_tasks(store, user, status=None, project_id=None, limit=50)->dict`, `get_task(store, user, tid)->task`, `claim_task(store, user, tid)->task`, `submit_task_result(store, user, tid, body)->{task, execution}`, `mcp_config(base_url)->dict` |
| `tools/mcp_server.py`（v3-intake-exec） | stdio JSON-RPC：`initialize`、`notifications/initialized`、`tools/list`、`tools/call`；7 个工具（§4.5）；环境 `ZC_BASE_URL`、`ZC_API_KEY` |
| 修改（lead） | `store.py`（V3 表 + 迁移 + 成员/归属方法）、`orchestrator.py`（`create_project(..., user_id=, forked_from=)`；BYOK 润色接线）、`ai.py`（`polish(..., credential=None)`）、`presenter.py`（owner/role/published、meta V3 导航、V3 字段）、`server.py`（鉴权中间件 + 全部新路由）、`seed.py`（V3 种子）、`run.py`、旧测试登录适配 |

`auth` / `billing` / `community` / `executor` 的内部错误统一用 `errors.ApiError(code, message, status, details)`；
中文消息直接面向用户。禁止在日志/响应/异常中输出明文密码、验证码、Cookie、API Key、
Provider Key 或 LLM 请求体。

## 8. 兼容与验收

- V2 的 109 个测试全部保留并通过（旧 HTTP 测试补登录 Cookie/CSRF；核心测试不受影响）。
- 新增测试：`test_v3_auth.py`、`test_v3_billing.py`、`test_v3_community.py`、
  `test_v3_intake.py`、`test_legacy_doc.py`（2026-12-26 `.doc` 补丁，15 项）、`test_v3_exec.py`、独立 HTTP 冒烟 `tests/_v3_smoke.py`（lead 写/整合）、
  `test_v3_e2e.py` 或浏览器脚本（QA）。
- 在线验收：登录 → 社区浏览/star/fork → 文档导入建项 → 流水线 BYOK/演示执行 →
  发布公开/私有 → 钱包充值（沙箱）→ API Key → MCP/Bridge 认领与回填 → 管理后台。
- 界面无 pageerror / console error / 失败请求；1440 与 390 宽度可用。
