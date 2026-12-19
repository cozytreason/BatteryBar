"""Mouse discovery on Windows using hidapi + Windows container IDs.

Discovery is deliberately separate from battery reading: it only LISTS mice.
It never sends anything to a device and never reads mouse movement/clicks
(hid.enumerate only returns descriptor metadata).

How a "mouse" is decided:
* a HID collection with Usage Page 0x01 / Usage 0x02 (Generic Desktop / Mouse),
* attached over USB or Bluetooth (laptop touchpads on I2C are ignored),
* all collections that share a Windows ContainerId are one physical device.

Many keyboards also expose a "mouse" collection (for macros), and some
receivers serve a keyboard and a mouse. If a device has a keyboard collection
too and isn't in our catalog, we can't tell, so it goes in the "uncertain"
list (shown by `diag`, not on the main screen).
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field, replace
from typing import Optional

from batterybar.core.models import (
    BatteryType, Compatibility, ConnectionMode, DiscoveredMouse, HostTransport,
    MouseInfo, ReceiverState,
)
from batterybar.providers import winprops
from batterybar.providers.base import DiscoverySource
from batterybar.providers.dualshock4 import SONY_VID, is_ds4
from batterybar.providers.razer import CATALOG as RAZER_CATALOG, RAZER_VID

log = logging.getLogger(__name__)

HOGP_UUID = "{00001812-0000-1000-8000-00805f9b34fb}"   # HID-over-GATT (Bluetooth LE HID)

# Bluetooth mice we know. Over Bluetooth a mouse uses different IDs from USB:
# the Naga V2 HyperSpeed is 068E:00B5 ("Naga V2 HS") over Bluetooth vs
# 1532:00B4 on its receiver (owner's diag, 2026-12-11; 068E is Razer's
# Bluetooth vendor ID). Match on the exact IDs first, then on the name.
# Verified 2026-12-11: BatteryBar's Bluetooth level matched Synapse (52%). The
# Naga itself reports a different level over Bluetooth than over its receiver
# (36% at the same moment, also matching Synapse), so cross-mode jumps are real
# device behaviour, not a BatteryBar error.
_NAGA_BT = ("Razer Naga V2 HyperSpeed", "Razer", BatteryType.REPLACEABLE_CELL, Compatibility.VERIFIED, 400.0)
# Basilisk X HyperSpeed over Bluetooth: verified 2026-12-11 (BatteryBar,
# Windows and Synapse all showed 96%). Its Bluetooth ID isn't recorded yet,
# so it's matched by name; the fragments deliberately don't match
# "Basilisk V3 X HyperSpeed" (a different product).
_BASILISK_X_BT = ("Razer Basilisk X HyperSpeed", "Razer", BatteryType.REPLACEABLE_CELL, Compatibility.VERIFIED, 450.0)
BLUETOOTH_IDS = {
    (0x068E, 0x00B5): _NAGA_BT,
}
BLUETOOTH_CATALOG = {             # lower-case name fragments
    "naga v2 hyperspeed": _NAGA_BT,
    "naga v2 hs": _NAGA_BT,
    "basilisk x hyperspeed": _BASILISK_X_BT,
    "basilisk x hs": _BASILISK_X_BT,
}


def bluetooth_lookup(vid: int, pid: int, name: str):
    known = BLUETOOTH_IDS.get((vid, pid))
    if known:
        return known
    low = name.lower()
    return next((v for k, v in BLUETOOTH_CATALOG.items() if k in low), None)


@dataclass
class HidInterface:
    path: bytes
    vendor_id: int
    product_id: int
    usage_page: int
    usage: int
    interface_number: int
    product: str
    manufacturer: str
    transport: HostTransport
    instance_id: Optional[str] = None
    container: Optional[str] = None

    @property
    def is_mouse(self) -> bool:
        return (self.usage_page, self.usage) == (0x01, 0x02)

    @property
    def is_keyboard(self) -> bool:
        return (self.usage_page, self.usage) == (0x01, 0x06)

    @property
    def is_gamepad(self) -> bool:
        return (self.usage_page, self.usage) in ((0x01, 0x05), (0x01, 0x04))   # gamepad / joystick


@dataclass
class Group:
    key: str
    interfaces: list[HidInterface] = field(default_factory=list)

    @property
    def first_mouse(self) -> Optional[HidInterface]:
        return next((h for h in self.interfaces if h.is_mouse), None)

    @property
    def first_gamepad(self) -> Optional[HidInterface]:
        return next((h for h in self.interfaces if h.is_gamepad), None)


def classify_transport(path: str, bus_type: Optional[int]) -> HostTransport:
    if bus_type == 1:
        return HostTransport.USB
    if bus_type == 2:
        return HostTransport.BLUETOOTH
    p = path.lower()
    if HOGP_UUID in p or "bthledevice" in p or "bthenum" in p:
        return HostTransport.BLUETOOTH
    if bus_type in (3, 4):          # I2C / SPI: built-in touchpads etc.
        return HostTransport.UNKNOWN
    if "vid_" in p:
        return HostTransport.USB
    return HostTransport.UNKNOWN


def short_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:10]


def to_interfaces(raw: list[dict], lookup=True) -> list[HidInterface]:
    out = []
    for d in raw:
        path = d.get("path") or b""
        spath = path.decode("utf-8", "replace") if isinstance(path, bytes) else str(path)
        transport = classify_transport(spath, d.get("bus_type"))
        if transport == HostTransport.UNKNOWN:
            continue
        h = HidInterface(
            path=path if isinstance(path, bytes) else spath.encode(),
            vendor_id=int(d.get("vendor_id") or 0), product_id=int(d.get("product_id") or 0),
            usage_page=int(d.get("usage_page") or 0), usage=int(d.get("usage") or 0),
            interface_number=int(d.get("interface_number") if d.get("interface_number") is not None else -1),
            product=(d.get("product_string") or "").strip(),
            manufacturer=(d.get("manufacturer_string") or "").strip(),
            transport=transport,
        )
        if lookup:
            h.instance_id = winprops.path_to_instance_id(spath)
            h.container = winprops.container_id(h.instance_id)
        out.append(h)
    return out


def group_interfaces(ifaces: list[HidInterface]) -> list[Group]:
    """One group per physical device. ContainerId first; without it, each
    mouse collection is its own device (we never merge on product ID alone)."""
    groups: dict[str, Group] = {}
    orphans: list[HidInterface] = []
    for h in ifaces:
        if h.container:
            groups.setdefault("c:" + h.container, Group("c:" + h.container)).interfaces.append(h)
        elif h.is_mouse or h.is_gamepad:
            key = "p:" + short_hash(h.path.decode("utf-8", "replace"))
            groups.setdefault(key, Group(key)).interfaces.append(h)
        else:
            orphans.append(h)
    # Attach container-less extra collections only when unambiguous.
    for h in orphans:
        same = [g for g in groups.values() if g.key.startswith("p:") and
                any((x.vendor_id, x.product_id) == (h.vendor_id, h.product_id) for x in g.interfaces)]
        if len(same) == 1:
            same[0].interfaces.append(h)
    return [g for g in groups.values() if g.first_mouse is not None or g.first_gamepad is not None]


def build_controller(group: Group) -> Optional[DiscoveredMouse]:
    """EXPERIMENTAL: a Bluetooth device with a gamepad collection.

    Some controllers (e.g. Xbox controllers over Bluetooth) also expose mouse
    and keyboard collections, so the gamepad collection decides: it's a
    controller, not an uncertain mouse. Battery comes from the level Windows
    keeps for Bluetooth devices (the Bluetooth provider).

    USB: only Microsoft (045E) gamepads and Sony DualShock 4s, so a
    controller charging on a cable can be joined to its Bluetooth entry (see
    merge_controllers). Other USB gamepads stay hidden.

    DualShock 4 (PS4 controller): named and typed here; its battery comes from
    providers/dualshock4.py because Windows keeps no level for it."""
    g = group.first_gamepad
    if g is None:
        return None
    ds4 = is_ds4(g.vendor_id, g.product_id)
    name = "PS4 controller (DualShock 4)" if ds4 else None
    battery = BatteryType.INTERNAL_RECHARGEABLE if ds4 else BatteryType.UNKNOWN
    if g.transport == HostTransport.USB:
        if g.vendor_id != MICROSOFT_VID and not ds4:
            return None
        dev_id = f"usb-controller:{g.vendor_id:04x}:{g.product_id:04x}:{short_hash(group.key)}"
        info = MouseInfo(dev_id, name or g.product or "Xbox controller", g.manufacturer or None, None,
                         g.vendor_id, g.product_id, ConnectionMode.WIRED_USB, HostTransport.USB,
                         battery, ReceiverState.NOT_APPLICABLE, Compatibility.EXPERIMENTAL,
                         kind="controller")
        return DiscoveredMouse(info, dev_id, list(group.interfaces))
    if g.transport != HostTransport.BLUETOOTH:
        return None
    dev_id = f"bt-controller:{g.vendor_id:04x}:{g.product_id:04x}:{short_hash(group.key)}"
    info = MouseInfo(dev_id, name or g.product or "Bluetooth controller", g.manufacturer or None, None,
                     g.vendor_id, g.product_id, ConnectionMode.BLUETOOTH, HostTransport.BLUETOOTH,
                     battery, ReceiverState.NOT_APPLICABLE, Compatibility.EXPERIMENTAL,
                     kind="controller")
    return DiscoveredMouse(info, dev_id, list(group.interfaces))


MICROSOFT_VID = 0x045E


def merge_controllers(pads: list[DiscoveredMouse]) -> list[DiscoveredMouse]:
    """EXPERIMENTAL: an Xbox controller on a charging cable stays paired over
    Bluetooth, so Windows lists it twice (owner's diag 2026-12-11: USB
    045E:0B4E "XBOX Controller" + Bluetooth 045E:0B4F "Xbox Wireless
    Controller"). With exactly one Microsoft controller on USB and one on
    Bluetooth, they're one controller: shown as Wired USB, keeping the
    Bluetooth card's ID (so it's the same card when unplugged), with both
    sets of interfaces so the Bluetooth battery level can still be read.
    The same rule applies per maker to DualShock 4s (a PS4 controller on its
    cable also stays connected over Bluetooth). Its charging state is reported
    by the controller itself, so no "assumed" note is needed.
    Anything else is left as-is."""
    out = list(pads)
    for vendor in (MICROSOFT_VID, SONY_VID):
        usb = [p for p in out if p.info.vendor_id == vendor and p.info.host_transport == HostTransport.USB]
        bt = [p for p in out if p.info.vendor_id == vendor and p.info.host_transport == HostTransport.BLUETOOTH]
        if len(usb) != 1 or len(bt) != 1:
            continue
        u, b = usb[0], bt[0]
        info = replace(b.info, connection_mode=ConnectionMode.WIRED_USB)
        note = None if vendor == SONY_VID else "Plugged in by cable; charging is assumed from the cable."
        merged = DiscoveredMouse(info, u.interface_key, list(u.interfaces) + list(b.interfaces), note=note)
        out = [p for p in out if p is not u and p is not b] + [merged]
    return out


def build_mouse(group: Group) -> tuple[Optional[DiscoveredMouse], bool]:
    """Returns (mouse, uncertain). uncertain=True means "has a mouse collection
    but might be a keyboard/combo receiver"."""
    m = group.first_mouse
    if m is None:
        return None, False
    transport = m.transport
    vid, pid = m.vendor_id, m.product_id
    dev_id = f"{transport.name.lower()}:{vid:04x}:{pid:04x}:{short_hash(group.key)}"
    iface_key = dev_id   # one key per path; a mode change produces a different device/key

    if transport == HostTransport.USB and vid == RAZER_VID and pid in RAZER_CATALOG:
        model = RAZER_CATALOG[pid]
        receiver = model.connection == ConnectionMode.WIRELESS_24GHZ
        unknown_mode = model.connection == ConnectionMode.UNKNOWN
        info = MouseInfo(
            device_id=dev_id, display_name=model.name, manufacturer="Razer", model=model.model_family,
            vendor_id=vid, product_id=pid, connection_mode=model.connection, host_transport=transport,
            battery_type=model.battery,
            receiver_state=(ReceiverState.PRESENT if receiver else
                            ReceiverState.UNKNOWN if unknown_mode else ReceiverState.NOT_APPLICABLE),
            compatibility=model.compatibility, rated_battery_hours=model.rated_hours,
        )
        note = (f"Cable or wireless dongle not confirmed yet for USB ID 1532:{pid:04X}." if unknown_mode else None)
        return DiscoveredMouse(info, iface_key, list(group.interfaces), note=note), False

    name = m.product or "Unknown mouse"
    if transport == HostTransport.BLUETOOTH:
        known = bluetooth_lookup(vid, pid, name)
        if known:
            disp, maker, btype, compat, rated = known
        else:
            disp, maker, btype, compat, rated = name, (m.manufacturer or None), BatteryType.UNKNOWN, Compatibility.UNKNOWN, None
        family = disp[len("Razer "):] if (known and disp.startswith("Razer ")) else None
        info = MouseInfo(dev_id, disp, maker, family, vid, pid, ConnectionMode.BLUETOOTH, transport,
                         btype, ReceiverState.NOT_APPLICABLE, compat, rated_battery_hours=rated)
        has_kb = any(h.is_keyboard for h in group.interfaces)
        return DiscoveredMouse(info, iface_key, list(group.interfaces)), (has_kb and not known)

    # Unknown USB device: could be a wired mouse OR a wireless receiver, so the
    # connection mode stays Unknown and the battery stays Unknown.
    info = MouseInfo(dev_id, name, m.manufacturer or None, None, vid, pid, ConnectionMode.UNKNOWN, transport,
                     BatteryType.UNKNOWN, ReceiverState.UNKNOWN, Compatibility.UNKNOWN)
    has_kb = any(h.is_keyboard for h in group.interfaces)
    return DiscoveredMouse(info, iface_key, list(group.interfaces),
                           note="USB device — can't tell yet whether it's a cable or a wireless receiver."), has_kb


_KNOWN_FAMILIES = {m.model_family for m in RAZER_CATALOG.values()}
_PATH_PRIORITY = {ConnectionMode.WIRED_USB: 0, ConnectionMode.BLUETOOTH: 1, ConnectionMode.WIRELESS_24GHZ: 2}


def merge_connection_modes(mice: list[DiscoveredMouse]) -> list[DiscoveredMouse]:
    """One card per physical mouse for known multi-mode models.

    A catalogued mouse shows up as a different device for each connection:
    Viper V3 Pro SE 00DE (cable) / 00DF (dongle); Naga V2 HyperSpeed 00B4
    (receiver) / its Bluetooth device. A receiver stays listed even while the
    mouse is on cable or Bluetooth. If each connection type appears at most
    once for a model, they're treated as ONE mouse with a mode-independent ID:
    the first path is tried first (cable, then Bluetooth, then receiver) and
    the others are alternates; the monitor uses whichever answers and
    remembers it for next time.

    Two of the same connection type for one model (e.g. two dongles) means
    really two mice: left as separate cards. Owners of two identical mice can
    switch merging off in settings (merge_connection_modes)."""
    families: dict[str, list[DiscoveredMouse]] = {}
    out: list[DiscoveredMouse] = []
    for m in mice:
        i = m.info
        known_usb = i.vendor_id == RAZER_VID and i.product_id in RAZER_CATALOG
        known_bt = i.connection_mode == ConnectionMode.BLUETOOTH and i.model in _KNOWN_FAMILIES
        if i.model and (known_usb or known_bt):
            families.setdefault(i.model, []).append(m)
        else:
            out.append(m)
    for family, ms in families.items():
        modes = [x.info.connection_mode for x in ms]
        if len(set(modes)) != len(modes):
            out.extend(ms)       # two of one kind: genuinely separate mice
            continue
        ms = sorted(ms, key=lambda x: _PATH_PRIORITY.get(x.info.connection_mode, 9))
        fid = "razer:" + family.lower().replace(" ", "-")
        first, rest = ms[0], ms[1:]
        note = first.note
        if first.info.connection_mode == ConnectionMode.WIRED_USB and any(
                x.info.connection_mode == ConnectionMode.WIRELESS_24GHZ for x in rest):
            note = "Wireless dongle is also plugged in; reading over the cable."
        alts = [DiscoveredMouse(replace(x.info, device_id=fid), x.interface_key, x.interfaces, x.note) for x in rest]
        out.append(DiscoveredMouse(replace(first.info, device_id=fid), first.interface_key,
                                   first.interfaces, note, alts))
    return out


class WindowsHidDiscovery(DiscoverySource):
    name = "Windows HID discovery"

    def __init__(self, hid_module, include_uncertain: bool = False, merge_modes: bool = True,
                 controllers: bool = False):
        self._hid = hid_module
        self.include_uncertain = include_uncertain
        self.merge_modes = merge_modes
        self.controllers = controllers          # experimental Bluetooth controllers
        self.last_controllers: list[DiscoveredMouse] = []
        self.last_uncertain: list[DiscoveredMouse] = []
        self.last_interfaces: list[HidInterface] = []

    def availability(self) -> tuple[bool, str]:
        if self._hid is None:
            return False, "hidapi is not installed"
        return True, "ok"

    def discover(self) -> list[DiscoveredMouse]:
        if self._hid is None:
            return []
        ifaces = to_interfaces(self._hid.enumerate(0, 0), lookup=winprops.IS_WINDOWS)
        self.last_interfaces = ifaces
        mice, uncertain = [], []
        controllers = []
        for g in group_interfaces(ifaces):
            if g.first_gamepad is not None:
                # A gamepad collection means controller, even if it also has
                # mouse/keyboard collections. Hidden unless the feature is on.
                pad = build_controller(g)
                if pad is not None and self.controllers:
                    controllers.append(pad)
                continue
            mouse, unsure = build_mouse(g)
            if mouse is None:
                continue
            (uncertain if unsure else mice).append(mouse)
        self.last_uncertain = uncertain
        if self.merge_modes:
            controllers = merge_controllers(controllers)
        self.last_controllers = controllers
        if self.merge_modes:
            mice = merge_connection_modes(mice)
        return mice + controllers + (uncertain if self.include_uncertain else [])
