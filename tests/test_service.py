import json
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from catalog import PanelError
from subscriptions import Subscriptions, discover, extract_nodes
from service import Service, is_due, detection_progress, DEFAULTS
from main import handler
from http.server import ThreadingHTTPServer
import threading
import requests
import yaml


def proxy(name='香港 01', password='secret'):
    return {'name': name, 'server': 'node.invalid', 'port': 443, 'type': 'trojan', 'password': password}


class FakeNetwork:
    value = {'name': 'Ethernet'}
    def interface(self): return 'Ethernet'


class FakeDetector:
    progress = None
    def __init__(self): self.calls = []
    def check(self, node):
        self.calls.append(node['id'])
        return {'status': 'ok', 'checked_at': datetime.now(timezone.utc).isoformat(), 'route_verified': True,
                'ip': '1.2.3.4', 'score': 10, 'connectivity': {'status': 'ok', 'delay_ms': 45}}


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.client = self.root / 'clash'
        (self.client / 'profiles').mkdir(parents=True)
        (self.client / 'profiles.yaml').write_text(yaml.safe_dump({'current': 'one', 'items': [
            {'uid': 'one', 'type': 'remote', 'name': '第一份', 'file': 'one.yaml', 'url': 'https://example.invalid/a?token=secret'},
            {'uid': 'two', 'type': 'local', 'name': '第二份', 'file': 'two.yaml'},
            {'uid': 'script', 'type': 'script', 'file': 'script.js'}]}), encoding='utf-8')
        for key in ('one', 'two'):
            (self.client / 'profiles' / (key + '.yaml')).write_text(yaml.safe_dump({'proxies': [proxy(), proxy('日本 02')]}), encoding='utf-8')
        self.detector = FakeDetector()
        self.service = Service(self.root / 'data', Path('unused.exe'), roots=[self.client], start=False,
                               detector=self.detector, network=FakeNetwork())
        self.subs = self.service.subscriptions
        self.id = next(p['id'] for p in self.subs.public() if p['current'])
        # Most tests target detection; avoid a live subscription fetch.
        self.subs.items[self.id]['next_update'] = time.time() + 99999
        self.subs.save()

    def tearDown(self): self.temp.cleanup()

    def test_readded_clash_profile_restores_only_identical_nodes_and_draft(self):
        svc = self.service
        first, changed = self.subs.nodes(self.id)
        other = next(n for n in self.subs.nodes() if n['profile_id'] != self.id)
        for node in (first, changed):
            svc.store.add(node, dict(self.detector.check(node), fingerprint=node['fingerprint']))
            svc.store.set_favorite(dict(node, client='Clash'), True)
        svc.quality.save(first, {'status': 'up'}, time.time(), 30)
        svc.save_settings({'quality': {'profiles': [self.id], 'nodes': [first['id']]}})
        ai = svc.ai_failover
        ai.sources.remember([first, other, changed])
        ai.draft.write_text(json.dumps([first['id'], other['id'], changed['id']]))
        path = self.client / 'profiles.yaml'
        doc = yaml.safe_load(path.read_bytes())
        original = doc['items'].pop(0)
        doc['current'] = 'two'
        path.write_text(yaml.safe_dump(doc))
        svc.scan_profiles()
        svc.sync_ai_routes()
        self.assertEqual(json.loads(ai.draft.read_bytes()), [other['id']])
        self.subs.enable([])
        doc['items'].append(dict(original, uid='readded'))
        path.write_text(yaml.safe_dump(doc))
        (self.client / 'profiles/one.yaml').write_text(yaml.safe_dump({
            'proxies': [proxy(), proxy('日本 02', 'changed'), proxy('新线路')]}))
        svc.scan_profiles()
        new = next(p for p in self.subs.public() if p['name'] == '第一份')
        self.assertTrue(new['enabled'])
        nodes = self.subs.nodes(new['id'])
        key = nodes[0]['id']
        self.assertNotEqual(key, first['id'])
        self.assertEqual(svc.quality.plan['profiles'], [new['id']])
        self.assertEqual(svc.quality.plan['nodes'], [key])
        self.assertIn(key, svc.quality.timers)
        self.assertEqual(json.loads(ai.draft.read_bytes()), [key, other['id']])
        self.assertFalse((self.client / 'yunjian-ai-global.yaml').exists())
        self.assertEqual(svc.store.history(key)[0]['node_id'], key)
        for node in nodes[1:]:
            self.assertFalse(svc.store.history(node['id']))
            self.assertNotIn(node['id'], svc.quality.favorites())
        svc.scan_profiles()
        self.assertEqual(len(svc.store.history(key)), 1)
        self.assertIn(key, svc.quality.favorites())
        self.assertNotIn(first['id'], svc.quality.favorites())

    def test_mirror_requires_matching_path_and_strong_configuration_overlap(self):
        from relink import matching_nodes
        old = self.subs.items[self.id]
        proxies = [proxy(str(i)) for i in range(5)]
        old['nodes'] = extract_nodes({'proxies': proxies}, old, self.client)
        new = dict(old, id='replacement', url='https://mirror.invalid/a?token=secret')
        new['nodes'] = extract_nodes({'proxies': proxies + [proxy()]}, new, self.client)
        self.assertEqual(len(matching_nodes(old, new)), 5)
        self.assertFalse(matching_nodes(old, dict(new, url=new['url']+'2')))
        self.assertFalse(matching_nodes(old, dict(new, nodes=new['nodes'][:3])))
        self.assertFalse(matching_nodes(old, dict(new, source_root='other')))

    def test_duplicate_live_subscriptions_do_not_claim_the_same_history(self):
        path = self.client / 'profiles.yaml'
        doc = yaml.safe_load(path.read_bytes())
        old = doc['items'].pop(0)
        doc['current'] = 'two'
        doc['items'].extend([dict(old, uid='copy1'), dict(old, uid='copy2')])
        path.write_text(yaml.safe_dump(doc))
        self.service.scan_profiles()
        copies = [p for p in self.subs.public() if p['name'] == '第一份']
        self.assertEqual(len(copies), 2)
        self.assertTrue(all(not p['enabled'] and '未合并' in p['link_note'] for p in copies))

    def test_discovery_current_only_enabled_no_script(self):
        rows = self.subs.public()
        self.assertEqual(len(rows), 2)
        self.assertEqual([x['id'] for x in rows if x['enabled']], [self.id])
        self.assertNotIn('secret', json.dumps(rows))
        self.assertNotIn('url', rows[0])

    def test_issue_actions_follow_latest_matching_result(self):
        a, b = self.subs.nodes(self.id)
        def record(node, status, age=0):
            when = datetime.now(timezone.utc) - timedelta(seconds=age)
            self.service.store.add(node, {'status':status, 'checked_at':when.isoformat(),
                'fingerprint':node['fingerprint'], 'ip':'203.0.113.8', 'score':10} if status=='ok' else
                {'status':status, 'checked_at':when.isoformat(), 'fingerprint':node['fingerprint'], 'error':'连接超时'})
        record(a, 'error', 10)
        record(b, 'error', 12)
        record(b, 'ok', 8)
        seen = self.service.state(self.id)['activity']['issue_at']
        self.service.save_settings({'issues_read_at': seen})
        restart = Service(self.root / 'data', Path('unused.exe'), roots=[self.client], start=False)
        self.assertEqual(restart.state(self.id)['settings']['issues_read_at'], seen)
        record(a, 'error', 1)
        self.assertGreater(restart.state(self.id)['activity']['issue_at'], seen)
        self.assertEqual(restart.retry_issues(self.id, [a['id'], b['id']]), 1)
        self.assertEqual(list(restart.queue), [a['id']])
        self.assertEqual(restart.retry_issues(self.id, [a['id']]), 0)
        self.assertFalse(restart.batch_queue)

    def test_local_removal_survives_discovery_restart_and_leaves_clash_intact(self):
        before = {p: p.read_bytes() for p in self.client.rglob('*') if p.is_file()}
        self.service.enqueue(self.id)
        self.service.refresh(self.id)
        self.service.remove_profile(self.id)
        self.assertFalse(self.service.queue)
        self.assertFalse(self.service.refresh_queue)
        self.subs.scan()
        again = Subscriptions(self.root / 'data', roots=[self.client])
        self.assertEqual(len(again.public()), 1)
        self.assertEqual(again.nodes(self.id), [])
        self.assertNotIn('url', again.items[self.id])
        self.assertEqual(before, {p: p.read_bytes() for p in self.client.rglob('*') if p.is_file()})

    def test_inflight_refresh_cannot_repopulate_removed_source(self):
        def during_refresh(_):
            self.service.remove_profile(self.id)
            return {'proxies': [proxy()]}
        with patch('subscriptions.fetch_yaml', side_effect=during_refresh):
            self.subs.refresh(self.id)
        self.assertNotIn('nodes', self.subs.items[self.id])
        self.assertEqual(self.subs.nodes(self.id), [])

    def test_source_unchanged_after_refresh(self):
        before = {p: p.read_bytes() for p in self.client.rglob('*') if p.is_file()}
        with patch('subscriptions.fetch_yaml', return_value={'proxies': [proxy('美国 03')]}):
            self.subs.refresh(self.id)
        self.assertEqual(len(self.subs.nodes(self.id)), 1)
        self.assertGreater(self.subs.items[self.id]['last_update'], 0)
        self.assertEqual(before, {p: p.read_bytes() for p in self.client.rglob('*') if p.is_file()})

    def test_client_sources_keep_same_named_subscriptions_distinct(self):
        roots = [self.root / 'io.github.clash-verge.clash-verge',
                 self.root / 'io.github.clash-verge-rev.clash-verge-rev']
        for root in roots:
            root.mkdir()
            (root / 'profiles.yaml').write_text(yaml.safe_dump({'items': [
                {'uid': 'same-uid', 'type': 'remote', 'name': 'Clash_1793077309.yaml',
                 'file': 'one.yaml', 'url': 'https://example.invalid/?token=secret'}]}), encoding='utf-8')
        rows = discover(roots)
        self.assertEqual([r['origin'] for r in rows], ['Clash Verge', 'Clash Verge Rev'])
        self.assertEqual([r['name'] for r in rows], ['Clash_1793077309.yaml'] * 2)
        self.assertNotEqual(rows[0]['id'], rows[1]['id'])
        self.assertEqual([r['id'] for r in rows], [r['id'] for r in discover(roots)])

    def test_source_rename_keeps_history_nodes_and_schedule(self):
        self.service.step()
        before = self.subs.nodes(self.id)
        history = self.service.store.history(before[0]['id'])
        original = self.subs.items[self.id].copy()
        path = self.client / 'profiles.yaml'
        data = yaml.safe_load(path.read_text(encoding='utf-8'))
        data['items'][0]['name'] = 'Clash_1793077309.yaml'
        path.write_text(yaml.safe_dump(data), encoding='utf-8')
        self.subs.scan()
        after = self.subs.nodes(self.id)
        self.assertEqual([(n['id'], n['fingerprint']) for n in before],
                         [(n['id'], n['fingerprint']) for n in after])
        self.assertTrue(all(n['profile_name'] == 'Clash_1793077309.yaml' for n in after))
        self.assertEqual(self.service.store.history(before[0]['id']), history)
        for key in ('enabled', 'next_update', 'last_update'):
            self.assertEqual(self.subs.items[self.id][key], original[key])

    def test_deleted_source_leaves_active_list_and_jobs_but_keeps_history(self):
        self.service.step()
        node = self.subs.nodes(self.id)[0]
        history = self.service.store.history(node['id'])
        original = (self.client / 'profiles.yaml').read_text(encoding='utf-8')
        imported = self.subs.add('Manual', text=yaml.safe_dump({'proxies': [proxy('Manual')]}))
        data = yaml.safe_load(original)
        data['items'] = [p for p in data['items'] if p['uid'] != 'one']
        data['current'] = 'two'
        (self.client / 'profiles.yaml').write_text(yaml.safe_dump(data), encoding='utf-8')
        self.service.refresh_queue.append(self.id)
        self.subs.scan()
        self.assertNotIn(self.id, [p['id'] for p in self.subs.public()])
        self.assertIn(imported, [p['id'] for p in self.subs.public()])
        self.assertEqual(self.subs.nodes(self.id), [])
        self.assertNotEqual(self.service.state(self.id)['profile_id'], self.id)
        with patch('subscriptions.fetch_yaml') as fetch:
            self.service.step()
            fetch.assert_not_called()
        self.assertEqual(self.service.store.history(node['id']), history)
        reopened = Subscriptions(self.root / 'data', roots=[self.client])
        self.assertNotIn(self.id, [p['id'] for p in reopened.public()])
        (self.client / 'profiles.yaml').write_text(original, encoding='utf-8')
        self.subs.scan()
        self.assertIn(self.id, [p['id'] for p in self.subs.public()])
        self.assertEqual(self.service.store.history(node['id']), history)

    def test_unreadable_list_or_other_directory_does_not_hide_sources(self):
        original = (self.client / 'profiles.yaml').read_text(encoding='utf-8')
        before = self.subs.public()
        for content in ('', 'items: [', 'items: null'):
            (self.client / 'profiles.yaml').write_text(content, encoding='utf-8')
            self.subs.scan()
            self.assertEqual(self.subs.public(), before)
        (self.client / 'profiles.yaml').write_text(original, encoding='utf-8')
        other = self.root / 'other-client'
        other.mkdir()
        (other / 'profiles.yaml').write_text('items: []', encoding='utf-8')
        self.subs.scan(str(other))
        self.assertEqual(self.subs.public(), before)
        (self.client / 'profiles.yaml').write_text('items: []', encoding='utf-8')
        with self.assertRaisesRegex(PanelError, '列表已在 Clash 中删除'):
            self.service.refresh(self.id)
        self.assertEqual(self.subs.public(), [])

    def test_refresh_failure_keeps_nodes(self):
        before = self.subs.nodes(self.id)
        with patch('subscriptions.fetch_yaml', side_effect=PanelError('下载超时')):
            self.subs.refresh(self.id)
        self.assertEqual(before, self.subs.nodes(self.id))
        self.assertEqual(self.subs.items[self.id]['error'], '下载超时')

    def test_batch_syncs_new_link_then_queues_latest_list_without_switching(self):
        self.service.save_settings({'paused': True})
        before = self.subs.nodes(self.id)
        self.service.enqueue_batch([{'profile_id': self.id}])
        path = self.client / 'profiles.yaml'
        data = yaml.safe_load(path.read_text(encoding='utf-8'))
        data['items'][0]['url'] = 'https://example.invalid/new-link'
        path.write_text(yaml.safe_dump(data), encoding='utf-8')
        client_before = {p: p.read_bytes() for p in self.client.rglob('*') if p.is_file()}
        with patch('subscriptions.fetch_yaml', return_value={'proxies': [proxy('美国 03')]}) as fetch, \
                patch.object(self.service.control, 'select') as select:
            self.service.step()
            fetch.assert_called_once_with('https://example.invalid/new-link')
            latest = self.subs.nodes(self.id)
            self.assertEqual(list(self.service.queue), [latest[0]['id']])
            self.assertNotIn(before[0]['id'], self.service.queue)
            self.assertFalse(self.detector.calls)
            self.service.step()
            self.assertEqual(self.detector.calls, [latest[0]['id']])
            select.assert_not_called()
        self.assertTrue(self.service.settings['paused'])
        self.assertEqual(client_before, {p: p.read_bytes() for p in self.client.rglob('*') if p.is_file()})

    def test_batch_selected_scope_removes_deleted_and_never_adds_other_lines(self):
        self.service.save_settings({'paused': True})
        before = self.subs.nodes(self.id)
        self.service.enqueue_batch([{'profile_id': self.id, 'node_ids': [before[0]['id']]}])
        # Repeated clicks coalesce; the original selection remains bounded.
        self.service.enqueue_batch([{'profile_id': self.id, 'node_ids': [before[0]['id']]}])
        self.assertEqual(len(self.service.batch_queue), 1)
        with patch('subscriptions.fetch_yaml', return_value={'proxies': [proxy(), proxy('新增')]}):
            self.service.step()
        self.assertEqual(list(self.service.queue), [before[0]['id']])
        self.service.clear_queue()
        self.service.enqueue_batch([{'profile_id': self.id, 'node_ids': [before[0]['id']]}])
        with patch('subscriptions.fetch_yaml', return_value={'proxies': [proxy('新增')]}):
            self.service.step()
        self.assertFalse(self.service.queue)
        self.assertIn('没有可检测', self.service.message)

    def test_batch_failed_refresh_does_not_queue_stale_lines(self):
        self.service.save_settings({'paused': True})
        self.service.enqueue_batch([{'profile_id': self.id}])
        queued = next(row for row in self.service.state()['activity']['lists'] if row['profile_id'] == self.id)
        self.assertTrue(queued['sync_queued'])
        self.assertFalse(queued['syncing'])

        def timeout(_):
            active = self.service.state()['activity']
            summary = next(row for row in active['lists'] if row['profile_id'] == self.id)
            self.assertEqual(active['updating'], self.id)
            self.assertTrue(summary['syncing'])
            self.assertFalse(summary['sync_queued'])
            raise PanelError('下载超时')

        with patch('subscriptions.fetch_yaml', side_effect=timeout):
            self.service.step()
        self.assertFalse(self.service.queue)
        self.assertFalse(self.detector.calls)
        self.assertIn('列表更新失败', self.service.message)
        self.assertIsNone(self.service.updating)
        self.assertFalse(self.service.state()['activity']['batch_profiles'])
        # Operational errors survive restart alongside the existing node history.
        reopened = Service(self.root / 'data', Path('unused.exe'), roots=[self.client], start=False,
                           detector=self.detector, network=FakeNetwork())
        events = reopened.task_log()
        self.assertEqual([e['level'] for e in events], ['error', 'info', 'info'])
        self.assertIn('下载超时', events[0]['message'])

    def test_clearing_during_sync_prevents_later_enqueue(self):
        self.service.enqueue_batch([{'profile_id': self.id}])
        def fetch(_):
            self.service.clear_queue()
            return {'proxies': [proxy()]}
        with patch('subscriptions.fetch_yaml', side_effect=fetch):
            self.service.step()
        self.assertFalse(self.service.queue)
        self.assertIsNone(self.service.active_batch)

    def test_batch_favorites_groups_and_file_import_need_no_network(self):
        self.service.save_settings({'paused': True})
        imported = self.subs.add('本地', text=yaml.safe_dump({'proxies': [proxy('文件线路')]}))
        file_node = self.subs.nodes(imported)[0]
        local_profile = next(p['id'] for p in self.subs.public() if p['mode'] == 'cache')
        local_node = self.subs.nodes(local_profile)[1]
        self.service.enqueue_batch([
            {'profile_id': imported, 'node_ids': [file_node['id']]},
            {'profile_id': local_profile, 'node_ids': [local_node['id']]}])
        with patch('subscriptions.fetch_yaml') as fetch:
            for _ in range(4):
                self.service.step()
            fetch.assert_not_called()
        self.assertEqual(self.detector.calls, [file_node['id'], local_node['id']])

    def test_automatic_initial_check_and_resume(self):
        self.assertTrue(self.service.step())
        self.assertEqual(len(self.detector.calls), 1)
        second = Service(self.root / 'data', Path('unused.exe'), roots=[self.client], start=False,
                         detector=self.detector, network=FakeNetwork())
        self.assertTrue(second.step())
        self.assertEqual(len(set(self.detector.calls)), 2)
        self.assertFalse(second.step())

    def test_scheduler_continues_work_immediately_but_waits_when_idle(self):
        steps = iter([True, False])
        def step():
            worked = next(steps)
            if not worked:
                self.service.stop_event.set()
            return worked
        with patch.object(self.service, 'step', side_effect=step), \
                patch.object(self.service.wake, 'wait') as wait:
            self.service.run()
        self.assertEqual([call.args[0] for call in wait.call_args_list], [0, 5])

    def test_progress_records_failures_and_survives_relaunch(self):
        self.assertEqual(self.service.state(self.id)['activity']['progress'],
                         {'total': 2, 'completed': 0, 'remaining': 2, 'failed': 0, 'skipped': 0, 'outcomes': {}})
        self.service.step()
        with patch.object(self.detector, 'check', return_value={
                'status': 'error', 'checked_at': datetime.now(timezone.utc).isoformat(), 'error': 'timeout'}):
            self.service.step()
        expected = {'total': 2, 'completed': 2, 'remaining': 0, 'failed': 1, 'skipped': 0,
                    'outcomes': {'ok': 1, 'other': 1}}
        self.assertEqual(self.service.state(self.id)['activity']['progress'], expected)
        second = Service(self.root / 'data', Path('unused.exe'), roots=[self.client], start=False,
                         detector=self.detector, network=FakeNetwork())
        self.assertEqual(second.state(self.id)['activity']['progress'], expected)

    def test_progress_manual_recheck_and_subscription_scope(self):
        self.service.step()
        self.service.step()
        node = self.subs.nodes(self.id)[0]
        self.service.enqueue(self.id, node['id'])
        progress = self.service.state(self.id)['activity']['progress']
        self.assertEqual((progress['completed'], progress['remaining']), (1, 1))
        other = next(p['id'] for p in self.subs.public() if p['id'] != self.id)
        self.assertEqual(self.service.state(other)['activity']['progress']['completed'], 0)
        self.service.step()
        self.assertEqual(self.service.state(self.id)['activity']['progress']['completed'], 2)

    def test_task_summaries_do_not_follow_viewed_list(self):
        self.service.save_settings({'paused': True})
        self.service.enqueue(self.id)
        self.service.step()
        self.service.step()
        other = next(p['id'] for p in self.subs.public() if p['id'] != self.id)
        self.service.enqueue(other)
        first = self.service.state(self.id)['activity']['lists']
        second = self.service.state(other)['activity']['lists']
        self.assertEqual(first, second)
        by_id = {r['profile_id']: r for r in first}
        self.assertEqual(by_id[self.id]['remaining'], 0)
        self.assertEqual(by_id[self.id]['queued'], 0)
        self.assertIsNotNone(by_id[self.id]['checked_at'])
        self.assertEqual(by_id[other]['completed'], 0)
        self.assertGreater(by_id[other]['queued'], 0)
        self.assertIsNone(by_id[other]['checked_at'])
        node = self.subs.nodes(other)[0]
        self.service.active = node
        self.assertTrue(next(r for r in self.service.state(self.id)['activity']['lists']
                             if r['profile_id'] == other)['active'])
        self.service.active = None

    def test_progress_expiry_config_change_and_unsupported(self):
        nodes = self.subs.nodes(self.id)
        old = datetime.now(timezone.utc) - timedelta(hours=12)
        attempts = {n['id']: {'status': 'ok', 'checked_at': old.isoformat(), 'fingerprint': n['fingerprint']} for n in nodes}
        unsupported = dict(nodes[0], id='unsupported', unsupported='unsupported protocol')
        progress = detection_progress(nodes + [unsupported], attempts, time.time(), {nodes[0]['id']}, DEFAULTS)
        self.assertEqual(progress, {'total': 2, 'completed': 2, 'outcomes': {'ok': 2}, 'remaining': 0, 'failed': 0, 'skipped': 1})
        nodes[1]['fingerprint'] = 'changed'
        self.assertEqual(detection_progress(nodes, attempts, time.time(), {nodes[0]['id']}, DEFAULTS)['completed'], 1)

    def test_active_progress_covers_network_setup_and_check(self):
        def network():
            activity = self.service.state(self.id)['activity']
            self.assertEqual(activity['stage']['stage'], 'network')
            self.assertEqual(activity['active_profile_id'], self.id)
            self.assertIsNotNone(activity['active_id'])
            self.assertGreaterEqual(activity['elapsed_seconds'], 0)
            return 'Ethernet'
        with patch.object(self.service.network, 'interface', side_effect=network):
            self.service.step()
        self.assertIsNone(self.service.state(self.id)['activity']['active_id'])
        self.assertIsNone(self.service.detector.progress)

    def test_pause_blocks_auto_but_manual_queue_works(self):
        self.service.save_settings({'paused': True})
        self.assertFalse(self.service.step())
        self.service.enqueue(self.id)
        self.service.enqueue(self.id)
        self.assertEqual(len(self.service.queue), 2)
        self.assertTrue(self.service.step())
        self.assertEqual(len(self.service.queue), 1)

    def test_rate_limit_survives_relaunch(self):
        with patch.object(self.detector, 'check', return_value={'status': 'error', 'checked_at': datetime.now(timezone.utc).isoformat(),
                          'error': 'rate limited', 'service_blocked': True, 'block_kind': 'rate_limit'}):
            self.service.step()
        second = Service(self.root/'data', Path('unused.exe'), roots=[self.client], start=False,
                         detector=self.detector, network=FakeNetwork())
        self.assertGreater(second.cooldown_until, time.time())
        self.assertFalse(second.step())

    def test_changed_password_due_and_not_recommended(self):
        self.service.step()
        node = self.subs.nodes(self.id)[0]
        self.assertTrue(self.service.state(self.id)['recommendations']['items'])
        with patch('subscriptions.fetch_yaml', return_value={'proxies': [proxy(password='changed'), proxy('日本 02')]}):
            self.subs.refresh(self.id)
        changed = self.subs.nodes(self.id)[0]
        self.assertEqual(node['id'], changed['id'])
        self.assertNotEqual(node['fingerprint'], changed['fingerprint'])
        self.assertFalse(self.service.state(self.id)['recommendations']['items'])
        self.assertTrue(is_due(changed, self.service.store.history(node['id'])[0], time.time(), set(), DEFAULTS))
        self.service.store.add(changed, {'status': 'error', 'checked_at': datetime.now(timezone.utc).isoformat(),
            'fingerprint': changed['fingerprint'], 'connectivity': {'status': 'ok'}, 'error': '评分查询失败'})
        state = self.service.state(self.id)
        self.assertFalse(state['recommendations']['items'])
        self.assertIsNone(next(n for n in state['nodes'] if n['id'] == changed['id'])['latest'])

    def test_rate_limit_stops_following_checks(self):
        with patch.object(self.detector, 'check', return_value={'status': 'error', 'checked_at': datetime.now(timezone.utc).isoformat(),
                          'error': 'rate limited', 'service_blocked': True, 'block_kind': 'rate_limit'}):
            self.service.step()
        self.assertGreater(self.service.cooldown_until, time.time())
        self.assertFalse(self.service.step())

    def test_no_network_does_not_mark_node_dead(self):
        with patch.object(self.service.network, 'interface', side_effect=PanelError('没有网络')):
            self.assertFalse(self.service.step())
        self.assertEqual(self.service.store.snapshot()[1], {})
        self.assertEqual(self.service.message, '没有网络')
        activity = self.service.state(self.id)['activity']
        self.assertIsNone(activity['active_id'])
        self.assertIsNone(activity['stage'])
        self.assertEqual(activity['progress']['remaining'], 2)

    def test_settings_persist(self):
        self.service.save_settings({'paused': True, 'recommendation': {'max_risk': 20, 'regions': ['HK', 'US']}})
        new = Service(self.root/'data', Path('unused.exe'), roots=[self.client], start=False)
        self.assertTrue(new.settings['paused'])
        self.assertEqual(new.settings['recommendation']['regions'], ['HK', 'US'])

    def test_history_retains_ten_and_ip_change(self):
        node = self.subs.nodes(self.id)[0]
        for i in range(12):
            self.service.store.add(node, {'checked_at': (datetime.now(timezone.utc)+timedelta(seconds=i)).isoformat(),
                'status': 'ok', 'ip': '1.2.3.'+str(i+1), 'score': i, 'fingerprint': node['fingerprint']})
        history = self.service.store.history(node['id'])
        self.assertEqual(len(history), 10)
        self.assertTrue(history[0]['ip_changed'])
        self.assertEqual(history[0]['score_delta'], 1)

    def test_local_import_no_client_dependency(self):
        detached = Subscriptions(self.root/'detached', roots=[])
        key = detached.add('本地', text=yaml.safe_dump({'proxies': [proxy()]}))
        self.assertEqual(detached.nodes(key)[0]['name'], '香港 01')

    def test_provider_payload_supported(self):
        nodes = extract_nodes({'proxy-providers': {'p': {'type': 'inline', 'payload': [proxy()]}}}, {'id':'p','name':'p'})
        self.assertEqual(len(nodes), 1)

    def test_provider_failure_not_silent_empty(self):
        with self.assertRaises(PanelError):
            extract_nodes({'proxy-providers': {'p': {'type':'http','url':'https://example.invalid'}}}, {'id':'p','name':'p'})

    def test_removed_client_does_not_remove_import(self):
        self.subs.roots = []
        self.subs.scan()
        self.assertEqual(len(self.subs.nodes(self.id)), 2)

    def test_http_auth_and_switch_requires_explicit_target(self):
        ui = Path(__file__).resolve().parents[1] / 'ui'
        server = ThreadingHTTPServer(('127.0.0.1',0),handler(self.service, 'test-token', ui))
        thread = threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        base=f'http://127.0.0.1:{server.server_port}'
        session=requests.Session();session.trust_env=False
        try:
            self.assertEqual(session.get(base+'/api/state').status_code,403)
            headers={'X-App-Token':'test-token'}
            result=session.get(base+'/api/state',headers=headers)
            self.assertEqual(result.status_code,200)
            self.assertNotIn('secret',result.text)
            self.assertEqual(session.post(base+'/api/switch',json={},headers=headers).status_code,400)
            headers['Origin']='https://unrelated.invalid'
            self.assertEqual(session.post(base+'/api/check',json={'profile_id':self.id},headers=headers).status_code,403)
        finally:
            session.close();server.shutdown();server.server_close();thread.join()


if __name__=='__main__': unittest.main()
