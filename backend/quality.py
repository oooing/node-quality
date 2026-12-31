"""Lightweight, per-route monitoring. Only the existing serial worker can dial a route."""
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
import json
from statistics import mean, median, pstdev
import threading
import time

from catalog import PanelError, digest, quality_route
from quality_history import prepare_history
from recommendations import combined_score, monitor_rating

ZONE = timezone(timedelta(hours=8))
DAY = 86400
MONITOR_PERIODS = (1, 7, 30, 90, 180, 365)
HISTORY_DAYS = max(MONITOR_PERIODS)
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
    if days == 1:
        return now
    # All rows share the same calendar boundaries, including the unfinished day.
    today = datetime.fromtimestamp(now, ZONE).replace(hour=0, minute=0, second=0, microsecond=0)
    return today.timestamp() + DAY


def connection_trend(samples, days, now):
    bins = 24 if days == 1 else 28 if days == 7 else 30
    # Keep calendar blocks on whole days, including the 12/13-day blocks of a year.
    width = days * DAY // bins
    end = trend_end(days, now)
    start = end - days * DAY
    levels = [0] * bins
    counts = [[0, 0, 0, 0] for _ in range(bins)]  # first, retry, failed, unknown
    hours = [set() for _ in range(bins)]
    spans = [None] * bins
    events = {}
    pending = []
    previous = None
    for sample in samples:
        at = sample['at']
        if at < start or at > now:
            continue
        index = (int((at - start) // DAY) * bins // days if days >= 30
                 else min(bins - 1, int((at - start) // width)))
        if sample.get('config_change'):
            previous = None
            pending.clear()
        if sample['status'] != 'unknown':
            hours[index].add(int((at - start) // 3600))
            if spans[index] is None:
                spans[index] = [at, at]
            spans[index][1] = at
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
    return {'trend': levels, 'trend_end': end, 'trend_counts': counts, 'trend_events': events,
            'trend_hours': [len(seen) for seen in hours], 'trend_spans': spans}


def summarize(samples, days, now):
    # Follow-up probes locate recovery. Counting them as extra scheduled samples
    # would penalize a route simply because we checked it more often after failure.
    valid = [s for s in samples if s['status'] != 'unknown' and s['regular']]
    passed = [s for s in valid if s['status'] == 'up']
    delays = [s['ms'] for s in passed if s.get('ms')]
    peak = []
    observed_days, peak_days, observed_hours = set(), set(), set()
    for s in valid:
        local = datetime.fromtimestamp(s['at'], ZONE)
        observed_days.add(local.date())
        if days == 1:
            observed_hours.add(min(23, int((s['at'] - (now - DAY)) // 3600)))
        if 19 <= local.hour < 23:
            peak.append(s)
            peak_days.add(local.date())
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
    failed = False
    latest_exit = None
    for sample in samples:
        if sample.get('config_change'):
            failed = False
            latest_exit = None
        if sample.get('ip'):
            latest_exit = sample
        if sample['status'] == 'unknown':
            continue
        if sample['status'] == 'down' and not failed:
            outages.append({'start': sample['at'], 'note': sample['note']})
        elif sample['status'] == 'up' and failed:
            outages[-1]['end'] = sample['at']
        failed = sample['status'] == 'down'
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
            'monitored_days': len(observed_days), 'peak_days': len(peak_days),
            'monitored_hours': len(observed_hours) if days == 1 else None,
            'samples': len(valid), 'observations': len(samples), 'rate': rate, 'first': first,
            'start': samples[0]['at'] if samples else None,
            'end': samples[-1]['at'] if samples else None,
            'passed': len(passed), 'first_passed': first_passed,
            'retry_passed': retry_passed, 'retry_credit': RETRY_CREDIT,
            'breakdown': breakdown,
            'mean': avg, 'jitter': jitter, 'score': score, 'changes': changes,
            'ip_count': len(ips), 'comparisons': comparisons,
            'ip': latest_exit['ip'] if latest_exit else None,
            'ip_at': latest_exit['at'] if latest_exit else None,
            'outages': len(outages), 'last_outage': outages[-1] if outages else None,
            'peak_rate': ratio([s['status'] == 'up' for s in peak]),
            'peak_ms': round(mean(peak_ms)) if peak_ms else None,
            'speed': speeds[-1]['mbps'] if speeds else None,
            'speed_count': len(speeds), 'speed_median': speed_median, 'speed_target': SPEED_TARGET_MBPS,
            'speed_at': speeds[-1]['at'] if speeds else None,
            'speed_range': [min(s['mbps'] for s in speeds), max(s['mbps'] for s in speeds)] if len(speeds) > 1 else None,
            'last': samples[-1] if samples else None}


def _subscription_score(values, node_count, reviews=0):
    # Node purity has up to three decimals. Keep totals reproducible in the UI.
    points = round(sum(values), 3)
    count = len(values)
    return {
        'score': round(points / count, 1) if count else None,
        'scored': count, 'points': points, 'review': reviews,
        'high': sum(value >= 80 for value in values),
        'eligible': count > 0 and count * 2 >= node_count, 'rank': None,
    }


def _rank_subscriptions(items, metric):
    def sort_key(item):
        summary = item['metrics'][metric]
        score = summary['score']
        # Match the node list's tie ordering without giving equal scores different ranks.
        first = item['first'] if metric != 'purity' and score is not None else None
        return (not summary['eligible'], score is None, -(score or 0), -(first or 0))

    ordered = sorted(items, key=sort_key)
    previous_score = None
    rank = 0
    for position, item in enumerate(ordered, 1):
        summary = item['metrics'][metric]
        summary['position'] = position
        if not summary['eligible']:
            continue
        if summary['score'] != previous_score:
            rank = position
            previous_score = summary['score']
        summary['rank'] = rank
    return ordered


def subscription_ranking(profiles, rows):
    """Combine the displayed subscription averages and connectivity once."""
    groups = {key: [] for key in profiles}
    for row in rows:
        if row['profile_id'] in groups:
            groups[row['profile_id']].append(row)

    ranking = []
    for key, nodes in groups.items():
        monitored = [node for node in nodes if node['minutes']]
        scored = [node['stats'] for node in monitored
                  if node.get('stats') and node['stats'].get('score') is not None]
        ratings = [node['rating'] for node in monitored
                   if (node.get('rating') or {}).get('purity') is not None]
        quality = _subscription_score([s['score'] for s in scored], len(nodes))
        purity = _subscription_score([r['purity'] for r in ratings], len(nodes),
                                     sum(bool(r.get('review')) for r in ratings))
        # A disconnected node can still contribute to either column. Only the
        # separate count of high-scoring nodes uses individual overall scores.
        rate = round(mean(item['rate'] for item in scored), 1) if scored else None
        overall = {
            'score': combined_score(purity['score'], quality['score'], rate),
            'rank': None, 'review': purity['review'],
            'eligible': quality['eligible'] and purity['eligible'],
            'high': sum(r.get('overall') is not None and r['overall'] >= 80 for r in ratings),
        }
        ranking.append({
            'profile_id': key, 'name': profiles[key], 'nodes': len(nodes),
            'monitored': len(monitored),
            'metrics': {'quality': quality, 'purity': purity, 'overall': overall},
            'rate': rate,
            'first': round(mean(item['first'] for item in scored), 1) if scored else None,
        })

    _rank_subscriptions(ranking, 'purity')
    _rank_subscriptions(ranking, 'overall')
    ranking = _rank_subscriptions(ranking, 'quality')
    # Keep the original overview fields for clients using the quality-only list.
    for item in ranking:
        item.update(item['metrics']['quality'])
    return ranking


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
            prepare_history(db, service)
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
            db.execute('DELETE FROM quality_samples WHERE at < ?', (now - HISTORY_DAYS * DAY,))
            expired = [k for k, v in self.timers.items() if v['last'] < now - HISTORY_DAYS * DAY]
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

    def follow_refresh(self, previous, current):
        """Retain the user's monitoring scope, never dial a replacement on their behalf."""
        routes = {(n['profile_id'], quality_route(n)): n for n in current if not n.get('ambiguous_route')}
        replacements = {}
        for old in previous:
            new = routes.get((old['profile_id'], quality_route(old)))
            if new and new['id'] != old['id'] and not old.get('ambiguous_route'):
                replacements[old['id']] = new
        if not replacements:
            return
        plan = dict(self.plan)
        for field in ('nodes', 'exclude'):
            plan[field] = [replacements[key]['id'] if key in replacements else key for key in plan[field]]
        if plan != self.plan:
            self.service.save_settings({'quality': plan})
        # Favorite-only monitoring must keep its cadence as well. Leave risk,
        # IP, manual jobs, timers and AI selection bound to their exact configs.
        with self.store.connect() as db:
            for old_id, node in replacements.items():
                db.execute("""UPDATE OR IGNORE favorites SET node_id=?,
                           payload=json_set(payload,'$.id',?,'$.name',?,'$.type',?,'$.profile_name',?)
                           WHERE node_id=? AND json_extract(payload,'$.profile_id')=?""",
                           (node['id'], node['id'], node['name'], node['type'], node['profile_name'],
                            old_id, node['profile_id']))
        self.cache.clear()

    def summary(self, node, days, now, detail=False, *, db=None):
        key = node['id']
        clock = self.timer(node)
        if not clock and not detail and node.get('config') and digest(node['config']) != node['fingerprint']:
            return None
        route = quality_route(node)
        cache_key = (key, days)
        # Only 24h slides every minute. The two calendar windows move at
        # Beijing midnight. A new sample still invalidates its own route immediately.
        end = trend_end(days, now)
        window = int(now // 60) if days == 1 else end
        revision = (route, node['fingerprint'], clock.get('last'), window)
        cached = self.cache.get(cache_key)
        if not detail and cached and cached[0] == revision:
            return cached[1]
        start = end - DAY * days
        with (self.store.connect() if db is None else nullcontext(db)) as db:
            previous = None
            # One indexed seek for the first retained scheduled result, independent of the selected window.
            earliest = db.execute('''SELECT at FROM quality_samples
                WHERE profile=? AND route=? AND at BETWEEN ? AND ?
                AND json_extract(payload,'$.regular')=1 AND json_extract(payload,'$.status') IN ('up','down')
                ORDER BY at,id LIMIT 1''',
                (node['profile_id'], route, trend_end(HISTORY_DAYS, now) - HISTORY_DAYS * DAY, now)).fetchone()
            if detail:
                # Recognize a change on the first sample without scoring the preceding observation.
                prior = db.execute('''SELECT fingerprint FROM quality_samples
                                      WHERE profile=? AND route=? AND at<?
                                      ORDER BY at DESC,id DESC LIMIT 1''',
                                   (node['profile_id'], route, start)).fetchone()
                if prior:
                    previous = prior[0]
            rows = db.execute('''SELECT fingerprint,payload FROM quality_samples
                                 WHERE profile=? AND route=? AND at BETWEEN ? AND ? ORDER BY at,id''',
                              (node['profile_id'], route, start, now))
            samples = []
            for fingerprint, raw in rows:
                sample = json.loads(raw)
                if previous is not None and fingerprint != previous:
                    sample['config_change'] = True
                samples.append(sample)
                previous = fingerprint
        if not samples and not clock and not detail and not earliest:
            self.cache[cache_key] = (revision, None)
            return None
        result = summarize(samples, days, now)
        result['earliest_valid'] = earliest[0] if earliest else None
        if previous != node['fingerprint']:
            # Keep the period score, but don't report a stale exit or live status.
            result.update(last=None, ip=None, ip_at=None)
        self.cache[cache_key] = (revision, result)
        if detail:
            events = []
            previous_ips = {}
            failed = False
            for sample in samples:
                if sample.get('config_change'):
                    failed = False
                source = sample.get('ip_source', 'ipify')
                previous = previous_ips.get(source)
                change = sample.get('ip') and previous and sample['ip'] != previous
                recovered = failed and sample['status'] == 'up'
                if (sample.get('config_change') or change or recovered or (not failed and sample['status'] == 'down')
                        or sample.get('extra_error') or sample.get('mbps') is not None):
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
        with self.store.connect() as db:
            for node in nodes:
                minutes = interval(plan, node, favorites)
                if not minutes:
                    continue
                stats = self.summary(node, 7, now, db=db) or {}
                last = stats.get('last') or {}
                fresh = plan['enabled'] and now - last.get('at', 0) <= max(1800, minutes * 120)
                result[node['id']] = {'minutes': minutes, 'score': stats.get('score'), 'rate': stats.get('rate'),
                                      'status': last.get('status') if fresh else None,
                                      'fresh': bool(fresh and last.get('status') != 'unknown'),
                                      'changes': stats.get('changes', 0)}
        return result

    @staticmethod
    def due(timer, minutes):
        regular = timer.get('regular', 0) + minutes * 60
        return min(regular, timer.get('retry', regular))

    def overview(self, days, key=None, *, include_all=False, cancelled=None):
        if days not in MONITOR_PERIODS:
            raise PanelError('请选择支持的监控时段。')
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
        with self.store.connect() as db:
            for n in self.service.subscriptions.nodes():
                if key and n['id'] != key:
                    continue
                if cancelled and cancelled():
                    return None
                minutes = interval(plan, n, favorites)
                timer = self.timer(n)
                info = {'id': n['id'], 'name': n['name'], 'profile_id': n['profile_id'],
                        'profile': profiles.get(n['profile_id'], ''), 'unsupported': n.get('unsupported'),
                        'favorite': n['id'] in favorites, 'minutes': minutes,
                        'next_at': max(now, self.due(timer, minutes)) if minutes and plan['enabled'] else None}
                if minutes or key or include_all:
                    info['stats'] = self.summary(n, days, now, detail=bool(key), db=db)
                    node_id = n['id']
                    observed = next((r.get('observed_ip') or r.get('ip') for r in histories.get(node_id, [])
                                     if r.get('fingerprint') == n['fingerprint']
                                     and (r.get('observed_ip') or r.get('status') == 'ok')), None)
                    info['rating'] = monitor_rating(n, latest.get(node_id), attempts.get(node_id),
                                                    observed, info['stats'], checked)
                rows.append(info)
        subscriptions = subscription_ranking(profiles, rows) if not key and not include_all else []
        with self.lock:
            used = self.usage(now)
            return {'rows': rows, 'subscriptions': subscriptions,
                    'plan': plan, 'active': self.active, 'queued': list(self.pending),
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
                db.execute('''INSERT INTO quality_samples(node,fingerprint,at,cost,payload,profile,route)
                              VALUES(?,?,?,?,?,?,?)''',
                           (key, node['fingerprint'], now, cost, json.dumps(sample, ensure_ascii=False),
                            node['profile_id'], quality_route(node)))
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
