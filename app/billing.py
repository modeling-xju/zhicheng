"""V3 钱包支付、积分计费、平台 API Key、Provider Key 与 AI 设置。

对应 ``docs/API-V3.md`` §4.1（钱包/订单/流水）、§4.2（平台 API Key）、
§4.3（Provider Key / AI 设置）与 §7（billing 函数契约）。本模块只写以下数据：

- ``orders``（创建 / 惰性过期 / 支付 / 取消）
- ``credit_transactions``（``kind='recharge'`` 充值到账、``kind='usage'`` 扣费）
- ``users.credits``（仅充值入账与扣费；不创建用户、不改其它用户列）
- ``users.settings``（仅合并写 AI 设置相关的 ``ai_mode`` / ``mode`` /
  ``provider_key_id`` / ``default_provider_key_id``，保留其它键）
- ``api_keys``、``provider_keys``

``provider_keys`` 表没有 ``is_default`` 列，默认模型 Key 记录在
``users.settings["default_provider_key_id"]``；列表输出时动态计算 ``is_default``。

支付边界（与 ``docs/API-V3.md`` §4.1 一致）：默认沙箱模式（``ZC_PAY_SANDBOX``
未关闭）只允许 ``confirm_order_paid(provider="sandbox")``，真实渠道回调一律
501 ``PAYMENT_NOT_CONFIGURED``；``ZC_PAY_SANDBOX=0`` 时接受真实渠道
``confirm_order_paid(provider=wechat|qq|alipay|bank, txn=...)``，但**当前为占位
实现，不校验商户签名/证书**——生产环境需接入各渠道签名校验后再开放真实回调。

返回结构对齐 API-V3 端点（供 server.py 直接接线）：

- ``create_order`` / ``get_order`` / ``cancel_order`` → order dict（``create_order`` /
  ``get_order`` 带 ``pay_url`` / ``qr_svg``；``list_orders`` 返回 list，不含 QR）
- ``confirm_order_paid`` → ``{ok, order, balance, transaction}``
- ``transactions`` → ``{items, total}``
- ``wallet`` → ``{balance, packages, methods, sandbox, recent_transactions,
  recent_orders, transactions, totals, ...}``
- ``create_api_key`` → ``{key, secret}``；``list_api_keys`` → ``{items, total}``；
  ``revoke_api_key`` → ``{ok, key}``
- ``list_provider_keys`` → ``{items, providers}``；``add_provider_key`` /
  ``update_provider_key`` → ``{provider_key}``；``delete_provider_key`` →
  ``{ok, default_provider_key_id}``
- ``get_ai_settings`` / ``set_ai_settings`` → AI 设置 dict（同时含 ``ai_mode`` 与
  ``mode``，兼容文档与任务消息两种字段名；``default_credential`` 不含密钥）
- ``admin_orders`` → ``{items, total, revenue_cents, revenue_yuan,
  revenue_cents_total, revenue_yuan_total}``；``admin_stats`` → 统计 dict
"""

from __future__ import annotations

import json
import math
import os
import re
import secrets
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote, urlsplit

from . import llm, qr, secure
from .errors import ApiError
from .store import new_id, now_iso

__all__ = [
    "YUAN_TO_CREDITS",
    "ORDER_TTL_MINUTES",
    "API_KEY_LIMIT",
    "PROVIDER_KEY_LIMIT",
    "PACKAGES",
    "METHODS",
    "BANK_DEMO",
    "packages",
    "methods",
    "sandbox_enabled",
    "config",
    "wallet",
    "create_order",
    "get_order",
    "list_orders",
    "confirm_order_paid",
    "cancel_order",
    "transactions",
    "charge_usage",
    "credit_usage_for_tokens",
    "CACHE_HIT_DISCOUNT",
    "usage_cost_credits",
    "usage_cost_without_cache",
    "usage_cache_savings",
    "cache_savings_credits",
    "create_api_key",
    "list_api_keys",
    "revoke_api_key",
    "authenticate_api_key",
    "list_provider_keys",
    "add_provider_key",
    "update_provider_key",
    "delete_provider_key",
    "get_provider_credential",
    "get_ai_settings",
    "set_ai_settings",
    "admin_orders",
    "admin_stats",
]

# ---------------------------------------------------------------------------
# 常量与配置
# ---------------------------------------------------------------------------

YUAN_TO_CREDITS = 100
ORDER_TTL_MINUTES = 30
API_KEY_LIMIT = 10
PROVIDER_KEY_LIMIT = 8
API_KEY_PREFIX = "zc_"
MAX_API_KEY_NAME = 40
MAX_PROVIDER_LABEL = 40
MAX_MODEL_NAME = 100
MAX_BASE_URL = 300
ALLOWED_SCOPES = ("read", "run")
DEFAULT_SCOPES = ("read", "run")
ALLOWED_AI_MODES = ("deterministic", "byok", "platform", "demo")
ORDER_STATUSES = ("pending", "paid", "cancelled", "expired")
ALLOWED_PAY_PROVIDERS = ("sandbox", "wechat", "qq", "alipay", "bank")
DEFAULT_PROVIDER_SETTING = "default_provider_key_id"

# 套餐（API-V3 §4.1；credits 为基础到账，bonus 为赠送，到账总数 = credits + bonus）
PACKAGES: list[dict[str, Any]] = [
    {"id": "p_start", "name": "起步包", "price_cents": 1000, "credits": 1000, "bonus": 0},
    {
        "id": "p_pro",
        "name": "进阶包",
        "price_cents": 3000,
        "credits": 3000,
        "bonus": 200,
        "tag": "最受欢迎",
    },
    {"id": "p_studio", "name": "工作室包", "price_cents": 5000, "credits": 5000, "bonus": 500},
    {
        "id": "p_team",
        "name": "团队包",
        "price_cents": 10000,
        "credits": 10000,
        "bonus": 1500,
        "tag": "最划算",
    },
]

# 支付方式（API-V3 §4.1；全部默认沙箱）
METHODS: list[dict[str, Any]] = [
    {"key": "wechat", "name": "微信支付", "kind": "qr"},
    {"key": "qq", "name": "QQ 钱包", "kind": "qr"},
    {"key": "alipay", "name": "支付宝", "kind": "qr"},
    {"key": "bank", "name": "银行卡", "kind": "bank"},
]

# 银行卡演示收款信息（沙箱；不产生真实扣款）
BANK_DEMO: dict[str, str] = {
    "bank_name": "智程演示银行",
    "account_name": "智程提示词工坊（演示）",
    "account_no": "6222 0000 0000 8888",
    "note": "演示收款信息：不会产生真实扣款，请勿向该账户转账",
}

_PAY_HINTS: dict[str, str] = {
    "wechat": "请使用微信扫一扫，在 30 分钟内完成支付；沙箱演示不会产生真实扣款。",
    "qq": "请使用 QQ 扫一扫，在 30 分钟内完成支付；沙箱演示不会产生真实扣款。",
    "alipay": "请使用支付宝扫一扫，在 30 分钟内完成支付；沙箱演示不会产生真实扣款。",
    "bank": "请按演示收款信息在 30 分钟内完成转账；沙箱演示不会产生真实扣款。",
}


def sandbox_enabled() -> bool:
    """沙箱支付是否开启（默认开启；``ZC_PAY_SANDBOX=0`` 关闭）。"""
    raw = (os.environ.get("ZC_PAY_SANDBOX") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off", "disabled")


def packages() -> list[dict]:
    """套餐列表（含派生字段 ``total_credits = credits + bonus``，即实际到账总数）。

    ``PACKAGES`` 中 ``credits`` 为基础到账、``bonus`` 为赠送（与 API-V3 表格一致）；
    下单/入账/seed 请使用 ``total_credits``（或 ``credits + bonus``）。
    """
    out: list[dict] = []
    for pkg in PACKAGES:
        item = dict(pkg)
        item["total_credits"] = int(pkg["credits"]) + int(pkg.get("bonus", 0) or 0)
        out.append(item)
    return out


def methods() -> list[dict]:
    """支付方式列表（全部默认沙箱，``sandbox`` 反映当前模式）。"""
    sandbox = sandbox_enabled()
    return [
        {
            "key": m["key"],
            "name": m["name"],
            "kind": m["kind"],
            "sandbox": sandbox,
            "hint": _PAY_HINTS.get(m["key"], ""),
        }
        for m in METHODS
    ]


def config() -> dict:
    """公开配置（供 ``GET /api/auth/config`` / 钱包页使用；不含任何密钥）。"""
    sandbox = sandbox_enabled()
    return {
        "sandbox": sandbox,
        "currency": "CNY",
        "yuan_to_credits": YUAN_TO_CREDITS,
        "order_ttl_minutes": ORDER_TTL_MINUTES,
        "packages": packages(),
        "methods": methods(),
        "payment_methods": methods(),
        "bank": dict(BANK_DEMO),
        "limits": {"api_keys": API_KEY_LIMIT, "provider_keys": PROVIDER_KEY_LIMIT},
        "features": {
            "billing": True,
            "wallet": True,
            "sandbox_payment": sandbox,
            "api_keys": True,
            "provider_keys": True,
            "ai": True,
        },
        "platform_available": llm.platform_available(),
    }


# ---------------------------------------------------------------------------
# 通用小工具
# ---------------------------------------------------------------------------


def _load_json_dict(raw) -> dict:
    if isinstance(raw, dict):
        return dict(raw)
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return dict(data) if isinstance(data, dict) else {}


def _read_settings(store, uid) -> dict:
    with store._lock:
        row = store._conn.execute(
            "SELECT settings FROM users WHERE id = ?", (uid,)
        ).fetchone()
    if row is None:
        return {}
    return _load_json_dict(row["settings"])


def _write_settings(store, uid, settings: dict) -> None:
    payload = json.dumps(settings, ensure_ascii=False)
    with store._conn:
        store._conn.execute(
            "UPDATE users SET settings = ? WHERE id = ?", (payload, uid)
        )


def _as_bool(value, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("1", "true", "yes", "on", "y"):
            return True
        if text in ("0", "false", "no", "off", "n", ""):
            return False
    return default


def _as_int(value, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _parse_dt(value) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.now().astimezone().tzinfo)
    return dt


def _now() -> datetime:
    return datetime.now().astimezone()


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def _is_overdue(expires_at, now: datetime | None = None) -> bool:
    exp = _parse_dt(expires_at)
    if exp is None:
        return False
    return (now or _now()) >= exp


def _require_user(store, uid, *, require_active: bool = False) -> dict:
    """校验用户存在（可选要求 active）；不存在抛 404 NOT_FOUND。"""
    if not uid or not isinstance(uid, str):
        raise ApiError("UNAUTHENTICATED", "请先登录后再操作", 401)
    with store._lock:
        row = store._conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    if row is None:
        raise ApiError("NOT_FOUND", "用户不存在", 404, {"user_id": uid})
    user = dict(row)
    if require_active and str(user.get("status") or "") != "active":
        raise ApiError(
            "ACCOUNT_DISABLED", "账号已被禁用，无法执行该操作", 403, {"user_id": uid}
        )
    return user


def _user_balance(store, uid) -> int:
    with store._lock:
        row = store._conn.execute(
            "SELECT credits FROM users WHERE id = ?", (uid,)
        ).fetchone()
    return _as_int(row["credits"], 0) if row is not None else 0


# ---------------------------------------------------------------------------
# 订单 / 流水视图
# ---------------------------------------------------------------------------


def _default_base_url(base_url) -> str:
    text = str(base_url or "").strip().rstrip("/")
    if not text:
        text = (
            os.environ.get("ZC_BASE_URL")
            or os.environ.get("ZC_PUBLIC_BASE_URL")
            or "http://127.0.0.1:8787"
        ).strip().rstrip("/")
    if "://" not in text:
        text = "http://" + text
    return text


def _find_package(package_id) -> dict | None:
    key = str(package_id or "").strip()
    for pkg in PACKAGES:
        if pkg["id"] == key:
            return pkg
    return None


def _find_method(method_key) -> dict | None:
    key = str(method_key or "").strip().lower()
    for method in METHODS:
        if method["key"] == key:
            return method
    return None


def _pay_hint(method_key: str, sandbox: bool) -> str:
    if sandbox:
        return _PAY_HINTS.get(method_key, "请在 30 分钟内完成支付；沙箱演示不会产生真实扣款。")
    base = {
        "wechat": "请使用微信扫一扫，在 30 分钟内完成支付。",
        "qq": "请使用 QQ 扫一扫，在 30 分钟内完成支付。",
        "alipay": "请使用支付宝扫一扫，在 30 分钟内完成支付。",
        "bank": "请在 30 分钟内完成转账。",
    }.get(method_key, "请在 30 分钟内完成支付。")
    return base


def _order_view(row, *, with_qr: bool = False) -> dict:
    meta = _load_json_dict(row["meta"])
    status = str(row["status"] or "")
    credits = _as_int(row["credits"], 0)
    bonus = _as_int(meta.get("bonus"), 0)
    base_credits = _as_int(meta.get("base_credits"), max(0, credits - bonus))
    pay_url = str(row["qr_payload"] or meta.get("pay_url") or "")
    view: dict[str, Any] = {
        "id": row["id"],
        "package_id": row["package_id"],
        "title": row["title"],
        "amount_cents": _as_int(row["amount_cents"], 0),
        "credits": credits,
        "bonus": bonus,
        "base_credits": base_credits,
        "method": row["method"],
        "status": status,
        "qr_payload": pay_url,
        "pay_url": pay_url,
        "pay_hint": str(meta.get("pay_hint") or ""),
        "sandbox": _as_bool(meta.get("sandbox"), sandbox_enabled()),
        "created_at": row["created_at"],
        "expires_at": row["expires_at"],
    }
    if meta.get("bank"):
        view["bank"] = meta["bank"]
    if row["paid_at"]:
        view["paid_at"] = row["paid_at"]
    if row["provider_txn"]:
        view["provider_txn"] = row["provider_txn"]
    if with_qr and status == "pending" and pay_url:
        try:
            view["qr_svg"] = qr.svg_data_uri(pay_url)
        except Exception:  # pragma: no cover - QR 生成失败不应阻塞下单
            view["qr_svg"] = ""
    return view


def _tx_view(row) -> dict:
    return {
        "id": row["id"],
        "kind": row["kind"],
        "amount": _as_int(row["amount"], 0),
        "balance_after": _as_int(row["balance_after"], 0),
        "title": row["title"],
        "ref_type": row["ref_type"],
        "ref_id": row["ref_id"],
        "created_at": row["created_at"],
    }


# ---------------------------------------------------------------------------
# 惰性过期
# ---------------------------------------------------------------------------


def _expire_overdue(store, user_id: str | None = None) -> int:
    """把已超过 expires_at 的 pending 订单惰性置为 expired（需在锁内或自行加锁）。"""
    now = _now()
    with store._lock:
        if user_id:
            rows = store._conn.execute(
                "SELECT id, expires_at FROM orders WHERE status = 'pending' AND user_id = ?",
                (user_id,),
            ).fetchall()
        else:
            rows = store._conn.execute(
                "SELECT id, expires_at FROM orders WHERE status = 'pending'"
            ).fetchall()
        ids = [r["id"] for r in rows if _is_overdue(r["expires_at"], now)]
        if ids:
            marks = ",".join("?" for _ in ids)
            with store._conn:
                store._conn.execute(
                    f"UPDATE orders SET status = 'expired' WHERE status = 'pending' AND id IN ({marks})",
                    ids,
                )
        return len(ids)


def _refresh_order_row(store, row):
    """单订单惰性过期：pending 且已超时则落库为 expired 并返回刷新后的行。"""
    if row is None:
        return None
    if str(row["status"] or "") == "pending" and _is_overdue(row["expires_at"]):
        with store._lock:
            with store._conn:
                store._conn.execute(
                    "UPDATE orders SET status = 'expired' WHERE id = ? AND status = 'pending'",
                    (row["id"],),
                )
            row = store._conn.execute(
                "SELECT * FROM orders WHERE id = ?", (row["id"],)
            ).fetchone()
    return row


# ---------------------------------------------------------------------------
# 钱包
# ---------------------------------------------------------------------------


def wallet(store, uid) -> dict:
    """``GET /api/wallet`` 数据：余额、套餐、支付方式、近期流水/订单与汇总。"""
    user = _require_user(store, uid)
    balance = _as_int(user.get("credits"), 0)
    sandbox = sandbox_enabled()

    with store._lock:
        _expire_overdue(store, user_id=uid)
        order_rows = store._conn.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 5",
            (uid,),
        ).fetchall()
        tx_rows = store._conn.execute(
            "SELECT * FROM credit_transactions WHERE user_id = ? ORDER BY created_at DESC, rowid DESC",
            (uid,),
        ).fetchall()
        tx_recent = tx_rows[:10]
        tx_total_row = store._conn.execute(
            "SELECT COUNT(*) AS c FROM credit_transactions WHERE user_id = ?", (uid,)
        ).fetchone()
        pending_row = store._conn.execute(
            "SELECT COUNT(*) AS c FROM orders WHERE user_id = ? AND status = 'pending'",
            (uid,),
        ).fetchone()
        paid_row = store._conn.execute(
            "SELECT COUNT(*) AS c, COALESCE(SUM(amount_cents), 0) AS s FROM orders WHERE user_id = ? AND status = 'paid'",
            (uid,),
        ).fetchone()
        paid_meta_rows = store._conn.execute(
            "SELECT meta FROM orders WHERE user_id = ? AND status = 'paid'", (uid,)
        ).fetchall()

    totals: dict[str, Any] = {
        "total_recharged": 0,  # 累计充值到账积分（kind='recharge' 正数合计）
        "total_granted": 0,  # 累计赠送/调增积分（kind='grant' 正数合计）
        "total_spent": 0,  # 累计消耗积分（usage + consume 负数绝对值）
        "total_refunded": 0,  # 累计退款积分（kind='refund' 正数合计）
        "total_bonus": 0,  # 已支付订单的充值赠送积分合计
        "recharged_cents": _as_int(paid_row["s"], 0),
        "total_recharged_cents": _as_int(paid_row["s"], 0),
        "total_recharged_yuan": round(_as_int(paid_row["s"], 0) / 100.0, 2),
        "orders_paid": _as_int(paid_row["c"], 0),
        "orders_pending": _as_int(pending_row["c"], 0),
    }
    for row in tx_rows:
        kind = str(row["kind"] or "")
        amount = _as_int(row["amount"], 0)
        if kind == "recharge" and amount > 0:
            totals["total_recharged"] += amount
        elif kind == "grant" and amount > 0:
            totals["total_granted"] += amount
        elif kind in ("usage", "consume") and amount < 0:
            totals["total_spent"] += -amount
        elif kind == "refund" and amount > 0:
            totals["total_refunded"] += amount
    for row in paid_meta_rows:
        meta = _load_json_dict(row["meta"])
        totals["total_bonus"] += _as_int(meta.get("bonus"), 0)

    recent_orders = [_order_view(r, with_qr=False) for r in order_rows]
    recent_transactions = [_tx_view(r) for r in tx_recent]
    return {
        "balance": balance,
        "packages": packages(),
        "methods": methods(),
        "sandbox": sandbox,
        "recent_transactions": recent_transactions,
        "recent_orders": recent_orders,
        # 兼容任务消息中的字段命名（近 10 条流水）；完整列表走 GET /api/wallet/transactions
        "transactions": recent_transactions,
        "totals": totals,
        "currency": "CNY",
        "yuan_to_credits": YUAN_TO_CREDITS,
        "order_ttl_minutes": ORDER_TTL_MINUTES,
        "api_key_limit": API_KEY_LIMIT,
        "provider_key_limit": PROVIDER_KEY_LIMIT,
    }


# ---------------------------------------------------------------------------
# 订单
# ---------------------------------------------------------------------------


def create_order(store, uid, package_id, method, base_url) -> dict:
    """创建待支付订单（30 分钟有效）。返回带 ``pay_url`` / ``qr_svg`` / ``sandbox`` 的订单。"""
    _require_user(store, uid, require_active=True)
    pkg = _find_package(package_id)
    if pkg is None:
        raise ApiError(
            "VALIDATION_FAILED",
            "套餐不存在或已下架",
            422,
            {"field": "package_id", "package_id": package_id},
        )
    pay_method = _find_method(method)
    if pay_method is None:
        raise ApiError(
            "VALIDATION_FAILED",
            "不支持的支付方式",
            422,
            {
                "field": "method",
                "method": method,
                "allowed": [m["key"] for m in METHODS],
            },
        )

    sandbox = sandbox_enabled()
    oid = new_id("ord")
    now = _now()
    created_at = _iso(now)
    expires_at = _iso(now + timedelta(minutes=ORDER_TTL_MINUTES))

    base = _default_base_url(base_url)
    pay_url = f"{base}/api/payments/sandbox?order_id={quote(oid, safe='')}"
    base_credits = _as_int(pkg["credits"], 0)
    bonus = _as_int(pkg.get("bonus"), 0)
    total_credits = base_credits + bonus
    title = f"{pkg['name']} · {total_credits} 积分"
    meta: dict[str, Any] = {
        "package_name": pkg["name"],
        "base_credits": base_credits,
        "bonus": bonus,
        "sandbox": sandbox,
        "pay_url": pay_url,
        "pay_hint": _pay_hint(pay_method["key"], sandbox),
        "base_url": base,
    }
    if pay_method["key"] == "bank":
        meta["bank"] = dict(BANK_DEMO)

    with store._lock:
        with store._conn:
            store._conn.execute(
                "INSERT INTO orders (id, user_id, package_id, title, amount_cents, credits, "
                "method, status, qr_payload, provider_txn, created_at, expires_at, paid_at, meta) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    oid,
                    uid,
                    pkg["id"],
                    title,
                    _as_int(pkg["price_cents"], 0),
                    total_credits,
                    pay_method["key"],
                    "pending",
                    pay_url,
                    "",
                    created_at,
                    expires_at,
                    None,
                    json.dumps(meta, ensure_ascii=False),
                ),
            )
        row = store._conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
    return _order_view(row, with_qr=True)


def get_order(store, oid, uid=None, admin=False) -> dict:
    """读取订单（owner 或 admin；非本人抛 403 FORBIDDEN；读取时惰性标记过期）。"""
    with store._lock:
        row = store._conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
        row = _refresh_order_row(store, row)
    if row is None:
        raise ApiError("NOT_FOUND", "订单不存在", 404, {"order_id": oid})
    if not admin:
        if not uid:
            raise ApiError("UNAUTHENTICATED", "请先登录后再查看订单", 401)
        if row["user_id"] != uid:
            raise ApiError("FORBIDDEN", "无权查看该订单", 403, {"order_id": oid})
    return _order_view(row, with_qr=True)


def _normalize_status_filter(status) -> str | None:
    if status is None:
        return None
    text = str(status).strip().lower()
    if not text or text == "all":
        return None
    if text not in ORDER_STATUSES:
        raise ApiError(
            "VALIDATION_FAILED",
            "订单状态筛选不合法",
            422,
            {"field": "status", "status": status, "allowed": list(ORDER_STATUSES)},
        )
    return text


def list_orders(store, uid=None, status=None, admin=False) -> list[dict]:
    """订单列表（新→旧）。``admin=True`` 可跨用户（可配合 ``uid`` 过滤）；否则仅本人。

    返回 order dict 列表（不含 ``qr_svg``，便于列表/钱包页轻量渲染）。
    """
    status_filter = _normalize_status_filter(status)
    if not admin and not uid:
        raise ApiError("UNAUTHENTICATED", "请先登录后再查看订单", 401)
    with store._lock:
        _expire_overdue(store, user_id=None if admin else uid)
        if admin and uid:
            rows = store._conn.execute(
                "SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC, rowid DESC",
                (uid,),
            ).fetchall()
        elif admin:
            rows = store._conn.execute(
                "SELECT * FROM orders ORDER BY created_at DESC, rowid DESC"
            ).fetchall()
        else:
            rows = store._conn.execute(
                "SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC, rowid DESC",
                (uid,),
            ).fetchall()
    items = [_order_view(r, with_qr=False) for r in rows]
    if status_filter:
        items = [o for o in items if o["status"] == status_filter]
    return items


def _default_txn(provider: str) -> str:
    tag = "sbx" if provider == "sandbox" else (re.sub(r"[^a-z0-9]", "", provider)[:8] or "pay")
    return f"{tag}_{secrets.token_hex(8)}"


def _paid_result(store, row) -> dict:
    """支付成功（或幂等重入）的结果：{ok, order, balance, transaction}。"""
    tx_row = store._conn.execute(
        "SELECT * FROM credit_transactions WHERE kind = 'recharge' AND ref_type = 'order' "
        "AND ref_id = ? ORDER BY rowid ASC LIMIT 1",
        (row["id"],),
    ).fetchone()
    user_row = store._conn.execute(
        "SELECT credits FROM users WHERE id = ?", (row["user_id"],)
    ).fetchone()
    balance = _as_int(user_row["credits"], 0) if user_row is not None else 0
    return {
        "ok": True,
        "order": _order_view(row, with_qr=False),
        "balance": balance,
        "transaction": _tx_view(tx_row) if tx_row is not None else None,
    }


def confirm_order_paid(store, oid, provider="sandbox", txn="") -> dict:
    """确认订单已支付并入账（幂等；仅 pending → paid）。

    - 沙箱确认（``provider="sandbox"``）仅当 ``ZC_PAY_SANDBOX`` 开启；真实回调
      （wechat/qq/alipay/bank）仅在沙箱关闭时接受，否则 501 ``PAYMENT_NOT_CONFIGURED``。
    - **真实渠道回调目前为占位实现**：``ZC_PAY_SANDBOX=0`` 时直接按传入的
      ``provider``/``txn`` 入账，不校验商户签名/证书；生产环境需接入各渠道
      签名校验后再开放真实回调（见模块文档字符串「支付边界」）。
    - 已支付：直接返回当前状态与已有入账流水，不重复入账。
    - 已取消/已过期：409 ``ORDER_NOT_PAYABLE``。
    - 返回 ``{ok, order, balance, transaction}``。
    """
    provider = str(provider or "sandbox").strip().lower() or "sandbox"
    sandbox = sandbox_enabled()
    if provider == "sandbox":
        if not sandbox:
            raise ApiError(
                "PAYMENT_NOT_CONFIGURED",
                "沙箱支付未启用（ZC_PAY_SANDBOX=0），无法进行沙箱确认",
                501,
                {"provider": provider, "sandbox": False},
            )
    else:
        if provider not in ALLOWED_PAY_PROVIDERS:
            raise ApiError(
                "VALIDATION_FAILED",
                "不支持的支付渠道",
                422,
                {"field": "provider", "provider": provider},
            )
        if sandbox:
            raise ApiError(
                "PAYMENT_NOT_CONFIGURED",
                "当前为沙箱模式，不处理真实支付回调；生产环境需接入商户签名校验",
                501,
                {
                    "provider": provider,
                    "sandbox": True,
                    "production_note": "生产环境需接入商户签名校验后再接受真实支付回调",
                },
            )

    with store._lock:
        row = store._conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
        if row is None:
            raise ApiError("NOT_FOUND", "订单不存在", 404, {"order_id": oid})
        row = _refresh_order_row(store, row)
        status = str(row["status"] or "")
        if status == "paid":
            return _paid_result(store, row)
        if status in ("cancelled", "expired"):
            raise ApiError(
                "ORDER_NOT_PAYABLE",
                "订单已取消或已过期，无法支付",
                409,
                {"order_id": oid, "status": status},
            )
        if status != "pending":
            raise ApiError(
                "ORDER_NOT_PAYABLE",
                f"订单当前状态不可支付（{status}）",
                409,
                {"order_id": oid, "status": status},
            )

        user_row = store._conn.execute(
            "SELECT id, credits, status FROM users WHERE id = ?", (row["user_id"],)
        ).fetchone()
        if user_row is None:
            raise ApiError(
                "NOT_FOUND",
                "订单所属用户不存在，无法入账",
                404,
                {"order_id": oid, "user_id": row["user_id"]},
            )

        txn_text = str(txn or "").strip()[:128] or _default_txn(provider)
        paid_at = now_iso()
        credits = _as_int(row["credits"], 0)
        balance_before = _as_int(user_row["credits"], 0)
        new_balance = balance_before + credits
        tx_id = new_id("tx")
        meta = _load_json_dict(row["meta"])
        bonus = _as_int(meta.get("bonus"), 0)
        pkg_name = str(meta.get("package_name") or row["title"] or "充值")
        tx_title = f"充值到账 · {pkg_name}" + (
            f"（含赠送 {bonus} 积分）" if bonus > 0 else ""
        )

        with store._conn:
            cur = store._conn.execute(
                "UPDATE orders SET status = 'paid', paid_at = ?, provider_txn = ? "
                "WHERE id = ? AND status = 'pending'",
                (paid_at, txn_text, oid),
            )
            if cur.rowcount == 1:
                # 幂等兜底：若已存在同订单的 recharge 流水（异常恢复场景），不再重复入账
                existing_tx = store._conn.execute(
                    "SELECT id FROM credit_transactions WHERE kind = 'recharge' "
                    "AND ref_type = 'order' AND ref_id = ? ORDER BY rowid ASC LIMIT 1",
                    (oid,),
                ).fetchone()
                if existing_tx is None:
                    store._conn.execute(
                        "UPDATE users SET credits = ? WHERE id = ?",
                        (new_balance, row["user_id"]),
                    )
                    store._conn.execute(
                        "INSERT INTO credit_transactions (id, user_id, kind, amount, balance_after, "
                        "title, ref_type, ref_id, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                        (
                            tx_id,
                            row["user_id"],
                            "recharge",
                            credits,
                            new_balance,
                            tx_title,
                            "order",
                            oid,
                            paid_at,
                        ),
                    )

        row_after = store._conn.execute(
            "SELECT * FROM orders WHERE id = ?", (oid,)
        ).fetchone()
        if row_after is None:
            raise ApiError("NOT_FOUND", "订单不存在", 404, {"order_id": oid})
        if str(row_after["status"] or "") == "paid":
            return _paid_result(store, row_after)
        raise ApiError(
            "ORDER_NOT_PAYABLE",
            "订单状态已变化，请刷新后重试",
            409,
            {"order_id": oid, "status": row_after["status"]},
        )


def cancel_order(store, oid, uid) -> dict:
    """取消本人待支付订单（仅 pending 且仅本人）。返回取消后的订单。"""
    if not uid or not isinstance(uid, str):
        raise ApiError("UNAUTHENTICATED", "请先登录后再操作", 401)
    with store._lock:
        row = store._conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
        if row is None:
            raise ApiError("NOT_FOUND", "订单不存在", 404, {"order_id": oid})
        if row["user_id"] != uid:
            raise ApiError("FORBIDDEN", "无权取消该订单", 403, {"order_id": oid})
        row = _refresh_order_row(store, row)
        status = str(row["status"] or "")
        if status != "pending":
            raise ApiError(
                "ORDER_NOT_CANCELLABLE",
                "仅待支付订单可以取消",
                409,
                {"order_id": oid, "status": status},
            )
        with store._conn:
            cur = store._conn.execute(
                "UPDATE orders SET status = 'cancelled' WHERE id = ? AND status = 'pending'",
                (oid,),
            )
        row = store._conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
        if cur.rowcount == 0 and str(row["status"] or "") != "cancelled":
            raise ApiError(
                "ORDER_NOT_CANCELLABLE",
                "仅待支付订单可以取消",
                409,
                {"order_id": oid, "status": row["status"]},
            )
        return _order_view(row, with_qr=False)


# ---------------------------------------------------------------------------
# 流水 / 计费
# ---------------------------------------------------------------------------


def transactions(store, uid, limit=30) -> dict:
    """``GET /api/wallet/transactions``：``{items, total}``（新→旧；total 为全部条数）。"""
    _require_user(store, uid)
    lim = _as_int(limit, 30)
    if lim <= 0:
        lim = 30
    lim = min(lim, 200)
    with store._lock:
        total_row = store._conn.execute(
            "SELECT COUNT(*) AS c FROM credit_transactions WHERE user_id = ?", (uid,)
        ).fetchone()
        rows = store._conn.execute(
            "SELECT * FROM credit_transactions WHERE user_id = ? "
            "ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (uid, lim),
        ).fetchall()
    return {
        "items": [_tx_view(r) for r in rows],
        "total": _as_int(total_row["c"], 0) if total_row is not None else 0,
    }


# 缓存命中输入的计价折扣：命中部分按 10% 计费
CACHE_HIT_DISCOUNT = 0.1


def _usage_prompt_completion(usage) -> tuple[int, int]:
    """按既有口径提取 ``(prompt_tokens, completion_tokens)``；无 tokens 时回退 total。"""
    prompt = 0
    completion = 0
    if isinstance(usage, dict):
        prompt = max(0, _as_int(usage.get("prompt_tokens"), 0))
        completion = max(0, _as_int(usage.get("completion_tokens"), 0))
        if prompt == 0 and completion == 0:
            total = max(0, _as_int(usage.get("total_tokens"), 0))
            if total > 0:
                prompt = total
    return prompt, completion


def _usage_tokens_breakdown(usage) -> tuple[int, int, int]:
    """返回 ``(prompt, completion, cached)``；cached 已按 prompt clamp 且负值归零。"""
    prompt, completion = _usage_prompt_completion(usage)
    cached, _miss = llm.cache_usage_tokens(usage, prompt_tokens=prompt)
    return prompt, completion, max(0, min(prompt, cached))


def usage_cost_without_cache(usage) -> int:
    """不计缓存折扣的积分：``max(1, ceil((prompt + 2*completion)/1000))``。

    与历史公式逐值一致（``cached_tokens=0`` 时即旧结果）；无 tokens 按最低 1 积分。
    """
    prompt, completion = _usage_prompt_completion(usage)
    raw = prompt + 2 * completion
    if raw <= 0:
        return 1
    return max(1, (raw + 999) // 1000)


def usage_cost_credits(usage) -> int:
    """计入缓存折扣的积分：缓存命中的输入 token 按 10% 计价。

    ``billable_input = prompt - cached + 0.1 * cached``；
    ``credits = max(1, ceil((billable_input + 2*completion) / 1000))``。

    - ``cached_tokens=0`` 时与旧公式逐值一致；
    - ``cached > prompt`` 时按 prompt clamp，负值归零；
    - 以 0.1 token 为单位的整数运算，避免浮点边界误差。
    """
    prompt, completion, cached = _usage_tokens_breakdown(usage)
    # 以 0.1 token 为单位：billable_input * 10 = 10*(prompt - cached) + cached
    raw_tenths = 10 * (prompt - cached) + cached + 20 * completion
    if raw_tenths <= 0:
        return 1
    return max(1, (raw_tenths + 9999) // 10000)


def usage_cache_savings(usage) -> int:
    """相对无缓存计费省下的积分：``cost_without_cache - cost_with_cache``（int ≥ 0）。"""
    return max(0, usage_cost_without_cache(usage) - usage_cost_credits(usage))


# 与执行视图字段 ``cache_savings_credits`` 对齐的语义别名。
cache_savings_credits = usage_cache_savings


def credit_usage_for_tokens(usage) -> int:
    """token 用量 → 扣费积分（含缓存折扣）：缓存命中输入按 10% 计价。

    公式：``max(1, ceil(((prompt - cached) + 0.1*cached + 2*completion)/1000))``；
    无缓存（``cached_tokens=0``）时等价于历史公式
    ``max(1, ceil((prompt + 2*completion)/1000))``；无 tokens / 非法 usage 按最低 1 积分。
    """
    return usage_cost_credits(usage)


def charge_usage(
    store,
    uid,
    credits=None,
    title="",
    ref_type="",
    ref_id="",
    allow_partial=False,
    *,
    usage=None,
) -> dict:
    """扣减 AI 使用积分（幂等，按 ``(user, ref_type, ref_id)`` 的 usage 流水判重）。

    计费口径与 :func:`credit_usage_for_tokens` 一致：传入 ``usage`` 时按缓存折扣后的
    积分（缓存命中输入按 10% 计价）覆盖 ``credits``；未传 ``usage`` 时直接使用
    ``credits``（调用方应已按同一口径算好）。

    - ``allow_partial=False``：余额不足抛 402 ``INSUFFICIENT_CREDITS``（details 带
      ``needed`` / ``balance``），不写流水。
    - ``allow_partial=True``：余额不足时按余额封顶扣到 0（余额为 0 时实扣 0），
      流水 title 备注实扣/应扣，返回 ``partial=True``。
    - 同 ref 已有 usage 流水：直接返回该流水（``duplicate=True``、``charged=0``），
      不重复扣费。

    返回::

        {ok, charged, needed, balance, balance_before, partial, duplicate,
         transaction, user_id, ref_type, ref_id}
    """
    if usage is not None:
        credits = usage_cost_credits(usage)
    try:
        needed = int(credits)
    except (TypeError, ValueError):
        raise ApiError(
            "VALIDATION_FAILED", "扣费积分必须为整数", 422, {"field": "credits"}
        )
    if needed < 1:
        raise ApiError(
            "VALIDATION_FAILED",
            "扣费积分必须为正整数",
            422,
            {"field": "credits", "credits": credits},
        )
    ref_type = str(ref_type or "").strip()
    ref_id = str(ref_id or "").strip()
    if not ref_type or not ref_id:
        raise ApiError(
            "VALIDATION_FAILED",
            "扣费流水必须提供 ref_type 与 ref_id（用于幂等）",
            422,
            {"field": "ref"},
        )
    title = str(title or "").strip() or "AI 调用扣费"
    if len(title) > 120:
        title = title[:120]

    with store._lock:
        user_row = store._conn.execute(
            "SELECT id, credits, status FROM users WHERE id = ?", (uid,)
        ).fetchone()
        if user_row is None:
            raise ApiError("NOT_FOUND", "用户不存在", 404, {"user_id": uid})
        if str(user_row["status"] or "") != "active":
            raise ApiError(
                "ACCOUNT_DISABLED", "账号已被禁用，无法扣费", 403, {"user_id": uid}
            )
        balance = _as_int(user_row["credits"], 0)
        existing = store._conn.execute(
            "SELECT * FROM credit_transactions WHERE user_id = ? AND kind = 'usage' "
            "AND ref_type = ? AND ref_id = ? ORDER BY rowid ASC LIMIT 1",
            (uid, ref_type, ref_id),
        ).fetchone()
        if existing is not None:
            original_charged = -_as_int(existing["amount"], 0)
            return {
                "ok": True,
                "charged": 0,
                "needed": needed,
                "balance": balance,
                "balance_before": balance,
                "partial": original_charged < needed,
                "duplicate": True,
                "transaction": _tx_view(existing),
                "user_id": uid,
                "ref_type": ref_type,
                "ref_id": ref_id,
                "original_charged": original_charged,
            }

        if balance < needed and not allow_partial:
            raise ApiError(
                "INSUFFICIENT_CREDITS",
                f"积分不足：本次需要 {needed} 积分，当前余额 {balance} 积分，请先充值或降低调用量",
                402,
                {
                    "needed": needed,
                    "balance": balance,
                    "shortfall": needed - balance,
                    "ref_type": ref_type,
                    "ref_id": ref_id,
                },
            )

        partial = balance < needed
        charged = balance if partial else needed
        if charged < 0:
            charged = 0
        new_balance = balance - charged
        tx_title = title
        if partial:
            tx_title = f"{title}（余额不足，实扣 {charged}/{needed} 积分）"
            if len(tx_title) > 160:
                tx_title = tx_title[:160]
        tx_id = new_id("tx")
        created_at = now_iso()
        with store._conn:
            store._conn.execute(
                "UPDATE users SET credits = ? WHERE id = ?", (new_balance, uid)
            )
            store._conn.execute(
                "INSERT INTO credit_transactions (id, user_id, kind, amount, balance_after, "
                "title, ref_type, ref_id, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    tx_id,
                    uid,
                    "usage",
                    -charged,
                    new_balance,
                    tx_title,
                    ref_type,
                    ref_id,
                    created_at,
                ),
            )
        tx_row = store._conn.execute(
            "SELECT * FROM credit_transactions WHERE id = ?", (tx_id,)
        ).fetchone()
        return {
            "ok": True,
            "charged": charged,
            "needed": needed,
            "balance": new_balance,
            "balance_before": balance,
            "partial": partial,
            "duplicate": False,
            "transaction": _tx_view(tx_row),
            "user_id": uid,
            "ref_type": ref_type,
            "ref_id": ref_id,
        }


# ---------------------------------------------------------------------------
# 平台 API Key
# ---------------------------------------------------------------------------


def _scopes_list(raw) -> list[str]:
    items = [
        part.strip().lower()
        for part in re.split(r"[,\s]+", str(raw or ""))
        if part.strip()
    ]
    known = [scope for scope in ALLOWED_SCOPES if scope in items]
    return known if known else list(DEFAULT_SCOPES)


def _normalize_scopes(scopes) -> list[str]:
    if scopes is None:
        return list(DEFAULT_SCOPES)
    raw_items: list[str] = []
    if isinstance(scopes, str):
        raw_items = re.split(r"[,\s]+", scopes.strip())
    elif isinstance(scopes, (list, tuple, set)):
        for item in scopes:
            if not isinstance(item, str):
                raise ApiError(
                    "VALIDATION_FAILED", "scopes 格式不合法", 422, {"field": "scopes"}
                )
            raw_items.extend(re.split(r"[,\s]+", item.strip()))
    else:
        raise ApiError(
            "VALIDATION_FAILED", "scopes 格式不合法", 422, {"field": "scopes"}
        )
    cleaned: list[str] = []
    invalid: list[str] = []
    for item in raw_items:
        scope = item.strip().lower()
        if not scope or scope in cleaned:
            continue
        if scope not in ALLOWED_SCOPES:
            invalid.append(scope)
            continue
        cleaned.append(scope)
    if invalid:
        raise ApiError(
            "VALIDATION_FAILED",
            f"scopes 含不支持的权限：{', '.join(invalid)}",
            422,
            {
                "field": "scopes",
                "allowed": list(ALLOWED_SCOPES),
                "invalid": invalid,
            },
        )
    if not cleaned:
        return list(DEFAULT_SCOPES)
    return [scope for scope in ALLOWED_SCOPES if scope in cleaned]


def _api_key_view(row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "prefix": row["prefix"],
        "key_hint": row["key_hint"],
        "scopes": _scopes_list(row["scopes"]),
        "created_at": row["created_at"],
        "last_used_at": row["last_used_at"],
        "revoked_at": row["revoked_at"],
    }


def _user_public(row) -> dict:
    """用户安全字段（绝不含 password_hash）。"""
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "phone": row["phone"],
        "role": row["role"],
        "status": row["status"],
        "credits": _as_int(row["credits"], 0),
        "avatar_color": row["avatar_color"],
        "bio": row["bio"],
        "settings": _load_json_dict(row["settings"]),
        "created_at": row["created_at"],
        "last_login_at": row["last_login_at"],
    }


def create_api_key(store, uid, name, scopes) -> dict:
    """创建平台 API Key。返回 ``{key, secret}``；``secret`` 仅此一次返回，库中只存哈希。"""
    _require_user(store, uid, require_active=True)
    clean_name = str(name or "").strip() or "默认 Key"
    if len(clean_name) > MAX_API_KEY_NAME:
        raise ApiError(
            "VALIDATION_FAILED",
            f"API Key 名称最多 {MAX_API_KEY_NAME} 个字符",
            422,
            {"field": "name", "max": MAX_API_KEY_NAME},
        )
    scope_list = _normalize_scopes(scopes)
    scope_csv = ",".join(scope_list)
    token = secure.new_secret(API_KEY_PREFIX, 16)  # zc_ + 32 hex
    key_hash = secure.hash_token(token)
    key_hint = secure.mask_secret(token)
    prefix = API_KEY_PREFIX
    kid = new_id("ak")
    created_at = now_iso()
    with store._lock:
        count_row = store._conn.execute(
            "SELECT COUNT(*) AS c FROM api_keys WHERE user_id = ? AND revoked_at IS NULL",
            (uid,),
        ).fetchone()
        active_count = _as_int(count_row["c"], 0) if count_row is not None else 0
        if active_count >= API_KEY_LIMIT:
            raise ApiError(
                "API_KEY_LIMIT",
                f"最多创建 {API_KEY_LIMIT} 个活跃 API Key，请先吊销不用的 Key",
                422,
                {"limit": API_KEY_LIMIT, "active": active_count},
            )
        with store._conn:
            store._conn.execute(
                "INSERT INTO api_keys (id, user_id, name, prefix, key_hint, key_hash, scopes, "
                "created_at, last_used_at, revoked_at) VALUES (?,?,?,?,?,?,?,?,NULL,NULL)",
                (kid, uid, clean_name, prefix, key_hint, key_hash, scope_csv, created_at),
            )
        row = store._conn.execute("SELECT * FROM api_keys WHERE id = ?", (kid,)).fetchone()
    return {"key": _api_key_view(row), "secret": token}


def list_api_keys(store, uid) -> dict:
    """API Key 列表（不返回明文/哈希；活跃在前，吊销保留记录）。"""
    _require_user(store, uid)
    with store._lock:
        rows = store._conn.execute(
            "SELECT * FROM api_keys WHERE user_id = ? "
            "ORDER BY (revoked_at IS NOT NULL) ASC, created_at DESC, rowid DESC",
            (uid,),
        ).fetchall()
    items = [_api_key_view(r) for r in rows]
    return {"items": items, "total": len(items)}


def revoke_api_key(store, uid, key_id) -> dict:
    """吊销 API Key（幂等；不存在 404，非本人 403，保留记录）。返回 ``{ok, key}``。"""
    _require_user(store, uid)
    with store._lock:
        row = store._conn.execute(
            "SELECT * FROM api_keys WHERE id = ?", (key_id,)
        ).fetchone()
        if row is None:
            raise ApiError("NOT_FOUND", "API Key 不存在", 404, {"key_id": key_id})
        if row["user_id"] != uid:
            raise ApiError("FORBIDDEN", "无权操作该 API Key", 403, {"key_id": key_id})
        if row["revoked_at"] is None:
            with store._conn:
                store._conn.execute(
                    "UPDATE api_keys SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
                    (now_iso(), key_id),
                )
            row = store._conn.execute(
                "SELECT * FROM api_keys WHERE id = ?", (key_id,)
            ).fetchone()
    return {"ok": True, "key": _api_key_view(row)}


def authenticate_api_key(store, token):
    """校验平台 API Key（Bearer token）。

    校验：哈希存在、未吊销、用户存在且未被禁用。成功返回 user dict（含
    ``auth_via="api_key"``、``api_key_id``、``scopes`` 列表）并更新
    ``last_used_at``；任何失败返回 ``None``（由 server 统一转 401）。
    """
    if not token or not isinstance(token, str):
        return None
    raw = token.strip()
    if not raw:
        return None
    key_hash = secure.hash_token(raw)
    with store._lock:
        row = store._conn.execute(
            "SELECT * FROM api_keys WHERE key_hash = ?", (key_hash,)
        ).fetchone()
        if row is None:
            return None
        if row["revoked_at"] is not None:
            return None
        user_row = store._conn.execute(
            "SELECT * FROM users WHERE id = ?", (row["user_id"],)
        ).fetchone()
        if user_row is None:
            return None
        if str(user_row["status"] or "") != "active":
            return None
        used_at = now_iso()
        with store._conn:
            store._conn.execute(
                "UPDATE api_keys SET last_used_at = ? WHERE id = ?", (used_at, row["id"])
            )
    user = _user_public(user_row)
    user.update(
        {
            "auth_via": "api_key",
            "api_key_id": row["id"],
            "scopes": _scopes_list(row["scopes"]),
            "api_key_name": row["name"],
            "api_key_last_used_at": used_at,
        }
    )
    return user


# ---------------------------------------------------------------------------
# Provider Key（用户自带模型 Key）
# ---------------------------------------------------------------------------


def _active_provider_rows(store, uid):
    return store._conn.execute(
        "SELECT * FROM provider_keys WHERE user_id = ? AND status = 'active' "
        "ORDER BY created_at ASC, rowid ASC",
        (uid,),
    ).fetchall()


def _effective_default_id(store, uid) -> str:
    """生效的默认 Provider Key：settings 记录有效则用之，否则第一个 active。"""
    with store._lock:
        rows = _active_provider_rows(store, uid)
        active_ids = [r["id"] for r in rows]
        if not active_ids:
            return ""
        settings = _read_settings(store, uid)
        stored = str(settings.get(DEFAULT_PROVIDER_SETTING) or "").strip()
        if stored in active_ids:
            return stored
        return active_ids[0]


def _select_byok_row(settings: dict, rows, default_id: str):
    """byok 选 Key：settings.provider_key_id（有效）→ 默认 Key → 第一个 active。"""
    stored = settings.get("provider_key_id") if isinstance(settings, dict) else ""
    stored = stored.strip() if isinstance(stored, str) else ""
    active_by_id = {r["id"]: r for r in rows if r["status"] == "active"}
    if stored and stored in active_by_id:
        return active_by_id[stored]
    if default_id and default_id in active_by_id:
        return active_by_id[default_id]
    for row in rows:
        if row["status"] == "active":
            return row
    return None


def _provider_key_view(row, default_id: str) -> dict:
    provider = row["provider"]
    info = llm.PROVIDERS.get(provider, {})
    label = row["label"] or info.get("label") or provider
    return {
        "id": row["id"],
        "provider": provider,
        "label": label,
        "name": label,  # 兼容：任务消息使用 name 字段
        "base_url": row["base_url"] or info.get("default_base_url", ""),
        "model": row["model"] or info.get("default_model", ""),
        "key_hint": row["key_hint"],
        "status": row["status"],
        "is_default": bool(default_id and row["id"] == default_id),
        "created_at": row["created_at"],
        "last_used_at": row["last_used_at"],
    }


def _normalize_provider_label(raw, info: dict, *, default: str | None = None) -> str:
    text = str(raw or "").strip()
    if not text:
        text = default or info.get("label") or ""
    if len(text) > MAX_PROVIDER_LABEL:
        raise ApiError(
            "VALIDATION_FAILED",
            f"模型 Key 名称最多 {MAX_PROVIDER_LABEL} 个字符",
            422,
            {"field": "label", "max": MAX_PROVIDER_LABEL},
        )
    return text


def _validate_base_url(value, *, required: bool) -> str:
    text = str(value or "").strip().rstrip("/")
    if not text:
        if required:
            raise ApiError(
                "VALIDATION_FAILED",
                "自定义提供商必须填写 Base URL（http:// 或 https:// 开头）",
                422,
                {"field": "base_url"},
            )
        return ""
    if len(text) > MAX_BASE_URL:
        raise ApiError(
            "VALIDATION_FAILED",
            f"Base URL 过长（最多 {MAX_BASE_URL} 个字符）",
            422,
            {"field": "base_url", "max": MAX_BASE_URL},
        )
    if any(ch.isspace() for ch in text):
        raise ApiError(
            "VALIDATION_FAILED",
            "Base URL 不能包含空白字符",
            422,
            {"field": "base_url"},
        )
    try:
        parts = urlsplit(text)
    except ValueError:
        parts = None
    if parts is None or parts.scheme not in ("http", "https") or not parts.netloc:
        raise ApiError(
            "VALIDATION_FAILED",
            "Base URL 仅允许 http:// 或 https:// 开头的合法地址",
            422,
            {"field": "base_url"},
        )
    return text


def _normalize_model(value, *, required: bool, default: str = "") -> str:
    text = str(value or "").strip()
    if not text:
        if required:
            raise ApiError(
                "VALIDATION_FAILED",
                "自定义提供商必须填写模型名称（model）",
                422,
                {"field": "model"},
            )
        return default
    if len(text) > MAX_MODEL_NAME:
        raise ApiError(
            "VALIDATION_FAILED",
            f"模型名称过长（最多 {MAX_MODEL_NAME} 个字符）",
            422,
            {"field": "model", "max": MAX_MODEL_NAME},
        )
    return text


def list_provider_keys(store, uid) -> dict:
    """模型 Key 列表：``{items, providers}``；只回 hint，不返回明文/密文。"""
    _require_user(store, uid)
    with store._lock:
        rows = store._conn.execute(
            "SELECT * FROM provider_keys WHERE user_id = ? ORDER BY created_at ASC, rowid ASC",
            (uid,),
        ).fetchall()
        default_id = _effective_default_id(store, uid)

    # rows 已按 created_at ASC, rowid ASC 取出；用序号做稳定 tie-break（同秒创建时保持插入顺序）
    order_index = {r["id"]: i for i, r in enumerate(rows)}

    def _sort_key(row):
        idx = order_index.get(row["id"], 0)
        if row["id"] == default_id:
            return (0, idx)
        if row["status"] == "active":
            return (1, idx)
        return (2, idx)

    items = [_provider_key_view(r, default_id) for r in sorted(rows, key=_sort_key)]
    return {"items": items, "providers": llm.providers_public()}


def add_provider_key(store, uid, body) -> dict:
    """新增模型 Key（加密落库；返回 ``{provider_key}``）。"""
    _require_user(store, uid, require_active=True)
    if not isinstance(body, dict):
        raise ApiError("VALIDATION_FAILED", "请求体格式不合法", 422)
    provider = str(body.get("provider") or "").strip().lower()
    if provider not in llm.PROVIDERS:
        raise ApiError(
            "VALIDATION_FAILED",
            "不支持的模型提供商",
            422,
            {
                "field": "provider",
                "provider": body.get("provider"),
                "allowed": list(llm.PROVIDER_ORDER),
            },
        )
    info = llm.PROVIDERS[provider]

    api_key = str(body.get("api_key") or "").strip()
    if not api_key:
        raise ApiError("VALIDATION_FAILED", "API Key 不能为空", 422, {"field": "api_key"})
    if len(api_key) < 8:
        raise ApiError(
            "VALIDATION_FAILED", "API Key 长度至少 8 位", 422, {"field": "api_key"}
        )
    if len(api_key) > 512:
        raise ApiError(
            "VALIDATION_FAILED", "API Key 长度超出限制（最多 512 位）", 422, {"field": "api_key"}
        )

    raw_label = body.get("label", body.get("name"))
    label = _normalize_provider_label(raw_label, info, default=info["label"])

    if provider == "custom":
        base_url = _validate_base_url(body.get("base_url"), required=True)
        model = _normalize_model(body.get("model"), required=True)
    else:
        base_url = (
            _validate_base_url(body.get("base_url"), required=False)
            or info["default_base_url"]
        )
        model = _normalize_model(
            body.get("model"), required=False, default=info["default_model"]
        )

    want_default = _as_bool(body.get("is_default"), False)
    secret_enc = secure.encrypt_secret(api_key)
    key_hint = secure.mask_secret(api_key)
    kid = new_id("pk")
    created_at = now_iso()

    with store._lock:
        count_row = store._conn.execute(
            "SELECT COUNT(*) AS c FROM provider_keys WHERE user_id = ?", (uid,)
        ).fetchone()
        existing_count = _as_int(count_row["c"], 0) if count_row is not None else 0
        if existing_count >= PROVIDER_KEY_LIMIT:
            raise ApiError(
                "PROVIDER_KEY_LIMIT",
                f"最多添加 {PROVIDER_KEY_LIMIT} 个模型 Key，请先删除不用的 Key",
                422,
                {"limit": PROVIDER_KEY_LIMIT, "existing": existing_count},
            )
        with store._conn:
            store._conn.execute(
                "INSERT INTO provider_keys (id, user_id, provider, label, base_url, model, "
                "secret_enc, key_hint, status, created_at, last_used_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,NULL)",
                (
                    kid,
                    uid,
                    provider,
                    label,
                    base_url,
                    model,
                    secret_enc,
                    key_hint,
                    "active",
                    created_at,
                ),
            )
        settings = _read_settings(store, uid)
        active_ids = [r["id"] for r in _active_provider_rows(store, uid)]
        stored = str(settings.get(DEFAULT_PROVIDER_SETTING) or "").strip()
        if want_default:
            new_default = kid
        elif stored in active_ids:
            new_default = stored
        elif active_ids:
            new_default = active_ids[0]
        else:
            new_default = kid
        if stored != new_default or DEFAULT_PROVIDER_SETTING not in settings:
            settings[DEFAULT_PROVIDER_SETTING] = new_default
            _write_settings(store, uid, settings)
        row = store._conn.execute(
            "SELECT * FROM provider_keys WHERE id = ?", (kid,)
        ).fetchone()
        default_id = _effective_default_id(store, uid)
    return {"provider_key": _provider_key_view(row, default_id)}


def update_provider_key(store, uid, kid, body) -> dict:
    """修改模型 Key（label/name、base_url、model、api_key、is_default、status）。

    - ``api_key`` 为空则不更新；非空则重新加密并更新 hint。
    - ``base_url`` / ``model``：custom 不可为空（必填）；其余 provider 传空则恢复默认。
    - ``is_default=false`` 时若当前是默认 Key，则改选其它可用 Key 为默认。
    - 返回 ``{provider_key}``。
    """
    _require_user(store, uid, require_active=True)
    if not isinstance(body, dict):
        raise ApiError("VALIDATION_FAILED", "请求体格式不合法", 422)

    with store._lock:
        row = store._conn.execute(
            "SELECT * FROM provider_keys WHERE id = ?", (kid,)
        ).fetchone()
        if row is None:
            raise ApiError("NOT_FOUND", "模型 Key 不存在", 404, {"provider_key_id": kid})
        if row["user_id"] != uid:
            raise ApiError("FORBIDDEN", "无权操作该模型 Key", 403, {"provider_key_id": kid})

        provider = row["provider"]
        info = llm.PROVIDERS.get(provider, {})
        updates: dict[str, Any] = {}

        # label / name
        if "label" in body or "name" in body:
            raw_label = body.get("label", body.get("name"))
            if raw_label is not None:
                updates["label"] = _normalize_provider_label(
                    raw_label, info, default=info.get("label") or provider
                )

        # base_url
        if "base_url" in body:
            if provider == "custom":
                updates["base_url"] = _validate_base_url(
                    body.get("base_url"), required=True
                )
            else:
                updates["base_url"] = (
                    _validate_base_url(body.get("base_url"), required=False)
                    or info.get("default_base_url", "")
                )

        # model
        if "model" in body:
            if provider == "custom":
                updates["model"] = _normalize_model(body.get("model"), required=True)
            else:
                updates["model"] = _normalize_model(
                    body.get("model"),
                    required=False,
                    default=info.get("default_model", ""),
                )

        # api_key（空则不更新）
        if "api_key" in body:
            raw_key = str(body.get("api_key") or "").strip()
            if raw_key:
                if len(raw_key) < 8:
                    raise ApiError(
                        "VALIDATION_FAILED",
                        "API Key 长度至少 8 位",
                        422,
                        {"field": "api_key"},
                    )
                if len(raw_key) > 512:
                    raise ApiError(
                        "VALIDATION_FAILED",
                        "API Key 长度超出限制（最多 512 位）",
                        422,
                        {"field": "api_key"},
                    )
                updates["secret_enc"] = secure.encrypt_secret(raw_key)
                updates["key_hint"] = secure.mask_secret(raw_key)

        # status
        final_status = row["status"]
        if "status" in body:
            raw_status = str(body.get("status") or "").strip().lower()
            if raw_status not in ("active", "disabled"):
                raise ApiError(
                    "VALIDATION_FAILED",
                    "status 仅支持 active 或 disabled",
                    422,
                    {"field": "status", "status": body.get("status")},
                )
            final_status = raw_status
            if raw_status != row["status"]:
                updates["status"] = raw_status

        # is_default
        want_default: bool | None = None
        if "is_default" in body:
            want_default = _as_bool(body.get("is_default"), False)
            if want_default and final_status != "active":
                raise ApiError(
                    "VALIDATION_FAILED",
                    "已禁用的模型 Key 不能设为默认",
                    422,
                    {"field": "is_default", "status": final_status},
                )

        if updates:
            sets = ", ".join(f"{col} = ?" for col in updates)
            with store._conn:
                store._conn.execute(
                    f"UPDATE provider_keys SET {sets} WHERE id = ?",
                    (*updates.values(), kid),
                )

        # 重新计算默认 Key
        settings = _read_settings(store, uid)
        stored = str(settings.get(DEFAULT_PROVIDER_SETTING) or "").strip()
        active_ids = [r["id"] for r in _active_provider_rows(store, uid)]
        if want_default is True:
            new_default = kid
        elif want_default is False and stored == kid:
            others = [i for i in active_ids if i != kid]
            if others:
                new_default = others[0]
            elif kid in active_ids:
                new_default = kid
            elif active_ids:
                new_default = active_ids[0]
            else:
                new_default = ""
        elif stored in active_ids:
            new_default = stored
        elif active_ids:
            new_default = active_ids[0]
        else:
            new_default = ""

        if new_default:
            if settings.get(DEFAULT_PROVIDER_SETTING) != new_default:
                settings[DEFAULT_PROVIDER_SETTING] = new_default
                _write_settings(store, uid, settings)
        elif DEFAULT_PROVIDER_SETTING in settings:
            settings.pop(DEFAULT_PROVIDER_SETTING, None)
            _write_settings(store, uid, settings)

        row = store._conn.execute(
            "SELECT * FROM provider_keys WHERE id = ?", (kid,)
        ).fetchone()
        default_id = _effective_default_id(store, uid)
    return {"provider_key": _provider_key_view(row, default_id)}


def delete_provider_key(store, uid, kid) -> dict:
    """删除本人模型 Key；若删的是默认 Key，则把剩余第一个 active Key 设为默认。"""
    _require_user(store, uid, require_active=True)
    with store._lock:
        row = store._conn.execute(
            "SELECT * FROM provider_keys WHERE id = ?", (kid,)
        ).fetchone()
        if row is None:
            raise ApiError("NOT_FOUND", "模型 Key 不存在", 404, {"provider_key_id": kid})
        if row["user_id"] != uid:
            raise ApiError("FORBIDDEN", "无权删除该模型 Key", 403, {"provider_key_id": kid})
        with store._conn:
            store._conn.execute(
                "DELETE FROM provider_keys WHERE id = ? AND user_id = ?", (kid, uid)
            )
        settings = _read_settings(store, uid)
        stored = str(settings.get(DEFAULT_PROVIDER_SETTING) or "").strip()
        active_ids = [r["id"] for r in _active_provider_rows(store, uid)]
        if stored in active_ids:
            new_default = stored
        else:
            new_default = active_ids[0] if active_ids else ""
        if new_default:
            if settings.get(DEFAULT_PROVIDER_SETTING) != new_default:
                settings[DEFAULT_PROVIDER_SETTING] = new_default
                _write_settings(store, uid, settings)
        elif DEFAULT_PROVIDER_SETTING in settings:
            settings.pop(DEFAULT_PROVIDER_SETTING, None)
            _write_settings(store, uid, settings)
    return {"ok": True, "default_provider_key_id": new_default}


def get_provider_credential(store, uid, key_id=None) -> dict:
    """解密并返回可用凭据（默认 Key 或指定 Key）；不泄露到日志/错误信息。

    - 不存在 / 不属于本人 / 已禁用 / 无可用 Key / 解密失败 → 422 ``API_KEY_MISSING``。
    - 返回 ``{provider, base_url, model, api_key, provider_key_id, label, key_hint,
      source, billing}``，并更新该 Key 的 ``last_used_at``。
    """
    _require_user(store, uid)
    key_id = str(key_id).strip() if key_id is not None else ""
    with store._lock:
        row = None
        if key_id:
            row = store._conn.execute(
                "SELECT * FROM provider_keys WHERE id = ?", (key_id,)
            ).fetchone()
            if row is None or row["user_id"] != uid:
                raise ApiError(
                    "API_KEY_MISSING",
                    "所选模型 Key 不存在或无权使用，请重新选择",
                    422,
                    {"provider_key_id": key_id, "reason": "not_found", "source": "byok"},
                )
            if row["status"] != "active":
                raise ApiError(
                    "API_KEY_MISSING",
                    "所选模型 Key 已被禁用，请启用或更换其他 Key",
                    422,
                    {"provider_key_id": key_id, "reason": "disabled", "source": "byok"},
                )
        else:
            default_id = _effective_default_id(store, uid)
            if not default_id:
                raise ApiError(
                    "API_KEY_MISSING",
                    "尚未配置可用的模型 Key（Provider Key），请先在「模型 Key」中添加",
                    422,
                    {"reason": "no_provider_key", "source": "byok"},
                )
            row = store._conn.execute(
                "SELECT * FROM provider_keys WHERE id = ?", (default_id,)
            ).fetchone()
            if row is None or row["status"] != "active":
                raise ApiError(
                    "API_KEY_MISSING",
                    "尚未配置可用的模型 Key（Provider Key），请先在「模型 Key」中添加",
                    422,
                    {"reason": "no_provider_key", "source": "byok"},
                )
        try:
            api_key = secure.decrypt_secret(row["secret_enc"])
        except Exception:
            raise ApiError(
                "API_KEY_MISSING",
                "模型 Key 已失效或无法解密，请重新录入",
                422,
                {"provider_key_id": row["id"], "reason": "decrypt_failed", "source": "byok"},
            )
        if not api_key:
            raise ApiError(
                "API_KEY_MISSING",
                "模型 Key 为空或已失效，请重新录入",
                422,
                {"provider_key_id": row["id"], "reason": "empty", "source": "byok"},
            )
        provider = row["provider"]
        info = llm.PROVIDERS.get(provider, {})
        base_url = row["base_url"] or info.get("default_base_url", "")
        model = row["model"] or info.get("default_model", "")
        label = row["label"] or info.get("label") or provider
        used_at = now_iso()
        with store._conn:
            store._conn.execute(
                "UPDATE provider_keys SET last_used_at = ? WHERE id = ?",
                (used_at, row["id"]),
            )
    return {
        "provider": provider,
        "base_url": base_url,
        "model": model,
        "api_key": api_key,
        "provider_key_id": row["id"],
        "label": label,
        "key_hint": row["key_hint"],
        "source": "byok",
        "billing": False,
    }


# ---------------------------------------------------------------------------
# AI 设置
# ---------------------------------------------------------------------------

_AI_MODE_NOTE = (
    "deterministic：本地确定性引擎，不调用任何模型、不扣费；"
    "demo：演示引擎，不联网、不扣费，AI 交付物标注「演示引擎 · 未调用真实模型」；"
    "byok：使用你自己的模型 Key（免费，需先添加并启用 Provider Key）；"
    "platform：使用平台 AI，按 token 扣积分（需服务端配置 ZC_PLATFORM_LLM_API_KEY，"
    "且账户余额 ≥ 1 积分；生成失败自动回退本地规则引擎）。"
)


def _ai_mode_from_settings(settings: dict) -> str:
    if not isinstance(settings, dict):
        return "deterministic"
    raw = settings.get("ai_mode")
    if not isinstance(raw, str) or not raw.strip():
        raw = settings.get("mode")
    mode = str(raw or "").strip().lower()
    return mode if mode in ALLOWED_AI_MODES else "deterministic"


def _safe_credential(cred) -> dict | None:
    """凭据脱敏预览：去掉 api_key，只保留 has_api_key 与展示字段。"""
    if not cred:
        return None
    out: dict[str, Any] = {
        "source": cred.get("source", ""),
        "provider": cred.get("provider", ""),
        "model": cred.get("model", ""),
        "base_url": cred.get("base_url", ""),
        "billing": bool(cred.get("billing", False)),
        "has_api_key": bool(cred.get("api_key")),
    }
    for key in (
        "provider_key_id",
        "label",
        "key_hint",
        "demo",
        "fallback_from",
        "fallback_reason",
        "requested_source",
    ):
        if key in cred:
            out[key] = cred[key]
    return out


def _credential_preview(
    store, uid, settings: dict, rows, default_id: str, mode: str
) -> dict | None:
    """get_ai_settings 的 default_credential 预览（不触碰 last_used_at、不泄露密钥）。"""
    if mode == "deterministic":
        return None
    if mode == "demo":
        return _safe_credential(llm.demo_credential())
    if mode == "byok":
        row = _select_byok_row(settings, rows, default_id)
        if row is not None:
            info = llm.PROVIDERS.get(row["provider"], {})
            return {
                "source": "byok",
                "provider": row["provider"],
                "model": row["model"] or info.get("default_model", ""),
                "base_url": row["base_url"] or info.get("default_base_url", ""),
                "billing": False,
                "has_api_key": True,
                "provider_key_id": row["id"],
                "label": row["label"] or info.get("label") or row["provider"],
                "key_hint": row["key_hint"],
            }
        return _safe_credential(
            llm._fallback_demo("byok", "尚未配置可用的模型 Key，运行时将回退演示引擎")
        )
    cred = llm.platform_credential()
    if cred is not None:
        return _safe_credential(cred)
    return _safe_credential(
        llm._fallback_demo(
            "platform",
            "平台 AI 未配置（缺少 ZC_PLATFORM_LLM_API_KEY），运行时将回退演示引擎",
        )
    )


def get_ai_settings(store, uid) -> dict:
    """读取用户 AI 设置（不泄露任何密钥）。

    同时返回 ``ai_mode`` 与 ``mode``（同一值，兼容两种字段名）；``provider_key_id``
    为当前生效的模型 Key（byok 时若原记录失效会自动落到默认/第一个可用 Key）；
    ``default_credential`` 为脱敏后的默认凭据预览（deterministic 为 None）。
    """
    user = _require_user(store, uid)
    with store._lock:
        settings = _read_settings(store, uid)
        mode = _ai_mode_from_settings(settings)
        rows = store._conn.execute(
            "SELECT * FROM provider_keys WHERE user_id = ? ORDER BY created_at ASC, rowid ASC",
            (uid,),
        ).fetchall()
        default_id = _effective_default_id(store, uid)
    stored_pkid = settings.get("provider_key_id")
    stored_pkid = stored_pkid.strip() if isinstance(stored_pkid, str) else ""
    active_ids = {r["id"] for r in rows if r["status"] == "active"}
    any_ids = {r["id"] for r in rows}

    if mode == "byok":
        selected = _select_byok_row(settings, rows, default_id)
        provider_key_id = selected["id"] if selected is not None else stored_pkid
        provider_key_ready = selected is not None
    else:
        provider_key_id = stored_pkid if stored_pkid in any_ids else ""
        provider_key_ready = False

    platform_available = llm.platform_available()
    active_keys = sum(1 for r in rows if r["status"] == "active")
    generation_modes = [
        {
            "key": "deterministic",
            "label": "本地确定性引擎",
            "available": True,
            "note": "默认模式：不调用任何模型、不扣费，结果由本地规则引擎确定性生成",
        },
        {
            "key": "demo",
            "label": "演示引擎",
            "available": True,
            "note": "不联网、不扣费；AI 交付物标注「演示引擎 · 未调用真实模型」",
        },
        {
            "key": "byok",
            "label": "我的模型（BYOK）",
            "available": active_keys > 0,
            "note": "使用你自己的模型 Key，免费；需先在「模型 Key」中添加并启用",
        },
        {
            "key": "platform",
            "label": "平台 AI",
            "available": platform_available,
            "note": "使用平台提供的模型，按 token 扣积分；需服务端配置 ZC_PLATFORM_LLM_API_KEY",
        },
    ]
    return {
        "ai_mode": mode,
        "mode": mode,
        "provider_key_id": provider_key_id,
        "provider_key_ready": provider_key_ready,
        "provider_keys_count": active_keys,
        "platform_available": platform_available,
        "generation_modes": generation_modes,
        "default_credential": _credential_preview(
            store, uid, settings, rows, default_id, mode
        ),
        "credit_balance": _as_int(user.get("credits"), 0),
        "note": _AI_MODE_NOTE,
    }


def set_ai_settings(store, uid, body) -> dict:
    """更新用户 AI 设置（合并写入 users.settings，保留其它键）。

    校验：``ai_mode`` ∈ deterministic/byok/platform/demo（兼容 ``mode``）；
    byok 时：显式传入非空 ``provider_key_id`` 必须存在、属于本人且启用（否则
    422 ``PROVIDER_KEY_REQUIRED``）；未传/传空/原记录已失效时自动沿用或落到默认/
    第一个可用 Key，无可用 Key 抛 422 ``PROVIDER_KEY_REQUIRED``；platform 时需
    平台 AI 可用，否则抛 422 ``API_KEY_MISSING``。返回最新设置（同
    :func:`get_ai_settings`）。
    """
    _require_user(store, uid, require_active=True)
    if not isinstance(body, dict):
        raise ApiError("VALIDATION_FAILED", "请求体格式不合法", 422)

    with store._lock:
        settings = _read_settings(store, uid)
        current_mode = _ai_mode_from_settings(settings)

        # 1) 模式
        if "ai_mode" in body or "mode" in body:
            raw_mode = body.get("ai_mode", body.get("mode"))
            if not isinstance(raw_mode, str) or not raw_mode.strip():
                raise ApiError(
                    "VALIDATION_FAILED",
                    "ai_mode 不能为空",
                    422,
                    {"field": "ai_mode", "allowed": list(ALLOWED_AI_MODES)},
                )
            new_mode = raw_mode.strip().lower()
            if new_mode not in ALLOWED_AI_MODES:
                raise ApiError(
                    "VALIDATION_FAILED",
                    f"不支持的 AI 模式：{raw_mode}",
                    422,
                    {
                        "field": "ai_mode",
                        "ai_mode": raw_mode,
                        "allowed": list(ALLOWED_AI_MODES),
                    },
                )
        else:
            new_mode = current_mode

        # 2) provider_key_id
        explicit_pkid = "provider_key_id" in body
        if explicit_pkid:
            raw_pkid = body.get("provider_key_id")
            if raw_pkid is None:
                requested_pkid = ""
            elif isinstance(raw_pkid, str):
                requested_pkid = raw_pkid.strip()
            else:
                raise ApiError(
                    "VALIDATION_FAILED",
                    "provider_key_id 格式不合法",
                    422,
                    {"field": "provider_key_id"},
                )
        else:
            stored = settings.get("provider_key_id")
            requested_pkid = stored.strip() if isinstance(stored, str) else ""

        rows = store._conn.execute(
            "SELECT * FROM provider_keys WHERE user_id = ? ORDER BY created_at ASC, rowid ASC",
            (uid,),
        ).fetchall()
        active_by_id = {r["id"]: r for r in rows if r["status"] == "active"}
        any_by_id = {r["id"]: r for r in rows}
        default_id = _effective_default_id(store, uid)
        platform_available = llm.platform_available()

        final_pkid = ""
        if new_mode == "byok":
            chosen = None
            if explicit_pkid and requested_pkid:
                # 显式指定了 Key：必须存在、属于本人且启用
                chosen = active_by_id.get(requested_pkid)
                if chosen is None:
                    if requested_pkid in any_by_id:
                        reason = "所选模型 Key 已被禁用"
                    else:
                        reason = "所选模型 Key 不存在或不属于当前用户"
                    raise ApiError(
                        "PROVIDER_KEY_REQUIRED",
                        f"{reason}，请先在「模型 Key」中添加或启用可用 Key",
                        422,
                        {"field": "provider_key_id", "provider_key_id": requested_pkid},
                    )
            else:
                # 未显式指定 / 传空：沿用仍有效的已选 Key，否则默认 Key，再否则第一个可用 Key
                if requested_pkid:
                    chosen = active_by_id.get(requested_pkid)
                if chosen is None and default_id and default_id in active_by_id:
                    chosen = active_by_id[default_id]
                if chosen is None and active_by_id:
                    chosen = next(iter(active_by_id.values()))
                if chosen is None:
                    raise ApiError(
                        "PROVIDER_KEY_REQUIRED",
                        "启用 BYOK 前请先添加可用的模型 Key（Provider Key）",
                        422,
                        {"field": "provider_key_id", "mode": "byok"},
                    )
            final_pkid = chosen["id"]
        elif new_mode == "platform":
            if not platform_available:
                raise ApiError(
                    "API_KEY_MISSING",
                    "平台 AI 尚未配置（缺少 ZC_PLATFORM_LLM_API_KEY），请改用「我的模型」或「演示引擎」",
                    422,
                    {
                        "field": "ai_mode",
                        "ai_mode": "platform",
                        "platform_available": False,
                    },
                )
            final_pkid = requested_pkid if requested_pkid in active_by_id else ""
        else:
            # deterministic / demo：保留仍有效的已选 Key（便于切回 byok），否则清空
            final_pkid = requested_pkid if requested_pkid in active_by_id else ""

        # 3) 合并写入（双写 ai_mode 与 mode，保留其它设置键）
        settings["ai_mode"] = new_mode
        settings["mode"] = new_mode
        settings["provider_key_id"] = final_pkid
        _write_settings(store, uid, settings)

    return get_ai_settings(store, uid)


# ---------------------------------------------------------------------------
# 管理端统计
# ---------------------------------------------------------------------------


def _admin_order_item(row) -> dict:
    view = _order_view(row, with_qr=False)
    view["user"] = {
        "id": row["user_id"],
        "name": row["u_name"] if "u_name" in row.keys() and row["u_name"] else "未知用户",
        "email": row["u_email"] if "u_email" in row.keys() and row["u_email"] else "",
    }
    return view


def admin_orders(store, status=None) -> dict:
    """管理端订单列表（可按状态过滤）。

    返回 ``{items, total, revenue_cents, revenue_yuan, revenue_cents_total,
    revenue_yuan_total}``：``items`` 为 ``{...order, user:{id,name,email}}``；
    ``revenue_cents`` 为当前筛选结果中已支付订单金额合计，``revenue_cents_total``
    为全部已支付订单金额合计。
    """
    status_filter = _normalize_status_filter(status)
    with store._lock:
        _expire_overdue(store)
        rows = store._conn.execute(
            "SELECT o.*, u.name AS u_name, u.email AS u_email FROM orders o "
            "LEFT JOIN users u ON u.id = o.user_id "
            "ORDER BY o.created_at DESC, o.rowid DESC"
        ).fetchall()
    all_items = [_admin_order_item(r) for r in rows]
    items = [
        it for it in all_items if status_filter is None or it["status"] == status_filter
    ]
    revenue_cents = sum(
        _as_int(it["amount_cents"], 0) for it in items if it["status"] == "paid"
    )
    revenue_cents_total = sum(
        _as_int(it["amount_cents"], 0) for it in all_items if it["status"] == "paid"
    )
    return {
        "items": items,
        "total": len(items),
        "revenue_cents": revenue_cents,
        "revenue_yuan": round(revenue_cents / 100.0, 2),
        "revenue_cents_total": revenue_cents_total,
        "revenue_yuan_total": round(revenue_cents_total / 100.0, 2),
    }


def admin_stats(store) -> dict:
    """管理端统计（订单/收入/积分/用户等计数，可直接并入 admin overview）。

    关键字段：``orders_paid``、``orders_pending``、``revenue_yuan``、``credits_sold``；
    同时给出 ``revenue_cents``、``credits_outstanding``、``orders``、``paid_orders``、
    ``recent_orders`` 以及 users/projects/showcases/executions 计数（只读）。
    """
    with store._lock:
        _expire_overdue(store)
        conn = store._conn

        def scalar(sql: str, params=()) -> int:
            row = conn.execute(sql, params).fetchone()
            if row is None or row[0] is None:
                return 0
            return _as_int(row[0], 0)

        orders_total = scalar("SELECT COUNT(*) FROM orders")
        orders_paid = scalar("SELECT COUNT(*) FROM orders WHERE status = 'paid'")
        orders_pending = scalar("SELECT COUNT(*) FROM orders WHERE status = 'pending'")
        orders_cancelled = scalar("SELECT COUNT(*) FROM orders WHERE status = 'cancelled'")
        orders_expired = scalar("SELECT COUNT(*) FROM orders WHERE status = 'expired'")
        revenue_cents = scalar(
            "SELECT COALESCE(SUM(amount_cents), 0) FROM orders WHERE status = 'paid'"
        )
        credits_sold = scalar(
            "SELECT COALESCE(SUM(credits), 0) FROM orders WHERE status = 'paid'"
        )
        credits_outstanding = scalar("SELECT COALESCE(SUM(credits), 0) FROM users")
        users_total = scalar("SELECT COUNT(*) FROM users")
        users_active = scalar("SELECT COUNT(*) FROM users WHERE status = 'active'")
        api_keys_active = scalar(
            "SELECT COUNT(*) FROM api_keys WHERE revoked_at IS NULL"
        )
        provider_keys_active = scalar(
            "SELECT COUNT(*) FROM provider_keys WHERE status = 'active'"
        )
        projects_total = scalar("SELECT COUNT(*) FROM projects")
        showcases_total = scalar("SELECT COUNT(*) FROM showcases")
        published_showcases = scalar(
            "SELECT COUNT(*) FROM showcases WHERE status = 'published'"
        )
        executions_total = scalar("SELECT COUNT(*) FROM ai_executions")
        recent_rows = conn.execute(
            "SELECT o.*, u.name AS u_name, u.email AS u_email FROM orders o "
            "LEFT JOIN users u ON u.id = o.user_id "
            "ORDER BY o.created_at DESC, o.rowid DESC LIMIT 5"
        ).fetchall()
    recent_orders = [_admin_order_item(r) for r in recent_rows]
    return {
        "orders": orders_total,
        "orders_total": orders_total,
        "orders_paid": orders_paid,
        "paid_orders": orders_paid,
        "orders_pending": orders_pending,
        "orders_cancelled": orders_cancelled,
        "orders_expired": orders_expired,
        "revenue_cents": revenue_cents,
        "revenue_yuan": round(revenue_cents / 100.0, 2),
        "credits_sold": credits_sold,
        "credits_outstanding": credits_outstanding,
        "users": users_total,
        "users_total": users_total,
        "active_users": users_active,
        "projects": projects_total,
        "showcases": showcases_total,
        "published_showcases": published_showcases,
        "executions": executions_total,
        "api_keys_active": api_keys_active,
        "provider_keys_active": provider_keys_active,
        "recent_orders": recent_orders,
    }
