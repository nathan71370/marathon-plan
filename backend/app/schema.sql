-- backend/app/schema.sql
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS plans (
  id            INTEGER PRIMARY KEY,
  name          TEXT NOT NULL,
  race_date     TEXT NOT NULL,
  race_name     TEXT NOT NULL,
  goal_time     TEXT NOT NULL,
  target_pace   TEXT NOT NULL,
  vma_kmh       REAL NOT NULL,
  hr_max        INTEGER NOT NULL,
  zones_json    TEXT NOT NULL,
  created_at    TEXT NOT NULL DEFAULT (datetime('now'))
) STRICT;

CREATE TABLE IF NOT EXISTS weeks (
  id            INTEGER PRIMARY KEY,
  plan_id       INTEGER NOT NULL REFERENCES plans(id) ON DELETE CASCADE,
  number        INTEGER NOT NULL,
  start_date    TEXT NOT NULL,
  end_date      TEXT NOT NULL,
  phase         TEXT NOT NULL,
  planned_km    REAL NOT NULL,
  notes         TEXT,
  UNIQUE (plan_id, number)
) STRICT;

CREATE INDEX IF NOT EXISTS idx_weeks_plan ON weeks(plan_id);

CREATE TABLE IF NOT EXISTS workouts (
  id              INTEGER PRIMARY KEY,
  week_id         INTEGER NOT NULL REFERENCES weeks(id) ON DELETE CASCADE,
  day_of_week     INTEGER NOT NULL,
  date            TEXT NOT NULL,
  original_date   TEXT NOT NULL,
  kind            TEXT NOT NULL,
  distance_km     REAL,
  description     TEXT NOT NULL,
  structure_json  TEXT,
  status          TEXT NOT NULL DEFAULT 'planned',
  modified_at     TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (week_id, day_of_week)
) STRICT;

CREATE INDEX IF NOT EXISTS idx_workouts_date   ON workouts(date);
CREATE INDEX IF NOT EXISTS idx_workouts_status ON workouts(status);
CREATE INDEX IF NOT EXISTS idx_workouts_week   ON workouts(week_id);

-- settings: key/value flags shared across the app.

CREATE TABLE IF NOT EXISTS settings (
  key     TEXT PRIMARY KEY,
  value   TEXT NOT NULL
) STRICT;

-- ──────────────────────────────────────────────────────────────
-- workout_pushes : audit trail of what was pushed to Garmin
-- ──────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS workout_pushes (
  id                   INTEGER PRIMARY KEY,
  workout_id           INTEGER NOT NULL REFERENCES workouts(id) ON DELETE CASCADE,
  garmin_workout_id    TEXT NOT NULL,
  scheduled_date       TEXT NOT NULL,
  content_hash         TEXT NOT NULL,
  pushed_at            TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (workout_id)
) STRICT;

-- ──────────────────────────────────────────────────────────────
-- credentials : single row, Garmin login encrypted (Fernet)
-- ──────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS credentials (
  id                        INTEGER PRIMARY KEY CHECK (id = 1),
  garmin_email_encrypted    BLOB NOT NULL,
  garmin_password_encrypted BLOB NOT NULL,
  updated_at                TEXT NOT NULL DEFAULT (datetime('now'))
) STRICT;

-- ──────────────────────────────────────────────────────────────
-- activities : Garmin pulls (phase 4)
-- ──────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS activities (
  id                       TEXT PRIMARY KEY,
  workout_id               INTEGER REFERENCES workouts(id) ON DELETE SET NULL,
  start_time               TEXT NOT NULL,
  type                     TEXT NOT NULL,
  distance_m               INTEGER NOT NULL,
  duration_s               INTEGER NOT NULL,
  avg_pace_s_per_km        INTEGER NOT NULL,
  avg_hr                   INTEGER,
  max_hr                   INTEGER,
  avg_cadence_spm          INTEGER,
  avg_stride_length_cm     INTEGER,
  avg_gct_ms               INTEGER,
  avg_vertical_osc_mm      INTEGER,
  avg_vertical_ratio       REAL,
  avg_power_w              INTEGER,
  calories                 INTEGER,
  elevation_gain_m         INTEGER,
  training_effect_aerobic  REAL,
  training_effect_anaerobic REAL,
  hr_zones_json            TEXT,
  hr_zones_plan_json       TEXT,
  splits_json              TEXT,
  hr_drift_pct             REAL,
  verdict_json             TEXT,
  raw_fit_blob             BLOB,
  fetched_at               TEXT NOT NULL DEFAULT (datetime('now')),
  -- day of the run in the runner's time zone (YYYY-MM-DD): what matching uses
  local_date               TEXT,
  -- who linked (or unlinked) the activity: 'auto' | 'manual' | NULL (never touched)
  match_source             TEXT
) STRICT;

CREATE INDEX IF NOT EXISTS idx_activities_workout ON activities(workout_id);
CREATE INDEX IF NOT EXISTS idx_activities_start   ON activities(start_time);

-- ──────────────────────────────────────────────────────────────
-- push_subscriptions : Web Push endpoints (phase 5)
-- ──────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS push_subscriptions (
  id            INTEGER PRIMARY KEY,
  endpoint      TEXT NOT NULL UNIQUE,
  p256dh        TEXT NOT NULL,
  auth          TEXT NOT NULL,
  user_agent    TEXT,
  created_at    TEXT NOT NULL DEFAULT (datetime('now')),
  last_sent_at  TEXT,
  last_error    TEXT
) STRICT;

CREATE INDEX IF NOT EXISTS idx_push_subs_endpoint ON push_subscriptions(endpoint);

-- ──────────────────────────────────────────────────────────────
-- ai_settings : single row, the account's own AI service key (Fernet)
-- ──────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS ai_settings (
  id             INTEGER PRIMARY KEY CHECK (id = 1),
  provider       TEXT NOT NULL,
  key_encrypted  BLOB NOT NULL,
  key_last4      TEXT NOT NULL,
  base_url       TEXT,
  model          TEXT,
  updated_at     TEXT NOT NULL DEFAULT (datetime('now'))
) STRICT;

-- ──────────────────────────────────────────────────────────────
-- tuneup_races : a shorter race run during the plan
-- result_s: the time typed by hand (else the matched run gives it)
-- before_json: {week: {id, notes}, workouts: [{workout_id, kind, …}]},
--              what the week held before the race was added
-- ──────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS tuneup_races (
  id            INTEGER PRIMARY KEY,
  workout_id    INTEGER NOT NULL UNIQUE REFERENCES workouts(id) ON DELETE CASCADE,
  distance_km   REAL NOT NULL,
  result_s      INTEGER,
  before_json   TEXT NOT NULL,
  created_at    TEXT NOT NULL DEFAULT (datetime('now'))
) STRICT;

-- ──────────────────────────────────────────────────────────────
-- plan_proposals : what the AI coach suggested for the sessions to come
-- status: running | ready | failed | applied | discarded | reverted
-- changes_json: [{workout_id, date, week_number, reason, before, after}]
-- applied_json: the "before" of every change really applied (for revert)
-- ──────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS plan_proposals (
  id            INTEGER PRIMARY KEY,
  status        TEXT NOT NULL,
  created_at    TEXT NOT NULL DEFAULT (datetime('now')),
  applied_at    TEXT,
  model         TEXT,
  note          TEXT,
  lang          TEXT NOT NULL DEFAULT 'fr',
  summary       TEXT,
  error_code    TEXT,
  changes_json  TEXT NOT NULL DEFAULT '[]',
  applied_json  TEXT
) STRICT;
