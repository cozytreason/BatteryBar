"""EXPERIMENTAL: Sony DualShock 4 (PS4 controller) battery. Not documented
in the README on purpose (owner's request), like the Xbox support.

Windows keeps no battery level for a DualShock 4, so the level is taken from
the controller's own input report: the same report that carries buttons and
sticks. BatteryBar reads ONE report per refresh, looks only at the battery
byte, and discards the rest without storing or logging it.

Layout (Linux hid-sony, dualshock4_parse_report; also used by DS4Windows):
  USB input report 0x01:  battery byte at index 30 (report ID at index 0)
  Bluetooth report 0x11:  battery byte at index 32
  low nibble  = level 0..10 (11 = full while on cable)
  bit 4 (0x10) = cable connected
Percentage, as hid-sony computes it:
  not on cable -> level + 1;  cap at 10;  x10
Charging = on cable and level <= 10.  Full = on cable and level > 10.

Over Bluetooth a DualShock 4 starts in a short "basic" report (0x01, no
battery). Reading its calibration feature report (0x05) switches it to the
full 0x11 report; that's a standard read request (Linux and DS4Windows do the
same) and changes no settings. Values come in 10 % steps.
"""

from __future__ import annotations

import logging
from typing import Optional

from batterybar.core.models import (
    BatteryReading, ChargeState, DiscoveredMouse, HostTransport, ReadingStatus,
)
from batterybar.providers.base import BatteryProvider

log = logging.getLogger(__name__)

SONY_VID = 0x054C
DS4_PIDS = {0x05C4: "DualShock 4", 0x09CC: "DualShock 4 (v2)"}   # the USB wireless adapter (0x0BA0) is left out
READ_LEN = 600            # generous: some Windows Bluetooth stacks report long input reports
CALIBRATION_REPORT = 0x05


def is_ds4(vid: Optional[int], pid: Optional[int]) -> bool:
    return vid == SONY_VID and pid in DS4_PIDS


def parse_battery(report: bytes) -> Optional[tuple[int, ChargeState]]:
    """(percent, charge state) from a DualShock 4 input report, or None if the
    report doesn't carry battery (e.g. the short Bluetooth 0x01 report)."""
    if not report:
        return None
    rid = report[0]
    if rid == 0x01 and 64 <= len(report) <= 80:     # USB report (Bluetooth's short 0x01 has no battery)
        b = report[30]
    elif rid == 0x11 and len(report) >= 33:
        b = report[32]
    else:
        return None
    cable = bool(b & 0x10)
    level = b & 0x0F
    if cable and level > 10:
        return 100, ChargeState.FULL
    charge = ChargeState.CHARGING if cable else ChargeState.NOT_CHARGING
    if not cable:
        level += 1
    return min(level, 10) * 10, charge


class DualShock4Provider(BatteryProvider):
    name = "DualShock 4 (experimental)"

    def __init__(self, hid_module=None):
        self._hid = hid_module
        self._woken: set[bytes] = set()       # Bluetooth paths already switched to full reports

    def availability(self) -> tuple[bool, str]:
        return (True, "ok") if self._hid is not None else (False, "hidapi is not installed")

    def handles(self, mouse: DiscoveredMouse) -> bool:
        return self._hid is not None and is_ds4(mouse.info.vendor_id, mouse.info.product_id) and bool(mouse.interfaces)

    def read(self, mouse: DiscoveredMouse) -> BatteryReading:
        key = mouse.interface_key
        # Cable first (if plugged in), then Bluetooth.
        paths = sorted(mouse.interfaces, key=lambda h: 0 if getattr(h, "transport", None) == HostTransport.USB else 1)
        for h in paths:
            if (getattr(h, "usage_page", 1), getattr(h, "usage", 5)) not in ((0x01, 0x05), (0x01, 0x04)):
                continue
            got = self._read_one(h.path, getattr(h, "transport", None) == HostTransport.BLUETOOTH)
            if got is not None:
                pct, charge = got
                return BatteryReading(ReadingStatus.CURRENT, percent=pct, charge_state=charge, source=self.name,
                                      raw_value=pct // 10, interface_key=key, resolution="10% steps (controller limit)")
        return BatteryReading(ReadingStatus.UNAVAILABLE, source=self.name, interface_key=key,
                              message="Controller connected, but it didn't send a battery report.")

    def _read_one(self, path: bytes, bluetooth: bool) -> Optional[tuple[int, ChargeState]]:
        try:
            dev = self._hid.device()
            dev.open_path(path)
        except (OSError, IOError) as exc:
            log.debug("ds4 open failed: %s", exc)
            return None
        try:
            if bluetooth and path not in self._woken:
                try:
                    dev.get_feature_report(CALIBRATION_REPORT, 41)   # switches BT to full reports
                except (OSError, IOError, ValueError):
                    pass
                self._woken.add(path)
            for _ in range(4):                 # a few reports at most; only the battery byte is used
                data = bytes(dev.read(READ_LEN, 250) or b"")
                got = parse_battery(data)
                if got is not None:
                    return got
            return None
        except (OSError, IOError, ValueError) as exc:
            log.debug("ds4 read failed: %s", exc)
            return None
        finally:
            dev.close()
