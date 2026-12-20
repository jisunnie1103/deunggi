"""Resumable nationwide MOLIT backfill with immutable month snapshots and merge export.

Run one month: python3 -m collector.fetch_nationwide --deal-ymd 202610
Run a range:     python3 -m collector.fetch_nationwide --months 202605..202610
Rent (전월세):   python3 -m collector.fetch_nationwide --kind rent --months 202606..202611
"""
from __future__ import annotations
import argparse, csv, io, json, os, threading, time, zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from collector.browser_export import write_seoul_export
from collector.fetch_molit import service_key_from_env
from collector.molit_collector import GlobalRateLimiter, MolitApartmentRentCollector, MolitApartmentTradeCollector, MolitQuotaExceeded, MolitServiceKeyError

CODE_URL = 'https://www.code.go.kr/etc/codeFullDown.do'
# 거래 종류별 출처·파일 이름. 매매는 기존 경로를 그대로 유지한다.
KINDS = {
    'trade': {'source': '국토교통부_아파트 매매 실거래가 자료 (data.go.kr 15126469)', 'raw': 'raw', 'checkpoint': 'nationwide_{month}.json', 'prefix': 'molit_apt_trade_nationwide', 'collector': MolitApartmentTradeCollector},
    'rent': {'source': '국토교통부_아파트 전월세 실거래가 자료 (data.go.kr 15126474)', 'raw': 'raw_rent', 'checkpoint': 'rent_{month}.json', 'prefix': 'molit_apt_rent_nationwide', 'collector': MolitApartmentRentCollector},
}

EXIT_ABORTED = 75  # --allow-partial: stopped early (circuit breaker / deadline / quota); progress is saved

def now(): return datetime.now(timezone.utc).isoformat()
def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True); temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'); temp.replace(path)

def load_dotenv(path: Path) -> None:
    if not path.exists(): return
    for line in path.read_text().splitlines():
        key, sep, value = line.strip().removeprefix('export ').partition('=')
        if sep and key.strip() == 'MOLIT_SERVICE_KEY': os.environ.setdefault(key.strip(), value.strip().strip('\"\''))

def parse_registry(text: str) -> list[dict]:
    codes = {}
    for row in csv.reader(io.StringIO(text), delimiter='\t'):
        if len(row) < 3: continue
        code, name, status = (part.strip() for part in row[:3])
        if len(code) != 10 or not code.isdigit() or status != '존재' or code[5:] != '00000' or code[2:5] == '000': continue
        parts = name.split()
        if parts: codes[code[:5]] = {'lawd_cd': code[:5], 'province_code': code[:2], 'province': parts[0], 'district': ' '.join(parts[1:]) or parts[0], 'full_name': name}
    result = [value for code, value in codes.items() if not any(other != code and child['full_name'].startswith(value['full_name'] + ' ') for other, child in codes.items())]
    if len(result) < 200 or len({d['province_code'] for d in result}) < 16: raise ValueError('Incomplete official district registry; existing dataset retained')
    return sorted(result, key=lambda d: d['lawd_cd'])

def download_registry() -> list[dict]:
    request = Request(CODE_URL, data=urlencode({'codeseId': '법정동코드'}).encode(), headers={'User-Agent': 'Mozilla/5.0'})
    with urlopen(request, timeout=30) as response: content = response.read()
    if zipfile.is_zipfile(io.BytesIO(content)):
        with zipfile.ZipFile(io.BytesIO(content)) as archive: content = archive.read(next(n for n in archive.namelist() if n.lower().endswith('.txt')))
    for encoding in ('utf-8-sig', 'cp949'):
        try: return parse_registry(content.decode(encoding))
        except UnicodeDecodeError: pass
    raise ValueError('Could not decode official district registry')

RENT_KEY_FIELDS = ('lawd_cd','apartment_name','deal_date','deposit_krw','monthly_rent_krw','area_sqm','floor','dong','jibun','contract_term','contract_type')

def trade_key(trade):
    if 'deposit_krw' in trade: return tuple(trade.get(key) for key in RENT_KEY_FIELDS)
    return tuple(trade.get(key) for key in ('lawd_cd','apartment_name','deal_date','price_krw','area_sqm','floor','dong','jibun','cancellation_date','cancellation_type'))

def expand_months(value):
    """Expand an inclusive YYYYMM..YYYYMM range without skipping middle months."""
    bounds = value.split('..')
    if len(bounds) != 2 or any(len(month) != 6 or not month.isdigit() for month in bounds):
        raise ValueError('month range must be YYYYMM..YYYYMM')
    start, end = (int(month[:4]) * 12 + int(month[4:]) - 1 for month in bounds)
    if start > end: raise ValueError('month range start must not be after end')
    return [f'{index // 12:04d}{index % 12 + 1:02d}' for index in range(start, end + 1)]

def collect_month(registry, deal_ymd, collector, checkpoint, refresh=False, workers=1, kind='trade', max_consecutive_failures=None, deadline=None):
    """Collect one month, resuming from the checkpoint. Stops gracefully (progress already saved) when
    `max_consecutive_failures` districts fail in a row (circuit breaker) or the monotonic `deadline` passes."""
    previous = json.loads(checkpoint.read_text()) if checkpoint.exists() and not refresh else {}
    if previous.get('deal_ymd') != deal_ymd: previous = {'deal_ymd': deal_ymd, 'started_at': now(), 'districts': {}}
    previous['district_total'] = len(registry)  # lets the workflow tell "complete" without re-downloading the registry
    results = previous['districts']
    stop = threading.Event(); abort = {'reason': None}; lock = threading.Lock(); streak = {'failures': 0}
    def note(result):
        # Breaker state is updated in the worker as soon as a result exists, so queued districts see `stop` immediately.
        with lock:
            streak['failures'] = 0 if result['collection_status'] == 'complete' else streak['failures'] + 1
            if stop.is_set(): return result
            if max_consecutive_failures and streak['failures'] >= max_consecutive_failures:
                abort['reason'] = f"{streak['failures']} consecutive failures (circuit breaker)"; stop.set()
            elif deadline is not None and time.monotonic() >= deadline:
                abort['reason'] = 'time budget reached'; stop.set()
        return result
    def fetch_district(district):
        if stop.is_set(): return None  # queued after the breaker/deadline tripped: leave for the next run
        return note(fetch_one(district))
    def fetch_one(district):
        try:
            fetched = collector.fetch_month(lawd_cd=district['lawd_cd'], deal_ymd=deal_ymd)
            trades, page_meta = fetched if isinstance(fetched, tuple) else (fetched, {'declared_total_count': len(fetched), 'rows': len(fetched), 'pages': 1})
            return {**district, 'trades': trades, 'count': len(trades), **page_meta, 'collection_status': 'complete', 'collected_at': now(), 'error': None}
        except (MolitQuotaExceeded, MolitServiceKeyError): raise
        except Exception as error:
            return {**district, 'trades': [], 'count': 0, 'declared_total_count': None, 'rows': 0, 'pages': 0, 'collection_status': 'failed', 'collected_at': None, 'error': f'{type(error).__name__}: {error}'}
    pending = [d for d in registry if results.get(d['lawd_cd'], {}).get('collection_status') != 'complete']
    finished = len(registry) - len(pending)
    atomic_json(checkpoint, previous)
    with ThreadPoolExecutor(max_workers=workers) as executor:
        jobs = {executor.submit(fetch_district, d): d for d in pending}
        for job in as_completed(jobs):
            district = job.result()
            if district is None: continue
            results[district['lawd_cd']] = district; atomic_json(checkpoint, previous); finished += 1
            print(f"[{finished}/{len(registry)}] {district['full_name']}: {district['count']} records" if district['collection_status']=='complete' else f"[{finished}/{len(registry)}] {district['full_name']}: failed ({district['error']}); retry on next run", flush=True)
    for d in registry: results.setdefault(d['lawd_cd'], {**d, 'trades': [], 'count': 0, 'declared_total_count': None, 'rows': 0, 'pages': 0, 'collection_status': 'failed', 'collected_at': None, 'error': 'not attempted in this run'})
    districts = [results[d['lawd_cd']] for d in registry]; complete = sum(d['collection_status']=='complete' for d in districts)
    stats = collector.stats.snapshot() if hasattr(collector, 'stats') else {'api_calls': 0, 'retries': 0, 'http_errors': {}, 'result_codes': {}}
    return {'source':KINDS[kind]['source'], 'kind':kind, 'scope':'전국 시·군·구', 'deal_ymd':deal_ymd, 'started_at':previous['started_at'], 'collected_at':now(), 'collection_status':'complete' if complete == len(districts) else 'partial', 'district_count':len(districts), 'collected_district_count':complete, 'count':sum(d['count'] for d in districts), 'declared_total_count':sum(d['declared_total_count'] or 0 for d in districts), 'requests':stats, 'abort_reason':abort['reason'], 'districts':districts}

def write_month(output_dir, payload):
    kind = KINDS[payload.get('kind', 'trade')]
    month_dir = output_dir / kind['raw'] / payload['deal_ymd']; month_dir.mkdir(parents=True, exist_ok=True)
    atomic_json(month_dir / 'nationwide.json', payload)
    manifest = write_manifest(month_dir, payload)
    write_seoul_export(payload, output_dir / f'{kind["prefix"]}_{payload["deal_ymd"]}.json')
    return manifest

def write_manifest(month_dir, payload):
    failures = [{'lawd_cd':d['lawd_cd'], 'error':d['error']} for d in payload['districts'] if d['collection_status'] != 'complete']
    keys = [trade_key(trade) for district in payload['districts'] for trade in district['trades']]
    manifest = {key: payload[key] for key in ('deal_ymd','started_at','collected_at','collection_status','district_count','collected_district_count','count','declared_total_count','requests')}
    manifest.update({'rows_match_declared_total': payload['count'] == payload['declared_total_count'], 'failures': failures, 'duplicate_rows': len(keys) - len(set(keys)), 'cancellation_fields': ['cancellation_type','cancellation_date'], 'schema_version': 1})
    atomic_json(month_dir / 'manifest.json', manifest)
    return manifest

def merge_months(output_dir, months, kind='trade'):
    spec = KINDS[kind]
    payloads = [json.loads((output_dir/spec['raw']/month/'nationwide.json').read_text()) for month in months]
    if any(p['collection_status'] != 'complete' for p in payloads): raise RuntimeError('Cannot merge incomplete months')
    by_code = {}
    seen, duplicates = set(), 0
    for payload in payloads:
        for district in payload['districts']:
            target = by_code.setdefault(district['lawd_cd'], {key: district[key] for key in ('lawd_cd','province_code','province','district','full_name')})
            target.setdefault('trades', [])
            for trade in district['trades']:
                key = trade_key(trade)
                # 전월세 자료에는 동·호 구분이 없어 같은 층·같은 조건의 다른 세대 계약이 똑같은 행으로 온다. 원본 건수를 지킨다.
                if kind == 'trade' and key in seen: duplicates += 1; continue
                seen.add(key); target['trades'].append(trade)
    districts = []
    for code in sorted(by_code):
        district = by_code[code]; district['count'] = len(district['trades']); district['collection_status'] = 'complete'; districts.append(district)
    merged = {'source':spec['source'], 'kind':kind, 'scope':'전국 시·군·구', 'deal_ymds':months, 'deal_ymd':months[-1], 'merged_at':now(), 'collection_status':'complete', 'district_count':len(districts), 'collected_district_count':len(districts), 'count':sum(d['count'] for d in districts), 'duplicate_rows_removed':duplicates, 'month_manifests':[f'{spec["raw"]}/{m}/manifest.json' for m in months], 'districts':districts}
    output = output_dir / f'{spec["prefix"]}_{months[0]}_{months[-1]}.json'; write_seoul_export(merged, output)
    return merged, output

def registry_or_cached():
    try: return download_registry()
    except Exception:
        saved = json.loads(Path(__file__).with_name('regions.json').read_text())
        registry = saved['districts']
        if len(registry) < 200 or len({d['province_code'] for d in registry}) < 16: raise ValueError('Bundled official region list is incomplete')
        print(f"지역 코드 사이트 연결 실패 · 동봉된 공식 목록({saved['retrieved_on']})으로 수집을 계속합니다.", flush=True); return registry

def main():
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('--deal-ymd'); parser.add_argument('--months'); parser.add_argument('--output-dir',default='data'); parser.add_argument('--refresh',action='store_true'); parser.add_argument('--workers',type=int,choices=range(1,5),default=4); parser.add_argument('--min-interval',type=float,default=.25); parser.add_argument('--merge-only',action='store_true'); parser.add_argument('--manifest-only',action='store_true'); parser.add_argument('--kind',choices=sorted(KINDS),default='trade',help='trade=매매, rent=전월세')
    parser.add_argument('--request-timeout',type=float,default=30,help='seconds per HTTP request')
    parser.add_argument('--max-attempts',type=int,default=4,help='attempts per request (backoff 1s,2s,4s...)')
    parser.add_argument('--max-consecutive-failures',type=int,default=0,help='circuit breaker: stop after N districts fail in a row (0=off)')
    parser.add_argument('--deadline-minutes',type=float,default=0,help='stop gracefully after this many minutes (0=off)')
    parser.add_argument('--passes',type=int,default=1,help='retry still-failed districts up to N passes within one run')
    parser.add_argument('--allow-partial',action='store_true',help=f'incomplete months are not an error: progress is kept in the checkpoint; exit {EXIT_ABORTED} if the circuit breaker/deadline stopped the run')
    args = parser.parse_args()
    try: months = expand_months(args.months) if args.months else [args.deal_ymd]
    except ValueError as error: parser.error(str(error))
    if not months or any(not month for month in months): parser.error('Provide --deal-ymd YYYYMM or --months YYYYMM..YYYYMM')
    for month in months: MolitApartmentTradeCollector._validate('11110', month); datetime.strptime(month, '%Y%m')
    output_dir=Path(args.output_dir)
    if args.merge_only:
        merged, output = merge_months(output_dir, months, args.kind)
        print(f"Merged {merged['count']} transactions → {output}; duplicates={merged['duplicate_rows_removed']}.")
        return
    if args.manifest_only:
        for month in months:
            raw_dir = output_dir / KINDS[args.kind]['raw'] / month
            payload = json.loads((raw_dir / 'nationwide.json').read_text())
            manifest = write_manifest(raw_dir, payload)
            print(f"Updated manifest {month}; duplicates={manifest['duplicate_rows']}.")
        return
    load_dotenv(Path(__file__).resolve().parents[1]/'.env'); registry=registry_or_cached(); output_dir=Path(args.output_dir); limiter=GlobalRateLimiter(args.min_interval)
    deadline = time.monotonic() + args.deadline_minutes * 60 if args.deadline_minutes else None
    spec=KINDS[args.kind]; incomplete=False; aborted=None
    for month in months:
        collector=spec['collector'](service_key_from_env(), rate_limiter=limiter, max_attempts=args.max_attempts, request_timeout=args.request_timeout); checkpoint=output_dir/'checkpoints'/spec['checkpoint'].format(month=month)
        try:
            for index in range(max(1, args.passes)):
                payload=collect_month(registry,month,collector,checkpoint,args.refresh and index == 0,args.workers,args.kind,args.max_consecutive_failures or None,deadline)
                if payload['collection_status'] == 'complete' or payload['abort_reason']: break
        except MolitServiceKeyError as error: raise SystemExit(f'중단: {error}')
        except MolitQuotaExceeded as error:
            if not args.allow_partial: raise
            print(f'::warning::MOLIT 일일 호출 한도 도달({error}). 진행분은 저장했으며 다음 실행에서 이어받습니다.', flush=True); raise SystemExit(EXIT_ABORTED)
        manifest=write_month(output_dir,payload)
        print(f"Saved {payload['count']} transactions; {payload['collected_district_count']}/{payload['district_count']} districts complete; calls={manifest['requests']['api_calls']}.")
        if payload['collection_status'] != 'complete':
            if not args.allow_partial: raise SystemExit(1)
            incomplete=True
            if payload['abort_reason']: aborted=payload['abort_reason']; break
    if aborted:
        print(f"::warning::{args.kind} {month} 수집을 중단합니다: {aborted}. 진행분은 저장되었고 다음 예약 실행에서 이어받습니다.", flush=True); raise SystemExit(EXIT_ABORTED)
    if incomplete:
        print(f'::warning::{args.kind} 일부 시·군·구가 아직 미수집입니다. 다음 예약 실행에서 이어받습니다.', flush=True); return
    if len(months) > 1:
        merged, output = merge_months(output_dir, months, args.kind); print(f"Merged {merged['count']} transactions → {output}; duplicates={merged['duplicate_rows_removed']}.")

if __name__ == '__main__': main()
