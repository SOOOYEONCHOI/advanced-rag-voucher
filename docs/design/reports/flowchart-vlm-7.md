# 흐름도 보강 7단계 — 검색 영향 완화 A안(흐름 청크 질문 의도 필터) 구현 (2026-12-01)

> 이전: `flowchart-vlm-6.md` §4(A/B/C 안) · 결정: 변경로그 D-24 · 관련 ID: R3-4, R4-3, SC-05, UI-05

## 1. 배경과 결정

6단계 dev 확인에서 흐름도 보강을 켜면 판단 노드 이름이 검사 시트 이름과 같은 경우(전장 BOX 사전 검수, Rotor 입고 검수, 출하 검사, 중간 검수) **"○○ 항목" 질문의 문맥 10개 중 4~6개를 흐름 청크가 차지**했고, "전장 BOX 사전 검수 항목" 질문은 실제 검수 항목이 답변에서 빠졌다. 사용자 결정(2026-12-01 "A안 구현")에 따라 **질문 의도로 거르기**를 구현한다. B(판단 청크 삭제)·C(시트당 문맥 상한)는 채택하지 않는다.

## 2. 변경 파일

| 구분 | 파일 | 내용 |
|---|---|---|
| 신규 | `adrag_backend/app/graphs/flow_intent.py` | 흐름 의도 판단·흐름 청크 거르기(`has_flow_intent`, `is_flow_chunk`, `apply_flow_chunk_policy`) |
| 수정 | `adrag_backend/app/graphs/nodes/assemble_context.py` | 중복 제거 후 · 문서 편중 제한 전에 정책 적용 + 진단 로그 |
| 수정 | `adrag_backend/app/core/config.py` | 설정 4개 추가(기본 꺼짐) |
| 수정 | `.env.example` | 설정 주석 |
| 신규 | `adrag_backend/tests/test_flow_chunk_filter.py` | 단위 11개 + `assemble_context` 통합 3개 |
| 신규 | `docs/design/흐름도보강_답변비교_양식_v0.2.xlsx` | 적용 전/후 답변 비교 기록 양식(안내·답변비교·시험조건·요약·목록), 질의 30개 |
| 신규 | `adrag_backend/scripts/compare_flow_answers.py` | 질의 30개를 운영과 같은 그래프로 실행해 양식의 [전]/[후] 칸을 채움 |
| 신규 | `adrag_backend/scripts/make_flow_answer_compare_form.py` | 위 양식을 다시 만드는 생성기 |
| 신규 | `adrag_backend/tests/test_compare_flow_answers.py` | 기록 스크립트 테스트 6개(가짜 실행기, 그래프 호출 없음) |

## 3. 동작

적용 지점은 **`assemble_context`**(검색·리랭커 다음, 문맥 구성 직전)다. 검색 점수와 순위는 그대로 두고 **문맥에 넣을 후보의 순서만** 바꾼다.

```
rerank → (관련성 판단) → assemble_context
                           ├ 임계값 미달 제거 → 중복 제거
                           ├ ★ 흐름 청크 의도 필터 (A안)
                           ├ 문서 편중 제한 → context_top_k
                           └ 토큰·문자 예산 안에서 문맥 문자열
```

1. 질문(`original_query`)을 공백·기호 빼고 소문자로 만든 뒤 **흐름 의도 낱말**이 하나라도 들어 있는지 본다.
   기본 낱말: `다음 이후 다음공정 다음단계 이전 전에 앞에 어디로 어디서 어디에 흐름 순서 절차 분기 공정도 플로우 ng ok 불합격 합격 판정 되돌 재작업 반려 진행`
2. 흐름 의도가 **있으면 아무것도 하지 않는다**(흐름 질문의 현재 동작 유지).
3. 없으면 대상 청크(payload `content_type`이 `flow_overview`·`flow_branch`)를 **상대 순서를 유지한 채 맨 뒤로 보낸다**(`demote`, 기본). `drop`이면 문맥에서 뺀다.
4. `flow_stage`(기존 공정단계 청크에 흐름 줄을 붙인 것)는 **대상이 아니다.** 원래 단계 설명이 빠지면 안 되기 때문이다.

판단 기준을 `content_type`으로 한 이유: `vlm_status`·`review_status`는 Qdrant payload에 실리지 않는다(분석서 5.4절). 신뢰도 기준으로 거르려면 payload 필드 추가 + 재등록이 필요하다.

## 4. 설정 (기본값 = 기존 동작)

| 설정 | 기본 | 뜻 |
|---|---|---|
| `FLOW_CHUNK_FILTER_ENABLED` | `false` | 끄면 입력을 그대로 돌려줘 문맥 구성이 지금과 **완전히 같다** |
| `FLOW_CHUNK_FILTER_MODE` | `demote` | `demote`(뒤로) / `drop`(제외). 알 수 없는 값은 `demote` |
| `FLOW_CHUNK_FILTER_TYPES` | `flow_overview,flow_branch` | 대상 청크 종류 |
| `FLOW_CHUNK_FILTER_KEYWORDS` | (비움) | 쉼표 구분 낱말 목록. 비우면 기본 목록 |

진단 로그(`RAG_DIAGNOSTIC_LOG=true`일 때): `[RAG][diag][node=assemble_context] 흐름 청크 필터 mode=… flow_chunks=… candidates=…`

## 5. 완료 기준 충족 근거 (테스트)

`pytest tests/test_flow_chunk_filter.py tests/test_citation_mapping.py -q` → **36 passed**

| 검증 | 결과 |
|---|---|
| 흐름 의도 판단 9가지(NG·다음·순서·불합격·흐름 = 참 / "○○ 항목"·기준값·빈 질문 = 거짓) | 통과 |
| 대상 종류 판단(`flow_overview`·`flow_branch`만, `flow_stage`·`table` 제외) | 통과 |
| 꺼짐(기본) → 입력 그대로(동일 객체 반환) | 통과 |
| `demote` → `[t1, t2, f1, f2]` 순서, `drop` → `[t1, t2]` | 통과 |
| 흐름 질문("NG 나면 어디로 가?") → 손대지 않음 | 통과 |
| 낱말 설정으로 기본 목록 대체 | 통과 |
| `assemble_context` 통합 — "전장 BOX 사전 검수 항목" 질문의 문맥 2개가 `[f1, t1]` → **`[t1, t2]`**(검수 시트 청크) | 통과 |
| `assemble_context` 통합 — 흐름 질문은 `[f1, t1]` 유지, 꺼짐도 `[f1, t1]` 유지 | 통과 |

함께 돌린 회귀: `test_rag_stream` · `test_query_outcome` · `test_retrieval_channels` · `test_spreadsheet_payload` · `test_excel_vlm_chunks` 전부 통과(50 passed, 10 skipped). `test_refactor_characterization`의 6건은 **이번 변경과 무관한 기존 실패**(인증 의존성 시그니처 불일치, `get_current_admin() got an unexpected keyword argument 'credentials'`).

**dev 실제 답변 확인은 아직 하지 않았다**(6단계처럼 재등록 + 질문 16+8개 비교 필요). 7절 참조.

## 6. 마이그레이션 / 되돌리기

- 마이그레이션 없음. DB·Qdrant·청크 **변경 없음**(검색 단계만 바뀜). **재등록 불필요.**
- 되돌리기: `FLOW_CHUNK_FILTER_ENABLED=false`(기본) → 즉시 기존 동작. 코드 되돌리려면 위 5개 파일 복원.

## 6-1. 전/후 비교 기록 방법 (양식 + 스크립트)

양식 `docs/design/흐름도보강_답변비교_양식_v0.2.xlsx` — 탭 5개(안내 / **답변비교** / 시험조건 / 요약 / 목록). [답변비교]에는 샘플 엑셀(NEOCON C2 제조 관리 문서 대장, 시트 18개)을 `excel_ingest`로 읽어 뽑은 **질의 30개**가 들어 있다 — **흐름 질문 10(F01~F10)**, **교차 질문 12(X01~X12,** 흐름도의 검사·작업 노드가 가리키는 성적서·Check Sheet·SOP·기준표까지 함께 봐야 답할 수 있는 질문**)**, **무관 질문 8(R01~R08,** 회귀. 6단계에서 영향이 있던 4개 포함**)**. 열은 `[전] 답변 생성일시·답변·문맥 흐름청크 수·판정·메모` / `[후] …` / `변화(자동)`이다. 판정은 드롭다운(정답·부분 정답·오답·근거 없음·미실행), 변화와 [요약] 집계는 수식이다.

```
# adrag_backend 폴더에서 (dev 백엔드와 같은 .env)
python scripts/compare_flow_answers.py --collection <대화 주제> --phase before --dry-run   # 질문 목록만
python scripts/compare_flow_answers.py --collection <대화 주제> --phase before
#   .env에서 FLOWCHART_GEOM_ENABLED=true(재등록 필요) + FLOW_CHUNK_FILTER_ENABLED=true 로 바꾸고 백엔드 재기동
python scripts/compare_flow_answers.py --collection <대화 주제> --phase after
python scripts/compare_flow_answers.py --collection <대화 주제> --phase after --kinds cross --only X01,X09 --overwrite
```

- 운영과 같은 RAG 그래프를 in-process로 실행한다(`EvalRagPipeline`). 질의 기록(`tb_query_logs`)을 남기지 않아 통계를 오염시키지 않는다.
- 채우는 칸: 답변 생성일시(실행 시각)·답변 전문·문맥 흐름청크 수(`flow_overview`·`flow_branch`)·메모(`자동: 문맥 10개(흐름 2) · 응답 3.4s · 흐름 청크 02:flow_branch:191`). **판정은 사람이** 고른다.
- 엑셀에 남기는 청크 정보는 키뿐이다(청크 문구 없음, 절대 규칙 3). 이미 값이 있는 칸은 `--overwrite` 없이는 덮어쓰지 않는다. 한 질문이 실패해도 메모에 사유만 적고 나머지를 계속한다.
- **스크립트는 설정을 바꾸지 않는다.** 전→후 전환(`.env` 수정·재기동·재등록)은 사람이 한다. `--no-conditions`를 주지 않으면 [시험조건] 탭의 해당 열에 실행 일시·컬렉션·현재 설정값을 적는다.
- 테스트: `pytest tests/test_compare_flow_answers.py -q` → **6 passed**(가짜 실행기로 기록·건너뛰기·실패 처리·예시 행 제외 검증, 그래프 호출 없음).
- 이 PC에는 LibreOffice가 없어 양식의 수식은 미리 계산해 두지 못했다. 엑셀에서 열면 계산된다.

## 7. 남은 이슈

1. **dev 확인**: `FLOWCHART_GEOM_ENABLED=true` + `FLOW_CHUNK_FILTER_ENABLED=true`로 질의 30개(흐름 10 + 교차 12 + 무관 8)를 다시 돌려 ① "전장 BOX 사전 검수 항목"에 검수 항목이 돌아오는지 ② 흐름 질문 8개가 그대로인지 확인. 기록은 6-1절의 양식·스크립트로 한다.
2. **낱말 목록 보정**: "순서"는 "조립 순서"처럼 SOP 질문에도 쓰인다. 1번 확인에서 SOP 질문이 나빠지면 `순서`를 빼거나(`FLOW_CHUNK_FILTER_KEYWORDS`로 조정) `공정 순서`처럼 좁힌다.
3. `drop` 모드는 현재 문맥에서만 빼고 출처 패널·답변 사진 후보에서는 그대로다. 필요하면 별도 결정.
4. 6단계 남은 이슈(정답표, "작업 완료" 단계 매핑, 적재 중 VLM 호출 연결)는 그대로 열려 있다.

## 8. 요구사항 정의서·기능 목록에 반영할 것

- R3-4 비고에 "흐름 청크는 질문에 흐름 의도가 있을 때 우선 사용(`FLOW_CHUNK_FILTER_ENABLED`, 기본 꺼짐)" 추가
