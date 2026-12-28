"""真实 E2E 实测后的回归测试：intake 识别、AC>BAC、EVM TCPI、栈/跨项目校验。"""

from __future__ import annotations

import unittest

from app import intake, registry, services, validator
from app.engine import evm as evm_engine


SAMPLE_DOC = """# 智程提示词工坊流程改进

## 项目基本信息

- 项目类型：其他项目（内部流程改进）
- 课程/标准档位：软件工程 + 项目管理（双标准）

## 项目背景与目标

围绕「用 AI 做项目时提示词反复返工」的痛点，改进提示词工坊的模板、校验与评测闭环。

## 目标用户与干系人

- 用 AI 做课程项目的学生与课程小组
- 工坊维护者与开发者
- 课程助教与评阅教师

## 核心范围

- 提示词模板改造
- 校验器与评测闭环
- Git 工作流与文档同步
- 真实模型执行与缓存协同

## 核心业务实体

- 项目档案（Project）、提示词模板（Template）、提示词版本（PromptVersion）
- 评测样本（EvalCase）、评测运行（EvalRun）、评分项（RubricItem）
- 缺陷单（Defect）、模型凭据（ProviderKey）、执行记录（Execution）
- 反馈（Feedback）、变更单（ChangeOrder）、评测报告（Report）

## 技术栈

- 前端：原生 HTML/CSS/JS（无框架、零构建）
- 后端：Python 标准库（http.server + sqlite3），不引入 FastAPI、Flask 或任何 Web 框架
- 数据库：SQLite
- 部署：本地单机进程（python run.py，无 Nginx、Docker 或云服务）
- 绘图工具：Mermaid + Draw.io

## 团队与计划

- 团队人数：4
- 计划周数：12
- 当前周：8
- 当前完成度：55%
- 预算：6400
- 实际成本：7000
- 里程碑：第 1–2 周现状审计；第 3–4 周样本与基线；第 5–7 周模板改造；第 8–10 周复测；第 11–12 周交付

## 合规要求

遵循《个人信息保护法》与等保 2.0 二级；真实项目数据（ZC-2604、ZC-2605 等）不得被评测或重置操作覆盖，必须保留。

## 敏感信息

- 手机号：138****8000
- 邮箱：lin***@example.edu.cn
- 数据库密码：不写入提示词

## 关键约束

- 不引入第三方前端构建链
- 不重置生产试用库
- 不破坏 V3.1 现有功能与数据

## 验收标准

- 旧仓库提示词保持可追溯，新旧版本可对照
- 提示词预算、质检与缓存前缀回归全部通过
- 修改有单元测试与端到端验证

## 风险

- 真实模型凭据缺失，需保留 BYOK 接入位并标注未验证边界
"""


class IntakeFixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = intake.analyze("flow-improvement-input.md", SAMPLE_DOC.encode("utf-8"))
        cls.fields = cls.out["fields"]

    def test_stack_negation_stdlib_and_local(self):
        self.assertEqual(self.fields.get("backend_stack"), "stdlib")
        self.assertEqual(self.fields.get("deployment"), "local")
        self.assertEqual(self.fields.get("frontend_stack"), "vanilla")
        self.assertEqual(self.fields.get("database"), "sqlite")
        self.assertEqual(self.fields.get("project_type"), "other")
        self.assertEqual(self.fields.get("course_profile"), "dual")

    def test_entities_not_truncated(self):
        entities = self.fields.get("entities", "")
        for name in ("项目档案（Project）", "评测运行（EvalRun）", "模型凭据（ProviderKey）", "评测报告（Report）"):
            self.assertIn(name, entities)
        self.assertGreaterEqual(len([e for e in entities.split("、") if e]), 10)

    def test_ac_greater_than_bac_is_kept(self):
        self.assertEqual(int(self.fields.get("budget")), 6400)
        self.assertEqual(int(self.fields.get("actual_cost")), 7000)
        self.assertTrue(any("AC 允许大于 BAC" in w for w in self.out["warnings"]))

    def test_masks_survive_markdown_strip(self):
        raw = self.fields.get("raw_notes", "")
        self.assertIn("138****8000", raw)
        self.assertIn("lin***@example.edu.cn", raw)
        self.assertNotIn("1388000", raw)
        self.assertNotIn("lin@example.edu.cn", raw)
        self.assertEqual(intake._strip_md("**加粗** 与 138****8000"), "加粗 与 138****8000")

    def test_analyze_masks_are_not_real_pii(self):
        # 样例里的手机号/邮箱本身就是掩码，分析结果不得把它们还原成完整值
        blob = str(self.fields.get("raw_notes", "")) + str(self.fields.get("compliance", ""))
        self.assertNotIn("1388000", blob)

    def test_validate_data_allows_overrun(self):
        payload = {k: self.fields[k] for k in registry.PROJECT_META_FIELDS if self.fields.get(k) is not None}
        payload["budget"] = 1000
        payload["actual_cost"] = 5000
        cleaned = services.validate_data(payload)
        self.assertEqual(int(cleaned["budget"]), 1000)
        self.assertEqual(int(cleaned["actual_cost"]), 5000)


class EvmTcpiTests(unittest.TestCase):
    def _project(self, actual: float) -> dict:
        return {
            "budget": 6400,
            "actual_cost": actual,
            "planned_weeks": 12,
            "elapsed_weeks": 8,
            "percent_complete": 55,
        }

    def test_tcpi_none_when_budget_exhausted(self):
        evm = evm_engine.compute_evm(self._project(7000))
        self.assertTrue(evm["valid"])
        self.assertIsNone(evm["tcpi"])
        self.assertTrue(evm["tcpi_unavailable"])
        self.assertIn("N/A", evm["tcpi_text"])
        self.assertEqual(evm["ac"], 7000)
        joined = "\n".join(evm["insights"])
        self.assertIn("TCPI 无定义", joined)
        self.assertTrue(any("预算已用尽" in a["title"] for a in evm["alerts"]))
        # 数字要点/摘要不得抛异常，也不得伪造 0.000
        bullets = evm_engine.evm_bullets(evm)
        self.assertIn("N/A", "\n".join(bullets))
        self.assertNotIn("TCPI = 0.000", "\n".join(bullets))
        self.assertIn("N/A", evm_engine.evm_brief(evm)["tcpi_text"])

    def test_tcpi_numeric_when_budget_remaining(self):
        evm = evm_engine.compute_evm(self._project(4000))
        self.assertFalse(evm["tcpi_unavailable"])
        self.assertIsNotNone(evm["tcpi"])
        self.assertRegex(evm["tcpi_text"], r"^\d+\.\d{3}$")
        self.assertNotIn("N/A", "\n".join(evm_engine.evm_bullets(evm)))


class ValidatorFixTests(unittest.TestCase):
    def test_isolated_foreign_reference_not_flagged(self):
        text = "遵循《个人信息保护法》；真实项目数据（ZC-2604、ZC-2605 等）不得被评测或重置操作覆盖，保留真实账号。"
        start = text.index("ZC-2604")
        self.assertTrue(validator._is_excluded_reference(text, start, start + 7))
        self.assertTrue(validator._is_excluded_reference(text, text.index("ZC-2605"), len("遵循《个人信息保护法》；真实项目数据（ZC-2604、ZC-2605")))

    def test_real_cross_project_reference_still_flagged(self):
        text = "参照 ZC-2604 的订单表字段与命名风格完成本项目的 ER 图。"
        pos = text.index("ZC-2604")
        self.assertFalse(validator._is_excluded_reference(text, pos, pos + 7))

    def test_negated_stack_not_a_conflict(self):
        text = "后端使用 Python 标准库（http.server + sqlite3），不引入 FastAPI、Flask；部署为本地单机进程，无 Nginx、Docker 或云服务。"
        self.assertEqual(validator._unnegated_hits(["FastAPI"], text), [])
        self.assertEqual(validator._unnegated_hits(["Docker"], text), [])
        self.assertEqual(validator._unnegated_hits(["Nginx"], text), [])
        self.assertEqual(validator._unnegated_hits(["Python 标准库"], text), ["Python 标准库"])

    def test_unnegated_stack_is_a_conflict(self):
        text = "后端使用 FastAPI + uvicorn + SQLAlchemy 2.0，部署使用 Docker Compose + Nginx。"
        self.assertEqual(validator._unnegated_hits(["FastAPI"], text), ["FastAPI"])
        self.assertEqual(validator._unnegated_hits(["Docker"], text), ["Docker"])
        self.assertEqual(validator._unnegated_hits(["Nginx"], text), ["Nginx"])

    def test_registry_exposes_new_stack_options(self):
        self.assertIn("stdlib", [o["value"] for o in registry.BACKEND_STACKS])
        self.assertIn("local", [o["value"] for o in registry.DEPLOYMENTS])
        self.assertIn("raw_notes", registry.AGENT_FIELDS["requirements"])

    def test_stack_conflict_only_scans_declarations(self):
        agent = {"fields": ["frontend_stack", "backend_stack", "database", "deployment"]}
        data = {"frontend_stack": "vanilla", "backend_stack": "stdlib", "database": "sqlite", "deployment": "local"}
        text = (
            "项目背景：技术栈适配僵硬：Vue/React/uni/vanilla、FastAPI/Spring/Express/Flask，"
            "像「原生 ES Modules + Python 标准库 + SQLite + 本地单进程」的真实栈无法表达。\n"
            "| 技术栈 | 前端：原生 HTML + ES Modules；后端：Python 标准库；数据库：SQLite 3；部署：本地单机进程 |\n"
            "## 9. 禁止事项\n- SQLite 不得写 MySQL/PG 专属语法。\n"
        )
        missing, conflicts = validator._stack_issues(agent, data, text)
        self.assertEqual(missing, [])
        self.assertEqual(conflicts, [])

    def test_stack_conflict_in_declaration_still_flagged(self):
        agent = {"fields": ["frontend_stack", "backend_stack", "database", "deployment"]}
        data = {"frontend_stack": "vanilla", "backend_stack": "fastapi", "database": "sqlite", "deployment": "local"}
        text = "| 技术栈 | 前端：原生 HTML；后端：FastAPI；数据库：SQLite 3 |\n栈：Python 3.11+ + FastAPI + SQLAlchemy 2.0 + PostgreSQL 16；数据库：SQLite 3。\n"
        missing, conflicts = validator._stack_issues(agent, data, text)
        self.assertEqual(missing, [])
        self.assertTrue(any("PostgreSQL" in note for note in conflicts))


if __name__ == "__main__":
    unittest.main()
