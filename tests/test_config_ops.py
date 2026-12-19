"""Test operazioni di configurazione Giardino, fuori da Home Assistant."""

import pathlib
import sys

sys.path.insert(
    0, str(pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "giardino")
)

import config_ops as ops  # noqa: E402


def base_cfg():
    return {
        "notify_service": "notify.famiglia",
        "battery_entity": "sensor.timer_battery",
        "zones": [
            {"id": "zona_1", "name": "Zona 1", "valve": "valve.a"},
            {"id": "zona_2", "name": "Zona 2", "valve": "valve.b"},
        ],
        "schedules": [
            {
                "id": "sera", "time": "22:00", "weekdays": list(range(7)),
                "mode": "sequenza", "enabled": True,
                "zones": {"zona_1": 10, "zona_2": 10},
            }
        ],
        "master_enabled": False,
        "max_minutes_per_zone": 240,
    }


def expect_error(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("atteso ValueError")


def test_add_update_remove_zone():
    cfg = base_cfg()
    zone = ops.add_zone(cfg, "Orto", "switch.orto")
    assert zone["id"] == "orto"
    dup = ops.add_zone(cfg, "Orto", "valve.c")
    assert dup["id"] == "orto_2"
    ops.update_zone(cfg, "orto", "Orto grande", "valve.orto")
    assert cfg["zones"][2] == {"id": "orto", "name": "Orto grande", "valve": "valve.orto"}
    ops.remove_zone(cfg, "zona_1")
    assert cfg["schedules"][0]["zones"] == {"zona_2": 10}  # pulizia orari
    expect_error(lambda: ops.add_zone(cfg, "X", "light.x"))
    expect_error(lambda: ops.add_zone(cfg, " ", "valve.x"))
    expect_error(lambda: ops.remove_zone(cfg, "inesistente"))


def test_schedule_crud_and_validation():
    cfg = base_cfg()
    sched = ops.add_schedule(cfg, "05:00", [0, 1, 2, 3, 4], "insieme",
                             {"zona_1": 5, "zona_2": 0})
    assert sched["zones"] == {"zona_1": 5.0}  # 0 = esclusa
    sid = sched["id"]
    ops.update_schedule(cfg, sid, "06:30:00", [], "sequenza",
                        {"zona_1": 5, "zona_2": 15}, enabled=False)
    updated = cfg["schedules"][-1]
    assert updated["id"] == sid and updated["time"] == "06:30"
    assert updated["enabled"] is False and updated["weekdays"] == []
    ops.set_schedule_enabled(cfg, sid, True)
    assert cfg["schedules"][-1]["enabled"] is True
    ops.remove_schedule(cfg, sid)
    assert len(cfg["schedules"]) == 1
    expect_error(lambda: ops.add_schedule(cfg, "25:00", [], "sequenza", {"zona_1": 5}))
    expect_error(lambda: ops.add_schedule(cfg, "05:00", [7], "sequenza", {"zona_1": 5}))
    expect_error(lambda: ops.add_schedule(cfg, "05:00", [], "parallelo", {"zona_1": 5}))
    expect_error(lambda: ops.add_schedule(cfg, "05:00", [], "sequenza", {"zona_1": -1}))
    expect_error(lambda: ops.add_schedule(cfg, "05:00", [], "sequenza", {"zona_9": 5}))
    expect_error(lambda: ops.add_schedule(cfg, "05:00", [], "sequenza", {"zona_1": 0}))


def test_update_general_cleared_stays_cleared():
    cfg = base_cfg()
    ops.update_general(cfg, notify_service="", battery_entity="")
    assert cfg["notify_service"] == "" and cfg["battery_entity"] == ""
    ops.update_general(cfg, max_minutes_per_zone=60)
    assert cfg["max_minutes_per_zone"] == 60
    assert cfg["notify_service"] == ""  # non toccato, non risorge
    expect_error(lambda: ops.update_general(cfg, notify_service="famiglia"))
    expect_error(lambda: ops.update_general(cfg, battery_entity="valve.x"))
    expect_error(lambda: ops.update_general(cfg, max_minutes_per_zone=0))


def test_update_general_rain_settings():
    cfg = base_cfg()  # config vecchia, senza chiavi pioggia
    ops.update_general(
        cfg,
        weather_entity="weather.meteo_home",
        rain_skip_enabled=True,
        rain_forecast_mm=3.5,
        rain_forecast_hours=6,
        soil_moisture_entity="sensor.umidita_terreno",
        soil_threshold_pct=55,
        rain_action="posticipa",
        rain_postpone_hours=12,
    )
    assert cfg["weather_entity"] == "weather.meteo_home"
    assert cfg["rain_skip_enabled"] is True
    assert cfg["rain_forecast_mm"] == 3.5 and cfg["rain_forecast_hours"] == 6
    assert cfg["soil_threshold_pct"] == 55
    assert cfg["rain_action"] == "posticipa" and cfg["rain_postpone_hours"] == 12
    # Svuotare le entità opzionali resta svuotato, il resto non si tocca.
    ops.update_general(cfg, weather_entity="", soil_moisture_entity="")
    assert cfg["weather_entity"] == "" and cfg["soil_moisture_entity"] == ""
    assert cfg["rain_skip_enabled"] is True
    expect_error(lambda: ops.update_general(cfg, weather_entity="sensor.x"))
    expect_error(lambda: ops.update_general(cfg, soil_moisture_entity="weather.x"))
    expect_error(lambda: ops.update_general(cfg, rain_action="rimanda"))
    expect_error(lambda: ops.update_general(cfg, rain_forecast_mm=-1))
    expect_error(lambda: ops.update_general(cfg, soil_threshold_pct=101))
    expect_error(lambda: ops.update_general(cfg, rain_postpone_hours=0))


def test_update_general_warning_and_pause_timeout():
    cfg = base_cfg()
    ops.update_general(cfg, pre_start_warning_minutes=3, pause_timeout_minutes=60)
    assert cfg["pre_start_warning_minutes"] == 3
    assert cfg["pause_timeout_minutes"] == 60
    ops.update_general(cfg, pre_start_warning_minutes=0, pause_timeout_minutes=0)
    assert cfg["pre_start_warning_minutes"] == 0
    assert cfg["pause_timeout_minutes"] == 0
    expect_error(lambda: ops.update_general(cfg, pre_start_warning_minutes=61))
    expect_error(lambda: ops.update_general(cfg, pause_timeout_minutes=-1))


def test_zone_flow_set_clear_keep():
    cfg = base_cfg()
    zone = ops.add_zone(cfg, "Orto", "switch.orto", flow_lpm=12.5)
    assert zone["flow_lpm"] == 12.5
    plain = ops.add_zone(cfg, "Prato", "switch.prato")
    assert "flow_lpm" not in plain  # ignota = chiave omessa
    ops.update_zone(cfg, "orto", "Orto", "switch.orto")  # KEEP
    assert cfg["zones"][-2]["flow_lpm"] == 12.5
    ops.update_zone(cfg, "orto", "Orto", "switch.orto", flow_lpm=None)  # svuota
    assert "flow_lpm" not in cfg["zones"][-2]
    ops.update_zone(cfg, "orto", "Orto", "switch.orto", flow_lpm=8)
    assert cfg["zones"][-2]["flow_lpm"] == 8
    ops.update_zone(cfg, "orto", "Orto", "switch.orto", flow_lpm=0)
    assert "flow_lpm" not in cfg["zones"][-2]
    expect_error(lambda: ops.add_zone(cfg, "X", "switch.x", flow_lpm=-1))
    expect_error(lambda: ops.add_zone(cfg, "X", "switch.x", flow_lpm="tanto"))
    expect_error(lambda: ops.update_zone(cfg, "orto", "Orto", "switch.orto", flow_lpm=501))


def test_update_general_season_reset_month():
    cfg = base_cfg()
    ops.update_general(cfg, season_reset_month=4)
    assert cfg["season_reset_month"] == 4
    ops.update_general(cfg, season_reset_month=0)
    assert cfg["season_reset_month"] == 0
    expect_error(lambda: ops.update_general(cfg, season_reset_month=13))
    expect_error(lambda: ops.update_general(cfg, season_reset_month=2.5))


def test_update_general_balance_and_flow():
    cfg = base_cfg()  # config vecchia, senza le nuove chiavi
    ops.update_general(
        cfg,
        water_balance_enabled=True,
        past_rain_entity="sensor.pioggia_48h",
        temperature_entity="sensor.temperatura_esterna",
        balance_threshold_mm=5,
        balance_capacity_mm=20,
        balance_forecast_weight_pct=70,
        balance_et_factor=1.2,
        balance_lookback_days=3,
        flow_sensor_entity="sensor.contatore_acqua",
        flow_sensor_type="consumo",
        flow_anomaly_enabled=True,
        flow_anomaly_notify=False,
        flow_idle_threshold_lpm=1,
        flow_idle_minutes=10,
        flow_deviation_pct=40,
        flow_grace_seconds=120,
        flow_max_continuous_minutes=180,
    )
    assert cfg["water_balance_enabled"] is True
    assert cfg["past_rain_entity"] == "sensor.pioggia_48h"
    assert cfg["balance_threshold_mm"] == 5 and cfg["balance_et_factor"] == 1.2
    assert cfg["flow_sensor_type"] == "consumo"
    assert cfg["flow_anomaly_enabled"] is True and cfg["flow_anomaly_notify"] is False
    assert cfg["flow_max_continuous_minutes"] == 180
    # Svuotare le entità resta svuotato; disattivare resta disattivato.
    ops.update_general(cfg, past_rain_entity="", flow_sensor_entity="",
                       water_balance_enabled=False, flow_anomaly_enabled=False)
    assert cfg["past_rain_entity"] == "" and cfg["flow_sensor_entity"] == ""
    assert cfg["water_balance_enabled"] is False
    assert cfg["flow_anomaly_enabled"] is False
    assert cfg["balance_threshold_mm"] == 5  # non toccato
    expect_error(lambda: ops.update_general(cfg, past_rain_entity="weather.x"))
    expect_error(lambda: ops.update_general(cfg, flow_sensor_type="litri"))
    expect_error(lambda: ops.update_general(cfg, balance_forecast_weight_pct=101))
    expect_error(lambda: ops.update_general(cfg, balance_et_factor=4))
    expect_error(lambda: ops.update_general(cfg, flow_deviation_pct=-1))
