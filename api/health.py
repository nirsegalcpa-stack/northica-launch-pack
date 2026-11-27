"""Health probe for Fly (and a smoke check anywhere)."""

import json
import sys
import urllib.request

base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080"

checks = []


def ok(label, cond, detail=""):
    checks.append((label, bool(cond), detail))


try:
    with urllib.request.urlopen(base + "/", timeout=10) as r:
        body = r.read().decode()
    ok("hub page", r.status == 200 and "Learn taxes where you live" in body)
except Exception as exc:  # noqa: BLE001
    ok("hub page", False, str(exc))

try:
    with urllib.request.urlopen(base + "/api/stats", timeout=10) as r:
        stats = json.loads(r.read())
    ok("api stats", r.status == 200 and "valid" in stats, json.dumps(stats))
except Exception as exc:  # noqa: BLE001
    ok("api stats", False, str(exc))

try:
    with urllib.request.urlopen(base + "/ca/en/on.html", timeout=10) as r:
        page = r.read().decode()
    ok("jurisdiction page", r.status == 200 and "Ontario" in page)
    ok("form stores session", "nfa_session" in page)
except Exception as exc:  # noqa: BLE001
    ok("jurisdiction page", False, str(exc))

failures = 0
for label, passed, detail in checks:
    print(f"  {'ok  ' if passed else 'FAIL'} {label} {detail}")
    failures += 0 if passed else 1

print("HEALTHY" if failures == 0 else f"{failures} FAILED")
sys.exit(1 if failures else 0)
