"""Test logica pura Giardino, eseguibili fuori da Home Assistant."""

import datetime as dt
import pathlib
import sys

sys.path.insert(
    0, str(pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "giardino")
)

from logic import (  # noqa: E402
    build_queue,
    due_schedules,
    next_run,
    schedule_matches_day,
    total_duration_minutes,
)

ZONES = {
    "zona_1": {"id": "zona_1", "name": "Zona 1", "valve": "valve.a"},
    "zona_2": {"id": "zona_2", "name": "Zona 2", "valve": "valve.b"},
}
SERA = {
    "id": "sera", "time": "22:00", "weekdays": list(range(7)),
    "mode": "sequenza", "enabled": True, "zones": {"zona_1": 10, "zona_2": 10},
}
MATTINA = {
    "id": "mattina", "time": "05:00", "weekdays": list(range(7)),
    "mode": "insieme", "enabled": True, "zones": {"zona_1": 5, "zona_2": 15},
}


def test_total_duration():
    assert total_duration_minutes(SERA) == 20       # sequenza = somma
    assert total_duration_minutes(MATTINA) == 15    # insieme = max
    assert total_duration_minutes({"mode": "sequenza", "zones": {"zona_1": 0}}) == 0


def test_next_run_same_day_and_tomorrow():
    now = dt.datetime(2026, 12, 15, 14, 0)  # martedì
    when, schedule = next_run([SERA, MATTINA], now)
    assert (when, schedule["id"]) == (dt.datetime(2026, 12, 15, 22, 0), "sera")
    now = dt.datetime(2026, 12, 15, 23, 0)
    when, schedule = next_run([SERA, MATTINA], now)
    assert (when, schedule["id"]) == (dt.datetime(2026, 12, 16, 5, 0), "mattina")


def test_next_run_weekdays_and_master():
    weekend = {**SERA, "weekdays": [5, 6]}  # sab, dom
    now = dt.datetime(2026, 12, 15, 14, 0)  # martedì
    when, _ = next_run([weekend], now)
    assert when == dt.datetime(2026, 12, 19, 22, 0)  # sabato
    assert next_run([SERA], now, master_enabled=False) is None
    assert next_run([{**SERA, "enabled": False}], now) is None


def test_weekday_matching():
    monday = dt.date(2026, 12, 14)
    assert monday.weekday() == 0
    assert schedule_matches_day({"weekdays": [0]}, monday)
    assert not schedule_matches_day({"weekdays": [1]}, monday)
    assert schedule_matches_day({"weekdays": []}, monday)  # vuoto = tutti


def test_due_and_queue_cap():
    now = dt.datetime(2026, 12, 15, 22, 0, 30)
    assert [s["id"] for s in due_schedules([SERA], now, set())] == ["sera"]
    assert due_schedules([SERA], now, {"2026-12-15:sera"}) == []
    queue = build_queue({**SERA, "zones": {"zona_1": 999, "zona_2": 0}}, ZONES, 240)
    assert queue == [
        {"zone_id": "zona_1", "name": "Zona 1", "valve": "valve.a", "minutes": 240}
    ]
