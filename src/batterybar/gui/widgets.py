"""Building blocks of the window."""

from __future__ import annotations

import time
from typing import Callable, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QSizePolicy, QSpinBox, QVBoxLayout, QWidget,
)

from batterybar.gui import icons, theme
from batterybar.gui.present import CardView


def label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    return lab


def card_frame() -> QFrame:
    f = QFrame()
    f.setObjectName("card")
    return f


class Toggle(QCheckBox):
    """Pill switch with a knob (a QCheckBox underneath, so it works with keyboard and screen readers)."""

    def __init__(self):
        super().__init__()
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(40, 22)

    def sizeHint(self):
        return self.minimumSize()

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        track = QColor(theme.GREEN if on else theme.TRACK)
        if not self.isEnabled():
            track.setAlpha(90)
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = r.height() - 6
        x = r.right() - d - 3 if on else r.left() + 3
        knob = QColor("#0f1115" if on else theme.MUTED)
        if not self.isEnabled():
            knob = QColor(theme.FAINT)
        p.setBrush(knob)
        p.drawEllipse(QRectF(x, r.top() + 3, d, d))


class StatCard(QFrame):
    def __init__(self, title: str):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(4)
        lay.addWidget(label(title, "statTitle"))
        self.value = label("—", "statValue")
        lay.addWidget(self.value)

    def set(self, n: int, colour: Optional[str] = None) -> None:
        self.value.setText(str(n))
        self.value.setStyleSheet(f"color: {colour};" if colour else "")


class LevelBar(QWidget):
    """Thin rounded progress bar; None = empty track."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(6)
        self._fill: Optional[int] = None
        self._colour = theme.GREEN

    def set(self, fill: Optional[int], colour: str) -> None:
        self._fill, self._colour = fill, colour
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        r = QRectF(self.rect())
        p.setBrush(QColor(theme.TRACK))
        p.drawRoundedRect(r, 3, 3)
        if self._fill:
            w = max(r.height(), r.width() * min(100, self._fill) / 100)
            p.setBrush(QColor(self._colour))
            p.drawRoundedRect(QRectF(r.x(), r.y(), w, r.height()), 3, 3)


class DeviceCard(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 12)
        outer.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(12)
        self.icon_box = QFrame()
        self.icon_box.setObjectName("iconBox")
        self.icon_box.setFixedSize(42, 42)
        ib = QVBoxLayout(self.icon_box)
        ib.setContentsMargins(0, 0, 0, 0)
        self.icon = QLabel()
        self.icon.setAlignment(Qt.AlignCenter)
        ib.addWidget(self.icon)
        top.addWidget(self.icon_box)

        names = QVBoxLayout()
        names.setSpacing(2)
        self.name = label("", "deviceName")
        self.sub = label("", "muted")
        names.addWidget(self.name)
        names.addWidget(self.sub)
        top.addLayout(names, 1)
        self.percent = label("", "percent")
        self.percent.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        top.addWidget(self.percent)
        outer.addLayout(top)

        self.bar = LevelBar()
        outer.addWidget(self.bar)

        bottom = QHBoxLayout()
        self.remaining = label("", "muted")
        self.status = label("", "muted")
        self.status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        bottom.addWidget(self.remaining, 1)
        bottom.addWidget(self.status)
        outer.addLayout(bottom)
        self._kind = None

    def show_view(self, v: CardView) -> None:
        if v.kind != self._kind:
            pm = icons.controller_icon(24) if v.kind == "controller" else icons.mouse_icon(24)
            self.icon.setPixmap(pm)
            self._kind = v.kind
        self.name.setText(v.name)
        self.sub.setText(v.subtitle)
        self.percent.setText(v.percent_text)
        self.percent.setStyleSheet(f"color: {v.percent_colour};")
        self.bar.set(v.bar_fill, v.bar_colour)
        self.remaining.setText(f"Estimated remaining: {v.remaining}")
        self.remaining.setToolTip(v.remaining_tip)
        self.status.setText(v.status)
        self.status.setStyleSheet(f"color: {v.status_colour};")
        self.setToolTip(v.tooltip)


class EmptyCard(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(8)
        lay.addWidget(label("No mice detected", "deviceName"))
        for line in (
            "Plug in a wired mouse, insert a wireless receiver, or wake your mouse by moving it.",
            "Some mice don't share their battery level with Windows at all.",
            "Run run.bat diag (or BatteryBar.exe --diag) to see what BatteryBar can see.",
        ):
            lay.addWidget(label("•  " + line, "muted", wrap=True))


def scroll(widget: QWidget) -> QScrollArea:
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QFrame.NoFrame)
    sa.setWidget(widget)
    return sa


# ---------------------------------------------------------------- History
class BatteryChart(QWidget):
    """Level over time. Line breaks over gaps; charging stretches drawn in blue."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(240)
        self._points: list[tuple[float, int, bool]] = []
        self._start = self._end = 0.0

    def set_data(self, points, start: float, end: float) -> None:
        self._points, self._start, self._end = list(points), start, end
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        left, right, top, bottom = 40, 12, 10, 26
        w, h = self.width() - left - right, self.height() - top - bottom
        small = QFont(self.font())
        small.setPointSizeF(max(7.5, small.pointSizeF() - 1.5))
        p.setFont(small)

        for lvl in (0, 25, 50, 75, 100):
            y = top + h * (1 - lvl / 100)
            p.setPen(QPen(QColor(theme.BORDER), 1))
            p.drawLine(QPointF(left, y), QPointF(left + w, y))
            p.setPen(QColor(theme.FAINT))
            p.drawText(QRectF(0, y - 8, left - 8, 16), Qt.AlignRight | Qt.AlignVCenter, f"{lvl}%")

        span = max(1.0, self._end - self._start)
        fmt = "%H:%M" if span <= 2 * 86400 else "%a"
        for i in range(5):
            t = self._start + span * i / 4
            x = left + w * i / 4
            p.drawText(QRectF(x - 40, top + h + 6, 80, 16), Qt.AlignCenter, time.strftime(fmt, time.localtime(t)))

        if not self._points:
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(left, top, w, h), Qt.AlignCenter, "No battery readings in this period yet")
            return

        def xy(t, lvl):
            return QPointF(left + w * (t - self._start) / span, top + h * (1 - lvl / 100))

        gap = max(30 * 60, span / 40)
        prev = None
        for t, lvl, charging in self._points:
            pt = xy(t, lvl)
            if prev is not None and t - prev[0] <= gap:
                colour = theme.BLUE if (charging or prev[2]) else theme.GREEN
                p.setPen(QPen(QColor(colour), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.drawLine(xy(prev[0], prev[1]), pt)
            prev = (t, lvl, charging)
        last = self._points[-1]
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.BLUE if last[2] else theme.GREEN))
        p.drawEllipse(xy(last[0], last[1]), 3.5, 3.5)


class HistoryPage(QWidget):
    def __init__(self, get_history, get_status_text: Callable[[str], str]):
        super().__init__()
        self._history = get_history
        self._status_text = get_status_text
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        row = QHBoxLayout()
        self.device = QComboBox()
        self.device.setMinimumWidth(260)
        self.device.currentIndexChanged.connect(self.redraw)
        row.addWidget(self.device)
        row.addStretch(1)
        self.ranges = QButtonGroup(self)
        for i, (text, secs) in enumerate((("24 hours", 86400), ("7 days", 7 * 86400))):
            b = QPushButton(text)
            b.setObjectName("range")
            b.setCheckable(True)
            b.setProperty("secs", secs)
            if i == 0:
                b.setChecked(True)
            self.ranges.addButton(b)
            row.addWidget(b)
        self.ranges.buttonClicked.connect(lambda _: self.redraw())
        lay.addLayout(row)

        box = card_frame()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(12, 12, 12, 10)
        self.chart = BatteryChart()
        bl.addWidget(self.chart)
        legend = QHBoxLayout()
        legend.addWidget(label(f'<span style="color:{theme.GREEN}">━━</span> On battery', "faint"))
        legend.addWidget(label(f'<span style="color:{theme.BLUE}">━━</span> Charging', "faint"))
        legend.addStretch(1)
        bl.addLayout(legend)
        lay.addWidget(box)

        self.info = label("", "muted", wrap=True)
        lay.addWidget(self.info)
        lay.addWidget(label("History is kept for 7 days on this PC only. Gaps are times when BatteryBar "
                            "wasn't running or the device wasn't answering.", "faint", wrap=True))
        lay.addStretch(1)

    def refresh_devices(self) -> None:
        current = self.device.currentData()
        devs = self._history().devices()
        self.device.blockSignals(True)
        self.device.clear()
        for dev_id, name in devs:
            self.device.addItem(name, dev_id)
        idx = self.device.findData(current)
        self.device.setCurrentIndex(idx if idx >= 0 else 0)
        self.device.blockSignals(False)
        self.redraw()

    def redraw(self) -> None:
        dev = self.device.currentData()
        secs = self.ranges.checkedButton().property("secs")
        now = time.time()
        pts = self._history().points(dev, now - secs) if dev else []
        self.chart.set_data(pts, now - secs, now)
        self.info.setText(self._status_text(dev) if dev else "No battery history yet. It builds up while BatteryBar runs.")


# ---------------------------------------------------------------- Settings
class SettingsPage(QWidget):
    changed = Signal()

    def __init__(self, settings, startup_supported: bool, open_data_folder: Callable[[], None], version: str):
        super().__init__()
        self.s = settings
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 4, 0)
        lay.setSpacing(14)

        def section(title: str) -> QGridLayout:
            lay.addWidget(label(title.upper(), "section"))
            box = card_frame()
            g = QGridLayout(box)
            g.setContentsMargins(16, 12, 16, 12)
            g.setHorizontalSpacing(16)
            g.setVerticalSpacing(12)
            g.setColumnStretch(0, 1)
            lay.addWidget(box)
            return g

        def row(g: QGridLayout, text: str, hint: str, widget: QWidget) -> None:
            r = g.rowCount()
            col = QVBoxLayout()
            col.setSpacing(1)
            col.addWidget(label(text))
            if hint:
                col.addWidget(label(hint, "faint", wrap=True))
            g.addLayout(col, r, 0)
            g.addWidget(widget, r, 1, Qt.AlignRight | Qt.AlignVCenter)

        def toggle(attr: str) -> QCheckBox:
            cb = Toggle()
            cb.setChecked(bool(getattr(self.s, attr)))
            cb.toggled.connect(lambda v, a=attr: self._set(a, bool(v)))
            return cb

        g = section("Monitoring")
        self.interval = QComboBox()
        for secs, text in ((30, "30 seconds"), (60, "1 minute"), (120, "2 minutes"), (300, "5 minutes")):
            self.interval.addItem(text, secs)
        self.interval.setCurrentIndex(max(0, self.interval.findData(self.s.refresh_interval)))
        self.interval.currentIndexChanged.connect(lambda _: self._set("refresh_interval", self.interval.currentData()))
        row(g, "Check batteries every", "Longer is gentler on wireless mice.", self.interval)
        row(g, "Show estimated time left", "Learned from how fast each battery drains.", toggle("estimates_enabled"))

        g = section("Alerts")
        row(g, "Low-battery notifications", "A Windows notification once per drop.", toggle("notifications_enabled"))
        self.low = QSpinBox()
        self.low.setRange(10, 50)
        self.low.setSuffix(" %")
        self.low.setValue(self.s.low_threshold)
        self.low.valueChanged.connect(lambda v: self._set("low_threshold", int(v)))
        row(g, "Low battery at", "", self.low)
        self.crit = QSpinBox()
        self.crit.setRange(5, 30)
        self.crit.setSuffix(" %")
        self.crit.setValue(self.s.critical_threshold)
        self.crit.valueChanged.connect(lambda v: self._set("critical_threshold", int(v)))
        row(g, "Critical battery at", "", self.crit)

        g = section("App")
        start = toggle("launch_at_startup")
        if not startup_supported:
            start.setEnabled(False)
            start.setToolTip("Available in the installed BatteryBar.exe.")
        row(g, "Launch when Windows starts", "Starts quietly in the system tray.", start)
        row(g, "Keep running in the tray when closed", "Closing the window doesn't stop monitoring.",
            toggle("close_to_tray"))

        g = section("Devices")
        razer = Toggle()
        razer.setChecked(bool(self.s.razer_queries_approved))
        razer.toggled.connect(lambda v: self._set("razer_queries_approved", bool(v)))
        row(g, "Read Razer batteries", "Sends Razer's read-only battery and charging queries. Never changes "
            "DPI, lighting, buttons or firmware.", razer)
        row(g, "One card per mouse", "Treat a mouse's cable, dongle and Bluetooth as one device. Turn off "
            "only if you use two identical mice at once.", toggle("merge_connection_modes"))

        g = section("About")
        open_btn = QPushButton("Open data folder")
        open_btn.setObjectName("small")
        open_btn.clicked.connect(open_data_folder)
        row(g, f"BatteryBar {version}", "Local only: no accounts, no internet. Settings, history and logs live "
            "in the data folder.", open_btn)
        lay.addStretch(1)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll(inner))

    def _set(self, attr: str, value) -> None:
        if attr == "critical_threshold" and value >= self.s.low_threshold:
            value = self.s.low_threshold - 5
            self.crit.blockSignals(True)
            self.crit.setValue(value)
            self.crit.blockSignals(False)
        if attr == "low_threshold" and value <= self.s.critical_threshold:
            self.s.critical_threshold = max(5, value - 5)
            self.crit.blockSignals(True)
            self.crit.setValue(self.s.critical_threshold)
            self.crit.blockSignals(False)
        setattr(self.s, attr, value)
        self.changed.emit()
