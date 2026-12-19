"""Costanti per Giardino."""

DOMAIN = "giardino"
VERSION = "0.1.9"

CONF_NOTIFY_SERVICE = "notify_service"
CONF_BATTERY_ENTITY = "battery_entity"
CONF_ZONES = "zones"
CONF_SCHEDULES = "schedules"
CONF_MASTER = "master_enabled"
CONF_MAX_MINUTES = "max_minutes_per_zone"
CONF_WEATHER_ENTITY = "weather_entity"
CONF_RAIN_SKIP_ENABLED = "rain_skip_enabled"
CONF_RAIN_FORECAST_MM = "rain_forecast_mm"
CONF_RAIN_FORECAST_HOURS = "rain_forecast_hours"
CONF_SOIL_MOISTURE_ENTITY = "soil_moisture_entity"
CONF_SOIL_THRESHOLD_PCT = "soil_threshold_pct"
CONF_RAIN_ACTION = "rain_action"
CONF_RAIN_POSTPONE_HOURS = "rain_postpone_hours"
CONF_PRE_START_WARNING_MINUTES = "pre_start_warning_minutes"
CONF_PAUSE_TIMEOUT_MINUTES = "pause_timeout_minutes"
CONF_SEASON_RESET_MONTH = "season_reset_month"
# Bilancio idrico (opzionale, spento di default).
CONF_WATER_BALANCE_ENABLED = "water_balance_enabled"
CONF_PAST_RAIN_ENTITY = "past_rain_entity"
CONF_TEMPERATURE_ENTITY = "temperature_entity"
CONF_BALANCE_THRESHOLD_MM = "balance_threshold_mm"
CONF_BALANCE_CAPACITY_MM = "balance_capacity_mm"
CONF_BALANCE_FORECAST_WEIGHT_PCT = "balance_forecast_weight_pct"
CONF_BALANCE_ET_FACTOR = "balance_et_factor"
CONF_BALANCE_LOOKBACK_DAYS = "balance_lookback_days"
# Anomalia portata/perdita (opzionale, spenta di default).
CONF_FLOW_SENSOR_ENTITY = "flow_sensor_entity"
CONF_FLOW_SENSOR_TYPE = "flow_sensor_type"
CONF_FLOW_ANOMALY_ENABLED = "flow_anomaly_enabled"
CONF_FLOW_ANOMALY_NOTIFY = "flow_anomaly_notify"
CONF_FLOW_IDLE_THRESHOLD_LPM = "flow_idle_threshold_lpm"
CONF_FLOW_IDLE_MINUTES = "flow_idle_minutes"
CONF_FLOW_DEVIATION_PCT = "flow_deviation_pct"
CONF_FLOW_GRACE_SECONDS = "flow_grace_seconds"
CONF_FLOW_MAX_CONTINUOUS_MINUTES = "flow_max_continuous_minutes"
# Chiave nella zona: portata opzionale in litri/minuto (assente = ignota).
FLOW_LPM = "flow_lpm"

# Nessun default personale: vuoto = nessuna notifica finché non configurato.
DEFAULT_NOTIFY_SERVICE = ""
DEFAULT_MAX_MINUTES = 240
DEFAULT_RAIN_FORECAST_MM = 2.0
DEFAULT_RAIN_FORECAST_HOURS = 12
DEFAULT_SOIL_THRESHOLD_PCT = 60.0
DEFAULT_RAIN_POSTPONE_HOURS = 24
DEFAULT_PRE_START_WARNING_MINUTES = 3
DEFAULT_PAUSE_TIMEOUT_MINUTES = 60
DEFAULT_SEASON_RESET_MONTH = 0  # 0 = solo reset manuale
DEFAULT_BALANCE_THRESHOLD_MM = 4.0
DEFAULT_BALANCE_CAPACITY_MM = 15.0
DEFAULT_BALANCE_FORECAST_WEIGHT_PCT = 80.0
DEFAULT_BALANCE_ET_FACTOR = 1.0
DEFAULT_BALANCE_LOOKBACK_DAYS = 2.0
FLOW_SENSOR_FLOW = "portata"
FLOW_SENSOR_TOTAL = "consumo"
DEFAULT_FLOW_SENSOR_TYPE = FLOW_SENSOR_FLOW
DEFAULT_FLOW_IDLE_THRESHOLD_LPM = 0.5
DEFAULT_FLOW_IDLE_MINUTES = 5.0
DEFAULT_FLOW_DEVIATION_PCT = 50.0
DEFAULT_FLOW_GRACE_SECONDS = 60.0
# 0 = usa il tetto di durata per zona come limite di flusso continuo.
DEFAULT_FLOW_MAX_CONTINUOUS_MINUTES = 0.0
RAIN_ACTION_SKIP = "salta"
RAIN_ACTION_POSTPONE = "posticipa"

MODE_PARALLEL = "insieme"
MODE_SEQUENTIAL = "sequenza"

STATE_WAITING = "In attesa"
STATE_RUNNING = "In corso"
STATE_PAUSED = "In pausa"
STATE_POSTPONED = "Posticipata"
STATE_DISABLED = "Disattivata"

EVENT_STARTED = "giardino_irrigazione_avviata"
EVENT_FINISHED = "giardino_irrigazione_finita"
EVENT_INTERRUPTED = "giardino_irrigazione_interrotta"
EVENT_SKIPPED = "giardino_irrigazione_saltata"
EVENT_FLOW_ANOMALY = "giardino_anomalia_portata"

WEEKDAYS_IT = ["Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica"]
