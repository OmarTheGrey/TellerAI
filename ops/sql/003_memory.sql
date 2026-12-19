-- Memory (contracts section 8; HANDOFF "Memory and retrieval"; WP 4.5; decision 006).
--
-- customer_memory: language, contact preference and past case outcomes, written only after
--   verification. Row-level security keyed to the per-transaction setting teller.customer_id,
--   which the app sets to the verified customer; FORCE makes it apply to the table owner too, and
--   teller_app has NOBYPASSRLS, so the app can never read or write another customer's rows.
-- lessons, exemplars: written by teller_improver and nothing else; the app reads them and may only
--   mark a lesson used (its last_used_at column).
-- Expiry: every read filters on the expiry time with the caller's clock; app.purge_expired
--   deletes what has expired (the nightly job). Safe to run again.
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

CREATE TABLE IF NOT EXISTS app.customer_memory (
    customer_id text NOT NULL CHECK (customer_id <> ''),
    key         text NOT NULL CHECK (key IN ('language', 'contact_preference')
                                     OR key ~ '^case_outcome:[A-Za-z0-9_.:-]+$'),
    value       text NOT NULL,
    source      text NOT NULL,          -- the confirmed fact it came from
    created_at  timestamptz NOT NULL,
    expires_at  timestamptz NOT NULL CHECK (expires_at > created_at),
    PRIMARY KEY (customer_id, key)
);
CREATE INDEX IF NOT EXISTS customer_memory_expiry ON app.customer_memory (expires_at);

ALTER TABLE app.customer_memory ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.customer_memory FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS customer_memory_own ON app.customer_memory;
CREATE POLICY customer_memory_own ON app.customer_memory
    USING (customer_id = current_setting('teller.customer_id', true))
    WITH CHECK (customer_id = current_setting('teller.customer_id', true));
REVOKE ALL ON app.customer_memory FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE, DELETE ON app.customer_memory TO teller_app;

CREATE TABLE IF NOT EXISTS app.lessons (
    id            text PRIMARY KEY,
    request_type  text NOT NULL,
    applies_when  text NOT NULL,
    went_wrong    text NOT NULL,
    do_instead    text NOT NULL,
    doc_ids       text[] NOT NULL CHECK (cardinality(doc_ids) > 0),  -- must cite policy
    source        text NOT NULL CHECK (source = 'improver'),
    case_id       text NOT NULL,         -- the confirmed dev failure it came from
    created_at    timestamptz NOT NULL,
    last_used_at  timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS lessons_by_type ON app.lessons (request_type, last_used_at DESC);
REVOKE ALL ON app.lessons FROM PUBLIC;
GRANT SELECT ON app.lessons TO teller_app;
GRANT UPDATE (last_used_at) ON app.lessons TO teller_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON app.lessons TO teller_improver;

CREATE TABLE IF NOT EXISTS app.exemplars (
    id             text PRIMARY KEY,
    request_type   text NOT NULL,
    prompt_version text NOT NULL,
    case_id        text NOT NULL,        -- a successful dev run
    summary        text NOT NULL,
    steps          jsonb NOT NULL,
    created_at     timestamptz NOT NULL,
    retired_at     timestamptz           -- set when its prompt version retires
);
CREATE INDEX IF NOT EXISTS exemplars_by_type ON app.exemplars (request_type) WHERE retired_at IS NULL;
REVOKE ALL ON app.exemplars FROM PUBLIC;
GRANT SELECT ON app.exemplars TO teller_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON app.exemplars TO teller_improver;

-- The nightly job: delete expired customer memory, lessons unused for lesson_idle_days, and
-- conversation checkpoints older than conversation_days (when the checkpoint tables exist).
-- SECURITY DEFINER, owned by the migrating superuser, so it can see every customer's rows; it
-- only ever deletes, and only expired rows.
CREATE OR REPLACE FUNCTION app.purge_expired(
    at timestamptz, lesson_idle_days integer, conversation_days integer
) RETURNS TABLE (kind text, deleted bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, app, pg_temp AS $$
DECLARE
    n bigint;
BEGIN
    DELETE FROM app.customer_memory WHERE expires_at <= at;
    GET DIAGNOSTICS n = ROW_COUNT;
    kind := 'customer_memory'; deleted := n; RETURN NEXT;

    DELETE FROM app.lessons WHERE last_used_at <= at - make_interval(days => lesson_idle_days);
    GET DIAGNOSTICS n = ROW_COUNT;
    kind := 'lessons'; deleted := n; RETURN NEXT;

    n := 0;
    IF to_regclass('graph.checkpoints') IS NOT NULL THEN
        WITH old AS (
            SELECT thread_id FROM graph.checkpoints
            GROUP BY thread_id
            HAVING max((checkpoint ->> 'ts')::timestamptz)
                   <= at - make_interval(days => conversation_days)
        ), w AS (
            DELETE FROM graph.checkpoint_writes WHERE thread_id IN (SELECT thread_id FROM old)
        ), b AS (
            DELETE FROM graph.checkpoint_blobs WHERE thread_id IN (SELECT thread_id FROM old)
        )
        DELETE FROM graph.checkpoints WHERE thread_id IN (SELECT thread_id FROM old);
        GET DIAGNOSTICS n = ROW_COUNT;
    END IF;
    kind := 'checkpoints'; deleted := n; RETURN NEXT;
END
$$;
REVOKE ALL ON FUNCTION app.purge_expired(timestamptz, integer, integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.purge_expired(timestamptz, integer, integer) TO teller_app;
