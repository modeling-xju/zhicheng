"""V3 安全基础件：密码哈希、密钥加密、令牌与脱敏（仅标准库）。

设计约束：
- 密码：PBKDF2-HMAC-SHA256（120,000 次，随机 16 字节盐），常量时间比较。
- 可逆密钥（Provider Key）：HMAC-SHA256 计数器模式流加密 + Encrypt-then-MAC；
  主密钥来自 ``ZC_SECRET_KEY`` 或 ``data/.secret_key``（首次自动生成，0600 尽力而为）。
  生产环境应替换为 KMS / AES-GCM；本实现零第三方依赖，避免额外攻击面。
- 本模块不记录任何明文；``mask_secret`` 只暴露前 6 后 4。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import string
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SECRET_KEY_FILE = DATA_DIR / ".secret_key"

PBKDF2_ITERATIONS = 120_000
ALT = string.ascii_letters + string.digits

_AVATAR_COLORS = ["#C4472D", "#1F5F55", "#7A5C2E", "#4A5D7A", "#8A5A7A", "#3E6B48"]


def avatar_colors() -> list[str]:
    return list(_AVATAR_COLORS)


def pick_avatar_color(seed: str = "") -> str:
    if seed:
        return _AVATAR_COLORS[int(hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8], 16) % len(_AVATAR_COLORS)]
    return secrets.choice(_AVATAR_COLORS)


# ---------------------------------------------------------------------------
# 密码
# ---------------------------------------------------------------------------
def hash_password(password: str, *, iterations: int = PBKDF2_ITERATIONS, salt: bytes | None = None) -> str:
    """返回 ``pbkdf2_sha256$iterations$salt_b64$hash_b64``。"""
    if not isinstance(password, str):
        raise TypeError("password must be str")
    salt = salt if salt is not None else os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "pbkdf2_sha256${}${}${}".format(
        iterations,
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(digest).decode("ascii"),
    )


def verify_password(password: str, stored: str) -> bool:
    if not password or not stored or not isinstance(stored, str):
        return False
    try:
        algo, iter_s, salt_b64, hash_b64 = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iter_s)
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
    except (ValueError, TypeError):
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(digest, expected)


def password_problem(password: str) -> str | None:
    """返回不合格原因；合格返回 None。"""
    if not isinstance(password, str) or len(password) < 8:
        return "密码至少 8 位，且需同时包含字母与数字"
    if len(password) > 128:
        return "密码过长（最多 128 位）"
    if not any(ch.isalpha() for ch in password) or not any(ch.isdigit() for ch in password):
        return "密码至少 8 位，且需同时包含字母与数字"
    return None


# ---------------------------------------------------------------------------
# 主密钥与可逆加密
# ---------------------------------------------------------------------------
def _master_key() -> bytes:
    env = (os.environ.get("ZC_SECRET_KEY") or "").strip()
    if env:
        return hmac.new(env.encode("utf-8"), b"zc-secret-v1", hashlib.sha256).digest()
    path = SECRET_KEY_FILE
    try:
        if path.is_file():
            raw = path.read_text(encoding="utf-8").strip()
            if raw:
                return hmac.new(raw.encode("utf-8"), b"zc-secret-v1", hashlib.sha256).digest()
    except OSError:
        pass
    raw = secrets.token_hex(32)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(raw, encoding="utf-8")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    except OSError:
        # 只读文件系统：退回进程内随机密钥（重启后旧密文不可解，但不会崩溃）
        pass
    return hmac.new(raw.encode("utf-8"), b"zc-secret-v1", hashlib.sha256).digest()


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hmac.new(key, b"zc-enc" + nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def encrypt_secret(plaintext: str) -> str:
    """加密任意短文本（API Key 等）；返回 ``enc:v1:<nonce_b64>:<ct_b64>:<tag_b64>``。"""
    if plaintext is None:
        plaintext = ""
    key = _master_key()
    nonce = os.urandom(16)
    data = plaintext.encode("utf-8")
    stream = _keystream(key, nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, stream))
    tag = hmac.new(key, b"zc-tag" + nonce + ct, hashlib.sha256).digest()
    return "enc:v1:{}:{}:{}".format(
        base64.urlsafe_b64encode(nonce).decode("ascii"),
        base64.urlsafe_b64encode(ct).decode("ascii"),
        base64.urlsafe_b64encode(tag).decode("ascii"),
    )


def decrypt_secret(token: str) -> str:
    """解密 ``encrypt_secret`` 的结果；篡改/格式错误抛 ValueError。"""
    if not isinstance(token, str):
        raise ValueError("密文格式错误")
    parts = token.split(":")
    if len(parts) != 5 or parts[0] != "enc" or parts[1] != "v1":
        raise ValueError("密文格式错误")
    try:
        nonce = base64.urlsafe_b64decode(parts[2].encode("ascii"))
        ct = base64.urlsafe_b64decode(parts[3].encode("ascii"))
        tag = base64.urlsafe_b64decode(parts[4].encode("ascii"))
    except (ValueError, TypeError) as exc:
        raise ValueError("密文格式错误") from exc
    key = _master_key()
    expected = hmac.new(key, b"zc-tag" + nonce + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(expected, tag):
        raise ValueError("密文校验失败")
    stream = _keystream(key, nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, stream)).decode("utf-8")


# ---------------------------------------------------------------------------
# 令牌、验证码与脱敏
# ---------------------------------------------------------------------------
def new_secret(prefix: str = "", nbytes: int = 24) -> str:
    token = secrets.token_hex(nbytes)
    return f"{prefix}{token}"


def hash_token(token: str) -> str:
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def random_code(length: int = 6) -> str:
    return "".join(secrets.choice("0123456789") for _ in range(length))


def new_state(nbytes: int = 20) -> str:
    return secrets.token_urlsafe(nbytes)


def mask_secret(secret: str) -> str:
    s = secret or ""
    if len(s) <= 10:
        return "…" if s else ""
    return f"{s[:6]}…{s[-4:]}"


def mask_email(email: str) -> str:
    email = (email or "").strip()
    if "@" not in email:
        return email[:2] + "***" if email else ""
    local, _, domain = email.partition("@")
    if len(local) <= 1:
        return f"*@{domain}"
    return f"{local[0]}***{local[-1]}@{domain}"


def mask_phone(phone: str) -> str:
    phone = (phone or "").strip()
    if len(phone) < 7:
        return phone[:3] + "****" if phone else ""
    return f"{phone[:3]}****{phone[-4:]}"


def safe_filename(name: str, fallback: str = "file.bin") -> str:
    """只保留安全文件名（去掉路径分隔符与不可见字符）。"""
    base = Path(str(name or "")).name
    cleaned = "".join(ch for ch in base if ch.isprintable() and ch not in '\\/:*?"<>|')
    cleaned = cleaned.strip().strip(".")
    return cleaned[:120] or fallback


def random_avatar() -> str:
    return pick_avatar_color(secrets.token_hex(4))


__all__ = [
    "avatar_colors",
    "pick_avatar_color",
    "hash_password",
    "verify_password",
    "password_problem",
    "encrypt_secret",
    "decrypt_secret",
    "new_secret",
    "hash_token",
    "random_code",
    "new_state",
    "mask_secret",
    "mask_email",
    "mask_phone",
    "safe_filename",
    "random_avatar",
]
