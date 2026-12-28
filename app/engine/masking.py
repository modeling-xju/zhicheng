"""脱敏引擎：在提示词生成、变更 diff、导出之前统一屏蔽敏感信息。

设计原则：
1. 原始项目数据只留在本机 SQLite 的 projects 表中，不进入提示词、图纸、导出包；
2. 脱敏对全链路确定性执行（同一输入 → 同一输出），保证上下文指纹可复现；
3. 报告只记录“类型 / 数量 / 掩码后的示例”，不回写原文，避免二次泄漏。
"""

from __future__ import annotations

import re

from .. import registry

# 顺序很重要：先处理长结构（身份证、邮箱、凭证、姓名、学号），再处理手机号。
_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "身份证号",
        re.compile(r"(?<![0-9A-Za-z])[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?![0-9A-Za-z])"),
        "id",
    ),
    (
        "邮箱",
        re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"),
        "email",
    ),
    (
        "密钥 / 凭证",
        re.compile(r"(?i)(?<![A-Za-z0-9])(?:sk-[A-Za-z0-9_\-]{10,}|(?:api[_-]?key|app[_-]?secret|secret|token|password|passwd|pwd)\s*[:=：]\s*[\"']?[^\s，。;；\"']{4,})"),
        "secret",
    ),
    (
        "姓名",
        re.compile(r"(?:学生姓名|联系人|指导教师|指导老师|真实姓名|姓名)\s*(?:[:：]|[|｜])\s*(?:[|｜]\s*)?([\u4e00-\u9fa5]{2,4})"),
        "name",
    ),
    (
        "学号",
        re.compile(r"(?i)(?:学\s*号|student[_-]?id|stu[_-]?no)\s*(?:[:：=]\s*)?(?:[|｜]\s*)?([A-Za-z0-9]{5,})"),
        "student",
    ),
    (
        "手机号",
        re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
        "phone",
    ),
]


def _raw_from_match(kind: str, match: re.Match[str], mask_kind: str) -> str:
    """从正则命中里取出真正的敏感值（不含“联系人：”等前缀）。"""
    matched = match.group(0)
    if mask_kind in ("name", "student"):
        return match.group(1) if match.lastindex else matched
    if mask_kind == "secret" and not matched.lower().startswith("sk-"):
        for sep in (":", "：", "="):
            if sep in matched:
                return matched.partition(sep)[2].strip().strip("\"'")
    return matched


def _mask_value(matched: str, pattern_kind: str) -> str:
    if pattern_kind == "email":
        local, _, domain = matched.partition("@")
        keep = local[0] if local else "u"
        return f"{keep}***@{domain}"
    if pattern_kind == "phone":
        return f"{matched[:3]}****{matched[-4:]}"
    if pattern_kind == "id":
        return f"{matched[:3]}***********{matched[-4:]}"
    if pattern_kind == "secret":
        if matched.lower().startswith("sk-"):
            return "sk-***"
        for sep in (":", "：", "="):
            if sep in matched:
                prefix, _, _value = matched.partition(sep)
                return f"{prefix}{sep}***"
        return "***"
    if pattern_kind == "name":
        m = re.search(r"[\u4e00-\u9fa5]{2,4}$", matched or "")
        if m:
            prefix = matched[:m.start()]
            return f"{prefix}{m.group(0)[0]}**"
        return f"{(matched or '')[:1]}**"
    if pattern_kind == "student":
        m = re.search(r"[A-Za-z0-9]{5,}$", matched or "")
        if m:
            value = m.group(0)
            prefix = matched[:m.start()]
            masked = f"{value[:2]}***{value[-2:]}" if len(value) > 4 else "***"
            return f"{prefix}{masked}"
        return "***"
    return "***"


def mask_text(text: str) -> tuple[str, list[dict]]:
    """对一段文本脱敏，返回 (脱敏文本, 命中列表)。

    命中列表中的 raw 仅用于内部安全校验，不返回给前端。
    """
    if not text:
        return text, []
    findings: list[dict] = []
    result = text
    for kind, pattern, mask_kind in _PATTERNS:
        def _replace(match: re.Match[str]) -> str:
            raw = match.group(0)
            masked = _mask_value(raw, mask_kind)
            findings.append({
                "type": kind,
                "raw": _raw_from_match(kind, match, mask_kind),
                "masked": masked,
            })
            return masked

        result = pattern.sub(_replace, result)
    return result, findings


def extract_sensitive_values(text: str) -> list[str]:
    """提取文本中的原始敏感值（用于校验提示词没有把原文带出去）。"""
    if not text:
        return []
    values: list[str] = []
    for kind, pattern, mask_kind in _PATTERNS:
        for match in pattern.finditer(text):
            raw = _raw_from_match(kind, match, mask_kind)
            if len(raw) >= 3:
                values.append(raw)
    return sorted(set(values), key=len, reverse=True)


def mask_project(project: dict) -> tuple[dict, dict]:
    """返回脱敏后的项目副本 + 脱敏报告。数字、ID、选项码保持不变。"""
    safe = dict(project)
    report_items: list[dict] = []
    fields: list[dict] = []
    type_counter: dict[str, int] = {}

    for field in registry.PROJECT_META_FIELDS:
        value = project.get(field)
        if not isinstance(value, str) or not value:
            continue
        masked, findings = mask_text(value)
        if not findings:
            continue
        safe[field] = masked
        field_types: dict[str, int] = {}
        previews: list[str] = []
        for finding in findings:
            type_counter[finding["type"]] = type_counter.get(finding["type"], 0) + 1
            field_types[finding["type"]] = field_types.get(finding["type"], 0) + 1
            if finding["masked"] not in previews:
                previews.append(finding["masked"])
        fields.append({
            "field": field,
            "label": registry.FIELD_LABELS.get(field, field),
            "count": len(findings),
            "types": field_types,
            "previews": previews[:6],
        })
        for finding in findings:
            report_items.append({
                "field": field,
                "label": registry.FIELD_LABELS.get(field, field),
                "type": finding["type"],
                "masked": finding["masked"],
            })

    report = {
        "count": sum(type_counter.values()),
        "types": type_counter,
        "fields": fields,
        "items": report_items[:40],
        "has_sensitive": bool(report_items),
    }
    return safe, report


def raw_sensitive_values(project: dict) -> list[str]:
    """项目原始文本中的全部敏感值，用于校验提示词未泄漏原文。"""
    values: list[str] = []
    for field in registry.PROJECT_META_FIELDS:
        value = project.get(field)
        if isinstance(value, str):
            values.extend(extract_sensitive_values(value))
    return sorted(set(values), key=len, reverse=True)


def mask_any(value):
    """递归脱敏任意结构（用于变更通知、导出等）。"""
    if isinstance(value, str):
        return mask_text(value)[0]
    if isinstance(value, list):
        return [mask_any(item) for item in value]
    if isinstance(value, dict):
        return {key: mask_any(item) for key, item in value.items()}
    return value
