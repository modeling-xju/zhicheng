"""v2 核心领域测试：编排画布 / 运行账本 / 工坊 Agent（HITL）。

覆盖：
- 依赖边方向（上游→下游）、52 条边、12 主链 + 40 传递边；工具链与知识输入元数据。
- 运行账本：seed 自动记录、trigger 归一化、筛选、run detail、失败 run 的 partial 状态、nothing_to_do。
- 工坊 Agent：假设推演不改库、待确认草案、同工具新草案取代旧草案、确认/取消/重复确认、
  重算闭环、单节点生成、会话隔离/删除、无原始敏感信息泄漏（PII）。
"""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from app import assistant, presenter, registry, seed
from app.errors import ApiError
from app.orchestrator import Orchestrator
from app.store import Store

PII = ["林晓雨", "13800138000", "lin.xiaoyu@example.edu.cn"]


def _dump(value) -> str:
    return json.dumps(value, ensure_ascii=False)


class V2CoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory(prefix="zc_v2_core_")
        cls.db_path = str(Path(cls.tmpdir.name) / "v2.db")
        cls.store = Store(cls.db_path)
        cls.orch = Orchestrator(cls.store)
        seed.seed_demo(cls.store)
        cls.pid = seed.MAIN_PROJECT_ID
        cls.lab = seed.LAB_PROJECT_ID

    @classmethod
    def tearDownClass(cls) -> None:
        cls.store.close()
        cls.tmpdir.cleanup()

    # ------------------------------------------------------------------ 画布
    def test_01_canvas_edges_and_tool_meta(self) -> None:
        meta = presenter.meta()
        canvas_meta = meta["canvas"]
        self.assertEqual(canvas_meta["spine_count"], 12)
        self.assertEqual(canvas_meta["extra_count"], 40)
        self.assertEqual(canvas_meta["edge_count"], 52)
        self.assertEqual(
            canvas_meta["nav"],
            ["overview", "canvas", "pipeline", "diagrams", "evm", "changes", "feedback", "runs", "profile"],
        )
        self.assertEqual(len(meta["assistant"]["tools"]), 10)
        self.assertIn("assistant", meta)
        self.assertIn("run_kinds", meta)
        self.assertIn("run_triggers", meta)

        canvas = presenter.canvas_view(self.store, self.pid)
        stats = canvas["stats"]
        self.assertEqual(stats["total"], 13)
        self.assertEqual(stats["fresh"], 13)
        self.assertEqual(stats["stale"], 0)
        self.assertEqual(stats["versions"], 37)
        self.assertEqual(stats["edges"], 52)
        self.assertEqual(stats["spine"], 12)
        self.assertEqual(stats["extra"], 40)
        self.assertEqual([s["key"] for s in canvas["stages"]], ["initiation", "design", "build", "assure", "retro"])

        edges = canvas["edges"]
        self.assertEqual(len(edges), 52)
        index = {key: i for i, key in enumerate(registry.AGENT_ORDER)}
        for edge in edges:
            self.assertLess(index[edge["from"]], index[edge["to"]], f"edge should flow upstream->downstream: {edge}")
            self.assertTrue(edge["label"], f"edge missing handoff label: {edge}")
        spines = [(e["from"], e["to"]) for e in edges if e["kind"] == "spine"]
        self.assertEqual(len(spines), 12)
        self.assertEqual(spines[0], ("privacy", "requirements"))
        self.assertEqual(spines[-1], ("change", "feedback"))
        self.assertEqual(edges[0]["from"], "privacy")
        self.assertEqual(edges[0]["to"], "requirements")
        self.assertEqual(edges[0]["kind"], "spine")

        agents = [agent for stage in canvas["stages"] for agent in stage["agents"]]
        self.assertEqual(len(agents), 13)
        for agent in agents:
            self.assertTrue(agent["tools"], f"{agent['key']} missing tools")
            self.assertTrue(agent["knowledge"], f"{agent['key']} missing knowledge")
            self.assertIn("prompt", agent)
            self.assertIn("dependents", agent)
            self.assertEqual(agent["prompt"]["version"], 3 if agent["key"] not in ("privacy", "requirements") else 2)
        # 下游列表与 deps 一致
        dependents_map = {key: [] for key in registry.AGENT_ORDER}
        for key in registry.AGENT_ORDER:
            for dep in registry.AGENTS[key].get("deps", []):
                dependents_map[dep].append(key)
        for agent in agents:
            self.assertEqual(agent["dependents"], dependents_map[agent["key"]])

        # 首节点状态与 next_action 一致：done，可导出
        self.assertEqual(canvas["next_action"]["type"], "done")
        self.assertEqual(canvas["next_action"]["label"], "导出项目包")

    # ------------------------------------------------------------------ 运行
    def test_02_seed_runs_and_detail(self) -> None:
        runs = presenter.runs_view(self.store, self.pid, limit=10)
        self.assertEqual(runs["project_id"], self.pid)
        self.assertEqual(runs["total"], 3)
        items = runs["items"]
        self.assertEqual([i["kind"] for i in items], ["regenerate", "regenerate", "generate_all"])
        self.assertEqual([i["trigger"] for i in items], ["seed", "seed", "seed"])
        self.assertEqual([i["change_id"] for i in items], ["CHG-0002", "CHG-0001", None])
        self.assertEqual([i["counts"]["generated"] for i in items], [13, 11, 13])
        self.assertEqual(items[0]["status"], "success")
        self.assertEqual(items[0]["trigger_label"], "演示数据")
        self.assertEqual(items[0]["counts"]["total"], 13)

        # 筛选
        self.assertEqual(presenter.runs_view(self.store, self.pid, kind="generate_all")["total"], 1)
        self.assertEqual(presenter.runs_view(self.store, self.pid, trigger="seed")["total"], 3)
        self.assertEqual(presenter.runs_view(self.store, self.pid, trigger="canvas")["total"], 0)
        limited = presenter.runs_view(self.store, self.pid, limit=1)
        self.assertEqual(limited["total"], 3)
        self.assertEqual(len(limited["items"]), 1)

        run_id = items[0]["id"]
        detail = presenter.run_detail_view(self.store, run_id)
        self.assertEqual(detail["run"]["id"], run_id)
        self.assertEqual(len(detail["steps"]), 13)
        self.assertEqual([s["seq"] for s in detail["steps"]], list(range(1, 14)))
        self.assertEqual([s["agent_key"] for s in detail["steps"]], list(registry.AGENT_ORDER))
        first = detail["steps"][0]
        self.assertEqual(first["agent_id"], "A01")
        self.assertEqual(first["status"], "success")
        self.assertEqual(first["prompt_version"], 2)
        self.assertEqual(first["tokens"], 3891)
        self.assertEqual(first["budget"], 5000)
        self.assertEqual(first["source"]["provider"], "deterministic")
        self.assertEqual([t["tool"] for t in first["tool_calls"]], ["project.read", "privacy.scan", "masking.safe", "quality.validate"])
        self.assertEqual(detail["steps"][-1]["agent_key"], "feedback")
        self.assertEqual(detail["steps"][-1]["prompt_version"], 3)

        with self.assertRaises(ApiError) as ctx:
            presenter.run_detail_view(self.store, "run_nope")
        self.assertEqual(ctx.exception.code, "RUN_NOT_FOUND")
        self.assertEqual(ctx.exception.status, 404)

        # 次项目：一条 generate_all run，5 步
        lab_runs = presenter.runs_view(self.store, self.lab, limit=10)
        self.assertEqual(lab_runs["total"], 1)
        self.assertEqual(lab_runs["items"][0]["kind"], "generate_all")
        lab_detail = presenter.run_detail_view(self.store, lab_runs["items"][0]["id"])
        self.assertEqual(len(lab_detail["steps"]), 5)

        # 运行记录与提示词/画布都不泄漏原始 PII
        blob = _dump(detail)
        for pii in PII:
            self.assertNotIn(pii, blob)
        for item in items:
            self.assertNotIn("13800138000", _dump(presenter.run_detail_view(self.store, item["id"])))
        for pii in PII:
            self.assertNotIn(pii, _dump(presenter.canvas_view(self.store, self.pid)))

    def test_03_triggers_nothing_to_do_and_failed_run(self) -> None:
        # 用全新项目验证，避免污染主项目 seed 断言
        data = copy.deepcopy(registry.PROJECT_TEMPLATES[1]["data"])
        created = self.orch.create_project(
            {"data": data, "settings": {}}, code="ZC-T901", project_id="p_v2_fail"
        )
        pid = created["project"]["project"]["id"]
        self.assertEqual(pid, "p_v2_fail")

        # 空项目重算：nothing_to_do，仍记一条 run
        rec = self.orch.recalculate(pid, {"trigger": "canvas"})
        self.assertTrue(rec["nothing_to_do"])
        self.assertEqual(rec["generated"], [])
        self.assertEqual(rec["skipped"], [])
        self.assertEqual(rec["failed"], [])
        self.assertTrue(rec["run_id"].startswith("run_"))
        rec_runs = presenter.runs_view(self.store, pid)
        self.assertEqual(rec_runs["total"], 1)
        rec_run = rec_runs["items"][0]
        self.assertEqual(rec_run["kind"], "recalculate")
        self.assertEqual(rec_run["trigger"], "canvas")
        self.assertEqual(rec_run["status"], "success")
        self.assertEqual(rec_run["counts"], {"generated": 0, "skipped": 0, "failed": 0, "total": 0})
        self.assertIn("没有待重算", rec_run["summary"])
        rec_detail = presenter.run_detail_view(self.store, rec["run_id"])
        self.assertEqual(rec_detail["steps"], [])

        # 非法 trigger 回退 ui；生成前 5 道工序
        res = self.orch.generate_all(
            pid,
            {"agent_keys": ["privacy", "requirements", "evm", "diagrams", "database"], "trigger": "bogus"},
        )
        self.assertEqual(len(res["generated"]), 5)
        self.assertEqual(len(res["skipped"]), 0)
        self.assertEqual(len(res["failed"]), 0)
        self.assertIn("run_id", res)
        first_runs = presenter.runs_view(self.store, pid, trigger="ui")
        self.assertEqual(first_runs["total"], 1)
        self.assertEqual(first_runs["items"][0]["kind"], "generate_all")
        self.assertEqual(first_runs["items"][0]["trigger"], "ui")
        self.assertEqual(first_runs["items"][0]["counts"]["generated"], 5)
        self.assertIn("5", first_runs["items"][0]["summary"])

        # 失败 run：frontend 成功、backend 抛错 → partial，错误如实记录
        original = self.orch._generate_one

        def flaky(raw, key, **kwargs):
            if key == "backend":
                raise RuntimeError("模拟后端生成失败")
            return original(raw, key, **kwargs)

        self.orch._generate_one = flaky  # type: ignore[method-assign]
        try:
            failed_res = self.orch.generate_all(pid, {"agent_keys": ["frontend", "backend"], "trigger": "canvas"})
        finally:
            self.orch._generate_one = original  # type: ignore[method-assign]
        self.assertEqual([i["agent_key"] for i in failed_res["generated"]], ["frontend"])
        self.assertEqual([i["agent_key"] for i in failed_res["failed"]], ["backend"])
        self.assertIsNone(failed_res["change"])
        fail_run = presenter.runs_view(self.store, pid, trigger="canvas")["items"][0]
        self.assertEqual(fail_run["id"], failed_res["run_id"])
        self.assertEqual(fail_run["kind"], "generate_all")
        self.assertEqual(fail_run["status"], "partial")
        self.assertEqual(fail_run["status_label"], "部分完成")
        self.assertEqual(fail_run["counts"], {"generated": 1, "skipped": 0, "failed": 1, "total": 2})
        self.assertIn("模拟后端生成失败", fail_run["error"] or "")
        fail_detail = presenter.run_detail_view(self.store, failed_res["run_id"])
        self.assertEqual([s["agent_key"] for s in fail_detail["steps"]], ["frontend", "backend"])
        self.assertEqual(fail_detail["steps"][0]["status"], "success")
        self.assertEqual(fail_detail["steps"][1]["status"], "failed")
        self.assertIn("模拟后端生成失败", fail_detail["steps"][1]["error"] or "")
        self.assertIsNotNone(fail_detail["steps"][0]["prompt_version"])
        self.assertIsNone(fail_detail["steps"][1]["prompt_version"])

        # 画布 next_action 应为可生成的 backend（frontend 已生成）
        canvas = presenter.canvas_view(self.store, pid)
        self.assertEqual(canvas["stats"]["fresh"], 6)
        self.assertEqual(canvas["next_action"]["type"], "generate")
        self.assertEqual(canvas["next_action"]["agent_key"], "backend")

        # 单节点生成带 trigger=canvas，记 run
        single = self.orch.generate_agent(pid, "backend", {"trigger": "canvas"})
        self.assertEqual(single["prompt"]["agent_key"], "backend")
        single_runs = presenter.runs_view(self.store, pid, kind="generate_agent")
        self.assertEqual(single_runs["total"], 1)
        self.assertEqual(single_runs["items"][0]["trigger"], "canvas")
        self.assertEqual(single_runs["items"][0]["change_id"], None)
        self.assertEqual(single_runs["items"][0]["counts"]["generated"], 1)
        self.assertEqual(presenter.canvas_view(self.store, pid)["next_action"]["type"], "generate")

    # ------------------------------------------------------------------ 助手
    def test_04_assistant_hitl_flow(self) -> None:
        # 初始无会话
        self.assertEqual(presenter.assistant_session_view(self.store, self.pid), {"session": None})
        self.assertEqual(presenter.assistant_session_view(self.store, self.lab), {"session": None})

        # 假设推演：只读，不改库、不建动作
        hv0 = self.store.get_project(self.pid)["metadata_version"]
        hypo = assistant.send_message(
            self.store, {"project_id": self.pid, "content": "如果预算改成 6800 会怎样？"}, orch=self.orch
        )
        self.assertEqual(hypo["actions"], [])
        self.assertIn("6,800", hypo["assistant_message"]["content"])
        self.assertIn("假设", hypo["assistant_message"]["content"])
        self.assertEqual(self.store.get_project(self.pid)["metadata_version"], hv0)
        self.assertIsNone(self.store.open_change(self.pid))

        # 起草预算修改：pending，不落库
        draft1 = assistant.send_message(self.store, {"project_id": self.pid, "content": "把预算改成 6800"}, orch=self.orch)
        a1 = draft1["actions"][-1]
        self.assertEqual(a1["tool"], "propose_patch")
        self.assertEqual(a1["state"], "pending")
        self.assertEqual(a1["payload"]["patch"], {"budget": 6800})
        self.assertEqual(self.store.get_project(self.pid)["metadata_version"], hv0)
        self.assertIsNone(self.store.open_change(self.pid))
        self.assertEqual(presenter.assistant_session_view(self.store, self.pid)["session"]["pending_count"], 1)

        # 重复起草：同工具新草案自动取消旧草案，界面只保留一张当前卡
        draft2 = assistant.send_message(self.store, {"project_id": self.pid, "content": "把预算改成 6800"}, orch=self.orch)
        a2 = draft2["actions"][-1]
        self.assertEqual(self.store.get_action(a1["id"])["state"], "cancelled")
        self.assertEqual(self.store.get_action(a2["id"])["state"], "pending")
        view = presenter.assistant_session_view(self.store, self.pid)["session"]
        self.assertEqual(view["pending_count"], 1)
        self.assertEqual([x["state"] for x in view["actions"]], ["cancelled", "pending"])

        # 确认应用：预算 6400→6800，生成 CHG-0003（open，受影响 11 条）
        applied = assistant.confirm_action(self.store, a2["id"], {"decision": "apply"}, orch=self.orch)
        self.assertEqual(applied["action"]["state"], "done")
        self.assertIn("CHG-0003", applied["action"]["result"]["message"])
        self.assertEqual((applied["change"] or {}).get("id"), "CHG-0003")
        self.assertEqual((applied["change"] or {}).get("status"), "open")
        self.assertEqual(len((applied["change"] or {}).get("remaining") or []), 11)
        self.assertIsNone(applied["run_id"])
        self.assertEqual(self.store.get_project(self.pid)["metadata_version"], hv0 + 1)
        self.assertEqual(self.store.get_project(self.pid)["data"]["budget"], 6800)
        self.assertIn("CHG-0003", applied["assistant_message"]["content"])
        # 重复确认：409 ACTION_DECIDED，带 action 详情
        with self.assertRaises(ApiError) as ctx:
            assistant.confirm_action(self.store, a2["id"], {"decision": "apply"}, orch=self.orch)
        self.assertEqual(ctx.exception.code, "ACTION_DECIDED")
        self.assertEqual(ctx.exception.status, 409)
        self.assertIn("action", ctx.exception.details or {})
        self.assertEqual(self.store.get_action(a2["id"])["state"], "done")

        # 助手自动重算：低风险自动执行，闭环 CHG-0003，记录 run（trigger=assistant）
        recalc = assistant.send_message(
            self.store, {"project_id": self.pid, "content": "重算受影响提示词"}, orch=self.orch
        )
        recalc_run_id = (recalc["assistant_message"].get("meta") or {}).get("run_id")
        self.assertTrue(recalc_run_id and recalc_run_id.startswith("run_"))
        self.assertIn("已闭环", recalc["assistant_message"]["content"])
        chg = self.store.get_change("CHG-0003")
        self.assertEqual(chg["status"], "resolved")
        self.assertEqual(len(chg["impacted"]), 11)
        self.assertEqual(len(chg["resolved_agents"]), 11)
        run_detail = presenter.run_detail_view(self.store, recalc_run_id)
        self.assertEqual(run_detail["run"]["kind"], "recalculate")
        self.assertEqual(run_detail["run"]["trigger"], "assistant")
        self.assertEqual(run_detail["run"]["status"], "success")
        self.assertEqual(run_detail["run"]["change_id"], "CHG-0003")
        self.assertEqual(len(run_detail["steps"]), 11)
        self.assertEqual([s["status"] for s in run_detail["steps"]], ["success"] * 11)
        self.assertEqual(presenter.canvas_view(self.store, self.pid)["next_action"]["type"], "done")

        # 单节点重生成：草案 → 确认 → run 记录；A07 旧版本归档
        gen_draft = assistant.send_message(
            self.store, {"project_id": self.pid, "content": "把 A07 重新生成"}, orch=self.orch
        )
        gen_a = gen_draft["actions"][-1]
        self.assertEqual(gen_a["tool"], "propose_generate_agent")
        self.assertEqual(gen_a["state"], "pending")
        before_versions = sorted(v["version"] for v in self.store.list_prompt_versions(self.pid, "backend"))
        self.assertEqual(before_versions, [1, 2, 3, 4])
        gen_applied = assistant.confirm_action(self.store, gen_a["id"], {"decision": "apply"}, orch=self.orch)
        self.assertEqual(gen_applied["action"]["state"], "done")
        self.assertTrue(gen_applied["run_id"] and gen_applied["run_id"].startswith("run_"))
        prompt_res = gen_applied["action"]["result"]["prompt"]
        self.assertEqual(prompt_res["agent_key"], "backend")
        self.assertEqual(prompt_res["version"], 5)
        self.assertEqual(prompt_res["tokens"], 4094)
        self.assertEqual(prompt_res["quality"]["status"], "pass")
        after_versions = sorted(v["version"] for v in self.store.list_prompt_versions(self.pid, "backend"))
        self.assertEqual(after_versions, [1, 2, 3, 4, 5])
        gen_run = presenter.run_detail_view(self.store, gen_applied["run_id"])
        self.assertEqual(gen_run["run"]["kind"], "generate_agent")
        self.assertEqual(gen_run["run"]["trigger"], "assistant")
        self.assertEqual(gen_run["run"]["status"], "success")
        self.assertEqual([s["agent_key"] for s in gen_run["steps"]], ["backend"])
        self.assertEqual(gen_run["steps"][0]["prompt_version"], 5)

        # 取消流程
        cancel_draft = assistant.send_message(
            self.store, {"project_id": self.pid, "content": "把 A07 重新生成"}, orch=self.orch
        )
        cancel_a = cancel_draft["actions"][-1]
        cancelled = assistant.confirm_action(self.store, cancel_a["id"], {"decision": "cancel"}, orch=self.orch)
        self.assertEqual(cancelled["action"]["state"], "cancelled")
        self.assertIn("已取消", cancelled["assistant_message"]["content"])
        self.assertIsNone(cancelled["run_id"])
        self.assertEqual(sorted(v["version"] for v in self.store.list_prompt_versions(self.pid, "backend")), [1, 2, 3, 4, 5])

        # 采纳建议草案：只起草，取消后不改变设置
        settings_before = dict(self.store.get_project(self.pid)["settings"])
        sug_draft = assistant.send_message(
            self.store, {"project_id": self.pid, "content": "采纳模板建议"}, orch=self.orch
        )
        sug_a = sug_draft["actions"][-1]
        self.assertEqual(sug_a["tool"], "propose_apply_suggestions")
        self.assertEqual(sug_a["state"], "pending")
        self.assertEqual(self.store.get_project(self.pid)["settings"], settings_before)
        assistant.confirm_action(self.store, sug_a["id"], {"decision": "cancel"}, orch=self.orch)
        self.assertEqual(self.store.get_project(self.pid)["settings"], settings_before)
        self.assertEqual(presenter.assistant_session_view(self.store, self.pid)["session"]["pending_count"], 0)

        # 会话状态与动作序列
        session = presenter.assistant_session_view(self.store, self.pid)["session"]
        self.assertEqual(
            [(x["tool"], x["state"]) for x in session["actions"]],
            [
                ("propose_patch", "cancelled"),
                ("propose_patch", "done"),
                ("propose_generate_agent", "done"),
                ("propose_generate_agent", "cancelled"),
                ("propose_apply_suggestions", "cancelled"),
            ],
        )
        self.assertEqual(session["pending_count"], 0)
        self.assertGreaterEqual(len(session["messages"]), 9)
        self.assertTrue(all(m["role"] in ("user", "assistant") for m in session["messages"]))

        # 会话按项目隔离；只读项目不会凭空创建会话
        self.assertEqual(presenter.assistant_session_view(self.store, self.lab), {"session": None})

        # 错误分支
        with self.assertRaises(ApiError) as ctx:
            assistant.send_message(self.store, {"project_id": self.pid, "content": "   "}, orch=self.orch)
        self.assertEqual(ctx.exception.code, "VALIDATION_FAILED")
        self.assertEqual(ctx.exception.status, 422)
        with self.assertRaises(ApiError) as ctx:
            assistant.send_message(self.store, {"project_id": "p_nope", "content": "你好"}, orch=self.orch)
        self.assertEqual(ctx.exception.code, "NOT_FOUND")
        with self.assertRaises(ApiError) as ctx:
            assistant.confirm_action(self.store, "act_nope", {"decision": "apply"}, orch=self.orch)
        self.assertEqual(ctx.exception.code, "ACTION_NOT_FOUND")
        self.assertEqual(ctx.exception.status, 404)

        # 敏感信息：会话/运行/画布均不得出现原始 PII；反馈里的原始备注也不能被带出
        session_blob = _dump(presenter.assistant_session_view(self.store, self.pid))
        for pii in PII:
            self.assertNotIn(pii, session_blob)
        for run in presenter.runs_view(self.store, self.pid, limit=100)["items"]:
            run_blob = _dump(presenter.run_detail_view(self.store, run["id"]))
            for pii in PII:
                self.assertNotIn(pii, run_blob)
        for pii in PII:
            self.assertNotIn(pii, _dump(presenter.canvas_view(self.store, self.pid)))
        for reply_key in ("content",):
            for msg in session["messages"]:
                for pii in PII:
                    self.assertNotIn(pii, msg[reply_key])

        # 删除会话：pending 清理 + 会话/动作/消息删除
        reset = assistant.reset_session(self.store, self.pid)
        self.assertEqual(reset, {"ok": True, "deleted": True})
        self.assertEqual(presenter.assistant_session_view(self.store, self.pid), {"session": None})
        self.assertEqual(self.store.list_actions(self.pid), [])
        self.assertEqual(assistant.reset_session(self.store, self.pid), {"ok": True, "deleted": False})

    def test_05_assistant_readonly_facts_and_evm(self) -> None:
        # 进度 / EVM / 现状解读三类只读提问：不产生动作、不改库、不泄漏 PII
        before = self.store.get_project(self.pid)["metadata_version"]
        for content in ("现在最该做什么？", "EVM 怎么样？", "解释一下当前状态"):
            res = assistant.send_message(self.store, {"project_id": self.pid, "content": content}, orch=self.orch)
            self.assertEqual(res["actions"], [], content)
            self.assertTrue(res["assistant_message"]["content"].strip(), content)
        self.assertEqual(self.store.get_project(self.pid)["metadata_version"], before)
        # 项目档案只读接口也不泄漏原始备注
        detail_blob = _dump(presenter.project_detail(self.store, self.pid))
        for pii in PII:
            self.assertNotIn(pii, detail_blob)


if __name__ == "__main__":
    unittest.main()
