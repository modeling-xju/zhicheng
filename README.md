# 智程提示词工坊

> **把「用 AI 做项目」的固定流程，变成一次填档案、十三道工序、一套可交付提示词；V3 再往前一步：有账号、有社区、有钱包、能让你的 AI 直接接活；V3.1 让 13 条提示词共用一段可被模型缓存的前缀；V3.2 用真实端到端验收把 13 条提示词修到「真的贴合项目、全部不超预算」；V3.2 追加用真实 DeepSeek 模型驱动这 13 条提示词生成了一套可运行项目，并用真实产物反查提示词与工坊。**
> 软件工程 × 项目管理双标准 · 13 个专属 Agent · 串行流水线与变更/反馈双闭环 · V2 画布 / 运行账本 / 工坊 Agent · **V3：账号与角色、文档导入建档、社区（两栏对照 / Star / Fork）、钱包充值与密钥、AI 同步执行（BYOK / Bridge / MCP）** · **V3.1：提示词缓存命中（共享前缀 + 缓存键 + 执行命中统计与计费折扣）** · **V3.2：真实端到端实测后的提示词质量修复（13/13 100 分 · 三项目 39/39 · 全部 ≤5000 tokens）** · **V3.2 追加：真实模型生成实验（DeepSeek 真实调用 → 可运行 Vue 3 + Spring Boot + MySQL 8 项目 `generated/jinfengming-pingpong/`）** · 本地可运行原型

![提示词流水线 · V3.1 共享缓存前缀](docs/screenshots/v31-cache-pipeline-1440.png)

**一句话**：你平时做项目要反复拼需求分析、数据库、前后端、图纸、日志、版本、安全、文档、挣值、复盘提示词；这个工坊把「立 · 绘 · 造 · 守 · 炼」五阶段固化成 13 个 Agent，输入一份项目档案，自动产出**互相引用、带上下文指纹、可追溯、可重算**的高质量提示词，并在需求变更、使用反馈之后只重算受影响的部分。

**V3.1 新增（提示词缓存命中）**：13 条提示词改为「**共享缓存前缀 → 工序正文 → 易变尾注**」三段布局——同一项目共享快照逐字相同的文首前缀（种子主项目 1,181 tokens，13 条一致），附 `ZC-CACHE` 标记与缓存键 `zc1:<项目码>:<共享快照哈希>`；切档/重生成仍复用同一前缀，只有共享字段或脱敏摘要变化才换键。画布/流水线/检查器显示前缀 token、缓存键、对齐状态与预计节省；AI 执行读取 provider 真实 `cached_tokens`（DeepSeek/OpenAI/通用字段，demo 按真实前缀标记），执行记录展示命中率与理论节省，平台积分对缓存命中输入按 10% 计费（BYOK/demo 不扣）。详见 [`docs/CACHE.md`](docs/CACHE.md) 与 §6.16。

**V3.2 新增（真实端到端验收修复）**：按一份真实的「流程改进」文档完成建档 → 解析 → 13 条提示词 → AI 执行 → 反馈 → 变更 → 复盘全链路，并逐条人工审计、对照三份不同项目。修复 6 类 P0：跨项目校验误报（约束里的「不要读写 ZC-2604/2605」被当成串项）、文档解析取反/吞星号/AC 被截断/TCPI 除零、以及通用模板串戏（电商字段、ER 仅 2 表、表名截断、A04 引用不存在的"平台草稿"、A10/A11 字面 `\n`、A13 占位符）；新增 `Python 标准库` 与 `本地运行` 技术栈；A02 补齐验收与 `raw_notes`，A03 呈现 AC>BAC 与 TCPI N/A，A13 证据源改为缺陷/评测/评分卡。**改进前 0/13 条 100 分、10 条超 5000；改进后 13/13 条 100 分、全部 4,558–4,992 tokens，三项目 39/39 通过；测试 507；V3 E2E 147/147、V3.1 E2E 55/55。** 完整实测报告、逐条审计、P0/P1/P2 清单与原始证据见 [`docs/acceptance/REPORT.md`](docs/acceptance/REPORT.md)、[`docs/acceptance/PRIORITIES.md`](docs/acceptance/PRIORITIES.md)。

**金凤鸣开题报告实测（V3.2 追加验收）**：以真实开题报告（旧版 `.doc` 伪装 `.docx`）为输入完成 文档导入 → 解析（22 字段：13 自动 + 9 假设；3 处 PII 识别并脱敏）→ 建档 `ZC-2608` → 13 条提示词全链路。修复带单位/`BAC`/`AC` 标签、负向技术栈、脱敏星号、签名噪声、PII 透明报告，以及角色/版本/部署/表映射/预算等 10 类问题；最终 13 条全部通过且 4,280–4,967 tokens（合计 61,593），507 测试 + V3 E2E 147/147 + V3.1 E2E 55/55；`ZC-2604/2605` 未改动。全文与缺口：[`docs/acceptance/jinfengming/REPORT.md`](docs/acceptance/jinfengming/REPORT.md) · 提示词全文 [`PROMPTS-FULL.md`](docs/acceptance/jinfengming/PROMPTS-FULL.md) / [`after/prompts/`](docs/acceptance/jinfengming/after/prompts/)。第一轮无真实 LLM Key，仅验证到规则/演示层。

**真实模型生成实验（2026-12-29，V3.2 追加）**：用 DB 内已有 BYOK DeepSeek `deepseek-chat` 真实执行 ZC-2608 的 A01–A13（29 轮，1.17M tokens，raw 538k 字符），驱动生成可运行项目 [`generated/jinfengming-pingpong/`](generated/jinfengming-pingpong/)（Vue 3 + Spring Boot 3.3.5 + MySQL 8.0.46；9 表、3 角色、5 模块、`0.1.0`；JUnit 8/8、API 38/38、Playwright 27 visits/0 issues、32 截图）。真实产物暴露 8 类契约偏差，回灌 3 处模板并重生成 v9（13/13 100 分、61,755 tokens）；回归 507 单测、V3 147/147、V3.1 55/55；`ZC-2604/2605` 未变。报告：[`REALRUN-REPORT.md`](generated/jinfengming-pingpong/REALRUN-REPORT.md) · 工坊更新 [`REPORT.md`](docs/acceptance/jinfengming/REPORT.md) §1.5/§11。

**V3 新增**（在 V2 之上）：**账号与角色**（邮箱/手机验证码、密码、微信/QQ 扫码沙箱、admin/user、项目 owner/editor/viewer）；**文档导入建档**（txt/md/docx/doc/pdf；兼容 OLE 伪装的 .docx → 抽取 22 个字段回填表单）；**社区**（提示词 × 项目成果两栏对照、README、Star/Fork、公开/私有、管理员下架）；**钱包与密钥**（充值套餐、沙箱收银台二维码、积分流水、平台 API Key、BYOK Provider Key）；**AI 同步执行**（把提示词交给外部 AI：Bridge API + MCP 7 工具认领/回传，或平台内直接用平台积分 / 自己的 Key / 演示引擎执行）；**管理后台**。V2 的**项目画布、运行账本、工坊 Agent** 与 V1 的确定性 13 Agent 闭环全部保留。

**V2 参考**：画布、运行账本、工坊 Agent 待确认动作卡吸收了 [n8n](https://github.com/n8n-io/n8n) 前端与 Agent 交互的做法——读了什么、吸收什么、刻意不搬什么，逐条记在 [`docs/N8N-NOTES.md`](docs/N8N-NOTES.md)（参考 commit `06cd6372`，只读，未复制代码）。

- 本仓库 = **可运行原型 V3.1**（Python 标准库 + SQLite + 原生 ES Modules 前端；二维码为 vendored 纯 Python 库，PDF 导入用可选 `pypdf`）+ **可直接喂给 AI 的完整开发稿** [`docs/AI-PROMPT.md`](docs/AI-PROMPT.md) 及 V2/V3/V3.1 增量契约。
- 实测：**507 个自动化测试通过**（第二轮真实生成后回归仍为 507 OK；V3 147/147、V3.1 55/55）（14 个测试文件：V1/V2 109 + V3 鉴权 70 / 计费 123 / 社区 40 / 导入 35 / 旧版 .doc 15 / 执行 49 / 缓存执行 45 + 缓存 HTTP 6 + 验收修复 15 `test_acceptance_fixes`，另 HTTP 集成由独立冒烟 52 项与浏览器 E2E 覆盖）；V3 独立冒烟 52/52（临时库 + Bridge + MCP）；V3.1 缓存 E2E 55/55、V3 全量 E2E 147/147，均 0 console/pageerror/net；浏览器 E2E 与截图见 §14；真实端到端实测与提示词审计见 [`docs/acceptance/REPORT.md`](docs/acceptance/REPORT.md)。
- 不配任何 Key 也能完整运行：确定性规则引擎是底线；配置 `ZC_LLM_API_KEY` 可做可选润色；V3 里用户也可以配置自己的 Provider Key 或使用平台积分在平台内执行提示词；V3.1 的缓存命中在 demo 引擎下按真实前缀标记模拟并可验证，BYOK/platform 只采信 provider 返回的真实 usage。**第二轮真实生成实验使用了本机 DB 中用户保存的 BYOK DeepSeek Key（未写入仓库/日志）；本仓库不内置任何 Key，复现需自备。**
- **沙箱边界（如实说明）**：真实微信/QQ OAuth、真实微信/QQ/支付宝/银行卡支付、真实短信/邮件发送都需要外部应用/商户凭据，本仓库提供**可完整演示的沙箱流程 + 生产适配器接口**，不声称在无凭据环境下完成过真实交易或真实 OAuth；公网部署前需补 HTTPS、KMS、风控等（见 §11）。

---

## 1. 它解决什么问题

| 以前 | 现在 |
|---|---|
| 每次做项目都从头凑一套提示词：需求、ER、接口、前后端、日志、Git、安全、文档、EVM、复盘…… | 建一次项目档案，13 条提示词按阶段自动生成，互相引用上游产物 |
| 每个提示词像「孤岛」，AI 生成的东西前后不一致 | 每条提示词绑定同一个档案、上游版本与上下文指纹；项目、模块、实体、接口、日志字段对齐 |
| 改一个需求，不知道哪些提示词要跟着改，只能全量重写或凭感觉 | 改档案自动生成变更单，按字段影响 + 依赖传递精确列出受影响 Agent；全部重算后才标记「已闭环」 |
| 提示词跑完就丢了，下一次还是从零开始 | 记录使用反馈 → 规则引擎给出模板建议 → 一键采纳写回偏好 → 全链路重生成 → A13 把经验沉淀进下一轮 |
| 提示词太长/超预算/泄露敏感信息/画图报错，事后才发现 | 生成即质检（100 分制）、本地脱敏、三档预算、Mermaid/DrawIO 语法校验、上下文指纹防串项 |
| 课程作业和实战项目要求不同，还要单独对齐老师评分点 | 软件工程 7 个综合评分点 + 项目管理 11 个知识领域 + 6 条工程门禁 + 6 个过程门禁；课程档/实战档切换 |

V3 把「工坊」补成能真正日常使用的一个作品集平台：

| V3 之前 | V3 之后 |
|---|---|
| 新建项目要手填 22 个字段，手边有开题报告/需求文档也帮不上 | 上传文档（txt/md/docx/doc/pdf，≤2MB；旧版 .doc 与 OLE 伪装的 .docx 都能识别），规则 + 可选 LLM 抽取 22 字段回填表单，确认后建项；保留来源记录 |
| 只有自己用，老师/同学看不到过程与成果 | 一键发布到社区：左栏 13 条提示词、右栏项目成果与 README；公开/私有；Star、Fork 一份继续改；管理员可下架 |
| 提示词复制到外部 AI，结果回来就断了 | **AI 同步执行**：平台内异步执行（平台积分 / 自己的 Provider Key / 演示引擎），或把 Prompt 交给外部 AI 通过 **Bridge API / MCP** 认领任务、回传结果；结果可发布为社区成果 |
| 没有账号体系，也没法按角色协作 | 邮箱/手机/密码、验证码、微信/QQ 扫码（沙箱）；会话 Cookie + CSRF；系统 admin/user + 项目 owner/editor/viewer；管理员后台 |
| 要用 AI 平台只能自己另外买 Key、算账 | 钱包充值与积分流水；平台 API Key（`zc_...`，只显示一次）+ 自己导入 DeepSeek/OpenAI 等 Provider Key（加密存储、掩码返回）；BYOK 不扣平台积分 |

> 完整需求稿（包含你前面逐轮补充的安全、鲁棒、文档、挣值、反馈、脱敏、变更感知、提示词精简等）已整理进 [`docs/AI-PROMPT.md`](docs/AI-PROMPT.md)：**把它整段复制给任意 AI，即可让 AI 继续细化系统设计 / 生成代码原型**；本仓库本身则是该稿的一个可运行参考实现。

---

## 2. 快速开始

**环境**：Python 3.11+（实测 3.12 / 3.14）；现代浏览器；可选 Node 仅用于跑浏览器/E2E 测试。PDF 导入需要可选包 `pypdf`（未安装时 `.txt/.md/.docx/.doc` 仍可用，PDF 会得到明确提示）；旧版 `.doc` 由纯 Python 内置解析，不依赖 Word/WPS/LibreOffice。

```powershell
cd D:\Projects\zhicheng-prompt-workshop
python run.py
# 浏览器打开 http://127.0.0.1:8787
```

- 首次启动自动建库（`data/workshop.db`）并写入 V3 演示数据；之后默认不再重复写种子。旧 V2 库会自动迁移新增列/表（保留原项目与用户数据）。
- 启动后先到 `#/login`。**演示账号**：`demo@zhicheng.local` / `Demo@123456`（演示用户，3280 积分，主/次项目）；`admin@zhicheng.local` / `Admin@123456`（管理员，500 积分）；`zhouyu@example.edu` / `Demo@123456`（社区互动用户，200 积分）。登录页「演示账号」卡片可一键填入；也可注册新账号（+200 积分）。
- 常用参数：`--port 8788` 换端口、`--reset` 启动前重置演示数据、`--open` 自动开浏览器、`--no-seed` 空库启动、`--db <path>` 指定数据库、`--quiet` 关访问日志。
- 命令行：`python -m app.seed --reset` 重置演示数据；`python -m app.seed` 在空库时写入种子（已有数据则跳过）。
- 可选 DeepSeek 润色（不配置 = 本地规则引擎，完全离线）：

```powershell
$env:ZC_LLM_API_KEY = "sk-..."       # 旧版全局润色（可选）
$env:ZC_LLM_MODEL  = "deepseek-chat"
# $env:ZC_LLM_BASE_URL = "https://api.deepseek.com"
python run.py
```

> 页面「本地规则引擎 / DeepSeek 润色」胶囊会显示当前模式；LLM 失败自动回退，不会阻断生成。润色只接收脱敏后的提示词；未配置 Key 时不发起任何外网请求。

**V3 相关环境变量**（全部可选，默认沙箱/本机）：

```powershell
$env:ZC_SECRET_KEY = "..."          # 生产必须设置；不设则用 data/.secret_key（首次自动生成，0600）
$env:ZC_PAY_SANDBOX = "1"           # 默认 1：沙箱支付；0 表示使用真实支付适配器（需商户凭据）
$env:ZC_AUTH_SANDBOX = "1"          # 默认 1：验证码/扫码走本地沙箱
$env:ZC_WECHAT_APPID = "..."; $env:ZC_WECHAT_SECRET = "..."
$env:ZC_QQ_APPID = "...";     $env:ZC_QQ_SECRET = "..."
$env:ZC_PUBLIC_BASE_URL = "https://your.domain"   # OAuth 回调/二维码跳转基址（真实模式需要）
$env:ZC_COOKIE_SECURE = "1"         # HTTPS 部署时开启 Secure Cookie
# 平台代执行（用户用平台积分跑 AI 时）：
$env:ZC_PLATFORM_LLM_API_KEY = "sk-..."; $env:ZC_PLATFORM_LLM_BASE_URL = "https://api.deepseek.com"
$env:ZC_PLATFORM_LLM_MODEL = "deepseek-chat"; $env:ZC_PLATFORM_LLM_PROVIDER = "deepseek"
```

**重置演示数据**：左下角「重置演示数据」或 `POST /api/demo/reset`（需要登录 + CSRF；保留当前登录账号与会话，其余重建）。重置后：3 个演示账号、2 个项目（主项目 13 条提示词 + 2 个已闭环变更 + 3 条运行；次项目 5 条）、2 个公开分享（均 demo 发布）+ 1 个周屿 Fork 的 ZC-2603、3 个 Star、1 笔已支付订单（¥30 进阶包 → 3000+200 积分）、6 笔流水；无预置 API Key/执行/Bridge 任务/附件。

**入口**：登录后左侧为工作台、项目画布、提示词流水线、图纸工坊、挣值体检、变更感知、反馈迭代、运行记录、项目档案；次级导航为社区、钱包与密钥、我的；顶栏有「工坊 Agent」「发布/成员/AI 执行/角色 badge」、用户菜单；`admin` 额外看到「管理后台」。没有登录时访问工作台会跳到 `#/login?next=...`，社区列表/详情可匿名浏览。

---

## 3. 5 分钟演示路线

1. **工作台**：看当前项目「拾光集市」（ZC-2601）——13/13 已落笔、五阶段进度、EVM 风险提示、脱敏记录 3 条、导出入口。右侧有「全部就绪」与「继续推进流水线 / 查看反馈与建议」。
2. **流水线**：左侧五阶段、中间 Agent 列表、右侧阅读器。点任意 Agent 看完整提示词、版本历史、质检分与评分点；顶部「全部重生成」。
3. **改档案触发变更**：进入「项目档案」，把预算从 `6400` 改成 `6600` 并保存；页面出现新的变更单（CHG-0003），影响面按依赖链算出（预算影响 EVM → 图纸/数据库/前后端/版本/日志/安全/文档/变更/反馈，共 11 项）；提示词与工作台立刻显示「待重算」，旧版本仍保留。
4. **变更闭环**：进入「变更感知」→ 选中新变更 →「重算受影响提示词」；系统按 立→绘→造→守→炼 顺序重生成；当非闭环项全部完成且剩余 A12/A13 时，自动补算 A12（变更清单）与 A13（反馈迭代），完成后状态变为「已闭环」。缺依赖时会明确提示并阻止。
5. **图纸工坊**：5 张图实时 Mermaid 渲染（用例/功能模块/系统架构/顺序/概念 ER）；可复制 Mermaid、下载 `.drawio`、一次复制全部；校验状态 5/5。ER 实体、顺序图流程、模块与数据库/日志/版本 Agent 对齐。
6. **挣值体检**：SPI 0.825 / CPI 0.859 / EAC ¥7,454.55 / VAC −¥1,054.55 / TCPI 1.252；健康结论「预警」、三线、公式代入、人话解读，全部与 A03 提示词同源。
7. **反馈迭代**：查看 5 条种子反馈与 5 条模板建议（精简档、Vue 栈、配图图型、A06 前端状态、A11 评分点）；勾选「默认档位切到精简」→「采纳并重生成」：偏好写回、影响提示词升版、A13 更新、变更闭环仍保持；看 A13 如何把这一轮经验写进下一轮清单。
8. **导出**：顶栏或工作台「导出项目包」，得到 `zhicheng-ZC-2601.zip`：13 条提示词 `.md` + 5 图 Mermaid/DrawIO + 质量报告 + 项目档案 + 变更/反馈/历史清单（共 52 项）；**全包已脱敏**。仓库内附一份实测导出：[`dist/zhicheng-ZC-2601-demo.zip`](dist/zhicheng-ZC-2601-demo.zip)。
9. **新建项目**：左下角「新建项目」，选择「校园二手交易 / 实验室设备预约」模板或自定义，填写档案 → 生成 A01 → 依上游推进；也可用次项目「实验室设备预约」（ZC-2602）看未完成状态：5/13 已生成，A06 依赖已就绪、可继续生成，A07–A13 因上游未就绪而锁定。
10. **回看历史**：提示词头部「版本历史 3」→ 点旧版本（如 v1），与当前版本对比；旧版本仅供回看/复制，不会覆盖当前；上下文指纹显示生成时的档案状态。

### 3.1 V2 新增路线：画布 / 运行账本 / 工坊 Agent（约 3 分钟）

1. **项目画布**（左侧「项目画布」）：13 个 Agent 按 5 阶段排成 5 列，摘要显示 13 个节点、52 条依赖边（12 条主链 + 40 条跨阶段引用）、版本总数 37、待重算 0。点击 A03「挣值分析 Agent」：画布高亮它的上游/下游热路径，右侧检查器显示当前版本、上游/下游、6 类工具、4 个知识来源、提示词摘要与生成时间。点「重算待办」或「全部重算」可触发重算并进入运行账本。
2. **运行记录**（左侧「运行记录」）：种子有 3 条运行——1 条全量生成（13 步）+ 2 条变更重算（各 13 步、58 次工具调用）。展开 CHG-0002 的运行：每步显示 Agent、版本、token、工具调用（`project.read` / `masking.safe` / `upstream.read` / `quality.validate` 等）与耗时；可按 kind 筛选（全量生成 / 单节点生成 / 变更重算 / 待办重算 / 采纳建议并重算）。
3. **工坊 Agent 只读问答**：点顶栏「工坊 Agent」，问「现在最该做什么？」或「解释一下挣值」；回复会带工具调用轨迹与下一步建议，不修改任何数据。
4. **工坊 Agent 改档 HITL**：问「把预算改成 6800」→ 助手先给出草案与影响面（11 道工序），并生成一张**待确认动作卡**；点「确认并保存档案」才真正 `PATCH` 档案，生成 CHG-0003（影响 11 项）。随后问「重算受影响提示词」→ 自动走变更闭环重算（A12/A13 收尾）；运行账本多一条 `trigger=assistant` 的「变更重算」，CHG-0003 变为已闭环。点「取消」则只把动作标为 rejected，不改档案。
5. **确认/过期保护**：同一动作重复确认会返回 `409 ACTION_DECIDED`；助手不会自动执行写操作。写反馈也是同一套流程：告诉它「A04 这条提示词太长」→ 生成反馈草案卡 → 确认后才落库并把 A13 标记待重算。
6. **移动端**：画布在 390 宽下按阶段折叠为手风琴；运行记录单列；助手抽屉全屏。`docs/screenshots/` 含 V2 桌面与 390 截图。
7. **收尾**：演示结束在左下角点「重置演示数据」回到干净种子（13 条提示词 + 3 条运行 + 0 个开放变更）。

> 说明：V2 动作卡确认后，下一步「重算受影响提示词」需要再发一句（或点页面上的「重算待办」）；这是有意设计的「预览 → 确认 → 执行 → 重算」四拍，不会在确认瞬间偷偷跑完整条流水线。

### 3.2 V3 新增路线：登录 / 文档导入 / 社区 / 钱包与密钥 / AI 执行 / 管理后台（约 5 分钟）

1. **登录与角色**：打开 `#/login`。用演示用户 `demo@zhicheng.local / Demo@123456` 登录，或点注册新账号（+200 积分）。切到「验证码登录」用手机号获取沙箱验证码（页面直接显示当前验证码）；切到「微信扫码 / QQ 扫码」可走本地沙箱 OAuth 扫码确认；也可以退出后用 `admin@zhicheng.local / Admin@123456` 登录看管理员视角。会话用 HttpOnly Cookie + CSRF；未登录访问工作台会跳到登录页并在登录后回到原页面。
2. **文档导入建档**：左下角「新建项目」→ 在「从文档导入」区上传 `sample-docs/` 里的 `开题报告-拾光集市.md`（或 docx/pdf/txt，≤2MB）→ 点「分析文档」→ 22 字段回填预览（识别字段、缺失项、扩展事实），可继续手改；确认无误后创建项目。文档原文不落库/不出现在提示词，只有抽取出的脱敏字段进入档案与来源记录（`from_doc`）。
3. **社区**：左侧「社区」浏览公开分享（搜索、标签、排序：最多 Star / 最近发布 / 最多 Fork）；点一张卡片进**两栏对照详情**：左栏 13 条提示词，右栏 README、项目成果、图纸与附件；Star / Fork 一份（Fork 后 ZC-2603 在「我的」里，可继续编辑）；`#/community/mine` 看自己的分享与 Fork。发布：进入主项目，点顶栏「发布」→ 填标题/简介/标签/README/公开或私有/勾选成果与附件 → 发布后在社区可见（私有仅自己与管理员可见）。
4. **钱包与支付**：左侧「钱包与密钥」→ 选「进阶包 ¥30 / 3000 积分」→「立即充值」→ 沙箱收银台出现二维码（可切换微信 / QQ / 支付宝 / 银行卡）→ 用页面上的「模拟支付成功」完成支付（沙箱不真实扣款）→ 钱包余额与流水变化、订单变已支付。管理员后台还能看到订单与收入统计。
5. **API Key / Provider Key**：同一页「API 密钥」新建平台 Key（`zc_...`，仅创建时显示一次，列表只显示掩码）；「模型服务商」添加自己的 DeepSeek/OpenAI 等 Key（加密入库，接口永不回显原文，只显示掩码与状态）；「AI 设置」选择演示引擎 / 自己的 Key / 平台积分。**BYOK 不扣平台积分；平台积分约 1 积分 / 千 token；演示引擎免费**。
6. **AI 同步执行（平台内 + Bridge + MCP）**：在项目页顶栏点「AI 执行」选择工序与模式（推荐先用「演示引擎」跑一次，或切到「平台积分」扣 1+ 积分，再切「自己的 Key」用 BYOK）→ 异步执行 → 完成后看输出、耗时、费用，并可将结果发布为社区成果、关联到分享的附件。要让**外部 AI（如 Claude Code / 你的 Agent）同步操作**：生成平台 API Key 后，按页面「Bridge / MCP」给出的配置（`tools/mcp_server.py` 7 个 `zc_*` 工具：列项目、取提示词、创建任务、列任务、认领、回传结果、查执行）运行；或直接调用 `POST /api/ai/tasks`、`POST /api/ai/tasks/{id}/claim`、`POST /api/ai/tasks/{id}/result`、`GET /api/executions/{id}`（任务列表 `GET /api/ai/tasks`，执行列表 `GET /api/projects/{id}/executions`）。
7. **成员协作**：项目顶栏「成员」→ 用已注册用户的邮箱或手机号邀请，角色选 `editor`（可改档案/生成）或 `viewer`（只读）；`viewer` 进入项目会看到只读横幅，写操作按钮被拦截。owner 可移除成员；admin 可管理全部项目。
8. **管理后台**：用 admin 登录后左侧「管理后台」→ 总览（用户/项目/分享/订单/收入/执行）、用户（搜索、设管理员、启用/禁用）、订单（筛选/详情/退款沙箱）、社区内容（搜索/下架/恢复）。
9. **收尾**：演示结束，左下角「重置演示数据」回到干净种子（保留登录会话）。

> 沙箱说明：验证码、扫码 OAuth、支付成功按钮都是**本地沙箱**；真实微信/QQ OAuth 与真实支付需要商户/应用凭据并切换 `ZC_AUTH_SANDBOX=0` / `ZC_PAY_SANDBOX=0`，接口与适配器位置见 §11 与 `docs/API-V3.md`。

### 3.3 V3.1 新增路线：提示词缓存命中（约 2 分钟）

1. **看前缀**：用 demo 登录，进入「提示词流水线」——顶部缓存带显示 **13 条提示词共用 1,181 token 前缀**、预计节省 14,172 tok（23.3%）、总 token 60,732、对齐 13/13、缓存键 `zc1:ZC-2601:bbfa82e76f`；列表每个 Agent 带「前缀 1,181 · 已对齐」chip；右侧阅读器顶部即「共享缓存前缀」。
2. **看逐字一致**：任选两条（如 A01 脱敏预检 vs A10 安全质量）点开「原文」对比文首：从 `<!-- ZC-CACHE` 标记到 `<!-- /ZC-CACHE -->` 的整段前缀完全相同；前缀之后才是各 Agent 的职责、任务与验收；时间、版本、上游指纹等易变信息在末尾「运行信息 / 绑定标记」。
3. **验证切档不换键**：在项目档案把详细档位从「标准」切到「精简」再生成——缓存键不变、前缀 token 与对齐保持，只有正文变短、总 token 下降（数据佐证：切档后前缀仍对齐 13/13，saved 不变，total 变小）。
4. **看画布**：项目画布点任一节点，检查器新增「共享缓存前缀」卡：前缀 token/字符、缓存键、版本匹配、档位与布局 `zc-cache-v1`、对齐 13/13。
5. **看执行命中**：对 A01 点「用 AI 执行」→ 演示引擎 → 完成后弹层显示「缓存命中 1,181 tok · 24.3% · 理论省 1 积分」；「执行记录」列出 `cached_tokens`、命中率与节省；切到「平台积分」时按缓存折扣计费（10% 计费），BYOK 用你自己的 Key 时只记录 provider 返回的真实命中，不伪造。
6. **改字段验证换键**：改「项目背景与目标」保存 → 缓存键变化、现有提示词全部「待重算」；重算后新前缀对齐；未改共享字段时切档/重生成不会破坏对齐。
7. **收尾**：左下角「重置演示数据」回到干净种子（13 条提示词对齐、0 开放变更、1 条演示执行可删）。

> 缓存字段与计算口径见 [`docs/CACHE.md`](docs/CACHE.md)；接口字段见 `docs/API-V3.md` §4.11 / §4.12 与 §5。

---

## 4. 界面一览

| 视图 | 作用 | 截图 |
|---|---|---|
| 工作台 | 项目概览、五阶段进度、EVM 风险、脱敏摘要、下一步 | ![工作台](docs/screenshots/v3-overview-after-login-1440.png) |
| 项目画布（V2/V3.1） | 5 阶段 × 13 Agent 拓扑；52 条依赖边；点节点高亮上下游 + 右侧检查器（上下文 / 提示词 / 6 类工具 / 4 个知识来源 / **共享缓存前缀卡**）；重算待办 | ![项目画布](docs/screenshots/v31-cache-canvas-1440.png) |
| 提示词流水线（V3.1） | 13 Agent 串行生成；**顶部缓存带（前缀 token / 缓存键 / 对齐 / 预计节省）+ 逐 Agent 前缀 chip + 阅读器前缀段**；阅读/原文、复制、下载 `.md`、重生成、版本历史、质检与评分点 | ![流水线](docs/screenshots/v31-cache-pipeline-1440.png) |
| 图纸工坊 | 5 图实时 Mermaid + DrawIO 下载 + 全量复制 + 一致性核对 | ![图纸](docs/screenshots/v2-diagrams-1440.png) |
| 挣值体检 | PV/EV/AC、SPI/CPI 仪表、EAC/ETC/VAC/TCPI、公式代入、人话解读 | ![挣值](docs/screenshots/v2-evm-1440.png) |
| 变更感知 | 变更单、字段 diff、影响矩阵、逐项重算、闭环状态 | ![变更](docs/screenshots/v2-changes-1440.png) |
| 反馈迭代 | 使用反馈、模板建议、一键采纳、A13 闭环 | ![反馈](docs/screenshots/v2-feedback-1440.png) |
| 运行记录（V2） | 运行账本：kind/trigger/状态、生成/跳过/失败、步骤时间线、工具调用与耗时 | ![运行记录](docs/screenshots/v2-runs-expanded-1440.png) |
| 项目档案 | 22 个字段、实时影响 chips、保存前预览、预算/风险快照、脱敏记录 | ![档案](docs/screenshots/v2-profile-1440.png) |
| 工坊 Agent（V2，全局抽屉） | 会话、只读工具问答、待确认动作卡（改档案 / 写反馈）、工具调用折叠、快捷追问；确认前不改数据 | ![工坊 Agent](docs/screenshots/v2-assistant-pending-1440.png) |
| 缓存执行命中（V3.1） | 执行弹层显示命中 token / 命中率 / 理论节省 / 实际积分；执行记录列出 `cached_tokens`、命中率与节省；Bridge 回传可带 `cached_tokens` | ![缓存执行](docs/screenshots/v31-cache-execution-1440.png) · ![执行记录](docs/screenshots/v31-cache-executions-1440.png) · ![Bridge](docs/screenshots/v31-cache-bridge-1440.png) |
| 移动端缓存视图（V3.1） | 390 宽下缓存带、检查器缓存卡与报告折叠 | ![移动端流水线](docs/screenshots/v31-cache-pipeline-390.png) · ![移动端画布](docs/screenshots/v31-cache-canvas-390.png) |
| 登录与注册（V3） | 密码 / 验证码 / 微信扫码 / QQ 扫码四种入口；邮箱或手机号登录；演示账号一键填入；沙箱二维码与模拟确认 | ![登录](docs/screenshots/v3-login-1440.png) |
| 社区作品集（V3） | 公开 / 私有分享、搜索与标签、Star / Fork 排序；每张卡片展示「提示词 × 成果」双栏缩略 | ![社区](docs/screenshots/v3-community-1440.png) |
| 社区详情 · 两栏对照（V3） | 左栏 13 条提示词（可点开全文），右栏 README + 项目成果（执行结果 / 链接 / 附件）；Star、Fork、编辑分享、撤回、刷新快照 | ![社区详情](docs/screenshots/v3-community-detail-1440.png) |
| 钱包·充值（V3） | 积分余额、四档套餐、支付方式、流水；沙箱收银台二维码与「模拟支付成功」；支付后余额与订单状态实时更新 | ![钱包](docs/screenshots/v3-wallet-1440.png) |
| 密钥与 AI 设置（V3） | 平台 API Key（`zc_...` 仅显示一次）、Provider Key（掩码/连通性测试）、AI 执行模式切换 | ![密钥](docs/screenshots/v3-keys-1440.png) |
| 文档导入建档（V3） | 上传 txt / md / docx / doc / pdf → 按魔数识别真实格式（OLE `.doc` 也能解析），自动抽取 22 个字段回填表单；识别结果双列展示、缺口项可点选补填；创建后保留来源文档信息 | ![文档导入](docs/screenshots/v3-intake-1440.png) |
| AI 同步执行（V3） | 平台内异步执行（演示引擎 / 平台积分 / 自己的 Key）与执行记录；Bridge 配置、MCP 配置、外部 AI 认领 → 回传 → 结果入库 | ![AI 执行](docs/screenshots/v3-execute-result-1440.png) · ![执行记录](docs/screenshots/v3-executions-1440.png) · ![Bridge](docs/screenshots/v3-bridge-1440.png) |
| 成员与角色（V3） | 项目成员列表、邀请、owner / editor / viewer；viewer 只读横幅与写操作拦截 | ![成员](docs/screenshots/v3-members-1440.png) · ![只读](docs/screenshots/v3-viewer-readonly-1440.png) |
| 管理后台（V3） | 运营总览、用户角色/启停、订单流水、社区内容下架/恢复；仅 admin 可见 | ![管理后台](docs/screenshots/v3-admin-1440.png) |

更多：`docs/screenshots/` 共 157 张。V3/V3.1 相关 53 张 = 桌面 39 张 + 移动 390 14 张：V3.0 46 张 `v3-*` 覆盖登录/注册/扫码、社区/两栏详情/我的分享/私密分享/发布、钱包/支付/支付后、密钥/Provider/AI 设置、文档导入/导入建项、AI 执行弹层/结果/记录、Bridge、成员/只读、管理后台（总览/用户/订单/分享/无权限）与登录后工作台；V3.1 7 张 `v31-cache-*` 覆盖流水线/画布/检查器缓存卡、执行弹层/执行记录、Bridge 与 390 两图。V2 相关 38 张、V1 与联调过程 66 张保留作历史归档（部分 `v3-*` 拍于 E2E 联调态，收尾已 reset）。截图索引与 E2E 记录见 §14。

---

## 5. 十三个 Agent

> 顺序即执行顺序（拓扑序）；阶段按「立 · 绘 · 造 · 守 · 炼」。

| 阶段 | 编号 | Agent | 交付物（`produces`） | 核心输入 / 依赖 |
|---|---|---|---|---|
| 立·立项与规划 | A01 脱 | 脱敏预检 Agent | SEC 安全基线、MASK 脱敏映射、SAFE 红线 | 档案/补充信息/合规 |
| | A02 需 | 需求立项 Agent | 需求规格、用户故事/用例、范围清单、验收标准、干系人登记 | A01 |
| | A03 挣 | 挣值分析 Agent | PV/EV/AC、SV/CV、SPI/CPI、EAC/ETC/VAC/TCPI、偏差与纠偏 | A02、EVM 数据 |
| 绘·规划设计 | A04 图 | 图纸生成 Agent | 用例图、功能模块图、系统架构图、顺序图、概念 ER 图（Mermaid + DrawIO） | A01、A02、A03、技术栈 |
| | A05 库 | 数据库设计 Agent | 数据模型、ER 关系、表结构、索引、事务与迁移、数据字典 | A02、A04 |
| 造·开发实现 | A06 前 | 前端开发 Agent | 页面/路由/状态、组件、接口消费、前端校验、可访问性与响应式 | A02、A04、A05 |
| | A07 后 | 后端开发 Agent | 接口定义、分层、事务边界、鉴权、异常、日志埋点、幂等 | A04、A05、A06 |
| | A08 版 | 版本管理 Agent | 分支策略、Commit/PR 规范、合并与冲突、版本号、变更日志 | A02、A05、A07 |
| | A09 日 | 日志规范 Agent | 日志分级、字段、埋点位置、脱敏、告警、慢查询联动 | A02、A05、A07、A08 |
| 守·测试运维 | A10 安 | 运维安全 Agent | 安全审计、漏洞扫描、容灾备份、回滚、权限、监控告警 | A01–A09 |
| | A11 档 | 项目文档 Agent | 需求说明书、设计文档、测试报告、运维手册、答辩/验收材料 | A02–A10 |
| 炼·复盘迭代 | A12 变 | 变更清单 Agent | 变更影响矩阵、追溯、重生成清单、回滚与回归范围（三分支：无变更/闭环中/已闭环） | A02–A11、变更事件 |
| | A13 馈 | 反馈迭代 Agent | 反馈统计、根因、模板/提示词改进、下一轮迭代清单（无反馈/未采纳/已采纳） | A11、A12、反馈与偏好 |

- 每个 Agent 都有：角色、项目上下文（已脱敏）、上游依据与追溯、阶段任务（含稳定 ID 要求）、**评分点与工程门禁**、硬约束、禁止项、验收标准、输出格式、下一步与交接、绑定注释。
- **三档详细度**：精简 3200 / 标准 5000 / 精细 6800 tokens（可调 1800–7200）；精简档仍保留全部硬约束、禁止项、6 条验收与评分点，只压缩展开与示例。
- **上下文指纹**（`ZC-BIND`）：`项目编号 / Agent / 指纹`，并写入 `generation_meta`（档案版本、上游版本、偏好、脱敏统计、变更/反馈签名）；换项目、改字段、换偏好、上游升版都会改变指纹 → 自动标记「待重算」，防止旧提示词串项。
- **评分对齐**：软件工程综合评分点 7 个（需求/设计/实现/测试/维护/配置/文档），项目管理 11 个知识领域（整合、范围、进度、成本、质量、资源、沟通、风险、采购、干系人、EVM 专项），工程门禁 6 条（可执行、对齐、安全合规、可测试/可回滚、追溯、文档同步）与过程门禁 6 条（干系人、WBS、EVM、风险、变更、复盘）。
- **V2 不改 Agent 数量与闭环算法**：13 条提示词仍由同一套确定性 Builder 产出；V2 是在外侧加了「画布 / 运行账本 / 工坊 Agent」三层交互。每个 Agent 在 `app/agent_tools.py` 里声明 6 类工具（读档案、读上游、脱敏、校验、知识、生成）与 4 个知识来源（课程评分点、规范/字段、上游交接、反馈偏好），用于画布检查器、运行步骤与助手回答——不是给用户的装饰标签。
- **V3.1 不改 Agent 职责与闭环算法**：只把提示词版式改为「共享缓存前缀 + 工序正文 + 易变尾注」。13 条提示词共用同一段逐字前缀（项目快照 7 个共享字段、全局硬约束、禁止项、验收基准、档位说明），正文用「见共享前缀」指针引用，时间/版本/上游指纹/反馈签名等易变信息全部后置；档位切换只改正文与预算，不改前缀。前缀与对应的缓存键/对齐状态/预计节省写入 `generation_meta`，由 `app/prompt_cache.py` 解析校验，详见 §6.16 与 [`docs/CACHE.md`](docs/CACHE.md)。

完整提示词样例（V3.1 种子项目真实输出，可直接看/复制；文首即共享缓存前缀；由 `python tests/_make_samples.py` 从干净种子重新生成）：

- [A01 脱敏预检](docs/prompt-samples/A01-脱敏预检.md)（4893 tokens）
- [A05 数据库设计](docs/prompt-samples/A05-数据库设计.md)（4890）
- [A12 变更清单](docs/prompt-samples/A12-变更清单.md)（4569）
- [A13 反馈迭代](docs/prompt-samples/A13-反馈迭代.md)（4930）

---

## 6. 核心机制：为什么不是「13 个提示词模板」

### 6.1 生成：串行流水线 + 上下文绑定

- 13 个 Agent 按依赖拓扑串行；缺上游时返回 `409 DEPS_MISSING` 并指出缺谁（前端显示「待上游」并禁止直接生成）。这就是「按项目阶段串行驱动、先立项规划再设计开发、最后运维与复盘」的落地方式。
- 上游成果不整段复制：上游的**当前版本 + 摘要**（如 A02 的范围/干系人、A04 的图型、A05 的表清单、A07 的接口路径）注入下游「上游依据」；下游正文要求引用上游 ID 并标注 `[TRACE]`。
- 所有正文事实只来自档案（已脱敏）；缺失信息要求标 `[假设]` 并列待确认，禁止脑补成「已确认」。
- 生成即质检：结构/角色/绑定、脱敏、跨项目、评分点覆盖、产物覆盖、上游引用、预算/长度、技术栈、图纸语法、AI 标注共 10 类；100 分制（fail −20 / warn −5）；`warn` 不阻断，但会在阅读器与导出报告中可见。
- 预算：`tokens > 1.15×budget` 记 fail，`> budget` 记 warn；种子标准档全部 ≤5000、全部质检 100。超预算时阅读器提供「修正并重生成」。

### 6.2 变更：影响面 + 闭环（本系统最硬核的部分）

- 修改档案字段 → `diff_fields` 找出实际变化 → 变更单记录 `changed_fields`、`from_version → to_version`、每个字段旧/新脱敏值。
- **影响面 = 字段直接命中的 Agent ∪ 依赖传递闭包**；例如预算影响 11 项（不波及 A01/A02），范围/实体/背景影响 13 项；新变更若在旧 open 期间产生，会继承旧影响面（避免漏算）。
- 变更期间：旧提示词仍可用，但标记「待重算」并给出原因（关联字段变化 / 上游 A05 已升版 / 偏好变化 / 变更/反馈状态变化）；新版本写入后旧版本保留可回看。
- **闭环**：只有 impacted 全部重算成功才 `resolved`；A12/A13 作为收尾，**在其余项完成后预标记为已解决，再以最终状态生成**；若 A12/A13 生成失败，预标记回滚、变更保持 open、已成功的其他项保留；重试不会重复生成已完成项。批量只生部分项时不会误报闭环。
- 支持单条重生成、批量重生成、全量重生成、按变更重生成；`skipped` 表示上下文未变（如新变更继承的影响面里已有项仍是最新），不会无意义升版。
- 种子 CHG-0001（预算）影响 11 项；CHG-0002（范围/实体/背景）影响 13 项；最终 A01/A02 为 v2，A03–A13 为 v3，CHG-0002 resolved 13/13。

### 6.3 反馈：从「用完就丢」到「越用越顺手」

- 反馈记录：针对哪个 Agent/版本、评分 1–5、使用结果（有效/部分有用/效果不佳/未使用）、标签（太长/偏离技术栈/图纸报错/太简略/前端不细/评分点不符/上游缺失/其他）、评论（≤500 字，脱敏入库）。
- 规则引擎给出模板建议（每条带证据、影响 Agent、具体 patch、优先级）：
  - `too_long` → 切精简档 / 降预算（S-CONCISE）；`short_or_missing` 且无过长 → 切精细档（S-DETAILED，与精简互斥）；
  - `off_stack` → 追加技术栈强校验（S-STACK）；`diagram_error` → 追加图纸语法与异常分支检查（S-DIAGRAM）；
  - A06 `frontend_detail` → 追加前端状态完备检查（S-FRONTEND-STATE）；`rubric_issue` → 追加评分点与追溯矩阵（S-RUBRIC）。
- 采纳：勾选建议 → 写回偏好（`detail_level`/`token_budget`/`extra_checks`）→ 默认全链路重生成；A06 提示词与验收里会真正多出对应检查段；A13 记录「已采纳建议」；`a13_stale` 在反馈/偏好变化但 A13 未重算时提示；采纳后自动刷新 A13。
- 种子 5 条反馈（A04 过长、A06 前端偏浅、A12 过长、A10 缺漏、A05 技术栈）触发 5 条建议。真实 E2E 已验证采纳 `S-CONCISE + S-STACK`：13 条提示词升版、建议 5→3、偏好写入、A13 刷新为 fresh；若采纳 `S-CONCISE`，A04 切到精简档（3200 预算），采纳 `S-STACK/S-DIAGRAM/S-FRONTEND-STATE/S-RUBRIC` 则对应检查段进入 A06/A10 等正文与验收，系统仍保持变更闭环。

### 6.4 脱敏与防串项

- 原始档案仅存本地 SQLite；**提示词、上游摘要、图纸、导出包、API 响应**均只使用脱敏后的数据。种子 `raw_notes` 含测试用姓名/电话/邮箱 3 处 → 生成时替换为 `林**`、`138****8000`、`l***@example.edu.cn` 并写脱敏报告。
- 脱敏覆盖手机号、邮箱、身份证、银行卡、学号、姓名（带称谓/字段上下文）、地址、密钥/Token/密码等；`PATCH` 回传脱敏后的 `raw_notes` 不会被误当新值写回。
- `ZC-BIND` + `no_cross_project` 检查 + 项目级元数据/指纹，防止换项目复用旧提示词串数据；导出时每个文件头部也带绑定信息。
- 脱敏是规则级演示实现，不替代生产级 DLP/NER；不要把真实敏感数据用于公开部署。

### 6.5 图纸：提示词里给「可执行示例」，页面给「实时渲染」

- 五图：用例图（角色 × 用例）、功能模块图（层级/边界）、系统架构图（分层 + 部署节点）、顺序图（下单主链路 + 异常分支）、概念 ER 图（实体/关系/基数）。Mermaid（v11）+ DrawIO（可编辑 XML）双格式。
- 输入是脱敏档案；实体来自 `entities`，流程来自 `scope`，技术栈来自 `stacks`，部署来自 `deployment`；缺省/自定义有稳定兜底。
- 引擎做语法/结构校验（`validate_mermaid` / `validate_drawio`），A04 正文内嵌 2 段实际通过校验的 Mermaid 示例，降低「AI 画不出来」的概率；后续下游继续使用同一套实体/接口/日志字段。
- 单图下载使用中文文件名（`01-用例图.drawio` 等，RFC 5987 下载头）；导出包为跨平台兼容采用 `D1-use-case.drawio` 等 ASCII 归档名，并在 `diagrams/DIAGRAMS.md` 中保留原始中文文件名与下载名的对照。
- Playwright 渲染验证：多种项目/自定义输入下 35 张图通过；种子 5/5 可渲染。

### 6.6 EVM：项目管理不是贴一个公式

- 输入：BAC、计划周、已过周、完成度、实际成本；计算 PV/EV/AC/SV/CV/SPI/CPI/EAC/ETC/VAC/TCPI；SPI/CPI 阈值 0.95/1.05 判落后/超支/超前/节余，健康度 `risk/watch/good`。
- 种子：BAC 6400、计划 12 周、已过 8 周（66.67%）、完成 55%、AC 4100 → PV 4266.67、EV 3520、SV −746.67、CV −580、SPI 0.825、CPI 0.859、EAC 7454.55、ETC 3354.55、VAC −1054.55、TCPI 1.252；结论「进度滞后 · 成本超支」，健康 `risk`。
- A03 提示词与 /evm 页面使用同一份 `evm` 计算结果，公式代入、阈值、纠偏动作保持一致；A03 还要求区分类别（可量化/不可量化/课程模拟）并给 `[假设]`。
- 数据不足或有误（缺字段、AC=0、完成度越界、已过周>计划周）时，A03 明确「EVM 不可用」并给补数清单/模板，不硬算、不编造。
- **AC 允许大于 BAC**：实际成本超支是真实项目常态，不再校验拒绝或封顶；EVM 按输入 AC 如实计算 CV/CPI/VAC，剩余预算 `BAC−AC ≤ 0` 时 TCPI 无数学定义，统一返回 `null` + `tcpi_text="N/A（剩余预算 ≤ 0，无定义）"`，在 A03/A11、页面与助手中均显示 N/A，并提示「追加预算或缩减范围后用新基线重算」；不伪造 `0.000`。
- **技术栈选项**：`backend_stack` 新增 `stdlib`（Python 3.12 标准库：http.server + sqlite3、零第三方依赖），`deployment` 新增 `local`（本地单机进程：`python run.py`，无 Nginx/容器/云服务）；A09/A10/A11 按真实本地部署给可执行 Runbook/日志/备份命令，不再硬编码 Nginx/Docker/CI 镜像。`validator` 增加**栈/部署冲突检查**：提示词出现未选技术栈（否定/隔离句除外，如「不引入 FastAPI、不依赖 Nginx」）直接 fail；`no_cross_project` 对「真实项目数据（ZC-2604、ZC-2605 等）不得被评测/重置覆盖」这类隔离条款放行，真实引用他项目设计仍 fail。

### 6.7 V2 项目画布：依赖不是画上去的，是领域算出来的

- 画布不是自由拖拽的 workflow 编辑器，而是 **13 个 Agent 的只读拓扑 + 操作入口**：`app/agent_tools.py:edges()` 由 `registry.AGENTS[*].deps` 与 `registry.HANDOFFS` 生成 52 条边；按执行序相邻的 12 条为 `spine` 主链，其余 40 条为跨阶段引用；每条边带 `label` / `what`（来自 `HANDOFFS`，无交接文案时为空串）。
- 节点状态来自真实数据：`fresh`（提示词与当前档案/上下游/偏好/变更反馈状态一致）、`stale`（待重算，检查器给出原因）、`ready`（依赖就绪可生成）、`locked`（缺上游）、`pending`（未生成）。13 个 Agent 全部 `fresh` 时画布/工作台显示「全部就绪」。
- 点击节点：前端用 `canvas.edges` 的 `from/to` 计算上游、下游与 2 条热路径（直接 + 传递），高亮相关节点和边；检查器读取 `agents[*].prompt` 摘要（版本/tokens/预算/质量/generated_at/source）、6 类工具、4 个知识来源与 `deps`。
- 快捷动作：`重新生成`（单节点，自动记录 run）、`查看提示词` 跳流水线、`重算待办`（覆盖所有 stale 节点并进入变更闭环）、`全部重算`；操作结果在运行账本可追踪。
- 画布在 390 宽下降级为按阶段折叠的手风琴；桌面 5 列横向滚动/缩略，不要求拖拽或缩放。

### 6.8 V2 运行账本：每次生成都可审计

- 表：`ai_runs`（项目、kind、trigger、状态、计数、关联变更、错误、时间）+ `ai_run_steps`（run、序号、Agent、状态、版本/tokens/预算/质量、输入摘要、工具调用 JSON、耗时、错误、跳过原因）。
- 5 种 kind：`generate_all` 全量生成、`generate_agent` 单节点生成、`regenerate` 变更重算、`recalculate` 待办重算、`feedback_apply` 采纳建议并重算；trigger 区分 `ui / canvas / pipeline / changes / feedback / assistant / seed / test / api`。
- 状态：`success`（全部成功/跳过）、`partial`（有失败但有成功或保留项）、`failed`（全失败或运行级异常）；失败在步骤里保留错误信息，不再静默吞掉。`run_detail` 返回步骤列表；每步的 `tool_calls` 由 `agent_tools.build_step_tool_calls` 用真实档案/上游/校验结果生成（读档案、脱敏扫描、读上游产物、质检预算等），不是静态演示数据。
- 种子：主项目 3 条运行——1 条 `generate_all`（13 步）+ 2 条 `regenerate`（CHG-0001 与 CHG-0002，各 13 步、58 次工具调用）；运行时长是真实耗时（种子用确定时间戳，耗时几毫秒到几十毫秒，符合本地规则引擎）。
- API：`/api/projects/{id}/runs`（kind/trigger/status 筛选与计数）、`/api/runs/{run_id}`；写路径由 orchestrator 在生成/重算/采纳/助手自动重算处统一埋点，失败也会落一条 failed/partial run。运行记录不参与导出包，避免把内部调试信息混进交付物。

### 6.9 V2 工坊 Agent：LLM 提议，用户确认，服务端执行

- 参考 n8n 的 held actions + approval card：助手是一个右侧抽屉（桌面 420px、移动端全屏），30 次/会话/项目，支持历史会话、欢迎页快捷问题、消息流、工具调用折叠组与快捷追问。
- 只读工具自动执行：`get_project_progress`、`find_stale_or_blocked`、`get_evm_brief`、`explain_readiness`、`list_templates`；`run_generation` 作为低风险动作可自动执行（用户明确说「重算」时），并写入 `run_id`。
- 写操作先出草案，不直接改库：`propose_patch`（改档案）、`propose_generate_agent`（生成单工序）、`propose_apply_suggestions`（采纳建议）、`propose_feedback`（写反馈）→ 在会话里生成 `pending` 动作卡，输入框上方显示「待确认 N 项」托盘。只有 `POST /api/assistant/actions/{id}/confirm` 且 `decision=apply` 才执行；confirm 由服务端重新校验字段、掩码与元数据版本（`metadata_version` 过期 → `409`），因此模型无法绕过用户确认或直接注入数据。
- 动作状态机：`pending → done / rejected / superseded / failed`；重复确认/取消返回 `409 ACTION_DECIDED`；同一会话里同类新草案会 supersede 旧 pending（避免多张冲突卡）；动作保留 `payload`（不含原始敏感值，补丁写的是脱敏后的值）与 `result`。
- 改档动作确认后走真实 `update_project`：生成 CHG，影响面按字段依赖算出；随后助手可自动/半自动重算——对「重算受影响提示词 / 重算待办」这类请求直接调用 `generate_all` 并返回 run_id；跨过「确认 → 重算」两步需要用户再说一句，不偷偷跑。反馈确认后走真实 `add_feedback`，A13 标 stale 并提示重算。
- 助手引擎可插拔：未配置 `ZC_LLM_API_KEY` 时用确定性意图规划器（覆盖进度、EVM、stale、解释 Agent、改档、反馈、采纳建议、重算等），同样能用工具、出草案；配置后 LLM 只基于**工具结果与脱敏档案**组织/润色回复，意图与工具参数仍由服务端规则校验，失败自动回退。
- 会话持久化于 `assistant_sessions / assistant_messages / assistant_actions`，随项目/重置清理；`GET /api/assistant/session?project_id=` 读取，`POST /api/assistant/message` 发送，`POST /api/assistant/actions/{id}/confirm` 决策。接口细节见 [`docs/API-V2.md`](docs/API-V2.md)。

> n8n 的参考/吸收/不搬清单见 [`docs/N8N-NOTES.md`](docs/N8N-NOTES.md)。一句话：借的是「运行可见、动作待确认、工具可审计、节点可检查」的交互范式；不是把 n8n 的拖拽工作流或企业 Agent 平台搬进来。

### 6.10 V3 认证与授权：Cookie 会话 + CSRF + 三角色

- 账号：邮箱/手机 + 密码（PBKDF2-HMAC-SHA256，随机盐，60 万次迭代，常量时间比较）；邮箱/手机验证码（沙箱 TTL 300s，开发环境响应带 `dev_code` 便于演示）；微信/QQ 扫码 OAuth（沙箱一次性 `login_code`，前端轮询换会话；真实模式走适配器）；`zc_session` 为 HttpOnly + SameSite=Lax Cookie，HTTPS 下加 Secure；**写请求必须带 `X-ZC-CSRF`**（取自登录/`/api/auth/me` 的 `csrf_token`）。
- 角色：系统级 `admin` / `user`（`/api/admin/*` 仅 admin）；项目级 `owner` / `editor` / `viewer`（成员表 `project_members`）与 admin 兜底。`viewer` 可读不可写；非成员访问项目返回 403/404；项目列表按 `list_accessible_projects` 过滤（admin 全量）。
- 会话：`sessions` 表存 token 哈希、CSRF、过期（14 天）、User-Agent、IP；支持查看/注销单个会话与退出全部；改密/禁用后旧会话失效。登录失败限流（每账号/来源 5 次/10 分钟，内存滑动窗口 + 服务端错误码）。
- 演示账号：`demo@zhicheng.local`、`admin@zhicheng.local` 密码 `Demo@123456` / `Admin@123456`；`zhouyu@example.edu` 为社区互动账号。**生产部署必须改密码、设 `ZC_SECRET_KEY`、关沙箱。**

### 6.11 V3 文档导入建档：把开题报告变成 22 个字段

- `POST /api/intake/analyze` 接收 `{filename, content_type, content_b64}`（≤2MB；txt/md/docx/doc/pdf）。txt/md 直接解码；docx 用 `zipfile` 解 `word/document.xml` 并用 `ElementTree` 抽取段落；旧版 `.doc`（Word 97-2003 OLE）用 `app/legacy_doc.py` 纯 Python 解析（OLE 复合文档 + 片段表 + 表格行），并按魔数识别“OLE 伪装 `.docx` / ZIP 伪装 `.doc`”；pdf 用可选 `pypdf`（未安装时返回 `UNSUPPORTED_FORMAT` + 安装提示）。
- 抽取：标题/项目名、类型、课程档位、预算/实际成本/计划周/已过周/完成度、背景与目标、范围、实体、技术栈、干系人、交付物、验收标准、风险、约束、敏感字段、外部依赖、里程碑等 22 字段 + 扩展事实；识别项带 `source` 片段与置信度；未识别项进 `missing`，不编造；缺失技术栈给 warning 并建议默认栈。规则引擎先跑，配置 `ZC_LLM_API_KEY` 时可选让 LLM 在规则结果上补缺（失败回退）。
- 建项：前端把抽取结果回填 `newproject` 表单，用户确认/修改后 `POST /api/projects`（可带 `from_doc` 摘要）；服务端只保存抽取后的字段与来源元数据，不保存文档原文；文档中的敏感字段按既有脱敏规则入库/输出。

### 6.12 V3 社区：提示词 × 成果两栏对照，Star / Fork 可追溯

- 发布：owner/editor 或 admin 通过 `POST /api/projects/{id}/publish` 把项目发布为 `showcases`（标题、简介、标签≤5 个且每个≤12 字、README（手工 ≤20000 字，空则自动生成 ≤6000 字）、可见性 `public/private`、项目成果清单、附件）；`PATCH /api/community/showcases/{id}` 更新、`DELETE` 删除、`POST /api/community/showcases/{id}/refresh` 按当前项目刷新快照、`POST .../fork` Fork、`POST .../star` / `DELETE .../star` 收藏。同一项目再次发布更新同一分享；改为 private 会从公开列表/详情消失（仅作者与 admin 可见）。
- 详情数据：左栏是发布时的**提示词快照**（项目元数据 + 公开版本清单），右栏是 README、成果、图纸/导出摘要与附件；不暴露项目档案原文、脱敏前数据、运行账本或成员信息。Fork 只复制公开快照与项目档案的脱敏字段，形成新项目（`forked_from`），不复制钱包/密钥/执行/成员。
- Star 幂等（`showcase_stars` 唯一键）；Fork 计数真实；Fork 后的项目进「我的」并可继续编辑；不自动同步上游更新（有意保持快照语义）。
- 权限：私有/下架内容对非作者仅 404/403 语义，不泄露存在性；管理员后台可搜索、下架/恢复、查看统计。种子：2 个公开分享（demo）、1 个 Fork（周屿的 ZC-2603）、3 个 Star。
- 附件：`showcase_assets` 类型 `readme/mermaid/png/pdf/md/zip/drawio`，单文件 6MB、每分享最多 8 个；存储在本机 `data/uploads/`（非公开静态目录），下载走鉴权路由；图片在前端以 `blob:` URL 展示。

### 6.13 V3 钱包、积分与密钥：平台代付 vs 自带 Key

- 套餐：`p_start` 起步包 ¥10 / 1000 积分、`p_pro` 进阶包 ¥30 / 3200 积分（3000+200 赠送，种子默认）、`p_studio` 工作室包 ¥50 / 5500 积分（5000+500）、`p_team` 团队包 ¥100 / 11500 积分（10000+1500）；充值 1 元 = 100 积分；订单 `orders` + 流水 `credit_transactions` + 用户余额同事务记账；测试/管理员可走 `billing.grant_credits`。
- 支付：`POST /api/wallet/orders`（`{package_id, method}`；`GET /api/wallet/orders` 列表、`GET /api/wallet/orders/{id}` 详情、`DELETE` 或 `POST .../cancel` 取消）创建待支付订单并返回 `pay_url`（`/api/payments/sandbox?order_id=...` 可点的沙箱确认页）、`qr_svg` 与 `sandbox` 标记；沙箱下 `POST /api/payments/sandbox/confirm` `{order_id}`（或页面「模拟支付成功」）直接完成订单、入账、写流水。真实微信/QQ/支付宝/银行卡回调入口为 `POST /api/payments/callback/{provider}`，需对应商户凭据与验签适配器；本仓库对真实回调只提供占位（`ZC_PAY_SANDBOX=0` 时按传入 `provider/txn` 入账、不验签），沙箱开启时真实回调返回 `501 PAYMENT_NOT_CONFIGURED`，不会假装成功。生产上线前必须接入各渠道签名校验；订单状态机与幂等入账已由事务保护。
- 平台 API Key：`zc_...` 随机生成，DB 只存 SHA-256 哈希与 `zc_...` 前缀（列表显示 `zc_ab12…`），明文只在创建响应出现一次；可命名、可撤销；用于 Bridge API 的 `Authorization: Bearer zc_...`。`/api/ai/tasks` 等按 Key 所属用户鉴权，Key 不能访问账号/钱包管理接口。
- Provider Key（BYOK）：支持 DeepSeek / OpenAI / Moonshot / 通义千问 / 自定义 OpenAI 兼容端点；AES 级静态加密（`secure.py`：HMAC-SHA256 计数器模式 + Encrypt-then-MAC；主密钥来自 `ZC_SECRET_KEY` 或 `data/.secret_key`，0600），API 永不回显原文，只返回掩码 `sk-...abcd` 与状态；`/api/keys/providers/{id}/test` 可测试连通性（默认不对外发请求，测试走真实端点）。**BYOK 执行不扣平台积分。**
- 计费口径：若使用平台积分执行，按模型实际 token 计费 `credits = max(1, ceil((input_tokens + 2×output_tokens) / 1000))`（约 1 积分/千 token 输入、2 积分/千 token 输出），预检余额不足返回 `402 INSUFFICIENT_CREDITS`；`byok` 与 `demo` 记 0；流水带 `ref_type/ref_id` 可追溯。执行失败不扣费；执行记录保留 token、耗时、模式与错误。
- 执行模式：`demo`（本地演示引擎，确定性摘要，免费，离线可用）、`byok`（用户自己的 Provider Key，OpenAI 兼容 `/chat/completions` 调用，不扣积分，失败自动回退 demo 并标注）、`platform`（平台代付 Key + 积分，未配置平台 Key 返回 503 `PLATFORM_LLM_NOT_CONFIGURED`）。默认 AI 设置为 `demo`（保持 V2 离线行为）。

### 6.14 V3 AI 同步执行：平台内异步 + Bridge API + MCP（外部 AI 认领）

- 目标：用户把生成的提示词交给**自己的 AI**（Claude Code、Cursor、Agent 框架等）实际执行，并把结果回收到工坊——而不是只能复制粘贴。
- `ai_executions`：`POST /api/projects/{id}/executions`（`{agent_key?, instruction?, source: demo|byok|platform, provider_key_id?, model?, prompt?}`，也兼容 `mode` 字段；`agent_key` 省略时默认当前待办/首个工序）创建并异步执行（返回 202 `{execution}`）；`GET /api/projects/{id}/executions?agent_key=&limit=` 列表（不含 output 全文，含 `output_excerpt`）；`GET /api/executions/{id}` 详情（含 output 全文）；`DELETE /api/executions/{id}` 删除（仅本人/管理员）。异步任务用线程执行，状态 `pending/running/done/failed`，前端 `execute.js` 弹层轮询；执行结果可发布为社区成果（附件/成果条目）或复制。
- **Bridge API**（供外部 AI 认领）：项目所有者用平台 API Key 创建任务 `POST /api/ai/tasks`（`{project_id, agent_key, instruction?, title?}`）→ 201 `{task}`（含任务摘要、`prompt_excerpt`、`prompt_chars` 与 `mcp` 提示；**不返回 prompt_text 全文**）；`GET /api/ai/tasks` 列表（不含 `prompt_text`）；`POST /api/ai/tasks/{id}/claim` 认领（返回 `prompt_text`、版本、项目摘要；同一任务只能被一个认领者拿到，认领后 `claimed`）；`POST /api/ai/tasks/{id}/result` 回传 `{status: done|failed, output|result_text, error?, model?, provider?, input_tokens?, output_tokens?}`；回传后任务 `done/failed` 并生成 `ai_executions` 记录（`source:"bridge"`，可带 `execution_id`）。
- **MCP Server**：`tools/mcp_server.py` 为 JSON-RPC stdio MCP 服务（兼容 Claude Desktop / Cursor / Claude Code 等 `mcpServers` 配置），7 个工具：`zc_list_projects`、`zc_get_prompt`、`zc_create_task`、`zc_list_tasks`、`zc_claim_task`、`zc_submit_result`、`zc_get_execution`；环境变量 `ZC_BASE_URL` + `ZC_API_KEY`；`GET /api/ai/mcp` 返回可直接粘贴的 `mcpServers` 配置（含当前 `base_url` 与占位 Key）。MCP 只调用 Bridge/普通 API，不直接读 SQLite。
- 权限：Bridge/执行都用 API Key（Bearer）鉴权，作用域为单用户；`POST /api/ai/tasks` 返回给外部 AI 的提示词是脱敏后的公开版本；任务/执行结果按所属用户过滤；管理员可看汇总。

### 6.15 V3 管理后台与运营画像

- `/api/admin/overview`（单层扁平 JSON：`users/projects/showcases/orders/revenue/executions` 等统计）、`/api/admin/users`（搜索/分页/角色/状态）、`PATCH /api/admin/users/{id}`（改角色、启用/禁用；不能降级/禁用自己）、`/api/admin/orders`（按状态筛选的资金流水视图，含收入/退款积分汇总；本版不提供真实退款操作）、`GET/PATCH /api/admin/showcases`（搜索/下架/恢复）。前端 `#/admin` 四分区：总览、用户、订单、社区内容。
- 管理操作即时生效：禁用用户会清其会话；下架内容从公开列表/详情消失但保留数据可恢复；管理员不能读取用户 Provider Key 明文（任何接口都不回显）。本版管理动作未单列审计日志表，操作结果体现在用户状态/分享状态/订单状态与流水上；生产环境建议补管理员审计日志。
- 运营小指标：充值收入（已支付订单）、积分消耗（平台模式执行流水）、社区 Star/Fork 与发布数、注册用户/项目数；种子初始为 3 用户、3 项目、2 分享、1 笔已支付订单。

### 6.16 V3.1 提示词缓存命中：共享前缀 + 缓存键 + 执行计费

- **为什么能命中**：13 条提示词原本各自把「项目背景、范围、实体、约束」整段重写一遍，且文首放生成时间与版本，任何一次重生成都会改变字节前缀。V3.1 把 13 条提示词重排为三段：**共享缓存前缀**（项目快照 7 个共享字段的脱敏值 + 全局硬约束/禁止项/验收基准/档位说明）→ **工序正文**（角色、任务、上游、评分点、验收、格式、下一步）→ **易变尾注**（生成时间、上下文指纹、前缀 key、`ZC-BIND`）。共享字段取 13 个 Agent 输入的交集：`name`、`project_type`、`course_profile`、`description`、`scope`、`entities`、`extra_requirements`（脱敏后值）。
- **前缀 key 与对齐**：`key = zc1:<项目码>:<sha256(共享快照)>`；`prefix_tokens` 为前缀估算 token，`prefix_hash` 为前缀完整哈希（留痕与审计用）。**切档（精简/标准/精细）与重生成不会改变 key**；只有共享字段值或脱敏摘要变化才换 key。`presenter._cache_view` 逐 Agent 解析文首 `ZC-CACHE` 标记（要求 `at_start` 且 `parsed.key == 当前期望键`）判定 `aligned`，计算 `saved = prefix_tokens × (aligned - 1)`（单条已包含 1 次前缀，再生成同前缀才省）、`prefix_share = prefix_tokens × aligned / total_tokens`；避免“省了 13 条”式夸大。种子主项目：1,181 tokens × 13 对齐、总 60,732、预计节省 14,172（23.3%）。
- **校验与失效**：`compiler` 在正文后解析 `<!-- ZC-CACHE key=... prefix_tokens=... prefix_chars=... --> ... <!-- /ZC-CACHE -->` 并写入 `generation_meta.cache`（key/prefix_hash/prefix_tokens/prefix_chars/layout=`zc-cache-v1`），`context_hash` 升级为 `zc-ctx-v2`；`validator` 新增「共享缓存前缀」检查（缺失/标记残缺直接 fail），角色检查放宽为「前 600 字符内名称 + 前 300 字符内编号」；版式升级的旧提示词会显示「提示词版式已升级（新增共享缓存前缀），建议重新生成」。
- **执行命中与计费**：AI 执行读取 provider 真实 usage——DeepSeek `prompt_cache_hit_tokens`、OpenAI `prompt_tokens_details.cached_tokens`、通用 `cached_tokens` / `cache_read_input_tokens`（`llm.cache_usage_tokens`）；demo 引擎按“文首真实完整前缀标记”模拟 `cached_tokens=min(prefix, input)` 并标注「演示引擎模拟」；BYOK/platform 不伪造。`billing` 对命中缓存的输入按 10% 计费（`CACHE_HIT_DISCOUNT=0.1`，整数 0.1-token 运算避免浮点误差），`cache_savings_credits = 旧公式成本 − 折后成本`；`ai_executions.cached_tokens` 落库并兼容旧库 `ALTER TABLE`。执行视图新增 `cached_tokens / cache_hit / cache_hit_rate / cache_savings_credits`；Bridge `submit_task_result` 可带 `cached_tokens|prompt_tokens|completion_tokens|usage`，MCP `zc_submit_result` 透传。
- **对既有能力的影响**：生成/变更/反馈/状态机不变；`prompt_res["tokens"]`、历史版本与导出内容改为新布局；`/api/meta.cache`、`/api/projects/{id}.cache`、`/api/projects/{id}.prompts[].cache`、`/api/projects/{id}/executions` 与 `runs` 步骤增加缓存视图；`GET /api/health` 的 `features.prompt_cache=true`。旧提示词无需迁移：重新生成即得新布局；`generation_meta` 版本缺失的旧行按旧版处理。

---

## 7. 架构与目录

```
zhicheng-prompt-workshop/
├─ run.py                    入口：参数解析、自动种子、启动服务、可选打开浏览器
├─ app/
│  ├─ server.py              V3 服务端：ThreadingHTTPServer、路由、Cookie/CSRF/API Key 鉴权、角色校验、静态与下载
│  ├─ orchestrator.py        业务用例：建项/改档/变更/生成/闭环/反馈/采纳/重置；统一埋运行记录
│  ├─ runtime.py             V2 运行账本：RunRecorder（start/step/finish）、run 公开视图、kind/trigger/status
│  ├─ assistant.py           V2 工坊 Agent：确定性意图规划、10 个工具、草案/确认状态机、可选 LLM 润色
│  ├─ agent_tools.py         V2 工具与依赖边：52 条边、6 类 Agent 工具、4 个知识来源、step tool_calls
│  ├─ presenter.py           展示层：脱敏视图、stale 判定、next_action、canvas/runs/assistant 读模型、V3 owner/role/published/meta、V3.1 缓存视图
│  ├─ exporter.py            ZIP 交付包（提示词 + 图纸 + 报告 + 档案 + 历史）
│  ├─ compiler.py            上下文组装、共享前缀解析、指纹、上游摘要、预算/缓存元数据
│  ├─ prompt_cache.py        V3.1 缓存契约：前缀构建/解析/ZC-CACHE 标记、key/prefix_hash、cache_summary、成本口径
│  ├─ validator.py           11 类质检（含共享前缀完整性）、100 分制、warn/fail 语义
│  ├─ ai.py                  V2 可选润色（保留缓存前缀与绑定标记；失败回退；不配置则零外网）
│  ├─ llm.py                 V3 多 Provider 适配：演示 / BYOK（OpenAI 兼容）/ 平台积分凭证 + 真实缓存 usage 解析
│  ├─ secure.py              V3 安全原语：PBKDF2 密码、HMAC-SHA256 CTR + Encrypt-then-MAC、令牌/密钥哈希、密钥掩码
│  ├─ auth.py                V3 账号：邮箱/手机 + 密码、验证码、微信/QQ 扫码、会话、管理员用户管理
│  ├─ rbac.py                V3 角色与项目成员：admin/user、owner/editor/viewer、作用域校验
│  ├─ qr.py                  V3 纯 Python 二维码 SVG（vendored `qrcode`，无外网依赖）
│  ├─ billing.py             V3 钱包/套餐/订单/流水/API Key/Provider Key/AI 设置/管理统计
│  ├─ community.py           V3 社区：发布/列表/详情/Star/Fork/成果/附件/管理员下架
│  ├─ intake.py              V3 文档导入：txt/md/docx/doc/pdf → 22 字段抽取（规则 + 可选 LLM 补缺）
│  ├─ legacy_doc.py          旧版 .doc（Word 97-2003 OLE）纯 Python 解析：CFB/片段表/表格行 → 文本
│  ├─ executor.py            V3 执行（demo/byok/platform）、Bridge 任务、MCP 配置
│  ├─ store.py               SQLite：V3 表（users/sessions/showcases/orders/wallets/ai_*/...）+ 迁移
│  ├─ services.py            校验、设置、影响面、字段 diff、反馈建议、摘要
│  ├─ registry.py            单一事实源：Agent/阶段/评分点/门禁/字段/选项/模板/交接/影响
│  ├─ seed.py                V3.1 种子：3 用户 / 3 项目 / 2 分享 / 订单 / 会员与密钥结构；提示词按新缓存版式现场生成 + 重置
│  ├─ engine/                masking / evm / mermaid / drawio / diagrams
│  ├─ content/               common + 13 个 Builder（initiation/design/build/assure/retro）
│  ├─ vendor/qrcode/         vendored 纯 Python 二维码库（离线生成 SVG）
│  └─ errors.py              ApiError 统一错误
├─ tools/mcp_server.py       V3 MCP stdio 服务：7 个 zc_* 工具（Bridge API 客户端）
├─ web/                      原生 ES Modules 前端（无构建）
│  ├─ index.html
│  ├─ assets/                app, api, auth, store, ui, form, icons, markdown, constants, newproject,
│  │                         members, publish, execute, runflow, v3ui, cacheui（V3.1 缓存 UI）, view-utils, events,
│  │                         assistant（V2 抽屉）, views/*（overview/canvas/pipeline/diagrams/evm/changes/feedback/runs/profile/
│  │                         login/community/account/admin）
│  ├─ assets/styles.css      墨绿 + 米白 + 朱砂印章视觉；V2 画布/运行/助手；V3 登录/社区/钱包/后台；1440/390 响应式
│  └─ vendor/mermaid.min.js  本地 Mermaid（离线渲染）
├─ docs/                     AI-PROMPT.md / DESIGN.md / SPEC.md / API.md / API-V2.md / API-V3.md
│  ├─ CACHE.md / V3-VERIFY.md / V3-BRIEF.md / UI-BRIEF.md / UI-BRIEF-V2.md / N8N-NOTES.md
│  ├─ prompt-samples/        4 份真实提示词样例（V3.1 版式）
│  ├─ screenshots/           验收截图（V3.1 / V3 / V2 / V1 归档）
│  └─ AI-PROMPT.md           ★ 可直接喂给 AI 的最终系统设计稿
├─ tests/                    492 个测试（14 个 test_*.py：内容/图纸/HTTP/V2 核心/V2 HTTP/V3 鉴权/计费/社区/导入/旧版 .doc/执行/缓存执行/缓存 HTTP）+ V3 冒烟 / E2E 脚本与留档
├─ data/                     运行时生成：workshop.db / community_assets/ / .secret_key（勿公开；含脱敏前测试数据）
├─ dist/                     实测导出包 zhicheng-ZC-2601-demo.zip
└─ README.md
```

- **零构建前端**：原生 ES Modules + 手写 CSS；Mermaid 本地化；无 CDN/外链字体请求（使用系统字体栈）。
- **Python 侧极少依赖**：除 vendored `qrcode`（二维码 SVG）与可选 `pypdf`（PDF 文档导入）外，全部为标准库；`unittest` 测试；无 SQLAlchemy/Redis/Celery 等外部服务。
- **单一事实源**：`app/registry.py` 同时驱动后端与 `/api/meta`，前端不复制业务规则；V2 的 52 条边、Agent 工具/知识与运行 kind/trigger/status 也从 `agent_tools` / `registry` / `runtime` 的 `/api/meta` 下发。
- **确定性 + 可控 AI**：13 个 Builder 是纯函数；同一档案/偏好/变更/反馈状态 → 同一正文与指纹；V2 助手与 V3 工坊 Agent 的意图/动作参数由服务端规则决定；V3 执行默认 `demo` 离线模式，BYOK/平台模式明确标注来源，失败回退 demo 并记录。
- **安全默认**：本地沙箱（`ZC_AUTH_SANDBOX=1`、`ZC_PAY_SANDBOX=1`）；密码 PBKDF2、会话/CSRF、API Key 哈希、Provider Key 静态加密、上传隔离在 `data/uploads`；真实 OAuth/支付回调为生产适配器边界而非默认可用。
- **单库可重置**：SQLite 一个文件装下账号、会话、项目、提示词、变更、反馈、运行、社区、订单、执行与助手会话；`POST /api/demo/reset`（demo 账号或 admin + CSRF）恢复种子，适合课程演示与验收。

更细的工程说明（预标记闭环算法、指纹覆盖、状态机、缺陷与取舍）见 [`docs/DESIGN.md`](docs/DESIGN.md)；接口契约见 [`docs/API.md`](docs/API.md)、[`docs/API-V2.md`](docs/API-V2.md)、[`docs/API-V3.md`](docs/API-V3.md)；V3.1 缓存口径见 [`docs/CACHE.md`](docs/CACHE.md)；V3/V3.1 范围与验收见 [`docs/V3-BRIEF.md`](docs/V3-BRIEF.md)、[`docs/V3-VERIFY.md`](docs/V3-VERIFY.md)；V2 前端交互与 n8n 参考见 [`docs/UI-BRIEF-V2.md`](docs/UI-BRIEF-V2.md)、[`docs/N8N-NOTES.md`](docs/N8N-NOTES.md)。

---

## 8. 种子数据与演示状态

| 项 | 主项目「拾光集市 · 校园二手交易平台」 | 次项目「实验室设备预约系统」 |
|---|---|---|
| 编号 / 模板 | ZC-2601 / 校园二手交易 | ZC-2602 / 实验室设备预约 |
| 课程/标准 | 软件工程 + 项目管理（双标准） | 软件工程（单标准） |
| 技术栈 | Vue 3 + Vite + Pinia / Python + FastAPI + SQLAlchemy / PostgreSQL 16 / 容器化 | Vue 3 / Spring Boot / MySQL 8 / 单机部署 |
| 档案 | 预算 6400、实际 4100、计划 12 周/已过 8 周、完成 55%、含评价信用与信用记录 | 预算 3200、实际 1500、计划 8 周/已过 4 周、完成 45% |
| 提示词 | 13/13；A01/A02 v2，A03–A13 v3；全部 fresh、质检 100；V3.1 版式（共享前缀 + 正文 + 尾注），单条 4,246–4,930 tokens | 5/13（A01–A05 v1）；A06 待生成（依赖已就绪），A07–A13 未生成（上游未就绪）；5 条均带 V3.1 前缀 |
| 缓存前缀（V3.1） | key `zc1:ZC-2601:bbfa82e76f`；prefix 1,181 tokens / 1,480 字符；对齐 13/13；总 60,732 tokens；预计节省 14,172（23.3%）；前缀占比 25.3% | key `zc1:ZC-2602:...`；prefix 1,126 tokens；对齐 5/5；总 23,266；预计节省 4,504（19.4%） |
| 变更 | 2 个均已闭环：CHG-0001（预算，影响 11 项）、CHG-0002（范围/实体/背景，影响 13 项） | 无 |
| 反馈/建议 | 5 条反馈、均分 2.8；5 条建议待采纳 | 无 |
| 图纸 | 5/5 校验通过、可渲染 | 5 图可生成（A04 已完成） |
| 脱敏 | 3 处（姓名/手机号/邮箱）；原文仅本地库 | 无 PII |
| 导出 | 52 项、约 277KB（实测） | 5 提示词 + 5 图 |
| 运行账本（V2） | 3 条：全量生成 ×1 + 变更重算 ×2（共 39 步、58 次工具调用） | 1 条：全量生成 A01–A05（5 步） |
| 画布（V2） | 13 节点、52 边（12 主链 + 40 跨阶段引用）、13 fresh、版本总数 37 | 5 节点已生成、A06 ready、A07–A13 locked |
| 助手（V2） | 初始无会话/无待确认动作；重置即清空 | 同左 |
| 账号（V3） | `demo@zhicheng.local`（user，演示用户，`Demo@123456`）；`admin@zhicheng.local`（admin，`Admin@123456`）；`zhouyu@example.edu`（user，周屿，`Demo@123456`，社区互动/Fork 作者） | 同库共享 |
| 社区（V3） | 1 个公开分享「拾光集市·校园二手交易平台」：13 条提示词快照 + 2 项成果 + 2 Star + 1 Fork；作者为林同学（demo） | 1 个公开分享「实验室设备预约系统·课程设计」：5 条提示词快照；1 Star；0 成果 |
| Fork 项目 | ZC-2603「拾光集市 · 我的 Fork」由周屿 Fork 自公开分享，可登录 `zhouyu@example.edu` 编辑 | — |
| 钱包/订单（V3） | demo 余额 3280 积分；1 笔已支付订单 `p_pro`（¥30 → 3200 积分）及对应流水；无待支付/退款 | admin 500 积分、周屿 200 积分 |
| 密钥/执行（V3） | 干净种子无 API Key、无 Provider Key、无执行记录/外部任务；AI 设置默认 `demo`（离线演示） | 同左 |

种子用「相对当前时间」的时间线（T−8d 建档 → T−3d 反馈 → T−2d 第一次变更 → T−1h 第二次变更），任何时刻启动都自然呈现「最近更新 / 历史归档 / 闭环记录」，且截图状态稳定可复现。V3 的 3 个账号、2 个分享、1 个 Fork 项目、1 笔订单在每次重置时一并重建（`POST /api/demo/reset`，仅 demo 账号或 admin + CSRF；保留当前登录用户会话）。V3.1 起种子提示词**不再存静态文本**，而是按当前版式经 `orchestrator` 真实生成（一次 `generate_all` 运行）；因此种子 token 随版式/内容调整而变化，`data/workshop.db` 在旧库升级后需 `--reset` 或重新生成才会切换为新版式（旧提示词仍可读，会提示版式已升级）。

> 自动化测试：多数 V3 模块测试使用临时 DB/临时资产目录，不碰 `data/workshop.db`；HTTP 集成测试（`test_http_api`、`test_v2_http`）需要 8787 可访问，会以 demo 账号登录并在结尾 reset；V3 的 HTTP 集成由独立冒烟 `tests/_v3_smoke.py` 在临时库/端口上覆盖。若你做了自定义操作，左下角「重置演示数据」即可回到干净种子态。

---

## 9. 测试与验收

```powershell
# 全量（507 tests；HTTP 集成测试需先启动 8787 并保持干净种子）
python -m unittest discover -s tests -p "test_*.py"

# 分层
python -m unittest tests.test_content_a -v       # A01–A05 内容与预算（6）
python -m unittest tests.test_content_b -v       # A06–A13 内容与预算（7）
python -m unittest tests.test_diagrams -v        # 五图引擎/Mermaid/DrawIO/渲染（83）
python -m unittest tests.test_http_api -v        # v1 HTTP 生命周期/错误码/导出/重置（5）
python -m unittest tests.test_v2_core -v         # V2 画布/运行账本/助手状态机（5）
python -m unittest tests.test_v2_http -v         # V2 HTTP 集成（3）
python -m unittest tests.test_v3_auth -v         # V3 鉴权/会话/角色/成员/扫码（70）
python -m unittest tests.test_v3_billing -v      # V3 钱包/订单/流水/API Key/Provider Key/AI 设置（123）
python -m unittest tests.test_v3_community -v    # V3 社区/Star/Fork/成果/附件/下架（40）
python -m unittest tests.test_v3_intake -v       # V3 文档导入：txt/md/docx/doc/pdf 抽取（35）
python -m unittest tests.test_legacy_doc -v      # 旧版 .doc 解析 / OLE 伪装 / RTF 与损坏文件（15）
python -m unittest tests.test_v3_exec -v         # V3 执行/Bridge 任务/计费口径/MCP（49）
python -m unittest tests.test_v3_cache_exec -v   # V3.1 缓存 usage 解析/折扣计费/demo 命中/Bridge 透传（45）
python -m unittest tests.test_v3_cache_api -v    # V3.1 缓存 HTTP：meta/health、种子对齐、切档、字段变化、单节点、demo 执行（6）
python -m unittest tests.test_acceptance_fixes -v # V3.2 验收修复回归：跨项目误报/技术栈/AC/TCPI/掩码/预算（15）
```

| 验证项 | 证据 |
|---|---|
| 507 个自动化测试 | `python -m unittest discover -s tests -p "test_*.py"`；覆盖 V1 内容/图纸/HTTP、V2 画布/运行/助手、V3 鉴权（70）/计费（123）/社区（40）/导入（35）/旧版 `.doc`（15）/执行（49）、V3.1 缓存执行（45）/缓存 HTTP（6）、V3.2 验收修复（15）；V3/V3.1 模块测试使用临时 DB 与临时资产目录，HTTP 集成测试以 demo 登录适配并重置；V3 HTTP 另由独立冒烟 52 项覆盖 |
| V3.2 真实端到端验收（新增） | 用真实文档建档 → 13 条提示词 → AI 执行 → 反馈 → 变更 → 复盘，逐条人工审计并与两份不同项目交叉验证：基线 0/13 条 100 分、10 条超 5000；修复后 ZC-2607 13/13 条 100 分、4,558–4,992 tokens、合计 63,202，ZC-2608/2609 全部 100 分且 ≤5000；三项目 **39/39**；证据 `docs/acceptance/`（`REPORT.md`、`PRIORITIES.md`、`after/summary.json`、`baseline/`、`sample-b/`、`sample-c/`、`evidence/`） |
| 真实 HTTP 服务 | `run.py` 启动后 `GET /api/health` 返回 `{ok:true, version:"3.1.0", version_3:true, features:{auth:true, community:true, billing:true, intake:true, ai_execution:true, prompt_cache:true}, ...}`；`tests/_out_http.txt`、`tests/_out_v2.txt`、`tests/_out_all.txt`、`tests/_out_v3_smoke.txt`、`tests/_out_v3/v31-report.json`、`tests/_out_v3/v31-summary.md` 留档 |
| V3.1 缓存命中（新增） | `tests/test_v3_cache_exec.py` 45 项 + `tests/test_v3_cache_api.py` 6 项（切档/字段变更/单节点/执行解码）+ 浏览器 E2E `tests/_v31_e2e.js` **55/55 PASS**（0 console / 0 pageerror / 0 网络异常，37.8s）：缓存带 1,181 / 14,172 / 23.3% / 25.3% / 对齐 13/13、13 行 chip、阅读器前缀 pill、原文 ZC-CACHE、13 条前 1200 字符逐字相同、`prefix_chars=1,480`、画布检查器、执行/Bridge 徽章、390、收尾 reset；详见 §14.1 |
| V3 浏览器 E2E | `tests/_v3_e2e.js`：登录/注册/扫码 → 文档导入 → 社区发布/两栏详情/Star/Fork → 钱包充值/支付 → API Key/Provider Key/AI 设置 → demo 执行 → Bridge/API Key 任务 → 成员/角色只读 → 管理后台 → 移动端；**147/147 PASS，0 pageerror / 0 console error / 0 失败请求**；全量结果见 §14.2；截图 `docs/screenshots/v3-*`。BYOK/平台执行口径由模块测试与独立冒烟覆盖（无真实厂商 Key） |
| V1/V2 浏览器交互（回归） | V1 全链路 51/51、移动端 21/21；V2 画布/运行/助手 E2E 71/71；V3.1 脚本内含 V2 回归并全绿；见 §14.3 留档与 `tests/_out_*.txt`、`docs/screenshots/` |
| 独立冒烟 | 独立临时 DB/临时端口 + 真实 MCP 子进程的 API 冒烟 `tests/_v3_smoke.py` **52/52**（健康、鉴权、角色、成员、导入、社区、支付、密钥、执行、Bridge、MCP、管理、重置、越权与清理）；`tests/_out_v3_smoke.txt` 留档 |
| 图纸 | 种子 5 图 Mermaid 实渲；Playwright 多项目渲染；DrawIO XML 校验 |
| 导出 | 主项目 ZIP 52 项，含 13 `.md`（V3.1 版式含共享前缀）、5 Mermaid、5 DrawIO、质量报告、档案、变更/反馈/历史；`dist/zhicheng-ZC-2601-demo.zip` 为 V2 时代留档，V3.1 版式可现场重新导出 |
| 种子验收 | 主项目 13 fresh × 100 分；A13 4930；CHG-0002 resolved 13/13；次项目 5 条；5 建议；EVM 数值与 A03/页面一致；V3.1 缓存 key `zc1:ZC-2601:bbfa82e76f`、prefix 1,181/1,480 chars、对齐 13/13、总 60,732、预计节省 14,172（V3.1 旧库；V3.2 新种子合计约 53.7k、节省占比 26.4%，见 §17.3）；V3 种子 3 用户/3 项目/2 分享/1 订单/Fork 项目/干净钱包与密钥 |
| 脱敏 | 种子 PII 不出现在提示词/图纸/导出/API 响应；脱敏报告 3 条；V3 公开分享/社区快照/附件不泄露档案原文与敏感字段 |
| 支付/登录边界 | 沙箱验证码/扫码/支付确认可完整演示；`ZC_AUTH_SANDBOX=0`、`ZC_PAY_SANDBOX=0` 与真实回调/真实 OAuth 为**适配器占位**，未在无商户凭据环境进行真实交易验证（见 §11） |

> 浏览器/E2E 测试依赖本机 Chromium（Playwright）；`tests/test_diagrams.py` 的渲染子集在无浏览器环境会按设计跳过/降级，纯语法校验始终执行。V3 模块测试使用临时库；`test_http_api`、`test_v2_http` 等 HTTP 集成测试访问本机 8787 的演示数据并重置；`test_content_b` 读取 `data/workshop.db` 的干净种子（跑全量前请先重置演示数据）。

更完整的测试矩阵与缺陷修复记录见 [`docs/DESIGN.md`](docs/DESIGN.md) §8（V1）、§13（V2）、§14（V3）与 §15（V3.1）。

---

## 10. 给 AI 用的开发稿

- 完整版：[`docs/AI-PROMPT.md`](docs/AI-PROMPT.md)（约 59KB）——系统定位/目标/非目标、双标准与评分点、13 Agent 与串行链路、输入输出与防串项、预算与精简、Mermaid/DrawIO、安全/鲁棒/运维、数据库与日志、测试驱动、EVM、文档对齐、变更感知、脱敏、反馈闭环、技术栈、模块边界、种子、验收标准、风险、开工指令、短版摘要。**这是 v1 的完整产品与系统设计稿**，复制整段即可让 AI 继续细化或重写。
- **V2 增量稿**（在 v1 基础上加画布 / 运行账本 / 工坊 Agent）：接口契约 [`docs/API-V2.md`](docs/API-V2.md)（v1 的 `docs/API.md` 仍兼容，新增字段/端点见 V2）；前端交互与验收清单 [`docs/UI-BRIEF-V2.md`](docs/UI-BRIEF-V2.md)；n8n 参考与取舍 [`docs/N8N-NOTES.md`](docs/N8N-NOTES.md)。
- **V3 增量稿**（账号/登录、文档导入、社区、钱包与密钥、AI 执行/Bridge/MCP、成员与后台）：范围与验收 [`docs/V3-BRIEF.md`](docs/V3-BRIEF.md)；完整接口契约 [`docs/API-V3.md`](docs/API-V3.md)；安全/计费/支付边界与模块分工见 `docs/DESIGN.md` §14。把 V3 三份连同 AI-PROMPT、API-V2 一起交给 AI，就能复现 V3 并继续迭代。
- **V3.1 增量稿**（提示词缓存命中）：缓存版式/键/对齐/节省/计费口径 [`docs/CACHE.md`](docs/CACHE.md)；接口字段在 `docs/API-V3.md` §4.11 / §5.6；实现记录 `docs/DESIGN.md` §15；验收证据 `docs/V3-VERIFY.md` §9。把 CACHE.md 连同 V3 契约交给 AI，就能复现缓存改造。
- 短版摘要也在 `AI-PROMPT.md` 末尾，方便直接贴进对话；需要 AI 产代码时，把「开工指令」连同完整稿一起发送即可。
- 本仓库的 `app/` + `web/` 就是这份稿子的一次落地实现，可作为 AI 继续迭代的基线；若 AI 生成结果与现状冲突，优先以 `docs/API.md`、`docs/API-V2.md`、`docs/API-V3.md`、`docs/CACHE.md`、`docs/V3-BRIEF.md`、`docs/SPEC.md`、`app/registry.py`、`app/agent_tools.py`、`app/prompt_cache.py` 为契约。

---

## 11. 已知限制

- 单机本地原型：V3 已有账号、角色、项目成员、社区、钱包与执行，但仍是**单机单进程**定位（SQLite + 线程异步 + 内存限流），没有反向代理/TLS/多实例/对象存储/消息队列；默认绑定 `127.0.0.1`，不要直接暴露公网或用于真实收费。生产化见 §11 V3 限制与 §12。
- 安全审计/漏洞扫描/等保均为**提示词要求与规则校验**，不是真实扫描器或合规认证；EVM 为课程/演示口径（非财务级核算）。
- 脱敏是规则/词典级（含常见 PII 与密钥模式），不等同于生产级 DLP/NER；原始数据仍存在本地 SQLite，请勿录入真实敏感信息。
- Mermaid/DrawIO 校验为语法与结构级，不保证所有版本渲染器 100% 兼容；复杂业务图仍需人工润色。
- 内容由确定性 Builder 生成，事实与约束可靠，但文字风格固定；可选 LLM 润色只改表达、不改事实，效果依赖模型；未配置 Key 时完全离线。
- 评分点为通用软件工程/PMBOK 抽象，不包含具体院校老师的私有评分细则；可改 `registry.RUBRIC` 与内容 Builder 适配。
- 提示词精简以标准档 ≤5000 为内容约束；V3.1 种子 A13 当前 4930/5000（余量 70 tokens）、A01 4893、A05 4890，继续加内容需先压缩；预算/前缀 token 均为本地确定性估算，与具体模型 tokenizer 存在偏差，按 15% 容差吸收。
- 未实现：评论/关注/站内消息、PDF/Word 文档导出（当前为 Markdown + Mermaid + DrawIO + ZIP）、真实项目代码生成/执行、LLM 语义版反馈分析（当前为规则引擎）、实时协作/WebSocket 进度。
- **V2 限制**：
  - 画布是**只读拓扑 + 操作入口**，不支持拖拽/连线/缩放编辑；52 条边由 `registry` 领域依赖固定；移动端降级为按阶段手风琴。这是有意的边界——13 步课程流程不该被连错。
  - 运行账本是**同步执行**（请求内完成），没有后台队列、运行中取消、失败重试按钮；耗时是本地规则引擎的真实毫秒级值，不代表接 LLM 后的延迟。种子不预置失败 run；失败/部分完成是真实失败路径（由 `test_v2_core` 的故障注入测试覆盖）。
  - 工坊 Agent 目前是「单项目、单会话、确定性规划 + 可选 LLM 润色」：没有多会话列表、附件、语音、流式输出；LLM 只润色，不能自由决定动作参数或绕过确认；意图识别是规则/关键词驱动，不是通用对话模型。
  - HITL 动作覆盖改档案、单工序生成、采纳建议、写反馈四类；没有多级审批、预算/成本阈值控制、企业审计；confirm 的 409 保护基于动作状态与 `metadata_version`，不防同浏览器多标签并发点击的极端竞态（最后一次 confirm 生效，另一次 409）。
  - 运行记录/助手会话不进入 ZIP 导出包；`POST /api/demo/reset` 会清空运行与助手会话。
  - 没有搬 n8n 的渠道/触发器/子 Agent/MCP/记忆/评测/草稿发布态，也没有复制 n8n 代码；只是交互范式参考（见 `docs/N8N-NOTES.md`）。
- **V3 限制（重要，按真实落地边界写在前面）**：
  - **真实登录/支付未实测**：邮箱/手机验证码、微信/QQ 扫码、微信/QQ/支付宝/银行卡支付默认走**本地沙箱**（可完整演示流程与状态机）；`ZC_AUTH_SANDBOX=0` 时微信/QQ OAuth 需要 `ZC_WECHAT_APPID/SECRET`、`ZC_QQ_APPID/SECRET` 等并在平台登记回调，未在无凭据环境验证真实授权；`ZC_PAY_SANDBOX=0` 时 `/api/payments/callback/{provider}` 是**占位实现**（按传入 `provider/txn` 入账、不验签），未接真实商户证书与回调验签，**不可用于真实收款**。上线前必须补各渠道 SDK/验签/对账/退款与风控。
  - **密钥保管**：Provider Key 用本地主密钥（`ZC_SECRET_KEY` 或 `data/.secret_key`）做静态加密；主密钥与数据库在同一台机器时只防“库文件泄露读明文”，不防主机被控；生产应换 KMS/HSM、做密钥轮换与访问审计；当前无密钥轮换 UI、无团队共享 Key。
  - **计费是演示口径**：1 元=100 积分；V3.1 起按 `ceil((10×(in−cached)+cached+20×out)/10000)` 估算 token 成本（缓存命中 token 按 10% 计价，`CACHE_HIT_DISCOUNT=0.1`；无缓存时与旧 `ceil((in+2×out)/1000)` 逐值一致），不同模型实际计价/汇率差异未接入账单；平台 LLM 未配置 Key 时 `platform` 模式明确报错，`byok` 失败回退 `demo` 并在记录里标注；`demo` 是确定性演示摘要，不是真实大模型输出。
  - **执行队列**：线程异步仅适合单进程演示；进程重启后 `pending/running` 任务不会自动恢复；无取消/重试/限流/并发配额；Bridge 任务认领靠 SQLite 事务保证单一认领者，但外部 AI 需自行轮询/超时；MCP 仅 stdio，不含远程 SSE/HTTP 传输与细粒度工具权限。
  - **社区是作品集而非完整社交**：每项目 1 个分享（1:1）；无评论、关注、私信、通知、举报流、趋势榜；Fork 是**快照副本**，不自动同步上游更新；搜索为 `LIKE` 子串匹配（无全文索引/向量检索）；附件存本机磁盘、无 CDN/图片压缩/病毒扫描，单文件 6MB、每分享 8 个；管理员下架为软状态，**未做审计日志表**。
  - **账号与合规**：无 MFA、无邮箱/短信真实发送（沙箱返回 `dev_code`）、无“忘记密码”邮件重置（可验证码登录/管理员协助）、无第三方 OAuth 账号绑定解绑；登录失败限流在进程内存，重启即清；无隐私政策/数据导出与注销自助流程；演示账号与沙箱默认开启，**部署前必须改密码、关沙箱、换 `ZC_SECRET_KEY`**。
  - **文档导入**：支持 txt/md/docx/doc/pdf 的文本抽取，扫描版 PDF 无 OCR；旧版 `.doc` 仅解析正文/表格行/段落（Word 97-2003 片段表），不还原图片、批注、修订、文本框与复杂分栏；`OLE` 伪装的 `.docx` 按 `.doc` 解析、`ZIP` 伪装的 `.doc` 按 `.docx` 解析并给出 warning；RTF 或损坏 OLE 返回 422 并提示另存；不处理 xlsx/pptx/图片；单文件 ≤2MB；复杂表格/版式可能丢失；识别为规则 + 可选 LLM 补缺，导入前必须人工核对；文档原文不持久化，但抽取字段与 `raw_notes` 会入库（仍建议不要上传含真实隐私/密钥的文档）。
  - **管理后台**：只有总览、用户（角色/禁用）、订单视图、社区内容（下架/恢复）；无退款、无发票、无人工调账 UI（`billing.grant_credits` 仅代码/测试级）、无管理员审计日志、无内容审核队列；管理员不能读取用户 Provider Key 明文。
  - **测试范围**：V3 的 E2E 与独立冒烟覆盖的是**沙箱链路**；真实 OAuth/支付、真实 BYOK 供应商计费、真实多实例并发未在无外部凭据环境验证；浏览器验证基于本机 Chromium 1440/390。
- **V3.1 缓存限制（如实）**：
  - **缓存命中是“前缀逐字相同”的前置条件，不保证供应商一定命中**：真实命中由厂商按模型/上下文/缓存 TTL 决定；本项目只负责把 13 条提示词排成“共享前缀 + 正文 + 尾注”，并如实解析厂商 usage 中的 `cached_tokens`；演示引擎的命中是本地按完整前缀标记模拟，不联网、不扣积分。
  - **token 数为本地估算**：`estimate_tokens` 是确定性近似（非各模型 tokenizer）；`prefix_tokens`、节省与折扣基于该估算；真实成本以厂商 tokenizer 与账单为准，预算容差 15% 不覆盖计费精度。
  - **折扣口径是演示规则**：缓存命中 token 按 10% 计价只是本地计费演示，并非任何厂商的真实定价；DeepSeek/OpenAI 等实际缓存计价不同，生产计费应改为按厂商价目表。
  - **供应商差异**：解析覆盖 DeepSeek `prompt_cache_hit_tokens`、OpenAI `prompt_tokens_details.cached_tokens`、通用 `cached_tokens`/`cache_read_input_tokens`；未覆盖的字段（如某些 Anthropic 计数）记为 0 并回退旧计费（不伪造命中）；Bridge 外部 AI 需自行回填 `cached_tokens`/`usage` 才能显示缓存节省。
  - **版式升级**：V3.1 改了版式，旧库提示词不自动重写；重新生成或 `--reset` 后切换；旧提示词仍可读/导出/执行，但缓存对齐与节省为 0（并提示版式升级）。种子提示词改为现场生成，无旧版静态文本；若回退到 V3.0 代码，V3.1 提示词正文仍可读但缓存注释不识别。
  - **缓存键不含档位**：切档只重写正文、共享前缀继续复用；改共享字段/脱敏摘要会换 key 并断开对齐，需要重算受影响提示词才恢复；每项目单一共享前缀，不跨项目复用（避免串数据）；键唯一性依赖 `project.code`，改 code 会换键。
  - **未做**：跨项目/跨用户前缀池、前缀压缩/摘要、按模型自动切换版式、缓存命中历史趋势图、按厂商真实价目表计费、提示词历史回滚。
- 若使用 `--host 0.0.0.0` 或把 `data/workshop.db` 分享给他人，请先清除原始测试数据/改用空库与全新种子；V3 还请一并删除 `data/.secret_key`、`data/community_assets/`，并改掉演示账号密码。

---

## 12. 后续可以怎么长

- **生产化安全**：把 OAuth 换成真实微信/QQ 开放平台并做 state/PKCE/回调验签；支付接入微信/支付宝/QQ 钱包/银行真实 SDK，补回调验签、对账、退款、风控与发票；Provider Key 迁 KMS/HSM 并做轮换与审计；管理员操作写审计日志；上线前关闭全部沙箱与演示账号。
- **执行与协作基础设施**：把线程异步换成 Redis/Celery 或独立 worker + SSE/WebSocket 流式输出，支持取消/重试/并发配额与多实例；Bridge/MCP 增加远程 HTTP transport、任务超时回收与认领租约；MCP 工具按 Key scope 做项目级授权。
- **社区完整化**：评论/关注/通知/举报、趋势榜与标签体系、全文检索（SQLite FTS5 或 Meilisearch）、Fork 上游更新合并与差异视图、图片 CDN 与对象存储、内容审核与申诉。
- **文档与交付**：接 `python-docx`/PDF 导出与 A11 文档模板对齐；把运行/助手/执行审计摘要打包进交付 ZIP；支持导入 xlsx/pptx 与扫描 PDF OCR；文档导入支持“敏感字段自动脱敏后预览”。
- **AI 能力**：把 V3 的 BYOK/平台执行从「跑提示词产出文本」升级为「产出结构化交付物并回写项目/成果」；接入语义级反馈归纳与模板自动优化（保留确定性规则为底线与回退）；为外部 AI 提供更多 MCP 工具（写回结果、关联成果、生成图纸）。
- **缓存命中与成本运营**：接入真实模型 tokenizer 与各厂商缓存价目表（DeepSeek/OpenAI 等），把缓存命中率、节省积分、TTL 失效与真实成本做成看板；支持按模型自动选择提示词版式、跨项目/团队共享前缀池（在严格项目隔离下）、前缀版本迁移；为 Bridge/MCP 外部回填增加 usage 规范与校验。
- **课程/团队包**：评分点/模板/知识卡做成可导入导出的课程包或团队规范包（`registry` 驱动的配置化）；项目模板、成员权限与脱敏策略分级（团队/课程/公开）。
- **画布与 dry-run**：在画布上增加「模拟影响 / dry-run」：临时勾选字段或调整计划数据，预览将重算的 Agent 与版本，不真改档案；进一步做 Mermaid 图与 DDL/接口代码草稿联动。
- **可观测与质量**：运行/执行指标看板（成功率、耗时、token/积分成本、失败原因）、错误追踪；端到端测试补真实登录/支付适配器契约测试，避免只测沙箱。
- **协作编辑**：实时协作/WebSocket 多人同时编辑档案与反馈、版本对比与回滚；评论与 @ 提及。

---

## 13. 致谢与说明

- 本项目由「你描述需求 → 多 Agent 协作设计与实现 → 测试/浏览器验收」流程完成：内容 Builder、图纸引擎、前端界面、后端编排与文档分别由独立 Agent 实现并交叉验收；最终集成、测试与文档由主控完成。
- 设计目标始终围绕你最初的那句话：**「每次用 AI 做项目都得走那些固定流程」**——把固定流程沉淀成模板、把模板变成互相咬合的 13 条提示词、把变更与反馈变成可迭代的闭环。名字取「智程」（智 + 工程流程）与「工坊」（可上手、可复用、可打磨）。
- **V2 的交互范式参考了 [n8n](https://github.com/n8n-io/n8n)**（commit `06cd6372`）：画布/检查器、运行账本/步骤详情、held actions 与审批卡、工具轨迹与 guardrails 的思路；具体吸收与取舍见 [`docs/N8N-NOTES.md`](docs/N8N-NOTES.md)。n8n 仓库放在 `D:\Projects\_refs\n8n`，只读参考，**未复制任何 n8n 代码**；本项目仍是零依赖 Python 标准库 + 原生 ES Modules 的独立实现。
- **V3 的多 Agent 协作**：v3-auth（鉴权/会话/成员）、v3-commerce（钱包/订单/Provider Key/LLM 网关）、v3-community（社区/Star/Fork/成果/附件）、v3-intake-exec（文档导入/执行/Bridge/MCP）四个后端 Agent 与 frontend-artisan（登录/社区/钱包/执行/后台前端）并行实现，主控负责契约、secure/rbac、store/presenter/server/seed 集成、旧测试适配与验收；全部模块测试与独立冒烟通过后由主控做端到端验证。
- **V3.1 的缓存命中改造**：主控完成版式设计（共享前缀 / 键 / 对齐 / 预算收敛）、`prompt_cache.py`、内容层/编译器/校验器/编排/展示层接线与缓存 HTTP 测试；cache-exec 负责 usage 解析（DeepSeek/OpenAI 等缓存字段）、折扣计费、demo 命中、Bridge/MCP 透传与 45 项模块测试；frontend-artisan 负责 `cacheui.js`、流水线/画布/执行/Bridge/390 的缓存呈现与 55 项 E2E。设计取舍与限制见 [`docs/CACHE.md`](docs/CACHE.md)。
- 祝下一次项目，不再从零凑提示词。

---

## 14. 验证记录与截图索引（V3.1 / V3 / V2）

- 截图：`docs/screenshots/` 共 157 张。V3/V3.1 相关 53 张 = 桌面 39 + 移动 390 14：V3.0 的 46 张 `v3-*`（登录/注册/扫码、社区/两栏详情/我的分享/私密分享/发布、钱包/支付/支付后、密钥/Provider/AI 设置、文档导入/导入建项、AI 执行/记录、Bridge、成员/只读、管理后台/用户/订单/分享/无权限、登录后工作台、390 移动端全套）与 V3.1 的 7 张 `v31-cache-*`（流水线缓存带与阅读器、画布检查器缓存卡、执行弹层/执行记录、Bridge、两张 390）；其中管理后台、订单、成员、私密发布等拍于 E2E 联调态（含临时用户/订单/分享），收尾已 reset 回干净种子；干净种子快照以 `v31-cache-pipeline-1440.png`、`v3-community-1440.png`、`v3-community-detail-1440.png`、`v3-wallet-1440.png` 等为准。V2 38 张、V1 与联调过程 66 张保留作历史。
- 自动化：`python -m unittest discover -s tests -p "test_*.py"` → **492 OK**（约 35 秒；14 个测试文件：V1/V2 109 + V3 鉴权 70 / 计费 123 / 社区 40 / 导入 35 / 旧版 .doc 15 / 执行 49 + V3.1 缓存执行 45 / 缓存 HTTP 6；`tests/_out_all.txt` 为 V3 全量留档，V3.1 复验输出另存 `tests/_out_v3/full-run.log`，本次 `.doc` 补丁复跑见 `tests/_out_v3/full-run-doc.log`）。
- 独立冒烟：`tests/_v3_smoke.py` → **52/52**（临时库 + 临时端口 + 真实 MCP 子进程；覆盖鉴权/CSRF/成员/导入/社区 PATCH+DELETE/支付/密钥/执行/Bridge/MCP/管理/重置/越权；`tests/_out_v3_smoke.txt`）。
- 真浏览器 V3 E2E：**147/147 PASS**（Playwright + Chromium，真 8787 + 3.1.0 + 干净种子起步，2026-12-26 13:21:52→13:25:43 约 3 分 51 秒）；0 console error / 0 pageerror / 0 network anomaly；46 张截图；`tests/_out_v3/e2e-report.json`，日志 `tests/_out_v3/e2e-run2.log`；详见 §14.2。
- 真浏览器 V3.1 E2E：**55/55 PASS**（2026-12-26 13:09–13:10，37.8s；真 8787 + 3.1.0 + 干净种子）；0 console error / 0 pageerror / 0 失败请求；7 张 `v31-cache-*`；`tests/_out_v3/v31-report.json`、`tests/_out_v3/v31-summary.md`；详见 §14.1。
- 旧版 .doc 导入补丁（2026-12-26 下午）：真实浏览器用 `docs/projectdoc-samples/乒乓球.docx`（WPS 生成的 Word 97-2003 二进制误命名为 `.docx`）完成「上传 → 识别 → 双列结果卡 → 自动回填」；`v3-intake-1440.png` 已按新布局重拍，0 console/pageerror；活体 API 同输入 200（`format=doc`, 16 个字段/22、3 条 warning）；全量 492 tests OK；详见 §14.4 与 §16。
- 最终 reset 核对（V3.1 复验与 V3 回归复验后）：`GET /api/health` → `ok=true, version=3.1.0, v3=true, features.auth/community/billing/intake/ai_execution/prompt_cache=true, projects=3`；demo 2 项目（ZC-2601 拾光集市 / ZC-2602 实验室设备预约）、主项目 13 fresh / stale 0 / 无 open 变更 / 13/13 缓存对齐、社区公开分享 2 条、主项目 RUN 3 条、余额 3280、执行 0、API Key 0；curator 1 个种子 Fork 项目（ZC-2603）；admin / curator 可登录；无 E2E 残留项目/分享/密钥/订单/任务。
- 文档：接口 [`docs/API-V3.md`](docs/API-V3.md)；缓存 [`docs/CACHE.md`](docs/CACHE.md)；前端任务书与最终自测 [`docs/V3-BRIEF.md`](docs/V3-BRIEF.md)；专项验证 [`docs/V3-VERIFY.md`](docs/V3-VERIFY.md)；工程记录 [`docs/DESIGN.md`](docs/DESIGN.md) §14（V3）与 §15（V3.1）；n8n 参考 [`docs/N8N-NOTES.md`](docs/N8N-NOTES.md)。
- **边界（如实说明）**：真实微信/QQ OAuth、真实微信/QQ/支付宝/银行卡支付、真实短信/邮件发送与真实 LLM 供应商计费均需外部凭据，本环境以**沙箱全流程 + 生产适配器占位 + 配置文档**交付，未声称完成真实交易/真实 OAuth；缓存命中中的 token/节省为本地估算，真实供应商缓存计费以厂商口径为准（折扣口径见 `docs/CACHE.md`）；详见 §11。

### 14.1 V3.1 缓存命中验证留档

环境：Python 3.14.7；Chromium（Playwright）；桌面 1440×900 / 移动 390×844；真实 `http://127.0.0.1:8787` + V3.1 `3.1.0`；干净种子起步、脚本收尾自动 `POST /api/demo/reset` 并核对。脚本 `tests/_v31_e2e.js`（仓库内，`node tests/_v31_e2e.js`）；报告 `tests/_out_v3/v31-report.json`；摘要 `tests/_out_v3/v31-summary.md`。

**总结果：55/55 PASS**，console errors 0、pageerrors 0、network anomalies 0，耗时 37.8s，截图 7 张。

- **1 流水线缓存带**：key `zc1:ZC-2601:bbfa82e76f`、对齐 13/13、前缀 1,181；页面显示 1,181 / 14,172 / 23.3% / 25.3% / 对齐 13/13；notice 为新文案（“共享字段或脱敏摘要变化会换新键”“切换档位只重算正文，共享前缀继续复用”）；13 个 Agent 行 chip 全部“前缀 1,181 · 已对齐”；阅读器 pill“共享前缀 1,181 tok · 已对齐”；切“原文”可见 `<!-- ZC-CACHE key=... prefix_tokens=1181 hash=bbfa82e76f157647 -->`；API 核对 13 条提示词前 1,200 字符逐字相同、`prompt.cache` 一致（`prefix_tokens=1181`、`prefix_chars=1480`）、无“版式升级”stale。
- **2 画布与检查器**：26 个节点缓存小标（桌面 + 移动副本）全部已对齐；A01/A03 检查器缓存卡显示“共享前缀 1,181 tok · 已对齐 / 对齐 13/13 / key / 前缀 TOKEN 1,181 / **前缀字符 1,480** / 版本匹配=已匹配 / standard · zc-cache-v1”；无 upgrade/mismatch 误报；1440 无横向溢出。
- **3 AI 执行（demo）**：弹层目标提示词含“共享前缀 1,181”；结果徽章“缓存命中 1,181 tok · 24.3% · 理论省 1 积分”+ demo 注记；API `cached_tokens=1181, cache_hit=true, cache_hit_rate≈0.2431, cache_savings_credits=1, credits=0`；执行记录首行徽章。
- **4 Bridge**：API Key 认领 → 回填（`cached_tokens=1181`）→ `task.execution` 缓存字段 → 任务详情徽章“缓存命中 1,181 tok · 24.1% · 理论省 1 积分”。
- **5 回归与移动端**：V2 总览/运行记录/图纸（Mermaid SVG 正常）无错误页；390 流水线缓存带 + 13 行 chip、390 画布检查器缓存卡均无横向溢出（`doc=390 vw=390`）。
- **6 收尾 reset**：`POST /api/demo/reset` → 200；demo 2 项目；主项目 13 已生成/最新、无 open 变更、缓存 13 对齐（key 不变）；社区 2 公开；主项目 3 RUN；余额 3280；API Key 清空；admin 可登录。
- **切档 / 字段变更 / 单节点 / 执行解码**：由 `tests/test_v3_cache_api.py` 6 项直接覆盖（切档保留共享前缀与 13/13 对齐、改字段后 key 变化/对齐断开、重生成后恢复、单节点重生成保持前缀与对齐、demo 执行缓存字段）；`tests/test_v2_core.py` 覆盖助手指令下 A03 切档与 token 预算。
- **卷面结论（如实）**：演示引擎的 `cached_tokens` 来自真实完整前缀标记的本地模拟；BYOK/平台真实供应商的缓存命中字段仅按厂商 usage 解析（DeepSeek `prompt_cache_hit_tokens`、OpenAI `prompt_tokens_details.cached_tokens` 等），无 Key 环境未做真实厂商计费验证；模块测试 `test_v3_cache_exec.py` 45 项用假供应商响应覆盖。
- **联调中修复并复验**：① 旧截图缓存 notice 仍为“档位变化会换新键”/前缀字符为空 → 修 `presenter._cache_view` 补 `prefix_chars`、重启 8787 并以 `--reset` 切新文案 + 新种子，`v31-cache-*` 全部重拍；② `test_v2_core` 两处 token 断言随新预算更新（4960→4893、4558→4492）。

### 14.2 V3 浏览器 E2E 留档

环境：Chromium（Playwright 1248）；桌面 1440×900、移动 390×844；真实 `http://127.0.0.1:8787` + V3.1 `3.1.0`，由干净种子起步、收尾自动 `POST /api/demo/reset` 并核对。脚本 `tests/_v3_e2e.js`（仓库内，`node tests/_v3_e2e.js`）；报告 `tests/_out_v3/e2e-report.json`；日志 `tests/_out_v3/e2e-run2.log`（2026-12-26 13:21:52→13:25:43）。

**总结果：147/147 全过**，console errors 0、pageerrors 0、network anomalies 0，截图 46 张；`RESULT: ALL GREEN`（exit 0）。

- **V3.1 回归适配**：顶栏在窄屏隐藏成员/执行按钮后，成员管理入口收进用户菜单；E2E 的移动端成员步骤改为「打开用户菜单 → 项目成员」，产品功能不变，其余 147 项在 V3.1 版式下全部通过。

- **0 种子核对**：健康检查、demo 登录、2 项目 / 13 fresh / 社区 2 公开 / 3 RUN / 余额 3280。
- **1 登录与账号**：密码登录、错误密码 401、注册新账号、验证码登录（沙箱 `dev_code`）、微信 + QQ 沙箱扫码（轮询确认 → 一次性 login_code → 会话）、登出；OAuth 状态防重放。
- **2 社区**：列表、搜索、排序、标签、Star 计数、两栏详情（提示词 × 成果、README、锚点跳转）、Fork（生成 ZC-2603 副本并记录来源）、我的社区/我的 Fork。
- **3 钱包充值**：套餐下单 → 沙箱二维码/倒计时 → 模拟支付成功 → 余额/流水/订单状态更新；取消订单；重复确认 409 幂等。
- **4 密钥与 AI 设置**：API Key 明文仅一次、列表打码、吊销；Provider Key 新增/设默认/删除/不回流明文；AI 设置 `demo/byok/platform` 校验与不可用提示。
- **5 文档导入**：md 上传 → 识别 22 字段 → 回填 → 创建项目 → 生成提示词；txt/docx/pdf 解析；`OLE/.doc` 与 OLE 伪装 `.docx` 由 V3.1 下午补丁覆盖（`test_legacy_doc` 15 项 + 真实 UI 复验，见 §14.4/§16）；`OLE` 伪装的 `.docx` 返回 `format=doc`，超 2MB 413；`from_doc` 来源展示；截图 `v3-intake-1440`、`v3-project-from-doc-1440`。
- **6 AI 同步执行**：`POST /api/projects/{id}/executions`（demo 引擎）→ 轮询 → 结果弹层（来源/模型/tokens/积分/输出）→ 复制/下载/发布到社区/追加成果；平台积分与 BYOK 口径在模块测试/冒烟覆盖（无真实厂商 Key）。
- **7 Bridge 任务**：用 API Key 创建任务 → 外部认领（claim，返回 prompt 全文）→ 回填结果 → 生成 execution 与任务状态；MCP 7 工具在独立冒烟中以真实子进程验证；页面展示 MCP 配置与 curl 示例。
- **8 成员与角色**：owner 邀请 editor → editor 切项目可写（生成 A02）→ 改 viewer → 只读横幅 + 写操作拦截 + 顶栏隐藏发布/执行 → 移除成员后不可见（403/404）；确认框处理。
- **9 管理后台**：总览统计、用户搜索/分页/角色下拉/禁用启用（禁用会话注销）、订单筛选、分享下架/恢复、非管理员 403 无权限页；不暴露 Provider Key 明文。
- **10 私密发布与分享管理**：发布选择器 → 私密发布 → 非 owner 不可见 → 我的社区可见 → 编辑分享（PATCH）→ 撤回（DELETE）→ 404。
- **11 V2 回归**：九视图渲染、Mermaid 5 图、画布 26 节点/52 边、工坊 Agent 只读问答；V2 交互未回退。
- **12 移动端 390×844**：登录、社区、详情、钱包、密钥、导入、执行、成员、Bridge、管理后台、登录后社区 12 项无横向溢出；管理后台宽表在卡片内横向滚动。
- **13 收尾 reset 核对**：demo 2 项目、主项目 13 fresh/stale 0/无 open、社区 2 公开、RUN 3、余额 3280、admin/curator 登录 200、无测试残留。
- **负向用例口径**：错误密码 401、非管理员后台 403、私密/已下架分享 403/404、被移除成员访问 403/404 属预期，按白名单核对后归零；其余 4xx/5xx、console error、pageerror 一律计失败。
- **联调中修复并复验**：① `PATCH/DELETE /api/community/showcases/{id}` 被 `GET` 详情分支遮蔽返回 405（`app/server.py` L536 补 `method == "GET"`）→ 修复后 200；② `account.js` 的 `store.agentByKey` 引用错误 → 改为 `agentByKey` 导出；③ 新建项目识别统计硬编码 `/12` → 改用 `stats.filled / stats.total_fields`（22）；④ 登录页演示账号密码按 `/api/auth/config` 的 `demo_accounts[].password` 逐账号显示；⑤ 私有发布 E2E 改用新项目 + 发布选择器并兜底关闭确认层。
- **已知/边界**：MCP 配置与 curl 为页面静态说明；E2E 以真实 API Key 走 HTTP 认领/回填（MCP 进程由独立冒烟验证）；提示词历史仍只读（无回滚端点）；管理后台按约定收敛（用户 role/status、订单只读、分享下架/恢复）；演示引擎不联网不扣积分；真实 OAuth/支付/LLM 未在无凭据环境验证。

### 14.3 V2 浏览器 E2E 留档（历史）

> 以下为 V2（2.0.0）交付时的验证留档；V3 回归确认 V2 视图与交互未回退。

环境：Chromium（Playwright）；桌面 1440×900、移动端 390×844；真实 `http://127.0.0.1:8787` + 种子数据。E2E 脚本在 `%TEMP%\zc-mock\`（`v2e2e.cjs` / `v2final.cjs` / `v2done.cjs`），不写入仓库。

**总结果：71/71 全过** —— 桌面功能 52、移动端 12、桌面无溢出/零错误 5、收尾 seed 2。桌面与移动端均 **0 pageerror / 0 console error / 0 失败请求 / 0 个 4xx-5xx**，无横向溢出。

- **动作卡闭环（核心）**：输入「把预算改成 6800」→ 待确认卡（红点=1，diff `¥6,400 → ¥6,800`，影响 11 个 Agent）→ 点取消：不改数据（budget 6400 / changes 2 / runs 3），红点消失且无 run → 重新发起并确认：`CHG-0003` open、remaining 11、runs 仍 3 → 快捷回复「重算受影响提示词」→ 重算闭环：runs=4（`recalculate/assistant`，gen=11，挂 CHG-0003，success）、CHG-0003 resolved、13 条 fresh / stale 0、A03–A13 升 v4（版本总数 48）、画布仍 52 边；回复含「重算待办完成…已闭环…run_cfd1b287f2b7」，红点保持消失。
- **409 / 幂等**：重复确认返回 `409 ACTION_DECIDED`；取消动作不产生变更/运行；无待办时流水线「重算待办」预检后不产生空 run。
- **运行记录**：4 卡 / 6 个 kind 筛选 chips / 4 个统计；无 `[object Object]`；`kind=regenerate` 筛选 2 条且 hash 带 `kind=regenerate`；展开首条 11 步 50 次工具调用；`runs=4` 在流水线/画布/运行页一致。
- **流水线**：`?agent=feedback` 深链命中 A13；上下文区 10 个 `.tool-chip`（6 工具 + 4 知识）；点行切到 A03；无待办提示不新增 run。
- **画布**：26 个节点（13×2，含移动端副本）/ 52 边（12 主链 + 40 引用）/ 5 阶段；选 A03 高亮 hot=5（1 入 4 出）/ related=5 / dim=7；跨阶段引用开关正常；次项目生成 A06 后节点 5→6（`generate_agent/canvas`，runs 2）；检查器生成时间非「—」（`generated_at` 已补）。
- **回归**：无 open 变更、反馈 5+5、EVM 33 个 SVG 且预算 6800 生效、档案 6800/v4、切回主项目正常。
- **移动端 12 项**：概览/画布/运行/流水线/助手无横向溢出；手风琴 5 阶段、默认展开下一步阶段、可折叠、点 A03 后检查器在视口内；助手全屏 0–390×844、Esc 关闭；运行展开 11 步 50 工具。
- **补充脚本**：`v2final.cjs` 9/9（干净 seed：26 节点/52 边/3 runs/13 步 58 工具/零错误）；`v2done.cjs` 复验已执行卡 diff 与 reset。
- **收尾修复并在终验确认**：① EVM 的 SPI/CPI 状态徽记与仪表标记重叠 → 徽记回数值旁、标记留轨道上方；② 档案字段「必填」小字溢出成幽灵「填」→ `.field__req` 只保留朱砂圆点；③ 画布节点检查器补 `generated_at`；④ `assistant.js` 读取 `a.preview ?? payload.preview`，修复已执行卡 `6800→6800`；⑤ 流水线「重算待办」预检，避免无待办空 run。
- **最终 reset 核对**：`/api/health` → `ok=true, version=2.0.0, v2=true, version_2=true, runs=true`；主项目 13 fresh、stale 0、runs=3（`generate_all/seed/13`、`regenerate/seed/13`、`regenerate/seed/11`）、budget 6400、changes 2 全 closed / 无 open、feedback 5 / suggestions 5、assistant session `null`；次项目 5 条 / changes 0 / feedback 0；画布 52 边（12+40）。
- **已知/说明**：无未解决问题；确认与重算为两步（确认=改档案+建 CHG+标记待重算，再由「重算受影响提示词」触发闭环），草稿文案已明确「不会自动重算」；无回滚端点，版本历史只读（复制/下载/回看），与早前裁决一致。

### 14.4 旧版 `.doc` 导入补丁验证（2026-12-26 下午）

背景：用户用 WPS 生成的《乒乓球.docx》上传失败——文件实为 Word 97-2003 二进制（OLE 魔数 `D0 CF 11 E0`），却被保存成 `.docx`，旧实现按 ZIP 解包报 `INTAKE_FAILED`“ZIP 结构损坏”。

- **解析**：新增 `app/legacy_doc.py`（纯 Python：CFB 复合文档 + FIB + 片段表 + Word 文本表 + 表格行），`intake.py` 改按魔数识别：OLE→`.doc`、ZIP→`.docx`、RTF/损坏 OLE→明确 422。样本提取 3,943 字符 / 10 小节，覆盖标题、表格行（`论文题目: | 基于 Spring Boot + Vue 的…`）、复选框行、进度日期范围。
- **抽取**：样本识别 **16/22** 字段（`name/project_type/course_profile/background/scope_modules/target_users/entities/frontend/backend/database/duration_weeks/description/constraints/acceptance_criteria/milestones` 等），缺口 9 项给出可点选补填：绘图工具、部署方式、团队人数、当前周、当前完成度、预算 BAC、实际成本 AC、合规要求、敏感级别；`duration_weeks=30` 由进度安排里的起止日期推算并带 warning。3 条 warning 明确提示“旧版 .doc 兼容”“进度按起止估算”“9 个必填项待补”。
- **真实 UI 复验**：`tests/_out_v3/ui_doc_check.js`（Playwright 1440×1000，真实 8787）→ demo 登录 → 新建项目 → 上传 `docs/projectdoc-samples/乒乓球.docx` → 自动 analyze → 双列 16 项结果卡 → 名称/项目类型/课程档位/背景/范围/用户/实体/前后端/数据库均回填；`duration_weeks=30`、`project_type=capstone`、`course_profile=dual`；0 console / 0 pageerror。截图 `docs/screenshots/v3-intake-1440.png`（已重拍，1440×1000）；旧版单行挤压的 `.intake-detected` 样式缺陷一并修复（两列 grid + 卡片，≤720px 单列）。
- **活体 API**：`POST /api/intake/analyze` 用 sample（`filename=乒乓球.docx`）→ 200，`format=doc`，`stats`: 3,943 chars / 10 sections / 16 filled / 22 total，`missing` 9 项，`warnings` 3 条；空内容（`content_b64=""`）→ 422 `VALIDATION_FAILED`（缺少文件内容）；假 `坏文件.docx` / 非 Word 二进制 → 422 `INTAKE_FAILED`（提示“不是有效的 Word 文档 / 请另存”）；RTF 伪装 `.doc` → 422 `UNSUPPORTED_FORMAT`；OLE 伪装 `.docx` → 按 `.doc` 解析并提示；ZIP 伪装 `.doc` → 按 `.docx` 解析并提示。
- **自动化**：`test_legacy_doc.py` 15 项 + `test_v3_intake.py` 35 项 = 50 项通过；全量 **492 OK**（`tests/_out_v3/full-run-doc.log`）。
- **边界**：不还原图片/批注/修订/文本框/复杂分栏；不处理 `.wps` 自有格式；加密 OLE Word 文档返回明确错误；扫描版 PDF 仍无 OCR；`.doc` 复杂版式只保留正文/表格/段落。详见 §16。

---

## 15. 下一轮 V3.1：提示词缓存命中

> 需求原话（2026-12-26 08:36）：**“提示词考虑缓存命中”**。本节记录这一轮“为什么要改、怎么改、改成了什么、如何验证、边界在哪”。完整口径与接口见 [`docs/CACHE.md`](docs/CACHE.md)、`docs/API-V3.md` §4.11 / §5.6、`docs/DESIGN.md` §15、`docs/V3-VERIFY.md` §9。

### 15.1 问题与判断

- 13 条提示词同属一个项目，原先每条都是“随生成时间/版本/上下文哈希变化的头 → 项目全文 → 规则 → 任务 → 上游 → 尾”，导致：① 同一项目重新生成/切档/迭代时，文首即变化，供应商前缀缓存无法复用；② 每条都重复承载项目全文与全部全局规则；③ 用户看不出“哪些内容会被模型缓存、能省多少”，执行记录也只记总 token。
- 判断：**提示词是最典型的可缓存前缀场景**——稳定系统指令 + 共享项目快照 + 共享规则应放最前且逐字一致，易变信息（生成时间、版本、key、上游版本、变更/反馈、尾注）后置。缓存优化不等于“缩短提示词”，而是重排“什么在前、什么后置”。

### 15.2 方案（V3.1，`zc-cache-v1`）

- 每条提示词固定四段：`共享缓存前缀`（13 条逐字相同：项目快照 ≤1,200 字符 + 全局约束/验收/禁用 + 核心档案摘要 + 脱敏数字）→ `工序正文`（任务、必需章节、上游交付物、检查清单）→ `运行信息`（生成时间、版式、详细档、预算）→ `尾注`（`ZC-BIND` 上下文指纹）。
- 共享前缀首行放 HTML 注释标记 `<!-- ZC-CACHE key=... prefix_tokens=... hash=... -->`；键为 `zc1:<项目编号>:<共享字段/设置/脱敏摘要哈希前10位>`——**不含档位、版本、时间、上游版本**；切档只重写正文，共享前缀继续复用；改共享字段/脱敏摘要才换键。
- `app/prompt_cache.py` 是单一事实源：`cache_key`、`build_cache_prefix`、`extract_prefix`、`parse_cache_marker`、`cache_hit_rate`、`cache_savings`、`project_cache_summary`、`prompt_cache_info`、`cache_alignment`；`compiler` 注入前缀并在生成后解析出 `cache` 元数据，`validator` 新增“共享缓存前缀”检查，`presenter` 输出项目级 `cache` 与每条提示词 `cache`，`/api/meta` 暴露 `cache` 契约。
- 执行与计费：`llm.cache_usage_tokens` 解析 DeepSeek/OpenAI/通用缓存字段；`billing` 对命中 token 按 10% 计价（`CACHE_HIT_DISCOUNT=0.1`，无缓存时与旧公式逐值一致）；`executor` 落库 `cached_tokens` 并输出 `cache_hit` / `cache_hit_rate` / `cache_savings_credits`；Bridge/MCP 支持回填 `cached_tokens`；demo 引擎按真实前缀标记模拟命中（不联网、不扣积分、`credits=0`）。
- 界面：流水线顶部缓存带（13 条共用 1,181 token 前缀 / 预计节省 14,172 / 23.3% / 前缀占比 25.3% / key / 对齐 13/13）；13 个 Agent 行 chip；阅读器“共享前缀”pill 与原文 marker；画布节点小标 + 检查器缓存卡（前缀 token/字符、版本匹配、档位/布局）；执行弹层/执行记录/Bridge 任务徽章（缓存命中 tok、命中率、理论节省、demo 注记）；390 布局；旧提示词缺省/不可缓存时优雅降级不渲染。

### 15.3 结果（干净种子，2026-12-26 12:22 左右）

- 主项目（ZC-2601）：13 条提示词前缀 **1,181 tokens / 1,480 字符**，key `zc1:ZC-2601:bbfa82e76f`，对齐 13/13，总 60,732 tokens，预计节省 14,172（23.3%），前缀占比 25.3%；单条 4,246–4,930 tokens。
- 次项目（ZC-2602）：5 条，前缀 1,126 tokens，对齐 5/5，总 23,266，预计节省 4,504（19.4%）。
- 演示执行 A02：`cached_tokens=1181`、`input_tokens=4859`、命中率 24.31%、理论省 1 积分、实际扣 0（demo）；Bridge 回填 1,181 → 24.1%、理论省 1 积分。
- 测试：全量 **492 OK**（V3.1 时为 477，`.doc` 补丁新增 `test_legacy_doc.py` 15 项）；`tests/test_v3_cache_exec.py` 45 + `tests/test_v3_cache_api.py` 6；V3.1 E2E **55/55**；`tests/_v31_e2e.js`、`tests/_out_v3/v31-report.json`、`tests/_out_v3/v31-summary.md`。
- 文档：`docs/CACHE.md`（设计/键/口径/接口/边界）、`docs/DESIGN.md` §15、`docs/API-V3.md` §4.11 / §5.6、`docs/V3-VERIFY.md` §9、`docs/prompt-samples/` 重新生成、`tests/_out_v3/` 留档。

### 15.4 适用边界（与 §11 一致）

- 真实缓存命中由模型厂商决定；本项目保证“前缀逐字相同”并提供可验证的键/对齐/节省估算；演示引擎命中为本地模拟，BYOK/平台仅按真实 usage 解析、不伪造；缓存折扣是演示规则，非厂商真实计价。
- 缓存优化不改变 13 条提示词的事实、约束、章节与质检；只调整顺序与共享结构；旧库与旧提示词向后兼容（可读/可导出/可执行，缓存对齐为 0 并提示版式升级）。
- 未做：跨项目缓存池、提示词历史回滚、按模型自动版式、真实厂商价目表、缓存趋势看板。

---

## 16. V3.1 补丁：旧版 `.doc` 与 OLE 伪装 `.docx` 导入

> 触发（2026-12-26 14:13 用户反馈）：`docs/projectdoc-samples/乒乓球.docx` 上传报错「无法解析 .docx：文件不是有效的 Word 文档（ZIP 结构损坏）」。排查发现文件头为 `D0 CF 11 E0 A1 B1 1A E1`——它是 WPS 保存的 **Word 97-2003 二进制 `.doc`**，只是扩展名写成了 `.docx`。

### 16.1 为什么不能只改扩展名判断

- Word 生态里 `.docx` 是 ZIP（OOXML），`.doc` 是 OLE 复合文档；大量老师/同学发来的“开题报告.docx”实际是旧版二进制或 WPS 另存。仅按扩展名分流必然误判；只提示“请另存”会把麻烦推回用户，也和“文档导入可以真用”的目标冲突。
- 方案：**按魔数识别真实格式** + 补齐纯 Python `.doc` 解析。运行时不需要 Word/WPS/LibreOffice，也不新增第三方依赖（`.doc` 解析手写在 `app/legacy_doc.py`，约 300 行）。

### 16.2 解析实现（`app/legacy_doc.py`）

- OLE 复合文档（CFB）读取 FAT/DIFAT/目录项，取 `WordDocument` 与 `0Table/1Table` 流；读 FIB 的 `fWhichTbl`、`fcClx/lcbClx`，解片段表（piece table），按 `fCompressed` 选择 CP1252 单字节或 UTF-16LE 解码，拼接为正文。
- 文本表解析：`` 单元格结束、`
` 行结束、`` 软换行；去掉域代码 `……` 与不可打印控制字符；保留表格行为 `标签 | 值`（`_table_rows`），供 `intake._detect_fields` 的表格分支识别“论文题目 / 课题名称 / 选题类型”等。
- 安全与健壮性：对越界扇区/片段、异常 FIB、空流、加密文档（`fEncrypted`）抛 `LegacyDocError` 并有界读取；拒绝 RTF（`{\rtf`）并归为 `UNSUPPORTED_FORMAT`。

### 16.3 识别链路与字段抽取增强（`app/intake.py`）

- `extract_text` 先嗅探：`OLE` → `.doc`；`PK` → `.docx`；RTF/其他按扩展名给明确错误；`.doc` 的 OLE 解析失败返回 `422 INTAKE_FAILED`（附“请另存为标准 .docx 或 .txt”）。扩展名与内容不一致时写 warning（`OLE 伪装 .docx → 按 .doc 解析` / `ZIP 伪装 .doc → 按 .docx 解析`）。
- 字段规则：`name` 标签扩展（论文题目/毕业设计题目/课题名称/项目课题等）+ `_clean_name_text` + `_is_generic_title`（排除“本科毕业论文(设计)开题报告”这类模板标题）；`_match_kv_line` 支持 `|` 与 Tab 表格行；`target_users` 支持 `面向/面向……用户` 与 `用户包括/分为` 句式并排除“面向……系统/赛事”的误命中；`scope_modules` 增加“实现/包含/覆盖……模块”降级句式；`entities` 增加“确定/梳理/涉及……数据”句式并排除否定句；`risks` 等抽取跳过复选框/表单选项行（避免把“社会热点难点型”当作风险）；`acceptance_criteria` 支持“验收标准”分点；进度无“共 N 周”时按起止年月估算 `planned_weeks` 并提示。
- 前端：`assets/newproject.js` 接受 `.doc` 并把文案改为 `.md / .txt / .docx / .doc / .pdf`；`assets/styles.css` 修结果卡 `.intake-detected` 为两列卡片（之前是单行 pill 布局导致 16 项挤成一条）。

### 16.4 结果与验证

- 样本：`docs/projectdoc-samples/乒乓球.docx`（50,688 字节 → OLE `.doc`）→ **16/22** 字段、9 项缺口、3 条 warning；`name=基于 Spring Boot + Vue 的高校乒乓球赛事管理系统的设计与实现`、`project_type=capstone`、`course_profile=dual`、`scope_modules=高校信息管理、参赛人员与赛事管理、比赛成绩管理、积分与排名管理、赛事公告与数据统计`、`entities=高校、用户、赛事、报名、比赛成绩、积分排名、公告`、`target_users=系统管理员、赛事工作人员、普通用户（运动员）`、`duration_weeks=30`。
- 测试：`tests/test_legacy_doc.py`（15：OLE 解析、伪 `.docx`、ZIP 伪 `.doc`、RTF、空/损坏、字段、表格、日期推算）+ `test_v3_intake`（35）；全量 **492 OK**。UI：`tests/_out_v3/ui_doc_check.js`；截图 `v3-intake-1440.png` 已重拍；API 见 §14.4。
- 边界：不解析 `.wps` 自有格式/加密文档/图片/批注/修订/复杂分栏；`.doc` 解析是“正文+表格+段落”级，不保证版式级还原；`.pdf` 仍是可选 `pypdf`。

---

## 17. V3.2 真实端到端验收与提示词质量修复

> 用户要求：对「智程提示词工坊」做一次**真实端到端实测**——像真实用户一样从新建项目/文档导入开始，生成 13 条提示词，逐条判断是否真的贴合项目、是否可用，给出评分、优先级和改进建议；并用系统本身生成「本项目后续流程改进」提示词包，按该包实施修复。完整报告：[`docs/acceptance/REPORT.md`](docs/acceptance/REPORT.md)；一页版优先级：[`docs/acceptance/PRIORITIES.md`](docs/acceptance/PRIORITIES.md)；原始证据：`docs/acceptance/{baseline,after,sample-b,sample-c,evidence}/`。

### 17.1 实测方法（不是只跑单测）

- 输入：真实撰写的「流程改进」文档 `docs/acceptance/flow-improvement-input.md`（7,782 字符，含项目类型/标准档位/12 个实体/技术栈为原生 ES Modules + Python 标准库 + SQLite + 本地运行，预算 6400、实际成本 7000）→ 文档导入建档 → 13 条提示词 → 4 条真实 demo 执行 → 反馈 → 变更 → 重算 → 复盘；另造两份不同项目（ZC-2608 乒乓球 Spring Boot/Vue，ZC-2609 极简校园二手书栈）做跨项目泛化验证。
- 逐条人工审计 13 条全文，再按「是否贴合当前项目、是否串到别的领域、约束/输入/输出/验收/上下游是否齐全、是否会被 AI 照做误导、是否真能放进 5000 预算」六问判定；自动质检 100 分不等于人工 100 分——基线里 A01 自动 55 分，但人工看还有 6 处具体错误；A04 自动 75 分，人工看是「需重写」。
- 基线（`docs/acceptance/baseline/`）：0/13 条 100 分；A01 6045（55）、A02 5555（75）、A03 5476（95）、A04 5405（75）、A05 5399（75）、A06 5105（80）、A07 5086（75）、A08 4670（80）、A09 4865（80）、A10 5458（80）、A11 5304（75）、A12 5041（75）、A13 4155（80）；10 条超 5000；整体提示词质量人工 **4.5/10**。

### 17.2 修复的 6 类 P0（对应人工审计具体错误）

1. **跨项目校验误报**：约束里「不得读写/覆盖真实项目 ZC-2604、ZC-2605」被 `no_cross_project` 判为串项，导致 13 条全 fail（A01 55 分主因）→ 校验仅在「禁止/隔离」语境排除他项目引用；其余引用仍 fail。
2. **文档解析技术栈取反**：「不使用 FastAPI/Flask」被抽成 `fastapi`；背景里「从 Vue 迁移到 React」被判为栈冲突 → 负向词过滤 + 仅检查技术栈声明行；新增 `Python 标准库`、`本地运行` 选项。
3. **EVM 输入与公式**：AC=7000 > BAC=6400 曾被封顶 6400，TCPI 除零输出 `0.000`，纠偏动作仍建议「EAC 高于 BAC」→ AC 保留、TCPI 返回 `null`/`N/A`、TCPI 不适用时过滤该动作；A03 出现 AC 7000、TCPI N/A、无自相矛盾动作。
4. **脱敏回显泄漏**：`_strip_md` 剥掉 `*` 导致 A01 出现 `1388000`、`raw_notes` 掩码失效、脱敏计数漏手机号 → 保留掩码星号、原文只存库、提示词/统计只用脱敏值。
5. **通用模板串戏**：A02/A04/A05/A06/A07/A09/A10/A12 混入电商领域（商品、订单、库存、支付物流）；A04 ER 只 2 表、A05 表名 `t_2…t_12` 且 `PromptVers…` 截断、A04 引用不存在的「平台草稿」与字面量 `{users}`/`{scope}`；A10/A11 出现字面 `\n`；A13 字面量 `{evidence}` 与「复盘页」错名 → 全部按实体/范围/技术栈/验收真实渲染；A05 表清单用项目实体短名（ZC-2607 为 projects…eval_reports + users/audit_logs 共 14 表）；A13 证据源改缺陷单/评测运行/评分卡并改「项目/导出包」。
6. **预算/重复**：10/13 条超 5000（A01 最高 6045）；合规、技术栈、实体清单多处重复 → 精简重复段、A02 补验收/`raw_notes`、裁剪 A13 等；13 条全部 ≤5000。

### 17.3 修复后结果（与基线同项目同输入）

| 指标 | 基线 | 修复后 |
|---|---|---|
| 100 分条数 | 0 / 13 | **13 / 13** |
| 单条 tokens | 4,155–6,045；10 条 >5000 | **4,558–4,992；0 条 >5000** |
| 13 条合计 | 67,800 | **63,202**（省 4,598；缓存前缀 1,702，预计节省 20,424/32.3%） |
| 串项/栈冲突/占位符/字面 `\n` | 有 | 0（三项目 39/39 自动质检 pass） |
| 人工提示词质量 | 4.5 / 10 | **8.5 / 10**（可用 9，需真实模型输出验证——见 §17.5 边界） |

- 三项目：ZC-2607 13/13 100 分；ZC-2608（Spring Boot/Vue/MySQL，13 条）100 分且 4,032–4,927 tokens；ZC-2609（极简校园二手书栈，13 条）100 分且 3,354–4,037 tokens。
- **种子缓存口径说明**：V3.2 模板精简后，新种子（`--reset`/新库）中 ZC-2601 的 13 条提示词合计从 60,732 降到约 53.7k tokens，缓存节省占比 23.3% → **26.4%**、前缀占比 25.3% → **28.6%**（前缀 1,181 / 节省 14,172 不变；`tests/_v31_e2e.js` 已按新种子更新断言）；当前真实库里的 ZC-2601 仍保留 V3.1 旧版提示词（60,732 / 23.3%），不重置即可复现旧数字。§15.3 是 V3.1 时点留档。
- 真实链路：建档 → 解析 22/22（3 warning：OLE 伪装、30 周推算、AC>BAC）→ 生成 → 4 条 demo 执行（`demo-0.23`，4 条均 `cached_tokens=1702`，未扣积分）→ 3 条反馈（3/3.33/3，标签「太长/偏离技术栈/图纸报错」）→ CHG-0003（AC 6400→7000，已闭环）→ 采纳 S-DETAILED（A13 stale 标记）。
- 验证：`python -m unittest discover -s tests -p "test_*.py"` → **507 OK**（含新增 `tests/test_acceptance_fixes.py` 15 项；`docs/acceptance/evidence/full_test.txt`）；V3 E2E **147/147**、V3.1 E2E **55/55**（临时 DB 8788，未动真实库；`evidence/e2e_v3_final.txt`、`evidence/e2e_v31_final.txt`）；测试项目 ZC-2608/2609 已清理，真实库保留 7 个项目（ZC-2601–2607）、原账号与 `ZC-2604/2605` 未改。

### 17.4 用系统生成并落地「后续改进」

- 输入文档同时就是「本项目后续流程改进」的需求；系统据此生成 13 条可执行提示词（如 A03 用 EVM 口径驱动缺陷优先级、A10 安全质量门禁、A12 变更单、A13 复盘证据），4 条 demo 执行落库；随后按审计结论实施代码/文档/测试与验收。
- 产物：`docs/acceptance/REPORT.md`（12 节：方法/全链路/逐条 audit/前后对比/评分/三件事/边界/证据/交付入口）、`PRIORITIES.md`（P0 六项 + P1 五项 + P2）、`after/summary.json`、`evidence/`、`tests/acceptance_after.py`。

### 17.5 边界（如实说明）

- 综合评分：完成度 8.7、提示词质量 8.5、可用性 8.3、工程完成度 9.0、真实闭环 8.7 → **综合 8.6/10**。**最大未闭环**：未配置真实 LLM Key，13 条提示词只做了规则质检 + 人工全文审计 + 三项目泛化，没有「交给真实模型 → 看产物质量 → 回灌模板」的实证研究；demo 执行产出明确标注为确定性占位示例，不可外推为真模型效果。
- 沙箱边界沿用 §11：OAuth/支付/短信/邮件为本地沙箱；脱敏为规则级；EVM 为课程/演示口径；测试项目与真实账号处理如上。

---

## 18. 真实模型生成实验：提示词 → 可运行项目 → 反哺（2026-12-29）

> 详细报告：[`generated/jinfengming-pingpong/REALRUN-REPORT.md`](generated/jinfengming-pingpong/REALRUN-REPORT.md) · 工坊侧验收更新：[`docs/acceptance/jinfengming/REPORT.md`](docs/acceptance/jinfengming/REPORT.md) §1.5 / §11。

### 18.1 做了什么

- 以 ZC-2608（金凤鸣开题报告）的 13 条提示词（v6，后更新为 v9）为输入，用真实 DeepSeek `deepseek-chat` 驱动生成一套可运行项目；A01–A07 注入完整上游产物，A08–A13 注入上游摘录；`length` 自动续写。
- 真实调用 29 轮：prompt 1,007,102 / completion 168,733 / total 1,175,835 / cached 812,928 tokens；raw 13 份共 538,279 字符（`docs/acceptance/jinfengming/realrun/raw/`）。密钥来自用户已保存的 BYOK Provider Key，未写入仓库/日志/报告。
- 落地项目 `generated/jinfengming-pingpong/`：**Vue 3 + Vite + TS + Pinia** 前端 13 视图；**Spring Boot 3.3.5 + MyBatis-Plus 3.5.7 + Spring Security** 后端 58 个 Java 文件（56 主代码 + 2 测试；12 Controller / 11 Service / 9 Entity / 9 Mapper）；**MySQL 8.0.46** 9 表（7 核心 + `audit_logs` + `point_rules`）；5 模块、7 实体、3 角色；版本 `0.1.0`；`mvn spring-boot:run` + 前端 5173/4173。
- 真实产物验收：JUnit **8/8**、API **38/38**、Playwright **27 visits / 0 issues**（32 截图，`realrun/shots/`）、`npm run build` 通过；A04 的 5 图已从真实输出抽取为 `generated/jinfengming-pingpong/docs/diagrams/*.mmd`。

### 18.2 真实产物暴露的问题与反哺

| 偏差 | 处理 |
| --- | --- |
| A05 表数 7 vs 9（+`audit_logs`/`point_rules`）；A07 §0 又写 `point_rules` 不建表 | 项目按 A05 落 9 表，如实记录；待下轮统一「核心 7 + 辅助表」口径 |
| A05 种子赛事 1 为 `open` 却有成绩/榜单 | **回灌 A05 模板**：种子状态须符合业务状态机；项目按状态机限制录入/重算 |
| A06 `/api/universities` + 数组消费 vs A07 `/api/colleges` + `PageData` | **回灌 A06 模板**：以 A07 裁决端点为准 + 分页对象；实现按 A07 |
| A07 未定义成绩列表 `player/opponent` | **回灌 A07 模板**：补 `userNo/realNameMasked/collegeName/registrationNo`；前后端同步 |
| A07 密码路径 `PUT` vs 实现 `POST /reset-password`；`Idempotency-Key`、`/api/healthz` 口径不一 | 实现保留 `POST /reset-password` 并记录；待下轮统一 A07 文档 |
| A06「沿用仓库现有构建配置」与空仓库不符 | 新建 Vite 工程；浏览器验收由 `tools/verify_ui.cjs` 承担；记录为改进点 |
| A04 按 7 实体出图，A05 多 2 张辅助表 | 图纸保留 7 核心实体，报告披露 |

- 重生成 ZC-2608 → **v9**：13/13 `pass·100`，tokens **4,280–4,967**（合计 61,755）；`PROMPTS-FULL.md`/`after/` 已更新。
- 工坊回归：**507 单测 OK**、**V3 E2E 147/0**、**V3.1 E2E 55/0**、API 38/38、JUnit 8/8、UI 27 visits/0；`ZC-2604/2605` 哈希未变；临时库 8788 已清理，真库 8787 保留 8 项目。

### 18.3 边界（未做到什么）

- 真实模型只有 DeepSeek 单模型、每条提示词 1 次生成；未比较多模型/多次采样/真实用户盲评。
- 测试与验收脚本由同一模型生成，属于「模型自测 + 规则复核 + 人工抽查」，不等同独立第三方评审；无生产级并发/安全/运维验证。
- 生成项目使用本机 Docker MySQL（3307、实验口令）与 `DB_PASSWORD` 环境变量；生产部署前需替换凭据、补迁移与备份。
- A04 仅输出 Mermaid `.mmd` 与对照文档，未渲染图片/drawio；A08 未建独立 git 仓库；A09 未落文件日志切割/告警；`test:e2e` 脚本缺失（由 `tools/verify_ui.cjs` 代替）。

### 18.4 复现入口

```powershell
# 真实模型调用（需在工坊「钱包与密钥 → 模型密钥」配置 DeepSeek BYOK Key）
python tools\realrun\phase1.py
# 生成项目
cd generated\jinfengming-pingpong; # 见该目录 README §2
# 工坊回归
python -m unittest discover -s tests -p "test_*.py"
```
