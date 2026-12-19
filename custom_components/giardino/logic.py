"""Logica pura di Giardino: orari, durate, prossima irrigazione.

Nessuna dipendenza da Home Assistant: testabile fuori da HA.

Modello dati (dict serializzabili, salvati in config entry):
  zona:    {"id": str, "name": str, "valve": entity_id,
            "flow_lpm": float (opzionale, portata L/min; assente = ignota)}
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
        item = {
            "zone_id": zid,
            "name": zone.get("name", zid),
            "valve": zone.get("valve", ""),
            "minutes": min(float(minutes), float(max_minutes)),
        }
        flow = zone_flow_lpm(zone)
        if flow is not None:
            item["flow_lpm"] = flow
        queue.append(item)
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


# -- portata, litri stimati e riepilogo stagionale ---------------------
# Stime, non misure: litri = minuti effettivi x portata configurata.
# Portata ignota (assente, 0 o non valida) => nessun numero inventato:
# la stima si omette (None), minuti e cicli si contano comunque.

def zone_flow_lpm(zone: dict | None) -> float | None:
    """Portata L/min della zona, o None se ignota/non valida."""
    if not zone:
        return None
    try:
        flow = float(zone.get("flow_lpm"))
    except (TypeError, ValueError):
        return None
    return flow if flow > 0 else None


def estimate_litres(minutes: float, flow_lpm: float | None) -> float | None:
    """Litri stimati per `minutes` a `flow_lpm`, None se portata ignota."""
    if flow_lpm is None:
        return None
    try:
        flow = float(flow_lpm)
        mins = float(minutes)
    except (TypeError, ValueError):
        return None
    if flow <= 0 or mins < 0:
        return None
    return round(mins * flow, 2)


def queue_estimate_litres(queue: list[dict]) -> float | None:
    """Litri stimati totali di una coda; None se una zona attiva ha
    portata ignota (un totale parziale sarebbe fuorviante)."""
    total = 0.0
    seen = False
    for item in queue or []:
        minutes = float(item.get("minutes") or 0)
        if minutes <= 0:
            continue
        litres = estimate_litres(minutes, item.get("flow_lpm"))
        if litres is None:
            return None
        total += litres
        seen = True
    return round(total, 2) if seen else None


def schedule_estimate_litres(
    schedule: dict, zones_by_id: dict[str, dict], max_minutes: float | None = None
) -> float | None:
    """Litri stimati di un orario (durate con tetto), None se ignoti."""
    queue = []
    for zid, minutes in schedule_zone_minutes(schedule).items():
        zone = zones_by_id.get(zid)
        if not zone:
            continue
        if max_minutes is not None:
            minutes = min(minutes, float(max_minutes))
        item = {"zone_id": zid, "minutes": minutes}
        flow = zone_flow_lpm(zone)
        if flow is not None:
            item["flow_lpm"] = flow
        queue.append(item)
    return queue_estimate_litres(queue)


def empty_season(started: str | None = None) -> dict:
    return {
        "started": started,
        "cycles": 0,
        "minutes": 0.0,
        "litres": 0.0,
        # Minuti per cui la portata era nota: litri completi solo se
        # coprono tutti i minuti registrati.
        "litres_known_minutes": 0.0,
        "zones": {},
        "last_cycle": None,
        "previous": None,
    }


def _num(value) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def normalize_season(raw, started: str | None = None) -> dict:
    """Riepilogo stagionale da storage, tollerante a dati vecchi/assenti."""
    season = empty_season(started)
    if not isinstance(raw, dict):
        return season
    season["started"] = raw.get("started") or started
    season["cycles"] = int(_num(raw.get("cycles")))
    season["minutes"] = round(_num(raw.get("minutes")), 2)
    season["litres"] = round(_num(raw.get("litres")), 2)
    season["litres_known_minutes"] = round(_num(raw.get("litres_known_minutes")), 2)
    zones = raw.get("zones") if isinstance(raw.get("zones"), dict) else {}
    for zid, data in zones.items():
        if not isinstance(data, dict):
            continue
        season["zones"][str(zid)] = {
            "name": data.get("name") or str(zid),
            "cycles": int(_num(data.get("cycles"))),
            "minutes": round(_num(data.get("minutes")), 2),
            "litres": round(_num(data.get("litres")), 2),
            "litres_known_minutes": round(_num(data.get("litres_known_minutes")), 2),
        }
    if isinstance(raw.get("last_cycle"), dict):
        season["last_cycle"] = raw["last_cycle"]
    if isinstance(raw.get("previous"), dict):
        season["previous"] = raw["previous"]
    return season


def record_cycle(
    season: dict,
    entries: list[dict],
    *,
    when: str,
    label: str,
    completed: bool = True,
) -> dict | None:
    """Registra un ciclo finito/annullato con i minuti effettivi.

    entries: [{zone_id, name, minutes, flow_lpm?}]. Zone con minuti 0
    non contano. Ritorna il riepilogo dell'ultimo ciclo (anche salvato
    in season["last_cycle"]) o None se nessuna zona ha irrigato.
    I litri per zona/totale si omettono se la portata è ignota.
    """
    active = [e for e in entries or [] if _num(e.get("minutes")) > 0]
    if not active:
        return None
    zone_summary: dict[str, dict] = {}
    total_minutes = 0.0
    total_litres = 0.0
    litres_complete = True
    for entry in active:
        zid = str(entry["zone_id"])
        minutes = round(_num(entry.get("minutes")), 2)
        litres = estimate_litres(minutes, entry.get("flow_lpm"))
        summary = {"name": entry.get("name") or zid, "minutes": minutes}
        if litres is not None:
            summary["litres"] = litres
            total_litres += litres
        else:
            litres_complete = False
        zone_summary[zid] = summary
        total_minutes += minutes
        zone = season["zones"].setdefault(
            zid,
            {"name": summary["name"], "cycles": 0, "minutes": 0.0,
             "litres": 0.0, "litres_known_minutes": 0.0},
        )
        zone["name"] = summary["name"]
        zone["cycles"] += 1
        zone["minutes"] = round(zone["minutes"] + minutes, 2)
        if litres is not None:
            zone["litres"] = round(zone["litres"] + litres, 2)
            zone["litres_known_minutes"] = round(
                zone["litres_known_minutes"] + minutes, 2
            )
            season["litres"] = round(season["litres"] + litres, 2)
            season["litres_known_minutes"] = round(
                season["litres_known_minutes"] + minutes, 2
            )
    season["cycles"] += 1
    season["minutes"] = round(season["minutes"] + total_minutes, 2)
    last = {
        "when": when,
        "label": label,
        "completed": bool(completed),
        "minutes": round(total_minutes, 2),
        "zones": zone_summary,
    }
    if litres_complete:
        last["litres"] = round(total_litres, 2)
    season["last_cycle"] = last
    return last


def reset_season(season: dict, when: str) -> dict:
    """Nuova stagione da `when`; la precedente resta come istantanea."""
    previous = {k: v for k, v in season.items() if k != "previous"}
    fresh = empty_season(when)
    fresh["previous"] = previous
    return fresh


def season_litres_complete(season: dict) -> bool:
    """True se ogni minuto registrato aveva portata nota."""
    return _num(season.get("litres_known_minutes")) >= _num(season.get("minutes"))


def season_reset_due(season: dict, today: dt.date, reset_month: int) -> bool:
    """Reset automatico il 1° del mese scelto (0 = solo manuale)."""
    try:
        month = int(reset_month)
    except (TypeError, ValueError):
        return False
    if month < 1 or month > 12:
        return False
    boundary = dt.date(today.year, month, 1)
    if today < boundary:
        return False
    started_raw = season.get("started")
    if not started_raw:
        return False
    try:
        started = dt.datetime.fromisoformat(str(started_raw)).date()
    except ValueError:
        return False
    return started < boundary


# -- bilancio idrico ---------------------------------------------------
# Modello semplice e spiegabile, non una misura del terreno:
#   bilancio_mm = min(capacità, pioggia passata + peso% x prevista)
#                 - ET stimata (mm/giorno da temperatura x giorni)
# Salta/posticipa (solo avvii programmati) se bilancio >= soglia, oppure
# se piove o il sensore umidità è sopra la sua soglia. Dati mancanti:
# il termine si omette e si dichiara in "dati_mancanti"; senza pioggia
# passata né prevista il bilancio è ignoto e NON blocca l'irrigazione.

def _opt_float(value) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def estimate_et_mm_day(temp_c: float | None, factor: float = 1.0) -> float | None:
    """Evapotraspirazione stimata mm/giorno dalla sola temperatura.

    Approssimazione lineare tarata su valori estivi tipici
    (20 °C -> 2.2, 25 °C -> 3, 30 °C -> 3.8, 35 °C -> 4.5 mm/giorno),
    limitata a 0-7 e scalata dal coefficiente configurabile.
    Temperatura ignota -> None: nessuna ET inventata.
    """
    temp = _opt_float(temp_c)
    if temp is None:
        return None
    try:
        coeff = float(factor)
    except (TypeError, ValueError):
        coeff = 1.0
    return round(max(0.0, min(7.0, 0.15 * (temp - 5.0))) * max(0.0, coeff), 2)


def forecast_temperature_c(
    forecast: list[dict] | None, now: dt.datetime, window_hours: float
) -> float | None:
    """Temperatura media prevista nella finestra, o None se ignota.

    Stesse regole di finestra di forecast_precipitation_mm; accetta
    `temperature` (oraria o massima giornaliera) e `templow` come ripiego
    solo se `temperature` manca.
    """
    if not forecast:
        return None
    end = now + dt.timedelta(hours=float(window_hours))
    values: list[float] = []
    for entry in forecast:
        if not isinstance(entry, dict):
            continue
        temp = _opt_float(entry.get("temperature"))
        if temp is None:
            temp = _opt_float(entry.get("templow"))
        if temp is None:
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
            if when < now - dt.timedelta(hours=1) or when >= end:
                continue
        values.append(temp)
    return round(sum(values) / len(values), 1) if values else None


def evaluate_water_balance(
    settings: dict,
    weather_state: str | None = None,
    past_rain_mm: float | None = None,
    forecast_mm: float | None = None,
    soil_pct: float | None = None,
    temp_c: float | None = None,
) -> dict:
    """Decisione bilancio idrico: dict spiegabile, mai bloccante a vuoto.

    settings: chiavi water_balance_*/balance_*/soil_* (vedi const.py).
    Ritorna {enabled, skip, reason, balance_mm, threshold_mm,
    past_rain_mm, forecast_mm, forecast_weight_pct, et_mm,
    et_mm_day, temp_c, soil_pct, dati_mancanti}. `skip` vale solo per
    gli avvii programmati: l'avvio manuale non passa da qui.
    """
    def num(key, default):
        value = _opt_float(settings.get(key))
        return float(default) if value is None else value

    threshold = num("balance_threshold_mm", 4.0)
    capacity = max(0.0, num("balance_capacity_mm", 15.0))
    weight_pct = max(0.0, min(100.0, num("balance_forecast_weight_pct", 80.0)))
    et_factor = num("balance_et_factor", 1.0)
    lookback_days = max(0.0, num("balance_lookback_days", 2.0))
    soil_threshold = num("soil_threshold_pct", 60.0)
    past = _opt_float(past_rain_mm)
    forecast = _opt_float(forecast_mm)
    soil = _opt_float(soil_pct)
    temp = _opt_float(temp_c)
    et_day = estimate_et_mm_day(temp, et_factor)
    et_mm = round(et_day * lookback_days, 2) if et_day is not None else None

    missing: list[str] = []
    if past is None:
        missing.append("pioggia passata")
    if forecast is None:
        missing.append("pioggia prevista")
    if et_mm is None:
        missing.append("temperatura/ET")
    if soil is None:
        missing.append("umidità terreno")

    balance = None
    detail = ""
    if past is not None or forecast is not None:
        available = min(
            capacity,
            max(0.0, past or 0.0) + (weight_pct / 100.0) * max(0.0, forecast or 0.0),
        )
        balance = round(available - (et_mm or 0.0), 2)
        parts = []
        if past is not None:
            parts.append(f"pioggia passata {_fmt_num(past)} mm")
        if forecast is not None:
            parts.append(
                f"prevista {_fmt_num(forecast)} mm x {_fmt_num(weight_pct)}%"
            )
        if et_mm is not None:
            parts.append(
                f"ET stimata {_fmt_num(et_mm)} mm/"
                f"{_fmt_num(lookback_days)} giorni a {_fmt_num(temp)} °C"
            )
        detail = (
            f"bilancio idrico {_fmt_num(balance)} mm "
            f"(soglia {_fmt_num(threshold)} mm: " + " + ".join(parts) + ")"
            if parts else f"bilancio idrico {_fmt_num(balance)} mm"
        )

    decision: dict = {
        "enabled": bool(settings.get("water_balance_enabled")),
        "skip": False,
        "reason": None,
        "balance_mm": balance,
        "threshold_mm": threshold,
        "capacity_mm": capacity,
        "past_rain_mm": past,
        "forecast_mm": forecast,
        "forecast_weight_pct": weight_pct,
        "et_mm": et_mm,
        "et_mm_day": et_day,
        "lookback_days": lookback_days,
        "temp_c": temp,
        "soil_pct": soil,
        "soil_threshold_pct": soil_threshold,
        "dati_mancanti": missing,
    }
    if not decision["enabled"]:
        decision["reason"] = "bilancio idrico disattivato"
        return decision
    if weather_state and str(weather_state).lower() in RAINING_CONDITIONS:
        decision["skip"] = True
        decision["reason"] = "pioggia in corso" + (f"; {detail}" if detail else "")
        return decision
    if soil is not None and soil >= soil_threshold:
        decision["skip"] = True
        decision["reason"] = (
            f"terreno al {_fmt_num(soil)}% (soglia {_fmt_num(soil_threshold)}%)"
            + (f"; {detail}" if detail else "")
        )
        return decision
    if balance is None:
        decision["reason"] = (
            "bilancio idrico ignoto (pioggia passata e prevista mancanti): "
            "irrigazione non bloccata"
        )
        return decision
    decision["skip"] = balance >= threshold
    decision["reason"] = detail + (
        ": terreno abbastanza bagnato" if decision["skip"]
        else ": sotto soglia, irriga"
    )
    return decision


# -- anomalia portata / perdita ----------------------------------------
# Solo segnalazione (sensore/evento/notifica opzionale): nessuna
# chiusura automatica delle valvole oltre alle sicurezze esistenti.

def convert_flow_to_lpm(value, unit: str | None) -> float | None:
    """Portata istantanea -> L/min. Unità ignota = già L/min."""
    flow = _opt_float(value)
    if flow is None:
        return None
    factors = {
        "l/min": 1.0, "l/h": 1 / 60, "l/s": 60.0,
        "m³/h": 1000 / 60, "m3/h": 1000 / 60,
        "m³/min": 1000.0, "m3/min": 1000.0, "m³/s": 60000.0, "m3/s": 60000.0,
        "gal/min": 3.78541, "gal/h": 3.78541 / 60,
    }
    return round(flow * factors.get(str(unit or "").strip().lower(), 1.0), 3)


def convert_volume_to_litres(value, unit: str | None) -> float | None:
    """Consumo cumulativo -> litri. Unità ignota = già litri."""
    volume = _opt_float(value)
    if volume is None:
        return None
    factors = {
        "l": 1.0, "ml": 0.001, "m³": 1000.0, "m3": 1000.0,
        "gal": 3.78541, "ft³": 28.3168, "ft3": 28.3168,
    }
    return volume * factors.get(str(unit or "").strip().lower(), 1.0)


def convert_precipitation_to_mm(value, unit: str | None) -> float | None:
    """Pioggia passata -> mm. Unità ignota = già mm."""
    rain = _opt_float(value)
    if rain is None:
        return None
    factors = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4, "inch": 25.4}
    return round(rain * factors.get(str(unit or "").strip().lower(), 1.0), 2)


def convert_temperature_to_c(value, unit: str | None) -> float | None:
    temp = _opt_float(value)
    if temp is None:
        return None
    unit_norm = str(unit or "").strip().lower()
    if unit_norm in ("°f", "f", "fahrenheit"):
        return round((temp - 32.0) * 5 / 9, 1)
    if unit_norm in ("k", "kelvin"):
        return round(temp - 273.15, 1)
    return temp


def cumulative_flow_lpm(
    samples: list[tuple[float, float]], min_span_seconds: float = 30.0
) -> float | None:
    """Portata L/min da campioni (secondi, litri cumulativi).

    None se la finestra è troppo corta o il contatore è ripartito
    (delta negativo): meglio ignota che un numero inventato.
    """
    usable = [(float(t), float(v)) for t, v in samples or []]
    if len(usable) < 2:
        return None
    (t0, v0), (t1, v1) = usable[0], usable[-1]
    span = t1 - t0
    if span < float(min_span_seconds) or v1 < v0:
        return None
    return round((v1 - v0) / (span / 60.0), 3)


def flow_deviation(
    flow_lpm: float | None, expected_lpm: float | None, deviation_pct: float
) -> str | None:
    """'alta'/'bassa' se la portata devia oltre la soglia, else None.

    Portata attesa ignota o zero: nessun confronto inventato.
    """
    flow, expected = _opt_float(flow_lpm), _opt_float(expected_lpm)
    if flow is None or expected is None or expected <= 0:
        return None
    pct = max(0.0, _opt_float(deviation_pct) or 0.0)
    if flow > expected * (1 + pct / 100.0):
        return "alta"
    if flow < expected * (1 - pct / 100.0):
        return "bassa"
    return None


def evaluate_flow_anomalies(
    settings: dict,
    flow_lpm: float | None,
    expected_lpm: float | None = None,
    *,
    irrigating: bool = False,
    outside_cycle_minutes: float = 0.0,
    deviation_minutes: float = 0.0,
    continuous_minutes: float = 0.0,
    max_continuous_minutes: float = 0.0,
) -> list[dict]:
    """Anomalie attive [{type, reason, flow_lpm, expected_lpm}].

    Le durate sono quanto la condizione è già durata (le misura il
    motore): fuori ciclo e deviazione scattano solo oltre le soglie
    di conferma, così pressurizzazione e transitori non allarmano.
    """
    if not settings.get("flow_anomaly_enabled"):
        return []
    flow = _opt_float(flow_lpm)
    if flow is None:
        return []

    def num(key, default):
        value = _opt_float(settings.get(key))
        return float(default) if value is None else value

    idle_threshold = num("flow_idle_threshold_lpm", 0.5)
    idle_minutes = num("flow_idle_minutes", 5.0)
    deviation_pct = num("flow_deviation_pct", 50.0)
    grace_minutes = num("flow_grace_seconds", 60.0) / 60.0
    anomalies: list[dict] = []

    if (
        not irrigating
        and flow > idle_threshold
        and outside_cycle_minutes >= idle_minutes
    ):
        anomalies.append({
            "type": "flusso_fuori_ciclo",
            "reason": (
                f"flusso {_fmt_num(flow)} L/min fuori dal ciclo da "
                f"{_fmt_num(outside_cycle_minutes)} minuti "
                f"(soglia {_fmt_num(idle_threshold)} L/min per "
                f"{_fmt_num(idle_minutes)} minuti): possibile perdita"
            ),
            "flow_lpm": flow,
            "expected_lpm": None,
        })

    direction = flow_deviation(flow, expected_lpm, deviation_pct) \
        if irrigating else None
    if direction and deviation_minutes >= grace_minutes:
        anomalies.append({
            "type": "portata_anomala",
            "reason": (
                f"portata {direction}: {_fmt_num(flow)} L/min contro "
                f"{_fmt_num(expected_lpm)} L/min attesi dalle zone attive "
                f"(deviazione oltre {_fmt_num(deviation_pct)}% da "
                f"{_fmt_num(deviation_minutes)} minuti)"
            ),
            "flow_lpm": flow,
            "expected_lpm": _opt_float(expected_lpm),
        })

    max_continuous = _opt_float(max_continuous_minutes) or 0.0
    if (
        max_continuous > 0
        and flow > idle_threshold
        and continuous_minutes >= max_continuous
    ):
        anomalies.append({
            "type": "durata_eccessiva",
            "reason": (
                f"flusso continuo {_fmt_num(flow)} L/min da "
                f"{_fmt_num(continuous_minutes)} minuti "
                f"(limite {_fmt_num(max_continuous)} minuti)"
            ),
            "flow_lpm": flow,
            "expected_lpm": _opt_float(expected_lpm),
        })
    return anomalies
