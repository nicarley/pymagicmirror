"""Animated radar playback, worker delivery, and layout/lifecycle regressions."""
import time
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QEvent, QPoint, Qt, QThread
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QComboBox, QSlider, QSpinBox

import test_desktop
from weather_radar import RADAR_GIF_URL, RADAR_SOURCES, download_radar
from widget_manager import WeatherRadarWidget


# Two solid frames (red and blue), 100 ms each, with no loop extension.
# The player must loop even when the GIF itself only requests one play.
GIF = (b"GIF89a\x02\x00\x01\x00\x80\x00\x00"
       b"\xff\x00\x00\x00\x00\xff"
       b"\x21\xf9\x04\x00\x0a\x00\x00\x00"
       b"\x2c\x00\x00\x00\x00\x02\x00\x01\x00\x00\x02\x02\x04\x0a\x00"
       b"\x21\xf9\x04\x00\x0a\x00\x00\x00"
       b"\x2c\x00\x00\x00\x00\x02\x00\x01\x00\x00\x02\x02\x4c\x0a\x00\x3b")


class RadarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_desktop.DesktopRegressionTests.setUpClass.__func__(cls)

    settings_dialog = test_desktop.DesktopRegressionTests.settings_dialog
    paint_widgets = test_desktop.DesktopRegressionTests.paint_widgets
    mouse_event = test_desktop.DesktopRegressionTests.mouse_event
    drag = test_desktop.DesktopRegressionTests.drag

    def setUp(self):
        test_desktop.DesktopRegressionTests.setUp(self)
        self.name = self.window.add_widget_by_type("weatherradar")
        self.widget = self.window.widget_manager.widgets[self.name]

    def install(self, data=GIF):
        self.widget.ensure_player(self.window)
        self.widget.receive_radar(self.window, data, "")
        self.assertTrue(self.widget.gif_data)

    def pump_until(self, predicate, timeout=2):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.qt_app.processEvents()
            if predicate():
                return
            time.sleep(0.005)
        self.fail("Timed out waiting for radar playback")

    def test_player_animates_and_repeats_finite_gif(self):
        self.install()
        movie = self.widget.player.movie
        movie.stop()
        frames, images = [], []
        def capture(frame):
            frames.append(frame)
            rect = self.window.get_widget_bbox(self.name)
            images.append(self.paint_widgets().pixelColor(rect.center()).name())
        movie.frameChanged.connect(capture)
        movie.start()
        self.pump_until(lambda: len(frames) >= 5)
        self.assertIn("#ff0000", images)
        self.assertIn("#0000ff", images)
        self.assertGreaterEqual(frames.count(0), 2)
        self.assertIs(movie.thread(), self.qt_app.thread())

    def test_same_download_does_not_restart_animation(self):
        self.install()
        original = self.widget.player.movie
        self.widget.receive_radar(self.window, GIF, "")
        self.assertIs(self.widget.player.movie, original)
        self.assertFalse(self.widget.showing_cached)

    def test_failed_or_invalid_refresh_keeps_working_movie(self):
        self.install()
        original = self.widget.player.movie
        self.widget.receive_radar(self.window, None, "Offline")
        self.assertIs(self.widget.player.movie, original)
        self.assertTrue(self.widget.showing_cached)
        self.assertIn("Offline", self.widget.freshness_text())
        self.widget.receive_radar(self.window, b"not a gif", "")
        self.assertIs(self.widget.player.movie, original)
        self.assertEqual(self.widget.gif_data, GIF)
        self.assertIn("unreadable", self.widget.last_error)
        self.widget.receive_radar(self.window, GIF, "")
        self.assertFalse(self.widget.showing_cached)
        self.assertEqual(self.widget.last_error, "")

    def test_worker_returns_on_gui_thread_and_does_not_duplicate_refresh(self):
        import threading
        release = threading.Event()
        self.addCleanup(release.set)
        threads = []
        def fetch(_session, url):
            self.assertEqual(url, RADAR_GIF_URL)
            threads.append(QThread.currentThread())
            release.wait(2)
            return GIF
        with patch("widget_manager.download_radar", side_effect=fetch):
            self.assertTrue(self.widget.refresh_now(self.window))
            self.assertFalse(self.widget.refresh_now(self.window))
            release.set()
            self.pump_until(lambda: not self.widget.refresh_in_progress)
        self.assertTrue(self.widget.gif_data)
        self.assertIsNot(threads[0], self.qt_app.thread())
        self.assertIs(self.widget.player.movie.thread(), self.qt_app.thread())

    def test_reloading_and_removing_release_movie_and_ignore_old_results(self):
        self.install()
        old, old_player = self.widget, self.widget.player
        self.window.widget_manager.load_widgets()
        replacement = self.window.widget_manager.widgets[self.name]
        self.assertIsNot(old, replacement)
        self.assertTrue(old.closed)
        self.assertTrue(old_player.closed)
        self.assertIsNone(old_player.movie)
        self.assertEqual(replacement.gif_data, GIF)
        replacement.ensure_player(self.window)
        self.assertIsNotNone(replacement.player.movie)
        old_player.receive(b"invalid", "late response")
        self.assertEqual(replacement.last_error, "")
        player = replacement.player
        self.window.remove_widget_by_name(self.name, confirm=False)
        self.assertTrue(player.closed)
        self.assertIsNone(player.movie)

    def test_radar_reserves_space_while_loading_and_obeys_pages_and_resize(self):
        rect = self.window.measure_widget_bbox(self.name)
        self.assertGreater(rect.width(), 300)
        self.assertGreater(rect.height(), 200)
        _, rects = self.window.get_widget_layout_rects()
        self.assertFalse(rects[self.name].intersects(rects["sports_1"]))
        self.window.set_widget_resize_value(self.name, 0.25)
        self.assertEqual(self.window.get_widget_resize_value(self.name), 0.25)
        self.assertLess(self.window.measure_widget_bbox(self.name).width(), rect.width())
        self.window.config["active_page"] = "other"
        self.assertNotIn(self.name, self.window.get_widget_layout_rects()[1])

    def test_radar_edit_controls_resize_image_and_keep_neighbors_in_place(self):
        self.install()
        self.window.edit_mode = True
        self.paint_widgets()
        before = self.window.get_widget_bbox("sports_1")
        handle = self.window.widget_resize_hitboxes[self.name].center()
        self.drag(handle, handle - QPoint(40, 20))
        self.assertLess(self.window.get_widget_resize_value(self.name), 0.45)
        self.assertEqual(self.window.get_widget_bbox("sports_1"), before)
        self.assertFalse(self.window.get_widget_bbox(self.name).intersects(before))

    def test_settings_expose_source_size_and_refresh(self):
        summary = self.window.get_widget_registry_summary()["weatherradar"]
        self.assertEqual(summary["category"], "Weather")
        dialog = self.settings_dialog()
        for index in range(dialog.widget_list.count()):
            if dialog.widget_list.item(index).data(Qt.ItemDataRole.UserRole) == self.name:
                dialog.widget_list.setCurrentRow(index)
                break
        refresh = dialog.widget_settings_area.findChild(QSpinBox, "radar_refresh_minutes")
        width = dialog.widget_settings_area.findChild(QSlider, "radar_scale_slider")
        source = dialog.widget_settings_area.findChild(QComboBox, "radar_source_combo")
        self.assertEqual(source.currentData(), "national")
        with patch("widget_manager.download_radar", return_value=GIF) as fetch:
            source.setCurrentIndex(source.findData("klsx"))
            self.pump_until(lambda: not self.widget.refresh_in_progress)
        self.assertEqual(fetch.call_args.args[1], RADAR_SOURCES["klsx"]["url"])
        self.assertEqual(self.window.config["widget_settings"][self.name]["source"], "klsx")
        refresh.setValue(3)
        width.setValue(50)
        self.assertEqual(self.widget.get_refresh_interval(), 180000)
        self.assertEqual(self.window.get_widget_resize_value(self.name), 0.5)
        self.window.config["widget_settings"][self.name]["refresh_minutes"] = -10
        self.assertEqual(self.widget.get_refresh_interval(), 60000)

    def test_switching_source_drops_cached_radar_and_ignores_pending_old_result(self):
        self.install()
        old_player = self.widget.player
        self.widget.refresh_in_progress = True
        self.window.config["widget_settings"][self.name]["source"] = "klsx"
        with patch("widget_manager.download_radar", side_effect=OSError("offline")) as fetch:
            self.assertTrue(self.widget.refresh_now(self.window))
            self.pump_until(lambda: not self.widget.refresh_in_progress)
        self.assertEqual(fetch.call_args.args[1], RADAR_SOURCES["klsx"]["url"])
        self.assertTrue(old_player.closed)
        old_player.receive(GIF, "")
        self.assertEqual(self.widget.gif_data, b"")
        self.assertFalse(self.widget.showing_cached)
        self.assertIsNone(self.widget.player.movie)
        self.install()
        self.window.widget_manager.load_widgets()
        replacement = self.window.widget_manager.widgets[self.name]
        self.assertEqual(replacement.gif_data, GIF)
        self.assertEqual(replacement.cache_identity(), RADAR_SOURCES["klsx"]["url"])
        self.window.config["widget_settings"][self.name]["source"] = "national"
        self.window.widget_manager.load_widgets()
        self.assertEqual(self.window.widget_manager.widgets[self.name].gif_data, b"")

    def test_radar_loading_and_new_aspect_ratio_keep_saved_area(self):
        before = self.window.get_widget_layout_rects()[1]
        self.window.store_displayed_layout(before)
        self.install()  # Tiny 2:1 GIF differs from the loading placeholder's ratio.
        self.assertEqual(self.window.get_widget_layout_rects()[1], before)
        self.window.widget_manager.load_widgets()
        self.assertEqual(self.window.get_widget_layout_rects()[1], before)


class RadarDownloadTests(unittest.TestCase):
    def session(self, data):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.iter_content.return_value = [data]
        session = Mock()
        session.get.return_value = response
        return session

    def test_uses_supplied_noaa_gif_url(self):
        session = self.session(GIF)
        self.assertEqual(download_radar(session), GIF)
        self.assertEqual(session.get.call_args.args[0], RADAR_GIF_URL)
        self.assertTrue(session.get.call_args.kwargs["stream"])

    def test_downloads_selected_st_louis_loop(self):
        session = self.session(GIF)
        self.assertEqual(download_radar(session, RADAR_SOURCES["klsx"]["url"]), GIF)
        self.assertEqual(session.get.call_args.args[0],
                         "https://radar.weather.gov/ridge/standard/KLSX_loop.gif")

    def test_rejects_html_oversized_downloads_and_invalid_dimensions(self):
        with self.assertRaises(ValueError):
            download_radar(self.session(b"<html>Service unavailable</html>"))
        with patch("weather_radar.MAX_GIF_BYTES", 8), self.assertRaises(ValueError):
            download_radar(self.session(GIF))
        with self.assertRaises(ValueError):
            download_radar(self.session(GIF[:6] + b"\xff\xff\xff\xff" + GIF[10:]))


if __name__ == "__main__":
    unittest.main()
