#!/bin/sh
# Runs pending Alembic migrations before starting the app -- so a
# fresh `docker compose up` results in a working, queryable database
# without a manual migration step. Safe to run on every container
# start: Alembic no-ops if there's nothing pending.
set -e

echo "Running database migrations..."
alembic -c /app/alembic.ini upgrade head

echo "Starting application..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload