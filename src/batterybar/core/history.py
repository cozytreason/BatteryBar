"""Battery level log for the History tab.

Separate from estimates.py on purpose: estimates keep "use time" since the
last charge, while this keeps real clock time across charges so the chart
can show charging, draining and gaps.

Stored in history_log.json next to settings.json: device ID, display name,
and (time, level, charging) points. At most one point per POINT_EVERY_S per
device, kept for KEEP_DAYS.
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Optional

from batterybar.core.models import ChargeState, MouseStatus, ReadingStatus

log = logging.getLogger(__name__)

POINT_EVERY_S = 5 * 60
KEEP_DAYS = 7
SAVE_EVERY_S = 5 * 60


class HistoryLog:
    def __init__(self, path: Optional[Path] = None, point_every_s: float = POINT_EVERY_S):
        self.path = path
        self.point_every_s = point_every_s
        self._d: dict[str, dict] = {}      # id -> {"name": str, "kind": str, "points": [[t, pct, charging], ...]}
        self._dirty = False
        self._last_save = 0.0
        if path is not None:
            self._load()

    def record(self, statuses: list[MouseStatus], now: Optional[float] = None) -> None:
        now = time.time() if now is None else now
        for m in statuses:
            r = m.reading
            if not m.connected or r.status != ReadingStatus.CURRENT or r.percent is None:
                continue
            entry = self._d.setdefault(m.info.device_id, {"name": m.info.display_name, "kind": m.info.kind, "points": []})
            entry["name"], entry["kind"] = m.info.display_name, m.info.kind
            pts = entry["points"]
            charging = r.charge_state in (ChargeState.CHARGING, ChargeState.FULL)
            if pts and now - pts[-1][0] < self.point_every_s and pts[-1][1] == r.percent and pts[-1][2] == charging:
                continue
            pts.append([now, r.percent, charging])
            self._dirty = True
        cutoff = now - KEEP_DAYS * 86400
        for entry in self._d.values():
            if entry["points"] and entry["points"][0][0] < cutoff:
                entry["points"] = [p for p in entry["points"] if p[0] >= cutoff]
                self._dirty = True
        if self._dirty and now - self._last_save >= SAVE_EVERY_S:
            self.save(now)

    def devices(self) -> list[tuple[str, str]]:
        """(device_id, name) for devices that have points, most recent first."""
        items = [(k, v) for k, v in self._d.items() if v["points"]]
        items.sort(key=lambda kv: kv[1]["points"][-1][0], reverse=True)
        return [(k, v["name"]) for k, v in items]

    def points(self, device_id: str, since: float) -> list[tuple[float, int, bool]]:
        entry = self._d.get(device_id)
        if not entry:
            return []
        return [(p[0], p[1], bool(p[2])) for p in entry["points"] if p[0] >= since]

    def save(self, now: Optional[float] = None) -> None:
        self._last_save = time.time() if now is None else now
        if self.path is None or not self._dirty:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps({"version": 1, "devices": self._d}), encoding="utf-8")
            tmp.replace(self.path)
            self._dirty = False
        except OSError:
            log.exception("could not save history log")

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            for k, v in raw.get("devices", {}).items():
                pts = [[float(p[0]), int(p[1]), bool(p[2])] for p in v.get("points", [])
                       if len(p) >= 3 and 0 <= int(p[1]) <= 100]
                self._d[str(k)] = {"name": str(v.get("name", k)), "kind": str(v.get("kind", "mouse")), "points": pts}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError, IndexError):
            log.warning("history log unreadable; starting fresh")
            self._d = {}
