# -*- coding: utf-8 -*-
"""Generate V3 intake fixtures (md/txt/docx/pdf/oversize) for tests/_v3_e2e.js."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
os.makedirs(HERE, exist_ok=True)

MD = """# 星野图书漂流站 · 校园旧书共享平台

## 项目基本盘

- 项目名称：星野图书漂流站 · 校园旧书共享平台
- 项目类型：课程设计
- 课程 / 标准档位：软件工程
- 技术栈：前端 Vue 3；后端 Python · FastAPI；数据库 PostgreSQL 16
- 项目周期：8 周
- 团队规模：3 人
- 预算（BAC）：¥4,200
- 核心范围：旧书发布、扫码漂流、预约取书、书评与信用、漂流点管理
- 业务实体：图书、漂流点、借阅记录、书评、信用分
- 面向用户：在校学生、社团管理员、图书捐赠者

## 交付要求

课程设计需要完整软件工程文档（需求、设计、测试、部署），并展示项目管理过程。
验收要求：10 条可验证的核心用例全部通过，扫码漂流闭环可在演示环境走通。
"""

TXT = """项目名称：星野图书漂流站 · 校园旧书共享平台
项目类型：课程设计
课程 / 标准档位：软件工程
技术栈：前端 Vue 3；后端 Python · FastAPI；数据库 PostgreSQL 16
项目周期：8 周
团队规模：3 人
预算（BAC）：¥4,200
核心范围：旧书发布、扫码漂流、预约取书、书评与信用、漂流点管理
业务实体：图书、漂流点、借阅记录、书评、信用分
面向用户：在校学生、社团管理员
"""


def write_text(name, text):
    with open(os.path.join(HERE, name), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def make_docx():
    try:
        from docx import Document
    except Exception as exc:  # pragma: no cover
        print("python-docx unavailable:", exc)
        return False
    doc = Document()
    doc.add_heading("星野图书漂流站 · 校园旧书共享平台", level=1)
    lines = [
        "项目名称：星野图书漂流站 · 校园旧书共享平台",
        "项目类型：课程设计",
        "课程 / 标准档位：软件工程",
        "技术栈：前端 Vue 3；后端 Python · FastAPI；数据库 PostgreSQL 16",
        "项目周期：8 周",
        "团队规模：3 人",
        "预算（BAC）：¥4,200",
        "核心范围：旧书发布、扫码漂流、预约取书、书评与信用、漂流点管理",
        "业务实体：图书、漂流点、借阅记录、书评、信用分",
        "面向用户：在校学生、社团管理员、图书捐赠者",
        "交付要求：课程设计需要完整软件工程文档，并展示项目管理过程。",
    ]
    for ln in lines:
        doc.add_paragraph(ln)
    doc.save(os.path.join(HERE, "e2e-星野图书漂流站.docx"))
    return True


def make_pdf():
    """Minimal single-page PDF (ASCII text) so the parser can be exercised."""
    lines = [
        "Project Name: Xingye Book Drift Station",
        "Project Type: Course Design",
        "Course Profile: Software Engineering",
        "Technical Stack: Vue 3, Python FastAPI, PostgreSQL 16",
        "Duration: 8 weeks",
        "Team Size: 3",
        "Budget: CNY 4200",
        "Core Scope: book release, drift scan, pickup reservation, review and credit",
        "Entities: Book, DriftPoint, BorrowRecord, Review, Credit",
        "Target Users: students, club admins, book donors",
    ]
    stream = "BT\n/F1 11 Tf\n50 790 Td\n14 TL\n"
    for i, ln in enumerate(lines):
        safe = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream += f"({safe}) Tj\n" if i == 0 else f"T*\n({safe}) Tj\n"
    stream += "ET\n"
    objs = []
    objs.append("<< /Type /Catalog /Pages 2 0 R >>")
    objs.append("<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    objs.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>")
    objs.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    objs.append(f"<< /Length {len(stream.encode('latin-1'))} >>\nstream\n{stream}endstream")
    out = "%PDF-1.4\n"
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out.encode("latin-1")))
        out += f"{i} 0 obj\n{body}\nendobj\n"
    xref_pos = len(out.encode("latin-1"))
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n"
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n"
    with open(os.path.join(HERE, "e2e-星野图书漂流站.pdf"), "wb") as f:
        f.write(out.encode("latin-1"))
    return True


def main():
    write_text("e2e-星野图书漂流站.md", MD)
    write_text("e2e-星野图书漂流站.txt", TXT)
    write_text("e2e-oversize.txt", "项目名称：超大文档\n" + ("预算与范围说明。" * 140000))
    docx_ok = make_docx()
    try:
        pdf_ok = make_pdf()
    except Exception as exc:  # pragma: no cover
        print("pdf gen failed:", exc)
        pdf_ok = False
    for name in os.listdir(HERE):
        if name.startswith("e2e-"):
            print(f"{name}  {os.path.getsize(os.path.join(HERE, name))} bytes")
    print("docx:", docx_ok, "pdf:", pdf_ok)
    return 0 if docx_ok and pdf_ok else 1


if __name__ == "__main__":
    sys.exit(main())
