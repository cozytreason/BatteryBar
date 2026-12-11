import json

import pytest

from batterybar.core.models import (
    BatteryReading, BatteryType, ChargeState, Compatibility, ConnectionMode, DiscoveredMouse,
    HostTransport, MouseInfo, ReadingStatus, raw_to_percent,
)
from batterybar.core.monitor import Monitor
from batterybar.core.notifications import NotificationTracker
from batterybar.core.settings import Settings, load_settings, save_settings
from batterybar.providers.base import BatteryProvider, DiscoverySource
from batterybar.providers.mock import MockWorld


# ---------------------------------------------------------------- models
def test_percent_validation():
    with pytest.raises(ValueError):
        BatteryReading(ReadingStatus.CURRENT, percent=101)
    with pytest.raises(ValueError):
        BatteryReading(ReadingStatus.UNAVAILABLE, percent=50)   # no % without a real reading
    with pytest.raises(ValueError):
        BatteryReading(ReadingStatus.CURRENT, percent=True)
    assert BatteryReading(ReadingStatus.CURRENT, percent=0).has_level


def test_raw_to_percent():
    assert raw_to_percent(255, 255) == 100
    assert raw_to_percent(0, 255) == 0
    assert raw_to_percent(128, 255) == 50
    assert raw_to_percent(94, 255) == 36      # 36.86 -> 36, like Synapse (not 37)
    assert raw_to_percent(254, 255) == 99     # only a true full reading shows 100
    with pytest.raises(ValueError):
        raw_to_percent(300, 255)


# ---------------------------------------------------------------- helpers
class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class ListSource(DiscoverySource):
    name = "list"

    def __init__(self):
        self.mice = []

    def discover(self):
        return list(self.mice)


class ScriptProvider(BatteryProvider):
    name = "script"

    def __init__(self, clock):
        self.next = {}
        self.calls = 0
        self.clock = clock

    def handles(self, mouse):
        return mouse.device_id in self.next

    def read(self, mouse):
        self.calls += 1
        r = self.next[mouse.device_id]
        if isinstance(r, Exception):
            raise r
        return r


def mouse(dev="m1", btype=BatteryType.INTERNAL_RECHARGEABLE, key=None, mode=ConnectionMode.WIRELESS_24GHZ):
    info = MouseInfo(dev, f"Mouse {dev}", connection_mode=mode, host_transport=HostTransport.USB,
                     battery_type=btype, compatibility=Compatibility.EXPERIMENTAL)
    return DiscoveredMouse(info, key or dev)


def cur(pct, clock, key=None, charge=ChargeState.NOT_CHARGING):
    return BatteryReading(ReadingStatus.CURRENT, percent=pct, charge_state=charge, timestamp=clock(), interface_key=key)


@pytest.fixture
def rig():
    clock = FakeClock()
    src, prov = ListSource(), ScriptProvider(clock)
    mon = Monitor([src], [prov], refresh_interval=60, tracker=NotificationTracker(20, 10, 30), clock=clock)
    return clock, src, prov, mon


# ---------------------------------------------------------------- monitor
def test_wired_only_never_queried_and_no_percent(rig):
    clock, src, prov, mon = rig
    src.mice = [mouse("w", BatteryType.NONE, mode=ConnectionMode.WIRED_USB)]
    prov.next["w"] = cur(5, clock)
    snap = mon.refresh()
    assert prov.calls == 0
    assert snap.mice[0].reading.status == ReadingStatus.NOT_APPLICABLE
    assert snap.mice[0].reading.percent is None
    assert snap.alerts == [] and snap.lowest() is None


def test_unsupported_mouse(rig):
    clock, src, prov, mon = rig
    src.mice = [mouse("u", BatteryType.UNKNOWN)]
    assert mon.refresh().mice[0].reading.status == ReadingStatus.UNSUPPORTED


def test_stale_then_disconnected(rig):
    clock, src, prov, mon = rig
    src.mice = [mouse()]
    prov.next["m1"] = cur(55, clock)
    assert mon.refresh().mice[0].reading.status == ReadingStatus.CURRENT
    clock.t += 60
    prov.next["m1"] = BatteryReading(ReadingStatus.UNAVAILABLE, message="asleep")
    shown = mon.refresh().mice[0].reading
    assert shown.status == ReadingStatus.STALE and shown.percent == 55 and shown.message == "asleep"
    clock.t += 60
    src.mice = []
    m = mon.refresh().mice[0]
    assert not m.connected and m.reading.status == ReadingStatus.DISCONNECTED and m.reading.percent is None
    assert m.reading.message == "Wireless dongle/receiver no longer detected."
    clock.t += 11 * 60
    assert mon.refresh().mice == []


def test_current_reading_ages_into_stale(rig):
    clock, src, prov, mon = rig
    src.mice = [mouse()]
    prov.next["m1"] = cur(70, clock)
    mon.refresh()
    clock.t += 400                       # provider keeps returning the same old reading
    assert mon.refresh().mice[0].reading.status == ReadingStatus.STALE


def test_one_failing_provider_does_not_block_others(rig):
    clock, src, prov, mon = rig
    src.mice = [mouse("bad"), mouse("good")]
    prov.next["bad"] = RuntimeError("boom")
    prov.next["good"] = cur(80, clock)
    snap = {m.info.device_id: m for m in mon.refresh().mice}
    assert snap["bad"].reading.status == ReadingStatus.ERROR
    assert snap["good"].reading.percent == 80


def test_backoff_after_repeated_errors(rig):
    clock, src, prov, mon = rig
    src.mice = [mouse()]
    prov.next["m1"] = BatteryReading(ReadingStatus.ERROR)
    mon.refresh()
    mon.refresh()
    assert prov.calls == 2              # two real failures so far
    mon.refresh()
    assert prov.calls == 2              # third refresh is skipped (backing off)
    mon.refresh()
    assert prov.calls == 3              # and then it tries again: no endless silence


def test_hybrid_transition_discards_old_interface_reply(rig):
    clock, src, prov, mon = rig
    src.mice = [mouse("h", key="h:24")]
    prov.next["h"] = cur(41, clock, key="h:24")
    mon.refresh()
    src.mice = [mouse("h", key="h:usb", mode=ConnectionMode.WIRED_USB)]
    prov.next["h"] = cur(10, clock, key="h:24")          # late reply from the OLD path
    m = mon.refresh().mice[0]
    assert m.reading.percent != 10
    assert m.reading.status == ReadingStatus.STALE        # old value shown only as last-known
    assert len(mon.refresh().mice) == 1                   # never a duplicate card


def test_identical_models_stay_separate(rig):
    clock, src, prov, mon = rig
    src.mice = [mouse("a"), mouse("b")]
    prov.next.update(a=cur(73, clock), b=cur(31, clock))
    snap = mon.refresh()
    assert len(snap.mice) == 2
    assert snap.lowest().info.device_id == "b"


def test_broken_source_reported_not_fatal(rig):
    clock, src, prov, mon = rig

    class Broken(DiscoverySource):
        name = "broken"

        def discover(self):
            raise OSError("nope")

    mon.sources.append(Broken())
    src.mice = [mouse()]
    prov.next["m1"] = cur(50, clock)
    snap = mon.refresh()
    assert snap.source_errors and snap.mice[0].reading.percent == 50


# ---------------------------------------------------------------- notifications
def _info(btype=BatteryType.INTERNAL_RECHARGEABLE):
    return MouseInfo("d", "Viper", battery_type=btype)


def r(pct, charge=ChargeState.NOT_CHARGING, status=ReadingStatus.CURRENT):
    return BatteryReading(status, percent=pct, charge_state=charge)


def test_low_fires_once_then_rearms_after_recovery():
    t = NotificationTracker(20, 10, cooldown_min=0)
    assert [a.level for a in t.update(_info(), r(19), now=0)] == ["low"]
    assert t.update(_info(), r(18), now=60) == []
    assert t.update(_info(), r(22), now=120) == []      # inside hysteresis: still disarmed
    assert t.update(_info(), r(19), now=180) == []
    t.update(_info(), r(30, ChargeState.CHARGING), now=240)
    assert [a.level for a in t.update(_info(), r(19), now=300)] == ["low"]


def test_critical_supersedes_low_and_startup_below_threshold():
    t = NotificationTracker(20, 10, 0)
    alerts = t.update(_info(), r(5), now=0)
    assert [a.level for a in alerts] == ["critical"]
    assert t.update(_info(), r(4), now=10) == []


def test_no_alerts_for_stale_or_wired_or_missing():
    t = NotificationTracker()
    assert t.update(_info(), r(5, status=ReadingStatus.STALE), now=0) == []
    assert t.update(_info(BatteryType.NONE), r(5), now=0) == []
    assert t.update(_info(), BatteryReading(ReadingStatus.UNAVAILABLE), now=0) == []


def test_replaceable_cell_wording():
    t = NotificationTracker(20, 10, 0)
    a = t.update(_info(BatteryType.REPLACEABLE_CELL), r(15, ChargeState.NOT_APPLICABLE), now=0)[0]
    assert "replacement" in a.body.lower() and "charge" not in a.body.lower()


def test_cooldown_blocks_quick_refire():
    t = NotificationTracker(20, 10, cooldown_min=30)
    t.update(_info(), r(19), now=0)
    t.update(_info(), r(30), now=60)
    assert t.update(_info(), r(19), now=120) == []
    assert t.update(_info(), r(19), now=31 * 60) != []


# ---------------------------------------------------------------- settings
def test_settings_roundtrip_and_corruption(tmp_path):
    p = tmp_path / "settings.json"
    save_settings(Settings(refresh_interval=120, razer_queries_approved=True), p)
    s, warn = load_settings(p)
    assert warn is None and s.refresh_interval == 120 and s.razer_queries_approved is True

    p.write_text(json.dumps({"refresh_interval": 7, "low_threshold": "x", "razer_queries_approved": False}))
    s, warn = load_settings(p)
    assert s.refresh_interval == 60 and s.low_threshold == 20 and s.razer_queries_approved is False

    p.write_text("{not json")
    s, warn = load_settings(p)
    assert warn and (tmp_path / "settings.json.corrupt").exists() and s == Settings()


# ---------------------------------------------------------------- mock world
def test_mock_world_scenarios():
    world = MockWorld()
    clock = FakeClock()
    mon = Monitor([world], [world], refresh_interval=5, tracker=NotificationTracker(20, 10, 0), clock=clock)
    levels_seen = set()
    hybrid_modes = set()
    for _ in range(6):
        snap = mon.refresh()
        clock.t += 5
        assert all(m.info.simulated for m in snap.mice)
        levels_seen |= {a.level for a in snap.alerts}
        by_id = {m.info.device_id: m for m in snap.mice}
        hybrid_modes.add(by_id["mock:hybrid"].info.connection_mode)
        assert by_id["mock:wired"].reading.percent is None
    assert levels_seen == {"low", "critical"}
    assert hybrid_modes == {ConnectionMode.WIRELESS_24GHZ, ConnectionMode.WIRED_USB}
    assert by_id["mock:leaving"].reading.status == ReadingStatus.DISCONNECTED
    assert by_id["mock:stale"].reading.status == ReadingStatus.STALE
