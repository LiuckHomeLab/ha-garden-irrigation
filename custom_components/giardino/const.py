"""Costanti per Giardino."""

DOMAIN = "giardino"
VERSION = "0.1.7"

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

DEFAULT_NOTIFY_SERVICE = "notify.famiglia"
DEFAULT_MAX_MINUTES = 240
DEFAULT_RAIN_FORECAST_MM = 2.0
DEFAULT_RAIN_FORECAST_HOURS = 12
DEFAULT_SOIL_THRESHOLD_PCT = 60.0
DEFAULT_RAIN_POSTPONE_HOURS = 24
DEFAULT_PRE_START_WARNING_MINUTES = 3
DEFAULT_PAUSE_TIMEOUT_MINUTES = 60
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

WEEKDAYS_IT = ["Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica"]
