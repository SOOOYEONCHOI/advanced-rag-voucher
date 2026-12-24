---
name: security-scan
description: 이 저장소의 정해진 범위·제외 목록·판정 기준으로 claude-security 점검을 실행한다. 인자 branch(기본, 현재 브랜치 변경분) 또는 full(배포 전 전체 점검).
argument-hint: "[branch|full]"
disable-model-invocation: true
---

claude-security 플러그인의 `/claude-security` 스킬을 실행한다. 모드는 `$ARGUMENTS`이고, 비어 있으면 `branch`로 본다.

## 모드

- `branch`: 현재 브랜치의 변경분만 점검한다. 강도는 medium.
- `full`: 아래 범위 전체를 점검한다. 강도는 medium.

## 점검 범위 (full)

- `adrag_backend/main.py`, `adrag_backend/app/`
- `adrag_frontend/src/`, `adrag_frontend/vite.config.js`
- `deploy/webwas/etc/nginx/`
- `docker-compose*.yml`, `adrag_backend/Dockerfile*`

## 열지 않는 파일 (두 모드 공통)

실제 비밀값과 원본 문서가 들어 있다. 변경분에 포함되어 있어도 열지 않는다.

- `.env*`, `env.txt`, `adrag_frontend/.env.*`
- `deploy/**/opt/`, `deploy/**/offline/`, `deploy/운영설정_목록.md`
- `*.pdf`, `*.xlsx`, `outputs/`, `*.db`

## 판정 기준

점검을 시작하기 전에 `.claude/skills/full-security-audit/checklist.md`를 읽고 "판정 기준" 절을 적용하라고 `/claude-security`에 함께 전달한다.

## 끝난 뒤

결과 폴더(`CLAUDE-SECURITY-<시각>/`) 경로와 심각도별 건수만 알려 주고 멈춘다. 코드는 고치지 않는다.
