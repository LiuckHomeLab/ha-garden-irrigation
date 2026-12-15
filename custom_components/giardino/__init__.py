"""Giardino: centralina di irrigazione con zone e orari variabili."""

from __future__ import annotations

import logging
import os

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN, VERSION
from .engine import GiardinoEngine

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR, Platform.SWITCH, Platform.BUTTON]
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
