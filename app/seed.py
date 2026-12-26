"""演示数据种子：构造可复现的双项目、多版本、变更闭环、反馈迭代与 V3 社区钱包数据。

主项目（拾光集市 · 校园二手交易平台）时间线：
    now-8d   创建项目（v1 档案），生成 A01–A13 共 13 条 v1 提示词
    now-3d   写入 5 条反馈（覆盖过长 / 缺前端状态 / 技术栈 / 图纸 / 评分点）
    now-2d   变更 CHG-0001（预算 6000→6400、实际成本 3600→4100），影响 11 个 Agent
             → 重生成 11 条并自动闭环，A01/A02 保持 v1
    now-1h   变更 CHG-0002（范围 / 实体 / 背景补充“评价信用”与“信用记录”），影响全部 13 个 Agent
             → 全量重生成并闭环；A01/A02 到 v2，其余到 v3
次项目（实验室设备预约系统）：
    now-2h   创建项目，生成 A01–A05 共 5 条 v1 提示词，停在第 3 阶段前。

V3 种子（账号 / 钱包 / 社区）：
    - 账号：u_demo（演示用户，demo@zhicheng.local / Demo@123456）、
            u_admin（管理员，admin@zhicheng.local / Admin@123456）、
            u_curator（社区互动用户，zhouyu@example.edu / Demo@123456）。
    - 钱包：demo 新用户赠金 200 + 进阶包充值 ¥30（3000 + 赠 200）- 消耗 120 = 3280；
            admin 赠 500；curator 赠 200。
    - 社区：主项目公开发布（手写 README + 两条成果节选），co-curator star/fork 主分享；
            次项目公开发布（自动 README），curator 点 star。
"""

from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta
from typing import Any

from . import auth, billing, community, registry, secure
from .orchestrator import Orchestrator
from .store import Store, new_id

MAIN_PROJECT_ID = "p_demo_main"
LAB_PROJECT_ID = "p_demo_lab"

DEMO_USER_ID = "u_demo"
ADMIN_USER_ID = "u_admin"
CURATOR_USER_ID = "u_curator"

DEMO_EMAIL = "demo@zhicheng.local"
ADMIN_EMAIL = "admin@zhicheng.local"
CURATOR_EMAIL = "zhouyu@example.edu"
DEMO_PASSWORD = "Demo@123456"
ADMIN_PASSWORD = "Admin@123456"

DEMO_WALLET_BALANCE = 3280

CHG1_NOTE = "课程答辩前与组员核对预算：追加 400 元演示物料与云资源预算，并同步实际支出。"
CHG2_NOTE = "答辩反馈要求补充“评价信用”模块与信用记录实体，同步更新范围、实体与背景描述。"

FEEDBACK_SEED: list[dict[str, Any]] = [
    {
        "agent_key": "database",
        "rating": 4,
        "outcome": "success",
        "issue_tags": ["too_long"],
        "comment": "表结构提示词偏长，复制到工具有点费劲，但字段和索引建议可以直接用。",
    },
    {
        "agent_key": "requirements",
        "rating": 3,
        "outcome": "partial",
        "issue_tags": ["missing_rubric"],
        "comment": "验收标准没有覆盖课程评分点里的“需求可追溯”，老师退回补了一次。",
    },
    {
        "agent_key": "diagrams",
        "rating": 2,
        "outcome": "failed",
        "issue_tags": ["diagram_error"],
        "comment": "导出的顺序图在 DrawIO 里连线错位，Mermaid 里有一个节点名和 ER 图不一致。",
    },
    {
        "agent_key": "backend",
        "rating": 3,
        "outcome": "partial",
        "issue_tags": ["off_stack", "too_long"],
        "comment": "后端模板举例仍按 Java/Spring 的分层写法，和实际 Python/FastAPI 技术栈对不上，也偏长。",
    },
    {
        "agent_key": "frontend",
        "rating": 2,
        "outcome": "partial",
        "issue_tags": ["too_long", "missing_detail"],
        "comment": "生成的前端提示词太长，而且没有覆盖 Pinia 状态持久化与空态/错误态，联调时又补了一轮。",
    },
]

MAIN_README = """# 拾光集市 · 校园二手交易平台

> 课程设计 · 软件工程 + 项目管理（双标准） · Vue 3 + Python · FastAPI

面向在校学生的校园闲置物品交易平台，支持商品发布、搜索筛选、下单交易、站内消息与评价信用。课程设计需要完整软件工程文档，并用项目管理十大知识领域与挣值分析展示过程管理。

## 这套提示词怎么来的

- 从项目档案出发，按「立 · 绘 · 造 · 守 · 炼」五阶段串行生成 **13 条**提示词；
- 每条提示词绑定项目上下文指纹与上游产物，可复制、可下载、可回溯版本；
- 档案变更会触发受影响工序重算，真实使用反馈会沉淀为模板优化建议。

## 技术栈

- 前端：Vue 3 + Vite + Pinia + Vue Router
- 后端：Python 3.12 + FastAPI + SQLAlchemy + Pydantic
- 数据库：Postgres 16（开发期可用 SQLite）
- 工程：Git 分支策略、OpenAPI 契约、结构化日志与审计

## 提示词清单

| 阶段 | 工序 | 用途 |
| --- | --- | --- |
| 立 · 立项与规划 | A01 脱敏预检 / A02 需求立项 / A03 挣值分析 | 敏感信息上锁、需求澄清与验收口径、EVM 挣值体检 |
| 绘 · 规划设计 | A04 图纸生成 / A05 数据库设计 | 用例图、模块图、架构图、顺序图、ER 图与表结构/索引/范式 |
| 造 · 开发实现 | A06 前端 / A07 后端 / A08 版本管理 / A09 日志规范 | 页面与状态、接口与事务、分支与 Commit、日志埋点 |
| 守 · 测试运维 | A10 安全质量 / A11 文档对齐 | 安全审计、测试用例、需求-设计-测试追踪、文档模板 |
| 炼 · 复盘迭代 | A12 变更感知 / A13 反馈迭代 | 变更影响分析、回滚预案、反馈复盘与模板优化 |

## 设计亮点

- **引用而非复制**：上游产物以「上游依据」引用块拼接，改一处不必手改十三处；
- **脱敏先行**：敏感字段在展示与生成前统一脱敏，原始值仅保存在本机 SQLite；
- **可追溯**：每次重生成保留历史版本与变更单，反馈可回链到具体版本；
- **课程适配**：内置软件工程生命周期与 PMBOK 十大知识领域评分点，可按课程切换档位。

## 成果节选

- 数据库 ER 图与 8 张核心表（用户 / 商品 / 订单 / 评价 / 消息 / 信用记录 / 分类 / 举报）；
- 后端 FastAPI 分层与事务边界、统一异常与结构化日志；
- 前端商品流、下单、消息与信用档案页面状态机。

> 本 README 与项目数据均为演示用虚构内容，不含真实个人信息。
"""

MAIN_ARTIFACTS: list[dict[str, Any]] = [
    {
        "kind": "text",
        "title": "数据库 ER 设计摘要（A05 产出节选）",
        "agent_key": "database",
        "content": """## 核心实体与关系

| 表 | 说明 | 关键字段 |
| --- | --- | --- |
| users | 用户与信用档案 | id, nickname, credit_score, status |
| items | 商品 | id, seller_id, title, price_cents, status |
| orders | 订单 | id, item_id, buyer_id, amount_cents, status |
| reviews | 评价 | id, order_id, from_user, to_user, rating |
| messages | 站内消息 | id, thread_id, sender_id, content |
| credit_records | 信用记录 | id, user_id, delta, reason, created_at |

- 订单从 `pending → paid → delivered → completed`，取消与超时回补库存；
- 评价完成后写入 `credit_records`，信用分变化可追溯；
- 高频查询：`items(status, category_id, created_at)`、`orders(buyer_id, status)`。

```mermaid
erDiagram
  USERS ||--o{ ITEMS : sells
  USERS ||--o{ ORDERS : buys
  ITEMS ||--o{ ORDERS : "被下单"
  ORDERS ||--o{ REVIEWS : "产生评价"
  USERS ||--o{ CREDIT_RECORDS : "信用变动"
```
""",
    },
    {
        "kind": "text",
        "title": "后端分层与接口约定（A07 产出节选）",
        "agent_key": "backend",
        "content": """## 分层

`router → service → repository → model`，路由层不写业务事务；幂等键放在支付与下单接口。

## 关键接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/items?q=&category=&page=` | 商品检索与分页 |
| POST | `/api/items` | 发布商品（校验敏感词与图片） |
| POST | `/api/orders` | 创建订单（幂等键 + 库存预占） |
| POST | `/api/orders/{id}/pay` | 沙箱支付回调（幂等） |
| POST | `/api/orders/{id}/review` | 互评并更新信用分 |
| GET | `/api/messages/threads` | 站内消息会话列表 |

## 约定

- 统一响应：`{ data, error }`；错误码 `VALIDATION_FAILED / NOT_FOUND / CONFLICT / FORBIDDEN`；
- 日志：请求 ID、用户、耗时、结果码；敏感字段脱敏后再落盘；
- 所有写接口要求 `X-Idempotency-Key`（前端下单自动生成）。
""",
    },
]


def _iso(dt: datetime) -> str:
    return dt.astimezone().isoformat(timespec="seconds")


def _expect(result: dict[str, Any], label: str) -> None:
    failed = result.get("failed") or []
    skipped = result.get("skipped") or []
    if failed or skipped:
        detail = []
        for item in failed:
            detail.append(f"失败 {item.get('id')} {item.get('name')}: {item.get('error')}")
        for item in skipped:
            detail.append(f"跳过 {item.get('id')} {item.get('name')}: {item.get('reason')}")
        raise RuntimeError(f"seed 生成失败（{label}）：" + "；".join(detail))


def _main_initial_data() -> dict[str, Any]:
    template = copy.deepcopy(registry.PROJECT_TEMPLATES[0]["data"])
    initial = dict(template)
    # 初始版本：尚无“评价信用”模块；预算与成本为变更前口径；raw_notes 含待脱敏的敏感示例。
    initial["description"] = (
        "面向在校学生的校园闲置物品交易平台，支持商品发布、搜索筛选、下单交易与站内消息；"
        "课程设计需要完整软件工程文档，并用项目管理十大知识领域与挣值分析展示过程管理。"
    )
    initial["scope"] = "商品发布、搜索筛选、下单交易、站内消息、后台管理"
    initial["entities"] = "用户、商品、订单、评价、消息"
    initial["budget"] = 6000
    initial["actual_cost"] = 3600
    initial["raw_notes"] = (
        "联系人：林晓雨，电话 13800138000，邮箱 lin.xiaoyu@example.edu.cn；"
        "另有部分二手教材交易需求待确认，汇报材料中不要出现真实姓名与联系方式。"
    )
    return initial


def _main_final_data() -> dict[str, Any]:
    final = copy.deepcopy(registry.PROJECT_TEMPLATES[0]["data"])
    final["entities"] = "用户、商品、订单、评价、消息、信用记录"
    return final


# ---------------------------------------------------------------------------
# V3：账号 / 钱包 / 社区
# ---------------------------------------------------------------------------


def _seed_accounts(store: Store, now: datetime) -> None:
    """创建三个演示账号并写入钱包流水（幂等：已存在的用户跳过）。

    密码均为演示凭据；真实使用时请注册自己的账号，或部署后修改演示密码。
    """
    accounts = [
        {
            "id": DEMO_USER_ID,
            "name": "林同学",
            "email": DEMO_EMAIL,
            "password": DEMO_PASSWORD,
            "role": "user",
            "credits": DEMO_WALLET_BALANCE,
            "color": "#B4442E",
            "bio": "课程设计小队成员 · 用 AI 把想法跑成项目",
        },
        {
            "id": ADMIN_USER_ID,
            "name": "课程助教",
            "email": ADMIN_EMAIL,
            "password": ADMIN_PASSWORD,
            "role": "admin",
            "credits": 500,
            "color": "#245744",
            "bio": "工坊管理员 · 审核社区分享与账号",
        },
        {
            "id": CURATOR_USER_ID,
            "name": "周屿",
            "email": CURATOR_EMAIL,
            "password": DEMO_PASSWORD,
            "role": "user",
            "credits": 200,
            "color": "#3E5C76",
            "bio": "爱逛社区的前端同学",
        },
    ]
    created_at = _iso(now - timedelta(days=35))
    with store._lock:
        existing = {
            row["id"] for row in store._conn.execute("SELECT id FROM users").fetchall()
        }
        for acc in accounts:
            if acc["id"] in existing:
                continue
            store._conn.execute(
                "INSERT INTO users(id, name, email, phone, password_hash, role, status, credits, "
                "avatar_color, bio, settings, created_at, last_login_at) "
                "VALUES(?, ?, ?, NULL, ?, ?, 'active', ?, ?, ?, '{}', ?, ?)",
                (
                    acc["id"],
                    acc["name"],
                    acc["email"],
                    secure.hash_password(acc["password"]),
                    acc["role"],
                    acc["credits"],
                    acc["color"],
                    acc["bio"],
                    created_at,
                    _iso(now - timedelta(days=1)),
                ),
            )
        store._conn.commit()


def _seed_credit_tx(store: Store, uid: str, rows: list[tuple[str, str, int, int, str, str, datetime]]) -> None:
    """rows: (id, kind, amount, balance_after, title, ref_type, ref_id?, at) —— 缺省 ref 用空串。"""
    with store._lock:
        for rid, kind, amount, balance_after, title, ref_type, ref_id, at in rows:  # type: ignore[misc]
            store._conn.execute(
                "INSERT OR REPLACE INTO credit_transactions"
                "(id, user_id, kind, amount, balance_after, title, ref_type, ref_id, created_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (rid, uid, kind, amount, balance_after, title, ref_type, ref_id or "", _iso(at)),
            )
        store._conn.commit()


def _seed_wallet(store: Store, now: datetime) -> None:
    """演示钱包：充值订单 + 流水。仅在演示用户尚无任何流水时写入。"""
    with store._lock:
        has_tx = store._conn.execute(
            "SELECT 1 FROM credit_transactions WHERE user_id = ? LIMIT 1", (DEMO_USER_ID,)
        ).fetchone()
        if has_tx:
            return
    t_grant = now - timedelta(days=10)
    t_order = now - timedelta(days=5)
    t_usage = now - timedelta(days=2)
    order_id = "ord_seed_demo"
    with store._lock:
        store._conn.execute(
            "INSERT OR REPLACE INTO orders"
            "(id, user_id, package_id, title, amount_cents, credits, method, status, qr_payload, "
            "provider_txn, created_at, expires_at, paid_at, meta) "
            "VALUES(?, ?, 'p_pro', '进阶包', 3000, 3200, 'wechat', 'paid', '', 'sandbox-seed', ?, ?, ?, ?)",
            (
                order_id,
                DEMO_USER_ID,
                _iso(t_order),
                _iso(t_order + timedelta(minutes=30)),
                _iso(t_order + timedelta(minutes=2)),
                json.dumps({"bonus": 200, "credits": 3000}, ensure_ascii=False),
            ),
        )
        store._conn.commit()

    _seed_credit_tx(
        store,
        DEMO_USER_ID,
        [
            ("ct_seed_demo_grant", "grant", 200, 200, "新用户 · 注册礼", "register", DEMO_USER_ID, t_grant),
            ("ct_seed_demo_recharge", "recharge", 3000, 3200, "充值 · 进阶包", "order", order_id, t_order),
            ("ct_seed_demo_bonus", "bonus", 200, 3400, "充值赠送 · 进阶包", "order", order_id, t_order + timedelta(seconds=1)),
            ("ct_seed_demo_usage", "usage", -120, 3280, "AI 生成消耗 · 拾光集市 · 数据库设计", "execution", "", t_usage),
        ],
    )
    _seed_credit_tx(
        store,
        ADMIN_USER_ID,
        [("ct_seed_admin_grant", "grant", 500, 500, "管理员初始额度", "seed", "", now - timedelta(days=30))],
    )
    _seed_credit_tx(
        store,
        CURATOR_USER_ID,
        [("ct_seed_curator_grant", "grant", 200, 200, "新用户 · 注册礼", "register", CURATOR_USER_ID, now - timedelta(days=6))],
    )
    # 确保 users.credits 与流水末笔余额一致
    with store._lock:
        store._conn.execute("UPDATE users SET credits = ? WHERE id = ?", (DEMO_WALLET_BALANCE, DEMO_USER_ID))
        store._conn.execute("UPDATE users SET credits = 500 WHERE id = ?", (ADMIN_USER_ID,))
        store._conn.execute("UPDATE users SET credits = 200 WHERE id = ?", (CURATOR_USER_ID,))
        store._conn.commit()


def _seed_community(store: Store, now: datetime) -> dict[str, Any]:
    """演示社区：两个公开分享、成果节选、star 与 fork。仅在没有分享时写入。"""
    with store._lock:
        count = store._conn.execute("SELECT COUNT(*) AS c FROM showcases").fetchone()["c"]
        if int(count or 0) > 0:
            return {"skipped": True}

    # 1) 主项目发布（手写 README）
    published = community.publish(
        store,
        DEMO_USER_ID,
        MAIN_PROJECT_ID,
        {
            "title": "拾光集市 · 校园二手交易平台",
            "tagline": "把课程设计做成能上线的小产品：从需求、数据库到前后端与运维的一整套提示词",
            "tags": ["校园二手", "课程设计", "Vue 3", "FastAPI"],
            "visibility": "public",
            "readme": MAIN_README,
            "readme_auto": False,
        },
    )
    main_sid = published["showcase"]["id"]

    # 2) 主分享成果节选
    for art in MAIN_ARTIFACTS:
        community.add_artifact(store, DEMO_USER_ID, main_sid, art)

    # 3) 次项目发布（自动生成 README）
    lab_pub = community.publish(
        store,
        DEMO_USER_ID,
        LAB_PROJECT_ID,
        {
            "title": "实验室设备预约系统 · 课程设计",
            "tagline": "实验室设备预约、审批、归还与报修：Spring Boot 技术栈的课程设计样本",
            "tags": ["课程设计", "Spring Boot", "设备预约"],
            "visibility": "public",
        },
    )
    lab_sid = lab_pub["showcase"]["id"]

    # 4) 社区互动：curator 与 admin 给主分享 star，curator 再 fork；curator 给次项目 star
    community.star(store, CURATOR_USER_ID, main_sid)
    community.star(store, ADMIN_USER_ID, main_sid)
    community.star(store, CURATOR_USER_ID, lab_sid)

    # 5) curator fork 主项目：生成一个 fork 项目（演示「Fork 后继续改」）
    fork_result = community.fork(store, CURATOR_USER_ID, main_sid)
    fork_pid = (fork_result.get("project") or {}).get("id", "")

    return {
        "main_showcase_id": main_sid,
        "lab_showcase_id": lab_sid,
        "fork_project_id": fork_pid,
        "fork_already": bool(fork_result.get("already")),
    }


def _seed_v3(store: Store, now: datetime) -> dict[str, Any]:
    _seed_accounts(store, now)
    _seed_wallet(store, now)
    return _seed_community(store, now)


def seed_demo(store: Store) -> dict[str, Any]:
    """写入完整演示数据。调用前请确保数据库为空（或先 reset_schema）。"""
    orch = Orchestrator(store)
    now = datetime.now().astimezone()
    t0 = now - timedelta(days=8)
    t_feedback = now - timedelta(days=3)
    t_change1 = now - timedelta(days=2)
    t_change2 = now - timedelta(hours=1)
    t_lab = now - timedelta(hours=2)

    initial = _main_initial_data()
    final = _main_final_data()
    settings = {"detail_level": "standard", "token_budget": 5000, "include_examples": True, "extra_checks": []}

    # 0) V3 账号（先建用户，项目才能归属演示用户）
    _seed_accounts(store, now)

    # 1) 主项目：创建并生成 v1 全量
    main_code = store.next_project_code(_iso(t0))
    created = orch.create_project(
        {"data": initial, "settings": settings},
        at=_iso(t0),
        code=main_code,
        project_id=MAIN_PROJECT_ID,
        user_id=DEMO_USER_ID,
    )
    if created["project"]["project"]["code"] != main_code:
        raise RuntimeError("seed 主项目创建异常")
    res = orch.generate_all(MAIN_PROJECT_ID, {"use_ai": None, "trigger": "seed"}, at=_iso(t0))
    _expect(res, "主项目 v1")

    # 2) 反馈：5 条，覆盖全部 5 个建议规则（S-DETAILED 因存在 too_long 不触发）
    for item in FEEDBACK_SEED:
        added = orch.add_feedback(MAIN_PROJECT_ID, item, at=_iso(t_feedback))
        if not added.get("item"):
            raise RuntimeError("seed 反馈写入失败")

    # 3) 变更 CHG-0001：预算 / 实际成本 → 11 个 Agent 受影响，自动闭环
    patched = orch.update_project(
        MAIN_PROJECT_ID,
        {"data": {"budget": final["budget"], "actual_cost": final["actual_cost"]}, "change_note": CHG1_NOTE},
        at=_iso(t_change1),
    )
    change1 = patched.get("change") or {}
    if not change1 or change1.get("status") != "open":
        raise RuntimeError("seed 变更 CHG-0001 创建失败")
    regen1 = orch.regenerate_change(MAIN_PROJECT_ID, change1["id"], {"use_ai": None, "trigger": "seed"}, at=_iso(t_change1))
    _expect(regen1, "CHG-0001 重生成")
    if (regen1.get("change") or {}).get("status") != "resolved":
        raise RuntimeError("seed CHG-0001 未闭环：" + str((regen1.get("change") or {}).get("remaining")))
    if len(regen1.get("generated") or []) != 11:
        raise RuntimeError(f"seed CHG-0001 期望生成 11 条，实际 {len(regen1.get('generated') or [])}")

    # 4) 变更 CHG-0002：范围 / 实体 / 背景 → 全部 13 个 Agent 受影响，自动闭环
    patched2 = orch.update_project(
        MAIN_PROJECT_ID,
        {
            "data": {
                "description": final["description"],
                "scope": final["scope"],
                "entities": final["entities"],
            },
            "change_note": CHG2_NOTE,
        },
        at=_iso(t_change2),
    )
    change2 = patched2.get("change") or {}
    if not change2 or change2.get("status") != "open":
        raise RuntimeError("seed 变更 CHG-0002 创建失败")
    regen2 = orch.regenerate_change(MAIN_PROJECT_ID, change2["id"], {"use_ai": None, "trigger": "seed"}, at=_iso(t_change2))
    _expect(regen2, "CHG-0002 重生成")
    if (regen2.get("change") or {}).get("status") != "resolved":
        raise RuntimeError("seed CHG-0002 未闭环：" + str((regen2.get("change") or {}).get("remaining")))
    if len(regen2.get("generated") or []) != 13:
        raise RuntimeError(f"seed CHG-0002 期望生成 13 条，实际 {len(regen2.get('generated') or [])}")

    # 5) 次项目：实验室设备预约系统，仅生成前两阶段 5 条
    lab_data = copy.deepcopy(registry.PROJECT_TEMPLATES[1]["data"])
    lab_code = store.next_project_code(_iso(t_lab))
    orch.create_project(
        {"data": lab_data, "settings": settings},
        at=_iso(t_lab),
        code=lab_code,
        project_id=LAB_PROJECT_ID,
        user_id=DEMO_USER_ID,
    )
    lab_res = orch.generate_all(
        LAB_PROJECT_ID,
        {"agent_keys": ["privacy", "requirements", "evm", "diagrams", "database"], "use_ai": None, "trigger": "seed"},
        at=_iso(t_lab),
    )
    _expect(lab_res, "次项目 v1")

    # 6) V3：钱包 + 社区（发布 / star / fork）
    v3_info = _seed_v3(store, now)

    # 7) 自检：版本、状态、闭环、脱敏、账号/钱包/社区
    checks = _self_check(store, orch, v3_info)
    return {
        "ok": True,
        "seeded_at": _iso(now),
        "projects": [
            {"id": MAIN_PROJECT_ID, "code": main_code, "name": initial["name"]},
            {"id": LAB_PROJECT_ID, "code": lab_code, "name": lab_data["name"]},
        ],
        "checks": checks,
    }


def _self_check(store: Store, orch: Orchestrator, v3_info: dict[str, Any] | None = None) -> dict[str, Any]:
    """种子自检：任何一项不满足都抛错，避免带病启动。"""
    from . import presenter

    detail = presenter.project_detail(store, MAIN_PROJECT_ID)
    versions = {}
    stale = []
    for stage in detail["stages"]:
        for agent in stage["agents"]:
            prompt = agent.get("prompt") or {}
            versions[agent["key"]] = prompt.get("version")
            if prompt.get("stale"):
                stale.append(agent["key"])
    expected = {
        "privacy": 2,
        "requirements": 2,
        "evm": 3,
        "diagrams": 3,
        "database": 3,
        "frontend": 3,
        "backend": 3,
        "version": 3,
        "logging": 3,
        "security": 3,
        "docs": 3,
        "change": 3,
        "feedback": 3,
    }
    if versions != expected:
        raise RuntimeError(f"seed 版本自检失败：{versions} != {expected}")
    if stale:
        raise RuntimeError(f"seed 存在过期提示词：{stale}")
    changes = presenter.changes_view(store, MAIN_PROJECT_ID)["changes"]
    if len(changes) != 2 or any(c.get("status") != "resolved" for c in changes):
        raise RuntimeError("seed 变更闭环自检失败")
    if any(c.get("resolved_count") != c.get("total") for c in changes):
        raise RuntimeError("seed 变更 resolved_count 自检失败")
    fb = presenter.feedback_view(store, MAIN_PROJECT_ID)
    if fb["summary"].get("count") != 5:
        raise RuntimeError("seed 反馈自检失败")
    suggestion_ids = {item["id"] for item in fb["summary"].get("suggestions") or []}
    expected_suggestions = {"S-CONCISE", "S-STACK", "S-DIAGRAM", "S-FRONTEND-STATE", "S-RUBRIC"}
    if suggestion_ids != expected_suggestions:
        raise RuntimeError(f"seed 建议自检失败：{sorted(suggestion_ids)} != {sorted(expected_suggestions)}")
    masking = detail["project"].get("masking") or {}
    if int(masking.get("count") or 0) < 3:
        raise RuntimeError(f"seed 脱敏自检失败：仅识别到 {masking.get('count')} 处敏感信息")
    # 原始敏感值不得出现在任何当前提示词或反馈文本中
    raw_values = ["13800138000", "lin.xiaoyu@example.edu.cn", "林晓雨"]
    for stage in detail["stages"]:
        for agent in stage["agents"]:
            prompt = agent.get("prompt") or {}
            if not prompt.get("version"):
                continue
            text = presenter.prompt_record(store, MAIN_PROJECT_ID, agent["key"]).get("text", "")
            for raw in raw_values:
                if raw in text:
                    raise RuntimeError(f"seed 泄漏自检失败：{agent['key']} 含原始敏感值 {raw}")
    for item in fb["items"]:
        for raw in raw_values:
            if raw in (item.get("comment") or ""):
                raise RuntimeError(f"seed 反馈泄漏自检失败：{raw}")
    lab = presenter.project_detail(store, LAB_PROJECT_ID)
    lab_generated = sum(
        1 for stage in lab["stages"] for agent in stage["agents"] if agent.get("prompt")
    )
    if lab_generated != 5:
        raise RuntimeError(f"seed 次项目自检失败：生成 {lab_generated} 条")

    # --- V3 自检 ---
    community_checks: dict[str, Any] = {}
    for uid, email in (
        (DEMO_USER_ID, DEMO_EMAIL),
        (ADMIN_USER_ID, ADMIN_EMAIL),
        (CURATOR_USER_ID, CURATOR_EMAIL),
    ):
        u = auth.get_user(store, uid)
        if not u or (u.get("email") or "").lower() != email:
            raise RuntimeError(f"seed 账号自检失败：{uid}")
    demo_u = auth.get_user(store, DEMO_USER_ID) or {}
    admin_u = auth.get_user(store, ADMIN_USER_ID) or {}
    if demo_u.get("role") != "user" or admin_u.get("role") != "admin":
        raise RuntimeError("seed 角色自检失败")
    wallet = billing.wallet(store, DEMO_USER_ID)
    if wallet.get("balance") != DEMO_WALLET_BALANCE:
        raise RuntimeError(f"seed 钱包自检失败：余额 {wallet.get('balance')} != {DEMO_WALLET_BALANCE}")
    if len(wallet.get("recent_transactions") or []) < 4:
        raise RuntimeError("seed 钱包流水自检失败")
    if len(wallet.get("recent_orders") or []) < 1:
        raise RuntimeError("seed 订单自检失败")

    published = community.list_showcases(store, viewer=None, sort="recent", page=1, limit=20)
    items = published.get("items") or []
    if len(items) < 2:
        raise RuntimeError(f"seed 社区自检失败：公开分享 {len(items)} 个")
    main_sid = (v3_info or {}).get("main_showcase_id") or ""
    if not main_sid:
        raise RuntimeError("seed 社区自检失败：缺少主分享 id")
    show = community.get_showcase(store, main_sid, viewer=None)
    if len(show.get("prompts") or []) != 13:
        raise RuntimeError(f"seed 社区自检失败：主分享提示词 {len(show.get('prompts') or [])} 条")
    if not (show.get("readme") or "").strip():
        raise RuntimeError("seed 社区自检失败：主分享 README 为空")
    if len(show.get("artifacts") or []) < 2:
        raise RuntimeError(f"seed 社区自检失败：主分享成果 {len(show.get('artifacts') or [])} 个")
    stars = int(show.get("stars") or 0)
    forks = int(show.get("forks") or show.get("fork_count") or 0)
    if stars < 2 or forks < 1:
        raise RuntimeError(f"seed 社区自检失败：主分享 star={stars} fork={forks}")
    cur_show = community.get_showcase(store, (v3_info or {}).get("lab_showcase_id") or "", viewer=None)
    if not (cur_show.get("readme") or "").strip():
        raise RuntimeError("seed 社区自检失败：次分享 README 为空")
    with store._lock:
        fork_rows = store._conn.execute(
            "SELECT id, code FROM projects WHERE user_id = ?", (CURATOR_USER_ID,)
        ).fetchall()
    if not fork_rows:
        raise RuntimeError("seed 社区自检失败：curator 未获得 fork 项目")
    community_checks = {
        "showcases_public": len(items),
        "main_prompts": len(show.get("prompts") or []),
        "main_artifacts": len(show.get("artifacts") or []),
        "main_stars": stars,
        "main_forks": forks,
        "main_readme_chars": len(show.get("readme") or ""),
        "fork_project": fork_rows[0]["code"],
        "wallet_balance": wallet.get("balance"),
        "accounts": [DEMO_USER_ID, ADMIN_USER_ID, CURATOR_USER_ID],
    }

    return {
        "main_versions": versions,
        "changes": [c["id"] for c in changes],
        "suggestions": sorted(suggestion_ids),
        "masking_count": masking.get("count"),
        "lab_generated": lab_generated,
        "community": community_checks,
    }


def ensure_seed(store: Store) -> dict[str, Any] | None:
    """数据库为空时写入演示数据；已有项目则跳过（旧 V2 库补齐基础账号）。"""
    if store.list_projects():
        # 旧库升级：若尚无用户，则只补基础账号，不重写项目数据
        with store._lock:
            has_user = store._conn.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None
        if not has_user:
            _seed_accounts(store, datetime.now().astimezone())
            _seed_wallet(store, datetime.now().astimezone())
        return None
    return seed_demo(store)


def reset_demo(store: Store, keep_user_id: str | None = None) -> dict[str, Any]:
    """清空全部数据并重新写入演示数据；可选保留当前登录用户的会话（不丢登录态）。"""
    user_row = None
    session_rows: list[dict[str, Any]] = []
    if keep_user_id:
        with store._lock:
            row = store._conn.execute("SELECT * FROM users WHERE id = ?", (keep_user_id,)).fetchone()
            if row is not None:
                user_row = dict(row)
            session_rows = [
                dict(r)
                for r in store._conn.execute(
                    "SELECT * FROM sessions WHERE user_id = ?", (keep_user_id,)
                ).fetchall()
            ]
    store.reset_schema()
    result = seed_demo(store)

    if keep_user_id and (user_row is not None or session_rows):
        builtins = {DEMO_USER_ID, ADMIN_USER_ID, CURATOR_USER_ID}
        with store._lock:
            if user_row is not None and keep_user_id not in builtins:
                # 自定义账号也一并保留，避免重置后掉登录
                cols = [
                    "id", "name", "email", "phone", "password_hash", "role", "status",
                    "credits", "avatar_color", "bio", "settings", "created_at", "last_login_at",
                ]
                vals = [user_row.get(c) for c in cols]
                store._conn.execute(
                    f"INSERT OR REPLACE INTO users({', '.join(cols)}) VALUES({', '.join('?' for _ in cols)})",
                    vals,
                )
            for s in session_rows:
                store._conn.execute(
                    "INSERT OR REPLACE INTO sessions"
                    "(id, user_id, token_hash, csrf_token, kind, user_agent, created_at, last_seen_at, expires_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        s["id"], s["user_id"], s["token_hash"], s["csrf_token"], s.get("kind", "web"),
                        s.get("user_agent", ""), s["created_at"], s["last_seen_at"], s["expires_at"],
                    ),
                )
            store._conn.commit()
    return result


if __name__ == "__main__":  # pragma: no cover - 手动初始化数据库
    import sys

    st = Store()
    if "--reset" in sys.argv:
        result = reset_demo(st)
    else:
        result = ensure_seed(st) or {"ok": True, "skipped": True}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    st.close()
