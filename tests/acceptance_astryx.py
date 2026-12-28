"""Production Astryx UI acceptance against an isolated, local real Service.

No source-client discovery, live proxy, risk-site request, or real switch occurs.
Run after building frontend/. Reports and screenshots go to test-results/astryx/.
"""
from datetime import datetime, timezone, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
import json
import re
import sys
import tempfile
import threading
import time
import urllib.request
import urllib.error
import yaml
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
sys.path.insert(0, str(ROOT / 'tests'))
from service import Service
from main import handler
from diagnostics import diagnosis
from test_service import FakeDetector, FakeNetwork


def main():
    output = ROOT / 'test-results' / 'astryx'
    output.mkdir(parents=True, exist_ok=True)
    checks = []
    with tempfile.TemporaryDirectory(prefix='fixture-', dir=output) as temporary:
        service = Service(Path(temporary), Path('never-started.exe'), roots=[], start=False,
                          detector=FakeDetector(), network=FakeNetwork())
        service.save_settings({'paused': True})
        def add_source(name, names, port):
            return service.subscriptions.add(name, text=yaml.safe_dump({'proxies': [
                {'name': line, 'type': 'trojan', 'server': 'fixture.invalid',
                 'port': port, 'password': 'fixture-only'} for line in names]}, allow_unicode=True))
        primary = add_source('验收列表一', ['香港家宽', '美国高风险', '日本旧评分', '香港连接失败', '新加坡未检测'], 443)
        secondary = add_source('验收列表二', ['香港家宽'], 444)
        lines = service.subscriptions.nodes(primary)
        other = service.subscriptions.nodes(secondary)[0]
        now = datetime.now(timezone.utc)
        def result(node, ip, score, when=None):
            stamp = (when or now).isoformat()
            return {'status': 'ok', 'ip': ip, 'score': score, 'route_verified': True,
                    'fingerprint': node['fingerprint'], 'checked_at': stamp,
                    'claude_trust': {'ip': '203.0.113.80', 'status': 'ok', 'score': 98, 'label': '极度纯净'},
                    'connectivity': {'status': 'ok', 'delay_ms': 65, 'checked_at': stamp}}
        for node, score in zip(lines, (12, 78, 5, 2)):
            when = now - timedelta(days=2) if node == lines[2] else now - timedelta(minutes=2)
            service.store.add(node, result(node, '203.0.113.10', score, when))
        service.store.add(lines[3], {
            'status': 'error', 'checked_at': now.isoformat(), 'fingerprint': lines[3]['fingerprint'],
            'error': '连接超时', 'connectivity': {'status': 'timeout'},
            'diagnosis': diagnosis('line', 'connect_timeout', '连接超时',
                                  '独立连接未响应，尚未查询风险。', ['两个测试站均未连接'], '稍后重试')})
        service.store.add(other, result(other, '203.0.113.20', 16))
        for node in (lines[1], lines[3], other):
            service.favorite(node['id'], True)
        service.store.set_favorite({'id': 'removed-fixture', 'name': '已移除收藏', 'profile_id': secondary,
                                   'profile_name': '验收列表二', 'client': '手动导入', 'type': 'trojan'}, True)

        class FixtureControl:
            selection_lock = threading.RLock()
            selected = lines[1]['name']
            calls = []
            synced_ids = [n['id'] for n in lines]
            def status(self, profile):
                allowed = profile == primary
                return {'profile_id': profile, 'available': allowed, 'can_switch': allowed,
                        'reason': '' if allowed else '不是当前 Clash 列表', 'mode': 'rule',
                        'switchable_ids': self.synced_ids if allowed else [],
                        'groups': [{'name': '验收分组', 'selected': self.selected,
                                    'members': [n['name'] for n in lines]}] if allowed else []}
            def select(self, profile, node_id, group):
                assert profile == primary and group == '验收分组'
                assert node_id in [n['id'] for n in lines]
                self.selected = next(n['name'] for n in lines if n['id'] == node_id)
                self.calls.append((profile, node_id, group))
                return {'verified': True, 'persisted': True, 'selected': self.selected, 'group': group}
        control = FixtureControl()
        service.control = control
        service.ping0_runner.query = lambda ip: {'status': 'ok', 'ip': ip, 'score': 7, 'label': '极度纯净'}
        service.ping0_runner.opener = lambda url: (_ for _ in ()).throw(AssertionError('No browser challenge expected'))
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler(service, 'fixture-token', ROOT / 'ui'))
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        origin = f'http://127.0.0.1:{server.server_port}'
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(origin + '/') as response:
                html = response.read().decode()
                assert "script-src 'self'" in response.headers.get('Content-Security-Policy', '')
            assets = re.findall(r'(?:src|href)="(/assets/[^\"]+)"', html)
            assert assets, 'Production UI is not a built Vite application'
            for asset in assets:
                with opener.open(origin + asset) as response:
                    assert response.status == 200
                    assert response.headers.get('Content-Type', '').startswith(
                        ('text/javascript', 'application/javascript', 'text/css'))
            try:
                opener.open(origin + '/api/state')
                raise AssertionError('Unauthenticated state must be denied')
            except urllib.error.HTTPError as error:
                assert error.code == 403
            checks.append('built assets load with script CSP; API token remains required')
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True)
                page = browser.new_page(viewport={'width': 1180, 'height': 800})
                page.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin + '/') else route.abort())
                page.set_default_timeout(12000)
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                requests = []
                page.on('request', lambda request: requests.append(request.url))
                page.goto(origin + '/#token=fixture-token')
                try:
                    expect(page.locator('.r-app')).to_be_visible()
                except AssertionError:
                    page.screenshot(path=str(output / 'startup-failure.png'))
                    print(json.dumps({'errors': errors, 'body': page.locator('body').inner_text()}, ensure_ascii=False))
                    raise
                expect(page.locator('#candidates .r-card')).to_have_count(2)
                sample = page.locator('#candidates .r-card').first
                expect(sample.locator('.claude-score')).to_contain_text('98/100')
                expect(page.get_by_label('当前推荐规则')).to_contain_text('纯净度 ≥ 70')
                expect(sample.locator('.r-score-row strong')).to_have_text('88')
                sample.get_by_role('button', name='纯净度 88，查看评分说明').click()
                dialog = page.get_by_role('dialog')
                expect(dialog).to_contain_text('100 − 12 = 88 分')
                expect(dialog).to_contain_text('越高越好')
                dialog.screenshot(path=str(output / 'purity-explained.png'))
                page.keyboard.press('Escape')
                sample.get_by_role('button', name='详情', exact=True).click()
                dialog = page.get_by_role('dialog')
                expect(dialog.locator('.production-history-record').first).to_contain_text('纯净度 88 /100')
                expect(dialog.locator('.production-history-record').first).to_contain_text('Claude 信用 98/100')
                expect(dialog.locator('.production-history-record').first).to_contain_text('203.0.113.80')
                page.keyboard.press('Escape')
                # The backend keeps old scores, but never promotes a connection failure.
                ids = page.locator('#candidates .r-card').evaluate_all('(xs)=>xs.map(x=>x.dataset.node)')
                assert ids == [item['id'] for item in service.state(primary)['recommendations']['items']]
                assert lines[3]['id'] not in ids
                expect(page.locator(f'[data-node="{lines[2]["id"]}"]')).to_contain_text('待复查')
                checks.append('backend ranking preserved; old score retained; failed low-score line excluded')

                first = page.locator(f'#candidates [data-node="{lines[0]["id"]}"]')
                handle = first.element_handle()
                search = page.get_by_role('textbox', name='搜索线路', exact=True)
                search.fill('香港')
                search.focus()
                page.wait_for_timeout(2500)
                expect(search).to_be_focused()
                expect(search).to_have_value('香港')
                assert handle.evaluate('(element)=>element.isConnected')
                header = page.locator('.r-checks')
                expect(header.get_by_role('button')).to_have_count(2)
                expect(header.get_by_role('button').first).to_have_accessible_name('检测记录')
                expect(header.get_by_role('combobox')).to_have_count(0)
                header.get_by_role('button', name='检查当前线路', exact=True).click()
                expect(page.get_by_role('button', name='已排队', exact=True)).to_be_disabled()
                service.step()
                deadline = time.monotonic() + 8
                while len(service.queue) != 5 and time.monotonic() < deadline:
                    page.wait_for_timeout(100)
                assert set(service.queue) == {n['id'] for n in lines}
                assert not control.calls
                search.fill('')
                with service.lock:
                    service.queue.clear()
                expect(page.get_by_role('button', name='更新线路', exact=True)).to_have_count(0)
                page.get_by_role('button', name='检测记录', exact=True).click()
                page.get_by_role('button', name='查看日志', exact=True).click()
                log = page.get_by_role('region', name='检测日志')
                expect(log).to_contain_text('同步完成，5 条线路等待检测')
                expect(log).to_contain_text('连接超时')
                page.screenshot(path=str(output / 'task-log.png'))
                page.get_by_role('button', name='查看进度', exact=True).click()
                expect(log).to_have_count(0)
                page.keyboard.press('Escape')
                checks.append('task log shows persisted sync and node failures; returns to progress')
                checks.append('batch refreshes first; home refresh removed; poll keeps input focus/card DOM; subscription scope preserved during search; no implicit switch')

                sidebar = page.locator('.r-sidebar')
                expect(sidebar.get_by_role('button', name='线路', exact=True)).to_have_count(0)
                sources = sidebar.get_by_role('navigation', name='订阅', exact=True)
                favorite_entry = sidebar.get_by_role('button', name='收藏节点', exact=True)
                assert sources.bounding_box()['y'] + sources.bounding_box()['height'] <= favorite_entry.bounding_box()['y']
                favorite_entry.click()
                expect(page.get_by_role('heading', name='收藏节点', exact=True)).to_be_visible()
                expect(page.get_by_role('heading', name='已收藏', exact=True)).to_have_count(0)
                actions = page.locator('.r-checks').get_by_role('button')
                expect(actions).to_have_count(2)
                expect(actions.first).to_have_accessible_name('检测记录')
                expect(actions.last).to_have_accessible_name('检查收藏线路')
                groups = page.locator('#favorites-grid .production-favorite-source')
                expect(groups.first.get_by_role('heading', level=2)).to_contain_text('验收列表二')
                expect(groups.first.locator('.r-card').first).to_have_attribute('data-node', 'removed-fixture')
                expect(groups.last.locator('.r-card').first).to_have_attribute('data-node', lines[3]['id'])
                service.favorite(lines[1]['id'], False)
                service.favorite(lines[1]['id'], True)
                expect(groups.first.get_by_role('heading', level=2)).to_contain_text('验收列表一')
                expect(groups.first.locator('.r-card').first).to_have_attribute('data-node', lines[1]['id'])
                page.reload()
                expect(groups.first.locator('.r-card').first).to_have_attribute('data-node', lines[1]['id'])
                expect(page.locator('#favorites-grid .r-card')).to_have_count(4)
                expect(page.locator('.r-nav [aria-current="page"]')).to_have_count(1)
                expect(page.locator('.r-nav [aria-current="page"]')).to_contain_text('收藏')
                expect(page.locator(f'#favorites-grid [data-node="{lines[1]["id"]}"] .r-score-row strong')).to_have_text('22')
                expect(page.locator(f'#favorites-grid [data-node="{lines[3]["id"]}"]')).to_contain_text('上次纯净度 98')
                expect(page.locator('#favorites-grid [data-node="removed-fixture"]')).to_contain_text('移除')
                foreign = page.locator(f'#favorites-grid [data-node="{other["id"]}"]')
                expect(foreign.get_by_role('button', name='换用', exact=True)).to_be_disabled()
                assert not control.calls
                expect(page.get_by_role('dialog')).not_to_be_visible()
                page.screenshot(path=str(output / 'favorites.png'), full_page=True)
                checks.append('all favorites retained, including high-risk/removed; cross-source same-name switch disabled')
                # A waiting job belongs to the foreign favorite, not the selected source.
                opened = []
                service.ping0_runner.opener = opened.append
                service.ping0_runner.callback_port = server.server_port
                job = service.ping0_bridge.create(other['id'], secondary, service.store.snapshot()[0][other['id']])
                with page.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/api/ping0/reopen')) as response:
                    foreign.get_by_role('button', name=re.compile('^Ping0 去验证')).click()
                assert response.value.ok
                assert response.value.request.post_data_json == {'job_id': job}
                expect(page.get_by_role('dialog')).to_have_count(0)
                assert len(opened) == 1 and job in opened[0]
                expect(foreign).to_contain_text('尚未收到助手回应')
                extension = ROOT / 'browser-extension'
                with pw.chromium.launch_persistent_context(str(Path(temporary) / 'helper-profile'),
                        channel='chromium', headless=True, args=[f'--disable-extensions-except={extension}',
                        f'--load-extension={extension}']) as helper_browser:
                    webpage = helper_browser.new_page()
                    webpage.route('https://ping0.cc/**', lambda route: route.fulfill(content_type='text/html',
                        body="<html><body><script>window.ip = '203.0.113.20';</script></body></html>"))
                    webpage.goto(opened[0])
                    expect(foreign).to_contain_text('网页助手已连接')
                    webpage.evaluate("""document.body.insertAdjacentHTML('afterbegin',
                        '<div class="riskitem riskcurrent"><span class="value">11%</span><span class="lab">低风险</span></div>')""")
                    expect(webpage.locator('#clash-ip-panel-ping0-result')).to_contain_text('检测结果已保存')
                expect(foreign.get_by_role('button', name=re.compile('^Ping0 刷新.*参考分 89'))).to_be_visible()
                assert service.store.ping0_history(other['id'])[0]['source'] == 'browser_page'
                service.ping0_bridge.create(other['id'], secondary, service.store.snapshot()[0][other['id']])
                foreign.get_by_role('button', name='录入网页分数').click()
                foreign.get_by_role('spinbutton', name='Ping0 网页风险值').fill('0')
                foreign.get_by_role('button', name='保存', exact=True).click()
                expect(foreign.get_by_role('button', name=re.compile('^Ping0 刷新.*参考分 100'))).to_be_visible()
                assert service.store.ping0_history(other['id'])[0]['score'] == 0
                assert service.store.ping0_history(other['id'])[0]['source'] == 'manual_entry'
                checks.append('real extension handshake and callback from fixture page; missing helper fallback saves zero')
                failed = page.locator(f'#favorites-grid [data-node="{lines[3]["id"]}"]')
                failed.get_by_role('button', name='详情', exact=True).click()
                expect(page.get_by_role('dialog')).to_contain_text('线路问题：连接超时')
                page.get_by_text('诊断详情', exact=True).first.click()
                expect(page.get_by_role('dialog')).to_contain_text('两个测试站均未连接')
                page.keyboard.press('Escape')
                checks.append('failed line detail preserves diagnosis category and concrete evidence')
                sources.get_by_role('button', name=re.compile('验收列表一')).click()
                first.get_by_role('button', name=re.compile('^Ping0 获取')).click()
                refresh_ping = first.get_by_role('button', name=re.compile('^Ping0 刷新.*参考分 93'))
                expect(refresh_ping).to_be_enabled()
                service.ping0_runner.query = lambda ip: {'status': 'error', 'error': '模拟服务暂不可用'}
                refresh_ping.click()
                retry_ping = first.get_by_role('button', name=re.compile('^Ping0 重试.*参考分 93'))
                expect(retry_ping).to_be_enabled()
                service.ping0_runner.query = lambda ip: {'status': 'ok', 'ip': ip, 'score': 8, 'label': '极度纯净'}
                retry_ping.click()
                expect(first.get_by_role('button', name=re.compile('^Ping0 刷新.*参考分 92'))).to_be_enabled()
                expect(page.get_by_role('dialog')).to_have_count(0)
                assert [row['score'] for row in service.store.ping0_history(lines[0]['id'])][:2] == [8, 7]
                assert not control.calls
                checks.append('card Ping0 fetch, refresh, failure and retry save history without opening details or switching')
                service.ping0_runner.query = lambda ip: {'status': 'ok', 'ip': ip, 'score': 7, 'label': '极度纯净'}
                first.get_by_role('button', name='详情', exact=True).click()
                dialog = page.get_by_role('dialog')
                expect(dialog).to_contain_text('203.0.113.10')
                page.get_by_role('button', name='Ping0 补测', exact=True).click()
                expect(dialog.locator('.production-ping')).to_contain_text('Ping0 参考分 93')
                dialog.get_by_role('button', name='评分说明').click()
                expect(dialog).to_contain_text('网页风险 7%')
                expect(dialog).to_contain_text('100 − 7 = 93 分')
                dialog.get_by_role('button', name='历史记录').click()
                assert service.store.ping0_history(lines[0]['id'])
                page.screenshot(path=str(output / 'history-modal.png'), full_page=True)
                page.get_by_role('button', name='复测延迟', exact=True).click()
                deadline = time.monotonic() + 8
                while lines[0]['id'] not in service.latency_ids and time.monotonic() < deadline:
                    page.wait_for_timeout(100)
                assert lines[0]['id'] in service.latency_ids
                assert service.store.snapshot()[0][lines[0]['id']]['score'] == 12
                with service.lock:
                    service.queue.clear(); service.latency_ids.clear()
                page.keyboard.press('Escape')
                expect(page.get_by_role('dialog')).to_have_count(0)
                checks.append('detail uses stored history; Ping0 persists; latency-only queue keeps score; Escape closes')

                first.get_by_role('button', name='换用', exact=True).click()
                expect(first).to_contain_text('使用中')
                expect(first.get_by_role('button', name='换用', exact=True)).to_have_count(0)
                assert len(control.calls) == 1
                assert control.selected == lines[0]['name']
                expect(page.get_by_role('dialog')).not_to_be_visible()
                page.screenshot(path=str(output / 'current-best.png'), full_page=True)
                checks.append('explicit switch checks persisted result and renders single current-use state')

                # Alerts are scoped to IDs; acknowledging one never clears another.
                service.store.add(lines[0], result(lines[0], '203.0.113.11', 12, now + timedelta(seconds=1)))
                service.store.add(lines[2], result(lines[2], '203.0.113.12', 5, now + timedelta(seconds=1)))
                expect(page.get_by_role('button', name=re.compile('2.*IP.*变化'))).to_be_visible()
                page.get_by_role('button', name=re.compile('2.*IP.*变化')).click()
                page.get_by_role('button', name='已知晓', exact=True).first.click()
                expect(page.get_by_role('button', name='已知晓', exact=True)).to_have_count(1)
                assert len(service.store.extras()[2]) == 1
                page.keyboard.press('Escape')
                checks.append('IP alert acknowledgment affects one line only')

                settings = page.get_by_role('button', name='设置', exact=True)
                settings.click()
                expect(page.get_by_role('tab', name='线路管理')).to_have_attribute('aria-selected','true')
                # Exercise all startup choices without writing the user's real login items.
                startup = {'mode': 'off'}
                def startup_reply(route):
                    request = route.request.post_data_json
                    if request['action'] == 'save':
                        startup['mode'] = request['mode']
                    route.fulfill(json=startup)
                page.route('**/api/startup', startup_reply)
                for mode in ('tray', 'window', 'off'):
                    page.get_by_role('tab', name='启动设置').click()
                    expect(page.locator(f'input[name=startup][value={startup["mode"]}]')).to_be_checked()
                    page.locator(f'input[name=startup][value={mode}]').check()
                    if mode == 'tray':
                        page.get_by_role('dialog').screenshot(path=str(output/'startup.png'))
                    page.get_by_role('button', name='保存', exact=True).click()
                    expect(page.get_by_role('dialog')).not_to_be_visible()
                    assert startup['mode'] == mode and service.settings['paused']
                    settings.click()
                checks.append('startup options persist independently of automatic checks')
                plan = page.get_by_role('tab', name='自动计划')
                plan.click()
                expect(page.get_by_role('dialog')).to_contain_text('列表')
                switch = page.get_by_role('switch', name=re.compile('自动检测|每天检测'))
                expect(switch).not_to_be_checked()
                switch.check()
                page.get_by_role('checkbox', name='验收列表一', exact=True).check()
                page.get_by_role('checkbox', name='验收列表二', exact=True).check()
                page.get_by_role('button', name='保存', exact=True).click()
                expect(page.get_by_role('dialog')).not_to_be_visible()
                assert not service.settings['paused']
                assert {p['id'] for p in service.subscriptions.public() if p['enabled']} == {primary, secondary}
                first.get_by_role('button', name='检测', exact=True).click()
                expect(first.get_by_role('button', name='排队中', exact=True)).to_be_disabled()
                settings.click()
                plan.click()
                page.get_by_role('switch', name='自动检测', exact=True).uncheck()
                page.get_by_role('button', name='保存', exact=True).click()
                expect(page.get_by_role('dialog')).not_to_be_visible()
                assert service.settings['paused']
                assert list(service.queue) == [lines[0]['id']], 'Pausing automatic work must not cancel a manual request'
                page.get_by_role('button', name='检测记录', exact=True).click()
                page.get_by_role('button', name='清空排队', exact=True).click()
                expect(page.get_by_role('button', name='清空排队', exact=True)).to_have_count(0)
                assert not service.queue
                page.keyboard.press('Escape')
                assert len(control.calls) == 1
                checks.append('multi-source automatic plan persists; pause preserves manual queue; clearing queue is explicit')
                page.get_by_role('button', name='推荐设置', exact=True).click()
                minimum = page.get_by_role('spinbutton', name='最低纯净度', exact=True)
                expect(minimum).to_have_value('70')
                page.get_by_role('button', name='不限', exact=True).click()
                expect(minimum).to_have_value('0')
                page.get_by_role('button', name='重置', exact=True).click()
                expect(minimum).to_have_value('70')
                minimum.fill('101')
                page.get_by_role('button', name='保存', exact=True).click()
                expect(dialog.get_by_role('alert')).to_contain_text('最低纯净度')
                assert service.settings['recommendation']['max_risk'] == 30
                page.get_by_role('button', name='稳定优先', exact=True).click()
                minimum.fill('73')
                minimum.focus()
                page.wait_for_timeout(2200)
                expect(minimum).to_be_focused()
                expect(minimum).to_have_value('73')
                page.get_by_role('checkbox', name='美国', exact=True).check()
                page.get_by_role('button', name='保存', exact=True).click()
                expect(page.locator('#candidates .r-card')).to_have_count(0)
                expect(page.locator('.r-empty')).to_contain_text('纯净度低于 73 分（最高 22 分）')
                assert service.settings['recommendation']['max_risk'] == 27
                assert service.settings['recommendation']['regions'] == ['US']
                assert service.settings['recommendation']['preference'] == 'stability'
                page.reload()
                expect(page.locator('.r-app')).to_be_visible()
                page.get_by_role('button', name='推荐设置', exact=True).click()
                expect(page.get_by_role('spinbutton', name='最低纯净度', exact=True)).to_have_value('73')
                expect(page.get_by_role('checkbox', name='美国', exact=True)).to_be_checked()
                page.get_by_role('button', name='清空选择', exact=True).click()
                page.get_by_role('button', name='保存', exact=True).click()
                expect(page.locator('#candidates .r-card')).to_have_count(2)
                checks.append('recommendation regions persist across reload and clear without losing other settings')
                # The lower-risk line is only present in the newly downloaded list.
                service.subscriptions.items[primary]['current'] = True
                control.synced_ids.remove(lines[2]['id'])
                page.reload()
                expect(first.locator('[aria-label="首选"]')).to_be_visible()
                unsynced = page.locator(f'#candidates [data-node="{lines[2]["id"]}"]')
                expect(unsynced).to_contain_text('Clash 未同步')
                expect(unsynced.get_by_role('button', name='换用', exact=True)).to_be_disabled()
                expect(page.locator('#candidates .r-card').first).to_have_attribute('data-node', lines[0]['id'])
                search.fill('日本')
                expect(unsynced).to_be_visible()
                expect(page.locator('#candidates [aria-label="首选"]')).to_have_count(0)
                search.fill('')
                checks.append('current Clash list promotes a synced line and identifies an unsynced result')
                for width in (1180, 780, 390):
                    page.set_viewport_size({'width': width, 'height': 800})
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), width
                page.set_viewport_size({'width': 1180, 'height': 800})
                close_toast = page.get_by_role('button', name='关闭提示', exact=True)
                if close_toast.count():
                    close_toast.click()
                page.screenshot(path=str(output / 'production-08.png'), full_page=True)
                assert not errors, errors
                assert all(url.startswith(origin) for url in requests), 'External resource requested by production UI'
                checks.append('paused plan preserved; 1180/780/390 layouts fit; no external resources/page errors')
                with service.lock:
                    service.active = lines[0]
                    service.active_started = time.monotonic()
                trigger = page.locator('.production-task-trigger')
                expect(trigger).to_have_attribute('aria-description', '检测中')
                assert trigger.evaluate("(el)=>getComputedStyle(el,'::after').animationName") == 'task-scan'
                with service.lock:
                    service.active = service.active_started = None
                    service.round_counts = {'ok': 3, 'failed': 1}
                expect(trigger).to_have_attribute('aria-description', '检测有异常')
                trigger.click()
                dialog = page.get_by_role('dialog')
                affected = dialog.locator('[data-task-profile]').filter(has_text='验收列表一')
                affected.locator('summary').click()
                expect(affected.locator('li')).to_contain_text('香港连接失败')
                dialog.get_by_role('button', name='标记已读').click()
                expect(trigger).to_have_attribute('aria-description', '检测记录')
                page.reload()
                expect(trigger).to_have_attribute('aria-description', '检测记录')
                trigger.click()
                affected.get_by_role('button', name='重试 1 条').click()
                expect(dialog.locator('.task-action-feedback')).to_contain_text('1 条线路已排队')
                assert list(service.queue) == [lines[3]['id']]
                service.clear_queue()
                page.keyboard.press('Escape')
                checks.append('read acknowledgement survives reload; scoped retry queues only the affected line')
                for index in range(9):
                    sample = {'status':'up', 'ms':260+12*index, 'first':index!=3, 'note':'',
                              'ip':'203.0.113.1' if index<4 else '203.0.113.2'}
                    if index == 6:
                        sample = {'status':'down', 'note':'两次超时'}
                    if index == 3:
                        sample['mbps'] = 4
                    service.quality.save(lines[0], sample, now.timestamp() - (9-index)*3600, 30)
                    weak = {'status':'down','note':'timeout'} if index < 6 else {'status':'up','ms':600,'first':True,'note':''}
                    service.quality.save(other, weak, now.timestamp() - (10-index)*3600, 30)
                service.store.add(other, result(other, '203.0.113.20', 0, datetime.now(timezone.utc)))
                page.get_by_role('button', name='质量监控', exact=True).click()
                expect(page.locator('.q-row')).to_have_count(6)
                table = page.locator('.q-row')
                sort = page.get_by_label('监控排序')
                sort.select_option('purity')
                expect(table.first).to_contain_text('验收列表二')
                expect(table.first.locator('span').nth(2)).to_have_text('100')
                sort.select_option('overall')
                expect(table.first).to_contain_text('验收列表一')
                expect(table.first.locator('span').nth(2)).to_have_text('88*')
                expect(table.last.locator('span').nth(3)).to_have_text('—')
                page.screenshot(path=str(output / 'quality-ranking.png'))
                tip = page.locator('.q-trend-info')
                table.first.locator('.q-trend [data-level="3"]').first.hover()
                expect(tip).to_contain_text('偶发失败')
                expect(tip).to_contain_text('测到恢复')
                page.mouse.move(10,10)
                expect(tip).to_have_count(0)
                expect(page.locator('.q-main h2')).to_contain_text('记录均在近 24 小时内')
                for period, hours in [('24 小时','1 小时'), ('30 天','1 天'), ('7 天','6 小时')]:
                    page.get_by_role('group', name='统计时段').get_by_role('button', name=period, exact=True).click()
                    expect(page.locator('.q-main h2')).not_to_contain_text('正在更新')
                    table.first.click()
                    dialog.locator('.q-trend [data-level="3"]').first.hover()
                    expect(tip).to_contain_text('测到恢复')
                    page.mouse.move(10,10)
                    expect(tip).to_have_count(0)
                    calc = dialog.locator('.q-calc')
                    calc.locator('summary').click()
                    expect(calc).to_contain_text('综合排名 · 当前列表第 1 条')
                    expect(calc).to_contain_text('每格代表 '+hours)
                    expect(calc).to_contain_text('100 − 12')
                    expect(calc).to_contain_text('重试成功 1 次')
                    expect(calc).to_contain_text('40 × (7 + 1 × 0.5) ÷ 9')
                    expect(calc).to_contain_text('33.333 / 40')
                    expect(calc).to_contain_text('4 ÷ 10 × 100')
                    expect(calc).to_contain_text('(88 × 2 + 78) ÷ 3')
                    expect(calc).to_contain_text('84.7 分')
                    expect(dialog).to_contain_text('评分 IP 与监控出口不同')
                    # No programmatic scroll here: the panel must reveal itself
                    # and allow wheel input even at the minimum window size.
                    body = dialog.locator('.q-content')
                    expect(calc.locator('summary')).to_be_in_viewport()
                    expect(calc.locator('.q-calc-row').nth(1)).to_be_in_viewport()
                    if period == '7 天':
                        page.screenshot(path=str(output / 'quality-calculation.png'))
                    if period == '30 天':
                        page.set_viewport_size({'width':780, 'height':520})
                    bounds = body.bounding_box()
                    foot = dialog.locator('.r-dialog-foot')
                    top = dialog.locator('.r-dialog-head')
                    assert body.evaluate('el => el.scrollTop > 0 && el.scrollHeight > el.clientHeight')
                    page.mouse.move(bounds['x']+100, bounds['y']+bounds['height']/2)
                    page.mouse.wheel(0, 2200)
                    page.wait_for_function("""() => {
                        const el = document.querySelector('.q-content');
                        return el.scrollHeight - el.clientHeight - el.scrollTop < 2;
                    }""")
                    expect(dialog.locator('.q-history')).to_be_in_viewport()
                    expect(foot).to_be_in_viewport(ratio=1)
                    expect(top).to_be_in_viewport(ratio=1)
                    page.mouse.wheel(0, -2200)
                    page.wait_for_function("() => document.querySelector('.q-content').scrollTop === 0")
                    expect(dialog.locator('.q-metrics')).to_be_in_viewport()
                    page.keyboard.press('Escape')
                    page.set_viewport_size({'width':1180, 'height':800})
                sort.select_option('quality')
                checks.append('purity and combined rankings distinguish same-name lines across subscriptions')
                page.get_by_role('button', name='开始监控').click()
                expect(page.get_by_role('button', name='暂停监控')).to_be_visible()
                assert service.settings['paused'] is True
                heart = page.locator('.q-item').filter(has_text='验收列表一').filter(has_text='香港家宽').locator('.q-heart')
                expect(heart).to_have_attribute('aria-pressed','false')
                heart.click()
                expect(heart).to_have_attribute('aria-pressed','true')
                expect(page.get_by_role('dialog')).to_have_count(0)
                assert lines[0]['id'] in service.store.extras()[0]
                source = page.get_by_label('筛选订阅',exact=True)
                source.select_option('favorites:')
                expect(page.locator('.q-row')).to_have_count(4)
                source.select_option('favorites:'+primary)
                expect(page.locator('.q-row')).to_have_count(3)
                page.get_by_label('监控排序').select_option('recent')
                expect(page.locator('.q-row').first).to_contain_text('香港家宽')
                page.get_by_role('button', name='已有记录 1').click()
                expect(page.locator('.q-row')).to_have_count(1)
                expect(source).to_have_value('favorites:'+primary)
                page.reload()
                expect(heart).to_have_attribute('aria-pressed','true')
                page.screenshot(path=str(output / 'quality-hearts.png'))
                source.select_option('favorites:')
                heart.click()
                expect(page.locator('.q-row')).to_have_count(3)
                expect(heart).to_have_count(0)
                assert lines[0]['id'] not in service.store.extras()[0]
                source.select_option('')
                expect(heart).to_have_attribute('aria-pressed','false')
                checks.append('toggle hearts, persist and filter favorites across lists without opening detail')
                page.screenshot(path=str(output / 'quality.png'))
                page.locator('.q-row').first.click()
                expect(dialog).to_contain_text('恢复连通')
                expect(dialog).to_contain_text('88.9%')
                expect(dialog.locator('.q-metrics')).to_contain_text('纯净度 · 越高越好')
                expect(dialog.locator('.q-facts')).to_contain_text('评分 IP')
                expect(dialog.locator('.q-facts')).not_to_contain_text('IPPure 风险')
                expect(dialog.locator('.q-calc')).to_contain_text('100 − 12（IPPure 风险）')
                expect(dialog).to_contain_text('88 / 100')
                dialog.screenshot(path=str(output / 'quality-detail.png'), animations='disabled')
                dialog.get_by_role('button', name='测速 1 MB').click()
                expect(dialog).to_contain_text('已排队')
                assert service.quality.pending == {lines[0]['id']: True}
                page.keyboard.press('Escape')
                page.get_by_role('button', name='监控设置', exact=True).click()
                dialog.get_by_role('button', name='清空选择').click()
                dialog.locator('summary').click()
                dialog.get_by_label('监控方式 日本旧评分').select_option('focus')
                dialog.get_by_role('button', name='省流').click()
                dialog.get_by_label('自动测速 · 收藏和重点线路').check()
                expect(dialog).to_contain_text('近 24 小时已测 0 / 10 次')
                page.screenshot(path=str(output / 'quality-settings.png'))
                dialog.get_by_role('button', name='保存').click()
                expect(page.locator('.q-row')).to_have_count(1)
                assert service.settings['quality']['nodes'] == [lines[2]['id']]
                assert service.settings['quality']['auto_speed']
                page.get_by_role('button', name='暂停监控').click()
                expect(page.get_by_role('button', name='开始监控')).to_be_visible()
                page.reload()
                expect(page.locator('.q-row')).to_have_count(1)
                for width in [390, 780, 1180]:
                    page.set_viewport_size({'width': width, 'height':800})
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), width
                checks.append('quality ranges, timeline, recovery, manual speed, isolated plan, scope, pause, reload and layout')

                page.get_by_role('button', name='设置', exact=True).click()
                dialog = page.get_by_role('dialog')
                dialog.locator('.production-source-row').filter(has_text='验收列表二').get_by_role('button').click()
                dialog.get_by_role('button', name='取消', exact=True).click()
                dialog.locator('.production-source-row').filter(has_text='验收列表二').get_by_role('button').click()
                dialog.get_by_role('button', name='确认移除', exact=True).click()
                expect(dialog.locator('.production-source-row').filter(has_text='验收列表二')).to_have_count(0)
                expect(dialog.locator('.production-source-row').filter(has_text='验收列表一')).to_be_visible()
                checks.append('remove just the chosen local list; supports cancel and confirm')
                dialog.get_by_role('button', name='关闭', exact=True).click()
                expect(dialog).to_have_count(0)
                # Exercise both ends of the risk scale and the same 30-day sample
                # on the cards, history, and quality screen. All values are fixtures.
                service.save_settings({'recommendation': {'max_risk': 100, 'preference': 'purity'}})
                for line, raw in zip(lines, [0, 100, 38]):
                    service.store.add(line, result(line, '203.0.113.11', raw, datetime.now(timezone.utc)))
                for index, delay in enumerate([596, 700] * 47 + [648]):
                    sample = {'status': 'up', 'ms': delay, 'first': True, 'ip': '203.0.113.11', 'note': ''}
                    service.quality.save(lines[2], sample, now.timestamp() - (95 - index) * 1800, 30)
                sources.get_by_role('button', name=re.compile('验收列表一')).click()
                cards = page.locator('#candidates .r-card')
                expect(cards.locator('.r-score-row strong')).to_have_text(['100', '62', '0'])
                expect(cards.nth(1).locator('.r-risk-label')).to_have_text('中性')
                cards.nth(1).get_by_role('button', name='纯净度 62，查看评分说明').click()
                expect(dialog).to_contain_text('100 − 38 = 62 分')
                page.keyboard.press('Escape')
                page.get_by_role('button', name='质量监控', exact=True).click()
                page.get_by_role('group', name='统计时段').get_by_role('button', name='30 天').click()
                example = page.locator('.q-row').filter(has_text=lines[2]['name'])
                expect(example).to_contain_text('72.3')
                example.click()
                metrics = dialog.locator('.q-metrics strong')
                expect(metrics.nth(0)).to_have_text('93 / 100')
                expect(metrics.nth(1)).to_have_text('62 / 100')
                expect(metrics.nth(2)).to_have_text('72.3 / 100')
                expect(metrics.nth(3)).to_have_text('95 次')
                dialog.screenshot(path=str(output / 'purity-62.png'), animations='disabled')
                dialog.locator('.q-calc summary').click()
                expect(dialog.locator('.q-calc')).to_contain_text('100 − 38（IPPure 风险）')
                expect(dialog.locator('.q-calc')).to_contain_text('(62 × 2 + 93) ÷ 3')
                assert not errors, errors
                checks.append('risk 0/38/100 maps to 100/62/0 and the 30-day monitor shows 93, 62, 72.3')
                browser.close()
            (output / 'result.json').write_text(json.dumps({'passed': checks}, ensure_ascii=False, indent=2), encoding='utf-8')
            print('PASS: Astryx production acceptance; ' + str(len(checks)) + ' groups; no real proxies or external checks.')
        finally:
            service.close()
            server.shutdown()
            server.server_close()


if __name__ == '__main__':
    main()
