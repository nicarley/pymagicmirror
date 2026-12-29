import sys
from copy import deepcopy
from html import escape
import json
import os
import secrets
import shutil
import subprocess
import tempfile
import time
import threading
import requests
from datetime import datetime, date, timedelta
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QLabel, QDialog, QVBoxLayout, QListWidget,
    QPushButton, QLineEdit, QCheckBox, QDialogButtonBox, QWidget, QHBoxLayout,
    QMessageBox, QSizePolicy, QTabWidget, QComboBox, QSlider, QColorDialog,
    QListWidgetItem, QScrollArea, QSplitter, QFrame, QGroupBox, QFormLayout,
    QInputDialog, QFileDialog, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QBoxLayout, QMenu
)
from PySide6.QtGui import QImage, QPixmap, QPainter, QColor, QFont, QFontMetrics, QIcon, QFontDatabase, QBrush, QPen, QPalette
from PySide6.QtCore import Qt, QTimer, QPoint, QPointF, QRect, QBuffer, QIODevice, QMutex, QMutexLocker, Signal, QUrl, QThread
from PySide6.QtOpenGLWidgets import QOpenGLWidget
import cv2
import pytz
import certifi
try:
    from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput, QVideoSink
except ImportError:
    QMediaPlayer = None
    QAudioOutput = None
    QVideoSink = None
try:
    import psutil
except ImportError:
    psutil = None
from widget_manager import SESSION, SPORTS_REQUEST_HEADERS, WidgetManager, WIDGET_CLASSES, widget_timezone_name, preview_calendar, collect_ical_feeds
from app_version import APP_VERSION, RELEASE_NOTES
from config_store import ConfigStore
from media_pipeline import FramePipeline, OpenCvMediaBackend, effect_settings
from remote_audio import RECEIVERS, RemoteAudioManager, default_remote_audio_config, normalize_remote_audio_config
import web_server
from widget_layout import arrange_widgets, resize_widget_rect, guided_group_move, arrange_selection, layout_fits, paginate_widgets, wrapped_text_lines, resize_calendar_rect
from youtube_playback import normalize_youtube_url, open_youtube_source, preferred_stream_urls
from weather_radar import RADAR_SOURCES
from widget_layout import glass_frames, layout_frame_signature, saved_widget_frame
from liquid_glass import paint_panel
import calendar

# ensure requests and feedparser see a CA bundle in a bundled app
os.environ.setdefault("SSL_CERT_FILE", certifi.where())
os.environ.setdefault("REQUESTS_CA_BUNDLE", certifi.where())

from interface_theme import DESKTOP_PALETTE, DESKTOP_QSS

CONFIG_FILE = "config.json"

THEME_PRESETS = web_server.THEME_PRESETS
GLASS_TEMPLATE = "Liquid Glass"

WIDGET_DISPLAY_NAMES = {
    "time": "Time",
    "date": "Date",
    "calendar": "Calendar",
    "ical": "iCal",
    "rss": "RSS Feed",
    "weatherforecast": "Weather Forecast",
    "weatherradar": "Weather Radar",
    "worldclock": "World Clock",
    "sports": "Sports",
    "stock": "Stocks",
    "history": "History",
    "countdown": "Countdown",
    "quotes": "Quotes",
    "system": "System",
    "ip": "IP Address",
    "moon": "Moon",
    "commute": "Commute",
    "dailyagenda": "Daily Agenda",
    "photomemories": "Photo Memories",
    "flightboard": "Flight Board",
    "energyprice": "Energy Price",
    "package": "Package Tracker",
    "sunrise": "Sunrise",
    "sunrisesunset": "Sunrise / Sunset",
    "astronomy": "Astronomy",
}

WIDGET_DEFAULT_SETTINGS = {
    "ical": {"feeds": [], "timezone": "", "style": "Agenda", "day_event_limit": 2},
    "commute": {"urls": [], "timezone": "", "commute_minutes": 25, "prep_minutes": 10, "lookahead_hours": 24},
    "dailyagenda": {"urls": [], "timezone": "", "max_events": 6, "days_ahead": 3},
    "photomemories": {
        "source_mode": "folder",
        "single_file": "",
        "folder": "",
        "refresh_minutes": 60,
        "max_name_chars": 45,
        "image_scale": 0.35,
    },
    "rss": {"urls": [], "style": "Normal", "title": "", "article_count": 5, "ticker_speed": 2},
    "weatherforecast": {"location": "Salem, IL", "style": "Normal"},
    "weatherradar": {"source": "national", "refresh_minutes": 5, "image_scale": 0.45},
    "worldclock": {"timezone": "UTC"},
    "sports": {"configs": [], "style": "Normal", "timezone": "UTC", "ticker_speed": 2},
    "stock": {"symbols": ["AAPL", "GOOG"], "api_key": "", "style": "Normal", "ticker_speed": 2},
    "date": {"format": "%A, %B %d, %Y"},
    "countdown": {"name": "New Event", "datetime": ""},
    "history": {"max_width_chars": 50},
    "flightboard": {"flight_number": "", "api_key": ""},
    "energyprice": {"mode": "manual", "manual_price": 0.12, "currency_symbol": "$", "unit": "kWh", "price_url": "", "json_key": ""},
    "package": {"company": "ups", "tracking_number": "", "api_key": ""},
    "sunrise": {"lat": 38.624, "lon": -90.184},
    "sunrisesunset": {"lat": 38.624, "lon": -90.184},
    "astronomy": {"lat": 38.624, "lon": -90.184},
}

WIDGET_REQUIRED_SETTINGS = {
    "sports": ["configs"],
    "ical": ["feeds"],
    "rss": ["urls"],
    "commute": ["urls"],
    "dailyagenda": ["urls"],
    "stock": ["api_key"],
    "flightboard": ["flight_number", "api_key"],
    "package": ["company", "tracking_number", "api_key"],
    "photomemories": ["folder"],
}

WIDGET_CATEGORIES = {
    "time": "Core",
    "date": "Core",
    "calendar": "Calendar",
    "ical": "Calendar",
    "dailyagenda": "Calendar",
    "commute": "Calendar",
    "weatherforecast": "Weather",
    "weatherradar": "Weather",
    "sunrise": "Weather",
    "sunrisesunset": "Weather",
    "astronomy": "Weather",
    "moon": "Weather",
    "rss": "Feeds",
    "history": "Feeds",
    "quotes": "Feeds",
    "sports": "Feeds",
    "stock": "Finance",
    "energyprice": "Finance",
    "worldclock": "Core",
    "countdown": "Core",
    "system": "System",
    "ip": "System",
    "photomemories": "Media",
    "flightboard": "Travel",
    "package": "Travel",
}

WIDGET_REGISTRY = {
    widget_type: {
        "display_name": WIDGET_DISPLAY_NAMES.get(widget_type, widget_type.replace("_", " ").title()),
        "category": WIDGET_CATEGORIES.get(widget_type, "Other"),
        "default_settings": WIDGET_DEFAULT_SETTINGS.get(widget_type, {}),
        "required_settings": WIDGET_REQUIRED_SETTINGS.get(widget_type, []),
        "supports_ticker": widget_type in {"rss", "sports", "stock"},
    }
    for widget_type in WIDGET_DISPLAY_NAMES
}

SPORTS_LEAGUE_OPTIONS = {
    "NFL": "NFL",
    "NBA": "NBA",
    "MLB": "MLB",
    "NHL": "NHL",
    "NCAAF": "College Football",
    "NCAAMB": "Men's College Basketball",
}

SPORTS_TEAM_API_URLS = {
    "NFL": "https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams",
    "NBA": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams",
    "MLB": "https://site.api.espn.com/apis/site/v2/sports/baseball/mlb/teams",
    "NHL": "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/teams",
    "NCAAF": "https://site.api.espn.com/apis/site/v2/sports/football/college-football/teams",
    "NCAAMB": "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/teams",
}
SPORTS_TEAM_CACHE = {}

SPORTS_TEAM_OPTIONS = {
    "NFL": ["ARI", "ATL", "BAL", "BUF", "CAR", "CHI", "CIN", "CLE", "DAL", "DEN", "DET", "GB", "HOU", "IND", "JAX", "KC", "LV", "LAC", "LAR", "MIA", "MIN", "NE", "NO", "NYG", "NYJ", "PHI", "PIT", "SEA", "SF", "TB", "TEN", "WSH"],
    "NBA": ["ATL", "BOS", "BKN", "CHA", "CHI", "CLE", "DAL", "DEN", "DET", "GS", "HOU", "IND", "LAC", "LAL", "MEM", "MIA", "MIL", "MIN", "NO", "NY", "OKC", "ORL", "PHI", "PHX", "POR", "SA", "SAC", "TOR", "UTA", "WSH"],
    "MLB": ["ARI", "ATL", "BAL", "BOS", "CHC", "CIN", "CLE", "COL", "CWS", "DET", "HOU", "KC", "LAA", "LAD", "MIA", "MIL", "MIN", "NYM", "NYY", "ATH", "PHI", "PIT", "SD", "SEA", "SF", "STL", "TB", "TEX", "TOR", "WSH"],
    "NHL": ["ANA", "BOS", "BUF", "CAR", "CBJ", "CGY", "CHI", "COL", "DAL", "DET", "EDM", "FLA", "LA", "MIN", "MTL", "NJ", "NSH", "NYI", "NYR", "OTT", "PHI", "PIT", "SEA", "SJ", "STL", "TB", "TOR", "UTA", "VAN", "VGK", "WPG", "WSH"],
    "NCAAF": ["ALA", "ARK", "AUB", "CLEM", "FLA", "FSU", "GA", "IA", "LSU", "MICH", "ND", "OKLA", "ORE", "OSU", "PSU", "TENN", "TEX", "USC", "WISC"],
    "NCAAMB": ["ARIZ", "ARK", "AUB", "BAY", "CONN", "DUKE", "GONZ", "HOU", "IU", "KU", "UK", "MSU", "UNC", "NOVA", "PUR", "TENN", "UCLA", "WISC"],
}

def format_widget_display_name(widget_name):
    if not widget_name:
        return ""
    if "_" in widget_name:
        base, maybe_index = widget_name.rsplit("_", 1)
        if maybe_index.isdigit():
            return f"{WIDGET_DISPLAY_NAMES.get(base, base.replace('_', ' ').title())} {maybe_index}"
    return widget_name.replace("_", " ").title()

DEFAULT_LAYOUT_PAGES = ["default", "morning", "evening", "work", "photo-frame"]
DEFAULT_SCENE_SCHEDULE = [
    {"name": "Morning", "enabled": False, "start_time": "06:00", "end_time": "09:00", "days": [], "page": "morning", "low_power_mode": False},
    {"name": "Work", "enabled": False, "start_time": "09:00", "end_time": "17:00", "days": ["Mon", "Tue", "Wed", "Thu", "Fri"], "page": "work", "low_power_mode": False},
    {"name": "Evening", "enabled": False, "start_time": "17:00", "end_time": "22:00", "days": [], "page": "evening", "low_power_mode": False},
    {"name": "Night", "enabled": False, "start_time": "22:00", "end_time": "06:00", "days": [], "page": "photo-frame", "low_power_mode": True},
]
MAX_CONFIG_BACKUPS = 10

DESKTOP_COLORS = {
    "light": {
        "canvas": "#f5f5f7", "surface": "#ffffff", "inset": "#f5f5f7",
        "text": "#1d1d1f", "secondary": "#62626b", "border": "#d5d5dc",
        "control_border": "#898992", "hover": "#ededf2", "pressed": "#dedee6",
        "accent": "#0066cc", "accent_hover": "#0055b3", "focus": "#0071e3",
        "selection": "#e6f0ff", "selection_text": "#004b9b",
        "danger": "#b4232f", "danger_surface": "#fff1f2", "danger_hover": "#ffe2e5",
        "disabled": "#86868b",
    },
    "dark": {
        "canvas": "#161618", "surface": "#222225", "inset": "#1b1b1e",
        "text": "#f5f5f7", "secondary": "#b5b5bf", "border": "#414147",
        "control_border": "#7e7e89", "hover": "#323237", "pressed": "#414148",
        "accent": "#0066cc", "accent_hover": "#0055b3", "focus": "#70b5ff",
        "selection": "#263e59", "selection_text": "#d9ebff",
        "danger": "#ffb3b9", "danger_surface": "#40272d", "danger_hover": "#563039",
        "disabled": "#86868f",
    },
}

# Grouped surfaces and semantic colors keep the settings readable in both
# system appearances. The mirror's own configurable palette is independent.
DESKTOP_DIALOG_QSS = """
QDialog { background: @canvas; color: @text; }
QLabel, QCheckBox { color: @text; background: transparent; }
QLabel#mutedLabel, QLabel#contextHeader { color: @secondary; }
QLabel#dialogTitle { font-size: 24pt; font-weight: 600; }
QLabel#sectionTitle { font-size: 13pt; font-weight: 600; }
QLabel#contextHeader { padding: 0 0 4px; }
QWidget#widgetSettingsArea { background: @surface; }
QWidget#settingsPage { background: @canvas; }
QTabWidget::pane {
    background: @canvas;
    border: none;
    border-top: 1px solid @border;
    top: 8px;
}
QTabBar::tab {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 9px;
    color: @secondary;
    margin-right: 4px;
    padding: 10px 16px;
    font-weight: 600;
}
QTabBar::tab:selected {
    background: @selection;
    border-color: @border;
    color: @selection_text;
}
QTabBar::tab:!selected:hover { background: @hover; color: @text; }
QTabBar::tab:selected:focus { border-color: @focus; }
QGroupBox {
    background: @surface;
    border: 1px solid @border;
    border-radius: 14px;
    color: @text;
    font-weight: 600;
    margin-top: 28px;
    padding: 20px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 6px;
    padding: 0 2px;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QListWidget {
    background: @inset;
    border: 1px solid @control_border;
    border-radius: 8px;
    color: @text;
    padding: 8px 12px;
    selection-background-color: @accent;
    selection-color: #ffffff;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { min-height: 22px; }
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {
    color: @disabled; border-color: @border;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus, QListWidget:focus {
    border: 2px solid @focus;
    padding: 7px 11px;
}
QComboBox { padding-right: 28px; }
QComboBox:focus { padding-right: 27px; }
QComboBox::drop-down { border: none; width: 26px; }
QComboBox::down-arrow { image: url(@icons/chevron-down.svg); width: 12px; height: 12px; }
QSpinBox, QDoubleSpinBox { padding-right: 24px; }
QSpinBox::up-button, QDoubleSpinBox::up-button {
    subcontrol-origin: border; subcontrol-position: top right; width: 22px;
    border: none; background: transparent;
}
QSpinBox::down-button, QDoubleSpinBox::down-button {
    subcontrol-origin: border; subcontrol-position: bottom right; width: 22px;
    border: none; background: transparent;
}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { image: url(@icons/chevron-up.svg); width: 10px; height: 10px; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { image: url(@icons/chevron-down.svg); width: 10px; height: 10px; }
QComboBox QAbstractItemView {
    background: @surface; color: @text; border: 1px solid @border;
    selection-background-color: @selection; selection-color: @selection_text;
    padding: 6px; outline: none;
}
QListWidget { background: @surface; border-color: @border; padding: 6px; }
QListWidget:focus { padding: 5px; }
QListWidget::item {
    border: 1px solid transparent;
    border-radius: 9px;
    color: @text;
    padding: 12px;
    margin: 2px 0;
}
QListWidget::item:hover { background: @hover; }
QListWidget::item:selected { background: @selection; color: @selection_text; border-color: @focus; }
QScrollArea { background: transparent; border: none; }
QSplitter::handle { background: @border; }
QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; }
QScrollBar::handle:vertical { background: @control_border; border-radius: 4px; min-height: 32px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QPushButton {
    background: @surface;
    border: 1px solid @control_border;
    border-radius: 9px;
    color: @text;
    font-weight: 600;
    min-height: 22px;
    padding: 8px 16px;
}
QPushButton:hover { background: @hover; }
QPushButton:pressed { background: @pressed; }
QPushButton:focus { border: 2px solid @focus; padding: 7px 15px; }
QPushButton:checked { background: @selection; color: @selection_text; }
QPushButton#primaryButton {
    background: @accent;
    border-color: @accent;
    color: #ffffff;
}
QPushButton#primaryButton:hover { background: @accent_hover; border-color: @accent_hover; }
QPushButton#primaryButton:focus { border-color: @text; }
QPushButton#dangerButton {
    background: @danger_surface;
    border-color: @danger;
    color: @danger;
}
QPushButton#dangerButton:hover { background: @danger_hover; }
QPushButton#dangerButton:focus { border-color: @focus; }
QPushButton:disabled, QPushButton#primaryButton:disabled, QPushButton#dangerButton:disabled {
    background: @inset;
    border-color: @border;
    color: @disabled;
}
QDialogButtonBox QPushButton { min-width: 112px; }
QCheckBox { spacing: 10px; min-height: 28px; }
QCheckBox::indicator {
    width: 20px; height: 20px; border: 1px solid @control_border;
    border-radius: 5px; background: @surface;
}
QCheckBox::indicator:checked { background: @accent; border-color: @accent; image: url(@icons/check.svg); }
QCheckBox::indicator:disabled { background: @inset; border-color: @border; }
QCheckBox:focus { background: @selection; border-radius: 5px; }
QSlider { min-height: 28px; }
QSlider::groove:horizontal {
    background: @border;
    border-radius: 3px;
    height: 6px;
}
QSlider::sub-page:horizontal { background: @accent; border-radius: 3px; }
QSlider::handle:horizontal {
    background: @surface;
    border: 1px solid @control_border;
    border-radius: 11px;
    margin: -8px 0;
    width: 22px;
}
QSlider::handle:horizontal:focus { background: @selection; border: 2px solid @focus; }
QToolTip { background: @surface; color: @text; border: 1px solid @border; padding: 6px; }
"""

OVERLAY_BUTTON_QSS = """
QPushButton {
    background: qlineargradient(x1: 0, y1: 0, x2: 0.2, y2: 1,
        stop: 0 rgba(44, 61, 82, 222), stop: 1 rgba(14, 23, 38, 214));
    border: 1px solid rgba(180, 217, 255, 100);
    border-top-color: rgba(214, 237, 255, 165);
    border-radius: 21px;
    color: #e3f1ff;
    font-size: 11pt;
    font-weight: 600;
    padding: 0 18px;
}
QPushButton:hover {
    background: rgba(53, 79, 108, 235);
    border-color: rgba(255, 255, 255, 180);
}
QPushButton:pressed {
    background: #0055b3;
}
QPushButton:focus { border: 2px solid #70b5ff; }
"""

OVERLAY_BUTTON_ACTIVE_QSS = OVERLAY_BUTTON_QSS + """
QPushButton { background: #0066cc; border-color: #70b5ff; }
QPushButton:hover { background: #0055b3; }
"""


for _mode, _tokens in DESKTOP_PALETTE.items():
    DESKTOP_COLORS[_mode].update(_tokens)
DESKTOP_DIALOG_QSS += DESKTOP_QSS


class DesignDialog(QDialog):
    """Shared native typography and system appearance for desktop settings."""

    def __init__(self, parent=None):
        super().__init__(parent)
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
        font.setPointSizeF(max(11.0, QApplication.font().pointSizeF(), font.pointSizeF()))
        self.setFont(font)
        self.refresh_appearance()
        QApplication.styleHints().colorSchemeChanged.connect(self.refresh_appearance)

    def refresh_appearance(self, *_):
        dark = QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
        colors = DESKTOP_COLORS["dark" if dark else "light"]
        palette = QPalette(self.palette())
        for role, token in {
            QPalette.ColorRole.Window: "canvas", QPalette.ColorRole.WindowText: "text",
            QPalette.ColorRole.Base: "surface", QPalette.ColorRole.AlternateBase: "inset",
            QPalette.ColorRole.Text: "text", QPalette.ColorRole.Button: "surface",
            QPalette.ColorRole.ButtonText: "text", QPalette.ColorRole.PlaceholderText: "secondary",
            QPalette.ColorRole.Highlight: "accent",
        }.items():
            palette.setColor(role, QColor(colors[token]))
        palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
        self.setPalette(palette)
        stylesheet = DESKTOP_DIALOG_QSS
        for token in sorted(colors, key=len, reverse=True):
            stylesheet = stylesheet.replace("@" + token, colors[token])
        icons = os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "ui").replace("\\", "/")
        stylesheet = stylesheet.replace("@icons", icons)
        self.setStyleSheet(stylesheet)


def default_visibility_rules():
    return {
        "enabled": False,
        "start_time": "",
        "end_time": "",
        "days": [],
        "background_modes": [],
    }


def default_layout_meta():
    return {
        "width": 0.18,
        "height": 0.08,
        "fixed_size": False,
        "fit_scale_x": 1.0,
        "fit_scale_y": 1.0,
        "z": 0,
        "locked": False,
        "page": "default",
        "group": "",
        "visibility_rules": default_visibility_rules(),
    }


def install_glass_layout(config):
    """Add an editable mirror page without replacing the user's existing widgets."""
    positions = config["widget_positions"]
    settings = config["widget_settings"]
    page = config["active_page"]
    for position in positions.values():
        frame = position.get("display_frame")
        if isinstance(frame, dict) and frame.get("glass_slot"):
            config["active_page"] = position.get("page", "default")
            return
    if any(p.get("page", "default") == page for p in positions.values()):
        page = GLASS_TEMPLATE
        if page not in config["layout_pages"]:
            config["layout_pages"].append(page)
        config["active_page"] = page
        if any(p.get("page") == page for p in positions.values()):
            return

    def source(kind):
        return next((settings[name] for name in positions
                     if name.startswith(kind + "_") and settings.get(name)), {})

    # Daily Agenda can already use the configured iCal feeds. Keep credentials
    # in one place, and show the local month on mirrors with no calendar feed.
    agenda = {"max_events": 5, "days_ahead": 7}
    feeds = collect_ical_feeds(config, "dailyagenda")
    if not feeds:
        previous = source("dailyagenda")
        agenda["urls"] = deepcopy(previous.get("urls") or previous.get("feeds") or [])
        feeds = agenda["urls"]
    weather = source("weatherforecast")
    sun = source("sunrise") or source("sunrisesunset")
    rss = next((settings[name] for name in positions if name.startswith("rss_")
                and settings.get(name, {}).get("urls")), None)
    slots = {
        "date": ("date", {"format": "%A %d %B"}),
        "time": ("time", {"format": "24h"}),
        "calendar": ("dailyagenda", agenda) if feeds else ("calendar", {}),
        "weather": ("weatherforecast", {"location": weather.get("location", "Salem, IL")}),
        "moon": ("moon", {}),
        "quotes": ("quotes", {}),
        "system": ("system", {}),
        "sun": ("sunrise", {key: sun[key] for key in ("lat", "lon") if key in sun}),
    }
    if rss:
        slots["news"] = ("rss", {"urls": list(rss["urls"]), "title": rss.get("title") or "Headlines",
                                "article_count": 1, "max_width_chars": 150})

    # Seed regular positions for the editor. Until the first manual edit,
    # the saved area follows the viewport instead of a fixed aspect ratio.
    frames = glass_frames(1920, 1080, bool(rss))
    for slot, (kind, overrides) in slots.items():
        index = 1
        while f"{kind}_{index}" in positions:
            index += 1
        name = f"{kind}_{index}"
        settings[name] = deepcopy({**WIDGET_DEFAULT_SETTINGS.get(kind, {}), **overrides})
        rect = frames[slot]
        layout = {**default_layout_meta(), "page": page, "anchor": "nw",
                  "x": rect.x() / 1920, "y": rect.y() / 1080}
        layout["display_frame"] = {"glass_slot": slot, "news": bool(rss),
                                   "signature": layout_frame_signature(layout, settings[name])}
        positions[name] = layout


class BaseMediaBackend:
    backend_name = "none"

    def start(self):
        return True

    def stop(self):
        pass

    def is_open(self):
        return False

    def get_frame(self):
        return None

    def get_pixmap(self):
        return QPixmap()

    def get_fps(self):
        return 0.0

    def get_volume(self):
        return 0

    def set_volume(self, value):
        pass


class QtVideoMediaBackend(BaseMediaBackend):
    backend_name = "qt"

    def __init__(self, source, volume=0):
        self.source = source
        self.volume = int(volume or 0)
        self.player = None
        self.audio = None
        self.video_sink = None
        self.latest_pixmap = QPixmap()
        self.latest_image = QImage()

    def start(self):
        if not (QMediaPlayer and QVideoSink):
            return False
        self.player = QMediaPlayer()
        self.audio = QAudioOutput() if QAudioOutput else None
        if self.audio is not None:
            self.audio.setVolume(max(0.0, min(1.0, self.volume / 100.0)))
            self.player.setAudioOutput(self.audio)
        self.video_sink = QVideoSink()
        self.video_sink.videoFrameChanged.connect(self._on_frame)
        self.player.setVideoSink(self.video_sink)
        self.player.setSource(QUrl.fromLocalFile(self.source))
        self.player.setLoops(QMediaPlayer.Loops.Infinite)
        self.player.play()
        return True

    def _on_frame(self, frame):
        if not frame.isValid():
            return
        image = frame.toImage()
        if image.isNull():
            return
        self.latest_image = image.copy()

    def stop(self):
        if self.player is not None:
            self.player.stop()
        self.player = None
        self.video_sink = None
        self.audio = None
        self.latest_pixmap = QPixmap()
        self.latest_image = QImage()

    def is_open(self):
        return self.player is not None

    def get_pixmap(self):
        return QPixmap.fromImage(self.latest_image)

    def get_image(self):
        return self.latest_image

    def get_volume(self):
        return self.volume

    def set_volume(self, value):
        self.volume = int(max(0, min(100, value)))
        if self.audio is not None:
            self.audio.setVolume(self.volume / 100.0)

class VideoLabel(QOpenGLWidget):
    def __init__(self, main_app, parent=None):
        super().__init__(parent)
        self.main_app = main_app
        self._pixmap = QPixmap()
        self.setAutoFillBackground(False)

    def set_pixmap(self, pixmap):
        self._pixmap = pixmap
        self.update()

    def paintGL(self):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        bg = self.main_app.config.get("background_color", [0, 0, 0])
        background_color = QColor(bg[0], bg[1], bg[2])
        if self._pixmap.isNull() or not self.main_app.is_camera_active():
            painter.fillRect(self.rect(), background_color)
        else:
            self.main_app.draw_background_pixmap(painter, self.rect(), self._pixmap)
            
            # Draw background overlay
            opacity = self.main_app.config.get("background_opacity", 0.0)
            if opacity > 0:
                painter.fillRect(self.rect(), QColor(0, 0, 0, int(opacity * 255)))

        self.main_app.draw_widget_layer(painter)
        painter.end()

class GpuBackgroundWidget(QOpenGLWidget):
    def __init__(self, main_app, parent=None):
        super().__init__(parent)
        self.main_app = main_app
        self._pixmap = QPixmap()
        self.setAutoFillBackground(False)

    def set_pixmap(self, pixmap):
        self._pixmap = pixmap
        self.update()

    def paintGL(self):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        bg = self.main_app.config.get("background_color", [0, 0, 0])
        background_color = QColor(bg[0], bg[1], bg[2])
        if self._pixmap.isNull() or not self.main_app.is_camera_active():
            painter.fillRect(self.rect(), background_color)
        else:
            self.main_app.draw_background_pixmap(painter, self.rect(), self._pixmap)
            opacity = self.main_app.config.get("background_opacity", 0.0)
            if opacity > 0:
                painter.fillRect(self.rect(), QColor(0, 0, 0, int(opacity * 255)))
        painter.end()

class CpuVideoLabel(QLabel):
    def __init__(self, main_app, parent=None):
        super().__init__(parent)
        self.main_app = main_app
        self._pixmap = QPixmap()

    def set_pixmap(self, pixmap):
        self._pixmap = pixmap
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        bg = self.main_app.config.get("background_color", [0, 0, 0])
        background_color = QColor(bg[0], bg[1], bg[2])
        if self._pixmap.isNull() or not self.main_app.is_camera_active():
            painter.fillRect(self.rect(), background_color)
        else:
            self.main_app.draw_background_pixmap(painter, self.rect(), self._pixmap)
            opacity = self.main_app.config.get("background_opacity", 0.0)
            if opacity > 0:
                painter.fillRect(self.rect(), QColor(0, 0, 0, int(opacity * 255)))
        self.main_app.draw_widget_layer(painter)

class OverlayWidget(QWidget):
    def __init__(self, main_app, parent=None):
        super().__init__(parent)
        self.main_app = main_app
        self._overlay_cache = QPixmap()
        self._cache_dirty = True
        self.setAutoFillBackground(False)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)

    def invalidate_cache(self):
        self._cache_dirty = True
        self.update()

    def resizeEvent(self, event):
        self._cache_dirty = True
        super().resizeEvent(event)

    def rebuild_cache(self):
        if self.width() <= 0 or self.height() <= 0:
            self._overlay_cache = QPixmap()
            self._cache_dirty = False
            return
        dpr = max(1.0, self.devicePixelRatioF())
        image = QImage(
            int(self.width() * dpr),
            int(self.height() * dpr),
            QImage.Format.Format_ARGB32_Premultiplied,
        )
        image.setDevicePixelRatio(dpr)
        image.fill(Qt.GlobalColor.transparent)

        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        self.main_app.draw_widget_layer(painter)
        painter.end()

        self._overlay_cache = QPixmap.fromImage(image)
        self._cache_dirty = False

    def paintEvent(self, event):
        if self._cache_dirty:
            self.rebuild_cache()
        painter = QPainter(self)
        if not self._overlay_cache.isNull():
            painter.drawPixmap(0, 0, self._overlay_cache)

class HybridRenderSurface(QWidget):
    def __init__(self, main_app, parent=None):
        super().__init__(parent)
        self.main_app = main_app
        self.background_widget = GpuBackgroundWidget(main_app, self)
        self.overlay_widget = OverlayWidget(main_app, self)
        self.interaction_widget = self.overlay_widget
        self._pixmap = QPixmap()
        self.setAutoFillBackground(False)

    def resizeEvent(self, event):
        rect = self.rect()
        self.background_widget.setGeometry(rect)
        self.overlay_widget.setGeometry(rect)
        self.overlay_widget.raise_()
        super().resizeEvent(event)

    def set_pixmap(self, pixmap):
        self._pixmap = pixmap
        self.background_widget.set_pixmap(pixmap)
        self.overlay_widget.invalidate_cache()

    def update(self):
        self.overlay_widget.invalidate_cache()
        self.background_widget.update()
        super().update()

class OnboardingDialog(DesignDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        self.setWindowTitle("Welcome to Magic Mirror")
        available = self.screen().availableGeometry()
        self.setMinimumWidth(min(560, available.width() - 40))
        self.resize(min(640, available.width() - 40), min(760, available.height() - 60))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 24)
        layout.setSpacing(20)
        title = QLabel("Welcome to MagicMirror")
        title.setObjectName("dialogTitle")
        title.setWordWrap(True)
        layout.addWidget(title)
        subtitle = QLabel("Choose a starting point. You can fine-tune everything in Settings.")
        subtitle.setObjectName("mutedLabel")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        group = QGroupBox("Your mirror")
        form = QFormLayout(group)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setHorizontalSpacing(20)
        form.setVerticalSpacing(14)

        self.theme_combo = QComboBox()
        self.theme_combo.addItems(list(THEME_PRESETS.keys()))
        form.addRow("Theme:", self.theme_combo)

        self.fullscreen_check = QCheckBox("Start in fullscreen")
        self.fullscreen_check.setChecked(True)
        form.addRow("", self.fullscreen_check)

        self.background_combo = QComboBox()
        self.background_combo.addItems(["None", "Camera", "Image", "Video", "YouTube"])
        form.addRow("Background mode:", self.background_combo)

        self.feed_combo = QComboBox()
        self.feed_combo.addItems(["15 Minutes", "30 Minutes", "1 Hour", "2 Hours"])
        self.feed_combo.setCurrentText("1 Hour")
        form.addRow("Feed refresh:", self.feed_combo)

        self.mirror_type_combo = QComboBox()
        self.mirror_type_combo.addItems(["Bathroom", "Hallway", "Bedroom", "Office"])
        form.addRow("Mirror type:", self.mirror_type_combo)

        self.distance_combo = QComboBox()
        self.distance_combo.addItems(["Close", "Medium", "Far"])
        form.addRow("Viewing distance:", self.distance_combo)

        self.room_combo = QComboBox()
        self.room_combo.addItems(["Bedroom", "Kitchen", "Living Room", "Office", "Entryway"])
        form.addRow("Room:", self.room_combo)

        self.template_combo = QComboBox()
        if self.parent and hasattr(self.parent, "get_available_template_names"):
            self.template_combo.addItems(self.parent.get_available_template_names())
        else:
            self.template_combo.addItems([GLASS_TEMPLATE, "Today", "Minimal Clock", "Daily Dashboard", "News Wall"])
        form.addRow("Starter template:", self.template_combo)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(group)
        layout.addWidget(scroll, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Set up mirror")
        buttons.button(QDialogButtonBox.StandardButton.Ok).setObjectName("primaryButton")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def apply(self):
        if not self.parent:
            return
        cfg = self.parent.config
        theme = THEME_PRESETS.get(self.theme_combo.currentText(), THEME_PRESETS["Default"])
        for k, v in theme.items():
            cfg[k] = v
        cfg["fullscreen"] = self.fullscreen_check.isChecked()
        cfg["background_mode"] = self.background_combo.currentText()
        cfg["onboarding_completed"] = True
        feed_map = {
            "15 Minutes": 900000,
            "30 Minutes": 1800000,
            "1 Hour": 3600000,
            "2 Hours": 7200000,
        }
        cfg["feed_refresh_interval_ms"] = feed_map.get(self.feed_combo.currentText(), 3600000)
        distance_scale = {"Close": 1.0, "Medium": 1.15, "Far": 1.3}
        cfg["text_scale_multiplier"] = distance_scale.get(self.distance_combo.currentText(), 1.0)
        cfg["active_page"] = "photo-frame" if self.room_combo.currentText() == "Living Room" else "default"
        self.parent.apply_template(self.template_combo.currentText(), apply_theme=False)

class SettingsDialog(DesignDialog):
    sports_teams_loaded = Signal(str, object, bool)
    calendar_preview_ready = Signal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("settingsDialog")
        self.setWindowTitle("MagicMirror Settings")
        self.parent = parent
        self.original_config = json.loads(json.dumps(parent.config))
        self.config = parent.config
        available = self.screen().availableGeometry()
        self.setMinimumSize(min(860, available.width()), min(560, available.height()))
        self.resize(min(1240, available.width() - 40), min(820, available.height() - 60))
        self._sports_team_requests = set()
        self.sports_teams_loaded.connect(self.on_sports_teams_loaded)
        self.calendar_preview_ready.connect(self.show_calendar_preview)

        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(28, 24, 28, 20)
        self.layout.setSpacing(16)
        title = QLabel("MagicMirror · Display Studio")
        title.setObjectName("dialogTitle")
        self.layout.addWidget(title)
        self.context_header = QLabel()
        self.context_header.setObjectName("contextHeader")
        self.context_header.setWordWrap(True)
        self.context_header.setTextFormat(Qt.TextFormat.PlainText)
        self.layout.addWidget(self.context_header)
        self.tabs = QTabWidget()
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setAccessibleName("Settings categories")
        self.tabs.currentChanged.connect(lambda index: self.setWindowTitle(
            f"{self.tabs.tabText(index)} — MagicMirror Settings"))
        self.settings_body = QHBoxLayout()
        self.settings_body.setSpacing(18)
        self.settings_navigation = QListWidget()
        self.settings_navigation.setObjectName("settingsNavigation")
        self.settings_navigation.setAccessibleName("Settings categories")
        self.settings_navigation.setFixedWidth(max(178, self.fontMetrics().horizontalAdvance("Remote audio") + 42))
        self.settings_body.addWidget(self.settings_navigation)
        self.settings_body.addWidget(self.tabs, 1)
        self.layout.addLayout(self.settings_body, 1)

        self.general_tab = QWidget()
        self.general_layout = QVBoxLayout(self.general_tab)
        self.tabs.addTab(self.general_tab, "General")
        self.setup_general_tab()

        self.appearance_tab = QWidget()
        self.appearance_layout = QVBoxLayout(self.appearance_tab)
        self.tabs.addTab(self.appearance_tab, "Appearance")
        self.setup_appearance_tab()

        self.pages_tab = QWidget()
        self.pages_layout = QVBoxLayout(self.pages_tab)
        self.tabs.addTab(self.pages_tab, "Pages")
        self.setup_pages_tab()

        self.remote_audio_tab = QWidget()
        self.remote_audio_layout = QVBoxLayout(self.remote_audio_tab)
        self.tabs.addTab(self.remote_audio_tab, "Remote Audio")
        self.setup_remote_audio_tab()

        self.widget_tab = QWidget()
        self.widget_layout = QVBoxLayout(self.widget_tab)
        self.tabs.addTab(self.widget_tab, "Widgets")
        self.setup_widget_tab()

        self.issues_tab = QWidget()
        self.issues_layout = QVBoxLayout(self.issues_tab)
        self.tabs.addTab(self.issues_tab, "Issues")
        self.setup_issues_tab()

        self.diagnostics_tab = QWidget()
        self.diagnostics_layout = QVBoxLayout(self.diagnostics_tab)
        self.tabs.addTab(self.diagnostics_tab, "Diagnostics")
        self.setup_diagnostics_tab()

        for label in ("Display", "Appearance", "Pages", "Remote audio", "Widgets", "Issues", "Diagnostics"):
            self.settings_navigation.addItem(label)
        self.settings_navigation.setCurrentRow(self.tabs.currentIndex())
        self.settings_navigation.currentRowChanged.connect(self.tabs.setCurrentIndex)
        self.tabs.currentChanged.connect(self.settings_navigation.setCurrentRow)
        self.update_settings_navigation()

        self.button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.button_box.button(QDialogButtonBox.StandardButton.Save).setText("Save changes")
        self.button_box.button(QDialogButtonBox.StandardButton.Save).setObjectName("primaryButton")
        self.button_box.button(QDialogButtonBox.StandardButton.Cancel).setText("Discard changes")
        self.button_box.button(QDialogButtonBox.StandardButton.Save).setAutoDefault(False)
        self.button_box.button(QDialogButtonBox.StandardButton.Cancel).setAutoDefault(False)
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)
        footer = QHBoxLayout()
        hint = QLabel("Changes preview live. Save to keep them.")
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        footer.addWidget(hint, 1)
        footer.addWidget(self.button_box)
        self.layout.addLayout(footer)
        # Enter in a settings field should not unexpectedly save and close it.
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.refresh_context_header()
        self.tabs.currentChanged.connect(self.refresh_page_tab)

    def refresh_page_tab(self, index):
        if self.tabs.widget(index) == self.pages_tab:
            self.save_current_widget_ui_to_config()
            self.refresh_page_manager()
            self.refresh_context_header()

    def polish_form_layout(self, form_layout):
        form_layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form_layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form_layout.setFormAlignment(Qt.AlignmentFlag.AlignTop)
        form_layout.setHorizontalSpacing(20)
        form_layout.setVerticalSpacing(14)
        form_layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def update_settings_navigation(self):
        # Preserve the tab widget API and keyboard access on compact screens.
        compact = self.width() < max(1000, self.fontMetrics().height() * 50)
        self.settings_navigation.setVisible(not compact)
        self.tabs.tabBar().setVisible(compact)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "settings_navigation"):
            self.update_settings_navigation()
        if hasattr(self, "general_columns"):
            margins = self.layout.contentsMargins()
            content_width = self.width() - margins.left() - margins.right()
            if not self.settings_navigation.isHidden():
                content_width -= self.settings_navigation.width() + self.settings_body.spacing()
            compact = content_width < max(1000, self.fontMetrics().height() * 52)
            self.general_columns.setDirection(
                QBoxLayout.Direction.TopToBottom if compact else QBoxLayout.Direction.LeftToRight)

    def setup_general_tab(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        content.setObjectName("settingsPage")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(10, 16, 10, 18)
        layout.setSpacing(16)
        scroll.setWidget(content)
        self.general_layout.addWidget(scroll)

        # Camera & Display Group
        cam_group = QGroupBox("Camera and display")
        cam_layout = QFormLayout(cam_group)
        self.polish_form_layout(cam_layout)
        
        self.background_mode_combo = QComboBox()
        self.background_mode_combo.addItem("None")
        self.background_mode_combo.addItem("Camera")
        self.background_mode_combo.addItem("Image")
        self.background_mode_combo.addItem("Video")
        self.background_mode_combo.addItem("YouTube")
        
        # Add available cameras
        self.available_cameras = self.parent.detect_available_cameras()
        for i in self.available_cameras:
            self.background_mode_combo.addItem(f"Camera {i}")

        current_mode = self.config.get("background_mode", "Camera")
        current_cam_index = self.config.get("camera_index", 0)
        
        # Set initial selection
        if current_mode == "None":
            self.background_mode_combo.setCurrentText("None")
        elif current_mode == "Image":
            self.background_mode_combo.setCurrentText("Image")
        elif current_mode == "Video":
            self.background_mode_combo.setCurrentText("Video")
        elif current_mode == "YouTube":
            self.background_mode_combo.setCurrentText("YouTube")
        elif current_mode == "Camera":
            if current_cam_index in self.available_cameras:
                self.background_mode_combo.setCurrentText(f"Camera {current_cam_index}")
            else:
                self.background_mode_combo.setCurrentText("Camera") # Fallback

        self.background_mode_combo.currentIndexChanged.connect(self.live_update_background_mode)
        cam_layout.addRow("Background Mode:", self.background_mode_combo)

        # File selection for Image/Video
        file_layout = QHBoxLayout()
        self.background_file_input = QLineEdit()
        self.background_file_input.setText(self.config.get("background_file", ""))
        self.background_load_timer = QTimer(self)
        self.background_load_timer.setSingleShot(True)
        self.background_load_timer.setInterval(600)
        self.background_load_timer.timeout.connect(self.parent.restart_camera)
        self.background_file_input.textChanged.connect(self.live_update_background_file)
        self.browse_button = QPushButton("Browse...")
        self.browse_button.clicked.connect(self.select_background_file)
        file_layout.addWidget(self.background_file_input)
        file_layout.addWidget(self.browse_button)
        
        self.file_row_label = QLabel("File Path / URL:")
        self.file_row_widget = QWidget()
        self.file_row_widget.setLayout(file_layout)
        cam_layout.addRow(self.file_row_label, self.file_row_widget)

        self.youtube_quality_combo = QComboBox()
        self.youtube_quality_combo.addItems(["Best Available", "1080p", "720p", "480p"])
        self.youtube_quality_combo.setCurrentText(self.config.get("youtube_quality", "Best Available"))
        self.youtube_quality_combo.currentTextChanged.connect(self.live_update_youtube_quality)
        self.youtube_quality_label = QLabel("YouTube Quality:")
        cam_layout.addRow(self.youtube_quality_label, self.youtube_quality_combo)
        self.youtube_feedback = QLabel(self.parent.background_status)
        self.youtube_feedback.setObjectName("youtube_playback_status")
        self.youtube_feedback.setWordWrap(True)
        self.parent.background_status_changed.connect(self.youtube_feedback.setText)
        self.youtube_retry_button = QPushButton("Load / retry video")
        self.youtube_retry_button.clicked.connect(self.retry_youtube_video)
        cam_layout.addRow(self.youtube_feedback)
        cam_layout.addRow(self.youtube_retry_button)

        self.mirror_video_check = QCheckBox("Mirror Video")
        self.mirror_video_check.setChecked(self.config.get("mirror_video", False))
        self.mirror_video_check.stateChanged.connect(self.live_update_mirror_video)
        cam_layout.addRow("", self.mirror_video_check)

        self.fullscreen_check = QCheckBox("Start in Fullscreen")
        self.fullscreen_check.setChecked(self.config.get("fullscreen", True))
        self.fullscreen_check.stateChanged.connect(self.live_update_fullscreen)
        cam_layout.addRow("", self.fullscreen_check)

        self.rotation_combo = QComboBox()
        self.rotation_combo.addItems(["0°", "90°", "180°", "270°"])
        current_rot = int(self.config.get("video_rotation", 0)) % 4
        self.rotation_combo.setCurrentIndex(current_rot)
        self.rotation_combo.currentIndexChanged.connect(self.live_update_background_rotation)
        cam_layout.addRow("Background Rotation:", self.rotation_combo)

        self.fit_mode_combo = QComboBox()
        self.fit_mode_combo.addItems(["fill", "fit"])
        self.fit_mode_combo.setCurrentText(self.config.get("background_fit_mode", "fill"))
        self.fit_mode_combo.currentTextChanged.connect(self.live_update_fit_mode)
        cam_layout.addRow("Fit Mode:", self.fit_mode_combo)

        self.blur_spin = QSpinBox()
        self.blur_spin.setRange(0, 31)
        self.blur_spin.setValue(int(self.config.get("background_blur", 0)))
        self.blur_spin.valueChanged.connect(self.live_update_blur)
        cam_layout.addRow("Blur Amount:", self.blur_spin)

        self.brightness_spin = QDoubleSpinBox()
        self.brightness_spin.setRange(0.2, 2.0)
        self.brightness_spin.setSingleStep(0.1)
        self.brightness_spin.setValue(float(self.config.get("background_brightness", 1.0)))
        self.brightness_spin.valueChanged.connect(self.live_update_brightness)
        cam_layout.addRow("Brightness:", self.brightness_spin)

        self.volume_spin = QSpinBox()
        self.volume_spin.setRange(0, 100)
        self.volume_spin.setValue(int(self.config.get("background_volume", 0)))
        self.volume_spin.valueChanged.connect(self.live_update_background_volume)
        cam_layout.addRow("Background Volume:", self.volume_spin)
        
        # Initial UI state update
        self.update_background_ui_state()

        # System Group
        sys_group = QGroupBox("System")
        sys_layout = QFormLayout(sys_group)
        self.polish_form_layout(sys_layout)

        self.refresh_interval_combo = QComboBox()
        self.refresh_intervals = {
            "15 Minutes": 900000, "30 Minutes": 1800000, "1 Hour": 3600000,
            "2 Hours": 7200000, "6 Hours": 21600000, "12 Hours": 43200000, "24 Hours": 86400000,
        }
        self.refresh_interval_combo.addItems(list(self.refresh_intervals.keys()))
        current_interval_ms = self.config.get("feed_refresh_interval_ms", 3600000)
        for name, ms in self.refresh_intervals.items():
            if ms == current_interval_ms:
                self.refresh_interval_combo.setCurrentText(name)
        self.refresh_interval_combo.currentTextChanged.connect(self.live_update_refresh_interval)
        sys_layout.addRow("Feed Refresh:", self.refresh_interval_combo)
        self.timezone_combo = QComboBox()
        self.timezone_combo.addItems(pytz.common_timezones)
        zone = self.config.get("timezone", "US/Central")
        if self.timezone_combo.findText(zone) < 0:
            self.timezone_combo.addItem(zone)
        self.timezone_combo.setCurrentText(zone)
        self.timezone_combo.currentTextChanged.connect(lambda value: self.config.update(timezone=value))
        sys_layout.addRow("Default timezone:", self.timezone_combo)
        
        self.web_server_check = QCheckBox("Enable Web Management")
        self.web_server_check.setChecked(self.config.get("web_server_enabled", False))
        self.web_server_check.stateChanged.connect(self.live_update_web_server)
        sys_layout.addRow("", self.web_server_check)

        self.fps_combo = QComboBox()
        self.fps_combo.addItems(["15", "24", "30", "60"])
        self.fps_combo.setCurrentText(str(self.config.get("camera_fps", 30)))
        self.fps_combo.currentTextChanged.connect(self.live_update_fps)
        sys_layout.addRow("Render FPS:", self.fps_combo)

        self.low_power_check = QCheckBox("Low Power Mode")
        self.low_power_check.setChecked(self.config.get("low_power_mode", False))
        self.low_power_check.stateChanged.connect(self.live_update_low_power)
        sys_layout.addRow("", self.low_power_check)

        self.auto_relaunch_check = QCheckBox("Auto Relaunch on Crash")
        self.auto_relaunch_check.setChecked(self.config.get("auto_relaunch_on_crash", False))
        self.auto_relaunch_check.stateChanged.connect(self.live_update_auto_relaunch)
        sys_layout.addRow("", self.auto_relaunch_check)

        self.snap_check = QCheckBox("Snap Widgets to Grid (Edit Mode)")
        self.snap_check.setChecked(self.config.get("snap_to_grid", True))
        self.snap_check.stateChanged.connect(self.live_update_snap_to_grid)
        sys_layout.addRow("", self.snap_check)

        primary_row = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.general_columns = primary_row
        primary_row.setSpacing(16)
        primary_row.addWidget(cam_group, 3)
        primary_row.addWidget(sys_group, 2)
        layout.addLayout(primary_row)

        # Profiles / Backup Group
        profile_group = QGroupBox("Profiles")
        profile_layout = QFormLayout(profile_group)
        self.polish_form_layout(profile_layout)
        self.profile_name_input = QLineEdit(self.config.get("active_profile_name", "default"))
        profile_layout.addRow("Profile Name:", self.profile_name_input)
        profile_btns = QHBoxLayout()
        self.save_profile_btn = QPushButton("Save Profile")
        self.save_profile_btn.clicked.connect(self.save_profile)
        self.load_profile_btn = QPushButton("Load Profile")
        self.load_profile_btn.clicked.connect(self.load_profile)
        profile_btns.addWidget(self.save_profile_btn)
        profile_btns.addWidget(self.load_profile_btn)
        profile_layout.addRow("", profile_btns)
        layout.addWidget(profile_group)
        recovery = QGroupBox("Backup and restore")
        recovery_layout = QVBoxLayout(recovery)
        notice = QLabel(self.parent.recovery_notice or "Save current settings to a file, or choose a backup to restore. Your current settings will be backed up before restoring.")
        notice.setWordWrap(True)
        recovery_layout.addWidget(notice)
        file_buttons = QHBoxLayout()
        create_button = QPushButton("Create backup…")
        create_button.setObjectName("create_backup_file")
        create_button.clicked.connect(self.create_backup_file)
        file_buttons.addWidget(create_button)
        restore_file_button = QPushButton("Restore backup…")
        restore_file_button.setObjectName("restore_backup_file")
        restore_file_button.clicked.connect(self.restore_backup_file)
        file_buttons.addWidget(restore_file_button)
        recovery_layout.addLayout(file_buttons)
        recovery_layout.addWidget(QLabel("Automatic backups"))
        self.backup_combo = QComboBox()
        self.backup_combo.addItems(self.parent.list_config_backups())
        recovery_layout.addWidget(self.backup_combo)
        restore_button = QPushButton("Restore selected backup")
        restore_button.setEnabled(self.backup_combo.count() > 0)
        restore_button.clicked.connect(self.restore_selected_backup)
        recovery_layout.addWidget(restore_button)
        layout.addWidget(recovery)
        layout.addStretch()

    def create_backup_file(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Create backup", self.parent.backup_filename(), "MagicMirror backup (*.json)")
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += ".json"
        try:
            self.save_current_widget_ui_to_config()
            self.parent.export_config_backup(path)
        except (OSError, ValueError, TypeError) as error:
            QMessageBox.warning(self, "Backup failed", str(error))
            return
        QMessageBox.information(self, "Backup created", f"Your settings backup was saved to:\n{path}")

    def restore_backup_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Restore backup", "", "MagicMirror backup (*.json);;All files (*)")
        if not path:
            return
        try:
            candidate = self.parent.read_config_backup_file(path)
        except (OSError, ValueError, TypeError):
            QMessageBox.warning(self, "Backup unavailable", "This file is not a valid MagicMirror settings backup. Your settings have not changed.")
            return
        self.confirm_backup_restore(candidate, os.path.basename(path))

    def restore_selected_backup(self):
        name = self.backup_combo.currentText()
        try:
            candidate = self.parent.validate_config_backup(self.parent.config_store().read_backup(name))
        except (OSError, ValueError, TypeError):
            QMessageBox.warning(self, "Backup unavailable", "This backup could not be read. Choose another backup.")
            return
        self.confirm_backup_restore(candidate, name)

    def confirm_backup_restore(self, candidate, name):
        count = len(candidate.get("widget_positions", {}))
        if QMessageBox.question(self, "Restore settings", f"Restore {name} with {count} widgets? Current settings will be backed up first.") != QMessageBox.StandardButton.Yes:
            return
        try:
            self.save_current_widget_ui_to_config()
            self.parent.restore_config_data(candidate, name)
        except (OSError, ValueError, TypeError) as error:
            QMessageBox.warning(self, "Restore failed", str(error))
            return
        QDialog.accept(self)

    def setup_appearance_tab(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        content.setObjectName("settingsPage")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(10, 16, 10, 18)
        layout.setSpacing(16)
        scroll.setWidget(content)
        self.appearance_layout.addWidget(scroll)

        app_group = QGroupBox("Appearance")
        app_layout = QFormLayout(app_group)
        self.polish_form_layout(app_layout)

        self.font_combo = QComboBox()
        self.font_combo.addItems(QFontDatabase.families())
        self.font_combo.setCurrentText(self.config.get("font_family", "Helvetica"))
        self.font_combo.currentTextChanged.connect(self.live_update_font)
        app_layout.addRow("Font Family:", self.font_combo)

        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(0, 100)
        self.opacity_slider.setValue(int(self.config.get("background_opacity", 0.0) * 100))
        self.opacity_slider.valueChanged.connect(self.live_update_opacity)
        app_layout.addRow("Background Dimming:", self.opacity_slider)

        self.text_size_slider = QSlider(Qt.Orientation.Horizontal)
        self.text_size_slider.setRange(50, 200)
        self.text_size_slider.setValue(int(self.config.get("text_scale_multiplier", 1.0) * 100))
        self.text_size_slider.valueChanged.connect(self.live_update_text_size)
        app_layout.addRow("Global Text Size:", self.text_size_slider)

        self.hide_widget_outlines_check = QCheckBox("Hide widget outlines")
        self.hide_widget_outlines_check.setObjectName("hide_widget_outlines_check")
        self.hide_widget_outlines_check.setChecked(self.config.get("hide_widget_outlines", False))
        self.hide_widget_outlines_check.setToolTip("Hide widget borders during normal display. Selection guides remain available in Edit layout.")
        self.hide_widget_outlines_check.toggled.connect(self.live_update_widget_outlines)
        app_layout.addRow(self.hide_widget_outlines_check)
        layout.addWidget(app_group)

        theme_group = QGroupBox("Themes")
        theme_layout = QFormLayout(theme_group)
        self.polish_form_layout(theme_layout)

        colors_layout = QHBoxLayout()
        colors_layout.setSpacing(10)
        self.text_color_button = QPushButton("Text Color")
        self.text_color_button.clicked.connect(self.open_text_color_picker)
        colors_layout.addWidget(self.text_color_button)

        self.shadow_color_button = QPushButton("Shadow Color")
        self.shadow_color_button.clicked.connect(self.open_shadow_color_picker)
        colors_layout.addWidget(self.shadow_color_button)

        self.background_color_button = QPushButton("Background Color")
        self.background_color_button.clicked.connect(self.open_background_color_picker)
        colors_layout.addWidget(self.background_color_button)
        theme_layout.addRow("Theme Colors:", colors_layout)

        self.theme_combo = QComboBox()
        self.theme_combo.addItems(list(THEME_PRESETS.keys()))
        self.theme_combo.setPlaceholderText("Choose a preset")
        self.theme_combo.setCurrentIndex(-1)
        self.theme_combo.currentTextChanged.connect(self.live_update_theme_preset)
        theme_layout.addRow("Theme Preset:", self.theme_combo)

        self.accessibility_combo = QComboBox()
        self.accessibility_combo.addItems([
            "Standard",
            "Large Text",
            "High Contrast",
            "Large + High Contrast",
            "Night Mode",
            "Matrix Mode"
        ])
        self.accessibility_combo.currentTextChanged.connect(self.live_update_accessibility)
        theme_layout.addRow("Readability Preset:", self.accessibility_combo)
        layout.addWidget(theme_group)
        layout.addStretch()

    def setup_pages_tab(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        content.setObjectName("settingsPage")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(10, 16, 10, 18)
        layout.setSpacing(16)
        scroll.setWidget(content)
        self.pages_layout.addWidget(scroll)

        page_group = QGroupBox("Pages")
        page_layout = QVBoxLayout(page_group)
        active_row = QHBoxLayout()
        active_row.addWidget(QLabel("Active Page:"))
        self.active_page_combo = QComboBox()
        self.active_page_combo.setEditable(False)
        self.active_page_combo.currentTextChanged.connect(self.live_update_active_page)
        active_row.addWidget(self.active_page_combo, 1)
        page_layout.addLayout(active_row)

        self.page_list = QListWidget()
        self.page_list.currentItemChanged.connect(self.update_page_detail)
        page_layout.addWidget(self.page_list)

        page_btn_row = QHBoxLayout()
        self.set_active_page_btn = QPushButton("Set Active")
        self.set_active_page_btn.clicked.connect(self.set_selected_page_active)
        page_btn_row.addWidget(self.set_active_page_btn)
        self.add_page_btn = QPushButton("Add Page")
        self.add_page_btn.clicked.connect(self.add_page)
        page_btn_row.addWidget(self.add_page_btn)
        self.remove_page_btn = QPushButton("Remove Page")
        self.remove_page_btn.clicked.connect(self.remove_selected_page)
        page_btn_row.addWidget(self.remove_page_btn)
        page_layout.addLayout(page_btn_row)
        readable = QPushButton("Spread active page across readable pages")
        readable.setToolTip("Restore natural widget sizes and place crowded widgets on additional pages. Undo is available in Edit layout.")
        def spread_pages():
            self.save_current_widget_ui_to_config()
            message = self.parent.spread_readable_pages()
            self.refresh_widget_list(save_current=False)
            self.refresh_page_manager()
            QMessageBox.information(self, "Readable pages", message)
        readable.clicked.connect(spread_pages)
        page_layout.addWidget(readable)
        layout.addWidget(page_group)

        group_group = QGroupBox("Widget Groups")
        group_layout = QVBoxLayout(group_group)
        self.group_list = QListWidget()
        group_layout.addWidget(self.group_list)
        group_btn_row = QHBoxLayout()
        self.move_group_btn = QPushButton("Move Group to Active Page")
        self.move_group_btn.clicked.connect(self.move_selected_group_to_active_page)
        group_btn_row.addWidget(self.move_group_btn)
        group_layout.addLayout(group_btn_row)
        layout.addWidget(group_group)

        template_group = QGroupBox("Layout Templates")
        template_group_layout = QVBoxLayout(template_group)
        template_note = QLabel("Liquid Glass opens a responsive layout on a separate page if this one is in use. Other built-in templates add widgets here. Saved templates restore all pages.")
        template_note.setWordWrap(True)
        template_group_layout.addWidget(template_note)

        template_row = QHBoxLayout()
        self.template_combo = QComboBox()
        template_row.addWidget(self.template_combo, 1)
        self.apply_template_btn = QPushButton("Apply Template")
        self.apply_template_btn.clicked.connect(self.apply_selected_template)
        template_row.addWidget(self.apply_template_btn)
        template_group_layout.addLayout(template_row)

        save_template_row = QHBoxLayout()
        self.save_template_btn = QPushButton("Save Current as Template")
        self.save_template_btn.clicked.connect(self.save_current_as_template)
        save_template_row.addWidget(self.save_template_btn)
        self.remove_template_btn = QPushButton("Remove Template")
        self.remove_template_btn.clicked.connect(self.remove_selected_template)
        save_template_row.addWidget(self.remove_template_btn)
        template_group_layout.addLayout(save_template_row)
        layout.addWidget(template_group)

        scene_group = QGroupBox("Scene Scheduler")
        scene_layout = QVBoxLayout(scene_group)
        self.scene_schedule_check = QCheckBox("Enable Scene Scheduler")
        self.scene_schedule_check.setChecked(self.config.get("scene_schedule_enabled", False))
        self.scene_schedule_check.stateChanged.connect(self.live_update_scene_schedule_enabled)
        scene_layout.addWidget(self.scene_schedule_check)
        schedule_note = QLabel("Schedules use the application timezone. For overnight rules, choose the day the rule starts. While enabled, the matching rule controls the displayed page.")
        schedule_note.setWordWrap(True)
        scene_layout.addWidget(schedule_note)
        self.scene_rule_list = QListWidget()
        self.scene_rule_list.currentItemChanged.connect(self.populate_scene_rule_form)
        scene_layout.addWidget(self.scene_rule_list)

        scene_form_group = QGroupBox("Selected Rule")
        scene_form_layout = QFormLayout(scene_form_group)
        self.polish_form_layout(scene_form_layout)
        self.scene_rule_enabled_check = QCheckBox("Enabled")
        scene_form_layout.addRow("", self.scene_rule_enabled_check)
        self.scene_rule_name_input = QLineEdit()
        scene_form_layout.addRow("Name:", self.scene_rule_name_input)
        time_row = QHBoxLayout()
        self.scene_rule_start_combo = QComboBox()
        self.scene_rule_start_combo.setEditable(True)
        self.scene_rule_end_combo = QComboBox()
        self.scene_rule_end_combo.setEditable(True)
        for combo in (self.scene_rule_start_combo, self.scene_rule_end_combo):
            combo.addItems([f"{hour:02d}:{minute:02d}" for hour in range(24) for minute in (0, 15, 30, 45)])
        time_row.addWidget(self.scene_rule_start_combo)
        time_row.addWidget(QLabel("to"))
        time_row.addWidget(self.scene_rule_end_combo)
        scene_form_layout.addRow("Time:", time_row)
        days_widget = QWidget()
        days_layout = QHBoxLayout(days_widget)
        days_layout.setContentsMargins(0, 0, 0, 0)
        self.scene_day_checks = []
        for day in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"):
            check = QCheckBox(day)
            self.scene_day_checks.append(check)
            days_layout.addWidget(check)
        scene_form_layout.addRow("Days:", days_widget)
        self.scene_rule_page_combo = QComboBox()
        self.scene_rule_page_combo.setEditable(False)
        scene_form_layout.addRow("Page:", self.scene_rule_page_combo)
        self.scene_rule_low_power_check = QCheckBox("Use low power mode")
        scene_form_layout.addRow("", self.scene_rule_low_power_check)
        scene_form_btn_row = QHBoxLayout()
        self.save_scene_rule_btn = QPushButton("Save Rule")
        self.save_scene_rule_btn.clicked.connect(self.save_selected_scene_rule_form)
        scene_form_btn_row.addWidget(self.save_scene_rule_btn)
        self.add_scene_rule_btn = QPushButton("Add Rule")
        self.add_scene_rule_btn.clicked.connect(self.add_scene_rule)
        scene_form_btn_row.addWidget(self.add_scene_rule_btn)
        self.remove_scene_rule_btn = QPushButton("Remove Rule")
        self.remove_scene_rule_btn.clicked.connect(self.remove_selected_scene_rule)
        scene_form_btn_row.addWidget(self.remove_scene_rule_btn)
        scene_form_layout.addRow("", scene_form_btn_row)
        scene_layout.addWidget(scene_form_group)

        scene_quick_btn_row = QHBoxLayout()
        self.scene_rule_active_page_btn = QPushButton("Use Active Page")
        self.scene_rule_active_page_btn.clicked.connect(self.set_selected_scene_rule_to_active_page)
        scene_quick_btn_row.addWidget(self.scene_rule_active_page_btn)
        scene_layout.addLayout(scene_quick_btn_row)
        self.scene_schedule_editor = QPlainTextEdit()
        self.scene_schedule_editor.setPlainText(json.dumps(self.config.get("scene_schedule", DEFAULT_SCENE_SCHEDULE), indent=2))
        self.scene_schedule_editor.setMinimumHeight(170)
        self.scene_schedule_editor.setVisible(False)
        scene_layout.addWidget(self.scene_schedule_editor)
        scene_btn_row = QHBoxLayout()
        self.toggle_advanced_schedule_btn = QPushButton("Show Advanced JSON")
        self.toggle_advanced_schedule_btn.clicked.connect(self.toggle_scene_schedule_json)
        scene_btn_row.addWidget(self.toggle_advanced_schedule_btn)
        self.apply_scene_schedule_btn = QPushButton("Apply JSON")
        self.apply_scene_schedule_btn.clicked.connect(self.apply_scene_schedule_editor)
        self.apply_scene_schedule_btn.setVisible(False)
        scene_btn_row.addWidget(self.apply_scene_schedule_btn)
        self.reset_scene_schedule_btn = QPushButton("Reset Defaults")
        self.reset_scene_schedule_btn.clicked.connect(self.reset_scene_schedule_defaults)
        scene_btn_row.addWidget(self.reset_scene_schedule_btn)
        scene_layout.addLayout(scene_btn_row)
        layout.addWidget(scene_group)

        self.page_detail_label = QLabel()
        self.page_detail_label.setWordWrap(True)
        layout.addWidget(self.page_detail_label)
        layout.addStretch()

        self.refresh_page_manager()
        self.refresh_template_choices()
        self.refresh_scene_rule_list()

    def setup_remote_audio_tab(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        content.setObjectName("settingsPage")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(10, 16, 10, 18)
        layout.setSpacing(16)
        scroll.setWidget(content)
        self.remote_audio_layout.addWidget(scroll)

        intro = QLabel("Let devices on the same local network play through this computer's default speakers. "
                       "The receiver programs must be installed on this computer.")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.remote_audio_controls = {}
        for kind, title, program in (("airplay", "AirPlay", "uxplay"),
                                     ("cast", "Google Cast (experimental)", "openchromecast")):
            group = QGroupBox(title)
            form = QFormLayout(group)
            self.polish_form_layout(form)
            enabled = QCheckBox(f"Allow {title} audio")
            name = QLineEdit()
            name.setMaxLength(64)
            name.setPlaceholderText("Magic Mirror")
            executable = QLineEdit()
            executable.setPlaceholderText(f"Path to {program}.exe, or leave blank if it is on PATH")
            executable.setAccessibleName(f"{title} receiver executable")
            browse = QPushButton("Browse…")
            browse.clicked.connect(lambda _checked=False, selected=kind: self.browse_remote_audio_executable(selected))
            path_row = QWidget()
            path_layout = QHBoxLayout(path_row)
            path_layout.setContentsMargins(0, 0, 0, 0)
            path_layout.addWidget(executable, 1)
            path_layout.addWidget(browse)
            status = QLabel()
            status.setWordWrap(True)
            status.setTextFormat(Qt.TextFormat.PlainText)
            form.addRow(enabled)
            form.addRow("Name shown to devices:", name)
            form.addRow("Receiver program:", path_row)
            form.addRow("Status:", status)
            note = QLabel(
                "Receives audio from Apple devices through UxPlay. Mirrored video stays hidden."
                if kind == "airplay" else
                "PC Cast receiving is experimental. VLC for Android has been verified; many Google apps reject PC receivers."
            )
            note.setWordWrap(True)
            form.addRow(note)
            downloads = QLabel("<br>".join(
                f'<a href="{escape(link["url"], quote=True)}">{escape(link["label"])}</a>'
                for link in RECEIVERS[kind]["links"]))
            downloads.setObjectName(f"{kind}_download_links")
            downloads.setWordWrap(True)
            downloads.setTextFormat(Qt.TextFormat.RichText)
            downloads.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            downloads.setOpenExternalLinks(True)
            downloads.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            form.addRow("Get the receiver:", downloads)
            setup_note = QLabel(RECEIVERS[kind]["setup_note"])
            setup_note.setWordWrap(True)
            form.addRow(setup_note)
            self.remote_audio_controls[kind] = (enabled, name, executable, status)
            enabled.toggled.connect(self.live_update_remote_audio)
            name.editingFinished.connect(self.live_update_remote_audio)
            executable.editingFinished.connect(self.live_update_remote_audio)
            layout.addWidget(group)

        self.refresh_remote_audio_controls()
        refresh = QPushButton("Refresh receiver status")
        refresh.clicked.connect(self.refresh_remote_audio_status)
        layout.addWidget(refresh)
        layout.addStretch()
        self.remote_audio_timer = QTimer(self)
        self.remote_audio_timer.timeout.connect(self.refresh_remote_audio_status)
        self.remote_audio_timer.start(3000)
        self.finished.connect(self.remote_audio_timer.stop)

    def refresh_remote_audio_controls(self):
        settings = normalize_remote_audio_config(self.config.get("remote_audio"))
        for kind, (enabled, name, executable, _status) in self.remote_audio_controls.items():
            for control, value in ((enabled, settings[f"{kind}_enabled"]),
                                   (name, settings[f"{kind}_name"]),
                                   (executable, settings[f"{kind}_executable"])):
                control.blockSignals(True)
                control.setChecked(value) if isinstance(control, QCheckBox) else control.setText(value)
                control.blockSignals(False)
        self.refresh_remote_audio_status()

    def live_update_remote_audio(self, *_):
        settings = normalize_remote_audio_config(self.config.get("remote_audio"))
        for kind, (enabled, name, executable, _status) in self.remote_audio_controls.items():
            settings[f"{kind}_enabled"] = enabled.isChecked()
            settings[f"{kind}_name"] = name.text()
            settings[f"{kind}_executable"] = executable.text()
        self.config["remote_audio"] = normalize_remote_audio_config(settings)
        self.parent.remote_audio_manager.apply(self.config["remote_audio"])
        self.refresh_remote_audio_status()

    def browse_remote_audio_executable(self, kind):
        path, _ = QFileDialog.getOpenFileName(self, "Choose receiver program", "", "Programs (*.exe);;All files (*)")
        if path:
            self.remote_audio_controls[kind][2].setText(path)
            self.live_update_remote_audio()

    def refresh_remote_audio_status(self):
        statuses = self.parent.remote_audio_manager.status()
        for kind, (_enabled, _name, _executable, label) in self.remote_audio_controls.items():
            state = statuses[kind]
            label.setText(f"{state['state'].title()}: {state['detail']}")

    def setup_diagnostics_tab(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        content.setObjectName("settingsPage")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(10, 16, 10, 18)
        layout.setSpacing(16)
        scroll.setWidget(content)
        self.diagnostics_layout.addWidget(scroll)

        release = QGroupBox(f"Version {APP_VERSION}")
        release_layout = QVBoxLayout(release)
        notes = QLabel("\n".join("• " + item for item in RELEASE_NOTES))
        notes.setWordWrap(True)
        release_layout.addWidget(notes)
        layout.addWidget(release)
        diag_group = QGroupBox("Diagnostics")
        diag_layout = QVBoxLayout(diag_group)
        self.diag_label = QLabel()
        self.diag_label.setWordWrap(True)
        diag_layout.addWidget(self.diag_label)
        self.refresh_diag_btn = QPushButton("Refresh Diagnostics")
        self.refresh_diag_btn.clicked.connect(self.refresh_diagnostics)
        diag_layout.addWidget(self.refresh_diag_btn)
        layout.addWidget(diag_group)
        self.refresh_diagnostics()
        layout.addStretch()

    def setup_issues_tab(self):
        layout = self.issues_layout
        layout.setContentsMargins(10, 16, 10, 18)
        layout.setSpacing(16)
        self.issues_summary_label = QLabel()
        self.issues_summary_label.setWordWrap(True)
        layout.addWidget(self.issues_summary_label)
        self.issues_list = QListWidget()
        self.issues_list.currentItemChanged.connect(self.update_issue_detail)
        layout.addWidget(self.issues_list)
        self.issue_detail_label = QLabel()
        self.issue_detail_label.setWordWrap(True)
        layout.addWidget(self.issue_detail_label)
        issue_btn_row = QHBoxLayout()
        self.fix_issue_btn = QPushButton("Fix Selected Issue")
        self.fix_issue_btn.clicked.connect(self.fix_selected_issue)
        issue_btn_row.addWidget(self.fix_issue_btn)
        self.refresh_issues_btn = QPushButton("Refresh Issues")
        self.refresh_issues_btn.clicked.connect(self.refresh_issues)
        issue_btn_row.addWidget(self.refresh_issues_btn)
        layout.addLayout(issue_btn_row)
        self.refresh_issues()

    def refresh_context_header(self):
        if not hasattr(self, "context_header"):
            return
        active_page = self.config.get("active_page", "default")
        current_scene = self.parent.current_scene_name or "Manual"
        visible_count = sum(1 for name in self.parent.get_sorted_widget_names() if self.parent.widget_is_visible(name))
        issue_count = len(self.parent.collect_user_issues()) if hasattr(self.parent, "collect_user_issues") else 0
        next_scene = self.parent.get_next_scene_summary() if hasattr(self.parent, "get_next_scene_summary") else "No upcoming scheduled scene"
        status = f"{issue_count} issue{'s' if issue_count != 1 else ''} to review" if issue_count else "All systems ready"
        self.context_header.setText(
            f"Page: {active_page}  ·  {visible_count} visible widget{'s' if visible_count != 1 else ''}  ·  {status}"
        )
        self.context_header.setToolTip(f"Scene: {current_scene}\nNext: {next_scene}")

    def refresh_issues(self):
        if not hasattr(self, "issues_list"):
            return
        issues = self.parent.collect_user_issues()
        self.issues_list.clear()
        for issue in issues:
            item = QListWidgetItem(issue.get("title", "Issue"))
            item.setData(Qt.ItemDataRole.UserRole, issue)
            self.issues_list.addItem(item)
        if issues:
            self.issues_summary_label.setText(f"{len(issues)} issue{'s' if len(issues) != 1 else ''} need attention.")
            self.issues_list.setCurrentRow(0)
        else:
            self.issues_summary_label.setText("No issues found. The mirror looks ready.")
            self.issue_detail_label.setText("")
        self.refresh_context_header()

    def update_issue_detail(self):
        item = self.issues_list.currentItem() if hasattr(self, "issues_list") else None
        if not item:
            self.issue_detail_label.setText("")
            return
        issue = item.data(Qt.ItemDataRole.UserRole)
        self.issue_detail_label.setText(f"{issue.get('detail', '')}\n\nSuggested fix: {issue.get('fix_label', 'Review settings')}")

    def fix_selected_issue(self):
        item = self.issues_list.currentItem() if hasattr(self, "issues_list") else None
        if not item:
            return
        issue = item.data(Qt.ItemDataRole.UserRole)
        target = issue.get("target", "")
        action = issue.get("action", "")
        if action == "open_widget" and target:
            self.tabs.setCurrentWidget(self.widget_tab)
            for i in range(self.widget_list.count()):
                list_item = self.widget_list.item(i)
                if list_item.data(Qt.ItemDataRole.UserRole) == target:
                    self.widget_list.setCurrentItem(list_item)
                    break
        elif action == "open_pages":
            self.tabs.setCurrentWidget(self.pages_tab)
        elif action == "open_general":
            self.tabs.setCurrentWidget(self.general_tab)
        else:
            self.tabs.setCurrentWidget(self.diagnostics_tab)

    def add_ticker_speed_row(self, settings, add_row):
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setObjectName("ticker_speed_slider")
        slider.setRange(1, 10)
        slider.setValue(int(settings.get("ticker_speed", 2)))
        slider.valueChanged.connect(self.save_current_widget_ui_to_config)
        add_row("Ticker Speed:", slider)

    def open_text_color_picker(self):
        c = self.config.get("text_color", [255, 255, 255])
        current_color = QColor(c[0], c[1], c[2])
        color = QColorDialog.getColor(current_color, self)
        if color.isValid():
            self.config["text_color"] = [color.red(), color.green(), color.blue()]
            self.parent.central_widget.update()

    def open_shadow_color_picker(self):
        c = self.config.get("text_shadow_color", [0, 0, 0])
        current_color = QColor(c[0], c[1], c[2])
        color = QColorDialog.getColor(current_color, self)
        if color.isValid():
            self.config["text_shadow_color"] = [color.red(), color.green(), color.blue()]
            self.parent.central_widget.update()

    def open_background_color_picker(self):
        c = self.config.get("background_color", [0, 0, 0])
        current_color = QColor(c[0], c[1], c[2])
        color = QColorDialog.getColor(current_color, self)
        if color.isValid():
            self.config["background_color"] = [color.red(), color.green(), color.blue()]
            self.parent.central_widget.update()

    def live_update_camera(self, index):
        self.live_update_background_mode(index)

    def live_update_background_mode(self, index):
        self.background_load_timer.stop()
        text = self.background_mode_combo.currentText()
        
        if text == "None":
            self.config["background_mode"] = "None"
        elif text == "Image":
            self.config["background_mode"] = "Image"
        elif text == "Video":
            self.config["background_mode"] = "Video"
        elif text == "YouTube":
            self.config["background_mode"] = "YouTube"
        elif text.startswith("Camera"):
            self.config["background_mode"] = "Camera"
            try:
                cam_idx = int(text.split(" ")[1])
                self.config["camera_index"] = cam_idx
            except (IndexError, ValueError):
                pass
        
        self.update_background_ui_state()
        self.parent.restart_camera()

    def update_background_ui_state(self):
        mode = self.config.get("background_mode", "Camera")
        show_file = mode in ["Image", "Video", "YouTube"]
        self.file_row_label.setVisible(show_file)
        self.file_row_widget.setVisible(show_file)
        self.browse_button.setVisible(mode != "YouTube") # No browse for YouTube
        self.youtube_quality_label.setVisible(mode == "YouTube")
        self.youtube_quality_combo.setVisible(mode == "YouTube")
        self.youtube_feedback.setVisible(mode == "YouTube")
        self.youtube_retry_button.setVisible(mode == "YouTube")
        
        if mode == "YouTube":
            self.background_file_input.setPlaceholderText("Enter YouTube URL")
        else:
            self.background_file_input.setPlaceholderText("Path to file")

    def select_background_file(self):
        mode = self.config.get("background_mode", "Image")
        if mode == "Image":
            file_path, _ = QFileDialog.getOpenFileName(self, "Select Image", "", "Images (*.png *.jpg *.jpeg *.bmp)")
        elif mode == "Video":
            file_path, _ = QFileDialog.getOpenFileName(self, "Select Video", "", "Videos (*.mp4 *.avi *.mkv *.mov)")
        else:
            return

        if file_path:
            self.background_file_input.setText(file_path)
            self.config["background_file"] = file_path
            self.parent.restart_camera()

    def live_update_background_file(self, text):
        self.background_load_timer.stop()
        self.config["background_file"] = text.strip()
        if self.config.get("background_mode") == "YouTube":
            self.parent.frame_pipeline.invalidate()
            try:
                normalize_youtube_url(text)
            except ValueError as error:
                self.youtube_feedback.setText(str(error))
                return
            self.youtube_feedback.setText("Ready to load YouTube video…")
            self.background_load_timer.start()
        elif os.path.isfile(text.strip()):
            self.background_load_timer.start()

    def retry_youtube_video(self):
        self.background_load_timer.stop()
        self.parent.restart_camera()

    def live_update_youtube_quality(self, text):
        self.config["youtube_quality"] = text
        if self.config.get("background_mode") == "YouTube":
            self.live_update_background_file(self.config.get("background_file", ""))

    def live_update_mirror_video(self, state):
        self.config["mirror_video"] = self.mirror_video_check.isChecked()
        self.parent.refresh_background_effects()

    def live_update_background_rotation(self, index):
        self.config["video_rotation"] = int(index) % 4
        self.parent.refresh_background_effects()

    def live_update_fit_mode(self, text):
        self.config["background_fit_mode"] = text
        self.parent.central_widget.update()

    def live_update_blur(self, value):
        self.config["background_blur"] = int(value)
        self.parent.refresh_background_effects()

    def live_update_brightness(self, value):
        self.config["background_brightness"] = float(value)
        self.parent.refresh_background_effects()

    def live_update_background_volume(self, value):
        self.config["background_volume"] = int(value)
        if self.parent.media_backend is not None:
            self.parent.media_backend.set_volume(int(value))

    def live_update_fullscreen(self, state):
        is_fullscreen = self.fullscreen_check.isChecked()
        self.config["fullscreen"] = is_fullscreen
        self.parent.set_fullscreen(is_fullscreen)

    def live_update_font(self, font_family):
        self.config["font_family"] = font_family
        self.parent.central_widget.update()

    def live_update_opacity(self, value):
        self.config["background_opacity"] = value / 100.0
        self.parent.central_widget.update()

    def live_update_widget_outlines(self, hidden):
        self.config["hide_widget_outlines"] = bool(hidden)
        self.parent.invalidate_text_overlay()
        self.parent.central_widget.update()

    def live_update_text_size(self, value):
        self.config["text_scale_multiplier"] = value / 100.0
        self.parent.central_widget.update()

    def live_update_refresh_interval(self, text):
        self.config["feed_refresh_interval_ms"] = self.refresh_intervals[text]
        self.parent.widget_manager.restart_updates()

    def live_update_web_server(self, state):
        is_enabled = self.web_server_check.isChecked()
        self.config["web_server_enabled"] = is_enabled
        if is_enabled:
            self.parent.start_web_server()
        else:
            self.parent.stop_web_server()

    def live_update_theme_preset(self, name):
        preset = THEME_PRESETS.get(name)
        if not preset:
            return
        self.config.update(liquid_glass=False)
        self.config.update(preset)
        self.sync_appearance_controls()
        self.parent.invalidate_text_overlay()
        self.parent.central_widget.update()

    def sync_appearance_controls(self):
        self.font_combo.setCurrentText(self.config["font_family"])
        self.hide_widget_outlines_check.setChecked(self.config.get("hide_widget_outlines", False))
        self.opacity_slider.setValue(int(self.config.get("background_opacity", 0.0) * 100))
        self.text_size_slider.setValue(int(self.config.get("text_scale_multiplier", 1.0) * 100))

    def live_update_accessibility(self, name):
        if name == "Night Mode":
            self.config["text_scale_multiplier"] = 1.0
            self.config["text_color"] = [255, 80, 80]
            self.config["text_shadow_color"] = [0, 0, 0]
            self.config["background_opacity"] = max(0.2, self.config.get("background_opacity", 0.0))
            self.opacity_slider.setValue(int(self.config.get("background_opacity", 0.0) * 100))
            self.text_size_slider.setValue(int(self.config.get("text_scale_multiplier", 1.0) * 100))
            self.parent.central_widget.update()
            return
        if name == "Matrix Mode":
            self.config["text_scale_multiplier"] = 1.0
            self.config["text_color"] = [80, 255, 120]
            self.config["text_shadow_color"] = [0, 0, 0]
            self.config["background_opacity"] = max(0.25, self.config.get("background_opacity", 0.0))
            self.opacity_slider.setValue(int(self.config.get("background_opacity", 0.0) * 100))
            self.text_size_slider.setValue(int(self.config.get("text_scale_multiplier", 1.0) * 100))
            self.parent.central_widget.update()
            return
        if "Large" in name:
            self.config["text_scale_multiplier"] = 1.3
        else:
            self.config["text_scale_multiplier"] = 1.0
        if "High Contrast" in name:
            self.config["text_color"] = [255, 255, 0]
            self.config["text_shadow_color"] = [0, 0, 0]
            self.config["background_opacity"] = max(0.2, self.config.get("background_opacity", 0.0))
        self.opacity_slider.setValue(int(self.config.get("background_opacity", 0.0) * 100))
        self.text_size_slider.setValue(int(self.config.get("text_scale_multiplier", 1.0) * 100))
        self.parent.central_widget.update()

    def live_update_fps(self, text):
        try:
            self.config["camera_fps"] = max(1, int(text))
        except ValueError:
            self.config["camera_fps"] = 30
        self.parent.apply_performance_settings()

    def live_update_low_power(self, state):
        self.config["low_power_mode"] = self.low_power_check.isChecked()
        self.parent.apply_performance_settings()

    def live_update_auto_relaunch(self, state):
        self.config["auto_relaunch_on_crash"] = self.auto_relaunch_check.isChecked()

    def live_update_snap_to_grid(self, state):
        self.config["snap_to_grid"] = self.snap_check.isChecked()

    def live_update_active_page(self, text):
        page = (text or "default").strip() or "default"
        if page not in self.parent.get_layout_pages():
            return
        self.parent.cancel_layout_gesture()
        self.config["active_page"] = page
        if hasattr(self, "page_list"):
            self.refresh_page_manager(select_page=page)
        self.refresh_context_header()
        self.parent.configure_ticker_timer()
        self.parent.central_widget.update()

    def refresh_page_manager(self, select_page=None):
        if not hasattr(self, "page_list"):
            return
        pages = self.parent.get_layout_pages()
        active_page = self.config.get("active_page", "default")
        select_page = select_page or active_page

        self.active_page_combo.blockSignals(True)
        self.active_page_combo.clear()
        self.active_page_combo.addItems(pages)
        self.active_page_combo.setCurrentText(active_page)
        self.active_page_combo.blockSignals(False)

        self.page_list.blockSignals(True)
        self.page_list.clear()
        for page in pages:
            count = sum(1 for name in self.config.get("widget_positions", {}) if self.parent.get_widget_layout(name).get("page", "default") == page)
            suffix = " active" if page == active_page else ""
            item = QListWidgetItem(f"{page} ({count} widget{'s' if count != 1 else ''}){suffix}")
            item.setData(Qt.ItemDataRole.UserRole, page)
            self.page_list.addItem(item)
            if page == select_page:
                self.page_list.setCurrentItem(item)
        self.page_list.blockSignals(False)

        page_combo = self.widget_settings_area.findChild(QComboBox, "layout_page_combo") if hasattr(self, "widget_settings_area") else None
        if page_combo:
            name = self.widget_settings_area.property("current_widget")
            current_page = self.config.get("widget_positions", {}).get(name, {}).get("page", "default")
            page_combo.blockSignals(True)
            page_combo.clear()
            page_combo.addItems(pages)
            page_combo.setCurrentText(current_page)
            page_combo.blockSignals(False)
        selected_group = self.group_list.currentItem().data(Qt.ItemDataRole.UserRole) if self.group_list.currentItem() else None
        self.group_list.clear()
        groups = {}
        for name, layout in self.config.get("widget_positions", {}).items():
            group = (layout.get("group") or "").strip()
            if not group:
                continue
            groups.setdefault(group, []).append(name)
        for group, widget_names in sorted(groups.items()):
            pages_for_group = sorted({self.parent.get_widget_layout(name).get("page", "default") for name in widget_names})
            item = QListWidgetItem(f"{group} ({len(widget_names)} widgets, {', '.join(pages_for_group)})")
            item.setData(Qt.ItemDataRole.UserRole, group)
            self.group_list.addItem(item)
            if group == selected_group:
                self.group_list.setCurrentItem(item)

        self.update_page_detail()
        self.refresh_scene_rule_list()

    def refresh_scene_rule_list(self):
        if not hasattr(self, "scene_rule_list"):
            return
        current_row = self.scene_rule_list.currentRow()
        self.scene_rule_list.blockSignals(True)
        self.scene_rule_list.clear()
        for index, rule in enumerate(self.config.get("scene_schedule", [])):
            enabled = "Enabled" if rule.get("enabled") else "Paused"
            days = ", ".join(rule.get("days") or []) or "Every day"
            text = (
                f"{rule.get('name', 'Scene')} - {enabled} - "
                f"{rule.get('start_time', '')} to {rule.get('end_time', '')} - "
                f"{days} - {rule.get('page', 'default')}"
            )
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, index)
            self.scene_rule_list.addItem(item)
        self.scene_rule_list.blockSignals(False)
        if self.scene_rule_list.count():
            self.scene_rule_list.setCurrentRow(max(0, min(current_row, self.scene_rule_list.count() - 1)))
        self.populate_scene_rule_form()

    def selected_scene_rule_index(self):
        if not hasattr(self, "scene_rule_list") or not self.scene_rule_list.currentItem():
            return None
        return self.scene_rule_list.currentItem().data(Qt.ItemDataRole.UserRole)

    def sync_scene_editor_from_config(self):
        if hasattr(self, "scene_schedule_editor"):
            self.scene_schedule_editor.setPlainText(json.dumps(self.config.get("scene_schedule", []), indent=2))
        self.refresh_scene_rule_list()

    def populate_scene_rule_form(self, *args):
        index = self.selected_scene_rule_index()
        if index is None:
            return
        schedule = self.config.get("scene_schedule", [])
        if not (0 <= index < len(schedule)):
            return
        rule = schedule[index]
        self.scene_rule_enabled_check.setChecked(bool(rule.get("enabled")))
        self.scene_rule_name_input.setText(rule.get("name", "Scene"))
        self.scene_rule_start_combo.setCurrentText(rule.get("start_time", "06:00"))
        self.scene_rule_end_combo.setCurrentText(rule.get("end_time", "09:00"))
        selected_days = {str(day).strip().lower()[:3] for day in rule.get("days", [])}
        for check in self.scene_day_checks:
            check.setChecked(check.text().lower()[:3] in selected_days)
        self.scene_rule_page_combo.blockSignals(True)
        current_page = rule.get("page", "default")
        self.scene_rule_page_combo.clear()
        self.scene_rule_page_combo.addItems(self.parent.get_layout_pages())
        self.scene_rule_page_combo.setCurrentText(current_page)
        self.scene_rule_page_combo.blockSignals(False)
        self.scene_rule_low_power_check.setChecked(bool(rule.get("low_power_mode")))

    def read_scene_rule_form(self):
        return {
            "name": (self.scene_rule_name_input.text() or "Scene").strip() or "Scene",
            "enabled": self.scene_rule_enabled_check.isChecked(),
            "start_time": self.scene_rule_start_combo.currentText().strip(),
            "end_time": self.scene_rule_end_combo.currentText().strip(),
            "days": [check.text() for check in self.scene_day_checks if check.isChecked()],
            "page": (self.scene_rule_page_combo.currentText() or "default").strip() or "default",
            "low_power_mode": self.scene_rule_low_power_check.isChecked(),
        }

    def save_selected_scene_rule_form(self):
        index = self.selected_scene_rule_index()
        if index is None:
            return
        schedule = self.config.get("scene_schedule", [])
        if 0 <= index < len(schedule):
            schedule[index] = self.read_scene_rule_form()
            self.config["scene_schedule"] = schedule
            self.parent.migrate_config_schema()
            self.sync_scene_editor_from_config()
            self.parent.apply_scene_schedule()
            self.parent.save_config()
            self.refresh_page_manager()
            self.refresh_context_header()
            self.refresh_diagnostics()

    def add_scene_rule(self):
        schedule = self.config.setdefault("scene_schedule", [])
        new_rule = self.read_scene_rule_form() if self.selected_scene_rule_index() is not None else {
            "name": "New Scene",
            "enabled": False,
            "start_time": "08:00",
            "end_time": "17:00",
            "days": [],
            "page": self.config.get("active_page", "default"),
            "low_power_mode": False,
        }
        new_rule["name"] = "New Scene"
        new_rule["enabled"] = False
        schedule.append(new_rule)
        self.config["scene_schedule"] = schedule
        self.parent.migrate_config_schema()
        self.sync_scene_editor_from_config()
        self.scene_rule_list.setCurrentRow(self.scene_rule_list.count() - 1)
        self.parent.save_config()

    def remove_selected_scene_rule(self):
        index = self.selected_scene_rule_index()
        if index is None:
            return
        schedule = self.config.get("scene_schedule", [])
        if 0 <= index < len(schedule):
            schedule.pop(index)
            self.config["scene_schedule"] = schedule
            self.parent.migrate_config_schema()
            self.sync_scene_editor_from_config()
            self.parent.apply_scene_schedule()
            self.parent.save_config()
            self.refresh_page_manager()
            self.refresh_context_header()
            self.refresh_diagnostics()

    def set_selected_scene_rule_to_active_page(self):
        index = self.selected_scene_rule_index()
        if index is None:
            return
        schedule = self.config.get("scene_schedule", [])
        if 0 <= index < len(schedule):
            schedule[index]["page"] = self.config.get("active_page", "default")
            self.config["scene_schedule"] = schedule
            self.sync_scene_editor_from_config()
            self.populate_scene_rule_form()
            self.parent.save_config()

    def toggle_scene_schedule_json(self):
        visible = not self.scene_schedule_editor.isVisible()
        self.scene_schedule_editor.setVisible(visible)
        self.apply_scene_schedule_btn.setVisible(visible)
        self.toggle_advanced_schedule_btn.setText("Hide Advanced JSON" if visible else "Show Advanced JSON")

    def update_page_detail(self):
        if not hasattr(self, "page_detail_label"):
            return
        page = self.page_list.currentItem().data(Qt.ItemDataRole.UserRole) if self.page_list.currentItem() else self.config.get("active_page", "default")
        widgets = [
            name for name in self.parent.get_sorted_widget_names()
            if self.parent.get_widget_layout(name).get("page", "default") == page
        ]
        groups = sorted({
            (self.parent.get_widget_layout(name).get("group") or "").strip()
            for name in widgets
            if (self.parent.get_widget_layout(name).get("group") or "").strip()
        })
        self.page_detail_label.setText(
            f"Selected Page: {page}\n"
            f"Widgets: {len(widgets)}\n"
            f"Groups: {', '.join(groups) if groups else 'none'}"
        )

    def add_page(self):
        name, ok = QInputDialog.getText(self, "Add Page", "Page name:")
        if not ok:
            return
        page = (name or "").strip()
        if not page:
            return
        if page not in self.config.get("layout_pages", []):
            self.config.setdefault("layout_pages", []).append(page)
        self.live_update_active_page(page)
        self.parent.save_config()
        self.refresh_issues()

    def remove_selected_page(self):
        item = self.page_list.currentItem() if hasattr(self, "page_list") else None
        page = item.data(Qt.ItemDataRole.UserRole) if item else ""
        if not page or page == "default":
            QMessageBox.information(self, "Pages", "The default page cannot be removed.")
            return
        reply = QMessageBox.question(
            self,
            "Remove Page",
            f"Remove page '{page}'? Widgets will move to default, and schedules using this page will be paused.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self.save_current_widget_ui_to_config()
        self.parent.cancel_layout_gesture()
        for rule in self.config.get("scene_schedule", []):
            if rule.get("page") == page:
                rule["enabled"] = False
                rule["page"] = "default"
        for layout in self.config.get("widget_positions", {}).values():
            if layout.get("page", "default") == page:
                layout["page"] = "default"
        self.config["layout_pages"] = [p for p in self.config.get("layout_pages", []) if p != page]
        if self.config.get("active_page") == page:
            self.config["active_page"] = "default"
        self.refresh_widget_list(save_current=False)
        self.refresh_page_manager(select_page="default")
        self.parent.current_scene_name = ""
        self.parent.configure_ticker_timer()
        self.refresh_context_header()
        self.parent.central_widget.update()
        self.parent.save_config()
        self.refresh_issues()

    def set_selected_page_active(self):
        item = self.page_list.currentItem() if hasattr(self, "page_list") else None
        if not item:
            return
        page = item.data(Qt.ItemDataRole.UserRole)
        self.live_update_active_page(page)
        self.active_page_combo.blockSignals(True)
        self.active_page_combo.setCurrentText(page)
        self.active_page_combo.blockSignals(False)

    def move_selected_group_to_active_page(self):
        item = self.group_list.currentItem() if hasattr(self, "group_list") else None
        if not item:
            return
        group = item.data(Qt.ItemDataRole.UserRole)
        self.save_current_widget_ui_to_config()
        self.parent.cancel_layout_gesture()
        active_page = self.config.get("active_page", "default")
        moved = 0
        for layout in self.config.get("widget_positions", {}).values():
            if (layout.get("group") or "").strip() == group:
                layout["page"] = active_page
                moved += 1
        if moved:
            self.refresh_widget_list(save_current=False)
            self.refresh_page_manager()
            self.parent.configure_ticker_timer()
            self.refresh_context_header()
            self.parent.central_widget.update()
            self.parent.save_config()
            self.refresh_issues()

    def live_update_scene_schedule_enabled(self, state):
        self.config["scene_schedule_enabled"] = self.scene_schedule_check.isChecked()
        self.parent.apply_scene_schedule()
        self.refresh_page_manager()
        self.refresh_context_header()
        self.refresh_diagnostics()
        self.refresh_issues()

    def apply_scene_schedule_editor(self):
        try:
            schedule = json.loads(self.scene_schedule_editor.toPlainText() or "[]")
            if not isinstance(schedule, list):
                raise ValueError("Scene schedule must be a JSON list")
            self.config["scene_schedule"] = schedule
            self.parent.migrate_config_schema()
            self.sync_scene_editor_from_config()
            self.parent.apply_scene_schedule()
            self.parent.save_config()
            self.refresh_page_manager()
            self.refresh_diagnostics()
            self.refresh_issues()
            QMessageBox.information(self, "Scene Scheduler", "Scene schedule updated.")
        except Exception as e:
            QMessageBox.warning(self, "Scene Scheduler Error", f"Could not apply schedule:\n{e}")

    def reset_scene_schedule_defaults(self):
        self.config["scene_schedule"] = json.loads(json.dumps(DEFAULT_SCENE_SCHEDULE))
        self.sync_scene_editor_from_config()
        self.parent.save_config()
        self.refresh_page_manager()
        self.refresh_issues()

    def _profiles_dir(self):
        return os.path.join(os.path.dirname(os.path.abspath(CONFIG_FILE)), "profiles")

    def flush_pending_settings(self):
        try:
            self.save_current_widget_ui_to_config()
        except Exception as e:
            print(f"flush_pending_settings error: {e}")
        self.parent.migrate_config_schema()

    def save_profile(self):
        self.flush_pending_settings()
        name = (self.profile_name_input.text() or "default").strip()
        safe = "".join(ch for ch in name if ch.isalnum() or ch in ("-", "_")).strip() or "default"
        os.makedirs(self._profiles_dir(), exist_ok=True)
        path = os.path.join(self._profiles_dir(), f"{safe}.json")
        self.config["active_profile_name"] = safe
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.parent.config, f, indent=2)
            QMessageBox.information(self, "Profile Saved", f"Saved profile: {safe}")
        except Exception as e:
            QMessageBox.warning(self, "Profile Error", f"Could not save profile:\n{e}")

    def load_profile(self):
        os.makedirs(self._profiles_dir(), exist_ok=True)
        path, _ = QFileDialog.getOpenFileName(self, "Load Profile", self._profiles_dir(), "JSON Files (*.json)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            self.parent.config.clear()
            self.parent.config.update(loaded)
            self.parent.migrate_config_schema()
            self.config = self.parent.config
            self.parent.remote_audio_manager.apply(self.config.get("remote_audio"))
            self.refresh_remote_audio_controls()
            self.parent.widget_manager.config = self.parent.config
            self.parent.widget_manager.load_widgets()
            self.parent.apply_performance_settings()
            self.parent.restart_camera()
            self.parent.central_widget.update()
            self.profile_name_input.setText(self.parent.config.get("active_profile_name", os.path.splitext(os.path.basename(path))[0]))
            self.refresh_page_manager()
            self.refresh_widget_list()
            self.refresh_diagnostics()
            self.refresh_issues()
            QMessageBox.information(self, "Profile Loaded", f"Loaded: {os.path.basename(path)}")
        except Exception as e:
            QMessageBox.warning(self, "Profile Error", f"Could not load profile:\n{e}")

    def refresh_diagnostics(self):
        widget_count = len(self.parent.widget_manager.widgets)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        fps = self.config.get("camera_fps", 30)
        low = self.config.get("low_power_mode", False)
        mode = self.config.get("background_mode", "Camera")
        source_fps = getattr(self.parent, "source_fps", 0.0)
        cpu_line = f"CPU: {psutil.cpu_percent()}%" if psutil else "CPU: unavailable"
        mem_line = f"Memory: {psutil.virtual_memory().percent}%" if psutil else "Memory: unavailable"
        widget_lines = []
        for name in self.parent.get_sorted_widget_names():
            widget = self.parent.widget_manager.widgets.get(name)
            layout = self.parent.get_widget_layout(name)
            last_updated = getattr(widget, "last_updated", None)
            last_error = getattr(widget, "last_error", "") if widget else ""
            failure_count = getattr(widget, "refresh_failures", 0) if widget else 0
            refresh_text = last_updated.strftime("%H:%M:%S") if last_updated else "never"
            visible = "yes" if self.parent.widget_is_visible(name) else "no"
            widget_lines.append(
                f"{name}: page={layout.get('page')} z={layout.get('z')} visible={visible} locked={layout.get('locked')} last_refresh={refresh_text} failures={failure_count} error={last_error or 'none'}"
            )
        lines = [
            f"Time: {now_str}",
            f"Widgets Loaded: {widget_count}",
            f"Background Mode: {mode}",
            f"Render FPS: {fps}",
            f"Source FPS: {source_fps:.1f}",
            cpu_line,
            mem_line,
            f"Low Power Mode: {'ON' if low else 'OFF'}",
            f"Render Path: {self.parent.media_backend_name.upper()}",
            f"Active Page: {self.config.get('active_page', 'default')}",
            f"Current Scene: {self.parent.current_scene_name or 'none'}",
            f"Scene Scheduler: {'ON' if self.config.get('scene_schedule_enabled') else 'OFF'}",
            f"Web Management: {'ON' if self.config.get('web_server_enabled') else 'OFF'}",
            f"Issues: {len(self.parent.collect_user_issues())}",
            "",
            "Per-widget diagnostics:",
            *widget_lines,
        ]
        self.diag_label.setText("\n".join(lines))

    def setup_widget_tab(self):
        # Use existing layout
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        self.widget_layout.addWidget(splitter)
        self.widget_layout.setContentsMargins(10, 16, 10, 18)
        self.widget_layout.setSpacing(16)

        # Left Panel: Widget List
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 18, 0)
        left_layout.setSpacing(14)
        
        active_label = QLabel("Your widgets")
        active_label.setObjectName("sectionTitle")
        active_font = active_label.font()
        active_font.setBold(True)
        active_label.setFont(active_font)
        left_layout.addWidget(active_label)
        self.widget_list = QListWidget()
        self.widget_list.setAccessibleName("Active widgets")
        self.widget_list.setWordWrap(True)
        self.widget_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.widget_list.currentItemChanged.connect(self.display_widget_settings)
        left_layout.addWidget(self.widget_list, 1)
        
        # Add/Remove Controls
        controls_group = QGroupBox("Manage Widgets")
        controls_layout = QVBoxLayout(controls_group)
        controls_layout.setSpacing(14)

        add_row = QHBoxLayout()
        self.widget_combo = QComboBox()
        visible_widget_types = [w for w in sorted(WIDGET_CLASSES.keys()) if w not in {"sunrise"}]
        self.widget_combo.addItems(visible_widget_types)
        add_row.addWidget(self.widget_combo, 1)
        self.add_button = QPushButton("Add")
        self.add_button.setObjectName("primaryButton")
        self.add_button.clicked.connect(self.add_widget)
        add_row.addWidget(self.add_button)
        controls_layout.addLayout(add_row)

        btn_row = QHBoxLayout()
        self.remove_button = QPushButton("Remove")
        self.remove_button.setObjectName("dangerButton")
        self.remove_button.clicked.connect(self.remove_widget)
        btn_row.addWidget(self.remove_button)
        self.rename_button = QPushButton("Rename")
        self.rename_button.clicked.connect(self.rename_widget)
        btn_row.addWidget(self.rename_button)
        controls_layout.addLayout(btn_row)

        self.widget_search = QLineEdit()
        self.widget_search.setPlaceholderText("Search widget types...")
        self.widget_search.setAccessibleName("Search widget types")
        self.widget_search.textChanged.connect(self.filter_widget_types)
        controls_layout.addWidget(self.widget_search)
        self.widget_category_combo = QComboBox()
        self.widget_category_combo.setAccessibleName("Widget category")
        self.widget_category_combo.addItems(["All Categories"] + sorted({meta.get("category", "Other") for meta in WIDGET_REGISTRY.values()}))
        self.widget_category_combo.currentTextChanged.connect(self.filter_widget_types)
        controls_layout.addWidget(self.widget_category_combo)
        self.filter_widget_types("")

        left_layout.addWidget(controls_group)
        splitter.addWidget(left_widget)

        # Right Panel: Settings
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(18, 0, 0, 0)
        right_layout.setSpacing(14)
        
        self.settings_title = QLabel("Widget Settings")
        self.settings_title.setObjectName("sectionTitle")
        font = self.settings_title.font()
        font.setPointSize(12)
        font.setBold(True)
        self.settings_title.setFont(font)
        right_layout.addWidget(self.settings_title)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        
        self.widget_settings_area = QWidget()
        self.widget_settings_layout = QVBoxLayout(self.widget_settings_area)
        self.widget_settings_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.widget_settings_layout.setSpacing(14)
        self.scroll_area.setWidget(self.widget_settings_area)
        
        right_layout.addWidget(self.scroll_area)
        splitter.addWidget(right_widget)
        
        splitter.setSizes([380, 760])
        self.refresh_widget_list()

    def refresh_widget_list(self, save_current=True):
        if self.widget_settings_area.property("current_widget"):
            if save_current:
                self.save_current_widget_ui_to_config()
            self.widget_settings_area.setProperty("current_widget", None)

        current = self.widget_list.currentItem().data(Qt.ItemDataRole.UserRole) if self.widget_list.currentItem() else None
        self.widget_list.clear()
        for name in self.parent.get_sorted_widget_names():
            status = self.parent.get_widget_status(name)
            layout = self.parent.get_widget_layout(name)
            lock_text = " - locked" if layout.get("locked") else ""
            display = (
                f"{format_widget_display_name(name)}\n"
                f"{status} - page {layout.get('page', 'default')} - layer {layout.get('z', 0)}{lock_text}"
            )
            item = QListWidgetItem(display)
            item.setToolTip(f"{name}: {status}")
            item.setData(Qt.ItemDataRole.UserRole, name)
            self.widget_list.addItem(item)
            if name == current:
                self.widget_list.setCurrentItem(item)
        
        if not self.widget_list.currentItem() and self.widget_list.count() > 0:
             self.widget_list.setCurrentRow(0)
        if not self.widget_list.count():
            self.clear_widget_settings()

    def clear_widget_settings(self):
        new_container = QWidget()
        new_layout = QVBoxLayout(new_container)
        new_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        new_layout.setSpacing(14)
        new_layout.setContentsMargins(0, 0, 0, 0)
        self.widget_settings_area = new_container
        self.widget_settings_layout = new_layout
        self.scroll_area.setWidget(new_container)
        self.settings_title.setText("Widget Settings")

    def add_widget(self):
        widget_type = self.widget_combo.currentData(Qt.ItemDataRole.UserRole) or self.widget_combo.currentText()
        widget_name = self.parent.add_widget_by_type(widget_type)
        if not widget_name:
            return
        self.refresh_page_manager()
        self.refresh_widget_list()
        for i in range(self.widget_list.count()):
            it = self.widget_list.item(i)
            if it.data(Qt.ItemDataRole.UserRole) == widget_name:
                self.widget_list.setCurrentItem(it)
                break

    def filter_widget_types(self, text):
        text = (self.widget_search.text() if hasattr(self, "widget_search") else text or "").strip().lower()
        category_filter = self.widget_category_combo.currentText() if hasattr(self, "widget_category_combo") else "All Categories"
        visible_widget_types = [w for w in sorted(WIDGET_CLASSES.keys()) if w not in {"sunrise"}]
        if text:
            visible_widget_types = [
                w for w in visible_widget_types
                if text in w.lower() or text in WIDGET_DISPLAY_NAMES.get(w, w.replace("_", " ").title()).lower()
            ]
        if category_filter and category_filter != "All Categories":
            visible_widget_types = [
                w for w in visible_widget_types
                if WIDGET_REGISTRY.get(w, {}).get("category", "Other") == category_filter
            ]
        self.widget_combo.clear()
        for widget_type in visible_widget_types:
            meta = WIDGET_REGISTRY.get(widget_type, {})
            label = meta.get("display_name", WIDGET_DISPLAY_NAMES.get(widget_type, widget_type.replace("_", " ").title()))
            category = meta.get("category", "Other")
            self.widget_combo.addItem(f"{label} - {category}", widget_type)
        self.add_button.setEnabled(bool(visible_widget_types))

    def apply_selected_template(self):
        self.save_current_widget_ui_to_config()
        self.parent.apply_template(self.template_combo.currentText())
        if self.template_combo.currentText() == GLASS_TEMPLATE:
            self.sync_appearance_controls()
            self.theme_combo.setCurrentText(GLASS_TEMPLATE)
            self.refresh_context_header()
        self.refresh_widget_list(save_current=False)
        self.refresh_page_manager()

    def refresh_template_choices(self):
        current = self.template_combo.currentText() if hasattr(self, "template_combo") else ""
        self.template_combo.clear()
        self.template_combo.addItems(self.parent.get_available_template_names())
        if current:
            idx = self.template_combo.findText(current)
            if idx >= 0:
                self.template_combo.setCurrentIndex(idx)

    def save_current_as_template(self):
        name, ok = QInputDialog.getText(self, "Save Template", "Template Name:")
        if not ok or not name.strip():
            return
        safe = self.parent.save_current_as_template(name.strip())
        self.refresh_template_choices()
        self.refresh_page_manager()
        idx = self.template_combo.findText(safe)
        if idx >= 0:
            self.template_combo.setCurrentIndex(idx)

    def remove_selected_template(self):
        name = self.template_combo.currentText().strip()
        if not name:
            return
        reply = QMessageBox.question(
            self,
            "Remove Template",
            f"Remove template '{name}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        if not self.parent.remove_saved_template(name):
            QMessageBox.warning(self, "Template", f"Could not remove template: {name}")
            return
        self.refresh_template_choices()
        self.refresh_page_manager()

    def remove_widget(self):
        current_item = self.widget_list.currentItem()
        if not current_item:
            QMessageBox.warning(self, "Warning", "Please select a widget to remove.")
            return
        widget_name = current_item.data(Qt.ItemDataRole.UserRole)
        if self.parent.remove_widget_by_name(widget_name, confirm=True):
            # The old editor belongs to the deleted widget. Never save it again.
            self.refresh_widget_list(save_current=False)
            self.refresh_page_manager()
            self.refresh_issues()

    def rename_widget(self):
        current_item = self.widget_list.currentItem()
        if not current_item:
            return
        old_name = current_item.data(Qt.ItemDataRole.UserRole)
        new_name, ok = QInputDialog.getText(self, "Rename Widget", "New Name:", text=old_name)
        if ok and new_name and new_name != old_name:
            if new_name in self.config["widget_positions"]:
                QMessageBox.warning(self, "Error", "Name already exists.")
                return
            
            # Save current settings first
            self.save_current_widget_ui_to_config()
            
            # Move config
            self.config["widget_positions"][new_name] = self.config["widget_positions"].pop(old_name)
            self.config["widget_settings"][new_name] = self.config["widget_settings"].pop(old_name)
            
            # Update UI
            self.widget_settings_area.setProperty("current_widget", new_name)
            self.settings_title.setText(f"Settings: {format_widget_display_name(new_name)}")
            self.parent.widget_manager.load_widgets()
            self.parent.save_config()
            self.refresh_page_manager()
            self.refresh_widget_list()
            for i in range(self.widget_list.count()):
                it = self.widget_list.item(i)
                if it.data(Qt.ItemDataRole.UserRole) == new_name:
                    self.widget_list.setCurrentItem(it)
                    break

    def add_list_item(self, list_widget):
        item = QListWidgetItem("New Item")
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
        list_widget.addItem(item)
        list_widget.setCurrentItem(item)
        list_widget.editItem(item)
        self.save_current_widget_ui_to_config()

    def remove_list_item(self, list_widget):
        list_widget.takeItem(list_widget.currentRow())
        self.save_current_widget_ui_to_config()

    def get_ical_feed_settings(self, settings):
        feeds = settings.get("feeds")
        if feeds is None:
            feeds = settings.get("urls", [])
        normalized = []
        for entry in feeds or []:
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
            normalized.append({
                "url": url,
                "name": str(entry.get("name", "")).strip(),
                "color": "" if str(entry.get("color", "")).strip().lower() == "default" else str(entry.get("color", "")).strip(),
            })
        return normalized

    def refresh_ical_feed_row_titles(self, container):
        if not container or not container.layout():
            return
        visible_index = 1
        for i in range(container.layout().count()):
            row = container.layout().itemAt(i).widget()
            if isinstance(row, QGroupBox):
                row.setTitle(f"Feed {visible_index}")
                visible_index += 1

    def update_ical_feed_color_ui(self, row):
        mode_combo = row.findChild(QComboBox, "feed_color_mode_combo")
        color_button = row.findChild(QPushButton, "feed_color_button")
        preview = row.findChild(QLabel, "feed_color_preview")
        if not mode_combo or not color_button or not preview:
            return
        use_custom = mode_combo.currentText() == "Custom Color"
        color_value = row.property("feed_color") or ""
        color_button.setEnabled(use_custom)
        if use_custom and color_value:
            preview.setText(color_value.upper())
            preview.setStyleSheet(f"background:{color_value}; color:#fff; padding:4px 8px; border-radius:4px;")
        elif use_custom:
            preview.setText("No color selected")
            preview.setStyleSheet("background:#444; color:#fff; padding:4px 8px; border-radius:4px;")
        else:
            preview.setText("Feed default")
            preview.setStyleSheet("background:#2f2f2f; color:#ddd; padding:4px 8px; border-radius:4px;")

    def choose_ical_feed_color(self, row):
        current = row.property("feed_color") or "#7dd3fc"
        color = QColorDialog.getColor(QColor(current), self)
        if not color.isValid():
            return
        row.setProperty("feed_color", color.name())
        self.update_ical_feed_color_ui(row)
        self.save_current_widget_ui_to_config()

    def remove_ical_feed_row(self, container, row):
        if not container or not container.layout() or not row:
            return
        container.layout().removeWidget(row)
        row.deleteLater()
        self.refresh_ical_feed_row_titles(container)
        self.save_current_widget_ui_to_config()

    def add_ical_feed_row(self, container, feed=None):
        feed = feed or {"url": "", "name": "", "color": ""}
        row = QGroupBox()
        row.setProperty("feed_color", feed.get("color", ""))
        layout = QVBoxLayout(row)

        name_entry = QLineEdit()
        name_entry.setObjectName("feed_name_entry")
        name_entry.setPlaceholderText("Display name")
        name_entry.setText(feed.get("name", ""))
        name_entry.textChanged.connect(self.save_current_widget_ui_to_config)
        layout.addWidget(QLabel("Feed Name (optional):"))
        layout.addWidget(name_entry)

        url_entry = QLineEdit()
        url_entry.setObjectName("feed_url_entry")
        url_entry.setPlaceholderText("https://example.com/calendar.ics")
        url_entry.setText(feed.get("url", ""))
        url_entry.textChanged.connect(self.save_current_widget_ui_to_config)
        layout.addWidget(QLabel("Feed URL:"))
        layout.addWidget(url_entry)

        color_mode = QComboBox()
        color_mode.setObjectName("feed_color_mode_combo")
        color_mode.addItems(["Default Color", "Custom Color"])
        color_mode.setCurrentText("Custom Color" if feed.get("color") else "Default Color")
        color_mode.currentTextChanged.connect(lambda *_: self.update_ical_feed_color_ui(row))
        color_mode.currentTextChanged.connect(self.save_current_widget_ui_to_config)

        color_button = QPushButton("Choose Color")
        color_button.setObjectName("feed_color_button")
        color_button.clicked.connect(lambda: self.choose_ical_feed_color(row))

        preview = QLabel()
        preview.setObjectName("feed_color_preview")

        color_row = QHBoxLayout()
        color_row.addWidget(color_button)
        color_row.addWidget(preview)
        layout.addWidget(QLabel("Calendar Color:"))
        layout.addWidget(color_mode)
        layout.addLayout(color_row)

        remove_button = QPushButton("Remove Feed")
        remove_button.clicked.connect(lambda: self.remove_ical_feed_row(container, row))
        layout.addWidget(remove_button)

        container.layout().addWidget(row)
        self.refresh_ical_feed_row_titles(container)
        self.update_ical_feed_color_ui(row)
        return row

    def normalize_sports_league(self, value):
        raw = (value or "").strip()
        upper = raw.upper()
        if upper in SPORTS_LEAGUE_OPTIONS:
            return upper
        for code, label in SPORTS_LEAGUE_OPTIONS.items():
            if raw.lower() == label.lower():
                return code
        return upper

    def get_sports_teams_for_league(self, league):
        league = self.normalize_sports_league(league)
        return SPORTS_TEAM_CACHE.get(league, [(team, team) for team in SPORTS_TEAM_OPTIONS.get(league, [])])

    def request_sports_teams(self, league):
        """Keep the editor usable while ESPN is slow or unavailable."""
        url = SPORTS_TEAM_API_URLS.get(league)
        if not url or league in self._sports_team_requests:
            return
        self._sports_team_requests.add(league)

        def fetch():
            teams = []
            try:
                response = SESSION.get(url, params={"limit": 1000}, timeout=8,
                                       headers=SPORTS_REQUEST_HEADERS)
                response.raise_for_status()
                for sport in response.json().get("sports", []):
                    for league_data in sport.get("leagues", []):
                        for item in league_data.get("teams", []):
                            team = item.get("team", item)
                            abbr = (team.get("abbreviation") or "").strip().upper()
                            name = (team.get("displayName") or team.get("name") or abbr).strip()
                            if abbr:
                                teams.append((abbr, f"{abbr} - {name}"))
                teams = sorted(dict(teams).items())
            except (requests.exceptions.RequestException, ValueError, TypeError, AttributeError):
                pass
            try:
                self.sports_teams_loaded.emit(league, teams, bool(teams))
            except RuntimeError:
                pass  # The settings window was deleted while the request finished.

        threading.Thread(target=fetch, daemon=True, name="sports-teams").start()

    def on_sports_teams_loaded(self, league, teams, success):
        self._sports_team_requests.discard(league)
        if success:
            SPORTS_TEAM_CACHE[league] = teams
        league_combo = self.widget_settings_area.findChild(QComboBox, "sports_league_combo")
        team_combo = self.widget_settings_area.findChild(QComboBox, "sports_team_combo")
        if not league_combo or not team_combo or league_combo.currentData() != league:
            return
        self.update_sports_team_combo(league_combo, team_combo, fetch=False)
        status = self.widget_settings_area.findChild(QLabel, "sports_team_status")
        if status:
            status.setText("Choose a team, or type abbreviations separated by commas." if success else
                           "Team list unavailable. Use the saved list or type team abbreviations.")

    def update_sports_team_combo(self, league_combo, team_combo, fetch=True):
        league = self.normalize_sports_league(league_combo.currentData() or league_combo.currentText())
        team_combo.blockSignals(True)
        current = team_combo.currentText() if team_combo.property("league") == league else ""
        team_combo.setProperty("league", league)
        team_combo.clear()
        team_combo.addItem("All Teams", "")
        for team, label in self.get_sports_teams_for_league(league):
            team_combo.addItem(label, team)
        if current:
            team_combo.setCurrentText(current)
        team_combo.blockSignals(False)
        if fetch and league not in SPORTS_TEAM_CACHE:
            self.request_sports_teams(league)

    def add_sport_config(self, list_widget, league_combo, team_combo):
        league = self.normalize_sports_league(league_combo.currentData() or league_combo.currentText())
        # Editable combos can retain stale item data after the user types.
        team = team_combo.currentText().split(" - ", 1)[0].strip().upper()
        if team in {"ALL", "ALL TEAMS"}:
            team = ""
        team = ", ".join(dict.fromkeys(t.strip() for t in team.split(",") if t.strip()))
        if not league:
            return
        label = team if team else "All"
        existing = list_widget.findItems(f"{league}: {label}", Qt.MatchFlag.MatchFixedString)
        if existing:
            list_widget.setCurrentItem(existing[0])
            return
        list_widget.addItem(f"{league}: {label}")
        team_combo.setCurrentIndex(0)
        self.save_current_widget_ui_to_config()

    def reload_sports_teams(self, league_combo, team_combo):
        league = self.normalize_sports_league(league_combo.currentData() or league_combo.currentText())
        SPORTS_TEAM_CACHE.pop(league, None)
        status = self.widget_settings_area.findChild(QLabel, "sports_team_status")
        if status:
            status.setText("Updating team list… You can keep editing.")
        self.update_sports_team_combo(league_combo, team_combo)

    def select_folder_for_entry(self, entry_widget):
        start_dir = entry_widget.text() if entry_widget.text() and os.path.isdir(entry_widget.text()) else ""
        folder = QFileDialog.getExistingDirectory(self, "Select Photo Folder", start_dir)
        if folder:
            entry_widget.setText(folder)
            self.save_current_widget_ui_to_config()

    def select_image_for_entry(self, entry_widget):
        start_path = entry_widget.text() if entry_widget.text() else ""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Photo",
            start_path,
            "Images (*.png *.jpg *.jpeg *.bmp *.webp *.gif)"
        )
        if file_path:
            entry_widget.setText(file_path)
            self.save_current_widget_ui_to_config()

    def display_widget_settings(self, item):
        if not item:
            return

        new_widget_name = item.data(Qt.ItemDataRole.UserRole) or item.text()
        current_widget_name = self.widget_settings_area.property("current_widget")

        # Save previous settings if any
        if current_widget_name and current_widget_name != new_widget_name:
             try:
                 self.save_current_widget_ui_to_config()
             except Exception as e:
                 print(f"Error saving settings for {current_widget_name}: {e}")
        
        # Create new container to replace the old one (clean slate)
        new_container = QWidget()
        new_container.setObjectName("widgetSettingsArea")
        new_layout = QVBoxLayout(new_container)
        new_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        new_layout.setSpacing(14)
        new_layout.setContentsMargins(20, 20, 20, 20)
        
        self.widget_settings_area = new_container
        self.widget_settings_layout = new_layout
        self.widget_settings_area.setProperty("current_widget", new_widget_name)
        self.scroll_area.setWidget(new_container)

        self.settings_title.setText(format_widget_display_name(new_widget_name))
        
        widget_type = new_widget_name.split("_")[0]
        settings = self.config.get("widget_settings", {}).get(new_widget_name, {})

        # Helper to add rows
        def add_row(label_text, widget):
            label = QLabel(label_text)
            label.setWordWrap(True)
            label.setBuddy(widget)
            if isinstance(widget, QComboBox):
                widget.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                widget.setMinimumContentsLength(10)
            self.widget_settings_layout.addWidget(label)
            self.widget_settings_layout.addWidget(widget)

        # Add per-widget font size slider
        font_slider = QSlider(Qt.Orientation.Horizontal)
        font_slider.setObjectName("font_size_slider")
        font_slider.setRange(50, 200)
        font_slider.setValue(int(settings.get("font_scale", 1.0) * 100))
        font_slider.valueChanged.connect(self.save_current_widget_ui_to_config)
        add_row("Widget Font Scale:", font_slider)

        layout_cfg = self.parent.get_widget_layout(new_widget_name)
        minimum = QSpinBox(); minimum.setObjectName("minimum_text_size")
        minimum.setRange(0, 36); minimum.setSpecialValueText("Automatic")
        minimum.setSuffix(" pt"); minimum.setValue(int(settings.get("minimum_text_size", 0)))
        minimum.valueChanged.connect(self.save_current_widget_ui_to_config)
        add_row("Minimum text size before fitting:", minimum)
        fixed = QCheckBox("Keep text in a fixed area (wrap long lines)")
        fixed.setObjectName("layout_fixed_size"); fixed.setChecked(layout_cfg.get("fixed_size", False))
        fixed.stateChanged.connect(self.save_current_widget_ui_to_config)
        self.widget_settings_layout.addWidget(fixed)
        for axis, label in (("width", "Area width (%)"), ("height", "Area height (%)")):
            spin = QSpinBox(); spin.setObjectName("layout_" + axis)
            spin.setRange(2, 100); spin.setValue(round(layout_cfg.get(axis, 0.18 if axis == "width" else 0.08) * 100))
            spin.valueChanged.connect(self.save_current_widget_ui_to_config)
            add_row(label, spin)

        anchor_combo = QComboBox(); anchor_combo.setObjectName("layout_anchor_combo")
        anchor_combo.addItems(["nw", "n", "ne", "w", "center", "e", "sw", "s", "se"])
        anchor_combo.setCurrentText(layout_cfg.get("anchor", "nw"))
        anchor_combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
        add_row("Anchor:", anchor_combo)

        z_spin = QSpinBox(); z_spin.setObjectName("layout_z_spin")
        z_spin.setRange(-50, 200); z_spin.setValue(int(layout_cfg.get("z", 0)))
        z_spin.valueChanged.connect(self.save_current_widget_ui_to_config)
        add_row("Layer:", z_spin)

        lock_check = QCheckBox("Lock widget")
        lock_check.setObjectName("layout_locked_check")
        lock_check.setChecked(bool(layout_cfg.get("locked", False)))
        lock_check.stateChanged.connect(self.save_current_widget_ui_to_config)
        self.widget_settings_layout.addWidget(lock_check)

        page_combo = QComboBox(); page_combo.setObjectName("layout_page_combo")
        page_combo.addItems(self.parent.get_layout_pages())
        if layout_cfg.get("page", "default") not in [page_combo.itemText(i) for i in range(page_combo.count())]:
            page_combo.addItem(layout_cfg.get("page", "default"))
        page_combo.setEditable(False)
        page_combo.setCurrentText(layout_cfg.get("page", "default"))
        page_combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
        add_row("Page:", page_combo)

        group_entry = QLineEdit(); group_entry.setObjectName("layout_group_entry")
        group_entry.setText(layout_cfg.get("group", ""))
        group_entry.textChanged.connect(self.save_current_widget_ui_to_config)
        group_entry.setToolTip("Widgets with the same group name move together on the current page. Locked widgets stay in place.")
        add_row("Group (move together):", group_entry)

        vis_enabled = QCheckBox("Enable conditional visibility")
        vis_enabled.setObjectName("visibility_enabled_check")
        vis_enabled.setChecked(bool(layout_cfg.get("visibility_rules", {}).get("enabled", False)))
        vis_enabled.stateChanged.connect(self.save_current_widget_ui_to_config)
        self.widget_settings_layout.addWidget(vis_enabled)

        start_entry = QLineEdit(); start_entry.setObjectName("visibility_start_entry")
        start_entry.setPlaceholderText("HH:MM")
        start_entry.setText(layout_cfg.get("visibility_rules", {}).get("start_time", ""))
        start_entry.textChanged.connect(self.save_current_widget_ui_to_config)
        add_row("Visible From:", start_entry)

        end_entry = QLineEdit(); end_entry.setObjectName("visibility_end_entry")
        end_entry.setPlaceholderText("HH:MM")
        end_entry.setText(layout_cfg.get("visibility_rules", {}).get("end_time", ""))
        end_entry.textChanged.connect(self.save_current_widget_ui_to_config)
        add_row("Visible To:", end_entry)

        days_entry = QLineEdit(); days_entry.setObjectName("visibility_days_entry")
        days_entry.setPlaceholderText("Mon,Tue,Wed")
        days_entry.setText(", ".join(layout_cfg.get("visibility_rules", {}).get("days", [])))
        days_entry.textChanged.connect(self.save_current_widget_ui_to_config)
        add_row("Days:", days_entry)

        # Keep the widget's content settings first, with layout tools one click away.
        layout_controls = QWidget(new_container)
        layout_controls.setObjectName("widgetLayoutControls")
        layout_controls_layout = QVBoxLayout(layout_controls)
        layout_controls_layout.setContentsMargins(0, 8, 0, 0)
        layout_controls_layout.setSpacing(14)
        while self.widget_settings_layout.count():
            item = self.widget_settings_layout.takeAt(0)
            # addWidget reparents the control so collapsing its new container
            # also hides it; addItem alone leaves it painted over the editor.
            if item.widget():
                layout_controls_layout.addWidget(item.widget())
            else:
                layout_controls_layout.addItem(item)
        layout_controls.hide()

        refresh_button = QPushButton("Refresh now")
        refresh_button.clicked.connect(lambda: self.refresh_selected_widget(new_widget_name))
        self.widget_settings_layout.addWidget(refresh_button)
        widget = self.parent.widget_manager.widgets.get(new_widget_name)
        status_label = QLabel(widget.freshness_text() if widget else "Waiting for first update")
        status_label.setWordWrap(True)
        self.widget_settings_layout.addWidget(status_label)
        status_timer = QTimer(status_label)
        def update_status():
            current = self.parent.widget_manager.widgets.get(new_widget_name)
            if current:
                status_label.setText("Refreshing…" if current.refresh_in_progress else current.freshness_text())
        status_timer.timeout.connect(update_status)
        status_timer.start(1000)
        if widget_type in {"ical", "dailyagenda", "commute"}:
            test_button = QPushButton("Test calendar")
            test_button.clicked.connect(lambda: self.test_calendar(new_widget_name))
            self.widget_settings_layout.addWidget(test_button)
            preview_label = QLabel()
            preview_label.setObjectName("calendar_preview_result")
            preview_label.setWordWrap(True)
            preview_label.setTextFormat(Qt.TextFormat.PlainText)
            self.widget_settings_layout.addWidget(preview_label)

        if widget_type == "time":
            combo = QComboBox(); combo.setObjectName("time_format_combo")
            combo.addItems(["24h", "12h"])
            combo.setCurrentText(settings.get("format", "24h"))
            combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Time Format:", combo)
            
        elif widget_type == "date":
            combo = QComboBox(); combo.setObjectName("date_format_combo")
            formats = ["%A, %B %d, %Y", "%a, %b %d, %Y", "%m/%d/%Y", "%d.%m.%Y", "%Y-%m-%d"]
            combo.addItems(formats)
            combo.setEditable(True)
            combo.setCurrentText(settings.get("format", "%A, %B %d, %Y"))
            combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Date Format:", combo)
            help_label = QLabel("Codes: %A=weekday, %a=short weekday, %B=month, %b=short month, %d=day, %m=month #, %Y=year")
            help_label.setWordWrap(True)
            self.widget_settings_layout.addWidget(help_label)
            
        elif widget_type == "worldclock":
            combo = QComboBox(); combo.setObjectName("tz_combo")
            combo.addItem("Use application timezone", "")
            combo.addItems(pytz.all_timezones)
            combo.setCurrentText(settings.get("timezone") or "Use application timezone")
            combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Timezone:", combo)
            
            entry = QLineEdit(); entry.setObjectName("display_name_entry")
            entry.setText(settings.get("display_name", ""))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Display Name (optional):", entry)

        elif widget_type == "weatherforecast":
            entry = QLineEdit(); entry.setObjectName("location_entry")
            entry.setText(settings.get("location", "Salem, IL"))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Location:", entry)
            
            combo = QComboBox(); combo.setObjectName("style_combo")
            combo.addItems(["Normal", "Small", "Large"])
            combo.setCurrentText(settings.get("style", "Normal"))
            combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Style:", combo)

        elif widget_type == "ical":
            combo = QComboBox(); combo.setObjectName("tz_combo")
            combo.addItem("Use application timezone", "")
            combo.addItems(pytz.all_timezones)
            combo.setCurrentText(settings.get("timezone") or "Use application timezone")
            combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Timezone:", combo)

            combo = QComboBox(); combo.setObjectName("ical_style_combo")
            combo.addItems(["Agenda", "Month Calendar"])
            combo.setCurrentText(settings.get("style", "Agenda"))
            combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Style:", combo)

            height_spin = QSpinBox(); height_spin.setObjectName("calendar_height_percent")
            height_spin.setRange(10, 100); height_spin.setSuffix("% of screen")
            bounds = self.parent.get_widget_bbox(new_widget_name)
            height_spin.setValue(round(100 * bounds.height() / max(1, self.parent.central_widget.height())) if bounds else 60)
            height_spin.setEnabled(settings.get("style") == "Month Calendar")
            combo.currentTextChanged.connect(lambda style: height_spin.setEnabled(style == "Month Calendar"))
            def update_height(value):
                self.parent.set_calendar_height(new_widget_name, value)
                height_note.setText(self.parent.layout_feedback or "Drag the calendar corner straight down to make it taller without changing its width.")
            height_spin.valueChanged.connect(update_height)
            add_row("Calendar height:", height_spin)
            height_note = QLabel("Drag the calendar corner straight down to make it taller without changing its width.")
            height_note.setWordWrap(True); self.widget_settings_layout.addWidget(height_note)

            feeds_container = QWidget()
            feeds_container.setObjectName("ical_feeds_container")
            feeds_layout = QVBoxLayout(feeds_container)
            feeds_layout.setContentsMargins(0, 0, 0, 0)
            feeds_layout.setSpacing(14)
            for feed in self.get_ical_feed_settings(settings):
                self.add_ical_feed_row(feeds_container, feed)
            add_row("iCal Feeds:", feeds_container)

            add_feed_btn = QPushButton("Add Feed")
            add_feed_btn.clicked.connect(lambda: (self.add_ical_feed_row(feeds_container), self.save_current_widget_ui_to_config()))
            self.widget_settings_layout.addWidget(add_feed_btn)

        elif widget_type == "commute":
            combo = QComboBox(); combo.setObjectName("tz_combo")
            combo.addItem("Use application timezone", "")
            combo.addItems(pytz.all_timezones)
            combo.setCurrentText(settings.get("timezone") or "Use application timezone")
            combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Timezone:", combo)

            list_widget = QListWidget(); list_widget.setObjectName("url_list")
            for url in settings.get("urls", []):
                item = QListWidgetItem(url)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
                list_widget.addItem(item)
            list_widget.itemChanged.connect(self.save_current_widget_ui_to_config)
            add_row("iCal URLs (optional):", list_widget)

            btn_layout = QHBoxLayout()
            add_btn = QPushButton("+"); add_btn.clicked.connect(lambda: self.add_list_item(list_widget))
            rem_btn = QPushButton("-"); rem_btn.clicked.connect(lambda: self.remove_list_item(list_widget))
            btn_layout.addWidget(add_btn); btn_layout.addWidget(rem_btn)
            self.widget_settings_layout.addLayout(btn_layout)

            combo = QComboBox(); combo.setObjectName("ical_day_event_limit_combo")
            combo.addItems([str(i) for i in range(1, 6)])
            combo.setCurrentText(str(settings.get("day_event_limit", 2)))
            combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Events Per Day:", combo)

            entry = QLineEdit(); entry.setObjectName("commute_minutes_entry")
            entry.setText(str(settings.get("commute_minutes", 25)))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Commute Minutes:", entry)

            entry = QLineEdit(); entry.setObjectName("prep_minutes_entry")
            entry.setText(str(settings.get("prep_minutes", 10)))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Prep Minutes:", entry)

            entry = QLineEdit(); entry.setObjectName("lookahead_hours_entry")
            entry.setText(str(settings.get("lookahead_hours", 24)))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Lookahead Hours:", entry)

        elif widget_type == "dailyagenda":
            combo = QComboBox(); combo.setObjectName("tz_combo")
            combo.addItem("Use application timezone", "")
            combo.addItems(pytz.all_timezones)
            combo.setCurrentText(settings.get("timezone") or "Use application timezone")
            combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Timezone:", combo)

            list_widget = QListWidget(); list_widget.setObjectName("url_list")
            for url in settings.get("urls", []):
                item = QListWidgetItem(url)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
                list_widget.addItem(item)
            list_widget.itemChanged.connect(self.save_current_widget_ui_to_config)
            add_row("iCal URLs (optional):", list_widget)

            btn_layout = QHBoxLayout()
            add_btn = QPushButton("+"); add_btn.clicked.connect(lambda: self.add_list_item(list_widget))
            rem_btn = QPushButton("-"); rem_btn.clicked.connect(lambda: self.remove_list_item(list_widget))
            btn_layout.addWidget(add_btn); btn_layout.addWidget(rem_btn)
            self.widget_settings_layout.addLayout(btn_layout)

            combo = QComboBox(); combo.setObjectName("max_events_combo")
            combo.addItems([str(i) for i in range(1, 21)])
            combo.setCurrentText(str(settings.get("max_events", 6)))
            combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Max Events:", combo)

            combo = QComboBox(); combo.setObjectName("days_ahead_combo")
            combo.addItems([str(i) for i in range(1, 15)])
            combo.setCurrentText(str(settings.get("days_ahead", 3)))
            combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Days Ahead:", combo)

        elif widget_type == "rss":
            entry = QLineEdit(); entry.setObjectName("title_entry")
            entry.setText(settings.get("title", ""))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Feed Title:", entry)
            
            list_widget = QListWidget(); list_widget.setObjectName("url_list")
            for url in settings.get("urls", []):
                item = QListWidgetItem(url)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
                list_widget.addItem(item)
            list_widget.itemChanged.connect(self.save_current_widget_ui_to_config)
            add_row("RSS URLs:", list_widget)
            
            btn_layout = QHBoxLayout()
            add_btn = QPushButton("+"); add_btn.clicked.connect(lambda: self.add_list_item(list_widget))
            rem_btn = QPushButton("-"); rem_btn.clicked.connect(lambda: self.remove_list_item(list_widget))
            btn_layout.addWidget(add_btn); btn_layout.addWidget(rem_btn)
            self.widget_settings_layout.addLayout(btn_layout)
            
            combo = QComboBox(); combo.setObjectName("style_combo")
            combo.addItems(["Normal", "Ticker"])
            combo.setCurrentText(settings.get("style", "Normal"))
            combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Style:", combo)
            self.add_ticker_speed_row(settings, add_row)
            
            combo = QComboBox(); combo.setObjectName("article_count_combo")
            combo.addItems([str(i) for i in range(1, 21)])
            combo.setCurrentText(str(settings.get("article_count", 5)))
            combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Article Count:", combo)
            
            entry = QLineEdit(); entry.setObjectName("max_width_entry")
            entry.setText(str(settings.get("max_width_chars", 50)))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Max Width (chars):", entry)

        elif widget_type == "sports":
            list_widget = QListWidget(); list_widget.setObjectName("sports_config_list")
            for config in settings.get("configs", []):
                teams = ", ".join(config.get("teams", [])) if config.get("teams") else "All"
                list_widget.addItem(f"{config.get('league')}: {teams}")
            list_widget.itemChanged.connect(self.save_current_widget_ui_to_config)
            list_widget.setMinimumHeight(84)
            list_widget.setMaximumHeight(128)
            add_row("Leagues and teams:", list_widget)
            
            input_layout = QFormLayout()
            input_layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
            input_layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            input_layout.setVerticalSpacing(10)
            league_input = QComboBox(); league_input.setObjectName("sports_league_combo")
            for league, label in SPORTS_LEAGUE_OPTIONS.items():
                league_input.addItem(label, league)
            team_input = QComboBox(); team_input.setObjectName("sports_team_combo")
            team_input.setEditable(True)
            team_input.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            team_input.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            team_input.setMinimumContentsLength(12)
            team_input.setToolTip("Select a team or type abbreviations, for example STL, CHC. Choose All Teams for the full league.")
            self.update_sports_team_combo(league_input, team_input)
            league_input.currentTextChanged.connect(lambda *_: self.update_sports_team_combo(league_input, team_input))
            add_btn = QPushButton("Add selection")
            add_btn.setObjectName("primaryButton")
            add_btn.clicked.connect(lambda: self.add_sport_config(list_widget, league_input, team_input))
            reload_btn = QPushButton("Reload Teams")
            reload_btn.clicked.connect(lambda: self.reload_sports_teams(league_input, team_input))
            input_layout.addRow("League:", league_input)
            input_layout.addRow("Team:", team_input)
            self.widget_settings_layout.addLayout(input_layout)
            team_status = QLabel("Choose a team, or type abbreviations separated by commas.")
            team_status.setObjectName("sports_team_status")
            team_status.setWordWrap(True)
            self.widget_settings_layout.addWidget(team_status)
            
            rem_btn = QPushButton("Remove Selected")
            rem_btn.clicked.connect(lambda: self.remove_list_item(list_widget))
            sports_actions = QHBoxLayout()
            sports_actions.addWidget(add_btn)
            sports_actions.addWidget(rem_btn)
            sports_actions.addWidget(reload_btn)
            sports_actions.addStretch()
            self.widget_settings_layout.addLayout(sports_actions)

            combo = QComboBox(); combo.setObjectName("tz_combo")
            combo.addItem("Use application timezone", "")
            combo.addItems(pytz.all_timezones)
            combo.setCurrentText(settings.get("timezone") or "Use application timezone")
            combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Timezone:", combo)
            
            combo = QComboBox(); combo.setObjectName("style_combo")
            combo.addItems(["Normal", "Ticker"])
            combo.setCurrentText(settings.get("style", "Normal"))
            combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Style:", combo)
            self.add_ticker_speed_row(settings, add_row)
            refresh_hint = QLabel("Scores refresh every minute. Dates and start times use the timezone above.")
            refresh_hint.setWordWrap(True)
            self.widget_settings_layout.addWidget(refresh_hint)

        elif widget_type == "stock":
            entry = QLineEdit(); entry.setObjectName("api_key_entry")
            entry.setText(settings.get("api_key", ""))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("FMP API Key:", entry)
            
            entry = QLineEdit(); entry.setObjectName("symbols_entry")
            entry.setText(", ".join(settings.get("symbols", [])))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Symbols (comma sep):", entry)
            
            combo = QComboBox(); combo.setObjectName("style_combo")
            combo.addItems(["Normal", "Ticker"])
            combo.setCurrentText(settings.get("style", "Normal"))
            combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Style:", combo)
            self.add_ticker_speed_row(settings, add_row)

        elif widget_type == "countdown":
            entry = QLineEdit(); entry.setObjectName("countdown_name_entry")
            entry.setText(settings.get("name", "New Event"))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Event Name:", entry)
            
            entry = QLineEdit(); entry.setObjectName("countdown_datetime_entry")
            entry.setPlaceholderText("YYYY-MM-DD HH:MM:SS")
            entry.setText(settings.get("datetime", ""))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Target Date/Time:", entry)

        elif widget_type == "history":
            entry = QLineEdit(); entry.setObjectName("max_width_entry")
            entry.setText(str(settings.get("max_width_chars", 50)))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Max Width (chars):", entry)

        elif widget_type == "weatherradar":
            source = QComboBox(); source.setObjectName("radar_source_combo")
            for key, info in RADAR_SOURCES.items():
                source.addItem(info["label"], key)
            source.setCurrentIndex(max(0, source.findData(settings.get("source", "national"))))
            source.currentIndexChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Radar:", source)
            refresh = QSpinBox(); refresh.setObjectName("radar_refresh_minutes")
            refresh.setRange(1, 60)
            refresh.setValue(settings.get("refresh_minutes", 5))
            refresh.valueChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Refresh every (minutes):", refresh)
            scale = QSlider(Qt.Orientation.Horizontal); scale.setObjectName("radar_scale_slider")
            scale.setRange(10, 100)
            scale.setValue(int(settings.get("image_scale", 0.45) * 100))
            scale.valueChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Radar Width (% screen):", scale)

        elif widget_type == "photomemories":
            combo = QComboBox(); combo.setObjectName("photo_source_combo")
            combo.addItems(["Folder (Rotate)", "Single Photo"])
            source_mode = settings.get("source_mode", "folder")
            combo.setCurrentText("Single Photo" if source_mode == "single" else "Folder (Rotate)")
            combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Source:", combo)

            file_row = QHBoxLayout()
            file_entry = QLineEdit(); file_entry.setObjectName("photo_file_entry")
            file_entry.setText(settings.get("single_file", ""))
            file_entry.textChanged.connect(self.save_current_widget_ui_to_config)
            file_row.addWidget(file_entry)
            file_browse_btn = QPushButton("Browse...")
            file_browse_btn.clicked.connect(lambda _=False, e=file_entry: self.select_image_for_entry(e))
            file_row.addWidget(file_browse_btn)
            file_widget = QWidget()
            file_widget.setLayout(file_row)
            add_row("Single Photo:", file_widget)

            folder_row = QHBoxLayout()
            entry = QLineEdit(); entry.setObjectName("photo_folder_entry")
            entry.setText(settings.get("folder", ""))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            folder_row.addWidget(entry)
            browse_btn = QPushButton("Browse...")
            browse_btn.clicked.connect(lambda _=False, e=entry: self.select_folder_for_entry(e))
            folder_row.addWidget(browse_btn)
            folder_widget = QWidget()
            folder_widget.setLayout(folder_row)
            add_row("Photo Folder:", folder_widget)

            refresh_combo = QComboBox(); refresh_combo.setObjectName("photo_refresh_combo")
            refresh_combo.addItems([str(i) for i in [1, 5, 10, 15, 30, 60, 120, 180, 360, 720, 1440]])
            refresh_combo.setEditable(True)
            refresh_combo.setCurrentText(str(settings.get("refresh_minutes", 60)))
            refresh_combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Folder Refresh (min):", refresh_combo)

            entry = QLineEdit(); entry.setObjectName("photo_name_chars_entry")
            entry.setText(str(settings.get("max_name_chars", 45)))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Max Filename Chars:", entry)

            scale_slider = QSlider(Qt.Orientation.Horizontal); scale_slider.setObjectName("photo_scale_slider")
            scale_slider.setRange(10, 100)
            scale_slider.setValue(int(settings.get("image_scale", 0.35) * 100))
            scale_slider.valueChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Photo Width (% screen):", scale_slider)

        elif widget_type == "flightboard":
            entry = QLineEdit(); entry.setObjectName("flight_number_entry")
            entry.setText(settings.get("flight_number", ""))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Flight # (e.g. AA100):", entry)

            entry = QLineEdit(); entry.setObjectName("flight_api_key_entry")
            entry.setText(settings.get("api_key", ""))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("AviationStack API Key:", entry)

        elif widget_type == "energyprice":
            combo = QComboBox(); combo.setObjectName("energy_mode_combo")
            combo.addItems(["manual", "url"])
            combo.setCurrentText(settings.get("mode", "manual"))
            combo.currentTextChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Mode:", combo)

            entry = QLineEdit(); entry.setObjectName("energy_manual_price_entry")
            entry.setText(str(settings.get("manual_price", 0.12)))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Manual Price:", entry)

            entry = QLineEdit(); entry.setObjectName("energy_currency_entry")
            entry.setText(settings.get("currency_symbol", "$"))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Currency Symbol:", entry)

            entry = QLineEdit(); entry.setObjectName("energy_unit_entry")
            entry.setText(settings.get("unit", "kWh"))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Unit:", entry)

            entry = QLineEdit(); entry.setObjectName("energy_url_entry")
            entry.setText(settings.get("price_url", ""))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Price JSON URL:", entry)

            entry = QLineEdit(); entry.setObjectName("energy_json_key_entry")
            entry.setText(settings.get("json_key", ""))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("JSON Path (dot):", entry)

        elif widget_type == "package":
            entry = QLineEdit(); entry.setObjectName("package_company_entry")
            entry.setText(settings.get("company", "ups"))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Company Slug:", entry)

            entry = QLineEdit(); entry.setObjectName("package_tracking_entry")
            entry.setText(settings.get("tracking_number", ""))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Tracking Number:", entry)

            entry = QLineEdit(); entry.setObjectName("package_api_key_entry")
            entry.setText(settings.get("api_key", ""))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("AfterShip API Key:", entry)

        elif widget_type in ("sunrise", "sunrisesunset"):
            entry = QLineEdit(); entry.setObjectName("sun_lat_entry")
            entry.setText(str(settings.get("lat", 38.624)))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Latitude:", entry)

            entry = QLineEdit(); entry.setObjectName("sun_lon_entry")
            entry.setText(str(settings.get("lon", -90.184)))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Longitude:", entry)

        elif widget_type == "astronomy":
            entry = QLineEdit(); entry.setObjectName("astro_lat_entry")
            entry.setText(str(settings.get("lat", 38.624)))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Latitude:", entry)

            entry = QLineEdit(); entry.setObjectName("astro_lon_entry")
            entry.setText(str(settings.get("lon", -90.184)))
            entry.textChanged.connect(self.save_current_widget_ui_to_config)
            add_row("Longitude:", entry)

        layout_toggle = QPushButton("Layout and visibility  ▸")
        layout_toggle.setCheckable(True)
        layout_toggle.toggled.connect(layout_controls.setVisible)
        layout_toggle.toggled.connect(lambda opened: layout_toggle.setText(
            "Layout and visibility  ▾" if opened else "Layout and visibility  ▸"))
        self.widget_settings_layout.addWidget(layout_toggle)
        self.widget_settings_layout.addWidget(layout_controls)
        for button in new_container.findChildren(QPushButton):
            button.setAutoDefault(False)

    def refresh_selected_widget(self, name):
        self.flush_pending_settings()
        self.parent.refresh_widget(name)

    def test_calendar(self, name):
        self.flush_pending_settings()
        label = self.widget_settings_area.findChild(QLabel, "calendar_preview_result")
        label.setText("Checking calendars…")
        snapshot = json.loads(json.dumps(self.config))
        def worker():
            try:
                result = preview_calendar(snapshot, name)
            except Exception:
                result = {"events": [], "warning": "Could not read this calendar. Check its URL and timezone.", "timezone": ""}
            try:
                self.calendar_preview_ready.emit(name, result)
            except RuntimeError:
                pass  # Settings were closed while the request was running.
        self.parent.widget_manager.executor.submit(worker)

    def show_calendar_preview(self, name, result):
        if self.widget_settings_area.property("current_widget") != name:
            return
        label = self.widget_settings_area.findChild(QLabel, "calendar_preview_result")
        if label:
            lines = result["events"] or ["No events in the next 30 days."]
            label.setText("\n".join([result["timezone"], *lines, result["warning"]]).strip())

    def save_current_widget_ui_to_config(self, *args): # Modified to accept *args
        widget_name = self.widget_settings_area.property("current_widget")
        if not widget_name or widget_name not in self.config.get("widget_positions", {}):
            return
        
        if "widget_settings" not in self.config:
            self.config["widget_settings"] = {}
        if widget_name not in self.config["widget_settings"]:
            self.config["widget_settings"][widget_name] = {}
            
        settings = self.config["widget_settings"][widget_name]
        widget_type = widget_name.split("_")[0]
        layout = self.parent.get_widget_layout(widget_name)

        # Common settings
        minimum = self.widget_settings_area.findChild(QSpinBox, "minimum_text_size")
        if minimum:
            settings["minimum_text_size"] = minimum.value()
        fixed = self.widget_settings_area.findChild(QCheckBox, "layout_fixed_size")
        if fixed:
            changed = layout.get("fixed_size", False) != fixed.isChecked()
            layout["fixed_size"] = fixed.isChecked()
            if changed:
                layout["fit_scale_x"] = layout["fit_scale_y"] = 1.0
            if fixed.isChecked():
                for axis in ("width", "height"):
                    spin = self.widget_settings_area.findChild(QSpinBox, "layout_" + axis)
                    if spin:
                        layout[axis] = spin.value() / 100
        slider = self.widget_settings_area.findChild(QSlider, "font_size_slider")
        if slider:
             settings["font_scale"] = slider.value() / 100.0
        anchor_combo = self.widget_settings_area.findChild(QComboBox, "layout_anchor_combo")
        if anchor_combo:
            layout["anchor"] = anchor_combo.currentText()
        z_spin = self.widget_settings_area.findChild(QSpinBox, "layout_z_spin")
        if z_spin:
            layout["z"] = int(z_spin.value())
        lock_check = self.widget_settings_area.findChild(QCheckBox, "layout_locked_check")
        if lock_check:
            layout["locked"] = lock_check.isChecked()
        page_combo = self.widget_settings_area.findChild(QComboBox, "layout_page_combo")
        if page_combo:
            layout["page"] = (page_combo.currentText() or "default").strip() or "default"
            if layout["page"] not in self.config.get("layout_pages", []):
                self.config.setdefault("layout_pages", []).append(layout["page"])
        group_entry = self.widget_settings_area.findChild(QLineEdit, "layout_group_entry")
        if group_entry:
            layout["group"] = group_entry.text().strip()
        rules = layout.setdefault("visibility_rules", default_visibility_rules())
        vis_enabled = self.widget_settings_area.findChild(QCheckBox, "visibility_enabled_check")
        if vis_enabled:
            rules["enabled"] = vis_enabled.isChecked()
        start_entry = self.widget_settings_area.findChild(QLineEdit, "visibility_start_entry")
        if start_entry:
            rules["start_time"] = start_entry.text().strip()
        end_entry = self.widget_settings_area.findChild(QLineEdit, "visibility_end_entry")
        if end_entry:
            rules["end_time"] = end_entry.text().strip()
        days_entry = self.widget_settings_area.findChild(QLineEdit, "visibility_days_entry")
        if days_entry:
            rules["days"] = [part.strip() for part in days_entry.text().split(",") if part.strip()]

        if widget_type == "time":
            combo = self.widget_settings_area.findChild(QComboBox, "time_format_combo")
            if combo: settings["format"] = combo.currentText()
        elif widget_type == "date":
            combo = self.widget_settings_area.findChild(QComboBox, "date_format_combo")
            if combo: settings["format"] = combo.currentText()
        elif widget_type == "worldclock":
            combo = self.widget_settings_area.findChild(QComboBox, "tz_combo")
            if combo: settings["timezone"] = "" if combo.currentData() == "" else combo.currentText()
            entry = self.widget_settings_area.findChild(QLineEdit, "display_name_entry")
            if entry: settings["display_name"] = entry.text()
        elif widget_type == "weatherforecast":
            entry = self.widget_settings_area.findChild(QLineEdit, "location_entry")
            if entry: settings["location"] = entry.text()
            combo = self.widget_settings_area.findChild(QComboBox, "style_combo")
            if combo: settings["style"] = combo.currentText()
        elif widget_type == "ical":
            combo = self.widget_settings_area.findChild(QComboBox, "tz_combo")
            if combo: settings["timezone"] = "" if combo.currentData() == "" else combo.currentText()
            combo = self.widget_settings_area.findChild(QComboBox, "ical_style_combo")
            if combo: settings["style"] = combo.currentText()
            feeds_container = self.widget_settings_area.findChild(QWidget, "ical_feeds_container")
            if feeds_container and feeds_container.layout():
                feeds = []
                for i in range(feeds_container.layout().count()):
                    row = feeds_container.layout().itemAt(i).widget()
                    if not row:
                        continue
                    name_entry = row.findChild(QLineEdit, "feed_name_entry")
                    url_entry = row.findChild(QLineEdit, "feed_url_entry")
                    color_mode = row.findChild(QComboBox, "feed_color_mode_combo")
                    url = url_entry.text().strip() if url_entry else ""
                    if not url:
                        continue
                    color = ""
                    if color_mode and color_mode.currentText() == "Custom Color":
                        color = (row.property("feed_color") or "").strip()
                    feeds.append({
                        "url": url,
                        "name": name_entry.text().strip() if name_entry else "",
                        "color": color,
                    })
                settings["feeds"] = feeds
                settings.pop("urls", None)
            combo = self.widget_settings_area.findChild(QComboBox, "ical_day_event_limit_combo")
            if combo:
                try: settings["day_event_limit"] = int(combo.currentText())
                except ValueError: pass
        elif widget_type == "commute":
            combo = self.widget_settings_area.findChild(QComboBox, "tz_combo")
            if combo: settings["timezone"] = "" if combo.currentData() == "" else combo.currentText()
            list_widget = self.widget_settings_area.findChild(QListWidget, "url_list")
            if list_widget:
                settings["urls"] = [list_widget.item(i).text() for i in range(list_widget.count())]
            entry = self.widget_settings_area.findChild(QLineEdit, "commute_minutes_entry")
            if entry:
                try: settings["commute_minutes"] = int(entry.text())
                except ValueError: pass
            entry = self.widget_settings_area.findChild(QLineEdit, "prep_minutes_entry")
            if entry:
                try: settings["prep_minutes"] = int(entry.text())
                except ValueError: pass
            entry = self.widget_settings_area.findChild(QLineEdit, "lookahead_hours_entry")
            if entry:
                try: settings["lookahead_hours"] = int(entry.text())
                except ValueError: pass
        elif widget_type == "dailyagenda":
            combo = self.widget_settings_area.findChild(QComboBox, "tz_combo")
            if combo: settings["timezone"] = "" if combo.currentData() == "" else combo.currentText()
            list_widget = self.widget_settings_area.findChild(QListWidget, "url_list")
            if list_widget:
                settings["urls"] = [list_widget.item(i).text() for i in range(list_widget.count())]
            combo = self.widget_settings_area.findChild(QComboBox, "max_events_combo")
            if combo:
                try: settings["max_events"] = int(combo.currentText())
                except ValueError: pass
            combo = self.widget_settings_area.findChild(QComboBox, "days_ahead_combo")
            if combo:
                try: settings["days_ahead"] = int(combo.currentText())
                except ValueError: pass
        elif widget_type == "rss":
            entry = self.widget_settings_area.findChild(QLineEdit, "title_entry")
            if entry: settings["title"] = entry.text()
            list_widget = self.widget_settings_area.findChild(QListWidget, "url_list")
            if list_widget:
                settings["urls"] = [list_widget.item(i).text() for i in range(list_widget.count())]
            combo = self.widget_settings_area.findChild(QComboBox, "style_combo")
            if combo: settings["style"] = combo.currentText()
            slider = self.widget_settings_area.findChild(QSlider, "ticker_speed_slider")
            if slider: settings["ticker_speed"] = int(slider.value())
            combo = self.widget_settings_area.findChild(QComboBox, "article_count_combo")
            if combo: settings["article_count"] = int(combo.currentText())
            entry = self.widget_settings_area.findChild(QLineEdit, "max_width_entry")
            if entry:
                try: settings["max_width_chars"] = int(entry.text())
                except ValueError: pass
        elif widget_type == "sports":
            list_widget = self.widget_settings_area.findChild(QListWidget, "sports_config_list")
            if list_widget:
                configs = []
                for i in range(list_widget.count()):
                    text = list_widget.item(i).text()
                    parts = text.split(":", 1)
                    if len(parts) == 2:
                        league = parts[0].strip()
                        teams_str = parts[1].strip()
                        teams = [t.strip().upper() for t in teams_str.split(",") if t.strip()] if teams_str.lower() not in ("all", "all teams") and teams_str else []
                        configs.append({"league": league.upper(), "teams": teams})
                settings["configs"] = configs
            combo = self.widget_settings_area.findChild(QComboBox, "tz_combo")
            if combo: settings["timezone"] = "" if combo.currentData() == "" else combo.currentText()
            combo = self.widget_settings_area.findChild(QComboBox, "style_combo")
            if combo: settings["style"] = combo.currentText()
            slider = self.widget_settings_area.findChild(QSlider, "ticker_speed_slider")
            if slider: settings["ticker_speed"] = int(slider.value())
        elif widget_type == "stock":
            entry = self.widget_settings_area.findChild(QLineEdit, "api_key_entry")
            if entry: settings["api_key"] = entry.text()
            entry = self.widget_settings_area.findChild(QLineEdit, "symbols_entry")
            if entry: settings["symbols"] = [s.strip() for s in entry.text().split(",")]
            combo = self.widget_settings_area.findChild(QComboBox, "style_combo")
            if combo: settings["style"] = combo.currentText()
            slider = self.widget_settings_area.findChild(QSlider, "ticker_speed_slider")
            if slider: settings["ticker_speed"] = int(slider.value())
        elif widget_type == "countdown":
            entry = self.widget_settings_area.findChild(QLineEdit, "countdown_name_entry")
            if entry: settings["name"] = entry.text()
            entry = self.widget_settings_area.findChild(QLineEdit, "countdown_datetime_entry")
            if entry: settings["datetime"] = entry.text()
        elif widget_type == "history":
            entry = self.widget_settings_area.findChild(QLineEdit, "max_width_entry")
            if entry:
                try: settings["max_width_chars"] = int(entry.text())
                except ValueError: pass
        elif widget_type == "weatherradar":
            source = self.widget_settings_area.findChild(QComboBox, "radar_source_combo")
            if source:
                changed = settings.get("source", "national") != source.currentData()
                if changed:
                    self.parent.remember_layout_regions()
                settings["source"] = source.currentData()
                if changed:
                    self.parent.widget_manager.widgets[widget_name].refresh_now(self.parent)
            refresh = self.widget_settings_area.findChild(QSpinBox, "radar_refresh_minutes")
            if refresh: settings["refresh_minutes"] = refresh.value()
            scale = self.widget_settings_area.findChild(QSlider, "radar_scale_slider")
            if scale: settings["image_scale"] = scale.value() / 100.0
        elif widget_type == "photomemories":
            combo = self.widget_settings_area.findChild(QComboBox, "photo_source_combo")
            if combo:
                settings["source_mode"] = "single" if combo.currentText() == "Single Photo" else "folder"
            entry = self.widget_settings_area.findChild(QLineEdit, "photo_file_entry")
            if entry:
                settings["single_file"] = entry.text()
            entry = self.widget_settings_area.findChild(QLineEdit, "photo_folder_entry")
            if entry: settings["folder"] = entry.text()
            combo = self.widget_settings_area.findChild(QComboBox, "photo_refresh_combo")
            if combo:
                try:
                    settings["refresh_minutes"] = int(combo.currentText())
                except ValueError:
                    pass
            entry = self.widget_settings_area.findChild(QLineEdit, "photo_name_chars_entry")
            if entry:
                try: settings["max_name_chars"] = int(entry.text())
                except ValueError: pass
            slider = self.widget_settings_area.findChild(QSlider, "photo_scale_slider")
            if slider:
                settings["image_scale"] = slider.value() / 100.0
            # Apply photo setting changes immediately without waiting for the next timer tick.
            widget = self.parent.widget_manager.widgets.get(widget_name)
            if widget and hasattr(widget, "_update_text"):
                try:
                    widget._update_text()
                except Exception as e:
                    print(f"Photo widget immediate update error: {e}")
        elif widget_type == "flightboard":
            entry = self.widget_settings_area.findChild(QLineEdit, "flight_number_entry")
            if entry: settings["flight_number"] = entry.text()
            entry = self.widget_settings_area.findChild(QLineEdit, "flight_api_key_entry")
            if entry: settings["api_key"] = entry.text()
        elif widget_type == "energyprice":
            combo = self.widget_settings_area.findChild(QComboBox, "energy_mode_combo")
            if combo: settings["mode"] = combo.currentText()
            entry = self.widget_settings_area.findChild(QLineEdit, "energy_manual_price_entry")
            if entry:
                try: settings["manual_price"] = float(entry.text())
                except ValueError: pass
            entry = self.widget_settings_area.findChild(QLineEdit, "energy_currency_entry")
            if entry: settings["currency_symbol"] = entry.text()
            entry = self.widget_settings_area.findChild(QLineEdit, "energy_unit_entry")
            if entry: settings["unit"] = entry.text()
            entry = self.widget_settings_area.findChild(QLineEdit, "energy_url_entry")
            if entry: settings["price_url"] = entry.text()
            entry = self.widget_settings_area.findChild(QLineEdit, "energy_json_key_entry")
            if entry: settings["json_key"] = entry.text()
        elif widget_type == "package":
            entry = self.widget_settings_area.findChild(QLineEdit, "package_company_entry")
            if entry: settings["company"] = entry.text()
            entry = self.widget_settings_area.findChild(QLineEdit, "package_tracking_entry")
            if entry: settings["tracking_number"] = entry.text()
            entry = self.widget_settings_area.findChild(QLineEdit, "package_api_key_entry")
            if entry: settings["api_key"] = entry.text()
        elif widget_type in ("sunrise", "sunrisesunset"):
            entry = self.widget_settings_area.findChild(QLineEdit, "sun_lat_entry")
            if entry:
                try: settings["lat"] = float(entry.text())
                except ValueError: pass
            entry = self.widget_settings_area.findChild(QLineEdit, "sun_lon_entry")
            if entry:
                try: settings["lon"] = float(entry.text())
                except ValueError: pass
        elif widget_type == "astronomy":
            entry = self.widget_settings_area.findChild(QLineEdit, "astro_lat_entry")
            if entry:
                try: settings["lat"] = float(entry.text())
                except ValueError: pass
            entry = self.widget_settings_area.findChild(QLineEdit, "astro_lon_entry")
            if entry:
                try: settings["lon"] = float(entry.text())
                except ValueError: pass
        
        self.parent.configure_ticker_timer()
        self.parent.central_widget.update()

    def accept(self):
        self.background_load_timer.stop()
        self.save_current_widget_ui_to_config()
        self.parent.save_config()
        self.parent.remote_audio_manager.apply(self.config.get("remote_audio"))
        self.parent.widget_manager.restart_updates() # Restart updates only on save
        self.parent.restart_camera() # Ensure camera/background changes are applied
        super().accept()

    def reject(self):
        self.background_load_timer.stop()
        self.parent.config.clear()
        self.parent.config.update(self.original_config)
        self.parent.remote_audio_manager.apply(self.parent.config.get("remote_audio"))
        self.parent.set_fullscreen(self.parent.config.get("fullscreen", True))
        self.parent.restart_camera()
        self.parent.widget_manager.config = self.parent.config
        self.parent.widget_manager.load_widgets()
        self.parent.apply_performance_settings()
        self.parent.apply_scene_schedule()
        if self.original_config.get("web_server_enabled"):
            self.parent.start_web_server()
        else:
            self.parent.stop_web_server()
        super().reject()

    def clear_layout(self, layout):
        while layout.count():
            child = layout.takeAt(0)
            if child.widget():
                child.widget().setParent(None)
                child.widget().deleteLater()
            elif child.layout():
                self.clear_layout(child.layout())

class MagicMirrorApp(QMainWindow):
    remote_config_update_requested = Signal()
    remote_config_replace_requested = Signal(dict)
    widget_text_update_requested = Signal(str, str, bool)
    widget_instance_text_update_requested = Signal(object, str, bool)
    ui_call_requested = Signal(object)
    background_image_ready = Signal(int, object, str, float)
    background_source_ready = Signal(int, object, str)
    background_status_changed = Signal(str)

    def __init__(self):
        super().__init__()
        self.edit_mode = False
        self.drag_data = {"widget": None, "start_pos": None, "start_widget_pos": None, "mode": "move", "start_scale": None}
        self.widget_delete_hitboxes = {}
        self.widget_resize_hitboxes = {}
        self.add_widget_button_rect = None
        self.undo_stack = []
        self.redo_stack = []
        self.alignment_guides = []
        self.selected_widgets = set()
        self.layout_feedback = ""
        self.layout_blocked = False
        self.error_message = ""
        self.background_status = ""
        self.config_mutex = QMutex()
        self.web_server = None
        self.preview_image_data = None
        self.preview_image_mutex = QMutex()
        self.source_fps = 0.0
        self.media_backend = None
        self.media_backend_name = "none"
        self.background_processing_ms = 0.0
        self._last_background_image_key = None
        self.background_image_ready.connect(self.apply_background_image, Qt.ConnectionType.QueuedConnection)
        self.background_source_ready.connect(self.apply_background_source, Qt.ConnectionType.QueuedConnection)
        self.frame_pipeline = FramePipeline(self.background_image_ready.emit, self.background_source_ready.emit)
        self.current_scene_name = ""
        self._last_config_backup_time = 0.0
        self.recovery_notice = ""
        self.remote_config_update_requested.connect(self.apply_remote_config, Qt.ConnectionType.QueuedConnection)
        self.remote_config_replace_requested.connect(self.replace_remote_config, Qt.ConnectionType.QueuedConnection)
        self.widget_text_update_requested.connect(self.apply_widget_text_update, Qt.ConnectionType.QueuedConnection)
        self.widget_instance_text_update_requested.connect(self.apply_widget_instance_text_update, Qt.ConnectionType.QueuedConnection)
        self.ui_call_requested.connect(self._execute_ui_call, Qt.ConnectionType.QueuedConnection)
        self.load_config()
        self.remote_audio_manager = RemoteAudioManager()
        self.remote_audio_manager.apply(self.config.get("remote_audio"))

        self.setWindowTitle("Magic Mirror")
        self.central_widget = None
        self.create_render_surface()

        self.widget_manager = WidgetManager(self, self.config)
        self.setup_camera()
        self.setup_overlay()
        self.set_fullscreen(self.config.get("fullscreen", True))
        self.apply_performance_settings()
        
        # Tickers animate independently from static mirror content.
        self.ticker_timer = QTimer(self)
        self.ticker_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.ticker_timer.timeout.connect(self.update_tickers)
        self.configure_ticker_timer()

        self.scene_scheduler_timer = QTimer(self)
        self.scene_scheduler_timer.timeout.connect(self.apply_scene_schedule)
        self.scene_scheduler_timer.start(60000)
        self.apply_scene_schedule()

        # Start Web Server if enabled
        if self.config.get("web_server_enabled", False):
            self.start_web_server()
        self.show_onboarding_if_needed()

    def detect_available_cameras(self, force=False):
        now = time.monotonic()
        cached = getattr(self, "_camera_detection_cache", None)
        if not force and cached and now - cached[0] < 30:
            return list(cached[1])
        available = []
        for i in range(10):
            cap = cv2.VideoCapture(i)
            if cap.isOpened():
                available.append(i)
            cap.release()
        self._camera_detection_cache = (now, list(available))
        return available

    def is_camera_active(self):
        # Renaming might be too much refactoring, let's just update logic
        mode = self.config.get("background_mode", "Camera")
        if mode == "None": return False
        if mode == "Image": return self.static_image is not None
        if mode in ["Camera", "Video", "YouTube"]:
            return self.media_backend is not None and self.media_backend.is_open()
        return False

    def invalidate_text_overlay(self):
        overlay = getattr(getattr(self, "central_widget", None), "overlay_widget", None)
        if overlay is not None and hasattr(overlay, "invalidate_cache"):
            overlay.invalidate_cache()

    def draw_background_pixmap(self, painter, target_rect, pixmap):
        fit_mode = self.config.get("background_fit_mode", "fill")
        if fit_mode == "fit":
            scaled = pixmap.scaled(target_rect.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            x = target_rect.x() + (target_rect.width() - scaled.width()) // 2
            y = target_rect.y() + (target_rect.height() - scaled.height()) // 2
            target = QRect(x, y, scaled.width(), scaled.height())
            source = scaled.rect()
        else:
            scaled = pixmap.scaled(target_rect.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
            crop_x = float(self.config.get("background_crop_x", 0.5))
            crop_y = float(self.config.get("background_crop_y", 0.5))
            max_x = max(0, scaled.width() - target_rect.width())
            max_y = max(0, scaled.height() - target_rect.height())
            src_x = int(max_x * max(0.0, min(1.0, crop_x)))
            src_y = int(max_y * max(0.0, min(1.0, crop_y)))
            target = target_rect
            source = QRect(src_x, src_y, target_rect.width(), target_rect.height())
        painter.drawPixmap(target, scaled, source)
        if self.config.get("liquid_glass") and not target_rect.isEmpty():
            # Downsample once for all frosted panels. Reuse still images across
            # clock updates and never read back from the screen or graphics card.
            key = (pixmap.cacheKey(), target_rect.size(), target, source, self.config["background_opacity"])
            if key != getattr(self, "_glass_key", None):
                blur = QPixmap(max(1, target_rect.width() // 24), max(1, target_rect.height() // 24))
                blur.fill(Qt.GlobalColor.black)
                with QPainter(blur) as sample:
                    sample.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                    sample.setWindow(target_rect)
                    sample.setOpacity(1. - self.config["background_opacity"])
                    sample.drawPixmap(target, scaled, source)
                self.glass_backdrop = blur, target_rect.size()
                self._glass_key = key

    def draw_widget_layer(self, painter):
        self.draw_all_widgets(painter)
        if self.error_message:
            painter.setPen(QColor(255, 80, 80))
            font = QFont(self.config.get("font_family", "Helvetica"))
            font.setPointSizeF(14)
            font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
            font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
            painter.setFont(font)
            metrics = painter.fontMetrics()
            lines = self.error_message.split("\n")
            w = max(metrics.horizontalAdvance(l) for l in lines) + 20
            h = sum(metrics.height() for _ in lines) + (len(lines) - 1) * 5 + 20
            x, y = 20, 20
            painter.fillRect(QRect(x, y, w, h), QColor(0, 0, 0, 160))
            painter.setPen(QColor(255, 255, 255))
            for i, line in enumerate(lines):
                baseline = y + 20 + i * (metrics.height() + 5) + metrics.ascent()
                painter.drawText(QPoint(x + 10, baseline), line)

    def create_render_surface(self):
        widget_cls = CpuVideoLabel
        new_widget = widget_cls(self)
        new_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        interaction_target = getattr(new_widget, "interaction_widget", new_widget)
        interaction_target.setMouseTracking(True)
        interaction_target.mousePressEvent = self.central_widget_mouse_press
        interaction_target.mouseMoveEvent = self.central_widget_mouse_move
        interaction_target.mouseReleaseEvent = self.central_widget_mouse_release
        if self.central_widget is not None:
            new_widget.set_pixmap(self.central_widget._pixmap)
        self.central_widget = new_widget
        self.setCentralWidget(self.central_widget)
        self.refresh_overlay_buttons()

    def recreate_render_surface(self):
        old_pixmap = QPixmap()
        if self.central_widget is not None:
            old_pixmap = self.central_widget._pixmap
        self.create_render_surface()
        if not old_pixmap.isNull():
            self.central_widget.set_pixmap(old_pixmap)
        self.central_widget.update()
        self.save_config()

    def get_target_render_fps(self):
        try:
            configured_fps = max(1, int(self.config.get("camera_fps", 30)))
        except (TypeError, ValueError):
            configured_fps = 30
        if self.config.get("low_power_mode", False):
            return min(configured_fps, 15)

        mode = self.config.get("background_mode", "Camera")
        source_fps = float(getattr(self, "source_fps", 0.0) or 0.0)
        if mode in ("Video", "YouTube") and source_fps >= 50:
            return min(60, max(configured_fps, int(round(source_fps))))
        return configured_fps

    def is_dynamic_background(self):
        return self.config.get("background_mode", "Camera") in {"Camera", "Video", "YouTube"}

    def has_active_tickers(self):
        for widget_name in self.widget_manager.widgets:
            settings = self.config.get("widget_settings", {}).get(widget_name, {})
            if settings.get("style") == "Ticker" and self.widget_is_visible(widget_name):
                return True
        return False

    def configure_ticker_timer(self):
        if not hasattr(self, "ticker_timer"):
            return
        if self.has_active_tickers():
            interval = 80 if self.config.get("low_power_mode", False) else 33
            if not self.ticker_timer.isActive() or self.ticker_timer.interval() != interval:
                self.ticker_timer.start(interval)
        else:
            self.ticker_timer.stop()

    def configure_capture(self):
        if not self.cap or not self.cap.isOpened():
            self.source_fps = 0.0
            return
        try:
            self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
        try:
            detected_fps = float(self.cap.get(cv2.CAP_PROP_FPS) or 0.0)
        except Exception:
            detected_fps = 0.0
        if detected_fps <= 1 or detected_fps > 240:
            detected_fps = 0.0
        self.source_fps = detected_fps
        if hasattr(self, "timer") and self.timer:
            self.timer.start(max(1, int(1000 / self.get_target_render_fps())))

    def get_preferred_youtube_stream_urls(self, info):
        return preferred_stream_urls(info, self.config.get("youtube_quality", "Best Available"))

    def get_default_widget_settings(self, widget_type):
        settings = json.loads(json.dumps(WIDGET_REGISTRY.get(widget_type, {}).get("default_settings", {})))
        if widget_type == "stock" and not settings.get("api_key"):
            settings["api_key"] = self.config.get("FMP_API_KEY", "")
        return settings

    def get_widget_registry_summary(self):
        available = set(WIDGET_CLASSES.keys())
        return {
            widget_type: {
                key: value
                for key, value in metadata.items()
                if key != "default_settings"
            }
            for widget_type, metadata in WIDGET_REGISTRY.items()
            if widget_type in available
        }

    def add_widget_by_type(self, widget_type):
        if "widget_positions" not in self.config:
            self.config["widget_positions"] = {}
        if "widget_settings" not in self.config:
            self.config["widget_settings"] = {}
        i = 1
        while f"{widget_type}_{i}" in self.config["widget_positions"]:
            i += 1
        widget_name = f"{widget_type}_{i}"
        self.config["widget_positions"][widget_name] = {"x": 0.5, "y": 0.5, "anchor": "center", **default_layout_meta(),
                                                        "page": self.config.get("active_page", "default")}
        self.config["widget_settings"][widget_name] = self.get_default_widget_settings(widget_type)
        self.widget_manager.load_widgets()
        self.central_widget.update()
        self.save_config()
        return widget_name

    def remove_widget_by_name(self, widget_name, confirm=True):
        if widget_name not in self.config.get("widget_positions", {}):
            return False
        if self.get_widget_layout(widget_name).get("locked"):
            return False
        if confirm:
            reply = QMessageBox.question(
                self,
                "Confirm",
                f"Remove {format_widget_display_name(widget_name)}?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply != QMessageBox.StandardButton.Yes:
                return False
        self.cancel_layout_gesture()
        self.selected_widgets.discard(widget_name)
        self.widget_delete_hitboxes.pop(widget_name, None)
        self.widget_resize_hitboxes.pop(widget_name, None)
        self.config["widget_positions"].pop(widget_name, None)
        self.config["widget_settings"].pop(widget_name, None)
        self.widget_manager.load_widgets()
        self.central_widget.update()
        self.save_config()
        return True

    def refresh_widget(self, widget_name):
        widget = self.widget_manager.widgets.get(widget_name)
        if not widget:
            raise ValueError("Widget no longer exists")
        return "Refreshing…" if widget.refresh_now(self) else "An update is already in progress."

    def get_widget_status(self, widget_name):
        issue = self.get_widget_setup_issue(widget_name)
        if issue:
            return issue
        widget = self.widget_manager.widgets.get(widget_name) if getattr(self, "widget_manager", None) else None
        if widget and getattr(widget, "refresh_in_progress", False):
            return "Refreshing…"
        if widget and getattr(widget, "calendar_warning", ""):
            return widget.calendar_warning
        if widget and getattr(widget, "showing_cached", False):
            return widget.freshness_text()
        if widget and getattr(widget, "last_error", ""):
            return "Last refresh failed"
        if not self.widget_is_visible(widget_name):
            return "Hidden now"
        return "Ready"

    def get_widget_setup_issue(self, widget_name):
        settings = self.config.get("widget_settings", {}).get(widget_name, {})
        widget_type = widget_name.split("_")[0]
        needed = WIDGET_REGISTRY.get(widget_type, {}).get("required_settings", [])
        for key in needed:
            value = settings.get(key)
            if widget_type in {"ical", "dailyagenda", "commute"} and key in {"feeds", "urls"}:
                value = collect_ical_feeds(self.config, widget_name)
            if widget_type == "photomemories" and key == "folder":
                if settings.get("source_mode", "folder") == "single":
                    value = settings.get("single_file")
                    key = "single_file"
            if isinstance(value, list) and len(value) == 0:
                return self.get_missing_setting_message(widget_type, key)
            if value in ("", None):
                return self.get_missing_setting_message(widget_type, key)
        return ""

    @staticmethod
    def get_missing_setting_message(widget_type, key):
        messages = {
            ("ical", "feeds"): "Add calendar feed",
            ("rss", "urls"): "Add RSS feed URL",
            ("sports", "configs"): "Add a sports league or team",
            ("commute", "urls"): "Add calendar URL",
            ("dailyagenda", "urls"): "Add calendar URL",
            ("stock", "api_key"): "Add stock API key",
            ("flightboard", "flight_number"): "Add flight number",
            ("flightboard", "api_key"): "Add flight API key",
            ("package", "company"): "Add carrier",
            ("package", "tracking_number"): "Add tracking number",
            ("package", "api_key"): "Add package API key",
            ("photomemories", "folder"): "Choose photo folder",
            ("photomemories", "single_file"): "Choose photo file",
        }
        return messages.get((widget_type, key), f"Set {key.replace('_', ' ')}")

    def collect_user_issues(self):
        issues = []
        for name in self.get_sorted_widget_names():
            setup_issue = self.get_widget_setup_issue(name)
            if setup_issue:
                issues.append({
                    "title": f"{format_widget_display_name(name)}: {setup_issue}",
                    "detail": f"{format_widget_display_name(name)} is missing required setup before it can show useful information.",
                    "fix_label": "Open this widget's settings.",
                    "action": "open_widget",
                    "target": name,
                })
            widget = self.widget_manager.widgets.get(name)
            last_error = getattr(widget, "last_error", "") if widget else ""
            if last_error:
                issues.append({
                    "title": f"{format_widget_display_name(name)}: refresh failed",
                    "detail": f"The widget reported: {last_error}",
                    "fix_label": "Open this widget's settings or refresh diagnostics.",
                    "action": "open_widget",
                    "target": name,
                })

        active_page = self.config.get("active_page", "default")
        visible = [name for name in self.get_sorted_widget_names() if self.widget_is_visible(name)]
        if not visible:
            issues.append({
                "title": f"Page '{active_page}' has no visible widgets",
                "detail": "The current page may look empty because no widgets are assigned to it or visible right now.",
                "fix_label": "Open Pages and assign widgets or switch page.",
                "action": "open_pages",
            })

        for rule in self.config.get("scene_schedule", []):
            page = rule.get("page", "default")
            if rule.get("enabled") and page not in self.get_layout_pages():
                issues.append({
                    "title": f"Scene '{rule.get('name', 'Scene')}' points to a missing page",
                    "detail": f"The scene is scheduled to show '{page}', but that page does not exist.",
                    "fix_label": "Open Pages and update the scene.",
                    "action": "open_pages",
                })

        if self.config.get("web_server_enabled") and self.config.get("web_server_host") not in {"127.0.0.1", "localhost", "::1"} and not self.config.get("web_server_token"):
            issues.append({
                "title": "Web manager is exposed without a token",
                "detail": "The web manager can change mirror settings. LAN access should use a token.",
                "fix_label": "Open General web settings.",
                "action": "open_general",
            })

        return issues

    def get_builtin_template_map(self):
        return {
            GLASS_TEMPLATE: ["date", "time", "calendar", "weatherforecast", "moon", "quotes", "system", "sunrise"],
            "Today": ["time", "date", "weatherforecast", "dailyagenda"],
            "Minimal Clock": ["time", "date"],
            "Daily Dashboard": ["time", "date", "weatherforecast", "dailyagenda", "commute"],
            "News Wall": ["time", "date", "rss"],
        }

    def _templates_dir(self):
        return os.path.join(os.path.dirname(os.path.abspath(CONFIG_FILE)), "templates")

    def get_available_template_names(self):
        disabled = set(self.config.get("disabled_builtin_templates", []))
        names = [n for n in self.get_builtin_template_map().keys() if n not in disabled]
        try:
            os.makedirs(self._templates_dir(), exist_ok=True)
            for fn in sorted(os.listdir(self._templates_dir())):
                if fn.lower().endswith(".json"):
                    names.append(os.path.splitext(fn)[0])
        except Exception:
            pass
        return names

    def save_current_as_template(self, template_name):
        safe = "".join(ch for ch in template_name if ch.isalnum() or ch in (" ", "-", "_")).strip() or "Template"
        path = os.path.join(self._templates_dir(), f"{safe}.json")
        os.makedirs(self._templates_dir(), exist_ok=True)
        payload = {
            "widget_positions": self.config.get("widget_positions", {}),
            "widget_settings": self.config.get("widget_settings", {}),
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        return safe

    def remove_saved_template(self, template_name):
        # Built-ins are removable from the picker by marking them disabled.
        if template_name in self.get_builtin_template_map():
            disabled = set(self.config.get("disabled_builtin_templates", []))
            disabled.add(template_name)
            self.config["disabled_builtin_templates"] = sorted(disabled)
            self.save_config()
            return True
        safe = "".join(ch for ch in template_name if ch.isalnum() or ch in (" ", "-", "_")).strip()
        if not safe:
            return False
        path = os.path.join(self._templates_dir(), f"{safe}.json")
        if not os.path.exists(path):
            return False
        try:
            os.remove(path)
            return True
        except Exception:
            return False

    def apply_template(self, template_name, *, apply_theme=True):
        # Built-in templates are additive safety presets; custom templates restore exact saved set.
        template_map = self.get_builtin_template_map()
        if template_name in self.config.get("disabled_builtin_templates", []):
            return
        if template_name == GLASS_TEMPLATE:
            self.cancel_layout_gesture()
            install_glass_layout(self.config)
            if apply_theme:
                self.config.update(THEME_PRESETS[GLASS_TEMPLATE])
            self.widget_manager.load_widgets()
            self.invalidate_text_overlay()
            self.central_widget.update()
            return
        if template_name not in template_map:
            path = os.path.join(self._templates_dir(), f"{template_name}.json")
            if os.path.exists(path):
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    self.config["widget_positions"] = data.get("widget_positions", {})
                    self.config["widget_settings"] = data.get("widget_settings", {})
                    self.widget_manager.load_widgets()
                    self.central_widget.update()
                    self.save_config()
                    return
                except Exception as e:
                    QMessageBox.warning(self, "Template Error", f"Could not load template '{template_name}':\n{e}")
                    return

        template_positions = {
            "Today": {
                "time": (0.05, 0.06),
                "date": (0.05, 0.17),
                "weatherforecast": (0.72, 0.06),
                "dailyagenda": (0.05, 0.34),
            },
            "Minimal Clock": {"time": (0.05, 0.06), "date": (0.05, 0.17)},
            "News Wall": {"time": (0.05, 0.06), "date": (0.05, 0.17), "rss": (0.58, 0.18)},
        }
        for idx, wtype in enumerate(template_map.get(template_name, []), start=1):
            existing = [name for name in self.config.get("widget_positions", {})
                        if name.startswith(f"{wtype}_") and self.get_widget_layout(name).get("page") == self.config.get("active_page", "default")]
            if existing:
                continue
            name = self.add_widget_by_type(wtype)
            if name:
                col = (idx - 1) % 3
                row = (idx - 1) // 3
                x, y = template_positions.get(template_name, {}).get(
                    wtype,
                    (0.08 + col * 0.3, 0.1 + row * 0.25),
                )
                self.config["widget_positions"][name]["x"] = x
                self.config["widget_positions"][name]["y"] = y
                self.config["widget_positions"][name]["anchor"] = "nw"
        self.widget_manager.load_widgets()
        self.central_widget.update()
        self.save_config()

    def show_onboarding_if_needed(self):
        if self.config.get("onboarding_completed", False):
            return
        dialog = OnboardingDialog(self)
        if dialog.exec():
            dialog.apply()
            self.apply_performance_settings()
            self.widget_manager.load_widgets()
            self.restart_camera()
            self.set_fullscreen(self.config.get("fullscreen", True))
            self.save_config()

    def apply_performance_settings(self):
        fps = self.get_target_render_fps()
        if self.config.get("low_power_mode", False):
            self.config["feed_refresh_interval_ms"] = max(3600000, int(self.config.get("feed_refresh_interval_ms", 3600000)))
        interval_ms = max(1, int(1000 / max(1, fps)))
        if self.is_dynamic_background() and hasattr(self, "timer") and self.timer:
            self.timer.start(interval_ms)
        elif hasattr(self, "timer") and self.timer:
            self.timer.stop()
        self.configure_ticker_timer()

    def push_undo_snapshot(self):
        snapshot = self.get_layout_snapshot()
        self.undo_stack.append(snapshot)
        if len(self.undo_stack) > 100:
            self.undo_stack = self.undo_stack[-100:]
        self.redo_stack.clear()

    def undo_layout_change(self):
        if self.cancel_widget_resize():
            return
        if not self.undo_stack:
            return
        current = self.get_layout_snapshot()
        self.redo_stack.append(current)
        self.config.update(self.undo_stack.pop())
        self.widget_manager.load_widgets()
        self.central_widget.update()
        self.save_config()

    def redo_layout_change(self):
        if self.cancel_widget_resize():
            return
        if not self.redo_stack:
            return
        current = self.get_layout_snapshot()
        self.undo_stack.append(current)
        self.config.update(self.redo_stack.pop())
        self.widget_manager.load_widgets()
        self.central_widget.update()
        self.save_config()

    def get_layout_snapshot(self):
        return json.loads(json.dumps({key: self.config.get(key, {})
                                     for key in ("widget_positions", "widget_settings", "layout_pages", "active_page")}))

    @staticmethod
    def get_default_config():
        return {
            "timezone": "US/Central",
            "camera_index": 0,
            "background_mode": "None",
            "background_file": "",
            "youtube_quality": "Best Available",
            "background_fit_mode": "fill",
            "background_crop_x": 0.5,
            "background_crop_y": 0.5,
            "background_blur": 0,
            "background_brightness": 1.0,
            "background_volume": 0,
            "remote_audio": default_remote_audio_config(),
            "auto_relaunch_on_crash": False,
            "video_rotation": 0,
            "mirror_video": False,
            "fullscreen": True,
            "text_scale_multiplier": 1.0,
            "feed_refresh_interval_ms": 3600000,
            "widget_positions": {},
            "widget_settings": {},
            "layout_pages": list(DEFAULT_LAYOUT_PAGES),
            "active_page": "default",
            "text_color": [236, 242, 248],
            "text_shadow_color": [4, 6, 10],
            "background_color": [10, 12, 15],
            "FMP_API_KEY": "YOUR_FMP_API_KEY",
            "font_family": "Segoe UI",
            "background_opacity": 0.35,
            "web_server_enabled": False,
            "web_server_host": "127.0.0.1",
            "web_server_port": 815,
            "web_server_token": "",
            "camera_fps": 30,
            "low_power_mode": False,
            "prefer_gpu_acceleration": False,
            "sharp_text_mode": False,
            "hide_widget_outlines": False,
            "liquid_glass": False,
            "snap_to_grid": True,
            "grid_size": 0.01,
            "onboarding_completed": False,
            "active_profile_name": "default",
            "disabled_builtin_templates": [],
            "config_backups_enabled": True,
            "scene_schedule_enabled": False,
            "scene_schedule": json.loads(json.dumps(DEFAULT_SCENE_SCHEDULE)),
        }

    @classmethod
    def normalized_config(cls, incoming_config):
        if not isinstance(incoming_config, dict):
            raise ValueError("Config payload must be a JSON object")

        config = json.loads(json.dumps(incoming_config))
        defaults = cls.get_default_config()
        for key, value in defaults.items():
            config.setdefault(key, json.loads(json.dumps(value)))

        if not isinstance(config.get("widget_positions"), dict):
            raise ValueError("widget_positions must be an object")
        if not isinstance(config.get("widget_settings"), dict):
            raise ValueError("widget_settings must be an object")
        if not isinstance(config.get("layout_pages"), list):
            raise ValueError("layout_pages must be a list")

        config["timezone"] = str(config.get("timezone") or "US/Central")
        if config["timezone"] not in pytz.all_timezones_set:
            raise ValueError("Choose a valid application timezone")
        for settings in config["widget_settings"].values():
            if isinstance(settings, dict) and settings.get("timezone") not in (None, "", "local"):
                if settings["timezone"] not in pytz.all_timezones_set:
                    raise ValueError("Choose a valid widget timezone")

        config["camera_index"] = max(0, int(config.get("camera_index", 0) or 0))
        config["video_rotation"] = int(config.get("video_rotation", 0) or 0) % 4
        config["background_mode"] = str(config.get("background_mode") or "Camera")
        if config["background_mode"] not in {"None", "Camera", "Image", "Video", "YouTube"}:
            config["background_mode"] = "Camera"
        config["background_file"] = str(config.get("background_file") or "")
        config["background_fit_mode"] = "fit" if config.get("background_fit_mode") == "fit" else "fill"
        config["youtube_quality"] = str(config.get("youtube_quality") or "Best Available")
        config["background_blur"] = max(0, min(80, int(float(config.get("background_blur", 0) or 0))))
        config["background_brightness"] = max(0.0, min(3.0, float(config.get("background_brightness", 1.0))))
        config["background_volume"] = max(0, min(100, int(float(config.get("background_volume", 0) or 0))))
        config["remote_audio"] = normalize_remote_audio_config(config.get("remote_audio"))
        config["text_scale_multiplier"] = max(0.4, min(3.0, float(config.get("text_scale_multiplier", 1.0) or 1.0)))
        config["feed_refresh_interval_ms"] = max(60000, int(float(config.get("feed_refresh_interval_ms", 3600000) or 3600000)))
        config["camera_fps"] = max(1, min(60, int(float(config.get("camera_fps", 30) or 30))))
        config["grid_size"] = max(0.001, min(0.25, float(config.get("grid_size", 0.01) or 0.01)))
        config["background_opacity"] = max(0.0, min(1.0, float(config.get("background_opacity", 0.0) or 0.0)))
        config["background_crop_x"] = max(0.0, min(1.0, float(config.get("background_crop_x", 0.5) or 0.5)))
        config["background_crop_y"] = max(0.0, min(1.0, float(config.get("background_crop_y", 0.5) or 0.5)))

        for bool_key in ("mirror_video", "fullscreen", "web_server_enabled", "low_power_mode", "snap_to_grid", "auto_relaunch_on_crash", "onboarding_completed", "hide_widget_outlines"):
            config[bool_key] = bool(config.get(bool_key))
        for bool_key in ("config_backups_enabled", "scene_schedule_enabled", "liquid_glass"):
            config[bool_key] = bool(config.get(bool_key))

        config["web_server_host"] = str(config.get("web_server_host") or "127.0.0.1").strip() or "127.0.0.1"
        try:
            config["web_server_port"] = max(1, min(65535, int(config.get("web_server_port", 815) or 815)))
        except (TypeError, ValueError):
            config["web_server_port"] = 815
        config["web_server_token"] = str(config.get("web_server_token") or "").strip()
        if config["web_server_enabled"] and config["web_server_host"] not in {"127.0.0.1", "localhost", "::1"} and not config["web_server_token"]:
            config["web_server_token"] = secrets.token_urlsafe(24)

        for color_key in ("text_color", "text_shadow_color", "background_color"):
            value = config.get(color_key)
            if not isinstance(value, list) or len(value) < 3:
                value = defaults[color_key]
            config[color_key] = [max(0, min(255, int(float(channel or 0)))) for channel in value[:3]]

        cleaned_positions = {}
        for name, layout in config.get("widget_positions", {}).items():
            if not isinstance(name, str) or not name.strip() or not isinstance(layout, dict):
                continue
            item = dict(layout)
            item["x"] = max(0.0, min(1.0, float(item.get("x", 0.5))))
            item["y"] = max(0.0, min(1.0, float(item.get("y", 0.5))))
            item["width"] = max(0.02, min(1.0, float(item.get("width", 0.18) or 0.18)))
            item["height"] = max(0.02, min(1.0, float(item.get("height", 0.08) or 0.08)))
            for axis in ("x", "y"):
                key = f"fit_scale_{axis}"
                item[key] = max(0.001, min(4.0, float(item.get(key, 1.0) or 1.0)))
            item["z"] = int(float(item.get("z", 0) or 0))
            item["locked"] = bool(item.get("locked"))
            item["fixed_size"] = bool(item.get("fixed_size", False))
            item["anchor"] = item.get("anchor") if item.get("anchor") in {"nw", "n", "ne", "w", "center", "e", "sw", "s", "se"} else "nw"
            item["page"] = str(item.get("page") or "default").strip() or "default"
            item["group"] = str(item.get("group") or "")
            cleaned_positions[name.strip()] = item
        config["widget_positions"] = cleaned_positions

        config["layout_pages"] = list(dict.fromkeys(str(page).strip() for page in config.get("layout_pages", []) if str(page).strip()))
        if "default" not in config["layout_pages"]:
            config["layout_pages"].insert(0, "default")
        for layout in cleaned_positions.values():
            if layout["page"] not in config["layout_pages"]:
                config["layout_pages"].append(layout["page"])
        active_page = str(config.get("active_page") or "default").strip()
        config["active_page"] = active_page if active_page in config["layout_pages"] else "default"

        normalized_rules = []
        def clean_time(value, fallback):
            text = str(value or "").strip()
            try:
                hours, minutes = [int(part) for part in text.split(":", 1)]
                if 0 <= hours <= 23 and 0 <= minutes <= 59:
                    return f"{hours:02d}:{minutes:02d}"
            except (TypeError, ValueError):
                pass
            return fallback

        for rule in config.get("scene_schedule", []):
            if not isinstance(rule, dict):
                continue
            normalized_rules.append({
                "name": str(rule.get("name") or "Scene").strip() or "Scene",
                "enabled": bool(rule.get("enabled")),
                "start_time": clean_time(rule.get("start_time"), "08:00"),
                "end_time": clean_time(rule.get("end_time"), "17:00"),
                "days": [str(day).strip() for day in rule.get("days", []) if str(day).strip()] if isinstance(rule.get("days", []), list) else [],
                "page": str(rule.get("page") or "default").strip() or "default",
                "low_power_mode": bool(rule.get("low_power_mode")),
            })
        config["scene_schedule"] = normalized_rules
        return config

    def config_store(self):
        return ConfigStore(CONFIG_FILE, self.normalized_config)

    def _config_backups_dir(self):
        return str(self.config_store().backup_dir)

    def list_config_backups(self):
        return self.config_store().list_backups()

    def create_config_backup(self, force=False):
        if not self.config.get("config_backups_enabled", True) and not force:
            return None
        now = time.time()
        if not force and now - self._last_config_backup_time < 60:
            return None
        try:
            result = self.config_store().backup(MAX_CONFIG_BACKUPS)
            self._last_config_backup_time = now
            return result
        except (OSError, ValueError, TypeError):
            return None

    @staticmethod
    def backup_filename():
        return "MagicMirror-backup-" + datetime.now().strftime("%Y-%m-%d-%H%M%S") + ".json"

    @classmethod
    def validate_config_backup(cls, candidate):
        # Do not turn an unrelated JSON file into defaults and replace the display.
        if not isinstance(candidate, dict):
            raise ValueError("Choose a MagicMirror settings backup (.json)")
        for key in ("widget_positions", "widget_settings"):
            values = candidate.get(key)
            if not isinstance(values, dict) or any(not isinstance(value, dict) for value in values.values()):
                raise ValueError("Choose a MagicMirror settings backup (.json)")
        try:
            return cls.normalized_config(candidate)
        except (ValueError, TypeError, KeyError, OverflowError) as error:
            raise ValueError("This backup contains invalid settings") from error

    def read_config_backup_file(self, path):
        with open(path, encoding="utf-8-sig") as handle:
            return self.validate_config_backup(json.load(handle))

    def export_config_backup(self, path):
        candidate = self.validate_config_backup(self.config)
        ConfigStore(path, self.validate_config_backup).save(candidate)

    def restore_config_backup(self, name):
        return self.restore_config_data(self.config_store().read_backup(name), name)

    def restore_config_data(self, candidate, name):
        restored = self.validate_config_backup(candidate)
        store = self.config_store()
        # Preserve live edits as well as saved settings before the atomic replacement.
        store.backup(MAX_CONFIG_BACKUPS, config=self.config)
        store.save(restored)
        self.replace_remote_config(restored, persist=False)
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.selected_widgets.clear()
        self.recovery_notice = f"Restored settings from {name}."
        return self.recovery_notice

    def load_config(self):
        self.config, self.recovery_notice = self.config_store().load(self.get_default_config())
        self.config["prefer_gpu_acceleration"] = False
        self.config["sharp_text_mode"] = False
        self.migrate_config_schema()
        self.save_config(create_backup=not bool(self.recovery_notice))

    def migrate_config_schema(self):
        # Settings dialogs and widget workers share this object across saves.
        normalized = self.normalized_config(self.config)
        self.config.update(normalized)
        self.config.setdefault("layout_pages", list(DEFAULT_LAYOUT_PAGES))
        if not self.config.get("active_page"):
            self.config["active_page"] = "default"
        positions = self.config.setdefault("widget_positions", {})
        for name, pos in list(positions.items()):
            meta = default_layout_meta()
            for key, value in meta.items():
                if key == "visibility_rules":
                    current_rules = pos.get("visibility_rules", {})
                    merged_rules = default_visibility_rules()
                    if isinstance(current_rules, dict):
                        merged_rules.update(current_rules)
                    pos["visibility_rules"] = merged_rules
                else:
                    pos.setdefault(key, value)
            if pos.get("page") not in self.config["layout_pages"]:
                self.config["layout_pages"].append(pos.get("page") or "default")

    def get_widget_layout(self, widget_name):
        positions = self.config.setdefault("widget_positions", {})
        # Reading a stale editor, status label, or hitbox must not recreate a widget.
        layout = positions.get(widget_name, {"x": 0.5, "y": 0.5, "anchor": "center"})
        meta = default_layout_meta()
        for key, value in meta.items():
            if key == "visibility_rules":
                merged = default_visibility_rules()
                current_rules = layout.get("visibility_rules", {})
                if isinstance(current_rules, dict):
                    merged.update(current_rules)
                layout["visibility_rules"] = merged
            else:
                layout.setdefault(key, value)
        return layout

    def get_layout_pages(self):
        pages = []
        for page in self.config.get("layout_pages", []):
            if page and page not in pages:
                pages.append(page)
        for name in self.config.get("widget_positions", {}):
            page = self.get_widget_layout(name).get("page", "default")
            if page and page not in pages:
                pages.append(page)
        if "default" not in pages:
            pages.insert(0, "default")
        self.config["layout_pages"] = pages
        return pages

    def get_sorted_widget_names(self):
        names = list(self.config.get("widget_positions", {}).keys())
        names.sort(key=lambda name: (int(self.get_widget_layout(name).get("z", 0)), name))
        return names

    def widget_is_visible(self, widget_name, now=None):
        if widget_name not in self.config.get("widget_positions", {}):
            return False
        layout = self.get_widget_layout(widget_name)
        active_page = self.config.get("active_page", "default")
        if layout.get("page", "default") != active_page:
            return False
        rules = layout.get("visibility_rules", {})
        if not rules.get("enabled"):
            return True
        now = self.schedule_now(now)
        bg_modes = rules.get("background_modes") or []
        if bg_modes and self.config.get("background_mode") not in bg_modes:
            return False
        if rules.get("start_time") and rules.get("end_time"):
            return self._scheduled_window_matches(rules, now)
        return self._days_match(rules.get("days", []), now)

    def schedule_now(self, now=None):
        timezone = pytz.timezone(self.config.get("timezone", "US/Central"))
        if now is None:
            return datetime.now(timezone)
        return now.astimezone(timezone) if now.tzinfo is not None else now

    @staticmethod
    def _window_minutes(start_time, end_time):
        values = []
        for value in (start_time, end_time):
            hours, minutes = [int(part) for part in value.split(":", 1)]
            if not 0 <= hours <= 23 or not 0 <= minutes <= 59:
                raise ValueError("Invalid schedule time")
            values.append(hours * 60 + minutes)
        return values

    @classmethod
    def _time_window_matches(cls, start_time, end_time, now):
        try:
            start, end = cls._window_minutes(start_time, end_time)
        except (AttributeError, TypeError, ValueError):
            return False
        current = now.hour * 60 + now.minute
        if start == end:
            return True
        return start <= current < end if start < end else current >= start or current < end

    @staticmethod
    def _days_match(days, now):
        if not days:
            return True
        day_name = now.strftime("%a").lower()
        normalized = {str(day).strip().lower()[:3] for day in days if str(day).strip()}
        return day_name in normalized

    @classmethod
    def _scheduled_window_matches(cls, rule, now):
        start_time, end_time = rule.get("start_time", ""), rule.get("end_time", "")
        if not cls._time_window_matches(start_time, end_time, now):
            return False
        start, end = cls._window_minutes(start_time, end_time)
        # After midnight belongs to the weekday on which an overnight rule began.
        day = now - timedelta(days=1) if start > end and now.hour * 60 + now.minute < end else now
        return cls._days_match(rule.get("days", []), day)

    def get_matching_scene_rule(self, now=None):
        if not self.config.get("scene_schedule_enabled", False):
            return None
        now = self.schedule_now(now)
        pages = self.get_layout_pages()
        for rule in self.config.get("scene_schedule", []):
            if rule.get("enabled") and rule.get("page", "default") in pages and self._scheduled_window_matches(rule, now):
                return rule
        return None

    def get_next_scene_summary(self):
        if not self.config.get("scene_schedule_enabled", False):
            return "Scene scheduler is off"
        now = self.schedule_now()
        candidates = []
        for rule in self.config.get("scene_schedule", []):
            if not rule.get("enabled") or rule.get("page", "default") not in self.get_layout_pages():
                continue
            start_time = rule.get("start_time", "")
            try:
                hours, minutes = [int(part) for part in start_time.split(":", 1)]
            except (TypeError, ValueError):
                continue
            for day_offset in range(8):
                candidate = now + timedelta(days=day_offset)
                candidate_start = candidate.replace(hour=hours, minute=minutes, second=0, microsecond=0)
                if candidate_start <= now:
                    continue
                if not self._days_match(rule.get("days", []), candidate_start):
                    continue
                candidates.append((candidate_start, rule))
                break
        if not candidates:
            return "No upcoming scheduled scene"
        next_time, rule = min(candidates, key=lambda item: item[0])
        day_text = "today" if next_time.date() == now.date() else next_time.strftime("%a")
        return f"{rule.get('name', 'Scene')} at {next_time.strftime('%H:%M')} {day_text} -> {rule.get('page', 'default')}"

    def apply_scene_schedule(self):
        # Time/day visibility can change even when scene scheduling is disabled.
        self.configure_ticker_timer()
        self.central_widget.update()
        rule = self.get_matching_scene_rule()
        scene_name = rule.get("name", "") if rule else ""
        if scene_name != self.current_scene_name:
            self.current_scene_name = scene_name
        if not rule:
            return

        changed = False
        page = (rule.get("page") or "default").strip() or "default"
        if self.config.get("active_page") != page:
            self.cancel_layout_gesture()
            self.config["active_page"] = page
            changed = True

        low_power = bool(rule.get("low_power_mode"))
        if self.config.get("low_power_mode", False) != low_power:
            self.config["low_power_mode"] = low_power
            self.apply_performance_settings()
            changed = True

        if changed:
            self.configure_ticker_timer()
            self.central_widget.update()
            self.save_config()

    def save_config(self, create_backup=True):
        with QMutexLocker(self.config_mutex):
            try:
                self.remember_layout_regions()
                self.migrate_config_schema()
                if create_backup:
                    self.create_config_backup()
                self.config_store().save(self.config)
            except OSError as error:
                self.error_message = "Settings could not be saved. Check the settings folder."
                print(f"Error saving config: {type(error).__name__}")

    def setup_camera(self):
        mode = self.config.get("background_mode", "None")
        self.glass_backdrop = self._glass_key = None
        self.frame_pipeline.invalidate()
        self._last_background_image_key = None
        if getattr(self, "timer", None):
            self.timer.stop()
        old = self.media_backend
        if isinstance(old, OpenCvMediaBackend):
            self.frame_pipeline.retire(old)
        elif old:
            old.stop()
        self.media_backend, self.cap, self.static_image = None, None, None
        self.media_backend_name, self.source_fps = "none", 0.0
        self.central_widget.set_pixmap(QPixmap())
        self.clear_error_message()
        self.set_background_status("")
        if mode == "None":
            return
        if mode == "Image":
            path = self.config.get("background_file", "")
            self.static_image = cv2.imread(path) if path and os.path.isfile(path) else None
            if self.static_image is None:
                self.show_error("Could not load the background image.")
            else:
                self.start_background_timer()
                self.update_camera_feed()
            return
        if mode == "Video" and QMediaPlayer and QVideoSink:
            path = self.config.get("background_file", "")
            if not os.path.isfile(path):
                self.show_error("The background video file could not be found.")
                return
            backend = QtVideoMediaBackend(path, self.config.get("background_volume", 0))
            if backend.start():
                self.apply_background_source(self.frame_pipeline.generation, backend, "")
                return
        config = json.loads(json.dumps(self.config))
        generation = self.frame_pipeline.generation
        if mode == "YouTube":
            try:
                config["background_file"] = normalize_youtube_url(config.get("background_file", ""))
            except ValueError as error:
                self.set_background_status(str(error))
                self.show_error(str(error))
                return
            self.set_background_status("Loading YouTube video…")
        def open_source():
            if mode == "YouTube":
                return open_youtube_source(config["background_file"], config.get("youtube_quality", "Best Available"),
                    lambda: generation == self.frame_pipeline.generation and not self.frame_pipeline.closed)
            source = config.get("camera_index", 0) if mode == "Camera" else config.get("background_file", "")
            backend = OpenCvMediaBackend(source, "camera" if mode == "Camera" else "video")
            return backend if backend.start() else None
        self.frame_pipeline.open_source(open_source)

    def set_background_status(self, message):
        self.background_status = message
        self.background_status_changed.emit(message)

    def start_background_timer(self):
        if not getattr(self, "timer", None):
            self.timer = QTimer(self)
            self.timer.setTimerType(Qt.TimerType.PreciseTimer)
            self.timer.timeout.connect(self.update_camera_feed)
        self.timer.start(max(1, int(1000 / self.get_target_render_fps())))

    def apply_background_source(self, generation, backend, error):
        if generation != self.frame_pipeline.generation or self.frame_pipeline.closed:
            if backend:
                if isinstance(backend, OpenCvMediaBackend) and not self.frame_pipeline.closed:
                    self.frame_pipeline.retire(backend)
                else:
                    backend.stop()
            return
        if error or backend is None:
            self.set_background_status(error or "Could not open the background.")
            self.show_error(error or "Could not open the background.")
            return
        if self.config.get("background_mode") == "YouTube":
            self.set_background_status("YouTube video is playing.")
        self.media_backend = backend
        self.media_backend_name = backend.backend_name
        self.source_fps = backend.get_fps() if hasattr(backend, "get_fps") else 0.0
        self.start_background_timer()

    def apply_background_image(self, generation, image, error, elapsed_ms):
        if generation != self.frame_pipeline.generation or self.frame_pipeline.closed:
            return
        self.background_processing_ms = elapsed_ms
        if image is not None:
            self.central_widget.set_pixmap(QPixmap.fromImage(image))
            if getattr(self, "_background_error", "") == getattr(self, "error_message", ""):
                self.error_message = ""
            self._background_error = ""
        elif error:
            self.set_background_status(error)
            self._background_error = error
            self.show_error(error)
            if self.config.get("background_mode") == "YouTube" and time.monotonic() - getattr(self, "_last_background_retry", 0) > 15:
                self._last_background_retry = time.monotonic()
                self.restart_camera()
        if self.config.get("background_mode") == "Image" and not error:
            cache = self.frame_pipeline.static_cache
            if cache and cache[0][1] == effect_settings(self.config):
                self.timer.stop()
            else:
                self.start_background_timer()

    def refresh_background_effects(self):
        if self.config.get("background_mode") == "Image":
            self.start_background_timer()
        self.update_camera_feed()
        self.central_widget.update()

    def restart_camera(self):
        self.setup_camera()

    def rotate_video(self):
        self.config["video_rotation"] = (self.config.get("video_rotation", 0) + 1) % 4
        self.refresh_background_effects()

    def set_fullscreen(self, fullscreen):
        if fullscreen:
            self.showFullScreen()
        else:
            self.showNormal()

    def setup_overlay(self):
        self.settings_button = QPushButton("Settings", self)
        self.settings_button.setToolTip("Open settings (S or Ctrl+,)")
        self.settings_button.clicked.connect(self.open_settings_dialog)
        self.settings_button.setStyleSheet(OVERLAY_BUTTON_QSS)
        self.settings_button.setMinimumSize(112, 42)
        self.settings_button.adjustSize()

        self.edit_button = QPushButton("Edit layout", self)
        self.edit_button.setToolTip("Edit widget layout (E)")
        self.edit_button.setCheckable(True)
        self.edit_button.clicked.connect(self.toggle_edit_mode)
        self.edit_button.setStyleSheet(OVERLAY_BUTTON_QSS)
        self.edit_button.setMinimumSize(124, 42)
        self.edit_button.adjustSize()
        self.arrange_button = QPushButton("Arrange selection", self)
        self.arrange_button.setStyleSheet(OVERLAY_BUTTON_QSS)
        self.arrange_button.setMinimumHeight(42)
        menu = QMenu(self.arrange_button)
        menu.addAction("Select visible widgets", self.select_visible_widgets)
        menu.addAction("Clear selection", lambda: self.select_visible_widgets(clear=True))
        menu.addSeparator()
        for label, operation in (("Align left", "left"), ("Align centers", "center"), ("Align right", "right"),
                                 ("Align top", "top"), ("Align middles", "middle"), ("Align bottom", "bottom"),
                                 ("Space horizontally", "space_x"), ("Space vertically", "space_y")):
            menu.addAction(label, lambda checked=False, op=operation: self.arrange_selected_widgets(op))
        menu.addSeparator()
        menu.addAction("Spread across readable pages", self.spread_readable_pages)
        menu.addAction("Undo", self.undo_layout_change)
        menu.addAction("Redo", self.redo_layout_change)
        self.arrange_button.setMenu(menu)
        self.arrange_button.adjustSize()
        self.overlay_hide_timer = QTimer(self)
        self.overlay_hide_timer.setSingleShot(True)
        self.overlay_hide_timer.timeout.connect(self.hide_overlay_controls)
        self.refresh_overlay_buttons()
        self.show_overlay_controls()

    def show_overlay_controls(self):
        if not hasattr(self, "settings_button"):
            return
        self.settings_button.show()
        self.edit_button.show()
        self.settings_button.raise_()
        self.edit_button.raise_()
        if not self.edit_mode:
            self.overlay_hide_timer.start(6000)

    def hide_overlay_controls(self):
        if self.edit_mode:
            return
        if self.settings_button.hasFocus() or self.edit_button.hasFocus():
            self.overlay_hide_timer.start(6000)
            return
        self.settings_button.hide()
        self.edit_button.hide()

    def refresh_overlay_buttons(self):
        if not hasattr(self, "settings_button") or not hasattr(self, "edit_button"):
            return
        margin = 20
        gap = 10
        total_width = self.settings_button.width() + self.edit_button.width() + gap
        x = max(margin, self.width() - total_width - margin)
        self.edit_button.move(x, margin)
        self.settings_button.move(x + self.edit_button.width() + gap, margin)
        if hasattr(self, "arrange_button"):
            self.arrange_button.move(margin, margin)
            self.arrange_button.setVisible(self.edit_mode)
            self.arrange_button.raise_()
        self.edit_button.setText("Done" if self.edit_mode else "Edit layout")
        self.edit_button.setStyleSheet(OVERLAY_BUTTON_ACTIVE_QSS if self.edit_mode else OVERLAY_BUTTON_QSS)
        self.show_overlay_controls()

    def update_camera_feed(self):
        mode = self.config.get("background_mode", "None")
        settings = effect_settings(self.config)
        if mode == "Image" and self.static_image is not None:
            self.frame_pipeline.request(settings, image=self.static_image, static=True)
        elif self.media_backend is not None:
            if self.media_backend_name == "qt":
                image = self.media_backend.get_image()
                if image.isNull():
                    return
                key = (image.cacheKey(), settings)
                if key == self._last_background_image_key:
                    return
                future = self.frame_pipeline.request(settings, image=image)
                if future is not None:
                    self._last_background_image_key = key
            else:
                self.frame_pipeline.request(settings, backend=self.media_backend)

    def update_tickers(self):
        needs_update = False
        now_monotonic = time.perf_counter()
        with QMutexLocker(self.config_mutex):
            for widget_name, widget in self.widget_manager.widgets.items():
                if not self.widget_is_visible(widget_name):
                    continue
                settings = self.config.get("widget_settings", {}).get(widget_name, {})
                if settings.get("style") == "Ticker":
                    speed_setting = max(1, int(settings.get("ticker_speed", 2)))
                    last_step = getattr(widget, "last_ticker_step_time", None)
                    delta_s = min(0.1, max(0.0, now_monotonic - last_step)) if last_step is not None else 0.03
                    widget.last_ticker_step_time = now_monotonic
                    pixels_per_second = 45.0 + speed_setting * 18.0
                    widget.ticker_scroll_x -= pixels_per_second * delta_s
                    needs_update = True
        
        if needs_update:
            self.central_widget.update()
        else:
            self.ticker_timer.stop()

    def draw_all_widgets(self, painter):
        with QMutexLocker(self.config_mutex):
            self.widget_delete_hitboxes = {}
            self.widget_resize_hitboxes = {}
            self.add_widget_button_rect = None
            displayed_rects = self.widget_manager.draw_all(painter, self)
            if self.edit_mode:
                painter.save()
                edit_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
                edit_font.setPointSizeF(max(11, QApplication.font().pointSizeF()))
                painter.setFont(edit_font)
                accent = QColor(112, 181, 255, 235)
                accent_fill = QColor(0, 102, 204, 34)
                guide_color = QColor(246, 184, 76, 170)
                label_bg = QColor(12, 14, 18, 205)
                label_text = QColor(238, 244, 250)
                for guide in self.alignment_guides:
                    painter.setPen(QPen(guide_color, 1, Qt.PenStyle.DashLine))
                    if guide.get("axis") == "x":
                        x = int(guide["value"])
                        painter.drawLine(x, 0, x, self.central_widget.height())
                    else:
                        y = int(guide["value"])
                        painter.drawLine(0, y, self.central_widget.width(), y)

                for name, bbox in displayed_rects.items():
                    if bbox:
                        delete_rect, resize_rect = self.get_widget_edit_controls(bbox)
                        selected = name in self.selected_widgets
                        outline = QColor(255, 130, 95) if selected and self.layout_blocked else accent
                        painter.setPen(QPen(outline, 3 if selected else 1))
                        painter.setBrush(QBrush(accent_fill))
                        painter.drawRoundedRect(bbox, 6, 6)
                        layout = self.get_widget_layout(name)
                        meta_text = f"{layout.get('page', 'default')}  layer {layout.get('z', 0)}"
                        meta_rect = QRect(bbox.left() + 6, bbox.top() + 6, max(86, min(180, bbox.width() - 12)), 22)
                        painter.setPen(Qt.PenStyle.NoPen)
                        painter.setBrush(QBrush(label_bg))
                        painter.drawRoundedRect(meta_rect, 5, 5)
                        painter.setPen(label_text)
                        painter.drawText(meta_rect.adjusted(7, 0, -7, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, meta_text)
                        if layout.get("locked"):
                            lock_rect = QRect(bbox.right() - 52, bbox.top() + 6, 46, 22)
                            painter.setPen(Qt.PenStyle.NoPen)
                            painter.setBrush(QColor(246, 184, 76, 215))
                            painter.drawRoundedRect(lock_rect, 5, 5)
                            painter.setPen(QColor(18, 18, 18))
                            painter.drawText(lock_rect, Qt.AlignmentFlag.AlignCenter, "LOCK")
                        else:
                            btn_rect = delete_rect
                            self.widget_delete_hitboxes[name] = btn_rect
                            painter.setPen(Qt.PenStyle.NoPen)
                            painter.setBrush(QColor(209, 74, 74, 225))
                            painter.drawRoundedRect(btn_rect, 5, 5)
                            painter.setPen(QColor(255, 255, 255))
                            painter.drawText(btn_rect, Qt.AlignmentFlag.AlignCenter, "X")

                        if self.is_edit_resizable_widget(name) and not layout.get("locked"):
                            handle_rect = resize_rect
                            self.widget_resize_hitboxes[name] = handle_rect
                            painter.setPen(Qt.PenStyle.NoPen)
                            painter.setBrush(QColor(0, 102, 204, 245))
                            painter.drawRoundedRect(handle_rect, 5, 5)
                            painter.setPen(QPen(QColor(255, 255, 255), 2))
                            painter.drawLine(handle_rect.left() + 5, handle_rect.bottom() - 5, handle_rect.right() - 5, handle_rect.top() + 5)
                            painter.drawLine(handle_rect.right() - 5, handle_rect.top() + 5, handle_rect.right() - 5, handle_rect.top() + 11)
                            painter.drawLine(handle_rect.right() - 5, handle_rect.top() + 5, handle_rect.right() - 11, handle_rect.top() + 5)

                plus_size = 36
                plus_rect = QRect(self.central_widget.width() - plus_size - 20,
                                  self.settings_button.geometry().bottom() + 12, plus_size, plus_size)
                self.add_widget_button_rect = plus_rect
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(0, 102, 204, 245))
                painter.drawEllipse(plus_rect)
                painter.setPen(QColor(255, 255, 255))
                painter.drawText(plus_rect, Qt.AlignmentFlag.AlignCenter, "+")
                hint = self.layout_feedback or (
                    f"{len(self.selected_widgets)} selected · Drag any selected widget to move them together · Ctrl+click to change selection"
                    if len(self.selected_widgets) > 1 else
                    "Ctrl+click to select several, then drag to move together · Arrow keys nudge · Click empty space to clear")
                hint_rect = QRect(20, self.central_widget.height() - 44, max(1, self.central_widget.width() - 40), 30)
                painter.fillRect(hint_rect, label_bg)
                painter.setPen(QColor(255, 160, 120) if self.layout_blocked else label_text)
                painter.drawText(hint_rect.adjusted(8, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter, hint)
                painter.restore()

    def get_widget_edit_controls(self, bbox):
        """Keep both edit targets reachable, including on short clock widgets."""
        size, gap = 28, 6
        width, height = self.central_widget.width(), self.central_widget.height()
        x = max(0, min(bbox.right() - size - 5, width - size))
        delete_y = max(0, min(bbox.top() + 5, height - size))
        resize_y = max(0, min(bbox.bottom() - size - 5, height - size))
        delete_rect = QRect(x, delete_y, size, size)
        resize_rect = QRect(x, resize_y, size, size)
        if delete_rect.adjusted(-gap, -gap, gap, gap).intersects(resize_rect):
            delete_rect.moveLeft(x - size - gap if x >= size + gap else x + size + gap)
        return delete_rect, resize_rect

    def is_edit_resizable_widget(self, widget_name):
        return widget_name in self.config.get("widget_positions", {})

    def get_widget_resize_value(self, widget_name):
        settings = self.config.setdefault("widget_settings", {}).setdefault(widget_name, {})
        widget_type = widget_name.split("_")[0]
        if widget_type in {"photomemories", "weatherradar"}:
            try:
                return float(settings.get("image_scale", 0.45 if widget_type == "weatherradar" else 0.35))
            except (TypeError, ValueError):
                return 0.35
        try:
            return float(settings.get("font_scale", 1.0))
        except (TypeError, ValueError):
            return 1.0

    def set_widget_resize_value(self, widget_name, value):
        settings = self.config.setdefault("widget_settings", {}).setdefault(widget_name, {})
        widget_type = widget_name.split("_")[0]
        if widget_type in {"photomemories", "weatherradar"}:
            # Resizing changes only geometry; keep the currently selected photo.
            settings["image_scale"] = max(0.1, min(1.0, float(value)))
            return
        settings["font_scale"] = max(0.5, min(3.0, float(value)))

    @staticmethod
    def _get_top_left_for_anchor(anchor, anchor_point, width, height):
        x, y = anchor_point
        if anchor in ("ne", "e", "se"):
            x -= width
        elif anchor not in ("nw", "w", "sw"):
            x -= width / 2
        if anchor in ("sw", "s", "se"):
            y -= height
        elif anchor not in ("nw", "n", "ne"):
            y -= height / 2
        return x, y

    def get_ical_month_layout(self, widget_name, calendar_data=None, target_size=None):
        settings = self.config.get("widget_settings", {}).get(widget_name, {})
        widget_scale = float(settings.get("font_scale", 1.0))
        layout_cfg = self.get_widget_layout(widget_name)
        font_scale = widget_scale * max(0.5, float(layout_cfg.get("width", 0.18)) / 0.18)
        scale_multiplier = self.config.get("text_scale_multiplier", 1.0)
        if target_size is not None and self.config.get("liquid_glass"):
            # The saved glass frame is already sized. Dividing by the natural
            # width here would cancel the user's font scale a second time.
            cell_width = (target_size.width() - 20) / 7
            font_scale = widget_scale * max(.60, min(1.6, cell_width / 210))
        elif target_size is not None:
            # Width determines text size; extra height belongs to the day rows.
            natural_cell_w = max(120, int(self.central_widget.width() * 0.12 * font_scale))
            font_scale *= target_size.width() / max(1, natural_cell_w * 7 + 20)

        title_font = QFont(self.config.get("font_family", "Helvetica"))
        title_font.setPointSizeF(11 * scale_multiplier * font_scale)
        title_font.setBold(True)
        title_font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
        title_font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)

        header_font = QFont(self.config.get("font_family", "Helvetica"))
        header_font.setPointSizeF(8.5 * scale_multiplier * font_scale)
        header_font.setBold(True)
        header_font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
        header_font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)

        body_font = QFont(self.config.get("font_family", "Helvetica"))
        body_font.setPointSizeF(7.5 * scale_multiplier * font_scale)
        body_font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
        body_font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)

        title_metrics = QFontMetrics(title_font)
        header_metrics = QFontMetrics(header_font)
        body_metrics = QFontMetrics(body_font)

        cell_w = max(120, int(self.central_widget.width() * 0.12 * font_scale))
        min_cell_h = max(90, int(self.central_widget.height() * 0.11 * font_scale))
        title_h = title_metrics.height() + 12
        dow_h = header_metrics.height() + 10

        if not calendar_data:
            today = datetime.now(pytz.timezone(widget_timezone_name(self.config, widget_name)))
            fallback_rows = len(calendar.Calendar(calendar.SUNDAY).monthdayscalendar(today.year, today.month))
            return {
                "cell_w": cell_w,
                "row_heights": [min_cell_h] * fallback_rows,
                "title_h": title_h,
                "dow_h": dow_h,
                "grid_w": cell_w * 7,
                "grid_h": min_cell_h * fallback_rows,
                "outer_w": cell_w * 7 + 20,
                "outer_h": title_h + dow_h + min_cell_h * fallback_rows + 20,
                "title_font": title_font,
                "header_font": header_font,
                "body_font": body_font,
                "title_metrics": title_metrics,
                "header_metrics": header_metrics,
                "body_metrics": body_metrics,
            }

        cal_obj = calendar.Calendar(calendar.SUNDAY)
        weeks = cal_obj.monthdayscalendar(calendar_data["year"], calendar_data["month"])
        weeks = [week for week in weeks if any(day_num for day_num in week)]
        if not weeks:
            weeks = [[0] * 7]
        events_by_day = calendar_data.get("events", {})
        row_heights = []
        line_h = body_metrics.height() + 2
        for week in weeks:
            week_max_events = 0
            for day_num in week:
                if not day_num:
                    continue
                day_key = date(calendar_data["year"], calendar_data["month"], day_num).isoformat()
                week_max_events = max(week_max_events, len(events_by_day.get(day_key, [])))
            row_heights.append(max(min_cell_h, 28 + week_max_events * line_h + 8))

        grid_w = cell_w * 7
        grid_h = sum(row_heights)
        if target_size is not None:
            cell_w = max(1, (target_size.width() - 20) // 7)
            grid_w = cell_w * 7
            available = max(len(row_heights), target_size.height() - title_h - dow_h - 20)
            # Use the full height while preserving the relative space of busier weeks.
            weights = list(row_heights)
            total = sum(weights)
            edges = [round(available * sum(weights[:index]) / total) for index in range(len(weights) + 1)]
            row_heights = [edges[index + 1] - edges[index] for index in range(len(weights))]
            grid_h = sum(row_heights)
        return {
            "cell_w": cell_w,
            "row_heights": row_heights,
            "title_h": title_h,
            "dow_h": dow_h,
            "grid_w": grid_w,
            "grid_h": grid_h,
            "outer_w": grid_w + 20,
            "outer_h": title_h + dow_h + grid_h + 20,
            "title_font": title_font,
            "header_font": header_font,
            "body_font": body_font,
            "title_metrics": title_metrics,
            "header_metrics": header_metrics,
            "body_metrics": body_metrics,
        }

    def get_widget_layout_rects(self):
        if self.drag_data.get("resize_rects") is not None:
            # Scale the preview without repeating bounding-box measurement or
            # layout packing for each pointer event. Neighbors stay in place.
            if (self.drag_data["surface_size"] == self.central_widget.size()
                    and self.drag_data["page"] == self.config.get("active_page", "default")):
                return self.drag_data["resize_raw"], self.drag_data["resize_rects"]
            self.cancel_layout_gesture()
        raw = {name: self.measure_widget_bbox(name) for name in self.get_sorted_widget_names()
               if self.widget_is_visible(name)}
        raw = {name: rect for name, rect in raw.items() if rect and not rect.isEmpty()}
        locked = tuple(name for name in raw if self.get_widget_layout(name).get("locked"))
        tickers = tuple(name for name in raw if self.config.get("widget_settings", {}).get(name, {}).get("style") == "Ticker")
        size = self.central_widget.size()
        desired = {}
        saved = []
        for name, rect in raw.items():
            layout = self.get_widget_layout(name)
            frame = saved_widget_frame(layout, self.config.get("widget_settings", {}).get(name, {}),
                                       size.width(), size.height())
            if frame is not None:
                desired[name] = frame
                saved.append(name)
                continue
            desired[name] = QRect(rect.x(), rect.y(),
                                  rect.width() if name in tickers else max(1, int(rect.width() * layout["fit_scale_x"] + 1e-6)),
                                  max(1, int(rect.height() * layout["fit_scale_y"] + 1e-6)))
        moving = self.drag_data.get("widget")
        key = (size.width(), size.height(), locked, tickers, moving, tuple(saved),
               tuple((name, rect.getRect()) for name, rect in desired.items()))
        if getattr(self, "_arranged_layout_key", None) != key:
            if len(saved) == len(desired) and layout_fits(desired, self.central_widget.rect(), gap=0):
                # Gaps scale with the saved page too; do not repack a smaller screen.
                self._arranged_layout = desired
            else:
                self._arranged_layout = arrange_widgets(desired, size.width(), size.height(),
                                                        locked=(*saved, *locked), tickers=tickers, moving=moving)
            self._arranged_layout_key = key
        return raw, self._arranged_layout

    def get_widget_bbox(self, widget_name):
        return self.get_widget_layout_rects()[1].get(widget_name)

    @staticmethod
    def text_layout_metrics(font, text):
        metrics = QFontMetrics(font)
        lines = text.split("\n")
        heading_font = QFont(font)
        heading_font.setBold(True)
        heading_metrics = QFontMetrics(heading_font)
        width = max((heading_metrics if i == 0 and len(lines) > 1 else metrics).horizontalAdvance(line)
                    for i, line in enumerate(lines))
        gap = max(4, int(metrics.height() * 0.16))
        height = len(lines) * metrics.height() + (len(lines) - 1) * gap
        return width, height, gap, max(10, int(metrics.averageCharWidth() * 2)), max(7, int(metrics.height() * 0.25))

    def measure_widget_bbox(self, widget_name):
        widget = self.widget_manager.widgets.get(widget_name)
        if not widget:
            return None
        widget_type = widget_name.split("_")[0]

        position = self.config["widget_positions"].get(widget_name, {})
        frame = position.get("display_frame")
        if self.config.get("liquid_glass") and isinstance(frame, dict) and frame.get("glass_slot"):
            area = saved_widget_frame(position, self.config["widget_settings"].get(widget_name, {}),
                                      self.central_widget.width(), self.central_widget.height())
            if area is not None:
                return area

        if widget_type == "weatherradar":
            return widget.measure_rect(self)

        photo_path = getattr(widget, "current_photo_path", "")
        photo = QPixmap(photo_path) if photo_path and os.path.exists(photo_path) else QPixmap()
        if widget_type == "photomemories" and not photo.isNull():
            settings = self.config.get("widget_settings", {}).get(widget_name, {})
            try:
                default_scale = 0.35 if widget_type == "photomemories" else 0.3
                scale = float(settings.get("image_scale", default_scale))
            except (TypeError, ValueError):
                scale = default_scale
            scale = max(0.1, min(1.0, scale))

            base_width = max(120, int(self.central_widget.width() * scale))
            pixmap = photo

            if not pixmap.isNull() and pixmap.width() > 0:
                text_width = base_width
                text_height = int(base_width * pixmap.height() / pixmap.width())
            else:
                text_width = base_width
                text_height = int(base_width * 0.6)

            max_h = int(self.central_widget.height() * 0.8)
            if text_height > max_h:
                ratio = max_h / max(1, text_height)
                text_height = max_h
                text_width = int(text_width * ratio)

            pos = self.get_widget_layout(widget_name)
            anchor_x = int(pos["x"] * self.central_widget.width())
            anchor_y = int(pos["y"] * self.central_widget.height())
            anchor = pos.get("anchor", "nw")
            x0, y0 = self._get_top_left_for_anchor(anchor, (anchor_x, anchor_y), text_width, text_height)
            return QRect(int(x0), int(y0), int(text_width) + 2, int(text_height) + 2)

        if widget_type == "ical":
            settings = self.config.get("widget_settings", {}).get(widget_name, {})
            if settings.get("style", "Agenda") == "Month Calendar" and getattr(widget, "month_calendar_data", None):
                layout = self.get_ical_month_layout(widget_name, getattr(widget, "month_calendar_data", None))
                text_width = layout["outer_w"]
                text_height = layout["outer_h"]
                pos = self.get_widget_layout(widget_name)
                anchor_x = int(pos["x"] * self.central_widget.width())
                anchor_y = int(pos["y"] * self.central_widget.height())
                anchor = pos.get("anchor", "nw")
                x0, y0 = self._get_top_left_for_anchor(anchor, (anchor_x, anchor_y), text_width, text_height)
                return QRect(int(x0), int(y0), int(text_width) + 2, int(text_height) + 2)

        scale_multiplier = self.config.get("text_scale_multiplier", 1.0)
        # Apply per-widget font scale
        widget_settings = self.config.get("widget_settings", {}).get(widget_name, {})
        widget_scale = widget_settings.get("font_scale", 1.0)
        
        layout_cfg = self.get_widget_layout(widget_name)
        size_scale = 1.0 if layout_cfg.get("fixed_size") else max(0.5, float(layout_cfg.get("width", 0.18)) / 0.18)
        final_scale = widget.params["scale"] * scale_multiplier * widget_scale * size_scale
        font = QFont(self.config.get("font_family", "Helvetica")); font.setPointSizeF(max(final_scale * 10, float(widget_settings.get("minimum_text_size", 0))))
        font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
        font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        metrics = QFontMetrics(font)
        text_content = widget.text if getattr(widget, "text", "") else f"({widget_name})"
        
        settings = self.config.get("widget_settings", {}).get(widget_name, {})
        if settings.get("style") == "Ticker":
            return self.get_ticker_rect(int(layout_cfg["y"] * self.central_widget.height()),
                                        layout_cfg.get("anchor", "nw"), metrics.height() + 10)
        elif layout_cfg.get("fixed_size"):
            return self.fixed_text_rect(layout_cfg)
        else:
            if widget_type == "photomemories" and photo_path:
                text_content = "Photo unavailable"
                font.setPointSizeF(0.9 * widget_scale * size_scale * 10)
            text_width, text_height, _, padding_x, padding_y = self.text_layout_metrics(font, text_content)

        pos = self.get_widget_layout(widget_name)
        anchor_x = int(pos["x"] * self.central_widget.width())
        anchor_y = int(pos["y"] * self.central_widget.height())
        anchor = pos.get("anchor", "nw")
        x0, y0 = self._get_top_left_for_anchor(anchor, (anchor_x, anchor_y), text_width, text_height)
        return QRect(int(x0) - padding_x - 2, int(y0) - padding_y - 2,
                     text_width + 2 * padding_x + 4, text_height + 2 * padding_y + 4)

    def get_ticker_rect(self, y, anchor, strip_height):
        height = min(int(strip_height), self.central_widget.height())
        if "s" in anchor:
            y -= height
        elif anchor == "center":
            y -= height / 2
        top = max(0, min(int(y), self.central_widget.height() - height))
        return QRect(0, top, self.central_widget.width(), height)

    def fixed_text_rect(self, layout):
        width = max(40, round(layout["width"] * self.central_widget.width()))
        height = max(30, round(layout["height"] * self.central_widget.height()))
        point = (layout["x"] * self.central_widget.width(), layout["y"] * self.central_widget.height())
        x, y = self._get_top_left_for_anchor(layout.get("anchor", "nw"), point, width, height)
        return QRect(round(x), round(y), width, height)

    def spread_readable_pages(self):
        self.cancel_layout_gesture()
        names = [name for name in self.get_sorted_widget_names() if self.widget_is_visible(name)]
        if not names:
            return "There are no visible widgets on this page."
        self.push_undo_snapshot()
        for name in names:
            self.get_widget_layout(name)["fit_scale_x"] = 1.0
            self.get_widget_layout(name)["fit_scale_y"] = 1.0
        raw = {name: self.measure_widget_bbox(name) for name in names}
        raw = {name: rect for name, rect in raw.items() if rect and not rect.isEmpty()}
        tickers = [name for name in raw if self.config.get("widget_settings", {}).get(name, {}).get("style") == "Ticker"]
        pages = paginate_widgets(raw, self.central_widget.width(), self.central_widget.height(),
                                 locked=[name for name in raw if self.get_widget_layout(name).get("locked")], tickers=tickers)
        current = self.config.get("active_page", "default")
        page_names = self.config.setdefault("layout_pages", [current])
        for index, rects in enumerate(pages):
            page = current
            if index:
                number = index + 1
                page = f"{current}-{number}"
                while page in page_names:
                    number += 1
                    page = f"{current}-{number}"
                page_names.append(page)
            for name, rect in rects.items():
                layout = self.get_widget_layout(name)
                layout["page"] = page
                self.store_displayed_layout({name: rect})
        self.central_widget.update()
        self.save_config()
        return f"Arranged {len(raw)} widgets across {len(pages)} page(s). Switch pages in Settings. Undo is available in Edit layout."

    def draw_text(self, painter, text, pos, font_scale, **kwargs):
        if not text:
            return
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        
        widget_name = kwargs.get("widget_name")
        settings = self.config.get("widget_settings", {}).get(widget_name, {})
        is_ticker = settings.get("style") == "Ticker"
        
        # Apply per-widget font scale
        widget_scale = settings.get("font_scale", 1.0)
        layout_cfg = self.get_widget_layout(widget_name) if widget_name else default_layout_meta()
        size_scale = 1.0 if layout_cfg.get("fixed_size") else max(0.5, float(layout_cfg.get("width", 0.18)) / 0.18)
        final_font_scale = font_scale * widget_scale * size_scale

        font = QFont(self.config.get("font_family", "Helvetica")); font.setPointSizeF(max(final_font_scale * 10, float(settings.get("minimum_text_size", 0))))
        font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
        font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        use_sharp_text = self.config.get("sharp_text_mode", False)

        if is_ticker:
            # Ticker drawing logic
            text_width = metrics.horizontalAdvance(text)
            widget = self.widget_manager.widgets.get(widget_name)
            if widget is None:
                return
            
            # Initialize scroll if needed (first draw)
            if not getattr(widget, "ticker_initialized", False):
                 widget.ticker_scroll_x = 12.0
                 widget.ticker_initialized = True

            x = widget.ticker_scroll_x
            anchor = kwargs.get("anchor", "nw")
            strip_rect = self.get_ticker_rect(pos[1], anchor, metrics.height() + 10)
            y = strip_rect.top() + strip_rect.height() / 2
            painter.save()
            painter.setClipRect(strip_rect)
            if self.config.get("liquid_glass"):
                paint_panel(painter, strip_rect, self.config)
            else:
                painter.fillRect(strip_rect, QColor(8, 10, 14, 185))
            if not self.config.get("liquid_glass") and not self.config.get("hide_widget_outlines", False):
                painter.setPen(QColor(255, 255, 255, 28))
                painter.drawLine(strip_rect.left(), strip_rect.top(), strip_rect.right(), strip_rect.top())
                painter.drawLine(strip_rect.left(), strip_rect.bottom(), strip_rect.right(), strip_rect.bottom())

            baseline_y = y + metrics.ascent() - metrics.height()/2
            
            c_shadow = self.config.get("text_shadow_color", [0, 0, 0])
            if not use_sharp_text:
                painter.setPen(QColor(c_shadow[0], c_shadow[1], c_shadow[2], 170))
                painter.drawText(QPointF(float(x) + 1.4, float(baseline_y) + 1.4), text)
            
            c_text = self.config.get("text_color", [255, 255, 255])
            painter.setPen(QColor(c_text[0], c_text[1], c_text[2], 245))
            painter.drawText(QPointF(float(x), float(baseline_y)), text)
            
            # A short ticker gets one viewport per repeat to avoid a blank strip.
            gap = max(50, self.central_widget.width() - text_width)
            if x + text_width < self.central_widget.width():
                x2 = x + text_width + gap
                if not use_sharp_text:
                    painter.setPen(QColor(c_shadow[0], c_shadow[1], c_shadow[2], 170))
                    painter.drawText(QPointF(float(x2) + 1.4, float(baseline_y) + 1.4), text)
                painter.setPen(QColor(c_text[0], c_text[1], c_text[2], 245))
                painter.drawText(QPointF(float(x2), float(baseline_y)), text)
                
                # Reset scroll logic for infinite loop
                if x < -text_width:
                     widget.ticker_scroll_x += (text_width + gap)
            painter.restore()

        elif layout_cfg.get("fixed_size"):
            rect = self.fixed_text_rect(layout_cfg)
            painter.save()
            painter.setClipRect(rect)
            painter.setBrush(QBrush(QColor(8, 10, 14, 118 if self.config.get("background_mode") != "None" else 72)))
            painter.setPen(Qt.PenStyle.NoPen if self.config.get("hide_widget_outlines", False) else QPen(QColor(255, 255, 255, 26), 1))
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 8, 8)
            inner = rect.adjusted(12, 8, -12, -8)
            font.setBold(False); painter.setFont(font)
            line_height = metrics.height() + 4
            lines = wrapped_text_lines(text, metrics, inner.width(), max(0, inner.height() // line_height))
            painter.setPen(QColor(*self.config.get("text_color", [255, 255, 255])))
            for index, line in enumerate(lines):
                painter.drawText(inner.x(), inner.y() + metrics.ascent() + index * line_height, line)
            painter.restore()
        else:
            # Normal multi-line drawing logic
            lines = text.split("\n")
            max_width, total_height, line_gap, padding_x, padding_y = self.text_layout_metrics(font, text)
            anchor = kwargs.get("anchor", "nw")

            x, y = self._get_top_left_for_anchor(anchor, pos, max_width, total_height)

            bg_rect = QRect(
                int(x) - padding_x,
                int(y) - padding_y,
                int(max_width) + padding_x * 2,
                int(total_height) + padding_y * 2,
            )
            surface_alpha = 118 if self.config.get("background_mode") != "None" else 72
            painter.setBrush(QBrush(QColor(8, 10, 14, surface_alpha)))
            painter.setPen(Qt.PenStyle.NoPen if self.config.get("hide_widget_outlines", False) else QPen(QColor(255, 255, 255, 26), 1))
            painter.drawRoundedRect(bg_rect, 8, 8)

            for i, line in enumerate(lines):
                line_y = y + i * (metrics.height() + line_gap)
                line_x = x
                baseline_y = line_y + metrics.ascent()
                
                # Visual Hierarchy: Make the first line bold if it's a multi-line widget
                if i == 0 and len(lines) > 1:
                    font.setBold(True)
                    painter.setFont(font)
                else:
                    font.setBold(False)
                    painter.setFont(font)

                c_shadow = self.config.get("text_shadow_color", [0, 0, 0])
                if not use_sharp_text:
                    painter.setPen(QColor(c_shadow[0], c_shadow[1], c_shadow[2], 165))
                    painter.drawText(QPointF(float(line_x) + 1.4, float(baseline_y) + 1.4), line)
                
                c_text = self.config.get("text_color", [255, 255, 255])
                painter.setPen(QColor(c_text[0], c_text[1], c_text[2], 245))
                painter.drawText(QPointF(float(line_x), float(baseline_y)), line)

    def draw_photo_widget(self, painter, widget_name, photo_path, pos, anchor):
        if not photo_path or not os.path.exists(photo_path):
            self.draw_text(painter, "Photo unavailable", pos, 0.9, anchor=anchor, widget_name=widget_name)
            return

        settings = self.config.get("widget_settings", {}).get(widget_name, {})
        try:
            scale = float(settings.get("image_scale", 0.35))
        except (TypeError, ValueError):
            scale = 0.35
        scale = max(0.1, min(1.0, scale))

        pixmap = QPixmap(photo_path)
        if pixmap.isNull() or pixmap.width() <= 0:
            self.draw_text(painter, "Photo unavailable", pos, 0.9, anchor=anchor, widget_name=widget_name)
            return

        target_w = max(120, int(self.central_widget.width() * scale))
        target_h = int(target_w * pixmap.height() / pixmap.width())
        max_h = int(self.central_widget.height() * 0.8)
        if target_h > max_h:
            ratio = max_h / max(1, target_h)
            target_h = max_h
            target_w = int(target_w * ratio)

        x, y = self._get_top_left_for_anchor(anchor, pos, target_w, target_h)
        rect = QRect(int(x), int(y), int(target_w), int(target_h))
        scaled = pixmap.scaled(target_w, target_h, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        painter.drawPixmap(rect, scaled)

    def draw_ical_month_widget(self, painter, widget_name, calendar_data, target_rect=None):
        pos = self.get_widget_layout(widget_name)
        anchor_x = int(pos["x"] * self.central_widget.width())
        anchor_y = int(pos["y"] * self.central_widget.height())
        anchor = pos.get("anchor", "nw")

        layout = self.get_ical_month_layout(widget_name, calendar_data, target_rect.size() if target_rect is not None else None)
        cell_w = layout["cell_w"]
        row_heights = layout["row_heights"]
        title_h = layout["title_h"]
        dow_h = layout["dow_h"]
        outer_w = layout["outer_w"]
        outer_h = layout["outer_h"]
        title_font = layout["title_font"]
        header_font = layout["header_font"]
        body_font = layout["body_font"]
        title_metrics = layout["title_metrics"]
        body_metrics = layout["body_metrics"]

        x0, y0 = self._get_top_left_for_anchor(anchor, (anchor_x, anchor_y), outer_w, outer_h)
        if target_rect is not None:
            x0, y0 = target_rect.x(), target_rect.y()
        panel_rect = QRect(int(x0), int(y0), int(outer_w), int(outer_h))

        glass = self.config.get("liquid_glass")
        if glass:
            if target_rect is not None:
                panel_rect = target_rect
            paint_panel(painter, panel_rect, self.config, self.glass_backdrop)
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(0, 0, 0, 120)))
            painter.drawRoundedRect(panel_rect, 12, 12)

        c_text = self.config.get("text_color", [255, 255, 255])
        c_shadow = self.config.get("text_shadow_color", [0, 0, 0])
        text_color = QColor(c_text[0], c_text[1], c_text[2])
        shadow_color = QColor(c_shadow[0], c_shadow[1], c_shadow[2])
        grid_color = QColor(167, 201, 239, 32) if glass else QColor(255, 255, 255, 45)
        accent_color = QColor(c_text[0], c_text[1], c_text[2], 90)
        today_fill = QColor(74, 155, 255, 58) if glass else QColor(c_text[0], c_text[1], c_text[2], 35)
        use_sharp_text = self.config.get("sharp_text_mode", False)

        painter.setFont(title_font)
        widget = self.widget_manager.widgets.get(widget_name)
        calendar_title = calendar_data.get("month_name", "Calendar")
        if widget and widget.showing_cached:
            calendar_title += " · " + widget.freshness_text()
        elif widget and widget.calendar_warning:
            calendar_title += " · " + widget.calendar_warning
        inset = 26 if glass else 12
        calendar_title = title_metrics.elidedText(calendar_title, Qt.TextElideMode.ElideRight, panel_rect.width() - 2 * inset)
        title_pos = QPoint(int(x0) + inset, int(y0) + title_metrics.ascent() + (14 if glass else 10))
        if not use_sharp_text:
            painter.setPen(shadow_color)
            painter.drawText(title_pos + QPoint(1, 1), calendar_title)
        painter.setPen(text_color)
        painter.drawText(title_pos, calendar_title)

        grid_x = int(x0) + (panel_rect.width() - cell_w * 7) // 2
        grid_y = int(y0) + 10 + title_h + dow_h
        dow_y = int(y0) + 10 + title_h
        weekdays = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
        painter.setFont(header_font)
        for idx, name in enumerate(weekdays):
            header_rect = QRect(grid_x + idx * cell_w, dow_y, cell_w, dow_h)
            painter.setPen(accent_color)
            painter.drawText(header_rect.translated(1, 1), Qt.AlignmentFlag.AlignCenter, name)
            painter.setPen(text_color)
            painter.drawText(header_rect, Qt.AlignmentFlag.AlignCenter, name)

        cal = calendar.Calendar(calendar.SUNDAY)
        weeks = cal.monthdayscalendar(calendar_data["year"], calendar_data["month"])
        weeks = [week for week in weeks if any(day_num for day_num in week)]
        if not weeks:
            weeks = [[0] * 7]
        today = datetime.now(pytz.timezone(widget_timezone_name(self.config, widget_name))).date()
        events_by_day = calendar_data.get("events", {})

        day_font = QFont(body_font)
        if glass:
            day_font.setWeight(QFont.Weight.DemiBold)
        event_top = body_metrics.height() + 6 if glass else max(22, body_metrics.height() + 8)
        line_height = body_metrics.height() + 2
        count_width = cell_w - QFontMetrics(day_font).horizontalAdvance("31") - 18
        count_color = QColor(*c_text[:3], 180)
        current_row_y = grid_y
        for row_idx, week in enumerate(weeks):
            cell_h = row_heights[row_idx]
            capacity = max(0, (cell_h - event_top - (2 if glass else 5)) // line_height)
            for col_idx, day_num in enumerate(week):
                cell_rect = QRect(grid_x + col_idx * cell_w, current_row_y, cell_w, cell_h)
                if day_num:
                    cell_date = date(calendar_data["year"], calendar_data["month"], day_num)
                    if cell_date == today:
                        painter.setPen(Qt.PenStyle.NoPen)
                        painter.setBrush(QBrush(today_fill))
                        painter.drawRoundedRect(cell_rect.adjusted(2, 2, -2, -2), 8, 8)

                painter.setPen(grid_color)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                if glass:
                    painter.drawLine(cell_rect.topLeft(), cell_rect.topRight())
                    if col_idx:
                        painter.drawLine(cell_rect.topLeft(), cell_rect.bottomLeft())
                else:
                    painter.drawRect(cell_rect)

                if not day_num:
                    continue

                painter.setPen(text_color)
                painter.setFont(day_font)
                day_text_rect = cell_rect.adjusted(6, 4, -4, -4)
                painter.drawText(day_text_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, str(day_num))

                day_key = date(calendar_data["year"], calendar_data["month"], day_num).isoformat()
                day_events = events_by_day.get(day_key, [])
                if not day_events:
                    continue

                painter.setFont(body_font)
                event_y = cell_rect.y() + event_top
                visible_events = day_events[:capacity]
                if glass and len(day_events) > capacity:
                    # Keep the first appointment visible even in a one-line cell.
                    count = f"+{len(day_events) - capacity}"
                    more = count + " more"
                    if body_metrics.horizontalAdvance(more) > count_width:
                        more = count
                    if body_metrics.horizontalAdvance(more) <= count_width:
                        painter.setPen(count_color)
                        painter.drawText(day_text_rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop, more)
                elif len(day_events) > capacity and capacity:
                    visible_events = day_events[:capacity - 1] + [{"text": f"+{len(day_events) - capacity + 1} more"}]
                for event_item in visible_events:
                    if isinstance(event_item, dict):
                        event_text = event_item.get("text", "")
                        event_color_hex = event_item.get("color", "#7dd3fc")
                        ongoing = event_item.get("ongoing", False)
                    else:
                        event_text = str(event_item)
                        event_color_hex = "#7dd3fc"
                        ongoing = False
                    trimmed = body_metrics.elidedText(event_text, Qt.TextElideMode.ElideRight, max(1, cell_w - 12))
                    event_rect = QRect(cell_rect.x() + 6, event_y, cell_w - 12, body_metrics.height())
                    color = QColor(event_color_hex)
                    if not color.isValid():
                        color = text_color
                    painter.setPen(shadow_color)
                    painter.drawText(event_rect.translated(1, 1), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, trimmed)
                    painter.setPen(color if ongoing else text_color)
                    painter.drawText(event_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, trimmed)
                    event_y += line_height
            current_row_y += cell_h

    def central_widget_mouse_press(self, event):
        if self.edit_mode and event.button() == Qt.MouseButton.LeftButton:
            click_point = event.position().toPoint()
            if self.add_widget_button_rect and self.add_widget_button_rect.contains(click_point):
                self.add_widget_from_edit_overlay()
                return
            for name, rect in list(self.widget_resize_hitboxes.items()):
                if self.widget_is_visible(name) and rect.contains(click_point):
                    if self.get_widget_layout(name).get("locked"):
                        return
                    raw, arranged = self.get_widget_layout_rects()
                    if name not in arranged:
                        return
                    self.drag_data = {
                        "widget": name,
                        "start_pos": QPointF(event.position()),
                        "start_widget_pos": self.config["widget_positions"][name].copy(),
                        "mode": "resize",
                        "start_scale": self.get_widget_resize_value(name),
                        "start_bbox": QRect(arranged[name]),
                        "resize_raw": {key: QRect(value) for key, value in raw.items()},
                        "resize_rects": {key: QRect(value) for key, value in arranged.items()},
                        "preview_ratio": 1.0,
                        "undo_pushed": False,
                        "undo_before": list(self.undo_stack),
                        "redo_before": list(self.redo_stack),
                        "surface_size": self.central_widget.size(),
                        "page": self.config.get("active_page", "default"),
                    }
                    self.selected_widgets = {name}
                    self.layout_feedback = ""
                    self.layout_blocked = False
                    self.central_widget.setCursor(Qt.CursorShape.SizeFDiagCursor)
                    return
            for name, rect in list(self.widget_delete_hitboxes.items()):
                if self.widget_is_visible(name) and rect.contains(click_point):
                    self.remove_widget_by_name(name, confirm=True)
                    self.widget_delete_hitboxes = {}
                    self.widget_resize_hitboxes = {}
                    self.central_widget.update()
                    return
            with QMutexLocker(self.config_mutex):
                for name in reversed(self.get_sorted_widget_names()):
                    if not self.widget_is_visible(name):
                        continue
                    bbox = self.get_widget_bbox(name)
                    if bbox and bbox.contains(click_point):
                        if self.get_widget_layout(name).get("locked"):
                            return
                        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                            if name in self.selected_widgets:
                                self.selected_widgets.remove(name)
                            else:
                                self.selected_widgets.add(name)
                            self.central_widget.update()
                            return
                        raw, arranged = self.get_widget_layout_rects()
                        if name not in self.selected_widgets:
                            self.selected_widgets = {name}
                        self.selected_widgets = self.movable_widget_selection(arranged)
                        self.drag_data = {
                            "widget": name, "mode": "move", "start_scale": None,
                            "start_pos": QPointF(event.position()),
                            "start_widget_pos": self.config["widget_positions"][name].copy(),
                            "start_bbox": QRect(arranged[name]),
                            "group_starts": {key: QRect(arranged[key]) for key in self.selected_widgets},
                            "resize_raw": {key: QRect(value) for key, value in raw.items()},
                            "resize_rects": {key: QRect(value) for key, value in arranged.items()},
                            "undo_pushed": False, "undo_before": list(self.undo_stack), "redo_before": list(self.redo_stack),
                            "surface_size": self.central_widget.size(), "page": self.config.get("active_page", "default"),
                        }
                        self.layout_feedback = ""
                        self.layout_blocked = False
                        self.setFocus()
                        self.central_widget.update()
                        return
            self.selected_widgets.clear()
            self.central_widget.update()

    def add_widget_from_edit_overlay(self):
        widget_types = [w for w in sorted(WIDGET_CLASSES.keys()) if w not in {"sunrise"}]
        display_map = {WIDGET_DISPLAY_NAMES.get(w, w.replace("_", " ").title()): w for w in widget_types}
        display_names = list(display_map.keys())
        selected_display, ok = QInputDialog.getItem(
            self,
            "Add Widget",
            "Widget Type:",
            display_names,
            0,
            False
        )
        if not ok or not selected_display:
            return
        widget_type = display_map[selected_display]
        widget_name = self.add_widget_by_type(widget_type)
        self.open_settings_dialog(widget_name=widget_name, widget_tab=True)

    def central_widget_mouse_move(self, event):
        self.show_overlay_controls()
        if self.edit_mode and not self.drag_data["widget"]:
            over_handle = any(rect.contains(event.position().toPoint())
                              for rect in self.widget_resize_hitboxes.values())
            self.central_widget.setCursor(Qt.CursorShape.SizeFDiagCursor if over_handle else Qt.CursorShape.ArrowCursor)
        if self.edit_mode and self.drag_data["widget"] and event.buttons() & Qt.MouseButton.LeftButton:
            delta = event.position() - QPointF(self.drag_data["start_pos"])
            if self.central_widget.width() == 0 or self.central_widget.height() == 0:
                return
            
            # Check if start_widget_pos is available
            if self.drag_data.get("start_widget_pos"):
                with QMutexLocker(self.config_mutex):
                    if self.drag_data.get("mode") == "resize":
                        self.update_widget_resize_preview(event.position())
                    else:
                        self.update_widget_move_preview(event.position())
                self.central_widget.update()

    def update_widget_move_preview(self, position):
        data = self.drag_data
        name = data["widget"]
        delta = position - data["start_pos"]
        if delta.isNull() and not data["undo_pushed"]:
            return
        if self.config.get("snap_to_grid", True):
            grid = float(self.config.get("grid_size", 0.01))
            step_x, step_y = max(1, self.central_widget.width() * grid), max(1, self.central_widget.height() * grid)
            delta = QPointF(round(delta.x() / step_x) * step_x, round(delta.y() / step_y) * step_y)
        starts = data["group_starts"]
        rects, guides, blocked = guided_group_move(starts, delta, self.central_widget.rect(),
            [r for key, r in data["resize_rects"].items() if key not in starts], snap=True)
        self.layout_blocked = blocked
        self.layout_feedback = "Another widget is in the way." if blocked else ""
        self.alignment_guides = guides
        if not blocked and any(rect != data["resize_rects"][key] for key, rect in rects.items()):
            if not data["undo_pushed"]:
                self.push_undo_snapshot()
                data["undo_pushed"] = True
            data["resize_rects"].update(rects)

    def movable_widget_selection(self, rects):
        selected = {name for name in self.selected_widgets if name in rects and not self.get_widget_layout(name).get("locked")}
        groups = {(self.get_widget_layout(name).get("group") or "").strip() for name in selected} - {""}
        return selected | {name for name in rects if not self.get_widget_layout(name).get("locked")
                           and (self.get_widget_layout(name).get("group") or "").strip() in groups}

    def select_visible_widgets(self, *, clear=False):
        if self.drag_data.get("widget"):
            return
        self.selected_widgets = set() if clear else {
            name for name in self.get_widget_layout_rects()[1] if not self.get_widget_layout(name).get("locked")}
        self.layout_feedback = ""
        self.layout_blocked = False
        self.central_widget.update()
        self.setFocus()

    def remember_layout_regions(self):
        """Capture legacy/edited areas before saving or replacing live widgets."""
        manager = getattr(self, "widget_manager", None)
        if not manager or not manager.widgets or self.drag_data.get("widget"):
            return
        width, height = self.central_widget.width(), self.central_widget.height()
        if width <= 0 or height <= 0:
            return
        for name, rect in self.get_widget_layout_rects()[1].items():
            layout = self.get_widget_layout(name)
            settings = self.config.get("widget_settings", {}).get(name, {})
            if saved_widget_frame(layout, settings, width, height) is None:
                # Empty startup placeholders are not a useful permanent content area.
                if not manager.widgets[name].text:
                    continue
                self.remember_widget_region(name, rect)

    def remember_widget_region(self, name, rect):
        width, height = self.central_widget.width(), self.central_widget.height()
        if rect.isEmpty() or width <= 0 or height <= 0:
            return
        layout = self.get_widget_layout(name)
        layout["display_frame"] = {
            "x": rect.x() / width, "y": rect.y() / height,
            "width": rect.width() / width, "height": rect.height() / height,
            "signature": layout_frame_signature(layout, self.config.get("widget_settings", {}).get(name, {})),
        }

    def store_displayed_layout(self, rects):
        for key, target in rects.items():
            raw = self.measure_widget_bbox(key)
            if not raw:
                continue
            layout = self.get_widget_layout(key)
            layout["fit_scale_x"] = max(0.001, min(4.0, target.width() / max(1, raw.width())))
            layout["fit_scale_y"] = max(0.001, min(4.0, target.height() / max(1, raw.height())))
            for axis, delta, extent in (("x", target.x() - raw.x(), self.central_widget.width()),
                                       ("y", target.y() - raw.y(), self.central_widget.height())):
                layout[axis] = max(0.0, min(1.0, (int(layout[axis] * extent) + delta + 1e-6) / max(1, extent)))
            self.remember_widget_region(key, target)

    def arrange_selected_widgets(self, operation):
        if self.drag_data.get("widget"):
            return
        rects = self.get_widget_layout_rects()[1]
        names = [name for name in self.selected_widgets if name in rects and not self.get_widget_layout(name).get("locked")]
        try:
            arranged = arrange_selection(rects, names, operation, self.central_widget.rect())
        except ValueError as error:
            self.layout_feedback = str(error)
            self.layout_blocked = True
        else:
            if arranged != rects:
                self.push_undo_snapshot()
                self.store_displayed_layout(arranged)
                self.save_config()
            self.layout_feedback = ""
            self.layout_blocked = False
        self.central_widget.update()
        self.setFocus()

    def nudge_selected_widgets(self, dx, dy):
        if self.drag_data.get("widget"):
            return
        current = self.get_widget_layout_rects()[1]
        self.selected_widgets = self.movable_widget_selection(current)
        names = self.selected_widgets
        if not names:
            return
        proposed = {name: rect.translated(dx, dy) if name in names else QRect(rect) for name, rect in current.items()}
        self.layout_blocked = not layout_fits(proposed, self.central_widget.rect())
        self.layout_feedback = "Another widget or the screen edge is in the way." if self.layout_blocked else ""
        if not self.layout_blocked:
            self.push_undo_snapshot()
            self.store_displayed_layout(proposed)
            self.save_config()
        self.central_widget.update()

    def cancel_layout_gesture(self):
        data = self.drag_data
        if not data.get("resize_rects"):
            return False
        self.undo_stack = data["undo_before"]
        self.redo_stack = data["redo_before"]
        self.drag_data = {"widget": None, "start_pos": None, "start_widget_pos": None, "mode": "move", "start_scale": None}
        self.alignment_guides = []
        self.layout_blocked = False
        self.layout_feedback = ""
        self.central_widget.unsetCursor()
        self.central_widget.update()
        return True

    def is_month_calendar(self, name):
        return name.split("_")[0] == "ical" and self.config.get("widget_settings", {}).get(name, {}).get("style") == "Month Calendar"

    def set_calendar_height(self, name, percent):
        raw, arranged = self.get_widget_layout_rects()
        if name not in arranged or not self.is_month_calendar(name):
            return
        if self.get_widget_layout(name).get("locked"):
            self.layout_feedback = "Unlock the calendar to change its height."
            return
        start = arranged[name]
        target, blocked = resize_calendar_rect(start, QPointF(0, self.central_widget.height() * percent / 100 - start.height()),
                                               self.central_widget.rect(), [rect for key, rect in arranged.items() if key != name])
        if target != start:
            self.push_undo_snapshot()
            arranged = dict(arranged); arranged[name] = target
            self.store_displayed_layout(arranged)
        self.layout_feedback = "Height stopped at another widget or the screen edge." if blocked else ""
        self.layout_blocked = blocked
        self.central_widget.update()

    def update_widget_resize_preview(self, position):
        data = self.drag_data
        name, scale = data["widget"], data["start_scale"]
        if self.is_month_calendar(name):
            rect, self.layout_blocked = resize_calendar_rect(
                data["start_bbox"], position - data["start_pos"], self.central_widget.rect(),
                [rect for key, rect in data["resize_rects"].items() if key != name])
            self.layout_feedback = "Resize stopped at another widget or the screen edge." if self.layout_blocked else ""
            if rect != data["resize_rects"][name]:
                if not data["undo_pushed"]:
                    self.push_undo_snapshot(); data["undo_pushed"] = True
                data["resize_rects"][name] = rect
            return
        is_photo = name.split("_")[0] in {"photomemories", "weatherradar"}
        lower, upper = (0.1, 1.0) if is_photo else (0.5, 3.0)
        rect, ratio = resize_widget_rect(
            data["start_bbox"], position - data["start_pos"], self.central_widget.rect(),
            [rect for key, rect in data["resize_rects"].items() if key != name],
            minimum=min(1.0, lower / scale), maximum=max(1.0, upper / scale),
            ticker=self.config.get("widget_settings", {}).get(name, {}).get("style") == "Ticker")
        start = data["start_bbox"]
        delta = position - data["start_pos"]
        ticker = self.config.get("widget_settings", {}).get(name, {}).get("style") == "Ticker"
        change = delta.y() / max(1, start.height()) if ticker else (delta.x() * start.width() + delta.y() * start.height()) / max(1, start.width() ** 2 + start.height() ** 2)
        requested = max(min(1.0, lower / scale), min(max(1.0, upper / scale), 1 + change))
        self.layout_blocked = ratio < requested - 0.001
        self.layout_feedback = "Resize stopped at another widget or the screen edge." if self.layout_blocked else ""
        if rect == data["resize_rects"][name]:
            return
        if not data["undo_pushed"]:
            self.push_undo_snapshot()
            data["undo_pushed"] = True
        data["resize_rects"][name] = rect
        data["preview_ratio"] = ratio

    def finish_widget_resize(self):
        data = self.drag_data
        if not data["undo_pushed"]:
            return False
        name = data["widget"]
        requested_scale = data["start_scale"] * data["preview_ratio"]
        if not self.is_month_calendar(name):
            self.set_widget_resize_value(name, requested_scale)
        self.store_displayed_layout(data["resize_rects"])
        return True

    def cancel_widget_resize(self):
        if self.drag_data.get("mode") != "resize":
            return False
        return self.cancel_layout_gesture()

    def central_widget_mouse_release(self, event):
        if self.edit_mode and self.drag_data["widget"] and event.button() == Qt.MouseButton.LeftButton:
            changed = True
            if self.drag_data.get("mode") == "resize":
                # Mouse release may carry a final position with no preceding move.
                self.update_widget_resize_preview(event.position())
                changed = self.finish_widget_resize()
            else:
                self.update_widget_move_preview(event.position())
                changed = self.drag_data["undo_pushed"]
                if changed:
                    self.store_displayed_layout(self.drag_data["resize_rects"])
            self.drag_data = {"widget": None, "start_pos": None, "start_widget_pos": None,
                              "mode": "move", "start_scale": None}
            self.central_widget.unsetCursor()
            self.alignment_guides = []
            self.central_widget.update()
            if changed:
                self.save_config()

    def keyPressEvent(self, event):
        arrows = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        if self.edit_mode and event.key() in arrows:
            dx, dy = arrows[event.key()]
            step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            self.nudge_selected_widgets(dx * step, dy * step)
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape and self.cancel_layout_gesture():
            return
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier and event.key() == Qt.Key.Key_Comma:
            self.open_settings_dialog()
            return
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier and event.key() == Qt.Key.Key_Z:
            self.undo_layout_change()
            return
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier and event.key() == Qt.Key.Key_Y:
            self.redo_layout_change()
            return
        if event.key() == Qt.Key.Key_Escape:
            self.set_fullscreen(False)
        elif event.key() == Qt.Key.Key_F11:
            self.set_fullscreen(not self.isFullScreen())
        elif event.key() == Qt.Key.Key_E:
            self.toggle_edit_mode()
        elif event.key() == Qt.Key.Key_S:
            self.open_settings_dialog()

    def open_settings_dialog(self, widget_name=None, widget_tab=False):
        self.cancel_widget_resize()
        dialog = SettingsDialog(self)
        if widget_tab or self.sender() == self.edit_button:
            dialog.tabs.setCurrentWidget(dialog.widget_tab)
        if widget_name:
            dialog.refresh_widget_list()
            for i in range(dialog.widget_list.count()):
                it = dialog.widget_list.item(i)
                if it.data(Qt.ItemDataRole.UserRole) == widget_name:
                    dialog.widget_list.setCurrentItem(it)
                    break
        dialog.exec()

    def toggle_edit_mode(self):
        self.cancel_layout_gesture()
        self.edit_mode = not self.edit_mode
        if self.edit_mode:
            self.overlay_hide_timer.stop()
        self.edit_button.setChecked(self.edit_mode)
        if not self.edit_mode:
            self.widget_delete_hitboxes = {}
            self.widget_resize_hitboxes = {}
            self.add_widget_button_rect = None
            # Rebuild with the edited settings, retain cached content, and refresh every widget.
            self.remember_layout_regions()
            self.widget_manager.config = self.config
            self.widget_manager.load_widgets()
        self.refresh_overlay_buttons()
        self.central_widget.update()

    def resizeEvent(self, event):
        self.refresh_overlay_buttons()
        super().resizeEvent(event)

    def show_error(self, message):
        self.error_message = message
        self.invalidate_text_overlay()
        self.central_widget.update()

    def clear_error_message(self):
        self.error_message = ""
        self.invalidate_text_overlay()
        self.central_widget.update()

    def after(self, ms, func):
        t = QTimer(self)
        t.setSingleShot(True)

        def run_and_dispose():
            try:
                func()
            finally:
                t.deleteLater()

        t.timeout.connect(run_and_dispose)
        t.start(ms)
        return t

    def capture_preview_image(self):
        if not self.central_widget:
            return None
        
        pixmap = self.central_widget.grab()
        if pixmap.width() > 1280 or pixmap.height() > 720:
            pixmap = pixmap.scaled(
                1280,
                720,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        byte_array = QBuffer()
        byte_array.open(QIODevice.OpenModeFlag.WriteOnly)
        pixmap.save(byte_array, "JPG", 72)
        image_data = byte_array.data().data()
        
        with QMutexLocker(self.preview_image_mutex):
            self.preview_image_data = image_data
        return image_data

    def update_preview_image(self):
        return self.capture_preview_image()

    def get_preview_image(self):
        with QMutexLocker(self.preview_image_mutex):
            return self.preview_image_data

    def handle_remote_config_update(self):
        # Called from the web server thread; queued signal marshals work to the UI thread.
        self.remote_config_update_requested.emit()

    def request_remote_config_replace(self, new_config):
        self.remote_config_replace_requested.emit(new_config)

    def replace_remote_config(self, new_config, persist=True):
        try:
            validated = self.normalized_config(new_config)
        except ValueError as e:
            print(f"Rejected remote config update: {e}")
            return
        with QMutexLocker(self.config_mutex):
            self.config.clear()
            self.config.update(validated)
        if persist:
            self.save_config()
        self.apply_remote_config()

    def queue_widget_text_update(self, widget_name, text, is_ticker=False):
        self.widget_text_update_requested.emit(widget_name, text, bool(is_ticker))

    def queue_widget_instance_text_update(self, source, text, is_ticker=False):
        self.widget_instance_text_update_requested.emit(source, text, bool(is_ticker))

    def apply_widget_instance_text_update(self, source, text, is_ticker=False):
        if self.widget_manager.widgets.get(source.widget_name) is source:
            self.apply_widget_text_update(source.widget_name, text, is_ticker)

    def apply_widget_text_update(self, widget_name, text, is_ticker=False):
        widget = self.widget_manager.widgets.get(widget_name) if getattr(self, "widget_manager", None) else None
        if not widget:
            return
        if is_ticker and widget.text != text:
            widget.ticker_scroll_x = 0.0
            widget.last_ticker_step_time = None
            widget.ticker_initialized = False
        widget.text = text
        if self.central_widget:
            self.central_widget.update()

    def _execute_ui_call(self, request):
        try:
            request["result"] = request["func"]()
        except Exception as e:
            request["error"] = e
        finally:
            request["event"].set()

    def call_on_ui_thread(self, func, timeout=10):
        if QThread.currentThread() == self.thread():
            return func()
        request = {"func": func, "event": threading.Event(), "result": None, "error": None}
        self.ui_call_requested.emit(request)
        if not request["event"].wait(timeout):
            raise TimeoutError("Timed out waiting for UI thread")
        if request["error"] is not None:
            raise request["error"]
        return request["result"]

    def apply_remote_config(self):
        self.migrate_config_schema()
        self.remote_audio_manager.apply(self.config.get("remote_audio"))
        self.set_fullscreen(self.config.get("fullscreen", True))
        self.restart_camera()
        self.widget_manager.config = self.config
        self.widget_manager.load_widgets()
        self.central_widget.update()

    def start_web_server(self):
        if self.web_server is None:
            try:
                host = self.config.get("web_server_host", "127.0.0.1")
                port = int(self.config.get("web_server_port", 815) or 815)
                self.web_server = web_server.start_server(self, host=host, port=port)
                print(f"Web server started on http://{host}:{port}.")
                if self.config.get("web_server_token"):
                    print("Remote web access is protected by the configured token.")
            except Exception as e:
                print(f"Failed to start web server: {e}")
                self.web_server = None

    def stop_web_server(self):
        if self.web_server:
            self.web_server.shutdown()
            self.web_server = None
            print("Web server stopped.")

    def closeEvent(self, event):
        self.stop_web_server()
        self.remote_audio_manager.shutdown()

        if getattr(self, "widget_manager", None) is not None:
            self.widget_manager.shutdown()

        if hasattr(self, "ticker_timer") and self.ticker_timer.isActive():
            self.ticker_timer.stop()
        if hasattr(self, "timer") and self.timer.isActive():
            self.timer.stop()
        backend = getattr(self, "media_backend", None)
        self.frame_pipeline.close(backend if isinstance(backend, OpenCvMediaBackend) else None)
        if backend is not None and not isinstance(backend, OpenCvMediaBackend):
            backend.stop()

        super().closeEvent(event)

if __name__ == "__main__":
    current_window = {"instance": None}

    def relaunch_on_crash(exc_type, exc_value, exc_traceback):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        window_ref = current_window.get("instance")
        if window_ref and window_ref.config.get("auto_relaunch_on_crash", False):
            try:
                restart_args = sys.argv[1:] if getattr(sys, "frozen", False) else sys.argv
                subprocess.Popen([sys.executable, *restart_args], cwd=os.getcwd())
            except Exception as e:
                print(f"Auto relaunch failed: {e}")
        os._exit(1)

    def thread_relaunch_on_crash(args):
        relaunch_on_crash(args.exc_type, args.exc_value, args.exc_traceback)

    sys.excepthook = relaunch_on_crash
    if hasattr(__import__("threading"), "excepthook"):
        import threading
        threading.excepthook = thread_relaunch_on_crash

    app = QApplication(sys.argv)
    app.setApplicationVersion(APP_VERSION)
    default_font = app.font()
    default_font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
    default_font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    app.setFont(default_font)
    app.setWindowIcon(QIcon(os.path.join(os.path.dirname(__file__), "resources", "icon.png")))
    window = MagicMirrorApp()
    current_window["instance"] = window
    window.show()
    sys.exit(app.exec())

