# V3 验证报告 · 2026-12-26

> 取证时间：2026-12-26 07:51–08:06（Asia/Shanghai）；对象：`智程提示词工坊` V3 `3.0.0`（`D:\Projects\zhicheng-prompt-workshop`）。
> 结论：**自动化 426/426、独立冒烟 52/52、浏览器 E2E 147/147 全过；0 console error / 0 pageerror / 0 network anomaly；收尾干净种子已复核**。真实微信/QQ OAuth、真实支付、真实短信/邮件与真实 LLM 供应商计费未在无凭据环境中验证，交付边界见 §6。

## 1. 总结

| 验证项 | 命令/脚本 | 结果 | 证据 |
|---|---|---|---|
| 全量自动化测试 | `python -m unittest discover -s tests -p "test_*.py"` | **426 OK**（29.9s，exit 0） | `tests/_out_all.txt` |
| V3 HTTP 独立冒烟 | `python -X utf8 tests/_v3_smoke.py` | **52/52**（临时库 + 临时端口 + 真实 MCP 子进程） | `tests/_out_v3_smoke.txt` |
| V3 浏览器 E2E | `node tests/_v3_e2e.js` | **147/147 PASS**（07:51:42→07:55:42） | `tests/_out_v3/e2e-report.json`、`%TEMP%\zc-mock\v3e2e-run14.log` |
| 截图 | Playwright | **46 张 V3**（桌面 1440 共 34 + 移动 390 共 12） | `docs/screenshots/v3-*.png` |
| 健康检查 | `GET /api/health` | `3.0.0`，`v3=true`，`features.*` 全 `true`，`projects=3` | 本机 8787 实测 |
| 干净种子 | 测试后复核 | demo 2 项目 / 主 13 fresh / 社区 2 公开 / 主 RUN 3 / 余额 3280 | 本报告 §5 |

## 2. 自动化测试（426）

11 个测试文件，`tests/_out_all.txt` 留档；V3 模块测试均使用临时 DB / 临时资产目录，不碰 `data/workshop.db`：

| 文件 | 数量 | 覆盖 |
|---|---:|---|
| `test_content_a.py` | 6 | A01–A05 内容与预算（V1） |
| `test_content_b.py` | 7 | A06–A13 内容、联动与上下文（V1/V2；需干净种子） |
| `test_diagrams.py` | 83 | 五图引擎、Mermaid/DrawIO、语法与渲染降级 |
| `test_http_api.py` | 5 | V1 HTTP 生命周期、错误码、导出、重置 |
| `test_v2_core.py` | 5 | V2 画布 / 运行账本 / 助手状态机 |
| `test_v2_http.py` | 3 | V2 HTTP 集成 |
| `test_v3_auth.py` | 70 | 密码/验证码/沙箱扫码、会话/CSRF、角色、成员、禁用、审计 |
| `test_v3_billing.py` | 123 | 钱包、套餐、订单、沙箱支付、流水、API Key、Provider Key、AI 设置、LLM 网关 |
| `test_v3_community.py` | 40 | 发布、两栏详情、Star/Fork、README、成果/附件、下架、可见性 |
| `test_v3_intake.py` | 35 | txt/md/docx/pdf 抽取、字段识别、超限/不支持格式 |
| `test_v3_exec.py` | 49 | 执行、积分计费、BYOK/平台、Bridge 任务、MCP 工具与子进程 |
| **合计** | **426** | |

## 3. 独立 HTTP 冒烟（52）

`tests/_v3_smoke.py` 自起临时库 + 临时端口，不依赖 8787：

- 健康 / 元数据 / 演示账号登录 / 会话与 CSRF / 角色与成员 / 越权（匿名、非成员、viewer）；
- 文档导入：txt/md/docx/pdf 解析、识别统计、2MB 413、不支持格式 422；
- 社区：发布、两栏详情、Star、Fork、PATCH（编辑）、DELETE（撤回）、私有可见性、下架；
- 钱包：套餐、沙箱下单、模拟支付、余额/流水、重复确认 409；
- 密钥：API Key 明文仅一次、列表打码、吊销、Bearer 鉴权；Provider Key 加密存储与掩码；
- 执行与 Bridge：demo 执行、任务创建/认领/回填、MCP 配置与真实 `tools/mcp_server.py` 子进程（initialize、tools/list 7 工具、`zc_list_projects` 等）；
- 管理后台：总览、用户、订单、分享下架/恢复；
- 重置与清理：demo 账号 reset、临时目录/进程清理。

## 4. 浏览器 E2E（147/147）

脚本 `tests/_v3_e2e.js`；Chromium 1248；桌面 1440×900、移动 390×844；真实 8787；从干净种子起步，收尾自动 reset 并核对。报告 `tests/_out_v3/e2e-report.json`（`at=2026-12-25T23:55:42.647Z`，`pass=147, fail=[]`，`console/pageerror/net` 均为空，截图 46）。

13 段全过：

1. 种子核对（demo 2 项目 / 13 fresh / 社区 2 / RUN 3 / 余额 3280）
2. 登录/注册/验证码/微信+QQ 沙箱扫码/错误密码 401
3. 社区列表、搜索、排序、Star、两栏详情、成果锚点、Fork
4. 钱包：套餐下单 → 沙箱二维码 → 模拟支付 → 余额/流水
5. API Key 明文仅一次/打码/吊销、Provider Key、AI 设置
6. 文档导入（md 上传→识别→建项→生成；txt/docx/pdf；超 2MB 413）
7. AI 执行（demo）→ 发布 → 成果对照
8. Bridge 任务创建/认领/回填（API Key）+ MCP 展示
9. 成员邀请 → editor 可写 → 改 viewer 只读拦截 → 移除
10. 管理后台（总览/用户禁用启用/角色/订单筛选/内容下架恢复/非管理员 403）
11. 发布选择器 → 私密发布 → 私有不可见 → 我的社区 → 编辑分享 PATCH → 撤回 DELETE
12. V2 九视图回归 + Mermaid 5 图 + 画布 26 节点 + 工坊 Agent
13. 移动端 390×844（12 项无横向溢出）与收尾 reset 核对

负向口径：错误密码 401、非管理员后台 403、私密/已下架分享 403/404、被移除成员 403/404 为预期，按白名单核对后归零；其余 4xx/5xx、console error、pageerror 一律计失败。

## 5. 收尾 reset 与干净种子

`POST /api/demo/reset`（保留当前会话）后独立复核：

- `/api/health`：`ok=true, version=3.0.0, version_3=true, v3=true, features={auth,community,billing,intake,ai_execution}:true, projects=3`。
- demo：项目 2 个（ZC-2601 拾光集市、ZC-2602 实验室设备预约）；主项目 generated=13 / fresh=13 / stale=0 / 无 open 变更 / `published=true`；主项目 RUN 3 条；社区公开分享 2 条；我的分享 2 条；余额 3280 积分；无 E2E 残留项目/分享/密钥/订单/任务。
- curator `zhouyu@example.edu`：1 个种子 Fork 项目 ZC-2603；admin/curator 登录 200。
- 账号：demo（`demo@zhicheng.local` / `Demo@123456`）、admin（`admin@zhicheng.local` / `Admin@123456`）、curator（`zhouyu@example.edu` / `Demo@123456`）。

## 6. 联调中修复并复验的问题

1. **社区 PATCH/DELETE 路由遮蔽**：`GET /api/community/showcases/{id}` 的 `len(rest)==3` 分支提前 `_require_method(GET)`，导致编辑分享/撤回分享 405；补 `method == "GET"` 后 `PATCH → 200`、`DELETE → 200`，E2E 验证通过。
2. **`account.js` 的 `agentByKey` 引用错误**：改为 `import { store, agentByKey }`，执行记录/Bridge/成果链路恢复。
3. **新建项目识别统计硬编码 `/12`**：改为 `stats.filled / stats.total_fields`（22 字段）。
4. **登录页演示密码提示**：按 `/api/auth/config` 的 `demo_accounts[].password` 逐账号显示（admin 为 `Admin@123456`）。
5. **`POST /api/projects` 500**：`orchestrator.create_project` 返回 `{project: detail}`，HTTP 层改为直接返回；补 `RUN_NOT_FOUND` 映射。
6. **管理后台总览结构**：统一为扁平字段（users/projects/showcases/orders）并在前端/测试对齐。
7. **种子与 API-V3 §5 对齐**：2 个公开分享（均 demo）、周屿 Star/Fork、admin 500 积分、demo 3280 积分、干净钱包与密钥。
8. **上传体积**：`MAX_BODY` 提升到 12MB（业务文件 ≤2MB、附件 ≤6MB、base64 余量）。
9. **V3 鉴权适配旧测试**：`test_http_api` / `test_v2_http` 客户端自动以 demo 登录并带 Cookie/CSRF；保留匿名公开路由用例。

## 7. 边界与未验证项（如实说明）

- 真实微信/QQ OAuth、真实微信/QQ/支付宝/银行卡支付、真实短信/邮件发送：无外部 appid/商户号/网关凭据，交付为**沙箱全流程 + 生产适配器占位 + 配置文档**；不声称真实交易/真实 OAuth 已验证。
- 真实 LLM 供应商（DeepSeek/OpenAI 等）调用：无真实 Key；BYOK 加密存储、平台积分扣费、LLM 网关契约由模块测试 mock 与冒烟覆盖；demo 引擎离线、不扣积分。
- E2E 的 MCP 部分使用真实 API Key 走 HTTP 认领/回填；MCP 子进程在独立冒烟中真实启动验证，页面 MCP 配置为静态说明。
- 管理后台按约定收敛：用户 role/status、订单只读、分享下架/恢复；无退款、对账、人工调账、审计日志导出。
- 提示词历史只读（复制/下载/回看），无回滚端点（V2 起即如此）。
- 并发/多实例：执行使用线程异步、Bridge 认领为乐观锁；未做 Redis/Celery 与多实例压测。
- 浏览器验证基于本机 Chromium 1440×900 / 390×844；未覆盖 Safari/Firefox 与真机。
- 上线前必须：改演示账号密码、关闭沙箱（`ZC_AUTH_SANDBOX=0` / `ZC_PAY_SANDBOX=0`）、更换 `ZC_SECRET_KEY`、启用 HTTPS、备份密钥与数据库。

## 8. 复现

```powershell
cd D:\Projects\zhicheng-prompt-workshop
python -X utf8 run.py --port 8787            # 终端 A（服务 + 干净种子；--reset 可强制重置）
python -X utf8 -m unittest discover -s tests -p "test_*.py"   # 426 tests（约 30s）
python -X utf8 tests\_v3_smoke.py            # 独立冒烟 52 项（自起临时服务）
node tests\_v3_e2e.js                        # 浏览器 E2E 147 项（需 8787 与 Playwright/Chromium）
```

更多：`README.md` §14、`docs/V3-BRIEF.md` §14、`docs/DESIGN.md` §14、`docs/API-V3.md`。
