"""V3 权限判定（系统角色 + 项目成员 + API Key scopes）。"""

from __future__ import annotations

from typing import Any

from .errors import ApiError

ROLE_WEIGHT = {"viewer": 1, "editor": 2, "owner": 3, "admin": 4}


def is_admin(user: dict[str, Any] | None) -> bool:
    return bool(user) and user.get("role") == "admin" and user.get("status", "active") == "active"


def project_role(store: Any, project_id: str, user: dict[str, Any] | None) -> str | None:
    """返回 owner / editor / viewer / admin / None。"""
    if not user:
        return None
    if is_admin(user):
        return "admin" if store.get_project(project_id) else None
    return store.project_role(project_id, user["id"])


def has_access(role: str | None, need: str = "read") -> bool:
    if not role:
        return False
    required = {"read": 1, "write": 2, "owner": 3}.get(need, 1)
    return ROLE_WEIGHT.get(role, 0) >= required


def require_project(store: Any, project_id: str, user: dict[str, Any] | None, need: str = "read") -> dict:
    """校验项目存在与权限；返回项目行（含 user_id 等）。"""
    project = store.get_project(project_id)
    if not project:
        raise ApiError("NOT_FOUND", f"项目不存在：{project_id}", 404)
    if not user:
        raise ApiError("UNAUTHENTICATED", "请先登录", 401)
    role = project_role(store, project_id, user)
    if not has_access(role, need):
        raise ApiError("FORBIDDEN", "你没有权限执行此操作", 403, {"required": need})
    project = dict(project)
    project["_role"] = role
    return project


def scopes_allow(user: dict[str, Any] | None, scope: str = "read") -> bool:
    """会话 Cookie 用户拥有全部 scope；API Key 用户按 scopes 判定。"""
    if not user:
        return False
    via = user.get("auth_via") or "cookie"
    if via != "api_key":
        return True
    scopes = user.get("scopes") or []
    if "*" in scopes:
        return True
    if scope == "run":
        return "run" in scopes
    return "read" in scopes or "run" in scopes


def require_scope(user: dict[str, Any] | None, scope: str = "read") -> None:
    if not user:
        raise ApiError("UNAUTHENTICATED", "请先登录", 401)
    if not scopes_allow(user, scope):
        raise ApiError("FORBIDDEN", "当前 API Key 缺少所需权限范围", 403, {"scope": scope})


__all__ = [
    "is_admin",
    "project_role",
    "has_access",
    "require_project",
    "scopes_allow",
    "require_scope",
]
