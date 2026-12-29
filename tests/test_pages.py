"""Page lifecycle, saved settings, and scheduled page boundaries."""
import copy
import types
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import pytz
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QMessageBox
from Main import MagicMirrorApp
from config_store import ConfigStore
import test_desktop

SAVE_CONFIG = MagicMirrorApp.save_config


class PageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):test_desktop.DesktopRegressionTests.setUpClass.__func__(cls)
    settings_dialog=test_desktop.DesktopRegressionTests.settings_dialog

    def setUp(self):
        test_desktop.DesktopRegressionTests.setUp(self)
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=ConfigStore(Path(self.temp.name)/'config.json',self.window.normalized_config)
        patcher=patch.object(self.window,'config_store',return_value=self.store);patcher.start();self.addCleanup(patcher.stop)
        self.window.save_config=types.MethodType(SAVE_CONFIG,self.window)
        self.window.save_config()

    def test_page_changes_remain_connected_after_saving(self):
        dialog=self.settings_dialog()
        with patch('Main.QInputDialog.getText',return_value=('Travel',True)):dialog.add_page()
        self.assertIs(dialog.config,self.window.config)
        dialog.active_page_combo.setCurrentText('other')
        self.assertEqual(self.window.config['active_page'],'other')
        self.window.save_config()
        self.assertEqual(self.store.read(self.store.path)['active_page'],'other')
        page_combo=dialog.widget_settings_area.findChild(QComboBox,'layout_page_combo')
        self.assertGreaterEqual(page_combo.findText('Travel'),0)
        self.assertFalse(dialog.active_page_combo.isEditable())
        self.assertFalse(page_combo.isEditable())

    def test_new_widgets_and_builtin_template_belong_to_active_page(self):
        self.window.config['active_page']='other'
        original=copy.deepcopy(self.window.config['widget_positions'])
        name=self.window.add_widget_by_type('date')
        self.assertEqual(self.window.get_widget_layout(name)['page'],'other')
        self.window.config['active_page']='default'
        self.window.apply_template('Minimal Clock')
        on_default=[name for name in self.window.config['widget_positions'] if self.window.get_widget_layout(name)['page']=='default']
        self.assertTrue(any(name.startswith('time_') for name in on_default))
        self.assertTrue(any(name.startswith('date_') for name in on_default))
        # Saving may add a display area, but must not change the other page's preferences.
        current=self.window.get_widget_layout('time_2')
        self.assertEqual({key:current[key] for key in original['time_2']},original['time_2'])

    def test_removing_page_cannot_be_undone_by_stale_editor_or_schedule(self):
        self.window.config['scene_schedule_enabled']=True
        self.window.config['scene_schedule']=[{'name':'Other','enabled':True,'page':'other','days':[],'start_time':'00:00','end_time':'23:59'}]
        dialog=self.settings_dialog()
        for index in range(dialog.widget_list.count()):
            if dialog.widget_list.item(index).data(Qt.ItemDataRole.UserRole)=='time_2':dialog.widget_list.setCurrentRow(index);break
        dialog.refresh_page_manager(select_page='other')
        with patch('Main.QMessageBox.question',return_value=QMessageBox.StandardButton.Yes):dialog.remove_selected_page()
        dialog.save_current_widget_ui_to_config()
        self.window.apply_scene_schedule()
        self.assertNotIn('other',self.window.get_layout_pages())
        self.assertEqual(self.window.get_widget_layout('time_2')['page'],'default')
        self.assertFalse(self.window.config['scene_schedule'][0]['enabled'])
        self.assertEqual(set(self.window.widget_manager.widgets),{'time_2','sports_1'})

    def test_group_move_is_not_reverted_by_widget_editor(self):
        self.window.get_widget_layout('sports_1')['group']='Pair'
        self.window.get_widget_layout('time_2')['group']='Pair'
        self.window.config['active_page']='other'
        dialog=self.settings_dialog();dialog.group_list.setCurrentRow(0)
        dialog.move_selected_group_to_active_page();dialog.save_current_widget_ui_to_config()
        self.assertTrue(all(layout['page']=='other' for layout in self.window.config['widget_positions'].values()))

    def test_discard_restores_pages_and_saved_assignments(self):
        before=copy.deepcopy(self.window.config)
        dialog=self.settings_dialog()
        with patch('Main.QInputDialog.getText',return_value=('Temporary',True)):dialog.add_page()
        dialog.widget_settings_area.findChild(QComboBox,'layout_page_combo').setCurrentText('Temporary')
        dialog.reject()
        self.assertEqual(self.window.config['layout_pages'],before['layout_pages'])
        self.assertEqual(self.window.config['widget_positions'],before['widget_positions'])
        self.assertEqual(self.store.read(self.store.path)['layout_pages'],before['layout_pages'])
        self.assertEqual(self.store.read(self.store.path)['widget_positions'],before['widget_positions'])

    def test_overnight_schedule_uses_start_day_and_exclusive_end(self):
        self.window.config.update(scene_schedule_enabled=True,scene_schedule=[{'name':'Friday night','enabled':True,'page':'other','days':['Fri'],'start_time':'22:00','end_time':'06:00'}])
        self.assertIsNotNone(self.window.get_matching_scene_rule(datetime(2026,10,23,23)))
        self.assertIsNotNone(self.window.get_matching_scene_rule(datetime(2026,10,24,1)))
        self.assertIsNone(self.window.get_matching_scene_rule(datetime(2026,10,23,1)))
        self.assertIsNone(self.window.get_matching_scene_rule(datetime(2026,10,24,6)))

    def test_adjacent_schedules_switch_at_exact_boundary(self):
        self.window.config.update(scene_schedule_enabled=True,scene_schedule=[
            {'name':'Morning','enabled':True,'page':'default','days':[],'start_time':'06:00','end_time':'09:00'},
            {'name':'Work','enabled':True,'page':'other','days':[],'start_time':'09:00','end_time':'17:00'}])
        self.assertEqual(self.window.get_matching_scene_rule(datetime(2026,10,22,9))['name'],'Work')
        self.window.config['scene_schedule'][1]['page']='missing'
        self.assertIsNone(self.window.get_matching_scene_rule(datetime(2026,10,22,10)))

    def test_schedule_uses_application_timezone(self):
        self.window.config.update(timezone='US/Central',scene_schedule_enabled=True,scene_schedule=[{'name':'Early','enabled':True,'page':'other','days':['Thu'],'start_time':'05:00','end_time':'06:00'}])
        self.assertIsNotNone(self.window.get_matching_scene_rule(datetime(2026,10,22,10,30,tzinfo=pytz.utc)))

    def test_page_normalization_and_empty_schedule(self):
        config=MagicMirrorApp.normalized_config({'layout_pages':['default',' other ','other'],'active_page':'missing','widget_positions':{'time_1':{'page':' other '}},'widget_settings':{},'scene_schedule':[]})
        self.assertEqual(config['layout_pages'],['default','other'])
        self.assertEqual(config['widget_positions']['time_1']['page'],'other')
        self.assertEqual(config['active_page'],'default')
        self.assertEqual(config['scene_schedule'],[])

    def test_widget_visibility_follows_overnight_schedule_and_page(self):
        layout=self.window.get_widget_layout('sports_1')
        layout['visibility_rules']={'enabled':True,'days':['Fri'],'start_time':'22:00','end_time':'06:00'}
        self.assertTrue(self.window.widget_is_visible('sports_1',datetime(2026,10,24,1)))
        self.assertFalse(self.window.widget_is_visible('sports_1',datetime(2026,10,24,6)))
        self.window.config['active_page']='other'
        self.assertFalse(self.window.widget_is_visible('sports_1',datetime(2026,10,24,1)))
