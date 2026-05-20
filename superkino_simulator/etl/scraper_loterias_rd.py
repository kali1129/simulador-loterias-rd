"""Scraper Super Kino TV — loteriasdominicanas.com (PDF Extracción Datos)."""

from __future__ import annotations

import logging
import re
import time
from collections import defaultdict
from datetime import date, timedelta
from typing import Iterator

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from superkino_simulator import config
from superkino_simulator.persistence.historical_repository import HistoricalDraw

logger = logging.getLogger(__name__)

GAME_TITLE_MATCH = "super kino tv"


def inception_date() -> date:
    return date.fromisoformat(config.SCRAPER_INCEPTION_DATE)


def _session() -> requests.Session:
    retry = Retry(total=3, backoff_factor=0.5, status_forcelist=(429, 500, 502, 503, 504))
    s = requests.Session()
    s.headers.update(
        {
            "User-Agent": "SuperKinoSimulator/1.0 (+https://github.com; research/validation)",
            "Accept-Language": "es-DO,es;q=0.9",
        }
    )
    s.mount("https://", HTTPAdapter(max_retries=retry))
    return s


def _date_param(d: date) -> str:
    return d.strftime("%d-%m-%Y")


def _parse_session_day(session_text: str, ref: date) -> date | None:
    text = session_text.strip().lower()
    m = re.match(r"(\d{1,2})-(\d{1,2})(?:-(\d{4}))?", text)
    if not m:
        return None
    day, month = int(m.group(1)), int(m.group(2))
    year = int(m.group(3)) if m.group(3) else ref.year
    if year < 2000 and ref.year >= 2010:
        year = ref.year
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _assign_session_ordinals(draws: list[HistoricalDraw]) -> list[HistoricalDraw]:
    """Varias sesiones el mismo día → sesion 0, 1, 2… (orden en la página)."""
    counters: dict[date, int] = defaultdict(int)
    out: list[HistoricalDraw] = []
    for draw in draws:
        ordinal = counters[draw.emission_date]
        counters[draw.emission_date] += 1
        out.append(
            HistoricalDraw(
                emission_date=draw.emission_date,
                numbers=draw.numbers,
                ordered_numbers=draw.ordered_numbers,
                source=draw.source,
                session_ordinal=ordinal,
                session_label=draw.session_label,
                source_quality=draw.source_quality,
                is_complete=draw.is_complete,
                source_format=draw.source_format,
            )
        )
    return out


def fetch_draws_for_date(session: requests.Session, target: date) -> list[HistoricalDraw]:
    """Todos los bloques Super Kino TV visibles en la página del día solicitado."""
    url = f"{config.SCRAPER_BASE_URL}?date={_date_param(target)}"
    resp = session.get(url, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "lxml")
    found: list[HistoricalDraw] = []

    for block in soup.select("motion.game-block, div.game-block"):
        title_el = block.select_one("a.game-title")
        if not title_el:
            continue
        title = title_el.get_text(strip=True).lower()
        if GAME_TITLE_MATCH not in title:
            continue

        session_el = block.select_one("div.session-date")
        if not session_el:
            continue
        label = session_el.get_text(strip=True)
        emission = _parse_session_day(label, target)
        if emission is None:
            continue

        scores_el = block.select_one("div.game-scores")
        if not scores_el:
            continue
        nums: list[int] = []
        for span in scores_el.select("span.score"):
            raw = span.get_text(strip=True)
            if raw.isdigit():
                n = int(raw)
                if config.NUMBER_MIN <= n <= config.NUMBER_MAX:
                    nums.append(n)
        session_label = label
        if len(nums) == 50:
            # Archivo antiguo: la página listaba 50 bolas; conservamos las primeras 20.
            nums = nums[: config.N_DRAWS]
            session_label = f"{label} (legacy-50)"
        if len(nums) != config.N_DRAWS:
            logger.warning(
                "Skip %s sesión %r: expected %s numbers, got %s",
                emission,
                label,
                config.N_DRAWS,
                len(nums),
            )
            continue
        found.append(
            HistoricalDraw(
                emission_date=emission,
                numbers=sorted(nums),
                ordered_numbers=list(nums),
                source=config.SCRAPER_SOURCE_NAME,
                session_label=session_label,
                source_quality=85 if "legacy-50" in session_label else 100,
                is_complete=True,
                source_format="legacy-50" if "legacy-50" in session_label else "20",
            )
        )

    return _assign_session_ordinals(found)


def sync_date_range(
    start: date,
    end: date,
    *,
    delay_s: float | None = None,
) -> Iterator[HistoricalDraw]:
    """Recorre cada día del calendario; cada página aporta ~8 sorteos recientes."""
    delay = delay_s if delay_s is not None else config.SCRAPER_REQUEST_DELAY_S
    session = _session()
    current = start
    day_index = 0
    while current <= end:
        try:
            for draw in fetch_draws_for_date(session, current):
                if start <= draw.emission_date <= end:
                    yield draw
        except requests.RequestException as exc:
            logger.error("HTTP error for %s: %s", current, exc)
        except Exception as exc:
            logger.error("Parse error for %s: %s", current, exc)
        day_index += 1
        if day_index % 100 == 0:
            logger.info("Scrape progress: calendar day %s (%s/%s)", current, day_index, (end - start).days + 1)
        current += timedelta(days=1)
        time.sleep(delay)


def sync_full_history(
    *,
    end: date | None = None,
    delay_s: float | None = None,
) -> Iterator[HistoricalDraw]:
    """Histórico completo desde inauguración (archivo web ~2011) hasta hoy."""
    start = inception_date()
    finish = end or date.today()
    yield from sync_date_range(start, finish, delay_s=delay_s)
