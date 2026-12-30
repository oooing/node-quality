"""Exercise the actual app host with a disposable profile and a fake selector."""
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys
import json
import tempfile
import threading
from unittest.mock import Mock, patch

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from main import handler
from ai_domains import COMPANY_DOMAINS
from service import Service
from test_ai_failover import Fixture
from test_service import FakeDetector, FakeNetwork


def shadowrocket_flow(page, click, target, table, f, output):
    """Run against the actual UI and handler, replacing only network boundaries."""
    from catalog import PanelError
    from ai_nas import DOMAINS
    click('小火箭')
    expect(table.locator('tbody tr')).to_have_count(len(DOMAINS))
    expect(table.get_by_role('row').filter(has_text='muse.ai')).to_contain_text('配置规则')
    search = page.get_by_role('searchbox', name='搜索公司或域名')
    search.fill('Meta')
    expect(table.locator('tbody tr')).to_have_count(len(COMPANY_DOMAINS['Meta']))
    expect(table.locator('th[scope=rowgroup]')).to_have_count(1)
    page.get_by_role('dialog').screenshot(path=str(output/'meta-domain-search.png'))
    search.fill('https://HATCH.MetaAIVM.com:443/api')
    expect(table.locator('tbody tr')).to_have_count(1)
    expect(table.locator('tbody')).to_contain_text('metaaivm.com')
    search.fill('notmetaaivm.com')
    expect(table.locator('tbody tr')).to_have_count(0)
    search.fill('')
    click('关闭')
    target.select_option('ios')
    click('保存并应用')
    dialog = page.get_by_role('dialog')
    expect(dialog.get_by_text('发布小火箭配置', exact=True)).to_be_visible()
    expect(dialog.get_by_text('首次发布', exact=False)).to_be_visible()
    page.screenshot(path=str(output/'shadowrocket-settings.png'),animations='disabled')
    remote_state = dict(id='00000000-0000-0000-0000-000000000000', key='a'*48)

    def remote(connection, action, **data):
        assert connection['host']=='192.168.20.5'
        if action=='revoke':
            return {'revoked':True}
        if action=='publish':
            if data.get('bundle'):
                assert len(data['config']['order'])==2
                remote_state['bundle']=dict(counts=[45,34],absent=[],skipped=0,sha256='d'*64,length=33000)
            else:
                assert 'fallback,日本 01,备线 B,url=' in data['config']
            remote_state['version'] = data['version']
        return remote_state

    with patch('shadowrocket_nas.remote', side_effect=remote) as service, \
            patch('shadowrocket_nas.check_download') as verify, patch('ai_nas.execute') as nas:
        click('预览配置')
        expect(dialog.get_by_role('alert')).to_contain_text('同名')
        dialog.locator('.sr-alias input').last.fill('备线 B')
        click('预览配置')
        expect(dialog.locator('pre')).to_contain_text('fallback,日本 01,备线 B,url=')
        expect(dialog.locator('pre')).not_to_contain_text('local-test-secret')
        click('导出 .conf')
        expect(dialog.get_by_text('已导出到',exact=False)).to_be_visible()
        expect(dialog.locator('.sr-guide')).to_contain_text('首页 → 全局路由')
        expect(dialog.locator('.sr-guide')).not_to_contain_text('立即更新')
        assert not service.called and not nas.called
        dialog.get_by_label('NAS 地址').fill('192.168.20.5')
        dialog.get_by_label('SSH 用户').fill('test')
        click('发布到 NAS')
        expect(dialog.get_by_text('小火箭配置已发布',exact=True)).to_be_visible()
        expect(dialog.locator('.sr-link > svg')).to_have_count(1)
        assert service.call_count == verify.call_count == 1 and not nas.called
        assert not f.calls and not f.updates and f.script.read_bytes()==f.original
        page.screenshot(path=str(output/'shadowrocket-published.png'),animations='disabled')
        dialog.locator('.sr-guide summary').click()
        expect(dialog.locator('.sr-guide')).to_contain_text('chatgpt.com')
        expect(dialog.locator('.sr-guide')).to_contain_text('自动后台更新')
        dialog.locator('.sr-order summary').click()
        expect(dialog.locator('.sr-order li b')).to_have_text(['日本 01','备线 B'])
        expect(dialog.locator('.sr-order li').last).to_be_in_viewport()
        last_row = dialog.locator('.sr-order li').last.bounding_box()
        footer = dialog.locator('.r-dialog-foot').bounding_box()
        assert last_row['y'] + last_row['height'] <= footer['y'] + 1, (last_row, footer)
        page.screenshot(path=str(output/'shadowrocket-verify.png'),animations='disabled')
        click('完成')
        click('小火箭设置')
        dialog.locator('.sr-order summary').click()
        expect(dialog.locator('.sr-order li b')).to_have_text(['日本 01','备线 B'])
        click('查看链接')
        expect(dialog.locator('.sr-link > svg')).to_have_count(1)
        expect(dialog.locator('.sr-order')).to_have_count(1)
        assert service.call_args.args[1]=='link'
        click('完成')
        # The last published list can be longer than the current two-line draft.
        import shadowrocket
        old_settings = shadowrocket.read_settings(f.feature.directory)
        old_settings['published'].update(ids=[str(i) for i in range(12)],
                                         names=[f'示例线路 {i + 1}' for i in range(12)])
        with patch('shadowrocket.read_settings', return_value=old_settings):
            page.set_viewport_size({'width':970,'height':580})
            click('小火箭设置')
            expect(dialog.get_by_text('当前清单与上次写入的清单不同。')).to_be_visible()
            dialog.locator('.sr-order summary').click()
            rows = dialog.locator('.sr-order li')
            expect(rows).to_have_count(12)
            expect(rows.first).to_be_in_viewport()
            rows.last.scroll_into_view_if_needed()
            expect(rows.last).to_be_in_viewport()
            expect(dialog.locator('.r-dialog-foot')).to_be_in_viewport()
            assert dialog.locator('.nas-body').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
            page.screenshot(path=str(output/'shadowrocket-long.png'),animations='disabled')
            dialog.get_by_role('button',name='关闭',exact=True).last.click()
            page.set_viewport_size({'width':1180,'height':760})
        target.select_option('both-ios')
        verify.side_effect = PanelError('下载未确认')
        click('保存并应用')
        expect(dialog.get_by_role('alert')).to_contain_text('其他目标尚未同步')
        assert not nas.called and not f.calls and not f.updates
        dialog.get_by_role('button',name='关闭',exact=True).last.click()
        verify.side_effect = None
        with patch('ai_nas.make_plan',return_value={}):
            target.select_option('nas-ios')
            click('保存并应用')
            expect(dialog.get_by_text('小火箭配置已发布',exact=False)).to_be_visible()
            expect(dialog.get_by_label('NAS 地址')).to_be_visible()
            assert not nas.called and not f.calls
            dialog.get_by_role('button',name='关闭',exact=True).click()
        target.select_option('local-ios')
        previous = f.feature.run
        local_calls = []
        def local_target(request):
            if request.get('action')=='publish':
                local_calls.append(request)
                raise PanelError('模拟本机无法加载')
            return previous(request)
        with patch.object(f.feature, 'run', side_effect=local_target):
            click('保存并应用')
            expect(dialog.get_by_text('部分同步完成')).to_be_visible()
            expect(dialog.get_by_role('alert')).to_have_text('模拟本机无法加载')
            expect(dialog.locator('.nas-results')).to_contain_text('下载内容已核对')
            assert len(local_calls)==1 and not nas.called
            click('完成')
        target.select_option('ios')
        click('小火箭设置')
        click('停用链接')
        click('确认停用')
        expect(dialog.get_by_text('旧链接已停用',exact=False)).to_be_visible()
        assert service.call_args.args[1]=='revoke'
        click('合并订阅')
        expect(dialog.locator('.sr-sources')).to_contain_text('2 个订阅')
        expect(dialog.locator('.sr-sources')).to_contain_text('节点及密码')
        expect(dialog.locator('.sr-alias')).to_have_count(0)
        expect(dialog.get_by_text('导出 .conf')).to_have_count(0)
        page.screenshot(path=str(output/'shadowrocket-bundle.png'),animations='disabled')
        demo = dict(order=['日本 01（订阅2）','日本 01（订阅1）'],domains=DOMAINS,
                    sources=[dict(file=f'yj-nas-{i:020d}.yaml',suffix=f'（订阅{i}）') for i in (2,1)])
        with patch('shadowrocket.bundle_plan',return_value=demo),patch('shadowrocket_nas.check_bundle') as head:
            click('发布合并订阅')
            expect(dialog.locator('.sr-report')).to_contain_text('79 个节点')
            expect(dialog.locator('.sr-guide')).to_contain_text('打开时更新')
            expect(dialog.locator('.sr-link > svg')).to_have_count(1)
            expect(dialog.get_by_role('button', name='小火箭扫码')).to_have_attribute('aria-pressed','true')
            expect(dialog.locator('.sr-scan-tip')).to_contain_text('「配置」')
            assert head.call_args.args[0].endswith('/Yunjian.yaml')
            page.screenshot(path=str(output/'shadowrocket-bundle-qr.png'),animations='disabled')
            click('系统相机')
            expect(dialog.locator('.sr-scan-tip')).to_contain_text('在 Shadowrocket 中打开')
            expect(dialog.locator('.sr-link > svg')).to_have_count(1)
            assert head.call_count==1
            click('完成')
            with patch('shadowrocket_nas.download_headers', side_effect=[
                    {}, {'Content-Type':'text/plain', 'Content-Length':'33000', 'X-Yunjian-Digest':'c'*64}]):
                before = service.call_count
                click('小火箭配置')
                expect(dialog.get_by_role('alert')).to_contain_text('无法从局域网读取')
                expect(dialog.locator('svg[role="img"]')).to_have_count(0)
                click('重试')
                expect(dialog.locator('.sr-network')).to_contain_text('192.168.20.5:18440')
                expect(dialog).to_contain_text('2 份订阅 · 2 条主备')
                code = dialog.locator('.sr-quick-main > svg')
                expect(code).to_have_count(1)
                expect(dialog.get_by_role('button', name='小火箭扫码')).to_have_attribute('aria-pressed','true')
                expect(dialog.locator('.sr-scan-tip')).to_contain_text('打开小火箭「配置」')
                expect(dialog).to_contain_text('Yunjian.conf')
                assert 'a'*48 not in dialog.inner_text()
                page.screenshot(path=str(output/'shadowrocket-quick.png'), animations='disabled')
                # Expanding help can move the dialog by a fraction of a pixel.
                # Compare QR modules, not the antialiasing of a screenshot.
                modules = code.locator('path').last
                app_code = modules.get_attribute('d')
                assert app_code
                code.screenshot(path=str(output/'shadowrocket-quick-code.png'))
                click('系统相机')
                expect(dialog.get_by_role('button', name='系统相机')).to_have_attribute('aria-pressed','true')
                expect(dialog.locator('.sr-scan-tip')).to_contain_text('苹果相机')
                assert modules.get_attribute('d') != app_code
                code.screenshot(path=str(output/'shadowrocket-camera-code.png'))
                dialog.get_by_text('扫码后没反应？',exact=True).click()
                expect(dialog.locator('.sr-scan-help')).to_contain_text('订阅名可能显示为 NAS 地址')
                expect(dialog.locator('.sr-scan-help')).to_contain_text('本地网络')
                page.screenshot(path=str(output/'shadowrocket-camera.png'), animations='disabled')
                # Do not use the Windows clipboard during this test.
                page.evaluate("""Object.defineProperty(navigator, 'clipboard', {configurable:true,
                  value:{writeText:async value=>{window.copiedLink=value}}})""")
                click('复制配置链接')
                expect(dialog.get_by_text('已复制', exact=True)).to_be_visible()
                assert page.evaluate('window.copiedLink') == head.call_args.args[0]
                click('小火箭扫码')
                assert modules.get_attribute('d') == app_code
                dialog.get_by_text('如何启用和更新？',exact=True).click()
                expect(dialog.get_by_text('更新节点',exact=False)).to_be_visible()
                page.evaluate("() => {navigator.clipboard.writeText = async()=>{throw new Error('denied')}}")
                dialog.locator('.sr-scan .astryx-button').click()
                expect(dialog.get_by_label('配置链接', exact=True)).to_have_value(head.call_args.args[0])
                page.evaluate('delete navigator.clipboard; delete window.copiedLink')
                for width in [780,390,1180]:
                    page.set_viewport_size({'width':width,'height':640})
                    assert dialog.evaluate('e=>e.scrollWidth <= e.clientWidth+1')
                page.set_viewport_size({'width':1180,'height':760})
                page.keyboard.press('Escape')
                expect(dialog).not_to_be_visible()
                assert target.input_value()=='ios'
                assert [call.args[1] for call in service.call_args_list[before:]] == ['link','link']
                assert not f.calls and not nas.called
            click('小火箭设置')
            expect(dialog.locator('.sr-status')).to_contain_text('合并订阅')
            click('查看链接')
            expect(dialog.locator('.sr-guide')).to_contain_text('合并订阅')
            click('完成')
            click('保存并应用')
            expect(dialog.locator('.sr-report')).to_contain_text('79 个节点')
            assert head.call_count==2 and not nas.called and not f.calls
            click('完成')
            click('小火箭设置')
            click('停用链接')
            click('确认停用')
            expect(dialog.get_by_text('旧链接已停用',exact=False)).to_be_visible()
            dialog.get_by_role('button',name='关闭',exact=True).last.click()
    target.select_option('local')


def main():
    output = ROOT/'test-results'
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        f = Fixture(Path(tmp))
        service = Service(Path(tmp)/'app', Path('not-used'), roots=[Path(tmp)], start=False,
                          detector=FakeDetector(),network=FakeNetwork())
        service.ai_failover = f.feature
        service.control = f.control
        service.save_settings({'quality':{'all':True,'enabled':False}})
        overview = service.quality.overview
        def fixture_overview(days, key=None, *, include_all=False, cancelled=None):
            result = overview(days, key, include_all=include_all, cancelled=cancelled)
            if result is not None and include_all:
                for index, row in enumerate(result['rows']):
                    row['stats'] = {'score': {1: 65, 7: 69, 30: 77}[days], 'rate': 100,
                                    'mean': 1341, 'jitter': 443, 'comparisons': 3, 'changes': 0}
                    row['rating'] = {'purity': 8, 'overall': 28.3, 'review': index == 1}
            return result
        service.quality.overview = fixture_overview
        server = ThreadingHTTPServer(('127.0.0.1',0), handler(service,'ui-test',ROOT/'ui'))
        threading.Thread(target=server.serve_forever,daemon=True).start()
        origin = f'http://127.0.0.1:{server.server_port}'
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True)
                page = browser.new_page(viewport={'width':1180,'height':760})
                page.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
                page.set_default_timeout(5000)
                page.on('pageerror',lambda e:print(str(e)[:140]))
                page.goto(origin+'/#token=ui-test')
                def click(label):
                    page.get_by_role('button',name=label,exact=True).click()
                click('质量监控')
                for i in (1,2):
                    row = page.locator('.q-row').filter(has_text='订阅'+str(i)).first
                    row.click(button='right')
                    option = page.get_by_role('menuitem',name='加入 AI 主备')
                    expect(option).to_be_enabled()
                    if i == 1:
                        page.screenshot(path=str(output/'quality-context.png'))
                    option.click()
                    # The previous toast can remain visible while append is still in flight.
                    message = '首条为主线' if i == 1 else '已加入 AI 主备 · 备用 1'
                    expect(page.get_by_text(message, exact=False)).to_be_visible()
                    row.click(button='right')
                    expect(page.get_by_role('menuitem',name='已在 AI 主备中')).to_be_disabled()
                    page.keyboard.press('Escape')
                    expect(page.locator('.q-row')).to_have_count(3)
                assert not f.calls and not f.updates and f.script.read_bytes()==f.original
                click('AI 主备')
                target = page.get_by_role('combobox', name='同步目标')
                expect(target).to_have_value('local')
                click('分流域名')
                table = page.get_by_role('table', name='AI 域名规则')
                expect(table.get_by_role('columnheader')).to_have_text(['所属公司','域名','匹配范围','状态'])
                for domain, company in [('muse.ai','Meta'), ('claude.ai','Anthropic'), ('example.invalid','未识别')]:
                    group = table.locator('tbody').filter(has_text=domain)
                    expect(group.locator('th[scope="rowgroup"]')).to_have_text(company)
                expect(table.get_by_text('Meta', exact=True)).to_have_count(1)
                expect(table.locator('tbody th').filter(has_text='Meta')).to_have_attribute('rowspan', str(len(COMPANY_DOMAINS['Meta'])))
                domain_search = page.get_by_label('搜索公司或域名')
                domain_search.fill('https://hatch.metaaivm.com:443/')
                expect(table.locator('tbody tr')).to_have_count(1)
                expect(table.locator('tbody')).to_contain_text('metaaivm.com')
                expect(table.locator('tbody')).to_contain_text('待应用')
                domain_search.fill('www.facebook.com')
                expect(table.locator('tbody tr')).to_have_count(0)
                domain_search.fill('Anthropic')
                expect(table.locator('tbody tr')).to_have_count(len(COMPANY_DOMAINS['Anthropic']))
                domain_search.clear()
                expect(table.get_by_role('row').filter(has_text='muse.ai')).to_contain_text('待应用')
                expect(table.get_by_role('row').filter(has_text='example.invalid')).to_contain_text('仅此域名')
                expect(table).not_to_contain_text('private.invalid')
                page.screenshot(path=str(output/'ai-domains.png'), animations='disabled')
                click('NAS')
                expect(page.get_by_role('alert')).to_contain_text('NAS 设置')
                shadowrocket_flow(page, click, target, table, f, output)
                assert not f.calls and not f.updates and f.script.read_bytes()==f.original
                with patch('ai_nas.execute') as nas, patch('ai_nas.make_plan',return_value={}):
                    target.select_option('nas')
                    click('保存并应用')
                    page.get_by_label('NAS 地址').fill('192.168.20.5')
                    page.get_by_label('SSH 用户').fill('test')
                    expect(page.get_by_role('combobox', name='连通性检测')).to_have_count(0)
                    assert not nas.called
                    preview = dict(active='测试', revision='fixture', enabled=False,
                                   live=False, missing=[], members=[])
                    applied = dict(active='测试', revision='second', enabled=True,
                                   live=True, matches=True, current='日本 01（订阅1）',
                                   missing=[], members=['日本 01（订阅1）','日本 01（订阅2）'])
                    nas.side_effect = [preview, dict(applied)]
                    click('连接并同步')
                    expect(page.get_by_text('NAS 已接管 AI 流量')).to_be_visible()
                    assert nas.call_count == 2 and nas.call_args.args[2:] == ('apply','fixture')
                    page.screenshot(path=str(output/'nas-test.png'))
                    click('完成')
                    assert not f.calls and not f.updates and f.script.read_bytes()==f.original
                    nas.side_effect = [dict(mode='rule', rules=[
                        dict(proxy='云鉴主备', type='DomainSuffix', payload='muse.ai'),
                        dict(proxy='云鉴主备', type='Domain', payload='api.openai.com'),
                        dict(proxy='云鉴主备', type='Domain', payload='notopenai.com')])]
                    click('分流域名')
                    expect(table.get_by_role('row').filter(has_text='muse.ai')).to_contain_text('已加载')
                    openai = table.locator('tbody').filter(has_text='api.openai.com')
                    expect(openai.locator('th')).to_have_text('OpenAI')
                    expected_openai = len(COMPANY_DOMAINS['OpenAI']) + 1
                    expect(openai.locator('th')).to_have_attribute('rowspan',str(expected_openai))
                    expect(openai.locator('tr')).to_have_count(expected_openai)
                    expect(table.locator('tbody').filter(has_text='notopenai.com').locator('th')).to_have_text('未识别')
                    assert nas.call_args.args[2] == 'domains'
                    click('关闭')
                    target.select_option('both')
                    nas.side_effect = [dict(preview, missingSources=['（订阅2）'],issue='NAS 缺少订阅（订阅2）')]
                    click('保存并应用')
                    expect(page.get_by_text('NAS 缺少订阅（订阅2）')).to_be_visible()
                    assert nas.call_args.args[2] == 'preview'
                    expect(page.get_by_label('NAS 地址')).not_to_be_visible()
                    expect(page.get_by_role('button',name='同步两端', exact=True)).to_have_count(0)
                    page.screenshot(path=str(output/'nas-missing.png'))
                    click('关闭窗口')
                    nas.side_effect = [dict(preview, differentSources=['（订阅1）'], issue='同名订阅链接不同')]
                    click('NAS 设置')
                    expect(page.get_by_text('来源不同', exact=True)).to_be_visible()
                    click('关闭窗口')
                    nas.side_effect = [preview, dict(applied, skipped=['日本 01（订阅1）'],members=['日本 01（订阅2）'])]
                    with patch('ai_nas.finish_sync') as finish:
                        click('保存并应用')
                        expect(page.locator('.nas-results')).to_contain_text('已写入，等待 Clash 确认')
                        expect(page.get_by_text('仅 1 条线路匹配',exact=False)).to_be_visible()
                        assert finish.call_args.args[2]=='publish'
                        assert nas.call_args.args[1]['destination']=='both'
                        click('完成')
                    target.select_option('both')
                    from catalog import PanelError
                    nas.side_effect = [preview, dict(applied)]
                    with patch('ai_nas.finish_sync', side_effect=PanelError('模拟本机故障')):
                        click('保存并应用')
                        expect(page.locator('.nas-results')).to_contain_text('同步成功')
                        expect(page.locator('.nas-results')).to_contain_text('同步失败')
                        expect(page.get_by_text('模拟本机故障')).to_be_visible()
                        click('完成')
                    target.select_option('both')
                    nas.reset_mock()
                    nas.side_effect = [preview, dict(applied)]
                    with patch('ai_nas.local_step', return_value='apply'), patch('ai_nas.finish_sync', return_value=False):
                        page.get_by_role('button',name='保存并应用',exact=True).dblclick()
                        expect(page.locator('.nas-results strong')).to_have_text(['同步成功 · 2 / 2 条', '同步成功'])
                        expect(page.get_by_text('同步完成')).to_be_visible()
                        assert [call.args[2] for call in nas.call_args_list] == ['preview','apply']
                        page.wait_for_timeout(350)
                        page.screenshot(path=str(output/'nas-both-result.png'))
                        click('完成')
                    target.select_option('local')
                click('统一主备')
                expect(page.locator('.ai-summary')).to_contain_text('直连和拦截规则不变')
                click('仅 AI')
                expect(page.locator('.ai-order .ai-row')).to_have_count(2)
                expect(page.locator('.ai-picker')).to_have_count(0)
                click('移除第1条')
                expect(page.locator('.ai-row').first).to_contain_text('订阅2')
                click('撤销修改')
                expect(page.locator('.ai-row').first).to_contain_text('订阅1')
                for _ in range(2):
                    click('移除第1条')
                    click('保存方案')
                    expect(page.get_by_role('button', name='撤销修改')).not_to_be_visible()
                    expect(page.get_by_role('button', name='保存方案')).to_be_disabled()
                    expect(page.get_by_role('button', name='保存并应用')).to_be_disabled()
                expect(page.locator('.ai-placeholder')).to_contain_text('加入 AI 主备')

                def add_card(card):
                    card.click(button='right')
                    dialog = page.get_by_role('dialog')
                    option = dialog.get_by_role('button', name='加入 AI 主备', exact=True)
                    expect(option).to_be_enabled()
                    option.click()
                    expect(dialog).not_to_be_visible()
                    card.click(button='right')
                    expect(dialog.get_by_role('button', name='已在 AI 主备中')).to_be_disabled()
                    page.keyboard.press('Escape')

                for index in (0, 1):
                    page.locator('.r-sources button').filter(has_text='订阅'+str(index+1)).click()
                    page.locator('.r-other > button').click()
                    card = page.locator('[data-line="'+f.nodes[index]['id']+'"]')
                    if index == 1:
                        card.locator('.r-favorite').click()
                        expect(card.locator('.r-favorite')).to_have_attribute('aria-pressed','true')
                        click('收藏节点')
                        expect(page.locator('#favorites-grid')).to_be_visible()
                    add_card(card)
                click('质量监控')
                page.locator('.q-row').filter(has_text='订阅3').first.click(button='right')
                page.get_by_role('menuitem', name='加入 AI 主备').click()
                expect(page.get_by_text('已加入 AI 主备 · 备用 2，尚未应用')).to_be_visible()
                click('AI 主备')
                expect(page.locator('.ai-order .ai-row')).to_have_count(3)
                assert f.feature.run({})['ids'] == [node['id'] for node in f.nodes]
                assert not f.calls and not f.updates and f.script.read_bytes()==f.original
                expect(page.locator('.ai-order footer')).to_be_in_viewport()
                metrics = page.locator('.ai-row .ai-metrics').first
                expect(page.locator('.ai-head .ai-metrics > span')).to_have_text(['质量','纯净度','综合分','连通率','IP 变化'])
                expect(metrics.locator(':scope > *')).to_have_text(['69','8','28.3','100%','0 次'])
                for width in (1180,1045,850):
                    page.set_viewport_size({'width':width,'height':800})
                    for selector in ('.ai-name','.ai-head','.ai-row .ai-metrics','.ai-metrics b','.ai-source'):
                        expect(page.locator(selector).first).to_have_css('font-size','12px')
                    assert page.locator('.ai-scroll').evaluate('e=>e.scrollWidth<=e.clientWidth')
                page.set_viewport_size({'width':1180,'height':760})
                click('24 小时')
                expect(page.locator('.ai-order .ai-metrics b').first).to_have_text('65')
                click('7 天')
                expect(page.locator('.ai-order .ai-metrics b').first).to_have_text('69')
                handles = page.locator('.ai-grip')
                start, end = handles.nth(1).bounding_box(), handles.first.bounding_box()
                page.mouse.move(start['x']+10, start['y']+12)
                page.mouse.down()
                page.mouse.move(end['x']+10, end['y']+12, steps=12)
                page.mouse.up()
                expect(page.locator('.ai-order .ai-row').first).to_contain_text('订阅2')
                # Wait for the drop animation and the sensor's click suppression to end.
                page.wait_for_timeout(250)
                click('保存方案')
                expect(page.get_by_role('button',name='保存并应用')).to_be_enabled()
                page.screenshot(path=str(output/'ai-fixture.png'))
                assert f.script.read_bytes()==f.original
                # First publish must pin AI in one action; no second click.
                selection = f.control.selection_runner
                runner = f.control.selection_runner = Mock()
                def load_pinned(target):
                    f.load([f.nodes[1], f.nodes[0], f.nodes[2]])
                    f.groups['AI-固定节点'].update(all=['云鉴主备'], now='云鉴主备')
                runner.reactivate.side_effect = load_pinned
                click('保存并应用')
                expect(page.locator('.ai-takeover')).to_have_text('已接管 AI 流量')
                expect(page.get_by_role('button', name='启用主备')).to_have_count(0)
                expect(page.get_by_role('dialog')).to_have_count(0)
                runner.reactivate.assert_called_once()
                runner.assert_not_called()
                f.control.selection_runner = selection
                click('配置版本')
                expect(page.locator('.ai-version')).to_contain_text('默认')
                click('改名 写入前')
                page.get_by_label('版本名称').fill('最初选线')
                click('保存名称')
                expect(page.locator('.ai-version')).to_contain_text('最初选线')
                click('保存当前')
                expect(page.locator('.ai-version')).to_have_count(2)
                click('设为默认')
                expect(page.locator('.ai-version').first).to_contain_text('默认')
                page.screenshot(path=str(output/'ai-versions.png'))
                click('恢复默认')
                expect(page.locator('.ai-version-preview')).to_contain_text('手动保存')
                click('返回列表')
                click('完成')
                click('恢复原配置')
                expect(page.locator('.ai-version-preview')).to_contain_text('最初选线')
                click('关闭')
                assert not f.calls
                # Simulate upgrading a previously synced, unpinned installation.
                f.feature.run(dict(action='disable', confirm=True, revision=f.feature.run({})['revision']))
                f.groups['AI-固定节点']['now'] = '原线路'
                f.load([f.nodes[1], f.nodes[0], f.nodes[2]])
                click('刷新')
                expect(page.locator('.ai-current')).to_contain_text('AI-固定节点 → 原线路（订阅1）')
                status = page.locator('.ai-takeover')
                expect(status).to_have_text('未接管 AI 流量')
                page.screenshot(path=str(output/'ai-idle.png'))
                # A loaded legacy plan can migrate without changing the order.
                expect(page.get_by_role('button', name='改由 Clash 更新', exact=True)).to_have_count(0)
                expect(page.get_by_role('button', name='改由云鉴更新', exact=True)).to_have_count(0)
                before = f.script.read_bytes()
                for record in f.records['items'][1:]:
                    record.update(type='remote', url='https://example.invalid/' + record['uid'])
                (f.root/'profiles.yaml').write_text(json.dumps(f.records), encoding='utf8')
                click('刷新')
                expect(page.locator('.ai-summary')).to_contain_text('会接管本机 AI 流量')
                expect(page.get_by_role('button',name='保存并应用')).to_be_enabled()
                assert before == f.script.read_bytes() and not f.calls
                for record in f.records['items'][1:]:
                    record['type'] = 'local'
                    record.pop('url')
                (f.root/'profiles.yaml').write_text(json.dumps(f.records), encoding='utf8')
                # Simulate selecting the nested group in Clash without pinning it globally.
                f.groups['AI-固定节点']['now'] = '云鉴主备'
                click('刷新')
                expect(status).to_have_text('已接管 AI 流量')
                expect(page.locator('.ai-current')).to_contain_text('日本 01（订阅2）')
                f.groups['云鉴主备']['type'] = 'Selector'
                click('刷新')
                expect(status).to_have_text('接管状态未确认')
                expect(page.locator('.ai-current')).to_have_count(0)
                f.groups['云鉴主备']['type'] = 'Fallback'
                f.groups['AI-固定节点']['now'] = '原线路'
                click('刷新')
                expect(status).to_have_text('未接管 AI 流量')
                expect(page.get_by_role('button', name='启用主备')).to_have_count(0)
                assert not f.calls
                runner.reset_mock()
                f.control.selection_runner = runner
                click('保存并应用')
                expect(status).to_have_text('已接管 AI 流量')
                runner.reactivate.assert_called_once()
                f.control.selection_runner = selection
                click('分流域名')
                expect(table.get_by_role('row').filter(has_text='muse.ai')).to_contain_text('已加载')
                expect(table).not_to_contain_text('待应用')
                click('关闭')
                handles.nth(1).focus()
                for key in ('Space', 'ArrowUp', 'Space'):
                    page.keyboard.press(key)
                    page.wait_for_timeout(100)
                expect(page.locator('.ai-order .ai-row').first).to_contain_text('订阅1')
                f.reject_next = True
                click('保存并应用')
                expect(page.locator('.ai-warning')).to_contain_text('已恢复原主备顺序')
                expect(page.get_by_role('button',name='保存并应用')).to_be_enabled()
                expect(status).to_have_text('已接管 AI 流量')
                expect(page.locator('.ai-current')).to_contain_text('日本 01（订阅2）')
                expect(page.locator('.ai-order .ai-row').first).to_contain_text('订阅1')
                assert len(f.updates)==2 and not f.calls
                page.screenshot(path=str(output/'ai-rollback.png'))
                # One explicit apply must reactivate the service copy only once.
                f.uses_service_bundle = True
                f.groups['AI-固定节点']['all'] = ['云鉴主备']
                runner = f.control.selection_runner = Mock()
                def reactivate(target):
                    f.load(f.nodes)
                    f.groups['AI-固定节点']['all'] = ['云鉴主备']
                runner.reactivate.side_effect = reactivate
                old = f.file.read_bytes()
                click('刷新')
                expect(page.locator('.ai-summary')).to_contain_text('需要重新激活当前订阅')
                runner.reactivate.assert_not_called()
                assert f.file.read_bytes() == old
                click('保存并应用')
                expect(page.get_by_role('dialog')).to_have_count(0)
                expect(page.locator('.ai-current')).to_contain_text('AI-固定节点 → 云鉴主备 → 日本 01（订阅1）')
                expect(page.get_by_role('button',name='保存并应用')).to_be_disabled()
                expect(page.locator('.ai-warning')).to_have_count(0)
                runner.reactivate.assert_called_once()
                runner.assert_not_called()
                assert len(f.updates)==2
                f.uses_service_bundle = False
                f.control.selection_runner = f.select
                assert not f.calls
                for state, label in [('pending','待更新'), ('error','更新失败'), ('working','更新中'), ('success','更新成功')]:
                    f.feature._status(state, '测试线路')
                    click('刷新')
                    expect(page.locator('.ai-sync strong')).to_have_text('订阅'+label)
                f.feature.sync_status = {}
                f.records['current']='second'
                (f.root/'profiles.yaml').write_text(json.dumps(f.records),encoding='utf8')
                f.sub.scan()
                click('刷新')
                expect(status).to_have_text('已接管 AI 流量')
                expect(page.locator('.ai-order .ai-row').first).to_contain_text('订阅1')
                expect(page.locator('.ai-order .ai-row')).to_have_count(3)
                f.sub.remove(f.nodes[0]['profile_id'])
                f.feature.reconcile()
                click('刷新')
                expect(page.locator('.ai-order .ai-row')).to_have_count(2)
                expect(page.locator('.ai-order .ai-row').first).to_contain_text('订阅2')
                expect(page.locator('.ai-summary p').first).to_contain_text('订阅2')
                assert not f.calls
                page.screenshot(path=str(output/'ai-global.png'))
                click('统一主备')
                click('取消')
                assert not f.feature.run({})['unified']
                click('统一主备')
                click('确认统一主备')
                expect(page.locator('.ai-summary')).to_contain_text('等待加载')
                f.groups['普通代理'].update(all=['云鉴主备'],now='云鉴主备')
                click('刷新')
                expect(page.locator('.ai-summary')).to_contain_text('统一主备已生效')
                page.screenshot(path=str(output/'ai-unified.png'))
                click('仅 AI')
                click('确认仅 AI')
                expect(page.locator('.ai-summary')).to_contain_text('等待加载')
                assert not f.calls
                browser.close()
                print('PASS: right-click draft, duplicates, multi-source order, activation, hot apply, profile switch and pruning')
        finally:
            service.close()
            server.shutdown()
            server.server_close()


if __name__ == '__main__':
    main()
