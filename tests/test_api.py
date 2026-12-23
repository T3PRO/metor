"""In-process checks; never connect to the configured application database."""

import os
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Set before importing the app so tests neither need nor consume local credentials.
os.environ["DATABASE_URL"] = "postgresql+psycopg2://unused:unused@127.0.0.1/metor_test"
os.environ["SECRET_KEY"] = "test-only-key-that-is-at-least-32-characters-long"
os.environ["DEBUG"] = "false"

from app.audit import record_audit  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import AuditLog, Item, User  # noqa: E402
from app.security import create_access_token  # noqa: E402

PASSWORD = "a-strong-test-password"


@contextmanager
def api_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def foreign_keys(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    # Readiness checks the migration marker as well as connectivity.
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32))"))
        connection.execute(text("INSERT INTO alembic_version VALUES ('0001')"))
    sessions = sessionmaker(bind=engine, expire_on_commit=False)

    def test_db():
        with sessions() as session:
            try:
                yield session
            except Exception:
                session.rollback()
                raise

    app.dependency_overrides[get_db] = test_db
    try:
        with TestClient(app) as client:
            yield client, sessions
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def register(client, email="person@example.com"):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Test Person",
            "password": PASSWORD,
        },
    )
    assert response.status_code == 201, response.text
    assert "password_hash" not in response.json()
    return response.json()


def login(client, email="person@example.com", password=PASSWORD):
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def test_auth_validation_password_change_and_logout():
    with api_client() as (client, sessions):
        assert client.get("/health").status_code == 200
        assert client.get("/health/ready").status_code == 200
        assert client.get("/api/v1/auth/me").status_code == 401

        invalid = client.post(
            "/api/v1/auth/register",
            json={
                "email": "invalid",
                "full_name": "",
                "password": "secret",
            },
        )
        assert invalid.status_code == 422
        assert "secret" not in invalid.text
        assert "input" not in invalid.text
        assert (
            client.post(
                "/api/v1/auth/register",
                json={
                    "email": "person@example.com",
                    "full_name": "Test",
                    "password": PASSWORD,
                    "is_superuser": True,
                },
            ).status_code
            == 422
        )

        user = register(client, " Person@Example.com ")
        assert user["email"] == "person@example.com"
        assert user["created_by_id"] == user["id"]
        assert not user["is_superuser"]
        assert (
            client.post(
                "/api/v1/auth/register",
                json={
                    "email": "PERSON@example.com",
                    "full_name": "Duplicate",
                    "password": PASSWORD,
                },
            ).status_code
            == 409
        )
        assert (
            client.post(
                "/api/v1/auth/login",
                json={
                    "email": "person@example.com",
                    "password": "incorrect",
                },
            ).status_code
            == 401
        )

        headers = login(client)
        assert client.get("/api/v1/auth/me", headers=headers).json()["id"] == user["id"]
        assert (
            client.patch(
                "/api/v1/users/me", headers=headers, json={"full_name": "New Name"}
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/auth/change-password",
                headers=headers,
                json={
                    "current_password": "incorrect",
                    "new_password": "a-new-strong-password",
                },
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/v1/auth/change-password",
                headers=headers,
                json={
                    "current_password": PASSWORD,
                    "new_password": "a-new-strong-password",
                },
            ).status_code
            == 204
        )
        assert client.get("/api/v1/auth/me", headers=headers).status_code == 401

        new_headers = login(client, password="a-new-strong-password")
        assert client.post("/api/v1/auth/logout", headers=new_headers).status_code == 204
        assert client.get("/api/v1/auth/me", headers=new_headers).status_code == 401
        with sessions() as db:
            account = db.get(User, uuid.UUID(user["id"]))
            assert account.password_hash.startswith("scrypt$")
            assert PASSWORD not in account.password_hash
            assert account.token_version == 2
            actions = set(db.scalars(select(AuditLog.action)))
            assert {"register", "login_failed", "login", "password_changed", "logout"} <= actions
            assert "password" not in str(list(db.scalars(select(AuditLog.details))))


def test_item_ownership_validation_and_audit_history():
    with api_client() as (client, sessions):
        owner = register(client)
        owner_headers = login(client)
        register(client, "other@example.com")
        other_headers = login(client, "other@example.com")
        response = client.post(
            "/api/v1/items",
            headers=owner_headers,
            json={
                "title": "First item",
                "description": "Sensitive content is not audited",
            },
        )
        assert response.status_code == 201
        item = response.json()
        path = f"/api/v1/items/{item['id']}"
        assert item["owner_id"] == owner["id"] == item["created_by_id"]
        assert client.get("/api/v1/items", headers=other_headers).json() == []
        assert client.get(path, headers=other_headers).status_code == 404
        assert (
            client.patch(path, headers=other_headers, json={"title": "Stolen"}).status_code == 404
        )
        assert client.delete(path, headers=other_headers).status_code == 404
        assert client.patch(path, headers=owner_headers, json={"title": None}).status_code == 422
        assert (
            client.patch(path, headers=owner_headers, json={"owner_id": owner["id"]}).status_code
            == 422
        )
        assert client.get("/api/v1/items?limit=101", headers=owner_headers).status_code == 422
        updated = client.patch(path, headers=owner_headers, json={"description": None})
        assert updated.status_code == 200
        assert updated.json()["title"] == "First item"
        assert updated.json()["description"] is None
        assert updated.json()["updated_by_id"] == owner["id"]
        assert client.delete(path, headers=owner_headers).status_code == 204
        assert client.get(path, headers=owner_headers).status_code == 404
        with sessions() as db:
            assert db.get(Item, uuid.UUID(item["id"])) is None
            logs = list(db.scalars(select(AuditLog).where(AuditLog.entity_type == "item")))
            assert {log.action for log in logs} == {"created", "updated", "deleted"}
            assert all(str(log.actor_id) == owner["id"] for log in logs)
            assert "Sensitive content" not in str([log.details for log in logs])


def test_admin_access_deactivation_and_token_revocation():
    with api_client() as (client, sessions):
        admin = register(client, "admin@example.com")
        member = register(client)
        with sessions() as db:
            db.get(User, uuid.UUID(admin["id"])).is_superuser = True
            db.commit()
        admin_headers = login(client, "admin@example.com")
        member_headers = login(client)
        assert client.get("/api/v1/users", headers=member_headers).status_code == 403
        assert client.get("/api/v1/audit-logs", headers=member_headers).status_code == 403
        assert client.get("/api/v1/users", headers=admin_headers).status_code == 200
        assert (
            client.patch(
                f"/api/v1/users/{admin['id']}/status",
                headers=admin_headers,
                json={"is_active": False},
            ).status_code
            == 400
        )
        path = f"/api/v1/users/{member['id']}/status"
        assert (
            client.patch(path, headers=admin_headers, json={"is_active": False}).status_code == 200
        )
        assert client.get("/api/v1/auth/me", headers=member_headers).status_code == 401
        assert (
            client.post(
                "/api/v1/auth/login",
                json={
                    "email": "person@example.com",
                    "password": PASSWORD,
                },
            ).status_code
            == 401
        )
        assert (
            client.patch(path, headers=admin_headers, json={"is_active": True}).status_code == 200
        )
        assert client.get("/api/v1/auth/me", headers=member_headers).status_code == 401
        logs = client.get(f"/api/v1/audit-logs?entity_id={member['id']}", headers=admin_headers)
        assert logs.status_code == 200
        assert sum(log["action"] == "status_updated" for log in logs.json()) == 2


def test_invalid_expired_and_wrong_audience_tokens():
    with api_client() as (client, sessions):
        user = register(client)
        now = datetime.now(timezone.utc)
        claims = {
            "sub": user["id"],
            "ver": 0,
            "iat": now,
            "nbf": now,
            "exp": now + timedelta(minutes=5),
            "iss": "metor",
            "aud": "metor-api",
        }
        key = get_settings().secret_key.get_secret_value()
        invalid = [
            "not-a-jwt",
            jwt.encode(claims, "a-different-signing-secret-over-32-characters", algorithm="HS256"),
            jwt.encode({**claims, "exp": now - timedelta(seconds=1)}, key, algorithm="HS256"),
            jwt.encode({**claims, "aud": "another-api"}, key, algorithm="HS256"),
            jwt.encode({**claims, "ver": "0"}, key, algorithm="HS256"),
            jwt.encode({**claims, "sub": "not-a-uuid"}, key, algorithm="HS256"),
            create_access_token(uuid.uuid4(), 0),
        ]
        for token in invalid:
            response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
            assert response.status_code == 401
            assert response.headers["www-authenticate"] == "Bearer"


def test_audit_and_resource_rollback_together():
    with api_client() as (client, sessions):
        user = register(client)
        user_id = uuid.UUID(user["id"])
        with sessions() as db:
            item = Item(title="Rolled back", owner_id=user_id)
            db.add(item)
            db.flush()
            item_id = item.id
            record_audit(
                db,
                actor_id=user_id,
                action="created",
                entity_type="item",
                entity_id=item_id,
            )
            db.flush()
            db.rollback()
        with sessions() as db:
            assert db.get(Item, item_id) is None
            assert db.scalar(select(AuditLog).where(AuditLog.entity_id == item_id)) is None
