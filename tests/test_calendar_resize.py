"""Month calendar height is independent of width and never stretches its text."""
import copy
import unittest
from unittest.mock import patch
from PySide6.QtCore import QPointF, QRect, QSize, QEvent, Qt
from PySide6.QtWidgets import QSpinBox
import test_desktop
import test_resize
from widget_layout import resize_calendar_rect


class CalendarResizeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):test_resize.ResizeInteractionTests.setUpClass.__func__(cls)
    paint_widgets=test_desktop.DesktopRegressionTests.paint_widgets
    mouse_event=test_desktop.DesktopRegressionTests.mouse_event
    begin_resize=test_resize.ResizeInteractionTests.begin_resize
    move=test_resize.ResizeInteractionTests.move
    release=test_resize.ResizeInteractionTests.release

    def setUp(self):
        test_desktop.DesktopRegressionTests.setUp(self)
        for layout in self.window.config['widget_positions'].values():layout['page']='other'
        self.name=self.window.add_widget_by_type('ical')
        self.window.config['widget_settings'][self.name].update(style='Month Calendar',font_scale=1)
        self.window.widget_manager.widgets[self.name].month_calendar_data={
            'year':2026,'month':10,'month_name':'October 2026',
            'events':{'2026-10-22':[{'text':f'Event {index}'} for index in range(10)]}}
        widget=self.window.widget_manager.widgets[self.name]
        widget._cache_identity=widget.cache_identity()
        self.window.store_displayed_layout({self.name:QRect(50,70,500,260)})

    def test_vertical_drag_keeps_width_font_and_origin_and_persists_height(self):
        before=self.window.get_widget_bbox(self.name)
        initial_config=copy.deepcopy(self.window.config)
        start=self.begin_resize(self.name)
        self.move(start+QPointF(0,100))
        preview=QRect(self.window.get_widget_bbox(self.name))
        self.assertEqual(preview.width(),before.width())
        self.assertEqual(preview.height(),before.height()+100)
        self.assertEqual(preview.topLeft(),before.topLeft())
        self.paint_widgets()
        self.release(start+QPointF(0,100))
        self.assertEqual(self.window.get_widget_bbox(self.name),preview)
        self.assertEqual(self.window.config['widget_settings'][self.name]['font_scale'],1)
        self.window.config=self.window.normalized_config(self.window.config)
        self.window._arranged_layout_key=None
        self.assertEqual(self.window.get_widget_bbox(self.name),preview)
        self.window.undo_layout_change()
        self.assertEqual(self.window.get_widget_bbox(self.name),before)

    def test_horizontal_drag_keeps_height(self):
        before=self.window.get_widget_bbox(self.name)
        start=self.begin_resize(self.name)
        self.move(start+QPointF(80,0));self.release(start+QPointF(80,0))
        after=self.window.get_widget_bbox(self.name)
        self.assertEqual(after.height(),before.height())
        self.assertEqual(after.width(),before.width()+80)

    def test_taller_grid_adds_row_space_without_stretching_font(self):
        data=self.window.widget_manager.widgets[self.name].month_calendar_data
        short=self.window.get_ical_month_layout(self.name,data,QSize(500,260))
        tall=self.window.get_ical_month_layout(self.name,data,QSize(500,460))
        self.assertEqual(short['cell_w'],tall['cell_w'])
        self.assertEqual(short['body_font'].pointSizeF(),tall['body_font'].pointSizeF())
        self.assertEqual(short['title_font'].pointSizeF(),tall['title_font'].pointSizeF())
        self.assertEqual(sum(tall['row_heights'])-sum(short['row_heights']),200)
        self.assertEqual(tall['outer_h'],460)
        transforms=[]
        draw=self.window.draw_ical_month_widget
        def record(painter,*args,**kwargs):
            transforms.append((painter.transform().m11(),painter.transform().m22()))
            return draw(painter,*args,**kwargs)
        with patch.object(self.window,'draw_ical_month_widget',side_effect=record):self.paint_widgets()
        self.assertEqual(transforms,[(1.0,1.0)])

    def test_glass_frame_preserves_text_scale_and_fits_a_six_week_month(self):
        self.window.config['liquid_glass'] = True
        data = self.window.widget_manager.widgets[self.name].month_calendar_data
        data.update(month=8, events={'2026-08-03': ['Weekly check-in'] * 8})
        frame = QSize(1178, 584)
        initial = self.window.get_ical_month_layout(self.name, data, frame)
        self.window.config['widget_settings'][self.name]['font_scale'] = 1.65
        scaled = self.window.get_ical_month_layout(self.name, data, frame)
        tall = self.window.get_ical_month_layout(self.name, data, QSize(1178, 760))
        self.assertAlmostEqual(scaled['body_font'].pointSizeF(), initial['body_font'].pointSizeF() * 1.65)
        self.assertEqual(scaled['body_font'], tall['body_font'])
        self.assertEqual(len(scaled['row_heights']), 6)
        self.assertEqual(scaled['outer_h'], frame.height())
        self.assertGreaterEqual(min(scaled['row_heights']), scaled['body_metrics'].height() * 2 + 10)

    def test_neighbor_and_screen_edge_limit_growth_without_squashing_width(self):
        start=QRect(50,50,400,200)
        obstacle=QRect(50,350,400,100)
        result,blocked=resize_calendar_rect(start,QPointF(0,500),QRect(0,0,960,640),[obstacle])
        self.assertTrue(blocked);self.assertEqual(result.width(),400)
        self.assertLessEqual(result.y()+result.height()+6,obstacle.y())
        result,blocked=resize_calendar_rect(start,QPointF(0,900),QRect(0,0,960,640),[])
        self.assertTrue(blocked);self.assertEqual(result.width(),400)
        self.assertLessEqual(result.y()+result.height(),640)

    def test_explicit_height_setting_and_cancel(self):
        before=self.window.get_widget_bbox(self.name)
        self.window.set_calendar_height(self.name,60)
        after=self.window.get_widget_bbox(self.name)
        self.assertEqual(after.width(),before.width())
        self.assertAlmostEqual(after.height(),self.window.central_widget.height()*.6,delta=1)
        start=self.begin_resize(self.name);self.move(start+QPointF(0,20))
        self.window.cancel_widget_resize()
        self.assertEqual(self.window.get_widget_bbox(self.name),after)

    def test_settings_height_control_changes_the_display(self):
        dialog=test_desktop.DesktopRegressionTests.settings_dialog(self)
        for index in range(dialog.widget_list.count()):
            item=dialog.widget_list.item(index)
            if item.data(Qt.ItemDataRole.UserRole)==self.name:
                dialog.widget_list.setCurrentItem(item);break
        control=dialog.widget_settings_area.findChild(QSpinBox,'calendar_height_percent')
        self.assertIsNotNone(control);self.assertTrue(control.isEnabled())
        before=self.window.get_widget_bbox(self.name)
        control.setValue(60)
        self.assertEqual(self.window.get_widget_bbox(self.name).width(),before.width())
        self.assertAlmostEqual(self.window.get_widget_bbox(self.name).height(),384,delta=1)
