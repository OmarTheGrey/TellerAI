-- The bank server's worlds and idempotency records (contracts section 6).
-- Applied by mcp_server at start; safe to run again.
CREATE TABLE IF NOT EXISTS bank_world (
    world_id   text PRIMARY KEY,
    state      text NOT NULL,            -- JSON: database dump plus unlocked and given tools
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS bank_idempotency (
    world_id   text NOT NULL REFERENCES bank_world (world_id) ON DELETE CASCADE,
    key        text NOT NULL,
    record     text NOT NULL,            -- JSON: call fingerprint, the first result and its error flag
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (world_id, key)
);
