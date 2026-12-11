"""Icons drawn in code (no image files to ship or license)."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from batterybar.gui import theme


def _pix(size: int) -> tuple[QPixmap, QPainter]:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    return pm, p


def _battery(p: QPainter, rect: QRectF, colour: QColor, fill: Optional[float], bolt: bool) -> None:
    """Battery outline in rect; fill = 0..1 or None; optional lightning bolt."""
    w, h = rect.width(), rect.height()
    pen = QPen(colour, max(1.5, h * 0.12))
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    body = QRectF(rect.x(), rect.y(), w * 0.86, h)
    p.drawRoundedRect(body, h * 0.22, h * 0.22)
    nub = QRectF(rect.x() + w * 0.88, rect.y() + h * 0.3, w * 0.12, h * 0.4)
    p.setBrush(colour)
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(nub, 2, 2)
    if fill is not None and fill > 0:
        m = h * 0.22
        inner = QRectF(body.x() + m, body.y() + m, (body.width() - 2 * m) * min(1.0, fill), body.height() - 2 * m)
        p.drawRoundedRect(inner, 1.5, 1.5)
    if bolt:
        cx, cy = body.center().x(), body.center().y()
        s = h * 0.42
        path = QPainterPath(QPointF(cx + s * 0.15, cy - s))
        path.lineTo(cx - s * 0.45, cy + s * 0.12)
        path.lineTo(cx - s * 0.02, cy + s * 0.12)
        path.lineTo(cx - s * 0.15, cy + s)
        path.lineTo(cx + s * 0.45, cy - s * 0.12)
        path.lineTo(cx + s * 0.02, cy - s * 0.12)
        path.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(colour)
        p.drawPath(path)


def app_icon(size: int = 256) -> QPixmap:
    """Green battery-with-bolt on a dark green rounded square (the app/brand icon)."""
    pm, p = _pix(size)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(theme.BRAND_BG))
    p.drawRoundedRect(QRectF(0, 0, size, size), size * 0.22, size * 0.22)
    _battery(p, QRectF(size * 0.2, size * 0.36, size * 0.6, size * 0.28), QColor(theme.GREEN), None, True)
    p.end()
    return pm


def app_qicon() -> QIcon:
    icon = QIcon()
    for s in (16, 20, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(app_icon(s))
    return icon


def tray_icon(percent: Optional[int], level_colour: str) -> QIcon:
    """Battery showing the lowest device's level; plain outline when unknown."""
    icon = QIcon()
    for s in (16, 20, 24, 32, 48):
        pm, p = _pix(s)
        colour = QColor(level_colour if percent is not None else theme.TEXT)
        fill = None if percent is None else max(0.08, percent / 100)
        _battery(p, QRectF(s * 0.04, s * 0.27, s * 0.92, s * 0.46), colour, fill, False)
        p.end()
        icon.addPixmap(pm)
    return icon


def mouse_icon(size: int = 22, colour: str = theme.TEXT) -> QPixmap:
    pm, p = _pix(size)
    pen = QPen(QColor(colour), max(1.4, size * 0.08))
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    body = QRectF(size * 0.28, size * 0.1, size * 0.44, size * 0.8)
    p.drawRoundedRect(body, size * 0.22, size * 0.22)
    p.drawLine(QPointF(size * 0.5, size * 0.24), QPointF(size * 0.5, size * 0.38))
    p.end()
    return pm


def controller_icon(size: int = 22, colour: str = theme.TEXT) -> QPixmap:
    pm, p = _pix(size)
    pen = QPen(QColor(colour), max(1.4, size * 0.08))
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    path = QPainterPath()
    path.addRoundedRect(QRectF(size * 0.08, size * 0.28, size * 0.84, size * 0.46), size * 0.22, size * 0.22)
    p.drawPath(path)
    p.drawLine(QPointF(size * 0.25, size * 0.51), QPointF(size * 0.41, size * 0.51))
    p.drawLine(QPointF(size * 0.33, size * 0.43), QPointF(size * 0.33, size * 0.59))
    p.setBrush(QColor(colour))
    p.drawEllipse(QPointF(size * 0.66, size * 0.46), size * 0.035, size * 0.035)
    p.drawEllipse(QPointF(size * 0.74, size * 0.56), size * 0.035, size * 0.035)
    p.end()
    return pm
