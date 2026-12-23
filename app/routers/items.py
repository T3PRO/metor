import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response
from sqlalchemy import select

from app.audit import record_audit
from app.dependencies import DB, CurrentUser
from app.models import Item, User
from app.schemas import ItemCreate, ItemRead, ItemUpdate

router = APIRouter(prefix="/items", tags=["Items"])


def owned_item(db: DB, item_id: uuid.UUID, user: User) -> Item:
    statement = select(Item).where(Item.id == item_id)
    if not user.is_superuser:
        statement = statement.where(Item.owner_id == user.id)
    item = db.scalar(statement)
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return item


@router.post("", response_model=ItemRead, status_code=201)
def create_item(payload: ItemCreate, request: Request, db: DB, user: CurrentUser) -> Item:
    item = Item(
        **payload.model_dump(),
        owner_id=user.id,
        created_by_id=user.id,
        updated_by_id=user.id,
    )
    db.add(item)
    db.flush()
    record_audit(
        db,
        actor_id=user.id,
        action="created",
        entity_type="item",
        entity_id=item.id,
        request=request,
        details={"fields": list(payload.model_fields_set)},
    )
    db.commit()
    return item


@router.get("", response_model=list[ItemRead])
def list_items(
    db: DB,
    user: CurrentUser,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[Item]:
    statement = select(Item).order_by(Item.created_at, Item.id).offset(offset).limit(limit)
    if not user.is_superuser:
        statement = statement.where(Item.owner_id == user.id)
    return list(db.scalars(statement))


@router.get("/{item_id}", response_model=ItemRead)
def get_item(item_id: uuid.UUID, db: DB, user: CurrentUser) -> Item:
    return owned_item(db, item_id, user)


@router.patch("/{item_id}", response_model=ItemRead)
def update_item(
    item_id: uuid.UUID,
    payload: ItemUpdate,
    request: Request,
    db: DB,
    user: CurrentUser,
) -> Item:
    item = owned_item(db, item_id, user)
    changes = payload.model_dump(exclude_unset=True)
    if changes:
        for field, value in changes.items():
            setattr(item, field, value)
        item.updated_by_id = user.id
        record_audit(
            db,
            actor_id=user.id,
            action="updated",
            entity_type="item",
            entity_id=item.id,
            request=request,
            details={"fields": list(changes)},
        )
        db.commit()
    return item


@router.delete("/{item_id}", status_code=204)
def delete_item(item_id: uuid.UUID, request: Request, db: DB, user: CurrentUser) -> Response:
    item = owned_item(db, item_id, user)
    record_audit(
        db,
        actor_id=user.id,
        action="deleted",
        entity_type="item",
        entity_id=item.id,
        request=request,
    )
    db.delete(item)
    db.commit()
    return Response(status_code=204)
