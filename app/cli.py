import argparse
from getpass import getpass

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.audit import record_audit
from app.database import SessionLocal
from app.models import User
from app.schemas import Register
from app.security import hash_password


def main() -> None:
    parser = argparse.ArgumentParser(description="Metor administration")
    parser.add_argument("command", choices=["create-admin"])
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    password = getpass("Password (at least 12 characters): ")
    if password != getpass("Confirm password: "):
        parser.exit(1, "Passwords do not match.\n")
    try:
        payload = Register(email=args.email, full_name=args.name, password=password)
    except ValidationError:
        parser.exit(1, "Invalid email/name or password must contain 12–128 characters.\n")
    try:
        with SessionLocal() as db:
            if db.scalar(select(User).where(User.email == payload.email)):
                parser.exit(1, "Email already exists; no account was modified.\n")
            user = User(
                email=payload.email,
                full_name=payload.full_name,
                password_hash=hash_password(password),
                is_superuser=True,
            )
            db.add(user)
            db.flush()
            user.created_by_id = user.updated_by_id = user.id
            record_audit(
                db,
                actor_id=user.id,
                action="admin_created",
                entity_type="user",
                entity_id=user.id,
            )
            db.commit()
    except SQLAlchemyError:
        parser.exit(
            1, "Could not create administrator; check database connectivity and migrations.\n"
        )
    print("Administrator created.")


if __name__ == "__main__":
    main()
