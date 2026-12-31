"""Exercise the real timeline against a private, offline catalog and a fake clock."""
from datetime import datetime
from http.server import ThreadingHTTPServer
from pathlib import Path
import re
import sys
import tempfile
import threading
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from main import handler
from quality import DAY, ZONE
from service import Service
from test_quality_history import korea
from test_review_policy import success
from test_service import FakeDetector, FakeNetwork


def seed(service):
    source = service.subscriptions.add('Example Network', url='https://fixture.invalid/feed')
    today = datetime.now(ZONE).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    service.save_settings({'paused': True})
    monitor = service.quality

    def refresh(host):
        with patch('subscriptions.fetch_yaml', return_value={'proxies': [
                korea(host), korea('c.invalid', name='Korea 04'), korea('d.invalid', name='Japan 05-az')]}):
            service.subscriptions.refresh(source)
        return service.subscriptions.nodes(source)

    def up(node, when, first=True):
        monitor.save(node, {'status': 'up', 'first': first, 'ms': 126, 'note': ''}, when, 30)

    old, other, offline = refresh('a.invalid')
    for i in range(24):
        monitor.save(other, {'status': 'down', 'note': '超时'}, today - 10 * DAY + i * 3600, 30)
    for i in range(24):
        up(old, today - 4 * DAY + i * 3600)
        up(other, today - 3 * DAY + i * 3600)
    now = datetime.now(ZONE).timestamp()
    for i in range(8):
        monitor.save(offline, {'status': 'down', 'note': '超时'}, now - (8 - i) * 3600, 30)
    up(old, today - 3 * DAY + 120)
    new, _, _ = refresh('b.invalid')
    for i in range(7):
        up(new, today - DAY + (8 + i) * 3600, i != 1)
    monitor.save(new, {'status': 'down', 'note': '超时'}, today - DAY + 16 * 3600, 30)
    up(new, today - DAY + 17 * 3600)
    for node, risk in zip(service.subscriptions.nodes(source), [70, 30, 0]):
        service.store.add(node, dict(success(score=risk), fingerprint=node['fingerprint']))
    return new


def verify_subscriptions(page, service, output):
    pick = page.get_by_role('tab', name='订阅', exact=True)
    nodes = page.get_by_role('tab', name='节点', exact=True)
    search = page.get_by_role('textbox', name='搜索监控线路')
    search.fill('Korea 04')
    expect(page.locator('.q-row')).to_have_count(1)
    nodes.press('ArrowRight')
    expect(pick).to_have_attribute('aria-selected', 'true')
    expect(page.locator('.q-sub-title')).to_contain_text('3 / 3 个节点参评')
    pick.press('ArrowLeft')
    expect(search).to_have_value('Korea 04')
    pick.click()
    for days, label in [(7, r'^7\s*天$'), (30, r'^30\s*天$')]:
        page.get_by_role('group', name='统计时段').get_by_role('button', name=re.compile(label)).click()
        rows = service.quality.overview(days)['rows']
        total = sum(r['stats']['score'] for r in rows)
        score = f'{total / len(rows):.1f}'
        expect(page.locator('.q-sub-score strong')).to_have_text(score)
        page.get_by_role('button', name='怎么算', exact=True).click()
        expect(page.locator('.q-sub-method')).to_contain_text(f'{total} ÷ 3 ≈ {score}')
        page.get_by_role('button', name='怎么算', exact=True).click()
    for width in [1180, 940, 780]:
        page.set_viewport_size({'width': width, 'height': 640})
        header = page.locator('.q-view-header').bounding_box()
        tabs = page.get_by_role('tablist', name='监控视图').bounding_box()
        assert abs(header['x'] + header['width']/2 - tabs['x'] - tabs['width']/2) < 2
        assert page.locator('.q-subscriptions').evaluate('e => e.scrollWidth <= e.clientWidth + 1')
        page.screenshot(path=str(output / f'subscriptions-{width}.png'))
    page.get_by_role('button', name='查看Example Network的节点').click()
    expect(nodes).to_have_attribute('aria-selected', 'true')
    expect(search).to_have_value('')
    expect(page.locator('.q-row')).to_have_count(3)
    expect(page.get_by_role('combobox', name='监控排序')).to_have_value('quality')
    expect(page.locator('.q-row').first.locator('.q-trend i')).to_have_count(30)
    pick.click()
    order = page.get_by_role('combobox', name='订阅排序')
    expect(order.locator('option')).to_have_text(['质量优先', '纯净度优先', '综合排名'])
    # Offline Japan still contributes to both subscription averages.
    assert sum(r['rating']['overall'] is not None for r in rows) == 2
    quality = round(sum(r['stats']['score'] for r in rows) / len(rows), 1)
    purity_total = sum(r['rating']['purity'] for r in rows)
    purity = round(purity_total / len(rows), 1)
    rate = round(sum(r['stats']['rate'] for r in rows) / len(rows), 1)
    overall = (quality + 2 * purity) / 3 * (rate / 100)
    for key, label in [('purity', '纯净度'), ('overall', '综合分')]:
        order.select_option(key)
        expect(page.locator('.q-subscriptions th[aria-sort=descending]')).to_have_text(label)
        if key == 'overall':
            expect(page.locator('.q-sub-title')).to_contain_text('共 3 个节点')
            formula = f'（{quality:.1f} + {purity:.1f} × 2）÷ 3 × {rate:.1f}% ≈ {overall:.1f}'
            expect(page.locator('td[data-metric=overall]')).to_have_attribute('title', formula)
        else:
            expect(page.locator('.q-sub-title')).to_contain_text('3 / 3 个节点参评')
            formula = f'{purity_total:g} ÷ 3 ≈ {purity:.1f}'
        expect(page.locator('.q-sub-score strong')).to_have_text(f'{overall if key == "overall" else purity:.1f}')
        page.get_by_role('button', name='怎么算', exact=True).click()
        expect(page.locator('.q-sub-method')).to_contain_text(formula)
        assert page.locator('.q-subscriptions').evaluate('e => e.scrollWidth <= e.clientWidth + 1')
        page.get_by_role('button', name='查看Example Network的节点').press('Enter')
        expect(page.get_by_role('combobox', name='监控排序')).to_have_value(key)
        expect(page.locator('.q-row').first.locator('.q-trend i')).to_have_count(30)
        pick.click()
        expect(order).to_have_value(key)


def verify(root, service, output, node):
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler(service, 'fixture-token', root / 'ui'))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f'http://127.0.0.1:{server.server_port}'
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page(viewport={'width': 1260, 'height': 880}, timezone_id='America/Chicago')
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.route('**/*', lambda r: r.continue_() if r.request.url.startswith(origin + '/') else r.abort())
            page.set_default_timeout(8000)
            page.goto(origin + '/#token=fixture-token')
            page.get_by_role('button', name=re.compile('^(质量)?监控$')).first.click()
            period = page.get_by_role('group', name='统计时段')
            page.get_by_role('combobox', name='监控排序').select_option('quality')
            period.get_by_role('button', name=re.compile(r'^30\s*天$')).click()
            row = page.get_by_role('button', name='查看质量 ' + node['name'], exact=True)
            bars = row.locator('.q-trend i')
            expect(bars).to_have_count(30)
            rows = page.locator('.q-row')
            expect(rows.first).to_have_attribute('aria-label', '查看质量 Korea 02')
            score = str(service.quality.overview(30, node['id'])['rows'][0]['stats']['score'])
            expect(row.locator('.q-score')).to_have_text(score)
            expect(bars.nth(25)).to_have_attribute('data-level', '1')
            expect(bars.nth(25)).not_to_have_class('q-partial')
            expect(bars.nth(26)).to_have_class('q-partial')
            expect(bars.nth(27)).to_have_attribute('data-level', '0')
            expect(bars.nth(28)).to_have_attribute('data-level', '3')
            expect(page.locator('.q-month-header')).to_be_visible()
            bars.nth(26).hover()
            tip = page.locator('.q-trend-info')
            expect(tip).to_contain_text('1 个小时有记录')
            expect(tip).to_contain_text('00:02:00')
            page.screenshot(path=str(output / 'month.png'))
            page.mouse.move(20, 30)
            row.click()
            detail = page.get_by_role('dialog')
            expect(detail.locator('.q-month-dates > span')).to_have_count(5)
            expect(detail.locator('.q-current-config')).to_have_count(0)
            expect(detail).not_to_contain_text('当前配置')
            expect(detail).not_to_contain_text('时段质量')
            metric = detail.locator('.q-metrics > div').filter(has=page.get_by_text('质量', exact=True))
            expect(metric).to_have_count(1)
            expect(metric.locator('strong')).to_have_text(re.compile('^' + score + '( / 100)?$'))
            expect(detail.locator('.q-metrics')).to_contain_text('34 次')
            expect(detail.locator('.q-history')).to_contain_text('首次测到新配置')
            expect(detail.locator('.q-history')).to_contain_text('08:00')
            detail.get_by_role('button', name='最近检查').click()
            expect(detail.locator('.q-history')).not_to_contain_text('首次测到新配置')
            detail.get_by_role('button', name='变化记录').click()
            expect(detail.locator('.q-history')).to_contain_text('首次测到新配置')
            detail.locator('.q-trend i').nth(28).hover()
            expect(tip).to_contain_text('测到恢复')
            expect(tip).not_to_contain_text('首次测到新配置')
            expect(tip).to_contain_text('17:00:00')
            page.screenshot(path=str(output / 'configuration.png'))
            page.mouse.move(20, 30)
            expect(tip).to_have_count(0)
            for width, height in [(1120, 720), (900, 650)]:
                page.set_viewport_size({'width': width, 'height': height})
                expect(metric).to_be_visible()
                assert detail.evaluate('el => el.scrollWidth <= el.clientWidth + 1')
                detail.locator('.q-calc summary').click()
                expect(detail.locator('.q-calc')).to_contain_text('24 个小时')
                detail.locator('.q-calc summary').click()
            page.get_by_role('button', name='关闭', exact=True).last.click()
            page.set_viewport_size({'width': 1260, 'height': 880})
            for label, count in [(r'24\s*(小时|h)', 24), (r'7\s*天', 28), (r'30\s*天', 30)]:
                period.get_by_role('button', name=re.compile('^' + label + '$')).click()
                expect(bars).to_have_count(count)
                if count == 24:
                    offline = page.get_by_role('button', name='查看质量 Japan 05-az', exact=True)
                    expect(offline.locator('.q-score')).to_have_text(re.compile('^0(未连通|断线)$'))
                if count == 28:
                    expect(rows.first).to_have_attribute('aria-label', '查看质量 Korea 04')
                if count == 30:
                    expect(rows.first).to_have_attribute('aria-label', '查看质量 Korea 02')
                    expect(row.locator('.q-score')).to_have_text(score)
            verify_subscriptions(page, service, output)
            assert not errors, errors
            assert not service.detector.calls
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    output = ROOT / 'test-results' / 'quality-history'
    output.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        service = Service(temp, 'unused', roots=[], start=False, detector=FakeDetector(), network=FakeNetwork())
        node = seed(service)
        verify(ROOT, service, output, node)
        print('PASS: single period score, rank changes, configuration events, recovery, all periods and widths')
