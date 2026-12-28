"""Disposable iPad fixture: synthetic subscription feeds and non-forwarding HTTP responders.

Run with an explicit private LAN IPv4. A local stage file selects normal, down,
both-down, deleted or v2. No connection to the desktop or NAS control plane.
"""
import ipaddress
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import yaml

address = ipaddress.IPv4Address(sys.argv[1])
if not (address.is_private and not address.is_unspecified):
    raise SystemExit('Specify a private test interface.')
network = ipaddress.ip_network(f'{address}/24', strict=False)
stage_file = Path(sys.argv[2])
routes = {'YJ-A1': 18431, 'YJ-B1': 18432, 'YJ-A2': 18433}
target = '192.0.2.88'


def config(stage):
    order = ['YJ-A1','YJ-B1','YJ-A2']
    if stage == 'v2':
        order = ['YJ-A2','YJ-B1','YJ-A1']
    return f"""[General]
bypass-system = true
skip-proxy = 127.0.0.1, localhost, {address}

[Proxy Group]
YJLab = fallback,{','.join(order)},url=http://{target}/check,interval=10,timeout=2

[Rule]
IP-CIDR,{target}/32,YJLab,no-resolve
FINAL,DIRECT
"""


def subscription(feed, stage):
    # Deliberately reverse feed A so source order cannot masquerade as priority.
    names = ['YJ-A2', 'YJ-A1'] if feed == 'A' else ['YJ-B1']
    if stage == 'deleted' and feed == 'A':
        names.remove('YJ-A1')
    return yaml.safe_dump({'proxies': [
        dict(name=name, type='http', server=str(address), port=routes[name])
        for name in names]})


class Handler(BaseHTTPRequestHandler):
    timeout = 4

    def log_message(self, *_):
        pass

    def do_CONNECT(self):
        # Some clients tunnel even plain HTTP. Answer locally and never dial out.
        if self.server.label == 'files' or self.path != f'{target}:80':
            print('rejected CONNECT', self.server.label, flush=True)
            return self.send_error(403)
        stage = stage_file.read_text(encoding='ascii').strip()
        if (stage in ('down', 'both-down') and self.server.label == 'YJ-A1') or (stage == 'both-down' and self.server.label == 'YJ-B1'):
            print(time.strftime('%H:%M:%S'),stage,self.server.label,'CONNECT dropped',flush=True)
            self.close_connection = True
            return
        self.send_response(200)
        self.end_headers()
        self.handle_one_request()

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if ipaddress.ip_address(self.client_address[0]) not in network:
            return self.send_error(403)
        stage = stage_file.read_text(encoding='ascii').strip()
        url = urlsplit(self.path)
        path = url.path
        name = self.server.label
        status = 200
        if name == 'files':
            if path == '/YJLab.conf':
                body = config(stage)
            elif path in ('/A','/B'):
                body = subscription(path[1],stage)
            else:
                return self.send_error(404)
        elif (url.hostname or self.headers.get('Host', '').split(':')[0]) == target and path in ('/check','/route'):
            if (stage in ('down','both-down') and name == 'YJ-A1') or (stage == 'both-down' and name == 'YJ-B1'):
                print(time.strftime('%H:%M:%S'),stage,name,path,'dropped',flush=True)
                self.close_connection = True
                return
            status = 204 if path == '/check' else 200
            body = '' if status == 204 else f'{name} / {stage} / {time.strftime("%H:%M:%S")}'
        else:
            print('rejected GET',name,flush=True)
            return self.send_error(403)
        print(time.strftime('%H:%M:%S'),stage,name,path,status,flush=True)
        data = body.encode()
        self.send_response(status)
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Type','text/plain; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == '__main__':
    live = {}
    deadline = time.monotonic() + 3600
    while time.monotonic() < deadline:
        stage = stage_file.read_text(encoding='ascii').strip()
        if stage in ('stop', 'restart'):
            break
        for name, port in {'files':18430, **routes}.items():
            offline = ((stage in ('offline', 'both-offline') and name == 'YJ-A1')
                       or (stage == 'both-offline' and name == 'YJ-B1'))
            if offline and name in live:
                server = live.pop(name)
                server.shutdown()
                server.server_close()
                print(time.strftime('%H:%M:%S'),name,'offline',flush=True)
            if not offline and name not in live:
                server = ThreadingHTTPServer((str(address), port), Handler)
                server.label = name
                live[name] = server
                threading.Thread(target=server.serve_forever, daemon=True).start()
                print(time.strftime('%H:%M:%S'),name,'listening',flush=True)
        time.sleep(.5)
