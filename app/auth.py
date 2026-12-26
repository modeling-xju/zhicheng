"""智程提示词工坊 V3 · 认证与账号模块（API-V3 §7）。

纯业务层：只读写 ``Store``，不碰 HTTP/Cookie/响应封装。由 ``server.py`` 接线：

* 登录/注册函数返回安全化的用户字典（或 ``(user, created)``），
  由 server 调 :func:`create_session` 并下发 Cookie；
* :func:`get_session` 只返回 ``{user, csrf, session_id}``，不含 Cookie 逻辑；
* 所有业务失败抛 :class:`app.errors.ApiError`（``code, message, status, details``）。

设计约束（与 lead / v3-commerce 对齐）：

* 会话 TTL = 14 天（``SESSION_TTL_DAYS = 14``），DB 的 ``sessions.expires_at`` 与
  Cookie Max-Age 由同一常量驱动；
* 验证码 6 位数字、10 分钟有效、同 target+purpose 30 秒重发冷却、最多 5 次尝试；
* ``oauth_states`` 用 ``status`` 列驱动状态机：``pending -> confirmed -> used``，
  另有 ``expired`` / ``failed``；一次性 ``login_code`` 不入库，存于
  ``redirect`` 的 ``lc:`` 前缀（保持 store.py 表结构不变）；
* 积分流水：注册礼/扫码礼写 ``grant``，管理员正向调整 ``grant``、负向 ``consume``，
  ``balance_after`` 为调整后余额；所有 ``users.credits`` 读改写都在
  ``store._lock`` 内的单事务完成（与 billing.py 约定一致）；
* 异常信息、返回值、HTML 页面中不出现密码、验证码、token 明文；
  日志只记录非敏感事件。
"""

from __future__ import annotations

import hmac
import html
import json
import logging
import math
import os
import re
import secrets
import sqlite3
import string
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from . import qr, rbac, secure
from .errors import ApiError
from .store import new_id, now_iso

logger = logging.getLogger("zhicheng.auth")

# ---------------------------------------------------------------------------
# 常量（server / 前端 / 测试可引用）
# ---------------------------------------------------------------------------

CODE_LENGTH = 6
CODE_TTL = 300               # 验证码有效期（秒）
CODE_COOLDOWN = 30           # 同 target+purpose 重发冷却（秒）
CODE_MAX_ATTEMPTS = 5        # 单条验证码最多尝试次数
SESSION_TTL_DAYS = 14        # DB 会话有效期（与 Cookie Max-Age 一致）
SESSION_TTL_SECONDS = SESSION_TTL_DAYS * 24 * 3600
OAUTH_STATE_TTL = 300        # 扫码 state 有效期（秒）
OAUTH_POLL_AFTER_MS = 1500   # 前端轮询间隔建议
OAUTH_LOGIN_CODE_PREFIX = "lc:"  # oauth_states.redirect 中的一次性登录码前缀
OAUTH_CALLBACK_PATH = "/api/auth/oauth/callback"
OAUTH_SANDBOX_PATH = "/api/auth/oauth/sandbox"
SESSION_COOKIE_NAME = "zc_session"
DEFAULT_BASE_URL = "http://127.0.0.1:8787"

CODE_PURPOSES = ("login", "register")
OAUTH_PROVIDERS = ("wechat", "qq")
PROVIDER_LABELS = {"wechat": "微信", "qq": "QQ"}

REGISTER_GIFT = 200
REGISTER_GIFT_TITLE = "新用户 · 注册礼"
OAUTH_GIFT = 500
OAUTH_GIFT_TITLE = "新用户 · 扫码礼"
ADMIN_ADJUST_TITLE = "管理员调整积分"

ROLES = ("user", "admin")
USER_STATUSES = ("active", "disabled")

NAME_MIN_LEN = 2
NAME_MAX_LEN = 24
BIO_MAX_LEN = 120
DEFAULT_AVATAR_COLOR = secure.avatar_colors()[0]

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+$")
_PHONE_RE = re.compile(r"^1[3-9]\d{9}$")

# 沙箱演示身份（首次登录建 u_wx_demo / u_qq_demo，并送 500「新用户 · 扫码礼」）
_OAUTH_DEMOS = {
    "wechat": {
        "user_id": "u_wx_demo",
        "openid": "wx_demo_openid",
        "nickname": "微信用户·拾光",
        "avatar_color": "#3E6B48",
    },
    "qq": {
        "user_id": "u_qq_demo",
        "openid": "qq_demo_openid",
        "nickname": "QQ用户·阿程",
        "avatar_color": "#4A5D7A",
    },
}

DEMO_ACCOUNTS = (
    {"role": "demo", "label": "演示用户", "email": "demo@zhicheng.local", "password": "Demo@123456"},
    {"role": "admin", "label": "管理员", "email": "admin@zhicheng.local", "password": "Admin@123456"},
)

_DUMMY_HASH = ""


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------


def _require_mapping(value) -> dict:
    if not isinstance(value, dict):
        raise ApiError("VALIDATION_FAILED", "请求体需为 JSON 对象", 422)
    return value


def _as_int(value, field: str) -> int:
    if isinstance(value, bool):
        raise ApiError("VALIDATION_FAILED", "积分必须为整数", 422, {"field": field})
    if isinstance(value, int):
        result = value
    elif isinstance(value, float) and value.is_integer():
        result = int(value)
    elif isinstance(value, str) and re.fullmatch(r"[+-]?\d{1,12}", value.strip()):
        result = int(value.strip())
    else:
        raise ApiError("VALIDATION_FAILED", "积分必须为整数", 422, {"field": field})
    if abs(result) > 10**9:
        raise ApiError("VALIDATION_FAILED", "积分超出允许范围", 422, {"field": field})
    return result


def _truthy(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return False


def _parse_dt(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("empty datetime")
    return datetime.fromisoformat(value.strip())


def _future_iso(seconds: int, base: str | None = None) -> str:
    anchor = _parse_dt(base if base is not None else now_iso())
    return (anchor + timedelta(seconds=seconds)).isoformat(timespec="seconds")


def _is_expired(expires_at: str, now: str | None = None) -> bool:
    """``expires_at <= now`` 即过期；时间不可解析时按过期处理（fail closed）。"""
    try:
        return _parse_dt(expires_at) <= _parse_dt(now if now is not None else now_iso())
    except (TypeError, ValueError):
        return True


def _clean_ua(ua) -> str:
    text = "".join(ch for ch in str(ua or "") if ch >= " " and ch != "\x7f").strip()
    return text[:255]


def _clean_display_name(raw, fallback: str) -> str:
    """第三方昵称：去控制字符、压空白，过短用 fallback，截断到 24。"""
    text = str(raw or "")
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) < NAME_MIN_LEN:
        text = fallback
    return text[:NAME_MAX_LEN]


def _clean_name(value) -> str:
    if not isinstance(value, str):
        raise ApiError("VALIDATION_FAILED", "昵称需为文本", 422, {"field": "name"})
    name = re.sub(r"[\x00-\x1f\x7f]+", " ", value)
    name = re.sub(r"\s+", " ", name).strip()
    if len(name) < NAME_MIN_LEN or len(name) > NAME_MAX_LEN:
        raise ApiError(
            "VALIDATION_FAILED",
            f"昵称长度需为 {NAME_MIN_LEN}–{NAME_MAX_LEN} 个字符",
            422,
            {"field": "name"},
        )
    return name


def _clean_bio(value) -> str:
    if not isinstance(value, str):
        raise ApiError("VALIDATION_FAILED", f"简介需为不超过 {BIO_MAX_LEN} 个字符的文本", 422, {"field": "bio"})
    bio = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if "\x00" in bio:
        raise ApiError("VALIDATION_FAILED", "简介包含非法字符", 422, {"field": "bio"})
    if len(bio) > BIO_MAX_LEN:
        raise ApiError("VALIDATION_FAILED", f"简介不能超过 {BIO_MAX_LEN} 个字符", 422, {"field": "bio"})
    return bio


def _default_name(target: str) -> str:
    """验证码自动建号的昵称：邮箱取本地部分后 4 位、手机取后 4 位（不足全取）。"""
    local = target.split("@", 1)[0] if "@" in target else target
    cleaned = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]", "", local)
    tail = cleaned[-4:] if len(cleaned) >= 4 else cleaned
    if not tail:
        tail = re.sub(r"\D", "", target)[-4:] or "新朋友"
    return ("用户" + tail)[:NAME_MAX_LEN]


def _norm_email(value, field: str = "email") -> str:
    if not isinstance(value, str):
        raise ApiError("VALIDATION_FAILED", "邮箱格式不正确", 422, {"field": field})
    email = value.strip().lower()
    if len(email) > 254 or not _EMAIL_RE.match(email):
        raise ApiError("VALIDATION_FAILED", "邮箱格式不正确", 422, {"field": field})
    return email


def _norm_phone(value, field: str = "phone") -> str:
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        raise ApiError("VALIDATION_FAILED", "手机号格式不正确，请输入 11 位大陆手机号", 422, {"field": field})
    phone = value.strip()
    if not _PHONE_RE.match(phone):
        raise ApiError("VALIDATION_FAILED", "手机号格式不正确，请输入 11 位大陆手机号", 422, {"field": field})
    return phone


def _norm_optional_email(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return _norm_email(value)


def _norm_optional_phone(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return _norm_phone(value)


def _norm_channel_target(channel, target) -> tuple[str, str]:
    ch = str(channel or "").strip().lower()
    if ch not in ("email", "phone"):
        raise ApiError("VALIDATION_FAILED", "验证码通道只能是 email 或 phone", 422, {"field": "channel"})
    if ch == "email":
        return ch, _norm_email(target, "target")
    return ch, _norm_phone(target, "target")


def _norm_account(account) -> tuple[str, str] | None:
    """把登录账号归一为 ("email"|"phone", 归一值)；无法识别时返回 None。"""
    if isinstance(account, int) and not isinstance(account, bool):
        account = str(account)
    if not isinstance(account, str):
        return None
    raw = account.strip()
    if not raw:
        return None
    if "@" in raw:
        email = raw.lower()
        if len(email) <= 254 and _EMAIL_RE.match(email):
            return ("email", email)
        return None
    if _PHONE_RE.match(raw):
        return ("phone", raw)
    return None


def _mask_target(channel: str, target: str) -> str:
    if channel == "email":
        return secure.mask_email(target)
    return secure.mask_phone(target)


# ---------------------------------------------------------------------------
# 运行模式 / OAuth 配置
# ---------------------------------------------------------------------------


def sandbox_enabled() -> bool:
    """验证码/OAuth 沙箱总开关。

    优先级：``ZC_AUTH_SANDBOX`` / ``ZC_SANDBOX``（显式布尔）→ ``ZC_ENV``/``ZC_APP_ENV``
    （production 视为非沙箱）→ 默认沙箱。真实外发通道本模块未实现，非沙箱时
    ``request_code`` 返回 503 DELIVERY_NOT_CONFIGURED。
    """
    for name in ("ZC_AUTH_SANDBOX", "ZC_SANDBOX"):
        raw = os.environ.get(name)
        if raw is not None and raw.strip() != "":
            return raw.strip().lower() not in ("0", "false", "no", "off")
    env = (os.environ.get("ZC_ENV") or os.environ.get("ZC_APP_ENV") or "").strip().lower()
    if env in ("prod", "production"):
        return False
    return True


def _delivery_mode(channel: str) -> str:
    """验证码投递通道：当前只实现沙箱；未配置/非沙箱一律视为未配置。"""
    return "sandbox" if sandbox_enabled() else "unconfigured"


def _provider_credentials(provider: str) -> tuple[str, str, bool]:
    if provider == "wechat":
        appid = (os.environ.get("ZC_WECHAT_APPID") or "").strip()
        secret = (os.environ.get("ZC_WECHAT_SECRET") or os.environ.get("ZC_WECHAT_APPSECRET") or "").strip()
    else:
        appid = (os.environ.get("ZC_QQ_APPID") or "").strip()
        secret = (os.environ.get("ZC_QQ_SECRET") or os.environ.get("ZC_QQ_APPKEY") or "").strip()
    return appid, secret, bool(appid and secret)


def _resolve_base_url(base_url: str = "") -> str:
    base = str(base_url or "").strip()
    if not base:
        base = (
            os.environ.get("ZC_OAUTH_REDIRECT_BASE")
            or os.environ.get("ZC_PUBLIC_BASE_URL")
            or os.environ.get("ZC_BASE_URL")
            or DEFAULT_BASE_URL
        ).strip()
    return base.rstrip("/") or DEFAULT_BASE_URL


def _callback_url(base_url: str = "") -> str:
    return _resolve_base_url(base_url) + OAUTH_CALLBACK_PATH


def _login_url(state: str) -> str:
    return f"{OAUTH_SANDBOX_PATH}?state={urllib.parse.quote(state, safe='')}"


def _authorize_url(provider: str, state: str, redirect_uri: str, appid: str) -> str:
    if provider == "wechat":
        params = urllib.parse.urlencode(
            {
                "appid": appid,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": "snsapi_login",
                "state": state,
            }
        )
        return "https://open.weixin.qq.com/connect/qrconnect?" + params + "#wechat_redirect"
    params = urllib.parse.urlencode(
        {
            "response_type": "code",
            "client_id": appid,
            "redirect_uri": redirect_uri,
            "state": state,
            "scope": "get_user_info",
        }
    )
    return "https://graph.qq.com/oauth2.0/authorize?" + params


def _sandbox_qr_payload(provider: str, state: str, base_url: str = "") -> str:
    base = _resolve_base_url(base_url)
    return f"{base}{_login_url(state)}&provider={urllib.parse.quote(provider, safe='')}"


def oauth_providers_config() -> list[dict]:
    """供 ``/api/auth/config`` 组装的渠道配置列表。"""
    items = []
    for provider in OAUTH_PROVIDERS:
        _appid, _secret, configured = _provider_credentials(provider)
        items.append(
            {
                "key": provider,
                "label": PROVIDER_LABELS[provider],
                "sandbox": not configured,
                "configured": configured,
            }
        )
    return items


def demo_accounts() -> list[dict]:
    """供 ``/api/auth/config`` 的 demo_accounts 使用（仅沙箱展示）。"""
    return [dict(item) for item in DEMO_ACCOUNTS]


# ---------------------------------------------------------------------------
# 用户视图与查询
# ---------------------------------------------------------------------------


def _safe_user(row: dict | None) -> dict | None:
    """内部用户行 → 安全用户字典（不含 password_hash / settings）。

    ``SelfUser`` = {id,name,email,phone,role,status,avatar_color,bio,credits,
    created_at,last_login_at,has_password}；``get_user`` 额外带 ``settings`` 字典，
    供 billing / executor 读取用户偏好。
    """
    if row is None:
        return None
    try:
        settings = json.loads(row["settings"] or "{}")
    except (TypeError, ValueError):
        settings = {}
    if not isinstance(settings, dict):
        settings = {}
    return {
        "id": row["id"],
        "name": row["name"] or "",
        "email": row["email"],
        "phone": row["phone"],
        "role": row["role"] or "user",
        "status": row["status"] or "active",
        "avatar_color": row["avatar_color"] or DEFAULT_AVATAR_COLOR,
        "bio": row["bio"] or "",
        "credits": int(row["credits"] or 0),
        "created_at": row["created_at"],
        "last_login_at": row["last_login_at"],
        "has_password": bool(row["password_hash"]),
        "settings": settings,
    }


def _user_row(store, uid) -> dict | None:
    uid = str(uid or "").strip()
    if not uid:
        return None
    with store._lock:
        row = store._conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    return dict(row) if row is not None else None


def _user_row_from_arg(store, user) -> dict | None:
    if isinstance(user, dict):
        uid = str(user.get("id") or "").strip()
    else:
        uid = str(user or "").strip()
    return _user_row(store, uid) if uid else None


def _find_user_row_by_account(store, account) -> dict | None:
    norm = _norm_account(account)
    if norm is None:
        return None
    channel, target = norm
    with store._lock:
        if channel == "email":
            row = store._conn.execute("SELECT * FROM users WHERE LOWER(email) = ?", (target,)).fetchone()
        else:
            row = store._conn.execute("SELECT * FROM users WHERE phone = ?", (target,)).fetchone()
    return dict(row) if row is not None else None


def get_user(store, uid) -> dict | None:
    """按 id 取安全用户字典（含 settings 字典）；不存在返回 None。"""
    return _safe_user(_user_row(store, uid))


def find_user(store, account) -> dict | None:
    """按邮箱 / 手机号查用户（大小写不敏感），查不到时兼容按 id 查。"""
    row = _find_user_row_by_account(store, account)
    if row is None:
        raw = str(account or "").strip() if account is not None else ""
        if raw and "@" not in raw and not _PHONE_RE.match(raw):
            row = _user_row(store, raw)
    return _safe_user(row)


def public_user(u) -> dict:
    """公开用户视图：{id, name, avatar_color, bio}。需传用户字典（get_user 返回值）。"""
    if not isinstance(u, dict):
        return {"id": None, "name": "", "avatar_color": DEFAULT_AVATAR_COLOR, "bio": ""}
    return {
        "id": u.get("id"),
        "name": u.get("name") or "",
        "avatar_color": u.get("avatar_color") or DEFAULT_AVATAR_COLOR,
        "bio": u.get("bio") or "",
    }


def self_user(store, u) -> dict:
    """SelfUser 视图：在安全用户字段基础上追加 identities 列表。"""
    row = _user_row_from_arg(store, u)
    if row is None:
        raise ApiError("USER_NOT_FOUND", "用户不存在", 404)
    user = _safe_user(row)
    with store._lock:
        fields = [
            dict(item)
            for item in store._conn.execute(
                "SELECT provider, created_at FROM identities WHERE user_id = ? ORDER BY created_at ASC, id ASC",
                (row["id"],),
            ).fetchall()
        ]
    user["identities"] = [
        {
            "provider": item["provider"],
            "label": PROVIDER_LABELS.get(item["provider"], item["provider"]),
            "bound_at": item["created_at"],
        }
        for item in fields
    ]
    return user


def _resolve_actor(store, actor) -> dict | None:
    if isinstance(actor, dict):
        uid = actor.get("id")
    else:
        uid = actor
    if not uid:
        return None
    return _user_row(store, str(uid))


def _account_disabled() -> ApiError:
    return ApiError("ACCOUNT_DISABLED", "账号已被禁用，请联系管理员", 403)


# ---------------------------------------------------------------------------
# 积分流水（与 billing.py 约定：正入负出，balance_after=调整后余额）
# ---------------------------------------------------------------------------


def _write_credit_tx(
    store,
    user_id: str,
    kind: str,
    amount: int,
    balance_after: int,
    title: str,
    ref_type: str | None = None,
    ref_id: str | None = None,
    created_at: str | None = None,
) -> None:
    """写一条 credit_transactions；调用方必须已持有 ``store._lock`` 且处在事务中。"""
    store._conn.execute(
        "INSERT INTO credit_transactions(user_id, kind, amount, balance_after, title, ref_type, ref_id, created_at) VALUES(?,?,?,?,?,?,?,?)",
        (user_id, kind, int(amount), int(balance_after), title, ref_type, ref_id, created_at or now_iso()),
    )


# ---------------------------------------------------------------------------
# 验证码
# ---------------------------------------------------------------------------


def _code_invalid() -> ApiError:
    return ApiError("CODE_INVALID", "验证码错误或已过期，请重新获取", 401)


def _verify_code_row(store, channel: str, target: str, purpose: str, code) -> int:
    """校验最新一条验证码；返回其 id。错误尝试会累加 attempts（最多 5 次）。"""
    candidate = "" if code is None else str(code).strip()
    now = now_iso()
    with store._lock:
        row = store._conn.execute(
            "SELECT * FROM verification_codes WHERE channel = ? AND target = ? AND purpose = ? ORDER BY id DESC LIMIT 1",
            (channel, target, purpose),
        ).fetchone()
        if row is None:
            raise _code_invalid()
        row = dict(row)
        if row["consumed_at"] or _is_expired(row["expires_at"], now):
            raise _code_invalid()
        attempts = int(row["attempts"] or 0)
        if attempts >= CODE_MAX_ATTEMPTS:
            raise ApiError("CODE_INVALID", "验证码尝试次数过多，请重新获取", 401)
        matches = bool(re.fullmatch(r"\d{6}", candidate)) and hmac.compare_digest(
            secure.hash_token(candidate), row["code_hash"] or ""
        )
        if not matches:
            with store._conn:
                store._conn.execute(
                    "UPDATE verification_codes SET attempts = attempts + 1 WHERE id = ?",
                    (row["id"],),
                )
            raise _code_invalid()
        return int(row["id"])


def _consume_code_in_tx(store, code_id: int, now: str) -> None:
    """在事务内一次性消费验证码；已被消费则抛 CODE_INVALID（触发回滚）。"""
    cur = store._conn.execute(
        "UPDATE verification_codes SET consumed_at = ? WHERE id = ? AND consumed_at IS NULL",
        (now, code_id),
    )
    if cur.rowcount != 1:
        raise _code_invalid()


def request_code(store, channel, target, purpose) -> dict:
    """发送验证码（开发/沙箱模式返回 dev_code；无外发通道）。

    * 冷却：同 channel+target+purpose 30 秒内只允许发一条（429 CODE_TOO_FREQUENT）；
    * 新码入库时把同 target+purpose 的未消费旧码置为已消费（只认最新一条）；
    * 非沙箱且无真实通道 → 503 DELIVERY_NOT_CONFIGURED。
    """
    ch, tgt = _norm_channel_target(channel, target)
    purpose_s = str(purpose or "").strip().lower()
    if purpose_s not in CODE_PURPOSES:
        raise ApiError("VALIDATION_FAILED", "验证码用途不正确，仅支持 login 或 register", 422, {"field": "purpose"})
    delivery = _delivery_mode(ch)
    if delivery != "sandbox":
        raise ApiError("DELIVERY_NOT_CONFIGURED", "验证码发送通道未配置，请联系管理员", 503, {"channel": ch})

    now = now_iso()
    code = secure.random_code(CODE_LENGTH)
    with store._lock:
        with store._conn:
            last = store._conn.execute(
                "SELECT id, created_at FROM verification_codes WHERE channel = ? AND target = ? AND purpose = ? ORDER BY id DESC LIMIT 1",
                (ch, tgt, purpose_s),
            ).fetchone()
            if last is not None:
                try:
                    elapsed = (_parse_dt(now) - _parse_dt(last["created_at"])).total_seconds()
                except (TypeError, ValueError):
                    elapsed = float(CODE_COOLDOWN)
                if elapsed < CODE_COOLDOWN:
                    retry_after = max(1, int(math.ceil(CODE_COOLDOWN - elapsed)))
                    raise ApiError(
                        "CODE_TOO_FREQUENT",
                        f"验证码发送过于频繁，请 {retry_after} 秒后再试",
                        429,
                        {"retry_after": retry_after},
                    )
            store._conn.execute(
                "UPDATE verification_codes SET consumed_at = ? WHERE channel = ? AND target = ? AND purpose = ? AND consumed_at IS NULL",
                (now, ch, tgt, purpose_s),
            )
            store._conn.execute(
                "INSERT INTO verification_codes(channel, target, purpose, code_hash, expires_at, attempts, created_at) VALUES(?,?,?,?,?,0,?)",
                (ch, tgt, purpose_s, secure.hash_token(code), _future_iso(CODE_TTL, now), now),
            )
    logger.info("verification code issued purpose=%s channel=%s target=%s", purpose_s, ch, _mask_target(ch, tgt))
    return {
        "ok": True,
        "sent": True,
        "channel": ch,
        "target_masked": _mask_target(ch, tgt),
        "expires_in": CODE_TTL,
        "delivery": "sandbox",
        "dev_code": code,
    }


# ---------------------------------------------------------------------------
# 注册 / 登录
# ---------------------------------------------------------------------------


def _create_user_locked(
    store,
    *,
    name: str,
    email: str | None = None,
    phone: str | None = None,
    password_hash: str = "",
    avatar_color: str | None = None,
    credits: int = 0,
    gift_title: str | None = None,
    gift_ref_type: str | None = None,
    gift_ref_id: str | None = None,
) -> dict:
    """在事务内建用户；``credits``>0 时写一条 grant 流水。返回新建的原始行。"""
    now = now_iso()
    uid = new_id("u")
    color = avatar_color or secure.pick_avatar_color(uid)
    store._conn.execute(
        "INSERT INTO users(id, name, email, phone, password_hash, role, status, avatar_color, credits, bio, settings, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (uid, name, email, phone, password_hash or "", "user", "active", color, int(credits), "", "{}", now),
    )
    if credits:
        _write_credit_tx(
            store,
            uid,
            "grant",
            int(credits),
            int(credits),
            gift_title or "新用户礼",
            gift_ref_type,
            gift_ref_id if gift_ref_id is not None else uid,
            now,
        )
    row = store._conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    return dict(row)


def register_user(store, body) -> dict:
    """邮箱/手机号 + 验证码 + 密码注册；初始 200 积分「新用户 · 注册礼」。"""
    data = _require_mapping(body)
    email = _norm_optional_email(data.get("email"))
    phone = _norm_optional_phone(data.get("phone"))
    if email is None and phone is None:
        raise ApiError("VALIDATION_FAILED", "请填写邮箱或手机号（二选一）", 422)
    if email is not None and phone is not None:
        raise ApiError("VALIDATION_FAILED", "邮箱与手机号只能填写一个", 422)
    channel, target = ("email", email) if email is not None else ("phone", phone)

    # 昵称可选：缺省按邮箱本地部分后 4 位 / 手机后 4 位生成（与验证码自动建号一致）
    raw_name = data.get("name", data.get("nickname"))
    if raw_name is None or (isinstance(raw_name, str) and not raw_name.strip()):
        name = _default_name(target)
    else:
        name = _clean_name(raw_name)

    password = data.get("password")
    if not isinstance(password, str):
        raise ApiError("VALIDATION_FAILED", "请设置密码", 422, {"field": "password"})
    problem = secure.password_problem(password)
    if problem:
        raise ApiError("VALIDATION_FAILED", problem, 422, {"field": "password"})
    password_hash = secure.hash_password(password)

    code_id = _verify_code_row(store, channel, target, "register", data.get("code"))
    now = now_iso()

    with store._lock:
        try:
            with store._conn:
                existing = _find_user_row_by_account(store, target)
                if existing is not None:
                    raise ApiError("ACCOUNT_EXISTS", "该邮箱/手机号已注册，请直接登录", 409)
                _consume_code_in_tx(store, code_id, now)
                row = _create_user_locked(
                    store,
                    name=name,
                    email=email,
                    phone=phone,
                    password_hash=password_hash,
                    credits=REGISTER_GIFT,
                    gift_title=REGISTER_GIFT_TITLE,
                    gift_ref_type="register",
                    gift_ref_id=target,
                )
        except sqlite3.IntegrityError:
            raise ApiError("ACCOUNT_EXISTS", "该邮箱/手机号已注册，请直接登录", 409) from None
    logger.info("user registered id=%s channel=%s", row["id"], channel)
    return _safe_user(row)


def _dummy_verify(password: str) -> None:
    """账号不存在时也做一次等价的 PBKDF2 校验，降低时序枚举风险。"""
    global _DUMMY_HASH
    if not _DUMMY_HASH:
        _DUMMY_HASH = secure.hash_password(secure.new_secret("dummy_", 16))
    if password:
        secure.verify_password(password, _DUMMY_HASH)


def login_password(store, account, password) -> dict:
    """账号（邮箱/手机号）+ 密码登录；失败统一 401 INVALID_CREDENTIALS（防枚举）。"""
    candidate = password if isinstance(password, str) else ""
    row = _find_user_row_by_account(store, account)
    if row is None or not row["password_hash"]:
        _dummy_verify(candidate)
        raise ApiError("INVALID_CREDENTIALS", "账号或密码错误", 401)
    if not secure.verify_password(candidate, row["password_hash"]):
        raise ApiError("INVALID_CREDENTIALS", "账号或密码错误", 401)
    if row["status"] != "active":
        raise _account_disabled()
    now = now_iso()
    with store._lock:
        with store._conn:
            store._conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now, row["id"]))
    fresh = _user_row(store, row["id"])
    logger.info("password login ok user_id=%s", row["id"])
    return _safe_user(fresh)


def login_code(store, channel, target, code) -> tuple[dict, bool]:
    """验证码登录；用户不存在则自动建号并送 200「新用户 · 注册礼」。

    返回 ``(user, created)``；账号被禁用抛 403 ACCOUNT_DISABLED；验证码错 401 CODE_INVALID。
    """
    ch, tgt = _norm_channel_target(channel, target)
    code_id = _verify_code_row(store, ch, tgt, "login", code)
    now = now_iso()
    created = False
    with store._lock:
        try:
            with store._conn:
                row = _find_user_row_by_account(store, tgt)
                if row is None:
                    created = True
                    row = _create_user_locked(
                        store,
                        name=_default_name(tgt),
                        email=tgt if ch == "email" else None,
                        phone=tgt if ch == "phone" else None,
                        password_hash="",
                        credits=REGISTER_GIFT,
                        gift_title=REGISTER_GIFT_TITLE,
                        gift_ref_type="register",
                        gift_ref_id=tgt,
                    )
                elif row["status"] != "active":
                    raise _account_disabled()
                _consume_code_in_tx(store, code_id, now)
                store._conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now, row["id"]))
                fresh = store._conn.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
        except sqlite3.IntegrityError:
            # 并发下同账号被另一请求抢先创建：回滚后按登录处理
            created = False
            with store._conn:
                row = _find_user_row_by_account(store, tgt)
                if row is None:
                    raise ApiError("INVALID_CREDENTIALS", "登录失败，请重试", 409) from None
                if row["status"] != "active":
                    raise _account_disabled()
                _consume_code_in_tx(store, code_id, now)
                store._conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now, row["id"]))
                fresh = store._conn.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
    logger.info("code login ok user_id=%s created=%s", fresh["id"], created)
    return _safe_user(dict(fresh)), created


# ---------------------------------------------------------------------------
# 会话（DB 存储；Cookie 由 server 下发）
# ---------------------------------------------------------------------------


def _build_session(store, uid: str, ua: str = "") -> dict:
    """在事务内创建会话并刷新 last_login_at；返回含明文 token 的一次性结果。"""
    now = now_iso()
    expires_at = _future_iso(SESSION_TTL_SECONDS, now)
    token = secure.new_secret("zcs_", 24)
    csrf = secure.new_secret("", 24)
    session_id = new_id("sess")
    store._conn.execute(
        "INSERT INTO sessions(id, user_id, token_hash, csrf_token, kind, user_agent, created_at, last_seen_at, expires_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (session_id, uid, secure.hash_token(token), csrf, "web", _clean_ua(ua), now, now, expires_at),
    )
    store._conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now, uid))
    return {"token": token, "csrf": csrf, "session_id": session_id, "expires_at": expires_at}


def create_session(store, uid, ua: str = "") -> dict:
    """为启用中的用户创建会话：``{token, csrf, session_id, expires_at}``。

    只存 ``hash_token(token)``；CSRF 随机独立；过期时间 14 天。
    """
    row = _user_row(store, uid)
    if row is None:
        raise ApiError("USER_NOT_FOUND", "用户不存在", 404)
    if row["status"] != "active":
        raise _account_disabled()
    now = now_iso()
    with store._lock:
        with store._conn:
            store._conn.execute("DELETE FROM sessions WHERE user_id = ? AND expires_at <= ?", (row["id"], now))
            return _build_session(store, row["id"], ua)


def get_session(store, token) -> dict | None:
    """解析会话 token → ``{user, csrf, session_id}``；过期/撤销/禁用/不存在返回 None。

    同时刷新 ``last_seen_at``（供 admin_overview_users.online_today 使用）。
    """
    raw = str(token or "").strip()
    if not raw:
        return None
    token_hash = secure.hash_token(raw)
    now = now_iso()
    with store._lock:
        row = store._conn.execute("SELECT * FROM sessions WHERE token_hash = ?", (token_hash,)).fetchone()
        if row is None:
            return None
        row = dict(row)
        if _is_expired(row["expires_at"], now):
            with store._conn:
                store._conn.execute("DELETE FROM sessions WHERE id = ?", (row["id"],))
            return None
        user_row = store._conn.execute("SELECT * FROM users WHERE id = ?", (row["user_id"],)).fetchone()
        if user_row is None:
            with store._conn:
                store._conn.execute("DELETE FROM sessions WHERE id = ?", (row["id"],))
            return None
        user_row = dict(user_row)
        if user_row["status"] != "active":
            with store._conn:
                store._conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_row["id"],))
            return None
        with store._conn:
            store._conn.execute("UPDATE sessions SET last_seen_at = ? WHERE id = ?", (now, row["id"]))
        return {"user": _safe_user(user_row), "csrf": row["csrf_token"], "session_id": row["id"]}


def delete_session(store, token) -> None:
    """删除会话（登出）；token 无效/不存在时静默成功。"""
    raw = str(token or "").strip()
    if not raw:
        return
    token_hash = secure.hash_token(raw)
    with store._lock:
        with store._conn:
            store._conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))


def list_sessions(store, uid, current_token=None) -> list[dict]:
    """用户的活跃会话列表；``current`` 由 current_token 的 hash 匹配得出。"""
    row = _user_row(store, uid)
    if row is None:
        raise ApiError("USER_NOT_FOUND", "用户不存在", 404)
    now = now_iso()
    current_hash = secure.hash_token(str(current_token)) if current_token else None
    with store._lock:
        with store._conn:
            store._conn.execute("DELETE FROM sessions WHERE user_id = ? AND expires_at <= ?", (row["id"], now))
        rows = store._conn.execute(
            "SELECT * FROM sessions WHERE user_id = ? ORDER BY created_at DESC, id DESC",
            (row["id"],),
        ).fetchall()
    items = []
    for item in rows:
        s = dict(item)
        if _is_expired(s["expires_at"], now):
            continue
        items.append(
            {
                "id": s["id"],
                "current": bool(current_hash and hmac.compare_digest(s["token_hash"], current_hash)),
                "created_at": s["created_at"],
                "last_seen_at": s["last_seen_at"],
                "expires_at": s["expires_at"],
                "user_agent": s["user_agent"] or "",
            }
        )
    return items


def revoke_session(store, uid, session_id) -> bool:
    """注销自己的某个会话；不存在或不属于该用户 → 404 SESSION_NOT_FOUND。"""
    sid = str(session_id or "").strip()
    owner = str(uid or "").strip()
    if not sid or not owner:
        raise ApiError("SESSION_NOT_FOUND", "会话不存在", 404)
    with store._lock:
        with store._conn:
            cur = store._conn.execute("DELETE FROM sessions WHERE id = ? AND user_id = ?", (sid, owner))
    if cur.rowcount != 1:
        raise ApiError("SESSION_NOT_FOUND", "会话不存在", 404)
    return True


def update_self(store, uid, body) -> dict:
    """更新自己的公开资料（name / bio / avatar_color），返回 SelfUser。"""
    data = _require_mapping(body)
    row = _user_row(store, uid)
    if row is None:
        raise ApiError("USER_NOT_FOUND", "用户不存在", 404)
    sets: list[str] = []
    params: list = []
    if "name" in data:
        sets.append("name = ?")
        params.append(_clean_name(data["name"]))
    if "bio" in data:
        sets.append("bio = ?")
        params.append(_clean_bio(data["bio"]))
    if "avatar_color" in data:
        color = data["avatar_color"]
        valid = secure.avatar_colors()
        if not isinstance(color, str) or color.strip() not in valid:
            raise ApiError("VALIDATION_FAILED", "头像颜色不在可选色板内", 422, {"field": "avatar_color"})
        sets.append("avatar_color = ?")
        params.append(color.strip())
    if sets:
        with store._lock:
            with store._conn:
                store._conn.execute(f"UPDATE users SET {', '.join(sets)} WHERE id = ?", (*params, row["id"]))
    return self_user(store, row["id"])


# ---------------------------------------------------------------------------
# 微信 / QQ 扫码登录
# ---------------------------------------------------------------------------


def _resolve_oauth_identity(
    store,
    provider: str,
    openid: str,
    *,
    nickname: str = "",
    avatar: str = "",
    unionid: str = "",
    avatar_color: str | None = None,
    user_id: str | None = None,
    allow_disabled: bool = False,
) -> tuple[dict, dict, bool]:
    """解析/创建第三方身份对应的用户（调用方已持有 ``store._lock`` 且在事务内）。

    返回 ``(user_row, identity_row, created)``。禁用用户抛 403 ACCOUNT_DISABLED
    （``allow_disabled=True`` 时用于 ensure_oauth_demo_users 幂等维护）。

    匹配顺序：``(provider, openid)`` 已有身份 → 指定 user_id → 新建用户。
    新建用户（无论是否指定 id）都会写一条 ``grant`` 500「新用户 · 扫码礼」。
    """
    label = PROVIDER_LABELS.get(provider, "第三方")
    fallback_name = f"{label}用户"
    display_name = _clean_display_name(nickname, fallback_name)
    now = now_iso()
    created = False

    ident = store._conn.execute(
        "SELECT * FROM identities WHERE provider = ? AND openid = ?",
        (provider, openid),
    ).fetchone()
    if ident is not None:
        ident = dict(ident)
        user_row = store._conn.execute("SELECT * FROM users WHERE id = ?", (ident["user_id"],)).fetchone()
        if user_row is None:
            raise ApiError("OAUTH_FAILED", "扫码账号关联异常，请重新扫码", 409, {"provider": provider})
        user_row = dict(user_row)
        if user_row["status"] != "active" and not allow_disabled:
            raise _account_disabled()
        _refresh_identity(store, ident["id"], display_name, avatar, unionid)
        ident = dict(store._conn.execute("SELECT * FROM identities WHERE id = ?", (ident["id"],)).fetchone())
        return user_row, ident, False

    user_row = None
    if user_id:
        found = store._conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if found is not None:
            user_row = dict(found)

    if user_row is not None:
        if user_row["status"] != "active" and not allow_disabled:
            raise _account_disabled()
    else:
        # 未绑定身份：新建用户并送 500 扫码礼（指定 id 时使用指定 id）
        uid = user_id or new_id("u")
        color = avatar_color or secure.pick_avatar_color(openid or uid)
        store._conn.execute(
            "INSERT INTO users(id, name, email, phone, password_hash, role, status, avatar_color, credits, bio, settings, created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (uid, display_name, None, None, "", "user", "active", color, OAUTH_GIFT, "", "{}", now),
        )
        _write_credit_tx(store, uid, "grant", OAUTH_GIFT, OAUTH_GIFT, OAUTH_GIFT_TITLE, "oauth", openid, now)
        user_row = dict(store._conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone())
        created = True
        logger.info("oauth user created id=%s provider=%s", uid, provider)

    # 绑定身份：identities 对 (user_id, provider) 也唯一；同用户同渠道已有身份时复用之
    bound = store._conn.execute(
        "SELECT * FROM identities WHERE user_id = ? AND provider = ?",
        (user_row["id"], provider),
    ).fetchone()
    if bound is not None:
        ident = dict(bound)
        _refresh_identity(store, ident["id"], display_name, avatar, unionid)
        ident = dict(store._conn.execute("SELECT * FROM identities WHERE id = ?", (ident["id"],)).fetchone())
        return user_row, ident, created

    identity_id = new_id("idn")
    try:
        store._conn.execute(
            "INSERT INTO identities(id, user_id, provider, openid, unionid, nickname, avatar, created_at) VALUES(?,?,?,?,?,?,?,?)",
            (identity_id, user_row["id"], provider, openid, unionid or "", display_name, avatar or "", now),
        )
    except sqlite3.IntegrityError:
        # 并发绑定冲突：以已存在的身份为准
        existing = store._conn.execute(
            "SELECT * FROM identities WHERE provider = ? AND openid = ?", (provider, openid)
        ).fetchone()
        if existing is None:
            existing = store._conn.execute(
                "SELECT * FROM identities WHERE user_id = ? AND provider = ?", (user_row["id"], provider)
            ).fetchone()
        if existing is None:
            raise
        ident = dict(existing)
        owner = store._conn.execute("SELECT * FROM users WHERE id = ?", (ident["user_id"],)).fetchone()
        return (dict(owner) if owner is not None else user_row), ident, created
    ident = dict(store._conn.execute("SELECT * FROM identities WHERE id = ?", (identity_id,)).fetchone())
    return user_row, ident, created


def _refresh_identity(store, identity_id: str, nickname: str, avatar: str, unionid: str) -> None:
    sets = ["nickname = ?"]
    params: list = [nickname]
    if avatar:
        sets.append("avatar = ?")
        params.append(avatar)
    if unionid:
        sets.append("unionid = ?")
        params.append(unionid)
    store._conn.execute(f"UPDATE identities SET {', '.join(sets)} WHERE id = ?", (*params, identity_id))


def ensure_oauth_demo_users(store) -> dict:
    """幂等创建/复用演示用户 u_wx_demo、u_qq_demo（昵称、头像色、500 积分仅首次）。"""
    result: dict[str, dict] = {}
    for attempt in range(2):
        try:
            with store._lock:
                with store._conn:
                    result = {}
                    for provider in OAUTH_PROVIDERS:
                        spec = _OAUTH_DEMOS[provider]
                        user_row, _ident, _created = _resolve_oauth_identity(
                            store,
                            provider,
                            spec["openid"],
                            nickname=spec["nickname"],
                            avatar_color=spec["avatar_color"],
                            user_id=spec["user_id"],
                            allow_disabled=True,
                        )
                        result[provider] = _safe_user(user_row)
            return result
        except sqlite3.IntegrityError:
            if attempt == 1:
                raise
            continue
    return result


def _state_row(store, state: str) -> dict | None:
    with store._lock:
        row = store._conn.execute("SELECT * FROM oauth_states WHERE state = ?", (state,)).fetchone()
    return dict(row) if row is not None else None


def _mark_state(store, state: str, status: str, from_statuses: tuple[str, ...]) -> None:
    marks = ",".join("?" for _ in from_statuses)
    with store._lock:
        with store._conn:
            store._conn.execute(
                f"UPDATE oauth_states SET status = ? WHERE state = ? AND status IN ({marks})",
                (status, state, *from_statuses),
            )


def _new_login_code() -> str:
    return secure.new_secret("", 16)


def oauth_start(store, provider, base_url: str = "") -> dict:
    """发起扫码登录：生成 state + 授权 URL / 沙箱二维码。"""
    p = _norm_provider(provider)
    spec = _OAUTH_DEMOS[p]
    appid, _secret, configured = _provider_credentials(p)
    state = secure.new_state()
    now = now_iso()
    expires_at = _future_iso(OAUTH_STATE_TTL, now)
    mode = "real" if configured else "sandbox"
    redirect = _callback_url(base_url) if configured else ""
    if configured:
        qr_payload = _authorize_url(p, state, redirect, appid)
        authorize_url = qr_payload
    else:
        # API-V3：沙箱模式下 authorize_url 与 qr_payload 相同（均指向本地模拟确认页）
        qr_payload = _sandbox_qr_payload(p, state, base_url)
        authorize_url = qr_payload
    qr_svg = qr.svg_data_uri(qr_payload)
    with store._lock:
        with store._conn:
            store._conn.execute(
                "INSERT INTO oauth_states(state, provider, mode, status, redirect, expires_at, created_at) VALUES(?,?,?,?,?,?,?)",
                (state, p, mode, "pending", redirect, expires_at, now),
            )
    return {
        "state": state,
        "provider": p,
        "mode": "qr",
        "sandbox": not configured,
        "qr_svg": qr_svg,
        "qr_payload": qr_payload,
        "authorize_url": authorize_url,
        "poll_after_ms": OAUTH_POLL_AFTER_MS,
        "expires_in": OAUTH_STATE_TTL,
        "demo_identity": {"nickname": spec["nickname"], "avatar_color": spec["avatar_color"]},
    }


def _norm_provider(provider) -> str:
    p = str(provider or "").strip().lower()
    if p not in OAUTH_PROVIDERS:
        raise ApiError("VALIDATION_FAILED", "不支持的登录渠道，仅支持 wechat 或 qq", 422, {"field": "provider"})
    return p


def oauth_poll(store, state) -> dict:
    """轮询扫码状态 → ``{status: pending|confirmed|expired|failed, provider}``。

    不返回 login_code；已使用（used）与不存在均视为 expired。
    """
    st = str(state or "").strip()
    row = _state_row(store, st) if st else None
    if row is None:
        return {"status": "expired", "provider": ""}
    provider = row["provider"]
    status = row["status"]
    if status in ("pending", "confirmed") and _is_expired(row["expires_at"]):
        _mark_state(store, st, "expired", ("pending", "confirmed"))
        status = "expired"
    if status not in ("pending", "confirmed", "expired", "failed"):
        status = "expired"
    return {"status": status, "provider": provider}


def oauth_sandbox_confirm(store, state) -> dict:
    """沙箱模式：模拟用户扫码确认 → 建/复用演示用户、发一次性 login_code、state=confirmed。

    返回 ``{ok, status:"confirmed", provider, login_url}``；重复确认幂等返回同一 login_url。
    """
    st = str(state or "").strip()
    if not st:
        raise ApiError("OAUTH_NOT_FOUND", "扫码会话不存在或已失效", 404)
    now = now_iso()
    with store._lock:
        row = _state_row(store, st)
        if row is None:
            raise ApiError("OAUTH_NOT_FOUND", "扫码会话不存在或已失效", 404)
        provider = row["provider"]
        status = row["status"]
        if status == "used":
            raise ApiError("OAUTH_USED", "该二维码已使用，请重新扫码", 409)
        if status == "failed":
            raise ApiError("OAUTH_FAILED", "扫码登录失败，请重新扫码", 409)
        if status == "expired" or _is_expired(row["expires_at"], now):
            if status in ("pending", "confirmed"):
                _mark_state(store, st, "expired", ("pending", "confirmed"))
            raise ApiError("OAUTH_EXPIRED", "二维码已过期，请重新扫码", 410)
        if status == "confirmed":
            return {
                "ok": True,
                "status": "confirmed",
                "provider": provider,
                "login_url": _login_url(st),
            }
        if status != "pending":
            raise ApiError("OAUTH_EXPIRED", "二维码已过期，请重新扫码", 410)
        if row["mode"] == "real":
            raise ApiError(
                "OAUTH_FAILED",
                "当前渠道为真实授权模式，请使用微信/QQ 扫码",
                409,
                {"provider": provider},
            )
        spec = _OAUTH_DEMOS.get(provider)
        if spec is None:
            raise ApiError("OAUTH_FAILED", "当前渠道不支持模拟确认", 409, {"provider": provider})
        try:
            with store._conn:
                cur_row = store._conn.execute(
                    "SELECT status, expires_at FROM oauth_states WHERE state = ?", (st,)
                ).fetchone()
                if cur_row is None:
                    raise ApiError("OAUTH_NOT_FOUND", "扫码会话不存在或已失效", 404)
                if cur_row["status"] == "used":
                    raise ApiError("OAUTH_USED", "该二维码已使用，请重新扫码", 409)
                if cur_row["status"] != "pending":
                    raise ApiError("OAUTH_USED", "该扫码请求已处理，请重新扫码", 409)
                now2 = now_iso()
                if _is_expired(cur_row["expires_at"], now2):
                    raise ApiError("OAUTH_EXPIRED", "二维码已过期，请重新扫码", 410)
                user_row, ident, _created = _resolve_oauth_identity(
                    store,
                    provider,
                    spec["openid"],
                    nickname=spec["nickname"],
                    avatar_color=spec["avatar_color"],
                    user_id=spec["user_id"],
                )
                login_code = _new_login_code()
                updated = store._conn.execute(
                    "UPDATE oauth_states SET status = 'confirmed', user_id = ?, openid = ?, nickname = ?, redirect = ?, confirmed_at = ? "
                    "WHERE state = ? AND status = 'pending'",
                    (
                        user_row["id"],
                        ident["openid"],
                        ident["nickname"] or spec["nickname"],
                        OAUTH_LOGIN_CODE_PREFIX + login_code,
                        now2,
                        st,
                    ),
                )
                if updated.rowcount != 1:
                    raise ApiError("OAUTH_USED", "该二维码已使用，请重新扫码", 409)
        except ApiError as exc:
            if exc.code == "ACCOUNT_DISABLED":
                _mark_state(store, st, "failed", ("pending",))
            elif exc.code == "OAUTH_EXPIRED":
                _mark_state(store, st, "expired", ("pending",))
            raise
        except sqlite3.IntegrityError:
            raise ApiError("OAUTH_FAILED", "扫码确认冲突，请重试", 409, {"provider": provider}) from None
    logger.info("oauth sandbox confirmed provider=%s user_id=%s", provider, user_row["id"])
    return {"ok": True, "status": "confirmed", "provider": provider, "login_url": _login_url(st)}


def oauth_exchange(store, state, ua: str = "") -> dict:
    """用已确认的 state 换取会话：校验一次性 login_code、消费 state、建会话。

    返回 ``{user, session}``；未确认 409 OAUTH_PENDING、已用 409 OAUTH_USED、
    过期 410 OAUTH_EXPIRED、禁用 403 ACCOUNT_DISABLED、失败 409 OAUTH_FAILED。
    """
    st = str(state or "").strip()
    if not st:
        raise ApiError("OAUTH_EXPIRED", "二维码已过期，请重新扫码", 410)
    now = now_iso()
    with store._lock:
        row = _state_row(store, st)
        if row is None:
            raise ApiError("OAUTH_EXPIRED", "二维码已过期，请重新扫码", 410)
        status = row["status"]
        if status == "used":
            raise ApiError("OAUTH_USED", "该二维码已使用，请重新扫码", 409)
        if status == "failed":
            raise ApiError("OAUTH_FAILED", "扫码登录失败，请重新扫码", 409)
        if status == "expired" or _is_expired(row["expires_at"], now):
            if status in ("pending", "confirmed"):
                _mark_state(store, st, "expired", ("pending", "confirmed"))
            raise ApiError("OAUTH_EXPIRED", "二维码已过期，请重新扫码", 410)
        if status == "pending":
            raise ApiError("OAUTH_PENDING", "尚未确认扫码，请稍候", 409)
        if status != "confirmed":
            raise ApiError("OAUTH_FAILED", "扫码状态异常，请重新扫码", 409)
        redirect_value = row["redirect"] or ""
        if not redirect_value.startswith(OAUTH_LOGIN_CODE_PREFIX):
            raise ApiError("OAUTH_FAILED", "扫码状态异常，请重新扫码", 409)
        login_code = redirect_value[len(OAUTH_LOGIN_CODE_PREFIX):]
        if not login_code:
            raise ApiError("OAUTH_FAILED", "扫码状态异常，请重新扫码", 409)
        provider = row["provider"]
        user_row = _user_row(store, row["user_id"]) if row["user_id"] else None
        try:
            with store._conn:
                if user_row is None:
                    openid = str(row["openid"] or "").strip()
                    if not openid:
                        raise ApiError("OAUTH_FAILED", "扫码状态异常，请重新扫码", 409)
                    user_row, _ident, _created = _resolve_oauth_identity(
                        store,
                        provider,
                        openid,
                        nickname=row["nickname"] or "",
                        user_id=row["user_id"] or None,
                    )
                if user_row["status"] != "active":
                    raise _account_disabled()
                cur = store._conn.execute(
                    "UPDATE oauth_states SET status = 'used' WHERE state = ? AND status = 'confirmed' AND redirect = ?",
                    (st, redirect_value),
                )
                if cur.rowcount != 1:
                    raise ApiError("OAUTH_USED", "该二维码已使用，请重新扫码", 409)
                session = _build_session(store, user_row["id"], ua)
                refreshed = store._conn.execute("SELECT * FROM users WHERE id = ?", (user_row["id"],)).fetchone()
        except ApiError as exc:
            if exc.code == "ACCOUNT_DISABLED":
                _mark_state(store, st, "failed", ("confirmed",))
            raise
    logger.info("oauth exchange ok provider=%s user_id=%s", provider, user_row["id"])
    return {"user": _safe_user(dict(refreshed)), "session": session}


def _http_get_json(url: str, *, provider: str = "", label: str = "第三方", timeout: float = 8.0) -> dict:
    """GET 一个 JSON 接口（QQ 的 callback(...) 包装也兼容）；失败抛 502 OAUTH_FAILED。"""
    req = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "zhicheng-prompt-workshop/3.0"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(2 * 1024 * 1024)
    except urllib.error.HTTPError as exc:
        raise ApiError(
            "OAUTH_FAILED",
            f"{label}授权失败，请重新扫码",
            502,
            {"provider": provider, "upstream_status": exc.code},
        ) from None
    except Exception:
        raise ApiError("OAUTH_FAILED", f"{label}授权失败，请重新扫码", 502, {"provider": provider}) from None
    try:
        text = raw.decode("utf-8", "replace").strip()
        try:
            data = json.loads(text)
        except ValueError:
            match = re.match(r"^callback\((.*)\)\s*;?\s*$", text, re.S)
            if match is None:
                raise
            data = json.loads(match.group(1))
    except ValueError:
        raise ApiError("OAUTH_FAILED", f"{label}授权失败，请重新扫码", 502, {"provider": provider}) from None
    if not isinstance(data, dict):
        raise ApiError("OAUTH_FAILED", f"{label}授权失败，请重新扫码", 502, {"provider": provider})
    return data


def _oauth_fetch_profile(provider: str, code: str, redirect_uri: str, appid: str, secret: str) -> dict:
    """用授权码向微信/QQ 换取用户资料（仅真实模式；测试不联网，注入替换本函数）。"""
    if provider == "wechat":
        query = urllib.parse.urlencode(
            {"appid": appid, "secret": secret, "code": code, "grant_type": "authorization_code"}
        )
        token_data = _http_get_json(
            "https://api.weixin.qq.com/sns/oauth2/access_token?" + query,
            provider=provider,
            label="微信",
        )
        access_token = str(token_data.get("access_token") or "").strip()
        openid = str(token_data.get("openid") or "").strip()
        if not access_token or not openid:
            raise ApiError("OAUTH_FAILED", "微信授权失败，请重新扫码", 502, {"provider": provider})
        info = _http_get_json(
            "https://api.weixin.qq.com/sns/userinfo?"
            + urllib.parse.urlencode({"access_token": access_token, "openid": openid, "lang": "zh_CN"}),
            provider=provider,
            label="微信",
        )
        return {
            "openid": str(info.get("openid") or openid).strip(),
            "unionid": str(info.get("unionid") or "").strip(),
            "nickname": str(info.get("nickname") or "").strip(),
            "avatar": str(info.get("headimgurl") or "").strip(),
        }

    query = urllib.parse.urlencode(
        {
            "grant_type": "authorization_code",
            "client_id": appid,
            "client_secret": secret,
            "code": code,
            "redirect_uri": redirect_uri,
            "fmt": "json",
        }
    )
    token_data = _http_get_json("https://graph.qq.com/oauth2.0/token?" + query, provider=provider, label="QQ")
    access_token = str(token_data.get("access_token") or "").strip()
    if not access_token:
        raise ApiError("OAUTH_FAILED", "QQ授权失败，请重新扫码", 502, {"provider": provider})
    me = _http_get_json(
        "https://graph.qq.com/oauth2.0/me?" + urllib.parse.urlencode({"access_token": access_token, "fmt": "json"}),
        provider=provider,
        label="QQ",
    )
    openid = str(me.get("openid") or "").strip()
    if not openid:
        raise ApiError("OAUTH_FAILED", "QQ授权失败，请重新扫码", 502, {"provider": provider})
    info = _http_get_json(
        "https://graph.qq.com/user/get_user_info?"
        + urllib.parse.urlencode(
            {"access_token": access_token, "oauth_consumer_key": appid, "openid": openid}
        ),
        provider=provider,
        label="QQ",
    )
    return {
        "openid": openid,
        "unionid": str(info.get("unionid") or "").strip(),
        "nickname": str(info.get("nickname") or "").strip(),
        "avatar": str(
            info.get("figureurl_qq_2") or info.get("figureurl_qq_1") or info.get("figureurl_2") or ""
        ).strip(),
    }


def oauth_callback(store, provider, code, state, base_url: str = "") -> dict:
    """真实授权回调：state 校验 → 用 code 换资料 → 绑定/建用户 → 置 confirmed。

    返回 ``{ok:true, status:"confirmed", state, provider}``；随后桌面端轮询到
    confirmed 再调 :func:`oauth_exchange` 换会话。失败抛 ApiError 并把 state 置 failed。
    """
    st = str(state or "").strip()
    if not st:
        raise ApiError("OAUTH_NOT_FOUND", "扫码会话不存在或已失效", 404)
    now = now_iso()
    row = _state_row(store, st)
    if row is None:
        raise ApiError("OAUTH_NOT_FOUND", "扫码会话不存在或已失效", 404)
    p = str(provider or "").strip().lower() or row["provider"]
    label = PROVIDER_LABELS.get(row["provider"], "第三方")
    if p != row["provider"] or p not in OAUTH_PROVIDERS:
        raise ApiError("OAUTH_FAILED", "授权渠道不匹配，请重新扫码", 400, {"provider": p})
    if row["mode"] != "real":
        raise ApiError("OAUTH_FAILED", "当前渠道未开启真实授权，请使用沙箱确认", 400, {"provider": p})
    status = row["status"]
    if status == "used":
        raise ApiError("OAUTH_USED", "该二维码已使用，请重新扫码", 409)
    if status == "failed":
        raise ApiError("OAUTH_FAILED", "扫码登录失败，请重新扫码", 409)
    if status == "confirmed":
        raise ApiError("OAUTH_USED", "该扫码请求已处理，请回到电脑端继续", 409)
    if status == "expired" or _is_expired(row["expires_at"], now):
        _mark_state(store, st, "expired", ("pending", "confirmed"))
        raise ApiError("OAUTH_EXPIRED", "二维码已过期，请重新扫码", 410)
    if status != "pending":
        raise ApiError("OAUTH_EXPIRED", "二维码已过期，请重新扫码", 410)

    appid, secret, configured = _provider_credentials(p)
    if not configured:
        raise ApiError("OAUTH_FAILED", f"未配置{label}授权，无法完成回调", 400, {"provider": p})
    code_s = str(code or "").strip()
    if not code_s:
        _mark_state(store, st, "failed", ("pending",))
        raise ApiError("OAUTH_FAILED", "授权未完成，请重新扫码", 400, {"provider": p})
    redirect_value = row["redirect"] or ""
    if redirect_value and not redirect_value.startswith(OAUTH_LOGIN_CODE_PREFIX):
        redirect_uri = redirect_value
    else:
        redirect_uri = _callback_url(base_url)
    try:
        profile = _oauth_fetch_profile(p, code_s, redirect_uri, appid, secret)
    except ApiError:
        _mark_state(store, st, "failed", ("pending",))
        raise
    except Exception:
        _mark_state(store, st, "failed", ("pending",))
        raise ApiError("OAUTH_FAILED", f"{label}授权失败，请重新扫码", 502, {"provider": p}) from None
    openid = str((profile or {}).get("openid") or "").strip()
    if not openid:
        _mark_state(store, st, "failed", ("pending",))
        raise ApiError("OAUTH_FAILED", f"{label}授权失败，请重新扫码", 502, {"provider": p})
    nickname = str(profile.get("nickname") or "").strip()
    avatar = str(profile.get("avatar") or "").strip()
    unionid = str(profile.get("unionid") or "").strip()

    with store._lock:
        try:
            with store._conn:
                cur_row = _state_row(store, st)
                if cur_row is None:
                    raise ApiError("OAUTH_NOT_FOUND", "扫码会话不存在或已失效", 404)
                if cur_row["status"] == "used":
                    raise ApiError("OAUTH_USED", "该二维码已使用，请重新扫码", 409)
                if cur_row["status"] == "failed":
                    raise ApiError("OAUTH_FAILED", "扫码登录失败，请重新扫码", 409)
                if cur_row["status"] != "pending":
                    raise ApiError("OAUTH_USED", "该扫码请求已处理，请回到电脑端继续", 409)
                now2 = now_iso()
                if _is_expired(cur_row["expires_at"], now2):
                    raise ApiError("OAUTH_EXPIRED", "二维码已过期，请重新扫码", 410)
                user_row, ident, _created = _resolve_oauth_identity(
                    store,
                    p,
                    openid,
                    nickname=nickname,
                    avatar=avatar,
                    unionid=unionid,
                    avatar_color=secure.pick_avatar_color(openid),
                )
                if user_row["status"] != "active":
                    raise _account_disabled()
                login_code = _new_login_code()
                updated = store._conn.execute(
                    "UPDATE oauth_states SET status = 'confirmed', user_id = ?, openid = ?, nickname = ?, redirect = ?, confirmed_at = ? "
                    "WHERE state = ? AND status = 'pending'",
                    (
                        user_row["id"],
                        ident["openid"],
                        ident["nickname"] or _clean_display_name(nickname, f"{label}用户"),
                        OAUTH_LOGIN_CODE_PREFIX + login_code,
                        now2,
                        st,
                    ),
                )
                if updated.rowcount != 1:
                    raise ApiError("OAUTH_USED", "该扫码请求已处理，请回到电脑端继续", 409)
        except ApiError as exc:
            if exc.code == "ACCOUNT_DISABLED":
                _mark_state(store, st, "failed", ("pending",))
            elif exc.code == "OAUTH_EXPIRED":
                _mark_state(store, st, "expired", ("pending",))
            raise
    logger.info("oauth callback ok provider=%s user_id=%s", p, user_row["id"])
    return {"ok": True, "status": "confirmed", "state": st, "provider": p}


# ---------------------------------------------------------------------------
# 沙箱确认页（GET /api/auth/oauth/sandbox?state=...）
# ---------------------------------------------------------------------------

_PAGE_HEAD = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>扫码确认 · 智程提示词工坊</title>
<style>
  :root { color-scheme: light; }
  * { box-sizing: border-box; }
  body { margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center; padding: 24px; background: #f3efe6; color: #1d2b26; font-family: "PingFang SC", "Microsoft YaHei", "Noto Sans SC", system-ui, sans-serif; }
  .card { width: 100%; max-width: 420px; background: #fffdf8; border: 1px solid #e4dbc9; border-radius: 20px; padding: 28px 26px 24px; box-shadow: 0 18px 48px rgba(29, 43, 38, 0.12); }
  .brand { font-size: 12px; letter-spacing: 0.14em; text-transform: uppercase; color: #7b6f5c; margin-bottom: 18px; }
  .avatar { width: 64px; height: 64px; border-radius: 18px; display: flex; align-items: center; justify-content: center; font-size: 28px; font-weight: 700; color: #fff; margin-bottom: 14px; }
  h1 { font-size: 21px; margin: 0 0 8px; }
  p { margin: 0 0 10px; line-height: 1.65; font-size: 14px; color: #4a554f; }
  .hint { font-size: 12px; color: #8a8375; }
  button { width: 100%; margin-top: 16px; padding: 13px 16px; border: 0; border-radius: 12px; background: #1f5f55; color: #fff; font-size: 15px; font-weight: 600; cursor: pointer; }
  button:disabled { opacity: 0.65; cursor: default; }
  .msg { min-height: 20px; margin-top: 10px; font-size: 13px; color: #b3402a; }
  .link { display: inline-block; margin-top: 14px; padding: 11px 18px; border-radius: 12px; background: #1f5f55; color: #fff; text-decoration: none; font-size: 14px; font-weight: 600; }
  .badge { display: inline-block; padding: 3px 10px; border-radius: 999px; background: #e8f1ec; color: #1f5f55; font-size: 12px; margin-bottom: 12px; }
  .badge.warn { background: #fbeee5; color: #b3402a; }
</style>
</head>
<body>
<main class="card">
  <div class="brand">智程提示词工坊 · 扫码登录</div>
__BODY__
</main>
__SCRIPT__
</body>
</html>
"""

_PAGE_SCRIPT = """<script>
(function () {
  var STATE = __STATE_JSON__;
  var LOGIN_URL = __LOGIN_URL_JSON__;
  var btn = document.getElementById("confirm");
  var msg = document.getElementById("msg");
  if (!btn) { return; }
  btn.addEventListener("click", function () {
    btn.disabled = true;
    btn.textContent = "确认中…";
    if (msg) { msg.textContent = ""; }
    fetch("/api/auth/oauth/sandbox/confirm", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ state: STATE })
    }).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        if (!res.ok) {
          var text = (data && data.error && data.error.message) || "确认失败，请重试";
          throw new Error(text);
        }
        return data;
      });
    }).then(function (data) {
      window.location.href = (data && data.login_url) || LOGIN_URL || "/";
    }).catch(function (err) {
      if (msg) { msg.textContent = (err && err.message) || "确认失败，请重试"; }
      btn.disabled = false;
      btn.textContent = "确认登录";
    });
  });
})();
</script>
"""


def _js_json(value) -> str:
    """安全嵌入 <script> 的 JSON 字面量（避免 </script> 提前闭合）。"""
    return json.dumps(value, ensure_ascii=False).replace("</", "<\\/")


def _page_avatar(color: str, initial: str) -> str:
    return (
        f'<div class="avatar" style="background:{html.escape(color or DEFAULT_AVATAR_COLOR, quote=True)}">'
        f"{html.escape(initial or '用')}</div>"
    )


def oauth_sandbox_page(store, state) -> str:
    """沙箱确认页 HTML（GET /api/auth/oauth/sandbox?state=...）。

    页面本身不含 login_code / token；确认按钮调用 ``POST /api/auth/oauth/sandbox/confirm``
    后跳转 login_url。已确认的 state 直接显示「返回登录页」。
    """
    st = str(state or "").strip()
    row = _state_row(store, st) if st else None
    label = PROVIDER_LABELS.get(row["provider"], "扫码") if row else "扫码"
    status = "not_found"
    login_url = "/"
    provider = row["provider"] if row else ""
    spec = _OAUTH_DEMOS.get(provider) if row else None
    if row is not None:
        status = row["status"]
        if status in ("pending", "confirmed") and _is_expired(row["expires_at"]):
            status = "expired"
        if status == "used":
            status = "expired"
        if status == "confirmed":
            login_url = _login_url(st)

    script = ""
    if status == "pending" and row is not None and row["mode"] == "real":
        body = "".join(
            [
                '<span class="badge">真实授权</span>',
                f"<h1>{html.escape(label)}扫码登录</h1>",
                f"<p>当前渠道已配置真实{html.escape(label)}授权，请使用{html.escape(label)}扫描电脑端二维码完成授权。</p>",
                f'<p class="hint">本页面仅用于沙箱演示模式，真实授权无需在此确认。</p>',
                '<a class="link" href="/">返回首页</a>',
            ]
        )
    elif status == "pending" and spec is not None and row is not None:
        nickname = spec["nickname"]
        body = "".join(
            [
                '<span class="badge">沙箱演示</span>',
                _page_avatar(spec["avatar_color"], nickname[:1]),
                "<h1>模拟扫码确认</h1>",
                f"<p>将使用演示身份 <strong>{html.escape(nickname)}</strong> 登录电脑端。</p>",
                f'<p class="hint">这是开发/演示环境：不会调用真实{html.escape(label)}授权，也不会向任何第三方发送数据。</p>',
                '<button id="confirm" type="button">确认登录</button>',
                '<p class="msg" id="msg" role="alert"></p>',
            ]
        )
        script = (
            _PAGE_SCRIPT.replace("__STATE_JSON__", _js_json(st))
            .replace("__LOGIN_URL_JSON__", _js_json(login_url))
        )
    elif status == "confirmed":
        nickname = (row["nickname"] if row else "") or (spec["nickname"] if spec else "用户")
        color = spec["avatar_color"] if spec else DEFAULT_AVATAR_COLOR
        body = "".join(
            [
                '<span class="badge">已确认</span>',
                _page_avatar(color, nickname[:1]),
                "<h1>已确认登录</h1>",
                "<p>电脑端正在完成登录。若当前就是登录设备，可点击下方按钮继续。</p>",
                f'<a class="link" href="{html.escape(login_url, quote=True)}">返回登录页</a>',
            ]
        )
    elif status == "failed":
        body = "".join(
            [
                '<span class="badge warn">已失效</span>',
                "<h1>扫码登录失败</h1>",
                "<p>本次扫码授权未完成，请回到电脑端重新获取二维码。</p>",
                '<a class="link" href="/">返回首页</a>',
            ]
        )
    elif status == "expired":
        body = "".join(
            [
                '<span class="badge warn">已失效</span>',
                "<h1>二维码已失效</h1>",
                "<p>该二维码已过期或已被使用，请回到电脑端重新获取二维码。</p>",
                '<a class="link" href="/">返回首页</a>',
            ]
        )
    else:
        body = "".join(
            [
                '<span class="badge warn">已失效</span>',
                "<h1>二维码已失效</h1>",
                "<p>扫码会话不存在或已失效，请回到电脑端重新获取二维码。</p>",
                '<a class="link" href="/">返回首页</a>',
            ]
        )
    return _PAGE_HEAD.replace("__BODY__", body).replace("__SCRIPT__", script)


# ---------------------------------------------------------------------------
# 管理端：用户列表 / 编辑 / 概览
# ---------------------------------------------------------------------------


def _require_admin(store, actor) -> tuple[dict | None, dict | None]:
    """返回 ``(actor_row, actor_view)``；非管理员抛 403。"""
    actor_row = _resolve_actor(store, actor)
    if not rbac.is_admin(actor_row):
        raise ApiError("FORBIDDEN", "需要管理员权限", 403)
    return actor_row, _safe_user(actor_row)


def admin_list_users(store, q: str = "") -> list[dict]:
    """用户列表/搜索：按 id / 昵称 / 邮箱 / 手机号模糊匹配；返回 SelfUser + project_count。"""
    needle = str(q or "").strip()
    clauses: list[str] = []
    params: list = []
    if needle:
        pattern = "%" + needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        clauses.append("(u.id LIKE ? ESCAPE '\\' OR u.name LIKE ? ESCAPE '\\' OR COALESCE(u.email, '') LIKE ? ESCAPE '\\' OR COALESCE(u.phone, '') LIKE ? ESCAPE '\\')")
        params.extend([pattern, pattern, pattern, pattern])
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    sql = (
        "SELECT u.*, (SELECT COUNT(*) FROM projects p WHERE p.user_id = u.id) AS project_count "
        "FROM users u" + where + " ORDER BY u.created_at DESC, u.id ASC"
    )
    with store._lock:
        rows = store._conn.execute(sql, params).fetchall()
    items: list[dict] = []
    for raw in rows:
        row = dict(raw)
        view = self_user(store, row["id"])
        view["project_count"] = int(row.get("project_count") or 0)
        items.append(view)
    return items


def _generate_temp_password() -> str:
    """生成满足强度要求的临时密码（12 位，含大小写字母与数字）。"""
    letters = "".join(secrets.choice(string.ascii_letters) for _ in range(5))
    digits = "".join(secrets.choice(string.digits) for _ in range(5))
    raw = list(letters + digits)
    secrets.SystemRandom().shuffle(raw)
    candidate = "Zc" + "".join(raw) + "9"
    if secure.password_problem(candidate):
        return "Zc" + secure.new_secret("", 8).replace("-", "a").replace("_", "b") + "9"
    return candidate


def admin_update_user(store, target_id, patch, actor) -> dict:
    """管理员修改用户；返回更新后的 SelfUser（含临时密码时附 ``temporary_password``）。

    支持字段：role、status（active/disabled，兼容 normal）、credits 或 credits_delta
    （写流水）、reset_password、force_logout、delete（匿名化并禁用）、reason（流水标题
    说明）。自操作（改自己 role/status、删除自己）→ 403 SELF_ACTION_FORBIDDEN；
    最后一个启用中的管理员被降级/禁用/删除 → 409 LAST_ADMIN。
    """
    actor_row, _actor_view = _require_admin(store, actor)
    data = _require_mapping(patch)
    target = _user_row(store, str(target_id or "").strip())
    if target is None:
        raise ApiError("USER_NOT_FOUND", "用户不存在", 404)
    actor_id = actor_row["id"]
    target_uid = target["id"]
    is_self = actor_id == target_uid

    delete = _truthy(data.get("delete"))
    force_logout = _truthy(data.get("force_logout"))
    reset_password = _truthy(data.get("reset_password"))

    new_role = target["role"] or "user"
    if data.get("role") is not None:
        role = str(data.get("role")).strip().lower()
        if role not in ROLES:
            raise ApiError("VALIDATION_FAILED", "角色只能是 user 或 admin", 422, {"field": "role"})
        new_role = role
    new_status = target["status"] or "active"
    if data.get("status") is not None:
        status = str(data.get("status")).strip().lower()
        if status == "normal":
            status = "active"
        if status not in USER_STATUSES:
            raise ApiError("VALIDATION_FAILED", "用户状态只能是 active 或 disabled", 422, {"field": "status"})
        new_status = status

    if delete:
        new_role = "user"
        new_status = "disabled"
    if is_self:
        if delete:
            raise ApiError("SELF_ACTION_FORBIDDEN", "不能删除自己的账号", 403)
        if new_role != (target["role"] or "user") or new_status != (target["status"] or "active"):
            raise ApiError("SELF_ACTION_FORBIDDEN", "不能修改自己的角色或状态", 403)

    # 积分调整
    old_credits = int(target["credits"] or 0)
    credits_given = data.get("credits") is not None
    delta_key = next((k for k in ("credits_delta", "credit_delta") if data.get(k) is not None), None)
    if credits_given and delta_key is not None:
        raise ApiError("VALIDATION_FAILED", "不能同时设置 credits 与 credits_delta", 422, {"field": "credits"})
    new_credits = old_credits
    if credits_given:
        new_credits = _as_int(data.get("credits"), "credits")
    elif delta_key is not None:
        new_credits = old_credits + _as_int(data.get(delta_key), "credits_delta")
    if new_credits < 0:
        raise ApiError("VALIDATION_FAILED", "积分不能为负数", 422, {"field": "credits"})
    credit_delta = new_credits - old_credits

    adjust_title = ADMIN_ADJUST_TITLE
    reason = data.get("reason")
    if isinstance(reason, str) and reason.strip():
        adjust_title = f"{ADMIN_ADJUST_TITLE}（{reason.strip()[:40]}）"

    # 临时密码
    temp_password: str | None = None
    new_hash: str | None = None
    if reset_password and not delete:
        temp_password = _generate_temp_password()
        new_hash = secure.hash_password(temp_password)
    if reset_password and delete:
        # 删除时不做密码重置（匿名化会清空 password_hash）
        temp_password = None

    now = now_iso()
    with store._lock:
        try:
            with store._conn:
                # 最后管理员保护：在事务内复查，避免并发降级/禁用导致 0 个可用管理员
                was_active_admin = (target["role"] == "admin") and (target["status"] == "active")
                will_active_admin = (new_role == "admin") and (new_status == "active")
                if was_active_admin and not will_active_admin:
                    others = store._conn.execute(
                        "SELECT COUNT(*) AS c FROM users WHERE role = 'admin' AND status = 'active' AND id != ?",
                        (target_uid,),
                    ).fetchone()
                    if int(others["c"] or 0) == 0:
                        raise ApiError("LAST_ADMIN", "至少保留 1 个启用中的管理员", 409)
                if delete:
                    store._conn.execute(
                        "UPDATE users SET role = ?, status = ?, credits = ?, name = ?, email = NULL, phone = NULL, "
                        "password_hash = '', bio = '', avatar_color = ?, settings = '{}', last_login_at = NULL WHERE id = ?",
                        (new_role, new_status, new_credits, "已注销用户", DEFAULT_AVATAR_COLOR, target_uid),
                    )
                    store._conn.execute("DELETE FROM identities WHERE user_id = ?", (target_uid,))
                    store._conn.execute("DELETE FROM sessions WHERE user_id = ?", (target_uid,))
                else:
                    sets = ["role = ?", "status = ?", "credits = ?"]
                    params: list = [new_role, new_status, new_credits]
                    if new_hash is not None:
                        sets.append("password_hash = ?")
                        params.append(new_hash)
                    store._conn.execute(
                        f"UPDATE users SET {', '.join(sets)} WHERE id = ?", (*params, target_uid)
                    )
                    if new_status == "disabled" or force_logout:
                        store._conn.execute("DELETE FROM sessions WHERE user_id = ?", (target_uid,))
                if credit_delta != 0:
                    kind = "grant" if credit_delta > 0 else "consume"
                    _write_credit_tx(
                        store,
                        target_uid,
                        kind,
                        credit_delta,
                        new_credits,
                        adjust_title,
                        "admin",
                        actor_id,
                        now,
                    )
        except sqlite3.IntegrityError:
            raise ApiError("VALIDATION_FAILED", "用户数据冲突，请检查邮箱/手机号是否重复", 422) from None
    updated = self_user(store, target_uid)
    if temp_password:
        updated["temporary_password"] = temp_password
    logger.info(
        "admin user updated actor=%s target=%s delete=%s role=%s status=%s credits_delta=%s reset_password=%s",
        actor_id,
        target_uid,
        delete,
        new_role,
        new_status,
        credit_delta,
        temp_password is not None,
    )
    return updated


def admin_overview_users(store) -> dict:
    """管理概览：total / admin / disabled / online_today / new_today。"""
    now = now_iso()
    today = now[:10]
    today_start = today + "T00:00:00"
    try:
        today_start = _parse_dt(now).replace(hour=0, minute=0, second=0, microsecond=0).isoformat(timespec="seconds")
    except ValueError:
        pass
    with store._lock:
        total = int(store._conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"] or 0)
        admins = int(
            store._conn.execute("SELECT COUNT(*) AS c FROM users WHERE role = 'admin'").fetchone()["c"] or 0
        )
        disabled = int(
            store._conn.execute("SELECT COUNT(*) AS c FROM users WHERE status = 'disabled'").fetchone()["c"] or 0
        )
        new_today = int(
            store._conn.execute("SELECT COUNT(*) AS c FROM users WHERE created_at >= ?", (today_start,)).fetchone()["c"]
            or 0
        )
        online_rows = store._conn.execute(
            "SELECT DISTINCT user_id FROM sessions WHERE expires_at > ? AND last_seen_at >= ?",
            (now, today_start),
        ).fetchall()
    return {
        "total": total,
        "admin": admins,
        "disabled": disabled,
        "online_today": len(online_rows),
        "new_today": new_today,
    }


__all__ = [
    # 常量
    "CODE_LENGTH",
    "CODE_TTL",
    "CODE_COOLDOWN",
    "CODE_MAX_ATTEMPTS",
    "SESSION_TTL_DAYS",
    "SESSION_TTL_SECONDS",
    "OAUTH_STATE_TTL",
    "OAUTH_POLL_AFTER_MS",
    "OAUTH_LOGIN_CODE_PREFIX",
    "OAUTH_CALLBACK_PATH",
    "OAUTH_SANDBOX_PATH",
    "SESSION_COOKIE_NAME",
    "DEFAULT_BASE_URL",
    "CODE_PURPOSES",
    "OAUTH_PROVIDERS",
    "PROVIDER_LABELS",
    "REGISTER_GIFT",
    "REGISTER_GIFT_TITLE",
    "OAUTH_GIFT",
    "OAUTH_GIFT_TITLE",
    "ADMIN_ADJUST_TITLE",
    "DEMO_ACCOUNTS",
    # 配置 / 工具
    "sandbox_enabled",
    "oauth_providers_config",
    "demo_accounts",
    # 用户
    "get_user",
    "find_user",
    "public_user",
    "self_user",
    "ensure_oauth_demo_users",
    # 验证码 / 注册 / 登录
    "request_code",
    "register_user",
    "login_password",
    "login_code",
    # 会话 / 资料
    "create_session",
    "get_session",
    "delete_session",
    "list_sessions",
    "revoke_session",
    "update_self",
    # 扫码登录
    "oauth_start",
    "oauth_poll",
    "oauth_sandbox_confirm",
    "oauth_exchange",
    "oauth_callback",
    "oauth_sandbox_page",
    # 管理端
    "admin_list_users",
    "admin_update_user",
    "admin_overview_users",
]
