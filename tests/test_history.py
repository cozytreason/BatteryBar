from batterybar.core.history import HistoryLog
from batterybar.core.models import BatteryReading, ChargeState, MouseInfo, MouseStatus, ReadingStatus


def st(pct, status=ReadingStatus.CURRENT, connected=True, charge=ChargeState.NOT_CHARGING):
    return MouseStatus(MouseInfo("v", "Viper"), BatteryReading(status, percent=pct, charge_state=charge), connected, 0.0)


def test_records_throttled_points_and_reloads(tmp_path):
    p = tmp_path / "history_log.json"
    h = HistoryLog(p, point_every_s=300)
    h.record([st(84)], now=1000)
    h.record([st(84)], now=1060)                 # same value within 5 min: skipped
    h.record([st(83)], now=1120)                 # value changed: kept
    h.record([st(None, ReadingStatus.UNAVAILABLE)], now=1180)   # no fake points
    h.record([st(83, charge=ChargeState.CHARGING)], now=1200)  # charging flag change: kept
    assert [pt[1:] for pt in h.points("v", 0)] == [(84, False), (83, False), (83, True)]
    h.save()
    again = HistoryLog(p)
    assert again.devices() == [("v", "Viper")] and len(again.points("v", 0)) == 3


def test_old_points_dropped_after_7_days():
    h = HistoryLog(None)
    h.record([st(90)], now=0)
    h.record([st(80)], now=8 * 86400)
    assert [pt[1] for pt in h.points("v", -1)] == [80]


def test_corrupt_file_starts_fresh(tmp_path):
    p = tmp_path / "history_log.json"
    p.write_text("{nope")
    assert HistoryLog(p).devices() == []
