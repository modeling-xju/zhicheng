"""V3 认证与账号模块单元测试（app/auth.py，对应 docs/API-V3.md §1 / §7 / §4.6）。

运行：
    python -m unittest tests.test_v3_auth -v

设计约束：
- 每个用例使用独立临时目录中的真实 ``Store``（SQLite），互不影响，不触碰 data/ 与旧测试；
- 不联网：真实 OAuth 路径通过 monkeypatch ``app.auth._oauth_fetch_profile`` 或
  ``urllib.request.urlopen`` 注入假响应；
- 时间场景直接回拨数据库中的 ``created_at`` / ``expires_at`` / ``last_seen_at``，
  不依赖 sleep，也不改全局时钟；
- 不 import ``app.server`` / ``app.seed`` / ``app.billing``（并行开发），只用
  ``app.auth`` / ``app.secure`` / ``app.qr`` / ``app.store`` / ``app.errors`` 与标准库。
"""

import json
import logging
import os
import tempfile
import unittest
import urllib.error
import urllib.parse
from datetime import datetime, timedelta
from io import BytesIO
from unittest import mock

from app import auth, qr, secure
from app.errors import ApiError
from app.store import Store

# 影响认证行为的全部环境变量：每个用例前清空、用例后还原，避免宿主环境影响结果。
ENV_KEYS = (
    "ZC_AUTH_SANDBOX",
    "ZC_SANDBOX",
    "ZC_ENV",
    "ZC_APP_ENV",
    "ZC_WECHAT_APPID",
    "ZC_WECHAT_SECRET",
    "ZC_WECHAT_APPSECRET",
    "ZC_QQ_APPID",
    "ZC_QQ_SECRET",
    "ZC_QQ_APPKEY",
    "ZC_OAUTH_REDIRECT_BASE",
    "ZC_PUBLIC_BASE_URL",
    "ZC_BASE_URL",
)

DEFAULT_AVATAR_COLOR = "#C4472D"


def _iso_shift(seconds: int) -> str:
    """相对当前时刻偏移若干秒的 ISO 时间串（与 store.now_iso 同为本地时区）。"""
    return (datetime.now().astimezone() + timedelta(seconds=seconds)).isoformat(timespec="seconds")


class _Resp:
    """urllib.request.urlopen 的假响应（支持 with 与 read）。"""

    def __init__(self, body):
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self._body = body
        self.status = 200

    def read(self, *_args):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _ListHandler(logging.Handler):
    """收集日志文本用于敏感信息泄露断言。"""

    def __init__(self):
        super().__init__()
        self.records: list[str] = []

    def emit(self, record):
        self.records.append(self.format(record))


class AuthTestBase(unittest.TestCase):
    """公共基类：临时 Store + 环境隔离 + 断言/造数辅助。"""

    def setUp(self) -> None:
        self._env_backup = {key: os.environ.get(key) for key in ENV_KEYS}
        for key in ENV_KEYS:
            os.environ.pop(key, None)
        self.tmpdir = tempfile.TemporaryDirectory(prefix="zc_v3_auth_")
        self.db_path = os.path.join(self.tmpdir.name, "auth.db")
        self.store = Store(self.db_path)

    def tearDown(self) -> None:
        try:
            self.store.close()
        finally:
            self.tmpdir.cleanup()
            for key, value in self._env_backup.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    # ------------------------------------------------------------------ DB 辅助
    def _sql(self, sql, params=()):
        with self.store._lock:
            cur = self.store._conn.execute(sql, params)
            self.store._conn.commit()
        return cur

    def _one(self, sql, params=()):
        with self.store._lock:
            row = self.store._conn.execute(sql, params).fetchone()
        return dict(row) if row is not None else None

    def _all(self, sql, params=()):
        with self.store._lock:
            rows = self.store._conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def _count(self, sql, params=()):
        rows = self._all(sql, params)
        if not rows:
            return 0
        return int(next(iter(rows[0].values())) or 0)

    # ------------------------------------------------------------------ 错误辅助
    def _expect_error(self, code, status, fn, *args, **kwargs):
        with self.assertRaises(ApiError) as ctx:
            fn(*args, **kwargs)
        exc = ctx.exception
        self.assertEqual(exc.code, code, f"期望错误码 {code}，实际 {exc.code}（{exc.message}）")
        self.assertEqual(exc.status, status, f"期望 HTTP {status}，实际 {exc.status}（{exc.code}: {exc.message}）")
        return exc

    # ------------------------------------------------------------------ 造数辅助
    def _request_code(self, channel, target, purpose="register"):
        return auth.request_code(self.store, channel, target, purpose)

    def _register(self, email=None, phone=None, password="Passw0rd!", name="测试用户", **overrides):
        channel, target = ("email", email) if email is not None else ("phone", phone)
        code = self._request_code(channel, target, "register")["dev_code"]
        body = {"password": password, "code": code}
        if name is not None:
            body["name"] = name
        if email is not None:
            body["email"] = email
        if phone is not None:
            body["phone"] = phone
        body.update(overrides)
        return auth.register_user(self.store, body)

    def _login_code(self, channel, target):
        return self._request_code(channel, target, "login")["dev_code"]

    def _make_admin(self, email="admin@zhicheng.local", name="管理员", password="Admin@123456"):
        user = self._register(email=email, name=name, password=password)
        self._sql("UPDATE users SET role = 'admin' WHERE id = ?", (user["id"],))
        return auth.get_user(self.store, user["id"])

    def _backdate_code(self, target, purpose, seconds=31):
        self._sql(
            "UPDATE verification_codes SET created_at = ? WHERE target = ? AND purpose = ?",
            (_iso_shift(-seconds), target, purpose),
        )

    def _enable_real_oauth(self, provider="wechat", base="https://auth.example.test"):
        if provider == "wechat":
            os.environ["ZC_WECHAT_APPID"] = "wx_test_appid"
            os.environ["ZC_WECHAT_SECRET"] = "wx_test_secret"
        else:
            os.environ["ZC_QQ_APPID"] = "qq_test_appid"
            os.environ["ZC_QQ_SECRET"] = "qq_test_secret"
        os.environ["ZC_OAUTH_REDIRECT_BASE"] = base

    @staticmethod
    def _wrong_code(code: str) -> str:
        return "000000" if code != "000000" else "111111"


# ===========================================================================
# 验证码 / 注册
# ===========================================================================
class CodeRegisterTests(AuthTestBase):
    def test_request_code_email_returns_dev_code_and_stores_hash(self):
        with mock.patch.object(secure, "random_code", return_value="123456"):
            resp = self._request_code("email", "Alice@Example.COM", "register")
        self.assertTrue(resp["ok"])
        self.assertTrue(resp["sent"])
        self.assertEqual(resp["channel"], "email")
        self.assertEqual(resp["target_masked"], "a***e@example.com")
        self.assertEqual(resp["dev_code"], "123456")
        self.assertEqual(resp["expires_in"], auth.CODE_TTL)
        self.assertEqual(resp["delivery"], "sandbox")
        # 响应不回显完整邮箱
        self.assertNotIn("alice@example.com", json.dumps(resp, ensure_ascii=False))
        row = self._one("SELECT * FROM verification_codes WHERE target = ?", ("alice@example.com",))
        self.assertIsNotNone(row)
        self.assertEqual(row["channel"], "email")
        self.assertEqual(row["purpose"], "register")
        self.assertEqual(row["code_hash"], secure.hash_token("123456"))
        self.assertNotEqual(row["code_hash"], "123456")  # 不存明文
        self.assertIsNone(row["consumed_at"])
        self.assertEqual(row["attempts"], 0)
        ttl = (datetime.fromisoformat(row["expires_at"]) - datetime.fromisoformat(row["created_at"])).total_seconds()
        self.assertAlmostEqual(ttl, auth.CODE_TTL, delta=5)

    def test_request_code_phone_masks_target(self):
        resp = self._request_code("phone", " 13800138000 ", "login")
        self.assertEqual(resp["channel"], "phone")
        self.assertEqual(resp["target_masked"], "138****8000")
        code = resp["dev_code"]
        self.assertRegex(code, r"^\d{6}$")  # 6 位数字
        self.assertEqual(resp["expires_in"], auth.CODE_TTL)
        self.assertEqual(resp["delivery"], "sandbox")
        self.assertNotIn("13800138000", json.dumps(resp, ensure_ascii=False))
        row = self._one("SELECT * FROM verification_codes WHERE target = ?", ("13800138000",))
        self.assertEqual((row["channel"], row["purpose"]), ("phone", "login"))
        self.assertEqual(row["code_hash"], secure.hash_token(code))
        self.assertNotEqual(row["code_hash"], code)

    def test_request_code_rejects_bad_input(self):
        cases = (
            ("fax", "a@b.com", "login"),
            ("email", "not-an-email", "login"),
            ("email", "a@b.com", "reset"),
            ("phone", "12345", "login"),
            ("phone", "12000120000", "login"),
            ("", "a@b.com", "login"),
        )
        for channel, target, purpose in cases:
            self._expect_error("VALIDATION_FAILED", 422, self._request_code, channel, target, purpose)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM verification_codes"), 0)

    def test_request_code_cooldown_and_resend_invalidates_old_code(self):
        with mock.patch.object(secure, "random_code", return_value="111111"):
            first = self._request_code("email", "cool@example.com", "register")
        self.assertEqual(first["dev_code"], "111111")

        err = self._expect_error("CODE_TOO_FREQUENT", 429, self._request_code, "email", "cool@example.com", "register")
        retry_after = err.details.get("retry_after")
        self.assertIsInstance(retry_after, int)
        self.assertGreaterEqual(retry_after, 1)
        self.assertLessEqual(retry_after, auth.CODE_COOLDOWN)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM verification_codes"), 1)

        # 冷却按 target+purpose 隔离：不同 purpose 不受影响
        with mock.patch.object(secure, "random_code", return_value="111111"):
            other = self._request_code("email", "cool@example.com", "login")
        self.assertEqual(other["dev_code"], "111111")
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM verification_codes"), 2)

        # 回拨 31 秒后可重发，旧未消费码作废
        self._backdate_code("cool@example.com", "register", seconds=31)
        with mock.patch.object(secure, "random_code", return_value="222222"):
            again = self._request_code("email", "cool@example.com", "register")
        self.assertEqual(again["dev_code"], "222222")
        rows = self._all(
            "SELECT * FROM verification_codes WHERE target = ? AND purpose = 'register' ORDER BY rowid ASC",
            ("cool@example.com",),
        )
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["code_hash"], secure.hash_token("111111"))
        self.assertIsNotNone(rows[0]["consumed_at"])
        self.assertEqual(rows[1]["code_hash"], secure.hash_token("222222"))
        self.assertIsNone(rows[1]["consumed_at"])
        # 旧码不能再用
        self._expect_error(
            "CODE_INVALID",
            401,
            auth.register_user,
            self.store,
            {"email": "cool@example.com", "password": "Passw0rd!", "name": "冷却测试", "code": "111111"},
        )

    def test_code_expired(self):
        code = self._request_code("email", "expired@example.com", "register")["dev_code"]
        self._sql("UPDATE verification_codes SET expires_at = ? WHERE target = ?", (_iso_shift(-5), "expired@example.com"))
        err = self._expect_error(
            "CODE_INVALID",
            401,
            auth.register_user,
            self.store,
            {"email": "expired@example.com", "password": "Passw0rd!", "name": "过期测试", "code": code},
        )
        self.assertIn("过期", err.message)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM users"), 0)

    def test_code_attempt_limit(self):
        code = self._request_code("email", "attempts@example.com", "register")["dev_code"]
        wrong = self._wrong_code(code)
        for _ in range(auth.CODE_MAX_ATTEMPTS):
            self._expect_error(
                "CODE_INVALID",
                401,
                auth.register_user,
                self.store,
                {"email": "attempts@example.com", "password": "Passw0rd!", "name": "尝试测试", "code": wrong},
            )
        row = self._one("SELECT * FROM verification_codes WHERE target = ?", ("attempts@example.com",))
        self.assertEqual(row["attempts"], auth.CODE_MAX_ATTEMPTS)
        # 达到上限后即使输入正确验证码也被拒绝
        err = self._expect_error(
            "CODE_INVALID",
            401,
            auth.register_user,
            self.store,
            {"email": "attempts@example.com", "password": "Passw0rd!", "name": "尝试测试", "code": code},
        )
        self.assertIn("尝试次数过多", err.message)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM users"), 0)

        # 重新获取验证码后恢复
        self._backdate_code("attempts@example.com", "register", seconds=31)
        with mock.patch.object(secure, "random_code", return_value="135790"):
            new_code = self._request_code("email", "attempts@example.com", "register")["dev_code"]
        user = auth.register_user(
            self.store,
            {"email": "attempts@example.com", "password": "Passw0rd!", "name": "尝试测试", "code": new_code},
        )
        self.assertEqual(user["email"], "attempts@example.com")
        self.assertEqual(user["credits"], 200)

    def test_register_email_creates_user_with_welcome_gift(self):
        code = self._request_code("email", "new@example.com", "register")["dev_code"]
        user = auth.register_user(
            self.store,
            {"email": "New@Example.com", "password": "Passw0rd!", "name": "新用户", "code": code},
        )
        expected_keys = {
            "id",
            "name",
            "email",
            "phone",
            "role",
            "status",
            "avatar_color",
            "bio",
            "credits",
            "created_at",
            "last_login_at",
            "has_password",
            "settings",
        }
        self.assertTrue(expected_keys.issubset(user.keys()))
        self.assertNotIn("password_hash", user)
        self.assertNotIn("password", user)
        self.assertEqual(user["email"], "new@example.com")
        self.assertIsNone(user["phone"])
        self.assertEqual(user["name"], "新用户")
        self.assertEqual(user["role"], "user")
        self.assertEqual(user["status"], "active")
        self.assertEqual(user["credits"], 200)
        self.assertEqual(user["bio"], "")
        self.assertIn(user["avatar_color"], secure.avatar_colors())
        self.assertTrue(user["has_password"])
        self.assertIsNone(user["last_login_at"])

        row = self._one("SELECT * FROM users WHERE id = ?", (user["id"],))
        self.assertTrue(row["password_hash"].startswith("pbkdf2_sha256$"))
        self.assertTrue(secure.verify_password("Passw0rd!", row["password_hash"]))
        self.assertNotIn("Passw0rd!", json.dumps(row, ensure_ascii=False, default=str))

        # 验证码已消费
        vrow = self._one("SELECT * FROM verification_codes WHERE target = ?", ("new@example.com",))
        self.assertIsNotNone(vrow["consumed_at"])

        # 初始积分 200 + 一条「新用户 · 注册礼」流水
        txs = self._all("SELECT * FROM credit_transactions WHERE user_id = ?", (user["id"],))
        self.assertEqual(len(txs), 1)
        tx = txs[0]
        self.assertEqual(tx["kind"], "grant")
        self.assertEqual(tx["amount"], 200)
        self.assertEqual(tx["balance_after"], 200)
        self.assertEqual(tx["title"], "新用户 · 注册礼")
        self.assertEqual(tx["ref_type"], "register")
        self.assertEqual(tx["ref_id"], "new@example.com")
        self.assertEqual(auth.get_user(self.store, user["id"])["credits"], 200)

        # self_user 追加 identities（注册用户为空列表）
        self.assertEqual(auth.self_user(self.store, user)["identities"], [])
        self.assertEqual(auth.self_user(self.store, user["id"])["identities"], [])

    def test_register_phone_creates_user(self):
        user = self._register(phone="13900139000", name=None)
        self.assertEqual(user["phone"], "13900139000")
        self.assertIsNone(user["email"])
        self.assertEqual(user["name"], "用户9000")
        self.assertEqual(user["credits"], 200)
        tx = self._one("SELECT * FROM credit_transactions WHERE user_id = ?", (user["id"],))
        self.assertEqual((tx["kind"], tx["amount"], tx["title"], tx["amount"]), ("grant", 200, "新用户 · 注册礼", 200))

    def test_register_default_names(self):
        for email, expected_name in (
            ("bob@example.com", "用户bob"),
            ("alice.wang@example.com", "用户wang"),
            ("ab@example.com", "用户ab"),
        ):
            user = self._register(email=email, name=None)
            self.assertEqual(user["name"], expected_name, f"email={email}")

    def test_register_validation_errors(self):
        # 缺少账号 / 账号格式 / 非对象请求体
        self._expect_error("VALIDATION_FAILED", 422, auth.register_user, self.store, {"password": "Passw0rd!", "name": "无账号", "code": "123456"})
        self._expect_error("VALIDATION_FAILED", 422, auth.register_user, self.store, {"email": "not-an-email", "password": "Passw0rd!", "name": "坏邮箱", "code": "123456"})
        self._expect_error("VALIDATION_FAILED", 422, auth.register_user, self.store, {"phone": "12345", "password": "Passw0rd!", "name": "坏手机", "code": "123456"})
        self._expect_error("VALIDATION_FAILED", 422, auth.register_user, self.store, "not-a-dict")
        # 密码强度（在消耗验证码之前校验）
        for weak in ("Ab1", "abcdefgh", "12345678", "A" * 130):
            err = self._expect_error(
                "VALIDATION_FAILED",
                422,
                auth.register_user,
                self.store,
                {"email": "weak@example.com", "password": weak, "name": "弱密码", "code": "123456"},
            )
            self.assertEqual(err.details.get("field"), "password")
        # 昵称长度 2–24
        code = self._request_code("email", "badname@example.com", "register")["dev_code"]
        for bad_name in ("a", "x" * 25):
            err = self._expect_error(
                "VALIDATION_FAILED",
                422,
                auth.register_user,
                self.store,
                {"email": "badname@example.com", "password": "Passw0rd!", "name": bad_name, "code": code},
            )
            self.assertEqual(err.details.get("field"), "name")
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM users"), 0)
        # 失败尝试不应消耗验证码
        row = self._one("SELECT * FROM verification_codes WHERE target = ?", ("badname@example.com",))
        self.assertIsNone(row["consumed_at"])

    def test_register_duplicate_account_does_not_consume_code(self):
        self._register(email="dup@example.com", name="首号")
        self._backdate_code("dup@example.com", "register", seconds=31)
        with mock.patch.object(secure, "random_code", return_value="654321"):
            code = self._request_code("email", "dup@example.com", "register")["dev_code"]
        self._expect_error(
            "ACCOUNT_EXISTS",
            409,
            auth.register_user,
            self.store,
            {"email": "DUP@example.com", "password": "Passw0rd!", "name": "二号", "code": code},
        )
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM users"), 1)
        row = self._one(
            "SELECT * FROM verification_codes WHERE target = ? AND purpose = 'register' AND consumed_at IS NULL",
            ("dup@example.com",),
        )
        self.assertIsNotNone(row)
        self.assertEqual(row["code_hash"], secure.hash_token("654321"))

    def test_register_requires_register_purpose_code(self):
        login_code = self._login_code("email", "purpose@example.com")
        self._expect_error(
            "CODE_INVALID",
            401,
            auth.register_user,
            self.store,
            {"email": "purpose@example.com", "password": "Passw0rd!", "name": "用途测试", "code": login_code},
        )
        # 登录码未被消费，仍可用于验证码登录
        row = self._one("SELECT * FROM verification_codes WHERE target = ? AND purpose = 'login'", ("purpose@example.com",))
        self.assertIsNone(row["consumed_at"])
        user, created = auth.login_code(self.store, "email", "purpose@example.com", login_code)
        self.assertTrue(created)
        self.assertEqual(user["email"], "purpose@example.com")
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM users"), 1)


# ===========================================================================
# 密码登录 / 验证码登录
# ===========================================================================
class LoginTests(AuthTestBase):
    def test_password_login_success_by_email_and_phone(self):
        user = self._register(email="login@example.com", name="密码用户")
        self.assertIsNone(user["last_login_at"])
        logged = auth.login_password(self.store, " LOGIN@Example.com ", "Passw0rd!")
        self.assertEqual(logged["id"], user["id"])
        self.assertIsNotNone(logged["last_login_at"])
        self.assertNotIn("password_hash", logged)
        row = self._one("SELECT last_login_at FROM users WHERE id = ?", (user["id"],))
        self.assertEqual(row["last_login_at"], logged["last_login_at"])

        puser = self._register(phone="13700137000", name="手机用户")
        logged2 = auth.login_password(self.store, "13700137000", "Passw0rd!")
        self.assertEqual(logged2["id"], puser["id"])

    def test_password_login_failures_are_uniform(self):
        self._register(email="enum@example.com", name="枚举用户")
        cases = (
            ("enum@example.com", "WrongPass1"),
            ("nobody@example.com", "WrongPass1"),
            ("not-an-account", "WrongPass1"),
            ("enum@example.com", ""),
            ("enum@example.com", None),
        )
        for account, password in cases:
            err = self._expect_error("INVALID_CREDENTIALS", 401, auth.login_password, self.store, account, password)
            self.assertEqual(err.message, "账号或密码错误")
            self.assertNotIn("enum@example.com", err.message)

    def test_code_only_user_cannot_password_login(self):
        code = self._login_code("email", "codeonly@example.com")
        user, created = auth.login_code(self.store, "email", "codeonly@example.com", code)
        self.assertTrue(created)
        self.assertFalse(user["has_password"])
        self._expect_error("INVALID_CREDENTIALS", 401, auth.login_password, self.store, "codeonly@example.com", "Passw0rd!")

    def test_code_login_new_user_gets_welcome_gift(self):
        code = self._login_code("email", "newbie@example.com")
        user, created = auth.login_code(self.store, "email", "newbie@example.com", code)
        self.assertTrue(created)
        self.assertEqual(user["email"], "newbie@example.com")
        self.assertEqual(user["name"], "用户wbie")  # 邮箱本地部分 newbie 后 4 位
        self.assertIsNone(user["phone"])
        self.assertEqual(user["credits"], 200)
        self.assertFalse(user["has_password"])
        self.assertTrue(user["has_password"] is False and user["last_login_at"])
        tx = self._one("SELECT * FROM credit_transactions WHERE user_id = ?", (user["id"],))
        self.assertEqual((tx["kind"], tx["amount"], tx["balance_after"], tx["ref_type"], tx["title"]), ("grant", 200, 200, "register", "新用户 · 注册礼"))
        # 验证码一次性
        self._expect_error("CODE_INVALID", 401, auth.login_code, self.store, "email", "newbie@example.com", code)
        # 手机号自动建号
        phone_code = self._login_code("phone", "13600136000")
        puser, pcreated = auth.login_code(self.store, "phone", "13600136000", phone_code)
        self.assertTrue(pcreated)
        self.assertEqual(puser["name"], "用户6000")
        self.assertEqual(puser["phone"], "13600136000")
        self.assertEqual(puser["credits"], 200)

    def test_code_login_normalizes_email_case(self):
        code = self._login_code("email", "CaseUser@Example.com")
        user, created = auth.login_code(self.store, "email", "caseuser@example.com", code)
        self.assertTrue(created)
        self.assertEqual(user["email"], "caseuser@example.com")
        self.assertEqual(user["name"], "用户user")  # 邮箱归一为小写后取后 4 位

    def test_code_login_existing_user_no_gift(self):
        existing = self._register(email="again@example.com", name="老用户")
        self.assertIsNone(existing["last_login_at"])
        code = self._login_code("email", "again@example.com")
        user, created = auth.login_code(self.store, "email", "again@example.com", code)
        self.assertFalse(created)
        self.assertEqual(user["id"], existing["id"])
        self.assertEqual(user["credits"], 200)  # 仍只有注册礼
        self.assertTrue(user["last_login_at"])
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM credit_transactions WHERE user_id = ?", (existing["id"],)), 1)

    def test_code_login_wrong_code_and_bad_channel(self):
        self._expect_error("CODE_INVALID", 401, auth.login_code, self.store, "email", "nocode@example.com", "123456")
        self._expect_error("VALIDATION_FAILED", 422, auth.login_code, self.store, "fax", "nocode@example.com", "123456")
        code = self._login_code("email", "wrongcode@example.com")
        self._expect_error("CODE_INVALID", 401, auth.login_code, self.store, "email", "wrongcode@example.com", self._wrong_code(code))
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM users"), 0)

    def test_disabled_user_cannot_login(self):
        user = self._register(email="ban@example.com", name="封禁用户")
        self._sql("UPDATE users SET status = 'disabled' WHERE id = ?", (user["id"],))
        # 正确密码 → 403 ACCOUNT_DISABLED
        err = self._expect_error("ACCOUNT_DISABLED", 403, auth.login_password, self.store, "ban@example.com", "Passw0rd!")
        self.assertIn("禁用", err.message)
        # 错误密码 → 仍统一 INVALID_CREDENTIALS（不暴露禁用状态）
        self._expect_error("INVALID_CREDENTIALS", 401, auth.login_password, self.store, "ban@example.com", "WrongPass1")
        # 验证码登录 → 403，且不消耗验证码
        code = self._login_code("email", "ban@example.com")
        self._expect_error("ACCOUNT_DISABLED", 403, auth.login_code, self.store, "email", "ban@example.com", code)
        row = self._one("SELECT consumed_at FROM verification_codes WHERE target = ? AND purpose = 'login'", ("ban@example.com",))
        self.assertIsNone(row["consumed_at"])
        # 重新启用后该验证码仍可用
        self._sql("UPDATE users SET status = 'active' WHERE id = ?", (user["id"],))
        logged, created = auth.login_code(self.store, "email", "ban@example.com", code)
        self.assertFalse(created)
        self.assertEqual(logged["id"], user["id"])


# ===========================================================================
# 会话 / 资料视图
# ===========================================================================
class SessionTests(AuthTestBase):
    def test_create_and_get_session(self):
        user = self._register(email="sess@example.com", name="会话用户")
        session = auth.create_session(self.store, user["id"], "UnitTest UA/1.0")
        self.assertEqual(set(session.keys()), {"token", "csrf", "session_id", "expires_at"})
        self.assertTrue(session["token"].startswith("zcs_"))
        self.assertGreaterEqual(len(session["token"]), 40)
        self.assertGreaterEqual(len(session["csrf"]), 32)
        self.assertTrue(session["session_id"].startswith("sess_"))
        row = self._one("SELECT * FROM sessions WHERE id = ?", (session["session_id"],))
        self.assertIsNotNone(row)
        self.assertEqual(row["user_id"], user["id"])
        self.assertEqual(row["token_hash"], secure.hash_token(session["token"]))
        self.assertNotEqual(row["token_hash"], session["token"])
        self.assertEqual(row["csrf_token"], session["csrf"])
        self.assertEqual(row["user_agent"], "UnitTest UA/1.0")
        self.assertEqual(row["expires_at"], session["expires_at"])
        self.assertIsNone(row.get("revoked_at"))
        # 只存 token hash，不存明文
        dump = json.dumps(row, ensure_ascii=False, default=str)
        self.assertNotIn(session["token"], dump)
        # TTL = 14 天（与 Cookie Max-Age 一致）
        ttl = (datetime.fromisoformat(session["expires_at"]) - datetime.fromisoformat(row["created_at"])).total_seconds()
        self.assertAlmostEqual(ttl, auth.SESSION_TTL_DAYS * 86400, delta=5)
        self.assertEqual(auth.SESSION_TTL_DAYS, 14)
        # 会话刷新 last_login_at
        self.assertIsNotNone(auth.get_user(self.store, user["id"])["last_login_at"])

        got = auth.get_session(self.store, session["token"])
        self.assertEqual(got["user"]["id"], user["id"])
        self.assertEqual(got["csrf"], session["csrf"])
        self.assertEqual(got["session_id"], session["session_id"])
        self.assertNotIn("password_hash", got["user"])
        self.assertNotIn("password_hash", json.dumps(got, ensure_ascii=False, default=str))

    def test_get_session_refreshes_last_seen(self):
        user = self._register(email="seen@example.com", name="刷新用户")
        session = auth.create_session(self.store, user["id"])
        self._sql("UPDATE sessions SET last_seen_at = ? WHERE id = ?", (_iso_shift(-3600), session["session_id"]))
        self.assertIsNotNone(auth.get_session(self.store, session["token"]))
        after = self._one("SELECT last_seen_at FROM sessions WHERE id = ?", (session["session_id"],))["last_seen_at"]
        self.assertGreater(after, _iso_shift(-30))

    def test_get_session_invalid_or_expired_returns_none(self):
        user = self._register(email="expire@example.com", name="过期会话")
        s1 = auth.create_session(self.store, user["id"], "ua-1")
        s2 = auth.create_session(self.store, user["id"], "ua-2")
        self.assertIsNone(auth.get_session(self.store, "zcs_" + "0" * 48))
        self.assertIsNone(auth.get_session(self.store, ""))
        self.assertIsNone(auth.get_session(self.store, None))
        self.assertIsNone(auth.get_session(self.store, s1["token"] + "tampered"))
        self.assertIsNone(auth.get_session(self.store, secure.hash_token(s1["token"])))  # 传 hash 不能当 token 用
        # 过期 → None 且清理该行
        self._sql("UPDATE sessions SET expires_at = ? WHERE id = ?", (_iso_shift(-5), s1["session_id"]))
        self.assertIsNone(auth.get_session(self.store, s1["token"]))
        self.assertIsNone(self._one("SELECT id FROM sessions WHERE id = ?", (s1["session_id"],)))
        # 另一会话不受影响
        self.assertIsNotNone(auth.get_session(self.store, s2["token"]))

    def test_get_session_disabled_user_invalidates_sessions(self):
        user = self._register(email="disable@example.com", name="禁用会话")
        s1 = auth.create_session(self.store, user["id"], "ua-1")
        s2 = auth.create_session(self.store, user["id"], "ua-2")
        self._sql("UPDATE users SET status = 'disabled' WHERE id = ?", (user["id"],))
        self.assertIsNone(auth.get_session(self.store, s1["token"]))
        self.assertIsNone(auth.get_session(self.store, s2["token"]))
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM sessions WHERE user_id = ?", (user["id"],)), 0)

    def test_delete_session_is_idempotent(self):
        user = self._register(email="logout@example.com", name="登出用户")
        s = auth.create_session(self.store, user["id"])
        self.assertIsNotNone(auth.get_session(self.store, s["token"]))
        auth.delete_session(self.store, s["token"])
        self.assertIsNone(auth.get_session(self.store, s["token"]))
        self.assertIsNone(self._one("SELECT id FROM sessions WHERE id = ?", (s["session_id"],)))
        auth.delete_session(self.store, s["token"])  # 重复登出不报错
        auth.delete_session(self.store, "")
        auth.delete_session(self.store, None)

    def test_create_session_unknown_or_disabled_user(self):
        self._expect_error("USER_NOT_FOUND", 404, auth.create_session, self.store, "u_missing")
        user = self._register(email="nosess@example.com", name="无会话")
        self._sql("UPDATE users SET status = 'disabled' WHERE id = ?", (user["id"],))
        self._expect_error("ACCOUNT_DISABLED", 403, auth.create_session, self.store, user["id"])

    def test_list_sessions_marks_current_and_hides_secrets(self):
        user = self._register(email="list@example.com", name="列表用户")
        s1 = auth.create_session(self.store, user["id"], "ua-one")
        s2 = auth.create_session(self.store, user["id"], "ua-two")
        # 会话列表按 created_at 倒序；回拨 s1 避免同秒并列
        self._sql("UPDATE sessions SET created_at = ? WHERE id = ?", (_iso_shift(-10), s1["session_id"]))
        items = auth.list_sessions(self.store, user["id"], current_token=s2["token"])
        self.assertEqual([i["id"] for i in items], [s2["session_id"], s1["session_id"]])
        self.assertEqual([i["current"] for i in items], [True, False])
        self.assertEqual(items[0]["user_agent"], "ua-two")
        self.assertEqual(items[1]["user_agent"], "ua-one")
        self.assertEqual(set(items[0].keys()), {"id", "current", "created_at", "last_seen_at", "expires_at", "user_agent"})
        for item in items:
            for secret_key in ("token", "token_hash", "csrf", "csrf_token"):
                self.assertNotIn(secret_key, item)
        # 当前 token 属于别人 → 全部 current=False
        other = self._register(email="other@example.com", name="他人")
        s_other = auth.create_session(self.store, other["id"])
        items2 = auth.list_sessions(self.store, user["id"], current_token=s_other["token"])
        self.assertFalse(any(i["current"] for i in items2))
        # 不传 current_token → 全 False
        items3 = auth.list_sessions(self.store, user["id"])
        self.assertFalse(any(i["current"] for i in items3))
        # 过期会话被清理且不出现在列表
        self._sql("UPDATE sessions SET expires_at = ? WHERE id = ?", (_iso_shift(-5), s1["session_id"]))
        items4 = auth.list_sessions(self.store, user["id"])
        self.assertEqual([i["id"] for i in items4], [s2["session_id"]])
        self.assertIsNone(self._one("SELECT id FROM sessions WHERE id = ?", (s1["session_id"],)))
        self._expect_error("USER_NOT_FOUND", 404, auth.list_sessions, self.store, "u_missing")

    def test_revoke_session_scoped_to_owner(self):
        user = self._register(email="revoke@example.com", name="撤回用户")
        s1 = auth.create_session(self.store, user["id"], "ua-1")
        s2 = auth.create_session(self.store, user["id"], "ua-2")
        self.assertTrue(auth.revoke_session(self.store, user["id"], s1["session_id"]))
        self.assertIsNone(auth.get_session(self.store, s1["token"]))
        self.assertIsNotNone(auth.get_session(self.store, s2["token"]))
        # 别人的会话不能注销
        other = self._register(email="revoke2@example.com", name="他人会话")
        so = auth.create_session(self.store, other["id"])
        self._expect_error("SESSION_NOT_FOUND", 404, auth.revoke_session, self.store, user["id"], so["session_id"])
        self.assertIsNotNone(auth.get_session(self.store, so["token"]))
        self._expect_error("SESSION_NOT_FOUND", 404, auth.revoke_session, self.store, user["id"], "sess_missing")
        self._expect_error("SESSION_NOT_FOUND", 404, auth.revoke_session, self.store, user["id"], "")

    def test_update_self_and_profile_views(self):
        user = self._register(email="profile@example.com", name="资料用户")
        updated = auth.update_self(
            self.store,
            user["id"],
            {"name": "新昵称", "bio": "  热爱提示词  ", "avatar_color": "#1F5F55"},
        )
        self.assertEqual(updated["name"], "新昵称")
        self.assertEqual(updated["bio"], "热爱提示词")
        self.assertEqual(updated["avatar_color"], "#1F5F55")
        self.assertIn("identities", updated)
        # 部分更新不影响其它字段
        partial = auth.update_self(self.store, user["id"], {"bio": "只改简介"})
        self.assertEqual(partial["name"], "新昵称")
        self.assertEqual(partial["bio"], "只改简介")
        self.assertEqual(partial["avatar_color"], "#1F5F55")
        # 校验
        self._expect_error("VALIDATION_FAILED", 422, auth.update_self, self.store, user["id"], {"avatar_color": "#000000"})
        self._expect_error("VALIDATION_FAILED", 422, auth.update_self, self.store, user["id"], {"name": "x"})
        self._expect_error("VALIDATION_FAILED", 422, auth.update_self, self.store, user["id"], {"bio": "长" * 121})
        self._expect_error("USER_NOT_FOUND", 404, auth.update_self, self.store, "u_missing", {"name": "不存在"})

        # public_user：仅公开字段
        pub = auth.public_user(partial)
        self.assertEqual(pub, {"id": user["id"], "name": "新昵称", "avatar_color": "#1F5F55", "bio": "只改简介"})
        self.assertEqual(auth.public_user(None), {"id": None, "name": "", "avatar_color": DEFAULT_AVATAR_COLOR, "bio": ""})

        # find_user：邮箱大小写不敏感 / 手机 / id 兜底 / 不存在
        self.assertEqual(auth.find_user(self.store, "PROFILE@example.com")["id"], user["id"])
        self.assertEqual(auth.find_user(self.store, user["id"])["id"], user["id"])
        self.assertIsNone(auth.find_user(self.store, "nobody@example.com"))
        self.assertIsNone(auth.find_user(self.store, "not-an-account"))
        self.assertIsNone(auth.find_user(self.store, ""))
        puser = self._register(phone="13500135000", name="手机查询")
        self.assertEqual(auth.find_user(self.store, "13500135000")["id"], puser["id"])

        # get_user：含 settings；不存在返回 None
        got = auth.get_user(self.store, user["id"])
        self.assertEqual(got["name"], "新昵称")
        self.assertIsInstance(got["settings"], dict)
        self.assertIsNone(auth.get_user(self.store, "u_missing"))
        self.assertIsNone(auth.get_user(self.store, ""))
        # self_user 未知用户 404
        self._expect_error("USER_NOT_FOUND", 404, auth.self_user, self.store, "u_missing")


# ===========================================================================
# 扫码登录：沙箱模式
# ===========================================================================
class OAuthSandboxTests(AuthTestBase):
    def _gift_count(self):
        return self._count(
            "SELECT COUNT(*) AS c FROM credit_transactions WHERE kind = 'grant' AND title = ?",
            ("新用户 · 扫码礼",),
        )

    def test_sandbox_start_response_and_state_row(self):
        start = auth.oauth_start(self.store, "wechat")
        self.assertEqual(
            set(start.keys()),
            {
                "state",
                "provider",
                "mode",
                "sandbox",
                "qr_svg",
                "qr_payload",
                "authorize_url",
                "poll_after_ms",
                "expires_in",
                "demo_identity",
            },
        )
        self.assertEqual(start["provider"], "wechat")
        self.assertEqual(start["mode"], "qr")
        self.assertTrue(start["sandbox"])
        self.assertEqual(start["poll_after_ms"], auth.OAUTH_POLL_AFTER_MS)
        self.assertEqual(start["expires_in"], auth.OAUTH_STATE_TTL)
        self.assertEqual(start["demo_identity"], {"nickname": "微信用户·拾光", "avatar_color": "#3E6B48"})
        self.assertTrue(start["qr_svg"].startswith("data:image/svg+xml;base64,"))
        # 沙箱：authorize_url == qr_payload，均指向本地模拟确认页
        self.assertEqual(start["authorize_url"], start["qr_payload"])
        self.assertEqual(start["qr_svg"], qr.svg_data_uri(start["qr_payload"]))
        parsed = urllib.parse.urlparse(start["qr_payload"])
        self.assertEqual((parsed.scheme, parsed.netloc, parsed.path), ("http", "127.0.0.1:8787", "/api/auth/oauth/sandbox"))
        qs = urllib.parse.parse_qs(parsed.query)
        self.assertEqual(qs["state"], [start["state"]])
        self.assertEqual(qs["provider"], ["wechat"])

        row = self._one("SELECT * FROM oauth_states WHERE state = ?", (start["state"],))
        self.assertIsNotNone(row)
        self.assertEqual((row["provider"], row["mode"], row["status"], row["redirect"]), ("wechat", "sandbox", "pending", ""))
        self.assertIsNone(row["user_id"])
        self.assertIsNone(row["openid"])
        self.assertIsNone(row["confirmed_at"])
        self.assertNotIn("login_code", row)  # 实际表无 login_code 列：一次性码存 redirect 的 lc: 前缀
        ttl = (datetime.fromisoformat(row["expires_at"]) - datetime.fromisoformat(row["created_at"])).total_seconds()
        self.assertAlmostEqual(ttl, auth.OAUTH_STATE_TTL, delta=5)

    def test_sandbox_start_qq_and_invalid_provider(self):
        start = auth.oauth_start(self.store, "qq")
        self.assertEqual(start["provider"], "qq")
        self.assertTrue(start["sandbox"])
        self.assertEqual(start["demo_identity"], {"nickname": "QQ用户·阿程", "avatar_color": "#4A5D7A"})
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(start["qr_payload"]).query)
        self.assertEqual(qs["provider"], ["qq"])
        self._expect_error("VALIDATION_FAILED", 422, auth.oauth_start, self.store, "github")
        self._expect_error("VALIDATION_FAILED", 422, auth.oauth_start, self.store, "")

    def test_sandbox_flow_wechat_creates_demo_user_once(self):
        before = self._count("SELECT COUNT(*) AS c FROM users")
        start = auth.oauth_start(self.store, "wechat")
        state = start["state"]
        self.assertEqual(auth.oauth_poll(self.store, state), {"status": "pending", "provider": "wechat"})

        confirmed = auth.oauth_sandbox_confirm(self.store, state)
        self.assertEqual(
            confirmed,
            {
                "ok": True,
                "status": "confirmed",
                "provider": "wechat",
                "login_url": "/api/auth/oauth/sandbox?state=" + urllib.parse.quote(state, safe=""),
            },
        )
        self.assertEqual(auth.oauth_poll(self.store, state), {"status": "confirmed", "provider": "wechat"})
        row = self._one("SELECT * FROM oauth_states WHERE state = ?", (state,))
        self.assertEqual(row["status"], "confirmed")
        self.assertEqual(row["user_id"], "u_wx_demo")
        self.assertEqual(row["openid"], "wx_demo_openid")
        self.assertTrue(row["redirect"].startswith("lc:"))
        self.assertIsNotNone(row["confirmed_at"])

        result = auth.oauth_exchange(self.store, state, "QR UA/1.0")
        self.assertEqual(set(result.keys()), {"user", "session"})
        user = result["user"]
        session = result["session"]
        self.assertEqual(user["id"], "u_wx_demo")
        self.assertEqual(user["name"], "微信用户·拾光")
        self.assertEqual(user["role"], "user")
        self.assertEqual(user["status"], "active")
        self.assertEqual(user["credits"], 500)
        self.assertEqual(user["avatar_color"], "#3E6B48")
        self.assertFalse(user["has_password"])
        self.assertIsNone(user["email"])
        self.assertIsNone(user["phone"])
        self.assertNotIn("password_hash", user)
        self.assertEqual(set(session.keys()), {"token", "csrf", "session_id", "expires_at"})

        got = auth.get_session(self.store, session["token"])
        self.assertEqual(got["user"]["id"], "u_wx_demo")
        self.assertEqual(got["session_id"], session["session_id"])

        ident = self._one("SELECT * FROM identities WHERE user_id = 'u_wx_demo'")
        self.assertEqual((ident["provider"], ident["openid"], ident["nickname"]), ("wechat", "wx_demo_openid", "微信用户·拾光"))

        tx = self._one("SELECT * FROM credit_transactions WHERE user_id = 'u_wx_demo'")
        self.assertEqual((tx["kind"], tx["amount"], tx["balance_after"], tx["title"], tx["ref_type"]), ("grant", 500, 500, "新用户 · 扫码礼", "oauth"))
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM users"), before + 1)
        self.assertEqual(self._gift_count(), 1)

        # 一次性：重放 exchange → 409，状态 used；poll 对 used 返回 expired
        self._expect_error("OAUTH_USED", 409, auth.oauth_exchange, self.store, state)
        self.assertEqual(auth.oauth_poll(self.store, state), {"status": "expired", "provider": "wechat"})
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM sessions WHERE user_id = 'u_wx_demo'"), 1)

        # 第二次扫码复用演示用户：不再建号、不再送礼、新会话
        start2 = auth.oauth_start(self.store, "wechat")
        auth.oauth_sandbox_confirm(self.store, start2["state"])
        again = auth.oauth_exchange(self.store, start2["state"])
        self.assertEqual(again["user"]["id"], "u_wx_demo")
        self.assertEqual(again["user"]["credits"], 500)
        self.assertNotEqual(again["session"]["token"], session["token"])
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM users"), before + 1)
        self.assertEqual(self._gift_count(), 1)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM identities WHERE user_id = 'u_wx_demo'"), 1)

    def test_sandbox_flow_qq_creates_demo_user(self):
        start = auth.oauth_start(self.store, "qq")
        state = start["state"]
        auth.oauth_sandbox_confirm(self.store, state)
        result = auth.oauth_exchange(self.store, state)
        user = result["user"]
        self.assertEqual(user["id"], "u_qq_demo")
        self.assertEqual(user["name"], "QQ用户·阿程")
        self.assertEqual(user["credits"], 500)
        self.assertEqual(user["avatar_color"], "#4A5D7A")
        self.assertFalse(user["has_password"])
        ident = self._one("SELECT * FROM identities WHERE user_id = 'u_qq_demo'")
        self.assertEqual((ident["provider"], ident["openid"], ident["nickname"]), ("qq", "qq_demo_openid", "QQ用户·阿程"))
        tx = self._one("SELECT * FROM credit_transactions WHERE user_id = 'u_qq_demo'")
        self.assertEqual((tx["kind"], tx["amount"], tx["balance_after"], tx["title"], tx["ref_type"]), ("grant", 500, 500, "新用户 · 扫码礼", "oauth"))

    def test_sandbox_confirm_is_idempotent(self):
        start = auth.oauth_start(self.store, "wechat")
        state = start["state"]
        first = auth.oauth_sandbox_confirm(self.store, state)
        second = auth.oauth_sandbox_confirm(self.store, state)
        self.assertEqual(first, second)
        row = self._one("SELECT * FROM oauth_states WHERE state = ?", (state,))
        self.assertEqual(row["status"], "confirmed")
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM users"), 1)
        self.assertEqual(self._gift_count(), 1)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM sessions"), 0)

    def test_sandbox_confirm_unknown_or_expired(self):
        self._expect_error("OAUTH_NOT_FOUND", 404, auth.oauth_sandbox_confirm, self.store, "st_missing")
        self._expect_error("OAUTH_NOT_FOUND", 404, auth.oauth_sandbox_confirm, self.store, "")
        start = auth.oauth_start(self.store, "wechat")
        state = start["state"]
        self._sql("UPDATE oauth_states SET expires_at = ? WHERE state = ?", (_iso_shift(-5), state))
        self._expect_error("OAUTH_EXPIRED", 410, auth.oauth_sandbox_confirm, self.store, state)
        self.assertEqual(auth.oauth_poll(self.store, state), {"status": "expired", "provider": "wechat"})
        self._expect_error("OAUTH_EXPIRED", 410, auth.oauth_exchange, self.store, state)

    def test_exchange_pending_expired_and_unknown(self):
        start = auth.oauth_start(self.store, "wechat")
        self._expect_error("OAUTH_PENDING", 409, auth.oauth_exchange, self.store, start["state"])
        self._expect_error("OAUTH_EXPIRED", 410, auth.oauth_exchange, self.store, "st_missing")
        self._expect_error("OAUTH_EXPIRED", 410, auth.oauth_exchange, self.store, "")
        state2 = auth.oauth_start(self.store, "qq")["state"]
        self._sql("UPDATE oauth_states SET expires_at = ? WHERE state = ?", (_iso_shift(-1), state2))
        self._expect_error("OAUTH_EXPIRED", 410, auth.oauth_exchange, self.store, state2)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM sessions"), 0)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM users"), 0)

    def test_poll_expired_failed_and_unknown(self):
        self.assertEqual(auth.oauth_poll(self.store, ""), {"status": "expired", "provider": ""})
        self.assertEqual(auth.oauth_poll(self.store, None), {"status": "expired", "provider": ""})
        self.assertEqual(auth.oauth_poll(self.store, "st_missing"), {"status": "expired", "provider": ""})
        state = auth.oauth_start(self.store, "wechat")["state"]
        self._sql("UPDATE oauth_states SET expires_at = ? WHERE state = ?", (_iso_shift(-2), state))
        self.assertEqual(auth.oauth_poll(self.store, state), {"status": "expired", "provider": "wechat"})
        self.assertEqual(self._one("SELECT status FROM oauth_states WHERE state = ?", (state,))["status"], "expired")
        # failed 原样返回
        start2 = auth.oauth_start(self.store, "wechat")
        self._sql("UPDATE oauth_states SET status = 'failed' WHERE state = ?", (start2["state"],))
        self.assertEqual(auth.oauth_poll(self.store, start2["state"]), {"status": "failed", "provider": "wechat"})
        # 已使用 → expired
        start3 = auth.oauth_start(self.store, "qq")
        auth.oauth_sandbox_confirm(self.store, start3["state"])
        auth.oauth_exchange(self.store, start3["state"])
        self.assertEqual(auth.oauth_poll(self.store, start3["state"]), {"status": "expired", "provider": "qq"})

    def test_exchange_marks_failed_when_demo_user_disabled(self):
        start = auth.oauth_start(self.store, "wechat")
        state = start["state"]
        auth.oauth_sandbox_confirm(self.store, state)
        self._sql("UPDATE users SET status = 'disabled' WHERE id = 'u_wx_demo'")
        self._expect_error("ACCOUNT_DISABLED", 403, auth.oauth_exchange, self.store, state)
        self.assertEqual(auth.oauth_poll(self.store, state), {"status": "failed", "provider": "wechat"})
        self._expect_error("OAUTH_FAILED", 409, auth.oauth_exchange, self.store, state)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM sessions"), 0)

    def test_sandbox_confirm_rejected_for_disabled_demo_user(self):
        auth.ensure_oauth_demo_users(self.store)
        self._sql("UPDATE users SET status = 'disabled' WHERE id = 'u_wx_demo'")
        state = auth.oauth_start(self.store, "wechat")["state"]
        self._expect_error("ACCOUNT_DISABLED", 403, auth.oauth_sandbox_confirm, self.store, state)
        self.assertEqual(self._one("SELECT status FROM oauth_states WHERE state = ?", (state,))["status"], "failed")
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM sessions"), 0)

    def test_ensure_oauth_demo_users_is_idempotent(self):
        first = auth.ensure_oauth_demo_users(self.store)
        self.assertEqual(set(first.keys()), {"wechat", "qq"})
        self.assertEqual(first["wechat"]["id"], "u_wx_demo")
        self.assertEqual(first["qq"]["id"], "u_qq_demo")
        self.assertEqual(first["wechat"]["name"], "微信用户·拾光")
        self.assertEqual(first["qq"]["name"], "QQ用户·阿程")
        self.assertEqual(first["wechat"]["credits"], 500)
        self.assertEqual(first["qq"]["credits"], 500)
        self.assertFalse(first["wechat"]["has_password"])
        self.assertFalse(first["qq"]["has_password"])
        self.assertIsNone(first["wechat"]["email"])
        self.assertIsNone(first["wechat"]["phone"])
        self.assertNotIn("password_hash", first["wechat"])
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM users"), 2)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM identities"), 2)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM credit_transactions"), 2)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM sessions"), 0)

        second = auth.ensure_oauth_demo_users(self.store)
        self.assertEqual(second["wechat"]["credits"], 500)
        self.assertEqual(second["qq"]["credits"], 500)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM users"), 2)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM identities"), 2)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM credit_transactions"), 2)
        # 幂等维护不恢复被禁用的演示用户
        self._sql("UPDATE users SET status = 'disabled' WHERE id = 'u_qq_demo'")
        third = auth.ensure_oauth_demo_users(self.store)
        self.assertEqual(third["qq"]["status"], "disabled")
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM users"), 2)

    def test_sandbox_page_is_readonly_and_hides_login_code(self):
        start = auth.oauth_start(self.store, "wechat")
        state = start["state"]
        page = auth.oauth_sandbox_page(self.store, state)
        self.assertIn("微信用户·拾光", page)
        self.assertIn("确认登录", page)
        self.assertNotIn("lc:", page)
        self.assertEqual(self._one("SELECT status FROM oauth_states WHERE state = ?", (state,))["status"], "pending")

        auth.oauth_sandbox_confirm(self.store, state)
        lc = self._one("SELECT redirect FROM oauth_states WHERE state = ?", (state,))["redirect"]
        self.assertTrue(lc.startswith("lc:"))
        confirmed_page = auth.oauth_sandbox_page(self.store, state)
        self.assertIn("已确认登录", confirmed_page)
        self.assertIn("返回登录页", confirmed_page)
        self.assertNotIn(lc[3:], confirmed_page)
        self.assertNotIn("lc:", confirmed_page)

        unknown_page = auth.oauth_sandbox_page(self.store, "st_missing")
        self.assertIn("已失效", unknown_page)
        # 打开确认页不会改变状态、不会建会话
        self.assertEqual(self._one("SELECT status FROM oauth_states WHERE state = ?", (state,))["status"], "confirmed")
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM sessions"), 0)


# ===========================================================================
# 扫码登录：真实授权回调路径（全部离线 mock）
# ===========================================================================
class OAuthRealTests(AuthTestBase):
    def test_real_mode_start_builds_provider_authorize_url(self):
        self._enable_real_oauth("wechat")
        start = auth.oauth_start(self.store, "wechat")
        self.assertEqual(start["provider"], "wechat")
        self.assertEqual(start["mode"], "qr")
        self.assertFalse(start["sandbox"])
        self.assertTrue(start["qr_svg"].startswith("data:image/svg+xml;base64,"))
        self.assertEqual(start["authorize_url"], start["qr_payload"])
        parsed = urllib.parse.urlparse(start["authorize_url"])
        self.assertEqual((parsed.scheme, parsed.netloc, parsed.path), ("https", "open.weixin.qq.com", "/connect/qrconnect"))
        self.assertEqual(parsed.fragment, "wechat_redirect")
        qs = urllib.parse.parse_qs(parsed.query)
        self.assertEqual(qs["appid"], ["wx_test_appid"])
        self.assertEqual(qs["redirect_uri"], ["https://auth.example.test/api/auth/oauth/callback"])
        self.assertEqual(qs["response_type"], ["code"])
        self.assertEqual(qs["scope"], ["snsapi_login"])
        self.assertEqual(qs["state"], [start["state"]])
        # 授权 URL 不应包含 AppSecret
        self.assertNotIn("wx_test_secret", start["authorize_url"])

        row = self._one("SELECT * FROM oauth_states WHERE state = ?", (start["state"],))
        self.assertEqual((row["provider"], row["mode"], row["status"]), ("wechat", "real", "pending"))
        self.assertEqual(row["redirect"], "https://auth.example.test/api/auth/oauth/callback")

        # base_url 参数优先于环境变量
        start2 = auth.oauth_start(self.store, "wechat", base_url="https://shop.example.test/")
        qs2 = urllib.parse.parse_qs(urllib.parse.urlparse(start2["authorize_url"]).query)
        self.assertEqual(qs2["redirect_uri"], ["https://shop.example.test/api/auth/oauth/callback"])

    def test_real_mode_start_qq_uses_default_callback_base(self):
        self._enable_real_oauth("qq", base="https://auth.example.test")
        os.environ.pop("ZC_OAUTH_REDIRECT_BASE", None)  # 回退到默认 http://127.0.0.1:8787
        start = auth.oauth_start(self.store, "qq")
        self.assertFalse(start["sandbox"])
        parsed = urllib.parse.urlparse(start["authorize_url"])
        self.assertEqual((parsed.scheme, parsed.netloc, parsed.path), ("https", "graph.qq.com", "/oauth2.0/authorize"))
        qs = urllib.parse.parse_qs(parsed.query)
        self.assertEqual(qs["client_id"], ["qq_test_appid"])
        self.assertEqual(qs["redirect_uri"], ["http://127.0.0.1:8787/api/auth/oauth/callback"])
        self.assertEqual(qs["response_type"], ["code"])
        self.assertEqual(qs["scope"], ["get_user_info"])
        self.assertEqual(qs["state"], [start["state"]])
        self.assertNotIn("qq_test_secret", start["authorize_url"])
        row = self._one("SELECT * FROM oauth_states WHERE state = ?", (start["state"],))
        self.assertEqual((row["mode"], row["redirect"]), ("real", "http://127.0.0.1:8787/api/auth/oauth/callback"))
        self.assertEqual(start["demo_identity"], {"nickname": "QQ用户·阿程", "avatar_color": "#4A5D7A"})

    def test_real_callback_wechat_binds_identity_and_reuses_user(self):
        self._enable_real_oauth("wechat")
        state = auth.oauth_start(self.store, "wechat")["state"]
        calls = []

        def fake_fetch(provider, code, redirect_uri, appid, secret):
            calls.append((provider, code, redirect_uri, appid, secret))
            return {
                "openid": "wx_openid_001",
                "unionid": "wx_union_001",
                "nickname": "微信真实用户",
                "avatar": "https://img.example.test/wx.png",
            }

        with mock.patch.object(auth, "_oauth_fetch_profile", side_effect=fake_fetch):
            result = auth.oauth_callback(self.store, "wechat", "auth-code-1", state)
        self.assertEqual(result, {"ok": True, "status": "confirmed", "state": state, "provider": "wechat"})
        self.assertEqual(
            calls,
            [("wechat", "auth-code-1", "https://auth.example.test/api/auth/oauth/callback", "wx_test_appid", "wx_test_secret")],
        )
        row = self._one("SELECT * FROM oauth_states WHERE state = ?", (state,))
        self.assertEqual(row["status"], "confirmed")
        self.assertEqual(row["openid"], "wx_openid_001")
        self.assertEqual(row["nickname"], "微信真实用户")
        self.assertIsNotNone(row["user_id"])
        self.assertTrue(row["redirect"].startswith("lc:"))
        self.assertIsNotNone(row["confirmed_at"])
        self.assertEqual(auth.oauth_poll(self.store, state), {"status": "confirmed", "provider": "wechat"})

        ex = auth.oauth_exchange(self.store, state, "real-ua")
        user = ex["user"]
        self.assertEqual(user["id"], row["user_id"])
        self.assertEqual(user["name"], "微信真实用户")
        self.assertEqual(user["credits"], 500)
        self.assertEqual(user["avatar_color"], secure.pick_avatar_color("wx_openid_001"))
        self.assertFalse(user["has_password"])
        self.assertIsNone(user["email"])
        self.assertIsNone(user["phone"])
        ident = self._one("SELECT * FROM identities WHERE provider = 'wechat' AND openid = 'wx_openid_001'")
        self.assertIsNotNone(ident)
        self.assertEqual(ident["user_id"], user["id"])
        self.assertEqual(ident["nickname"], "微信真实用户")
        self.assertEqual(ident["avatar"], "https://img.example.test/wx.png")
        self.assertEqual(ident["unionid"], "wx_union_001")
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM credit_transactions WHERE user_id = ? AND title = ?", (user["id"], "新用户 · 扫码礼")), 1)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM users"), 1)

        # 第二次扫码（新 state、新授权码、同一 openid）→ 复用用户，不再送礼
        state2 = auth.oauth_start(self.store, "wechat")["state"]
        with mock.patch.object(
            auth,
            "_oauth_fetch_profile",
            return_value={
                "openid": "wx_openid_001",
                "unionid": "",
                "nickname": "微信真实用户改",
                "avatar": "https://img.example.test/wx2.png",
            },
        ):
            auth.oauth_callback(self.store, "wechat", "auth-code-2", state2)
        ex2 = auth.oauth_exchange(self.store, state2)
        self.assertEqual(ex2["user"]["id"], user["id"])
        self.assertEqual(ex2["user"]["credits"], 500)
        # 用户昵称保留（仅刷新第三方身份昵称/头像）
        self.assertEqual(ex2["user"]["name"], "微信真实用户")
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM users"), 1)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM credit_transactions WHERE user_id = ?", (user["id"],)), 1)
        ident2 = self._one("SELECT * FROM identities WHERE id = ?", (ident["id"],))
        self.assertEqual(ident2["nickname"], "微信真实用户改")
        self.assertEqual(ident2["avatar"], "https://img.example.test/wx2.png")
        self.assertEqual(ident2["unionid"], "wx_union_001")  # 空 unionid 不覆盖

    def test_real_callback_qq_creates_user(self):
        self._enable_real_oauth("qq")
        state = auth.oauth_start(self.store, "qq")["state"]
        profile = {"openid": "qq_openid_001", "unionid": "", "nickname": "QQ真实用户", "avatar": "https://img.example.test/qq.png"}
        with mock.patch.object(auth, "_oauth_fetch_profile", return_value=profile) as fetch:
            result = auth.oauth_callback(self.store, "qq", "qq-code-1", state, "https://ignored.example.test")
        self.assertEqual(result, {"ok": True, "status": "confirmed", "state": state, "provider": "qq"})
        self.assertEqual(fetch.call_args.args[0], "qq")
        self.assertEqual(fetch.call_args.args[1], "qq-code-1")
        # 优先使用 state 里保存的回调地址
        self.assertEqual(fetch.call_args.args[2], "https://auth.example.test/api/auth/oauth/callback")
        ex = auth.oauth_exchange(self.store, state)
        user = ex["user"]
        self.assertEqual(user["name"], "QQ真实用户")
        self.assertEqual(user["credits"], 500)
        self.assertEqual(user["avatar_color"], secure.pick_avatar_color("qq_openid_001"))
        ident = self._one("SELECT * FROM identities WHERE provider = 'qq' AND openid = 'qq_openid_001'")
        self.assertEqual(ident["user_id"], user["id"])
        self.assertEqual(ident["nickname"], "QQ真实用户")
        tx = self._one("SELECT * FROM credit_transactions WHERE user_id = ?", (user["id"],))
        self.assertEqual((tx["kind"], tx["amount"], tx["title"], tx["ref_type"]), ("grant", 500, "新用户 · 扫码礼", "oauth"))

    def test_callback_rejects_invalid_state_mode_and_provider(self):
        # 未知 state
        with mock.patch.object(auth, "_oauth_fetch_profile") as fetch:
            self._expect_error("OAUTH_NOT_FOUND", 404, auth.oauth_callback, self.store, "wechat", "code", "st_missing")
            self._expect_error("OAUTH_NOT_FOUND", 404, auth.oauth_callback, self.store, "wechat", "code", "")
            fetch.assert_not_called()
        # 沙箱 state 不能走真实回调
        sandbox_state = auth.oauth_start(self.store, "wechat")["state"]
        with mock.patch.object(auth, "_oauth_fetch_profile") as fetch:
            self._expect_error("OAUTH_FAILED", 400, auth.oauth_callback, self.store, "wechat", "code", sandbox_state)
            fetch.assert_not_called()
        # provider 不匹配（真实 state 上）
        self._enable_real_oauth("wechat")
        state = auth.oauth_start(self.store, "wechat")["state"]
        with mock.patch.object(auth, "_oauth_fetch_profile") as fetch:
            self._expect_error("OAUTH_FAILED", 400, auth.oauth_callback, self.store, "qq", "code", state)
            self._expect_error("OAUTH_FAILED", 400, auth.oauth_callback, self.store, "github", "code", state)
            fetch.assert_not_called()
        # 空 code → 400 并把 state 置 failed
        self._expect_error("OAUTH_FAILED", 400, auth.oauth_callback, self.store, "wechat", "", state)
        self.assertEqual(auth.oauth_poll(self.store, state), {"status": "failed", "provider": "wechat"})
        self._expect_error("OAUTH_FAILED", 409, auth.oauth_callback, self.store, "wechat", "code", state)
        # 过期 state → 410
        state2 = auth.oauth_start(self.store, "wechat")["state"]
        self._sql("UPDATE oauth_states SET expires_at = ? WHERE state = ?", (_iso_shift(-2), state2))
        self._expect_error("OAUTH_EXPIRED", 410, auth.oauth_callback, self.store, "wechat", "code", state2)
        self.assertEqual(auth.oauth_poll(self.store, state2), {"status": "expired", "provider": "wechat"})
        # 凭据被移除 → 400 且不发起上游请求
        state3 = auth.oauth_start(self.store, "wechat")["state"]
        os.environ.pop("ZC_WECHAT_APPID", None)
        os.environ.pop("ZC_WECHAT_SECRET", None)
        with mock.patch.object(auth, "_oauth_fetch_profile") as fetch:
            self._expect_error("OAUTH_FAILED", 400, auth.oauth_callback, self.store, "wechat", "code", state3)
            fetch.assert_not_called()

    def test_callback_upstream_failures_mark_state_failed(self):
        self._enable_real_oauth("wechat")
        state = auth.oauth_start(self.store, "wechat")["state"]

        def raise_api(*_args, **_kwargs):
            raise ApiError("OAUTH_FAILED", "微信授权服务异常，请稍后重试", 502, {"provider": "wechat"})

        with mock.patch.object(auth, "_oauth_fetch_profile", side_effect=raise_api):
            err = self._expect_error("OAUTH_FAILED", 502, auth.oauth_callback, self.store, "wechat", "bad-code", state)
        self.assertIn("授权服务异常", err.message)
        self.assertEqual(auth.oauth_poll(self.store, state), {"status": "failed", "provider": "wechat"})
        self._expect_error("OAUTH_FAILED", 409, auth.oauth_exchange, self.store, state)

        # 通用异常 → 502，不泄露底层错误文本
        state2 = auth.oauth_start(self.store, "wechat")["state"]
        with mock.patch.object(auth, "_oauth_fetch_profile", side_effect=RuntimeError("socket secret 10.0.0.1 refused")):
            err2 = self._expect_error("OAUTH_FAILED", 502, auth.oauth_callback, self.store, "wechat", "bad-code", state2)
        self.assertNotIn("socket secret", err2.message)
        self.assertNotIn("10.0.0.1", err2.message)
        self.assertEqual(auth.oauth_poll(self.store, state2), {"status": "failed", "provider": "wechat"})

        # 资料缺 openid → 502 + failed
        state3 = auth.oauth_start(self.store, "wechat")["state"]
        with mock.patch.object(auth, "_oauth_fetch_profile", return_value={"nickname": "无 openid"}):
            self._expect_error("OAUTH_FAILED", 502, auth.oauth_callback, self.store, "wechat", "code", state3)
        self.assertEqual(auth.oauth_poll(self.store, state3), {"status": "failed", "provider": "wechat"})

    def test_callback_replay_and_used_state(self):
        self._enable_real_oauth("wechat")
        state = auth.oauth_start(self.store, "wechat")["state"]
        profile = {"openid": "wx_replay_001", "unionid": "", "nickname": "重放用户", "avatar": ""}
        with mock.patch.object(auth, "_oauth_fetch_profile", return_value=profile):
            auth.oauth_callback(self.store, "wechat", "code-1", state)
            # 已 confirmed 的 state 重放回调 → 409，且不重复建号
            self._expect_error("OAUTH_USED", 409, auth.oauth_callback, self.store, "wechat", "code-2", state)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM users"), 1)
        auth.oauth_exchange(self.store, state)
        # 已 used 的 state 再回调 → 409
        with mock.patch.object(auth, "_oauth_fetch_profile") as fetch:
            self._expect_error("OAUTH_USED", 409, auth.oauth_callback, self.store, "wechat", "code-3", state)
            fetch.assert_not_called()

    def test_oauth_fetch_profile_wechat_parses_responses(self):
        with mock.patch.object(auth.urllib.request, "urlopen") as urlopen:
            urlopen.side_effect = [
                _Resp({"access_token": "wx-at", "openid": "wx-openid", "expires_in": 7200}),
                _Resp({"openid": "wx-openid", "nickname": "微信用户A", "headimgurl": "https://img/wx.jpg", "unionid": "wx-union"}),
            ]
            profile = auth._oauth_fetch_profile("wechat", "the-code", "https://cb.test/cb", "appid-1", "secret-1")
        self.assertEqual(
            profile,
            {"openid": "wx-openid", "unionid": "wx-union", "nickname": "微信用户A", "avatar": "https://img/wx.jpg"},
        )
        self.assertEqual(urlopen.call_count, 2)
        first_url = urlopen.call_args_list[0].args[0].full_url
        self.assertIn("https://api.weixin.qq.com/sns/oauth2/access_token?", first_url)
        self.assertIn("appid=appid-1", first_url)
        self.assertIn("secret=secret-1", first_url)
        self.assertIn("code=the-code", first_url)
        self.assertIn("grant_type=authorization_code", first_url)
        second_url = urlopen.call_args_list[1].args[0].full_url
        self.assertIn("https://api.weixin.qq.com/sns/userinfo?", second_url)
        self.assertIn("access_token=wx-at", second_url)
        self.assertIn("openid=wx-openid", second_url)

    def test_oauth_fetch_profile_qq_parses_callback_wrapped_me(self):
        with mock.patch.object(auth.urllib.request, "urlopen") as urlopen:
            urlopen.side_effect = [
                _Resp({"access_token": "qq-at", "expires_in": 7776000}),
                _Resp('callback( {"client_id":"qq-appid","openid":"qq-openid"} );'),
                _Resp(
                    {
                        "ret": 0,
                        "nickname": "QQ用户A",
                        "figureurl_qq_2": "https://img/qq2.jpg",
                        "figureurl_qq_1": "https://img/qq1.jpg",
                    }
                ),
            ]
            profile = auth._oauth_fetch_profile("qq", "qq-code", "https://cb.test/cb", "qq-appid", "qq-secret")
        self.assertEqual(
            profile,
            {"openid": "qq-openid", "unionid": "", "nickname": "QQ用户A", "avatar": "https://img/qq2.jpg"},
        )
        self.assertEqual(urlopen.call_count, 3)
        urls = [call.args[0].full_url for call in urlopen.call_args_list]
        self.assertIn("https://graph.qq.com/oauth2.0/token?", urls[0])
        self.assertIn("client_id=qq-appid", urls[0])
        self.assertIn("client_secret=qq-secret", urls[0])
        self.assertIn("code=qq-code", urls[0])
        self.assertIn("redirect_uri=https%3A%2F%2Fcb.test%2Fcb", urls[0])
        self.assertIn("https://graph.qq.com/oauth2.0/me?", urls[1])
        self.assertIn("access_token=qq-at", urls[1])
        self.assertIn("https://graph.qq.com/user/get_user_info?", urls[2])
        self.assertIn("oauth_consumer_key=qq-appid", urls[2])
        self.assertIn("openid=qq-openid", urls[2])

    def test_http_get_json_errors_do_not_leak_upstream_body(self):
        # HTTPError → 502 OAUTH_FAILED，带 upstream_status，不含上游响应体
        err_resp = urllib.error.HTTPError(
            "https://api.weixin.qq.com/x",
            500,
            "Internal Server Error",
            hdrs=None,
            fp=BytesIO(b'{"errcode":40029,"errmsg":"invalid code secret-detail"}'),
        )
        with mock.patch.object(auth.urllib.request, "urlopen", side_effect=err_resp):
            err = self._expect_error("OAUTH_FAILED", 502, auth._http_get_json, "https://api.weixin.qq.com/x", provider="wechat", label="微信")
        self.assertEqual(err.details, {"provider": "wechat", "upstream_status": 500})
        self.assertNotIn("secret-detail", err.message)
        self.assertNotIn("invalid code", json.dumps(err.details, ensure_ascii=False))
        # 网络异常 → 502，不泄露底层异常文本
        with mock.patch.object(auth.urllib.request, "urlopen", side_effect=urllib.error.URLError("connection refused 10.1.2.3")):
            err2 = self._expect_error("OAUTH_FAILED", 502, auth._http_get_json, "https://api.weixin.qq.com/x", provider="wechat", label="微信")
        self.assertEqual(err2.details, {"provider": "wechat"})
        self.assertNotIn("connection refused", err2.message)
        self.assertNotIn("10.1.2.3", err2.message)
        # 非 JSON / 非 dict → 502
        for body in ("<html>bad gateway</html>", "[1,2,3]"):
            with mock.patch.object(auth.urllib.request, "urlopen", return_value=_Resp(body)):
                self._expect_error("OAUTH_FAILED", 502, auth._http_get_json, "https://api.weixin.qq.com/x", provider="wechat", label="微信")

    def test_oauth_fetch_profile_missing_token_raises_502(self):
        with mock.patch.object(auth.urllib.request, "urlopen", return_value=_Resp({"errcode": 40029, "errmsg": "invalid code"})):
            self._expect_error("OAUTH_FAILED", 502, auth._oauth_fetch_profile, "wechat", "bad-code", "https://cb.test/cb", "appid-1", "secret-1")
        with mock.patch.object(auth.urllib.request, "urlopen", return_value=_Resp({"access_token": "qq-at"})):
            # me 接口缺 openid
            with mock.patch.object(auth.urllib.request, "urlopen") as urlopen:
                urlopen.side_effect = [
                    _Resp({"access_token": "qq-at"}),
                    _Resp({"client_id": "qq-appid"}),
                ]
                self._expect_error("OAUTH_FAILED", 502, auth._oauth_fetch_profile, "qq", "bad-code", "https://cb.test/cb", "qq-appid", "qq-secret")


# ===========================================================================
# 管理端用户管理
# ===========================================================================
class AdminTests(AuthTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.admin = self._make_admin()

    def test_admin_list_users_and_search(self):
        alice = self._register(email="alice@example.com", name="爱丽丝")
        bob = self._register(phone="13800138000", name="鲍勃")
        items = auth.admin_list_users(self.store)
        self.assertEqual({u["id"] for u in items}, {self.admin["id"], alice["id"], bob["id"]})
        for item in items:
            self.assertIn("project_count", item)
            self.assertIn("identities", item)
            self.assertNotIn("password_hash", item)
            self.assertEqual(item["project_count"], 0)
            self.assertIsInstance(item["identities"], list)
        by_id = {u["id"]: u for u in items}
        self.assertEqual(by_id[self.admin["id"]]["role"], "admin")
        self.assertEqual(by_id[alice["id"]]["email"], "alice@example.com")
        self.assertIsNone(by_id[alice["id"]]["phone"])
        self.assertEqual(by_id[bob["id"]]["phone"], "13800138000")
        self.assertIsNone(by_id[bob["id"]]["email"])
        # 搜索：邮箱（大小写不敏感）/ 昵称 / 手机号 / id / 无结果
        for q in ("ALICE@EXAMPLE", "爱丽丝", "alice"):
            found = auth.admin_list_users(self.store, q)
            self.assertEqual([u["id"] for u in found], [alice["id"]], f"q={q}")
        for q in ("13800138000", "1380013", "鲍勃"):
            found = auth.admin_list_users(self.store, q)
            self.assertEqual([u["id"] for u in found], [bob["id"]], f"q={q}")
        self.assertEqual([u["id"] for u in auth.admin_list_users(self.store, "admin@zhicheng")], [self.admin["id"]])
        self.assertEqual([u["id"] for u in auth.admin_list_users(self.store, alice["id"])], [alice["id"]])
        self.assertEqual(auth.admin_list_users(self.store, "不存在的人"), [])
        # 空查询等价于全量
        self.assertEqual(auth.admin_list_users(self.store, "   "), items)
        # LIKE 通配符被转义：'%' / 'a_b' 不匹配所有人（id 本身含 '_'，故不能用单个 '_' 验证）
        self.assertEqual(auth.admin_list_users(self.store, "%"), [])
        self.assertEqual(auth.admin_list_users(self.store, "a_b"), [])

    def test_admin_list_project_count(self):
        alice = self._register(email="alice@example.com", name="爱丽丝")
        # projects 实际列：id, code, data, settings, metadata_version, user_id, source_* , created_at, updated_at
        for pid, code in (("proj_v3_auth_1", "v3-auth-1"), ("proj_v3_auth_2", "v3-auth-2")):
            self._sql(
                "INSERT INTO projects(id, code, data, settings, metadata_version, user_id, created_at, updated_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (pid, code, "{}", "{}", 1, alice["id"], _iso_shift(-10), _iso_shift(-10)),
            )
        items = {u["id"]: u for u in auth.admin_list_users(self.store, "alice@example.com")}
        self.assertEqual(items[alice["id"]]["project_count"], 2)
        others = {u["id"]: u for u in auth.admin_list_users(self.store)}
        self.assertEqual(others[self.admin["id"]]["project_count"], 0)

    def test_admin_requires_enabled_admin(self):
        alice = self._register(email="alice@example.com", name="爱丽丝")
        for actor in (alice, alice["id"], "u_missing", None, ""):
            self._expect_error("FORBIDDEN", 403, auth.admin_update_user, self.store, alice["id"], {"credits": 999}, actor)
        # 被禁用的管理员同样不能操作
        admin2 = self._register(email="admin2@zhicheng.local", name="管理员二号")
        self._sql("UPDATE users SET role = 'admin' WHERE id = ?", (admin2["id"],))
        auth.admin_update_user(self.store, admin2["id"], {"status": "disabled"}, self.admin)
        self._expect_error("FORBIDDEN", 403, auth.admin_update_user, self.store, alice["id"], {"credits": 999}, admin2)
        self._expect_error("FORBIDDEN", 403, auth.admin_update_user, self.store, alice["id"], {"credits": 999}, admin2["id"])
        # 目标用户未被改动
        self.assertEqual(auth.get_user(self.store, alice["id"])["credits"], 200)

    def test_admin_self_actions_forbidden(self):
        for patch in (
            {"role": "user"},
            {"status": "disabled"},
            {"delete": True},
            {"role": "user", "status": "disabled"},
        ):
            self._expect_error("SELF_ACTION_FORBIDDEN", 403, auth.admin_update_user, self.store, self.admin["id"], patch, self.admin)
        # 自操作失败后管理员仍可用
        self.assertEqual(auth.get_user(self.store, self.admin["id"])["role"], "admin")
        self.assertEqual(auth.get_user(self.store, self.admin["id"])["status"], "active")
        # 改自己积分 / 重置密码 / 强制下线是允许的（不改 role/status）
        out = auth.admin_update_user(
            self.store,
            self.admin["id"],
            {"credits_delta": 10, "reset_password": True, "force_logout": True},
            self.admin,
        )
        self.assertEqual(out["id"], self.admin["id"])
        self.assertEqual(out["credits"], 210)
        self.assertEqual(out["role"], "admin")
        self.assertIn("temporary_password", out)

    def test_admin_disable_and_force_logout_clear_sessions(self):
        alice = self._register(email="alice@example.com", name="爱丽丝")
        s1 = auth.create_session(self.store, alice["id"], "ua-1")
        s2 = auth.create_session(self.store, alice["id"], "ua-2")
        out = auth.admin_update_user(self.store, alice["id"], {"force_logout": True}, self.admin)
        self.assertEqual(out["status"], "active")
        self.assertIsNone(auth.get_session(self.store, s1["token"]))
        self.assertIsNone(auth.get_session(self.store, s2["token"]))
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM sessions WHERE user_id = ?", (alice["id"],)), 0)

        # 禁用同样清会话；之后密码/验证码均不可登录；兼容 normal 别名
        s3 = auth.create_session(self.store, alice["id"], "ua-3")
        out2 = auth.admin_update_user(self.store, alice["id"], {"status": "disabled"}, self.admin)
        self.assertEqual(out2["status"], "disabled")
        self.assertIsNone(auth.get_session(self.store, s3["token"]))
        self._expect_error("ACCOUNT_DISABLED", 403, auth.login_password, self.store, "alice@example.com", "Passw0rd!")
        self._expect_error("INVALID_CREDENTIALS", 401, auth.login_password, self.store, "alice@example.com", "WrongPass1")
        out3 = auth.admin_update_user(self.store, alice["id"], {"status": "normal"}, self.admin)
        self.assertEqual(out3["status"], "active")
        self.assertEqual(auth.login_password(self.store, "alice@example.com", "Passw0rd!")["id"], alice["id"])

    def test_admin_role_change_controls_access(self):
        alice = self._register(email="alice@example.com", name="爱丽丝")
        self._expect_error("FORBIDDEN", 403, auth.admin_update_user, self.store, alice["id"], {"credits": 999}, alice)
        out = auth.admin_update_user(self.store, alice["id"], {"role": "admin"}, self.admin)
        self.assertEqual(out["role"], "admin")
        # 新管理员可以调积分（目标为自己，只改积分 → 允许）；改别人角色也允许
        bob = self._register(email="bob@example.com", name="鲍勃")
        out2 = auth.admin_update_user(self.store, bob["id"], {"role": "admin"}, alice)
        self.assertEqual(out2["role"], "admin")
        out3 = auth.admin_update_user(self.store, bob["id"], {"credits_delta": 30}, alice)
        self.assertEqual(out3["credits"], 230)
        # 降级后立即失去管理员权限（rbac 每次按 DB 校验）
        out4 = auth.admin_update_user(self.store, alice["id"], {"role": "user"}, self.admin)
        self.assertEqual(out4["role"], "user")
        self.assertEqual(auth.get_user(self.store, alice["id"])["role"], "user")
        self._expect_error("FORBIDDEN", 403, auth.admin_update_user, self.store, self.admin["id"], {"credits": 1}, alice)

    def test_admin_last_admin_guard(self):
        # 正常路径下 actor 必为启用中的管理员，LAST_ADMIN 不可达；
        # 用幽灵管理员（DB 中不存在、但 rbac 视为启用管理员）模拟「只剩被操作者一个管理员」。
        ghost = {
            "id": "u_ghost_admin",
            "name": "幽灵管理员",
            "email": "ghost@example.com",
            "phone": None,
            "password_hash": "",
            "role": "admin",
            "status": "active",
            "avatar_color": "#1F5F55",
            "bio": "",
            "credits": 0,
            "settings": "{}",
            "created_at": _iso_shift(-60),
            "last_login_at": None,
        }
        with mock.patch.object(auth, "_resolve_actor", return_value=ghost):
            for patch in ({"role": "user"}, {"status": "disabled"}, {"delete": True}):
                self._expect_error("LAST_ADMIN", 409, auth.admin_update_user, self.store, self.admin["id"], patch, "u_ghost_admin")
            self.assertEqual(auth.get_user(self.store, self.admin["id"])["role"], "admin")
            self.assertEqual(auth.get_user(self.store, self.admin["id"])["status"], "active")
            # 有第二个启用管理员后允许降级
            bob = self._register(email="bob@example.com", name="鲍勃")
            auth.admin_update_user(self.store, bob["id"], {"role": "admin"}, "u_ghost_admin")
            demoted = auth.admin_update_user(self.store, self.admin["id"], {"role": "user"}, "u_ghost_admin")
            self.assertEqual(demoted["role"], "user")
            # 但不能再把最后一个管理员（bob）降级
            self._expect_error("LAST_ADMIN", 409, auth.admin_update_user, self.store, bob["id"], {"role": "user"}, "u_ghost_admin")
            self.assertEqual(auth.get_user(self.store, bob["id"])["role"], "admin")

    def test_admin_credits_absolute_and_delta_with_ledger(self):
        alice = self._register(email="alice@example.com", name="爱丽丝")
        # 绝对值调整：200 → 500（+300 grant）
        out = auth.admin_update_user(self.store, alice["id"], {"credits": 500, "reason": "活动补偿"}, self.admin)
        self.assertEqual(out["credits"], 500)
        tx = self._one("SELECT * FROM credit_transactions WHERE user_id = ? ORDER BY rowid DESC LIMIT 1", (alice["id"],))
        self.assertEqual((tx["kind"], tx["amount"], tx["balance_after"], tx["ref_type"], tx["ref_id"]), ("grant", 300, 500, "admin", self.admin["id"]))
        self.assertEqual(tx["title"], "管理员调整积分（活动补偿）")

        # 增量调整：500 → 150（-350 consume）
        out2 = auth.admin_update_user(self.store, alice["id"], {"credits_delta": -350}, self.admin)
        self.assertEqual(out2["credits"], 150)
        tx2 = self._one("SELECT * FROM credit_transactions WHERE user_id = ? ORDER BY rowid DESC LIMIT 1", (alice["id"],))
        self.assertEqual((tx2["kind"], tx2["amount"], tx2["balance_after"]), ("consume", -350, 150))
        self.assertEqual(tx2["title"], "管理员调整积分")

        # 增量调整：150 → 150（0 不写流水）
        out3 = auth.admin_update_user(self.store, alice["id"], {"credits_delta": 0}, self.admin)
        self.assertEqual(out3["credits"], 150)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM credit_transactions WHERE user_id = ?", (alice["id"],)), 3)  # 注册礼 + 2 次调整

        # 增量调整：150 → 200.5 不接受；字符串整数可接受
        out4 = auth.admin_update_user(self.store, alice["id"], {"credits_delta": "50"}, self.admin)
        self.assertEqual(out4["credits"], 200)

        # 流水与余额对账：注册礼 200 + 300 - 350 + 50 = 200
        txs = self._all("SELECT * FROM credit_transactions WHERE user_id = ? ORDER BY rowid ASC", (alice["id"],))
        self.assertEqual(sum(t["amount"] for t in txs), 200)
        self.assertEqual(txs[-1]["balance_after"], 200)
        self.assertEqual(auth.get_user(self.store, alice["id"])["credits"], 200)
        self.assertEqual(txs[0]["title"], "新用户 · 注册礼")

        # 非法输入
        self._expect_error("VALIDATION_FAILED", 422, auth.admin_update_user, self.store, alice["id"], {"credits": 10, "credits_delta": 5}, self.admin)
        self._expect_error("VALIDATION_FAILED", 422, auth.admin_update_user, self.store, alice["id"], {"credits": "abc"}, self.admin)
        self._expect_error("VALIDATION_FAILED", 422, auth.admin_update_user, self.store, alice["id"], {"credits_delta": -9999}, self.admin)
        self._expect_error("VALIDATION_FAILED", 422, auth.admin_update_user, self.store, alice["id"], {"credits": 500, "credits_delta": 0}, self.admin)
        self.assertEqual(auth.get_user(self.store, alice["id"])["credits"], 200)

    def test_admin_reset_password_returns_temp_once(self):
        user = self._register(email="reset@example.com", name="重置用户")
        old_hash = self._one("SELECT password_hash FROM users WHERE id = ?", (user["id"],))["password_hash"]
        out = auth.admin_update_user(self.store, user["id"], {"reset_password": True}, self.admin)
        temp = out["temporary_password"]
        self.assertEqual(len(temp), 13)
        self.assertTrue(temp.startswith("Zc"))
        self.assertTrue(any(ch.isalpha() for ch in temp))
        self.assertTrue(any(ch.isdigit() for ch in temp))
        self.assertIsNone(secure.password_problem(temp))
        row = self._one("SELECT password_hash FROM users WHERE id = ?", (user["id"],))
        self.assertNotEqual(row["password_hash"], old_hash)
        self.assertTrue(secure.verify_password(temp, row["password_hash"]))
        # 旧密码失效，临时密码可登录
        self._expect_error("INVALID_CREDENTIALS", 401, auth.login_password, self.store, "reset@example.com", "Passw0rd!")
        logged = auth.login_password(self.store, "reset@example.com", temp)
        self.assertEqual(logged["id"], user["id"])
        self.assertNotIn("temporary_password", logged)
        # 临时密码明文只返回一次：后续读取接口不包含
        self.assertNotIn("temporary_password", auth.self_user(self.store, user["id"]))
        self.assertNotIn("temporary_password", auth.get_user(self.store, user["id"]))
        self.assertNotIn("temporary_password", auth.admin_list_users(self.store, "reset@example.com")[0])

    def test_admin_delete_anonymizes_and_cleans_up(self):
        auth.ensure_oauth_demo_users(self.store)
        self._sql("UPDATE users SET bio = '我是演示用户' WHERE id = 'u_wx_demo'")
        sess = auth.create_session(self.store, "u_wx_demo", "wx-ua")
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM identities WHERE user_id = 'u_wx_demo'"), 1)
        out = auth.admin_update_user(self.store, "u_wx_demo", {"delete": True, "reset_password": True}, self.admin)
        self.assertEqual(out["id"], "u_wx_demo")
        self.assertEqual(out["name"], "已注销用户")
        self.assertIsNone(out["email"])
        self.assertIsNone(out["phone"])
        self.assertEqual(out["role"], "user")
        self.assertEqual(out["status"], "disabled")
        self.assertEqual(out["bio"], "")
        self.assertEqual(out["avatar_color"], DEFAULT_AVATAR_COLOR)
        self.assertFalse(out["has_password"])
        self.assertIsNone(out["last_login_at"])
        self.assertEqual(out["identities"], [])
        self.assertEqual(out["credits"], 500)  # 未调积分则保留余额
        self.assertNotIn("temporary_password", out)  # 删除时不做密码重置
        row = self._one("SELECT * FROM users WHERE id = 'u_wx_demo'")
        self.assertEqual((row["password_hash"], row["settings"]), ("", "{}"))
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM identities WHERE user_id = 'u_wx_demo'"), 0)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM sessions WHERE user_id = 'u_wx_demo'"), 0)
        self.assertIsNone(auth.get_session(self.store, sess["token"]))
        # 流水（扫码礼）保留；不能登录；重复删除幂等
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM credit_transactions WHERE user_id = 'u_wx_demo' AND kind = 'grant'"), 1)
        self._expect_error("INVALID_CREDENTIALS", 401, auth.login_password, self.store, "u_wx_demo", "anything")
        again = auth.admin_update_user(self.store, "u_wx_demo", {"delete": True}, self.admin)
        self.assertEqual(again["name"], "已注销用户")
        self.assertEqual(again["identities"], [])
        self.assertEqual(again["credits"], 500)

    def test_admin_delete_with_credits_delta_writes_ledger(self):
        bob = self._register(email="bob@example.com", name="鲍勃")
        out = auth.admin_update_user(self.store, bob["id"], {"delete": True, "credits_delta": -50}, self.admin)
        self.assertEqual(out["credits"], 150)
        self.assertEqual(out["name"], "已注销用户")
        self.assertEqual(out["status"], "disabled")
        txs = self._all("SELECT * FROM credit_transactions WHERE user_id = ? ORDER BY rowid ASC", (bob["id"],))
        self.assertEqual(
            [(t["kind"], t["amount"], t["balance_after"], t["ref_type"], t["ref_id"]) for t in txs],
            [
                ("grant", 200, 200, "register", "bob@example.com"),
                ("consume", -50, 150, "admin", self.admin["id"]),
            ],
        )

    def test_admin_update_invalid_inputs_and_missing_target(self):
        alice = self._register(email="alice@example.com", name="爱丽丝")
        self._expect_error("USER_NOT_FOUND", 404, auth.admin_update_user, self.store, "u_missing", {"status": "disabled"}, self.admin)
        self._expect_error("USER_NOT_FOUND", 404, auth.admin_update_user, self.store, "", {"status": "disabled"}, self.admin)
        self._expect_error("VALIDATION_FAILED", 422, auth.admin_update_user, self.store, alice["id"], {"role": "root"}, self.admin)
        self._expect_error("VALIDATION_FAILED", 422, auth.admin_update_user, self.store, alice["id"], {"status": "banned"}, self.admin)
        self._expect_error("VALIDATION_FAILED", 422, auth.admin_update_user, self.store, alice["id"], "not-a-dict", self.admin)
        # 无操作 patch 不报错、不写流水
        out = auth.admin_update_user(self.store, alice["id"], {"reason": "仅记录"}, self.admin)
        self.assertEqual(out["credits"], 200)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM credit_transactions WHERE user_id = ?", (alice["id"],)), 1)

    def test_admin_overview_users(self):
        alice = self._register(email="alice@example.com", name="爱丽丝")
        bob = self._register(email="bob@example.com", name="鲍勃")
        old_user = self._register(email="old@example.com", name="旧活跃")
        self._sql("UPDATE users SET status = 'disabled' WHERE id = ?", (bob["id"],))

        # 今日活跃：admin 有活跃会话；alice 会话被登出；old_user 会话 last_seen 在 2 天前 / 已过期
        s_admin = auth.create_session(self.store, self.admin["id"], "admin-ua")
        s_alice = auth.create_session(self.store, alice["id"], "alice-ua")
        s_old = auth.create_session(self.store, old_user["id"], "old-ua")
        self._sql("UPDATE sessions SET last_seen_at = ? WHERE id = ?", (_iso_shift(-2 * 86400), s_old["session_id"]))
        s_expired = auth.create_session(self.store, old_user["id"], "exp-ua")
        self._sql(
            "UPDATE sessions SET expires_at = ?, last_seen_at = ? WHERE id = ?",
            (_iso_shift(-60), _iso_shift(-60), s_expired["session_id"]),
        )
        auth.delete_session(self.store, s_alice["token"])
        self._sql("UPDATE users SET created_at = ? WHERE id = ?", (_iso_shift(-2 * 86400), old_user["id"]))

        overview = auth.admin_overview_users(self.store)
        self.assertEqual(set(overview.keys()), {"total", "admin", "disabled", "online_today", "new_today"})
        self.assertEqual(overview, {"total": 4, "admin": 1, "disabled": 1, "online_today": 1, "new_today": 3})

        # 再提升一个管理员、禁用 alice → 计数变化
        auth.admin_update_user(self.store, alice["id"], {"role": "admin"}, self.admin)
        auth.admin_update_user(self.store, alice["id"], {"status": "disabled"}, self.admin)
        ov2 = auth.admin_overview_users(self.store)
        self.assertEqual((ov2["total"], ov2["admin"], ov2["disabled"], ov2["online_today"], ov2["new_today"]), (4, 2, 2, 1, 3))
        # 管理员自身会话保持在线
        self.assertIsNotNone(auth.get_session(self.store, s_admin["token"]))
        self.assertEqual(auth.admin_overview_users(self.store)["online_today"], 1)


# ===========================================================================
# 安全与辅助
# ===========================================================================
class SecurityHygieneTests(AuthTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.admin = self._make_admin()

    def test_no_sensitive_values_in_logs(self):
        logger = logging.getLogger()
        handler = _ListHandler()
        old_level = logger.level
        logger.addHandler(handler)
        logger.setLevel(logging.DEBUG)
        password = "S3cretPass!"
        try:
            with mock.patch.object(secure, "random_code", return_value="246813"):
                code = self._request_code("email", "log@example.com", "register")["dev_code"]
            user = auth.register_user(
                self.store,
                {"email": "log@example.com", "password": password, "name": "日志用户", "code": code},
            )
            session = auth.create_session(self.store, user["id"], "LogUA")
            self.assertIsNotNone(auth.get_session(self.store, session["token"]))
            self.assertEqual(auth.login_password(self.store, "log@example.com", password)["id"], user["id"])
            auth.delete_session(self.store, session["token"])
            start = auth.oauth_start(self.store, "wechat")
            auth.oauth_sandbox_confirm(self.store, start["state"])
            ex = auth.oauth_exchange(self.store, start["state"])
            out = auth.admin_update_user(self.store, user["id"], {"credits_delta": 5, "reset_password": True}, self.admin)
            temp = out["temporary_password"]
        finally:
            logger.removeHandler(handler)
            logger.setLevel(old_level)

        text = "\n".join(handler.records)
        self.assertTrue(handler.records, "未捕获到任何认证日志（日志名可能不在 root 传播链上）")
        for secret in (password, code, session["token"], session["csrf"], ex["session"]["token"], temp):
            self.assertNotIn(secret, text)
        self.assertNotIn("log@example.com", text)  # 日志只写掩码邮箱
        self.assertIn("l***g@example.com", text)

    def test_db_never_stores_plaintext_password_token_or_code(self):
        with mock.patch.object(secure, "random_code", return_value="246813"):
            code = self._request_code("email", "plain@example.com", "register")["dev_code"]
        user = auth.register_user(
            self.store,
            {"email": "plain@example.com", "password": "PlainPass9!", "name": "明文检查", "code": code},
        )
        session = auth.create_session(self.store, user["id"], "PlainUA")
        dump_parts = []
        for table in ("users", "identities", "sessions", "verification_codes", "oauth_states", "credit_transactions"):
            for row in self._all(f"SELECT * FROM {table}"):
                dump_parts.append(json.dumps(row, ensure_ascii=False, default=str))
        dump = "\n".join(dump_parts)
        self.assertNotIn("246813", dump)
        self.assertNotIn("PlainPass9!", dump)
        self.assertNotIn(session["token"], dump)
        # 存的是 hash
        self.assertIn(secure.hash_token(session["token"]), dump)
        self.assertIn(secure.hash_token("246813"), dump)

    def test_request_code_503_when_delivery_unconfigured(self):
        os.environ["ZC_AUTH_SANDBOX"] = "0"
        self.assertFalse(auth.sandbox_enabled())
        before = self._count("SELECT COUNT(*) AS c FROM verification_codes")
        err = self._expect_error("DELIVERY_NOT_CONFIGURED", 503, self._request_code, "email", "prod@example.com", "login")
        self.assertNotIn("prod@example.com", err.message)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM verification_codes"), before)
        self.assertEqual(self._count("SELECT COUNT(*) AS c FROM verification_codes WHERE target = ?", ("prod@example.com",)), 0)

        # ZC_ENV=production 同样视为非沙箱；显式 ZC_AUTH_SANDBOX=1 优先
        os.environ.pop("ZC_AUTH_SANDBOX", None)
        os.environ["ZC_ENV"] = "production"
        self.assertFalse(auth.sandbox_enabled())
        self._expect_error("DELIVERY_NOT_CONFIGURED", 503, self._request_code, "email", "prod@example.com", "login")
        os.environ["ZC_AUTH_SANDBOX"] = "1"
        self.assertTrue(auth.sandbox_enabled())
        self.assertTrue(self._request_code("email", "prod@example.com", "login")["sent"])
        os.environ.pop("ZC_AUTH_SANDBOX", None)
        os.environ["ZC_ENV"] = "development"
        self.assertTrue(auth.sandbox_enabled())

    def test_error_objects_do_not_echo_secrets(self):
        self._register(email="leak@example.com", name="泄露检查")
        err = self._expect_error("INVALID_CREDENTIALS", 401, auth.login_password, self.store, "leak@example.com", "SuperSecret1")
        payload = json.dumps(err.to_dict(), ensure_ascii=False)
        self.assertNotIn("SuperSecret1", payload)
        self.assertNotIn("leak@example.com", payload)

    def test_config_helpers(self):
        providers = auth.oauth_providers_config()
        self.assertEqual([p["key"] for p in providers], ["wechat", "qq"])
        self.assertEqual([p["label"] for p in providers], ["微信", "QQ"])
        self.assertTrue(all(p["sandbox"] and not p["configured"] for p in providers))
        self._enable_real_oauth("wechat")
        config = {p["key"]: p for p in auth.oauth_providers_config()}
        self.assertTrue(config["wechat"]["configured"])
        self.assertFalse(config["wechat"]["sandbox"])
        self.assertTrue(config["qq"]["sandbox"])
        self.assertFalse(config["qq"]["configured"])
        serialized = json.dumps(providers, ensure_ascii=False)
        self.assertNotIn("wx_test_secret", serialized)
        self.assertNotIn("wx_test_appid", serialized)
        # demo_accounts 仅沙箱展示用
        demo = auth.demo_accounts()
        self.assertEqual(len(demo), 2)
        self.assertEqual({item["email"] for item in demo}, {"demo@zhicheng.local", "admin@zhicheng.local"})
        for item in demo:
            self.assertIn("password", item)
            self.assertIsNone(secure.password_problem(item["password"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
