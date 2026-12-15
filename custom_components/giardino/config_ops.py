"""Operazioni di configurazione Giardino, pure e testabili fuori da HA.

Ogni funzione riceve la configurazione completa (dict serializzabile,
stessa forma salvata in config entry options dall'options flow), la
modifica in posto e la restituisce. Gli errori di validazione sollevano
ValueError con messaggio in italiano, mostrato all'utente dal servizio.

Chiavi cfg: notify_service, battery_entity, zones, schedules,
master_enabled, max_minutes_per_zone (vedi const.py; qui niente import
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


def add_zone(cfg: dict, name: str, valve: str) -> dict:
    name = _validate_name(name)
    valve = _validate_valve(valve)
    zones = _zones(cfg)
    zone_id, base, n = slug(name), slug(name), 2
    existing = {z["id"] for z in zones}
    while zone_id in existing:
        zone_id = f"{base}_{n}"
        n += 1
    zone = {"id": zone_id, "name": name, "valve": valve}
    zones.append(zone)
    return zone


def update_zone(cfg: dict, zone_id: str, name: str, valve: str) -> dict:
    """Modifica nome/valvola; l'id resta stabile."""
    for zone in _zones(cfg):
        if zone["id"] == zone_id:
            zone["name"] = _validate_name(name)
            zone["valve"] = _validate_valve(valve)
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


def update_general(
    cfg: dict,
    notify_service: str | None = None,
    battery_entity: str | None = None,
    max_minutes_per_zone: float | None = None,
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


def copy_config(cfg: dict) -> dict:
    return copy.deepcopy(cfg)
