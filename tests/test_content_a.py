"""content-a（A01–A05）提示词自测：预算、produces 覆盖、项目绑定、占位符、PII、EVM 数值。

运行：
    python tests/test_content_a.py
    python tests/_preview_content_a.py

覆盖：主项目（拾光集市，PostgreSQL + FastAPI）、第二项目（实验室预约，MySQL + Spring Boot）、
自定义边界项目（空 scope/entities/target_users + 含真实 PII 的 raw_notes），各跑三档。
"""

from __future__ import annotations

import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = Path(__file__).resolve().parent
for entry in (str(ROOT), str(TESTS)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import _preview_content_a as preview  # noqa: E402

KEYS = ["privacy", "requirements", "evm", "diagrams", "database"]
PROJECTS = {
    "main": lambda: preview.template_project(0),
    "lab": lambda: preview.template_project(1, code="ZC-2602"),
    "custom": preview.custom_project,
}
EVM_MAIN_NUMBERS = [
    "6,400.00",  # BAC
    "4,266.67",  # PV
    "3,520.00",  # EV
    "4,100.00",  # AC
    "746.67",  # SV
    "580.00",  # CV
    "7,454.55",  # EAC
    "3,354.55",  # ETC
    "1,054.55",  # VAC
    "0.825",  # SPI
    "0.859",  # CPI
    "1.252",  # TCPI
]


def _collect_problems() -> list[str]:
    builders = preview.load_builders()
    problems: list[str] = []
    for name, factory in PROJECTS.items():
        project = factory()
        for key in KEYS:
            for detail in preview.DETAILS:
                ctx = preview.make_ctx(key, project, detail=detail, code=project.get("code", "ZC-2601"))
                text = builders[key](ctx)
                tokens = preview.common.estimate_tokens(text)
                budget = preview.BUDGETS[detail]
                if tokens > budget:
                    problems.append(f"{key}/{name}/{detail}: {tokens} > {budget}（预算）")
                preview.check_text(key, name, detail, ctx, text, problems)
    return problems


class ContentATest(unittest.TestCase):
    def test_three_projects_three_levels_pass_all_checks(self):
        problems = _collect_problems()
        self.assertEqual(problems, [], msg="\n".join(problems))

    def test_preview_main_exit_zero(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = preview.main()
        out = buf.getvalue()
        self.assertEqual(code, 0, msg=out)
        self.assertIn("problems: 0", out)
        # 5 Agent × 3 项目 × 3 档 = 45 份提示词均产生 token 行
        rows = [line for line in out.splitlines() if line.split() and line.split()[0] in KEYS]
        self.assertEqual(len(rows), len(KEYS) * len(PROJECTS) * len(preview.DETAILS))

    def test_every_project_uses_its_own_database_dialect(self):
        builders = preview.load_builders()
        expected = {"main": "PostgreSQL", "lab": "MySQL", "custom": "SQLite"}
        for name, factory in PROJECTS.items():
            project = factory()
            ctx = preview.make_ctx("database", project, detail="standard", code=project.get("code", "ZC-2601"))
            text = builders["database"](ctx)
            self.assertIn(expected[name], text, msg=f"{name} 数据库方言未绑定")
            self.assertIn(project["name"], text, msg=f"{name} 项目名缺失")

    def test_evm_main_numbers_are_quoted_verbatim(self):
        builders = preview.load_builders()
        project = preview.template_project(0)
        for detail in preview.DETAILS:
            ctx = preview.make_ctx("evm", project, detail=detail, code="ZC-2601")
            text = builders["evm"](ctx)
            for number in EVM_MAIN_NUMBERS:
                self.assertIn(number, text, msg=f"evm/main/{detail} 缺少 EVM 数值 {number}")

    def test_diagrams_cover_five_kinds_with_mermaid_source(self):
        builders = preview.load_builders()
        project = preview.template_project(0)
        ctx = preview.make_ctx("diagrams", project, detail="standard", code="ZC-2601")
        text = builders["diagrams"](ctx)
        for head in ("flowchart LR", "flowchart TB", "sequenceDiagram", "erDiagram"):
            self.assertIn(head, text, msg=f"diagrams 缺 Mermaid 图类型 {head}")
        for file_name in ("01-用例图.drawio", "02-功能模块图.drawio", "03-系统架构图.drawio", "04-顺序图.drawio", "05-概念ER图.drawio"):
            self.assertIn(file_name, text, msg=f"diagrams 缺 DrawIO 文件名 {file_name}")

    def test_custom_project_does_not_crash_or_leak_raw_pii(self):
        builders = preview.load_builders()
        project = preview.custom_project()
        for key in KEYS:
            for detail in preview.DETAILS:
                ctx = preview.make_ctx(key, project, detail=detail, code="ZC-9999")
                text = builders[key](ctx)
                for secret in ("13912345678", "wangxm@example.edu.cn", "2023123456", "王小明"):
                    self.assertNotIn(secret, text, msg=f"{key}/{detail} 泄漏 raw_notes 原始 PII")
                self.assertIn("校园咖啡预约取餐小程序", text, msg=f"{key}/{detail} 缺项目名")


if __name__ == "__main__":
    unittest.main(verbosity=2)
