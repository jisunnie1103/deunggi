"""월간 자동 업데이트의 진행 상태를 GitHub Actions 출력(key=value)으로 알려준다.

  python3 -m collector.window_status published --months 202606..202611 [--data-dir data]
      이미 사이트 데이터(data/summary.json)가 이 기간으로 발행되어 있으면 done=true
  python3 -m collector.window_status progress --months 202606..202611 [--data-dir data]
      매매·전월세 모든 월의 체크포인트가 모든 시·군·구를 끝냈으면 complete=true (미완 목록도 출력)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from collector.fetch_nationwide import KINDS, expand_months


def is_published(data_dir: Path, months: list[str]) -> bool:
    summary = data_dir / "summary.json"
    if not summary.exists():
        return False
    try:
        value = json.loads(summary.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return value.get("collection_status") == "complete" and value.get("deal_ymds") == months


def checkpoint_progress(checkpoint: Path, month: str) -> tuple[int, int]:
    """(완료한 시·군·구 수, 전체 시·군·구 수). 체크포인트가 없거나 전체 수를 모르면 (0, 0)."""
    if not checkpoint.exists():
        return 0, 0
    try:
        value = json.loads(checkpoint.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0, 0
    if value.get("deal_ymd") != month:
        return 0, 0
    done = sum(d.get("collection_status") == "complete" for d in value.get("districts", {}).values())
    return done, int(value.get("district_total") or 0)


def progress(data_dir: Path, months: list[str]) -> tuple[bool, list[str]]:
    lines, complete = [], True
    for kind, spec in KINDS.items():
        for month in months:
            done, total = checkpoint_progress(data_dir / "checkpoints" / spec["checkpoint"].format(month=month), month)
            ok = total > 0 and done == total
            complete = complete and ok
            lines.append(f"{kind} {month}: {done}/{total or '?'}{'' if ok else '  (미완)'}")
    return complete, lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("published", "progress"))
    parser.add_argument("--months", required=True)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    args = parser.parse_args()
    months = expand_months(args.months)
    if args.command == "published":
        print(f"done={'true' if is_published(args.data_dir, months) else 'false'}")
        return
    complete, lines = progress(args.data_dir, months)
    for line in lines:
        print(line, file=sys.stderr)
    print(f"complete={'true' if complete else 'false'}")


if __name__ == "__main__":
    main()
