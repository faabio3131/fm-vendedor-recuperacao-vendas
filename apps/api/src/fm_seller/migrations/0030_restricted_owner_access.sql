-- Independent owner authentication, tenant + user + original login session.
CREATE TABLE restricted_owner_access (
  tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  salt bytea NOT NULL CHECK (octet_length(salt)=16),
  password_hash bytea NOT NULL CHECK (octet_length(password_hash)=32),
  failures integer NOT NULL DEFAULT 0 CHECK (failures BETWEEN 0 AND 5),
  blocked_until timestamptz,
  grant_session_hash text,
  grant_token_hash text,
  grant_expires_at timestamptz,
  PRIMARY KEY (tenant_id,user_id)
);
ALTER TABLE restricted_owner_access ENABLE ROW LEVEL SECURITY;
ALTER TABLE restricted_owner_access FORCE ROW LEVEL SECURITY;
CREATE POLICY restricted_owner_access_rw ON restricted_owner_access
  USING (app_system() OR (tenant_id=app_tenant() AND user_id=app_user()))
  WITH CHECK (app_system() OR (tenant_id=app_tenant() AND user_id=app_user()));
GRANT SELECT,INSERT,UPDATE ON restricted_owner_access TO fm_app;
