"""Calendar regressions using real ICS payloads and a fixed clock; no network I/O."""
import unittest
from datetime import datetime, date, timedelta
from unittest.mock import Mock, patch

import pytz
from widget_manager import fetch_ical_events, ICalWidget, DailyAgendaWidget


class ClockMeta(type):
    def __instancecheck__(cls, value):
        return isinstance(value, datetime)


class FixedDatetime(datetime, metaclass=ClockMeta):
    current = datetime(2026, 10, 22, 17, tzinfo=pytz.utc)

    @classmethod
    def now(cls, tz=None):
        return cls.current.astimezone(tz) if tz else cls.current.replace(tzinfo=None)


def event(uid, properties):
    return f'BEGIN:VEVENT\nUID:{uid}\nSUMMARY:{uid}\n{properties}\nEND:VEVENT'


def midnight(value, zone):
    return zone.localize(datetime.combine(date.fromisoformat(value), datetime.min.time()))


class AllDayCalendarTests(unittest.TestCase):
    def setUp(self):
        FixedDatetime.current = datetime(2026, 10, 22, 17, tzinfo=pytz.utc)
        clock = patch('widget_manager.datetime', FixedDatetime)
        clock.start()
        self.addCleanup(clock.stop)
        request = patch('widget_manager.SESSION.get')
        self.get = request.start()
        self.addCleanup(request.stop)
        self.feed = ['https://calendar.example.test/calendar.ics']

    def feed_events(self, *events):
        self.get.return_value = Mock(content=('BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//Tests//Calendar//EN\n'
                                              + '\n'.join(events) + '\nEND:VCALENDAR\n').encode())

    def fetch(self, zone='US/Central', start='2026-10-01', end='2026-11-01'):
        tz = pytz.timezone(zone)
        events, errors = fetch_ical_events(self.feed, midnight(start, tz), midnight(end, tz), display_tz=tz)
        self.assertFalse(errors)
        return events

    def widget(self, kind=ICalWidget, style='Agenda', zone='US/Central'):
        name = 'ical_1' if kind is ICalWidget else 'dailyagenda_1'
        return kind({'widget_settings': {name: {'urls': self.feed, 'timezone': zone, 'style': style}}}, name)

    def test_single_day_dates_do_not_shift_in_positive_or_negative_timezones(self):
        self.feed_events(event('Holiday', 'DTSTART;VALUE=DATE:20261022\nDTEND;VALUE=DATE:20261023'))
        for zone in ('US/Central', 'UTC', 'Pacific/Auckland', 'Pacific/Honolulu'):
            with self.subTest(zone=zone):
                entries = self.fetch(zone)
                self.assertEqual(len(entries), 1)
                item = entries[0]
                self.assertEqual(item['start'].astimezone(pytz.timezone(zone)).date(), date(2026, 10, 22))
                self.assertTrue(item['is_all_day'])
                self.assertFalse(item['is_multi_day'])

    def test_missing_end_defaults_to_one_calendar_day(self):
        self.feed_events(event('Birthday', 'DTSTART;VALUE=DATE:20261022'))
        item, = self.fetch()
        self.assertEqual(item['end'] - item['start'], timedelta(days=1))
        self.assertFalse(item['is_multi_day'])

    def test_month_includes_first_day_and_excludes_next_month(self):
        self.feed_events(event('First', 'DTSTART;VALUE=DATE:20261001'),
                         event('Next month', 'DTSTART;VALUE=DATE:20261101'))
        for zone in ('US/Central', 'Pacific/Auckland'):
            subject = self.widget(style='Month Calendar', zone=zone)
            subject._update_text_worker(None)
            self.assertEqual(subject.last_error, '')
            self.assertEqual(set(subject.month_calendar_data['events']), {'2026-10-01'})
            self.assertEqual(subject.month_calendar_data['events']['2026-10-01'][0]['text'], 'First')

    def test_ongoing_all_day_event_remains_until_local_midnight(self):
        self.feed_events(event('Today', 'DTSTART;VALUE=DATE:20261022'))
        tz = pytz.timezone('US/Central')
        FixedDatetime.current = datetime(2026, 10, 23, 4, 30, tzinfo=pytz.utc)
        entries, errors = fetch_ical_events(self.feed, display_tz=tz)
        self.assertFalse(errors)
        self.assertEqual(len(entries), 1)
        self.assertTrue(entries[0]['is_ongoing'])
        FixedDatetime.current = datetime(2026, 10, 23, 5, tzinfo=pytz.utc)
        entries, errors = fetch_ical_events(self.feed, display_tz=tz)
        self.assertEqual(entries, [])

    def test_both_agendas_use_calendar_date_and_no_false_multiday_label(self):
        self.feed_events(event('Holiday', 'DTSTART;VALUE=DATE:20261022\nDTEND;VALUE=DATE:20261023'))
        for kind in (ICalWidget, DailyAgendaWidget):
            with self.subTest(kind=kind.__name__):
                subject = self.widget(kind)
                subject._update_text_worker(None)
                self.assertEqual(subject.last_error, '')
                self.assertIn('Thu 10/22', subject.text)
                self.assertNotIn('10/21', subject.text)
                self.assertNotIn('multi-day', subject.text)

    def test_multiday_spans_cover_each_day_with_exclusive_end(self):
        self.feed_events(event('Trip', 'DTSTART;VALUE=DATE:20260930\nDTEND;VALUE=DATE:20261003'))
        item, = self.fetch()
        self.assertTrue(item['is_multi_day'])
        subject = self.widget(style='Month Calendar')
        subject._update_text_worker(None)
        self.assertEqual(set(subject.month_calendar_data['events']), {'2026-10-01', '2026-10-02'})

    def test_duration_keeps_an_ongoing_span_in_the_agenda(self):
        self.feed_events(event('Trip', 'DTSTART;VALUE=DATE:20261021\nDURATION:P3D'))
        entries, errors = fetch_ical_events(self.feed, display_tz=pytz.timezone('US/Central'))
        self.assertFalse(errors)
        self.assertEqual(len(entries), 1)
        self.assertTrue(entries[0]['is_ongoing'])
        self.assertTrue(entries[0]['is_multi_day'])
        self.assertEqual(entries[0]['end'].astimezone(pytz.timezone('US/Central')).date(), date(2026, 10, 24))

    def test_recurring_date_until_exclusions_and_overrides_survive_fall_dst(self):
        self.feed_events(
            event('Daily', 'DTSTART;VALUE=DATE:20261031\nDTEND;VALUE=DATE:20261101\n'
                          'RRULE:FREQ=DAILY;UNTIL=20261103\nEXDATE;VALUE=DATE:20261102'),
            event('Daily', 'RECURRENCE-ID;VALUE=DATE:20261103\nDTSTART;VALUE=DATE:20261104\nDTEND;VALUE=DATE:20261105'))
        entries = self.fetch(start='2026-10-30', end='2026-11-06')
        tz = pytz.timezone('US/Central')
        self.assertEqual([item['start'].astimezone(tz).date().isoformat() for item in entries],
                         ['2026-10-31', '2026-11-01', '2026-11-04'])
        self.assertEqual(entries[1]['end'] - entries[1]['start'], timedelta(hours=25))
        self.assertTrue(all(not item['is_multi_day'] for item in entries))

    def test_spring_dst_does_not_shift_recurring_all_day_dates(self):
        self.feed_events(event('Daily', 'DTSTART;VALUE=DATE:20260307\nRRULE:FREQ=DAILY;COUNT=4'))
        entries = self.fetch(start='2026-03-07', end='2026-03-11')
        tz = pytz.timezone('US/Central')
        self.assertEqual([item['start'].astimezone(tz).day for item in entries], [7, 8, 9, 10])
        self.assertEqual(entries[1]['end'] - entries[1]['start'], timedelta(hours=23))

    def test_moved_occurrence_is_filtered_by_its_new_date(self):
        self.feed_events(
            event('Moved', 'DTSTART;VALUE=DATE:20260930\nRRULE:FREQ=DAILY;COUNT=1'),
            event('Moved', 'RECURRENCE-ID;VALUE=DATE:20260930\nDTSTART;VALUE=DATE:20261002'))
        entries = self.fetch(start='2026-10-02', end='2026-10-03')
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['start'].astimezone(pytz.timezone('US/Central')).date(), date(2026, 10, 2))

    def test_month_start_uses_its_own_dst_offset(self):
        FixedDatetime.current = datetime(2026, 11, 20, 17, tzinfo=pytz.utc)
        self.feed_events(event('Early meeting', 'DTSTART:20261101T053000Z\nDTEND:20261101T060000Z'),
                         event('First day', 'DTSTART;VALUE=DATE:20261101'))
        subject = self.widget(style='Month Calendar')
        subject._update_text_worker(None)
        items = subject.month_calendar_data['events']['2026-11-01']
        self.assertEqual(len(items), 2)
        self.assertTrue(any('12:30 AM Early meeting' in item['text'] for item in items))

    def test_timed_events_still_convert_to_local_time(self):
        self.feed_events(event('Evening meeting', 'DTSTART:20261023T000000Z\nDTEND:20261023T010000Z'),
                         event('Zoned meeting', 'DTSTART;TZID=America/Chicago:20261022T150000\nDTEND;TZID=America/Chicago:20261022T160000'))
        entries = self.fetch()
        self.assertTrue(all(not item['is_all_day'] for item in entries))
        local = entries[1]['start'].astimezone(pytz.timezone('US/Central'))
        self.assertEqual((local.day, local.hour), (22, 19))
        subject = self.widget()
        subject._update_text_worker(None)
        self.assertIn('Thu 10/22 07:00 PM: Evening meeting', subject.text)
        self.assertIn('Thu 10/22 03:00 PM: Zoned meeting', subject.text)


if __name__ == '__main__':
    unittest.main()
