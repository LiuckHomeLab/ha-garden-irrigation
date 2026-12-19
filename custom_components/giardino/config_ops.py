"""Operazioni di configurazione Giardino, pure e testabili fuori da HA.

Ogni funzione riceve la configurazione completa (dict serializzabile,
stessa forma salvata in config entry options dall'options flow), la
modifica in posto e la restituisce. Gli errori di validazione sollevano
ValueError con messaggio in italiano, mostrato all'utente dal servizio.

Chiavi cfg: notify_service, battery_entity, zones, schedules,
master_enabled, max_minutes_per_zone, weather_entity, rain_skip_enabled,
rain_forecast_mm, rain_forecast_hours, soil_moisture_entity,
soil_threshold_pct, rain_action, rain_postpone_hours (vedi const.py;
qui niente import
HA e niente import relativi, così i test lo caricano da solo).
"""

from __future__ import annotations

import copy
import re
import uuid

CONF_NOTIFY_SERVICE = "notify_service"
CONF_BATTERY_ENTITY = "battery_entity"
CONF_ZONES = "zones"
CONF_SCHEDULES = "schedules"
CONF_MAX_MINUTES = "max_minutes_per_zone"
CONF_WEATHER_ENTITY = "weather_entity"
CONF_RAIN_SKIP_ENABLED = "rain_skip_enabled"
CONF_RAIN_FORECAST_MM = "rain_forecast_mm"
CONF_RAIN_FORECAST_HOURS = "rain_forecast_hours"
CONF_SOIL_MOISTURE_ENTITY = "soil_moisture_entity"
CONF_SOIL_THRESHOLD_PCT = "soil_threshold_pct"
CONF_RAIN_ACTION = "rain_action"
CONF_RAIN_POSTPONE_HOURS = "rain_postpone_hours"
CONF_PRE_START_WARNING_MINUTES = "pre_start_warning_minutes"
CONF_PAUSE_TIMEOUT_MINUTES = "pause_timeout_minutes"
CONF_SEASON_RESET_MONTH = "season_reset_month"
CONF_WATER_BALANCE_ENABLED = "water_balance_enabled"
CONF_PAST_RAIN_ENTITY = "past_rain_entity"
CONF_TEMPERATURE_ENTITY = "temperature_entity"
CONF_BALANCE_THRESHOLD_MM = "balance_threshold_mm"
CONF_BALANCE_CAPACITY_MM = "balance_capacity_mm"
CONF_BALANCE_FORECAST_WEIGHT_PCT = "balance_forecast_weight_pct"
CONF_BALANCE_ET_FACTOR = "balance_et_factor"
CONF_BALANCE_LOOKBACK_DAYS = "balance_lookback_days"
CONF_FLOW_SENSOR_ENTITY = "flow_sensor_entity"
CONF_FLOW_SENSOR_TYPE = "flow_sensor_type"
CONF_FLOW_ANOMALY_ENABLED = "flow_anomaly_enabled"
CONF_FLOW_ANOMALY_NOTIFY = "flow_anomaly_notify"
CONF_FLOW_IDLE_THRESHOLD_LPM = "flow_idle_threshold_lpm"
CONF_FLOW_IDLE_MINUTES = "flow_idle_minutes"
CONF_FLOW_DEVIATION_PCT = "flow_deviation_pct"
CONF_FLOW_GRACE_SECONDS = "flow_grace_seconds"
CONF_FLOW_MAX_CONTINUOUS_MINUTES = "flow_max_continuous_minutes"
FLOW_SENSOR_TYPES = ("portata", "consumo")
FLOW_LPM = "flow_lpm"
# Sentinella: campo non passato (da non confondere con svuotato).
KEEP = object()
RAIN_ACTIONS = ("salta", "posticipa")

MODES = ("insieme", "sequenza")
_ENTITY_RE = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d(:[0-5]\d)?$")


def slug(name: str) -> str:
    result = re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")
    return result or uuid.uuid4().hex[:8]


def _zones(cfg: dict) -> list[dict]:
    cfg.setdefault(CONF_ZONES, [])
    return cfg[CONF_ZONES]


def _schedules(cfg: dict) -> list[dict]:
    cfg.setdefault(CONF_SCHEDULES, [])
    return cfg[CONF_SCHEDULES]


def _validate_valve(valve: str) -> str:
    valve = str(valve or "").strip()
    if not _ENTITY_RE.match(valve) or valve.split(".", 1)[0] not in ("valve", "switch"):
        raise ValueError(
            "Valvola non valida: serve un entity_id valve.* o switch.*"
        )
    return valve


def _validate_name(name: str) -> str:
    name = str(name or "").strip()
    if not name:
        raise ValueError("Il nome della zona non può essere vuoto")
    return name


def _validate_flow(flow_lpm) -> float | None:
    """Portata L/min opzionale: None/vuoto/0 = ignota (chiave omessa)."""
    if flow_lpm is None or flow_lpm == "":
        return None
    try:
        flow = float(flow_lpm)
    except (TypeError, ValueError):
        raise ValueError("Portata non valida: litri al minuto, vuoto se ignota") from None
    if flow == 0:
        return None
    if flow < 0 or flow > 500:
        raise ValueError("Portata: tra 0 e 500 L/min (vuoto o 0 se ignota)")
    return flow


def add_zone(cfg: dict, name: str, valve: str, flow_lpm=None) -> dict:
    name = _validate_name(name)
    valve = _validate_valve(valve)
    zones = _zones(cfg)
    zone_id, base, n = slug(name), slug(name), 2
    existing = {z["id"] for z in zones}
    while zone_id in existing:
        zone_id = f"{base}_{n}"
        n += 1
    zone = {"id": zone_id, "name": name, "valve": valve}
    flow = _validate_flow(flow_lpm)
    if flow is not None:
        zone[FLOW_LPM] = flow
    zones.append(zone)
    return zone


def update_zone(cfg: dict, zone_id: str, name: str, valve: str, flow_lpm=KEEP) -> dict:
    """Modifica nome/valvola/portata; l'id resta stabile.

    flow_lpm non passato (KEEP) lascia la portata com'è; None/vuoto/0
    la svuota davvero (portata ignota, chiave rimossa).
    """
    for zone in _zones(cfg):
        if zone["id"] == zone_id:
            zone["name"] = _validate_name(name)
            zone["valve"] = _validate_valve(valve)
            if flow_lpm is not KEEP:
                flow = _validate_flow(flow_lpm)
                if flow is None:
                    zone.pop(FLOW_LPM, None)
                else:
                    zone[FLOW_LPM] = flow
            return zone
    raise ValueError(f"Zona non trovata: {zone_id}")


def remove_zone(cfg: dict, zone_id: str) -> None:
    zones = _zones(cfg)
    if zone_id not in {z["id"] for z in zones}:
        raise ValueError(f"Zona non trovata: {zone_id}")
    cfg[CONF_ZONES] = [z for z in zones if z["id"] != zone_id]
    for schedule in _schedules(cfg):
        (schedule.get("zones") or {}).pop(zone_id, None)


def _validate_schedule(
    cfg: dict,
    time: str,
    weekdays,
    mode: str,
    zones: dict,
    enabled: bool,
) -> dict:
    time = str(time or "").strip()
    if not _TIME_RE.match(time):
        raise ValueError("Ora non valida: formato HH:MM")
    if mode not in MODES:
        raise ValueError(f"Modalità non valida: {mode} (insieme o sequenza)")
    try:
        days = sorted({int(d) for d in (weekdays or [])})
    except (TypeError, ValueError):
        raise ValueError("Giorni non validi: valori 0-6 (0=lunedì)") from None
    if any(d < 0 or d > 6 for d in days):
        raise ValueError("Giorni non validi: valori 0-6 (0=lunedì)")
    known = {z["id"] for z in _zones(cfg)}
    minutes: dict[str, float] = {}
    for zid, value in (zones or {}).items():
        if zid not in known:
            raise ValueError(f"Zona sconosciuta nell'orario: {zid}")
        try:
            value = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"Minuti non validi per la zona {zid}") from None
        if value < 0:
            raise ValueError("I minuti per zona non possono essere negativi")
        if value > 0:
            minutes[zid] = value
    if not minutes:
        raise ValueError("L'orario deve includere almeno una zona con minuti > 0")
    return {
        "time": time[:5],
        "weekdays": days,  # vuoto = tutti i giorni (logica esistente)
        "mode": mode,
        "enabled": bool(enabled),
        "zones": minutes,
    }


def add_schedule(
    cfg: dict, time: str, weekdays, mode: str, zones: dict, enabled: bool = True
) -> dict:
    schedule = {"id": uuid.uuid4().hex[:8]}
    schedule.update(_validate_schedule(cfg, time, weekdays, mode, zones, enabled))
    _schedules(cfg).append(schedule)
    return schedule


def update_schedule(
    cfg: dict,
    schedule_id: str,
    time: str,
    weekdays,
    mode: str,
    zones: dict,
    enabled: bool = True,
) -> dict:
    """Modifica un orario; l'id resta stabile."""
    validated = _validate_schedule(cfg, time, weekdays, mode, zones, enabled)
    for schedule in _schedules(cfg):
        if schedule["id"] == schedule_id:
            schedule.update(validated)
            return schedule
    raise ValueError(f"Orario non trovato: {schedule_id}")


def remove_schedule(cfg: dict, schedule_id: str) -> None:
    schedules = _schedules(cfg)
    if schedule_id not in {s["id"] for s in schedules}:
        raise ValueError(f"Orario non trovato: {schedule_id}")
    cfg[CONF_SCHEDULES] = [s for s in schedules if s["id"] != schedule_id]


def set_schedule_enabled(cfg: dict, schedule_id: str, enabled: bool) -> dict:
    for schedule in _schedules(cfg):
        if schedule["id"] == schedule_id:
            schedule["enabled"] = bool(enabled)
            return schedule
    raise ValueError(f"Orario non trovato: {schedule_id}")


def _validate_optional_entity(value, domain: str, label: str) -> str:
    value = str(value or "").strip()
    if value and (
        not _ENTITY_RE.match(value) or value.split(".", 1)[0] != domain
    ):
        raise ValueError(
            f"{label} non valida: serve un entity_id {domain}.*, "
            "vuoto per rimuoverla"
        )
    return value


def _validate_number(value, label: str, low: float, high: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} non valida") from None
    if number < low or number > high:
        raise ValueError(f"{label}: tra {_fmt(low)} e {_fmt(high)}")
    return number


def _fmt(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


def update_general(
    cfg: dict,
    notify_service: str | None = None,
    battery_entity: str | None = None,
    max_minutes_per_zone: float | None = None,
    weather_entity: str | None = None,
    rain_skip_enabled: bool | None = None,
    rain_forecast_mm: float | None = None,
    rain_forecast_hours: float | None = None,
    soil_moisture_entity: str | None = None,
    soil_threshold_pct: float | None = None,
    rain_action: str | None = None,
    rain_postpone_hours: float | None = None,
    pre_start_warning_minutes: float | None = None,
    pause_timeout_minutes: float | None = None,
    season_reset_month: float | None = None,
    water_balance_enabled: bool | None = None,
    past_rain_entity: str | None = None,
    temperature_entity: str | None = None,
    balance_threshold_mm: float | None = None,
    balance_capacity_mm: float | None = None,
    balance_forecast_weight_pct: float | None = None,
    balance_et_factor: float | None = None,
    balance_lookback_days: float | None = None,
    flow_sensor_entity: str | None = None,
    flow_sensor_type: str | None = None,
    flow_anomaly_enabled: bool | None = None,
    flow_anomaly_notify: bool | None = None,
    flow_idle_threshold_lpm: float | None = None,
    flow_idle_minutes: float | None = None,
    flow_deviation_pct: float | None = None,
    flow_grace_seconds: float | None = None,
    flow_max_continuous_minutes: float | None = None,
) -> None:
    """Aggiorna solo i campi passati; stringa vuota = campo svuotato."""
    if notify_service is not None:
        notify_service = str(notify_service).strip()
        if notify_service and not _ENTITY_RE.match(notify_service):
            raise ValueError(
                "Servizio notifiche non valido: formato dominio.servizio, "
                "vuoto per nessuna notifica"
            )
        cfg[CONF_NOTIFY_SERVICE] = notify_service
    if battery_entity is not None:
        battery_entity = str(battery_entity).strip()
        if battery_entity and (
            not _ENTITY_RE.match(battery_entity)
            or battery_entity.split(".", 1)[0] != "sensor"
        ):
            raise ValueError(
                "Sensore batteria non valido: serve un entity_id sensor.*, "
                "vuoto per rimuoverlo"
            )
        cfg[CONF_BATTERY_ENTITY] = battery_entity
    if max_minutes_per_zone is not None:
        try:
            value = float(max_minutes_per_zone)
        except (TypeError, ValueError):
            raise ValueError("Durata massima non valida") from None
        if value <= 0 or value > 480:
            raise ValueError("Durata massima per zona: tra 1 e 480 minuti")
        cfg[CONF_MAX_MINUTES] = value
    if weather_entity is not None:
        cfg[CONF_WEATHER_ENTITY] = _validate_optional_entity(
            weather_entity, "weather", "Entità meteo"
        )
    if rain_skip_enabled is not None:
        cfg[CONF_RAIN_SKIP_ENABLED] = bool(rain_skip_enabled)
    if rain_forecast_mm is not None:
        cfg[CONF_RAIN_FORECAST_MM] = _validate_number(
            rain_forecast_mm, "Soglia pioggia prevista (mm)", 0, 100
        )
    if rain_forecast_hours is not None:
        cfg[CONF_RAIN_FORECAST_HOURS] = _validate_number(
            rain_forecast_hours, "Finestra previsione (ore)", 1, 72
        )
    if soil_moisture_entity is not None:
        cfg[CONF_SOIL_MOISTURE_ENTITY] = _validate_optional_entity(
            soil_moisture_entity, "sensor", "Sensore umidità terreno"
        )
    if soil_threshold_pct is not None:
        cfg[CONF_SOIL_THRESHOLD_PCT] = _validate_number(
            soil_threshold_pct, "Soglia terreno bagnato (%)", 0, 100
        )
    if rain_action is not None:
        if rain_action not in RAIN_ACTIONS:
            raise ValueError(
                f"Azione pioggia non valida: {rain_action} (salta o posticipa)"
            )
        cfg[CONF_RAIN_ACTION] = rain_action
    if rain_postpone_hours is not None:
        cfg[CONF_RAIN_POSTPONE_HOURS] = _validate_number(
            rain_postpone_hours, "Posticipo pioggia (ore)", 1, 168
        )
    if pre_start_warning_minutes is not None:
        cfg[CONF_PRE_START_WARNING_MINUTES] = _validate_number(
            pre_start_warning_minutes, "Avviso prima dell'avvio (minuti)", 0, 60
        )
    if pause_timeout_minutes is not None:
        cfg[CONF_PAUSE_TIMEOUT_MINUTES] = _validate_number(
            pause_timeout_minutes, "Timeout pausa (minuti)", 0, 1440
        )
    if season_reset_month is not None:
        month = _validate_number(
            season_reset_month, "Mese reset stagione (0 = manuale)", 0, 12
        )
        if month != int(month):
            raise ValueError("Mese reset stagione: intero tra 0 e 12")
        cfg[CONF_SEASON_RESET_MONTH] = int(month)
    if water_balance_enabled is not None:
        cfg[CONF_WATER_BALANCE_ENABLED] = bool(water_balance_enabled)
    if past_rain_entity is not None:
        cfg[CONF_PAST_RAIN_ENTITY] = _validate_optional_entity(
            past_rain_entity, "sensor", "Sensore pioggia passata"
        )
    if temperature_entity is not None:
        cfg[CONF_TEMPERATURE_ENTITY] = _validate_optional_entity(
            temperature_entity, "sensor", "Sensore temperatura"
        )
    if balance_threshold_mm is not None:
        cfg[CONF_BALANCE_THRESHOLD_MM] = _validate_number(
            balance_threshold_mm, "Soglia bilancio idrico (mm)", 0, 100
        )
    if balance_capacity_mm is not None:
        cfg[CONF_BALANCE_CAPACITY_MM] = _validate_number(
            balance_capacity_mm, "Capacità terreno bilancio (mm)", 0, 200
        )
    if balance_forecast_weight_pct is not None:
        cfg[CONF_BALANCE_FORECAST_WEIGHT_PCT] = _validate_number(
            balance_forecast_weight_pct, "Peso pioggia prevista (%)", 0, 100
        )
    if balance_et_factor is not None:
        cfg[CONF_BALANCE_ET_FACTOR] = _validate_number(
            balance_et_factor, "Coefficiente ET", 0, 3
        )
    if balance_lookback_days is not None:
        cfg[CONF_BALANCE_LOOKBACK_DAYS] = _validate_number(
            balance_lookback_days, "Finestra bilancio (giorni)", 0, 14
        )
    if flow_sensor_entity is not None:
        cfg[CONF_FLOW_SENSOR_ENTITY] = _validate_optional_entity(
            flow_sensor_entity, "sensor", "Sensore portata/consumo"
        )
    if flow_sensor_type is not None:
        if flow_sensor_type not in FLOW_SENSOR_TYPES:
            raise ValueError(
                f"Tipo sensore portata non valido: {flow_sensor_type} "
                "(portata o consumo)"
            )
        cfg[CONF_FLOW_SENSOR_TYPE] = flow_sensor_type
    if flow_anomaly_enabled is not None:
        cfg[CONF_FLOW_ANOMALY_ENABLED] = bool(flow_anomaly_enabled)
    if flow_anomaly_notify is not None:
        cfg[CONF_FLOW_ANOMALY_NOTIFY] = bool(flow_anomaly_notify)
    if flow_idle_threshold_lpm is not None:
        cfg[CONF_FLOW_IDLE_THRESHOLD_LPM] = _validate_number(
            flow_idle_threshold_lpm, "Soglia flusso fuori ciclo (L/min)", 0, 500
        )
    if flow_idle_minutes is not None:
        cfg[CONF_FLOW_IDLE_MINUTES] = _validate_number(
            flow_idle_minutes, "Conferma flusso fuori ciclo (minuti)", 0, 1440
        )
    if flow_deviation_pct is not None:
        cfg[CONF_FLOW_DEVIATION_PCT] = _validate_number(
            flow_deviation_pct, "Deviazione portata anomala (%)", 0, 500
        )
    if flow_grace_seconds is not None:
        cfg[CONF_FLOW_GRACE_SECONDS] = _validate_number(
            flow_grace_seconds, "Grazia portata anomala (secondi)", 0, 3600
        )
    if flow_max_continuous_minutes is not None:
        cfg[CONF_FLOW_MAX_CONTINUOUS_MINUTES] = _validate_number(
            flow_max_continuous_minutes,
            "Flusso continuo massimo (minuti, 0 = tetto zona)", 0, 1440,
        )


def copy_config(cfg: dict) -> dict:
    return copy.deepcopy(cfg)
