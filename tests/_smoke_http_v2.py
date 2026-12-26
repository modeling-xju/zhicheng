"""临时 HTTP v2 冒烟（联调后删除）。"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8787"
PID = "p_demo_main"


def call(method: str, path: str, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            raw = resp.read()
            return resp.status, json.loads(raw.decode("utf-8")) if raw else None
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        return exc.code, json.loads(raw.decode("utf-8")) if raw else None


def main() -> int:
    s, meta = call("GET", "/api/meta")
    print("meta:", s, "agents:", len(meta["agents"]), "edges:", len(meta["edges"]), "tools:", len(meta["assistant"]["tools"]),
          "nav:", [n["key"] for n in meta.get("nav", [])])
    print("edge0:", meta["edges"][0]["from"], "->", meta["edges"][0]["to"], meta["edges"][0]["kind"])
    print("first agent:", meta["agents"][0]["id"], "tools:", [t["key"] for t in meta["agents"][0]["tools"]],
          "knowledge:", [k["key"] for k in meta["agents"][0]["knowledge"]])

    s, canvas = call("GET", f"/api/projects/{PID}/canvas")
    print("canvas:", s, canvas["stats"], "stages:", [(x["key"], x["stats"]["fresh"]) for x in canvas["stages"]])
    print("canvas next:", canvas["next_action"])
    print("canvas prompt keys sample:", sorted((canvas["stages"][0]["agents"][0].get("prompt") or {}).keys()))

    s, runs = call("GET", f"/api/projects/{PID}/runs?limit=10")
    print("runs:", s, runs["total"], [(i["id"], i["kind"], i["trigger"], i["status"], i["counts"]["total"]) for i in runs["items"]])
    rid = runs["items"][0]["id"]
    s, rd = call("GET", f"/api/runs/{rid}")
    print("run detail:", s, len(rd["steps"]), rd["steps"][0]["agent_id"], [t["tool"] for t in rd["steps"][0]["tool_calls"]])
    s, missing = call("GET", "/api/runs/run_nope")
    print("run missing:", s, missing.get("error", {}).get("code"))

    s, sess = call("GET", f"/api/assistant/session?project_id={PID}")
    print("session initial:", s, sess)
    s, none = call("GET", "/api/assistant/session")
    print("session no project:", s, none.get("error", {}).get("code"))

    s, m1 = call("POST", "/api/assistant/messages", {"project_id": PID, "content": "如果预算改成 6800 会怎样？"})
    print("msg hypo:", s, m1["assistant_message"]["content"][:70], "| actions:", len(m1["actions"]))
    s, m2 = call("POST", "/api/assistant/messages", {"project_id": PID, "content": "把预算改成 6800"})
    a = m2["actions"][-1]
    print("msg draft:", s, a["id"], a["state"], a["payload"].get("preview"))
    s, m3 = call("POST", "/api/assistant/messages", {"project_id": PID, "content": "把预算改成 6800"})
    a = m3["actions"][-1]
    # 重复起草产生新动作，但旧 pending 仍在；确认最新这张
    s, c1 = call("POST", f"/api/assistant/actions/{a['id']}/confirm", {"decision": "apply"})
    print("confirm apply:", s, c1["action"]["state"], (c1.get("change") or {}).get("id"), (c1.get("change") or {}).get("status"), "remaining:", len((c1.get("change") or {}).get("remaining") or []))
    s, c2 = call("POST", f"/api/assistant/actions/{a['id']}/confirm", {"decision": "apply"})
    print("confirm again:", s, c2.get("error", {}).get("code"), "has action:", bool(c2.get("error", {}).get("details", {}).get("action")))
    s, m4 = call("POST", "/api/assistant/messages", {"project_id": PID, "content": "重算受影响提示词"})
    print("msg recalc:", s, m4["assistant_message"]["content"][:120].replace("\n", " / "), "| run:", m4["assistant_message"]["meta"].get("run_id"))
    s, m5 = call("POST", "/api/assistant/messages", {"project_id": PID, "content": "把 A07 重新生成"})
    a = m5["actions"][-1]
    print("msg gen:", s, a["id"], a["tool"], a["payload"].get("current_version"), "->", a["payload"].get("target_version"))
    s, c3 = call("POST", f"/api/assistant/actions/{a['id']}/confirm", {"decision": "apply"})
    print("confirm gen:", s, c3["action"]["state"], "run:", c3.get("run_id"), "prompt:", (c3["action"].get("result") or {}).get("prompt"))
    s, m6 = call("POST", "/api/assistant/messages", {"project_id": PID, "content": "把 A07 重新生成"})
    a = m6["actions"][-1]
    s, c4 = call("POST", f"/api/assistant/actions/{a['id']}/confirm", {"decision": "cancel"})
    print("confirm cancel:", s, c4["action"]["state"], "msg:", c4["assistant_message"]["content"][:40])

    s, sess = call("GET", f"/api/assistant/session?project_id={PID}")
    print("session final:", s, "msgs:", len(sess["session"]["messages"]), "actions:", len(sess["session"]["actions"]),
          "pending:", sess["session"]["pending_count"], "states:", [x["state"] for x in sess["session"]["actions"]])
    s, other = call("GET", "/api/assistant/session?project_id=p_demo_lab")
    print("lab session:", s, other)
    s, bads = call("POST", "/api/assistant/messages", {"project_id": PID, "content": "  "})
    print("empty content:", s, bads.get("error", {}).get("code"))
    s, badc = call("POST", "/api/assistant/actions/act_nope/confirm", {"decision": "apply"})
    print("bad action:", s, badc.get("error", {}).get("code"))

    s, detail = call("GET", f"/api/projects/{PID}")
    print("detail v2 keys:", s, [k for k in ("generation", "change", "stages", "next_action", "evm", "progress") if k in detail],
          "fresh:", detail["progress"]["fresh"], "open:", detail["changes"]["open"])
    s, delr = call("DELETE", f"/api/assistant/session?project_id={PID}")
    print("delete session:", s, delr)
    s, sess2 = call("GET", f"/api/assistant/session?project_id={PID}")
    print("session after delete:", s, sess2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
