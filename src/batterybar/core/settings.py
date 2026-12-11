"""Small JSON settings file, stored per user.

Windows: %APPDATA%\\BatteryBar\\settings.json
Other:   ~/.batterybar/settings.json   (only used for development / mock mode)

A corrupted file is backed up (settings.json.corrupt) rather than silently
overwritten, and valid individual values are kept where possible.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Optional

ALLOWED_INTERVALS = (30, 60, 120, 300)


@dataclass
class Settings:
    refresh_interval: int = 60          # seconds
    low_threshold: int = 20             # percent
    critical_threshold: int = 10        # percent
    notifications_enabled: bool = True
    notification_cooldown_min: int = 30
    show_unidentified_mice: bool = True
    estimates_enabled: bool = True      # time-left estimates
    # One card per known mouse across cable/dongle. Turn off only if you own
    # two of the same model and use them at the same time.
    merge_connection_modes: bool = True
    experimental_controllers: bool = True   # Xbox controllers via XInput (experimental)
    # Desktop app
    close_to_tray: bool = True          # closing the window keeps BatteryBar running in the tray
    launch_at_startup: bool = False     # mirrors the Windows "Run" entry the app manages
    # None = not asked yet, True/False = the user's answer.
    razer_queries_approved: Optional[bool] = None

    def validated(self) -> "Settings":
        s = Settings(**asdict(self))
        if s.refresh_interval not in ALLOWED_INTERVALS:
            s.refresh_interval = 60
        if not (1 <= s.critical_threshold <= 50):
            s.critical_threshold = 10
        if not (s.critical_threshold < s.low_threshold <= 80):
            s.low_threshold = max(20, s.critical_threshold + 5)
        if not (0 <= s.notification_cooldown_min <= 24 * 60):
            s.notification_cooldown_min = 30
        return s


def default_settings_path() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) / "BatteryBar" if appdata else Path.home() / ".batterybar"
    return base / "settings.json"


def load_settings(path: Optional[Path] = None) -> tuple[Settings, Optional[str]]:
    """Returns (settings, warning). warning is a user-facing message or None."""
    path = path or default_settings_path()
    if not path.exists():
        return Settings(), None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("top level is not an object")
    except (OSError, ValueError) as exc:
        backup = path.with_name(path.name + ".corrupt")
        try:
            path.replace(backup)
        except OSError:
            pass
        return Settings(), f"Settings file was unreadable ({exc}); defaults loaded, old file kept as {backup.name}."

    s = Settings()
    known = {f.name: f for f in fields(Settings)}
    for key, value in data.items():
        if key not in known:
            continue
        default = getattr(s, key)
        # keep a value only if its type matches the default's type
        if key == "razer_queries_approved":
            if value is None or isinstance(value, bool):
                setattr(s, key, value)
        elif isinstance(default, bool):
            if isinstance(value, bool):
                setattr(s, key, value)
        elif isinstance(default, int):
            if isinstance(value, int) and not isinstance(value, bool):
                setattr(s, key, value)
    return s.validated(), None


def save_settings(settings: Settings, path: Optional[Path] = None) -> None:
    path = path or default_settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(asdict(settings.validated()), indent=2), encoding="utf-8")
    tmp.replace(path)
