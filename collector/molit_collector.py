"""국토교통부 아파트 매매 실거래가 OpenAPI 수집기."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date
import threading
import time
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen
from xml.etree import ElementTree as ET

ENDPOINT = "https://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev"


class MolitRequestError(RuntimeError):
    """A retryable transport or result-code failure."""


class MolitQuotaExceeded(RuntimeError):
    """data.go.kr result code 22: stop rather than masking a daily quota block."""


@dataclass
class RequestStats:
    api_calls: int = 0
    retries: int = 0
    http_errors: Counter = field(default_factory=Counter)
    result_codes: Counter = field(default_factory=Counter)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def snapshot(self) -> dict:
        with self.lock:
            return {"api_calls": self.api_calls, "retries": self.retries,
                    "http_errors": dict(self.http_errors),
                    "result_codes": dict(self.result_codes)}


class GlobalRateLimiter:
    """One monotonic request schedule shared by all district worker threads."""
    def __init__(self, min_interval: float = 0.25):
        self.min_interval = min_interval
        self.next_allowed = 0.0
        self.lock = threading.Lock()

    def wait(self) -> None:
        with self.lock:
            now = time.monotonic()
            scheduled = max(now, self.next_allowed)
            self.next_allowed = scheduled + self.min_interval
        delay = scheduled - now
        if delay > 0:
            time.sleep(delay)

    def cool_down(self, seconds: float) -> None:
        with self.lock:
            self.next_allowed = max(self.next_allowed, time.monotonic() + seconds)


@dataclass
class MolitApartmentTradeCollector:
    service_key: str
    fetch_bytes: Callable[[str], bytes] | None = None
    rate_limiter: GlobalRateLimiter | None = None
    stats: RequestStats = field(default_factory=RequestStats)
    max_attempts: int = 4

    def fetch_month(self, *, lawd_cd: str, deal_ymd: str) -> tuple[list[dict], dict]:
        """Fetch one municipality/month, retaining declared total and page metadata."""
        self._validate(lawd_cd, deal_ymd)
        page, trades, total_count, page_count = 1, [], None, 0
        while total_count is None or len(trades) < total_count:
            root = self._fetch_xml(self._url(lawd_cd, deal_ymd, page))
            body = root.find("body")
            if body is None:
                raise RuntimeError("MOLIT response body missing")
            items = body.find("items")
            records = [] if items is None else list(items.findall("item"))
            trades.extend(self._normalize(item, lawd_cd) for item in records)
            total_count = self._int(self._text(body, "totalCount"))
            page_count += 1
            if not records:
                if len(trades) < total_count:
                    raise RuntimeError("Incomplete MOLIT pagination")
                break
            page += 1
        if len(trades) != total_count:
            raise RuntimeError(f"MOLIT rows ({len(trades)}) != declared totalCount ({total_count})")
        return trades, {"declared_total_count": total_count, "rows": len(trades), "pages": page_count}

    def _fetch_xml(self, url: str) -> ET.Element:
        last_error = None
        for attempt in range(self.max_attempts):
            if self.rate_limiter:
                self.rate_limiter.wait()
            with self.stats.lock:
                self.stats.api_calls += 1
            try:
                root = ET.fromstring(self._fetch(url))
                code = self._text(root, "header/resultCode")
                if code and code != "000":
                    with self.stats.lock:
                        self.stats.result_codes[code] += 1
                    message = self._text(root, "header/resultMsg")
                    if code == "22":
                        raise MolitQuotaExceeded(f"MOLIT API error 22: {message}")
                    if code == "23":
                        raise MolitRequestError(f"MOLIT API error 23: {message}")
                    raise RuntimeError(f"MOLIT API error {code}: {message}")
                return root
            except MolitQuotaExceeded:
                raise
            except (HTTPError, URLError, TimeoutError, MolitRequestError) as error:
                last_error = error
                status = getattr(error, "code", None)
                with self.stats.lock:
                    if status:
                        self.stats.http_errors[str(status)] += 1
                if attempt + 1 == self.max_attempts:
                    break
                delay = 2 ** attempt
                with self.stats.lock:
                    self.stats.retries += 1
                if self.rate_limiter:
                    self.rate_limiter.cool_down(delay)
                time.sleep(delay)
        raise MolitRequestError(f"MOLIT request exhausted after {self.max_attempts} attempts: {last_error}")

    def _url(self, lawd_cd: str, deal_ymd: str, page: int) -> str:
        return f"{ENDPOINT}?{urlencode({'serviceKey': self.service_key, 'LAWD_CD': lawd_cd, 'DEAL_YMD': deal_ymd, 'numOfRows': 1000, 'pageNo': page})}"

    def _fetch(self, url: str) -> bytes:
        if self.fetch_bytes:
            return self.fetch_bytes(url)
        with urlopen(url, timeout=30) as response:  # nosec B310: fixed government endpoint
            return response.read()

    @staticmethod
    def _validate(lawd_cd: str, deal_ymd: str) -> None:
        if not (lawd_cd.isdigit() and len(lawd_cd) == 5):
            raise ValueError("lawd_cd must be a five-digit legal district code")
        if not (deal_ymd.isdigit() and len(deal_ymd) == 6):
            raise ValueError("deal_ymd must be YYYYMM")

    @staticmethod
    def _text(parent: ET.Element, name: str) -> str:
        node = parent.find(name)
        return "" if node is None or node.text is None else node.text.strip()

    @classmethod
    def _int(cls, value: str) -> int:
        return int(value.replace(",", "")) if value else 0

    @classmethod
    def _normalize(cls, item: ET.Element, lawd_cd: str) -> dict:
        year, month, day = (cls._int(cls._text(item, key)) for key in ("dealYear", "dealMonth", "dealDay"))
        return {"lawd_cd": lawd_cd, "apartment_name": cls._text(item, "aptNm"), "deal_date": date(year, month, day).isoformat(),
                "price_krw": cls._int(cls._text(item, "dealAmount")) * 10_000, "area_sqm": float(cls._text(item, "excluUseAr")),
                "floor": cls._int(cls._text(item, "floor")), "build_year": cls._int(cls._text(item, "buildYear")),
                "dong": cls._text(item, "umdNm"), "jibun": cls._text(item, "jibun"),
                "registry_date": cls._iso_yyyymmdd(cls._text(item, "rgstDate")),
                "cancellation_type": cls._text(item, "cdealType") or None,
                "cancellation_date": cls._iso_yyyymmdd(cls._text(item, "cdealDay")),
                "brokerage_type": cls._text(item, "dealingGbn") or None}

    @staticmethod
    def _iso_yyyymmdd(value: str) -> str | None:
        """Normalize MOLIT dates. rgstDate/cdealDay arrive as 'YY.MM.DD' (e.g. '26.05.30'),
        older fields as 'YYYYMMDD'; also accept 'YYYY.MM.DD' / 'YYYY-MM-DD'."""
        v = (value or "").strip()
        if not v:
            return None
        if len(v) == 8 and v.isdigit():
            y, m, d = v[:4], v[4:6], v[6:]
        else:
            parts = [x for x in v.replace("-", ".").replace("/", ".").split(".") if x.strip()]
            if len(parts) != 3 or not all(x.strip().isdigit() for x in parts):
                return None
            y, m, d = (x.strip() for x in parts)
            if len(y) == 2:
                y = "20" + y
            if len(y) != 4:
                return None
        try:
            return date(int(y), int(m), int(d)).isoformat()
        except ValueError:
            return None