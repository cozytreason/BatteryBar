"""Tests for Razer packet handling and Windows HID grouping, using fakes.
No real hardware is touched."""

import pytest

from batterybar.core.models import (
    BatteryType, ChargeState, ConnectionMode, HostTransport, ReadingStatus,
)
from batterybar.providers import razer
from batterybar.providers.bluetooth import WindowsBluetoothBatteryProvider
from batterybar.providers.razer import (
    CMD_BATTERY, CMD_CHARGING, RazerProvider, RazerResponse, build_request, crc, parse_response,
)
from batterybar.providers.windows_hid import (
    HOGP_UUID, build_mouse, classify_transport, group_interfaces, to_interfaces,
)


# ---------------------------------------------------------------- packets
def test_build_request_layout():
    req = build_request(0x1F, *CMD_BATTERY)
    assert len(req) == 90
    assert req[1] == 0x1F and req[5] == 0x02 and req[6] == 0x07 and req[7] == 0x80
    x = 0
    for b in req[2:88]:
        x ^= b
    assert req[88] == x == (0x02 ^ 0x07 ^ 0x80)


def test_only_read_commands_can_be_built():
    with pytest.raises(ValueError):
        build_request(0x1F, 0x04, 0x05, 0x07)   # e.g. a DPI-style command: refused


def _reply(status, cls, cid, arg1, report_id=True):
    buf = bytearray(90)
    buf[0], buf[1], buf[5], buf[6], buf[7] = status, 0x1F, 2, cls, cid
    buf[9] = arg1
    buf[88] = crc(buf)
    return (b"\x00" if report_id else b"") + bytes(buf)


def test_parse_response_handles_report_id_prefix():
    r = parse_response(_reply(2, 7, 0x80, 200))
    assert r.status == 2 and r.arguments[1] == 200 and r.crc_ok
    assert parse_response(_reply(2, 7, 0x80, 200, report_id=False)).arguments[1] == 200
    assert parse_response(b"\x00" * 10) is None


# ---------------------------------------------------------------- provider
class FakeIface:
    def __init__(self, path, usage_page=1, usage=2, iface=0):
        self.path, self.usage_page, self.usage, self.interface_number = path, usage_page, usage, iface


class FakeTransport:
    def __init__(self, replies):
        self.replies = replies      # cmd_id -> bytes or Exception
        self.sent = []

    def query(self, path, request):
        self.sent.append((path, request))
        rep = self.replies[request[7]]
        if isinstance(rep, Exception):
            raise rep
        return parse_response(rep)


def razer_mouse(pid, ifaces=None):
    from batterybar.providers.windows_hid import Group, HidInterface
    hs = ifaces or [HidInterface(b"p0", 0x1532, pid, 1, 2, 0, "x", "Razer", HostTransport.USB, "i0", "c1"),
                    HidInterface(b"p1", 0x1532, pid, 1, 6, 1, "x", "Razer", HostTransport.USB, "i1", "c1")]
    m, _ = build_mouse(Group("c:c1", hs))
    return m


def test_viper_se_reading_with_charging():
    t = FakeTransport({0x80: _reply(2, 7, 0x80, 255), 0x84: _reply(2, 7, 0x84, 1)})
    p = RazerProvider(t, lambda: True)
    m = razer_mouse(0x00DF)
    assert m.info.display_name == "Razer Viper V3 Pro SE"
    assert m.info.connection_mode == ConnectionMode.WIRELESS_24GHZ   # 00DF = dongle (owner-confirmed)
    r = p.read(m)
    assert r.status == ReadingStatus.CURRENT and r.percent == 100 and r.charge_state == ChargeState.CHARGING
    assert t.sent[0][0] == b"p0"   # mouse collection on interface 0 tried first


def test_naga_receiver_mouse_asleep_is_not_zero_percent():
    for reply in (_reply(4, 7, 0x80, 0), _reply(2, 7, 0x80, 0)):
        p = RazerProvider(FakeTransport({0x80: reply}), lambda: True)
        r = p.read(razer_mouse(0x00B4))
        assert r.status == ReadingStatus.UNAVAILABLE and r.percent is None


def test_naga_never_asks_charging_and_says_not_applicable():
    t = FakeTransport({0x80: _reply(2, 7, 0x80, 51)})
    m = razer_mouse(0x00B4)
    assert m.info.battery_type == BatteryType.REPLACEABLE_CELL
    r = RazerProvider(t, lambda: True).read(m)
    assert r.percent == 20 and r.charge_state == ChargeState.NOT_APPLICABLE
    assert abs(r.level_precise - 20.0) < 0.01           # 51/255: finer level for trend maths
    assert m.info.rated_battery_hours == 250
    assert all(req[7] == 0x80 for _, req in t.sent)


def test_nothing_sent_without_approval():
    t = FakeTransport({})
    r = RazerProvider(t, lambda: False).read(razer_mouse(0x00DE))
    assert t.sent == [] and r.percent is None


def test_lookalike_models_not_handled():
    p = RazerProvider(FakeTransport({}), lambda: True)
    for pid in (0x00C0, 0x00C1, 0x00B8, 0x00A7, 0x00A8):   # Viper V3 Pro (non-SE), V3 HyperSpeed, Naga V2 Pro
        m = razer_mouse(pid)
        assert not p.handles(m)
        assert m.info.battery_type == BatteryType.UNKNOWN


def test_falls_back_to_next_interface_on_io_error():
    class T(FakeTransport):
        def query(self, path, request):
            self.sent.append((path, request))
            if path == b"p0":
                raise OSError("write failed")
            return parse_response(_reply(2, 7, request[7], 128))
    t = T({})
    r = RazerProvider(t, lambda: True).read(razer_mouse(0x00DE))
    assert r.percent == 50
    assert [p for p, _ in t.sent][:2] == [b"p0", b"p1"]


def test_permission_denied_reported():
    t = FakeTransport({0x80: OSError("Access is denied")})
    r = RazerProvider(t, lambda: True).read(razer_mouse(0x00DE))
    assert r.status == ReadingStatus.PERMISSION_DENIED


# ---------------------------------------------------------------- discovery
def raw(path, vid, pid, up, u, iface=0, product="Mouse", bus=None):
    d = dict(path=path.encode(), vendor_id=vid, product_id=pid, usage_page=up, usage=u,
             interface_number=iface, product_string=product, manufacturer_string="Maker")
    if bus is not None:
        d["bus_type"] = bus
    return d


def test_classify_transport():
    assert classify_transport(r"\\?\HID#VID_1532&PID_00C1&MI_00#7&1#{x}", None) == HostTransport.USB
    assert classify_transport(rf"\\?\HID#{HOGP_UUID}_Dev_VID&021532#x", None) == HostTransport.BLUETOOTH
    assert classify_transport(r"\\?\HID#ELAN0001&Col02#4&2#{x}", None) == HostTransport.UNKNOWN
    assert classify_transport("anything", 3) == HostTransport.UNKNOWN


def test_one_physical_mouse_many_collections_one_card():
    ifaces = to_interfaces([
        raw(r"\\?\HID#VID_1532&PID_00DF&MI_00#a#{g}", 0x1532, 0xDF, 1, 2, 0),
        raw(r"\\?\HID#VID_1532&PID_00DF&MI_01&Col01#b#{g}", 0x1532, 0xDF, 1, 6, 1),
        raw(r"\\?\HID#VID_1532&PID_00DF&MI_02#c#{g}", 0x1532, 0xDF, 0x0C, 1, 2),
    ], lookup=False)
    for h in ifaces:
        h.container = "same"
    groups = group_interfaces(ifaces)
    assert len(groups) == 1 and len(groups[0].interfaces) == 3
    m, unsure = build_mouse(groups[0])
    assert not unsure and m.info.display_name == "Razer Viper V3 Pro SE"


def test_two_identical_mice_not_merged():
    ifaces = to_interfaces([
        raw(r"\\?\HID#VID_1532&PID_00B4&MI_00#a#{g}", 0x1532, 0xB4, 1, 2),
        raw(r"\\?\HID#VID_1532&PID_00B4&MI_00#z#{g}", 0x1532, 0xB4, 1, 2),
    ], lookup=False)
    ifaces[0].container, ifaces[1].container = "c1", "c2"
    ids = {build_mouse(g)[0].device_id for g in group_interfaces(ifaces)}
    assert len(ids) == 2
    # no container IDs at all: still not merged
    for h in ifaces:
        h.container = None
    assert len(group_interfaces(ifaces)) == 2


def test_unknown_usb_mouse_is_not_assumed_wired():
    ifaces = to_interfaces([raw(r"\\?\HID#VID_046D&PID_C077#a#{g}", 0x046D, 0xC077, 1, 2)], lookup=False)
    m, unsure = build_mouse(group_interfaces(ifaces)[0])
    assert m.info.connection_mode == ConnectionMode.UNKNOWN
    assert m.info.battery_type == BatteryType.UNKNOWN      # absence of telemetry != no battery
    assert not unsure


def test_keyboard_with_mouse_collection_is_uncertain():
    ifaces = to_interfaces([
        raw(r"\\?\HID#VID_258A&PID_010C&MI_00#a#{g}", 0x258A, 0x010C, 1, 6),
        raw(r"\\?\HID#VID_258A&PID_010C&MI_01&Col02#b#{g}", 0x258A, 0x010C, 1, 2, 1),
    ], lookup=False)
    for h in ifaces:
        h.container = "kb"
    _, unsure = build_mouse(group_interfaces(ifaces)[0])
    assert unsure


def test_bluetooth_naga_by_name_and_battery_lookup():
    ifaces = to_interfaces([raw(rf"\\?\HID#{HOGP_UUID}_Dev_VID&021532_PID&0000#x#{{g}}", 0x1532, 0, 1, 2,
                                product="Naga V2 HyperSpeed")], lookup=False)
    ifaces[0].instance_id = "HID\\BT\\1"
    m, _ = build_mouse(group_interfaces(ifaces)[0])
    assert m.info.connection_mode == ConnectionMode.BLUETOOTH
    assert m.info.battery_type == BatteryType.REPLACEABLE_CELL
    prov = WindowsBluetoothBatteryProvider(lookup=lambda iid: 60 if iid == "HID\\BT\\1" else None)
    r = prov.read(m)
    assert r.percent == 60 and r.charge_state == ChargeState.NOT_APPLICABLE
    prov2 = WindowsBluetoothBatteryProvider(lookup=lambda iid: None)
    assert prov2.read(m).status == ReadingStatus.UNAVAILABLE


def test_touchpad_ignored():
    ifaces = to_interfaces([raw(r"\\?\HID#ELAN0001&Col01#4&1#{g}", 0x04F3, 0x3001, 1, 2, bus=3)], lookup=False)
    assert ifaces == []


def test_viper_se_cable_is_wired():
    assert razer_mouse(0x00DE).info.connection_mode == ConnectionMode.WIRED_USB


def test_wrong_answer_on_first_interface_tries_next():
    class T(FakeTransport):
        def query(self, path, request):
            self.sent.append((path, request))
            if path == b"p0":     # answers a different question (e.g. a stale reply)
                return parse_response(_reply(2, 0x00, 0x87, 9))
            return parse_response(_reply(2, 7, request[7], 230))
    p = RazerProvider(T({}), lambda: True)
    r = p.read(razer_mouse(0x00DE))
    assert r.status == ReadingStatus.CURRENT and r.percent == 90
    assert any("0x00/0x87" in line for line in p.probe_log)


def test_wrong_answer_everywhere_is_error_with_details():
    t = FakeTransport({0x80: _reply(2, 0x00, 0x87, 9)})
    r = RazerProvider(t, lambda: True).read(razer_mouse(0x00DE))
    assert r.status == ReadingStatus.ERROR and "0x00/0x87" in r.message and r.percent is None


class _FakeHidDevice:
    def __init__(self, replies):
        self.replies = list(replies)

    def open_path(self, p): pass
    def close(self): pass
    def send_feature_report(self, data): pass
    def get_feature_report(self, rid, n): return self.replies.pop(0)


def test_transport_skips_stale_reply_and_waits_for_match():
    from batterybar.providers.razer import RazerTransport

    class FakeHid:
        def __init__(self, dev): self.dev = dev
        def device(self): return self.dev

    dev = _FakeHidDevice([_reply(2, 0x00, 0x87, 1), _reply(1, 7, 0x80, 0), _reply(2, 7, 0x80, 200)])
    resp = RazerTransport(FakeHid(dev), wait_s=0).query(b"x", build_request(0x1F, *CMD_BATTERY))
    assert resp.matches(build_request(0x1F, *CMD_BATTERY)) and resp.arguments[1] == 200



# ---------------------------------------------------------------- one card across cable/dongle
def _se(pid, container):
    from batterybar.providers.windows_hid import Group, HidInterface
    h = HidInterface(f"p-{pid:x}-{container}".encode(), 0x1532, pid, 1, 2, 0, "x", "Razer",
                     HostTransport.USB, "i", container)
    return build_mouse(Group("c:" + container, [h]))[0]


def test_se_dongle_and_cable_share_one_identity():
    from batterybar.providers.windows_hid import merge_connection_modes
    dongle = merge_connection_modes([_se(0x00DF, "d")])[0]
    cable = merge_connection_modes([_se(0x00DE, "c")])[0]
    assert dongle.device_id == cable.device_id == "razer:viper-v3-pro-se"
    assert dongle.interface_key != cable.interface_key        # path change still detected


def test_cable_wins_when_dongle_also_plugged_in():
    from batterybar.providers.windows_hid import merge_connection_modes
    out = merge_connection_modes([_se(0x00DF, "d"), _se(0x00DE, "c")])
    assert len(out) == 1
    assert out[0].info.connection_mode == ConnectionMode.WIRED_USB
    assert "dongle is also plugged in" in out[0].note


def test_two_dongles_are_two_mice():
    from batterybar.providers.windows_hid import merge_connection_modes
    out = merge_connection_modes([_se(0x00DF, "d1"), _se(0x00DF, "d2")])
    assert len(out) == 2 and len({m.device_id for m in out}) == 2


def test_monitor_shows_one_card_through_a_switch():
    from batterybar.core.monitor import Monitor
    from batterybar.core.models import BatteryReading, ChargeState
    from batterybar.providers.base import BatteryProvider, DiscoverySource
    from batterybar.providers.windows_hid import merge_connection_modes

    state = {"mice": [_se(0x00DF, "d")]}

    class Src(DiscoverySource):
        def discover(self):
            return merge_connection_modes(state["mice"])

    class Prov(BatteryProvider):
        def handles(self, m): return True
        def read(self, m):
            wired = m.info.connection_mode == ConnectionMode.WIRED_USB
            return BatteryReading(ReadingStatus.CURRENT, percent=81,
                                  charge_state=ChargeState.CHARGING if wired else ChargeState.NOT_CHARGING,
                                  interface_key=m.interface_key)

    mon = Monitor([Src()], [Prov()], 60)
    assert mon.refresh().mice[0].info.connection_mode == ConnectionMode.WIRELESS_24GHZ
    state["mice"] = [_se(0x00DE, "c")]                          # dongle out, cable in
    snap = mon.refresh()
    assert len(snap.mice) == 1                                  # no "disconnected" twin
    m = snap.mice[0]
    assert m.connected and m.info.connection_mode == ConnectionMode.WIRED_USB
    assert m.reading.charge_state == ChargeState.CHARGING


# ---------------------------------------------------------------- Naga: receiver + Bluetooth = one card
def _naga_receiver():
    return _se(0x00B4, "rx")


def _naga_bt():
    from batterybar.providers.windows_hid import Group, HidInterface
    h = HidInterface(b"bt-naga", 0x1532, 0x0000, 1, 2, -1, "Naga V2 HyperSpeed", "", HostTransport.BLUETOOTH,
                     "BTHLE\\naga", "bt")
    return build_mouse(Group("c:bt", [h]))[0]


def _naga_monitor(state, bt_level, rx_reply):
    from batterybar.core.monitor import Monitor
    from batterybar.core.models import BatteryReading
    from batterybar.providers.base import BatteryProvider, DiscoverySource
    from batterybar.providers.windows_hid import merge_connection_modes

    class Src(DiscoverySource):
        def discover(self):
            return merge_connection_modes(list(state["mice"]))

    class Prov(BatteryProvider):
        def handles(self, m): return True
        def read(self, m):
            if m.info.connection_mode == ConnectionMode.BLUETOOTH:
                lvl = bt_level()
                if lvl is None:
                    return BatteryReading(ReadingStatus.UNAVAILABLE, interface_key=m.interface_key,
                                          message="not sharing")
                return BatteryReading(ReadingStatus.CURRENT, percent=lvl, interface_key=m.interface_key)
            return rx_reply(m)

    return Monitor([Src()], [Prov()], 60)


def test_naga_on_bluetooth_with_receiver_still_plugged_is_one_card():
    from batterybar.core.models import BatteryReading
    state = {"mice": [_naga_receiver(), _naga_bt()]}
    asleep = lambda m: BatteryReading(ReadingStatus.UNAVAILABLE, interface_key=m.interface_key,
                                      message="Receiver connected, but the mouse isn't responding")
    snap = _naga_monitor(state, lambda: 35, asleep).refresh()
    assert len(snap.mice) == 1
    m = snap.mice[0]
    assert m.info.connection_mode == ConnectionMode.BLUETOOTH and m.reading.percent == 35
    assert m.info.display_name == "Razer Naga V2 HyperSpeed"


def test_naga_switches_back_to_receiver_on_same_card():
    from batterybar.core.models import BatteryReading
    state = {"mice": [_naga_receiver(), _naga_bt()]}
    bt = {"lvl": 35}
    rx = lambda m: BatteryReading(ReadingStatus.CURRENT, percent=36, interface_key=m.interface_key)
    mon = _naga_monitor(state, lambda: bt["lvl"], rx)
    assert mon.refresh().mice[0].info.connection_mode == ConnectionMode.BLUETOOTH
    bt["lvl"] = None                                   # mouse moved back to 2.4 GHz
    snap = mon.refresh()
    assert len(snap.mice) == 1
    assert snap.mice[0].info.connection_mode == ConnectionMode.WIRELESS_24GHZ
    assert snap.mice[0].reading.percent == 36


def test_naga_nothing_answers_shows_last_known_not_zero():
    from batterybar.core.models import BatteryReading
    state = {"mice": [_naga_receiver(), _naga_bt()]}
    bt = {"lvl": 35}
    asleep = lambda m: BatteryReading(ReadingStatus.UNAVAILABLE, interface_key=m.interface_key, message="asleep")
    mon = _naga_monitor(state, lambda: bt["lvl"], asleep)
    mon.refresh()
    bt["lvl"] = None
    m = mon.refresh().mice[0]
    assert m.reading.status == ReadingStatus.STALE and m.reading.percent == 35



def test_real_naga_bluetooth_ids_from_owner_diag():
    """Owner's diag 2026-12-11: Bluetooth Naga = 068E:00B5 'Naga V2 HS', with a
    keyboard collection. Must join the receiver's card, not go to 'uncertain'."""
    from batterybar.core.models import BatteryReading
    from batterybar.providers.windows_hid import Group, HidInterface, merge_connection_modes
    rows = [(0x01, 0x02), (0x0C, 0x01), (0x01, 0x80), (0x01, 0x00), (0x01, 0x00), (0x01, 0x06)]
    ifaces = [HidInterface(f"n{i}".encode(), 0x068E, 0x00B5, up, u, -1, "Naga V2 HS", "",
                           HostTransport.BLUETOOTH, f"BTHLE\\naga{i}", "7c8c94") for i, (up, u) in enumerate(rows)]
    bt, unsure = build_mouse(Group("c:7c8c94", ifaces))
    assert not unsure
    assert bt.info.display_name == "Razer Naga V2 HyperSpeed"
    assert bt.info.battery_type == BatteryType.REPLACEABLE_CELL and bt.info.rated_battery_hours == 400
    merged = merge_connection_modes([_naga_receiver(), bt])
    assert len(merged) == 1 and merged[0].info.connection_mode == ConnectionMode.BLUETOOTH



# ---------------------------------------------------------------- Basilisk X HyperSpeed (from OpenRazer, untested on hardware)
def _reply_tid(status, cls, cid, arg1, tid):
    buf = bytearray(90)
    buf[0], buf[1], buf[5], buf[6], buf[7] = status, tid, 2, cls, cid
    buf[9] = arg1
    buf[88] = crc(buf)
    return b"\x00" + bytes(buf)


def test_basilisk_x_hyperspeed_uses_transaction_ff_and_no_charging_query():
    t = FakeTransport({0x80: _reply_tid(2, 7, 0x80, 128, 0xFF)})
    m = razer_mouse(0x0083)
    assert m.info.display_name == "Razer Basilisk X HyperSpeed"
    assert m.info.battery_type == BatteryType.REPLACEABLE_CELL and m.info.rated_battery_hours == 285
    r = RazerProvider(t, lambda: True).read(m)
    assert r.percent == 50 and r.charge_state == ChargeState.NOT_APPLICABLE
    assert all(req[1] == 0xFF for _, req in t.sent)          # transaction ID 0xFF
    assert all(req[7] == 0x80 for _, req in t.sent)          # never asks for charging


def test_basilisk_x_bluetooth_name_match_but_not_v3_x():
    from batterybar.providers.windows_hid import bluetooth_lookup
    found = bluetooth_lookup(0, 0, "Basilisk X HyperSpeed")
    assert found[0] == "Razer Basilisk X HyperSpeed" and found[3].value == "Verified"
    assert bluetooth_lookup(0, 0, "BSK V3 X HyperSpeed") is None
    assert bluetooth_lookup(0, 0, "Basilisk V3 X HyperSpeed") is None


def test_basilisk_x_receiver_and_bluetooth_are_one_card():
    from batterybar.providers.windows_hid import Group, HidInterface, merge_connection_modes
    h = HidInterface(b"bt-bsk", 0x068E, 0x1234, 1, 2, -1, "Basilisk X HyperSpeed", "", HostTransport.BLUETOOTH, "BTHLE\\b", "btb")
    bt = build_mouse(Group("c:btb", [h]))[0]
    out = merge_connection_modes([razer_mouse(0x0083), bt])
    assert len(out) == 1 and out[0].device_id == "razer:basilisk-x-hyperspeed"
