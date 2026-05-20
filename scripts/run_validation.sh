#!/usr/bin/env bash
# Batch draws + statistical validation (plan smoke test).
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH=.

COUNT="${VALIDATION_BATCH_COUNT:-10000}"
MIN_DRAWS="${VALIDATION_MIN_DRAWS:-10000}"
REALISTIC_COUNT="${VALIDATION_REALISTIC_BATCH_COUNT:-1000}"
REALISTIC_MIN_DRAWS="${VALIDATION_REALISTIC_MIN_DRAWS:-1000}"
REPORT="${VALIDATION_REPORT:-docs/validation_report.txt}"
BACKEND="${SUPERKINO_PHYSICS_BACKEND:-pure}"
WORKERS="${SUPERKINO_BATCH_WORKERS:-4}"
FAST_PROFILE_DEFAULT="${SUPERKINO_FAST_TEST:-1}"
export SUPERKINO_BATCH_WORKERS="$WORKERS"

mkdir -p docs
{
  echo "Super Kino TV — validation run"
  echo "date: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "batch_count: $COUNT"
  echo "min_draws: $MIN_DRAWS"
  echo "realistic_batch_count: $REALISTIC_COUNT"
  echo "realistic_min_draws: $REALISTIC_MIN_DRAWS"
  echo "backend: $BACKEND"
  echo "FAST_TEST(default): ${FAST_PROFILE_DEFAULT:-0}"
  echo "batch_workers: $WORKERS"
  echo "---"
} | tee "$REPORT"

echo "== FAST PROFILE ==" | tee -a "$REPORT"
export SUPERKINO_FAST_TEST=1
echo "Running batch --count $COUNT --save ..." | tee -a "$REPORT"
docker compose exec -T api /bin/sh -lc "SUPERKINO_FAST_TEST=1 SUPERKINO_BATCH_WORKERS=$WORKERS python -m superkino_simulator.main batch --count $COUNT --save" 2>&1 | tee -a "$REPORT"

echo "Running validate --min-draws $MIN_DRAWS ..." | tee -a "$REPORT"
docker compose exec -T api /bin/sh -lc "python -m superkino_simulator.main validate --min-draws $MIN_DRAWS" 2>&1 | tee -a "$REPORT"

echo "== REALISTIC PROFILE ==" | tee -a "$REPORT"
export SUPERKINO_FAST_TEST=0
echo "Running batch --count $REALISTIC_COUNT --save ..." | tee -a "$REPORT"
docker compose exec -T api /bin/sh -lc "SUPERKINO_FAST_TEST=0 SUPERKINO_BATCH_WORKERS=1 python -m superkino_simulator.main batch --count $REALISTIC_COUNT --save" 2>&1 | tee -a "$REPORT"

echo "Running validate --min-draws $REALISTIC_MIN_DRAWS ..." | tee -a "$REPORT"
docker compose exec -T api /bin/sh -lc "python -m superkino_simulator.main validate --min-draws $REALISTIC_MIN_DRAWS" 2>&1 | tee -a "$REPORT"

echo "Running compare-history ..." | tee -a "$REPORT"
docker compose exec -T api /bin/sh -lc "python -m superkino_simulator.main compare-history" 2>&1 | tee -a "$REPORT"
echo "Done. Report: $REPORT"
