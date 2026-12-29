"""Real widget geometry and painting regressions for automatic spacing."""

import copy
import random
import tempfile
import unittest
from unittest.mock import patch
from itertools import combinations

from PySide6.QtCore import QRect, QPointF
from PySide6.QtGui import QImage, QPainter
from PySide6.QtCore import Qt

import test_desktop
from widget_layout import arrange_widgets
from Main import MagicMirrorApp


class WidgetSpacingTests(unittest.TestCase):
    setUpClass = classmethod(test_desktop.DesktopRegressionTests.setUpClass.__func__)
    setUp = test_desktop.DesktopRegressionTests.setUp
    paint_widgets = test_desktop.DesktopRegressionTests.paint_widgets
    mouse_event = test_desktop.DesktopRegressionTests.mouse_event
    drag = test_desktop.DesktopRegressionTests.drag

    def assert_separated(self, rects, width=960, height=640):
        screen = QRect(0, 0, width, height)
        for rect in rects.values():
            self.assertTrue(screen.contains(rect), (screen, rect))
        for left, right in combinations(rects.values(), 2):
            self.assertFalse(left.intersects(right), (left, right))

    def overlap_widgets(self):
        self.window.config['widget_positions']['time_2'].update(page='default', x=0.1, y=0.2)
        self.window.widget_manager.widgets['time_2'].text = '12:34'

    def test_existing_overlaps_are_spaced_without_rewriting_saved_layout(self):
        self.overlap_widgets()
        for name in self.window.config["widget_positions"]:
            self.window.get_widget_layout(name)
        original = copy.deepcopy(self.window.config)
        raw, arranged = self.window.get_widget_layout_rects()
        self.assertTrue(raw['sports_1'].intersects(raw['time_2']))
        self.assert_separated(arranged)
        self.assertEqual(self.window.config, original)
        image = self.paint_widgets()
        # Every widget paints visible pixels inside its resolved hit target.
        for rect in arranged.values():
            self.assertTrue(any(image.pixelColor(x, y).red() > 180
                                for y in range(rect.top(), rect.bottom() + 1)
                                for x in range(rect.left(), rect.right() + 1)))

    def test_long_content_and_small_window_reflow(self):
        self.overlap_widgets()
        self.window.apply_widget_text_update('sports_1', 'Very wide sports heading ' * 8 + '\n' + '\n'.join(['Score'] * 18))
        self.window.central_widget.resize(320, 240)
        raw, arranged = self.window.get_widget_layout_rects()
        self.assert_separated(arranged, 320, 240)
        self.assertLess(arranged['sports_1'].width(), raw['sports_1'].width())
        self.paint_widgets()

    def test_drag_into_neighbor_and_resize_remain_separated(self):
        self.overlap_widgets()
        self.window.edit_mode = True
        self.paint_widgets()
        initial = self.window.get_widget_bbox('sports_1')
        start = QPointF(self.window.get_widget_bbox('time_2').center())
        self.drag(start, QPointF(initial.center()))
        self.assert_separated(self.window.get_widget_layout_rects()[1])
        self.window.set_widget_resize_value('time_2', 3.0)
        self.assert_separated(self.window.get_widget_layout_rects()[1])

    def test_locked_widget_has_first_choice_and_hidden_widgets_reserve_no_space(self):
        self.overlap_widgets()
        self.window.config['widget_positions']['time_2']['locked'] = True
        raw, arranged = self.window.get_widget_layout_rects()
        self.assertEqual(raw['time_2'], arranged['time_2'])
        self.assert_separated(arranged)
        self.window.config['widget_positions']['time_2']['page'] = 'other'
        self.assertEqual(list(self.window.get_widget_layout_rects()[1]), ['sports_1'])
        self.window.config['widget_positions']['time_2'].update(page='default', visibility_rules={
            'enabled': True, 'background_modes': ['Video']})
        self.assertEqual(list(self.window.get_widget_layout_rects()[1]), ['sports_1'])

    def test_multiple_tickers_reserve_separate_full_width_strips(self):
        self.overlap_widgets()
        for name in ('sports_1', 'time_2'):
            self.window.config['widget_settings'][name]['style'] = 'Ticker'
        rects = self.window.get_widget_layout_rects()[1]
        self.assert_separated(rects)
        self.assertTrue(all(rect.width() == 960 and rect.left() == 0 for rect in rects.values()))
        self.paint_widgets()

    def test_center_anchor_and_padded_heading_are_measured_consistently(self):
        self.assertEqual(self.window._get_top_left_for_anchor('center', (100, 100), 60, 40), (70, 80))
        self.window.config['widget_positions']['sports_1'].update(x=0.5, y=0.5, anchor='center')
        self.window.widget_manager.widgets['sports_1'].text = 'Large heading\nSecond line'
        raw = self.window.measure_widget_bbox('sports_1')
        image = QImage(960, 640, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        self.window.widget_manager.widgets['sports_1'].draw(painter, self.window)
        painter.end()
        for y in range(image.height()):
            for x in range(image.width()):
                if image.pixelColor(x, y).alpha():
                    self.assertTrue(raw.contains(x, y), (x, y, raw))

    def test_dense_layouts_fit_and_preserve_noncolliding_positions(self):
        free = {'a': QRect(10, 20, 50, 30), 'b': QRect(200, 200, 30, 30)}
        self.assertEqual(arrange_widgets(free, 400, 300), free)
        rng = random.Random(21)
        for _ in range(15):
            bounds = {str(i): QRect(rng.randrange(-100, 400), rng.randrange(-100, 300),
                                    rng.randrange(30, 600), rng.randrange(20, 400))
                      for i in range(12)}
            arranged = arrange_widgets(bounds, 400, 300, locked=('0',), tickers=('1', '2'))
            self.assertEqual(set(arranged), set(bounds))
            self.assert_separated(arranged, 400, 300)

    def test_photo_and_month_calendar_share_the_same_spacing(self):
        with tempfile.TemporaryDirectory() as folder:
            photo_path = folder + '/photo.png'
            photo = QImage(200, 150, QImage.Format.Format_ARGB32)
            photo.fill(Qt.GlobalColor.white)
            self.assertTrue(photo.save(photo_path))
            photo_name = self.window.add_widget_by_type('photomemories')
            calendar_name = self.window.add_widget_by_type('ical')
            self.window.widget_manager.widgets[photo_name].current_photo_path = photo_path
            self.window.config['widget_settings'][calendar_name]['style'] = 'Month Calendar'
            self.window.widget_manager.widgets[calendar_name].month_calendar_data = {
                'year': 2026, 'month': 10, 'month_name': 'October 2026', 'events': {}}
            self.assert_separated(self.window.get_widget_layout_rects()[1])
            self.paint_widgets()
            snapshot = self.window.preview_widget_bounds['widgets']
            self.assertIn(photo_name, snapshot)
            self.assertIn(calendar_name, snapshot)

    def test_saved_regions_survive_content_refresh_reload_and_screen_resize(self):
        self.window.config['widget_positions']['time_2'].update(page='default')
        self.window.widget_manager.widgets['time_2'].text = '12:34'
        initial = self.window.get_widget_layout_rects()[1]
        self.window.store_displayed_layout(initial)
        config = MagicMirrorApp.normalized_config(self.window.config)
        with patch.object(MagicMirrorApp, 'load_config',
                          lambda app: setattr(app, 'config', copy.deepcopy(config))):
            restored = MagicMirrorApp()
        self.addCleanup(restored.close)
        restored.scene_scheduler_timer.stop()
        restored.central_widget.resize(960, 640)
        self.assertEqual(restored.get_widget_layout_rects()[1], initial)
        restored.apply_widget_text_update('sports_1', 'Much longer scoreboard ' * 20 + '\n' * 15)
        self.assertEqual(restored.get_widget_layout_rects()[1], initial)
        restored.widget_manager.load_widgets()
        self.assertEqual(restored.get_widget_layout_rects()[1], initial)
        restored.config['active_page'] = 'other'
        self.assertEqual(restored.get_widget_layout_rects()[1], {})
        restored.config['active_page'] = 'default'
        for width, height in ((480, 320), (320, 600), (1920, 1080), (960, 640)):
            restored.central_widget.resize(width, height)
            rects = restored.get_widget_layout_rects()[1]
            self.assert_separated(rects, width, height)
            for name, rect in rects.items():
                old = initial[name]
                self.assertAlmostEqual(rect.x() / width, old.x() / 960, delta=1 / width)
                self.assertAlmostEqual(rect.y() / height, old.y() / 640, delta=1 / height)
                self.assertAlmostEqual(rect.width() / width, old.width() / 960, delta=2 / width)
                self.assertAlmostEqual(rect.height() / height, old.height() / 640, delta=2 / height)
        self.assertEqual(restored.get_widget_layout_rects()[1], initial)

    def test_finishing_edit_preserves_legacy_layout_before_feed_refresh(self):
        initial = self.window.get_widget_layout_rects()[1]
        self.window.edit_mode = True
        self.window.toggle_edit_mode()
        self.window.apply_widget_text_update('sports_1', 'Different content ' * 30)
        self.assertEqual(self.window.get_widget_layout_rects()[1], initial)

    def test_deliberate_geometry_changes_still_resize_saved_widgets(self):
        before = self.window.get_widget_layout_rects()[1]
        self.window.store_displayed_layout(before)
        self.window.set_widget_resize_value('sports_1', 0.5)
        self.assertLess(self.window.get_widget_bbox('sports_1').width(), before['sports_1'].width())

    def test_moving_center_anchored_widget_after_large_content_change_survives_save(self):
        self.window.get_widget_layout('sports_1').update(x=.5, y=.5, anchor='center')
        initial = self.window.get_widget_layout_rects()[1]
        self.window.store_displayed_layout(initial)
        self.window.apply_widget_text_update('sports_1', 'Long updated content ' * 200)
        moved = {name: rect.translated(10, 10) for name, rect in initial.items()}
        self.window.store_displayed_layout(moved)
        self.window.config.update(MagicMirrorApp.normalized_config(self.window.config))
        self.assertEqual(self.window.get_widget_layout_rects()[1], moved)
