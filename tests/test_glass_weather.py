"""Exercise the glass forecast with the real widget's offline output."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication

from glass_weather import _forecast, draw_weather
from widget_manager import WeatherForecastWidget


class GlassWeatherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.widget = WeatherForecastWidget({"timezone": "UTC"}, "weatherforecast_1")
        periods = [
            {"startTime": f"2026-02-0{day}T{hour}:00:00Z", "isDaytime": hour == 12,
             "temperature": day * 4 - hour, "temperatureUnit": "F", "shortForecast": condition}
            for day, condition in enumerate(
                ("Partly Cloudy", "Snow", "Sunny", "Rain", "Fog"), start=1)
            for hour in (12, 18)
        ]
        with patch("widget_manager.get_nws_forecast_url", return_value="offline"), \
                patch("widget_manager.SESSION.get") as get:
            get.return_value.json.return_value = {"properties": {"periods": periods}}
            self.widget._update_text_worker(None)

    def test_widget_report_with_negative_temperatures(self):
        location, current, days = _forecast(self.widget.text)
        self.assertEqual(location, "Salem, IL")
        self.assertEqual(current[1:], ("-8°", "F", "Partly Cloudy"))
        self.assertEqual(len(days), 5)
        self.assertEqual(days[0][2:], (-14, -8))

    def test_status_or_malformed_report_uses_standard_text(self):
        self.widget.set_error("network", None, "Offline")
        self.assertIn("Offline", self.widget.text)
        for value in (self.widget.text, "Waiting for data", "Weather  Error", "City\n40°F, Clear\n\n?"):
            self.widget.text = value
            self.assertFalse(draw_weather(None, QRectF(0, 0, 200, 175), self.widget, None, None))

    def test_portrait_compact_and_wide_cards_restore_painter(self):
        for w, h in ((400, 450), (420, 300), (200, 175), (145, 250), (330, 120)):
            with self.subTest(size=(w, h)):
                image = QImage(w + 20, h + 20, QImage.Format.Format_ARGB32)
                image.fill(Qt.GlobalColor.transparent)
                rect = QRectF(10, 10, w, h)
                with QPainter(image) as painter:
                    self.assertTrue(draw_weather(painter, rect, self.widget, QFont(), QColor("white")))
                    self.assertTrue(painter.transform().isIdentity())
                    self.assertFalse(painter.hasClipping())
                self.assertEqual(image.pixelColor(9, h // 2).alpha(), 0)
                self.assertTrue(any(image.pixelColor(x, y).blue() > 160
                                    for y in range(h // 2, h, 2)
                                    for x in range(10 + w // 2, w, 2)))
