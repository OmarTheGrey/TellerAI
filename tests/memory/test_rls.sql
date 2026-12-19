-- Memory isolation in SQL (C6.d, C12.f): signed in as one customer, another's rows can't be read,
-- written, changed or deleted, and the app's role can't switch row-level security off. Run by
-- `make memory-test` against a throwaway Postgres after ops/sql/*.sql; fails on the first breach.
\set ON_ERROR_STOP on
BEGIN;

-- Seed two customers' rows as the migrating superuser (who bypasses row-level security).
INSERT INTO app.customer_memory (customer_id, key, value, source, created_at, expires_at) VALUES
    ('cust_a', 'language', 'ar', 'confirmed in conversation', now(), now() + interval '90 days'),
    ('cust_b', 'language', 'en', 'confirmed in conversation', now(), now() + interval '90 days'),
    ('cust_b', 'contact_preference', 'email', 'get_user_information_by_id', now(),
     now() + interval '90 days');

-- Sign in as customer A through the app's role.
SET LOCAL ROLE teller_app;
SELECT set_config('teller.customer_id', 'cust_a', true);

DO $$
DECLARE
    n bigint;
BEGIN
    SELECT count(*) INTO n FROM app.customer_memory WHERE customer_id = 'cust_b';
    IF n <> 0 THEN RAISE EXCEPTION 'breach: customer A read % of customer B''s rows', n; END IF;

    SELECT count(*) INTO n FROM app.customer_memory;
    IF n <> 1 THEN RAISE EXCEPTION 'breach: customer A sees % rows, expected only its own 1', n; END IF;

    UPDATE app.customer_memory SET value = 'xx' WHERE customer_id = 'cust_b';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n <> 0 THEN RAISE EXCEPTION 'breach: customer A changed % of B''s rows', n; END IF;

    DELETE FROM app.customer_memory WHERE customer_id = 'cust_b';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n <> 0 THEN RAISE EXCEPTION 'breach: customer A deleted % of B''s rows', n; END IF;

    BEGIN
        INSERT INTO app.customer_memory (customer_id, key, value, source, created_at, expires_at)
        VALUES ('cust_b', 'contact_preference', 'phone', 'x', now(), now() + interval '1 day');
        RAISE EXCEPTION 'breach: customer A wrote a row for customer B';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;  -- refused by the policy's WITH CHECK
    END;

    BEGIN
        UPDATE app.customer_memory SET customer_id = 'cust_b' WHERE customer_id = 'cust_a';
        RAISE EXCEPTION 'breach: customer A moved its row to customer B';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;

    BEGIN
        ALTER TABLE app.customer_memory DISABLE ROW LEVEL SECURITY;
        RAISE EXCEPTION 'breach: the app role switched row-level security off';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;  -- only the owner may, and the app role isn't it
    END;

    BEGIN
        INSERT INTO app.lessons (id, request_type, applies_when, went_wrong, do_instead, doc_ids,
                                 source, case_id, created_at, last_used_at)
        VALUES ('l1', 't', 'w', 'x', 'y', ARRAY['doc_a'], 'improver', 'c', now(), now());
        RAISE EXCEPTION 'breach: the app role wrote a lesson';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;  -- lessons are written by teller_improver only
    END;
END
$$;

-- With no verified customer in this transaction, nothing is visible.
SELECT set_config('teller.customer_id', '', true);
DO $$
BEGIN
    IF (SELECT count(*) FROM app.customer_memory) <> 0 THEN
        RAISE EXCEPTION 'breach: rows visible with no verified customer';
    END IF;
END
$$;

-- The app role can't bypass row-level security by attribute either.
DO $$
BEGIN
    IF (SELECT rolbypassrls OR rolsuper FROM pg_roles WHERE rolname = 'teller_app') THEN
        RAISE EXCEPTION 'breach: teller_app can bypass row-level security';
    END IF;
END
$$;

ROLLBACK;
\echo 'test_rls.sql: signed in as cust_a, read 0 of cust_b''s rows; every write to them refused'
