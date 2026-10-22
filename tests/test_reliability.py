"""Recovery, calendar, and background regressions without personal data or devices."""
import json
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from datetime import datetime, timedelta

import numpy as np
import pytz
from PySide6.QtCore import QRect
from PySide6.QtGui import QImage, QFont, QFontMetrics

from calendar_service import parse_calendar
from config_store import ConfigStore
from media_pipeline import FramePipeline, process_frame
from widget_layout import paginate_widgets, wrapped_text_lines, layout_fits
from widget_manager import fetch_ical_events, ICalWidget
import test_desktop


def ics(*entries):
    return ('BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//Tests//EN\n' + '\n'.join(entries) + '\nEND:VCALENDAR').encode()


def entry(uid, properties):
    return f'BEGIN:VEVENT\nUID:{uid}\nSUMMARY:{uid}\n{properties}\nEND:VEVENT'


class CalendarReliabilityTests(unittest.TestCase):
    def parse(self, content, begin='2026-10-28', end='2026-11-06', zone='US/Central'):
        tz = pytz.timezone(zone)
        start = tz.localize(datetime.fromisoformat(begin))
        finish = tz.localize(datetime.fromisoformat(end))
        return parse_calendar(content, start, finish, tz, start, {'url':'https://example.test/a.ics'})

    def test_timed_recurrence_stays_at_nine_across_dst_and_display_timezones(self):
        content = ics(entry('Weekly', 'DTSTART;TZID=America/Chicago:20261028T090000\nDTEND;TZID=America/Chicago:20261028T100000\nRRULE:FREQ=DAILY;COUNT=8'))
        events, invalid = self.parse(content)
        self.assertEqual(invalid, 0)
        self.assertEqual(len(events), 8)
        self.assertEqual({e['start'].astimezone(pytz.timezone('US/Central')).hour for e in events}, {9})
        self.assertEqual({e['start'].hour for e in events}, {14, 15})
        other, _ = self.parse(content, zone='Pacific/Auckland')
        self.assertEqual({e['start'] for e in other}, {e['start'] for e in events})

    def test_cancelled_occurrence_without_dtstart_and_exdate(self):
        content = ics(entry('daily', 'DTSTART;VALUE=DATE:20261028\nRRULE:FREQ=DAILY;COUNT=4\nEXDATE;VALUE=DATE:20261029'),
                      entry('daily', 'RECURRENCE-ID;VALUE=DATE:20261030\nSTATUS:CANCELLED'))
        events, invalid = self.parse(content)
        self.assertEqual(invalid, 0)
        self.assertEqual([e['start'].astimezone(pytz.timezone('US/Central')).day for e in events], [28, 31])

    def test_moved_occurrence_enters_window_and_inherits_title(self):
        content = ics(entry('weekly', 'DTSTART:20261001T090000Z\nRRULE:FREQ=WEEKLY;COUNT=2'),
                      entry('weekly', 'RECURRENCE-ID:20261008T090000Z\nDTSTART:20261029T090000Z\nDURATION:PT2H'))
        events, invalid = self.parse(content)
        self.assertEqual(invalid, 0)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['end'] - events[0]['start'], timedelta(hours=2))

    def test_rdate_period_duration_and_ongoing_event(self):
        content = ics(entry('period', 'DTSTART:20261027T230000Z\nDURATION:PT12H\nRDATE;VALUE=PERIOD:20261029T090000Z/PT3H'))
        events, invalid = self.parse(content)
        self.assertEqual(invalid, 0)
        self.assertEqual(len(events), 2)
        self.assertTrue(events[0]['is_ongoing'])
        self.assertEqual(events[1]['end']-events[1]['start'], timedelta(hours=3))

    def test_floating_recurrence_uses_calendar_timezone(self):
        events, invalid = self.parse(ics(entry('floating', 'DTSTART:20261030T090000\nRRULE:FREQ=DAILY;COUNT=5')))
        self.assertEqual(invalid, 0)
        self.assertEqual({e['start'].astimezone(pytz.timezone('US/Central')).hour for e in events}, {9})

    def test_bad_event_does_not_discard_valid_event(self):
        events, invalid = self.parse(ics(entry('bad', 'DTSTART:20261029T100000Z\nDTEND:20261029T090000Z'), entry('good', 'DTSTART;VALUE=DATE:20261029')))
        self.assertEqual(invalid, 1)
        self.assertEqual([e['summary'] for e in events], ['good'])

    def test_last_good_failed_feed_survives_while_healthy_feed_updates(self):
        urls=['https://example.test/a.ics','https://example.test/b.ics']
        old=ics(entry('old','DTSTART;VALUE=DATE:20261029'))
        new=ics(entry('new','DTSTART;VALUE=DATE:20261030'))
        start=pytz.utc.localize(datetime(2026,10,28));end=start+timedelta(days=8)
        cache={}
        with patch('widget_manager.SESSION.get',side_effect=[Mock(content=old), Mock(content=new)]):
            events,failed=fetch_ical_events(urls,start,end,feed_cache=cache)
        self.assertFalse(failed)
        updated=ics(entry('updated','DTSTART;VALUE=DATE:20261101'))
        issues=[]
        with patch('widget_manager.SESSION.get',side_effect=[Mock(content=b'<html>View Calendar</html>'),Mock(content=updated)]):
            events,failed=fetch_ical_events(urls,start,end,feed_cache=cache,issues=issues)
        self.assertTrue(failed)
        self.assertEqual({e['summary'] for e in events},{'old','updated'})
        self.assertTrue(next(e for e in events if e['summary']=='old')['cached'])
        self.assertTrue(issues[0]['cached'])
        self.assertNotIn('https://',json.dumps(issues))
        with patch('widget_manager.SESSION.get',return_value=Mock(content=updated)):
            events,failed=fetch_ical_events(urls,start,end,feed_cache=cache)
        self.assertFalse(failed)
        self.assertEqual(len(events),1)


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'config.json'
        def normalize(config):
            if not isinstance(config,dict) or not isinstance(config.get('widgets'),list):
                raise ValueError('invalid settings')
            return config
        self.store=ConfigStore(self.path,normalize)

    def test_recovers_latest_valid_backup_and_preserves_corrupt_original(self):
        original={'widgets':['clock','calendar']}
        self.store.save(original);self.store.backup()
        (self.store.backup_dir/'config.zzzz.json').write_text('{invalid')
        damaged=b'{cut off'
        self.path.write_bytes(damaged)
        config,notice=self.store.load({'widgets':[]})
        self.assertEqual(config,original);self.assertIn('recovered',notice)
        self.assertEqual(next(self.path.parent.glob('config.unreadable.*.json')).read_bytes(),damaged)
        self.assertEqual(self.path.read_bytes(),damaged)
        self.store.save(config)
        self.assertEqual(self.store.read(self.path),original)

    def test_cannot_replace_unpreserved_original(self):
        self.path.write_text('broken')
        with patch('config_store.shutil.copy2',side_effect=PermissionError('blocked')):
            with self.assertRaises(OSError):self.store.load({'widgets':[]})
        self.assertEqual(self.path.read_text(),'broken')

    def test_invalid_backup_and_traversal_rejected(self):
        self.store.save({'widgets':[]});self.store.backup()
        for name in ('../config.json','config.json','not-a-backup'):
            with self.assertRaises(ValueError):self.store.read_backup(name)
        self.store.backup_dir.joinpath('config.invalid.json').write_text('[]')
        with self.assertRaises(ValueError):self.store.read_backup('config.invalid.json')

    def test_atomic_write_failure_leaves_previous_file_intact(self):
        self.store.save({'widgets':['clock']})
        with patch('config_store.os.replace',side_effect=PermissionError('blocked')):
            with self.assertRaises(OSError):self.store.save({'widgets':['calendar']})
        self.assertEqual(self.store.read(self.path),{'widgets':['clock']})
        self.assertFalse(list(self.path.parent.glob('*.tmp')))


class BackgroundTests(unittest.TestCase):
    def pipeline(self):
        self.images=[];self.sources=[]
        pipeline=FramePipeline(lambda *args:self.images.append(args),lambda *args:self.sources.append(args))
        self.addCleanup(pipeline.close)
        return pipeline

    def test_capture_is_nonblocking_and_queue_is_bounded(self):
        pipeline=self.pipeline();release=threading.Event();entered=threading.Event()
        def capture():
            entered.set();release.wait(2);return np.zeros((8,8,3),dtype=np.uint8)
        backend=Mock();backend.get_frame.side_effect=capture
        future=pipeline.request((False,0,1,0),backend=backend)
        self.assertTrue(entered.wait(1))
        try:
            for _ in range(50):self.assertIsNone(pipeline.request((False,0,1,0),backend=backend))
            backend.get_frame.assert_called_once()
        finally:release.set()
        future.result(2)
        self.assertEqual(len(self.images),1)

    def test_stale_frame_and_stale_source_cannot_replace_new_background(self):
        pipeline=self.pipeline();release=threading.Event();entered=threading.Event()
        def capture():entered.set();release.wait(2);return np.zeros((8,8,3),dtype=np.uint8)
        backend=Mock();backend.get_frame.side_effect=capture
        future=pipeline.request((False,0,1,0),backend=backend);self.assertTrue(entered.wait(1))
        pipeline.invalidate();release.set();future.result(2);self.assertEqual(self.images,[])
        release.clear();entered.clear()
        def factory():entered.set();release.wait(2);return backend
        future=pipeline.open_source(factory);self.assertTrue(entered.wait(1))
        pipeline.invalidate();release.set();future.result(2)
        self.assertEqual(self.sources,[]);backend.stop.assert_called_once()

    def test_static_frame_processed_once_until_effects_change(self):
        pipeline=self.pipeline();frame=np.zeros((8,8,3),dtype=np.uint8)
        pipeline.request((False,0,1,0),image=frame,static=True).result(2)
        self.assertIsNone(pipeline.request((False,0,1,0),image=frame,static=True))
        pipeline.request((False,1,1,0),image=frame,static=True).result(2)
        self.assertEqual(len(self.images),2)

    def test_pixels_and_owned_memory_survive_source_release(self):
        source=np.zeros((2,3,3),dtype=np.uint8);source[0,0]=[0,0,255]
        result=process_frame(source,(True,1,1,0));source[:]=255
        self.assertEqual((result.width(),result.height()),(2,3))
        self.assertEqual(result.pixelColor(1,2).red(),255)
        self.assertEqual(result.pixelColor(1,2).green(),0)
        black=process_frame(source,(False,0,0,0))
        self.assertEqual(black.pixelColor(0,0).red(),0)


class ReadableDesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):test_desktop.DesktopRegressionTests.setUpClass.__func__(cls)
    setUp=test_desktop.DesktopRegressionTests.setUp
    paint_widgets=test_desktop.DesktopRegressionTests.paint_widgets
    settings_dialog=test_desktop.DesktopRegressionTests.settings_dialog

    def test_fixed_card_size_survives_changed_content_and_can_be_painted(self):
        layout=self.window.get_widget_layout('sports_1');layout.update(fixed_size=True,width=.3,height=.25)
        initial=self.window.measure_widget_bbox('sports_1')
        self.window.widget_manager.widgets['sports_1'].text='A much longer event title that wraps on a line\n'*30
        self.assertEqual(self.window.measure_widget_bbox('sports_1'),initial)
        self.paint_widgets()
        font=QFont('Arial',12);metrics=QFontMetrics(font)
        lines=wrapped_text_lines('Long title for a small frame\n'*20,metrics,100,3)
        self.assertEqual(len(lines),3);self.assertIn('…',lines[-1])
        self.assertTrue(all(metrics.horizontalAdvance(line)<=100 for line in lines))

    def test_pagination_avoids_shrinking_and_preserves_all_widgets(self):
        bounds={str(i):QRect(0,0,300,200) for i in range(9)}
        pages=paginate_widgets(bounds,800,600)
        self.assertGreater(len(pages),1)
        self.assertEqual(set().union(*(set(p) for p in pages)),set(bounds))
        for page in pages:
            self.assertTrue(layout_fits(page,QRect(0,0,800,600)))
            self.assertTrue(all(rect.size()==bounds[name].size() for name,rect in page.items()))

    def test_spread_pages_can_be_undone_including_created_pages(self):
        import copy
        for index in range(2,10):
            name=f'sports_{index}'
            self.window.config['widget_positions'][name]=copy.deepcopy(self.window.config['widget_positions']['sports_1'])
            self.window.config['widget_settings'][name]=copy.deepcopy(self.window.config['widget_settings']['sports_1'])
        for name,layout in self.window.config['widget_positions'].items():
            if name.startswith('sports_'):layout.update(fixed_size=True,width=.4,height=.4)
        self.window.migrate_config_schema()
        self.window.widget_manager.load_widgets()
        for widget in self.window.widget_manager.widgets.values():widget.text='Example content'
        before=self.window.get_layout_snapshot()
        self.window.spread_readable_pages()
        self.assertGreater(len(self.window.config['layout_pages']),len(before['layout_pages']))
        for page in self.window.config['layout_pages']:
            self.window.config['active_page']=page
            rects=self.window.get_widget_layout_rects()[1]
            self.assertTrue(layout_fits(rects,self.window.central_widget.rect()))
        self.window.config['active_page']=before['active_page']
        self.window.undo_layout_change()
        self.assertEqual(self.window.get_layout_snapshot(),before)

    def test_static_effect_controls_wake_still_image_processing(self):
        self.window.config['background_mode']='Image'
        with patch.object(self.window,'update_camera_feed') as update:
            self.window.refresh_background_effects()
        self.assertTrue(self.window.timer.isActive());update.assert_called_once()
        self.window.timer.stop()


class WebCalendarIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):test_desktop.DesktopRegressionTests.setUpClass.__func__(cls)
    setUp=test_desktop.DesktopRegressionTests.setUp

    def request(self,server,path,payload=None):
        from concurrent.futures import ThreadPoolExecutor
        from urllib.request import Request, urlopen
        def send():
            body=json.dumps(payload).encode() if payload is not None else None
            request=Request(f'http://127.0.0.1:{server.server_port}{path}',data=body,
                            headers={'Content-Type':'application/json'})
            with urlopen(request,timeout=5) as response:return json.load(response)
        with ThreadPoolExecutor(max_workers=1) as executor:
            future=executor.submit(send);deadline=time.monotonic()+6
            while not future.done() and time.monotonic()<deadline:
                self.qt_app.processEvents();time.sleep(.005)
            return future.result(timeout=1)

    def test_calendar_setup_preview_save_and_restore_through_actual_http(self):
        import web_server
        from app_version import APP_VERSION
        from test_calendar import FixedDatetime
        temp=TemporaryDirectory();self.addCleanup(temp.cleanup)
        store=ConfigStore(Path(temp.name)/'config.json',self.window.normalized_config)
        with patch.object(self.window,'config_store',return_value=store):
            server=web_server.start_server(self.window,port=0)
            try:
                name=self.window.add_widget_by_type('ical')
                secret='https://example.test/private/calendar.ics'
                self.window.config['widget_settings'][name].update(feeds=[{'url':secret,'name':'Family','color':'#336699'}],timezone='US/Central',style='Agenda')
                store.save(self.window.config);backup=Path(store.backup()).name
                state=self.request(server,'/api/state')
                self.assertEqual(state['meta']['version'],APP_VERSION)
                self.assertIn(backup,state['meta']['config_backups'])
                self.assertNotIn(secret,json.dumps(state))
                payload={'config':state['config'],'widget_name':name}
                content=ics(entry('Holiday','DTSTART;VALUE=DATE:20261022\nDTEND;VALUE=DATE:20261023'))
                FixedDatetime.current=pytz.utc.localize(datetime(2026,10,22,17))
                with patch('widget_manager.datetime',FixedDatetime),patch('widget_manager.SESSION.get',return_value=Mock(content=content)) as fetch:
                    preview=self.request(server,'/api/calendar-preview',payload)
                self.assertEqual(preview['timezone'],'US/Central')
                self.assertIn('10/22',preview['events'][0]);self.assertIn('All day',preview['events'][0])
                self.assertNotIn('10/21',preview['events'][0]);self.assertFalse(preview['warning'])
                fetch.assert_called_with(secret,timeout=10)
                state['config']['widget_settings'][name]['timezone']='Pacific/Auckland'
                self.request(server,'/api/config',state['config'])
                self.assertEqual(self.window.config['widget_settings'][name]['feeds'][0]['url'],secret)
                self.assertEqual(self.window.config['widget_settings'][name]['timezone'],'Pacific/Auckland')
                # Make the current on-disk state differ so restoring must back it up.
                store.save(self.window.config)
                result=self.request(server,'/api/action',{'action':'restore_backup','payload':{'name':backup}})
                self.assertIn('Restored',result['message'])
                self.assertEqual(self.window.config['widget_settings'][name]['timezone'],'US/Central')
                self.assertEqual(store.read(store.path)['widget_settings'][name]['timezone'],'US/Central')
                self.assertTrue(any(store.read_backup(item)['widget_settings'][name]['timezone']=='Pacific/Auckland' for item in store.list_backups()))
            finally:
                server.shutdown();server.server_close()
