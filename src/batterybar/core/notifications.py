"""Decides WHEN a low/critical battery alert should fire.

Rules (brief section 17):
* Fire when a CURRENT reading is at or below a threshold, once per crossing.
* Never fire on stale, unknown, unsupported or wired-only readings.
* Re-arm only after the level recovers by HYSTERESIS points or the mouse is
  seen charging, and then only after the cooldown has passed.
* A mouse that is already low when BatteryBar starts gets one alert.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional

from batterybar.core.models import BatteryType, ChargeState, MouseInfo, BatteryReading, ReadingStatus

HYSTERESIS = 5  # percentage points


@dataclass(frozen=True)
class Alert:
    device_id: str
    level: str          # "low" or "critical"
    percent: int
    title: str
    body: str


@dataclass
class _LevelState:
    armed: bool = True
    last_fired: Optional[float] = None


class NotificationTracker:
    def __init__(self, low: int = 20, critical: int = 10, cooldown_min: int = 30):
        self.low = low
        self.critical = critical
        self.cooldown_s = cooldown_min * 60
        self._state: dict[tuple[str, str], _LevelState] = {}

    def update(self, info: MouseInfo, reading: BatteryReading, now: Optional[float] = None) -> list[Alert]:
        now = time.time() if now is None else now
        if info.battery_type == BatteryType.NONE:
            return []
        if reading.status != ReadingStatus.CURRENT or reading.percent is None:
            return []   # never alert on stale / missing data, never re-arm on it either

        pct = reading.percent
        charging = reading.charge_state in (ChargeState.CHARGING, ChargeState.FULL)
        alerts: list[Alert] = []

        for level, threshold in (("critical", self.critical), ("low", self.low)):
            st = self._state.setdefault((info.device_id, level), _LevelState())
            if charging or pct >= threshold + HYSTERESIS:
                st.armed = True
                continue
            if pct <= threshold and st.armed and not charging:
                cooled = st.last_fired is None or (now - st.last_fired) >= self.cooldown_s
                if cooled:
                    st.armed = False
                    st.last_fired = now
                    alerts.append(self._make(info, level, pct))

        # If critical fired this round, the low alert is redundant.
        if any(a.level == "critical" for a in alerts):
            alerts = [a for a in alerts if a.level == "critical"]
            low_state = self._state.get((info.device_id, "low"))
            if low_state:
                low_state.armed = False
                low_state.last_fired = now
        return alerts

    @staticmethod
    def _make(info: MouseInfo, level: str, pct: int) -> Alert:
        replaceable = info.battery_type == BatteryType.REPLACEABLE_CELL
        if level == "critical":
            title = f"{info.display_name}: battery critical ({pct}%)"
            body = "Replace the battery now." if replaceable else "Charge it now."
        else:
            title = f"{info.display_name}: battery low ({pct}%)"
            body = "Battery low — replacement recommended." if replaceable else "Charge it soon."
        return Alert(info.device_id, level, pct, title, body)
