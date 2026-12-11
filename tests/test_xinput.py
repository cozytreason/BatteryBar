from batterybar.cli import Style, render, render_mouse
from batterybar.core.models import BatteryType, ConnectionMode, ReadingStatus
from batterybar.core.monitor import Monitor
from batterybar.core.settings import Settings
from batterybar.providers.xinput import (
    TYPE_ALKALINE, TYPE_DISCONNECTED, TYPE_NIMH, TYPE_UNKNOWN, TYPE_WIRED, XInputControllers,
)


def fake(slots):
    return lambda i: slots.get(i, (TYPE_DISCONNECTED, 0))


def run(slots):
    pads = XInputControllers(query=fake(slots))
    return Monitor([pads], [pads], 60).refresh()


def test_only_connected_slots_appear():
    snap = run({1: (TYPE_NIMH, 2)})
    assert [m.info.display_name for m in snap.mice] == ["Xbox controller (player 2)"]
    m = snap.mice[0]
    assert m.info.kind == "controller" and m.reading.coarse_level == "Medium"
    assert m.reading.percent is None                 # never a made-up percentage


def test_wired_and_unknown_are_unavailable_not_zero():
    snap = run({0: (TYPE_WIRED, 0), 2: (TYPE_UNKNOWN, 0)})
    by = {m.info.device_id: m for m in snap.mice}
    assert by["xinput:0"].info.connection_mode == ConnectionMode.WIRED_USB
    for m in snap.mice:
        assert m.reading.status == ReadingStatus.UNAVAILABLE and m.reading.percent is None


def test_no_alerts_or_lowest_from_coarse_levels():
    snap = run({0: (TYPE_ALKALINE, 0)})              # "Empty"
    assert snap.alerts == [] and snap.lowest() is None
    assert snap.mice[0].info.battery_type == BatteryType.REPLACEABLE_CELL


def test_card_and_summary_render():
    snap = run({0: (TYPE_NIMH, 1)})
    card = "\n".join(render_mouse(snap.mice[0], snap.mice[0].info.display_name, Settings(), Style(False), snap.timestamp))
    assert "Battery: Low" in card and "Experimental" in card and "%" not in card.split("\n")[1]
    screen = render(snap, Settings(), Style(False), mock=False, interval=60, next_in=None,
                    alerts=[], hidden_uncertain=0, problems=[])
    assert "0 mice | 1 controller | 1 reporting battery" in screen


def test_missing_xinput_is_harmless():
    pads = XInputControllers(query=None)
    pads._query = None
    assert pads.discover() == [] and pads.availability()[0] is False


# ---------------------------------------------------------------- Bluetooth controllers (owner's diag, 2026-12-11)
def _nano_ifaces():
    from batterybar.core.models import HostTransport
    from batterybar.providers.windows_hid import HidInterface
    rows = [(0xFF45, 0x63), (0x01, 0x02), (0x01, 0x05), (0x01, 0x06)]   # vendor, mouse, gamepad, keyboard
    return [HidInterface(f"bt{i}".encode(), 0x045E, 0x0B4F, up, u, -1, "Xbox Wireless Controller", "",
                         HostTransport.BLUETOOTH, f"BTHLE\\x{i}", "6e49d0") for i, (up, u) in enumerate(rows)]


class _FakeHid:
    def __init__(self, ifaces): self.ifaces = ifaces
    def enumerate(self, a, b): return []


def _discover(controllers=True, extra=()):
    from batterybar.providers import windows_hid as wh
    disc = wh.WindowsHidDiscovery(_FakeHid(None), controllers=controllers)
    orig = wh.to_interfaces
    wh.to_interfaces = lambda raw, lookup=True: _nano_ifaces() + list(extra)
    try:
        return disc, disc.discover()
    finally:
        wh.to_interfaces = orig


def test_bluetooth_xbox_controller_is_a_controller_not_uncertain_mouse():
    disc, found = _discover()
    assert len(found) == 1 and disc.last_uncertain == []
    c = found[0].info
    assert c.kind == "controller" and c.display_name == "Xbox Wireless Controller"
    assert c.connection_mode == ConnectionMode.BLUETOOTH


def test_controller_hidden_when_feature_off():
    disc, found = _discover(controllers=False)
    assert found == [] and disc.last_uncertain == []     # not shown as a mouse either


def test_bluetooth_controller_battery_from_windows(monkeypatch):
    from batterybar.providers import windows_hid as wh
    from batterybar.providers.bluetooth import WindowsBluetoothBatteryProvider
    monkeypatch.setattr(wh, "to_interfaces", lambda raw, lookup=True: _nano_ifaces())
    disc = wh.WindowsHidDiscovery(_FakeHid(None), controllers=True)
    prov = WindowsBluetoothBatteryProvider(lookup=lambda iid: 72 if iid and iid.startswith("BTHLE") else None)
    snap = Monitor([disc], [prov], 60).refresh()
    m = snap.mice[0]
    assert m.reading.percent == 72 and m.info.kind == "controller"


def test_xinput_does_not_duplicate_bluetooth_controller():
    pads = XInputControllers(query=fake({0: (TYPE_NIMH, 2), 1: (TYPE_WIRED, 0)}), bluetooth_controllers=lambda: 1)
    names = [m.device_id for m in pads.discover()]
    assert names == ["xinput:1"]                          # wireless slot skipped, wired one kept


def _xbox_usb_ifaces():
    from batterybar.core.models import HostTransport
    from batterybar.providers.windows_hid import HidInterface
    rows = [(0xFF45, 0x63), (0x01, 0x02), (0x01, 0x05), (0x01, 0x06)]
    return [HidInterface(f"usb{i}".encode(), 0x045E, 0x0B4E, up, u, 0, "XBOX Controller", "",
                         HostTransport.USB, f"HID\\usb{i}", "e8da1e") for i, (up, u) in enumerate(rows)]


def test_charging_controller_is_one_wired_card(monkeypatch):
    from batterybar.core.models import ChargeState
    from batterybar.providers import windows_hid as wh
    from batterybar.providers.bluetooth import WindowsBluetoothBatteryProvider
    state = {"ifaces": _nano_ifaces() + _xbox_usb_ifaces()}
    monkeypatch.setattr(wh, "to_interfaces", lambda raw, lookup=True: state["ifaces"])
    disc = wh.WindowsHidDiscovery(_FakeHid(None), controllers=True)
    bt_level = lambda iid: 40 if iid and iid.startswith("BTHLE") else None
    mon = Monitor([disc], [WindowsBluetoothBatteryProvider(lookup=bt_level)], 60)

    snap = mon.refresh()
    assert len(snap.mice) == 1
    m = snap.mice[0]
    assert m.info.connection_mode == ConnectionMode.WIRED_USB
    assert m.reading.percent == 40 and m.reading.charge_state == ChargeState.CHARGING
    first_id = m.info.device_id

    state["ifaces"] = _nano_ifaces()                    # cable unplugged
    m2 = mon.refresh().mice
    assert len(m2) == 1 and m2[0].info.device_id == first_id   # same card
    assert m2[0].info.connection_mode == ConnectionMode.BLUETOOTH
    assert m2[0].reading.charge_state == ChargeState.UNKNOWN


def test_non_microsoft_usb_gamepads_stay_hidden(monkeypatch):
    from batterybar.core.models import HostTransport
    from batterybar.providers import windows_hid as wh
    pad = wh.HidInterface(b"p", 0x2DC8, 0x3106, 0x01, 0x05, 0, "8BitDo", "", HostTransport.USB, "HID\\p", "zz")
    monkeypatch.setattr(wh, "to_interfaces", lambda raw, lookup=True: [pad])
    assert wh.WindowsHidDiscovery(_FakeHid(None), controllers=True).discover() == []
