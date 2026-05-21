#!/usr/bin/env bash
# Sincronización diaria LEIDSA (loteriasdominicanas.com) vía API local.
# Ventana corta: últimos N días calendario (alineado con SCRAPER_DAILY_SYNC_DAYS en config.py).
set -euo pipefail

SYNC_DAYS="${SYNC_DAYS:-5}"
API_BASE="${API_BASE:-http://127.0.0.1:8000}"
CURL_TIMEOUT="${CURL_TIMEOUT:-300}"

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
mkdir -p "${ROOT}/logs"

log() {
  echo "[$(TZ=America/Santo_Domingo date -Iseconds)] $*"
}

if ! command -v curl >/dev/null 2>&1; then
  log "ERROR: curl no instalado"
  exit 1
fi

if command -v docker >/dev/null 2>&1; then
  if ! docker compose ps --status running 2>/dev/null | grep -qE 'postgres|api'; then
    log "WARN: revisa docker compose ps (postgres/api pueden no estar running)"
  fi
fi

health="$(curl -sf --max-time 30 "${API_BASE}/api/health" || true)"
if [[ -z "$health" ]]; then
  log "ERROR: sin respuesta de ${API_BASE}/api/health"
  exit 1
fi
if ! echo "$health" | grep -q '"database"[[:space:]]*:[[:space:]]*"up"'; then
  log "ERROR: database no está up: $health"
  exit 1
fi

log "Iniciando sync-real (days=${SYNC_DAYS})…"
response="$(curl -sf --max-time "$CURL_TIMEOUT" -X POST \
  "${API_BASE}/api/etl/sync-real?days=${SYNC_DAYS}" || true)"

if [[ -z "$response" ]]; then
  log "ERROR: sync-real falló o timeout (${CURL_TIMEOUT}s)"
  exit 1
fi

synced="$(echo "$response" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('synced','?'))" 2>/dev/null || echo "?")"
latest="$(echo "$response" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('latest','?'))" 2>/dev/null || echo "?")"
total="$(echo "$response" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('total_real_draws','?'))" 2>/dev/null || echo "?")"

if [[ "$latest" == "?" ]]; then
  log "ERROR: no se pudo leer latest del JSON"
  exit 1
fi

min_latest="$(TZ=America/Santo_Domingo date -d '1 day ago' +%Y-%m-%d 2>/dev/null || true)"
if [[ -z "$min_latest" ]]; then
  min_latest="$(python3 -c "from datetime import date,timedelta; from zoneinfo import ZoneInfo; print((date.today()-timedelta(days=1)).isoformat())")"
fi
if [[ "$latest" < "$min_latest" ]]; then
  log "ERROR: latest=${latest} anterior a mínimo esperado ${min_latest} (scraping desactualizado)"
  exit 1
fi

if [[ "${synced}" == "0" ]] || [[ "${synced}" == "?" ]]; then
  log "ERROR: synced=${synced} (sin sorteos procesados en ventana de ${SYNC_DAYS} días)"
  exit 1
fi

log "OK synced=${synced} latest=${latest} total_real_draws=${total}"
echo "$response"
