from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.audit import record_audit
from app.config import get_settings
from app.dependencies import DB, CurrentUser
from app.models import User
from app.schemas import Login, PasswordChange, Register, Token, UserRead
from app.security import DUMMY_PASSWORD_HASH, create_access_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=UserRead, status_code=201)
def register(payload: Register, request: Request, db: DB) -> User:
    user = User(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    try:
        db.flush()
        user.created_by_id = user.updated_by_id = user.id
        record_audit(
            db,
            actor_id=user.id,
            action="register",
            entity_type="user",
            entity_id=user.id,
            request=request,
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email already registered") from None
    return user


@router.post("/login", response_model=Token)
def login(payload: Login, request: Request, response: Response, db: DB) -> Token:
    user = db.scalar(select(User).where(User.email == payload.email))
    valid = verify_password(payload.password, user.password_hash if user else DUMMY_PASSWORD_HASH)
    if not valid or user is None or not user.is_active:
        record_audit(
            db,
            actor_id=None,
            action="login_failed",
            entity_type="user",
            entity_id=None,
            request=request,
        )
        db.commit()
        raise HTTPException(
            status_code=401,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    record_audit(
        db,
        actor_id=user.id,
        action="login",
        entity_type="user",
        entity_id=user.id,
        request=request,
    )
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return Token(
        access_token=create_access_token(user.id, user.token_version),
        expires_in=get_settings().access_token_expire_minutes * 60,
    )


@router.get("/me", response_model=UserRead)
def me(user: CurrentUser) -> User:
    return user


@router.post("/logout", status_code=204)
def logout(request: Request, db: DB, user: CurrentUser) -> Response:
    # Logout invalidates all access tokens for this account.
    user.token_version = User.token_version + 1
    user.updated_by_id = user.id
    record_audit(
        db,
        actor_id=user.id,
        action="logout",
        entity_type="user",
        entity_id=user.id,
        request=request,
    )
    db.commit()
    return Response(status_code=204)


@router.post("/change-password", status_code=204)
def change_password(
    payload: PasswordChange,
    request: Request,
    db: DB,
    user: CurrentUser,
) -> Response:
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    user.password_hash = hash_password(payload.new_password)
    user.token_version = User.token_version + 1
    user.updated_by_id = user.id
    record_audit(
        db,
        actor_id=user.id,
        action="password_changed",
        entity_type="user",
        entity_id=user.id,
        request=request,
    )
    db.commit()
    return Response(status_code=204)
