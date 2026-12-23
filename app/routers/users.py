import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import select

from app.audit import record_audit
from app.dependencies import DB, AdminUser, CurrentUser
from app.models import User
from app.schemas import ProfileUpdate, UserRead, UserStatusUpdate

router = APIRouter(prefix="/users", tags=["Users"])


@router.patch("/me", response_model=UserRead)
def update_profile(payload: ProfileUpdate, request: Request, db: DB, user: CurrentUser) -> User:
    user.full_name = payload.full_name
    user.updated_by_id = user.id
    record_audit(
        db,
        actor_id=user.id,
        action="profile_updated",
        entity_type="user",
        entity_id=user.id,
        request=request,
        details={"fields": ["full_name"]},
    )
    db.commit()
    return user


@router.get("", response_model=list[UserRead])
def list_users(
    db: DB,
    admin: AdminUser,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[User]:
    return list(
        db.scalars(select(User).order_by(User.created_at, User.id).offset(offset).limit(limit))
    )


@router.patch("/{user_id}/status", response_model=UserRead)
def update_status(
    user_id: uuid.UUID,
    payload: UserStatusUpdate,
    request: Request,
    db: DB,
    admin: AdminUser,
) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == admin.id and not payload.is_active:
        raise HTTPException(status_code=400, detail="You cannot deactivate your own account")
    if user.is_active != payload.is_active:
        user.is_active = payload.is_active
        user.token_version = User.token_version + 1
        user.updated_by_id = admin.id
        record_audit(
            db,
            actor_id=admin.id,
            action="status_updated",
            entity_type="user",
            entity_id=user.id,
            request=request,
            details={"is_active": payload.is_active},
        )
        db.commit()
    return user
