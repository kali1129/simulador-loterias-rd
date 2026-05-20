# Super Kino TV — Simulador físico headless

Simulador de sorteo **Súper Kino TV** (80 bolas, 20 extracciones) basado en física de cuerpos rígidos. Los números ganadores emergen de la simulación; **no** se usa `random.choice`, `numpy.random` ni `Math.random` para el resultado del sorteo.

## Requisitos

- Python 3.11+ (3.14 funciona con el backend `pure`; Rapier/PyBullet opcionales)
- PostgreSQL 16 (opcional, para batch/validación/historial)

## Instalación

```bash
cd /path/to/SIMULADOR-loteria
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export PYTHONPATH=.
```

### Backends de física (orden de preferencia)

1. **rapier3d** — no está publicado en PyPI al momento; si lo instalas manualmente, se usará automáticamente.
2. **pybullet** — fallback en Linux/ARM64 con wheel o compilación exitosa.
3. **pure** — motor 3D en Python puro (siempre disponible).

Forzar backend:

```bash
export SUPERKINO_PHYSICS_BACKEND=pure   # o pybullet, rapier
```

## Smoke test

```bash
source .venv/bin/activate
export PYTHONPATH=.

python -c "from superkino_simulator.physics.backend import get_physics_backend; b=get_physics_backend(); print(b.name)"

# Sorteo único (~1–2 min en tiempos reales; más rápido con FAST_TEST)
python -m superkino_simulator.main single

# Pruebas rápidas
SUPERKINO_FAST_TEST=1 pytest -q -m "not slow"
```

### Validación estadística a escala (plan 10k)

Con Postgres en marcha (`docker compose up -d postgres` o override en puerto 5433):

```bash
export DB_HOST=localhost DB_PORT=5433 DB_NAME=superkino DB_USER=superkino DB_PASSWORD=superkino
export SUPERKINO_FAST_TEST=1 SUPERKINO_PHYSICS_BACKEND=pure
./scripts/run_validation.sh
```

El informe queda en `docs/validation_report.txt`. Variables opcionales: `VALIDATION_BATCH_COUNT`, `VALIDATION_MIN_DRAWS`, `VALIDATION_REPORT`.

Tests con Postgres real: `RUN_POSTGRES_TESTS=1 pytest tests/test_repository.py -q`

## CLI

```bash
python -m superkino_simulator.main single
python -m superkino_simulator.main batch --count 100 --save
python -m superkino_simulator.main validate --min-draws 1000
python -m superkino_simulator.main sync-real --days 60
python -m superkino_simulator.main strategy-backtest --strategy hot_frequency --window 200
python -m superkino_simulator.main strategy-simulate --credits 10000 --strategies hot_frequency,cold_overdue --share-bankroll
```

### Análisis y estrategias (LEIDSA)

- **UI:** pestaña **Análisis** — comparación gemelo FAST/realista vs LEIDSA, sesgos del histórico real, EV teórico y laboratorio de estrategias con backtest walk-forward.
- **UI:** pestaña **Simulador** — sesión interactiva (siguiente sorteo / avance automático), reinicio de saldo (mismo índice o volver al inicio), totales de sesión que **no** se borran al reiniciar saldo, historial de periodos.
- **API:** `GET /api/strategy/historical-bounds`, `POST /api/strategy/simulate/step` (paso a paso), `POST /api/strategy/simulate` (batch), `GET /api/strategy/catalog`, backtest y `real-profile`.
- **Datos:** el backtest usa solo `vectores_historicos` (no sorteos del simulador). Sincroniza antes: `sync-real` o botón en la UI.
- **Tests:** `pytest tests/test_strategy_analysis.py tests/test_strategy_bankroll.py -q`

## API + UI web

```bash
docker compose up -d postgres
# opcional: export DB_* desde .env.example

python -m superkino_simulator.api.server
# Abrir http://localhost:8000
```

Con Docker (API + Postgres, recomendado local/VPS):

```bash
docker compose up --build
# Usa docker-compose.override.yml: API sin profile, Dockerfile.remote, web montado, FAST_TEST=1
```

Comprobar persistencia: `curl -s http://localhost:8000/api/health` → `"database":"up"`.

Despliegue VPS: sincronizar repo, `docker compose up -d --build`, verificar health. Ver [docs/PHYSICS_BACKENDS.md](docs/PHYSICS_BACKENDS.md) para backend en ARM64.

## Estructura

```
superkino_simulator/   # motor, juego, API
web/                   # UI estática
tests/
```

## Notas

- Las jugadas del usuario (10 números) **no** alteran la física del sorteo.
- Números mostrados al usuario: `ball_id + 1` (1–80).
- Sorteos largos: `PREMIX_DURATION_S=12`, `INTER_DRAW_PAUSE_S=3.5` por extracción.
