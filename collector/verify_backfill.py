"""Verify month snapshots and a merged nationwide export."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from collector.fetch_nationwide import trade_key


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--output-dir', default='data')
    parser.add_argument('--months', required=True, help='comma-separated YYYYMM values')
    args = parser.parse_args()
    output_dir = Path(args.output_dir)
    months = args.months.split(',')
    summaries = []
    all_keys = set()
    all_rows = 0
    for month in months:
        root = output_dir / 'raw' / month
        payload = json.loads((root / 'nationwide.json').read_text())
        manifest = json.loads((root / 'manifest.json').read_text())
        districts = payload['districts']
        rows = [trade for district in districts for trade in district['trades']]
        keys = [trade_key(trade) for trade in rows]
        cancellations = sum(bool(trade['cancellation_date'] or trade['cancellation_type']) for trade in rows)
        summary = {
            'month': month,
            'rows': len(rows),
            'declared_total_count': sum(district['declared_total_count'] or 0 for district in districts),
            'districts': len(districts),
            'complete_districts': sum(district['collection_status'] == 'complete' for district in districts),
            'manifest_failures': len(manifest['failures']),
            'duplicate_rows_within_month': len(keys) - len(set(keys)),
            'cancellation_field_rows': cancellations,
            'api_calls': manifest['requests']['api_calls'],
            'retries': manifest['requests']['retries'],
            'http_errors': manifest['requests']['http_errors'],
            'result_codes': manifest['requests']['result_codes'],
        }
        summaries.append(summary)
        all_rows += len(rows)
        all_keys.update(keys)
    merged_path = output_dir / f'molit_apt_trade_nationwide_{months[0]}_{months[-1]}.json'
    merged = json.loads(merged_path.read_text())
    merged_rows = [trade for district in merged['districts'] for trade in district['trades']]
    result = {
        'months': summaries,
        'source_rows': all_rows,
        'unique_source_rows': len(all_keys),
        'cross_month_duplicate_rows_removed': all_rows - len(all_keys),
        'merged_path': str(merged_path),
        'merged_rows': len(merged_rows),
        'merged_districts': len(merged['districts']),
        'merged_duplicate_rows': len(merged_rows) - len({trade_key(trade) for trade in merged_rows}),
        'merged_cancellation_fields_complete': all('cancellation_date' in trade and 'cancellation_type' in trade for trade in merged_rows),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    failures = [row for row in summaries if row['rows'] != row['declared_total_count'] or row['districts'] != 256 or row['complete_districts'] != 256 or row['manifest_failures']]
    if failures or result['merged_districts'] != 256 or result['merged_rows'] != len(all_keys) or result['merged_duplicate_rows']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
