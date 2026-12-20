"""Offline checks for 전월세 수집·분할; fixtures are synthetic, never production data."""
import json
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from io import BytesIO

from collector.fetch_nationwide import collect_month, merge_months, write_month
from collector.molit_collector import MolitApartmentRentCollector, MolitServiceKeyError, RENT_ENDPOINT
from collector.split_rent_data import split

ITEM = """<item><aptNm>{name}</aptNm><buildYear>2005</buildYear><contractTerm>26.12~28.12</contractTerm><contractType>{ctype}</contractType>
<dealDay>{day}</dealDay><dealMonth>{month}</dealMonth><dealYear>2026</dealYear><deposit>{deposit}</deposit><excluUseAr>{area}</excluUseAr>
<floor>7</floor><jibun>12</jibun><monthlyRent>{rent}</monthlyRent><preDeposit>{pre}</preDeposit><preMonthlyRent></preMonthlyRent>
<sggCd>11680</sggCd><umdNm>역삼동</umdNm><useRRRight>{rr}</useRRRight></item>"""


def page(items):
    return ("<response><header><resultCode>000</resultCode><resultMsg>OK</resultMsg></header><body><items>"
            + "".join(items) + f"</items><totalCount>{len(items)}</totalCount></body></response>").encode()


class RentCollectorTests(unittest.TestCase):
    def test_normalizes_jeonse_and_wolse(self):
        items = [ITEM.format(name='래미안', ctype='갱신', day=3, month=11, deposit='50,000', area='84.97', rent='0', pre='45,000', rr='사용'),
                 ITEM.format(name='자이', ctype='신규', day=9, month=11, deposit='5,000', area='59.9', rent='120', pre='', rr='')]
        urls = []
        collector = MolitApartmentRentCollector('k', fetch_bytes=lambda url: urls.append(url) or (page(items) if 'pageNo=1' in url else page([])))
        rows, meta = collector.fetch_month(lawd_cd='11680', deal_ymd='202611')
        self.assertTrue(urls[0].startswith(RENT_ENDPOINT))
        self.assertEqual(meta['declared_total_count'], 2)
        jeonse, wolse = rows
        self.assertEqual((jeonse['rent_type'], jeonse['deposit_krw'], jeonse['monthly_rent_krw']), ('jeonse', 500_000_000, 0))
        self.assertEqual((jeonse['contract_type'], jeonse['renewal_right_used'], jeonse['prev_deposit_krw']), ('갱신', True, 450_000_000))
        self.assertEqual((wolse['rent_type'], wolse['monthly_rent_krw'], wolse['prev_deposit_krw'], wolse['renewal_right_used']), ('wolse', 1_200_000, None, None))
        self.assertEqual(jeonse['deal_date'], '2026-11-03')

    def test_unregistered_key_stops_without_retry(self):
        body = b'<OpenAPI_ServiceResponse><cmmMsgHeader><errMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR</errMsg><returnReasonCode>30</returnReasonCode></cmmMsgHeader></OpenAPI_ServiceResponse>'
        calls = []
        def fetch(url):
            calls.append(url); raise HTTPError(url, 403, 'Forbidden', {}, BytesIO(body))
        with self.assertRaises(MolitServiceKeyError):
            MolitApartmentRentCollector('k', fetch_bytes=fetch).fetch_month(lawd_cd='11680', deal_ymd='202611')
        self.assertEqual(len(calls), 1)

    def test_remote_disconnect_is_retried(self):
        import http.client
        from unittest import mock
        items = [ITEM.format(name='자이', ctype='신규', day=9, month=11, deposit='5,000', area='59.9', rent='120', pre='', rr='')]
        calls = []
        def fetch(url):
            calls.append(url)
            if len(calls) == 1:
                raise http.client.RemoteDisconnected('Remote end closed connection without response')
            return page(items) if 'pageNo=1' in url else page([])
        with mock.patch('time.sleep'):
            rows, _ = MolitApartmentRentCollector('k', fetch_bytes=fetch).fetch_month(lawd_cd='11680', deal_ymd='202611')
        self.assertEqual(len(rows), 1)
        self.assertGreaterEqual(len(calls), 2)

    def test_collect_merge_split_end_to_end(self):
        registry = [{'lawd_cd': '11680', 'province_code': '11', 'province': '서울특별시', 'district': '강남구', 'full_name': '서울특별시 강남구'}]
        def fixture(month):
            items = [ITEM.format(name='래미안', ctype='신규', day=d, month=int(month[4:]), deposit=f'{40000+d}', area='84.9', rent='0', pre='', rr='') for d in (1, 2, 3)]
            items.append(ITEM.format(name='자이', ctype='갱신', day=5, month=int(month[4:]), deposit='3,000', area='59', rent='150', pre='3,000', rr='미사용'))
            return items
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            for month in ('202610', '202611'):
                collector = MolitApartmentRentCollector('k', fetch_bytes=lambda url, m=month: page(fixture(m)) if 'pageNo=1' in url else page([]))
                payload = collect_month(registry, month, collector, out / 'checkpoints' / f'rent_{month}.json', kind='rent')
                self.assertEqual(payload['kind'], 'rent')
                write_month(out, payload)
                self.assertTrue((out / 'raw_rent' / month / 'nationwide.json').exists())
            merged, merged_path = merge_months(out, ['202610', '202611'], 'rent')
            self.assertEqual(merged_path.name, 'molit_apt_rent_nationwide_202610_202611.json')
            self.assertEqual(merged['count'], 8)
            report = split(merged_path, out)
            self.assertEqual((report['jeonse_count'], report['wolse_count']), (6, 2))
            jeonse = json.loads((out / 'rent' / 'summary-jeonse.json').read_text())
            wolse = json.loads((out / 'rent' / 'summary-wolse.json').read_text())
            self.assertEqual((jeonse['deal_type'], jeonse['detail_base'], jeonse['schema_version']), ('jeonse', 'data/rent/districts/', 2))
            nov = jeonse['districts'][0]['months'][1]
            self.assertEqual((nov['all_count'], nov['all_median'], nov['cancel_count']), (3, 400_020_000, 0))
            self.assertEqual(wolse['national'][1]['monthly_median'], 1_500_000)
            self.assertEqual(wolse['national'][1]['renewal_count'], 1)
            detail = json.loads((out / 'rent' / 'districts' / '11680.json').read_text())
            self.assertEqual(len(detail['trades']), 8)
            self.assertEqual(detail['trades'][0]['price_krw'], 400_010_000)

    def test_large_district_splits_by_month(self):
        merged = {'source': 's', 'scope': '전국 시·군·구', 'deal_ymds': ['202610', '202611'], 'merged_at': 't', 'collection_status': 'complete', 'district_count': 1,
                  'districts': [{'lawd_cd': '11680', 'province_code': '11', 'province': '서울특별시', 'district': '강남구', 'full_name': '서울특별시 강남구',
                                 'trades': [{'apartment_name': 'A', 'deal_date': f'2026-{m}-01', 'rent_type': 'jeonse', 'deposit_krw': 1, 'monthly_rent_krw': 0, 'area_sqm': 50.0} for m in ('10', '11')]}]}
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'm.json'; source.write_text(json.dumps(merged))
            split(source, Path(directory), max_detail_bytes=10)
            summary = json.loads((Path(directory) / 'rent' / 'summary-jeonse.json').read_text())
            self.assertEqual(summary['districts'][0]['detail_files'], ['11680-202610.json', '11680-202611.json'])


class MonthlyWindowTests(unittest.TestCase):
    def test_default_window_ends_last_month(self):
        from datetime import date
        from collector.monthly_window import default_window
        self.assertEqual(default_window(date(2027, 1, 5)), '202607..202612')
        self.assertEqual(default_window(date(2026, 12, 20)), '202606..202611')


if __name__ == '__main__':
    unittest.main()
