"""Shared helpers for the real-model run driven by ZC-2608 prompts.

The runner reads the generated prompt files (v6) and calls the configured
provider credential through ``app.llm.chat``. Secrets stay in memory; only
usage metadata and outputs are written to disk.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import billing, llm  # noqa: E402
from app.store import Store  # noqa: E402

KEY_DIR = ROOT / "docs" / "acceptance" / "jinfengming"
RAW_DIR = KEY_DIR / "realrun" / "raw"
PROMPT_DIR = KEY_DIR / "after" / "prompts"
PROJECT_DIR = ROOT / "generated" / "jinfengming-pingpong"

UID = "u_7519742e5ac3"
KEY_ID = "pk_d51c85633b87"

# Upstream outputs that each prompt consumes. For A04-A07 the full text is
# attached; later prompts receive compact excerpts to stay within context.
FULL_UPSTREAM = {
    "privacy": [],
    "requirements": ["privacy"],
    "evm": ["privacy", "requirements"],
    "diagrams": ["privacy", "requirements", "evm"],
    "database": ["privacy", "requirements", "diagrams"],
    "frontend": ["privacy", "requirements", "diagrams", "database"],
    "backend": ["privacy", "requirements", "diagrams", "database", "frontend"],
    "version": ["privacy", "requirements", "evm", "diagrams", "database", "frontend", "backend"],
    "logging": ["privacy", "requirements", "evm", "diagrams", "database", "frontend", "backend", "version"],
    "security": ["privacy", "requirements", "evm", "diagrams", "database", "frontend", "backend", "version", "logging"],
    "docs": ["privacy", "requirements", "evm", "diagrams", "database", "frontend", "backend", "version", "logging", "security"],
    "change": ["privacy", "requirements", "evm", "diagrams", "database", "frontend", "backend", "version", "logging", "security", "docs"],
    "feedback": ["docs", "change"],
}

FULL_KEYS = {"privacy", "requirements", "evm", "diagrams", "database", "frontend", "backend"}


def full_upstream(key: str) -> bool:
    return key in FULL_KEYS


ORDER = [
    "privacy", "requirements", "evm", "diagrams", "database", "frontend",
    "backend", "version", "logging", "security", "docs", "change", "feedback",
]
NAMES = {
    "privacy": "A01-privacy.md", "requirements": "A02-requirements.md", "evm": "A03-evm.md",
    "diagrams": "A04-diagrams.md", "database": "A05-database.md", "frontend": "A06-frontend.md",
    "backend": "A07-backend.md", "version": "A08-version.md", "logging": "A09-logging.md",
    "security": "A10-security.md", "docs": "A11-docs.md", "change": "A12-change.md",
    "feedback": "A13-feedback.md",
}


def prompt_text(key: str) -> str:
    return (PROMPT_DIR / NAMES[key]).read_text(encoding="utf-8")


def load_credential() -> dict:
    store = Store()
    return billing.get_provider_credential(store, UID, KEY_ID)


def excerpt(text: str, limit: int = 2200) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n\n…（上游长文已截断，仅保留前 {limit} 字符；完整产物见同名文件）"


def upstream_block(key: str, outputs: dict[str, str], full: bool) -> str:
    deps = FULL_UPSTREAM.get(key, [])
    if not deps:
        return ""
    parts = ["\n\n===== 上游产物（已由同一项目的上游提示词生成）====="]
    for dep in deps:
        text = outputs.get(dep, "")
        if not text:
            continue
        body = text if full else excerpt(text)
        parts.append(f"\n### {dep}\n\n{body}\n")
    return "\n".join(parts) + "\n===== 上游产物结束 =====\n"


CONTINUE_PROMPT = (
    "你上一条输出因达到长度上限被截断。请紧接着最后一个字符继续输出剩余内容，"
    "不要重复已输出的任何内容，不要重新开头或复述标题，直接续写。"
    "若剩余内容仍较长，请优先保留可执行文件、DDL、接口契约与验收所需的完整内容。"
)


def run_prompt(key: str, outputs: dict[str, str], *, full_upstream: bool, max_tokens: int, max_rounds: int = 5) -> dict:
    """Run one prompt, automatically continuing when the model hits max_tokens.

    DeepSeek's OpenAI-compatible response does not expose finish_reason through
    app.llm.chat, so we treat a completion at/above ``max_tokens - 20`` as a
    truncated round and append a continuation turn. The concatenated text and
    per-round usage are returned.
    """
    prompt = prompt_text(key)
    user = prompt + upstream_block(key, outputs, full_upstream)
    system = (
        "你是一名同时精通软件工程与项目管理的资深工程师。严格按用户给出的提示词完成任务，"
        "输出必须完整、可直接落地，不得省略关键内容，不得引用不存在的上游产物，"
        "不得用占位符代替交付物。若提示词要求输出文件/代码，请给出完整内容而不是摘要。"
    )
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    started = time.time()
    parts: list[str] = []
    rounds: list[dict] = []
    for index in range(max_rounds):
        result = None
        for attempt in range(1, 5):
            try:
                result = llm.chat(load_credential(), messages, temperature=0.25, max_tokens=max_tokens, timeout=300)
                break
            except Exception as exc:  # noqa: BLE001 - transient network/upstream retry
                print(f"    round {index + 1} attempt {attempt} failed: {type(exc).__name__}: {exc}", flush=True)
                if attempt == 4:
                    raise
                time.sleep(4 * attempt)
        assert result is not None
        content = result["content"]
        usage = result.get("usage") or {}
        parts.append(content)
        rounds.append({
            "round": index + 1,
            "elapsed_ms": result.get("elapsed_ms"),
            "usage": usage,
            "chars": len(content),
            "out": usage.get("completion_tokens"),
        })
        out = int(usage.get("completion_tokens") or 0)
        print(f"    round {index + 1}: {len(content)} chars, out={out}, cached={usage.get('cached_tokens')}", flush=True)
        if out < max_tokens - 20:
            break
        messages.append({"role": "assistant", "content": content})
        messages.append({"role": "user", "content": CONTINUE_PROMPT})
    merged = "".join(parts)
    usage_totals = {
        "prompt_tokens": sum(int((r["usage"] or {}).get("prompt_tokens") or 0) for r in rounds),
        "completion_tokens": sum(int((r["usage"] or {}).get("completion_tokens") or 0) for r in rounds),
        "total_tokens": sum(int((r["usage"] or {}).get("total_tokens") or 0) for r in rounds),
        "cached_tokens": sum(int((r["usage"] or {}).get("cached_tokens") or 0) for r in rounds),
    }
    return {
        "content": merged,
        "usage": usage_totals,
        "rounds": rounds,
        "provider": result.get("provider"),
        "model": result.get("model"),
        "source": result.get("source"),
        "elapsed_ms": sum(int(r.get("elapsed_ms") or 0) for r in rounds),
        "wall_ms": int((time.time() - started) * 1000),
        "key": key,
    }


def save_usage(usages: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(usages, ensure_ascii=False, indent=2), encoding="utf-8")
