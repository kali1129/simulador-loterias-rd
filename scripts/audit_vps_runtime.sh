#!/usr/bin/env bash
# Auditoría runtime para superkino-rd (evidencia de deploy real).
set -euo pipefail

cd "$(dirname "$0")/.."
REPORT="${1:-docs/vps_runtime_audit.txt}"
mkdir -p docs

{
  echo "Super Kino VPS runtime audit"
  echo "date: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "host: $(hostname)"
  echo "---"
  echo "[docker compose ps]"
  docker compose ps
  echo
  echo "[api health]"
  curl -sf "http://localhost:8000/api/health" || true
  echo
  echo "[api runtime env subset]"
  docker compose exec -T api python -c 'import os; keys=["SUPERKINO_FAST_TEST","SUPERKINO_PHYSICS_BACKEND","DB_HOST","DB_PORT","DB_NAME","DB_USER"]; print({k: os.environ.get(k) for k in keys})'
  echo
  echo "[active backend probe]"
  docker compose exec -T api /bin/sh -lc 'python - <<PY
from superkino_simulator.physics.backend import get_physics_backend
b = get_physics_backend()
print({"backend": b.name})
PY'
  echo
  echo "[draw_results fallback summary]"
  docker compose exec -T api /bin/sh -lc 'python - <<PY
from superkino_simulator.persistence.repository import DrawRepository
r = DrawRepository()
with r._connect() as conn:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT COUNT(*),
                   COALESCE(SUM(fallback_nearest_count),0),
                   COALESCE(SUM(fallback_emergent_count),0)
            FROM draw_results
        """)
        total, nearest, emergent = cur.fetchone()
print({"draws": int(total), "fallback_nearest": int(nearest), "fallback_emergent": int(emergent)})
PY' || true
} | tee "$REPORT"

echo "Audit report: $REPORT"
