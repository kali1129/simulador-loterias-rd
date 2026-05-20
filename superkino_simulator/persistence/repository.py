"""PostgreSQL persistence for draw results."""

from __future__ import annotations

import os
from contextlib import contextmanager

import psycopg2
from psycopg2.extras import execute_values

from superkino_simulator.simulation.draw import DrawResult

DDL_EXTENSIONS = """
CREATE EXTENSION IF NOT EXISTS intarray;
"""

DDL_TABLE = """
CREATE TABLE IF NOT EXISTS draw_results (
    draw_id         UUID PRIMARY KEY,
    draw_timestamp  TIMESTAMPTZ NOT NULL,
    numbers         INTEGER[] NOT NULL,
    entropy_seed    TEXT NOT NULL,
    duration_s      NUMERIC(8,3),
    physics_ticks   INTEGER,
    backend_name    TEXT,
    fallback_nearest_count INTEGER NOT NULL DEFAULT 0,
    fallback_emergent_count INTEGER NOT NULL DEFAULT 0,
    physics_profile TEXT NOT NULL DEFAULT 'fast',
    created_at      TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_numbers_length CHECK (array_length(numbers, 1) = 20)
);
"""

DDL_INDEXES = """
CREATE INDEX IF NOT EXISTS idx_draw_timestamp
    ON draw_results (draw_timestamp DESC);

DROP INDEX IF EXISTS idx_numbers_gin;
CREATE INDEX idx_numbers_gin
    ON draw_results USING gin (numbers gin__int_ops);
"""

DDL_MV = """
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_distribucion_frecuencias AS
SELECT n AS numero, COUNT(*)::bigint AS frecuencia
FROM draw_results, unnest(numbers) AS n
GROUP BY n;

CREATE UNIQUE INDEX IF NOT EXISTS mv_distribucion_frecuencias_numero_uidx
    ON mv_distribucion_frecuencias (numero);
"""


class DrawRepository:
    def __init__(
        self,
        host: str | None = None,
        port: int | None = None,
        dbname: str | None = None,
        user: str | None = None,
        password: str | None = None,
    ) -> None:
        self._params = {
            "host": host or os.environ.get("DB_HOST", "localhost"),
            "port": port or int(os.environ.get("DB_PORT", "5432")),
            "dbname": dbname or os.environ.get("DB_NAME", "superkino"),
            "user": user or os.environ.get("DB_USER", "superkino"),
            "password": password or os.environ.get("DB_PASSWORD", "superkino"),
        }

    @contextmanager
    def _connect(self):
        conn = psycopg2.connect(connect_timeout=5, **self._params)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def ping(self) -> bool:
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
            return True
        except Exception:
            return False

    def ensure_schema(self) -> None:
        from superkino_simulator.persistence.historical_repository import (
            HistoricalRepository,
        )

        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(DDL_EXTENSIONS)
                cur.execute(DDL_TABLE)
                cur.execute(
                    "ALTER TABLE draw_results ADD COLUMN IF NOT EXISTS fallback_nearest_count INTEGER NOT NULL DEFAULT 0"
                )
                cur.execute(
                    "ALTER TABLE draw_results ADD COLUMN IF NOT EXISTS fallback_emergent_count INTEGER NOT NULL DEFAULT 0"
                )
                cur.execute(
                    "ALTER TABLE draw_results ADD COLUMN IF NOT EXISTS physics_profile TEXT NOT NULL DEFAULT 'fast'"
                )
                cur.execute(DDL_INDEXES)
                cur.execute(DDL_MV)
        HistoricalRepository(
            host=self._params["host"],
            port=self._params["port"],
            dbname=self._params["dbname"],
            user=self._params["user"],
            password=self._params["password"],
        ).ensure_schema()

    def save(self, result: DrawResult) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO draw_results
                        (draw_id, draw_timestamp, numbers, entropy_seed,
                         duration_s, physics_ticks, backend_name,
                         fallback_nearest_count, fallback_emergent_count,
                         physics_profile)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (draw_id) DO NOTHING
                    """,
                    (
                        result.draw_id,
                        result.timestamp,
                        result.numbers,
                        result.entropy_seed_hex,
                        result.duration_s,
                        result.physics_ticks,
                        result.backend_name,
                        result.fallback_nearest_count,
                        result.fallback_emergent_count,
                        result.physics_profile,
                    ),
                )

    def save_batch(self, results: list[DrawResult]) -> None:
        if not results:
            return
        rows = [
            (
                r.draw_id,
                r.timestamp,
                r.numbers,
                r.entropy_seed_hex,
                r.duration_s,
                r.physics_ticks,
                r.backend_name,
                r.fallback_nearest_count,
                r.fallback_emergent_count,
                r.physics_profile,
            )
            for r in results
        ]
        with self._connect() as conn:
            with conn.cursor() as cur:
                execute_values(
                    cur,
                    """
                    INSERT INTO draw_results
                        (draw_id, draw_timestamp, numbers, entropy_seed,
                         duration_s, physics_ticks, backend_name,
                         fallback_nearest_count, fallback_emergent_count,
                         physics_profile)
                    VALUES %s
                    ON CONFLICT (draw_id) DO NOTHING
                    """,
                    rows,
                    page_size=2000,
                )

    def fetch_recent(
        self, limit: int = 50, profile: str | None = None
    ) -> list[DrawResult]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                if profile:
                    cur.execute(
                        """
                        SELECT draw_id, draw_timestamp, numbers, entropy_seed,
                               duration_s, physics_ticks, backend_name,
                               fallback_nearest_count, fallback_emergent_count,
                               physics_profile
                        FROM draw_results
                        WHERE physics_profile = %s
                        ORDER BY draw_timestamp DESC
                        LIMIT %s
                        """,
                        (profile, limit),
                    )
                else:
                    cur.execute(
                        """
                        SELECT draw_id, draw_timestamp, numbers, entropy_seed,
                               duration_s, physics_ticks, backend_name,
                               fallback_nearest_count, fallback_emergent_count,
                               physics_profile
                        FROM draw_results
                        ORDER BY draw_timestamp DESC
                        LIMIT %s
                        """,
                        (limit,),
                    )
                rows = cur.fetchall()
        return [_row_to_result(r) for r in rows]

    def count_by_profile(self) -> dict[str, int]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT physics_profile, COUNT(*)::bigint
                    FROM draw_results
                    GROUP BY physics_profile
                    """
                )
                rows = cur.fetchall()
        return {str(p): int(c) for p, c in rows}

    def fetch_for_validation(self, min_draws: int) -> list[DrawResult]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT draw_id, draw_timestamp, numbers, entropy_seed,
                           duration_s, physics_ticks, backend_name,
                           fallback_nearest_count, fallback_emergent_count,
                           physics_profile
                    FROM draw_results
                    ORDER BY draw_timestamp ASC
                    LIMIT %s
                    """,
                    (min_draws,),
                )
                rows = cur.fetchall()
        return [_row_to_result(r) for r in rows]

    def find_draws_overlapping_picks(
        self, picks: list[int], limit: int = 20
    ) -> list[DrawResult]:
        """Draws where numbers share at least one pick (GIN &&)."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT draw_id, draw_timestamp, numbers, entropy_seed,
                           duration_s, physics_ticks, backend_name,
                           fallback_nearest_count, fallback_emergent_count,
                           physics_profile
                    FROM draw_results
                    WHERE numbers && %s::integer[]
                    ORDER BY draw_timestamp DESC
                    LIMIT %s
                    """,
                    (picks, limit),
                )
                rows = cur.fetchall()
        return [_row_to_result(r) for r in rows]

    def find_draws_containing_picks(
        self, picks: list[int], limit: int = 20
    ) -> list[DrawResult]:
        """Draws whose 20 numbers contain all given picks (GIN @>)."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT draw_id, draw_timestamp, numbers, entropy_seed,
                           duration_s, physics_ticks, backend_name,
                           fallback_nearest_count, fallback_emergent_count,
                           physics_profile
                    FROM draw_results
                    WHERE numbers @> %s::integer[]
                    ORDER BY draw_timestamp DESC
                    LIMIT %s
                    """,
                    (picks, limit),
                )
                rows = cur.fetchall()
        return [_row_to_result(r) for r in rows]

    def refresh_frequency_view(self, *, concurrent: bool = True) -> None:
        sql = (
            "REFRESH MATERIALIZED VIEW CONCURRENTLY mv_distribucion_frecuencias"
            if concurrent
            else "REFRESH MATERIALIZED VIEW mv_distribucion_frecuencias"
        )
        with self._connect() as conn:
            with conn.cursor() as cur:
                try:
                    cur.execute(sql)
                except psycopg2.Error:
                    cur.execute("REFRESH MATERIALIZED VIEW mv_distribucion_frecuencias")


def _row_to_result(row: tuple) -> DrawResult:
    return DrawResult(
        draw_id=str(row[0]),
        timestamp=row[1],
        numbers=list(row[2]),
        entropy_seed_hex=row[3],
        duration_s=float(row[4]) if row[4] is not None else 0.0,
        physics_ticks=row[5] or 0,
        backend_name=row[6] or "unknown",
        fallback_nearest_count=row[7] or 0,
        fallback_emergent_count=row[8] or 0,
        physics_profile=row[9] if len(row) > 9 and row[9] else "fast",
    )
