-- Additive: existing human transfers deliberately have no expiry.
ALTER TABLE conversations
  ADD COLUMN manual_pause_until timestamptz,
  ADD COLUMN personal_contact boolean NOT NULL DEFAULT false;
ALTER TABLE tenant_settings
  ADD COLUMN manual_pause_minutes integer NOT NULL DEFAULT 15
  CHECK (manual_pause_minutes BETWEEN 1 AND 240);
CREATE INDEX conversations_manual_pause_idx ON conversations (manual_pause_until)
  WHERE manual_pause_until IS NOT NULL;
