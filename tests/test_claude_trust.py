import ipaddress
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from claude_trust import ClaudeTrust, TRACE, RISK, read_score


class ClaudeScoreTests(unittest.TestCase):
    def test_cidr_result_keeps_measured_ip_and_both_requests_use_selected_line(self):
        with patch('claude_trust.requests.Session') as session:
            client = session.return_value.__enter__.return_value
            client.proxies = {}
            trace = MagicMock(status_code=200, text='ip=1.160.12.25\nloc=TW')
            risk = MagicMock(status_code=200)
            risk.json.return_value = {'cidr':'1.160.12.0/24', 'ip':'1.160.12.36', 'trust_score':98}
            client.get.side_effect = [trace,risk]
            row = ClaudeTrust().check(12345)
            self.assertEqual(row, {'ip':'1.160.12.25','score':98,'label':'极度纯净','status':'ok'})
            self.assertEqual([x.args[0] for x in client.get.call_args_list], [TRACE, RISK+'1.160.12.25'])
            self.assertEqual(client.proxies['https'], 'http://127.0.0.1:12345')
            self.assertFalse(client.trust_env)

    def test_invalid_response_is_not_a_zero_and_restricted_region_matches_site(self):
        ip = ipaddress.ip_address('1.1.1.1')
        for score in (True, None, -1, 101):
            with self.assertRaises(ValueError):
                read_score(ip, {'ip':str(ip), 'trust_score':score})
        with self.assertRaises(ValueError):
            read_score(ip, {'ip':'2.2.2.2','cidr':'2.2.2.0/24','trust_score':98})
        self.assertEqual(read_score(ip, {'ip':str(ip),'countryCode':'hk','trust_score':90}), (0,'不可访问'))

    def test_trace_failure_does_not_guess_exit_and_rate_limit_pauses_future_requests(self):
        probe = ClaudeTrust()
        with patch('claude_trust.requests.Session') as session:
            get = session.return_value.__enter__.return_value.get
            get.return_value = MagicMock(status_code=200,text='challenge')
            self.assertNotIn('score', probe.check(111))
            get.assert_called_once()
            get.side_effect = [MagicMock(status_code=200,text='ip=1.1.1.1'), MagicMock(status_code=429,headers={'Retry-After':'30'})]
            self.assertEqual(probe.check(111)['status'],'error')
            self.assertIn('限流',probe.check(222)['error'])
            self.assertEqual(get.call_count,3)
