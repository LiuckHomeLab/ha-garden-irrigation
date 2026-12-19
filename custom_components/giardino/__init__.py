"""Giardino: centralina di irrigazione con zone e orari variabili."""

from __future__ import annotations

import logging
import os

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import config_validation as cv

from . import config_ops
from .const import DOMAIN, MODE_PARALLEL, MODE_SEQUENTIAL, VERSION
from .engine import GiardinoEngine, effective_config

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.SWITCH, Platform.BUTTON]
CARD_URL = "/giardino/giardino-card.js"

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    if "frontend" in hass.config.components and "http" in hass.config.components:
        try:
            from homeassistant.components.frontend import add_extra_js_url
            from homeassistant.components.http import StaticPathConfig

            frontend_dir = os.path.join(os.path.dirname(__file__), "frontend")
            await hass.http.async_register_static_paths(
                [StaticPathConfig("/giardino", frontend_dir, False)]
            )
            add_extra_js_url(hass, f"{CARD_URL}?v={VERSION}")
        except Exception:  # noqa: BLE001 - la card e' opzionale
            _LOGGER.exception("Registrazione card Giardino fallita")
    _register_services(hass)
    return True


def _engines(hass: HomeAssistant) -> list[GiardinoEngine]:
    return list(hass.data.get(DOMAIN, {}).values())


def _register_services(hass: HomeAssistant) -> None:
    async def avvia_orario(call: ServiceCall) -> None:
        for engine in _engines(hass):
            await engine.async_avvia_orario(call.data.get("schedule_id"))

    async def avvia_zona(call: ServiceCall) -> None:
        for engine in _engines(hass):
            await engine.async_avvia_zona(
                call.data["zone_id"], float(call.data.get("minutes", 10))
            )

    async def pausa(call: ServiceCall) -> None:
        for engine in _engines(hass):
            await engine.async_pausa()

    async def riprendi(call: ServiceCall) -> None:
        for engine in _engines(hass):
            await engine.async_riprendi()

    async def zona_successiva(call: ServiceCall) -> None:
        for engine in _engines(hass):
            await engine.async_zona_successiva()

    async def annulla(call: ServiceCall) -> None:
        for engine in _engines(hass):
            await engine.async_annulla()

    async def posticipa(call: ServiceCall) -> None:
        for engine in _engines(hass):
            await engine.async_posticipa(int(call.data.get("minutes", 30)))

    hass.services.async_register(
        DOMAIN, "avvia_orario", avvia_orario,
        schema=vol.Schema({vol.Optional("schedule_id"): cv.string}),
    )
    hass.services.async_register(
        DOMAIN, "avvia_zona", avvia_zona,
        schema=vol.Schema({
            vol.Required("zone_id"): cv.string,
            vol.Optional("minutes", default=10): vol.Coerce(float),
        }),
    )
    hass.services.async_register(DOMAIN, "pausa", pausa)
    hass.services.async_register(DOMAIN, "riprendi", riprendi)
    hass.services.async_register(DOMAIN, "zona_successiva", zona_successiva)
    hass.services.async_register(DOMAIN, "annulla", annulla)
    hass.services.async_register(
        DOMAIN, "posticipa", posticipa,
        schema=vol.Schema({vol.Optional("minutes", default=30): vol.Coerce(int)}),
    )


    # -- configurazione da plancia (servizi admin) ----------------------
    async def _check_admin(call: ServiceCall) -> None:
        """Solo amministratori; le chiamate di sistema senza utente passano."""
        user_id = call.context.user_id
        if not user_id:
            return
        user = await hass.auth.async_get_user(user_id)
        if user is not None and not user.is_admin:
            raise Unauthorized("Servizio riservato agli amministratori")

    async def _apply_config(call: ServiceCall, mutate) -> None:
        """Applica una modifica alla copia completa e salva in options.

        Stessa fonte di verità dell'options flow: options contiene sempre
        la copia completa, così un campo svuotato resta svuotato. Il
        salvataggio fa scattare l'update listener, che ricarica l'entry.
        """
        await _check_admin(call)
        entries = hass.config_entries.async_entries(DOMAIN)
        if not entries:
            raise ServiceValidationError("Giardino non è configurato")
        entry = entries[0]  # istanza singola
        cfg = config_ops.copy_config(effective_config(entry))
        try:
            mutate(cfg)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        hass.config_entries.async_update_entry(entry, options=cfg)

    async def add_zone(call: ServiceCall) -> None:
        await _apply_config(
            call,
            lambda cfg: config_ops.add_zone(
                cfg, call.data["name"], call.data["valve"],
                flow_lpm=call.data.get("flow_lpm"),
            ),
        )

    async def update_zone(call: ServiceCall) -> None:
        # flow_lpm assente = portata invariata; null/vuoto/0 = svuotata.
        flow = call.data["flow_lpm"] if "flow_lpm" in call.data else config_ops.KEEP
        await _apply_config(
            call,
            lambda cfg: config_ops.update_zone(
                cfg, call.data["zone_id"], call.data["name"], call.data["valve"],
                flow_lpm=flow,
            ),
        )

    async def reset_stagione(call: ServiceCall) -> None:
        await _check_admin(call)
        for engine in _engines(hass):
            await engine.async_reset_stagione()

    async def remove_zone(call: ServiceCall) -> None:
        await _apply_config(
            call, lambda cfg: config_ops.remove_zone(cfg, call.data["zone_id"])
        )

    def _schedule_args(call: ServiceCall) -> dict:
        return {
            "time": call.data["time"],
            "weekdays": call.data.get("weekdays") or [],
            "mode": call.data["mode"],
            "zones": call.data.get("zones") or {},
            "enabled": call.data.get("enabled", True),
        }

    async def add_schedule(call: ServiceCall) -> None:
        await _apply_config(
            call, lambda cfg: config_ops.add_schedule(cfg, **_schedule_args(call))
        )

    async def update_schedule(call: ServiceCall) -> None:
        await _apply_config(
            call,
            lambda cfg: config_ops.update_schedule(
                cfg, call.data["schedule_id"], **_schedule_args(call)
            ),
        )

    async def remove_schedule(call: ServiceCall) -> None:
        await _apply_config(
            call,
            lambda cfg: config_ops.remove_schedule(cfg, call.data["schedule_id"]),
        )

    async def set_schedule_enabled(call: ServiceCall) -> None:
        await _apply_config(
            call,
            lambda cfg: config_ops.set_schedule_enabled(
                cfg, call.data["schedule_id"], call.data["enabled"]
            ),
        )

    async def update_general(call: ServiceCall) -> None:
        await _apply_config(
            call,
            lambda cfg: config_ops.update_general(
                cfg,
                notify_service=call.data.get("notify_service"),
                battery_entity=call.data.get("battery_entity"),
                max_minutes_per_zone=call.data.get("max_minutes_per_zone"),
                weather_entity=call.data.get("weather_entity"),
                rain_skip_enabled=call.data.get("rain_skip_enabled"),
                rain_forecast_mm=call.data.get("rain_forecast_mm"),
                rain_forecast_hours=call.data.get("rain_forecast_hours"),
                soil_moisture_entity=call.data.get("soil_moisture_entity"),
                soil_threshold_pct=call.data.get("soil_threshold_pct"),
                rain_action=call.data.get("rain_action"),
                rain_postpone_hours=call.data.get("rain_postpone_hours"),
                pre_start_warning_minutes=call.data.get("pre_start_warning_minutes"),
                pause_timeout_minutes=call.data.get("pause_timeout_minutes"),
                season_reset_month=call.data.get("season_reset_month"),
                water_balance_enabled=call.data.get("water_balance_enabled"),
                past_rain_entity=call.data.get("past_rain_entity"),
                temperature_entity=call.data.get("temperature_entity"),
                balance_threshold_mm=call.data.get("balance_threshold_mm"),
                balance_capacity_mm=call.data.get("balance_capacity_mm"),
                balance_forecast_weight_pct=call.data.get("balance_forecast_weight_pct"),
                balance_et_factor=call.data.get("balance_et_factor"),
                balance_lookback_days=call.data.get("balance_lookback_days"),
                flow_sensor_entity=call.data.get("flow_sensor_entity"),
                flow_sensor_type=call.data.get("flow_sensor_type"),
                flow_anomaly_enabled=call.data.get("flow_anomaly_enabled"),
                flow_anomaly_notify=call.data.get("flow_anomaly_notify"),
                flow_idle_threshold_lpm=call.data.get("flow_idle_threshold_lpm"),
                flow_idle_minutes=call.data.get("flow_idle_minutes"),
                flow_deviation_pct=call.data.get("flow_deviation_pct"),
                flow_grace_seconds=call.data.get("flow_grace_seconds"),
                flow_max_continuous_minutes=call.data.get("flow_max_continuous_minutes"),
            ),
        )

    _schedule_schema = {
        vol.Required("time"): cv.string,
        vol.Optional("weekdays", default=list): vol.All(
            cv.ensure_list, [vol.Coerce(int)]
        ),
        vol.Required("mode"): vol.In([MODE_PARALLEL, MODE_SEQUENTIAL]),
        vol.Required("zones"): {cv.string: vol.Coerce(float)},
        vol.Optional("enabled", default=True): cv.boolean,
    }
    _flow_schema = vol.Any(None, vol.Coerce(float))
    hass.services.async_register(
        DOMAIN, "add_zone", add_zone,
        schema=vol.Schema({
            vol.Required("name"): cv.string,
            vol.Required("valve"): cv.string,
            vol.Optional("flow_lpm"): _flow_schema,
        }),
    )
    hass.services.async_register(
        DOMAIN, "update_zone", update_zone,
        schema=vol.Schema({
            vol.Required("zone_id"): cv.string,
            vol.Required("name"): cv.string,
            vol.Required("valve"): cv.string,
            vol.Optional("flow_lpm"): _flow_schema,
        }),
    )
    hass.services.async_register(DOMAIN, "reset_stagione", reset_stagione)
    hass.services.async_register(
        DOMAIN, "remove_zone", remove_zone,
        schema=vol.Schema({vol.Required("zone_id"): cv.string}),
    )
    hass.services.async_register(
        DOMAIN, "add_schedule", add_schedule, schema=vol.Schema(_schedule_schema)
    )
    hass.services.async_register(
        DOMAIN, "update_schedule", update_schedule,
        schema=vol.Schema({vol.Required("schedule_id"): cv.string, **_schedule_schema}),
    )
    hass.services.async_register(
        DOMAIN, "remove_schedule", remove_schedule,
        schema=vol.Schema({vol.Required("schedule_id"): cv.string}),
    )
    hass.services.async_register(
        DOMAIN, "set_schedule_enabled", set_schedule_enabled,
        schema=vol.Schema({
            vol.Required("schedule_id"): cv.string,
            vol.Required("enabled"): cv.boolean,
        }),
    )
    hass.services.async_register(
        DOMAIN, "update_general", update_general,
        schema=vol.Schema({
            vol.Optional("notify_service"): cv.string,
            vol.Optional("battery_entity"): cv.string,
            vol.Optional("max_minutes_per_zone"): vol.Coerce(float),
            vol.Optional("weather_entity"): cv.string,
            vol.Optional("rain_skip_enabled"): cv.boolean,
            vol.Optional("rain_forecast_mm"): vol.Coerce(float),
            vol.Optional("rain_forecast_hours"): vol.Coerce(float),
            vol.Optional("soil_moisture_entity"): cv.string,
            vol.Optional("soil_threshold_pct"): vol.Coerce(float),
            vol.Optional("rain_action"): vol.In(["salta", "posticipa"]),
            vol.Optional("rain_postpone_hours"): vol.Coerce(float),
            vol.Optional("pre_start_warning_minutes"): vol.Coerce(float),
            vol.Optional("pause_timeout_minutes"): vol.Coerce(float),
            vol.Optional("season_reset_month"): vol.Coerce(float),
            vol.Optional("water_balance_enabled"): cv.boolean,
            vol.Optional("past_rain_entity"): cv.string,
            vol.Optional("temperature_entity"): cv.string,
            vol.Optional("balance_threshold_mm"): vol.Coerce(float),
            vol.Optional("balance_capacity_mm"): vol.Coerce(float),
            vol.Optional("balance_forecast_weight_pct"): vol.Coerce(float),
            vol.Optional("balance_et_factor"): vol.Coerce(float),
            vol.Optional("balance_lookback_days"): vol.Coerce(float),
            vol.Optional("flow_sensor_entity"): cv.string,
            vol.Optional("flow_sensor_type"): vol.In(["portata", "consumo"]),
            vol.Optional("flow_anomaly_enabled"): cv.boolean,
            vol.Optional("flow_anomaly_notify"): cv.boolean,
            vol.Optional("flow_idle_threshold_lpm"): vol.Coerce(float),
            vol.Optional("flow_idle_minutes"): vol.Coerce(float),
            vol.Optional("flow_deviation_pct"): vol.Coerce(float),
            vol.Optional("flow_grace_seconds"): vol.Coerce(float),
            vol.Optional("flow_max_continuous_minutes"): vol.Coerce(float),
        }),
    )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    engine = GiardinoEngine(hass, entry)
    await engine.async_start()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = engine
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        engine = hass.data[DOMAIN].pop(entry.entry_id)
        await engine.async_stop()
    return unload_ok
