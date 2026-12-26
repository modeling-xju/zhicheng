"""临时 v2 冒烟脚本（联调后删除）。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import agent_tools, assistant, presenter, seed  # noqa: E402
from app.engine import masking  # noqa: E402
from app.orchestrator import Orchestrator  # noqa: E402
from app.store import Store  # noqa: E402

DB = ROOT / "data" / "_smoke_v2.db"


def show(label, value):
    print(f"\n=== {label} ===")
    if isinstance(value, str):
        print(value[:1200])
    else:
        print(value)


def main() -> int:
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(DB) + suffix)
        if p.exists():
            p.unlink()
    store = Store(DB)
    orch = Orchestrator(store)
    info = seed.seed_demo(store)
    pid = seed.MAIN_PROJECT_ID
    print("seed:", info.get("project_id"), "runs:", len(store.list_runs(pid, limit=100)[1]))

    # 会话为空
    show("session-null", presenter.assistant_session_view(store, pid))

    # 只读：进度
    r = assistant.send_message(store, {"project_id": pid, "content": "现在最该做什么？"}, orch=orch)
    show("progress", r["assistant_message"]["content"])
    print("tools:", [t["key"] for t in r["assistant_message"]["meta"].get("tools", [])])

    # 假设推演（不改库）
    r = assistant.send_message(store, {"project_id": pid, "content": "如果预算改成 6800 会怎样？"}, orch=orch)
    show("hypothetical", r["assistant_message"]["content"])
    print("quick:", r["assistant_message"].get("quick_replies"))
    print("actions:", len(r["actions"]), "metadata:", store.get_project(pid)["metadata_version"])

    # 改档案：预算 6400→6800（被后续 EVM 改动前，基线是 6400? 种子最终是 6400，先改 6800）
    r = assistant.send_message(store, {"project_id": pid, "content": "把预算改成 6800"}, orch=orch)
    show("draft-budget", r["assistant_message"]["content"])
    a = r["actions"][-1]
    print("action:", a["id"], a["tool"], a["state"], "preview:", a["payload"].get("preview"))
    # cancel
    c = assistant.confirm_action(store, a["id"], {"decision": "cancel"}, orch=orch)
    print("cancel state:", c["action"]["state"], "msg:", c["assistant_message"]["content"][:80])

    # 改档案：预算再提一次并确认
    r = assistant.send_message(store, {"project_id": pid, "content": "把预算改成 6800"}, orch=orch)
    a = r["actions"][-1]
    c = assistant.confirm_action(store, a["id"], {"decision": "apply", "project_id": pid}, orch=orch)
    show("apply-budget", c["assistant_message"]["content"])
    print("state:", c["action"]["state"], "change:", (c.get("change") or {}).get("id"), (c.get("change") or {}).get("status"),
          "remaining:", len((c.get("change") or {}).get("remaining") or []))
    # 再确认应 409
    try:
        assistant.confirm_action(store, a["id"], {"decision": "apply"}, orch=orch)
    except Exception as exc:  # noqa: BLE001
        print("again:", getattr(exc, "code", type(exc).__name__), getattr(exc, "status", None))

    # 重算待办
    r = assistant.send_message(store, {"project_id": pid, "content": "重算受影响提示词"}, orch=orch)
    show("recalc", r["assistant_message"]["content"])
    print("quick:", r["assistant_message"].get("quick_replies"))

    # 改偏好：篇幅预算（不应误改档案 budget）
    r = assistant.send_message(store, {"project_id": pid, "content": "把篇幅预算改成 4200 tokens"}, orch=orch)
    a = r["actions"][-1]
    show("draft-settings", r["assistant_message"]["content"])
    print("payload patch:", a["payload"].get("patch"), "settings:", a["payload"].get("settings_patch"))

    # 替换列表字段
    r = assistant.send_message(store, {"project_id": pid, "content": "把范围改成 商品发布、下单交易、后台管理"}, orch=orch)
    a = r["actions"][-1]
    show("replace-scope", r["assistant_message"]["content"])
    print("payload patch:", a["payload"].get("patch"))

    # 草案：重新生成 A07
    r = assistant.send_message(store, {"project_id": pid, "content": "把 A07 重新生成"}, orch=orch)
    a = r["actions"][-1]
    show("draft-gen", r["assistant_message"]["content"])
    print("payload:", {k: a["payload"].get(k) for k in ("agent_key", "current_version", "target_version", "blocked")})

    # 反馈草案 + 确认
    r = assistant.send_message(store, {"project_id": pid, "content": "反馈 A04 太长，给 2 分"}, orch=orch)
    a = r["actions"][-1]
    show("draft-feedback", r["assistant_message"]["content"])
    print("payload:", a["payload"])
    c = assistant.confirm_action(store, a["id"], {"decision": "apply"}, orch=orch)
    show("apply-feedback", c["assistant_message"]["content"])
    print("state:", c["action"]["state"], "run:", c.get("run_id"))

    # 采纳建议
    r = assistant.send_message(store, {"project_id": pid, "content": "采纳模板建议"}, orch=orch)
    a = r["actions"][-1]
    show("draft-apply", r["assistant_message"]["content"])
    print("ids:", a["payload"].get("suggestion_ids"))

    # 未知问题
    r = assistant.send_message(store, {"project_id": pid, "content": "量子纠缠和提示词有什么关系？"}, orch=orch)
    show("fallback", r["assistant_message"]["content"])

    # 运行记录接口
    runs = presenter.runs_view(store, pid, limit=5)
    print("\nruns total:", runs["total"], "latest:", [(i["kind"], i["trigger"], i["status"], i["counts"]) for i in runs["items"][:5]])
    detail = presenter.run_detail_view(store, runs["items"][0]["id"])
    print("run steps:", len(detail["steps"]), "step0 tools:", [t["tool"] for t in detail["steps"][0]["tool_calls"]] if detail["steps"] else None)
    canvas = presenter.canvas_view(store, pid)
    print("canvas:", canvas["stats"], "first agent tools:", [t["key"] for t in canvas["stages"][0]["agents"][0]["tools"]])
    store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
