import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from collector.fetch_nationwide import collect_month
from collector.molit_collector import MolitApartmentTradeCollector, MolitRequestError
from collector.window_status import is_published, progress


def make_registry(count):
    return [{'lawd_cd': f'{11000 + i * 10:05d}', 'province_code': '11', 'province': '서울특별시', 'district': f'구{i}', 'full_name': f'서울특별시 구{i}'} for i in range(count)]


class CircuitBreakerTests(unittest.TestCase):
    def test_trips_after_n_consecutive_failures_and_saves_progress(self):
        registry = make_registry(12)
        client = Mock()
        # first district succeeds, then everything times out
        client.fetch_month.side_effect = [[]] + [MolitRequestError('timed out')] * 11
        with tempfile.TemporaryDirectory() as directory:
            checkpoint = Path(directory) / 'ck.json'
            result = collect_month(registry, '202610', client, checkpoint, max_consecutive_failures=3)
            self.assertIn('circuit breaker', result['abort_reason'])
            self.assertEqual(result['collection_status'], 'partial')
            self.assertEqual(client.fetch_month.call_count, 4)  # 1 ok + 3 failures, rest never attempted
            saved = json.loads(checkpoint.read_text())
            self.assertEqual(saved['district_total'], 12)
            self.assertEqual(sum(d['collection_status'] == 'complete' for d in saved['districts'].values()), 1)
            self.assertEqual(len(saved['districts']), 4)  # untouched districts are not written as failures

    def test_success_resets_the_consecutive_counter(self):
        registry = make_registry(7)
        client = Mock()
        fail = MolitRequestError('timed out')
        client.fetch_month.side_effect = [fail, fail, [], fail, fail, [], []]
        with tempfile.TemporaryDirectory() as directory:
            result = collect_month(registry, '202610', client, Path(directory) / 'ck.json', max_consecutive_failures=3)
            self.assertIsNone(result['abort_reason'])
            self.assertEqual(client.fetch_month.call_count, 7)
            self.assertEqual(result['collected_district_count'], 3)

    def test_breaker_disabled_by_default(self):
        registry = make_registry(10)
        client = Mock(); client.fetch_month.side_effect = MolitRequestError('timed out')
        with tempfile.TemporaryDirectory() as directory:
            result = collect_month(registry, '202610', client, Path(directory) / 'ck.json')
            self.assertIsNone(result['abort_reason'])
            self.assertEqual(client.fetch_month.call_count, 10)

    def test_deadline_stops_gracefully(self):
        registry = make_registry(5)
        client = Mock(); client.fetch_month.return_value = []
        with tempfile.TemporaryDirectory() as directory:
            result = collect_month(registry, '202610', client, Path(directory) / 'ck.json', deadline=time.monotonic() - 1)
            self.assertEqual(result['abort_reason'], 'time budget reached')
            self.assertEqual(client.fetch_month.call_count, 1)

    def test_breaker_also_stops_with_parallel_workers(self):
        registry = make_registry(40)
        client = Mock(); client.fetch_month.side_effect = MolitRequestError('timed out')
        with tempfile.TemporaryDirectory() as directory:
            result = collect_month(registry, '202610', client, Path(directory) / 'ck.json', workers=2, max_consecutive_failures=4)
            self.assertIsNotNone(result['abort_reason'])
            self.assertLess(client.fetch_month.call_count, 4 + 2 + 1)


class ResumeTests(unittest.TestCase):
    def test_second_run_only_fetches_what_is_missing_and_never_refetches_complete(self):
        registry = make_registry(6)
        with tempfile.TemporaryDirectory() as directory:
            checkpoint = Path(directory) / 'ck.json'
            client = Mock(); client.fetch_month.side_effect = [[], [], MolitRequestError('t'), MolitRequestError('t'), MolitRequestError('t'), MolitRequestError('t')]
            first = collect_month(registry, '202610', client, checkpoint, max_consecutive_failures=4)
            self.assertEqual(first['collected_district_count'], 2)
            client2 = Mock(); client2.fetch_month.return_value = []
            second = collect_month(registry, '202610', client2, checkpoint)
            self.assertEqual(second['collection_status'], 'complete')
            fetched = {call.kwargs['lawd_cd'] for call in client2.fetch_month.call_args_list}
            self.assertEqual(fetched, {d['lawd_cd'] for d in registry[2:]})

    def test_checkpoint_for_other_month_is_discarded(self):
        registry = make_registry(2)
        with tempfile.TemporaryDirectory() as directory:
            checkpoint = Path(directory) / 'ck.json'
            client = Mock(); client.fetch_month.return_value = []
            collect_month(registry, '202609', client, checkpoint)
            client.fetch_month.reset_mock()
            collect_month(registry, '202610', client, checkpoint)
            self.assertEqual(client.fetch_month.call_count, 2)

    def test_progress_complete_only_when_all_kinds_and_months_done(self):
        registry = make_registry(3)
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            client = Mock(); client.fetch_month.return_value = []
            for name, month in (('nationwide_{}.json', '202610'), ('rent_{}.json', '202610')):
                collect_month(registry, month, client, data / 'checkpoints' / name.format(month))
            complete, _ = progress(data, ['202610'])
            self.assertTrue(complete)
            # rent for a second month missing -> incomplete
            complete, lines = progress(data, ['202610', '202611'])
            self.assertFalse(complete)
            self.assertTrue(any('202611' in line and '미완' in line for line in lines))
            # a partially collected checkpoint is incomplete
            bad = Mock(); bad.fetch_month.side_effect = [[], MolitRequestError('t'), MolitRequestError('t')]
            collect_month(registry, '202611', bad, data / 'checkpoints' / 'nationwide_202611.json')
            collect_month(registry, '202611', client, data / 'checkpoints' / 'rent_202611.json')
            self.assertFalse(progress(data, ['202610', '202611'])[0])

    def test_is_published_matches_window_exactly(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            self.assertFalse(is_published(data, ['202610']))
            (data / 'summary.json').write_text(json.dumps({'collection_status': 'complete', 'deal_ymds': ['202609', '202610']}))
            self.assertTrue(is_published(data, ['202609', '202610']))
            self.assertFalse(is_published(data, ['202610', '202611']))
            (data / 'summary.json').write_text('not json')
            self.assertFalse(is_published(data, ['202609', '202610']))


class TimeoutConfigTests(unittest.TestCase):
    def test_request_timeout_and_attempts_are_configurable_and_timeouts_retry(self):
        seen = []
        def fake_urlopen(url, timeout):
            seen.append(timeout)
            raise TimeoutError('timed out')
        client = MolitApartmentTradeCollector('KEY', max_attempts=3, request_timeout=12)
        with patch('collector.molit_collector.urlopen', fake_urlopen), patch('collector.molit_collector.time.sleep'):
            with self.assertRaisesRegex(MolitRequestError, 'after 3 attempts'):
                client.fetch_month(lawd_cd='11110', deal_ymd='202610')
        self.assertEqual(seen, [12, 12, 12])

    def test_connection_errors_are_still_retried(self):
        import http.client
        calls = []
        def fake_urlopen(url, timeout):
            calls.append(1)
            if len(calls) < 3: raise http.client.RemoteDisconnected('closed')
            class R:
                def __enter__(s): return s
                def __exit__(s, *a): return False
                def read(s): return b'<response><header><resultCode>000</resultCode></header><body><totalCount>0</totalCount><items/></body></response>'
            return R()
        client = MolitApartmentTradeCollector('KEY', max_attempts=3, request_timeout=12)
        with patch('collector.molit_collector.urlopen', fake_urlopen), patch('collector.molit_collector.time.sleep'):
            trades, meta = client.fetch_month(lawd_cd='11110', deal_ymd='202610')
        self.assertEqual((trades, len(calls)), ([], 3))


if __name__ == '__main__':
    unittest.main()
