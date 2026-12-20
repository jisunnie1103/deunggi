#!/bin/zsh
# 전국 아파트 전월세 실거래가 수집 → 병합 → 사이트용 파일 분할
# 준비: 공공데이터포털에서 '국토교통부_아파트 전월세 실거래가 자료' 활용신청 승인
#       (.env 의 MOLIT_SERVICE_KEY 를 그대로 씀. 같은 계정이면 키가 같음)
cd "${0:A:h}" || exit 1
printf '전국 아파트 전월세 수집 · 기간 (예: 202606..202611): '
read months
python3 -m collector.fetch_nationwide --kind rent --months "$months" --output-dir data "$@"
result=$?
if [[ "$result" -eq 0 ]]; then
  first=${months%%..*}; last=${months##*..}
  python3 -m collector.split_rent_data --input "data/molit_apt_rent_nationwide_${first}_${last}.json" --output-dir data
  result=$?
fi
if [[ "$result" -eq 0 ]]; then
  printf '\n전월세 수집 완료. 브라우저에서 전세·월세 탭을 새로고침하면 반영됩니다.\n'
  printf 'GitHub 반영: data/rent 폴더(summary-jeonse.json, summary-wolse.json, districts/)만 올리면 됩니다.\n'
else
  printf '\n전월세 수집이 완료되지 않았습니다. 위 오류를 확인해주세요. (인증 오류 30이면 활용신청 승인 대기 중)\n'
fi
printf '\n종료하려면 Enter를 누르세요.\n'
read
exit "$result"
