-- The reviewed-document list as the app sees it (contracts sections 8 and 9; WP 4.4).
-- src/teller/knowledge/manifest.json is the list benchmark runs use; the web host mirrors it here
-- so the operator console can review a document. Safe to run again.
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

CREATE TABLE IF NOT EXISTS app.kb_documents (
    doc_id        text PRIMARY KEY CHECK (doc_id ~ '^doc_'),
    title         text NOT NULL DEFAULT '',
    content_hash  text NOT NULL,
    source        text NOT NULL CHECK (source IN ('benchmark', 'added')),
    reviewed      boolean NOT NULL DEFAULT false,
    reviewed_hash text,
    reviewed_by   text,
    reviewed_at   timestamptz,
    added_at      timestamptz NOT NULL DEFAULT now(),
    -- A review names who reviewed which content; an added document starts unreviewed.
    CHECK (NOT reviewed OR (reviewed_hash IS NOT NULL AND reviewed_by IS NOT NULL))
);

-- The app adds documents and records reviews; it never deletes or rewrites a document's hash.
GRANT SELECT, INSERT ON app.kb_documents TO teller_app;
GRANT UPDATE (reviewed, reviewed_hash, reviewed_by, reviewed_at) ON app.kb_documents TO teller_app;
GRANT SELECT ON app.kb_documents TO teller_improver;
