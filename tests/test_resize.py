"""Pointer-level checks for smooth widget resizing."""
import copy
import unittest
from unittest.mock import patch
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRect
from PySide6.QtGui import QFontDatabase

import test_desktop
from widget_layout import resize_widget_rect


class ResizeInteractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_desktop.DesktopRegressionTests.setUpClass.__func__(cls)
        for filename in ('segoeui.ttf', 'segoeuib.ttf'):
            font = Path('C:/Windows/Fonts') / filename
            if font.exists():
                QFontDatabase.addApplicationFont(str(font))

    setUp = test_desktop.DesktopRegressionTests.setUp
    paint_widgets = test_desktop.DesktopRegressionTests.paint_widgets
    mouse_event = test_desktop.DesktopRegressionTests.mouse_event

    def begin_resize(self, name='sports_1'):
        self.window.edit_mode = True
        self.paint_widgets()
        point = QPointF(self.window.widget_resize_hitboxes[name].center())
        self.window.central_widget_mouse_press(self.mouse_event(QEvent.Type.MouseButtonPress, point))
        self.assertEqual(self.window.drag_data['mode'], 'resize')
        return point

    def move(self, point):
        self.window.central_widget_mouse_move(self.mouse_event(QEvent.Type.MouseMove, point))

    def release(self, point):
        self.window.central_widget_mouse_release(self.mouse_event(QEvent.Type.MouseButtonRelease, point))

    def test_horizontal_and_vertical_shrink_and_growth_are_symmetric(self):
        start = QRect(100, 100, 200, 100)
        for delta in (QPointF(40, 0), QPointF(0, 40)):
            bigger, increase = resize_widget_rect(start, delta, QRect(0, 0, 1000, 1000), [])
            smaller, decrease = resize_widget_rect(start, -delta, QRect(0, 0, 1000, 1000), [])
            self.assertGreater(bigger.width(), start.width())
            self.assertLess(smaller.width(), start.width())
            self.assertAlmostEqual(increase - 1, 1 - decrease)

    def test_preview_follows_small_pointer_steps_without_repacking_or_saving(self):
        start = self.begin_resize()
        initial = QRect(self.window.get_widget_bbox('sports_1'))
        with patch.object(self.window, 'measure_widget_bbox', wraps=self.window.measure_widget_bbox) as measure:
            previous = initial.width()
            for pixels in range(1, 21):
                self.move(start + QPointF(pixels, 0))
                rect = self.window.get_widget_bbox('sports_1')
                self.assertEqual(rect.topLeft(), initial.topLeft())
                self.assertLessEqual(abs(rect.width() - previous), 1)
                previous = rect.width()
                self.paint_widgets()
            measure.assert_not_called()
        self.assertEqual(self.window.config['widget_settings']['sports_1']['font_scale'], 1.0)
        self.assertEqual(len(self.window.undo_stack), 1)
        self.release(start + QPointF(20, 0))
        self.assertGreater(self.window.config['widget_settings']['sports_1']['font_scale'], 1.0)

    def test_boundary_keeps_neighbor_and_corner_still_through_release(self):
        self.window.config['widget_positions']['time_2'].update(page='default', x=0.4, y=0.2)
        self.window.widget_manager.widgets['time_2'].text = '12:34'
        start = self.begin_resize()
        original = {name: QRect(rect) for name, rect in self.window.get_widget_layout_rects()[1].items()}
        self.move(start + QPointF(1000, 1000))
        preview = {name: QRect(rect) for name, rect in self.window.get_widget_layout_rects()[1].items()}
        self.assertEqual(preview['sports_1'].topLeft(), original['sports_1'].topLeft())
        self.assertEqual(preview['time_2'], original['time_2'])
        self.assertFalse(preview['sports_1'].intersects(preview['time_2']))
        self.release(start + QPointF(1000, 1000))
        final = self.window.get_widget_layout_rects()[1]
        self.assertEqual(final['time_2'], original['time_2'])
        self.assertEqual(final['sports_1'], preview['sports_1'])

    def test_release_position_is_used_and_undo_restores_position_and_size(self):
        start = self.begin_resize()
        original = copy.deepcopy(self.window.config['widget_positions'])
        self.release(start + QPointF(-20, 0))
        self.assertLess(self.window.get_widget_resize_value('sports_1'), 1.0)
        self.window.undo_layout_change()
        self.assertEqual(self.window.config['widget_positions'], original)
        self.assertEqual(self.window.get_widget_resize_value('sports_1'), 1.0)
        self.window.redo_layout_change()
        self.assertLess(self.window.get_widget_resize_value('sports_1'), 1.0)

    def test_click_without_movement_leaves_config_and_history_alone(self):
        start = self.begin_resize()
        before = copy.deepcopy(self.window.config)
        with patch.object(self.window, 'save_config') as save:
            self.release(start)
            save.assert_not_called()
        self.assertEqual(self.window.config, before)
        self.assertEqual(self.window.undo_stack, [])

    def test_photo_resize_never_refreshes_or_reselects_the_image(self):
        name = self.window.add_widget_by_type('photomemories')
        widget = self.window.widget_manager.widgets[name]
        widget.current_photo_path = 'chosen-photo.png'
        with patch.object(widget, '_update_text') as refresh:
            self.window.set_widget_resize_value(name, 0.6)
            refresh.assert_not_called()
        self.assertEqual(widget.current_photo_path, 'chosen-photo.png')

    def test_ticker_only_responds_to_vertical_resize(self):
        start = QRect(0, 100, 960, 30)
        rect, ratio = resize_widget_rect(start, QPointF(200, 0), QRect(0, 0, 960, 640), [], ticker=True)
        self.assertEqual(rect, start)
        rect, ratio = resize_widget_rect(start, QPointF(0, -10), QRect(0, 0, 960, 640), [], ticker=True)
        self.assertEqual(rect.width(), start.width())
        self.assertLess(rect.height(), start.height())

    def test_crowded_layout_does_not_expand_neighbors_on_release_or_reload(self):
        names = ['sports_1'] + [self.window.add_widget_by_type('quotes') for _ in range(4)]
        for name in names:
            self.window.widget_manager.widgets[name].text = 'Long content ' * 10 + '\n' + '\n'.join(['Details'] * 8)
            self.window.config['widget_positions'][name].update(x=0.1, y=0.1)
        start = self.begin_resize('sports_1')
        original = {name: QRect(rect) for name, rect in self.window.get_widget_layout_rects()[1].items()}
        raw = self.window.drag_data['resize_raw']['sports_1']
        self.assertLess(original['sports_1'].width(), raw.width())
        self.move(start + QPointF(-20, -20))
        self.release(start + QPointF(-20, -20))
        final = self.window.get_widget_layout_rects()[1]
        for name in names[1:]:
            self.assertEqual(final[name], original[name])
        self.window.config = self.window.normalized_config(self.window.config)
        self.window._arranged_layout_key = None
        self.assertEqual(final, self.window.get_widget_layout_rects()[1])

    def test_cancel_restores_history_and_does_not_leave_preview_active(self):
        self.window.redo_stack = [{'example': True}]
        start = self.begin_resize()
        original = copy.deepcopy(self.window.config)
        self.move(start + QPointF(50, 30))
        self.assertEqual(len(self.window.undo_stack), 1)
        self.assertTrue(self.window.cancel_widget_resize())
        self.assertEqual(self.window.config, original)
        self.assertEqual(self.window.undo_stack, [])
        self.assertEqual(self.window.redo_stack, [{'example': True}])
        self.assertIsNone(self.window.drag_data['widget'])
