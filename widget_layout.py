"""Arrange measured widget surfaces without changing saved layout preferences."""

import math
from functools import lru_cache
from PySide6.QtCore import QRect


WIDGET_GAP = 6  # Minimum space between widget surfaces, in display pixels.


@lru_cache(maxsize=8)
def glass_frames(width, height, news):
    """Responsive starter areas. An ordinary display frame replaces these on edit."""
    wide = width > height * 1.14
    span = min(width * .88, height * 1.42) if wide else min(width * .84, height * .69)
    gap = span * (.017 if wide else .024)
    left = (width - span) / 2
    areas = {}

    def place(slot, x, y, w, h):
        areas[slot] = QRect(round(x), round(y), round(x + w) - round(x), round(y + h) - round(y))

    def row(slots, y, h):
        w = (span + gap) / len(slots) - gap
        for index, slot in enumerate(slots):
            place(slot, left + index * (w + gap), height * y, w, height * h)

    def centered(slot, y, h, max_width):
        w = min(span, max_width * height)
        place(slot, (width - w) / 2, height * y, w, height * h)

    if wide:
        centered("date", .034, .05, .54)
        centered("time", .098, .184, .74)
        row(["quotes"], .685, .098)
        if news:
            row(["calendar", "weather", "moon"], .317, .35)
            tile = areas["moon"]
            h = (tile.height() - gap) / 2
            place("moon", tile.x(), tile.y(), tile.width(), h)
            place("sun", tile.x(), tile.y() + h + gap, tile.width(), h)
            w = (span - 2 * gap) / 3
            place("system", left, .804 * height, w, .14 * height)
            place("news", left + w + gap, .804 * height, span - w - gap, .14 * height)
        else:
            row(["calendar", "weather"], .317, .35)
            row(["system", "moon", "sun"], .804, .14)
    else:
        centered("date", .047, .035, .39)
        centered("time", .094, .125, .48)
        w = (span - gap) / 2
        y = height * .25
        h = min(height * .32, w * 1.36)
        place("calendar", left, y, w, h * .71 - gap)
        place("moon", left, y + h * .71, w, h * .29)
        place("weather", left + w + gap, y, w, h)
        bottom = height * (.765 if news else .813)
        row(["quotes"], (y + h + bottom) / (2 * height) - .043, .086)
        row(["system", "sun"], bottom / height, .088 if news else .105)
        if news:
            row(["news"], .853 + gap / height, .067)
    return areas


def layout_frame_signature(layout, settings):
    """Only deliberate geometry edits invalidate a saved area, not feed content."""
    return [layout.get(key, default) for key, default in (
        ("x", 0.5), ("y", 0.5), ("anchor", "nw"), ("width", 0.18),
        ("height", 0.08), ("fixed_size", False), ("fit_scale_x", 1.0),
        ("fit_scale_y", 1.0), ("page", "default"))] + [
        settings.get("font_scale", 1.0), settings.get("image_scale", 0.45),
        settings.get("style", "")]


def saved_widget_frame(layout, settings, width, height):
    frame = layout.get("display_frame")
    if not isinstance(frame, dict):
        return None
    if isinstance(frame.get("glass_slot"), str):
        # The template sizes its content inside the area, so adjusting text
        # alone must not drop the tile back to its legacy, measured bounds.
        if (width <= 0 or height <= 0 or frame.get("signature") !=
                layout_frame_signature(layout, {**settings, "font_scale": 1.0})):
            return None
        area = glass_frames(width, height, bool(frame.get("news"))).get(frame["glass_slot"])
        return QRect(area) if area is not None else None
    if frame.get("signature") != layout_frame_signature(layout, settings):
        return None
    try:
        x, y, w, h = [float(frame[key]) for key in ("x", "y", "width", "height")]
        if not all(math.isfinite(v) for v in (x, y, w, h)) or not (
                0 <= x < 1 and 0 <= y < 1 and 0 < w <= 1 and 0 < h <= 1
                and x + w <= 1.000001 and y + h <= 1.000001):
            return None
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    # Round edges consistently so adjacent regions remain adjacent at any size.
    left, top = round(x * width), round(y * height)
    return QRect(left, top, max(1, round((x + w) * width) - left),
                 max(1, round((y + h) * height) - top))


def arrange_widgets(bounds, width, height, *, locked=(), tickers=(), moving=None, gap=WIDGET_GAP):
    """Keep requested positions where possible, otherwise use the nearest free spot.

    Locked widgets get first choice, and the widget being edited gets last choice.
    Crowded layouts scale down to fit. Tickers always reserve full-width strips.
    """
    if not bounds or width <= 0 or height <= 0:
        return {}
    names = sorted(bounds, key=lambda name: (name == moving, name not in locked,
                                             name not in tickers))
    for attempt in range(42):
        factor = 0.9 ** attempt
        spacing = min(gap, max(0, (height - len(names)) // max(1, len(names))))
        placed = {}
        for name in names:
            source = bounds[name]
            scale = min(factor, width / max(1, source.width()), height / max(1, source.height()))
            if attempt == 41:
                spacing = 0
                scale = min(scale, (height // len(names)) / max(1, source.height()))
            w = width if name in tickers else max(1, math.floor(source.width() * scale))
            h = max(1, math.floor(source.height() * scale))
            x = max(0, min(source.x(), width - w))
            y = max(0, min(source.y(), height - h))
            xs, ys = {0, width - w, x}, {0, height - h, y}
            for rect in placed.values():
                xs.update((rect.x() - w - spacing, rect.right() + 1 + spacing))
                ys.update((rect.y() - h - spacing, rect.bottom() + 1 + spacing))
            candidates = sorted(((px, py) for px in xs for py in ys
                                 if 0 <= px <= width - w and 0 <= py <= height - h),
                                key=lambda p: ((p[0] - x) ** 2 + (p[1] - y) ** 2, p[1], p[0]))
            for px, py in candidates:
                candidate = QRect(px, py, w, h)
                if all(not candidate.intersects(rect.adjusted(-spacing, -spacing, spacing, spacing))
                       for rect in placed.values()):
                    placed[name] = candidate
                    break
            else:
                break
        if len(placed) == len(names):
            return placed
    # A display shorter than its widget count cannot show even one pixel each.
    return {name: QRect(0, index, width, 1) if index < height else QRect()
            for index, name in enumerate(names)}


def resize_widget_rect(start, delta, viewport, obstacles, *, minimum=0.5, maximum=3.0,
                       ticker=False, gap=WIDGET_GAP):
    """Resize from the bottom-right, keeping the opposite corner and neighbors fixed.

    Project pointer movement onto the widget diagonal so either axis can grow or
    shrink it. Constrain growth continuously rather than relocating the widget.
    """
    from PySide6.QtCore import QRectF

    w, h = max(1, start.width()), max(1, start.height())
    change = delta.y() / h if ticker else (delta.x() * w + delta.y() * h) / (w * w + h * h)
    requested = max(minimum, min(maximum, 1.0 + change))

    def rectangle(ratio):
        return QRectF(start.x(), start.y(), w if ticker else w * ratio, h * ratio)

    # Retain existing tighter gaps in very dense layouts, without forcing a jump
    # on mouse-down. Only growth needs a collision search; shrinking is safe.
    barriers = []
    for rect in obstacles:
        dx = max(rect.x() - (start.x() + w), start.x() - (rect.x() + rect.width()), 0)
        dy = max(rect.y() - (start.y() + h), start.y() - (rect.y() + rect.height()), 0)
        clearance = min(gap, max(dx, dy))
        barriers.append(QRectF(rect).adjusted(-clearance, -clearance, clearance, clearance))

    def fits(ratio):
        candidate = rectangle(ratio)
        return (QRectF(viewport).contains(candidate)
                and all(not candidate.intersects(rect) for rect in barriers))

    if requested > 1 and not fits(requested):
        low, high = 1.0, requested
        for _ in range(20):
            middle = (low + high) / 2
            if fits(middle):
                low = middle
            else:
                high = middle
        requested = low
    rect = rectangle(requested)
    return QRect(start.x(), start.y(), max(1, math.floor(rect.width())),
                 max(1, math.floor(rect.height()))), requested


def layout_fits(rects, viewport, gap=WIDGET_GAP):
    names = list(rects)
    return all(viewport.contains(rects[name]) and all(
        not rects[name].adjusted(-gap, -gap, gap, gap).intersects(rects[other])
        for other in names[index + 1:]) for index, name in enumerate(names))


def guided_move(start, delta, viewport, obstacles, *, snap=True, tolerance=6):
    """Move with edge/center guides; reject collisions without moving neighbors."""
    result, guides, blocked = guided_group_move({"widget": start}, delta, viewport, obstacles,
                                                 snap=snap, tolerance=tolerance)
    return result["widget"], guides, blocked


def guided_group_move(starts, delta, viewport, obstacles, *, snap=True, tolerance=6):
    """Translate a selection as one unit, checking each member against outsiders."""
    if not starts:
        return {}, [], False
    bounds = QRect(next(iter(starts.values())))
    for rect in starts.values():
        bounds = bounds.united(rect)
    candidate = bounds.translated(round(delta.x()), round(delta.y()))
    candidate.moveLeft(max(viewport.x(), min(candidate.x(), viewport.x() + viewport.width() - candidate.width())))
    candidate.moveTop(max(viewport.y(), min(candidate.y(), viewport.y() + viewport.height() - candidate.height())))
    guides = []
    if snap:
        for axis in ("x", "y"):
            origin = candidate.x() if axis == "x" else candidate.y()
            length = candidate.width() if axis == "x" else candidate.height()
            targets = []
            for rect in [viewport, *obstacles]:
                offset = rect.x() if axis == "x" else rect.y()
                extent = rect.width() if axis == "x" else rect.height()
                targets.extend((offset, offset + extent / 2, offset + extent))
            distance, target = min(((target - (origin + offset), target)
                                    for target in targets for offset in (0, length / 2, length)),
                                   key=lambda match: abs(match[0]))
            if abs(distance) <= tolerance:
                if axis == "x":
                    candidate.translate(round(distance), 0)
                else:
                    candidate.translate(0, round(distance))
                guides.append({"axis": axis, "value": target})
    dx, dy = candidate.x() - bounds.x(), candidate.y() - bounds.y()
    result = {name: rect.translated(dx, dy) for name, rect in starts.items()}
    # Empty space between selected widgets may contain an unselected widget.
    blocked = any(not viewport.contains(rect) or any(
        rect.intersects(obstacle.adjusted(-WIDGET_GAP, -WIDGET_GAP, WIDGET_GAP, WIDGET_GAP)) for obstacle in obstacles)
        for rect in result.values())
    return result, guides if not blocked else [], blocked


def arrange_selection(rects, names, operation, viewport):
    """Align or distribute a selection atomically; never overlap other widgets."""
    result = {name: QRect(rect) for name, rect in rects.items()}
    names = [name for name in names if name in result]
    spacing = operation in {"space_x", "space_y"}
    if len(names) < (3 if spacing else 2):
        raise ValueError("Select at least three widgets to space them, or two to align them.")
    horizontal = operation in {"left", "center", "right", "space_x"}
    get_start = (lambda r: r.x()) if horizontal else (lambda r: r.y())
    get_size = (lambda r: r.width()) if horizontal else (lambda r: r.height())
    names.sort(key=lambda name: get_start(result[name]))
    low = min(get_start(result[name]) for name in names)
    high = max(get_start(result[name]) + get_size(result[name]) for name in names)
    if spacing:
        gap = (high - low - sum(get_size(result[name]) for name in names)) / (len(names) - 1)
        if gap < 0:
            raise ValueError("There is not enough room to space these widgets.")
        cursor = low
    for name in names:
        rect = result[name]
        size = get_size(rect)
        if spacing:
            value = cursor
            cursor += size + gap
        elif operation in {"left", "top"}:
            value = low
        elif operation in {"right", "bottom"}:
            value = high - size
        elif operation in {"center", "middle"}:
            value = (low + high - size) / 2
        else:
            raise ValueError("Unknown arrangement")
        if horizontal:
            rect.moveLeft(round(value))
        else:
            rect.moveTop(round(value))
    if not layout_fits(result, viewport):
        raise ValueError("That arrangement would overlap another widget or leave the screen.")
    return result


def paginate_widgets(bounds, width, height, *, locked=(), tickers=(), gap=WIDGET_GAP):
    """Pack at natural size, using another page instead of shrinking the whole layout."""
    pages = []
    for name in sorted(bounds, key=lambda item: (item not in locked, item not in tickers)):
        source = bounds[name]
        scale = min(1, width / max(1, source.width()), height / max(1, source.height()))
        w = width if name in tickers else max(1, int(source.width() * scale))
        h = max(1, int(source.height() * scale))
        x, y = max(0, min(source.x(), width - w)), max(0, min(source.y(), height - h))
        for page in [*pages, {}]:
            xs, ys = {0, width - w, x}, {0, height - h, y}
            for rect in page.values():
                xs.update((rect.x() - w - gap, rect.x() + rect.width() + gap))
                ys.update((rect.y() - h - gap, rect.y() + rect.height() + gap))
            candidates = sorted(((px, py) for px in xs for py in ys
                                 if 0 <= px <= width - w and 0 <= py <= height - h),
                                key=lambda point: ((point[0]-x)**2 + (point[1]-y)**2, point[1], point[0]))
            candidate = next((QRect(px, py, w, h) for px, py in candidates
                              if all(not QRect(px, py, w, h).intersects(rect.adjusted(-gap, -gap, gap, gap))
                                     for rect in page.values())), None)
            if candidate is not None:
                if not page:
                    pages.append(page)
                page[name] = candidate
                break
    return pages


def wrapped_text_lines(text, metrics, width, max_lines):
    """Fit a fixed text card; signal overflow on its last visible line."""
    if max_lines < 1 or width < 1:
        return []
    from PySide6.QtCore import Qt
    lines = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split():
            candidate = (line + " " + word).strip()
            if line and metrics.horizontalAdvance(candidate) > width:
                lines.append(metrics.elidedText(line, Qt.TextElideMode.ElideRight, width))
                line = word
            else:
                line = candidate
        lines.append(metrics.elidedText(line, Qt.TextElideMode.ElideRight, width))
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = metrics.elidedText(lines[-1] + " …", Qt.TextElideMode.ElideRight, width)
    return lines


def resize_calendar_rect(start, delta, viewport, obstacles, *, gap=WIDGET_GAP):
    """Resize calendar width and height independently, without moving its neighbors."""
    from PySide6.QtCore import QRectF
    w, h = start.width(), start.height()
    wanted_w = max(min(140, w), min(viewport.width(), w + delta.x()))
    wanted_h = max(min(100, h), min(viewport.height(), h + delta.y()))
    barriers = []
    for rect in obstacles:
        dx = max(rect.x() - (start.x() + w), start.x() - (rect.x() + rect.width()), 0)
        dy = max(rect.y() - (start.y() + h), start.y() - (rect.y() + rect.height()), 0)
        clearance = min(gap, max(dx, dy))
        barriers.append(QRectF(rect).adjusted(-clearance, -clearance, clearance, clearance))
    def rectangle(amount):
        return QRectF(start.x(), start.y(), w + (wanted_w - w) * amount, h + (wanted_h - h) * amount)
    def fits(amount):
        candidate = rectangle(amount)
        return QRectF(viewport).contains(candidate) and all(not candidate.intersects(rect) for rect in barriers)
    amount, blocked = 1.0, not fits(1.0)
    if blocked:
        low, high = 0.0, 1.0
        for _ in range(24):
            middle = (low + high) / 2
            if fits(middle):low = middle
            else:high = middle
        amount = low
    result = rectangle(amount)
    return QRect(start.x(), start.y(), max(1, int(result.width() + 1e-6)), max(1, int(result.height() + 1e-6))), blocked
