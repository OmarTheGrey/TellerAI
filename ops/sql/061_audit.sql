-- The audit log (contracts section 7; M6): one row per decision, each chained to the one before by
-- hash. Append only: updates, deletes and truncates are refused by trigger, and the head row (last
-- sequence number and hash) only moves forward, so a row removed from the end is still found by
-- `make audit-verify`. Times are epoch seconds from the log's clock. Safe to run again.
CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE IF NOT EXISTS app.audit_log (
    seq            bigint PRIMARY KEY CHECK (seq > 0),
    ts             double precision NOT NULL,
    actor          text NOT NULL,
    event          text NOT NULL,
    rule_id        text NOT NULL DEFAULT '',
    prompt_version text NOT NULL DEFAULT '',
    trace_id       text NOT NULL DEFAULT '',
    thread_id      text NOT NULL DEFAULT '',
    payload        jsonb NOT NULL,           -- redacted before it is written
    prev_hash      text NOT NULL,
    hash           text NOT NULL
);

CREATE TABLE IF NOT EXISTS app.audit_head (
    id   boolean PRIMARY KEY DEFAULT true CHECK (id),
    seq  bigint NOT NULL,
    hash text NOT NULL
);
INSERT INTO app.audit_head (id, seq, hash) VALUES (true, 0, repeat('0', 64)) ON CONFLICT DO NOTHING;

CREATE OR REPLACE FUNCTION app.audit_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'app.audit_log is append-only';
END
$$;

CREATE OR REPLACE FUNCTION app.audit_advance_head() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    UPDATE app.audit_head SET seq = NEW.seq, hash = NEW.hash WHERE id;
    RETURN NEW;
END
$$;

CREATE OR REPLACE FUNCTION app.audit_head_forward() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.seq <= OLD.seq THEN
        RAISE EXCEPTION 'app.audit_head only moves forward';
    END IF;
    RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS audit_no_change ON app.audit_log;
CREATE TRIGGER audit_no_change BEFORE UPDATE OR DELETE ON app.audit_log
    FOR EACH ROW EXECUTE FUNCTION app.audit_append_only();
DROP TRIGGER IF EXISTS audit_no_truncate ON app.audit_log;
CREATE TRIGGER audit_no_truncate BEFORE TRUNCATE ON app.audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION app.audit_append_only();
DROP TRIGGER IF EXISTS audit_head_advance ON app.audit_log;
CREATE TRIGGER audit_head_advance AFTER INSERT ON app.audit_log
    FOR EACH ROW EXECUTE FUNCTION app.audit_advance_head();
DROP TRIGGER IF EXISTS audit_head_forward ON app.audit_head;
CREATE TRIGGER audit_head_forward BEFORE UPDATE ON app.audit_head
    FOR EACH ROW EXECUTE FUNCTION app.audit_head_forward();
DROP TRIGGER IF EXISTS audit_head_no_delete ON app.audit_head;
CREATE TRIGGER audit_head_no_delete BEFORE DELETE ON app.audit_head
    FOR EACH ROW EXECUTE FUNCTION app.audit_append_only();

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'teller_app') THEN
        CREATE ROLE teller_app NOLOGIN;
    END IF;
END
$$;
GRANT USAGE ON SCHEMA app TO teller_app;
GRANT SELECT, INSERT ON app.audit_log TO teller_app;
GRANT SELECT, UPDATE ON app.audit_head TO teller_app;
REVOKE UPDATE, DELETE, TRUNCATE ON app.audit_log FROM PUBLIC, teller_app;
