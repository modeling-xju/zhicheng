"""API 验收流：真实驱动「高校乒乓球赛事管理系统」核心闭环，并记录证据。"""
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8080/api"
RESULTS = []


def call(method, path, body=None, token=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = "Bearer " + token
    if headers:
        h.update(headers)
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.read().decode("utf-8")
            return r.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"raw": raw}


def check(name, cond, detail=""):
    RESULTS.append({"name": name, "ok": bool(cond), "detail": str(detail)[:300]})
    print(("PASS  " if cond else "FAIL  ") + name + ((" | " + str(detail)[:200]) if detail else ""))
    return cond


def main():
    ts = str(int(time.time()))
    st, health = call("GET", "/healthz")
    check("健康检查 /api/healthz", st == 200 and health.get("data", {}).get("status") == "UP" and health.get("data", {}).get("timestamp"), health)

    tokens = {}
    for name, username in [("admin", "admin01"), ("staff", "staff01"), ("athlete1", "athlete01"), ("athlete2", "athlete02")]:
        st, r = call("POST", "/auth/login", {"username": username, "password": "Demo@2026"})
        tokens[name] = (r.get("data") or {}).get("token")
        check(f"登录 {username} 返回角色", st == 200 and (r.get("data") or {}).get("user", {}).get("role") is not None, r.get("message"))
    check("错误口令被拒绝", call("POST", "/auth/login", {"username": "admin01", "password": "wrong"})[0] in (400, 401))

    # 公开读
    st, ev = call("GET", "/events?page=1&pageSize=10")
    check("公开赛事列表可读", st == 200 and ev.get("data", {}).get("total", 0) >= 2, ev.get("data", {}).get("total"))
    st, rk = call("GET", "/rankings?eventId=1")
    check("公开排名可读", st == 200 and len(rk.get("data", {}).get("list", [])) >= 2, len(rk.get("data", {}).get("list", [])))

    # 赛事生命周期
    payload = {
        "name": f"验收测试赛-{ts}",
        "collegeId": 1,
        "location": "示例大学A 体育馆",
        "startTime": "2026-12-29T10:00:00",
        "endTime": "2026-12-30T18:00:00",
        "format": "single_elimination",
    }
    st, ev1 = call("POST", "/events", payload, tokens["staff"])
    eid = (ev1.get("data") or {}).get("id")
    check("工作人员新建赛事（draft）", st == 200 and ev1.get("data", {}).get("status") == "draft" and eid, ev1.get("message"))
    st, bad = call("PATCH", f"/events/{eid}/status", {"status": "ongoing"}, tokens["staff"])
    check("赛事状态不可跳级（draft→ongoing 拒绝）", st in (400, 409, 422), bad.get("code"))
    st, _ = call("PATCH", f"/events/{eid}/status", {"status": "open"}, tokens["staff"])
    check("赛事发布报名（open）", st == 200)
    st, denied = call("POST", "/events", payload, tokens["athlete1"])
    check("运动员不可新建赛事（403）", st == 403, denied.get("code"))

    # 报名
    reg_ids = {}
    for who, tok in [("athlete1", tokens["athlete1"]), ("athlete2", tokens["athlete2"])]:
        st, r = call("POST", "/registrations", {"eventId": eid}, tok, {"Idempotency-Key": f"reg-{who}-{ts}"})
        reg_ids[who] = (r.get("data") or {}).get("id")
        check(f"{who} 本人报名（pending）", st == 200 and r.get("data", {}).get("status") == "pending" and reg_ids[who], r.get("message"))
    st, r = call("POST", "/registrations", {"eventId": eid}, tokens["athlete1"], {"Idempotency-Key": f"reg-athlete1-{ts}"})
    check("报名幂等键重放返回同一报名", st == 200 and (r.get("data") or {}).get("id") == reg_ids["athlete1"], r.get("message"))
    st, r = call("POST", "/registrations", {"eventId": eid}, tokens["athlete1"], {"Idempotency-Key": f"reg-athlete1-dup-{ts}"})
    check("重复报名被拒绝（409）", st == 409, r.get("code"))
    st, r = call("POST", "/registrations", {"eventId": eid, "userId": 5}, tokens["athlete1"], {"Idempotency-Key": f"reg-claim-{ts}"})
    check("运动员不能替他人报名（403）", st == 403, r.get("code"))

    for who in ("athlete1", "athlete2"):
        st, r = call("PATCH", f"/registrations/{reg_ids[who]}/status", {"status": "confirmed"}, tokens["staff"])
        check(f"工作人员确认 {who} 报名", st == 200 and r.get("data", {}).get("status") == "confirmed", r.get("message"))

    st, r = call("PATCH", f"/events/{eid}/status", {"status": "ongoing"}, tokens["staff"])
    check("赛事进入进行中（ongoing）", st == 200 and r.get("data", {}).get("status") == "ongoing")

    # 成绩
    result_body = {
        "eventId": eid,
        "registrationId": reg_ids["athlete1"],
        "opponentRegistrationId": reg_ids["athlete2"],
        "round": "F",
        "scoreA": 3,
        "scoreB": 1,
        "result": "win",
    }
    st, res = call("POST", "/results", result_body, tokens["staff"], {"Idempotency-Key": f"res-f-{ts}"})
    rid = (res.get("data") or {}).get("id")
    check("工作人员录入决赛成绩", st == 200 and res.get("data", {}).get("result") == "win" and rid, res.get("message"))
    st, res2 = call("POST", "/results", result_body, tokens["staff"], {"Idempotency-Key": f"res-f-{ts}"})
    check("成绩幂等键重放返回同一条", st == 200 and (res2.get("data") or {}).get("id") == rid, res2.get("message"))
    st, r = call("POST", "/results", {**result_body, "idempotencyKey": None}, tokens["staff"], {"Idempotency-Key": f"res-f2-{ts}"})
    check("同报名同轮次重复成绩被拒绝（409）", st == 409, r.get("code"))
    st, r = call("POST", "/results", {**result_body, "registrationId": reg_ids["athlete2"], "opponentRegistrationId": reg_ids["athlete1"], "scoreA": 1, "scoreB": 3, "result": "win"}, tokens["staff"], {"Idempotency-Key": f"res-bad-{ts}"})
    check("win 与比分不一致被拒绝（422）", st == 422, r.get("code"))

    # 积分榜
    st, calc = call("POST", "/rankings/calculate", {"eventId": eid}, tokens["staff"], {"Idempotency-Key": f"calc-{ts}"})
    calc_data = calc.get("data") or {}
    st, rk_new = call("GET", f"/rankings?eventId={eid}")
    rows = (rk_new.get("data") or {}).get("list") or []
    r1 = rows[0] if rows else {}
    r2 = rows[1] if len(rows) > 1 else {}
    check("重算积分榜生成 2 行", st == 200 and calc_data.get("count") == 2 and len(rows) == 2, {"count": calc_data.get("count"), "rows": len(rows)})
    check("冠军为 athlete01 且 2 分，亚军 1 分",
          r1.get("userId") == 4 and r1.get("points") == 2 and r2.get("userId") == 5 and r2.get("points") == 1,
          {"r1": r1.get("userId"), "p1": r1.get("points"), "r2": r2.get("userId"), "p2": r2.get("points")})
    check("榜单展示 1 胜 0 负与脱敏姓名", r1.get("wins") == 1 and r1.get("losses") == 0 and "**" in str(r1.get("realNameMasked")), r1.get("realNameMasked"))

    # 公告
    st, r = call("POST", "/announcements", {"title": "工作人员越权公告", "content": "x"}, tokens["staff"])
    check("工作人员不可发公告（403）", st == 403, r.get("code"))
    st, r = call("POST", "/announcements", {"title": "含手机号", "content": "请联系 13800138000"}, tokens["admin"])
    check("公告含手机号被拒绝（422）", st == 422, r.get("code"))
    st, ann = call("POST", "/announcements", {"title": f"验收公告-{ts}", "content": "验收测试公告正文，无敏感信息。", "eventId": eid}, tokens["admin"])
    aid = (ann.get("data") or {}).get("id")
    check("管理员新建公告（draft）", st == 200 and ann.get("data", {}).get("status") == "draft" and aid, ann.get("message"))
    st, r = call("PATCH", f"/announcements/{aid}/status", {"status": "published"}, tokens["admin"])
    check("公告发布（published）", st == 200 and r.get("data", {}).get("status") == "published")
    st, lst = call("GET", "/announcements?page=1&pageSize=20")
    check("公开公告列表包含新公告", st == 200 and any(a.get("id") == aid for a in (lst.get("data", {}).get("list") or [])), len(lst.get("data", {}).get("list") or []))

    # 统计与权限
    st, stat = call("GET", "/statistics/summary")
    check("统计摘要包含核心指标", st == 200 and stat.get("data", {}).get("eventCount", 0) >= 3 and stat.get("data", {}).get("matchCount", 0) >= 3, stat.get("data"))
    st, r = call("GET", "/users?page=1&pageSize=10", token=tokens["athlete1"])
    check("运动员不可查看用户列表（403）", st == 403, r.get("code"))
    st, r = call("GET", "/audit-logs?page=1&pageSize=10", token=tokens["athlete1"])
    check("运动员不可查看审计日志（403）", st == 403, r.get("code"))
    st, r = call("GET", "/audit-logs?page=1&pageSize=20", token=tokens["admin"])
    check("管理员可查看审计日志", st == 200 and r.get("data", {}).get("total", 0) > 0, r.get("data", {}).get("total"))
    st, r = call("GET", "/rankings?eventId=" + str(eid))
    check("新赛事积分榜可公开读取且名次 1/2", st == 200 and len(r.get("data", {}).get("list") or []) == 2, len(r.get("data", {}).get("list") or []))

    # 结束赛事后禁止修改关键字段
    st, _ = call("PATCH", f"/events/{eid}/status", {"status": "finished"}, tokens["staff"])
    st, r = call("PUT", f"/events/{eid}", {"name": "结束后改名"}, tokens["staff"])
    check("已结束赛事不可改关键字段（422）", st == 422, r.get("code"))

    ok = sum(1 for x in RESULTS if x["ok"])
    print(f"\nTOTAL {ok}/{len(RESULTS)} passed")
    out = Path(__file__).resolve().parent / "acceptance-api.json"
    out.write_text(json.dumps({"passed": ok, "total": len(RESULTS), "eventId": eid, "results": RESULTS}, ensure_ascii=False, indent=2), encoding="utf-8")
    sys.exit(0 if ok == len(RESULTS) else 1)


if __name__ == "__main__":
    main()
