"""A06–A09 提示词 Builder（task-12：按真实技术栈/部署/项目域动态生成）。

约束：
- 只读 ctx.project / ctx.stacks / ctx.labels / ctx.upstream / ctx.evm，不依赖时间、随机与文件 IO。
- 技术栈、部署、实体、路径全部从项目与 registry 派生；不在正文写死与声明技术栈冲突的框架、版本或部署方式。
- 每个 builder 均返回 compose(ctx, spec)[0]，三档由 compose 选择；concise 的 tasks/output/acceptance 与
  constraints/forbidden/rubric_notes 由本模块按 ctx.detail 选定。
"""
from __future__ import annotations

import re
from typing import Any

from .. import registry
from .common import BuildContext, compose

# ---------------------------------------------------------------------------
# 通用小工具
# ---------------------------------------------------------------------------

_ENTITY_EN = {
    "project": "projects", "template": "templates", "promptversion": "prompt-versions",
    "evalcase": "eval-cases", "evalrun": "eval-runs", "rubricitem": "rubric-items",
    "defect": "defects", "providerkey": "provider-keys", "execution": "executions",
    "feedback": "feedback", "changeorder": "change-orders", "report": "reports",
    "user": "users", "product": "products", "order": "orders", "review": "reviews",
    "message": "messages", "device": "devices", "reservation": "reservations",
    "repair": "repairs", "category": "categories", "inventory": "inventory",
    "notification": "notifications", "payment": "payments", "approval": "approvals",
    "course": "courses", "task": "tasks", "comment": "comments", "address": "addresses",
}
_CN_EN = {
    "用户": "users", "商品": "products", "订单": "orders", "评价": "reviews", "消息": "messages",
    "设备": "devices", "预约": "reservations", "报修": "repairs", "分类": "categories",
    "库存": "inventory", "通知": "notifications", "支付": "payments", "审批": "approvals",
    "课程": "courses", "任务": "tasks", "文件": "files", "评论": "comments", "地址": "addresses",
}
_PLURAL = {"feedback": "feedback"}


def clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def split_items(value: Any, limit: int = 0) -> list[str]:
    if isinstance(value, (list, tuple)):
        raw = [clean_text(v) for v in value]
    else:
        raw = [clean_text(v) for v in re.split(r"[\n；;]+", str(value or ""))]
    out = [v for v in raw if v]
    return out[:limit] if limit else out


def _slug_for(text: str) -> str:
    raw = clean_text(text)
    m = re.search(r"[（(]\s*([A-Za-z][A-Za-z0-9 _-]*?)\s*[）)]", raw)
    if m:
        key = re.sub(r"[\s_-]+", "", m.group(1)).lower()
        if key in _ENTITY_EN:
            return _ENTITY_EN[key]
    cn = re.sub(r"[（(].*?[）)]", "", raw).strip()
    for k, v in _CN_EN.items():
        if k in cn:
            return v
    ascii_words = re.findall(r"[A-Za-z][A-Za-z0-9_-]*", raw)
    if ascii_words:
        base = re.sub(r"[^a-z0-9]+", "-", ascii_words[0].lower()).strip("-")
        if base and not base.endswith("s"):
            base += "s"
        if base:
            return base
    return "items"


def singular(slug: str) -> str:
    """plot slug → 变量/单数名：prompt-versions → prompt_version。"""
    s = slug
    if s in _PLURAL:
        return _PLURAL[s]
    if s.endswith("ies"):
        s = s[:-3] + "y"
    elif s.endswith("ses") or s.endswith("xes"):
        s = s[:-2]
    elif s.endswith("s"):
        s = s[:-1]
    return s.replace("-", "_")


def _singular_word(slug: str) -> str:
    return singular(slug).replace("_", "-")


def project_name(ctx: BuildContext) -> str:
    return clean_text(ctx.project.get("name")) or "本项目"


def project_users(ctx: BuildContext) -> list[str]:
    return split_items(ctx.project.get("target_users"))


def project_scope(ctx: BuildContext) -> list[str]:
    return split_items(ctx.project.get("scope"))


def role_phrase(ctx: BuildContext) -> str:
    """角色只取项目档案的目标用户/干系人，禁止用通用「管理员/教师/学生」覆盖真实项目角色。"""
    users = project_users(ctx)
    return "、".join(users) if users else "项目档案目标用户/干系人"


def module_phrase(ctx: BuildContext) -> str:
    mods = project_scope(ctx)[:8]
    return "、".join(f"`{m}`" for m in mods)


def project_entities(ctx: BuildContext) -> list[str]:
    """实体清单既可能是多行/分号分隔，也可能是表单保存的「、」串；逐项拆开，
    否则资源选择会把整串实体当成一个资源，导致提示词里重复整段实体清单。"""
    raw = ctx.project.get("entities")
    if isinstance(raw, (list, tuple)):
        return [clean_text(v) for v in raw if clean_text(v)]
    out: list[str] = []
    for part in split_items(raw):
        out.extend(p.strip() for p in re.split(r"[、，,]+", part) if p.strip())
    return out


def phrase(items: list[str], fallback: str = "—", limit: int = 0) -> str:
    values = [clean_text(v) for v in items if clean_text(v)]
    if limit:
        values = values[:limit]
    return "、".join(values) if values else fallback


def project_extra(ctx: BuildContext) -> list[str]:
    return split_items(ctx.project.get("extra_requirements"))


def extra_note(ctx: BuildContext) -> str:
    items = project_extra(ctx)
    return f"项目额外要求：{phrase(items, '无', 4)}。" if items else ""


def team_text(ctx: BuildContext) -> str:
    p = ctx.project
    plan, elapsed, pct = p.get("planned_weeks"), p.get("elapsed_weeks"), p.get("percent_complete")
    team = p.get("team_size")
    parts = []
    if team not in (None, ""):
        parts.append(f"团队 {team} 人")
    if plan not in (None, "") and elapsed not in (None, ""):
        parts.append(f"计划 {plan} 周 / 当前第 {elapsed} 周")
    elif plan not in (None, ""):
        parts.append(f"计划 {plan} 周")
    if pct not in (None, ""):
        parts.append(f"完成度 {pct}%")
    return "；".join(parts) if parts else "课程小组（人数与周期未填）"


_STACK_CODE_WORDS = {
    "deployment": [
        ("local", ("本机", "本地直接", "127.0.0.1", "无 Nginx", "本地单机")),
        ("docker", ("Docker", "容器化", "Compose")),
        ("server", ("Nginx", "systemd", "进程守护")),
        ("cloud", ("云主机", "托管", "Kubernetes", "K8s")),
    ],
    "database": [("sqlite", ("SQLite",)), ("postgres", ("PostgreSQL", "Postgres")), ("mysql", ("MySQL",))],
    "backend": [("stdlib", ("标准库", "http.server", "sqlite3")), ("fastapi", ("FastAPI",)), ("spring", ("Spring Boot", "Spring")), ("express", ("Express",))],
    "frontend": [("vanilla", ("ES Modules", "零框架", "原生")), ("vue3", ("Vue 3", "Vue3", "Vue")), ("react", ("React",)), ("uni", ("uni-app", "uni"))],
}


def stack_raw(ctx: BuildContext, key: str) -> str:
    raw = clean_text(ctx.project.get(f"{key}_stack"))
    if raw:
        return raw
    detail = clean_text(ctx.stacks.get(key) or "")
    for code, words in _STACK_CODE_WORDS.get(key, []):
        if any(w in detail for w in words):
            return code
    return ""


def stack_name(ctx: BuildContext, key: str) -> str:
    value = stack_raw(ctx, key)
    return clean_text(ctx.labels.get(f"{key}_stack", value)) if value else "未声明"


def stack_full(ctx: BuildContext, key: str) -> str:
    value = stack_raw(ctx, key)
    if not value:
        return "未声明"
    detail = ctx.stacks.get(key) or ""
    label = stack_name(ctx, key)
    if detail and detail not in (label, value):
        return f"{label}（{detail}）"
    return label


def stack_key(ctx: BuildContext, key: str) -> str:
    return stack_raw(ctx, key)


def _all_cns(ctx: BuildContext) -> list[str]:
    return [re.sub(r"[（(].*?[）)]", "", clean_text(e)).strip() or clean_text(e) for e in project_entities(ctx)]


def domain(ctx: BuildContext) -> str:
    """项目域：ai（提示词/评测/模型）、ecom（交易）、booking（预约/设备）、generic。"""
    text = " ".join([project_name(ctx), *project_scope(ctx), *project_entities(ctx), *project_extra(ctx)])
    if any(w in text for w in ("提示词", "评测", "模型", "Prompt", "Eval", "AI")):
        return "ai"
    if any(w in text for w in ("商品", "订单", "购物车", "库存", "卖家", "买家", "支付")):
        return "ecom"
    if any(w in text for w in ("预约", "设备", "时段", "器材", "场地", "报修")):
        return "booking"
    return "generic"


def resources(ctx: BuildContext) -> list[tuple[str, str, str]]:
    """实体 → (中文名, slug, 原始文本)。"""
    out = []
    for raw in project_entities(ctx):
        cn = re.sub(r"[（(].*?[）)]", "", clean_text(raw)).strip() or clean_text(raw)
        out.append((cn, _slug_for(raw), clean_text(raw)))
    return out


def _pick(pool: list[tuple[str, str]], wanted: list[str], fallback_any: bool = True) -> tuple[str, str] | None:
    for w in wanted:
        for cn, slug in pool:
            if slug == w:
                return cn, slug
    return pool[0] if fallback_any and pool else None


def key_resources(ctx: BuildContext) -> list[tuple[str, str]]:
    """主资源 / 流程资源 / 协作资源，供文档与接口示例取具体实体。"""
    pool = [(cn, slug) for cn, slug, _ in resources(ctx)]
    if not pool:
        return [("记录", "records")]
    if domain(ctx) == "ai":
        p = _pick(pool, ["projects", "prompt-versions", "templates", "eval-cases"])
        s = _pick(pool, ["eval-runs", "executions", "change-orders", "templates"])
        t = _pick(pool, ["defects", "reports", "feedback", "rubric-items"])
    elif domain(ctx) == "ecom":
        p = _pick(pool, ["products", "orders"])
        s = _pick(pool, ["orders", "payments", "inventory"])
        t = _pick(pool, ["reviews", "messages", "comments"])
    elif domain(ctx) == "booking":
        p = _pick(pool, ["devices", "reservations"])
        s = _pick(pool, ["reservations", "approvals"])
        t = _pick(pool, ["repairs", "reviews", "messages"])
    else:
        p, s, t = pool[0], pool[1] if len(pool) > 1 else pool[0], pool[2] if len(pool) > 2 else pool[0]
    seen: list[tuple[str, str]] = []
    for item in (p, s, t):
        if item and item not in seen:
            seen.append(item)
    if not seen:
        seen = [("记录", "records")]
    return seen


def res_info(ctx: BuildContext) -> dict[str, str]:
    keys = key_resources(ctx)
    (p_cn, p_slug), (s_cn, s_slug), (t_cn, t_slug) = (
        keys[0],
        keys[1] if len(keys) > 1 else keys[0],
        keys[2] if len(keys) > 2 else keys[0],
    )
    return {
        "p_cn": p_cn, "p_slug": p_slug, "p_single": singular(p_slug), "p_pascal": singular(p_slug).title().replace("_", ""),
        "s_cn": s_cn, "s_slug": s_slug, "s_single": singular(s_slug), "s_pascal": singular(s_slug).title().replace("_", ""),
        "t_cn": t_cn, "t_slug": t_slug, "t_single": singular(t_slug), "t_pascal": singular(t_slug).title().replace("_", ""),
        "pair": f"{p_cn}/{s_cn}",
    }


def service_names(ctx: BuildContext) -> tuple[str, str]:
    code = re.sub(r"[^a-z0-9]+", "-", clean_text(ctx.project.get("code")).lower()).strip("-") or "app"
    return f"{code}-api", f"{code}-web"


def _local_start_cmd(ctx: BuildContext) -> str:
    """本机启动命令随后端栈变化，避免把工坊自身的 Python 启动方式套给 Spring/Express 项目。"""
    be = stack_key(ctx, "backend")
    if be == "spring":
        return "`mvn spring-boot:run` 或 `java -jar target/*.jar`（默认 8080）"
    if be == "fastapi":
        return "`uvicorn app.main:app --host 127.0.0.1 --port 8000`"
    if be == "flask":
        return "`flask run --host 127.0.0.1`"
    if be == "express":
        return "`node server.js`（默认 3000）"
    if be == "stdlib":
        return "`python run.py`（默认 8787）"
    return "项目自身启动命令（仅监听 127.0.0.1）"


def deploy_brief(ctx: BuildContext) -> str:
    raw = stack_raw(ctx, "deployment")
    if raw == "local":
        return f"本地单机进程（{_local_start_cmd(ctx)}，仅监听 127.0.0.1，无 Nginx/容器/云服务）"
    if raw == "docker":
        return "Docker Compose 单机编排"
    if raw == "server":
        return "Linux 单机（systemd 托管 + Nginx 反代）"
    if raw == "cloud":
        return "云主机/托管平台（无状态进程 + 托管数据库）"
    return "未声明部署方式（按项目实际环境说明）"


def db_kind(ctx: BuildContext) -> str:
    raw = stack_raw(ctx, "database")
    if raw == "sqlite":
        return "SQLite 3"
    if raw == "postgres":
        return "PostgreSQL 16"
    if raw == "mysql":
        return "MySQL 8"
    return stack_name(ctx, "database")


def test_cmd(ctx: BuildContext) -> str:
    fe, be = stack_key(ctx, "frontend"), stack_key(ctx, "backend")
    if be == "stdlib":
        return "`python -m unittest discover -s tests`"
    if be == "fastapi":
        return "`pytest -q`"
    if be == "spring":
        return "`mvn test`"
    if be == "express":
        return "`npm test`"
    if fe in ("vanilla",):
        return "`node --test tests/*.test.mjs`"
    return "项目声明的测试命令"


# ---------------------------------------------------------------------------
# 栈提示：A06 前端
# ---------------------------------------------------------------------------

def _ent_names(ctx: BuildContext) -> list[str]:
    return [c for c, _, _ in resources(ctx)]


def _fe_env(ctx: BuildContext) -> dict[str, str]:
    fe = stack_key(ctx, "frontend")
    detail = clean_text(ctx.stacks.get("frontend") or "") or stack_full(ctx, "frontend")
    if fe == "vanilla":
        return {
            "label": "HTML5 + CSS3 + 原生 ES Modules",
            "detail": detail,
            "route": "hash 路由（`#/projects` 等），由 `web/assets/router.js` 解析；不依赖服务端 history 回退",
            "tree": "`web/index.html` → `web/assets/app.js` 启动 → `web/assets/views/*.js` 页面 → `web/assets/ui.js` 表格/表单/弹窗 → `web/assets/store.js` 轻量状态",
            "api": "`web/assets/api.js` 统一封装 `fetch`：前缀 `/api`、`credentials: 'same-origin'`、解析 `{code,message,data,traceId}`、401 跳登录、403/409/422 内联提示、5xx 重试一次并显示 traceId",
            "test": "`node --test tests/*.test.mjs`（纯函数/校验/格式化）+ 现有 E2E 冒烟 `node tests/_v31_e2e.js`",
            "run": "仓库根目录 `python run.py`（后端同时托管 `web/` 静态资源），浏览器访问 `http://127.0.0.1:8787/`",
            "files": "`web/index.html`、`web/assets/app.js`、`web/assets/router.js`、`web/assets/api.js`、`web/assets/store.js`、`web/assets/ui.js`、`web/assets/views/*.js`、`web/assets/styles.css`",
            "nochain": "无构建链：不引入 npm 构建、打包器或前端框架运行时",
        }
    if fe == "vue3":
        return {
            "label": "Vue 3 + Vite + Pinia + Vue Router",
            "detail": detail,
            "route": "Vue Router 4（history 模式需后端 SPA fallback，否则用 hash 模式），路由守卫做登录与角色校验",
            "tree": "`src/views/` 页面 → `src/components/` 展示组件 → `src/stores/` Pinia 状态 → `src/api/` 请求层",
            "api": "`src/api/http.ts` 统一封装：baseURL `/api`、拦截器解析 `code/message/traceId`、401 跳登录、403/409/422 提示、5xx 重试",
            "test": "Vitest 单元测试 + Playwright 冒烟（`npm run test:unit`、`npm run test:e2e`）",
            "run": "`npm install && npm run dev` 开发；`npm run build` 后由后端或静态服务器托管",
            "files": "`src/main.ts`、`src/router/index.ts`、`src/api/http.ts`、`src/stores/`、`src/views/`、`src/components/`",
            "nochain": "沿用仓库现有构建配置，不新增未声明的构建/测试工具",
        }
    if fe == "react":
        return {
            "label": "React 18 + Vite + React Router + Zustand/Redux",
            "detail": detail,
            "route": "React Router 6（history 模式需后端 fallback，否则 hash 模式），路由守卫做登录与角色校验",
            "tree": "`src/pages/` → `src/components/` → `src/store/` → `src/api/`",
            "api": "`src/api/http.ts` 统一封装：baseURL `/api`、拦截器解析 `code/message/traceId`、401 跳登录、403/409/422 提示、5xx 重试",
            "test": "Vitest + Testing Library + Playwright 冒烟（`npm run test:unit`、`npm run test:e2e`）",
            "run": "`npm install && npm run dev` 开发；`npm run build` 后由后端或静态服务器托管",
            "files": "`src/main.tsx`、`src/router/`、`src/api/http.ts`、`src/store/`、`src/pages/`、`src/components/`",
            "nochain": "沿用仓库现有构建配置，不新增未声明的构建/测试工具",
        }
    return {
        "label": stack_name(ctx, "frontend"),
        "detail": detail,
        "route": "按项目现有路由方案（hash 或 history），守卫做登录与角色校验",
        "tree": "页面 → 容器 → 展示组件 → 状态 → API 层",
        "api": "统一请求封装：前缀 `/api`、解析 `code/message/traceId`、401 跳登录、403/409/422 提示、5xx 重试",
        "test": "项目现有前端测试命令",
        "run": "按项目现有启动方式运行前端",
        "files": "按项目现有前端目录（页面、组件、状态、API 封装）",
        "nochain": "不新增未声明的构建/测试工具",
    }


def _fe_demo(ctx: BuildContext) -> str:
    d = domain(ctx)
    ri = res_info(ctx)
    if d == "ai":
        return "`项目档案` 列表/详情、`提示词模板` 与 `提示词版本` 编辑/对比、`评测运行` 与报告、`缺陷单` 跟踪"
    if d == "ecom":
        return "`商品` 列表/详情/发布、`订单` 下单与状态、`评价`"
    if d == "booking":
        return "`设备` 列表/详情、`预约` 申请与审批、`报修`"
    mods = module_phrase(ctx)
    if mods:
        return f"项目档案全部模块（{mods}）"
    return f"`{ri['p_cn']}` 列表/详情、`{ri['s_cn']}` 流程、`{ri['t_cn']}`"


def build_frontend(ctx: BuildContext) -> str:
    name = project_name(ctx)
    ri = res_info(ctx)
    env = _fe_env(ctx)
    ents = "、".join(_ent_names(ctx)) or ri["pair"]
    demo = _fe_demo(ctx)
    roles = role_phrase(ctx)
    mods = module_phrase(ctx) or demo
    deploy = deploy_brief(ctx)
    role = (
        f"你是前端技术负责人（A06），为「{name}」产出页面地图、路由/RBAC、组件树/状态、API 需求清单、表单校验、TDD 与可运行骨架。"
        f"栈：{env['label']}（{env['detail']}）；部署：{deploy}。API 需求逐项标 `[待后端确认]`，以 A07 的 `DIFF-API` 定稿；前端不写密钥。"
    )
    tasks = (
        f"1. **`[PAGE]`** 角色（{roles}）→页面清单（路由/任务/入口/权限），覆盖 {demo}、登录/个人中心、403/404；标答辩路径与移动断点。\n"
        f"2. **`[ROUTE]`** {env['route']}；路由表含路径/页面/角色/守卫；未登录→登录、越权→403；菜单由路由表生成；按钮级权限。\n"
        f"3. **`[COMP]`** {env['tree']}；页面→容器→展示三层；状态分服务端/表单/UI/会话；分页筛选进 URL；给 props/事件契约。\n"
        f"4. **`[API-REQ]`** 以 `{ents}` 列资源与操作（列表/详情/增删改/状态流转），逐项写方法、`/api/...`、字段、错误码、分页/排序、幂等键、角色；**每项标 `[待后端确认]`**，以 A07 `DIFF-API` 为准；含 {demo} 闭环；统一消费 `{{code,message,data,traceId}}`；**列表按分页对象 `data.{{list,total,page,pageSize}}` 解析（`data` 不是数组）**。\n"
        f"5. **表单校验对齐 ER**：按 A05 ER（类型/必填/唯一/长度/枚举/外键）写即时/提交校验与错误落点；覆盖 {ents} 与全部模块；前端不复制后端规则。\n"
        f"6. **`[TDD-FE]`** 先写失败测试：渲染/守卫/校验/API 错误/四态；{env['test']}；≥6 条 Given/When/Then。\n"
        f"7. **四态/可访问性/埋点**：加载/空/错误重试/无权限；语义标签、键盘、focus、对比度、label、aria；`[LOG-FE]` 事件/时机/字段/traceId，不采 PII；错误边界。\n"
        f"8. **骨架与安全**：{env['files']}；{env['run']}；最小闭环=登录后打开核心模块（{mods} 中的主流程）并调一次 `/api`；{env['nochain']}；密钥零写入、渲染转义；`[API-REQ]`→A07、`[LOG-FE]`→A09、`[TDD-FE]`→A10。"
    )
    output = (
        "- `PAGE` 页面地图；`ROUTE` 路由表/RBAC/403/按钮权限；`COMP` 组件树/状态/契约。\n"
        "- `API-REQ` 资源/方法/路径/字段/错误码/分页/幂等/RBAC，标 `[待后端确认]`；`TDD-FE`/`LOG-FE`；可运行骨架与交接摘要。"
    )
    acceptance = [
        f"页面地图覆盖全部角色与 {demo}，每页含路由、权限、四态与演示路径。",
        "路由与 RBAC 可执行：未登录跳登录、越权 403、按钮级权限与 A02 角色/权限一致。",
        f"`[API-REQ]` 逐项标 `[待后端确认]`，覆盖 `{ents}` 的资源与操作，A07 可直接据此出 `DIFF-API`。",
        f"表单校验对齐 A05 ER；`[TDD-FE]` ≥6 条且先失败后通过（{env['test']}）。",
        f"骨架可运行（{env['run']}），目录与 {env['files']} 一致；{env['nochain']}；无密钥/PII，埋点带 traceId。",
    ]
    constraints = [
        f"技术栈锁定：{env['label']}（{env['detail']}）；{env['nochain']}。",
        "只消费 `/api` 契约，API 需求标 `[待后端确认]` 并以 A07 `DIFF-API` 定稿；校验以 A05 ER、角色以 A02、埋点以 A09 为准。",
        "示例只用虚构/脱敏数据；不写真实密钥、令牌、密码或 PII。",
    ]
    forbidden = [
        "禁止把真实密钥、令牌、密码写入前端代码、配置文件或仓库。",
        "禁止未标 `[待后端确认]` 就把推测当既定接口；禁止绕过 A07 的 `DIFF-API` 直接定稿。",
        "禁止跳过 RBAC、校验、四态、可访问性或埋点；禁止引入未声明框架/构建链/测试框架。",
    ]
    concise_tasks = (
        f"1. **`[PAGE]`+`[ROUTE]`** 页面地图（角色×路由×权限×四态，含 {demo}、403/404）；{env['route']}；RBAC 守卫与按钮权限。\n"
        f"2. **`[COMP]`+`[API-REQ]`** {env['tree']}；以 `{ents}` 列 `/api` 资源与操作，逐项标 `[待后端确认]`（字段/错误码/分页/幂等/RBAC），A07 以 `DIFF-API` 定稿；校验对齐 A05 ER；`[TDD-FE]` {env['test']}；可访问性/`[LOG-FE]`/错误边界；骨架 {env['files']}（{env['nochain']}）；不写密钥。"
    )
    concise_output = "`PAGE`/`ROUTE`/`COMP`/`API-REQ`（标 `[待后端确认]`）/`TDD-FE`/`LOG-FE`/可运行骨架与交接摘要。"
    concise_acceptance = [
        f"RBAC、`[待后端确认]`、`/api`、`DIFF-API`、A05 ER、TDD 齐全；骨架可运行且{env['nochain']}；无密钥/PII。",
        f"页面覆盖 {demo} 与四态；`[API-REQ]` 可与 A07 `DIFF-API` 对齐。",
    ]
    concise_constraints = [
        f"技术栈锁定 {env['label']}；{env['nochain']}；只消费 `/api` 且逐项标 `[待后端确认]`。",
        "校验对齐 A05 ER，角色对齐 A02，埋点对齐 A09；示例脱敏，不写密钥。",
    ]
    concise_forbidden = [
        "禁止写入真实密钥/令牌；禁止未标 `[待后端确认]` 就断言接口；禁止跳过 RBAC/校验/四态/埋点。",
    ]
    notes = {
        "SE-HLD": "页面地图、路由/RBAC、组件树/状态与 A02/A04/A05 一致。", "SE-CODING": "API 需求可定稿；校验/四态/错误/可访问性落到文件与规则。", "SE-TEST": "TDD 先失败后通过，覆盖守卫/校验/错误/空态。", "STACK": "与声明栈（{0}）一致，无未声明框架/构建链。".format(env["label"]), "TRACE": "`[API-REQ]` 标 `[待后端确认]`、`[LOG-FE]` 带 traceId。", "SEC": "零密钥、XSS 转义、RBAC 与越权处理明确。",
    }
    concise_notes = {
        "SE-HLD": "页面/路由/组件/状态清晰。",
        "SE-CODING": "`[API-REQ]` 可定稿、校验对齐 ER。",
        "SE-TEST": "TDD 用例覆盖关键路径。",
        "STACK": "栈与构建链一致。",
        "TRACE": "标 `[待后端确认]`、带 traceId。",
        "SEC": "无密钥、RBAC、转义。",
    }
    spec = {
        "role": role, "tasks": tasks, "output": output,
        "acceptance": acceptance, "constraints": constraints, "forbidden": forbidden,
        "concise_tasks": concise_tasks, "concise_output": concise_output,
        "concise_acceptance": concise_acceptance,
        "examples": _fe_example(ctx, env, ri),
        "extended": _fe_extended(ctx, env, ri),
        "rubric_notes": concise_notes if ctx.detail == "concise" else notes,
        "next_note": "A07 逐项确认 `[API-REQ]` 并输出 `DIFF-API`；A09 对齐 `[LOG-FE]`；A10 纳入 `[TDD-FE]`；A11 收录页面地图与 API 清单。",
    }
    if ctx.detail == "concise":
        spec["constraints"] = concise_constraints
        spec["forbidden"] = concise_forbidden
    return compose(ctx, spec)[0]


def _fe_example(ctx: BuildContext, env: dict[str, str], ri: dict[str, str]) -> str:
    p, s = ri["p_slug"], ri["s_slug"]
    rows = [
        f"| `GET /api/{p}?page=1&pageSize=20&keyword=` | 列表（分页/筛选/排序） | 200 `{{items,total,page,pageSize}}`；401/403 | `[待后端确认]` |",
        f"| `GET /api/{p}/{{id}}` | 详情 | 200 单条；404 `NOT_FOUND` | `[待后端确认]` |",
        f"| `POST /api/{s}` | 创建（幂等键 `Idempotency-Key`） | 201；409 `{s.upper().replace('-', '_')}_CONFLICT`；422 `VALIDATION_ERROR` | `[待后端确认]` |",
        f"| `PATCH /api/{s}/{{id}}/status` | 状态流转（RBAC） | 200；403 `FORBIDDEN`；409 `INVALID_STATE` | `[待后端确认]` |",
    ]
    if env.get("label", "").startswith("HTML5"):
        skel = (
            "```text\nweb/index.html\nweb/assets/app.js  web/assets/router.js  web/assets/api.js\n"
            "web/assets/store.js  web/assets/ui.js  web/assets/styles.css\nweb/assets/views/  (列表/详情/表单/登录)\n```"
        )
    else:
        skel = f"```text\n{env['files']}\n```"
    return (
        "**① `[API-REQ]` 示例（节选）**\n\n"
        "| 接口 | 用途 | 成功/错误 | 备注 |\n| --- | --- | --- | --- |\n"
        + "\n".join(rows) + "\n\n"
        "**② `[TDD-FE]` 示例**\n\n"
        "- 未登录访问 `#/" + p + "` → 跳转登录页并保留回跳地址。\n"
        "- 提交空必填项 → 字段下方报错且不发请求；409 冲突 → 顶部提示冲突字段。\n\n"
        "**③ 可运行骨架示例**\n\n" + skel
    )


def _fe_extended(ctx: BuildContext, env: dict[str, str], ri: dict[str, str]) -> list[str]:
    return [
        f"路由与刷新：{env['route']}；直接刷新深链、401 过期与 403 越权均有兜底。",
        f"`[API-REQ]` 覆盖 `{ri['p_cn']}` 列表/详情与 `{ri['s_cn']}` 写操作，标 `[待后端确认]`，字段与错误码能被 A07 直接采纳/修改。",
        "RBAC 用例覆盖角色×路由×按钮；越权返回 403 且不泄露数据。",
        "表单校验逐项对齐 A05 ER（必填/唯一/长度/枚举/外键）；前端规则不覆盖后端结论。",
        "四态与可访问性可验收：键盘走通主流程、focus 可见、对比度达标、错误提示可被读屏识别。",
        "安全：零密钥写入；`innerHTML` 仅用于已净化内容；埋点不含 PII，错误上报带 traceId。",
    ]


# ---------------------------------------------------------------------------
# 栈提示：A07 后端
# ---------------------------------------------------------------------------

def _be_env(ctx: BuildContext) -> dict[str, str]:
    be = stack_key(ctx, "backend") or "fastapi"
    db = db_kind(ctx)
    db_lower = db.lower()
    if "sqlite" in db_lower:
        db_ops = "SQLite：`PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;`、`BEGIN IMMEDIATE`、`EXPLAIN QUERY PLAN` 复核索引"
    elif "postgres" in db_lower:
        db_ops = "PostgreSQL：事务 + 唯一约束/`FOR UPDATE` + `EXPLAIN ANALYZE` 复核索引"
    elif "mysql" in db_lower:
        db_ops = "MySQL：InnoDB 事务 + 唯一索引/`SELECT ... FOR UPDATE` + `EXPLAIN` 复核索引"
    else:
        db_ops = "按声明数据库使用事务、唯一约束与 `EXPLAIN` 复核索引"
    d = domain(ctx)
    pii = "如 `138****8000`" if d == "ai" else "如手机号仅保留首尾"
    if be == "stdlib":
        return {
            "stack": "Python 3.12 标准库（`http.server.ThreadingHTTPServer` + `BaseHTTPRequestHandler` + `sqlite3`），零第三方依赖，不用 Web 框架/ORM/迁移框架",
            "layer": "分层 `app/http/`（路由表 + handler + 统一响应/异常/trace）→ `app/services/`（业务规则、RBAC、事务边界）→ `app/repo/`（参数化 SQL、sqlite3 连接）→ `app/db/`（schema/迁移/连接工厂）；`run.py` 负责参数解析、初始化与 `serve_forever()`",
            "run": "`python run.py` 启动并监听 `127.0.0.1:8787`；健康检查 `GET /api/healthz`",
            "test": "`python -m unittest discover -s tests -v`；接口测试用 `http.client` 拉起临时端口 + 临时 SQLite 文件",
            "cfg": "读环境变量/`config.json`（`PORT`、`DB_PATH`、`APP_ENV`）；模型 API Key 只从环境变量或凭据表密文读取",
            "err": "统一定义 `AppError(code, message, status, details)`；handler 外层统一捕获并输出 `{code,message,data,traceId}`；未捕获异常记 error 日志并返回 `INTERNAL_ERROR`",
            "trace": "入口生成/透传 `X-Trace-Id`，写入响应头、结构化日志与错误体；`do_GET/do_POST/do_PUT/do_PATCH/do_DELETE` 共用包装",
            "lock": "`BEGIN IMMEDIATE` 写事务 + `UNIQUE` 幂等键 + 乐观版本号；状态流转在事务内校验，冲突回滚并返回 409",
            "files": "`run.py`、`app/db/{schema.sql,migrate.py,conn.py}`、`app/http/{router.py,handlers.py,errors.py,trace.py}`、`app/services/`、`app/repo/`、`migrations/`",
            "dbs": "SQLite：`PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;`、`BEGIN IMMEDIATE`、`EXPLAIN QUERY PLAN` 复核索引",
        }
    if be == "spring":
        return {
            "stack": f"Java 17 + Spring Boot 3 + MyBatis-Plus / Spring Data JPA + {db}",
            "layer": "`controller/` → `service/` → `mapper/`（repository）→ `entity/` + `dto/`；`config/`、`exception/`、`filter/`",
            "run": "`mvn spring-boot:run` 启动；健康检查 `GET /api/healthz`",
            "test": "`mvn test`；MockMvc + 事务回滚；并发用唯一索引/`SELECT ... FOR UPDATE`",
            "cfg": "`application.yml` + 环境变量（`DB_URL`、`DB_USER`、`DB_PASSWORD`、`MODEL_KEY`）；密钥不入库明文",
            "err": "`@RestControllerAdvice` + `BusinessException`，统一输出 `{code,message,data,traceId}`",
            "trace": "`OncePerRequestFilter` 生成/透传 `X-Trace-Id`，写入 MDC 与日志",
            "lock": "`@Transactional` + `SELECT ... FOR UPDATE` / 唯一索引 / 乐观锁 `version`",
            "files": "`src/main/java/.../{controller,service,mapper,entity,dto,config,exception,filter}/`、`src/main/resources/{application.yml,db/migration/}`、`src/test/`",
            "dbs": db_ops,
        }
    if be == "express":
        return {
            "stack": f"Node.js + Express + 现有 ORM/驱动 + {db}",
            "layer": "`routes/` → `controllers/` → `services/` → `repositories/`；`middlewares/` 放鉴权、trace、异常；`config/` 放配置",
            "run": "`npm run dev` / `npm start`；健康检查 `GET /api/healthz`",
            "test": "`npm test`；supertest 接口测试 + 临时测试库",
            "cfg": "环境变量 + `.env`（不提交）；密钥只从环境读取",
            "err": "`AppError` + 统一错误中间件，输出 `{code,message,data,traceId}`",
            "trace": "中间件生成/透传 `X-Trace-Id`，写入日志与响应头",
            "lock": "事务 + 唯一约束/`SELECT ... FOR UPDATE`/乐观锁",
            "files": "`src/{routes,controllers,services,repositories,middlewares,config}/`、`migrations/`、`tests/`",
            "dbs": db_ops,
        }
    return {
        "stack": f"Python 3.11+ + FastAPI + SQLAlchemy 2.0 + Pydantic v2 + {db}",
        "layer": "`app/main.py` → `app/api/` 路由（依赖注入）→ `app/services/` → `app/repositories/` → `app/models/` + `app/schemas/`；`app/core/` 放配置/异常/trace",
        "run": "`uvicorn app.main:app --reload` 启动；健康检查 `GET /api/healthz`",
        "test": "`pytest -q`；`TestClient` + 事务回滚/临时 schema；并发用唯一约束/行锁测试",
        "cfg": "`pydantic-settings` 读环境变量/`.env`（不提交）；数据库连接串与密钥来自环境",
        "err": "`AppError` + `HTTPException` + 全局异常处理器，输出 `{code,message,data,traceId}`",
        "trace": "中间件生成 `traceId`，写入响应头与日志；`request.state.trace_id` 贯穿调用",
        "lock": "`SELECT ... FOR UPDATE` / `UNIQUE` 约束 / 乐观锁 `version`；事务边界在 service",
        "files": "`app/main.py`、`app/api/`、`app/services/`、`app/repositories/`、`app/models/`、`app/schemas/`、`app/core/`、`migrations/`、`tests/`",
        "dbs": db_ops,
    }


def _be_events(ctx: BuildContext) -> str:
    d = domain(ctx)
    ri = res_info(ctx)
    if d == "ai":
        return "模型调用、评测运行、凭据生命周期、缺陷单与反馈、跨项目访问、真实账号操作"
    if d == "ecom":
        return f"`{ri['p_cn']}` 发布/上下架、`{ri['s_cn']}` 创建与状态流转、支付结果、评价"
    if d == "booking":
        return f"`{ri['p_cn']}` 维护、`{ri['s_cn']}` 申请/审批/取消、归还、报修"
    return f"`{ri['p_cn']}` 与 `{ri['s_cn']}` 的创建、状态流转、导出"


def _be_pii(ctx: BuildContext) -> str:
    return "如 `138****8000`" if domain(ctx) == "ai" else "如手机号仅保留首尾"


def build_backend(ctx: BuildContext) -> str:
    name = project_name(ctx)
    ri = res_info(ctx)
    h = _be_env(ctx)
    db = db_kind(ctx)
    deploy = deploy_brief(ctx)
    ents = "、".join(_ent_names(ctx)) or ri["pair"]
    roles = role_phrase(ctx)
    mods = module_phrase(ctx) or f"{ri['p_cn']}/{ri['s_cn']}"
    pii = _be_pii(ctx)
    ai = domain(ctx) == "ai"
    cred = "；模型凭据只写不读，响应只回 keyId 与末四位" if ai else ""
    no_key_test = "与无 Key 的 `NO_PROVIDER_KEY` 降级" if ai else ""
    role = (
        f"你是后端架构师（A07），为「{name}」定稿契约与 `DIFF-API`、分层、事务、鉴权/RBAC、异常与 TDD，并承接 A06 的 API 需求。"
        f"栈：{h['stack']}；数据库：{db}；部署：{deploy}。密钥安全优先：不写明文密钥，不返回内部错误。"
    )
    tasks = (
        f"1. **`[DIFF-API]`** 逐项核对 A06 `[API-REQ]`（含 `[待后端确认]`），输出 **DIFF-API** 表（A06 项、采纳/修改/新增、理由与影响）；修改项写清字段/路径变化；定稿为唯一契约交 A08/A09/A11。\n"
        f"2. **REST/OpenAPI**：按实体 `{ents}` 出资源、方法、`/api/...`、请求/响应 schema、状态码与示例；统一响应 `{{code,message,data,traceId}}`、错误码表（400/401/403/404/409/422/429/500）、**列表统一分页 `data.{{list,total,page,pageSize}}`；成绩列表/详情响应须含 `player`/`opponent`（registrationId、registrationNo、realNameMasked、collegeName）供 A06 展示**、分页/筛选/排序白名单、`Idempotency-Key`、OpenAPI 3.1 片段（`docs/openapi.yaml`）。\n"
        f"3. **鉴权/RBAC**：登录/会话（HttpOnly Cookie+CSRF 或 Bearer）、角色（{roles}，以 A02 权限/用例为准）→权限矩阵；资源归属/非本人或非负责赛事越权 403；401；敏感操作审计{cred}。\n"
        f"4. **分层与目录**：{h['layer']}；handler 不写 SQL，service 管规则/事务，repo 管 SQL；目录含 {h['files']}；依赖单向。\n"
        f"5. **事务对齐 A05**：表/字段/约束/索引与 ER 一致；一用例一事务；并发 {h['lock']}；{h['dbs']}；约束落 DB；迁移交 A08。\n"
        f"6. **异常与校验**：{h['err']}；入参（类型/长度/枚举/外键）、409、422；错误码集中并入契约；不返回堆栈/SQL。\n"
        f"7. **TDD**：先失败测试；{h['test']}；覆盖正常/边界/并发/权限/幂等/错误码/回滚{no_key_test}；≥8 条用例与文件。\n"
        f"8. **traceId 日志与安全**：{h['trace']}；字段 traceId/requestId/service/module/errorCode/durationMs；不记密码/令牌/API Key/完整 PII（{pii}）；请求脱敏。\n"
        f"9. **可运行骨架**：{h['run']}；按第 4 项的目录给入口、路由、异常/trace、service、repo、schema/迁移与配置；最小闭环=登录→核心业务主流程（{mods} 中的创建/查询/状态流转）跑通；密钥不入代码/仓库/响应。"
    )
    output = (
        "- `DIFF-API` 裁决表；`API` 契约（路径/字段/错误码/分页/幂等/鉴权 + OpenAPI 片段）。\n"
        "- `AUTH` 登录态/RBAC/归属；`LAYER` 分层；`TX` 事务/并发/迁移；`TDD-BE`；`LOG-BE` traceId；可运行骨架与交接摘要。"
    )
    acceptance = [
        "`DIFF-API` 逐项响应 A06 `[API-REQ]`（采纳/修改/新增 + 理由），修改项与 OpenAPI/错误码一致。",
        f"契约覆盖第 2 节全部实体资源与操作，含 `/api` 路径、统一响应、错误码、分页/幂等/RBAC、示例与 OpenAPI 片段。",
        f"鉴权/RBAC 含登录态、权限矩阵、资源归属与越权访问 403、敏感操作审计{cred}。",
        f"分层、事务边界、并发（{db}）与 A05 一致；异常统一、traceId 贯穿；TDD ≥8 条且先失败后通过（{h['test']}）{no_key_test}。",
        f"骨架可运行（{h['run']}）；无明文密钥，完整 PII 不进日志/响应/错误（{pii}）。",
    ]
    constraints = [
        f"技术栈锁定：{h['stack']}；数据库 {db}；不引入未声明依赖。",
        "以 A06 `[API-REQ]` 为输入并逐项在 `DIFF-API` 表态；不静默改契约；对齐 A05/A09/A08。",
        f"密钥只从环境变量/密文凭据读取，不写代码/仓库/响应/日志；PII 仅脱敏展示（{pii}）；示例脱敏。",
    ]
    forbidden = [
        "禁止把密钥、API Key、令牌明文写入代码、仓库、日志、响应或错误堆栈。",
        "禁止跳过 A06 的 API 需求或静默改契约；禁止向客户端返回内部堆栈、SQL 或完整 PII。",
        "禁止绕过事务/幂等/鉴权与资源归属校验；禁止引入未声明框架或依赖。",
    ]
    concise_tasks = (
        f"1. **`[DIFF-API]`** 逐项承接 A06 `[API-REQ]`（采纳/修改/新增 + 理由）；按 `{ents}` 出 `/api` 资源、方法、字段、错误码、分页、幂等、RBAC 与 OpenAPI 片段。\n"
        f"2. **分层/事务/鉴权**：{h['layer']}；事务 {h['lock']} 对齐 A05；统一异常 `{{code,message,data,traceId}}`；{h['trace']}；登录态、角色矩阵、资源归属 403{cred}。\n"
        f"3. **TDD 与骨架**：{h['test']}（并发/权限/幂等/回滚{no_key_test}）；{h['run']}，给入口与 {h['files']} 骨架；密钥与 PII（{pii}）不进日志/响应。"
    )
    concise_output = "`DIFF-API` 表、契约/OpenAPI 摘要、RBAC 矩阵、分层目录、事务/异常/traceId 方案、TDD 用例、可运行骨架与交接摘要。"
    concise_acceptance = [
        "`DIFF-API` 承接 A06 且与契约一致；`/api` 路径/字段/错误码/分页/幂等/RBAC 齐全；事务并发的 A05 一致。",
        f"TDD 覆盖并发/权限/回滚；骨架可运行（{h['run']}）；无明文密钥，PII 脱敏（{pii}）。",
    ]
    concise_constraints = [
        f"技术栈锁定 {h['stack']}；数据库 {db}；不引入未声明依赖；契约以定稿 OpenAPI 为准。",
        "事务/迁移对齐 A05；日志对齐 A09；密钥只从环境读取；示例脱敏。",
    ]
    concise_forbidden = [
        "禁止明文密钥/API Key 入库、进日志或响应；禁止返回内部堆栈/SQL/完整 PII；禁止绕过事务/幂等/RBAC。",
    ]
    notes = {
        "SE-HLD": "分层/事务/并发与 A05 一致。", "SE-DLD": "契约/错误码/分页/幂等/鉴权可落地；`DIFF-API` 有理由。", "SE-CODING": "骨架/异常/traceId/密钥/校验具体到文件。", "SE-TEST": "TDD 先失败后通过，覆盖并发/权限/幂等/回滚/无 Key。", "STACK": "与声明栈（{0}）一致，无未声明框架/ORM。".format(h["stack"]), "TRACE": "`DIFF-API` 承接 A06；traceId/错误码/日志贯穿。", "SEC": "RBAC/资源归属、密钥只写不读、PII 脱敏、注入防护明确。",
    }
    concise_notes = {
        "SE-HLD": "分层/事务/并发清晰。",
        "SE-DLD": "契约可落地、DIFF-API 有理由。",
        "SE-CODING": "骨架/异常/密钥安全具体。",
        "SE-TEST": "TDD 覆盖并发/权限/回滚。",
        "STACK": "栈与依赖声明一致。",
        "TRACE": "DIFF-API + traceId 贯穿。",
        "SEC": "RBAC/密钥/PII 防护到位。",
    }
    spec = {
        "role": role, "tasks": tasks, "output": output,
        "acceptance": acceptance, "constraints": constraints, "forbidden": forbidden,
        "concise_tasks": concise_tasks, "concise_output": concise_output,
        "concise_acceptance": concise_acceptance,
        "examples": _be_example(ctx, h, ri),
        "extended": _be_extended(ctx, h, ri),
        "rubric_notes": concise_notes if ctx.detail == "concise" else notes,
        "next_note": "A08 依据契约与迁移安排发布/回滚；A09 对齐 traceId/日志字段；A10 纳入鉴权、密钥与测试；A11 收录 `DIFF-API`、OpenAPI 与测试证据。",
    }
    if ctx.detail == "concise":
        spec["constraints"] = concise_constraints
        spec["forbidden"] = concise_forbidden
    return compose(ctx, spec)[0]


def _be_example(ctx: BuildContext, h: dict[str, str], ri: dict[str, str]) -> str:
    p, s = ri["p_slug"], ri["s_slug"]
    diff_rows = [
        f"| A06 `GET /api/{p}` 列表 | 采纳 | 补 `pageSize` 上限 100 与排序白名单 |",
        f"| A06 `POST /api/{s}` 创建 | 修改 | 增加 `Idempotency-Key` 头；冲突返回 409 |",
        f"| 新增 `PATCH /api/{s}/{{id}}/status` | 新增 | 状态流转需 RBAC 与事务校验 |",
    ]
    body = "{\n  \"code\": 0,\n  \"message\": \"ok\",\n  \"data\": {\"items\": [], \"total\": 0, \"page\": 1, \"pageSize\": 20},\n  \"traceId\": \"9f2c4a7b1e6d\"\n}"
    err = "{\n  \"code\": \"INVALID_STATE\",\n  \"message\": \"当前状态不允许该操作\",\n  \"data\": null,\n  \"traceId\": \"9f2c4a7b1e6d\"\n}"
    return (
        "**① `DIFF-API` 示例**\n\n| A06 需求 | 裁决 | 理由/影响 |\n| --- | --- | --- |\n"
        + "\n".join(diff_rows) + "\n\n"
        f"**② 契约与响应示例**\n\n`GET /api/{p}?page=1&pageSize=20` →\n\n```json\n{body}\n```\n\n"
        f"`PATCH /api/{s}/{{id}}/status` 冲突 → 409：\n\n```json\n{err}\n```\n\n"
        f"**③ 启动与骨架**：{h['run']}；测试：{h['test']}。"
    )


def _be_extended(ctx: BuildContext, h: dict[str, str], ri: dict[str, str]) -> list[str]:
    return [
        "`DIFF-API` 覆盖 A06 全部条目（含 `[待后端确认]`），采纳/修改/新增理由具体，修改项与 OpenAPI 一致。",
        "契约可直接实现与测试：字段类型/必填/枚举、错误码、分页、幂等键、鉴权、示例齐全，无未定义行为。",
        "权限矩阵覆盖角色×资源×操作；资源归属与越权访问返回 403 并有对应用例。",
        f"事务/并发/约束与 A05 一致（{db_kind(ctx)} 的锁/唯一约束/事务用法正确），迁移脚本可回滚。",
        "凭据只写不读：响应/日志/错误/审计均无明文；未配置凭据时返回明确错误码，不伪造成功。",
        f"骨架按 `{h['run']}` 可启动并跑通最小闭环（登录→{ri['p_cn']} 列表→{ri['s_cn']} 写操作）。",
    ]


# ---------------------------------------------------------------------------
# A08 版本与发布
# ---------------------------------------------------------------------------

def _app_version(ctx: BuildContext) -> str:
    """被开发项目自身的版本基线，不再误用工坊应用版本（3.1.0）。"""
    ver = clean_text(ctx.project.get("app_version") or "")
    return ver or "0.1.0"


def _team_size(ctx: BuildContext) -> int:
    try:
        return max(1, int(float(str(ctx.project.get("team_size") or 1))))
    except Exception:
        return 1


def _team_mode(ctx: BuildContext) -> dict[str, str]:
    n = _team_size(ctx)
    if n <= 1:
        return {
            "label": "1 人独立开发（作者自检 + 自审 PR 记录，无独立评审人）",
            "review": "合并前作者自检 + 自审 PR 记录（不设独立评审人）",
            "review_short": "1 人团队：作者自检 + 自审 PR 记录，无独立评审人",
            "evidence": "作者自检与自审记录",
            "constraint": "1 人独立开发：作者自检 + 自审 PR 记录即可合并，无独立评审人/评审签字",
        }
    if n <= 4:
        return {
            "label": f"{n} 人小团队（轻量 PR 评审）",
            "review": "PR 评审 + 测试/冒烟通过（评审人 ≥1）",
            "review_short": "小团队：1 人评审 + 作者自检",
            "evidence": "评审记录与签字",
            "constraint": "小团队约束：1 人评审 + 作者自检即可合并；不引入重型发布工具或额外审批链",
        }
    return {
        "label": f"{n} 人团队（PR 评审 + 关键变更双人复核）",
        "review": "PR 评审 + 关键变更双人复核 + 测试/冒烟通过",
        "review_short": "团队：PR 评审 + 关键变更双人复核",
        "evidence": "评审记录与签字",
        "constraint": "团队约束：PR 评审 + 关键变更双人复核；不引入未声明发布工具",
    }


def _release(ctx: BuildContext) -> dict[str, str]:
    ver = _app_version(ctx)
    role_dir = clean_text(ctx.project.get("deployment")) or "local"
    try:
        major, minor, patch = (int(x) for x in ver.split(".")[:3])
    except Exception:
        major, minor, patch = 0, 1, 0
    next_feat = f"{major}.{minor + 1}.0"
    next_fix = f"{major}.{minor}.{patch + 1}"
    next_major = f"{major + 1}.0.0"
    ri = res_info(ctx)
    raw = stack_raw(ctx, "deployment")
    be = stack_key(ctx, "backend")
    db_slug = stack_raw(ctx, "database")
    db_short = {"mysql": "MySQL 8", "postgres": "PostgreSQL 16", "sqlite": "SQLite 3"}.get(db_slug, db_kind(ctx))
    if raw == "local":
        if be == "spring":
            deploy = "本地单机进程（`mvn spring-boot:run` 或 `java -jar target/*.jar`，默认 `127.0.0.1:8080`；前端 `npm run build` 后由后端托管或本机静态服务）"
            release_step = "本机执行 `mvn test` 与 `npm run build` → 合并 `main` → 打 tag → 重启后端进程（`java -jar` 或 `mvn spring-boot:run`）→ 检查 `/api/healthz`、登录与核心页面 → 部署前端 dist"
            rollback = f"`git revert` 或切回上一 tag → 重启后端进程 → 用发布前备份恢复 {db_short} 库并执行迁移 down → 回退前端 dist 并验证页面"
        elif be == "fastapi":
            deploy = "本地单机进程（`uvicorn app.main:app --host 127.0.0.1 --port 8000`；前端 `npm run build` 后由后端或本机静态服务托管）"
            release_step = "本机执行 `pytest` 与 `npm run build` → 合并 `main` → 打 tag → 重启 `uvicorn` 进程 → 检查 `/api/healthz`、登录与核心页面 → 部署前端 dist"
            rollback = f"`git revert` 或切回上一 tag → 重启 `uvicorn` → 用发布前备份恢复 {db_short} 库并执行迁移 down → 回退前端 dist 并验证页面"
        elif be == "flask":
            deploy = "本地单机进程（`flask run --host 127.0.0.1`；前端 `npm run build` 后由后端或本机静态服务托管）"
            release_step = "本机执行 `pytest` 与 `npm run build` → 合并 `main` → 打 tag → 重启 Flask 进程 → 检查 `/api/healthz`、登录与核心页面 → 部署前端 dist"
            rollback = f"`git revert` 或切回上一 tag → 重启 Flask → 用发布前备份恢复 {db_short} 库并执行迁移 down → 回退前端 dist 并验证页面"
        elif be == "express":
            deploy = "本地单机进程（`node server.js`，默认 `127.0.0.1:3000`；前端 `npm run build` 后由后端托管或本机静态服务）"
            release_step = "本机执行 `npm test` 与 `npm run build` → 合并 `main` → 打 tag → 重启 `node` 进程 → 检查 `/api/healthz`、登录与核心页面 → 部署前端 dist"
            rollback = f"`git revert` 或切回上一 tag → 重启 `node` 进程 → 用发布前备份恢复 {db_short} 库并执行迁移 down → 回退前端 dist 并验证页面"
        else:
            deploy = "本地单机进程（`python run.py`，`127.0.0.1:8787`）"
            release_step = "在单机/本机执行测试与冒烟 → 合并 `main` → 打 tag → 重启 `python run.py` 进程（或系统服务）"
            rollback = "`git revert` 或切回上一 tag → 重启 `python run.py` → 用发布前备份恢复 SQLite 库并执行迁移 down"
        artifact = f"源码 tag + `CHANGELOG.md` + 发布前 {db_short} 备份 + 测试/构建/冒烟输出记录"
        branch_extra = "无需长期 `develop`/`release` 分支；发布以 `main` 上的 tag 为准"
    elif raw == "docker":
        deploy = "Docker Compose 单机编排"
        release_step = "执行测试与冒烟 → 合并 `main` → 打 tag → `docker compose build` → `docker compose up -d` → 健康检查"
        rollback = "`git revert`/切回上一 tag → `docker compose up -d --build` → 用备份恢复数据库并执行迁移 down"
        artifact = "源码 tag + `CHANGELOG.md` + 镜像/构建记录 + 数据库备份"
        branch_extra = "发布分支 `release/v{0}` 可选，合并后打 tag".format(next_feat)
    elif raw == "server":
        deploy = "Linux 单机（systemd 托管 + Nginx 反代）"
        release_step = "执行测试与冒烟 → 合并 `main` → 打 tag → `systemctl restart` 应用服务 → 检查 `/api/healthz` 与日志"
        rollback = "`git revert`/切回上一 tag → `systemctl restart` → 恢复数据库备份并执行迁移 down → 验证健康检查"
        artifact = "源码 tag + `CHANGELOG.md` + 数据库备份 + 服务重启/健康检查记录"
        branch_extra = "发布分支 `release/v{0}` 可选，合并后打 tag".format(next_feat)
    else:
        deploy = "云主机/托管平台"
        release_step = "执行测试与冒烟 → 合并 `main` → 打 tag → 按平台发布/滚动更新 → 健康检查与日志观察"
        rollback = "`git revert`/切回上一 tag → 回滚发布版本 → 恢复数据库备份并执行迁移 down"
        artifact = "源码 tag + `CHANGELOG.md` + 发布记录 + 数据库备份"
        branch_extra = "发布分支 `release/v{0}` 可选，合并后打 tag".format(next_feat)
    tests = test_cmd(ctx)
    if raw == "local" and stack_key(ctx, "backend") == "stdlib":
        tests = f"{tests} + 现有 55 项 E2E（`node tests/_v31_e2e.js`）"
    return {
        "ver": ver, "next_feat": next_feat, "next_fix": next_fix, "next_major": next_major,
        "deploy": deploy, "release_step": release_step, "rollback": rollback, "artifact": artifact,
        "branch_extra": branch_extra, "tests": tests, "p_cn": ri["p_cn"], "s_cn": ri["s_cn"],
    }


def _version_example(ctx: BuildContext) -> str:
    r = _release(ctx)
    team = _team_mode(ctx)
    return (
        f"**① 分支与保护规则（示例）**\n\n"
        f"| 分支 | 来源 → 合并目标 | 保护规则 | 生命周期 |\n| --- | --- | --- | --- |\n"
        f"| `main` | — | 禁止直推；{team['review']} + 线性历史；只接受短分支合并 | 长期 |\n"
        f"| `feature/{res_info(ctx)['s_single']}-<简述>` | `main` → `main` | 需 PR、本地测试/冒烟检查、{team['review_short']}；squash 合并 | ≤3 天 |\n"
        f"| `fix/<简述>` | `main` → `main` | 同 feature；补回归用例 | ≤1 天 |\n"
        f"| `hotfix/v{r['next_fix']}` | `main` → `main` | 仅线上缺陷；事后补{team['evidence']}与复盘 | 发布后即删 |\n\n"
        f"**② Commit / PR / CHANGELOG 示例**\n\n"
        f"- Commit：`feat({res_info(ctx)['s_single']}): 支持按 {r['p_cn']} 筛选`；`fix(eval): 修复无凭据时误报通过`。\n"
        f"- PR：标题 + 关联需求/评分点 + 变更点 + 测试证据 + 回滚方式 + 截图/日志；{team['evidence']}。\n"
        f"- `CHANGELOG.md`：`## [{r['next_feat']}] - 发布日` / `### Added` … / `### Fixed` … / `### Migration` …。\n\n"
        f"**③ 发布与回滚（示例）**\n\n"
        f"- 发布：{r['release_step']}；版本号从 `{r['ver']}` 按 SemVer 升级：特性 `{r['next_feat']}`、修复 `{r['next_fix']}`、破坏性 `{r['next_major']}`。\n"
        f"- 回滚：{r['rollback']}。\n"
        f"- 证据：`git tag v{r['next_feat']}`、PR 链接、`CHANGELOG.md`、测试输出、回滚演练记录。"
    )


def _version_extended(ctx: BuildContext) -> list[str]:
    r = _release(ctx)
    team = _team_mode(ctx)
    return [
        f"版本号与 `CHANGELOG` 一致，且从当前应用版本 `{r['ver']}` 出发符合 SemVer；不出现与当前版本冲突的旧版本号。",
        f"分支模型适配「{team['label']}」：`main` 受保护、短分支生命周期明确，不假设不存在的外部发布设施。",
        "发布步骤只使用本项目真实部署方式与命令；发布前有测试、冒烟与数据库备份，健康检查有明确 URL。",
        "回滚 Runbook 含代码回滚、数据恢复、迁移 down、验证与通知；热修有独立路径与事后复盘。",
        "迁移/日志/接口/文档同步清单逐项可核对；DB 迁移有备份与回滚验证，不重置/覆盖既有项目或演示数据。",
        f"课程证据齐全：提交记录、PR 描述、tag、CHANGELOG、回滚演练与{team['evidence']}。",
    ]


def build_version(ctx: BuildContext) -> str:
    name = project_name(ctx)
    r = _release(ctx)
    team = _team_mode(ctx)
    be = stack_key(ctx, "backend")
    deploy = r["deploy"]
    scope = phrase(project_scope(ctx), "核心范围")
    role = (
        f"你是版本与发布工程师（A08），为「{name}」建立适配「{team['label']}」的 Git 分支模型、发布与回滚流程。"
        f"当前应用版本 `{r['ver']}`（项目起始版本，若已有版本基线以项目档案为准）；真实部署：{deploy}。"
        "只写可执行、可验证的流程；不以假设的外部发布设施替代真实发布方式。"
    )
    tasks = (
        f"1. **分支模型 `[BRANCH]`**：`main` 受保护（禁止直推、{team['review']}、线性历史）；短生命周期 `feature/*`、`fix/*`、`hotfix/*`；{r['branch_extra']}；给合并/删除/冲突处理规则，适配「{team['label']}」。\n"
        f"2. **Commit 与 PR 规范 `[COMMIT]`**：Conventional Commits（`feat/fix/docs/refactor/test/chore` + scope 用实体 slug）；PR 模板含关联需求/评分点、变更点、测试证据、影响面、回滚方式、{team['evidence']}；{team['review_short']}。\n"
        f"3. **SemVer 与 CHANGELOG `[REL]`**：从当前 `{r['ver']}` 起：特性 `{r['next_feat']}`、修复 `{r['next_fix']}`、破坏性 `{r['next_major']}`；KEEP A CHANGELOG 格式含 Added/Changed/Fixed/Migration/Evidence；版本号在 `CHANGELOG`、tag、健康检查/关于页三处一致。\n"
        f"4. **发布流程**：{r['release_step']}；发布前检查：测试 `{r['tests']}`、迁移脚本、备份、日志字段/告警同步、文档同步；发布后检查 `/api/healthz`、关键路径、错误率与日志。\n"
        f"5. **回滚与热修 Runbook `[ROLLBACK]`**：{r['rollback']}；给出触发条件（错误率/P95/数据错误/门禁失败）、决策人、15 分钟内回滚目标、热修流程（`hotfix/v{r['next_fix']}` → {team['review_short']} → 发布 → 复盘）；禁止无备份回滚与直接改库。\n"
        f"6. **迁移与同步清单 `[SYNC]`**：数据库迁移（A05 脚本，备份→执行→验证→回滚）、日志/埋点（A09 字段/告警）、接口（A06/A07 契约）、文档（A11）、配置/密钥、课程证据；逐项写“负责产物、检查命令、失败处理”。\n"
        f"7. **课程证据**：提交记录、PR、tag（`v{r['next_feat']}`）、`CHANGELOG`、发布/回滚演练记录、{team['evidence']}；与 A05（迁移）和 A09（日志/告警）联动，变更触发与回滚由 A12 记录。"
    )
    output = (
        "- `BRANCH`：分支表（分支、来源/合并目标、保护规则、生命周期）+ 合并/回滚规则。\n"
        "- `COMMIT`：Commit 类型/scope 约定 + PR 模板 + 评审清单。\n"
        "- `REL`：SemVer 规则、版本号方案、`CHANGELOG` 模板与发布步骤（含发布前/后检查）。\n"
        "- `ROLLBACK`：回滚 Runbook（触发、步骤、数据恢复、验证、通知）+ 热修流程。\n"
        "- `SYNC`：迁移/日志埋点/接口/文档/配置/证据同步清单（表格）。\n"
        "- 证据清单：提交、PR、tag、CHANGELOG、演练记录。"
    )
    acceptance = [
        f"分支模型适配「{team['label']}」且 `main` 保护规则可执行；分支命名与 `{res_info(ctx)['s_single']}` 等实体对应，生命周期明确。",
        f"SemVer 与 `CHANGELOG` 从当前 `{r['ver']}` 正确推演（`{r['next_feat']}`/`{r['next_fix']}`/`{r['next_major']}`），版本号三处一致。",
        f"发布流程只使用真实部署方式：{deploy}；发布前测试/备份/迁移/同步检查，发布后健康检查与观察齐全。",
        f"回滚 Runbook 含代码、数据、迁移、验证与通知；热修流程独立；回滚演练有可复现命令与证据。",
        f"`[SYNC]` 清单与 A05 迁移、A09 日志/告警、A06/A07 接口、A11 文档逐项对应；含课程证据（提交/PR/tag）。",
        "流程不含不可执行的假设步骤；不重置/覆盖既有项目或演示数据。",
    ]
    constraints = [
        f"版本基线 `{r['ver']}`，SemVer 2.0；`CHANGELOG`、tag、关于页三处一致；当前部署 {deploy}，命令必须真实可执行。",
        "不写死不存在的外部发布设施；不重置/覆盖既有项目或演示数据；迁移前必须备份并保留 down 脚本。",
        f"{team['constraint']}；变更须关联 PR/变更单。",
        "日志/埋点同步对齐 A09；表结构/迁移对齐 A05；文档同步对齐 A11；示例只用脱敏数据。",
    ]
    forbidden = [
        "禁止假设不存在的外部发布设施或云端发布能力；禁止把发布写成只打 tag 无验证。",
        "禁止无备份迁移、无回滚方案、`force push` 受保护分支、直接改库或重置既有项目/演示数据。",
        "禁止版本号与当前版本冲突（如沿用旧主版本号）或 `CHANGELOG`/tag/健康检查不一致。",
    ]
    concise_tasks = (
        f"1. **`[BRANCH]`** `main` 保护 + 短分支 `feature/fix/hotfix`（{r['branch_extra']}）；**`[COMMIT]`** Conventional Commits + PR 模板（关联需求/测试/回滚/{team['evidence']}）。\n"
        f"2. **`[REL]`** 从 `{r['ver']}` 起按 SemVer：特性 `{r['next_feat']}`/修复 `{r['next_fix']}`/破坏性 `{r['next_major']}`；`CHANGELOG` 含 Added/Fixed/Migration/Evidence；发布：{r['release_step']}。\n"
        f"3. **`[ROLLBACK]`** {r['rollback']}；含触发条件、热修 `hotfix/v{r['next_fix']}` 与演练；**`[SYNC]`** 迁移（A05）/日志告警（A09）/接口（A06/A07）/文档（A11）/配置/证据；证据：提交、PR、tag `v{r['next_feat']}`。"
    )
    concise_output = (
        "`BRANCH` 分支表、`COMMIT` 规范+PR 模板、`REL` SemVer/CHANGELOG/发布步骤、`ROLLBACK` 回滚+热修 Runbook、`SYNC` 同步清单、课程证据清单；文末交接摘要。"
    )
    concise_acceptance = [
        f"分支/PR/SemVer/CHANGELOG 与当前 `{r['ver']}` 一致；发布与回滚命令符合真实部署（{deploy}），不假设外部发布设施。",
        "`[SYNC]` 与 A05/A09/A06/A07/A11 对应；回滚含数据恢复与演练；证据含提交/PR/tag；无真实密钥/PII。",
    ]
    concise_constraints = [
        f"版本基线 `{r['ver']}`；`main` 禁直推；部署 {deploy}；不写死外部发布设施；迁移前备份、可回滚。",
        f"{team['review_short']}；A12 变更关联 PR；不重置既有项目或演示数据；示例脱敏。",
    ]
    concise_forbidden = [
        "禁止假设不存在的外部发布设施或云端发布；禁止只打 tag 无验证。",
        "禁止无备份迁移、force push 受保护分支、重置既有项目或演示数据；禁止版本号与当前版本冲突。",
    ]
    notes = {
        "SE-MAINT": "分支/PR/CHANGELOG/回滚可维护、可执行，证据链完整。",
        "PM-CHANGE": "变更与发布/回滚/热修流程衔接，`main` 保护与评审可审计。",
        "PM-INTEGRATION": "`[SYNC]` 与 A05/A06/A07/A09/A11 联动，迁移与日志同步不漏项。",
        "CHANGE": "发布/回滚/热修步骤具体到命令与触发条件；变更由 A12 记录。",
        "TRACE": "tag、CHANGELOG、PR、证据、健康检查可相互追溯。",
    }
    concise_notes = {
        "SE-MAINT": "分支/发布/回滚可执行。",
        "PM-CHANGE": "变更与发布衔接。",
        "PM-INTEGRATION": "同步清单完整。",
        "CHANGE": "回滚步骤与触发明确。",
        "TRACE": "版本/证据可追溯。",
    }
    spec = {
        "role": role, "tasks": tasks, "output": output,
        "acceptance": acceptance, "constraints": constraints, "forbidden": forbidden,
        "concise_tasks": concise_tasks, "concise_output": concise_output,
        "concise_acceptance": concise_acceptance,
        "examples": _version_example(ctx), "extended": _version_extended(ctx),
        "rubric_notes": concise_notes if ctx.detail == "concise" else notes,
        "next_note": "A09 按 `[SYNC]` 更新埋点/告警；A10/A11 引用发布、回滚与演练证据；A12 变更时按本节流程发起重生成、发布与回滚。",
    }
    if ctx.detail == "concise":
        spec["constraints"] = concise_constraints
        spec["forbidden"] = concise_forbidden
    return compose(ctx, spec)[0]


# ---------------------------------------------------------------------------
# A09 日志与可观测性
# ---------------------------------------------------------------------------

def _log_ctx(ctx: BuildContext) -> dict[str, str]:
    d = domain(ctx)
    ri = res_info(ctx)
    api_svc, web_svc = service_names(ctx)
    if d == "ai":
        return {
            "events": "模型调用（provider/model/promptVersion/tokens/duration/status，不含 API Key 与完整提示词）、凭据生命周期（新增/轮换/删除：keyId/指纹/操作者，不含明文）、评测运行与门禁（EvalRun/通过率/失败样本/评分项；重置仅影响隔离库）、跨项目访问（放行/拒绝）、真实账号（登录/登出/失败/角色变更/导出）、无 Key 降级（`NO_PROVIDER_KEY`，不伪造成功）",
            "pii": "如 `138****8000`、`lin*@example.edu.cn`",
            "slow": "SQLite 语句 >200ms（`EXPLAIN QUERY PLAN` 复核索引）；模型调用/评测超时与重试耗时单列",
            "audit": "模型调用、凭据变更、评测创建/取消/重置、跨项目访问、真实账号登录与导出、无 Key 降级；均含 traceId、操作者、对象、结果",
            "alerts": "模型调用失败率 >10%（5 分钟）、评测门禁失败或通过率骤降、无 Key 降级次数、跨项目拒绝次数、凭据异常",
            "runbooks": "① 评测门禁失败/误拦截（查 EvalRun 失败样本与评分项 → 复跑或回滚）② 模型调用超时/429（重试、降级、无 Key 模式）③ 无 ProviderKey 降级（`NO_PROVIDER_KEY` → 提示配置，不伪造通过）④ 跨项目/越权访问被拒（审计 + 复核）⑤ 慢查询/锁等待（SQLite busy、`BEGIN IMMEDIATE`、WAL 增长）⑥ 发布回滚联动（A08 tag/备份/healthz）",
            "extra": "`projectCode`、`evalRunId`、`defectId`",
            "audit_action": "audit.provider_key.rotate / eval_run.reset / cross_project.denied",
            "biz": "evalRunId",
        }
    if d == "ecom":
        return {
            "events": f"`{ri['p_cn']}` 发布/上下架/改价、`{ri['s_cn']}` 创建、支付结果、取消/退款、状态流转、评价",
            "pii": "如手机号仅保留首尾、地址仅保留区县",
            "slow": "慢 SQL >200ms（`EXPLAIN ANALYZE`）；连接池/锁等待；下单与支付回调耗时",
            "audit": f"登录/权限、`{ri['s_cn']}` 创建/取消/退款、`{ri['p_cn']}` 上下架/改价、导出与后台操作",
            "alerts": f"`{ri['s_cn']}` 失败率、支付回调失败、锁等待、登录失败激增",
            "runbooks": f"① `{ri['s_cn']}` 创建/状态流转失败（traceId 串日志与审计）② 支付回调重复/丢失（幂等键 + 对账）③ 慢查询/锁等待（EXPLAIN、索引、缩短事务）④ 登录失败/越权 ⑤ 回滚联动（A08）",
            "extra": f"`{ri['p_single']}Id`、`{ri['s_single']}Id`",
            "audit_action": f"audit.{ri['s_single']}.refund / audit.{ri['p_single']}.update",
            "biz": f"{ri['s_single']}Id",
        }
    if d == "booking":
        return {
            "events": f"`{ri['p_cn']}` 维护、`{ri['s_cn']}` 申请/审批/取消、归还登记、报修、状态流转",
            "pii": "如手机号仅保留首尾",
            "slow": "慢 SQL >200ms（`EXPLAIN`）；审批/归还锁等待；预约冲突重试",
            "audit": f"登录/权限、`{ri['p_cn']}` 维护、`{ri['s_cn']}` 审批/取消/归还、导出与后台操作",
            "alerts": f"`{ri['s_cn']}` 冲突/失败率、审批超时、锁等待、登录失败激增",
            "runbooks": f"① `{ri['s_cn']}` 冲突（唯一约束/事务回滚）② 审批超时/积压 ③ 慢查询/锁等待 ④ 登录失败/越权 ⑤ 回滚联动（A08）",
            "extra": f"`{ri['p_single']}Id`、`{ri['s_single']}Id`",
            "audit_action": f"audit.{ri['s_single']}.approve / audit.{ri['p_single']}.update",
            "biz": f"{ri['s_single']}Id",
        }
    return {
        "events": f"`{ri['p_cn']}` 与 `{ri['s_cn']}` 的创建、状态流转、导出",
        "pii": "如手机号仅保留首尾",
        "slow": "慢 SQL >200ms（`EXPLAIN` 复核索引）；锁等待",
        "audit": f"登录/权限、`{ri['p_cn']}`/`{ri['s_cn']}` 状态变更、导出与后台操作",
        "alerts": "接口 5xx、P95 延迟、锁等待、登录失败",
        "runbooks": "① 核心流程失败 ② 慢查询/锁等待 ③ 登录失败/越权 ④ 回滚联动（A08）",
        "extra": f"`{ri['p_single']}Id`、`{ri['s_single']}Id`",
        "audit_action": f"audit.{ri['s_single']}.update",
        "biz": f"{ri['s_single']}Id",
    }


def _log_events(ctx: BuildContext) -> str:
    return _log_ctx(ctx)["events"]


def build_logging(ctx: BuildContext) -> str:
    name = project_name(ctx)
    c = _log_ctx(ctx)
    api_svc, web_svc = service_names(ctx)
    db = db_kind(ctx)
    deploy = deploy_brief(ctx)
    be = stack_name(ctx, "backend")
    ai = domain(ctx) == "ai"
    role = (
        f"你是日志与可观测性工程师（A09），为「{name}」设计结构化日志、前后端埋点、脱敏采样、慢查询/审计、告警阈值与排障 Runbook。"
        f"栈：{be}；数据库：{db}；部署：{deploy}；服务 `{api_svc}`/`{web_svc}`。traceId 贯穿；禁止记录明文密钥/令牌/API Key/完整 PII；告警与回滚联动 A08。"
    )
    tasks = (
        f"1. **`[LOG-SPEC]`** 分级 DEBUG/INFO/WARN/ERROR/FATAL 与用途；JSON 必填 `ts`、`level`、`service`、`module`、`traceId`、`requestId`、`errorCode`、`durationMs`，可选 `userId`、`role`、`action`、`result`、`extra{{{c['extra']}}}`；给 2 行示例。\n"
        f"2. **`[EVENT]` 埋点**：`[LOG-FE]` 页面曝光/点击/表单提交/API 失败/JS 错误/错误边界；`[LOG-BE]` 请求日志、业务事件（{c['events']}）、错误日志；逐项写事件名/级别/触发/字段/保留期，traceId 前后端贯通。\n"
        f"3. **`[MASK-LOG]` 脱敏与采样**：密码、令牌、API Key、Authorization、Cookie/会话不落日志；PII 掩码（{c['pii']}）；INFO 采样 10%–20%，WARN/ERROR 100%，审计不采样；轮转、保留 ≥30 天与访问控制；请求/响应体字段白名单。\n"
        f"4. **`[DB-LOG]` 慢查询与审计**：慢查询阈值与定位（{c['slow']}）；审计事件（{c['audit']}）；审计只追加，含操作者/对象/前后摘要/结果/traceId，保留 ≥180 天并防篡改。\n"
        f"5. **`[ALERT]` 告警阈值**：≥6 条表（指标、阈值、窗口、级别、通知、处置）：5xx 错误率 >1%（5 分钟）、P95 >800ms、{c['alerts']}、登录失败、慢查询数、审计写入失败、磁盘/WAL 增长；含降噪与升级。\n"
        f"6. **`[RUNBOOK]` 排障**：≥5 场景（{c['runbooks']}）；每个写现象、定位（traceId/日志/审计/指标）、止血、恢复、验证、复盘与回滚触发。\n"
        f"7. **测试用例**：字段校验、脱敏断言、采样、告警触发/恢复、审计只追加/防篡改、慢查询识别、演练；≥6 条 + 文件与命令。\n"
        f"8. **交付与联动**：`LOG-SPEC`/`EVENT`/`MASK-LOG`/`DB-LOG`/`ALERT`/`RUNBOOK`；与 A08 发布/回滚、A10 安全审计、A11 运维手册对齐；示例虚构脱敏、不含真实密钥。"
    )
    output = (
        "- `LOG-SPEC` 级别 + 字段标准；`EVENT` 前后端埋点清单；`MASK-LOG` 脱敏/采样/保留；`DB-LOG` 慢查询/审计。\n"
        "- `ALERT` 告警阈值表；`RUNBOOK` ≥5 场景与回滚联动；测试用例与交接摘要。"
    )
    acceptance = [
        f"JSON 字段含 traceId/requestId/service/module/errorCode/durationMs，示例与 `{api_svc}`/`{web_svc}` 一致；traceId 前后端贯通。",
        f"埋点覆盖 `[LOG-FE]`/`[LOG-BE]`（{c['events']}），事件名/级别/字段/保留期可落地。",
        f"脱敏覆盖密钥/令牌/API Key/Cookie/PII（{c['pii']}）；采样/保留明确，审计不采样；审计只追加、≥180 天、防篡改。",
        "告警 ≥6 条含阈值/窗口/级别/处置；Runbook ≥5 场景含定位/止血/恢复/验证与回滚联动。",
        "测试用例 ≥6 条覆盖字段/脱敏/告警/审计/慢查询；示例无真实密钥或完整 PII。",
    ]
    constraints = [
        f"日志/埋点与部署一致：{be} / {db} / {deploy}；不引入未声明日志平台或代理。",
        "字段与事件名统一；日志/告警/审计带 traceId；时间用 ISO 8601 带时区。",
        "与 A08 回滚触发、A10 安全审计、A11 运维手册对齐；告警必须带可执行处置。",
        "示例只用虚构/脱敏数据；密钥、令牌、API Key、完整 PII 永不出现在日志/样例。",
    ]
    forbidden = [
        "禁止在日志、埋点、审计、告警或示例中记录明文密钥/令牌/API Key/完整 PII。",
        "禁止审计可修改/可删除、无保留期与访问控制、只告警不写处置。",
        "禁止硬编码不存在的日志平台或代理；禁止 Runbook 写成无定位步骤的口号。",
    ]
    concise_tasks = (
        f"1. **`[LOG-SPEC]`+`[EVENT]`** 分级与 JSON 字段（ts/level/service/module/traceId/requestId/errorCode/durationMs）；`[LOG-FE]`/`[LOG-BE]` 覆盖 {c['events']}。\n"
        f"2. **`[MASK-LOG]`+`[DB-LOG]`** 密钥/令牌/API Key/Cookie 不落日志，PII 掩码（{c['pii']}），采样/保留；慢查询（{db}）与审计（{c['audit']}，只追加、≥180 天）。\n"
        f"3. **`[ALERT]`+`[RUNBOOK]`** ≥6 条告警（5xx、P95、{c['alerts']}、审计失败）；≥5 场景 Runbook 含定位/止血/恢复/验证与回滚联动；≥6 条测试用例。"
    )
    concise_output = "`LOG-SPEC`、`EVENT`、`MASK-LOG`、`DB-LOG`、`ALERT`、`RUNBOOK`、测试用例与交接摘要。"
    concise_acceptance = [
        "字段含 traceId/errorCode/durationMs；埋点覆盖前后端；脱敏/采样/审计/告警/Runbook 可执行；示例无明文敏感数据。",
        "告警 ≥6 条、Runbook ≥5 场景且联动回滚。",
    ]
    concise_constraints = [
        f"与 {be}/{db}/{deploy} 一致，不引入未声明日志平台；事件名/字段统一并带 traceId。",
        "与 A08 回滚、A10 审计、A11 运维手册对齐；示例脱敏、密钥不进日志。",
    ]
    concise_forbidden = [
        "禁止明文密钥/令牌/API Key/完整 PII 进日志/样例；禁止审计可改与只告警不处置；禁止写死不存在的日志平台。",
    ]
    notes = {
        "SE-MAINT": "字段标准、保留/轮转、慢查询与审计可维护；Runbook 可执行。",
        "SE-TEST": "测试覆盖字段/脱敏/告警/审计/慢查询与演练。",
        "PM-RISK": "告警阈值与 Runbook 覆盖关键风险，含回滚触发与升级。",
        "SEC": "脱敏覆盖密钥/令牌/API Key/Cookie/PII；审计不可篡改、有保留期。",
        "TRACE": "traceId 贯穿前后端、日志、审计、告警与回滚。",
    }
    concise_notes = {
        "SE-MAINT": "字段/保留/Runbook 可执行。",
        "SE-TEST": "测试覆盖脱敏/告警/审计。",
        "PM-RISK": "告警与 Runbook 覆盖风险。",
        "SEC": "脱敏与审计不可改。",
        "TRACE": "traceId 贯通。",
    }
    spec = {
        "role": role, "tasks": tasks, "output": output,
        "acceptance": acceptance, "constraints": constraints, "forbidden": forbidden,
        "concise_tasks": concise_tasks, "concise_output": concise_output,
        "concise_acceptance": concise_acceptance,
        "examples": _log_example(ctx, c, api_svc, web_svc),
        "extended": _log_extended(ctx, c, db),
        "rubric_notes": concise_notes if ctx.detail == "concise" else notes,
        "next_note": "A10 将审计/脱敏/告警纳入安全与测试矩阵；A11 收录运维手册与排障 Runbook；A08 发布/回滚时核对日志与告警同步清单。",
    }
    if ctx.detail == "concise":
        spec["constraints"] = concise_constraints
        spec["forbidden"] = concise_forbidden
    return compose(ctx, spec)[0]


def _log_example(ctx: BuildContext, c: dict[str, str], api_svc: str, web_svc: str) -> str:
    req = (
        f'{{"ts":"2026-12-28T10:15:02+08:00","level":"INFO","service":"{api_svc}","module":"http",'
        '"traceId":"9f2c4a7b1e6d","requestId":"r-1042","userId":"u-018","role":"student",'
        '"action":"http.request","errorCode":"","durationMs":182,"result":"ok",'
        f'"extra":{{{c["extra"]}}}}}'
    )
    audit = (
        f'{{"ts":"2026-12-28T10:15:03+08:00","level":"INFO","service":"{api_svc}","module":"audit",'
        '"traceId":"9f2c4a7b1e6d","action":"' + c["audit_action"] + '","actor":"u-001",'
        '"target":"' + c["biz"] + ':1042","result":"ok","extra":{"actorRole":"admin"}}'
    )
    fe = f'{{"ts":"2026-12-28T10:15:01+08:00","level":"WARN","service":"{web_svc}","module":"api",'          '"traceId":"9f2c4a7b1e6d","action":"api.error","errorCode":"FORBIDDEN","durationMs":96,"result":"403"}'
    rows = [
        "| 5xx 错误率 | >1% | 5 分钟 | P1 | 值班 + 回滚评估 |",
        "| P95 延迟 | >800ms | 5 分钟 | P2 | 查慢查询/traceId |",
        f"| {c['alerts'].split('、')[0]} | 阈值见任务 5 | 5 分钟 | P1 | 按 Runbook 降级 |",
        "| 登录失败 | >20 次/5 分钟 | 5 分钟 | P2 | 限流/核查审计 |",
        "| 审计写入失败 | >0 | 1 分钟 | P1 | 停写排查并补录 |",
    ]
    return (
        "**① JSON 日志示例**\n\n```json\n" + req + "\n" + audit + "\n" + fe + "\n```\n\n"
        "**② 告警阈值示例（节选）**\n\n| 指标 | 阈值 | 窗口 | 级别 | 处置 |\n| --- | --- | --- | --- | --- |\n"
        + "\n".join(rows)
        + "\n\n**③ Runbook 片段**：`模型调用超时` → 按 traceId 查 `module=model-call` 日志与重试次数 → 确认是否 429/超时 → 临时降级到无 Key 模式并提示用户 → 恢复后复跑并核对审计。"
        if domain(ctx) == "ai"
        else "**③ Runbook 片段**：`核心流程失败` → 按 traceId 串请求日志与审计 → 定位失败步骤与错误码 → 必要时回滚到上一 tag 并恢复备份 → 验证后复盘。"
    )


def _log_extended(ctx: BuildContext, c: dict[str, str], db: str) -> list[str]:
    return [
        "JSON 日志字段完整且服务名/模块/action 命名一致；traceId 从响应头到日志、审计、告警可串联。",
        "脱敏可验证：密钥、令牌、API Key、Cookie、PII（" + c["pii"] + "）在日志/样例/告警中均不出现明文。",
        "采样/保留/轮转与访问控制明确，审计不采样；审计只追加且防篡改（哈希链或只追加表）。",
        f"慢查询定位可执行（{db} 的 EXPLAIN/日志阈值），并有索引或事务优化建议。",
        "告警含降噪、升级与恢复条件；Runbook 含回滚触发点并与 A08 命令一致。",
        "测试用例可运行，覆盖脱敏断言、告警触发/恢复、审计防篡改与 Runbook 演练。",
    ]


# ---------------------------------------------------------------------------
# 导出
# ---------------------------------------------------------------------------

BUILDERS = {
    "frontend": build_frontend,
    "backend": build_backend,
    "version": build_version,
    "logging": build_logging,
}
