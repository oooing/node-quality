import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from ai_switches import DAY, PAGE_SIZE, SwitchRecorder, measurements
from store import Store


class SwitchHistoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'switch.db'
        self.recorder = SwitchRecorder(None, Store(self.path))
        self.start = int(time.time()) - 100

    def observe(self, seconds, index, checks=None, names=('Taiwan', 'Korea', 'Japan'), fixed=''):
        group = {'all': list(names), 'now': names[index], 'fixed': fixed}
        samples = None if checks is None else [(self.start + t, ok) for t, ok in checks]
        self.recorder.observe(self.start + seconds, group, samples)

    def events(self):
        return list(reversed(self.recorder.history()['events']))

    def test_recovery_is_separate_from_selection_and_survives_restart(self):
        self.observe(0, 0, [(-4, True)])
        self.observe(5, 1, [(4, False)])
        self.observe(10, 1, [(4, False), (9, False)])
        self.observe(15, 2, [])
        self.observe(20, 2, [(9, False), (18, True)])
        self.observe(25, 0, [(18, True)])
        self.recorder = SwitchRecorder(None, Store(self.path))
        self.observe(35, 1, [(30, False)])
        events = self.events()
        self.assertEqual([e['kind'] for e in events], ['down', 'backup', 'backup', 'up', 'return'])
        self.assertEqual([e['at'] - self.start for e in events], [4, 5, 15, 18, 25])
        self.assertEqual(events[3]['down_at'], self.start + 4)
        self.assertEqual(events[2]['previous'], 'Korea')
        self.assertEqual(events[2]['node'], 'Japan')
        self.assertEqual(events[2]['position'], 2)

    def test_all_down_or_missing_health_does_not_imply_recovery(self):
        self.observe(0, 0, [(-2, True)])
        self.observe(5, 1, [(2, False)])
        self.observe(10, 0, [(8, False)])
        self.observe(15, 0, [])
        self.observe(20, 0, [(17, True)])
        self.assertEqual([e['kind'] for e in self.events()], ['down', 'backup', 'selected', 'up'])
        self.assertEqual(self.events()[-1]['down_at'], self.start + 2)

    def test_gaps_and_changes_to_the_plan(self):
        self.observe(0, 0, [(-1, False)])
        self.observe(35, 1, [(25, False)])
        self.observe(40, 2, [], fixed='Japan')
        self.observe(45, 0, [(42, False)], names=('Korea', 'Taiwan'))
        self.assertEqual([e['kind'] for e in self.events()], ['manual', 'plan'])

    def test_only_checks_for_the_group_url_count(self):
        when = datetime.fromtimestamp(self.start, timezone.utc).isoformat()
        success = {'time': when, 'delay': 12}
        failed = {'time': when, 'delay': 0}
        node = {'history': [success], 'extra': {
            'other': {'history': [success]},
            'probe': {'history': [failed, {'time': 'bad', 'delay': 17}, {'time': when}]}}}
        self.assertEqual(measurements(node, 'probe'), [(self.start, False)])
        self.assertEqual(measurements(node, 'missing'), [])

    def test_long_history_windows(self):
        with self.recorder.store.connect() as db:
            db.executemany('INSERT INTO ai_switches(at,kind,node) VALUES (?, ?, ?)',
                           [(self.start - n * DAY, 'up', 'T') for n in (60, 150, 300, 366)])
        for days, count in ((30, 0), (90, 1), (180, 2), (365, 3)):
            self.assertEqual(len(self.recorder.history(days)['events']), count)

    def test_window_and_cursor(self):
        with self.recorder.store.connect() as db:
            db.executemany('INSERT INTO ai_switches(at,kind,node) VALUES (?, ?, ?)',
                           [(self.start, 'down', 'T')] * (PAGE_SIZE + 1) +
                           [(self.start - 2 * DAY, 'up', 'T')])
        first = self.recorder.history(1)
        self.assertTrue(first['more'])
        older = self.recorder.history(1, first['events'][-1]['id'])
        self.assertEqual(len(older['events']), 1)
        self.assertFalse(older['more'])
        self.assertEqual(len(self.recorder.history(7, first['events'][-1]['id'])['events']), 2)
        with self.assertRaises(ValueError):
            self.recorder.history(0)
