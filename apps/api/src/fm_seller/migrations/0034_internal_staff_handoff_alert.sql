-- Internal operational notifications remain in the existing tenant/RLS outbox.
-- A distinct marker prevents automated alerts inheriting manual reply exceptions.
ALTER TABLE messages ADD COLUMN staff_alert boolean NOT NULL DEFAULT false
  CHECK (NOT staff_alert OR (direction = 'out' AND author = 'human' AND outbound_kind = 'text'));

-- The authorized staff destination is an existing conversation in the same tenant.
-- Persist a digest bound to the phone that the owner explicitly authorized.
ALTER TABLE conversations ADD CONSTRAINT conversations_tenant_id_id_unique UNIQUE (tenant_id, id);
CREATE TABLE staff_handoff_settings (
  tenant_id uuid PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
  conversation_id uuid NOT NULL,
  recipient_phone_sha256 text NOT NULL CHECK (recipient_phone_sha256 ~ '^[0-9a-f]{64}$'),
  FOREIGN KEY (tenant_id, conversation_id) REFERENCES conversations (tenant_id, id) ON DELETE CASCADE
);
ALTER TABLE staff_handoff_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE staff_handoff_settings FORCE ROW LEVEL SECURITY;
CREATE POLICY staff_handoff_settings_isolation ON staff_handoff_settings
  USING (tenant_id = app_tenant() OR app_system())
  WITH CHECK (tenant_id = app_tenant() OR app_system());
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='fm_app') THEN
    GRANT SELECT, INSERT, UPDATE, DELETE ON staff_handoff_settings TO fm_app;
  END IF;
END $$;
