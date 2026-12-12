-- Apply once before deploying the Staff support inbox API.
-- Back up the database and apply after 0003_staff_roles_and_audit.sql.
CREATE TABLE support_conversations (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    subject VARCHAR(120) NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'open',
    CONSTRAINT ck_support_conversations_status
        CHECK (status IN ('open', 'in_progress', 'resolved')),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL
);

CREATE INDEX ix_support_conversations_user_id
    ON support_conversations (user_id);
CREATE INDEX ix_support_conversations_status
    ON support_conversations (status);
CREATE INDEX ix_support_conversations_updated_at
    ON support_conversations (updated_at);

CREATE TABLE support_messages (
    id VARCHAR(36) PRIMARY KEY,
    conversation_id VARCHAR(36) NOT NULL
        REFERENCES support_conversations(id) ON DELETE CASCADE,
    sender_user_id VARCHAR(36) NOT NULL
        REFERENCES users(id) ON DELETE CASCADE,
    body TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL
);

CREATE INDEX ix_support_messages_conversation_id
    ON support_messages (conversation_id);
CREATE INDEX ix_support_messages_sender_user_id
    ON support_messages (sender_user_id);
