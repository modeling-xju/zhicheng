"""提示词缓存命中（Prompt Cache）公共契约与工具。

设计目标：生成出的 13 条提示词对 LLM 前缀缓存（Prompt Caching）友好。

- 13 条提示词（同一项目、共享快照不变）以**逐字相同**的共享缓存前缀开头，包含：
  项目快照（13 个 Agent 共有的字段）、脱敏说明、全局强制约束、全局验收基线、全局禁止事项。
- 共享前缀只依赖“项目共享快照 + 脱敏摘要 + 版式”，不依赖 Agent、档位、提示词版本、
  生成时间、上游版本、反馈或变更状态；因此同一项目重生成、切档或迭代时前缀逐字不变，
  可复用缓存。
- 易变信息（版本号、生成时间、上下文指纹、缓存键、预算）统一放在文末“运行信息”与
  `ZC-BIND` 注释中，不污染前缀。

前缀标记格式（供执行器/网关/测试解析）：
    <!-- ZC-CACHE key=zc1:ZC-2601:0123456789 prefix_tokens=1234 hash=<16位hex> -->
    ...
    <!-- /ZC-CACHE -->
"""

from __future__ import annotations

import re

CACHE_LAYOUT = "zc-cache-v1"
CACHE_PREFIX_HEADING = "## 共享缓存前缀"
CACHE_START_PREFIX = "<!-- ZC-CACHE "
CACHE_END = "<!-- /ZC-CACHE -->"

# 13 个 Agent 共同读取、因此可以安全放进共享快照的字段（顺序即展示顺序）。
SHARED_FIELDS = (
    "name",
    "project_type",
    "course_profile",
    "description",
    "scope",
    "entities",
    "extra_requirements",
)

CACHE_START_RE = re.compile(
    r"<!-- ZC-CACHE key=([^\s]+) prefix_tokens=(\d+) hash=([0-9a-f]{8,64}) -->"
)
_CACHE_KEY_RE = re.compile(r"^zc1:[A-Za-z0-9_-]+:[0-9a-f]{8,16}$")


def cache_key(code: str, prefix_hash: str) -> str:
    """缓存键：zc1:<项目编号>:<前缀哈希前 10 位>。"""
    clean_code = re.sub(r"[^A-Za-z0-9_-]", "-", str(code or "ZC-0000")).strip("-") or "ZC-0000"
    return f"zc1:{clean_code}:{str(prefix_hash)[:10]}"


def is_cache_key(key: str) -> bool:
    return bool(key and _CACHE_KEY_RE.match(str(key)))


def _prefix_bounds(text: str) -> tuple[int, int, re.Match] | None:
    if not text:
        return None
    match = CACHE_START_RE.search(text)
    if not match:
        return None
    end = text.find(CACHE_END, match.end())
    if end < 0:
        return None
    return match.start(), end + len(CACHE_END), match


def parse_cache_prefix(text: str) -> dict | None:
    """解析提示词开头的共享缓存前缀；不存在或已损坏时返回 None。"""
    bounds = _prefix_bounds(text or "")
    if bounds is None:
        return None
    start, end, match = bounds
    prefix = text[start:end]
    try:
        prefix_tokens = int(match.group(2))
    except (TypeError, ValueError):
        return None
    return {
        "layout": CACHE_LAYOUT,
        "key": match.group(1),
        "prefix_tokens": prefix_tokens,
        "prefix_hash": match.group(3),
        "prefix_chars": len(prefix),
        "prefix": prefix,
        "at_start": start == 0,
    }


def extract_cache_prefix(text: str) -> str:
    """取出共享缓存前缀原文；没有则返回空串。"""
    info = parse_cache_prefix(text or "")
    return info["prefix"] if info else ""


def starts_with_cache_prefix(text: str) -> bool:
    """提示词是否以完整、合法的缓存前缀开头。"""
    info = parse_cache_prefix(text or "")
    return bool(info and info["at_start"])


def cache_hit_rate(cached_tokens: int | float | None, prompt_tokens: int | float | None) -> float:
    """缓存命中率 = 命中的输入 token / 总输入 token；无输入时为 0。"""
    try:
        cached = max(0.0, float(cached_tokens or 0))
        prompt = max(0.0, float(prompt_tokens or 0))
    except (TypeError, ValueError):
        return 0.0
    if prompt <= 0 or cached <= 0:
        return 0.0
    return round(min(1.0, cached / prompt), 4)


def cache_summary(
    *,
    key: str,
    prefix_hash: str,
    prefix_tokens: int,
    total_tokens: int,
    agents: int = 13,
    detail: str = "standard",
    ready: int | None = None,
    aligned: int | None = None,
    shared_fields: list[str] | tuple[str, ...] | None = None,
) -> dict:
    """项目级缓存收益摘要（供 API/UI 展示）。

    口径：
    - prefix_tokens：单条提示词开头的共享前缀 token 数；
    - generated / ready：已生成的提示词条数（prompts_ready）；
    - aligned：文首前缀与当前期望键一致、可真正复用缓存的条数（默认同 ready）；
    - prefix_share：共享前缀占当前已生成提示词 token 的比例（按 aligned 计）；
    - saved_tokens：第一条仍需完整 prefill，第 2..aligned 条可复用前缀，即 prefix*(aligned-1)；
    - saved_ratio：saved_tokens / total_tokens（占全部输入 token 的比例，上限 1）。
    """
    agents = max(1, int(agents or 1))
    total = max(0, int(total_tokens or 0))
    prefix = max(0, int(prefix_tokens or 0))
    ready_count = agents if ready is None else max(0, min(agents, int(ready)))
    aligned_count = ready_count if aligned is None else max(0, min(ready_count, int(aligned)))
    prefix_share = round(prefix * aligned_count / total, 4) if total > 0 else 0.0
    saved = prefix * max(0, aligned_count - 1)
    saved_ratio = round(min(1.0, saved / total), 4) if total > 0 else 0.0
    return {
        "layout": CACHE_LAYOUT,
        "key": key,
        "prefix_hash": prefix_hash,
        "prefix_tokens": prefix,
        "agents": agents,
        "prompts_ready": ready_count,
        "aligned": aligned_count,
        "total_tokens": total,
        "prefix_share": prefix_share,
        "saved_tokens": saved,
        "saved_ratio": saved_ratio,
        "detail": detail,
        "shared_fields": list(shared_fields or SHARED_FIELDS),
        "cacheable": bool(key and prefix > 0),
    }


__all__ = [
    "CACHE_LAYOUT",
    "CACHE_PREFIX_HEADING",
    "CACHE_START_PREFIX",
    "CACHE_END",
    "CACHE_START_RE",
    "SHARED_FIELDS",
    "cache_key",
    "is_cache_key",
    "parse_cache_prefix",
    "extract_cache_prefix",
    "starts_with_cache_prefix",
    "cache_hit_rate",
    "cache_summary",
]
