"""图纸引擎：把已脱敏项目字典确定性地转成 5 张图纸（Mermaid + DrawIO）。

契约见 ``docs/SPEC.md`` §3：

    build_diagrams(project: dict) -> list[dict]

固定顺序：``use_case`` → ``module`` → ``architecture`` → ``sequence`` → ``er``。

设计口径（deterministic，不读外部状态，不读取 ``raw_notes`` 等未声明字段）：
* 只使用 ``name / target_users / scope / entities / frontend_stack / backend_stack /
  database / deployment`` 与内置属性库；任何空值/自定义值都有兜底并在 notes 说明。
* 角色、功能、实体按中英文标点拆分（括号内不拆，避免拆坏「在校学生（买家/卖家）」）；
  功能再按「和/与/以及/及」与「/」做保守拆分（保护「参与」等词）。
* 五张图共用同一份模块归组（D2 与 D3 同源），用例/模块/架构全部覆盖 scope 功能，
  ER 覆盖 project.entities 全部实体，顺序图以第一个核心功能为主线。
* 每张图的 Mermaid 源码与 DrawIO XML 均由同一语义模型生成，校验结果合并进
  ``validation``（``issues`` 带 ``Mermaid：`` / ``DrawIO：`` 前缀；``warnings`` 仅在
  存在时附加，不影响 ``ok``）。
* 不发明未声明中间件（Redis/Kafka 等完全不出现）；技术栈默认值、自定义值、
  截断标签、未知实体、兜底实体等均在 ``notes`` 说明。
"""

from __future__ import annotations

import re
from typing import Any

try:  # 允许以包方式导入（app.engine.diagrams）；脱离包时降级为内置标签
    from .. import registry as _registry
except Exception:  # pragma: no cover - 仅测试/独立脚本兜底
    _registry = None

from .drawio import build_drawio, validate_drawio
from .mermaid import validate_mermaid

DIAGRAM_ORDER = ("use_case", "module", "architecture", "sequence", "er")

# 每张图的元信息（id / no / 标题 / 文件名 / 最小节点与边数）
_DIAGRAM_SPECS: list[dict[str, Any]] = [
    {"key": "use_case", "id": "D1", "no": 1, "title": "用例图",
     "filename": "01-用例图.drawio", "min_vertices": 5, "min_edges": 2},
    {"key": "module", "id": "D2", "no": 2, "title": "功能模块图",
     "filename": "02-功能模块图.drawio", "min_vertices": 4, "min_edges": 2},
    {"key": "architecture", "id": "D3", "no": 3, "title": "系统架构图",
     "filename": "03-系统架构图.drawio", "min_vertices": 10, "min_edges": 8},
    {"key": "sequence", "id": "D4", "no": 4, "title": "顺序图",
     "filename": "04-顺序图.drawio", "min_vertices": 8, "min_edges": 8},
    {"key": "er", "id": "D5", "no": 5, "title": "概念 ER 图",
     "filename": "05-概念ER图.drawio", "min_vertices": 4, "min_edges": 3},
]

_TITLES = {s["key"]: s["title"] for s in _DIAGRAM_SPECS}
_IDS = {s["key"]: s["id"] for s in _DIAGRAM_SPECS}

# ---------------------------------------------------------------------------
# 基础文本工具
# ---------------------------------------------------------------------------

_OPEN = "（(【[「『"
_CLOSE = "）)】]」』"

# 把会与 Mermaid/DrawIO 语法冲突的 ASCII 字符换成全角，既安全又不丢信息。
# 本地 mermaid v11 实测：带引号的 flowchart 标签、消息文本、带引号的 ER 实体名均支持
# ASCII 的 ( ) [ ] & 与 /，因此这些字符保留原样（实体/角色原名可严格追溯）；
# 序列图消息文本里的 `;`、`#`、`< >` 会破坏语法，统一全角化。`[ ]` 仅在带引号/消息
# 文本中安全：序列图 participant 别名另由 _seq_alias 全角化。
_TRANS = {
    '"': "'",
    "\\": "/",
    "<": "＜",
    ">": "＞",
    "#": "＃",
    "%": "％",
    ";": "；",
    ":": "：",
    "|": "｜",
    "{": "｛",
    "}": "｝",
}

# 序列图别名（participant X as ...）未加引号，需额外全角化括号/方括号/&/斜杠
_ALIAS_TRANS = {
    "/": "／",
    "(": "（",
    ")": "）",
    "[": "［",
    "]": "］",
    "&": "＆",
}


def _as_text(value: Any) -> str:
    """把字段值（str / list / None / 其他）安全转成字符串。"""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        return "、".join(_as_text(v) for v in value if v is not None)
    return str(value)


def _clean(text: Any, limit: int | None = None) -> str:
    """清洗标签：压缩空白、去掉 Mermaid 危险序列、全角化特殊字符、可选截断。"""
    s = _as_text(text)
    s = re.sub(r"\s+", " ", s).strip()
    s = s.replace("{{", "").replace("}}", "")
    s = "".join(_TRANS.get(ch, ch) for ch in s)
    s = s.strip()
    if limit is not None and len(s) > limit:
        s = s[: max(1, limit - 1)].rstrip() + "…"
    return s


def _seq_alias(text: Any, limit: int = 16) -> str:
    """序列图 participant 别名：清洗 + 全角化未加引号上下文里的危险 ASCII 字符。"""
    s = _clean(text, limit)
    return "".join(_ALIAS_TRANS.get(ch, ch) for ch in s)


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _uniq_label(base: str, seen: set[str]) -> str:
    name = base
    n = 2
    while name in seen:
        name = f"{base}（{n}）"
        n += 1
    seen.add(name)
    return name


def _split_top(text: str, seps: str) -> list[str]:
    """按分隔符拆分，但括号内的分隔符不拆（保护「在校学生（买家/卖家）」）。"""
    out: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in text:
        if ch in _OPEN:
            depth += 1
        elif ch in _CLOSE:
            depth = max(0, depth - 1)
        if depth == 0 and ch in seps:
            token = "".join(buf).strip()
            if token:
                out.append(token)
            buf = []
        else:
            buf.append(ch)
    token = "".join(buf).strip()
    if token:
        out.append(token)
    return out


def _split_conj(text: str) -> list[str]:
    """在括号外层按「以及 / 和 / 与 / 及」拆分；保护「参与 / 给与 / 及时」等词。"""
    depth = 0
    for i, ch in enumerate(text):
        if ch in _OPEN:
            depth += 1
            continue
        if ch in _CLOSE:
            depth = max(0, depth - 1)
            continue
        if depth != 0:
            continue
        for conj in ("以及", "和", "与", "及"):
            if text.startswith(conj, i):
                left = text[:i].strip()
                right = text[i + len(conj):].strip()
                if (
                    len(left) >= 2
                    and len(right) >= 2
                    and left[-1] not in "参给赠交赋授"
                    and not right.startswith(("时", "格", "其"))
                ):
                    return _split_conj(left) + _split_conj(right)
                break
    token = text.strip()
    return [token] if token else []


def _split_tokens(raw: Any, *, split_slash: bool, split_conj: bool = True) -> list[str]:
    """把自由文本拆成条目：先按标点，再按连词，最后按顶层斜杠（可选），并去重。"""
    text = _as_text(raw).strip()
    if not text:
        return []
    text = re.sub(r"[\r\n]+", "、", text)
    tokens = _split_top(text, "、，,;；|")
    out: list[str] = []
    for tok in tokens:
        parts = _split_conj(tok) if split_conj else [tok]
        for part in parts:
            subs = _split_top(part, "/／") if split_slash else [part]
            for sub in subs:
                s = sub.strip().strip("。.、，,;； \t")
                if s:
                    out.append(s)
    return _dedupe(out)


def _scope_tokens(project: dict) -> list[str]:
    tokens = _split_tokens(project.get("scope"), split_slash=True)
    return tokens or ["核心业务（待补充）"]


def _actor_tokens(project: dict) -> list[str]:
    tokens = _split_tokens(project.get("target_users"), split_slash=True)
    return tokens or ["最终用户"]


def _entity_tokens(project: dict) -> list[str]:
    # 实体名里的「/」保留（如「设备/资产」），只按标点与「和/与」拆分
    return _split_tokens(project.get("entities"), split_slash=False)


# ---------------------------------------------------------------------------
# 技术栈解析（取自 registry 选项标签；未知/自定义值按原值展示）
# ---------------------------------------------------------------------------

_DEFAULT_STACK = {
    "frontend_stack": "vue3",
    "backend_stack": "fastapi",
    "database": "postgres",
    "deployment": "docker",
}
_STACK_CN = {
    "frontend_stack": "前端技术栈",
    "backend_stack": "后端技术栈",
    "database": "数据库",
    "deployment": "部署方式",
}
_FE_SHORT = {"vue3": "Vue 3", "react": "React 18", "uni": "uni-app", "vanilla": "原生前端"}
_FE_NODE = {
    "vue3": "Vue 3 前端",
    "react": "React 18 前端",
    "uni": "uni-app 前端",
    "vanilla": "原生 HTML 前端",
}
_BE_SHORT = {"fastapi": "FastAPI", "spring": "Spring Boot", "express": "Express", "flask": "Flask"}
_DB_SHORT = {"postgres": "PostgreSQL", "mysql": "MySQL", "sqlite": "SQLite"}
_DEP_NODE = {
    "docker": "Docker Compose 编排",
    "server": "Linux 单机 + Nginx",
    "cloud": "云服务器 · 托管服务",
    "serverless": "Serverless 托管平台",
}


def _option(kind: str, value: str) -> dict | None:
    if _registry is None or not value:
        return None
    try:
        for opt in _registry.OPTION_KINDS.get(kind, []):
            if opt.get("value") == value:
                return opt
    except Exception:  # pragma: no cover - 防御 registry 结构变化
        return None
    return None


def _resolve_stack(project: dict) -> tuple[dict, list[str], list[str]]:
    """解析 4 项技术栈，返回 (stack, defaulted_kinds, custom_kinds)。"""
    stack: dict[str, dict] = {}
    defaulted: list[str] = []
    custom: list[str] = []
    for kind, default in _DEFAULT_STACK.items():
        raw = project.get(kind)
        val = str(raw).strip() if raw is not None else ""
        opt = _option(kind, val)
        if opt is not None:
            stack[kind] = {"value": val, "label": opt["label"], "defaulted": False, "custom": False}
        elif val:
            stack[kind] = {"value": val, "label": _clean(val, 20), "defaulted": False, "custom": True}
            custom.append(kind)
        else:
            opt = _option(kind, default) or {"label": default}
            stack[kind] = {"value": default, "label": opt["label"], "defaulted": True, "custom": False}
            defaulted.append(kind)
    return stack, defaulted, custom


def _stack_notes(stack: dict, defaulted: list[str], custom: list[str]) -> list[str]:
    notes: list[str] = []
    summary = "；".join(
        f"{_STACK_CN[k]} {stack[k]['label']}" for k in ("frontend_stack", "backend_stack", "database", "deployment")
    )
    notes.append(f"技术栈取自项目配置：{summary}。")
    if defaulted:
        parts = "、".join(_STACK_CN[k] for k in defaulted)
        defaults = "、".join(f"「{stack[k]['label']}」" for k in defaulted)
        notes.append(f"未填写{parts}，已按默认值 {defaults} 呈现（可在 A04 中校正）。")
    if custom:
        parts = "、".join(f"{_STACK_CN[k]}「{stack[k]['label']}」" for k in custom)
        notes.append(f"检测到自定义技术栈：{parts}，按原值展示（非内置选项）。")
    return notes


# ---------------------------------------------------------------------------
# 角色 / 功能 / 模块归组
# ---------------------------------------------------------------------------

_ADMIN_ACTOR_RE = re.compile(r"管理员|后台|运营|审核|审批|评阅|院系|领导|维护|教师|老师|导师")
_ADMIN_FEATURE_RE = re.compile(r"后台|管理|审核|审批|运营|配置|统计|报表|权限|角色|评阅|监管|审计")

_MODULE_ORDER = (
    "商品中心",
    "交易中心",
    "消息中心",
    "评价与信用",
    "管理后台",
    "用户与权限",
    "预约中心",
    "设备与借阅",
    "报修与运维",
    "数据与统计",
    "核心业务",
)

_REPAIR_RE = re.compile(r"报修|维修|故障|工单|巡检|运维")
_RESERVE_RE = re.compile(r"预约|排期|时段")
_APPROVE_RE = re.compile(r"审批|审核|流转")
_DEVICE_RE = re.compile(r"设备|借阅|借用|归还|领用|资产|器材")
_TRADE_RE = re.compile(r"下单|订单|交易|支付|结算|购物车|退款|购买")
_REVIEW_RE = re.compile(r"评价|评分|信用|口碑|反馈|投诉")
_MSG_RE = re.compile(r"消息|通知|私信|聊天|提醒|站内信")
_GOODS_RE = re.compile(r"商品|发布|上架|库存|分类|搜索|筛选|浏览|详情|收藏")
_USER_RE = re.compile(r"登录|注册|认证|鉴权|用户|账号|个人中心|资料")
_DATA_RE = re.compile(r"统计|报表|分析|看板|导出")
_ADMIN_MOD_RE = re.compile(r"后台|管理|运营|配置|权限|角色|日志|审计|监管")


def _module_for(feature: str, has_reservation: bool) -> str:
    """按关键词把功能归入模块；未匹配归「核心业务」。"""
    if _REPAIR_RE.search(feature):
        return "报修与运维"
    if _RESERVE_RE.search(feature) or (has_reservation and _APPROVE_RE.search(feature)):
        return "预约中心"
    if _APPROVE_RE.search(feature):
        return "管理后台"
    if _DEVICE_RE.search(feature):
        return "设备与借阅"
    if _TRADE_RE.search(feature):
        return "交易中心"
    if _REVIEW_RE.search(feature):
        return "评价与信用"
    if _MSG_RE.search(feature):
        return "消息中心"
    if _GOODS_RE.search(feature):
        return "商品中心"
    if _USER_RE.search(feature):
        return "用户与权限"
    if _DATA_RE.search(feature):
        return "数据与统计"
    if _ADMIN_MOD_RE.search(feature):
        return "管理后台"
    return "核心业务"


def _group_features(features: list[dict]) -> list[dict]:
    """把功能按模块归组，每组最多 5 个；超出拆成「（1/2）…」。"""
    has_reservation = any("预约" in f["raw"] for f in features)
    buckets: dict[str, list[dict]] = {name: [] for name in _MODULE_ORDER}
    for feat in features:
        buckets[_module_for(feat["raw"], has_reservation)].append(feat)
    groups: list[dict] = []
    for name in _MODULE_ORDER:
        items = buckets[name]
        if not items:
            continue
        chunks = [items[i: i + 5] for i in range(0, len(items), 5)]
        for k, chunk in enumerate(chunks, 1):
            label = name if len(chunks) == 1 else f"{name}（{k}/{len(chunks)}）"
            groups.append({"base": name, "label": label, "items": chunk})
    m_idx = 0
    f_idx = 0
    for group in groups:
        m_idx += 1
        group["id"] = f"M{m_idx}"
        group["features"] = []
        for it in group["items"]:
            f_idx += 1
            group["features"].append({"id": f"F{f_idx}", "label": it["label"]})
    return groups


# ---------------------------------------------------------------------------
# 上下文
# ---------------------------------------------------------------------------


def _build_context(project: dict) -> dict:
    project = project if isinstance(project, dict) else {}
    stack, defaulted, custom = _resolve_stack(project)
    raw_name = _as_text(project.get("name")).strip() or "未命名项目"
    short_name = _clean(raw_name, 22) or "未命名项目"

    actor_raws = _actor_tokens(project)
    seen_actor_labels: set[str] = set()
    actors: list[dict] = []
    for i, raw in enumerate(actor_raws, 1):
        label = _clean(raw, 24) or f"角色{i}"
        label = _uniq_label(label, seen_actor_labels)
        actors.append({"id": f"A{i}", "label": label, "raw": raw, "admin": bool(_ADMIN_ACTOR_RE.search(raw))})

    feature_raws = _scope_tokens(project)
    seen_feature_labels: set[str] = set()
    features: list[dict] = []
    truncated = False
    for i, raw in enumerate(feature_raws, 1):
        label = _clean(raw, 28)
        if not label:
            label = f"功能{i}"
        if len(label) >= 27 and label.endswith("…") and len(_clean(raw)) > len(label):
            truncated = True
        label = _uniq_label(label, seen_feature_labels)
        features.append({
            "idx": i,
            "raw": raw,
            "label": label,
            "admin": bool(_ADMIN_FEATURE_RE.search(raw)),
        })
    if any(len(_clean(r)) > 28 for r in feature_raws):
        truncated = True

    groups = _group_features(features)

    arch_modules: list[dict] = []
    seen_bases: set[str] = set()
    for group in groups:
        base = group["base"]
        if base not in seen_bases:
            seen_bases.add(base)
            arch_modules.append({"id": f"AM{len(arch_modules) + 1}", "label": _clean(base, 16), "base": base})

    ctx = {
        "name": short_name,
        "raw_name": raw_name,
        "actors": actors,
        "features": features,
        "feature_raws": feature_raws,
        "entities_raw": _entity_tokens(project),
        "groups": groups,
        "arch_modules": arch_modules,
        "stack": stack,
        "defaulted": defaulted,
        "custom": custom,
        "truncated": truncated,
        "actors_fallback": not _split_tokens(project.get("target_users"), split_slash=True),
        "features_fallback": not _split_tokens(project.get("scope"), split_slash=True),
    }
    return ctx


def _boundary(ctx: dict) -> str:
    return f"系统边界 · {_clean(ctx['raw_name'], 28)}"


def _stack_short(ctx: dict) -> dict:
    """取用于节点/参与者标签的短技术名；自定义值按原值截断展示。"""
    st = ctx["stack"]
    fe_short = _FE_SHORT.get(st["frontend_stack"]["value"], _clean(st["frontend_stack"]["label"], 12))
    be_short = _BE_SHORT.get(st["backend_stack"]["value"], _clean(st["backend_stack"]["label"], 12))
    db_short = _DB_SHORT.get(st["database"]["value"], _clean(st["database"]["label"], 14))
    dep_node = _DEP_NODE.get(st["deployment"]["value"], _clean(st["deployment"]["label"], 18))
    return {
        "fe_short": fe_short or "前端",
        "be_short": be_short or "后端",
        "db_short": db_short or "数据库",
        "dep_node": dep_node or "部署",
        "dep_value": st["deployment"]["value"],
        "dep_custom": st["deployment"]["custom"],
    }


# ---------------------------------------------------------------------------
# D1 用例图
# ---------------------------------------------------------------------------


def _build_use_case(ctx: dict) -> dict:
    actors = ctx["actors"]
    features = ctx["features"]
    short = ctx["name"]
    boundary = _boundary(ctx)

    normal_actors = [a for a in actors if not a["admin"]]
    admin_actors = [a for a in actors if a["admin"]]
    normal_feats = [f for f in features if not f["admin"]]
    admin_feats = [f for f in features if f["admin"]]

    use_cases: list[dict] = [{"id": "UC0", "label": "登录 / 鉴权", "kind": "common"}]
    for feat in features:
        use_cases.append({
            "id": f"UC{feat['idx']}",
            "label": feat["label"],
            "kind": "admin" if feat["admin"] else "usecase",
        })
    feat_uc = {f["raw"]: f"UC{f['idx']}" for f in features}

    # 角色 → 用例映射（普通角色→业务用例，管理类角色→管理类用例；登录对所有角色开放）
    edges: list[dict] = []

    def _connect(actor: dict, feat_list: list[dict]) -> None:
        edges.append({"source": actor["id"], "target": "UC0"})
        for feat in feat_list:
            edges.append({"source": actor["id"], "target": feat_uc[feat["raw"]]})

    if not admin_actors or not normal_actors:
        for actor in actors:
            _connect(actor, features)
    else:
        for actor in actors:
            if actor["admin"]:
                _connect(actor, admin_feats or features)
            else:
                _connect(actor, normal_feats or features)

    # ---- Mermaid ----
    lines = ["flowchart LR"]
    for actor in actors:
        lines.append(f'  {actor["id"]}["{actor["label"]}"]')
    lines.append(f'  subgraph SYS["{boundary}"]')
    lines.append("    direction TB")
    for uc in use_cases:
        lines.append(f'    {uc["id"]}["{uc["label"]}"]')
    lines.append("  end")
    for edge in edges:
        lines.append(f'  {edge["source"]} --> {edge["target"]}')
    lines.append("  classDef actor fill:#e8effa,stroke:#7b93b8,color:#1f2a3a;")
    lines.append("  classDef usecase fill:#ffffff,stroke:#9aa7b8,color:#1f2a3a;")
    lines.append("  classDef admin fill:#f6efe2,stroke:#c2a878,color:#1f2a3a;")
    lines.append("  classDef common fill:#eef3ee,stroke:#9bb09b,color:#1f2a3a;")
    actor_ids = ",".join(a["id"] for a in actors)
    if actor_ids:
        lines.append(f"  class {actor_ids} actor;")
    for kind in ("usecase", "admin", "common"):
        ids = ",".join(uc["id"] for uc in use_cases if uc["kind"] == kind)
        if ids:
            lines.append(f"  class {ids} {kind};")
    mermaid = "\n".join(lines)

    # ---- DrawIO model ----
    drawio_model = {
        "title": f"{_IDS['use_case']} {_TITLES['use_case']} · {short}",
        "boundary": boundary,
        "actors": [{"id": a["id"], "label": a["label"]} for a in actors],
        "use_cases": use_cases,
        "edges": edges,
    }

    notes = [
        f"系统边界：{boundary}；登录 / 鉴权作为公共用例单列，不替代业务功能。",
        "角色与用例按关键词启发式归类：含「管理员 / 教师 / 审核 / 评阅」等角色→管理类用例，普通角色→业务用例；可在 A04 中校正。",
        "全部 scope 功能与 target_users 角色均已覆盖；classDef 仅使用低饱和配色，未使用 %%{init}%% 指令。",
    ]
    if ctx["actors_fallback"]:
        notes.append("未填写目标用户，已以「最终用户」兜底。")
    if ctx["features_fallback"]:
        notes.append("未填写功能范围，已以「核心业务（待补充）」兜底。")
    if ctx["truncated"]:
        notes.append("部分超长标签已截断（以 … 结尾），完整文本见 features 字段。")

    caption = "回答「谁在用系统、用哪些功能」：角色 × 用例全景，用于确认范围边界与角色职责。"
    return {
        "mermaid": mermaid,
        "drawio_model": drawio_model,
        "notes": notes,
        "caption": caption,
        "entities": [],
        "features": list(ctx["feature_raws"]),
    }


# ---------------------------------------------------------------------------
# D2 功能模块图
# ---------------------------------------------------------------------------


def _build_module(ctx: dict) -> dict:
    groups = ctx["groups"]
    features = ctx["features"]
    short = ctx["name"]
    root_label = _clean(ctx["raw_name"], 22) or "未命名项目"

    lines = ["flowchart TB", f'  ROOT["{root_label}"]']
    for group in groups:
        lines.append(f'  {group["id"]}["{group["label"]}"]')
        for feat in group["features"]:
            lines.append(f'  {feat["id"]}["{feat["label"]}"]')
    for group in groups:
        lines.append(f'  ROOT --> {group["id"]}')
        for feat in group["features"]:
            lines.append(f'  {group["id"]} --> {feat["id"]}')
    lines.append("  classDef root fill:#dbe6f4,stroke:#7b93b8,color:#1f2a3a;")
    lines.append("  classDef module fill:#e8effa,stroke:#7b93b8,color:#1f2a3a;")
    lines.append("  classDef feature fill:#ffffff,stroke:#9aa7b8,color:#1f2a3a;")
    lines.append("  class ROOT root;")
    if groups:
        lines.append("  class " + ",".join(g["id"] for g in groups) + " module;")
        fids = ",".join(f["id"] for g in groups for f in g["features"])
        if fids:
            lines.append(f"  class {fids} feature;")
    mermaid = "\n".join(lines)

    drawio_model = {
        "title": f"{_IDS['module']} {_TITLES['module']} · {short}",
        "root": {"id": "ROOT", "label": root_label},
        "groups": [
            {
                "id": g["id"],
                "label": g["label"],
                "features": [{"id": f["id"], "label": f["label"]} for f in g["features"]],
            }
            for g in groups
        ],
    }

    notes = [
        "功能按关键词归入模块（商品中心 / 交易中心 / 消息中心 / 评价与信用 / 管理后台 / 用户与权限 / 预约中心 / 设备与借阅 / 报修与运维 / 数据与统计），未匹配归「核心业务」。",
        "单模块超过 5 个功能时拆分为「（1/2）…」子模块；全部 scope 功能均已覆盖（F 编号即追溯编号）。",
        "模块划分是启发式草稿，与 D3 应用层模块同源；可在 A04 中按业务边界调整。",
    ]
    if ctx["features_fallback"]:
        notes.append("未填写功能范围，已以「核心业务（待补充）」兜底。")
    if ctx["truncated"]:
        notes.append("部分超长标签已截断（以 … 结尾），完整文本见 features 字段。")

    caption = "回答「系统由哪些模块组成、每个模块承担哪些功能」：为 WBS、排期与分工提供结构基线。"
    return {
        "mermaid": mermaid,
        "drawio_model": drawio_model,
        "notes": notes,
        "caption": caption,
        "entities": [],
        "features": list(ctx["feature_raws"]),
    }


# ---------------------------------------------------------------------------
# D3 系统架构图
# ---------------------------------------------------------------------------


def _build_architecture(ctx: dict) -> dict:
    st = ctx["stack"]
    short = ctx["name"]
    ss = _stack_short(ctx)
    fe_short = ss["fe_short"]
    be_short = ss["be_short"]
    db_label = _clean(st["database"]["label"], 18)
    dep_node = ss["dep_node"]

    fe_label = _FE_NODE.get(st["frontend_stack"]["value"]) if not st["frontend_stack"]["custom"] else f"{fe_short} 前端"
    fe_label = fe_label or f"{fe_short} 前端"
    be_label = f"{be_short} 应用服务"
    acc_label = "Nginx · HTTPS 接入" if (ss["dep_value"] in ("docker", "server") and not ss["dep_custom"]) else "HTTPS 接入"
    auth_label = "登录鉴权 · RBAC"
    mask_label = "参数校验与脱敏"
    dep_label = dep_node or "部署"
    has_admin = any(f["admin"] for f in ctx["features"])

    # 节点字典（Mermaid 与 DrawIO 共用）
    nodes: dict[str, dict] = {
        "FE": {"label": fe_label, "kind": "fe"},
        "ACC": {"label": acc_label, "kind": "sec"},
        "AUTH": {"label": auth_label, "kind": "sec"},
        "MASK": {"label": mask_label, "kind": "sec"},
        "BE": {"label": be_label, "kind": "app"},
        "DEP": {"label": dep_label, "kind": "ops"},
        "DB": {"label": db_label, "kind": "data"},
        "BAK": {"label": "备份与回滚", "kind": "ops"},
        "LOG": {"label": "日志与审计", "kind": "ops"},
    }
    if has_admin:
        nodes["FE_ADMIN"] = {"label": "管理后台", "kind": "fe"}
    for m in ctx["arch_modules"]:
        nodes[m["id"]] = {"label": m["label"], "kind": "app"}

    # 边（含标签、虚实、DrawIO 特殊路由）
    edges: list[dict] = []

    def ae(src: str, dst: str, label: str = "", dashed: bool = False, route: str = "") -> None:
        edges.append({"source": src, "target": dst, "label": label, "dashed": dashed, "route": route})

    ae("FE", "ACC")
    if has_admin:
        ae("FE_ADMIN", "ACC")
    ae("ACC", "AUTH")
    ae("AUTH", "MASK")
    ae("MASK", "BE")
    for m in ctx["arch_modules"]:
        ae("BE", m["id"])
    for m in ctx["arch_modules"]:
        ae(m["id"], "DB")
    ae("BE", "DEP", "运行于", dashed=True)
    ae("DEP", "DB", "编排", dashed=True)
    ae("DB", "BAK", "备份")
    ae("DB", "LOG", "审计", dashed=True, route="below")
    ae("BE", "LOG", "traceId日志", dashed=True, route="channel")

    # ---- Mermaid ----
    layer_nodes = {
        "L1": ["FE"] + (["FE_ADMIN"] if has_admin else []),
        "L2": ["ACC", "AUTH", "MASK"],
        "L3": ["BE"] + [m["id"] for m in ctx["arch_modules"]],
        "L4": ["DEP", "DB", "BAK", "LOG"],
    }
    layer_titles = {
        "L1": "表现层",
        "L2": "接入与安全层",
        "L3": "应用层",
        "L4": "数据与基础设施",
    }
    lines = ["flowchart TB"]
    for lid in ("L1", "L2", "L3", "L4"):
        lines.append(f'  subgraph {lid}["{layer_titles[lid]}"]')
        lines.append("    direction LR")
        for nid in layer_nodes[lid]:
            lines.append(f'    {nid}["{nodes[nid]["label"]}"]')
        lines.append("  end")
    for e in edges:
        src, dst = e["source"], e["target"]
        label, dashed = e["label"], e["dashed"]
        if label and dashed:
            lines.append(f"  {src} -.->|{label}| {dst}")
        elif label:
            lines.append(f"  {src} -->|{label}| {dst}")
        elif dashed:
            lines.append(f"  {src} -.-> {dst}")
        else:
            lines.append(f"  {src} --> {dst}")
    lines.append("  classDef fe fill:#e6f0e8,stroke:#7fa38a,color:#1f2a3a;")
    lines.append("  classDef sec fill:#eef1f7,stroke:#8b9ab5,color:#1f2a3a;")
    lines.append("  classDef app fill:#f3ecdf,stroke:#c2a878,color:#1f2a3a;")
    lines.append("  classDef data fill:#eceff3,stroke:#8b98a8,color:#1f2a3a;")
    lines.append("  classDef ops fill:#f7f2e6,stroke:#c9b27a,color:#1f2a3a;")
    for kind in ("fe", "sec", "app", "data", "ops"):
        ids = ",".join(nid for nid in nodes if nodes[nid]["kind"] == kind)
        if ids:
            lines.append(f"  class {ids} {kind};")
    mermaid = "\n".join(lines)

    # ---- DrawIO model（应用层：运行时在上、模块在下，与 Mermaid 的 TB 层级一致） ----
    def _node_list(ids: list[str]) -> list[dict]:
        return [{"id": nid, "label": nodes[nid]["label"], "kind": nodes[nid]["kind"]} for nid in ids]

    drawio_layers = [
        {"label": "表现层", "nodes": _node_list(layer_nodes["L1"])},
        {"label": "接入与安全层", "nodes": _node_list(layer_nodes["L2"])},
        {"label": "应用层", "nodes": _node_list(["BE"]), "row2": _node_list([m["id"] for m in ctx["arch_modules"]])},
        {"label": "数据与基础设施", "nodes": _node_list(layer_nodes["L4"])},
    ]
    drawio_model = {
        "title": f"{_IDS['architecture']} {_TITLES['architecture']} · {short}",
        "layers": drawio_layers,
        "edges": edges,
    }

    notes = _stack_notes(st, ctx["defaulted"], ctx["custom"])
    notes.append(
        f"分层：表现层（{fe_label}）→ 接入与安全层（{acc_label}、{auth_label}、{mask_label}）→ 应用层（{be_label}，含 {len(ctx['arch_modules'])} 个模块，与 D2 同源）→ 数据与基础设施（{dep_label}、{db_label}、备份与回滚、日志与审计）。"
    )
    notes.append("未在项目中声明的中间件不画入图中；日志与审计、备份与回滚、参数校验与脱敏、RBAC 为工程基线要素。")
    notes.append("Draw.io 版按四层色带排布：应用层内运行时在上、模块在下；实线为调用/读写与备份，虚线为部署、审计依赖（应用服务运行于部署编排、编排部署数据库、DB→日志走数据层下方通道、BE→日志走右侧通道）。")
    return {
        "mermaid": mermaid,
        "drawio_model": drawio_model,
        "notes": notes,
        "caption": "回答「系统如何分层、每一层用什么真实技术栈、运维与安全要素落在哪里」。",
        "entities": [],
        "features": list(ctx["feature_raws"]),
    }


# ---------------------------------------------------------------------------
# D4 顺序图
# ---------------------------------------------------------------------------

_SEQ_PRIORITY: list[tuple[str, re.Pattern | None]] = [
    ("order", re.compile(r"下单|订单|购买|支付|交易|结算|购物车")),
    ("reservation", re.compile(r"预约|借阅|借用|归还|排期|时段")),
    ("repair", re.compile(r"报修|维修|故障|工单")),
    ("publish", re.compile(r"发布|上架|投稿")),
    ("approval", re.compile(r"审批|审核")),
    ("review", re.compile(r"评价|评分|信用")),
    ("message", re.compile(r"消息|通知|私信|聊天")),
    ("generic", None),
]

_SEQ_CFG: dict[str, dict[str, str]] = {
    "order": {
        "svc": "交易服务", "endpoint": "POST /api/orders", "user_action": "填写订单并提交",
        "query": "查询商品与库存", "write": "写入订单、扣减库存", "success": "返回订单编号",
        "success_ui": "展示下单成功",
    },
    "reservation": {
        "svc": "预约服务", "endpoint": "POST /api/reservations", "user_action": "选择设备与时段并提交预约",
        "query": "查询设备与可预约时段", "write": "写入预约记录、锁定设备", "success": "返回预约编号",
        "success_ui": "展示预约成功",
    },
    "repair": {
        "svc": "报修服务", "endpoint": "POST /api/repairs", "user_action": "填写故障信息并提交报修",
        "query": "查询设备与历史报修", "write": "写入报修单、更新设备状态", "success": "返回报修单号",
        "success_ui": "展示报修提交成功",
    },
    "publish": {
        "svc": "发布服务", "endpoint": "POST /api/items", "user_action": "填写发布信息并提交",
        "query": "校验分类与敏感词", "write": "写入发布记录与审核任务", "success": "返回发布编号",
        "success_ui": "展示发布成功",
    },
    "approval": {
        "svc": "审批服务", "endpoint": "POST /api/approvals", "user_action": "提交审批申请",
        "query": "校验申请与审批规则", "write": "写入审批记录、更新申请状态", "success": "返回审批结果",
        "success_ui": "展示审批结果",
    },
    "review": {
        "svc": "评价服务", "endpoint": "POST /api/reviews", "user_action": "填写评价并提交",
        "query": "校验订单与评价资格", "write": "写入评价记录、更新信用分", "success": "返回评价编号",
        "success_ui": "展示评价成功",
    },
    "message": {
        "svc": "消息服务", "endpoint": "POST /api/messages", "user_action": "编辑消息并发送",
        "query": "校验接收人与会话", "write": "写入消息记录、更新未读计数", "success": "返回消息编号",
        "success_ui": "展示发送成功",
    },
    "generic": {
        "svc": "业务服务", "endpoint": "POST /api/records", "user_action": "填写业务表单并提交",
        "query": "校验业务规则与数据权限", "write": "写入业务记录", "success": "返回业务编号",
        "success_ui": "展示操作成功",
    },
}


def _pick_scenario(features: list[dict]) -> tuple[str, dict]:
    for key, pattern in _SEQ_PRIORITY:
        if pattern is None:
            continue
        for feat in features:
            if pattern.search(feat["raw"]):
                return key, feat
    return "generic", features[0]


def _build_sequence(ctx: dict) -> dict:
    st = ctx["stack"]
    ss = _stack_short(ctx)
    short = ctx["name"]
    scenario, core_feat = _pick_scenario(ctx["features"])
    cfg = _SEQ_CFG[scenario]
    core_label = core_feat["label"]
    fe_tech = _clean(st["frontend_stack"]["label"], 22)
    be_tech = _clean(st["backend_stack"]["label"], 22)
    db_label = _clean(st["database"]["label"], 18)

    lead_actor = ctx["actors"][0]
    actor_alias = _seq_alias(lead_actor["label"], 16)
    participants = [
        {"id": "U", "label": actor_alias, "kind": "actor"},
        {"id": "FE", "label": f"前端 · {ss['fe_short']}", "kind": "fe"},
        {"id": "BE", "label": f"后端 · {ss['be_short']}", "kind": "be"},
        {"id": "SVC", "label": cfg["svc"], "kind": "svc"},
        {"id": "DB", "label": db_label, "kind": "db"},
        {"id": "LOG", "label": "日志与审计", "kind": "log"},
    ]

    rows: list[dict] = []

    def msg(src: str, dst: str, text: str, dashed: bool = False) -> None:
        rows.append({"type": "msg", "from": src, "to": dst, "text": text, "dashed": dashed})

    msg("U", "FE", cfg["user_action"])
    msg("FE", "BE", f'{cfg["endpoint"]}（携带令牌）')
    rows.append({"type": "self", "actor": "BE", "text": "参数校验 + 鉴权（RBAC）"})
    msg("BE", "SVC", f'调用{cfg["svc"]}')
    msg("SVC", "DB", f'开启事务，{cfg["query"]}')
    msg("DB", "SVC", "返回查询结果", dashed=True)
    rows.append({"type": "alt", "text": "校验通过"})
    msg("SVC", "DB", cfg["write"])
    msg("DB", "SVC", "返回写入结果", dashed=True)
    msg("SVC", "DB", "提交事务")
    msg("SVC", "BE", cfg["success"], dashed=True)
    msg("BE", "LOG", "记录脱敏审计日志（traceId）")
    msg("BE", "FE", "201 Created", dashed=True)
    msg("FE", "U", cfg["success_ui"], dashed=True)
    rows.append({"type": "else", "text": "校验失败或异常"})
    msg("SVC", "DB", "回滚事务")
    msg("DB", "SVC", "回滚完成", dashed=True)
    msg("BE", "LOG", "记录异常日志（traceId，脱敏）")
    msg("BE", "FE", "409 / 422 错误码", dashed=True)
    msg("FE", "U", "提示失败原因", dashed=True)
    rows.append({"type": "end"})
    rows.append({
        "type": "note",
        "over": "U,LOG",
        "text": "traceId 贯穿全链路；手机号、证件号等敏感字段脱敏后落日志",
    })

    # ---- Mermaid ----
    lines = ["sequenceDiagram", "  autonumber"]
    for p in participants:
        lines.append(f'  participant {p["id"]} as {p["label"]}')
    for row in rows:
        rtype = row["type"]
        if rtype == "note":
            lines.append(f'  Note over {row.get("over", "U,LOG")}: {row["text"]}')
        elif rtype == "self":
            lines.append(f'  {row["actor"]}->>{row["actor"]}: {row["text"]}')
        elif rtype == "alt":
            lines.append(f'  alt {row["text"]}')
        elif rtype == "else":
            lines.append(f'  else {row["text"]}')
        elif rtype == "end":
            lines.append("  end")
        else:
            arrow = "-->>" if row.get("dashed") else "->>"
            lines.append(f'  {row["from"]}{arrow}{row["to"]}: {row["text"]}')
    mermaid = "\n".join(lines)

    # ---- DrawIO model（只收消息与注释行；alt/else/end 由 Mermaid 显式表达） ----
    drawio_rows = [dict(r) for r in rows if r["type"] in ("msg", "self", "note")]
    drawio_model = {
        "title": f"{_IDS['sequence']} {_TITLES['sequence']} · {short}",
        "participants": participants,
        "rows": drawio_rows,
    }

    notes = [
        f"主线功能：{core_label}（按 scope 关键词自动判定；A04 可改为其他核心流程）。",
        f"链路：{actor_alias} → 前端（{fe_tech}）→ 后端（{be_tech}）→ {cfg['svc']} → {db_label} → 日志与审计；接口路径、状态码为示意，最终以 API 设计为准。",
        "Mermaid 版用 alt / else 显式表达成功与异常分支；Draw.io 版以生命线 + 时间 y 排列消息，成功/异常分支的消息按文本顺序依次排布（可在 Draw.io 中调整位置或补充泳道注释）。",
        "鉴权与参数校验在进入业务服务前完成；成功分支提交事务、异常分支回滚；traceId 贯穿全链路，手机号、证件号等敏感字段脱敏后写日志。",
    ]
    if ctx["defaulted"]:
        notes.append("技术栈含默认值（详见 D3 架构图 notes），图中按默认值呈现。")

    caption = f"回答「{core_label}这条主线如何按时间顺序完成」：展示鉴权、事务、异常分支与脱敏审计。"
    return {
        "mermaid": mermaid,
        "drawio_model": drawio_model,
        "notes": notes,
        "caption": caption,
        "entities": [],
        "features": [core_feat["raw"]],
    }


# ---------------------------------------------------------------------------
# D5 概念 ER 图
# ---------------------------------------------------------------------------

# 内置属性库：中文实体名 -> (规范英文名, [(类型, 字段, 键, 注释), ...])
# 属性注释不含 ASCII 双引号 / 斜杠 / 冒号，避免破坏 erDiagram 与 html 卡片。
_ER_LIBRARY: dict[str, tuple[str, list[tuple[str, str, str, str]]]] = {
    "用户": ("USER", [
        ("int", "id", "PK", "主键"),
        ("string", "username", "", "登录名"),
        ("string", "name", "", "姓名或昵称"),
        ("string", "role", "", "角色"),
        ("string", "phone", "", "手机号，脱敏存储"),
        ("string", "status", "", "状态"),
        ("datetime", "created_at", "", "创建时间"),
    ]),
    "商品": ("PRODUCT", [
        ("int", "id", "PK", "主键"),
        ("string", "title", "", "标题"),
        ("string", "description", "", "描述"),
        ("decimal", "price", "", "价格"),
        ("string", "status", "", "状态，如在售或已下架"),
        ("int", "category_id", "FK", "所属分类"),
        ("int", "seller_id", "FK", "发布用户"),
        ("datetime", "created_at", "", "发布时间"),
    ]),
    "订单": ("ORDER", [
        ("int", "id", "PK", "主键"),
        ("string", "order_no", "", "订单编号"),
        ("int", "buyer_id", "FK", "买家"),
        ("int", "product_id", "FK", "商品"),
        ("decimal", "amount", "", "金额"),
        ("string", "status", "", "状态，如待支付或已完成"),
        ("datetime", "created_at", "", "下单时间"),
        ("datetime", "paid_at", "", "支付时间"),
    ]),
    "评价": ("REVIEW", [
        ("int", "id", "PK", "主键"),
        ("int", "order_id", "FK", "订单"),
        ("int", "reviewer_id", "FK", "评价人"),
        ("int", "score", "", "评分，1 至 5"),
        ("string", "content", "", "评价内容"),
        ("datetime", "created_at", "", "评价时间"),
    ]),
    "消息": ("MESSAGE", [
        ("int", "id", "PK", "主键"),
        ("int", "sender_id", "FK", "发送人"),
        ("int", "receiver_id", "FK", "接收人"),
        ("string", "content", "", "消息内容"),
        ("string", "status", "", "状态，已读或未读"),
        ("datetime", "created_at", "", "发送时间"),
    ]),
    "分类": ("CATEGORY", [
        ("int", "id", "PK", "主键"),
        ("string", "name", "", "分类名称"),
        ("int", "parent_id", "FK", "父分类"),
        ("int", "sort_order", "", "排序值"),
        ("datetime", "created_at", "", "创建时间"),
    ]),
    "设备": ("DEVICE", [
        ("int", "id", "PK", "主键"),
        ("string", "name", "", "设备名称"),
        ("string", "asset_no", "", "资产编号"),
        ("string", "location", "", "存放位置"),
        ("string", "status", "", "状态，如空闲、借出或维修"),
        ("datetime", "created_at", "", "入库时间"),
    ]),
    "预约": ("RESERVATION", [
        ("int", "id", "PK", "主键"),
        ("int", "user_id", "FK", "预约人"),
        ("int", "device_id", "FK", "设备"),
        ("datetime", "start_at", "", "开始时间"),
        ("datetime", "end_at", "", "结束时间"),
        ("string", "status", "", "状态，如待审批、已通过或已归还"),
        ("datetime", "created_at", "", "创建时间"),
    ]),
    "报修": ("REPAIR", [
        ("int", "id", "PK", "主键"),
        ("int", "user_id", "FK", "报修人"),
        ("int", "device_id", "FK", "设备"),
        ("string", "description", "", "故障描述"),
        ("string", "status", "", "状态，如待处理、处理中或已完成"),
        ("datetime", "created_at", "", "报修时间"),
    ]),
    "审批": ("APPROVAL", [
        ("int", "id", "PK", "主键"),
        ("int", "reservation_id", "FK", "关联预约"),
        ("int", "approver_id", "FK", "审批人"),
        ("string", "result", "", "审批结果"),
        ("string", "comment", "", "审批意见"),
        ("datetime", "created_at", "", "审批时间"),
    ]),
}

# (左实体规范名, 右实体规范名, 基数, 中文关系标签)；左为「一」侧，右为「多」侧
_ER_RULES: list[tuple[str, str, str, str]] = [
    ("USER", "PRODUCT", "||--o{", "发布"),
    ("USER", "PRODUCT", "}o--o{", "收藏"),
    ("CATEGORY", "PRODUCT", "||--o{", "归类"),
    ("USER", "ORDER", "||--o{", "下单"),
    ("PRODUCT", "ORDER", "||--o{", "被下单"),
    ("ORDER", "REVIEW", "||--o{", "产生"),
    ("USER", "REVIEW", "||--o{", "撰写"),
    ("USER", "MESSAGE", "}o--o{", "收发"),
    ("USER", "DEVICE", "}o--o{", "借用"),
    ("USER", "RESERVATION", "||--o{", "发起"),
    ("DEVICE", "RESERVATION", "||--o{", "被预约"),
    ("USER", "REPAIR", "||--o{", "提交"),
    ("DEVICE", "REPAIR", "||--o{", "故障关联"),
    ("RESERVATION", "APPROVAL", "||--o{", "流转"),
    ("USER", "APPROVAL", "||--o{", "审批"),
]

_GENERIC_ATTRS: list[tuple[str, str, str, str]] = [
    ("int", "id", "PK", "主键"),
    ("string", "name", "", "名称"),
    ("string", "status", "", "状态"),
    ("datetime", "created_at", "", "创建时间"),
]


def _attrs_to_dicts(rows: list[tuple[str, str, str, str]]) -> list[dict]:
    return [{"type": t, "name": n, "key": k, "comment": c} for (t, n, k, c) in rows]


def _generic_attrs(has_user: bool, user_comment: str) -> list[tuple[str, str, str, str]]:
    rows = list(_GENERIC_ATTRS)
    if has_user:
        rows.insert(3, ("int", "user_id", "FK", user_comment))
    return rows


def _er_ref(name: str) -> str:
    """ER 实体引用：安全名裸写，含空格/括号/方括号/斜杠/& 等字符时加双引号（本地 v11 已验证）。"""
    if re.fullmatch(r"[A-Za-z0-9_\u4e00-\u9fff]+", name):
        return name
    return '"' + name.replace('"', "'") + '"'


def _build_er(ctx: dict) -> dict:
    short = ctx["name"]
    raw_entities = ctx["entities_raw"]

    records: list[dict] = []
    seen_names: set[str] = set()
    fallback_names: list[str] = []
    unknown_names: list[str] = []
    renamed_names: list[tuple[str, str]] = []

    def add_rec(raw: str, *, fallback: bool = False) -> dict | None:
        raw_clean = _as_text(raw).strip()
        if not raw_clean:
            return None
        lib = _ER_LIBRARY.get(raw_clean)
        base = _clean(raw_clean, 40)
        if not base:
            return None
        name = _uniq_label(base, seen_names)
        if raw_clean != name:
            renamed_names.append((raw_clean, name))
        if lib is not None:
            key = lib[0]
            attrs = list(lib[1])
            generic = False
        else:
            key = None
            attrs = []
            generic = True
            unknown_names.append(name)
        rec = {"name": name, "raw": raw_clean, "key": key, "generic": generic, "attrs": attrs,
               "fallback": fallback}
        records.append(rec)
        if fallback:
            fallback_names.append(name)
        return rec

    for raw in raw_entities:
        add_rec(raw)
    if not records:
        for base in ("用户", "业务记录", "操作日志"):
            add_rec(base, fallback=True)

    def _reindex() -> None:
        display_by_key: dict[str, str] = {}
        for rec in records:
            if rec["key"] and rec["key"] not in display_by_key:
                display_by_key[rec["key"]] = rec["name"]
        names_set = {rec["name"] for rec in records}
        return display_by_key, names_set  # type: ignore[return-value]

    relations: list[dict] = []

    def add_rel(left: str, right: str, card: str, label: str) -> None:
        if not left or not right or left == right:
            return
        names_set = {rec["name"] for rec in records}
        if left not in names_set or right not in names_set:
            return
        if any(r["left"] == left and r["right"] == right and r["label"] == label for r in relations):
            return
        relations.append({"left": left, "right": right, "card": card, "label": label})

    # 1) 内置关系规则
    display_by_key, _names = _reindex()
    for lk, rk, card, label in _ER_RULES:
        if lk in display_by_key and rk in display_by_key:
            add_rel(display_by_key[lk], display_by_key[rk], card, label)

    # 2) 未知实体：挂到「用户」或首个实体上（草稿关系）
    anchor = display_by_key.get("USER") or (records[0]["name"] if records else "")
    for rec in list(records):
        if not rec["generic"]:
            continue
        if rec["name"] == anchor:
            continue
        label = {"业务记录": "产生", "操作日志": "操作"}.get(rec["name"], "关联")
        add_rel(anchor, rec["name"], "||--o{", label)

    # 3) 关系不足 3 条时补充兜底实体与基础关系（保证 ER 图可读）
    if len(relations) < 3:
        for base in ("用户", "业务记录", "操作日志"):
            if base not in {rec["name"] for rec in records}:
                add_rec(base, fallback=True)
        display_by_key, _names = _reindex()
        anchor = display_by_key.get("USER") or (records[0]["name"] if records else "")
        linked = {r["left"] for r in relations} | {r["right"] for r in relations}
        for rec in list(records):
            if rec["name"] in ("业务记录", "操作日志") or rec["name"] in linked:
                continue
            if rec["name"] != anchor:
                add_rel(anchor, rec["name"], "||--o{", "关联")
        user_name = display_by_key.get("USER") or "用户"
        add_rel(user_name, "业务记录", "||--o{", "产生")
        add_rel(user_name, "操作日志", "||--o{", "操作")
        add_rel("业务记录", "操作日志", "||--o{", "记录")

    display_by_key, _names = _reindex()
    has_user = "USER" in display_by_key or "用户" in {rec["name"] for rec in records}

    # 最终实体（含属性）
    entities_out: list[dict] = []
    for i, rec in enumerate(records, 1):
        if rec["key"] is not None:
            attrs = list(rec["attrs"])
            generic = False
        else:
            user_comment = "操作用户" if rec["name"] in ("业务记录", "操作日志") else "关联用户"
            attrs = _generic_attrs(has_user, user_comment)
            generic = True
        entities_out.append({
            "id": f"e{i}",
            "name": rec["name"],
            "attrs": _attrs_to_dicts(attrs),
            "generic": generic,
        })

    # ---- Mermaid ----
    lines = ["erDiagram"]
    for ent in entities_out:
        lines.append(f"  {_er_ref(ent['name'])} {{")
        for attr in ent["attrs"]:
            key_part = f" {attr['key']}" if attr["key"] else ""
            comment = attr["comment"].replace('"', "'")
            if comment:
                lines.append(f'    {attr["type"]} {attr["name"]}{key_part} "{comment}"')
            else:
                lines.append(f'    {attr["type"]} {attr["name"]}{key_part}')
        lines.append("  }")
    for rel in relations:
        label = rel["label"].replace('"', "'")
        lines.append(f'  {_er_ref(rel["left"])} {rel["card"]} {_er_ref(rel["right"])} : "{label}"')
    mermaid = "\n".join(lines)

    # ---- DrawIO model ----
    drawio_model = {
        "title": f"{_IDS['er']} {_TITLES['er']} · {short}",
        "entities": entities_out,
        "relations": relations,
    }

    # ---- notes ----
    notes = [
        "实体属性来自内置属性库（USER / PRODUCT / ORDER / REVIEW / MESSAGE / CATEGORY / DEVICE / RESERVATION / REPAIR / APPROVAL）；未知实体使用通用字段，草稿，需按业务校准。",
        "关系为概念草稿（含多对多），物理外键与中间表以 A05 数据库设计为准。",
        "Mermaid 实体名含空格、括号、方括号、斜杠或 & 等字符时自动加双引号（本地 v11 渲染验证），引号内保留原名；Draw.io 版为可编辑草稿，自动网格布局可能出现连线交叉，可拖动调整，布局以 Mermaid 为准。",
    ]
    for name in unknown_names:
        notes.append(f"未知实体「{name}」使用通用字段（id / name / status / created_at 等），草稿，需按业务校准。")
    if renamed_names:
        shown = "；".join(f"「{raw}」→「{name}」" for raw, name in renamed_names[:6])
        more = f" 等共 {len(renamed_names)} 个" if len(renamed_names) > 6 else ""
        notes.append(
            f"实体原名与图中展示名不同（含引号 / 尖括号 / 分号等已安全全角化，或超长截断）：{shown}{more}；"
            "原名已保留在此 notes 与项目输入 entities 中。"
        )
    if fallback_names:
        notes.append(f"实体为空或关系不足，已补充兜底实体：{'、'.join(_dedupe(fallback_names))}（草稿，需按业务校准）。")
    if ctx["truncated"]:
        notes.append("部分超长实体名已截断（以 … 结尾），完整文本见 entities 字段。")

    caption = "回答「业务中有哪些实体、它们如何关联」：概念 ER 草稿，作为数据库设计与接口字段的共同参照。"
    return {
        "mermaid": mermaid,
        "drawio_model": drawio_model,
        "notes": notes,
        "caption": caption,
        "entities": [ent["name"] for ent in entities_out],
        "features": [],
    }


# ---------------------------------------------------------------------------
# 对外入口
# ---------------------------------------------------------------------------

_BUILDERS = {
    "use_case": _build_use_case,
    "module": _build_module,
    "architecture": _build_architecture,
    "sequence": _build_sequence,
    "er": _build_er,
}


def build_diagrams(project: dict) -> list[dict]:
    """把已脱敏项目字典转成 5 张图纸（固定顺序：use_case → module → architecture → sequence → er）。

    Args:
        project: 已脱敏项目字典；不读取 ``raw_notes`` 等未声明字段，不访问外部状态。

    Returns:
        长度为 5 的 list[dict]，每项字段：
        ``key / id / no / title / kind / caption / mermaid / drawio / drawio_filename /
        validation / notes / entities / features``。
        ``validation`` 为 ``{"ok": bool, "issues": list[str]}``，存在非阻断提示时附带
        ``"warnings": list[str]``；``issues`` 以 ``Mermaid：`` / ``DrawIO：`` 标明来源。

    Raises:
        ValueError: 仅当图纸 key 配置错误时（正常输入不会触发；空值均有兜底）。
    """
    project = project if isinstance(project, dict) else {}
    ctx = _build_context(project)
    results: list[dict] = []
    for spec in _DIAGRAM_SPECS:
        key = spec["key"]
        built = _BUILDERS[key](ctx)
        mermaid = built["mermaid"]
        drawio_model = built["drawio_model"]
        try:
            drawio_xml = build_drawio(key, drawio_model)
            drawio_issues: list[str] = []
        except Exception as exc:  # pragma: no cover - 布局 bug 的兜底，不阻断其余图纸
            drawio_xml = None
            drawio_issues = [f"DrawIO 生成失败：{exc}"]

        mermaid_validation = validate_mermaid(mermaid)
        if drawio_xml is not None:
            drawio_validation = validate_drawio(
                drawio_xml,
                min_vertices=spec["min_vertices"],
                min_edges=spec["min_edges"],
            )
        else:
            drawio_validation = {"ok": False, "issues": [], "warnings": [], "stats": {}}

        issues = [f"Mermaid：{i}" for i in mermaid_validation.get("issues", [])]
        issues += [f"DrawIO：{i}" for i in drawio_issues]
        issues += [f"DrawIO：{i}" for i in drawio_validation.get("issues", [])]
        warnings = [f"Mermaid：{w}" for w in mermaid_validation.get("warnings", [])]
        warnings += [f"DrawIO：{w}" for w in drawio_validation.get("warnings", [])]

        validation: dict[str, Any] = {"ok": not issues, "issues": issues}
        if warnings:
            validation["warnings"] = warnings

        results.append({
            "key": key,
            "id": spec["id"],
            "no": spec["no"],
            "title": spec["title"],
            "kind": key,
            "caption": built["caption"],
            "mermaid": mermaid,
            "drawio": drawio_xml,
            "drawio_filename": spec["filename"],
            "validation": validation,
            "notes": built["notes"],
            "entities": built["entities"],
            "features": built["features"],
        })
    return results


__all__ = ["build_diagrams", "DIAGRAM_ORDER"]
