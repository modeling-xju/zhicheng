# -*- coding: utf-8 -*-
"""A06–A09 提示词 Builder（阶段 2：构建与交付——前端、后端、版本、日志）。

只负责组装各 Agent 的 spec 并交给 common.compose 渲染；公共骨架、脱敏报告、EVM、
变更与反馈数据均来自冻结模块，本文件不修改任何契约。assure.py / retro.py 复用本模块
的纯函数（项目事实、资源映射、栈提示与代码骨架），保证 8 个 Builder 口径一致。
"""

from __future__ import annotations

import re
from typing import Any

from .common import BuildContext, compose

# ---------------------------------------------------------------------------
# 共享事实提取
# ---------------------------------------------------------------------------


def clean_text(value: Any) -> str:
    """把 None / 空串 / 字面量 None 安全转成文本；不把 None/undefined 带入正文。"""
    if value is None:
        return ""
    text = str(value).strip()
    if text.lower() in {"none", "undefined", "null"}:
        return ""
    return text


def split_items(value: Any, limit: int = 0) -> list[str]:
    """按中英文顿号、逗号、分号、换行拆分清单；保留括号内的斜杠（如“买家/卖家”）。"""
    text = clean_text(value)
    if not text:
        return []
    parts = [part.strip() for part in re.split(r"[、，,;；\n]+", text) if part.strip()]
    return parts[:limit] if limit else parts


def project_name(ctx: BuildContext) -> str:
    return clean_text(ctx.project.get("name")) or "本项目"


def project_users(ctx: BuildContext) -> list[str]:
    return split_items(ctx.project.get("target_users"))


def project_scope(ctx: BuildContext) -> list[str]:
    return split_items(ctx.project.get("scope"))


def project_entities(ctx: BuildContext) -> list[str]:
    return split_items(ctx.project.get("entities"))


def phrase(items: list[str], fallback: str) -> str:
    return "、".join(items) if items else fallback


def team_text(ctx: BuildContext) -> tuple[str, str, str, str]:
    project = ctx.project
    team = clean_text(project.get("team_size")) or "—"
    planned = clean_text(project.get("planned_weeks")) or "—"
    elapsed = clean_text(project.get("elapsed_weeks")) or "—"
    pct = clean_text(project.get("percent_complete")) or "—"
    return team, planned, elapsed, pct


def project_extra(ctx: BuildContext) -> str:
    return clean_text(ctx.project.get("extra_requirements"))


def extra_note(ctx: BuildContext) -> str:
    """把“落实额外要求”压缩成一句，避免重复抄写第 2 节的长文本。"""
    return "并落实第 2 节「额外要求」的验收点。" if project_extra(ctx) else ""


def stack_name(ctx: BuildContext, key: str) -> str:
    """短标签（如“Vue 3”“Spring Boot 3”），用于正文；完整栈细节以第 2 节为准。"""
    return clean_text((ctx.labels or {}).get(key)) or "—"


def stack_full(ctx: BuildContext, key: str) -> str:
    return clean_text((ctx.stacks or {}).get(key)) or stack_name(ctx, key)


def stack_key(ctx: BuildContext, key: str) -> str:
    return clean_text(ctx.project.get(key)) or ""


# ---------------------------------------------------------------------------
# 资源映射：把“核心业务实体”转成 REST 资源与示例
# ---------------------------------------------------------------------------

_RES_ALIASES: list[tuple[str, str]] = [
    ("用户", "users"),
    ("商品", "products"),
    ("订单", "orders"),
    ("评价", "reviews"),
    ("消息", "messages"),
    ("设备", "devices"),
    ("预约", "reservations"),
    ("报修", "repairs"),
    ("分类", "categories"),
    ("库存", "inventory"),
    ("通知", "notifications"),
    ("支付", "payments"),
    ("审批", "approvals"),
    ("课程", "courses"),
    ("任务", "tasks"),
    ("文件", "files"),
    ("评论", "comments"),
    ("地址", "addresses"),
]

_SEC_ACTION = {
    "orders": "下单/取消/确认收货",
    "reservations": "预约/审批/归还",
    "repairs": "报修/派单/完成",
}

_SEC_ERROR = {
    "orders": "ORDER_STOCK_409",
    "reservations": "RESERVATION_SLOT_409",
    "repairs": "REPAIR_STATE_409",
}

_PRIMARY_SLUGS = {"products", "devices", "courses", "tasks", "records"}
_SECONDARY_SLUGS = {"orders", "reservations", "repairs", "approvals", "payments"}
_THIRD_SLUGS = {"reviews", "messages", "comments", "notifications"}


def _slug_for(name: str) -> str:
    base = clean_text(name)
    if not base:
        return "records"
    for cn, slug in _RES_ALIASES:
        if cn in base:
            return slug
    ascii_part = re.sub(r"[^A-Za-z0-9]+", "_", base).strip("_").lower()
    return ascii_part or "records"


def _singular(slug: str) -> str:
    if slug.endswith("ies") and len(slug) > 3:
        return slug[:-3] + "y"
    if slug.endswith("s") and not slug.endswith("ss"):
        return slug[:-1]
    return slug or "item"


def _pascal(text: str) -> str:
    parts = [p for p in re.split(r"[^A-Za-z0-9]+", text) if p]
    return "".join(p[:1].upper() + p[1:] for p in parts) or "Item"


def service_names(ctx: BuildContext) -> tuple[str, str]:
    """派生服务名：主项目 campus-market-api / campus-market-web，第二项目 lab-booking-*。"""
    pid = clean_text(ctx.project.get("id")) or "project"
    slug = re.sub(r"[^a-z0-9]+", "-", pid.lower()).strip("-") or "project"
    return f"{slug}-api", f"{slug}-web"


def resource_list(ctx: BuildContext) -> list[tuple[str, str]]:
    """项目实体 → (中文名, REST 资源名)；实体缺失时回退到范围项或通用记录。"""
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for item in project_entities(ctx):
        slug = _slug_for(item)
        if slug not in seen:
            seen.add(slug)
            out.append((item, slug))
    if out:
        return out
    for item in project_scope(ctx):
        slug = _slug_for(item)
        if slug != "records" and slug not in seen:
            seen.add(slug)
            out.append((item, slug))
    return out or [("业务记录", "records")]


def key_resources(ctx: BuildContext) -> tuple[tuple[str, str], tuple[str, str], tuple[str, str]]:
    """挑出主资源（商品/设备）、流程资源（订单/预约/报修）与协作资源（评价/消息/报修）。"""
    res = resource_list(ctx)

    def pick(cands: set[str], fallback_index: int) -> tuple[str, str]:
        for item in res:
            if item[1] in cands:
                return item
        return res[min(fallback_index, len(res) - 1)]

    primary = pick(_PRIMARY_SLUGS, 0)
    secondary = pick(_SECONDARY_SLUGS, 1)
    if secondary[1] == primary[1] and len(res) > 1:
        for item in res:
            if item[1] != primary[1]:
                secondary = item
                break
    third = pick(_THIRD_SLUGS, 2)
    if third[1] in {primary[1], secondary[1]} and len(res) > 2:
        for item in res:
            if item[1] not in {primary[1], secondary[1]}:
                third = item
                break
    return primary, secondary, third


def res_info(ctx: BuildContext) -> dict[str, str]:
    """一次性汇总资源名、单数、路径、服务名与示例业务前缀。"""
    primary, secondary, third = key_resources(ctx)
    p_cn, p_slug = primary
    s_cn, s_slug = secondary
    t_cn, t_slug = third
    p_single = _singular(p_slug)
    s_single = _singular(s_slug)
    t_single = _singular(t_slug)
    api_svc, web_svc = service_names(ctx)
    sec_error = _SEC_ERROR.get(s_slug) or f"{s_single.upper()}_STATE_409"
    return {
        "p_cn": p_cn,
        "p_slug": p_slug,
        "p_single": p_single,
        "p_pascal": _pascal(p_single),
        "s_cn": s_cn,
        "s_slug": s_slug,
        "s_single": s_single,
        "s_pascal": _pascal(s_single),
        "t_cn": t_cn,
        "t_slug": t_slug,
        "t_single": t_single,
        "pair": f"`{p_cn}`与`{s_cn}`" if p_slug != s_slug else f"`{p_cn}`",
        "sec_action": _SEC_ACTION.get(s_slug, "创建/提交/状态流转"),
        "sec_error": sec_error,
        "biz": s_single.upper(),
        "list_path": f"/api/v1/{p_slug}",
        "create_path": f"/api/v1/{s_slug}",
        "api_service": api_svc,
        "web_service": web_svc,
    }


def evm_brief(ctx: BuildContext) -> str:
    """一行 EVM 摘要（A10/A11 等做风险与一致性联动时引用；数字取自 ctx.evm）。"""
    evm = ctx.evm or {}
    if not evm.get("valid"):
        return "EVM 数据待完善（不得编造 BAC/SPI/CPI 等数字）"
    return (
        f"SPI {evm['spi']:.3f}、CPI {evm['cpi']:.3f}、EAC ¥{evm['eac']:,.2f}、"
        f"VAC ¥{evm['vac']:,.2f}（{evm['status_label']}）"
    )


# ---------------------------------------------------------------------------
# 技术栈提示（全部按项目声明动态取值，避免示例串栈）
# ---------------------------------------------------------------------------


def fe_hints(ctx: BuildContext) -> dict[str, str]:
    key = stack_key(ctx, "frontend_stack")
    return {
        "vue3": {
            "guard": "`router.beforeEach`",
            "error": "`app.config.errorHandler` + `onErrorCaptured`",
            "env": "`import.meta.env.VITE_API_BASE`",
            "test": "Vitest + Vue Test Utils",
            "hint": "Vue Router 4 + Pinia + Vitest/Vue Test Utils + Vite 环境变量",
        },
        "react": {
            "guard": "`RequireAuth` 包装 + 路由 loader",
            "error": "`ErrorBoundary` + `window.onerror`",
            "env": "`import.meta.env.VITE_API_BASE`",
            "test": "Vitest + React Testing Library",
            "hint": "React Router + Zustand/Redux + Vitest/RTL + 环境变量",
        },
        "uni": {
            "guard": "`uni.addInterceptor` + 页面 `onLoad` 校验",
            "error": "`uni.onError` + 页面级错误态",
            "env": "`import.meta.env.VITE_API_BASE`",
            "test": "组件测试 + 小程序/H5 双端冒烟",
            "hint": "`pages.json` + Pinia + `uni.addInterceptor` + 双端兼容",
        },
        "vanilla": {
            "guard": "hash 路由钩子 + `popstate`",
            "error": "`window.addEventListener('error')` + `unhandledrejection`",
            "env": "构建时注入的 `API_BASE` 常量",
            "test": "Vitest + Playwright 冒烟",
            "hint": "hash 路由 + 模块级状态 + Fetch 封装 + Vitest/Playwright",
        },
    }.get(key, {
        "guard": "路由守卫",
        "error": "全局错误边界",
        "env": "`API_BASE` 环境配置",
        "test": "Vitest + 组件测试",
        "hint": "路由 + 状态 + 组件测试",
    })


def be_hints(ctx: BuildContext) -> dict[str, str]:
    key = stack_key(ctx, "backend_stack")
    return {
        "fastapi": {
            "hint": "APIRouter + Depends + 全局 `exception_handler` + ASGI 中间件 traceId",
            "run": "uvicorn app.main:app --reload",
            "test": "pytest + TestClient + 测试库",
            "cfg": "pydantic-settings + `.env`（不入库，密钥走环境变量）",
            "lock": "`SELECT … FOR UPDATE` 或唯一索引幂等",
            "err": "`AppError` + `@app.exception_handler`",
            "trace": "ASGI 中间件生成/透传 `X-Trace-Id`，写入日志上下文与响应体",
        },
        "spring": {
            "hint": "`@RestController` + `@Service` + Mapper/Repository + `@RestControllerAdvice`",
            "run": "mvn spring-boot:run",
            "test": "JUnit 5 + MockMvc + 测试库",
            "cfg": "`application.yml` + 环境变量（密钥不入库）",
            "lock": "`SELECT … FOR UPDATE` / `@Version` 乐观锁 + 唯一索引幂等",
            "err": "`BizException` + `@RestControllerAdvice`",
            "trace": "`OncePerRequestFilter` 生成/透传 `X-Trace-Id` 并写入 MDC",
        },
        "express": {
            "hint": "Router + Service + Repository + 统一错误中间件 + `AsyncLocalStorage` traceId",
            "run": "npm run dev",
            "test": "Vitest/Jest + Supertest + 测试库",
            "cfg": "`dotenv` + `process.env`（`.env` 不入库）",
            "lock": "`prisma.$transaction` + 唯一索引幂等",
            "err": "`AppError` + 四参数错误中间件",
            "trace": "请求中间件生成/透传 `X-Trace-Id`，存入 `AsyncLocalStorage`",
        },
        "flask": {
            "hint": "Blueprint + Service + Repository + `@app.errorhandler` + `before_request` traceId",
            "run": "flask --app app run",
            "test": "pytest + Flask `test_client` + 测试库",
            "cfg": "Flask `config.py` + 环境变量（密钥不入库）",
            "lock": "`SELECT … FOR UPDATE` + 唯一索引幂等",
            "err": "`AppError` + `@app.errorhandler`",
            "trace": "`before_request` 生成/透传 `X-Trace-Id` 并存入 `g`",
        },
    }.get(key, {
        "hint": "路由 + 服务 + 仓储 + 全局异常 + traceId 中间件",
        "run": "按项目 README 启动命令",
        "test": "pytest/JUnit + 测试库",
        "cfg": "环境变量 + 不入库的 `.env`",
        "lock": "行锁或唯一索引幂等",
        "err": "统一异常处理",
        "trace": "中间件生成/透传 `X-Trace-Id`",
    })


def db_hints(ctx: BuildContext) -> dict[str, str]:
    key = stack_key(ctx, "database")
    return {
        "postgres": {
            "slow": "`log_min_duration_statement=200ms` + `pg_stat_statements`",
            "explain": "`EXPLAIN (ANALYZE, BUFFERS)`",
            "backup": "`pg_dump` 逻辑备份 + WAL 归档",
        },
        "mysql": {
            "slow": "`slow_query_log=ON` + `long_query_time=0.2`",
            "explain": "`EXPLAIN` / `EXPLAIN ANALYZE`",
            "backup": "`mysqldump` 全量 + binlog 增量",
        },
        "sqlite": {
            "slow": "应用层计时 >200ms 记录慢查询（`EXPLAIN QUERY PLAN` 复核）",
            "explain": "`EXPLAIN QUERY PLAN`",
            "backup": "停机/低峰复制 `.db` 文件并校验 `PRAGMA integrity_check`",
        },
    }.get(key, {
        "slow": "应用层计时 + 数据库慢查询日志（阈值 200ms）",
        "explain": "执行计划分析",
        "backup": "全量备份 + 增量/日志备份",
    })


# ---------------------------------------------------------------------------
# A06 前端开发 Agent
# ---------------------------------------------------------------------------


def _fe_skeleton(ctx: BuildContext, r: dict[str, str]) -> str:
    key = stack_key(ctx, "frontend_stack") or "vue3"
    p, P = r["p_slug"], r["p_pascal"]
    if key == "react":
        return (
            "src/\n"
            "├─ api/http.ts        # fetch 封装：token、错误码映射、traceId、超时\n"
            f"├─ api/{p}.ts         # API-F-01/02 类型与调用\n"
            "├─ router/index.tsx   # createBrowserRouter + RequireAuth\n"
            "├─ stores/session.ts  # Zustand/Redux 会话与角色\n"
            f"├─ pages/{P}List.tsx  # 加载/空/错误/无权限四态\n"
            "└─ App.tsx            # ErrorBoundary + window.onerror 上报"
        )
    if key == "uni":
        return (
            "src/\n"
            "├─ api/request.ts     # uni.request 封装：token、错误码、traceId\n"
            f"├─ api/{p}.ts         # API-F-01/02 类型与调用\n"
            "├─ pages.json         # 页面路由与 tabBar\n"
            "├─ stores/session.ts  # Pinia 会话与角色\n"
            f"├─ pages/{p}/list.vue # 加载/空/错误/无权限四态\n"
            "└─ main.ts            # uni.onError + 登录拦截"
        )
    if key == "vanilla":
        return (
            "src/\n"
            "├─ api/http.js        # fetch 封装：token、错误码、traceId\n"
            f"├─ api/{p}.js         # API-F-01/02 调用与类型注释\n"
            "├─ router.js          # hash 路由 + popstate + 权限校验\n"
            "├─ store.js           # 模块级会话与页面状态\n"
            f"├─ pages/{p}.js       # 加载/空/错误/无权限四态\n"
            "└─ main.js            # window error/unhandledrejection 上报"
        )
    return (
        "src/\n"
        "├─ api/http.ts        # fetch 封装：token、错误码映射、traceId、超时\n"
        f"├─ api/{p}.ts         # API-F-01/02 类型与调用\n"
        "├─ router/index.ts    # 路由表 + beforeEach 登录/RBAC 守卫\n"
        "├─ stores/session.ts  # Pinia 会话与角色\n"
        f"├─ pages/{P}List.vue  # 加载/空/错误/无权限四态\n"
        "└─ main.ts            # app.config.errorHandler + 全局错误上报"
    )


def _api_req_rows(ctx: BuildContext, r: dict[str, str]) -> list[tuple[str, ...]]:
    """A06 示例：API-REQ 节选（4 行，全部待 A07 定稿）。"""
    p, s = r["p_slug"], r["s_slug"]
    if p == "products":
        return [
            ("API-F-01", "商品列表页", "GET /api/v1/products", "page,size,keyword,category",
             "items[{id,title,price,cover,status}],total", "401,403,500", "page/size（默认 1/12）"),
            ("API-F-02", "商品详情/下单", "GET /api/v1/products/{id}；POST /api/v1/orders",
             "{product_id,quantity,pickup_type} + Idempotency-Key",
             "{order_id,status,amount}", "404,409,422", "下单幂等键 10min"),
            ("API-F-03", "我的订单", "GET /api/v1/orders?mine=1&status=",
             "status,page,size", "items[{order_id,product_title,status,created_at}],total", "401,403", "page/size"),
            ("API-F-04", "评价提交", "POST /api/v1/reviews",
             "{order_id,rating,content}", "{review_id,status}", "409,422", "每单一次（唯一约束）"),
        ]
    if p == "devices":
        return [
            ("API-F-01", "设备列表页", "GET /api/v1/devices", "page,size,keyword,status",
             "items[{id,name,code,status,location}],total", "401,500", "page/size（默认 1/12）"),
            ("API-F-02", "设备详情/预约提交", "GET /api/v1/devices/{id}；POST /api/v1/reservations",
             "{device_id,start_at,end_at,purpose} + Idempotency-Key",
             "{reservation_id,status}", "404,409,422", "幂等键 10min；时段冲突 409"),
            ("API-F-03", "我的预约", "GET /api/v1/reservations?mine=1&status=",
             "status,page,size", "items[{reservation_id,device_name,status,start_at}],total", "401,403", "page/size"),
            ("API-F-04", "归还登记", "POST /api/v1/reservations/{id}/return",
             "{return_note,device_status}", "{reservation_id,status}", "409,422", "仅已通过且未归还可操作"),
        ]
    return [
        ("API-F-01", f"{r['p_cn']}列表页", f"GET /api/v1/{p}", "page,size,keyword",
         "items[{id,name,status}],total", "401,500", "page/size（默认 1/12）"),
        ("API-F-02", f"{r['p_cn']}详情/{r['sec_action']}", f"GET /api/v1/{p}/{{id}}；POST /api/v1/{s}",
         f"{{id}} 或创建字段 + Idempotency-Key", f"{{id,status,created_at}}", "404,409,422", "幂等键 10min"),
        ("API-F-03", f"我的{r['s_cn']}", f"GET /api/v1/{s}?mine=1&status=", "status,page,size",
         "items[{id,status,created_at}],total", "401,403", "page/size"),
        ("API-F-04", "状态变更", f"PATCH /api/v1/{s}/{{id}}", "{status,remark}",
         "{id,status}", "403,409,422", "按状态机校验"),
    ]


def _form_rows(ctx: BuildContext, r: dict[str, str]) -> list[tuple[str, ...]]:
    """A06/A07 示例：表单校验对齐 ER 节选（4 行）。"""
    p, s = r["p_slug"], r["s_slug"]
    if p == "products":
        return [
            ("商品发布/标题", "products.title varchar(60) NOT NULL", "必填 2–60 字，去首尾空格", "标题需 2–60 字"),
            ("商品发布/价格", "products.price decimal(10,2) ≥ 0", "必填，最多 2 位小数，≥ 0", "请输入不小于 0 的金额"),
            ("商品发布/分类", "products.category_id FK categories(id)", "必选，选项来自分类接口", "请选择有效分类"),
            ("下单/数量", "orders.quantity int ≥ 1", "必填整数，1–当前库存", "数量需为 1 到当前库存之间"),
        ]
    if p == "devices":
        return [
            ("设备登记/名称", "devices.name varchar(60) NOT NULL", "必填 2–60 字，去首尾空格", "设备名称需 2–60 字"),
            ("设备登记/编号", "devices.code varchar(32) UNIQUE", "必填 4–32 位字母数字", "编号格式不符或已存在"),
            ("设备登记/状态", "devices.status enum 可预约/已借出/维修中", "仅允许合法状态迁移", "当前状态不可执行该操作"),
            ("预约/时段", "reservations.start_at < end_at", "必填，结束晚于开始且不跨天", "预约时段不合法或冲突"),
        ]
    return [
        (f"{r['p_cn']}表单/名称", f"{p}.name varchar(60) NOT NULL", "必填 2–60 字，去首尾空格", "名称需 2–60 字"),
        (f"{r['p_cn']}表单/状态", f"{p}.status enum(默认/进行中/已完成)", "仅允许状态机合法迁移", "当前状态不可执行该操作"),
        (f"{r['s_cn']}表单/归属", f"{p}.owner_id FK users(id)", "归属取当前登录用户，不信任前端", "无权操作该记录"),
        (f"{r['s_cn']}表单/备注", f"{s}.remark varchar(200)", "选填，≤ 200 字", "备注不超过 200 字"),
    ]


def _fe_example(ctx: BuildContext, r: dict[str, str]) -> str:
    rows = _api_req_rows(ctx, r)
    forms = _form_rows(ctx, r)
    api_table = "\n".join(f"| {a} | {b} | {c} | {d} | {e} | {f} | {g} |" for a, b, c, d, e, f, g in rows)
    form_table = "\n".join(f"| {a} | {b} | {c} | {d} |" for a, b, c, d in forms)
    fe = stack_name(ctx, "frontend_stack")
    return f"""**示例（以「{project_name(ctx)}」为例；接口均为待 A07 定稿的示意，ID 请按 A02/A05 实际编号替换）**

`API-REQ` 节选（每行交付时均须标 `[待后端确认]`）：
| 需求ID | 页面/组件 | 方法 路径 | 请求参数 | 响应字段 | 错误码 | 分页/幂等 |
| --- | --- | --- | --- | --- | --- | --- |
{api_table}

表单校验（对齐 A05 ER）节选：
| 表单/字段 | ER 类型/约束 | 前端规则 | 错误提示 |
| --- | --- | --- | --- |
{form_table}

`{fe}` 概念骨架节选（文件名为示意，按 `{fe_hints(ctx)['hint']}` 落地）：
```
{_fe_skeleton(ctx, r)}
```"""


def build_frontend(ctx: BuildContext) -> str:
    name = project_name(ctx)
    users = phrase(project_users(ctx), "目标用户（未填写，按背景推导并标 `[假设]`）")
    scope = phrase(project_scope(ctx), "核心范围（未填写，按背景推导并标 `[假设]`）")
    r = res_info(ctx)
    fe = stack_name(ctx, "frontend_stack")
    fe_full = stack_full(ctx, "frontend_stack")
    feh = fe_hints(ctx)
    fe_key = stack_key(ctx, "frontend_stack") or "vue3"
    extra = extra_note(ctx)
    role = (
        f"你是一名前端技术负责人，熟悉 {fe} 生态、组件化与分层、WCAG 2.1 AA 与 TDD；"
        f"负责把需求与 ER 设计落成「{name}」的页面、路由、组件、状态与前端 API 需求清单，并给出可运行骨架。"
        "接口需求只提要求并标 `[待后端确认]`，由 A07 定稿；你不越界写后端、日志与安全实现。"
    )

    tasks = f"""1. **`PAGE` 页面地图与信息架构**：按「{scope}」逐模块列 `PG-xx` 页面（页面名、路由路径、入口、可见角色、核心内容、主流程跳转、加载/空/错误/无权限态），覆盖 {users} 的入口与权限差异，并给主流程用户旅程（浏览 → {r['sec_action']}）。
2. **`ROUTE` 路由与权限守卫**：给路由表（`path/name/组件/布局/meta.roles/登录要求/懒加载`）、登录态与 RBAC 守卫（{feh['guard']}）、未登录跳转与 401 处理、403/404 兜底页；token 存放与刷新方案以 A07 定稿为准。
3. **`COMP` 组件树与状态管理**：页面 → 布局 → 业务组件 → 基础组件树（`props/events/slots`）；状态按服务端缓存/页面局部/全局会话划分，给加载、空、错误、提交中态与乐观更新/回滚策略，列关键组件接口表。
4. **`API-REQ` 前端 API 需求清单**：按 {r['pair']} 等资源列 `API-F-xx`（页面/组件、方法、路径 `/api/v1/...`、请求/响应字段、状态枚举、分页/排序/筛选、幂等键、错误码、loading/empty/error 处理）；**每项标 `[待后端确认]`**，注明"最终以 A07 的 `DIFF-API` 与 OpenAPI 为准"，字段对齐 A05 ER。
5. **表单校验对齐 ER**：列关键表单（`{r['p_cn']}`发布/编辑、`{r['s_cn']}`提交等）校验表：字段 | ER 类型/约束 | 前端规则 | 错误提示；覆盖必填、长度、格式、范围、跨字段校验、服务端错误回填与防重复提交。
6. **`TDD-FE` 前端 TDD 与测试**：先测后写，给 8–12 条用例（组件渲染、路由守卫、表单校验、API 封装与错误码、空/错误态、可访问性）；Mock 策略（MSW 或模块 mock）、边界与失败路径、运行命令与通过标准，使用 {feh['test']}。
7. **`LOG-FE` 埋点、可访问性与代码骨架**：事件表（页面曝光、关键点击、提交成功/失败、接口错误、性能）；错误边界与全局错误上报（{feh['error']}，脱敏、不含 token 与明文）；键盘可达、焦点管理、ARIA、对比度；给 `{fe}` 可运行骨架（目录树 + API 封装、路由守卫、错误边界、入口）与启动命令。{extra}"""

    output = """按 8 节输出，标题与 ID 稳定可检索：
1. `PAGE`：页面表（`PG-xx | 页面 | 路由 | 入口 | 可见角色 | 内容要点 | 状态处理`）+ 主流程旅程。
2. `ROUTE`：路由表（`path | name | 组件 | meta.roles | 登录要求`）+ 守卫/401/403/404 说明。
3. `COMP`：组件树（缩进或 Mermaid）+ 状态划分表 + 关键组件 `props/events` 接口表。
4. `API-REQ`：`API-F-xx | 页面/组件 | 方法 路径 | 请求字段 | 响应字段 | 错误码 | 分页/幂等 | 状态`，状态列统一写 `[待后端确认]`。
5. 表单校验：`表单/字段 | ER 类型/约束 | 前端规则 | 错误提示` + 服务端错误回填与防重说明。
6. `TDD-FE`：用例表（`TC-F-xx | 场景 | 步骤 | 期望`）+ Mock 方案 + 运行命令与通过标准。
7. `LOG-FE`：埋点事件表（`EVT-F-xx | 触发 | 字段 | 级别 | 脱敏`）+ 错误边界/可访问性清单。
8. 可运行骨架：目录树 + 关键文件代码 + 启动命令；文末给交接摘要（A07–A12 所需 ID、待确认项）。"""

    concise_tasks = f"""1. `PAGE`+`ROUTE`：按「{scope}」列页面（入口/角色/主流程/空错无权限态）与路由守卫（401/403/404、`meta.roles`）。
2. `COMP`：组件树 + 状态划分（服务端/页面/会话）+ 加载/错误态与回滚。
3. `API-REQ`：按 {r['pair']} 列方法/路径/字段/分页/错误码/幂等，全标 `[待后端确认]`；表单校验对齐 ER。
4. `TDD-FE`+`LOG-FE`+骨架：用例/Mock/命令；埋点/错误边界/可访问性；`{fe}` 可运行骨架。"""

    concise_output = "输出 8 节：上述各节 + 交接摘要；`API-REQ` 每行标 `[待后端确认]`，骨架含目录树、关键文件与启动命令。"

    examples = _fe_example(ctx, r)

    extended = [
        "接口需求闭环：`API-F-xx` 是否逐条说明所属页面、触发时机、失败处理与待确认点；字段是否与 A05 ER 一一对应，不存在前端自造字段。",
        "三态与权限：每个列表页/详情页/表单页是否都有加载、空、错误、无权限态；401/403/404 与角色可见性是否一致，越权入口是否隐藏且服务端仍校验。",
        "校验一致性：前端规则不得弱于 ER 约束；数字/金额用字符串或定点数处理，避免浮点误差；服务端字段错误能定位到具体表单项。",
        "TDD 可执行：用例是否先于实现、可独立运行；Mock 是否覆盖 200/401/403/409/422/500 与网络超时；是否存在只测成功路径。",
        "可访问性与安全：键盘操作、焦点顺序、表单 label、对比度达 AA 基本项；`v-html`/`dangerouslySetInnerHTML` 等 HTML 注入点是否用白名单净化，不在前端存敏感明文。",
        "栈与骨架：代码骨架是否使用声明的 {hint}，命令可启动；不混入其他框架写法；新增依赖有理由与替代方案。".format(hint=feh["hint"]),
    ]

    notes = {
        "SE-HLD": "页面/路由/组件/状态分层与数据流清晰",
        "SE-CODING": "可运行骨架、API 封装与错误处理符合栈",
        "SE-TEST": "先测后写，含 Mock、边界与可访问性",
        "STACK": f"示例与命令对齐 {fe}；新增依赖给理由",
        "TRACE": "`PG`/`API-F` ID 回指 REQ/ER 并交 A07",
        "SEC": "不写密钥；XSS/CSRF、敏感展示与脱敏上报",
    }

    acceptance = [
        f"`PAGE`/`ROUTE`/`COMP` 覆盖「{scope}」全部模块与 {users} 角色差异，页面有入口与 403/404 兜底，含加载/空/错误/无权限态。",
        "`API-REQ` 每行标 `[待后端确认]`，含方法/路径/字段/分页/错误码/幂等并与 A05 ER 对齐，明确交 A07 定稿。",
        "表单校验表逐字段对齐 ER 类型/约束，含错误提示、服务端错误回填与防重复提交。",
        f"`TDD-FE` 用例覆盖守卫/表单/API 错误/空错态/可访问性，含 Mock 与运行命令；骨架符合 {fe} 且可运行。",
        "`LOG-FE` 埋点与错误上报已脱敏；标注 `[SE-HLD][SE-CODING][SE-TEST][STACK][TRACE][SEC]`，交接摘要列 A07–A12 所需 ID。",
    ]

    concise_acceptance = [
        "页面/路由覆盖范围与角色，含 403/404 与空/错/无权限态。",
        "`API-REQ` 全标 `[待后端确认]`；校验表对齐 ER；`TDD-FE` 含用例与运行命令。",
        f"骨架符合 {fe}；`LOG-FE` 脱敏；标注评分点并给交接摘要。",
    ]

    constraints = [
        f"技术栈锁定 {fe_full}：示例代码、依赖与命令必须能在该栈运行；不引入未声明 UI/状态库，新增依赖单列理由与替代方案。",
        "接口字段与 A05 ER 一致；前端只提需求不代定稿，`API-REQ` 全标 `[待后端确认]` 并给出优先级与依据。",
        "真实密钥/Token 不得写入前端代码、构建产物或环境变量示例（仅用 `VITE_API_BASE` 等公开配置）；错误提示不回显堆栈与敏感字段。",
        f"页面须覆盖加载/空/错误/无权限态与 WCAG 2.1 AA 基本项（键盘可达、焦点、对比度、语义化）；{extra}",
    ]

    forbidden = [
        "不得把 `API-REQ` 写成已定稿契约、不得声称后端已实现或测试已通过。",
        "不得在代码/配置中写真实密钥、Token、生产地址或真实用户数据；不得静默吞错或用假数据冒充接口结果。",
        "不得省略空/错误/无权限态与可访问性检查；不得把 `API-REQ` 与 A05 ER 字段写成两套口径。",
    ]

    spec = {
        "role": role,
        "tasks": tasks,
        "output": output,
        "concise_tasks": concise_tasks,
        "concise_output": concise_output,
        "examples": examples,
        "extended": extended,
        "rubric_notes": notes,
        "acceptance": acceptance,
        "concise_acceptance": concise_acceptance,
        "constraints": constraints,
        "forbidden": forbidden,
        "next_note": "`API-F-xx` 编号保持稳定，A07 会逐条在 `DIFF-API` 中回应；交付前核对全部 `[待后端确认]` 项。",
    }
    return compose(ctx, spec)[0]


# ---------------------------------------------------------------------------
# A07 后端开发 Agent
# ---------------------------------------------------------------------------


def _diff_rows(ctx: BuildContext, r: dict[str, str]) -> list[tuple[str, ...]]:
    """A07 示例：DIFF-API 承接 A06 需求（采纳/修改/新增 + 理由）。"""
    p, s = r["p_slug"], r["s_slug"]
    if p == "products":
        return [
            ("API-F-01", "采纳", "GET /api/v1/products?page=&size=&keyword=&category=",
             "补 `category` 筛选与 `sort` 白名单", "列表页需分类筛选与排序，避免全表扫描"),
            ("API-F-02", "修改", "POST /api/v1/orders（`Idempotency-Key` 必填）",
             "库存不足返回 409 `ORDER_STOCK_409` 而非 422", "与并发扣减、幂等重放语义一致"),
            ("API-F-03", "采纳", "GET /api/v1/orders?mine=1&status=",
             "分页上限 `size≤50`，默认按创建时间倒序", "防大结果集与深分页"),
            ("API-F-04", "新增", "GET /api/v1/products/{id}",
             "详情独立接口，返回库存与卖家摘要", "列表字段过重，避免 N+1"),
        ]
    if p == "devices":
        return [
            ("API-F-01", "采纳", "GET /api/v1/devices?page=&size=&keyword=&status=",
             "补 `status` 筛选与 `sort` 白名单", "列表页需按可预约状态筛选"),
            ("API-F-02", "修改", "POST /api/v1/reservations（`Idempotency-Key` 必填）",
             "时段冲突返回 409 `RESERVATION_SLOT_409`；参数错误 422", "与并发预约锁、幂等语义一致"),
            ("API-F-03", "采纳", "GET /api/v1/reservations?mine=1&status=",
             "分页上限 `size≤50`，默认按开始时间倒序", "防大结果集与深分页"),
            ("API-F-04", "新增", "GET /api/v1/devices/{id}",
             "详情含设备状态、可预约时段与当前借用", "列表字段过重，避免 N+1"),
        ]
    return [
        ("API-F-01", "采纳", f"GET /api/v1/{p}?page=&size=&keyword=",
         "补 `keyword` 检索、`sort` 白名单与分页上限", "列表页检索与防深分页"),
        ("API-F-02", "修改", f"POST /api/v1/{s}（`Idempotency-Key` 必填）",
         f"状态冲突返回 409 `{r['sec_error']}` 而非 422", "与幂等、并发控制语义一致"),
        ("API-F-03", "采纳", f"GET /api/v1/{s}?mine=1&status=",
         "分页上限 `size≤50`，默认按创建时间倒序", "防大结果集与深分页"),
        ("API-F-04", "新增", f"GET /api/v1/{p}/{{id}}", "详情独立接口，返回状态与归属摘要", "列表字段过重，避免 N+1"),
    ]


def _be_snippet(ctx: BuildContext, r: dict[str, str]) -> str:
    """A07 示例：按栈给出事务 + 幂等 + 状态校验的服务层片段。"""
    key = stack_key(ctx, "backend_stack") or "fastapi"
    p_single, s_single = r["p_single"], r["s_single"]
    P, S = r["p_pascal"], r["s_pascal"]
    err = r["sec_error"]
    if key == "spring":
        return (
            f"// service/{S}Service.java（节选）：@Transactional + 唯一索引幂等\n"
            "@Transactional\n"
            f"public {S} create{S}(Long userId, {S}Create req, String idemKey) {{\n"
            f"    {P} row = {p_single}Mapper.selectForUpdate(req.get{P}Id()); // SELECT ... FOR UPDATE\n"
            f"    if (!availableFor{S}(row, req)) throw new BizException(\"{err}\", 409);\n"
            f"    return {s_single}Mapper.insert(userId, req, idemKey);\n"
            "}"
        )
    if key == "express":
        return (
            f"// src/services/{r['s_slug']}.service.ts（节选）：事务 + 幂等键唯一索引\n"
            f"export async function create{S}(userId: string, payload: {S}Create, idemKey: string) {{\n"
            "  return prisma.$transaction(async (tx) => {\n"
            f"    const row = await tx.{p_single}.findUniqueOrThrow({{ where: {{ id: payload.{p_single}Id }} }});\n"
            f"    if (!availableFor{S}(row, payload)) throw new AppError(\"{err}\", 409);\n"
            f"    return tx.{s_single}.create({{ data: {{ userId, ...payload, idemKey }} }});\n"
            "  });\n"
            "}"
        )
    return (
        f"# app/services/{r['s_slug']}_service.py（节选）：事务 + 幂等 + 状态校验\n"
        f"def create_{s_single}(db: Session, user: User, payload: {S}Create, idem_key: str) -> {S}:\n"
        "    with db.begin():\n"
        f"        row = repo.lock_{p_single}(db, payload.{p_single}_id)  # SELECT ... FOR UPDATE\n"
        f"        if not repo.available_for_{s_single}(row, payload):  # 库存/时段/状态校验\n"
        f"            raise AppError(\"{err}\", 409, trace_id=current_trace_id())\n"
        f"        return repo.create_{s_single}(db, user.id, payload, idem_key)"
    )


def _be_example(ctx: BuildContext, r: dict[str, str]) -> str:
    diff_rows = _diff_rows(ctx, r)
    diff_table = "\n".join(f"| {a} | {b} | {c} | {d} | {e} |" for a, b, c, d, e in diff_rows)
    biz = r["biz"]
    be = stack_name(ctx, "backend_stack")
    if r["p_slug"] == "products":
        ok_data = '{"order_id":"ORDER-0007","status":"PENDING","amount":"39.90"}'
        conflict_msg = "库存不足"
    elif r["p_slug"] == "devices":
        ok_data = '{"reservation_id":"RESERVATION-0007","status":"PENDING"}'
        conflict_msg = "时段已被占用"
    else:
        ok_data = '{"id":"%s-0007","status":"PENDING"}' % biz
        conflict_msg = "当前状态不可执行该操作"
    return f"""**示例（以「{project_name(ctx)}」为例；`API-F-xx` 以 A06 实际编号为准，错误码可按项目调整但须成表）**

`DIFF-API` 节选（逐条回应 A06 的 `API-REQ`）：
| 需求ID | 结论 | 定稿接口 | 调整点 | 理由 |
| --- | --- | --- | --- | --- |
{diff_table}

统一响应与冲突示例（`POST {r['create_path']}`，`Idempotency-Key` 必填）：
```
201 {{"code":0,"message":"ok","data":{ok_data},"traceId":"4f2c9a1b7d3e"}}
409 {{"code":"{r['sec_error']}","message":"{conflict_msg}","data":null,"traceId":"4f2c9a1b7d3e"}}
```

`{be}` 事务/幂等片段节选：
```
{_be_snippet(ctx, r)}
```"""


def build_backend(ctx: BuildContext) -> str:
    name = project_name(ctx)
    users = phrase(project_users(ctx), "目标用户（未填写，按背景推导并标 `[假设]`）")
    scope = phrase(project_scope(ctx), "核心范围（未填写，按背景推导并标 `[假设]`）")
    r = res_info(ctx)
    be = stack_name(ctx, "backend_stack")
    be_full = stack_full(ctx, "backend_stack")
    db = stack_name(ctx, "database")
    db_full = stack_full(ctx, "database")
    beh = be_hints(ctx)
    dbh = db_hints(ctx)
    extra = extra_note(ctx)
    role = (
        f"你是一名后端架构师 / 服务端技术负责人，熟悉 {be}、{db}、REST/OpenAPI、事务一致性与 RBAC；"
        f"负责把 A06 的 `API-REQ` 定稿为「{name}」的接口契约（输出 `DIFF-API`），并交付分层、事务、鉴权、TDD 与 traceId 日志。"
        "严格对齐 A05 的 ER/DDL；不替前端、运维或安全写实现。"
    )

    tasks = f"""1. **`DIFF-API` 前后端差异清单（先做）**：逐条读取 A06 的 `API-REQ`（`API-F-xx`，均标 `[待后端确认]`），输出「需求ID | 采纳/修改/新增 | 定稿方法与路径 | 字段/错误码/分页/幂等调整 | 理由」；不得漏答未决项，新增接口注明来源页面与优先级，修改项说明与 ER 或安全约束的冲突。
2. **`API` 接口契约**：按 {r['pair']} 等资源给 REST 表（方法、路径 `/api/v1/...`、鉴权/角色、请求字段与校验、响应字段、分页 `page/size/total`、幂等键、错误码）；附 OpenAPI 3.0 片段（至少 2 个路径）；统一响应 `{{code,message,data,traceId}}` 与错误码表（400/401/403/404/409/422/500 + 业务码如 `{r['sec_error']}`）。
3. **`LAYER` 分层与模块目录**：给目录树（router/api、service、repository、models、schemas、core/config、middleware、tests），说明依赖方向（路由 → 服务 → 仓储 → 模型）与每层职责/禁止事项；对齐 {beh['hint']}。
4. **`TX` 事务与一致性**：逐写操作给事务边界（如创建{r['s_cn']}：校验/锁 → 写主记录 → 扣减或占用 → 写状态日志）、隔离级别、行锁或乐观锁、幂等键唯一索引与重复提交返回原结果、失败回滚；与 A05 ER/DDL 对齐。
5. **`AUTH` 鉴权与统一异常**：登录/令牌刷新、RBAC 角色-权限矩阵（覆盖 {users}）、对象级归属校验、密码哈希（bcrypt/argon2）；{beh['err']} + 全局异常处理器 + 入参校验；错误响应不泄漏堆栈、SQL 或内部路径。
6. **`TDD-BE` 后端 TDD 与测试**：先测后写，给 8–12 条用例（单测：校验/状态机；集成：测试库/事务回滚/鉴权/幂等/并发；契约：与 `API-F-xx` 对齐），列 `TC-B-xx | 类型 | 前置 | 步骤 | 期望`；测试数据只用虚构/脱敏值；给运行命令与通过标准（{beh['test']}）。
7. **`LOG-BE` 日志与 traceId**：traceId 生成/透传（请求头 `X-Trace-Id` → 日志 → 响应体 → 下游调用）、JSON 日志字段（traceId、requestId、service、module、errorCode、durationMs）、关键业务事件与脱敏（不记密码/token/手机号明文）；列出交 A09 的埋点与告警字段。
8. **可运行骨架与配置安全**：目录树 + 关键文件（入口、统一异常/中间件、一个路由+服务+仓储示例、配置）；给启动命令（`{beh['run']}`）、`GET /healthz` 自检、配置分层（{beh['cfg']}）与密钥安全（只从环境变量读取，示例用占位值、`.env` 不入库）。{extra}"""

    output = """按 9 节输出，标题与 ID 稳定可检索：
1. `DIFF-API`：`API-F-xx | 结论(采纳/修改/新增) | 定稿接口 | 调整点 | 理由`，逐条覆盖 A06 需求。
2. `API`：契约表（`API-xx | 方法 路径 | 鉴权/角色 | 请求字段 | 响应字段 | 分页 | 幂等 | 错误码`）+ OpenAPI 片段 + 统一响应/错误码表。
3. `LAYER`：目录树 + 依赖规则 + 每层职责与禁止事项。
4. `TX`：事务边界表（`操作 | 事务步骤 | 隔离级别/锁 | 幂等 | 回滚`），含并发场景。
5. `AUTH`：角色-权限矩阵 + 对象级校验 + 异常结构与错误码映射。
6. `TDD-BE`：用例表（`TC-B-xx | 类型 | 前置 | 步骤 | 期望`）+ 测试数据 + 运行命令。
7. `LOG-BE`：traceId 链路图/说明 + 字段表 + 业务事件 + 脱敏规则。
8. 可运行骨架与配置：目录树 + 关键文件代码 + 启动命令 + `.env.example`（仅占位值）+ 健康检查。
9. 交接摘要：给 A08/A09/A10/A11 的接口/事件/ID 与待确认项。"""

    concise_tasks = f"""1. `DIFF-API`：逐条承接 A06 的 `API-F-xx`（含 `[待后端确认]` 项），给采纳/修改/新增与理由，不漏项。
2. `API`：按 {r['pair']} 出 REST 契约（字段/分页/错误码如 `{r['sec_error']}`/鉴权/幂等）+ 统一响应含 traceId + OpenAPI 片段。
3. `LAYER`+`TX`：分层目录、依赖规则、事务边界/锁/幂等/回滚，对齐 A05 ER。
4. `AUTH`+`TDD-BE`：RBAC 矩阵、统一异常；先测后写用例（单测/集成/并发/鉴权）+ 运行命令。
5. `LOG-BE`+骨架：traceId 透传、JSON 字段、脱敏；`{be}` 可运行骨架与 env 配置（密钥只走环境变量）。"""

    concise_output = "输出 9 节：`DIFF-API`/`API`+OpenAPI/`LAYER`/`TX`/`AUTH`/`TDD-BE`/`LOG-BE`/骨架与配置/交接摘要；标评分点与 `[TRACE]`。"

    examples = _be_example(ctx, r)

    extended = [
        "需求承接闭环：A06 的每条 `API-F-xx` 是否都有结论与理由；修改项是否说明冲突（ER/安全/幂等），新增项是否有页面来源与优先级。",
        "契约可校验：路径、方法、字段类型/必填/长度、状态枚举、分页上限、错误码与 OpenAPI 片段一致；统一响应含 traceId，错误码无重复。",
        "事务与并发：创建/状态流转/扣减或占用是否在同一事务；重复提交、库存或时段争用是否有约束/锁；失败是否整体回滚且可重试。",
        "鉴权与越权：RBAC 矩阵覆盖全部写接口；对象级归属校验防横向越权；密码/token 处理不落明文；错误响应不泄漏堆栈与 SQL。",
        "日志与追溯：traceId 从请求头贯穿日志与响应；字段含 service/module/errorCode/durationMs；日志脱敏与 A01/A09 一致。",
        "栈与可运行：代码、命令、迁移与 `{hint}` 一致；密钥仅从环境变量读取；启动命令与 `/healthz` 可在 `{db}` 上跑通；新增依赖有理由。".format(
            hint=beh["hint"], db=db
        ),
    ]

    notes = {
        "SE-HLD": "分层、模块边界与依赖方向清晰",
        "SE-DLD": "ER/DDL 对齐，事务/幂等/异常落到表与接口",
        "SE-CODING": "可运行骨架、统一异常与配置安全符合栈",
        "SE-TEST": "TDD 用例覆盖单测/集成/契约/并发",
        "STACK": f"代码/命令/迁移对齐 {be}+{db}",
        "TRACE": "`DIFF-API` 与接口 ID 回指 `API-F`/REQ/ER",
        "SEC": "RBAC、对象归属校验、密钥与日志脱敏",
    }

    acceptance = [
        "`DIFF-API` 逐条承接 A06 的 `API-F-xx` 并给采纳/修改/新增与理由；修改项说明与 ER 或安全约束的冲突，无漏答。",
        "`API` 契约含方法/路径/字段/分页/错误码/鉴权/幂等，统一响应带 traceId，并给可校验的 OpenAPI 片段与统一错误码表。",
        "`LAYER` 目录与依赖规则、`TX` 事务边界（含并发/幂等/回滚）对齐 A05 ER/DDL；`AUTH` 含角色矩阵、对象级校验与统一异常。",
        "`TDD-BE` 用例覆盖单测/集成/契约/鉴权/幂等/并发，含脱敏测试数据与运行命令；`LOG-BE` 的 traceId 贯穿请求头、日志与响应。",
        f"可运行骨架、启动命令与配置/密钥安全符合 {be} + {db}；标注 `[SE-HLD][SE-DLD][SE-CODING][SE-TEST][STACK][TRACE][SEC]` 并给 A08–A12 交接。",
    ]

    concise_acceptance = [
        "`DIFF-API` 逐条回应 `API-F-xx` 并给理由；`API` 契约含字段/分页/错误码/鉴权/幂等与 traceId。",
        "`LAYER`/`TX` 对齐 ER 且含并发/幂等/回滚；`AUTH` 有 RBAC 与统一异常；`TDD-BE` 含用例与命令。",
        "`LOG-BE` 透传 traceId 并脱敏；骨架符合栈，密钥只走环境变量；标评分点并给交接摘要。",
    ]

    constraints = [
        f"技术栈锁定 {be_full} + {db_full}：代码、命令与迁移必须可运行；不静默替换框架/ORM/库，新增依赖单列理由与替代方案。",
        "接口字段、表名、枚举与 A05 ER/DDL 一致；对 A06 需求的任何修改必须写入 `DIFF-API` 并给理由，不得静默丢弃或改名。",
        "密钥/连接串只从环境变量读取，示例用占位值；密码哈希存储，日志与错误响应不得出现令牌、密码、明文手机号/邮箱。",
        f"所有写操作给事务边界、幂等与回滚；并发场景（重复提交、库存或时段争用）必须有唯一约束或行锁；覆盖 {r['pair']} 主流程。",
    ]

    forbidden = [
        "不得绕过 `DIFF-API` 直接改契约或漏答 A06 需求；不得声称接口已联调通过或测试已全部通过。",
        "不得在代码/配置中写真实密钥、生产连接串或真实数据；不得把密码/token/明文手机号写进日志、响应或测试夹具。",
        "不得省略事务、幂等或权限校验；不得吞异常返回 200 掩盖失败，不得用 `select *` 或无分页列表替代契约。",
    ]

    spec = {
        "role": role,
        "tasks": tasks,
        "output": output,
        "concise_tasks": concise_tasks,
        "concise_output": concise_output,
        "examples": examples,
        "extended": extended,
        "rubric_notes": notes,
        "acceptance": acceptance,
        "concise_acceptance": concise_acceptance,
        "constraints": constraints,
        "forbidden": forbidden,
        "next_note": "`API-F-xx` → `API-xx` 的编号映射请写入交接摘要，A08/A09/A10 会据此划分发布单元、埋点与门禁。",
    }
    return compose(ctx, spec)[0]


# ---------------------------------------------------------------------------
# A08 版本与发布 Agent
# ---------------------------------------------------------------------------


def _version_example(ctx: BuildContext, r: dict[str, str]) -> str:
    name = project_name(ctx)
    team, planned, elapsed, pct = team_text(ctx)
    s_cn, s_single = r["s_cn"], r["s_single"]
    biz = r["biz"]
    return f"""**示例（以「{name}」为例，{team} 人团队、当前第 {elapsed}/{planned} 周；分支名与版本号仅示意，按团队约定调整）**

分支模型取舍：选**简化 Git Flow**（`main` + `develop` + 短命 `feature/*`、`release/*`、`hotfix/*`）；不选纯 trunk-based 的理由：{team} 人并行、课程节点需冻结演示版、评审需稳定 `main`；若团队 ≤2 人且每日合并，可退化为 trunk-based + feature flag。

分支与保护规则节选：
| 分支 | 用途 | 命名 | 保护规则 |
| --- | --- | --- | --- |
| `main` | 可演示/可发布 | — | 禁直推与 force push；PR ≥1 评审 + CI 通过；仅 `release/*`/`hotfix/*` 合入；tag 只在此打 |
| `develop` | 集成分支 | — | 禁直推；PR ≥1 评审 + CI；每周至少 1 次集成验证 |
| `feature/*` | 功能开发 | `feature/{s_single}-create` | 从 `develop` 切出；合回后删除；单分支存活 ≤3 天 |
| `release/*` | 发布冻结 | `release/v0.8.0` | 仅 bugfix；验收后合入 `main` 并回合并 `develop` |
| `hotfix/*` | 线上热修 | `hotfix/{s_single}-state` | 从 `main` 切出；合回 `main` + `develop` 并打 patch tag |

提交与 PR 节选：
- `feat({s_single}): 实现{s_cn}主流程与幂等（REQ-{biz}-03, API-F-02）`
- `fix({s_single}): 并发冲突返回 409 {r['sec_error']}（CHG-0002）`
- PR 标题：`feat({s_single}): {s_cn}主流程（REQ-{biz}-03 / API-F-02）`；描述含变更说明、测试证据、迁移/回滚、影响 A08/A09/A11。

CHANGELOG 节选（Keep a Changelog + SemVer）：
```
## [v0.8.0] - W8（课程演示版）
### Added
- {s_cn}主流程与幂等提交（REQ-{biz}-03，API-F-02）— PR #12
### Fixed
- 重复提交生成两条记录（CHG-0002）— PR #15
### Security
- {s_cn}接口归属校验与越权测试（A10 SEC-CTRL-04）
```

回滚 / 热修 Runbook 节选（表）：
| 场景 | 触发条件 | 回滚步骤 | 验证 | 决策人 |
| --- | --- | --- | --- | --- |
| {s_cn}接口 5xx 激增 | 5 分钟错误率 >5% 或 P1 告警 | 1) 停写/降级只读 2) 回滚镜像或 `git revert` 到 v0.8.0 3) 对账并补偿数据 4) 通知 | `/healthz` 正常；主流程冒烟通过；日志无 5xx | 发布经理 |
| 迁移导致字段错乱 | 数据校验失败或接口大面积 422 | 1) 停止发布 2) 执行 down 迁移或恢复备份 3) 校验行数与摘要 4) 重跑回归 | 迁移版本一致；抽样数据正确 | 后端负责人 |"""


def build_version(ctx: BuildContext) -> str:
    name = project_name(ctx)
    team, planned, elapsed, pct = team_text(ctx)
    r = res_info(ctx)
    s_cn, s_single = r["s_cn"], r["s_single"]
    db = stack_name(ctx, "database")
    dep = stack_name(ctx, "deployment")
    extra = extra_note(ctx)
    has_period = planned != "—" or elapsed != "—"

    role = (
        f"你是一名 DevOps / 发布经理，熟悉小团队 Git 分支模型、SemVer 2.0、Conventional Commits 与配置/变更管理；"
        f"负责为「{name}」制定分支保护、提交评审、发布、CHANGELOG、回滚/热修与迁移/日志同步规范，并留存课程证据。"
        "对齐 A05 迁移脚本、A09 日志埋点与 A12 变更单；不替业务、前端或安全写实现。"
    )

    tasks = f"""1. **`BRANCH` 分支模型与保护规则**：对比简化 Git Flow 与 trunk-based，说明对 {team} 人团队、课程周期与答辩演示的取舍并给出本项目选择；给分支清单（`main`/`develop`/`feature/*`/`release/*`/`hotfix/*`）、命名规则（含 `{s_single}` 等 scope 示例）、保护规则（禁直推、禁 force push、PR ≥1 评审、CI 必过、合并后删分支、tag 只从 `main` 打）与合并策略。
2. **`COMMIT` 与评审规范**：Conventional Commits（feat/fix/docs/test/refactor/chore/ci + scope 取模块或实体）、原子提交与拆分粒度；PR 模板（关联 REQ/API-F/CHG、变更说明、测试证据、迁移与回滚、影响 A08/A09/A11 清单）；Review 清单（正确性、安全、测试、文档、迁移）；给可直接套用的提交与 PR 示例。
3. **`REL` 版本号与发布流程**：SemVer 2.0 规则（0.x 课程期、1.0 验收版；feat→minor、fix→patch、破坏性→major 或 0.x 内显式说明）；版本路线（至少 v0.8.0 演示版、v1.0.0 验收版，按当前第 {elapsed} 周/完成度 {pct}% 校准）；发布检查单（测试通过、迁移已验证、CHANGELOG、构建产物/镜像、env、备份、回滚点、通知）与发布责任人；环境与制品（tag/镜像/构建包）。
4. **`CHANGELOG` 模板**：Keep a Changelog 结构（Added/Changed/Fixed/Security/Deprecated/Removed），每条带 REQ/API/CHG/PR 追溯 ID；给 Unreleased 维护规则与 v0.8.0 示例条目；说明如何从提交生成。
5. **`ROLLBACK` 回滚与热修 Runbook**：触发条件（P0 故障、数据错乱、安全事件、答辩前回归失败）、回滚四层（代码：`git revert`/tag/镜像回退；配置：env 回滚；数据：迁移 down 或备份恢复 + 对账；缓存/会话）、验证（健康检查、主流程冒烟、日志无错误）、RTO 目标与决策人、通知模板；热修流程（hotfix 分支 → main+develop → patch tag → CHANGELOG → 通知）。
6. **`SYNC` 数据库迁移与日志/文档同步清单**：按版本列迁移脚本（`MIG-xx`：up/down、数据回填、备份点、锁表评估）、日志/埋点（新事件、字段变更、A09 更新）、接口文档、测试与课程文档同步物；与 A05 迁移脚本、A09 日志规范、A12 变更单联动，给“变更 → 版本 → 迁移 → 日志 → 文档”对照表。
7. **课程证据与交接**：提交/PR/tag/CI 留存清单（截图、链接、`git log` 摘要、评审记录）、{team} 人分工与评审轮次、答辩演示版本与证据索引表（`EVD-xx | 评分点 | 证据位置 | 负责人 | 状态`）；标注 `[SE-MAINT][PM-CHANGE][PM-INTEGRATION][CHANGE][TRACE]`。{extra}"""

    output = """按 7 节输出，标题与 ID 稳定可检索：
1. `BRANCH`：取舍说明 + 分支表（`分支 | 用途 | 命名 | 保护规则 | 合并策略`）+ 保护规则清单。
2. `COMMIT`：提交规范（类型/scope/示例）+ PR 模板 + Review 清单。
3. `REL`：SemVer 规则 + 版本路线表（`版本 | 目标/范围 | 时间点 | 发布检查单`）+ 发布步骤与责任人。
4. `CHANGELOG`：`Unreleased` 与至少一个版本片段（Added/Changed/Fixed/Security，带 ID）。
5. `ROLLBACK`：回滚 Runbook 表（`场景 | 触发 | 步骤 | 验证 | 决策人`）+ 热修流程 + 通知模板。
6. `SYNC`：同步对照表（`版本/变更 | 迁移 MIG | 日志/埋点 | 接口/文档 | 回滚点 | 负责人`）。
7. 课程证据：证据索引表（`EVD-xx | 评分点 | 证据位置 | 负责人 | 状态`）+ 分工与评审轮次 + 交接摘要。"""

    concise_tasks = f"""1. `BRANCH`：简化 Git Flow vs trunk-based 取舍（{team} 人团队）+ 分支/保护规则/命名。
2. `COMMIT`+`REL`：Conventional Commits、PR 模板与 Review 清单；SemVer 与 v0.8.0/v1.0.0 发布检查单。
3. `CHANGELOG`+`ROLLBACK`：Keep a Changelog 条目（带 ID）；回滚 Runbook（代码/配置/数据）+ 热修流程。
4. `SYNC`+证据：对齐 A05 迁移与 A09 埋点的同步表；提交/PR/tag 证据索引（`EVD-xx`），标评分点与 `[CHANGE][TRACE]`。"""

    concise_output = "输出 7 节：`BRANCH`/`COMMIT`/`REL`/`CHANGELOG`/`ROLLBACK`/`SYNC`/证据索引+交接摘要；分支、命令、回滚步骤须可执行。"

    examples = _version_example(ctx, r)

    extended = [
        "分支保护可落地：`main`/`develop` 是否禁直推与 force push、要求 PR 评审与 CI；`release`/`hotfix` 合回路径是否完整；trunk-based 备选与切换条件是否说明。",
        "提交与追溯：提交示例是否含类型、scope、需求/接口/变更 ID；PR 模板是否含测试证据、迁移/回滚、影响清单；原子提交是否可拆分回滚。",
        "版本与课程节点：版本路线是否匹配当前第 8 周（55%）与验收节点；破坏性变更是否按 SemVer 处理；发布检查单是否覆盖备份与回滚点。",
        "回滚闭环：是否覆盖代码/配置/数据/缓存四层、验证与决策人、RTO；热修是否合回 `main` 与 `develop` 并打 tag；数据回滚是否不丢已完成业务。",
        "同步完整：每个版本/变更是否都有 `MIG-xx` 迁移（含 down 与备份）、日志/埋点更新、文档更新与回滚点；与 A05、A09、A12 的 ID 是否互指。",
        "证据可复核：证据索引是否对应真实提交/PR/tag/CI 产物；是否存在无法复核的口头完成；答辩演示版本与回滚点是否明确。",
    ]

    notes = {
        "SE-MAINT": "分支/发布/回滚/热修/迁移同步可执行",
        "PM-CHANGE": "变更→版本→迁移→日志→文档同步闭环",
        "PM-INTEGRATION": "对齐 A05 迁移、A09 日志与 A12 变更单",
        "CHANGE": "分支与回滚点可定位，发布可回滚",
        "TRACE": "提交/PR/CHANGELOG/证据带 REQ/API/CHG ID",
    }

    acceptance = [
        "`BRANCH` 对比简化 Git Flow 与 trunk-based 并说明本项目选择理由，含分支命名、保护规则与合并策略。",
        "`COMMIT` 含 Conventional Commits、原子提交、PR 模板与 Review 清单，并给可直接套用的提交/PR 示例。",
        "`REL` 含 SemVer 规则与版本路线（至少 v0.8.0 与 v1.0.0），发布检查单覆盖测试、迁移、备份、回滚点与责任人。",
        "`CHANGELOG` 用 Keep a Changelog 结构并带 ID；`ROLLBACK` 覆盖触发条件、代码/配置/数据回滚、验证、决策人与热修流程。",
        "`SYNC` 逐项对齐 A05 迁移与 A09 埋点；证据索引覆盖提交/PR/tag 与评分点，标 `[SE-MAINT][PM-CHANGE][PM-INTEGRATION][CHANGE][TRACE]`。",
    ]

    concise_acceptance = [
        "分支模型有取舍与保护规则；提交/PR 规范含示例；SemVer 与发布检查单完整。",
        "CHANGELOG 带 ID；回滚覆盖代码/配置/数据与验证；热修合回 main+develop。",
        "同步表对齐 A05 迁移与 A09 日志；证据索引可复核；标评分点并给交接摘要。",
    ]

    constraints = [
        f"适配 {team} 人小团队与课程周期：长期分支不超过 3 个、评审 1 人、发布检查单不超过 1 页；命令与步骤可直接执行，不照搬大厂重流程。",
        "与 A05 迁移脚本、A09 日志/埋点、A10 回滚演练、A12 变更单对齐：任何字段/接口变更必须落到版本、迁移、日志与文档同步物。",
        "不引入真实生产环境、真实密钥或付费服务；示例只用 `v0.8.0`、`feature/{s_single}-create` 等虚构值；不执行真实 force push 或直接改生产数据。".format(s_single=s_single),
        f"课程证据必须可由提交/PR/tag/CI 复核，不伪造记录；答辩演示版本、回滚点与数据备份点明确，且回滚不丢失已完成业务数据。",
    ]

    forbidden = [
        "不得允许对 `main`/`develop` 直推、force push 或删除保护分支；不得给出无备份、无 down 脚本的迁移方案。",
        "不得伪造提交、PR、tag、CI 或演练记录；不得在脚本/配置中写真实密钥、生产地址或真实用户数据。",
        "不得只写“按 Git Flow 执行”等口号；不得缺少分支命名、保护规则、检查单或回滚验证步骤。",
    ]

    spec: dict[str, Any] = {
        "role": role,
        "tasks": tasks,
        "output": output,
        "concise_tasks": concise_tasks,
        "concise_output": concise_output,
        "examples": examples,
        "extended": extended,
        "rubric_notes": notes,
        "acceptance": acceptance,
        "concise_acceptance": concise_acceptance,
        "constraints": constraints,
        "forbidden": forbidden,
        "next_note": "A09 将按版本/回滚点设计日志与告警，A10 会复核回滚演练，A11 收录发布与证据材料；`MIG-xx`/`vX.Y.Z` 编号请保持一致。",
    }
    if has_period:
        spec["context_extra"] = [
            ("项目周期", f"计划 {planned} 周；当前第 {elapsed} 周；完成度 {pct}%"),
        ]
    return compose(ctx, spec)[0]


# ---------------------------------------------------------------------------
# A09 日志与监控 Agent
# ---------------------------------------------------------------------------


def _log_example(ctx: BuildContext, r: dict[str, str]) -> str:
    name = project_name(ctx)
    api_svc = r["api_service"]
    s_cn, s_single, s_slug = r["s_cn"], r["s_single"], r["s_slug"]
    err = r["sec_error"]
    biz = f"{r['biz']}-0007"
    ok_log = (
        '{"ts":"2026-03-15T10:15:03.482+08:00","level":"INFO","service":"' + api_svc + '",'
        '"module":"' + s_slug + '","traceId":"4f2c9a1b7d3e","requestId":"req-8f1a","userId":"u_9f3c",'
        '"event":"' + s_single + '.create","durationMs":86,"errorCode":null,"msg":"' + s_cn + ' created",'
        '"extra":{"bizId":"' + biz + '","itemId":"P-1024","qty":1}'
    )
    err_log = (
        '{"ts":"2026-03-15T10:15:04.011+08:00","level":"ERROR","service":"' + api_svc + '",'
        '"module":"' + s_slug + '","traceId":"9b7e1c2d4a6f","requestId":"req-9c2e","userId":"u_9f3c",'
        '"event":"' + s_single + '.create","durationMs":142,"errorCode":"' + err + '","msg":"' + s_cn + ' conflict",'
        '"extra":{"itemId":"P-1024","qty":1}'
    )
    return f"""**示例（以「{name}」为例；时间戳、ID 为示例值，字段须按实际服务替换；日志中不出现密码/token/完整手机号）**

JSON 日志（成功 / 冲突失败）：
```
{ok_log}
{err_log}
```

审计与告警节选：
| 审计ID | 事件 | 主体/对象 | 记录字段 | 保留 |
| --- | --- | --- | --- | --- |
| AUD-01 | 登录成功/失败 | users | userId、结果、IP 脱敏、traceId、时间 | 180 天 |
| AUD-02 | {s_cn}状态变更 | {s_slug} | 操作人、业务 ID、变更前后状态、traceId | 180 天 |
| AUD-03 | 权限变更/导出 | users / {s_slug} | 操作人、对象、结果、traceId | 180 天 |

| 告警ID | 指标 | 阈值/窗口 | 级别 | 通知 | 处置入口 |
| --- | --- | --- | --- | --- | --- |
| ALT-01 | 5xx 错误率 | > 5% / 5 分钟 | P1 | 值班群 + 邮件 | RB-01 |
| ALT-02 | P95 延迟 | > 800ms / 10 分钟 | P2 | 值班群 | RB-02 |
| ALT-03 | {s_cn}失败率 | > 10% / 5 分钟 | P1 | 值班群 + 发布经理 | RB-01 |
| ALT-04 | 慢查询数 | > 20 条/分钟 | P2 | 值班群 | RB-03 |
| ALT-05 | 鉴权失败突增 | > 50 次/分钟 | P2 | 安全负责人 | RB-04 |
| ALT-06 | 日志断流 | > 3 分钟无日志 | P1 | 值班群 + 运维 | RB-05 |

排障 Runbook 节选：
| 编号 | 场景 | 先看 | 定位步骤 | 止血/降级 | 回滚联动 | 验证 |
| --- | --- | --- | --- | --- | --- | --- |
| RB-01 | {s_cn}接口 5xx 激增 | `event:{s_single}.create` 的 errorCode 分布 + ALT-01 | 按 errorCode 分组 → 取 traceId 查全链路 → 看 DB 慢查询与连接数 | 停写或降级只读，保留查询 | A08 回滚镜像/tag 到 v0.8.0 | `/healthz` 正常；主流程冒烟通过 |"""


def build_logging(ctx: BuildContext) -> str:
    name = project_name(ctx)
    r = res_info(ctx)
    p_cn, s_cn, s_single, s_slug = r["p_cn"], r["s_cn"], r["s_single"], r["s_slug"]
    be = stack_name(ctx, "backend_stack")
    db = stack_name(ctx, "database")
    beh = be_hints(ctx)
    dbh = db_hints(ctx)
    extra = extra_note(ctx)
    role = (
        f"你是一名可观测性与日志规范工程师，熟悉 OpenTelemetry 语义约定、结构化日志、USE/RED 与等保审计要求；"
        f"负责为「{name}」定义日志分级与 JSON 字段标准、前后端埋点、脱敏采样、慢查询/审计、告警阈值与排障 Runbook，并与 A08 版本回滚联动。"
        "不替业务、前端或安全写实现；告警与 Runbook 必须落到项目真实业务与回滚点。"
    )

    tasks = f"""1. **`LOG-SPEC` 日志分级与字段标准**：给 DEBUG/INFO/WARN/ERROR/FATAL 的使用场景与示例；JSON 字段表（`ts`、`level`、`service`、`module`、`traceId`、`requestId`、`userId`（哈希/脱敏）、`event`、`errorCode`、`durationMs`、`msg`、`extra`）；事件命名 `{s_slug}.create`/`{s_slug}.state_change` 等 `{'{domain}.{action}'}` 规范；服务名 `{r['api_service']}`/`{r['web_service']}`；保留期、轮转与访问权限；给成功/失败两条完整 JSON 示例。
2. **`EVENT` 埋点清单**：前端（页面曝光、关键点击、表单提交成功/失败、接口错误、Web Vitals、错误边界）与后端（请求摘要、业务事件：{r['pair']} 的创建/状态流转/失败、鉴权失败、慢查询）；表列 `事件ID | 端 | 触发 | 字段 | 级别 | 脱敏 | 关联 REQ/API`。
3. **`MASK-LOG` 脱敏与采样**：禁入日志字段（密码、token、Cookie、身份证、学号、手机号、邮箱、地址、支付信息）；掩码规则（`138****8000`、`u_9f3c` 哈希、`a***@example.edu.cn`）；日志注入防护（转义换行/控制字符、参数化）；采样（错误与慢请求 100%、正常请求 10–20%、前端错误 100%）；日志访问权限与审计。
4. **`DB-LOG` 慢查询与审计日志**：基于 {db} 的慢查询阈值（>200ms 记录 WARN、>1s 告警）、采集方式（{dbh['slow']}）与 `{dbh['explain']}` 复核；审计事件（登录、权限变更、{p_cn}/{s_cn} 增删改、状态变更、导出）字段（who/when/what/target/result/ip 脱敏/traceId）、保留与防篡改；不记录敏感明文。
5. **`ALERT` 告警规则与阈值**：`ALT-xx | 指标 | 阈值/窗口 | 级别 | 通知对象 | 处置入口`；覆盖 5xx 错误率、P95 延迟、{s_cn}失败率、慢查询数、鉴权失败突增、日志断流；给分级（P1/P2/P3）、升级路径与抑制/静默规则；与 A08 版本回滚、A10 安全事件、A03 EVM 风险联动。
6. **`RUNBOOK` 排障 Runbook**：至少 4 个场景（{s_cn}接口 5xx 激增、{s_cn}失败/库存或时段冲突、慢查询/连接耗尽、鉴权异常/越权告警、前端白屏或错误率升高），每个给：现象 → 先看哪条日志/指标 → 定位步骤 → 止血/降级 → A08 回滚联动（tag/镜像/迁移）→ 验证 → 复盘与变更单。
7. **测试与配置片段**：日志单测（字段完整、脱敏、采样、注入转义）、告警规则测试、日志 schema 校验；给 traceId 中间件/过滤器与日志配置片段（{beh['trace']}；{beh['cfg']}）；标注 `[SE-MAINT][SE-TEST][PM-RISK][SEC][TRACE]`。{extra}"""

    output = """按 8 节输出，标题与 ID 稳定可检索：
1. `LOG-SPEC`：分级表（级别/场景/示例）+ JSON 字段表（`字段 | 类型 | 必填 | 说明/示例`）+ 命名/保留/轮转 + 两条 JSON 示例。
2. `EVENT`：埋点表（`事件ID | 端 | 触发 | 字段 | 级别 | 脱敏 | 关联 REQ/API`），前后端分开。
3. `MASK-LOG`：禁入字段表 + 掩码规则表 + 采样表 + 注入防护 + 访问控制。
4. `DB-LOG`：慢查询阈值/采集/复核 + 审计事件表（`审计ID | 事件 | 主体/对象 | 字段 | 保留`）。
5. `ALERT`：告警表（`ALT-xx | 指标 | 阈值/窗口 | 级别 | 通知 | 处置入口`）+ 升级/抑制说明。
6. `RUNBOOK`：场景表（`编号 | 场景 | 先看 | 定位步骤 | 止血/降级 | 回滚联动 | 验证`），至少 4 个场景。
7. 测试与配置：用例表（`TC-L-xx | 输入 | 期望`）+ traceId/日志配置片段 + 运行/验证方式。
8. 交接摘要：给 A10/A11/A12 的事件、告警、审计 ID 与待确认项。"""

    concise_tasks = f"""1. `LOG-SPEC`：分级 + JSON 字段（traceId/requestId/service/module/errorCode/durationMs 等）+ 命名/保留 + 一条完整示例。
2. `EVENT`+`MASK-LOG`：前后端埋点表、禁入字段/掩码/采样/注入防护/访问控制。
3. `DB-LOG`+`ALERT`：{db} 慢查询阈值与审计事件；≥6 条告警（错误率/延迟/{s_cn}失败率/慢查询/鉴权/断流）含阈值与通知。
4. `RUNBOOK`+测试：≥4 个场景（定位→止血→A08 回滚→验证）；日志脱敏/采样/注入测试与 traceId 配置片段。"""

    concise_output = "输出 8 节：`LOG-SPEC`/`EVENT`/`MASK-LOG`/`DB-LOG`/`ALERT`/`RUNBOOK`/测试与配置/交接摘要；标评分点与 `[SEC][TRACE]`。"

    examples = _log_example(ctx, r)

    extended = [
        "字段与链路：每条日志是否含 ts/level/service/module/traceId/requestId/event/errorCode/durationMs；traceId 是否从 `X-Trace-Id` 进入并回写响应与审计。",
        "脱敏复核：逐条检查示例与字段表，确认无完整手机号、邮箱、学号、密码、token；审计日志不含敏感明文，日志注入已转义。",
        "采样与成本：错误/慢请求 100%、正常请求采样；估算日志量与保留期，说明磁盘/成本边界与归档策略。",
        f"告警可执行：每条告警有阈值/窗口/级别/通知/处置入口；至少覆盖 5xx、P95、{s_cn}失败、慢查询、鉴权失败、断流，并与 A10 安全事件、A03 EVM 风险联动。",
        "Runbook 闭环：每个场景含定位 → 止血/降级 → A08 回滚（tag/镜像/迁移 down）→ 验证 → 复盘/变更单；回滚步骤可执行。",
        f"测试可复核：脱敏/采样/注入/告警规则测试有输入与期望；配置片段对齐 {be} + {db}，可直接落地。",
    ]

    notes = {
        "SE-MAINT": "分级/字段/轮转/告警/排障可运维",
        "SE-TEST": "脱敏/采样/注入与告警测试可复核",
        "PM-RISK": "告警阈值联动风险与回滚，含升级路径",
        "SEC": "敏感字段脱敏/哈希、审计留痕、最小权限",
        "TRACE": "traceId 贯穿，事件/告警带 REQ/API/版本 ID",
    }

    acceptance = [
        "`LOG-SPEC` 含分级场景、JSON 字段表（traceId/requestId/service/module/errorCode/durationMs 齐全）与可落地的成功/失败 JSON 示例。",
        "`EVENT` 覆盖前端行为/错误/性能与后端请求/业务/鉴权，每条带事件ID、级别、脱敏与 REQ/API 关联。",
        "`MASK-LOG` 列明禁入字段、掩码规则、采样率与日志注入防护；`DB-LOG` 给慢查询阈值/采集与审计事件。",
        "`ALERT` 至少 6 条规则（错误率、延迟、失败率、慢查询、鉴权、断流）含阈值/窗口/级别/通知/处置；`RUNBOOK` 至少 4 个场景含 A08 回滚联动。",
        f"测试用例与 traceId/日志配置片段对齐 {be}+{db} 且可执行；标 `[SE-MAINT][SE-TEST][PM-RISK][SEC][TRACE]` 并给 A10–A12 交接。",
    ]

    concise_acceptance = [
        "日志字段齐全含 traceId/errorCode/durationMs，且示例脱敏；埋点覆盖前后端与错误。",
        "≥6 条告警含阈值/窗口/级别/通知；≥4 个 Runbook 场景含定位与 A08 回滚；审计/慢查询落到数据库。",
        "脱敏/采样/注入测试与配置片段可执行；标评分点并给交接摘要。",
    ]

    constraints = [
        f"技术栈锁定 {be}+{db}：采集方式、配置片段与命令必须可用；不把未声明的 APM/日志平台作为唯一方案（可给可选方案与理由）。",
        "敏感字段不进日志：手机号/邮箱/学号/密码/token 一律脱敏或哈希；日志、告警、审计示例只用虚构或掩码值；不记录请求全量明文 body。",
        f"traceId 贯穿前后端（`X-Trace-Id` 请求头、响应体、日志、审计），字段与 A07 的 `LOG-BE` 一致；事件/告警 ID 回指 REQ/API 与版本/回滚点。",
        f"告警与 Runbook 必须落到「{name}」的 {r['pair']} 流程与 A08 回滚点，阈值可测量、可复核；日志保留期与成本边界明确。",
    ]

    forbidden = [
        "不得把密码、token、完整手机号/邮箱/学号/身份证写入日志、告警或审计示例；不得建议记录请求全量明文。",
        "不得只给“加日志/看监控”式建议；不得缺字段定义、阈值、窗口、通知或回滚联动。",
        "不得伪造告警截图、压测结果或审计记录；不得用未声明的外部日志平台作为唯一方案。",
    ]

    spec = {
        "role": role,
        "tasks": tasks,
        "output": output,
        "concise_tasks": concise_tasks,
        "concise_output": concise_output,
        "examples": examples,
        "extended": extended,
        "rubric_notes": notes,
        "acceptance": acceptance,
        "concise_acceptance": concise_acceptance,
        "constraints": constraints,
        "forbidden": forbidden,
        "next_note": "A10 将据此做安全事件与告警联动，A11 收录日志/排障文档，A12 在字段或接口变更后要求同步埋点；`EVT-xx`/`ALT-xx`/`RB-xx` 编号请保持稳定。",
    }
    return compose(ctx, spec)[0]


BUILDERS = {
    "frontend": build_frontend,
    "backend": build_backend,
    "version": build_version,
    "logging": build_logging,
}
