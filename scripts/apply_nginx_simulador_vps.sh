#!/usr/bin/env bash
# Aplica proxy nginx para Super Kino (puerto 80 → API :8000).
# Requiere sudo en la VPS. Uso en el servidor:
#   cd ~/superkino && sudo bash scripts/apply_nginx_simulador_vps.sh

set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CONF_SRC="${ROOT}/deploy/nginx/simulador-loterias.conf"
CONF_DST="/etc/nginx/sites-available/simulador-loterias"

if [[ ! -f "${CONF_SRC}" ]]; then
  echo "No existe ${CONF_SRC}" >&2
  exit 1
fi

cp "${CONF_SRC}" "${CONF_DST}"
ln -sf "${CONF_DST}" /etc/nginx/sites-enabled/simulador-loterias
nginx -t
systemctl reload nginx
echo "OK: nginx recargado. Prueba:"
echo "  curl -sI http://127.0.0.1/ | head -3"
echo "  curl -sI -H 'Host: simulador-loterias.duckdns.org' http://127.0.0.1/ | head -3"
