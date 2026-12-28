"""Small HTTPS checks through a loopback listener pinned to exactly one node."""
import ipaddress
import time

import requests

from connectivity import TARGETS
from quality import DOWNLOAD_BYTES


def _session(port):
    session = requests.Session()
    session.trust_env = False
    session.proxies = {'https': f'http://127.0.0.1:{port}'}
    session.headers.update({'Accept-Encoding': 'identity', 'Cache-Control': 'no-cache'})
    return session


def heartbeat(port, budget):
    attempts = []
    with _session(port) as session:
        for url in TARGETS:
            if budget['remaining'] <= 0:
                return {'status': 'unknown', 'attempts': attempts}
            budget['remaining'] -= 1
            attempt = {'url': url, 'status': 'error'}
            attempts.append(attempt)
            start = time.monotonic()
            try:
                with session.head(url, timeout=(5, 5), allow_redirects=False) as reply:
                    if reply.status_code == 204:
                        delay = max(1, round(1000 * (time.monotonic() - start)))
                        attempt['status'] = 'ok'
                        return {'status': 'ok', 'delay_ms': delay, 'attempts': attempts}
                    attempt['status'] = 'unexpected'
            except requests.Timeout:
                attempt['status'] = 'timeout'
            except requests.RequestException:
                pass
    if any(a['status'] == 'unexpected' for a in attempts):
        status = 'unknown'
    elif all(a['status'] == 'timeout' for a in attempts):
        status = 'timeout'
    else:
        status = 'error'
    return {'status': status, 'attempts': attempts}


def download(session):
    start = time.monotonic()
    with session.get(f'https://speed.cloudflare.com/__down?bytes={DOWNLOAD_BYTES}',
                     timeout=(5, 8), allow_redirects=False, stream=True) as response:
        if response.status_code != 200 or 'text/html' in response.headers.get('Content-Type', ''):
            raise ValueError
        length = 0
        for chunk in response.iter_content(16384):
            length += len(chunk)
            if time.monotonic() - start > 20:
                raise ValueError
            if length >= DOWNLOAD_BYTES:
                break
        elapsed = time.monotonic() - start
        if length != DOWNLOAD_BYTES or elapsed <= 0:
            raise ValueError
        return round(length * 8 / elapsed / 1000000, 2)


def public_ip(session, source):
    url = 'https://1.1.1.1/cdn-cgi/trace' if source == 'cloudflare' else 'https://api.ipify.org'
    with session.get(url, timeout=(4, 6), allow_redirects=False, stream=True) as reply:
        if reply.status_code != 200:
            raise ValueError
        text = next(reply.iter_content(1024), b'').decode().strip()
        if source == 'cloudflare':
            text = next((line[3:] for line in text.splitlines() if line.startswith('ip=')), '')
        address = ipaddress.IPv4Address(text)
        if not address.is_global or address.is_multicast:
            raise ValueError
        return str(address)


def measurements(port, options):
    result = {}
    errors = []
    with _session(port) as session:
        if options['ip']:
            result['ip_attempt'] = True
            result['ip_requests'] = 0
            for source in ('cloudflare', 'ipify'):
                result['ip_requests'] += 1
                try:
                    result['ip'] = public_ip(session, source)
                    result['ip_source'] = source
                    break
                except (requests.RequestException, ValueError):
                    continue
            else:
                errors.append('未取得出口 IP')
        # Check after the handshake and IP lookup, immediately before the transfer.
        allow_speed = options.get('allow_speed')
        if options['speed'] and (allow_speed is None or allow_speed()):
            result['speed_attempt'] = True
            try:
                result['mbps'] = download(session)
            except (requests.RequestException, ValueError):
                errors.append('下载测速未完成')
    if errors:
        result['extra_error'] = '，'.join(errors)
    return result

