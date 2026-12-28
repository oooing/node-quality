"""Default Mihomo HTTP providers. Keep subscription links out of UI and history."""
from datetime import datetime
import json
import re
import time
from urllib.parse import quote, urlsplit

from ai_routes import alias
from catalog import PanelError, digest
from subscriptions import read_yaml


def pattern(name):
    # Mihomo splits a group filter on literal backticks *before* regex parsing.
    escaped = re.sub(r'([\\.^$*+?{}()\[\]|])', r'\\\1', name)
    return r'\A' + escaped.replace(chr(96), r'\x60') + r'\z'


def plan_for(root, nodes, group, check_url):
    records = read_yaml(root / 'profiles.yaml').get('items') or []
    profiles = {digest([str(root), item['uid']])[:24]: item for item in records
                if item.get('type') == 'remote' and item.get('uid')}
    providers = {}
    names = []
    suffixes = {}
    for node in nodes:
        key = node['profile_id']
        source = profiles.get(key, {})
        url = source.get('url') or ''
        parsed = urlsplit(url)
        if not parsed.hostname or (parsed.scheme != 'https' and not (
                parsed.scheme == 'http' and parsed.hostname == '127.0.0.1')):
            raise PanelError('独立更新仅支持当前 Clash 中的 HTTPS 远程订阅。')
        label = node['profile_name']
        if (not label or label != source.get('name') or '（' in label or '）' in label
                or suffixes.setdefault(label, key) != key or not node['name'].isprintable()
                or not label.isprintable() or alias(node) in names):
            raise PanelError('节点或订阅名称无法唯一区分，请核对名称后重试。')
        names.append(alias(node))
        options = source.get('option') or {}
        if options.get('use_proxy') or options.get('self_proxy'):
            raise PanelError('该订阅需要代理下载，无法安全开启独立更新。')
        interval = int(options.get('update_interval') or 1440)
        ident = digest([key, url, label, interval, options.get('user_agent')])[:20]
        name = '云鉴订阅-' + ident
        if name in providers:
            continue
        user_agent = options.get('user_agent') or 'clash.meta'
        if not isinstance(user_agent, str) or not user_agent.isprintable():
            raise PanelError('订阅请求头无效。')
        providers[name] = {
            'type': 'http', 'url': url, 'proxy': 'DIRECT', 'interval': max(15, interval) * 60,
            'path': './providers/yunjian-' + ident + '.yaml',
            'header': {'User-Agent': [user_agent]},
            'override': {'additional-suffix': '（' + label + '）'},
            'health-check': {'enable': False, 'lazy': False},
        }
    return assemble(providers, names, group, check_url)


def assemble(providers, names, group, check_url):
    # A provider-level filter keeps stale proxies when its last match disappears.
    # Only filter the fallback group. Multiple patterns define its global order.
    spec = {'name': group, 'type': 'fallback', 'url': check_url,
            'interval': 60, 'lazy': False, 'timeout': 5000, 'empty-fallback': 'REJECT'}
    if names:
        spec.update(use=list(providers), filter=chr(96).join(map(pattern, names)))
    else:
        spec['proxies'] = ['REJECT']
    return [providers, spec]


def trimmed(plan, routes):
    names = [r.proxy['name'] for r in routes]
    providers, group = plan
    kept = {key: spec for key, spec in providers.items()
            if any(n.endswith(spec['override']['additional-suffix']) for n in names)}
    return assemble(kept, names, group['name'], group['url'])


def from_script(raw):
    marker = b'\n  var nativePlan = JSON.parse('
    if marker not in raw:
        return None
    encoded = raw.rsplit(marker, 1)[1].split(b');\n', 1)[0]
    plan = json.loads(json.loads(encoded))
    if not isinstance(plan, list) or len(plan) != 2 or not all(isinstance(v, dict) for v in plan):
        raise PanelError('独立更新配置异常。')
    return plan


def check_core(controller):
    version = controller.request('GET', '/version').get('version', '')
    match = re.fullmatch(r'v?(\d+)\.(\d+)\.(\d+)', version)
    if not match or tuple(map(int, match.groups())) < (1, 19, 35):
        raise PanelError('独立更新需要可核实的 Mihomo 1.19.35 或更高正式版本。')


def runtime(plan, config, controller, group, names):
    providers, spec = plan
    pending = dict(state='pending', text='等待 Clash 加载独立更新配置')
    configured = config.get('proxy-providers') or {}
    groups = config.get('proxy-groups') or []
    current = next((g for g in groups if g['name'] == spec['name']), {})
    if not group or any(current.get(k) != spec.get(k) for k in ('use', 'filter', 'empty-fallback', 'type')):
        return False, pending
    stamps = []
    overdue = False
    available = set()
    for key, provider in providers.items():
        record = configured.get(key, {})
        if any(record.get(k) != provider[k] for k in ('type', 'url', 'interval', 'override')):
            return False, pending
        if any(key in (g.get('use') or []) and g['name'] != spec['name'] for g in groups):
            raise PanelError('独立更新集合被其他代理组引用，请核对 Clash。')
        live = controller.request('GET', '/providers/proxies/' + quote(key, safe=''))
        if live.get('vehicleType', '').lower() != 'http':
            return False, pending
        available.update(p['name'] for p in live['proxies'])
        try:
            stamp = datetime.fromisoformat(live.get('updatedAt', '')).timestamp()
            overdue |= time.time() - stamp > provider['interval'] + 300
            stamps.append(stamp)
        except (TypeError, ValueError, OSError, OverflowError):
            overdue = True
    expected = [n for n in names if n in available]
    if group.get('all') != (expected or ['REJECT']):
        return False, dict(state='pending', text='正在核对 Clash 主备顺序')
    if not expected:
        return True, dict(state='error', text='没有匹配线路，已阻止主备请求')
    if overdue:
        return True, dict(state='pending', text='Clash 更新逾期或时间未确认，请检查订阅')
    if len(expected) < len(names):
        return True, dict(state='pending', text=f'Clash 已跳过 {len(names)-len(expected)} 条缺失线路')
    return True, dict(state='independent', text='云鉴退出后仍有效 · 最早同步时间',
                      time=time.strftime('%m/%d %H:%M', time.localtime(min(stamps))))
