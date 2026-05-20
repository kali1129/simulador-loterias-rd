"""Persistencia del histórico real (ground truth OSINT) — PDF Extracción Datos."""

from __future__ import annotations

import os
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date

import psycopg2
from psycopg2.extras import execute_values

DDL_HISTORICAL = """
CREATE TABLE IF NOT EXISTS vectores_historicos (
    id_registro     SERIAL PRIMARY KEY,
    fecha_emision   DATE NOT NULL,
    sesion          SMALLINT NOT NULL DEFAULT 0,
    etiqueta_sesion TEXT,
    -- compat: matriz_numerica se mantiene como vector ordenado ascendente
    matriz_numerica SMALLINT[] NOT NULL,
    -- nuevo: conserva el orden de extracción capturado por la fuente
    matriz_ordenada SMALLINT[],
    fuente          TEXT NOT NULL DEFAULT 'loteriasdominicanas.com',
    calidad_fuente  SMALLINT NOT NULL DEFAULT 100,
    es_completo     BOOLEAN NOT NULL DEFAULT TRUE,
    formato_fuente  TEXT NOT NULL DEFAULT '20',
    creado_en       TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_vectores_len CHECK (array_length(matriz_numerica, 1) = 20)
);

ALTER TABLE vectores_historicos
    ADD COLUMN IF NOT EXISTS sesion SMALLINT NOT NULL DEFAULT 0;
ALTER TABLE vectores_historicos
    ADD COLUMN IF NOT EXISTS etiqueta_sesion TEXT;
ALTER TABLE vectores_historicos
    ADD COLUMN IF NOT EXISTS matriz_ordenada SMALLINT[];
ALTER TABLE vectores_historicos
    ADD COLUMN IF NOT EXISTS calidad_fuente SMALLINT NOT NULL DEFAULT 100;
ALTER TABLE vectores_historicos
    ADD COLUMN IF NOT EXISTS es_completo BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE vectores_historicos
    ADD COLUMN IF NOT EXISTS formato_fuente TEXT NOT NULL DEFAULT '20';

ALTER TABLE vectores_historicos DROP CONSTRAINT IF EXISTS uq_vectores_fecha;
ALTER TABLE vectores_historicos DROP CONSTRAINT IF EXISTS uq_vectores_fecha_sesion;
ALTER TABLE vectores_historicos
    ADD CONSTRAINT uq_vectores_fecha_sesion UNIQUE (fecha_emision, sesion);

DROP INDEX IF EXISTS idx_vectores_gin;
CREATE INDEX IF NOT EXISTS idx_vectores_gin
    ON vectores_historicos USING gin (matriz_numerica gin__int_ops);

CREATE INDEX IF NOT EXISTS idx_vectores_fecha
    ON vectores_historicos (fecha_emision DESC, sesion DESC);

ALTER TABLE vectores_historicos DROP CONSTRAINT IF EXISTS chk_vectores_len_ordered;
ALTER TABLE vectores_historicos
    ADD CONSTRAINT chk_vectores_len_ordered
    CHECK (matriz_ordenada IS NULL OR array_length(matriz_ordenada, 1) = 20);
"""

DDL_MV_REAL = """
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_frecuencias_historico_real AS
SELECT n AS numero, COUNT(*)::bigint AS frecuencia
FROM vectores_historicos, unnest(matriz_numerica) AS n
GROUP BY n;

CREATE UNIQUE INDEX IF NOT EXISTS mv_frecuencias_historico_real_numero_uidx
    ON mv_frecuencias_historico_real (numero);
"""


@dataclass
class HistoricalDraw:
    emission_date: date
    numbers: list[int]
    source: str = "loteriasdominicanas.com"
    session_ordinal: int = 0
    session_label: str | None = None
    ordered_numbers: list[int] | None = None
    source_quality: int = 100
    is_complete: bool = True
    source_format: str = "20"


class HistoricalRepository:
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
        conn = psycopg2.connect(connect_timeout=10, **self._params)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def ensure_schema(self) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("CREATE EXTENSION IF NOT EXISTS intarray;")
                cur.execute(DDL_HISTORICAL)
                cur.execute(DDL_MV_REAL)

    def count(self) -> int:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM vectores_historicos")
                return int(cur.fetchone()[0])

    def upsert(self, draw: HistoricalDraw) -> bool:
        ordered = draw.ordered_numbers or list(draw.numbers)
        self._validate_vector(ordered, "ordered_numbers")
        self._validate_vector(draw.numbers, "numbers")
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO vectores_historicos (
                        fecha_emision, sesion, etiqueta_sesion, matriz_numerica,
                        matriz_ordenada, fuente, calidad_fuente, es_completo, formato_fuente
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (fecha_emision, sesion) DO UPDATE SET
                        etiqueta_sesion = EXCLUDED.etiqueta_sesion,
                        matriz_numerica = EXCLUDED.matriz_numerica,
                        matriz_ordenada = EXCLUDED.matriz_ordenada,
                        fuente = EXCLUDED.fuente,
                        calidad_fuente = EXCLUDED.calidad_fuente,
                        es_completo = EXCLUDED.es_completo,
                        formato_fuente = EXCLUDED.formato_fuente
                    """,
                    (
                        draw.emission_date,
                        draw.session_ordinal,
                        draw.session_label,
                        draw.numbers,
                        ordered,
                        draw.source,
                        draw.source_quality,
                        draw.is_complete,
                        draw.source_format,
                    ),
                )
        return True

    def upsert_batch(self, draws: list[HistoricalDraw]) -> int:
        if not draws:
            return 0
        rows = []
        for d in draws:
            ordered = d.ordered_numbers or list(d.numbers)
            self._validate_vector(ordered, "ordered_numbers")
            self._validate_vector(d.numbers, "numbers")
            rows.append(
                (
                    d.emission_date,
                    d.session_ordinal,
                    d.session_label,
                    d.numbers,
                    ordered,
                    d.source,
                    d.source_quality,
                    d.is_complete,
                    d.source_format,
                )
            )
        with self._connect() as conn:
            with conn.cursor() as cur:
                execute_values(
                    cur,
                    """
                    INSERT INTO vectores_historicos (
                        fecha_emision, sesion, etiqueta_sesion, matriz_numerica,
                        matriz_ordenada, fuente, calidad_fuente, es_completo, formato_fuente
                    )
                    VALUES %s
                    ON CONFLICT (fecha_emision, sesion) DO UPDATE SET
                        etiqueta_sesion = EXCLUDED.etiqueta_sesion,
                        matriz_numerica = EXCLUDED.matriz_numerica,
                        matriz_ordenada = EXCLUDED.matriz_ordenada,
                        fuente = EXCLUDED.fuente,
                        calidad_fuente = EXCLUDED.calidad_fuente,
                        es_completo = EXCLUDED.es_completo,
                        formato_fuente = EXCLUDED.formato_fuente
                    """,
                    rows,
                    page_size=500,
                )
        return len(draws)

    def fetch_chronological(self) -> list[list[int]]:
        """Todos los sorteos reales en orden temporal (para walk-forward)."""
        return [nums for _, _, nums in self.fetch_chronological_labeled()]

    def fetch_chronological_labeled(
        self,
    ) -> list[tuple[str, int, list[int]]]:
        """Sorteos en orden temporal: (fecha ISO, sesión, números ordenados)."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT fecha_emision, sesion, matriz_numerica
                    FROM vectores_historicos
                    ORDER BY fecha_emision ASC, sesion ASC
                    """
                )
                rows = cur.fetchall()
        out: list[tuple[str, int, list[int]]] = []
        for r in rows:
            if not r or not r[2]:
                continue
            fecha = r[0].isoformat() if hasattr(r[0], "isoformat") else str(r[0])
            out.append((fecha, int(r[1]), sorted(list(r[2]))))
        return out

    def fetch_recent(self, limit: int = 50) -> list[HistoricalDraw]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT fecha_emision, sesion, etiqueta_sesion, matriz_numerica,
                           matriz_ordenada, fuente, calidad_fuente, es_completo, formato_fuente
                    FROM vectores_historicos
                    ORDER BY fecha_emision DESC, sesion DESC
                    LIMIT %s
                    """,
                    (limit,),
                )
                rows = cur.fetchall()
        return [
            HistoricalDraw(
                emission_date=r[0],
                session_ordinal=int(r[1]),
                session_label=r[2],
                numbers=list(r[3]),
                ordered_numbers=list(r[4]) if r[4] else None,
                source=r[5],
                source_quality=int(r[6]),
                is_complete=bool(r[7]),
                source_format=r[8],
            )
            for r in rows
        ]

    def frequency_map(self) -> dict[int, int]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT numero, frecuencia
                    FROM mv_frecuencias_historico_real
                    ORDER BY numero
                    """
                )
                rows = cur.fetchall()
        if rows:
            return {int(n): int(f) for n, f in rows}
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT n::int, COUNT(*)::bigint
                    FROM vectores_historicos, unnest(matriz_numerica) AS n
                    GROUP BY n
                    """
                )
                rows = cur.fetchall()
        return {int(n): int(f) for n, f in rows}

    def refresh_frequency_view(self, *, concurrent: bool = True) -> None:
        sql = (
            "REFRESH MATERIALIZED VIEW CONCURRENTLY mv_frecuencias_historico_real"
            if concurrent
            else "REFRESH MATERIALIZED VIEW mv_frecuencias_historico_real"
        )
        with self._connect() as conn:
            with conn.cursor() as cur:
                try:
                    cur.execute(sql)
                except psycopg2.Error:
                    cur.execute("REFRESH MATERIALIZED VIEW mv_frecuencias_historico_real")

    def latest_date(self) -> date | None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT MAX(fecha_emision) FROM vectores_historicos")
                row = cur.fetchone()[0]
        return row if row else None

    def earliest_date(self) -> date | None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT MIN(fecha_emision) FROM vectores_historicos")
                row = cur.fetchone()[0]
        return row if row else None

    @staticmethod
    def _validate_vector(values: list[int], name: str) -> None:
        if len(values) != 20:
            raise ValueError(f"{name} must contain exactly 20 numbers")
        if len(set(values)) != 20:
            raise ValueError(f"{name} must not contain repeated numbers")
        for n in values:
            if not (1 <= int(n) <= 80):
                raise ValueError(f"{name} value out of range 1..80: {n}")
