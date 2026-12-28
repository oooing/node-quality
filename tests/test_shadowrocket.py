"""All subscriptions, credentials, SSH responses and configuration paths are disposable."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch, Mock

from test_ai_failover import Fixture
from catalog import PanelError
import shadowrocket as sr
import shadowrocket_nas as nas


class ShadowrocketTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.f = Fixture(Path(temp.name))
        self.feature = self.f.feature
        self.ids = [node['id'] for node in self.f.nodes]
        self.feature.run(dict(action='save', revision=self.feature.run({})['revision'], ids=self.ids))
        self.view = self.feature.run({})
        self.aliases = dict(zip(self.ids, ['🇹🇼台湾-02 H 1.0x', 'Korea 02', 'Japan 05-az']))
        self.target = dict(host='192.168.20.5', user='fixture', port=22)
        self.published = dict(id='00000000-0000-0000-0000-000000000000', key='a'*48)
        self.publish_mock = patch.object(nas, 'remote', return_value=self.published)
        self.remote = self.publish_mock.start()
        self.addCleanup(self.publish_mock.stop)
        self.download = self.enterContext(patch.object(nas, 'check_download'))

    def tearDown(self):
        self.assertFalse(self.f.calls or self.f.updates)
        self.assertEqual(self.f.script.read_bytes(), self.f.original)
        self.assertFalse(list(self.f.root.glob('yunjian-ai-*.yaml')))

    def act(self, action, **overrides):
        request = dict(action=action, ids=self.ids, aliases=self.aliases,
                       revision=self.view['revision'], confirm=True, **self.target)
        return sr.handle(self.feature, {**request, **overrides})

    def test_preview_reorders_and_only_contains_names_and_ai_rules(self):
        result = self.act('preview', ids=self.ids[::-1], base='我的配置.conf')
        config = result['config']
        self.assertIn('include = 我的配置.conf', config)
        self.assertIn('云鉴主备 = fallback,Japan 05-az,Korea 02,🇹🇼台湾-02 H 1.0x,url=', config)
        self.assertIn('interval=60,timeout=5', config)
        self.assertEqual(config.split('[Rule]\n')[1].splitlines(),
                         ['DOMAIN-SUFFIX,'+d+',云鉴主备' for d in self.act('domains')['domains']])
        for bad in ['example.invalid', 'local-test-secret', 'trojan', 'FINAL', '[Proxy]', '订阅1', *self.ids]:
            self.assertNotIn(bad, config)
        file = Path(self.act('export', ids=self.ids[::-1], base='我的配置.conf')['path'])
        self.assertEqual(file.read_bytes(), config.encode())
        file.write_bytes(b'unrelated file')
        with self.assertRaisesRegex(PanelError, '同名文件'):
            self.act('export')
        self.assertEqual(file.read_bytes(), b'unrelated file')
        self.remote.assert_not_called()

    def test_ambiguous_and_dangerous_inputs_never_published(self):
        errors = [dict(aliases={}), dict(confirm=False), dict(revision='stale'), dict(ids=self.ids[:1]),
                  dict(ids=[self.ids[0]]*2), dict(ids=[self.ids[0], 'other']), dict(base='../default.conf'),
                  dict(base='Yunjian.conf'), dict(base='a.conf\nFINAL,DIRECT'), dict(host='127.0.0.1'),
                  dict(host='192.168.0.1; echo a'), dict(port='22x'), dict(user='-oUser=test'),
                  dict(origin='http://example.invalid'), dict(origin='https://user@example.invalid'),
                  dict(origin='https://bad..name'), dict(origin='https://site.invalid/redirect?token=x')]
        for name in ['a,b', 'b#c', 'd=e', 'relay\n[Rule]', 'DIRECT', '云鉴主备', 'korea 02', ' https://host']:
            errors.append(dict(aliases={**self.aliases, self.ids[0]:name}))
        for data in errors:
            with self.subTest(data=data), self.assertRaises(PanelError):
                self.act('publish', **data)
        self.remote.assert_not_called()
        self.download.assert_not_called()

    def test_settings_and_export_do_not_require_nas_or_active_clash(self):
        path = self.feature.directory / 'nas-target.json'
        path.write_bytes(b'not JSON')
        self.assertEqual(self.act('settings')['target'], {})
        path.write_text(json.dumps(dict(self.target, check='ChatGPT')))
        self.assertEqual(self.act('settings')['target'], self.target)
        with patch.object(self.feature, '_target', side_effect=PanelError('no active profile')):
            self.view = self.feature.run({})
            self.assertTrue(Path(self.act('export')['path']).exists())
        self.remote.assert_not_called()

    def test_unconfirmed_download_and_retry_revoke(self):
        self.download.side_effect = PanelError('下载未确认')
        result = self.act('publish', ids=self.ids[::-1], saveDraft=True)
        self.assertFalse(result['saved'])
        self.assertIn('下载未确认', result['error'])
        self.assertEqual(self.feature.run({})['ids'], self.ids)
        self.assertFalse(self.act('settings')['published']['verified'])
        self.download.side_effect = None
        result = self.act('publish', ids=self.ids[::-1], saveDraft=True)
        self.assertEqual(result['url'], 'http://192.168.20.5:18438/'+'a'*48+'/Yunjian.conf')
        self.assertTrue(result['saved'])
        self.assertEqual(self.feature.run({})['ids'], self.ids[::-1])
        self.assertEqual(self.remote.call_args.kwargs['expected'], self.published['id'])
        self.assertEqual(self.download.call_args.args[1], self.remote.call_args.kwargs['config'])
        settings = self.act('settings')
        self.assertNotIn(self.published['key'], json.dumps(settings))
        self.assertTrue(settings['published']['verified'])
        self.assertEqual(settings['aliases'], self.aliases)
        self.assertEqual(settings['published']['names'], [self.aliases[k] for k in reversed(self.ids)])
        self.assertNotIn('local-test-secret', json.dumps(settings))
        self.feature.run(dict(action='save', revision=self.feature.run({})['revision'], ids=self.ids))
        self.assertEqual(self.act('settings')['published']['names'], settings['published']['names'])
        self.remote.return_value = dict(self.published, version=result['published']['version'])
        self.assertEqual(self.act('link'), dict(current=True, url=result['url']))
        with self.assertRaisesRegex(PanelError, '确认'):
            self.act('revoke', confirm=False)
        self.remote.return_value = dict(revoked=True)
        self.assertTrue(self.act('revoke')['revoked'])
        self.assertNotIn('published', self.act('settings'))

    def test_lan_shortcut_reads_only_the_existing_publication(self):
        self.assertEqual(self.act('lan-link'), {'available': False})
        self.remote.assert_not_called()
        self.use_remote_profiles()
        self.published['bundle'] = dict(counts=[45,34,43], absent=[], skipped=0, sha256='d'*64, length=98000)
        with patch.object(nas, 'check_bundle'):
            saved = self.act('publish', mode='bundle', includeNodes=True, origin='https://config.example.invalid')
        self.published['version'] = saved['published']['version']
        self.remote.reset_mock()
        settings = self.act('settings')
        with patch.object(nas, 'download_headers', return_value={
                'Content-Type':'text/plain; charset=utf-8', 'Content-Length':'90000', 'X-Yunjian-Digest':'b'*64}) as head:
            # A different draft and supplied target must not affect a read-only shortcut.
            result = self.act('lan-link', ids=[], host='192.168.4.10', origin='https://wrong.invalid')
            expected = 'http://192.168.20.5:18440/' + self.published['key'] + '/Yunjian.yaml'
            self.assertEqual(result, dict(available=True, mode='bundle', url=expected, sources=3, lines=3))
            head.assert_called_once_with(expected)
            self.remote.assert_called_once_with(self.target, 'link', expected=self.published['id'],
                                                prior_version=self.published['version'], bundle=True)
            self.assertEqual(self.act('settings'), settings)
            self.published['version'] = '0'*16
            with self.assertRaisesRegex(PanelError, '发布记录不同'):
                self.act('lan-link')
            self.assertEqual(head.call_count, 1)

    def test_lan_shortcut_does_not_offer_broken_downloads(self):
        address = 'http://192.168.20.5:18440/'+'a'*48+'/Yunjian.yaml'
        with patch.object(nas.requests, 'Session') as session:
            client = session.return_value.__enter__.return_value
            head = client.head.return_value.__enter__.return_value
            head.headers = {'Content-Type':'text/plain', 'Content-Length':'300'}
            head.status_code = 200
            nas.check_lan_link(address, bundle=False)
            with self.assertRaises(PanelError):
                nas.check_lan_link(address, bundle=True)
            head.headers['X-Yunjian-Digest'] = 'b'*64
            for status, kind in ((302,'text/plain'), (503,'text/plain'), (200,'text/html')):
                head.status_code = status
                head.headers['Content-Type'] = kind
                with self.assertRaises(PanelError):
                    nas.check_lan_link(address, bundle=True)
            client.head.side_effect = nas.requests.Timeout(address)
            with self.assertRaises(PanelError) as error:
                nas.check_lan_link(address, bundle=True)
            self.assertNotIn(address, str(error.exception))
            self.assertFalse(client.trust_env)
            self.assertFalse(client.head.call_args.kwargs['allow_redirects'])
            client.get.assert_not_called()

    def test_https_and_combined_publish_keep_revision_for_following_targets(self):
        result = self.act('publish', origin='https://config.example.invalid:443/', ids=self.ids[::-1])
        self.assertTrue(result['url'].startswith('https://config.example.invalid:443/'))
        self.assertEqual(self.feature.run({})['revision'], self.view['revision'])
        with self.assertRaisesRegex(PanelError, '旧链接'):
            self.act('publish')
        self.assertEqual(self.remote.call_count, 1)

    def test_remote_script_does_not_touch_the_vpn(self):
        request = dict(action='publish', version='1234567890abcdef', config="name $(echo PRIVATE)\nYUNJIAN_NODE\n")
        script = nas.script(self.target, request).decode()
        self.assertIn('--publish 192.168.20.5:18438:8080', script)
        self.assertIn('--user 65534:65534', script)
        self.assertEqual(script.count('\nYUNJIAN_NODE\n'), 1)
        self.assertNotIn('PRIVATE', script.split("<<'YUNJIAN_NODE'")[0])
        self.assertEqual([line.strip() for line in script.splitlines() if ' proxy' in line and 'inspect' in line],
                         ['image=$("$d" inspect --type container -f \'{{.Image}}\' proxy) || issue image'])
        self.assertNotIn('restart proxy', script)
        self.assertNotIn('exec -i proxy', script)

    def use_remote_profiles(self):
        for item in self.f.records['items'][1:]:
            item.update(type='remote', url='https://private.invalid/'+item['uid'])
        (self.f.root/'profiles.yaml').write_text(json.dumps(self.f.records), encoding='utf8')
        self.f.sub.scan()
        self.ids = [n['id'] for n in self.f.sub.nodes()]
        self.feature.run(dict(action='save', revision=self.feature.run({})['revision'], ids=self.ids))
        self.view = self.feature.run({})

    def test_bundle_uses_read_only_cache_and_separate_url_with_no_secrets_in_state(self):
        self.use_remote_profiles()
        self.published['bundle'] = dict(counts=[45,34,43], absent=[1], skipped=2, sha256='e'*64, length=98000)
        with patch.object(nas, 'check_bundle') as head:
            result = self.act('publish', mode='bundle', includeNodes=True)
            self.assertTrue(result['published']['verified'])
            self.assertEqual(result['published']['count'], 122)
            self.assertEqual(result['published']['absent'], [1])
            self.assertEqual(result['published']['names'], ['日本 01（订阅1）','日本 01（订阅2）','日本 01（订阅3）'])
            self.assertEqual(result['url'], 'http://192.168.20.5:18440/'+'a'*48+'/Yunjian.yaml')
            head.assert_called_once_with(result['url'], self.published['bundle'])
            self.download.assert_not_called()
            plan = self.remote.call_args.kwargs['config']
            self.assertEqual(len(plan['sources']), 3)
            script = nas.script(self.target, dict(action='publish',config=plan), bundle=True).decode()
            self.assertIn('dst=/providers,readonly',script)
            self.assertIn('--publish 192.168.20.5:18440:8080',script)
            self.assertNotIn('restart proxy',script)
            for private in ('private.invalid', 'local-test-secret', self.published['key']):
                self.assertNotIn(private,script)
                self.assertNotIn(private,json.dumps(self.act('settings')))
            self.published.update(version=result['published']['version'])
            self.assertEqual(self.act('link'),dict(current=True,url=result['url']))
            self.assertTrue(self.remote.call_args.kwargs['bundle'])
            self.assertEqual(self.act('publish',mode='bundle',ids=self.ids[::-1])['url'],result['url'])
            with self.assertRaisesRegex(PanelError,'旧链接'):
                self.act('publish')
            self.remote.return_value = dict(revoked=True)
            self.assertTrue(self.act('revoke')['revoked'])
            self.assertTrue(self.remote.call_args.kwargs['bundle'])

    def test_node_bearing_link_requires_explicit_choice_and_new_scope_cannot_silently_expand(self):
        self.use_remote_profiles()
        with self.assertRaisesRegex(PanelError,'核对'):
            self.act('publish',mode='bundle')
        for action in ('preview','export'):
            with self.assertRaisesRegex(PanelError,'不能预览'):
                self.act(action,mode='bundle')
        self.remote.assert_not_called()
        self.published['bundle'] = dict(counts=[2,3], absent=[], skipped=0, sha256='1'*64, length=1020)
        with patch.object(nas,'check_bundle',side_effect=PanelError('下载地址未核对通过')):
            result = self.act('publish',mode='bundle',ids=self.ids[:2],includeNodes=True)
            self.assertFalse(result['published']['verified'])
            self.assertIn('未核对通过',result['error'])
        with self.assertRaisesRegex(PanelError,'来源有变化'):
            self.act('publish',mode='bundle')
        self.remote.assert_called_once()

    def test_private_bundle_verification_does_not_fetch_node_body_or_follow_redirects(self):
        address = 'https://test.invalid/'+'a'*48+'/Yunjian.yaml'
        info = dict(sha256='d'*64,length=240)
        with patch.object(nas.requests,'Session') as session:
            client = session.return_value.__enter__.return_value
            head = client.head.return_value.__enter__.return_value
            head.status_code = 200
            head.headers = {'X-Yunjian-Digest':info['sha256'],'Content-Length':'240'}
            nas.check_bundle(address,info)
            self.assertFalse(client.trust_env)
            self.assertFalse(client.head.call_args.kwargs['allow_redirects'])
            client.get.assert_not_called()
            for status,digest in ((200,'bad'),(302,info['sha256'])):
                head.status_code = status
                head.headers['X-Yunjian-Digest'] = digest
                with self.assertRaisesRegex(PanelError,'未核对通过'):
                    nas.check_bundle(address,info)

    def test_invalid_remote_state_and_subprocess_errors_do_not_leak_inputs(self):
        self.publish_mock.stop()
        with patch('shadowrocket_nas.subprocess.run') as run:
            run.return_value = Mock(stdout=b'{"issue":"collision"}')
            with self.assertRaisesRegex(PanelError, '同名容器'):
                nas.remote(self.target, 'publish')
            run.side_effect = subprocess.TimeoutExpired('sensitive', 5)
            with self.assertRaises(PanelError) as error:
                nas.remote(self.target, 'link')
            self.assertNotIn('sensitive', str(error.exception))
            self.assertIn('StrictHostKeyChecking=yes', run.call_args.args[0])
            self.assertNotIn(self.published['key'], str(run.call_args.args))


if __name__ == '__main__':
    unittest.main()
