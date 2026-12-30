"""Loopback-only UI host, bundled by PyInstaller and owned by the desktop process."""
import argparse
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import re
import secrets
import select
import socket
import sqlite3
import sys
import threading
from urllib.parse import parse_qs, unquote, urlsplit

from catalog import PanelError
from service import Service
import ai_nas
import app_update
import shadowrocket
import startup


def handler(service, token, ui, updater=None):
    ui = Path(ui).resolve()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def client_disconnected(self):
            # An aborted period switch closes the loopback HTTP connection.
            # Peek only when readable so an active request never waits for input.
            try:
                readable, _, _ = select.select([self.connection], [], [], 0)
                return bool(readable) and not self.connection.recv(1, socket.MSG_PEEK)
            except OSError:
                return True

        def send(self, payload, status=200, content_type='application/json; charset=utf-8'):
            body = json.dumps(payload, ensure_ascii=False).encode() if isinstance(payload, (dict, list)) else payload
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            # Astryx/StyleX uses inline style values for layout and progress.
            # JavaScript remains restricted to local, bundled scripts.
            self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (ConnectionError, OSError):
                pass

        def authorized(self):
            expected = f'127.0.0.1:{self.server.server_port}'
            origin = self.headers.get('Origin')
            return (self.headers.get('Host') == expected and
                    (not origin or origin == 'http://' + expected) and
                    hmac.compare_digest(self.headers.get('X-App-Token', ''), token))

        def extension_result(self):
            return (self.path in ('/api/ping0/result', '/api/ping0/connected')
                    and self.headers.get('Host') == f'127.0.0.1:{self.server.server_port}'
                    and re.fullmatch(r'chrome-extension://[a-p]{32}', self.headers.get('Origin', '')))

        def do_GET(self):
            route = urlsplit(self.path)
            path = unquote(route.path)
            if path in ('/', '/index.html', '/app.js', '/style.css', '/logo.png', '/favicon.ico') or path.startswith('/assets/'):
                file = (ui / ('index.html' if path == '/' else path[1:])).resolve()
                root = ui / 'assets' if path.startswith('/assets/') else ui
                if not file.is_relative_to(root) or not file.is_file():
                    self.send({'error': '未找到页面资源。'}, 404)
                    return
                # Windows registry MIME overrides can misidentify JS modules.
                content_type = {'.js': 'text/javascript', '.mjs': 'text/javascript',
                                '.css': 'text/css', '.html': 'text/html'}.get(file.suffix.lower())
                content_type = content_type or mimetypes.guess_type(str(file))[0] or 'application/octet-stream'
                if content_type.startswith('text/'):
                    content_type += '; charset=utf-8'
                try:
                    body = file.read_bytes()
                except OSError:
                    self.send({'error': '未找到页面资源。'}, 404)
                    return
                self.send(body, content_type=content_type)
                return
            if not self.authorized():
                self.send({'error': '请从桌面应用打开。'}, 403)
                return
            query = parse_qs(route.query)
            if route.path == '/api/state':
                state = service.state(query.get('profile', [None])[0])
                state['app_update'] = updater.snapshot() if updater else None
                state['desktop'] = bool(getattr(sys, 'frozen', False))
                self.send(state)
            elif route.path == '/api/quality':
                try:
                    days = int(query.get('days', ['7'])[0])
                    result = service.quality.overview(days, query.get('node', [None])[0],
                                                      include_all=query.get('all') == ['1'],
                                                      cancelled=self.client_disconnected)
                    if result is not None:
                        self.send(result)
                except (ValueError, PanelError):
                    self.send({'error': '监控时间范围无效。'}, 400)
            elif route.path == '/api/task-log':
                self.send(service.task_log())
            elif route.path == '/api/ai-switches':
                try:
                    days = int(query.get('days', ['7'])[0])
                    before = int(query['before'][0]) if 'before' in query else None
                    self.send(service.switches.history(days, before))
                except ValueError:
                    self.send({'error': '切换记录查询范围无效。'}, 400)
                except sqlite3.Error:
                    self.send({'error': '暂时无法读取切换记录。'}, 503)
            elif route.path == '/api/history':
                self.send(service.store.history(query.get('node', [''])[0]))
            elif route.path == '/api/ping0/history':
                self.send(service.store.ping0_history(query.get('node', [''])[0]))
            elif route.path == '/api/control':
                self.send(service.control.status(query.get('profile', [''])[0]))
            else:
                self.send({'error': '未找到该功能。'}, 404)

        def do_POST(self):
            if not self.authorized() and not self.extension_result():
                self.send({'error': '请从桌面应用打开。'}, 403)
                return
            try:
                size = int(self.headers.get('Content-Length', 0))
                if not 0 < size <= 8 * 1024 * 1024:
                    raise PanelError('请求大小不正确。')
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise PanelError('请求格式不正确。')
                if self.path == '/api/app-update':
                    action = data.get('action')
                    if action in ('repository', 'releases') and getattr(sys, 'frozen', False):
                        os.startfile(app_update.REPOSITORY if action == 'repository' else app_update.RELEASES)
                        self.send({'ok': True})
                    elif updater:
                        self.send(updater.handle(data))
                    else:
                        raise PanelError('请在 Windows 安装版云鉴中更新。')
                    return
                if self.path == '/api/startup':
                    if data.get('action') == 'read':
                        mode = startup.preference()
                    elif data.get('action') == 'save' and isinstance(data.get('mode'), str):
                        mode = startup.preference(data['mode'])
                    else:
                        raise PanelError('启动设置请求无效。')
                    self.send({'mode': mode})
                    return
                if self.path == '/api/ai-nas':
                    self.send(ai_nas.handle(service.ai_failover, data))
                    return
                if self.path == '/api/ai-shadowrocket':
                    self.send(shadowrocket.handle(service.ai_failover, data))
                    return
                if self.path == '/api/ai-failover':
                    if data.get('action') in ('nas-plan', 'mobile-plan'):
                        raise PanelError('请使用对应的设备设置。')
                    self.send(service.ai_failover.run(data))
                    return
                if self.path == '/api/settings':
                    service.save_settings(data)
                elif self.path == '/api/quality/check':
                    service.quality.enqueue(data.get('node_id'), data.get('speed', False))
                elif self.path == '/api/check':
                    service.enqueue(data.get('profile_id'), data.get('node_id'))
                elif self.path == '/api/check-batch':
                    service.enqueue_batch(data.get('groups'))
                elif self.path == '/api/retry-issues':
                    self.send({'queued': service.retry_issues(data.get('profile_id'), data.get('node_ids'))})
                    return
                elif self.path == '/api/latency':
                    if not data.get('node_id'):
                        raise PanelError('请选择要复测的线路。')
                    service.enqueue(data.get('profile_id'), data['node_id'], latency_only=True)
                elif self.path == '/api/favorite':
                    service.favorite(data['node_id'], data['saved'])
                elif self.path == '/api/ip-ack':
                    service.store.acknowledge_ip(data['node_id'])
                elif self.path == '/api/remove-profile':
                    service.remove_profile(data.get('profile_id'))
                elif self.path == '/api/refresh':
                    service.refresh(data['profile_id'])
                elif self.path == '/api/enable':
                    service.subscriptions.enable(data['ids'])
                elif self.path == '/api/discover':
                    before = {p['id'] for p in service.subscriptions.public()}
                    service.scan_profiles(data.get('directory'))
                    service.sync_ai_routes()
                    after = {p['id'] for p in service.subscriptions.public()}
                    self.send({'count': len(after), 'removed': len(before - after)})
                    return
                elif self.path == '/api/add':
                    service.subscriptions.add(data.get('name'), data.get('url', ''), data.get('text', ''))
                elif self.path == '/api/clear-queue':
                    service.clear_queue()
                elif self.path == '/api/switch':
                    self.send(service.control.select(data.get('profile_id'), data.get('node_id'), data.get('group')))
                    return
                elif self.path == '/api/ping0/open':
                    service.ping0_runner.callback_port = self.server.server_port
                    self.send(service.open_ping0(data.get('profile_id'), data.get('node_id')))
                    return
                elif self.path == '/api/ping0/reopen':
                    service.ping0_runner.callback_port = self.server.server_port
                    self.send(service.ping0_runner.open_browser(data.get('job_id')))
                    return
                elif self.path == '/api/ping0/connected':
                    self.send(service.ping0_bridge.connected(data.get('job_id'), data.get('ip')))
                    return
                elif self.path == '/api/ping0/manual':
                    self.send(service.ping0_bridge.receive(dict(data, label='手动录入'), source='manual_entry'))
                    return
                elif self.path == '/api/ping0/result':
                    self.send(service.ping0_bridge.receive(data))
                    return
                elif self.path == '/api/extension-folder':
                    folder = ui.parent / 'browser-extension'
                    if not (folder / 'manifest.json').is_file():
                        raise PanelError('未找到回填扩展，请重新安装客户端。')
                    os.startfile(str(folder.resolve()))
                else:
                    self.send({'error': '未找到该功能。'}, 404)
                    return
                service.wake.set()
                self.send({'ok': True})
            except (PanelError, ValueError) as error:
                self.send({'error': str(error)}, 400)
            except (KeyError, TypeError):
                self.send({'error': '请求缺少必要信息。'}, 400)
            except Exception:
                self.send({'error': '操作未完成，请重试。'}, 500)
    return Handler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data-dir', type=Path, default=Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'NodeQuality')
    parser.add_argument('--core', type=Path, required=True)
    parser.add_argument('--ui', type=Path, required=True)
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--paused', action='store_true')
    parser.add_argument('--desktop-updates', action='store_true')
    args = parser.parse_args()
    service = Service(args.data_dir, args.core, start=False)
    if args.paused:
        service.save_settings({'paused': True, 'quality': dict(service.quality.plan, enabled=False)})
    token = secrets.token_urlsafe(32)
    updater = None
    if args.desktop_updates and not args.paused and getattr(sys, 'frozen', False):
        try:
            updater = app_update.AppUpdate(args.data_dir, lambda command: print(command, flush=True))
        except OSError:
            print('无法读取应用更新目录，已跳过本次自动更新。', file=sys.stderr)
    server = ThreadingHTTPServer(('127.0.0.1', args.port), handler(service, token, args.ui, updater))
    server.daemon_threads = True
    service.thread = threading.Thread(target=service.run, daemon=True)
    service.thread.start()
    print(json.dumps({'url': f'http://127.0.0.1:{server.server_port}/#token={token}'}), flush=True)
    if updater:
        threading.Thread(target=updater.schedule, args=(service.stop_event,),
                         name='app-update-schedule', daemon=True).start()
    def shutdown_on_stdin():
        sys.stdin.readline()
        service.close()
        server.shutdown()
    threading.Thread(target=shutdown_on_stdin, daemon=True).start()
    try:
        server.serve_forever()
    finally:
        service.close()
        server.server_close()


if __name__ == '__main__':
    main()
