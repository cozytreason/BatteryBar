import json

from batterybar.core.estimates import EstimatorConfig, RuntimeEstimator, describe
from batterybar.core.models import BatteryReading, BatteryType, ChargeState, MouseInfo, ReadingStatus

RECH = MouseInfo("viper", "Viper V3 Pro SE", battery_type=BatteryType.INTERNAL_RECHARGEABLE)
AA = MouseInfo("naga", "Naga V2 HyperSpeed", battery_type=BatteryType.REPLACEABLE_CELL)
WIRED = MouseInfo("wired", "Office mouse", battery_type=BatteryType.NONE)
CFG = EstimatorConfig(min_span_s=2 * 3600, min_drop=3, min_samples=6, max_gap_s=15 * 60)


def rd(pct, t, charge=ChargeState.NOT_CHARGING, status=ReadingStatus.CURRENT):
    return BatteryReading(status, percent=pct, charge_state=charge, timestamp=t)


def feed(est, info, points, step=60.0, start=0.0, charge=ChargeState.NOT_CHARGING):
    """points: levels, one per refresh `step` seconds apart. Returns last reading."""
    t = start
    r = None
    for p in points:
        r = rd(p, t, charge)
        est.update(info, r, now=t)
        t += step
    return r, t


def drain(start_pct, hours, rate_per_h, step=60.0):
    """Whole-percent readings for a steady drain, like a real mouse reports."""
    n = int(hours * 3600 / step) + 1
    return [int(start_pct - rate_per_h * (i * step / 3600)) for i in range(n)]


def test_steady_drain_gives_sensible_estimate():
    e = RuntimeEstimator(None, CFG)
    last, _ = feed(e, RECH, drain(80, 4, 2.0))          # 2 %/h for 4 hours -> ~72 %
    est = e.estimate(RECH, last)
    assert est.status == "ready"
    assert 1.6 < est.rate_per_hour < 2.4
    assert 28 < est.hours_left < 45                     # ~72 / 2 = 36 h
    assert describe(est).startswith("Time left: about ") and "h of use" in describe(est)
    assert len("   " + describe(est)) <= 78


def test_learning_until_enough_history():
    e = RuntimeEstimator(None, CFG)
    last, _ = feed(e, RECH, drain(80, 1, 2.0))          # only 1 h and a 2-point drop
    est = e.estimate(RECH, last)
    assert est.status == "learning" and est.hours_left is None
    assert describe(est).startswith("Time left: still learning (needs ")


def test_no_estimate_while_charging_and_history_resets():
    e = RuntimeEstimator(None, CFG)
    last, t = feed(e, RECH, drain(80, 4, 2.0))
    charging = rd(73, t, ChargeState.CHARGING)
    e.update(RECH, charging, now=t)
    assert e.estimate(RECH, charging) is None
    # back on battery after charging: no wait, uses the rate learned before the charge
    after, _ = feed(e, RECH, [90, 90], start=t + 600)
    est = e.estimate(RECH, after)
    assert est.status == "ready" and est.basis == "previous"
    assert 40 < est.hours_left < 56                     # 90 % at ~2 %/h
    assert describe(est).endswith("(from your last charge)")


def test_level_rise_resets_history():
    e = RuntimeEstimator(None, CFG)
    last, t = feed(e, AA, drain(40, 4, 2.0))
    assert e.estimate(AA, last).status == "ready"
    fresh, _ = feed(e, AA, [100], start=t)              # new AA cells
    est = e.estimate(AA, fresh)
    assert est.basis == "previous"                      # trend restarted, learned rate kept
    assert describe(est).endswith("(rough: from your last batteries)")


def test_pc_off_overnight_does_not_stretch_time():
    e = RuntimeEstimator(None, CFG)
    _, t = feed(e, RECH, drain(80, 3, 2.0))             # 80 -> 74 over 3 h
    t += 10 * 3600                                      # PC off for 10 h
    last, _ = feed(e, RECH, drain(73, 3, 2.0), start=t) # 73 -> 67 over 3 h
    est = e.estimate(RECH, last)
    assert 1.6 < est.rate_per_hour < 2.4                # still ~2 %/h, not ~0.8 %/h


def test_never_for_wired_only_or_stale():
    e = RuntimeEstimator(None, CFG)
    feed(e, WIRED, drain(80, 4, 2.0))
    assert e.estimate(WIRED, rd(50, 0)) is None
    stale = rd(50, 0, status=ReadingStatus.STALE)
    e.update(RECH, stale, now=0)
    assert e.estimate(RECH, stale) is None


def test_aa_marked_rough():
    e = RuntimeEstimator(None, CFG)
    last, _ = feed(e, AA, drain(60, 4, 1.5))
    line = describe(e.estimate(AA, last))
    assert e.estimate(AA, last).rough and "(rough: dropping" in line
    assert len("   " + line) <= 78                     # fits a standard console line


def test_history_survives_restart_and_ignores_junk(tmp_path):
    import time
    path = tmp_path / "history.json"
    e = RuntimeEstimator(path, CFG)
    last, _ = feed(e, RECH, drain(80, 4, 2.0), start=time.time() - 5 * 3600)
    e.save()
    again = RuntimeEstimator(path, CFG)
    assert again.estimate(RECH, last).status == "ready"
    path.write_text("{broken")
    assert RuntimeEstimator(path, CFG).estimate(RECH, last).status == "learning"   # no rating on RECH


def test_devices_unseen_for_30_days_are_dropped_on_save(tmp_path):
    path = tmp_path / "history.json"
    e = RuntimeEstimator(path, CFG)
    feed(e, RECH, drain(80, 4, 2.0), start=0.0)          # 1970: long gone
    e.save()
    assert json.loads(path.read_text())["devices"] == {}


def test_monitor_attaches_estimates_in_mock_mode():
    from batterybar.core.estimates import MOCK_CONFIG
    from batterybar.core.monitor import Monitor
    from batterybar.core.notifications import NotificationTracker
    from batterybar.providers.mock import MockWorld

    class Clock:
        t = 1000.0
        def __call__(self): return self.t

    clock = Clock()
    world = MockWorld(clock=clock)
    mon = Monitor([world], [world], 5, NotificationTracker(), clock=clock,
                  estimator=RuntimeEstimator(None, MOCK_CONFIG))
    for _ in range(5):
        snap = mon.refresh()
        clock.t += 5
    by_id = {m.info.device_id: m for m in snap.mice}
    assert by_id["mock:aa"].estimate.status == "ready"        # draining AA mouse
    assert by_id["mock:usbchg"].estimate is None              # charging: no guess
    assert by_id["mock:wired"].estimate is None               # wired-only: no guess


# ---------------------------------------------------------------- new: no-wait estimates
VIPER = MouseInfo("viper-dongle", "Razer Viper V3 Pro SE", vendor_id=0x1532, product_id=0x00DF,
                  battery_type=BatteryType.INTERNAL_RECHARGEABLE, rated_battery_hours=95)


def test_rated_life_used_before_any_history():
    e = RuntimeEstimator(None, CFG)
    r = rd(80, 0)
    e.update(VIPER, r, now=0)
    est = e.estimate(VIPER, r)
    assert est.basis == "rated" and 75 < est.hours_left < 77        # 80 % of 95 h
    line = describe(est)
    assert "rated life" in line and len("   " + line) <= 78


def test_finer_razer_levels_learn_in_45_minutes():
    e = RuntimeEstimator(None, CFG)
    t, r = 0.0, None
    for i in range(46):                                  # 45 min at 2 %/h, 0-255 steps
        raw = int(round((80 - 2.0 * i / 60) * 255 / 100))
        r = BatteryReading(ReadingStatus.CURRENT, percent=(raw * 100) // 255, level_precise=raw * 100 / 255,
                           charge_state=ChargeState.NOT_CHARGING, timestamp=t)
        e.update(VIPER, r, now=t)
        t += 60
    est = e.estimate(VIPER, r)
    assert est.basis == "measured" and 1.5 < est.rate_per_hour < 2.5


def test_learned_rate_follows_model_if_device_id_changes():
    e = RuntimeEstimator(None, CFG)
    last, _ = feed(e, VIPER, drain(80, 4, 2.0))
    moved = MouseInfo("viper-dongle-other-port", VIPER.display_name, vendor_id=0x1532, product_id=0x00DF,
                      battery_type=BatteryType.INTERNAL_RECHARGEABLE, rated_battery_hours=95)
    r = rd(70, 99999)
    e.update(moved, r, now=99999)
    assert e.estimate(moved, r).basis == "previous"     # not back to the generic rating


def test_learned_rate_survives_restart(tmp_path):
    import time
    path = tmp_path / "history.json"
    e = RuntimeEstimator(path, CFG)
    _, t = feed(e, RECH, drain(80, 4, 2.0), start=time.time() - 5 * 3600)
    e.update(RECH, rd(70, t, ChargeState.CHARGING), now=t)   # charged
    e.save()
    again = RuntimeEstimator(path, CFG)
    r = rd(95, t + 600)
    again.update(RECH, r, now=t + 600)
    assert again.estimate(RECH, r).basis == "previous"


def test_unknown_mouse_without_rating_still_learns_honestly():
    e = RuntimeEstimator(None, CFG)
    r = rd(60, 0)
    e.update(RECH, r, now=0)
    est = e.estimate(RECH, r)
    assert est.status == "learning" and est.hours_left is None


def test_every_estimate_line_fits_console():
    from batterybar.core.estimates import Estimate
    for basis in ("measured", "previous", "rated"):
        for rough in (False, True):
            for hours in (0.5, 9, 92, 380):
                line = "   " + describe(Estimate("ready", hours, 2.7, rough, basis=basis))
                assert len(line) <= 78, line


# ---------------------------------------------------------------- owner bug 2026-12-11: "about 24330 h"
def _plateau_after_charge(e, info, hours=3.5):
    """Settles from ~85.9 to ~84 right after unplugging, then sits at 84.0/84.3 for hours."""
    import random
    rnd = random.Random(1)
    t, r = 0.0, None
    raws = [219, 217, 216] + [rnd.choice([214, 215]) for _ in range(int(hours * 60))]
    for raw in raws:
        r = BatteryReading(ReadingStatus.CURRENT, percent=(raw * 100) // 255, level_precise=raw * 100 / 255,
                           charge_state=ChargeState.NOT_CHARGING, timestamp=t)
        e.update(info, r, now=t)
        t += 60
    return r


def test_flat_readings_after_charge_do_not_produce_absurd_estimate():
    e = RuntimeEstimator(None, CFG)
    last = _plateau_after_charge(e, VIPER)
    est = e.estimate(VIPER, last)
    assert est.basis == "rated"                       # no fake "measured" or "learned" trend
    assert est.hours_left < 95 * 1.0


def test_bad_rate_saved_by_older_version_is_ignored(tmp_path):
    import time
    path = tmp_path / "history.json"
    now = time.time()
    path.write_text(json.dumps({"version": 2, "devices": {
        VIPER.device_id: {"samples": [], "last_wall": None, "seen": now, "fine": True, "learned": 0.00345}},
        "models": {"model:1532:00df": 0.00345}}))
    e = RuntimeEstimator(path, CFG)
    r = rd(84, now)
    e.update(VIPER, r, now=now)
    est = e.estimate(VIPER, r)
    assert est.basis == "rated" and 70 < est.hours_left < 90


def test_implausible_rate_without_rating_is_rejected():
    e = RuntimeEstimator(None, CFG)
    # 80 -> 77 over 4 h but mostly flat noise; or a "rate" implying > 2000 h: no estimate
    last, _ = feed(e, RECH, [80] * 120 + [79] * 100 + [77])
    est = e.estimate(RECH, last)
    assert est.status == "learning" or est.hours_left < 2000


def test_huge_hours_display_capped():
    from batterybar.core.estimates import Estimate
    assert "1000+ h of use" in describe(Estimate("ready", 24330, 0.003, basis="previous"))
