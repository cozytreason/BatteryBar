"""Bluetooth battery provider.

Reads the battery percentage Windows already collects from Bluetooth mice
(the same number shown in Settings > Bluetooth & devices). Windows gets it
from the standard Battery Service (0x180F / 0x2A19) for BLE mice.

Read-only, no pairing, no GATT connections of our own, no admin rights.
"""

from __future__ import annotations

from batterybar.core.models import (
    BatteryReading, BatteryType, ChargeState, ConnectionMode, DiscoveredMouse, HostTransport, ReadingStatus,
)
from batterybar.providers import winprops
from batterybar.providers.base import BatteryProvider


class WindowsBluetoothBatteryProvider(BatteryProvider):
    name = "Windows Bluetooth"

    def __init__(self, lookup=winprops.bluetooth_battery):
        self._lookup = lookup

    def availability(self) -> tuple[bool, str]:
        return (True, "ok") if winprops.IS_WINDOWS else (False, "Windows only")

    def handles(self, mouse: DiscoveredMouse) -> bool:
        # Any Bluetooth link to the device, including a controller that is
        # also plugged in by cable (its Bluetooth level keeps updating).
        return (mouse.info.host_transport == HostTransport.BLUETOOTH or
                any(getattr(i, "transport", None) == HostTransport.BLUETOOTH for i in mouse.interfaces))

    def read(self, mouse: DiscoveredMouse) -> BatteryReading:
        key = mouse.interface_key
        for iface in mouse.interfaces:
            pct = self._lookup(getattr(iface, "instance_id", None))
            if pct is not None:
                charge = (ChargeState.NOT_APPLICABLE if mouse.info.battery_type == BatteryType.REPLACEABLE_CELL
                          else ChargeState.UNKNOWN)   # Windows' value carries no charging flag
                if mouse.info.kind == "controller" and mouse.info.connection_mode == ConnectionMode.WIRED_USB:
                    # Experimental: a controller on its cable charges. Inferred, not reported.
                    charge = ChargeState.FULL if pct >= 100 else ChargeState.CHARGING
                return BatteryReading(ReadingStatus.CURRENT, percent=pct, charge_state=charge, source=self.name,
                                      raw_value=pct, interface_key=key,
                                      resolution="as reported to Windows (step size depends on the mouse)")
        return BatteryReading(ReadingStatus.UNAVAILABLE, source=self.name, interface_key=key,
                              message="This Bluetooth mouse isn't sharing a battery level with Windows right now.")
