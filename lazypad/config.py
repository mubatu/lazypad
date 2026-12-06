"""Settings kept in ~/.lazypad/config.json (created on first run)."""

import json
import secrets
from pathlib import Path

HOME = Path.home() / ".lazypad"
CONFIG_FILE = HOME / "config.json"
LOG_FILE = HOME / "lazypad.log"

# Any of these can be overridden in config.json.
DEFAULTS = {
    "port": 38450,
    "idle_stop_minutes": 120,
}


def load() -> dict:
    HOME.mkdir(parents=True, exist_ok=True)
    saved = {}
    if CONFIG_FILE.exists():
        try:
            saved = json.loads(CONFIG_FILE.read_text())
        except json.JSONDecodeError:
            saved = {}
    if not str(saved.get("pin", "")).isdigit():
        saved["pin"] = f"{secrets.randbelow(1_000_000):06d}"
        CONFIG_FILE.write_text(json.dumps(saved, indent=2) + "\n")
        CONFIG_FILE.chmod(0o600)
    return {**DEFAULTS, **saved}
