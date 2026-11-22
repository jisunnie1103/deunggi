#!/bin/zsh
cd "${0:A:h}" || exit 1
printf '전국 아파트 실거래가 수집 · 계약월 (예: 202610): '
read trade_month
python3 -m collector.fetch_nationwide --deal-ymd "$trade_month" --output-dir data "$@"
result=$?
if [[ "$result" -eq 0 ]]; then
  printf '\n전국 수집 완료. 브라우저를 새로고침하면 반영됩니다.\n'
  printf 'GitHub 반영: data 폴더의 molit_apt_trade_nationwide.json 및 .js 업로드\n'
else
  printf '\n전국 수집이 완료되지 않았습니다. 위에 표시된 오류/수집 결과를 확인해주세요.\n'
fi
printf '\n종료하려면 Enter를 누르세요.\n'
read
exit "$result"
