"""Interaction and outage regressions for the usability improvements."""
import copy
import json
import shutil
import subprocess
import unittest
from datetime import datetime
from unittest.mock import Mock, patch

import pytz
from PySide6.QtCore import QPointF, QRect, Qt, QEvent
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QComboBox, QPushButton, QLabel

import test_desktop
from Main import MagicMirrorApp, SettingsDialog
from widget_manager import BaseWidget, ICalWidget, preview_calendar, widget_timezone_name
from widget_layout import guided_move, arrange_selection
from web_server import _redact_config, _restore_redacted_values


class FeedRetentionTests(unittest.TestCase):
    def subject(self):
        return BaseWidget({'timezone': 'US/Central', 'widget_settings': {'rss_1': {}}}, 'rss_1')

    def test_failed_refresh_keeps_last_good_content_and_recovers(self):
        widget = self.subject()
        widget.mark_updated()
        widget.set_text('Useful headlines', None)
        stamp = widget.last_updated
        widget.set_error('network', None, 'RSS unavailable')
        self.assertIn('Useful headlines', widget.text)
        self.assertIn('Offline', widget.text)
        self.assertIn('Updated', widget.text)
        self.assertEqual(widget.last_updated, stamp)
        widget.set_error('network', None, 'RSS unavailable')
        self.assertEqual(widget.text.count('Offline'), 1)
        widget.mark_updated()
        widget.set_text('Fresh headlines', None)
        self.assertEqual(widget.text, 'Fresh headlines')
        self.assertFalse(widget.showing_cached)

    def test_initial_failure_and_configuration_error_do_not_claim_cached_data(self):
        widget = self.subject()
        widget.set_error('network', None, 'No connection')
        self.assertIsNone(widget.last_good_text)
        self.assertNotIn('Offline', widget.text)
        widget.mark_updated()
        widget.set_text('Previous calendar', None)
        widget.set_error('no urls', None, 'Add a calendar')
        self.assertNotIn('Previous calendar', widget.text)
        self.assertFalse(widget.showing_cached)

    def test_manual_refresh_never_adds_a_timer_or_duplicate_worker(self):
        widget = self.subject()
        widget._update_text_worker = Mock()
        app = Mock()
        executor = app._widget_executor
        self.assertTrue(widget.refresh_now(app))
        self.assertFalse(widget.refresh_now(app))
        executor.submit.assert_called_once()
        app.after.assert_not_called()
        executor.submit.call_args.args[0]()
        self.assertFalse(widget.refresh_in_progress)
        widget._update_text_worker.assert_called_once_with(app)

    def test_changed_source_clears_retained_content_but_resizing_does_not(self):
        widget = self.subject()
        widget.mark_updated()
        widget.set_text('Previous feed', None)
        widget._update_text_worker = lambda app: widget.set_error('network', None, 'Unavailable')
        app = Mock()
        app._widget_executor.submit.side_effect = lambda callback: callback()
        widget.config['widget_settings']['rss_1']['font_scale'] = 1.4
        widget.refresh_now(app)
        self.assertIn('Previous feed', widget.text)
        widget.config['widget_settings']['rss_1']['urls'] = ['https://different.example.test/feed']
        widget.refresh_now(app)
        self.assertNotIn('Previous feed', widget.text)
        self.assertFalse(widget.showing_cached)

    def test_month_calendar_retains_data_after_failed_feed(self):
        widget = ICalWidget({'timezone':'US/Central','widget_settings':{'ical_1':{'style':'Month Calendar','feeds':[{'url':'https://example.test/calendar'}]}}}, 'ical_1')
        with patch('widget_manager.fetch_ical_events', return_value=([], False)):
            widget._update_text_worker(None)
        previous = copy.deepcopy(widget.month_calendar_data)
        with patch('widget_manager.fetch_ical_events', return_value=([], True)):
            widget._update_text_worker(None)
        self.assertEqual(widget.month_calendar_data, previous)
        self.assertTrue(widget.showing_cached)

    def test_timezone_default_and_override_and_preview_do_not_modify_config(self):
        config = {'timezone':'Pacific/Auckland','widget_settings':{'ical_1':{'timezone':'','feeds':[{'url':'https://example.test/calendar'}]}}}
        original = copy.deepcopy(config)
        self.assertEqual(widget_timezone_name(config,'ical_1'), 'Pacific/Auckland')
        with patch('widget_manager.fetch_ical_events', return_value=([], False)) as fetch:
            result = preview_calendar(config,'ical_1')
        self.assertEqual(result['timezone'],'Pacific/Auckland')
        self.assertEqual(config, original)
        self.assertEqual(str(fetch.call_args.args[3]),'Pacific/Auckland')
        config['widget_settings']['ical_1']['timezone']='UTC'
        self.assertEqual(widget_timezone_name(config,'ical_1'),'UTC')

    def test_private_calendar_identity_survives_removal_and_reordering(self):
        config = {'widget_settings':{'ical_1':{'feeds':[{'name':'A','url':'secret-a'}, {'name':'B','url':'secret-b'}]},'dailyagenda_1':{'urls':['secret-c','secret-d']}}}
        safe = _redact_config(config)
        safe['widget_settings']['ical_1']['feeds'].pop(0)
        safe['widget_settings']['dailyagenda_1']['urls']=[{'url':'__CONFIGURED__','_source_index':1}]
        restored = _restore_redacted_values(safe,config)
        self.assertEqual(restored['widget_settings']['ical_1']['feeds'],[{'name':'B','url':'secret-b'}])
        self.assertEqual(restored['widget_settings']['dailyagenda_1']['urls'],['secret-d'])
        safe['widget_settings']['dailyagenda_1']['urls'][0]['_source_index']=99
        with self.assertRaises(ValueError):
            _restore_redacted_values(safe,config)

    def test_normalization_preserves_zero_positions_and_explicit_timezone(self):
        config = MagicMirrorApp.normalized_config({'timezone':'Pacific/Auckland','widget_positions':{'ical_1':{'x':0,'y':0}},'widget_settings':{'ical_1':{'timezone':'UTC'}}})
        self.assertEqual(config['widget_positions']['ical_1']['x'],0)
        self.assertEqual(config['widget_positions']['ical_1']['y'],0)
        self.assertEqual(config['widget_settings']['ical_1']['timezone'],'UTC')
        with self.assertRaises(ValueError):
            MagicMirrorApp.normalized_config({'timezone':'not-a-zone'})


class LayoutToolsTests(unittest.TestCase):
    def test_guides_align_widget_edges_and_collision_is_reported(self):
        rect, guides, blocked = guided_move(QRect(20,20,50,50), QPointF(78,80), QRect(0,0,500,500), [QRect(100,200,50,50)])
        self.assertFalse(blocked)
        self.assertEqual(rect.x(),100)
        self.assertIn({'axis':'x','value':100},guides)
        _, _, blocked = guided_move(QRect(20,20,50,50), QPointF(80,180), QRect(0,0,500,500), [QRect(100,200,50,50)])
        self.assertTrue(blocked)

    def test_equal_spacing_accounts_for_width_and_rejects_obstacles(self):
        rects={'a':QRect(10,10,20,20),'b':QRect(60,10,40,20),'c':QRect(210,10,20,20)}
        result=arrange_selection(rects,list(rects),'space_x',QRect(0,0,500,500))
        self.assertEqual(result['b'].x(),100)
        self.assertEqual(result['b'].x()-result['a'].x()-result['a'].width(), result['c'].x()-result['b'].x()-result['b'].width())
        rects['obstacle']=QRect(100,10,20,20)
        with self.assertRaises(ValueError):
            arrange_selection(rects,['a','b','c'],'space_x',QRect(0,0,500,500))
        self.assertEqual(rects['b'].x(),60)


class DesktopUsabilityTests(unittest.TestCase):
    setUpClass=classmethod(test_desktop.DesktopRegressionTests.setUpClass.__func__)
    setUp=test_desktop.DesktopRegressionTests.setUp
    paint_widgets=test_desktop.DesktopRegressionTests.paint_widgets
    mouse_event=test_desktop.DesktopRegressionTests.mouse_event
    settings_dialog=test_desktop.DesktopRegressionTests.settings_dialog

    def test_nudge_moves_one_pixel_and_undo_restores(self):
        self.window.edit_mode=True
        self.window.selected_widgets={'sports_1'}
        original=QRect(self.window.get_widget_bbox('sports_1'))
        self.window.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress,Qt.Key.Key_Right,Qt.KeyboardModifier.NoModifier))
        self.assertEqual(self.window.get_widget_bbox('sports_1').x(),original.x()+1)
        self.window.undo_layout_change()
        self.assertEqual(self.window.get_widget_bbox('sports_1'),original)

    def test_canceled_drag_does_not_save_or_change_history(self):
        self.window.edit_mode=True
        self.paint_widgets()
        initial=copy.deepcopy(self.window.config)
        start=QPointF(self.window.get_widget_bbox('sports_1').center())
        self.window.central_widget_mouse_press(self.mouse_event(QEvent.Type.MouseButtonPress,start))
        self.window.central_widget_mouse_move(self.mouse_event(QEvent.Type.MouseMove,start+QPointF(20,20)))
        self.assertTrue(self.window.cancel_layout_gesture())
        self.assertEqual(self.window.config,initial)
        self.assertEqual(self.window.undo_stack,[])

    def test_new_calendar_can_inherit_timezone_and_has_test_and_refresh_controls(self):
        name=self.window.add_widget_by_type('ical')
        dialog=self.settings_dialog()
        for index in range(dialog.widget_list.count()):
            item=dialog.widget_list.item(index)
            if item.data(Qt.ItemDataRole.UserRole)==name:
                dialog.widget_list.setCurrentItem(item)
                break
        timezone=dialog.widget_settings_area.findChild(QComboBox,'tz_combo')
        self.assertEqual(timezone.currentText(),'Use application timezone')
        buttons={b.text() for b in dialog.widget_settings_area.findChildren(QPushButton)}
        self.assertIn('Test calendar',buttons)
        self.assertIn('Refresh now',buttons)
        for button in dialog.widget_settings_area.findChildren(QPushButton):
            if button.text() in {'Refresh now','Test calendar'}:
                self.assertTrue(button.isVisibleTo(dialog.widget_settings_area))
        self.assertEqual(self.window.config['widget_settings'][name]['timezone'],'')
        dialog.show_calendar_preview(name,{'timezone':'US/Central','events':['Thu 10/22 · All day — Holiday'],'warning':''})
        self.assertIn('Holiday',dialog.widget_settings_area.findChild(QLabel,'calendar_preview_result').text())

    @unittest.skipUnless(shutil.which('node'), 'Node is required for web-to-desktop geometry checks')
    def test_remote_resize_matches_actual_saved_geometry_for_anchored_widgets(self):
        import test_web_ui
        test_web_ui.WebUiTests.setUpClass()
        script=test_web_ui.DOM+test_web_ui.WebUiTests.script.split('img.onload=',1)[0]
        for anchor in ('nw','center','se'):
            self.window.config['widget_positions']['sports_1'].update(x=.5,y=.5,anchor=anchor,fit_scale_x=1,fit_scale_y=1)
            self.paint_widgets()
            config=json.dumps(self.window.config)
            meta=json.dumps({'widget_bounds':self.window.preview_widget_bounds})
            interaction=f"""
              state={{}};config={config};meta={meta};
              const element=new Element();element.dataset.name='sports_1';
              startDrag({{button:0,currentTarget:element,clientX:300,clientY:150,pointerId:1,resize:true,preventDefault(){{}}}});
              updateDrag({{pointerId:1,clientX:330,clientY:170}});endDrag({{pointerId:1}});
              process.stdout.write(JSON.stringify({{config,rect:previewWidgetRect('sports_1')}}));
            """
            result=subprocess.run([shutil.which('node'),'-'],input=script+interaction,capture_output=True,text=True,encoding='utf-8',timeout=15)
            self.assertEqual(result.returncode,0,result.stderr)
            result=json.loads(result.stdout)
            self.window.config.clear()
            self.window.config.update(MagicMirrorApp.normalized_config(result['config']))
            actual=self.window.get_widget_bbox('sports_1')
            expected=result['rect']
            for value, key, extent in ((actual.x(),'x',960),(actual.y(),'y',640),(actual.width(),'width',960),(actual.height(),'height',640)):
                self.assertAlmostEqual(value,expected[key]*extent,delta=1.01,msg=f'{anchor} {key}')
