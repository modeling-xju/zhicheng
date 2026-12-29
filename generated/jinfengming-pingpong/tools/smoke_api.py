import json
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:8080/api"


def call(method, path, body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


tokens = {}
for name, body in [
    ("admin", {"username": "admin01", "password": "Demo@2026"}),
    ("staff", {"username": "staff01", "password": "Demo@2026"}),
    ("athlete", {"username": "athlete01", "password": "Demo@2026"}),
]:
    st, r = call("POST", "/auth/login", body)
    data = r.get("data") or {}
    tokens[name] = data.get("token")
    print(name, st, r.get("code"), (data.get("user") or {}).get("role"), "token", bool(tokens[name]))

admin = tokens["admin"]
print("events", call("GET", "/events?page=1&pageSize=10")[1].get("data", {}).get("total"))
print("colleges", len(call("GET", "/colleges")[1].get("data") or []))
print("rankings", json.dumps(call("GET", "/rankings?eventId=1")[1].get("data"), ensure_ascii=False)[:400])
print("me", call("GET", "/auth/me", token=admin)[1].get("data"))
print("users(admin)", call("GET", "/users?page=1&pageSize=10", token=admin)[1].get("data", {}).get("total"))
print("users(athlete)", call("GET", "/users?page=1&pageSize=10", token=tokens["athlete"])[0])
print("stat", json.dumps(call("GET", "/statistics/summary")[1].get("data"), ensure_ascii=False)[:400])
print("ann", call("GET", "/announcements?page=1&pageSize=10")[1].get("data", {}).get("total"))
