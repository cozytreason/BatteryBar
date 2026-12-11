"""BatteryBar desktop app (PySide6).

    python -m batterybar.gui            normal start
    python -m batterybar.gui --mock     simulated devices (for testing the UI)
    BatteryBar.exe --minimized          start in the tray (used by launch-at-startup)
    BatteryBar.exe --diag               write a diagnostics report and open it

Hardware access runs on a background thread so the window never freezes;
results come back to the UI thread as Snapshot objects.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import logging
import os
import sys
import time
from types import SimpleNamespace
from typing import Optional

from PySide6.QtCore import QObject, QThread, QTimer, QUrl, Qt, Signal, Slot
from PySide6.QtGui import QAction, QDesktopServices, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QMainWindow, QMenu, QMessageBox, QPushButton,
    QStackedWidget, QSystemTrayIcon, QToolButton, QVBoxLayout, QWidget,
)

from batterybar import __version__
from batterybar.core.history import HistoryLog
from batterybar.core.settings import default_settings_path, load_settings, save_settings
from batterybar.gui import icons, present, startup, theme
from batterybar.gui.widgets import DeviceCard, EmptyCard, HistoryPage, SettingsPage, StatCard, label, scroll

log = logging.getLogger("batterybar.gui")
INSTANCE_KEY = "BatteryBar-single-instance"


# ---------------------------------------------------------------- background worker
class Worker(QObject):
    snapshot = Signal(object)
    failed = Signal(str)

    def __init__(self, settings, mock: bool, hid_mod, demo: bool = False):
        super().__init__()
        self.settings = settings
        self.mock = mock
        self.demo = demo
        self.hid_mod = hid_mod
        self.monitor = None
        self.discovery = None
        self._busy = False

    @Slot()
    def setup(self) -> None:
        from batterybar.cli import build_monitor
        args = SimpleNamespace(mock=self.mock, demo=self.demo, all=False, no_estimates=False,
                               interval=5 if self.mock else self.settings.refresh_interval)
        self.monitor, self.discovery = build_monitor(args, self.settings, self.hid_mod)
        self.refresh()

    @Slot()
    def refresh(self) -> None:
        if self._busy or self.monitor is None:
            return
        self._busy = True
        try:
            self.snapshot.emit(self.monitor.refresh())
        except Exception as exc:          # never let the thread die
            log.exception("refresh failed")
            self.failed.emit(str(exc))
        finally:
            self._busy = False

    @Slot()
    def apply_settings(self) -> None:
        """Apply changed settings in place (keeps alert state and history)."""
        m, s = self.monitor, self.settings
        if m is None:
            return
        if not self.mock:
            m.refresh_interval = s.refresh_interval
        m.tracker.low, m.tracker.critical = s.low_threshold, s.critical_threshold
        m.tracker.cooldown_s = s.notification_cooldown_min * 60
        if self.discovery is not None:
            self.discovery.merge_modes = s.merge_connection_modes
        if s.estimates_enabled and m.estimator is None:
            from batterybar.core.estimates import MOCK_CONFIG, RuntimeEstimator
            m.estimator = (RuntimeEstimator(None, MOCK_CONFIG) if self.mock
                           else RuntimeEstimator(default_settings_path().with_name("history.json")))
        elif not s.estimates_enabled:
            m.estimator = None

    @Slot()
    def shutdown(self) -> None:
        if self.monitor is not None:
            if self.monitor.estimator is not None:
                self.monitor.estimator.save()
            self.monitor.close()


# ---------------------------------------------------------------- main window
class MainWindow(QMainWindow):
    request_refresh = Signal()
    settings_changed = Signal()

    def __init__(self, settings, mock: bool, worker: Worker):
        super().__init__()
        self.s = settings
        self.mock = mock
        self.worker = worker
        self.snap = None
        self.last_update: Optional[float] = None
        self.cards: dict[str, DeviceCard] = {}
        self.history = HistoryLog(None if mock else default_settings_path().with_name("history_log.json"),
                                  point_every_s=5 if mock else 300)
        self._told_about_tray = False
        self._quitting = False

        self.setWindowTitle("BatteryBar")
        self.setWindowIcon(icons.app_qicon())
        self.resize(800, 700)
        self.setMinimumSize(640, 520)

        root = QWidget()
        lay = QVBoxLayout(root)
        lay.setContentsMargins(18, 16, 18, 10)
        lay.setSpacing(14)
        lay.addLayout(self._header())
        lay.addLayout(self._tabs())

        self.pages = QStackedWidget()
        self.pages.addWidget(self._overview())
        self.history_page = HistoryPage(lambda: self.history, self._history_text)
        self.pages.addWidget(self.history_page)
        self.settings_page = SettingsPage(self.s, startup.supported(), self._open_data_folder, __version__)
        self.settings_page.changed.connect(self._on_settings_changed)
        self.pages.addWidget(self.settings_page)
        lay.addWidget(self.pages, 1)

        div = QFrame()
        div.setObjectName("divider")
        lay.addWidget(div)
        foot = QHBoxLayout()
        foot.addWidget(label(f"BatteryBar {__version__}", "faint"))
        foot.addStretch(1)
        self.footer_right = label("Starting…", "faint")
        foot.addWidget(self.footer_right)
        lay.addLayout(foot)
        self.setCentralWidget(root)

        self._make_tray()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.request_refresh.emit)
        self.timer.start((5 if mock else self.s.refresh_interval) * 1000)
        self.ticker = QTimer(self)
        self.ticker.timeout.connect(self._tick)
        self.ticker.start(10_000)

    # ---------------------------------------------------- layout pieces
    def _header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(12)
        brand = QLabel()
        brand.setPixmap(icons.app_icon(44))
        row.addWidget(brand)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(label("BatteryBar", "title"))
        names.addWidget(label("Your devices. One place.", "subtitle"))
        row.addLayout(names)
        row.addStretch(1)
        self.status = label("● Starting", "status")
        row.addWidget(self.status)
        btn = QToolButton()
        btn.setObjectName("refresh")
        btn.setText("⟳")
        btn.setToolTip("Refresh now")
        btn.clicked.connect(self.refresh_now)
        row.addWidget(btn)
        return row

    def _tabs(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        self.tab_group = QButtonGroup(self)
        for i, text in enumerate(("Overview", "History", "Settings")):
            b = QPushButton(text)
            b.setObjectName("tab")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            if i == 0:
                b.setChecked(True)
            self.tab_group.addButton(b, i)
            row.addWidget(b, 1)
        self.tab_group.idClicked.connect(self._switch_tab)
        return row

    def _overview(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 4, 0)
        lay.setSpacing(12)
        stats = QHBoxLayout()
        stats.setSpacing(10)
        self.stat_connected = StatCard("Connected")
        self.stat_powered = StatCard("Battery-powered")
        self.stat_low = StatCard("Low battery")
        for c in (self.stat_connected, self.stat_powered, self.stat_low):
            stats.addWidget(c, 1)
        lay.addLayout(stats)
        self.section = label("CONNECTED MICE", "section")
        lay.addWidget(self.section)
        self.card_box = QVBoxLayout()
        self.card_box.setSpacing(10)
        lay.addLayout(self.card_box)
        self.empty = EmptyCard()
        self.empty.hide()
        lay.addWidget(self.empty)
        lay.addStretch(1)
        return scroll(page)

    def _make_tray(self) -> None:
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(icons.tray_icon(None, theme.TEXT), self)
        self.tray.setToolTip("BatteryBar")
        menu = QMenu()
        for text, fn in (("Open BatteryBar", self.show_window), ("Refresh now", self.refresh_now)):
            act = QAction(text, menu)
            act.triggered.connect(fn)
            menu.addAction(act)
        menu.addSeparator()
        quit_act = QAction("Quit BatteryBar", menu)
        quit_act.triggered.connect(self.quit_app)
        menu.addAction(quit_act)
        self._tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.show_window() if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
        self.tray.show()

    # ---------------------------------------------------- behaviour
    def _switch_tab(self, i: int) -> None:
        self.pages.setCurrentIndex(i)
        if i == 1:
            self.history_page.refresh_devices()

    def refresh_now(self) -> None:
        self.status.setText("● Refreshing")
        self.request_refresh.emit()

    @Slot(object)
    def on_snapshot(self, snap) -> None:
        self.snap = snap
        self.last_update = snap.timestamp
        self.history.record(snap.mice, snap.timestamp)
        self._render()
        self._update_tray()
        if snap.alerts and self.s.notifications_enabled and self.tray is not None:
            for a in snap.alerts:
                icon = QSystemTrayIcon.Warning if a.level == "critical" else QSystemTrayIcon.Information
                self.tray.showMessage(a.title, a.body, icon, 10_000)
        if self.pages.currentIndex() == 1:
            self.history_page.refresh_devices()

    @Slot(str)
    def on_failed(self, msg: str) -> None:
        self.status.setText("● Problem refreshing")
        self.status.setStyleSheet(f"color: {theme.AMBER};")
        self.status.setToolTip(msg)

    def _render(self) -> None:
        snap = self.snap
        now = time.time()
        shown = [m for m in snap.mice if self.s.show_unidentified_mice or m.info.compatibility.value != "Unknown"]
        sm = present.summary(shown, self.s)
        self.stat_connected.set(sm.connected)
        self.stat_powered.set(sm.battery_powered)
        self.stat_low.set(sm.low, theme.AMBER if sm.low else None)
        self.section.setText(sm.section)

        seen = set()
        for i, m in enumerate(shown):
            dev = m.info.device_id
            seen.add(dev)
            card = self.cards.get(dev)
            if card is None:
                card = self.cards[dev] = DeviceCard()
            card.show_view(present.card_view(m, self.s, now))
            if self.card_box.indexOf(card) != i:
                self.card_box.insertWidget(i, card)
            card.show()
        for dev in list(self.cards):
            if dev not in seen:
                card = self.cards.pop(dev)
                self.card_box.removeWidget(card)
                card.deleteLater()
        self.empty.setVisible(not shown)

        if snap.source_errors:
            self.status.setText("● Problem scanning")
            self.status.setStyleSheet(f"color: {theme.AMBER};")
            self.status.setToolTip("\n".join(snap.source_errors))
        else:
            self.status.setText("● Monitoring")
            self.status.setStyleSheet("")
            self.status.setToolTip("")
        self._tick()

    def _update_tray(self) -> None:
        if self.tray is None or self.snap is None:
            return
        low = self.snap.lowest()
        if low is None:
            self.tray.setIcon(icons.tray_icon(None, theme.TEXT))
        else:
            self.tray.setIcon(icons.tray_icon(low.reading.percent, present.level_colour(low.reading.percent, self.s)))
        self.tray.setToolTip(present.tray_text(self.snap.mice))

    def _tick(self) -> None:
        if self.mock:
            self.footer_right.setText("Simulated data")
        elif self.last_update is not None:
            self.footer_right.setText("Updated " + present.ago(time.time() - self.last_update))
        if self.snap is not None and self.isVisible():     # keep "x min ago" texts fresh
            now = time.time()
            for m in self.snap.mice:
                card = self.cards.get(m.info.device_id)
                if card is not None:
                    card.show_view(present.card_view(m, self.s, now))

    def _history_text(self, dev_id: str) -> str:
        if self.snap is None:
            return ""
        m = next((x for x in self.snap.mice if x.info.device_id == dev_id), None)
        if m is None:
            return "Not connected right now."
        v = present.card_view(m, self.s)
        return f"Now: {v.percent_text}  ·  Estimated remaining: {v.remaining}  ·  {v.subtitle}"

    def _on_settings_changed(self) -> None:
        if self.s.launch_at_startup != startup.is_enabled() and startup.supported():
            if not startup.set_enabled(self.s.launch_at_startup):
                self.s.launch_at_startup = startup.is_enabled()
        try:
            save_settings(self.s)
        except OSError:
            log.exception("saving settings")
        if not self.mock:
            self.timer.setInterval(self.s.refresh_interval * 1000)
        self.settings_changed.emit()
        if self.snap is not None:
            self._render()

    def _open_data_folder(self) -> None:
        folder = default_settings_path().parent
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def show_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event) -> None:
        if not self._quitting and self.s.close_to_tray and self.tray is not None:
            event.ignore()
            self.hide()
            if not self._told_about_tray:
                self.tray.showMessage("BatteryBar is still running",
                                      "It keeps watching your batteries from the tray. Right-click the icon to quit.",
                                      QSystemTrayIcon.Information, 6000)
                self._told_about_tray = True
            return
        self.quit_app()
        event.accept()

    def quit_app(self) -> None:
        self._quitting = True
        self.history.save()
        if self.tray is not None:
            self.tray.hide()
        QApplication.instance().quit()


# ---------------------------------------------------------------- startup helpers
def ask_razer_approval(settings, hid_mod) -> None:
    """Same rule as the console: never send Razer packets without the owner's OK."""
    if settings.razer_queries_approved is not None or hid_mod is None:
        return
    from batterybar.providers.razer import CATALOG, RAZER_VID
    from batterybar.providers.windows_hid import WindowsHidDiscovery
    try:
        found = [m for m in WindowsHidDiscovery(hid_mod).discover()
                 if m.info.vendor_id == RAZER_VID and m.info.product_id in CATALOG]
    except Exception:
        log.exception("approval scan")
        return
    if not found:
        return
    names = sorted({m.info.display_name for m in found})
    box = QMessageBox()
    box.setWindowTitle("BatteryBar")
    box.setWindowIcon(icons.app_qicon())
    box.setIconPixmap(icons.app_icon(56))
    box.setText("Read your Razer mouse batteries?")
    box.setInformativeText(
        "Found: " + ", ".join(names) + ".\n\n"
        "BatteryBar asks the mouse two read-only questions (battery level and charging state) using "
        "Razer's documented protocol. It never changes DPI, lighting, buttons, polling rate or firmware.\n\n"
        "You can change this later in Settings.")
    box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
    box.setDefaultButton(QMessageBox.Yes)
    settings.razer_queries_approved = box.exec() == QMessageBox.Yes
    save_settings(settings)


def write_diagnostics(settings, hid_mod, hid_err) -> None:
    """--diag for the windowed exe: write the console report to a file and open it."""
    from batterybar.cli import cmd_diag
    args = SimpleNamespace(mock=False, all=False, no_estimates=False, interval=settings.refresh_interval,
                           approve_razer=False, revoke_razer=False)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        cmd_diag(args, settings, hid_mod, hid_err)
    out = default_settings_path().with_name("diagnostics.txt")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(buf.getvalue(), encoding="utf-8")
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(out)))


def already_running() -> bool:
    """If another BatteryBar is open, ask it to show its window and return True."""
    sock = QLocalSocket()
    sock.connectToServer(INSTANCE_KEY)
    if sock.waitForConnected(300):
        sock.write(b"show")
        sock.waitForBytesWritten(300)
        sock.disconnectFromServer()
        return True
    return False


def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="BatteryBar")
    p.add_argument("--mock", action="store_true")
    p.add_argument("--minimized", action="store_true")
    p.add_argument("--diag", action="store_true")
    p.add_argument("--debug", action="store_true")
    p.add_argument("--demo", action="store_true", help=argparse.SUPPRESS)    # 3 simulated devices
    p.add_argument("--screenshot", help=argparse.SUPPRESS)          # dev: save the window to a PNG and exit
    p.add_argument("--tab", type=int, default=0, help=argparse.SUPPRESS)
    args = p.parse_args(argv)

    from batterybar.cli import load_hid, setup_logging
    setup_logging(args.debug)
    if sys.platform == "win32":
        try:      # own taskbar icon instead of python.exe's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("BatteryBar.App")
        except Exception:
            pass

    app = QApplication(sys.argv[:1])
    app.setApplicationName("BatteryBar")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(icons.app_qicon())
    app.setStyleSheet(theme.STYLE)

    settings, warn = load_settings()
    if warn:
        log.warning(warn)
    args.mock = args.mock or args.demo
    hid_mod, hid_err = (None, None) if args.mock else load_hid()

    if args.diag:
        write_diagnostics(settings, hid_mod, hid_err)
        return 0

    if not args.screenshot and already_running():
        return 0
    server = QLocalServer()
    QLocalServer.removeServer(INSTANCE_KEY)
    server.listen(INSTANCE_KEY)

    if startup.supported():
        settings.launch_at_startup = startup.is_enabled()
    if not args.mock and not args.screenshot:
        ask_razer_approval(settings, hid_mod)

    worker = Worker(settings, args.mock, hid_mod, demo=args.demo)
    thread = QThread()
    worker.moveToThread(thread)
    win = MainWindow(settings, args.mock, worker)
    if args.demo:
        from batterybar.providers.mock import DemoWorld
        now = time.time()
        for dev, pts in DemoWorld.sample_history(now).items():
            win.history._d[dev] = {"name": {"demo:viper": "Razer Viper V3 Pro SE",
                                            "demo:naga": "Razer Naga V2 HyperSpeed"}[dev],
                                   "kind": "mouse", "points": [list(p) for p in pts]}
    win.request_refresh.connect(worker.refresh)
    win.settings_changed.connect(worker.apply_settings)
    worker.snapshot.connect(win.on_snapshot)
    worker.failed.connect(win.on_failed)
    thread.started.connect(worker.setup)
    server.newConnection.connect(lambda: (server.nextPendingConnection(), win.show_window()))
    if hid_err and not args.mock:
        win.on_failed(f"Can't scan USB/Bluetooth devices: {hid_err}")

    def stop_thread():
        QTimer.singleShot(0, worker.shutdown)
        thread.quit()
        thread.wait(3000)
    app.aboutToQuit.connect(stop_thread)
    thread.start()

    if args.screenshot:
        win.tab_group.button(args.tab).click()
        win.show()

        def shoot():
            if args.tab == 1:
                win.history_page.refresh_devices()
            win.grab().save(args.screenshot)
            win.quit_app()
        QTimer.singleShot(4500, shoot)
    elif not args.minimized:
        win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
