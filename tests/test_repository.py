import os
import uuid
from datetime import datetime, timezone

import pytest

from superkino_simulator.persistence.repository import DrawRepository
from superkino_simulator.simulation.draw import DrawResult

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_POSTGRES_TESTS", "").lower() not in ("1", "true", "yes"),
    reason="Set RUN_POSTGRES_TESTS=1 with Postgres on DB_* env",
)


@pytest.fixture
def repo():
    r = DrawRepository()
    r.ensure_schema()
    return r


def _sample_result() -> DrawResult:
    return DrawResult(
        draw_id=str(uuid.uuid4()),
        timestamp=datetime.now(timezone.utc),
        numbers=list(range(1, 21)),
        entropy_seed_hex="ab" * 16,
        duration_s=1.0,
        physics_ticks=100,
        backend_name="test",
    )


def test_save_and_fetch_recent(repo):
    result = _sample_result()
    repo.save(result)
    recent = repo.fetch_recent(5)
    ids = {d.draw_id for d in recent}
    assert result.draw_id in ids


def test_gin_overlap_query(repo):
    result = _sample_result()
    repo.save(result)
    hits = repo.find_draws_overlapping_picks([1, 2, 3], limit=5)
    assert any(d.draw_id == result.draw_id for d in hits)


def test_refresh_frequency_view(repo):
    repo.save(_sample_result())
    repo.refresh_frequency_view()
