"""Sensori Giardino."""

from __future__ import annotations

import datetime as dt

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfLength, UnitOfTime, UnitOfVolume, UnitOfVolumeFlowRate
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN, STATE_DISABLED
from .engine import GiardinoEngine
from .logic import zone_flow_lpm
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
    entities += [
        LitriStagioneSensor(engine),
        MinutiStagioneSensor(engine),
        CicliStagioneSensor(engine),
        UltimoCicloLitriSensor(engine),
    ]
    # Sensori opzionali solo se la funzione è configurata (come i litri
    # per zona): il salvataggio opzioni ricarica e li crea.
    if engine.rain_settings.get("water_balance_enabled"):
        entities.append(BilancioIdricoSensor(engine))
    if engine.flow_settings.get("flow_sensor_entity"):
        entities.append(PortataMisurataSensor(engine))
    entities += [ZonaSensor(engine, zone) for zone in engine.zones]
    # Litri stagionali per zona solo dove la portata è nota: senza
    # portata un sensore a 0 sarebbe un numero inventato.
    entities += [
        ZonaLitriStagioneSensor(engine, zone)
        for zone in engine.zones
        if zone_flow_lpm(zone) is not None
    ]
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
        attrs: dict = {"valve": self._zone.get("valve", ""), "zone_id": self._zone["id"]}
        flow = zone_flow_lpm(self._zone)
        if flow is not None:
            attrs["portata_l_min"] = flow
        zone_season = (self.engine.season.get("zones") or {}).get(self._zone["id"])
        if zone_season:
            attrs["minuti_stagione"] = zone_season["minutes"]
            attrs["cicli_stagione"] = zone_season["cycles"]
            if float(zone_season.get("litres_known_minutes") or 0) > 0:
                attrs["litri_stagione"] = zone_season["litres"]
        return attrs


class _StagioneSensor(GiardinoEntity, SensorEntity):
    """Base riepilogo stagionale: totale con reset (last_reset)."""

    _attr_state_class = SensorStateClass.TOTAL

    @property
    def last_reset(self) -> dt.datetime | None:
        started = self.engine.season.get("started")
        if not started:
            return None
        try:
            parsed = dt.datetime.fromisoformat(str(started))
        except ValueError:
            return None
        return dt_util.as_utc(parsed) if parsed.tzinfo else parsed.replace(
            tzinfo=dt.timezone.utc
        )


class LitriStagioneSensor(_StagioneSensor):
    _attr_icon = "mdi:water"
    _attr_device_class = SensorDeviceClass.WATER
    _attr_native_unit_of_measurement = UnitOfVolume.LITERS
    _attr_suggested_display_precision = 0

    def __init__(self, engine: GiardinoEngine) -> None:
        super().__init__(
            engine, "litri_stagione", "Litri stagione (stimati)",
            "giardino_litri_stagione",
        )

    @property
    def native_value(self) -> float | None:
        # Nessuna portata nota: sconosciuto, non 0.
        if not self.engine.season_litres_known():
            return None
        return round(float(self.engine.season.get("litres") or 0), 1)

    @property
    def extra_state_attributes(self) -> dict:
        return {"stagione": self.engine.attributes()["stagione"]}


class MinutiStagioneSensor(_StagioneSensor):
    _attr_icon = "mdi:timer-outline"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_suggested_display_precision = 0

    def __init__(self, engine: GiardinoEngine) -> None:
        super().__init__(
            engine, "minuti_stagione", "Minuti stagione",
            "giardino_minuti_stagione",
        )

    @property
    def native_value(self) -> float:
        return round(float(self.engine.season.get("minutes") or 0), 1)


class CicliStagioneSensor(_StagioneSensor):
    _attr_icon = "mdi:counter"

    def __init__(self, engine: GiardinoEngine) -> None:
        super().__init__(
            engine, "cicli_stagione", "Cicli stagione",
            "giardino_cicli_stagione",
        )

    @property
    def native_value(self) -> int:
        return int(self.engine.season.get("cycles") or 0)


class UltimoCicloLitriSensor(GiardinoEntity, SensorEntity):
    # Niente device_class water: ammette solo total/total_increasing,
    # mentre i litri dell'ultimo ciclo sono una misura che sale e
    # scende (measurement) — la combinazione generava un warning HA.
    _attr_icon = "mdi:water-outline"
    _attr_native_unit_of_measurement = UnitOfVolume.LITERS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0

    def __init__(self, engine: GiardinoEngine) -> None:
        super().__init__(
            engine, "ultimo_ciclo_litri", "Ultimo ciclo litri (stimati)",
            "giardino_ultimo_ciclo_litri",
        )

    @property
    def native_value(self) -> float | None:
        last = self.engine.season.get("last_cycle") or {}
        # Chiave omessa se portata ignota: valore sconosciuto.
        return last.get("litres")

    @property
    def extra_state_attributes(self) -> dict:
        return {"ultimo_ciclo": self.engine.season.get("last_cycle")}


class ZonaLitriStagioneSensor(_StagioneSensor):
    _attr_icon = "mdi:water"
    _attr_device_class = SensorDeviceClass.WATER
    _attr_native_unit_of_measurement = UnitOfVolume.LITERS
    _attr_suggested_display_precision = 0

    def __init__(self, engine: GiardinoEngine, zone: dict) -> None:
        super().__init__(
            engine, f"zona_{zone['id']}_litri_stagione",
            f"Zona {zone['name']} litri stagione (stimati)",
            f"giardino_zona_{zone['id']}_litri_stagione",
        )
        self._zone = zone

    @property
    def native_value(self) -> float:
        zone_season = (self.engine.season.get("zones") or {}).get(
            self._zone["id"], {}
        )
        return round(float(zone_season.get("litres") or 0), 1)

    @property
    def extra_state_attributes(self) -> dict:
        zone_season = (self.engine.season.get("zones") or {}).get(
            self._zone["id"], {}
        )
        attrs: dict = {
            "zone_id": self._zone["id"],
            "portata_l_min": zone_flow_lpm(self._zone),
            "minuti_stagione": zone_season.get("minutes", 0.0),
            "cicli_stagione": zone_season.get("cycles", 0),
        }
        return attrs


class BilancioIdricoSensor(GiardinoEntity, SensorEntity):
    """Bilancio idrico stimato in mm (ultima decisione calcolata)."""

    _attr_icon = "mdi:water-percent"
    _attr_device_class = SensorDeviceClass.PRECIPITATION
    _attr_native_unit_of_measurement = UnitOfLength.MILLIMETERS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    def __init__(self, engine: GiardinoEngine) -> None:
        super().__init__(
            engine, "bilancio_idrico", "Bilancio idrico",
            "giardino_bilancio_idrico",
        )

    @property
    def native_value(self) -> float | None:
        decision = self.engine.last_decision or {}
        return decision.get("balance_mm")

    @property
    def extra_state_attributes(self) -> dict:
        return {"decisione": self.engine.last_decision}


class PortataMisurataSensor(GiardinoEntity, SensorEntity):
    """Portata misurata dal sensore configurato, in L/min."""

    _attr_icon = "mdi:water-pump"
    _attr_device_class = SensorDeviceClass.VOLUME_FLOW_RATE
    _attr_native_unit_of_measurement = UnitOfVolumeFlowRate.LITERS_PER_MINUTE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    def __init__(self, engine: GiardinoEngine) -> None:
        super().__init__(
            engine, "portata_misurata", "Portata misurata",
            "giardino_portata_misurata",
        )

    @property
    def native_value(self) -> float | None:
        return self.engine.flow_lpm

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "portata_attesa_l_min": self.engine.flow_expected_lpm,
            "anomalie": self.engine.anomalies,
            "ultima_anomalia": self.engine.last_anomaly,
        }
