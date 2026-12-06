-- Bounded FM-only decision projection; messages remain the canonical evidence.
-- Uses conversations' existing forced RLS, tenant scope and privacy deletion path.
ALTER TABLE conversations ADD COLUMN fm_commercial_context jsonb NOT NULL DEFAULT '{}'::jsonb
  CHECK (jsonb_typeof(fm_commercial_context) = 'object'
         AND octet_length(fm_commercial_context::text) <= 8192);
