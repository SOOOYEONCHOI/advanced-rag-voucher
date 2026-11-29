# 흐름도 VLM 보강 4단계 보고서 — 흐름 청크 + 적재 연결(A안) (2026-11-26)

> 설계: `docs/design/흐름도_VLM_보강_설계_v0.2.md` §6·§9.2·§10·§12 · 이전: `flowchart-vlm-3.md` · 결정: 변경로그 D-24(보완)
> 관련 ID: R3-4, R4-4(출처 표시), SC-흐름 질문, UI-05(출처 패널), D-24

## 1. 변경 파일
| 구분 | 파일 | 내용 |
|---|---|---|
| 신규 | `adrag_backend/app/ingest/excel_vlm/flowchart/chunks.py` | L6: `flow_overview` 교체, `flow_branch` 추가(판단 노드마다), `flow_stage` 줄 추가, 위치(`shape_range`) |
| 신규 | `adrag_backend/app/ingest/excel_vlm/pipeline.py` | 적재 진입점 `enrich_flowcharts()`(좌표 보강 → 이름 매칭 → VLM 판정 → 청크), 시트별 실패 시 XML 결과 유지, 처리 시간 로그, 확인용 md |
| 수정 | `adrag_backend/app/ingest/excel_vlm/flowchart/decide.py` | A안: **좌표로 못 찾은 선이 남았을 때만** VLM 필요(`no_line_left:…` 근거) |
| 수정 | `adrag_backend/app/ingest/excel_runner.py` | `flowchart_geom`·`flowchart_append_stage_flow`·`excel_vlm_enabled` 인자(기본 꺼짐), `.xls` 변환본이 남아 있는 동안 보강, `parse_ms`, `summary.flowchart`, `output.flow_graphs` |
| 수정 | `adrag_backend/app/ingest/records.py` | `flow_graph_rows(ir, overrides)` — 보강본이 있으면 `tb_flow_graphs`에 보강본 저장 |
| 수정 | `adrag_backend/app/services/ingest_pipeline.py` | 설정값을 `run_excel_ingest`에 넘김, 보강본 저장 |
| 수정 | `adrag_backend/app/core/config.py`, `.env.example` | `FLOWCHART_GEOM_ENABLED`(기본 false), `FLOWCHART_APPEND_STAGE_FLOW`(기본 true) |
| 신규 | `adrag_backend/scripts/eval_flowchart_retrieval.py` | 끄기/켜기 dense Top-k 비교(DB·Qdrant 안 씀, 순위·청크 키만 출력) |
| 신규 | `adrag_backend/tests/test_excel_vlm_chunks.py` | 단위 테스트 7개(샘플 1개는 파일 없으면 건너뜀) |
| 수정 | `adrag_backend/tests/test_excel_vlm_flowchart_geometry.py` | 판정 테스트를 A안 기준으로 |
| 수정 | `docs/design/흐름도_VLM_보강_설계_v0.2.md`, `docs/design/01_결정사항_변경로그.md` | A안·4단계 구현 반영, 결정 2·3·7 |

- excel_ingest·docling-parser·DB 스키마 변경 없음(절대 규칙 5, 마이그레이션 없음).
- `FLOWCHART_GEOM_ENABLED=false`(기본)면 새 코드를 부르지 않는다 → 청크·`tb_flow_graphs`·등록 요약·로그가 지금과 같다(테스트로 확인).

## 2. 요약
- 켜면(`FLOWCHART_GEOM_ENABLED=true`) 흐름도 시트(`section_type=flowchart`)마다: 좌표 보강 → 공정단계 이름 매칭 → 청크 교체·추가 → 보강 그래프를 `tb_flow_graphs`에 저장 → 확인용 md `flow_<시트>.md`를 excel_ingest md 폴더에 쓴다. VLM은 부르지 않는다.
- 샘플 결과: 미연결 선 20 → 0, 라벨 8/8, 청크 296 → 301(판단 청크 5 추가), 바뀐 청크는 흐름도 시트의 `flow_overview` 1 + `flow_stage` 12뿐(다른 시트 청크는 완전히 같음). 보강 시간 26ms(파싱 14.4초 대비 무시할 수준). `vlm=skipped:not_needed`(남은 것: 고립 노드 1, 분기 부족 판단 1 — 그림에 선이 없음).
- 청크 문장은 그래프에서 코드로 만든다. 판단 청크 예(형식): `[모델 > 시트 > 공정 흐름 > 판단: <판단 노드>]` / `공정단계: 6. …` / `판단: …` / `이전 작업: …` / `OK → <다음 작업>` / `NG 표시 연결: <A> → <판단>` / `※ 도형 연결선 기준 자동 해석(관리자 검수 전)`.

## 3. 완료 기준 충족 근거

### 3.1 검색 비교 (`python scripts/eval_flowchart_retrieval.py`, 설정의 임베딩 서버, dense만, Top-5)
| # | 질의 | 기대 | 끔 | 켬 |
|---|---|---|---:|---:|
| 1 | 중간 검수 NG면 어떻게 돼? | 중간 검수 단계/판단 | 1 | 1 |
| 2 | 출하 검사에서 NG 나면 어디로 가? | 출하 검사 판단 | 1 | 1 |
| 3 | 출하 검사 통과하면 다음 공정은? | 출하 검사 판단/해체 포장 | ✗(10위) | **1** |
| 4 | 수입 검사 불합격이면 어떻게 처리해? | 수입 검사 판단 | ✗(15위) | **1** |
| 5 | Turn On I/O Check 다음에 뭐 해? | Turn On/성능 Test 단계 | 1 | 1 |
| 6 | 해체 포장 끝나면 다음 작업은? | 해체 & 포장 단계 | 1 | 1 |
| 7 | Set up 준비 단계에서 확인할 것 | Set up 단계 | 1 | 1 |
| 8 | 제조 공정 전체 순서 알려줘 | 공정 흐름 전체 | 1 | 1 |

- Top-5 적중: 끔 6/8 → **켬 8/8**. 적재 청크(800자 분할 후) 240 → 247.
- "끔"에서도 1위인 질의(1·5~8)는 공정단계 표 청크가 찾힌 것이고, 그 청크에는 분기·다음 작업 정보가 없었다. 켜면 같은 청크에 "다음 작업·분기" 줄이 붙어 **답할 근거**가 생긴다(순위가 같아도 내용이 다름).
- Kiwi BM25 하이브리드는 이 스크립트에 넣지 않았다. 기존 `eval_excel_retrieval.py`는 없어진 `tb_image_assets`를 조회해 지금은 돌지 않는다(남은 이슈 4).

### 3.2 테스트
```
pytest -q tests/test_excel_vlm_chunks.py tests/test_excel_vlm_merge.py tests/test_excel_vlm_render.py tests/test_excel_vlm_flowchart_geometry.py --noconftest
로컬 39 passed / dev 컨테이너 38 passed, 1 skipped(샘플 없음)
pytest -q (test_excel_vlm_chunks + excel_ingest_routing·image_links·spreadsheet_resource_service·pipeline_sample·spreadsheet_pipeline_integration·excel_ingest_sample) --basetemp=<짧은 경로>
48 passed, 4 skipped, 8 failed
```
- 실패 8건은 이번 변경과 무관하다: 새 코드는 기본 꺼짐이라 실행되지 않았고(로그에 `step=flowchart` 없음), 실패 원인은 없어진 테이블 `tb_image_assets` 조회, 결과의 `indexed` 키 없음, docling 시절 청크 키 형식 단정 등 기존 테스트가 현재 코드와 어긋난 것이다. `tests/test_excel_ingest_indexing.py`는 없는 모듈(`app.ingest.chunk_records`)을 불러 수집 단계에서 실패한다(최초 반입 때부터).
- 새 테스트 7개: 개요 제자리 교체·판단 청크 끝에 추가·입력 불변·다른 청크 불변 / 판단 청크 라벨·다른 판단 라벨 제외·"(확인 필요)" / 공정단계 줄·범위·끄기 / `flow_graph_rows` 보강본 / 시트 실패 시 XML 유지·로그 / 러너 기본 꺼짐·흐름도 없는 파일 / 샘플 건수(미연결 0, 다른 시트 불변, md 생성).

## 4. 챗봇 답변에서 흐름도가 보이는 방식
- **답변 본문은 글이다.** 흐름도 그림을 답변에 이미지로 붙이지 않는다. 검색된 흐름 청크(`flow_branch`·`flow_stage`·`flow_overview`)를 근거로 LLM이 "출하 검사에서 NG면 중간 검수로 돌아갑니다"처럼 답한다.
- **출처 패널(UI-05)**: 흐름 청크가 출처 카드로 나온다(시트명 · 범위, 청크 문장). 카드의 [원본 시트에서 보기]를 누르면 시트 미리보기(LibreOffice PDF)로 **실제 흐름도 영역이 그 범위만 강조되어** 열린다. 지금(꺼짐)은 흐름 청크에 위치가 없어 "시트명 또는 답변 근거 범위가 없습니다"가 나오고, 켜면 모든 흐름 청크가 **흐름도 열만의 전체 범위 `D7:L45`**를 연다(공정단계 번호·이름 열 제외로 흐름도가 화면 폭을 다 씀). 처음 구현한 판단·공정단계 부분 범위는 dev 렌더링에서 그룹 도형이 빠져 빈 그림이 나와 전체 범위로 고쳤다(2026-11-26).
- **답변 사진([관련 이미지])**: 흐름도는 엑셀 도형이라 사진 자원이 아니므로 나오지 않는다. 흐름 청크 위치를 A1 범위로 둔 것도 같은 행의 다른 사진을 끌어오는 보충 규칙(행 범위 "5:12" 형식만 해당)에 걸리지 않게 하려는 것이다.
- mermaid 그림(`flow_<시트>.md`)은 관리자 확인용 md에만 있고 챗봇 화면에는 나오지 않는다. 흐름도 뷰어(UI-06)·`graphs` 응답은 2차(D-08·D-24 그대로).

## 5. 마이그레이션
없음(`tb_flow_graphs` 기존 컬럼에 보강본 저장: `edges_json` 출처 `xml/geom`·라벨, `nodes_json` `stage_no_xml`·`stage_source`, `vlm_status`).

## 6. 되돌리는 방법
- 설정: `FLOWCHART_GEOM_ENABLED=false`(기본)로 두고 문서를 다시 등록하면 이전 청크로 돌아간다.
- 코드: 신규 `chunks.py`·`pipeline.py`·`eval_flowchart_retrieval.py`·`test_excel_vlm_chunks.py` 삭제, `excel_runner.py`·`records.py`·`ingest_pipeline.py`·`config.py`의 `2026.11.26(sooyeon.choi)` 블록 제거, `decide.py` 판정을 3단계 판으로.

## 7. 남은 이슈·결정 필요
1. **dev 적용 여부(결정 필요)**: `.env`의 `FLOWCHART_GEOM_ENABLED`는 건드리지 않았다(기본 꺼짐). dev에서 켜고 샘플을 다시 등록해 챗봇 화면(답변 문장·출처 미리보기)을 볼지 정해 주세요. 켜면 기존 등록 문서는 다시 등록해야 반영된다.
2. **정답 확인(결정 9)**: 이름 매칭이 못 맞힌 2개("출하 검사" 판단 → 지금 4단계로 들어감, "작업 완료" → 7단계), "기구 반입 및 분류"(2단계 자재 반입일 가능성), 입고 화살표 방향(지금 "검사 → 물류 입고"로 파일 그대로), 수입 검사 NG 선의 의미(성적서 → 검사로 되돌아옴). 청크 문장에 그대로 반영되므로 확인이 필요하다.
3. 중간 검수 판단은 NG 분기선이 그림에 없어(남은 항목 "분기 부족 판단 1") 청크에 OK만 나온다. LLM이 NG 경로를 지어내지 않도록 답변 프롬프트를 바꿀지는 실제 답변을 보고 정한다.
4. 기존 `eval_excel_retrieval.py`·통합 테스트 8건·`test_excel_ingest_indexing.py`가 현재 코드와 어긋나 있다(이번 범위 밖). 별도 정리 필요.
5. 적재 중 VLM 호출은 연결하지 않았다(`pending(vlm)`). 다른 파일에서 좌표로 못 찾는 선이 나오면 그때 연결한다(TODO 표시).
6. 로컬 커밋 안 함(refactor-1 브랜치에 관계없는 변경이 섞여 있음, 1~3단계와 같은 이유).

## 8. 요구사항 정의서·기능 목록에 반영할 것
- R3-4 비고: "흐름도는 XML + 도형 좌표 보강 + 공정단계 이름 매칭으로 분기·다음 공정을 해석(`FLOWCHART_GEOM_ENABLED`). VLM은 좌표로 못 찾은 선이 남은 경우에만 선택".
- UI-05 비고: "흐름 청크 출처의 [원본 시트에서 보기]는 흐름도 영역을 연다".
