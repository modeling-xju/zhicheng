"""统一 API 异常与错误码。"""

from __future__ import annotations

from typing import Any


class ApiError(Exception):
    """可映射为 HTTP 响应的业务异常。"""

    def __init__(
        self,
        code: str,
        message: str,
        status: int = 400,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details = details

    def to_dict(self) -> dict:
        error: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details is not None:
            error["details"] = self.details
        return {"error": error}


def validation_error(message: str, details: list[dict] | None = None) -> ApiError:
    return ApiError("VALIDATION_ERROR", message, 400, details or [])


def not_found(message: str = "资源不存在") -> ApiError:
    return ApiError("NOT_FOUND", message, 404)
