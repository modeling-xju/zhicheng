"""V3 文档导入与字段抽取单测（app/intake.py）。

覆盖：
- extract_text：txt/md/csv/tsv 的 utf-8、utf-8-sig、gbk 兜底；docx（标准库 zipfile 手工构造）；
  pdf（pypdf 生成最小可解析 PDF）；损坏文件；2MB 上限；60000 字符截断；路径穿越文件名清洗。
- analyze：22 个 registry 正式字段的规则抽取、枚举/数值合法性、detected/missing/warnings/stats/summary，
  以及与 app.services.validate_data 的兼容性。

运行：python -m unittest tests.test_v3_intake -v
"""

from __future__ import annotations

import io
import unittest
import zipfile

from app import intake, registry, secure, services
from app.errors import ApiError


# ---------------------------------------------------------------------------
# 构造器：手工 zip 生成最小 docx；纯字节生成最小可解析 PDF
# ---------------------------------------------------------------------------

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx_bytes(paragraphs, tables=None) -> bytes:
    """手工构造最小 docx（word/document.xml 含段落与表格）。"""
    body = []
    for text in paragraphs:
        escaped = (
            str(text)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )
        body.append(
            "<w:p><w:r><w:t xml:space=\"preserve\">%s</w:t></w:r></w:p>" % escaped
        )
    for table in tables or []:
        rows = []
        for row in table:
            cells = []
            for cell in row:
                cells.append(
                    "<w:tc><w:p><w:r><w:t>%s</w:t></w:r></w:p></w:tc>"
                    % str(cell).replace("&", "&amp;").replace("<", "&lt;")
                )
            rows.append("<w:tr>%s</w:tr>" % "".join(cells))
        body.append("<w:tbl>%s</w:tbl>" % "".join(rows))
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>%s</w:body></w:document>" % "".join(body)
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("_rels/.rels", "<Relationships/>")
        zf.writestr("word/document.xml", document)
    return buf.getvalue()


def _pdf_bytes(lines=None) -> bytes:
    """生成一页最小可解析 PDF（Helvetica，ASCII 文本）；lines=[] 表示扫描版/无文本。"""
    lines = list(lines or [])
    if lines:
        content = (
            "BT /F1 12 Tf 72 720 Td "
            + " ".join("(%s) Tj 0 -16 Td" % line for line in lines)
            + " ET"
        )
    else:
        content = "BT ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        "<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += ("%d 0 obj\n%s\nendobj\n" % (number, obj)).encode("ascii")
    xref_offset = len(out)
    out += ("xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)).encode("ascii")
    for offset in offsets:
        out += ("%010d 00000 n \n" % offset).encode("ascii")
    out += (
        "trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
        % (len(objects) + 1, xref_offset)
    ).encode("ascii")
    return out


def _assert_api_error(testcase, code, status, callable_, *args, **kwargs):
    with testcase.assertRaises(ApiError) as ctx:
        callable_(*args, **kwargs)
    err = ctx.exception
    testcase.assertEqual(err.code, code, "error code mismatch: %s" % err.message)
    testcase.assertEqual(err.status, status, "http status mismatch: %s" % err.message)
    testcase.assertTrue(err.message, "error message should not be empty")
    return err


# 覆盖全部 20 个必填 + 2 个可选字段的 Markdown 需求文档
RICH_MD = """# 拾光集市——校园闲置交易平台

项目名称：拾光集市
一句话简介：让校园闲置流动起来
项目类型：课程设计
课程/标准档位：双标准
项目背景与目标：
针对校园内闲置物品流转效率低、交易信任不足的问题，建设一个面向在校学生的闲置交易平台。项目目标是在 12 周内完成从需求、设计、开发到部署的全流程，形成可运行系统与完整文档。
项目目标：建成可上线的校园闲置交易平台，支持发布、搜索、下单、评价全流程，并完成双标准要求的全部交付物。
目标用户：在校学生、卖家、买家、平台管理员与指导教师。
核心范围/模块：
- 闲置发布与审核
- 商品搜索与推荐
- 订单与支付
- 评价与信用
- 后台管理
核心业务实体：用户、商品、订单、评价、分类。
前端技术栈：Vue 3
后端技术栈：FastAPI
数据库：PostgreSQL
绘图工具：Mermaid + Draw.io
部署方式：Docker Compose
团队人数：4 人
计划周数：12 周
当前周：第 8 周
完成度：55%
预算：6400 元
实际成本：4100 元
合规要求：遵循《个人信息保护法》，手机号与宿舍地址脱敏存储，仅收集必要信息。
敏感级别：内部
关键约束：12 周内完成；不得引入付费第三方服务；前后端分离。
验收标准：核心流程可演示；接口测试覆盖率不低于 60%；文档齐全。
风险：团队课程冲突导致进度延误；支付接口审核周期不确定。
数据敏感字段：手机号、宿舍地址、身份证号。
外部依赖：微信支付接口、短信验证码服务、对象存储。
里程碑：第 2 周完成需求评审；第 5 周完成设计评审；第 9 周完成开发；第 12 周答辩。
交付物：需求规格说明书、概要设计说明书、数据库设计、源代码、部署文档、测试报告。
备注：本项目为软件工程课程设计，按双标准验收。
额外要求：支持一键部署脚本，提供演示视频。
"""

MINIMAL_TEXT = "这是一段没有结构化字段的普通说明文字，用于验证缺失字段与默认技术栈提示。"

ENUM_FIELDS = (
    "project_type",
    "course_profile",
    "diagram_tool",
    "deployment",
    "sensitivity_level",
)


# ---------------------------------------------------------------------------
# extract_text：纯文本编码
# ---------------------------------------------------------------------------


class TextExtractionTests(unittest.TestCase):
    def test_txt_utf8(self):
        result = intake.extract_text("需求说明.txt", "校园闲置交易平台，支持发布与下单。\r\n第二行。\r\n".encode("utf-8"))
        self.assertEqual(result["text"], "校园闲置交易平台，支持发布与下单。\n第二行。")
        self.assertEqual(result["format"], "txt")
        self.assertEqual(result["warnings"], [])

    def test_markdown_utf8_sig(self):
        raw = ("\ufeff# 标题\n\n正文内容\n").encode("utf-8")
        result = intake.extract_text("项目说明.md", raw)
        self.assertEqual(result["format"], "md")
        self.assertFalse(result["text"].startswith("\ufeff"), "BOM 应被剥离")
        self.assertEqual(result["text"], "# 标题\n\n正文内容")
        self.assertEqual(result["warnings"], [])

    def test_gbk_fallback(self):
        raw = "中文内容，测试 GBK 编码兼容。\n项目名称：旧系统迁移".encode("gbk")
        result = intake.extract_text("gbk文档.txt", raw)
        self.assertEqual(result["text"], "中文内容，测试 GBK 编码兼容。\n项目名称：旧系统迁移")
        self.assertTrue(any("GBK" in w or "GB18030" in w for w in result["warnings"]), result["warnings"])

    def test_undecodable_bytes_tolerated(self):
        result = intake.extract_text("乱码.txt", b"\xff\xff\xff")
        self.assertIsInstance(result["text"], str)
        self.assertEqual(result["format"], "txt")
        self.assertTrue(result["warnings"], "乱码字节应给出容错 warning")

    def test_csv_and_tsv(self):
        csv_result = intake.extract_text("清单.csv", b"name,desc\nA,\xe5\x90\x8d\xe7\xa7\xb0\n")
        self.assertEqual(csv_result["format"], "csv")
        self.assertIn("name,desc", csv_result["text"])
        tsv_result = intake.extract_text("清单.tsv", b"name\tdesc\nA\tB\n")
        self.assertEqual(tsv_result["format"], "tsv")
        self.assertIn("name\tdesc", tsv_result["text"])

    def test_empty_text_whitespace(self):
        result = intake.extract_text("空文件.txt", b"   \n\t\n")
        self.assertEqual(result["text"], "")
        self.assertTrue(any("未提取到任何文本内容" in w for w in result["warnings"]), result["warnings"])

    def test_non_bytes_raw(self):
        _assert_api_error(self, "INTAKE_FAILED", 422, intake.extract_text, "a.txt", "not bytes")


# ---------------------------------------------------------------------------
# extract_text：docx
# ---------------------------------------------------------------------------


class DocxExtractionTests(unittest.TestCase):
    def test_docx_paragraphs_and_table(self):
        raw = _docx_bytes(
            ["拾光集市", "项目名称：拾光集市", "项目类型：课程设计", "前端技术栈：Vue 3", "项目背景：解决校园闲置问题。"],
            [[["团队人数", "5 人"], ["计划周数", "14 周"], ["预算", "8000 元"]]],
        )
        result = intake.extract_text("需求文档.docx", raw)
        self.assertEqual(result["format"], "docx")
        self.assertEqual(result["warnings"], [])
        text = result["text"]
        for expected in ("拾光集市", "项目名称：拾光集市", "项目类型：课程设计", "前端技术栈：Vue 3", "团队人数", "5 人", "计划周数", "14 周", "预算", "8000 元"):
            self.assertIn(expected, text)

    def test_docx_analyze(self):
        raw = _docx_bytes(
            ["拾光集市", "项目名称：拾光集市", "项目类型：课程设计", "前端技术栈：Vue 3", "项目背景：解决校园闲置问题。"],
            [[["团队人数", "5 人"], ["计划周数", "14 周"], ["预算", "8000 元"]]],
        )
        out = intake.analyze("需求文档.docx", raw)
        self.assertEqual(out["format"], "docx")
        self.assertEqual(out["filename"], "需求文档.docx")
        fields = out["fields"]
        self.assertEqual(fields.get("name"), "拾光集市")
        self.assertEqual(fields.get("project_type"), "course")
        self.assertEqual(fields.get("frontend_stack"), "vue3")
        self.assertEqual(fields.get("team_size"), 5)
        self.assertEqual(fields.get("planned_weeks"), 14)
        self.assertEqual(fields.get("budget"), 8000.0)
        self.assertIsInstance(out["summary"], str)
        self.assertTrue(out["summary"])

    def test_corrupt_zip(self):
        _assert_api_error(self, "INTAKE_FAILED", 422, intake.extract_text, "坏文档.docx", b"this is not a zip file")

    def test_missing_document_xml(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("hello.txt", "no document xml here")
        _assert_api_error(self, "INTAKE_FAILED", 422, intake.extract_text, "缺正文.docx", buf.getvalue())

    def test_broken_xml(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("word/document.xml", "<w:document><w:body><w:p>")
        _assert_api_error(self, "INTAKE_FAILED", 422, intake.extract_text, "坏XML.docx", buf.getvalue())

    def test_empty_docx(self):
        raw = _docx_bytes([], [])
        result = intake.extract_text("空白.docx", raw)
        self.assertEqual(result["text"], "")
        self.assertTrue(result["warnings"], "空 docx 应提示未提取到文本")


# ---------------------------------------------------------------------------
# extract_text：pdf
# ---------------------------------------------------------------------------


class PdfExtractionTests(unittest.TestCase):
    def test_pdf_with_text(self):
        raw = _pdf_bytes(["Campus Market Project", "Budget: 5000 CNY"])
        result = intake.extract_text("需求.pdf", raw)
        self.assertEqual(result["format"], "pdf")
        self.assertIn("Campus Market Project", result["text"])
        self.assertIn("Budget: 5000 CNY", result["text"])
        self.assertEqual(result["warnings"], [])

    def test_pdf_analyze_uses_text(self):
        raw = _pdf_bytes(["Campus Market Project", "Build a second-hand trading platform"])
        out = intake.analyze("需求.pdf", raw)
        self.assertEqual(out["format"], "pdf")
        self.assertTrue(out["stats"]["chars"] > 0)
        self.assertTrue(any("未找到技术栈" in w and "示例栈" in w for w in out["warnings"]), out["warnings"])
        self.assertIsInstance(out["missing"], list)
        self.assertTrue(out["missing"])

    def test_pdf_scanned_without_text(self):
        raw = _pdf_bytes([])
        result = intake.extract_text("扫描件.pdf", raw)
        self.assertEqual(result["format"], "pdf")
        self.assertEqual(result["text"], "")
        self.assertTrue(any("扫描版" in w or "未提取到文本" in w for w in result["warnings"]), result["warnings"])

        out = intake.analyze("扫描件.pdf", raw)
        self.assertTrue(any("扫描版" in w for w in out["warnings"]), out["warnings"])
        self.assertTrue(out["missing"])
        self.assertEqual(out["fields"].get("frontend_stack"), "vue3")

    def test_corrupt_pdf(self):
        _assert_api_error(self, "INTAKE_FAILED", 422, intake.extract_text, "坏文档.pdf", b"not a pdf at all")


# ---------------------------------------------------------------------------
# 限制、格式与安全
# ---------------------------------------------------------------------------


class LimitsAndSafetyTests(unittest.TestCase):
    def test_file_too_large(self):
        raw = b"a" * (intake.MAX_BYTES + 1)
        err = _assert_api_error(self, "FILE_TOO_LARGE", 413, intake.extract_text, "大文件.txt", raw)
        self.assertEqual(err.details.get("max_bytes"), intake.MAX_BYTES)

    def test_exact_limit_allowed_and_truncated(self):
        raw = b"a" * intake.MAX_BYTES
        result = intake.extract_text("恰好2MB.txt", raw)
        self.assertEqual(result["format"], "txt")
        self.assertLessEqual(len(result["text"]), intake.MAX_CHARS)
        self.assertEqual(len(result["text"]), intake.MAX_CHARS)
        self.assertTrue(any("截断" in w for w in result["warnings"]), result["warnings"])

    def test_text_truncated_at_60000(self):
        raw = ("项目名称：长文档\n" + "内容" * 40000).encode("utf-8")
        self.assertGreater(len(raw), intake.MAX_CHARS * 3)
        result = intake.extract_text("长文档.md", raw)
        self.assertEqual(len(result["text"]), intake.MAX_CHARS)
        self.assertTrue(any("截断" in w for w in result["warnings"]), result["warnings"])
        out = intake.analyze("长文档.md", raw)
        self.assertEqual(out["stats"]["chars"], intake.MAX_CHARS)
        self.assertLessEqual(len(out["summary"]), 200)
        self.assertEqual(out["fields"].get("name"), "长文档")

    def test_unsupported_extension(self):
        for filename in ("表格.xlsx", "图片.png", "程序.exe", "无扩展名"):
            with self.subTest(filename=filename):
                err = _assert_api_error(self, "UNSUPPORTED_FORMAT", 422, intake.extract_text, filename, b"data")
                self.assertIn("supported", err.details)

    def test_path_traversal_sanitized(self):
        raw = RICH_MD.encode("utf-8")
        for evil in ("../../evil/拾光集市.md", "..\\..\\evil\\拾光集市.md", "C:\\Users\\x\\..\\evil\\拾光集市.md", "a/b/c/拾光集市.md"):
            with self.subTest(evil=evil):
                out = intake.analyze(evil, raw)
                self.assertEqual(out["filename"], "拾光集市.md")
                self.assertNotIn("/", out["filename"])
                self.assertNotIn("\\", out["filename"])
                self.assertNotIn("..", out["filename"])
        self.assertEqual(secure.safe_filename("../../../etc/passwd"), "passwd")

    def test_extract_text_with_path_filename(self):
        result = intake.extract_text("C:\\tmp\\dir\\doc.txt", "正文".encode("utf-8"))
        self.assertEqual(result["format"], "txt")
        self.assertEqual(result["text"], "正文")


# ---------------------------------------------------------------------------
# analyze：完整文档
# ---------------------------------------------------------------------------


class AnalyzeRichDocTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = intake.analyze("拾光集市-需求文档.md", RICH_MD.encode("utf-8"))
        cls.fields = cls.out["fields"]

    def test_result_shape(self):
        out = self.out
        self.assertEqual(
            set(out.keys()),
            {"filename", "format", "stats", "fields", "detected", "missing", "warnings", "summary", "pii"},
        )
        self.assertEqual(out["filename"], "拾光集市-需求文档.md")
        self.assertEqual(out["format"], "md")
        stats = out["stats"]
        self.assertEqual(stats["chars"], len(intake.extract_text("x.md", RICH_MD.encode("utf-8"))["text"]))
        self.assertEqual(stats["total_fields"], len(registry.PROJECT_META_FIELDS))
        self.assertEqual(stats["total_fields"], 22)
        self.assertEqual(stats["filled"], 22)
        self.assertGreater(stats["words"], 0)
        self.assertGreater(stats["lines"], 10)
        self.assertEqual(out["missing"], [])
        self.assertEqual(out["warnings"], [])

    def test_summary(self):
        summary = self.out["summary"]
        self.assertIsInstance(summary, str)
        self.assertTrue(summary)
        self.assertLessEqual(len(summary), 200)
        self.assertIn("22/22", summary)

    def test_enum_fields_are_registry_legal(self):
        # 枚举字段必须落在 services.ENUM_VALUES（与 registry 选项一致）的合法值集合内，不能是中文 label
        for field, allowed in services.ENUM_VALUES.items():
            value = self.fields.get(field)
            if value is None:
                continue
            self.assertIn(value, allowed, "%s=%r 不是合法枚举" % (field, value))
        self.assertEqual(self.fields["frontend_stack"], "vue3")
        self.assertEqual(self.fields["backend_stack"], "fastapi")
        self.assertEqual(self.fields["database"], "postgres")

    def test_core_fields(self):
        f = self.fields
        self.assertEqual(f["name"], "拾光集市")
        self.assertEqual(f["tagline"], "让校园闲置流动起来")
        self.assertEqual(f["project_type"], "course")
        self.assertEqual(f["course_profile"], "dual")
        self.assertIn("校园内闲置物品流转效率低", f["description"])
        self.assertIn("在校学生", f["target_users"])
        self.assertIn("闲置发布与审核", f["scope"])
        self.assertIn("订单与支付", f["scope"])
        self.assertIn("用户", f["entities"])
        self.assertIn("订单", f["entities"])
        self.assertEqual(f["frontend_stack"], "vue3")
        self.assertEqual(f["backend_stack"], "fastapi")
        self.assertEqual(f["database"], "postgres")
        self.assertEqual(f["diagram_tool"], "both")
        self.assertEqual(f["deployment"], "docker")
        self.assertEqual(f["team_size"], 4)
        self.assertEqual(f["planned_weeks"], 12)
        self.assertEqual(f["elapsed_weeks"], 8)
        self.assertEqual(f["percent_complete"], 55)
        self.assertEqual(f["budget"], 6400.0)
        self.assertEqual(f["actual_cost"], 4100.0)
        self.assertIn("个人信息保护法", f["compliance"])
        self.assertEqual(f["sensitivity_level"], "internal")

    def test_fact_fields(self):
        f = self.fields
        self.assertIn("12 周内完成", f["constraints"])
        self.assertIn("核心流程可演示", f["acceptance_criteria"])
        self.assertIn("支付接口审核周期不确定", f["risks"])
        self.assertIn("手机号", f["sensitive_fields"])
        self.assertIn("微信支付接口", f["external_dependencies"])
        self.assertIn("第 12 周答辩", f["milestones"])
        self.assertIn("需求规格说明书", f["deliverables"])
        self.assertIn("本项目为软件工程课程设计", f["raw_notes"])
        self.assertIn("一键部署脚本", f["extra_requirements"])
        self.assertIn("Vue 3", f["tech_stack"])
        self.assertIn("FastAPI", f["tech_stack"])
        self.assertIn("PostgreSQL", f["tech_stack"])
        self.assertIn("Docker", f["tech_stack"])

    def test_compat_aliases_present(self):
        f = self.fields
        self.assertEqual(f["duration_weeks"], 12)
        self.assertEqual(f["course_standard"], "dual")
        self.assertIn("软件工程", f["course_track"])
        self.assertIn("闲置发布与审核", f["scope_modules"])
        self.assertIn("校园内闲置物品流转效率低", f["background"])

    def test_detected_entries(self):
        out = self.out
        detected = out["detected"]
        self.assertIsInstance(detected, list)
        self.assertEqual(len(detected), 29)
        seen = set()
        for entry in detected:
            self.assertEqual(set(entry.keys()), {"field", "label", "value", "source", "display"})
            self.assertIn(entry["field"], self.fields, "detected 字段 %s 应存在于 fields" % entry["field"])
            self.assertEqual(self.fields[entry["field"]], entry["value"])
            self.assertTrue(entry["label"])
            self.assertTrue(entry["source"])
            self.assertNotIn(entry["field"], seen)
            seen.add(entry["field"])
        registry_fields = [e["field"] for e in detected if e["field"] in registry.PROJECT_META_FIELDS]
        self.assertEqual(len(registry_fields), 22, "22 个 registry 正式字段应全部检出")
        # 枚举字段的 display 用中文 label，value 用 key
        by_field = {e["field"]: e for e in detected}
        self.assertEqual(by_field["project_type"]["display"], "课程设计")
        self.assertEqual(by_field["project_type"]["value"], "course")
        self.assertEqual(by_field["course_profile"]["value"], "dual")
        self.assertIn("双标准", by_field["course_profile"]["display"])
        self.assertEqual(by_field["budget"]["value"], 6400.0)
        self.assertEqual(by_field["team_size"]["value"], 4)

    def test_validate_data_compatible(self):
        # 只取 registry 正式字段交给 services.validate_data：应通过且值保持一致
        payload = {key: self.fields[key] for key in registry.PROJECT_META_FIELDS if self.fields.get(key) is not None}
        cleaned = services.validate_data(payload)
        self.assertEqual(cleaned["name"], "拾光集市")
        self.assertEqual(cleaned["project_type"], "course")
        self.assertEqual(cleaned["course_profile"], "dual")
        self.assertEqual(cleaned["frontend_stack"], "vue3")
        self.assertEqual(cleaned["backend_stack"], "fastapi")
        self.assertEqual(cleaned["database"], "postgres")
        self.assertEqual(cleaned["deployment"], "docker")
        self.assertEqual(float(cleaned["budget"]), 6400.0)
        self.assertEqual(int(cleaned["team_size"]), 4)
        self.assertEqual(int(cleaned["planned_weeks"]), 12)
        self.assertEqual(cleaned["sensitivity_level"], "internal")


# ---------------------------------------------------------------------------
# analyze：缺失与兜底
# ---------------------------------------------------------------------------


class AnalyzeMissingTests(unittest.TestCase):
    def test_minimal_document(self):
        out = intake.analyze("notes.txt", MINIMAL_TEXT.encode("utf-8"))
        self.assertEqual(out["format"], "txt")
        f = out["fields"]
        self.assertEqual(f["name"], "notes")  # 无标题时回退到文件名
        self.assertEqual(f["description"], MINIMAL_TEXT)
        # 未找到技术栈：默认示例栈
        self.assertEqual(f["frontend_stack"], "vue3")
        self.assertEqual(f["backend_stack"], "fastapi")
        self.assertEqual(f["database"], "postgres")
        self.assertEqual(f["deployment"], "docker")
        self.assertIn("Vue 3", f["tech_stack"])
        self.assertIn("Docker", f["tech_stack"])
        self.assertTrue(any("未找到技术栈" in w and "示例栈" in w for w in out["warnings"]), out["warnings"])
        self.assertTrue(any("未识别到项目类型与课程档位" in w for w in out["warnings"]), out["warnings"])

        missing_fields = [m["field"] for m in out["missing"]]
        self.assertEqual(
            missing_fields,
            [
                "project_type",
                "course_profile",
                "target_users",
                "scope",
                "entities",
                "diagram_tool",
                "team_size",
                "planned_weeks",
                "elapsed_weeks",
                "percent_complete",
                "budget",
                "actual_cost",
                "compliance",
                "sensitivity_level",
            ],
        )
        for item in out["missing"]:
            self.assertEqual(set(item.keys()), {"field", "label"})
            self.assertIn(item["field"], registry.PROJECT_META_FIELDS)
            self.assertTrue(item["label"])
        self.assertNotIn("raw_notes", missing_fields)
        self.assertNotIn("extra_requirements", missing_fields)
        self.assertEqual(out["stats"]["filled"], 6)
        self.assertEqual(out["stats"]["total_fields"], 22)
        self.assertTrue(any("仍有 14 个必填字段未识别" in w for w in out["warnings"]), out["warnings"])
        self.assertLessEqual(len(out["summary"]), 200)
        self.assertIn("6/22", out["summary"])

        # 检出项与 fields 一致
        self.assertTrue(out["detected"])
        for entry in out["detected"]:
            self.assertIn(entry["field"], f)
            self.assertEqual(f[entry["field"]], entry["value"])
        detected_fields = {e["field"] for e in out["detected"]}
        self.assertIn("name", detected_fields)
        self.assertIn("frontend_stack", detected_fields)
        self.assertNotIn("project_type", detected_fields)

    def test_minimal_with_manual_defaults_passes_validate_data(self):
        out = intake.analyze("notes.txt", MINIMAL_TEXT.encode("utf-8"))
        payload = {k: v for k, v in out["fields"].items() if k in registry.PROJECT_META_FIELDS and v is not None}
        defaults = {
            "project_type": "course",
            "course_profile": "dual",
            "target_users": "在校学生与指导教师",
            "scope": "需求分析、系统设计、开发实现、测试验收",
            "entities": "用户、订单、评价",
            "diagram_tool": "both",
            "team_size": 4,
            "planned_weeks": 12,
            "elapsed_weeks": 8,
            "percent_complete": 55,
            "budget": 6400,
            "actual_cost": 4100,
            "compliance": "遵循《个人信息保护法》，仅收集必要信息",
            "sensitivity_level": "internal",
        }
        for key, value in defaults.items():
            payload.setdefault(key, value)
        cleaned = services.validate_data(payload)
        self.assertEqual(cleaned["name"], "notes")
        self.assertEqual(cleaned["project_type"], "course")
        self.assertEqual(int(cleaned["budget"]), 6400)

    def test_empty_document(self):
        out = intake.analyze("empty.txt", b"")
        self.assertEqual(out["stats"]["chars"], 0)
        self.assertEqual(out["stats"]["filled"], 5)
        self.assertEqual(len(out["missing"]), 15)
        self.assertTrue(any("未提取到任何文本内容" in w for w in out["warnings"]), out["warnings"])
        self.assertTrue(any("未找到项目背景与目标" in w for w in out["warnings"]), out["warnings"])
        self.assertEqual(out["fields"]["name"], "empty")
        self.assertEqual(out["fields"]["frontend_stack"], "vue3")
        self.assertLessEqual(len(out["summary"]), 200)
        self.assertIn("5/22", out["summary"])

    def test_upper_case_extension(self):
        out = intake.analyze("README.MD", "# 标题\n\n内容".encode("utf-8"))
        self.assertEqual(out["format"], "md")
        self.assertEqual(out["filename"], "README.MD")


if __name__ == "__main__":
    unittest.main()
