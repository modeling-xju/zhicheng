"""V3 模型网关：Provider 注册表、凭据解析与 OpenAI 兼容 chat 调用。

对应 docs/API-V3.md §4.3 / §4.4 / §7。约定：

- 凭据（credential）形如::

      {"provider": "deepseek", "base_url": "https://api.deepseek.com/v1",
       "model": "deepseek-chat", "api_key": "sk-...", "source": "byok",
       "billing": False, "provider_key_id": "pk_..."}

  ``source`` 取值 ``byok`` / ``platform`` / ``demo``；``billing`` 表示是否按
  token 扣积分（仅 platform 为 True）。

- ``demo``：本地确定性演示引擎，不联网、不扣费，输出明确标注
  「演示引擎 · 未调用真实模型」。
- ``byok`` / ``platform``：标准 OpenAI 兼容 ``POST {base_url}/chat/completions``
  （Bearer api_key），只用标准库 urllib，不引入 requests。
- 所有上游错误统一转成 :class:`app.errors.ApiError`，message 为中文且绝不包含
  API Key / Authorization 等敏感内容。

测试提示：网络入口是模块级 ``_urlopen``（薄封装，调用时再取
``urllib.request.urlopen``），因此既可 monkeypatch ``llm._urlopen``，也可
monkeypatch ``urllib.request.urlopen``；本模块自身不在导入/测试时发起真实网络请求。
"""

from __future__ import annotations

import http.client
import json
import os
import re
import socket
import time
import urllib.error
import urllib.request
from typing import Any

from .errors import ApiError

__all__ = [
    "DEMO_MARK",
    "PROVIDERS",
    "PROVIDER_ORDER",
    "providers_public",
    "demo_credential",
    "platform_credential",
    "platform_available",
    "credential_for_user",
    "resolve_generation_credential",
    "cache_usage_tokens",
    "chat",
]

# 演示引擎输出的固定标注（验收要求原样出现）
DEMO_MARK = "演示引擎 · 未调用真实模型"

# ---------------------------------------------------------------------------
# Provider 注册表（默认 Base URL / 默认模型 / 备选模型）
# ---------------------------------------------------------------------------

PROVIDERS: dict[str, dict[str, Any]] = {
    "deepseek": {
        "key": "deepseek",
        "label": "DeepSeek",
        "default_base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
        "models": ["deepseek-chat", "deepseek-reasoner"],
        "doc_url": "https://api-docs.deepseek.com/",
        "requires_base_url": False,
    },
    "openai": {
        "key": "openai",
        "label": "OpenAI",
        "default_base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "models": ["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini"],
        "doc_url": "https://platform.openai.com/docs/",
        "requires_base_url": False,
    },
    "moonshot": {
        "key": "moonshot",
        "label": "Moonshot（Kimi）",
        "default_base_url": "https://api.moonshot.cn/v1",
        "default_model": "moonshot-v1-8k",
        "models": ["moonshot-v1-8k", "moonshot-v1-32k", "moonshot-v1-128k"],
        "doc_url": "https://platform.moonshot.cn/docs/",
        "requires_base_url": False,
    },
    "qwen": {
        "key": "qwen",
        "label": "通义千问（DashScope）",
        "default_base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "default_model": "qwen-plus",
        "models": ["qwen-plus", "qwen-turbo", "qwen-max"],
        "doc_url": "https://help.aliyun.com/zh/model-studio/",
        "requires_base_url": False,
    },
    "custom": {
        "key": "custom",
        "label": "自定义（OpenAI 兼容）",
        "default_base_url": "",
        "default_model": "",
        "models": [],
        "doc_url": "",
        "requires_base_url": True,
    },
}

# 前端/文档展示顺序
PROVIDER_ORDER: list[str] = ["deepseek", "openai", "moonshot", "qwen", "custom"]

# 平台 AI 允许的环境变量（文档用 ZC_PLATFORM_LLM_*；兼容旧的 ZC_LLM_*）
_PLATFORM_KEY_ENVS = ("ZC_PLATFORM_LLM_API_KEY", "ZC_LLM_API_KEY")
_PLATFORM_BASE_ENVS = ("ZC_PLATFORM_LLM_BASE_URL", "ZC_LLM_BASE_URL")
_PLATFORM_MODEL_ENVS = ("ZC_PLATFORM_LLM_MODEL", "ZC_LLM_MODEL")
_PLATFORM_PROVIDER_ENVS = ("ZC_PLATFORM_LLM_PROVIDER",)


def providers_public() -> list[dict]:
    """供 ``GET /api/account/provider-keys`` 的 ``providers`` 字段使用。"""
    out: list[dict] = []
    for key in PROVIDER_ORDER:
        info = PROVIDERS[key]
        out.append(
            {
                "key": info["key"],
                "label": info["label"],
                "default_base_url": info["default_base_url"],
                "default_model": info["default_model"],
                "models": list(info["models"]),
                "doc_url": info["doc_url"],
                "requires_base_url": bool(info.get("requires_base_url")),
            }
        )
    return out


# ---------------------------------------------------------------------------
# 凭据构造
# ---------------------------------------------------------------------------


def demo_credential() -> dict:
    """本地演示引擎凭据：不联网、不扣费。"""
    return {
        "provider": "demo",
        "base_url": "",
        "model": "demo-engine",
        "api_key": "",
        "source": "demo",
        "billing": False,
        "demo": True,
        "label": "演示引擎",
    }


def _env(*names: str, default: str = "") -> str:
    for name in names:
        value = (os.environ.get(name) or "").strip()
        if value:
            return value
    return default


def _infer_platform_provider(base_url: str) -> str:
    low = (base_url or "").lower()
    if "deepseek" in low:
        return "deepseek"
    if "openai" in low:
        return "openai"
    if "moonshot" in low:
        return "moonshot"
    if "dashscope" in low or "aliyuncs" in low:
        return "qwen"
    if not low:
        return "deepseek"
    return "platform"


def platform_credential() -> dict | None:
    """平台 AI 凭据；无 API Key 返回 ``None``。

    文档要求 ``ZC_PLATFORM_LLM_API_KEY``；为兼容旧部署同时接受
    ``ZC_LLM_API_KEY``（两者都未设置时返回 None，平台 AI 不可用）。
    """
    api_key = _env(*_PLATFORM_KEY_ENVS)
    if not api_key:
        return None
    base_url = _env(
        *_PLATFORM_BASE_ENVS,
        default=PROVIDERS["deepseek"]["default_base_url"],
    ).rstrip("/")
    provider = _env(*_PLATFORM_PROVIDER_ENVS) or _infer_platform_provider(base_url)
    default_model = (
        PROVIDERS.get(provider, {}).get("default_model")
        or PROVIDERS["deepseek"]["default_model"]
    )
    model = _env(*_PLATFORM_MODEL_ENVS, default=default_model)
    return {
        "provider": provider,
        "base_url": base_url,
        "model": model,
        "api_key": api_key,
        "source": "platform",
        "billing": True,
        "label": "平台 AI",
    }


def platform_available() -> bool:
    """平台 AI 是否可用（存在平台 API Key）。"""
    return platform_credential() is not None


# ---------------------------------------------------------------------------
# 用户 AI 设置解析
# ---------------------------------------------------------------------------

_VALID_MODES = ("deterministic", "byok", "platform", "demo")


def _read_user_settings(store, uid) -> dict:
    """只读 users.settings（解析失败按空 dict 处理）。"""
    if not uid or not isinstance(uid, str):
        return {}
    try:
        with store._lock:
            row = store._conn.execute(
                "SELECT settings FROM users WHERE id = ?", (uid,)
            ).fetchone()
    except Exception:
        return {}
    if row is None:
        return {}
    raw = row["settings"]
    if isinstance(raw, dict):
        return dict(raw)
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _user_credits(store, uid) -> int:
    """只读 users.credits（用于 platform 生成前的余额预检）。"""
    if not uid or not isinstance(uid, str):
        return 0
    try:
        with store._lock:
            row = store._conn.execute(
                "SELECT credits FROM users WHERE id = ?", (uid,)
            ).fetchone()
    except Exception:
        return 0
    if row is None:
        return 0
    try:
        return int(row["credits"] or 0)
    except (TypeError, ValueError):
        return 0


def _mode_from_settings(settings: dict) -> str:
    """读取 ai_mode（兼容 mode 键）；缺省/非法按 deterministic。"""
    if not isinstance(settings, dict):
        return "deterministic"
    raw = settings.get("ai_mode")
    if not isinstance(raw, str) or not raw.strip():
        raw = settings.get("mode")
    mode = str(raw or "").strip().lower()
    return mode if mode in _VALID_MODES else "deterministic"


def _fallback_demo(from_source: str, reason: str) -> dict:
    cred = demo_credential()
    cred.update(
        {
            "fallback_from": from_source,
            "fallback_reason": reason,
            "requested_source": from_source,
        }
    )
    return cred


# ---------------------------------------------------------------------------
# 凭据解析
# ---------------------------------------------------------------------------


def _auto_credential(store, uid, provider_key_id=None) -> dict:
    """``source=auto`` 解析（API-V3 §4.4）：

    provider_key_id → byok；用户 ai_mode=byok 且有 key → byok；
    平台 key 可用 → platform；否则 demo。
    """
    from . import billing  # 局部导入，避免与 billing 循环导入

    if provider_key_id:
        return credential_for_user(store, uid, "byok", provider_key_id)
    settings = _read_user_settings(store, uid)
    if _mode_from_settings(settings) == "byok":
        try:
            return billing.get_provider_credential(store, uid, None)
        except ApiError:
            pass
    cred = platform_credential()
    if cred is not None:
        return cred
    return demo_credential()


def credential_for_user(store, uid, source, provider_key_id=None) -> dict | None:
    """按显式来源解析凭据（供执行器/编排器使用）。

    - ``auto``：按 API-V3 §4.4 自动选择（见 :func:`_auto_credential`）
    - ``byok``：用户模型 Key；无可用 Key 抛 422 ``PROVIDER_KEY_REQUIRED``
    - ``platform``：平台 AI；未配置抛 503 ``PLATFORM_AI_NOT_CONFIGURED``
    - ``demo``：演示引擎凭据（不联网、不扣费）
    - ``deterministic``：返回 ``None``（不调用模型）
    """
    src = str(source or "").strip().lower()
    if src in ("deterministic", "none", "rule", "rules", "off"):
        return None
    if src == "auto":
        return _auto_credential(store, uid, provider_key_id)
    if src == "demo":
        return demo_credential()
    if src == "byok":
        from . import billing  # 局部导入，避免循环导入

        try:
            return billing.get_provider_credential(store, uid, provider_key_id)
        except ApiError as exc:
            if exc.code in ("API_KEY_MISSING", "PROVIDER_KEY_REQUIRED"):
                raise ApiError(
                    "PROVIDER_KEY_REQUIRED",
                    "尚未配置可用的模型 Key（Provider Key），请先在「模型 Key」中添加并启用",
                    422,
                    {
                        "source": "byok",
                        "provider_key_id": provider_key_id or "",
                        "reason": (exc.details or {}).get("reason", "unavailable")
                        if isinstance(exc.details, dict)
                        else "unavailable",
                    },
                ) from exc
            raise
    if src == "platform":
        cred = platform_credential()
        if cred is None:
            raise ApiError(
                "PLATFORM_AI_NOT_CONFIGURED",
                "平台 AI 尚未配置（缺少 ZC_PLATFORM_LLM_API_KEY），请改用「我的模型」或「演示引擎」",
                503,
                {"source": "platform", "platform_available": False},
            )
        return cred
    raise ApiError(
        "VALIDATION_FAILED",
        f"不支持的 AI 来源：{source}",
        422,
        {
            "field": "source",
            "allowed": ["auto", "byok", "platform", "demo", "deterministic"],
        },
    )


def resolve_generation_credential(store, uid) -> dict | None:
    """解析流水线生成（prompt 润色）应使用的凭据（API-V3 §7）。

    - ``deterministic`` → ``None``：使用本地确定性规则引擎
    - ``demo`` → ``None``：流水线生成同样走本地确定性规则引擎（演示引擎凭据
      由 :func:`demo_credential` 提供，供 AI 执行使用）
    - ``byok`` → 用户所选/默认/第一个可用的 Provider Key；无可用 Key 时回退
      演示引擎凭据并带 ``fallback_from="byok"`` / ``fallback_reason`` 标注
    - ``platform`` → 平台凭据；未配置时回退演示引擎凭据并带
      ``fallback_from="platform"`` / ``fallback_reason`` 标注；平台可用但账户
      余额 ≤ 0 时抛 402 ``INSUFFICIENT_CREDITS``（编排器捕获后回退规则引擎）

    除平台余额不足（402）外，本函数不会抛出凭据类 ApiError（不可用时回退 demo，
    便于编排器自动回退规则引擎）；返回 demo 回退凭据时 ``source == "demo"`` 且
    ``billing is False``。
    """
    settings = _read_user_settings(store, uid)
    mode = _mode_from_settings(settings)
    if mode in ("deterministic", "demo"):
        return None
    from . import billing  # 局部导入，避免循环导入

    if mode == "byok":
        stored_id = settings.get("provider_key_id")
        stored_id = stored_id.strip() if isinstance(stored_id, str) else ""
        if stored_id:
            try:
                return billing.get_provider_credential(store, uid, stored_id)
            except ApiError:
                pass
        try:
            return billing.get_provider_credential(store, uid, None)
        except ApiError:
            return _fallback_demo("byok", "尚未配置可用的模型 Key，已回退演示引擎")
    if mode == "platform":
        cred = platform_credential()
        if cred is not None:
            balance = _user_credits(store, uid)
            if balance <= 0:
                raise ApiError(
                    "INSUFFICIENT_CREDITS",
                    f"积分不足：平台 AI 生成需要至少 1 积分，当前余额 {balance} 积分，请先充值",
                    402,
                    {"needed": 1, "balance": balance, "source": "platform"},
                )
            return cred
        return _fallback_demo(
            "platform",
            "平台 AI 未配置（缺少 ZC_PLATFORM_LLM_API_KEY），已回退演示引擎",
        )
    return None


# ---------------------------------------------------------------------------
# 演示引擎（纯本地、确定性）
# ---------------------------------------------------------------------------

_DOMAIN_GUIDE: dict[str, tuple[str, list[str]]] = {
    "evm": (
        "挣值分析（EVM）",
        [
            "明确 PV / EV / AC 的取值口径，再计算 SV、CV、SPI、CPI。",
            "给出 EAC、ETC、VAC、TCPI 的推导与结论，并标注预算与完成度来源。",
            "对偏差超过阈值（如 SPI 或 CPI < 0.9）的项给出预警与纠偏建议。",
        ],
    ),
    "test": (
        "测试与验收",
        [
            "按功能、边界、异常、权限四类组织用例，每条写明前置条件、步骤与预期结果。",
            "对照验收标准逐项确认，未覆盖项明确标注为待补充，不写笼统的“已通过”。",
            "记录测试环境、数据与复现方式，便于回归验证。",
        ],
    ),
    "db": (
        "数据库设计",
        [
            "列出实体、主键、外键与关键字段约束，说明范式与反范式的取舍。",
            "补充索引、事务边界、迁移与回滚脚本要点。",
            "标注敏感字段的脱敏/加密要求与数据保留策略。",
        ],
    ),
    "arch": (
        "架构与接口设计",
        [
            "划分模块边界与职责，标明依赖方向与外部集成点。",
            "给出接口路径、请求/响应结构、错误码与鉴权方式。",
            "说明异常处理、超时、重试与降级策略。",
        ],
    ),
    "security": (
        "安全与风险",
        [
            "从入口、权限、数据与依赖四类识别风险，逐条给出缓解措施。",
            "核对鉴权、输入校验、密钥管理与日志脱敏是否到位。",
            "列出上线前检查项与回滚预案。",
        ],
    ),
    "doc": (
        "文档与交付说明",
        [
            "按“目的—范围—步骤—示例—FAQ”组织说明，避免只罗列名词。",
            "给出可复制的命令、配置示例与常见问题排查路径。",
            "标注版本、适用环境与变更记录。",
        ],
    ),
    "frontend": (
        "前端交互",
        [
            "梳理页面状态（加载、空态、错误、成功）与关键交互路径。",
            "明确表单校验、错误提示与无障碍/移动端适配要求。",
            "列出与后端接口的字段映射及联调要点。",
        ],
    ),
    "change": (
        "变更影响",
        [
            "列出变更点、直接影响与传递影响，并说明受影响的产物。",
            "给出重生成顺序、回滚条件与验证方式。",
            "记录变更原因与确认信息，保证闭环可追溯。",
        ],
    ),
    "general": (
        "通用交付",
        [
            "先复述任务目标与输入约束，确保理解一致。",
            "按“要点—依据—示例—检查项”组织正文，结论与过程分开呈现。",
            "给出可执行的下一步建议，并标注需要人工确认的事项。",
        ],
    ),
}

# 领域识别关键词（按优先级从前到后匹配；仅用判别度高的词，避免误伤）
_DOMAIN_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("evm", ("挣值", "EVM", "CPI", "SPI", "EAC", "TCPI", "SV", "CV")),
    ("db", ("数据库", "表结构", "DDL", "数据表", "索引", "事务", "迁移")),
    ("security", ("安全", "威胁", "合规", "脱敏", "风险", "权限")),
    ("test", ("测试", "用例", "验收", "回归")),
    ("arch", ("架构", "接口", "模块图", "部署", "前后端", "技术栈")),
    ("frontend", ("前端", "页面", "交互", "组件")),
    ("change", ("变更", "回滚", "影响面", "影响矩阵")),
    ("doc", ("文档", "README", "手册", "追溯矩阵")),
)


def _detect_domain(text: str) -> str:
    low = (text or "").lower()
    for key, words in _DOMAIN_KEYWORDS:
        for word in words:
            if word.lower() in low:
                return key
    return "general"


_DEMO_INSTRUCTION_MARKERS = (
    "用户指令：",
    "用户指令:",
    "当前指令：",
    "当前指令:",
    "指令：",
    "指令:",
    "任务：",
    "任务:",
    "需求：",
    "需求:",
    "要求：",
    "要求:",
    "Instruction:",
    "instruction:",
)


def _extract_instruction(messages: list[dict]) -> str:
    """从用户消息中提取一句任务摘要（确定性、截断到 110 字）。"""
    user_text = "\n".join(
        m["content"] for m in messages if m.get("role") == "user" and m.get("content")
    ).strip()
    if not user_text:
        return "完成当前阶段交付"
    text = user_text
    for marker in _DEMO_INSTRUCTION_MARKERS:
        idx = text.rfind(marker)
        if idx >= 0:
            tail = text[idx + len(marker):].strip()
            if tail:
                text = tail
                break
    line = ""
    for raw in text.splitlines():
        candidate = raw.strip()
        candidate = re.sub(r"^[#>*\-•\s]+", "", candidate).strip()
        if candidate and len(candidate) >= 4:
            line = candidate
            break
    if not line:
        line = text
    line = " ".join(line.split())
    if len(line) > 110:
        line = line[:110].rstrip() + "…"
    return line or "完成当前阶段交付"


def _estimate_tokens(text: str) -> int:
    """演示/估算用 token 估算（确定性；中日韩字符按 1 token，其余约 4 字符 1 token）。"""
    if not text:
        return 0
    cjk = 0
    other = 0
    for ch in text:
        if ord(ch) >= 0x2E80:
            cjk += 1
        else:
            other += 1
    return max(1, cjk + (other + 3) // 4)


def _demo_content(messages: list[dict]) -> str:
    """确定性演示输出：结构合理的中文交付物骨架，明确标注演示属性。"""
    all_text = "\n".join(m.get("content", "") for m in messages)
    instruction = _extract_instruction(messages)
    domain = _detect_domain(all_text)
    label, tips = _DOMAIN_GUIDE[domain]
    agent_match = re.search(r"(?<![A-Za-z0-9])A\d{2}(?![A-Za-z0-9])", all_text)
    agent_key = agent_match.group(0) if agent_match else ""

    lines: list[str] = []
    lines.append(f"> **{DEMO_MARK}**")
    lines.append(
        "> 本结果由本地确定性演示引擎生成：不联网、不消耗积分，仅用于展示交付物的结构、口径与写法。"
    )
    lines.append(f"> 任务摘要：{instruction}")
    if agent_key:
        lines.append(f"> 关联 Agent：{agent_key}")
    lines.append("> 接入真实模型（BYOK / 平台 AI）后，此处将替换为模型生成的正式内容。")
    lines.append("")
    lines.append("## 一、执行摘要")
    lines.append(f"- 交付定位：围绕「{instruction}」，输出一份「{label}」方向的演示交付物。")
    lines.append("- 结果性质：结构化占位示例，数字与结论仅作格式演示，不代表真实项目测算。")
    lines.append("- 使用建议：保留章节骨架与检查项，待接入真实模型或补充项目数据后替换正文。")
    lines.append("")
    lines.append(f"## 二、{label} · 关键要点")
    for tip in tips:
        lines.append(f"- {tip}")
    lines.append("")
    lines.append("## 三、演示占位内容")
    lines.append("- 输入理解：已读取本轮任务摘要，并按其所属领域组织输出结构。")
    lines.append("- 示例推导：输入/现状 → 分析/依据 → 结论/产出，逐层展开，避免只给结论。")
    lines.append("- 数据占位：如出现数值，均为演示占位；正式结果须以项目档案与真实数据为准。")
    lines.append("")
    lines.append("## 四、检查清单")
    lines.append("- [ ] 是否覆盖任务的全部硬性要求与输出格式？")
    lines.append("- [ ] 结论是否附带依据或计算口径，未只给结论？")
    lines.append("- [ ] 是否避免编造未提供的项目事实与数据？")
    lines.append("- [ ] 是否明确标注演示属性，避免被误当作真实模型输出？")
    lines.append("")
    lines.append("## 五、下一步")
    lines.append("- 接入真实模型后重跑本任务，以替换演示内容；或由人工补充项目数据后复核。")
    lines.append("")
    lines.append(f"—— {DEMO_MARK}（不联网、不扣费）")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# chat：OpenAI 兼容调用
# ---------------------------------------------------------------------------

_ALLOWED_ROLES = ("system", "user", "assistant")


def _sanitize_messages(messages) -> list[dict]:
    """校验并规范化 messages（支持直接传字符串或 OpenAI 风格 parts）。"""
    if isinstance(messages, str):
        messages = [{"role": "user", "content": messages}]
    if not isinstance(messages, (list, tuple)) or not messages:
        raise ApiError(
            "VALIDATION_FAILED",
            "messages 不能为空",
            422,
            {"field": "messages"},
        )
    cleaned: list[dict] = []
    for idx, msg in enumerate(messages):
        if not isinstance(msg, dict):
            raise ApiError(
                "VALIDATION_FAILED",
                f"messages[{idx}] 格式不合法（应为对象）",
                422,
                {"field": "messages"},
            )
        role = str(msg.get("role") or "user").strip().lower()
        if role not in _ALLOWED_ROLES:
            raise ApiError(
                "VALIDATION_FAILED",
                f"messages[{idx}].role 不合法：{role}",
                422,
                {"field": "messages", "allowed": list(_ALLOWED_ROLES)},
            )
        content = msg.get("content")
        if content is None:
            content = ""
        if isinstance(content, list):
            parts: list[str] = []
            for part in content:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    parts.append(part["text"])
                elif isinstance(part, str):
                    parts.append(part)
            content = "\n".join(parts)
        elif not isinstance(content, str):
            content = str(content)
        cleaned.append({"role": role, "content": content})
    return cleaned


def _as_int(value, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _extract_content(data: dict) -> str | None:
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        return None
    first = choices[0]
    if not isinstance(first, dict):
        return None
    message = first.get("message")
    if isinstance(message, dict):
        content = message.get("content")
    else:
        content = first.get("text")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
            elif isinstance(item, str):
                parts.append(item)
        return "".join(parts)
    return None


# 缓存命中 token 的常见 provider 字段名（按优先级）：
# - DeepSeek：prompt_cache_hit_tokens / prompt_cache_miss_tokens
# - OpenAI：prompt_tokens_details.cached_tokens
# - 通用网关：cached_tokens / cache_read_input_tokens
_CACHE_HIT_KEYS = ("prompt_cache_hit_tokens", "cached_tokens", "cache_read_input_tokens")
_CACHE_MISS_KEYS = ("prompt_cache_miss_tokens", "cache_miss_tokens")
_CACHE_DETAIL_KEYS = ("prompt_tokens_details", "input_tokens_details")


def _first_nonneg_int(source: dict, keys) -> int | None:
    """返回 source 中第一个可解析为 >=0 整数的字段值；缺失/非法返回 None。"""
    for key in keys:
        if key not in source:
            continue
        raw = source.get(key)
        if raw is None or isinstance(raw, bool):
            continue
        value = _as_int(raw, -1)
        if value >= 0:
            return value
    return None


def cache_usage_tokens(usage, prompt_tokens: int | None = None) -> tuple[int, int]:
    """从 usage（含 provider 原始字段）提取 ``(cached_tokens, cache_miss_tokens)``。

    兼容 DeepSeek ``prompt_cache_hit_tokens`` / ``prompt_cache_miss_tokens``、
    OpenAI ``prompt_tokens_details.cached_tokens``、通用 ``cached_tokens`` /
    ``cache_read_input_tokens``，以及命中字段出现在嵌套 details 中的情况。

    - 返回值均按 ``prompt_tokens`` 归一：clamp 到 ``[0, prompt_tokens]``；
    - 只给出 ``prompt_cache_miss_tokens`` 时反推 ``cached = prompt - miss``；
    - 未声明 miss 时按 ``prompt_tokens - cached_tokens`` 推导。

    ``prompt_tokens`` 可由调用方显式传入（例如按 ``total_tokens`` 兜底后的值）。
    """
    if not isinstance(usage, dict):
        return 0, 0
    if prompt_tokens is None:
        prompt = max(0, _as_int(usage.get("prompt_tokens"), 0))
    else:
        prompt = max(0, _as_int(prompt_tokens, 0))

    # 查找顺序：usage 顶层 → 已知 details 字典 → 其它嵌套字典（保持确定性）。
    sources: list[dict] = [usage]
    for key in _CACHE_DETAIL_KEYS:
        detail = usage.get(key)
        if isinstance(detail, dict) and detail not in sources:
            sources.append(detail)
    for key, value in usage.items():
        if key not in _CACHE_DETAIL_KEYS and isinstance(value, dict) and value not in sources:
            sources.append(value)

    cached_raw: int | None = None
    miss_raw: int | None = None
    for source in sources:
        if cached_raw is None:
            cached_raw = _first_nonneg_int(source, _CACHE_HIT_KEYS)
        if miss_raw is None:
            miss_raw = _first_nonneg_int(source, _CACHE_MISS_KEYS)

    if cached_raw is None and miss_raw is not None and prompt > 0:
        cached_raw = max(0, prompt - miss_raw)
    cached = max(0, min(prompt, cached_raw or 0))
    if miss_raw is None:
        miss = prompt - cached
    else:
        miss = max(0, min(prompt, miss_raw))
    return cached, miss


def _extract_usage(data: dict) -> dict:
    usage = data.get("usage")
    prompt = completion = total = 0
    if isinstance(usage, dict):
        prompt = max(0, _as_int(usage.get("prompt_tokens"), 0))
        completion = max(0, _as_int(usage.get("completion_tokens"), 0))
        total = max(0, _as_int(usage.get("total_tokens"), 0))
    if completion == 0 and total > prompt:
        completion = total - prompt
    if total < prompt + completion:
        total = prompt + completion
    cached, cache_miss = cache_usage_tokens(usage, prompt)
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": total,
        "cached_tokens": cached,
        "cache_miss_tokens": cache_miss,
    }


def _is_timeout(reason) -> bool:
    if isinstance(reason, (TimeoutError, socket.timeout)):
        return True
    text = str(reason or "").lower()
    return "timed out" in text or "timeout" in text


def _close_quietly(obj) -> None:
    close = getattr(obj, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass


def _raise_upstream_http_error(status: int, provider: str, model: str) -> None:
    """把上游 HTTP 状态映射为 ApiError（中文、不含响应体/密钥）。"""
    details = {"provider": provider, "model": model, "upstream_status": status}
    if status in (401, 403):
        raise ApiError(
            "LLM_AUTH_FAILED",
            "模型服务认证失败：API Key 无效、已过期或无权限，请检查模型 Key 配置",
            502,
            details,
        )
    if status == 429:
        raise ApiError(
            "LLM_RATE_LIMITED",
            "模型服务限流或额度不足，请稍后重试",
            429,
            details,
        )
    if status == 402:
        raise ApiError(
            "LLM_RATE_LIMITED",
            "模型服务账户额度不足，请检查模型 Key 的余额或配额",
            429,
            details,
        )
    if status == 400:
        raise ApiError(
            "LLM_UPSTREAM_ERROR",
            "模型服务拒绝了请求（HTTP 400），请检查模型名称、Base URL 与请求参数",
            502,
            details,
        )
    if 500 <= status <= 599:
        raise ApiError(
            "LLM_UPSTREAM_ERROR",
            f"模型服务暂时不可用（HTTP {status}），请稍后重试",
            502,
            details,
        )
    raise ApiError(
        "LLM_UPSTREAM_ERROR",
        f"模型服务返回异常（HTTP {status}），请检查模型配置后重试",
        502,
        details,
    )


def _urlopen(request, timeout=None):
    """网络入口薄封装：测试可 monkeypatch ``llm._urlopen`` 或 ``urllib.request.urlopen``。"""
    # 调用时再取 urllib.request.urlopen，保证两种 monkeypatch 方式都生效
    return urllib.request.urlopen(request, timeout=timeout)


def _timeout_error(timeout_s: float, provider: str, model: str) -> ApiError:
    return ApiError(
        "LLM_TIMEOUT",
        f"模型服务响应超时（>{timeout_s:g} 秒），请稍后重试或检查网络",
        504,
        {"provider": provider, "model": model, "timeout": timeout_s},
    )


def chat(
    credential,
    messages,
    *,
    temperature: float = 0.3,
    max_tokens: int = 2000,
    timeout: float = 60,
) -> dict:
    """调用模型（demo 为本地确定性输出；byok/platform 走 OpenAI 兼容接口）。

    返回::

        {"content": str,
         "usage": {"prompt_tokens", "completion_tokens", "total_tokens",
                   "cached_tokens", "cache_miss_tokens"},
         "provider": str, "model": str, "elapsed_ms": int,
         "source": "byok"|"platform"|"demo", "billing": bool}

    其中 ``usage.cached_tokens`` 为缓存命中的输入 token 数（未命中为 0），
    ``usage.cache_miss_tokens`` 为未命中的输入 token 数；demo 引擎无真实前缀
    缓存，恒为 0 / prompt_tokens（执行器会按提示词前缀标记另算演示值）。

    异常统一为 :class:`app.errors.ApiError`：

    - 超时 → ``LLM_TIMEOUT``（504）
    - 上游 401/403 → ``LLM_AUTH_FAILED``（502）
    - 上游 429/402 → ``LLM_RATE_LIMITED``（429）
    - 网络错误/5xx/4xx/解析失败/空内容 → ``LLM_UPSTREAM_ERROR``（502）
    - 凭据缺 Key → ``API_KEY_MISSING``（422）
    """
    started = time.perf_counter()

    if not isinstance(credential, dict):
        raise ApiError(
            "VALIDATION_FAILED",
            "模型凭据无效，无法发起调用",
            422,
            {"field": "credential"},
        )
    clean_messages = _sanitize_messages(messages)

    source = str(credential.get("source") or "").strip().lower()
    provider = str(credential.get("provider") or "").strip()
    model = str(credential.get("model") or "").strip()
    billing = bool(credential.get("billing", source == "platform"))

    # ---- demo：本地确定性演示输出，不联网、不扣费 ----
    if source == "demo" or provider == "demo":
        content = _demo_content(clean_messages)
        prompt_tokens = sum(
            _estimate_tokens(m["content"]) for m in clean_messages
        )
        completion_tokens = _estimate_tokens(content)
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return {
            "content": content,
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
                "cached_tokens": 0,
                "cache_miss_tokens": prompt_tokens,
            },
            "provider": provider or "demo",
            "model": model or "demo-engine",
            "elapsed_ms": elapsed_ms,
            "source": "demo",
            "billing": False,
        }

    # ---- byok / platform：标准 OpenAI 兼容 POST {base_url}/chat/completions ----
    if source not in ("byok", "platform"):
        source = "platform" if billing else "byok"
    provider_info = PROVIDERS.get(provider, {})
    base_url = str(credential.get("base_url") or "").strip().rstrip("/")
    if not base_url:
        base_url = str(provider_info.get("default_base_url") or "").rstrip("/")
    if not base_url:
        raise ApiError(
            "LLM_UPSTREAM_ERROR",
            "模型服务地址（Base URL）未配置，无法发起调用",
            502,
            {"provider": provider, "model": model},
        )
    if not model:
        model = str(provider_info.get("default_model") or "")
    if not model:
        raise ApiError(
            "LLM_UPSTREAM_ERROR",
            "模型名称未配置，无法发起调用",
            502,
            {"provider": provider},
        )
    api_key = str(credential.get("api_key") or "").strip()
    if not api_key:
        raise ApiError(
            "API_KEY_MISSING",
            "模型 API Key 为空，请检查模型 Key 配置后重试",
            422,
            {"provider": provider},
        )

    # 参数规整与边界保护
    try:
        temp = float(temperature)
    except (TypeError, ValueError):
        temp = 0.3
    temp = max(0.0, min(2.0, temp))
    try:
        max_tok = int(max_tokens)
    except (TypeError, ValueError):
        max_tok = 2000
    max_tok = max(1, min(32768, max_tok))
    try:
        timeout_s = float(timeout)
    except (TypeError, ValueError):
        timeout_s = 60.0
    if timeout_s <= 0:
        timeout_s = 60.0
    timeout_s = max(0.05, min(600.0, timeout_s))

    url = (
        base_url
        if base_url.endswith("/chat/completions")
        else base_url + "/chat/completions"
    )
    payload = {
        "model": model,
        "messages": clean_messages,
        "temperature": temp,
        "max_tokens": max_tok,
        "stream": False,
    }
    try:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    except (TypeError, ValueError) as exc:  # pragma: no cover - 防御性
        raise ApiError(
            "VALIDATION_FAILED", "模型请求参数无法序列化", 422
        ) from exc

    # 错误信息中只暴露 provider/model/超时等非敏感信息，绝不包含 api_key / 请求体
    try:
        request = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": f"Bearer {api_key}",
                "User-Agent": "ZhichengWorkshop/3.0 (llm-gateway)",
            },
        )
        response = _urlopen(request, timeout=timeout_s)
        try:
            raw = response.read()
        finally:
            _close_quietly(response)
    except urllib.error.HTTPError as exc:
        status = _as_int(getattr(exc, "code", 0), 0)
        _close_quietly(exc)
        _raise_upstream_http_error(status, provider, model)
        raise AssertionError("unreachable")  # pragma: no cover
    except urllib.error.URLError as exc:
        if _is_timeout(getattr(exc, "reason", None)):
            raise _timeout_error(timeout_s, provider, model) from exc
        raise ApiError(
            "LLM_UPSTREAM_ERROR",
            "无法连接模型服务，请检查网络或 Base URL 是否正确",
            502,
            {"provider": provider, "model": model},
        ) from exc
    except (TimeoutError, socket.timeout) as exc:
        raise _timeout_error(timeout_s, provider, model) from exc
    except http.client.HTTPException as exc:
        raise ApiError(
            "LLM_UPSTREAM_ERROR",
            "模型服务连接异常，请稍后重试",
            502,
            {"provider": provider, "model": model},
        ) from exc
    except OSError as exc:
        if _is_timeout(exc):
            raise _timeout_error(timeout_s, provider, model) from exc
        raise ApiError(
            "LLM_UPSTREAM_ERROR",
            "无法连接模型服务，请检查网络或 Base URL 是否正确",
            502,
            {"provider": provider, "model": model},
        ) from exc
    except ValueError as exc:
        raise ApiError(
            "LLM_UPSTREAM_ERROR",
            "模型服务地址不合法，请检查 Base URL",
            502,
            {"provider": provider, "model": model},
        ) from exc

    if isinstance(raw, (bytes, bytearray)):
        text = bytes(raw).decode("utf-8", errors="replace")
    else:
        text = str(raw)
    try:
        data = json.loads(text)
    except (TypeError, ValueError) as exc:
        raise ApiError(
            "LLM_UPSTREAM_ERROR",
            "模型服务返回了无法解析的响应，请检查 Base URL 是否为 OpenAI 兼容接口",
            502,
            {"provider": provider, "model": model},
        ) from exc
    if not isinstance(data, dict):
        raise ApiError(
            "LLM_UPSTREAM_ERROR",
            "模型服务返回结构异常（非 JSON 对象），请检查 Base URL",
            502,
            {"provider": provider, "model": model},
        )

    content = _extract_content(data)
    if content is None or not content.strip():
        raise ApiError(
            "LLM_UPSTREAM_ERROR",
            "模型服务未返回有效内容，请稍后重试或更换模型",
            502,
            {"provider": provider, "model": model},
        )
    content = content.strip()
    usage = _extract_usage(data)
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    return {
        "content": content,
        "usage": usage,
        "provider": provider,
        "model": model,
        "elapsed_ms": elapsed_ms,
        "source": source,
        "billing": billing,
    }
