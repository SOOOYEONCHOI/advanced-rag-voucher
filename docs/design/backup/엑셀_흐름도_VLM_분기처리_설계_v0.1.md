# 엑셀 흐름도 VLM 해석·임베딩 분기 처리 설계 v0.1

> 작성 2026-11-26 · 대상: `NEOCON_SAMPLE_XLSX.xlsx` 「제조공정도」 시트 Flow Chart
> 관련 ID: R3-4(공정 흐름도 인식 / 2차 "흐름도 분기 해석"), R7-1·N-7(용도별 모델 교체), D-08(흐름도 범위), F-3-01(엑셀 처리기)
> **범위 주의**: 변경로그 D-08은 "분기·병렬 자동 해석"을 2차로 둔다. 이 설계는 사용자 요청(2026-11-26)으로 2차 항목을 **흐름도 한 종류만** 먼저 하는 것이다. 기본값은 꺼짐(절대 규칙 6).
> 원본 문서 내용(도형 문구·셀 값)은 이 문서에 옮기지 않고 구조·건수만 적는다(절대 규칙 3).

---

## 1. 파일 분석 결과

### 1.1 통합 문서 구성
- 시트 18개. excel_ingest 분류 결과 `flowchart` 유형은 **「제조공정도」 1개뿐**이다(시트 순번 2, 판별 근거: 도형 간 연결선 28개 ≥ 8).
- 나머지 시트는 `sop`(조립 4종), `inspection`·`list`·`reference`·`register` 등이며 흐름도 연결선 조건을 만족하지 않는다.

### 1.2 「제조공정도」 시트 배치
| 영역 | 위치 | 내용 |
|---|---|---|
| 머리 정보 | 2~5행 | 제목, 결재란(작성·검토·승인), 제정일·개정 번호·모델 |
| 표 머리글 | 7행 | No / 공정단계 / **Flow Chart(D~L 병합)** / 주요 작업 / 구성 요소 / 사용 Tool / 작업 가이드 / 검사 항목 / 검사 방법 / 검사 기준 / 주기 / 관련 부서 / 관련 양식 / 비고 |
| 공정단계 표 | 8~45행 | 13단계. 1단계는 15행(8~22), 3단계 5행, 11단계 4행 등 행 높이가 단계마다 다르다 |
| 흐름도 | D~L열, 8~44행 | **셀 위에 얹은 도형(DrawingML)**. 셀 값이 아니다 |

- 인쇄 영역이 지정돼 있지 않다(전체 사용 범위 B2:W45).
- 흐름도 칸(D~L)의 셀은 비어 있고, 오른쪽 열(M~W)의 텍스트는 이미 `flow_stage` 청크 13개로 적재된다.

### 1.3 흐름도 도형 구조 (drawing1.xml)
- **그림(이미지) 0개** — 이 시트의 drawing에는 이미지 관계가 없다. 흐름도 전체가 도형·연결선이다.
  → VLM에 넣으려면 **시트 영역을 이미지로 렌더링하는 단계가 반드시 필요**하다(이미지 추출로는 얻을 수 없음).
- 앵커 5개: 큰 그룹 3개(입고~작업 완료 본류 8~33행 / Set up 블록 34~41행 / VOC 블록 42~44행) + 떠 있는 단독 도형 1개 + 삼각형 1개.
- 그룹 중첩 최대 4단계(그룹 안 그룹).

| 종류 | 개수 | 의미 |
|---|---|---|
| `rect` | 41 | 공정·작업 상자, 성적서·Sheet 이름 상자, OK/NG 라벨 상자 |
| `roundRect` | 7 | 시작·종료(터미널) |
| `flowChartDecision` | 5 | 검사 분기(마름모) — OK/NG로 갈림 |
| `flowChartPreparation` | 1 | 준비 단계 |
| `triangle` | 1 | 표시 기호 |
| 연결선 `straightConnector1` / `bentConnector2·3` | 36 / 12 | 화살표 |

### 1.4 현재 excel_ingest 결과(XML만으로 만든 흐름 그래프)
| 항목 | 값 | 문제 |
|---|---|---|
| 글자 있는 노드 | 46 | — |
| XML로 확정된 연결 | 28 | 연결선 양 끝이 도형에 붙은 것만 |
| **미연결 연결선** | **20** | 한쪽 또는 양쪽 끝이 도형에 안 붙음(모선·분기선) → 그래프에서 빠짐 |
| **고립 노드** | **12** | 검사 성적서 상자 등 어떤 연결에도 안 잡힘 |
| OK/NG 라벨 도형 | 8 | 어느 연결선의 라벨인지 XML에 정보 없음 → **분기 조건이 사라짐** |
| 공정단계 매핑 | 행 위치 기준 | 도형이 표 행과 어긋난 구간은 부정확(README 알려진 한계) |

- 현재 적재 청크 `flow_overview` 1개: `A → B` 28줄 + "미연결 20건은 VLM 보강 필요" 문구. `vlm_status = "pending(required)"`, `review_status = "needs_review"`.
- 즉 "수입 검사에서 NG가 나면?", "중간 검수 다음 공정은?" 같은 **분기·순서 질문에 답할 근거가 청크에 없다**. VLM이 메워야 하는 부분은 정확히 ① 미연결 20건 ② 고립 12건 ③ OK/NG 8건 ④ 노드↔공정단계 매핑이다.

### 1.5 이미 있는 기반
| 기반 | 위치 | 이 설계에서 쓰는 방법 |
|---|---|---|
| 시트 분류 `flowchart` | `excel_ingest/sheet.py: classify` | 분기 판정 기준(시트 이름이 아니라 유형으로 판단) |
| 흐름 그래프 IR | `excel_ingest/parser.py: _flow_graph` | VLM 입력(노드 목록·확정 연결)과 병합 기준 |
| 시트 범위 → PDF | `app/services/sheet_preview_service.py` + `scripts/sheet_preview_worker.py`(LibreOffice UNO, 별도 프로세스) | 흐름도 영역 렌더링 |
| PDF → PNG | 컨테이너에 `poppler-utils`(pdftoppm) 설치됨 | PNG 변환 |
| 흐름 그래프 저장 | `tb_flow_graphs`(nodes/edges/unresolved_json, `vlm_status`, `review_status`) | VLM 병합 결과 저장(스키마 변경 없이) |
| 청크 변환 | `app/ingest/excel_chunks.py` | VLM 청크를 같은 메타데이터 이름으로 적재 |

---

## 2. 분기 처리 설계 원칙

1. **excel_ingest는 고치지 않는다**(절대 규칙 5). `parse_workbook()` 결과(`ParseResult.ir`, `.chunks`)를 받아 **백엔드 쪽 후처리 단계**에서 VLM을 붙인다.
2. **시트 이름으로 분기하지 않는다.** 「제조공정도」라는 이름이 아니라 `section_type == "flowchart"` + 흐름 그래프에 빈 곳이 있는지로 판단한다. 다른 모델의 공정도도 같은 규칙으로 잡힌다.
3. **처리 종류(kind) 등록 방식**으로 만든다. 지금은 `flowchart` 하나만 등록하고, 나중에 `figure`(성적서 안 그림), `shape_diagram`(흐름도 외 도형 그림) 등을 **처리기 클래스 하나 추가 + 설정값에 이름 추가**로 늘린다.
4. **XML이 기준, VLM은 보강.** VLM에게 그래프를 새로 그리게 하지 않는다. XML에서 뽑은 노드 목록(ID 부여)을 주고 "어느 ID에서 어느 ID로, 라벨은 무엇"만 답하게 한다. 목록에 없는 노드는 받지 않는다(환각 차단).
5. **실패해도 등록은 성공**(기본 정책). VLM이 응답하지 않거나 JSON이 깨지면 지금과 같은 XML 청크로 적재하고 `vlm_status=failed`로 남긴다.
6. 모델·주소는 설정값. 외부 API 호출 없음(GPU 서버 자체 서빙, 절대 규칙 7).

---

## 3. 전체 흐름

```
ChunkStep._run_excel_ingest (app/services/ingest_pipeline.py)
 ├─ run_excel_ingest()                         ← 기존: excel_ingest 파싱
 ├─ [신규] enrich_excel_visuals(result, path, settings)    EXCEL_VLM_ENABLED=false면 즉시 반환
 │    ├─ 1) detect   : 등록된 처리기별 대상 찾기  → [VlmTarget, ...]
 │    ├─ 2) cache    : (원본 해시, 시트, 범위, 모델, 프롬프트 버전) 같으면 이전 결과 재사용
 │    ├─ 3) render   : 시트 범위 → PDF(UNO) → PNG(pdftoppm) → (필요 시) 타일 분할
 │    ├─ 4) call     : VLM(OpenAI 호환 /v1/chat/completions, image_url base64)
 │    ├─ 5) validate : JSON 스키마·노드 ID·공정단계 번호 검사
 │    └─ 6) apply    : IR flow_graph 병합 + 청크 교체·추가 + 상태 기록
 ├─ plan_excel_images / link_excel_images      ← 기존
 ├─ excel_chunks_to_documents(result.chunks)   ← 기존(VLM 청크도 같은 경로로 변환)
 └─ flow_graph_rows(result.ir)                 ← 기존(병합된 그래프가 tb_flow_graphs로 저장)
```

- 위치를 `excel_chunks_to_documents()` **앞**으로 잡는 이유: VLM 청크가 기존 메타데이터 규칙(`sheet_name`·`source_key`·`chunk_key` 등)과 분할 규칙(`MAX_CHUNK_SIZE`)을 그대로 타고, 임베딩·Kiwi BM25·Qdrant 적재 코드는 손대지 않아도 된다.
- 재시도: VLM 결과는 `context.data["excel_vlm"]`에 넣어 체크포인트에 남긴다. 임베딩 단계 실패 후 재시도해도 VLM을 다시 부르지 않는다.

---

## 4. 분기 판정 (detect)

### 4.1 처리기 등록

```python
# app/ingest/excel_vlm/registry.py
class VisualHandler(Protocol):
    kind: str                                   # "flowchart"
    prompt_version: str                         # 프롬프트 바꾸면 올림 → 캐시 무효화
    def detect(self, ir: dict, settings) -> list[VlmTarget]: ...
    def build_messages(self, target: VlmTarget, images: list[bytes]) -> list[dict]: ...
    def parse(self, target: VlmTarget, raw: str) -> VlmOutcome: ...       # 검증 포함
    def apply(self, result: ParseResult, target: VlmTarget, outcome: VlmOutcome) -> None: ...

HANDLERS: dict[str, VisualHandler] = {"flowchart": FlowchartHandler()}
# 추후: "figure": FigureHandler(), "shape_diagram": ShapeDiagramHandler()
```

```python
@dataclass(frozen=True)
class VlmTarget:
    kind: str                 # 처리기 이름
    sheet_name: str
    sheet_index: int
    render_range: str         # 예: "B7:L45" (렌더링할 셀 범위)
    tiles: list[str]          # 범위를 나눈 경우 하위 범위들
    context: dict             # 처리기별 입력(흐름도: 노드·확정 연결·공정단계 목록)
    source_hash: str          # drawing 해시(캐시 키)
    reason: str               # 판정 근거(로그·요약에 남김)
```

### 4.2 flowchart 판정 규칙

| 순서 | 조건 | 결과 |
|---|---|---|
| 1 | `EXCEL_VLM_ENABLED=false` 또는 `"flowchart"`가 `EXCEL_VLM_KINDS`에 없음 | 건너뜀(기존 동작) |
| 2 | 시트 `section_type != "flowchart"` 또는 `flow_graph` 없음 | 대상 아님 |
| 3 | 숨김 시트(`state != visible`) | 대상 아님(`EXCEL_VLM_INCLUDE_HIDDEN`로 변경 가능) |
| 4 | `unresolved_connectors`·`isolated_nodes`·`edge_label_shapes`가 모두 0 | `skipped: XML로 완결` (VLM 불필요) |
| 5 | 노드 수 > `EXCEL_VLM_FLOW_MAX_NODES`(기본 120) | `skipped: 너무 큼` + 경고(타일 단위 처리는 2단계) |
| 6 | 그 밖 | **대상** — 근거 문자열 예: `미연결 20·고립 12·라벨 8` |

샘플 파일에서는 「제조공정도」 1건만 6번에 걸린다.

- **문서 하나당 VLM 대상 수 상한은 두지 않는다**(2026-11-26 사용자 결정). 조건에 맞는 대상은 모두 처리하고, 늘어나는 시간은 §7.6 처리 시간 로그로 확인한다.

### 4.3 렌더링 범위 계산
- 흐름 노드 `range`(A1)의 행·열 최소/최대로 도형 묶음 상자를 구한다 → 샘플은 D8:L44 부근.
- 공정단계 이름이 보여야 VLM이 노드↔단계를 맞출 수 있으므로 **번호 표의 No·공정단계 열과 머리글 행을 포함**한다 → `B7:L45`.
  - 공정단계 열은 `steps[].rows`와 표 머리글 행(`header_row`)에서 얻는다. 표를 못 찾으면 도형 상자만 쓴다.
- 오른쪽 M~W열(작업 내용)은 넣지 않는다. 이미 텍스트 청크로 있고, 넣으면 이미지가 넓어져 글자가 작아진다.

### 4.4 타일 분할
- 13단계·38행 높이라 한 장으로 렌더링하면 세로로 긴 이미지가 된다. 12B급 VLM은 입력 해상도가 제한돼 작은 상자 글자를 놓칠 수 있다.
- 규칙: 렌더링 PNG의 긴 변이 `EXCEL_VLM_TILE_MAX_PX`(기본 1600)를 넘으면 **공정단계 경계 행에서** 자른다(단계 중간을 자르지 않음). 앞뒤 타일은 1개 단계씩 겹친다.
- 앵커 묶음(본류 / Set up / VOC)이 단계 경계와 대체로 맞으므로 샘플은 2~3장 예상.
- **1단계 구현은 "전체 1장 + 타일 N장"을 한 요청에 같이 넣는 방식**으로 시작하고, 실측으로 정확도·토큰을 보고 "타일별 요청 후 병합"이 필요한지 판단한다(§10 실험 항목).

---

## 5. 렌더링 (render)

```python
# app/ingest/excel_vlm/render.py
def render_range_png(xlsx_path, sheet_name, cell_range, *, dpi, timeout) -> bytes:
    pdf = create_sheet_preview(Path(xlsx_path), sheet_name, cell_range,
                               work_root=..., python_executable=settings.sheet_preview_python,
                               soffice_executable=..., timeout_seconds=timeout,
                               cache_enabled=False, ...)
    # pdftoppm -r {dpi} -png -singlefile  → 여백 자르기(Pillow getbbox)
```
- 기존 시트 미리보기 Worker를 그대로 재사용한다(LibreOffice를 앱 프로세스 밖에서 실행, 장애 격리). 시트 미리보기 기능과 **같은 설정 이름**(UNO Python·soffice 경로·작업 폴더)을 쓴다.
- 확인 필요: Worker가 범위 지정 시 **도형을 함께 내보내는지**, 미리보기용 강조 표시를 켜는지. 강조가 들어가면 VLM 입력이 오염되므로 강조 끄는 인자를 Worker에 추가한다(백엔드 스크립트라 수정 가능, 규칙 5 대상 아님).
- 렌더링 결과 PNG는 **확인용 md 폴더(`{md_save_dir}/excel/{doc_key}/{job_id}/vlm/`)에만** 저장하고 DB·청크·API로 내보내지 않는다(권한 규칙 8 범위를 넓히지 않음). md 출력이 꺼져 있으면 저장하지 않는다.
- 실패(렌더링 시간 초과·LibreOffice 없음) → `vlm_status=failed:render`.

---

## 6. VLM 호출 (call)

### 6.1 설정값 (기본값은 기존 동작 유지)

| 이름 | 기본 | 설명 |
|---|---|---|
| `EXCEL_VLM_ENABLED` | `false` | 전체 스위치 |
| `EXCEL_VLM_KINDS` | `flowchart` | 켤 처리기 목록(쉼표). 추후 `flowchart,figure` |
| `EXCEL_VLM_API_URL` | (비움 → `VLLM_API_URL`) | VLM 서버 주소 |
| `EXCEL_VLM_MODEL_NAME` | (비움 → `VLLM_MODEL_NAME`) | 예: `gemma-4-12B-it` |
| `EXCEL_VLM_API_KEY` | (비움 → `VLLM_API_KEY`) | |
| `EXCEL_VLM_TIMEOUT` | `180` | 초 |
| `EXCEL_VLM_MAX_TOKENS` | `4096` | 흐름 JSON이 길다(노드 46개 기준 2~3천 토큰 예상) |
| `EXCEL_VLM_RENDER_DPI` | `200` | |
| `EXCEL_VLM_TILE_MAX_PX` | `1600` | §4.4 |
| `EXCEL_VLM_FLOW_MAX_NODES` | `120` | §4.2 |
| `EXCEL_VLM_ON_FAILURE` | `keep_xml` | `keep_xml`(등록 성공, XML 청크 유지) / `fail`(등록 실패) |
| `EXCEL_VLM_APPEND_STAGE_FLOW` | `true` | `flow_stage` 청크에 해당 단계 흐름 줄을 덧붙일지(§7.3) |

**모델 변수에 대한 권고**: 요청은 `VLLM_MODEL_NAME=gemma-4-12B-it`이지만 `VLLM_MODEL_NAME`은 **챗봇 답변 생성 모델**이기도 하다. 이것을 바꾸면 답변 모델까지 Gemma로 바뀐다. 그래서 `EXCEL_VLM_*`을 따로 두고, **비어 있을 때만 `VLLM_*`을 쓰게** 한다.
- 답변 모델도 Gemma로 바꿀 계획이면 `VLLM_MODEL_NAME`만 바꾸면 된다(별도 값 비움).
- 답변 모델은 그대로 두고 흐름도만 Gemma로 하려면 `EXCEL_VLM_API_URL`·`EXCEL_VLM_MODEL_NAME`만 채운다(GPU 3번 VLM 서버).
- `tb_model_config`의 `VLM` 용도(D 변경로그 R7-1)와 연결하는 것은 모델 관리 화면 작업 때 한다. 이번에는 설정값만 쓴다(`TODO(결정필요: tb_model_config VLM 활성 모델을 우선할지)`).

### 6.2 클라이언트
- `app/clients/vision_client.py`(신규). 기존 `LLMClient.chat()`은 `stop`·`enable_thinking` 같은 답변용 값을 고정으로 넣으므로 그대로 쓰지 않는다. 공유 `httpx.AsyncClient`(`get_shared_async_client`)는 재사용한다.
- 요청 형식(OpenAI 호환, vLLM):
```json
{"model": "<EXCEL_VLM_MODEL_NAME>", "temperature": 0, "max_tokens": 4096,
 "messages": [
   {"role": "system", "content": "<흐름도 해석 지시>"},
   {"role": "user", "content": [
     {"type": "text", "text": "<노드 목록·확정 연결·공정단계 목록·출력 형식>"},
     {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}
   ]}],
 "response_format": {"type": "json_schema", "json_schema": {"name": "flow", "schema": {...}}}}
```
- `response_format`(구조화 출력)을 서버가 거부하면(400) 한 번 빼고 다시 부르고, 응답에서 첫 `{`~마지막 `}`를 잘라 파싱한다.
- 재시도 1회(시간 초과·5xx). 문서 단위로 동시에 1건만 부른다(GPU 3번 TTS와 같이 씀).

---

## 7. 흐름도 처리기 상세 (FlowchartHandler)

### 7.1 프롬프트 입력 (텍스트 부분)
XML 결과를 VLM이 쓰기 쉬운 짧은 ID로 바꿔 준다.
```
[공정단계] 1. … / 2. … / … / 13. …          ← steps[].no, title
[노드] N01(시작) … / N02(판단) … / N03(작업) … ← flow_graph.nodes, geom → 시작·종료/판단/작업/준비/문서
[확정 연결] N01→N02, N02→N05, …              ← flow_graph.edges (source=xml)
[분기 라벨] OK ×4, NG ×4                       ← edge_label_shapes 개수만
```
지시 요점:
- 이미지에서 화살표를 보고 **확정 연결에 빠진 연결을 추가**한다. 확정 연결이 틀렸다고 보이면 `disputed`로 표시만 한다(삭제하지 않음).
- 판단 노드에서 나가는 연결에는 `OK`/`NG`/기타 라벨을 단다.
- 각 노드가 속한 공정단계 번호를 단다(왼쪽 공정단계 열 기준).
- 목록에 없는 상자는 만들지 말고, 보였는데 목록에 없으면 `unknown_boxes`에 글자만 적는다.
- 전체 흐름을 한국어로 5~15문장 요약한다(분기·되돌아가기 포함).

### 7.2 출력 스키마와 검증
```json
{
  "edges": [{"from": "N02", "to": "N05", "label": "OK", "status": "added|confirmed|disputed"}],
  "node_stage": [{"node": "N02", "stage_no": 1}],
  "unknown_boxes": ["…"],
  "summary": "…"
}
```
| 검사 | 위반 시 |
|---|---|
| JSON 파싱·스키마 | 전체 실패 → `failed:parse` |
| `from`·`to`가 노드 목록에 있음 | 해당 연결만 버림, 버린 건수 기록 |
| 자기 자신 연결, 중복 | 버림 |
| `stage_no`가 1~단계 수 안 | 버리고 XML 행 기준 매핑 유지 |
| 추가 연결이 0건이고 요약도 비었음 | `failed:empty` |
| 판단 노드의 OK/NG 라벨 수 ≤ 라벨 도형 수(8) + 여유 2 | 넘으면 경고만(검수 대상 표시) |

### 7.3 병합(apply)과 적재 청크
**IR 병합** (`result.ir` 해당 시트의 `flow_graph`):
- `edges`에 VLM 추가분을 `{"source": "vlm", "label": ..., "verified": false}`로 더한다. XML 연결은 그대로(`source: "xml"`), VLM이 `disputed`라 한 XML 연결은 `"vlm_disputed": true`만 붙인다.
- `nodes[].stage_no`: VLM 값이 XML 행 기준 값과 다르면 VLM 값을 쓰고 `stage_source: "vlm"`, 원래 값은 `stage_no_xml`로 둔다.
- `vlm_status = "done"`, `vlm_model`, `vlm_prompt_version`, `review_status = "needs_review"` 유지(1차 D-08: 검수는 확인용 md).
- `tb_flow_graphs`는 `edges_json`·`nodes_json`·`vlm_status` 기존 컬럼으로 저장된다 → **Alembic 변경 없음**. VLM 원문·모델명은 `excel_ingest` 요약 JSON(`summary_json.vlm`)에 넣는다.

**청크** (`result.chunks`에 덧붙이거나 바꾼다 — excel_ingest 코드는 그대로):
| 청크 | 처리 | content_type | 내용 |
|---|---|---|---|
| `flow_overview` (기존) | **교체** | `flow_overview` | 머리말 `[모델 > 시트 > 공정 흐름]` + 병합 그래프를 **분기 포함 순서 목록**으로 (`판단 → OK: … / NG: …`). "VLM 보강 필요" 문구 제거 |
| `flow_vlm_summary` (신규) | 추가 | `flow_summary` | VLM 한국어 요약(자연어 질문 검색용) |
| `flow_stage` N개 (기존) | 덧붙임(설정) | 그대로 | 끝에 `흐름: 이전 단계 … → 이 단계 노드들 → 다음(OK: …, NG: …)` 한두 줄 |

- 메타데이터: 기존 `vlm_status` 외에 `vlm_model`, `source: "vlm"`(신규 청크만). 청크 키는 `{doc_key}:{시트}:flow_summary:0` 형식으로 기존 규칙을 따른다 → `source_key`가 버전 간 안정적.
- `flow_stage`에 덧붙이는 이유: 사용자는 "중간 검수에서 NG면?"처럼 **단계 이름으로 묻는다**. 단계 청크에 분기 정보가 있어야 하이브리드 검색에서 그 단계 청크가 잡히고, 답변에 작업 내용·검사 기준과 분기가 함께 들어간다.
- 출처 표시: 신규 청크는 `source_range`를 렌더링 범위(`B7:L45`)로 둔다 → 기존 시트 미리보기(출처 보기)에서 흐름도 영역이 열린다.

### 7.4 실패 시
| 상황 | `vlm_status` | 적재 |
|---|---|---|
| 꺼짐·대상 아님 | 기존 값(`pending(required)`) 또는 `skipped:<이유>` | 지금과 같음 |
| 렌더링 실패 | `failed:render` | XML 청크 그대로 |
| 호출 실패·시간 초과 | `failed:call` | XML 청크 그대로 |
| JSON 실패·빈 결과 | `failed:parse` / `failed:empty` | XML 청크 그대로 |
| `EXCEL_VLM_ON_FAILURE=fail` | 위와 같음 | **등록 실패**(작업 실패 사유에 표시) |

등록 결과 요약(`summary.vlm`)에 대상 수·성공·실패·추가 연결 수·버린 연결 수·소요 시간을 남겨 문서 관리 화면(UI-12) 등록 결과에 경고로 보인다.

### 7.5 캐시
- 키: `sha256(원본 파일 해시 | 시트명 | 렌더 범위 | drawing source_hash | 모델명 | prompt_version)`.
- 저장: `{md_save_dir}/excel/_vlm_cache/{key}.json`(md 출력 위치 재사용). 같은 파일 재등록·최신본 재적재·임베딩 프로필 재색인에서 VLM을 다시 부르지 않는다.
- 비활성: `EXCEL_VLM_CACHE=false`.

### 7.6 처리 시간 로그
기존 엑셀 처리 로그(`[EXCEL][step=parse] 완료 filename=… summary=…`)와 같은 형식으로 `step=vlm`을 남긴다. 시간은 `time.perf_counter()`로 재고 밀리초 정수로 쓴다.

**대상 1건마다 (INFO, 성공·실패·캐시 적중 모두)**
```
[EXCEL][step=vlm] 대상 완료 job_id=… filename=… kind=flowchart sheet=제조공정도 range=B7:L45 status=done
  cache=miss tiles=3 image_px=1600x2480 render_ms=8420 call_ms=31250 validate_ms=4 apply_ms=2 total_ms=39690
  prompt_tokens=… completion_tokens=… model=gemma-4-12B-it edges_added=18 edges_dropped=1
```
- `render_ms`: PDF 생성 + PNG 변환 + 타일 분할. `call_ms`: VLM 요청 시작~응답 수신(재시도 포함). 재시도가 있으면 `retries=1`, `call_ms_first=…`도 남긴다.
- 캐시 적중이면 `cache=hit`, `render_ms`·`call_ms`는 0, `cache_ms`만 남긴다.
- 실패면 WARNING 수준, `status=failed:call` 등과 **실패 시점까지 잰 값**을 남긴다(예: 시간 초과면 `call_ms`가 `EXCEL_VLM_TIMEOUT`에 가깝게 찍힘).
- 토큰 수는 응답의 `usage`가 있을 때만 남긴다.

**문서 1건마다 (INFO, 끝에 한 번)**
```
[EXCEL][step=vlm] 완료 job_id=… filename=… targets=1 done=1 failed=0 skipped=0 cache_hit=0
  detect_ms=1 total_ms=39702 parse_ms=2310
```
- `parse_ms`(excel_ingest 파싱 시간)를 같은 줄에 넣어, 등록 시간 중 VLM이 얼마를 차지하는지 한 줄로 비교한다. 현재 `run_excel_ingest`는 파싱 시간을 따로 재지 않으므로 `_run_excel_ingest`에서 재서 넘긴다.
- 꺼져 있으면(`EXCEL_VLM_ENABLED=false`) 로그를 남기지 않는다(기존 로그량 유지).
- 판정 결과 건너뛴 대상은 DEBUG로 `대상 제외 sheet=… reason=XML로 완결` 등을 남긴다.

**등록 결과 요약에도 저장**: 같은 수치를 `summary.vlm`(`excel_ingest` 요약 JSON → 등록 기록)에 넣는다.
```json
"vlm": {"total_ms": 39702, "targets": [{"kind": "flowchart", "sheet": "제조공정도", "status": "done",
        "cache": "miss", "render_ms": 8420, "call_ms": 31250, "total_ms": 39690, "model": "gemma-4-12B-it"}]}
```
로그를 볼 수 없는 운영 환경에서도 등록 기록 조회로 처리 시간을 확인할 수 있게 하려는 것이다.

**로그에 남기지 않는 것**(절대 규칙 3): 이미지 base64, 프롬프트 본문, VLM 응답 원문, 도형 문구. 응답 원문은 확인용 md 폴더(`vlm/`)에만 둔다. `EXCEL_VLM_API_URL` 값도 로그에 쓰지 않는다(모델명만).

---

## 8. 추후 처리 종류 추가 방법

| kind(예정) | 대상 판정 | 입력 이미지 | 결과 |
|---|---|---|---|
| `flowchart` (이번) | `section_type=flowchart` + 그래프 빈 곳 | 시트 범위 렌더링 | 그래프 병합 + 흐름 청크 |
| `figure` | excel_ingest `_vlm_decision`이 `pending`인 이미지(성적서·체크시트 안 그림, 주변 글 부족) | **추출 이미지 그대로**(렌더링 불필요) | 이미지 설명 청크(`image` 청크 본문 보강) |
| `shape_diagram` | 흐름도가 아닌 시트에서 글자 도형이 많고 연결선 < 8 | 시트 범위 렌더링 | 도식 설명 청크 |
| `table_image` | 표를 캡처해 붙인 그림 | 추출 이미지 | 표 텍스트화 청크 |

추가 절차: ① `VisualHandler` 구현 클래스 1개 ② `HANDLERS`에 등록 ③ `EXCEL_VLM_KINDS`에 이름 추가 ④ 처리기별 테스트. 렌더링·호출·캐시·실패 처리·요약은 공통 코드라 다시 만들지 않는다.

---

## 9. 파일 목록

| 구분 | 파일 | 내용 |
|---|---|---|
| 신규 | `adrag_backend/app/ingest/excel_vlm/__init__.py` | `enrich_excel_visuals()` 진입점(설정 확인·처리기 순회·요약) |
| 신규 | `adrag_backend/app/ingest/excel_vlm/registry.py` | `VisualHandler`·`VlmTarget`·`VlmOutcome`·`HANDLERS` |
| 신규 | `adrag_backend/app/ingest/excel_vlm/render.py` | 범위 → PNG, 타일 분할 |
| 신규 | `adrag_backend/app/ingest/excel_vlm/cache.py` | 결과 캐시 |
| 신규 | `adrag_backend/app/ingest/excel_vlm/flowchart.py` | 판정·프롬프트·검증·병합·청크 생성 |
| 신규 | `adrag_backend/app/clients/vision_client.py` | OpenAI 호환 이미지 입력 호출 |
| 수정 | `adrag_backend/app/core/config.py` | `EXCEL_VLM_*` 설정 |
| 수정 | `adrag_backend/app/services/ingest_pipeline.py` | `_run_excel_ingest`에 호출 1곳 + `context.data["excel_vlm"]` + 파싱 시간(`parse_ms`) 측정·전달(§7.6) |
| 수정 | `adrag_backend/scripts/sheet_preview_worker.py` | (확인 후) 강조 끄기 인자 |
| 수정 | `.env.example`(이름만) | 새 설정 이름 |
| 신규 | `adrag_backend/tests/ingest/test_excel_vlm_flowchart.py` | 판정·검증·병합·실패 정책(VLM은 가짜 응답) |
| 신규 | `adrag_backend/scripts/try_excel_vlm.py` | 개발용: 파일 1개로 렌더링·호출·결과 md만 만들어 보기(적재 안 함) |
| 변경 없음 | `adrag_backend/excel_ingest/*` | 절대 규칙 5 |
| 변경 없음 | DB 스키마 | `tb_flow_graphs` 기존 컬럼 사용 |

모든 수정 위치에 `2026.11.26(sooyeon.choi) 추가 - 엑셀 흐름도 VLM 해석` 형식 주석.

---

## 10. 검증 계획

1. **사전 실험**(구현 전, `try_excel_vlm.py`):
   - 렌더링 PNG에 도형·연결선·OK/NG 글자가 모두 보이는지(LibreOffice 그룹 도형 위치 어긋남 여부).
   - 한 장 vs 타일 2~3장 정확도·응답 시간·토큰 비교.
   - `gemma-4-12B-it`가 `response_format` json_schema를 지원하는지(vLLM 버전 의존).
2. **정답 비교**: 관리자가 확인용 md에서 흐름도 연결 정답표(노드 ID 쌍 + 라벨)를 만든다(**로컬에만 두고 저장소에 넣지 않음**). 지표: 미연결 20건 중 복구율, OK/NG 라벨 정확도, 단계 매핑 정확도, 버린(환각) 연결 수. 통과 기준 제안: 연결 재현율 ≥ 0.9, 잘못된 추가 연결 ≤ 2건.
3. **검색 평가**: `scripts/eval_excel_retrieval.py`에 흐름 질문 5~10개(분기·다음 공정·되돌아가기) 추가 → 켜기 전/후 Recall@5 비교.
4. **단위 테스트**: 가짜 VLM 응답으로 ① 대상 판정(꺼짐·완결 그래프·큰 그래프) ② 없는 노드 ID 버림 ③ JSON 깨짐 → XML 유지 ④ `fail` 정책 ⑤ 캐시 적중 ⑥ 꺼졌을 때 청크가 지금과 완전히 같음 ⑦ 처리 시간 로그(§7.6): 성공·실패·캐시 적중마다 `step=vlm` 줄과 `*_ms` 항목이 찍히고 `summary.vlm`에 같은 값이 들어가는지, 이미지·응답 원문이 로그에 없는지(caplog로 확인). 원본 파일 내용은 테스트 데이터로 쓰지 않고 가짜 IR을 만든다.

---

## 11. 결정 필요 사항

| # | 질문 | 권고 |
|---|---|---|
| Q1 | 모델 설정: `VLLM_MODEL_NAME`을 바꾸는가, `EXCEL_VLM_MODEL_NAME`을 따로 두는가 | 따로 두고 비면 `VLLM_*` 사용(§6.1). 답변 모델이 바뀌는 부작용 방지 |
| Q2 | VLM 성공 시 기존 `flow_overview` 청크를 **교체**하는가, XML판을 **같이** 두는가 | 교체(같은 내용 두 벌이면 검색 결과를 차지함). XML판은 `tb_flow_graphs`·md에 남음 |
| Q3 | VLM 실패 시 등록을 실패시키는가 | `keep_xml`(등록 성공 + 경고) |
| Q4 | VLM이 추가한 연결(검수 전)을 답변에 그대로 쓰는가 | 1차는 그대로 쓰되 md 검수로 확인(D-08과 같은 수준). 검수 화면 UI-16은 2차 |
| Q5 | `tb_model_config`의 VLM 활성 모델을 이 기능이 따르게 하는가 | 이번엔 설정값만, 모델 관리 연동은 별도 작업 |
| Q6 | 변경로그에 "D-08 흐름도 분기 해석 1차 앞당김(설정으로 켬)" 항목을 추가하는가 | 추가(문서 우선순위 2 반영) |

## 12. 요구사항 정의서·기능 목록에 반영할 것
- R3-4: 1차 비고에 "흐름도 분기 해석(VLM 보강) 시범 — `EXCEL_VLM_ENABLED`로 켬" 추가.
- 기능 목록: 엑셀 처리기 하위에 "시각 요소 VLM 해석(처리 종류 등록식, 1단계 flowchart)" 기능 추가.
