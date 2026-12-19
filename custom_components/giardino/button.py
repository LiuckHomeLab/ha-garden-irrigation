"""Pulsanti Giardino."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .engine import GiardinoEngine
from .entity import GiardinoEntity

BUTTONS = [
    ("avvia", "Avvia irrigazione", "giardino_avvia", "mdi:play", "async_avvia_orario"),
    ("pausa", "Pausa irrigazione", "giardino_pausa", "mdi:pause", "async_pausa"),
    ("riprendi", "Riprendi irrigazione", "giardino_riprendi", "mdi:play-pause", "async_riprendi"),
    ("zona_successiva", "Zona successiva", "giardino_zona_successiva", "mdi:skip-next", "async_zona_successiva"),
    ("annulla", "Annulla irrigazione", "giardino_annulla", "mdi:stop", "async_annulla"),
]


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    engine: GiardinoEngine = hass.data[DOMAIN][entry.entry_id]
    entities = [GiardinoButton(engine, *spec) for spec in BUTTONS]
    entities.append(PosticipaButton(engine, 10))
    entities.append(PosticipaButton(engine, 30))
    entities.append(ResetStagioneButton(engine))
    async_add_entities(entities)


class GiardinoButton(GiardinoEntity, ButtonEntity):
    def __init__(self, engine, key, name, object_id, icon, method) -> None:
        super().__init__(engine, key, name, object_id)
        self._attr_icon = icon
        self._method = method

    async def async_press(self) -> None:
        await getattr(self.engine, self._method)()


class PosticipaButton(GiardinoEntity, ButtonEntity):
    _attr_icon = "mdi:timer-plus-outline"

    def __init__(self, engine: GiardinoEngine, minutes: int) -> None:
        super().__init__(
            engine, f"posticipa_{minutes}", f"Posticipa {minutes} minuti",
            f"giardino_posticipa_{minutes}",
        )
        self._minutes = minutes

    async def async_press(self) -> None:
        await self.engine.async_posticipa(self._minutes)


class ResetStagioneButton(GiardinoEntity, ButtonEntity):
    _attr_icon = "mdi:calendar-refresh-outline"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, engine: GiardinoEngine) -> None:
        super().__init__(
            engine, "reset_stagione", "Reset stagione irrigazione",
            "giardino_reset_stagione",
        )

    async def async_press(self) -> None:
        await self.engine.async_reset_stagione()
