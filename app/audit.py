import uuid
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.models import AuditLog


def record_audit(
    db: Session,
    *,
    actor_id: uuid.UUID | None,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | None,
    request: Request | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Stage the event in the same transaction as the change; callers commit once.

    Pass only explicitly safe details. Never include credentials or tokens.
    """
    db.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details or {},
            ip_address=request.client.host if request and request.client else None,
        )
    )
