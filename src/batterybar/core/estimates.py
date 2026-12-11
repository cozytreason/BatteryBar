"""Time-left estimates from each mouse's own battery history.

Three sources, best first. The screen always says which one is in use:

1. measured  - a trend line through this charge's readings (the real thing);
2. previous  - the drain rate learned on an earlier charge / earlier cells,
               so there's no wait after every recharge or battery swap;
3. rated     - the manufacturer's published battery life, only until
               BatteryBar has learned anything for this mouse.

If none of these exist (unknown mouse, first run): "still learning".

Time only counts while BatteryBar was running and the mouse answered: gaps
longer than max_gap_s (PC off, app closed, mouse off) count as max_gap_s.
So "h of use" means hours of use like recent use, not calendar time.

Never estimated: charging/full, wired-only, stale or unknown readings.
A level rise (charged, new cells) restarts the measured trend but keeps the
learned rate.

Readings with a finer level (Razer reports 0-255, i.e. ~0.4% steps) need
less history (45 min, 1.5 points) than whole-percent readings (2 h, 3 points).

History is saved to history.json next to settings.json: device IDs, model
IDs, times and battery levels only.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from batterybar.core.models import BatteryReading, BatteryType, ChargeState, MouseInfo, ReadingStatus

log = logging.getLogger(__name__)

MAX_SAMPLES = 400               # per device
FORGET_DEVICE_AFTER_S = 30 * 24 * 3600
RISE_RESETS_AT = 2.0            # percentage points up => charged / new cells


@dataclass(frozen=True)
class EstimatorConfig:
    # whole-percent readings
    min_span_s: float = 2 * 3600
    min_drop: float = 3.0
    # finer readings (level_precise available)
    fine_min_span_s: float = 45 * 60
    fine_min_drop: float = 1.5
    min_samples: int = 6
    max_gap_s: float = 15 * 60
    # Sanity checks on any drain rate (measured or remembered):
    # the trend must actually explain the readings (R^2 of the line fit) ...
    min_fit_r2: float = 0.6
    # ... and imply a believable full-battery life. With a rated life known,
    # within rated/4 .. rated*4; otherwise within these bounds.
    rated_factor: float = 4.0
    min_full_life_h: float = 1.0
    max_full_life_h: float = 2000.0


MOCK_CONFIG = EstimatorConfig(min_span_s=10, min_drop=3, fine_min_span_s=10, fine_min_drop=3,
                              min_samples=3, max_gap_s=60, min_full_life_h=0.0, max_full_life_h=1e9)


@dataclass(frozen=True)
class Estimate:
    status: str                      # "ready" | "learning"
    hours_left: Optional[float] = None
    rate_per_hour: Optional[float] = None
    rough: bool = False              # AA cells: discharge isn't linear
    learning_note: Optional[str] = None
    basis: str = "measured"          # "measured" | "previous" | "rated"


def describe(est: Optional[Estimate]) -> Optional[str]:
    """Plain-English line for the screen, or None to show nothing."""
    if est is None:
        return None
    if est.status == "learning":
        return f"Time left: still learning (needs {est.learning_note})"
    h = est.hours_left
    if h < 1:
        text = "under 1 h of use"
    elif h < 100:
        text = f"about {int(round(h))} h of use"
    else:
        text = f"about {int(round(h, -1))} h of use" if h < 1000 else "1000+ h of use"
    rough = "rough: " if est.rough else ""      # AA cells don't drain in a straight line
    if est.basis == "previous":
        why = "from your last batteries" if est.rough else "from your last charge"
    elif est.basis == "rated":
        why = "Razer's rated life, until learned"
    else:
        r = est.rate_per_hour
        why = "dropping " + ("under 0.1%/h" if r < 0.1 else ("~" + (f"{r:.1f}%/h" if r < 10 else f"{r:.0f}%/h")))
    return f"Time left: {text} ({rough}{why})"


def _model_key(info: MouseInfo) -> Optional[str]:
    if info.vendor_id is None or info.product_id is None:
        return None
    return f"model:{info.vendor_id:04x}:{info.product_id:04x}"


class RuntimeEstimator:
    def __init__(self, path: Optional[Path] = None, config: EstimatorConfig = EstimatorConfig()):
        self.path = path
        self.config = config
        # device_id -> {"samples": [[active_s, level], ...], "last_wall": t, "seen": t,
        #               "fine": bool, "learned": %/h or None}
        self._h: dict[str, dict] = {}
        # model key -> learned %/h (fallback if a device ID changes, e.g. new USB port)
        self._models: dict[str, float] = {}
        self._dirty = False
        if path is not None:
            self._load()

    # ------------------------------------------------------------ input
    def update(self, info: MouseInfo, reading: BatteryReading, now: Optional[float] = None) -> None:
        now = time.time() if now is None else now
        if info.battery_type == BatteryType.NONE:
            return
        if reading.status != ReadingStatus.CURRENT or reading.percent is None:
            return
        h = self._h.setdefault(info.device_id, {"samples": [], "last_wall": None, "seen": now,
                                                "fine": False, "learned": None})
        h["seen"] = now
        samples = h["samples"]
        fine = reading.level_precise is not None
        level = float(reading.level_precise if fine else reading.percent)

        if reading.charge_state in (ChargeState.CHARGING, ChargeState.FULL):
            if samples:
                samples.clear()
            h["last_wall"] = None
            self._dirty = True
            return

        if samples and (level >= samples[-1][1] + RISE_RESETS_AT or fine != h.get("fine", False)):
            samples.clear()                    # charged / new cells / different precision: restart trend
            h["last_wall"] = None
        h["fine"] = fine

        if h["last_wall"] is not None and reading.timestamp <= h["last_wall"]:
            return                             # same reading seen twice
        if not samples:
            active = 0.0
        else:
            gap = reading.timestamp - h["last_wall"]
            active = samples[-1][0] + min(max(gap, 0.0), self.config.max_gap_s)
        samples.append([active, level])
        del samples[:-MAX_SAMPLES]
        h["last_wall"] = reading.timestamp
        self._dirty = True

        fit = self._fit(h, info)
        if fit is not None:                    # remember what we learned for next charge
            h["learned"] = fit
            key = _model_key(info)
            if key:
                self._models[key] = fit

    def forget(self, device_id: str) -> None:
        if self._h.pop(device_id, None) is not None:
            self._dirty = True

    # ------------------------------------------------------------ output
    def estimate(self, info: MouseInfo, reading: BatteryReading) -> Optional[Estimate]:
        if info.battery_type == BatteryType.NONE:
            return None
        if reading.status != ReadingStatus.CURRENT or reading.percent is None:
            return None
        if reading.charge_state in (ChargeState.CHARGING, ChargeState.FULL):
            return None
        rough = info.battery_type == BatteryType.REPLACEABLE_CELL
        pct = reading.percent
        h = self._h.get(info.device_id, {})

        fit = self._fit(h, info) if h else None
        if fit is not None:
            return Estimate("ready", pct / fit, fit, rough, basis="measured")

        learned = next((r for r in (h.get("learned"), self._models.get(_model_key(info) or ""))
                        if r and self._plausible(r, info)), None)   # ignores bad rates saved by older versions
        if learned:
            return Estimate("ready", pct / learned, learned, rough, basis="previous")

        if info.rated_battery_hours:
            rate = 100.0 / info.rated_battery_hours
            return Estimate("ready", pct / rate, rate, rough, basis="rated")

        return Estimate("learning", rough=rough, learning_note=self._need(h))

    def _thresholds(self, h: dict) -> tuple[float, float]:
        c = self.config
        return (c.fine_min_span_s, c.fine_min_drop) if h.get("fine") else (c.min_span_s, c.min_drop)

    def _plausible(self, rate_per_h: float, info: MouseInfo) -> bool:
        """Does this drain rate imply a believable full-battery life?"""
        if rate_per_h <= 0:
            return False
        full_life = 100.0 / rate_per_h
        c = self.config
        if info.rated_battery_hours:
            lo, hi = info.rated_battery_hours / c.rated_factor, info.rated_battery_hours * c.rated_factor
        else:
            lo, hi = c.min_full_life_h, c.max_full_life_h
        return lo <= full_life <= hi

    def _fit(self, h: dict, info: Optional[MouseInfo] = None) -> Optional[float]:
        """Drain rate in %/h from this charge's samples, or None if not enough yet."""
        samples = h.get("samples", [])
        if len(samples) < self.config.min_samples:
            return None
        min_span, min_drop = self._thresholds(h)
        span = samples[-1][0] - samples[0][0]
        drop = samples[0][1] - samples[-1][1]
        if span < min_span or drop < min_drop:
            return None
        slope, r2 = _slope_r2(samples)
        if slope >= 0 or r2 < self.config.min_fit_r2:
            return None          # flat/noisy readings (e.g. right after a charge): no trend yet
        rate = -slope * 3600
        if info is not None and not self._plausible(rate, info):
            return None
        return rate

    def _need(self, h: dict) -> str:
        samples = h.get("samples", [])
        min_span, min_drop = self._thresholds(h)
        span = samples[-1][0] - samples[0][0] if len(samples) >= 2 else 0.0
        drop = samples[0][1] - samples[-1][1] if len(samples) >= 2 else 0.0
        need = []
        if span < min_span:
            need.append(f"~{_fmt_span(min_span - span)} more use")
        if drop < min_drop:
            need.append(f"a {min_drop - drop:.1f}-point drop".replace(".0-", "-"))
        return " and ".join(need) or "a steadier drop in the readings"

    # ------------------------------------------------------------ storage
    def save(self) -> None:
        if self.path is None or not self._dirty:
            return
        cutoff = time.time() - FORGET_DEVICE_AFTER_S
        data = {k: v for k, v in self._h.items() if v.get("seen", 0) >= cutoff}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps({"version": 2, "devices": data, "models": self._models}), encoding="utf-8")
            tmp.replace(self.path)
            self._dirty = False
        except OSError:
            log.exception("could not save battery history")

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("not an object")
            for dev, h in raw.get("devices", {}).items():
                s = [[float(a), float(b)] for a, b in h.get("samples", []) if 0 <= float(b) <= 100]
                learned = h.get("learned")
                self._h[str(dev)] = {
                    "samples": s[-MAX_SAMPLES:], "last_wall": h.get("last_wall"),
                    "seen": float(h.get("seen", 0)), "fine": bool(h.get("fine", False)),
                    "learned": float(learned) if isinstance(learned, (int, float)) and learned > 0 else None,
                }
            for k, v in raw.get("models", {}).items():
                if isinstance(v, (int, float)) and v > 0:
                    self._models[str(k)] = float(v)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError):
            log.warning("battery history unreadable; starting fresh")
            self._h, self._models = {}, {}


def _slope_r2(samples: list) -> tuple[float, float]:
    """Least-squares slope, and R^2 (how much of the change the line explains)."""
    n = len(samples)
    mx = sum(s[0] for s in samples) / n
    my = sum(s[1] for s in samples) / n
    sxx = sum((s[0] - mx) ** 2 for s in samples)
    syy = sum((s[1] - my) ** 2 for s in samples)
    if sxx == 0 or syy == 0:
        return 0.0, 0.0
    sxy = sum((s[0] - mx) * (s[1] - my) for s in samples)
    return sxy / sxx, (sxy * sxy) / (sxx * syy)


def _fmt_span(seconds: float) -> str:
    if seconds >= 3600:
        return f"{seconds / 3600:.0f} h"
    if seconds >= 60:
        return f"{seconds / 60:.0f} min"
    return f"{seconds:.0f} s"
