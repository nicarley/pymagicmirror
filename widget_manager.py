import time
import calendar
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from datetime import datetime, date, timedelta
import feedparser
from calendar_service import parse_calendar
from weather_radar import radar_source, RadarPlayer, download_radar
from liquid_glass import draw_glass_widget, paint_panel, panel_path
from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter
import pytz
import threading
import certifi
import os
import random
import socket
import textwrap
import math
from concurrent.futures import ThreadPoolExecutor

# Try to import psutil for system stats
try:
    import psutil
except ImportError:
    psutil = None

# shared network session with retries and a real UA
USER_AGENT = "MagicMirrorApp/2025.1013"
NWS_CACHE = {}

# Using the free, public ESPN APIs
SPORTS_API_URLS = {
    "nfl": "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard",
    "nba": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard",
    "mlb": "https://site.api.espn.com/apis/site/v2/sports/baseball/mlb/scoreboard",
    "nhl": "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard",
    "ncaaf": "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard",
    "ncaamb": "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard",
}

# ESPN rejects the shared MagicMirror User-Agent with HTTP 403. Keep the
# standard HTTP client identity for these public JSON endpoints.
SPORTS_REQUEST_HEADERS = {
    "User-Agent": requests.utils.default_user_agent(),
    "Accept": "application/json",
}

HISTORY_API_URL = "https://history.muffinlabs.com/date"
SUN_API_URL = "https://api.sunrise-sunset.org/json"
RAINVIEWER_API_URL = "https://api.rainviewer.com/public/weather-maps.json"
AFTERSHIP_API_BASE = "https://api.aftership.com/tracking/2024-07/trackings"

FMP_API_KEY = os.environ.get("FMP_API_KEY") 
FMP_BASE_URL = "https://financialmodelingprep.com/api/v3/quote/"

WEATHER_EMOJI_MAP = {
    "Sunny": "☀️",
    "Clear": "☀️",
    "Mostly Sunny": "🌤️",
    "Partly Cloudy": "⛅",
    "Mostly Cloudy": "🌥️",
    "Cloudy": "☁️",
    "Overcast": "☁️",
    "Rain": "🌧️",
    "Light Rain": "🌦️",
    "Showers": "🌧️",
    "Thunderstorm": "⛈️",
    "Snow": "❄️",
    "Fog": "🌫️",
    "Mist": "🌫️",
    "Haze": "🌫️",
    "Windy": "💨",
}

DEFAULT_QUOTES = [
    "Believe you can and you're halfway there.",
    "You look great today!",
    "Make it a great day.",
    "The best way to predict the future is to create it.",
    "Do something today that your future self will thank you for.",
    "Smile, it confuses people.",
    "You are enough.",
    "Carpe Diem.",
]

PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".gif"}
DEFAULT_REQUEST_TIMEOUT = 10


class TimeoutSession(requests.Session):
    def request(self, method, url, **kwargs):
        kwargs.setdefault("timeout", DEFAULT_REQUEST_TIMEOUT)
        return super().request(method, url, **kwargs)

def make_session():
    s = TimeoutSession()
    s.headers.update({"User-Agent": USER_AGENT})
    retries = Retry(
        total=3,
        backoff_factor=0.4,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retries)
    s.mount("http://", adapter)
    s.mount("https://", adapter)
    s.verify = certifi.where()
    return s

SESSION = make_session()

def widget_timezone_name(config, widget_name):
    settings = config.get("widget_settings", {}).get(widget_name, {})
    return settings.get("timezone") or config.get("timezone") or "US/Central"


def preview_calendar(config, widget_name):
    """Fetch draft calendar settings without changing the running display."""
    if widget_name.split("_")[0] not in {"ical", "dailyagenda", "commute"}:
        raise ValueError("Choose a calendar widget")
    feeds = collect_ical_feeds(config, widget_name)
    if not feeds:
        raise ValueError("Add a calendar URL first")
    zone = pytz.timezone(widget_timezone_name(config, widget_name))
    now = datetime.now(pytz.utc)
    issues = []
    events, failed = fetch_ical_events(feeds, now, now + timedelta(days=30), zone, issues=issues)
    lines = []
    for event in events[:8]:
        local = event["start"].astimezone(zone)
        when = local.strftime("%a %m/%d") if event["is_all_day"] else local.strftime("%a %m/%d %I:%M %p")
        lines.append(f"{when}{' · All day' if event['is_all_day'] else ''} — {event['summary']}")
    return {"timezone": str(zone), "events": lines, "warning": "; ".join(f"Calendar {item['calendar']}: {item['reason']}" for item in issues) if failed else ""}


def normalize_ical_feed_entries(entries):
    normalized = []
    for entry in entries or []:
        if isinstance(entry, str):
            url = entry.strip()
            if url:
                normalized.append({"url": url, "name": "", "color": ""})
            continue
        if not isinstance(entry, dict):
            continue
        url = str(entry.get("url", "")).strip()
        if not url:
            continue
        name = str(entry.get("name", "")).strip()
        color = str(entry.get("color", "")).strip()
        if color.lower() == "default":
            color = ""
        normalized.append({"url": url, "name": name, "color": color})
    return normalized


def collect_ical_feeds(config, widget_name):
    widget_settings = config.get("widget_settings", {}).get(widget_name, {})
    feeds = normalize_ical_feed_entries(widget_settings.get("feeds"))
    if not feeds:
        feeds = normalize_ical_feed_entries(widget_settings.get("urls"))
    if feeds:
        return feeds

    # Fallback: reuse feeds from any configured iCal widgets.
    fallback_feeds = []
    for key, settings in config.get("widget_settings", {}).items():
        if key.split("_")[0] != "ical":
            continue
        fallback_feeds.extend(
            normalize_ical_feed_entries(settings.get("feeds")) or
            normalize_ical_feed_entries(settings.get("urls"))
        )
    return fallback_feeds


def collect_ical_urls(config, widget_name):
    return [feed["url"] for feed in collect_ical_feeds(config, widget_name)]

def fetch_ical_events(feed_entries, window_start=None, window_end=None, display_tz=pytz.utc,
                      feed_cache=None, issues=None):
    """Refresh feeds independently; retain a failed feed without freezing healthy ones."""
    now = datetime.now(pytz.utc)
    window_start = window_start or now
    window_end = window_end or window_start + timedelta(days=180)
    events, failures = [], []
    seen = set()
    for index, feed in enumerate(normalize_ical_feed_entries(feed_entries)):
        url = feed["url"]
        cached = False
        try:
            response = SESSION.get(url.replace("webcal://", "https://", 1), timeout=10)
            response.raise_for_status()
            content = response.content
            parsed, invalid = parse_calendar(content, window_start, window_end, display_tz, now, feed)
            if invalid:
                failures.append({"calendar": index + 1, "name": feed.get("name", ""), "reason": "Some invalid events were skipped", "cached": False})
            elif feed_cache is not None:
                feed_cache[url] = {"content": content, "updated": now}
        except Exception:
            previous = feed_cache.get(url) if feed_cache is not None else None
            parsed = []
            if previous:
                try:
                    parsed, _ = parse_calendar(previous["content"], window_start, window_end, display_tz, now, feed)
                    cached = True
                except Exception:
                    pass
            failures.append({"calendar": index + 1, "name": feed.get("name", ""),
                             "reason": "Unavailable or not an iCalendar link", "cached": cached})
        for event in parsed:
            key = (event["uid"], event["start"], event["summary"], event["location"])
            if key not in seen:
                seen.add(key)
                event["cached"] = cached
                events.append(event)
    if issues is not None:
        issues.extend(failures)
    events.sort(key=lambda event: event["start"])
    return events, bool(failures)

def get_nws_forecast_url(location):
    if location in NWS_CACHE and (time.time() - NWS_CACHE[location]["time"]) < 3600:
        return NWS_CACHE[location]["url"]
    try:
        geo_res = SESSION.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": location, "format": "json", "limit": 1},
            headers={"Referer": "https://magicmirror.local"},
            timeout=10,
        )
        geo_res.raise_for_status()
        geo_data = geo_res.json()
        if not geo_data:
            return None
        lat, lon = geo_data[0]["lat"], geo_data[0]["lon"]

        points_res = SESSION.get(
            f"https://api.weather.gov/points/{lat},{lon}",
            headers={"Accept": "application/geo+json"},
            timeout=10,
        )
        points_res.raise_for_status()
        points_data = points_res.json()
        forecast_url = points_data.get("properties", {}).get("forecast")
        if forecast_url:
            NWS_CACHE[location] = {"url": forecast_url, "time": time.time()}
            return forecast_url
    except Exception as e:
        print(f"NWS Helper Error: {e}")
    return None

class BaseWidget:
    def __init__(self, config, widget_name):
        self.config = config
        self.widget_name = widget_name
        self.text = ""
        self.params = self.get_draw_params()
        self.update_timer = None
        self.last_error = ""
        self.last_good_text = None
        self.calendar_cache = {}
        self.calendar_warning = ""
        self.showing_cached = False
        self.last_updated = None
        self.last_refresh_started = None
        self.refresh_failures = 0
        self.refresh_in_progress = False
        self.ticker_scroll_x = 0
        self.last_ticker_step_time = None
        self._cache_identity = self.cache_identity()

    def cache_identity(self):
        settings = dict(self.config.get("widget_settings", {}).get(self.widget_name, {}))
        for key in ("font_scale", "ticker_speed"):
            settings.pop(key, None)
        return repr((settings, self.config.get("timezone"),
                     collect_ical_feeds(self.config, self.widget_name) if self.widget_name.split("_")[0] in {"ical", "commute", "dailyagenda"} else None))

    def get_position(self, win_width, win_height):
        pos_data = self.config["widget_positions"].get(self.widget_name)
        if not pos_data:
            return 0, 0, "nw"
        x = int(pos_data["x"] * win_width)
        y = int(pos_data["y"] * win_height)
        return x, y, pos_data.get("anchor", "nw")

    def _update_text(self):
        pass

    def _decorate_text(self, core_text):
        if self.showing_cached:
            return f"{core_text}\n\n{self.freshness_text()}"
        if self.calendar_warning:
            return f"{core_text}\n\n{self.calendar_warning}"
        if self.last_error:
            return f"{core_text}\n\nError: {self.last_error}"
        return core_text

    def set_text(self, new_text, app):
        widget_settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
        is_ticker = widget_settings.get("style") == "Ticker"
        
        if not self.last_error:
            self.last_good_text = new_text
        decorated_text = self._decorate_text(new_text)

        if is_ticker:
            new_ticker_text = "   |   ".join(decorated_text.split("\n")).strip()
            if app and hasattr(app, "queue_widget_instance_text_update"):
                app.queue_widget_instance_text_update(self, new_ticker_text, True)
            elif app and hasattr(app, "queue_widget_text_update"):
                app.queue_widget_text_update(self.widget_name, new_ticker_text, True)
            else:
                if self.text != new_ticker_text:
                    self.ticker_scroll_x = 0.0
                    self.last_ticker_step_time = None
                    self.ticker_initialized = False
                self.text = new_ticker_text
        else:
            if app and hasattr(app, "queue_widget_instance_text_update"):
                app.queue_widget_instance_text_update(self, decorated_text, False)
            elif app and hasattr(app, "queue_widget_text_update"):
                app.queue_widget_text_update(self.widget_name, decorated_text, False)
            else:
                self.text = decorated_text

        if app and not hasattr(app, "queue_widget_text_update") and not hasattr(app, "queue_widget_instance_text_update") and hasattr(app, 'central_widget') and app.central_widget:
            app.central_widget.update()

    def set_error(self, err, app, prefix):
        self.last_error = err
        self.refresh_failures += 1
        configuration_error = err in {"no urls", "api_key", "config", "unknown timezone", "flight", "tracking", "nws location"}
        self.showing_cached = self.last_good_text is not None and not configuration_error
        self.set_text(self.last_good_text if self.showing_cached else prefix, app)

    def fetch_calendar(self, feeds, window_start=None, window_end=None, display_tz=pytz.utc):
        issues = []
        events, failed = fetch_ical_events(feeds, window_start, window_end, display_tz,
                                           feed_cache=self.calendar_cache, issues=issues)
        self.calendar_warning = "; ".join(
            f"Calendar {item['calendar']}: {'using saved events' if item['cached'] else item['reason']}" for item in issues)
        if failed and not self.calendar_warning:
            self.calendar_warning = "Some calendars could not be updated."
        return events, failed

    def freshness_text(self):
        if not self.last_updated:
            return "Waiting for first update"
        zone_name = widget_timezone_name(self.config, self.widget_name)
        stamp = self.last_updated.astimezone(None if zone_name == "local" else pytz.timezone(zone_name))
        return f"{'Offline · ' if self.showing_cached else ''}Updated {stamp.strftime('%b %d %I:%M %p')}"

    def refresh_now(self, app):
        # Manual refresh shares the worker guard and never adds another timer.
        if hasattr(self, "_update_text_worker"):
            return self.run_worker_update(app)
        self.update_local_text(app)
        return True

    def update_local_text(self, app):
        # A still background and a page without tickers have no frame timer.
        previous = self.text
        self._update_text()
        if self.text != previous and getattr(app, "central_widget", None):
            app.central_widget.update()

    def mark_updated(self):
        self.showing_cached = False
        self.last_updated = datetime.now(pytz.utc)
        self.last_refresh_started = self.last_updated
        self.last_error = ""

    def begin_refresh(self):
        self.last_refresh_started = datetime.now()

    def run_worker_update(self, app):
        if self.refresh_in_progress:
            return False
        identity = self.cache_identity()
        if identity != self._cache_identity:
            self.last_good_text = None
            self.calendar_cache = {}
            self.calendar_warning = ""
            self.last_updated = None
            self.showing_cached = False
            if hasattr(self, "month_calendar_data"):
                self.month_calendar_data = None
            self._cache_identity = identity
        self.refresh_in_progress = True
        self.begin_refresh()

        def worker():
            try:
                self._update_text_worker(app)
            finally:
                self.refresh_in_progress = False

        executor = getattr(app, "_widget_executor", None)
        if executor is not None:
            executor.submit(worker)
        else:
            thread = threading.Thread(target=worker, daemon=True)
            thread.start()
        return True

    def get_diagnostics(self):
        return {
            "last_updated": self.last_updated,
            "last_error": self.last_error,
            "refresh_failures": self.refresh_failures,
        }

    def update(self, app):
        self._update_text()
        refresh_interval_ms = self.get_refresh_interval()
        self.update_timer = app.after(refresh_interval_ms, lambda: self.update(app))

    def get_refresh_interval(self):
        return self.config.get("feed_refresh_interval_ms", 3600000)

    def draw(self, painter, app):
        if not hasattr(app, 'central_widget') or not app.central_widget:
            return
        win_width = app.central_widget.width()
        win_height = app.central_widget.height()
        x, y, anchor = self.get_position(win_width, win_height)
        scale_multiplier = self.config.get("text_scale_multiplier", 1.0)
        final_scale = self.params["scale"] * scale_multiplier
        app.draw_text(
            painter,
            self.text,
            (x, y),
            final_scale,
            thickness=self.params["thick"],
            anchor=anchor,
            widget_name=self.widget_name
        )

    def get_draw_params(self):
        widget_type = self.widget_name.split("_")[0]
        all_params = {
            "time": {"scale": 3, "thick": 3},
            "date": {"scale": 1.2, "thick": 2},
            "calendar": {"scale": 0.8, "thick": 1},
            "ical": {"scale": 0.8, "thick": 1},
            "rss": {"scale": 0.8, "thick": 1},
            "weatherforecast": {"scale": 0.9, "thick": 1},
            "worldclock": {"scale": 1.5, "thick": 2},
            "sports": {"scale": 0.9, "thick": 1},
            "stock": {"scale": 0.9, "thick": 1},
            "history": {"scale": 0.8, "thick": 1},
            "countdown": {"scale": 1.5, "thick": 2},
            "quotes": {"scale": 1.0, "thick": 1},
            "system": {"scale": 0.8, "thick": 1},
            "ip": {"scale": 0.8, "thick": 1},
            "moon": {"scale": 0.9, "thick": 1},
            "commute": {"scale": 0.9, "thick": 1},
            "dailyagenda": {"scale": 0.9, "thick": 1},
            "photomemories": {"scale": 0.9, "thick": 1},
            "flightboard": {"scale": 0.9, "thick": 1},
            "energyprice": {"scale": 1.0, "thick": 1},
            "package": {"scale": 0.9, "thick": 1},
            "sunrise": {"scale": 1.0, "thick": 1},
            "sunrisesunset": {"scale": 1.0, "thick": 1},
            "astronomy": {"scale": 0.9, "thick": 1},
        }
        return all_params.get(widget_type, {"scale": 1, "thick": 2})

class TimeWidget(BaseWidget):
    def _update_text(self):
        widget_settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
        time_format = widget_settings.get("format", "24h")
        self.mark_updated()
        self.text = self._decorate_text(datetime.now(pytz.timezone(widget_timezone_name(self.config, self.widget_name))).strftime("%I:%M %p" if time_format == "12h" else "%H:%M"))
    def update(self, app):
        self.update_local_text(app)
        self.update_timer = app.after(1000, lambda: self.update(app))

class DateWidget(BaseWidget):
    def _update_text(self):
        widget_settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
        date_format = widget_settings.get("format", "%A, %B %d, %Y")
        self.mark_updated()
        self.text = self._decorate_text(datetime.now(pytz.timezone(widget_timezone_name(self.config, self.widget_name))).strftime(date_format))
    def update(self, app):
        self.update_local_text(app)
        self.update_timer = app.after(1000, lambda: self.update(app))

class WorldClockWidget(BaseWidget):
    def _update_text(self):
        widget_settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
        timezone_str = widget_timezone_name(self.config, self.widget_name)
        display_name = widget_settings.get("display_name", timezone_str.split("/")[-1].replace("_", " "))
        try:
            tz = pytz.timezone(timezone_str)
            now = datetime.now(tz)
            self.mark_updated()
            self.text = self._decorate_text(f"{display_name}\n{now.strftime('%I:%M %p')}")
        except pytz.exceptions.UnknownTimeZoneError:
            self.set_error("unknown timezone", None, f"Unknown Zone:\n{timezone_str}")
        except Exception as e:
            print(f"WorldClock update error: {e}")
            self.set_error("clock error", None, "Clock Error")
    def update(self, app):
        self.update_local_text(app)
        self.update_timer = app.after(1000, lambda: self.update(app))

class WeatherForecastWidget(BaseWidget):
    @staticmethod
    def _get_emoji(desc):
        for key, emoji in WEATHER_EMOJI_MAP.items():
            if key.lower() in desc.lower():
                return emoji
        return ""

    def _update_text_worker(self, app):
        try:
            widget_settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
            location = widget_settings.get("location") or "Salem, IL"
            style = widget_settings.get("style", "Normal")

            forecast_url = get_nws_forecast_url(location)
            if not forecast_url:
                self.set_error("nws location", app, f"Invalid NWS Location:\n{location}")
                return

            resp = SESSION.get(forecast_url, headers={"Accept": "application/geo+json"}, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            periods = data.get("properties", {}).get("periods", [])
            if not periods:
                self.set_error("no periods", app, f"No forecast data for {location}")
                return

            if style == "Ticker":
                ticker_items = []
                for p in periods[:5]:
                    emoji = self._get_emoji(p['shortForecast'])
                    ticker_items.append(f"{p['name']}: {emoji} {p['shortForecast']}, {p['temperature']}°{p['temperatureUnit']}")
                self.mark_updated()
                self.set_text("\n".join(ticker_items), app)
                return

            current_forecast = periods[0]
            curr_emoji = self._get_emoji(current_forecast['shortForecast'])
            current_line = f"{location}\n{curr_emoji} {current_forecast['temperature']}°{current_forecast['temperatureUnit']}, {current_forecast['shortForecast']}"

            central_tz = pytz.timezone(widget_timezone_name(self.config, self.widget_name))
            daily = {}
            for p in periods:
                dt = datetime.fromisoformat(p["startTime"])
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=pytz.utc)
                local = dt.astimezone(central_tz)
                key = local.strftime("%Y-%m-%d")
                if key not in daily:
                    daily[key] = {"high": -999, "low": 999, "desc": ""}
                t = p["temperature"]
                daily[key]["high"] = max(daily[key]["high"], t)
                daily[key]["low"] = min(daily[key]["low"], t)
                if p.get("isDaytime", False) or not daily[key]["desc"]:
                    daily[key]["desc"] = p["shortForecast"]

            lines = []
            for day_str in sorted(daily.keys())[:5]:
                v = daily[day_str]
                day_short = datetime.strptime(day_str, "%Y-%m-%d").strftime("%a")
                emoji = self._get_emoji(v['desc'])
                lines.append(f"{day_short}: {emoji} {v['low']}°/{v['high']}°F")

            self.mark_updated()
            self.set_text(f"{current_line}\n\n" + "\n".join(lines), app)

        except requests.exceptions.SSLError as e:
            print(f"Weather SSL error: {e}")
            self.set_error("ssl", app, "Weather  SSL")
        except requests.exceptions.RequestException as e:
            print(f"Weather request error: {e}")
            self.set_error("network", app, "Weather  No Connection")
        except Exception as e:
            print(f"WeatherForecast update error: {e}")
            self.set_error("error", app, "Weather  Error")

    def update(self, app):
        self.run_worker_update(app)
        self.update_timer = app.after(self.get_refresh_interval(), lambda: self.update(app))

class CalendarWidget(BaseWidget):
    def _update_text(self):
        now = datetime.now(pytz.timezone(widget_timezone_name(self.config, self.widget_name)))
        cal = calendar.TextCalendar(calendar.SUNDAY)
        cal_str = cal.formatmonth(now.year, now.month)
        
        # The user wants to remove the day of the week from the header.
        # formatmonth returns "Month Year" as the first line, which is what we want.
        # So we just use cal_str directly.
        self.text = self._decorate_text(cal_str)
        self.mark_updated()

    def update(self, app):
        self.update_local_text(app)
        self.update_timer = app.after(3600000, lambda: self.update(app)) # Update every hour

class ICalWidget(BaseWidget):
    def _update_text_worker(self, app):
        try:
            widget_settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
            ical_feeds = collect_ical_feeds(self.config, self.widget_name)
            display_tz_str = widget_timezone_name(self.config, self.widget_name)
            style = widget_settings.get("style", "Agenda")
            try:
                display_tz = pytz.timezone(display_tz_str)
            except pytz.exceptions.UnknownTimeZoneError:
                display_tz = pytz.utc

            if not ical_feeds:
                self.set_error("no urls", app, "Set iCal URLs in widget settings")
                return

            if style == "Month Calendar":
                today = datetime.now(display_tz).date()
                month_start = display_tz.localize(datetime(today.year, today.month, 1))
                next_month_date = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
                next_month = display_tz.localize(datetime.combine(next_month_date, datetime.min.time()))
                all_events, had_errors = self.fetch_calendar(
                    ical_feeds,
                    window_start=month_start.astimezone(pytz.utc),
                    window_end=next_month.astimezone(pytz.utc),
                    display_tz=display_tz,
                )
                if had_errors and not all_events:
                    self.set_error("fetch", app, "iCal  Error")
                    return
                month_events = {}
                for event in all_events:
                    local = event["start"].astimezone(display_tz)
                    if event["is_all_day"]:
                        first_day = max(local.date(), month_start.date())
                        end_day = min(event["end"].astimezone(display_tz).date(), next_month.date())
                        days = [first_day + timedelta(days=offset) for offset in range((end_day - first_day).days)]
                        label = event["summary"]
                    else:
                        if local < month_start or local >= next_month:
                            continue
                        days = [local.date()]
                        label = f"{local.strftime('%I:%M %p').lstrip('0')} {event['summary']}"
                    for day in days:
                        month_events.setdefault(day.isoformat(), []).append({
                            "text": label.strip(),
                            "color": event.get("calendar_color", "#7dd3fc"),
                            "ongoing": event.get("is_ongoing", False),
                        })

                self.month_calendar_data = {
                    "year": month_start.year,
                    "month": month_start.month,
                    "month_name": month_start.strftime("%B %Y"),
                    "events": month_events,
                }
                self.mark_updated()
                self.set_text(self.month_calendar_data["month_name"], app)
                return

            all_events, had_errors = self.fetch_calendar(ical_feeds, display_tz=display_tz)

            if had_errors and not all_events:
                self.set_error("fetch", app, "iCal  Error")
                return

            lines = []
            for event in all_events[:5]:
                local = event["start"].astimezone(display_tz)
                prefix = "LIVE " if event.get("is_ongoing") else ""
                if not event["is_all_day"]:
                    lines.append(f"{prefix}{local.strftime('%a %m/%d %I:%M %p')}: {event['summary']}")
                else:
                    span = " (multi-day)" if event.get("is_multi_day") else ""
                    lines.append(f"{prefix}{local.strftime('%a %m/%d')}: {event['summary']}{span}")

            self.mark_updated()
            self.set_text("\n".join(lines) or "No upcoming events.", app)

        except Exception as e:
            print(f"iCal update error: {e}")
            self.set_error("error", app, "iCal  Error")

    def update(self, app):
        self.run_worker_update(app)
        self.update_timer = app.after(self.get_refresh_interval(), lambda: self.update(app))

    def draw(self, painter, app):
        widget_settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
        if widget_settings.get("style", "Agenda") != "Month Calendar":
            return super().draw(painter, app)
        data = getattr(self, "month_calendar_data", None)
        if not data:
            return super().draw(painter, app)
        app.draw_ical_month_widget(painter, self.widget_name, data)

class CommuteWidget(BaseWidget):
    def _update_text_worker(self, app):
        try:
            widget_settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
            ical_urls = collect_ical_feeds(self.config, self.widget_name)
            display_tz_str = widget_timezone_name(self.config, self.widget_name)
            commute_minutes = int(widget_settings.get("commute_minutes", 25))
            prep_minutes = int(widget_settings.get("prep_minutes", 10))
            lookahead_hours = int(widget_settings.get("lookahead_hours", 24))

            try:
                display_tz = pytz.timezone(display_tz_str)
            except pytz.exceptions.UnknownTimeZoneError:
                display_tz = pytz.utc
                self.set_error("unknown timezone", app, f"Unknown Zone:\n{display_tz_str}")
                return

            if not ical_urls:
                self.set_error("no urls", app, "Set iCal URLs in widget settings")
                return

            all_events, had_errors = self.fetch_calendar(ical_urls, display_tz=display_tz)
            now_utc = datetime.now(pytz.utc)
            cutoff = now_utc + timedelta(hours=lookahead_hours)

            commute_event = None
            for event in all_events:
                if event["is_all_day"]:
                    continue
                if not event["location"]:
                    continue
                if event["start"] > cutoff:
                    continue
                commute_event = event
                break

            if had_errors and not all_events:
                self.set_error("fetch", app, "Commute  Error")
                return
            if not commute_event:
                self.mark_updated()
                self.set_text("Commute\nNo upcoming events with a location.", app)
                return

            event_utc = commute_event["start"]
            summary = commute_event["summary"]
            location = commute_event["location"]
            now_local = now_utc.astimezone(display_tz)
            start_local = event_utc.astimezone(display_tz)
            leave_local = start_local - timedelta(minutes=(commute_minutes + prep_minutes))

            delta_minutes = int((leave_local - now_local).total_seconds() / 60)
            if delta_minutes > 0:
                leave_status = f"Leave in {delta_minutes} min"
            elif delta_minutes >= -5:
                leave_status = "Leave now"
            else:
                leave_status = f"Running late by {abs(delta_minutes)} min"

            text = (
                "Commute\n"
                f"{leave_status}\n"
                f"{summary}\n"
                f"{start_local.strftime('%a %I:%M %p')} @ {location}\n"
                f"ETA {commute_minutes}m + prep {prep_minutes}m"
            )
            self.mark_updated()
            self.set_text(text, app)
        except Exception as e:
            print(f"Commute widget update error: {e}")
            self.set_error("error", app, "Commute  Error")

    def update(self, app):
        self.run_worker_update(app)
        # Keep this fresher than normal feeds so leave-time countdown feels live.
        self.update_timer = app.after(60000, lambda: self.update(app))

class DailyAgendaWidget(BaseWidget):
    def _update_text_worker(self, app):
        try:
            widget_settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
            ical_urls = collect_ical_feeds(self.config, self.widget_name)
            display_tz_str = widget_timezone_name(self.config, self.widget_name)
            max_events = int(widget_settings.get("max_events", 6))
            days_ahead = int(widget_settings.get("days_ahead", 3))

            try:
                display_tz = pytz.timezone(display_tz_str)
            except pytz.exceptions.UnknownTimeZoneError:
                display_tz = pytz.utc
                self.set_error("unknown timezone", app, f"Unknown Zone:\n{display_tz_str}")
                return

            if not ical_urls:
                self.set_error("no urls", app, "Set iCal URLs in widget settings")
                return

            now = datetime.now(pytz.utc)
            cutoff = now + timedelta(days=days_ahead)
            all_events, had_errors = self.fetch_calendar(ical_urls, window_start=now, window_end=cutoff,
                                                     display_tz=display_tz)
            items = []

            for event in all_events:
                if event["start"] > cutoff:
                    continue
                local = event["start"].astimezone(display_tz)
                ongoing = "LIVE  " if event.get("is_ongoing") else ""
                if not event["is_all_day"]:
                    line = f"{ongoing}{local.strftime('%a %m/%d %I:%M %p')}  {event['summary']}"
                else:
                    span = "  multi-day" if event.get("is_multi_day") else ""
                    line = f"{ongoing}{local.strftime('%a %m/%d')}  {event['summary']}{span}"
                if event["location"]:
                    line += f" @ {event['location']}"
                items.append(line)
                if len(items) >= max_events:
                    break

            if had_errors and not all_events:
                self.set_error("fetch", app, "Agenda  Error")
                return

            header = "Daily Agenda"
            body = "\n".join(items) if items else "No events scheduled."
            self.mark_updated()
            self.set_text(f"{header}\n{body}", app)
        except Exception as e:
            print(f"Daily agenda update error: {e}")
            self.set_error("error", app, "Agenda  Error")

    def update(self, app):
        self.run_worker_update(app)
        self.update_timer = app.after(self.get_refresh_interval(), lambda: self.update(app))

class WeatherRadarWidget(BaseWidget):
    def __init__(self, config, widget_name):
        super().__init__(config, widget_name)
        self.gif_data = b""
        self.player = None
        self.closed = False
        self.text = "Weather Radar\nLoading radar…"

    def cache_identity(self):
        # Size and refresh frequency do not change the radar source.
        return radar_source(self.config.get("widget_settings", {}).get(self.widget_name, {}))["url"]

    def get_refresh_interval(self):
        settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
        try:
            minutes = max(1, min(60, int(settings.get("refresh_minutes", 5))))
        except (TypeError, ValueError):
            minutes = 5
        return minutes * 60000

    def ensure_player(self, app):
        identity = self.cache_identity()
        if identity != self._cache_identity:
            if self.player:
                self.player.close()
            self.player = None
            self.gif_data = b""
            self.last_updated = None
            self.last_error = ""
            self.showing_cached = False
            self.refresh_in_progress = False
            self.text = "Weather Radar\nLoading radar…"
            self._cache_identity = identity
        if self.player is None and not self.closed:
            self.player = RadarPlayer(app, lambda data, error: self.receive_radar(app, data, error),
                                      lambda _frame: self.redraw(app))
            if self.gif_data:
                self.player.install(self.gif_data)

    def redraw(self, app):
        if not self.closed and app.widget_is_visible(self.widget_name):
            app.invalidate_text_overlay()
            app.central_widget.update()

    def refresh_now(self, app):
        if self.closed:
            return False
        self.ensure_player(app)
        if self.refresh_in_progress:
            return False
        self.refresh_in_progress = True
        self.begin_refresh()
        player = self.player
        url = self._cache_identity

        def fetch():
            try:
                data, error = download_radar(SESSION, url), ""
            except Exception:
                data, error = None, "Radar could not refresh. Check your connection and try Refresh now."
            try:
                player.result_ready.emit(data, error)
            except RuntimeError:
                pass  # This widget was removed or reloaded while downloading.

        app._widget_executor.submit(fetch)
        return True

    def receive_radar(self, app, data, error):
        if self.closed or self.cache_identity() != self._cache_identity:
            return
        self.refresh_in_progress = False
        if not error and data != self.gif_data:
            if self.player.install(data):
                self.gif_data = data
            else:
                error = "The radar service returned an unreadable GIF. Try Refresh now."
        if error:
            self.last_error = error
            self.refresh_failures += 1
            self.showing_cached = bool(self.gif_data)
            self.text = "Weather Radar\n" + error
        else:
            self.mark_updated()
            self.text = "Weather Radar"
        self.redraw(app)

    def freshness_text(self):
        status = super().freshness_text()
        return status + (" · " + self.last_error if self.last_error else "")

    def update(self, app):
        self.refresh_now(app)
        self.update_timer = app.after(self.get_refresh_interval(), lambda: self.update(app))

    def close_resources(self):
        self.closed = True
        if self.player:
            self.player.close()
            self.player = None

    def measure_rect(self, app):
        settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
        try:
            scale = max(0.1, min(1.0, float(settings.get("image_scale", 0.45))))
        except (TypeError, ValueError):
            scale = 0.45
        size = QSize(600, 392)
        if self.player and self.player.movie:
            size = self.player.movie.currentImage().size()
        width = max(120, int(app.central_widget.width() * scale))
        target = size.scaled(width, max(1, int(app.central_widget.height() * 0.8)),
                             Qt.AspectRatioMode.KeepAspectRatio)
        x, y, anchor = self.get_position(app.central_widget.width(), app.central_widget.height())
        x, y = app._get_top_left_for_anchor(anchor, (x, y), target.width(), target.height())
        return QRect(int(x), int(y), target.width(), target.height())

    def draw_in_rect(self, painter, app, rect):
        painter.fillRect(rect, QColor(12, 18, 26))
        movie = self.player.movie if self.player else None
        if movie and not movie.currentImage().isNull():
            image = movie.currentImage()
            size = image.size().scaled(rect.size(), Qt.AspectRatioMode.KeepAspectRatio)
            target = QRect(0, 0, size.width(), size.height())
            target.moveCenter(rect.center())
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawImage(target, image)
        else:
            painter.setFont(QFont(app.config.get("font_family", "Helvetica"), 11))
            painter.setPen(QColor(235, 242, 250))
            painter.drawText(rect.adjusted(10, 10, -10, -10),
                             Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.text)
        if self.showing_cached:
            status_rect = QRect(rect.left(), rect.bottom() - 27, rect.width(), 28)
            painter.fillRect(status_rect, QColor(0, 0, 0, 210))
            painter.setFont(QFont(app.config.get("font_family", "Helvetica"), 9))
            painter.setPen(QColor(255, 225, 160))
            painter.drawText(status_rect, Qt.AlignmentFlag.AlignCenter, "Refresh failed · Showing saved radar")
        if not app.config.get("hide_widget_outlines", False):
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QColor(255, 255, 255, 45))
            painter.drawRect(rect.adjusted(0, 0, -1, -1))


class PhotoMemoriesWidget(BaseWidget):
    def __init__(self, config, widget_name):
        super().__init__(config, widget_name)
        self.current_photo_path = ""
        self.current_caption = ""

    @staticmethod
    def _parse_date_from_filename(filename):
        # Supports names containing YYYY-MM-DD, YYYY_MM_DD, or YYYYMMDD.
        stem = os.path.splitext(os.path.basename(filename))[0]
        normalized = stem.replace("_", "-").replace(".", "-")
        tokens = normalized.split("-")

        for i in range(len(tokens) - 2):
            y, m, d = tokens[i:i+3]
            if len(y) == 4 and len(m) in (1, 2) and len(d) in (1, 2):
                if y.isdigit() and m.isdigit() and d.isdigit():
                    try:
                        return date(int(y), int(m), int(d))
                    except ValueError:
                        pass

        digits = "".join(ch for ch in stem if ch.isdigit())
        if len(digits) >= 8:
            for i in range(len(digits) - 7):
                chunk = digits[i:i+8]
                y = int(chunk[0:4]); m = int(chunk[4:6]); d = int(chunk[6:8])
                try:
                    return date(y, m, d)
                except ValueError:
                    continue
        return None

    def _update_text(self):
        widget_settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
        source_mode = widget_settings.get("source_mode", "folder")
        single_file = widget_settings.get("single_file", "")
        folder = widget_settings.get("folder", "")
        max_name_chars = int(widget_settings.get("max_name_chars", 45))
        self.current_photo_path = ""
        self.current_caption = ""

        if source_mode == "single":
            if not single_file:
                self.text = "Photo Memories\nChoose photo file"
                return
            if not os.path.isfile(single_file):
                self.text = "Photo Memories\nSelected photo not found"
                return
            filename = os.path.basename(single_file)
            if len(filename) > max_name_chars:
                filename = filename[:max_name_chars - 3] + "..."
            self.mark_updated()
            self.current_photo_path = single_file
            self.current_caption = f"Photo - {filename}"
            self.text = f"Photo\n{filename}"
            return

        if not folder:
            self.text = "Photo Memories\nChoose photo folder"
            return
        if not os.path.isdir(folder):
            self.text = "Photo Memories\nFolder not found"
            return

        files = []
        for name in os.listdir(folder):
            path = os.path.join(folder, name)
            if not os.path.isfile(path):
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext in PHOTO_EXTENSIONS:
                files.append(path)

        if not files:
            self.text = "Photo Memories\nNo photos found"
            return

        today = date.today()
        today_matches = []
        fallback = []
        for path in files:
            parsed = self._parse_date_from_filename(path)
            if parsed:
                if parsed.month == today.month and parsed.day == today.day:
                    today_matches.append((path, parsed))
                else:
                    fallback.append((path, parsed))
            else:
                fallback.append((path, None))

        chosen_path, parsed_date = random.choice(today_matches if today_matches else fallback)
        filename = os.path.basename(chosen_path)
        if len(filename) > max_name_chars:
            filename = filename[:max_name_chars - 3] + "..."

        if parsed_date:
            years = max(0, today.year - parsed_date.year)
            age_line = f"{years} year(s) ago" if years else "From this year"
        else:
            age_line = "Favorite memory"

        prefix = "On This Day" if today_matches else "Memory"
        self.mark_updated()
        self.current_photo_path = chosen_path
        self.current_caption = f"{prefix} - {filename} - {age_line}"
        self.text = f"{prefix}\n{filename}\n{age_line}"

    def draw(self, painter, app):
        if self.current_photo_path:
            win_width = app.central_widget.width()
            win_height = app.central_widget.height()
            x, y, anchor = self.get_position(win_width, win_height)
            app.draw_photo_widget(
                painter,
                self.widget_name,
                self.current_photo_path,
                (x, y),
                anchor
            )
            return
        super().draw(painter, app)

    def update(self, app):
        self._update_text()
        widget_settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
        source_mode = widget_settings.get("source_mode", "folder")
        if source_mode == "single":
            refresh_ms = 3600000
        else:
            try:
                refresh_minutes = int(widget_settings.get("refresh_minutes", 60))
            except (TypeError, ValueError):
                refresh_minutes = 60
            refresh_minutes = max(1, min(1440, refresh_minutes))
            refresh_ms = refresh_minutes * 60000
        self.update_timer = app.after(refresh_ms, lambda: self.update(app))

class RssWidget(BaseWidget):
    def _update_text_worker(self, app):
        try:
            widget_settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
            rss_urls = widget_settings.get("urls", [])
            title = widget_settings.get("title", "")
            style = widget_settings.get("style", "Normal")
            article_count = int(widget_settings.get("article_count", 5))
            max_width_chars = int(widget_settings.get("max_width_chars", 50))

            if not rss_urls:
                self.set_error("no urls", app, "Set RSS URLs in widget settings")
                return

            entries = []
            had_errors = False
            for url in rss_urls:
                if not url or "YOUR_RSS_FEED_URL_HERE" in url:
                    continue
                try:
                    r = SESSION.get(url, timeout=10)
                    r.raise_for_status()
                    fp = feedparser.parse(r.content)
                    if getattr(fp, "bozo", False):
                        print(f"RSS parse warning {url}: {getattr(fp, 'bozo_exception', '')}")
                    entries.extend(fp.entries)
                except Exception as e:
                    print(f"RSS error for {url}: {e}")
                    had_errors = True

            if had_errors:
                self.set_error("fetch", app, "RSS  Error")
                return

            def _pub(entry):
                return getattr(entry, "published_parsed", None) or time.gmtime(0)
            entries.sort(key=_pub, reverse=True)

            titles = []
            for e in entries[:article_count]:
                raw_title = getattr(e, 'title', '(untitled)')
                wrapped_title = textwrap.fill(raw_title, width=max_width_chars)
                # Indent subsequent lines for better readability if wrapped
                indented_title = wrapped_title.replace("\n", "\n  ")
                titles.append(f"• {indented_title}")
            
            if style == "Ticker":
                ticker_text = "   |   ".join([getattr(e, 'title', '(untitled)') for e in entries[:article_count]])
                if title:
                    ticker_text = f"{title}: {ticker_text}"
                self.mark_updated()
                self.set_text(ticker_text, app)
                return

            full_text = "\n".join(titles) or "No RSS entries."
            if title:
                full_text = f"{title}\n{full_text}"

            self.mark_updated()
            self.set_text(full_text, app)

        except Exception as e:
            print(f"RSS update error: {e}")
            self.set_error("error", app, "RSS  Error")

    def update(self, app):
        self.run_worker_update(app)
        self.update_timer = app.after(self.get_refresh_interval(), lambda: self.update(app))

class SportsWidget(BaseWidget):
    LEAGUE_ALIASES = {
        "college football": "ncaaf",
        "college-football": "ncaaf",
        "men's college basketball": "ncaamb",
        "mens-college-basketball": "ncaamb",
        "ncaam": "ncaamb",
    }
    TEAM_ALIASES = {
        "nfl": {"jac": "jax", "was": "wsh"},
        "nba": {"gsw": "gs", "nyk": "ny", "nop": "no", "sas": "sa", "was": "wsh"},
        "mlb": {"chw": "cws", "kcr": "kc", "sdp": "sd", "sfg": "sf", "tbr": "tb", "wsn": "wsh", "oak": "ath"},
        "nhl": {"lak": "la", "njd": "nj", "sjs": "sj", "tbl": "tb", "was": "wsh"},
        "ncaamb": {"uconn": "conn", "ul": "lou"},
    }

    def __init__(self, config, widget_name):
        super().__init__(config, widget_name)
        self.text = "Loading sports scores..."
        self._scoreboard_cache = {}

    @classmethod
    def normalize_league(cls, league):
        league = str(league or "").strip().lower()
        return cls.LEAGUE_ALIASES.get(league, league)

    @classmethod
    def normalize_team(cls, team, league):
        # Also accept a pasted team-picker label or a full ESPN team name.
        team = str(team or "").split(" - ", 1)[0].strip().lower()
        team = "".join(char for char in team if char.isalnum())
        return cls.TEAM_ALIASES.get(league, {}).get(team, team)

    @classmethod
    def grouped_configs(cls, configs):
        leagues = {}
        for config in configs:
            if not isinstance(config, dict):
                continue
            league = cls.normalize_league(config.get("league"))
            if not league:
                continue
            teams = config.get("teams") or []
            if isinstance(teams, str):
                teams = teams.split(",")
            teams = list(dict.fromkeys(cls.normalize_team(team, league) for team in teams if str(team or "").strip()))
            teams = [team for team in teams if team]
            if league not in leagues:
                leagues[league] = teams
            elif not teams or not leagues[league]:
                leagues[league] = []  # An All Teams row includes the entire league.
            else:
                leagues[league] = list(dict.fromkeys(leagues[league] + teams))
        return leagues

    def _update_text_worker(self, app):
        self.begin_refresh()
        try:
            widget_settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
            league_configs = self.grouped_configs(widget_settings.get("configs") or [])
            is_ticker = widget_settings.get("style") == "Ticker"
            display_tz_str = widget_timezone_name(self.config, self.widget_name)
            try:
                display_tz = None if display_tz_str.lower() == "local" else pytz.timezone(display_tz_str)
            except pytz.exceptions.UnknownTimeZoneError:
                self.set_error(f"Unknown timezone: {display_tz_str}", app, "Choose a timezone in Sports settings.")
                return
            if not league_configs:
                self.mark_updated()
                self.set_text("Sports: add a league or team in widget settings.", app)
                return

            sections = []
            errors = []
            for league, teams in league_configs.items():
                header = league.upper()
                url = SPORTS_API_URLS.get(league)
                if not url:
                    errors.append(f"Unknown league: {header}")
                    continue
                cached = False
                try:
                    params = {"limit": 1000}
                    if league in {"ncaaf", "ncaamb"}:
                        params["groups"] = 80 if league == "ncaaf" else 50
                    response = SESSION.get(url, params=params, headers=SPORTS_REQUEST_HEADERS, timeout=10)
                    response.raise_for_status()
                    data = response.json()
                    if not isinstance(data, dict) or not isinstance(data.get("events"), list):
                        raise ValueError("Invalid ESPN scoreboard")
                    self._scoreboard_cache[league] = (data, datetime.now())
                except (requests.exceptions.RequestException, ValueError):
                    errors.append(f"{header} feed unavailable; retrying shortly")
                    previous = self._scoreboard_cache.get(league)
                    if previous is None:
                        sections.append(f"{header}: Scores unavailable.")
                        continue
                    data, cached_at = previous
                    cached = True

                formatted_scores = self.format_scores(data, league, teams, display_tz, include_empty=not is_ticker)
                if cached and formatted_scores:
                    formatted_scores += f"\nCached scores from {cached_at.strftime('%b %d %I:%M %p')}."
                if is_ticker:
                    sections.extend(f"{header}: {line}" for line in formatted_scores.splitlines())
                else:
                    sections.append(f"{header}\n{formatted_scores}")

            if errors:
                self.last_error = "; ".join(errors)
                self.refresh_failures += 1
            else:
                self.mark_updated()
            fallback = "" if is_ticker and not errors else "Sports scores unavailable."
            self.set_text("\n".join(sections) or fallback, app)

        except Exception as e:
            print(f"Sports widget update error: {e}")
            self.set_error("Unable to update scores; check Sports settings.", app, "Sports scores unavailable.")

    @classmethod
    def event_teams(cls, event, league):
        names = set()
        if not isinstance(event, dict):
            return names
        for competition in event.get("competitions") or []:
            if not isinstance(competition, dict):
                continue
            for competitor in competition.get("competitors") or []:
                if not isinstance(competitor, dict):
                    continue
                team = competitor.get("team") or {}
                for key in ("abbreviation", "displayName", "shortDisplayName", "name", "location", "slug", "id"):
                    if team.get(key):
                        names.add(cls.normalize_team(team[key], league))
        return names

    def format_scores(self, data, league, teams, display_tz, *, include_empty=True):
        output = []
        teams = {self.normalize_team(team, league) for team in teams if str(team or "").strip()}
        matched = set()
        seen = set()
        for event in data.get("events", []):
            event_teams = self.event_teams(event, league)
            if teams and not teams.intersection(event_teams):
                continue
            game_info = self.parse_event(event, display_tz)
            event_id = str(event.get("id") or game_info) if isinstance(event, dict) else None
            if game_info and event_id not in seen:
                output.append(game_info)
                seen.add(event_id)
                matched.update(teams.intersection(event_teams))
        missing = teams - matched
        if include_empty:
            if missing:
                output.append(f"No games for {', '.join(sorted(team.upper() for team in missing))} on this slate.")
            elif not output:
                output.append("No games scheduled on this slate.")
        return "\n".join(output)

    @staticmethod
    def parse_event(event, display_tz):
        if not isinstance(event, dict):
            return None
        competitions = event.get("competitions") or []
        if not competitions:
            return None
        competition = competitions[0]
        if not isinstance(competition, dict):
            return None
        status = (competition.get("status") or event.get("status") or {}).get("type") or {}
        status_name = status.get("name", "")
        state = status.get("state", "")
        detail = status.get("shortDetail") or status.get("detail") or status.get("description")
        competitors = competition.get("competitors") or []
        if len(competitors) != 2 or not all(isinstance(team, dict) for team in competitors):
            return None
        # ESPN usually sends home first; use the conventional away-at-home order.
        competitors = sorted(competitors, key=lambda team: team.get("homeAway") == "home")
        names = [str((team.get("team") or {}).get("abbreviation") or (team.get("team") or {}).get("shortDisplayName") or "TBD") for team in competitors]
        scores = []
        for team in competitors:
            score = team.get("score", "0")
            if isinstance(score, dict):
                score = score.get("displayValue", score.get("value", "0"))
            scores.append(str(score))
        game_time = None
        scheduled_date = None
        try:
            timestamp = competition.get("date") or event.get("date")
            game_time = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            scheduled_date = game_time.strftime("%b %d")
            if game_time.tzinfo is None:
                game_time = pytz.utc.localize(game_time)
            game_time = game_time.astimezone(display_tz)
        except (AttributeError, TypeError, ValueError):
            pass
        date_label = game_time.strftime("%b %d") if game_time else ""
        matchup = f"{names[0]} at {names[1]}"

        if status.get("completed") or state == "in" or status_name in {"STATUS_FINAL", "STATUS_IN_PROGRESS"}:
            detail = detail or ("Final" if status.get("completed") or status_name == "STATUS_FINAL" else "Live")
            result = f"{names[0]} {scores[0]} - {names[1]} {scores[1]} ({detail})"
        elif status_name == "STATUS_SCHEDULED" or (state == "pre" and not status_name):
            time_tbd = competition.get("timeValid") is False or "TBD" in str(detail or "").upper()
            if time_tbd and scheduled_date:
                # A placeholder midnight is a date, not a confirmed kickoff that
                # should shift onto the previous day in the display timezone.
                date_label = scheduled_date
            time_label = game_time.strftime("%I:%M %p %Z").lstrip("0") if game_time and not time_tbd else "Time TBD"
            result = f"{matchup} · {time_label}"
        else:
            detail = detail or status_name.removeprefix("STATUS_").replace("_", " ").title() or "Status unavailable"
            result = f"{matchup} ({detail})"
        return f"{result} · {date_label}" if date_label else result

    def get_refresh_interval(self):
        # Live scores should not inherit the hour-long RSS/feed refresh default.
        return 60000

    def update(self, app):
        self.run_worker_update(app)
        self.update_timer = app.after(self.get_refresh_interval(), lambda: self.update(app))

class StockWidget(BaseWidget):
    def _update_text_worker(self, app):
        try:
            widget_settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
            symbols = widget_settings.get("symbols", ["AAPL", "GOOG"])
            # Check widget settings for API key first, then global config
            api_key = widget_settings.get("api_key") or self.config.get("FMP_API_KEY", FMP_API_KEY)
            style = widget_settings.get("style", "Normal")

            if not api_key or api_key == "YOUR_FMP_API_KEY":
                self.set_error("api_key", app, "Stock Widget: API Key Needed")
                return

            stock_data = []
            for symbol in symbols:
                if not symbol.strip():
                    continue
                url = f"{FMP_BASE_URL}{symbol.strip().upper()}?apikey={api_key}"
                response = SESSION.get(url)
                response.raise_for_status()
                data = response.json()
                if data:
                    price = data[0].get("price", 0)
                    change = data[0].get("changesPercentage", 0)
                    change_str = f"+{change:.2f}%" if change > 0 else f"{change:.2f}%"
                    stock_data.append(f"{symbol.upper()}: ${price:.2f} ({change_str})")
            
            if stock_data:
                self.mark_updated()
                if style == "Ticker":
                    self.set_text("\n".join(stock_data), app) # Ticker logic handles joining with separators
                else:
                    self.set_text("\n".join(stock_data), app)
            else:
                self.set_error("no_data", app, "No stock data found.")

        except requests.exceptions.RequestException as e:
            print(f"Stock widget error: {e}")
            self.set_error("network", app, "Stocks  No Connection")
        except Exception as e:
            print(f"Stock widget update error: {e}")
            self.set_error("error", app, "Stocks  Error")

    def update(self, app):
        self.run_worker_update(app)
        self.update_timer = app.after(self.get_refresh_interval(), lambda: self.update(app))

class HistoryWidget(BaseWidget):
    def _update_text_worker(self, app):
        try:
            widget_settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
            max_width_chars = int(widget_settings.get("max_width_chars", 50))

            response = SESSION.get(HISTORY_API_URL)
            response.raise_for_status()
            data = response.json()

            events = data.get("data", {}).get("Events", [])
            if events:
                # Sort events by year (oldest to newest)
                def get_year(event):
                    try:
                        return int(event.get('year', 0))
                    except ValueError:
                        return 0
                
                events.sort(key=get_year, reverse=True)
                
                # Take the first 10 items
                event_texts = []
                for e in events[:10]:
                    raw_text = f"{e['year']}: {e['text']}"
                    wrapped_text = textwrap.fill(raw_text, width=max_width_chars)
                    # Indent subsequent lines
                    indented_text = wrapped_text.replace("\n", "\n    ")
                    event_texts.append(indented_text)

                self.mark_updated()
                self.set_text("On This Day:\n" + "\n".join(event_texts), app)
            else:
                self.set_error("no_events", app, "No historical events found.")

        except requests.exceptions.RequestException as e:
            print(f"History widget error: {e}")
            self.set_error("network", app, "History  No Connection")
        except Exception as e:
            print(f"History widget update error: {e}")
            self.set_error("error", app, "History  Error")

    def update(self, app):
        self.run_worker_update(app)
        self.update_timer = app.after(self.get_refresh_interval(), lambda: self.update(app))

class CountdownWidget(BaseWidget):
    def _update_text(self):
        widget_settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
        name = widget_settings.get("name", "Countdown")
        target_str = widget_settings.get("datetime", "")

        if not target_str:
            self.text = f"{name}\nSet date and time"
            return

        try:
            target_dt = datetime.strptime(target_str, "%Y-%m-%d %H:%M")
            now = datetime.now()
            
            if now > target_dt:
                self.text = f"{name}\nTime's up!"
                return

            delta = target_dt - now
            days = delta.days
            hours, remainder = divmod(delta.seconds, 3600)
            minutes, _ = divmod(remainder, 60)

            self.text = f"{name}\n{days}d {hours}h {minutes}m"

        except ValueError:
            self.text = f"{name}\nInvalid date format"
        except Exception as e:
            self.text = f"{name}\nError: {e}"

    def update(self, app):
        self._update_text()
        self.update_timer = app.after(1000, lambda: self.update(app)) # Update every second

class QuotesWidget(BaseWidget):
    def _update_text(self):
        self.mark_updated()
        self.text = random.choice(DEFAULT_QUOTES)

    def update(self, app):
        self.update_local_text(app)
        # Update every 4 hours
        self.update_timer = app.after(14400000, lambda: self.update(app))

class SystemStatsWidget(BaseWidget):
    def _update_text(self):
        if not psutil:
            self.text = "System Stats\n(psutil not installed)"
            return

        cpu = psutil.cpu_percent()
        mem = psutil.virtual_memory().percent
        self.readings = [("CPU", cpu), ("RAM", mem)]
        if self.config.get("liquid_glass"):
            try:
                self.readings.append(("Disk", psutil.disk_usage(os.path.abspath(os.sep)).percent))
            except OSError:
                pass
        self.text = f"CPU: {cpu}%\nRAM: {mem}%"
        self.mark_updated()

    def update(self, app):
        self.update_local_text(app)
        self.update_timer = app.after(2000, lambda: self.update(app))

class IPWidget(BaseWidget):
    def _update_text(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            # Connect to a public DNS server to determine the local IP used for internet access
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            self.text = f"Management IP: {ip}:815"
        except Exception:
            self.text = "IP: Unavailable"

    def update(self, app):
        self._update_text()
        # Update every minute
        self.update_timer = app.after(60000, lambda: self.update(app))

class MoonWidget(BaseWidget):
    def _update_text(self):
        try:
            # Simple moon phase calculation
            # Based on Conway's method
            now_date = datetime.now()
            year = now_date.year
            month = now_date.month
            day = now_date.day

            if month < 3:
                year -= 1
                month += 12

            month += 1
            c = 365.25 * year
            e = 30.6 * month
            jd = c + e + day - 694039.09
            jd /= 29.5305882
            b = int(jd)
            jd -= b
            b = round(jd * 8)
            
            if b >= 8:
                b = 0

            phases = {
                0: "New Moon 🌑",
                1: "Waxing Crescent 🌒",
                2: "First Quarter 🌓",
                3: "Waxing Gibbous 🌔",
                4: "Full Moon 🌕",
                5: "Waning Gibbous 🌖",
                6: "Last Quarter 🌗",
                7: "Waning Crescent 🌘"
            }
            
            self.text = phases[b]
            self.mark_updated()
        except Exception as e:
            print(f"Moon widget error: {e}")
            self.text = "Moon: Error"

    def update(self, app):
        self.update_local_text(app)
        # Update every 4 hours
        self.update_timer = app.after(14400000, lambda: self.update(app))

class FlightBoardWidget(BaseWidget):
    def _update_text_worker(self, app):
        try:
            settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
            api_key = settings.get("api_key", "").strip()
            flight_number = settings.get("flight_number", "").strip()
            if not api_key:
                self.set_error("api_key", app, "Flight Board\nSet aviationstack API key")
                return
            if not flight_number:
                self.set_error("flight", app, "Flight Board\nSet a flight number")
                return

            url = "http://api.aviationstack.com/v1/flights"
            resp = SESSION.get(
                url,
                params={"access_key": api_key, "flight_iata": flight_number, "limit": 1},
                timeout=10,
            )
            resp.raise_for_status()
            data = resp.json().get("data", [])
            if not data:
                self.set_text(f"Flight Board\n{flight_number}: No data", app)
                return

            f = data[0]
            dep_iata = f.get("departure", {}).get("iata", "???")
            arr_iata = f.get("arrival", {}).get("iata", "???")
            dep_t = f.get("departure", {}).get("scheduled", "")
            arr_t = f.get("arrival", {}).get("scheduled", "")
            status = f.get("flight_status", "unknown")

            def fmt(ts):
                if not ts:
                    return "N/A"
                try:
                    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                    return dt.strftime("%m/%d %I:%M %p")
                except Exception:
                    return ts

            self.mark_updated()
            self.set_text(
                f"Flight {flight_number}\n{dep_iata} -> {arr_iata}\nDep {fmt(dep_t)}\nArr {fmt(arr_t)}\nStatus: {status}",
                app,
            )
        except Exception as e:
            print(f"Flight board error: {e}")
            self.set_error("error", app, "Flight Board  Error")

    def update(self, app):
        self.run_worker_update(app)
        self.update_timer = app.after(self.get_refresh_interval(), lambda: self.update(app))

class EnergyPriceWidget(BaseWidget):
    def _update_text_worker(self, app):
        try:
            settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
            mode = settings.get("mode", "manual")
            unit = settings.get("unit", "kWh")
            symbol = settings.get("currency_symbol", "$")

            if mode == "manual":
                try:
                    price = float(settings.get("manual_price", 0.0))
                except (TypeError, ValueError):
                    price = 0.0
                self.mark_updated()
                self.set_text(f"Energy Price\n{symbol}{price:.3f}/{unit}\nMode: Manual", app)
                return

            url = settings.get("price_url", "").strip()
            json_key = settings.get("json_key", "").strip()
            if not url or not json_key:
                self.set_error("config", app, "Energy Price\nSet URL + JSON key")
                return

            resp = SESSION.get(url, timeout=10)
            resp.raise_for_status()
            payload = resp.json()
            value = payload
            for part in json_key.split("."):
                if isinstance(value, list):
                    value = value[int(part)]
                else:
                    value = value.get(part)
            price = float(value)
            self.mark_updated()
            self.set_text(f"Energy Price\n{symbol}{price:.3f}/{unit}\nMode: URL", app)
        except Exception as e:
            print(f"Energy price error: {e}")
            self.set_error("error", app, "Energy Price  Error")

    def update(self, app):
        self.run_worker_update(app)
        self.update_timer = app.after(self.get_refresh_interval(), lambda: self.update(app))

class PackageWidget(BaseWidget):
    def _update_text_worker(self, app):
        try:
            settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
            api_key = settings.get("api_key", "").strip()
            slug = settings.get("company", "").strip().lower()
            tracking_number = settings.get("tracking_number", "").strip()

            if not api_key:
                self.set_error("api_key", app, "Package\nSet AfterShip API key")
                return
            if not slug or not tracking_number:
                self.set_error("tracking", app, "Package\nSet company + tracking number")
                return

            url = f"{AFTERSHIP_API_BASE}/{slug}/{tracking_number}"
            resp = SESSION.get(url, headers={"aftership-api-key": api_key}, timeout=10)
            resp.raise_for_status()
            tracking = resp.json().get("data", {}).get("tracking", {})
            tag = tracking.get("tag", "Unknown")
            checkpoints = tracking.get("checkpoints", [])
            last_msg = checkpoints[0].get("message", "") if checkpoints else "No status updates"
            self.mark_updated()
            self.set_text(f"Package ({slug.upper()})\n{tracking_number}\nStatus: {tag}\n{last_msg}", app)
        except Exception as e:
            print(f"Package widget error: {e}")
            self.set_error("error", app, "Package  Error")

    def update(self, app):
        self.run_worker_update(app)
        self.update_timer = app.after(self.get_refresh_interval(), lambda: self.update(app))

class SunriseWidget(BaseWidget):
    @staticmethod
    def _format_day_length(day_length_raw):
        # API may return "HH:MM:SS" or raw seconds depending on provider/version.
        if day_length_raw is None:
            return "N/A"
        day_length_str = str(day_length_raw).strip()
        if ":" in day_length_str:
            return day_length_str
        try:
            total_seconds = int(float(day_length_str))
            hours = total_seconds // 3600
            minutes = (total_seconds % 3600) // 60
            seconds = total_seconds % 60
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        except (TypeError, ValueError):
            return day_length_str

    def _update_text_worker(self, app):
        try:
            settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
            lat = float(settings.get("lat", 38.624))
            lon = float(settings.get("lon", -90.184))
            resp = SESSION.get(SUN_API_URL, params={"lat": lat, "lng": lon, "formatted": 0}, timeout=10)
            resp.raise_for_status()
            results = resp.json().get("results", {})
            sunrise = datetime.fromisoformat(results.get("sunrise").replace("Z", "+00:00")).astimezone()
            sunset = datetime.fromisoformat(results.get("sunset").replace("Z", "+00:00")).astimezone()
            day_len = self._format_day_length(results.get("day_length", ""))
            self.mark_updated()
            self.set_text(
                f"Sunrise / Sunset\nSunrise: {sunrise.strftime('%I:%M %p')}\nSunset: {sunset.strftime('%I:%M %p')}\nDay: {day_len}",
                app,
            )
        except Exception as e:
            print(f"Sunrise widget error: {e}")
            self.set_error("error", app, "Sunrise  Error")

    def update(self, app):
        self.run_worker_update(app)
        self.update_timer = app.after(900000, lambda: self.update(app))

class AstronomyWidget(BaseWidget):
    @staticmethod
    def _moon_illumination_fraction(now_dt):
        # Approximate moon illumination using synodic month.
        known_new_moon = datetime(2000, 1, 6, 18, 14)
        synodic = 29.53058867
        days = (now_dt - known_new_moon).total_seconds() / 86400.0
        phase = (days % synodic) / synodic
        return 0.5 * (1 - math.cos(2 * math.pi * phase))

    def _update_text_worker(self, app):
        try:
            settings = self.config.get("widget_settings", {}).get(self.widget_name, {})
            lat = float(settings.get("lat", 38.624))
            lon = float(settings.get("lon", -90.184))
            now = datetime.now()
            illum = self._moon_illumination_fraction(now) * 100.0

            resp = SESSION.get(SUN_API_URL, params={"lat": lat, "lng": lon, "formatted": 0}, timeout=10)
            resp.raise_for_status()
            results = resp.json().get("results", {})
            civil_twilight_end = datetime.fromisoformat(
                results.get("civil_twilight_end").replace("Z", "+00:00")
            ).astimezone()
            astronomical_twilight_end = datetime.fromisoformat(
                results.get("astronomical_twilight_end").replace("Z", "+00:00")
            ).astimezone()

            # ISS pass times from Open Notify (best-effort; service can be intermittently unavailable).
            iss_line = "ISS Next Pass: unavailable"
            try:
                iss_resp = SESSION.get(
                    "http://api.open-notify.org/iss-pass.json",
                    params={"lat": lat, "lon": lon, "n": 1},
                    timeout=10
                )
                iss_resp.raise_for_status()
                iss_data = iss_resp.json()
                passes = iss_data.get("response", [])
                if passes:
                    next_pass = passes[0]
                    rise_dt = datetime.fromtimestamp(int(next_pass.get("risetime", 0))).astimezone()
                    duration = int(next_pass.get("duration", 0))
                    iss_line = f"ISS: {rise_dt.strftime('%a %I:%M %p')} ({duration//60}m {duration%60}s)"
            except Exception as e:
                print(f"Astronomy ISS lookup error: {e}")

            self.mark_updated()
            self.set_text(
                "Astronomy\n"
                f"Moon Illumination: {illum:.0f}%\n"
                f"Civil Dark: {civil_twilight_end.strftime('%I:%M %p')}\n"
                f"Astro Dark: {astronomical_twilight_end.strftime('%I:%M %p')}\n"
                f"{iss_line}",
                app,
            )
        except Exception as e:
            print(f"Astronomy widget error: {e}")
            self.set_error("error", app, "Astronomy  Error")

    def update(self, app):
        self.run_worker_update(app)
        self.update_timer = app.after(3600000, lambda: self.update(app))

WIDGET_CLASSES = {
    "time": TimeWidget,
    "date": DateWidget,
    "worldclock": WorldClockWidget,
    "calendar": CalendarWidget,
    "weatherforecast": WeatherForecastWidget,
    "weatherradar": WeatherRadarWidget,
    "ical": ICalWidget,
    "rss": RssWidget,
    "sports": SportsWidget,
    "stock": StockWidget,
    "history": HistoryWidget,
    "countdown": CountdownWidget,
    "quotes": QuotesWidget,
    "system": SystemStatsWidget,
    "ip": IPWidget,
    "moon": MoonWidget,
    "commute": CommuteWidget,
    "dailyagenda": DailyAgendaWidget,
    "photomemories": PhotoMemoriesWidget,
    "flightboard": FlightBoardWidget,
    "energyprice": EnergyPriceWidget,
    "package": PackageWidget,
    "sunrise": SunriseWidget,
    "sunrisesunset": SunriseWidget,
    "astronomy": AstronomyWidget,
}

class WidgetManager:
    def __init__(self, app, config):
        self.app = app
        self.config = config
        self.widgets = {}
        self.executor = ThreadPoolExecutor(max_workers=6, thread_name_prefix="mirror-widget")
        self.app._widget_executor = self.executor
        self.load_widgets()

    def load_widgets(self):
        self.stop_updates()
        previous = self.widgets
        for old in previous.values():
            if hasattr(old, "close_resources"):
                old.close_resources()
        self.widgets = {}
        active = list(self.config.get("widget_positions", {}).keys())

        for widget_name in list(active):
            widget_type = widget_name.split("_")[0]
            if widget_type not in WIDGET_CLASSES:
                print(f"Removing unknown widget {widget_name}")
                self.app.config["widget_positions"].pop(widget_name, None)
                self.app.config["widget_settings"].pop(widget_name, None)

        self.app.save_config()

        for widget_name in self.config.get("widget_positions", {}).keys():
            widget_type = widget_name.split("_")[0]
            widget = WIDGET_CLASSES[widget_type](self.config, widget_name)
            old = previous.get(widget_name)
            if old and old._cache_identity == widget._cache_identity:
                for key in ("text", "last_good_text", "showing_cached", "last_updated", "last_error", "month_calendar_data", "calendar_cache", "calendar_warning", "gif_data"):
                    if hasattr(old, key):
                        setattr(widget, key, getattr(old, key))
            self.widgets[widget_name] = widget

        self.start_updates(self.app)
        if hasattr(self.app, "configure_ticker_timer"):
            self.app.configure_ticker_timer()

    def start_updates(self, app):
        for widget in self.widgets.values():
            widget.update(app)

    def stop_updates(self):
        for widget in self.widgets.values():
            try:
                if widget.update_timer and hasattr(widget.update_timer, "stop"):
                    widget.update_timer.stop()
                    widget.update_timer.deleteLater()
                    widget.update_timer = None
            except Exception as e:
                print("stop_updates error:", e)

    def restart_updates(self):
        self.stop_updates()
        self.start_updates(self.app)
        if hasattr(self.app, "configure_ticker_timer"):
            self.app.configure_ticker_timer()

    def shutdown(self):
        self.stop_updates()
        for widget in self.widgets.values():
            if hasattr(widget, "close_resources"):
                widget.close_resources()
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.app._widget_executor = None

    def draw_all(self, painter, app):
        raw, arranged = app.get_widget_layout_rects()
        width, height = max(1, app.central_widget.width()), max(1, app.central_widget.height())
        # Publish plain data from the GUI thread for the remote editor.
        app.preview_widget_bounds = {
            "page": app.config.get("active_page", "default"),
            "width": width, "height": height,
            "widgets": {name: {"x": rect.x() / width, "y": rect.y() / height,
                               "width": rect.width() / width, "height": rect.height() / height,
                               "raw_width": raw[name].width() / width, "raw_height": raw[name].height() / height,
                               "raw_x": raw[name].x() / width, "raw_y": raw[name].y() / height,
                               "fit_scale_x": app.get_widget_layout(name).get("fit_scale_x", 1),
                               "fit_scale_y": app.get_widget_layout(name).get("fit_scale_y", 1),
                               "position": {key: app.get_widget_layout(name).get(key)
                                            for key in ("x", "y", "anchor")}}
                        for name, rect in arranged.items() if not rect.isEmpty()},
        }
        for widget_name, target in arranged.items():
            widget = self.widgets.get(widget_name)
            source = raw[widget_name]
            if not widget or target.isEmpty():
                continue
            painter.save()
            try:
                painter.setClipRect(target)
                glass = self.config.get("liquid_glass", False)
                ticker = self.config.get("widget_settings", {}).get(widget_name, {}).get("style") == "Ticker"
                media = isinstance(widget, WeatherRadarWidget) or getattr(widget, "current_photo_path", "")
                month = app.is_month_calendar(widget_name) and getattr(widget, "month_calendar_data", None)
                if glass and not ticker and not media and not month:
                    draw_glass_widget(painter, target, widget, app, source)
                    continue
                if glass and (media or month):
                    painter.setClipPath(panel_path(target), Qt.ClipOperation.IntersectClip)
                if isinstance(widget, WeatherRadarWidget):
                    widget.draw_in_rect(painter, app, target)
                elif month:
                    app.draw_ical_month_widget(painter, widget_name, widget.month_calendar_data, target_rect=target)
                else:
                    painter.save()
                    painter.translate(target.x(), target.y())
                    sx, sy = target.width() / source.width(), target.height() / source.height()
                    if not ticker:
                        sx = sy = min(sx, sy)
                    painter.scale(sx, sy)
                    painter.translate(-source.x(), -source.y())
                    widget.draw(painter, app)
                    painter.restore()
                if glass and (media or month):
                    painter.setClipRect(target)
                    paint_panel(painter, target, self.config, rim_only=True)
            finally:
                painter.restore()
        return arranged
