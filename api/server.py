"""Registration + progress + certificate API. Standard library only.

Serves the generated site from ./site and the JSON API from /api/*.

    python server.py            # http://127.0.0.1:8080
    python test_server.py       # end-to-end test

Endpoints
    POST /api/register            {full_name,email,country,region,terms} -> {token}
    POST /api/verify-email        {token}          mark the email verified
    POST /api/watch               {token,slide_id,pct}
    POST /api/certificate         {token}          issue (or return) the certificate
    GET  /api/status              {token}
    GET  /api/verify/<serial>     public verification payload
    GET  /api/stats               issued counters
"""

from __future__ import annotations

import json
import os
import re
import secrets
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import certification as cert

HERE = Path(__file__).parent
# Overridable so the same code runs locally and in a container.
SITE = Path(os.environ.get("SITE_DIR") or (HERE.parent / "launch-pack" / "site"))
DB = Path(os.environ.get("DB_PATH") or (HERE / "learners.db"))
BIND = os.environ.get("BIND", "127.0.0.1")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")

# 61 slides for Canada, 76 for the US, as the courses state publicly.
COURSES = {
    "CA": ("CA-T1-2026", "Canadian Personal Income Tax 2026", 61),
    "US": ("US-1040-2026", "US Individual Income Tax 2026", 76),
}


def connect() -> sqlite3.Connection:
    conn = cert.connect(DB)
    for country, (code, title, count) in COURSES.items():
        row = conn.execute("SELECT id FROM courses WHERE code=?", (code,)).fetchone()
        if row is None:
            cert.create_course(conn, code, title, country,
                               [(f"Lesson {i}", "video", 480) for i in range(1, count + 1)])
    conn.execute("CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, learner_id INTEGER NOT NULL, created_at TEXT NOT NULL)")
    return conn


def db() -> sqlite3.Connection:
    return connect()


class Handler(BaseHTTPRequestHandler):
    server_version = "NorthicaSignup/1.0"

    # ── helpers ─────────────────────────────────────────────
    def _cors(self) -> None:
        """Allow the static mirror (GitHub Pages) to post registrations here."""
        self.send_header("access-control-allow-origin", "*")
        self.send_header("access-control-allow-headers", "content-type,x-session")
        self.send_header("access-control-allow-methods", "GET,POST,OPTIONS")

    def _json(self, code: int, payload) -> None:
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json; charset=utf-8")
        self.send_header("content-length", str(len(body)))
        self.send_header("x-content-type-options", "nosniff")
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("access-control-max-age", "86400")
        self.end_headers()

    def _body(self) -> dict:
        n = int(self.headers.get("content-length") or 0)
        if n > 10_000 or n <= 0:
            return {}
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return {}

    def _learner(self, conn, token: str | None) -> int | None:
        if not token:
            return None
        row = conn.execute("SELECT learner_id FROM sessions WHERE token=?", (token,)).fetchone()
        return row["learner_id"] if row else None

    def log_message(self, fmt, *args):  # quieter logs
        if "/api/" in (args[0] if args else ""):
            return
        super().log_message(fmt, *args)

    # ── routes ──────────────────────────────────────────────
    def do_GET(self):
        path = urlparse(self.path).path
        if path.startswith("/api/"):
            return self.api_get(path)
        return self.static(path)

    def do_POST(self):
        path = urlparse(self.path).path
        if not path.startswith("/api/"):
            return self._json(404, {"error": "not found"})
        return self.api_post(path)

    def _count_view(self, conn_ok: bool, path: str) -> None:
        """Aggregate page view: no IP, no cookie, no identifier."""
        try:
            today = cert.now()[:10]
            conn = db()
            try:
                conn.execute(
                    "INSERT INTO pageviews (path, day, n) VALUES (?,?,1) "
                    "ON CONFLICT(path, day) DO UPDATE SET n = n + 1", (path, today))
            finally:
                conn.close()
        except Exception:
            pass

    def static(self, path: str):
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        target = (SITE / rel).resolve()
        if SITE.resolve() not in target.parents and target != SITE.resolve():
            return self._json(403, {"error": "forbidden"})
        if target.is_dir():
            target = target / "index.html"
        if not target.is_file():
            return self._json(404, {"error": "not found"})
        body = target.read_bytes()
        if target.suffix == ".html":
            self._count_view(conn_ok=True, path=rel)
        ctype = {".html": "text/html; charset=utf-8", ".css": "text/css",
                 ".js": "application/javascript", ".xml": "application/xml",
                 ".txt": "text/plain"}.get(target.suffix, "application/octet-stream")
        self.send_response(200)
        self.send_header("content-type", ctype)
        self.send_header("content-length", str(len(body)))
        self.send_header("x-content-type-options", "nosniff")
        self.send_header("referrer-policy", "strict-origin-when-cross-origin")
        self.end_headers()
        self.wfile.write(body)

    def api_get(self, path: str):
        conn = db()
        try:
            if path.startswith("/api/verify/"):
                serial = path.rsplit("/", 1)[-1]
                found = cert.verify(conn, serial)
                return self._json(200 if found else 404, found or {"error": "unknown serial"})
            if path == "/api/stats":
                counts = cert.issued_count(conn)
                regs = conn.execute("SELECT COUNT(*) AS n FROM learners").fetchone()["n"]
                by_source = conn.execute(
                    "SELECT COALESCE(source,'direct') AS source, COUNT(*) AS n "
                    "FROM learners GROUP BY 1 ORDER BY n DESC LIMIT 20"
                ).fetchall()
                counts["registrations"] = regs
                counts["by_source"] = [dict(r) for r in by_source]
                views = conn.execute("SELECT COALESCE(SUM(n),0) AS v FROM pageviews").fetchone()["v"]
                counts["pageviews"] = views
                counts["conversion_pct"] = round(100.0 * regs / views, 2) if views else None
                return self._json(200, counts)
            if path == "/api/status":
                token = self.headers.get("x-session")
                learner = self._learner(conn, token)
                if not learner:
                    return self._json(401, {"error": "no session"})
                row = conn.execute("SELECT country FROM learners WHERE id=?", (learner,)).fetchone()
                code = COURSES[row["country"]][0]
                course = conn.execute("SELECT id FROM courses WHERE code=?", (code,)).fetchone()["id"]
                ok, reasons = cert.eligibility(conn, learner, course)
                total = conn.execute("SELECT slides_total FROM courses WHERE id=?", (course,)).fetchone()
                done = conn.execute(
                    "SELECT COUNT(*) AS n FROM progress p JOIN slides s ON s.id=p.slide_id "
                    "WHERE p.learner_id=? AND s.course_id=? AND p.completed_at IS NOT NULL",
                    (learner, course)).fetchone()["n"]
                country = conn.execute("SELECT country FROM learners WHERE id=?", (learner,)).fetchone()["country"]
                return self._json(200, {"eligible": ok, "reasons": reasons,
                                        "country": country,
                                        "completed": done,
                                        "total": total["slides_total"] if total else 0})
            if path == "/api/slides":
                token = self.headers.get("x-session")
                learner = self._learner(conn, token)
                if not learner:
                    return self._json(401, {"error": "no session"})
                row = conn.execute("SELECT country FROM learners WHERE id=?", (learner,)).fetchone()
                code = COURSES[row["country"]][0]
                course = conn.execute("SELECT id FROM courses WHERE code=?", (code,)).fetchone()["id"]
                slides = conn.execute(
                    "SELECT id, ord, title FROM slides WHERE course_id=? ORDER BY ord", (course,)
                ).fetchall()
                return self._json(200, {"slides": [dict(s) for s in slides],
                                        "count": len(slides)})
            return self._json(404, {"error": "not found"})
        finally:
            conn.close()

    def api_post(self, path: str):
        data = self._body()
        conn = db()
        try:
            if path == "/api/register":
                return self.register(conn, data)
            token = data.get("token") or self.headers.get("x-session")
            learner = self._learner(conn, token)
            if not learner:
                return self._json(401, {"error": "no session"})

            if path == "/api/verify-email":
                cert.verify_email(conn, learner)
                return self._json(200, {"verified": True})

            if path == "/api/watch":
                try:
                    slide_id = int(data["slide_id"]); pct = float(data["pct"])
                except (KeyError, TypeError, ValueError):
                    return self._json(400, {"error": "slide_id and pct required"})
                done = cert.record_watch(conn, learner, slide_id, pct)
                return self._json(200, {"completed": done})

            if path == "/api/certificate":
                row = conn.execute("SELECT country FROM learners WHERE id=?", (learner,)).fetchone()
                code = COURSES[row["country"]][0]
                course = conn.execute("SELECT id FROM courses WHERE code=?", (code,)).fetchone()["id"]
                try:
                    c = cert.issue(conn, learner, course)
                except cert.NotEligible as exc:
                    return self._json(409, {"error": "not eligible", "reasons": exc.reasons})
                return self._json(201, {"serial": c.serial, "name": c.name_printed,
                                        "issued": c.issued_at[:10]})

            return self._json(404, {"error": "not found"})
        finally:
            conn.close()

    def register(self, conn, data: dict):
        name = (data.get("full_name") or "").strip()
        email = (data.get("email") or "").strip().lower()
        country = (data.get("country") or "").upper()
        region = (data.get("region") or "").strip()

        if not data.get("terms"):
            return self._json(400, {"error": "terms must be accepted"})
        if not EMAIL_RE.match(email):
            return self._json(400, {"error": "invalid email"})
        if not name or len(name) > 80:
            return self._json(400, {"error": "name required"})
        if country not in COURSES:
            return self._json(400, {"error": "country must be CA or US"})
        if not region:
            return self._json(400, {"error": "region required"})

        try:
            learner = cert.register_learner(conn, email, name, country, region,
                                            source=data.get("source"))
            # registration is only complete with the terms on record
            cert.accept_terms(conn, learner, marketing_opt_in=bool(data.get("marketing_opt_in")))
        except sqlite3.IntegrityError:
            row = conn.execute("SELECT id FROM learners WHERE email=?", (email,)).fetchone()
            learner = row["id"] if row else None
            if learner is None:
                return self._json(400, {"error": "could not register"})

        token = secrets.token_urlsafe(24)
        conn.execute("INSERT INTO sessions (token, learner_id, created_at) VALUES (?,?,?)",
                     (token, learner, cert.now()))
        return self._json(201, {"token": token, "registered": True})


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", "8080"))
    DB.parent.mkdir(parents=True, exist_ok=True)
    conn = db(); conn.close()
    srv = ThreadingHTTPServer((BIND, port), Handler)
    print(f"serving {SITE} + API on http://{BIND}:{port}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
