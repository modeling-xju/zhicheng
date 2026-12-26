"""HTTP 层 v2 回归：编排画布 / 运行记录 / 工坊 Agent / 生成触发来源 / 待办重算。

自起随机端口服务 + 临时 SQLite，不依赖已启动的 8787，不触碰 data/workshop.db。

运行：
    python -m unittest tests.test_v2_http -v
"""

from __future__ import annotations

import copy
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from app import registry
from app.server import create_server

MAIN = "p_demo_main"


class _Client:
    def __init__(self, base: str) -> None:
        self.base = base
        self.cookie = ""
        self.csrf = ""

    def login(self, account: str = "demo@zhicheng.local", password: str = "Demo@123456"):
        status, payload, headers = self.call(
            "POST", "/api/auth/login", {"account": account, "password": password}, expect=200
        )
        self.cookie = (headers.get("Set-Cookie") or "").split(";", 1)[0]
        self.csrf = str(payload.get("csrf_token") or "")
        if not self.cookie or not self.csrf:
            raise AssertionError(f"login did not return session/csrf: {payload!r}")
        return payload

    def call(self, method: str, path: str, body=None, *, expect: int | None = None, raw: bool = False):
        data = None
        headers = {"Accept": "application/json"}
        if self.cookie:
            headers["Cookie"] = self.cookie
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if method not in ("GET", "HEAD") and self.csrf:
            headers["X-ZC-CSRF"] = self.csrf
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as res:
                status = res.status
                payload = res.read()
                res_headers = dict(res.headers.items())
        except urllib.error.HTTPError as exc:
            status = exc.code
            payload = exc.read()
            res_headers = dict(exc.headers.items())
        if expect is not None and status != expect:
            raise AssertionError(f"{method} {path}: expected HTTP {expect}, got {status}: {payload[:500]!r}")
        if raw:
            return status, payload, res_headers
        try:
            parsed = json.loads(payload.decode("utf-8"))
        except Exception:
            parsed = payload
        return status, parsed, res_headers


class V2HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory(prefix="zc_v2_http_")
        cls.db_path = str(Path(cls.tmpdir.name) / "test.db")
        cls.server = create_server("127.0.0.1", 0, cls.db_path, ensure_demo=True, quiet=True)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        cls.thread.start()
        cls.c = _Client(f"http://127.0.0.1:{cls.port}")
        cls.c.login()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)
        cls.tmpdir.cleanup()

    def _assert_no_pii(self, obj, label: str = "") -> None:
        blob = json.dumps(obj, ensure_ascii=False)
        for pii in ("林晓雨", "13800138000", "lin.xiaoyu@example.edu.cn"):
            self.assertNotIn(pii, blob, f"PII leaked in {label or 'payload'}")

    # ------------------------------------------------------------------ 画布 / 运行
    def test_01_meta_canvas_and_runs(self) -> None:
        _, meta, _ = self.c.call("GET", "/api/meta", expect=200)
        canvas_meta = meta["canvas"]
        self.assertEqual(canvas_meta["edge_count"], 52)
        self.assertEqual(canvas_meta["spine_count"], 12)
        self.assertEqual(canvas_meta["extra_count"], 40)
        self.assertEqual(
            canvas_meta["nav"],
            ["overview", "canvas", "pipeline", "diagrams", "evm", "changes", "feedback", "runs", "profile"],
        )
        self.assertEqual(len(meta["assistant"]["tools"]), 10)
        self.assertIn("run_kinds", meta)
        self.assertIn("run_triggers", meta)

        st, canvas, _ = self.c.call("GET", f"/api/projects/{MAIN}/canvas", expect=200)
        self.assertEqual(canvas["stats"]["fresh"], 13)
        self.assertEqual(canvas["stats"]["stale"], 0)
        self.assertEqual(canvas["stats"]["edges"], 52)
        self.assertEqual(canvas["stats"]["versions"], 37)
        self.assertEqual(len(canvas["stages"]), 5)
        self.assertEqual(len(canvas["edges"]), 52)
        self.assertEqual(canvas["next_action"]["type"], "done")
        self._assert_no_pii(canvas, "canvas")

        _, runs, _ = self.c.call("GET", f"/api/projects/{MAIN}/runs", expect=200)
        self.assertEqual(runs["total"], 3)
        self.assertTrue(all(r["trigger"] == "seed" for r in runs["items"]))
        seeded = next(r for r in runs["items"] if r["kind"] == "generate_all")
        self.assertEqual(seeded["status"], "success")
        self.assertEqual(seeded["counts"]["generated"], 13)
        self._assert_no_pii(runs, "runs list")

        _, detail, _ = self.c.call("GET", f"/api/runs/{seeded['id']}", expect=200)
        self.assertEqual(len(detail["steps"]), 13)
        self.assertEqual(detail["steps"][0]["agent_key"], "privacy")
        self.assertEqual(detail["steps"][0]["status"], "success")
        self.assertEqual(detail["steps"][0]["prompt_version"], 1)
        self.assertGreater(detail["steps"][0]["budget"], 0)
        self.assertTrue(detail["steps"][0]["tool_calls"])
        self.assertIn("project.read", [t["tool"] for t in detail["steps"][0]["tool_calls"]])
        self._assert_no_pii(detail, "run detail")

        # 过滤：trigger=canvas 无记录；不存在 run → 404 RUN_NOT_FOUND
        _, empty, _ = self.c.call("GET", f"/api/projects/{MAIN}/runs?trigger=canvas", expect=200)
        self.assertEqual(empty["total"], 0)
        _, err, _ = self.c.call("GET", "/api/runs/run_nope", expect=404)
        self.assertEqual(err["error"]["code"], "RUN_NOT_FOUND")
        # 未知 trigger 不报错，回退为 ui 语义的过滤（无记录）
        _, fallback, _ = self.c.call("GET", f"/api/projects/{MAIN}/runs?trigger=bogus", expect=200)
        self.assertEqual(fallback["total"], 0)

    # ------------------------------------------------------------------ 工坊 Agent HITL
    def test_02_assistant_http_hitl(self) -> None:
        # 初始无会话
        _, view, _ = self.c.call("GET", f"/api/assistant/session?project_id={MAIN}", expect=200)
        self.assertIsNone(view["session"])

        # 低风险只读问答：直接回答，无待确认动作；会话创建
        _, res, _ = self.c.call(
            "POST", "/api/assistant/messages", {"project_id": MAIN, "content": "现在最该做什么？"}, expect=200
        )
        self.assertTrue(res["assistant_message"]["content"].strip())
        self.assertEqual(res["actions"], [])
        self.assertEqual(res["session"]["pending_count"], 0)

        # 中风险草案：生成 pending 动作，不落库
        _, before, _ = self.c.call("GET", f"/api/projects/{MAIN}", expect=200)
        budget_before = before["project"]["data"]["budget"]
        _, draft, _ = self.c.call(
            "POST", "/api/assistant/messages", {"project_id": MAIN, "content": "把预算改成 6800"}, expect=200
        )
        action = draft["actions"][-1]
        self.assertEqual(action["tool"], "propose_patch")
        self.assertEqual(action["state"], "pending")
        self.assertEqual(action["risk"], "medium")
        self.assertEqual(action["payload"]["preview"][0]["field"], "budget")
        self.assertEqual(action["payload"]["impacted"][0], "evm")
        self.assertEqual(len(action["payload"]["impacted"]), 11)
        self.assertEqual(draft["session"]["pending_count"], 1)
        _, unchanged, _ = self.c.call("GET", f"/api/projects/{MAIN}", expect=200)
        self.assertEqual(unchanged["project"]["data"]["budget"], budget_before)

        # 确认：落库 + 开变更单；不自动重算（重算由下一步“重算受影响提示词”触发）
        _, applied, _ = self.c.call(
            "POST", f"/api/assistant/actions/{action['id']}/confirm", {"decision": "apply"}, expect=200
        )
        self.assertEqual(applied["action"]["state"], "done")
        self.assertIsNone(applied["run_id"])
        self.assertIsNone(applied["run"])
        self.assertEqual(applied["change"]["id"], "CHG-0003")
        self.assertEqual(applied["change"]["status"], "open")
        self.assertEqual(len(applied["change"]["remaining"]), 11)
        self.assertEqual(applied["session"]["pending_count"], 0)

        _, proj, _ = self.c.call("GET", f"/api/projects/{MAIN}", expect=200)
        self.assertEqual(proj["project"]["data"]["budget"], 6800)
        self.assertEqual(proj["project"]["metadata_version"], 4)

        # 让工坊 Agent 自动重算：11 道受影响 + A12/A13 闭环 = 11 步（预算只影响 11 道）
        _, recalc, _ = self.c.call(
            "POST", "/api/assistant/messages", {"project_id": MAIN, "content": "重算受影响提示词"}, expect=200
        )
        self.assertEqual(recalc["session"]["pending_count"], 0)
        _, runs, _ = self.c.call("GET", f"/api/projects/{MAIN}/runs?trigger=assistant", expect=200)
        self.assertEqual(runs["total"], 1)
        run_id = runs["items"][0]["id"]
        self.assertTrue(run_id.startswith("run_"))
        self.assertEqual(runs["items"][0]["kind"], "recalculate")
        self.assertEqual(runs["items"][0]["counts"]["generated"], 11)

        _, run_detail, _ = self.c.call("GET", f"/api/runs/{run_id}", expect=200)
        self.assertEqual(len(run_detail["steps"]), 11)
        self.assertEqual([s["agent_key"] for s in run_detail["steps"]][-2:], ["change", "feedback"])
        self.assertTrue(all(s["status"] == "success" for s in run_detail["steps"]))
        # A12/A13 记录的是闭环后的最终版本
        self.assertEqual(run_detail["steps"][-2]["prompt_version"], 4)
        self.assertEqual(run_detail["steps"][-1]["prompt_version"], 4)

        # 变更闭环：A12/A13 已升至 v4，变更单 resolved
        _, change_view, _ = self.c.call("GET", f"/api/projects/{MAIN}/changes", expect=200)
        chg = next(x for x in change_view["changes"] if x["id"] == "CHG-0003")
        self.assertEqual(chg["status"], "resolved")
        self.assertEqual(chg["remaining"], [])
        _, p12, _ = self.c.call("GET", f"/api/projects/{MAIN}/prompts/change", expect=200)
        self.assertEqual(p12["version"], 4)
        _, p01, _ = self.c.call("GET", f"/api/projects/{MAIN}/prompts/privacy", expect=200)
        self.assertEqual(p01["version"], 2)

        # 取消：不落库、不记 run；同工具新草案自动取消旧 pending
        _, draft1, _ = self.c.call(
            "POST", "/api/assistant/messages", {"project_id": MAIN, "content": "把预算改成 7000"}, expect=200
        )
        a1 = draft1["actions"][-1]
        self.assertEqual(a1["state"], "pending")
        _, draft2, _ = self.c.call(
            "POST", "/api/assistant/messages", {"project_id": MAIN, "content": "把预算改成 7200"}, expect=200
        )
        a2 = draft2["actions"][-1]
        self.assertNotEqual(a1["id"], a2["id"])
        old = next(x for x in draft2["actions"] if x["id"] == a1["id"])
        self.assertEqual(old["state"], "cancelled")
        self.assertEqual(draft2["session"]["pending_count"], 1)
        _, cancelled, _ = self.c.call(
            "POST", f"/api/assistant/actions/{a2['id']}/confirm", {"decision": "cancel"}, expect=200
        )
        self.assertEqual(cancelled["action"]["state"], "cancelled")
        self.assertIsNone(cancelled["run_id"])
        self.assertEqual(cancelled["session"]["pending_count"], 0)
        _, proj2, _ = self.c.call("GET", f"/api/projects/{MAIN}", expect=200)
        self.assertEqual(proj2["project"]["data"]["budget"], 6800)

        # 幂等：重复确认 → 409 ACTION_DECIDED
        _, err, _ = self.c.call(
            "POST", f"/api/assistant/actions/{a2['id']}/confirm", {"decision": "apply"}, expect=409
        )
        self.assertEqual(err["error"]["code"], "ACTION_DECIDED")

        # 只读问答不会新增动作
        _, read, _ = self.c.call(
            "POST", "/api/assistant/messages", {"project_id": MAIN, "content": "EVM 怎么样？"}, expect=200
        )
        self.assertEqual([x["state"] for x in read["actions"] if x["state"] == "pending"], [])
        self._assert_no_pii(
            self.c.call("GET", f"/api/assistant/session?project_id={MAIN}", expect=200)[1], "assistant session"
        )

        # 删除会话 + 项目隔离
        _, deleted, _ = self.c.call("DELETE", f"/api/assistant/session?project_id={MAIN}", expect=200)
        self.assertEqual(deleted, {"ok": True, "deleted": True})
        _, after, _ = self.c.call("GET", f"/api/assistant/session?project_id={MAIN}", expect=200)
        self.assertIsNone(after["session"])
        _, lab, _ = self.c.call("GET", "/api/assistant/session?project_id=p_demo_lab", expect=200)
        self.assertIsNone(lab["session"])

    # ------------------------------------------------------------------ 新建 / 生成 / 待办重算
    def test_03_new_project_generate_and_recalculate(self) -> None:
        data = copy.deepcopy(registry.PROJECT_TEMPLATES[1]["data"])
        st, created, _ = self.c.call(
            "POST", "/api/projects", {"data": data, "settings": {"detail_level": "concise"}}, expect=201
        )
        self.assertEqual(st, 201)
        pid = created["project"]["project"]["id"]
        self.assertTrue(pid.startswith("p_"))
        self.assertEqual(created["project"]["project"]["settings"]["token_budget"], 3200)

        # 空项目 recalculate：nothing_to_do，仍记一条 run
        _, rec, _ = self.c.call(
            "POST", f"/api/projects/{pid}/recalculate", {"trigger": "canvas"}, expect=200
        )
        self.assertTrue(rec["nothing_to_do"])
        self.assertEqual(rec["generated"], [])
        self.assertTrue(rec["run_id"].startswith("run_"))
        _, rec_runs, _ = self.c.call("GET", f"/api/projects/{pid}/runs?kind=recalculate&trigger=canvas", expect=200)
        self.assertEqual(rec_runs["total"], 1)
        self.assertEqual(rec_runs["items"][0]["status"], "success")
        self.assertEqual(rec_runs["items"][0]["counts"]["total"], 0)

        # 只生成前 5 道 → run 记录 5 步；读取步骤 budget 应为 3200
        _, gen, _ = self.c.call(
            "POST",
            f"/api/projects/{pid}/generate",
            {"agent_keys": ["privacy", "requirements", "evm", "diagrams", "database"], "trigger": "canvas"},
            expect=200,
        )
        self.assertEqual(len(gen["generated"]), 5)
        self.assertEqual(gen["failed"], [])
        self.assertEqual(gen["skipped"], [])
        self.assertTrue(gen["run_id"].startswith("run_"))
        _, run, _ = self.c.call("GET", f"/api/runs/{gen['run_id']}", expect=200)
        self.assertEqual(run["run"]["trigger"], "canvas")
        self.assertEqual(run["run"]["kind"], "generate_all")
        self.assertEqual(len(run["steps"]), 5)
        self.assertTrue(all(s["budget"] == 3200 for s in run["steps"]))
        tool_names = [t["tool"] for t in run["steps"][0]["tool_calls"]]
        self.assertEqual(tool_names[0], "project.read")
        self.assertIn("privacy.scan", tool_names)

        # 画布：5 fresh + 8 locked；下一道可生成工序应为 frontend
        _, canvas, _ = self.c.call("GET", f"/api/projects/{pid}/canvas", expect=200)
        self.assertEqual(canvas["stats"]["fresh"], 5)
        self.assertEqual(canvas["stats"]["stale"], 0)
        self.assertEqual(canvas["next_action"]["type"], "generate")
        self.assertEqual(canvas["next_action"]["agent_key"], "frontend")

        # 未知 trigger 回退 ui，不报错
        _, single, _ = self.c.call(
            "POST", f"/api/projects/{pid}/agents/frontend/generate", {"trigger": "bogus"}, expect=200
        )
        self.assertTrue(single["run_id"].startswith("run_"))
        _, ui_runs, _ = self.c.call("GET", f"/api/projects/{pid}/runs?kind=generate_agent&trigger=ui", expect=200)
        self.assertEqual(ui_runs["total"], 1)
        self.assertEqual(ui_runs["items"][0]["trigger"], "ui")

        # 依赖缺失：A07 需要 database/frontend 已就绪（database 已有，frontend 已有）；A09 需要 version 未生成
        _, err, _ = self.c.call("POST", f"/api/projects/{pid}/agents/logging/generate", {}, expect=409)
        self.assertEqual(err["error"]["code"], "DEPS_MISSING")
        self.assertIn("version", err["error"]["details"]["missing_deps"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
