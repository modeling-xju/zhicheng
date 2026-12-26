"""旧版 Word 97-2003（.doc / OLE）导入单测（app/legacy_doc.py + app/intake.py）。

覆盖：
- 真实开题报告样本（后缀写成 .docx）的 OLE 识别、纯 Python 文本抽取、字段抽取；
- `.doc` / `.docx` 魔数错配（OLE 冒充 docx、ZIP 冒充 doc）与 RTF / 损坏 OLE 的错误口径；
- 表单表格的制表符/竖线 KV 解析、通用标题识别、进度日期范围推算周数。

运行：python -m unittest tests.test_legacy_doc -v
"""

from __future__ import annotations

import io
import unittest
import zipfile
from pathlib import Path

from app import intake, legacy_doc
from app.errors import ApiError

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "docs" / "projectdoc-samples" / "乒乓球.docx"
SAMPLE_NAME = "基于 Spring Boot + Vue 的高校乒乓球赛事管理系统的设计与实现"


def _docx_bytes(paragraphs=("示例段落",)) -> bytes:
    """手工构造最小 docx（ZIP），用于“ZIP 冒充 .doc”的测试。"""
    body = []
    for text in paragraphs:
        escaped = str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        body.append('<w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % escaped)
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


class LegacyDocSampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not SAMPLE.exists():
            raise unittest.SkipTest("缺少真实旧版 .doc 样本 docs/projectdoc-samples/乒乓球.docx")
        cls.raw = SAMPLE.read_bytes()

    def test_sample_is_ole_not_zip(self):
        self.assertTrue(legacy_doc.is_ole(self.raw))
        self.assertFalse(legacy_doc.is_zip(self.raw))

    def test_extract_text_from_mislabeled_docx(self):
        out = intake.extract_text("乒乓球.docx", self.raw)
        self.assertEqual(out["format"], "doc")
        self.assertTrue(any("旧版 Word 97-2003" in w for w in out["warnings"]))
        self.assertIn("开题报告", out["text"])
        self.assertIn("高校乒乓球赛事管理系统", out["text"])
        self.assertGreater(len(out["text"]), 3000)

    def test_doc_extension_accepted(self):
        out = intake.extract_text("开题报告.doc", self.raw)
        self.assertEqual(out["format"], "doc")
        self.assertFalse(any("实际上" in w for w in out["warnings"]))
        self.assertIn("乒乓球", out["text"])

    def test_analyze_sample_fields(self):
        res = intake.analyze("乒乓球.docx", self.raw)
        fields = res["fields"]
        self.assertEqual(fields.get("name"), SAMPLE_NAME)
        self.assertEqual(fields.get("project_type"), "capstone")
        self.assertEqual(fields.get("course_profile"), "dual")
        self.assertEqual(fields.get("tech_stack"), "Vue 3 + Spring Boot 3 + MySQL")
        self.assertEqual(
            fields.get("scope"),
            "高校信息管理、参赛人员与赛事管理、比赛成绩管理、积分与排名管理、赛事公告与数据统计",
        )
        self.assertEqual(fields.get("target_users"), "系统管理员、赛事工作人员、普通用户（运动员）")
        self.assertEqual(fields.get("entities"), "高校、用户、赛事、报名、比赛成绩、积分排名、公告")
        self.assertEqual(fields.get("duration_weeks"), 30)
        self.assertIn("浏览器访问", fields.get("acceptance_criteria", ""))
        self.assertNotIn("2027年4月", fields.get("acceptance_criteria", ""))
        self.assertNotIn("社会热点难点型", fields.get("risks", ""))
        # 关键字段不再缺失
        missing = {item["field"] for item in res["missing"]}
        self.assertNotIn("name", missing)
        self.assertNotIn("scope", missing)
        self.assertNotIn("entities", missing)
        self.assertNotIn("target_users", missing)
        self.assertNotIn("planned_weeks", missing)
        self.assertEqual(res["stats"]["total_fields"], 22)
        self.assertTrue(any("旧版 Word 97-2003" in w for w in res["warnings"]))
        self.assertIn("乒乓球", res["summary"])

    def test_duration_does_not_treat_month_as_40_weeks(self):
        self.assertEqual(intake._parse_duration_to_weeks("2026年10月下旬至2027年5月"), (None, None))
        self.assertEqual(intake._parse_duration_to_weeks("12 周")[0], 12)
        self.assertEqual(intake._parse_duration_to_weeks("3 个月")[0], 12)


class LegacyDocFormatEdgeTests(unittest.TestCase):
    def test_zip_masquerading_as_doc(self):
        raw = _docx_bytes(["这是标准 docx 内容"])
        out = intake.extract_text("误命名.doc", raw)
        self.assertEqual(out["format"], "docx")
        self.assertTrue(any("Word 2007+" in w for w in out["warnings"]))
        self.assertIn("标准 docx 内容", out["text"])

    def test_rtf_as_docx_rejected(self):
        with self.assertRaises(ApiError) as ctx:
            intake.extract_text("旧格式.docx", b"{\\rtf1\\ansi hello}")
        self.assertEqual(ctx.exception.code, "UNSUPPORTED_FORMAT")
        self.assertIn("RTF", ctx.exception.message)

    def test_rtf_as_doc_rejected(self):
        with self.assertRaises(ApiError) as ctx:
            intake.extract_text("旧格式.doc", b"{\\rtf1\\ansi hello}")
        self.assertEqual(ctx.exception.code, "UNSUPPORTED_FORMAT")

    def test_garbage_doc_rejected_with_guidance(self):
        with self.assertRaises(ApiError) as ctx:
            intake.extract_text("坏文件.doc", b"not a word document")
        self.assertEqual(ctx.exception.code, "INTAKE_FAILED")
        self.assertIn("OLE", ctx.exception.message)
        self.assertIn("另存", ctx.exception.message)

    def test_broken_ole_rejected(self):
        broken = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64
        with self.assertRaises(ApiError) as ctx:
            intake.extract_text("损坏.doc", broken)
        self.assertIn(ctx.exception.code, ("INTAKE_FAILED", "UNSUPPORTED_FORMAT"))

    def test_doc_over_two_mb_limit(self):
        with self.assertRaises(ApiError) as ctx:
            intake.extract_text("大文件.doc", b"\xd0\xcf\x11\xe0" + b"\x00" * (2 * 1024 * 1024 + 1))
        self.assertEqual(ctx.exception.code, "FILE_TOO_LARGE")


class LegacyDocParsingHelperTests(unittest.TestCase):
    def test_tab_separated_kv(self):
        self.assertEqual(
            intake._match_kv_line("课题名称\t高校乒乓球赛事管理系统"),
            ("name", "高校乒乓球赛事管理系统", "课题名称"),
        )

    def test_pipe_kv_with_paper_label(self):
        hit = intake._match_kv_line("论文题目: | 基于 Spring Boot 的赛事系统")
        self.assertIsNotNone(hit)
        self.assertEqual(hit[0], "name")
        self.assertEqual(hit[1], "基于 Spring Boot 的赛事系统")

    def test_generic_title_detection(self):
        self.assertTrue(intake._is_generic_title("本科毕业论文(设计)开题报告"))
        self.assertTrue(intake._is_generic_title("开题报告"))
        self.assertTrue(intake._is_generic_title("毕业设计任务书"))
        self.assertFalse(intake._is_generic_title("本科毕业论文管理系统"))
        self.assertFalse(intake._is_generic_title("拾光集市 · 校园二手交易平台"))

    def test_clean_name_strips_paper_labels(self):
        self.assertEqual(intake._clean_name_text("论文题目：某赛事系统"), "某赛事系统")


if __name__ == "__main__":
    unittest.main()
