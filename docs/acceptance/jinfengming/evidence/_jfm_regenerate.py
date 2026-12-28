"""金凤鸣项目：登录→全量重生成→抓取 13 条提示词并落到 docs/acceptance/jinfengming/after/。"""
import http.cookiejar
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BASE = "http://127.0.0.1:8787"
PID = "p_4c4cdc059213"
KEYS = ["privacy", "requirements", "evm", "diagrams", "database", "frontend", "backend",
        "version", "logging", "security", "docs", "change", "feedback"]
NAMES = {"privacy": "A01-privacy.md", "requirements": "A02-requirements.md", "evm": "A03-evm.md",
         "diagrams": "A04-diagrams.md", "database": "A05-database.md", "frontend": "A06-frontend.md",
         "backend": "A07-backend.md", "version": "A08-version.md", "logging": "A09-logging.md",
         "security": "A10-security.md", "docs": "A11-docs.md", "change": "A12-change.md",
         "feedback": "A13-feedback.md"}

jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
csrf = {"v": ""}
cookies = {}


def call(method, path, body=None, timeout=120):
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if csrf["v"] and method not in ("GET", "HEAD"):
        headers["X-ZC-CSRF"] = csrf["v"]
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            # 记录服务端可能轮换的 cookie
            for c in jar:
                cookies[c.name] = c.value
            return resp.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"{method} {path} -> {exc.code}: {raw[:500]}") from exc


def login():
    st, data = call("POST", "/api/auth/login", {"account": "admin@zhicheng.local", "password": "Admin@123456"})
    assert st == 200, st
    csrf["v"] = data.get("csrf_token") or (data.get("auth") or {}).get("csrf_token") or ""
    print("login ok, csrf:", bool(csrf["v"]))


def main() -> None:
    login()
    out_dir = ROOT / "docs/acceptance/jinfengming/after"
    (out_dir / "prompts").mkdir(parents=True, exist_ok=True)
    st, gen = call("POST", f"/api/projects/{PID}/generate", {"trigger": "ui"})
    print("generate:", st, "generated", len(gen.get("generated") or []), "failed", gen.get("failed"))
    index = []
    for key in KEYS:
        st, p = call("GET", f"/api/projects/{PID}/prompts/{key}")
        text = p["text"]
        path = out_dir / "prompts" / NAMES[key]
        path.write_text(text, encoding="utf-8")
        index.append({
            "key": key, "id": p.get("agent_id"), "name": p.get("agent_name"),
            "tokens": p.get("tokens"), "budget": p.get("budget"), "version": p.get("version"),
            "text_chars": len(text), "quality": p.get("quality"),
            "detail": p.get("detail"), "detail_label": p.get("detail_label"),
            "cache": p.get("cache"),
        })
        q = p.get("quality") or {}
        print(f"  {p.get('agent_id')} {key}: {p.get('tokens')} tok, v{p.get('version')}, {q.get('status')}/{q.get('score')} chars={len(text)}")
    (out_dir / "prompts-index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    st, agg = call("GET", f"/api/projects/{PID}")
    project = agg.get("project") or {}
    (out_dir / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
    detail = {
        "id": project.get("id"), "code": project.get("code"),
        "metadata_version": project.get("metadata_version"), "masking": project.get("masking"),
        "evm": agg.get("evm"), "progress": agg.get("progress"), "cache": agg.get("cache"),
        "changes": agg.get("changes"), "feedback": agg.get("feedback"),
        "generated_at": agg.get("generated_at"),
    }
    (out_dir / "detail-summary.json").write_text(json.dumps(detail, ensure_ascii=False, indent=2), encoding="utf-8")
    print("saved to", out_dir)


if __name__ == "__main__":
    main()
