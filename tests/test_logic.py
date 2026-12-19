"""Test logica pura Giardino, eseguibili fuori da Home Assistant."""

import datetime as dt
import pathlib
import sys

sys.path.insert(
    0, str(pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "giardino")
)

from logic import (  # noqa: E402
    build_queue,
    due_schedules,
    next_run,
    schedule_matches_day,
    total_duration_minutes,
)

ZONES = {
    "zona_1": {"id": "zona_1", "name": "Zona 1", "valve": "valve.a"},
    "zona_2": {"id": "zona_2", "name": "Zona 2", "valve": "valve.b"},
}
SERA = {
    "id": "sera", "time": "22:00", "weekdays": list(range(7)),
    "mode": "sequenza", "enabled": True, "zones": {"zona_1": 10, "zona_2": 10},
}
MATTINA = {
    "id": "mattina", "time": "05:00", "weekdays": list(range(7)),
    "mode": "insieme", "enabled": True, "zones": {"zona_1": 5, "zona_2": 15},
}


def test_total_duration():
    assert total_duration_minutes(SERA) == 20       # sequenza = somma
    assert total_duration_minutes(MATTINA) == 15    # insieme = max
    assert total_duration_minutes({"mode": "sequenza", "zones": {"zona_1": 0}}) == 0


def test_next_run_same_day_and_tomorrow():
    now = dt.datetime(2026, 12, 15, 14, 0)  # martedì
    when, schedule = next_run([SERA, MATTINA], now)
    assert (when, schedule["id"]) == (dt.datetime(2026, 12, 15, 22, 0), "sera")
    now = dt.datetime(2026, 12, 15, 23, 0)
    when, schedule = next_run([SERA, MATTINA], now)
    assert (when, schedule["id"]) == (dt.datetime(2026, 12, 16, 5, 0), "mattina")


def test_next_run_weekdays_and_master():
    weekend = {**SERA, "weekdays": [5, 6]}  # sab, dom
    now = dt.datetime(2026, 12, 15, 14, 0)  # martedì
    when, _ = next_run([weekend], now)
    assert when == dt.datetime(2026, 12, 19, 22, 0)  # sabato
    assert next_run([SERA], now, master_enabled=False) is None
    assert next_run([{**SERA, "enabled": False}], now) is None


def test_weekday_matching():
    monday = dt.date(2026, 12, 14)
    assert monday.weekday() == 0
    assert schedule_matches_day({"weekdays": [0]}, monday)
    assert not schedule_matches_day({"weekdays": [1]}, monday)
    assert schedule_matches_day({"weekdays": []}, monday)  # vuoto = tutti


def test_due_and_queue_cap():
    now = dt.datetime(2026, 12, 15, 22, 0, 30)
    assert [s["id"] for s in due_schedules([SERA], now, set())] == ["sera"]
    assert due_schedules([SERA], now, {"2026-12-15:sera"}) == []
    queue = build_queue({**SERA, "zones": {"zona_1": 999, "zona_2": 0}}, ZONES, 240)
    assert queue == [
        {"zone_id": "zona_1", "name": "Zona 1", "valve": "valve.a", "minutes": 240}
    ]


from logic import evaluate_wet, forecast_precipitation_mm  # noqa: E402

RAIN = {
    "rain_skip_enabled": True,
    "rain_forecast_mm": 2,
    "rain_forecast_hours": 12,
    "soil_threshold_pct": 60,
}


def test_evaluate_wet_disabled_and_missing():
    assert evaluate_wet({**RAIN, "rain_skip_enabled": False}, "rainy", 10, 90) == (False, None)
    assert evaluate_wet({}, "rainy", 10, 90) == (False, None)  # config vecchia
    assert evaluate_wet(RAIN) == (False, None)                 # dati mancanti
    assert evaluate_wet(RAIN, "unavailable", None, None) == (False, None)


def test_evaluate_wet_raining():
    for condition in ("rainy", "pouring", "lightning-rainy", "snowy-rainy"):
        wet, reason = evaluate_wet(RAIN, condition)
        assert wet and reason == "pioggia in corso"
    assert evaluate_wet(RAIN, "sunny") == (False, None)
    assert evaluate_wet(RAIN, "cloudy", 0.5, 40) == (False, None)


def test_evaluate_wet_forecast_threshold():
    wet, reason = evaluate_wet(RAIN, "cloudy", forecast_mm=4.5)
    assert wet and "4.5 mm" in reason and "12 ore" in reason
    assert evaluate_wet(RAIN, "cloudy", forecast_mm=1.9) == (False, None)
    assert evaluate_wet(RAIN, "cloudy", forecast_mm=2)[0] is True  # soglia inclusa


def test_evaluate_wet_soil_threshold():
    wet, reason = evaluate_wet(RAIN, "sunny", soil_pct=72)
    assert wet and "72%" in reason and "60%" in reason
    assert evaluate_wet(RAIN, "sunny", soil_pct=59) == (False, None)
    assert evaluate_wet(RAIN, "sunny", soil_pct=60)[0] is True


def test_forecast_precipitation_window():
    now = dt.datetime(2026, 7, 15, 21, 30, tzinfo=dt.timezone.utc)
    forecast = [
        {"datetime": "2026-07-15T20:00:00+00:00", "precipitation": 5},   # passata
        {"datetime": "2026-07-15T21:00:00+00:00", "precipitation": 1.5}, # ora corrente
        {"datetime": "2026-07-15T23:00:00+00:00", "precipitation": 2},
        {"datetime": "2026-07-16T10:00:00+00:00", "precipitation": 9},   # oltre 12h
        {"datetime": "2026-07-15T22:00:00+00:00", "precipitation": None},
        {"precipitation": 0.5},                                            # senza datetime
    ]
    assert forecast_precipitation_mm(forecast, now, 12) == 4.0
    assert forecast_precipitation_mm([], now, 12) is None
    assert forecast_precipitation_mm(None, now, 12) is None
    assert forecast_precipitation_mm([{"condition": "sunny"}], now, 12) is None


from logic import (  # noqa: E402
    empty_season,
    estimate_litres,
    normalize_season,
    queue_estimate_litres,
    record_cycle,
    reset_season,
    schedule_estimate_litres,
    season_litres_complete,
    season_reset_due,
    zone_flow_lpm,
)

ZONES_FLOW = {
    "zona_1": {"id": "zona_1", "name": "Zona 1", "valve": "valve.a", "flow_lpm": 10},
    "zona_2": {"id": "zona_2", "name": "Zona 2", "valve": "valve.b"},
}


def test_flow_and_estimate_omit_unknown():
    assert zone_flow_lpm(ZONES_FLOW["zona_1"]) == 10
    assert zone_flow_lpm(ZONES_FLOW["zona_2"]) is None
    assert zone_flow_lpm({"flow_lpm": 0}) is None
    assert zone_flow_lpm({"flow_lpm": "x"}) is None
    assert estimate_litres(12, 10) == 120
    assert estimate_litres(12, None) is None
    queue = build_queue(SERA, ZONES_FLOW, 240)
    assert queue[0]["flow_lpm"] == 10 and "flow_lpm" not in queue[1]
    # Totale omesso se una zona attiva ha portata ignota.
    assert queue_estimate_litres(queue) is None
    assert schedule_estimate_litres(SERA, ZONES_FLOW) is None
    only_known = {**SERA, "zones": {"zona_1": 10}}
    assert schedule_estimate_litres(only_known, ZONES_FLOW) == 100
    assert schedule_estimate_litres({**SERA, "zones": {"zona_1": 999}}, ZONES_FLOW, 60) == 600


def test_record_cycle_season_partial_and_reset():
    season = empty_season("2027-04-01T00:00:00+02:00")
    last = record_cycle(
        season,
        [
            {"zone_id": "zona_1", "name": "Zona 1", "minutes": 10, "flow_lpm": 10},
            {"zone_id": "zona_2", "name": "Zona 2", "minutes": 5},
            {"zone_id": "zona_3", "name": "Zona 3", "minutes": 0, "flow_lpm": 5},
        ],
        when="2027-06-01T22:20:00+02:00", label="Orario 22:00",
    )
    assert last["minutes"] == 15 and "litres" not in last  # totale omesso
    assert last["zones"]["zona_1"]["litres"] == 100
    assert "litres" not in last["zones"]["zona_2"]
    assert season["cycles"] == 1 and season["minutes"] == 15
    assert season["litres"] == 100 and not season_litres_complete(season)
    assert season["zones"]["zona_1"]["cycles"] == 1
    assert "zona_3" not in season["zones"]
    # Ciclo annullato con minuti effettivi parziali.
    last2 = record_cycle(
        season,
        [{"zone_id": "zona_1", "name": "Zona 1", "minutes": 2.5, "flow_lpm": 10}],
        when="2027-06-02T22:05:00+02:00", label="Manuale", completed=False,
    )
    assert last2["litres"] == 25 and last2["completed"] is False
    assert season["cycles"] == 2 and season["litres"] == 125
    assert record_cycle(season, [{"zone_id": "z", "minutes": 0}],
                        when="x", label="y") is None
    fresh = reset_season(season, "2028-04-01T00:00:00+02:00")
    assert fresh["cycles"] == 0 and fresh["minutes"] == 0 and fresh["litres"] == 0
    assert fresh["previous"]["cycles"] == 2
    assert "previous" not in fresh["previous"]
    # Storage vecchio/assente tollerato.
    assert normalize_season(None, started="2027-01-01")["started"] == "2027-01-01"
    assert normalize_season({"cycles": "x"})["cycles"] == 0


def test_season_reset_due():
    season = empty_season("2027-06-01T00:00:00+02:00")
    assert season_reset_due(season, dt.date(2028, 4, 1), 4) is True
    assert season_reset_due(season, dt.date(2028, 3, 31), 4) is False
    assert season_reset_due(season, dt.date(2028, 4, 1), 0) is False
    fresh = empty_season("2028-04-01T00:00:00+02:00")
    assert season_reset_due(fresh, dt.date(2028, 5, 1), 4) is False


from logic import (  # noqa: E402
    convert_flow_to_lpm,
    convert_precipitation_to_mm,
    convert_temperature_to_c,
    convert_volume_to_litres,
    cumulative_flow_lpm,
    estimate_et_mm_day,
    evaluate_flow_anomalies,
    evaluate_water_balance,
    flow_deviation,
    forecast_temperature_c,
)

BALANCE = {
    "water_balance_enabled": True,
    "balance_threshold_mm": 4,
    "balance_capacity_mm": 15,
    "balance_forecast_weight_pct": 80,
    "balance_et_factor": 1,
    "balance_lookback_days": 2,
    "soil_threshold_pct": 60,
}


def test_et_estimate():
    assert estimate_et_mm_day(25) == 3.0
    assert estimate_et_mm_day(5) == 0.0
    assert estimate_et_mm_day(50) == 6.75  # tetto 7 x fattore
    assert estimate_et_mm_day(25, factor=0.5) == 1.5
    assert estimate_et_mm_day(None) is None  # ignota, mai inventata


def test_water_balance_skip_and_irrigate():
    # 8 passata + 2 prevista x80% - ET 3x2 = 3.6 < 4: irriga, motivo chiaro.
    d = evaluate_water_balance(BALANCE, "sunny", 8, 2, None, 25)
    assert d["skip"] is False and d["balance_mm"] == 3.6
    assert "bilancio idrico 3.6 mm" in d["reason"] and "ET stimata 6 mm" in d["reason"]
    # Più pioggia passata: sopra soglia, salta.
    d = evaluate_water_balance(BALANCE, "cloudy", 12, 2, None, 25)
    assert d["skip"] is True and d["balance_mm"] == 7.6
    # Capacità terreno: 100 mm passati non contano oltre 15.
    d = evaluate_water_balance(BALANCE, "cloudy", 100, 0, None, 25)
    assert d["balance_mm"] == 9.0
    # Caldo forte asciuga: ET alta porta sotto soglia.
    d = evaluate_water_balance(BALANCE, "sunny", 8, 0, None, 35)
    assert d["skip"] is False and d["et_mm"] == 9.0


def test_water_balance_vetoes_and_missing_data():
    assert evaluate_water_balance(BALANCE, "rainy", 0, 0, 10, 25)["skip"] is True
    d = evaluate_water_balance(BALANCE, "sunny", 0, 0, 72, 25)
    assert d["skip"] is True and "72%" in d["reason"]
    # Senza pioggia passata né prevista: ignoto, non blocca.
    d = evaluate_water_balance(BALANCE, "sunny", None, None, 30, 25)
    assert d["skip"] is False and d["balance_mm"] is None
    assert "pioggia passata" in d["dati_mancanti"]
    # Solo prevista, senza temperatura: ET omessa e dichiarata.
    d = evaluate_water_balance(BALANCE, "cloudy", None, 10, None, None)
    assert d["balance_mm"] == 8.0 and d["skip"] is True
    assert "temperatura/ET" in d["dati_mancanti"] and d["et_mm"] is None
    # Disattivato: mai salto dal modello.
    d = evaluate_water_balance({**BALANCE, "water_balance_enabled": False},
                               "rainy", 50, 50, 90, 10)
    assert d["skip"] is False


def test_forecast_temperature_window():
    now = dt.datetime(2026, 7, 15, 21, 30, tzinfo=dt.timezone.utc)
    forecast = [
        {"datetime": "2026-07-15T21:00:00+00:00", "temperature": 28},
        {"datetime": "2026-07-15T23:00:00+00:00", "temperature": 24},
        {"datetime": "2026-07-16T10:00:00+00:00", "temperature": 35},  # fuori
        {"datetime": "2026-07-15T22:00:00+00:00"},                      # senza temp
    ]
    assert forecast_temperature_c(forecast, now, 12) == 26.0
    assert forecast_temperature_c([], now, 12) is None
    assert forecast_temperature_c([{"condition": "sunny"}], now, 12) is None


FLOW = {
    "flow_anomaly_enabled": True,
    "flow_idle_threshold_lpm": 0.5,
    "flow_idle_minutes": 5,
    "flow_deviation_pct": 50,
    "flow_grace_seconds": 60,
}


def test_flow_conversions_and_cumulative():
    assert convert_flow_to_lpm(600, "L/h") == 10
    assert convert_flow_to_lpm(0.6, "m³/h") == 10
    assert convert_flow_to_lpm(10, None) == 10  # ignota = L/min
    assert convert_flow_to_lpm("x", "L/min") is None
    assert convert_volume_to_litres(2, "m³") == 2000
    assert convert_precipitation_to_mm(1, "in") == 25.4
    assert convert_temperature_to_c(77, "°F") == 25.0
    # 20 L in 2 minuti = 10 L/min; finestra corta o reset = ignota.
    assert cumulative_flow_lpm([(0, 100), (120, 120)]) == 10
    assert cumulative_flow_lpm([(0, 100), (10, 101)]) is None
    assert cumulative_flow_lpm([(0, 100), (120, 5)]) is None


def test_flow_anomaly_outside_cycle():
    assert evaluate_flow_anomalies(FLOW, 3, irrigating=False,
                                   outside_cycle_minutes=4) == []
    anomalies = evaluate_flow_anomalies(FLOW, 3, irrigating=False,
                                        outside_cycle_minutes=6)
    assert [a["type"] for a in anomalies] == ["flusso_fuori_ciclo"]
    assert "possibile perdita" in anomalies[0]["reason"]
    # Sotto soglia o in ciclo: nessuna anomalia fuori ciclo.
    assert evaluate_flow_anomalies(FLOW, 0.4, irrigating=False,
                                   outside_cycle_minutes=60) == []
    assert evaluate_flow_anomalies(FLOW, 3, irrigating=True,
                                   outside_cycle_minutes=60) == []


def test_flow_anomaly_deviation_and_duration():
    assert flow_deviation(16, 10, 50) == "alta"
    assert flow_deviation(4, 10, 50) == "bassa"
    assert flow_deviation(12, 10, 50) is None
    assert flow_deviation(16, None, 50) is None  # atteso ignoto: niente
    # Deviazione non ancora confermata (grazia 60 s): nessuna anomalia.
    assert evaluate_flow_anomalies(FLOW, 20, 10, irrigating=True,
                                   deviation_minutes=0.5) == []
    anomalies = evaluate_flow_anomalies(FLOW, 20, 10, irrigating=True,
                                        deviation_minutes=2)
    assert [a["type"] for a in anomalies] == ["portata_anomala"]
    assert "20 L/min contro 10" in anomalies[0]["reason"]
    # Portata quasi zero in irrigazione: anomala bassa.
    anomalies = evaluate_flow_anomalies(FLOW, 0, 10, irrigating=True,
                                        deviation_minutes=2)
    assert anomalies[0]["type"] == "portata_anomala" and "bassa" in anomalies[0]["reason"]
    # Durata eccessiva anche fuori ciclo, oltre il limite.
    anomalies = evaluate_flow_anomalies(
        FLOW, 3, irrigating=False, outside_cycle_minutes=300,
        continuous_minutes=300, max_continuous_minutes=240)
    assert [a["type"] for a in anomalies] == [
        "flusso_fuori_ciclo", "durata_eccessiva"]
    # Disattivata o sensore ignoto: mai anomalie.
    assert evaluate_flow_anomalies({**FLOW, "flow_anomaly_enabled": False},
                                   99, 1, irrigating=False,
                                   outside_cycle_minutes=999) == []
    assert evaluate_flow_anomalies(FLOW, None, 1, irrigating=False,
                                   outside_cycle_minutes=999) == []
