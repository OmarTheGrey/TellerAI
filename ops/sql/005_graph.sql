-- The agent graph's checkpoints (contracts section 8; plan 06 task 3; decision 153).
-- Applied by the web host at start (teller.hosts.web.checkpointer); safe to run again.
-- LangGraph's PostgresSaver creates its own tables in this schema (its setup() migrations), with
-- search_path set to it on every connection. The teller_app role is granted here once it exists.
CREATE SCHEMA IF NOT EXISTS graph;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'teller_app') THEN
        GRANT USAGE, CREATE ON SCHEMA graph TO teller_app;
        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA graph TO teller_app;
        ALTER DEFAULT PRIVILEGES IN SCHEMA graph
            GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO teller_app;
    END IF;
END
$$;
