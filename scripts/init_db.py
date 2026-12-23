"""Provision metor_db through the local PostgreSQL administrator's peer login.

Existing roles/databases are preserved. No existing password is reset.
Run from the project root after installing dependencies and creating .env.
"""

import getpass
import re
import subprocess
import sys

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings


def literal(value: str) -> str:
    # The SQL script explicitly enables standard_conforming_strings first.
    return "'" + value.replace("'", "''") + "'"


def main() -> None:
    url = make_url(get_settings().database_url.get_secret_value())
    if (
        url.get_backend_name() != "postgresql"
        or url.database != "metor_db"
        or url.host not in {"localhost", "127.0.0.1", "::1"}
    ):
        sys.exit("Provisioning is limited to a local PostgreSQL database named metor_db.")
    if not url.username or not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", url.username):
        sys.exit("Use a lowercase PostgreSQL role name in DATABASE_URL.")
    if not url.password or url.password == "CHANGE_ME":
        sys.exit("Set a local database password in .env first.")
    username, password, database = map(literal, (url.username, url.password, url.database))
    script = rf"""SET standard_conforming_strings = on;
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', {username}, {password})
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = {username})
\gexec
SELECT format('CREATE DATABASE %I OWNER %I', {database}, {username})
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = {database})
\gexec
"""
    command = [
        "psql",
        "-X",
        "--set=ON_ERROR_STOP=1",
        "--host=/var/run/postgresql",
        f"--port={url.port or 5432}",
        "--dbname=postgres",
    ]
    if getpass.getuser() != "postgres":
        command = ["sudo", "-u", "postgres", *command]
    try:
        # Keep generated credentials off command lines and captured error output.
        result = subprocess.run(command, input=script, text=True, capture_output=True)
    except FileNotFoundError:
        sys.exit("Install the PostgreSQL server/client and sudo before provisioning.")
    if result.returncode:
        sys.exit(
            "Database provisioning failed. Ensure local PostgreSQL is running and your "
            "user can run sudo -u postgres psql. No existing password was changed."
        )
    engine = create_engine(url, connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as connection:
            name = connection.scalar(text("SELECT current_database()"))
    except SQLAlchemyError:
        sys.exit(
            "Could not connect as the application role. Check .env, PostgreSQL authentication, "
            "and any existing role/database ownership; existing credentials were preserved."
        )
    finally:
        engine.dispose()
    print(f"Connected to local PostgreSQL database: {name}")


if __name__ == "__main__":
    main()
