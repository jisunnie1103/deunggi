"""전월세 병합 파일을 정적 호스팅용 요약 + 시·군·구별 상세 파일로 나눈다.

입력: python3 -m collector.fetch_nationwide --kind rent --months ... 가 만든 병합 파일
출력:
  data/rent/summary-jeonse.json   전세(월세액 0) 요약
  data/rent/summary-wolse.json    월세(월세액 > 0) 요약
  data/rent/districts/<lawd_cd>.json  전세·월세를 함께 담은 상세 (너무 크면 <lawd_cd>-<YYYYMM>.json)

요약 파일은 매매 summary.json(schema_version 2)과 같은 모양이라 대시보드가 그대로 읽는다.
대시보드 호환을 위해 각 거래에 price_krw(=보증금)를 함께 넣는다.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from collector.split_static_data import MAX_DETAIL_BYTES, compact_json, median, write_json

DISTRICT_KEYS = ("lawd_cd", "province_code", "province", "district", "full_name")
TYPES = {"jeonse": "전세", "wolse": "월세"}
# 상세 파일에 남길 필드 (lawd_cd·district는 파일 단위로 알 수 있어 브라우저에서 다시 붙인다)
DETAIL_FIELDS = ("apartment_name", "deal_date", "rent_type", "price_krw", "monthly_rent_krw", "area_sqm", "floor", "build_year",
                 "dong", "jibun", "contract_term", "contract_type", "renewal_right_used", "prev_deposit_krw", "prev_monthly_rent_krw")


def detail_row(trade: dict) -> dict:
    row = {**trade, "price_krw": trade["deposit_krw"]}
    # 값이 없는 필드는 빼서 용량을 줄인다 (브라우저에서는 없는 값과 null을 똑같이 다룬다)
    return {key: row[key] for key in DETAIL_FIELDS if row.get(key) is not None and not (key == "monthly_rent_krw" and row[key] == 0)}


def aggregate(trades: list[dict]) -> dict:
    deposits = [t["deposit_krw"] for t in trades]
    rents = [t["monthly_rent_krw"] for t in trades if t["monthly_rent_krw"]]
    base = {"count": len(trades), "total": sum(deposits), "median": median(deposits)}
    # all_*와 valid_*를 같게 둔다: 전월세 자료에는 계약해제 구분이 없다.
    return {
        "all_count": base["count"], "all_total": base["total"], "all_median": base["median"],
        "valid_count": base["count"], "valid_total": base["total"], "valid_median": base["median"],
        "cancel_count": 0, "reg_count": 0,
        "renewal_count": sum(t.get("contract_type") == "갱신" for t in trades),
        "new_count": sum(t.get("contract_type") == "신규" for t in trades),
        "monthly_median": median(rents), "monthly_total": sum(rents), "monthly_count": len(rents),
        "area_counts": [sum((t["area_sqm"] < 60, 60 <= t["area_sqm"] < 85, t["area_sqm"] >= 85)[index] for t in trades) for index in range(3)],
    }


def split(input_path: Path, output_dir: Path, max_detail_bytes: int = MAX_DETAIL_BYTES) -> dict:
    source = json.loads(input_path.read_text(encoding="utf-8"))
    months = source["deal_ymds"]
    rent_dir = output_dir / "rent"
    details_dir = rent_dir / "districts"
    files: list[Path] = []
    per_type = {kind: {"districts": [], "national": defaultdict(list), "provinces": defaultdict(lambda: defaultdict(list))} for kind in TYPES}
    for district in sorted(source["districts"], key=lambda d: d["lawd_cd"]):
        code = district["lawd_cd"]
        head = {key: district[key] for key in DISTRICT_KEYS}
        rows = [detail_row(t) for t in district["trades"]]
        payload = head | {"deal_ymds": months, "trades": rows}
        detail_files = []
        if len(compact_json(payload)) <= max_detail_bytes:
            name = f"{code}.json"; write_json(details_dir / name, payload); detail_files.append(name); files.append(details_dir / name)
        else:
            for month in months:
                month_rows = [r for r in rows if r["deal_date"][:7].replace("-", "") == month]
                name = f"{code}-{month}.json"; write_json(details_dir / name, head | {"deal_ymds": [month], "trades": month_rows})
                detail_files.append(name); files.append(details_dir / name)
        for kind, bucket in per_type.items():
            by_month = defaultdict(list)
            for trade in district["trades"]:
                if trade["rent_type"] == kind:
                    by_month[trade["deal_date"][:7].replace("-", "")].append(trade)
            monthly = []
            for month in months:
                monthly.append({"month": month, **aggregate(by_month[month])})
                bucket["national"][month].extend(by_month[month])
                bucket["provinces"][district["province_code"]][month].extend(by_month[month])
            bucket["districts"].append(head | {"collection_status": district.get("collection_status", "complete"), "detail_files": detail_files, "months": monthly})
    sizes = {}
    for kind, bucket in per_type.items():
        summary = {
            "schema_version": 2, "deal_type": kind, "deal_type_label": TYPES[kind], "detail_base": "data/rent/districts/",
            "layout": "summary + lazy per-sigungu details; detail files hold both 전세 and 월세 rows (filter by rent_type)",
            "source": source["source"], "scope": source["scope"], "collection_status": source["collection_status"],
            "deal_ymds": months, "deal_ymd": months[-1], "collected_at": source["merged_at"], "district_count": source["district_count"],
            "count": sum(len(v) for v in bucket["national"].values()), "districts": bucket["districts"],
            "national": [{"month": month, **aggregate(bucket["national"][month])} for month in months],
            "provinces": [{"province_code": code, "province": next(d["province"] for d in bucket["districts"] if d["province_code"] == code),
                           "months": [{"month": month, **aggregate(trades)} for month, trades in sorted(values.items())]}
                          for code, values in sorted(bucket["provinces"].items())],
        }
        path = rent_dir / f"summary-{kind}.json"
        sizes[str(path.relative_to(output_dir))] = write_json(path, summary)
    sizes.update({str(path.relative_to(output_dir)): path.stat().st_size for path in files})
    return {"file_count": len(sizes), "total_size": sum(sizes.values()), "largest_file": max(sizes, key=sizes.get), "largest_size": max(sizes.values()),
            "split_files": sum("-" in Path(name).stem and "summary" not in name for name in sizes), "months": months,
            "jeonse_count": sum(len(v) for v in per_type["jeonse"]["national"].values()), "wolse_count": sum(len(v) for v in per_type["wolse"]["national"].values())}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", type=Path, required=True, help="예: data/molit_apt_rent_nationwide_202606_202611.json")
    parser.add_argument("--output-dir", type=Path, default=Path("data"))
    parser.add_argument("--max-detail-bytes", type=int, default=MAX_DETAIL_BYTES)
    args = parser.parse_args()
    print(json.dumps(split(args.input, args.output_dir, args.max_detail_bytes), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
