-- Additive correlation of a claimed input to its exact institutional v2 response.
-- Inherit messages' existing FORCE RLS and privacy deletion path.
ALTER TABLE messages ADD COLUMN fm_response_id uuid
  CHECK (fm_response_id IS NULL OR (direction = 'in' AND fm_response_id <> id));
ALTER TABLE messages ADD CONSTRAINT messages_fm_scope_id_uq UNIQUE (tenant_id, conversation_id, id);
ALTER TABLE messages ADD CONSTRAINT messages_fm_response_scope_fk
  FOREIGN KEY (tenant_id, conversation_id, fm_response_id)
  REFERENCES messages(tenant_id, conversation_id, id)
  ON DELETE SET NULL (fm_response_id);
CREATE INDEX messages_fm_response_idx ON messages(tenant_id, conversation_id, fm_response_id)
  WHERE fm_response_id IS NOT NULL;
