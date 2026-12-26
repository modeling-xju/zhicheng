"""HTTP 层 V3.1 缓存命中回归：共享前缀、项目级缓存摘要、对齐/失效与执行缓存字段。

自起随机端口服务 + 临时 SQLite，不依赖已启动的 8787，不触碰 data/workshop.db。

运行：
    python -m unittest tests.test_v3_cache_api -v
"""

from __future__ import annotations

import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from app.server import create_server

MAIN = "p_demo_main"
LAB = "p_demo_lab"


class _Client:
    def __init__(self, base: str) -> None:
        self.base = base
        self.cookie = ""
        self.csrf = ""

    def login(self, account: str = "demo@zhicheng.local", password: str = "Demo@123456"):
        _, payload, headers = self.call("POST", "/api/auth/login", {"account": account, "password": password}, expect=200)
        self.cookie = (headers.get("Set-Cookie") or "").split(";", 1)[0]
        self.csrf = str(payload.get("csrf_token") or "")
        if not self.cookie or not self.csrf:
            raise AssertionError(f"login did not return session/csrf: {payload!r}")
        return payload

    def call(self, method: str, path: str, body=None, *, expect: int | None = None):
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
        try:
            parsed = json.loads(payload.decode("utf-8"))
        except Exception:
            parsed = payload
        return status, parsed, res_headers


class V3CacheApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory(prefix="zc_v3_cache_api_")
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

    # ------------------------------------------------------------------ helpers
    def _new_project(self, detail_level: str = "standard") -> tuple[str, dict]:
        """从主项目数据复制一个新项目（不含提示词）。"""
        _, main, _ = self.c.call("GET", f"/api/projects/{MAIN}", expect=200)
        body = {"data": main["project"]["data"], "settings": {"detail_level": detail_level, "include_examples": True}}
        _, created, _ = self.c.call("POST", "/api/projects", body, expect=201)
        return created["project"]["project"]["id"], created

    def _generate_all(self, pid: str) -> dict:
        _, res, _ = self.c.call("POST", f"/api/projects/{pid}/generate", {}, expect=200)
        return res

    # ------------------------------------------------------------------ meta / health
    def test_01_meta_and_health_expose_cache_contract(self) -> None:
        _, health, _ = self.c.call("GET", "/api/health", expect=200)
        self.assertEqual(health["version"], "3.1.0")
        self.assertTrue(health["features"]["prompt_cache"])

        _, meta, _ = self.c.call("GET", "/api/meta", expect=200)
        self.assertEqual(meta["app"]["version"], "3.1.0")
        self.assertTrue(meta["features"]["prompt_cache"])
        cache_meta = meta["cache"]
        self.assertEqual(cache_meta["layout"], "zc-cache-v1")
        self.assertEqual(cache_meta["heading"], "## 共享缓存前缀")
        self.assertEqual(cache_meta["agents"], 13)
        self.assertEqual(
            cache_meta["shared_fields"],
            ["name", "project_type", "course_profile", "description", "scope", "entities", "extra_requirements"],
        )
        self.assertIn("ZC-CACHE", cache_meta["marker"])
        self.assertTrue(cache_meta["notice"])
        self.assertTrue(cache_meta["savings_note"])
        # 项目级缓存在 meta 中不泄漏任何 PII
        blob = json.dumps(meta, ensure_ascii=False)
        for pii in ("林晓雨", "13800138000"):
            self.assertNotIn(pii, blob)

    # ------------------------------------------------------------------ 种子摘要
    def test_02_seed_cache_summary_and_prompt_prefix(self) -> None:
        _, detail, _ = self.c.call("GET", f"/api/projects/{MAIN}", expect=200)
        cache = detail["cache"]
        self.assertEqual(cache["layout"], "zc-cache-v1")
        self.assertTrue(cache["key"].startswith("zc1:ZC-2601:"))
        self.assertGreater(cache["prefix_tokens"], 500)
        self.assertEqual(cache["agents"], 13)
        self.assertEqual(cache["prompts_ready"], 13)
        self.assertEqual(cache["aligned"], 13)
        self.assertTrue(cache["cacheable"])
        self.assertEqual(cache["saved_tokens"], cache["prefix_tokens"] * 12)
        self.assertAlmostEqual(cache["saved_ratio"], round(cache["saved_tokens"] / cache["total_tokens"], 4), places=4)
        self.assertGreater(cache["saved_ratio"], 0.15)
        self.assertEqual(cache["expected"]["key"], cache["key"])
        self.assertEqual(cache["expected"]["prefix_tokens"], cache["prefix_tokens"])
        self.assertGreater(cache["expected"]["prefix_chars"], 1000)
        self.assertTrue(all(p["prefix_chars"] == cache["expected"]["prefix_chars"] for p in cache["prompts"]))
        self.assertEqual(len(cache["prompts"]), 13)
        self.assertTrue(all(p["matches"] and p["key"] == cache["key"] for p in cache["prompts"]))

        # 逐条提示词：PREFIX 在文首、键一致、与项目摘要一致
        texts: dict[str, str] = {}
        for item in detail["stages"][0]["agents"][:2] + detail["stages"][1]["agents"][:1]:
            key = item["key"]
            _, prompt, _ = self.c.call("GET", f"/api/projects/{MAIN}/prompts/{key}", expect=200)
            self.assertEqual(prompt["cache"]["key"], cache["key"])
            self.assertEqual(prompt["cache"]["prefix_tokens"], cache["prefix_tokens"])
            self.assertTrue(prompt["text"].startswith("<!-- ZC-CACHE key=" + cache["key"] + " "))
            self.assertIn("<!-- /ZC-CACHE -->", prompt["text"])
            self.assertIn("## 共享缓存前缀", prompt["text"])
            texts[key] = prompt["text"]

        # 13 条提示词的缓存前缀必须逐字相同
        prefixes = set()
        for agent_key in ("privacy", "requirements", "evm", "diagrams", "database", "frontend", "backend",
                          "version", "logging", "security", "docs", "change", "feedback"):
            _, prompt, _ = self.c.call("GET", f"/api/projects/{MAIN}/prompts/{agent_key}", expect=200)
            text = prompt["text"]
            end = text.find("<!-- /ZC-CACHE -->")
            self.assertGreater(end, 0, f"{agent_key}: missing cache end marker")
            prefixes.add(text[: end + len("<!-- /ZC-CACHE -->")])
        self.assertEqual(len(prefixes), 1, "13 条提示词的共享前缀应完全一致")

        # 次项目：5 条已生成，同样对齐；不复用主项目 key
        _, lab, _ = self.c.call("GET", f"/api/projects/{LAB}", expect=200)
        lab_cache = lab["cache"]
        self.assertEqual(lab_cache["prompts_ready"], 5)
        self.assertEqual(lab_cache["aligned"], 5)
        self.assertEqual(lab_cache["saved_tokens"], lab_cache["prefix_tokens"] * 4)
        self.assertNotEqual(lab_cache["key"], cache["key"])

    # ------------------------------------------------------------------ 档位变化
    def test_03_detail_level_switch_keeps_shared_prefix_aligned(self) -> None:
        """档位只影响正文与输出要求，不改变共享前缀；切档后旧前缀仍可复用。"""
        pid, _ = self._new_project("standard")
        self._generate_all(pid)
        _, before, _ = self.c.call("GET", f"/api/projects/{pid}", expect=200)
        old_key = before["cache"]["key"]
        old_prefix = before["cache"]["prefix_tokens"]
        old_total = before["cache"]["total_tokens"]
        self.assertEqual(before["cache"]["aligned"], 13)
        self.assertGreater(before["cache"]["saved_tokens"], 0)

        # 切到详尽档：正文待重算，但共享前缀与键不变 → 仍 13/13 对齐，节省不归零
        self.c.call("PATCH", f"/api/projects/{pid}", {"settings": {"detail_level": "detailed", "include_examples": True}}, expect=200)
        _, mid, _ = self.c.call("GET", f"/api/projects/{pid}", expect=200)
        mid_cache = mid["cache"]
        self.assertEqual(mid_cache["detail"], "detailed")
        self.assertEqual(mid_cache["key"], old_key)
        self.assertEqual(mid_cache["prefix_tokens"], old_prefix)
        self.assertEqual(mid_cache["prompts_ready"], 13)
        self.assertEqual(mid_cache["aligned"], 13)
        self.assertEqual(mid_cache["saved_tokens"], old_prefix * 12)
        self.assertTrue(all(p["stale"] for p in mid_cache["prompts"]))
        self.assertTrue(all(p["matches"] for p in mid_cache["prompts"]))

        # 重生成后正文变长、总 token 变化，但共享前缀与键保持不变
        self._generate_all(pid)
        _, after, _ = self.c.call("GET", f"/api/projects/{pid}", expect=200)
        after_cache = after["cache"]
        self.assertEqual(after_cache["key"], old_key)
        self.assertEqual(after_cache["prefix_tokens"], old_prefix)
        self.assertEqual(after_cache["aligned"], 13)
        self.assertEqual(after_cache["saved_tokens"], old_prefix * 12)
        self.assertGreater(after_cache["total_tokens"], old_total)
        self.assertTrue(all(not p["stale"] for p in after_cache["prompts"]))

    # ------------------------------------------------------------------ 字段变化
    def test_04_field_change_breaks_alignment_until_regenerated(self) -> None:
        pid, _ = self._new_project("standard")
        self._generate_all(pid)
        _, before, _ = self.c.call("GET", f"/api/projects/{pid}", expect=200)
        old_key = before["cache"]["key"]
        self.assertEqual(before["cache"]["aligned"], 13)

        # 改共享字段：键立即变化；旧提示词仍是旧键 → 0 对齐、0 节省；A12/A13 也待重算
        self.c.call(
            "PATCH",
            f"/api/projects/{pid}",
            {"data": {"description": "面向在校学生的校园闲置物品交易平台（V3.1 缓存对齐回归：新增信用分与举报仲裁流程）。"}},
            expect=200,
        )
        _, mid, _ = self.c.call("GET", f"/api/projects/{pid}", expect=200)
        mid_cache = mid["cache"]
        self.assertNotEqual(mid_cache["key"], old_key)
        self.assertEqual(mid_cache["aligned"], 0)
        self.assertEqual(mid_cache["saved_tokens"], 0)
        self.assertTrue(all(not p["matches"] for p in mid_cache["prompts"]))
        old_prompt = next(p for p in mid["stages"][0]["agents"] if p["key"] == "privacy")["prompt"]
        self.assertEqual(old_prompt["cache"]["key"], old_key)

        # 按依赖闭包重算（含 A12/A13 闭环）后，13 条重新对齐到新键
        _, change_view, _ = self.c.call("GET", f"/api/projects/{pid}/changes", expect=200)
        open_change = change_view["open_change"]
        self.assertIsNotNone(open_change)
        self.c.call("POST", f"/api/projects/{pid}/changes/{open_change['id']}/regenerate", {}, expect=200)
        _, after, _ = self.c.call("GET", f"/api/projects/{pid}", expect=200)
        after_cache = after["cache"]
        self.assertEqual(after_cache["key"], mid_cache["key"])
        self.assertEqual(after_cache["aligned"], 13)
        self.assertEqual(after_cache["saved_tokens"], after_cache["prefix_tokens"] * 12)
        self.assertTrue(all(p["matches"] for p in after_cache["prompts"]))

    # ------------------------------------------------------------------ 单节点重生成保持前缀
    def test_05_single_regenerate_keeps_prefix_and_alignment(self) -> None:
        pid, _ = self._new_project("concise")
        self._generate_all(pid)
        _, before, _ = self.c.call("GET", f"/api/projects/{pid}", expect=200)
        key = before["cache"]["key"]
        prefix = before["cache"]["prefix_tokens"]
        self.c.call("POST", f"/api/projects/{pid}/agents/privacy/generate", {}, expect=200)
        _, after, _ = self.c.call("GET", f"/api/projects/{pid}", expect=200)
        cache = after["cache"]
        self.assertEqual(cache["key"], key)
        self.assertEqual(cache["prefix_tokens"], prefix)
        self.assertEqual(cache["aligned"], 13)
        self.assertEqual(cache["saved_tokens"], prefix * 12)
        privacy = next(p for p in cache["prompts"] if p["agent_key"] == "privacy")
        self.assertGreaterEqual(privacy["version"], 2)
        self.assertTrue(privacy["matches"])

    # ------------------------------------------------------------------ 执行缓存字段
    def test_06_demo_execution_reports_cache_hit(self) -> None:
        _, detail, _ = self.c.call("GET", f"/api/projects/{MAIN}", expect=200)
        prefix = detail["cache"]["prefix_tokens"]

        st, created, _ = self.c.call(
            "POST", f"/api/projects/{MAIN}/executions", {"agent_key": "privacy", "source": "demo"}, expect=202
        )
        execution = created.get("execution") or created
        eid = execution["id"]
        for _ in range(60):
            _, got, _ = self.c.call("GET", f"/api/executions/{eid}", expect=200)
            ex = got.get("execution") or got
            if ex["status"] not in ("queued", "running"):
                break
            time.sleep(0.25)
        self.assertEqual(ex["status"], "done", ex)
        self.assertEqual(ex["provider"], "demo")
        self.assertTrue(ex["cache_hit"])
        self.assertEqual(ex["cached_tokens"], prefix)
        self.assertEqual(ex["cached_tokens"], min(prefix, ex["input_tokens"]))
        self.assertGreater(ex["cache_hit_rate"], 0.0)
        self.assertLessEqual(ex["cache_hit_rate"], 1.0)
        self.assertGreaterEqual(ex["cache_savings_credits"], 0)
        self.assertEqual(ex["credits"], 0)  # demo 不扣积分
        self.assertGreater(len(ex["output"]), 20)
        self.assertIn("演示引擎", ex["output"])

        # 列表项与详情字段一致（列表不含 output 全文）
        _, listing, _ = self.c.call("GET", f"/api/projects/{MAIN}/executions", expect=200)
        row = next(item for item in listing["items"] if item["id"] == eid)
        self.assertEqual(row["cached_tokens"], prefix)
        self.assertTrue(row["cache_hit"])
        self.assertEqual(row["cache_hit_rate"], ex["cache_hit_rate"])
        self.assertEqual(row["cache_savings_credits"], ex["cache_savings_credits"])
        self.assertNotIn("output", row)

        # 按 agent_key 过滤后仍带缓存字段（account 页执行记录用）
        _, filtered, _ = self.c.call("GET", f"/api/projects/{MAIN}/executions?agent_key=privacy", expect=200)
        fresh = next(item for item in filtered["items"] if item["id"] == eid)
        self.assertEqual(fresh["cached_tokens"], prefix)
        self.assertTrue(fresh["cache_hit"])


if __name__ == "__main__":
    unittest.main()
