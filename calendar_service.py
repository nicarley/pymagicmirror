"""iCalendar expansion independent of the UI, network, and system timezone."""
from datetime import date, datetime, timedelta, timezone
from dateutil.rrule import rrulestr
from dateutil.tz import gettz, datetime_exists
from icalendar import Calendar
import pytz

UTC = timezone.utc


def _localize(value, zone):
    return zone.localize(value) if hasattr(zone, "localize") else value.replace(tzinfo=zone)


def _instant(value, zone):
    if isinstance(value, datetime):
        return (_localize(value, zone) if value.tzinfo is None else value).astimezone(UTC)
    if isinstance(value, date):
        return _localize(datetime.combine(value, datetime.min.time()), zone).astimezone(UTC)
    raise ValueError("Missing or invalid calendar date")


def _date_key(value, zone):
    # DATE identifiers are calendar dates, never timezone-shifted instants.
    return value if not isinstance(value, datetime) else _instant(value, zone)


def _values(component, name):
    props = component.get(name, [])
    if not isinstance(props, list):
        props = [props]
    return [item.dt for prop in props for item in getattr(prop, "dts", [])]


def _end(component, start):
    if component.get("dtend"):
        return component["dtend"].dt
    if component.get("duration"):
        return start + component["duration"].dt
    # RFC 5545: no DTEND means one day for DATE, zero duration for DATE-TIME.
    return start + (timedelta(0) if isinstance(start, datetime) else timedelta(days=1))


def _recurrences(component, start, window_start, window_end, display_tz):
    is_date = not isinstance(start, datetime)
    end = _end(component, start)
    if _instant(end, display_tz) < _instant(start, display_tz):
        raise ValueError("Event ends before it starts")
    if is_date:
        duration = max(timedelta(days=1), end - start)
        rule_start = datetime.combine(start, datetime.min.time())
        lower = datetime.combine(window_start.astimezone(display_tz).date(), datetime.min.time()) - duration
        upper = datetime.combine(window_end.astimezone(display_tz).date() + timedelta(days=1), datetime.min.time())
    else:
        # Expand in the source timezone to keep 9 AM at 9 AM over DST.
        rule_start = start
        if start.tzinfo is None:
            rule_start = _localize(start, display_tz)
        zone_name = getattr(rule_start.tzinfo, "zone", None)
        if zone_name and gettz(zone_name):
            rule_start = rule_start.astimezone(gettz(zone_name))
        duration = max(timedelta(0), _instant(end, display_tz) - _instant(start, display_tz))
        lower, upper = window_start - duration, window_end
    values = [start]
    rule = component.get("rrule")
    if rule:
        rule_text = rule.to_ical().decode("utf-8")
        recurrence = rrulestr(rule_text, dtstart=rule_start, ignoretz=is_date)
        values.extend(value.date() if is_date else value
                      for value in recurrence.between(lower, upper, inc=True)
                      if is_date or datetime_exists(value))
    values.extend(_values(component, "rdate"))
    return values, duration


def parse_calendar(content, window_start, window_end, display_tz, now, feed):
    """Return events and a count of malformed entries; one bad event cannot hide others."""
    if b"BEGIN:VCALENDAR" not in content[:1000].upper():
        raise ValueError("This link returns a web page, not an iCalendar feed")
    calendar = Calendar.from_ical(content)
    masters, overrides, invalid = {}, {}, 0
    for component in calendar.walk("VEVENT"):
        uid = str(component.get("uid") or component.get("summary") or "untitled")
        try:
            recurrence = component.get("recurrence-id")
            if recurrence:
                overrides[(uid, _date_key(recurrence.dt, display_tz))] = component
            else:
                # Prefer the most recent revision if an export repeats a UID.
                previous = masters.get(uid)
                if previous is None or int(component.get("sequence", 0)) >= int(previous.get("sequence", 0)):
                    masters[uid] = component
        except (ValueError, TypeError, AttributeError):
            invalid += 1
    events, seen = [], set()
    name = feed.get("name") or str(calendar.get("x-wr-calname") or "Calendar")
    color = feed.get("color") or str(calendar.get("x-apple-calendar-color") or "#7dd3fc")

    def append_event(component, start, end, uid, recurrence_id=None, master=None):
        if str(component.get("status", "")).upper() == "CANCELLED":
            return
        is_all_day = not isinstance(start, datetime)
        begin, finish = _instant(start, display_tz), _instant(end, display_tz)
        if finish < begin:
            raise ValueError("Event ends before it starts")
        if begin >= window_end or (finish <= window_start if finish > begin else begin < window_start):
            return
        summary = str(component.get("summary", master.get("summary", "(No title)") if master else "(No title)"))
        location = str(component.get("location", master.get("location", "") if master else "")).strip()
        key = (uid, begin, summary, location)
        if key in seen:
            return
        seen.add(key)
        events.append({"uid": uid, "start": begin, "end": finish, "summary": summary,
                       "location": location, "is_all_day": is_all_day,
                       "is_ongoing": begin <= now < finish,
                       "is_multi_day": (end - start).days > 1 if is_all_day else begin.astimezone(display_tz).date() != finish.astimezone(display_tz).date(),
                       "source_url": feed["url"], "calendar_name": name, "calendar_color": color,
                       "status": str(component.get("status", "CONFIRMED")), "recurrence_id": recurrence_id})

    used_overrides = set()
    for uid, component in masters.items():
        try:
            if str(component.get("status", "")).upper() == "CANCELLED":
                continue
            start = component["dtstart"].dt
            occurrences, duration = _recurrences(component, start, window_start, window_end, display_tz)
            excluded = {_date_key(value, display_tz) for value in _values(component, "exdate")}
            for original in occurrences:
                # RDATE can encode an explicit period (start, end/duration).
                period_end = None
                if isinstance(original, tuple):
                    original, period_end = original
                    if isinstance(period_end, timedelta):
                        period_end = original + period_end
                key = (uid, _date_key(original, display_tz))
                override = overrides.get(key)
                if override is not None:
                    used_overrides.add(key)
                    if str(override.get("status", "")).upper() != "CANCELLED":
                        changed = override.get("dtstart")
                        effective = changed.dt if changed else original
                        append_event(override, effective, _end(override, effective), uid, key[1], component)
                elif key[1] not in excluded:
                    end = period_end or (original + duration if not isinstance(original, datetime) else (_instant(original, display_tz) + duration))
                    append_event(component, original, end, uid)
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
            invalid += 1
    # Moved instances can enter the window while their original date is outside it.
    for key, component in overrides.items():
        if str(masters.get(key[0], {}).get("status", "")).upper() == "CANCELLED":
            continue
        if key in used_overrides or str(component.get("status", "")).upper() == "CANCELLED":
            continue
        try:
            start = component["dtstart"].dt
            append_event(component, start, _end(component, start), key[0], key[1], masters.get(key[0]))
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
            invalid += 1
    events.sort(key=lambda event: event["start"])
    return events, invalid
