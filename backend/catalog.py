"""Shared errors and stable node identity; never connects to the user's controller."""
import hashlib
import json


class PanelError(Exception):
    pass


class QueryBlocked(PanelError):
    def __init__(self, message, kind=None):
        super().__init__(message)
        self.kind = kind


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def node_id(profile_id, proxy):
    return digest([profile_id, proxy.get('name'), proxy.get('type'), proxy.get('server'), proxy.get('port')])[:24]


def route_label(proxy):
    """Only an explicit node identifier is an identity. UUIDs/passwords can be shared."""
    stable = proxy.get('node-id')
    if isinstance(stable, (str, int)) and not isinstance(stable, bool) and str(stable).strip():
        return ('id', str(stable))
    return ('name', proxy.get('name', ''))


def quality_route(node):
    """Scoped by profile in SQLite. Never use this key to dial or select a proxy."""
    label = route_label(node.get('config') or node)
    if node.get('ambiguous_route') or not label[1].strip():
        return digest(['exact', node['id'], node['fingerprint']])
    return digest(label)
