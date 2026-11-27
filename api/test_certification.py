"""Tests for the certificate gate. Run: python test_certification.py

Proves the two gates (registration, all slides), idempotency, revocation,
privacy of the public verify payload, and 1,000 certificates at volume.
"""

from pathlib import Path

from certification import (
    WATCH_THRESHOLD,
    NotEligible,
    accept_terms,
    connect,
    create_course,
    eligibility,
    issued_count,
    issue,
    record_watch,
    register_learner,
    revoke,
    verify,
    verify_email,
)

PASSED = 0
FAILED = []


def check(name, fn):
    global PASSED
    try:
        fn()
        PASSED += 1
        print(f"  ok   {name}")
    except Exception as exc:  # noqa: BLE001
        FAILED.append((name, exc))
        print(f"  FAIL {name}: {type(exc).__name__}: {exc}")


def fresh():
    """A course of 3 slides and one registered learner."""
    conn = connect(":memory:")
    course_id = create_course(
        conn, "CA-T1-2026", "Canadian Personal Income Tax 2026", "CA",
        [("Welcome", "video", 300), ("The T1 in one page", "text", 0), ("Practice return", "exercise", 600)],
    )
    learner = register_learner(conn, "a@example.com", "Ada Lovelace", "CA", "Ontario")
    return conn, course_id, learner


def complete_all(conn, course_id, learner, score=90.0):
    """Register, verify, accept terms and finish every slide. Assessment is optional."""
    verify_email(conn, learner)
    accept_terms(conn, learner)
    slides = conn.execute("SELECT id FROM slides WHERE course_id=?", (course_id,)).fetchall()
    for s in slides:
        record_watch(conn, learner, s["id"], 100.0)


def t_happy_path():
    conn, course_id, learner = fresh()
    complete_all(conn, course_id, learner)
    ok, reasons = eligibility(conn, learner, course_id)
    assert ok, reasons
    cert = issue(conn, learner, course_id)
    assert cert.serial.startswith("NFA-"), cert.serial
    assert cert.name_printed == "Ada Lovelace"
    assert cert.status == "valid"


def t_no_verified_email():
    conn, course_id, learner = fresh()
    accept_terms(conn, learner)
    for s in conn.execute("SELECT id FROM slides WHERE course_id=?", (course_id,)).fetchall():
        record_watch(conn, learner, s["id"], 100.0)
    ok, reasons = eligibility(conn, learner, course_id)
    assert not ok and any("email" in r for r in reasons), reasons
    try:
        issue(conn, learner, course_id)
        raise AssertionError("certificate issued without a verified email")
    except NotEligible:
        pass


def t_one_slide_missing():
    conn, course_id, learner = fresh()
    verify_email(conn, learner)
    accept_terms(conn, learner)
    slides = conn.execute("SELECT id FROM slides WHERE course_id=?", (course_id,)).fetchall()
    for s in slides[:-1]:
        record_watch(conn, learner, s["id"], 100.0)
    ok, reasons = eligibility(conn, learner, course_id)
    assert not ok and any("2 of 3" in r for r in reasons), reasons


def t_seeking_to_the_end_does_not_count():
    conn, course_id, learner = fresh()
    verify_email(conn, learner)
    accept_terms(conn, learner)
    slides = conn.execute("SELECT id FROM slides WHERE course_id=?", (course_id,)).fetchall()
    for s in slides:
        record_watch(conn, learner, s["id"], WATCH_THRESHOLD - 1)
    ok, reasons = eligibility(conn, learner, course_id)
    assert not ok and any("0 of 3" in r for r in reasons), reasons


def t_everyone_passes():
    """No assessment gate: every registered learner who finishes the slides gets a certificate."""
    conn, course_id, learner = fresh()
    complete_all(conn, course_id, learner)
    ok, reasons = eligibility(conn, learner, course_id)
    assert ok, reasons
    cert = issue(conn, learner, course_id)
    assert cert.status == "valid"


def t_issue_is_idempotent():
    conn, course_id, learner = fresh()
    complete_all(conn, course_id, learner)
    first = issue(conn, learner, course_id)
    second = issue(conn, learner, course_id)
    assert first.serial == second.serial
    assert issued_count(conn)["valid"] == 1


def t_revoke_and_verify():
    conn, course_id, learner = fresh()
    complete_all(conn, course_id, learner)
    cert = issue(conn, learner, course_id)
    revoke(conn, cert.serial, "issued in error")
    page = verify(conn, cert.serial)
    assert page["status"] == "revoked" and page["revoked_on"], page
    assert issued_count(conn)["valid"] == 0


def t_verify_leaks_nothing_private():
    conn, course_id, learner = fresh()
    complete_all(conn, course_id, learner)
    cert = issue(conn, learner, course_id)
    page = verify(conn, cert.serial)
    for forbidden in ("email", "learner_id", "region", "marketing_opt_in"):
        assert forbidden not in page, f"{forbidden} exposed in public verify payload"


def t_duplicate_email_rejected():
    conn, course_id, learner = fresh()
    try:
        register_learner(conn, "A@Example.com", "Impostor", "CA", "Ontario")
        raise AssertionError("duplicate email accepted")
    except Exception as exc:  # sqlite3.IntegrityError
        assert "UNIQUE" in str(exc).upper() or "unique" in str(exc), exc


def t_volume_1000():
    """The target is 100,000 certificates; prove the gate and serials hold at 1,000."""
    db = Path("volume_test.db")
    if db.exists():
        db.unlink()
    conn = connect(db)
    try:
        course_id = create_course(
            conn, "CA-T1-2026", "Canadian Personal Income Tax 2026", "CA",
            [("Welcome", "video", 300), ("T1", "video", 600), ("Review", "exercise", 300)],
        )
        slide_ids = [r["id"] for r in conn.execute("SELECT id FROM slides WHERE course_id=?", (course_id,))]
        serials = []
        for i in range(1000):
            learner = register_learner(conn, f"learner{i}@example.com", f"Learner {i}", "CA", "Ontario")
            verify_email(conn, learner)
            accept_terms(conn, learner)
            for sid in slide_ids:
                record_watch(conn, learner, sid, 100.0)
            serials.append(issue(conn, learner, course_id).serial)

        assert len(set(serials)) == 1000, "serial collision"
        assert serials[0].endswith("-000001") and serials[-1].endswith("-001000"), serials[-3:]
        assert issued_count(conn)["valid"] == 1000
    finally:
        conn.close()
        if db.exists():
            db.unlink()


def main():
    print("certificate gate — rules")
    for name, fn in [
        ("registration + all slides => certificate", t_happy_path),
        ("everyone who finishes the slides passes", t_everyone_passes),
        ("no verified email => no certificate", t_no_verified_email),
        ("one slide missing => no certificate", t_one_slide_missing),
        ("94% watched does not count as complete", t_seeking_to_the_end_does_not_count),
        ("issuing twice returns the first certificate", t_issue_is_idempotent),
        ("revoke then verify", t_revoke_and_verify),
        ("public verify exposes no private data", t_verify_leaks_nothing_private),
        ("duplicate email rejected", t_duplicate_email_rejected),
        ("1,000 certificates at volume", t_volume_1000),
    ]:
        check(name, fn)

    print(f"\n{PASSED} passed, {len(FAILED)} failed")
    if FAILED:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
