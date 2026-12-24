#!/usr/bin/env bash
# 배포 전 보안 응답 헤더 확인. 사용법: bash check_headers.sh https://<dev 주소>/
# 운영 주소에는 사용자가 직접 실행한다.
set -u

url="${1:-}"
if [ -z "$url" ]; then
  echo "사용법: bash check_headers.sh https://<dev 주소>/" >&2
  exit 2
fi

headers="$(curl -skI --max-time 10 "$url")" || { echo "요청 실패: $url" >&2; exit 2; }

fail=0
check() {
  if printf '%s\n' "$headers" | grep -qiE "^$1:"; then
    echo "[OK]   $2"
  else
    echo "[없음] $2"
    fail=1
  fi
}

check "strict-transport-security"  "Strict-Transport-Security (HSTS)"
check "content-security-policy"    "Content-Security-Policy (Report-Only는 통과 아님)"
check "x-content-type-options"     "X-Content-Type-Options"
check "referrer-policy"            "Referrer-Policy"

# 클릭재킹은 X-Frame-Options 또는 CSP frame-ancestors 중 하나면 된다
if printf '%s\n' "$headers" | grep -qiE "^x-frame-options:|^content-security-policy:.*frame-ancestors"; then
  echo "[OK]   클릭재킹 방지 (X-Frame-Options 또는 frame-ancestors)"
else
  echo "[없음] 클릭재킹 방지 (X-Frame-Options 또는 frame-ancestors)"
  fail=1
fi

if printf '%s\n' "$headers" | grep -qiE "^content-security-policy-report-only:"; then
  echo "[참고] CSP가 Report-Only로만 설정되어 있으면 스크립트 실행을 막지 않는다"
fi

exit $fail
