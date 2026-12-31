"""Production Clarity UI acceptance against an isolated, local real Service.

Exercises the built Vite UI in ui/ over the real HTTP handler and Service
without touching live Clash, network, or user data directories.
"""
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
import re
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from unittest.mock import patch
import yaml
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
sys.path.insert(0, str(ROOT / 'tests'))
from diagnostics import diagnosis
import app_update
from main import handler
from service import Service
from test_service import FakeDetector, FakeNetwork


def main():
    output = ROOT / 'test-results' / 'clarity'
    output.mkdir(parents=True, exist_ok=True)
    checks = []

    with tempfile.TemporaryDirectory(prefix='fixture-', dir=output) as temporary:
        service = Service(
            Path(temporary), Path('never-started.exe'), roots=[], start=False,
            detector=FakeDetector(), network=FakeNetwork()
        )
        service.save_settings({'paused': True})

        def add_source(name, names, port):
            return service.subscriptions.add(name, text=yaml.safe_dump({
                'proxies': [
                    {'name': line, 'type': 'trojan', 'server': 'fixture.invalid',
                     'port': port, 'password': 'fixture-only'}
                    for line in names
                ]
            }, allow_unicode=True))

        primary = add_source('星链专线 · Pro', [
            '日本 · 东京原生 01', '新加坡 · 狮城专线 02', '美国 · 硅谷 CN2',
            '香港 · 葵涌 IEPL', '英国 · 伦敦超时', '台湾 · 台北旧评'
        ], 443)
        secondary = add_source('原生家宽 · 住宅', ['日本 · 东京住宅'], 444)
        lines = service.subscriptions.nodes(primary)
        other = service.subscriptions.nodes(secondary)[0]
        now = datetime.now(timezone.utc)

        def ok_result(node, ip, score, delay=52, claude_score=96, when=None):
            stamp = (when or now).isoformat()
            return {
                'status': 'ok', 'ip': ip, 'score': score, 'route_verified': True,
                'fingerprint': node['fingerprint'], 'checked_at': stamp,
                'claude_trust': {'ip': ip, 'status': 'ok', 'score': claude_score,
                                 'label': '不可访问' if claude_score == 0 else '极度纯净'},
                'connectivity': {'status': 'ok', 'delay_ms': delay, 'checked_at': stamp},
            }

        service.store.add(lines[0], ok_result(lines[0], '103.152.220.41', 4, 48, 96, now - timedelta(minutes=2)))
        service.store.add(lines[1], ok_result(lines[1], '154.21.89.114', 11, 62, 91, now - timedelta(minutes=3)))
        service.store.add(lines[2], ok_result(lines[2], '203.0.113.18', 12, 138, 88, now - timedelta(hours=2)))
        service.store.add(lines[2], ok_result(lines[2], '198.51.100.42', 14, 142, 89, now - timedelta(minutes=4)))
        service.store.add(lines[3], ok_result(lines[3], '45.144.22.90', 18, 28, 0, now - timedelta(minutes=5)))
        service.store.add(lines[4], {
            'status': 'error', 'checked_at': now.isoformat(), 'fingerprint': lines[4]['fingerprint'],
            'error': '连接超时', 'connectivity': {'status': 'timeout'},
            'diagnosis': diagnosis('line', 'connect_timeout', '连接超时',
                                   '两次探测均未响应。', ['Cloudflare 204 超时', 'Google 204 超时'], '稍后重试'),
        })
        service.store.add(lines[5], ok_result(lines[5], '114.32.78.209', 8, 55, 93, now - timedelta(days=2)))
        service.store.add(other, ok_result(other, '133.106.54.18', 2, 58, 99, now - timedelta(minutes=1)))
        service.favorite(lines[0]['id'], True)
        service.favorite(lines[1]['id'], True)
        service.favorite(other['id'], True)

        # Seed minimal quality history for Quality view verification
        service.save_settings({'quality': {**service.quality.plan, 'all': True, 'enabled': True}})
        now_ts = int(now.timestamp())
        for idx, n in enumerate([lines[0], lines[1], lines[2], lines[3], other]):
            for step in range(8):
                at = now_ts - (7 - step) * 600
                service.quality.save(n, {
                    'at': at, 'regular': True, 'status': 'down' if step == 2 else 'up',
                    'first': step != 4, 'note': '',
                    'ms': 48 + idx * 12, 'ip': f'103.152.220.{40 + idx}', 'ip_source': 'cf',
                }, at, 10, cost=20000)

        class FixtureControl:
            selection_lock = threading.RLock()
            selected = lines[1]['name']
            calls = []
            synced_ids = [n['id'] for n in lines]

            def status(self, profile):
                allowed = profile == primary
                return {
                    'profile_id': profile, 'available': allowed, 'can_switch': allowed,
                    'reason': '' if allowed else '不是当前 Clash 列表', 'mode': 'rule',
                    'switchable_ids': self.synced_ids if allowed else [],
                    'groups': [{'name': '节点选择', 'selected': self.selected,
                                'members': [n['name'] for n in lines]}] if allowed else [],
                }

            def select(self, profile, node_id, group):
                assert profile == primary and group == '节点选择'
                self.selected = next(n['name'] for n in lines if n['id'] == node_id)
                self.calls.append((profile, node_id, group))
                return {'verified': True, 'persisted': True, 'selected': self.selected, 'group': group}

        control = FixtureControl()
        service.control = control
        service.ping0_runner.query = lambda ip: {'status': 'ok', 'ip': ip, 'score': 6, 'label': '极度纯净'}
        service.ping0_runner.opener = lambda url: (_ for _ in ()).throw(AssertionError('Unexpected browser open'))

        commands = []
        updater = app_update.AppUpdate(Path(temporary), commands.append)
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler(service, 'fixture-token', ROOT / 'ui', updater))
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        origin = f'http://127.0.0.1:{server.server_port}'
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        try:
            with opener.open(origin + '/') as resp:
                html = resp.read().decode()
                assert "script-src 'self'" in resp.headers.get('Content-Security-Policy', '')
            assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', html)
            assert assets, 'ui/ must contain built Vite assets'
            try:
                opener.open(origin + '/api/state')
                raise AssertionError('Unauthenticated API access must fail')
            except urllib.error.HTTPError as err:
                assert err.code == 403
            checks.append('asset CSP & auth boundary ok')

            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True)
                page = browser.new_page(viewport={'width': 1360, 'height': 860}, device_scale_factor=1.5)
                page.route('**/*', lambda r: r.continue_() if r.request.url.startswith(origin + '/') else r.abort())
                page.set_default_timeout(12000)
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))

                page.goto(origin + '/#token=fixture-token')
                # 1. 线路页、窗口标题与当前使用的线路
                expect(page).to_have_title('云鉴 V' + service.state()['version'])
                expect(page.locator('.r-sidebar > .r-nav:first-child')).to_be_visible()
                expect(page.locator('.r-sidebar .r-brand, .r-sidebar img')).to_have_count(0)
                expect(page.locator('.r-nav button').first).to_have_accessible_name('线路')
                # 单个可切换分组不显示换用组菜单，当前线路由卡片标明。
                expect(page.locator('.cl-group-chip')).to_have_count(0)
                current = page.locator('#candidates .r-card.r-current')
                expect(current).to_have_attribute('data-node', lines[1]['id'])
                expect(current).to_contain_text('使用中')
                expect(page.locator('#candidates .r-card')).to_have_count(5)
                assert not page.evaluate('document.documentElement.scrollWidth > document.documentElement.clientWidth')
                page.screenshot(path=str(output / '01-lines.png'))
                checks.append('window title, sidebar & selected line ok')

                # 2. 点击首选卡换用，核验持久化调用
                best_card = page.locator(f'.r-card[data-node="{lines[0]["id"]}"]')
                best_card.locator('[data-action="switch"]').click()
                expect(page.locator('#toast')).to_contain_text('已换用并保存')
                expect(current).to_have_attribute('data-node', lines[0]['id'])
                expect(current).to_contain_text('使用中')
                assert control.calls[-1][1] == lines[0]['id']
                checks.append('one-click switch verified')

                # 3. 点击卡片标题打开右侧检查器抽屉 + Ping0 补测 + 换算说明
                best_card.get_by_role('heading').click()
                insp = page.locator('.cl-inspector')
                expect(insp).to_be_visible()
                expect(insp).to_contain_text('日本 · 东京原生 01')
                insp.get_by_role('button', name='Ping0 补测').click()
                expect(insp).to_contain_text('94')
                page.screenshot(path=str(output / '02-inspector.png'))
                insp.get_by_role('tab', name='换算说明').click()
                expect(insp.get_by_role('heading', name='近 7 天连通率')).to_be_visible()
                expect(insp.get_by_role('heading', name='监控质量分')).to_be_visible()
                expect(insp).to_contain_text('100 − 4 = 96 分')
                page.keyboard.press('Escape')
                expect(insp).to_have_count(0)
                checks.append('inspector drawer & Ping0 & risk tabs ok')

                # 4. 收藏页
                page.locator('.r-nav').get_by_role('button', name='收藏').click()
                expect(page.locator('#favorites-grid .r-card')).to_have_count(3)
                checks.append('favorites cross-profile view ok')

                # 5. 质量监控页 + 右侧监控检查器 + 怎么算
                page.locator('.r-nav').get_by_role('button', name='监控').click()
                expect(page.locator('.q-row')).to_have_count(7)
                page.screenshot(path=str(output / '03-quality.png'))
                # A press on the top half must not move the heart out from under the pointer.
                target = lines[0]
                row = page.get_by_role('button', name='查看质量 ' + target['name'], exact=True)
                heart = page.locator('.q-item').filter(has=row).locator('.q-heart')
                expect(heart).to_have_attribute('aria-pressed', 'true')
                for saved in (False, True):
                    heart.scroll_into_view_if_needed()
                    box = heart.bounding_box()
                    page.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2 - 5)
                    page.mouse.down()
                    try:
                        assert heart.bounding_box() == box, 'Heart moved during press'
                    finally:
                        page.mouse.up()
                    expect(heart).to_have_attribute('aria-pressed', str(saved).lower())
                    expect(heart).to_be_enabled()
                    assert (target['id'] in service.quality.favorites()) == saved
                    expect(page.locator('.cl-inspector')).to_have_count(0)
                checks.append('stationary heart and persisted favorite toggles ok')

                # A click near the outer edge must count even while a slower period is pending.
                period = page.get_by_role('group', name='统计时段')
                bars = page.locator('.q-row').first.locator('.q-trend i')
                held = []
                delayed = origin + '/api/quality?days=365'
                page.route(delayed, lambda route: held.append(route), times=1)
                with page.expect_request(delayed):
                    period.click(position={'x': period.bounding_box()['width'] - 2, 'y': 2})
                expect(period.get_by_role('button', name='365天')).to_have_attribute('aria-pressed', 'true')
                expect(page.locator('.q-main')).to_have_attribute('aria-busy', 'true')
                expect(page.locator('.q-view-header h1 [role=status]')).to_contain_text('365 天')
                period.click(position={'x': 2, 'y': 2})
                expect(bars).to_have_count(24)
                held[0].abort()
                expect(page.locator('.q-main')).to_have_attribute('aria-busy', 'false')
                expect(page.locator('.q-labels')).to_contain_text('监控小时')
                def hover_style(cell, *expected, capture=None):
                    assert cell.get_attribute('title') is None
                    cell.hover()
                    tip = page.locator('.q-trend-info')
                    expect(tip).to_be_visible()
                    for label in expected:
                        expect(tip).to_contain_text(label)
                    style = tip.evaluate('''el => [el, el.parentElement].map(node => {
                        const s = getComputedStyle(node)
                        return [s.fontSize, s.color, s.backgroundColor, s.padding, s.gap, s.borderRadius]
                    })''')
                    if capture:
                        page.screenshot(path=str(output / capture), scale='css', animations='disabled')
                    page.mouse.move(2, 2)
                    expect(tip).to_have_count(0)
                    return style

                reference = hover_style(bars.last)
                quality_cell = page.locator('.q-row .q-coverage').first
                assert hover_style(quality_cell, '近 24 小时', '有效检测') == reference
                assert hover_style(page.locator('.q-labels').get_by_text('监控小时'), '北京时间') == reference
                for days in (30, 90, 180, 365):
                    period.get_by_role('button', name=f'{days}天').click()
                    expect(bars).to_have_count(30)
                    expect(page.locator('.q-row .q-coverage').first).to_contain_text(f'/{days} 天')
                    expect(page.locator('.q-labels')).to_contain_text('监控天数')
                expect(page.locator('.q-month-header')).to_contain_text('12–13 天/格')
                page.screenshot(path=str(output / 'monitor-year.png'), scale='css')
                assert hover_style(quality_cell, '近 365 天', '晚高峰覆盖', capture='monitor-coverage.png') == reference
                period.get_by_role('button', name='7天').click()
                expect(bars).to_have_count(28)
                checks.append('period edge clicks, loading feedback and rapid switching ok')
                page.locator('.q-row').first.click()
                q_insp = page.locator('.cl-inspector')
                expect(q_insp).to_be_visible()
                q_insp.locator('.q-calc summary').click()
                expect(q_insp).to_contain_text('综合分')
                expect(q_insp.locator('.q-calc')).to_contain_text('÷ 3 × 87.5%')
                page.keyboard.press('Escape')
                page.get_by_role('tab', name='订阅', exact=True).click()
                page.get_by_role('combobox', name='订阅排序').select_option('overall')
                page.get_by_role('button', name='怎么算').click()
                expect(page.locator('.q-sub-method')).to_contain_text('÷ 3 × 87.5%')
                checks.append('node and subscription formulas include final connectivity')

                fixture_lines = [dict(id=n['id'], metricId=n['id'], name=n['name'], profile_name='订阅测试')
                                 for n in lines[:3]]
                def failover_preview(route):
                    if route.request.post_data_json:
                        return route.fallback()
                    route.fulfill(json={'ids': [n['id'] for n in fixture_lines],
                                        'lines': fixture_lines, 'installed': False})
                page.route(origin + '/api/ai-failover', failover_preview)
                # 6. AI 主备页 + 3 张设备开关卡 + 141 域名搜索
                page.locator('.r-nav').get_by_role('button', name='AI 主备').click()
                expect(page.locator('.ai-device-card')).to_have_count(3)
                expect(page.locator('.ai-head')).to_contain_text('监控天数')
                period.get_by_role('button', name='365天').click()
                expect(page.locator('.ai-row .q-coverage').first).to_contain_text('/365 天')
                ai_cell = page.locator('.ai-row .q-coverage').first
                assert hover_style(ai_cell, '最早监测', '晚高峰覆盖', capture='ai-coverage.png') == reference
                assert hover_style(page.locator('.ai-head').get_by_text('监控天数'), '北京时间') == reference
                checks.append('coverage tooltips match trend cells in both views')
                for width in [780, 1180, 1360]:
                    page.set_viewport_size({'width': width, 'height': 860})
                    cell = page.locator('.ai-row .q-coverage').first
                    assert cell.evaluate('(el) => el.scrollWidth <= el.clientWidth && el.getBoundingClientRect().right < innerWidth')
                page.get_by_role('button', name='切换记录', exact=True).click()
                expect(page.get_by_role('group', name='记录时段').get_by_role('button', name='365天')).to_have_attribute('aria-pressed', 'true')
                page.keyboard.press('Escape')
                period.get_by_role('button', name='7天').click()
                ios = page.get_by_role('switch', name='同步小火箭')
                expect(ios).to_have_attribute('aria-checked', 'false')
                ios.click()
                expect(ios).to_have_attribute('aria-checked', 'true')
                page.locator('.r-nav').get_by_role('button', name='监控').click()
                expect(ios).to_have_count(0)
                page.locator('.r-nav').get_by_role('button', name='AI 主备').click()
                expect(ios).to_have_attribute('aria-checked', 'true')
                ios.click()
                expect(ios).to_have_attribute('aria-checked', 'false')
                checks.append('AI sync target survives page navigation')
                page.screenshot(path=str(output / '04-ai-failover.png'))
                # 打开分流域名弹窗并验证 141 条搜索
                page.get_by_role('button', name='更多操作', exact=True).click()
                expect(page.get_by_role('menuitem', name='配置版本与备份')).to_be_visible()
                expect(page.get_by_role('menuitem', name='立即刷新')).to_be_visible()
                page.get_by_role('menuitem', name='AI 分流域名').click()
                dlg = page.get_by_role('dialog')
                expect(dlg).to_be_visible()
                dlg.get_by_role('button', name='小火箭').click()
                search = dlg.get_by_role('searchbox', name='搜索公司或域名')
                search.fill('https://HATCH.MetaAIVM.com:443/api')
                expect(dlg.locator('tbody tr')).to_have_count(1)
                expect(dlg.locator('tbody')).to_contain_text('metaaivm.com')
                page.screenshot(path=str(output / '05-ai-domains.png'))
                dlg.get_by_role('button', name='关闭').click()
                checks.append('AI failover device cards & 141 domain search ok')

                # 7. 设置与任务中心
                expect(page.get_by_role('link', name='GitHub', exact=True)).to_have_attribute(
                    'href', app_update.REPOSITORY)
                page.get_by_role('button', name='设置', exact=True).click()
                set_dlg = page.get_by_role('dialog')
                expect(set_dlg).to_be_visible()
                set_dlg.get_by_role('tab', name='常规', exact=True).click()
                expect(set_dlg.get_by_text('24 小时自动检测', exact=True)).to_be_visible()
                expect(set_dlg).to_contain_text(re.compile('登录 Windows 后|请在 Windows 安装版云鉴中设置开机启动'))
                # 没有排队或检测任务时，从设置中的记录页查看进度和日志。
                expect(page.locator('.cl-task-pill')).to_have_count(0)
                records = set_dlg.get_by_role('tab', name='记录', exact=True)
                records.click()
                expect(records).to_have_attribute('aria-selected', 'true')
                expect(set_dlg.get_by_role('button', name='进度', exact=True)).to_have_attribute('aria-pressed', 'true')
                log = set_dlg.get_by_role('button', name='日志', exact=True)
                log.click()
                expect(log).to_have_attribute('aria-pressed', 'true')
                set_dlg.get_by_role('button', name='完成').click()
                expect(set_dlg).to_have_count(0)
                checks.append('settings & tasks dialogs ok')

                # 8. 用模拟发布信息验证更新按钮、进度、就绪和取消，不访问 GitHub。
                page.get_by_role('button', name='设置', exact=True).click()
                set_dlg.get_by_role('tab', name='更新', exact=True).click()
                option = set_dlg.get_by_role('switch', name='自动更新')
                expect(option).to_be_checked()
                expect(set_dlg.get_by_role('link', name='发布记录')).to_have_attribute(
                    'href', app_update.RELEASES)
                with patch.object(app_update, 'latest', return_value={'version': app_update.VERSION}):
                    set_dlg.get_by_role('button', name='检查更新').click()
                    expect(set_dlg).to_contain_text('已是最新版本')
                page.screenshot(path=str(output / '06-update.png'))
                set_dlg.get_by_role('button', name='完成').click()
                updater.update(phase='downloading', version='1.2.3', downloaded=37, size=100)
                notice = page.locator('.update-notice')
                expect(notice).to_contain_text('37%')
                notice.click()
                expect(set_dlg.get_by_role('tab', name='更新', exact=True)).to_have_attribute('aria-selected', 'true')
                expect(set_dlg.get_by_role('progressbar')).to_have_attribute('value', '37')
                updater.update(phase='ready', downloaded=100, notes='测试版本说明')
                expect(set_dlg.get_by_role('button', name='立即更新并重启')).to_be_enabled()
                page.screenshot(path=str(output / '07-update-ready.png'))
                option.click()
                expect(option).not_to_be_checked()
                expect(set_dlg.get_by_role('button', name='下载更新')).to_be_visible()
                assert commands == ['cancel']
                checks.append('GitHub link, check, progress, deferred install & opt-out ok')

                assert not errors, f'Unexpected browser errors: {errors}'
                browser.close()
        finally:
            server.shutdown()
            server.server_close()

    print('CLARITY ACCEPTANCE PASSED:')
    for c in checks:
        print(' -', c)


if __name__ == '__main__':
    main()
