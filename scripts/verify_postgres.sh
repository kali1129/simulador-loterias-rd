#!/usr/bin/env bash
# Verify API ↔ Postgres after docker compose up.
set -euo pipefail
cd "$(dirname "$0")/.."

API_URL="${API_URL:-http://localhost:8000}"
echo "Health: $API_URL/api/health"
curl -sf "$API_URL/api/health" | python3 -m json.tool

echo "Repository ping (inside api container if available)..."
if docker compose ps api --status running -q 2>/dev/null | grep -q .; then
  docker compose exec -T api python -c "
from superkino_simulator.persistence.repository import DrawRepository
r = DrawRepository()
r.ensure_schema()
print('ping:', r.ping())
"
else
  PYTHONPATH=. python -c "
from superkino_simulator.persistence.repository import DrawRepository
r = DrawRepository()
r.ensure_schema()
print('ping:', r.ping())
"
fi
