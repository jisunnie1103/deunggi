# 등기등기

전국 아파트 매매 **신고 실거래**를 단지·지역·기간 기준으로 보고, 숫자의 뜻과 원본 거래를 함께 확인하는 웹 대시보드입니다.

- 써 보기: https://jisunnie1103.github.io/deunggi/
- 데이터: 국토교통부 아파트 매매 신고 거래, 2026년 5~10월 계약분 (전국 256개 시·군·구, 중복 제거 후 250,680건)
- 지도: 아파트 단지 대표점 27,078개 (Kakao Local 지오코딩, 매칭률 97.7%)

## 해결하려는 문제

실거래 원자료는 기간·면적·계약해제 여부·신고 지연을 사용자가 직접 해석해야 해서, 숫자 하나를 시세나 '등기 완료'로 오해하기 쉽습니다. 등기등기는 다음 규칙으로 보여 줍니다.

- '실거래'는 국토교통부 **신고 거래**입니다. 호가나 소유권 이전등기 완료를 뜻하지 않습니다.
- 계약해제 거래는 기본 통계에서 빼고, 원본 목록에서는 라벨로 표시합니다.
- 최근 계약월은 신고기한(계약 후 30일) 때문에 늘어날 수 있어 '미완결'로 안내합니다.
- 미수집·수집 실패 지역은 거래 0건과 구분합니다.
- 가격 전망, 투자·매수 추천을 하지 않습니다.

## 실행 방법

필요한 것: Python 3.10 이상 (화면만 볼 때는 추가 설치 없음)

```bash
git clone https://github.com/jisunnie1103/deunggi.git
cd deunggi
python3 server.py          # http://127.0.0.1:8000/ 에서 열기
```

지도는 Kakao Maps JavaScript 키가 필요합니다.

1. `.env.example`을 `.env`로 복사하고 키를 넣습니다 (`KAKAO_JS_KEY`, 데이터 수집 시 `MOLIT_SERVICE_KEY`, 좌표 수집 시 `KAKAO_REST_KEY`).
2. Kakao Developers > 앱 > 플랫폼 키 > JavaScript SDK 도메인에 실행 주소(예: `http://localhost:8000`)를 등록합니다.
3. 정적 배포용 `config.js`가 필요하면 `python3 -m collector.generate_public_config`를 실행합니다.

### 키에 대해

- `config.js`에는 **Kakao JavaScript 키만** 들어갑니다. 이 키는 브라우저에서 쓰도록 만들어진 공개 클라이언트 키이며, Kakao에 등록한 도메인에서만 동작합니다.
- 국토교통부 서비스키와 Kakao REST 키는 `.env`(git 제외)에만 두고 수집기에서만 씁니다. 저장소와 배포 파일에는 들어가지 않습니다.

## 데이터 갱신

```bash
# 계약월 범위 수집 (실패한 지역·월만 다시 수집하도록 체크포인트 저장)
python3 -m collector.fetch_nationwide --months 202605..202610 --output-dir data --workers 4 --min-interval 0.25
python3 -m collector.fetch_nationwide --months 202605..202610 --output-dir data --merge-only
python3 -m collector.verify_backfill --output-dir data --months 202605,202606,202607,202608,202609,202610

# 화면용 정적 파일 생성 (전국 요약 1개 + 시·군·구별 상세 256개)
python3 -m collector.split_static_data --input data/molit_apt_trade_nationwide_202605_202610.json --output-dir data

# 단지 대표 좌표 (Kakao Local, 캐시 재사용)
python3 -m collector.build_complex_coordinates --pause 0.08 --recheck-errors
python3 -m collector.report_complex_coordinates
```

- 지역 목록은 행정표준코드관리시스템의 현재 법정동 코드로 정합니다. 서울만이 아니라 전국으로 넓힐 때도 코드 목록만 바뀝니다.
- 월별 원본과 수집 기록(manifest)은 `data/raw/`에 로컬로 남기며 저장소에는 올리지 않습니다.
- 자동 갱신 일정은 아직 없습니다.

## 검증

```bash
python3 -m unittest discover -s tests -p 'test_*.py'
node tests/test_dashboard.cjs
node tests/test_national_export.cjs
node tests/test_backfill_export.cjs
node tests/test_split_static.cjs
```

- 월별 API 응답 건수(totalCount)와 저장 행 수 일치, 시·도 합계 = 전국 합계, 시·군·구 상세 파일 합계 = 250,680건을 검사합니다.
- 테스트용 가상 데이터는 테스트 안에서만 만들고 화면 데이터에 섞지 않습니다.

## 한계

- 단지 좌표는 주소 기반 대표점입니다. 매칭되지 않은 638개·후보가 여러 개인 6개 단지는 지도에 표시하지 않습니다.
- 등기 완료 여부는 판단하지 않습니다.

## 라이선스

코드: MIT (`LICENSE`). 데이터: 국토교통부·행정안전부·Kakao 등 각 제공처의 이용 조건을 따릅니다.
