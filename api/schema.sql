-- Northica certificate service — reference schema (SQLite for dev; Postgres in production).
-- One row per real learner. No certificate exists without a verified registration.

PRAGMA foreign_keys = ON;

CREATE TABLE learners (
  id                INTEGER PRIMARY KEY,
  email             TEXT NOT NULL UNIQUE COLLATE NOCASE,
  full_name         TEXT NOT NULL,              -- legal name, printed on the certificate
  country           TEXT NOT NULL CHECK (country IN ('CA','US')),
  region            TEXT NOT NULL,              -- province / state
  registered_at     TEXT NOT NULL,
  email_verified_at TEXT,                       -- NULL = not verified = no certificate
  terms_accepted_at TEXT,                       -- registration is not complete without this
  marketing_opt_in  INTEGER NOT NULL DEFAULT 0, -- unticked by default (CASL)
  source            TEXT                        -- attribution: utm_source, referrer or 'direct'
);

CREATE TABLE courses (
  id           INTEGER PRIMARY KEY,
  code         TEXT NOT NULL UNIQUE,            -- e.g. CA-T1-2026
  title        TEXT NOT NULL,
  country      TEXT NOT NULL CHECK (country IN ('CA','US')),
  slides_total INTEGER NOT NULL CHECK (slides_total > 0)
);

CREATE TABLE slides (
  id        INTEGER PRIMARY KEY,
  course_id INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
  ord       INTEGER NOT NULL,
  title     TEXT NOT NULL,
  kind      TEXT NOT NULL CHECK (kind IN ('video','text','exercise')),
  duration_s INTEGER NOT NULL DEFAULT 0,
  UNIQUE (course_id, ord)
);

-- Written only when a slide is genuinely finished; the app never trusts the client.
CREATE TABLE progress (
  learner_id   INTEGER NOT NULL REFERENCES learners(id) ON DELETE CASCADE,
  slide_id     INTEGER NOT NULL REFERENCES slides(id) ON DELETE CASCADE,
  watch_pct    REAL NOT NULL DEFAULT 0,         -- highest recorded position, 0..100
  completed_at TEXT,                            -- NULL = in progress
  PRIMARY KEY (learner_id, slide_id)
);

CREATE TABLE assessments (
  learner_id INTEGER NOT NULL REFERENCES learners(id) ON DELETE CASCADE,
  course_id  INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
  score      REAL NOT NULL,
  passed_at  TEXT,
  PRIMARY KEY (learner_id, course_id)
);

CREATE TABLE certificates (
  id           INTEGER PRIMARY KEY,
  serial       TEXT NOT NULL UNIQUE,            -- NFA-2026-CA-000001
  learner_id   INTEGER NOT NULL REFERENCES learners(id),
  course_id    INTEGER NOT NULL REFERENCES courses(id),
  name_printed TEXT NOT NULL,                   -- frozen at issue time
  issued_at    TEXT NOT NULL,
  status       TEXT NOT NULL DEFAULT 'valid' CHECK (status IN ('valid','revoked')),
  revoked_at   TEXT,
  revoke_reason TEXT,
  UNIQUE (learner_id, course_id)                -- one certificate per learner per course
);

-- Atomic per-country-per-year sequence for serial allocation.
CREATE TABLE serial_counters (
  scope TEXT PRIMARY KEY,                       -- '2026:CA'
  next_n INTEGER NOT NULL
);

-- First-party page views, aggregate only: no IP, no cookie, no identifier.
CREATE TABLE pageviews (
  path TEXT NOT NULL,
  day  TEXT NOT NULL,
  n    INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (path, day)
);

CREATE INDEX idx_progress_learner ON progress(learner_id);
CREATE INDEX idx_cert_serial ON certificates(serial);
