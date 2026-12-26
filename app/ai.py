"""可选的 AI 润色层（OpenAI 兼容 Chat Completions）。

设计约束：
- 默认关闭（本地规则引擎确定性生成）；只有设置 ZC_LLM_API_KEY 才启用；
- AI 仅做“表达润色 + 补充检查项”，不得改写项目事实、数字、脱敏值、章节标题、
  绑定注释与硬约束；返回结果经严格校验，不合格则自动回退规则引擎原文；
- 任何失败都不阻断生成，只记录 fallback_reason；
- V2 及之前密钥只从环境变量读取；V3 起可由调用方传入已解密的 BYOK/平台凭据
  （credential），密钥绝不进入响应、日志或导出包。
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any

from . import prompt_cache

DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-chat"
DEFAULT_TIMEOUT = 60

REQUIRED_HEADINGS = [
    "## 1. 角色",
    "## 2. 项目上下文",
    "## 3. 上游依据",
    "## 4. 本阶段任务",
    "## 5. 评分点与门禁",
    "## 6. 强制约束",
    "## 7. 输出格式",
    "## 8. 验收清单",
    "## 9. 禁止事项",
    "## 10. 下一步",
]


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def config() -> dict[str, Any]:
    api_key = _env("ZC_LLM_API_KEY")
    base_url = _env("ZC_LLM_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    model = _env("ZC_LLM_MODEL", DEFAULT_MODEL)
    try:
        timeout = max(5, int(_env("ZC_LLM_TIMEOUT", str(DEFAULT_TIMEOUT))))
    except ValueError:
        timeout = DEFAULT_TIMEOUT
    return {
        "enabled": bool(api_key),
        "provider": "deepseek" if api_key else "deterministic",
        "model": model if api_key else None,
        "base_url": base_url,
        "api_key": api_key,
        "timeout": timeout,
    }


def public_info() -> dict[str, Any]:
    cfg = config()
    if not cfg["enabled"]:
        return {
            "enabled": False,
            "provider": "deterministic",
            "model": None,
            "mode_label": "本地规则引擎",
            "note": "设置 ZC_LLM_API_KEY 后可启用 DeepSeek 润色；失败会自动回退规则引擎。",
        }
    return {
        "enabled": True,
        "provider": "deepseek",
        "model": cfg["model"],
        "mode_label": f"DeepSeek 润色（{cfg['model']}）",
        "note": "AI 仅润色表达与补充检查项，不改写事实、数字与脱敏上下文；调用失败会自动回退本地规则引擎。",
    }


def _deterministic_source(requested: bool, fallback_reason: str | None = None, elapsed_ms: int = 0) -> dict[str, Any]:
    return {
        "provider": "deterministic",
        "model": None,
        "ai": False,
        "requested_ai": requested,
        "fallback_reason": fallback_reason,
        "usage": None,
        "elapsed_ms": elapsed_ms,
    }


def _strip_fences(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```[a-zA-Z0-9_-]*\s*\n?", "", stripped)
        stripped = re.sub(r"\n?```\s*$", "", stripped)
    return stripped.strip()


def _extract_content(payload: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    choices = payload.get("choices") or []
    if not choices:
        return "", payload.get("usage")
    message = choices[0].get("message") or {}
    content = message.get("content") or ""
    if isinstance(content, list):
        content = "".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
    return str(content), payload.get("usage")


def _validate_polished(original: str, candidate: str, project_name: str) -> str | None:
    """返回不合格原因；合格返回 None。"""
    if not candidate or len(candidate) < len(original) * 0.75:
        return "AI 返回内容过短，疑似截断"
    if len(candidate) > len(original) * 1.9 + 800:
        return "AI 返回内容异常膨胀，超出润色范围"
    for heading in REQUIRED_HEADINGS:
        if heading not in candidate:
            return f"AI 返回内容缺少章节：{heading}"
    if "ZC-BIND" not in candidate:
        return "AI 返回内容丢失绑定注释 ZC-BIND"
    if project_name and project_name not in candidate:
        return "AI 返回内容丢失项目名称"
    if "交接摘要" not in candidate:
        return "AI 返回内容丢失交接摘要"
    # V3.1：共享缓存前缀必须逐字保留在文首，否则会破坏 13 条提示词的 LLM 前缀缓存命中
    original_prefix = prompt_cache.extract_cache_prefix(original)
    if original_prefix:
        if not prompt_cache.starts_with_cache_prefix(candidate):
            return "AI 丢失或移动了文首共享缓存前缀（会破坏缓存命中），已回退"
        if prompt_cache.extract_cache_prefix(candidate) != original_prefix:
            return "AI 改写了共享缓存前缀（会破坏缓存命中），已回退"
    # 保留原始绑定注释与稳定 ID 的关键行
    for line in original.splitlines():
        if "ZC-BIND" in line and line.strip() not in candidate:
            return "AI 改写了绑定注释，已回退"
    return None


def _credential_cfg(credential: dict[str, Any] | None) -> dict[str, Any] | None:
    """把 V3 的 BYOK/平台凭据转换成内部调用配置；缺字段返回 None。"""
    if not isinstance(credential, dict):
        return None
    api_key = str(credential.get("api_key") or "").strip()
    base_url = str(credential.get("base_url") or DEFAULT_BASE_URL).strip().rstrip("/")
    model = str(credential.get("model") or DEFAULT_MODEL).strip()
    if not api_key or not base_url or not model:
        return None
    try:
        timeout = max(5, int(credential.get("timeout") or DEFAULT_TIMEOUT))
    except (TypeError, ValueError):
        timeout = DEFAULT_TIMEOUT
    return {
        "enabled": True,
        "provider": str(credential.get("provider") or "custom"),
        "model": model,
        "base_url": base_url,
        "api_key": api_key,
        "timeout": timeout,
    }


def _call_llm(cfg: dict[str, Any], system: str, user: str) -> tuple[str, dict[str, Any] | None]:
    body = json.dumps(
        {
            "model": cfg["model"],
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.2,
            "stream": False,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    request = urllib.request.Request(
        f"{cfg['base_url']}/chat/completions",
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg['api_key']}",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=cfg["timeout"]) as response:  # noqa: S310 - 仅请求配置的 LLM 端点
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:180]
        except Exception:  # noqa: BLE001
            pass
        raise RuntimeError(f"LLM HTTP {exc.code}：{detail or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"LLM 网络不可达：{exc.reason}") from exc
    except TimeoutError as exc:
        raise RuntimeError("LLM 请求超时") from exc
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError("LLM 返回非 JSON 响应") from exc
    content, usage = _extract_content(payload)
    return content, usage


def polish(
    text: str,
    *,
    agent: dict[str, Any],
    project_name: str,
    use_ai: bool | None,
    credential: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    """按需润色提示词。返回 (最终文本, source 信息)。绝不抛出异常。

    `credential` 为 V3 的 BYOK/平台凭据（含 provider/base_url/model/api_key）；
    传入时优先使用它；为 None 时保持 V2 行为（环境变量或规则引擎）。
    """
    started = time.perf_counter()
    fallback_hint = "未配置 ZC_LLM_API_KEY，已回退本地规则引擎"
    if credential is not None:
        cred_cfg = _credential_cfg(credential)
        cfg = cred_cfg or {
            "enabled": False,
            "provider": "deterministic",
            "model": None,
            "base_url": "",
            "api_key": "",
            "timeout": DEFAULT_TIMEOUT,
        }
        requested = True
        fallback_hint = "未配置可用的 AI 凭据，已回退本地规则引擎"
    else:
        cfg = config()
        requested = bool(cfg["enabled"]) if use_ai is None else bool(use_ai)
    elapsed = lambda: int((time.perf_counter() - started) * 1000)  # noqa: E731

    if not requested:
        return text, _deterministic_source(False, None, elapsed())
    if not cfg["enabled"]:
        return text, _deterministic_source(True, fallback_hint, elapsed())

    system = (
        "你是「智程提示词工坊」的提示词编辑。你的任务是对给定的中文提示词做轻度润色，"
        "使其更清晰、更可执行，并可在「验收清单/强制约束」中补充不改变原意的检查项。\n"
        "硬性规则：\n"
        "1. 必须逐字保留文首的 ZC-CACHE 标记、整个「共享缓存前缀」以及 ZC-BIND 绑定注释与文末「运行信息」，"
        "不得改写、移动、删除或润色这些部分；只润色共享缓存前缀之后的正文；\n"
        "2. 必须保留全部 10 个二级章节标题、交接摘要、稳定 ID（如 REQ-01、TRACE、SE-REQ、PM-SCOPE）、"
        "评分点代码、门禁代码、技术栈标签、EVM 数字、脱敏掩码（如 138****8000）与原始事实，不得新增或篡改事实与数字；\n"
        "3. 不得出现真实敏感信息，不得删除任何「禁止/必须」类硬约束；\n"
        "4. 保持 Markdown 结构，可压缩啰嗦表达，但总长度不得低于原文 75%、不得超过原文 1.9 倍；\n"
        "5. 只输出润色后的完整提示词正文，不要解释、不要代码围栏、不要前言后语。\n"
        f"当前 Agent：{agent.get('id')} {agent.get('name')}（{agent.get('stage_label', '')}）"
    )
    user = f"请润色下面这份提示词（保留全部硬约束与绑定标记）：\n\n{text}"

    try:
        content, usage = _call_llm(cfg, system, user)
        candidate = _strip_fences(content)
        reason = _validate_polished(text, candidate, project_name)
        if reason:
            return text, _deterministic_source(True, reason, elapsed())
        # 润色后的长度仍受预算约束：若明显膨胀，回退原文，避免超预算
        source = {
            "provider": cfg.get("provider") or "custom",
            "model": cfg["model"],
            "ai": True,
            "requested_ai": True,
            "fallback_reason": None,
            "usage": usage if isinstance(usage, dict) else None,
            "elapsed_ms": elapsed(),
        }
        return candidate, source
    except Exception as exc:  # noqa: BLE001 - 任何异常都回退规则引擎
        return text, _deterministic_source(True, f"AI 润色失败：{str(exc)[:160]}", elapsed())


__all__ = ["config", "public_info", "polish", "REQUIRED_HEADINGS"]
