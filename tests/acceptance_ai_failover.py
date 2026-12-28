"""Exercise the generated extension on a separate Mihomo, using loopback only."""
import hashlib
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import quote

import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from ai_routes import FILE_MARKER, alias
from ai_domains import DOMAINS
from ai_failover import GROUP, SELECTOR, EMPTY, provider_name, render
from clash_control import LocalController
from test_ai_failover import Fixture
from subscriptions import extract_nodes


class Proxy(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_CONNECT(self):
        if self.server.online:
            self.send_response(200)
            self.end_headers()
            self.handle_one_request()

    def do_GET(self):
        if self.server.online:
            self.send_response(204)
            self.send_header('X-Route', self.server.label)
            self.end_headers()


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


class Echo(socketserver.BaseRequestHandler):
    def handle(self):
        while data := self.request.recv(256):
            self.request.sendall(data)


def check(lines, folder, echo):
    fixture = Fixture(folder)
    for profile, line in zip(fixture.sub.items.values(), lines):
        profile['nodes'] = [line]
    ids = [n['id'] for n in lines]
    def act(action='view', **data):
        rev = fixture.feature.run({})['revision']
        return fixture.feature.run(dict(action=action, revision=rev, confirm=True, **data))
    act('save', ids=ids)
    fixture.groups[SELECTOR].update(now='DIRECT', all=['DIRECT'])
    act('install')
    path = next(folder.glob('yunjian-ai-*.yaml'))
    base = {'proxies': [], 'proxy-groups': [{'name': SELECTOR, 'type': 'select', 'proxies': ['DIRECT']}],
            'rules': [f'DST-PORT,{echo},常用线路','MATCH,' + SELECTOR]}
    program = fixture.script.read_bytes() + b'\nconsole.log(JSON.stringify(main(' + json.dumps(base).encode() + b')));'
    config = json.loads(subprocess.check_output(['node', '-'], input=program))
    assert config['rules'] == base['rules']
    ai_rules = ['DOMAIN-SUFFIX,' + domain + ',' + SELECTOR for domain in DOMAINS]
    assert config['proxy-groups'][0]['proxies'] == ['DIRECT', GROUP]
    url = 'http://127.0.0.1:1/test'
    config['proxy-groups'].append({'name':'常用线路','type':'select','proxies':['DIRECT','REJECT']})
    check_cfg = config['proxy-providers'][provider_name(path)]['health-check']
    assert check_cfg['interval'] == 60 and not check_cfg['lazy']
    check_cfg.update(url=url, interval=1, timeout=400)
    config['proxy-groups'][1]['url'] = url
    address = '127.0.0.1:' + str(port())
    config.update({'external-controller': address, 'port': port(), 'allow-lan': False, 'ipv6': False,
                   'profile': {'store-selected': False}})
    for file in ('config.yaml', 'clash-verge.yaml'):
        (folder/file).write_text(yaml.safe_dump(config, allow_unicode=True), encoding='utf8')
    engine = Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'resources/engine/mihomo.exe'
    log = folder/'core.log'
    with log.open('wb') as output:
        proc = subprocess.Popen([str(engine), '-d', str(folder)], stdout=output,
                                stderr=subprocess.STDOUT, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    try:
        with requests.Session() as session:
            session.trust_env = False
            endpoint = 'http://' + address + '/proxies'
            for _ in range(80):
                if proc.poll() is not None:
                    raise AssertionError(log.read_text(errors='replace')[-650:])
                try:
                    if session.get(endpoint, timeout=.3).ok:
                        break
                except requests.RequestException:
                    time.sleep(.1)
            groups = session.get(endpoint, timeout=2).json()['proxies']
            assert groups[SELECTOR]['now'] == 'DIRECT'
            assert groups[GROUP]['all'] == [alias(n) for n in lines], groups[GROUP]
            session.put(endpoint + '/' + quote(SELECTOR), json={'name': GROUP}, timeout=2).raise_for_status()
            fixture.control.controller_factory = LocalController
            assert act().get('ready'), act().get('reason')
            # Only this disposable core accepts direct reloads. The desktop uses
            # Verge's "Reactivate Profiles" command and official selector UI.
            staging = False

            class IsolatedVerge:
                def reactivate(self, target):
                    assert Path(target['source_root']) == folder
                    script = fixture.script.read_bytes()
                    program = script + b'\nconsole.log(JSON.stringify(main(' + json.dumps(base).encode() + b')));'
                    restored = json.loads(subprocess.check_output(['node','-'],input=program))
                    restored['proxy-groups'].append(config['proxy-groups'][2])
                    for key in ('external-controller','port','allow-lan','ipv6','profile'):
                        restored[key] = config[key]
                    if GROUP in [g['name'] for g in restored['proxy-groups']]:
                        restored['proxy-providers'] = config['proxy-providers']
                        restored['proxy-groups'][1]['url'] = url
                    expected = base['rules'][:1] + ai_rules + base['rules'][1:]
                    assert restored['rules'] == (expected if restored['proxy-groups'][0]['proxies']==[GROUP] else base['rules'])
                    (folder/'clash-verge.yaml').write_text(yaml.safe_dump(restored, allow_unicode=True), encoding='utf8')
                    if staging:
                        # Service mode copies local assets into a distinct runtime.
                        runtime = folder/'runtime'
                        runtime.mkdir(exist_ok=True)
                        (runtime/path.name).write_bytes(path.read_bytes())
                        restored = json.loads(json.dumps(restored))
                        restored['proxy-providers'][provider_name(path)]['path'] = './runtime/' + path.name
                    (folder/'config.yaml').write_text(yaml.safe_dump(restored, allow_unicode=True), encoding='utf8')
                    session.put('http://' + address + '/configs', json={'path':str(folder/'config.yaml')}, timeout=4).raise_for_status()

                def __call__(self, target, name, option, controller):
                    assert name == SELECTOR
                    session.put(endpoint + '/' + quote(name), json={'name':option}, timeout=2).raise_for_status()
                    return {'persisted':True}

            fixture.control.selection_runner = IsolatedVerge()
            history = act('history')
            act('restore', version=history['default'], stamp=history['stamp'])
            assert fixture.script.read_bytes() == fixture.original and not path.exists()
            assert act()['current'] == 'DIRECT' and not act()['installed']
            history = act('history')
            act('restore', version=history['versions'][0]['id'], stamp=history['stamp'])
            assert act()['active'] and act()['loaded']
            print('PASS original and pre-restore versions, rules, selection and provider')
            with socket.create_connection(('127.0.0.1',config['port']),timeout=3) as stream:
                stream.sendall(f'CONNECT 127.0.0.1:{echo} HTTP/1.1\r\nHost: 127.0.0.1:{echo}\r\n\r\n'.encode())
                assert b'200' in stream.recv(2048)
                stream.sendall(b'before')
                assert stream.recv(6)==b'before'
                for order in ([2,0],[1,2,0],[0,1,2]):
                    act('apply',ids=[ids[j] for j in order])
                    assert act()['current_id']==ids[order[0]], act()['current']
                    assert act()['active'] and act()['loaded']
                    stream.sendall(b'after')
                    assert stream.recv(5)==b'after'
                    assert session.get(endpoint,timeout=2).json()['proxies']['常用线路']['now']=='DIRECT'
                    assert session.get(url, proxies={'http':'http://127.0.0.1:'+str(config['port'])},
                                       timeout=2).headers['X-Route']==str(order[0])
                    print('PASS hot order',order,'same non-AI TCP connection')
            for i in (0, 1, 2, 0):
                servers[0].online = i == 0
                servers[1].online = i != 2
                for _ in range(65):
                    group = session.get(endpoint + '/' + quote(GROUP), timeout=1).json()
                    if group['now'] == alias(lines[i]):
                        break
                    time.sleep(.1)
                assert group['now'] == alias(lines[i]), group
                response = session.get(url, proxies={'http': 'http://127.0.0.1:'+str(config['port'])}, timeout=2)
                assert response.headers.get('X-Route') == str(i), response
                print('PASS route', i)
            # Change the profile, including a conflicting saved choice. Only
            # the AI selector is pinned. The ordinary group remains usable.
            fixture.records['current'] = 'second'
            (folder/'profiles.yaml').write_text(json.dumps(fixture.records), encoding='utf8')
            active = render(fixture.original, path, True)
            fixture.script.write_bytes(active)
            second = dict(base)
            second['proxy-groups'] = [dict(base['proxy-groups'][0], proxies=['REJECT', 'DIRECT']),
                                      config['proxy-groups'][2]]
            program = active + b'\nconsole.log(JSON.stringify(main(' + json.dumps(second).encode() + b')));'
            other = json.loads(subprocess.check_output(['node', '-'], input=program))
            assert other['proxy-groups'][0]['proxies'] == [GROUP]
            assert other['proxy-groups'][1] == second['proxy-groups'][1]
            assert other['rules'] == base['rules'][:1] + ai_rules + base['rules'][1:]
            assert act()['ids'] == ids
            # A local-only reload of the disposable core emulates switching subscriptions.
            config['proxy-groups'][0] = other['proxy-groups'][0]
            (folder/'config.yaml').write_text(yaml.safe_dump(config, allow_unicode=True), encoding='utf8')
            session.put('http://' + address + '/configs', json={'path':str(folder/'config.yaml')}, timeout=4).raise_for_status()
            assert act()['current_id'] == ids[0] and act()['active']
            # Reproduce a legacy file with long aliases in the service copy.
            staging = True
            def service_controller(settings):
                controller = LocalController(settings)
                assert controller.base_url == 'http://' + address
                controller.uses_service_bundle = True
                return controller

            fixture.control.controller_factory = service_controller
            expected = path.read_bytes()
            old_names = [f'云鉴·{n["id"]}·{n["fingerprint"][:10]}·{n["name"]}' for n in lines]
            body = json.dumps({'proxies':[dict(n['config'], name=name)
                                           for n, name in zip(lines, old_names)]}).encode()
            legacy = FILE_MARKER + hashlib.sha256(body).hexdigest().encode() + b'\n' + body
            path.write_bytes(legacy)
            fixture.control.selection_runner.reactivate(fixture.feature._target()[0])
            assert act()['renameOnly'] and act()['requiresReactivation']
            path.write_bytes(expected)
            provider_url = 'http://' + address + '/providers/proxies/' + quote(provider_name(path))
            session.put(provider_url, timeout=2).raise_for_status()
            assert [p['name'] for p in session.get(provider_url,timeout=2).json()['proxies']] == old_names
            assert session.get(endpoint,timeout=2).json()['proxies'][GROUP]['all'] == old_names
            path.write_bytes(legacy)
            act('apply', ids=ids, reactivate=True)
            assert act()['loaded'] and act()['active'] and path.read_bytes() == expected
            assert session.get(endpoint,timeout=2).json()['proxies'][GROUP]['all'] == [alias(n) for n in lines]
            act('apply', ids=ids[::-1], reactivate=True)
            assert act()['current_id'] == ids[-1] and act()['loaded']
            staging = False
            fixture.control.controller_factory = LocalController
            fixture.control.selection_runner.reactivate(fixture.feature._target()[0])
            act('apply', ids=ids)
            print('PASS stale service copy, legacy alias migration, service reorder and regular refresh')
            # Both policy groups must reach the same fallback, while direct
            # and rejected requests retain their original rule destinations.
            second['rules'] = ['DOMAIN,blocked.invalid,REJECT', f'DST-PORT,{echo},DIRECT',
                               'DST-PORT,1,'+SELECTOR,'MATCH,常用线路']
            def reload_scope():
                program = fixture.script.read_bytes() + b'\nconsole.log(JSON.stringify(main(' + json.dumps(second).encode() + b')));'
                generated = json.loads(subprocess.check_output(['node','-'],input=program))
                assert generated['rules'] == second['rules'][:2] + ai_rules + second['rules'][2:]
                config['rules'] = generated['rules']
                config['proxy-groups'][0] = generated['proxy-groups'][0]
                config['proxy-groups'][2] = generated['proxy-groups'][1]
                for filename in ('config.yaml','clash-verge.yaml'):
                    (folder/filename).write_text(yaml.safe_dump(config, allow_unicode=True), encoding='utf8')
                session.put('http://' + address + '/configs', json={'path':str(folder/'config.yaml')}, timeout=4).raise_for_status()

            act('unify')
            assert not act()['sharedLive']
            reload_scope()
            assert act()['sharedLive'] and act()['active']
            proxy = {'http':'http://127.0.0.1:'+str(config['port'])}
            for order in ([0,1,2],[1,2,0]):
                act('apply', ids=[ids[j] for j in order])
                for target in (url,'http://127.0.0.1:2/normal'):
                    assert session.get(target,proxies=proxy,timeout=2).headers['X-Route']==str(order[0])
            with socket.create_connection(('127.0.0.1',config['port']),timeout=3) as stream:
                stream.sendall(f'CONNECT 127.0.0.1:{echo} HTTP/1.1\r\nHost: 127.0.0.1:{echo}\r\n\r\n'.encode())
                assert b'200' in stream.recv(2048)
                stream.sendall(b'direct')
                assert stream.recv(6)==b'direct'
            try:
                blocked = session.get('http://blocked.invalid/', proxies=proxy, timeout=2)
                assert blocked.status_code >= 400 and 'X-Route' not in blocked.headers
            except requests.ConnectionError:
                pass
            act('separate')
            reload_scope()
            assert not act()['sharedLive'] and act()['active']
            report = act('domains')
            assert report['ruleMode'] and not report['pending']
            # The loopback proxy returns the selected slot without contacting real services.
            for host in ('muse.ai', 'hatch.metaaivm.com', 'graph.meta.ai', 'hatch-api.meta.ai',
                         'session.metaaivm.com', 'ws.chatgpt.com', 'api.openai.com', 'cdn.openaimerge.com',
                         'studio.claudemcpcontent.com', 'desktop.claude.app', 'gemini.google.com',
                         'notebooklm.google.com', 'us-central1-aiplatform.googleapis.com', 'flow.google'):
                response = session.get('http://' + host + '/', proxies=proxy, timeout=3)
                assert response.headers.get('X-Route') == '1', host
            act('apply',ids=ids)
            print('PASS unified and separate: both proxy routes, direct echo, rejection and shared order')
            for i, profile in enumerate(list(fixture.sub.items)):
                fixture.sub.remove(profile)
                fixture.feature.reconcile()
                state = act()
                assert state['ids'] == ids[i+1:]
                groups = session.get(endpoint, timeout=2).json()['proxies']
                assert groups[GROUP]['all'] == ([alias(n) for n in lines[i+1:]] or [EMPTY]), groups[GROUP]
                assert groups[SELECTOR]['now'] == GROUP
                assert groups['常用线路']['now'] == 'DIRECT'
                print('PASS pruning, remaining:',len(state['ids']))
    finally:
        proc.terminate()
        proc.wait(timeout=6)


if __name__ == '__main__':
    servers, lines = [], []
    try:
        for i in range(3):
            server = ThreadingHTTPServer(('127.0.0.1', 0), Proxy)
            server.online, server.label = True, str(i)
            servers.append(server)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            node = {'name': '同名测试', 'server': '127.0.0.1', 'port': server.server_port, 'type': 'http'}
            lines.extend(extract_nodes({'proxies':[node]}, {'name':f'测试{i+1}','id':str(i)}))
        with tempfile.TemporaryDirectory(dir=ROOT/'test-results') as directory:
            with socketserver.ThreadingTCPServer(('127.0.0.1',0),Echo) as echo:
                threading.Thread(target=echo.serve_forever,daemon=True).start()
                try:
                    check(lines, Path(directory).resolve(), echo.server_address[1])
                finally:
                    echo.shutdown()
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()
