---
name: full-security-audit
description: Use when asked for a whole-project security review, vulnerability assessment, 보안 점검, 보안 취약점 도출, 모의해킹 사전 점검, or security audit of this RAG chatbot (FastAPI backend, Vue frontend, nginx/ALB deploy, LangGraph RAG) — not only the current diff. Also use when re-checking a past revision for vulnerabilities or verifying that earlier security findings are fixed.
---

# 전체 보안 점검 (full-security-audit)

## 원칙

- **점검 결과는 증거로 판정한다.** 각 항목은 `파일:줄`, 실행한 명령, 응답 헤더 같은 근거가 있어야 "확인됨"이다. 근거 없이 추정한 것은 "추정"으로 표시한다.
- **"보이지 않음"은 "막힘"이 아니다.** 메뉴 주석 처리, 버튼 숨김, 프론트 라우트 가드, CSP `Report-Only`, 예제 코드의 안내 문구는 통제가 아니다. 서버 쪽 차단이 있어야 막힌 것으로 판정한다.
- **경로 전체를 따라간다.** 브라우저 → ALB → nginx → 백엔드 → DB·Qdrant → 응답까지 한 요청이 지나는 모든 층에서 통제를 확인한다. 한 층만 보고 판정하지 않는다.
- **프로젝트 규칙을 지킨다.** 외부 AI API·클라우드 분석기로 코드를 보내지 않는다(CLAUDE.md 규칙 7). 운영 서버·운영 DB에 접속하지 않는다. 보고서에 비밀번호·키·내부 IP 실제 값을 쓰지 않고 "사설 IP 하드코딩"처럼 종류만 쓴다.
- **보고만 한다.** 수정은 사용자가 항목을 승인한 뒤 진행한다. `excel_ingest`, `docling-parser`는 점검만 한다.

## 시작 전 확인

1. **대상 리비전**: 기본은 현재 작업 폴더다. 과거 리비전을 점검하라는 요청이면 `git worktree add <스크래치 경로> <커밋>`으로 따로 꺼내서 점검하고, 작업 폴더는 건드리지 않는다.
2. **범위**: `deploy/`(운영 설정), `docling-parser`, 개발 도구 설정(`.claude/`, `.agents/`, `skills-lock.json`, `.serena/`, MCP 설정)을 포함할지 사용자에게 묻는다. 답이 없으면 전부 포함한다.
3. **도구**: 설치된 도구만 쓴다. 설치가 필요하면 목록을 보여 주고 승인을 받는다. 도구가 없어도 4단계 직접 점검은 반드시 한다.

## 진행 순서

### 1단계: 자산 목록 작성

다음 표를 먼저 만든다. 이 표가 이후 모든 점검의 기준이다.

- **백엔드 라우트 전수 목록**: 경로, 메서드, 인증 의존성(없음/선택/필수), 역할 조건, 소유권·컬렉션 권한 검사 위치. `include_router` prefix까지 합쳐 실제 경로로 적는다.
- **프론트 라우트 전수 목록**: 라우터에 등록된 경로 전부와 각 경로의 가드(`meta`, `beforeEach`), 그리고 그 화면이 호출하는 API. 메뉴에 노출되는지 여부는 별도 열로 적는다.
- **배포 경로**: ALB·nginx `server`/`location` 블록별 역할, TLS 종료 위치, 프록시 대상.
- **외부 호출 지점**: LLM·임베딩·리랭커·음성 서버·평가 Judge 등 백엔드가 호출하는 모든 주소.

### 2단계: 자동 도구 (있는 것만)

| 대상 | 도구 |
|---|---|
| Python 코드 | `semgrep --config <로컬 규칙>`, `bandit -r adrag_backend/app` |
| 의존성 | `pip-audit -r adrag_backend/requirements.txt`, `npm audit` (adrag_frontend) |
| 비밀값 | `gitleaks detect` (이력 포함), 빌드 결과 `dist/`도 검사 |
| 컨테이너·설정 | `trivy config .`, `trivy fs .` |
| 개발 도구 | Cisco `skill-scanner`·`mcp-scanner` — 정적(YARA) 분석기만. LLM·클라우드 분석기 금지 |

자동 도구의 결과는 그대로 옮기지 않는다. 직접 열어 보고 오탐을 걸러 낸 뒤 4단계 항목에 합친다.

### 3단계: 직접 점검

`checklist.md`의 영역 A~H를 **모두** 점검한다. 영역마다 "해당 없음"이라도 근거를 한 줄 적는다. 영역을 건너뛰지 않는다.

### 4단계: 보고서

`docs/design/reports/security-review-<YYYYMMDD>.md`에 쓴다. 형식은 아래를 따른다.

```markdown
# 보안 점검 결과 (<대상 리비전>, <날짜>)

## 요약
| 번호 | 제목 | 심각도 | 상태 | 영역 |

## 1. <제목>
- 심각도: 높음 / 중간 / 낮음 / 참고
- 상태: 확인됨 / 추정 / 이미 수정됨
- 문제점: 무엇이 어떤 조건에서 위험한지 2~3줄
- 근거: `파일:줄`, 실행한 명령과 결과
- 영향: 공격자가 할 수 있는 일
- 조치안: 구체적인 수정 방법
- 확인 방법: 수정 후 재확인할 명령이나 테스트

## 점검했지만 문제없음
영역별로 확인한 내용과 근거 한 줄씩

## 남은 확인 사항
운영 환경에서만 확인할 수 있는 것(ALB 설정, 실제 응답 헤더 등) — 사용자가 실행할 명령으로 적는다
```

## 흔한 실수

| 실수 | 바로잡기 |
|---|---|
| 메뉴가 주석 처리되어 있어 "노출 안 됨"으로 판정 | 프론트 라우트 목록과 서버 API 권한을 직접 대조한다 |
| CSP 헤더 문자열이 있어 "설정됨"으로 판정 | 헤더 이름이 `-Report-Only`면 차단하지 않는다. `unsafe-inline` 여부도 본다 |
| `server` 블록에 `add_header`가 있어 "적용됨"으로 판정 | 하위 `location`에 `add_header`가 하나라도 있으면 상위 헤더가 상속되지 않는다 |
| DOMPurify를 쓰니 XSS 안전으로 판정 | 정제 **이후**에 문자열을 다시 붙이거나 인라인 이벤트를 넣는 코드가 있는지 본다 |
| 가입 API가 없으니 외부인 접근 불가로 판정 | 비로그인 요청을 익명으로 통과시키는 분기와 자기 권한을 바꾸는 API를 따로 찾는다 |
| 안내 문구만 있으니 비밀값 노출 아님으로 판정 | 그 예제에 실제 값을 넣어 배포하면 브라우저에서 보이는 구조인지를 판정한다 |
| 자동 도구 결과만으로 보고 | 직접 점검 영역 A~H를 빠짐없이 기록한다 |
