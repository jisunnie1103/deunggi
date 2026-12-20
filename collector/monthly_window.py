"""월간 자동 업데이트의 수집 기간을 정한다.

인자가 비어 있으면 '지난달까지 최근 6개월' (예: 2027-01-05 실행 → 202607..202612).
GitHub Actions 출력 형식(key=value)으로 months, first, last 를 출력한다.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone

from collector.fetch_nationwide import expand_months

WINDOW = 6


def default_window(today) -> str:
    index = today.year * 12 + today.month - 1 - 1  # 지난달
    first = index - (WINDOW - 1)
    fmt = lambda i: f"{i // 12:04d}{i % 12 + 1:02d}"
    return f"{fmt(first)}..{fmt(index)}"


def main() -> None:
    value = (sys.argv[1] if len(sys.argv) > 1 else "").strip()
    if not value:
        value = default_window(datetime.now(timezone(timedelta(hours=9))).date())
    months = expand_months(value)
    print(f"months={value}\nfirst={months[0]}\nlast={months[-1]}")


if __name__ == "__main__":
    main()
