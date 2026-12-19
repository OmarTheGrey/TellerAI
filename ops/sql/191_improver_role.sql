-- The improver's database role (contracts sections 8 and 15; HANDOFF "Automatic loop": the loop can
-- change only prompts, lessons and exemplars; plan 09 task 5; decision 193).
-- Runs after every other migration and states the role's whole access: it may write lessons,
-- exemplars and releases, read what the canary judges, and nothing else. In particular it can't
-- touch approvals, the audit log, customer memory, documents, graph state or the bank's worlds.
-- Safe to run again.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'teller_improver') THEN
        CREATE ROLE teller_improver NOLOGIN;
    END IF;
END
$$;
ALTER ROLE teller_improver NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION;

-- Nothing anywhere, first: every schema the migrations create, and public (the bank's tables).
DO $$
DECLARE
    s text;
BEGIN
    FOREACH s IN ARRAY ARRAY['public', 'app', 'graph'] LOOP
        IF EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = s) THEN
            EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA %I FROM teller_improver', s);
            EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA %I FROM teller_improver', s);
            EXECUTE format('REVOKE ALL ON ALL FUNCTIONS IN SCHEMA %I FROM teller_improver', s);
        END IF;
    END LOOP;
END
$$;
REVOKE CREATE ON SCHEMA public FROM teller_improver;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'graph') THEN
        REVOKE ALL ON SCHEMA graph FROM teller_improver;
    END IF;
END
$$;
REVOKE CREATE ON SCHEMA app FROM teller_improver;
GRANT USAGE ON SCHEMA app TO teller_improver;

-- Then exactly what it needs.
GRANT SELECT, INSERT, UPDATE, DELETE ON app.lessons, app.exemplars TO teller_improver;
GRANT SELECT, INSERT, UPDATE ON app.releases TO teller_improver;
GRANT SELECT ON app.assignments, app.release_outcomes TO teller_improver;
