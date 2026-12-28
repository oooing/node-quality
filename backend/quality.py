"""Lightweight, per-route monitoring. Only the existing serial worker can dial a route."""
from datetime import datetime, timedelta, timezone
import json
from statistics import mean, median, pstdev
import threading
import time

from catalog import PanelError
from recommendations import monitor_rating

ZONE = timezone(timedelta(hours=8))
DAY = 86400
RETRY_CREDIT = 0.5
# Budget units are estimates including handshakes, not the ISP's billing meter.
REQUEST_BYTES = 20000
DOWNLOAD_BYTES = 1000000
SPEED_TARGET_MBPS = 10
AUTO_SPEED_LIMIT = 10
AUTO_SPEED_GAP = 30 * 60
DEFAULT_PLAN = {
    'enabled': False, 'all': True, 'favorites': True,
    'profiles': [], 'nodes': [], 'exclude': [],
    'minutes': 60, 'favorite_minutes': 10, 'focus_minutes': 5,
    'ip_hours': 12, 'daily_mb': 150, 'auto_speed': False,
}
LIMITS = {'minutes': (5, 1440), 'favorite_minutes': (5, 1440),
          'focus_minutes': (5, 1440), 'ip_hours': (1, 24), 'daily_mb': (1, 5000)}


def normalize_plan(raw):
    if not isinstance(raw, dict) or set(raw) - set(DEFAULT_PLAN):
        raise PanelError('监控设置无效。')
    plan = {**DEFAULT_PLAN, **raw}
    for key, value in plan.items():
        if key in LIMITS:
            low, high = LIMITS[key]
            if type(value) is not int or not low <= value <= high:
                raise PanelError(f'请输入 {low} 至 {high} 的整数。')
        elif isinstance(DEFAULT_PLAN[key], list):
            if not isinstance(value, list) or not all(isinstance(x, str) and 0 < len(x) <= 120 for x in value):
                raise PanelError('请选择有效的订阅或线路。')
            plan[key] = list(dict.fromkeys(value))
        elif type(value) is not bool:
            raise PanelError('监控开关设置无效。')
    return plan


def interval(plan, node, favorites):
    key = node['id']
    if node.get('unsupported') or key in plan['exclude']:
        return None
    periods = []
    if plan['all'] or node['profile_id'] in plan['profiles']:
        periods.append(plan['minutes'])
    if plan['favorites'] and key in favorites:
        periods.append(plan['favorite_minutes'])
    if key in plan['nodes']:
        periods.append(plan['focus_minutes'])
    return min(periods, default=None)


def sample_result(record):
    connection = record.get('connectivity') or {}
    diagnostic = record.get('diagnosis') or {}
    attempts = connection.get('attempts') or []
    if connection.get('status') == 'ok':
        first = not record.get('retried') and len(attempts) <= 1 and not record.get('alternate_entry')
        return {'status': 'up', 'first': first, 'ms': connection.get('delay_ms'),
                'note': '' if first else '重试后连通'}
    if (diagnostic.get('category') in ('local', 'config', 'site')
            or diagnostic.get('code') in ('dns', 'entry_dns_failed', 'clash_dns_no_ipv4')
            or not connection or connection.get('status') == 'unknown'):
        return {'status': 'unknown', 'note': diagnostic.get('message') or '网络或检测环境未确认'}
    return {'status': 'down', 'note': diagnostic.get('message') or '两个测试站均未连通'}


def ratio(values):
    return round(100 * sum(values) / len(values), 1) if values else None


def trend_end(days, now):
    if days != 7:
        return now
    # The weekly chart reserves four slots per calendar day, including today.
    today = datetime.fromtimestamp(now, ZONE).replace(hour=0, minute=0, second=0, microsecond=0)
    return today.timestamp() + DAY


def connection_trend(samples, days, now):
    bins = 24 if days == 1 else 28 if days == 7 else 30
    width = days * DAY // bins
    end = trend_end(days, now)
    start = end - days * DAY
    levels = [0] * bins
    counts = [[0, 0, 0, 0] for _ in range(bins)]  # first, retry, failed, unknown
    events = {}
    pending = []
    previous = None
    for sample in samples:
        at = sample['at']
        index = min(bins - 1, max(0, int((at - start) // width)))
        if sample['status'] == 'down':
            counts[index][2] += 1
            levels[index] = max(levels[index], 3)
            # Never paint unobserved time red. A retry can be scheduled up to
            # 30 minutes later; allow one more interval for a busy queue.
            consecutive = previous is not None and at - previous['at'] <= 3600
            if consecutive:
                levels[index] = levels[previous['index']] = 4
                pending[-1]['consecutive'] = True
            if not consecutive or previous['index'] != index:
                event = {'times': [], 'consecutive': consecutive}
                events.setdefault(index, []).append(event)
                pending.append(event)
            pending[-1]['times'].append(at)
            previous = {'at': at, 'index': index}
            continue
        previous = None
        if sample['status'] == 'unknown':
            counts[index][3] += 1
            continue
        level = 1 if sample.get('first') else 2
        counts[index][level - 1] += 1
        levels[index] = max(levels[index], level)
        for event in pending:
            event['recovered'] = at
        pending.clear()
    return {'trend': levels, 'trend_end': end, 'trend_counts': counts, 'trend_events': events}


def summarize(samples, days, now):
    # Follow-up probes locate recovery. Counting them as extra scheduled samples
    # would penalize a route simply because we checked it more often after failure.
    valid = [s for s in samples if s['status'] != 'unknown' and s['regular']]
    passed = [s for s in valid if s['status'] == 'up']
    delays = [s['ms'] for s in passed if s.get('ms')]
    peak = [s for s in valid if 19 <= datetime.fromtimestamp(s['at'], ZONE).hour < 23]
    peak_ms = [s['ms'] for s in peak if s.get('ms')]
    avg = round(mean(delays)) if delays else None
    jitter = round(pstdev(delays)) if len(delays) >= 2 else None
    rate = ratio([s['status'] == 'up' for s in valid])
    first_passed = sum(bool(s.get('first')) for s in passed)
    retry_passed = len(passed) - first_passed
    first = round(100 * first_passed / len(valid), 1) if valid else None
    ips = [s for s in samples if s.get('ip')]
    # Split-routing proxies can legitimately use different exits for each provider.
    previous_ips = {}
    changes = 0
    for observation in ips:
        source = observation.get('ip_source', 'ipify')
        changes += int(source in previous_ips and previous_ips[source] != observation['ip'])
        previous_ips[source] = observation['ip']
    comparisons = len(ips) - len(previous_ips)
    speeds = [s for s in samples if s.get('mbps') is not None and s['mbps'] >= 0]
    speed_median = round(median(s['mbps'] for s in speeds), 3) if speeds else None
    outages = []
    for sample in samples:
        if sample['status'] == 'unknown':
            continue
        open_event = outages and not outages[-1].get('end')
        if sample['status'] == 'down' and not open_event:
            outages.append({'start': sample['at'], 'note': sample['note']})
        elif sample['status'] == 'up' and open_event:
            outages[-1]['end'] = sample['at']
    score = None
    breakdown = None
    if len(valid) >= 6 and valid[-1]['at'] - valid[0]['at'] >= 1800:
        # 40 availability, 20 variability, 20 IP persistence, 10 latency, 10 outages.
        # Missing measurements have no weight. An unreachable route scores zero.
        # A retry within a scheduled probe is a partial success. Separate
        # recovery checks are already excluded from the scheduled sample set.
        credited = first_passed + RETRY_CREDIT * retry_passed
        parts = {
            'availability': (40 * credited / len(valid), 40),
            'outages': (10 * max(0, 1 - len(outages) / len(valid) * 5), 10),
        }
        if avg is not None:
            parts['latency'] = (10 * max(0, min(1, (1200 - avg) / 1000)), 10)
        if jitter is not None:
            parts['jitter'] = (20 * max(0, 1 - jitter / 350), 20)
        if comparisons:
            parts['ip'] = (20 * (1 - changes / comparisons), 20)
        points = sum(value for value, _ in parts.values())
        weight = sum(limit for _, limit in parts.values())
        base = 100 * points / weight
        # Leave unmeasured routes on the original scale. Use a median so one
        # unusually fast or slow transfer does not dominate a longer window.
        speed_score = None
        total = base
        if speed_median is not None:
            speed_score = min(100, 100 * speed_median / SPEED_TARGET_MBPS)
            total = 0.9 * base + 0.1 * speed_score
        score = min(round(rate), round(total))
        breakdown = {'parts': parts, 'points': points, 'weight': weight, 'cap': round(rate),
                     'base': base, 'speed_score': speed_score, 'normalized': round(total)}
    return {**connection_trend(samples, days, now),
            'samples': len(valid), 'observations': len(samples), 'rate': rate, 'first': first,
            'start': samples[0]['at'] if samples else None,
            'passed': len(passed), 'first_passed': first_passed,
            'retry_passed': retry_passed, 'retry_credit': RETRY_CREDIT,
            'breakdown': breakdown,
            'mean': avg, 'jitter': jitter, 'score': score, 'changes': changes,
            'ip_count': len(ips), 'comparisons': comparisons, 'ip': ips[-1]['ip'] if ips else None,
            'ip_at': ips[-1]['at'] if ips else None,
            'outages': len(outages), 'last_outage': outages[-1] if outages else None,
            'peak_rate': ratio([s['status'] == 'up' for s in peak]),
            'peak_ms': round(mean(peak_ms)) if peak_ms else None,
            'speed': speeds[-1]['mbps'] if speeds else None,
            'speed_count': len(speeds), 'speed_median': speed_median, 'speed_target': SPEED_TARGET_MBPS,
            'speed_at': speeds[-1]['at'] if speeds else None,
            'speed_range': [min(s['mbps'] for s in speeds), max(s['mbps'] for s in speeds)] if len(speeds) > 1 else None,
            'last': samples[-1] if samples else None}


class QualityMonitor:
    def __init__(self, service):
        self.service = service
        self.store = service.store
        self.lock = threading.RLock()
        self.pending = {}
        self.active = None
        self.error = ''
        self.next_probe = 0
        self.cache = {}
        self.last_cleanup = 0
        with self.store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS quality_samples (
                    id INTEGER PRIMARY KEY, node TEXT NOT NULL, fingerprint TEXT NOT NULL,
                    at REAL NOT NULL, cost INTEGER NOT NULL, payload TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS quality_history ON quality_samples(node, fingerprint, at);
                CREATE INDEX IF NOT EXISTS quality_time ON quality_samples(at);
                CREATE TABLE IF NOT EXISTS quality_timers (node TEXT PRIMARY KEY, payload TEXT NOT NULL);
            """)
            self.timers = {k: json.loads(v) for k, v in db.execute('SELECT node,payload FROM quality_timers')}
            self.auto_attempts = [row[0] for row in db.execute(
                "SELECT at FROM quality_samples WHERE at>? AND json_extract(payload,'$.auto_speed')=1 ORDER BY at",
                (time.time() - DAY,))]
        self.speed_deferred = {}
        self.cleanup(time.time())

    @property
    def plan(self):
        return self.service.settings['quality']

    def cleanup(self, now):
        if now - self.last_cleanup < 3600:
            return
        with self.lock, self.store.connect() as db:
            db.execute('DELETE FROM quality_samples WHERE at < ?', (now - 30 * DAY,))
            expired = [k for k, v in self.timers.items() if v['last'] < now - 30 * DAY]
            for key in expired:
                db.execute('DELETE FROM quality_timers WHERE node=?', (key,))
                del self.timers[key]
            self.cache.clear()
            self.last_cleanup = now

    def usage(self, now):
        start = datetime.fromtimestamp(now, ZONE).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        with self.store.connect() as db:
            return db.execute('SELECT coalesce(sum(cost),0) FROM quality_samples WHERE at>=?', (start,)).fetchone()[0]

    def favorites(self):
        with self.store.connect() as db:
            return {row[0] for row in db.execute('SELECT node_id FROM favorites')}

    def timer(self, node):
        t = self.timers.get(node['id'], {})
        return t if t.get('fingerprint') == node['fingerprint'] else {}

    def summary(self, node, days, now, detail=False):
        key = node['id']
        clock = self.timer(node)
        if not clock and not detail:
            return None
        cache_key = (key, days)
        revision = (node['fingerprint'], clock.get('last'), int(now // 60))
        cached = self.cache.get(cache_key)
        if not detail and cached and cached[0] == revision:
            return cached[1]
        with self.store.connect() as db:
            rows = db.execute('SELECT payload FROM quality_samples WHERE node=? AND fingerprint=? AND at BETWEEN ? AND ? ORDER BY at,id',
                              (key, node['fingerprint'], trend_end(days, now) - DAY * days, now))
            samples = [json.loads(row[0]) for row in rows]
        result = summarize(samples, days, now)
        self.cache[cache_key] = (revision, result)
        if detail:
            events = []
            previous_ips = {}
            failed = False
            for sample in samples:
                source = sample.get('ip_source', 'ipify')
                previous = previous_ips.get(source)
                change = sample.get('ip') and previous and sample['ip'] != previous
                recovered = failed and sample['status'] == 'up'
                if change or recovered or (not failed and sample['status'] == 'down') or sample.get('extra_error') or sample.get('mbps') is not None:
                    events.append(dict(sample, previous_ip=previous if change else None, recovered=recovered))
                if sample.get('ip'):
                    previous_ips[source] = sample['ip']
                if sample['status'] != 'unknown':
                    failed = sample['status'] == 'down'
            return dict(result, events=events[::-1], recent=samples[-100:][::-1])
        return result

    def cards(self, nodes, favorites):
        now = time.time()
        plan = self.plan
        result = {}
        for node in nodes:
            minutes = interval(plan, node, favorites)
            if not minutes:
                continue
            stats = self.summary(node, 7, now) or {}
            last = stats.get('last') or {}
            fresh = plan['enabled'] and now - last.get('at', 0) <= max(1800, minutes * 120)
            result[node['id']] = {'minutes': minutes, 'score': stats.get('score'),
                                  'status': last.get('status') if fresh else None,
                                  'fresh': bool(fresh and last.get('status') != 'unknown'),
                                  'changes': stats.get('changes', 0)}
        return result

    @staticmethod
    def due(timer, minutes):
        regular = timer.get('regular', 0) + minutes * 60
        return min(regular, timer.get('retry', regular))

    def overview(self, days, key=None, *, include_all=False):
        if days not in (1, 7, 30):
            raise PanelError('请选择 24 小时、7 天或 30 天。')
        now = time.time()
        plan = self.plan
        favorites = self.favorites()
        profiles = {p['id']: p['name'] for p in self.service.subscriptions.public()}
        latest, attempts, _ = self.store.snapshot()
        # A later timeout must not hide evidence that the previous exit changed.
        pending = {k for k, a in attempts.items() if (not key or key == k) and k in latest
                   and a.get('status') != 'ok' and not a.get('observed_ip')}
        histories = self.store.histories(pending) if pending else {}
        checked = datetime.fromtimestamp(now, ZONE)
        rows = []
        for n in self.service.subscriptions.nodes():
            if key and n['id'] != key:
                continue
            minutes = interval(plan, n, favorites)
            timer = self.timer(n)
            info = {'id': n['id'], 'name': n['name'], 'profile_id': n['profile_id'],
                    'profile': profiles.get(n['profile_id'], ''), 'unsupported': n.get('unsupported'),
                    'favorite': n['id'] in favorites, 'minutes': minutes,
                    'next_at': max(now, self.due(timer, minutes)) if minutes and plan['enabled'] else None}
            if minutes or key or include_all:
                info['stats'] = self.summary(n, days, now, detail=bool(key))
                node_id = n['id']
                observed = next((r.get('observed_ip') or r.get('ip') for r in histories.get(node_id, [])
                                 if r.get('fingerprint') == n['fingerprint']
                                 and (r.get('observed_ip') or r.get('status') == 'ok')), None)
                info['rating'] = monitor_rating(n, latest.get(node_id), attempts.get(node_id),
                                                observed, info['stats'], checked)
            rows.append(info)
        with self.lock:
            used = self.usage(now)
            return {'rows': rows, 'plan': plan, 'active': self.active, 'queued': list(self.pending),
                    'auto_speed_count': sum(t > now - DAY for t in self.auto_attempts),
                    'auto_speed_limit': AUTO_SPEED_LIMIT, 'auto_speed_gap': AUTO_SPEED_GAP // 60,
                    'used': used, 'limited': used + 4 * REQUEST_BYTES > plan['daily_mb'] * 1000000,
                    'error': self.error, 'now': now, 'trend_end': trend_end(days, now)}

    def enqueue(self, key, speed=False):
        if not isinstance(key, str) or type(speed) is not bool:
            raise PanelError('请选择有效的线路。')
        n = next((n for n in self.service.subscriptions.nodes() if n['id'] == key), None)
        if not n or n.get('unsupported'):
            raise PanelError('线路已移除或无法独立检测。')
        with self.lock:
            if self.usage(time.time()) + REQUEST_BYTES * 6 + (DOWNLOAD_BYTES + REQUEST_BYTES if speed else 0) > self.plan['daily_mb'] * 1000000:
                raise PanelError('今天的监控预算不足，可调整预算或明天再试。')
            if self.active == key:
                raise PanelError('正在检查这条线路，请稍后再试。')
            self.pending[key] = speed or self.pending.get(key, False)
        self.service.wake.set()

    def save(self, node, sample, now, minutes, cost=0):
        key = node['id']
        t = dict(self.timer(node))
        regular = t.get('regular', 0) + minutes * 60 <= now
        sample = dict(sample, at=now, regular=regular)
        t.update(last=now, fingerprint=node['fingerprint'])
        if regular:
            t['regular'] = now
        if sample.get('ip_attempt'):
            t['ip_at'] = now
        if sample.get('speed_attempt'):
            t['speed_at'] = now
        if sample['status'] == 'down':
            t['failures'] = t.get('failures', 0) + 1
            t['retry'] = now + (120, 300, 900, 1800)[min(3, t['failures'] - 1)]
        elif sample['status'] == 'up':
            if t.pop('failures', 0):
                t['retry'] = now + 300
            else:
                t.pop('retry', None)
        else:
            t['retry'] = now + min(minutes * 60, 600)
        with self.lock:
            with self.store.connect() as db:
                db.execute('INSERT INTO quality_samples(node,fingerprint,at,cost,payload) VALUES(?,?,?,?,?)',
                           (key, node['fingerprint'], now, cost, json.dumps(sample, ensure_ascii=False)))
                db.execute('INSERT OR REPLACE INTO quality_timers VALUES(?,?)', (key, json.dumps(t)))
            self.timers[key] = t
            if sample.get('auto_speed'):
                self.auto_attempts = [t for t in self.auto_attempts if t > now - DAY] + [now]

    def speed_due(self, plan, node, nodes, favorites, now):
        if not plan['auto_speed']:
            return False
        if self.auto_attempts and now - self.auto_attempts[-1] < AUTO_SPEED_GAP:
            return False
        if sum(t > now - DAY for t in self.auto_attempts) >= AUTO_SPEED_LIMIT:
            return False
        targets = set(plan['nodes'])
        if plan['favorites']:
            targets.update(favorites)
        if node['id'] not in targets:
            return False
        # Give never-tested or oldest lines first turn, even across restarts.
        eligible = {}
        for candidate in nodes:
            key = candidate['id']
            if key not in targets or not interval(plan, candidate, favorites):
                continue
            timer = self.timer(candidate)
            last = timer.get('speed_at', 0)
            if now - last >= DAY and self.speed_deferred.get(key, 0) <= now and not timer.get('retry'):
                eligible[key] = last
        return node['id'] in eligible and eligible[node['id']] == min(eligible.values())

    def reuse(self, node, record):
        if not self.plan['enabled'] or not record.get('connectivity'):
            return
        minutes = interval(self.plan, node, self.favorites())
        now = time.time()
        if minutes and self.due(self.timer(node), minutes) <= now:
            self.save(node, dict(sample_result(record), reused=True), now, minutes)

    def step(self):
        try:
            return self._step()
        except Exception:
            # Monitoring errors must not put the independent risk queue on cooldown.
            self.error = '监控暂时未完成，稍后自动重试。'
            self.next_probe = time.time() + 60
            return False

    def _step(self):
        now = time.time()
        self.cleanup(now)
        plan = self.plan
        if not self.pending and (not plan['enabled'] or now < self.next_probe):
            return False
        nodes = self.service.subscriptions.nodes()
        favorites = self.favorites()
        with self.lock:
            key = next(iter(self.pending), None)
            manual = key is not None
            speed = self.pending.pop(key) if manual else False
        if manual:
            node = next((n for n in nodes if n['id'] == key and not n.get('unsupported')), None)
            if not node:
                self.error = '线路已移除，已取消本次检测。'
                return False
            minutes = interval(plan, node, favorites) or plan['minutes']
        else:
            due = []
            for n in nodes:
                period = interval(plan, n, favorites)
                if not period:
                    continue
                timer = self.timer(n)
                when = self.due(timer, period) if timer else now - period * 60
                # Prioritize overdue checks relative to their intended cadence.
                if when <= now:
                    due.append(((now - when) / period, -period, n, period))
            if not due:
                self.next_probe = now + 5
                return False
            _, _, node, minutes = max(due, key=lambda v: v[:2])
            key = node['id']
        timer = self.timer(node)
        ip = manual or now - timer.get('ip_at', 0) >= plan['ip_hours'] * 3600
        if not manual:
            speed = self.speed_due(plan, node, nodes, favorites, now)
        remaining = plan['daily_mb'] * 1000000 - self.usage(now)
        if remaining < (4 + 2 * int(ip)) * REQUEST_BYTES + (DOWNLOAD_BYTES + REQUEST_BYTES if speed else 0):
            if manual:
                self.error = '今天的监控预算不足，请调整预算。'
                return False
            speed = False
            ip = ip and remaining >= 6 * REQUEST_BYTES
            if remaining < 4 * REQUEST_BYTES:
                self.next_probe = now + 60
                return False
        with self.lock:
            self.active = key
            self.error = ''
        detector = self.service.detector
        try:
            detector.interface = self.service.network.interface()
            detector.interface_index = (self.service.network.value or {}).get('index')
            reserved = 2 * int(ip) * REQUEST_BYTES + (DOWNLOAD_BYTES + REQUEST_BYTES if speed else 0)
            limit = min(8, (remaining - reserved) // REQUEST_BYTES)
            options = {'ip': ip, 'speed': speed, 'limit': limit, 'remaining': limit}
            if speed and not manual:
                self.speed_deferred[key] = now + 3600
                options['allow_speed'] = lambda: self.plan is plan and self.service.control.speed_safe(node)
            record = detector.check(node, latency_only=True, quality=options)
            sample = sample_result(record)
            sample.update(record.get('quality') or {})
            if not manual and speed and sample.get('speed_attempt'):
                sample['auto_speed'] = True
            calls = max(1, record.get('quality_requests', 1)) + sample.get('ip_requests', int(bool(sample.get('ip_attempt'))))
            cost = calls * REQUEST_BYTES + (DOWNLOAD_BYTES + REQUEST_BYTES if sample.get('speed_attempt') else 0)
            self.save(node, sample, time.time(), minutes, cost)
        except PanelError:
            self.error = '本机网络不可用，稍后自动重试。'
            self.save(node, {'status': 'unknown', 'note': '本机网络不可用'}, time.time(), minutes)
            self.next_probe = time.time() + 60
        finally:
            self.active = None
            self.next_probe = max(self.next_probe, time.time() + 2)
        return True

