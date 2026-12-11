"""What each device card says, as plain data (no Qt), so it can be tested.

Same honesty rules as the console: no percentage without a real reading,
"last known" for stale values, never 0 % for an asleep mouse.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional

from batterybar.core.estimates import Estimate
from batterybar.core.models import (
    BatteryType, ChargeState, Compatibility, ConnectionMode, HostTransport, MouseStatus, ReadingStatus,
)
from batterybar.core.settings import Settings
from batterybar.gui import theme

COARSE_FILL = {"Empty": 4, "Low": 25, "Medium": 60, "Full": 100}


@dataclass(frozen=True)
class CardView:
    name: str
    subtitle: str
    percent_text: str
    percent_colour: str
    bar_fill: Optional[int]          # 0-100, None = empty grey track
    bar_colour: str
    remaining: str                   # after "Estimated remaining: "
    remaining_tip: str
    status: str                      # bottom-right
    status_colour: str
    tooltip: str
    kind: str


def ago(seconds: float) -> str:
    s = int(max(0, seconds))
    if s < 10:
        return "just now"
    if s < 60:
        return f"{s}s ago"
    if s < 3600:
        return f"{s // 60} min ago"
    if s < 86400:
        return f"{s // 3600} h ago"
    return f"{s // 86400} d ago"


def level_colour(pct: int, s: Settings) -> str:
    if pct <= s.critical_threshold:
        return theme.RED
    if pct <= s.low_threshold:
        return theme.AMBER
    return theme.GREEN


def _mode_text(m: MouseStatus) -> str:
    mode = m.info.connection_mode
    if mode == ConnectionMode.WIRED_USB:
        return "USB"
    if mode == ConnectionMode.WIRELESS_24GHZ:
        return "2.4 GHz"
    if mode == ConnectionMode.BLUETOOTH:
        return "Bluetooth"
    return "USB" if m.info.host_transport == HostTransport.USB else ""


def subtitle(m: MouseStatus) -> str:
    noun = "controller" if m.info.kind == "controller" else "mouse"
    battery = {
        BatteryType.INTERNAL_RECHARGEABLE: f"Rechargeable {noun}",
        BatteryType.REPLACEABLE_CELL: f"Replaceable-battery {noun}",
        BatteryType.NONE: f"Wired-only {noun}",
    }.get(m.info.battery_type, noun.capitalize())
    parts = [battery]
    mode = _mode_text(m)
    if mode:
        parts.append(mode)
    if m.info.compatibility == Compatibility.EXPERIMENTAL:
        parts.append("Experimental")
    return " · ".join(parts)


def remaining_text(est: Optional[Estimate], m: MouseStatus) -> tuple[str, str]:
    r = m.reading
    if m.info.battery_type == BatteryType.NONE:
        return "Not applicable", "This mouse runs on USB power."
    if r.charge_state in (ChargeState.CHARGING, ChargeState.FULL) and r.has_level:
        return "Charging", "No estimate while charging."
    if est is None:
        return "Unavailable", "Needs a current battery reading."
    if est.status == "learning":
        return "Learning…", f"Needs {est.learning_note}."
    h = est.hours_left
    if h < 1:
        text = "under 1 hour"
    elif h >= 1000:
        text = "1000+ hours"
    else:
        text = f"~{int(round(h))} hours" if h < 100 else f"~{int(round(h, -1))} hours"
    tip = {
        "measured": f"Measured from this charge: dropping about {est.rate_per_hour:.1f}% per hour of use.",
        "previous": "Based on how fast it drained last time; updates as it learns this charge.",
        "rated": "Based on Razer's rated battery life until BatteryBar learns your usage.",
    }.get(est.basis, "")
    if est.rough:
        tip += " AA-cell estimates are rough."
    return text, "Hours of use (time while the PC is on), not clock time. " + tip


def card_view(m: MouseStatus, s: Settings, now: Optional[float] = None) -> CardView:
    now = time.time() if now is None else now
    r, info = m.reading, m.info
    name = info.display_name
    sub = subtitle(m)
    rem, rem_tip = remaining_text(m.estimate, m)
    tip = r.message or ""
    grey = theme.FAINT

    if not m.connected:
        return CardView(name, sub, "—", grey, None, grey, "Unavailable", "", f"Disconnected · {ago(now - m.last_seen)}",
                        grey, r.message or "No longer detected.", info.kind)

    if info.battery_type == BatteryType.NONE or r.status == ReadingStatus.NOT_APPLICABLE:
        return CardView(name, sub, "N/A", grey, None, grey, "Not applicable", rem_tip, "USB powered — no battery",
                        theme.MUTED, "", info.kind)

    if r.coarse_level and r.status in (ReadingStatus.CURRENT, ReadingStatus.STALE):
        lvl = r.coarse_level
        col = theme.RED if lvl == "Empty" else theme.AMBER if lvl == "Low" else theme.GREEN
        status = "Last known · " + ago(now - r.timestamp) if r.status == ReadingStatus.STALE else ""
        return CardView(name, sub, lvl, col, COARSE_FILL.get(lvl), col, "Unavailable",
                        "Only 4 levels are reported, too coarse to estimate.", status, theme.MUTED,
                        "Windows reports only Empty / Low / Medium / Full for this controller.", info.kind)

    if r.has_level:
        pct = r.percent
        col = level_colour(pct, s)
        if r.status == ReadingStatus.STALE:
            return CardView(name, sub, f"{pct}%", theme.MUTED, pct, grey, "Unavailable", rem_tip,
                            f"Last known · {ago(now - r.timestamp)}", theme.AMBER,
                            (r.message or "No fresh reading.") + " Showing the last good value.", info.kind)
        if r.charge_state == ChargeState.CHARGING:
            status, scol = "Charging", theme.GREEN
        elif r.charge_state == ChargeState.FULL:
            status, scol = "Full", theme.GREEN
        elif pct <= s.critical_threshold:
            status, scol = "Battery critical", theme.RED
        elif pct <= s.low_threshold:
            status, scol = "Low battery", theme.AMBER
        elif r.charge_state == ChargeState.NOT_CHARGING:
            status, scol = "Discharging", theme.MUTED
        else:
            status, scol = "", theme.MUTED
        res = f" Level {r.resolution}." if r.resolution else ""
        return CardView(name, sub, f"{pct}%", col, pct, col, rem, rem_tip, status, scol,
                        f"Source: {r.source or 'unknown'}.{res}", info.kind)

    short = {
        ReadingStatus.UNSUPPORTED: "Not supported yet",
        ReadingStatus.ERROR: "Couldn't read",
        ReadingStatus.PERMISSION_DENIED: "Access denied",
    }.get(r.status)
    if short is None:
        msg = (r.message or "").lower()
        if "isn't responding" in msg or "asleep" in msg:
            short = "Asleep or switched off"
        elif "sharing a battery" in msg:
            short = "No battery data"
        elif "switched off" in msg and "razer" in msg:
            short = "Razer queries off"
        else:
            short = "Unavailable"
    return CardView(name, sub, "—", grey, None, grey, "Unavailable", rem_tip, short, theme.MUTED,
                    r.message or "", info.kind)


@dataclass(frozen=True)
class Summary:
    connected: int
    battery_powered: int
    low: int
    section: str


def summary(statuses: list[MouseStatus], s: Settings) -> Summary:
    live = [m for m in statuses if m.connected]
    powered = [m for m in live if m.info.battery_type != BatteryType.NONE]
    low = [m for m in powered if m.reading.status == ReadingStatus.CURRENT and m.reading.percent is not None
           and m.reading.percent <= s.low_threshold]
    section = "CONNECTED DEVICES" if any(m.info.kind != "mouse" for m in statuses) else "CONNECTED MICE"
    return Summary(len(live), len(powered), len(low), section)


def tray_text(statuses: list[MouseStatus]) -> str:
    parts = []
    for m in statuses:
        if not m.connected:
            continue
        r = m.reading
        if r.has_level:
            parts.append(f"{m.info.display_name.replace('Razer ', '')} {r.percent}%")
        elif r.coarse_level:
            parts.append(f"{m.info.display_name} {r.coarse_level}")
    text = "BatteryBar — " + (" · ".join(parts) if parts else "no battery readings")
    return text if len(text) <= 127 else text[:124] + "..."     # Windows tooltip limit
