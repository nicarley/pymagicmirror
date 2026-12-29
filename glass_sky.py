"""Sky illustrations for the mirror's moon and daylight cards."""
from functools import lru_cache
import math
import random
import re

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter,
    QPainterPath, QPen, QRadialGradient,
)


_PHASES = (
    "New Moon", "Waxing Crescent", "First Quarter", "Waxing Gibbous",
    "Full Moon", "Waning Gibbous", "Last Quarter", "Waning Crescent",
)


def _font(base, size, width, labels, weight=QFont.Weight.Normal):
    font = QFont(base)
    font.setWeight(weight)
    font.setPixelSize(max(1, round(size)))
    metrics = QFontMetricsF(font)
    longest = max(metrics.horizontalAdvance(label) for label in labels)
    if longest > width:
        font.setPixelSize(max(1, int(font.pixelSize() * width / longest)))
    return font


@lru_cache(maxsize=16)
def _lunar_disk(phase, pixels):
    """Draw in lunar radii and cache the textured disk, including the halo."""
    image = QImage(pixels, pixels, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    with QPainter(image) as p:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.translate(pixels / 2, pixels / 2)
        p.scale(pixels / 2.6, pixels / 2.6)
        halo = QRadialGradient(0, 0, 1.3)
        halo.setColorAt(.68, QColor(130, 198, 255, 55))
        halo.setColorAt(1, QColor(130, 198, 255, 0))
        p.setBrush(halo)
        p.drawEllipse(QPointF(), 1.3, 1.3)
        disk = QPainterPath()
        disk.addEllipse(QPointF(), 1, 1)
        p.setClipPath(disk)
        light = QRadialGradient(-.23, -.25, 1.36)
        light.setColorAt(0, QColor("#ffffff"))
        light.setColorAt(.63, QColor("#c7ddf2"))
        light.setColorAt(1, QColor("#6c89a9"))
        p.fillRect(QRectF(-1, -1, 2, 2), light)

        # Large volcanic plains and small crater rims. A fixed seed prevents
        # the texture drifting between phases or during a window resize.
        rng = random.Random(42)
        p.setBrush(QColor(59, 86, 122, 20))
        for cx, cy, r in ((-.38, -.39, .32), (-.67, .03, .24), (-.3, .12, .18),
                          (.2, -.4, .22), (.43, -.09, .19), (.77, -.22, .12)):
            for _ in range(45):
                x, y = cx + rng.uniform(-r, r), cy + rng.uniform(-r, r)
                p.drawEllipse(QPointF(x, y), r * .33, r * .37)
        for _ in range(240):
            x, y = rng.uniform(-1, 1), rng.uniform(-1, 1)
            r = .008 + rng.random() ** 4 * .052
            p.setBrush(QColor(249, 252, 255, 90))
            p.drawEllipse(QPointF(x, y + .4 * r), r, r)
            p.setBrush(QColor(36, 61, 95, 65))
            p.drawEllipse(QPointF(x, y), r, r)

        # The projected terminator is half an ellipse. Mirror the shadow,
        # keeping the positions of the surface features unchanged.
        if phase != 4:
            if phase > 4:
                p.scale(-1, 1)
            k = math.cos(phase * math.pi / 4)
            shadow = QPainterPath(QPointF(0, -1))
            shadow.cubicTo(.5523 * k, -1, k, -.5523, k, 0)
            shadow.cubicTo(k, .5523, .5523 * k, 1, 0, 1)
            shadow.lineTo(-1, 1)
            shadow.lineTo(-1, -1)
            shadow.closeSubpath()
            dark = QRadialGradient(-.28, -.24, 1.36)
            dark.setColorAt(0, QColor(28, 43, 69, 225))
            dark.setColorAt(1, QColor(5, 14, 30, 246))
            if phase == 0:
                p.fillRect(QRectF(-1, -1, 2, 2), dark)
            else:
                p.fillPath(shadow, dark)
    return image


def draw_moon(painter, rect, widget, font, color):
    phase = (widget.text or "").rstrip(" 🌑🌒🌓🌔🌕🌖🌗🌘")
    if phase not in _PHASES or rect.isEmpty():
        return False
    painter.save()
    try:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setClipRect(rect, Qt.ClipOperation.IntersectClip)
        w, h = rect.width(), rect.height()
        size = min(h, .35 * w)
        side = min(1024, max(1, round(size * painter.device().devicePixelRatioF())))
        disk = _lunar_disk(_PHASES.index(phase), side)
        painter.drawImage(QRectF(rect.right() - size, rect.center().y() - size / 2, size, size), disk)
        em = min(w / 17, h / 4.7)
        heading = "Moon phase"
        width = w - size
        muted = QColor(color)
        muted.setAlpha(185)
        for text, y, px, weight, ink in (
            (heading, -.88, 1, QFont.Weight.Medium, muted),
            (phase, .72, 1.32, QFont.Weight.DemiBold, color),
        ):
            painter.setFont(_font(font, em * px, width, [text], weight))
            painter.setPen(ink)
            line = QRectF(rect.x(), rect.center().y() + em * y - h / 2, width, h)
            painter.drawText(line, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)
    finally:
        painter.restore()
    return True


def draw_sunrise(painter, rect, widget, font, color):
    info = re.fullmatch(
        r"Sunrise / Sunset\nSunrise: (\d\d:\d\d [AP]M)\nSunset: (\d\d:\d\d [AP]M)\nDay: (\d+:\d\d:\d\d|N/A)",
        widget.text or "",
    )
    if not info or rect.isEmpty():
        return False
    sunrise, sunset, duration = info.groups()
    if duration != "N/A":
        hours, minutes, seconds = map(int, duration.split(":"))
        duration = f"{hours}h {minutes}m {seconds}s"
    painter.save()
    try:
        painter.setClipRect(rect, Qt.ClipOperation.IntersectClip)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(rect.topLeft())
        w, h = rect.width(), rect.height()
        em = min(w / 18, h / 5.4)
        gold = QColor("#ffcf68")
        base, peak = h * .42, h * .12
        arc = QPainterPath(QPointF(w / 6, base))
        arc.quadTo(w / 2, 2 * peak - base, w * 5 / 6, base)
        glow = QLinearGradient(0, peak, 0, base)
        glow.setColorAt(0, QColor(255, 187, 68, 75))
        glow.setColorAt(1, QColor(255, 187, 68, 0))
        painter.fillPath(arc, glow)
        painter.setPen(QPen(QColor(188, 220, 255, 70), max(1., .06 * em)))
        painter.drawLine(QPointF(0, base), QPointF(w, base))
        painter.setPen(QPen(gold, max(1., .09 * em)))
        painter.drawPath(arc)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gold)
        painter.drawEllipse(QPointF(w / 2, peak), .36 * em, .36 * em)
        for x in (w / 6, 5 * w / 6):
            painter.drawEllipse(QPointF(x, base), .16 * em, .16 * em)

        muted = QColor(color)
        muted.setAlpha(185)
        labels = ("Sunrise", "Daylight", "Sunset")
        values = (sunrise.lstrip("0"), duration, sunset.lstrip("0"))
        for row, strings in enumerate((labels, values)):
            weight = QFont.Weight.DemiBold if row else QFont.Weight.Normal
            painter.setFont(_font(font, em * (1.06 if row else .9), w * .318, strings, weight))
            for i, text in enumerate(strings):
                painter.setPen((gold if i == 1 else color) if row else muted)
                line = QRectF(i * w / 3, h * (.46 + .26 * row), w / 3, h * .28)
                painter.drawText(line, Qt.AlignmentFlag.AlignCenter, text)
    finally:
        painter.restore()
    return True
