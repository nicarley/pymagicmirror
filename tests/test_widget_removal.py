"""Widget deletion must survive stale editors, layout gestures, and saved reloads."""
import copy
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtWidgets import QMessageBox, QSlider

import test_desktop
from Main import MagicMirrorApp
from config_store import ConfigStore
from web_server import _handle_action

SAVE_CONFIG = MagicMirrorApp.save_config


class WidgetRemovalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_desktop.DesktopRegressionTests.setUpClass.__func__(cls)

    settings_dialog = test_desktop.DesktopRegressionTests.settings_dialog
    paint_widgets = test_desktop.DesktopRegressionTests.paint_widgets
    mouse_event = test_desktop.DesktopRegressionTests.mouse_event

    def setUp(self):
        test_desktop.DesktopRegressionTests.setUp(self)
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = ConfigStore(Path(self.temp.name) / "config.json", self.window.normalized_config)
        patcher = patch.object(self.window, "config_store", return_value=self.store)
        patcher.start(); self.addCleanup(patcher.stop)
        self.window.save_config = types.MethodType(SAVE_CONFIG, self.window)
        self.window.save_config()

    def assert_removed(self, name):
        self.assertNotIn(name, self.window.config["widget_positions"])
        self.assertNotIn(name, self.window.config["widget_settings"])
        self.assertNotIn(name, self.window.widget_manager.widgets)
        self.assertNotIn(name, self.window.selected_widgets)

    def accept_dialog(self, dialog):
        with patch.object(self.window, "restart_camera"), patch.object(self.window.remote_audio_manager, "apply"):
            dialog.accept()

    def test_settings_remove_stays_removed_after_save_and_saved_reload(self):
        dialog = self.settings_dialog()
        with patch("Main.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            dialog.remove_button.click()
        self.assert_removed("sports_1")
        self.assertEqual(dialog.widget_list.count(), 1)
        self.assertEqual(dialog.widget_settings_area.property("current_widget"), "time_2")
        self.accept_dialog(dialog)
        saved = self.store.read(self.store.path)
        self.assertNotIn("sports_1", saved["widget_positions"])
        self.window.config.clear(); self.window.config.update(saved)
        self.window.widget_manager.load_widgets()
        self.assert_removed("sports_1")

    def test_removing_last_widget_clears_the_editor(self):
        dialog = self.settings_dialog()
        with patch("Main.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            dialog.remove_button.click()
            dialog.remove_button.click()
        self.assertEqual(dialog.widget_list.count(), 0)
        self.assertIsNone(dialog.widget_settings_area.property("current_widget"))
        self.assertIsNone(dialog.widget_settings_area.findChild(QSlider, "font_size_slider"))
        self.accept_dialog(dialog)
        self.assertEqual(self.window.config["widget_positions"], {})
        self.assertEqual(self.window.widget_manager.widgets, {})
        self.assertEqual(self.store.read(self.store.path)["widget_positions"], {})

    def test_canceling_removal_preserves_widget_and_editor(self):
        dialog = self.settings_dialog()
        before = copy.deepcopy(self.window.config)
        with patch("Main.QMessageBox.question", return_value=QMessageBox.StandardButton.No):
            dialog.remove_button.click()
        self.assertEqual(self.window.config, before)
        self.assertIn("sports_1", self.window.widget_manager.widgets)
        self.assertEqual(dialog.widget_settings_area.property("current_widget"), "sports_1")

    def test_stale_editor_cannot_recreate_widget_removed_remotely(self):
        dialog = self.settings_dialog()
        old_slider = dialog.widget_settings_area.findChild(QSlider, "font_size_slider")
        _handle_action(self.window, "remove_widget", {"widget_name": "sports_1"})
        old_slider.setValue(old_slider.value() + 10)
        dialog.save_current_widget_ui_to_config()
        self.assert_removed("sports_1")
        self.accept_dialog(dialog)
        self.assert_removed("sports_1")

    def test_stale_visibility_status_and_layout_reads_do_not_recreate_widget(self):
        self.window.remove_widget_by_name("sports_1", confirm=False)
        self.assertFalse(self.window.widget_is_visible("sports_1"))
        self.window.get_widget_status("sports_1")
        self.window.get_widget_layout("sports_1")
        self.assert_removed("sports_1")

    def test_layout_delete_button_removes_and_clears_selection(self):
        self.window.edit_mode = True
        self.window.selected_widgets = {"sports_1"}
        self.paint_widgets()
        point = self.window.widget_delete_hitboxes["sports_1"].center()
        with patch("Main.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            self.window.central_widget_mouse_press(self.mouse_event(QEvent.Type.MouseButtonPress, point))
        self.window.central_widget_mouse_release(self.mouse_event(QEvent.Type.MouseButtonRelease, point))
        self.window.toggle_edit_mode()
        self.assert_removed("sports_1")
        self.assertNotIn("sports_1", self.store.read(self.store.path)["widget_positions"])

    def test_remote_removal_during_resize_cancels_gesture_before_mouse_release(self):
        self.window.edit_mode = True
        self.paint_widgets()
        point = self.window.widget_resize_hitboxes["sports_1"].center()
        self.window.central_widget_mouse_press(self.mouse_event(QEvent.Type.MouseButtonPress, point))
        self.window.central_widget_mouse_move(self.mouse_event(QEvent.Type.MouseMove, QPointF(point) + QPointF(25, 25)))
        _handle_action(self.window, "remove_widget", {"widget_name": "sports_1"})
        self.assertIsNone(self.window.drag_data["widget"])
        self.window.central_widget_mouse_release(self.mouse_event(QEvent.Type.MouseButtonRelease, QPointF(point) + QPointF(25, 25)))
        self.paint_widgets()
        self.assert_removed("sports_1")


if __name__ == "__main__":
    unittest.main()
