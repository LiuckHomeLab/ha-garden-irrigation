"""Sensori Giardino."""

from __future__ import annotations

import datetime as dt

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN, STATE_DISABLED
from .engine import GiardinoEngine
from .entity import GiardinoEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    engine: GiardinoEngine = hass.data[DOMAIN][entry.entry_id]
    entities: list = [
        StatoSensor(engine),
        ZonaCorrenteSensor(engine),
        TempoRimanenteSensor(engine),
        ProssimaSensor(engine),
    ]
    entities += [ZonaSensor(engine, zone) for zone in engine.zones]
    async_add_entities(entities)


class StatoSensor(GiardinoEntity, SensorEntity):
    _attr_icon = "mdi:sprinkler-variant"

    def __init__(self, engine: GiardinoEngine) -> None:
        super().__init__(engine, "stato", "Irrigazione stato", "giardino_stato")

    @property
    def native_value(self) -> str:
        return self.engine.stato

    @property
    def extra_state_attributes(self) -> dict:
        return self.engine.attributes()


class ZonaCorrenteSensor(GiardinoEntity, SensorEntity):
    _attr_icon = "mdi:sprinkler"

    def __init__(self, engine: GiardinoEngine) -> None:
        super().__init__(engine, "zona_corrente", "Zona corrente", "giardino_zona_corrente")

    @property
    def native_value(self) -> str:
        attive = [i["name"] for i in self.engine.zone_attive()]
        return ", ".join(attive) if attive else "Nessuna"


class TempoRimanenteSensor(GiardinoEntity, SensorEntity):
    _attr_icon = "mdi:timer-outline"
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_device_class = SensorDeviceClass.DURATION

    def __init__(self, engine: GiardinoEngine) -> None:
        super().__init__(engine, "tempo_rimanente", "Tempo rimanente", "giardino_tempo_rimanente")

    @property
    def native_value(self) -> int:
        return self.engine.tempo_rimanente_min()


class ProssimaSensor(GiardinoEntity, SensorEntity):
    _attr_icon = "mdi:calendar-clock"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, engine: GiardinoEngine) -> None:
        super().__init__(engine, "prossima", "Prossima irrigazione", "giardino_prossima_irrigazione")

    @property
    def native_value(self) -> dt.datetime | None:
        if self.engine.stato == STATE_DISABLED:
            return None
        nxt = self.engine.prossima()
        return dt_util.as_utc(nxt[0]) if nxt else None

    @property
    def extra_state_attributes(self) -> dict:
        attrs = self.engine.attributes()
        return {"prossimo_orario": attrs["prossimo_orario"], "orari": attrs["orari"]}


class ZonaSensor(GiardinoEntity, SensorEntity):
    _attr_icon = "mdi:water-outline"

    def __init__(self, engine: GiardinoEngine, zone: dict) -> None:
        super().__init__(
            engine, f"zona_{zone['id']}", f"Zona {zone['name']}",
            f"giardino_zona_{zone['id']}",
        )
        self._zone = zone

    @property
    def native_value(self) -> str:
        if any(i["zone_id"] == self._zone["id"] for i in self.engine.zone_attive()):
            return "In irrigazione"
        state = self.hass.states.get(self._zone.get("valve", ""))
        if state is None or state.state in ("unavailable", "unknown"):
            return "Non disponibile"
        return "In attesa"

    @property
    def extra_state_attributes(self) -> dict:
        return {"valve": self._zone.get("valve", ""), "zone_id": self._zone["id"]}
