"""Audit helper: one line to record a privileged mutation (F12).

Call inside the same transaction as the change so the audit row rolls back with it.
"""

from __future__ import annotations

import uuid
from typing import Any

from apps.common.logging import get_request_id


def audit(
    actor: object | None,
    entity: str,
    entity_id: object,
    action: str,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    reason: str | None = None,
    request_id: str | None = None,
) -> Any:
    """Create an AuditLog row. ``actor`` may be a User instance or None (system/worker)."""
    from apps.accounts.models import AuditLog

    raw_request_id = request_id or get_request_id()
    parsed_request_id: uuid.UUID | None = None
    if raw_request_id:
        try:
            parsed_request_id = uuid.UUID(str(raw_request_id))
        except ValueError:
            parsed_request_id = None
    actor_id = getattr(actor, "pk", None) if actor is not None else None
    return AuditLog.objects.create(
        actor_id=actor_id,
        entity=entity,
        entity_id=str(entity_id),
        action=action,
        before=before,
        after=after,
        reason=reason or "",
        request_id=parsed_request_id,
    )
