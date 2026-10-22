"""File backup workflows with isolated settings and no personal data."""
import copy
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError

from PySide6.QtWidgets import QMessageBox, QDialog, QPushButton
from config_store import ConfigStore
import test_desktop
import test_reliability
import web_server


class BackupFileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_desktop.DesktopRegressionTests.setUpClass.__func__(cls)

    settings_dialog = test_desktop.DesktopRegressionTests.settings_dialog
    request = test_reliability.WebCalendarIntegrationTests.request

    def setUp(self):
        test_desktop.DesktopRegressionTests.setUp(self)
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = ConfigStore(Path(self.temp.name) / 'config.json', self.window.normalized_config)
        patcher = patch.object(self.window, 'config_store', return_value=self.store)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.store.save(self.window.config)

    def test_native_file_buttons_round_trip_and_preserve_live_edits(self):
        self.window.config['FMP_API_KEY'] = 'test-key'
        self.window.config['widget_settings']['time_2']['urls'] = ['https://example.test/private.ics']
        dialog = self.settings_dialog()
        path = Path(self.temp.name) / 'chosen folder' / 'my backup.json'
        with patch('Main.QFileDialog.getSaveFileName', return_value=(str(path), '')), patch('Main.QMessageBox.information'):
            dialog.findChild(QPushButton, 'create_backup_file').click()
        saved = json.loads(path.read_text())
        self.assertEqual(saved['FMP_API_KEY'], 'test-key')
        self.assertEqual(saved['widget_settings']['time_2']['urls'], ['https://example.test/private.ics'])
        self.window.config['background_opacity'] = .73
        with patch('Main.QFileDialog.getOpenFileName', return_value=(str(path), '')), patch('Main.QMessageBox.question', return_value=QMessageBox.StandardButton.Yes):
            dialog.findChild(QPushButton, 'restore_backup_file').click()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(self.window.config['background_opacity'], saved['background_opacity'])
        self.assertEqual(self.store.read(self.store.path)['FMP_API_KEY'], 'test-key')
        self.assertTrue(any(self.store.read_backup(name)['background_opacity'] == .73 for name in self.store.list_backups()))
        self.assertEqual(json.loads(path.read_text()), saved)

    def test_cancel_and_invalid_files_leave_settings_untouched(self):
        dialog = self.settings_dialog()
        before = copy.deepcopy(self.window.config)
        disk = self.store.path.read_bytes()
        with patch('Main.QFileDialog.getSaveFileName', return_value=('', '')), patch('Main.QFileDialog.getOpenFileName', return_value=('', '')):
            dialog.create_backup_file()
            dialog.restore_backup_file()
        path = Path(self.temp.name) / 'unrelated.json'
        for text in ('[]', '{broken', '{"hello":"world"}', '{"widget_positions":{},"widget_settings":{"time_1":42}}'):
            path.write_text(text)
            with patch('Main.QFileDialog.getOpenFileName', return_value=(str(path), '')), patch('Main.QMessageBox.warning') as warning:
                dialog.restore_backup_file()
            warning.assert_called_once()
        self.window.export_config_backup(path)
        with patch('Main.QFileDialog.getOpenFileName', return_value=(str(path), '')), patch('Main.QMessageBox.question', return_value=QMessageBox.StandardButton.No):
            dialog.restore_backup_file()
        self.assertEqual(self.window.config, before)
        self.assertEqual(self.store.path.read_bytes(), disk)
        self.assertFalse(self.store.list_backups())

    def test_restore_write_failure_preserves_live_and_saved_settings(self):
        before = copy.deepcopy(self.window.config)
        candidate = copy.deepcopy(before)
        candidate['background_opacity'] = .81
        with patch.object(self.store, 'save', side_effect=PermissionError('Cannot write')):
            with self.assertRaises(OSError):
                self.window.restore_config_data(candidate, 'test.json')
        self.assertEqual(self.window.config, before)
        self.assertEqual(self.store.read(self.store.path), before)
        self.assertTrue(self.store.list_backups())

    def test_http_export_restores_secrets_and_import_restores_calendar_settings(self):
        secret = 'https://example.test/private-calendar.ics'
        self.window.config['widget_settings']['ical_3'] = {'feeds':[{'name':'Family','url':secret}], 'timezone':'US/Central'}
        self.window.config['widget_positions']['ical_3'] = {'x':.2, 'y':.3}
        self.window.config['FMP_API_KEY'] = 'test-api-key'
        server = web_server.start_server(self.window, port=0)
        try:
            state = self.request(server, '/api/state')
            self.assertNotIn(secret, json.dumps(state))
            state['config']['background_opacity'] = .64
            exported = self.request(server, '/api/backup/export', {'config':state['config']})
            candidate = exported['config']
            self.assertEqual(candidate['FMP_API_KEY'], 'test-api-key')
            self.assertEqual(candidate['widget_settings']['ical_3']['feeds'][0]['url'], secret)
            self.assertEqual(candidate['background_opacity'], .64)
            self.assertNotEqual(self.window.config['background_opacity'], .64)
            checked = self.request(server, '/api/backup/validate', {'config':candidate})
            self.assertEqual(checked['widget_count'], 3)
            with self.assertRaises(HTTPError) as invalid:
                self.request(server, '/api/backup/validate', {'config':{}})
            self.assertEqual(invalid.exception.code, 400)
            result = self.request(server, '/api/action', {'action':'restore_backup_file', 'payload':{'name':'selected.json','config':candidate}})
            self.assertIn('Restored', result['message'])
            self.assertEqual(self.window.config['background_opacity'], .64)
            self.assertEqual(self.window.config['widget_settings']['ical_3']['timezone'], 'US/Central')
            self.assertEqual(self.store.read(self.store.path)['widget_settings']['ical_3']['feeds'][0]['url'], secret)
            self.assertTrue(self.store.list_backups())
            self.window.config['web_server_token'] = 'test-token'
            with patch('web_server._client_is_loopback', return_value=False):
                with self.assertRaises(HTTPError) as denied:
                    self.request(server, '/api/backup/export', {'config':candidate})
                self.assertEqual(denied.exception.code, 401)
            with patch('web_server.MagicMirrorHandler._origin_is_allowed', return_value=False):
                with self.assertRaises(HTTPError) as denied:
                    self.request(server, '/api/backup/export', {'config':candidate})
                self.assertEqual(denied.exception.code, 403)
        finally:
            server.shutdown()
            server.server_close()
