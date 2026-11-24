"""Create small static-hosting summary and lazy per-district transaction files.

Input is the six-month merged export. Output contains data/summary.json plus
one data/districts/<lawd_cd>.json file per district unless that compressed JSON
would exceed MAX_DETAIL_BYTES; such districts are instead split by contract month.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

MAX_DETAIL_BYTES = 3 * 1024 * 1024


def compact_json(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def cancelled(trade: dict) -> bool:
    return bool(trade.get("cancellation_date") or (trade.get("cancellation_type") and trade["cancellation_type"] != "N"))


def median(values: list[int]) -> int | None:
    values = sorted(values)
    if not values:
        return None
    middle = len(values) // 2
    return values[middle] if len(values) % 2 else (values[middle - 1] + values[middle]) // 2


def aggregate(trades: list[dict]) -> dict:
    valid = [trade for trade in trades if not cancelled(trade)]
    return {
        "all_count": len(trades), "all_total": sum(t["price_krw"] for t in trades), "all_median": median([t["price_krw"] for t in trades]),
        "valid_count": len(valid), "valid_total": sum(t["price_krw"] for t in valid), "valid_median": median([t["price_krw"] for t in valid]),
        "cancel_count": len(trades) - len(valid),
        "reg_count": sum(bool(t.get("registry_date")) and not cancelled(t) for t in trades),
        "area_counts": [sum((t["area_sqm"] < 60, 60 <= t["area_sqm"] < 85, t["area_sqm"] >= 85)[index] for t in valid) for index in range(3)],
    }


def write_json(path: Path, value: object) -> int:
    content = compact_json(value)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return len(content)


def split(input_path: Path, output_dir: Path, max_detail_bytes: int = MAX_DETAIL_BYTES) -> dict:
    source = json.loads(input_path.read_text(encoding="utf-8"))
    months = source["deal_ymds"]
    by_district = {district["lawd_cd"]: district for district in source["districts"]}
    summary_districts, national_by_month, province_by_month = [], defaultdict(list), defaultdict(lambda: defaultdict(list))
    details_dir = output_dir / "districts"
    files = []
    for code, district in sorted(by_district.items()):
        by_month = defaultdict(list)
        for trade in district["trades"]:
            by_month[trade["deal_date"][:7].replace("-", "")].append(trade)
        detail_files = []
        payload = {key: district[key] for key in ("lawd_cd", "province_code", "province", "district", "full_name")}
        payload.update({"deal_ymds": months, "trades": district["trades"]})
        encoded = compact_json(payload)
        if len(encoded) <= max_detail_bytes:
            name = f"{code}.json"; write_json(details_dir / name, payload); detail_files.append(name); files.append(details_dir / name)
        else:
            for month in months:
                month_payload = {key: district[key] for key in ("lawd_cd", "province_code", "province", "district", "full_name")}
                month_payload.update({"deal_ymds": [month], "trades": by_month[month]})
                name = f"{code}-{month}.json"; write_json(details_dir / name, month_payload); detail_files.append(name); files.append(details_dir / name)
        monthly = []
        for month in months:
            trades = by_month[month]
            monthly.append({"month": month, **aggregate(trades)})
            national_by_month[month].extend(trades)
            province_by_month[district["province_code"]][month].extend(trades)
        summary_districts.append({key: district[key] for key in ("lawd_cd", "province_code", "province", "district", "full_name")} | {"collection_status": district.get("collection_status", "complete"), "detail_files": detail_files, "months": monthly})
    summary = {
        "schema_version": 2, "layout": "summary + lazy per-sigungu details; reserve data/districts/<lawd_cd>*.json for future complex/coordinate files",
        "source": source["source"], "scope": source["scope"], "collection_status": source["collection_status"], "deal_ymds": months, "deal_ymd": months[-1], "collected_at": source["merged_at"],
        "district_count": source["district_count"], "count": source["count"], "districts": summary_districts,
        "national": [{"month": month, **aggregate(national_by_month[month])} for month in months],
        "provinces": [{"province_code": code, "province": next(d["province"] for d in summary_districts if d["province_code"] == code), "months": [{"month": month, **aggregate(trades)} for month, trades in sorted(values.items())]} for code, values in sorted(province_by_month.items())],
    }
    summary_size = write_json(output_dir / "summary.json", summary)
    sizes = {str(path.relative_to(output_dir)): path.stat().st_size for path in [output_dir / "summary.json", *files]}
    return {"summary_size": summary_size, "file_count": len(sizes), "total_size": sum(sizes.values()), "largest_file": max(sizes, key=sizes.get), "largest_size": max(sizes.values()), "split_files": sum("-" in Path(name).stem for name in sizes), "months": months}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("data/molit_apt_trade_nationwide_202605_202610.json"))
    parser.add_argument("--output-dir", type=Path, default=Path("data"))
    parser.add_argument("--max-detail-bytes", type=int, default=MAX_DETAIL_BYTES)
    args = parser.parse_args()
    print(json.dumps(split(args.input, args.output_dir, args.max_detail_bytes), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
