"""V3 集成冒烟（临时脚本，不落仓库）：真实 HTTP server（临时端口 + 临时 DB）+ 真实 MCP 子进程。

验证 app/intake.py、app/executor.py、tools/mcp_server.py 与 server.py 接线是否一致。
"""

import base64
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from app import auth, billing, server as server_mod
from app.store import Store

OK = 0
FAIL = 0


def check(name, cond, detail=""):
    global OK, FAIL
    if cond:
        OK += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} :: {detail}")


def http(base, method, path, body=None, *, cookie=None, csrf=None, bearer=None, timeout=30):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json; charset=utf-8"
    if cookie:
        headers["Cookie"] = f"{auth.SESSION_COOKIE_NAME}={cookie}"
    if csrf:
        headers["X-ZC-CSRF"] = csrf
    if bearer:
        headers["Authorization"] = "Bearer " + bearer
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = raw
        return exc.code, payload


class Mcp:
    def __init__(self, env):
        self.proc = subprocess.Popen(
            [sys.executable, "tools/mcp_server.py"],
            cwd=str(ROOT),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        self.n = 0

    def send(self, msg):
        self.proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    def recv(self):
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("MCP 无响应，stderr=" + self.proc.stderr.read())
        return json.loads(line)

    def call(self, name, arguments):
        self.n += 1
        self.send({"jsonrpc": "2.0", "id": self.n, "method": "tools/call", "params": {"name": name, "arguments": arguments}})
        resp = self.recv()
        if resp.get("id") != self.n:
            raise RuntimeError(f"响应 id 不匹配：{resp}")
        if resp.get("error"):
            raise RuntimeError(f"JSON-RPC error：{resp['error']}")
        result = resp["result"]
        text = result["content"][0]["text"]
        if result.get("isError"):
            raise RuntimeError(f"工具错误：{text}")
        return json.loads(text)

    def close(self):
        try:
            self.proc.stdin.close()
        except Exception:
            pass
        try:
            self.proc.wait(timeout=10)
        except Exception:
            self.proc.kill()
        return self.proc.returncode


tmp = tempfile.TemporaryDirectory()
db_path = Path(tmp.name) / "smoke.db"
srv = server_mod.create_server(host="127.0.0.1", port=0, db_path=db_path, ensure_demo=True, quiet=True)
port = srv.server_address[1]
base = f"http://127.0.0.1:{port}"
threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
print(f"server on {base}  db={db_path}")
store = Store(db_path)

try:
    # ---- 准备：demo 用户、会话、项目、提示词 ----
    with store._lock:
        row = store._conn.execute("SELECT id FROM users WHERE email = ?", ("demo@zhicheng.local",)).fetchone()
    check("demo user exists", row is not None, "no demo@zhicheng.local")
    uid = row["id"]
    sess = auth.create_session(store, uid, "smoke")
    token, csrf = sess["token"], sess["csrf"]
    with store._lock:
        prows = store._conn.execute("SELECT id, code FROM projects WHERE user_id = ? ORDER BY created_at LIMIT 8", (uid,)).fetchall()
    pids = [r["id"] for r in prows]
    check("demo project exists", bool(pids), f"projects={pids}")
    pid = "p_demo_main" if "p_demo_main" in pids else pids[0]
    prompt_text = "【集成冒烟提示词】请为拾光集市产出需求规格说明书。"
    cur = store.get_current_prompt(pid, "requirements")
    if not cur or not cur.get("text"):
        store.save_prompt(
            pid, "requirements", text=prompt_text, detail="摘要", detail_label="摘要",
            tokens=50, budget=2000, context_hash="ctx", fingerprint="fp", metadata_version=1,
            quality={}, source={}, generation_meta={}, created_at=store.now_iso(),
        )
        cur = store.get_current_prompt(pid, "requirements")
    expect_prompt = cur["text"]
    print(f"user={uid} project={pid} prompt_version={cur.get('version')} prompt_chars={len(expect_prompt)}")

    # ---- 1. 文档导入 ----
    md = "# 项目名称：拾光集市\n\n## 项目背景\n校园闲置交易效率低。\n\n## 技术选型\nVue 3 + FastAPI + PostgreSQL，Docker 部署。\n\n## 团队\n共 4 人，2 周完成。\n"
    status, payload = http(base, "POST", "/api/intake/analyze", {"filename": "需求.md", "content_b64": base64.b64encode(md.encode("utf-8")).decode()}, cookie=token, csrf=csrf)
    check("intake analyze 200", status == 200, f"{status} {payload}")
    fields = (payload or {}).get("fields", {})
    check("intake name", fields.get("name") == "拾光集市", str(fields.get("name")))
    check("intake stack", fields.get("frontend_stack") == "vue3" and fields.get("backend_stack") == "fastapi" and fields.get("database") == "postgres", str({k: fields.get(k) for k in ("frontend_stack", "backend_stack", "database", "deployment")}))
    check("intake aliases", bool(fields.get("tech_stack")) and fields.get("background") == fields.get("description"), f"tech_stack={fields.get('tech_stack')!r} background={fields.get('background')!r}")
    check("intake stats", (payload or {}).get("stats", {}).get("chars", 0) > 0, str(payload.get("stats") if isinstance(payload, dict) else payload))
    check("intake summary", bool((payload or {}).get("summary")), str(payload.get("summary")))
    big = b"a" * (2 * 1024 * 1024 + 1)
    status, payload = http(base, "POST", "/api/intake/analyze", {"filename": "big.txt", "content_b64": base64.b64encode(big).decode()}, cookie=token, csrf=csrf)
    check("intake 413 FILE_TOO_LARGE", status == 413 and (payload.get("error", {}) if isinstance(payload, dict) else {}).get("code") == "FILE_TOO_LARGE", f"{status} {str(payload)[:120]}")
    status, payload = http(base, "POST", "/api/intake/analyze", {"filename": "x.exe", "content_b64": base64.b64encode(b"x").decode()}, cookie=token, csrf=csrf)
    check("intake 422 UNSUPPORTED_FORMAT", status == 422 and (payload.get("error", {}) if isinstance(payload, dict) else {}).get("code") == "UNSUPPORTED_FORMAT", f"{status} {str(payload)[:120]}")

    # ---- 2. AI 执行（cookie，demo 异步） ----
    status, payload = http(base, "POST", f"/api/projects/{pid}/executions", {"agent_key": "requirements", "mode": "demo"}, cookie=token, csrf=csrf)
    check("create execution 202", status == 202 and isinstance((payload or {}).get("execution"), dict), f"{status} {str(payload)[:160]}")
    eid = payload["execution"]["id"]
    exe = payload["execution"]
    for _ in range(100):
        if exe.get("status") in ("done", "failed"):
            break
        time.sleep(0.05)
        status, payload = http(base, "GET", f"/api/executions/{eid}", cookie=token)
        check("get execution 200", status == 200 and isinstance((payload or {}).get("execution"), dict), f"{status} {str(payload)[:120]}") if _ == 0 else None
        exe = (payload or {}).get("execution", exe)
    check("execution done", exe.get("status") == "done", f"{exe.get('status')} err={exe.get('error')}")
    check("execution demo source", exe.get("source") == "demo" and exe.get("credits") == 0, str({k: exe.get(k) for k in ("source", "credits", "model")}))
    check("execution has output", bool(exe.get("output")), str(exe.get("output_chars")))
    check("execution prompt override", exe.get("prompt_version") == cur.get("version"), f"{exe.get('prompt_version')} vs {cur.get('version')}")

    status, payload = http(base, "GET", f"/api/projects/{pid}/executions?limit=2", cookie=token)
    check("list executions 200", status == 200 and (payload or {}).get("total", 0) >= 1 and len((payload or {}).get("items", [])) >= 1, f"{status} {str(payload)[:120]}")
    check("list executions omits output", "output" not in payload["items"][0] and "output_excerpt" in payload["items"][0], str(list(payload["items"][0].keys())))

    # 余额不足：demo 不计费；平台未配置 → 503（当前 env 未配置平台 Key）
    status, payload = http(base, "POST", f"/api/projects/{pid}/executions", {"agent_key": "requirements", "mode": "platform"}, cookie=token, csrf=csrf)
    check("platform unconfigured 503", status == 503 and (payload.get("error", {}) if isinstance(payload, dict) else {}).get("code") == "PLATFORM_AI_NOT_CONFIGURED", f"{status} {str(payload)[:120]}")

    # viewer 不可执行：创建 viewer 成员需另一用户；直接用 API Key read scope 验证 403
    my_key = billing.create_api_key(store, uid, "smoke-read", ["read"])
    read_secret = my_key["secret"]
    status, payload = http(base, "POST", f"/api/projects/{pid}/executions", {"agent_key": "requirements", "mode": "demo"}, bearer=read_secret)
    check("read key cannot execute 403", status == 403 and (payload.get("error", {}) if isinstance(payload, dict) else {}).get("code") == "FORBIDDEN", f"{status} {str(payload)[:140]}")

    # ---- 3. Bridge 任务（cookie） ----
    status, payload = http(base, "POST", "/api/ai/tasks", {"project_id": pid, "agent_key": "requirements", "instruction": "只输出目录"}, cookie=token, csrf=csrf)
    check("create task 201", status == 201 and isinstance((payload or {}).get("task"), dict), f"{status} {str(payload)[:160]}")
    t1 = payload["task"]
    check("task pending & no prompt_text", t1.get("status") == "pending" and "prompt_text" not in t1 and t1["id"].startswith("t_"), str(t1.get("status")))
    status, payload = http(base, "POST", f"/api/ai/tasks/{t1['id']}/claim", {}, cookie=token, csrf=csrf)
    claimed = (payload or {}).get("task", {})
    check("claim task 200 + prompt_text", status == 200 and claimed.get("status") == "claimed" and claimed.get("prompt_text") == expect_prompt, f"{status} {str(payload)[:140]}")
    status, payload = http(base, "POST", f"/api/ai/tasks/{t1['id']}/result", {"result_text": "需求规格说明书成果", "output_tokens": 12, "input_tokens": 34, "model": "gpt-x"}, cookie=token, csrf=csrf)
    task_done = (payload or {}).get("task", {})
    exe2 = (payload or {}).get("execution", {})
    check("submit result 200 {task,execution}", status == 200 and task_done.get("status") == "done" and exe2.get("source") == "bridge" and exe2.get("credits") == 0, f"{status} {str(payload)[:160]}")
    check("submit result output", task_done.get("output") == "需求规格说明书成果" and exe2.get("output") == "需求规格说明书成果", f"{task_done.get('output')!r} / {exe2.get('output')!r}")
    check("submit result execution_id", task_done.get("execution_id") == exe2.get("id") and exe2.get("task_id") == t1["id"], str(task_done.get("execution_id")))
    status, payload = http(base, "GET", f"/api/ai/tasks/{t1['id']}", cookie=token)
    check("get task 200", status == 200 and (payload or {}).get("task", {}).get("status") == "done", f"{status} {str(payload)[:120]}")
    status, payload = http(base, "POST", f"/api/ai/tasks/{t1['id']}/claim", {}, cookie=token, csrf=csrf)
    check("re-claim 409 TASK_CLOSED", status == 409 and (payload.get("error", {}) if isinstance(payload, dict) else {}).get("code") == "TASK_CLOSED", f"{status} {str(payload)[:120]}")

    # ---- 4. MCP 配置与真实 MCP 子进程 ----
    status, payload = http(base, "GET", "/api/ai/mcp", cookie=token)
    cfg = (payload or {}).get("mcpServers", {}).get("zhicheng", {})
    check("GET /api/ai/mcp", status == 200 and cfg.get("command") == "python" and cfg.get("args") == ["tools/mcp_server.py"], f"{status} {str(payload)[:160]}")
    check("mcp env base url", cfg.get("env", {}).get("ZC_BASE_URL") == base, str(cfg.get("env")))
    check("mcp env placeholder key", cfg.get("env", {}).get("ZC_API_KEY") == "<your zc api key>", str(cfg.get("env", {}).get("ZC_API_KEY")))

    key = billing.create_api_key(store, uid, "smoke-mcp", ["read", "run"])
    secret = key["secret"]
    env = os.environ.copy()
    env.update({"ZC_BASE_URL": base, "ZC_API_KEY": secret, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    mcp = Mcp(env)
    try:
        mcp.send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "smoke", "version": "1"}}})
        init = mcp.recv()
        check("mcp initialize", init.get("id") == 1 and init.get("result", {}).get("protocolVersion") == "2024-11-05", str(init)[:160])
        mcp.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        mcp.send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tl = mcp.recv()
        names = [t["name"] for t in tl.get("result", {}).get("tools", [])]
        check("mcp tools/list 7", tl.get("id") == 2 and names == ["zc_list_projects", "zc_get_prompt", "zc_create_task", "zc_list_tasks", "zc_claim_task", "zc_submit_result", "zc_get_execution"], str(names))

        data = mcp.call("zc_list_projects", {})
        check("mcp zc_list_projects", any(p.get("project_id") == pid for p in data.get("projects", [])), str(data)[:200])
        brief = mcp.call("zc_list_projects", {"project_id": pid})
        check("mcp project brief", brief.get("project_id") == pid and brief.get("project_name"), str(brief)[:160])
        prompt = mcp.call("zc_get_prompt", {"project_id": pid, "agent_key": "requirements"})
        check("mcp zc_get_prompt text", prompt.get("text") == expect_prompt and prompt.get("version") == cur.get("version"), f"text_eq={prompt.get('text') == expect_prompt} v={prompt.get('version')}")
        listing = mcp.call("zc_get_prompt", {"project_id": pid})
        check("mcp prompt list", len(listing.get("agents", [])) >= 1, str(listing)[:160])

        created = mcp.call("zc_create_task", {"project_id": pid, "agent_key": "requirements", "title": "MCP 任务", "instruction": "输出验收标准"})
        tid = created.get("id", "")
        check("mcp zc_create_task", tid.startswith("t_") and created.get("status") == "pending" and "prompt_text" not in created, str(created)[:160])
        claimed = mcp.call("zc_claim_task", {"task_id": tid})
        check("mcp zc_claim_task full prompt", claimed.get("status") == "claimed" and claimed.get("prompt_text") == expect_prompt, str(claimed)[:160])
        submitted = mcp.call("zc_submit_result", {"task_id": tid, "result_text": "MCP 端到端结果", "output_tokens": 11, "input_tokens": 22, "model": "mcp-model"})
        t_done = submitted.get("task", {})
        e_done = submitted.get("execution", {})
        check("mcp zc_submit_result", t_done.get("status") == "done" and e_done.get("source") == "bridge" and e_done.get("output") == "MCP 端到端结果", str(submitted)[:200])
        eid2 = e_done.get("id", "")
        got_exe = mcp.call("zc_get_execution", {"execution_id": eid2})
        check("mcp zc_get_execution", got_exe.get("id") == eid2 and got_exe.get("output") == "MCP 端到端结果" and got_exe.get("task_id") == tid, str(got_exe)[:200])
        tasks = mcp.call("zc_list_tasks", {"status": "done"})
        check("mcp zc_list_tasks", any(t.get("id") == tid for t in tasks.get("items", [])), str(tasks)[:200])

        # 错误路径：不存在的任务 → isError:true 文本
        mcp.n += 1
        mcp.send({"jsonrpc": "2.0", "id": mcp.n, "method": "tools/call", "params": {"name": "zc_claim_task", "arguments": {"task_id": "t_0000000000"}}})
        err = mcp.recv()
        err_text = err["result"]["content"][0]["text"]
        check("mcp error as isError text", err["result"].get("isError") is True and "404" in err_text and "NOT_FOUND" in err_text, err_text[:160])
        check("mcp error no key leak", secret not in err_text, "key leaked")
    finally:
        rc = mcp.close()
        check("mcp clean exit", rc == 0, f"rc={rc}")

    # ---- 5. API Key 直连任务接口（MCP 使用的 REST 路径）与清理 ----
    status, payload = http(base, "POST", "/api/ai/tasks", {"project_id": pid, "agent_key": "requirements"}, bearer=secret)
    check("bearer create task 201", status == 201 and (payload or {}).get("task", {}).get("id", "").startswith("t_"), f"{status} {str(payload)[:140]}")
    tb = payload["task"]["id"]
    status, payload = http(base, "POST", f"/api/ai/tasks/{tb}/claim", {}, bearer=secret)
    check("bearer claim 200", status == 200 and (payload or {}).get("task", {}).get("status") == "claimed", f"{status} {str(payload)[:140]}")
    status, payload = http(base, "POST", f"/api/ai/tasks/{tb}/result", {"output": "Bearer 提交结果"}, bearer=secret)
    check("bearer submit 200", status == 200 and (payload or {}).get("task", {}).get("status") == "done", f"{status} {str(payload)[:140]}")
    tb_exe = payload["execution"]["id"]
    status, payload = http(base, "DELETE", f"/api/executions/{tb_exe}", bearer=secret)
    check("bearer delete execution", status == 200 and payload == {"ok": True}, f"{status} {str(payload)[:120]}")
    status, payload = http(base, "GET", f"/api/executions/{tb_exe}", bearer=secret)
    check("deleted execution 404", status == 404 and (payload.get("error", {}) if isinstance(payload, dict) else {}).get("code") == "NOT_FOUND", f"{status} {str(payload)[:120]}")

    # 未认证访问
    status, payload = http(base, "GET", "/api/ai/tasks")
    check("anon tasks 401", status == 401, f"{status} {str(payload)[:120]}")
    status, payload = http(base, "GET", "/api/ai/tasks", bearer="zc_invalid_key_zzz")
    check("bad bearer 401", status == 401, f"{status} {str(payload)[:120]}")

finally:
    srv.shutdown()
    srv.server_close()
    store.close()
    tmp.cleanup()

print(f"\nSMOKE RESULT: {OK} ok, {FAIL} failed")
sys.exit(0 if FAIL == 0 else 1)
