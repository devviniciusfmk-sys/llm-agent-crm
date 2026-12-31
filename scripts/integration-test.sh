#!/usr/bin/env bash
# Lint and tests against a throwaway PostgreSQL 16 + pgvector kept in memory.
# Needs ruff, pytest and docker, or TEST_DATABASE_URL pointing to a running server. Extra arguments go to pytest.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -z "${TEST_DATABASE_URL:-}" ]; then
  name="crm-it-$$"
  trap 'docker rm -f "$name" >/dev/null 2>&1 || true' EXIT
  docker run -d --name "$name" --memory 768m --tmpfs /var/lib/postgresql/data \
    -e POSTGRES_PASSWORD=test -p 127.0.0.1::5432 pgvector/pgvector:pg16 >/dev/null

  # Over TCP: the socket answers during the init phase, before the server is really up.
  for _ in $(seq 60); do
    docker exec "$name" pg_isready -q -h 127.0.0.1 -U postgres && break
    sleep 1
  done

  port=$(docker port "$name" 5432/tcp | head -n1 | sed 's/.*://')
  export TEST_DATABASE_URL="postgresql://postgres:test@127.0.0.1:${port}/postgres"
fi

ruff check app tests
pytest -q -rs "$@"
