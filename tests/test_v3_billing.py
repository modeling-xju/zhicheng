"""V3 钱包支付 / 积分计费 / 平台 API Key / Provider Key / AI 设置 / 模型网关 单测。

运行：``python -m unittest tests.test_v3_billing -v``

设计约束：
- 只依赖 ``app.store`` / ``app.billing`` / ``app.llm`` / ``app.errors`` / ``app.secure`` /
  ``app.qr`` 与标准库；不依赖 ``app.auth`` / ``app.server`` / ``app.seed``（并行开发）。
- 用户 fixture 直接 SQL 插入 ``users``（仅用必填列与需要覆盖的可选列）。
- 所有网络调用均 monkeypatch ``llm._urlopen`` 或 ``urllib.request.urlopen``，不发真实请求。
"""

from __future__ import annotations

import hashlib
import http.client
import io
import json
import os
import socket
import tempfile
import unittest
import urllib.error
import urllib.request
from datetime import datetime
from unittest import mock

from app import billing, llm, qr, secure
from app.errors import ApiError
from app.store import Store, now_iso

BASE_URL = "http://127.0.0.1:8787"
TEST_SECRET = "sk-test-key-1234567890"
TEST_SECRET2 = "sk-second-key-abcdefghij"
TEST_SECRET3 = "sk-third-key-zyxwvutsrq"

# 会影响计费/平台 AI/沙箱行为的环境变量（setUp 统一清空，tearDown 还原）
_ENV_KEYS = (
    "ZC_PLATFORM_LLM_API_KEY",
    "ZC_PLATFORM_LLM_BASE_URL",
    "ZC_PLATFORM_LLM_MODEL",
    "ZC_PLATFORM_LLM_PROVIDER",
    "ZC_LLM_API_KEY",
    "ZC_LLM_BASE_URL",
    "ZC_LLM_MODEL",
    "ZC_PAY_SANDBOX",
    "ZC_BASE_URL",
    "ZC_PUBLIC_BASE_URL",
)

# API-V3 §4.1 现行套餐（id, 价格分, 基础积分, 赠送, 到账总数）
EXPECTED_PACKAGES = [
    ("p_start", 1000, 1000, 0, 1000),
    ("p_pro", 3000, 3000, 200, 3200),
    ("p_studio", 5000, 5000, 500, 5500),
    ("p_team", 10000, 10000, 1500, 11500),
]


# ---------------------------------------------------------------------------
# 测试替身
# ---------------------------------------------------------------------------


class _FakeResponse:
    def __init__(self, payload):
        self.status = 200
        if isinstance(payload, (bytes, bytearray)):
            self._data = bytes(payload)
        elif isinstance(payload, str):
            self._data = payload.encode("utf-8")
        else:
            self._data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.closed = False

    def read(self, *args, **kwargs):
        return self._data

    def close(self):
        self.closed = True


def fake_urlopen(payload=None, *, error=None, raw=None):
    """构造 urlopen 替身：记录请求（url/method/headers/body/timeout），返回响应或抛错。"""
    calls = []

    def fake(request, timeout=None):
        data = getattr(request, "data", None)
        body = None
        if data:
            try:
                body = json.loads(
                    data.decode("utf-8") if isinstance(data, (bytes, bytearray)) else str(data)
                )
            except Exception:
                body = None
        calls.append(
            {
                "url": getattr(request, "full_url", ""),
                "method": request.get_method() if hasattr(request, "get_method") else "",
                "headers": {
                    k.lower(): v for k, v in request.header_items()
                }
                if hasattr(request, "header_items")
                else {},
                "body": body,
                "timeout": timeout,
                "request": request,
            }
        )
        if error is not None:
            raise error
        if raw is not None:
            return _FakeResponse(raw)
        return _FakeResponse(payload if payload is not None else {})

    return fake, calls


def http_error(code):
    """构造带响应体的 HTTPError（响应体含虚假密钥，用于验证不泄露）。"""
    return urllib.error.HTTPError(
        "https://api.deepseek.com/v1/chat/completions",
        code,
        f"HTTP {code}",
        {},
        io.BytesIO(b'{"error":{"message":"upstream detail sk-leak-should-not-appear"}}'),
    )


def chat_ok(content="润色后的输出", usage=None, **extra):
    payload = {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": content}}],
    }
    if usage is not None:
        payload["usage"] = usage
    payload.update(extra)
    return payload


# ---------------------------------------------------------------------------
# 基础 fixture
# ---------------------------------------------------------------------------


class _Base(unittest.TestCase):
    def setUp(self):
        self._env_backup = {k: os.environ.get(k) for k in _ENV_KEYS}
        for key in _ENV_KEYS:
            os.environ.pop(key, None)
        self.addCleanup(self._restore_env)

        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.store = Store(os.path.join(self._tmp.name, "billing-test.db"))
        self.addCleanup(self.store.close)

        self.insert_user("u1", name="用户一", email="u1@test.local")
        self.insert_user("u2", name="用户二", email="u2@test.local")
        self.insert_user("u_admin", name="管理员", email="admin@test.local", role="admin", credits=100)
        self.insert_user("u_disabled", name="已禁用", email="disabled@test.local", status="disabled")

    # ---- 环境 ----

    def _restore_env(self):
        for key, value in self._env_backup.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def set_env(self, **values):
        for key, value in values.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = str(value)

    # ---- DB 辅助 ----

    def insert_user(
        self,
        uid,
        *,
        name=None,
        email=None,
        role="user",
        status="active",
        credits=0,
        settings=None,
    ):
        with self.store._conn:
            self.store._conn.execute(
                "INSERT INTO users (id, name, email, password_hash, role, status, credits, settings, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    uid,
                    name or uid,
                    email or f"{uid}@test.local",
                    "hash-" + uid,
                    role,
                    status,
                    credits,
                    json.dumps(settings or {}, ensure_ascii=False),
                    now_iso(),
                ),
            )
        return uid

    def user_row(self, uid):
        row = self.store._conn.execute(
            "SELECT * FROM users WHERE id = ?", (uid,)
        ).fetchone()
        return dict(row) if row is not None else None

    def user_credits(self, uid):
        row = self.user_row(uid)
        return int(row["credits"]) if row is not None else None

    def set_credits(self, uid, credits):
        with self.store._conn:
            self.store._conn.execute(
                "UPDATE users SET credits = ? WHERE id = ?", (credits, uid)
            )

    def set_settings(self, uid, settings):
        with self.store._conn:
            self.store._conn.execute(
                "UPDATE users SET settings = ? WHERE id = ?",
                (json.dumps(settings, ensure_ascii=False), uid),
            )

    def count_rows(self, table, where="", params=()):
        sql = f"SELECT COUNT(*) AS c FROM {table}"
        if where:
            sql += f" WHERE {where}"
        row = self.store._conn.execute(sql, params).fetchone()
        return int(row["c"]) if row is not None else 0

    def order_row(self, oid):
        row = self.store._conn.execute(
            "SELECT * FROM orders WHERE id = ?", (oid,)
        ).fetchone()
        return dict(row) if row is not None else None

    def api_key_row(self, kid):
        row = self.store._conn.execute(
            "SELECT * FROM api_keys WHERE id = ?", (kid,)
        ).fetchone()
        return dict(row) if row is not None else None

    def provider_key_row(self, kid):
        row = self.store._conn.execute(
            "SELECT * FROM provider_keys WHERE id = ?", (kid,)
        ).fetchone()
        return dict(row) if row is not None else None

    # ---- 业务辅助 ----

    def make_order(self, uid="u1", package_id="p_start", method="wechat", base_url=BASE_URL):
        return billing.create_order(self.store, uid, package_id, method, base_url)

    def pay(self, oid, **kwargs):
        return billing.confirm_order_paid(self.store, oid, **kwargs)

    def add_key(
        self,
        uid="u1",
        provider="deepseek",
        api_key=TEST_SECRET,
        *,
        label=None,
        base_url=None,
        model=None,
        is_default=None,
    ):
        body = {"provider": provider, "api_key": api_key}
        if label is not None:
            body["label"] = label
        if base_url is not None:
            body["base_url"] = base_url
        if model is not None:
            body["model"] = model
        if is_default is not None:
            body["is_default"] = is_default
        return billing.add_provider_key(self.store, uid, body)["provider_key"]

    def byok_cred(self, **overrides):
        cred = {
            "provider": "deepseek",
            "base_url": "https://api.deepseek.com/v1",
            "model": "deepseek-chat",
            "api_key": TEST_SECRET,
            "source": "byok",
            "billing": False,
            "provider_key_id": "pk_test",
        }
        cred.update(overrides)
        return cred

    def _expect_error(self, code, fn, *args, status=None, **kwargs):
        with self.assertRaises(ApiError) as ctx:
            fn(*args, **kwargs)
        exc = ctx.exception
        self.assertEqual(exc.code, code, f"期望错误码 {code}，实际 {exc.code}：{exc.message}")
        if status is not None:
            self.assertEqual(exc.status, status, f"错误 {code} 的 HTTP 状态不符")
        self.assertTrue(exc.message, "ApiError.message 不能为空")
        return exc


# ===========================================================================
# 1. 套餐 / 钱包 / 订单
# ===========================================================================


class OrderTests(_Base):
    def test_packages_match_doc(self):
        pkgs = billing.packages()
        self.assertEqual([p["id"] for p in pkgs], [item[0] for item in EXPECTED_PACKAGES])
        for pkg, (pid, price, credits, bonus, total) in zip(pkgs, EXPECTED_PACKAGES):
            with self.subTest(package=pid):
                self.assertEqual(pkg["price_cents"], price)
                self.assertEqual(pkg["credits"], credits)
                self.assertEqual(pkg["bonus"], bonus)
                self.assertEqual(pkg["total_credits"], total)
                self.assertEqual(pkg["credits"] + pkg["bonus"], total)
                self.assertTrue(pkg["name"])

    def test_package_30_yuan_is_3200_credits(self):
        # 与 seed 的「微信 ¥30 → 3200 积分」对齐（p_pro = 3000 + 200）
        pro = next(p for p in billing.packages() if p["id"] == "p_pro")
        self.assertEqual(pro["price_cents"], 3000)
        self.assertEqual(pro["total_credits"], 3200)

    def test_methods_are_wechat_qq_alipay_bank(self):
        methods = billing.methods()
        self.assertEqual(
            [m["key"] for m in methods], ["wechat", "qq", "alipay", "bank"]
        )
        self.assertEqual(
            [m["kind"] for m in methods], ["qr", "qr", "qr", "bank"]
        )
        for m in methods:
            self.assertTrue(m["name"])
            self.assertTrue(m["hint"])
            self.assertTrue(m["sandbox"])
        self.assertNotIn("card", [m["key"] for m in methods])

    def test_config_shape_and_no_secrets(self):
        self.set_env(ZC_PLATFORM_LLM_API_KEY="sk-platform-secret-123456")
        cfg = billing.config()
        self.assertIs(cfg["sandbox"], True)
        self.assertEqual(cfg["currency"], "CNY")
        self.assertEqual(cfg["yuan_to_credits"], 100)
        self.assertEqual(cfg["order_ttl_minutes"], 30)
        self.assertEqual([p["id"] for p in cfg["packages"]], ["p_start", "p_pro", "p_studio", "p_team"])
        self.assertEqual([m["key"] for m in cfg["methods"]], ["wechat", "qq", "alipay", "bank"])
        self.assertIn("account_no", cfg["bank"])
        self.assertEqual(cfg["limits"], {"api_keys": 10, "provider_keys": 8})
        self.assertIs(cfg["platform_available"], True)
        self.assertNotIn("sk-platform-secret-123456", json.dumps(cfg, ensure_ascii=False))

    def test_create_order_returns_pay_url_qr_and_sandbox(self):
        order = self.make_order("u1", "p_pro", "wechat")
        self.assertTrue(order["id"].startswith("ord_"))
        self.assertEqual(order["package_id"], "p_pro")
        self.assertEqual(order["method"], "wechat")
        self.assertEqual(order["status"], "pending")
        self.assertEqual(order["amount_cents"], 3000)
        self.assertEqual(order["credits"], 3200)
        self.assertEqual(order["base_credits"], 3000)
        self.assertEqual(order["bonus"], 200)
        self.assertIs(order["sandbox"], True)
        self.assertIn("进阶包", order["title"])
        self.assertIn("3200 积分", order["title"])
        self.assertEqual(
            order["pay_url"],
            f"{BASE_URL}/api/payments/sandbox?order_id={order['id']}",
        )
        self.assertEqual(order["qr_payload"], order["pay_url"])
        self.assertTrue(order["qr_svg"].startswith("data:image/svg+xml;base64,"))
        self.assertEqual(order["qr_svg"], qr.svg_data_uri(order["pay_url"]))
        self.assertTrue(order["pay_hint"])
        self.assertIn("沙箱", order["pay_hint"])
        self.assertNotIn("paid_at", order)
        self.assertNotIn("provider_txn", order)

    def test_create_order_all_packages_amounts_and_credits(self):
        for pid, price, credits, bonus, total in EXPECTED_PACKAGES:
            with self.subTest(package=pid):
                order = self.make_order("u1", pid, "alipay")
                self.assertEqual(order["amount_cents"], price)
                self.assertEqual(order["credits"], total)
                self.assertEqual(order["base_credits"], credits)
                self.assertEqual(order["bonus"], bonus)
                self.assertEqual(order["base_credits"] + order["bonus"], order["credits"])

    def test_order_ttl_is_30_minutes(self):
        order = self.make_order()
        created = datetime.fromisoformat(order["created_at"])
        expires = datetime.fromisoformat(order["expires_at"])
        self.assertEqual(int((expires - created).total_seconds()), 30 * 60)

    def test_create_order_bank_method_includes_demo_bank_info(self):
        order = self.make_order("u1", "p_team", "bank")
        self.assertEqual(order["method"], "bank")
        self.assertEqual(order["amount_cents"], 10000)
        self.assertEqual(order["credits"], 11500)
        self.assertEqual(order["bonus"], 1500)
        self.assertTrue(order["qr_svg"].startswith("data:image/svg+xml;base64,"))
        self.assertIn("bank", order)
        self.assertEqual(order["bank"]["account_no"], billing.BANK_DEMO["account_no"])
        self.assertIn("演示", order["pay_hint"])

    def test_create_order_invalid_package_or_method(self):
        for bad_pkg in ("p1", "p2", "p3", "p4", "", "nope", None):
            with self.subTest(package=bad_pkg):
                self._expect_error(
                    "VALIDATION_FAILED",
                    billing.create_order,
                    self.store,
                    "u1",
                    bad_pkg,
                    "wechat",
                    BASE_URL,
                    status=422,
                )
        for bad_method in ("card", "paypal", "", None, "WECHAT2"):
            with self.subTest(method=bad_method):
                self._expect_error(
                    "VALIDATION_FAILED",
                    billing.create_order,
                    self.store,
                    "u1",
                    "p_start",
                    bad_method,
                    BASE_URL,
                    status=422,
                )
        self.assertEqual(self.count_rows("orders"), 0)

    def test_create_order_user_checks(self):
        self._expect_error(
            "NOT_FOUND",
            billing.create_order,
            self.store,
            "u_missing",
            "p_start",
            "wechat",
            BASE_URL,
            status=404,
        )
        exc = self._expect_error(
            "ACCOUNT_DISABLED",
            billing.create_order,
            self.store,
            "u_disabled",
            "p_start",
            "wechat",
            BASE_URL,
            status=403,
        )
        self.assertIn("禁用", exc.message)
        self.assertEqual(self.count_rows("orders"), 0)

    def test_base_url_handling(self):
        order = self.make_order(base_url="http://127.0.0.1:9000/")
        self.assertTrue(
            order["pay_url"].startswith("http://127.0.0.1:9000/api/payments/sandbox?order_id=")
        )
        self.assertNotIn("//api/payments", order["pay_url"])
        # 未传 base_url 时读取 ZC_BASE_URL（或默认 127.0.0.1:8787）
        self.set_env(ZC_BASE_URL="https://demo.example.com/")
        order2 = self.make_order(base_url=None)
        self.assertTrue(
            order2["pay_url"].startswith("https://demo.example.com/api/payments/sandbox?order_id=")
        )
        self.set_env(ZC_BASE_URL=None)
        order3 = self.make_order(base_url="")
        self.assertTrue(
            order3["pay_url"].startswith("http://127.0.0.1:8787/api/payments/sandbox?order_id=")
        )

    def test_get_order_owner_returns_qr_and_pay_url(self):
        order = self.make_order("u1", "p_studio", "qq")
        got = billing.get_order(self.store, order["id"], "u1")
        self.assertEqual(got["id"], order["id"])
        self.assertEqual(got["qr_svg"], order["qr_svg"])
        self.assertEqual(got["pay_url"], order["pay_url"])
        self.assertEqual(got["status"], "pending")

    def test_get_order_permissions_and_not_found(self):
        order = self.make_order("u1")
        self._expect_error("FORBIDDEN", billing.get_order, self.store, order["id"], "u2", status=403)
        self._expect_error("FORBIDDEN", billing.get_order, self.store, order["id"], "u_admin", status=403)
        # admin=True 允许跨用户读取
        as_admin = billing.get_order(self.store, order["id"], "u_admin", admin=True)
        self.assertEqual(as_admin["id"], order["id"])
        self.assertEqual(as_admin["qr_svg"], order["qr_svg"])
        self._expect_error("NOT_FOUND", billing.get_order, self.store, "ord_missing", "u1", status=404)
        self._expect_error("NOT_FOUND", billing.get_order, self.store, "ord_missing", admin=True, status=404)
        self._expect_error("UNAUTHENTICATED", billing.get_order, self.store, order["id"], status=401)
        # 未知用户按非本人处理
        self._expect_error("FORBIDDEN", billing.get_order, self.store, order["id"], "u_ghost", status=403)

    def test_list_orders_user_and_admin_and_status_filter(self):
        o1 = self.make_order("u1", "p_start")
        o2 = self.make_order("u1", "p_pro")
        o3 = self.make_order("u2", "p_studio")
        self.pay(o1["id"])

        mine = billing.list_orders(self.store, "u1")
        self.assertEqual([o["id"] for o in mine], [o2["id"], o1["id"]])  # 新→旧
        for item in mine:
            self.assertNotIn("qr_svg", item)
            self.assertIn("pay_url", item)

        paid = billing.list_orders(self.store, "u1", status="paid")
        self.assertEqual([o["id"] for o in paid], [o1["id"]])
        pending = billing.list_orders(self.store, "u1", status="pending")
        self.assertEqual([o["id"] for o in pending], [o2["id"]])
        cancelled = billing.list_orders(self.store, "u1", status="cancelled")
        self.assertEqual(cancelled, [])
        self.assertEqual(billing.list_orders(self.store, "u1", status="all"), mine)

        all_orders = billing.list_orders(self.store, admin=True)
        self.assertEqual(
            {o["id"] for o in all_orders}, {o1["id"], o2["id"], o3["id"]}
        )
        u2_orders = billing.list_orders(self.store, "u2")
        self.assertEqual([o["id"] for o in u2_orders], [o3["id"]])
        admin_for_u2 = billing.list_orders(self.store, uid="u2", admin=True)
        self.assertEqual([o["id"] for o in admin_for_u2], [o3["id"]])
        admin_paid = billing.list_orders(self.store, status="paid", admin=True)
        self.assertEqual([o["id"] for o in admin_paid], [o1["id"]])

        self._expect_error(
            "UNAUTHENTICATED", billing.list_orders, self.store, status=401
        )
        self._expect_error(
            "VALIDATION_FAILED", billing.list_orders, self.store, "u1", "bogus", status=422
        )

    def test_expiry_is_lazy_on_read(self):
        order = self.make_order("u1", "p_start")
        self.assertEqual(self.order_row(order["id"])["status"], "pending")
        with self.store._conn:
            self.store._conn.execute(
                "UPDATE orders SET expires_at = ? WHERE id = ?",
                ("2020-01-01T00:00:00+08:00", order["id"]),
            )
        # 尚未读取前数据库仍是 pending（惰性）
        self.assertEqual(self.order_row(order["id"])["status"], "pending")
        got = billing.get_order(self.store, order["id"], "u1")
        self.assertEqual(got["status"], "expired")
        self.assertEqual(self.order_row(order["id"])["status"], "expired")
        self.assertNotIn("qr_svg", got)  # 过期订单不再返回 QR
        listed = billing.list_orders(self.store, "u1")
        self.assertEqual(listed[0]["status"], "expired")
        self.assertEqual(billing.list_orders(self.store, "u1", status="expired")[0]["id"], order["id"])

    def test_expiry_lazy_on_list_and_wallet(self):
        o1 = self.make_order("u1", "p_start")
        o2 = self.make_order("u1", "p_pro")
        with self.store._conn:
            self.store._conn.execute(
                "UPDATE orders SET expires_at = ? WHERE id = ?",
                ("2020-01-01T00:00:00+08:00", o1["id"]),
            )
        listed = billing.list_orders(self.store, "u1")
        by_id = {o["id"]: o for o in listed}
        self.assertEqual(by_id[o1["id"]]["status"], "expired")
        self.assertEqual(by_id[o2["id"]]["status"], "pending")
        self.assertEqual(
            self.store._conn.execute(
                "SELECT status FROM orders WHERE id = ?", (o1["id"],)
            ).fetchone()["status"],
            "expired",
        )

    def test_expiry_lazy_on_wallet_and_confirm(self):
        o1 = self.make_order("u1", "p_start")
        with self.store._conn:
            self.store._conn.execute(
                "UPDATE orders SET expires_at = ? WHERE id = ?",
                ("2020-01-01T00:00:00+08:00", o1["id"]),
            )
        wallet = billing.wallet(self.store, "u1")
        self.assertEqual(wallet["totals"]["orders_pending"], 0)
        self.assertEqual(self.order_row(o1["id"])["status"], "expired")
        exc = self._expect_error(
            "ORDER_NOT_PAYABLE", billing.confirm_order_paid, self.store, o1["id"], status=409
        )
        self.assertEqual((exc.details or {}).get("status"), "expired")
        self.assertEqual(self.user_credits("u1"), 0)
        self.assertEqual(self.count_rows("credit_transactions"), 0)

    def test_confirm_expired_pending_order_is_rejected(self):
        # 未先读取：confirm 时先惰性过期，再拒绝支付
        order = self.make_order("u1", "p_pro")
        with self.store._conn:
            self.store._conn.execute(
                "UPDATE orders SET expires_at = ? WHERE id = ?",
                ("2020-01-01T00:00:00+08:00", order["id"]),
            )
        exc = self._expect_error(
            "ORDER_NOT_PAYABLE", billing.confirm_order_paid, self.store, order["id"], status=409
        )
        self.assertEqual((exc.details or {}).get("status"), "expired")
        self.assertEqual(self.order_row(order["id"])["status"], "expired")
        self.assertEqual(self.user_credits("u1"), 0)


# ===========================================================================
# 2. 支付 / 入账 / 取消 / 沙箱 / 钱包汇总
# ===========================================================================


class PaymentTests(_Base):
    def test_confirm_paid_credits_bonus_and_writes_recharge_tx(self):
        order = self.make_order("u1", "p_pro", "wechat")
        result = self.pay(order["id"])
        self.assertIs(result["ok"], True)
        self.assertEqual(result["order"]["status"], "paid")
        self.assertIsNotNone(result["order"]["paid_at"])
        self.assertTrue(result["order"]["provider_txn"].startswith("sbx_"))
        self.assertEqual(result["balance"], 3200)
        tx = result["transaction"]
        self.assertEqual(tx["kind"], "recharge")
        self.assertEqual(tx["amount"], 3200)
        self.assertEqual(tx["balance_after"], 3200)
        self.assertEqual(tx["ref_type"], "order")
        self.assertEqual(tx["ref_id"], order["id"])
        self.assertIn("进阶包", tx["title"])
        self.assertIn("含赠送 200", tx["title"])
        self.assertEqual(self.user_credits("u1"), 3200)
        self.assertEqual(self.count_rows("credit_transactions", "user_id = ?", ("u1",)), 1)
        row = self.order_row(order["id"])
        self.assertEqual(row["status"], "paid")
        self.assertEqual(row["provider_txn"], result["order"]["provider_txn"])

    def test_confirm_idempotent_does_not_double_credit(self):
        order = self.make_order("u1", "p_team", "alipay")
        first = self.pay(order["id"])
        self.assertEqual(first["balance"], 11500)
        tx_id = first["transaction"]["id"]
        paid_at = first["order"]["paid_at"]

        second = self.pay(order["id"])
        self.assertIs(second["ok"], True)
        self.assertEqual(second["order"]["status"], "paid")
        self.assertEqual(second["order"]["paid_at"], paid_at)
        self.assertEqual(second["balance"], 11500)
        self.assertEqual(second["transaction"]["id"], tx_id)
        self.assertEqual(second["transaction"]["amount"], 11500)
        self.assertEqual(self.user_credits("u1"), 11500)
        self.assertEqual(self.count_rows("credit_transactions", "user_id = ?", ("u1",)), 1)
        self.assertEqual(self.order_row(order["id"])["status"], "paid")

    def test_confirm_with_custom_txn_and_default_sandbox_txn(self):
        o1 = self.make_order("u1", "p_start")
        r1 = self.pay(o1["id"], provider="sandbox", txn="SANDBOX-TXN-001")
        self.assertEqual(r1["order"]["provider_txn"], "SANDBOX-TXN-001")
        o2 = self.make_order("u1", "p_start")
        r2 = self.pay(o2["id"], txn="  WX-9001  ")
        self.assertEqual(r2["order"]["provider_txn"], "WX-9001")
        o3 = self.make_order("u1", "p_start")
        r3 = self.pay(o3["id"], txn="")
        self.assertTrue(r3["order"]["provider_txn"].startswith("sbx_"))
        self.assertEqual(self.user_credits("u1"), 3000)

    def test_confirm_unknown_order(self):
        self._expect_error(
            "NOT_FOUND", billing.confirm_order_paid, self.store, "ord_nope", status=404
        )

    def test_confirm_invalid_provider(self):
        order = self.make_order("u1", "p_start")
        exc = self._expect_error(
            "VALIDATION_FAILED",
            billing.confirm_order_paid,
            self.store,
            order["id"],
            provider="stripe",
            status=422,
        )
        self.assertIn("provider", exc.details or {})
        self.assertEqual(self.order_row(order["id"])["status"], "pending")
        self.assertEqual(self.user_credits("u1"), 0)

    def test_cancel_order_pending_only_and_owner_only(self):
        order = self.make_order("u1", "p_start")
        self._expect_error("FORBIDDEN", billing.cancel_order, self.store, order["id"], "u2", status=403)
        self._expect_error("FORBIDDEN", billing.cancel_order, self.store, order["id"], "u_admin", status=403)
        self._expect_error("NOT_FOUND", billing.cancel_order, self.store, "ord_nope", "u1", status=404)
        self._expect_error("UNAUTHENTICATED", billing.cancel_order, self.store, order["id"], None, status=401)

        cancelled = billing.cancel_order(self.store, order["id"], "u1")
        self.assertEqual(cancelled["status"], "cancelled")
        self.assertEqual(self.order_row(order["id"])["status"], "cancelled")
        self.assertEqual(self.user_credits("u1"), 0)

        exc = self._expect_error(
            "ORDER_NOT_CANCELLABLE", billing.cancel_order, self.store, order["id"], "u1", status=409
        )
        self.assertEqual((exc.details or {}).get("status"), "cancelled")
        # 取消后不可支付
        exc2 = self._expect_error(
            "ORDER_NOT_PAYABLE", billing.confirm_order_paid, self.store, order["id"], status=409
        )
        self.assertEqual((exc2.details or {}).get("status"), "cancelled")
        self.assertEqual(self.count_rows("credit_transactions"), 0)

    def test_cannot_cancel_paid_or_expired_order(self):
        paid_order = self.make_order("u1", "p_start")
        self.pay(paid_order["id"])
        exc = self._expect_error(
            "ORDER_NOT_CANCELLABLE",
            billing.cancel_order,
            self.store,
            paid_order["id"],
            "u1",
            status=409,
        )
        self.assertEqual((exc.details or {}).get("status"), "paid")

        expired_order = self.make_order("u1", "p_start")
        with self.store._conn:
            self.store._conn.execute(
                "UPDATE orders SET expires_at = ? WHERE id = ?",
                ("2020-01-01T00:00:00+08:00", expired_order["id"]),
            )
        exc2 = self._expect_error(
            "ORDER_NOT_CANCELLABLE",
            billing.cancel_order,
            self.store,
            expired_order["id"],
            "u1",
            status=409,
        )
        self.assertEqual((exc2.details or {}).get("status"), "expired")
        self.assertEqual(self.order_row(expired_order["id"])["status"], "expired")

    def test_cancel_then_pay_order_with_custom_expiry_cannot_be_paid(self):
        order = self.make_order("u1", "p_pro")
        billing.cancel_order(self.store, order["id"], "u1")
        self._expect_error(
            "ORDER_NOT_PAYABLE", billing.confirm_order_paid, self.store, order["id"], status=409
        )
        self.assertEqual(self.user_credits("u1"), 0)

    def test_sandbox_disabled_blocks_sandbox_and_allows_callback(self):
        self.set_env(ZC_PAY_SANDBOX="0")
        self.assertIs(billing.sandbox_enabled(), False)
        self.assertIs(billing.config()["sandbox"], False)
        self.assertIs(billing.wallet(self.store, "u1")["sandbox"], False)
        order = self.make_order("u1", "p_pro", "wechat")
        self.assertIs(order["sandbox"], False)
        self.assertTrue(order["qr_svg"].startswith("data:image/svg+xml;base64,"))
        self.assertNotIn("沙箱演示", order["pay_hint"])
        self.assertIn("30 分钟", order["pay_hint"])

        exc = self._expect_error(
            "PAYMENT_NOT_CONFIGURED",
            billing.confirm_order_paid,
            self.store,
            order["id"],
            provider="sandbox",
            status=501,
        )
        self.assertEqual(self.order_row(order["id"])["status"], "pending")

        # 真实回调（目前仅沙箱关闭时接受）可入账
        result = self.pay(order["id"], provider="wechat", txn="WX-REAL-1")
        self.assertEqual(result["order"]["status"], "paid")
        self.assertEqual(result["order"]["provider_txn"], "WX-REAL-1")
        self.assertEqual(result["balance"], 3200)

        order2 = self.make_order("u1", "p_start", "alipay")
        result2 = self.pay(order2["id"], provider="alipay", txn="")
        self.assertTrue(result2["order"]["provider_txn"].startswith("alipay_"))
        self.assertEqual(result2["balance"], 4200)

    def test_sandbox_enabled_rejects_real_callbacks(self):
        self.set_env(ZC_PAY_SANDBOX="1")
        order = self.make_order("u1", "p_start", "wechat")
        exc = self._expect_error(
            "PAYMENT_NOT_CONFIGURED",
            billing.confirm_order_paid,
            self.store,
            order["id"],
            provider="wechat",
            txn="WX-1",
            status=501,
        )
        self.assertEqual((exc.details or {}).get("sandbox"), True)
        self.assertEqual(self.order_row(order["id"])["status"], "pending")
        self.assertEqual(self.user_credits("u1"), 0)

    def test_sandbox_env_variants(self):
        for value in ("0", "false", "FALSE", "no", "off"):
            with self.subTest(value=value):
                self.set_env(ZC_PAY_SANDBOX=value)
                self.assertIs(billing.sandbox_enabled(), False)
        for value in ("1", "true", "yes", "on", ""):
            with self.subTest(value=value):
                self.set_env(ZC_PAY_SANDBOX=value)
                self.assertIs(billing.sandbox_enabled(), True)
        self.set_env(ZC_PAY_SANDBOX=None)
        self.assertIs(billing.sandbox_enabled(), True)

    def test_wallet_after_payment(self):
        order = self.make_order("u1", "p_pro", "wechat")
        self.pay(order["id"])
        wallet = billing.wallet(self.store, "u1")
        self.assertEqual(wallet["balance"], 3200)
        self.assertEqual(wallet["packages"], billing.packages())
        self.assertEqual(wallet["methods"], billing.methods())
        self.assertEqual(wallet["transactions"], wallet["recent_transactions"])
        self.assertEqual(len(wallet["recent_transactions"]), 1)
        tx = wallet["recent_transactions"][0]
        self.assertEqual(tx["kind"], "recharge")
        self.assertEqual(tx["amount"], 3200)
        self.assertEqual(tx["balance_after"], 3200)
        self.assertEqual(tx["ref_type"], "order")
        self.assertEqual(tx["ref_id"], order["id"])
        self.assertEqual(len(wallet["recent_orders"]), 1)
        self.assertEqual(wallet["recent_orders"][0]["id"], order["id"])
        self.assertNotIn("qr_svg", wallet["recent_orders"][0])

        totals = wallet["totals"]
        self.assertEqual(totals["total_recharged"], 3200)
        self.assertEqual(totals["total_bonus"], 200)
        self.assertEqual(totals["total_granted"], 0)
        self.assertEqual(totals["total_spent"], 0)
        self.assertEqual(totals["total_refunded"], 0)
        self.assertEqual(totals["recharged_cents"], 3000)
        self.assertEqual(totals["total_recharged_cents"], 3000)
        self.assertEqual(totals["total_recharged_yuan"], 30.0)
        self.assertEqual(totals["orders_paid"], 1)
        self.assertEqual(totals["orders_pending"], 0)
        self.assertEqual(wallet["yuan_to_credits"], 100)
        self.assertEqual(wallet["order_ttl_minutes"], 30)

    def test_wallet_totals_with_other_ledger_kinds(self):
        # 与 auth 口径兼容：grant / consume / refund / 未知 kind 都能被 wallet 正常展示
        self.set_credits("u2", 160)
        rows = [
            ("tx_g", "u2", "grant", 200, 200, "新用户 · 注册礼", "user", "u2", "2026-01-01T00:00:01+08:00"),
            ("tx_c", "u2", "consume", -50, 150, "管理员调整积分", "admin", "u_admin", "2026-01-01T00:00:02+08:00"),
            ("tx_u", "u2", "usage", -20, 130, "AI 调用扣费", "run", "run_x", "2026-01-01T00:00:03+08:00"),
            ("tx_r", "u2", "refund", 20, 150, "退款", "order", "ord_x", "2026-01-01T00:00:04+08:00"),
            ("tx_o", "u2", "other", 10, 160, "其他调整", "misc", "m1", "2026-01-01T00:00:05+08:00"),
        ]
        with self.store._conn:
            for r in rows:
                self.store._conn.execute(
                    "INSERT INTO credit_transactions (id, user_id, kind, amount, balance_after, title, ref_type, ref_id, created_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    r,
                )
        wallet = billing.wallet(self.store, "u2")
        self.assertEqual(wallet["balance"], 160)
        totals = wallet["totals"]
        self.assertEqual(totals["total_recharged"], 0)
        self.assertEqual(totals["total_granted"], 200)
        self.assertEqual(totals["total_spent"], 70)  # consume 50 + usage 20
        self.assertEqual(totals["total_refunded"], 20)
        self.assertEqual(totals["total_bonus"], 0)
        self.assertEqual(totals["orders_paid"], 0)
        self.assertEqual(totals["orders_pending"], 0)
        self.assertEqual(
            [t["kind"] for t in wallet["recent_transactions"]],
            ["other", "refund", "usage", "consume", "grant"],
        )

    def test_wallet_and_transactions_user_checks(self):
        self._expect_error("NOT_FOUND", billing.wallet, self.store, "u_missing", status=404)
        self._expect_error("NOT_FOUND", billing.transactions, self.store, "u_missing", status=404)
        self._expect_error("UNAUTHENTICATED", billing.wallet, self.store, None, status=401)
        self._expect_error("UNAUTHENTICATED", billing.transactions, self.store, None, status=401)
        empty = billing.wallet(self.store, "u1")
        self.assertEqual(empty["balance"], 0)
        self.assertEqual(empty["recent_transactions"], [])
        self.assertEqual(empty["recent_orders"], [])
        self.assertEqual(empty["totals"]["orders_paid"], 0)

    def test_transactions_paging_and_order(self):
        o1 = self.make_order("u1", "p_start")
        self.pay(o1["id"])
        o2 = self.make_order("u1", "p_pro")
        self.pay(o2["id"])
        page = billing.transactions(self.store, "u1", limit=30)
        self.assertEqual(page["total"], 2)
        self.assertEqual(len(page["items"]), 2)
        self.assertEqual(page["items"][0]["amount"], 3200)  # 新→旧
        self.assertEqual(page["items"][1]["amount"], 1000)
        self.assertNotIn("user_id", page["items"][0])
        self.assertEqual(
            set(page["items"][0].keys()),
            {"id", "kind", "amount", "balance_after", "title", "ref_type", "ref_id", "created_at"},
        )
        one = billing.transactions(self.store, "u1", limit=1)
        self.assertEqual(one["total"], 2)
        self.assertEqual(len(one["items"]), 1)
        self.assertEqual(one["items"][0]["amount"], 3200)
        zero = billing.transactions(self.store, "u1", limit=0)
        self.assertEqual(len(zero["items"]), 2)
        self.assertEqual(len(billing.transactions(self.store, "u1", limit=999)["items"]), 2)
        self.assertEqual(billing.transactions(self.store, "u2")["items"], [])
        self.assertEqual(billing.transactions(self.store, "u2")["total"], 0)

    def test_wallet_orders_pending_counts_after_partial_flow(self):
        o1 = self.make_order("u1", "p_start")
        o2 = self.make_order("u1", "p_pro")
        self.pay(o1["id"])
        billing.cancel_order(self.store, o2["id"], "u1")
        o3 = self.make_order("u1", "p_studio")
        w = billing.wallet(self.store, "u1")
        self.assertEqual(w["totals"]["orders_paid"], 1)
        self.assertEqual(w["totals"]["orders_pending"], 1)
        self.assertEqual(w["totals"]["total_recharged"], 1000)
        self.assertEqual(w["totals"]["recharged_cents"], 1000)
        self.assertEqual(w["totals"]["total_recharged_yuan"], 10.0)
        self.assertEqual(w["balance"], 1000)
        self.assertEqual([o["id"] for o in w["recent_orders"]], [o3["id"], o2["id"], o1["id"]])


# ===========================================================================
# 3. 积分计费
# ===========================================================================


class UsageBillingTests(_Base):
    def test_credit_usage_for_tokens_rules(self):
        cases = [
            (None, 1),
            ({}, 1),
            ({"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}, 1),
            ({"prompt_tokens": 1, "completion_tokens": 0}, 1),
            ({"prompt_tokens": 1000, "completion_tokens": 0}, 1),
            ({"prompt_tokens": 1001, "completion_tokens": 0}, 2),
            ({"prompt_tokens": 0, "completion_tokens": 500}, 1),
            ({"prompt_tokens": 0, "completion_tokens": 501}, 2),
            ({"prompt_tokens": 500, "completion_tokens": 300}, 2),  # (500+600)/1000 → 2
            ({"prompt_tokens": 1000, "completion_tokens": 1}, 2),  # 1002 → 2
            ({"prompt_tokens": 2000, "completion_tokens": 500}, 3),  # 3000 → 3
            ({"prompt_tokens": 2001, "completion_tokens": 500}, 4),  # 3001 → 4
            ({"prompt_tokens": 300, "completion_tokens": 200, "total_tokens": 500}, 1),  # 700 → 1
            ({"total_tokens": 1500}, 2),
            ({"total_tokens": 1000}, 1),
            ({"prompt_tokens": -5, "completion_tokens": -5}, 1),
            ({"prompt_tokens": "1200", "completion_tokens": "0"}, 2),
            ("bad", 1),
            (123, 1),
            ([], 1),
        ]
        for usage, expected in cases:
            with self.subTest(usage=usage):
                self.assertEqual(billing.credit_usage_for_tokens(usage), expected)

    def test_charge_usage_success(self):
        self.set_credits("u1", 100)
        result = billing.charge_usage(
            self.store, "u1", 30, "A01 · 章节生成", "run", "run_1"
        )
        self.assertIs(result["ok"], True)
        self.assertEqual(result["charged"], 30)
        self.assertEqual(result["needed"], 30)
        self.assertEqual(result["balance_before"], 100)
        self.assertEqual(result["balance"], 70)
        self.assertIs(result["partial"], False)
        self.assertIs(result["duplicate"], False)
        self.assertEqual(self.user_credits("u1"), 70)
        tx = result["transaction"]
        self.assertEqual(tx["kind"], "usage")
        self.assertEqual(tx["amount"], -30)
        self.assertEqual(tx["balance_after"], 70)
        self.assertEqual(tx["title"], "A01 · 章节生成")
        self.assertEqual(tx["ref_type"], "run")
        self.assertEqual(tx["ref_id"], "run_1")
        self.assertEqual(self.count_rows("credit_transactions", "kind = 'usage'"), 1)

    def test_charge_usage_exact_balance_is_not_partial(self):
        self.set_credits("u1", 30)
        result = billing.charge_usage(self.store, "u1", 30, "t", "run", "r_exact")
        self.assertEqual(result["charged"], 30)
        self.assertEqual(result["balance"], 0)
        self.assertIs(result["partial"], False)
        self.assertEqual(self.user_credits("u1"), 0)

    def test_charge_usage_insufficient_raises_402(self):
        self.set_credits("u1", 10)
        exc = self._expect_error(
            "INSUFFICIENT_CREDITS",
            billing.charge_usage,
            self.store,
            "u1",
            30,
            "t",
            "run",
            "r_insufficient",
            status=402,
        )
        details = exc.details or {}
        self.assertEqual(details.get("needed"), 30)
        self.assertEqual(details.get("balance"), 10)
        self.assertEqual(details.get("shortfall"), 20)
        self.assertIn("积分不足", exc.message)
        self.assertEqual(self.user_credits("u1"), 10)
        self.assertEqual(self.count_rows("credit_transactions"), 0)

    def test_charge_usage_allow_partial_caps_at_zero(self):
        self.set_credits("u1", 10)
        result = billing.charge_usage(
            self.store, "u1", 30, "A02 · 章节生成", "run", "r_partial", allow_partial=True
        )
        self.assertIs(result["partial"], True)
        self.assertEqual(result["charged"], 10)
        self.assertEqual(result["needed"], 30)
        self.assertEqual(result["balance_before"], 10)
        self.assertEqual(result["balance"], 0)
        self.assertEqual(self.user_credits("u1"), 0)
        tx = result["transaction"]
        self.assertEqual(tx["amount"], -10)
        self.assertEqual(tx["balance_after"], 0)
        self.assertIn("余额不足", tx["title"])
        self.assertIn("实扣 10/30", tx["title"])
        self.assertIn("A02 · 章节生成", tx["title"])

        # 同一 ref 再次调用：幂等，不再扣费、不新增流水
        again = billing.charge_usage(
            self.store, "u1", 30, "A02 · 章节生成", "run", "r_partial", allow_partial=True
        )
        self.assertIs(again["duplicate"], True)
        self.assertEqual(again["charged"], 0)
        self.assertEqual(again["balance"], 0)
        self.assertEqual(again["transaction"]["id"], tx["id"])
        self.assertIs(again["partial"], True)
        self.assertEqual(self.count_rows("credit_transactions"), 1)

    def test_charge_usage_allow_partial_with_zero_balance(self):
        self.set_credits("u1", 0)
        result = billing.charge_usage(
            self.store, "u1", 5, "t", "run", "r_zero", allow_partial=True
        )
        self.assertIs(result["partial"], True)
        self.assertEqual(result["charged"], 0)
        self.assertEqual(result["balance"], 0)
        self.assertEqual(result["transaction"]["amount"], 0)
        self.assertEqual(result["transaction"]["balance_after"], 0)
        self.assertEqual(self.user_credits("u1"), 0)
        # 重复调用仍幂等
        again = billing.charge_usage(
            self.store, "u1", 5, "t", "run", "r_zero", allow_partial=True
        )
        self.assertIs(again["duplicate"], True)
        self.assertEqual(self.count_rows("credit_transactions"), 1)

    def test_charge_usage_idempotent_same_ref(self):
        self.set_credits("u1", 500)
        first = billing.charge_usage(self.store, "u1", 30, "t", "run", "run_idem")
        self.assertEqual(first["balance"], 470)
        second = billing.charge_usage(self.store, "u1", 30, "t", "run", "run_idem")
        self.assertIs(second["duplicate"], True)
        self.assertEqual(second["charged"], 0)
        self.assertEqual(second["needed"], 30)
        self.assertEqual(second["balance"], 470)
        self.assertEqual(second["balance_before"], 470)
        self.assertIs(second["partial"], False)
        self.assertEqual(second["transaction"]["id"], first["transaction"]["id"])
        self.assertEqual(self.user_credits("u1"), 470)
        self.assertEqual(self.count_rows("credit_transactions", "kind = 'usage'"), 1)

        # 不同 ref 正常再次扣费
        third = billing.charge_usage(self.store, "u1", 30, "t", "run", "run_other")
        self.assertIs(third["duplicate"], False)
        self.assertEqual(third["balance"], 440)
        self.assertEqual(self.user_credits("u1"), 440)

        # ref_type 不同视为不同 ref
        fourth = billing.charge_usage(self.store, "u1", 30, "t", "task", "run_idem")
        self.assertIs(fourth["duplicate"], False)
        self.assertEqual(fourth["balance"], 410)
        self.assertEqual(self.count_rows("credit_transactions", "kind = 'usage'"), 3)

    def test_charge_usage_idempotency_is_per_user(self):
        self.set_credits("u1", 100)
        self.set_credits("u2", 100)
        r1 = billing.charge_usage(self.store, "u1", 10, "t", "run", "shared_ref")
        r2 = billing.charge_usage(self.store, "u2", 10, "t", "run", "shared_ref")
        self.assertIs(r1["duplicate"], False)
        self.assertIs(r2["duplicate"], False)
        self.assertEqual(r2["balance"], 90)
        self.assertEqual(self.user_credits("u1"), 90)
        self.assertEqual(self.user_credits("u2"), 90)
        self.assertEqual(self.count_rows("credit_transactions", "kind = 'usage'"), 2)

    def test_charge_usage_idempotent_ignores_non_usage_rows(self):
        # 同 ref 的 recharge 流水不影响 usage 幂等判断
        self.set_credits("u1", 100)
        with self.store._conn:
            self.store._conn.execute(
                "INSERT INTO credit_transactions (id, user_id, kind, amount, balance_after, title, ref_type, ref_id, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                ("tx_rc", "u1", "recharge", 100, 100, "充值", "run", "same_ref", now_iso()),
            )
        result = billing.charge_usage(self.store, "u1", 10, "t", "run", "same_ref")
        self.assertIs(result["duplicate"], False)
        self.assertEqual(result["balance"], 90)
        self.assertEqual(self.count_rows("credit_transactions", "kind = 'usage'"), 1)

    def test_charge_usage_validation(self):
        self.set_credits("u1", 100)
        for bad in (0, -5, "abc", None):
            with self.subTest(credits=bad):
                self._expect_error(
                    "VALIDATION_FAILED",
                    billing.charge_usage,
                    self.store,
                    "u1",
                    bad,
                    "t",
                    "run",
                    "r",
                    status=422,
                )
        for ref_type, ref_id in (("", "r1"), ("run", ""), ("", ""), (None, None)):
            with self.subTest(ref_type=ref_type, ref_id=ref_id):
                self._expect_error(
                    "VALIDATION_FAILED",
                    billing.charge_usage,
                    self.store,
                    "u1",
                    10,
                    "t",
                    ref_type,
                    ref_id,
                    status=422,
                )
        self._expect_error(
            "NOT_FOUND",
            billing.charge_usage,
            self.store,
            "u_missing",
            10,
            "t",
            "run",
            "r",
            status=404,
        )
        self._expect_error(
            "ACCOUNT_DISABLED",
            billing.charge_usage,
            self.store,
            "u_disabled",
            10,
            "t",
            "run",
            "r",
            status=403,
        )
        self.assertEqual(self.count_rows("credit_transactions"), 0)
        self.assertEqual(self.user_credits("u1"), 100)

    def test_charge_usage_title_default_and_truncation(self):
        self.set_credits("u1", 100)
        r1 = billing.charge_usage(self.store, "u1", 1, "", "run", "r_title_empty")
        self.assertEqual(r1["transaction"]["title"], "AI 调用扣费")
        long_title = "很长的标题" * 60
        r2 = billing.charge_usage(self.store, "u1", 1, long_title, "run", "r_title_long")
        self.assertLessEqual(len(r2["transaction"]["title"]), 120)
        self.assertTrue(r2["transaction"]["title"].startswith("很长的标题"))

    def test_charge_usage_string_numbers_accepted(self):
        self.set_credits("u1", 50)
        r = billing.charge_usage(self.store, "u1", "7", "t", "run", "r_str")
        self.assertEqual(r["charged"], 7)
        self.assertEqual(r["balance"], 43)

    def test_usage_flow_with_tokens_and_partial_then_recharge(self):
        # 余额 2，本次 token 计费 3：allow_partial=False 拒绝；充值后可扣；allow_partial=True 扣到 0
        self.set_credits("u2", 2)
        credits = billing.credit_usage_for_tokens(
            {"prompt_tokens": 2000, "completion_tokens": 500}
        )
        self.assertEqual(credits, 3)
        exc = self._expect_error(
            "INSUFFICIENT_CREDITS",
            billing.charge_usage,
            self.store,
            "u2",
            credits,
            "A05 生成",
            "execution",
            "exe_1",
            status=402,
        )
        self.assertEqual((exc.details or {}).get("needed"), 3)
        self.assertEqual((exc.details or {}).get("balance"), 2)

        partial = billing.charge_usage(
            self.store, "u2", credits, "A05 生成", "execution", "exe_1", allow_partial=True
        )
        self.assertIs(partial["partial"], True)
        self.assertEqual(partial["charged"], 2)
        self.assertEqual(partial["balance"], 0)
        self.assertEqual(self.user_credits("u2"), 0)

        # 充值后余额充足，新 ref 正常扣费
        order = self.make_order("u2", "p_start")
        self.pay(order["id"])
        self.assertEqual(self.user_credits("u2"), 1000)
        ok = billing.charge_usage(self.store, "u2", 3, "A05 生成", "execution", "exe_2")
        self.assertEqual(ok["charged"], 3)
        self.assertEqual(ok["balance"], 997)
        self.assertIs(ok["partial"], False)
        wallet = billing.wallet(self.store, "u2")
        self.assertEqual(wallet["balance"], 997)
        self.assertEqual(wallet["totals"]["total_spent"], 5)  # 2 + 3
        self.assertEqual(wallet["totals"]["total_recharged"], 1000)


# ===========================================================================
# 4. 平台 API Key
# ===========================================================================


class ApiKeyTests(_Base):
    def test_create_api_key_one_time_secret_and_storage(self):
        result = billing.create_api_key(self.store, "u1", "CI Key", ["read", "run"])
        item = result["key"]
        secret = result["secret"]
        self.assertTrue(secret.startswith("zc_"))
        self.assertEqual(len(secret), 3 + 32)
        self.assertEqual(item["prefix"], "zc_")
        self.assertEqual(item["key_hint"], secure.mask_secret(secret))
        self.assertEqual(item["key_hint"][:6], secret[:6])
        self.assertEqual(item["key_hint"][-4:], secret[-4:])
        self.assertEqual(item["name"], "CI Key")
        self.assertEqual(item["scopes"], ["read", "run"])
        self.assertIsNone(item["revoked_at"])
        self.assertIsNone(item["last_used_at"])
        self.assertTrue(item["id"].startswith("ak_"))
        self.assertEqual(
            set(item.keys()),
            {"id", "name", "prefix", "key_hint", "scopes", "created_at", "last_used_at", "revoked_at"},
        )

        row = self.api_key_row(item["id"])
        expected_hash = hashlib.sha256(secret.encode("utf-8")).hexdigest()
        self.assertEqual(row["key_hash"], expected_hash)
        self.assertNotEqual(row["key_hash"], secret)
        self.assertEqual(row["scopes"], "read,run")
        self.assertEqual(row["user_id"], "u1")
        blob = json.dumps(row, ensure_ascii=False)
        self.assertNotIn(secret, blob)
        self.assertNotIn(expected_hash, json.dumps(item, ensure_ascii=False))

        # 第二个 Key 互不相同
        second = billing.create_api_key(self.store, "u1", "Second", ["read"])
        self.assertNotEqual(second["secret"], secret)
        self.assertEqual(second["key"]["scopes"], ["read"])

    def test_list_api_keys_never_returns_secret(self):
        created = billing.create_api_key(self.store, "u1", "Mine", ["read", "run"])
        secret = created["secret"]
        listing = billing.list_api_keys(self.store, "u1")
        self.assertEqual(listing["total"], 1)
        item = listing["items"][0]
        self.assertNotIn("secret", item)
        self.assertNotIn("key", item)
        self.assertNotIn("key_hash", item)
        blob = json.dumps(listing, ensure_ascii=False)
        self.assertNotIn(secret, blob)
        self.assertNotIn(self.api_key_row(item["id"])["key_hash"], blob)
        self.assertEqual(item["key_hint"], created["key"]["key_hint"])
        self.assertEqual(billing.list_api_keys(self.store, "u2")["items"], [])
        self.assertEqual(billing.list_api_keys(self.store, "u2")["total"], 0)
        self._expect_error("NOT_FOUND", billing.list_api_keys, self.store, "u_ghost", status=404)

    def test_scopes_normalization_and_validation(self):
        cases = [
            (["read"], ["read"]),
            (["run"], ["run"]),
            ("read", ["read"]),
            ("read,run", ["read", "run"]),
            ("run read", ["read", "run"]),
            (["run", "read"], ["read", "run"]),
            ([], ["read", "run"]),
            (None, ["read", "run"]),
            (["read", "read"], ["read"]),
        ]
        for scopes, expected in cases:
            with self.subTest(scopes=scopes):
                res = billing.create_api_key(self.store, "u1", "K", scopes)
                self.assertEqual(res["key"]["scopes"], expected)
                self.assertEqual(
                    self.api_key_row(res["key"]["id"])["scopes"], ",".join(expected)
                )
        for bad in (["admin"], ["read", "admin"], "admin", "read write", 123, [1], ["read", 2]):
            with self.subTest(bad=bad):
                self._expect_error(
                    "VALIDATION_FAILED",
                    billing.create_api_key,
                    self.store,
                    "u1",
                    "K",
                    bad,
                    status=422,
                )

    def test_create_api_key_name_and_user_validation(self):
        default_name = billing.create_api_key(self.store, "u1", "", ["read"])
        self.assertEqual(default_name["key"]["name"], "默认 Key")
        blank = billing.create_api_key(self.store, "u1", "   ", ["read"])
        self.assertEqual(blank["key"]["name"], "默认 Key")
        trimmed = billing.create_api_key(self.store, "u1", "  My Key  ", ["read"])
        self.assertEqual(trimmed["key"]["name"], "My Key")
        ok40 = billing.create_api_key(self.store, "u1", "x" * 40, ["read"])
        self.assertEqual(len(ok40["key"]["name"]), 40)
        self._expect_error(
            "VALIDATION_FAILED",
            billing.create_api_key,
            self.store,
            "u1",
            "x" * 41,
            ["read"],
            status=422,
        )
        self._expect_error(
            "NOT_FOUND",
            billing.create_api_key,
            self.store,
            "u_missing",
            "K",
            ["read"],
            status=404,
        )
        self._expect_error(
            "ACCOUNT_DISABLED",
            billing.create_api_key,
            self.store,
            "u_disabled",
            "K",
            ["read"],
            status=403,
        )

    def test_authenticate_api_key_success_and_last_used(self):
        created = billing.create_api_key(self.store, "u1", "CLI", ["read", "run"])
        secret = created["secret"]
        kid = created["key"]["id"]
        self.assertIsNone(self.api_key_row(kid)["last_used_at"])

        user = billing.authenticate_api_key(self.store, secret)
        self.assertIsNotNone(user)
        self.assertEqual(user["id"], "u1")
        self.assertEqual(user["name"], "用户一")
        self.assertEqual(user["role"], "user")
        self.assertEqual(user["credits"], 0)
        self.assertEqual(user["auth_via"], "api_key")
        self.assertEqual(user["api_key_id"], kid)
        self.assertEqual(user["scopes"], ["read", "run"])
        self.assertEqual(user["api_key_name"], "CLI")
        self.assertNotIn("password_hash", user)
        self.assertNotIn("hash-u1", json.dumps(user, ensure_ascii=False))

        used_at = self.api_key_row(kid)["last_used_at"]
        self.assertIsNotNone(used_at)
        listed = billing.list_api_keys(self.store, "u1")["items"][0]
        self.assertEqual(listed["last_used_at"], used_at)

        # 使用后 credits 变化，再次认证返回最新用户数据
        self.set_credits("u1", 321)
        user2 = billing.authenticate_api_key(self.store, secret)
        self.assertEqual(user2["credits"], 321)
        self.assertEqual(user2["api_key_id"], kid)

    def test_authenticate_api_key_rejects_bad_tokens(self):
        created = billing.create_api_key(self.store, "u1", "CLI", ["read"])
        secret = created["secret"]
        tampered = secret[:-1] + ("0" if secret[-1] != "0" else "1")
        for bad in (
            "",
            "   ",
            None,
            123,
            "zc_" + "0" * 32,
            "random-token",
            tampered,
            secret + "x",
            secret[:-1],
        ):
            with self.subTest(token=bad):
                self.assertIsNone(billing.authenticate_api_key(self.store, bad))
        # 正常 token 仍可用
        self.assertIsNotNone(billing.authenticate_api_key(self.store, secret))
        # 空白包裹的 token 允许（strip 后认证）
        self.assertIsNotNone(billing.authenticate_api_key(self.store, f"  {secret}  "))

    def test_revoke_api_key_and_idempotency(self):
        created = billing.create_api_key(self.store, "u1", "CLI", ["read", "run"])
        secret = created["secret"]
        kid = created["key"]["id"]
        self._expect_error(
            "FORBIDDEN", billing.revoke_api_key, self.store, "u2", kid, status=403
        )
        self._expect_error(
            "NOT_FOUND", billing.revoke_api_key, self.store, "u1", "ak_missing", status=404
        )
        self.assertIsNotNone(billing.authenticate_api_key(self.store, secret))

        revoked = billing.revoke_api_key(self.store, "u1", kid)
        self.assertIs(revoked["ok"], True)
        revoked_at = revoked["key"]["revoked_at"]
        self.assertIsNotNone(revoked_at)
        self.assertEqual(self.api_key_row(kid)["revoked_at"], revoked_at)
        self.assertIsNone(billing.authenticate_api_key(self.store, secret))

        # 再次撤销：幂等，不覆盖 revoked_at
        again = billing.revoke_api_key(self.store, "u1", kid)
        self.assertIs(again["ok"], True)
        self.assertEqual(again["key"]["revoked_at"], revoked_at)
        self.assertEqual(self.api_key_row(kid)["revoked_at"], revoked_at)

        # 吊销后保留记录，列表仍可见
        listing = billing.list_api_keys(self.store, "u1")
        self.assertEqual(listing["total"], 1)
        self.assertEqual(listing["items"][0]["revoked_at"], revoked_at)
        self.assertEqual(self.count_rows("api_keys"), 1)

    def test_revoked_key_not_authenticated_and_active_first_ordering(self):
        a = billing.create_api_key(self.store, "u1", "A", ["read"])
        b = billing.create_api_key(self.store, "u1", "B", ["run"])
        billing.revoke_api_key(self.store, "u1", a["key"]["id"])
        items = billing.list_api_keys(self.store, "u1")["items"]
        self.assertEqual([i["id"] for i in items], [b["key"]["id"], a["key"]["id"]])
        self.assertIsNone(billing.authenticate_api_key(self.store, a["secret"]))
        authed = billing.authenticate_api_key(self.store, b["secret"])
        self.assertEqual(authed["scopes"], ["run"])
        self.assertEqual(authed["id"], "u1")

    def test_disabled_user_key_not_authenticated(self):
        created = billing.create_api_key(self.store, "u2", "CLI", ["read"])
        secret = created["secret"]
        self.assertIsNotNone(billing.authenticate_api_key(self.store, secret))
        with self.store._conn:
            self.store._conn.execute(
                "UPDATE users SET status = 'disabled' WHERE id = ?", ("u2",)
            )
        self.assertIsNone(billing.authenticate_api_key(self.store, secret))
        up = billing.authenticate_api_key(self.store, created["secret"])
        self.assertIsNone(up)

    def test_cross_user_isolation(self):
        u1_key = billing.create_api_key(self.store, "u1", "U1", ["read"])
        u2_key = billing.create_api_key(self.store, "u2", "U2", ["read"])
        self.assertEqual(
            [i["id"] for i in billing.list_api_keys(self.store, "u1")["items"]],
            [u1_key["key"]["id"]],
        )
        self.assertEqual(
            [i["id"] for i in billing.list_api_keys(self.store, "u2")["items"]],
            [u2_key["key"]["id"]],
        )
        authed = billing.authenticate_api_key(self.store, u2_key["secret"])
        self.assertEqual(authed["id"], "u2")
        self.assertEqual(authed["api_key_id"], u2_key["key"]["id"])

    def test_api_key_limit(self):
        for i in range(billing.API_KEY_LIMIT):
            billing.create_api_key(self.store, "u1", f"K{i}", ["read"])
        exc = self._expect_error(
            "API_KEY_LIMIT",
            billing.create_api_key,
            self.store,
            "u1",
            "Overflow",
            ["read"],
            status=422,
        )
        self.assertEqual((exc.details or {}).get("limit"), 10)
        self.assertEqual(self.count_rows("api_keys", "user_id = ?", ("u1",)), 10)
        # 吊销一个后可再创建
        first = billing.list_api_keys(self.store, "u1")["items"][0]
        billing.revoke_api_key(self.store, "u1", first["id"])
        again = billing.create_api_key(self.store, "u1", "Replacement", ["read"])
        self.assertEqual(self.count_rows("api_keys", "user_id = ?", ("u1",)), 11)
        self.assertTrue(again["secret"].startswith("zc_"))


# ===========================================================================
# 5. Provider Key
# ===========================================================================


class ProviderKeyTests(_Base):
    def test_list_empty_and_providers_catalog(self):
        listing = billing.list_provider_keys(self.store, "u1")
        self.assertEqual(listing["items"], [])
        providers = listing["providers"]
        self.assertEqual(
            [p["key"] for p in providers],
            ["deepseek", "openai", "moonshot", "qwen", "custom"],
        )
        by_key = {p["key"]: p for p in providers}
        self.assertEqual(by_key["deepseek"]["default_base_url"], "https://api.deepseek.com/v1")
        self.assertEqual(by_key["deepseek"]["default_model"], "deepseek-chat")
        self.assertEqual(by_key["openai"]["default_base_url"], "https://api.openai.com/v1")
        self.assertEqual(by_key["openai"]["default_model"], "gpt-4o-mini")
        self.assertIn("moonshot", by_key["moonshot"]["default_base_url"])
        self.assertIn("dashscope", by_key["qwen"]["default_base_url"])
        self.assertIs(by_key["custom"]["requires_base_url"], True)
        self.assertEqual(by_key["custom"]["default_base_url"], "")
        for p in providers:
            self.assertTrue(p["label"])
            self.assertIsInstance(p["models"], list)
            self.assertIn("doc_url", p)
        self._expect_error("NOT_FOUND", billing.list_provider_keys, self.store, "u_ghost", status=404)

    def test_add_provider_key_defaults_and_encrypted_storage(self):
        res = billing.add_provider_key(
            self.store, "u1", {"provider": "deepseek", "api_key": TEST_SECRET}
        )
        pk = res["provider_key"]
        self.assertTrue(pk["id"].startswith("pk_"))
        self.assertEqual(pk["provider"], "deepseek")
        self.assertEqual(pk["label"], "DeepSeek")
        self.assertEqual(pk["name"], "DeepSeek")
        self.assertEqual(pk["base_url"], "https://api.deepseek.com/v1")
        self.assertEqual(pk["model"], "deepseek-chat")
        self.assertEqual(pk["key_hint"], secure.mask_secret(TEST_SECRET))
        self.assertEqual(pk["status"], "active")
        self.assertIs(pk["is_default"], True)  # 首个 Key 自动默认
        self.assertIsNone(pk["last_used_at"])
        self.assertEqual(
            set(pk.keys()),
            {
                "id", "provider", "label", "name", "base_url", "model",
                "key_hint", "status", "is_default", "created_at", "last_used_at",
            },
        )
        self.assertNotIn("api_key", pk)
        self.assertNotIn("secret_enc", pk)
        self.assertNotIn(TEST_SECRET, json.dumps(res, ensure_ascii=False))

        row = self.provider_key_row(pk["id"])
        self.assertNotEqual(row["secret_enc"], TEST_SECRET)
        self.assertNotIn(TEST_SECRET, row["secret_enc"])
        self.assertNotIn(TEST_SECRET, json.dumps(row, ensure_ascii=False))
        self.assertEqual(secure.decrypt_secret(row["secret_enc"]), TEST_SECRET)
        self.assertEqual(row["key_hint"], pk["key_hint"])
        self.assertEqual(row["user_id"], "u1")
        # 默认 Key 记录在 users.settings（provider_keys 无 is_default 列）
        settings = json.loads(self.user_row("u1")["settings"])
        self.assertEqual(settings[billing.DEFAULT_PROVIDER_SETTING], pk["id"])

    def test_list_provider_keys_masks_secrets(self):
        pk = self.add_key("u1", "deepseek", TEST_SECRET)
        listing = billing.list_provider_keys(self.store, "u1")
        self.assertEqual(len(listing["items"]), 1)
        item = listing["items"][0]
        self.assertEqual(item["id"], pk["id"])
        self.assertNotIn("api_key", item)
        self.assertNotIn("secret_enc", item)
        blob = json.dumps(listing, ensure_ascii=False)
        self.assertNotIn(TEST_SECRET, blob)
        self.assertNotIn(self.provider_key_row(pk["id"])["secret_enc"], blob)
        self.assertEqual(item["key_hint"], secure.mask_secret(TEST_SECRET))
        # 列表不更新 last_used_at
        self.assertIsNone(self.provider_key_row(pk["id"])["last_used_at"])

    def test_add_deepseek_aliases_and_custom_validation(self):
        # 名称可用 label 或 name
        pk = self.add_key("u1", "deepseek", TEST_SECRET, label="我的 DeepSeek")
        self.assertEqual(pk["label"], "我的 DeepSeek")
        self.assertEqual(pk["name"], "我的 DeepSeek")

        # custom 必填 base_url 与 model，且 http(s) 才允许
        base = {"provider": "custom", "api_key": TEST_SECRET2}
        for body, field in (
            ({**base, "model": "llama3"}, "base_url"),
            ({**base, "base_url": "http://127.0.0.1:11434/v1"}, "model"),
            ({**base, "base_url": "ftp://127.0.0.1:21/v1", "model": "llama3"}, "base_url"),
            ({**base, "base_url": "not-a-url", "model": "llama3"}, "base_url"),
            ({**base, "base_url": "javascript:alert(1)", "model": "llama3"}, "base_url"),
            ({**base, "base_url": "http://", "model": "llama3"}, "base_url"),
            ({**base, "base_url": "http://127.0.0.1:11434/v1", "model": "m" * 101}, "model"),
        ):
            with self.subTest(body=body):
                exc = self._expect_error(
                    "VALIDATION_FAILED",
                    billing.add_provider_key,
                    self.store,
                    "u1",
                    body,
                    status=422,
                )
                self.assertEqual((exc.details or {}).get("field"), field)
        self.assertEqual(self.count_rows("provider_keys", "user_id = ?", ("u1",)), 1)

        custom = self.add_key(
            "u1",
            "custom",
            TEST_SECRET2,
            base_url="http://127.0.0.1:11434/v1/",
            model="llama3",
        )
        self.assertEqual(custom["provider"], "custom")
        self.assertEqual(custom["base_url"], "http://127.0.0.1:11434/v1")  # 去掉尾部斜杠
        self.assertEqual(custom["model"], "llama3")
        self.assertIs(custom["is_default"], False)  # 已有默认 Key
        self.assertEqual(custom["label"], "自定义（OpenAI 兼容）")

        https_custom = self.add_key(
            "u2",
            "custom",
            TEST_SECRET3,
            base_url="https://llm.example.com/v1",
            model="qwen-max",
            is_default=True,
        )
        self.assertEqual(https_custom["base_url"], "https://llm.example.com/v1")
        self.assertIs(https_custom["is_default"], True)

    def test_add_provider_key_validation(self):
        self._expect_error(
            "VALIDATION_FAILED",
            billing.add_provider_key,
            self.store,
            "u1",
            {"provider": "anthropic", "api_key": TEST_SECRET},
            status=422,
        )
        self._expect_error(
            "VALIDATION_FAILED",
            billing.add_provider_key,
            self.store,
            "u1",
            {"provider": "deepseek"},
            status=422,
        )
        self._expect_error(
            "VALIDATION_FAILED",
            billing.add_provider_key,
            self.store,
            "u1",
            {"provider": "deepseek", "api_key": "   "},
            status=422,
        )
        self._expect_error(
            "VALIDATION_FAILED",
            billing.add_provider_key,
            self.store,
            "u1",
            {"provider": "deepseek", "api_key": "short"},
            status=422,
        )
        self._expect_error(
            "VALIDATION_FAILED",
            billing.add_provider_key,
            self.store,
            "u1",
            {"provider": "deepseek", "api_key": "1234567"},  # 7 位
            status=422,
        )
        self._expect_error(
            "VALIDATION_FAILED",
            billing.add_provider_key,
            self.store,
            "u1",
            {"provider": "deepseek", "api_key": "x" * 513},
            status=422,
        )
        self._expect_error(
            "VALIDATION_FAILED",
            billing.add_provider_key,
            self.store,
            "u1",
            {"provider": "deepseek", "api_key": TEST_SECRET, "label": "x" * 41},
            status=422,
        )
        self._expect_error(
            "VALIDATION_FAILED",
            billing.add_provider_key,
            self.store,
            "u1",
            ["not", "a", "dict"],
            status=422,
        )
        self._expect_error(
            "NOT_FOUND",
            billing.add_provider_key,
            self.store,
            "u_missing",
            {"provider": "deepseek", "api_key": TEST_SECRET},
            status=404,
        )
        self._expect_error(
            "ACCOUNT_DISABLED",
            billing.add_provider_key,
            self.store,
            "u_disabled",
            {"provider": "deepseek", "api_key": TEST_SECRET},
            status=403,
        )
        self.assertEqual(self.count_rows("provider_keys"), 0)
        # 8 位密钥合法（边界）
        ok = self.add_key("u1", "deepseek", "12345678")
        self.assertEqual(ok["key_hint"], secure.mask_secret("12345678"))
        # 非 custom 传非法 base_url 仍被拒绝
        self._expect_error(
            "VALIDATION_FAILED",
            billing.add_provider_key,
            self.store,
            "u1",
            {"provider": "openai", "api_key": TEST_SECRET2, "base_url": "ftp://x"},
            status=422,
        )

    def test_update_provider_key_fields_and_secret(self):
        pk = self.add_key("u1", "deepseek", TEST_SECRET)
        kid = pk["id"]
        row0 = self.provider_key_row(kid)

        updated = billing.update_provider_key(
            self.store, "u1", kid, {"name": "我的 DeepSeek"}
        )["provider_key"]
        self.assertEqual(updated["label"], "我的 DeepSeek")
        self.assertEqual(updated["name"], "我的 DeepSeek")

        updated = billing.update_provider_key(
            self.store, "u1", kid, {"base_url": "https://proxy.example.com/v1/"}
        )["provider_key"]
        self.assertEqual(updated["base_url"], "https://proxy.example.com/v1")

        updated = billing.update_provider_key(
            self.store, "u1", kid, {"model": "deepseek-reasoner"}
        )["provider_key"]
        self.assertEqual(updated["model"], "deepseek-reasoner")

        # api_key 为空 / 未传：不更新密钥
        billing.update_provider_key(self.store, "u1", kid, {"api_key": ""})
        billing.update_provider_key(self.store, "u1", kid, {"api_key": "   "})
        row_same = self.provider_key_row(kid)
        self.assertEqual(row_same["secret_enc"], row0["secret_enc"])
        self.assertEqual(row_same["key_hint"], row0["key_hint"])

        # 传新 api_key：重新加密并更换 hint；旧密钥明文不残留
        new_secret = "sk-brand-new-key-999"
        updated = billing.update_provider_key(
            self.store, "u1", kid, {"api_key": new_secret}
        )["provider_key"]
        row_new = self.provider_key_row(kid)
        self.assertNotEqual(row_new["secret_enc"], row_same["secret_enc"])
        self.assertEqual(secure.decrypt_secret(row_new["secret_enc"]), new_secret)
        self.assertEqual(row_new["key_hint"], secure.mask_secret(new_secret))
        self.assertEqual(updated["key_hint"], secure.mask_secret(new_secret))
        self.assertNotIn(TEST_SECRET, json.dumps(row_new, ensure_ascii=False))
        self.assertNotIn(new_secret, json.dumps(row_new, ensure_ascii=False))

        # 校验失败
        self._expect_error(
            "VALIDATION_FAILED", billing.update_provider_key, self.store, "u1", kid, {"api_key": "short"}, status=422
        )
        self._expect_error(
            "VALIDATION_FAILED", billing.update_provider_key, self.store, "u1", kid, {"base_url": "ftp://bad"}, status=422
        )
        self._expect_error(
            "VALIDATION_FAILED", billing.update_provider_key, self.store, "u1", kid, {"status": "bogus"}, status=422
        )
        self._expect_error(
            "VALIDATION_FAILED", billing.update_provider_key, self.store, "u1", kid, {"label": "x" * 41}, status=422
        )
        self._expect_error(
            "VALIDATION_FAILED", billing.update_provider_key, self.store, "u1", kid, ["bad"], status=422
        )
        self._expect_error(
            "FORBIDDEN", billing.update_provider_key, self.store, "u2", kid, {"label": "hack"}, status=403
        )
        self._expect_error(
            "NOT_FOUND", billing.update_provider_key, self.store, "u1", "pk_missing", {"label": "x"}, status=404
        )
        self._expect_error(
            "NOT_FOUND", billing.update_provider_key, self.store, "u_missing", kid, {"label": "x"}, status=404
        )

    def test_update_non_custom_empty_base_url_or_model_resets_default(self):
        pk = self.add_key("u1", "openai", TEST_SECRET, base_url="https://proxy.example.com/v1", model="gpt-4o")
        self.assertEqual(pk["base_url"], "https://proxy.example.com/v1")
        self.assertEqual(pk["model"], "gpt-4o")
        reset = billing.update_provider_key(
            self.store, "u1", pk["id"], {"base_url": "", "model": ""}
        )["provider_key"]
        self.assertEqual(reset["base_url"], "https://api.openai.com/v1")
        self.assertEqual(reset["model"], "gpt-4o-mini")

    def test_update_custom_requires_base_url_and_model(self):
        pk = self.add_key(
            "u1", "custom", TEST_SECRET, base_url="http://127.0.0.1:11434/v1", model="llama3"
        )
        self._expect_error(
            "VALIDATION_FAILED", billing.update_provider_key, self.store, "u1", pk["id"], {"base_url": ""}, status=422
        )
        self._expect_error(
            "VALIDATION_FAILED", billing.update_provider_key, self.store, "u1", pk["id"], {"model": ""}, status=422
        )
        updated = billing.update_provider_key(
            self.store,
            "u1",
            pk["id"],
            {"base_url": "https://llm.example.com/v1", "model": "qwen-plus"},
        )["provider_key"]
        self.assertEqual(updated["base_url"], "https://llm.example.com/v1")
        self.assertEqual(updated["model"], "qwen-plus")

    def test_default_switch_via_is_default(self):
        a = self.add_key("u1", "deepseek", TEST_SECRET)
        b = self.add_key("u1", "moonshot", TEST_SECRET2)
        self.assertIs(a["is_default"], True)
        self.assertIs(b["is_default"], False)
        items = billing.list_provider_keys(self.store, "u1")["items"]
        self.assertEqual([i["id"] for i in items], [a["id"], b["id"]])  # 默认在前

        updated_b = billing.update_provider_key(
            self.store, "u1", b["id"], {"is_default": True}
        )["provider_key"]
        self.assertIs(updated_b["is_default"], True)
        self.assertEqual(
            json.loads(self.user_row("u1")["settings"])[billing.DEFAULT_PROVIDER_SETTING],
            b["id"],
        )
        items = billing.list_provider_keys(self.store, "u1")["items"]
        self.assertEqual([i["id"] for i in items], [b["id"], a["id"]])
        self.assertIs(items[0]["is_default"], True)
        self.assertIs(items[1]["is_default"], False)

        # 新增 Key 指定 is_default=True 会抢占默认
        c = self.add_key("u1", "qwen", TEST_SECRET3, is_default=True)
        self.assertIs(c["is_default"], True)
        self.assertEqual(
            [i["id"] for i in billing.list_provider_keys(self.store, "u1")["items"]],
            [c["id"], a["id"], b["id"]],
        )

        # 对当前默认 Key 传 is_default=False：默认落到剩余第一个 active
        res = billing.update_provider_key(self.store, "u1", c["id"], {"is_default": False})["provider_key"]
        self.assertIs(res["is_default"], False)
        items = billing.list_provider_keys(self.store, "u1")["items"]
        self.assertEqual(items[0]["id"], a["id"])  # created 最早
        self.assertIs(items[0]["is_default"], True)

        # 新增不指定 is_default：保持原默认
        d = self.add_key("u1", "openai", "sk-openai-key-123456")
        self.assertIs(d["is_default"], False)
        self.assertEqual(
            json.loads(self.user_row("u1")["settings"])[billing.DEFAULT_PROVIDER_SETTING],
            a["id"],
        )

    def test_disable_default_falls_back_to_next_active(self):
        a = self.add_key("u1", "deepseek", TEST_SECRET)
        b = self.add_key("u1", "moonshot", TEST_SECRET2)
        self.assertIs(a["is_default"], True)

        disabled = billing.update_provider_key(
            self.store, "u1", a["id"], {"status": "disabled"}
        )["provider_key"]
        self.assertEqual(disabled["status"], "disabled")
        self.assertIs(disabled["is_default"], False)
        items = billing.list_provider_keys(self.store, "u1")["items"]
        self.assertEqual([i["id"] for i in items], [b["id"], a["id"]])
        self.assertIs(items[0]["is_default"], True)

        # 凭据落到 B
        cred = billing.get_provider_credential(self.store, "u1")
        self.assertEqual(cred["provider_key_id"], b["id"])
        self.assertEqual(cred["provider"], "moonshot")
        self.assertEqual(cred["api_key"], TEST_SECRET2)

        # 指定已禁用 Key → API_KEY_MISSING
        exc = self._expect_error(
            "API_KEY_MISSING",
            billing.get_provider_credential,
            self.store,
            "u1",
            a["id"],
            status=422,
        )
        self.assertEqual((exc.details or {}).get("reason"), "disabled")
        # 已禁用 Key 不能设为默认
        self._expect_error(
            "VALIDATION_FAILED",
            billing.update_provider_key,
            self.store,
            "u1",
            a["id"],
            {"is_default": True},
            status=422,
        )
        # 重新启用并设为默认
        reenabled = billing.update_provider_key(
            self.store, "u1", a["id"], {"status": "active", "is_default": True}
        )["provider_key"]
        self.assertEqual(reenabled["status"], "active")
        self.assertIs(reenabled["is_default"], True)
        self.assertEqual(
            billing.get_provider_credential(self.store, "u1")["provider_key_id"], a["id"]
        )

    def test_delete_provider_key_and_default_fallback(self):
        a = self.add_key("u1", "deepseek", TEST_SECRET)
        b = self.add_key("u1", "moonshot", TEST_SECRET2)
        c = self.add_key("u1", "qwen", TEST_SECRET3, is_default=True)
        self.assertEqual(
            json.loads(self.user_row("u1")["settings"])[billing.DEFAULT_PROVIDER_SETTING],
            c["id"],
        )

        # 删除非默认 Key：默认不变
        res_del_a = billing.delete_provider_key(self.store, "u1", a["id"])
        self.assertIs(res_del_a["ok"], True)
        self.assertEqual(res_del_a["default_provider_key_id"], c["id"])
        self.assertIsNone(self.provider_key_row(a["id"]))

        # 删除默认 Key：默认落到剩余第一个 active（b）
        res_del_c = billing.delete_provider_key(self.store, "u1", c["id"])
        self.assertEqual(res_del_c["default_provider_key_id"], b["id"])
        self.assertEqual(
            billing.get_provider_credential(self.store, "u1")["provider_key_id"], b["id"]
        )

        # 删除最后一个 Key：默认清空，凭据不可用
        res_del_b = billing.delete_provider_key(self.store, "u1", b["id"])
        self.assertEqual(res_del_b["default_provider_key_id"], "")
        settings = json.loads(self.user_row("u1")["settings"])
        self.assertNotIn(billing.DEFAULT_PROVIDER_SETTING, settings)
        exc = self._expect_error(
            "API_KEY_MISSING",
            billing.get_provider_credential,
            self.store,
            "u1",
            status=422,
        )
        self.assertEqual((exc.details or {}).get("reason"), "no_provider_key")
        self.assertEqual(billing.list_provider_keys(self.store, "u1")["items"], [])

    def test_delete_permissions_and_not_found(self):
        pk = self.add_key("u1", "deepseek", TEST_SECRET)
        self._expect_error(
            "FORBIDDEN", billing.delete_provider_key, self.store, "u2", pk["id"], status=403
        )
        self._expect_error(
            "NOT_FOUND", billing.delete_provider_key, self.store, "u1", "pk_missing", status=404
        )
        self._expect_error(
            "NOT_FOUND", billing.delete_provider_key, self.store, "u_missing", pk["id"], status=404
        )
        self.assertIsNotNone(self.provider_key_row(pk["id"]))
        self.assertIs(billing.delete_provider_key(self.store, "u1", pk["id"])["ok"], True)
        self.assertIsNone(self.provider_key_row(pk["id"]))

    def test_get_provider_credential_default_explicit_and_last_used(self):
        a = self.add_key("u1", "deepseek", TEST_SECRET)
        b = self.add_key("u1", "moonshot", TEST_SECRET2)
        self.assertIsNone(self.provider_key_row(a["id"])["last_used_at"])

        cred = billing.get_provider_credential(self.store, "u1")
        self.assertEqual(cred["provider"], "deepseek")
        self.assertEqual(cred["base_url"], "https://api.deepseek.com/v1")
        self.assertEqual(cred["model"], "deepseek-chat")
        self.assertEqual(cred["api_key"], TEST_SECRET)
        self.assertEqual(cred["provider_key_id"], a["id"])
        self.assertEqual(cred["source"], "byok")
        self.assertIs(cred["billing"], False)
        self.assertEqual(cred["label"], "DeepSeek")
        self.assertEqual(cred["key_hint"], secure.mask_secret(TEST_SECRET))
        self.assertIsNotNone(self.provider_key_row(a["id"])["last_used_at"])
        self.assertIsNone(self.provider_key_row(b["id"])["last_used_at"])

        cred_b = billing.get_provider_credential(self.store, "u1", b["id"])
        self.assertEqual(cred_b["provider"], "moonshot")
        self.assertEqual(cred_b["base_url"], "https://api.moonshot.cn/v1")
        self.assertEqual(cred_b["model"], "moonshot-v1-8k")
        self.assertEqual(cred_b["api_key"], TEST_SECRET2)
        self.assertEqual(cred_b["provider_key_id"], b["id"])
        self.assertIsNotNone(self.provider_key_row(b["id"])["last_used_at"])

        # 显式 key_id 传空串/None 等价于默认
        self.assertEqual(billing.get_provider_credential(self.store, "u1", "")["provider_key_id"], a["id"])
        self.assertEqual(billing.get_provider_credential(self.store, "u1", None)["provider_key_id"], a["id"])

        # 不存在 / 他人 Key → API_KEY_MISSING
        exc = self._expect_error(
            "API_KEY_MISSING", billing.get_provider_credential, self.store, "u1", "pk_nope", status=422
        )
        self.assertEqual((exc.details or {}).get("reason"), "not_found")
        self._expect_error(
            "API_KEY_MISSING", billing.get_provider_credential, self.store, "u2", a["id"], status=422
        )
        # 无 Key 用户
        exc2 = self._expect_error(
            "API_KEY_MISSING", billing.get_provider_credential, self.store, "u2", status=422
        )
        self.assertEqual((exc2.details or {}).get("reason"), "no_provider_key")
        self.assertNotIn(TEST_SECRET, exc2.message)
        self.assertNotIn(TEST_SECRET, json.dumps(exc2.to_dict() or {}, ensure_ascii=False))
        self._expect_error("NOT_FOUND", billing.get_provider_credential, self.store, "u_ghost", status=404)

    def test_get_provider_credential_disabled_only_key(self):
        pk = self.add_key("u1", "deepseek", TEST_SECRET)
        billing.update_provider_key(self.store, "u1", pk["id"], {"status": "disabled"})
        exc = self._expect_error(
            "API_KEY_MISSING", billing.get_provider_credential, self.store, "u1", status=422
        )
        self.assertEqual((exc.details or {}).get("reason"), "no_provider_key")
        self._expect_error(
            "API_KEY_MISSING", billing.get_provider_credential, self.store, "u1", pk["id"], status=422
        )

    def test_get_provider_credential_custom_row(self):
        pk = self.add_key(
            "u1", "custom", TEST_SECRET, base_url="http://127.0.0.1:11434/v1", model="llama3"
        )
        cred = billing.get_provider_credential(self.store, "u1", pk["id"])
        self.assertEqual(cred["provider"], "custom")
        self.assertEqual(cred["base_url"], "http://127.0.0.1:11434/v1")
        self.assertEqual(cred["model"], "llama3")
        self.assertEqual(cred["api_key"], TEST_SECRET)
        self.assertEqual(cred["source"], "byok")

    def test_provider_keys_isolated_between_users(self):
        a = self.add_key("u1", "deepseek", TEST_SECRET)
        b = self.add_key("u2", "openai", "sk-openai-u2-key-123456")
        self.assertIs(a["is_default"], True)
        self.assertIs(b["is_default"], True)  # 各自独立默认
        self.assertEqual(
            [i["id"] for i in billing.list_provider_keys(self.store, "u1")["items"]], [a["id"]]
        )
        self.assertEqual(
            [i["id"] for i in billing.list_provider_keys(self.store, "u2")["items"]], [b["id"]]
        )
        cred1 = billing.get_provider_credential(self.store, "u1")
        cred2 = billing.get_provider_credential(self.store, "u2")
        self.assertEqual(cred1["api_key"], TEST_SECRET)
        self.assertEqual(cred2["api_key"], "sk-openai-u2-key-123456")
        self._expect_error("API_KEY_MISSING", billing.get_provider_credential, self.store, "u1", b["id"], status=422)
        # u1 的列表不暴露 u2 的 hint / 密文
        blob = json.dumps(billing.list_provider_keys(self.store, "u1"), ensure_ascii=False)
        self.assertNotIn("sk-openai-u2-key-123456", blob)
        self.assertNotIn(self.provider_key_row(b["id"])["secret_enc"], blob)
        self._expect_error(
            "NOT_FOUND", billing.list_provider_keys, self.store, "u_ghost", status=404
        )

    def test_provider_key_limit(self):
        for i in range(billing.PROVIDER_KEY_LIMIT):
            self.add_key("u1", "deepseek", f"sk-limit-key-{i:04d}")
        exc = self._expect_error(
            "PROVIDER_KEY_LIMIT",
            billing.add_provider_key,
            self.store,
            "u1",
            {"provider": "deepseek", "api_key": "sk-overflow-key-9999"},
            status=422,
        )
        self.assertEqual((exc.details or {}).get("limit"), 8)
        self.assertEqual(self.count_rows("provider_keys", "user_id = ?", ("u1",)), 8)
        first = billing.list_provider_keys(self.store, "u1")["items"][0]
        billing.delete_provider_key(self.store, "u1", first["id"])
        extra = self.add_key("u1", "openai", "sk-overflow-key-9999")
        self.assertEqual(self.count_rows("provider_keys", "user_id = ?", ("u1",)), 8)
        self.assertIs(extra["is_default"], False)  # 删除原默认后，默认落到剩余最早创建的 Key


# ===========================================================================
# 6. AI 设置
# ===========================================================================


class AiSettingsTests(_Base):
    def test_defaults_deterministic(self):
        settings = billing.get_ai_settings(self.store, "u1")
        self.assertEqual(settings["ai_mode"], "deterministic")
        self.assertEqual(settings["mode"], "deterministic")
        self.assertEqual(settings["provider_key_id"], "")
        self.assertIs(settings["provider_key_ready"], False)
        self.assertEqual(settings["provider_keys_count"], 0)
        self.assertIs(settings["platform_available"], False)
        self.assertIsNone(settings["default_credential"])
        self.assertEqual(settings["credit_balance"], 0)
        self.assertTrue(settings["note"])
        modes = {m["key"]: m for m in settings["generation_modes"]}
        self.assertEqual(set(modes.keys()), {"deterministic", "demo", "byok", "platform"})
        self.assertIs(modes["deterministic"]["available"], True)
        self.assertIs(modes["demo"]["available"], True)
        self.assertIs(modes["byok"]["available"], False)
        self.assertIs(modes["platform"]["available"], False)

    def test_get_ai_settings_unknown_user(self):
        self._expect_error("NOT_FOUND", billing.get_ai_settings, self.store, "u_ghost", status=404)
        self._expect_error("UNAUTHENTICATED", billing.get_ai_settings, self.store, None, status=401)

    def test_set_demo_mode_and_preserve_other_settings(self):
        self.insert_user(
            "u_settings",
            email="settings@test.local",
            settings={"theme": "dark", "locale": "zh-CN", "nested": {"a": 1}},
        )
        result = billing.set_ai_settings(self.store, "u_settings", {"ai_mode": "demo"})
        self.assertEqual(result["ai_mode"], "demo")
        self.assertEqual(result["mode"], "demo")
        raw = json.loads(self.user_row("u_settings")["settings"])
        self.assertEqual(raw["theme"], "dark")
        self.assertEqual(raw["locale"], "zh-CN")
        self.assertEqual(raw["nested"], {"a": 1})
        self.assertEqual(raw["ai_mode"], "demo")
        self.assertEqual(raw["mode"], "demo")
        self.assertEqual(raw["provider_key_id"], "")

        got = billing.get_ai_settings(self.store, "u_settings")
        self.assertEqual(got["ai_mode"], "demo")
        self.assertEqual(got["mode"], "demo")
        cred = got["default_credential"]
        self.assertEqual(cred["source"], "demo")
        self.assertIs(cred["billing"], False)
        self.assertIs(cred["has_api_key"], False)
        self.assertIs(cred["demo"], True)
        self.assertNotIn("api_key", cred)

    def test_set_mode_alias_and_validation(self):
        self.assertEqual(
            billing.set_ai_settings(self.store, "u1", {"mode": "demo"})["ai_mode"],
            "demo",
        )
        self.assertEqual(
            billing.get_ai_settings(self.store, "u1")["ai_mode"], "demo"
        )
        for bad in ("gpt", "auto", "", "  ", 123, None):
            with self.subTest(bad=bad):
                self._expect_error(
                    "VALIDATION_FAILED",
                    billing.set_ai_settings,
                    self.store,
                    "u1",
                    {"ai_mode": bad},
                    status=422,
                )
        self._expect_error(
            "VALIDATION_FAILED", billing.set_ai_settings, self.store, "u1", ["bad"], status=422
        )
        self._expect_error(
            "VALIDATION_FAILED",
            billing.set_ai_settings,
            self.store,
            "u1",
            {"provider_key_id": 123},
            status=422,
        )
        # 失败后原模式保持不变
        self.assertEqual(billing.get_ai_settings(self.store, "u1")["ai_mode"], "demo")
        # 只改 provider_key_id 不传 mode：沿用当前模式
        res = billing.set_ai_settings(self.store, "u1", {"provider_key_id": ""})
        self.assertEqual(res["ai_mode"], "demo")

    def test_set_byok_requires_available_key(self):
        exc = self._expect_error(
            "PROVIDER_KEY_REQUIRED",
            billing.set_ai_settings,
            self.store,
            "u1",
            {"ai_mode": "byok"},
            status=422,
        )
        self.assertIn("模型 Key", exc.message)
        self.assertEqual(billing.get_ai_settings(self.store, "u1")["ai_mode"], "deterministic")

        a = self.add_key("u1", "deepseek", TEST_SECRET)
        # 不传 provider_key_id：自动落到默认/第一个
        res = billing.set_ai_settings(self.store, "u1", {"ai_mode": "byok"})
        self.assertEqual(res["ai_mode"], "byok")
        self.assertEqual(res["provider_key_id"], a["id"])
        self.assertIs(res["provider_key_ready"], True)
        cert = res["default_credential"]
        self.assertEqual(cert["source"], "byok")
        self.assertEqual(cert["provider"], "deepseek")
        self.assertEqual(cert["model"], "deepseek-chat")
        self.assertEqual(cert["base_url"], "https://api.deepseek.com/v1")
        self.assertEqual(cert["provider_key_id"], a["id"])
        self.assertIs(cert["has_api_key"], True)
        self.assertIs(cert["billing"], False)
        self.assertNotIn("api_key", cert)
        self.assertNotIn(TEST_SECRET, json.dumps(res, ensure_ascii=False))

        raw = json.loads(self.user_row("u1")["settings"])
        self.assertEqual(raw["ai_mode"], "byok")
        self.assertEqual(raw["mode"], "byok")
        self.assertEqual(raw["provider_key_id"], a["id"])

    def test_set_byok_explicit_key_and_invalid_key(self):
        a = self.add_key("u1", "deepseek", TEST_SECRET)
        b = self.add_key("u1", "moonshot", TEST_SECRET2)
        u2_key = self.add_key("u2", "openai", "sk-u2-provider-key-123")
        res = billing.set_ai_settings(
            self.store, "u1", {"ai_mode": "byok", "provider_key_id": b["id"]}
        )
        self.assertEqual(res["provider_key_id"], b["id"])
        self.assertEqual(res["default_credential"]["provider"], "moonshot")
        self.assertEqual(res["default_credential"]["model"], "moonshot-v1-8k")

        for bad in ("pk_missing", u2_key["id"]):
            with self.subTest(provider_key_id=bad):
                exc = self._expect_error(
                    "PROVIDER_KEY_REQUIRED",
                    billing.set_ai_settings,
                    self.store,
                    "u1",
                    {"ai_mode": "byok", "provider_key_id": bad},
                    status=422,
                )
                self.assertEqual((exc.details or {}).get("field"), "provider_key_id")
        # 失败不改已保存设置
        self.assertEqual(
            json.loads(self.user_row("u1")["settings"])["provider_key_id"], b["id"]
        )

        # 禁用所选 Key 后：显式指定被拒；不指定则回退到默认/第一个可用 Key
        billing.update_provider_key(self.store, "u1", b["id"], {"status": "disabled"})
        exc = self._expect_error(
            "PROVIDER_KEY_REQUIRED",
            billing.set_ai_settings,
            self.store,
            "u1",
            {"ai_mode": "byok", "provider_key_id": b["id"]},
            status=422,
        )
        self.assertIn("禁用", exc.message)
        got = billing.get_ai_settings(self.store, "u1")
        self.assertEqual(got["provider_key_id"], a["id"])
        self.assertIs(got["provider_key_ready"], True)
        self.assertEqual(got["default_credential"]["provider_key_id"], a["id"])
        self.assertEqual(got["default_credential"]["provider"], "deepseek")

        res_auto = billing.set_ai_settings(self.store, "u1", {"ai_mode": "byok"})
        self.assertEqual(res_auto["provider_key_id"], a["id"])

    def test_set_byok_with_stored_invalid_key_falls_back_on_read(self):
        # 模拟 settings 里记录的 Key 被删除：读取时自动回退到默认/第一个可用 Key
        a = self.add_key("u1", "deepseek", TEST_SECRET)
        self.set_settings("u1", {"ai_mode": "byok", "provider_key_id": "pk_gone"})
        got = billing.get_ai_settings(self.store, "u1")
        self.assertEqual(got["ai_mode"], "byok")
        self.assertEqual(got["provider_key_id"], a["id"])
        self.assertIs(got["provider_key_ready"], True)
        self.assertEqual(got["default_credential"]["provider_key_id"], a["id"])

    def test_set_byok_with_no_key_and_stored_key_returns_demo_fallback_preview(self):
        self.set_settings("u1", {"ai_mode": "byok", "provider_key_id": "pk_gone"})
        got = billing.get_ai_settings(self.store, "u1")
        self.assertEqual(got["ai_mode"], "byok")
        self.assertEqual(got["provider_key_id"], "pk_gone")
        self.assertIs(got["provider_key_ready"], False)
        cred = got["default_credential"]
        self.assertEqual(cred["source"], "demo")
        self.assertEqual(cred["fallback_from"], "byok")
        self.assertTrue(cred["fallback_reason"])
        self.assertIs(cred["billing"], False)

    def test_set_platform_requires_platform_key(self):
        exc = self._expect_error(
            "API_KEY_MISSING",
            billing.set_ai_settings,
            self.store,
            "u1",
            {"ai_mode": "platform"},
            status=422,
        )
        self.assertIn("平台 AI", exc.message)
        self.assertEqual(billing.get_ai_settings(self.store, "u1")["ai_mode"], "deterministic")
        self.assertEqual(billing.get_ai_settings(self.store, "u1")["provider_key_id"], "")

        self.set_env(
            ZC_PLATFORM_LLM_API_KEY="sk-platform-secret-123456",
            ZC_PLATFORM_LLM_MODEL="deepseek-chat",
        )
        res = billing.set_ai_settings(self.store, "u1", {"ai_mode": "platform"})
        self.assertEqual(res["ai_mode"], "platform")
        self.assertIs(res["platform_available"], True)
        cred = res["default_credential"]
        self.assertEqual(cred["source"], "platform")
        self.assertEqual(cred["provider"], "deepseek")
        self.assertEqual(cred["model"], "deepseek-chat")
        self.assertEqual(cred["base_url"], "https://api.deepseek.com/v1")
        self.assertIs(cred["billing"], True)
        self.assertIs(cred["has_api_key"], True)
        self.assertNotIn("api_key", cred)
        self.assertNotIn("sk-platform-secret-123456", json.dumps(res, ensure_ascii=False))

        got = billing.get_ai_settings(self.store, "u1")
        self.assertEqual(got["ai_mode"], "platform")
        self.assertIs(got["platform_available"], True)
        self.assertEqual(got["default_credential"]["source"], "platform")
        self.assertNotIn("api_key", got["default_credential"])

    def test_platform_mode_falls_back_preview_when_env_removed(self):
        self.set_env(ZC_PLATFORM_LLM_API_KEY="sk-platform-secret-123456")
        billing.set_ai_settings(self.store, "u1", {"ai_mode": "platform"})
        self.set_env(ZC_PLATFORM_LLM_API_KEY=None)
        got = billing.get_ai_settings(self.store, "u1")
        self.assertEqual(got["ai_mode"], "platform")
        self.assertIs(got["platform_available"], False)
        cred = got["default_credential"]
        self.assertEqual(cred["source"], "demo")
        self.assertEqual(cred["fallback_from"], "platform")
        self.assertTrue(cred["fallback_reason"])
        self.assertIs(cred["billing"], False)

    def test_set_byok_keeps_other_settings_and_default_key(self):
        a = self.add_key("u1", "deepseek", TEST_SECRET)
        self.insert_user(
            "u_settings",
            email="settings@test.local",
            settings={"theme": "light", "default_provider_key_id": "keep-me"},
        )
        # 为 u_settings 添加 Key（会更新 default_provider_key_id）
        k = self.add_key("u_settings", "openai", "sk-openai-settings-123456")
        default_before = json.loads(self.user_row("u_settings")["settings"])[
            billing.DEFAULT_PROVIDER_SETTING
        ]
        self.assertEqual(default_before, k["id"])
        billing.set_ai_settings(
            self.store,
            "u_settings",
            {"ai_mode": "byok", "provider_key_id": k["id"]},
        )
        raw = json.loads(self.user_row("u_settings")["settings"])
        self.assertEqual(raw["theme"], "light")
        self.assertEqual(raw[billing.DEFAULT_PROVIDER_SETTING], k["id"])
        self.assertEqual(raw["ai_mode"], "byok")
        self.assertEqual(raw["provider_key_id"], k["id"])

        # 切到 demo 不丢 provider_key_id（便于切回 byok 沿用）
        billing.set_ai_settings(self.store, "u_settings", {"ai_mode": "demo"})
        raw2 = json.loads(self.user_row("u_settings")["settings"])
        self.assertEqual(raw2["provider_key_id"], k["id"])
        self.assertEqual(raw2["ai_mode"], "demo")
        got = billing.get_ai_settings(self.store, "u_settings")
        self.assertEqual(got["provider_key_id"], k["id"])
        self.assertIs(got["provider_key_ready"], False)
        res = billing.set_ai_settings(self.store, "u_settings", {"ai_mode": "byok"})
        self.assertEqual(res["provider_key_id"], k["id"])
        self.assertIs(res["provider_key_ready"], True)
        # 不相关用户未被影响
        self.assertEqual(billing.get_ai_settings(self.store, "u1")["ai_mode"], "deterministic")
        self.assertEqual(
            json.loads(self.user_row("u1")["settings"]).get("provider_key_id"), None
        )

    def test_set_ai_settings_user_checks(self):
        self._expect_error(
            "NOT_FOUND", billing.set_ai_settings, self.store, "u_ghost", {"ai_mode": "demo"}, status=404
        )
        self._expect_error(
            "ACCOUNT_DISABLED",
            billing.set_ai_settings,
            self.store,
            "u_disabled",
            {"ai_mode": "demo"},
            status=403,
        )

    def test_get_ai_settings_does_not_touch_last_used(self):
        pk = self.add_key("u1", "deepseek", TEST_SECRET)
        billing.set_ai_settings(self.store, "u1", {"ai_mode": "byok", "provider_key_id": pk["id"]})
        billing.get_ai_settings(self.store, "u1")
        billing.list_provider_keys(self.store, "u1")
        self.assertIsNone(self.provider_key_row(pk["id"])["last_used_at"])

    def test_get_ai_settings_platform_available_with_deterministic(self):
        self.set_env(ZC_PLATFORM_LLM_API_KEY="sk-platform-secret-123456")
        got = billing.get_ai_settings(self.store, "u1")
        self.assertEqual(got["ai_mode"], "deterministic")
        self.assertIsNone(got["default_credential"])
        self.assertIs(got["platform_available"], True)
        modes = {m["key"]: m for m in got["generation_modes"]}
        self.assertIs(modes["platform"]["available"], True)
        self.assertIs(modes["byok"]["available"], False)


# ===========================================================================
# 7. 模型网关 llm.py
# ===========================================================================


class LlmGatewayTests(_Base):
    def test_demo_mark_constant(self):
        self.assertEqual(llm.DEMO_MARK, "演示引擎 · 未调用真实模型")

    def test_providers_registry(self):
        self.assertEqual(
            set(llm.PROVIDERS.keys()),
            {"deepseek", "openai", "moonshot", "qwen", "custom"},
        )
        ds = llm.PROVIDERS["deepseek"]
        self.assertEqual(ds["default_model"], "deepseek-chat")
        self.assertEqual(ds["default_base_url"], "https://api.deepseek.com/v1")
        oa = llm.PROVIDERS["openai"]
        self.assertEqual(oa["default_model"], "gpt-4o-mini")
        self.assertEqual(oa["default_base_url"], "https://api.openai.com/v1")
        self.assertIn("moonshot", llm.PROVIDERS["moonshot"]["default_base_url"])
        self.assertEqual(llm.PROVIDERS["moonshot"]["default_model"], "moonshot-v1-8k")
        self.assertIn("dashscope", llm.PROVIDERS["qwen"]["default_base_url"])
        self.assertEqual(llm.PROVIDERS["qwen"]["default_model"], "qwen-plus")
        cu = llm.PROVIDERS["custom"]
        self.assertIs(cu["requires_base_url"], True)
        self.assertEqual(cu["default_base_url"], "")
        self.assertEqual(cu["default_model"], "")
        self.assertEqual(llm.PROVIDER_ORDER, ["deepseek", "openai", "moonshot", "qwen", "custom"])
        public = llm.providers_public()
        self.assertEqual([p["key"] for p in public], llm.PROVIDER_ORDER)
        for item in public:
            self.assertTrue(item["label"])
            self.assertIsInstance(item["models"], list)
            self.assertIn("default_base_url", item)
            self.assertIn("default_model", item)
            self.assertIn("requires_base_url", item)
            self.assertIn("doc_url", item)

    def test_demo_credential(self):
        cred = llm.demo_credential()
        self.assertEqual(cred["source"], "demo")
        self.assertEqual(cred["provider"], "demo")
        self.assertIs(cred["billing"], False)
        self.assertIs(cred["demo"], True)
        self.assertEqual(cred["api_key"], "")
        self.assertEqual(cred["model"], "demo-engine")

    def test_platform_credential_env(self):
        self.assertIsNone(llm.platform_credential())
        self.assertIs(llm.platform_available(), False)

        self.set_env(ZC_PLATFORM_LLM_API_KEY="sk-platform-secret-123456")
        cred = llm.platform_credential()
        self.assertIsNotNone(cred)
        self.assertEqual(cred["source"], "platform")
        self.assertEqual(cred["provider"], "deepseek")
        self.assertEqual(cred["base_url"], "https://api.deepseek.com/v1")
        self.assertEqual(cred["model"], "deepseek-chat")
        self.assertEqual(cred["api_key"], "sk-platform-secret-123456")
        self.assertIs(cred["billing"], True)
        self.assertIs(llm.platform_available(), True)

        # 显式覆盖 base/model/provider
        self.set_env(
            ZC_PLATFORM_LLM_BASE_URL="https://llm.example.com/v1/",
            ZC_PLATFORM_LLM_MODEL="my-model",
            ZC_PLATFORM_LLM_PROVIDER="qwen",
        )
        cred2 = llm.platform_credential()
        self.assertEqual(cred2["base_url"], "https://llm.example.com/v1")
        self.assertEqual(cred2["model"], "my-model")
        self.assertEqual(cred2["provider"], "qwen")
        self.assertIs(cred2["billing"], True)

        # 仅设置 base 时按 base 推断 provider 与默认模型
        self.set_env(
            ZC_PLATFORM_LLM_BASE_URL="https://api.openai.com/v1",
            ZC_PLATFORM_LLM_MODEL=None,
            ZC_PLATFORM_LLM_PROVIDER=None,
        )
        cred3 = llm.platform_credential()
        self.assertEqual(cred3["provider"], "openai")
        self.assertEqual(cred3["model"], "gpt-4o-mini")
        self.assertEqual(cred3["base_url"], "https://api.openai.com/v1")

    def test_platform_credential_legacy_env_compat(self):
        self.set_env(ZC_LLM_API_KEY="sk-legacy-key-123456")
        cred = llm.platform_credential()
        self.assertIsNotNone(cred)
        self.assertEqual(cred["api_key"], "sk-legacy-key-123456")
        self.assertEqual(cred["provider"], "deepseek")
        self.assertEqual(cred["base_url"], "https://api.deepseek.com/v1")
        self.assertEqual(cred["model"], "deepseek-chat")
        self.assertIs(llm.platform_available(), True)

        self.set_env(
            ZC_LLM_BASE_URL="https://api.openai.com/v1",
            ZC_LLM_MODEL="gpt-4o",
        )
        cred2 = llm.platform_credential()
        self.assertEqual(cred2["provider"], "openai")
        self.assertEqual(cred2["base_url"], "https://api.openai.com/v1")
        self.assertEqual(cred2["model"], "gpt-4o")

        # 新环境变量优先
        self.set_env(ZC_PLATFORM_LLM_API_KEY="sk-platform-wins-123456")
        self.assertEqual(llm.platform_credential()["api_key"], "sk-platform-wins-123456")

    def test_demo_chat_is_local_marked_and_free(self):
        fake = mock.Mock(side_effect=AssertionError("demo 不应发起网络请求"))
        messages = [{"role": "user", "content": "请为 A01 编写挣值分析章节，包含 CPI/SPI 说明"}]
        with mock.patch.object(llm, "_urlopen", fake):
            out = llm.chat(llm.demo_credential(), messages)
        fake.assert_not_called()
        self.assertIsInstance(out["content"], str)
        self.assertIn("演示引擎 · 未调用真实模型", out["content"])
        self.assertIn("挣值分析（EVM）", out["content"])
        self.assertIn("A01", out["content"])
        self.assertIn("CPI", out["content"])  # 用户指令摘要带入
        self.assertIs(out["billing"], False)
        self.assertEqual(out["source"], "demo")
        self.assertEqual(out["provider"], "demo")
        self.assertEqual(out["model"], "demo-engine")
        self.assertIsInstance(out["elapsed_ms"], int)
        self.assertGreaterEqual(out["elapsed_ms"], 0)
        usage = out["usage"]
        self.assertGreater(usage["prompt_tokens"], 0)
        self.assertGreater(usage["completion_tokens"], 0)
        self.assertEqual(usage["total_tokens"], usage["prompt_tokens"] + usage["completion_tokens"])

    def test_demo_chat_deterministic_and_sensitive_to_input(self):
        messages = [{"role": "user", "content": "任务：编写测试用例\n背景：V3 钱包支付"}]
        a = llm.chat(llm.demo_credential(), messages, temperature=0.9)
        b = llm.chat(llm.demo_credential(), messages, temperature=0.1)
        self.assertEqual(a["content"], b["content"])
        self.assertIn("测试与验收", a["content"])
        self.assertIn("编写测试用例", a["content"])
        other = llm.chat(
            llm.demo_credential(),
            [{"role": "user", "content": "任务：设计数据库表结构与索引"}],
        )
        self.assertIn("数据库设计", other["content"])
        self.assertIn("设计数据库表结构与索引", other["content"])
        self.assertNotEqual(a["content"], other["content"])

    def test_demo_chat_domain_detection_and_fallbacks(self):
        cases = [
            ("任务：编写数据库表结构", "数据库设计"),
            ("任务：做安全威胁与权限分析", "安全与风险"),
            ("任务：画架构图和接口清单", "架构与接口设计"),
            ("任务：设计前端页面交互", "前端交互"),
            ("任务：分析变更影响面", "变更影响"),
            ("任务：写 README 文档", "文档与交付说明"),
            ("任务：随便写点什么", "通用交付"),
            ("用户指令：请输出 CPI 分析", "挣值分析（EVM）"),
        ]
        for prompt, expected in cases:
            with self.subTest(prompt=prompt):
                out = llm.chat(llm.demo_credential(), [{"role": "user", "content": prompt}])
                self.assertIn(expected, out["content"])
                self.assertIn("演示引擎 · 未调用真实模型", out["content"])
        # 无用户消息也能给出结构（不崩溃）
        out = llm.chat(llm.demo_credential(), [{"role": "system", "content": "你是评审专家"}])
        self.assertIn("演示引擎 · 未调用真实模型", out["content"])
        # 支持直接传字符串
        out2 = llm.chat(llm.demo_credential(), "任务：测试支付幂等")
        self.assertIn("演示引擎 · 未调用真实模型", out2["content"])
        self.assertIn("测试支付幂等", out2["content"])

    def test_chat_byok_success_via_llm_urlopen(self):
        fake, calls = fake_urlopen(
            chat_ok(
                "  润色后的标题  ",
                {"prompt_tokens": 120, "completion_tokens": 80, "total_tokens": 200},
            )
        )
        messages = [
            {"role": "system", "content": "你是提示词专家"},
            {"role": "user", "content": "请润色任务描述"},
        ]
        with mock.patch.object(llm, "_urlopen", fake):
            out = llm.chat(self.byok_cred(), messages)
        self.assertEqual(out["content"], "润色后的标题")
        self.assertEqual(
            out["usage"],
            {
                "prompt_tokens": 120,
                "completion_tokens": 80,
                "total_tokens": 200,
                "cached_tokens": 0,
                "cache_miss_tokens": 120,
            },
        )
        self.assertEqual(out["provider"], "deepseek")
        self.assertEqual(out["model"], "deepseek-chat")
        self.assertEqual(out["source"], "byok")
        self.assertIs(out["billing"], False)
        self.assertIsInstance(out["elapsed_ms"], int)
        self.assertGreaterEqual(out["elapsed_ms"], 0)

        self.assertEqual(len(calls), 1)
        call = calls[0]
        self.assertEqual(call["url"], "https://api.deepseek.com/v1/chat/completions")
        self.assertEqual(call["method"], "POST")
        self.assertEqual(call["headers"]["authorization"], f"Bearer {TEST_SECRET}")
        self.assertEqual(call["headers"]["content-type"], "application/json")
        self.assertEqual(call["body"]["model"], "deepseek-chat")
        self.assertEqual(call["body"]["messages"], messages)
        self.assertEqual(call["body"]["temperature"], 0.3)
        self.assertEqual(call["body"]["max_tokens"], 2000)
        self.assertIs(call["body"]["stream"], False)
        self.assertEqual(call["timeout"], 60.0)

    def test_chat_byok_success_via_urllib_urlopen(self):
        # 验证测试既可 patch llm._urlopen，也可 patch urllib.request.urlopen
        fake, calls = fake_urlopen(
            chat_ok("OK", {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15})
        )
        with mock.patch.object(urllib.request, "urlopen", fake):
            out = llm.chat(self.byok_cred(), [{"role": "user", "content": "hi"}], temperature=0.8, max_tokens=512, timeout=5)
        self.assertEqual(out["content"], "OK")
        self.assertEqual(out["usage"]["total_tokens"], 15)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["body"]["temperature"], 0.8)
        self.assertEqual(calls[0]["body"]["max_tokens"], 512)
        self.assertEqual(calls[0]["timeout"], 5.0)

    def test_chat_custom_provider_and_base_url_normalization(self):
        cred = {
            "provider": "custom",
            "base_url": "http://127.0.0.1:11434/v1/",
            "model": "llama3",
            "api_key": "sk-custom-key-123456",
            "source": "byok",
            "billing": False,
        }
        fake, calls = fake_urlopen(chat_ok("本地模型输出"))
        with mock.patch.object(llm, "_urlopen", fake):
            out = llm.chat(cred, "hello")
        self.assertEqual(out["provider"], "custom")
        self.assertEqual(out["model"], "llama3")
        self.assertEqual(calls[0]["url"], "http://127.0.0.1:11434/v1/chat/completions")
        self.assertEqual(calls[0]["body"]["model"], "llama3")
        self.assertEqual(calls[0]["body"]["messages"], [{"role": "user", "content": "hello"}])

        # base_url 已带 /chat/completions 时不重复拼接
        cred2 = dict(cred, base_url="https://llm.example.com/v1/chat/completions")
        fake2, calls2 = fake_urlopen(chat_ok("x"))
        with mock.patch.object(llm, "_urlopen", fake2):
            llm.chat(cred2, "hi")
        self.assertEqual(calls2[0]["url"], "https://llm.example.com/v1/chat/completions")

    def test_chat_platform_credential_sets_billing_true(self):
        self.set_env(
            ZC_PLATFORM_LLM_API_KEY="sk-platform-secret-123456",
            ZC_PLATFORM_LLM_MODEL="deepseek-chat",
        )
        cred = llm.platform_credential()
        fake, calls = fake_urlopen(
            chat_ok("平台输出", {"prompt_tokens": 300, "completion_tokens": 100, "total_tokens": 400})
        )
        with mock.patch.object(llm, "_urlopen", fake):
            out = llm.chat(cred, [{"role": "user", "content": "hi"}])
        self.assertEqual(out["source"], "platform")
        self.assertIs(out["billing"], True)
        self.assertEqual(out["content"], "平台输出")
        self.assertEqual(calls[0]["headers"]["authorization"], "Bearer sk-platform-secret-123456")

    def test_chat_payload_clamps_and_defaults(self):
        fake, calls = fake_urlopen(chat_ok("x"))
        with mock.patch.object(llm, "_urlopen", fake):
            llm.chat(self.byok_cred(), [{"role": "user", "content": "hi"}], temperature=9, max_tokens=0)
        self.assertEqual(calls[0]["body"]["temperature"], 2.0)
        self.assertEqual(calls[0]["body"]["max_tokens"], 1)
        fake2, calls2 = fake_urlopen(chat_ok("x"))
        with mock.patch.object(llm, "_urlopen", fake2):
            llm.chat(self.byok_cred(), [{"role": "user", "content": "hi"}], temperature=-3, max_tokens=999999)
        self.assertEqual(calls2[0]["body"]["temperature"], 0.0)
        self.assertEqual(calls2[0]["body"]["max_tokens"], 32768)

    def test_chat_usage_variants_and_content_list(self):
        # 无 usage → 全 0
        fake, _ = fake_urlopen(chat_ok("OK"))
        with mock.patch.object(llm, "_urlopen", fake):
            out = llm.chat(self.byok_cred(), "hi")
        self.assertEqual(
            out["usage"],
            {
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
                "cached_tokens": 0,
                "cache_miss_tokens": 0,
            },
        )
        # 仅 total_tokens → 归入 completion
        fake2, _ = fake_urlopen(chat_ok("OK", {"total_tokens": 150}))
        with mock.patch.object(llm, "_urlopen", fake2):
            out2 = llm.chat(self.byok_cred(), "hi")
        self.assertEqual(
            out2["usage"],
            {
                "prompt_tokens": 0,
                "completion_tokens": 150,
                "total_tokens": 150,
                "cached_tokens": 0,
                "cache_miss_tokens": 0,
            },
        )
        # total 大于 prompt+completion 时保留 total
        fake3, _ = fake_urlopen(chat_ok("OK", {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 100}))
        with mock.patch.object(llm, "_urlopen", fake3):
            out3 = llm.chat(self.byok_cred(), "hi")
        self.assertEqual(
            out3["usage"],
            {
                "prompt_tokens": 10,
                "completion_tokens": 5,
                "total_tokens": 100,
                "cached_tokens": 0,
                "cache_miss_tokens": 10,
            },
        )
        # content 为 parts 列表
        payload = {
            "choices": [
                {"message": {"role": "assistant", "content": [{"type": "text", "text": "第一段"}, {"type": "text", "text": "第二段"}]}}
            ],
            "usage": {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3},
        }
        fake4, _ = fake_urlopen(payload)
        with mock.patch.object(llm, "_urlopen", fake4):
            out4 = llm.chat(self.byok_cred(), "hi")
        self.assertEqual(out4["content"], "第一段第二段")
        self.assertEqual(out4["usage"]["total_tokens"], 3)

    def test_chat_http_errors_mapped_without_leaking_secrets(self):
        cases = [
            (401, "LLM_AUTH_FAILED", 502),
            (403, "LLM_AUTH_FAILED", 502),
            (429, "LLM_RATE_LIMITED", 429),
            (402, "LLM_RATE_LIMITED", 429),
            (400, "LLM_UPSTREAM_ERROR", 502),
            (404, "LLM_UPSTREAM_ERROR", 502),
            (500, "LLM_UPSTREAM_ERROR", 502),
            (502, "LLM_UPSTREAM_ERROR", 502),
            (503, "LLM_UPSTREAM_ERROR", 502),
        ]
        for status_code, expected_code, expected_status in cases:
            with self.subTest(upstream=status_code):
                fake, _ = fake_urlopen(error=http_error(status_code))
                with mock.patch.object(llm, "_urlopen", fake):
                    exc = self._expect_error(
                        expected_code,
                        llm.chat,
                        self.byok_cred(),
                        [{"role": "user", "content": "hi"}],
                        status=expected_status,
                    )
                details = exc.details or {}
                self.assertEqual(details.get("upstream_status"), status_code)
                self.assertEqual(details.get("provider"), "deepseek")
                blob = json.dumps(exc.to_dict() or {}, ensure_ascii=False)
                self.assertNotIn("sk-", exc.message)
                self.assertNotIn("Bearer", exc.message)
                self.assertNotIn("sk-leak", blob)
                self.assertNotIn(TEST_SECRET, blob)
                self.assertNotIn("Authorization", json.dumps(details, ensure_ascii=False))

    def test_chat_timeout_errors(self):
        cases = [
            ("direct-timeout", TimeoutError("timed out")),
            ("socket-timeout", socket.timeout("timed out")),
            ("url-timeout", urllib.error.URLError(socket.timeout("timed out"))),
            ("url-string-timeout", urllib.error.URLError("timed out")),
        ]
        for name, error in cases:
            with self.subTest(case=name):
                fake, _ = fake_urlopen(error=error)
                with mock.patch.object(llm, "_urlopen", fake):
                    exc = self._expect_error(
                        "LLM_TIMEOUT",
                        llm.chat,
                        self.byok_cred(),
                        "hi",
                        timeout=7,
                        status=504,
                    )
                self.assertIn("超时", exc.message)
                self.assertEqual((exc.details or {}).get("timeout"), 7.0)
                self.assertNotIn(TEST_SECRET, exc.message)
                self.assertNotIn(TEST_SECRET, json.dumps(exc.to_dict() or {}, ensure_ascii=False))

    def test_chat_network_and_transport_errors(self):
        cases = [
            ("conn-refused", urllib.error.URLError(ConnectionRefusedError("refused"))),
            ("url-error", urllib.error.URLError("name resolution failed")),
            ("os-error", OSError("network unreachable")),
            ("http-exc", http.client.HTTPException("bad chunk")),
            ("value-error", ValueError("unknown url type")),
        ]
        for name, error in cases:
            with self.subTest(case=name):
                fake, _ = fake_urlopen(error=error)
                with mock.patch.object(llm, "_urlopen", fake):
                    exc = self._expect_error(
                        "LLM_UPSTREAM_ERROR",
                        llm.chat,
                        self.byok_cred(),
                        "hi",
                        status=502,
                    )
                self.assertNotIn(TEST_SECRET, exc.message)
                self.assertNotIn("sk-", exc.message)
                self.assertNotIn("sk-leak", json.dumps(exc.to_dict() or {}, ensure_ascii=False))

    def test_chat_malformed_and_empty_responses(self):
        bad_payloads = [
            ("html", b"<html>502 Bad Gateway</html>"),
            ("list", b'["not", "an", "object"]'),
            ("null", b"null"),
            ("empty-object", {}),
            ("empty-choices", {"choices": []}),
            ("choice-no-message", {"choices": [{}]}),
            ("empty-content", {"choices": [{"message": {"content": ""}}]}),
            ("blank-content", {"choices": [{"message": {"content": "   \n\t "}}]}),
            ("null-content", {"choices": [{"message": {"content": None}}]}),
        ]
        for name, payload in bad_payloads:
            with self.subTest(case=name):
                fake, _ = fake_urlopen(payload if not isinstance(payload, bytes) else None, raw=payload if isinstance(payload, bytes) else None)
                with mock.patch.object(llm, "_urlopen", fake):
                    exc = self._expect_error(
                        "LLM_UPSTREAM_ERROR",
                        llm.chat,
                        self.byok_cred(),
                        "hi",
                        status=502,
                    )
                self.assertNotIn(TEST_SECRET, exc.message)
                self.assertNotIn("sk-", exc.message)

    def test_chat_credential_and_message_validation(self):
        no_network = mock.Mock(side_effect=AssertionError("校验失败不应发起网络请求"))
        with mock.patch.object(llm, "_urlopen", no_network):
            for bad_cred in (None, "not-a-dict", 123):
                with self.subTest(cred=bad_cred):
                    self._expect_error(
                        "VALIDATION_FAILED", llm.chat, bad_cred, [{"role": "user", "content": "x"}], status=422
                    )
            for bad_messages in ([], (), None, [{"role": "tool", "content": "x"}], ["plain"], [{"content": "no-role-but-defaults-user"}, {"role": "assistant", "content": "ok"}, {"role": "user", "content": "hi"}]):
                if bad_messages and isinstance(bad_messages, list) and bad_messages[0] == {"content": "no-role-but-defaults-user"}:
                    continue  # 该用例单独验证
                with self.subTest(messages=bad_messages):
                    self._expect_error(
                        "VALIDATION_FAILED", llm.chat, self.byok_cred(), bad_messages, status=422
                    )
            # 缺 api_key → API_KEY_MISSING
            self._expect_error(
                "API_KEY_MISSING", llm.chat, self.byok_cred(api_key=""), "hi", status=422
            )
            # custom 缺 base_url / 缺 model
            self._expect_error(
                "LLM_UPSTREAM_ERROR",
                llm.chat,
                self.byok_cred(provider="custom", base_url="", model=""),
                "hi",
                status=502,
            )
            self._expect_error(
                "LLM_UPSTREAM_ERROR",
                llm.chat,
                self.byok_cred(provider="custom", base_url="http://127.0.0.1:11434/v1", model=""),
                "hi",
                status=502,
            )
            self._expect_error(
                "LLM_UPSTREAM_ERROR",
                llm.chat,
                self.byok_cred(provider="custom", base_url="not-a-url", model="m"),
                "hi",
                status=502,
            )
        no_network.assert_not_called()

    def test_chat_messages_default_role_and_parts(self):
        fake, calls = fake_urlopen(chat_ok("x"))
        messages = [
            {"content": "无 role 默认 user"},
            {"role": "user", "content": [{"type": "text", "text": "A"}, {"type": "text", "text": "B"}, "C"]},
            {"role": "ASSISTANT", "content": "历史回复"},
        ]
        with mock.patch.object(llm, "_urlopen", fake):
            llm.chat(self.byok_cred(), messages)
        sent = calls[0]["body"]["messages"]
        self.assertEqual(sent[0], {"role": "user", "content": "无 role 默认 user"})
        self.assertEqual(sent[1]["content"], "A\nB\nC")
        self.assertEqual(sent[2]["role"], "assistant")

    def test_credential_for_user_sources(self):
        # deterministic → None；demo → demo 凭据；未知来源 → 422
        self.assertIsNone(llm.credential_for_user(self.store, "u1", "deterministic"))
        self.assertIsNone(llm.credential_for_user(self.store, "u1", "none"))
        self.assertEqual(llm.credential_for_user(self.store, "u1", "demo")["source"], "demo")
        self.assertEqual(llm.credential_for_user(self.store, "u1", "demo")["billing"], False)
        self._expect_error(
            "VALIDATION_FAILED", llm.credential_for_user, self.store, "u1", "mystery", status=422
        )

        # byok：有 Key 时返回解密凭据；无 Key → PROVIDER_KEY_REQUIRED 422
        a = self.add_key("u1", "deepseek", TEST_SECRET)
        cred = llm.credential_for_user(self.store, "u1", "byok")
        self.assertEqual(cred["source"], "byok")
        self.assertEqual(cred["api_key"], TEST_SECRET)
        self.assertEqual(cred["provider_key_id"], a["id"])
        self.assertIs(cred["billing"], False)
        exc = self._expect_error(
            "PROVIDER_KEY_REQUIRED", llm.credential_for_user, self.store, "u2", "byok", status=422
        )
        self.assertEqual((exc.details or {}).get("source"), "byok")

        # platform：无 Key → PLATFORM_AI_NOT_CONFIGURED 503；有 Key → platform 凭据
        exc = self._expect_error(
            "PLATFORM_AI_NOT_CONFIGURED",
            llm.credential_for_user,
            self.store,
            "u1",
            "platform",
            status=503,
        )
        self.assertIs((exc.details or {}).get("platform_available"), False)
        self.set_env(ZC_PLATFORM_LLM_API_KEY="sk-platform-secret-123456")
        pcred = llm.credential_for_user(self.store, "u1", "platform")
        self.assertEqual(pcred["source"], "platform")
        self.assertEqual(pcred["api_key"], "sk-platform-secret-123456")
        self.assertIs(pcred["billing"], True)

    def test_credential_for_user_auto_chain(self):
        # 默认 deterministic + 无平台 Key + 无 Key → demo
        self.assertEqual(llm.credential_for_user(self.store, "u1", "auto")["source"], "demo")
        # 平台 Key 可用 → platform
        self.set_env(ZC_PLATFORM_LLM_API_KEY="sk-platform-secret-123456")
        self.assertEqual(llm.credential_for_user(self.store, "u1", "auto")["source"], "platform")
        # 用户 ai_mode=byok 且有 Key → byok 优先于 platform
        a = self.add_key("u1", "deepseek", TEST_SECRET)
        billing.set_ai_settings(self.store, "u1", {"ai_mode": "byok", "provider_key_id": a["id"]})
        auto = llm.credential_for_user(self.store, "u1", "auto")
        self.assertEqual(auto["source"], "byok")
        self.assertEqual(auto["provider_key_id"], a["id"])
        # 显式 provider_key_id 参数优先
        b = self.add_key("u1", "moonshot", TEST_SECRET2)
        auto_b = llm.credential_for_user(self.store, "u1", "auto", b["id"])
        self.assertEqual(auto_b["provider_key_id"], b["id"])
        self.assertEqual(auto_b["provider"], "moonshot")
        self.assertEqual(llm.credential_for_user(self.store, "u1", "byok", b["id"])["provider_key_id"], b["id"])
        # ai_mode=byok 但 Key 全被删 → 落到 platform（可用时）
        billing.delete_provider_key(self.store, "u1", a["id"])
        billing.delete_provider_key(self.store, "u1", b["id"])
        auto2 = llm.credential_for_user(self.store, "u1", "auto")
        self.assertEqual(auto2["source"], "platform")
        # 平台也不可用 → demo
        self.set_env(ZC_PLATFORM_LLM_API_KEY=None)
        self.assertEqual(llm.credential_for_user(self.store, "u1", "auto")["source"], "demo")

    def test_resolve_generation_credential_modes(self):
        # 默认 / deterministic / demo → None（使用本地规则引擎）
        self.assertIsNone(llm.resolve_generation_credential(self.store, "u1"))
        self.assertIsNone(llm.resolve_generation_credential(self.store, "u_ghost"))
        billing.set_ai_settings(self.store, "u1", {"ai_mode": "demo"})
        self.assertIsNone(llm.resolve_generation_credential(self.store, "u1"))
        billing.set_ai_settings(self.store, "u1", {"ai_mode": "deterministic"})
        self.assertIsNone(llm.resolve_generation_credential(self.store, "u1"))

        # byok：返回用户 Key（source=byok，billing=False）
        a = self.add_key("u1", "deepseek", TEST_SECRET)
        billing.set_ai_settings(self.store, "u1", {"ai_mode": "byok", "provider_key_id": a["id"]})
        cred = llm.resolve_generation_credential(self.store, "u1")
        self.assertIsNotNone(cred)
        self.assertEqual(cred["source"], "byok")
        self.assertEqual(cred["provider"], "deepseek")
        self.assertEqual(cred["model"], "deepseek-chat")
        self.assertEqual(cred["api_key"], TEST_SECRET)
        self.assertEqual(cred["provider_key_id"], a["id"])
        self.assertIs(cred["billing"], False)

        # byok 选中 Key 被禁用 → 自动落到其它可用 Key
        b = self.add_key("u1", "moonshot", TEST_SECRET2)
        billing.set_ai_settings(self.store, "u1", {"ai_mode": "byok", "provider_key_id": a["id"]})
        billing.update_provider_key(self.store, "u1", a["id"], {"status": "disabled"})
        cred_b = llm.resolve_generation_credential(self.store, "u1")
        self.assertEqual(cred_b["source"], "byok")
        self.assertEqual(cred_b["provider_key_id"], b["id"])
        self.assertEqual(cred_b["provider"], "moonshot")

    def test_resolve_generation_credential_byok_fallbacks_to_demo(self):
        # ai_mode=byok 但没有任何可用 Key → demo 回退并标注
        self.set_settings("u1", {"ai_mode": "byok"})
        cred = llm.resolve_generation_credential(self.store, "u1")
        self.assertIsNotNone(cred)
        self.assertEqual(cred["source"], "demo")
        self.assertIs(cred["billing"], False)
        self.assertEqual(cred["fallback_from"], "byok")
        self.assertEqual(cred["requested_source"], "byok")
        self.assertTrue(cred["fallback_reason"])
        self.assertIn("回退", cred["fallback_reason"])
        self.assertEqual(cred["api_key"], "")
        # 回退凭据可用于 demo chat，且带标注
        out = llm.chat(cred, "任务：测试回退")
        self.assertIn("演示引擎 · 未调用真实模型", out["content"])
        self.assertIs(out["billing"], False)

        # settings 指向已删除的 Key 且无其它 Key → 同样回退
        self.set_settings("u1", {"ai_mode": "byok", "provider_key_id": "pk_gone"})
        cred2 = llm.resolve_generation_credential(self.store, "u1")
        self.assertEqual(cred2["source"], "demo")
        self.assertEqual(cred2["fallback_from"], "byok")

    def test_resolve_generation_credential_platform_and_balance(self):
        # 平台未配置 → demo 回退并标注
        billing.set_ai_settings(self.store, "u1", {"ai_mode": "demo"})
        self.set_settings("u1", {"ai_mode": "platform"})
        cred = llm.resolve_generation_credential(self.store, "u1")
        self.assertEqual(cred["source"], "demo")
        self.assertEqual(cred["fallback_from"], "platform")
        self.assertTrue(cred["fallback_reason"])
        self.assertIs(cred["billing"], False)

        # 平台已配置但余额 0 → 402 INSUFFICIENT_CREDITS
        self.set_env(ZC_PLATFORM_LLM_API_KEY="sk-platform-secret-123456")
        self.set_credits("u1", 0)
        exc = self._expect_error(
            "INSUFFICIENT_CREDITS",
            llm.resolve_generation_credential,
            self.store,
            "u1",
            status=402,
        )
        details = exc.details or {}
        self.assertEqual(details.get("needed"), 1)
        self.assertEqual(details.get("balance"), 0)
        self.assertEqual(details.get("source"), "platform")

        # 充值后返回平台凭据（billing=True）
        self.set_credits("u1", 1)
        cred2 = llm.resolve_generation_credential(self.store, "u1")
        self.assertEqual(cred2["source"], "platform")
        self.assertIs(cred2["billing"], True)
        self.assertEqual(cred2["api_key"], "sk-platform-secret-123456")
        self.assertEqual(cred2["provider"], "deepseek")
        self.assertEqual(cred2["model"], "deepseek-chat")
        self.assertEqual(cred2["base_url"], "https://api.deepseek.com/v1")

        # 平台可用但用户明确选 demo/deterministic 时仍为 None
        billing.set_ai_settings(self.store, "u1", {"ai_mode": "demo"})
        self.assertIsNone(llm.resolve_generation_credential(self.store, "u1"))
        billing.set_ai_settings(self.store, "u1", {"ai_mode": "platform"})
        self.assertEqual(llm.resolve_generation_credential(self.store, "u1")["source"], "platform")


# ===========================================================================
# 8. 管理端
# ===========================================================================


class AdminTests(_Base):
    def test_admin_orders_listing_filters_and_revenue(self):
        o1 = self.make_order("u1", "p_start")
        self.pay(o1["id"])
        o2 = self.make_order("u1", "p_pro")
        self.pay(o2["id"])
        o3 = self.make_order("u2", "p_studio")
        self.pay(o3["id"])
        o4 = self.make_order("u1", "p_team")  # pending
        o5 = self.make_order("u1", "p_start")
        billing.cancel_order(self.store, o5["id"], "u1")
        o6 = self.make_order("u2", "p_start")
        with self.store._conn:
            self.store._conn.execute(
                "UPDATE orders SET expires_at = ? WHERE id = ?",
                ("2020-01-01T00:00:00+08:00", o6["id"]),
            )

        data = billing.admin_orders(self.store)
        self.assertEqual(data["total"], 6)
        self.assertEqual(data["revenue_cents"], 9000)  # 10 + 30 + 50 元
        self.assertEqual(data["revenue_yuan"], 90.0)
        self.assertEqual(data["revenue_cents_total"], 9000)
        self.assertEqual(data["revenue_yuan_total"], 90.0)
        ids = [it["id"] for it in data["items"]]
        self.assertEqual(len(ids), 6)
        self.assertEqual(set(ids), {o1["id"], o2["id"], o3["id"], o4["id"], o5["id"], o6["id"]})
        by_id = {it["id"]: it for it in data["items"]}
        self.assertEqual(by_id[o1["id"]]["user"]["id"], "u1")
        self.assertEqual(by_id[o1["id"]]["user"]["name"], "用户一")
        self.assertEqual(by_id[o1["id"]]["user"]["email"], "u1@test.local")
        self.assertEqual(by_id[o3["id"]]["user"]["id"], "u2")
        self.assertEqual(by_id[o6["id"]]["status"], "expired")
        self.assertEqual(self.order_row(o6["id"])["status"], "expired")

        paid = billing.admin_orders(self.store, "paid")
        self.assertEqual(paid["total"], 3)
        self.assertEqual({it["id"] for it in paid["items"]}, {o1["id"], o2["id"], o3["id"]})
        self.assertEqual(paid["revenue_cents"], 9000)
        pending = billing.admin_orders(self.store, "pending")
        self.assertEqual([it["id"] for it in pending["items"]], [o4["id"]])
        self.assertEqual(pending["revenue_cents"], 0)
        self.assertEqual(pending["revenue_cents_total"], 9000)
        self.assertEqual(pending["revenue_yuan"], 0.0)
        self.assertEqual(pending["revenue_yuan_total"], 90.0)
        cancelled = billing.admin_orders(self.store, "cancelled")
        self.assertEqual([it["id"] for it in cancelled["items"]], [o5["id"]])
        expired = billing.admin_orders(self.store, "expired")
        self.assertEqual([it["id"] for it in expired["items"]], [o6["id"]])
        self.assertEqual(billing.admin_orders(self.store, "all")["total"], 6)
        self.assertEqual(billing.admin_orders(self.store, None)["total"], 6)
        self._expect_error(
            "VALIDATION_FAILED", billing.admin_orders, self.store, "weird", status=422
        )

    def test_admin_orders_includes_unknown_user_gracefully(self):
        # 直接插入一个不存在用户的订单（历史脏数据），管理端仍能展示
        with self.store._conn:
            self.store._conn.execute(
                "INSERT INTO orders (id, user_id, package_id, title, amount_cents, credits, method, status, created_at, expires_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    "ord_orphan",
                    "u_removed",
                    "p_start",
                    "孤立订单",
                    1000,
                    1000,
                    "wechat",
                    "pending",
                    "2026-01-01T00:00:00+08:00",
                    "2099-01-01T00:00:00+08:00",
                ),
            )
        data = billing.admin_orders(self.store)
        self.assertEqual(data["total"], 1)
        item = data["items"][0]
        self.assertEqual(item["id"], "ord_orphan")
        self.assertEqual(item["user"]["id"], "u_removed")
        self.assertTrue(item["user"]["name"])
        self.assertEqual(item["status"], "pending")

    def test_admin_stats(self):
        # 3 笔已支付：u1 10+30 元；u2 50 元；1 笔 pending；1 笔 cancelled；1 笔 expired
        o1 = self.make_order("u1", "p_start")
        self.pay(o1["id"])
        o2 = self.make_order("u1", "p_pro")
        self.pay(o2["id"])
        o3 = self.make_order("u2", "p_studio")
        self.pay(o3["id"])
        o4 = self.make_order("u1", "p_team")
        o5 = self.make_order("u1", "p_start")
        billing.cancel_order(self.store, o5["id"], "u1")
        o6 = self.make_order("u2", "p_start")
        with self.store._conn:
            self.store._conn.execute(
                "UPDATE orders SET expires_at = ? WHERE id = ?",
                ("2020-01-01T00:00:00+08:00", o6["id"]),
            )

        stats = billing.admin_stats(self.store)
        self.assertEqual(stats["orders"], 6)
        self.assertEqual(stats["orders_total"], 6)
        self.assertEqual(stats["orders_paid"], 3)
        self.assertEqual(stats["paid_orders"], 3)
        self.assertEqual(stats["orders_pending"], 1)
        self.assertEqual(stats["orders_cancelled"], 1)
        self.assertEqual(stats["orders_expired"], 1)
        self.assertEqual(stats["revenue_cents"], 9000)
        self.assertEqual(stats["revenue_yuan"], 90.0)
        self.assertEqual(stats["credits_sold"], 1000 + 3200 + 5500)  # 9700
        self.assertEqual(stats["credits_outstanding"], 100 + 4200 + 5500)  # 9800
        self.assertEqual(stats["users"], 4)
        self.assertEqual(stats["users_total"], 4)
        self.assertEqual(stats["active_users"], 3)
        self.assertEqual(stats["projects"], 0)
        self.assertEqual(stats["showcases"], 0)
        self.assertEqual(stats["published_showcases"], 0)
        self.assertEqual(stats["executions"], 0)
        self.assertEqual(stats["api_keys_active"], 0)
        self.assertEqual(stats["provider_keys_active"], 0)
        self.assertEqual(len(stats["recent_orders"]), 5)
        for item in stats["recent_orders"]:
            self.assertIn("user", item)
            self.assertIn("id", item)
        # 过期订单已落库
        self.assertEqual(self.order_row(o6["id"])["status"], "expired")
        self.assertEqual(self.order_row(o4["id"])["status"], "pending")

    def test_admin_stats_with_keys_and_usage_and_empty(self):
        fresh = billing.admin_stats(self.store)
        self.assertEqual(fresh["orders"], 0)
        self.assertEqual(fresh["orders_paid"], 0)
        self.assertEqual(fresh["orders_pending"], 0)
        self.assertEqual(fresh["revenue_yuan"], 0.0)
        self.assertEqual(fresh["credits_sold"], 0)
        self.assertEqual(fresh["recent_orders"], [])
        self.assertEqual(fresh["credits_outstanding"], 100)  # u_admin 初始 100

        billing.create_api_key(self.store, "u1", "K", ["read"])
        k2 = billing.create_api_key(self.store, "u1", "K2", ["read"])
        billing.revoke_api_key(self.store, "u1", k2["key"]["id"])
        self.add_key("u1", "deepseek", TEST_SECRET)
        pk2 = self.add_key("u1", "openai", "sk-openai-key-123456")
        billing.update_provider_key(self.store, "u1", pk2["id"], {"status": "disabled"})
        stats = billing.admin_stats(self.store)
        self.assertEqual(stats["api_keys_active"], 1)
        self.assertEqual(stats["provider_keys_active"], 1)

    def test_stats_after_usage_does_not_change_revenue(self):
        o = self.make_order("u1", "p_start")
        self.pay(o["id"])
        self.set_credits("u1", 999)  # 模拟用户消费后余额变化
        stats = billing.admin_stats(self.store)
        self.assertEqual(stats["revenue_yuan"], 10.0)
        self.assertEqual(stats["credits_sold"], 1000)
        self.assertEqual(stats["credits_outstanding"], 999 + 100)


# ===========================================================================
# 9. 跨模块串联（钱包 → BYOK/平台 → chat → 扣费）
# ===========================================================================


class IntegrationFlowTests(_Base):
    def test_byok_end_to_end_with_charge_and_idempotency(self):
        pk = self.add_key("u1", "deepseek", TEST_SECRET)
        billing.set_ai_settings(self.store, "u1", {"ai_mode": "byok", "provider_key_id": pk["id"]})

        order = self.make_order("u1", "p_pro", "wechat")
        paid = self.pay(order["id"])
        self.assertEqual(paid["balance"], 3200)

        cred = llm.resolve_generation_credential(self.store, "u1")
        self.assertEqual(cred["source"], "byok")
        self.assertEqual(cred["api_key"], TEST_SECRET)

        fake, calls = fake_urlopen(
            chat_ok(
                "润色结果",
                {"prompt_tokens": 400, "completion_tokens": 200, "total_tokens": 600},
            )
        )
        with mock.patch.object(llm, "_urlopen", fake):
            out = llm.chat(cred, [{"role": "user", "content": "请润色"}])
        self.assertEqual(out["content"], "润色结果")
        self.assertIs(out["billing"], False)
        # BYOK 不扣费：即使用户余额扣到 0 也能调用
        self.set_credits("u1", 0)
        fake2, _ = fake_urlopen(chat_ok("再润色"))
        with mock.patch.object(llm, "_urlopen", fake2):
            out2 = llm.chat(cred, [{"role": "user", "content": "再来"}])
        self.assertEqual(out2["content"], "再润色")

    def test_platform_end_to_end_billing_and_insufficient_credits(self):
        self.set_env(ZC_PLATFORM_LLM_API_KEY="sk-platform-secret-123456")
        billing.set_ai_settings(self.store, "u1", {"ai_mode": "platform"})
        self.set_credits("u1", 10)

        cred = llm.resolve_generation_credential(self.store, "u1")
        self.assertEqual(cred["source"], "platform")
        self.assertIs(cred["billing"], True)

        fake, calls = fake_urlopen(
            chat_ok(
                "平台模型输出",
                {"prompt_tokens": 2000, "completion_tokens": 500, "total_tokens": 2500},
            )
        )
        with mock.patch.object(llm, "_urlopen", fake):
            out = llm.chat(cred, [{"role": "user", "content": "生成章节"}])
        self.assertEqual(out["content"], "平台模型输出")
        self.assertIs(out["billing"], True)
        self.assertEqual(calls[0]["headers"]["authorization"], "Bearer sk-platform-secret-123456")

        credits = billing.credit_usage_for_tokens(out["usage"])
        self.assertEqual(credits, 3)  # (2000 + 1000)/1000 = 3
        charge = billing.charge_usage(
            self.store, "u1", credits, "A01 · 章节生成", "run", "run_flow_1"
        )
        self.assertEqual(charge["charged"], 3)
        self.assertEqual(charge["balance"], 7)
        # 同一 run 重复回放：幂等
        again = billing.charge_usage(
            self.store, "u1", credits, "A01 · 章节生成", "run", "run_flow_1"
        )
        self.assertIs(again["duplicate"], True)
        self.assertEqual(self.user_credits("u1"), 7)

        # 余额不足：余额 2，需 3 → 402；allow_partial → 扣到 0
        self.set_credits("u1", 2)
        exc = self._expect_error(
            "INSUFFICIENT_CREDITS",
            billing.charge_usage,
            self.store,
            "u1",
            3,
            "A02 · 章节生成",
            "run",
            "run_flow_2",
            status=402,
        )
        self.assertEqual((exc.details or {}).get("needed"), 3)
        self.assertEqual((exc.details or {}).get("balance"), 2)
        partial = billing.charge_usage(
            self.store, "u1", 3, "A02 · 章节生成", "run", "run_flow_2", allow_partial=True
        )
        self.assertIs(partial["partial"], True)
        self.assertEqual(self.user_credits("u1"), 0)

        # 余额 0 时平台生成前置检查返回 402（供 orchestrator 回退规则引擎）
        self._expect_error(
            "INSUFFICIENT_CREDITS",
            llm.resolve_generation_credential,
            self.store,
            "u1",
            status=402,
        )
        wallet = billing.wallet(self.store, "u1")
        self.assertEqual(wallet["balance"], 0)
        self.assertEqual(wallet["totals"]["total_spent"], 5)  # 3 + 2
        self.assertEqual(wallet["totals"]["total_recharged"], 0)  # 本用例余额由 SQL 直接注入
        self.assertEqual(wallet["totals"]["orders_paid"], 0)
        self.assertEqual(wallet["totals"]["total_bonus"], 0)

    def test_deterministic_and_demo_modes_never_call_network(self):
        self.set_env(ZC_PLATFORM_LLM_API_KEY="sk-platform-secret-123456")
        # deterministic：resolve → None，不生成凭据、不发请求
        self.assertIsNone(llm.resolve_generation_credential(self.store, "u1"))
        # demo：resolve → None（流水线走规则引擎），但 demo_credential 可直接 chat
        billing.set_ai_settings(self.store, "u1", {"ai_mode": "demo"})
        self.assertIsNone(llm.resolve_generation_credential(self.store, "u1"))
        settings = billing.get_ai_settings(self.store, "u1")
        self.assertEqual(settings["default_credential"]["source"], "demo")
        fake = mock.Mock(side_effect=AssertionError("demo 不应联网"))
        with mock.patch.object(llm, "_urlopen", fake):
            out = llm.chat(llm.demo_credential(), "任务：演示模式生成")
        fake.assert_not_called()
        self.assertIn("演示引擎 · 未调用真实模型", out["content"])
        self.assertIs(out["billing"], False)

    def test_full_user_journey_wallet_keys_and_admin(self):
        # 下单 → 沙箱支付 → 钱包 → 加 Key → BYOK → 平台/演示切换 → 管理端对账
        order = self.make_order("u1", "p_team", "alipay")
        self.assertEqual(order["credits"], 11500)
        res = self.pay(order["id"])
        self.assertEqual(res["balance"], 11500)
        self.assertEqual(res["transaction"]["amount"], 11500)

        wallet = billing.wallet(self.store, "u1")
        self.assertEqual(wallet["balance"], 11500)
        self.assertEqual(wallet["totals"]["total_recharged"], 11500)
        self.assertEqual(wallet["totals"]["total_bonus"], 1500)
        self.assertEqual(wallet["totals"]["total_recharged_yuan"], 100.0)

        pk = self.add_key("u1", "qwen", "sk-qwen-key-123456")
        self.assertEqual(pk["base_url"], "https://dashscope.aliyuncs.com/compatible-mode/v1")
        self.assertEqual(pk["model"], "qwen-plus")
        billing.set_ai_settings(self.store, "u1", {"ai_mode": "byok", "provider_key_id": pk["id"]})
        cred = llm.resolve_generation_credential(self.store, "u1")
        self.assertEqual(cred["provider"], "qwen")
        self.assertEqual(cred["model"], "qwen-plus")
        fake, calls = fake_urlopen(chat_ok("Qwen 输出", {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150}))
        with mock.patch.object(llm, "_urlopen", fake):
            out = llm.chat(cred, [{"role": "user", "content": "你好"}])
        self.assertEqual(calls[0]["url"], "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions")
        self.assertEqual(out["content"], "Qwen 输出")

        key = billing.create_api_key(self.store, "u1", "自动化脚本", ["read", "run"])
        authed = billing.authenticate_api_key(self.store, key["secret"])
        self.assertEqual(authed["auth_via"], "api_key")
        self.assertEqual(authed["scopes"], ["read", "run"])
        self.assertEqual(authed["credits"], 11500)

        admin_data = billing.admin_orders(self.store, "paid")
        self.assertEqual(admin_data["total"], 1)
        self.assertEqual(admin_data["revenue_yuan"], 100.0)
        stats = billing.admin_stats(self.store)
        self.assertEqual(stats["orders_paid"], 1)
        self.assertEqual(stats["revenue_yuan"], 100.0)
        self.assertEqual(stats["credits_sold"], 11500)
        self.assertEqual(stats["api_keys_active"], 1)
        self.assertEqual(stats["provider_keys_active"], 1)


if __name__ == "__main__":
    unittest.main()
