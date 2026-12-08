"""Build resumable apartment-complex coordinates with Kakao Local REST.

The source contains no apartment-complex ID, so the explicit complex key is
lawd_cd|dong|jibun|normalized apartment_name.  Results are cached in a local,
gitignored checkpoint.  Only confirmed results are emitted to static data files;
ambiguous and no-match entries are written to a review list instead of guessed.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/molit_apt_trade_nationwide_202605_202610.json"
CACHE = ROOT / "data/checkpoints/complex_geocode_cache.json"
REVIEW = ROOT / "data/complex_review.json"
OUTPUT = ROOT / "data/districts"
API = "https://dapi.kakao.com"


def compact_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n"


def normalized_name(value: str) -> str:
    return re.sub(r"\s+", "", str(value or "").upper())


def load_env_value(name: str) -> str:
    path = ROOT / ".env"
    if not path.is_file():
        return ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip()
    return ""


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def save(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(compact_json(value), encoding="utf-8")


def make_complexes(source: dict) -> dict[str, dict]:
    complexes: dict[str, dict] = {}
    for district in source["districts"]:
        for trade in district["trades"]:
            key = "|".join((trade["lawd_cd"], trade.get("dong", "").strip(), trade.get("jibun", "").strip(), normalized_name(trade.get("apartment_name", ""))))
            item = complexes.setdefault(key, {
                "complex_key": key, "lawd_cd": trade["lawd_cd"], "province_code": district["province_code"],
                "province": district["province"], "district": district["district"], "full_name": district["full_name"],
                "dong": trade.get("dong", "").strip(), "jibun": trade.get("jibun", "").strip(),
                "apartment_name": trade.get("apartment_name", "").strip(), "normalized_apartment_name": normalized_name(trade.get("apartment_name", "")),
                "trade_count": 0, "latest_trade_date": "", "latest_trade_price": None,
            })
            item["trade_count"] += 1
            if trade["deal_date"] >= item["latest_trade_date"]:
                item["latest_trade_date"] = trade["deal_date"]
                item["latest_trade_price"] = trade["price_krw"]
    return complexes


def address_for(item: dict) -> str:
    return " ".join(part for part in (item["full_name"], item["dong"], item["jibun"]) if part)


def call(key: str, endpoint: str, query: str) -> dict:
    url = API + endpoint + "?" + urllib.parse.urlencode({"query": query, "size": 10})
    request = urllib.request.Request(url, headers={"Authorization": "KakaoAK " + key})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return {"status": response.status, "payload": json.loads(response.read().decode("utf-8"))}
    except urllib.error.HTTPError as error:
        return {"status": error.code, "error": error.read().decode("utf-8", "replace")[:500]}
    except urllib.error.URLError as error:
        return {"status": 0, "error": str(error.reason)}


def doc_matches(item: dict, doc: dict) -> bool:
    text = " ".join((doc.get("address_name", ""), doc.get("road_address_name", ""), doc.get("place_name", "")))
    return item["district"] in text and (not item["dong"] or item["dong"] in text)


def geocode(key: str, item: dict, rest_key: str, pause: float) -> tuple[dict, int, str | None]:
    checked_at = stamp()
    address = address_for(item)
    calls = 0
    response = call(rest_key, "/v2/local/search/address.json", address); calls += 1
    if response["status"] != 200:
        return {"status": "error", "provider": "kakao_local", "match_method": "address", "confidence": "none", "checked_at": checked_at, "error": response.get("error", "HTTP " + str(response["status"]))}, calls, "api_error" if response["status"] else None
    docs = response["payload"].get("documents", [])
    if len(docs) == 1:
        doc = docs[0]
        return {"status": "matched", "lat": float(doc["y"]), "lng": float(doc["x"]), "provider": "kakao_local", "match_method": "address", "confidence": "high", "checked_at": checked_at, "matched_address": doc.get("address_name", "")}, calls, None
    time.sleep(pause)
    query = " ".join(part for part in (item["apartment_name"], item["full_name"], item["dong"], item["jibun"]) if part)
    response = call(rest_key, "/v2/local/search/keyword.json", query); calls += 1
    if response["status"] != 200:
        return {"status": "error", "provider": "kakao_local", "match_method": "keyword", "confidence": "none", "checked_at": checked_at, "error": response.get("error", "HTTP " + str(response["status"]))}, calls, "api_error" if response["status"] else None
    docs = [doc for doc in response["payload"].get("documents", []) if doc_matches(item, doc)]
    if len(docs) == 1:
        doc = docs[0]
        return {"status": "matched", "lat": float(doc["y"]), "lng": float(doc["x"]), "provider": "kakao_local", "match_method": "keyword", "confidence": "medium", "checked_at": checked_at, "matched_address": doc.get("address_name") or doc.get("road_address_name", "")}, calls, None
    return {"status": "ambiguous" if docs else "no_match", "provider": "kakao_local", "match_method": "keyword" if docs else "address_then_keyword", "confidence": "none", "checked_at": checked_at, "candidate_count": len(docs)}, calls, None


def emit(complexes: dict[str, dict], cache: dict, source: dict, calls: int) -> dict:
    by_district: dict[str, list[dict]] = defaultdict(list)
    review = []
    for complex_key, item in sorted(complexes.items()):
        result = cache.get(complex_key, {})
        record = {**item, **{k: result[k] for k in ("lat", "lng", "provider", "match_method", "confidence", "checked_at") if k in result}}
        if result.get("status") == "matched":
            by_district[item["lawd_cd"]].append(record)
        else:
            review.append({**item, "status": result.get("status", "pending"), "provider": result.get("provider", ""), "match_method": result.get("match_method", ""), "confidence": result.get("confidence", ""), "checked_at": result.get("checked_at", ""), "candidate_count": result.get("candidate_count", 0), "error": result.get("error", "")})
    for district in source["districts"]:
        values = by_district[district["lawd_cd"]]
        save(OUTPUT / f"{district['lawd_cd']}-complexes.json", {"schema_version": 1, "lawd_cd": district["lawd_cd"], "province": district["province"], "district": district["district"], "complexes": values})
    save(REVIEW, {"schema_version": 1, "generated_at": stamp(), "complexes": review})
    status = Counter(value.get("status", "pending") for value in cache.values())
    return {"complex_count": len(complexes), "matched": status["matched"], "ambiguous": status["ambiguous"], "no_match": status["no_match"], "errors": status["error"], "pending": len(complexes) - len(cache), "api_calls_total": calls, "review_count": len(review)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=0, help="geocode at most this many uncached complexes")
    parser.add_argument("--pause", type=float, default=0.12, help="seconds between API calls")
    parser.add_argument("--recheck-errors", action="store_true")
    args = parser.parse_args()
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    complexes = make_complexes(source)
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    rest_key = load_env_value("KAKAO_REST_KEY")
    if not rest_key:
        raise SystemExit("ERROR: KAKAO_REST_KEY is absent from local .env; no geocoding requests made.")
    calls = 0
    processed = 0
    for complex_key, item in sorted(complexes.items()):
        existing = cache.get(complex_key)
        if existing and (existing.get("status") != "error" or not args.recheck_errors):
            continue
        if args.limit and processed >= args.limit:
            break
        result, used, fatal = geocode(complex_key, item, rest_key, args.pause)
        calls += used; processed += 1; cache[complex_key] = result
        if fatal:
            save(CACHE, cache)
            print(json.dumps({"fatal": fatal, "api_calls_this_run": calls, "last_result": result, **emit(complexes, cache, source, calls)}, ensure_ascii=False))
            raise SystemExit(2)
        if processed % 25 == 0:
            save(CACHE, cache)
        time.sleep(args.pause)
    save(CACHE, cache)
    print(json.dumps({"processed_this_run": processed, "api_calls_this_run": calls, **emit(complexes, cache, source, calls)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
