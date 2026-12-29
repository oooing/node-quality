"""Persistent, sequential background scheduling; no API for switching user proxies."""
from collections import Counter, deque
from datetime import datetime
import json
import os
import sqlite3
from pathlib import Path
import threading
import time

from catalog import PanelError
from app_update import VERSION
from clash_control import ClashControl
from ai_failover import AIFailover
from ai_switches import SwitchRecorder
from detector import Detector
from network import Network
from quality import QualityMonitor, normalize_plan
from relink import relink
from recommendations import rank_nodes, normalize_options, assess_node
from store import Store
from subscriptions import Subscriptions
from ping0_bridge import Ping0Bridge
from ping0_runner import Ping0Runner

CHECK_HOURS = 24
UPDATE_HOURS = 24
DEFAULTS = {'paused': False, 'recommendation': {'max_risk': 30, 'regions': [], 'preference': 'balanced'}}


def timestamp(value):
    try:
        return datetime.fromisoformat(value).timestamp()
    except (ValueError, TypeError):
        return 0


def is_due(node, attempt, now, candidate_ids, settings):
    if node.get('unsupported'):
        return False
    if not attempt or attempt.get('fingerprint') != node['fingerprint']:
        return True
    return now - timestamp(attempt['checked_at']) >= CHECK_HOURS * 3600


def check_outcome(record):
    if record['status'] == 'ok':
        return 'ok'
    diagnosis = record.get('diagnosis') or {}
    code = diagnosis.get('code')
    connection = (record.get('connectivity') or {}).get('status')
    if code in ('entry_dns_failed', 'dns') or (code == 'clash_dns_no_ipv4' and not connection):
        return 'entry_dns'
    if connection == 'ok':
        message = str(diagnosis.get('message') or record.get('error') or '')
        return 'score_timeout' if '超时' in message else 'score_unavailable'
    if code in ('timeout', 'entry_tcp_timeout', 'entry_tls_timeout', 'test_sites_timeout'):
        return 'connection_timeout'
    if diagnosis.get('category') in ('local', 'config'):
        return 'not_checked'
    return 'connection_timeout' if connection == 'timeout' else 'other'


def detection_progress(nodes, attempts, now, candidate_ids, settings, pending=(), *, include_issues=False):
    """Current subscription coverage, using the same freshness rules as the scheduler.

    Completed means attempted (including failures), not necessarily usable. A
    manual recheck is pending even when its previous result is still fresh.
    """
    eligible = [node for node in nodes if not node.get('unsupported')]
    completed = [(node, attempts[node['id']]) for node in eligible
                 if node['id'] not in pending and not is_due(
                     node, attempts.get(node['id']), now, candidate_ids, settings)]
    outcomes = Counter(check_outcome(row) for _, row in completed)
    result = {'total': len(eligible), 'completed': len(completed), 'outcomes': dict(outcomes),
            'remaining': len(eligible) - len(completed),
            'failed': len(completed) - outcomes['ok'],
            'skipped': len(nodes) - len(eligible)}
    if include_issues:
        result['issues'] = [{'id': node['id'], 'name': node['name'], 'checked_at': row['checked_at'],
                             'reason': (row.get('diagnosis') or {}).get('message') or row.get('error') or '检测未通过'}
                            for node, row in completed if row['status'] != 'ok']
    return result


class Service:
    def __init__(self, directory, core, roots=None, start=True, detector=None, network=None):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.settings_path = self.directory / 'settings.json'
        self.settings = json.loads(json.dumps(DEFAULTS))
        self.settings['quality'] = normalize_plan({})
        if self.settings_path.exists():
            saved = json.loads(self.settings_path.read_text(encoding='utf-8'))
            self.settings['paused'] = saved.get('paused', False)
            self.settings['issues_read_at'] = saved.get('issues_read_at', 0)
            self.settings['quality'] = normalize_plan(saved.get('quality', {}))
            self.settings['recommendation'] = normalize_options(saved.get('recommendation'))
        self.subscriptions = Subscriptions(self.directory, roots)
        self.store = Store(self.directory / 'history.sqlite3')
        self.control = ClashControl(self.subscriptions)
        self.ai_failover = AIFailover(self.directory, self.control)
        self.switches = SwitchRecorder(self.ai_failover, self.store)
        self.ping0_bridge = Ping0Bridge(self.store)
        self.ping0_runner = Ping0Runner(self.ping0_bridge, lambda url: os.startfile(url))
        self.detector = detector or Detector(core, self.directory / 'runtime', clash_dns_for=self.control.dns_for)
        self.network = network or Network()
        self.lock = threading.RLock()
        self.queue = deque()
        self.latency_ids = set()
        self.active_kind = None
        self.refresh_queue = deque()
        self.batch_queue = deque()
        self.active_batch = None
        self.stop_event, self.wake = threading.Event(), threading.Event()
        self.active, self.updating = None, None
        self.active_started = None
        self.update_started = None
        self.next_check_at = 0
        self.message = ''
        self.cooldown_until = 0
        self.schedule_path = self.directory / 'schedule.json'
        if self.schedule_path.exists():
            schedule = json.loads(self.schedule_path.read_text(encoding='utf-8'))
            self.cooldown_until = schedule.get('cooldown_until', 0)
            if self.cooldown_until > time.time():
                self.message = schedule.get('message', '')
        self.quality = QualityMonitor(self)
        self.finished = 0
        self.other_issue_at = 0
        self.round_counts = {'ok': 0, 'failed': 0}
        self.new_round = True
        self.thread = None
        relink(self)
        self.sync_ai_routes()
        if start:
            self.thread = threading.Thread(target=self.run, name='scheduler', daemon=True)
            self.thread.start()

    def record_outcome(self, ok, *, other_task=False):
        with self.lock:
            if self.new_round:
                self.other_issue_at = 0
                self.round_counts = {'ok': 0, 'failed': 0}
                self.new_round = False
            self.round_counts['ok' if ok else 'failed'] += 1
            if other_task and not ok:
                self.other_issue_at = time.time()

    def log_task(self, message, profile_id=None, level='info'):
        if level == 'error' and self.updating:
            self.record_outcome(False, other_task=True)
        try:
            self.store.add_task_event(time.time(), profile_id, level, message)
        except sqlite3.Error:
            # Logging is supplemental to the existing scheduler and result store.
            pass

    def task_log(self):
        events, checks = self.store.recent_activity()
        profiles = {p['id']: p['name'] for p in self.subscriptions.public()}
        node_profiles = {n['id']: n['profile_id'] for n in self.subscriptions.nodes()}
        for node_id, record in checks:
            ok = record['status'] == 'ok'
            diagnosis = record.get('diagnosis') or {}
            connectivity = record.get('connectivity') or {}
            message = '检测完成' if ok else diagnosis.get('message') or '检测失败，详情见线路记录。'
            if ok and record.get('retried'):
                message = '重试成功'
            if not ok and not record.get('retried') and diagnosis.get('code') == 'connectivity_failed' and connectivity.get('status') == 'timeout':
                message = '连通测试超时，未查询 IP 风险。'
            elapsed = record.get('elapsed_seconds') or 0
            events.append({'at': timestamp(record['checked_at']) + elapsed,
                           'profile_id': node_profiles.get(node_id), 'level': 'info' if ok else 'error',
                           'line': record.get('node_name'), 'message': message, 'elapsed': elapsed})
        for event in events:
            profile_id = event.pop('profile_id')
            event['profile'] = profiles.get(profile_id, '已移除列表' if profile_id else None)
        return sorted(events, key=lambda event: event['at'], reverse=True)[:100]

    def save_settings(self, changes):
        with self.lock:
            values = dict(self.settings)
            if 'issues_read_at' in changes:
                seen = changes['issues_read_at']
                if type(seen) not in (int, float) or not 0 <= seen <= time.time():
                    raise PanelError('提醒时间无效，请重新打开检测记录。')
                values['issues_read_at'] = max(seen, values.get('issues_read_at', 0))
            if 'paused' in changes:
                if not isinstance(changes['paused'], bool):
                    raise PanelError('暂停设置无效。')
                values['paused'] = changes['paused']
            if 'quality' in changes:
                values['quality'] = normalize_plan(changes['quality'])
                self.quality.next_probe = 0
            if 'recommendation' in changes:
                values['recommendation'] = normalize_options(changes['recommendation'])
            tmp = self.settings_path.with_suffix('.tmp')
            tmp.write_text(json.dumps(values, ensure_ascii=False), encoding='utf-8')
            tmp.replace(self.settings_path)
            self.settings = values
        self.wake.set()

    def enqueue(self, profile_id, node_id=None, latency_only=False):
        nodes = self.subscriptions.nodes(profile_id)
        if node_id:
            nodes = [n for n in nodes if n['id'] == node_id]
        if not nodes:
            raise PanelError('线路不存在，请刷新列表。')
        with self.lock:
            existing = set(self.queue) | ({self.active['id']} if self.active else set())
            for node in nodes:
                if not node['unsupported'] and node['id'] not in existing:
                    self.queue.append(node['id'])
                    existing.add(node['id'])
                    if latency_only:
                        self.latency_ids.add(node['id'])
                elif not latency_only:
                    self.latency_ids.discard(node['id'])
        self.wake.set()

    def retry_issues(self, profile_id, selected):
        if not profile_id or not isinstance(selected, list) or not selected or not all(isinstance(key, str) for key in selected):
            raise PanelError('请选择要重试的异常线路。')
        selected = set(selected)
        nodes = [node for node in self.subscriptions.nodes(profile_id) if node['id'] in selected]
        with self.lock:
            _, attempts, _ = self.store.snapshot()
            queued = set(self.queue)
            now = time.time()
            count = 0
            for node in nodes:
                key = node['id']
                record = attempts.get(key)
                if (node['unsupported'] or not record or record['status'] == 'ok'
                        or is_due(node, record, now, set(), self.settings)):
                    continue
                if self.active and self.active['id'] == key and self.active_kind != 'latency':
                    continue
                if key not in queued:
                    self.queue.append(key)
                elif key not in self.latency_ids:
                    continue
                self.latency_ids.discard(key)
                count += 1
        if count:
            self.wake.set()
        return count

    def favorite(self, node_id, saved):
        if not isinstance(saved, bool):
            raise PanelError('收藏状态无效。')
        node = next((n for n in self.subscriptions.nodes() if n['id'] == node_id), None)
        if not node:
            if not saved:
                self.store.set_favorite({'id':node_id}, False)
                return
            raise PanelError('线路已不在列表中，请刷新。')
        profile = next(p for p in self.subscriptions.public() if p['id'] == node['profile_id'])
        self.store.set_favorite(node | {'profile_name':profile['name'],'client':profile.get('origin','其他来源')}, saved)

    def enqueue_batch(self, groups):
        """Resolve whole-list jobs after refresh; selected jobs never widen scope."""
        if not isinstance(groups, list) or not groups:
            raise PanelError('请选择要检测的列表或线路。')
        profiles = {p['id'] for p in self.subscriptions.public()}
        jobs = {}
        for group in groups:
            if not isinstance(group, dict) or group.get('profile_id') not in profiles:
                raise PanelError('列表不存在，请同步列表。')
            key, ids = group['profile_id'], group.get('node_ids')
            if ids is not None and (not isinstance(ids, list) or not ids or
                                    any(not isinstance(i, str) for i in ids)):
                raise PanelError('请选择要检测的线路。')
            if key in jobs:
                raise PanelError('检测列表重复。')
            jobs[key] = {'profile_id': key, 'node_ids': None if ids is None else set(ids), 'cancelled': False}
        with self.lock:
            pending = {j['profile_id'] for j in self.batch_queue}
            if self.active_batch:
                pending.add(self.active_batch['profile_id'])
            added = [job for key, job in jobs.items() if key not in pending]
            self.batch_queue.extend(added)
        for job in added:
            self.log_task('批量检测已排队，轮到后先同步列表。', job['profile_id'])
        self.wake.set()

    def clear_queue(self):
        with self.lock:
            self.queue.clear()
            self.latency_ids.clear()
            self.batch_queue.clear()
            if self.active_batch:
                self.active_batch['cancelled'] = True
        self.log_task('已清空排队任务。')

    def refresh_catalog(self, key):
        previous = self.subscriptions.nodes(key)
        self.subscriptions.refresh(key, UPDATE_HOURS)
        with self.lock, self.subscriptions.lock, self.quality.lock:
            self.quality.follow_refresh(previous, self.subscriptions.nodes(key))

    def prepare_batch(self, job):
        key = job['profile_id']
        with self.lock:
            self.updating, self.update_started, self.message = key, time.monotonic(), ''
        self.log_task('开始同步列表，完成后安排批量检测。', key)
        try:
            self.scan_profiles()
            profile = next((p for p in self.subscriptions.public() if p['id'] == key), None)
            if not profile:
                self.message = '列表已移除，本次未安排检测。'
                self.log_task(self.message, key, 'error')
                return
            self.refresh_catalog(key)
            profile = next((p for p in self.subscriptions.public() if p['id'] == key), None)
            if not profile or profile.get('error'):
                reason = (profile or {}).get('error') or '列表已移除。'
                self.message = f'列表更新失败，本次未安排检测。{reason}'
                self.log_task(self.message, key, 'error')
                return
            nodes = self.subscriptions.nodes(key)
            selected = [n for n in nodes if not n['unsupported'] and
                        (job['node_ids'] is None or n['id'] in job['node_ids'])]
            with self.lock:
                cancelled = job['cancelled']
                if not cancelled:
                    existing = set(self.queue)
                    for node in selected:
                        if node['id'] not in existing:
                            self.queue.append(node['id'])
                            existing.add(node['id'])
                        self.latency_ids.discard(node['id'])
            if cancelled:
                self.log_task('同步完成，批量检测已取消。', key)
            elif selected:
                self.log_task(f'同步完成，{len(selected)} 条线路等待检测。', key)
            else:
                self.message = '列表已同步，没有可检测的线路。'
                self.log_task(self.message, key)
        except Exception:
            self.log_task('同步异常，本次未安排检测。', key, 'error')
            raise
        finally:
            with self.lock:
                self.updating = self.update_started = self.active_batch = None

    def scan_profiles(self, directory=None):
        with self.control.selection_lock, self.lock, self.subscriptions.lock, self.quality.lock:
            self.subscriptions.scan(directory)
            relink(self)

    def sync_ai_routes(self):
        try:
            self.ai_failover.reconcile()
        except Exception:
            # Source removal is already persisted. Retry on the next scan,
            # without logging filenames, connection details or credentials.
            self.log_task('AI 主备同步未完成，将在下次检查时重试。', level='error')

    def remove_profile(self, profile_id):
        if not isinstance(profile_id, str) or not profile_id:
            raise PanelError('请选择要移除的列表。')
        with self.lock:
            removed = set(self.subscriptions.remove(profile_id))
            self.queue = deque(key for key in self.queue if key not in removed)
            self.latency_ids.difference_update(removed)
            self.refresh_queue = deque(key for key in self.refresh_queue if key != profile_id)
            self.batch_queue = deque(job for job in self.batch_queue if job['profile_id'] != profile_id)
            if self.active_batch and self.active_batch['profile_id'] == profile_id:
                self.active_batch['cancelled'] = True
        self.sync_ai_routes()
        self.wake.set()

    def refresh(self, profile_id):
        self.scan_profiles()
        with self.lock:
            if profile_id not in {p['id'] for p in self.subscriptions.public()}:
                raise PanelError('这个列表已在 Clash 中删除，请选择其他列表。')
            if profile_id not in self.refresh_queue:
                self.refresh_queue.append(profile_id)
        self.wake.set()

    def open_ping0(self, profile_id, node_id):
        if not all(isinstance(v, str) and v for v in (profile_id, node_id)):
            raise PanelError('请指定列表和线路。')
        node = next((n for n in self.subscriptions.nodes(profile_id) if n['id'] == node_id), None)
        if node is None:
            raise PanelError('线路已不在当前列表中，请刷新。')
        latest, _, _ = self.store.snapshot()
        record = latest.get(node_id) or {}
        if record.get('status') != 'ok' or record.get('fingerprint') != node['fingerprint']:
            raise PanelError('请先检测这条线路，再进行补充检测。')
        return self.ping0_runner.start(node_id, profile_id, record)

    def state(self, profile_id=None):
        profiles = self.subscriptions.public()
        if not profile_id or profile_id not in {p['id'] for p in profiles}:
            profile_id = next((p['id'] for p in profiles if p['enabled'] and p['current']), None) or next(
                (p['id'] for p in profiles if p['enabled']), profiles[0]['id'] if profiles else None)
        all_nodes = self.subscriptions.nodes()
        nodes = [n for n in all_nodes if n['profile_id'] == profile_id]
        favorites,latencies,alerts = self.store.extras()
        selected = {n['id'] for n in nodes} | set(favorites)
        latest, attempts, counts = self.store.snapshot()
        histories = self.store.histories(selected)
        quality = self.quality.cards([n for n in all_nodes if n['id'] in selected], favorites)
        public = []
        for node in all_nodes:
            if node['id'] not in selected:
                continue
            last = attempts.get(node['id'])
            changed = bool(last and last.get('fingerprint') != node['fingerprint'])
            success = latest.get(node['id'])
            if success and success.get('fingerprint') != node['fingerprint']:
                success = None
            histories[node['id']] = [r for r in histories[node['id']]
                                     if r.get('fingerprint') == node['fingerprint']]
            observed = next((r.get('observed_ip') or r.get('ip') for r in histories[node['id']]
                             if r.get('observed_ip') or r.get('status') == 'ok'), None)
            public.append({k: node[k] for k in ('id', 'name', 'type', 'unsupported','profile_id')} |
                          {'latest': None if changed else success, 'observed_ip': observed,
                           'last_attempt': None if changed else last, 'config_changed': changed,
                           'history_count': counts.get(node['id'], 0), 'favorite':node['id'] in favorites,
                           'latency':latencies.get(node['id']) if latencies.get(node['id'],{}).get('fingerprint') == node['fingerprint'] else None,
                           'quality':quality.get(node['id']), 'ip_alert':alerts.get(node['id'])})
            assessment = assess_node(public[-1])
            public[-1]['rating_state'] = assessment['state']
        by_id = {n['id']:n for n in public}
        favorite_nodes = [by_id.get(key,meta | {'missing':True,'favorite':True,'unsupported':'线路已移除','ip_alert':alerts.get(key)}) |
                          {'profile_name':next((p['name'] for p in profiles if p['id']==meta['profile_id']),meta['profile_name']),
                           'client':meta['client']} for key,meta in favorites.items()]
        public = [n for n in public if n['profile_id'] == profile_id]
        recommendations = rank_nodes(public, histories, options=self.settings['recommendation'])
        with self.lock:
            pending = (set(self.queue) - self.latency_ids) | ({self.active['id']} if self.active and self.active_kind != 'latency' else set())
            progress = detection_progress(nodes, attempts, time.time(),
                                          {row['id'] for row in recommendations['items']}, self.settings, pending)
            # Each summary belongs to its own source, independent of the viewed list.
            summaries = []
            queued = set(self.queue)
            batch_waiting = [j['profile_id'] for j in self.batch_queue]
            batches = list(batch_waiting)
            if self.active_batch:
                batches.append(self.active_batch['profile_id'])
            for profile in profiles:
                members = [n for n in all_nodes if n['profile_id'] == profile['id']]
                coverage = detection_progress(members, attempts, time.time(), set(), self.settings, pending, include_issues=True)
                records = [attempts[n['id']] for n in members if n['id'] in attempts
                           and attempts[n['id']].get('fingerprint') == n['fingerprint']]
                summaries.append({'profile_id': profile['id'], 'name': profile['name'],
                                  'enabled': profile['enabled'], **coverage,
                                  'active': bool(self.active and self.active['profile_id'] == profile['id']),
                                  'queued': sum(n['id'] in queued for n in members),
                                  'syncing': self.updating == profile['id'],
                                  'sync_queued': profile['id'] in batch_waiting or profile['id'] in self.refresh_queue,
                                  'checked_at': max((r['checked_at'] for r in records), default=None)})
            return {'version': VERSION, 'profiles': profiles, 'profile_id': profile_id, 'nodes': public,
                    'settings': dict(self.settings), 'recommendations': recommendations,
                    'favorites':favorite_nodes,
                    'ping0_jobs': self.ping0_bridge.recent(profile_id, favorites),
                    'activity': {'issue_at': max((timestamp(issue['checked_at']) for row in summaries for issue in row['issues']),
                                                  default=0),
                                 'other_issue_at': self.other_issue_at,
                                 'active_id': self.active['id'] if self.active else None,
                                 'active_name': self.active['name'] if self.active else None,
                                 'active_kind': self.active_kind,
                                 'active_profile_id': self.active['profile_id'] if self.active else None,
                                 'elapsed_seconds': round(time.monotonic() - self.active_started, 1)
                                 if self.active_started is not None else 0,
                                 'progress': progress, 'lists': summaries,
                                 'wait_seconds': max(0, self.next_check_at - time.time()),
                                 'queued': list(self.queue), 'updating': self.updating,
                                 'batch_profiles': batches,
                                 'sync_elapsed_seconds': round(time.monotonic() - self.update_started, 1)
                                 if self.update_started is not None else 0,
                                 'stage': self.detector.progress, 'finished': self.finished, 'round_counts': dict(self.round_counts),
                                 'message': self.message, 'cooldown_until': self.cooldown_until,
                                 'interface': self.network.value}}

    def step(self):
        now = time.time()
        with self.lock:
            manual = self.queue.popleft() if self.queue else None
            latency_only = manual in self.latency_ids
            batch = self.batch_queue.popleft() if self.batch_queue and not manual else None
            self.active_batch = batch
            refresh = self.refresh_queue.popleft() if self.refresh_queue and not manual and not batch else None
            paused = self.settings['paused']
        if batch:
            self.prepare_batch(batch)
            return True
        profiles = self.subscriptions.public()
        if not manual and not refresh and not paused:
            refresh = next((p['id'] for p in profiles if p['enabled'] and p['mode'] != 'file'
                            and p['next_update'] <= now), None)
        if refresh:
            with self.lock:
                self.updating, self.update_started = refresh, time.monotonic()
            self.log_task('开始同步列表。', refresh)
            try:
                self.refresh_catalog(refresh)
                profile = next((p for p in self.subscriptions.public() if p['id'] == refresh), None)
                if not profile or profile.get('error'):
                    self.log_task((profile or {}).get('error') or '列表已移除。', refresh, 'error')
                else:
                    self.log_task(f"同步完成，列表有 {profile['node_count']} 条线路。", refresh)
            except Exception:
                self.log_task('列表同步异常。', refresh, 'error')
                raise
            finally:
                with self.lock:
                    self.updating = self.update_started = None
            return True
        if now < self.cooldown_until and not latency_only:
            if manual:
                with self.lock:
                    self.queue.appendleft(manual)
            return False
        if self.cooldown_until and not latency_only:
            self.cooldown_until, self.message = 0, ''
        all_nodes = self.subscriptions.nodes(enabled_only=not bool(manual))
        node = next((n for n in all_nodes if n['id'] == manual), None) if manual else None
        if node is None and not manual and not paused:
            _, attempts, _ = self.store.snapshot()
            # Avoid ranking every list on every worker wake when no risk check is due.
            candidates = set()
            due = [n for n in all_nodes if is_due(n, attempts.get(n['id']), now, candidates, self.settings)]
            if due:
                for profile in profiles:
                    if profile['enabled']:
                        candidates.update(i['id'] for i in self.state(profile['id'])['recommendations']['items'])
            due.sort(key=lambda n: (n['id'] not in candidates, timestamp(attempts.get(n['id'], {}).get('checked_at'))))
            node = due[0] if due else None
        if node is None:
            with self.lock:
                self.new_round = True
            return False
        with self.lock:
            self.active, self.message = node, ''
            self.active_kind = 'latency' if latency_only else 'full'
            self.latency_ids.discard(manual)
            self.active_started = time.monotonic()
            self.detector.progress = {'node_id': node['id'], 'stage': 'network'}
        try:
            try:
                self.detector.interface = self.network.interface()
                self.detector.interface_index = (self.network.value or {}).get('index')
            except PanelError as error:
                self.message, self.cooldown_until = str(error), time.time() + 60
                self.log_task(f'{self.message} 60 秒后重试。', node['profile_id'], 'warning')
                if manual:
                    with self.lock:
                        self.queue.appendleft(manual)
                        if latency_only:
                            self.latency_ids.add(manual)
                return False
            record = self.detector.check(node, latency_only=True) if latency_only else self.detector.check(node)
            record['fingerprint'] = node['fingerprint']
            if latency_only:
                self.store.add_latency(node, record)
                self.log_task('延迟复测完成。' if record['status'] == 'ok' else '延迟复测失败，详情见线路记录。',
                              node['profile_id'], 'info' if record['status'] == 'ok' else 'error')
            else:
                self.store.add(node, record)
                self.finished += 1
            self.record_outcome(record['status'] == 'ok', other_task=latency_only)
            try:
                self.quality.reuse(node, record)
            except sqlite3.Error:
                self.quality.error = '本次监控记录未能保存。'
            if record.get('service_blocked'):
                self.cooldown_until = time.time() + 1800
                self.message = 'IPPure 暂时限制查询，30 分钟后自动重试。' if record.get('block_kind') == 'rate_limit' else 'IPPure 暂未允许查询，30 分钟后重试；连通结果已保存。'
                self.log_task(self.message, node['profile_id'], 'warning')
                self.schedule_path.write_text(json.dumps({'cooldown_until': self.cooldown_until,
                                                         'message': self.message}, ensure_ascii=False), encoding='utf-8')
        finally:
            with self.lock:
                self.active = self.active_started = None
                self.active_kind = None
                self.detector.progress = None
        return True

    def run(self):
        # The detector can block for an entire batch. Observe local choices separately.
        threading.Thread(target=self.switches.run, args=(self.stop_event,),
                         name='ai-switches', daemon=True).start()
        scan_at = time.time() + 60
        while not self.stop_event.is_set():
            try:
                if time.time() >= scan_at:
                    self.scan_profiles()
                    self.sync_ai_routes()
                    scan_at = time.time() + 60
                # A single worker keeps the isolated detector and interface exclusive.
                worked = False
                if not self.queue and not self.batch_queue and self.quality.pending:
                    worked = self.quality.step()
                if not worked:
                    worked = self.step()
                    if not self.stop_event.is_set() and not self.queue and not self.batch_queue:
                        worked = self.quality.step() or worked
            except Exception:
                # Never expose URLs or credentials through exception text.
                self.message = '本轮任务未完成，已保存的结果不受影响；稍后重试。'
                self.log_task(self.message, level='error')
                self.cooldown_until = time.time() + 60
                worked = False
            # Risk requests pace themselves; preparation, failed connections and
            # latency-only checks do not need a blanket post-task sleep.
            wait = 0 if worked else 5
            if not worked and self.quality.plan['enabled']:
                wait = min(wait, max(0.25, self.quality.next_probe - time.time())) if self.quality.next_probe > time.time() else wait
            self.next_check_at = time.time() + wait
            self.wake.wait(wait)
            self.wake.clear()
            self.next_check_at = 0

    def close(self):
        self.stop_event.set()
        self.wake.set()
