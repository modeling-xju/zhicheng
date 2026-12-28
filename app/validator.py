"""提示词质量校验（确定性规则引擎）。

质量门禁分两级：
- fail：必须修复（结构缺失、敏感原文泄漏、占位符、跨项目串数据、明显超预算、核心产物/技术栈缺失等）；
- warn：建议关注（略超预算、课程档位/评分点提示不充分等）。

评分：100 - fail*20 - warn*5，最低 0；无 fail 且无 warn → pass；无 fail 有 warn → warn；有 fail → fail。
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from . import prompt_cache, registry
from .engine import masking as masking_engine
from .engine import mermaid as mermaid_engine

CHECK_LABELS = {
    "structure": "结构完整",
    "role": "角色与任务清晰",
    "context_binding": "项目上下文绑定",
    "no_pii": "敏感信息未回显",
    "no_cross_project": "无跨项目串数据",
    "rubric_coverage": "评分点与门禁覆盖",
    "produces_coverage": "产物覆盖",
    "trace": "ID 与交接可追溯",
    "upstream": "上游依据完整",
    "budget": "预算内（建议）",
    "length": "长度硬上限",
    "stack": "技术栈锁定",
    "course_alignment": "课程标准对齐",
    "placeholders": "无未替换占位符",
    "cache_prefix": "共享缓存前缀",
    "diagram_syntax": "图纸语法",
    "ai": "AI 润色状态",
}

# 技术栈识别词（任一命中即可）
STACK_MARKERS = {
    "frontend_stack": {
        "vue3": ["Vue 3", "Vue3", "Vue"],
        "react": ["React 18", "React"],
        "uni": ["uni-app", "uniapp"],
        "vanilla": ["原生 HTML", "原生"],
    },
    "backend_stack": {
        "stdlib": ["Python 标准库", "标准库", "http.server", "sqlite3"],
        "fastapi": ["FastAPI"],
        "spring": ["Spring Boot", "Spring"],
        "flask": ["Flask"],
        "express": ["Express", "Node.js"],
    },
    "database": {
        "postgres": ["PostgreSQL", "Postgres"],
        "mysql": ["MySQL"],
        "sqlite": ["SQLite"],
    },
}

# 部署方式识别词（用于检测“选了本地单机却要求 Nginx/Docker”这类冲突）
DEPLOY_MARKERS = {
    "docker": ["Docker Compose", "Docker", "Kubernetes", "容器编排", "容器化"],
    "server": ["systemd", "Nginx", "Linux 单机"],
    "cloud": ["云服务器", "云主机", "阿里云", "腾讯云", "AWS", "ECS", "对象存储"],
    "serverless": ["Serverless", "云函数", "Vercel", "Netlify"],
    "local": ["本地单机进程", "python run.py", "本机直接运行"],
}

_STACK_BREAK_RE = re.compile(r"[。；;\n]")
_STACK_NEG_RE = re.compile(
    r"(?:不引入|不使用|不采用|不依赖|不需要|不启用|不用|不得使用|禁止|避免|无需|"
    r"零第三方|零依赖|无\s*(?:需)?|没有|非|不是|不选|不运行|不部署|不提供)"
)


def _stack_negated(text: str, pos: int) -> bool:
    """命中词是否处于同一小句的否定/排除语境（如「不依赖 Nginx/容器」）。"""
    cut = 0
    for m in _STACK_BREAK_RE.finditer(text, 0, pos):
        cut = m.end()
    return bool(_STACK_NEG_RE.search(text[cut:pos]))


def _unnegated_hits(markers: list[str], text: str) -> list[str]:
    hits: list[str] = []
    for marker in markers:
        for m in re.finditer(re.escape(marker), text):
            if not _stack_negated(text, m.start()):
                hits.append(marker)
                break
    return hits


# 只扫描显式声明栈/约束的行；项目背景里的举例（如「Vue/React/uni/vanilla」）
# 和禁止事项里的反例（如「SQLite 不得写 MySQL 语法」）不应算作技术栈冲突。
_STACK_DECL_RE = re.compile(
    r"(?:技术栈锁定|技术栈|与声明栈|STACK|栈|前端|后端|数据库|部署)\s*[*_`）)]*\s*[：:]"
    r"|\|\s*(?:技术栈|STACK)\s*\|"
)


def _stack_decl_text(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if _STACK_DECL_RE.search(line))


def _stack_issues(agent: dict, data: dict, text: str) -> tuple[list[str], list[str]]:
    """返回 (缺失的已选栈, 冲突的未选栈)。冲突检测限定在显式栈声明行内。"""
    stack_fields = [field for field in ("frontend_stack", "backend_stack", "database") if field in agent["fields"]]
    stack_missing: list[str] = []
    for field in stack_fields:
        value = str(data.get(field, ""))
        markers = STACK_MARKERS.get(field, {}).get(value)
        if markers and not any(marker in text for marker in markers):
            stack_missing.append(registry.option_label(field, value))
    decl_text = _stack_decl_text(text)
    conflict_notes: list[str] = []
    for field in ("frontend_stack", "backend_stack", "database", "deployment"):
        if field not in agent["fields"]:
            continue
        selected = str(data.get(field, ""))
        if not selected:
            continue
        marker_map = DEPLOY_MARKERS if field == "deployment" else STACK_MARKERS.get(field, {})
        if not marker_map:
            continue
        for value, markers in marker_map.items():
            if value == selected:
                continue
            hits = _unnegated_hits(markers, decl_text)
            if hits:
                conflict_notes.append(
                    f"未选 {registry.option_label(field, value)}，却出现「{'、'.join(hits)}」"
                )
    return stack_missing, conflict_notes


REQUIRED_SECTIONS = [
    ("## 1. 角色", "角色"),
    ("## 2. 项目上下文", "项目上下文"),
    ("## 3. 上游依据", "上游依据"),
    ("## 4. 本阶段任务", "本阶段任务"),
    ("## 5. 评分点与门禁", "评分点与门禁"),
    ("## 6. 强制约束", "强制约束"),
    ("## 7. 输出格式", "输出格式"),
    ("## 8. 验收清单", "验收清单"),
    ("## 9. 禁止事项", "禁止事项"),
    ("## 10. 下一步", "下一步"),
]


def _check(code: str, status: str, message: str) -> dict:
    return {
        "code": code,
        "label": CHECK_LABELS.get(code, code),
        "status": status,
        "message": message,
    }


def _text_of(compiled: dict) -> str:
    return compiled.get("text", "")


def _in_budget(tokens: int, budget: int) -> tuple[str, str]:
    if budget <= 0:
        return "warn", "未设置预算，无法判断长度"
    if tokens <= budget:
        return "pass", f"约 {tokens} tokens，在预算 {budget} 内"
    if tokens <= int(budget * 1.15):
        return "warn", f"约 {tokens} tokens，超出预算 {budget}（{tokens - budget} tokens，未超过 15% 容差）；建议压缩解释性文字"
    return "fail", f"约 {tokens} tokens，超过预算 {budget} 的 15% 容差（上限 {int(budget * 1.15)}）；请压缩或上调预算"


_CROSS_EXCLUDE_RE = re.compile(
    r"(?:不得|禁止|不可|不能|不应|严禁|勿|不要|避免|不)[^。；;\n]{0,28}"
    r"(?:覆盖|修改|重置|改动|触碰|影响|删除|写入|读取|引用|使用|评测|导出|纳入|污染|混用)"
    r"|(?:不覆盖|不修改|不重置|不影响|不触碰|不删除|不引用|不纳入|不写入|不回写)"
    r"|保留|隔离|真实项目|原有项目|生产(?:库|数据|环境)|排除|除[^。；;\n]{0,24}外"
)


def _is_excluded_reference(text: str, start: int, end: int) -> bool:
    """判断命中的其他项目编号/名称是否处于“隔离/不得触碰/保留真实项目”的约束语境。

    合规条款常写「真实项目数据（ZC-2604、ZC-2605 等）不得被评测或重置操作覆盖」，
    这类引用是隔离要求，不是串项目；只有真正引用他项目数据/设计/命名时才应报错。
    """
    lo = max(0, start - 36)
    hi = min(len(text), end + 36)
    return bool(_CROSS_EXCLUDE_RE.search(text[lo:hi]))


def validate_prompt(
    record: dict,
    agent_key: str,
    compiled: dict,
    prepared: dict,
    *,
    source: dict | None = None,
    store=None,
) -> dict:
    """对一条已编译提示词做质量检查，返回 quality 结构。"""
    agent = registry.AGENTS[agent_key]
    text = _text_of(compiled)
    ctx = compiled.get("ctx")
    tokens = int(compiled.get("tokens", 0))
    budget = int(compiled.get("budget", 0))
    checks: list[dict] = []

    # 1. 结构完整
    missing = [label for heading, label in REQUIRED_SECTIONS if heading not in text]
    if "交接摘要" not in text:
        missing.append("交接摘要")
    if "ZC-BIND" not in text:
        missing.append("绑定注释（ZC-BIND）")
    checks.append(
        _check(
            "structure",
            "pass" if not missing else "fail",
            "10 个骨架章节、交接摘要与绑定注释齐全" if not missing else "缺少：" + "、".join(missing),
        )
    )

    # 1b. 共享缓存前缀（提示词缓存命中契约）
    cache_parsed = prompt_cache.parse_cache_prefix(text)
    cache_ok = bool(
        cache_parsed
        and cache_parsed.get("at_start")
        and int(cache_parsed.get("prefix_tokens") or 0) > 0
        and prompt_cache.is_cache_key(str(cache_parsed.get("key") or ""))
    )
    if cache_ok:
        cache_msg = (
            f"文首共享缓存前缀完整（{cache_parsed['prefix_tokens']} tokens，"
            f"键 {cache_parsed['key']}），同项目共享快照 13 条逐字复用"
        )
    else:
        cache_msg = "文首缺少合法 ZC-CACHE 共享缓存前缀（或标记损坏/被移动），会降低 LLM 前缀缓存命中"
    checks.append(_check("cache_prefix", "pass" if cache_ok else "fail", cache_msg))

    # 2. 角色与任务（V3.1：角色声明在共享缓存前缀之后的标题与第 1 节）
    role_ok = agent["name"] in text and agent["id"] in text
    checks.append(
        _check(
            "role",
            "pass" if role_ok else "fail",
            f"标题与第 1 节已声明 {agent['id']} {agent['name']} 的角色与阶段任务" if role_ok else f"未出现 {agent['id']} / {agent['name']}",
        )
    )

    # 3. 项目上下文绑定
    pname = str(record.get("data", {}).get("name", ""))
    code = str(record.get("code", ""))
    bound_ok = bool(pname and pname in text and code and code in text)
    checks.append(
        _check(
            "context_binding",
            "pass" if bound_ok else "fail",
            f"已绑定项目「{pname}」与编号 {code}" if bound_ok else "提示词未同时出现项目名称与项目编号，可能未绑定上下文",
        )
    )

    # 4. 敏感信息未回显
    raw_values = prepared.get("raw_values") or []
    leaked = [value for value in raw_values if value and value in text]
    if leaked:
        preview = "、".join(value[:4] + "…" for value in leaked[:5])
        checks.append(_check("no_pii", "fail", f"检测到 {len(leaked)} 个原始敏感值回显（{preview}）；必须使用脱敏值"))
    else:
        masking = prepared.get("masking") or {}
        if masking.get("has_sensitive"):
            checks.append(_check("no_pii", "pass", f"项目含敏感信息，已自动脱敏 {masking.get('count', 0)} 处；原文未进入提示词"))
        else:
            checks.append(_check("no_pii", "pass", "未检出敏感原文，提示词仅使用虚构/脱敏数据"))

    # 5. 无跨项目串数据
    own_id = record.get("id", "")
    marker_ok = f"project={own_id}" in text and f"code={code}" in text
    foreign_codes = sorted({
        m.group(0)
        for m in re.finditer(r"ZC-\d{2,4}", text)
        if m.group(0) != code and not _is_excluded_reference(text, m.start(), m.end())
    })
    foreign_names: list[str] = []
    own_name = str((record.get("data") or {}).get("name", ""))
    if store is not None:
        try:
            for other in store.list_projects():
                if other.get("id") != own_id:
                    other_name = str((other.get("data") or {}).get("name", ""))
                    if not other_name or len(other_name) < 4:
                        continue
                    # 社区 Fork 会沿用/派生原名（如「X（Fork）」），同源项目不算跨项目串数。
                    if own_name and (
                        other_name == own_name
                        or own_name in other_name
                        or other_name in own_name
                    ):
                        continue
                    hits = [m.start() for m in re.finditer(re.escape(other_name), text)]
                    if any(not _is_excluded_reference(text, pos, pos + len(other_name)) for pos in hits):
                        foreign_names.append(other_name)
        except Exception:  # noqa: BLE001 - 校验不应因旁路查询失败而中断
            foreign_names = []
    cross_ok = marker_ok and not foreign_codes and not foreign_names
    if cross_ok:
        checks.append(_check("no_cross_project", "pass", f"绑定注释与项目编号一致（{code}），未发现其他项目数据"))
    else:
        parts = []
        if not marker_ok:
            parts.append("绑定注释缺失或项目 ID 不匹配")
        if foreign_codes:
            parts.append("出现其他项目编号：" + "、".join(foreign_codes))
        if foreign_names:
            parts.append("出现其他项目名称：" + "、".join(foreign_names))
        checks.append(_check("no_cross_project", "fail", "；".join(parts)))

    # 6. 评分点与门禁覆盖
    profile = str(record.get("data", {}).get("course_profile", "dual"))
    course_items = registry.rubric_for_profile(profile, agent["rubric"])
    gate_items = registry.gates_for(agent["gates"])
    missing_codes = [item["code"] for item in course_items + gate_items if item["code"] not in text]
    if missing_codes:
        checks.append(_check("rubric_coverage", "fail", "缺少评分点/门禁代码：" + "、".join(missing_codes)))
    else:
        checks.append(
            _check(
                "rubric_coverage",
                "pass",
                f"覆盖课程评分点 {len(course_items)} 项、工程门禁 {len(gate_items)} 项",
            )
        )

    # 7. 产物覆盖
    missing_produces = []
    for produce in agent.get("produces", []):
        pid = produce.get("id", "")
        label = produce.get("label", "")
        if pid and pid in text:
            continue
        if label and label in text:
            continue
        # 允许“产出 ID 列表”场景：仅 ID 前缀出现（如 REQUIREMENTS、ER、API）
        if pid and any(part and part in text for part in re.split(r"[/／、,，\s]+", pid)):
            continue
        missing_produces.append(f"{pid} {label}".strip())
    checks.append(
        _check(
            "produces_coverage",
            "pass" if not missing_produces else "fail",
            f"覆盖全部 {len(agent.get('produces', []))} 项产物" if not missing_produces else "缺少产物落点：" + "、".join(missing_produces),
        )
    )

    # 8. ID 与交接追溯
    has_handoff = "交接摘要" in text
    has_id = bool(re.search(r"[A-Z]{2,5}-[A-Z0-9]{2,}", text))
    trace_ok = has_handoff and has_id
    checks.append(
        _check(
            "trace",
            "pass" if trace_ok else "warn",
            "含交接摘要与稳定 ID 约定，便于上下游追溯" if trace_ok else "交接摘要或稳定 ID 约定不充分，建议补充追溯映射",
        )
    )

    # 9. 上游依据
    deps = agent.get("deps", [])
    missing_upstream = []
    for dep in deps:
        dep_agent = registry.AGENTS[dep]
        if dep_agent["name"] not in text and dep_agent["id"] not in text:
            missing_upstream.append(f"{dep_agent['id']} {dep_agent['name']}")
    if not deps:
        checks.append(_check("upstream", "pass", "流水线起点，无上游依赖"))
    elif missing_upstream:
        checks.append(_check("upstream", "fail", "未引用上游：" + "、".join(missing_upstream)))
    else:
        checks.append(_check("upstream", "pass", f"已列出并引用 {len(deps)} 个上游依赖"))

    # 10/11. 预算与长度
    budget_status, budget_msg = _in_budget(tokens, budget)
    if budget_status == "fail":
        checks.append(_check("budget", "warn", f"已超出预算 {budget}（当前约 {tokens} tokens）"))
        checks.append(_check("length", "fail", budget_msg))
    elif budget_status == "warn":
        checks.append(_check("budget", "warn", budget_msg))
        checks.append(_check("length", "pass", f"在预算 {budget} 的 15% 容差内"))
    else:
        checks.append(_check("budget", "pass", budget_msg))
        checks.append(_check("length", "pass", f"在预算 {budget} 内"))

    # 12. 技术栈锁定与冲突
    data = record.get("data", {})
    stack_fields = [field for field in ("frontend_stack", "backend_stack", "database") if field in agent["fields"]]
    stack_missing, conflict_notes = _stack_issues(agent, data, text)
    if not stack_fields and not conflict_notes:
        checks.append(_check("stack", "pass", "本环节不直接绑定技术栈字段"))
    elif stack_missing or conflict_notes:
        notes = []
        if stack_missing:
            notes.append("未体现已选技术栈：" + "、".join(stack_missing))
        if conflict_notes:
            notes.append("技术栈/部署冲突：" + "；".join(conflict_notes))
        checks.append(_check("stack", "fail", "；".join(notes)))
    else:
        checks.append(_check("stack", "pass", "已对齐声明的技术栈：" + "、".join(registry.option_label(f, str(data.get(f, ""))) for f in stack_fields)))

    # 13. 课程标准对齐
    aligned_ok = True
    align_notes: list[str] = []
    if profile in ("dual", "se"):
        if "软件工程" not in text:
            aligned_ok = False
            align_notes.append("未出现「软件工程」标准")
    if profile in ("dual", "pm"):
        if "项目管理" not in text and "PMBOK" not in text:
            aligned_ok = False
            align_notes.append("未出现「项目管理 / PMBOK」标准")
    checks.append(
        _check(
            "course_alignment",
            "pass" if aligned_ok else "warn",
            f"已对齐课程档位：{registry.option_label('course_profile', profile)}" if aligned_ok else "；".join(align_notes),
        )
    )

    # 14. 占位符
    placeholder_hits = [p for p in ("{{", "}}", "TODO", "TBD", "[待填写]", "[待补充]") if p in text]
    checks.append(
        _check(
            "placeholders",
            "pass" if not placeholder_hits else "fail",
            "未发现未替换占位符" if not placeholder_hits else "发现未替换占位符：" + "、".join(placeholder_hits),
        )
    )

    # 15. 图纸语法
    if agent_key == "diagrams":
        blocks = re.findall(r"```mermaid\s*\n(.*?)```", text, flags=re.S)
        issues: list[str] = []
        for idx, block in enumerate(blocks, start=1):
            result = mermaid_engine.validate_mermaid(block)
            if not result.get("ok"):
                issues.extend(f"第 {idx} 段：{msg}" for msg in result.get("issues", [])[:3])
        syntax_ok = not issues
        checks.append(
            _check(
                "diagram_syntax",
                "pass" if syntax_ok else "warn",
                "未内嵌 Mermaid 代码块（由图纸工坊单独产出并校验）；提示词已要求 Mermaid/DrawIO 交付" if not blocks and syntax_ok else (
                    f"内嵌 {len(blocks)} 段 Mermaid 代码块，语法校验通过" if syntax_ok else "内嵌 Mermaid 语法问题：" + "；".join(issues[:4])
                ),
            )
        )
    else:
        checks.append(_check("diagram_syntax", "pass", "本环节不直接产出图纸语法"))

    # 16. AI 状态
    src = source or {}
    if src.get("ai"):
        checks.append(_check("ai", "pass", f"AI 润色已生效（{src.get('provider', 'llm')} / {src.get('model', '—')}）"))
    elif src.get("requested_ai") and src.get("fallback_reason"):
        checks.append(_check("ai", "warn", f"已请求 AI 润色但自动回退规则引擎：{src.get('fallback_reason')}"))
    else:
        checks.append(_check("ai", "pass", "本地规则引擎确定性生成（未请求 AI 润色）"))

    failed = sum(1 for c in checks if c["status"] == "fail")
    warnings = sum(1 for c in checks if c["status"] == "warn")
    score = max(0, 100 - failed * 20 - warnings * 5)
    status = "fail" if failed else ("warn" if warnings else "pass")
    return {
        "status": status,
        "score": score,
        "warnings": warnings,
        "failed": failed,
        "checks": checks,
        "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "tokens": tokens,
        "budget": budget,
        "engine": "deterministic",
    }


def quality_brief(quality: dict | None) -> dict:
    """列表/摘要用的轻量质检信息。"""
    quality = quality or {}
    return {
        "status": quality.get("status", "pending"),
        "score": quality.get("score", 0),
        "warnings": quality.get("warnings", 0),
        "failed": quality.get("failed", 0),
    }


__all__ = ["validate_prompt", "quality_brief", "CHECK_LABELS"]
