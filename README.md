# Metor API

FastAPI skeleton using PostgreSQL (`metor_db`), SQLAlchemy 2, Alembic,
short-lived JWT bearer tokens, and audit logging. Python 3.10+ and `uv` are required.

## Local setup

Download the source from [GitHub](https://github.com/T3PRO/metor) or clone it:

```bash
git clone https://github.com/T3PRO/metor.git
cd metor
```

Install/start the local PostgreSQL server first (Ubuntu: `sudo systemctl start postgresql`).
From this folder, run:

```bash
bash scripts/bootstrap.sh
uv run metor create-admin --email admin@example.com --name "Administrator"
uv run uvicorn app.main:app --reload
```

Bootstrap generates `.env` with random credentials and permissions `0600`, installs
dependencies, creates the local `metor_app` role and `metor_db` database, checks the
application's database connection, then applies the initial migration. Provisioning
uses `sudo -u postgres psql` with local peer authentication and may prompt for your
sudo password. It preserves existing roles, passwords, databases, and `.env` files.
If either role/database already exists, ensure `.env` matches its credentials and
that the role owns the database. The app role is not a PostgreSQL superuser.

To configure an existing database yourself:

```bash
python3 scripts/create_env.py
# Edit DATABASE_URL in .env with your local database credentials/port.
uv sync --locked --extra dev
uv run alembic upgrade head
```

The admin command prompts for its password and creates a new account only.
There are no default administrator credentials. Accounts created through public
registration always have regular user permissions.

Open [Swagger UI](http://127.0.0.1:8000/docs) or [ReDoc](http://127.0.0.1:8000/redoc).
`GET /health` checks the app; `GET /health/ready` checks the database and migration table.

## Authentication

Register and log in with JSON:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"email":"user@example.com","full_name":"Example User","password":"a-long-local-password"}'

curl -X POST http://127.0.0.1:8000/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"user@example.com","password":"a-long-local-password"}'
```

Send the returned `access_token` as `Authorization: Bearer <token>` or paste it into
Swagger's **Authorize** dialog. Tokens expire after 30 minutes by default. Log in
again after expiry. Passwords use salted scrypt (`N=131072`, `r=8`, `p=1`); plaintext
passwords and JWTs never appear in user responses or audit details. Emails are
trimmed/lowercased and checked for basic syntax; email ownership is not verified.

Logout invalidates **all** tokens for the account. Password changes and account
deactivation also invalidate existing tokens; reactivation does not restore them.
Public registration cannot set admin status, activation, ownership, or audit fields.

| Method | Path under `/api/v1` | Access |
| --- | --- | --- |
| POST | `/auth/register`, `/auth/login` | Public |
| GET | `/auth/me` | Signed in |
| POST | `/auth/logout`, `/auth/change-password` | Signed in |
| PATCH | `/users/me` | Own profile |
| GET | `/users` | Administrator |
| PATCH | `/users/{user_id}/status` | Administrator |
| GET, POST | `/items` | Own items; administrators can list all |
| GET, PATCH, DELETE | `/items/{item_id}` | Owner or administrator |
| GET | `/audit-logs` | Administrator |

List endpoints accept `offset` and `limit` (maximum 100). Audit logs can also be
filtered by `entity_type`, `entity_id`, and `actor_id`.

## Models and audit behavior

- **User**: UUID, email, display name, password hash, active/admin flags, token version.
- **Item**: example resource with title, description, and owner.
- **AuditMixin**: reusable UUID, `created_at`, `updated_at`, `created_by_id`, `updated_by_id`.
- **AuditLog**: event timestamp, actor, action, entity reference, safe JSON details, client IP.

The API records registration, successful/failed login, logout, password changes,
profile/status updates, item creation/update/deletion, and CLI admin creation.
Mutation events and changes commit in the same transaction. Audit events survive
item deletion and have no edit/delete endpoints. Details contain field names and
status flags, not item content, passwords, or tokens. IPs use the direct peer address;
configure Uvicorn's trusted proxy addresses if running behind a proxy.

Audit columns are maintained by application writes; direct SQL and bulk updates
must maintain their own timestamps/actors and create audit events. Database owners
can alter audit rows; this is an application audit trail, not tamper-proof storage.

## Development

```bash
uv sync --locked --extra dev
uv run pytest
uv run ruff check .
uv run alembic revision --autogenerate -m "describe the model change"
# Review the generated migration, then:
uv run alembic upgrade head
uv run alembic check
```

The app never creates tables or applies migrations on startup. Tests use isolated
in-memory SQLite with foreign keys enabled, and do not write to `metor_db`.
They cover auth/revocation, ownership, admin permissions, validation, and audit
transactions. PostgreSQL migrations and readiness must also be checked locally.

`app/routers/` contains routes; `models.py`, `schemas.py`, `security.py`, and
`dependencies.py` contain the persistence, validation, and authentication pieces.
Business logic can stay in routes until it needs reuse.

Before exposing this local starter publicly, configure HTTPS and login throttling
at your gateway. Password recovery, email verification, refresh tokens, and external
identity providers are not implemented.
