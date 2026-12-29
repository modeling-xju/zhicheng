"""从 after/prompts 与 prompts-index.json 拼装 PROMPTS-FULL.md（与逐条文件保持一致）。"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
BASE = ROOT / "docs/acceptance/jinfengming"
AFTER = BASE / "after"
FILES = {
    "A01": "A01-privacy.md", "A02": "A02-requirements.md", "A03": "A03-evm.md",
    "A04": "A04-diagrams.md", "A05": "A05-database.md", "A06": "A06-frontend.md",
    "A07": "A07-backend.md", "A08": "A08-version.md", "A09": "A09-logging.md",
    "A10": "A10-security.md", "A11": "A11-docs.md", "A12": "A12-change.md",
    "A13": "A13-feedback.md",
}
PROJECT = "基于 Spring Boot + Vue 的高校乒乓球赛事管理系统的设计与实现"


def main():
    idx = json.loads((AFTER / "prompts-index.json").read_text(encoding="utf-8"))
    versions = sorted({str(x.get("version")) for x in idx})
    ver = versions[0] if len(versions) == 1 else "/".join(versions)
    lines = [
        f"# ZC-2608 金凤鸣开题报告 · 13 条提示词全文（v{ver}）",
        "",
        f"> 项目：{PROJECT}（ZC-2608 / p_4c4cdc059213）",
        "> 生成时间：2026-12-29；每条均为标准档（≤5000 tokens）；自动质检为本地规则质检（非真实 LLM 阅卷）。",
        "> 本文件由 after/prompts/*.md 与 prompts-index.json 自动拼装，内容与逐条文件一致。",
        "",
        "---",
        "",
    ]
    for x in idx:
        aid = x["id"]
        text = (AFTER / "prompts" / FILES[aid]).read_text(encoding="utf-8")
        q = x.get("quality") or {}
        lines += [
            f"## {aid} {x.get('name')}（{x.get('key')}）",
            "",
            f"- 版本：v{x.get('version')} ｜ Token：{x.get('tokens')} / {x.get('budget')} ｜ 自动质检：{q.get('status')} · {q.get('score')} 分 ｜ 字符数：{len(text)}",
            f"- 源文件：`after/prompts/{FILES[aid]}`",
            "",
            "`````markdown",
            text.rstrip("\n"),
            "`````",
            "",
            "---",
            "",
        ]
    out = BASE / "PROMPTS-FULL.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print("wrote", out, len("\n".join(lines)), "chars")


if __name__ == "__main__":
    main()
