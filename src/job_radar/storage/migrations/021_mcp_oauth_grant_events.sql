-- Content-free audit of remote MCP writes per grant (ADR 0133); also backs per-grant write/run limits.
CREATE TABLE mcp_oauth_grant_events (
    id INTEGER PRIMARY KEY,
    grant_id INTEGER NOT NULL REFERENCES mcp_oauth_grants(id) ON DELETE CASCADE,
    tool TEXT NOT NULL,
    target TEXT NOT NULL DEFAULT '',
    outcome TEXT NOT NULL CHECK(outcome IN ('ok','rejected','limited')),
    created_at REAL NOT NULL
);
CREATE INDEX mcp_oauth_grant_events_grant ON mcp_oauth_grant_events(grant_id, created_at);
CREATE INDEX mcp_oauth_grant_events_created ON mcp_oauth_grant_events(created_at);
CREATE INDEX mcp_oauth_clients_created ON mcp_oauth_clients(created_at);
