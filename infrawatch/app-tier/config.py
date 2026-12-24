"""All settings come from environment variables (see infrawatch.env.example)."""
import os


def _bool(name, default):
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


DB_HOST = os.environ.get("DB_HOST", "127.0.0.1")
DB_PORT = int(os.environ.get("DB_PORT", "3306"))
DB_USER = os.environ.get("DB_USER", "")
DB_PASSWORD = os.environ.get("DB_PASSWORD", "")
DB_NAME = os.environ.get("DB_NAME", "infrawatch")
# Azure Database for MySQL requires TLS by default, so this is on unless you turn it off.
DB_SSL = _bool("DB_SSL", True)

COLLECT_INTERVAL = int(os.environ.get("COLLECT_INTERVAL", "15"))      # seconds between samples
HOST_ONLINE_SECONDS = int(os.environ.get("HOST_ONLINE_SECONDS", "60"))  # no sample for this long = offline
ALERT_COOLDOWN_MIN = int(os.environ.get("ALERT_COOLDOWN_MIN", "10"))  # don't repeat same alert sooner
RETENTION_HOURS = int(os.environ.get("RETENTION_HOURS", "24"))        # metrics older than this are deleted
