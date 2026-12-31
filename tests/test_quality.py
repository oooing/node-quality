"""Quality measurements must never change selectors or overwrite the risk result."""
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from catalog import PanelError
from quality import DEFAULT_PLAN, DAY, REQUEST_BYTES, normalize_plan, interval, summarize, sample_result
from quality import subscription_ranking
from quality_probe import heartbeat, measurements
from recommendations import combined_score, rank_nodes
from service import Service
from test_review_policy import node, success
from test_service import FakeNetwork, proxy


class SubscriptionRankingTests(unittest.TestCase):
    def test_independent_node_scores_different_ranks_and_coverage(self):
        def line(profile, quality, purity, overall, *, review=False, monitored=True):
            return {
                'profile_id': profile, 'minutes': 30 if monitored else None,
                'stats': {'score': quality, 'rate': 95, 'first': 80},
                'rating': {'purity': purity, 'overall': overall, 'review': review},
            }

        rows = [
            line('a', 96, 0, 32),
            line('a', 90, 90, None, review=True),  # recently down
            line('a', None, 30, None),  # enough for purity only
            line('b', 78, 99, 92, review=True),
            line('b', 60, 90, 80),
            line('c', 24, 100, 74),
            line('c', 0, None, None),
            line('d', 100, 100, 100, monitored=False),
        ]
        result = subscription_ranking({name: name for name in 'abcd'}, rows)
        self.assertEqual([row['name'] for row in result], list('abcd'))
        a, b, c, d = (row['metrics'] for row in result)
        self.assertEqual((a['quality']['scored'], a['purity']['scored']), (2, 3))
        self.assertEqual([a[k]['score'] for k in ('quality', 'purity', 'overall')], [93, 40, 54.8])
        self.assertEqual([a[k]['rank'] for k in ('quality', 'purity', 'overall')], [1, 3, 3])
        self.assertEqual((a['purity']['review'], a['overall']['review']), (1, 1))
        self.assertEqual((b['overall']['rank'], b['overall']['score'], b['overall']['high']), (1, 81.7, 2))
        self.assertEqual((b['purity']['rank'], b['purity']['score'], b['overall']['review']), (2, 94.5, 1))
        self.assertEqual((c['purity']['rank'], c['overall']['rank'], c['quality']['score']), (1, 2, 12))
        self.assertTrue(all(v['score'] is None and v['rank'] is None for v in d.values()))

    def test_connectivity_changes_overall_rank_without_changing_components(self):
        self.assertEqual(combined_score(100, 70, 70), 63)
        self.assertEqual(combined_score(80, 95, 100), 85)
        self.assertEqual(combined_score(39, 64, 96.2), 45.5)
        self.assertIsNone(combined_score(100, 70, None))
        rows = [
            {'profile_id': k, 'minutes': 10, 'stats': {'score': q, 'rate': rate, 'first': 50},
             'rating': {'purity': p, 'overall': combined_score(p, q, rate)}}
            for k, p, q, rate in [('a', 100, 70, 70), ('b', 80, 95, 100)]
        ]
        result = {r['profile_id']: r['metrics'] for r in subscription_ranking({'a':'A', 'b':'B'}, rows)}
        self.assertEqual(result['a']['overall']['score'], 63)
        self.assertEqual(result['b']['overall']['score'], 85)
        self.assertEqual([result['a'][k]['rank'] for k in ('quality', 'purity', 'overall')], [2, 1, 2])

    def test_overall_uses_rounded_columns_even_when_all_nodes_are_down(self):
        rows = [
            {'profile_id': 'a', 'minutes': 30, 'stats': {'score': quality, 'rate': 100, 'first': 0, 'last': {'status': 'down'}},
             'rating': {'purity': purity, 'overall': None}}
            for quality, purity in [(50, 40), (50, 40), (51, 41)]
        ]

        def scores():
            return subscription_ranking({'a': 'A'}, rows)[0]['metrics']

        # The unrounded column means would give 43.7.
        result = scores()
        self.assertEqual([result[k]['score'] for k in ('quality', 'purity', 'overall')], [50.3, 40.3, 43.6])
        self.assertEqual(result['overall']['rank'], 1)
        rows[0]['stats']['rate'] = 82.6
        self.assertEqual(scores()['overall']['score'], 41.1)
        for row in rows:
            row['stats']['rate'] = 0
        self.assertEqual(scores()['overall']['score'], 0)
        rows[0]['rating'] = rows[1]['rating'] = None
        self.assertEqual(scores()['overall']['score'], 0)
        self.assertIsNone(scores()['overall']['rank'])
        rows[2]['rating'] = None
        self.assertIsNone(scores()['overall']['score'])

    def test_equal_weights_distinct_sources_missing_results_and_zeros(self):
        profiles = {'a': '同名订阅', 'b': '同名订阅', 'c': '空订阅'}
        rows = [
            {'profile_id': 'a', 'minutes': 5, 'stats': {'score': 100, 'samples': 300, 'rate': 100, 'first': 98}},
            {'profile_id': 'a', 'minutes': 60, 'stats': {'score': 0, 'samples': 6, 'rate': 0, 'first': 0}},
            {'profile_id': 'a', 'minutes': 10, 'stats': {'score': None}},
            {'profile_id': 'a', 'minutes': None, 'stats': {'score': 99}},
            {'profile_id': 'b', 'minutes': 30, 'stats': {'score': 80, 'rate': 98, 'first': 95}},
            {'profile_id': 'deleted', 'minutes': 10, 'stats': {'score': 100}},
        ]
        b, a, c = subscription_ranking(profiles, rows)
        self.assertEqual((b['profile_id'], b['rank'], b['high']), ('b', 1, 1))
        self.assertEqual((a['rank'], a['score'], a['points']), (2, 50, 100))
        self.assertEqual((a['rate'], a['first'], a['high']), (50, 49, 1))
        self.assertEqual((a['nodes'], a['monitored'], a['scored']), (4, 3, 2))
        self.assertIsNone(c['rank'])
        self.assertIsNone(c['score'])
        self.assertEqual(subscription_ranking({}, []), [])

    def test_ties_and_insufficient_coverage_never_beat_representative_scores(self):
        groups = {'a': [60, 61, 61], 'b': [61, 61, 60], 'c': [0], 'd': [100, None, None], 'e': [None]}
        rows = [{'profile_id': key, 'minutes': 30,
                 'stats': None if score is None else {'score': score, 'rate': score, 'first': score}}
                for key, scores in groups.items() for score in scores]
        result = subscription_ranking({key: key for key in groups}, rows)
        self.assertEqual([r['score'] for r in result], [60.7, 60.7, 0, 100, None])
        self.assertEqual([r['rank'] for r in result], [1, 1, 3, None, None])


class TrendTests(unittest.TestCase):
    def test_failure_and_recovery_times_include_followups_without_rescoring(self):
        now = 2_000_000_000 + 8 * 3600  # 19:33 UTC+8, in the last slot of the day
        samples = [
            {'at': now - 2100, 'regular': True, 'status': 'down', 'note': 'timeout'},
            {'at': now - 1500, 'regular': False, 'status': 'down', 'note': 'timeout'},
            {'at': now - 450, 'regular': False, 'status': 'down', 'note': 'timeout'},
            {'at': now - 20, 'regular': True, 'status': 'up', 'first': False},
        ]
        for days, bins in [(1,24), (7,28), (30,30)]:
            stats = summarize(samples, days, now)
            self.assertEqual(stats['trend'], [0]*(bins-1)+[4])
            self.assertEqual(stats['trend_counts'][-1], [0,1,3,0])
            event = stats['trend_events'][bins-1][0]
            self.assertEqual(event['times'], [now-2100, now-1500, now-450])
            self.assertEqual(event['recovered'], now-20)
            self.assertEqual((stats['samples'],stats['rate'],stats['outages']), (2,50,1))

    def test_cross_bin_recovery_gaps_and_independent_failures(self):
        now = 2_000_000_000
        samples = [
            {'at': now-offset, 'regular': True, 'status': status, 'first': True, 'note': ''}
            for offset,status in [(4*3600,'down'), (3700,'down'), (3600,'down'), (3300,'up'),
                                  (2900,'down'), (2800,'unknown'), (2700,'down')]
        ]
        stats = summarize(samples, 1, now)
        self.assertEqual(stats['trend'][-4:], [3,0,4,4])
        self.assertEqual(stats['trend_events'][22][0]['recovered'], now-3300)
        last = stats['trend_events'][23]
        self.assertEqual([event['consecutive'] for event in last], [True,False,False])
        self.assertNotIn('recovered', last[-1])
        self.assertEqual(stats['trend_counts'][-1], [1,0,3,1])


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.detector = Mock(progress=None)
        self.service = Service(Path(self.directory.name), Path('unused'), roots=[], start=False,
                               network=FakeNetwork(), detector=self.detector)
        self.monitor = self.service.quality
        self.profile = self.service.subscriptions.add('List', text=yaml.safe_dump({'proxies':[proxy()]}))
        self.node = self.service.subscriptions.nodes(self.profile)[0]
        self.key = self.node['id']
        self.detector.check.return_value = {
            'connectivity': {'status':'ok', 'delay_ms':42},
            'quality': {'ip':'1.2.3.4','ip_attempt':True}, 'quality_requests':1
        }

    def plan(self, **values):
        self.service.save_settings({'quality':dict(DEFAULT_PLAN, enabled=True) | values})

    def test_monitor_combines_only_matching_ratings_with_connected_samples(self):
        self.plan()
        def rating():
            return self.monitor.overview(1)['rows'][0]['rating']

        def subscription():
            return self.monitor.overview(1)['subscriptions'][0]['metrics']

        self.assertIsNone(rating())
        record = dict(success(score=12), fingerprint=self.node['fingerprint'])
        self.service.store.add(self.node, record)
        self.assertEqual(rating()['purity'], 88)
        self.assertEqual(subscription()['purity']['score'], 88)
        self.assertIsNone(subscription()['quality']['score'])
        self.assertIsNone(subscription()['overall']['score'])
        self.assertIsNone(rating()['overall'])
        now = time.time()
        for i in range(7):
            self.monitor.save(self.node, {'status':'up', 'first':True, 'ms':50, 'note':''},
                              now - (7-i)*600, 5)
        self.assertEqual(rating()['overall'], 92)
        self.assertEqual(subscription()['overall']['score'], 92)
        self.monitor.save(self.node, {'status':'down', 'note':'timeout'}, now, 5)
        self.assertIsNone(rating()['overall'])
        metrics = subscription()
        self.assertEqual(metrics['overall']['score'], round((metrics['quality']['score'] + 2 * 88) / 3 * 0.875, 1))
        self.assertEqual(rating()['purity'], 88)
        changed = dict(success(hours=.5), fingerprint=self.node['fingerprint'], status='error',
                       observed_ip='203.0.113.99', connectivity={'status':'ok'})
        self.service.store.add(self.node, changed)
        self.assertIsNone(rating())
        self.assertIsNone(subscription()['purity']['score'])
        self.service.store.add(self.node, dict(changed, checked_at=success(hours=.1)['checked_at'],
                                               observed_ip=None, connectivity={'status':'timeout'}))
        self.assertIsNone(rating())

    def test_connected_node_and_subscription_use_final_rate_once(self):
        self.plan()
        self.service.store.add(self.node, dict(success(score=12), fingerprint=self.node['fingerprint']))
        now = time.time()
        for i in range(10):
            self.monitor.save(self.node, {'status': 'down' if i == 3 else 'up',
                              'first': i != 4, 'ms': 50, 'note': ''}, now - (10-i)*600, 5)
        data = self.monitor.overview(1)
        row, sub = data['rows'][0], data['subscriptions'][0]
        stats = row['stats']
        self.assertEqual((stats['rate'], stats['first']), (90, 80))
        expected = round((88 * 2 + stats['score']) / 3 * 0.90, 1)
        self.assertEqual(row['rating']['overall'], expected)
        self.assertEqual(sub['metrics']['overall']['score'], expected)
        self.assertEqual(sub['metrics']['purity']['score'], 88)
        self.assertEqual(sub['metrics']['quality']['score'], stats['score'])

    def test_week_uses_six_previous_dates_and_today_for_chart_and_totals(self):
        from datetime import datetime
        from quality import ZONE
        midnight = datetime(2026, 1, 2, tzinfo=ZONE).timestamp()
        start = midnight - 6 * DAY
        now = midnight + 6 * 3600
        for at in (start - 600, start, midnight - 600, midnight, now):
            self.monitor.save(self.node, {'status':'up', 'first':True, 'note':''}, at, 5)
        week = self.monitor.summary(self.node, 7, now, detail=True)
        self.assertEqual(week['trend_end'], midnight + DAY)
        self.assertEqual(week['samples'], 4)
        self.assertEqual(week['start'], start)
        self.assertEqual(week['trend'], [1] + [0]*22 + [1,1,1,0,0])
        tomorrow = self.monitor.summary(self.node, 7, midnight + DAY)
        self.assertEqual(tomorrow['samples'], 3)
        self.assertEqual(tomorrow['trend'][-4:], [0]*4)

    def test_cancelled_overview_stops_between_routes_and_never_returns_partial_rankings(self):
        self.service.subscriptions.add('Second', text=yaml.safe_dump({'proxies': [proxy('Tokyo')]}))
        cancelled = Mock(side_effect=[False, True])
        with patch.object(self.monitor, 'summary', wraps=self.monitor.summary) as summarize_route:
            self.assertIsNone(self.monitor.overview(30, cancelled=cancelled))
            self.assertEqual(summarize_route.call_count, 1)
        self.assertEqual(len(self.monitor.overview(30)['rows']), 2)

    def test_calendar_cache_rolls_over_at_midnight_and_refreshes_changed_rows(self):
        midnight = 21000 * DAY - 8 * 3600
        now = midnight + 12 * 3600
        sample = {'status': 'up', 'first': True, 'note': ''}
        for at in (midnight - 29 * DAY, midnight - 6 * DAY, now - DAY + 30, now):
            self.monitor.save(self.node, sample, at, 5)

        with patch('quality.summarize', wraps=summarize) as calculate:
            for days in (7, 30, 1):
                self.monitor.summary(self.node, days, now)
            self.assertEqual(calculate.call_count, 3)
            for days in (7, 30):
                self.monitor.summary(self.node, days, now + 60)
            self.assertEqual(calculate.call_count, 3)
            self.assertEqual(self.monitor.summary(self.node, 1, now + 60)['samples'], 1)
            self.assertEqual(calculate.call_count, 4)

        self.monitor.save(self.node, sample, now + 600, 5)
        for days, count in ((7, 4), (30, 5)):
            self.assertEqual(self.monitor.summary(self.node, days, now + 600)['samples'], count)
            self.assertEqual(self.monitor.summary(self.node, days, midnight + DAY)['samples'], count - 1)

    def test_long_windows_keep_whole_days_and_count_only_scheduled_results(self):
        midnight = 21000 * DAY - 8 * 3600
        now = midnight + 21 * 3600
        valid = {'status': 'up', 'first': True, 'note': ''}
        for offset in (366, 364, 352, 351, 179, 89, 30, 1, 0):
            self.monitor.save(self.node, valid, midnight - offset * DAY, 5)
        self.monitor.save(self.node, dict(valid, status='down'), now, 5)
        self.monitor.cleanup(now)
        with patch('quality.time.time', return_value=now):
            for days, count in [(7, 2), (30, 2), (90, 4), (180, 5), (365, 8)]:
                stats = self.monitor.overview(days)['rows'][0]['stats']
                self.assertEqual(stats['monitored_days'], count)
                self.assertEqual(stats['samples'], count + 1)
                self.assertEqual(stats['peak_days'], 1)
                self.assertEqual(stats['earliest_valid'], midnight - 364 * DAY)
            self.assertEqual(len(stats['trend']), 30)
            self.assertEqual([c[0] for c in stats['trend_counts'][:2]], [2, 1])
            self.assertEqual(stats['trend'][-1], 3)
            with self.monitor.store.connect() as db:
                self.assertEqual(db.execute('SELECT count(*) FROM quality_samples').fetchone()[0], 9)
            with self.assertRaises(PanelError):
                self.monitor.overview(366)

    def test_coverage_excludes_unknown_and_followups_across_midnight(self):
        midnight = 21000 * DAY - 8 * 3600
        now = midnight + 300
        regular = dict(regular=True, status='up', first=True, note='')
        samples = [dict(regular, at=midnight - 2 * DAY, status='unknown'),
                   dict(regular, at=midnight - DAY, regular=False),
                   dict(regular, at=midnight - 1), dict(regular, at=midnight),
                   dict(regular, at=now)]
        stats = summarize(samples, 365, now)
        self.assertEqual((stats['monitored_days'], stats['samples'], stats['peak_days']), (2, 3, 0))
        self.assertEqual(summarize(samples[-3:], 1, now)['monitored_hours'], 1)
        self.assertEqual(summarize([], 90, now)['monitored_days'], 0)

    def test_period_rollup_and_score_explanation(self):
        self.plan()
        now = time.time()
        for days, status, ms in [(10, 'down', None), (2, 'up', 1400), (0, 'up', 50)]:
            for index in range(7):
                sample = {'status':status, 'note':'', 'ms':ms, 'first':index != 0 and status=='up'}
                self.monitor.save(self.node, sample, now - days*DAY - (7-index)*600, 5)
        short, week, month = [self.monitor.overview(d)['rows'][0]['stats'] for d in (1,7,30)]
        self.assertEqual([s['samples'] for s in (short,week,month)], [7,14,21])
        self.assertEqual(short['score'], 96)
        self.assertEqual(short['first_passed'], 6)
        self.assertEqual(short['breakdown']['weight'], 80)
        self.assertNotIn('ip', short['breakdown']['parts'])
        self.assertLess(month['score'], week['score'])
        self.assertLess(week['score'], short['score'])
        self.assertEqual(week['passed'], 14)
        self.assertEqual(week['breakdown']['parts']['jitter'], (0,20))
        self.assertEqual(month['breakdown']['cap'], 67)

    def test_retry_credit_keeps_final_connectivity_and_excludes_extra_probes(self):
        now = time.time()
        samples = [dict(at=now-(10-i)*600, status='up', regular=True, first=True,
                        ms=100, ip='203.0.113.1', note='') for i in range(10)]
        direct = summarize(samples, 1, now)
        samples[-1]['first'] = False
        samples.append(dict(samples[-1], at=now, regular=False))
        retry = summarize(samples, 1, now)
        self.assertEqual((retry['samples'], retry['first_passed'], retry['retry_passed']), (10,9,1))
        self.assertEqual((direct['rate'],retry['rate'],retry['first']), (100,100,90))
        self.assertEqual(retry['breakdown']['parts']['availability'], (38,40))
        self.assertEqual((direct['score'],retry['score']), (100,98))
        samples[-2]['status'] = 'down'
        failed = summarize(samples, 1, now)
        self.assertEqual(failed['breakdown']['parts']['availability'], (36,40))
        self.assertLess(failed['score'], retry['score'])

    def test_overlapping_sources_and_exclusions(self):
        plan = normalize_plan({'all':False, 'profiles':[self.profile]})
        self.assertEqual(interval(plan,self.node,set()),60)
        self.assertEqual(interval(plan,self.node,{self.key}),10)
        plan['nodes'] = [self.key]
        self.assertEqual(interval(plan,self.node,{self.key}),5)
        plan['exclude'] = [self.key]
        self.assertIsNone(interval(plan,self.node,{self.key}))
        for bad in [{'minutes':4}, {'ip_hours':0}, {'daily_mb':True}, {'profiles':'abc'}, {'enabled':'off'}]:
            with self.assertRaises(PanelError):
                normalize_plan(bad)

    def test_speed_median_missing_failures_and_ceiling(self):
        now = time.time()
        samples = [dict(at=now-(10-i)*600, status='up', regular=True, first=True,
                        ms=100, note='') for i in range(10)]
        samples[0]['speed_attempt'] = True
        self.assertEqual(summarize(samples,1,now)['score'], 100)
        for i, value in enumerate([1, 3, 99], 1):
            samples[i]['mbps'] = value
        stats = summarize(samples,1,now)
        self.assertEqual((stats['speed_count'],stats['speed_median'],stats['score']), (3,3,93))
        samples[2]['mbps'] = 40
        self.assertEqual(summarize(samples,1,now)['breakdown']['speed_score'], 100)
        for s in samples[4:]:
            s['status'] = 'down'
        self.assertLessEqual(summarize(samples,1,now)['score'],40)

    def test_speed_rotation_budget_and_restart(self):
        self.plan(nodes=[self.key], auto_speed=True)
        now = time.time()
        due = self.monitor.speed_due
        args = (self.monitor.plan,self.node,[self.node],set())
        self.assertTrue(due(*args, now))
        self.assertFalse(due(dict(self.monitor.plan,nodes=[]),*args[1:],now))
        self.monitor.auto_attempts = [now-1000]
        self.assertFalse(due(*args,now))
        self.monitor.auto_attempts = [now-2000]
        self.assertTrue(due(*args,now))
        for i in range(10):
            self.monitor.save(self.node, dict(status='up',note='',auto_speed=True),
                              now-(10-i)*2500,10)
        reopened = Service(Path(self.directory.name), Path('unused'), roots=[], start=False)
        self.assertFalse(reopened.quality.speed_due(*args,now))
        self.assertTrue(reopened.quality.speed_due(*args,now+DAY))

    @patch('quality_probe.requests.Session')
    @patch('quality_probe.download')
    def test_busy_or_selected_skips_speed_without_affecting_probe(self, download, sessions):
        guard = Mock(return_value=False)
        self.assertEqual(measurements(12345,dict(speed=True,ip=False,allow_speed=guard)),{})
        guard.assert_called_once()
        download.assert_not_called()

    @patch('clash_control.time.sleep')
    @patch('clash_control._effective_config')
    def test_guard_is_read_only_and_skips_selected_alias_busy_or_unknown(self, config, sleep):
        self.service.subscriptions.items[self.profile]['source_root'] = 'test-root'
        config.return_value = {'proxies':[]}
        state = {'downloadTotal':100,'uploadTotal':0,'connections':[]}
        group = {'proxies':{'Selection':{'now':'elsewhere'}}}
        control = self.service.control
        client = Mock()
        control.controller_factory = Mock(return_value=client)
        def allowed(after=state):
            client.request.side_effect = [state,after,group]
            return control.speed_safe(self.node)
        self.assertTrue(allowed())
        self.assertFalse(allowed(dict(state,downloadTotal=10000000)))
        self.assertFalse(allowed(dict(state,connections=[{'chains':[self.node['name']]}])))
        group['proxies']['Selection']['now'] = self.node['name']
        self.assertFalse(allowed())
        group['proxies']['Selection']['now'] = 'alias'
        config.return_value['proxies'] = [dict(self.node['config'], name='alias')]
        self.assertFalse(allowed())
        from ai_routes import alias, routes_file
        with tempfile.TemporaryDirectory() as directory:
            self.service.subscriptions.items[self.profile]['source_root'] = directory
            renamed = dict(self.node, name='另一个订阅的同一线路', profile_name='测试')
            provider = Path(directory) / 'yunjian-ai-global.yaml'
            provider.write_bytes(routes_file([renamed]))
            config.return_value['proxies'] = []
            group['proxies']['云鉴主备'] = {'now':alias(renamed), 'all':[alias(renamed)]}
            self.assertFalse(allowed())
            del group['proxies']['云鉴主备']
        config.side_effect = PanelError('not connected')
        self.assertFalse(allowed())
        self.assertTrue(all(c.args[0]=='GET' for c in client.request.call_args_list))

    def test_pause_reuse_budget_and_persistence(self):
        self.assertFalse(self.monitor.step())
        self.plan()
        with patch.object(self.service.control,'select',side_effect=AssertionError('switch')):
            self.assertTrue(self.monitor.step())
        options = self.detector.check.call_args.kwargs
        self.assertTrue(options['latency_only'] and options['quality']['ip'])
        self.assertFalse(options['quality']['speed'])
        self.assertIsNone(self.service.state()['nodes'][0]['latest'])
        self.assertEqual(self.monitor.usage(time.time()),2*REQUEST_BYTES)
        other = Service(Path(self.directory.name), Path('unused'), roots=[], start=False)
        self.assertEqual(other.quality.overview(7)['rows'][0]['stats']['ip'],'1.2.3.4')
        self.assertFalse(other.quality.step())
        self.assertIsNone(other.quality.summary(dict(self.node,fingerprint='rotated'),7,time.time()))
        self.plan(enabled=False)
        self.monitor.enqueue(self.key, True)
        self.assertTrue(self.monitor.step())
        self.assertTrue(self.detector.check.call_args.kwargs['quality']['speed'])
        self.assertEqual(self.monitor.overview(7)['rows'][0]['stats']['samples'], 1)
        self.plan(daily_mb=1)
        with self.assertRaises(PanelError):
            self.monitor.enqueue(self.key, True)

    def test_outage_recovery_excludes_local_failures_and_rechecks(self):
        now = time.time()
        self.plan()
        for i in range(7):
            self.monitor.save(self.node,{'status':'up','ms':40+i,'note':'','first':i>0,
                                         'ip':'1.1.1.1' if i<5 else '1.1.1.2'},now-9000+600*i,10)
        self.monitor.save(self.node,{'status':'down','note':'超时'},now-1200,10)
        self.assertEqual(self.monitor.timer(self.node)['retry'], now-1080)
        self.monitor.save(self.node,{'status':'up','ms':1200,'note':'','first':True},now-1070,10)
        self.monitor.save(self.node,{'status':'unknown','note':'本机断网'},now-30,10)
        stats = self.monitor.overview(7,self.key)['rows'][0]['stats']
        self.assertEqual((stats['samples'],stats['observations'],stats['rate'],stats['first']),(8,10,87.5,75))
        self.assertEqual((stats['mean'],stats['jitter'],stats['changes']),(43,2,1))
        self.assertEqual(stats['last_outage']['end'],now-1070)
        self.assertTrue(stats['events'][0]['recovered'])
        self.assertIsNotNone(stats['score'])
        self.assertEqual(sample_result({'diagnosis':{'category':'local'},'connectivity':{'status':'error'}})['status'],'unknown')
        self.assertEqual(sample_result({'connectivity':{'status':'ok'},'retried':True})['first'],False)
        self.assertIsNone(summarize([],1,now)['rate'])
        self.monitor.cleanup(now+31*DAY)
        self.assertEqual(self.monitor.overview(365,self.key)['rows'][0]['stats']['observations'],10)
        self.monitor.cleanup(now+366*DAY)
        self.assertEqual(self.monitor.overview(7,self.key)['rows'][0]['stats']['observations'],0)

    def test_backoff_recovery_and_daily_sampling(self):
        self.plan(nodes=[self.key],auto_speed=True,focus_minutes=60)
        now = time.time()
        for gap in [120,300,900,1800]:
            self.monitor.save(self.node,{'status':'down','note':'timeout'},now,60)
            self.assertEqual(self.monitor.timer(self.node)['retry'],now+gap)
            now+=gap
        self.monitor.save(self.node,{'status':'up','note':'recovered'},now,60)
        self.assertEqual(self.monitor.timer(self.node)['retry'],now+300)
        self.monitor.save(self.node,{'status':'up','note':''},now+300,60)
        self.assertNotIn('retry',self.monitor.timer(self.node))
        with patch('quality.time.time',return_value=now+3601):
            self.detector.check.return_value['quality']['speed_attempt']=True
            self.assertTrue(self.monitor.step())
            self.assertTrue(self.detector.check.call_args.kwargs['quality']['speed'])
        with patch('quality.time.time',return_value=now+7202):
            self.assertTrue(self.monitor.step())
            self.assertFalse(self.detector.check.call_args.kwargs['quality']['speed'])
            self.assertFalse(self.detector.check.call_args.kwargs['quality']['ip'])

    def test_manual_and_daily_budget_left_unchanged_on_no_network(self):
        self.plan()
        self.service.network.interface = Mock(side_effect=PanelError('offline'))
        self.assertTrue(self.monitor.step())
        self.detector.check.assert_not_called()
        info=self.monitor.overview(7)
        self.assertEqual(info['used'],0)
        self.assertEqual(info['rows'][0]['stats']['last']['status'],'unknown')
        self.assertIsNone(info['rows'][0]['stats']['rate'])
        self.assertFalse(self.monitor.step())
        self.assertFalse(self.service.cooldown_until)

    def test_full_check_reuses_due_slot_and_keeps_risk_separate(self):
        self.plan()
        self.monitor.reuse(self.node, self.detector.check.return_value)
        self.assertFalse(self.monitor.step())
        self.detector.check.assert_not_called()
        self.assertEqual(self.monitor.overview(1)['rows'][0]['stats']['mean'],42)
        self.assertTrue(self.monitor.overview(1)['rows'][0]['stats']['last']['reused'])

    def test_different_sources_are_not_ip_changes(self):
        now = time.time()
        for i, (source, address) in enumerate([('cloudflare','1.1.1.1'),('ipify','2.2.2.2'),('cloudflare','1.1.1.1')]):
            self.monitor.save(self.node,{'status':'up','note':'','ip':address,'ip_source':source},now-3000+i*600,10)
        stats = self.monitor.overview(1,self.key)['rows'][0]['stats']
        self.assertEqual((stats['changes'],stats['comparisons'],stats['events']),(0,1,[]))

    def test_recommendation_keeps_risk_filter_and_preference(self):
        a = dict(node('a',success(score=5)),quality={'fresh':True,'score':52,'rate':100,'status':'up'})
        b = dict(node('b',success(score=14)),quality={'fresh':True,'score':98,'rate':100,'status':'up'})
        def best(preference):
            return rank_nodes([a,b],{},options={'preference':preference})['items'][0]['id']
        self.assertEqual(best('stability'),'b')
        self.assertEqual(best('purity'),'a')
        self.assertEqual(best('balanced'),'b')
        a['quality'].update(score=85, rate=100)
        self.assertEqual(best('balanced'),'a')
        a['quality']['rate'] = 85
        self.assertEqual(best('balanced'),'b')
        self.assertEqual(best('purity'),'a')
        b['quality']['status']='down'
        self.assertEqual(best('stability'),'a')

    @patch('quality_probe.requests.Session')
    def test_heartbeat_uses_only_isolated_listener(self, sessions):
        client = sessions.return_value
        client.__enter__.return_value = client
        client.head.return_value.__enter__.return_value.status_code = 204
        self.assertEqual(heartbeat(12345,{'remaining':4})['status'],'ok')
        self.assertFalse(client.trust_env)
        self.assertEqual(client.proxies,{'https':'http://127.0.0.1:12345'})
        client.get.assert_not_called()
        reply = client.get.return_value.__enter__.return_value
        reply.status_code = 200
        reply.iter_content.side_effect = [iter([b'ip=198.18.1.1']),iter([b'198.18.1.1'])]
        result = measurements(12345,{'ip':True,'speed':False})
        self.assertNotIn('ip',result)
        self.assertIn('extra_error',result)
        self.assertEqual(client.get.call_count,2)
