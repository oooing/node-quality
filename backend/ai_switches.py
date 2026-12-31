"""Observe the local Clash fallback without selecting a proxy or initiating checks."""
from datetime import datetime
import time
from urllib.parse import quote

from ai_failover import GROUP, SELECTOR, provider_name
from ai_routes import EMPTY, checked_names
from catalog import PanelError
from quality import DAY, HISTORY_DAYS, MONITOR_PERIODS
from clash_control import _effective_config

POLL = 5
HEALTH_INTERVAL = 15
PAGE_SIZE = 80


def measurements(node, url):
    # A manual delay test may use another URL. Only the group's own test is relevant.
    history = (node.get('extra') or {}).get(url, {}).get('history', [])
    samples = []
    for item in history:
        delay = item.get('delay')
        if type(delay) not in (int, float) or delay < 0:
            continue
        try:
            at = datetime.fromisoformat(item['time']).timestamp()
        except (TypeError, ValueError, OverflowError, OSError, KeyError):
            continue
        samples.append((at, delay > 0))
    return sorted(samples)


class LocalGroup:
    """Cache only local access details and names, never the subscription contents."""
    def __init__(self, feature):
        self.feature = feature
        self.signature = None
        self.controller = None

    def connect(self):
        roots = [root for root in self.feature._roots() if self.feature._path(root).is_file()]
        if len(roots) != 1:
            self.signature = None
            return False
        root = roots[0]
        path = self.feature._path(root)
        config_path = root / 'clash-verge.yaml'
        signature = (root, config_path.stat().st_mtime_ns, path.stat().st_mtime_ns)
        if self.signature == signature:
            return self.controller is not None
        config = _effective_config(root)
        group = next((g for g in config.get('proxy-groups', []) if g.get('name') == GROUP), {})
        self.controller = None
        if group.get('type') == 'fallback' and any(
                str(r).endswith(',' + SELECTOR) for r in config.get('rules', [])):
            self.names = set(checked_names(path.read_bytes()))
            self.providers = {}
            for key in group.get('use', []):
                provider = config.get('proxy-providers', {}).get(key, {})
                if key == provider_name(path):
                    self.providers[key] = ''
                elif key.startswith('云鉴订阅-'):
                    suffix = provider.get('override', {}).get('additional-suffix')
                    if suffix:
                        self.providers[key] = suffix
            self.controller = self.feature.control.controller_factory(config)
        self.signature = signature
        return self.controller is not None

    def selection(self):
        if not self.connect():
            return 'inactive', None
        if self.controller.request('GET', '/configs').get('mode') != 'rule':
            return 'inactive', None
        groups = {g['name']: g for g in self.controller.request('GET', '/group')['proxies']}
        parent = groups.get(SELECTOR, {})
        if parent.get('type') != 'Selector' or parent.get('now') != GROUP:
            return 'inactive', None
        group = groups.get(GROUP, {})
        order = group.get('all') or []
        if group.get('type') != 'Fallback':
            return 'unavailable', None
        if not order or order in (['REJECT'], [EMPTY]):
            return 'empty', None
        if group.get('now') not in order or not self.names.issuperset(order):
            return 'pending', None
        return 'active', group

    def health(self, group):
        primary = group['all'][0]
        keys = [k for k, suffix in self.providers.items() if primary.endswith(suffix)]
        if len(keys) != 1:
            return []
        provider = self.controller.request('GET', '/providers/proxies/' + quote(keys[0], safe=''))
        matches = [p for p in provider['proxies'] if p.get('name') == primary]
        if len(matches) != 1:
            return []
        return measurements(matches[0], group.get('testUrl'))


class SwitchRecorder:
    """One independent observer per desktop process, including when minimized to tray."""
    def __init__(self, feature, store):
        self.reader = LocalGroup(feature)
        self.store = store
        self.live = {'state': 'starting'}
        self.next_cleanup = 0

    def run(self, stop):
        while not stop.is_set():
            try:
                self.poll()
            except Exception:
                # Never expose controller errors, paths, or provider content in the UI.
                self.reader.signature = None
                self.live = dict(self.live, state='unavailable')
            stop.wait(POLL)

    def poll(self):
        now = time.time()
        if now >= self.next_cleanup:
            with self.store.connect() as db:
                db.execute('DELETE FROM ai_switches WHERE at < ?', (now - HISTORY_DAYS * DAY,))
            self.next_cleanup = now + DAY
        state, group = self.reader.selection()
        if group is None:
            self.live = {'state': state}
            return
        observed = time.time()
        previous = self.live
        samples = None
        if (previous.get('state') != 'active' or previous.get('order') != group['all']
                or previous.get('current') != group['now']
                or observed - previous.get('checked', 0) >= HEALTH_INTERVAL):
            try:
                samples = self.reader.health(group)
            except (PanelError, OSError, KeyError, ValueError, TypeError):
                # The group choice is useful even if provider checks are unavailable.
                samples = []
        self.observe(observed, group, samples)

    def observe(self, at, group, samples):
        order = group['all']
        current = group['now']
        primary = order[0]
        previous = self.live
        # Do not invent a switch across a restart, suspension or loss of control.
        continuous = 'at' in previous and 0 <= at - previous['at'] <= POLL * 3
        same_primary = continuous and previous['order'][0] == primary
        fixed = bool(group.get('fixed'))
        live = dict(state='active', at=at, current=current, order=order, fixed=fixed,
                    since=previous['since'] if continuous else at)
        events = []
        if same_primary:
            for key in ('last_sample', 'healthy', 'down_at', 'checked', 'has_checks'):
                live[key] = previous[key]
        else:
            live.update(last_sample=at, healthy=None, down_at=None, checked=0, has_checks=False)
        if samples is not None:
            live['checked'] = at
            valid = [(t, ok) for t, ok in samples if t <= at and t >= at - 180]
            live['has_checks'] = bool(valid)
            if not same_primary and valid:
                # Baseline only. Clash can retain failed tests from before AI takeover.
                live['healthy'] = valid[-1][1]
            for stamp, healthy in valid:
                if stamp <= live['last_sample']:
                    continue
                live['last_sample'] = stamp
                if healthy and live['healthy'] is False:
                    events.append((stamp, 'up', primary, None, None, live['down_at']))
                    live['down_at'] = None
                elif not healthy and live['down_at'] is None:
                    live['down_at'] = stamp
                    events.append((stamp, 'down', primary, None, None, None))
                live['healthy'] = healthy

        if continuous and previous['current'] != current:
            position = order.index(current)
            if previous['order'] != order:
                kind = 'plan'
            elif fixed:
                kind = 'manual'
            elif position:
                kind = 'backup'
            elif live['has_checks'] and live['healthy'] is True:
                kind = 'return'
            else:
                # Mihomo can report the first member even if every route is down.
                kind = 'selected'
            events.append((at, kind, current, previous['current'], position, None))

        if events:
            with self.store.connect() as db:
                db.executemany('''INSERT INTO ai_switches(at, kind, node, previous, position, down_at)
                                  VALUES (?, ?, ?, ?, ?, ?)''', events)
        self.live = live

    def history(self, days=7, before=None):
        if days not in MONITOR_PERIODS or (before is not None and not 0 < before < 2**63):
            raise ValueError('invalid history request')
        now = time.time()
        live = self.live
        if live.get('state') != 'active':
            live = {'state': live['state']}
        elif now - live['at'] > POLL * 3:
            live = {'state': 'unavailable'}
        query = 'SELECT * FROM ai_switches WHERE at >= ?'
        params = [now - days * DAY]
        if before is not None:
            query += ' AND (at, id) < (SELECT at, id FROM ai_switches WHERE id = ?)'
            params.append(before)
        query += ' ORDER BY at DESC, id DESC LIMIT ?'
        with self.store.connect() as db:
            cursor = db.execute(query, [*params, PAGE_SIZE + 1])
            columns = [c[0] for c in cursor.description]
            rows = [dict(zip(columns, row)) for row in cursor]
        status = {k: live.get(k) for k in ('state', 'current', 'since', 'at', 'healthy', 'down_at')}
        if not live.get('has_checks'):
            status['healthy'] = None
        status['primary'] = (live.get('order') or [None])[0]
        return {'status': status, 'events': rows[:PAGE_SIZE], 'more': len(rows) > PAGE_SIZE}
