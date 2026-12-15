"""Logica pura di Giardino: orari, durate, prossima irrigazione.

Nessuna dipendenza da Home Assistant: testabile fuori da HA.

Modello dati (dict serializzabili, salvati in config entry):
  zona:    {"id": str, "name": str, "valve": entity_id}
  orario:  {"id": str, "time": "HH:MM", "weekdays": [0=lun .. 6=dom],
            "mode": "insieme"|"sequenza", "enabled": bool,
            "zones": {zone_id: minuti}}   # 0 o assente = zona esclusa
La durata sta nell'orario, non nella zona (decisione di Luca).
"""

from __future__ import annotations

import datetime as dt

MODE_PARALLEL = "insieme"
MODE_SEQUENTIAL = "sequenza"


def parse_time(value: str) -> dt.time:
    """'22:00' o '22:00:00' -> time."""
    parts = str(value).strip().split(":")
    return dt.time(int(parts[0]), int(parts[1]) if len(parts) > 1 else 0)


def schedule_zone_minutes(schedule: dict) -> dict[str, float]:
    """Solo zone incluse (minuti > 0), ordine di inserimento preservato."""
    return {
        zid: float(minutes)
        for zid, minutes in (schedule.get("zones") or {}).items()
        if minutes and float(minutes) > 0
    }


def total_duration_minutes(schedule: dict) -> float:
    """Durata totale: insieme = max, sequenza = somma."""
    minutes = list(schedule_zone_minutes(schedule).values())
    if not minutes:
        return 0.0
    if schedule.get("mode") == MODE_PARALLEL:
        return max(minutes)
    return sum(minutes)


def schedule_matches_day(schedule: dict, day: dt.date) -> bool:
    weekdays = schedule.get("weekdays")
    if not weekdays:  # vuoto/assente = tutti i giorni
        return True
    return day.weekday() in [int(d) for d in weekdays]


def next_run(
    schedules: list[dict],
    now: dt.datetime,
    *,
    master_enabled: bool = True,
    horizon_days: int = 8,
) -> tuple[dt.datetime, dict] | None:
    """Prossimo avvio programmato (strettamente dopo `now`) o None."""
    if not master_enabled:
        return None
    best: tuple[dt.datetime, dict] | None = None
    for schedule in schedules or []:
        if not schedule.get("enabled", True):
            continue
        if not schedule_zone_minutes(schedule):
            continue
        at = parse_time(schedule["time"])
        for offset in range(horizon_days + 1):
            day = now.date() + dt.timedelta(days=offset)
            if not schedule_matches_day(schedule, day):
                continue
            candidate = dt.datetime.combine(day, at, tzinfo=now.tzinfo)
            if candidate > now:
                if best is None or candidate < best[0]:
                    best = (candidate, schedule)
                break
    return best


def due_schedules(
    schedules: list[dict], now: dt.datetime, already_fired: set[str]
) -> list[dict]:
    """Orari da avviare in questo minuto e non ancora scattati oggi."""
    due = []
    for schedule in schedules or []:
        if not schedule.get("enabled", True) or not schedule_zone_minutes(schedule):
            continue
        at = parse_time(schedule["time"])
        if (now.hour, now.minute) != (at.hour, at.minute):
            continue
        if not schedule_matches_day(schedule, now.date()):
            continue
        key = f"{now.date().isoformat()}:{schedule['id']}"
        if key not in already_fired:
            due.append(schedule)
    return due


def build_queue(
    schedule: dict, zones_by_id: dict[str, dict], max_minutes: float
) -> list[dict]:
    """Coda di esecuzione [{zone_id,name,valve,minutes}] con tetto durata."""
    queue = []
    for zid, minutes in schedule_zone_minutes(schedule).items():
        zone = zones_by_id.get(zid)
        if not zone:
            continue
        queue.append(
            {
                "zone_id": zid,
                "name": zone.get("name", zid),
                "valve": zone.get("valve", ""),
                "minutes": min(float(minutes), float(max_minutes)),
            }
        )
    return queue
