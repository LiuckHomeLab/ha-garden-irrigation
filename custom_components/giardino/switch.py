"""Interruttore generale Giardino."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .engine import GiardinoEngine
from .entity import GiardinoEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    engine: GiardinoEngine = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([MasterSwitch(engine)])


class MasterSwitch(GiardinoEntity, SwitchEntity):
    _attr_icon = "mdi:sprinkler-variant"

    def __init__(self, engine: GiardinoEngine) -> None:
        super().__init__(engine, "master", "Irrigazione automatica", "giardino_irrigazione_automatica")

    @property
    def is_on(self) -> bool:
        return self.engine.master

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.engine.async_set_master(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.engine.async_set_master(False)
