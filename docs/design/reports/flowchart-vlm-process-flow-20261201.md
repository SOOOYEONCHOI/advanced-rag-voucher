# 흐름도(flow-chart) 유형 분류 · VLM 분기 처리 — 코드 기준 상세 분석 + 프로세스 흐름도 (2026-12-01)

> 결정 근거: 변경로그 **D-24** · 이전 보고서: `flowchart-vlm-1.md` ~ `flowchart-vlm-6.md` · 설계: `흐름도_VLM_보강_설계_v0.2.md`
> 관련 ID: R3-4(흐름도 분기 해석), R4-3(답변 사진), SC-05·SC-06, UI-05·UI-12, F-3-01·F-3-02
> 흐름도(그림): `docs/design/흐름도_VLM_처리_프로세스흐름도_20261201.html` (그림 1 전체 · 그림 2 보강 상세 · 그림 3 VLM 분기)

## 0. 한 문단 요약

엑셀을 올리면 `EXCEL_PARSE_MODE=backend`에 따라 `excel_ingest`가 시트마다 유형을 매기고(`classify()`), **도형 사이 연결선이 8개 이상인 시트만 `flowchart`** 가 된다. 흐름도 시트는 도형 XML의 연결 정보(`stCxn`/`endCxn`)만으로 1차 그래프(`flow_graph`)를 만들지만, 샘플 「제조공정도」에서는 선 20개·OK/NG 라벨 8개가 여기서 빠졌다. 그래서 `FLOWCHART_GEOM_ENABLED`(기본 꺼짐)를 켜면 적재 안에서 **좌표 보강(L1) + 공정단계 이름 매칭**이라는 결정적 후처리가 돌아 빠진 연결·라벨을 채우고 흐름 청크(`flow_overview`·`flow_branch`·`flow_stage`)를 다시 만든다. **VLM은 "좌표로도 못 찾은 선이 남았을 때"만 대상이 되는 마지막 분기**이고, 그 분기에서도 지금은 상태값(`pending(vlm)`)만 기록할 뿐 적재 중 호출은 연결돼 있지 않다(D-24 A안, `TODO(결정필요)`). VLM 호출·검증 코드 자체는 `scripts/try_excel_vlm.py` 경로로만 동작한다.

---

## 1. 업로드 → 적재 경로 (그림 1)

| 단계 | 코드 | 비고 |
|---|---|---|
| 업로드 접수 | `POST /api/ingest/upload` → 202, `tb_ingest_job` | UI-12, 최대 10개 |
| 처리 경로 결정 | `app/ingest/file_router.py` | `EXCEL_PARSE_MODE=backend`이면 `xlsx·xlsm·xls`는 문서 유형·파서 선택과 무관하게 `excel_ingest`(D-16). `xltx·xltm`·그 밖은 docling |
| 적재 작업 | `app/services/ingest_pipeline.py` — `ParseStep → ChunkStep → EmbedStep → IndexStep` | 작업 큐는 앱 프로세스 안 asyncio 큐(+ `tb_ingest_job`) |
| 엑셀 파싱 | `app/ingest/excel_runner.run_excel_ingest()` | `.xls`는 LibreOffice로 `.xlsx` 변환 후 처리 |
| **흐름도 보강** | `app/ingest/excel_vlm/pipeline.enrich_flowcharts()` | `flowchart_geom=True`일 때만. **파싱 직후, 확인용 md 출력 전**(chunks.md에 반영), 변환본 임시 폴더가 살아 있는 동안 |
| 사진 연결 | `ChunkStep` → `link_excel_images()`(D-20), `add_flow_images()` | 흐름도 PNG를 사진 자원(역할 `flowchart`, ID `…-f01`)으로 추가 |
| 저장 | `tb_documents`·`tb_chunks`·`tb_resources`·**`tb_flow_graphs`**, Qdrant | `flow_graph_rows(ir, overrides)`가 보강본으로 덮어써 저장 |

---

## 2. 시트 유형 분류 — 흐름도는 어떻게 가려내나

`excel_ingest/sheet.py :: classify(g, n_linked_connectors, sheet_name)` (절대 규칙 5 — 수정 금지 대상). **위에서부터 먼저 맞는 규칙이 이긴다.**

| 순위 | 유형 | 조건 | 판별 근거(`classify_reason`) |
|---|---|---|---|
| 1 | `sop` | 40행 이내·30자 이하 셀에 `no·사진·작업내용·checkpoint` 중 **3개 이상** | 헤더 키워드 |
| 2 | **`flowchart`** | **도형 사이 연결선(양 끝이 도형에 붙은 connector) ≥ 8개** | `도형 간 연결선 N개` |
| 3 | `register` | `제정일·개정일·공정명` 3개 | 관리대장 |
| 4 | `list` | 시트명에 `LIST` | |
| 5 | `reference` | 시트명에 `기준` | |
| 6 | `inspection` | 판정·합격·규격·검사·성적서 등 키워드(셀 또는 시트명) | |
| 7 | `other` | 그 밖 | |

- **시트 이름이 아니라 유형으로 판단**한다(D-24). 「제조공정도」라는 이름이 기준이 아니다.
- 순서 때문에 **SOP 머리 키워드가 3개 이상 있는 흐름도 시트는 `sop`로 분류되어 보강 대상에서 빠진다.** 현재 확인된 샘플에서는 문제가 없지만 다른 파일에서 나올 수 있는 알려진 한계다(산출물 목록 ⑤ 참조).
- 결과는 `summary.sheet_types`(시트명 → 유형)로 등록 결과에 실려 화면 "처리 결과 / 문서 상세"에서 확인할 수 있고, 유형 보정은 D-02 항목이다.

### 2.1 flowchart 시트에서 excel_ingest가 하는 일

1. `find_numbered_table(g, ["공정단계"])` — 왼쪽 "공정단계" 번호 표를 찾아 `steps[]`(번호·행 범위·제목) 생성
2. 흐름도 시트의 도형 텍스트는 메모·라벨로 가지 않고 전부 흐름 그래프로 보냄(`_split_shapes`)
3. `_flow_graph(drw, s_ir)` — 1차 그래프
   - **노드**: 텍스트가 있는 도형. 텍스트가 `OK`/`NG`인 도형은 노드에서 빼 `edge_label_shapes`로
   - **연결(edges)**: connector의 **XML 연결 정보(`stCxn`/`endCxn`)만** 사용. 화살표가 시작점에 있으면 방향을 뒤집음
   - 양 끝 중 하나라도 노드가 아니면 `unresolved_connectors`, 아무 선에도 닿지 않은 노드는 `isolated_nodes`
   - 초기 상태: `vlm_status="pending(required)"`, `review_status="needs_review"`
   - 노드의 `stage_no`는 **도형 시작 행이 드는 공정단계 행**으로 정함(위치 기준)
4. 한계(1~3단계 실험, 샘플 「제조공정도」): 모선·분기선처럼 끝이 도형에 붙지 않은 **선 20개**와 **OK/NG 라벨 8개**가 전부 빠졌고, 4~8단계는 도형이 표 행과 어긋나 위치 기준 단계 매핑이 틀렸다 → 분기·다음 공정 질문에 쓸 근거가 없음

---

## 3. 흐름도 보강 — 좌표(L1) + 이름 매칭 (그림 2)

`enrich_flowcharts()`는 **`section_type=="flowchart"` 이고 `flow_graph`가 있는 시트**만 돌고, 시트마다 `try`로 감싼다. 실패하면 그 시트는 excel_ingest(XML) 결과를 그대로 두고 등록은 계속한다(**`keep_xml`**, 결정 4). 로그(`[EXCEL][step=flowchart]`)에는 건수·소요 시간만 남긴다(도형 문구·이미지·응답 원문 금지, 절대 규칙 3).

### 3.1 L1 좌표 보강 `geometry.reinforce_flow_graph()`

| 순서 | 내용 | 결과 표시 |
|---|---|---|
| ① | drawing XML에서 도형·선의 EMU 좌표 계산 — `xfrm`(위치·크기·`flipH/V`·`rot`), 그룹 좌표 변환, 꺾은선(`bentConnector2/3`) 경로 | `nodes_without_geometry`, `unsupported_group_transforms` |
| ② | 선 끝점 → 가장 가까운 노드에 스냅. 허용 오차 `tol_emu` = **행 높이 × 0.5**(`default_tolerance`) | `endpoints_snapped` |
| ③ | 모선 병합 — 한쪽 끝이 다른 선 위에 있으면 합집합으로 한 묶음, **화살표 쪽이 도착 노드** | `bus_groups`, `direction_assumed` |
| ④ | OK/NG 라벨 부착 — 판단 노드(`flowChartDecision`)에 닿는 선 중 라벨 중심과 가장 가까운 선 | `labels_attached / labels_total` |
| ⑤ | 공정단계 재매핑 — 도형 세로 범위와 **겹침이 가장 큰** 단계 행으로. 원래 값은 `stage_no_xml` | `stage_changed` |

추가되는 필드: `edges[].source="geom"`·`via`·`label`·`verified`, `nodes[].stage_no_xml`·`stage_source`·`block`(최상위 도형 묶음), 통계 `geom{ unresolved_before → unresolved_after, …, geom_ms }`.

### 3.2 공정단계 이름 매칭 `stage_match.match_stages_by_name()`

위치 기준이 틀린 구간을 **결정적으로** 바로잡는다. 공백·기호를 뺀 소문자로 비교해 **단계 이름(공정단계 셀 전체, 3자 이상)이 노드 문구에 들어 있으면** 그 단계로 바꾸고(가장 긴 이름 우선), 노드가 속한 **도형 묶음(`block`)이 걸친 행과 겹치는 단계만** 후보로 둔다("완료" 같은 짧은 공통어가 다른 묶음으로 끌려가는 것 방지). `stage_source="name"`.

> 3단계 실험 결과(보고서 `flowchart-vlm-3.md` §6-1): **좌표 보강 + 이름 매칭만으로 선 20/20 · 라벨 8/8** 을 찾았고, VLM은 그림에 없는 선을 지어내거나 아무것도 바꾸지 않았다. → 사용자 결정 "A안": 적재에는 결정적 보강만 쓴다.

---

## 4. VLM 분기 처리 — 판정·상태·호출 (그림 3)

### 4.1 분기 판정 `decide.needs_vlm(graph)`

먼저 `remaining_items()`로 **남은 항목을 노드 ID 단위로** 모은다.

| 항목 | 뜻 |
|---|---|
| `unresolved_connectors` | 좌표 보강 뒤에도 양 끝을 못 찾은 **선** |
| `isolated_nodes` | 어떤 선에도 닿지 않은 노드 |
| `decisions_missing_branch` | 판단 도형인데 나가는 선이 2개 미만 |
| `labels_unattached` | 어느 선에도 못 붙인 OK/NG 라벨 |

판정 규칙:

1. **미연결 선이 하나라도 있으면 → VLM 대상(True)**, 근거 문자열 `"미연결 n·고립 n·분기 부족 판단 n·미부착 라벨 n"`
2. 선은 없고 고립 노드·분기 부족·미부착 라벨만 남으면 → **부르지 않는다(False)**, 근거 `no_line_left:…`
   *이유: 그림에 선이 없으면 VLM은 근거 없이 추측만 한다(3단계 실험에서 실제로 지어냄).*
3. 남은 게 없으면 False, 근거 `xml_complete`

### 4.2 상태값 — 어디까지 가고 어디서 멈추는가

`pipeline.enrich_flowcharts()`:

```
need, reason = needs_vlm(graph)
graph["vlm_status"] = ("pending(vlm)" if vlm_enabled else "skipped:disabled") if need else "skipped:not_needed"
graph["vlm_reason"] = reason
```

| `vlm_status` | 언제 | 그 다음 |
|---|---|---|
| `pending(required)` | excel_ingest가 1차 그래프를 만든 직후(보강 안 켬) | 그대로 저장 |
| `skipped:not_needed` | 좌표 보강으로 선이 다 붙음(또는 선 근거 없음) | 결정적 결과로 청크 생성 |
| `skipped:disabled` | 선이 남았지만 `EXCEL_VLM_ENABLED=false` | 〃 |
| **`pending(vlm)`** | 선이 남고 `EXCEL_VLM_ENABLED=true` | **여기서 멈춘다 — 적재 중 호출 미연결(`TODO(결정필요)`)** |
| `failed:call` / `failed:parse` | VLM 호출·파싱 실패(설계 경로) | 그 시트는 XML 결과 유지(`keep_xml`) |

**즉, 오늘 운영·dev 적재 경로에서 VLM이 실제로 호출되는 일은 없다.** VLM 코드는 다른 파일·다른 처리 종류(성적서 그림 등)를 위해 유지한다(D-24).

### 4.3 설계된 호출 경로 (현재 `scripts/try_excel_vlm.py`에서만 실행)

| 단계 | 모듈 | 핵심 |
|---|---|---|
| 라벨 사본 | `flowchart/label_copy.py` | 도형마다 `[N01]` 같은 짧은 ID를 찍은 사본 생성(`assign_short_ids`) |
| 렌더 범위 | `flowchart/render_plan.py` | A열~노드 끝 열 × 표 머리글 행~마지막 단계 행(단계 번호·이름 열이 보여야 매칭 가능) |
| 이미지 | `excel_vlm/render.py` | LibreOffice로 PNG 렌더(`render_range_png`), 길면 `split_image`로 분할 |
| 프롬프트 | `flowchart/prompt.py` (`PROMPT_VERSION=0.3`) | "주어진 노드 ID·단계 번호만, 새 노드·문구 금지, 모르면 unknown, JSON 하나". **확정 연결은 주고 빠진 것만 묻는다** |
| 형식 강제 | `prompt.response_schema()` | 노드 ID·단계 번호를 **enum**으로 묶어 목록 밖 값 차단 |
| 호출 | `excel_vlm/client.py` | `VLM_API_URL`·`VLM_API_KEY`·`VLM_MODEL_NAME`(챗봇 답변 모델 `VLLM_*`과 별개), `temperature=0`, 400 → `response_format` 빼고 1회 재시도, 시간 초과·5xx → 1회 재시도, 기본 180초. 로그·예외에 키·주소·이미지·응답 원문 금지 |
| 검증·병합 | `flowchart/merge.py` | ① JSON 파싱 실패 → `failed:parse` ② 목록 밖 ID·자기 참조·중복 연결 버림(이유별 집계) ③ **앞 단계(XML·좌표) 연결을 덮어쓰지 않음**, 반대 답은 `vlm_conflicts`에만 ④ 그려진 선이 하나도 안 남았는데 더한 연결 → `confidence=low`, `rule=no_line_evidence` ⑤ 판단 노드 아닌 곳의 순환·같은 판단에 같은 라벨 중복 → `low` ⑥ 공정단계는 도형 묶음 행 범위 안의 값만 수용 |

---

## 5. 보강 결과가 만드는 산출물

### 5.1 청크 `flowchart/chunks.py`

| 청크 | 내용 | 비고 |
|---|---|---|
| `flow_overview` | excel_ingest가 만든 흐름 개요를 **교체**. 공정단계별 작업 / 연결(OK·NG) / 판단 지점 요약 | 결정 3 |
| `flow_branch` | **판단 노드마다 1개**. "NG 나면 어디로?" 질문용. 청크 ID 블록 = 도형 ID(버전이 바뀌어도 같은 키) | |
| `flow_stage` | 기존 공정단계 청크 끝에 흐름도 작업·**그 단계 노드의 실제 연결**·분기 줄 추가 | `FLOWCHART_APPEND_STAGE_FLOW`(기본 true) |

- 판단 노드에서 나가는 선 2개 중 하나만 OK/NG가 있고 그 판단에 다른 표시 선이 없으면 나머지에 **반대 라벨 "(추정)"** 을 붙인다(6단계 수정 ①).
- "관리자 검수 전" 같은 문구는 청크 본문에 넣지 않고 `meta.review_status`로만 둔다(6단계 수정 ③).
- 위치(`shape_range`)는 **흐름도 열 전체**(공정단계 번호·이름 열 제외). 출처의 [원본 시트에서 보기]가 흐름도 영역을 연다. 행 범위 형식이 아니어서 같은 행 사진을 끌어오는 보충 규칙에 걸리지 않는다.
- 새 청크는 목록 **끝**에 붙인다(사진 연결이 청크 순번을 쓰므로 기존 순번 불변).

### 5.2 그림 `FLOWCHART_IMAGE_ENABLED`(기본 false, `FLOWCHART_GEOM_ENABLED` 필요)

최상위 도형 묶음 구역마다 PNG 렌더(LibreOffice 워커, 기본 150dpi) → 흐름 청크 `meta.flow_image_keys` → `add_flow_images()`가 사진 자원 행(역할 `flowchart`, ID `…-f01`) 생성 → 기존 답변 사진([관련 이미지])으로 노출. 전체 흐름 청크는 구역 전부, 판단·단계 청크는 그 노드가 있는 구역. **렌더 실패는 그림 없이 계속**.

### 5.3 저장·확인

- `tb_flow_graphs`: `nodes`·`edges`·`unresolved`·`source_hash`·`vlm_status`·`review_status`(보강본으로 덮어씀)
- 확인용 md: excel_ingest md 폴더에 `flow_<시트>.md`(mermaid). 1차 검수는 이 md로 한다(흐름도 뷰어 UI-06·검수 UI-16·API-07은 2차)

### 5.4 Qdrant에 저장되는 포인트와 payload

> 근거: `app/ingest/excel_chunks.py`, `app/ingest/records.py`, `app/services/ingest_service.py :: _build_points()`,
> `app/parsers/metadata_extractor.py :: build_unified_payload()` + `_SPREADSHEET_PAYLOAD_FIELDS`, `app/parsers/metadata_schema.py`

**(1) 포인트가 되는 청크**

| 청크 | 개수 | `content_type` |
|---|---|---|
| 전체 흐름 개요(excel_ingest 것을 교체) | 시트당 1 | `flow_overview` |
| 판단 노드별 분기 | 판단 도형 수만큼 | `flow_branch` |
| 공정단계(기존 청크 + 흐름 줄 덧붙임) | 단계 수만큼 | `flow_stage` |
| 그 밖 시트 청크(표·안내문·개요 등) | 그대로 | 변경 없음 |

- `content_type=image` 청크는 포인트로 넣지 않는다(사진은 자원 행 + `resource_ids`로 연결).
- 본문이 `MAX_CHUNK_SIZE`를 넘으면 행 단위로 나뉘어 `part_no`마다 별도 포인트가 된다.
- **포인트 ID** = `uuid5("adrag/tb_chunks", "{document_id}:{version_no}:{source_key}#{part_no}")` — 재시도해도 같은 ID.
- **벡터** = `dense` + `kiwi_bm25`(+ 설정 시 `sparse`).
- payload의 `chunk_id`는 **포인트 ID 문자열**이다. `tb_chunks.chunk_id`(사람이 읽는 키)와 다르다(평가 코드 호환 때문).

**(2) payload 키 (flat)**

| 묶음 | 키 |
|---|---|
| 문서 | `document_id` `source_path` `original_filename` `source_collection` `document_type`(=`spreadsheet`) `requested_document_type` `document_type_source` `title` `created_at` `updated_at` `version` `security_level` `file_format` |
| 청크 | `chunk_id`(포인트 ID) `chunk_index` `content_type` `header_path` `section_title` `page_number` `char_start_offset` `char_end_offset` |
| 시맨틱 | `summary` `keywords` `topics` `intent` (enrichment를 켰을 때만 채워짐) |
| 검색 본문 | `text` `kiwi_text` `bm25_encoder_version` |
| 버전·식별 | `version_no` `doc_version`(`"{document_id}:{version_no}"`) `point_type`(`"text"`) `source_key` |
| 스프레드시트 전용 | `processing_engine`(`excel_ingest`) `sheet_name` `sheet_index` `block_type` `chunk_type` `source_range` `display_markdown` `chunk_key` `resource_ids` `section_type` `step_no` `revision` (docling 전용 필드는 `None`) |

스프레드시트 전용 키는 `document_type=="spreadsheet"`일 때만 복사된다(엑셀 경로는 항상 `spreadsheet`).

**(3) 흐름 청크에 실제로 담기는 값**

| 키 | 값 |
|---|---|
| `content_type` = `block_type` = `chunk_type` | `flow_overview` / `flow_branch` / `flow_stage` |
| `section_type` | `flowchart` |
| `source_range` | 청크 meta의 `shape_range` = **흐름도 열 전체 범위**(예 `D7:H14`). 행 범위(`5:12`) 형식이 아니라 같은 행 사진을 끌어오는 보충 규칙에 걸리지 않는다 |
| `step_no` | `flow_branch`=판단 노드의 공정단계 번호, `flow_stage`=단계 번호, `flow_overview`=`None` |
| `chunk_key` / `source_key` | `{doc_key}:02:flow_branch:{도형ID}` / `02:flow_branch:{도형ID}` (버전이 바뀌어도 같은 키) |
| `resource_ids` | `FLOWCHART_IMAGE_ENABLED`면 **흐름도 구역 PNG 자원 ID가 맨 앞**, 그 뒤에 일반 사진 |
| `revision` | 관리대장에서 매칭한 개정 차수 |

제품 모델명은 payload가 아니라 **본문 머리말** `[모델명 > 시트명 > 공정 흐름]`에 들어간다(검색은 본문으로 걸린다).

예시(`flow_branch`, 값은 `tests/test_excel_vlm_chunks.py` 기준):

```json
{"content_type":"flow_branch","section_type":"flowchart","sheet_name":"제조공정도",
 "sheet_index":2,"source_range":"D7:H14","step_no":2,
 "chunk_key":"d:02:flow_branch:3","source_key":"02:flow_branch:3",
 "resource_ids":["...-f01"],"doc_version":"doc-1:4","point_type":"text",
 "text":"[M > 흐름 > 공정 흐름 > 판단: 검사 판단]\n공정단계: 2. 검사\n판단: 검사 판단\n이전 작업: 조립\nOK → 포장\nNG → 재검 판단\nNG 표시 선(판단으로 되돌아옴): 재작업 → 검사 판단"}
```

**(4) Qdrant에 들어가지 않는 흐름도 메타 — 주의**

청크 meta에는 있지만 payload 화이트리스트(`_SPREADSHEET_PAYLOAD_FIELDS`)에 없어 버려진다.

- `vlm_status`(`skipped:not_needed`·`pending(vlm)` 등) · `review_status` · `flow_source`(`geom`) · `flow_image_keys`
- 노드·연결·OK/NG 라벨·좌표 통계(`geom{}`)는 **`tb_flow_graphs`에만** 저장
- `tb_chunks.meta_json`에도 `processing_engine`·`chunk_key`·`revision`·`page_number`·`header_path`·`section_name`만 남는다

→ **"검수 전 자동 해석 연결은 검색에서 뺀다" 같은 필터를 지금 payload로는 걸 수 없다.** 6절 1번(검색 영향 완화) A안도 `vlm_status`가 아니라 `content_type in (flow_overview, flow_branch)` 기준으로 구현해야 하고, 신뢰도 기준으로 거르려면 payload 필드 추가 + **재등록**이 필요하다.

---

## 6. 지금 상태와 열려 있는 문제

| # | 내용 | 근거 |
|---|---|---|
| 1 | ~~검색 영향 결정 대기~~ → **A안(질문 의도로 거르기) 구현 완료(2026-12-01, 기본 꺼짐)**. dev 실제 답변 확인은 남음 | `flowchart-vlm-6.md` §3~4, `flowchart-vlm-7.md` |
| 2 | 적재 중 VLM 호출 연결 여부(`pending(vlm)`에서 멈춤) | D-24, `pipeline.py` TODO |
| 3 | **정답 연결 목록(ground truth) 미작성** — "작업 완료"가 7단계로 매핑돼 출하 검사 항목처럼 답변에 나오는 원인, 입고 방향, 수입 검사 NG 선 의미 | D-24, `flowchart-vlm-6.md` §6 |
| 4 | `sop` 규칙이 `flowchart`보다 먼저라서 SOP 키워드가 있는 흐름도 시트는 보강 대상에서 빠짐(현재 샘플은 해당 없음) | `sheet.py classify()` |
| 5 | 적재 중 진행 상황 조회가 임베딩 단계(약 3분) 동안 끊김(흐름도와 무관) | `flowchart-vlm-6.md` §6 |

---

## 7. "이해하려면 꼭 필요한 산출물" 목록

### 7.1 이미 있는 것 (읽는 순서 권장)

| 순서 | 산출물 | 위치 | 쓰임 |
|---|---|---|---|
| 1 | 결정 요약 **D-24** | `docs/design/01_결정사항_변경로그.md` | 범위·설정·A안 결정 |
| 2 | **프로세스 흐름도 3종** (이번 작성) | `docs/design/흐름도_VLM_처리_프로세스흐름도_20261201.html` | 전체 경로·보강 상세·VLM 분기 |
| 3 | 본 분석서 | 이 파일 | 규칙·상태값·코드 위치 |
| 4 | 설계 `흐름도_VLM_보강_설계_v0.2.md` | `docs/design/` | 설계 의도(§5 좌표, §7 렌더, §8 프롬프트, §9 병합) |
| 5 | 단계별 보고서 1~6 | `docs/design/reports/flowchart-vlm-*.md` | 실험 수치·결정 이력(3=A안 전환, 6=검색 영향) |
| 6 | 확인용 md(mermaid) `flow_<시트>.md` | 등록 때 md 폴더 | 실제 해석 결과 눈으로 확인 |
| 7 | 실험 스크립트 `try_excel_vlm.py`, 평가 `eval_flowchart_retrieval.py` | `adrag_backend/scripts/` | VLM 경로 단독 실행 / 검색 영향 재현 |
| 8 | 테스트 4종(`test_excel_vlm_{chunks,flowchart_geometry,merge,render}.py`) | `adrag_backend/tests/` | 규칙의 실행 가능한 정의 |

### 7.2 없어서 만들어야 하는 것 (권고 순)

| # | 산출물 | 왜 필요한가 | 분량 |
|---|---|---|---|
| ① | **흐름도 정답표(ground truth)** — 샘플 「제조공정도」의 노드·연결·OK/NG·공정단계 정답 목록(엑셀 1장) | D-24 미결. 이게 없으면 "선 20/20"이 맞는지, "작업 완료" 단계 오류가 고쳐졌는지 **판정 불가**. 6단계 남은 이슈 2의 선행 조건 | 1~2시간 |
| ② | **A안 적용 전후 dev 비교 리포트** — 흐름 질문 8개 + 무관 질문 16개의 문맥·답변 비교 | 결정서는 2026-12-01 A안 구현으로 닫혔으나(`flowchart-vlm-7.md`), **실제 답변이 돌아오는지 확인이 남음**. 낱말 목록("순서") 보정 근거이기도 함 | 반일(스크립트 있음) |
| ③ | **상태값·필드 사전** — `vlm_status`·`review_status`·`stage_source`·`edges[].source/via/label/verified`·`geom{}` 통계 1장 표 | 지금은 6개 파일 주석에 흩어져 있어 로그·DB를 봐도 해석이 안 됨. 운영 문의 대응의 기본 | 1시간 |
| ④ | **`tb_flow_graphs` 저장 예시 JSON 1건 + 필드 설명** (테이블 정의서 v0.3 보완) | 적재 결과를 DB에서 직접 확인·검증할 때 필요. 테이블 정의서에 컬럼만 있고 내용 구조 설명이 없음 | 1시간 |
| ⑤ | **흐름 청크 사양서** — `flow_overview`/`flow_branch`/`flow_stage` 실제 문장 예시 + 청크 ID 규칙 | 답변 품질 논의(왜 이렇게 답하나)와 2차 검수 화면(UI-16) 설계의 입력. **Qdrant 포인트·payload 부분은 5.4절로 들어갔고, 남은 것은 실제 등록본에서 뽑은 문장 예시** | 1시간 |
| ⑥ | **설정·전제 체크리스트** — `FLOWCHART_GEOM_ENABLED`·`FLOWCHART_IMAGE_ENABLED`·`EXCEL_VLM_*`·`VLM_*`의 의미·의존(LibreOffice 설치, GPU 서버), 켜는 절차, **재등록 필요**, 되돌리는 방법 | `.env.example` 주석 외에 운영 반영 문서가 없음. "이미 적재한 문서는 바뀌지 않는다"가 가장 많이 놓치는 전제 | 1시간 |
| ⑦ | **적재 시간·자원 측정표** — 시트당 `geom_ms`/`chunk_ms`/`image_ms`, 구역당 PNG 약 5초, 샘플 250청크·그림 3장 22초 | 운영 서버 적용 판단(등록 지연 허용치) 근거. 로그에는 있으나 정리본이 없음 | 1시간 |
| ⑧ | **미결 결정서 1장** — 적재 중 VLM 호출 연결 여부, `sop` 우선순위로 빠지는 흐름도 시트 처리, 검수 전 결과의 답변 사용 | `TODO(결정필요:)`가 코드에만 남아 있어 추적이 안 됨 | 30분 |

> ①~③은 **다음 작업 전에** 있어야 하는 것(판정·결정 불가), ④~⑧은 운영 이관·2차 설계 전에 있으면 되는 것으로 본다.

---

## 8. 변경 파일

없음(분석·문서만). 새로 만든 파일 2개:

- `docs/design/흐름도_VLM_처리_프로세스흐름도_20261201.html`
- `docs/design/reports/flowchart-vlm-process-flow-20261201.md` (이 파일 — 2026-12-01 보완: **5.4절 Qdrant 포인트·payload** 추가)

## 9. 요구사항 정의서·기능 목록에 반영할 것

- R3-4 비고: "XML + **좌표 보강 + 공정단계 이름 매칭**(결정적), VLM은 좌표로 못 찾은 선이 남을 때만 대상 — 적재 중 호출은 미연결. 설정으로 켬" (D-24와 같은 취지, 현재 구현 상태를 명시)
- 1차/2차 구분표: "흐름도 분기 자동 해석"은 1차 시범(설정 기본 꺼짐), 흐름도 뷰어(UI-06)·검수(UI-16)·API-07은 2차 유지
