"""Weather artwork for the mirror, drawn in the card's padded content area."""

from functools import lru_cache
import re

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPainterStateGuard, QPen,
)


@lru_cache(maxsize=16)
def _forecast(text):
    """Accept only complete WeatherForecastWidget reports. Keep status messages intact."""
    lines = text.splitlines()
    if len(lines) < 4 or not lines[0] or lines[2]:
        return None
    current = re.fullmatch(r"(?:(\S+) )?(-?\d{1,3}°)([FC]), (.+)", lines[1].strip())
    if not current:
        return None
    days = []
    for line in lines[3:]:
        day = re.fullmatch(r"([^:]+): +(?:(\S+) )?(-?\d{1,3})°/(-?\d{1,3})°([FC])", line)
        if not day or day[5] != current[3] or int(day[3]) > int(day[4]):
            return None
        days.append((day[1], day[2], int(day[3]), int(day[4])))
    return lines[0], current.groups(), days


def _symbol(painter, symbol, center, size):
    """Use resolution-independent paths so small symbols work without an emoji font."""
    if not symbol:
        return
    code = symbol.rstrip("\ufe0f")
    painter.save()
    painter.translate(center)
    painter.scale(size / 24, size / 24)
    painter.translate(-12, -12)
    painter.setPen(Qt.PenStyle.NoPen)
    if code in ("☀", "🌤", "⛅", "🌥", "🌦"):
        painter.save()
        if code != "☀":
            painter.translate(9, 9)
            painter.scale(.72, .72)
            painter.translate(-12, -12)
        glow = QLinearGradient(12, 5, 12, 18)
        glow.setColorAt(0, QColor("#fff4ae"))
        glow.setColorAt(1, QColor("#ffb347"))
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(12, 12), 6.1, 6.1)
        painter.translate(12, 12)
        painter.setPen(QPen(QColor("#ffcf68"), 1.65, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for _ in range(8):
            painter.drawLine(QPointF(0, 8.5), QPointF(0, 10.6))
            painter.rotate(45)
        painter.restore()
    if code in ("☁", "🌤", "⛅", "🌥", "🌧", "🌦", "⛈"):
        if code in ("🌧", "🌦", "⛈"):
            painter.translate(0, -3)
        elif code in ("🌤", "⛅", "🌥"):
            painter.translate(0, 3)
        cloud = QPainterPath(QPointF(6, 19))
        cloud.cubicTo(-.5, 19, -.5, 9.5, 6, 9.5)
        cloud.cubicTo(7.6, 2, 18.6, 3.2, 19, 11)
        cloud.cubicTo(24.5, 11, 24.5, 19, 18.5, 19)
        cloud.closeSubpath()
        mist = QLinearGradient(12, 5, 12, 20)
        mist.setColorAt(0, QColor("#f7fcff"))
        mist.setColorAt(1, QColor("#98bff0"))
        painter.fillPath(cloud, mist)
    painter.setPen(QPen(QColor("#83ccff"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    if code in ("🌧", "🌦"):
        for x in (8, 13, 18):
            painter.drawLine(QPointF(x, 21.5), QPointF(x - 1.5, 25))
    elif code == "⛈":
        bolt = QPainterPath(QPointF(13, 15))
        for x, y in ((8, 22), (12, 22), (10, 27), (17, 19), (13, 19)):
            bolt.lineTo(x, y)
        painter.fillPath(bolt, QColor("#ffce63"))
    elif code == "❄":
        painter.translate(12, 12)
        for _ in range(6):
            painter.drawLine(QPointF(0, 0), QPointF(0, 10))
            painter.drawLine(QPointF(-2.6, 8), QPointF(0, 5.5))
            painter.drawLine(QPointF(2.6, 8), QPointF(0, 5.5))
            painter.rotate(60)
    elif code in ("🌫", "💨"):
        for i in range(3):
            y = 7 + i * 5
            line = QPainterPath(QPointF(2 + i * 2, y))
            line.lineTo(16 if i != 1 else 20, y)
            if code == "💨" and i != 1:
                offset = -6 if i == 0 else 6
                line.cubicTo(22, y, 18, y + offset, 15, y + offset / 2)
            painter.drawPath(line)
    painter.restore()


def _set_font(painter, font, pixels, weight=QFont.Weight.Normal):
    face = QFont(font)
    face.setPixelSize(max(1, round(pixels)))
    face.setWeight(weight)
    painter.setFont(face)
    return QFontMetricsF(face)


def _current(painter, w, h, location, current, font, color, muted):
    symbol, degrees, unit, condition = current
    row = h / 3.8
    em = min(w / 12, row * (.58 if w > 2.4 * h else .51))

    def label(text, x, y, ink):
        painter.setPen(ink)
        painter.drawText(QRectF(x, y - row, w - x, row * 2),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)

    metrics = _set_font(painter, font, em * 1.07, QFont.Weight.DemiBold)
    label(metrics.elidedText(location, Qt.TextElideMode.ElideRight, w), 0, .38 * row, color)
    metrics = _set_font(painter, font, em * 3.2, QFont.Weight.Light)
    middle = 1.78 * row
    label(degrees, 0, middle, color)
    _set_font(painter, font, em * 1.25, QFont.Weight.Medium)
    label(unit, metrics.horizontalAdvance(degrees), middle - em * .5, muted)
    _symbol(painter, symbol, QPointF(w - em * 1.9, middle), em * 3.6)
    flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap
    bounds = QRectF(0, 2.62 * row, w, row * 1.06)
    metrics = _set_font(painter, font, em * .92)
    if metrics.horizontalAdvance(condition) > w:
        metrics = _set_font(painter, font, em * .78)
        if metrics.boundingRect(bounds, flags, condition).height() > bounds.height():
            condition = metrics.elidedText(condition, Qt.TextElideMode.ElideRight, w)
    painter.setPen(muted)
    painter.drawText(bounds, flags, condition)


def _outlook(painter, w, h, days, font, color, muted):
    row = h / len(days)
    em = min(w / 12, row * (.61 if w > 1.7 * h else .51))
    lowest = min(day[2] for day in days)
    highest = max(day[3] for day in days)
    start, end = .54 * w, .77 * w
    ramp = QLinearGradient(start, 0, end, 0)
    ramp.setColorAt(0, QColor("#669fff"))
    ramp.setColorAt(.55, QColor("#79d6ec"))
    ramp.setColorAt(1, QColor("#ffda81"))
    radius = em * .13
    scale = (end - start - 2 * radius) / max(1, highest - lowest)
    metrics = _set_font(painter, font, em * .94, QFont.Weight.Medium)
    right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
    for i, (day, icon, low, high) in enumerate(days):
        y = (i + .5) * row
        bounds = QRectF(0, i * row, w, row)
        painter.setPen(color)
        painter.drawText(bounds, Qt.AlignmentFlag.AlignVCenter,
                         metrics.elidedText(day, Qt.TextElideMode.ElideRight, .21 * w))
        painter.drawText(bounds, right, f"{high}°")
        _symbol(painter, icon, QPointF(.26 * w, y), em * 1.27)
        painter.setPen(muted)
        painter.drawText(QRectF(0, i * row, .49 * w, row), right, f"{low}°")
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(178, 210, 242, 39))
        painter.drawRoundedRect(QRectF(start, y - radius, end - start, 2 * radius), radius, radius)
        x = start + (low - lowest) * scale if highest != lowest else (start + end) / 2 - radius
        painter.setBrush(ramp)
        painter.drawRoundedRect(QRectF(x, y - radius, (high - low) * scale + 2 * radius, 2 * radius),
                                radius, radius)


def draw_weather(painter, rect, widget, font, color):
    """Paint the current period and a shared low/high temperature scale."""
    forecast = _forecast(widget.text or "")
    if not forecast or rect.isEmpty():
        return False
    location, current, days = forecast
    w, h = rect.width(), rect.height()
    wide = w > 1.8 * h and len(days) >= 3
    header = h if wide else h * 3.8 / (len(days) + 3.8)
    muted = QColor(color)
    muted.setAlphaF(color.alphaF() * .73)
    with QPainterStateGuard(painter):
        painter.setClipRect(rect, Qt.ClipOperation.IntersectClip)
        painter.translate(rect.topLeft())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        _current(painter, w * .42 if wide else w, header, location, current, font, color, muted)
        painter.setPen(QPen(QColor(180, 212, 244, 50), 1))
        if wide:
            painter.drawLine(QPointF(w * .46, 0), QPointF(w * .46, h))
            painter.translate(.5 * w, 0)
            _outlook(painter, w * .5, h, days, font, color, muted)
        else:
            painter.drawLine(QPointF(0, header), QPointF(w, header))
            painter.translate(0, header)
            _outlook(painter, w, h - header, days, font, color, muted)
    return True
