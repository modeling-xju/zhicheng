"""content-a 自测辅助：构造三套项目 × 三档上下文，并做内容体检。

这是 `tests/test_content_a.py` 的配套模块（可在测试中直接 import，也可单独运行预览）：

    python tests/_preview_content_a.py

不写临时文件到仓库：每个 (项目, 档位) 使用独立的内存 SQLite Store。
"""

from __future__ import annotations

import copy
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import compiler as compiler_module  # noqa: E402
from app import registry  # noqa: E402
from app.content import common  # noqa: E402
from app.services import normalize_settings  # noqa: E402
from app.store import Store  # noqa: E402

DETAILS = ["concise", "standard", "detailed"]
BUDGETS = dict(registry.DETAIL_BUDGETS)
KEYS = ["privacy", "requirements", "evm", "diagrams", "database"]

# 全部测试用敏感值：主/第二项目模板本身不含 PII，自定义边界项目 raw_notes 含这些值。
PII_VALUES = [
    "林晓雨",
    "13800138000",
    "lin.xiaoyu@example.edu.cn",
    "13912345678",
    "wangxm@example.edu.cn",
    "2023123456",
    "王小明",
]
OTHER_PROJECT_NAMES = {
    "main": "拾光集市",
    "lab": "实验室设备预约",
    "custom": "校园咖啡预约取餐",
}

_CACHE: dict[tuple[str, str, str], tuple[Store, dict]] = {}


def load_builders():
    """加载 A01–A05（及实际可用模块）的 Builder 映射。"""
    return compiler_module.load_builders()


def template_project(index: int, code: str | None = None) -> dict:
    """模板项目（0=拾光集市 双标准；1=实验室设备预约 软工）。"""
    template = registry.PROJECT_TEMPLATES[index]
    data = copy.deepcopy(template["data"])
    default_code = "ZC-2601" if index == 0 else "ZC-2602"
    return {**data, "code": code or default_code}


def custom_project() -> dict:
    """边界项目：空 scope/entities/target_users，raw_notes 含真实格式 PII，SQLite 栈。"""
    data = copy.deepcopy(registry.PROJECT_TEMPLATES[1]["data"])
    data.update(
        {
            "name": "校园咖啡预约取餐小程序",
            "project_type": "course",
            "course_profile": "se",
            "description": "面向校园的咖啡预约与取餐小程序，支持菜单浏览、预约下单、取餐叫号与简单库存提醒。",
            "target_users": "",
            "scope": "",
            "entities": "",
            "frontend_stack": "vue3",
            "backend_stack": "fastapi",
            "database": "sqlite",
            "diagram_tool": "mermaid",
            "deployment": "local",
            "team_size": 2,
            "planned_weeks": 10,
            "elapsed_weeks": 4,
            "percent_complete": 40,
            "budget": 10000,
            "actual_cost": 4500,
            "compliance": "course",
            "sensitivity_level": "medium",
            "raw_notes": "联系人：王小明，电话 13912345678，邮箱 wangxm@example.edu.cn，学号 2023123456。",
            "extra_requirements": "",
        }
    )
    return {**data, "code": "ZC-9999"}


def _project_key(project: dict, detail: str) -> tuple[str, str, str]:
    return (str(project.get("name", "")), str(project.get("code", "")), detail)


def _build(project: dict, detail: str):
    """为 (项目, 档位) 建内存 Store + 项目记录，供 make_ctx 复用。"""
    key = _project_key(project, detail)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    store = Store(":memory:")
    data = {k: v for k, v in project.items() if k != "code"}
    settings = normalize_settings(None, {"detail_level": detail})
    pid = "p_preview_" + str(len(_CACHE) + 1)
    store.create_project(
        pid,
        str(project.get("code", "ZC-2601")),
        data,
        settings,
        "2026-01-01T00:00:00+08:00",
    )
    record = store.get_project(pid)
    assert record is not None
    _CACHE[key] = (store, record)
    return _CACHE[key]


def make_ctx(key: str, project: dict, *, detail: str = "standard", code: str | None = None):
    """构造与线上编译同构的 BuildContext（真实脱敏、EVM、设置、上游版本）。"""
    store, record = _build(project, detail)
    if code:
        record = {**record, "code": code}
    prepared = compiler_module.prepare(store, record)
    comp = compiler_module.Compiler(store)
    ctx, _ = comp.build_context(record, key, version=1, prepared=prepared)
    return ctx


def _fmt_items(items, limit: int = 6) -> str:
    return "、".join(str(x) for x in (items or [])[:limit])


def check_text(key: str, name: str, detail: str, ctx, text: str, problems: list[str]) -> None:
    """对单份提示词做硬性体检：项目绑定、PII、空字段、损坏占位符、交叉污染。"""
    label = f"{key}/{name}/{detail}"
    text = text or ""
    if not text.strip():
        problems.append(f"{label}: 空提示词")
        return
    project_name = str(ctx.project.get("name", ""))
    if project_name and project_name not in text:
        problems.append(f"{label}: 缺项目名（未绑定当前项目）")
    for secret in PII_VALUES:
        if secret and secret in text:
            problems.append(f"{label}: 泄漏原始敏感值 {secret}")
    for other_name, other_marker in OTHER_PROJECT_NAMES.items():
        if other_name == name:
            continue
        if other_marker and other_marker in text:
            problems.append(f"{label}: 串入其他项目内容 {other_marker}")
    for bad in ("{{", "}}", "None", "undefined", "Traceback"):
        if bad in text:
            problems.append(f"{label}: 含未渲染/异常标记 {bad!r}")
    # 空项目边界：空 scope/entities 不应出现「未命名」式硬编码或空列表残片
    if name == "custom":
        for empty_marker in ("、；", "：；", "（）", "[]"):
            if empty_marker in text:
                problems.append(f"{label}: 空字段渲染残片 {empty_marker!r}")
    # 关键约束/输出不能整段消失
    if "输出" not in text and "交付" not in text and "格式" not in text:
        problems.append(f"{label}: 缺输出格式/交付要求")
    # 行数/字数合理性（防止模板被整段截断）
    if len(text) < 600:
        problems.append(f"{label}: 内容过短（{len(text)} 字符）")


def main() -> int:
    """打印 5 Agent × 3 项目 × 3 档的 token 行并做体检；返回 0/1。"""
    builders = load_builders()
    projects = {
        "main": lambda: template_project(0),
        "lab": lambda: template_project(1, code="ZC-2602"),
        "custom": custom_project,
    }
    problems: list[str] = []
    details = {name: factory() for name, factory in projects.items()}
    for name, project in details.items():
        for key in KEYS:
            for detail in DETAILS:
                ctx = make_ctx(key, project, detail=detail, code=project.get("code", "ZC-2601"))
                text = builders[key](ctx)
                tokens = common.estimate_tokens(text)
                budget = BUDGETS[detail]
                print(f"{key} {name} {detail} tokens={tokens}/{budget}")
                if tokens > budget:
                    problems.append(f"{key}/{name}/{detail}: {tokens} > {budget}（预算）")
                check_text(key, name, detail, ctx, text, problems)
    print(f"problems: {len(problems)}")
    for problem in problems:
        print(" -", problem)
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
