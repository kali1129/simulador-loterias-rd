"""FastAPI server for draws, tickets, and statistics."""

from __future__ import annotations

import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from superkino_simulator import config

config.apply_runtime_overrides()
from superkino_simulator.game.ticket import evaluate_ticket, theoretical_distribution
from superkino_simulator.persistence.repository import DrawRepository
from superkino_simulator.simulation.draw import DrawResult
from superkino_simulator.simulation.runner import SimulationRunner
from superkino_simulator.validation.statistical_tests import StatisticalValidator

logger = logging.getLogger(__name__)

WEB_ROOT = Path(__file__).resolve().parents[2] / "web"
INDEX_HTML = WEB_ROOT / "index.html"
SITEMAP_XML = WEB_ROOT / "sitemap.xml"

# Fuerza recarga en clientes tras despliegue (HTML + assets web).
_CACHE_NO_STORE = {
    "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
    "Pragma": "no-cache",
    "Expires": "0",
}


def _cache_headers_for_path(path: Path) -> dict[str, str]:
    suffix = path.suffix.lower()
    if suffix in (".html", ".js", ".css", ".mjs"):
        return dict(_CACHE_NO_STORE)
    return {}

# SPA section paths (History API + nginx proxy to :8000)
SPA_SECTION_PATHS = (
    "/jugar",
    "/probabilidades",
    "/historial",
    "/analisis",
    "/presupuesto",
)
_memory_history: list[DrawResult] = []
_db_available = False


class TicketRequest(BaseModel):
    picks: list[int] = Field(..., min_length=10, max_length=10)
    drawn: list[int] = Field(..., min_length=20, max_length=20)


class StrategySimulateRequest(BaseModel):
    initial_credits_rd: float = Field(..., gt=0)
    strategy_ids: list[str] = Field(..., min_length=1)
    share_bankroll: bool = True
    window: int = Field(200, ge=50, le=5000)
    min_train: int = Field(50, ge=10, le=500)
    stop_on_broke: bool = True
    max_draws: int | None = Field(None, ge=1, le=5000)


class StrategySimulateStepRequest(BaseModel):
    draw_index: int = Field(..., ge=0)
    initial_credits_rd: float = Field(..., gt=0)
    strategy_ids: list[str] = Field(..., min_length=1)
    share_bankroll: bool = True
    window: int = Field(200, ge=50, le=5000)
    min_train: int = Field(50, ge=10, le=500)
    stop_on_broke: bool = True
    balances: dict[str, float] | None = None
    lifetime: dict[str, Any] | None = None


def _init_database(max_attempts: int = 12, delay_s: float = 2.0) -> bool:
    global _db_available
    repo = DrawRepository()
    for attempt in range(1, max_attempts + 1):
        try:
            repo.ensure_schema()
            _db_available = repo.ping()
            if _db_available:
                logger.info("PostgreSQL schema ready")
                return True
        except Exception as exc:
            logger.warning("DB init attempt %s/%s: %s", attempt, max_attempts, exc)
        time.sleep(delay_s)
    _db_available = False
    logger.error("PostgreSQL unavailable after %s attempts", max_attempts)
    return False


@asynccontextmanager
async def _lifespan(app: FastAPI):
    _init_database()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Super Kino TV Simulator",
        version="0.2.0",
        lifespan=_lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.post("/api/draw/run")
    def run_draw(profile: str = "fast") -> dict[str, Any]:
        from superkino_simulator.physics_profiles import normalize_profile

        try:
            mode = normalize_profile(profile)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        sim = SimulationRunner()
        result = sim.run_single(profile=mode)
        _persist_result(result)
        return _serialize_draw(result)

    @app.post("/api/ticket/evaluate")
    def ticket_evaluate(body: TicketRequest) -> dict[str, Any]:
        try:
            ev = evaluate_ticket(body.picks, body.drawn)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "picks": ev.picks,
            "drawn": ev.drawn,
            "hits": ev.hits,
            "hit_numbers": ev.hit_numbers,
            "prize_rd": ev.prize_rd,
        }

    @app.get("/api/stats/theoretical")
    def stats_theoretical() -> dict[str, Any]:
        dist = theoretical_distribution()
        return {
            "distribution": {str(k): v for k, v in dist.items()},
            "pick_count": config.PICK_COUNT,
            "draw_count": config.N_DRAWS,
            "number_pool": config.NUMBER_MAX,
        }

    @app.get("/api/history/recent")
    def history_recent(
        limit: int = config.API_DEFAULT_HISTORY_LIMIT,
        profile: str | None = None,
    ) -> dict[str, Any]:
        draws = _load_history(limit, profile=profile)
        return {
            "draws": [_serialize_draw(d) for d in draws],
            "source": _history_source(),
            "kind": "simulator",
            "profile": profile,
        }

    @app.get("/api/history/simulator/recent")
    def history_simulator_recent(
        limit: int = config.API_DEFAULT_HISTORY_LIMIT,
    ) -> dict[str, Any]:
        return history_recent(limit)

    @app.get("/api/history/real/recent")
    def history_real_recent(limit: int = config.API_DEFAULT_HISTORY_LIMIT) -> dict[str, Any]:
        if not _db_available:
            raise HTTPException(status_code=503, detail="Database unavailable")
        from superkino_simulator.persistence.historical_repository import (
            HistoricalRepository,
        )

        repo = HistoricalRepository()
        draws = repo.fetch_recent(limit)
        return {
            "draws": [
                {
                    "fecha_emision": d.emission_date.isoformat(),
                    "sesion": d.session_ordinal,
                    "etiqueta_sesion": d.session_label,
                    "numbers": d.numbers,
                    "source": d.source,
                }
                for d in draws
            ],
            "count": len(draws),
            "kind": "real",
            "earliest": repo.earliest_date().isoformat() if repo.earliest_date() else None,
            "latest": repo.latest_date().isoformat() if repo.latest_date() else None,
        }

    @app.get("/api/stats/history-compare")
    def stats_history_compare() -> dict[str, Any]:
        if not _db_available:
            raise HTTPException(status_code=503, detail="Database unavailable")
        from superkino_simulator.analysis.history_compare import compare_histories

        cmp = compare_histories()
        return {
            "real_draw_count": cmp.real_draw_count,
            "simulator_draw_count": cmp.simulator_draw_count,
            "chi2_p_value": cmp.chi2_p_value,
            "chi2_passed": cmp.chi2_passed,
            "mean_abs_freq_delta": cmp.mean_abs_freq_delta,
            "numbers": cmp.numbers,
            "structural": cmp.sim_vs_historico_real.get("structural"),
        }

    @app.get("/api/stats/history-compare-triple")
    def stats_history_compare_triple() -> dict[str, Any]:
        if not _db_available:
            raise HTTPException(status_code=503, detail="Database unavailable")
        from superkino_simulator.analysis.history_compare import compare_histories_triple

        cmp = compare_histories_triple()
        counts = DrawRepository().count_by_profile()
        return {
            "real_draw_count": cmp.real_draw_count,
            "fast_draw_count": cmp.fast_draw_count,
            "realistic_draw_count": cmp.realistic_draw_count,
            "profile_counts": counts,
            "numbers": cmp.numbers,
            "pairs": cmp.pairs,
        }

    @app.post("/api/etl/sync-real")
    def etl_sync_real(days: int = 60, full: bool = False) -> dict[str, Any]:
        if not _db_available:
            raise HTTPException(status_code=503, detail="Database unavailable")
        from datetime import date, timedelta

        from superkino_simulator.etl.scraper_loterias_rd import (
            inception_date,
            sync_date_range,
            sync_full_history,
        )
        from superkino_simulator.persistence.historical_repository import (
            HistoricalRepository,
        )

        end = date.today()
        start = inception_date() if full else end - timedelta(days=days)
        repo = HistoricalRepository()
        repo.ensure_schema()
        iterator = sync_full_history(end=end) if full else sync_date_range(start, end)
        saved = 0
        for draw in iterator:
            repo.upsert(draw)
            saved += 1
        repo.refresh_frequency_view()
        from superkino_simulator.analysis.strategy_bankroll import clear_historical_cache

        clear_historical_cache()
        return {
            "synced": saved,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "full": full,
            "total_real_draws": repo.count(),
            "earliest": repo.earliest_date().isoformat() if repo.earliest_date() else None,
            "latest": repo.latest_date().isoformat() if repo.latest_date() else None,
        }

    @app.get("/api/stats/empirical")
    def stats_empirical(min_draws: int = config.API_EMPIRICAL_MIN_DRAWS) -> dict[str, Any]:
        draws = _load_history(min_draws)
        if len(draws) < min_draws:
            raise HTTPException(
                status_code=400,
                detail=f"Need at least {min_draws} draws; have {len(draws)}",
            )
        report = StatisticalValidator().run_all(draws)
        return {
            "passed": bool(report.passed),
            "details": _json_safe(report.details),
            "draw_count": len(draws),
            "source": _history_source(),
        }

    @app.get("/api/analysis/real-profile")
    def analysis_real_profile() -> dict[str, Any]:
        if not _db_available:
            raise HTTPException(status_code=503, detail="Database unavailable")
        from superkino_simulator.analysis.real_profile import build_real_profile

        return build_real_profile()

    @app.get("/api/strategy/catalog")
    def strategy_catalog() -> dict[str, Any]:
        from superkino_simulator.analysis.strategy_backtest import catalog

        return {"strategies": catalog()}

    @app.post("/api/strategy/backtest")
    def strategy_backtest(
        strategy_id: str,
        window: int = 200,
        min_train: int = 50,
    ) -> dict[str, Any]:
        if not _db_available:
            raise HTTPException(status_code=503, detail="Database unavailable")
        from superkino_simulator.analysis.strategy_backtest import (
            backtest_to_dict,
            run_backtest,
        )

        try:
            result = run_backtest(strategy_id, window=window, min_train=min_train)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return backtest_to_dict(result)

    @app.get("/api/strategy/next-draw-suggestions")
    def strategy_next_draw_suggestions(
        window: int | None = None,
        min_train: int = 50,
        featured_strategy_id: str | None = None,
        featured_reason: str = "best_rate_ge_6",
        lookback_days: int | None = None,
    ) -> dict[str, Any]:
        if not _db_available:
            raise HTTPException(status_code=503, detail="Database unavailable")
        from superkino_simulator.analysis.strategy_backtest import suggest_next_draw

        try:
            return suggest_next_draw(
                window=window,
                min_train=min_train,
                featured_strategy_id=featured_strategy_id,
                featured_reason=featured_reason,
                lookback_days=lookback_days,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/strategy/backtest-bounds")
    def strategy_backtest_bounds(min_train: int = 50) -> dict[str, Any]:
        if not _db_available:
            raise HTTPException(status_code=503, detail="Database unavailable")
        from superkino_simulator.analysis.strategy_backtest import get_backtest_bounds

        try:
            return get_backtest_bounds(min_train=min_train)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/strategy/backtest-all")
    def strategy_backtest_all(
        window: int = 200,
        min_train: int = 50,
    ) -> dict[str, Any]:
        if not _db_available:
            raise HTTPException(status_code=503, detail="Database unavailable")
        from superkino_simulator.analysis.strategy_backtest import run_all_horizons

        try:
            return run_all_horizons(window=window)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/strategy/simulate")
    def strategy_simulate(body: StrategySimulateRequest) -> dict[str, Any]:
        if not _db_available:
            raise HTTPException(status_code=503, detail="Database unavailable")
        from superkino_simulator.analysis.strategy_bankroll import (
            BankrollSimConfig,
            bankroll_to_dict,
            run_bankroll_simulation,
        )

        try:
            result = run_bankroll_simulation(
                BankrollSimConfig(
                    initial_credits_rd=body.initial_credits_rd,
                    strategy_ids=body.strategy_ids,
                    share_bankroll=body.share_bankroll,
                    window=body.window,
                    min_train=body.min_train,
                    stop_on_broke=body.stop_on_broke,
                    max_draws=body.max_draws,
                )
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return bankroll_to_dict(result)

    @app.get("/api/strategy/historical-bounds")
    def strategy_historical_bounds(min_train: int = 50) -> dict[str, Any]:
        if not _db_available:
            raise HTTPException(status_code=503, detail="Database unavailable")
        from superkino_simulator.analysis.strategy_bankroll import get_historical_bounds

        try:
            return get_historical_bounds(min_train=min_train)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/strategy/simulate/step")
    def strategy_simulate_step(body: StrategySimulateStepRequest) -> dict[str, Any]:
        if not _db_available:
            raise HTTPException(status_code=503, detail="Database unavailable")
        from superkino_simulator.analysis.strategy_bankroll import (
            BankrollSimConfig,
            run_simulate_step,
            step_to_dict,
        )

        try:
            step = run_simulate_step(
                body.draw_index,
                cfg=BankrollSimConfig(
                    initial_credits_rd=body.initial_credits_rd,
                    strategy_ids=body.strategy_ids,
                    share_bankroll=body.share_bankroll,
                    window=body.window,
                    min_train=body.min_train,
                    stop_on_broke=body.stop_on_broke,
                ),
                balances=body.balances,
                lifetime=body.lifetime,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return step_to_dict(step)

    @app.api_route("/api/health", methods=["GET", "HEAD"], response_model=None)
    def health(request: Request) -> Response | dict[str, Any]:
        if request.method == "HEAD":
            return Response(status_code=200)
        return {
            "status": "ok",
            "database": "up" if _db_available else "down",
            "physics_backend": os.environ.get("SUPERKINO_PHYSICS_BACKEND", "auto"),
            "fast_test": os.environ.get("SUPERKINO_FAST_TEST", "0") == "1",
        }

    if WEB_ROOT.is_dir():

        def _spa_index(request: Request) -> Response | FileResponse:
            headers = {"Content-Type": "text/html; charset=utf-8", **_CACHE_NO_STORE}
            if request.method == "HEAD":
                return Response(status_code=200, headers=headers)
            return FileResponse(
                INDEX_HTML,
                media_type="text/html",
                headers=_CACHE_NO_STORE,
            )

        @app.api_route("/sitemap.xml", methods=["GET", "HEAD"], include_in_schema=False, response_model=None)
        def sitemap_xml(request: Request) -> Response | FileResponse:
            if not SITEMAP_XML.is_file():
                raise HTTPException(status_code=404, detail="sitemap not found")
            if request.method == "HEAD":
                return Response(status_code=200, headers={"Content-Type": "application/xml"})
            return FileResponse(SITEMAP_XML, media_type="application/xml")

        for path in SPA_SECTION_PATHS:
            app.api_route(
                path, methods=["GET", "HEAD"], include_in_schema=False, response_model=None
            )(_spa_index)

        app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False, response_model=None)(
            _spa_index
        )

        def _static_or_spa(request: Request, full_path: str = "") -> Response | FileResponse:
            """Serve web assets; unknown paths get index.html (SPA History API)."""
            segment = full_path.strip("/")
            if segment == "api" or segment.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not found")
            root = WEB_ROOT.resolve()
            if segment:
                candidate = (WEB_ROOT / segment).resolve()
                try:
                    candidate.relative_to(root)
                except ValueError:
                    raise HTTPException(status_code=404, detail="Not found") from None
                if candidate.is_file():
                    asset_headers = _cache_headers_for_path(candidate)
                    if request.method == "HEAD":
                        return Response(status_code=200, headers=asset_headers or None)
                    return FileResponse(candidate, headers=asset_headers or None)
            return _spa_index(request)

        app.api_route(
            "/{full_path:path}",
            methods=["GET", "HEAD"],
            include_in_schema=False,
            response_model=None,
        )(_static_or_spa)

    return app


def _json_safe(value: Any) -> Any:
    """Coerce numpy scalars for FastAPI JSON responses."""
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    type_name = type(value).__name__
    if type_name in ("bool_", "bool8"):
        return bool(value)
    if type_name.startswith("float"):
        return float(value)
    if type_name.startswith("int"):
        return int(value)
    return value


def _serialize_draw(result: DrawResult) -> dict[str, Any]:
    return {
        "draw_id": result.draw_id,
        "timestamp": result.timestamp.isoformat(),
        "numbers": result.numbers,
        "entropy_seed_hex": result.entropy_seed_hex,
        "duration_s": result.duration_s,
        "physics_ticks": result.physics_ticks,
        "backend_name": result.backend_name,
        "physics_profile": result.physics_profile,
        "fallback_nearest_count": result.fallback_nearest_count,
        "fallback_emergent_count": result.fallback_emergent_count,
        "fallback_total": result.fallback_nearest_count + result.fallback_emergent_count,
    }


def _history_source() -> str:
    return "postgres" if _db_available else "memory"


def _persist_result(result: DrawResult) -> None:
    global _memory_history, _db_available
    _memory_history.append(result)
    if len(_memory_history) > 500:
        _memory_history = _memory_history[-500:]

    if not _db_available:
        return

    try:
        DrawRepository().save(result)
    except Exception as exc:
        logger.warning("DB persist failed: %s", exc)
        _db_available = False


def _load_history(limit: int, profile: str | None = None) -> list[DrawResult]:
    if _db_available:
        try:
            return DrawRepository().fetch_recent(limit, profile=profile)
        except Exception as exc:
            logger.warning("DB read failed: %s", exc)
    draws = list(reversed(_memory_history[-limit:]))
    if profile:
        draws = [d for d in draws if d.physics_profile == profile]
    return draws


app = create_app()


def run() -> None:
    import uvicorn

    host = os.environ.get("API_HOST", "0.0.0.0")
    port = int(os.environ.get("API_PORT", "8000"))
    uvicorn.run(
        "superkino_simulator.api.server:app",
        host=host,
        port=port,
        reload=False,
        timeout_keep_alive=600,
    )


if __name__ == "__main__":
    run()
