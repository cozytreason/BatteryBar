"""Simulated mice for testing the app without hardware.

Only used with `--mock`. Every mock device has simulated=True and a
"[SIM]" name prefix, and the console shows a SIMULATED banner, so mock data
can never be mistaken for real hardware.

Each refresh advances a tick counter so the scenarios change over time
(batteries drain, a hybrid mouse switches mode, a mouse disconnects...).
"""

from __future__ import annotations

from batterybar.core.models import (
    BatteryReading, BatteryType, ChargeState, Compatibility, ConnectionMode,
    DiscoveredMouse, HostTransport, MouseInfo, ReadingStatus, ReceiverState,
)
from batterybar.providers.base import BatteryProvider, DiscoverySource

W24, USB, BT = ConnectionMode.WIRELESS_24GHZ, ConnectionMode.WIRED_USB, ConnectionMode.BLUETOOTH
RECH, CELL, NONE, UNK = (BatteryType.INTERNAL_RECHARGEABLE, BatteryType.REPLACEABLE_CELL,
                         BatteryType.NONE, BatteryType.UNKNOWN)


def _info(dev_id, name, mode, btype, receiver=ReceiverState.NOT_APPLICABLE, compat=Compatibility.EXPERIMENTAL):
    host = HostTransport.BLUETOOTH if mode == BT else HostTransport.USB
    return MouseInfo(f"mock:{dev_id}", f"[SIM] {name}", "Simulated", name, None, None, mode, host,
                     btype, receiver, compat, simulated=True)


class MockWorld(DiscoverySource, BatteryProvider):
    """Acts as both discovery source and battery provider for mock devices."""
    name = "Mock (simulated)"

    def __init__(self, clock=None) -> None:
        import time
        self.tick = -1
        self._clock = clock or time.time

    # ---------------------------------------------------------- discovery
    def discover(self) -> list[DiscoveredMouse]:
        self.tick += 1
        t = self.tick
        mice = [
            DiscoveredMouse(_info("full", "Rechargeable mouse (full)", W24, RECH, ReceiverState.PRESENT), "mock:full"),
            DiscoveredMouse(_info("aa", "AA-cell mouse (draining)", W24, CELL, ReceiverState.PRESENT), "mock:aa"),
            DiscoveredMouse(_info("usbchg", "Rechargeable on cable (charging)", USB, RECH), "mock:usbchg"),
            DiscoveredMouse(_info("usbunk", "Rechargeable on cable (charge unknown)", USB, RECH), "mock:usbunk"),
            DiscoveredMouse(_info("wired", "Wired-only office mouse", USB, NONE, compat=Compatibility.VERIFIED), "mock:wired"),
            DiscoveredMouse(_info("btnone", "Bluetooth mouse (no battery data)", BT, UNK), "mock:btnone"),
            DiscoveredMouse(_info("rxoff", "Receiver present, mouse off", W24, RECH, ReceiverState.PRESENT), "mock:rxoff"),
            DiscoveredMouse(_info("unsup", "Unknown brand mouse", ConnectionMode.UNKNOWN, UNK,
                                  ReceiverState.UNKNOWN, Compatibility.UNKNOWN), "mock:unsup"),
            DiscoveredMouse(_info("flaky", "Mouse with flaky link", W24, RECH, ReceiverState.PRESENT), "mock:flaky"),
            DiscoveredMouse(_info("twin1", "Twin mouse", W24, RECH, ReceiverState.PRESENT), "mock:twin1"),
            DiscoveredMouse(_info("twin2", "Twin mouse", W24, RECH, ReceiverState.PRESENT), "mock:twin2"),
            DiscoveredMouse(_info("stale", "Mouse gone quiet (stale)", W24, RECH, ReceiverState.PRESENT), "mock:stale"),
        ]
        # Hybrid: 2.4 GHz for two ticks, then cable for two ticks, same physical mouse.
        if (t // 2) % 2 == 0:
            mice.append(DiscoveredMouse(_info("hybrid", "Hybrid mouse", W24, RECH, ReceiverState.PRESENT), "mock:hybrid:24"))
        else:
            mice.append(DiscoveredMouse(_info("hybrid", "Hybrid mouse", USB, RECH), "mock:hybrid:usb"))
        # Disconnects after the third refresh.
        if t < 3:
            mice.append(DiscoveredMouse(_info("leaving", "Mouse that gets unplugged", W24, RECH, ReceiverState.PRESENT), "mock:leaving"))
        return mice

    # ---------------------------------------------------------- provider
    def handles(self, mouse: DiscoveredMouse) -> bool:
        return mouse.info.simulated and mouse.device_id != "mock:unsup"

    def read(self, mouse: DiscoveredMouse) -> BatteryReading:
        t, key, did = self.tick, mouse.interface_key, mouse.device_id.split(":", 1)[1]
        src, res = self.name, "simulated"

        def ok(pct, charge=ChargeState.NOT_CHARGING):
            return BatteryReading(ReadingStatus.CURRENT, percent=max(0, min(100, pct)), charge_state=charge,
                                  source=src, resolution=res, interface_key=key, timestamp=self._clock())

        def status(st, msg):
            return BatteryReading(st, source=src, message=msg, interface_key=key, timestamp=self._clock())

        if did == "full":
            return ok(100)
        if did == "aa":
            return ok(22 - 3 * t, ChargeState.NOT_APPLICABLE)
        if did == "usbchg":
            return ok(min(100, 64 + 3 * t), ChargeState.CHARGING)
        if did == "usbunk":
            return ok(80, ChargeState.UNKNOWN)
        if did == "btnone":
            return status(ReadingStatus.UNAVAILABLE, "This Bluetooth mouse isn't sharing a battery level.")
        if did == "rxoff":
            return status(ReadingStatus.UNAVAILABLE, "Receiver connected, but the mouse isn't responding (asleep or switched off).")
        if did == "flaky":
            return ok(47) if t % 2 == 0 else status(ReadingStatus.ERROR, "Simulated communication failure.")
        if did == "twin1":
            return ok(73)
        if did == "twin2":
            return ok(31)
        if did == "stale":
            return ok(55) if t == 0 else status(ReadingStatus.UNAVAILABLE, "No reply since the first reading.")
        if did == "hybrid":
            return ok(40, ChargeState.CHARGING) if key.endswith("usb") else ok(41)
        if did == "leaving":
            return ok(66)
        return status(ReadingStatus.UNSUPPORTED, "Unknown mock device.")


class DemoWorld(DiscoverySource, BatteryProvider):
    """Three simulated devices mirroring the owner's UI mockup (for screenshots
    and trying the app without hardware). Names carry no [SIM] prefix so the
    layout can be judged, but every device is simulated=True and the app's
    footer says "Simulated data"."""
    name = "Demo (simulated)"

    def __init__(self, clock=None) -> None:
        import time
        self._clock = clock or time.time

    def discover(self) -> list[DiscoveredMouse]:
        def info(dev, name, mode, btype, compat, rated=None):
            host = HostTransport.BLUETOOTH if mode == BT else HostTransport.USB
            return MouseInfo(f"demo:{dev}", name, "Simulated", name, None, None, mode, host, btype,
                             ReceiverState.NOT_APPLICABLE, compat, simulated=True, rated_battery_hours=rated)
        return [
            DiscoveredMouse(info("viper", "Razer Viper V3 Pro SE", W24, RECH, Compatibility.VERIFIED, 95), "demo:viper"),
            DiscoveredMouse(info("naga", "Razer Naga V2 HyperSpeed", BT, CELL, Compatibility.VERIFIED, 400), "demo:naga"),
            DiscoveredMouse(info("wired", "Example wired mouse", USB, NONE, Compatibility.VERIFIED), "demo:wired"),
        ]

    def handles(self, mouse: DiscoveredMouse) -> bool:
        return mouse.device_id in ("demo:viper", "demo:naga")

    def read(self, mouse: DiscoveredMouse) -> BatteryReading:
        if mouse.device_id == "demo:viper":
            pct, charge = 84, ChargeState.NOT_CHARGING
        else:
            pct, charge = 18, ChargeState.NOT_APPLICABLE
        return BatteryReading(ReadingStatus.CURRENT, percent=pct, charge_state=charge, source=self.name,
                              interface_key=mouse.interface_key, timestamp=self._clock())

    @staticmethod
    def sample_history(now: float) -> dict[str, list[tuple[float, int, bool]]]:
        """A plausible simulated 24 h trace for the History tab demo."""
        viper, naga = [], []
        for i in range(0, 24 * 12):            # every 5 min
            t = now - 24 * 3600 + i * 300
            h = i / 12
            if 7 <= h < 8.5:                    # charged in the morning
                lvl, ch = 52 + (h - 7) * 30, True
            elif h < 7:
                lvl, ch = 70 - h * 2.6, False
            else:
                lvl, ch = 97 - (h - 8.5) * 0.85, False
            if not (2 <= h < 6):                # PC off overnight: gap
                viper.append((t, int(lvl), ch))
            naga.append((t, int(22 - h * 0.17), False))
        return {"demo:viper": viper, "demo:naga": naga}
