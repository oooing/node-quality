"""Regression cases for per-subscription history, upgrades and Beijing day boundaries."""
from datetime import datetime
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from catalog import digest, node_id
from quality import DAY, ZONE, interval
from service import Service
from subscriptions import extract_nodes
from test_service import FakeDetector, FakeNetwork


def korea(host, **options):
    return {'name': 'Korea 02', 'type': 'anytls', 'server': host, 'port': 443,
            'password': 'fixture', **options}


class QualityHistoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.service = self.open()
        self.monitor = self.service.quality
        self.subs = self.service.subscriptions
        self.source = self.subs.add('Example Network', url='https://provider.invalid/feed')
        self.today = datetime.now(ZONE).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()

    def open(self):
        return Service(self.root, Path('unused'), roots=[], start=False,
                       detector=FakeDetector(), network=FakeNetwork())

    def refresh(self, *proxies, source=None):
        profile = source or self.source
        with patch('subscriptions.fetch_yaml', return_value={'proxies': list(proxies)}):
            self.subs.refresh(profile)
        return self.subs.nodes(profile)

    def save(self, node, at, **extra):
        self.monitor.save(node, {'status': 'up', 'first': True, 'note': '', 'ms': 100, **extra}, at, 5)

    def test_korea_has_one_period_score_across_configuration_changes(self):
        original, = self.refresh(korea('a.invalid'))
        for i in range(6):
            self.save(original, self.today - 4 * DAY + 600 * i, ip='192.0.2.1')
        current, = self.refresh(korea('b.invalid'))
        self.assertNotEqual(original['id'], current['id'])
        pending = self.monitor.summary(current, 30, self.today)
        self.assertEqual(pending['samples'], 6)
        self.assertIsNone(pending['last'])
        self.assertIsNone(pending['ip'])
        self.assertEqual(pending['score'], 100)
        self.assertNotIn('current_config', pending)
        self.assertFalse(self.monitor.timer(current))
        changed = self.today - 2 * DAY
        for i in range(6):
            self.save(current, changed + 600 * i, ip='192.0.2.2', first=False)
        monitor = self.open().quality
        overview = monitor.summary(current, 30, self.today)
        stats = monitor.summary(current, 30, self.today, detail=True)
        self.assertEqual(stats['samples'], 12)
        self.assertEqual(stats['score'], 88)
        self.assertEqual(overview['score'], stats['score'])
        self.assertNotIn('current_config', stats)
        self.assertNotIn('config_changes', stats)
        self.assertEqual(stats['ip'], '192.0.2.2')
        self.assertEqual(stats['changes'], 1)
        self.assertTrue(stats['events'][0]['config_change'])
        self.assertEqual(stats['events'][0]['at'], changed)
        self.assertEqual(stats['trend'][-5:], [1, 0, 2, 0, 0])
        # The first observation in the last 24 hours can itself be a change.
        day = monitor.summary(current, 1, changed + 3600, detail=True)
        self.assertEqual((day['samples'], day['score']), (6, 80))
        self.assertEqual(day['score'], monitor.summary(current, 1, changed + 3600)['score'])
        self.assertEqual(day['events'][0]['at'], changed)
        self.assertTrue(day['events'][0]['config_change'])
        self.assertEqual(day['changes'], 0)
        for value in ('a.invalid', 'b.invalid', current['fingerprint'], 'fixture'):
            self.assertNotIn(value, json.dumps(stats))

    def test_credential_port_reversion_and_exit_changes(self):
        configs = [korea('same.invalid'), korea('same.invalid', password='changed'),
                   korea('same.invalid', port=8443), korea('same.invalid')]
        for i, proxy in enumerate(configs):
            node, = self.refresh(proxy)
            self.save(node, self.today - (6-i)*600, ip='192.0.2.1' if i < 3 else None)
        reverted = self.monitor.summary(node, 30, self.today)
        self.assertIsNone(reverted['ip'])
        self.assertIsNone(reverted['ip_at'])
        self.assertEqual(reverted['last']['status'], 'up')
        self.save(node, self.today - 600, ip='192.0.2.2')
        stats = self.monitor.summary(node, 30, self.today, detail=True)
        self.assertEqual(stats['samples'], 5)
        self.assertEqual(sum(bool(event.get('config_change')) for event in stats['events']), 3)
        self.assertEqual(stats['changes'], 1)
        self.assertEqual(stats['ip'], '192.0.2.2')

    def test_monitor_scope_follows_a_verified_refresh_without_switching_or_retesting(self):
        old, excluded = self.refresh(korea('a.invalid'), korea('b.invalid', name='Korea 04'))
        self.service.favorite(old['id'], True)
        self.service.save_settings({'quality': {'all': False, 'nodes': [old['id']], 'exclude': [excluded['id']]}})
        with patch('subscriptions.fetch_yaml', return_value={'proxies': [
                korea('new-a.invalid'), korea('new-b.invalid', name='Korea 04')]}):
            self.service.refresh_catalog(self.source)
        new, blocked = self.subs.nodes(self.source)
        self.assertEqual(self.monitor.plan['nodes'], [new['id']])
        self.assertEqual(self.monitor.plan['exclude'], [blocked['id']])
        self.assertEqual(self.monitor.favorites(), {new['id']})
        self.assertEqual(interval(self.monitor.plan, new, self.monitor.favorites()), 5)
        self.assertFalse(self.service.detector.calls)
        self.assertFalse(self.service.ai_failover.draft.exists())

    def test_name_collision_other_source_and_rename(self):
        other = self.subs.add('Example Network', url='https://other.invalid/feed')
        for source in (self.source, other):
            node, = self.refresh(korea('a.invalid'), source=source)
            self.save(node, self.today - 900)
        new, = self.refresh(korea('b.invalid'))
        self.assertEqual(self.monitor.summary(new, 30, self.today)['samples'], 1)
        pair = self.refresh(korea('a.invalid'), korea('b.invalid'))
        for item in pair:
            self.assertEqual(self.monitor.summary(item, 30, self.today, detail=True)['samples'], 0)
        self.save(pair[0], self.today - 600)
        self.assertEqual(self.monitor.summary(pair[1], 30, self.today, detail=True)['samples'], 0)
        renamed, = self.refresh(korea('a.invalid', name='Korea 03'))
        self.assertIsNone(self.monitor.summary(renamed, 30, self.today))
        with patch('subscriptions.fetch_yaml', return_value={'proxies': []}):
            self.subs.refresh(self.source)
        self.assertEqual(self.subs.nodes(self.source)[0]['id'], renamed['id'])

    def test_explicit_provider_identity_precedes_name_but_shared_auth_does_not(self):
        first, = self.refresh(korea('a.invalid', **{'node-id': 'one'}))
        self.save(first, self.today - 900)
        new, = self.refresh(korea('b.invalid', name='Korea 03', **{'node-id': 'one'}))
        self.assertEqual(self.monitor.summary(new, 30, self.today)['samples'], 1)
        other, = self.refresh(korea('a.invalid', **{'node-id': 'two'}))
        self.assertEqual(self.monitor.summary(other, 30, self.today, detail=True)['samples'], 0)

    def test_beijing_month_coverage_midnight_and_no_false_cross_version_recovery(self):
        node, = self.refresh(korea('a.invalid'))
        start = self.today - 29 * DAY
        self.save(node, start - 600)
        for hour in range(24):
            self.save(node, start + hour * 3600)
        self.save(node, start + DAY, status='unknown')
        self.save(node, self.today - 400, status='down')
        updated, = self.refresh(korea('b.invalid'))
        self.save(updated, self.today, status='down')
        self.save(updated, self.today + 400)
        stats = self.monitor.summary(updated, 30, self.today + 500, detail=True)
        self.assertEqual((stats['start'], stats['trend_end']), (start, self.today + DAY))
        self.assertEqual(stats['samples'], 27)
        self.assertEqual(stats['trend_hours'], [24] + [0]*27 + [1, 1])
        self.assertEqual(stats['trend'][-2:], [3, 3])
        self.assertNotIn('recovered', stats['trend_events'][28][0])
        self.assertEqual(stats['trend_events'][29][0]['recovered'], self.today + 400)
        self.assertEqual(stats['trend_spans'][-1], [self.today, self.today + 400])
        later = self.monitor.summary(updated, 30, self.today + DAY)
        self.assertEqual(later['trend_hours'][-3:], [1, 1, 0])
        self.assertEqual(later['samples'], 3)

    def test_old_catalog_requires_evidence_and_preserves_raw_rows_on_repeat_upgrade(self):
        node, = self.refresh(korea('b.invalid'))
        old = extract_nodes({'proxies': [korea('a.invalid')]}, self.subs.items[self.source])[0]
        self.service.store.set_favorite(dict(old, client='Example'), True)
        old_id = 'old-clash-profile'
        prior = dict(self.subs.items[self.source], id=old_id, source_missing=True, source_root='local')
        prior['nodes'] = extract_nodes({'proxies': [korea('c.invalid', name='Common')]}, prior)
        new = self.subs.items[self.source]
        new.update(source_root='local', link_note='已关联原订阅 · 1 条线路配置一致')
        new['nodes'].extend(extract_nodes({'proxies': [korea('c.invalid', name='Common')]}, new))
        self.subs.items[old_id] = prior
        self.subs.save()
        backup = self.root / 'backups/before-test'
        backup.mkdir(parents=True)
        (backup / 'subscriptions.json').write_bytes(self.subs.path.read_bytes())
        with self.service.store.connect() as db:
            db.execute('DROP TABLE quality_samples')
            db.execute('CREATE TABLE quality_samples (id INTEGER PRIMARY KEY,node TEXT,fingerprint TEXT,at REAL,cost INTEGER,payload TEXT)')
            for i, (key, fp) in enumerate([(old['id'], old['fingerprint']),
                                          (node_id(old_id, node['config']), node['fingerprint']),
                                          ('unconfirmed', digest(korea('d.invalid')))]):
                at = self.today - (4-i)*600
                payload = json.dumps({'at': at, 'regular': True, 'status': 'up', 'first': True})
                db.execute('INSERT INTO quality_samples VALUES(?,?,?,?,?,?)', (i, key, fp, at, 7, payload))
            before = db.execute('SELECT id,node,fingerprint,at,cost,payload FROM quality_samples ORDER BY id').fetchall()
        for _ in range(2):
            svc = self.open()
            self.assertEqual(svc.quality.summary(node, 30, self.today)['samples'], 2)
            with svc.store.connect() as db:
                self.assertEqual(db.execute('SELECT id,node,fingerprint,at,cost,payload FROM quality_samples ORDER BY id').fetchall(), before)
                self.assertEqual(db.execute('SELECT count(*) FROM quality_samples WHERE route IS NULL').fetchone()[0], 1)
