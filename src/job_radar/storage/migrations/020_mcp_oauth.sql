-- Remote MCP authorization server (ADR 0133). Secrets and tokens are stored only as digests.
CREATE TABLE mcp_oauth_clients (
    client_id TEXT PRIMARY KEY,
    metadata_json TEXT NOT NULL,
    confidential INTEGER NOT NULL CHECK(confidential IN (0,1)),
    created_at REAL NOT NULL
);

CREATE TABLE mcp_oauth_requests (
    id_hash TEXT PRIMARY KEY,
    client_id TEXT NOT NULL REFERENCES mcp_oauth_clients(client_id) ON DELETE CASCADE,
    params_json TEXT NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL
);

CREATE TABLE mcp_oauth_grants (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    client_id TEXT NOT NULL REFERENCES mcp_oauth_clients(client_id),
    scopes TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    last_used_at REAL,
    UNIQUE(user_id, client_id)
);

CREATE TABLE mcp_oauth_codes (
    code_hash TEXT PRIMARY KEY,
    grant_id INTEGER NOT NULL REFERENCES mcp_oauth_grants(id) ON DELETE CASCADE,
    client_id TEXT NOT NULL,
    scopes TEXT NOT NULL,
    code_challenge TEXT NOT NULL,
    redirect_uri TEXT NOT NULL,
    redirect_uri_provided_explicitly INTEGER NOT NULL CHECK(redirect_uri_provided_explicitly IN (0,1)),
    resource TEXT NOT NULL,
    expires_at REAL NOT NULL
);

CREATE TABLE mcp_oauth_tokens (
    token_hash TEXT PRIMARY KEY,
    grant_id INTEGER NOT NULL REFERENCES mcp_oauth_grants(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK(kind IN ('access','refresh')),
    scopes TEXT NOT NULL,
    resource TEXT NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    rotated_at REAL
);

CREATE INDEX mcp_oauth_requests_expiry ON mcp_oauth_requests(expires_at);
CREATE INDEX mcp_oauth_grants_client ON mcp_oauth_grants(client_id);
CREATE INDEX mcp_oauth_codes_expiry ON mcp_oauth_codes(expires_at);
CREATE INDEX mcp_oauth_tokens_grant ON mcp_oauth_tokens(grant_id);
CREATE INDEX mcp_oauth_tokens_expiry ON mcp_oauth_tokens(expires_at);
