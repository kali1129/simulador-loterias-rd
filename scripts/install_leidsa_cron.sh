#!/usr/bin/env bash
# Instala cron diario 10:00 America/Santo_Domingo para sync LEIDSA.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SYNC_SCRIPT="${ROOT}/scripts/sync_leidsa_cron.sh"
LOG_DIR="${ROOT}/logs"
LOG_FILE="${LOG_DIR}/leidsa-sync.log"
CRON_MARKER="sync_leidsa_cron.sh"
CRON_LINE="0 10 * * * TZ=America/Santo_Domingo ${SYNC_SCRIPT} >> ${LOG_FILE} 2>&1"

chmod +x "${SYNC_SCRIPT}"
mkdir -p "${LOG_DIR}"
touch "${LOG_FILE}"

existing="$(crontab -l 2>/dev/null || true)"
if echo "$existing" | grep -qF "${CRON_MARKER}"; then
  echo "Cron LEIDSA ya instalado:"
  echo "$existing" | grep -F "${CRON_MARKER}"
  exit 0
fi

{
  echo "$existing" | sed '/^[[:space:]]*$/d'
  echo "${CRON_LINE}"
} | crontab -

echo "Cron instalado (10:00 hora República Dominicana):"
crontab -l | grep -F "${CRON_MARKER}"
echo "Log: ${LOG_FILE}"
echo "Prueba manual: bash ${SYNC_SCRIPT}"
