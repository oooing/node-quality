"""Clash provider format. Route identity stays separate from the visible name."""
import hashlib
import json
import re
from typing import NamedTuple

import yaml

from catalog import PanelError

EMPTY = '云鉴·无可用线路'
FILE_MARKER = b'# Yunjian AI routes '
IDENTITIES = b'# Yunjian route ids '
LEGACY = re.compile(r'云鉴·([0-9a-f]{24})·([0-9a-f]{10})·')


class Route(NamedTuple):
    key: str
    fingerprint: str
    proxy: dict


def alias(node):
    return f'{node["name"]}（{node["profile_name"]}）'


def routes_file(nodes):
    routes = []
    used = set()
    for node in nodes:
        base = alias(node)
        name = base
        # Even the subscription names can coincide.
        number = 1
        while name in used:
            number += 1
            name = f'{base} #{number}'
        used.add(name)
        routes.append(Route(node['id'], node['fingerprint'][:10], dict(node['config'], name=name)))
    return encode_routes(routes)


def encode_routes(routes):
    # Keep metadata and the matching proxies in one checksummed, atomic write.
    identities = [[r.key, r.fingerprint] for r in routes]
    payload = [r.proxy for r in routes] or [{'name': EMPTY, 'type': 'reject'}]
    body = IDENTITIES + json.dumps(identities).encode() + b'\n'
    body += yaml.safe_dump({'proxies': payload}, allow_unicode=True, sort_keys=False).encode()
    return FILE_MARKER + hashlib.sha256(body).hexdigest().encode() + b'\n' + body


def checked_routes(content):
    header, _, body = content.partition(b'\n')
    if header != FILE_MARKER + hashlib.sha256(body).hexdigest().encode():
        raise PanelError('线路文件有外部修改，已停止覆盖。请核对后刷新。')
    try:
        payload = yaml.safe_load(body)['proxies']
        if payload == [{'name': EMPTY, 'type': 'reject'}]:
            return []
        if body.startswith(IDENTITIES):
            identities = json.loads(body.partition(b'\n')[0][len(IDENTITIES):])
        else:
            # Older versions embedded both identifiers in each proxy name.
            identities = [LEGACY.match(p['name']).groups() for p in payload]
        routes = [Route(key, fingerprint, proxy)
                  for (key, fingerprint), proxy in zip(identities, payload, strict=True)]
        if (not routes or len({r.key for r in routes}) != len(routes)
                or len({r.proxy['name'] for r in routes}) != len(routes)
                or any(not re.fullmatch('[0-9a-f]{24}', r.key) or
                       not re.fullmatch('[0-9a-f]{10}', r.fingerprint) for r in routes)):
            raise ValueError
        return routes
    except (AttributeError, KeyError, TypeError, ValueError, yaml.YAMLError):
        raise PanelError('主备线路格式异常，已保留原配置。') from None


def checked_names(content):
    return [r.proxy['name'] for r in checked_routes(content)] or [EMPTY]
