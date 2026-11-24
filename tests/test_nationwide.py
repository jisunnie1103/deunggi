"""Offline regression checks; generated fixtures are never production data."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from collector.fetch_nationwide import collect_month, expand_months, merge_months, parse_registry, write_month
from collector.molit_collector import MolitApartmentTradeCollector


class NationwideTests(unittest.TestCase):
    def test_registry_excludes_inactive_and_parent_cities(self):
        rows = ['법정동코드\t법정동명\t폐지여부']
        # Enough synthetic leaf districts to exercise completeness validation.
        for province in range(11, 27):
            for district in range(100, 115):
                rows.append(f'{province:02}{district:03}00000\t시도{province} 구{district}\t존재')
        rows += ['4111000000\t경기도 수원시\t존재',
                 '4111100000\t경기도 수원시 장안구\t존재',
                 '4111300000\t경기도 수원시 권선구\t존재',
                 '2811000000\t인천광역시 중구\t폐지',
                 '1168010100\t서울특별시 강남구 역삼동\t존재',
                 '3611000000\t세종특별자치시\t존재',
                 '4374000000\t충청북도 영동군\t존재',
                 '4374500000\t충청북도 증평군\t존재']
        registry = parse_registry('\n'.join(rows))
        codes = {d['lawd_cd'] for d in registry}
        self.assertNotIn('41110', codes)
        self.assertNotIn('28110', codes)
        self.assertIn('41111', codes)
        self.assertIn('41113', codes)
        self.assertIn('36110', codes)
        self.assertIn('43740', codes)
        self.assertIn('43745', codes)
        self.assertEqual(next(d['district'] for d in registry if d['lawd_cd']=='36110'), '세종특별자치시')
        self.assertEqual(next(d['full_name'] for d in registry if d['lawd_cd']=='41111'), '경기도 수원시 장안구')

    def test_incomplete_registry_rejected(self):
        with self.assertRaises(ValueError):
            parse_registry('1111000000\t서울특별시 종로구\t존재')

    def test_month_range_includes_every_month(self):
        self.assertEqual(expand_months('202605..202610'), ['202605','202606','202607','202608','202609','202610'])

    def test_failures_are_unknown_not_zero_and_resume_retries_them(self):
        registry = [{'lawd_cd': c, 'province_code': c[:2], 'province': n, 'district': '테스트구', 'full_name': n+' 테스트구'}
                    for c,n in [('11110','서울특별시'),('26110','부산광역시')]]
        client = Mock()
        client.fetch_month.side_effect = [[], RuntimeError('fail')]
        with tempfile.TemporaryDirectory() as directory:
            checkpoint = Path(directory)/'checkpoint.json'
            result = collect_month(registry, '202610', client, checkpoint)
            self.assertEqual(result['collection_status'], 'partial')
            self.assertEqual(result['collected_district_count'], 1)
            self.assertEqual(result['districts'][0]['collection_status'], 'complete')
            self.assertEqual(result['districts'][1]['collection_status'], 'failed')
            client.fetch_month.reset_mock(side_effect=True)
            client.fetch_month.return_value = []
            result = collect_month(registry,'202610',client,checkpoint)
            client.fetch_month.assert_called_once_with(lawd_cd='26110',deal_ymd='202610')
            self.assertEqual(result['collection_status'],'complete')

    def test_malformed_response_cannot_be_saved_as_no_transactions(self):
        client = MolitApartmentTradeCollector('test', fetch_bytes=lambda _: b'<response><header><resultCode>000</resultCode></header></response>')
        with self.assertRaisesRegex(RuntimeError, 'body missing'):
            client.fetch_month(lawd_cd='11110',deal_ymd='202610')

    def test_incomplete_page_is_failure(self):
        xml=b'<response><header><resultCode>000</resultCode></header><body><totalCount>2</totalCount><items/></body></response>'
        with self.assertRaisesRegex(RuntimeError, 'pagination'):
            MolitApartmentTradeCollector('test',fetch_bytes=lambda _:xml).fetch_month(lawd_cd='11110',deal_ymd='202610')

    def test_result_code_23_retries_and_22_stops(self):
        ok = b'<response><header><resultCode>000</resultCode></header><body><totalCount>0</totalCount><items/></body></response>'
        limited = b'<response><header><resultCode>23</resultCode><resultMsg>LIMITED</resultMsg></header></response>'
        calls = iter([limited, ok])
        with patch('collector.molit_collector.time.sleep'):
            trades, meta = MolitApartmentTradeCollector('test', fetch_bytes=lambda _: next(calls)).fetch_month(lawd_cd='11110', deal_ymd='202610')
        self.assertEqual(trades, [])
        self.assertEqual(meta['declared_total_count'], 0)
        quota = b'<response><header><resultCode>22</resultCode><resultMsg>QUOTA</resultMsg></header></response>'
        with self.assertRaisesRegex(RuntimeError, 'error 22'):
            MolitApartmentTradeCollector('test', fetch_bytes=lambda _: quota).fetch_month(lawd_cd='11110', deal_ymd='202610')

    def test_merge_keeps_months_and_removes_exact_duplicates(self):
        registry = [{'lawd_cd':'11110','province_code':'11','province':'서울특별시','district':'종로구','full_name':'서울특별시 종로구'}]
        trade = {'lawd_cd':'11110','apartment_name':'가','deal_date':'2026-05-01','price_krw':1,'area_sqm':1.0,'floor':1,'dong':'동','jibun':'1','cancellation_date':None,'cancellation_type':None}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            for month in ('202605','202606'):
                client = Mock(); client.fetch_month.return_value = ([trade], {'declared_total_count':1,'rows':1,'pages':1})
                client.stats.snapshot.return_value = {'api_calls':1,'retries':0,'http_errors':{},'result_codes':{}}
                payload = collect_month(registry, month, client, output/'checkpoints'/f'{month}.json')
                write_month(output, payload)
            merged, exported = merge_months(output, ['202605','202606'])
            self.assertTrue(exported.exists())
            self.assertEqual(merged['duplicate_rows_removed'], 1)
            self.assertEqual(merged['count'], 1)


if __name__ == '__main__':
    unittest.main()
