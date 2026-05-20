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
```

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
