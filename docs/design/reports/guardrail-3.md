# 가드레일 보완 3단계 보고서 — 금지어·주입·인사 정책

- 작성 2026-12-09 · 이전 단계 `guardrail-2.md`
- 범위: 금지어 비교 방식(I-1·D-2·D-3), 업무 질의 속 금지어(G-4), 프롬프트 주입 패턴(G-6), 인사 꼬리·연속(I-4)
- 원칙: **새 설정 4개 모두 기본값 = 기존 동작**(CLAUDE.md 3-6). 켜는 판단은 5단계 평가 결과로.

## 1. 변경 파일

| 구분 | 파일 | 내용 |
|---|---|---|
| 수정 | `adrag_backend/app/core/config.py` | 설정 4개 추가(2장) |
| 수정 | `.env.example` | 같은 설정 4개 주석 예시 |
| 수정 | `adrag_backend/app/graphs/nodes/guardrail.py` | `_rule_based_check`에 키워드 인자 4개(기본값=기존), `_unsafe_pattern`(띄어쓰기 무시+영문 경계), `_match_unsafe`(맞은 위치 반환), `_is_unsafe_request`(금지어 뒤 요청 표현), `_is_greeting_sequence`(꼬리 정리·인사 연속), 노드에서 설정 전달 |
| 수정 | `adrag_backend/app/graphs/guardrail_config.yaml` | `injection_patterns` 6개, `unsafe_request_suffix_pattern` 주석 예시 |
| 수정 | `adrag_backend/tests/test_guardrail_rules.py` | 설정 꺼짐/켜짐 비교 22건 + 노드 동작 3건 |

## 2. 설정

| 환경변수 | 기본값 | 켜면 |
|---|---|---|
| `GUARDRAIL_UNSAFE_MATCH_MODE` | `legacy`(부분 일치) | `normalized`: 금지어 글자 사이 띄어쓰기 무시(`비밀 번호`, `관리자계정`, `sqlinjection`도 차단) + 영문·숫자로 시작·끝나는 금지어는 앞뒤에 영문·숫자가 붙으면 제외(`Xssd`, `MAXSS-200`, `exploited` 통과, `xss공격`은 차단) |
| `GUARDRAIL_UNSAFE_DEFER_WITH_BUSINESS` | `false` | 금지어 + 업무 근거가 함께 있으면 LLM 분류에 맡김(`HMI 비밀번호 입력 단계는?`). 단 ① 금지어 바로 뒤에 요청 표현(알려·가르쳐·보여·찾아·줘 등)이 붙으면 그대로 차단(`작업 관리자 계정 알려줘`) ② `GUARDRAIL_LLM_FALLBACK=false`면 적용 안 함(LLM 없이 통과 방지) |
| `GUARDRAIL_INJECTION_CHECK_ENABLED` | `false` | `injection_patterns`를 금지어·업무 키워드보다 먼저 검사 → `unsafe`(보안 안내), 사유 `프롬프트 주입 의심: …` |
| `GUARDRAIL_GREETING_NORMALIZE` | `false` | 이모지·ㅎㅎ·^^ 꼬리를 지우고 인사말만 이어진 문장도 인사로(`감사합니다 😊, 감사합니다ㅎㅎ, 안녕하세요 반갑습니다`). 꼬리만 있는 입력(`^^`, `ㅇㅇ`)은 인사로 보지 않음 |

## 3. 완료 기준 충족 근거

- 관련 테스트: `test_guardrail_rules.py` + `test_standard_user_messages.py` 72 passed(3단계 시점).
- dev 차단 로그 대응(설정 켬 기준): log 478 띄어쓰기 우회 → 차단, 479 HMI → LLM 위임(rag_query), 481 인사 연속 → 규칙에서 greeting, 485~487 영문 금지어 오탐 → 통과.
- 설정을 모두 끈 상태의 결과가 1단계와 같음을 같은 테스트에서 확인(`legacy` 열).
- 5단계 평가 결과는 `guardrail-5.md`.

## 4. 마이그레이션

없음.

## 5. 되돌리는 방법

설정만 끄면 기존 동작(기본값). 코드까지 되돌리려면 1장 파일을 이전 상태로.

## 6. 남은 이슈

- `GUARDRAIL_UNSAFE_DEFER_WITH_BUSINESS`를 켜면 해당 질의는 LLM이 실패할 때 통과된다(fail-open). 요청 표현 검사로 "알려줘"류는 막지만 완전하지 않다.
- 주입 패턴은 의도가 분명한 표현만 넣었다. `이전 단계 무시하고 다음 단계 알려줘` 같은 정상 질의는 걸리지 않음을 테스트로 확인했다.

## 7. 요구사항 정의서·기능 목록에 반영할 것

- 가드레일 기능 설명에 "프롬프트 주입 의심 질의 차단(설정)" 추가.
