"""Token storage helpers.

In-memory token storage is used by the library client internally. For the
CLI, tokens are persisted to ``~/.satellytics/config.json``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .exceptions import SatellyticsError

CONFIG_DIR = Path.home() / ".satellytics"
CONFIG_PATH = CONFIG_DIR / "config.json"


def load_config() -> dict[str, Any]:
    """Return the CLI config file contents, or an empty dict if missing."""
    if not CONFIG_PATH.exists():
        return {}
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def save_config(data: dict[str, Any]) -> None:
    """Persist the CLI config file."""
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError as exc:
        raise SatellyticsError(f"Could not write config file at {CONFIG_PATH}") from exc


def save_token(token: str) -> None:
    """Persist an API token for use by the CLI."""
    config = load_config()
    config["token"] = token
    save_config(config)


def load_token() -> str | None:
    """Load a previously persisted API token, if present."""
    config = load_config()
    token = config.get("token")
    return token if isinstance(token, str) and token else None
