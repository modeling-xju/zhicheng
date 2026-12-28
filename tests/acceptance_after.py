"""验收用：在运行中的 8787 上重生成 ZC-2607/2608/2609 标准档，抓取提示词、运行与执行记录。

仅用于本次验收取证；不重置数据、不改代码。产物写入 docs/acceptance/after/。
"""
from __future__ import annotations

import http.cookiejar
import json
import pathlib
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8787"
ROOT = pathlib.Path("docs/acceptance/after")
PROJECTS = [
    ("baseline", "p_4052b5f18b5a", "ZC-2607"),
    ("sample-b", "p_237ad0b9bf58", "ZC-2608"),
    ("sample-c", "p_b8dfa92a40a1", "ZC-2609"),
]
EXEC_AGENTS = ["privacy", "requirements", "backend", "feedback"]

cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def call(method: str, path: str, body=None, csrf: str | None = None):
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if csrf:
        headers["X-ZC-CSRF"] = csrf
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with op.open(req) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            return exc.code, json.loads(raw)
        except Exception:
            return exc.code, {"raw": raw}


def main() -> None:
    st, res = call("POST", "/api/auth/login", {"account": "demo@zhicheng.local", "password": "Demo@123456"})
    assert st == 200, res
    csrf = res["csrf_token"]
    meta = json.load(urllib.request.urlopen(BASE + "/api/meta"))
    agents = meta["agents"]
    print("login ok; agents", len(agents))

    summary_all: dict = {}
    for case, pid, code in PROJECTS:
        outdir = ROOT / case
        (outdir / "prompts").mkdir(parents=True, exist_ok=True)
        t0 = time.perf_counter()
        st, gen = call(
            "POST",
            f"/api/projects/{pid}/generate",
            {"detail_level": "standard", "token_budget": 5000, "use_ai": False, "trigger": "test"},
            csrf=csrf,
        )
        wall = round(time.perf_counter() - t0, 3)
        print(case, code, "generate", st, "wall", wall, "generated", len(gen.get("generated", [])), "failed", len(gen.get("failed", [])))
        (outdir / "generate-result.json").write_text(json.dumps(gen, ensure_ascii=False, indent=2), encoding="utf-8")
        st, detail = call("GET", f"/api/projects/{pid}")
        (outdir / "project-detail.json").write_text(json.dumps(detail, ensure_ascii=False, indent=2), encoding="utf-8")
        st, runs = call("GET", f"/api/projects/{pid}/runs?limit=5")
        (outdir / "runs.json").write_text(json.dumps(runs, ensure_ascii=False, indent=2), encoding="utf-8")
        rid = gen.get("run_id")
        if rid:
            st, run = call("GET", f"/api/runs/{rid}")
            (outdir / "run.json").write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")

        index = []
        for i, a in enumerate(agents, 1):
            key = a.get("key") or a.get("agent_key")
            aid = a.get("id") or a.get("code") or f"A{i:02d}"
            st, pr = call("GET", f"/api/projects/{pid}/prompts/{key}")
            (outdir / "prompts" / f"{aid}-{key}.json").write_text(json.dumps(pr, ensure_ascii=False, indent=2), encoding="utf-8")
            text = pr.get("text") or ""
            (outdir / "prompts" / f"{aid}-{key}.md").write_text(text, encoding="utf-8")
            q = pr.get("quality") or {}
            checks = q.get("checks") or []
            bad = [c for c in checks if c.get("status") != "pass"]
            index.append(
                {
                    "order": i,
                    "code": aid,
                    "key": key,
                    "name": pr.get("agent_name") or a.get("name", ""),
                    "tokens": pr.get("tokens"),
                    "chars": len(text),
                    "version": pr.get("version"),
                    "quality": q.get("score"),
                    "quality_status": q.get("status"),
                    "warnings": q.get("warnings"),
                    "failed": q.get("failed"),
                    "bad_checks": [{"code": c.get("code"), "status": c.get("status"), "message": c.get("message")} for c in bad],
                    "cache": pr.get("cache"),
                    "file": f"{aid}-{key}.md",
                }
            )
        (outdir / "prompt-index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
        print("  tokens:", " ".join(f"{x['code']}:{x['tokens']}/{x['quality']}" for x in index))
        print("  bad:", [(x["code"], [(b["code"], b["status"]) for b in x["bad_checks"]]) for x in index if x["bad_checks"]])

        executions = []
        if case == "baseline":
            for key in EXEC_AGENTS:
                st, ex = call("POST", f"/api/projects/{pid}/executions", {"agent_key": key, "source": "demo"}, csrf=csrf)
                if st not in (200, 201, 202):
                    print("  exec create fail", key, st, ex)
                    continue
                execution = ex.get("execution") or ex
                eid = execution.get("id")
                for _ in range(60):
                    st2, got = call("GET", f"/api/executions/{eid}")
                    execution = (got or {}).get("execution") or got or execution
                    if execution.get("status") in ("done", "failed"):
                        break
                    time.sleep(0.2)
                (outdir / f"execution-{key}.json").write_text(json.dumps(execution, ensure_ascii=False, indent=2), encoding="utf-8")
                (outdir / f"execution-{key}.md").write_text(execution.get("output") or "", encoding="utf-8")
                executions.append(
                    {
                        "agent_key": key,
                        "agent_id": execution.get("agent_id"),
                        "status": execution.get("status"),
                        "source": execution.get("source"),
                        "input_tokens": execution.get("input_tokens"),
                        "output_tokens": execution.get("output_tokens"),
                        "cached_tokens": execution.get("cached_tokens"),
                        "cache_hit": execution.get("cache_hit"),
                        "cache_savings_credits": execution.get("cache_savings_credits"),
                        "credits": execution.get("credits"),
                        "duration_ms": execution.get("duration_ms"),
                        "prompt_version": execution.get("prompt_version"),
                    }
                )
                print("  exec", key, execution.get("status"), execution.get("input_tokens"), execution.get("cached_tokens"), execution.get("credits"), execution.get("duration_ms"))
            (outdir / "executions.json").write_text(json.dumps(executions, ensure_ascii=False, indent=2), encoding="utf-8")
            st, fbv = call("GET", f"/api/projects/{pid}/feedback")
            (outdir / "feedback.json").write_text(json.dumps(fbv, ensure_ascii=False, indent=2), encoding="utf-8")

        summary_all[case] = {
            "project": code,
            "project_id": pid,
            "wall_seconds": wall,
            "run_id": rid,
            "tokens": {x["code"]: x["tokens"] for x in index},
            "quality": {x["code"]: x["quality"] for x in index},
            "bad": {x["code"]: [b["code"] + ":" + b["status"] for b in x["bad_checks"]] for x in index if x["bad_checks"]},
            "prefix": (index[0]["cache"] or {}).get("prefix_tokens") if index else None,
            "executions": executions,
        }
    (ROOT / "summary.json").write_text(json.dumps(summary_all, ensure_ascii=False, indent=2), encoding="utf-8")
    print("done")


if __name__ == "__main__":
    main()
