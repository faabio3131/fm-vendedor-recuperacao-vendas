"""Synthetic CI demo only; never run against a live database."""
from fm_seller.auth.google import GoogleIdentity
from fm_seller.config import get_settings
from fm_seller.db import Database
from fm_seller.security.restricted import provision
from fm_seller.services import login_with_google, resolve_principal, revoke_session

cfg = get_settings()
assert cfg.env == "dev" and "@localhost:5432/fm_e2e" in cfg.database_url
db = Database(cfg.database_url)
db.open()
try:
    email = "demo@example.test"
    token = login_with_google(db, cfg, GoogleIdentity("dev-" + email, email, True, "Dev"))
    owner = resolve_principal(db, token, None)
    provision(db, owner.tenant_id, owner.user_id, "synthetic-e2e-passphrase-2026")
    revoke_session(db, token)
finally:
    db.close()
