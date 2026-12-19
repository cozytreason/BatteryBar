"""DualShock 4 (experimental, undocumented): battery parsing and discovery, with fake devices."""
from batterybar.core.models import BatteryType, ChargeState, ConnectionMode, HostTransport, ReadingStatus
from batterybar.providers.dualshock4 import DualShock4Provider, parse_battery
from batterybar.providers.windows_hid import Group, HidInterface, build_controller, merge_controllers


def usb_report(byte30):
    r = bytearray(64)
    r[0], r[30] = 0x01, byte30
    r[5] = 0x08                       # some button/stick data that must be ignored
    return bytes(r)


def bt_report(byte32, pad=547):
    r = bytearray(pad)
    r[0], r[32] = 0x11, byte32
    return bytes(r)


def test_parse_matches_linux_hid_sony_rules():
    assert parse_battery(usb_report(0x05)) == (60, ChargeState.NOT_CHARGING)   # on battery: (5+1)*10
    assert parse_battery(usb_report(0x09)) == (100, ChargeState.NOT_CHARGING)  # (9+1) capped at 10
    assert parse_battery(usb_report(0x15)) == (50, ChargeState.CHARGING)       # cable bit, level 5
    assert parse_battery(usb_report(0x1B)) == (100, ChargeState.FULL)          # cable, level 11 = full
    assert parse_battery(bt_report(0x03)) == (40, ChargeState.NOT_CHARGING)    # Bluetooth full report


def test_reports_without_battery_are_ignored():
    short_bt = bytes([0x01] + [0] * 9)                    # Bluetooth "basic" report
    padded_bt = bytes([0x01] + [0] * 546)                 # same, padded by Windows
    assert parse_battery(short_bt) is None and parse_battery(padded_bt) is None
    assert parse_battery(b"") is None and parse_battery(bytes([0x05] * 64)) is None


class FakeDev:
    def __init__(self, reports, log):
        self.reports, self.log = list(reports), log
    def open_path(self, p): self.log.append(("open", p))
    def get_feature_report(self, rid, n): self.log.append(("feature", rid)); return [rid] + [0] * (n - 1)
    def read(self, n, timeout=0): return self.reports.pop(0) if self.reports else []
    def close(self): self.log.append(("close",))


class FakeHid:
    def __init__(self, reports): self.reports, self.log = reports, []
    def device(self): return FakeDev(self.reports, self.log)


def pad(transport, path=b"p"):
    h = HidInterface(path, 0x054C, 0x09CC, 0x01, 0x05, 0 if transport == HostTransport.USB else -1,
                     "Wireless Controller", "Sony", transport, "i", "c-" + transport.name)
    return build_controller(Group("c:" + transport.name, [h]))


def test_discovery_names_and_types_it():
    m = pad(HostTransport.BLUETOOTH)
    assert m.info.display_name == "PS4 controller (DualShock 4)"
    assert m.info.kind == "controller" and m.info.battery_type == BatteryType.INTERNAL_RECHARGEABLE
    assert pad(HostTransport.USB).info.connection_mode == ConnectionMode.WIRED_USB


def test_usb_read_takes_only_the_battery_byte():
    hid = FakeHid([usb_report(0x15)])
    r = DualShock4Provider(hid).read(pad(HostTransport.USB))
    assert r.status == ReadingStatus.CURRENT and r.percent == 50 and r.charge_state == ChargeState.CHARGING
    assert ("feature", 0x05) not in hid.log                # USB needs no wake-up
    assert hid.log[-1] == ("close",)                        # device closed after one read


def test_bluetooth_wakes_full_reports_once_then_reads():
    hid = FakeHid([bytes([0x01] + [0] * 9), bt_report(0x06)])
    prov = DualShock4Provider(hid)
    m = pad(HostTransport.BLUETOOTH)
    assert prov.read(m).percent == 70
    assert hid.log.count(("feature", 0x05)) == 1
    hid.reports[:] = [bt_report(0x06)]
    prov.read(m)
    assert hid.log.count(("feature", 0x05)) == 1           # not repeated


def test_no_report_is_unavailable_not_zero():
    r = DualShock4Provider(FakeHid([])).read(pad(HostTransport.USB))
    assert r.status == ReadingStatus.UNAVAILABLE and r.percent is None


def test_cable_plus_bluetooth_is_one_card_using_real_charging_state():
    merged = merge_controllers([pad(HostTransport.USB, b"u"), pad(HostTransport.BLUETOOTH, b"b")])
    assert len(merged) == 1 and merged[0].info.connection_mode == ConnectionMode.WIRED_USB
    assert merged[0].note is None                           # charging comes from the controller, not assumed
    hid = FakeHid([usb_report(0x1B)])
    r = DualShock4Provider(hid).read(merged[0])
    assert r.charge_state == ChargeState.FULL and hid.log[0] == ("open", b"u")   # cable path first


def test_other_sony_or_unknown_usb_gamepads_stay_hidden():
    h = HidInterface(b"x", 0x054C, 0x0CE6, 0x01, 0x05, 0, "DualSense", "Sony", HostTransport.USB, "i", "c")
    assert build_controller(Group("c:x", [h])) is None      # only the DualShock 4 is added
