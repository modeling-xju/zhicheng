"""V3 社区模块：项目分享（Showcase）、Star、Fork、成果与附件。

对应 docs/API-V3.md §3 / §7。所有函数由 ``app/server.py`` 直接调用，
本模块不依赖 HTTP 层，也不修改 store/server/presenter。

约定
----
* ``viewer`` 为当前登录用户 dict（至少含 ``id``，管理员 ``role == "admin"``）或 ``None``。
* 私有 / 已下架（hidden）的分享对非作者、非管理员一律抛 404 ``SHOWCASE_NOT_FOUND``，
  不泄露存在性；公开分享上的越权管理操作抛 403 ``FORBIDDEN``。
* 返回值形状（供 server 接线，亦见各函数 docstring）：
  - ``publish`` / ``update_showcase`` / ``refresh_showcase`` -> ``{"showcase": Detail}``
  - ``get_showcase`` -> ``Detail``（裸对象）
  - ``list_showcases`` -> ``{"items", "total", "page", "limit", "pages", "tags", "mine"}``
  - ``delete_showcase`` / ``delete_artifact`` -> ``{"ok": True}``
  - ``star`` / ``unstar`` -> ``{"starred": bool, "stars": int}``
  - ``fork`` -> ``{"project", "showcase_id", "already", "fork_of", "prompt_count"}``
  - ``add_artifact`` -> ``{"artifact": {...}}``
  - ``upload_asset`` -> ``{"asset": {...}}``
  - ``get_asset`` -> ``{"asset": {...}, "path": <绝对路径>}``
  - ``admin_list_showcases`` -> ``{"items": [卡片 + owner + project_id], "total"}``
  - ``admin_set_status`` -> ``Detail``（裸对象，router 再包 ``{"showcase": ...}``）
  - ``generate_readme`` -> ``str``
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from . import errors, registry, secure, services
from .engine.masking import mask_project
from .store import new_id, now_iso

__all__ = [
    "publish",
    "list_showcases",
    "get_showcase",
    "update_showcase",
    "refresh_showcase",
    "delete_showcase",
    "star",
    "unstar",
    "fork",
    "add_artifact",
    "delete_artifact",
    "upload_asset",
    "get_asset",
    "admin_list_showcases",
    "admin_set_status",
    "generate_readme",
]

# ---------------------------------------------------------------------------
# 常量（与 docs/API-V3.md §3 对齐）
# ---------------------------------------------------------------------------

DEFAULT_LICENSE = "CC BY-NC-SA 4.0"
DEFAULT_AVATAR_COLOR = "#d4573f"
DEFAULT_AUTHOR_NAME = "匿名创作者"

TITLE_MIN, TITLE_MAX = 2, 60
TAGLINE_MAX = 200
TAGS_MAX = 5
TAG_LEN_MAX = 12
README_MAX = 20000
README_AUTO_MAX = 6000
EXCERPT_MAX = 140
ARTIFACT_TITLE_MAX = 200
ARTIFACT_TEXT_MAX = 20000
ARTIFACTS_MAX = 12
ARTIFACT_CONTENT_DETAIL_MAX = 20000
DETAIL_PROMPT_TEXT_MAX = 20000
ASSETS_MAX = 8
ASSET_MAX_BYTES = 6 * 1024 * 1024
ASSET_FILENAME_MAX = 120
LICENSE_MAX = 60
QUERY_MAX = 80

VISIBILITIES = ("public", "private")
STATUSES = ("published", "hidden")
ARTIFACT_KINDS = ("execution", "text", "link", "asset")

# 排序：文档为 stars | recent | forks；兼容 latest / hot 别名。
SORT_ALIASES = {
    "stars": "stars",
    "hot": "stars",
    "recent": "recent",
    "latest": "recent",
    "new": "recent",
    "forks": "forks",
}

# 扩展名 -> 允许声明的 MIME 集合；扩展名白名单即文档允许的类型。
_EXT_MIME: dict[str, tuple[str, ...]] = {
    ".png": ("image/png",),
    ".jpg": ("image/jpeg", "image/jpg"),
    ".jpeg": ("image/jpeg", "image/jpg"),
    ".webp": ("image/webp",),
    ".gif": ("image/gif",),
    ".pdf": ("application/pdf",),
    ".zip": ("application/zip", "application/x-zip-compressed"),
    ".md": ("text/markdown", "text/plain", "text/x-markdown"),
    ".txt": ("text/plain",),
    ".mmd": ("text/plain", "text/x-mermaid"),
    ".drawio": ("application/xml", "text/xml", "application/octet-stream"),
}
_CANONICAL_MIME: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".pdf": "application/pdf",
    ".zip": "application/zip",
    ".md": "text/markdown",
    ".txt": "text/plain",
    ".mmd": "text/plain",
    ".drawio": "application/xml",
}
_ASSET_EXT_BY_MIME: dict[str, str] = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "application/pdf": ".pdf",
    "application/zip": ".zip",
    "text/markdown": ".md",
    "text/plain": ".txt",
    "application/xml": ".drawio",
}
_ASSET_DIR_NAME = "community_assets"

# 分享快照 data 中排除的项目私有补充字段（不进入公开快照 / fork / README）。
_EXCLUDED_SNAPSHOT_FIELDS = ("raw_notes", "extra_requirements")

_FALLBACK_STAGE = {
    "key": "initiation",
    "no": 1,
    "verb": "立",
    "label": "立项与规划",
    "english": "INITIATE",
    "subtitle": "把想法立成可验收的项目基线",
}
_FALLBACK_STAGES = [
    _FALLBACK_STAGE,
    {"key": "design", "no": 2, "verb": "绘", "label": "规划设计", "english": "DESIGN", "subtitle": "先画图，再写代码"},
    {"key": "build", "no": 3, "verb": "造", "label": "开发实现", "english": "BUILD", "subtitle": "前后端、版本与日志同步落地"},
    {"key": "assure", "no": 4, "verb": "守", "label": "测试运维", "english": "ASSURE", "subtitle": "把安全、质量与文档守成证据"},
    {"key": "retro", "no": 5, "verb": "炼", "label": "复盘迭代", "english": "REFLECT", "subtitle": "让每一次使用结果都炼成经验"},
]


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------


def _loads(raw: Any, default: Any) -> Any:
    if raw is None or raw == "":
        return default
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _text(value: Any, limit: int | None = None) -> str:
    if value is None:
        return ""
    s = str(value).strip()
    if limit is not None and len(s) > limit:
        return s[:limit].rstrip()
    return s


def _opt_label(field: str, value: Any) -> str:
    if value is None or value == "":
        return ""
    try:
        return str(services.option_label(field, value))
    except Exception:  # noqa: BLE001 - 展示标签失败时退回原值
        return str(value)


def _stage_brief(stage_key: str | None) -> dict[str, Any]:
    key = stage_key or "initiation"
    stage = registry.STAGES_BY_KEY.get(key) if hasattr(registry, "STAGES_BY_KEY") else None
    if not stage:
        for item in registry.STAGES:
            if item.get("key") == key:
                stage = item
                break
    if not stage:
        stage = _FALLBACK_STAGE
    return {
        "key": stage.get("key", key),
        "no": stage.get("no", 1),
        "verb": stage.get("verb", ""),
        "label": stage.get("label", ""),
    }


def _agent_name(agent_key: str) -> str:
    agent = registry.AGENTS.get(agent_key) or {}
    return str(agent.get("name") or agent_key or "")


def _detail_label(key: str) -> str:
    if not key:
        return ""
    try:
        return str(registry.detail_label(key))
    except Exception:  # noqa: BLE001
        return {"brief": "精简档", "standard": "标准档", "deep": "深度档"}.get(str(key), str(key))


def _quality_label(quality: Any) -> str:
    """把 quality dict 转成可读短文本（前端直接 esc 展示）。"""
    if not quality:
        return ""
    if isinstance(quality, str):
        return quality[:60]
    if not isinstance(quality, dict):
        return ""
    status = str(quality.get("status") or "").lower()
    labels = {
        "pass": "通过",
        "passed": "通过",
        "ok": "通过",
        "warn": "有提醒",
        "warning": "有提醒",
        "fail": "未通过",
        "failed": "未通过",
        "pending": "待质检",
    }
    label = labels.get(status, "已质检" if status else "已质检")
    score = quality.get("score")
    try:
        score_num = int(round(float(score))) if score is not None and score != "" else None
    except (TypeError, ValueError):
        score_num = None
    if score_num is not None:
        return f"{label} · {score_num} 分"
    return label


def _source_label(source: Any) -> str:
    """把 source dict 转成可读短文本（前端直接 esc 展示）。"""
    if not source:
        return ""
    if isinstance(source, str):
        return source[:80]
    if not isinstance(source, dict):
        return ""
    provider = _text(source.get("provider"))
    model = _text(source.get("model"))
    kind = _text(source.get("source"))
    if kind == "fork" or source.get("forked_from"):
        return "Fork 快照"
    if provider and model:
        return f"{provider} · {model}"[:80]
    if provider:
        return provider[:80]
    if model:
        return model[:80]
    if kind:
        return kind[:80]
    return "项目内生成"


def _is_inline_mime(mime: str) -> bool:
    m = str(mime or "").lower()
    return m.startswith("image/") or m == "application/pdf"


def _excerpt(readme: str, limit: int = EXCERPT_MAX) -> str:
    s = str(readme or "")
    if not s:
        return ""
    s = re.sub(r"```.*?```", " ", s, flags=re.S)
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", s)
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"^\s{0,3}#{1,6}\s*", "", s, flags=re.M)
    s = re.sub(r"^\s{0,3}>\s?", "", s, flags=re.M)
    s = re.sub(r"[*_`~|]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:limit].rstrip()


def _md_cell(value: Any, limit: int = 90) -> str:
    s = re.sub(r"\s+", " ", _text(value))
    s = s.replace("|", "／")
    if limit and len(s) > limit:
        s = s[: limit - 1].rstrip() + "…"
    return s


def _like_pattern(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _hash_seed(project_id: str) -> str:
    return hashlib.sha1(project_id.encode("utf-8")).hexdigest()[:4]


# ---------------------------------------------------------------------------
# 错误
# ---------------------------------------------------------------------------


def _not_found(message: str = "分享不存在或已下架") -> errors.ApiError:
    return errors.ApiError("SHOWCASE_NOT_FOUND", message, 404)


def _artifact_not_found(message: str = "成果不存在") -> errors.ApiError:
    return errors.ApiError("ARTIFACT_NOT_FOUND", message, 404)


def _asset_not_found(message: str = "附件不存在") -> errors.ApiError:
    return errors.ApiError("ASSET_NOT_FOUND", message, 404)


def _forbidden(message: str = "没有权限执行此操作") -> errors.ApiError:
    return errors.ApiError("FORBIDDEN", message, 403)


def _unauthenticated(message: str = "请先登录后再操作") -> errors.ApiError:
    return errors.ApiError("UNAUTHENTICATED", message, 401)


def _cannot_fork(message: str) -> errors.ApiError:
    return errors.ApiError("CANNOT_FORK", message, 422)


def _validation(message: str, details: list[dict[str, Any]] | None = None) -> errors.ApiError:
    return errors.ApiError("VALIDATION_FAILED", message, 422, details or [])


def _raise_validation(errs: list[dict[str, Any]]) -> None:
    if not errs:
        return
    message = errs[0].get("message") if len(errs) == 1 else f"参数校验失败（{len(errs)} 项）"
    raise _validation(str(message or "参数校验失败"), errs)


def _field_error(errs: list[dict[str, Any]], field: str, message: str) -> None:
    errs.append({"field": field, "message": message})


# ---------------------------------------------------------------------------
# 数据库访问（沿用 Store 的连接与 RLock；不修改 store.py）
# ---------------------------------------------------------------------------


@contextmanager
def _tx(store):
    with store._lock:
        with store._conn:
            yield store._conn


def _rows(store, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    with store._lock:
        cur = store._conn.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _row(store, sql: str, params: tuple = ()) -> dict[str, Any] | None:
    with store._lock:
        cur = store._conn.execute(sql, params)
        r = cur.fetchone()
    return dict(r) if r is not None else None


# ---------------------------------------------------------------------------
# 用户 / 权限
# ---------------------------------------------------------------------------


def _viewer_id(viewer: Any) -> str:
    if not isinstance(viewer, dict):
        return ""
    return str(viewer.get("id") or "")


def _is_admin(viewer: Any) -> bool:
    if not isinstance(viewer, dict):
        return False
    return str(viewer.get("role") or "") == "admin"


def _is_admin_uid(store, uid: str) -> bool:
    if not uid:
        return False
    row = _row(store, "SELECT role FROM users WHERE id = ?", (uid,))
    return bool(row and row.get("role") == "admin")


def _viewer_for_uid(store, uid: str) -> dict[str, Any]:
    user = _row(store, "SELECT id, role FROM users WHERE id = ?", (uid,)) if uid else None
    return {"id": uid, "role": (user or {}).get("role") or ""}


def _user_row(store, uid: str) -> dict[str, Any] | None:
    if not uid:
        return None
    return _row(store, "SELECT * FROM users WHERE id = ?", (uid,))


def _email_prefix(email: Any) -> str:
    s = str(email or "").strip()
    if "@" in s:
        return s.split("@", 1)[0]
    return s


def _author_public(store, uid: str, *, admin: bool = False) -> dict[str, Any]:
    """公开作者视图：只暴露 nickname/头像/bio；管理员额外带 email。"""
    user = _user_row(store, uid)
    if not user:
        out: dict[str, Any] = {
            "id": uid or "",
            "name": DEFAULT_AUTHOR_NAME,
            "avatar_color": DEFAULT_AVATAR_COLOR,
            "bio": "",
        }
        if admin:
            out["email"] = ""
        return out
    name = _text(user.get("name")) or _email_prefix(user.get("email")) or DEFAULT_AUTHOR_NAME
    out = {
        "id": str(user.get("id") or uid),
        "name": name[:40],
        "avatar_color": _text(user.get("avatar_color")) or DEFAULT_AVATAR_COLOR,
        "bio": _text(user.get("bio"))[:160],
    }
    if admin:
        out["email"] = _text(user.get("email"))
        out["role"] = _text(user.get("role"))
    return out


def _load_project(store, project_id: str) -> dict[str, Any]:
    try:
        project = store.get_project(project_id)
    except Exception:  # noqa: BLE001 - 兼容 get_project 抛错实现
        project = None
    if not project:
        raise errors.ApiError("NOT_FOUND", "项目不存在或已被删除", 404)
    return project


def _project_role(store, project_id: str, uid: str) -> str | None:
    """项目内角色：owner / editor / viewer / admin；无权限返回 None。"""
    if not uid:
        return None
    proj = _row(store, "SELECT user_id FROM projects WHERE id = ?", (project_id,))
    if not proj:
        return None
    if proj.get("user_id") == uid:
        return "owner"
    if _is_admin_uid(store, uid):
        return "admin"
    member = _row(
        store,
        "SELECT role FROM project_members WHERE project_id = ? AND user_id = ?",
        (project_id, uid),
    )
    return member.get("role") if member else None


def _fetch_showcase(store, sid: str) -> dict[str, Any] | None:
    return _row(store, "SELECT * FROM showcases WHERE id = ?", (sid,))


def _is_public_published(row: dict[str, Any]) -> bool:
    return row.get("visibility") == "public" and row.get("status") == "published"


def _viewer_can_see(store, row: dict[str, Any], viewer: Any = None, uid: str = "") -> bool:
    vid = uid or _viewer_id(viewer)
    if _is_public_published(row):
        return True
    if not vid:
        return False
    if vid == row.get("owner_id"):
        return True
    return _is_admin(viewer) or _is_admin_uid(store, vid)


def _visible_row(store, sid: str, viewer: Any = None, uid: str = "") -> dict[str, Any]:
    """读取当前调用者可见的分享；不可见时抛 404（不泄露存在性）。"""
    row = _fetch_showcase(store, sid)
    if not row:
        raise _not_found()
    if not _viewer_can_see(store, row, viewer, uid):
        raise _not_found()
    return row


def _manage_row(
    store,
    sid: str,
    uid: str = "",
    viewer: Any = None,
) -> tuple[dict[str, Any], bool, bool]:
    """读取并校验管理权限（作者或管理员）。

    返回 ``(row, is_owner, is_admin)``。未登录 -> 401；分享不存在 -> 404；
    私有/下架且非作者/管理员 -> 404；公开但越权 -> 403。
    """
    row = _fetch_showcase(store, sid)
    if not row:
        raise _not_found()
    vid = uid or _viewer_id(viewer)
    if not vid:
        raise _unauthenticated()
    admin = _is_admin(viewer) or _is_admin_uid(store, vid)
    is_owner = vid == row.get("owner_id")
    if not (admin or is_owner):
        if _is_public_published(row):
            raise _forbidden("只有分享作者或管理员可以执行此操作")
        raise _not_found()
    return row, is_owner, admin


# ---------------------------------------------------------------------------
# 快照：脱敏项目数据 / 提示词 / 项目快照 JSON
# ---------------------------------------------------------------------------


def _safe_project(project: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """读取项目 data 白名单字段并脱敏；排除 raw_notes/extra_requirements。"""
    data = project.get("data") if isinstance(project.get("data"), dict) else {}
    flat: dict[str, Any] = {}
    for field in registry.PROJECT_META_FIELDS:
        if field in _EXCLUDED_SNAPSHOT_FIELDS:
            continue
        value = data.get(field)
        if value is None or value == "":
            continue
        flat[field] = value
    try:
        safe, report = mask_project(flat)
    except Exception:  # noqa: BLE001 - 脱敏引擎异常时只保留非字符串展示字段，绝不落原文
        safe, report = {}, {"count": 0, "types": {}, "fields": [], "items": [], "has_sensitive": False}
        for field, value in flat.items():
            safe[field] = value if not isinstance(value, str) else ""
    out: dict[str, Any] = {}
    for field in registry.PROJECT_META_FIELDS:
        if field in _EXCLUDED_SNAPSHOT_FIELDS:
            continue
        if field in safe and safe[field] not in (None, ""):
            out[field] = safe[field]
    return out, report


def _safe_settings(project: dict[str, Any]) -> dict[str, Any]:
    raw = project.get("settings") if isinstance(project.get("settings"), dict) else {}
    try:
        return services.normalize_settings(None, raw)
    except Exception:  # noqa: BLE001
        return dict(raw)


def _collect_prompts(store, project_id: str) -> list[dict[str, Any]]:
    """收集项目当前提示词快照（按 13 条流水线顺序；只收录已生成的）。"""
    try:
        current = {p["agent_key"]: p for p in store.list_current_prompts(project_id)}
    except Exception:  # noqa: BLE001
        current = {}
    out: list[dict[str, Any]] = []
    for pos, key in enumerate(registry.AGENT_ORDER):
        prompt = current.get(key)
        if not prompt:
            continue
        agent = registry.AGENTS.get(key) or {}
        stage_brief = _stage_brief(agent.get("stage"))
        text = str(prompt.get("text") or "")
        title = _text(agent.get("tagline")) or _text(agent.get("name")) or key
        out.append(
            {
                "agent_key": key,
                "position": pos,
                "agent_name": _text(agent.get("name")) or key,
                "glyph": _text(agent.get("glyph")),
                "stage": stage_brief["key"],
                "stage_label": stage_brief["label"],
                "title": title[:120],
                "text": text,
                "detail": _text(prompt.get("detail_label")) or _text(prompt.get("detail")),
                "tokens": int(prompt.get("tokens") or 0),
                "version": int(prompt.get("version") or 1),
                "quality": prompt.get("quality") if isinstance(prompt.get("quality"), dict) else {},
                "source": prompt.get("source") if isinstance(prompt.get("source"), dict) else {},
                "created_at": _text(prompt.get("created_at")) or now_iso(),
            }
        )
    return out


def _stage_for_prompts(keys: list[str]) -> dict[str, Any]:
    """根据已生成提示词推断项目所处阶段（最高阶段）。"""
    stages = list(registry.STAGES) or _FALLBACK_STAGES
    order = [s.get("key") for s in stages]
    best = 0
    for key in keys:
        agent = registry.AGENTS.get(key) or {}
        stage_key = agent.get("stage")
        if stage_key in order:
            best = max(best, order.index(stage_key))
    stage = stages[best] if stages else _FALLBACK_STAGE
    return {
        "key": stage.get("key", "initiation"),
        "no": stage.get("no", 1),
        "verb": stage.get("verb", ""),
        "label": stage.get("label", ""),
    }


def _tech_stack(data: dict[str, Any]) -> list[str]:
    labels: list[str] = []
    for field in ("frontend_stack", "backend_stack", "database", "diagram_tool", "deployment"):
        label = _opt_label(field, data.get(field))
        if label and label not in labels:
            labels.append(label)
    return labels[:6]


def _int_or_none(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _make_snapshot(
    store,
    project: dict[str, Any],
    prompts: list[dict[str, Any]],
    *,
    license: str,
    readme_auto: bool,
) -> dict[str, Any]:
    """构建 showcase.project_snapshot：公开摘要 + 脱敏 data + settings（供 fork）。"""
    safe_data, report = _safe_project(project)
    settings = _safe_settings(project)
    code = _text(project.get("code"))
    name = _text(safe_data.get("name")) or code or "未命名项目"
    stage = _stage_for_prompts([p["agent_key"] for p in prompts])
    snapshot: dict[str, Any] = {
        "snapshot_version": 1,
        "captured_at": now_iso(),
        "code": code,
        "name": name[:TITLE_MAX],
        "tagline": _text(safe_data.get("description"))[:TAGLINE_MAX],
        "project_type": _text(safe_data.get("project_type")),
        "project_type_label": _opt_label("project_type", safe_data.get("project_type")),
        "tech_stack": _tech_stack(safe_data),
        "duration_weeks": _int_or_none(safe_data.get("planned_weeks")),
        "stage": stage,
        "stage_label": stage.get("label", ""),
        "progress": {
            "percent": _int_or_none(safe_data.get("percent_complete")),
            "elapsed_weeks": _int_or_none(safe_data.get("elapsed_weeks")),
            "planned_weeks": _int_or_none(safe_data.get("planned_weeks")),
            "generated": len(prompts),
            "total": len(registry.AGENT_ORDER),
        },
        "prompt_count": len(prompts),
        "license": license or DEFAULT_LICENSE,
        "readme_auto": 1 if readme_auto else 0,
        "masking": {
            "count": int(report.get("count") or 0),
            "types": report.get("types") or {},
        },
        "data": safe_data,
        "settings": settings,
    }
    return snapshot


def _public_snapshot(store, row: dict[str, Any], snapshot: dict[str, Any] | None = None) -> dict[str, Any]:
    """对外展示的 project_snapshot 白名单（不含 data/settings）。"""
    snap = snapshot if isinstance(snapshot, dict) else _loads(row.get("project_snapshot"), {})
    if not isinstance(snap, dict):
        snap = {}
    code = _text(snap.get("code")) or _project_code(store, row.get("project_id") or "")
    raw_stage = snap.get("stage")
    if isinstance(raw_stage, dict):
        stage = {
            "key": _text(raw_stage.get("key")) or "initiation",
            "no": raw_stage.get("no", 1),
            "verb": _text(raw_stage.get("verb")),
            "label": _text(raw_stage.get("label")),
        }
    elif isinstance(raw_stage, str) and raw_stage:
        stage = _stage_brief(raw_stage)
    else:
        stage = _stage_brief("initiation")
    tech = snap.get("tech_stack")
    if not isinstance(tech, list):
        tech = []
    progress = snap.get("progress") if isinstance(snap.get("progress"), dict) else {}
    return {
        "code": code,
        "name": _text(snap.get("name")) or _text(row.get("title")) or "未命名项目",
        "tagline": _text(snap.get("tagline")) or _text(row.get("tagline")),
        "project_type": _text(snap.get("project_type")),
        "project_type_label": _text(snap.get("project_type_label"))
        or _opt_label("project_type", snap.get("project_type")),
        "tech_stack": [str(x) for x in tech][:6],
        "duration_weeks": snap.get("duration_weeks"),
        "stage": stage,
        "stage_key": stage["key"],
        "stage_label": stage["label"],
        "progress": {
            "percent": progress.get("percent"),
            "elapsed_weeks": progress.get("elapsed_weeks"),
            "planned_weeks": progress.get("planned_weeks"),
            "generated": progress.get("generated", int(row.get("prompt_count") or 0)),
            "total": progress.get("total", len(registry.AGENT_ORDER)),
        },
        "prompt_count": int(snap.get("prompt_count", row.get("prompt_count") or 0) or 0),
        "license": _text(snap.get("license")) or DEFAULT_LICENSE,
        "captured_at": _text(snap.get("captured_at")),
    }


def _project_code(store, project_id: str) -> str:
    if not project_id:
        return ""
    proj = _row(store, "SELECT code FROM projects WHERE id = ?", (project_id,))
    return _text(proj.get("code")) if proj else ""


# ---------------------------------------------------------------------------
# 作者 / 来源 / 计数 / 卡片
# ---------------------------------------------------------------------------


def _stars_count(store, sid: str) -> int:
    row = _row(store, "SELECT COUNT(*) AS c FROM showcase_stars WHERE showcase_id = ?", (sid,))
    return int(row["c"]) if row else 0


def _forks_count(store, sid: str) -> int:
    row = _row(store, "SELECT COUNT(*) AS c FROM showcase_forks WHERE showcase_id = ?", (sid,))
    return int(row["c"]) if row else 0


def _starred(store, sid: str, uid: str) -> bool:
    if not uid:
        return False
    return _row(store, "SELECT 1 AS x FROM showcase_stars WHERE showcase_id = ? AND user_id = ?", (sid, uid)) is not None


def _fork_row(store, sid: str, uid: str) -> dict[str, Any] | None:
    if not uid:
        return None
    return _row(
        store,
        "SELECT * FROM showcase_forks WHERE showcase_id = ? AND user_id = ?",
        (sid, uid),
    )


def _forked_view(store, sid: str, uid: str) -> tuple[bool, str]:
    """返回 (是否曾 fork, 当前可继续编辑的 fork 项目 id)。"""
    fork = _fork_row(store, sid, uid)
    if not fork:
        return False, ""
    pid = _text(fork.get("project_id"))
    if pid and _row(store, "SELECT 1 AS x FROM projects WHERE id = ?", (pid,)) is not None:
        return True, pid
    return True, ""


def _source_info(store, row: dict[str, Any]) -> dict[str, Any] | None:
    """分享的来源（Fork 自哪个分享）。普通发布为 None。"""
    sid = _text(row.get("source_showcase_id"))
    if not sid:
        return None
    title = _text(row.get("source_showcase_title"))
    author_name = _text(row.get("source_author_name"))
    if not title or not author_name:
        src = _fetch_showcase(store, sid)
        if src:
            title = title or _text(src.get("title"))
            if not author_name:
                author_name = _author_public(store, src.get("owner_id") or "")["name"]
    return {
        "id": sid,
        "title": title or "已删除的分享",
        "author_name": author_name or DEFAULT_AUTHOR_NAME,
    }


def _project_source_fields(
    store,
    project: dict[str, Any],
    existing: dict[str, Any] | None,
) -> tuple[str, str, str]:
    """发布时写入 showcases.source_*：来自项目自身的 fork 来源（若项目是 fork 出来的）。"""
    src_id = _text(project.get("source_showcase_id"))
    if not src_id:
        # 普通项目：若更新已有分享且旧值存在（历史兼容），保留旧值；否则为空。
        if existing:
            return (
                _text(existing.get("source_showcase_id")),
                _text(existing.get("source_showcase_title")),
                _text(existing.get("source_author_name")),
            )
        return "", "", ""
    title = _text(project.get("source_showcase_title"))
    author_name = _text(project.get("source_author_name"))
    if not title or not author_name:
        src = _fetch_showcase(store, src_id)
        if src:
            title = title or _text(src.get("title"))
            if not author_name:
                author_name = _author_public(store, src.get("owner_id") or "")["name"]
    return src_id, title, author_name


def _card(
    store,
    row: dict[str, Any],
    *,
    viewer: Any = None,
    admin: bool = False,
    admin_owner: bool = False,
    project_code: str | None = None,
) -> dict[str, Any]:
    """ShowcaseCard（docs/API-V3.md §3）。"""
    vid = _viewer_id(viewer)
    snapshot = _loads(row.get("project_snapshot"), {})
    if not isinstance(snapshot, dict):
        snapshot = {}
    tags = _loads(row.get("tags"), [])
    if not isinstance(tags, list):
        tags = []
    tags = [str(t) for t in tags if str(t).strip()]
    author = _author_public(store, row.get("owner_id") or "", admin=admin_owner)
    source = _source_info(store, row)
    stars = _stars_count(store, row["id"])
    forks = _forks_count(store, row["id"])
    is_mine = bool(vid) and vid == row.get("owner_id")
    forked, forked_project_id = _forked_view(store, row["id"], vid) if vid else (False, "")
    code = project_code or _text(snapshot.get("code")) or _project_code(store, row.get("project_id") or "")
    item: dict[str, Any] = {
        "id": row["id"],
        "title": row["title"],
        "tagline": _text(row.get("tagline")),
        "summary": _text(row.get("tagline")),
        "tags": tags,
        "cover_seed": _text(row.get("cover_seed")),
        "author": author,
        "visibility": row.get("visibility") or "private",
        "status": row.get("status") or "published",
        "stars": stars,
        "forks": forks,
        "prompt_count": int(row.get("prompt_count") or 0),
        "artifact_count": int(row.get("artifact_count") or 0),
        "readme_excerpt": _excerpt(row.get("readme") or ""),
        "project_code": code,
        "source_showcase": source,
        "forked_from": source,
        "starred": _starred(store, row["id"], vid),
        "is_mine": is_mine,
        "mine": is_mine,
        "can_star": _is_public_published(row),
        "can_fork": bool(vid) and not is_mine and _is_public_published(row),
        "forked": forked,
        "forked_from_project_id": forked_project_id,
        "license": _text(snapshot.get("license")) or DEFAULT_LICENSE,
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
        "published_at": row.get("published_at"),
    }
    if is_mine or admin:
        item["project_id"] = row.get("project_id") or ""
        item["can_edit"] = True
        item["is_author"] = is_mine
    return item


# ---------------------------------------------------------------------------
# 成果 / 附件输出
# ---------------------------------------------------------------------------


def _asset_public(row: dict[str, Any]) -> dict[str, Any]:
    aid = row["id"]
    return {
        "id": aid,
        "filename": row.get("filename") or "",
        "mime": row.get("mime") or "application/octet-stream",
        "size": int(row.get("size") or 0),
        "url": f"/api/community/assets/{aid}",
        "inline": _is_inline_mime(row.get("mime") or ""),
        "created_at": row.get("created_at"),
    }


def _assets_public(store, sid: str) -> list[dict[str, Any]]:
    rows = _rows(
        store,
        "SELECT * FROM showcase_assets WHERE showcase_id = ? ORDER BY created_at ASC, rowid ASC",
        (sid,),
    )
    return [_asset_public(r) for r in rows]


def _artifact_public(
    store,
    row: dict[str, Any],
    *,
    can_delete: bool = False,
    asset_map: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    kind = row.get("kind") or "text"
    agent_key = row.get("agent_key") or ""
    agent_name = _agent_name(agent_key) if agent_key else ""
    asset_id = row.get("asset_id") or ""
    asset = None
    if asset_id:
        if asset_map is not None:
            asset = asset_map.get(asset_id)
        else:
            asset = _row(store, "SELECT * FROM showcase_assets WHERE id = ?", (asset_id,))
    filename = row.get("filename") or ""
    mime = row.get("mime") or ""
    size = int(row.get("size") or 0)
    url = row.get("url") or ""
    if kind == "asset":
        if asset:
            filename = filename or asset.get("filename") or ""
            mime = mime or asset.get("mime") or ""
            size = size or int(asset.get("size") or 0)
        if not url and asset_id:
            url = f"/api/community/assets/{asset_id}"
    content = row.get("content") or ""
    if kind == "execution":
        content = content[:ARTIFACT_CONTENT_DETAIL_MAX]
    return {
        "id": row["id"],
        "kind": kind,
        "title": row.get("title") or "",
        "agent_key": agent_key,
        "agent_name": agent_name,
        "provider": row.get("provider") or "",
        "model": row.get("model") or "",
        "content": content,
        "url": url,
        "filename": filename,
        "mime": mime,
        "size": size,
        "asset_id": asset_id,
        "execution_id": row.get("execution_id") or "",
        "created_at": row.get("created_at"),
        "can_delete": bool(can_delete),
    }


def _artifacts_for(store, sid: str, *, can_delete: bool = False) -> list[dict[str, Any]]:
    rows = _rows(
        store,
        "SELECT * FROM showcase_artifacts WHERE showcase_id = ? ORDER BY created_at ASC, rowid ASC",
        (sid,),
    )
    assets = {
        a["id"]: a
        for a in _rows(store, "SELECT * FROM showcase_assets WHERE showcase_id = ?", (sid,))
    }
    return [_artifact_public(store, r, can_delete=can_delete, asset_map=assets) for r in rows]


def _prompt_items(store, row: dict[str, Any], snapshot: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    rows = _rows(
        store,
        "SELECT * FROM showcase_prompts WHERE showcase_id = ? ORDER BY position ASC, rowid ASC",
        (row["id"],),
    )
    snap = snapshot if isinstance(snapshot, dict) else _loads(row.get("project_snapshot"), {})
    if not isinstance(snap, dict):
        snap = {}
    settings = snap.get("settings") if isinstance(snap.get("settings"), dict) else {}
    detail_key = _text(settings.get("detail_level"))
    out: list[dict[str, Any]] = []
    for r in rows:
        agent_key = r.get("agent_key") or ""
        agent = registry.AGENTS.get(agent_key) or {}
        quality = _loads(r.get("quality"), {})
        source = _loads(r.get("source"), {})
        stage_key = r.get("stage") or agent.get("stage") or ""
        stage_brief = _stage_brief(stage_key)
        raw_text = str(r.get("text") or "")
        detail_label = _text(r.get("detail")) or _detail_label(detail_key)
        out.append(
            {
                "agent_key": agent_key,
                "agent_id": _text(agent.get("id")),
                "agent_name": _text(r.get("agent_name")) or _text(agent.get("name")) or agent_key,
                "glyph": _text(r.get("glyph")) or _text(agent.get("glyph")),
                "stage": stage_key,
                "stage_label": _text(r.get("stage_label")) or stage_brief["label"],
                "title": _text(r.get("title")) or _text(agent.get("tagline")) or _text(agent.get("name")) or agent_key,
                "text": raw_text[:DETAIL_PROMPT_TEXT_MAX],
                "detail": detail_label,
                "detail_label": detail_label,
                "detail_key": detail_key,
                "tokens": int(r.get("tokens") or 0),
                "version": int(r.get("version") or 1),
                "quality": _quality_label(quality),
                "quality_brief": quality if isinstance(quality, dict) else {},
                "source": _source_label(source),
                "source_detail": source if isinstance(source, dict) else {},
                "created_at": r.get("created_at"),
                "position": int(r.get("position") or 0),
            }
        )
    return out


# ---------------------------------------------------------------------------
# 详情
# ---------------------------------------------------------------------------


def _detail(store, row: dict[str, Any], viewer: Any = None) -> dict[str, Any]:
    """ShowcaseDetail（docs/API-V3.md §3 + 任务补充字段）。"""
    vid = _viewer_id(viewer)
    admin = _is_admin(viewer)
    is_author = bool(vid) and vid == row.get("owner_id")
    can_edit = is_author or admin
    card = _card(store, row, viewer=viewer, admin=admin)
    snapshot = _loads(row.get("project_snapshot"), {})
    if not isinstance(snapshot, dict):
        snapshot = {}
    artifacts = _artifacts_for(store, row["id"], can_delete=can_edit)
    assets = _assets_public(store, row["id"])
    prompts = _prompt_items(store, row, snapshot)
    public_snapshot = _public_snapshot(store, row, snapshot)
    readme = row.get("readme") or ""
    source = card.get("source_showcase")
    detail: dict[str, Any] = dict(card)
    detail.update(
        {
            "readme": readme,
            "readme_md": readme,
            "readme_auto": bool(row.get("readme_auto")),
            "license": _text(snapshot.get("license")) or DEFAULT_LICENSE,
            "prompts": prompts,
            "artifacts": artifacts,
            "assets": assets,
            "project_snapshot": public_snapshot,
            "is_author": is_author,
            "is_mine": is_author,
            "mine": is_author,
            "can_edit": can_edit,
            "can_delete": can_edit,
            "can_star": _is_public_published(row),
            "can_fork": bool(vid) and not is_author and _is_public_published(row),
            "forked_from": source,
            "stats": {
                "stars": card["stars"],
                "forks": card["forks"],
                "prompts": len(prompts),
                "artifacts": len(artifacts),
                "assets": len(assets),
                "tokens": sum(int(p.get("tokens") or 0) for p in prompts),
            },
        }
    )
    detail["prompt_count"] = len(prompts)
    detail["artifact_count"] = len(artifacts)
    detail["forked_from_project_id"] = card.get("forked_from_project_id", "")
    if can_edit:
        detail["project_id"] = row.get("project_id") or ""
        detail["is_author"] = is_author
    return detail


# ---------------------------------------------------------------------------
# README 自动生成
# ---------------------------------------------------------------------------


def _readme_project_view(project: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """把传入 generate_readme 的 project 统一成 (safe_data, prompts map)。"""
    if not isinstance(project, dict):
        return {}, {}
    raw: Any = project
    if isinstance(project.get("project"), dict):
        raw = project["project"]
    prompts_in = project.get("prompts")
    if prompts_in is None and raw is not project:
        prompts_in = raw.get("prompts")
    data = raw.get("data") if isinstance(raw.get("data"), dict) else raw
    # 若传的是扁平 data（直接 22 字段），data 即 raw；脱敏白名单字段。
    flat: dict[str, Any] = {}
    for field in registry.PROJECT_META_FIELDS:
        if field in _EXCLUDED_SNAPSHOT_FIELDS:
            continue
        value = data.get(field) if isinstance(data, dict) else None
        if value is None or value == "":
            continue
        flat[field] = value
    try:
        safe, _report = mask_project(flat)
    except Exception:  # noqa: BLE001
        safe = {k: (v if not isinstance(v, str) else "") for k, v in flat.items()}
    prompt_map: dict[str, dict[str, Any]] = {}
    if isinstance(prompts_in, dict):
        for key, item in prompts_in.items():
            if isinstance(item, dict):
                prompt_map[str(key)] = item
    elif isinstance(prompts_in, list):
        for item in prompts_in:
            if not isinstance(item, dict):
                continue
            key = _text(item.get("agent_key"))
            if key:
                prompt_map[key] = item
    return safe, prompt_map


def _readme_prompt_parts(prompt: dict[str, Any]) -> tuple[int, int, str]:
    """返回 (version, tokens, quality 可读文本)。"""
    version = _int_or_none(prompt.get("version")) or 1
    text = prompt.get("text") or ""
    tokens = _int_or_none(prompt.get("tokens"))
    if tokens is None:
        tokens = len(str(text)) // 2 or len(str(text))
    quality_raw = prompt.get("quality")
    if isinstance(quality_raw, str):
        try:
            quality_raw = json.loads(quality_raw)
        except (TypeError, ValueError):
            quality_raw = quality_raw
    quality = _quality_label(quality_raw) if quality_raw else ""
    return version, int(tokens), quality


def generate_readme(project: dict[str, Any]) -> str:
    """根据项目（脱敏白名单字段 + 提示词清单）生成中文 Markdown README（≤6000 字）。

    纯函数：不访问数据库、不联网、不写文件。``project`` 可为 ``store.get_project`` 的
    原始记录（可附带 ``prompts`` 列表），或扁平 data dict。敏感原文不会进入输出：
    仅使用白名单展示字段并再次经脱敏引擎处理。
    """
    safe, prompt_map = _readme_project_view(project)
    name = _md_cell(safe.get("name"), 60) or "未命名项目"
    code = _md_cell((project.get("code") if isinstance(project, dict) else "") or "", 20)
    description = _text(safe.get("description"))
    tagline = _text(safe.get("tagline")) or description
    project_type_label = _opt_label("project_type", safe.get("project_type"))
    course_profile_label = _opt_label("course_profile", safe.get("course_profile"))
    target_users = _text(safe.get("target_users"))
    scope = _text(safe.get("scope"))
    entities = _text(safe.get("entities"))
    compliance = _opt_label("compliance", safe.get("compliance"))
    sensitivity = _opt_label("sensitivity_level", safe.get("sensitivity_level"))
    license_value = _text(safe.get("license")) or DEFAULT_LICENSE

    lines: list[str] = []
    lines.append(f"# {name}")
    lines.append("")
    if tagline:
        lines.append(f"> {_md_cell(tagline, 180)}")
        lines.append("")
    if code:
        lines.append(f"- 项目编号：`{code}`")
    if project_type_label:
        lines.append(f"- 项目类型：{_md_cell(project_type_label, 60)}")
    if course_profile_label:
        lines.append(f"- 课程 / 标准档位：{_md_cell(course_profile_label, 60)}")
    if compliance:
        lines.append(f"- 合规基线：{_md_cell(compliance, 40)}")
    if sensitivity:
        lines.append(f"- 敏感级别：{_md_cell(sensitivity, 40)}")
    lines.append("")

    # 项目定位
    lines.append("## 项目定位")
    lines.append("")
    if description:
        lines.append(description[:600].strip())
    else:
        lines.append("作者未填写项目背景说明，可 Fork 后在项目档案中补充。")
    lines.append("")

    # 项目范围
    if target_users or scope or entities:
        lines.append("## 项目范围与对象")
        lines.append("")
        if target_users:
            lines.append(f"- **目标用户 / 干系人**：{_md_cell(target_users, 220)}")
        if scope:
            lines.append(f"- **核心范围 / 模块**：{_md_cell(scope, 320)}")
        if entities:
            lines.append(f"- **关键实体**：{_md_cell(entities, 220)}")
        lines.append("")

    # 技术栈
    stack_lines: list[str] = []
    for field, label in (
        ("frontend_stack", "前端"),
        ("backend_stack", "后端"),
        ("database", "数据库"),
        ("diagram_tool", "图纸工具"),
        ("deployment", "部署方式"),
    ):
        value = _opt_label(field, safe.get(field))
        if value:
            stack_lines.append(f"- **{label}**：{_md_cell(value, 100)}")
    if stack_lines:
        lines.append("## 技术栈")
        lines.append("")
        lines.extend(stack_lines)
        lines.append("")

    # 五阶段路线
    lines.append("## 五阶段路线")
    lines.append("")
    lines.append("| 阶段 | 目标 | 对应提示词 |")
    lines.append("| --- | --- | --- |")
    stages = list(registry.STAGES) or _FALLBACK_STAGES
    for stage in stages:
        stage_agents = [
            key
            for key in registry.AGENT_ORDER
            if (registry.AGENTS.get(key) or {}).get("stage") == stage.get("key")
        ]
        names = "、".join(_agent_name(k) for k in stage_agents) or "—"
        lines.append(
            f"| {stage.get('no', '')} · {_md_cell(stage.get('verb', ''), 4)} {_md_cell(stage.get('label', ''), 20)} "
            f"| {_md_cell(stage.get('subtitle', ''), 40)} | {_md_cell(names, 60)} |"
        )
    lines.append("")

    # 提示词清单
    present = [key for key in registry.AGENT_ORDER if key in prompt_map]
    lines.append("## 提示词清单")
    lines.append("")
    if present:
        lines.append(f"共 {len(present)}/{len(registry.AGENT_ORDER)} 条提示词已生成（按流水线顺序）：")
        lines.append("")
        lines.append("| # | 阶段 | 提示词 | 版本 | 字数 / Token | 质检 |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for idx, key in enumerate(present, start=1):
            agent = registry.AGENTS.get(key) or {}
            stage_brief = _stage_brief(agent.get("stage"))
            title = _text(agent.get("tagline")) or _text(agent.get("name")) or key
            version, tokens, quality = _readme_prompt_parts(prompt_map[key])
            lines.append(
                f"| {idx} | {_md_cell(stage_brief['label'], 12)} | {_md_cell(_agent_name(key), 16)} · {_md_cell(title, 34)} "
                f"| v{version} | {tokens} | {_md_cell(quality, 18) or '—'} |"
            )
        lines.append("")
        if len(present) < len(registry.AGENT_ORDER):
            missing = len(registry.AGENT_ORDER) - len(present)
            lines.append(f"> 另有 {missing} 条提示词尚未生成，Fork 后可在项目流水线中继续补全。")
            lines.append("")
        lines.append("分享页保存的是发布时刻的提示词快照；Fork 后可查看完整正文并继续重算。")
    else:
        lines.append("本分享尚未包含提示词快照（项目还未生成任何提示词）。Fork 后可在项目流水线中生成全部 13 条提示词。")
    lines.append("")

    # 成果说明
    lines.append("## 成果与附件")
    lines.append("")
    lines.append(
        "- 分享页可展示 AI 执行成果（`execution`）、文字成果（`text`）、链接成果（`link`）与附件（`asset`）。"
    )
    lines.append("- Fork 会复制脱敏后的项目档案与提示词快照，不包含原项目的变更历史、反馈与执行记录。")
    lines.append("")

    # 使用与致谢
    lines.append("## 使用与致谢")
    lines.append("")
    lines.append("- 欢迎 Star 收藏、Fork 后继续迭代；Fork 得到的项目可直接在流水线中查看、重算与导出。")
    lines.append("- 项目数据已脱敏：手机号、邮箱、身份证号、学号等敏感信息已掩码，原始备注与补充要求不会进入分享快照。")
    lines.append("- 本套提示词按「五阶段 · 13 条」流水线组织：立项与规划 → 规划设计 → 开发实现 → 测试运维 → 复盘迭代。")
    lines.append(f"- 分享许可：{_md_cell(license_value, 60)}（转载或二次分发请遵循作者声明）。")
    lines.append("- 本 README 由「智程提示词工坊」根据项目脱敏档案与提示词快照自动生成。")
    lines.append("")

    text = "\n".join(lines).strip() + "\n"
    if len(text) > README_AUTO_MAX:
        tail = "\n\n> 自动生成内容已截断，完整提示词请查看分享页或 Fork 后继续阅读。\n"
        cut = README_AUTO_MAX - len(tail)
        text = text[:cut].rstrip() + tail
        if len(text) > README_AUTO_MAX:
            text = text[:README_AUTO_MAX]
    return text


def _auto_readme_from_project(store, project: dict[str, Any], prompts: list[dict[str, Any]]) -> str:
    """基于当前项目 + 当前提示词生成自动 README（≤6000）。"""
    return generate_readme({**project, "prompts": prompts})


def _auto_readme_from_snapshot(store, row: dict[str, Any], snapshot: dict[str, Any]) -> str:
    """基于分享快照中的脱敏数据与提示词生成自动 README（不读取当前项目）。"""
    snap = snapshot if isinstance(snapshot, dict) else _loads(row.get("project_snapshot"), {})
    if not isinstance(snap, dict):
        snap = {}
    project_like = {
        "code": snap.get("code") or "",
        "data": snap.get("data") if isinstance(snap.get("data"), dict) else {},
        "settings": snap.get("settings") if isinstance(snap.get("settings"), dict) else {},
    }
    prompt_rows = _rows(
        store,
        "SELECT * FROM showcase_prompts WHERE showcase_id = ? ORDER BY position ASC, rowid ASC",
        (row["id"],),
    )
    prompts: list[dict[str, Any]] = []
    for r in prompt_rows:
        prompts.append(
            {
                "agent_key": r.get("agent_key"),
                "version": r.get("version") or 1,
                "tokens": r.get("tokens") or 0,
                "text": r.get("text") or "",
                "quality": _loads(r.get("quality"), {}),
            }
        )
    return generate_readme({**project_like, "prompts": prompts})


# ---------------------------------------------------------------------------
# 参数校验
# ---------------------------------------------------------------------------


def _parse_title(raw: Any, errs: list[dict[str, Any]], *, required: bool = False) -> str | None:
    if raw is None:
        if required:
            _field_error(errs, "title", "标题不能为空，长度需为 2–60 个字符")
        return None
    if not isinstance(raw, str):
        _field_error(errs, "title", "标题必须是字符串")
        return None
    title = raw.strip()
    if len(title) < TITLE_MIN or len(title) > TITLE_MAX:
        _field_error(errs, "title", f"标题长度需为 {TITLE_MIN}–{TITLE_MAX} 个字符")
        return None
    return title


def _parse_tagline(raw: Any, errs: list[dict[str, Any]]) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        _field_error(errs, "tagline", "简介必须是字符串")
        return None
    tagline = re.sub(r"\s+", " ", raw).strip()
    if len(tagline) > TAGLINE_MAX:
        _field_error(errs, "tagline", f"简介最多 {TAGLINE_MAX} 个字符")
        return None
    return tagline


def _parse_tags(raw: Any, errs: list[dict[str, Any]]) -> list[str] | None:
    if raw is None:
        return None
    if not isinstance(raw, list):
        _field_error(errs, "tags", "标签必须是字符串数组")
        return None
    clean: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            _field_error(errs, "tags", "标签必须是字符串数组")
            continue
        tag = item.strip().lstrip("#").strip()
        if not tag:
            continue
        if len(tag) > TAG_LEN_MAX:
            _field_error(errs, "tags", f"单个标签最多 {TAG_LEN_MAX} 个字符：{tag[:16]}")
            continue
        if tag in clean:
            continue
        clean.append(tag)
    if len(clean) > TAGS_MAX:
        _field_error(errs, "tags", f"标签最多 {TAGS_MAX} 个")
    if len([x for x in raw if isinstance(x, str) and x.strip()]) > TAGS_MAX and len(clean) <= TAGS_MAX:
        _field_error(errs, "tags", f"标签最多 {TAGS_MAX} 个")
    return clean


def _parse_readme(raw: Any, errs: list[dict[str, Any]]) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        _field_error(errs, "readme", "README 必须是字符串")
        return None
    if len(raw) > README_MAX:
        _field_error(errs, "readme", f"README 最多 {README_MAX} 个字符")
        return None
    return raw


def _parse_visibility(raw: Any, errs: list[dict[str, Any]], *, default: str | None) -> str | None:
    if raw is None:
        return default
    if raw not in VISIBILITIES:
        _field_error(errs, "visibility", "visibility 只能是 public 或 private")
        return None
    return str(raw)


def _parse_license(raw: Any, errs: list[dict[str, Any]], *, default: str) -> str:
    if raw is None:
        return default
    if not isinstance(raw, str):
        _field_error(errs, "license", "许可协议必须是字符串")
        return default
    value = raw.strip()
    if len(value) > LICENSE_MAX:
        _field_error(errs, "license", f"许可协议最多 {LICENSE_MAX} 个字符")
        return default
    return value or DEFAULT_LICENSE


def _parse_execution_ids(raw: Any, errs: list[dict[str, Any]]) -> list[str] | None:
    if raw is None:
        return None
    if not isinstance(raw, list):
        _field_error(errs, "artifact_execution_ids", "artifact_execution_ids 必须是执行记录 id 数组")
        return None
    ids: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            _field_error(errs, "artifact_execution_ids", "执行记录 id 必须是非空字符串")
            continue
        eid = item.strip()
        if eid not in ids:
            ids.append(eid)
    if len(ids) > ARTIFACTS_MAX:
        _field_error(errs, "artifact_execution_ids", f"成果总数最多 {ARTIFACTS_MAX} 个")
    return ids


def _load_executions(store, project_id: str, ids: list[str], errs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for eid in ids:
        ex = _row(store, "SELECT * FROM ai_executions WHERE id = ?", (eid,))
        if not ex:
            _field_error(errs, "artifact_execution_ids", f"执行记录不存在：{eid}")
            continue
        if ex.get("project_id") != project_id:
            _field_error(errs, "artifact_execution_ids", f"执行记录不属于当前项目：{eid}")
            continue
        if ex.get("status") != "done":
            _field_error(errs, "artifact_execution_ids", f"执行记录尚未完成：{eid}")
            continue
        rows.append(ex)
    return rows


def _execution_artifact_row(ex: dict[str, Any], *, now: str, title: str | None = None) -> dict[str, Any]:
    agent_key = _text(ex.get("agent_key"))
    agent_name = _text(ex.get("agent_name")) or _agent_name(agent_key)
    return {
        "id": new_id("art"),
        "kind": "execution",
        "title": (title or f"{agent_name or 'Agent'} 执行成果")[:ARTIFACT_TITLE_MAX],
        "agent_key": agent_key,
        "provider": _text(ex.get("provider")),
        "model": _text(ex.get("model")),
        "content": _text(ex.get("output")),
        "url": "",
        "filename": "",
        "mime": "",
        "size": 0,
        "asset_id": "",
        "execution_id": _text(ex.get("id")),
        "created_at": now,
    }


# ---------------------------------------------------------------------------
# 发布 / 更新 / 刷新 / 删除
# ---------------------------------------------------------------------------


def publish(store, uid: str, pid: str, body: dict[str, Any] | None) -> dict[str, Any]:
    """发布或更新项目分享（POST /api/projects/{pid}/publish）。

    写权限：项目 owner / editor / admin。``showcase.owner_id`` 始终取项目 owner。
    同一项目只保留一个分享（``showcases.project_id UNIQUE``）：重复 publish 为 upsert，
    刷新提示词快照与项目快照；未传字段保留旧值（创建时按默认值）。
    返回 ``{"showcase": Detail}``。
    """
    uid = str(uid or "")
    if not uid:
        raise _unauthenticated()
    if not isinstance(body, dict):
        body = {}
    project = _load_project(store, pid)
    role = _project_role(store, pid, uid)
    if role not in ("owner", "editor", "admin"):
        raise _forbidden("只有项目所有者、协作者或管理员可以发布分享")
    owner_id = _text(project.get("user_id")) or uid

    existing = _row(store, "SELECT * FROM showcases WHERE project_id = ?", (pid,))
    snapshot_old = _loads(existing.get("project_snapshot"), {}) if existing else {}
    if not isinstance(snapshot_old, dict):
        snapshot_old = {}

    errs: list[dict[str, Any]] = []

    # --- 基础字段 ---
    title_raw = body.get("title") if "title" in body else None
    title = _parse_title(title_raw, errs, required=False) if title_raw is not None else None
    if title is None and title_raw is None:
        safe_default, _ = _safe_project(project)
        default_name = _text(safe_default.get("name")) or _text(project.get("code")) or "未命名项目"
        default_name = re.sub(r"\s+", " ", default_name).strip()[:TITLE_MAX] or "未命名项目"
        if len(default_name) < TITLE_MIN:
            default_name = (_text(project.get("code")) or "未命名项目")[:TITLE_MAX]
        title = default_name
    if existing and title_raw is None:
        title = _text(existing.get("title")) or title or "未命名项目"

    tagline_raw = body.get("tagline") if "tagline" in body else body.get("summary") if "summary" in body else None
    tagline = _parse_tagline(tagline_raw, errs) if tagline_raw is not None else None
    if tagline is None and tagline_raw is None:
        if existing:
            tagline = _text(existing.get("tagline"))
        else:
            safe_default, _ = _safe_project(project)
            tagline = re.sub(r"\s+", " ", _text(safe_default.get("description"))).strip()[:TAGLINE_MAX]

    tags_raw_present = "tags" in body
    tags = _parse_tags(body.get("tags"), errs) if tags_raw_present else None
    if tags is None and not tags_raw_present:
        if existing:
            old_tags = _loads(existing.get("tags"), [])
            tags = [str(t) for t in old_tags if str(t).strip()] if isinstance(old_tags, list) else []
        else:
            tags = []

    visibility = _parse_visibility(
        body.get("visibility") if "visibility" in body else None,
        errs,
        default=_text(existing.get("visibility")) if existing else "public",
    ) or ("public" if not existing else _text(existing.get("visibility")) or "public")

    # --- README ---
    readme_present = "readme" in body or "readme_md" in body
    readme_raw = body.get("readme") if "readme" in body else body.get("readme_md")
    readme_supplied = _parse_readme(readme_raw, errs) if readme_present and readme_raw is not None else None
    if readme_present and readme_raw is not None:
        if readme_supplied is not None and readme_supplied.strip():
            readme = readme_supplied
            readme_auto = False
        else:
            readme = ""
            readme_auto = True
    elif existing:
        readme = _text(existing.get("readme"))
        readme_auto = bool(existing.get("readme_auto"))
        if readme_auto or not readme:
            readme_auto = True
    else:
        readme = ""
        readme_auto = True

    license_raw = body.get("license") if "license" in body else None
    old_license = _text(snapshot_old.get("license")) or DEFAULT_LICENSE
    license_value = _parse_license(license_raw, errs, default=old_license)

    # --- 提示词快照 ---
    prompts = _collect_prompts(store, pid)

    # --- 自动 README ---
    if readme_auto:
        try:
            readme = _auto_readme_from_project(store, project, prompts)
        except Exception:  # noqa: BLE001 - README 生成失败不应阻断发布
            readme = generate_readme({"code": project.get("code"), "data": {}, "prompts": prompts})
        if len(readme) > README_MAX:
            readme = readme[:README_MAX]

    # --- 执行成果校验 ---
    exec_ids = _parse_execution_ids(body.get("artifact_execution_ids"), errs) if "artifact_execution_ids" in body else None
    exec_rows: list[dict[str, Any]] = []
    if exec_ids is not None:
        exec_rows = _load_executions(store, pid, exec_ids, errs)

    _raise_validation(errs)

    # --- 快照 ---
    snapshot = _make_snapshot(store, project, prompts, license=license_value, readme_auto=readme_auto)
    source_id, source_title, source_author = _project_source_fields(store, project, existing)
    now = now_iso()

    # 创建/更新分享行
    if existing:
        showcase_id = existing["id"]
        published_at = existing.get("published_at")
        if visibility == "public" and not published_at:
            published_at = now
        cover_seed = _text(existing.get("cover_seed")) or _hash_seed(project.get("id") or pid)
        status = _text(existing.get("status")) or "published"
        created_at = existing.get("created_at") or now
    else:
        showcase_id = new_id("sc")
        published_at = now if visibility == "public" else None
        cover_seed = _hash_seed(project.get("id") or pid)
        status = "published"
        created_at = now

    with _tx(store) as conn:
        if existing:
            conn.execute(
                "UPDATE showcases SET title = ?, tagline = ?, tags = ?, visibility = ?, status = ?, "
                "readme = ?, readme_auto = ?, project_snapshot = ?, source_showcase_id = ?, "
                "source_showcase_title = ?, source_author_name = ?, updated_at = ?, published_at = ?, "
                "owner_id = ? WHERE id = ?",
                (
                    title,
                    tagline,
                    _dumps(tags),
                    visibility,
                    status,
                    readme,
                    1 if readme_auto else 0,
                    _dumps(snapshot),
                    source_id,
                    source_title,
                    source_author,
                    now,
                    published_at,
                    owner_id,
                    showcase_id,
                ),
            )
        else:
            conn.execute(
                "INSERT INTO showcases(id, project_id, owner_id, title, tagline, tags, visibility, status, "
                "readme, readme_auto, cover_seed, project_snapshot, source_showcase_id, source_showcase_title, "
                "source_author_name, prompt_count, artifact_count, created_at, updated_at, published_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?)",
                (
                    showcase_id,
                    pid,
                    owner_id,
                    title,
                    tagline,
                    _dumps(tags),
                    visibility,
                    status,
                    readme,
                    1 if readme_auto else 0,
                    cover_seed,
                    _dumps(snapshot),
                    source_id,
                    source_title,
                    source_author,
                    created_at,
                    now,
                    published_at,
                ),
            )
        # 提示词快照全量替换
        conn.execute("DELETE FROM showcase_prompts WHERE showcase_id = ?", (showcase_id,))
        for item in prompts:
            conn.execute(
                "INSERT INTO showcase_prompts(showcase_id, agent_key, position, agent_name, glyph, stage, "
                "stage_label, title, text, detail, tokens, version, quality, source, created_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    showcase_id,
                    item["agent_key"],
                    item["position"],
                    item["agent_name"],
                    item["glyph"],
                    item["stage"],
                    item["stage_label"],
                    item["title"],
                    item["text"],
                    item["detail"],
                    item["tokens"],
                    item["version"],
                    _dumps(item["quality"]),
                    _dumps(item["source"]),
                    item["created_at"],
                ),
            )
        # 执行成果：传入则替换旧 execution 产物（text/link/asset 保留）
        if exec_ids is not None:
            conn.execute(
                "DELETE FROM showcase_artifacts WHERE showcase_id = ? AND kind = 'execution'",
                (showcase_id,),
            )
            for ex in exec_rows:
                art = _execution_artifact_row(ex, now=now)
                conn.execute(
                    "INSERT INTO showcase_artifacts(id, showcase_id, kind, title, agent_key, provider, model, "
                    "content, url, filename, mime, size, asset_id, execution_id, created_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        art["id"],
                        showcase_id,
                        art["kind"],
                        art["title"],
                        art["agent_key"],
                        art["provider"],
                        art["model"],
                        art["content"],
                        art["url"],
                        art["filename"],
                        art["mime"],
                        art["size"],
                        art["asset_id"],
                        art["execution_id"],
                        art["created_at"],
                    ),
                )
        conn.execute(
            "UPDATE showcases SET prompt_count = ?, artifact_count = ?, updated_at = ? WHERE id = ?",
            (
                len(prompts),
                _count_artifacts_conn(conn, showcase_id),
                now,
                showcase_id,
            ),
        )

    row = _fetch_showcase(store, showcase_id)
    if not row:
        raise _not_found()
    return {"showcase": _detail(store, row, viewer=_viewer_for_uid(store, uid))}


def _count_artifacts_conn(conn, showcase_id: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS c FROM showcase_artifacts WHERE showcase_id = ?", (showcase_id,)
    ).fetchone()
    return int(row["c"]) if row else 0


def update_showcase(store, uid: str, sid: str, body: dict[str, Any] | None) -> dict[str, Any]:
    """编辑分享元信息（PATCH /api/community/showcases/{id}）；owner/admin。

    返回 ``{"showcase": Detail}``。status 不可由作者修改（由管理员 admin_set_status 控制）。
    """
    uid = str(uid or "")
    if not uid:
        raise _unauthenticated()
    if not isinstance(body, dict):
        body = {}
    row, _is_owner, _admin = _manage_row(store, sid, uid=uid)
    snapshot = _loads(row.get("project_snapshot"), {})
    if not isinstance(snapshot, dict):
        snapshot = {}
    errs: list[dict[str, Any]] = []

    title = row.get("title") or ""
    if "title" in body and body.get("title") is not None:
        parsed = _parse_title(body.get("title"), errs, required=True)
        if parsed is not None:
            title = parsed
    elif "title" in body and body.get("title") is None:
        _field_error(errs, "title", "标题不能为空，长度需为 2–60 个字符")

    tagline = _text(row.get("tagline"))
    tagline_present = "tagline" in body or "summary" in body
    if tagline_present:
        raw_tagline = body.get("tagline") if "tagline" in body else body.get("summary")
        parsed_tagline = _parse_tagline(raw_tagline if raw_tagline is not None else "", errs)
        if parsed_tagline is not None:
            tagline = parsed_tagline

    tags = _loads(row.get("tags"), [])
    tags = [str(t) for t in tags if str(t).strip()] if isinstance(tags, list) else []
    if "tags" in body:
        parsed_tags = _parse_tags(body.get("tags"), errs)
        if parsed_tags is not None:
            tags = parsed_tags

    visibility = row.get("visibility") or "private"
    if "visibility" in body and body.get("visibility") is not None:
        parsed_vis = _parse_visibility(body.get("visibility"), errs, default=None)
        if parsed_vis:
            visibility = parsed_vis

    readme = row.get("readme") or ""
    readme_auto = bool(row.get("readme_auto"))
    readme_present = "readme" in body or "readme_md" in body
    if readme_present and (body.get("readme") is not None or body.get("readme_md") is not None):
        raw_readme = body.get("readme") if "readme" in body else body.get("readme_md")
        parsed_readme = _parse_readme(raw_readme, errs)
        if parsed_readme is not None:
            if parsed_readme.strip():
                readme = parsed_readme
                readme_auto = False
            else:
                readme_auto = True
                try:
                    readme = _auto_readme_from_snapshot(store, row, snapshot)
                except Exception:  # noqa: BLE001
                    readme = ""
    license_value = _text(snapshot.get("license")) or DEFAULT_LICENSE
    if "license" in body and body.get("license") is not None:
        license_value = _parse_license(body.get("license"), errs, default=license_value)

    _raise_validation(errs)

    now = now_iso()
    published_at = row.get("published_at")
    if visibility == "public" and not published_at:
        published_at = now
    snapshot["license"] = license_value
    snapshot["readme_auto"] = 1 if readme_auto else 0

    with _tx(store) as conn:
        conn.execute(
            "UPDATE showcases SET title = ?, tagline = ?, tags = ?, visibility = ?, readme = ?, "
            "readme_auto = ?, project_snapshot = ?, updated_at = ?, published_at = ? WHERE id = ?",
            (
                title,
                tagline,
                _dumps(tags),
                visibility,
                readme,
                1 if readme_auto else 0,
                _dumps(snapshot),
                now,
                published_at,
                sid,
            ),
        )
    fresh = _fetch_showcase(store, sid)
    if not fresh:
        raise _not_found()
    return {"showcase": _detail(store, fresh, viewer=_viewer_for_uid(store, uid))}


def refresh_showcase(store, uid: str, sid: str) -> dict[str, Any]:
    """重新快照当前项目提示词与项目快照（POST .../refresh）；owner/admin。

    不覆盖标题、标签、简介、可见性与手工 README；``readme_auto`` 为真时重新生成 README。
    返回 ``{"showcase": Detail}``。
    """
    uid = str(uid or "")
    if not uid:
        raise _unauthenticated()
    row, _is_owner, _admin = _manage_row(store, sid, uid=uid)
    project = _load_project(store, row.get("project_id") or "")
    prompts = _collect_prompts(store, project["id"])
    snapshot_old = _loads(row.get("project_snapshot"), {})
    if not isinstance(snapshot_old, dict):
        snapshot_old = {}
    license_value = _text(snapshot_old.get("license")) or DEFAULT_LICENSE
    readme_auto = bool(row.get("readme_auto"))
    readme = row.get("readme") or ""
    if readme_auto or not readme:
        readme_auto = True
        try:
            readme = _auto_readme_from_project(store, project, prompts)
        except Exception:  # noqa: BLE001
            readme = generate_readme({"code": project.get("code"), "data": {}, "prompts": prompts})
        if len(readme) > README_MAX:
            readme = readme[:README_MAX]
    snapshot = _make_snapshot(store, project, prompts, license=license_value, readme_auto=readme_auto)
    source_id, source_title, source_author = _project_source_fields(store, project, row)
    now = now_iso()
    published_at = row.get("published_at")
    if row.get("visibility") == "public" and not published_at:
        published_at = now

    with _tx(store) as conn:
        conn.execute(
            "UPDATE showcases SET readme = ?, readme_auto = ?, project_snapshot = ?, "
            "source_showcase_id = ?, source_showcase_title = ?, source_author_name = ?, "
            "updated_at = ?, published_at = ? WHERE id = ?",
            (
                readme,
                1 if readme_auto else 0,
                _dumps(snapshot),
                source_id,
                source_title,
                source_author,
                now,
                published_at,
                sid,
            ),
        )
        conn.execute("DELETE FROM showcase_prompts WHERE showcase_id = ?", (sid,))
        for item in prompts:
            conn.execute(
                "INSERT INTO showcase_prompts(showcase_id, agent_key, position, agent_name, glyph, stage, "
                "stage_label, title, text, detail, tokens, version, quality, source, created_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    sid,
                    item["agent_key"],
                    item["position"],
                    item["agent_name"],
                    item["glyph"],
                    item["stage"],
                    item["stage_label"],
                    item["title"],
                    item["text"],
                    item["detail"],
                    item["tokens"],
                    item["version"],
                    _dumps(item["quality"]),
                    _dumps(item["source"]),
                    item["created_at"],
                ),
            )
        conn.execute(
            "UPDATE showcases SET prompt_count = ?, artifact_count = ?, updated_at = ? WHERE id = ?",
            (len(prompts), _count_artifacts_conn(conn, sid), now, sid),
        )

    fresh = _fetch_showcase(store, sid)
    if not fresh:
        raise _not_found()
    return {"showcase": _detail(store, fresh, viewer=_viewer_for_uid(store, uid))}


def _assets_root() -> Path:
    return (Path(secure.DATA_DIR) / _ASSET_DIR_NAME).resolve()


def _safe_unlink_asset(storage_path: str) -> None:
    """按 storage_path 安全删除附件文件；绝不越出附件目录。"""
    if not storage_path:
        return
    try:
        root = _assets_root()
        rel = Path(str(storage_path).replace("\\", "/"))
        name = rel.name
        if not name or name in (".", ".."):
            return
        target = (root / name).resolve()
        if target.parent != root:
            return
        if target.is_file():
            target.unlink()
    except OSError:
        pass


def delete_showcase(store, uid: str, sid: str) -> dict[str, Any]:
    """作者/管理员删除分享（硬删分享 + 关联 + 附件文件；不影响项目）。

    释放 ``project_id`` 唯一约束（可再次 publish）；其他用户的 Fork 项目保留，
    仅移除 ``showcase_forks`` 记录。返回 ``{"ok": True}``。
    """
    uid = str(uid or "")
    if not uid:
        raise _unauthenticated()
    row, _is_owner, _admin = _manage_row(store, sid, uid=uid)
    assets = _rows(store, "SELECT storage_path FROM showcase_assets WHERE showcase_id = ?", (sid,))
    with _tx(store) as conn:
        conn.execute("DELETE FROM showcase_prompts WHERE showcase_id = ?", (sid,))
        conn.execute("DELETE FROM showcase_artifacts WHERE showcase_id = ?", (sid,))
        conn.execute("DELETE FROM showcase_assets WHERE showcase_id = ?", (sid,))
        conn.execute("DELETE FROM showcase_stars WHERE showcase_id = ?", (sid,))
        conn.execute("DELETE FROM showcase_forks WHERE showcase_id = ?", (sid,))
        conn.execute("DELETE FROM showcases WHERE id = ?", (sid,))
    for asset in assets:
        _safe_unlink_asset(asset.get("storage_path") or "")
    return {"ok": True}


# ---------------------------------------------------------------------------
# 列表 / 详情
# ---------------------------------------------------------------------------


def _int_param(value: Any, default: int, *, name: str) -> int:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise _validation(f"参数 {name} 必须是整数", [{"field": name, "message": "必须是整数"}])
    try:
        return int(value)
    except (TypeError, ValueError):
        raise _validation(f"参数 {name} 必须是整数", [{"field": name, "message": "必须是整数"}])


def list_showcases(
    store,
    viewer: dict[str, Any] | None = None,
    q: str = "",
    tag: str = "",
    sort: str = "stars",
    page: int = 1,
    limit: int = 12,
    mine: bool = False,
    visibility: str | None = None,
) -> dict[str, Any]:
    """分享列表（GET /api/community/showcases）。

    * 默认只返回 ``visibility='public' AND status='published'``；
    * ``mine=True`` 需登录，返回自己的全部（含 private / hidden / draft），可按 visibility 过滤；
    * 管理员非 mine 时可查看全部（可按 visibility 过滤；状态筛选走 admin_list_showcases）；
    * 搜索 q 覆盖标题、简介、标签、README、作者名、项目编号（大小写不敏感）；
    * 返回 ``{items, total, page, limit, pages, tags, mine}``；空结果 pages=0。
    """
    vid = _viewer_id(viewer)
    admin = _is_admin(viewer)
    mine_flag = bool(mine)
    if mine_flag and not vid:
        raise _unauthenticated("查看「我的分享」需要登录")
    if sort is None or sort == "":
        sort = "stars"
    sort_key = SORT_ALIASES.get(str(sort).strip().lower())
    if not sort_key:
        raise _validation(
            "sort 仅支持 stars / recent / forks",
            [{"field": "sort", "message": "sort 仅支持 stars / recent / forks"}],
        )
    if visibility is not None and visibility != "":
        if visibility not in VISIBILITIES:
            raise _validation(
                "visibility 只能是 public 或 private",
                [{"field": "visibility", "message": "visibility 只能是 public 或 private"}],
            )
    else:
        visibility = None
    page_num = _int_param(page, 1, name="page")
    if page_num < 1:
        page_num = 1
    limit_num = _int_param(limit, 12, name="limit")
    limit_num = max(1, min(24, limit_num))
    q_text = _text(q)[:QUERY_MAX]
    tag_text = _text(tag).lstrip("#").strip()[:TAG_LEN_MAX]

    where: list[str] = []
    params: list[Any] = []
    if mine_flag:
        where.append("s.owner_id = ?")
        params.append(vid)
    elif not admin:
        where.append("s.visibility = 'public' AND s.status = 'published'")
    if visibility:
        where.append("s.visibility = ?")
        params.append(visibility)
    if q_text:
        pattern = _like_pattern(q_text)
        where.append(
            "("
            "LOWER(COALESCE(s.title, '')) LIKE LOWER(?) ESCAPE '\\' OR "
            "LOWER(COALESCE(s.tagline, '')) LIKE LOWER(?) ESCAPE '\\' OR "
            "LOWER(COALESCE(s.tags, '')) LIKE LOWER(?) ESCAPE '\\' OR "
            "LOWER(COALESCE(s.readme, '')) LIKE LOWER(?) ESCAPE '\\' OR "
            "LOWER(COALESCE(u.name, '')) LIKE LOWER(?) ESCAPE '\\' OR "
            "LOWER(COALESCE(p.code, '')) LIKE LOWER(?) ESCAPE '\\'"
            ")"
        )
        params.extend([pattern] * 6)
    sql = (
        "SELECT s.*, p.code AS project_code, u.name AS owner_name "
        "FROM showcases s "
        "LEFT JOIN projects p ON p.id = s.project_id "
        "LEFT JOIN users u ON u.id = s.owner_id "
    )
    if where:
        sql += "WHERE " + " AND ".join(where) + " "
    sql += "ORDER BY s.updated_at DESC, s.created_at DESC, s.id ASC"
    rows = _rows(store, sql, tuple(params))

    # 标签精确筛选（避免 LIKE 子串误命中）
    if tag_text:
        filtered: list[dict[str, Any]] = []
        for row in rows:
            row_tags = _loads(row.get("tags"), [])
            if isinstance(row_tags, list) and tag_text in [str(t) for t in row_tags]:
                filtered.append(row)
        rows = filtered
    else:
        # 标签面板按当前范围（q + mine/visibility）聚合，不受 tag 过滤影响
        pass

    # 排序：一次稳定排序，同分时最新发布/创建在前，id 作为最终稳定键
    if sort_key == "stars":
        rows.sort(
            key=lambda r: (
                _stars_count(store, r["id"]),
                str(r.get("published_at") or ""),
                str(r.get("created_at") or ""),
                str(r.get("id") or ""),
            ),
            reverse=True,
        )
    elif sort_key == "forks":
        rows.sort(
            key=lambda r: (
                _forks_count(store, r["id"]),
                str(r.get("created_at") or ""),
                str(r.get("id") or ""),
            ),
            reverse=True,
        )
    else:  # recent：created_at 降序
        rows.sort(
            key=lambda r: (
                str(r.get("created_at") or ""),
                str(r.get("id") or ""),
            ),
            reverse=True,
        )

    # 标签面板（不受 tag 过滤影响；q 生效）
    facet_rows = rows
    if tag_text:
        # 重新按未过滤 tag 的范围聚合
        facet_sql = sql.replace("ORDER BY s.updated_at DESC, s.created_at DESC, s.id ASC", "")
        facet_rows = _rows(store, facet_sql, tuple(params))
    tag_counts: dict[str, int] = {}
    for row in facet_rows:
        row_tags = _loads(row.get("tags"), [])
        if not isinstance(row_tags, list):
            continue
        for t in row_tags:
            key = str(t).strip()
            if not key:
                continue
            tag_counts[key] = tag_counts.get(key, 0) + 1
    tags_facet = [
        {"tag": t, "count": c}
        for t, c in sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    total = len(rows)
    pages = (total + limit_num - 1) // limit_num if total else 0
    start = (page_num - 1) * limit_num
    page_rows = rows[start : start + limit_num] if start < total else []
    items = [
        _card(
            store,
            row,
            viewer=viewer,
            admin=admin,
            project_code=_text(row.get("project_code")),
        )
        for row in page_rows
    ]
    return {
        "items": items,
        "total": total,
        "page": page_num,
        "limit": limit_num,
        "pages": pages,
        "tags": tags_facet,
        "mine": mine_flag,
    }


def get_showcase(store, sid: str, viewer: dict[str, Any] | None = None) -> dict[str, Any]:
    """分享详情（GET /api/community/showcases/{id}）。返回 Detail 裸对象。"""
    row = _visible_row(store, sid, viewer=viewer)
    return _detail(store, row, viewer)


# ---------------------------------------------------------------------------
# Star / Fork
# ---------------------------------------------------------------------------


def star(store, uid: str, sid: str) -> dict[str, Any]:
    """Star 分享（POST .../star）；仅 public+published 可 Star；幂等。"""
    uid = str(uid or "")
    if not uid:
        raise _unauthenticated()
    viewer = _viewer_for_uid(store, uid)
    row = _visible_row(store, sid, viewer=viewer)
    if not _is_public_published(row):
        raise errors.ApiError("SHOWCASE_NOT_STARABLE", "仅已公开发布的分享可以 Star", 409)
    with _tx(store) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO showcase_stars(showcase_id, user_id, created_at) VALUES(?, ?, ?)",
            (sid, uid, now_iso()),
        )
    return {"starred": True, "stars": _stars_count(store, sid)}


def unstar(store, uid: str, sid: str) -> dict[str, Any]:
    """取消 Star（DELETE .../star）；幂等（未 Star 不报错）。"""
    uid = str(uid or "")
    if not uid:
        raise _unauthenticated()
    viewer = _viewer_for_uid(store, uid)
    row = _visible_row(store, sid, viewer=viewer)
    if not _is_public_published(row):
        raise errors.ApiError("SHOWCASE_NOT_STARABLE", "仅已公开发布的分享可以取消 Star", 409)
    with _tx(store) as conn:
        conn.execute("DELETE FROM showcase_stars WHERE showcase_id = ? AND user_id = ?", (sid, uid))
    return {"starred": False, "stars": _stars_count(store, sid)}


def _fork_project_view(
    store,
    project: dict[str, Any],
    row: dict[str, Any],
    *,
    prompt_count: int,
    source: dict[str, Any] | None,
) -> dict[str, Any]:
    data = project.get("data") if isinstance(project.get("data"), dict) else {}
    return {
        "id": project.get("id"),
        "code": project.get("code"),
        "name": _text(data.get("name")) or _text(project.get("code")) or "未命名项目",
        "data": data,
        "settings": project.get("settings") if isinstance(project.get("settings"), dict) else {},
        "role": "owner",
        "metadata_version": project.get("metadata_version", 1),
        "prompt_count": prompt_count,
        "forked_from": source,
        "source_showcase": source,
        "source_showcase_id": _text(project.get("source_showcase_id")) or row["id"],
        "source_showcase_title": _text(project.get("source_showcase_title")) or row.get("title") or "",
        "source_author_name": _text(project.get("source_author_name")),
        "created_at": project.get("created_at"),
        "updated_at": project.get("updated_at"),
    }


def _fork_of(row: dict[str, Any], author_name: str) -> dict[str, Any]:
    return {
        "showcase_id": row["id"],
        "title": row.get("title") or "",
        "author_name": author_name or DEFAULT_AUTHOR_NAME,
    }


def _fork_source_payload(store, row: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """fork 所需的数据源：优先 project_snapshot；旧数据缺失时回退当前项目脱敏快照。"""
    snapshot = _loads(row.get("project_snapshot"), {})
    if not isinstance(snapshot, dict):
        snapshot = {}
    data = snapshot.get("data") if isinstance(snapshot.get("data"), dict) else {}
    settings = snapshot.get("settings") if isinstance(snapshot.get("settings"), dict) else {}
    if not data:
        # 兼容旧分享/异常数据：从当前项目重新构建脱敏快照
        project = None
        try:
            project = store.get_project(row.get("project_id") or "")
        except Exception:  # noqa: BLE001
            project = None
        if project:
            snapshot = _make_snapshot(
                store,
                project,
                _collect_prompts(store, project["id"]),
                license=_text(snapshot.get("license")) or DEFAULT_LICENSE,
                readme_auto=bool(snapshot.get("readme_auto", 1)),
            )
            data = snapshot.get("data") if isinstance(snapshot.get("data"), dict) else {}
            settings = snapshot.get("settings") if isinstance(snapshot.get("settings"), dict) else {}
    return data, settings


def _copy_prompts_to_fork(store, fork_pid: str, sid: str, row: dict[str, Any], data: dict[str, Any], settings: dict[str, Any]) -> int:
    """把分享快照中的提示词复制到新项目：version=1、source='fork'、保留 text/meta/quality。"""
    snapshot_prompts = _rows(
        store,
        "SELECT * FROM showcase_prompts WHERE showcase_id = ? ORDER BY position ASC, rowid ASC",
        (sid,),
    )
    if not snapshot_prompts:
        return 0
    detail_key = _text(settings.get("detail_level")) or "standard"
    detail_label = _detail_label(detail_key)
    budget = _int_or_none(settings.get("token_budget")) or 0
    now = now_iso()
    author_name = _author_public(store, row.get("owner_id") or "")["name"]

    # 尽量让 fork 出来的提示词处于 fresh 状态：用当前 fork 项目重算 context_hash。
    try:
        from . import compiler as compiler_module  # 延迟导入，避免无关场景的启动开销

        raw_fork = store.get_project(fork_pid)
        comp = compiler_module.Compiler(store)
        prepared = compiler_module.prepare(store, raw_fork)
        has_compiler = True
    except Exception:  # noqa: BLE001
        compiler_module = None  # type: ignore[assignment]
        raw_fork = None
        comp = None
        prepared = None
        has_compiler = False

    copied = 0
    for src in snapshot_prompts:
        agent_key = _text(src.get("agent_key"))
        if not agent_key or agent_key not in registry.AGENTS:
            continue
        text = str(src.get("text") or "")
        stage_brief = _stage_brief((registry.AGENTS.get(agent_key) or {}).get("stage"))
        try:
            src_detail = src.get("detail") or ""
            src_detail_key = detail_key if src_detail == detail_label else detail_key
        except Exception:  # noqa: BLE001
            src_detail_key = detail_key
        quality = _loads(src.get("quality"), {})
        if not isinstance(quality, dict):
            quality = {}
        original_source = _loads(src.get("source"), {})
        if not isinstance(original_source, dict):
            original_source = {}
        source = {
            "source": "fork",
            "forked_from": sid,
            "forked_from_title": row.get("title") or "",
            "forked_from_author": author_name,
            "original": original_source,
        }
        context_hash = ""
        upstream_versions: dict[str, int | None] = {}
        if has_compiler and comp is not None and raw_fork is not None and prepared is not None:
            try:
                upstream_versions = comp.upstream_versions(fork_pid, agent_key)
                context_hash = comp.context_hash(
                    raw_fork,
                    agent_key,
                    prepared=prepared,
                    upstream_versions=upstream_versions,
                )
            except Exception:  # noqa: BLE001
                context_hash = ""
        fingerprint = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        generation_meta = {
            "source": "fork",
            "forked_from": sid,
            "forked_from_title": row.get("title") or "",
            "forked_at": now,
            "settings": dict(settings),
            "upstream_versions": upstream_versions,
            "stage": stage_brief["key"],
        }
        version_in_snapshot = _int_or_none(src.get("version")) or 1
        store.save_prompt(
            fork_pid,
            agent_key,
            text=text,
            detail=detail_key,
            detail_label=detail_label,
            tokens=_int_or_none(src.get("tokens")) or max(1, len(text) // 2),
            budget=budget,
            context_hash=context_hash,
            fingerprint=fingerprint,
            metadata_version=1,
            quality=quality,
            source={
                **source,
                "snapshot_version": version_in_snapshot,
                "original": {k: v for k, v in original_source.items() if k in ("provider", "model", "source")},
            },
            generation_meta=generation_meta,
            created_at=now,
        )
        copied += 1
    return copied


def fork(store, uid: str, sid: str) -> dict[str, Any]:
    """Fork 公开分享（POST .../fork；登录）。返回 ``{project, showcase_id, already, fork_of, prompt_count}``。

    * 同一用户首次 fork：创建新项目（新 ``p_...`` id、``ZC-YYNN`` code、owner=uid），
      复制脱敏数据/设置与提示词快照（version=1、generation_meta.source='fork'），
      不复制变更历史、反馈、运行记录；写 ``showcase_forks``；``already=False``（server 回 201）。
    * 再次 fork：不重复创建，返回已有项目；``already=True``（server 回 200）。
    * 不能 fork 私有 / 下架 / 自己的分享（自己的公开分享也不允许）-> 422 ``CANNOT_FORK``。
    """
    uid = str(uid or "")
    if not uid:
        raise _unauthenticated()
    viewer = _viewer_for_uid(store, uid)
    row = _visible_row(store, sid, viewer=viewer)
    author_name = _author_public(store, row.get("owner_id") or "")["name"]
    fork_of = _fork_of(row, author_name)
    if not _is_public_published(row):
        raise _cannot_fork("不能 Fork 私有或已下架的分享")
    if uid == row.get("owner_id"):
        raise _cannot_fork("不能 Fork 自己的分享")

    # 已 fork：返回现有项目
    existing_fork = _fork_row(store, sid, uid)
    if existing_fork:
        existing_pid = _text(existing_fork.get("project_id"))
        existing_project = None
        if existing_pid:
            try:
                existing_project = store.get_project(existing_pid)
            except Exception:  # noqa: BLE001
                existing_project = None
        if existing_project:
            try:
                current_count = len(store.list_current_prompts(existing_pid))
            except Exception:  # noqa: BLE001
                current_count = 0
            return {
                "project": _fork_project_view(
                    store,
                    existing_project,
                    row,
                    prompt_count=current_count,
                    source=fork_of,
                ),
                "showcase_id": sid,
                "already": True,
                "fork_of": fork_of,
                "prompt_count": current_count,
            }
        # 记录还在但项目已删：清理旧记录，按首次 fork 重建
        with _tx(store) as conn:
            conn.execute("DELETE FROM showcase_forks WHERE id = ?", (existing_fork["id"],))

    data, settings_raw = _fork_source_payload(store, row)
    # 只保留白名单字段；再次脱敏兜底（快照本应已脱敏）
    safe_data, _report = _safe_project({"data": data})
    try:
        settings = services.normalize_settings(None, settings_raw)
    except Exception:  # noqa: BLE001
        settings = dict(settings_raw) if isinstance(settings_raw, dict) else {}

    pid = new_id("p")
    code = store.next_project_code()
    now = now_iso()
    store.create_project(
        pid,
        code,
        safe_data,
        settings,
        now,
        user_id=uid,
        source_showcase_id=sid,
        source_showcase_title=row.get("title") or "",
        source_author_name=author_name,
    )
    copied = _copy_prompts_to_fork(store, pid, sid, row, safe_data, settings)
    try:
        with _tx(store) as conn:
            conn.execute(
                "INSERT INTO showcase_forks(id, showcase_id, user_id, project_id, created_at) VALUES(?, ?, ?, ?, ?)",
                (new_id("fk"), sid, uid, pid, now),
            )
    except sqlite3.IntegrityError:
        # 并发重复 fork：回退到已有记录（项目保留，不重复计数）
        existing_fork = _fork_row(store, sid, uid)
        existing_pid = _text(existing_fork.get("project_id")) if existing_fork else pid
        project = store.get_project(existing_pid) or store.get_project(pid) or {}
        if existing_pid == pid:
            fallback_count = copied
        else:
            try:
                fallback_count = len(store.list_current_prompts(existing_pid))
            except Exception:  # noqa: BLE001
                fallback_count = 0
        return {
            "project": _fork_project_view(store, project, row, prompt_count=fallback_count, source=fork_of),
            "showcase_id": sid,
            "already": True,
            "fork_of": fork_of,
            "prompt_count": fallback_count,
        }

    project = store.get_project(pid) or {
        "id": pid,
        "code": code,
        "data": safe_data,
        "settings": settings,
        "metadata_version": 1,
        "user_id": uid,
        "source_showcase_id": sid,
        "source_showcase_title": row.get("title") or "",
        "source_author_name": author_name,
        "created_at": now,
        "updated_at": now,
    }
    return {
        "project": _fork_project_view(store, project, row, prompt_count=copied, source=fork_of),
        "showcase_id": sid,
        "already": False,
        "fork_of": fork_of,
        "prompt_count": copied,
    }


# ---------------------------------------------------------------------------
# 成果管理
# ---------------------------------------------------------------------------


def _artifact_title_default(kind: str, *, agent_name: str = "", asset: dict[str, Any] | None = None, url: str = "") -> str:
    if kind == "execution":
        return f"{agent_name or 'Agent'} 执行成果"[:ARTIFACT_TITLE_MAX]
    if kind == "text":
        return "文字成果"
    if kind == "link":
        try:
            from urllib.parse import urlparse

            host = urlparse(url).netloc
        except Exception:  # noqa: BLE001
            host = ""
        return (f"{host} 链接" if host else "链接成果")[:ARTIFACT_TITLE_MAX]
    if kind == "asset":
        return _text((asset or {}).get("filename"))[:ARTIFACT_TITLE_MAX] or "附件"
    return "成果"


def add_artifact(store, uid: str, sid: str, body: dict[str, Any] | None) -> dict[str, Any]:
    """给分享添加成果（POST .../artifacts；owner/admin）。返回 ``{"artifact": {...}}``。

    支持 kind: execution / text / link / asset；总数 ≤12；text content ≤20000；
    execution 必须属于该项目且已完成（done）；link 仅 http(s)；asset 必须已上传到本分享。
    """
    uid = str(uid or "")
    if not uid:
        raise _unauthenticated()
    if not isinstance(body, dict):
        body = {}
    row, _is_owner, _admin = _manage_row(store, sid, uid=uid)
    errs: list[dict[str, Any]] = []
    kind = _text(body.get("kind"))
    if kind not in ARTIFACT_KINDS:
        _field_error(errs, "kind", "kind 只能是 execution / text / link / asset")
    existing_count = _row(
        store, "SELECT COUNT(*) AS c FROM showcase_artifacts WHERE showcase_id = ?", (sid,)
    )
    if int(existing_count["c"] if existing_count else 0) >= ARTIFACTS_MAX:
        _field_error(errs, "kind", f"成果总数最多 {ARTIFACTS_MAX} 个")
    title_raw = body.get("title")
    title = ""
    if title_raw is not None and not isinstance(title_raw, str):
        _field_error(errs, "title", "成果标题必须是字符串")
    elif isinstance(title_raw, str):
        title = re.sub(r"\s+", " ", title_raw).strip()
        if len(title) > ARTIFACT_TITLE_MAX:
            _field_error(errs, "title", f"成果标题最多 {ARTIFACT_TITLE_MAX} 个字符")
            title = title[:ARTIFACT_TITLE_MAX]

    now = now_iso()
    new_row: dict[str, Any] | None = None
    if kind == "execution":
        execution_id = _text(body.get("execution_id"))
        if not execution_id:
            _field_error(errs, "execution_id", "execution 成果必须提供 execution_id")
        else:
            ex = _row(store, "SELECT * FROM ai_executions WHERE id = ?", (execution_id,))
            if not ex:
                _field_error(errs, "execution_id", "执行记录不存在")
            elif ex.get("project_id") != row.get("project_id"):
                _field_error(errs, "execution_id", "执行记录不属于该分享对应的项目")
            elif ex.get("status") != "done":
                _field_error(errs, "execution_id", "执行记录尚未完成，不能固化为成果")
            else:
                dup = _row(
                    store,
                    "SELECT 1 AS x FROM showcase_artifacts WHERE showcase_id = ? AND kind = 'execution' AND execution_id = ?",
                    (sid, execution_id),
                )
                if dup:
                    raise errors.ApiError("ARTIFACT_DUPLICATE", "该执行记录已固化为成果", 409)
                agent_name = _text(ex.get("agent_name")) or _agent_name(_text(ex.get("agent_key")))
                if not title:
                    title = _artifact_title_default("execution", agent_name=agent_name)
                new_row = {
                    "id": new_id("art"),
                    "showcase_id": sid,
                    "kind": "execution",
                    "title": title,
                    "agent_key": _text(ex.get("agent_key")),
                    "provider": _text(ex.get("provider")),
                    "model": _text(ex.get("model")),
                    "content": str(ex.get("output") or ""),
                    "url": "",
                    "filename": "",
                    "mime": "",
                    "size": 0,
                    "asset_id": "",
                    "execution_id": execution_id,
                    "created_at": now,
                }
    elif kind == "text":
        content_raw = body.get("content")
        if not isinstance(content_raw, str) or not content_raw.strip():
            _field_error(errs, "content", "text 成果必须提供非空 content")
        elif len(content_raw) > ARTIFACT_TEXT_MAX:
            _field_error(errs, "content", f"文字成果最多 {ARTIFACT_TEXT_MAX} 个字符")
        else:
            if not title:
                title = _artifact_title_default("text")
            new_row = {
                "id": new_id("art"),
                "showcase_id": sid,
                "kind": "text",
                "title": title,
                "agent_key": _text(body.get("agent_key")),
                "provider": "",
                "model": "",
                "content": content_raw,
                "url": "",
                "filename": "",
                "mime": "",
                "size": 0,
                "asset_id": "",
                "execution_id": "",
                "created_at": now,
            }
    elif kind == "link":
        url_raw = body.get("url")
        url = _text(url_raw)
        if not url:
            _field_error(errs, "url", "link 成果必须提供 http(s) 链接")
        elif not re.match(r"^https?://[^\s/$.?#].[^\s]*$", url, flags=re.I) or len(url) > 2000:
            _field_error(errs, "url", "链接必须以 http:// 或 https:// 开头，且不超过 2000 个字符")
        else:
            if not title:
                title = _artifact_title_default("link", url=url)
            new_row = {
                "id": new_id("art"),
                "showcase_id": sid,
                "kind": "link",
                "title": title,
                "agent_key": _text(body.get("agent_key")),
                "provider": "",
                "model": "",
                "content": "",
                "url": url,
                "filename": "",
                "mime": "",
                "size": 0,
                "asset_id": "",
                "execution_id": "",
                "created_at": now,
            }
    elif kind == "asset":
        asset_id = _text(body.get("asset_id"))
        asset = None
        if not asset_id:
            _field_error(errs, "asset_id", "asset 成果必须提供 asset_id（请先上传附件）")
        else:
            asset = _row(store, "SELECT * FROM showcase_assets WHERE id = ?", (asset_id,))
            if not asset:
                _field_error(errs, "asset_id", "附件不存在，请先上传")
            elif asset.get("showcase_id") != sid:
                _field_error(errs, "asset_id", "附件不属于当前分享")
            else:
                dup = _row(
                    store,
                    "SELECT 1 AS x FROM showcase_artifacts WHERE showcase_id = ? AND kind = 'asset' AND asset_id = ?",
                    (sid, asset_id),
                )
                if dup:
                    raise errors.ApiError("ARTIFACT_DUPLICATE", "该附件已作为成果展示", 409)
                if not title:
                    title = _artifact_title_default("asset", asset=asset)
                new_row = {
                    "id": new_id("art"),
                    "showcase_id": sid,
                    "kind": "asset",
                    "title": title,
                    "agent_key": _text(body.get("agent_key")),
                    "provider": "",
                    "model": "",
                    "content": "",
                    "url": f"/api/community/assets/{asset_id}",
                    "filename": _text(asset.get("filename")),
                    "mime": _text(asset.get("mime")),
                    "size": int(asset.get("size") or 0),
                    "asset_id": asset_id,
                    "execution_id": "",
                    "created_at": now,
                }

    _raise_validation(errs)
    if new_row is None:
        raise _validation("成果参数不完整")

    with _tx(store) as conn:
        conn.execute(
            "INSERT INTO showcase_artifacts(id, showcase_id, kind, title, agent_key, provider, model, "
            "content, url, filename, mime, size, asset_id, execution_id, created_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                new_row["id"],
                sid,
                new_row["kind"],
                new_row["title"],
                new_row["agent_key"],
                new_row["provider"],
                new_row["model"],
                new_row["content"],
                new_row["url"],
                new_row["filename"],
                new_row["mime"],
                new_row["size"],
                new_row["asset_id"],
                new_row["execution_id"],
                new_row["created_at"],
            ),
        )
        conn.execute(
            "UPDATE showcases SET artifact_count = ?, updated_at = ? WHERE id = ?",
            (_count_artifacts_conn(conn, sid), now, sid),
        )
    stored = _row(store, "SELECT * FROM showcase_artifacts WHERE id = ?", (new_row["id"],))
    artifact = _artifact_public(store, stored or new_row, can_delete=True)
    return {"artifact": artifact}


def delete_artifact(store, uid: str, aid: str) -> dict[str, Any]:
    """删除分享成果（DELETE /api/community/artifacts/{id} 或嵌套路由）；owner/admin。

    仅删除成果记录，不删除附件文件与执行记录；返回 ``{"ok": True}``。
    """
    uid = str(uid or "")
    if not uid:
        raise _unauthenticated()
    ar = _row(store, "SELECT * FROM showcase_artifacts WHERE id = ?", (aid,))
    if not ar:
        raise _artifact_not_found()
    sid = ar.get("showcase_id") or ""
    row = _fetch_showcase(store, sid)
    if not row:
        raise _artifact_not_found()
    _manage_row(store, sid, uid=uid)
    now = now_iso()
    with _tx(store) as conn:
        conn.execute("DELETE FROM showcase_artifacts WHERE id = ?", (aid,))
        conn.execute(
            "UPDATE showcases SET artifact_count = ?, updated_at = ? WHERE id = ?",
            (_count_artifacts_conn(conn, sid), now, sid),
        )
    return {"ok": True}


# ---------------------------------------------------------------------------
# 附件
# ---------------------------------------------------------------------------


def _normalize_mime(raw: Any) -> str:
    s = _text(raw).lower()
    if ";" in s:
        s = s.split(";", 1)[0].strip()
    return s


def _decode_asset_bytes(raw: Any, errs: list[dict[str, Any]]) -> bytes | None:
    if not isinstance(raw, str) or not raw.strip():
        _field_error(errs, "data_b64", "缺少文件内容（data_b64）")
        return None
    s = raw.strip()
    if s.startswith("data:"):
        comma = s.find(",")
        if comma < 0:
            _field_error(errs, "data_b64", "data_b64 格式不正确")
            return None
        s = s[comma + 1 :]
    s = re.sub(r"\s+", "", s)
    if not s:
        _field_error(errs, "data_b64", "缺少文件内容（data_b64）")
        return None
    # 粗略体积预检：base64 膨胀约 4/3，避免先解码超大内容
    if len(s) > int(ASSET_MAX_BYTES * 4 / 3) + 1024 * 1024:
        _field_error(errs, "data_b64", "附件不能超过 6MB")
        return None
    if not re.fullmatch(r"[A-Za-z0-9+/=_-]+", s):
        _field_error(errs, "data_b64", "data_b64 不是合法的 Base64 内容")
        return None
    s = s.replace("-", "+").replace("_", "/")
    pad = (-len(s)) % 4
    if pad:
        s += "=" * pad
    try:
        data = base64.b64decode(s, validate=True)
    except (binascii.Error, ValueError):
        _field_error(errs, "data_b64", "data_b64 不是合法的 Base64 内容")
        return None
    if not data:
        _field_error(errs, "data_b64", "文件内容为空")
        return None
    if len(data) > ASSET_MAX_BYTES:
        _field_error(errs, "data_b64", "附件不能超过 6MB")
        return None
    return data


def upload_asset(store, uid: str, sid: str, body: dict[str, Any] | None) -> dict[str, Any]:
    """上传分享附件（POST .../assets；owner/admin）。

    body: ``{filename, mime, data_b64}``（兼容 ``content_base64``）。文件解码后 ≤6MB；
    仅允许 png/jpg/jpeg/webp/gif/pdf/zip/md/txt/mmd/drawio；每个分享 ≤8 个；
    落盘到 ``<secure.DATA_DIR>/community_assets/<uuid>.<ext>``。返回 ``{"asset": {...}}``。
    """
    uid = str(uid or "")
    if not uid:
        raise _unauthenticated()
    if not isinstance(body, dict):
        body = {}
    _row_showcase, _is_owner, _admin = _manage_row(store, sid, uid=uid)
    errs: list[dict[str, Any]] = []

    raw_name = body.get("filename")
    safe_name = ""
    if not isinstance(raw_name, str) or not raw_name.strip():
        _field_error(errs, "filename", "缺少文件名")
    else:
        try:
            safe_name = secure.safe_filename(raw_name.strip(), "upload")
        except TypeError:
            safe_name = secure.safe_filename(raw_name.strip())
        except Exception:  # noqa: BLE001
            safe_name = ""
        safe_name = Path(str(safe_name or "")).name.strip()
        if not safe_name or safe_name in (".", ".."):
            _field_error(errs, "filename", "文件名不合法")
    ext = Path(safe_name).suffix.lower() if safe_name else ""
    if safe_name and ext not in _EXT_MIME:
        allowed = " / ".join(sorted(_EXT_MIME.keys()))
        _field_error(errs, "filename", f"不支持的附件类型，仅允许：{allowed}")
    if safe_name and len(safe_name) > ASSET_FILENAME_MAX:
        safe_name = safe_name[:ASSET_FILENAME_MAX]
        ext = Path(safe_name).suffix.lower()
        if ext not in _EXT_MIME:
            _field_error(errs, "filename", "文件名过长")

    declared = _normalize_mime(body.get("mime"))
    final_mime = _CANONICAL_MIME.get(ext, "application/octet-stream") if ext else ""
    if ext in _EXT_MIME:
        allowed_mimes = _EXT_MIME[ext]
        if declared and declared not in ("application/octet-stream", "binary/octet-stream"):
            if declared not in allowed_mimes:
                _field_error(errs, "mime", f"文件类型与扩展名不匹配（{safe_name} 不允许 {declared}）")
            else:
                final_mime = declared

    count_row = _row(store, "SELECT COUNT(*) AS c FROM showcase_assets WHERE showcase_id = ?", (sid,))
    if int(count_row["c"] if count_row else 0) >= ASSETS_MAX:
        _field_error(errs, "filename", f"每个分享最多上传 {ASSETS_MAX} 个附件")

    raw_b64 = body.get("data_b64")
    if raw_b64 is None:
        raw_b64 = body.get("content_base64")
    data = _decode_asset_bytes(raw_b64, errs)

    _raise_validation(errs)
    assert data is not None
    if not final_mime:
        final_mime = "application/octet-stream"

    root = _assets_root()
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise errors.ApiError("ASSET_STORAGE_ERROR", f"附件存储目录不可写：{exc}", 500)
    basename = f"{uuid.uuid4().hex}{ext}"
    target = root / basename
    try:
        # 先写临时文件再原子替换，避免半截文件
        tmp = root / f".{basename}.tmp"
        tmp.write_bytes(data)
        tmp.replace(target)
    except OSError as exc:
        try:
            if target.exists():
                target.unlink()
        except OSError:
            pass
        raise errors.ApiError("ASSET_STORAGE_ERROR", f"附件保存失败：{exc}", 500)

    aid = new_id("as")
    now = now_iso()
    storage_path = f"{_ASSET_DIR_NAME}/{basename}"
    try:
        with _tx(store) as conn:
            conn.execute(
                "INSERT INTO showcase_assets(id, showcase_id, owner_id, filename, mime, size, storage_path, created_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                (aid, sid, uid, safe_name, final_mime, len(data), storage_path, now),
            )
    except Exception:
        try:
            target.unlink()
        except OSError:
            pass
        raise

    asset = {
        "id": aid,
        "filename": safe_name,
        "mime": final_mime,
        "size": len(data),
        "url": f"/api/community/assets/{aid}",
        "inline": _is_inline_mime(final_mime),
        "created_at": now,
    }
    return {"asset": asset}


def get_asset(store, aid: str, viewer: dict[str, Any] | None = None) -> dict[str, Any]:
    """读取附件元数据与磁盘路径（server 负责读文件并发送）。

    公开分享的附件可匿名读取；私有/下架分享仅作者/管理员可读，否则 404（不泄露存在性）。
    ``path`` 始终解析到 ``<DATA_DIR>/community_assets/`` 之内；存储路径异常或文件缺失 -> 404。
    返回 ``{"asset": {...}, "path": <绝对路径>}``。
    """
    arow = _row(store, "SELECT * FROM showcase_assets WHERE id = ?", (aid,))
    if not arow:
        raise _asset_not_found()
    sid = arow.get("showcase_id") or ""
    row = _fetch_showcase(store, sid)
    if not row:
        raise _asset_not_found()
    if not _viewer_can_see(store, row, viewer=viewer):
        raise _not_found()
    root = _assets_root()
    storage = str(arow.get("storage_path") or "").replace("\\", "/")
    rel = Path(storage)
    name = rel.name
    if not name or name in (".", "..") or rel.is_absolute() or ".." in rel.parts:
        raise _asset_not_found("附件路径不合法")
    target = (root / name).resolve()
    if target.parent != root or not target.is_file():
        raise _asset_not_found("附件文件不存在或已被清理")
    asset = _asset_public(arow)
    return {"asset": asset, "path": str(target)}


# ---------------------------------------------------------------------------
# 管理后台
# ---------------------------------------------------------------------------


def admin_list_showcases(store, status: str | None = None, q: str = "") -> dict[str, Any]:
    """管理后台分享列表（GET /api/admin/showcases）；调用方需先校验管理员。

    返回 ``{items: [卡片 + owner + project_id], total}``；``status`` 为空表示全部。
    """
    status_text = _text(status)
    if status_text and status_text not in STATUSES:
        raise _validation(
            "status 只能是 published 或 hidden",
            [{"field": "status", "message": "status 只能是 published 或 hidden"}],
        )
    q_text = _text(q)[:QUERY_MAX]
    where: list[str] = []
    params: list[Any] = []
    if status_text:
        where.append("s.status = ?")
        params.append(status_text)
    if q_text:
        pattern = _like_pattern(q_text)
        where.append(
            "("
            "LOWER(COALESCE(s.title, '')) LIKE LOWER(?) ESCAPE '\\' OR "
            "LOWER(COALESCE(s.tagline, '')) LIKE LOWER(?) ESCAPE '\\' OR "
            "LOWER(COALESCE(s.tags, '')) LIKE LOWER(?) ESCAPE '\\' OR "
            "LOWER(COALESCE(s.readme, '')) LIKE LOWER(?) ESCAPE '\\' OR "
            "LOWER(COALESCE(u.name, '')) LIKE LOWER(?) ESCAPE '\\' OR "
            "LOWER(COALESCE(u.email, '')) LIKE LOWER(?) ESCAPE '\\' OR "
            "LOWER(COALESCE(p.code, '')) LIKE LOWER(?) ESCAPE '\\'"
            ")"
        )
        params.extend([pattern] * 7)
    sql = (
        "SELECT s.*, p.code AS project_code, u.name AS owner_name, u.email AS owner_email "
        "FROM showcases s "
        "LEFT JOIN projects p ON p.id = s.project_id "
        "LEFT JOIN users u ON u.id = s.owner_id "
    )
    if where:
        sql += "WHERE " + " AND ".join(where) + " "
    sql += "ORDER BY s.updated_at DESC, s.created_at DESC, s.id ASC"
    rows = _rows(store, sql, tuple(params))
    items: list[dict[str, Any]] = []
    for row in rows:
        item = _card(
            store,
            row,
            viewer={"id": "__admin__", "role": "admin"},
            admin=True,
            project_code=_text(row.get("project_code")),
        )
        item["owner"] = _author_public(store, row.get("owner_id") or "", admin=True)
        item["project_id"] = row.get("project_id") or ""
        item["project_code"] = _text(row.get("project_code")) or item.get("project_code") or ""
        item["can_edit"] = True
        item["is_author"] = False
        item["is_mine"] = False
        item["mine"] = False
        items.append(item)
    return {"items": items, "total": len(items)}


def admin_set_status(store, sid: str, status: str) -> dict[str, Any]:
    """管理员设置分享状态（PATCH /api/admin/showcases/{id}）；status: published | hidden。

    下架为软状态：数据与关联保留，公开列表/详情/Star/Fork 不可见；作者仍可见。
    返回 Detail 裸对象（router 包 ``{"showcase": ...}``）。
    """
    status_text = _text(status)
    if status_text not in STATUSES:
        raise _validation(
            "status 只能是 published 或 hidden",
            [{"field": "status", "message": "status 只能是 published 或 hidden"}],
        )
    row = _fetch_showcase(store, sid)
    if not row:
        raise _not_found()
    now = now_iso()
    published_at = row.get("published_at")
    # 私有分享恢复 published 时不补发布时间；公开分享恢复时保留原发布时间，缺失才补。
    if status_text == "published" and not published_at and _text(row.get("visibility")) == "public":
        published_at = now
    with _tx(store) as conn:
        conn.execute(
            "UPDATE showcases SET status = ?, updated_at = ?, published_at = ? WHERE id = ?",
            (status_text, now, published_at, sid),
        )
    fresh = _fetch_showcase(store, sid)
    if not fresh:
        raise _not_found()
    viewer = {"id": "__admin__", "role": "admin"}
    return _detail(store, fresh, viewer=viewer)
