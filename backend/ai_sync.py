"""Resolve AI choices against Clash's own files without updating the detection cache."""
from collections import defaultdict
import json
from pathlib import Path
import time

from catalog import PanelError, digest, node_id
from subscriptions import extract_nodes, read_yaml


def identity(node):
    return [node['profile_id'], node['name'], node['type']]


def endpoint(proxy):
    return digest([proxy.get('type'), proxy.get('server'), proxy.get('port')])


def local_nodes(source):
    directory = (Path(source['source_root']) / 'profiles').resolve()
    cache = Path(source['cache']).resolve()
    if not cache.is_relative_to(directory):
        raise PanelError('订阅路径异常')
    data = read_yaml(cache)
    # Incomplete YAML can parse as a valid shorter list. A malformed row
    # must never be treated as evidence that a particular node was removed.
    proxies = data.get('proxies', [])
    if not isinstance(proxies, list) or any(
        not isinstance(p, dict) or not isinstance(p.get('name'), str) or not p['name']
        or not p.get('server') or not p.get('port') or not p.get('type') for p in proxies
    ):
        raise PanelError('订阅未完整写入')
    if len({p['name'] for p in proxies}) != len(proxies):
        raise PanelError('订阅节点重名')
    nodes = extract_nodes(data, source, source['source_root'])
    names = defaultdict(list)
    for node in nodes:
        names[node['name']].append(node)
    return names, bool(data.get('proxy-providers'))


class RouteSources:
    """Remember subscription and name, never passwords or subscription URLs."""
    def __init__(self, directory, replace):
        self.path = directory / 'ai-sources.state'
        self.replace = replace
        self.raw = self.path.read_bytes() if self.path.exists() else None
        self.bindings = json.loads(self.raw) if self.raw else {}
        self.missing = {}

    def remember(self, nodes):
        for node in nodes:
            self.bindings[node['id']] = identity(node)
        if self.bindings:
            content = json.dumps(self.bindings, ensure_ascii=False).encode()
            if content != self.raw:
                self.replace(self.path, self.raw, content)
                self.raw = content

    def resolve(self, subscriptions, keys, published, supported, *, scan=False):
        with subscriptions.lock:
            sources = {key: {k: v for k, v in s.items() if k in (
                'id', 'name', 'source_root', 'cache', 'source_missing', 'removed_locally')}
                for key, s in subscriptions.items.items()}
            cache = subscriptions.nodes()
        nodes = {n['id']: n for n in cache}
        indexed = defaultdict(list)
        for n in cache:
            indexed[tuple(identity(n))].append(n)
        known = {k: identity(nodes[k]) for k in keys if k in nodes}
        # Recover old published IDs even if the detection cache changed first.
        for key, route in published.items():
            if key in known or key in self.bindings:
                continue
            label = route.proxy['name']
            for profile, source in sources.items():
                if source.get('source_missing'):
                    continue
                name = label.split('·', 3)[-1] if label.startswith('云鉴·') else label.rsplit('（', 1)[0]
                if node_id(profile, dict(route.proxy, name=name)) == key:
                    known[key] = [profile, name, route.proxy['type']]
                    break
        loaded = {}
        issues = {}
        removed = set()
        for key in keys:
            link = self.bindings.get(key) or known.get(key)
            if not link:
                # Never discard a legacy choice just because its cache ID
                # disappeared before we could establish which source owns it.
                issues[key] = '原订阅待核对'
                label = published[key].proxy['name'] if key in published else '未识别的线路'
                nodes[key] = dict(id=key, name=label, type='', profile_id='', profile_name='',
                                  unsupported=True, fingerprint='', config={})
                continue
            profile, name, protocol = link
            source = sources.get(profile)
            if not source or source.get('source_missing'):
                if key not in nodes:
                    removed.add(key)
                continue
            if not source.get('source_root'):
                if key not in nodes:
                    removed.add(key)
                continue
            if profile not in loaded:
                try:
                    loaded[profile] = local_nodes(source)
                except (PanelError, OSError, TypeError, ValueError, KeyError) as error:
                    loaded[profile] = '订阅节点重名' if str(error) == '订阅节点重名' else '订阅读取失败'
            previous = nodes.get(key)
            old = published[key].proxy if key in published else (previous or {}).get('config')
            if isinstance(loaded[profile], str):
                issues[key] = loaded[profile]
            else:
                names, has_providers = loaded[profile]
                matches = names.get(name, [])
                if not matches:
                    renamed = old and any(endpoint(n['config']) == endpoint(old)
                                          for group in names.values() for n in group)
                    if renamed or has_providers:
                        issues[key] = '节点名称待核对'
                    elif scan and key in self.missing and time.monotonic() - self.missing[key] >= 55:
                        self.missing.pop(key, None)
                        removed.add(key)
                        nodes.pop(key, None)
                        continue
                    else:
                        issues[key] = '节点缺失待复核'
                elif len(matches) != 1 or matches[0]['type'] != protocol or not supported(matches[0]):
                    issues[key] = '节点重名或协议变化'
                else:
                    fresh = matches[0]
                    # Each selected row keeps its original key across endpoint rotations.
                    cached = indexed.get(tuple(link), [])
                    metric = cached[0] if len(cached) == 1 else None
                    if not previous or previous['config'] != fresh['config']:
                        nodes[key] = dict(fresh, id=key,
                                          metricId=metric['id'] if metric and metric['fingerprint'] == fresh['fingerprint'] else None)
            if issues.get(key) != '节点缺失待复核':
                self.missing.pop(key, None)
            elif scan:
                # Only compare complete snapshots taken at least one cycle apart.
                self.missing.setdefault(key, time.monotonic())
            if key in issues and not previous:
                nodes[key] = dict(id=key, name=name, type=protocol, profile_id=profile,
                                  profile_name=source['name'], unsupported=True, fingerprint='', config={})
        self.remember(nodes[k] for k in keys if k in nodes and k not in removed and nodes[k]['profile_id'])
        return nodes, issues, removed
