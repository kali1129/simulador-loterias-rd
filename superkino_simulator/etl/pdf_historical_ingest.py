"""Ingestor secundario para histórico desde PDF/Texto (fuente trazable)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from superkino_simulator.persistence.historical_repository import HistoricalDraw

DATE_PATTERNS = [
    re.compile(
        r"\b(\d{1,2})\s+de\s+"
        r"(enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre)"
        r"\s+de\s+(\d{4})\b",
        flags=re.IGNORECASE,
    ),
]

MONTH_MAP = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}


@dataclass
class ParsedVector:
    date_str: str
    numbers: list[int]


def read_document_text(path: str) -> str:
    p = Path(path)
    if p.suffix.lower() == ".txt":
        return p.read_text(encoding="utf-8")
    try:
        from pypdf import PdfReader  # type: ignore
    except Exception as exc:  # pragma: no cover - optional dependency
        raise RuntimeError(
            "Para leer PDF en runtime instala pypdf o convierte a .txt."
        ) from exc
    reader = PdfReader(path)
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _parse_date(text: str) -> datetime | None:
    for pattern in DATE_PATTERNS:
        m = pattern.search(text)
        if not m:
            continue
        day = int(m.group(1))
        month = MONTH_MAP[m.group(2).lower()]
        year = int(m.group(3))
        try:
            return datetime(year, month, day)
        except ValueError:
            return None
    return None


def extract_vectors(text: str) -> list[ParsedVector]:
    vectors: list[ParsedVector] = []
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for i, line in enumerate(lines):
        if line.lower().startswith("vector ") and i + 2 < len(lines):
            parsed_date = _parse_date(line)
            if parsed_date is None:
                continue
            nums = [int(n) for n in re.findall(r"\b\d{1,2}\b", lines[i + 2])]
            nums = [n for n in nums if 1 <= n <= 80]
            if len(nums) != 20:
                continue
            vectors.append(ParsedVector(parsed_date.date().isoformat(), nums))
    return vectors


def vectors_to_draws(vectors: list[ParsedVector], source_name: str) -> list[HistoricalDraw]:
    out: list[HistoricalDraw] = []
    for vec in vectors:
        emission = datetime.fromisoformat(vec.date_str).date()
        out.append(
            HistoricalDraw(
                emission_date=emission,
                numbers=sorted(vec.numbers),
                ordered_numbers=vec.numbers,
                source=source_name,
                source_quality=60,
                is_complete=True,
                source_format="pdf-curated",
            )
        )
    return out

