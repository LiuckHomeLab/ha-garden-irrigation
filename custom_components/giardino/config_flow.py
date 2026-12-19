"""Config flow Giardino: zone e orari variabili da interfaccia."""

from __future__ import annotations

import re
import uuid
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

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
    DEFAULT_SEASON_RESET_MONTH,
    DEFAULT_RAIN_FORECAST_HOURS,
    DEFAULT_RAIN_FORECAST_MM,
    DEFAULT_RAIN_POSTPONE_HOURS,
    DEFAULT_SOIL_THRESHOLD_PCT,
    DOMAIN,
    FLOW_LPM,
    FLOW_SENSOR_FLOW,
    FLOW_SENSOR_TOTAL,
    MODE_PARALLEL,
    MODE_SEQUENTIAL,
    RAIN_ACTION_POSTPONE,
    RAIN_ACTION_SKIP,
    WEEKDAYS_IT,
)
from .engine import effective_config


def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return slug or uuid.uuid4().hex[:8]


def _flow_selector():
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=0, max=500, step=0.1, unit_of_measurement="L/min",
            mode=selector.NumberSelectorMode.BOX,
        )
    )


def _zone_schema() -> vol.Schema:
    return vol.Schema(
        {
            vol.Required("name"): selector.TextSelector(),
            vol.Required("valve"): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=["valve", "switch"])
            ),
            # 0 = portata ignota: nessuna stima litri per la zona.
            vol.Optional(FLOW_LPM, default=0): _flow_selector(),
        }
    )


def _zone_from_input(zone_id: str, user_input: dict) -> dict:
    zone = {"id": zone_id, "name": user_input["name"], "valve": user_input["valve"]}
    try:
        flow = float(user_input.get(FLOW_LPM) or 0)
    except (TypeError, ValueError):
        flow = 0
    if flow > 0:
        zone[FLOW_LPM] = flow
    return zone


def _number_field(cfg, key, default, minimum, maximum, step, unit=None):
    config = selector.NumberSelectorConfig(
        min=minimum, max=maximum, step=step,
        mode=selector.NumberSelectorMode.BOX,
    )
    if unit:
        config["unit_of_measurement"] = unit
    return (
        vol.Optional(key, default=cfg.get(key) if cfg.get(key) is not None else default),
        selector.NumberSelector(config),
    )


class GiardinoConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict | None = None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is not None:
            zone = _zone_from_input(_slug(user_input["name"]), user_input)
            return self.async_create_entry(
                title="Giardino",
                data={
                    CONF_NOTIFY_SERVICE: user_input.get(CONF_NOTIFY_SERVICE) or "",
                    CONF_BATTERY_ENTITY: user_input.get(CONF_BATTERY_ENTITY) or "",
                    CONF_ZONES: [zone],
                    CONF_SCHEDULES: [],
                    CONF_MASTER: True,
                    CONF_MAX_MINUTES: DEFAULT_MAX_MINUTES,
                    CONF_WEATHER_ENTITY: "",
                    CONF_RAIN_SKIP_ENABLED: False,
                    CONF_RAIN_FORECAST_MM: DEFAULT_RAIN_FORECAST_MM,
                    CONF_RAIN_FORECAST_HOURS: DEFAULT_RAIN_FORECAST_HOURS,
                    CONF_SOIL_MOISTURE_ENTITY: "",
                    CONF_SOIL_THRESHOLD_PCT: DEFAULT_SOIL_THRESHOLD_PCT,
                    CONF_RAIN_ACTION: RAIN_ACTION_SKIP,
                    CONF_RAIN_POSTPONE_HOURS: DEFAULT_RAIN_POSTPONE_HOURS,
                    CONF_PRE_START_WARNING_MINUTES: DEFAULT_PRE_START_WARNING_MINUTES,
                    CONF_PAUSE_TIMEOUT_MINUTES: DEFAULT_PAUSE_TIMEOUT_MINUTES,
                    CONF_SEASON_RESET_MONTH: DEFAULT_SEASON_RESET_MONTH,
                    CONF_WATER_BALANCE_ENABLED: False,
                    CONF_PAST_RAIN_ENTITY: "",
                    CONF_TEMPERATURE_ENTITY: "",
                    CONF_BALANCE_THRESHOLD_MM: DEFAULT_BALANCE_THRESHOLD_MM,
                    CONF_BALANCE_CAPACITY_MM: DEFAULT_BALANCE_CAPACITY_MM,
                    CONF_BALANCE_FORECAST_WEIGHT_PCT: (
                        DEFAULT_BALANCE_FORECAST_WEIGHT_PCT
                    ),
                    CONF_BALANCE_ET_FACTOR: DEFAULT_BALANCE_ET_FACTOR,
                    CONF_BALANCE_LOOKBACK_DAYS: DEFAULT_BALANCE_LOOKBACK_DAYS,
                    CONF_FLOW_SENSOR_ENTITY: "",
                    CONF_FLOW_SENSOR_TYPE: DEFAULT_FLOW_SENSOR_TYPE,
                    CONF_FLOW_ANOMALY_ENABLED: False,
                    CONF_FLOW_ANOMALY_NOTIFY: True,
                    CONF_FLOW_IDLE_THRESHOLD_LPM: (
                        DEFAULT_FLOW_IDLE_THRESHOLD_LPM
                    ),
                    CONF_FLOW_IDLE_MINUTES: DEFAULT_FLOW_IDLE_MINUTES,
                    CONF_FLOW_DEVIATION_PCT: DEFAULT_FLOW_DEVIATION_PCT,
                    CONF_FLOW_GRACE_SECONDS: DEFAULT_FLOW_GRACE_SECONDS,
                    CONF_FLOW_MAX_CONTINUOUS_MINUTES: (
                        DEFAULT_FLOW_MAX_CONTINUOUS_MINUTES
                    ),
                },
            )
        schema = vol.Schema(
            {
                vol.Required("name"): selector.TextSelector(),
                vol.Required("valve"): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain=["valve", "switch"])
                ),
                # Nessun default personale: vuoto = nessuna notifica.
                vol.Optional(CONF_NOTIFY_SERVICE): selector.TextSelector(),
                vol.Optional(FLOW_LPM, default=0): _flow_selector(),
                vol.Optional(CONF_BATTERY_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                ),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return GiardinoOptionsFlow(config_entry)


class GiardinoOptionsFlow(config_entries.OptionsFlow):
    def __init__(self, config_entry) -> None:
        self._entry = config_entry
        self.cfg: dict[str, Any] = effective_config(config_entry)

    def _save(self):
        # Copia completa: i campi svuotati restano svuotati.
        return self.async_create_entry(title="", data=self.cfg)

    async def async_step_init(self, user_input=None):
        return self.async_show_menu(
            step_id="init",
            menu_options=[
                "add_zone", "edit_zone", "remove_zone", "add_schedule",
                "remove_schedule", "general",
            ],
        )

    # -- zone ----------------------------------------------------------
    async def async_step_add_zone(self, user_input=None):
        if user_input is not None:
            zone_id = _slug(user_input["name"])
            existing = {z["id"] for z in self.cfg[CONF_ZONES]}
            base, n = zone_id, 2
            while zone_id in existing:
                zone_id = f"{base}_{n}"
                n += 1
            self.cfg[CONF_ZONES] = self.cfg[CONF_ZONES] + [
                _zone_from_input(zone_id, user_input)
            ]
            return self._save()
        return self.async_show_form(step_id="add_zone", data_schema=_zone_schema())

    async def async_step_edit_zone(self, user_input=None):
        zones = self.cfg[CONF_ZONES]
        if user_input is not None:
            self._edit_zone_id = user_input["zone_id"]
            return await self.async_step_edit_zone_form()
        schema = vol.Schema(
            {
                vol.Required("zone_id"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            selector.SelectOptionDict(value=z["id"], label=z["name"])
                            for z in zones
                        ],
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )
        return self.async_show_form(step_id="edit_zone", data_schema=schema)

    async def async_step_edit_zone_form(self, user_input=None):
        zone = next(
            (z for z in self.cfg[CONF_ZONES] if z["id"] == self._edit_zone_id),
            None,
        )
        if zone is None:
            return self.async_abort(reason="single_instance_allowed")
        if user_input is not None:
            updated = _zone_from_input(zone["id"], user_input)
            self.cfg[CONF_ZONES] = [
                updated if z["id"] == zone["id"] else z
                for z in self.cfg[CONF_ZONES]
            ]
            return self._save()
        schema = vol.Schema(
            {
                vol.Required("name", default=zone["name"]): selector.TextSelector(),
                vol.Required("valve"): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain=["valve", "switch"])
                ),
                # 0 svuota la portata (ignota, niente stime litri).
                vol.Optional(
                    FLOW_LPM, default=zone.get(FLOW_LPM) or 0
                ): _flow_selector(),
            }
        )
        schema = self.add_suggested_values_to_schema(
            schema, {"valve": zone["valve"]}
        )
        return self.async_show_form(step_id="edit_zone_form", data_schema=schema)

    async def async_step_remove_zone(self, user_input=None):
        zones = self.cfg[CONF_ZONES]
        if user_input is not None:
            zid = user_input["zone_id"]
            self.cfg[CONF_ZONES] = [z for z in zones if z["id"] != zid]
            for schedule in self.cfg[CONF_SCHEDULES]:
                (schedule.get("zones") or {}).pop(zid, None)
            return self._save()
        schema = vol.Schema(
            {
                vol.Required("zone_id"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            selector.SelectOptionDict(value=z["id"], label=z["name"])
                            for z in zones
                        ],
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )
        return self.async_show_form(step_id="remove_zone", data_schema=schema)

    # -- orari ---------------------------------------------------------
    async def async_step_add_schedule(self, user_input=None):
        zones = self.cfg[CONF_ZONES]
        if user_input is not None:
            minutes = {
                zone["id"]: float(user_input.get(f"min_{zone['id']}") or 0)
                for zone in zones
            }
            schedule = {
                "id": uuid.uuid4().hex[:8],
                "time": str(user_input["time"])[:5],
                "weekdays": [int(d) for d in user_input.get("weekdays") or []],
                "mode": user_input["mode"],
                "enabled": True,
                "zones": {k: v for k, v in minutes.items() if v > 0},
            }
            self.cfg[CONF_SCHEDULES] = self.cfg[CONF_SCHEDULES] + [schedule]
            return self._save()
        fields: dict[Any, Any] = {
            vol.Required("time"): selector.TimeSelector(),
            vol.Optional("weekdays", default=list(range(7))): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        selector.SelectOptionDict(value=str(i), label=WEEKDAYS_IT[i])
                        for i in range(7)
                    ],
                    multiple=True,
                    mode=selector.SelectSelectorMode.LIST,
                )
            ),
            vol.Required("mode", default=MODE_SEQUENTIAL): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        selector.SelectOptionDict(
                            value=MODE_SEQUENTIAL, label="In sequenza (una alla volta)"
                        ),
                        selector.SelectOptionDict(
                            value=MODE_PARALLEL, label="Insieme (tutte insieme)"
                        ),
                    ],
                    mode=selector.SelectSelectorMode.LIST,
                )
            ),
        }
        for zone in zones:
            fields[vol.Optional(f"min_{zone['id']}", default=0)] = selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=240, step=1, unit_of_measurement="min",
                    mode=selector.NumberSelectorMode.BOX,
                )
            )
        return self.async_show_form(
            step_id="add_schedule", data_schema=vol.Schema(fields),
            description_placeholders={
                "zone": ", ".join(
                    f"min_{z['id']} = {z['name']}" for z in zones
                )
            },
        )

    async def async_step_remove_schedule(self, user_input=None):
        schedules = self.cfg[CONF_SCHEDULES]
        if user_input is not None:
            sid = user_input["schedule_id"]
            self.cfg[CONF_SCHEDULES] = [s for s in schedules if s["id"] != sid]
            return self._save()
        schema = vol.Schema(
            {
                vol.Required("schedule_id"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            selector.SelectOptionDict(
                                value=s["id"],
                                label=f"{s['time']} · {s.get('mode', MODE_SEQUENTIAL)}",
                            )
                            for s in schedules
                        ],
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )
        return self.async_show_form(step_id="remove_schedule", data_schema=schema)

    # -- generali ------------------------------------------------------
    async def async_step_general(self, user_input=None):
        if user_input is not None:
            self.cfg[CONF_NOTIFY_SERVICE] = user_input.get(CONF_NOTIFY_SERVICE) or ""
            self.cfg[CONF_BATTERY_ENTITY] = user_input.get(CONF_BATTERY_ENTITY) or ""
            self.cfg[CONF_MAX_MINUTES] = float(
                user_input.get(CONF_MAX_MINUTES) or DEFAULT_MAX_MINUTES
            )
            self.cfg[CONF_WEATHER_ENTITY] = user_input.get(CONF_WEATHER_ENTITY) or ""
            self.cfg[CONF_RAIN_SKIP_ENABLED] = bool(
                user_input.get(CONF_RAIN_SKIP_ENABLED)
            )
            self.cfg[CONF_RAIN_FORECAST_MM] = float(
                user_input.get(CONF_RAIN_FORECAST_MM)
                if user_input.get(CONF_RAIN_FORECAST_MM) is not None
                else DEFAULT_RAIN_FORECAST_MM
            )
            self.cfg[CONF_RAIN_FORECAST_HOURS] = float(
                user_input.get(CONF_RAIN_FORECAST_HOURS)
                or DEFAULT_RAIN_FORECAST_HOURS
            )
            self.cfg[CONF_SOIL_MOISTURE_ENTITY] = (
                user_input.get(CONF_SOIL_MOISTURE_ENTITY) or ""
            )
            self.cfg[CONF_SOIL_THRESHOLD_PCT] = float(
                user_input.get(CONF_SOIL_THRESHOLD_PCT)
                if user_input.get(CONF_SOIL_THRESHOLD_PCT) is not None
                else DEFAULT_SOIL_THRESHOLD_PCT
            )
            self.cfg[CONF_RAIN_ACTION] = (
                user_input.get(CONF_RAIN_ACTION) or RAIN_ACTION_SKIP
            )
            self.cfg[CONF_RAIN_POSTPONE_HOURS] = float(
                user_input.get(CONF_RAIN_POSTPONE_HOURS)
                or DEFAULT_RAIN_POSTPONE_HOURS
            )
            self.cfg[CONF_PRE_START_WARNING_MINUTES] = float(
                user_input.get(CONF_PRE_START_WARNING_MINUTES)
                if user_input.get(CONF_PRE_START_WARNING_MINUTES) is not None
                else DEFAULT_PRE_START_WARNING_MINUTES
            )
            self.cfg[CONF_PAUSE_TIMEOUT_MINUTES] = float(
                user_input.get(CONF_PAUSE_TIMEOUT_MINUTES)
                if user_input.get(CONF_PAUSE_TIMEOUT_MINUTES) is not None
                else DEFAULT_PAUSE_TIMEOUT_MINUTES
            )
            month = user_input.get(CONF_SEASON_RESET_MONTH)
            self.cfg[CONF_SEASON_RESET_MONTH] = (
                int(month) if month is not None else DEFAULT_SEASON_RESET_MONTH
            )
            self.cfg[CONF_WATER_BALANCE_ENABLED] = bool(
                user_input.get(CONF_WATER_BALANCE_ENABLED)
            )
            self.cfg[CONF_PAST_RAIN_ENTITY] = (
                user_input.get(CONF_PAST_RAIN_ENTITY) or ""
            )
            self.cfg[CONF_TEMPERATURE_ENTITY] = (
                user_input.get(CONF_TEMPERATURE_ENTITY) or ""
            )
            for key, default in (
                (CONF_BALANCE_THRESHOLD_MM, DEFAULT_BALANCE_THRESHOLD_MM),
                (CONF_BALANCE_CAPACITY_MM, DEFAULT_BALANCE_CAPACITY_MM),
                (
                    CONF_BALANCE_FORECAST_WEIGHT_PCT,
                    DEFAULT_BALANCE_FORECAST_WEIGHT_PCT,
                ),
                (CONF_BALANCE_ET_FACTOR, DEFAULT_BALANCE_ET_FACTOR),
                (CONF_BALANCE_LOOKBACK_DAYS, DEFAULT_BALANCE_LOOKBACK_DAYS),
                (
                    CONF_FLOW_IDLE_THRESHOLD_LPM,
                    DEFAULT_FLOW_IDLE_THRESHOLD_LPM,
                ),
                (CONF_FLOW_IDLE_MINUTES, DEFAULT_FLOW_IDLE_MINUTES),
                (CONF_FLOW_DEVIATION_PCT, DEFAULT_FLOW_DEVIATION_PCT),
                (CONF_FLOW_GRACE_SECONDS, DEFAULT_FLOW_GRACE_SECONDS),
                (
                    CONF_FLOW_MAX_CONTINUOUS_MINUTES,
                    DEFAULT_FLOW_MAX_CONTINUOUS_MINUTES,
                ),
            ):
                value = user_input.get(key)
                self.cfg[key] = float(value) if value is not None else default
            self.cfg[CONF_FLOW_SENSOR_ENTITY] = (
                user_input.get(CONF_FLOW_SENSOR_ENTITY) or ""
            )
            self.cfg[CONF_FLOW_SENSOR_TYPE] = (
                user_input.get(CONF_FLOW_SENSOR_TYPE) or DEFAULT_FLOW_SENSOR_TYPE
            )
            self.cfg[CONF_FLOW_ANOMALY_ENABLED] = bool(
                user_input.get(CONF_FLOW_ANOMALY_ENABLED)
            )
            self.cfg[CONF_FLOW_ANOMALY_NOTIFY] = bool(
                user_input.get(CONF_FLOW_ANOMALY_NOTIFY)
            )
            return self._save()
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_NOTIFY_SERVICE,
                    default=self.cfg.get(CONF_NOTIFY_SERVICE) or "",
                ): selector.TextSelector(),
                vol.Optional(CONF_BATTERY_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                ),
                vol.Optional(
                    CONF_MAX_MINUTES,
                    default=self.cfg.get(CONF_MAX_MINUTES) or DEFAULT_MAX_MINUTES,
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1, max=480, step=1, unit_of_measurement="min",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Optional(
                    CONF_PRE_START_WARNING_MINUTES,
                    default=self.cfg.get(CONF_PRE_START_WARNING_MINUTES)
                    if self.cfg.get(CONF_PRE_START_WARNING_MINUTES) is not None
                    else DEFAULT_PRE_START_WARNING_MINUTES,
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0, max=60, step=1, unit_of_measurement="min",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Optional(
                    CONF_PAUSE_TIMEOUT_MINUTES,
                    default=self.cfg.get(CONF_PAUSE_TIMEOUT_MINUTES)
                    if self.cfg.get(CONF_PAUSE_TIMEOUT_MINUTES) is not None
                    else DEFAULT_PAUSE_TIMEOUT_MINUTES,
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0, max=1440, step=1, unit_of_measurement="min",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Optional(
                    CONF_SEASON_RESET_MONTH,
                    default=self.cfg.get(CONF_SEASON_RESET_MONTH)
                    if self.cfg.get(CONF_SEASON_RESET_MONTH) is not None
                    else DEFAULT_SEASON_RESET_MONTH,
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0, max=12, step=1,
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Optional(
                    CONF_RAIN_SKIP_ENABLED,
                    default=bool(self.cfg.get(CONF_RAIN_SKIP_ENABLED)),
                ): selector.BooleanSelector(),
                vol.Optional(CONF_WEATHER_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="weather")
                ),
                vol.Optional(
                    CONF_RAIN_FORECAST_MM,
                    default=self.cfg.get(CONF_RAIN_FORECAST_MM)
                    if self.cfg.get(CONF_RAIN_FORECAST_MM) is not None
                    else DEFAULT_RAIN_FORECAST_MM,
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0, max=100, step=0.5, unit_of_measurement="mm",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Optional(
                    CONF_RAIN_FORECAST_HOURS,
                    default=self.cfg.get(CONF_RAIN_FORECAST_HOURS)
                    or DEFAULT_RAIN_FORECAST_HOURS,
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1, max=72, step=1, unit_of_measurement="h",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Optional(CONF_SOIL_MOISTURE_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                ),
                vol.Optional(
                    CONF_SOIL_THRESHOLD_PCT,
                    default=self.cfg.get(CONF_SOIL_THRESHOLD_PCT)
                    if self.cfg.get(CONF_SOIL_THRESHOLD_PCT) is not None
                    else DEFAULT_SOIL_THRESHOLD_PCT,
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0, max=100, step=1, unit_of_measurement="%",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Optional(
                    CONF_RAIN_ACTION,
                    default=self.cfg.get(CONF_RAIN_ACTION) or RAIN_ACTION_SKIP,
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            selector.SelectOptionDict(
                                value=RAIN_ACTION_SKIP, label="Salta l'orario"
                            ),
                            selector.SelectOptionDict(
                                value=RAIN_ACTION_POSTPONE, label="Posticipa"
                            ),
                        ],
                        mode=selector.SelectSelectorMode.LIST,
                    )
                ),
                vol.Optional(
                    CONF_RAIN_POSTPONE_HOURS,
                    default=self.cfg.get(CONF_RAIN_POSTPONE_HOURS)
                    or DEFAULT_RAIN_POSTPONE_HOURS,
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1, max=168, step=1, unit_of_measurement="h",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Optional(
                    CONF_WATER_BALANCE_ENABLED,
                    default=bool(self.cfg.get(CONF_WATER_BALANCE_ENABLED)),
                ): selector.BooleanSelector(),
                vol.Optional(CONF_PAST_RAIN_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                ),
                vol.Optional(CONF_TEMPERATURE_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                ),
                **dict([
                    _number_field(self.cfg, CONF_BALANCE_THRESHOLD_MM,
                                  DEFAULT_BALANCE_THRESHOLD_MM, 0, 100, 0.5, "mm"),
                    _number_field(self.cfg, CONF_BALANCE_CAPACITY_MM,
                                  DEFAULT_BALANCE_CAPACITY_MM, 0, 200, 1, "mm"),
                    _number_field(self.cfg, CONF_BALANCE_FORECAST_WEIGHT_PCT,
                                  DEFAULT_BALANCE_FORECAST_WEIGHT_PCT, 0, 100, 5, "%"),
                    _number_field(self.cfg, CONF_BALANCE_ET_FACTOR,
                                  DEFAULT_BALANCE_ET_FACTOR, 0, 3, 0.1),
                    _number_field(self.cfg, CONF_BALANCE_LOOKBACK_DAYS,
                                  DEFAULT_BALANCE_LOOKBACK_DAYS, 0, 14, 0.5, "d"),
                    _number_field(self.cfg, CONF_FLOW_IDLE_THRESHOLD_LPM,
                                  DEFAULT_FLOW_IDLE_THRESHOLD_LPM, 0, 500, 0.1, "L/min"),
                    _number_field(self.cfg, CONF_FLOW_IDLE_MINUTES,
                                  DEFAULT_FLOW_IDLE_MINUTES, 0, 1440, 1, "min"),
                    _number_field(self.cfg, CONF_FLOW_DEVIATION_PCT,
                                  DEFAULT_FLOW_DEVIATION_PCT, 0, 500, 5, "%"),
                    _number_field(self.cfg, CONF_FLOW_GRACE_SECONDS,
                                  DEFAULT_FLOW_GRACE_SECONDS, 0, 3600, 10, "s"),
                    _number_field(self.cfg, CONF_FLOW_MAX_CONTINUOUS_MINUTES,
                                  DEFAULT_FLOW_MAX_CONTINUOUS_MINUTES, 0, 1440, 5, "min"),
                ]),
                vol.Optional(CONF_FLOW_SENSOR_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                ),
                vol.Optional(
                    CONF_FLOW_SENSOR_TYPE,
                    default=self.cfg.get(CONF_FLOW_SENSOR_TYPE)
                    or DEFAULT_FLOW_SENSOR_TYPE,
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            selector.SelectOptionDict(
                                value=FLOW_SENSOR_FLOW,
                                label="Portata istantanea (L/min)",
                            ),
                            selector.SelectOptionDict(
                                value=FLOW_SENSOR_TOTAL,
                                label="Consumo cumulativo (L)",
                            ),
                        ],
                        mode=selector.SelectSelectorMode.LIST,
                    )
                ),
                vol.Optional(
                    CONF_FLOW_ANOMALY_ENABLED,
                    default=bool(self.cfg.get(CONF_FLOW_ANOMALY_ENABLED)),
                ): selector.BooleanSelector(),
                vol.Optional(
                    CONF_FLOW_ANOMALY_NOTIFY,
                    default=self.cfg.get(CONF_FLOW_ANOMALY_NOTIFY) is not False,
                ): selector.BooleanSelector(),
            }
        )
        # Precompila entità se presenti (suggested value, svuotabili).
        suggested = {
            key: self.cfg[key]
            for key in (
                CONF_BATTERY_ENTITY, CONF_WEATHER_ENTITY,
                CONF_SOIL_MOISTURE_ENTITY, CONF_PAST_RAIN_ENTITY,
                CONF_TEMPERATURE_ENTITY, CONF_FLOW_SENSOR_ENTITY,
            )
            if self.cfg.get(key)
        }
        if suggested:
            schema = self.add_suggested_values_to_schema(schema, suggested)
        return self.async_show_form(step_id="general", data_schema=schema)
