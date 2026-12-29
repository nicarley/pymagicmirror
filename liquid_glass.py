"""Qt drawing for the mirror's Liquid Glass appearance. All sizes are logical pixels."""

import calendar
from datetime import datetime
from functools import lru_cache
import re

import pytz
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath,
    QPen, QRadialGradient, QTransform,
)

from glass_sky import draw_moon, draw_sunrise
from glass_weather import draw_weather
from widget_layout import wrapped_text_lines


CENTER = Qt.AlignmentFlag.AlignCenter
LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
DEFAULT_INK = QColor(224, 239, 255)


def _font(base, px, weight=QFont.Weight.Normal):
    face = QFont(base)
    face.setPixelSize(max(1, round(px)))
    face.setWeight(weight)
    return face


def _muted(color):
    ink = QColor(color)
    ink.setAlpha(185)
    return ink


def _gradient(a, b, stops):
    fill = QLinearGradient(a, b)
    for t, color in stops:
        fill.setColorAt(t, QColor(color))
    return fill


def panel_path(area):
    rect = QRectF(area).adjusted(1, 1, -1, -1)
    radius = min(46, rect.height() * .24, rect.width() * .14, 11 + rect.width() * .051)
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


def paint_panel(painter, area, config, backdrop=None, *, rim_only=False):
    """Use a dimmed sample of the actual backdrop, with opposing edge highlights."""
    path = panel_path(area)
    r = path.boundingRect()
    if not rim_only:
        painter.save()
        painter.setClipPath(path, Qt.ClipOperation.IntersectClip)
        if backdrop is not None:
            pixmap, viewport = backdrop
            sx = pixmap.width() / viewport.width()
            sy = pixmap.height() / viewport.height()
            source = QRectF(r.x() * sx, r.y() * sy, r.width() * sx, r.height() * sy)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(r, pixmap, source)
        painter.fillRect(r, QColor(5, 10, 18, 164 if backdrop else 142))
        sheen = _gradient(r.topLeft(), r.bottomRight(), [
            (0, "#292f527b"), (.42, "#14243e69"), (.77, "#0c21364e"), (1, "#212d4d72")])
        painter.fillRect(r, sheen)
        reflection = QRadialGradient(r.topLeft(), r.width() * .82)
        reflection.setColorAt(0, QColor(185, 218, 255, 22))
        reflection.setColorAt(1, QColor(147, 203, 255, 0))
        painter.fillRect(r, reflection)
        painter.restore()
    if not config.get("hide_widget_outlines"):
        edge = _gradient(r.topLeft(), r.bottomRight(), [
            (0, "#dfd9f3ff"), (.18, "#7782b4ea"), (.48, "#3b719acf"),
            (.72, "#2e8dadd3"), (.96, "#95afd7fe"), (1, "#baa4cdf6")])
        thickness = max(1., min(1.7, r.width() / 290, r.height() / 95))
        painter.strokePath(path, QPen(edge, thickness))


@lru_cache(maxsize=5)
def _clock_image(text, family, width, height, scale):
    """Cache the beveled glyphs across camera frames and ticker repaints."""
    image = QImage(max(1, round(width * scale)), max(1, round(height * scale)),
                   QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    face = _font(QFont(family), 200, QFont.Weight.DemiBold)
    face.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, -5)
    face.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    path = QPainterPath()
    digits, _, suffix = text.partition(" ")
    path.addText(0, 0, face, digits)
    if suffix:
        suffix_face = _font(face, 52, QFont.Weight.Medium)
        suffix_face.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0)
        path.addText(path.boundingRect().right() + 9, 0, suffix_face, suffix)
    bounds = path.boundingRect()
    if bounds.isEmpty():
        return image
    factor = max(.01, min((width - 6) / bounds.width(), (height - 6) / bounds.height()))
    transform = QTransform()
    transform.translate(width / 2, height / 2)
    transform.scale(factor, factor)
    transform.translate(-bounds.center().x(), -bounds.center().y())
    path = transform.map(path)
    r = path.boundingRect()
    fill = _gradient(r.topLeft(), r.bottomLeft(), [
        (0, "#cf7abbff"), (.14, "#da3669ad"), (.46, "#cf102644"),
        (.49, "#cf1c365d"), (.8, "#cf345d90"), (1, "#ce82bcff")])
    rim = _gradient(r.topLeft(), r.bottomRight(), [
        (0, "#e5fbff"), (.24, "#5793dd"), (.49, "#b8e2ff"),
        (.75, "#4579be"), (1, "#d4f7ff")])
    unit = r.height() / 140
    with QPainter(image) as p:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillPath(path, fill)
        p.save()
        p.setClipPath(path)
        # Successively narrower translucent strokes produce an inner bevel,
        # including on the inside edges of the counters in 0, 6, 8 and 9.
        for i in range(12, 0, -1):
            p.strokePath(path, QPen(QColor(121, 190, 255, 9), unit * i * 1.48))
            p.strokePath(path.translated(unit * 1.1, unit * 1.5),
                         QPen(QColor(170, 218, 255, 12), unit * i * .57))
        p.restore()
        p.strokePath(path, QPen(rim, max(.7, unit * 1.05)))
    return image


def _title(p, rect, text, font, color, size, weight, wrap=False):
    flags = CENTER | (Qt.TextFlag.TextWordWrap if wrap else Qt.TextFlag.TextSingleLine)
    # Keep the date and clock optically centred even when the day or digit count changes.
    while True:
        face = _font(font, size, weight)
        bounds = QFontMetricsF(face).boundingRect(rect, flags, text)
        if size <= 6 or (bounds.width() <= rect.width() and bounds.height() <= rect.height()):
            break
        size *= .92
    p.setFont(face)
    p.setPen(color)
    p.drawText(rect, flags, text)


def _month(p, r, widget, font, color):
    zone = widget.config.get("widget_settings", {}).get(widget.widget_name, {}).get("timezone")
    today = datetime.now(None if zone == "local" else pytz.timezone(zone or widget.config.get("timezone", "UTC"))).date()
    weeks = calendar.Calendar(calendar.SUNDAY).monthdayscalendar(today.year, today.month)
    w, h = r.width() / 7, r.height() / (len(weeks) + 2.4)
    em = min(w * .46, h * .61)
    p.setPen(color)
    p.setFont(_font(font, em * 1.18, QFont.Weight.DemiBold))
    p.drawText(QRectF(r.x(), r.y(), r.width(), h), LEFT, today.strftime("%B %Y"))
    p.setFont(_font(font, em * .76, QFont.Weight.DemiBold))
    p.setPen(_muted(color))
    for col, weekday in enumerate(("S", "M", "T", "W", "T", "F", "S")):
        p.drawText(QRectF(r.x() + col * w, r.y() + h * 1.3, w, h), CENTER, weekday)
    p.setFont(_font(font, em, QFont.Weight.Medium))
    for row, week in enumerate(weeks):
        for col, day in enumerate(week):
            if not day:
                continue
            cell = QRectF(r.x() + col * w, r.y() + (row + 2.4) * h, w, h)
            if day == today.day:
                radius = min(w, h) * .5
                p.setBrush(QColor("#81c4ff"))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(cell.center(), radius, radius)
                p.setPen(QColor("#051223"))
            else:
                p.setPen(_muted(color) if col in (0, 6) else color)
            p.drawText(cell, CENTER, str(day))


def _agenda(p, r, text, font, color):
    lines = text.removeprefix("Daily Agenda\n").splitlines()
    events = [re.fullmatch(r"(LIVE +)?(\w+ \d+/\d+)(?: (\d+:\d+ [AP]M))?(?:: |  )(.+)", line)
              for line in lines]
    if not events or len(events) > 5 or not all(events):
        return False
    height = r.height() / 6.25
    em = min(height * .51, r.width() / 16.5)
    p.setFont(_font(font, em * 1.12, QFont.Weight.DemiBold))
    p.setPen(color)
    p.drawText(QRectF(r.x(), r.y(), r.width(), height), LEFT, "Calendar")
    colors = ("#80b9ff", "#7fd7c8", "#f4c682", "#b9a5ff")
    for index, (live, day, time, title) in enumerate(e.groups() for e in events):
        y = r.y() + (index + 1.22) * height
        accent = QColor(colors[index % len(colors)])
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        p.drawRoundedRect(QRectF(r.x(), y + .18 * height, .18 * em, .64 * height), .1 * em, .1 * em)
        info = f"{day.split()[0]} {time.lstrip('0')}" if time else day
        if live:
            info = "Live · " + info
        meta = _font(font, em * .78, QFont.Weight.Medium)
        width = QFontMetricsF(meta).horizontalAdvance(info) + em * .65
        line = QRectF(r.x() + em * .68, y, r.width() - em * .68, height)
        p.setFont(meta)
        p.setPen(accent if live else _muted(color))
        p.drawText(line, RIGHT, info)
        p.setPen(color)
        p.setFont(_font(font, em * .94, QFont.Weight.Medium))
        p.drawText(line, LEFT, p.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight,
                                                         max(1, int(line.width() - width))))
    return True


def _rings(p, r, widget, font, color):
    stats = getattr(widget, "readings", ())
    if not stats:
        return False
    step = r.width() / len(stats)
    size = min(r.height() * .68, step * .76)
    for i, (label, value) in enumerate(stats):
        x = r.x() + (i + .5) * step
        circle = QRectF(x - size / 2, r.center().y() - size * .65, size, size)
        pen = QPen(QColor(136, 186, 235, 42), size * .087, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(circle)
        pen.setBrush(_gradient(circle.topLeft(), circle.bottomRight(), [(0, "#7ce5ff"), (1, "#518eff")]))
        p.setPen(pen)
        p.drawArc(circle, 90 * 16, -round(360 * 16 * value / 100))
        p.setFont(_font(font, size * .27, QFont.Weight.DemiBold))
        p.setPen(color)
        p.drawText(circle, CENTER, f"{value:.0f}%")
        p.setFont(_font(font, size * .235, QFont.Weight.Medium))
        p.setPen(_muted(color))
        p.drawText(circle.translated(0, size * .75), CENTER, label)
    return True


def _text_card(p, r, text, font, color, size, fixed):
    """Fit the usual multiline output, retaining headings, warnings and stale data."""
    lines = text.strip().splitlines()
    if not lines:
        return
    body = _font(font, size)
    head = _font(font, size, QFont.Weight.DemiBold)
    if fixed:
        metrics = QFontMetricsF(body)
        lines = wrapped_text_lines(text, metrics, r.width(), max(1, int(r.height() / metrics.lineSpacing())))
    else:
        metrics = QFontMetricsF(body)
        width = max(QFontMetricsF(head).horizontalAdvance(lines[0]),
                    max(metrics.horizontalAdvance(line) for line in lines))
        ratio = min(1., r.width() / max(1, width), r.height() / (len(lines) * max(1, metrics.height() * 1.15)))
        body = _font(font, size * ratio)
        head = _font(font, size * ratio, QFont.Weight.DemiBold)
    if not lines:
        return
    step = min(r.height() / len(lines), QFontMetricsF(body).height() * 1.15)
    y = r.y() if fixed else r.center().y() - step * len(lines) / 2
    for i, line in enumerate(lines):
        p.setFont(head if i == 0 and len(lines) > 1 else body)
        p.setPen(_muted(color) if line.startswith(("Offline ·", "Updated ", "Error: ")) else color)
        p.drawText(QRectF(r.x(), y + i * step, r.width(), step), LEFT, line)


def _pending_card(p, r, kind, widget, settings, font, color):
    """Keep the panel useful even before the first successful feed response."""
    labels = {"dailyagenda": "Calendar", "ical": "Calendar", "weatherforecast": "Weather",
              "sunrise": "Daylight", "sunrisesunset": "Daylight", "rss": "Headlines"}
    empty = widget.text in ("Daily Agenda\nNo events scheduled.", "No upcoming events.")
    failed = widget.last_error in {"fetch", "network", "ssl", "error", "no periods"}
    if widget.showing_cached or kind not in labels or (widget.text and not failed and not empty):
        return False
    label = labels[kind]
    status = "Update unavailable" if failed else "Updating…"
    if kind in ("ical", "dailyagenda"):
        _month(p, r.adjusted(0, 0, 0, -r.height() * .15), widget, font, color)
        status = "No upcoming events" if empty else ("Events unavailable" if failed else "Updating events…")
        p.setPen(_muted(color))
        p.setFont(_font(font, min(r.width() / 19, r.height() * .068)))
        p.drawText(r.adjusted(0, r.height() * .87, 0, 0), CENTER, status)
        return True
    if kind == "weatherforecast":
        label = settings.get("location") or label
        status = "Forecast unavailable" if failed else "Updating forecast…"
    elif kind == "rss":
        label = settings.get("title") or label
    size = min(r.width() / 18, r.height() / 3.7)
    _text_card(p, r, label + "\n" + status, font, color, size, False)
    return True


def draw_glass_widget(p, rect, widget, app, source):
    """Paint in the final arranged rectangle, also used for edit and web hit testing."""
    name = widget.widget_name
    kind = name.split("_")[0]
    config = app.config
    layout = config["widget_positions"][name]
    settings = config["widget_settings"].get(name, {})
    text = widget.text or ""
    area = QRectF(rect)
    color = QColor(*config["text_color"])
    font = QFont(config["font_family"])
    frame = layout.get("display_frame")
    starter = isinstance(frame, dict) and frame.get("glass_slot")
    zoom = config["text_scale_multiplier"] * (settings.get("font_scale", 1) if starter else 1)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    accent = QColor("#9eceff") if color == DEFAULT_INK else color
    if not text and kind in ("date", "time", "quotes"):
        return
    if kind == "time" and color == DEFAULT_INK and re.fullmatch(r"\d\d:\d\d( [AP]M)?", text):
        height = max(1, round(rect.height() * min(1., .87 * zoom)))
        width = min(rect.width(), height * 5)
        image = _clock_image(text, font.family(), width, height, p.device().devicePixelRatioF())
        p.drawImage(QPointF(area.center().x() - width / 2, area.center().y() - height / 2), image)
        return
    if kind in ("time", "date", "quotes"):
        if kind == "quotes":
            accent = QColor("#78baff") if color == DEFAULT_INK else color
        px = area.height() * .66
        if kind == "quotes":
            px = min(area.height() * .44, area.width() / 18)
        px *= zoom
        if getattr(app, "glass_backdrop", None):
            shadow = QColor(*config["text_shadow_color"])
            _title(p, area.translated(0, 1.5), text, font, shadow, px, QFont.Weight.DemiBold, kind == "quotes")
        _title(p, area, text, font, accent, px, QFont.Weight.DemiBold, kind == "quotes")
        return

    paint_panel(p, area, config, getattr(app, "glass_backdrop", None))
    pad = min(area.width() * .064, area.height() * .14, 38.)
    # Use some of the padding for larger type while keeping the panel aligned.
    content = area.adjusted(pad, pad, -pad, -pad)
    if zoom != 1:
        dx = max(-.48 * pad, content.width() * (1 - zoom) / 2)
        dy = max(-.48 * pad, content.height() * (1 - zoom) / 2)
        content.adjust(dx, dy, -dx, -dy)
    if kind == "rss":
        content.adjust(pad * .6, 0, -pad * .6, 0)
    if content.isEmpty():
        return
    if kind == "calendar":
        _month(p, content, widget, font, color)
        return
    if _pending_card(p, content, kind, widget, settings, font, color):
        return
    render = {"weatherforecast": draw_weather, "system": _rings, "moon": draw_moon,
              "sunrise": draw_sunrise, "sunrisesunset": draw_sunrise}.get(kind)
    if render and render(p, content, widget, font, color):
        return
    if kind in ("ical", "dailyagenda") and _agenda(p, content, text, font, color):
        return
    if kind == "rss" and text.count("• ") == 1 and not widget.showing_cached:
        title, _, story = text.partition("• ")
        h = content.height()
        px = min(h * .25, content.width() / 24)
        p.setPen(accent)
        p.setFont(_font(font, px * .78, QFont.Weight.DemiBold))
        title = p.fontMetrics().elidedText(title.strip() or "Headlines", Qt.TextElideMode.ElideRight, int(content.width()))
        p.drawText(QRectF(content.x(), content.y(), content.width(), h * .33), LEFT, title)
        p.setPen(color)
        p.setFont(_font(font, px, QFont.Weight.Medium))
        line = " ".join(story.split())
        flags = LEFT | Qt.TextFlag.TextWordWrap
        box = content.adjusted(0, h * .34, 0, 0)
        if p.boundingRect(box, flags, line).height() > box.height():
            line = p.fontMetrics().elidedText(line, Qt.TextElideMode.ElideRight, int(box.width()))
        p.drawText(box, flags, line)
        return
    if not text:
        text = "Updating…"
    px = widget.params["scale"] * 10 * settings.get("font_scale", 1) * config["text_scale_multiplier"]
    px = max(px, settings.get("minimum_text_size", 0)) * p.device().logicalDpiY() / 72
    if layout.get("fixed_size"):
        px *= min(area.width() / source.width(), area.height() / source.height())
    else:
        px = max(px, min(content.height() / 4.8, content.width() / 19))
    _text_card(p, content, text, font, color, px, layout.get("fixed_size"))
