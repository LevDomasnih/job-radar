-- Extend the existing owner-scoped outbox; no historical mail is enqueued.
ALTER TABLE email_deliveries ADD COLUMN failure_code TEXT;
ALTER TABLE email_deliveries ADD COLUMN alert_attempted_at REAL;
CREATE INDEX email_failure_window ON email_deliveries(user_id,alert_attempted_at) WHERE failure_code IS NOT NULL;
