import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        max_length=320,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    ),
]
Password = Annotated[str, StringConstraints(min_length=12, max_length=128)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Register(InputModel):
    email: Email
    password: Password
    full_name: Name


class Login(InputModel):
    email: Email
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class PasswordChange(InputModel):
    current_password: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    new_password: Password


class AuditedRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    created_by_id: uuid.UUID | None
    updated_by_id: uuid.UUID | None


class UserRead(AuditedRead):
    email: str
    full_name: str
    is_active: bool
    is_superuser: bool


class ProfileUpdate(InputModel):
    full_name: Name


class UserStatusUpdate(InputModel):
    is_active: bool


class ItemCreate(InputModel):
    title: Title
    description: Annotated[str | None, Field(max_length=10000)] = None


class ItemUpdate(InputModel):
    # Omitted fields are untouched; an explicit null only clears description.
    title: Title | None = None
    description: Annotated[str | None, Field(max_length=10000)] = None

    @field_validator("title")
    @classmethod
    def title_cannot_be_null(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("Title cannot be null")
        return value


class ItemRead(AuditedRead):
    title: str
    description: str | None
    owner_id: uuid.UUID


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    occurred_at: datetime
    actor_id: uuid.UUID | None
    action: str
    entity_type: str
    entity_id: uuid.UUID | None
    details: dict[str, Any]
    ip_address: str | None
