import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.dependencies import DB, AdminUser
from app.models import AuditLog
from app.schemas import AuditLogRead

router = APIRouter(prefix="/audit-logs", tags=["Audit logs"])


@router.get("", response_model=list[AuditLogRead])
def list_audit_logs(
    db: DB,
    admin: AdminUser,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    entity_type: Annotated[str | None, Query(max_length=100)] = None,
    entity_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
) -> list[AuditLog]:
    statement = select(AuditLog).order_by(AuditLog.occurred_at.desc(), AuditLog.id)
    if entity_type is not None:
        statement = statement.where(AuditLog.entity_type == entity_type)
    if entity_id is not None:
        statement = statement.where(AuditLog.entity_id == entity_id)
    if actor_id is not None:
        statement = statement.where(AuditLog.actor_id == actor_id)
    return list(db.scalars(statement.offset(offset).limit(limit)))
