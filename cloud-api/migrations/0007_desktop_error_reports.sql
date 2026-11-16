CREATE TABLE error_reports (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    app_version VARCHAR(32) NOT NULL,
    platform VARCHAR(32) NOT NULL,
    error_code VARCHAR(64) NOT NULL,
    safe_message VARCHAR(500) NOT NULL,
    action VARCHAR(64) NOT NULL,
    fingerprint VARCHAR(64) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL
);
CREATE INDEX ix_error_reports_user_id ON error_reports(user_id);
CREATE INDEX ix_error_reports_created_at ON error_reports(created_at);
CREATE INDEX ix_error_reports_fingerprint ON error_reports(fingerprint);
