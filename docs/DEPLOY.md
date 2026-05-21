# Despliegue VPS (Postgres + API)

## Compose

En el servidor (`~/superkino`):

```bash
docker compose up -d --build
```

`docker-compose.override.yml` activa automáticamente:

- `Dockerfile.remote` (imagen ligera ARM64)
- API sin profile `api`, puerto 8000
- `DB_HOST=postgres` en la red interna de Compose
- `SUPERKINO_FAST_TEST=1` y backend `pure`
- volumen `./web` montado en `/app/web`

## Verificar persistencia

```bash
./scripts/verify_postgres.sh
# Esperado: "database": "up" y ping: True
```

Si `database` es `down`:

1. Comprobar que el contenedor `postgres` está healthy: `docker compose ps`
2. Revisar logs: `docker compose logs postgres api`
3. En VPS Oracle ARM64, `docker-compose.override.yml` usa `DB_HOST=host.docker.internal` (puerto publicado en el host) porque el enlace directo `api→postgres` en la red bridge puede hacer timeout.

## URLs de acceso (VPS superkino-rd)

| URL | Estado |
|-----|--------|
| `http://141.148.70.127:8000/` | Siempre funciona (API directa) |
| `http://simulador-loterias.duckdns.org/` | Funciona si nginx tiene el vhost activo |
| `http://141.148.70.127/` (solo puerto 80, sin dominio) | Requiere `default_server` en `deploy/nginx/simulador-loterias.conf`; sin eso nginx devuelve **respuesta vacía** |
| `http://simulador-loterias.duckdns.org/jugar` (y rutas abajo) | SPA: nginx → `:8000` → `index.html` + History API |

**Rutas de sección** (misma app, sin escribir URLs a mano):

| Ruta | Pestaña |
|------|---------|
| `/` o `/jugar` | Jugar |
| `/probabilidades` | Probabilidades |
| `/historial` | Histórico |
| `/analisis` | Análisis (backtest 9 estrategias, 3 horizontes, sugerencias próximo sorteo) |
| `/presupuesto` | Presupuesto (simulador) |

`GET /sitemap.xml` lista las URLs anteriores para SEO.

Puerto **8000** sigue siendo acceso directo a la API (útil para `curl /api/health`). La URL canónica para usuarios es **puerto 80** vía nginx.

Aplicar/fix nginx en la VPS (requiere sudo; si pide contraseña, ejecutar en SSH interactivo):

```bash
cd ~/superkino && sudo bash scripts/apply_nginx_simulador_vps.sh
curl -sI http://127.0.0.1/ | head -5
curl -sI http://127.0.0.1/presupuesto | head -5
```

## Actualizar UI sin rebuild

En VPS con volumen `./web` montado (override actual), sincroniza en el host:

```bash
rsync -avz --delete web/ ~/superkino/web/
# Recarga el navegador (cache-bust: ?v= en index.html si aplica)
```

Si no hay volumen montado:

```bash
docker compose cp web/. api:/app/web/
```

Tras cambios en `superkino_simulator/` (API análisis/estrategias):

```bash
rsync -avz superkino_simulator/ ~/superkino/superkino_simulator/
docker compose up -d --build api
curl -s http://127.0.0.1:8000/api/strategy/catalog
curl -s http://127.0.0.1:8000/api/strategy/backtest-bounds
curl -s -X POST "http://127.0.0.1:8000/api/strategy/backtest-all?min_train=50" | head -c 200
```

En `/analisis`, tras sync LEIDSA: comparativa automática (1ª visita) o **Recalcular los 3 horizontes** (completo, 360 d, 30 d). Export JSON incluye `rankings` y `next_draw` por horizonte.

## Cron LEIDSA (10:00 RD)

Sincroniza automáticamente los últimos **5 días** de sorteos reales (`POST /api/etl/sync-real`) cada día a las **10:00** hora `America/Santo_Domingo`.

Requisitos: contenedores `postgres` y `api` activos (`docker compose up -d`).

```bash
cd ~/superkino
bash scripts/install_leidsa_cron.sh   # una vez: añade crontab
bash scripts/sync_leidsa_cron.sh      # prueba manual
tail -20 logs/leidsa-sync.log
```

Variables opcionales para la prueba manual:

```bash
SYNC_DAYS=7 API_BASE=http://127.0.0.1:8000 bash scripts/sync_leidsa_cron.sh
```

Desinstalar: `crontab -e` y borrar la línea que contiene `sync_leidsa_cron.sh`.

El botón **Sync LEIDSA (60 d)** en la UI sigue siendo para sincronización manual o ampliada.

## Validación 10k en el VPS

```bash
export SUPERKINO_FAST_TEST=1 SUPERKINO_BATCH_WORKERS=4
./scripts/run_validation.sh
cat docs/validation_report.txt
```

## Certificación runtime (VPS superkino-rd)

Antes de promover cambios del motor/validación, ejecutar auditoría de entorno real:

```bash
./scripts/audit_vps_runtime.sh
cat docs/vps_runtime_audit.txt
```

El informe debe evidenciar:

- `api` y `postgres` activos en `docker compose ps`.
- `/api/health` responde con `database: up`.
- Variables efectivas de runtime (`SUPERKINO_FAST_TEST`, `SUPERKINO_PHYSICS_BACKEND`, `DB_HOST`).
- Backend realmente activo en proceso (`pure`, `pybullet` o `rapier`).
- Resumen de uso de fallback en `draw_results`.

## Validación dual obligatoria

Para evitar sesgo por modo rápido, usar ambos perfiles:

- FAST profile (`SUPERKINO_FAST_TEST=1`) para regresión operativa.
- Realistic profile (`SUPERKINO_FAST_TEST=0`) para fidelidad física/estadística.

El script `./scripts/run_validation.sh` ya ejecuta ambos perfiles y `compare-history`.
