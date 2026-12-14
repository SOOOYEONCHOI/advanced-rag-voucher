# 가드레일 보완 4단계 보고서 — 문서 어휘 통과·약한 업무 키워드

- 작성 2026-12-09 · 이전 단계 `guardrail-3.md`
- 범위: 등록 문서 어휘 기반 통과(G-3), 일반 업무 키워드 축소(D-1 결정: 문서 어휘 통과를 넣은 뒤 `순서`·`단계`·`모델`만)
- 원칙: 새 설정 기본값 = 기존 동작.

## 1. 변경 파일

| 구분 | 파일 | 내용 |
|---|---|---|
| 신규 | `adrag_backend/app/graphs/guardrail_vocab.py` | 어휘 로더: `tb_documents.product_model`(ready·미삭제)에서 영문+숫자 코드 4자 이상·한글 3자 이상 추출 + 검색 사전(약어·복합어·별칭). TTL 캐시, DB 실패 시 사전 용어만. 영문 용어는 앞뒤 영문·숫자 경계로 비교 |
| 수정 | `adrag_backend/app/graphs/nodes/guardrail.py` | `_match_business`가 업무 근거 문구 반환(업무 키워드 / 문서 어휘), `weak_strict`, 노드에서 설정이 켜졌을 때만 어휘 로드. 5단계에서 간섭 버그 수정(약한 키워드도 LLM 위임 근거로는 인정) |
| 수정 | `adrag_backend/app/core/config.py`, `.env.example` | 설정 3개 |
| 수정 | `adrag_backend/app/graphs/guardrail_config.yaml` | `weak_rag_keywords: [순서, 단계, 모델]`(rag_keywords에도 그대로 둠) |
| 수정 | `adrag_backend/tests/test_guardrail_rules.py` | 어휘 추출·경계·캐시·DB 실패, 설정 비교 6건, 노드 로드 조건, 간섭 회귀 1건 |

## 2. 설정

| 환경변수 | 기본값 | 켜면 |
|---|---|---|
| `GUARDRAIL_CORPUS_VOCAB_ENABLED` | `false` | 질의에 문서 어휘가 있으면 규칙 단계에서 통과(사유 `문서 어휘 포함: s2802916`) |
| `GUARDRAIL_CORPUS_VOCAB_TTL_SEC` | `300` | 어휘 캐시 유지 시간(초). 새 문서 등록 후 이 시간 안에 반영 |
| `GUARDRAIL_WEAK_KEYWORDS_STRICT` | `false` | `순서`·`단계`·`모델` 단독으로는 바로 통과하지 않고 LLM 분류로. 다른 업무 키워드·문서 어휘가 함께 있으면 통과 |

## 3. 완료 기준 충족 근거

- dev 어휘: 87개(모델 코드 S28xxxxx 등 + 검색 사전 용어). `S2802916 브라켓`, `중처법 처벌 기준`이 LLM 없이 통과.
- 관련 테스트: `test_guardrail_rules.py` + `test_standard_user_messages.py` 84 passed(간섭 수정 후).
- 전체 회귀(1~4단계 반영, 간섭 수정 전): **875 passed / 36 failed / 29 skipped / 14 errors**, 기준선 대비 신규 실패 0(26분 32초). 간섭 수정은 `guardrail.py` 조건 한 줄 + 테스트 1건이라 관련 테스트로 확인.
- 설정 조합 평가는 `guardrail-5.md`.

## 4. 마이그레이션

없음(기존 `tb_documents.product_model` 조회만).

## 5. 되돌리는 방법

설정 끄기(기본값). 코드는 1장 파일을 되돌리고 `guardrail_vocab.py` 삭제.

## 6. 남은 이슈

- 어휘는 전체 문서 기준이다(사용자 권한 구분 없음). 통과 여부에만 쓰고 답변·출처·로그 화면의 사용자 응답에 어휘를 노출하지 않으므로 권한 규칙(CLAUDE.md 3-8)에 저촉되지 않는다고 판단했다. 관리자 질의 로그의 판별 사유에는 어휘가 남는다.
- 어휘 출처를 넓히려면(부품명·시트명 등 Qdrant 페이로드) 별도 작업. 1차는 모델명 + 검색 사전만.
- `주식 작업 추천해줘`처럼 `작업`이 들어간 범위 밖 질문은 여전히 통과한다(D-1 범위 밖). 축소 대상을 늘릴지는 운영 로그를 보고 결정.
- `GUARDRAIL_WEAK_KEYWORDS_STRICT=true`면 `다음 단계는?` 같은 짧은 후속 질문이 LLM 분류(약 100~500ms)를 거친다. 평가에서는 모두 정상 통과.

## 7. 요구사항 정의서·기능 목록에 반영할 것

- 가드레일 기능 설명에 "등록 문서 모델명·검색 사전 용어 기반 업무 질의 판별(설정)" 추가.
