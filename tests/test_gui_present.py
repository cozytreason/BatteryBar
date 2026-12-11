"""Card wording rules for the desktop app (no Qt needed)."""
from batterybar.core.estimates import Estimate
from batterybar.core.models import (
    BatteryReading, BatteryType, ChargeState, Compatibility, ConnectionMode, HostTransport, MouseInfo,
    MouseStatus, ReadingStatus,
)
from batterybar.core.settings import Settings
from batterybar.gui import theme
from batterybar.gui.present import card_view, summary, tray_text

S = Settings()


def ms(pct=None, status=ReadingStatus.CURRENT, charge=ChargeState.NOT_CHARGING, btype=BatteryType.INTERNAL_RECHARGEABLE,
       mode=ConnectionMode.WIRELESS_24GHZ, connected=True, est=None, msg=None, kind="mouse", ts=1000.0, coarse=None):
    info = MouseInfo("d", "Razer Viper V3 Pro SE", connection_mode=mode, host_transport=HostTransport.USB,
                     battery_type=btype, compatibility=Compatibility.VERIFIED, kind=kind)
    r = BatteryReading(status, percent=pct, charge_state=charge, message=msg, timestamp=ts, coarse_level=coarse)
    return MouseStatus(info, r, connected, ts, None, est)


def test_normal_card_matches_mockup():
    v = card_view(ms(84, est=Estimate("ready", 62, 1.3, basis="measured")), S, now=1000)
    assert (v.percent_text, v.status, v.remaining) == ("84%", "Discharging", "~62 hours")
    assert v.subtitle == "Rechargeable mouse · 2.4 GHz" and v.percent_colour == theme.GREEN


def test_low_and_critical():
    assert card_view(ms(18), S, 1000).status == "Low battery"
    v = card_view(ms(7), S, 1000)
    assert v.status == "Battery critical" and v.percent_colour == theme.RED


def test_wired_only_never_shows_a_percentage():
    v = card_view(ms(None, ReadingStatus.NOT_APPLICABLE, btype=BatteryType.NONE, mode=ConnectionMode.WIRED_USB), S, 1000)
    assert v.percent_text == "N/A" and v.status == "USB powered — no battery" and v.remaining == "Not applicable"
    assert v.subtitle.startswith("Wired-only mouse")


def test_asleep_mouse_is_not_zero():
    v = card_view(ms(None, ReadingStatus.UNAVAILABLE,
                     msg="Receiver connected, but the mouse isn't responding (asleep or switched off)."), S, 1000)
    assert v.percent_text == "—" and v.bar_fill is None and v.status == "Asleep or switched off"


def test_stale_says_last_known():
    v = card_view(ms(55, ReadingStatus.STALE, ts=1000), S, now=1000 + 300)
    assert v.status == "Last known · 5 min ago" and v.percent_colour == theme.MUTED


def test_charging_card():
    v = card_view(ms(76, charge=ChargeState.CHARGING, mode=ConnectionMode.WIRED_USB), S, 1000)
    assert v.status == "Charging" and v.remaining == "Charging" and "USB" in v.subtitle


def test_disconnected_card():
    v = card_view(ms(None, ReadingStatus.DISCONNECTED, connected=False, ts=1000), S, now=1060)
    assert v.status.startswith("Disconnected") and v.percent_text == "—"


def test_estimate_texts():
    assert card_view(ms(84, est=Estimate("learning", learning_note="~1 h more use")), S, 1000).remaining == "Learning…"
    assert card_view(ms(84, est=Estimate("ready", 24330, 0.003, basis="previous")), S, 1000).remaining == "1000+ hours"
    assert card_view(ms(84, est=Estimate("ready", 0.5, 150, basis="measured")), S, 1000).remaining == "under 1 hour"


def test_controller_coarse_level():
    v = card_view(ms(None, coarse="Medium", kind="controller"), S, 1000)
    assert v.percent_text == "Medium" and "controller" in v.subtitle


def test_summary_counts_and_section():
    mice = [ms(84), ms(18), ms(None, ReadingStatus.NOT_APPLICABLE, btype=BatteryType.NONE)]
    sm = summary(mice, S)
    assert (sm.connected, sm.battery_powered, sm.low, sm.section) == (3, 2, 1, "CONNECTED MICE")
    assert summary(mice + [ms(40, kind="controller")], S).section == "CONNECTED DEVICES"


def test_tray_text_fits_windows_limit():
    t = tray_text([ms(84)] * 20)
    assert t.startswith("BatteryBar — Viper V3 Pro SE 84%") and len(t) <= 127
