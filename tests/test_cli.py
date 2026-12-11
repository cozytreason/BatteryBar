from batterybar.cli import ALT_SCREEN_OFF, ALT_SCREEN_ON, frame_in_place


def test_frame_redraws_in_place_without_clearing_scrollback():
    out = frame_in_place("line one\nline two")
    assert out.startswith("\x1b[H")              # back to top-left
    assert "\x1b[2J" not in out                   # no full clear (that is what piled up copies)
    assert out.count("\x1b[K") == 2 and out.endswith("\x1b[J")


def test_alternate_screen_is_entered_and_restored():
    assert "?1049h" in ALT_SCREEN_ON and "?1049l" in ALT_SCREEN_OFF
    assert "?25l" in ALT_SCREEN_ON and "?25h" in ALT_SCREEN_OFF     # cursor hidden, then shown again


def _status(dev, name, connected, mode):
    from batterybar.core.models import BatteryReading, MouseInfo, MouseStatus, ReadingStatus
    info = MouseInfo(dev, name, connection_mode=mode)
    st = ReadingStatus.CURRENT if connected else ReadingStatus.DISCONNECTED
    return MouseStatus(info, BatteryReading(st), connected, 0.0)


def test_disconnected_card_has_no_number_and_shows_old_mode():
    from batterybar.cli import Style, render_mouse, unique_names
    from batterybar.core.models import ConnectionMode
    from batterybar.core.settings import Settings
    live = _status("cable", "Razer Viper V3 Pro SE", True, ConnectionMode.WIRED_USB)
    gone = _status("dongle", "Razer Viper V3 Pro SE", False, ConnectionMode.WIRELESS_24GHZ)
    names = unique_names([live, gone])
    assert names == {"cable": "Razer Viper V3 Pro SE", "dongle": "Razer Viper V3 Pro SE"}
    head = render_mouse(gone, names["dongle"], Settings(), Style(False), 0.0)[0]
    assert "2.4 GHz wireless (disconnected)" in head and "#2" not in head


def test_two_connected_identical_mice_still_numbered():
    from batterybar.cli import unique_names
    from batterybar.core.models import ConnectionMode
    a = _status("a", "Razer Viper V3 Pro SE", True, ConnectionMode.WIRELESS_24GHZ)
    b = _status("b", "Razer Viper V3 Pro SE", True, ConnectionMode.WIRELESS_24GHZ)
    assert unique_names([a, b])["b"] == "Razer Viper V3 Pro SE #2"
