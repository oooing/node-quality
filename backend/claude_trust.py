"""Net.Coffee's Claude Trust Score for the exit actually seen by claude.ai."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import ipaddress
import time

import requests

TRACE = 'https://claude.ai/cdn-cgi/trace'
RISK = 'https://ip.net.coffee/api/iprisk/'
# Regions assigned zero by Net.Coffee's Claude page.
RESTRICTED = {'CN', 'HK', 'MO', 'RU', 'KP', 'IR', 'SY', 'CU', 'BY', 'VE'}


def read_score(ip, data):
    if not isinstance(data, dict):
        raise ValueError
    # Net.Coffee can return the representative address from the cached CIDR.
    if data.get('ip') != str(ip):
        subnet = ipaddress.ip_network(data.get('cidr', ''), strict=False)
        if ip not in subnet or ipaddress.ip_address(data.get('ip', '')) not in subnet:
            raise ValueError
    if str(data.get('countryCode', '')).upper() in RESTRICTED:
        return 0, '不可访问'
    score = data.get('trust_score')
    if type(score) not in (int, float) or not 0 <= score <= 100:
        raise ValueError
    for minimum, label in ((95, '极度纯净'), (80, '纯净'), (50, '良好'), (25, '中性'), (0, '可疑')):
        if score >= minimum:
            return score, label


class ClaudeTrust:
    def __init__(self):
        self.resume_at = 0

    def check(self, proxy_port):
        result = {'status': 'error'}
        if time.monotonic() < self.resume_at:
            return dict(result, error='评分网站限流，稍后再测')
        proxy = f'http://127.0.0.1:{proxy_port}'
        stage = '获取 Claude 出口'
        try:
            with requests.Session() as client:
                client.trust_env = False
                client.proxies.update(http=proxy, https=proxy)
                response = client.get(TRACE, timeout=(3, 6), allow_redirects=False)
                if response.status_code != 200:
                    return dict(result, error=f'{stage}失败（HTTP {response.status_code}）')
                lines = dict(line.split('=', 1) for line in response.text.splitlines() if '=' in line)
                ip = ipaddress.ip_address(lines.get('ip', ''))
                if not ip.is_global:
                    raise ValueError
                result['ip'] = str(ip)
                stage = '查询信用评分'
                response = client.get(RISK + str(ip), timeout=(3, 8), allow_redirects=False)
                if response.status_code == 429:
                    retry = response.headers.get('Retry-After', '')
                    try:
                        wait = int(retry) if retry.isdigit() else (parsedate_to_datetime(retry) - datetime.now(timezone.utc)).total_seconds()
                    except (ValueError, TypeError, OverflowError):
                        wait = 60
                    self.resume_at = time.monotonic() + max(1, wait)
                    return dict(result, error='评分网站限流，稍后再测')
                if response.status_code != 200:
                    return dict(result, error=f'{stage}失败（HTTP {response.status_code}）')
                score, label = read_score(ip, response.json())
                return dict(result, status='ok', score=score, label=label)
        except requests.Timeout:
            return dict(result, error=stage + '超时')
        except requests.RequestException:
            return dict(result, error=stage + '连接失败')
        except (ValueError, TypeError):
            return dict(result, error=stage + '未取得有效数据')
