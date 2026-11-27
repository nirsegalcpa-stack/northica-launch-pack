"""End-to-end test of the signup + certificate API. Run: python test_server.py"""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import certification as cert
import server

PORT = 8091
BASE = f"http://127.0.0.1:{PORT}"


def call(method: str, path: str, payload=None, token: str | None = None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if data:
        req.add_header("content-type", "application/json")
    if token:
        req.add_header("x-session", token)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        body = e.read()
        try:
            return e.code, json.loads(body or b"{}")
        except json.JSONDecodeError:
            return e.code, {"raw": body.decode(errors="replace")}


def main() -> None:
    db_file = Path(server.DB)
    if db_file.exists():
        db_file.unlink()

    srv = ThreadingHTTPServer(("127.0.0.1", PORT), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    failures = 0

    def expect(label, cond, detail=""):
        nonlocal failures
        if cond:
            print(f"  ok   {label}")
        else:
            failures += 1
            print(f"  FAIL {label} {detail}")

    # 1. registration
    code, out = call("POST", "/api/register", {
        "full_name": "Ada Lovelace", "email": "ada@example.com",
        "country": "CA", "region": "Ontario", "terms": True})
    expect("register returns 201 + token", code == 201 and "token" in out, f"{code} {out}")
    token = out.get("token")

    # 2. duplicate email still returns a session
    code2, out2 = call("POST", "/api/register", {
        "full_name": "Ada Lovelace", "email": "ADA@example.com",
        "country": "CA", "region": "Ontario", "terms": True})
    expect("duplicate email reuses the learner", code2 == 201 and out2.get("token"), f"{code2} {out2}")

    # 3. validation
    code3, _ = call("POST", "/api/register", {"full_name": "X", "email": "bad", "country": "CA",
                                              "region": "Ontario", "terms": True})
    expect("bad email rejected", code3 == 400)
    code4, _ = call("POST", "/api/register", {"full_name": "X", "email": "x@example.com",
                                              "country": "CA", "region": "Ontario", "terms": False})
    expect("terms required", code4 == 400)

    # 4. certificate refused before any progress
    code5, out5 = call("POST", "/api/certificate", {"token": token})
    expect("certificate refused at 0 slides", code5 == 409, f"{code5} {out5}")

    # 5. verify email + watch every slide
    code6, _ = call("POST", "/api/verify-email", {"token": token})
    expect("email verified", code6 == 200)

    conn = cert.connect(db_file)
    course_id = conn.execute("SELECT id FROM courses WHERE code='CA-T1-2026'").fetchone()["id"]
    slides = [r["id"] for r in conn.execute(
        "SELECT id FROM slides WHERE course_id=? ORDER BY ord", (course_id,))]
    conn.close()
    expect("course seeded with 61 slides", len(slides) == 61, str(len(slides)))

    for sid in slides[:-1]:
        s, _ = call("POST", "/api/watch", {"token": token, "slide_id": sid, "pct": 100})
        if s != 200:
            break
    code7, out7 = call("POST", "/api/certificate", {"token": token})
    expect("certificate refused with 60 of 61", code7 == 409, f"{code7} {out7}")

    call("POST", "/api/watch", {"token": token, "slide_id": slides[-1], "pct": 100})

    # 6. issue
    code8, out8 = call("POST", "/api/certificate", {"token": token})
    expect("certificate issued at 61/61", code8 == 201 and out8.get("serial", "").startswith("NFA-"),
           f"{code8} {out8}")
    serial = out8.get("serial")

    # 7. idempotent
    code9, out9 = call("POST", "/api/certificate", {"token": token})
    expect("second request returns same serial", code9 == 201 and out9.get("serial") == serial)

    # 8. public verify
    code10, out10 = call("GET", f"/api/verify/{serial}")
    expect("verify returns valid", code10 == 200 and out10.get("status") == "valid", f"{code10} {out10}")
    expect("verify leaks no email", "email" not in out10, str(out10))

    code11, _ = call("GET", "/api/verify/NFA-1999-CA-999999")
    expect("unknown serial is 404", code11 == 404)

    # 9. stats + static
    code12, out12 = call("GET", "/api/stats")
    expect("stats count 1 valid", code12 == 200 and out12.get("valid") == 1, str(out12))

    req = urllib.request.Request(BASE + "/")
    with urllib.request.urlopen(req, timeout=10) as r:
        body = r.read().decode()
    expect("hub page served", r.status == 200 and "Learn taxes where you live" in body)

    srv.shutdown()
    if db_file.exists():
        db_file.unlink()

    print(f"\n{'ALL PASSED' if failures == 0 else str(failures) + ' FAILED'}")
    raise SystemExit(1 if failures else 0)


if __name__ == "__main__":
    main()
