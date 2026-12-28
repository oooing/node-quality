from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from ai_routes import FILE_MARKER, alias, checked_names, checked_routes, routes_file
from ai_failover import AIFailover, SELECTOR, GROUP, EMPTY, original_script, provider_name
from subscriptions import Subscriptions
from catalog import PanelError
from clash_control import ClashControl
from ai_domains import COMPANY_DOMAINS, DOMAINS, company_for


class DomainScopeTest(unittest.TestCase):
    def test_ai_suffixes_cover_mobile_and_web_without_shared_services(self):
        entries = [name for domains in COMPANY_DOMAINS.values() for name in domains]
        self.assertEqual(entries, DOMAINS)
        for name in entries:
            self.assertRegex(name, r'^[a-z0-9-]+(?:\.[a-z0-9-]+)+$')

        def matches(host):
            return [name for name in DOMAINS if host == name or host.endswith('.' + name)]

        for company, hosts in {
            'Meta': ['hatch.metaaivm.com', 'graph.meta.ai', 'hatch-api.meta.ai', 'muse.ai'],
            'OpenAI': ['api.openai.com', 'ws.chatgpt.com', 'cdn.openaimerge.com'],
            'Anthropic': ['api.anthropic.com', 'claude.ai', 'files.claudemcpcontent.com'],
            'Google': ['gemini.google.com', 'us-east4-aiplatform.googleapis.com',
                       'generativelanguage.googleapis.com', 'notebooklm-pa.googleapis.com'],
        }.items():
            for host in hosts:
                self.assertEqual(len(matches(host)), 1, host)
                self.assertEqual(company_for(host), company)
        for host in ('notmetaaivm.com', 'metaaivm.com.example.org', 'www.facebook.com',
                     'graph.facebook.com', 'scontent.fbcdn.net', 'www.instagram.com',
                     'www.google.com', 'mail.google.com', 'accounts.google.com', 'maps.googleapis.com',
                     'www.gstatic.com', 'storage.googleapis.com', 'www.youtube.com',
                     'example.auth0.com', 'challenges.cloudflare.com', 'example.livekit.cloud'):
            self.assertFalse(matches(host), host)


class Fixture:
    def __init__(self, root):
        self.root = root
        profiles = root / 'profiles'
        profiles.mkdir(parents=True)
        self.script = profiles / 'custom.js'
        self.original = b'// Define main function (script entry)\r\nfunction main(config, profileName) { return config; }\r\n'
        self.script.write_bytes(self.original)
        self.records = {'current':'first', 'items':[{'uid':'Script', 'type':'script','file':'custom.js'}]}
        for i, uid in enumerate(('first','second','third')):
            self.records['items'].append({'uid':uid, 'type':'local','file':uid+'.yaml','name':'订阅'+str(i+1),
                                          'option':{'script':'script'+uid}})
            proxy = {'name':'日本 01', 'type':'trojan', 'password':'local-test-secret', 'port':440+i, 'server':'example.invalid'}
            (profiles/(uid+'.yaml')).write_text(json.dumps({'proxies':[proxy]}), encoding='utf8')
        (root/'profiles.yaml').write_text(json.dumps(self.records), encoding='utf8')
        self.rules = ['DOMAIN,example.invalid,'+SELECTOR,'DOMAIN,local.invalid,DIRECT',
                      'DOMAIN,ad.invalid,REJECT','IP-CIDR,127.0.0.0/8,DIRECT,no-resolve','MATCH,普通代理']
        (root/'clash-verge.yaml').write_text(json.dumps({'rules':self.rules}),encoding='utf8')
        self.sub = Subscriptions(root/'app', roots=[root])
        self.nodes = self.sub.nodes()
        self.calls = []
        self.updates = []
        self.reject_next = False
        self.groups = {SELECTOR:{'type':'Selector','all':['原线路'],'now':'原线路'}}
        self.groups['普通代理'] = {'type':'Selector','all':['自动选择','DIRECT'],'now':'自动选择'}
        self.control = ClashControl(self.sub,lambda config:self,self.select)
        self.feature = AIFailover(root/'app',self.control)

    def request(self, method, path):
        if path.startswith('/providers/proxies/'):
            assert path == '/providers/proxies/' + quote(provider_name(self.file))
            if method == 'PUT':
                self.updates.append(path)
                if self.reject_next:
                    self.reject_next = False
                    raise PanelError('模拟更新失败')
                names = checked_names(self.file.read_bytes())
                self.groups[GROUP].update(all=names, now=names[0])
                return
            assert method == 'GET'
            return {'vehicleType':'File','proxies':[{'name':k} for k in self.groups[GROUP]['all']]}
        assert method == 'GET'
        if path == '/rules':
            script = self.script.read_bytes()
            extra = [dict(type='DomainSuffix', payload=domain, proxy=SELECTOR)
                     for domain in DOMAINS if ('DOMAIN-SUFFIX,'+domain+',').encode() in script]
            return {'rules': extra + [dict(type='Domain', payload='example.invalid', proxy=SELECTOR),
                              dict(type='DomainSuffix', payload='claude.ai', proxy=SELECTOR),
                              dict(type='Domain', payload='private.invalid', proxy='DIRECT')]}
        if path == '/proxies/' + quote(GROUP):
            return self.groups[GROUP]
        return {'/configs':{'mode':'rule'},'/proxies':{'proxies':self.groups}}[path]

    def select(self, profile, name, option, controller):
        assert name == SELECTOR and option == GROUP
        self.calls.append(option)
        self.groups[name]['now'] = option
        return {'persisted':True}

    def load(self, nodes):
        self.file = next(self.root.glob('yunjian-ai-*.yaml'))
        key = provider_name(self.file)
        config = {'rules':self.rules,
                  'proxy-providers':{key:{'type':'file', 'path':'./'+self.file.name}},
                  'proxy-groups':[{'name':GROUP, 'use':[key]}]}
        (self.root/'clash-verge.yaml').write_text(json.dumps(config),encoding='utf8')
        self.groups[SELECTOR]['all'] = ['原线路', GROUP]
        self.groups[GROUP] = {'type':'Fallback','all':[alias(n) for n in nodes], 'now':alias(nodes[0])}


class TestAI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.f = Fixture(Path(temp.name))
        self.ids = [node['id'] for node in self.f.nodes]

    def act(self, action='view', **data):
        rev = self.f.feature.run({})['revision']
        return self.f.feature.run(dict(action=action, revision=rev, **data))

    def test_first_publish_failure_restores_original_files(self):
        f = self.f
        f.control.selection_runner = Mock()
        f.control.selection_runner.reactivate.side_effect = PanelError('模拟重载失败')
        with self.assertRaisesRegex(PanelError, '已还原'):
            self.act('publish', ids=self.ids, confirm=True, reactivate=True)
        self.assertEqual(f.script.read_bytes(), f.original)
        self.assertFalse((f.root/'yunjian-ai-global.yaml').exists())
        self.assertEqual(f.groups[SELECTOR]['now'], '原线路')

    def test_version_restore_roundtrip_and_guard(self):
        f = self.f
        self.act('save', ids=self.ids)
        self.act('install', unified=True, confirm=True)
        file = next(f.root.glob('yunjian-ai-*.yaml'))
        def reload(target=None):
            if f.script.read_bytes() == f.original:
                f.groups.pop(GROUP)
                f.groups[SELECTOR].update(now='新线路', all=['新线路','原线路'])
                f.groups['普通代理'].update(now='DIRECT', all=['自动选择','DIRECT'])
                (f.root/'clash-verge.yaml').write_text(json.dumps({'rules':f.rules}), encoding='utf8')
            else:
                f.load(f.nodes)
                for name in (SELECTOR, '普通代理'):
                    f.groups[name].update(now=GROUP, all=[GROUP])
        def select(profile, name, option, controller):
            f.groups[name]['now'] = option
            return {'persisted':True}
        f.control.selection_runner = Mock(side_effect=select)
        f.control.selection_runner.reactivate.side_effect = reload
        reload()
        listing = self.act('history')
        original = listing['default']
        self.assertEqual(original, listing['versions'][0]['id'])
        self.assertNotIn('local-test-secret', next((f.root/'app').glob('clash-versions*')).read_text('utf8'))
        with self.assertRaises(PanelError):
            self.act('restore', version=original, stamp=listing['stamp'])
        before = f.script.read_bytes()
        renamed = self.act('rename', version=original, stamp=listing['stamp'], name='初始')
        with self.assertRaises(PanelError):
            self.act('restore', version=original, stamp=listing['stamp'], confirm=True)
        self.assertEqual(f.script.read_bytes(), before)
        self.assertFalse(f.control.selection_runner.reactivate.called)
        self.act('restore', version=original, stamp=renamed['stamp'], confirm=True)
        self.assertEqual(f.script.read_bytes(), f.original)
        self.assertEqual(f.groups[SELECTOR]['now'], '原线路')
        self.assertEqual(f.groups['普通代理']['now'], '自动选择')
        self.assertFalse(file.exists())
        f.feature = AIFailover(f.root/'app', f.control)
        listing = self.act('history')
        self.assertEqual(listing['versions'][1]['name'], '初始')
        last = listing['versions'][0]['id']
        listing = self.act('set-default', stamp=listing['stamp'], version=last)
        self.assertEqual(listing['default'], last)
        self.act('restore', version=last, stamp=listing['stamp'], confirm=True)
        self.assertTrue(self.act()['sharedLive'])
        self.assertEqual(f.script.read_bytes(), before)
        self.assertEqual(self.act()['ids'], self.ids)

    def test_wrong_profile_or_failed_reload_does_not_replace_clash_files(self):
        f = self.f
        self.act('save', ids=self.ids)
        self.act('install', confirm=True)
        f.load(f.nodes)
        snapshot = f.script.read_bytes(), f.file.read_bytes()
        self.switch_profile('second')
        listing = self.act('history')
        with self.assertRaisesRegex(PanelError,'切回'):
            self.act('restore', version=listing['default'], stamp=listing['stamp'], confirm=True)
        self.switch_profile('first')
        f.control.selection_runner = Mock()
        f.control.selection_runner.reactivate.side_effect = PanelError('timeout')
        listing = self.act('history')
        with self.assertRaisesRegex(PanelError,'加载未确认'):
            self.act('restore', version=listing['default'], stamp=listing['stamp'], confirm=True)
        self.assertEqual(snapshot, (f.script.read_bytes(), f.file.read_bytes()))
        f.control.selection_runner.assert_not_called()

    def test_right_click_builds_draft_without_controller_or_selector(self):
        self.f.control.controller_factory = lambda config: self.fail('Draft contacted Clash')
        def append(key):
            preview = self.f.feature.run({'action':'preview','node_id':key})
            self.f.feature.run(dict(action='append',node_id=key,revision=preview['revision']))
            return preview
        first = append(self.ids[1])
        draft = next((self.f.root/'app').glob('ai-*.json'))
        self.assertEqual(json.loads(draft.read_bytes()),[self.ids[1]])
        with self.assertRaises(PanelError):
            append(self.ids[1])
        with self.assertRaises(PanelError):
            self.f.feature.run(dict(action='append',revision=first['revision'],node_id=self.ids[2]))
        self.assertEqual(append(self.ids[0])['role'],'备用 1')
        self.assertEqual(json.loads(draft.read_bytes()),[self.ids[1],self.ids[0]])
        self.assertEqual(self.f.script.read_bytes(),self.f.original)
        self.assertFalse(self.f.calls or self.f.updates)

    def test_removing_last_backups_only_edits_draft(self):
        self.act('save', ids=self.ids)
        self.act('install', confirm=True)
        self.f.load(self.f.nodes)
        published = self.f.file.read_bytes()
        for remaining in [self.ids[1:2], []]:
            self.act('save', ids=remaining)
            self.assertEqual(self.act()['ids'], remaining)
            with self.assertRaises(PanelError):
                self.act('apply', ids=remaining, confirm=True)
            self.assertEqual(self.f.file.read_bytes(), published)
        self.assertFalse(self.f.calls or self.f.updates)

    def test_cross_profile_order_and_explicit_activation(self):
        self.assertNotIn('local-test-secret', json.dumps(self.act()))
        self.act('save', ids=self.ids[::-1])
        self.assertEqual(self.f.original,self.f.script.read_bytes())
        self.assertEqual(self.ids[::-1], AIFailover(self.f.root/'app', self.f.control).run({})['ids'])
        with self.assertRaises(PanelError):
            self.act('install')
        self.act('install', confirm=True)
        self.assertEqual(original_script(self.f.script.read_bytes()),self.f.original)
        with self.assertRaises(PanelError):
            self.act('activate',confirm=True)
        self.f.load(self.f.nodes)
        self.assertTrue(self.act()['reason'])
        self.f.load(self.f.nodes[::-1])
        self.assertTrue(self.act()['loaded'])
        self.assertFalse(self.f.calls)
        with self.assertRaises(PanelError):
            self.act('activate')
        self.act('activate',confirm=True)
        self.assertTrue(self.act()['active'])
        self.assertEqual(self.act()['current_id'],self.ids[2])
        with self.assertRaises(PanelError):
            self.act('remove',confirm=True)
        self.f.groups[SELECTOR]['now'] = '原线路'
        with self.assertRaises(PanelError):
            self.act('remove', confirm=True)
        self.act('disable', confirm=True)
        self.act('remove',confirm=True)
        self.assertEqual(self.f.script.read_bytes(),self.f.original)
        self.assertFalse(self.f.file.exists())

    def test_readable_labels_and_duplicate_names_keep_identity(self):
        lines = [dict(n, profile_name='SDK DNS') for n in self.f.nodes[:2]]
        routes = checked_routes(routes_file(lines))
        self.assertEqual([r.key for r in routes], self.ids[:2])
        self.assertEqual([r.proxy['name'] for r in routes], ['日本 01（SDK DNS）', '日本 01（SDK DNS） #2'])

    def test_legacy_labels_are_read_only_until_apply(self):
        f = self.f
        self.act('save', ids=self.ids)
        self.act('install', confirm=True)
        f.load(f.nodes)
        names = [f'云鉴·{n["id"]}·{n["fingerprint"][:10]}·{n["name"]}' for n in f.nodes]
        body = json.dumps({'proxies': [dict(n['config'], name=name)
                                      for n, name in zip(f.nodes, names)]}).encode()
        legacy = FILE_MARKER + hashlib.sha256(body).hexdigest().encode() + b'\n' + body
        f.file.write_bytes(legacy)
        f.groups[GROUP].update(all=names, now=names[1])
        f.groups[SELECTOR]['now'] = GROUP
        f.feature.reconcile()
        view = self.act()
        self.assertEqual(view['current_id'], self.ids[1])
        self.assertTrue(view['renameOnly'])
        self.act('history')
        self.assertEqual(f.file.read_bytes(), legacy)
        self.assertFalse(f.updates)
        self.act('apply', ids=self.ids, confirm=True)
        self.assertEqual(f.groups[GROUP]['all'], ['日本 01（订阅1）', '日本 01（订阅2）', '日本 01（订阅3）'])
        self.assertTrue(self.act()['loaded'])
        self.assertFalse(f.calls)

    def test_service_reload_requires_confirmation_and_preserves_plan_on_error(self):
        f = self.f
        self.act('save', ids=self.ids)
        self.act('install', confirm=True)
        f.load(f.nodes)
        f.uses_service_bundle = True
        runner = f.control.selection_runner = Mock()
        old = f.file.read_bytes()
        self.assertTrue(self.act()['requiresReactivation'])
        with self.assertRaisesRegex(PanelError, '确认'):
            self.act('apply', ids=self.ids[::-1], confirm=True)
        runner.reactivate.assert_not_called()
        self.assertEqual(f.file.read_bytes(), old)
        runner.reactivate.side_effect = PanelError('模拟激活失败')
        with self.assertRaisesRegex(PanelError, '已还原本地清单'):
            self.act('apply', ids=self.ids[::-1], confirm=True, reactivate=True)
        runner.reactivate.assert_called_once()
        runner.assert_not_called()
        self.assertFalse(f.updates)
        self.assertEqual(f.file.read_bytes(), old)
        self.assertEqual(self.act()['ids'], self.ids)

    def test_subscription_rotation_survives_cached_id_change_and_independent_draft(self):
        f = self.f
        self.act('save', ids=self.ids)
        self.act('install', confirm=True)
        f.load(f.nodes)
        self.act('save', ids=self.ids[::-1])
        updated = dict(f.nodes[1]['config'], server='replacement.invalid', port=8080,
                       sni='replacement.invalid', password='new-test-only')
        (f.root/'profiles/second.yaml').write_text(json.dumps({'proxies':[updated]}))
        f.sub.refresh(f.nodes[1]['profile_id'])
        f.feature = AIFailover(f.root/'app', f.control)
        f.feature.reconcile()
        state = self.act()
        self.assertEqual(state['ids'], self.ids[::-1])
        self.assertEqual(state['sync']['state'], 'success')
        routes = checked_routes(f.file.read_bytes())
        self.assertEqual([r.key for r in routes], self.ids)
        self.assertEqual(routes[1].proxy['server'], updated['server'])
        self.assertEqual(routes[0].proxy['server'], 'example.invalid')
        self.assertNotIn('new-test-only', json.dumps(state))
        self.assertNotIn('new-test-only', f.feature.sources.path.read_text('utf8'))
        with self.assertRaisesRegex(PanelError, '已在'):
            self.act('preview', node_id=f.sub.nodes(f.nodes[1]['profile_id'])[0]['id'])
        f.feature.reconcile()
        self.assertEqual(len(f.updates), 1)
        self.assertFalse(f.calls)

    def test_partial_missing_ambiguous_or_renamed_node_is_not_a_deletion(self):
        f = self.f
        self.act('save', ids=self.ids)
        self.act('install', confirm=True)
        f.load(f.nodes)
        original = f.file.read_bytes()
        file = f.root/'profiles/first.yaml'
        proxy = f.nodes[0]['config']
        other = dict(proxy, server='different.invalid')
        for payload in ([], [other, proxy], [dict(proxy, name='possible rename')], [{}]):
            file.write_text(json.dumps({'proxies':payload}))
            f.feature.reconcile()
            self.assertEqual(self.act()['ids'], self.ids)
            self.assertIn(self.act()['sync']['state'], ('pending','error'))
            self.assertEqual(f.file.read_bytes(), original)
        file.write_text(json.dumps({'proxies':[dict(other, name='another node')]}))
        f.feature.reconcile()
        self.assertEqual(self.act()['ids'], self.ids)
        f.feature.sources.missing[self.ids[0]] -= 60
        f.feature.reconcile()
        self.assertEqual(self.act()['ids'], self.ids[1:])
        self.assertEqual([r.key for r in checked_routes(f.file.read_bytes())], self.ids[1:])
        self.assertFalse(f.calls)

    def test_service_does_not_report_old_alias_as_fresh_or_reload(self):
        f = self.f
        self.act('save', ids=self.ids)
        self.act('install', confirm=True)
        f.load(f.nodes)
        f.uses_service_bundle = True
        runner = f.control.selection_runner = Mock()
        before = f.file.read_bytes()
        (f.root/'profiles/first.yaml').write_text(json.dumps({
            'proxies':[dict(f.nodes[0]['config'], server='changed.invalid')]}))
        f.feature.reconcile()
        self.assertNotEqual(before, f.file.read_bytes())
        self.assertTrue(f.feature.pending.exists())
        state = self.act()
        self.assertFalse(state['loaded'])
        self.assertEqual(state['sync']['state'], 'pending')
        original_request = f.request
        def after_reload(method, url):
            response = original_request(method, url)
            if url.startswith('/providers/'):
                response['updatedAt'] = datetime.fromtimestamp(f.file.stat().st_mtime).astimezone().isoformat()
            return response
        f.request = after_reload
        f.feature.reconcile()
        self.assertTrue(self.act()['loaded'])
        self.assertEqual(self.act()['sync']['state'], 'success')
        runner.assert_not_called()
        runner.reactivate.assert_not_called()
        self.assertFalse(f.updates)

    def test_hot_apply_and_rollback(self):
        self.act('save',ids=self.ids)
        self.act('install',confirm=True)
        self.f.load(self.f.nodes)
        self.act('activate',confirm=True)
        script = self.f.script.read_bytes()
        self.act('apply',ids=self.ids[::-1],confirm=True)
        self.assertEqual(self.act()['current_id'], self.ids[-1])
        self.assertEqual(self.act()['ids'],self.ids[::-1])
        self.assertEqual(len(self.f.updates),1)
        old = self.f.file.read_bytes()
        self.f.reject_next = True
        with self.assertRaisesRegex(PanelError,'已恢复'):
            self.act('apply',ids=self.ids,confirm=True)
        self.assertEqual(self.f.file.read_bytes(),old)
        self.assertEqual(self.f.script.read_bytes(),script)
        self.assertEqual(self.act()['ids'],self.ids[::-1])
        self.assertTrue(self.act()['loaded'])
        self.assertEqual(self.f.calls,[GROUP])
        self.assertEqual(len(self.f.updates),3)

    def test_apply_retries_stale_provider_once_then_verifies_order(self):
        f = self.f
        self.act('save', ids=self.ids)
        self.act('install', confirm=True)
        f.load(f.nodes)
        original = f.request
        puts = []

        def stale_once(method, path):
            if method == 'PUT':
                puts.append(path)
                if len(puts) == 1:
                    return
            return original(method, path)

        f.request = stale_once
        self.act('apply', ids=self.ids[::-1], confirm=True)
        self.assertEqual(puts, ['/providers/proxies/' + quote(provider_name(f.file))] * 2)
        self.assertEqual(self.act()['ids'], self.ids[::-1])
        self.assertTrue(self.act()['loaded'])
        self.assertFalse(f.calls)

    def test_group_timeout_keeps_active_route_and_reports_specific_reason(self):
        f = self.f
        self.act('save', ids=self.ids)
        self.act('install', confirm=True)
        f.load(f.nodes)
        f.groups[SELECTOR]['now'] = GROUP
        old = f.file.read_bytes()
        original = f.request

        def stale_group(method, path):
            if path.startswith('/providers/proxies/'):
                if method == 'PUT':
                    f.updates.append(path)
                    return
                names = checked_names(f.file.read_bytes())
                return {'vehicleType':'File', 'proxies':[{'name':k} for k in names]}
            return original(method, path)

        f.request = stale_group
        with patch('ai_failover.time.monotonic', side_effect=[0, 2, 9, 10]), patch('ai_failover.time.sleep'):
            with self.assertRaisesRegex(PanelError, '主备组.*未同步。已恢复原主备顺序'):
                self.act('apply', ids=self.ids[::-1], confirm=True)
        self.assertEqual(len(f.updates), 2)  # initial request and rollback only
        self.assertEqual(old, f.file.read_bytes())
        self.assertTrue(self.act()['active'])
        self.assertEqual(self.act()['current_id'], self.ids[0])
        self.assertFalse(f.calls)

    def test_unify_explicit_and_reversible(self):
        self.act('save',ids=self.ids)
        with self.assertRaises(PanelError):
            self.act('install', unified=True)
        self.assertEqual(self.f.script.read_bytes(),self.f.original)
        self.act('install', unified=True, confirm=True)
        self.assertTrue(self.act()['unified'])
        self.assertFalse(self.act()['sharedLive'])
        self.f.load(self.f.nodes)
        self.f.groups[SELECTOR].update(now=GROUP,all=[GROUP])
        self.f.groups['普通代理'].update(now=GROUP,all=[GROUP])
        self.assertTrue(self.act()['sharedLive'])
        self.assertTrue(self.act()['active'])
        with self.assertRaises(PanelError):
            self.act('separate')
        self.act('separate', confirm=True)
        prior = self.f.script.read_bytes()
        self.assertFalse(self.act()['unified'])
        self.assertTrue(self.act()['sharedLive'])
        self.f.groups['普通代理'].update(now='自动选择',all=['自动选择','DIRECT'])
        self.assertFalse(self.act()['sharedLive'])
        with self.assertRaises(PanelError):
            self.act('unify')
        self.f.groups['普通代理']['type']='URLTest'
        with self.assertRaisesRegex(PanelError,'无法统一'):
            self.act('unify',confirm=True)
        self.assertEqual(self.f.script.read_bytes(),prior)
        self.assertFalse(self.f.calls or self.f.updates)

    def switch_profile(self, uid):
        self.f.records['current'] = uid
        (self.f.root/'profiles.yaml').write_text(json.dumps(self.f.records), encoding='utf8')
        self.f.sub.scan()

    def test_global_draft_migration_and_switch(self):
        for i in (0, 1):
            old = self.f.root/'app'/('ai-' + self.f.nodes[i]['profile_id'] + '.json')
            old.write_text(json.dumps(self.ids[i:]))
        first = self.act()
        self.assertEqual(first['ids'], self.ids)
        self.switch_profile('second')
        self.assertEqual(self.act()['ids'], self.ids)
        with self.assertRaises(PanelError):
            self.f.feature.run(dict(action='install',confirm=True,revision=first['revision']))
        self.act('save',ids=self.ids[::-1])
        self.switch_profile('third')
        self.assertEqual(self.act()['ids'], self.ids[::-1])
        self.assertFalse(self.f.calls or self.f.updates)

    def test_source_removal_prunes_live_order_and_separate_draft(self):
        self.act('save',ids=self.ids)
        self.act('install',confirm=True)
        self.f.load(self.f.nodes)
        self.act('activate',confirm=True)
        self.act('save',ids=self.ids[::-1])
        self.f.records['items'] = [p for p in self.f.records['items'] if p['uid']!='second']
        self.switch_profile('third')
        self.f.feature.reconcile()
        self.assertEqual(self.act()['ids'], [self.ids[2],self.ids[0]])
        self.assertEqual(self.f.groups[GROUP]['all'],[alias(self.f.nodes[i]) for i in (0,2)])
        self.f.sub.remove(self.f.nodes[0]['profile_id'])
        self.f.reject_next = True
        with self.assertRaises(PanelError):
            self.f.feature.reconcile()
        self.assertTrue(self.f.feature.pending.exists())
        self.f.feature.reconcile()
        self.assertFalse(self.f.feature.pending.exists())
        self.assertEqual(self.act()['current_id'], self.ids[2])
        self.f.sub.remove(self.f.nodes[2]['profile_id'])
        self.f.feature.reconcile()
        self.assertEqual(self.act()['ids'],[])
        self.assertEqual(self.f.groups[GROUP]['all'],[EMPTY])
        self.assertNotIn(b'local-test-secret', self.f.file.read_bytes())
        self.assertEqual(self.f.calls,[GROUP])

    def test_original_global_script_roundtrip_and_activation_error(self):
        original = b'\xef\xbb\xbf' + ('function main(config) { config.test = "AI-固定节点"; return config; }').encode()
        self.f.script.write_bytes(original)
        self.act('save',ids=self.ids)
        self.act('install',confirm=True)
        self.f.load(self.f.nodes)
        self.f.control.selection_runner = lambda *args: {'persisted':False}
        with self.assertRaises(PanelError):
            self.act('activate',confirm=True)
        self.assertFalse(self.act()['enabled'])
        self.f.control.selection_runner = self.f.select
        self.act('activate',confirm=True)
        self.assertTrue(self.act()['enabled'])
        self.act('disable',confirm=True)
        self.assertFalse(self.act()['enabled'])
        self.f.groups[SELECTOR]['now'] = '原线路'
        self.act('remove',confirm=True)
        self.assertEqual(self.f.script.read_bytes(),original)

    def test_no_apply_before_load_or_after_external_edit(self):
        self.act('save',ids=self.ids)
        self.act('install',confirm=True)
        with self.assertRaises(PanelError):
            self.act('apply',ids=self.ids[::-1],confirm=True)
        self.f.load(self.f.nodes)
        self.f.file.write_bytes(b'external edit')
        with self.assertRaises(PanelError):
            self.act('apply',ids=self.ids[::-1],confirm=True)
        self.assertEqual(self.f.file.read_bytes(),b'external edit')
        self.assertFalse(self.f.updates)

    def test_protect_custom_script_and_invalid_selections(self):
        for ids in ([self.ids[0]], [self.ids[0]]*2, ['missing', self.ids[1]]):
            with self.assertRaises(PanelError):
                self.act('save', ids=ids)
        self.act('save',ids=self.ids)
        old = self.act()['revision']
        self.f.script.write_bytes(b'function main(config) { config.foo = 1; return config; }')
        with self.assertRaises(PanelError):
            self.f.feature.run(dict(action='install',revision=old,confirm=True))
        with self.assertRaises(PanelError):
            self.act('install',confirm=True)
        self.assertIn(b'foo',self.f.script.read_bytes())
        self.assertFalse(self.f.calls)

    def test_changed_credentials_or_missing_line_cannot_activate(self):
        self.act('save',ids=self.ids)
        self.act('install',confirm=True)
        self.f.load(self.f.nodes)
        self.f.sub.items[self.f.nodes[0]['profile_id']]['nodes'][0]['fingerprint']='changed'
        self.assertFalse(self.act()['loaded'])
        self.f.sub.items[self.f.nodes[0]['profile_id']]['source_missing']=True
        with self.assertRaises(PanelError):
            self.act('install',confirm=True)
        with self.assertRaises(PanelError):
            self.act('activate',confirm=True)
        self.assertFalse(self.f.calls)
