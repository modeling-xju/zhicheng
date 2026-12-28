"""文档导入：文本抽取 + 本地规则字段分析（不访问 store / 网络 / 模型）。

对外契约（docs/API-V3.md §2、§7）：
- ``extract_text(filename, raw) -> {text, format, warnings}``
- ``analyze(filename, raw) -> {filename, format, stats, fields, detected, missing, warnings, summary}``

支持的格式：.txt / .md / .markdown / .csv / .tsv（UTF-8 / UTF-8-SIG / GB18030 兜底）、
.docx（标准库 zipfile + ElementTree 解析 word/document.xml）、
.doc（旧版 Word 97-2003 二进制；纯标准库 ``app.legacy_doc`` 解析 OLE/片段表）、
.pdf（pypdf）。
导入时按文件魔数嗅探真实格式：扩展名与内容不符时（例如把 .doc 改名为 .docx，
或把 .docx 命名为 .doc）仍能正确解析并给出 warning。
原始文件上限 2 MB（``FILE_TOO_LARGE`` 413）；解析失败/损坏抛 ``INTAKE_FAILED``（422）；
不支持的扩展名/缺少 pypdf/加密文档/非 Word OLE 抛 ``UNSUPPORTED_FORMAT``（422）。
"""

from __future__ import annotations

import io
import math
import re
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from . import errors, legacy_doc, registry, secure
from .engine import masking as masking_engine

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

MAX_BYTES = 2 * 1024 * 1024
MAX_CHARS = 60_000
MAX_PDF_PAGES = 200
MAX_DOCX_XML_BYTES = 24 * 1024 * 1024

_TEXT_FORMATS = {
    ".txt": "txt",
    ".md": "md",
    ".markdown": "md",
    ".csv": "csv",
    ".tsv": "tsv",
}
SUPPORTED_EXTENSIONS = (".txt", ".md", ".csv", ".tsv", ".docx", ".doc", ".pdf")

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

# 文本字段长度上限（与 app/services.py 的 TEXT_LIMITS 保持一致）
_TEXT_LIMITS: dict[str, int] = {
    "name": 60,
    "target_users": 300,
    "scope": 500,
    "entities": 300,
    "compliance": 500,
    "description": 3000,
    "raw_notes": 2000,
    "extra_requirements": 800,
}
_TEXT_LIMIT_DEFAULT = 300

# 扩展事实键（写入 fields 与 raw_notes / extra_requirements，均为可选）
_FACT_KEYS = (
    "constraints",
    "acceptance_criteria",
    "risks",
    "sensitive_fields",
    "external_dependencies",
    "milestones",
    "deliverables",
)
_FACT_LABELS = {
    "constraints": "关键约束",
    "acceptance_criteria": "验收标准",
    "risks": "风险",
    "sensitive_fields": "数据敏感字段",
    "external_dependencies": "外部依赖",
    "milestones": "里程碑",
    "deliverables": "交付物",
}
_FACT_LIMITS = {
    "constraints": 600,
    "acceptance_criteria": 600,
    "risks": 600,
    "sensitive_fields": 400,
    "external_dependencies": 500,
    "milestones": 600,
    "deliverables": 600,
}

# 必填字段（与 app/services.py 的 REQUIRED_FIELDS 一致：22 字段去掉 2 个可选字段）
_OPTIONAL_FIELDS = {"raw_notes", "extra_requirements"}
_REQUIRED_FIELDS = [f for f in registry.PROJECT_META_FIELDS if f not in _OPTIONAL_FIELDS]

# registry 枚举字段的展示名（用于 detected.display / tech_stack 别名）
_ENUM_DISPLAY: dict[str, dict[str, str]] = {}
for _field, _options in (
    ("project_type", registry.PROJECT_TYPES),
    ("course_profile", registry.COURSE_PROFILES),
    ("frontend_stack", registry.FRONTEND_STACKS),
    ("backend_stack", registry.BACKEND_STACKS),
    ("database", registry.DATABASES),
    ("diagram_tool", registry.DIAGRAM_TOOLS),
    ("deployment", registry.DEPLOYMENTS),
    ("sensitivity_level", registry.SENSITIVITY_LEVELS),
):
    _ENUM_DISPLAY[_field] = {item["value"]: item["label"] for item in _options}

# 技术栈别名的短标签
_STACK_SHORT: dict[str, dict[str, str]] = {
    "frontend_stack": {"vue3": "Vue 3", "react": "React 18", "uni": "uni-app", "vanilla": "原生 HTML/CSS/JS"},
    "backend_stack": {"stdlib": "Python 标准库", "fastapi": "FastAPI", "spring": "Spring Boot 3", "express": "Express", "flask": "Flask"},
    "database": {"postgres": "PostgreSQL", "mysql": "MySQL", "sqlite": "SQLite"},
    "deployment": {"local": "本地单机进程", "docker": "Docker Compose", "server": "Linux + systemd", "cloud": "云服务器", "serverless": "Serverless"},
    "diagram_tool": {"both": "Mermaid + Draw.io", "mermaid": "Mermaid", "drawio": "Draw.io"},
}
_DEFAULT_STACK = {
    "frontend_stack": "vue3",
    "backend_stack": "fastapi",
    "database": "postgres",
    "deployment": "docker",
}
_DEFAULT_STACK_WARNING = (
    "未找到技术栈，已默认使用示例栈（Vue 3 + FastAPI + PostgreSQL + Docker Compose），请核对"
)


# ---------------------------------------------------------------------------
# 通用文本工具
# ---------------------------------------------------------------------------

def _fmt_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.2f} MB"
    if size >= 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size} B"


def _strip_md(text: str) -> str:
    """去掉 Markdown 行内代码/加粗标记，保留正文与掩码星号。

    旧实现用 ``[*_`]+`` 会把 ``138****8000``、``li***@example.edu.cn`` 的掩码
    星号一并剥掉，导致脱敏值在入库前被还原；这里只移除成对加粗/行内代码，
    不碰夹在数字或字母之间的掩码星号。
    """
    s = text or ""
    # 先保护夹在字母/数字/邮箱之间的掩码星号（138****8000、2023***063、lin***@…），
    # 否则 ``**…**`` 的加粗正则会跨过字段把两组掩码当成一对加粗标记吃掉。
    masks: list[str] = []

    def _protect(match: re.Match[str]) -> str:
        masks.append(match.group(0))
        return f"\x00{len(masks) - 1}\x00"

    s = re.sub(r"(?<=[0-9A-Za-z])\*{2,}(?=[0-9A-Za-z@])", _protect, s)
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"__(.+?)__", r"\1", s)
    s = re.sub(r"`([^`\n]+)`", r"\1", s)
    for index, token in enumerate(masks):
        s = s.replace(f"\x00{index}\x00", token)
    return s


def _one_line(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _strip_bullet(line: str) -> str:
    s = (line or "").strip()
    s = re.sub(r"^[-*•·●○◆◇▪▫–—]+\s*", "", s)
    s = re.sub(r"^\[[ xX✓]\]\s*", "", s)
    s = re.sub(r"^\d{1,2}[、.．)）]\s*", "", s)
    s = re.sub(r"^[（(]\d{1,2}[）)]\s*", "", s)
    s = re.sub(r"^[①-⑳]\s*", "", s)
    s = re.sub(r"^[一二三四五六七八九十]+[、.．]\s*", "", s)
    return s.strip()


def _strip_wrapping(text: str) -> str:
    s = (text or "").strip()
    pairs = [("《", "》"), ("「", "」"), ("『", "』"), ("“", "”"), ('"', '"'), ("'", "'"), ("【", "】")]
    changed = True
    while changed and len(s) >= 2:
        changed = False
        for left, right in pairs:
            if s.startswith(left) and s.endswith(right) and len(s) > 2:
                s = s[len(left): -len(right)].strip()
                changed = True
                break
    return s


def _trim_punct(text: str) -> str:
    s = (text or "").strip()
    s = s.rstrip("。；;，,、：: \t")
    return s.strip()


def _sentence_like(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    if re.search(r"[。；;，,！!？?]", t):
        return True
    if "：" in t or ":" in t:
        return True
    return len(t) > 32


def _clip(text: str, limit: int) -> tuple[str, bool]:
    """截断到 limit 字；返回 (文本, 是否截断)。"""
    s = (text or "").strip()
    if len(s) <= limit:
        return s, False
    if limit <= 1:
        return s[:limit], True
    return s[: limit - 1].rstrip() + "…", True


def _sentences(text: str, *, limit_len: int = 300) -> list[str]:
    """按中文句末标点/换行切句，去掉列表符号与强调标记。"""
    parts = re.split(r"(?<=[。；;！!？?\n])", text or "")
    out: list[str] = []
    for part in parts:
        raw = part.strip()
        if not raw:
            continue
        raw = _strip_bullet(raw)
        raw = _strip_md(raw)
        for line in raw.split("\n"):
            s = _trim_punct(line.strip())
            if 3 <= len(s) <= limit_len:
                out.append(s)
    return out


def _dedup(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        key = item.strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(item.strip())
    return out


# ---------------------------------------------------------------------------
# 文本抽取：解码 / DOCX / PDF
# ---------------------------------------------------------------------------

def _decode_text(raw: bytes) -> tuple[str, list[str]]:
    """按 UTF-8（含 BOM）→ GB18030 → UTF-8 容错 的顺序解码纯文本。"""
    warnings: list[str] = []
    if not raw:
        return "", warnings
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        try:
            return raw.decode("utf-16"), warnings
        except UnicodeDecodeError:
            pass
    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            return raw.decode("utf-8-sig"), warnings
        except UnicodeDecodeError:
            pass
    try:
        return raw.decode("utf-8"), warnings
    except UnicodeDecodeError:
        pass
    try:
        text = raw.decode("gb18030")
        warnings.append("未检测到 UTF-8 编码，已按 GB18030/GBK 解码文本")
        return text, warnings
    except UnicodeDecodeError:
        pass
    warnings.append("文本包含无法识别的字节，已按 UTF-8 容错解码（部分字符可能显示为 �）")
    return raw.decode("utf-8", errors="replace"), warnings


def _docx_paragraph_text(p: ET.Element) -> str:
    parts: list[str] = []
    for el in p.iter():
        tag = el.tag
        if tag == _W + "t":
            parts.append(el.text or "")
        elif tag == _W + "tab":
            parts.append("\t")
        elif tag in (_W + "br", _W + "cr"):
            parts.append("\n")
        elif tag == _W + "noBreakHyphen":
            parts.append("-")
    return "".join(parts)


def _docx_heading_level(p: ET.Element) -> int:
    ppr = p.find(_W + "pPr")
    if ppr is None:
        return 0
    style = ppr.find(_W + "pStyle")
    if style is not None:
        val = (style.get(_W + "val") or "").strip()
        low = val.lower().replace(" ", "").replace("-", "").replace("_", "")
        if low in ("title", "title1", "标题"):
            return 1
        m = re.match(r"^(?:heading|标题|h)(\d)$", low)
        if m:
            return min(int(m.group(1)), 6)
        if val.isdigit() and 1 <= int(val) <= 6:
            return int(val)
    outline = ppr.find(_W + "outlineLvl")
    if outline is not None:
        val = (outline.get(_W + "val") or "").strip()
        if val.isdigit() and 0 <= int(val) <= 5:
            return int(val) + 1
    return 0


def _docx_table_lines(tbl: ET.Element) -> list[str]:
    lines: list[str] = []
    for tr in tbl.findall(_W + "tr"):
        cells: list[str] = []
        for tc in tr.findall(_W + "tc"):
            parts: list[str] = []
            for p in tc.findall(_W + "p"):
                t = _docx_paragraph_text(p).strip()
                if t:
                    parts.append(t)
            for nested in tc.findall(_W + "tbl"):
                parts.extend(_docx_table_lines(nested))
            cells.append(" ".join(parts).strip())
        if any(cells):
            lines.append(" | ".join(cells).strip())
    return lines


def _docx_blocks(el: ET.Element, out: list[str]) -> None:
    for child in el:
        tag = child.tag
        if tag == _W + "p":
            text = _docx_paragraph_text(child).strip()
            level = _docx_heading_level(child)
            if text:
                out.append(("#" * level + " " + text) if level else text)
            else:
                out.append("")
        elif tag == _W + "tbl":
            out.extend(_docx_table_lines(child))
        elif tag == _W + "sdt":
            content = child.find(_W + "sdtContent")
            if content is not None:
                _docx_blocks(content, out)
        elif tag in (_W + "sdtContent", _W + "customXml", _W + "smartTag"):
            _docx_blocks(child, out)


def _extract_docx(raw: bytes) -> tuple[str, list[str]]:
    warnings: list[str] = []
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise errors.ApiError(
            "INTAKE_FAILED",
            "无法解析 .docx：文件不是有效的 Word 文档（ZIP 结构损坏）",
            422,
            {"format": "docx"},
        )
    try:
        with zf:
            names = set(zf.namelist())
            if "word/document.xml" not in names:
                raise errors.ApiError(
                    "INTAKE_FAILED",
                    "无法解析 .docx：缺少 word/document.xml（文件可能不是 Word 文档、已加密或已损坏）",
                    422,
                    {"format": "docx"},
                )
            info = zf.getinfo("word/document.xml")
            if info.file_size > MAX_DOCX_XML_BYTES:
                raise errors.ApiError(
                    "INTAKE_FAILED",
                    "无法解析 .docx：文档正文过大（解压后超过 24 MB）",
                    422,
                    {"format": "docx"},
                )
            try:
                xml_bytes = zf.read("word/document.xml")
            except Exception as exc:  # 损坏的压缩条目
                raise errors.ApiError(
                    "INTAKE_FAILED", f"无法解析 .docx：读取正文失败（{type(exc).__name__}）", 422, {"format": "docx"}
                )
    except errors.ApiError:
        raise
    except Exception as exc:
        raise errors.ApiError(
            "INTAKE_FAILED", f"无法解析 .docx：{type(exc).__name__}", 422, {"format": "docx"}
        )
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        raise errors.ApiError(
            "INTAKE_FAILED", "无法解析 .docx：word/document.xml 内容损坏", 422, {"format": "docx"}
        )
    body = root.find(_W + "body")
    if body is None:
        body = root
    lines: list[str] = []
    try:
        _docx_blocks(body, lines)
    except Exception as exc:
        raise errors.ApiError(
            "INTAKE_FAILED", f"无法解析 .docx：正文结构异常（{type(exc).__name__}）", 422, {"format": "docx"}
        )
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text).strip("\n")
    if not text.strip():
        warnings.append("文档未包含可提取的文本（可能为空文档或仅含图片）")
    return text, warnings


def _extract_pdf(raw: bytes) -> tuple[str, list[str]]:
    warnings: list[str] = []
    try:
        from pypdf import PdfReader  # type: ignore
    except Exception:
        raise errors.ApiError(
            "UNSUPPORTED_FORMAT",
            "当前环境未安装 pypdf，无法解析 PDF；可安装 pypdf（pip install pypdf）或改用 DOCX/TXT/MD",
            422,
            {"format": "pdf", "hint": "pip install pypdf"},
        )
    try:
        reader = PdfReader(io.BytesIO(raw))
    except Exception as exc:
        raise errors.ApiError(
            "INTAKE_FAILED", f"无法解析 PDF 文件（文件损坏或格式异常：{type(exc).__name__}）", 422, {"format": "pdf"}
        )
    try:
        if getattr(reader, "is_encrypted", False):
            try:
                reader.decrypt("")
            except Exception:
                reader.decrypt("")
            if getattr(reader, "is_encrypted", False):
                raise errors.ApiError(
                    "INTAKE_FAILED", "PDF 已加密，无法提取文本；请去除密码保护后重试", 422, {"format": "pdf"}
                )
    except errors.ApiError:
        raise
    except Exception:
        raise errors.ApiError("INTAKE_FAILED", "PDF 已加密或受保护，无法提取文本", 422, {"format": "pdf"})
    try:
        page_count = len(reader.pages)
    except Exception as exc:
        raise errors.ApiError(
            "INTAKE_FAILED", f"无法解析 PDF 页面（{type(exc).__name__}）", 422, {"format": "pdf"}
        )
    if page_count > MAX_PDF_PAGES:
        warnings.append(f"PDF 共 {page_count} 页，仅提取前 {MAX_PDF_PAGES} 页文本")
    pages: list[str] = []
    failed = 0
    for index in range(min(page_count, MAX_PDF_PAGES)):
        try:
            page_text = reader.pages[index].extract_text() or ""
        except Exception:
            failed += 1
            page_text = ""
        pages.append(page_text.strip())
    if failed:
        warnings.append(f"PDF 中有 {failed} 页文本提取失败，已跳过")
    text = "\n\n".join(p for p in pages if p)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        warnings.append("PDF 未提取到文本（可能是扫描版/图片型 PDF），请改用可复制文本的文档或手动填写")
    return text, warnings


def _extract_legacy_doc(raw: bytes, safe: str) -> tuple[str, list[str]]:
    """解析旧版 Word（.doc / OLE 复合文档），把底层错误映射成 API 错误。"""
    try:
        return legacy_doc.extract_doc_text(raw)
    except legacy_doc.LegacyDocError as exc:
        raise errors.ApiError(
            exc.code,
            f"无法解析 .doc：{exc.message}",
            422,
            {"filename": safe, "format": "doc"},
        ) from exc


def extract_text(filename: str, raw: bytes) -> dict[str, Any]:
    """抽取文档纯文本（不写库、不联网）。

    - 原始字节 ≤ 2 MB，否则 ``FILE_TOO_LARGE``（413）；
    - 文本统一截断到 60000 字符（会给出 warning）；
    - 文件名只取 basename（``secure.safe_filename``），防止路径穿越；
    - 按魔数识别真实格式：OLE 旧版 .doc / ZIP .docx / RTF / 纯文本；
      扩展名与内容不符时按真实格式解析并附 warning；
    - 返回 ``{text, format, warnings}``。
    """
    safe = secure.safe_filename(filename or "upload.bin")
    if not isinstance(raw, (bytes, bytearray, memoryview)):
        raise errors.ApiError(
            "INTAKE_FAILED", "文件内容无效：应为原始字节（base64 解码后的 bytes）", 422
        )
    raw = bytes(raw)
    if len(raw) > MAX_BYTES:
        raise errors.ApiError(
            "FILE_TOO_LARGE",
            f"文件过大（{_fmt_size(len(raw))}），最大支持 {MAX_BYTES // (1024 * 1024)} MB",
            413,
            {"max_bytes": MAX_BYTES, "size": len(raw), "filename": safe},
        )
    ext = Path(safe).suffix.lower()
    warnings: list[str] = []
    is_ole = legacy_doc.is_ole(raw)
    is_zip = legacy_doc.is_zip(raw)
    is_rtf = raw.lstrip()[:5].lower() == b"{\\rtf"
    if ext in _TEXT_FORMATS:
        fmt = _TEXT_FORMATS[ext]
        text, dec_warnings = _decode_text(raw)
        warnings.extend(dec_warnings)
    elif ext == ".docx":
        if is_ole:
            fmt = "doc"
            warnings.append(
                "检测到该 .docx 实际是旧版 Word 97-2003（.doc）格式，已按 .doc 解析；"
                "建议用 Word 另存为标准 .docx，以保留完整版式"
            )
            text, legacy_warnings = _extract_legacy_doc(raw, safe)
            warnings.extend(legacy_warnings)
        elif is_rtf:
            raise errors.ApiError(
                "UNSUPPORTED_FORMAT",
                "无法解析 .docx：文件实际为 RTF（.rtf）格式，暂不支持；请另存为标准 .docx 或 .txt 后重试",
                422,
                {"filename": safe, "format": "rtf"},
            )
        else:
            fmt = "docx"
            text, docx_warnings = _extract_docx(raw)
            warnings.extend(docx_warnings)
    elif ext == ".doc":
        if is_zip:
            fmt = "docx"
            warnings.append(
                "检测到该 .doc 实际是 Word 2007+（.docx / ZIP）格式，已按 .docx 解析；"
                "建议把扩展名改为 .docx，避免其他工具误判"
            )
            text, docx_warnings = _extract_docx(raw)
            warnings.extend(docx_warnings)
        elif is_ole:
            fmt = "doc"
            text, legacy_warnings = _extract_legacy_doc(raw, safe)
            warnings.extend(legacy_warnings)
        elif is_rtf:
            raise errors.ApiError(
                "UNSUPPORTED_FORMAT",
                "无法解析 .doc：文件实际为 RTF（.rtf）格式，暂不支持；请另存为标准 .docx 或 .txt 后重试",
                422,
                {"filename": safe, "format": "rtf"},
            )
        else:
            raise errors.ApiError(
                "INTAKE_FAILED",
                "无法解析 .doc：文件既不是 Word 97-2003 二进制文档（OLE），也不是 Word 2007+ 的 .docx（ZIP）；"
                "请用 Word/WPS 另存为标准 .docx 或 .txt 后重试",
                422,
                {"filename": safe, "format": "doc"},
            )
    elif ext == ".pdf":
        fmt = "pdf"
        text, pdf_warnings = _extract_pdf(raw)
        warnings.extend(pdf_warnings)
    else:
        raise errors.ApiError(
            "UNSUPPORTED_FORMAT",
            f"不支持的文档格式：{ext or '无扩展名'}；支持 {' / '.join(SUPPORTED_EXTENSIONS)}",
            422,
            {"filename": safe, "extension": ext, "supported": list(SUPPORTED_EXTENSIONS)},
        )

    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(line.rstrip() for line in text.split("\n")).strip("\n")
    if len(text) > MAX_CHARS:
        warnings.append(
            f"文本较长（{len(text)} 字符），已截断为前 {MAX_CHARS} 字符；可能丢失文末信息"
        )
        text = text[:MAX_CHARS]
    text = text.strip()
    if not text and not any("未包含可提取" in w or "未提取到文本" in w for w in warnings):
        warnings.append("未提取到任何文本内容（文档为空、仅含图片或为扫描版）")
    return {"text": text, "format": fmt, "warnings": warnings}


# ---------------------------------------------------------------------------
# 字段标签与章节识别
# ---------------------------------------------------------------------------

# 行内字段标签 → 内部键（与 registry 字段 + 扩展事实键对应）
_RAW_LABELS: dict[str, str] = {
    # 项目名称
    "项目名称": "name", "项目名": "name", "项目标题": "name", "课题名称": "name",
    "系统名称": "name", "作品名称": "name", "项目全称": "name", "题目": "name",
    "论文题目": "name", "毕业论文题目": "name", "毕业设计题目": "name", "设计题目": "name",
    "课题题目": "name", "论文名称": "name", "毕业设计名称": "name", "项目课题": "name",
    "课题名": "name", "毕业设计（论文）题目": "name", "毕业设计(论文)题目": "name",
    # 一句话简介
    "一句话简介": "tagline", "一句话介绍": "tagline", "一句话描述": "tagline",
    "项目定位": "tagline", "标语": "tagline", "slogan": "tagline", "副标题": "tagline",
    "项目口号": "tagline", "一句话": "tagline",
    # 项目类型
    "项目类型": "project_type", "项目类别": "project_type", "项目性质": "project_type",
    "课题类型": "project_type", "类型": "project_type",
    # 课程 / 标准档位
    "课程/标准档位": "course_profile", "课程与标准档位": "course_profile",
    "课程档位": "course_profile", "标准档位": "course_profile", "课程类型": "course_profile",
    "课程方向": "course_profile", "课程名称": "course_profile", "适用课程": "course_profile",
    "对应课程": "course_profile", "任务书类型": "course_profile", "档位": "course_profile",
    "课程/标准": "course_profile",
    # 背景 / 目标
    "项目背景与目标": "description", "项目背景": "description", "背景与目标": "description",
    "项目简介": "description", "项目概述": "description", "项目介绍": "description",
    "项目描述": "description", "项目摘要": "description", "摘要": "description",
    "概述": "description", "简介": "description", "背景": "description",
    "建设背景": "description", "项目背景及目标": "description",
    "项目背景与建设目标": "description", "项目概况": "description",
    "项目目标": "goal", "建设目标": "goal", "目标": "goal", "项目目的": "goal",
    "建设目的": "goal", "项目愿景": "goal", "目标与意义": "goal",
    # 用户 / 干系人
    "目标用户": "target_users", "用户角色": "target_users", "用户群体": "target_users",
    "目标用户与干系人": "target_users", "用户与干系人": "target_users", "干系人": "target_users",
    "主要用户": "target_users", "使用对象": "target_users", "用户对象": "target_users",
    "面向对象": "target_users", "服务对象": "target_users", "用户画像": "target_users",
    "用户": "target_users", "用户分析": "target_users", "受益对象": "target_users",
    # 核心范围 / 模块
    "核心范围": "scope", "核心范围/模块": "scope", "核心范围与模块": "scope",
    "功能模块": "scope", "核心功能": "scope", "主要功能": "scope", "功能清单": "scope",
    "系统功能": "scope", "功能范围": "scope", "项目范围": "scope", "建设内容": "scope",
    "模块": "scope", "功能": "scope", "功能需求": "scope", "范围": "scope",
    "工作范围": "scope", "核心模块": "scope", "系统模块": "scope", "业务功能": "scope",
    "功能列表": "scope", "模块清单": "scope",
    # 业务实体
    "核心业务实体": "entities", "业务实体": "entities", "核心实体": "entities",
    "数据实体": "entities", "实体": "entities", "数据对象": "entities",
    "领域对象": "entities", "实体清单": "entities", "核心数据实体": "entities",
    "核心对象": "entities", "业务对象": "entities",
    # 技术栈
    "前端技术栈": "frontend_stack", "前端栈": "frontend_stack", "前端": "frontend_stack",
    "前端技术": "frontend_stack", "前端框架": "frontend_stack", "前端选型": "frontend_stack",
    "后端技术栈": "backend_stack", "后端栈": "backend_stack", "后端": "backend_stack",
    "后端技术": "backend_stack", "后端框架": "backend_stack", "后端选型": "backend_stack",
    "服务端": "backend_stack", "服务端技术栈": "backend_stack", "服务端技术": "backend_stack",
    "数据库": "database", "数据库选型": "database", "数据库技术": "database",
    "数据存储": "database", "存储": "database", "数据库系统": "database",
    "绘图工具": "diagram_tool", "图表工具": "diagram_tool", "画图工具": "diagram_tool",
    "建模工具": "diagram_tool", "图形工具": "diagram_tool", "绘图": "diagram_tool",
    "绘图与建模": "diagram_tool", "制图工具": "diagram_tool",
    "部署方式": "deployment", "部署": "deployment", "部署方案": "deployment",
    "运维部署": "deployment", "运行环境": "deployment", "部署环境": "deployment",
    "部署工具": "deployment", "上线方式": "deployment", "发布方式": "deployment",
    # 团队 / 周数 / 进度 / 成本
    "团队人数": "team_size", "团队规模": "team_size", "团队": "team_size",
    "人数": "team_size", "成员数": "team_size", "小组人数": "team_size",
    "项目人数": "team_size", "组员人数": "team_size", "小组成员": "team_size",
    "计划周数": "planned_weeks", "项目周期": "planned_weeks", "周期": "planned_weeks",
    "工期": "planned_weeks", "计划工期": "planned_weeks", "开发周期": "planned_weeks",
    "项目时长": "planned_weeks", "持续时间": "planned_weeks", "计划周期": "planned_weeks",
    "项目总周期": "planned_weeks", "时长": "planned_weeks", "总工期": "planned_weeks",
    "当前周": "elapsed_weeks", "当前周数": "elapsed_weeks", "当前第几周": "elapsed_weeks",
    "当前进度周": "elapsed_weeks", "已进行周数": "elapsed_weeks", "已进行": "elapsed_weeks",
    "项目当前周": "elapsed_weeks", "现在第几周": "elapsed_weeks", "当前阶段周": "elapsed_weeks",
    "当前完成度": "percent_complete", "完成度": "percent_complete",
    "完成百分比": "percent_complete", "进度百分比": "percent_complete",
    "当前进度": "percent_complete", "进度": "percent_complete",
    "完成情况": "percent_complete", "当前完成比例": "percent_complete",
    "完成比例": "percent_complete", "当前完成": "percent_complete",
    "预算": "budget", "项目预算": "budget", "总预算": "budget", "预算总额": "budget",
    "预算金额": "budget", "经费": "budget", "经费预算": "budget", "BAC": "budget",
    "成本预算": "budget", "项目经费": "budget", "项目总预算": "budget",
    "实际成本": "actual_cost", "实际支出": "actual_cost", "已花费": "actual_cost",
    "已支出": "actual_cost", "实际花费": "actual_cost", "AC": "actual_cost",
    "累计成本": "actual_cost", "已投入": "actual_cost", "已用成本": "actual_cost",
    "已投入成本": "actual_cost", "当前成本": "actual_cost", "已发生成本": "actual_cost",
    # 合规 / 敏感级别
    "合规要求": "compliance", "合规": "compliance", "合规与安全": "compliance",
    "法规要求": "compliance", "数据合规": "compliance", "隐私合规": "compliance",
    "安全合规": "compliance", "等保要求": "compliance", "合规与隐私": "compliance",
    "数据安全要求": "compliance", "隐私与合规": "compliance", "安全与合规": "compliance",
    "敏感级别": "sensitivity_level", "数据敏感级别": "sensitivity_level",
    "敏感等级": "sensitivity_level", "数据敏感度": "sensitivity_level",
    "敏感度": "sensitivity_level", "脱敏级别": "sensitivity_level",
    "数据敏感级别": "sensitivity_level", "敏感数据级别": "sensitivity_level",
    "数据敏感": "sensitivity_level", "敏感程度": "sensitivity_level",
    "数据分级": "sensitivity_level",
    # 备注 / 额外要求
    "补充信息": "raw_notes", "备注": "raw_notes", "补充说明": "raw_notes",
    "其他说明": "raw_notes", "其他备注": "raw_notes", "项目备注": "raw_notes",
    "额外要求": "extra_requirements", "其他要求": "extra_requirements",
    "加分项": "extra_requirements", "附加要求": "extra_requirements",
    "特别要求": "extra_requirements", "扩展要求": "extra_requirements",
    "创新点": "extra_requirements", "亮点": "extra_requirements",
    "扩展需求": "extra_requirements", "附加需求": "extra_requirements",
    "其他需求": "extra_requirements",
    # 扩展事实
    "关键约束": "constraints", "约束条件": "constraints", "项目约束": "constraints",
    "约束": "constraints", "限制条件": "constraints", "边界条件": "constraints",
    "限制": "constraints", "关键限制": "constraints", "技术约束": "constraints",
    "前提条件": "constraints", "假设条件": "constraints",
    "验收标准": "acceptance_criteria", "验收条件": "acceptance_criteria",
    "验收要求": "acceptance_criteria", "验收": "acceptance_criteria",
    "考核标准": "acceptance_criteria", "评分标准": "acceptance_criteria",
    "评分点": "acceptance_criteria", "评审标准": "acceptance_criteria",
    "交付标准": "acceptance_criteria", "评价标准": "acceptance_criteria",
    "风险": "risks", "风险分析": "risks", "项目风险": "risks", "风险评估": "risks",
    "风险与应对": "risks", "风险点": "risks", "潜在风险": "risks",
    "风险与挑战": "risks", "难点": "risks", "主要风险": "risks",
    "数据敏感字段": "sensitive_fields", "敏感字段": "sensitive_fields",
    "敏感数据": "sensitive_fields", "敏感信息": "sensitive_fields",
    "脱敏字段": "sensitive_fields", "隐私字段": "sensitive_fields",
    "敏感信息字段": "sensitive_fields", "隐私数据": "sensitive_fields",
    "涉及敏感信息": "sensitive_fields", "需脱敏字段": "sensitive_fields",
    "外部依赖": "external_dependencies", "外部服务": "external_dependencies",
    "第三方服务": "external_dependencies", "第三方依赖": "external_dependencies",
    "外部接口": "external_dependencies", "第三方接口": "external_dependencies",
    "外部系统": "external_dependencies", "第三方": "external_dependencies",
    "依赖服务": "external_dependencies", "外部资源": "external_dependencies",
    "外部依赖服务": "external_dependencies",
    "里程碑": "milestones", "阶段计划": "milestones", "进度计划": "milestones",
    "项目计划": "milestones", "时间计划": "milestones", "实施计划": "milestones",
    "进度安排": "milestones", "开发计划": "milestones", "时间安排": "milestones",
    "里程碑计划": "milestones", "阶段安排": "milestones", "项目进度": "milestones",
    "阶段划分": "milestones", "项目排期": "milestones",
    "交付物": "deliverables", "交付清单": "deliverables", "交付成果": "deliverables",
    "交付内容": "deliverables", "产出物": "deliverables", "成果清单": "deliverables",
    "提交物": "deliverables", "输出物": "deliverables", "最终交付": "deliverables",
    "交付": "deliverables", "成果": "deliverables", "产出": "deliverables",
    "提交内容": "deliverables", "提交材料": "deliverables", "交付材料": "deliverables",
}


def _norm_label(raw: str) -> str:
    s = _strip_md(raw or "").strip()
    s = s.replace("／", "/").replace("：", "").replace(":", "")
    s = s.strip(" \t-—–·、.。")
    return s


def _compact_label(raw: str) -> str:
    """标签紧致形式：去空格、斜杠、顿号与常见连接词，便于「目标用户/干系人」类写法匹配。"""
    s = _norm_label(raw or "").lower()
    s = re.sub(r"[\s/\\、，,]+", "", s)
    s = re.sub(r"(?:与|和|及|以及)", "", s)
    return s


def _build_label_map() -> dict[str, str]:
    mapping: dict[str, str] = {}
    for key, value in _RAW_LABELS.items():
        plain = _norm_label(key)
        mapping[plain] = value
        mapping[plain.lower()] = value
        mapping[_compact_label(key)] = value
    return mapping


_LABELS = _build_label_map()

# 「预算 BAC（元）」「实际成本 AC（元）」这类带单位/缩写后缀的标签。
_LABEL_UNIT_SUFFIX_RE = re.compile(r"[（(][^）)]*[）)]")
_LABEL_ABBR_SUFFIX_RE = re.compile(
    r"\s*(?:BAC|AC|EV|PV|SV|CV|CPI|SPI|EAC|ETC|VAC|TCPI)\s*$", re.I
)
_LABEL_UNIT_WORD_RE = re.compile(r"\s*(?:万元|千元|元|块|人|周|天|月|年|%|％)\s*$")


def _label_candidates(raw: str) -> list[str]:
    s = _strip_md(raw or "").strip()
    base = _LABEL_UNIT_SUFFIX_RE.sub("", s).strip()
    base = _LABEL_ABBR_SUFFIX_RE.sub("", base).strip()
    base = _LABEL_UNIT_WORD_RE.sub("", base).strip()
    bases = [s, base, re.sub(r"[（(][^）)]*[）)]", "", s).strip()]
    out: list[str] = []
    for item in bases:
        if not item:
            continue
        out.append(_norm_label(item))
        out.append(_norm_label(item).lower())
        out.append(_compact_label(item))
    return out


def _lookup_label(raw: str) -> str | None:
    if not raw:
        return None
    for cand in _label_candidates(raw):
        if cand and cand in _LABELS:
            return _LABELS[cand]
    return None


def _label_unit_hint(raw_label: str) -> int | None:
    s = raw_label or ""
    if "万" in s:
        return 10000
    if "千" in s or re.search(r"(?<![A-Za-z])[kK](?![A-Za-z])", s):
        return 1000
    return None


def _clean_heading(text: str) -> str:
    s = _strip_md(text or "").strip()
    s = re.sub(r"^[#\s]+", "", s)
    s = re.sub(r"[#\s]+$", "", s)
    s = s.strip(" \t：:。；;")
    s = re.sub(r"^[（(][一二三四五六七八九十\d]+[）)]\s*", "", s)
    return s.strip()


def _heading_of(line: str, next_line: str | None = None) -> tuple[int, str] | None:
    """识别标题行（Markdown # / 加粗独立行 / 一、 / 1. / 【】），返回 (level, title)。"""
    s = (line or "").strip()
    if not s:
        return None
    m = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", s)
    if m:
        title = _clean_heading(m.group(2))
        return (len(m.group(1)), title) if title else None
    m = re.match(r"^(?:\*\*|__)(.+?)(?:\*\*|__)\s*[:：]?$", s)
    if m:
        title = _clean_heading(m.group(1))
        if title and len(title) <= 30 and not _sentence_like(title) and not _lookup_label(title):
            return (2, title)
    m = re.match(r"^[（(]?([一二三四五六七八九十]+)[）)]?\s*[、.．]\s*(.+)$", s)
    if m:
        title = _clean_heading(m.group(2))
        if title and len(title) <= 30 and not _sentence_like(title) and not _lookup_label(title):
            return (2, title)
    m = re.match(r"^第[一二三四五六七八九十\d]+[章节部分篇]\s*[、.．:：]?\s*(.*)$", s)
    if m:
        rest = m.group(1).strip()
        title = _clean_heading(rest if rest else s)
        if title and len(title) <= 30 and not _sentence_like(title):
            return (2, title)
    m = re.match(r"^(\d{1,2})[、.．]\s*(.+)$", s)
    if m:
        title = _clean_heading(m.group(2))
        nxt = (next_line or "").strip()
        next_is_numbered = bool(re.match(r"^\d{1,2}[、.．]\s*\S", nxt))
        if (
            title
            and len(title) <= 24
            and not _sentence_like(title)
            and not _lookup_label(title)
            and not next_is_numbered
        ):
            return (2, title)
    m = re.match(r"^【(.{1,26})】\s*$", s)
    if m:
        title = _clean_heading(m.group(1))
        if title:
            return (2, title)
    return None


def _split_sections(lines: list[str]) -> list[dict[str, Any]]:
    """把文本按标题切分为章节；preamble 章节 title 为空。"""
    sections: list[dict[str, Any]] = [{"title": "", "level": 0, "heading_line": -1, "lines": []}]
    for index, line in enumerate(lines):
        nxt = None
        for j in range(index + 1, min(index + 4, len(lines))):
            if lines[j].strip():
                nxt = lines[j]
                break
        heading = _heading_of(line, nxt)
        if heading:
            level, title = heading
            sections.append({"title": title, "level": level, "heading_line": index, "lines": []})
        else:
            sections[-1]["lines"].append(line)
    return sections


def _match_kv_line(line: str) -> tuple[str, str, str] | None:
    """识别「标签：值」行（含表格行），返回 (key, value, raw_label)。"""
    s = (line or "").strip()
    if not s or s.startswith("#"):
        return None
    if "|" in s:
        cells = [c.strip() for c in s.split("|")]
        if len(cells) >= 2 and cells[0] and cells[1]:
            key = _lookup_label(cells[0])
            if key:
                value = "；".join(_strip_md(c) for c in cells[1:] if c.strip())
                return key, value.strip(), cells[0]
    if "\t" in s:
        # 旧版 .doc / 表格转文本常用制表符分隔“标签<TAB>值”
        cells = [c.strip() for c in s.split("\t")]
        if len(cells) >= 2 and cells[0] and cells[1]:
            key = _lookup_label(cells[0])
            if key:
                value = "；".join(_strip_md(c) for c in cells[1:] if c.strip())
                return key, value.strip(), cells[0]
    s2 = re.sub(r"^[-*•·●○◆◇▪▫–—]+\s*", "", s)
    if s2.startswith("#"):
        return None
    m = re.match(r"^(?:\*\*|__)?([^：:]{1,24}?)(?:\*\*|__)?\s*[:：]\s*(.*)$", s2)
    if not m:
        return None
    raw_label = m.group(1).strip()
    value = _strip_md(m.group(2)).strip()
    key = _lookup_label(raw_label)
    if not key:
        return None
    return key, value, raw_label


def _parse_kv(lines: list[str]) -> dict[str, list[tuple[str, str]]]:
    """抽取行内字段：key -> [(value, raw_label), ...]。空值标签会吞并后续行。"""
    result: dict[str, list[tuple[str, str]]] = {}
    total = len(lines)
    index = 0
    while index < total:
        line = lines[index]
        hit = _match_kv_line(line)
        if not hit:
            index += 1
            continue
        key, value, raw_label = hit
        parts: list[str] = []
        if value:
            parts.append(value)
        else:
            j = index + 1
            while j < total and len(parts) < 20:
                nxt = lines[j]
                if not nxt.strip():
                    if parts:
                        break
                    j += 1
                    continue
                if _heading_of(nxt) or _match_kv_line(nxt):
                    break
                parts.append(nxt.strip())
                j += 1
            index = j - 1
        joined = "\n".join(p for p in parts if p).strip()
        if joined or value:
            result.setdefault(key, []).append((joined, raw_label))
        index += 1
    return result


def _kv_text(kv: dict[str, list[tuple[str, str]]], key: str, sep: str = "；") -> str:
    values = [v.strip() for v, _ in kv.get(key, []) if v and v.strip()]
    return sep.join(values).strip()


_DOC_SIGNATURE_RE = re.compile(
    r"(?:学生签名|指导教师签名|指导教师审核意见|审核意见|评阅教师签名|签名|签字)\s*[：:]?"
)
_DOC_DATE_LINE_RE = re.compile(r"^\s*年\s*月\s*日\s*$")


def _strip_doc_noise(body: str) -> str:
    """去掉开题/任务书末尾的签名、日期与审批意见噪声。"""
    out: list[str] = []
    for raw in (body or "").split("\n"):
        line = raw.strip()
        if not line:
            continue
        if _DOC_SIGNATURE_RE.search(line):
            # 「学生签名： 年 月 日」整行丢弃；同一行前面若有正文，保留正文部分。
            head = _DOC_SIGNATURE_RE.split(line, maxsplit=1)[0].strip(" \t；;，,")
            if head and not _DOC_DATE_LINE_RE.match(head):
                out.append(head)
            continue
        if _DOC_DATE_LINE_RE.match(line):
            continue
        out.append(line)
    return "\n".join(out).strip()


def _section_bodies(
    sections: list[dict[str, Any]],
    keywords: list[str],
    *,
    exclude: tuple[str, ...] = (),
) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for sec in sections:
        title = sec["title"]
        if not title:
            continue
        if any(word in title for word in exclude):
            continue
        if any(word in title for word in keywords):
            body = _strip_doc_noise("\n".join(sec["lines"]))
            if body:
                out.append((title, body))
    return out


def _first_section_body(
    sections: list[dict[str, Any]],
    keywords: list[str],
    *,
    exclude: tuple[str, ...] = (),
) -> tuple[str, str] | None:
    bodies = _section_bodies(sections, keywords, exclude=exclude)
    return bodies[0] if bodies else None


_PM_EXCLUDE = (
    "范围管理", "进度管理", "成本管理", "质量管理", "风险管理", "采购管理",
    "干系人管理", "沟通管理", "整合管理", "人力资源管理",
)


def _section_plain_text(body: str) -> str:
    """把章节正文压成单行文本（保留列表项，去掉列表符号）。"""
    lines = []
    for raw in body.split("\n"):
        s = raw.strip()
        if not s:
            continue
        if "|" in s:
            cells = [c.strip() for c in s.split("|") if c.strip()]
            if cells:
                lines.append("、".join(cells))
            continue
        lines.append(_strip_md(_strip_bullet(s)).strip())
    return "；".join(line for line in lines if line)


def _value_from_kv_or_section(
    kv: dict[str, list[tuple[str, str]]],
    sections: list[dict[str, Any]],
    key: str,
    section_kw: list[str],
    *,
    exclude: tuple[str, ...] = (),
) -> tuple[str, str] | None:
    value = _kv_text(kv, key)
    if value:
        raw_label = kv[key][0][1]
        return value, f"字段「{raw_label}」"
    found = _first_section_body(sections, section_kw, exclude=exclude)
    if found:
        title, body = found
        return body, f"章节「{title}」"
    return None


# ---------------------------------------------------------------------------
# 字段抽取：名称 / 描述 / 用户 / 范围 / 实体
# ---------------------------------------------------------------------------

_GENERIC_TITLES = {
    "需求说明", "需求文档", "项目需求", "项目需求文档", "项目需求说明", "需求规格说明书",
    "需求规格说明", "软件需求规格说明书", "项目说明", "项目介绍", "项目概述", "项目背景",
    "项目简介", "需求分析", "需求分析文档", "项目文档", "项目方案", "项目计划", "项目报告",
    "概述", "简介", "背景", "目录", "摘要", "前言", "说明", "文档", "项目", "项目名称",
    "文档说明", "项目需求分析", "设计文档", "详细设计", "概要设计", "设计说明书", "项目设计",
    "课程设计", "课程设计报告", "课程设计说明书", "大作业", "课程大作业", "软件工程课程设计",
    "项目管理课程设计", "需求文档模板", "项目文档模板", "需求说明书", "prd", "readme",
    "项目任务书", "任务书", "项目立项书", "立项报告", "开题报告", "需求规格", "需求",
}

_FILENAME_SUFFIXES = [
    "项目需求说明书", "需求规格说明书", "项目需求文档", "项目需求说明", "项目说明书",
    "需求分析文档", "需求说明书", "项目说明文档", "项目需求", "需求文档", "需求说明",
    "需求分析", "项目说明", "项目介绍", "项目文档", "项目方案", "项目计划", "项目报告",
    "需求规格", "任务书", "需求", "说明", "文档", "方案", "计划", "报告", "模板",
    "样例", "示例", "final", "draft", "project", "doc", "document", "readme", "upload",
]

_FILENAME_STOPWORDS = {
    "project", "readme", "doc", "document", "upload", "file", "test", "demo", "sample",
    "tmp", "untitled", "new", "新建文档", "未命名", "文档", "项目",
}


def _is_generic_title(text: str) -> bool:
    t = _one_line(_strip_md(text)).strip("《》「」\"' ").strip()
    if t.lower() in _GENERIC_TITLES:
        return True
    # 开题报告、任务书封面上的通用标题，如“本科毕业论文(设计)开题报告”
    s = re.sub(r"[（(]\s*(?:设计|论文|毕业设计|毕业论文)?\s*[）)]", "", t)
    s = re.sub(r"^(?:本科|专科|硕士|博士|研究生|大学|学院|学生)?\s*", "", s)
    s = re.sub(r"^(?:毕业设计|毕业论文|毕业|论文|设计)\s*", "", s)
    s = re.sub(r"\s*(?:开题报告|开题|任务书|报告|说明书|封面|模板)\s*$", "", s)
    s = s.strip(" _-·.()（）[]【】")
    if not s:
        return True
    return s.lower() in _GENERIC_TITLES or s in _GENERIC_TITLES


def _clean_name_text(text: str) -> str:
    s = _one_line(_strip_md(text))
    s = _strip_bullet(s)
    s = _strip_wrapping(s)
    s = s.strip(" \t：:。；;，,")
    s = re.sub(
        r"^(?:项目名称|项目名|课题名称|系统名称|作品名称|论文题目|毕业论文题目|毕业设计题目|"
        r"设计题目|课题题目|论文名称|毕业设计名称|项目课题|课题名|题目)\s*[:：]\s*",
        "",
        s,
    )
    s = _strip_wrapping(s)
    return s.strip()


def _name_from_filename(filename: str) -> str | None:
    stem = Path(filename or "").stem.strip()
    if not stem:
        return None
    changed = True
    while changed and stem:
        changed = False
        low = stem.lower()
        for suffix in _FILENAME_SUFFIXES:
            if low.endswith(suffix.lower()) and len(stem) > len(suffix):
                stem = stem[: -len(suffix)].strip(" _-·.()（）[]【】")
                changed = True
                break
    stem = stem.strip(" _-·.")
    if len(stem) < 2:
        return None
    if stem.lower() in _FILENAME_STOPWORDS or stem in _FILENAME_STOPWORDS:
        return None
    if re.fullmatch(r"[A-Za-z0-9 _.-]+", stem) and len(stem) <= 3:
        return None
    return stem


def _extract_name(
    kv: dict[str, list[tuple[str, str]]],
    sections: list[dict[str, Any]],
    lines: list[str],
    filename: str,
) -> tuple[str, str, bool] | None:
    """返回 (name, source, needs_truncate)。"""
    for value, _ in kv.get("name", []):
        name = _clean_name_text(value)
        if name and not _is_generic_title(name):
            return name, "字段「项目名称」", len(name) > _TEXT_LIMITS["name"]
    for sec in sections:
        if sec["level"] == 1 and sec["title"]:
            name = _clean_name_text(sec["title"])
            if name and not _is_generic_title(name):
                return name, "一级标题", len(name) > _TEXT_LIMITS["name"]
    # 首个非空行（排除标题/字段行/通用标题）
    checked = 0
    for line in lines:
        s = line.strip()
        if not s:
            continue
        checked += 1
        if checked > 8:
            break
        if _heading_of(s) or _match_kv_line(s):
            continue
        cand = _clean_name_text(s)
        if not cand:
            continue
        if s.startswith("《"):
            m = re.match(r"^《([^》]{2,60})》", s)
            if m:
                name = _clean_name_text(m.group(1))
                if name and not _is_generic_title(name):
                    return name, "首行书名号", len(name) > _TEXT_LIMITS["name"]
        if _is_generic_title(cand):
            continue
        if len(cand) > 60 or len(cand) < 2:
            continue
        if re.search(r"[。；;，,！!？?]", cand):
            continue
        if cand.endswith("：") or cand.endswith(":"):
            continue
        # 形如「一、项目背景」的标题行不算名称
        if re.match(r"^[一二三四五六七八九十\d]+[、.．]", cand):
            continue
        return cand, "首行标题", len(cand) > _TEXT_LIMITS["name"]
    from_file = _name_from_filename(filename)
    if from_file:
        return from_file, "文件名", len(from_file) > _TEXT_LIMITS["name"]
    return None


def _block_paragraphs(lines: list[str]) -> list[str]:
    """把正文按空行切成段落块（去掉标题/字段行/列表项）。"""
    blocks: list[str] = []
    current: list[str] = []
    for raw in lines + [""]:
        s = raw.strip()
        if not s:
            if current:
                blocks.append("".join(current))
                current = []
            continue
        if _heading_of(s) or _match_kv_line(s):
            if current:
                blocks.append("".join(current))
                current = []
            continue
        if re.match(r"^[-*•·●○◆◇▪▫–—]+\s*", s) or re.match(r"^\d{1,2}[、.．)]", s):
            if current:
                blocks.append("".join(current))
                current = []
            continue
        cleaned = _strip_md(s).strip()
        if cleaned:
            current.append(cleaned)
    return [b.strip() for b in blocks if b.strip()]


def _extract_description(
    kv: dict[str, list[tuple[str, str]]],
    sections: list[dict[str, Any]],
    lines: list[str],
) -> tuple[str, str] | None:
    bg = ""
    source = ""
    kv_bg = _kv_text(kv, "description", sep="\n")
    if kv_bg:
        bg, source = kv_bg, "字段「项目背景」"
    else:
        found = _first_section_body(
            sections,
            ["背景", "简介", "概述", "项目介绍", "项目描述", "摘要", "项目概况"],
            exclude=("目标用户", "用户角色", "风险", "验收", "进度"),
        )
        if found:
            title, body = found
            bg, source = _section_plain_text_paragraphs(body), f"章节「{title}」"
    goal = _kv_text(kv, "goal", sep="\n")
    if not goal:
        found_goal = _first_section_body(
            sections,
            ["项目目标", "建设目标", "目标", "建设目的", "项目目的"],
            exclude=("目标用户", "用户", "背景", "风险", "验收", "评分", "进度", "里程碑"),
        )
        if found_goal:
            goal = _section_plain_text_paragraphs(found_goal[1])
    parts: list[str] = []
    if bg:
        parts.append(bg)
    if goal and goal not in bg:
        parts.append("目标：" + goal)
    text = "\n\n".join(p for p in parts if p).strip()
    if not text:
        paragraphs = _block_paragraphs(lines)
        for block in paragraphs:
            if len(block) >= 10:
                text, source = block, "首段正文"
                break
    if not text:
        return None
    return text, source or "正文"


def _section_plain_text_paragraphs(body: str) -> str:
    """章节正文转段落：保留换行，去掉列表符号与强调标记。"""
    out: list[str] = []
    for raw in body.split("\n"):
        s = raw.strip()
        if not s:
            if out and out[-1] != "":
                out.append("")
            continue
        if "|" in s:
            cells = [c.strip() for c in s.split("|") if c.strip()]
            if cells:
                out.append("、".join(cells))
            continue
        out.append(_strip_md(_strip_bullet(s)).strip())
    text = "\n".join(out).strip()
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text


# ---- 范围 / 模块 ---------------------------------------------------------

_TABLE_HEADER_WORDS = {
    "模块", "功能", "功能模块", "名称", "编号", "序号", "项目", "阶段", "里程碑",
    "角色", "姓名", "交付物", "风险", "约束", "依赖", "实体", "用户", "说明",
    "描述", "类型", "内容", "项", "指标", "要求", "验收标准", "里程碑名称",
}

_SCOPE_GENERIC = {"功能", "模块", "系统", "平台", "项目", "等", "其他", "其他功能", "后台", "前端", "后端"}


def _split_list_text(text: str) -> list[str]:
    """按顿号/逗号/分号拆成列表项（先处理换行）。"""
    out: list[str] = []
    for raw in (text or "").split("\n"):
        s = raw.strip()
        if not s:
            continue
        s = _strip_md(_strip_bullet(s))
        s = re.sub(r"^(?:系统|平台|本项目|项目|本系统|主要)?(?:包括|包含|涵盖|支持|提供|实现|具备|分为|划分为|有以下|有如下)\s*[:：]?\s*", "", s)
        s = re.sub(r"^(?:包括|包含|涵盖|支持|提供|实现|具备)\s*[:：]?\s*", "", s)
        s = s.strip("：: \t")
        for part in re.split(r"[、，,；;]", s):
            item = part.strip(" \t。；;，,、：:")
            item = _strip_wrapping(item)
            if item:
                out.append(item)
    return out


def _clean_scope_item(text: str) -> str | None:
    s = _strip_md(_strip_bullet(text or "")).strip()
    s = _strip_wrapping(s)
    s = re.sub(r"^(?:支持|实现|提供|完成|进行|包括|包含|涵盖|具备)\s*", "", s)
    s = re.sub(r"(?:等相关功能|等相关模块|等功能|等模块|等页面|等|模块|功能|子系统|页面|部分)$", "", s).strip()
    s = s.strip(" \t。；;，,、：:（）()")
    if not s or s in _SCOPE_GENERIC:
        return None
    if re.fullmatch(r"[\d.]+", s):
        return None
    if len(s) > 30:
        s = re.split(r"[，,。；;（(：:]", s)[0].strip()
        s = s.strip(" \t。；;，,、：:")
    if not s or s in _SCOPE_GENERIC or len(s) > 30:
        return None
    return s


def _scope_line_items(line: str) -> list[str]:
    raw = line.strip()
    if not raw:
        return []
    if "|" in raw:
        cells = [c.strip() for c in raw.split("|") if c.strip()]
        if not cells:
            return []
        if cells[0] in _TABLE_HEADER_WORDS:
            return []
        return [cells[0]]
    s = _strip_md(_strip_bullet(raw)).strip()
    if not s:
        return []
    s = re.sub(r"^(?:核心功能|主要功能|功能模块|核心模块|系统功能|系统主要|系统|平台|本项目|项目)?(?:包括|包含|涵盖|支持|提供|实现|具备|分为|划分为|有以下|有如下|主要有)\s*[:：]?\s*", "", s)
    s = re.sub(r"^(?:包括|包含|涵盖|支持|提供|实现|具备)\s*[:：]?\s*", "", s).strip()
    s = s.rstrip("。；;，,")
    if not s:
        return []
    # 冒号前是模块名（如「商品发布：说明…」）
    m = re.match(r"^([^：:]{2,18})[：:]\s*(.+)$", s)
    if m and m.group(1) not in ("说明", "备注", "描述", "要求", "示例", "注意", "备注说明"):
        item = _clean_scope_item(m.group(1))
        return [item] if item else []
    # 一句话里用顿号/逗号列模块
    parts = [p for p in re.split(r"[、，,；;]", s) if p.strip()]
    if len(parts) >= 2 and all(len(p.strip()) <= 18 for p in parts):
        items = [_clean_scope_item(p) for p in parts]
        return [i for i in items if i]
    item = _clean_scope_item(s)
    return [item] if item else []


def _extract_scope(
    kv: dict[str, list[tuple[str, str]]],
    sections: list[dict[str, Any]],
    text: str = "",
) -> tuple[str, str] | None:
    raw_value = _kv_text(kv, "scope", sep="\n")
    source = ""
    if raw_value:
        source = f"字段「{kv['scope'][0][1]}」"
    else:
        found = _first_section_body(
            sections,
            ["核心范围", "范围", "功能模块", "核心功能", "主要功能", "功能清单", "系统功能", "功能", "模块", "建设内容", "业务功能", "功能需求", "功能列表", "模块清单"],
            exclude=_PM_EXCLUDE + ("用户", "角色", "实体", "数据", "风险", "验收", "技术", "部署", "测试"),
        )
        if found:
            source = f"章节「{found[0]}」"
            raw_value = found[1]
    if not raw_value and text:
        # 开题报告常用“实现 A、B、C 五个模块”的句式；限定“模块”前是功能清单
        m = re.search(
            r"(?:实现|包含|包括|涵盖|建设|开发|提供|完成|支持)\s*"
            r"([^。；;\n]{4,140}?)(?:等)?(?:[一二三四五六七八九十\d]+个)?(?:核心)?(?:功能)?模块",
            text,
        )
        if m:
            raw_value = m.group(1).strip(" \t、，,")
            source = "「实现…模块」句式"
    if not raw_value:
        return None
    items: list[str] = []
    for raw in raw_value.split("\n"):
        items.extend(_scope_line_items(raw))
    if not items:
        # 退化为整段文本
        text = _trim_punct(_one_line(_strip_md(raw_value)))
        if text:
            return text, source
        return None
    items = _dedup(items)
    joined = "、".join(items)
    return joined, source


def _split_entity_items(text: str) -> list[str]:
    """按顿号/逗号/分号与顶层「与/和/及」切分实体清单；括号内的字不切。"""
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in text or "":
        if ch in "（(":
            depth += 1
        elif ch in "）)":
            depth = max(0, depth - 1)
        if depth == 0 and (ch in "、，,；;" or ch in "与和及"):
            piece = "".join(buf).strip()
            if piece:
                parts.append(piece)
            buf = []
        else:
            buf.append(ch)
    piece = "".join(buf).strip()
    if piece:
        parts.append(piece)
    return parts


def _extract_entities(
    kv: dict[str, list[tuple[str, str]]],
    sections: list[dict[str, Any]],
    text: str,
) -> tuple[str, str] | None:
    raw_value = ""
    source = ""
    kv_val = _kv_text(kv, "entities")
    if kv_val:
        raw_value, source = kv_val, f"字段「{kv['entities'][0][1]}」"
    if not raw_value:
        found = _first_section_body(
            sections,
            ["核心业务实体", "业务实体", "核心实体", "数据实体", "实体", "数据对象", "领域对象", "业务对象", "核心对象"],
            exclude=("实体关系", "实体属性", "实体设计"),
        )
        if found:
            raw_value, source = found[1], f"章节「{found[0]}」"
    if not raw_value:
        m = re.search(
            r"([\u4e00-\u9fa5A-Za-z0-9、，, ]{2,80}?)\s*(?:等)?(?:核心)?(?:业务)?(?:数据)?实体",
            text,
        )
        if m:
            cand = m.group(1).strip("，,、 ")
            if cand and len(cand) <= 60 and not re.search(r"[。；;\n]", cand):
                raw_value, source = cand, "实体清单句式"
    if not raw_value:
        m = re.search(r"(?:实体|数据对象|业务对象)(?:包括|包含|有|为|：|:)\s*([^。\n]{2,120})", text)
        if m:
            raw_value, source = m.group(1), "实体清单句式"
    if not raw_value:
        # 开题报告常用“确定 A、B、C 等核心数据”的句式；跳过“不涉及复杂算法……数据平台”这类否定句
        m = re.search(
            r"(?<![不未无])(?:确定|梳理|设计|包含|包括|涉及|围绕|主要涉及)\s*"
            r"([^，,。；;\n]{2,90}?)(?:等)?(?:核心数据|数据对象|数据表)",
            text,
        )
        if m:
            cand = m.group(1).strip(" \t、，,")
            cand = re.sub(r"^(?:包括|包含|以及|和|及)\s*", "", cand)
            if cand and len(cand) <= 90 and not re.search(r"[。；;\n]", cand):
                raw_value, source = cand, "「…核心数据」句式"
                raw_value = raw_value.replace("以及", "、").replace("及", "、").replace("和", "、")
    if not raw_value:
        return None
    # 表格/列表项：取第一列或冒号前
    items: list[str] = []
    for raw in raw_value.split("\n"):
        line = raw.strip()
        if not line:
            continue
        if "|" in line:
            cells = [c.strip() for c in line.split("|") if c.strip()]
            if not cells or cells[0] in _TABLE_HEADER_WORDS:
                continue
            line = cells[0]
        s = _strip_md(_strip_bullet(line)).strip()
        if not s:
            continue
        s = re.sub(r"^(?:核心业务实体|业务实体|核心实体|数据实体|实体|数据对象|领域对象)(?:包括|包含|有|为|：|:)?\s*", "", s).strip()
        m = re.match(r"^([^：:]{2,16})[：:]", s)
        if m:
            s = m.group(1)
        for part in _split_entity_items(s):
            item = part.strip(" \t。；;，,、：:等")
            item = re.sub(r"^(?:包括|包含|有|以及|和|及)\s*", "", item)
            item = _strip_wrapping(item)
            if 1 <= len(item) <= 24 and item not in _SCOPE_GENERIC:
                items.append(item)
    items = _dedup(items)
    if not items:
        return None
    return "、".join(items), source


# ---- 技术栈 / 用户 / 合规 / 敏感 -----------------------------------------

_MOBILE_FE_RE = re.compile(r"uni-?app|微信小程序|小程序|移动端|安卓|android|ios|flutter|react\s*native|移动应用", re.I)
_VUE_RE = re.compile(r"vue\s*3|vue3|vue\.?js|vue\b|pinia|vite\b|element[- ]?plus|naive\s*ui", re.I)
_REACT_RE = re.compile(r"react|next\.?js|redux|zustand", re.I)
_VANILLA_RE = re.compile(r"原生\s*(?:html|js|javascript|前端)|vanilla|html5|纯前端|无框架|jquery", re.I)

_BACKEND_PATTERNS = [
    ("stdlib", re.compile(r"python[^。；;\n]{0,16}标准库|python\s*stdlib|stdlib|http\.server|sqlite3|纯\s*python|零第三方依赖|无\s*(?:web\s*)?框架|无\s*orm", re.I)),
    ("fastapi", re.compile(r"fastapi", re.I)),
    ("flask", re.compile(r"flask", re.I)),
    ("spring", re.compile(r"spring\s*boot|spring|java(?![a-z])|mybatis|jpa|maven", re.I)),
    ("express", re.compile(r"express|node\.?js|node(?![a-z])|nestjs|koa", re.I)),
    ("fastapi", re.compile(r"python", re.I)),
]

_DB_PATTERNS = [
    ("postgres", re.compile(r"postgres(?:ql)?|pgsql", re.I)),
    ("mysql", re.compile(r"mysql|mariadb", re.I)),
    ("sqlite", re.compile(r"sqlite", re.I)),
]

_DIAGRAM_MERMAID_RE = re.compile(r"mermaid", re.I)
_DIAGRAM_DRAWIO_RE = re.compile(r"draw\.?io|diagrams\.net|processon|visio", re.I)

_DEPLOY_PATTERNS = [
    ("docker", re.compile(r"docker|容器化|容器部署|k8s|kubernetes", re.I)),
    ("serverless", re.compile(r"serverless|函数计算|云函数|vercel|netlify|边缘函数|托管平台", re.I)),
    ("cloud", re.compile(r"云服务器|云主机|阿里云|腾讯云|华为云|aws|azure|gcp|ecs|oss|云数据库|托管数据库|云部署|上云|云存储", re.I)),
    ("local", re.compile(r"本地单机|本地单进程|本地运行|本地启动|本地部署|本地进程|单进程|进程内运行|本机运行|本机直接运行|python\s+run\.py|run\.py|直接运行", re.I)),
    ("server", re.compile(r"systemd|宝塔|nginx|物理机|单机部署|服务器部署|传统部署|虚拟机|linux\s*单机", re.I)),
]

# 技术栈句式中的否定/隔离语境：如「不引入 FastAPI」「不依赖 Nginx/容器/云服务」「无 Web 框架」。
# 逗号/顿号也作为小句边界：「不使用 React，采用 Vue 3」「不用 Flask、Django」里的否定不跨过逗号。
_STACK_CLAUSE_BREAK = re.compile(r"[。；;，,、\n]")
_STACK_NEGATION = re.compile(r"不引入|不使用|不采用|不依赖|不需要|不启用|不用|不再|不得使用|禁止|避免|无需|零第三方|零依赖|无\s*(?:web\s*)?框架|无\s*orm|非\s*fastapi|不是\s*fastapi|不接\s*(?:真实)?支付|不选", re.I)
# 迁移/替换句式的来源：「前端从 React 迁移到 Vue 3」里的 React 是旧栈，不是当前选型。
_STACK_MIGRATION = re.compile(r"迁移|升级|切换|转向|替换为|改为|改用|改成|换用", re.I)


def _is_negated_stack(text: str, pos: int) -> bool:
    """判断 pos 处的技术栈关键词是否处于同一小句的否定/排除/迁移来源语境。"""
    before = text or ""
    cut = 0
    for m in _STACK_CLAUSE_BREAK.finditer(before, 0, pos):
        cut = m.end()
    clause = before[cut:pos]
    if _STACK_NEGATION.search(clause):
        return True
    # 关键词之后紧跟「迁移/切换/升级」等词：命中是来源而非目标，例如「从 React 迁移到 Vue 3」。
    tail = (text or "")[pos:pos + 18]
    end = len(tail)
    for m in _STACK_CLAUSE_BREAK.finditer(tail):
        end = m.start()
        break
    return bool(_STACK_MIGRATION.search(tail[:end]))


def _first_unnegated(pattern: re.Pattern[str], text: str) -> re.Match[str] | None:
    for m in pattern.finditer(text or ""):
        if not _is_negated_stack(text or "", m.start()):
            return m
    return None


def _match_ordered(text: str, patterns: list[tuple[str, re.Pattern[str]]]) -> tuple[str, str] | None:
    """按出现位置最早优先；同位置按列表顺序；否定语境（不引入/不依赖）中的命中跳过。"""
    t = text or ""
    best: tuple[int, int, str, str] | None = None
    for priority, (value, pattern) in enumerate(patterns):
        m = _first_unnegated(pattern, t)
        if not m:
            continue
        key = (m.start(), priority)
        if best is None or key < (best[0], best[1]):
            best = (m.start(), priority, value, m.group(0))
    if best is None:
        return None
    return best[2], best[3]


def _match_frontend(text: str) -> tuple[str, str] | None:
    t = text or ""
    m = _first_unnegated(_MOBILE_FE_RE, t)
    if m:
        return "uni", m.group(0)
    best: tuple[int, int, str, str] | None = None
    for priority, (value, pattern) in enumerate([("vue3", _VUE_RE), ("react", _REACT_RE)]):
        hit = _first_unnegated(pattern, t)
        if hit and (best is None or (hit.start(), priority) < (best[0], best[1])):
            best = (hit.start(), priority, value, hit.group(0))
    if best:
        return best[2], best[3]
    m = _first_unnegated(_VANILLA_RE, t)
    if m:
        return "vanilla", m.group(0)
    return None


def _match_backend(text: str) -> tuple[str, str] | None:
    t = text or ""
    for value, pattern in _BACKEND_PATTERNS:
        m = _first_unnegated(pattern, t)
        if m:
            return value, m.group(0)
    return None


def _match_database(text: str) -> tuple[str, str] | None:
    return _match_ordered(text or "", _DB_PATTERNS)


def _match_diagram(text: str) -> tuple[str, str] | None:
    t = text or ""
    has_m = bool(_DIAGRAM_MERMAID_RE.search(t))
    has_d = bool(_DIAGRAM_DRAWIO_RE.search(t))
    if has_m and has_d:
        return "both", "Mermaid + Draw.io"
    if has_m:
        return "mermaid", "Mermaid"
    if has_d:
        return "drawio", "Draw.io"
    return None


def _match_deployment(text: str) -> tuple[str, str] | None:
    return _match_ordered(text or "", _DEPLOY_PATTERNS)


def _stack_clues(
    kv: dict[str, list[tuple[str, str]]],
    sections: list[dict[str, Any]],
) -> tuple[dict[str, str], dict[str, str], str]:
    """收集技术栈线索：返回 (显式值, 显式来源, 技术栈章节正文)。

    显式值来自行内字段（前端：… / 后端：… / 数据库：…）及技术栈章节里的小标签行。
    """
    explicit: dict[str, str] = {}
    sources: dict[str, str] = {}
    for key in ("frontend_stack", "backend_stack", "database", "diagram_tool", "deployment"):
        val = _kv_text(kv, key)
        if val:
            explicit[key] = val
            sources[key] = f"字段「{kv[key][0][1]}」"
    body = ""
    found = _first_section_body(
        sections,
        ["技术栈", "技术选型", "技术方案", "技术路线", "技术架构", "开发环境", "运行环境", "技术实现", "总体架构", "系统架构", "架构设计", "技术", "选型"],
        exclude=("用户", "功能", "数据", "风险", "验收", "团队", "测试", "合规", "敏感", "预算", "进度", "部署方式"),
    )
    if found:
        body = found[1]
        for raw in found[1].split("\n"):
            hit = _match_kv_line(raw)
            if not hit:
                continue
            key, value, raw_label = hit
            if key in ("frontend_stack", "backend_stack", "database", "diagram_tool", "deployment") and value:
                explicit.setdefault(key, value)
                sources.setdefault(key, f"章节「{found[0]}」·「{raw_label}」")
    # 章节里的列表项：如 "- 前端：Vue 3 + Vite"
    return explicit, sources, body


def _extract_stack(
    kv: dict[str, list[tuple[str, str]]],
    sections: list[dict[str, Any]],
    text: str,
) -> tuple[dict[str, tuple[str, str]], list[str]]:
    """返回 ({字段: (值, 来源)}, warnings)。"""
    result: dict[str, tuple[str, str]] = {}
    warnings: list[str] = []
    explicit, sources, tech_body = _stack_clues(kv, sections)
    tech_text = (tech_body + "\n" + "\n".join(explicit.values())).strip()

    def _resolve(field: str, matcher, patterns_needed: bool = True) -> None:
        exp = explicit.get(field)
        if exp:
            hit = matcher(exp)
            if hit:
                result[field] = (hit[0], sources.get(field, f"字段「{field}」"))
                return
        hit = matcher(tech_text) if tech_text else None
        if hit:
            src = "技术栈章节" if tech_body else "技术关键词"
            result[field] = (hit[0], src)
            return
        hit = matcher(text)
        if hit:
            result[field] = (hit[0], "技术关键词")

    _resolve("frontend_stack", _match_frontend)
    _resolve("backend_stack", _match_backend)
    _resolve("database", _match_database)
    _resolve("diagram_tool", _match_diagram)
    _resolve("deployment", _match_deployment)

    # 显式字段值里出现但匹配失败的提示
    for field, value in explicit.items():
        if field not in result and value:
            warnings.append(f"识别到{registry.FIELD_LABELS.get(field, field)}「{_one_line(value)[:40]}」，但无法映射到支持的选项，请手动选择")
    if "mongo" in text.lower() and "database" not in result:
        warnings.append("检测到 MongoDB，但当前档案仅支持 PostgreSQL / MySQL / SQLite，请手动选择数据库")
    return result, warnings


def _extract_target_users(
    kv: dict[str, list[tuple[str, str]]],
    sections: list[dict[str, Any]],
    text: str,
) -> tuple[str, str] | None:
    raw_value = ""
    source = ""
    kv_val = _kv_text(kv, "target_users")
    if kv_val:
        raw_value, source = kv_val, f"字段「{kv['target_users'][0][1]}」"
    if not raw_value:
        found = _first_section_body(
            sections,
            ["目标用户", "用户角色", "用户群体", "用户与干系人", "用户分析", "用户画像", "干系人", "用户", "角色", "服务对象", "使用对象", "面向对象", "受众"],
            exclude=("用户故事", "用户需求", "用户操作", "用户管理", "用户表", "用户数据", "用户登录", "用户注册", "用户权限", "用户信息", "用户实体"),
        )
        if found:
            raw_value, source = found[1], f"章节「{found[0]}」"
    if not raw_value:
        # 优先识别“系统面向 A、B 和 C 三类角色”这类明确的角色清单
        m = re.search(
            r"(?:系统|平台|网站|产品|项目|本系统|本平台)[^。；;\n]{0,20}?面向\s*"
            r"([^，。；;\n]{2,80}?)(?:等)?(?:[一二三四五六七八九十\d]+)?(?:类)?"
            r"(?:角色|用户群体|目标用户|使用人群)",
            text,
        )
        if m:
            cand = m.group(1).strip(" \t、，,")
            cand = re.sub(r"[一二三四五六七八九十\d]+类$", "", cand).strip(" \t、，,")
            # “A、B 和 C”统一为顿号列表，便于逐项编辑
            cand = re.sub(r"\s*[和及]\s*", "、", cand)
            if 2 <= len(cand) <= 80:
                raw_value, source = cand, "「面向…角色」句式"
    if not raw_value:
        m = re.search(r"(?:用户|角色)(?:主要)?(?:包括|包含|分为|有)\s*([^。；;\n]{2,60})", text)
        if m:
            cand = m.group(1).strip(" \t、，,")
            cand = re.sub(r"[一二三四五六七八九十\d]+类$", "", cand).strip(" \t、，,")
            if 2 <= len(cand) <= 60:
                raw_value, source = cand, "「用户/角色包括…」句式"
    if not raw_value:
        m = re.search(r"(?:面向|服务于|适用于|供)\s*([^，。；;\n]{2,40}?)(?:的|使用|用户|群体|人员|，|。|；|;|\n)", text)
        if m:
            cand = m.group(1).strip(" \t、，,")
            if not re.search(r"(?:系统|平台|赛事|项目|网站|管理|功能)$", cand) and 2 <= len(cand) <= 40:
                raw_value, source = cand, "「面向…」句式"
    if not raw_value:
        return None
    # 列表项拼接为顿号列表；普通句子直接保留
    lines = [ln.strip() for ln in raw_value.split("\n") if ln.strip()]
    if len(lines) > 1 or (lines and re.match(r"^[-*•·\d]", raw_value.strip())):
        items: list[str] = []
        for line in lines:
            s = _strip_md(_strip_bullet(line)).strip()
            for part in re.split(r"[、，,；;]", s):
                p = part.strip(" \t。；;，,、：:")
                if p:
                    items.append(p)
        if items:
            return "、".join(_dedup(items)), source
    text_val = _trim_punct(_one_line(_strip_md(raw_value)))
    return (text_val, source) if text_val else None


def _extract_compliance(
    kv: dict[str, list[tuple[str, str]]],
    sections: list[dict[str, Any]],
    text: str,
) -> tuple[str, str] | None:
    raw_value = ""
    source = ""
    kv_val = _kv_text(kv, "compliance")
    if kv_val:
        raw_value, source = kv_val, f"字段「{kv['compliance'][0][1]}」"
    if not raw_value:
        found = _first_section_body(
            sections,
            ["合规", "法规", "等保", "隐私", "个人信息", "数据安全", "安全要求", "安全与合规", "合规与安全", "法律", "政策"],
            exclude=("安全设计", "安全测试", "安全架构", "安全功能", "用户安全", "安全需求"),
        )
        if found:
            raw_value, source = found[1], f"章节「{found[0]}」"
    if not raw_value:
        pat = re.compile(
            r"等保|个人信息保护法|数据安全法|网络安全法|GDPR|《个人信息保护法》|合规|隐私政策|实名认证|实名|最小必要|备案|ICP|经营许可|审计留痕|操作留痕|数据脱敏|脱敏"
        )
        hits: list[str] = []
        for sent in _sentences(text):
            if pat.search(sent):
                hits.append(sent)
            if len(hits) >= 6:
                break
        if hits:
            raw_value, source = "；".join(hits), "合规关键词"
    if not raw_value:
        return None
    cleaned = _section_plain_text(raw_value) if "\n" in raw_value else _one_line(_strip_md(raw_value))
    cleaned = cleaned.strip("；;。 ")
    return (cleaned, source) if cleaned else None


def _extract_sensitivity(
    kv: dict[str, list[tuple[str, str]]],
    sections: list[dict[str, Any]],
    text: str,
) -> tuple[str, str] | None:
    raw_value = ""
    source = ""
    kv_val = _kv_text(kv, "sensitivity_level")
    if kv_val:
        raw_value, source = kv_val, f"字段「{kv['sensitivity_level'][0][1]}」"
    if not raw_value:
        found = _first_section_body(
            sections,
            ["敏感级别", "敏感等级", "敏感度", "脱敏级别", "数据分级", "敏感程度", "敏感数据级别"],
        )
        if found:
            raw_value, source = found[1], f"章节「{found[0]}」"
    if raw_value:
        mapped = _map_sensitivity(raw_value)
        if mapped:
            return mapped, source
    # 关键词推断
    strong = re.compile(
        r"严格脱敏|真实个人信息|真实用户数据|真实业务数据|真实业务数据|敏感个人信息|高敏感|涉密|机密|身份证号|银行卡号?|病历|医疗记录|支付信息|人脸|生物特征|真实手机号|真实姓名"
    )
    internal = re.compile(r"模拟数据|虚构数据|脱敏|内部使用|仅内部|非公开|校内|课程|教学|测试数据|演示数据")
    public = re.compile(r"公开信息|无敏感|可公开|公开展示|公开数据|对外公开")
    if strong.search(text):
        return "sensitive", "敏感关键词"
    if public.search(text) and not internal.search(text):
        return "public", "敏感关键词"
    if internal.search(text):
        return "internal", "敏感关键词"
    if public.search(text):
        return "public", "敏感关键词"
    return None


def _map_sensitivity(value: str) -> str | None:
    v = _one_line(_strip_md(value))
    if not v:
        return None
    low = v.lower()
    if any(k in v for k in ("严格脱敏", "高敏感", "涉密", "机密")):
        return "sensitive"
    if "敏感" in v and not any(k in v for k in ("无敏感", "非敏感", "不敏感")):
        return "sensitive"
    if any(k in v for k in ("内部", "internal", "模拟", "仅内部")):
        return "internal"
    if any(k in v for k in ("公开", "public", "无敏感", "非敏感", "不敏感")):
        return "public"
    if low in ("sensitive", "internal", "public"):
        return low
    return None


# ---- 项目类型 / 课程档位 -------------------------------------------------

def _map_project_type(value: str) -> str | None:
    v = _one_line(_strip_md(value))
    if not v:
        return None
    low = v.lower()
    if low in ("course", "capstone", "web", "mini", "research", "other"):
        return low
    if any(k in v for k in ("毕业设计", "毕设", "毕业项目", "综合项目", "综合实践", "capstone")):
        return "capstone"
    if any(k in v for k in ("科研", "算法原型", "算法研究", "研究型", "论文", "模型训练", "机器学习", "深度学习", "数据挖掘", "推荐算法", "实验研究", "课题研究")):
        return "research"
    if any(k in v for k in ("课程设计", "课程项目", "课程作业", "课程大作业", "课设", "教学项目", "课程实践", "课程报告", "课程")):
        return "course"
    if any(k in v for k in ("小程序", "移动端", "移动应用", "安卓", "android", "ios", "uni-app", "uniapp", "app", "h5")):
        return "mini"
    if any(k in v for k in ("web", "网站", "平台", "系统", "管理系统", "电商", "商城", "在线", "后台", "门户", "社区", "论坛")):
        return "web"
    if any(k in v for k in ("其他", "其它", "other")):
        return "other"
    return None


def _extract_project_type(
    kv: dict[str, list[tuple[str, str]]],
    sections: list[dict[str, Any]],
    text: str,
) -> tuple[str, str] | None:
    kv_val = _kv_text(kv, "project_type")
    if kv_val:
        mapped = _map_project_type(kv_val)
        if mapped:
            return mapped, f"字段「{kv['project_type'][0][1]}」"
    found = _first_section_body(sections, ["项目类型", "项目类别", "项目性质", "课题类型"], exclude=("课程档位",))
    if found:
        mapped = _map_project_type(found[1])
        if mapped:
            return mapped, f"章节「{found[0]}」"
    rules: list[tuple[str, str]] = [
        ("capstone", r"毕业设计|毕业项目|毕设|综合项目|综合实践"),
        ("research", r"科研|算法原型|算法研究|研究型|论文|模型训练|机器学习|深度学习|数据挖掘|推荐算法|实验研究|课题研究"),
        ("course", r"课程设计|课程作业|课程大作业|课设|课程项目|教学项目|课程实践|课程报告|软件工程课程|项目管理课程"),
        ("mini", r"小程序|移动端|移动应用|安卓|android|ios|uni-?app|flutter|react\s*native"),
        ("web", r"web\s*应用|web应用|网站|平台|管理系统|电商|商城|在线|后台管理|门户|社区|论坛|预约系统"),
    ]
    for value, pattern in rules:
        m = re.search(pattern, text, re.I)
        if m:
            return value, f"关键词「{m.group(0)}」"
    return None


def _map_course_profile(value: str) -> str | None:
    v = _one_line(_strip_md(value))
    if not v:
        return None
    low = v.lower()
    if "双标准" in v or "双课" in v or re.search(r"软件工程\s*[+＋与和、/&]\s*项目管理", v) or re.search(r"项目管理\s*[+＋与和、/&]\s*软件工程", v) or "软件工程与项目管理" in v or re.search(r"软工\s*[+＋与和、/&]\s*项管", v):
        return "dual"
    if low in ("dual", "se", "pm"):
        return low
    if "软件工程" in v or "软工" in v or re.search(r"\bse\b", low):
        return "se"
    if "项目管理" in v or "项管" in v or "pmbok" in low or re.search(r"\bpm\b", low):
        return "pm"
    if "双" in v:
        return "dual"
    return None


_SE_PROFILE_PATTERNS = [
    (r"软件工程", 2),
    (r"软工", 2),
    (r"需求分析|需求规格|需求文档", 1),
    (r"概要设计", 1),
    (r"详细设计", 1),
    (r"软件测试|测试用例|测试报告", 1),
    (r"用例图|类图|UML", 1),
    (r"软件生命周期|软件工程生命周期|生命周期文档", 1),
    (r"设计说明书|设计文档", 1),
]
_PM_PROFILE_PATTERNS = [
    (r"项目管理", 2),
    (r"pmbok", 2),
    (r"十大知识领域", 2),
    (r"项目章程", 1),
    (r"wbs|工作分解", 1),
    (r"挣值|evm", 1),
    (r"甘特图", 1),
    (r"项目经理", 1),
    (r"范围管理|进度管理|成本管理|质量管理|风险管理|采购管理|干系人管理|沟通管理|整合管理|人力资源管理", 1),
    (r"项目计划|里程碑计划|项目排期", 1),
]


def _extract_course_profile(
    kv: dict[str, list[tuple[str, str]]],
    sections: list[dict[str, Any]],
    text: str,
) -> tuple[str, str] | None:
    kv_val = _kv_text(kv, "course_profile")
    if kv_val:
        mapped = _map_course_profile(kv_val)
        if mapped:
            return mapped, f"字段「{kv['course_profile'][0][1]}」"
    found = _first_section_body(sections, ["课程/标准", "课程档位", "标准档位", "课程与标准", "课程类型", "课程方向", "适用课程", "对应课程", "课程名称", "任务书类型", "课程要求"])
    if found:
        mapped = _map_course_profile(found[1])
        if mapped:
            return mapped, f"章节「{found[0]}」"
    low = text.lower()
    if (
        "双标准" in text
        or "双课" in text
        or "两门课" in text
        or re.search(r"软件工程\s*[+＋与和、/&]\s*项目管理", text)
        or re.search(r"项目管理\s*[+＋与和、/&]\s*软件工程", text)
        or "软件工程与项目管理" in text
        or re.search(r"软工\s*[+＋与和、/&]\s*项管", text)
        or re.search(r"\bse\s*[+＋&]\s*pm\b", low)
    ):
        return "dual", "双标准关键词"
    se_score = 0
    se_hit = ""
    for pattern, weight in _SE_PROFILE_PATTERNS:
        m = re.search(pattern, text, re.I)
        if m:
            se_score += weight
            se_hit = se_hit or m.group(0)
    pm_score = 0
    pm_hit = ""
    for pattern, weight in _PM_PROFILE_PATTERNS:
        m = re.search(pattern, text, re.I)
        if m:
            pm_score += weight
            pm_hit = pm_hit or m.group(0)
    if se_score >= 2 and pm_score >= 2:
        return "dual", "软工 + 项管关键词"
    if se_score > pm_score and se_score > 0:
        return "se", f"关键词「{se_hit}」"
    if pm_score > se_score and pm_score > 0:
        return "pm", f"关键词「{pm_hit}」"
    if se_score > 0 and pm_score == 0:
        return "se", f"关键词「{se_hit}」"
    if pm_score > 0 and se_score == 0:
        return "pm", f"关键词「{pm_hit}」"
    return None


# ---- 数值：团队 / 周期 / 进度 / 预算 ------------------------------------

_CN_NUM = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _cn_to_int(text: str) -> int | None:
    s = (text or "").strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)
    if s in _CN_NUM:
        return _CN_NUM[s]
    if s.startswith("十") and len(s) == 2 and s[1] in _CN_NUM:
        return 10 + _CN_NUM[s[1]]
    if len(s) == 2 and s[0] in _CN_NUM and s[1] == "十":
        return _CN_NUM[s[0]] * 10
    if len(s) == 3 and s[0] in _CN_NUM and s[1] == "十" and s[2] in _CN_NUM:
        return _CN_NUM[s[0]] * 10 + _CN_NUM[s[2]]
    if len(s) == 1 and s in "零〇":
        return 0
    return None


def _parse_int_value(raw: str) -> int | None:
    s = _one_line(_strip_md(raw))
    if not s:
        return None
    m = re.search(r"\d+", s)
    if m:
        return int(m.group(0))
    m = re.search(r"[一二两三四五六七八九十]+", s)
    if m:
        return _cn_to_int(m.group(0))
    return None


def _extract_team_size(
    kv: dict[str, list[tuple[str, str]]],
    sections: list[dict[str, Any]],
    text: str,
) -> tuple[tuple[int, str] | None, list[str]]:
    warnings: list[str] = []
    raw = _kv_text(kv, "team_size")
    source = ""
    if raw:
        source = f"字段「{kv['team_size'][0][1]}」"
    if not raw:
        found = _first_section_body(
            sections,
            ["团队与分工", "团队", "分工", "人员", "成员", "小组", "组织", "角色分工", "项目组", "人员安排"],
            exclude=("用户", "角色", "干系人", "目标用户"),
        )
        if found:
            raw, source = found[1], f"章节「{found[0]}」"
    if raw:
        m = re.search(r"(\d{1,3})\s*(?:人|名|位)", raw)
        num: int | None = None
        if m:
            num = int(m.group(1))
        else:
            m2 = re.search(r"([一二两三四五六七八九十]+)\s*(?:人|名|位)", raw)
            if m2:
                num = _cn_to_int(m2.group(1))
            elif re.fullmatch(r"\s*\d{1,3}\s*", raw):
                num = int(raw.strip())
            elif "团队与分工" in source or "分工" in source or "成员" in source or "团队" in source:
                # 从分工列表数人数：如「- 张三：后端开发」
                members: list[str] = []
                for line in raw.split("\n"):
                    s = _strip_md(_strip_bullet(line)).strip()
                    if not s:
                        continue
                    mm = re.match(r"^([\u4e00-\u9fa5A-Za-z]{2,4})\s*[（(：:、\s]", s)
                    if mm and not re.search(r"组长|成员|前端|后端|测试|产品|设计|开发|文档|数据库", mm.group(1)):
                        members.append(mm.group(1))
                if 1 <= len(members) <= 20:
                    num = len(members)
        if num is not None:
            if 1 <= num <= 50:
                return (num, source), warnings
            warnings.append(f"识别到团队人数 {num} 人，超出 1–50 范围，已忽略，请手动填写")
            return None, warnings
    # 全局关键词
    patterns = [
        r"(?:团队|小组|项目组|开发小组|项目团队|成员|组员)(?:人数|规模|共有|共|由|为)?\s*[:：]?\s*(\d{1,3})\s*(?:人|名|位)",
        r"(\d{1,3})\s*(?:人|名|位)\s*(?:团队|小组|项目组|成员|开发|协作|分工|组成|参与|完成)",
        r"(?:共|由)\s*(\d{1,3})\s*(?:人|名|位)\s*(?:组成|参与|开发|完成|协作|分工)",
        r"(\d{1,3})\s*(?:人|名)\s*(?:组成|参与|分工|开发)",
        r"(?:团队|小组|项目组|成员)(?:共|为|由|有)?\s*([一二两三四五六七八九十]+)\s*(?:人|名|位)",
    ]
    for pattern in patterns:
        m = re.search(pattern, text)
        if m:
            raw_num = m.group(1)
            num = _cn_to_int(raw_num) if not raw_num.isdigit() else int(raw_num)
            if num is None:
                continue
            if 1 <= num <= 50:
                return (num, f"关键词「{m.group(0)[:24]}」"), warnings
            warnings.append(f"识别到团队人数 {num} 人，超出 1–50 范围，已忽略，请手动填写")
            return None, warnings
    return None, warnings


_WEEK_UNITS = {"周": 1.0, "星期": 1.0, "个星期": 1.0, "月": 4.0, "个月": 4.0, "学期": 16.0, "学年": 32.0, "天": 1 / 7, "日": 1 / 7}


def _parse_duration_to_weeks(raw: str) -> tuple[int | None, str | None]:
    """把「12 周 / 3 个月 / 8-12 周」解析为周数（区间取上限）。返回 (周数, 区间提示)。"""
    s = _one_line(_strip_md(raw))
    if not s:
        return None, None
    # 含年份的表述多半是日期区间（如“2026年10月下旬至2027年5月”），不能当月数解析
    if re.search(r"\d{4}\s*年", s):
        return None, None
    m = re.search(
        r"(?<![年\d])(\d+(?:\.\d+)?)\s*(?:[-–—~～至到]\s*(\d+(?:\.\d+)?))?\s*(个?星期|周|个月|月|学期|学年|天|日)(?!\s*[上下中]旬)",
        s,
    )
    if m:
        low = float(m.group(1))
        high = float(m.group(2)) if m.group(2) else None
        unit = m.group(3)
        factor = _WEEK_UNITS.get(unit, 1.0)
        value = (high if high is not None else low) * factor
        note = None
        if high is not None:
            note = f"{m.group(1)}–{m.group(2)} {unit}"
        return int(round(value)), note
    m = re.search(r"([一二两三四五六七八九十]+)\s*(?:个)?\s*(周|星期|月|学期)", s)
    if m:
        n = _cn_to_int(m.group(1))
        if n is not None:
            return int(round(n * _WEEK_UNITS.get(m.group(2), 1.0))), None
    m = re.fullmatch(r"\s*(\d{1,3})\s*", s)
    if m:
        return int(m.group(1)), None
    return None, None


def _extract_planned_weeks(
    kv: dict[str, list[tuple[str, str]]],
    sections: list[dict[str, Any]],
    text: str,
) -> tuple[tuple[int, str] | None, list[str]]:
    warnings: list[str] = []
    candidates: list[tuple[str, str, str]] = []  # (raw, source, mode)
    raw = _kv_text(kv, "planned_weeks")
    if raw:
        candidates.append((raw, f"字段「{kv['planned_weeks'][0][1]}」", "kv"))
    for title, body in _section_bodies(
        sections,
        ["周期", "工期", "计划", "时间安排", "时间计划", "进度", "里程碑", "实施", "排期", "项目安排"],
        exclude=("进度管理", "成本管理", "范围管理", "干系人", "沟通管理", "采购管理", "项目计划书"),
    ):
        candidates.append((body, f"章节「{title}」", "section"))
    seen_sources: set[str] = set()
    for raw_text, source, mode in candidates:
        if source in seen_sources:
            continue
        seen_sources.add(source)
        # 章节正文常含日期（“2026年10月下旬…”），不能当“10 个月”解析；只对字段值直接解析
        value, range_note = _parse_duration_to_weeks(raw_text) if mode == "kv" else (None, None)
        if value is None:
            # 在章节正文里找「共 N 周 / 周期 N 周 / 为期 N 周」
            m = re.search(
                r"(?:共|总|总计|计划|周期|工期|时长|持续|开发|总工期|为期|项目周期|总周期)\s*(?:为|是|约|共|：|:)?\s*(\d+(?:\.\d+)?)\s*(?:[-–—~～至到]\s*(\d+(?:\.\d+)?))?\s*(个?星期|周|个月|月|学期|学年)",
                raw_text,
            )
            if not m:
                m = re.search(
                    r"(\d+(?:\.\d+)?)\s*(?:[-–—~～至到]\s*(\d+(?:\.\d+)?))?\s*(个?星期|周|个月|月|学期|学年)\s*(?:完成|内|左右|时间|周期|工期|项目|开发|交付)",
                    raw_text,
                )
            if not m:
                # 进度安排里没有“共 N 周”，但给出了起止年月（如 2026年10月—2027年5月）
                if mode == "section" and re.search(r"进度|安排|时间|计划|排期", source):
                    dates = re.findall(r"(\d{4})\s*年\s*(\d{1,2})\s*月", raw_text)
                    if len(dates) >= 2:
                        y1, m1 = int(dates[0][0]), int(dates[0][1])
                        y2, m2 = int(dates[-1][0]), int(dates[-1][1])
                        months = (y2 - y1) * 12 + (m2 - m1)
                        if months > 0:
                            value = int(round(months * 4.345))
                            if 1 <= value <= 104:
                                warnings.append(
                                    f"由进度安排中的日期范围（{y1}年{m1}月–{y2}年{m2}月）推算计划周数约 {value} 周，请核对"
                                )
                                return (value, source), warnings
                continue
            low = float(m.group(1))
            high = float(m.group(2)) if m.group(2) else None
            unit = m.group(3)
            value = int(round((high if high is not None else low) * _WEEK_UNITS.get(unit, 1.0)))
            range_note = f"{m.group(1)}–{m.group(2)} {unit}" if high is not None else None
            source = source if mode == "kv" else f"章节「{source.strip('章节「」')}」"
        if range_note:
            warnings.append(f"检测到周期范围 {range_note}，已按上限填写 {value} 周，请核对")
        if 1 <= value <= 104:
            return (value, source), warnings
        warnings.append(f"识别到周期 {value} 周，超出 1–104 范围，已忽略，请手动填写")
        return None, warnings
    # 全局兜底：排除「当前第 N 周」等已进行表述后，找「N 周」
    stripped = re.sub(r"当前(?:为|是|处于|进度)?\s*第?\s*\d{1,3}\s*周", " ", text)
    stripped = re.sub(r"(?:已进行|已经进行|已开发|目前已|现已|目前是|现在是|进入)\s*第?\s*\d{1,3}\s*周", " ", stripped)
    stripped = re.sub(r"第\s*\d{1,3}\s*周", " ", stripped)
    m = re.search(
        r"(?<![年\d])(\d+(?:\.\d+)?)\s*(?:[-–—~～至到]\s*(\d+(?:\.\d+)?))?\s*(个?星期|周|个月|月|学期)(?!\s*[上下中]旬)",
        stripped,
    )
    if m:
        low = float(m.group(1))
        high = float(m.group(2)) if m.group(2) else None
        unit = m.group(3)
        value = int(round((high if high is not None else low) * _WEEK_UNITS.get(unit, 1.0)))
        if high is not None:
            warnings.append(f"检测到周期范围 {m.group(1)}–{m.group(2)} {unit}，已按上限填写 {value} 周，请核对")
        if 1 <= value <= 104:
            return (value, f"关键词「{m.group(0)[:24]}」"), warnings
        warnings.append(f"识别到周期 {value} 周，超出 1–104 范围，已忽略，请手动填写")
    return None, warnings


def _extract_elapsed(
    kv: dict[str, list[tuple[str, str]]],
    sections: list[dict[str, Any]],
    text: str,
) -> tuple[tuple[int, str] | None, list[str]]:
    warnings: list[str] = []
    raw = _kv_text(kv, "elapsed_weeks")
    if raw:
        num = _parse_int_value(raw)
        if num is None:
            m = re.search(r"第?\s*(\d{1,3})\s*周?", raw)
            if m:
                num = int(m.group(1))
        if num is not None:
            if 0 <= num <= 104:
                return (num, f"字段「{kv['elapsed_weeks'][0][1]}」"), warnings
            warnings.append(f"识别到当前周 {num}，超出 0–104 范围，已忽略，请手动填写")
            return None, warnings
    patterns = [
        r"当前(?:为|是|处于|进度|阶段)?\s*(?:第)?\s*(\d{1,3})\s*周",
        r"当前周(?:数)?\s*(?:为|是|：|:)?\s*(\d{1,3})",
        r"(?:已进行|已经进行|已开发|已开展|目前已|现已|目前是|现在是|进入|进行到)\s*第?\s*(\d{1,3})\s*周",
        r"第\s*(\d{1,3})\s*周\s*(?:了|当前|进度|阶段)",
        r"进度\s*(?:为|是|：|:)?\s*第\s*(\d{1,3})\s*周",
    ]
    for pattern in patterns:
        m = re.search(pattern, text)
        if not m:
            continue
        num = int(m.group(1))
        if 0 <= num <= 104:
            return (num, f"关键词「{m.group(0)[:24]}」"), warnings
        warnings.append(f"识别到当前周 {num}，超出 0–104 范围，已忽略，请手动填写")
        return None, warnings
    return None, warnings


def _extract_percent(
    kv: dict[str, list[tuple[str, str]]],
    text: str,
) -> tuple[tuple[int, str] | None, list[str]]:
    warnings: list[str] = []
    raw = _kv_text(kv, "percent_complete")
    if raw:
        m = re.search(r"(\d{1,3}(?:\.\d+)?)\s*%?", raw)
        if m:
            value = int(round(float(m.group(1))))
            if 0 <= value <= 100:
                return (value, f"字段「{kv['percent_complete'][0][1]}」"), warnings
            warnings.append(f"识别到完成度 {value}%，超出 0–100 范围，已忽略，请手动填写")
            return None, warnings
    patterns = [
        r"(?:当前)?(?:完成度|完成比例|完成进度|进度|已完成|完成|做完)\s*(?:为|达|达到|约|约为|：|:)?\s*(\d{1,3}(?:\.\d+)?)\s*%",
        r"(\d{1,3}(?:\.\d+)?)\s*%\s*(?:的)?(?:工作|任务|功能|内容|模块)?\s*(?:已)?(?:完成|进度)",
        r"(?:当前)?(?:完成度|完成比例|进度)\s*(?:为|是|：|:)?\s*(\d{1,3}(?:\.\d+)?)(?!\s*%)(?:\s*[，。；;\n]|$)",
    ]
    for pattern in patterns:
        m = re.search(pattern, text)
        if not m:
            continue
        value = int(round(float(m.group(1))))
        if 0 <= value <= 100:
            return (value, f"关键词「{m.group(0)[:24]}」"), warnings
        warnings.append(f"识别到完成度 {value}%，超出 0–100 范围，已忽略，请手动填写")
        return None, warnings
    return None, warnings


def _parse_amount(raw: str, unit_hint: int | None = None) -> tuple[float | None, str | None, str]:
    """解析金额：返回 (金额元, 区间提示, 单位说明)。"""
    s = _one_line(_strip_md(raw))
    if not s:
        return None, None, ""
    if re.search(r"无预算|零预算|没有预算|预算为\s*0\b", s):
        return 0.0, None, "无预算"
    # 逗号千分位
    s2 = re.sub(r"(?<=\d),(?=\d{3}\b)", "", s)
    m = re.search(
        r"[¥￥]?\s*(\d+(?:\.\d+)?)\s*(?:[-–—~～至到]\s*[¥￥]?\s*(\d+(?:\.\d+)?))?\s*(万元|万|千元|千|[kK](?![A-Za-z])|元|块|rmb|RMB)?",
        s2,
    )
    if not m:
        return None, None, ""
    low = float(m.group(1))
    high = float(m.group(2)) if m.group(2) else None
    unit = m.group(3) or ""
    factor = 1.0
    unit_desc = ""
    if "万" in unit:
        factor = 10000.0
        unit_desc = "万元"
    elif "千" in unit or unit in ("k", "K"):
        factor = 1000.0
        unit_desc = "千元"
    elif unit_hint:
        factor = float(unit_hint)
        unit_desc = "万元" if unit_hint == 10000 else "千元"
    value = (high if high is not None else low) * factor
    note = None
    if high is not None:
        note = f"{m.group(1)}–{m.group(2)}{unit or unit_desc or '元'}"
    return round(value, 2), note, unit_desc


def _extract_budget(
    kv: dict[str, list[tuple[str, str]]],
    sections: list[dict[str, Any]],
    text: str,
) -> tuple[tuple[float, str] | None, list[str]]:
    warnings: list[str] = []
    candidates: list[tuple[str, str, int | None]] = []
    if kv.get("budget"):
        for value, raw_label in kv["budget"]:
            if value:
                candidates.append((value, f"字段「{raw_label}」", _label_unit_hint(raw_label)))
    for title, body in _section_bodies(
        sections,
        ["预算", "经费", "资金", "成本预算", "费用", "BAC"],
        exclude=("成本管理", "实际成本", "预算管理"),
    ):
        candidates.append((body, f"章节「{title}」", None))
    for raw_text, source, unit_hint in candidates:
        if source.startswith("字段"):
            amount, note, desc = _parse_amount(raw_text, unit_hint)
            if amount is None:
                continue
        else:
            m = re.search(
                r"(?:预算|经费|总预算|预算总额|BAC|成本预算|项目经费|资金)\s*(?:为|是|约|：|:|（[^）]*）)?\s*(?:不超过|上限|约|共|总计|合计|约合|大约)?\s*[¥￥]?\s*([\d,]+(?:\.\d+)?)\s*(?:[-–—~～至到]\s*[\d,]+(?:\.\d+)?)?\s*(万元|万|千元|千|[kK](?![A-Za-z])|元|块)?",
                raw_text,
            )
            if not m:
                m = re.search(r"[¥￥]\s*([\d,]+(?:\.\d+)?)", raw_text)
            if not m:
                m = re.search(r"([\d,]+(?:\.\d+)?)\s*(万元|万|千元|元|块)\s*(?:的)?(?:预算|经费)", raw_text)
            if not m:
                continue
            amount, note, desc = _parse_amount(m.group(1) + (m.group(3) if m.lastindex and m.lastindex >= 3 and m.group(3) else ""), unit_hint)
            if amount is None:
                continue
        if note:
            warnings.append(f"检测到预算区间 {note}，已按上限填写 {amount:g} 元，请核对")
        if 0 <= amount <= 100_000_000:
            return (float(amount), source), warnings
        warnings.append(f"识别到预算 {amount:g} 元，超出 0–100000000 范围，已忽略，请手动填写")
        return None, warnings
    # 全局兜底
    patterns = [
        r"(?:项目预算|总预算|预算总额|预算|经费|BAC|成本预算|项目经费)\s*(?:为|是|约|：|:|（[^）]*）)?\s*(?:不超过|上限|约|共|总计|合计|约合|大约)?\s*[¥￥]?\s*([\d,]+(?:\.\d+)?)\s*(万元|万|千元|千|[kK](?![A-Za-z])|元|块)?",
        r"[¥￥]\s*([\d,]+(?:\.\d+)?)\s*(万元|万|千元|元|块)?",
        r"([\d,]+(?:\.\d+)?)\s*(万元|万|千元|元|块)\s*(?:的)?(?:预算|经费|总预算)",
    ]
    for pattern in patterns:
        m = re.search(pattern, text)
        if not m:
            continue
        amount, note, desc = _parse_amount(m.group(0))
        if amount is None:
            continue
        if note:
            warnings.append(f"检测到预算区间 {note}，已按上限填写 {amount:g} 元，请核对")
        if 0 <= amount <= 100_000_000:
            return (float(amount), f"关键词「{m.group(0)[:26]}」"), warnings
        warnings.append(f"识别到预算 {amount:g} 元，超出 0–100000000 范围，已忽略，请手动填写")
        return None, warnings
    return None, warnings


def _extract_actual_cost(
    kv: dict[str, list[tuple[str, str]]],
    sections: list[dict[str, Any]],
    text: str,
) -> tuple[tuple[float, str] | None, list[str]]:
    warnings: list[str] = []
    candidates: list[tuple[str, str, int | None]] = []
    if kv.get("actual_cost"):
        for value, raw_label in kv["actual_cost"]:
            if value:
                candidates.append((value, f"字段「{raw_label}」", _label_unit_hint(raw_label)))
    for title, body in _section_bodies(
        sections,
        ["实际成本", "实际支出", "已花费", "已支出", "成本执行", "实际花费", "已投入", "成本发生"],
        exclude=("成本管理",),
    ):
        candidates.append((body, f"章节「{title}」", None))
    for raw_text, source, unit_hint in candidates:
        if source.startswith("字段"):
            amount, note, desc = _parse_amount(raw_text, unit_hint)
        else:
            m = re.search(
                r"(?:实际成本|实际支出|已花费|已支出|实际花费|已投入|累计成本|已用成本|AC)\s*(?:为|是|约|：|:|（[^）]*）)?\s*[¥￥]?\s*([\d,]+(?:\.\d+)?)\s*(万元|万|千元|千|[kK](?![A-Za-z])|元|块)?",
                raw_text,
            )
            if not m:
                continue
            amount, note, desc = _parse_amount(m.group(0), unit_hint)
        if amount is None:
            continue
        if 0 <= amount <= 100_000_000:
            return (float(amount), source), warnings
        warnings.append(f"识别到实际成本 {amount:g} 元，超出 0–100000000 范围，已忽略，请手动填写")
        return None, warnings
    patterns = [
        r"(?:实际成本|实际支出|已花费|已支出|实际花费|已投入|累计成本|已用成本|AC)\s*(?:为|是|约|：|:|（[^）]*）)?\s*[¥￥]?\s*([\d,]+(?:\.\d+)?)\s*(万元|万|千元|千|[kK](?![A-Za-z])|元|块)?",
        r"([\d,]+(?:\.\d+)?)\s*(万元|万|千元|元|块)\s*(?:的)?(?:实际成本|实际支出|已花费|已投入)",
    ]
    for pattern in patterns:
        m = re.search(pattern, text)
        if not m:
            continue
        amount, note, desc = _parse_amount(m.group(0))
        if amount is None:
            continue
        if 0 <= amount <= 100_000_000:
            return (float(amount), f"关键词「{m.group(0)[:26]}」"), warnings
        warnings.append(f"识别到实际成本 {amount:g} 元，超出 0–100000000 范围，已忽略，请手动填写")
        return None, warnings
    return None, warnings


# ---- 扩展事实：约束 / 验收 / 风险 / 敏感字段 / 外部依赖 / 里程碑 / 交付物 ----

_SENTENCE_FACT_RULES: dict[str, dict[str, Any]] = {
    "constraints": {
        "section": ["约束", "限制条件", "边界条件", "前提条件", "假设条件", "关键约束", "技术约束"],
        "exclude": ("约束管理",),
        "pattern": r"必须|不得|禁止|不能|不允许|务必|须(?!知)|仅支持|仅限|不超过|不得超过|不少于|至少|上限|下限|约束|限制|兼容|不得低于|不低于",
        "sep": "；",
        "max_sentences": 6,
    },
    "acceptance_criteria": {
        "section": ["验收", "考核标准", "评分标准", "评分点", "评审标准", "交付标准", "评价标准", "考核要求"],
        "exclude": ("验收管理",),
        "pattern": r"验收|考核|评分|评审|达标|通过测试|测试通过|可演示|功能完整|需支持.*答辩|答辩演示|答辩",
        "sep": "；",
        "max_sentences": 6,
    },
    "risks": {
        "section": ["风险", "风险分析", "风险评估", "风险与应对", "风险点", "潜在风险", "主要风险", "难点", "挑战"],
        "exclude": ("风险管理", "风险应对计划"),
        "pattern": r"风险|隐患|挑战|难点|瓶颈|延期|不确定|数据泄露|安全漏洞|性能下降|不可用|依赖.*版本",
        "sep": "；",
        "max_sentences": 6,
    },
    "sensitive_fields": {
        "section": ["数据敏感字段", "敏感字段", "敏感数据", "敏感信息", "脱敏字段", "隐私字段", "隐私数据", "涉及敏感信息", "需脱敏字段", "数据脱敏"],
        "exclude": ("敏感级别", "敏感等级", "敏感度", "脱敏级别", "数据分级"),
        "pattern": r"敏感字段|敏感信息|敏感数据|隐私字段|脱敏字段|涉及.*(?:个人信息|隐私|身份证|手机号|银行卡)|身份证|手机号|银行卡|密码|住址|定位信息|支付信息|健康|病历|人脸",
        "sep": "；",
        "max_sentences": 6,
    },
    "external_dependencies": {
        "section": ["外部依赖", "外部服务", "第三方", "外部接口", "外部系统", "依赖服务", "外部资源", "第三方服务", "第三方接口", "第三方依赖", "外部依赖服务"],
        "exclude": (),
        "pattern": r"第三方|外部接口|外部服务|外部系统|短信|邮件|对象存储|OSS|云存储|地图|微信登录|OAuth|支付网关|支付接口|支付渠道|实名认证|CDN|推送服务|消息队列|Redis|Kafka|RabbitMQ",
        "sep": "；",
        "max_sentences": 6,
    },
    "deliverables": {
        "section": ["交付物", "交付清单", "交付成果", "交付内容", "产出物", "成果清单", "提交物", "输出物", "最终交付", "提交内容", "提交材料", "交付材料", "交付"],
        "exclude": ("交付标准", "验收", "评分", "评审"),
        "pattern": r"交付物|交付清单|交付成果|交付内容|提交物|提交材料|成果清单|最终交付|需提交|需交付|提交以下|交付以下|答辩演示|答辩\s*PPT|答辩材料|课程报告|项目报告|源码|源代码|测试报告|需求规格说明书|设计说明书|用户手册|部署文档|README",
        "sep": "、",
        "max_sentences": 8,
    },
}


def _fact_from_section(raw_value: str, sep: str) -> list[str]:
    """把章节/字段正文拆成事实条目（列表项优先）。"""
    items: list[str] = []
    for raw in raw_value.split("\n"):
        line = raw.strip()
        if not line:
            continue
        if _is_form_option_line(line):
            continue
        if "|" in line:
            cells = [c.strip() for c in line.split("|") if c.strip()]
            if not cells or cells[0] in _TABLE_HEADER_WORDS:
                continue
            items.append(_one_line("：".join(cells)))
            continue
        s = _strip_md(_strip_bullet(line)).strip()
        if not s:
            continue
        s = _trim_punct(s)
        if s:
            items.append(s)
    return items


_FORM_OPTION_RE = re.compile(r"[囗□☐☑☒]")


def _is_form_option_line(text: str) -> bool:
    """表单复选框行（如开题报告的选题类型/来源）不是项目事实。"""
    return bool(_FORM_OPTION_RE.search(text or ""))


def _extract_fact(
    key: str,
    kv: dict[str, list[tuple[str, str]]],
    sections: list[dict[str, Any]],
    text: str,
) -> tuple[str, str] | None:
    spec = _SENTENCE_FACT_RULES[key]
    sep: str = spec["sep"]
    raw_value = _kv_text(kv, key, sep="\n")
    source = ""
    if raw_value:
        source = f"字段「{kv[key][0][1]}」"
    else:
        found = _first_section_body(sections, spec["section"], exclude=tuple(spec.get("exclude", ())))
        if found:
            title, body = found
            raw_value = body
            source = f"章节「{title}」"
    if raw_value:
        items = _fact_from_section(raw_value, sep)
        if items:
            joined = sep.join(_dedup(items))
            return joined, source
    # 句子扫描
    pattern = re.compile(spec["pattern"])
    hits: list[str] = []
    for sent in _sentences(text):
        if _is_form_option_line(sent):
            continue
        if key == "acceptance_criteria" and re.search(r"\d{4}\s*年|\d{1,2}\s*月|第\s*\d+\s*周", sent):
            # 进度安排里的“完成…”不是验收标准
            continue
        if key == "sensitive_fields" and re.search(r"敏感级别|敏感等级|敏感度|敏感程度|数据分级", sent):
            # 敏感级别枚举不是“敏感字段”清单
            continue
        if pattern.search(sent):
            hits.append(sent)
        if len(hits) >= int(spec.get("max_sentences", 6)):
            break
    if hits:
        return sep.join(_dedup(hits)), "事实关键词"
    return None


def _extract_milestones(
    kv: dict[str, list[tuple[str, str]]],
    sections: list[dict[str, Any]],
    text: str,
) -> tuple[str, str] | None:
    raw_value = _kv_text(kv, "milestones", sep="\n")
    source = ""
    if raw_value:
        source = f"字段「{kv['milestones'][0][1]}」"
    else:
        found = _first_section_body(
            sections,
            ["里程碑", "阶段计划", "进度计划", "项目计划", "时间计划", "实施计划", "进度安排", "开发计划", "时间安排", "阶段安排", "项目进度", "阶段划分", "项目排期"],
            exclude=("进度管理", "成本管理", "范围管理"),
        )
        if found:
            raw_value, source = found[1], f"章节「{found[0]}」"
    if raw_value:
        items = _fact_from_section(raw_value, "；")
        if items:
            return "；".join(_dedup(items)), source
    pattern = re.compile(r"第\s*\d+\s*周|里程碑|阶段目标|交付节点|截止|DDL|M\d|月\s*\d+\s*日|\d{1,2}月\d{1,2}日")
    hits = [
        s for s in _sentences(text)
        if pattern.search(s) and not re.search(r"当前周|当前进度|当前完成|现阶段", s)
    ][:8]
    if hits:
        return "；".join(_dedup(hits)), "里程碑关键词"
    return None


# ---------------------------------------------------------------------------
# 结果汇总
# ---------------------------------------------------------------------------

_FIELD_ORDER = list(registry.PROJECT_META_FIELDS) + list(_FACT_KEYS)


def _enum_display(field: str, value: Any) -> str:
    if field in _ENUM_DISPLAY:
        return _ENUM_DISPLAY[field].get(str(value), str(value))
    return str(value)


def _short_stack(field: str, value: str) -> str:
    return _STACK_SHORT.get(field, {}).get(value, _enum_display(field, value))


def _detect_fields(text: str, filename: str) -> tuple[dict[str, Any], list[dict[str, Any]], list[str], int]:
    """规则抽取主流程。返回 (fields, detected, warnings, sections_count)。"""
    lines = text.split("\n")
    sections = _split_sections(lines)
    headings = [s for s in sections if s["title"]]
    sections_count = len(headings) if headings else (1 if text.strip() else 0)
    kv = _parse_kv(lines)

    fields: dict[str, Any] = {}
    warnings: list[str] = []
    entries: dict[str, dict[str, Any]] = {}

    def put(field: str, value: Any, source: str, *, display: str | None = None) -> None:
        if value is None or value == "":
            return
        label = _FACT_LABELS.get(field, registry.FIELD_LABELS.get(field, field))
        entry: dict[str, Any] = {
            "field": field,
            "label": label,
            "value": value,
            "source": source,
            "display": display if display is not None else _enum_display(field, value),
        }
        fields[field] = value
        entries[field] = entry

    def put_text(field: str, value: str, source: str, *, limit: int | None = None) -> None:
        limit = limit if limit is not None else _TEXT_LIMITS.get(field, _TEXT_LIMIT_DEFAULT)
        clipped, was_clipped = _clip(value, limit)
        if not clipped:
            return
        if was_clipped:
            warnings.append(f"{registry.FIELD_LABELS.get(field, _FACT_LABELS.get(field, field))}超过 {limit} 字，已截断，请核对")
        put(field, clipped, source)

    # 1. 项目名称
    name_hit = _extract_name(kv, sections, lines, filename)
    if name_hit:
        name_value, name_source, _need_trunc = name_hit
        put_text("name", name_value, name_source, limit=_TEXT_LIMITS["name"])
    else:
        warnings.append("未找到项目名称，请手动填写")

    # 2. 项目类型
    type_hit = _extract_project_type(kv, sections, text)

    # 3. 课程 / 标准档位
    profile_hit = _extract_course_profile(kv, sections, text)
    if profile_hit:
        profile_value, profile_source = profile_hit
        put("course_profile", profile_value, profile_source)
    if type_hit:
        put("project_type", type_hit[0], type_hit[1])
    elif profile_hit:
        # 有课程档位但没写项目类型：课程设计场景下推断为 course
        put("project_type", "course", "由课程档位推断")
    else:
        warnings.append("未识别到项目类型与课程档位，请手动选择")

    # 4. 背景与目标
    desc_hit = _extract_description(kv, sections, lines)
    if desc_hit:
        put_text("description", desc_hit[0], desc_hit[1], limit=_TEXT_LIMITS["description"])
    else:
        warnings.append("未找到项目背景与目标，请手动填写")

    # 5. 一句话简介（兼容别名，非 registry 字段）
    tagline_val = _kv_text(kv, "tagline")
    if not tagline_val:
        found = _first_section_body(sections, ["一句话", "项目定位", "标语", "slogan", "副标题", "口号"])
        if found:
            tagline_val = _section_plain_text(found[1])
    if tagline_val:
        tagline_val, was_clipped = _clip(_trim_punct(_one_line(tagline_val)), 200)
        if tagline_val:
            fields["tagline"] = tagline_val

    # 6. 目标用户
    users_hit = _extract_target_users(kv, sections, text)
    if users_hit:
        put_text("target_users", users_hit[0], users_hit[1], limit=_TEXT_LIMITS["target_users"])

    # 7. 核心范围 / 模块
    scope_hit = _extract_scope(kv, sections, text)
    if scope_hit:
        put_text("scope", scope_hit[0], scope_hit[1], limit=_TEXT_LIMITS["scope"])

    # 8. 业务实体
    entities_hit = _extract_entities(kv, sections, text)
    if entities_hit:
        put_text("entities", entities_hit[0], entities_hit[1], limit=_TEXT_LIMITS["entities"])

    # 9. 技术栈
    stack, stack_warnings = _extract_stack(kv, sections, text)
    warnings.extend(stack_warnings)
    for field in ("frontend_stack", "backend_stack", "database", "diagram_tool", "deployment"):
        if field in stack:
            value, source = stack[field]
            put(field, value, source)

    # 10. 团队人数
    team_hit, team_warnings = _extract_team_size(kv, sections, text)
    warnings.extend(team_warnings)
    if team_hit:
        put("team_size", team_hit[0], team_hit[1], display=str(team_hit[0]))

    # 11. 计划周数
    planned_hit, planned_warnings = _extract_planned_weeks(kv, sections, text)
    warnings.extend(planned_warnings)
    if planned_hit:
        put("planned_weeks", planned_hit[0], planned_hit[1], display=f"{planned_hit[0]} 周")

    # 12. 当前周
    elapsed_hit, elapsed_warnings = _extract_elapsed(kv, sections, text)
    warnings.extend(elapsed_warnings)
    if elapsed_hit:
        elapsed_value = elapsed_hit[0]
        if planned_hit and elapsed_value > planned_hit[0]:
            warnings.append(
                f"当前周（{elapsed_value}）大于计划周数（{planned_hit[0]}），已按计划周数修正为 {planned_hit[0]}"
            )
            elapsed_value = planned_hit[0]
        put("elapsed_weeks", elapsed_value, elapsed_hit[1], display=f"第 {elapsed_value} 周")

    # 13. 完成度
    percent_hit, percent_warnings = _extract_percent(kv, text)
    warnings.extend(percent_warnings)
    if percent_hit:
        put("percent_complete", percent_hit[0], percent_hit[1], display=f"{percent_hit[0]}%")

    # 14. 预算
    budget_hit, budget_warnings = _extract_budget(kv, sections, text)
    warnings.extend(budget_warnings)
    budget_value: float | None = None
    if budget_hit:
        budget_value = budget_hit[0]
        put("budget", budget_value, budget_hit[1], display=f"{budget_value:g} 元")

    # 15. 实际成本（跨字段：必须 ≤ 预算；没有预算则忽略并要求手工填写）
    actual_hit, actual_warnings = _extract_actual_cost(kv, sections, text)
    warnings.extend(actual_warnings)
    if actual_hit:
        actual_value = actual_hit[0]
        if budget_value is None:
            warnings.append(
                f"识别到实际成本 {actual_value:g} 元，但未找到预算（BAC），已忽略实际成本，请手动填写预算后再填实际成本"
            )
        else:
            if actual_value > budget_value:
                warnings.append(
                    f"实际成本（{actual_value:g} 元）大于预算（{budget_value:g} 元）；已保留实际成本（AC 允许大于 BAC，将体现为成本超支），请核对"
                )
            put("actual_cost", actual_value, actual_hit[1], display=f"{actual_value:g} 元")

    # 16. 合规要求
    compliance_hit = _extract_compliance(kv, sections, text)
    if compliance_hit:
        put_text("compliance", compliance_hit[0], compliance_hit[1], limit=_TEXT_LIMITS["compliance"])

    # 17. 敏感级别
    sensitivity_hit = _extract_sensitivity(kv, sections, text)
    if sensitivity_hit:
        put("sensitivity_level", sensitivity_hit[0], sensitivity_hit[1])

    # 18. 扩展事实
    facts: dict[str, tuple[str, str]] = {}
    for key in ("constraints", "acceptance_criteria", "risks", "sensitive_fields", "external_dependencies"):
        hit = _extract_fact(key, kv, sections, text)
        if hit:
            facts[key] = hit
    milestones_hit = _extract_milestones(kv, sections, text)
    if milestones_hit:
        facts["milestones"] = milestones_hit
    deliveries_hit = _extract_fact("deliverables", kv, sections, text)
    if deliveries_hit:
        facts["deliverables"] = deliveries_hit
    for key in _FACT_KEYS:
        if key not in facts:
            continue
        value, source = facts[key]
        limit = _FACT_LIMITS[key]
        clipped, was_clipped = _clip(value, limit)
        if not clipped:
            continue
        if was_clipped:
            warnings.append(f"{_FACT_LABELS[key]}内容较长，已截断为 {limit} 字，请核对")
        put(key, clipped, source)

    # 19. 额外要求（显式字段/章节优先；否则由 验收/交付/约束 自动汇总）
    extra_raw = _kv_text(kv, "extra_requirements", sep="\n")
    extra_source = ""
    if extra_raw:
        extra_source = f"字段「{kv['extra_requirements'][0][1]}」"
    else:
        found = _first_section_body(
            sections,
            ["额外要求", "其他要求", "加分项", "附加要求", "特别要求", "扩展要求", "创新点", "亮点", "扩展需求", "附加需求", "其他需求"],
        )
        if found:
            extra_raw, extra_source = found[1], f"章节「{found[0]}」"
    if extra_raw:
        items = _fact_from_section(extra_raw, "；")
        if items:
            put_text("extra_requirements", "；".join(_dedup(items)), extra_source, limit=_TEXT_LIMITS["extra_requirements"])
    if "extra_requirements" not in fields and facts:
        parts: list[str] = []
        if "acceptance_criteria" in facts:
            parts.append("验收标准：" + facts["acceptance_criteria"][0])
        if "deliverables" in facts:
            parts.append("交付物：" + facts["deliverables"][0])
        if "constraints" in facts:
            parts.append("关键约束：" + facts["constraints"][0])
        if parts:
            put_text("extra_requirements", "；".join(parts), "自动汇总（验收/交付/约束）", limit=_TEXT_LIMITS["extra_requirements"])

    # 20. 补充信息 raw_notes（显式备注 + 扩展事实汇总；自动脱敏由后续流程处理）
    notes_parts: list[str] = []
    explicit_notes = _kv_text(kv, "raw_notes", sep="；")
    if not explicit_notes:
        found = _first_section_body(sections, ["备注", "补充信息", "补充说明", "其他说明", "其他备注"])
        if found:
            explicit_notes = _section_plain_text(found[1])
    if explicit_notes:
        notes_parts.append(explicit_notes.strip("；;。 "))
    for key in ("risks", "sensitive_fields", "external_dependencies", "milestones", "constraints", "deliverables", "acceptance_criteria"):
        if key in facts:
            notes_parts.append(f"{_FACT_LABELS[key]}：{facts[key][0]}")
    if notes_parts:
        raw_notes = "\n".join(p for p in notes_parts if p).strip()
        put_text("raw_notes", raw_notes, "汇总备注", limit=_TEXT_LIMITS["raw_notes"])

    return fields, list(entries.values()), warnings, sections_count


def _finalize_fields(
    fields: dict[str, Any],
    entries: list[dict[str, Any]],
    warnings: list[str],
) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    """默认值、兼容别名与 detected 排序。"""
    # 技术栈默认值
    stack_fields = ("frontend_stack", "backend_stack", "database", "deployment")
    missing_stack = [f for f in stack_fields if f not in fields]
    if len(missing_stack) == len(stack_fields):
        for field, value in _DEFAULT_STACK.items():
            fields[field] = value
            entries.append(
                {
                    "field": field,
                    "label": registry.FIELD_LABELS.get(field, field),
                    "value": value,
                    "source": "默认示例栈",
                    "display": _enum_display(field, value),
                }
            )
        warnings.append(_DEFAULT_STACK_WARNING)

    # 兼容别名（不进入 detected；供前端/HTTP 层直接映射旧字段名）
    if "description" in fields:
        fields.setdefault("background", fields["description"])
    if "scope" in fields:
        fields.setdefault("scope_modules", fields["scope"])
    if "planned_weeks" in fields:
        fields.setdefault("duration_weeks", fields["planned_weeks"])
    if "course_profile" in fields:
        fields.setdefault("course_track", _enum_display("course_profile", fields["course_profile"]))
        fields.setdefault("course_standard", fields["course_profile"])
    if any(k in fields for k in ("frontend_stack", "backend_stack", "database", "deployment")):
        parts = [
            _short_stack(k, fields[k])
            for k in ("frontend_stack", "backend_stack", "database", "deployment")
            if k in fields
        ]
        if parts:
            fields["tech_stack"] = " + ".join(parts)

    # detected 排序：registry 字段顺序 → 扩展事实顺序
    order = {name: index for index, name in enumerate(_FIELD_ORDER)}
    entries.sort(key=lambda item: order.get(item["field"], 999))
    # 去重（按 field 保留首次出现）
    seen: set[str] = set()
    deduped: list[dict[str, Any]] = []
    for entry in entries:
        if entry["field"] in seen:
            continue
        seen.add(entry["field"])
        deduped.append(entry)
    return fields, deduped, warnings


def analyze(filename: str, raw: bytes) -> dict[str, Any]:
    """分析文档并抽取项目字段（纯函数：不访问 store / 网络 / 模型）。

    返回::

        {"filename", "format", "stats": {"chars","words","lines","sections","filled","total_fields"},
         "fields": {...registry 22 字段 + 兼容别名 + 扩展事实...},
         "detected": [{"field","label","value","source","display"}...],
         "missing": [{"field","label"}...], "warnings": [...], "summary": "..."}

    - ``fields`` 只包含识别到的字段（枚举为 registry 合法 value、数值在合法区间内），
      未识别字段不出现（由前端/HTTP 层合并默认值或让用户补填）；
    - ``missing`` 为 20 个必填字段（22 字段去掉 raw_notes / extra_requirements）中未识别到的；
    - 技术栈整体未识别时填入示例栈并给出 warning。
    """
    safe = secure.safe_filename(filename or "upload.bin")
    extracted = extract_text(safe, raw)
    text = extracted["text"]
    fmt = extracted["format"]
    warnings: list[str] = list(extracted["warnings"])

    # 源文档脱敏巡检：只回报类型/掩码预览，不回传原始敏感值，也不写入项目字段。
    pii_findings: list[dict[str, Any]] = []
    try:
        _, pii_findings = masking_engine.mask_text(text)
    except Exception:
        pii_findings = []
    pii_types: dict[str, int] = {}
    for finding in pii_findings:
        kind = str(finding.get("type") or "敏感信息")
        pii_types[kind] = pii_types.get(kind, 0) + 1
    pii = {
        "count": len(pii_findings),
        "types": pii_types,
        "previews": [finding.get("masked", "") for finding in pii_findings][:8],
    }
    if pii_findings:
        detail = "、".join(f"{kind}×{count}" for kind, count in pii_types.items())
        warnings.append(f"检测到 {len(pii_findings)} 处敏感信息（{detail}），已脱敏且不会写入提示词")

    try:
        fields, entries, detect_warnings, sections_count = _detect_fields(text, safe)
    except Exception as exc:  # 规则抽取的兜底：绝不让异常文档导致 500
        fields, entries = {}, []
        detect_warnings = [f"字段自动识别遇到异常（{type(exc).__name__}），已返回基础结果，请手动填写"]
        sections_count = 1 if text.strip() else 0
    warnings.extend(detect_warnings)
    fields, entries, warnings = _finalize_fields(fields, entries, warnings)

    stats = {
        "chars": len(text),
        "words": len(re.findall(r"[\u4e00-\u9fff]", text)) + len(re.findall(r"[A-Za-z0-9_]+", text)),
        "lines": sum(1 for line in text.split("\n") if line.strip()),
        "sections": sections_count,
        "filled": sum(1 for f in registry.PROJECT_META_FIELDS if fields.get(f) not in (None, "", [])),
        "total_fields": len(registry.PROJECT_META_FIELDS),
    }
    missing = [
        {"field": field, "label": registry.FIELD_LABELS.get(field, field)}
        for field in _REQUIRED_FIELDS
        if fields.get(field) in (None, "", [])
    ]
    if missing:
        warnings.append(f"仍有 {len(missing)} 个必填字段未识别，请核对补充后再创建项目")
    summary = f"从《{safe}》识别 {stats['filled']}/{stats['total_fields']} 个字段，可继续编辑后创建。"
    if len(summary) > 200:
        summary = summary[:199] + "…"
    return {
        "filename": safe,
        "format": fmt,
        "stats": stats,
        "fields": fields,
        "detected": entries,
        "missing": missing,
        "warnings": warnings,
        "pii": pii,
        "summary": summary,
    }


__all__ = [
    "MAX_BYTES",
    "MAX_CHARS",
    "SUPPORTED_EXTENSIONS",
    "extract_text",
    "analyze",
]
