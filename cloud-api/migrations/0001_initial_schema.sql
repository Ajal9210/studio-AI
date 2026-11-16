-- Initial PostgreSQL schema for a brand-new Studio AI database.
-- Apply exactly once, before the additive migrations documented in README.md.
-- This intentionally excludes columns/tables introduced by later migrations:
-- cloud_tasks.result (0002), cloud_tasks.lease_expires_at (002),
-- users.role and admin_audit_events (0003), and support tables (0004).

CREATE TABLE users (
    id VARCHAR(36) PRIMARY KEY,
    email VARCHAR(320) NOT NULL,
    password_hash VARCHAR(512) NOT NULL,
    google_subject VARCHAR(255),
    display_name VARCHAR(120),
    is_active BOOLEAN NOT NULL,
    email_verified_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL
);
CREATE UNIQUE INDEX ix_users_email ON users (email);
CREATE UNIQUE INDEX ix_users_google_subject ON users (google_subject);

CREATE TABLE email_verifications (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_digest VARCHAR(64) NOT NULL UNIQUE,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    consumed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL
);
CREATE INDEX ix_email_verifications_user_id ON email_verifications (user_id);

CREATE TABLE user_sessions (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_digest VARCHAR(64) NOT NULL UNIQUE,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    revoked_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL
);
CREATE INDEX ix_user_sessions_user_id ON user_sessions (user_id);

CREATE TABLE subscriptions (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status VARCHAR(24) NOT NULL,
    plan_code VARCHAR(64) NOT NULL,
    addon_count INTEGER NOT NULL,
    provider VARCHAR(40),
    provider_reference VARCHAR(160) UNIQUE,
    current_period_end TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL
);
CREATE INDEX ix_subscriptions_user_id ON subscriptions (user_id);

CREATE TABLE feature_entitlements (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    feature_code VARCHAR(64) NOT NULL,
    enabled BOOLEAN NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT uq_user_feature UNIQUE (user_id, feature_code)
);
CREATE INDEX ix_feature_entitlements_user_id ON feature_entitlements (user_id);

CREATE TABLE license_events (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    event_type VARCHAR(40) NOT NULL,
    addon_delta INTEGER NOT NULL,
    detail TEXT,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL
);
CREATE INDEX ix_license_events_user_id ON license_events (user_id);

CREATE TABLE devices (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    device_key VARCHAR(128) NOT NULL,
    app_version VARCHAR(32) NOT NULL,
    platform VARCHAR(32) NOT NULL,
    capabilities JSON NOT NULL,
    state VARCHAR(16) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    last_seen_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT uq_user_device_key UNIQUE (user_id, device_key)
);
CREATE INDEX ix_devices_user_id ON devices (user_id);

CREATE TABLE cloud_tasks (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    device_id VARCHAR(36) REFERENCES devices(id) ON DELETE SET NULL,
    task_type VARCHAR(40) NOT NULL,
    profile VARCHAR(64) NOT NULL,
    prompt TEXT NOT NULL,
    options JSON NOT NULL,
    status VARCHAR(24) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL
);
CREATE INDEX ix_cloud_tasks_user_id ON cloud_tasks (user_id);
CREATE INDEX ix_cloud_tasks_device_id ON cloud_tasks (device_id);
