"""HTTP 端到端冒烟测试：自起随机端口服务 + 临时 SQLite，不依赖已启动的 8787。

运行：
    python -m unittest tests.test_http_api -v
"""

from __future__ import annotations

import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from app import registry
from app.server import create_server
from app.store import Store


class _Client:
    def __init__(self, base: str) -> None:
        self.base = base
        self.cookie = ""
        self.csrf = ""

    def login(self, account: str = "demo@zhicheng.local", password: str = "Demo@123456"):
        """V3：先以演示账号登录；后续请求自动带 Cookie，写请求自动带 CSRF。"""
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
        if expect is not None:
            if status != expect:
                raise AssertionError(
                    f"{method} {path}: expected HTTP {expect}, got {status}: {payload[:500]!r}"
                )
        if raw:
            return status, payload, res_headers
        try:
            parsed = json.loads(payload.decode("utf-8"))
        except Exception:
            parsed = payload
        return status, parsed, res_headers


class HttpApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory(prefix="zc_http_")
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

    # ------------------------------------------------------------------ 基础
    def test_01_health_meta_static(self) -> None:
        st, health, _ = self.c.call("GET", "/api/health", expect=200)
        self.assertTrue(health["ok"])
        self.assertEqual(health["projects"], 3)  # 主项目 + 次项目 + 社区 Fork 演示项目
        self.assertEqual(health["db"], "ok")
        self.assertFalse(health["ai"]["enabled"])

        st, meta, _ = self.c.call("GET", "/api/meta", expect=200)
        self.assertEqual(len(meta["agents"]), 13)
        self.assertEqual(meta["agents"][0]["glyph"], "脱")
        self.assertEqual(meta["agents"][2]["glyph"], "挣")
        self.assertEqual(meta["agents"][8]["glyph"], "日")
        self.assertEqual(meta["agents"][10]["glyph"], "档")
        self.assertIn("field_impact", meta)
        self.assertIn("project_templates", meta)
        self.assertEqual(len(meta["project_templates"]), 2)

        st, body, headers = self.c.call("GET", "/", raw=True, expect=200)
        self.assertIn("text/html", headers["Content-Type"])
        self.assertIn("智程提示词工坊", body.decode("utf-8"))

        st, body, headers = self.c.call("GET", "/assets/app.js", raw=True, expect=200)
        self.assertIn("javascript", headers["Content-Type"])
        self.assertIn("no-cache", headers["Cache-Control"])

        st, body, headers = self.c.call("GET", "/vendor/mermaid.min.js", raw=True, expect=200)
        self.assertIn("javascript", headers["Content-Type"])
        self.assertGreater(len(body), 100_000)

        st, err, _ = self.c.call("GET", "/api/nope", expect=404)
        self.assertEqual(err["error"]["code"], "NOT_FOUND")
        st, err, _ = self.c.call("GET", "/api/projects/no-such", expect=404)
        self.assertEqual(err["error"]["code"], "NOT_FOUND")

    def test_02_seed_detail_prompt_history(self) -> None:
        st, d, _ = self.c.call("GET", "/api/projects/p_demo_main", expect=200)
        self.assertEqual(d["project"]["code"], "ZC-2601")
        self.assertEqual(d["progress"]["generated"], 13)
        self.assertEqual(d["progress"]["total"], 13)
        self.assertEqual(d["progress"]["stale"], 0)
        self.assertEqual(d["progress"]["fresh"], 13)
        self.assertEqual(len(d["stages"]), 5)
        self.assertEqual(d["changes"]["count"], 2)
        self.assertEqual(d["changes"]["open"], None)
        self.assertEqual(d["feedback"]["count"], 5)
        self.assertEqual(len(d["feedback"]["suggestions"]), 5)
        self.assertTrue(d["evm"]["valid"])
        self.assertAlmostEqual(d["evm"]["spi"], 0.825, places=3)
        self.assertAlmostEqual(d["evm"]["cpi"], 0.859, places=3)
        self.assertEqual(d["project"]["masking"]["count"], 3)
        self.assertTrue(d["project"]["masking"]["has_sensitive"])
        self.assertNotIn("林晓雨", json.dumps(d, ensure_ascii=False))
        self.assertIn("林**", json.dumps(d, ensure_ascii=False))
        self.assertEqual(d["next_action"]["type"], "done")

        st, p, _ = self.c.call("GET", "/api/projects/p_demo_main/prompts/privacy", expect=200)
        self.assertEqual(p["agent_key"], "privacy")
        self.assertEqual(p["agent_id"], "A01")
        self.assertEqual(p["version"], 2)
        self.assertFalse(p["stale"])
        self.assertIn("A01", p["text"])
        self.assertIn("脱敏", p["text"])
        self.assertEqual(p["quality"]["failed"], 0)
        self.assertIn(p["quality"]["status"], ("pass", "warn"))
        self.assertGreater(p["tokens"], 2500)
        self.assertLessEqual(p["tokens"], p["budget"])
        self.assertNotIn("林晓雨", p["text"])
        self.assertNotIn("13800138000", p["text"])
        self.assertIn("138****8000", p["text"])

        st, h, _ = self.c.call("GET", "/api/projects/p_demo_main/prompts/privacy/history", expect=200)
        self.assertEqual([item["version"] for item in h["items"]], [2, 1])
        self.assertNotIn("text", h["items"][0])
        self.assertTrue(h["items"][0]["is_current"])
        self.assertFalse(h["items"][1]["is_current"])

        st, old, _ = self.c.call("GET", "/api/projects/p_demo_main/prompts/privacy/history/1", expect=200)
        self.assertEqual(old["version"], 1)
        self.assertTrue(old["text"])
        self.assertNotEqual(old["context_hash"], p["context_hash"])
        st, err, _ = self.c.call("GET", "/api/projects/p_demo_main/prompts/privacy/history/99", expect=404)
        self.assertEqual(err["error"]["code"], "NOT_FOUND")

        # 阶段 2 的次项目只生成了 5 条；依赖未满足应给出 DEPS_MISSING 与缺失清单
        st, lab, _ = self.c.call("GET", "/api/projects/p_demo_lab", expect=200)
        self.assertEqual(lab["progress"]["generated"], 5)
        st, err, _ = self.c.call("POST", "/api/projects/p_demo_lab/agents/backend/generate", {"use_ai": None}, expect=409)
        self.assertEqual(err["error"]["code"], "DEPS_MISSING")
        self.assertEqual(err["error"]["details"]["missing_deps"], ["frontend"])
        st, err, _ = self.c.call("POST", "/api/projects/p_demo_lab/agents/feedback/generate", {"use_ai": None}, expect=409)
        self.assertEqual(err["error"]["code"], "DEPS_MISSING")
        self.assertIn("docs", err["error"]["details"]["missing_deps"])
        self.assertIn("change", err["error"]["details"]["missing_deps"])

    def test_03_diagrams_and_export(self) -> None:
        st, dg, _ = self.c.call("GET", "/api/projects/p_demo_main/diagrams", expect=200)
        self.assertEqual(len(dg["diagrams"]), 5)
        self.assertEqual([d["key"] for d in dg["diagrams"]], ["use_case", "module", "architecture", "sequence", "er"])
        for d in dg["diagrams"]:
            self.assertTrue(d["mermaid"])
            self.assertTrue(d["drawio"])
            self.assertTrue(d["drawio_filename"].endswith(".drawio"))
            self.assertTrue(d["validation"]["ok"])
            self.assertEqual(d["validation"]["issues"], [])

        st, raw, headers = self.c.call("GET", "/api/projects/p_demo_main/diagrams/er/drawio", raw=True, expect=200)
        self.assertIn("application/xml", headers["Content-Type"])
        self.assertIn("attachment", headers["Content-Disposition"])
        self.assertIn("filename*=UTF-8''", headers["Content-Disposition"])
        self.assertTrue(raw.lstrip().startswith(b"<"))
        self.assertIn(b"mxfile", raw[:2000])

        st, err, _ = self.c.call("GET", "/api/projects/p_demo_main/diagrams/nope/drawio", expect=404)
        self.assertEqual(err["error"]["code"], "NOT_FOUND")

        st, raw, headers = self.c.call("GET", "/api/projects/p_demo_main/export", raw=True, expect=200)
        self.assertIn("application/zip", headers["Content-Type"])
        self.assertIn("attachment", headers["Content-Disposition"])
        zf = zipfile.ZipFile(io.BytesIO(raw))
        names = set(zf.namelist())
        for expected in ("README.md", "project.json", "REPORT.md", "quality/QUALITY-REPORT.json", "diagrams/DIAGRAMS.md"):
            self.assertIn(expected, names)
        self.assertIn("prompts/A01-privacy-v2.md", names)
        self.assertIn("prompts/A13-feedback-v3.md", names)
        self.assertIn("prompts/history/A03-evm-v1.md", names)
        self.assertIn("diagrams/D5-er.drawio", names)
        self.assertIn("diagrams/D1-use-case.mmd", names)
        readme = zf.read("README.md").decode("utf-8")
        self.assertIn("拾光集市", readme)
        report = zf.read("REPORT.md").decode("utf-8")
        self.assertIn("CHG-0002", report)
        self.assertIn("SPI", report)
        prompt_md = zf.read("prompts/A01-privacy-v2.md").decode("utf-8")
        self.assertNotIn("林晓雨", prompt_md)
        self.assertNotIn("13800138000", prompt_md)

    # ------------------------------------------------------------------ 主流程
    def test_04_full_project_lifecycle(self) -> None:
        template = dict(registry.PROJECT_TEMPLATES[0]["data"])
        template.update(
            {
                "name": "HTTP 冒烟测试项目",
                "description": "用于端到端验证的课程项目：支持任务发布、接单与评价。",
                "scope": "任务发布、接单、评价、后台管理",
                "entities": "用户、任务、订单、评价",
                "budget": 4800.0,
                "actual_cost": 1200.0,
                "planned_weeks": 8.0,
                "elapsed_weeks": 2.0,
                "percent_complete": 20.0,
                "raw_notes": "联系人：王小明，手机 13912345678，邮箱 wang.xiaoming@example.edu.cn",
            }
        )
        st, created, _ = self.c.call("POST", "/api/projects", {"data": template}, expect=201)
        self.assertIn("project", created)
        pid = created["project"]["project"]["id"]
        self.assertTrue(pid.startswith("p_"))
        self.assertEqual(created["project"]["project"]["masking"]["count"], 3)
        self.assertNotIn("王小明", json.dumps(created, ensure_ascii=False))

        # 空项目全量生成 → 13 条，A12/A13 也生成“暂无变更/暂无反馈”版本
        st, gen, _ = self.c.call("POST", f"/api/projects/{pid}/generate", {"use_ai": None}, expect=200)
        self.assertEqual(len(gen["generated"]), 13)
        self.assertEqual(gen["failed"], [])
        self.assertEqual(gen["skipped"], [])
        self.assertIsNone(gen["change"])
        st, d, _ = self.c.call("GET", f"/api/projects/{pid}", expect=200)
        self.assertEqual(d["progress"]["generated"], 13)
        self.assertEqual(d["progress"]["stale"], 0)
        self.assertEqual(d["next_action"]["type"], "done")

        # 单条生成：已有当前版本 → 升版本、历史 +1
        st, one, _ = self.c.call("POST", f"/api/projects/{pid}/agents/requirements/generate", {"use_ai": None}, expect=200)
        self.assertEqual(one["prompt"]["version"], 2)
        self.assertEqual(one["prompt"]["agent_key"], "requirements")
        self.assertEqual(one["generation"]["agent_key"], "requirements")
        self.assertIsNone(one["change"])
        st, hist, _ = self.c.call("GET", f"/api/projects/{pid}/prompts/requirements/history", expect=200)
        self.assertEqual(len(hist["items"]), 2)

        # PATCH 变更：改预算 → 新变更 open，EVM 相关与后续 Agent 进入 impacted
        cur_data = d["project"]["data"]
        new_data = dict(cur_data)
        new_data["budget"] = 5300.0
        st, upd, _ = self.c.call(
            "PATCH",
            f"/api/projects/{pid}",
            {"data": new_data, "change_note": "调整预算，联系人 13912345678"},
            expect=200,
        )
        self.assertTrue(upd["settings_changed"] is False)
        changed = {item["field"] for item in upd["changed_fields"]}
        self.assertEqual(changed, {"budget"})
        change = upd["change"]
        self.assertIsNotNone(change)
        self.assertEqual(change["status"], "open")
        impacted = [item["agent_key"] for item in change["impacted"]]
        self.assertIn("evm", impacted)
        self.assertIn("change", impacted)
        self.assertIn("feedback", impacted)
        self.assertIn("diagrams", impacted)
        self.assertNotIn("requirements", impacted)
        self.assertNotIn("privacy", impacted)
        self.assertEqual(set(change["remaining"]), set(impacted))
        self.assertNotIn("13912345678", json.dumps(upd, ensure_ascii=False))
        cid = change["id"]

        # 变更后，未受影响的 A01 仍为 fresh；受影响 A03 应 stale
        st, d, _ = self.c.call("GET", f"/api/projects/{pid}", expect=200)
        self.assertEqual(d["progress"]["stale"], len(impacted))
        self.assertEqual(d["next_action"]["type"], "change")
        self.assertEqual(d["next_action"]["change_id"], cid)
        st, evm_p, _ = self.c.call("GET", f"/api/projects/{pid}/prompts/evm", expect=200)
        self.assertTrue(evm_p["stale"])
        self.assertTrue(any("预算" in r or "EVM" in r or "挣值" in r for r in evm_p["stale_reasons"]))

        # 单条生成复盘 Agent（仍有非复盘项未生成）→ 允许 open 态生成，但不闭环
        st, retro, _ = self.c.call("POST", f"/api/projects/{pid}/agents/change/generate", {"use_ai": None}, expect=200)
        self.assertEqual(retro["prompt"]["agent_key"], "change")
        self.assertEqual(retro["change"]["id"], cid)
        self.assertEqual(retro["change"]["status"], "open")
        self.assertIn("change", retro["change"]["resolved_agents"])
        self.assertEqual(retro["change"]["resolved_count"], 1)

        # 先处理全部非复盘 impacted；此时 A12 已在 open 态生成并登记，只剩 A13
        non_retro = [k for k in impacted if k not in ("change", "feedback")]
        st, part, _ = self.c.call("POST", f"/api/projects/{pid}/generate", {"agent_keys": non_retro, "use_ai": None}, expect=200)
        self.assertEqual(part["failed"], [])
        self.assertEqual(part["change"]["status"], "open")
        self.assertEqual(set(part["change"]["remaining"]), {"feedback"})

        # 随后单独生成 A13 → 预登记剩余复盘项并闭环

        st, close, _ = self.c.call("POST", f"/api/projects/{pid}/agents/feedback/generate", {"use_ai": None}, expect=200)
        self.assertEqual(close["prompt"]["agent_key"], "feedback")
        self.assertEqual(close["change"]["status"], "resolved")
        self.assertEqual(close["change"]["remaining"], [])
        self.assertEqual(close["change"]["resolved_count"], len(impacted))
        st, d, _ = self.c.call("GET", f"/api/projects/{pid}", expect=200)
        self.assertEqual(d["progress"]["stale"], 0)
        self.assertEqual(d["progress"]["fresh"], 13)
        self.assertEqual(d["changes"]["open"], None)
        self.assertEqual(d["changes"]["latest"]["status"], "resolved")

        # 复盘提示词应引用该变更与最新元数据（A12 显示已闭环）
        st, p12, _ = self.c.call("GET", f"/api/projects/{pid}/prompts/change", expect=200)
        self.assertEqual(p12["version"], 3)  # v1 初始、v2 open 态单条、v3 闭环
        self.assertIn(cid, p12["text"])
        self.assertEqual(p12["change_id"], cid)
        self.assertNotIn("13912345678", p12["text"])

        # 反馈 → 评分、A13 stale、建议出现
        st, fb, _ = self.c.call(
            "POST",
            f"/api/projects/{pid}/feedback",
            {
                "agent_key": "frontend",
                "rating": 2,
                "outcome": "partial",
                "issue_tags": ["too_long", "missing_detail"],
                "comment": "提示词太长，状态管理部分不够细。联系我 13912345678",
            },
            expect=201,
        )
        self.assertEqual(fb["item"]["agent_key"], "frontend")
        self.assertEqual(fb["item"]["rating"], 2)
        self.assertEqual(fb["summary"]["count"], 1)
        self.assertTrue(fb["a13_stale"])
        self.assertNotIn("13912345678", json.dumps(fb, ensure_ascii=False))
        self.assertIn("139****5678", fb["item"]["comment"])
        st, d, _ = self.c.call("GET", f"/api/projects/{pid}", expect=200)
        self.assertEqual(d["progress"]["stale"], 1)
        self.assertEqual(d["next_action"]["type"], "generate")
        self.assertEqual(d["next_action"]["label"], "待重算")
        self.assertEqual(d["next_action"]["agent_key"], "feedback")

        # 套用建议（S-CONCISE 切换精简档 / 或调整 tokens）+ 全量重生成
        st, fbv, _ = self.c.call("GET", f"/api/projects/{pid}/feedback", expect=200)
        sug_ids = [s["id"] for s in fbv["summary"]["suggestions"]]
        self.assertIn("S-CONCISE", sug_ids)
        st, applied, _ = self.c.call(
            "POST",
            f"/api/projects/{pid}/feedback/apply",
            {"suggestion_ids": ["S-CONCISE"], "regenerate": True, "use_ai": None},
            expect=200,
        )
        self.assertEqual([a["id"] for a in applied["applied"]], ["S-CONCISE"])
        self.assertEqual(applied["failed"], [])
        self.assertGreaterEqual(len(applied["generated"]), 13)
        self.assertEqual(applied["settings"]["detail_level"], "concise")
        self.assertEqual(applied["summary"]["count"], 1)
        st, d, _ = self.c.call("GET", f"/api/projects/{pid}", expect=200)
        self.assertEqual(d["progress"]["stale"], 0)
        self.assertEqual(d["project"]["settings"]["detail_level"], "concise")
        st, p13, _ = self.c.call("GET", f"/api/projects/{pid}/prompts/feedback", expect=200)
        self.assertFalse(p13["stale"])
        self.assertIn("提示词太长", p13["text"])
        self.assertEqual(p13["quality"]["failed"], 0)
        self.assertIn(p13["quality"]["status"], ("pass", "warn"))

        # 仅改设置 → 不产生变更事件
        st, sres, _ = self.c.call("PATCH", f"/api/projects/{pid}", {"settings": {"detail_level": "standard", "include_examples": True}}, expect=200)
        self.assertIsNone(sres["change"])
        self.assertTrue(sres["settings_changed"])
        st, d, _ = self.c.call("GET", f"/api/projects/{pid}", expect=200)
        self.assertEqual(d["progress"]["stale"], 13)

        # 无效请求
        st, err, _ = self.c.call("POST", "/api/projects", {"data": {"name": ""}}, expect=400)
        self.assertEqual(err["error"]["code"], "VALIDATION_ERROR")
        self.assertTrue(err["error"]["details"])
        # 实际成本 AC 允许大于预算 BAC（成本超支），不再作为校验错误拒绝
        st, over, _ = self.c.call("PATCH", f"/api/projects/{pid}", {"data": {"budget": 1000, "actual_cost": 5000}}, expect=200)
        self.assertEqual(over["project"]["project"]["data"]["actual_cost"], 5000)
        self.assertEqual(over["project"]["project"]["data"]["budget"], 1000)
        st, err, _ = self.c.call("PATCH", "/api/projects/nope", {"data": {"name": "x"}}, expect=404)
        self.assertEqual(err["error"]["code"], "NOT_FOUND")

        # 删除
        st, dele, _ = self.c.call("DELETE", f"/api/projects/{pid}", expect=200)
        self.assertTrue(dele["ok"])
        self.c.call("GET", f"/api/projects/{pid}", expect=404)

    def test_05_bad_json_and_reset(self) -> None:
        req = urllib.request.Request(
            self.c.base + "/api/projects",
            data=b"{bad json",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            urllib.request.urlopen(req, timeout=10)
            self.fail("expected HTTPError")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 400)
            payload = json.loads(exc.read().decode("utf-8"))
            self.assertEqual(payload["error"]["code"], "BAD_JSON")

        st, reset, _ = self.c.call("POST", "/api/demo/reset", {}, expect=200)
        self.assertTrue(reset["ok"])
        st, projects, _ = self.c.call("GET", "/api/projects", expect=200)
        self.assertEqual([p["id"] for p in projects["projects"]], ["p_demo_main", "p_demo_lab"])
        st, d, _ = self.c.call("GET", "/api/projects/p_demo_main", expect=200)
        self.assertEqual(d["progress"]["generated"], 13)
        self.assertEqual(d["progress"]["stale"], 0)
        self.assertEqual(d["changes"]["count"], 2)
        self.assertEqual(d["changes"]["open"], None)
        self.assertEqual(d["feedback"]["count"], 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
