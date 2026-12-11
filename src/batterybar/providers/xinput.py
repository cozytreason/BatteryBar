"""EXPERIMENTAL: Xbox controller battery via Windows XInput.

Uses only XInputGetBatteryInformation (xinput1_4.dll, documented by
Microsoft). It never calls XInputGetState, so no buttons or sticks are read.

XInput reports a coarse level (Empty / Low / Medium / Full), not a
percentage, so readings carry coarse_level and no percent: BatteryBar never
turns "Medium" into a made-up number. XInput only knows player slots 0-3,
not the exact model, so cards are named "Xbox controller (player N)".

Not physically tested. Kept out of the README and --help on purpose.
"""

from __future__ import annotations

import ctypes
import sys
from typing import Callable, Optional

from batterybar.core.models import (
    BatteryReading, BatteryType, ChargeState, Compatibility, ConnectionMode, DiscoveredMouse,
    HostTransport, MouseInfo, ReadingStatus, ReceiverState,
)
from batterybar.providers.base import BatteryProvider, DiscoverySource

ERROR_SUCCESS = 0
BATTERY_DEVTYPE_GAMEPAD = 0
TYPE_DISCONNECTED, TYPE_WIRED, TYPE_ALKALINE, TYPE_NIMH, TYPE_UNKNOWN = 0x00, 0x01, 0x02, 0x03, 0xFF
LEVELS = {0: "Empty", 1: "Low", 2: "Medium", 3: "Full"}


class _BatteryInfo(ctypes.Structure):
    _fields_ = [("BatteryType", ctypes.c_ubyte), ("BatteryLevel", ctypes.c_ubyte)]


def _load_xinput() -> Optional[Callable[[int], Optional[tuple[int, int]]]]:
    """Returns query(slot) -> (battery_type, level) or None, or None if XInput is missing."""
    if sys.platform != "win32":
        return None
    try:
        dll = ctypes.WinDLL("xinput1_4")
        fn = dll.XInputGetBatteryInformation
        fn.argtypes = [ctypes.c_uint32, ctypes.c_ubyte, ctypes.POINTER(_BatteryInfo)]
        fn.restype = ctypes.c_uint32
    except (OSError, AttributeError):
        return None

    def query(slot: int) -> Optional[tuple[int, int]]:
        info = _BatteryInfo()
        if fn(slot, BATTERY_DEVTYPE_GAMEPAD, ctypes.byref(info)) != ERROR_SUCCESS:
            return None
        return info.BatteryType, info.BatteryLevel

    return query


class XInputControllers(DiscoverySource, BatteryProvider):
    name = "XInput (experimental)"

    def __init__(self, query=None, bluetooth_controllers=lambda: 0):
        self._query = query if query is not None else _load_xinput()
        self._last: dict[str, tuple[int, int]] = {}
        # How many controllers HID discovery already shows over Bluetooth. Some
        # systems ALSO list a Bluetooth Xbox controller in XInput; the same number
        # of wireless XInput slots is skipped so one controller = one card.
        self._bt_count = bluetooth_controllers

    def availability(self) -> tuple[bool, str]:
        return (True, "ok") if self._query else (False, "XInput not available")

    def discover(self) -> list[DiscoveredMouse]:
        self._last = {}
        if not self._query:
            return []
        found = []
        skip_wireless = self._bt_count()
        for slot in range(4):
            try:
                res = self._query(slot)
            except Exception:
                res = None
            if res is None or res[0] == TYPE_DISCONNECTED:
                continue
            btype, _ = res
            wired = btype == TYPE_WIRED
            if not wired and skip_wireless > 0:
                skip_wireless -= 1
                continue
            dev_id = f"xinput:{slot}"
            self._last[dev_id] = res
            info = MouseInfo(
                device_id=dev_id, display_name=f"Xbox controller (player {slot + 1})", manufacturer="Microsoft",
                connection_mode=ConnectionMode.WIRED_USB if wired else ConnectionMode.UNKNOWN,
                host_transport=HostTransport.USB if wired else HostTransport.UNKNOWN,
                battery_type={TYPE_ALKALINE: BatteryType.REPLACEABLE_CELL,
                              TYPE_NIMH: BatteryType.INTERNAL_RECHARGEABLE}.get(btype, BatteryType.UNKNOWN),
                receiver_state=ReceiverState.UNKNOWN, compatibility=Compatibility.EXPERIMENTAL, kind="controller",
            )
            note = None if wired else "Wireless (Xbox Wireless or Bluetooth)."
            found.append(DiscoveredMouse(info, f"{dev_id}:{btype}", [], note=note))
        return found

    def handles(self, mouse: DiscoveredMouse) -> bool:
        return mouse.device_id in self._last

    def read(self, mouse: DiscoveredMouse) -> BatteryReading:
        btype, level = self._last[mouse.device_id]
        key = mouse.interface_key
        if btype == TYPE_WIRED:
            return BatteryReading(ReadingStatus.UNAVAILABLE, source=self.name, interface_key=key,
                                  message="On USB cable; Windows doesn't report the level while wired.")
        if btype == TYPE_UNKNOWN or level not in LEVELS:
            return BatteryReading(ReadingStatus.UNAVAILABLE, source=self.name, interface_key=key,
                                  message="Controller connected, but it isn't reporting a battery level.")
        return BatteryReading(ReadingStatus.CURRENT, coarse_level=LEVELS[level], source=self.name,
                              interface_key=key, raw_value=level,
                              charge_state=(ChargeState.NOT_APPLICABLE if btype == TYPE_ALKALINE else ChargeState.UNKNOWN),
                              resolution="4 levels only (Windows XInput)")
