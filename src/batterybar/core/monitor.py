"""The application core: one refresh = discover mice, read batteries, decide
what to show, decide what to alert on.

It knows nothing about the console or any future GUI, and nothing about
USB packets. Providers do the hardware work; this module just coordinates.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Optional

from batterybar.core.models import (
    BatteryReading, BatteryType, ChargeState, ConnectionMode, DiscoveredMouse, MouseInfo,
    MouseStatus, ReadingStatus,
)
from batterybar.core.estimates import RuntimeEstimator
from batterybar.core.notifications import Alert, NotificationTracker
from batterybar.providers.base import BatteryProvider, DiscoverySource

log = logging.getLogger(__name__)

FORGET_AFTER_S = 10 * 60          # drop a disconnected mouse from the list after this
MAX_BACKOFF_CYCLES = 4            # skip at most this many refreshes after failures
_FAILURE_STATUSES = {ReadingStatus.ERROR, ReadingStatus.PERMISSION_DENIED}


@dataclass
class _Record:
    info: MouseInfo
    interface_key: str
    last_seen: float
    connected: bool = True
    reading: Optional[BatteryReading] = None
    last_good: Optional[BatteryReading] = None
    failures: int = 0
    skip_cycles: int = 0
    preferred_key: Optional[str] = None   # connection path that answered last
    note: Optional[str] = None


@dataclass
class Snapshot:
    mice: list[MouseStatus]
    alerts: list[Alert]
    source_errors: list[str] = field(default_factory=list)
    timestamp: float = field(default_factory=time.time)

    @property
    def battery_mice(self) -> list[MouseStatus]:
        return [m for m in self.mice if m.info.battery_type != BatteryType.NONE]

    def lowest(self) -> Optional[MouseStatus]:
        """Lowest CURRENT reading; falls back to stale only if nothing is current."""
        for wanted in (ReadingStatus.CURRENT, ReadingStatus.STALE):
            cands = [m for m in self.mice if m.connected and m.reading.status == wanted and m.reading.percent is not None]
            if cands:
                return min(cands, key=lambda m: m.reading.percent)
        return None


class Monitor:
    def __init__(self, sources: list[DiscoverySource], providers: list[BatteryProvider],
                 refresh_interval: int = 60, tracker: Optional[NotificationTracker] = None,
                 clock=time.time, estimator: Optional[RuntimeEstimator] = None):
        self.sources = sources
        self.providers = providers
        self.refresh_interval = refresh_interval
        self.tracker = tracker or NotificationTracker()
        self._clock = clock
        self.estimator = estimator          # None = time-left estimates switched off
        self._records: dict[str, _Record] = {}

    @property
    def stale_after_s(self) -> float:
        return max(3 * self.refresh_interval, 180)

    # ------------------------------------------------------------------
    def refresh(self) -> Snapshot:
        now = self._clock()
        errors: list[str] = []
        discovered: list[DiscoveredMouse] = []
        for src in self.sources:
            try:
                discovered.extend(src.discover())
            except Exception as exc:  # one broken source must not stop the others
                log.exception("discovery source %s failed", src.name)
                errors.append(f"{src.name}: {exc}")

        seen_ids = set()
        for mouse in discovered:
            if mouse.device_id in seen_ids:
                log.warning("duplicate device id %s from discovery; ignoring second copy", mouse.device_id)
                continue
            seen_ids.add(mouse.device_id)
            self._update_one(mouse, now)

        for dev_id, rec in list(self._records.items()):
            if dev_id in seen_ids:
                continue
            if rec.connected:
                rec.connected = False
                rec.reading = BatteryReading(ReadingStatus.DISCONNECTED, message=_gone_message(rec.info),
                                             timestamp=now)
            if now - rec.last_seen > FORGET_AFTER_S:
                del self._records[dev_id]

        statuses: list[MouseStatus] = []
        alerts: list[Alert] = []
        for rec in self._records.values():
            shown = self._effective_reading(rec, now)
            est = None
            if self.estimator is not None and rec.connected:
                try:
                    self.estimator.update(rec.info, shown, now)
                    est = self.estimator.estimate(rec.info, shown)
                except Exception:
                    log.exception("estimate failed for %s", rec.info.device_id)
            statuses.append(MouseStatus(rec.info, shown, rec.connected, rec.last_seen, rec.note, est))
            if rec.connected:
                alerts.extend(self.tracker.update(rec.info, shown, now))

        statuses.sort(key=_sort_key)
        if self.estimator is not None:
            self.estimator.save()
        return Snapshot(statuses, alerts, errors, now)

    # ------------------------------------------------------------------
    def _update_one(self, mouse: DiscoveredMouse, now: float) -> None:
        rec = self._records.get(mouse.device_id)
        if rec is None:
            rec = _Record(mouse.info, mouse.interface_key, now)
            self._records[mouse.device_id] = rec
        rec.note = mouse.note
        rec.last_seen = now
        rec.connected = True

        if mouse.info.battery_type == BatteryType.NONE:
            self._switch_path(rec, mouse)
            rec.info = mouse.info
            rec.reading = BatteryReading(ReadingStatus.NOT_APPLICABLE, charge_state=ChargeState.NOT_APPLICABLE,
                                         message="USB powered — no battery", timestamp=now)
            return

        # All connection paths of this mouse, the one that worked last time first.
        paths = [mouse] + list(mouse.alternates)
        if rec.preferred_key:
            paths.sort(key=lambda p: p.interface_key != rec.preferred_key)
        readable = []
        for p in paths:
            prov = next((pr for pr in self.providers if _safe_handles(pr, p)), None)
            if prov is not None:
                readable.append((p, prov))
        if not readable:
            self._switch_path(rec, paths[0])
            rec.info = paths[0].info
            rec.reading = BatteryReading(
                ReadingStatus.UNSUPPORTED, timestamp=now,
                message="Detected, but BatteryBar can't read this mouse's battery yet.")
            return

        if rec.skip_cycles > 0:      # backing off after repeated failures
            rec.skip_cycles -= 1
            return

        first = chosen = None
        for path, provider in readable:
            try:
                reading = provider.read(path)
            except Exception as exc:
                log.exception("provider %s crashed reading %s", provider.name, path.device_id)
                reading = BatteryReading(ReadingStatus.ERROR, source=provider.name, timestamp=now,
                                         message=f"Provider hit an unexpected problem ({type(exc).__name__}).")
            if first is None:
                first = (path, reading)
            if reading.status == ReadingStatus.CURRENT:
                chosen = (path, reading)
                break
        path, reading = chosen or first   # nothing answered: report the preferred path's problem

        self._switch_path(rec, path)
        rec.info = path.info

        # Hybrid-mode guard: a reply from an older connection path is ignored.
        if reading.interface_key is not None and reading.interface_key != rec.interface_key:
            log.warning("discarding reading for %s from old interface %s", mouse.device_id, reading.interface_key)
            return

        if reading.status in _FAILURE_STATUSES:
            rec.failures += 1
            rec.skip_cycles = min(rec.failures - 1, MAX_BACKOFF_CYCLES)
        else:
            rec.failures = 0
        if reading.status == ReadingStatus.CURRENT:
            rec.last_good = reading
            rec.preferred_key = path.interface_key
        rec.reading = reading

    @staticmethod
    def _switch_path(rec: "_Record", path: DiscoveredMouse) -> None:
        """Connection path changed (e.g. 2.4 GHz -> cable). Old readings
        describe the old path: keep them only as "last known"."""
        if rec.interface_key == path.interface_key:
            return
        log.info("%s changed interface %s -> %s", path.device_id, rec.interface_key, path.interface_key)
        rec.interface_key = path.interface_key
        rec.failures = rec.skip_cycles = 0
        if rec.last_good is not None:
            rec.last_good = rec.last_good.as_stale()
        rec.reading = rec.last_good       # never keep the old path's reading as CURRENT

    def _effective_reading(self, rec: _Record, now: float) -> BatteryReading:
        r = rec.reading or BatteryReading(ReadingStatus.UNAVAILABLE, timestamp=now)
        if r.status == ReadingStatus.CURRENT and now - r.timestamp > self.stale_after_s:
            return r.as_stale()
        if r.status in (ReadingStatus.CURRENT, ReadingStatus.NOT_APPLICABLE, ReadingStatus.UNSUPPORTED):
            return r
        # No fresh value: show the last good one as STALE, if it isn't ancient,
        # but keep the current problem's explanation.
        if rec.connected and rec.last_good is not None and now - rec.last_good.timestamp <= FORGET_AFTER_S:
            stale = rec.last_good.as_stale()
            from dataclasses import replace
            return replace(stale, message=r.message)
        return r

    def close(self) -> None:
        for p in self.providers:
            try:
                p.close()
            except Exception:
                log.exception("closing provider %s", p.name)
        for s in self.sources:
            try:
                s.close()
            except Exception:
                log.exception("closing source %s", s.name)


def _gone_message(info: MouseInfo) -> str:
    return {
        ConnectionMode.WIRELESS_24GHZ: "Wireless dongle/receiver no longer detected.",
        ConnectionMode.WIRED_USB: "Cable connection no longer detected.",
        ConnectionMode.BLUETOOTH: "Bluetooth connection no longer detected.",
    }.get(info.connection_mode, "Mouse is no longer detected.")


def _safe_handles(provider: BatteryProvider, mouse: DiscoveredMouse) -> bool:
    try:
        return provider.handles(mouse)
    except Exception:
        log.exception("provider %s.handles failed", provider.name)
        return False


def _sort_key(m: MouseStatus):
    # connected first, then battery mice by level (lowest first), then the rest by name
    has = m.reading.percent is not None
    return (not m.connected, not has, m.reading.percent if has else 0, m.info.display_name.lower())
