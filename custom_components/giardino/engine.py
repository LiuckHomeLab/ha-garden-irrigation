"""Motore di irrigazione Giardino: scheduler, sequenza/insieme, sicurezze."""

from __future__ import annotations

import datetime as dt
import logging
import time as time_mod
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_BATTERY_ENTITY,
    CONF_MASTER,
    CONF_MAX_MINUTES,
    CONF_NOTIFY_SERVICE,
    CONF_RAIN_ACTION,
    CONF_RAIN_FORECAST_HOURS,
    CONF_RAIN_FORECAST_MM,
    CONF_RAIN_POSTPONE_HOURS,
    CONF_RAIN_SKIP_ENABLED,
    CONF_SCHEDULES,
    CONF_SOIL_MOISTURE_ENTITY,
    CONF_SOIL_THRESHOLD_PCT,
    CONF_WEATHER_ENTITY,
    CONF_ZONES,
    DEFAULT_MAX_MINUTES,
    DEFAULT_RAIN_FORECAST_HOURS,
    DEFAULT_RAIN_FORECAST_MM,
    DEFAULT_RAIN_POSTPONE_HOURS,
    DEFAULT_SOIL_THRESHOLD_PCT,
    DOMAIN,
    EVENT_FINISHED,
    EVENT_INTERRUPTED,
    EVENT_SKIPPED,
    EVENT_STARTED,
    RAIN_ACTION_POSTPONE,
    RAIN_ACTION_SKIP,
    MODE_PARALLEL,
    STATE_DISABLED,
    STATE_PAUSED,
    STATE_POSTPONED,
    STATE_RUNNING,
    STATE_WAITING,
)
from .logic import (
    build_queue,
    due_schedules,
    evaluate_wet,
    forecast_precipitation_mm,
    next_run,
    total_duration_minutes,
)

_LOGGER = logging.getLogger(__name__)
TICK = dt.timedelta(seconds=5)


def effective_config(entry: ConfigEntry) -> dict[str, Any]:
    """Options contiene sempre la copia completa: un campo svuotato resta vuoto."""
    return {**entry.data, **entry.options}


class GiardinoEngine:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.cfg = effective_config(entry)
        self._store: Store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self.master: bool = bool(self.cfg.get(CONF_MASTER, True))
        self.cycle: dict[str, Any] | None = None  # ciclo in corso/in pausa
        self.postponed_until: dt.datetime | None = None
        self._postponed_schedule: dict | None = None
        self._fired: set[str] = set()
        self.last_skip: dict[str, Any] | None = None
        self._unsub = None
        self._last_tick = time_mod.monotonic()

    # -- proprietà -----------------------------------------------------
    @property
    def zones(self) -> list[dict]:
        return list(self.cfg.get(CONF_ZONES) or [])

    @property
    def schedules(self) -> list[dict]:
        return list(self.cfg.get(CONF_SCHEDULES) or [])

    @property
    def rain_settings(self) -> dict[str, Any]:
        """Impostazioni salto pioggia con default: config vecchie senza
        le nuove chiavi restano valide e con la funzione spenta."""
        cfg = self.cfg

        def num(key, default):
            value = cfg.get(key)
            try:
                return float(value) if value not in (None, "") else float(default)
            except (TypeError, ValueError):
                return float(default)

        return {
            CONF_WEATHER_ENTITY: cfg.get(CONF_WEATHER_ENTITY) or "",
            CONF_RAIN_SKIP_ENABLED: bool(cfg.get(CONF_RAIN_SKIP_ENABLED)),
            CONF_RAIN_FORECAST_MM: num(CONF_RAIN_FORECAST_MM, DEFAULT_RAIN_FORECAST_MM),
            CONF_RAIN_FORECAST_HOURS: num(CONF_RAIN_FORECAST_HOURS, DEFAULT_RAIN_FORECAST_HOURS),
            CONF_SOIL_MOISTURE_ENTITY: cfg.get(CONF_SOIL_MOISTURE_ENTITY) or "",
            CONF_SOIL_THRESHOLD_PCT: num(CONF_SOIL_THRESHOLD_PCT, DEFAULT_SOIL_THRESHOLD_PCT),
            CONF_RAIN_ACTION: (
                cfg.get(CONF_RAIN_ACTION)
                if cfg.get(CONF_RAIN_ACTION) in (RAIN_ACTION_SKIP, RAIN_ACTION_POSTPONE)
                else RAIN_ACTION_SKIP
            ),
            CONF_RAIN_POSTPONE_HOURS: num(CONF_RAIN_POSTPONE_HOURS, DEFAULT_RAIN_POSTPONE_HOURS),
        }

    @property
    def zones_by_id(self) -> dict[str, dict]:
        return {z["id"]: z for z in self.zones}

    @property
    def stato(self) -> str:
        if self.cycle:
            return STATE_PAUSED if self.cycle.get("paused") else STATE_RUNNING
        if not self.master:
            return STATE_DISABLED
        if self.postponed_until and self.postponed_until > dt_util.now():
            return STATE_POSTPONED
        return STATE_WAITING

    def prossima(self) -> tuple[dt.datetime, dict] | None:
        if self.postponed_until and self._postponed_schedule:
            return self.postponed_until, self._postponed_schedule
        return next_run(self.schedules, dt_util.now(), master_enabled=self.master)

    def tempo_rimanente_min(self) -> int:
        if not self.cycle:
            return 0
        secs = self._remaining_seconds()
        return int(round(secs / 60))

    def _remaining_seconds(self) -> float:
        if not self.cycle:
            return 0.0
        items = self.cycle["queue"]
        if self.cycle["mode"] == MODE_PARALLEL:
            return max((i["remaining"] for i in items), default=0.0)
        return sum(i["remaining"] for i in items)

    def zone_attive(self) -> list[dict]:
        if not self.cycle or self.cycle.get("paused"):
            return []
        return [i for i in self.cycle["queue"] if i.get("active")]

    # -- ciclo di vita -------------------------------------------------
    async def async_start(self) -> None:
        stored = await self._store.async_load() or {}
        self.master = bool(stored.get("master", self.master))
        self._fired = set(stored.get("fired") or [])
        self.last_skip = stored.get("last_skip") or None
        # Posticipo (manuale o pioggia) sopravvive al riavvio.
        postponed_raw = stored.get("postponed_until")
        if postponed_raw:
            try:
                postponed = dt.datetime.fromisoformat(postponed_raw)
            except ValueError:
                postponed = None
            schedule = next(
                (s for s in self.schedules
                 if s["id"] == stored.get("postponed_schedule_id")),
                None,
            )
            if postponed and schedule and postponed > dt_util.now():
                self.postponed_until = postponed
                self._postponed_schedule = schedule
        # Watchdog riavvio: ciclo interrotto da HA -> chiudi tutto, segnala.
        if stored.get("cycle"):
            _LOGGER.warning("Giardino: ciclo interrotto dal riavvio, chiudo le valvole")
            await self._close_all_valves()
            self.hass.bus.async_fire(EVENT_INTERRUPTED, {"motivo": "riavvio"})
            await self._notify("⚠️ Irrigazione", "Ciclo interrotto dal riavvio: valvole chiuse.")
        await self._save()
        self._last_tick = time_mod.monotonic()
        self._unsub = async_track_time_interval(self.hass, self._tick, TICK)
        self._emit()

    async def async_stop(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None
        await self._save()

    async def _save(self) -> None:
        await self._store.async_save(
            {
                "master": self.master,
                "fired": sorted(self._fired)[-50:],
                "last_skip": self.last_skip,
                "postponed_until": (
                    self.postponed_until.isoformat() if self.postponed_until else None
                ),
                "postponed_schedule_id": (
                    self._postponed_schedule["id"] if self._postponed_schedule else None
                ),
                "cycle": (
                    {
                        "label": self.cycle["label"],
                        "queue": [
                            {"zone_id": i["zone_id"], "valve": i["valve"]}
                            for i in self.cycle["queue"]
                        ],
                    }
                    if self.cycle
                    else None
                ),
            }
        )

    def _emit(self) -> None:
        async_dispatcher_send(self.hass, f"{DOMAIN}_update_{self.entry.entry_id}")

    # -- valvole -------------------------------------------------------
    async def _valve(self, entity_id: str, open_it: bool) -> None:
        if not entity_id:
            return
        domain = entity_id.split(".", 1)[0]
        if domain == "valve":
            service = "open_valve" if open_it else "close_valve"
        else:  # switch e simili
            service = "turn_on" if open_it else "turn_off"
        try:
            await self.hass.services.async_call(
                domain, service, {"entity_id": entity_id}, blocking=False
            )
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Giardino: comando valvola %s fallito", entity_id)

    async def _close_all_valves(self) -> None:
        for zone in self.zones:
            await self._valve(zone.get("valve", ""), False)

    async def _notify(self, title: str, message: str) -> None:
        service = (self.cfg.get(CONF_NOTIFY_SERVICE) or "").strip()
        if not service:
            return
        domain, _, name = service.partition(".")
        try:
            await self.hass.services.async_call(
                domain or "notify", name or service,
                {"title": title, "message": message}, blocking=False,
            )
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Giardino: notifica fallita")

    # -- comandi -------------------------------------------------------
    async def async_set_master(self, on: bool) -> None:
        self.master = on
        if not on and self.cycle:
            await self.async_annulla(notifica=False)
        await self._save()
        self._emit()

    async def _async_forecast_mm(self, weather_entity: str, hours: float) -> float | None:
        """Precipitazioni previste via weather.get_forecasts.

        Qualsiasi errore (servizio assente, entità senza previsioni)
        ritorna None: previsione ignota, non blocca l'irrigazione.
        """
        for forecast_type in ("hourly", "daily"):
            try:
                response = await self.hass.services.async_call(
                    "weather", "get_forecasts",
                    {"entity_id": weather_entity, "type": forecast_type},
                    blocking=True, return_response=True,
                )
            except Exception:  # noqa: BLE001
                _LOGGER.debug(
                    "Giardino: get_forecasts %s fallito per %s",
                    forecast_type, weather_entity, exc_info=True,
                )
                continue
            forecast = ((response or {}).get(weather_entity) or {}).get("forecast")
            mm = forecast_precipitation_mm(forecast, dt_util.now(), hours)
            if mm is not None:
                return mm
        return None

    async def _async_evaluate_wet(self) -> tuple[bool, str | None]:
        settings = self.rain_settings
        if not settings[CONF_RAIN_SKIP_ENABLED]:
            return False, None
        weather_state = None
        forecast_mm = None
        weather_entity = settings[CONF_WEATHER_ENTITY]
        if weather_entity:
            state = self.hass.states.get(weather_entity)
            if state and state.state not in ("unknown", "unavailable"):
                weather_state = state.state
                forecast_mm = await self._async_forecast_mm(
                    weather_entity, settings[CONF_RAIN_FORECAST_HOURS]
                )
            else:
                _LOGGER.debug(
                    "Giardino: entità meteo %s non disponibile, salto pioggia "
                    "valutato solo sul terreno", weather_entity,
                )
        soil_pct = None
        soil_entity = settings[CONF_SOIL_MOISTURE_ENTITY]
        if soil_entity:
            state = self.hass.states.get(soil_entity)
            if state and state.state not in ("unknown", "unavailable"):
                try:
                    soil_pct = float(state.state)
                except (TypeError, ValueError):
                    soil_pct = None
        return evaluate_wet(settings, weather_state, forecast_mm, soil_pct)

    async def _scheduled_start(self, schedule: dict, label: str) -> bool:
        """Avvio programmato con controllo pioggia/terreno.

        L'avvio manuale non passa da qui: non viene mai bloccato.
        """
        wet, reason = await self._async_evaluate_wet()
        if not wet:
            return await self._start(schedule, label=label)
        settings = self.rain_settings
        action = settings[CONF_RAIN_ACTION]
        now = dt_util.now()
        if action == RAIN_ACTION_POSTPONE:
            hours = settings[CONF_RAIN_POSTPONE_HOURS]
            self._postponed_schedule = schedule
            self.postponed_until = now + dt.timedelta(hours=hours)
            title = "⏭️ Irrigazione posticipata"
            message = (
                f"Orario {schedule['time']} posticipato di "
                f"{int(hours) if float(hours).is_integer() else hours} ore: {reason}."
            )
        else:
            title = "⏭️ Irrigazione saltata"
            message = f"Orario {schedule['time']} saltato: {reason}."
        self.last_skip = {
            "when": now.isoformat(),
            "reason": reason,
            "action": action,
            "schedule_id": schedule.get("id"),
            "schedule_time": schedule.get("time"),
            "postponed_until": (
                self.postponed_until.isoformat()
                if action == RAIN_ACTION_POSTPONE and self.postponed_until
                else None
            ),
        }
        _LOGGER.info("Giardino: %s", message)
        await self._notify(title, message)
        self.hass.bus.async_fire(
            EVENT_SKIPPED,
            {"action": action, "reason": reason, "schedule": schedule.get("time")},
        )
        await self._save()
        self._emit()
        return False

    async def async_avvia_orario(self, schedule_id: str | None = None) -> bool:
        schedule = None
        if schedule_id:
            schedule = next((s for s in self.schedules if s["id"] == schedule_id), None)
        elif self.schedules:
            nxt = self.prossima()
            schedule = nxt[1] if nxt else self.schedules[0]
        if not schedule:
            return False
        return await self._start(schedule, label=f"Orario {schedule['time']}")

    async def async_avvia_zona(self, zone_id: str, minutes: float) -> bool:
        zone = self.zones_by_id.get(zone_id)
        if not zone:
            return False
        schedule = {
            "id": "manuale", "time": dt_util.now().strftime("%H:%M"),
            "mode": "sequenza", "zones": {zone_id: minutes},
        }
        return await self._start(schedule, label=f"Manuale {zone['name']}")

    async def _start(self, schedule: dict, label: str) -> bool:
        if self.cycle:
            return False
        max_minutes = float(self.cfg.get(CONF_MAX_MINUTES) or DEFAULT_MAX_MINUTES)
        queue = build_queue(schedule, self.zones_by_id, max_minutes)
        if not queue:
            return False
        for item in queue:
            item["remaining"] = item["minutes"] * 60
            item["active"] = False
        self.cycle = {
            "label": label,
            "schedule_id": schedule.get("id"),
            "mode": schedule.get("mode", "sequenza"),
            "queue": queue,
            "paused": False,
            "started": dt_util.now().isoformat(),
            "total_seconds": total_duration_minutes(schedule) * 60,
        }
        self.postponed_until = None
        self._postponed_schedule = None
        await self._activate()
        nomi = ", ".join(i["name"] for i in queue)
        minuti = int(round(total_duration_minutes(schedule)))
        await self._notify(
            "▶️ Irrigazione avviata",
            f"{label}: {nomi} ({self.cycle['mode']}, {minuti} min).",
        )
        self.hass.bus.async_fire(EVENT_STARTED, {"label": label, "zone": nomi})
        await self._save()
        self._emit()
        return True

    async def _activate(self) -> None:
        """Apre le valvole che devono essere aperte ora."""
        if not self.cycle:
            return
        if self.cycle["mode"] == MODE_PARALLEL:
            targets = [i for i in self.cycle["queue"] if i["remaining"] > 0]
        else:
            targets = [next((i for i in self.cycle["queue"] if i["remaining"] > 0), None)]
            targets = [t for t in targets if t]
        for item in self.cycle["queue"]:
            should = item in targets and not self.cycle.get("paused")
            if should and not item["active"]:
                item["active"] = True
                await self._valve(item["valve"], True)
            elif not should and item["active"]:
                item["active"] = False
                await self._valve(item["valve"], False)

    async def async_pausa(self) -> None:
        if self.cycle and not self.cycle.get("paused"):
            self.cycle["paused"] = True
            await self._activate()
            self._emit()

    async def async_riprendi(self) -> None:
        if self.cycle and self.cycle.get("paused"):
            self.cycle["paused"] = False
            self._last_tick = time_mod.monotonic()
            await self._activate()
            self._emit()

    async def async_zona_successiva(self) -> None:
        if not self.cycle or self.cycle["mode"] == MODE_PARALLEL:
            return
        current = next((i for i in self.cycle["queue"] if i["remaining"] > 0), None)
        if current:
            current["remaining"] = 0
            await self._activate()
            self._emit()

    async def async_annulla(self, notifica: bool = True) -> None:
        if not self.cycle:
            self.postponed_until = None
            self._postponed_schedule = None
            await self._save()
            self._emit()
            return
        self.cycle = None
        await self._close_all_valves()
        if notifica:
            await self._notify("⏹️ Irrigazione annullata", "Valvole chiuse.")
        await self._save()
        self._emit()

    async def async_posticipa(self, minutes: int) -> None:
        """Posticipa il prossimo avvio programmato (o quello in attesa)."""
        nxt = self.prossima()
        if nxt:
            self._postponed_schedule = nxt[1]
        self.postponed_until = dt_util.now() + dt.timedelta(minutes=minutes)
        await self._save()
        self._emit()

    # -- tick ----------------------------------------------------------
    @callback
    def _tick(self, now: dt.datetime) -> None:
        self.hass.async_create_task(self._async_tick(now))

    async def _async_tick(self, now: dt.datetime) -> None:
        mono = time_mod.monotonic()
        elapsed = mono - self._last_tick
        self._last_tick = mono

        if self.cycle and not self.cycle.get("paused"):
            changed = False
            for item in self.cycle["queue"]:
                if item["active"] and item["remaining"] > 0:
                    item["remaining"] = max(0.0, item["remaining"] - elapsed)
                    if item["remaining"] == 0:
                        changed = True
            if all(i["remaining"] <= 0 for i in self.cycle["queue"]):
                label = self.cycle["label"]
                self.cycle = None
                await self._close_all_valves()
                await self._notify("✅ Irrigazione finita", f"{label} completata.")
                self.hass.bus.async_fire(EVENT_FINISHED, {"label": label})
                await self._save()
            elif changed:
                await self._activate()
            self._emit()
            return

        if self.cycle:  # in pausa: niente scheduler
            return

        # Avvio posticipato scaduto
        if self.postponed_until and now >= self.postponed_until:
            schedule = self._postponed_schedule
            self.postponed_until = None
            self._postponed_schedule = None
            if schedule and self.master:
                await self._scheduled_start(
                    schedule, label=f"Orario {schedule['time']} (posticipato)"
                )
            self._emit()
            return

        if not self.master or self.postponed_until:
            return
        for schedule in due_schedules(self.schedules, now, self._fired):
            self._fired.add(f"{now.date().isoformat()}:{schedule['id']}")
            await self._save()
            await self._scheduled_start(schedule, label=f"Orario {schedule['time']}")
            break

    # -- attributi per sensori/card ------------------------------------
    def attributes(self) -> dict[str, Any]:
        nxt = self.prossima()
        zone_info = []
        for zone in self.zones:
            valve_state = self.hass.states.get(zone.get("valve", ""))
            active = any(i["zone_id"] == zone["id"] for i in self.zone_attive())
            zone_info.append(
                {
                    "id": zone["id"],
                    "name": zone["name"],
                    "valve": zone.get("valve", ""),
                    "valve_state": valve_state.state if valve_state else "unknown",
                    "active": active,
                }
            )
        progress = None
        if self.cycle and self.cycle["total_seconds"]:
            progress = round(
                100 * (1 - self._remaining_seconds() / self.cycle["total_seconds"])
            )
        # Zona corrente anche in pausa (zone_attive è vuota in pausa).
        zona_corrente: list[str] = []
        if self.cycle:
            remaining = [i for i in self.cycle["queue"] if i["remaining"] > 0]
            if self.cycle["mode"] == MODE_PARALLEL:
                zona_corrente = [i["name"] for i in remaining]
            elif remaining:
                zona_corrente = [remaining[0]["name"]]
        return {
            "master_enabled": self.master,
            "zone": zone_info,
            "zone_attive": [i["name"] for i in self.zone_attive()],
            "zona_corrente": zona_corrente,
            "tempo_rimanente_minuti": self.tempo_rimanente_min(),
            "progresso_pct": progress,
            "ciclo": self.cycle["label"] if self.cycle else None,
            "modalita": self.cycle["mode"] if self.cycle else None,
            "prossima_irrigazione": nxt[0].isoformat() if nxt else None,
            "prossimo_orario": (
                {
                    "id": nxt[1]["id"],
                    "time": nxt[1]["time"],
                    "mode": nxt[1].get("mode", "sequenza"),
                    "durata_totale_minuti": total_duration_minutes(nxt[1]),
                }
                if nxt
                else None
            ),
            "orari": [
                {
                    "id": s["id"], "time": s["time"],
                    "weekdays": s.get("weekdays") or [],
                    "mode": s.get("mode", "sequenza"),
                    "enabled": s.get("enabled", True),
                    "durata_totale_minuti": total_duration_minutes(s),
                    # Minuti per nome zona (compatibilità) e per zone_id
                    # (serve alla configurazione in plancia).
                    "zone": {
                        self.zones_by_id.get(zid, {}).get("name", zid): m
                        for zid, m in (s.get("zones") or {}).items() if m
                    },
                    "zone_minuti": {
                        zid: m
                        for zid, m in (s.get("zones") or {}).items() if m
                    },
                }
                for s in self.schedules
            ],
            "battery_entity": self.cfg.get(CONF_BATTERY_ENTITY) or None,
            # Valore reale configurato: vuoto = nessuna notifica.
            "notify_service": self.cfg.get(CONF_NOTIFY_SERVICE) or "",
            "max_minutes_per_zone": float(
                self.cfg.get(CONF_MAX_MINUTES) or DEFAULT_MAX_MINUTES
            ),
            # Salto pioggia/terreno: impostazioni per la card + ultimo salto.
            **self.rain_settings,
            "salto_pioggia_attivo": self.rain_settings[CONF_RAIN_SKIP_ENABLED],
            "ultimo_salto": self.last_skip,
        }
