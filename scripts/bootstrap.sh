#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 scripts/create_env.py
uv sync --extra dev
uv run python -m scripts.init_db
uv run alembic upgrade head
printf 'Database and schema ready. Start with: uv run uvicorn app.main:app --reload\n'
