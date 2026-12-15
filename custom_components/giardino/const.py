"""Costanti per Giardino."""

DOMAIN = "giardino"
VERSION = "0.1.2"

CONF_NOTIFY_SERVICE = "notify_service"
CONF_BATTERY_ENTITY = "battery_entity"
CONF_ZONES = "zones"
CONF_SCHEDULES = "schedules"
CONF_MASTER = "master_enabled"
CONF_MAX_MINUTES = "max_minutes_per_zone"

DEFAULT_NOTIFY_SERVICE = "notify.famiglia"
DEFAULT_MAX_MINUTES = 240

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

WEEKDAYS_IT = ["Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica"]
