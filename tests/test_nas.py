import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from test_ai_failover import Fixture
from catalog import PanelError
import ai_nas


class NasTest(unittest.TestCase):
    def test_plan_no_secret_or_selector_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            f = Fixture(root)
            for row in f.records['items'][1:]:
                row.update(type='remote', url='https://private.invalid/' + row['uid'])
            (root/'profiles.yaml').write_text(json.dumps(f.records), encoding='utf8')
            f.sub.scan()
            info = f.feature.run({})
            f.feature.run(dict(action='save', ids=[n['id'] for n in f.sub.nodes()][:2],
                               revision=info['revision']))
            params = dict(action='preview', host='192.168.1.5', user='test', port=22,
                          check='Claude', revision=f.feature.run({})['revision'])
            with patch('ai_nas.subprocess.run') as ssh:
                ssh.return_value = subprocess.CompletedProcess([], 0, b'{"revision":"preview"}')
                result = ai_nas.handle(f.feature, params)
                self.assertEqual(result['revision'], 'preview')
                script = ssh.call_args.kwargs['input']
                self.assertNotIn(b'private.invalid', script)
                self.assertNotIn(b'local-test-secret', script)
                self.assertIn(b'https://claude.ai/robots.txt', script)
                self.assertIn(b'expected-status', script)
                for domain in ai_nas.DOMAINS:
                    self.assertIn(f'DOMAIN-SUFFIX,{domain},'.encode(), script)
                with self.assertRaises(PanelError):
                    ai_nas.handle(f.feature, dict(params, action='apply', stamp='preview'))
                with self.assertRaises(PanelError):
                    ai_nas.handle(f.feature, dict(params, revision='old'))
                self.assertEqual(ssh.call_count, 1)
            self.assertFalse(f.calls or f.updates)
            self.assertEqual(f.script.read_bytes(), f.original)

    def test_sync_scope_partial_failure_and_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Fixture(Path(tmp))
            ids = [n['id'] for n in f.nodes]
            f.feature.run(dict(action='save', ids=ids, revision=f.feature.run({})['revision']))
            def sync(destination, order, **kw):
                return ai_nas.handle(f.feature, dict(action='apply', host='192.168.10.5',
                    port=22, user='tester', destination=destination, check='ChatGPT',
                    ids=order, revision=f.feature.run({})['revision'], stamp='fixture', confirm=True, **kw))
            with patch('ai_nas.execute') as remote, patch('ai_nas.make_plan', return_value={}):
                remote.side_effect = PanelError('缺少订阅')
                with self.assertRaisesRegex(PanelError,'缺少订阅'):
                    sync('both', ids[::-1])
                self.assertEqual(f.feature.run({})['ids'],ids)
                self.assertEqual(f.script.read_bytes(),f.original)
                remote.side_effect = None
                remote.return_value = dict(matches=True)
                self.assertEqual(sync('nas', ids[::-1])['local'],'save')
                self.assertEqual(f.feature.run({})['ids'],ids[::-1])
                self.assertEqual(f.script.read_bytes(),f.original)
                self.assertEqual(sync('both', ids)['local'],'install')
                f.load(f.nodes)
                self.assertTrue(f.feature.run({})['matches'])
                self.assertEqual(sync('both', ids)['local'],'unchanged')
                self.assertFalse(f.updates)
                self.assertEqual(sync('both', ids[::-1])['local'],'apply')
                self.assertEqual(f.feature.run({})['ids'],ids[::-1])
                self.assertEqual(len(f.updates),1)
                f.reject_next=True
                remote.return_value=dict(matches=True)
                self.assertIn('localError', sync('both', ids))
                self.assertFalse(f.calls)

    def test_dual_publish_activates_matching_plan_once_and_nas_alone_never_selects(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Fixture(Path(tmp))
            ids = [n['id'] for n in f.nodes]
            def act(action, **kw):
                return f.feature.run(dict(action=action, revision=f.feature.run({})['revision'], **kw))
            act('save', ids=ids)
            act('install', confirm=True)
            f.load(f.nodes)
            # A previously installed, unpinned script needs a reload to add AI domains.
            def reload(target):
                f.groups['AI-固定节点'].update(all=['云鉴主备'], now='云鉴主备')
            f.control.selection_runner = Mock()
            f.control.selection_runner.reactivate.side_effect = reload
            def sync(destination):
                return ai_nas.handle(f.feature, dict(action='apply', host='192.168.10.5',
                    port=22, user='test', check='ChatGPT', destination=destination,
                    ids=ids, revision=act('view')['revision'], stamp='fixture',
                    confirm=True, takeover=True, reactivate=True))
            with patch('ai_nas.execute', side_effect=lambda *args: dict(matches=True)), \
                    patch('ai_nas.make_plan', return_value={}):
                self.assertEqual(sync('nas')['local'], 'save')
                self.assertFalse(f.calls)
                self.assertEqual(sync('both')['local'], 'publish')
                self.assertTrue(act('view')['enabled'] and act('view')['active'])
                self.assertEqual(sync('both')['local'], 'unchanged')
                f.control.selection_runner.reactivate.assert_called_once()
                self.assertIn(b'DOMAIN-SUFFIX,muse.ai,', f.script.read_bytes())
                self.assertEqual(f.groups['普通代理']['now'], '自动选择')

    def test_lost_nas_response_reads_back_without_second_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Fixture(Path(tmp))
            ids = [n['id'] for n in f.nodes]
            f.feature.run(dict(action='save', ids=ids, revision=f.feature.run({})['revision']))
            params = dict(action='apply', host='192.168.10.5', port=22, user='test',
                          check='ChatGPT', ids=ids, revision=f.feature.run({})['revision'],
                          destination='both', stamp='fixture', confirm=True)
            with patch('ai_nas.execute') as remote, patch('ai_nas.make_plan', return_value={}):
                remote.side_effect = [ai_nas.NasResponseLost('连接中断'), dict(matches=True)]
                self.assertEqual(ai_nas.handle(f.feature, params)['local'], 'install')
                self.assertEqual([call.args[2] for call in remote.call_args_list], ['apply', 'preview'])
                self.assertFalse(f.calls)

    def test_private_hosts_only(self):
        for host, user in [('8.8.8.8','user'), ('127.0.0.1','test'), ('192.168.1.55','-oArg')]:
            with self.assertRaises(PanelError):
                ai_nas.connection(dict(host=host, user=user, port=22))
