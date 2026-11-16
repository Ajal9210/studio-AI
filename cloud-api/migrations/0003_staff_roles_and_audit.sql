-- Apply once to an existing production database before deploying staff administration.
-- Back up the database and verify that all target users have verified email addresses first.
ALTER TABLE users
    ADD COLUMN role VARCHAR(24) NOT NULL DEFAULT 'user';

ALTER TABLE users
    ADD CONSTRAINT ck_users_role
    CHECK (role IN ('user', 'staff', 'admin'));

CREATE INDEX ix_users_role ON users (role);

CREATE TABLE admin_audit_events (
    id VARCHAR(36) PRIMARY KEY,
    actor_user_id VARCHAR(36) NULL REFERENCES users(id) ON DELETE SET NULL,
    action VARCHAR(80) NOT NULL,
    target_type VARCHAR(40) NULL,
    target_id VARCHAR(36) NULL,
    details JSON NOT NULL DEFAULT '{}',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL
);

CREATE INDEX ix_admin_audit_events_actor_user_id
    ON admin_audit_events (actor_user_id);
CREATE INDEX ix_admin_audit_events_created_at
    ON admin_audit_events (created_at);
