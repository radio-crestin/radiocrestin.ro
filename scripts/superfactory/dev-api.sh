#!/usr/bin/env bash
# Runs a manage.py command of the API on this worktree's own local database, never on production's: superfactory.yaml's
# `dev` starts the API with it. The database is a PostgreSQL container (named after the worktree's folder), made on the
# first run with the repo's sample data (backend/api/fixtures) and the user admin@example.com, password "admin"; it
# removes itself after 12 hours, and `docker rm -f` with the name this prints starts over. Open it when the API doesn't
# start for a task.
#   scripts/superfactory/dev-api.sh runserver 127.0.0.1:$PORT
#   scripts/superfactory/dev-api.sh makemigrations
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../../backend/api"

IMAGE=timescale/timescaledb:latest-pg16 # as scripts/test.sh
PYTHON=${PYTHON:-$HOME/.venvs/radiocrestin-api/bin/python}
name=radiocrestin-dev-db-$(basename "$(git rev-parse --show-toplevel)")

if [ "$(docker inspect -f '{{.State.Running}}' "$name" 2>/dev/null)" != true ]; then
  docker run -d --rm --name "$name" -e POSTGRES_PASSWORD=postgres -p 127.0.0.1::5432 "$IMAGE" \
    timeout 12h docker-entrypoint.sh postgres -c fsync=off >/dev/null
fi
port=$(docker port "$name" 5432/tcp | head -1 | sed 's/.*://')
for _ in $(seq 120); do
  docker exec "$name" pg_isready -q -h 127.0.0.1 -U postgres 2>/dev/null && break
  sleep 0.5
done

# Only this database, and no Redis: the cache is in-process, and background tasks are queued in memory and never run.
unset DATABASE_DIRECT_URL REDIS_BROKER_URL
export CELERY_BROKER_URL=memory://
export GRAPHQL_CORS_ALLOW_ALL_ORIGINS=true # the website on another port asks it for a shared song
export DATABASE_URL="postgres://postgres:postgres@127.0.0.1:$port/postgres"
export SECRET_KEY=${SECRET_KEY:-dev-only-not-secret} DEBUG=true SETUP_SCHEDULED_TASKS=false
echo "dev-api: database $name on 127.0.0.1:$port"

sql() { docker exec "$name" psql -U postgres -tAc "$1"; }
if [ "$(sql "SELECT to_regclass('dev_ready') IS NOT NULL")" != t ]; then
  "$PYTHON" manage.py migrate -v 0
  "$PYTHON" manage.py loaddata -v 0 fixtures/fixtures
  DJANGO_SUPERUSER_PASSWORD=admin "$PYTHON" manage.py createsuperuser --noinput --email admin@example.com
  sql 'CREATE TABLE dev_ready ()' >/dev/null
elif [ "${1:-}" = runserver ]; then
  "$PYTHON" manage.py migrate -v 0 # the branch's new migrations
fi
exec "$PYTHON" manage.py "$@"
