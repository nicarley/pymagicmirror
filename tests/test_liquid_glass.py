"""Exercise the real desktop painter and editing paths without network requests."""

import copy
from itertools import combinations
from pathlib import Path
import unittest
from unittest.mock import patch

from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QFontDatabase, QImage, QPainter, QPixmap

import test_desktop
from Main import GLASS_TEMPLATE, MagicMirrorApp, OnboardingDialog, install_glass_layout
from widget_manager import collect_ical_feeds


class GlassMirrorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_desktop.DesktopRegressionTests.setUpClass.__func__(cls)
        for filename in ("segoeui.ttf", "seguisb.ttf", "segoeuil.ttf"):
            path = Path("C:/Windows/Fonts") / filename
            if path.exists():
                QFontDatabase.addApplicationFont(str(path))

    setUp = test_desktop.DesktopRegressionTests.setUp
    paint = test_desktop.DesktopRegressionTests.paint_widgets
    mouse_event = test_desktop.DesktopRegressionTests.mouse_event
    drag = test_desktop.DesktopRegressionTests.drag
    dialog = test_desktop.DesktopRegressionTests.settings_dialog

    def test_template_preserves_existing_pages_and_uses_configured_feeds(self):
        cfg = self.window.config
        cfg["widget_positions"].update(rss_1={"page": "default"}, dailyagenda_1={"page": "default"})
        cfg["widget_settings"].update(rss_1={"urls": ["https://example.test/feed"], "style": "Ticker"},
                                      dailyagenda_1={"urls": ["https://example.test/calendar"]})
        original = copy.deepcopy(cfg)
        install_glass_layout(cfg)
        self.assertEqual(cfg["active_page"], GLASS_TEMPLATE)
        for section in ("widget_positions", "widget_settings"):
            for name, entry in original[section].items():
                self.assertEqual(cfg[section][name], entry)
        self.assertEqual(collect_ical_feeds(cfg, "dailyagenda_2"), collect_ical_feeds(cfg, "dailyagenda_1"))
        self.assertEqual(cfg["widget_settings"]["rss_2"]["article_count"], 1)
        self.assertEqual(cfg["widget_settings"]["rss_2"]["style"], "Normal")
        self.assertIsNot(cfg["widget_settings"]["rss_1"]["urls"], cfg["widget_settings"]["rss_2"]["urls"])
        installed = copy.deepcopy(cfg)
        install_glass_layout(cfg)
        self.assertEqual(cfg, installed)

    def test_first_run_and_repeat_with_no_feeds(self):
        cfg = self.window.config
        cfg["widget_positions"].clear()
        cfg["widget_settings"].clear()
        dialog = OnboardingDialog(self.window)
        self.addCleanup(dialog.deleteLater)
        self.assertEqual(dialog.theme_combo.currentText(), GLASS_TEMPLATE)
        self.assertEqual(dialog.template_combo.currentText(), GLASS_TEMPLATE)
        dialog.apply()
        self.assertTrue(cfg["liquid_glass"])
        self.assertEqual(cfg["active_page"], "default")
        self.assertIn("calendar_1", cfg["widget_positions"])
        self.assertNotIn("rss_1", cfg["widget_positions"])
        self.assertNotIn("dailyagenda_1", cfg["widget_positions"])
        self.window.apply_template(GLASS_TEMPLATE)
        self.assertEqual(len(cfg["widget_positions"]), 8)

    def test_appearance_only_and_return_to_classic(self):
        dialog = self.dialog()
        dialog.hide_widget_outlines_check.setChecked(True)
        before = copy.deepcopy(self.window.config["widget_positions"])
        dialog.theme_combo.setCurrentText(GLASS_TEMPLATE)
        self.assertTrue(self.window.config["liquid_glass"])
        self.assertFalse(dialog.hide_widget_outlines_check.isChecked())
        self.assertEqual(self.window.config["widget_positions"], before)
        self.paint()
        dialog.theme_combo.setCurrentText("Default")
        self.assertFalse(self.window.config["liquid_glass"])

    def test_real_renderer_tracks_portrait_and_landscape_after_save(self):
        window = self.window
        cfg = window.config
        cfg["widget_positions"].update(ical_1={"page": "default"}, rss_1={"page": "default"})
        cfg["widget_settings"].update(ical_1={"feeds": [{"url": "https://example.test/ical"}]},
                                      rss_1={"urls": ["https://example.test/rss"]})
        window.apply_template(GLASS_TEMPLATE)
        self.assertTrue(collect_ical_feeds(cfg, "dailyagenda_1"))
        for name, text in {
            "date_1": "Tuesday 29 December", "time_1": "13:18", "quotes_1": "Make it a great day.",
            "dailyagenda_1": "Daily Agenda\nTue 12/29 09:30 AM  Breakfast\nFri 01/01  New Year",
            "weatherforecast_1": "Salem, IL\n☀️ 43°F, Sunny\n\nTue: ☀️ 22°/43°F\nWed: ☁️ 18°/39°F",
            "moon_1": "First Quarter 🌓", "rss_2": "News\n• A headline",
            "sunrise_1": "Sunrise / Sunset\nSunrise: 07:15 AM\nSunset: 04:45 PM\nDay: 09:30:00",
        }.items():
            window.widget_manager.widgets[name].text = text
        window.widget_manager.widgets["system_1"]._update_text()
        for w, h in ((1080, 1920), (1920, 1080), (480, 800), (960, 640)):
            with self.subTest(size=(w, h)):
                window.central_widget.resize(w, h)
                rects = window.get_widget_layout_rects()[1]
                self.assertEqual(len(rects), 9)
                self.assertTrue(all(QRect(0, 0, w, h).contains(r) for r in rects.values()))
                self.assertFalse(any(a.intersects(b) for a, b in combinations(rects.values(), 2)))
                self.assertAlmostEqual(rects["time_1"].center().x(), w / 2, delta=1)
                self.assertGreater(rects["time_1"].height(), .1 * h)
                self.assertLess(rects["date_1"].bottom(), rects["time_1"].top())
                self.assertEqual(rects["moon_1"].left() == rects["dailyagenda_1"].left(), w < h)
                image = self.paint()
                self.assertEqual(image.pixelColor(0, 0).name(), "#000000")
                self.assertEqual(window.preview_widget_bounds["widgets"]["time_1"]["width"],
                                 rects["time_1"].width() / w)
                cfg["widget_settings"]["time_1"]["font_scale"] = 1.1
                window.remember_layout_regions()
                cfg.update(MagicMirrorApp.normalized_config(cfg))
                self.assertEqual(window.get_widget_layout_rects()[1], rects)

    def test_moving_a_template_widget_and_undo(self):
        window = self.window
        window.apply_template(GLASS_TEMPLATE)
        window.edit_mode = True
        before = window.get_widget_bbox("time_1")
        start = QPointF(before.center())
        self.drag(start, start + QPointF(40, 0))
        after = window.get_widget_bbox("time_1")
        self.assertGreater(after.x(), before.x())
        window.config.update(window.normalized_config(window.config))
        self.assertEqual(window.get_widget_bbox("time_1"), after)
        window.undo_layout_change()
        self.assertEqual(window.get_widget_bbox("time_1"), before)

    def test_backdrop_sampling_and_feed_failures(self):
        window = self.window
        window.apply_template(GLASS_TEMPLATE)
        weather = window.widget_manager.widgets["weatherforecast_1"]
        weather.set_error("network", None, "No connection")
        canvas = QImage(960, 640, QImage.Format.Format_ARGB32)
        background = QPixmap(700, 500)
        background.fill(Qt.GlobalColor.white)
        with QPainter(canvas) as painter:
            for mode in ("fit", "fill"):
                window.config["background_fit_mode"] = mode
                window.draw_background_pixmap(painter, canvas.rect(), background)
                window.draw_widget_layer(painter)
                self.assertTrue(painter.transform().isIdentity())
                self.assertFalse(painter.hasClipping())
                self.assertIsNotNone(window.glass_backdrop)
        window.setup_camera()
        self.assertIsNone(window.glass_backdrop)
        self.paint()

    def test_clock_repaints_only_when_text_changes(self):
        widget = self.window.widget_manager.widgets["time_2"]
        with patch.object(self.window.central_widget, "update") as update:
            widget.update_local_text(self.window)
            update.assert_called_once()
            with patch.object(widget, "_update_text"):
                widget.update_local_text(self.window)
            update.assert_called_once()
