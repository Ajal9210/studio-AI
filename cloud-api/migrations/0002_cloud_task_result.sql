-- Apply once to an existing production database before deploying task result API.
ALTER TABLE cloud_tasks ADD COLUMN result JSON;
