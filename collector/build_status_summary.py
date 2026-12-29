"""Pre-aggregate nationwide cancellation / missing-registry figures for the status screen.

Reads only the published static files (data/summary.json + data/districts/<code>*.json) so the
result always agrees with what the site shows, and writes data/status.json.
"""
from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from collector.split_static_data import cancelled, write_json

PENDING_DAYS = 90


def area_bucket(area: float) -> int:
    return 0 if area < 60 else 1 if area < 85 else 2


def build(data_dir: Path) -> dict:
    summary = json.loads((data_dir / "summary.json").read_text(encoding="utf-8"))
    collected = datetime.fromisoformat(summary["collected_at"]).astimezone(timezone(timedelta(hours=9))).date()
    cutoff = (collected - timedelta(days=PENDING_DAYS)).isoformat()
    cancels, pending, totals = [], {}, {}
    for district in summary["districts"]:
        code = district["lawd_cd"]
        trades = []
        for name in district["detail_files"]:
            trades.extend(json.loads((data_dir / "districts" / name).read_text(encoding="utf-8"))["trades"])
        by_complex = {}
        for t in trades:
            months = by_complex.setdefault((t["apartment_name"], t.get("dong") or ""), {})
            months.setdefault(t["deal_date"][:7].replace("-", ""), [0, 0, 0])[area_bucket(t["area_sqm"])] += 1
        for t in trades:
            month = t["deal_date"][:7].replace("-", "")
            if cancelled(t):
                key = (t["apartment_name"], t.get("dong") or "")
                cancels.append([code, key[0], key[1], t["deal_date"], t.get("cancellation_date"), t["price_krw"], t["area_sqm"], t.get("brokerage_type")])
                totals[f"{code}|{key[0]}|{key[1]}"] = by_complex[key]
            elif not t.get("registry_date") and t["deal_date"] <= cutoff:
                pending.setdefault(month, {}).setdefault(code, [0, 0, 0])[area_bucket(t["area_sqm"])] += 1
    return {"collected_at": summary["collected_at"], "deal_ymds": summary["deal_ymds"], "pending_days": PENDING_DAYS,
            "pending_cutoff": cutoff, "cancel_fields": ["lawd_cd", "apartment_name", "dong", "deal_date", "cancellation_date", "price_krw", "area_sqm", "brokerage_type"],
            "cancels": cancels, "complex_totals": totals, "pending": pending}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    args = parser.parse_args()
    result = build(args.data_dir)
    size = write_json(args.data_dir / "status.json", result)
    print(json.dumps({"cancels": len(result["cancels"]), "pending": sum(sum(v) for m in result["pending"].values() for v in m.values()), "cutoff": result["pending_cutoff"], "size": size}, ensure_ascii=False))


if __name__ == "__main__":
    main()
