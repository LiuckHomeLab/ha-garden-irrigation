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
    CONF_BALANCE_CAPACITY_MM,
    CONF_BALANCE_ET_FACTOR,
    CONF_BALANCE_FORECAST_WEIGHT_PCT,
    CONF_BALANCE_LOOKBACK_DAYS,
    CONF_BALANCE_THRESHOLD_MM,
    CONF_BATTERY_ENTITY,
    CONF_FLOW_ANOMALY_ENABLED,
    CONF_FLOW_ANOMALY_NOTIFY,
    CONF_FLOW_DEVIATION_PCT,
    CONF_FLOW_GRACE_SECONDS,
    CONF_FLOW_IDLE_MINUTES,
    CONF_FLOW_IDLE_THRESHOLD_LPM,
    CONF_FLOW_MAX_CONTINUOUS_MINUTES,
    CONF_FLOW_SENSOR_ENTITY,
    CONF_FLOW_SENSOR_TYPE,
    CONF_PAST_RAIN_ENTITY,
    CONF_TEMPERATURE_ENTITY,
    CONF_WATER_BALANCE_ENABLED,
    CONF_MASTER,
    CONF_MAX_MINUTES,
    CONF_NOTIFY_SERVICE,
    CONF_PAUSE_TIMEOUT_MINUTES,
    CONF_PRE_START_WARNING_MINUTES,
    CONF_RAIN_ACTION,
    CONF_RAIN_FORECAST_HOURS,
    CONF_RAIN_FORECAST_MM,
    CONF_RAIN_POSTPONE_HOURS,
    CONF_RAIN_SKIP_ENABLED,
    CONF_SCHEDULES,
    CONF_SEASON_RESET_MONTH,
    CONF_SOIL_MOISTURE_ENTITY,
    CONF_SOIL_THRESHOLD_PCT,
    CONF_WEATHER_ENTITY,
    CONF_ZONES,
    DEFAULT_BALANCE_CAPACITY_MM,
    DEFAULT_BALANCE_ET_FACTOR,
    DEFAULT_BALANCE_FORECAST_WEIGHT_PCT,
    DEFAULT_BALANCE_LOOKBACK_DAYS,
    DEFAULT_BALANCE_THRESHOLD_MM,
    DEFAULT_FLOW_DEVIATION_PCT,
    DEFAULT_FLOW_GRACE_SECONDS,
    DEFAULT_FLOW_IDLE_MINUTES,
    DEFAULT_FLOW_IDLE_THRESHOLD_LPM,
    DEFAULT_FLOW_MAX_CONTINUOUS_MINUTES,
    DEFAULT_FLOW_SENSOR_TYPE,
    DEFAULT_MAX_MINUTES,
    DEFAULT_PAUSE_TIMEOUT_MINUTES,
    DEFAULT_PRE_START_WARNING_MINUTES,
    DEFAULT_RAIN_FORECAST_HOURS,
    DEFAULT_RAIN_FORECAST_MM,
    DEFAULT_RAIN_POSTPONE_HOURS,
    DEFAULT_SEASON_RESET_MONTH,
    DEFAULT_SOIL_THRESHOLD_PCT,
    DOMAIN,
    FLOW_SENSOR_FLOW,
    FLOW_SENSOR_TOTAL,
    EVENT_FINISHED,
    EVENT_FLOW_ANOMALY,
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
    convert_flow_to_lpm,
    convert_precipitation_to_mm,
    convert_temperature_to_c,
    convert_volume_to_litres,
    cumulative_flow_lpm,
    evaluate_flow_anomalies,
    evaluate_water_balance,
    flow_deviation,
    forecast_temperature_c,
    due_schedules,
    empty_season,
    estimate_litres,
    evaluate_wet,
    forecast_precipitation_mm,
    next_run,
    normalize_season,
    queue_estimate_litres,
    record_cycle,
    reset_season,
    schedule_estimate_litres,
    season_litres_complete,
    season_reset_due,
    total_duration_minutes,
    zone_flow_lpm,
)

_LOGGER = logging.getLogger(__name__)
TICK = dt.timedelta(seconds=5)


def _fmt_litres(value: float) -> str:
    text = f"{float(value):.1f}"
    return text[:-2] if text.endswith(".0") else text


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
        self.pending_until: dt.datetime | None = None
        self._pending_schedule: dict | None = None
        self._fired: set[str] = set()
        self.last_skip: dict[str, Any] | None = None
        self.last_decision: dict[str, Any] | None = None
        self.last_anomaly: dict[str, Any] | None = None
        self._last_balance_eval = 0.0
        # Monitoraggio portata: valori correnti e inizio condizioni.
        self.flow_lpm: float | None = None
        self.flow_expected_lpm: float | None = None
        self.anomalies: list[dict[str, Any]] = []
        self._flow_since: float | None = None
        self._outside_flow_since: float | None = None
        self._deviation_since: float | None = None
        self._flow_samples: list[tuple[float, float]] = []
        self.season: dict[str, Any] = empty_season()
        self._unsub = None
        self._unsub_action = None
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
            CONF_WATER_BALANCE_ENABLED: bool(cfg.get(CONF_WATER_BALANCE_ENABLED)),
            CONF_PAST_RAIN_ENTITY: cfg.get(CONF_PAST_RAIN_ENTITY) or "",
            CONF_TEMPERATURE_ENTITY: cfg.get(CONF_TEMPERATURE_ENTITY) or "",
            CONF_BALANCE_THRESHOLD_MM: num(
                CONF_BALANCE_THRESHOLD_MM, DEFAULT_BALANCE_THRESHOLD_MM
            ),
            CONF_BALANCE_CAPACITY_MM: num(
                CONF_BALANCE_CAPACITY_MM, DEFAULT_BALANCE_CAPACITY_MM
            ),
            CONF_BALANCE_FORECAST_WEIGHT_PCT: num(
                CONF_BALANCE_FORECAST_WEIGHT_PCT,
                DEFAULT_BALANCE_FORECAST_WEIGHT_PCT,
            ),
            CONF_BALANCE_ET_FACTOR: num(
                CONF_BALANCE_ET_FACTOR, DEFAULT_BALANCE_ET_FACTOR
            ),
            CONF_BALANCE_LOOKBACK_DAYS: num(
                CONF_BALANCE_LOOKBACK_DAYS, DEFAULT_BALANCE_LOOKBACK_DAYS
            ),
        }

    @property
    def flow_settings(self) -> dict[str, Any]:
        """Impostazioni anomalia portata con default (spenta se assente)."""
        cfg = self.cfg

        def num(key, default):
            value = cfg.get(key)
            try:
                return float(value) if value not in (None, "") else float(default)
            except (TypeError, ValueError):
                return float(default)

        sensor_type = cfg.get(CONF_FLOW_SENSOR_TYPE)
        return {
            CONF_FLOW_SENSOR_ENTITY: cfg.get(CONF_FLOW_SENSOR_ENTITY) or "",
            CONF_FLOW_SENSOR_TYPE: (
                sensor_type
                if sensor_type in (FLOW_SENSOR_FLOW, FLOW_SENSOR_TOTAL)
                else DEFAULT_FLOW_SENSOR_TYPE
            ),
            CONF_FLOW_ANOMALY_ENABLED: bool(cfg.get(CONF_FLOW_ANOMALY_ENABLED)),
            # Notifica opzionale: spenta solo se disattivata esplicitamente;
            # senza notify_service configurato non parte comunque nulla.
            CONF_FLOW_ANOMALY_NOTIFY: cfg.get(CONF_FLOW_ANOMALY_NOTIFY) is not False,
            CONF_FLOW_IDLE_THRESHOLD_LPM: num(
                CONF_FLOW_IDLE_THRESHOLD_LPM, DEFAULT_FLOW_IDLE_THRESHOLD_LPM
            ),
            CONF_FLOW_IDLE_MINUTES: num(
                CONF_FLOW_IDLE_MINUTES, DEFAULT_FLOW_IDLE_MINUTES
            ),
            CONF_FLOW_DEVIATION_PCT: num(
                CONF_FLOW_DEVIATION_PCT, DEFAULT_FLOW_DEVIATION_PCT
            ),
            CONF_FLOW_GRACE_SECONDS: num(
                CONF_FLOW_GRACE_SECONDS, DEFAULT_FLOW_GRACE_SECONDS
            ),
            CONF_FLOW_MAX_CONTINUOUS_MINUTES: num(
                CONF_FLOW_MAX_CONTINUOUS_MINUTES,
                DEFAULT_FLOW_MAX_CONTINUOUS_MINUTES,
            ),
        }

    @property
    def pre_start_warning_minutes(self) -> float:
        value = self.cfg.get(CONF_PRE_START_WARNING_MINUTES)
        try:
            return max(0.0, float(value)) if value is not None else float(DEFAULT_PRE_START_WARNING_MINUTES)
        except (TypeError, ValueError):
            return float(DEFAULT_PRE_START_WARNING_MINUTES)

    @property
    def pause_timeout_minutes(self) -> float:
        value = self.cfg.get(CONF_PAUSE_TIMEOUT_MINUTES)
        try:
            return max(0.0, float(value)) if value is not None else float(DEFAULT_PAUSE_TIMEOUT_MINUTES)
        except (TypeError, ValueError):
            return float(DEFAULT_PAUSE_TIMEOUT_MINUTES)

    @property
    def season_reset_month(self) -> int:
        """Mese del reset stagionale automatico (0 = solo manuale)."""
        try:
            month = int(float(self.cfg.get(CONF_SEASON_RESET_MONTH)))
        except (TypeError, ValueError):
            return DEFAULT_SEASON_RESET_MONTH
        return month if 0 <= month <= 12 else DEFAULT_SEASON_RESET_MONTH

    @property
    def zones_by_id(self) -> dict[str, dict]:
        return {z["id"]: z for z in self.zones}

    @property
    def stato(self) -> str:
        if self.cycle:
            return STATE_PAUSED if self.cycle.get("paused") else STATE_RUNNING
        if not self.master:
            return STATE_DISABLED
        if (self.pending_until and self.pending_until > dt_util.now()) or (
            self.postponed_until and self.postponed_until > dt_util.now()
        ):
            return STATE_POSTPONED
        return STATE_WAITING

    def prossima(self) -> tuple[dt.datetime, dict] | None:
        if self.pending_until and self._pending_schedule:
            return self.pending_until, self._pending_schedule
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
        self.last_decision = stored.get("last_decision") or None
        self.last_anomaly = stored.get("last_anomaly") or None
        self.season = normalize_season(
            stored.get("season"), started=dt_util.now().isoformat()
        )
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
        pending_raw = stored.get("pending_until")
        if pending_raw:
            try:
                pending = dt.datetime.fromisoformat(pending_raw)
            except ValueError:
                pending = None
            schedule = next(
                (s for s in self.schedules
                 if s["id"] == stored.get("pending_schedule_id")),
                None,
            )
            if pending and schedule and pending > dt_util.now() and self.master:
                self.pending_until = pending
                self._pending_schedule = schedule
        # Watchdog riavvio: come il vecchio package, chiudi sempre tutte
        # le valvole all'avvio, anche senza un ciclo memorizzato.
        await self._close_all_valves()
        if stored.get("cycle") and stored["cycle"].get("paused"):
            # In pausa i minuti effettivi salvati sono esatti: registrali.
            # In corso al riavvio invece sono ignoti: non inventarli.
            record_cycle(
                self.season,
                [
                    {
                        "zone_id": i["zone_id"],
                        "name": self.zones_by_id.get(i["zone_id"], {}).get(
                            "name", i["zone_id"]
                        ),
                        "minutes": float(i.get("active_seconds") or 0) / 60,
                        "flow_lpm": zone_flow_lpm(
                            self.zones_by_id.get(i["zone_id"])
                        ),
                    }
                    for i in stored["cycle"].get("queue") or []
                ],
                when=dt_util.now().isoformat(),
                label=stored["cycle"].get("label") or "Ciclo",
                completed=False,
            )
        if stored.get("cycle"):
            _LOGGER.warning("Giardino: ciclo interrotto dal riavvio, valvole chiuse")
            self.hass.bus.async_fire(EVENT_INTERRUPTED, {"motivo": "riavvio"})
            await self._notify("⚠️ Irrigazione", "Ciclo interrotto dal riavvio: valvole chiuse.")
        await self._maybe_auto_reset_season()
        await self._save()
        self._last_tick = time_mod.monotonic()
        self._unsub = async_track_time_interval(self.hass, self._tick, TICK)
        self._unsub_action = self.hass.bus.async_listen(
            "mobile_app_notification_action", self._notification_action
        )
        self._emit()

    async def async_stop(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None
        if self._unsub_action:
            self._unsub_action()
            self._unsub_action = None
        await self._save()

    async def _save(self) -> None:
        await self._store.async_save(
            {
                "master": self.master,
                "fired": sorted(self._fired)[-50:],
                "last_skip": self.last_skip,
                "last_decision": self.last_decision,
                "last_anomaly": self.last_anomaly,
                "season": self.season,
                "postponed_until": (
                    self.postponed_until.isoformat() if self.postponed_until else None
                ),
                "postponed_schedule_id": (
                    self._postponed_schedule["id"] if self._postponed_schedule else None
                ),
                "pending_until": (
                    self.pending_until.isoformat() if self.pending_until else None
                ),
                "pending_schedule_id": (
                    self._pending_schedule["id"] if self._pending_schedule else None
                ),
                "cycle": (
                    {
                        "label": self.cycle["label"],
                        "paused": bool(self.cycle.get("paused")),
                        "queue": [
                            {
                                "zone_id": i["zone_id"],
                                "valve": i["valve"],
                                "active_seconds": i.get("active_seconds", 0),
                            }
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

    async def _notify(
        self, title: str, message: str, data: dict[str, Any] | None = None
    ) -> None:
        service = (self.cfg.get(CONF_NOTIFY_SERVICE) or "").strip()
        if not service:
            return
        domain, _, name = service.partition(".")
        try:
            await self.hass.services.async_call(
                domain or "notify", name or service,
                {
                    "title": title,
                    "message": message,
                    **({"data": data} if data else {}),
                },
                blocking=False,
            )
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Giardino: notifica fallita")

    # -- stagione ------------------------------------------------------
    def _finalize_cycle(self, completed: bool) -> dict | None:
        """Registra minuti effettivi e litri stimati del ciclo in chiusura."""
        if not self.cycle or self.cycle.get("stats_recorded"):
            return None
        self.cycle["stats_recorded"] = True
        return record_cycle(
            self.season,
            [
                {
                    "zone_id": i["zone_id"],
                    "name": i["name"],
                    "minutes": float(i.get("active_seconds") or 0) / 60,
                    "flow_lpm": i.get("flow_lpm"),
                }
                for i in self.cycle["queue"]
            ],
            when=dt_util.now().isoformat(),
            label=self.cycle["label"],
            completed=completed,
        )

    async def async_reset_stagione(self) -> None:
        """Reset manuale del riepilogo stagionale (la stagione chiusa
        resta come istantanea `previous` negli attributi)."""
        self.season = reset_season(self.season, dt_util.now().isoformat())
        await self._save()
        self._emit()

    async def _maybe_auto_reset_season(self) -> bool:
        if self.cycle:
            return False
        if not season_reset_due(
            self.season, dt_util.now().date(), self.season_reset_month
        ):
            return False
        _LOGGER.info("Giardino: reset stagionale automatico")
        self.season = reset_season(self.season, dt_util.now().isoformat())
        await self._save()
        self._emit()
        return True

    def season_litres_known(self) -> bool:
        """Litri stagionali sensati: portata nota ora o in passato."""
        if float(self.season.get("litres_known_minutes") or 0) > 0:
            return True
        return any(zone_flow_lpm(z) is not None for z in self.zones)

    # -- comandi -------------------------------------------------------
    async def async_set_master(self, on: bool) -> None:
        self.master = on
        if not on:
            self.pending_until = None
            self._pending_schedule = None
            self.postponed_until = None
            self._postponed_schedule = None
            if self.cycle:
                await self.async_annulla(notifica=False)
        await self._save()
        self._emit()

    async def _async_forecast_data(
        self, weather_entity: str, hours: float
    ) -> tuple[float | None, float | None]:
        """(precipitazioni mm, temperatura media °C) previste.

        Qualsiasi errore (servizio assente, entità senza previsioni)
        ritorna (None, None): previsione ignota, non blocca nulla.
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
            temp = forecast_temperature_c(forecast, dt_util.now(), hours)
            if mm is not None or temp is not None:
                return mm, temp
        return None, None

    def _numeric_state(self, entity_id: str) -> tuple[float, str | None] | None:
        """(valore, unità) di un sensore, o None se assente/non numerico."""
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        if state is None or state.state in ("unknown", "unavailable"):
            return None
        try:
            value = float(state.state)
        except (TypeError, ValueError):
            return None
        return value, state.attributes.get("unit_of_measurement")

    async def _async_evaluate_wet(self) -> tuple[bool, str | None]:
        """Decisione salto/posticipo per un avvio programmato.

        Con il bilancio idrico attivo decide il modello (pioggia passata
        e prevista, ET stimata, umidità); altrimenti la regola storica
        pioggia/terreno, invariata. L'avvio manuale non passa da qui.
        """
        settings = self.rain_settings
        balance_enabled = settings[CONF_WATER_BALANCE_ENABLED]
        if not settings[CONF_RAIN_SKIP_ENABLED] and not balance_enabled:
            return False, None
        weather_state = None
        forecast_mm = None
        forecast_temp = None
        weather_temp = None
        weather_entity = settings[CONF_WEATHER_ENTITY]
        if weather_entity:
            state = self.hass.states.get(weather_entity)
            if state and state.state not in ("unknown", "unavailable"):
                weather_state = state.state
                weather_temp = convert_temperature_to_c(
                    state.attributes.get("temperature"),
                    state.attributes.get("temperature_unit"),
                )
                forecast_mm, forecast_temp = await self._async_forecast_data(
                    weather_entity, settings[CONF_RAIN_FORECAST_HOURS]
                )
            else:
                _LOGGER.debug(
                    "Giardino: entità meteo %s non disponibile, salto pioggia "
                    "valutato solo sul terreno", weather_entity,
                )
        soil_reading = self._numeric_state(settings[CONF_SOIL_MOISTURE_ENTITY])
        soil_pct = soil_reading[0] if soil_reading else None
        if not balance_enabled:
            return evaluate_wet(settings, weather_state, forecast_mm, soil_pct)
        past_reading = self._numeric_state(settings[CONF_PAST_RAIN_ENTITY])
        past_rain_mm = (
            convert_precipitation_to_mm(*past_reading) if past_reading else None
        )
        temp_reading = self._numeric_state(settings[CONF_TEMPERATURE_ENTITY])
        temp_c = (
            convert_temperature_to_c(*temp_reading) if temp_reading
            else weather_temp if weather_temp is not None else forecast_temp
        )
        decision = evaluate_water_balance(
            settings, weather_state, past_rain_mm, forecast_mm, soil_pct, temp_c
        )
        decision["when"] = dt_util.now().isoformat()
        decision["azione"] = settings[CONF_RAIN_ACTION]
        self.last_decision = decision
        self._last_balance_eval = time_mod.monotonic()
        return bool(decision["skip"]), decision["reason"] if decision["skip"] else None

    @callback
    def _notification_action(self, event) -> None:
        action = str((event.data or {}).get("action") or "")
        # Azioni nuove e quelle del vecchio package YAML.
        aliases = {
            "GIARDINO_AVVIA": "avvia", "IRRIGAZIONE_AVVIA": "avvia",
            "GIARDINO_RIPRENDI": "riprendi", "IRRIGAZIONE_RIPRENDI": "riprendi",
            "GIARDINO_ANNULLA": "annulla", "IRRIGAZIONE_ANNULLA": "annulla",
            "GIARDINO_POSPONI10": "posponi10", "IRRIGAZIONE_POSPONI10": "posponi10",
            "GIARDINO_POSPONI30": "posponi30", "IRRIGAZIONE_POSPONI30": "posponi30",
        }
        command = aliases.get(action)
        if command:
            self.hass.async_create_task(self._async_notification_action(command))

    async def _async_notification_action(self, command: str) -> None:
        if command == "avvia":
            if self.pending_until and self._pending_schedule:
                schedule = self._pending_schedule
                self.pending_until = None
                self._pending_schedule = None
                await self._start(schedule, label=f"Orario {schedule['time']}")
            elif self.postponed_until and self._postponed_schedule:
                schedule = self._postponed_schedule
                self.postponed_until = None
                self._postponed_schedule = None
                await self._start(schedule, label=f"Orario {schedule['time']}")
        elif command == "riprendi":
            await self.async_riprendi()
        elif command == "annulla":
            await self.async_annulla()
        elif command == "posponi10":
            await self.async_posticipa(10)
        elif command == "posponi30":
            await self.async_posticipa(30)

    async def _pending_start(self, schedule: dict, label: str) -> bool:
        """Avviso pre-avvio del vecchio package, con azioni in notifica."""
        warning = self.pre_start_warning_minutes
        if warning <= 0:
            return await self._scheduled_start(schedule, label=label)
        self._pending_schedule = schedule
        self.pending_until = dt_util.now() + dt.timedelta(minutes=warning)
        minuti = int(warning) if float(warning).is_integer() else warning
        await self._notify(
            "🌱 Irrigazione programmata",
            f"È ora di irrigare. Avvio automatico tra {minuti} minuti "
            "se non intervieni.",
            data={
                "tag": "giardino_irrigazione",
                "actions": [
                    {"action": "GIARDINO_AVVIA", "title": "▶ Avvia ora"},
                    {"action": "GIARDINO_POSPONI10", "title": "⏱ +10 minuti"},
                    {"action": "GIARDINO_POSPONI30", "title": "⏱ +30 minuti"},
                    {"action": "GIARDINO_ANNULLA", "title": "❌ Annulla"},
                ],
            },
        )
        await self._save()
        self._emit()
        return True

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
            item["active_seconds"] = 0.0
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
        self.pending_until = None
        self._pending_schedule = None
        await self._activate()
        nomi = ", ".join(i["name"] for i in queue)
        minuti = int(round(total_duration_minutes(schedule)))
        litri = queue_estimate_litres(queue)
        await self._notify(
            "▶️ Irrigazione avviata",
            f"{label}: {nomi} ({self.cycle['mode']}, {minuti} min"
            + (f", ~{_fmt_litres(litri)} L stimati" if litri is not None else "")
            + ").",
        )
        event_data: dict[str, Any] = {"label": label, "zone": nomi}
        if litri is not None:
            event_data["litri_stimati"] = litri
        self.hass.bus.async_fire(EVENT_STARTED, event_data)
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
                item["opened_at"] = dt_util.now().isoformat()
                await self._valve(item["valve"], True)
            elif not should and item["active"]:
                item["active"] = False
                item.pop("opened_at", None)
                await self._valve(item["valve"], False)

    async def async_pausa(self, motivo: str | None = None) -> None:
        if self.cycle and not self.cycle.get("paused"):
            self.cycle["paused"] = True
            self.cycle["paused_at"] = dt_util.now().isoformat()
            await self._activate()
            zone = ", ".join(self.attributes()["zona_corrente"]) or "ciclo"
            await self._notify(
                "⏸️ Irrigazione in pausa",
                f"{motivo + '. ' if motivo else ''}{zone} sospesa. "
                f"Restano {self.tempo_rimanente_min()} minuti.",
                data={
                    "tag": "giardino_irrigazione",
                    "actions": [
                        {"action": "GIARDINO_RIPRENDI", "title": "▶ Riprendi"},
                        {"action": "GIARDINO_ANNULLA", "title": "❌ Annulla"},
                    ],
                },
            )
            await self._save()
            self._emit()

    async def async_riprendi(self) -> None:
        if self.cycle and self.cycle.get("paused"):
            self.cycle["paused"] = False
            self.cycle.pop("paused_at", None)
            self._last_tick = time_mod.monotonic()
            await self._activate()
            zone = ", ".join(self.attributes()["zona_corrente"]) or "ciclo"
            await self._notify(
                "▶️ Irrigazione ripresa",
                f"Ripresa {zone}. Restano {self.tempo_rimanente_min()} minuti.",
            )
            await self._save()
            self._emit()

    async def async_zona_successiva(self) -> None:
        if not self.cycle or self.cycle["mode"] == MODE_PARALLEL:
            return
        current = next((i for i in self.cycle["queue"] if i["remaining"] > 0), None)
        if current:
            current["remaining"] = 0
            await self._activate()
            self._emit()

    async def async_annulla(
        self, notifica: bool = True, messaggio: str = "Valvole chiuse."
    ) -> None:
        if not self.cycle:
            had_pending = bool(self.pending_until or self.postponed_until)
            self.pending_until = None
            self._pending_schedule = None
            self.postponed_until = None
            self._postponed_schedule = None
            await self._close_all_valves()
            if notifica and had_pending:
                await self._notify("⏹️ Irrigazione annullata", messaggio)
            await self._save()
            self._emit()
            return
        last = self._finalize_cycle(completed=False)
        self.cycle = None
        self.pending_until = None
        self._pending_schedule = None
        await self._close_all_valves()
        if notifica:
            extra = (
                f" ~{_fmt_litres(last['litres'])} L stimati erogati."
                if last and "litres" in last else ""
            )
            await self._notify("⏹️ Irrigazione annullata", messaggio + extra)
        await self._save()
        self._emit()

    async def async_posticipa(self, minutes: int) -> None:
        """Posticipa l'avvio in attesa o il prossimo programmato.

        Dal pulsante in card il posticipo si somma all'orario previsto,
        non parte da adesso: posticipare domani di 10 minuti non deve
        avviare tra 10 minuti. Dall'avviso pre-avvio vale da adesso,
        come nel vecchio package.
        """
        now = dt_util.now()
        if self.pending_until and self._pending_schedule:
            self._postponed_schedule = self._pending_schedule
            base = now
            self.pending_until = None
            self._pending_schedule = None
        else:
            nxt = self.prossima()
            if not nxt:
                return
            self._postponed_schedule = nxt[1]
            base = max(now, nxt[0])
        self.postponed_until = base + dt.timedelta(minutes=minutes)
        await self._save()
        self._emit()

    # -- anomalia portata ----------------------------------------------
    def _expected_flow_lpm(self) -> float | None:
        """Portata attesa = somma zone attive; ignota se una non la dichiara."""
        active = self.zone_attive()
        if not active:
            return None
        total = 0.0
        for item in active:
            flow = item.get("flow_lpm")
            if flow is None:
                return None
            total += float(flow)
        return round(total, 3)

    def _read_flow_lpm(self, settings: dict) -> float | None:
        reading = self._numeric_state(settings[CONF_FLOW_SENSOR_ENTITY])
        if reading is None:
            self._flow_samples = []
            return None
        value, unit = reading
        if settings[CONF_FLOW_SENSOR_TYPE] == FLOW_SENSOR_TOTAL:
            litres = convert_volume_to_litres(value, unit)
            if litres is None:
                return None
            now_mono = time_mod.monotonic()
            if self._flow_samples and litres < self._flow_samples[-1][1]:
                self._flow_samples = []  # contatore ripartito
            self._flow_samples.append((now_mono, litres))
            self._flow_samples = [
                sample for sample in self._flow_samples
                if now_mono - sample[0] <= 180
            ]
            return cumulative_flow_lpm(self._flow_samples)
        return convert_flow_to_lpm(value, unit)

    async def _async_check_flow(self) -> None:
        """Rileva anomalie di portata: segnala, non chiude mai le valvole."""
        settings = self.flow_settings
        if not settings[CONF_FLOW_SENSOR_ENTITY]:
            return
        previous_flow = self.flow_lpm
        previous_types = {a["type"] for a in self.anomalies}
        flow = self._read_flow_lpm(settings)
        self.flow_lpm = flow
        self.flow_expected_lpm = self._expected_flow_lpm()
        irrigating = bool(self.zone_attive())
        mono = time_mod.monotonic()
        idle_threshold = settings[CONF_FLOW_IDLE_THRESHOLD_LPM]
        flowing = flow is not None and flow > idle_threshold
        self._flow_since = (
            self._flow_since if flowing and self._flow_since is not None
            else mono if flowing else None
        )
        outside = flowing and not irrigating
        self._outside_flow_since = (
            self._outside_flow_since
            if outside and self._outside_flow_since is not None
            else mono if outside else None
        )
        deviating = bool(
            irrigating
            and flow_deviation(
                flow, self.flow_expected_lpm, settings[CONF_FLOW_DEVIATION_PCT]
            )
        )
        self._deviation_since = (
            self._deviation_since
            if deviating and self._deviation_since is not None
            else mono if deviating else None
        )

        def minutes_since(since: float | None) -> float:
            return round((mono - since) / 60, 2) if since is not None else 0.0

        max_continuous = settings[CONF_FLOW_MAX_CONTINUOUS_MINUTES]
        if max_continuous <= 0:
            max_continuous = float(
                self.cfg.get(CONF_MAX_MINUTES) or DEFAULT_MAX_MINUTES
            )
        self.anomalies = evaluate_flow_anomalies(
            settings, flow, self.flow_expected_lpm,
            irrigating=irrigating,
            outside_cycle_minutes=minutes_since(self._outside_flow_since),
            deviation_minutes=minutes_since(self._deviation_since),
            continuous_minutes=minutes_since(self._flow_since),
            max_continuous_minutes=max_continuous,
        )
        new = [a for a in self.anomalies if a["type"] not in previous_types]
        for anomaly in new:
            self.last_anomaly = {
                **anomaly, "when": dt_util.now().isoformat(),
            }
            _LOGGER.warning("Giardino: anomalia portata: %s", anomaly["reason"])
            self.hass.bus.async_fire(EVENT_FLOW_ANOMALY, dict(self.last_anomaly))
            if settings[CONF_FLOW_ANOMALY_NOTIFY]:
                await self._notify(
                    "⚠️ Anomalia portata irrigazione",
                    anomaly["reason"]
                    + ". Nessuna chiusura automatica: verifica l'impianto.",
                )
        if new:
            await self._save()
        if (
            new
            or {a["type"] for a in self.anomalies} != previous_types
            or (flow is None) != (previous_flow is None)
            or (
                flow is not None and previous_flow is not None
                and abs(flow - previous_flow) >= 0.05
            )
        ):
            self._emit()

    # -- tick ----------------------------------------------------------
    @callback
    def _tick(self, now: dt.datetime) -> None:
        self.hass.async_create_task(self._async_tick(now))

    async def _async_tick(self, now: dt.datetime) -> None:
        mono = time_mod.monotonic()
        elapsed = mono - self._last_tick
        self._last_tick = mono
        await self._async_check_flow()

        if self.cycle and not self.cycle.get("paused"):
            # Chiusura manuale o valvola offline: pausa invece di contare
            # a vuoto (vecchio package), con 90 s di grazia per il ritardo
            # di aggiornamento stato dopo l'apertura.
            for item in self.cycle["queue"]:
                if not item.get("active") or item["remaining"] <= 0:
                    continue
                opened_raw = item.get("opened_at")
                try:
                    opened = dt.datetime.fromisoformat(opened_raw) if opened_raw else None
                except ValueError:
                    opened = None
                if opened and (now - opened).total_seconds() <= 90:
                    continue
                state = self.hass.states.get(item["valve"])
                valve_state = state.state if state else "unavailable"
                if valve_state in ("closed", "off", "unavailable", "unknown"):
                    motivo = (
                        "Valvola offline" if valve_state in ("unavailable", "unknown")
                        else "Valvola chiusa manualmente"
                    )
                    await self.async_pausa(motivo=f"{motivo}: {item['name']}")
                    return
            changed = False
            for item in self.cycle["queue"]:
                if item["active"] and item["remaining"] > 0:
                    before = item["remaining"]
                    item["remaining"] = max(0.0, before - elapsed)
                    item["active_seconds"] = (
                        float(item.get("active_seconds") or 0)
                        + (before - item["remaining"])
                    )
                    if item["remaining"] == 0:
                        changed = True
            if all(i["remaining"] <= 0 for i in self.cycle["queue"]):
                label = self.cycle["label"]
                last = self._finalize_cycle(completed=True)
                self.cycle = None
                await self._close_all_valves()
                extra = (
                    f" ~{_fmt_litres(last['litres'])} L stimati."
                    if last and "litres" in last else ""
                )
                await self._notify(
                    "✅ Irrigazione finita", f"{label} completata.{extra}"
                )
                event_data = {"label": label}
                if last:
                    event_data["minuti"] = last["minutes"]
                    if "litres" in last:
                        event_data["litri_stimati"] = last["litres"]
                self.hass.bus.async_fire(EVENT_FINISHED, event_data)
                await self._save()
            elif changed:
                await self._activate()
            self._emit()
            return

        if self.cycle:  # in pausa: sicurezza valvole + timeout, niente scheduler
            for zone in self.zones:
                state = self.hass.states.get(zone.get("valve", ""))
                if state and state.state in ("open", "on"):
                    await self._valve(zone["valve"], False)
            timeout = self.pause_timeout_minutes
            paused_raw = self.cycle.get("paused_at")
            if timeout > 0 and paused_raw:
                try:
                    paused_at = dt.datetime.fromisoformat(paused_raw)
                except ValueError:
                    paused_at = None
                if paused_at and (now - paused_at).total_seconds() > timeout * 60:
                    minuti = int(timeout) if float(timeout).is_integer() else timeout
                    await self.async_annulla(
                        messaggio=f"Pausa oltre {minuti} minuti: ciclo annullato, valvole chiuse."
                    )
            return

        # Avviso pre-avvio scaduto: avvio vero, con controllo pioggia.
        if self.pending_until and now >= self.pending_until:
            schedule = self._pending_schedule
            self.pending_until = None
            self._pending_schedule = None
            if schedule and self.master:
                await self._scheduled_start(
                    schedule, label=f"Orario {schedule['time']}"
                )
            self._emit()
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

        await self._maybe_auto_reset_season()
        # Decisione bilancio aggiornata anche fuori dagli avvii (sensore/
        # card), al massimo ogni 30 minuti e solo a ciclo fermo.
        if (
            self.rain_settings[CONF_WATER_BALANCE_ENABLED]
            and mono - self._last_balance_eval >= 1800
        ):
            await self._async_evaluate_wet()
            await self._save()
            self._emit()
        if not self.master or self.postponed_until or self.pending_until:
            return
        for schedule in due_schedules(self.schedules, now, self._fired):
            self._fired.add(f"{now.date().isoformat()}:{schedule['id']}")
            await self._save()
            await self._pending_start(schedule, label=f"Orario {schedule['time']}")
            break

    # -- attributi per sensori/card ------------------------------------
    def attributes(self) -> dict[str, Any]:
        nxt = self.prossima()
        zone_info = []
        for zone in self.zones:
            valve_state = self.hass.states.get(zone.get("valve", ""))
            active = any(i["zone_id"] == zone["id"] for i in self.zone_attive())
            info: dict[str, Any] = {
                "id": zone["id"],
                "name": zone["name"],
                "valve": zone.get("valve", ""),
                "valve_state": valve_state.state if valve_state else "unknown",
                "active": active,
            }
            flow = zone_flow_lpm(zone)
            if flow is not None:
                info["flow_lpm"] = flow
            zone_season = (self.season.get("zones") or {}).get(zone["id"])
            if zone_season:
                info["minuti_stagione"] = zone_season["minutes"]
                info["cicli_stagione"] = zone_season["cycles"]
                if float(zone_season.get("litres_known_minutes") or 0) > 0:
                    info["litri_stagione"] = zone_season["litres"]
                    info["litri_stagione_completi"] = (
                        float(zone_season["litres_known_minutes"])
                        >= float(zone_season["minutes"])
                    )
            zone_info.append(info)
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
            "prossimo_orario": self._schedule_info(nxt[1]) if nxt else None,
            "orari": [self._schedule_info(s, full=True) for s in self.schedules],
            "battery_entity": self.cfg.get(CONF_BATTERY_ENTITY) or None,
            # Valore reale configurato: vuoto = nessuna notifica.
            "notify_service": self.cfg.get(CONF_NOTIFY_SERVICE) or "",
            "max_minutes_per_zone": float(
                self.cfg.get(CONF_MAX_MINUTES) or DEFAULT_MAX_MINUTES
            ),
            "pre_start_warning_minutes": self.pre_start_warning_minutes,
            "pause_timeout_minutes": self.pause_timeout_minutes,
            "avvio_in_attesa": (
                self.pending_until.isoformat() if self.pending_until else None
            ),
            # Salto pioggia/terreno: impostazioni per la card + ultimo salto.
            **self.rain_settings,
            "salto_pioggia_attivo": self.rain_settings[CONF_RAIN_SKIP_ENABLED],
            "ultimo_salto": self.last_skip,
            "ultima_decisione_bilancio": self.last_decision,
            **self.flow_settings,
            "anomalia_portata": {
                "attiva": bool(self.anomalies),
                "tipi": [a["type"] for a in self.anomalies],
                "motivi": [a["reason"] for a in self.anomalies],
                "portata_misurata_l_min": self.flow_lpm,
                "portata_attesa_l_min": self.flow_expected_lpm,
                "ultima": self.last_anomaly,
            },
            "season_reset_month": self.season_reset_month,
            "stagione": self._season_info(),
            "ultimo_ciclo": self.season.get("last_cycle"),
            **self._cycle_litres_info(),
        }

    def _schedule_info(self, schedule: dict, full: bool = False) -> dict[str, Any]:
        info: dict[str, Any] = {
            "id": schedule["id"],
            "time": schedule["time"],
            "weekdays": schedule.get("weekdays") or [],
            "mode": schedule.get("mode", "sequenza"),
            "enabled": schedule.get("enabled", True),
            "durata_totale_minuti": total_duration_minutes(schedule),
        }
        max_minutes = float(self.cfg.get(CONF_MAX_MINUTES) or DEFAULT_MAX_MINUTES)
        litri = schedule_estimate_litres(schedule, self.zones_by_id, max_minutes)
        if litri is not None:
            info["stima_litri"] = litri
        if full:
            # Minuti per nome zona (compatibilità) e per zone_id
            # (serve alla configurazione in plancia).
            info["zone"] = {
                self.zones_by_id.get(zid, {}).get("name", zid): m
                for zid, m in (schedule.get("zones") or {}).items() if m
            }
            info["zone_minuti"] = {
                zid: m for zid, m in (schedule.get("zones") or {}).items() if m
            }
        return info

    def _season_info(self) -> dict[str, Any]:
        info: dict[str, Any] = {
            "iniziata": self.season.get("started"),
            "cicli": self.season.get("cycles", 0),
            "minuti": self.season.get("minutes", 0.0),
            "zone": self.season.get("zones") or {},
            "precedente": self.season.get("previous"),
        }
        if self.season_litres_known():
            info["litri"] = self.season.get("litres", 0.0)
            info["litri_completi"] = season_litres_complete(self.season)
        return info

    def _cycle_litres_info(self) -> dict[str, Any]:
        """Stima litri del ciclo in corso; chiavi omesse se ignota."""
        if not self.cycle:
            return {}
        info: dict[str, Any] = {}
        planned = queue_estimate_litres(self.cycle["queue"])
        if planned is not None:
            info["litri_stimati_ciclo"] = planned
        so_far = queue_estimate_litres(
            [
                {
                    "minutes": float(i.get("active_seconds") or 0) / 60,
                    **({"flow_lpm": i["flow_lpm"]} if i.get("flow_lpm") else {}),
                }
                for i in self.cycle["queue"]
                if float(i.get("active_seconds") or 0) > 0
            ]
        )
        if so_far is not None:
            info["litri_stimati_finora"] = so_far
        return info
