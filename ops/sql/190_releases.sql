-- Releases and the canary (contracts sections 8 and 15; plan 09 task 6; decision 192).
-- app.releases: each prompt version's stage (10%, 50%, all, rolled back, retired) and why. At most
--   one version is current ('all') and at most one is live (10% or 50%). Written by teller_improver
--   only (contracts section 8); the app reads it.
-- app.assignments: each customer's version, pinned for the release it was made under. Written by
--   teller_app.
-- app.release_outcomes: one row per finished session on a version, what the canary judges. Written
--   by teller_app, read by the improver.
-- Times are epoch seconds from the canary's clock, which tests replace. Safe to run again.
CREATE SCHEMA IF NOT EXISTS app;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'teller_app') THEN
        CREATE ROLE teller_app NOLOGIN NOBYPASSRLS;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'teller_improver') THEN
        CREATE ROLE teller_improver NOLOGIN NOBYPASSRLS;
    END IF;
END
$$;
GRANT USAGE ON SCHEMA app TO teller_app, teller_improver;

CREATE TABLE IF NOT EXISTS app.releases (
    version          text PRIMARY KEY,
    baseline         text NOT NULL DEFAULT '',
    stage            text NOT NULL CHECK (stage IN ('10%', '50%', 'all', 'rolled back', 'retired')),
    reason           text NOT NULL DEFAULT '',
    started_at       double precision NOT NULL,
    stage_started_at double precision NOT NULL,
    updated_at       double precision NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS releases_one_current ON app.releases ((true)) WHERE stage = 'all';
CREATE UNIQUE INDEX IF NOT EXISTS releases_one_live ON app.releases ((true))
    WHERE stage IN ('10%', '50%');
REVOKE ALL ON app.releases FROM PUBLIC;
GRANT SELECT ON app.releases TO teller_app;
GRANT SELECT, INSERT, UPDATE ON app.releases TO teller_improver;

CREATE TABLE IF NOT EXISTS app.assignments (
    customer_id     text PRIMARY KEY CHECK (customer_id <> ''),
    version         text NOT NULL,
    release_version text NOT NULL DEFAULT '',  -- the live release when assigned ('' for none)
    assigned_at     double precision NOT NULL
);
REVOKE ALL ON app.assignments FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE ON app.assignments TO teller_app;
GRANT SELECT ON app.assignments TO teller_improver;

CREATE TABLE IF NOT EXISTS app.release_outcomes (
    id          bigserial PRIMARY KEY,
    version     text NOT NULL,
    customer_id text NOT NULL,
    resolved    boolean NOT NULL,
    failed      boolean NOT NULL,
    escalated   boolean NOT NULL,
    wrongful    boolean NOT NULL,
    cost_usd    double precision NOT NULL CHECK (cost_usd >= 0),
    at          double precision NOT NULL
);
CREATE INDEX IF NOT EXISTS release_outcomes_by_version ON app.release_outcomes (version, at);
REVOKE ALL ON app.release_outcomes FROM PUBLIC;
GRANT SELECT, INSERT ON app.release_outcomes TO teller_app;
GRANT USAGE ON SEQUENCE app.release_outcomes_id_seq TO teller_app;
GRANT SELECT ON app.release_outcomes TO teller_improver;
