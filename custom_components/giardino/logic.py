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


# -- pioggia / terreno bagnato -----------------------------------------
RAINING_CONDITIONS = {"rainy", "pouring", "lightning-rainy", "snowy-rainy"}


def _fmt_num(value: float) -> str:
    text = f"{float(value):.1f}"
    return text[:-2] if text.endswith(".0") else text


def forecast_precipitation_mm(
    forecast: list[dict] | None,
    now: dt.datetime,
    window_hours: float,
) -> float | None:
    """Somma precipitazioni previste nella finestra, o None se ignote.

    Accetta la lista `forecast` di weather.get_forecasts: voci con
    `datetime` ISO e `precipitation` (mm). Voci senza datetime vengono
    incluse (previsioni giornaliere di alcune integrazioni); voci fuori
    finestra o senza precipitazione valida vengono ignorate. Ritorna
    None se non c'è nessuna voce utilizzabile: previsione ignota, non
    deve bloccare l'irrigazione.
    """
    if not forecast:
        return None
    end = now + dt.timedelta(hours=float(window_hours))
    total = 0.0
    usable = False
    for entry in forecast:
        if not isinstance(entry, dict):
            continue
        precip = entry.get("precipitation")
        if precip is None:
            continue
        try:
            precip = float(precip)
        except (TypeError, ValueError):
            continue
        when_raw = entry.get("datetime")
        if when_raw:
            try:
                when = dt.datetime.fromisoformat(
                    str(when_raw).replace("Z", "+00:00")
                )
            except ValueError:
                continue
            if when.tzinfo is None and now.tzinfo is not None:
                when = when.replace(tzinfo=now.tzinfo)
            # La voce dell'ora corrente copre [when, when+1h): includila
            # se non è già finita da più di un'ora.
            if when < now - dt.timedelta(hours=1) or when >= end:
                continue
        usable = True
        total += max(0.0, precip)
    return round(total, 2) if usable else None


def evaluate_wet(
    settings: dict,
    weather_state: str | None = None,
    forecast_mm: float | None = None,
    soil_pct: float | None = None,
) -> tuple[bool, str | None]:
    """(bagnato, motivo) per salto/posticipo pioggia.

    settings: chiavi di configurazione rain_* / soil_* (vedi const.py).
    Valori None = dato mancante/non disponibile: mai bagnato per quel
    canale, l'irrigazione non si blocca su un sensore guasto.
    """
    if not settings.get("rain_skip_enabled"):
        return False, None
    if weather_state and str(weather_state).lower() in RAINING_CONDITIONS:
        return True, "pioggia in corso"
    if soil_pct is not None:
        threshold = float(settings["soil_threshold_pct"]) if settings.get("soil_threshold_pct") is not None else 60.0
        if float(soil_pct) >= threshold:
            return True, (
                f"terreno al {_fmt_num(soil_pct)}% "
                f"(soglia {_fmt_num(threshold)}%)"
            )
    if forecast_mm is not None:
        threshold_mm = float(settings["rain_forecast_mm"]) if settings.get("rain_forecast_mm") is not None else 2.0
        hours = settings["rain_forecast_hours"] if settings.get("rain_forecast_hours") is not None else 12
        if float(forecast_mm) >= threshold_mm:
            return True, (
                f"previsti {_fmt_num(forecast_mm)} mm nelle prossime "
                f"{_fmt_num(hours)} ore"
            )
    return False, None
