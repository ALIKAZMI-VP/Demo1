import json
from uuid import UUID

from fastapi import Request
from sqlalchemy.orm import Session

from app.models import AuditLog


def write_audit(
    db: Session,
    *,
    action: str,
    entity: str,
    entity_id: UUID | str | None,
    tenant_id: UUID | None = None,
    user_id: UUID | None = None,
    old_values: dict | None = None,
    new_values: dict | None = None,
    request: Request | None = None,
) -> AuditLog:
    entry = AuditLog(
        tenant_id=tenant_id,
        user_id=user_id,
        action=action,
        entity=entity,
        entity_id=str(entity_id) if entity_id is not None else None,
        old_values=json.dumps(old_values, default=str) if old_values else None,
        new_values=json.dumps(new_values, default=str) if new_values else None,
        ip_address=request.client.host if request and request.client else None,
        correlation_id=getattr(request.state, "reference", None) if request else None,
    )
    db.add(entry)
    return entry
