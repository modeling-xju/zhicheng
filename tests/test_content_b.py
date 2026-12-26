"""content-b（A06–A13）提示词自测：A12 三分支、预算闸门与种子数据回归。

运行：
    python -m unittest tests.test_content_b
    python tests/test_content_b.py

重点回归：A12（change）标准档在种子数据下 ≤5000 tokens（当前 4635）；open 多字段 + 历史变更
压力场景仍 ≤5000（当前 4961）；三分支文案互斥（open 不写「已闭环」、resolved 不写「待处理」式重排）。
"""

from __future__ import annotations

import re
import shutil
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import registry  # noqa: E402
from app.compiler import Compiler, estimate_tokens, load_builders  # noqa: E402
from app.content import retro  # noqa: E402
from app.services import build_impact  # noqa: E402
from app.store import Store  # noqa: E402

DB_PATH = ROOT / "data" / "workshop.db"
BUDGETS = {"concise": 3200, "standard": 5000, "detailed": 6800}
PLACEHOLDERS = ("{{", "}}", "[待填写]", "[请填写]", "undefined", "None")

# 与种子主项目一致的值，用于构造“最坏情况”变更（4 字段 + 2 条历史 resolved）。
OLD = {
    "description": "面向在校学生的校园闲置物品交易平台，支持商品发布、搜索筛选、下单交易与站内消息；课程设计需要完整软件工程文档，并用项目管理十大知识领域与挣值分析展示过程管理。",
    "scope": "商品发布、搜索筛选、下单交易、站内消息、后台管理",
    "entities": "用户、商品、订单、评价、消息",
    "target_users": "在校学生（买家/卖家）、学院管理员、课程评阅教师",
}
NEW = {
    "description": OLD["description"] + "；答辩前补充评价信用与信用记录，并明确买家/卖家/管理员/评阅教师角色。",
    "scope": "商品发布、搜索筛选、下单交易、站内消息、评价信用、后台管理",
    "entities": "用户、商品、订单、评价、消息、信用记录",
    "target_users": "在校学生（买家/卖家）、学院管理员、课程评阅教师、课程助教",
}
LABELS = {
    "description": "项目背景与目标",
    "scope": "核心业务范围 / 模块",
    "entities": "核心业务实体",
    "target_users": "目标用户",
}


def make_event(fields: tuple[str, ...], state: str, resolved_at: str | None = None) -> dict:
    """按字段构造一条变更事件（与 app.services.build_impact 输出结构一致）。"""
    impacted = build_impact(list(fields))
    total = len(impacted)
    done = state == "resolved"
    return {
        "id": "CHG-0003" if state == "open" else "CHG-0004",
        "seq": 3 if state == "open" else 4,
        "created_at": "2026-12-25T14:00:00+08:00" if state == "open" else "2026-12-24T16:20:00+08:00",
        "from_version": 3 if state == "open" else 2,
        "to_version": 4 if state == "open" else 3,
        "note": "答辩反馈要求补充评价信用模块与信用记录，并明确角色边界。",
        "changes": [
            {"field": field, "label": LABELS[field], "old": OLD[field], "new": NEW[field]}
            for field in fields
        ],
        "changed_fields": list(fields),
        "impacted": impacted,
        "total": total,
        "resolved_count": total if done else 0,
        "resolved_agents": [item["agent_key"] for item in impacted] if done else [],
        "remaining": [] if done else [item["agent_key"] for item in impacted],
        "status": state,
        "resolved_at": resolved_at if done else None,
    }


class ContentBTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not DB_PATH.exists():
            raise unittest.SkipTest(f"缺少种子数据库 {DB_PATH}；先运行 python -m app.seed --reset")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db_copy = Path(cls.tmp.name) / "workshop.db"
        shutil.copy2(DB_PATH, cls.db_copy)
        cls.store = Store(str(cls.db_copy))
        cls.compiler = Compiler(cls.store)
        cls.main = cls.store.get_project("p_demo_main")
        cls.lab = cls.store.get_project("p_demo_lab")
        cls.ctx_main, _ = cls.compiler.build_context(cls.main, "change")

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            cls.store.close()
        finally:
            cls.tmp.cleanup()

    def assert_common(self, text: str, label: str) -> None:
        for token in PLACEHOLDERS:
            self.assertNotIn(token, text, f"{label}: 出现占位符/空值 token {token!r}")

    # ---- 注册与编译 ------------------------------------------------------
    def test_builders_registered(self) -> None:
        builders = load_builders()
        for key in ("frontend", "backend", "version", "logging", "security", "docs", "change", "feedback"):
            self.assertIn(key, builders, f"BUILDERS 缺少 {key}")
        self.assertEqual(len(builders), 13)

    # ---- 种子数据：A12 三档预算与内容 -----------------------------------
    def test_seed_a12_budget_and_content(self) -> None:
        # 用 BuildContext 直接切换档位（Compiler.build 走项目 settings 的档位）。
        for detail, budget in BUDGETS.items():
            ctx = replace(self.ctx_main, detail=detail)
            text = retro.build_change(ctx)
            tokens = estimate_tokens(text)
            self.assertLessEqual(tokens, budget, f"A12/{detail}: {tokens} > 预算 {budget}")
            self.assert_common(text, f"A12/{detail}")
        std = retro.build_change(self.ctx_main)
        self.assertLessEqual(estimate_tokens(std), 5000)
        for needle in (
            "CHG-0002", "CHG-0001", "已闭环", "13/13", "13 个", "A01–A13",
            "预算 BAC（元）", "6000.0`→`6400.0", "商品发布、搜索筛选、下单交易、站内消息、评价信用、后台管理",
            "用户、商品、订单、评价、消息、信用记录", "直接", "传递", "A03 EVM", "回滚", "回归", "审计",
        ):
            self.assertIn(needle, std, f"A12/standard 缺少关键内容：{needle}")
        self.assertTrue(any(word in std for word in ("审批", "沟通")), "A12/standard 缺审批/沟通")

    # ---- A12 三分支 ------------------------------------------------------
    def test_a12_none_branch(self) -> None:
        out = self.compiler.build(self.lab, "change")
        text = out["text"]
        self.assertLessEqual(out["tokens"], 5000)
        self.assert_common(text, "A12/none")
        for needle in ("无变更", "监控", "触发", "重生成", "影响", "A01→A02→A03"):
            self.assertIn(needle, text, f"A12/none 缺 {needle}")
        self.assertIsNone(re.search(r"CHG-\d", text), "A12/none 不应出现具体变更编号")

    def test_a12_open_branch(self) -> None:
        event = make_event(("scope", "entities"), "open")
        ctx = replace(self.ctx_main, changes=[event], active_change=event)
        text = retro.build_change(ctx)
        self.assertLessEqual(estimate_tokens(text), 5000)
        self.assert_common(text, "A12/open")
        for needle in (
            "CHG-0003", "待处理", "0/13", "剩余 13 个待重生成", "直接", "传递", "重生成", "回滚",
            "回归", "审计", "A05", "A08", "A09", "不写闭环结论",
            "商品发布、搜索筛选、下单交易、站内消息、后台管理",
            "商品发布、搜索筛选、下单交易、站内消息、评价信用、后台管理",
        ):
            self.assertIn(needle, text, f"A12/open 缺 {needle}")
        self.assertNotIn("已闭环", text, "A12/open 不应出现「已闭环」结论")
        self.assertIn("A03 EVM", text, "A12/open 缺 EVM 联动")

    def test_a12_resolved_branch(self) -> None:
        event = make_event(("target_users",), "resolved", resolved_at="2026-12-24 17:05")
        ctx = replace(self.ctx_main, changes=[event], active_change=event)
        text = retro.build_change(ctx)
        self.assertLessEqual(estimate_tokens(text), 5000)
        self.assert_common(text, "A12/resolved")
        for needle in (
            "CHG-0004", "已闭环", "复核", "遗留", "回滚", "A11", "13/13", "闭环于 2026-12-24 17:05",
            "在校学生（买家/卖家）、学院管理员、课程评阅教师、课程助教",
        ):
            self.assertIn(needle, text, f"A12/resolved 缺 {needle}")
        self.assertNotIn("这是当前待处理变更", text, "A12/resolved 不应以待处理口吻输出")
        self.assertIn("A03 EVM", text, "A12/resolved 缺 EVM 联动")

    # ---- 预算安全阀：open 4 字段 + 2 条历史 resolved ----------------------
    def test_a12_standard_budget_guard(self) -> None:
        event = make_event(("description", "scope", "entities", "target_users"), "open")
        ctx = replace(
            self.ctx_main,
            changes=list(self.ctx_main.changes) + [event],
            active_change=event,
        )
        text = retro.build_change(ctx)
        tokens = estimate_tokens(text)
        self.assertLessEqual(tokens, 5000, f"A12/open 4 字段 + 2 历史：{tokens} > 5000")
        self.assert_common(text, "A12/worst")
        for needle in ("CHG-0003", "待处理", "0/13", "直接", "传递", "A05", "A08", "A09", "A11"):
            self.assertIn(needle, text, f"A12/worst 缺 {needle}")
        self.assertIn("A03 EVM", text)
        self.assertIn("直接", text)
        # detailed 只在预算内（6800）；不要求低于 6300 目标。
        detailed = retro.build_change(replace(ctx, detail="detailed"))
        self.assertLessEqual(estimate_tokens(detailed), 6800)

    def test_a13_seed_feedback_within_budget(self) -> None:
        """A13 行为未改；仅回归其种子标准档仍不超 5000（当前 4996，余量较小）。"""
        ctx, _ = self.compiler.build_context(self.main, "feedback")
        text = retro.build_feedback(ctx)
        self.assertLessEqual(estimate_tokens(text), 5000, "A13 标准档超预算")
        for needle in ("2.80", "根因", "防过拟合", "S-CONCISE"):
            self.assertIn(needle, text, f"A13/standard 缺 {needle}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
