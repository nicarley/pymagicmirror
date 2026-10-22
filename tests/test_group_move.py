"""Regression checks for moving selections without changing their arrangement."""
import copy
import json
import shutil
import subprocess
import unittest

from PySide6.QtCore import QEvent, QPointF, QRect, Qt
from PySide6.QtGui import QMouseEvent

import test_desktop
from widget_layout import guided_group_move


class GroupGeometryTests(unittest.TestCase):
    def test_screen_edge_constrains_every_member_by_the_same_amount(self):
        starts = {'a': QRect(20, 40, 40, 30), 'b': QRect(170, 120, 80, 50)}
        result, _, blocked = guided_group_move(starts, QPointF(1000, 1000), QRect(0, 0, 400, 300), [], snap=False)
        self.assertFalse(blocked)
        self.assertEqual(result['b'].right(), 399)
        self.assertEqual(result['b'].bottom(), 299)
        self.assertEqual(result['a'].topLeft()-starts['a'].topLeft(), result['b'].topLeft()-starts['b'].topLeft())
        self.assertEqual(result['a'].size(), starts['a'].size())

    def test_obstacle_between_members_is_allowed_but_contact_blocks_group(self):
        starts = {'a': QRect(20, 20, 40, 30), 'b': QRect(170, 20, 40, 30)}
        obstacle = QRect(90, 80, 40, 30)
        result, _, blocked = guided_group_move(starts, QPointF(0, 60), QRect(0, 0, 400, 300), [obstacle], snap=False)
        self.assertFalse(blocked)
        _, _, blocked = guided_group_move(starts, QPointF(40, 60), QRect(0, 0, 400, 300), [obstacle], snap=False)
        self.assertTrue(blocked)
        self.assertEqual(starts['a'], QRect(20, 20, 40, 30))

    def test_ticker_in_selection_keeps_every_member_on_the_same_horizontal_axis(self):
        starts = {'ticker': QRect(0, 10, 400, 30), 'clock': QRect(100, 100, 40, 30)}
        result, _, blocked = guided_group_move(starts, QPointF(70, 40), QRect(0, 0, 400, 300), [], snap=False)
        self.assertFalse(blocked)
        self.assertEqual(result['ticker'].x(), 0)
        self.assertEqual(result['clock'].x(), 100)
        self.assertEqual(result['clock'].y(), 140)


class DesktopGroupMoveTests(unittest.TestCase):
    setUpClass = classmethod(test_desktop.DesktopRegressionTests.setUpClass.__func__)
    setUp = test_desktop.DesktopRegressionTests.setUp
    paint_widgets = test_desktop.DesktopRegressionTests.paint_widgets
    mouse_event = test_desktop.DesktopRegressionTests.mouse_event

    def prepare_group(self):
        self.window.edit_mode = True
        self.window.config['widget_positions']['time_2'].update(page='default', anchor='center', x=.6, y=.55)
        self.window.widget_manager.widgets['time_2'].text = '12:34'
        self.paint_widgets()
        for name in ('sports_1', 'time_2'):
            point = QPointF(self.window.get_widget_bbox(name).topLeft()) + QPointF(8, 12)
            event = QMouseEvent(QEvent.Type.MouseButtonPress, point, point, Qt.MouseButton.LeftButton,
                                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier)
            self.window.central_widget_mouse_press(event)
        self.assertEqual(self.window.selected_widgets, {'sports_1', 'time_2'})
        return QPointF(self.window.get_widget_bbox('sports_1').topLeft()) + QPointF(8, 12)

    def test_drag_keeps_offsets_and_anchors_and_undo_redo_restores_whole_selection(self):
        start = self.prepare_group()
        before = copy.deepcopy(self.window.config['widget_positions'])
        rects = {name: QRect(rect) for name, rect in self.window.get_widget_layout_rects()[1].items()}
        self.window.central_widget_mouse_press(self.mouse_event(QEvent.Type.MouseButtonPress, start))
        end = start + QPointF(40, 30)
        self.window.central_widget_mouse_move(self.mouse_event(QEvent.Type.MouseMove, end))
        self.assertEqual(self.window.config['widget_positions'], before)
        self.window.central_widget_mouse_release(self.mouse_event(QEvent.Type.MouseButtonRelease, end))
        after = copy.deepcopy(self.window.config['widget_positions'])
        moved = self.window.get_widget_layout_rects()[1]
        deltas = [moved[name].topLeft()-rect.topLeft() for name, rect in rects.items()]
        self.assertEqual(deltas[0], deltas[1])
        self.assertFalse(deltas[0].isNull())
        self.assertEqual(moved['time_2'].size(), rects['time_2'].size())
        self.assertEqual(after['time_2']['anchor'], 'center')
        self.assertEqual(len(self.window.undo_stack), 1)
        self.window.undo_layout_change()
        self.assertEqual(self.window.config['widget_positions'], before)
        self.window.redo_layout_change()
        self.assertEqual(self.window.config['widget_positions'], after)
        self.window._arranged_layout_key = None
        self.assertEqual(self.window.get_widget_layout_rects()[1], moved)

    def test_cancel_restores_every_member_and_preserves_redo(self):
        start = self.prepare_group()
        before = copy.deepcopy(self.window.config)
        self.window.redo_stack = [{'previous': True}]
        self.window.central_widget_mouse_press(self.mouse_event(QEvent.Type.MouseButtonPress, start))
        self.window.central_widget_mouse_move(self.mouse_event(QEvent.Type.MouseMove, start+QPointF(30, 25)))
        self.assertTrue(self.window.cancel_layout_gesture())
        self.assertEqual(self.window.config, before)
        self.assertEqual(self.window.undo_stack, [])
        self.assertEqual(self.window.redo_stack, [{'previous': True}])

    def test_locked_and_hidden_widgets_are_not_moved_with_stale_selection(self):
        start = self.prepare_group()
        self.window.config['widget_positions']['time_2']['locked'] = True
        before = QRect(self.window.get_widget_bbox('time_2'))
        self.window.selected_widgets.add('removed_widget')
        self.window.central_widget_mouse_press(self.mouse_event(QEvent.Type.MouseButtonPress, start))
        self.assertEqual(self.window.selected_widgets, {'sports_1'})
        self.window.central_widget_mouse_release(self.mouse_event(QEvent.Type.MouseButtonRelease, start+QPointF(20, 20)))
        self.assertEqual(self.window.get_widget_bbox('time_2'), before)
        self.window.config['widget_positions']['time_2'].update(locked=False, page='other')
        self.window.select_visible_widgets()
        self.assertEqual(self.window.selected_widgets, {'sports_1'})
        self.window.select_visible_widgets(clear=True)
        self.assertFalse(self.window.selected_widgets)

    def test_group_click_without_moving_does_not_save_or_add_history(self):
        start = self.prepare_group()
        self.window.save_config.reset_mock()
        self.window.central_widget_mouse_press(self.mouse_event(QEvent.Type.MouseButtonPress, start))
        self.window.central_widget_mouse_release(self.mouse_event(QEvent.Type.MouseButtonRelease, start))
        self.assertEqual(self.window.selected_widgets, {'sports_1', 'time_2'})
        self.assertEqual(self.window.undo_stack, [])
        self.window.save_config.assert_not_called()

    def test_named_group_moves_from_one_member_but_resize_stays_individual(self):
        start = self.prepare_group()
        for name in ('sports_1', 'time_2'):
            self.window.config['widget_positions'][name]['group'] = 'Morning'
        self.window.selected_widgets.clear()
        before = QRect(self.window.get_widget_bbox('time_2'))
        self.window.central_widget_mouse_press(self.mouse_event(QEvent.Type.MouseButtonPress, start))
        self.assertEqual(self.window.selected_widgets, {'sports_1', 'time_2'})
        self.window.central_widget_mouse_release(self.mouse_event(QEvent.Type.MouseButtonRelease, start+QPointF(25, 20)))
        self.assertNotEqual(self.window.get_widget_bbox('time_2'), before)
        self.paint_widgets()
        handle = QPointF(self.window.widget_resize_hitboxes['sports_1'].center())
        self.window.central_widget_mouse_press(self.mouse_event(QEvent.Type.MouseButtonPress, handle))
        self.assertEqual(self.window.selected_widgets, {'sports_1'})
        self.assertEqual(self.window.drag_data['mode'], 'resize')
        self.window.cancel_widget_resize()

    @unittest.skipUnless(shutil.which('node'), 'Node is required for web save checks')
    def test_web_group_save_matches_desktop_positions_with_mixed_anchors(self):
        import test_web_ui
        test_web_ui.WebUiTests.setUpClass()
        self.prepare_group()
        before = {name: QRect(rect) for name, rect in self.window.get_widget_layout_rects()[1].items()}
        script = test_web_ui.DOM + test_web_ui.WebUiTests.script.split('img.onload=', 1)[0]
        interaction = f"""
            state={{}};config={json.dumps(self.window.config)};
            meta={{widget_bounds:{json.dumps(self.window.preview_widget_bounds)}}};
            selectedNames=new Set(['sports_1','time_2']);
            const result=movePreviewSelection(movableSelection('sports_1'),.04,.05);
            assert.equal(result.blocked,false);
            process.stdout.write(JSON.stringify({{config,rects:previewRects}}));
        """
        output = subprocess.run([shutil.which('node'), '-'], input=script+interaction,
                                capture_output=True, text=True, encoding='utf-8', timeout=15)
        self.assertEqual(output.returncode, 0, output.stderr)
        result = json.loads(output.stdout)
        self.window.config.clear()
        self.window.config.update(self.window.normalized_config(result['config']))
        actual = self.window.get_widget_layout_rects()[1]
        for name, rect in actual.items():
            expected = result['rects'][name]
            for value, key, extent in ((rect.x(),'x',960),(rect.y(),'y',640),(rect.width(),'width',960),(rect.height(),'height',640)):
                self.assertAlmostEqual(value, expected[key]*extent, delta=1.01, msg=f'{name} {key}')
            self.assertEqual(rect.size(), before[name].size())
        self.assertEqual(actual['sports_1'].topLeft()-before['sports_1'].topLeft(),
                         actual['time_2'].topLeft()-before['time_2'].topLeft())
