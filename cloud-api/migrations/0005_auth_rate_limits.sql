CREATE TABLE auth_rate_limits (
    key_hash VARCHAR(64) PRIMARY KEY,
    window_started_at TIMESTAMPTZ NOT NULL,
    request_count INTEGER NOT NULL CHECK (request_count > 0)
);

CREATE INDEX ix_auth_rate_limits_window_started_at ON auth_rate_limits (window_started_at);
