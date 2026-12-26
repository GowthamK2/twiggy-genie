#!/bin/sh

set -eu

: "${DATABASE_URL:?DATABASE_URL is required}"
: "${JWT_SECRET_KEY:?JWT_SECRET_KEY is required}"

export PORT="${PORT:-8000}"

echo "[STARTUP] Running database migrations"
python -m alembic upgrade head

echo "[STARTUP] Seeding and verifying catalogue"
python -m backend.scripts.seed_catalogue

echo "[STARTUP] Starting Twiggy Genie"
exec python -m uvicorn backend.app.main:app --host 0.0.0.0 --port "$PORT"
