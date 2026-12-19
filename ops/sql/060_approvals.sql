-- Approvals (contracts section 7; M6). One row per approval request. An approval covers one call
-- hash (inner tool, every argument, customer), is used once, and expires after 5 minutes.
-- Times are epoch seconds from the approval store's clock, which tests replace. Safe to run again.
CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE IF NOT EXISTS app.approvals (
    approval_id  text PRIMARY KEY,
    thread_id    text NOT NULL,
    call_hash    text NOT NULL,
    rule_id      text NOT NULL,
    evidence     jsonb NOT NULL DEFAULT '[]'::jsonb,
    requested_at double precision NOT NULL,
    expires_at   double precision NOT NULL,
    status       text NOT NULL DEFAULT 'pending'
                 CHECK (status IN ('pending', 'granted', 'declined', 'expired', 'consumed')),
    decided_by   text,
    decided_at   double precision,
    consumed_at  double precision,
    CHECK (expires_at > requested_at)
);

CREATE INDEX IF NOT EXISTS approvals_by_call ON app.approvals (thread_id, call_hash, status);
CREATE INDEX IF NOT EXISTS approvals_by_expiry ON app.approvals (status, expires_at);

-- The app role (contracts section 8) reads and updates approvals; nobody deletes them.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'teller_app') THEN
        CREATE ROLE teller_app NOLOGIN;
    END IF;
END
$$;
GRANT USAGE ON SCHEMA app TO teller_app;
GRANT SELECT, INSERT, UPDATE ON app.approvals TO teller_app;
REVOKE DELETE, TRUNCATE ON app.approvals FROM PUBLIC, teller_app;
