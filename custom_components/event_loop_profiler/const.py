"""Constants for the Event Loop Profiler."""

from typing import Final

DOMAIN: Final = "event_loop_profiler"
VERSION: Final = "0.4.0"

MODE_LIGHT: Final = "light"
MODE_DEEP: Final = "deep"

STATE_IDLE: Final = "idle"
STATE_RUNNING: Final = "running"
STATE_PAUSED: Final = "paused"

DEFAULT_THRESHOLD_MS: Final = 100
DEFAULT_MEDIUM_MS: Final = 500
DEFAULT_CRITICAL_MS: Final = 2000
MIN_THRESHOLD_MS: Final = 20
MAX_THRESHOLD_MS: Final = 60_000

DEEP_LIMIT_SECONDS: Final = 30 * 60
MAX_REPORTS: Final = 20
MAX_STARTUPS: Final = 20
TOP_CAUSES: Final = 7

PANEL_URL_PATH: Final = "event-loop-profiler"
STATIC_URL: Final = "/event_loop_profiler_static"
