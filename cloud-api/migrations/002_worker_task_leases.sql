-- Apply once to an existing database before deploying the worker lease code.
-- Fresh databases receive this column from SQLAlchemy metadata.
ALTER TABLE cloud_tasks ADD COLUMN lease_expires_at TIMESTAMP WITH TIME ZONE NULL;
CREATE INDEX ix_cloud_tasks_lease_expires_at ON cloud_tasks (lease_expires_at);
