"""V3 提示词前缀缓存：用量解析 / 计费折扣 / 执行落库与视图 / 旧库迁移 / Bridge 回填 单测。

覆盖：
- provider usage 解析：DeepSeek ``prompt_cache_hit_tokens``、OpenAI
  ``prompt_tokens_details.cached_tokens``、通用 ``cached_tokens`` /
  ``cache_read_input_tokens``、嵌套 ``prompt_cache_hit_tokens``、无缓存字段、超 prompt clamp；
  ``llm.chat`` 的 usage 含 ``cached_tokens`` / ``cache_miss_tokens``。
- 计费：无缓存时与旧公式逐值一致；缓存命中输入按 10% 计价；最低 1 积分；
  ``cached > prompt`` 时 clamp；负值归零；``cache_savings_credits = cost_without_cache - cost_with_cache``。
- 演示执行：提示词带真实共享前缀标记时 ``cached_tokens = min(prefix_tokens, prompt_tokens)``，
  视图含 ``cache_hit`` / ``cache_hit_rate`` / ``cache_savings_credits``；无标记（旧提示词 /
  覆盖 prompt / 标记不在文首）为 0。
- 平台 / BYOK：采用 provider 真实缓存用量并落库、按折扣计费；无缓存字段不伪造（即使提示词带标记）。
- 旧库迁移：缺 ``cached_tokens`` 列的 ``ai_executions`` 由 Store 打开后原地补列，旧数据可读、默认 0。
- Bridge：``submit_task_result`` 支持 ``cached_tokens`` / ``prompt_tokens`` / ``completion_tokens``
  别名 / ``usage``；落库与任务详情 execution 视图一致；缺省 0；创建任务响应仍不含 prompt 全文。
- MCP：``zc_submit_result`` 透传 ``cached_tokens`` 与 token 别名，未传时保持旧 body 形状。

不联网：平台 / BYOK 的 HTTP 入口 ``llm._urlopen`` 替换为假响应；临时 DB。
运行：python -m unittest tests.test_v3_cache_exec -v
"""

from __future__ import annotations

import importlib.util
import json
import math
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import billing, executor, llm
from app.errors import ApiError
from app.store import Store, now_iso

PLATFORM_ENV_KEYS = (
    "ZC_PLATFORM_LLM_API_KEY",
    "ZC_PLATFORM_LLM_BASE_URL",
    "ZC_PLATFORM_LLM_MODEL",
    "ZC_PLATFORM_LLM_PROVIDER",
    "ZC_LLM_API_KEY",
    "ZC_LLM_BASE_URL",
    "ZC_LLM_MODEL",
)
PLATFORM_KEY = "sk-platform-cache-test-123456"
BYOK_KEY = "sk-byok-cache-test-1234567890"

RESULT_TEXT = "## 需求规格说明书\n\n1. 项目背景与目标\n2. 功能需求清单\n3. 验收标准"
PROMPT_LEGACY = "【需求立项提示词 v1】旧版提示词，无共享缓存前缀标记。\n# 角色：资深需求分析师"
PROMPT_BODY = "【需求立项专属正文】请为「拾光集市」产出需求规格说明书。\n# 角色：资深需求分析师"
# 约 1200 个中文字符：让输入 token 估算稳定超过 prefix_tokens=1200，且 0.9*1200 > 1000，
# 从而演示/平台计费在命中 1200 token 时至少省 1 积分（便于断言 savings ≥ 1）。
SHARED_BODY = "共享缓存前缀：项目快照、脱敏说明、全局强制约束、全局验收基线与全局禁止事项。" * 32

PREFIX_TOKENS = 1200


def _cache_marker(prefix_tokens=PREFIX_TOKENS, code="ZC-2601", hash10="0123456789"):
    return (
        f"<!-- ZC-CACHE key=zc1:{code}:{hash10} prefix_tokens={int(prefix_tokens)} "
        "hash=0123456789abcdef -->"
    )


def _cached_prompt(prefix_tokens=PREFIX_TOKENS, body=PROMPT_BODY, prefix_at_start=True):
    prefix = (
        _cache_marker(prefix_tokens)
        + "\n## 共享缓存前缀\n"
        + SHARED_BODY
        + "\n<!-- /ZC-CACHE -->\n\n"
    )
    if prefix_at_start:
        return prefix + body
    return "前置说明（不是共享前缀）。\n" + prefix + body


def _user(uid="u_owner", role="user", scopes=None):
    return {
        "id": uid,
        "name": uid,
        "role": role,
        "status": "active",
        "auth_via": "cookie",
        "scopes": list(scopes) if scopes is not None else ["read", "run"],
        "credits": 0,
    }


class _FakeHTTPResponse:
    def __init__(self, payload: dict):
        self._body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def read(self, *args, **kwargs):
        return self._body

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _fake_urlopen(captured, *, content=RESULT_TEXT, usage=None):
    """返回替换 ``llm._urlopen`` 的假实现：记录请求并回放 OpenAI 兼容响应。"""
    payload: dict = {"choices": [{"message": {"content": content}}]}
    if usage is not None:
        payload["usage"] = usage

    def _open(request, timeout=None):
        body = json.loads(request.data.decode("utf-8")) if request.data else {}
        captured.append(
            {
                "url": request.full_url,
                "authorization": request.get_header("Authorization"),
                "body": body,
            }
        )
        return _FakeHTTPResponse(payload)

    return _open


# ===========================================================================
# 1) usage 解析
# ===========================================================================


class UsageParsingTests(unittest.TestCase):
    def test_deepseek_prompt_cache_hit_and_miss(self):
        usage = {
            "prompt_tokens": 1000,
            "completion_tokens": 200,
            "total_tokens": 1200,
            "prompt_cache_hit_tokens": 640,
            "prompt_cache_miss_tokens": 360,
        }
        out = llm._extract_usage({"usage": usage})
        self.assertEqual(
            out,
            {
                "prompt_tokens": 1000,
                "completion_tokens": 200,
                "total_tokens": 1200,
                "cached_tokens": 640,
                "cache_miss_tokens": 360,
            },
        )

    def test_openai_prompt_tokens_details_cached_tokens(self):
        usage = {
            "prompt_tokens": 1000,
            "completion_tokens": 200,
            "total_tokens": 1200,
            "prompt_tokens_details": {"cached_tokens": 512},
        }
        out = llm._extract_usage({"usage": usage})
        self.assertEqual(out["prompt_tokens"], 1000)
        self.assertEqual(out["completion_tokens"], 200)
        self.assertEqual(out["total_tokens"], 1200)
        self.assertEqual(out["cached_tokens"], 512)
        self.assertEqual(out["cache_miss_tokens"], 488)

    def test_generic_top_level_cached_tokens(self):
        usage = {
            "prompt_tokens": 800,
            "completion_tokens": 100,
            "total_tokens": 900,
            "cached_tokens": 300,
        }
        out = llm._extract_usage({"usage": usage})
        self.assertEqual(out["cached_tokens"], 300)
        self.assertEqual(out["cache_miss_tokens"], 500)

    def test_generic_cache_read_input_tokens(self):
        usage = {
            "prompt_tokens": 800,
            "completion_tokens": 100,
            "total_tokens": 900,
            "cache_read_input_tokens": 256,
        }
        out = llm._extract_usage({"usage": usage})
        self.assertEqual(out["cached_tokens"], 256)
        self.assertEqual(out["cache_miss_tokens"], 544)

    def test_nested_prompt_cache_hit_tokens(self):
        usage = {
            "prompt_tokens": 1000,
            "completion_tokens": 100,
            "total_tokens": 1100,
            "prompt_tokens_details": {
                "prompt_cache_hit_tokens": 400,
                "prompt_cache_miss_tokens": 600,
            },
        }
        out = llm._extract_usage({"usage": usage})
        self.assertEqual(out["cached_tokens"], 400)
        self.assertEqual(out["cache_miss_tokens"], 600)

    def test_miss_only_derives_cached(self):
        usage = {
            "prompt_tokens": 1000,
            "completion_tokens": 0,
            "total_tokens": 1000,
            "prompt_cache_miss_tokens": 250,
        }
        out = llm._extract_usage({"usage": usage})
        self.assertEqual(out["cached_tokens"], 750)
        self.assertEqual(out["cache_miss_tokens"], 250)

    def test_no_cache_fields_keeps_legacy_semantics(self):
        usage = {"prompt_tokens": 1200, "completion_tokens": 800, "total_tokens": 2000}
        out = llm._extract_usage({"usage": usage})
        self.assertEqual(
            out,
            {
                "prompt_tokens": 1200,
                "completion_tokens": 800,
                "total_tokens": 2000,
                "cached_tokens": 0,
                "cache_miss_tokens": 1200,
            },
        )
        # 完全没有 usage 字段：全 0，不报错
        self.assertEqual(
            llm._extract_usage({}),
            {
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
                "cached_tokens": 0,
                "cache_miss_tokens": 0,
            },
        )

    def test_hit_exceeding_prompt_is_clamped(self):
        usage = {
            "prompt_tokens": 100,
            "completion_tokens": 10,
            "total_tokens": 110,
            "prompt_cache_hit_tokens": 500,
        }
        out = llm._extract_usage({"usage": usage})
        self.assertEqual(out["cached_tokens"], 100)
        self.assertEqual(out["cache_miss_tokens"], 0)

    def test_negative_and_string_values(self):
        usage = {
            "prompt_tokens": 1000,
            "completion_tokens": 0,
            "total_tokens": 1000,
            "prompt_cache_hit_tokens": -5,
            "prompt_cache_miss_tokens": -1,
            "cached_tokens": -7,
        }
        out = llm._extract_usage({"usage": usage})
        self.assertEqual(out["cached_tokens"], 0)
        self.assertEqual(out["cache_miss_tokens"], 1000)

        usage_str = {
            "prompt_tokens": 1000,
            "completion_tokens": 0,
            "total_tokens": 1000,
            "prompt_cache_hit_tokens": "300",
        }
        out2 = llm._extract_usage({"usage": usage_str})
        self.assertEqual(out2["cached_tokens"], 300)
        self.assertEqual(out2["cache_miss_tokens"], 700)

    def test_cache_usage_tokens_helper(self):
        self.assertEqual(
            llm.cache_usage_tokens({"prompt_tokens": 100, "prompt_cache_hit_tokens": 60}),
            (60, 40),
        )
        self.assertEqual(
            llm.cache_usage_tokens({"prompt_tokens": 100, "prompt_cache_miss_tokens": 30}),
            (70, 30),
        )
        # 显式 prompt_tokens 覆盖（billing 的 total 兜底场景）
        self.assertEqual(
            llm.cache_usage_tokens({"cached_tokens": 60}, prompt_tokens=100), (60, 40)
        )
        self.assertEqual(llm.cache_usage_tokens(None), (0, 0))

    def test_chat_non_stream_usage_includes_cache_fields(self):
        captured = []
        usage = {
            "prompt_tokens": 2000,
            "completion_tokens": 300,
            "total_tokens": 2300,
            "prompt_cache_hit_tokens": 1500,
            "prompt_cache_miss_tokens": 500,
        }
        credential = {
            "source": "platform",
            "provider": "deepseek",
            "api_key": "sk-test",
            "base_url": "https://api.deepseek.com/v1",
            "model": "deepseek-chat",
            "billing": True,
        }
        with mock.patch.object(
            llm, "_urlopen", side_effect=_fake_urlopen(captured, usage=usage)
        ):
            out = llm.chat(credential, [{"role": "user", "content": "请输出摘要"}])
        self.assertEqual(out["content"], RESULT_TEXT)
        self.assertEqual(
            out["usage"],
            {
                "prompt_tokens": 2000,
                "completion_tokens": 300,
                "total_tokens": 2300,
                "cached_tokens": 1500,
                "cache_miss_tokens": 500,
            },
        )
        self.assertEqual(out["source"], "platform")
        self.assertEqual(len(captured), 1)
        self.assertIs(captured[0]["body"]["stream"], False)

    def test_chat_openai_details_usage(self):
        captured = []
        usage = {
            "prompt_tokens": 4000,
            "completion_tokens": 1000,
            "total_tokens": 5000,
            "prompt_tokens_details": {"cached_tokens": 3000},
        }
        credential = {
            "source": "byok",
            "provider": "openai",
            "api_key": "sk-test",
            "base_url": "https://api.openai.com/v1",
            "model": "gpt-4o-mini",
            "billing": False,
        }
        with mock.patch.object(
            llm, "_urlopen", side_effect=_fake_urlopen(captured, usage=usage)
        ):
            out = llm.chat(credential, "hello")
        self.assertEqual(out["usage"]["cached_tokens"], 3000)
        self.assertEqual(out["usage"]["cache_miss_tokens"], 1000)
        self.assertEqual(out["usage"]["prompt_tokens"], 4000)
        self.assertEqual(out["usage"]["completion_tokens"], 1000)

    def test_chat_demo_usage_has_zero_cached(self):
        out = llm.chat(llm.demo_credential(), "请输出摘要")
        self.assertEqual(out["source"], "demo")
        usage = out["usage"]
        self.assertEqual(usage["cached_tokens"], 0)
        self.assertEqual(usage["cache_miss_tokens"], usage["prompt_tokens"])
        self.assertEqual(
            usage["total_tokens"], usage["prompt_tokens"] + usage["completion_tokens"]
        )
        self.assertGreater(usage["prompt_tokens"], 0)


# ===========================================================================
# 2) 缓存折扣计费
# ===========================================================================


class CacheBillingTests(unittest.TestCase):
    @staticmethod
    def _legacy_cost(usage):
        """改动前的历史公式（用于逐值对照）。"""
        prompt = max(0, int(usage.get("prompt_tokens") or 0))
        completion = max(0, int(usage.get("completion_tokens") or 0))
        if prompt == 0 and completion == 0:
            prompt = max(0, int(usage.get("total_tokens") or 0))
        raw = prompt + 2 * completion
        if raw <= 0:
            return 1
        return max(1, math.ceil(raw / 1000))

    def test_without_cache_matches_legacy_formula(self):
        cases = [
            {"prompt_tokens": 0, "completion_tokens": 0},
            {"prompt_tokens": 1},
            {"prompt_tokens": 999},
            {"prompt_tokens": 1000},
            {"prompt_tokens": 1001},
            {"prompt_tokens": 1200, "completion_tokens": 800},
            {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 100},
            {"total_tokens": 150},
            {"prompt_tokens": 2000, "completion_tokens": 500},
            {"prompt_tokens": 1200, "completion_tokens": 800, "cached_tokens": 0},
            {"prompt_tokens": 1200, "completion_tokens": 800, "prompt_cache_hit_tokens": 0},
        ]
        for usage in cases:
            with self.subTest(usage=usage):
                legacy = self._legacy_cost(usage)
                self.assertEqual(billing.usage_cost_without_cache(usage), legacy)
                self.assertEqual(billing.usage_cost_credits(usage), legacy)
                self.assertEqual(billing.credit_usage_for_tokens(usage), legacy)
                self.assertEqual(billing.usage_cache_savings(usage), 0)

    def test_cached_input_charged_at_ten_percent(self):
        cases = [
            # (usage, expected_with_cache, expected_without_cache, expected_savings)
            ({"prompt_tokens": 2000, "completion_tokens": 0, "cached_tokens": 2000}, 1, 2, 1),
            ({"prompt_tokens": 10000, "completion_tokens": 0, "cached_tokens": 9000}, 2, 10, 8),
            ({"prompt_tokens": 2000, "completion_tokens": 500, "cached_tokens": 1500}, 2, 3, 1),
            ({"prompt_tokens": 1200, "completion_tokens": 800, "cached_tokens": 1000}, 2, 3, 1),
            ({"prompt_tokens": 1000, "completion_tokens": 0, "cached_tokens": 500}, 1, 1, 0),
            # billable_input = 500-500+0.1*500 = 50 → 1；无缓存 = 500 → 1
        ]
        for usage, with_cache, without_cache, savings in cases:
            with self.subTest(usage=usage):
                self.assertEqual(billing.usage_cost_credits(usage), with_cache)
                self.assertEqual(billing.usage_cost_without_cache(usage), without_cache)
                self.assertEqual(billing.usage_cache_savings(usage), savings)
                self.assertEqual(billing.credit_usage_for_tokens(usage), with_cache)

    def test_min_one_credit(self):
        self.assertEqual(billing.usage_cost_credits({}), 1)
        self.assertEqual(billing.usage_cost_credits(None), 1)
        self.assertEqual(billing.usage_cost_credits("bad"), 1)
        self.assertEqual(billing.usage_cost_credits({"prompt_tokens": 10, "cached_tokens": 10}), 1)
        self.assertEqual(billing.usage_cost_credits({"prompt_tokens": 1000, "cached_tokens": 1000}), 1)
        self.assertEqual(billing.usage_cost_credits({"prompt_tokens": 1001, "cached_tokens": 1001}), 1)
        # 1001 全命中：无缓存 2 → 省 1
        self.assertEqual(billing.usage_cache_savings({"prompt_tokens": 1001, "cached_tokens": 1001}), 1)

    def test_tenth_token_precision_at_ceil_boundary(self):
        # billable = 1000-900+0.1*900 = 190；+2*405 = 1000 → 恰好 1000 → 1 积分（不能因浮点误差变 2）
        usage = {"prompt_tokens": 1000, "completion_tokens": 405, "cached_tokens": 900}
        self.assertEqual(billing.usage_cost_credits(usage), 1)
        self.assertEqual(billing.usage_cost_without_cache(usage), 2)
        self.assertEqual(billing.usage_cache_savings(usage), 1)
        # 再多 1 个 completion token：1000.2 → 2 积分
        usage2 = {"prompt_tokens": 1000, "completion_tokens": 406, "cached_tokens": 900}
        self.assertEqual(billing.usage_cost_credits(usage2), 2)
        self.assertEqual(billing.usage_cache_savings(usage2), 0)

    def test_cached_greater_than_prompt_is_clamped(self):
        # cached=9000 超出 prompt=5000 → clamp 为 5000，billable=500 → 1 积分
        over = {"prompt_tokens": 5000, "completion_tokens": 0, "cached_tokens": 9000}
        exact = {"prompt_tokens": 5000, "completion_tokens": 0, "cached_tokens": 5000}
        self.assertEqual(billing.usage_cost_credits(over), 1)
        self.assertEqual(billing.usage_cost_credits(over), billing.usage_cost_credits(exact))
        self.assertEqual(billing.usage_cost_without_cache(over), 5)
        self.assertEqual(billing.usage_cache_savings(over), 4)

    def test_negative_values_clamped_to_zero(self):
        neg = {"prompt_tokens": -500, "completion_tokens": -10, "cached_tokens": -20}
        self.assertEqual(billing.usage_cost_credits(neg), 1)
        self.assertEqual(billing.usage_cost_without_cache(neg), 1)
        self.assertEqual(billing.usage_cache_savings(neg), 0)
        self.assertEqual(
            billing.usage_cost_credits({"prompt_tokens": 1000, "cached_tokens": -100}),
            billing.usage_cost_credits({"prompt_tokens": 1000, "cached_tokens": 0}),
        )
        self.assertEqual(
            billing.usage_cost_credits(
                {"prompt_tokens": 2000, "completion_tokens": 0, "prompt_cache_hit_tokens": -5}
            ),
            2,
        )

    def test_raw_provider_cache_fields_are_honored(self):
        usages = [
            {"prompt_tokens": 10000, "completion_tokens": 0, "prompt_cache_hit_tokens": 9000},
            {
                "prompt_tokens": 10000,
                "completion_tokens": 0,
                "prompt_tokens_details": {"cached_tokens": 9000},
            },
            {"prompt_tokens": 10000, "completion_tokens": 0, "cache_read_input_tokens": 9000},
        ]
        for usage in usages:
            with self.subTest(usage=usage):
                self.assertEqual(billing.usage_cost_credits(usage), 2)
                self.assertEqual(billing.usage_cost_without_cache(usage), 10)
                self.assertEqual(billing.usage_cache_savings(usage), 8)

    def test_total_tokens_fallback_with_cached(self):
        usage = {"total_tokens": 10000, "cached_tokens": 9000}
        self.assertEqual(billing.usage_cost_without_cache(usage), 10)
        self.assertEqual(billing.usage_cost_credits(usage), 2)
        self.assertEqual(billing.usage_cache_savings(usage), 8)

    def test_savings_definition_and_alias(self):
        usages = [
            {"prompt_tokens": 10000, "completion_tokens": 0, "cached_tokens": 9000},
            {"prompt_tokens": 1200, "completion_tokens": 800, "cached_tokens": 1000},
            {"prompt_tokens": 1200, "completion_tokens": 800},
            {"prompt_tokens": 5000, "completion_tokens": 100, "cached_tokens": 9000},
            {},
        ]
        for usage in usages:
            with self.subTest(usage=usage):
                savings = billing.usage_cache_savings(usage)
                self.assertIsInstance(savings, int)
                self.assertGreaterEqual(savings, 0)
                self.assertEqual(
                    savings,
                    billing.usage_cost_without_cache(usage) - billing.usage_cost_credits(usage),
                )
                # 语义别名与 cache_savings_credits 字段一致
                self.assertEqual(billing.cache_savings_credits(usage), savings)


# ===========================================================================
# 3) 执行 / 落库 / 视图 / 旧库迁移 / Bridge
# ===========================================================================


class CacheExecCase(unittest.TestCase):
    """临时 DB + 最小种子（owner 用户、p_test 项目、带标记的 requirements 提示词、旧版 backend 提示词）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.db_path = Path(self._tmp.name) / "v3_cache_exec_test.db"
        self.store = Store(self.db_path)
        self.addCleanup(self.store.close)
        self._env_backup = {key: os.environ.get(key) for key in PLATFORM_ENV_KEYS}
        for key in PLATFORM_ENV_KEYS:
            os.environ.pop(key, None)
        self.addCleanup(self._restore_env)
        self._seed()

    def _restore_env(self):
        for key, value in self._env_backup.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _seed(self):
        now = now_iso()
        users = [
            ("u_owner", "项目负责人", "user", 0),
            ("u_editor", "协作者", "user", 0),
            ("u_other", "其他用户", "user", 0),
        ]
        with self.store._conn:
            for uid, name, role, credits in users:
                self.store._conn.execute(
                    "INSERT INTO users (id, name, email, password_hash, role, status, credits, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (uid, name, uid + "@test.local", "x", role, "active", credits, now),
                )
        self.store.create_project(
            "p_test",
            "P-001",
            {"name": "拾光集市", "project_type": "course"},
            {},
            now,
            user_id="u_owner",
        )
        self._save_prompt("p_test", "requirements", _cached_prompt())
        self._save_prompt("p_test", "backend", PROMPT_LEGACY)

    def _save_prompt(self, project_id, agent_key, text, created_at=None):
        self.store.save_prompt(
            project_id,
            agent_key,
            text=text,
            detail="提示词摘要",
            detail_label="摘要",
            tokens=120,
            budget=2000,
            context_hash="ctx",
            fingerprint="fp",
            metadata_version=1,
            quality={"score": 80},
            source={},
            generation_meta={},
            created_at=created_at or now_iso(),
        )

    # -- 用户 / 环境 / DB 读取辅助 -----------------------------------------

    def _owner(self):
        return _user("u_owner")

    def _use_platform_env(self):
        os.environ["ZC_PLATFORM_LLM_API_KEY"] = PLATFORM_KEY
        os.environ["ZC_PLATFORM_LLM_BASE_URL"] = "https://api.deepseek.com/v1"
        os.environ["ZC_PLATFORM_LLM_MODEL"] = "deepseek-chat"

    def _add_provider_key(self, uid="u_owner", api_key=BYOK_KEY):
        result = billing.add_provider_key(
            self.store,
            uid,
            {"provider": "deepseek", "api_key": api_key, "label": "我的 DeepSeek"},
        )
        return result["provider_key"]

    def _set_credits(self, uid, credits):
        with self.store._conn:
            self.store._conn.execute("UPDATE users SET credits = ? WHERE id = ?", (int(credits), uid))

    def _balance(self, uid):
        return int(billing.wallet(self.store, uid)["balance"])

    def _exec_row(self, eid):
        with self.store._lock:
            row = self.store._conn.execute(
                "SELECT * FROM ai_executions WHERE id = ?", (eid,)
            ).fetchone()
        return dict(row) if row else None

    def _usage_txns(self, uid):
        with self.store._lock:
            rows = self.store._conn.execute(
                "SELECT * FROM credit_transactions WHERE user_id = ? AND kind = 'usage' "
                "ORDER BY created_at DESC, rowid DESC",
                (uid,),
            ).fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def _expected_savings(input_tokens, output_tokens, cached_tokens):
        return billing.usage_cache_savings(
            {
                "prompt_tokens": input_tokens,
                "completion_tokens": output_tokens,
                "cached_tokens": cached_tokens,
            }
        )

    def _list_item(self, eid, pid="p_test"):
        items = executor.list_executions(self.store, self._owner(), pid)["items"]
        for item in items:
            if item["id"] == eid:
                return item
        self.fail(f"列表未找到执行记录 {eid}")

    def _assert_cache_view(self, view, *, input_tokens, output_tokens, cached_tokens):
        """校验执行视图的缓存字段与 saved 口径。"""
        cached = min(cached_tokens, input_tokens) if input_tokens > 0 else cached_tokens
        self.assertEqual(view["input_tokens"], input_tokens)
        self.assertEqual(view["output_tokens"], output_tokens)
        self.assertEqual(view["cached_tokens"], cached)
        self.assertEqual(view["cache_hit"], cached > 0)
        expected_rate = round(cached / input_tokens, 4) if input_tokens > 0 and cached > 0 else 0.0
        self.assertEqual(view["cache_hit_rate"], expected_rate)
        self.assertEqual(
            view["cache_savings_credits"],
            self._expected_savings(input_tokens, output_tokens, cached),
        )


class DemoCacheExecutionTests(CacheExecCase):
    def test_demo_prefix_marker_is_recorded_and_viewed(self):
        exe = executor.create_execution(
            self.store,
            self._owner(),
            "p_test",
            {"agent_key": "requirements", "mode": "demo"},
            async_run=False,
        )
        self.assertEqual(exe["status"], "done", exe.get("error"))
        self.assertEqual(exe["source"], "demo")
        self.assertEqual(exe["credits"], 0)
        input_tokens = exe["input_tokens"]
        self.assertGreater(input_tokens, PREFIX_TOKENS, "演示输入 token 应大于共享前缀声明值")
        self._assert_cache_view(
            exe,
            input_tokens=input_tokens,
            output_tokens=exe["output_tokens"],
            cached_tokens=PREFIX_TOKENS,
        )
        self.assertEqual(exe["cached_tokens"], PREFIX_TOKENS, "命中量应等于真实共享前缀标记值")
        self.assertTrue(exe["cache_hit"])
        self.assertGreaterEqual(exe["cache_savings_credits"], 1)
        self.assertLess(exe["cache_hit_rate"], 1.0)

        # 落库
        row = self._exec_row(exe["id"])
        self.assertEqual(row["cached_tokens"], PREFIX_TOKENS)
        self.assertEqual(row["input_tokens"], input_tokens)
        self.assertEqual(row["output_tokens"], exe["output_tokens"])

        # 详情 / 列表同一视图口径
        detail = executor.get_execution(self.store, exe["id"], self._owner())
        self._assert_cache_view(
            detail,
            input_tokens=input_tokens,
            output_tokens=exe["output_tokens"],
            cached_tokens=PREFIX_TOKENS,
        )
        item = self._list_item(exe["id"])
        self.assertNotIn("output", item, "列表项不含 output 全文")
        self.assertEqual(item["cached_tokens"], PREFIX_TOKENS)
        self.assertTrue(item["cache_hit"])
        self.assertEqual(item["cache_hit_rate"], exe["cache_hit_rate"])
        self.assertEqual(item["cache_savings_credits"], exe["cache_savings_credits"])

    def test_deterministic_mode_uses_prefix_marker(self):
        exe = executor.create_execution(
            self.store,
            self._owner(),
            "p_test",
            {"agent_key": "requirements", "mode": "deterministic"},
            async_run=False,
        )
        self.assertEqual(exe["status"], "done", exe.get("error"))
        self.assertEqual(exe["source"], "demo")
        self.assertEqual(exe["cached_tokens"], PREFIX_TOKENS)
        self.assertTrue(exe["cache_hit"])
        self.assertEqual(self._exec_row(exe["id"])["cached_tokens"], PREFIX_TOKENS)

    def test_demo_legacy_prompt_without_marker_has_no_hit(self):
        exe = executor.create_execution(
            self.store,
            self._owner(),
            "p_test",
            {"agent_key": "backend", "mode": "demo"},
            async_run=False,
        )
        self.assertEqual(exe["status"], "done", exe.get("error"))
        self._assert_cache_view(
            exe,
            input_tokens=exe["input_tokens"],
            output_tokens=exe["output_tokens"],
            cached_tokens=0,
        )
        self.assertEqual(exe["cached_tokens"], 0)
        self.assertFalse(exe["cache_hit"])
        self.assertEqual(exe["cache_hit_rate"], 0.0)
        self.assertEqual(exe["cache_savings_credits"], 0)
        self.assertEqual(self._exec_row(exe["id"])["cached_tokens"], 0)

    def test_demo_prompt_override_without_marker_has_no_hit(self):
        # 项目当前 requirements 提示词带前缀标记，但本次执行覆盖为旧版正文 → 不应命中
        exe = executor.create_execution(
            self.store,
            self._owner(),
            "p_test",
            {"agent_key": "requirements", "mode": "demo", "prompt": PROMPT_LEGACY},
            async_run=False,
        )
        self.assertEqual(exe["status"], "done", exe.get("error"))
        self.assertEqual(exe["cached_tokens"], 0)
        self.assertFalse(exe["cache_hit"])
        self.assertEqual(exe["cache_hit_rate"], 0.0)
        self.assertEqual(exe["cache_savings_credits"], 0)
        self.assertEqual(self._exec_row(exe["id"])["cached_tokens"], 0)

    def test_demo_marker_not_at_start_is_not_a_hit(self):
        prompt = _cached_prompt(prefix_at_start=False)
        exe = executor.create_execution(
            self.store,
            self._owner(),
            "p_test",
            {"agent_key": "requirements", "mode": "demo", "prompt": prompt},
            async_run=False,
        )
        self.assertEqual(exe["status"], "done", exe.get("error"))
        self.assertEqual(exe["cached_tokens"], 0, "标记不在文首时不得算作共享前缀命中")
        self.assertFalse(exe["cache_hit"])
        self.assertEqual(exe["cache_hit_rate"], 0.0)
        self.assertEqual(exe["cache_savings_credits"], 0)

    def test_demo_prefix_tokens_clamped_to_prompt_tokens(self):
        prompt = _cached_prompt(prefix_tokens=999999)
        exe = executor.create_execution(
            self.store,
            self._owner(),
            "p_test",
            {"agent_key": "requirements", "mode": "demo", "prompt": prompt},
            async_run=False,
        )
        self.assertEqual(exe["status"], "done", exe.get("error"))
        input_tokens = exe["input_tokens"]
        self.assertGreater(input_tokens, 0)
        self.assertEqual(exe["cached_tokens"], input_tokens, "cached 不应超过 prompt_tokens")
        self.assertTrue(exe["cache_hit"])
        self.assertEqual(exe["cache_hit_rate"], 1.0)
        self.assertEqual(
            exe["cache_savings_credits"],
            self._expected_savings(input_tokens, exe["output_tokens"], input_tokens),
        )
        self.assertGreaterEqual(exe["cache_savings_credits"], 1)
        self.assertEqual(self._exec_row(exe["id"])["cached_tokens"], input_tokens)


class PlatformCacheExecutionTests(CacheExecCase):
    def test_platform_deepseek_cache_hit_discounts_billing(self):
        self._use_platform_env()
        self._set_credits("u_owner", 10)
        captured = []
        usage = {
            "prompt_tokens": 10000,
            "completion_tokens": 500,
            "total_tokens": 10500,
            "prompt_cache_hit_tokens": 9000,
            "prompt_cache_miss_tokens": 1000,
        }
        with mock.patch.object(
            llm, "_urlopen", side_effect=_fake_urlopen(captured, usage=usage)
        ):
            exe = executor.create_execution(
                self.store,
                self._owner(),
                "p_test",
                {"agent_key": "requirements", "mode": "platform"},
                async_run=False,
            )
        self.assertEqual(exe["status"], "done", exe.get("error"))
        self.assertEqual(exe["source"], "platform")
        self.assertEqual(exe["provider"], "deepseek")
        self.assertEqual(exe["model"], "deepseek-chat")
        # billable = 10000-9000+900 = 1900；+2*500 = 2900 → 3 积分；无缓存 = (10000+1000)/1000 = 11 → 省 8
        self.assertEqual(exe["credits"], 3)
        self.assertEqual(exe["cache_savings_credits"], 8)
        self._assert_cache_view(exe, input_tokens=10000, output_tokens=500, cached_tokens=9000)
        self.assertEqual(exe["cache_hit_rate"], 0.9)
        self.assertEqual(self._balance("u_owner"), 7)

        txns = self._usage_txns("u_owner")
        self.assertEqual(len(txns), 1)
        self.assertEqual(txns[0]["amount"], -3)
        self.assertEqual(txns[0]["ref_type"], "execution")
        self.assertEqual(txns[0]["ref_id"], exe["id"])

        row = self._exec_row(exe["id"])
        self.assertEqual(row["cached_tokens"], 9000)
        self.assertEqual(row["credits"], 3)
        self.assertEqual(row["input_tokens"], 10000)
        self.assertEqual(row["output_tokens"], 500)

        detail = executor.get_execution(self.store, exe["id"], self._owner())
        self._assert_cache_view(detail, input_tokens=10000, output_tokens=500, cached_tokens=9000)
        item = self._list_item(exe["id"])
        self.assertNotIn("output", item)
        self.assertEqual(item["cached_tokens"], 9000)
        self.assertTrue(item["cache_hit"])
        self.assertEqual(item["cache_hit_rate"], 0.9)
        self.assertEqual(item["cache_savings_credits"], 8)

        # 请求仍携带完整共享前缀（版式未变）且为非流式单次调用
        self.assertEqual(len(captured), 1)
        self.assertIs(captured[0]["body"]["stream"], False)
        self.assertIn("ZC-CACHE", captured[0]["body"]["messages"][1]["content"])
        self.assertIn(SHARED_BODY, captured[0]["body"]["messages"][1]["content"])

    def test_platform_openai_nested_cached_tokens(self):
        self._use_platform_env()
        self._set_credits("u_owner", 10)
        captured = []
        usage = {
            "prompt_tokens": 4000,
            "completion_tokens": 1000,
            "total_tokens": 5000,
            "prompt_tokens_details": {"cached_tokens": 3000},
        }
        with mock.patch.object(
            llm, "_urlopen", side_effect=_fake_urlopen(captured, usage=usage)
        ):
            exe = executor.create_execution(
                self.store,
                self._owner(),
                "p_test",
                {"agent_key": "requirements", "mode": "platform"},
                async_run=False,
            )
        self.assertEqual(exe["status"], "done", exe.get("error"))
        # billable = 4000-3000+300 = 1300；+2000 = 3300 → 4；无缓存 6 → 省 2
        self.assertEqual(exe["cached_tokens"], 3000)
        self.assertEqual(exe["credits"], 4)
        self.assertEqual(exe["cache_hit_rate"], 0.75)
        self.assertEqual(exe["cache_savings_credits"], 2)
        self.assertEqual(self._balance("u_owner"), 6)
        self.assertEqual(self._exec_row(exe["id"])["cached_tokens"], 3000)

    def test_platform_generic_top_level_cached_tokens(self):
        self._use_platform_env()
        self._set_credits("u_owner", 10)
        captured = []
        usage = {
            "prompt_tokens": 8000,
            "completion_tokens": 0,
            "total_tokens": 8000,
            "cached_tokens": 7000,
        }
        with mock.patch.object(
            llm, "_urlopen", side_effect=_fake_urlopen(captured, usage=usage)
        ):
            exe = executor.create_execution(
                self.store,
                self._owner(),
                "p_test",
                {"agent_key": "requirements", "mode": "platform"},
                async_run=False,
            )
        self.assertEqual(exe["status"], "done", exe.get("error"))
        # billable = 1000+700 = 1700 → 2；无缓存 8 → 省 6
        self.assertEqual(exe["cached_tokens"], 7000)
        self.assertEqual(exe["credits"], 2)
        self.assertEqual(exe["cache_hit_rate"], 0.875)
        self.assertEqual(exe["cache_savings_credits"], 6)
        self.assertEqual(self._balance("u_owner"), 8)

    def test_platform_without_cache_fields_does_not_fake_hit(self):
        # 提示词带共享前缀标记，但 provider usage 没有任何缓存字段 → 平台不得伪造命中和折扣
        self._use_platform_env()
        self._set_credits("u_owner", 10)
        captured = []
        usage = {"prompt_tokens": 1200, "completion_tokens": 800, "total_tokens": 2000}
        with mock.patch.object(
            llm, "_urlopen", side_effect=_fake_urlopen(captured, usage=usage)
        ):
            exe = executor.create_execution(
                self.store,
                self._owner(),
                "p_test",
                {"agent_key": "requirements", "mode": "platform"},
                async_run=False,
            )
        self.assertEqual(exe["status"], "done", exe.get("error"))
        self.assertEqual(exe["cached_tokens"], 0)
        self.assertFalse(exe["cache_hit"])
        self.assertEqual(exe["cache_hit_rate"], 0.0)
        self.assertEqual(exe["cache_savings_credits"], 0)
        self.assertEqual(exe["credits"], 3)  # 旧公式：ceil((1200+2*800)/1000) = 3
        self.assertEqual(self._balance("u_owner"), 7)
        self.assertEqual(self._exec_row(exe["id"])["cached_tokens"], 0)

    def test_platform_cache_hit_clamped_to_prompt(self):
        self._use_platform_env()
        self._set_credits("u_owner", 10)
        captured = []
        usage = {
            "prompt_tokens": 500,
            "completion_tokens": 200,
            "total_tokens": 700,
            "prompt_cache_hit_tokens": 900,
        }
        with mock.patch.object(
            llm, "_urlopen", side_effect=_fake_urlopen(captured, usage=usage)
        ):
            exe = executor.create_execution(
                self.store,
                self._owner(),
                "p_test",
                {"agent_key": "requirements", "mode": "platform"},
                async_run=False,
            )
        self.assertEqual(exe["status"], "done", exe.get("error"))
        self.assertEqual(exe["cached_tokens"], 500)
        self.assertEqual(exe["cache_hit_rate"], 1.0)
        # billable = 50；+2*200 = 450 → 1；无缓存 (500+400)=900 → 1
        self.assertEqual(exe["credits"], 1)
        self.assertEqual(exe["cache_savings_credits"], 0)
        self.assertEqual(self._balance("u_owner"), 9)
        self.assertEqual(self._exec_row(exe["id"])["cached_tokens"], 500)

    def test_byok_cache_hit_recorded_without_charge(self):
        self._set_credits("u_owner", 10)
        self._add_provider_key("u_owner")
        captured = []
        usage = {
            "prompt_tokens": 5000,
            "completion_tokens": 300,
            "total_tokens": 5300,
            "prompt_cache_hit_tokens": 4000,
            "prompt_cache_miss_tokens": 1000,
        }
        with mock.patch.object(
            llm, "_urlopen", side_effect=_fake_urlopen(captured, usage=usage)
        ):
            exe = executor.create_execution(
                self.store,
                self._owner(),
                "p_test",
                {"agent_key": "requirements", "mode": "byok"},
                async_run=False,
            )
        self.assertEqual(exe["status"], "done", exe.get("error"))
        self.assertEqual(exe["source"], "byok")
        self.assertEqual(exe["credits"], 0)
        self.assertEqual(exe["cached_tokens"], 4000)
        self.assertTrue(exe["cache_hit"])
        self.assertEqual(exe["cache_hit_rate"], 0.8)
        # 无缓存 (5000+600)/1000 = 5.6 → 6；有缓存 billable 1400 + 600 = 2000 → 2 → 省 4
        self.assertEqual(exe["cache_savings_credits"], 4)
        self.assertEqual(self._balance("u_owner"), 10, "BYOK 不应扣积分")
        self.assertEqual(self._usage_txns("u_owner"), [])
        self.assertEqual(self._exec_row(exe["id"])["cached_tokens"], 4000)

    def test_charge_usage_with_usage_kw_applies_discount(self):
        self._set_credits("u_owner", 10)
        usage = {"prompt_tokens": 10000, "completion_tokens": 0, "cached_tokens": 9000}
        result = billing.charge_usage(
            self.store,
            "u_owner",
            None,
            title="缓存折扣测试",
            ref_type="execution",
            ref_id="exe_charge_cache_1",
            usage=usage,
        )
        self.assertEqual(result["needed"], 2)
        self.assertEqual(result["charged"], 2)
        self.assertEqual(self._balance("u_owner"), 8)

    def test_failed_billing_keeps_cached_tokens(self):
        # 模型调用成功、扣费阶段失败：执行落 failed，但已拿到的 token/缓存量应保留
        self._use_platform_env()
        self._set_credits("u_owner", 10)
        captured = []
        usage = {
            "prompt_tokens": 10000,
            "completion_tokens": 500,
            "total_tokens": 10500,
            "prompt_cache_hit_tokens": 9000,
        }
        err = ApiError("INSUFFICIENT_CREDITS", "积分不足", 402, {"needed": 3, "balance": 10})
        with mock.patch.object(
            llm, "_urlopen", side_effect=_fake_urlopen(captured, usage=usage)
        ), mock.patch.object(billing, "charge_usage", side_effect=err):
            exe = executor.create_execution(
                self.store,
                self._owner(),
                "p_test",
                {"agent_key": "requirements", "mode": "platform"},
                async_run=False,
            )
        self.assertEqual(exe["status"], "failed")
        self.assertEqual(exe["error_code"], "INSUFFICIENT_CREDITS")
        self.assertEqual(exe["credits"], 0)
        self.assertEqual(exe["input_tokens"], 10000)
        self.assertEqual(exe["output_tokens"], 500)
        self.assertEqual(exe["cached_tokens"], 9000)
        self.assertTrue(exe["cache_hit"])
        self.assertEqual(exe["cache_hit_rate"], 0.9)
        self.assertEqual(exe["cache_savings_credits"], 8)
        row = self._exec_row(exe["id"])
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["cached_tokens"], 9000)
        self.assertEqual(row["credits"], 0)
        self.assertEqual(self._balance("u_owner"), 10, "扣费失败不应扣款")

    def test_failed_before_usage_has_zero_cached(self):
        self._use_platform_env()
        self._set_credits("u_owner", 10)
        timeout = ApiError(
            "LLM_TIMEOUT",
            "模型服务响应超时",
            504,
            {"provider": "deepseek", "model": "deepseek-chat"},
        )
        with mock.patch.object(llm, "_urlopen", side_effect=timeout):
            exe = executor.create_execution(
                self.store,
                self._owner(),
                "p_test",
                {"agent_key": "requirements", "mode": "platform"},
                async_run=False,
            )
        self.assertEqual(exe["status"], "failed")
        self.assertEqual(exe["error_code"], "LLM_TIMEOUT")
        self.assertEqual(exe["cached_tokens"], 0)
        self.assertFalse(exe["cache_hit"])
        self.assertEqual(exe["cache_hit_rate"], 0.0)
        self.assertEqual(exe["cache_savings_credits"], 0)
        self.assertEqual(self._exec_row(exe["id"])["cached_tokens"], 0)


# ===========================================================================
# 4) 旧库迁移
# ===========================================================================

# 改动前的 ai_executions 表结构（无 cached_tokens 列），用于验证旧库原地补列。
OLD_EXECUTIONS_DDL = """
CREATE TABLE ai_executions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    agent_key TEXT NOT NULL,
    agent_name TEXT NOT NULL DEFAULT '',
    prompt_version INTEGER,
    prompt_text TEXT NOT NULL DEFAULT '',
    instruction TEXT NOT NULL DEFAULT '',
    provider TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'demo',
    status TEXT NOT NULL DEFAULT 'queued',
    output TEXT NOT NULL DEFAULT '',
    error TEXT,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    credits INTEGER NOT NULL DEFAULT 0,
    provider_key_id TEXT NOT NULL DEFAULT '',
    api_key_id TEXT NOT NULL DEFAULT '',
    task_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    duration_ms INTEGER NOT NULL DEFAULT 0
);
"""


class MigrationTests(unittest.TestCase):
    def _make_old_db(self, path):
        conn = sqlite3.connect(str(path))
        try:
            conn.executescript(OLD_EXECUTIONS_DDL)
            conn.execute(
                "INSERT INTO ai_executions "
                "(id, project_id, user_id, agent_key, agent_name, prompt_version, prompt_text, "
                " provider, model, source, status, output, input_tokens, output_tokens, credits, "
                " created_at, started_at, finished_at, duration_ms) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    "exe_old",
                    "p_old",
                    "u_old",
                    "requirements",
                    "需求立项 Agent",
                    2,
                    "旧提示词正文",
                    "deepseek",
                    "deepseek-chat",
                    "platform",
                    "done",
                    "旧执行输出",
                    111,
                    222,
                    5,
                    "2026-01-01T00:00:00+08:00",
                    "2026-01-01T00:00:01+08:00",
                    "2026-01-01T00:00:02+08:00",
                    1000,
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def test_old_db_without_cached_tokens_is_migrated(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "old_workshop.db"
            self._make_old_db(db_path)

            store = Store(db_path)
            try:
                cols = {
                    row[1]
                    for row in store._conn.execute("PRAGMA table_info(ai_executions)").fetchall()
                }
                self.assertIn("cached_tokens", cols, "旧库打开后应原地补出 cached_tokens 列")
                self.assertTrue(store.ping())

                row = dict(
                    store._conn.execute(
                        "SELECT * FROM ai_executions WHERE id = 'exe_old'"
                    ).fetchone()
                )
                self.assertEqual(row["cached_tokens"], 0, "旧数据补列默认 0")
                self.assertEqual(row["input_tokens"], 111)
                self.assertEqual(row["output_tokens"], 222)
                self.assertEqual(row["credits"], 5)
                self.assertEqual(row["output"], "旧执行输出")
                self.assertEqual(row["status"], "done")
                self.assertEqual(row["prompt_text"], "旧提示词正文")

                # 旧数据可被执行视图正常读取，缓存字段默认 0 / False / 0.0
                view = executor._execution_view(store, row)
                self.assertEqual(view["input_tokens"], 111)
                self.assertEqual(view["output_tokens"], 222)
                self.assertEqual(view["cached_tokens"], 0)
                self.assertFalse(view["cache_hit"])
                self.assertEqual(view["cache_hit_rate"], 0.0)
                self.assertEqual(view["cache_savings_credits"], 0)
                self.assertEqual(view["credits"], 5)
            finally:
                store.close()

            # 再次打开：迁移幂等，数据仍在
            store2 = Store(db_path)
            try:
                count = store2._conn.execute(
                    "SELECT COUNT(*) AS c FROM ai_executions"
                ).fetchone()["c"]
                self.assertEqual(int(count), 1)
                row2 = store2._conn.execute(
                    "SELECT cached_tokens FROM ai_executions WHERE id = 'exe_old'"
                ).fetchone()
                self.assertEqual(row2["cached_tokens"], 0)
                # reset_schema 后新表仍带 cached_tokens 列
                store2.reset_schema()
                cols2 = {
                    row[1]
                    for row in store2._conn.execute("PRAGMA table_info(ai_executions)").fetchall()
                }
                self.assertIn("cached_tokens", cols2)
                self.assertEqual(
                    int(
                        store2._conn.execute(
                            "SELECT COUNT(*) AS c FROM ai_executions"
                        ).fetchone()["c"]
                    ),
                    0,
                )
            finally:
                store2.close()


# ===========================================================================
# 5) Bridge 任务回填
# ===========================================================================


class BridgeCacheTests(CacheExecCase):
    def _create_and_claim(self):
        owner = self._owner()
        task = executor.create_task(
            self.store, owner, {"project_id": "p_test", "agent_key": "requirements"}
        )
        claimed = executor.claim_task(self.store, owner, task["id"])
        return owner, task, claimed

    def test_bridge_submit_with_cached_tokens_persists_and_views(self):
        owner, task, claimed = self._create_and_claim()
        self.assertNotIn("prompt_text", task, "创建任务响应不应含 prompt 全文")
        self.assertIn("ZC-CACHE", claimed["prompt_text"])
        result = executor.submit_task_result(
            self.store,
            owner,
            task["id"],
            {
                "status": "done",
                "output": RESULT_TEXT,
                "input_tokens": 5000,
                "output_tokens": 400,
                "cached_tokens": 4000,
                "model": "claude-x",
                "provider": "anthropic",
            },
        )
        exe = result["execution"]
        self.assertEqual(exe["source"], "bridge")
        self.assertEqual(exe["credits"], 0)
        self._assert_cache_view(exe, input_tokens=5000, output_tokens=400, cached_tokens=4000)
        self.assertEqual(exe["cached_tokens"], 4000)
        self.assertTrue(exe["cache_hit"])
        self.assertEqual(exe["cache_hit_rate"], 0.8)
        # 无缓存 (5000+800)=5.8 → 6；有缓存 billable 1400 + 800 = 2200 → 3；省 3
        self.assertEqual(exe["cache_savings_credits"], 3)

        row = self._exec_row(exe["id"])
        self.assertEqual(row["cached_tokens"], 4000)
        self.assertEqual(row["input_tokens"], 5000)
        self.assertEqual(row["output_tokens"], 400)
        self.assertEqual(row["source"], "bridge")
        self.assertEqual(row["task_id"], task["id"])

        # 任务详情内嵌 execution 使用同一视图
        detail = executor.get_task(self.store, owner, task["id"])
        self.assertEqual(detail["status"], "done")
        self.assertEqual(detail["execution_id"], exe["id"])
        self.assertEqual(detail["execution"]["id"], exe["id"])
        self._assert_cache_view(
            detail["execution"], input_tokens=5000, output_tokens=400, cached_tokens=4000
        )
        self.assertEqual(detail["execution"]["cached_tokens"], 4000)
        self.assertTrue(detail["execution"]["cache_hit"])
        self.assertEqual(detail["execution"]["cache_hit_rate"], 0.8)
        self.assertEqual(detail["execution"]["cache_savings_credits"], 3)
        self.assertEqual(detail["execution"]["output"], RESULT_TEXT)

        # 列表项与详情一致
        item = self._list_item(exe["id"])
        self.assertNotIn("output", item)
        self.assertEqual(item["cached_tokens"], 4000)
        self.assertTrue(item["cache_hit"])
        self.assertEqual(item["cache_savings_credits"], 3)

    def test_bridge_submit_without_cached_tokens_defaults_zero(self):
        owner, task, _ = self._create_and_claim()
        result = executor.submit_task_result(
            self.store,
            owner,
            task["id"],
            {"status": "done", "output": "ok", "input_tokens": 1000, "output_tokens": 200},
        )
        exe = result["execution"]
        self._assert_cache_view(exe, input_tokens=1000, output_tokens=200, cached_tokens=0)
        self.assertEqual(exe["cached_tokens"], 0)
        self.assertFalse(exe["cache_hit"])
        self.assertEqual(exe["cache_hit_rate"], 0.0)
        self.assertEqual(exe["cache_savings_credits"], 0)
        self.assertEqual(self._exec_row(exe["id"])["cached_tokens"], 0)
        detail = executor.get_task(self.store, owner, task["id"])
        self.assertEqual(detail["execution"]["cached_tokens"], 0)
        self.assertFalse(detail["execution"]["cache_hit"])
        self.assertEqual(detail["execution"]["cache_savings_credits"], 0)

    def test_bridge_submit_prompt_completion_aliases(self):
        owner, task, _ = self._create_and_claim()
        result = executor.submit_task_result(
            self.store,
            owner,
            task["id"],
            {
                "status": "done",
                "output": "ok",
                "prompt_tokens": 2000,
                "completion_tokens": 300,
                "cached_tokens": 1500,
            },
        )
        exe = result["execution"]
        self.assertEqual(exe["input_tokens"], 2000)
        self.assertEqual(exe["output_tokens"], 300)
        self.assertEqual(exe["cached_tokens"], 1500)
        self.assertEqual(exe["cache_hit_rate"], 0.75)
        # 无缓存 (2000+600)=2.6 → 3；有缓存 billable 650 + 600 = 1250 → 2；省 1
        self.assertEqual(exe["cache_savings_credits"], 1)
        row = self._exec_row(exe["id"])
        self.assertEqual(row["input_tokens"], 2000)
        self.assertEqual(row["output_tokens"], 300)
        self.assertEqual(row["cached_tokens"], 1500)

    def test_bridge_submit_usage_dict_provider_fields(self):
        owner, task, _ = self._create_and_claim()
        result = executor.submit_task_result(
            self.store,
            owner,
            task["id"],
            {
                "status": "done",
                "output": "ok",
                "usage": {
                    "prompt_tokens": 1000,
                    "completion_tokens": 100,
                    "prompt_cache_hit_tokens": 700,
                },
            },
        )
        exe = result["execution"]
        self.assertEqual(exe["input_tokens"], 1000)
        self.assertEqual(exe["output_tokens"], 100)
        self.assertEqual(exe["cached_tokens"], 700)
        self.assertEqual(exe["cache_hit_rate"], 0.7)
        # 无缓存 (1000+200)/1000 = 1.2 → 2；有缓存 billable 370 + 200 = 570 → 1；省 1
        self.assertEqual(exe["cache_savings_credits"], 1)
        row = self._exec_row(exe["id"])
        self.assertEqual(row["input_tokens"], 1000)
        self.assertEqual(row["output_tokens"], 100)
        self.assertEqual(row["cached_tokens"], 700)

    def test_bridge_cached_clamped_to_input(self):
        owner, task, _ = self._create_and_claim()
        result = executor.submit_task_result(
            self.store,
            owner,
            task["id"],
            {
                "status": "failed",
                "error": "上游超时",
                "output": "",
                "input_tokens": 500,
                "output_tokens": 0,
                "cached_tokens": 900,
            },
        )
        exe = result["execution"]
        self.assertEqual(exe["status"], "failed")
        self.assertEqual(exe["cached_tokens"], 500, "cached_tokens 应 clamp 到输入 token")
        self.assertEqual(exe["cache_hit_rate"], 1.0)
        self.assertEqual(self._exec_row(exe["id"])["cached_tokens"], 500)


# ===========================================================================
# 6) MCP 提交参数透传（zc_submit_result）
# ===========================================================================


class McpSubmitBodyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "tools" / "mcp_server.py"
        spec = importlib.util.spec_from_file_location("zc_mcp_server_cache_test", path)
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        cls.mcp = module

    def _run(self, args):
        captured: dict = {}

        def fake_api(method, path, *, body=None, **kwargs):
            captured["method"] = method
            captured["path"] = path
            captured["body"] = body
            return {
                "task": {"id": "t_0123456789", "execution_id": "exe_1"},
                "execution": {"id": "exe_1"},
            }

        with mock.patch.object(self.mcp, "_api_request", side_effect=fake_api):
            out = self.mcp._tool_submit_result(args)
        return captured, out

    def test_mcp_submit_passes_cached_tokens_and_token_aliases(self):
        captured, out = self._run(
            {
                "task_id": "t_0123456789",
                "result_text": "done",
                "prompt_tokens": 2000,
                "completion_tokens": 300,
                "cached_tokens": 1500,
                "model": "m",
                "provider": "p",
            }
        )
        body = captured["body"]
        self.assertEqual(captured["method"], "POST")
        self.assertTrue(captured["path"].endswith("/api/ai/tasks/t_0123456789/result"))
        self.assertEqual(body["status"], "done")
        self.assertEqual(body["output"], "done")
        self.assertEqual(body["input_tokens"], 2000)
        self.assertEqual(body["output_tokens"], 300)
        self.assertEqual(body["cached_tokens"], 1500)
        self.assertEqual(out["task"]["id"], "t_0123456789")

    def test_mcp_submit_without_cache_keeps_legacy_body(self):
        captured, _ = self._run(
            {
                "task_id": "t_0123456789",
                "result_text": "done",
                "input_tokens": 10,
                "output_tokens": 20,
            }
        )
        body = captured["body"]
        self.assertEqual(body["input_tokens"], 10)
        self.assertEqual(body["output_tokens"], 20)
        self.assertNotIn("cached_tokens", body, "未传 cached_tokens 时保持旧 body 形状")
        self.assertNotIn("prompt_tokens", body)
        self.assertNotIn("completion_tokens", body)


if __name__ == "__main__":
    unittest.main()
