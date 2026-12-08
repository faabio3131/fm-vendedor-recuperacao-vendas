"""Plan an FM-only Web mapping change without applying or persisting configuration."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from fm_seller.ai.fm_operational import FM_ORIGINS, FM_SITE
from fm_seller.config import Settings, parse_web_chat_tenants


@dataclass(frozen=True)
class WebMappingPlan:
    """Exact configuration snapshots; keep them in the authorized environment only."""

    before: str
    after: str

    def forward(self, current: str) -> str:
        if current != self.before:
            raise ValueError("web mapping changed since review")
        return self.after

    def rollback(self, current: str) -> str:
        if current != self.after:
            raise ValueError("web mapping changed since activation")
        return self.before


def prepare_mapping(settings: Settings, legacy: uuid.UUID, target: uuid.UUID) -> WebMappingPlan:
    """Reject stale identity, aliases and active v2; change only the FM mapping.

    This is a pure planner, not deployment authority. The operator must separately
    verify the tenant identities, disable v2 before rollback, and obtain approval.
    """
    if not legacy.int or not target.int or legacy == target:
        raise ValueError("distinct nonzero tenant identities required")
    if settings.pilot_greeting_tenant_id != str(target):
        raise ValueError("institutional identity mismatch")
    if not settings.web_chat_enabled or settings.institutional_cognition_v2_enabled:
        raise ValueError("web enabled with v2 disabled required")
    mapping = settings.web_chat_tenant_map
    if mapping.get(FM_SITE) != str(legacy):
        raise ValueError("legacy mapping differs from reviewed identity")
    if any(
        slug != FM_SITE and tenant in (str(target), str(legacy)) for slug, tenant in mapping.items()
    ):
        raise ValueError("institutional or legacy alias is unsafe")
    if not FM_ORIGINS.intersection(settings.web_chat_allowed_origins):
        raise ValueError("institutional origin missing")
    # Preserve the exact configuration for rollback, including order and spaces.
    before = settings.web_chat_tenants
    after = ",".join(
        f"{slug}:{target if slug == FM_SITE else tenant}" for slug, tenant in mapping.items()
    )
    expected = {**mapping, FM_SITE: str(target)}
    if parse_web_chat_tenants(after) != expected:
        raise ValueError("unexpected mapping delta")
    return WebMappingPlan(before, after)
