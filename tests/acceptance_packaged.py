"""Smoke-test the built Windows shell with empty, isolated app-data directories.

Never import real subscriptions, start a detector, or operate the live Clash app.
The temporary WebView debug port is local to this owned test process.
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]


def main():
    installed = '--installed' in sys.argv
    output = ROOT / 'test-results' / ('installed-0910' if installed else 'packaged-0910')
    output.mkdir(parents=True, exist_ok=True)
    executable = (Path(os.environ['LOCALAPPDATA']) / 'Programs/NodeQuality/node-quality.exe'
                  if installed else ROOT / 'src-tauri/target/release/node-quality.exe')
    assert executable.is_file(), 'Build the desktop first'
    with tempfile.TemporaryDirectory(prefix='runtime-', dir=output) as temporary:
        runtime = Path(temporary)
        for name in ('roaming', 'local', 'data', 'webview'):
            (runtime / name).mkdir()
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        env = dict(os.environ, APPDATA=str(runtime / 'roaming'),
                   LOCALAPPDATA=str(runtime / 'local'),
                   NODEQUALITY_DATA_DIR=str(runtime / 'data'), NODEQUALITY_PAUSED='1',
                   WEBVIEW2_USER_DATA_FOLDER=str(runtime / 'webview'),
                   WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=f'--remote-debugging-port={port}')
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 0
        process = subprocess.Popen([str(executable)], env=env, startupinfo=startup)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        endpoint = f'http://127.0.0.1:{port}'
        try:
            deadline = time.monotonic() + 45
            while True:
                assert process.poll() is None, 'Desktop exited before its WebView was ready'
                try:
                    with opener.open(endpoint + '/json/version', timeout=1):
                        break
                except OSError:
                    if time.monotonic() > deadline:
                        raise AssertionError('WebView startup timed out')
                    time.sleep(.2)
            with sync_playwright() as pw:
                browser = pw.chromium.connect_over_cdp(endpoint)
                context = browser.contexts[0]
                deadline = time.monotonic() + 15
                while not context.pages and time.monotonic() < deadline:
                    time.sleep(.1)
                page = context.pages[0]
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                expect(page.locator('.production-app')).to_be_visible(timeout=20000)
                state = page.evaluate("""async () => (await fetch('/api/state', {
                    headers: {'X-App-Token':sessionStorage.getItem('app-token')}})).json()""")
                assert state['version'] == '0.9.10'
                assert state['desktop'] and state['app_update'] is None
                expect(page.get_by_role('link', name='GitHub', exact=True)).to_have_attribute(
                    'href', 'https://github.com/oooing/node-quality')
                title = '云鉴 V' + state['version']
                expect(page).to_have_title(title)
                expect(page.locator('.r-sidebar > .r-nav:first-child')).to_be_visible()
                expect(page.locator('.r-sidebar .r-brand, .r-sidebar img')).to_have_count(0)
                expect(page.locator('.r-nav button').first).to_have_accessible_name('线路')
                assert state['profiles'] == [] and state['favorites'] == []
                assert state['settings']['paused'] is True
                assert not state['activity']['active_id']
                expect(page.locator('.r-sidebar').get_by_role('button', name='小火箭', exact=True)).to_have_count(0)
                page.get_by_role('button', name='设置', exact=True).click()
                expect(page.get_by_role('dialog')).to_be_visible()
                expect(page.get_by_role('dialog')).to_contain_text(title)
                page.get_by_role('tab', name='更新', exact=True).click()
                expect(page.get_by_role('link', name='发布记录')).to_have_attribute(
                    'href', 'https://github.com/oooing/node-quality/releases')
                page.get_by_role('tab', name='线路', exact=True).click()
                expect(page.get_by_role('textbox', name='名称（可选）', exact=True)).to_be_visible()
                startup_tab = page.get_by_role('tab', name='常规', exact=True)
                expect(startup_tab).to_be_in_viewport()
                startup_tab.click()
                expect(startup_tab).to_have_attribute('aria-selected', 'true')
                expect(page.locator('#settings-panel-general .startup-options, #settings-panel-general [role=alert]')).to_be_visible()
                # A registry entry for the installed executable can differ from this temporary shell.
                if installed or page.locator('.startup-options').count():
                    expect(page.get_by_role('radio', name='开机收进托盘')).to_be_in_viewport()
                    expect(page.locator('.startup-options input:checked')).to_have_count(1)
                    page.get_by_role('dialog').screenshot(path=str(output / 'startup.png'))
                else:
                    expect(page.get_by_role('alert')).to_contain_text('Windows 已有同名启动项')
                page.keyboard.press('Escape')
                expect(page.get_by_role('dialog')).not_to_be_visible()
                page.screenshot(path=str(output / 'windows-shell.png'))
                page.get_by_role('button', name='监控', exact=True).click()
                expect(page.get_by_role('button', name='开启监控')).to_be_disabled()
                period = page.get_by_role('group', name='统计时段')
                for label, edge in [('365天', 1), ('24h', 0)]:
                    width = period.bounding_box()['width']
                    period.click(position={'x': 2 + edge * (width - 4), 'y': 2})
                    expect(period.get_by_role('button', name=label, exact=True)).to_have_attribute('aria-pressed', 'true')
                    expect(page.locator('.q-main')).to_have_attribute('aria-busy', 'false')
                period.get_by_role('button', name='7天').click()
                expect(page.locator('.q-main')).to_have_attribute('aria-busy', 'false')
                page.screenshot(path=str(output / 'monitor-periods.png'))
                page.get_by_role('tab', name='订阅', exact=True).click()
                expect(page.get_by_text('请先在设置中添加订阅。')).to_be_visible()
                page.get_by_role('tab', name='节点', exact=True).click()
                page.get_by_role('button', name='监控设置').click()
                expect(page.get_by_role('spinbutton', name='重点', exact=True)).to_have_value('5')
                page.keyboard.press('Escape')
                assert not (runtime / 'data' / 'close-mode.txt').exists()
                assert '系统托盘不可用' not in (runtime / 'data' / 'startup.log').read_text(encoding='utf-8')
                page.get_by_role('button', name='AI 主备', exact=True).click()
                page.get_by_role('button', name='切换记录', exact=True).click()
                report = page.get_by_role('dialog', name='切换记录', exact=True)
                expect(report.get_by_text('本时段暂无记录', exact=True)).to_be_visible()
                report.screenshot(path=str(output / 'switch-history.png'))
                page.keyboard.press('Escape')
                expect(report).not_to_be_visible()
                mobile = page.get_by_role('button', name='扫码与设置', exact=True)
                expect(mobile).to_be_visible()
                mobile.click()
                dialog = page.get_by_role('dialog', name='小火箭设置', exact=True)
                expect(dialog).to_be_visible()
                expect(dialog.get_by_role('button', name='查看链接', exact=True)).to_have_count(0)
                expect(dialog.get_by_text('复制配置链接')).to_have_count(0)
                expect(page.get_by_text('请先在主备清单中保留至少两条有效线路。')).to_be_visible()
                merge = page.get_by_role('button', name='合并订阅', exact=True)
                expect(merge).to_be_in_viewport()
                merge.click()
                expect(merge).to_have_attribute('aria-pressed', 'true')
                expect(page.get_by_role('button', name='发布合并订阅', exact=True)).to_have_count(0)
                page.get_by_role('dialog').screenshot(path=str(output / 'shadowrocket.png'))
                page.keyboard.press('Escape')
                expect(dialog).not_to_be_visible()
                page.get_by_role('button', name='更多操作', exact=True).click()
                page.get_by_role('menuitem', name='AI 分流域名').click()
                page.get_by_role('dialog').get_by_role('button', name='小火箭').click()
                expect(page.get_by_role('table').get_by_text('muse.ai', exact=True)).to_be_visible()
                search = page.get_by_role('searchbox', name='搜索公司或域名')
                search.fill('https://hatch.metaaivm.com/')
                expect(page.get_by_role('table').locator('tbody tr')).to_have_count(1)
                expect(page.get_by_role('table')).to_contain_text('metaaivm.com')
                page.get_by_role('dialog').screenshot(path=str(output / 'muse-rule.png'))
                search.fill('')
                page.keyboard.press('Escape')
                page.get_by_role('button', name='NAS 设置', exact=True).click()
                expect(page.get_by_label('NAS 地址')).to_be_visible()
                expect(page.get_by_role('button', name='连接并预览')).to_be_disabled()
                page.keyboard.press('Escape')
                assert not errors, errors
                (output / 'result.json').write_text(json.dumps({
                    'version': state['version'], 'desktop_shell': True,
                    'installed_shell': installed, 'general_tab': True,
                    'packaged_backend': True, 'packaged_ui': True, 'switch_history': True,
                    'empty_isolated_data': True, 'paused': True,
                    'dialog_keyboard': True, 'shadowrocket_settings': True,
                    'shadowrocket_bundle': True, 'shadowrocket_ai_entry': True, 'page_errors': errors,
                    'live_clash_operations': 0}, ensure_ascii=False, indent=2), encoding='utf-8')
                browser.close()
            print('PASS: Windows shell, packaged backend/UI, empty isolated data, dialog + Escape.')
        finally:
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=15)
            # WebView child processes release their profile files after the owned job closes.
            time.sleep(4)


if __name__ == '__main__':
    main()
