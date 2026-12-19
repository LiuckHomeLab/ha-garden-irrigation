"""Sensore binario anomalia portata Giardino."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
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
    # Solo con un sensore portata/consumo configurato.
    if engine.flow_settings.get("flow_sensor_entity"):
        async_add_entities([AnomaliaPortataSensor(engine)])


class AnomaliaPortataSensor(GiardinoEntity, BinarySensorEntity):
    """On se un'anomalia di portata è attiva (solo segnalazione)."""

    _attr_icon = "mdi:water-alert"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, engine: GiardinoEngine) -> None:
        super().__init__(
            engine, "anomalia_portata", "Anomalia portata",
            "giardino_anomalia_portata",
        )

    @property
    def is_on(self) -> bool:
        return bool(self.engine.anomalies)

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "anomalie": self.engine.anomalies,
            "portata_misurata_l_min": self.engine.flow_lpm,
            "portata_attesa_l_min": self.engine.flow_expected_lpm,
            "ultima_anomalia": self.engine.last_anomaly,
        }
