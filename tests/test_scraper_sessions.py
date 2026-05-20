from datetime import date

from superkino_simulator.etl.scraper_loterias_rd import _assign_session_ordinals
from superkino_simulator.persistence.historical_repository import HistoricalDraw


def test_assign_session_ordinals_same_day():
    d = date(2026, 5, 19)
    raw = [
        HistoricalDraw(d, [1] * 20, session_label="19-05"),
        HistoricalDraw(d, [2] * 20, session_label="19-05"),
        HistoricalDraw(date(2026, 5, 18), [3] * 20, session_label="18-05"),
    ]
    out = _assign_session_ordinals(raw)
    assert out[0].session_ordinal == 0
    assert out[1].session_ordinal == 1
    assert out[2].session_ordinal == 0
