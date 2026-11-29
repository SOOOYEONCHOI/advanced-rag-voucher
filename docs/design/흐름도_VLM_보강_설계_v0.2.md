# 흐름도 VLM 보강 설계 v0.2 — 제조공정도(Gemma-4-12B-it)

> 작성 2026-11-26 · 상태: **설계안(승인 전, 구현 없음)**
> 통합 이력: `backup/흐름도_VLM_보강_설계_v0.1.md`(2026-11-16, 좌표 보강·노드 ID 표시·검증 규칙) + `backup/엑셀_흐름도_VLM_분기처리_설계_v0.1.md`(2026-11-26, 처리 종류 등록식·처리 시간 로그·실패 정책)를 이 문서 하나로 합쳤다. 두 문서는 참고용이며 **이 문서를 따른다**.
> 관련 ID: R3-4(공정 흐름도 인식 / 2차 "흐름도 분기 해석"), R3-5(연결 검수), R7-1·N-7(용도별 모델 교체), D-08(흐름도 범위), F-3-01(엑셀 처리기)
> 기준 코드: `excel_ingest/parser.py`(`_flow_graph`, `build_chunks`), `excel_ingest/ooxml.py`(`_xfrm`, `_group_positions`), `app/services/ingest_pipeline.py`(`ChunkStep._run_excel_ingest`), `app/ingest/records.py`(`flow_graph_rows`), `app/services/sheet_preview_service.py`
> 원본 문서 내용(도형 문구·셀 값)은 이 문서에 옮기지 않고 구조·건수만 적는다(절대 규칙 3).

**요약:** VLM에게 "흐름도를 읽고 설명하라"고 맡기지 않는다. ① XML로 확정한 연결 → ② 도형 좌표 계산으로 붙일 수 있는 연결 → ③ 그래도 남은 연결과 OK/NG 분기만 Gemma에게 묻는다. 이미지에 노드 ID를 표시하고, 답은 그 ID 안에서만 고르게 한다. 흐름도는 처리 종류(kind) 등록 구조의 첫 번째 처리기로 만들어, 나중에 다른 시각 요소(성적서 그림 등)를 같은 틀로 추가한다.

---

## 0. 시작 전에 확인할 것

- **범위:** 변경로그 D-08에서 "분기·병렬 자동 해석"은 **2차 항목**이다. 사용자 요청(2026-11-16·11-26)으로 진행하며, 앞당긴다는 결정을 변경로그에 새 항목으로 남긴다(§13 결정 1). 기본값은 꺼짐(절대 규칙 6).
- **기존 파서는 그대로 둔다:** 절대 규칙 5에 따라 `excel_ingest/`는 수정하지 않는다. `parse_workbook()` 결과(`ParseResult`)를 받아 새 모듈에서 보강한다. `excel_ingest.ooxml`은 가져다 쓰기(import)만 한다.
- **Gemma 서버(GPU 3번, 8111):** 현재 테스트용이라 부팅 시 자동으로 켜지지 않는다. VLM이 꺼져 있거나 응답이 없어도 적재는 실패하지 않게 한다(기본 정책).
- 모델은 사내 GPU 자체 서빙이며 외부 API 호출이 없다(절대 규칙 7).
- **확정된 결정:** 문서 하나당 VLM 대상 수 상한은 두지 않는다(2026-11-26). 늘어나는 시간은 §10 처리 시간 로그로 확인한다.

---

## 1. 샘플 파일 분석 결과 (`NEOCON_SAMPLE_XLSX.xlsx`, 현재 `parse_workbook` 기준)

### 1.1 통합 문서
- 시트 18개. `flowchart` 유형은 **「제조공정도」 1개뿐**(시트 순번 2, 판별 근거: 도형끼리 이은 연결선 28개 ≥ 8).
- SOP 시트에도 연결선이 있지만(예: FAN Module 조립 17개) 사진에 붙은 지시선이라 흐름도 대상이 아니다.

### 1.2 「제조공정도」 시트 배치
| 영역 | 위치 | 내용 |
|---|---|---|
| 머리 정보 | 2~5행 | 제목, 결재란, 제정일·개정 번호·모델 |
| 표 머리글 | 7행 | No / 공정단계 / **Flow Chart(D~L 병합)** / 주요 작업 / 구성 요소 / 사용 Tool / 작업 가이드 / 검사 항목 / 검사 방법 / 검사 기준 / 주기 / 관련 부서 / 관련 양식 / 비고 |
| 공정단계 표 | 8~45행 | 13단계. 단계마다 행 높이가 다르다(1단계 15행, 3단계 5행, 11단계 4행 등) |
| 흐름도 | D~L열, 8~44행 | **셀 위에 얹은 도형(DrawingML)**. 셀 값이 아니다 |

- 인쇄영역 없음(사용 범위 B2:W45). 오른쪽 M~W열 텍스트는 이미 `flow_stage` 청크 13개로 적재된다.

### 1.3 흐름도 도형 구조
- **그림(이미지) 0개.** 흐름도 전체가 도형·연결선이다 → VLM에 넣을 이미지를 **렌더링해야 한다**.
- 앵커 5개: 큰 그룹 3개(입고~작업 완료 본류 8~33행 / Set up 블록 34~41행 / VOC 블록 42~44행) + 단독 도형 1개 + 삼각형 1개. 그룹 중첩 최대 4단계.

| 종류 | 개수 | 의미 |
|---|---|---|
| `rect` | 41 | 공정 상자, 성적서·Sheet 이름 상자, OK/NG 라벨 상자 |
| `roundRect` | 7 | 시작·종료 |
| `flowChartDecision` | 5 | 검사 분기(마름모) |
| `flowChartPreparation` | 1 | 준비 |
| `triangle` | 1 | 표시 기호 |
| 연결선 직선 / 꺾은선 | 36 / 12 | 화살표 |

### 1.4 XML만으로 만든 흐름 그래프
| 항목 | 값 |
|---|---|
| 글자 있는 노드 | 46 (사각형 33, 둥근 사각형 7, **판단 5**, 준비 1) |
| XML로 확정된 연결 | 28 |
| **연결 대상을 모르는 선** | **20** (끝점만 없음 10, 양 끝 없음 9, 시작점만 없음 1) |
| 연결 없는 노드 | 12 |
| OK/NG 라벨 도형 | 8 (어느 선에 붙는지 정해지지 않음) |

- 양 끝이 없는 선 9개는 대부분 선끼리 이어지는 모선(분기선)으로 보인다.
- 노드→공정단계 매핑은 행 위치 기준이라 3~8단계 구간이 어긋날 수 있다(`excel_ingest/README.md`).
- 현재 청크 `flow_overview`는 `A → B` 28줄 + "미연결 20건 VLM 보강 필요"뿐이라 **분기(OK/NG)·다음 공정 질문에 답할 근거가 없다.**

### 1.5 재사용할 기반
| 기반 | 위치 | 쓰는 곳 |
|---|---|---|
| 시트 분류 `flowchart` | `excel_ingest/sheet.py: classify` | 대상 판정(시트 이름 대신 유형) |
| 흐름 그래프 IR | `excel_ingest/parser.py: _flow_graph` | 보강 입력·병합 기준 |
| 도형 좌표 | `excel_ingest/ooxml.py: _xfrm`, `_group_positions` | L1 좌표 보강(뒤집기·회전은 읽지 않으므로 새 모듈에서 추가로 읽음) |
| 시트 범위 → PDF | `sheet_preview_service._render_sheet_preview` + `scripts/sheet_preview_worker.py`(LibreOffice UNO, 별도 프로세스) | L3 렌더링 |
| PDF → PNG | `pypdfium2`(pdfplumber 의존 패키지, 설치됨) + Pillow | L3 렌더링(새 패키지 없음, Windows 로컬에서도 동작) |
| 흐름 그래프 저장 | `tb_flow_graphs`(nodes/edges/unresolved_json, `vlm_status`, `review_status`) | L7 저장(스키마 변경 없이) |

**시간 영향:** 유형 판정은 `parse_workbook()`이 이미 모든 시트에 대해 하고 있으므로 추가 파싱 시간이 없다. 시간이 드는 것은 대상 시트의 렌더링·VLM 호출뿐이다.

---

## 2. 설계 원칙

1. **excel_ingest 수정 없음** — 결과(`ParseResult.ir`, `.chunks`)를 백엔드 후처리로 바꾼다.
2. **시트 이름이 아니라 유형으로 판단** — `section_type == "flowchart"` + 그래프에 빈 곳이 있는지.
3. **처리 종류 등록 구조** — 지금은 `flowchart`만. 추후 처리기 클래스 하나 + 설정값 이름 추가로 늘린다(§11).
4. **결정적 계산 먼저, VLM은 마지막** — XML → 좌표 보강 → VLM 순. 앞 단계가 확정한 연결은 뒤 단계가 덮어쓰지 않는다.
5. **노드 ID 안에서만 답하게** — 이미지에 ID를 표시하고, 목록 밖 ID·새 문구는 받지 않는다.
6. **실패해도 등록은 성공**(기본) — XML·좌표 결과로 적재하고 상태만 남긴다.
7. 모델·주소·켜고 끄기는 모두 설정값.

---

## 3. 전체 흐름

```
ChunkStep._run_excel_ingest (app/services/ingest_pipeline.py)
 ├─ [L0] run_excel_ingest()            기존 그대로. parse_ms 측정 추가
 ├─ enrich_excel_visuals(result, path, settings)        ← 신규 진입점 1곳
 │    └─ 등록된 처리기마다(지금은 flowchart):
 │       [L1] 좌표 보강      결정적 계산, 비용 없음 (FLOWCHART_GEOM_ENABLED)
 │       [L2] VLM 필요 판정  ── 필요 없음 / 캐시 적중 ──► [L6]
 │       [L2'] VLM 서버 상태 확인 ── 응답 없음 ──► skipped:vlm_unavailable ─► [L6]
 │       [L3] 렌더링         임시 사본에 노드 ID 표시 → PDF(UNO) → PNG(pypdfium2) → 나누기
 │       [L4] Gemma 호출     이미지 + 노드 목록 + 남은 항목 → JSON
 │       [L5] 병합·검증      ID 검사, 앞 단계 연결 보존, 그래프 규칙, 신뢰도
 │       [L6] 청크 생성      flow_overview 교체 / flow_branch 추가 / flow_stage 줄 추가
 │       처리 시간 로그·summary.vlm 기록 (§10)
 ├─ plan_excel_images / link_excel_images    기존
 ├─ excel_chunks_to_documents(result.chunks) 기존 (새 청크도 같은 메타데이터·분할 규칙)
 └─ [L7] flow_graph_rows(result.ir)          기존 (병합 그래프 → tb_flow_graphs) + 확인용 md(mermaid)
```

- 진입점을 `excel_chunks_to_documents()` 앞에 두므로 임베딩·Kiwi BM25·Qdrant 적재 코드는 바꾸지 않는다.
- 재시도: 보강 결과를 `context.data["excel_vlm"]`에 넣어 체크포인트에 남긴다. 임베딩 실패 후 재시도해도 VLM을 다시 부르지 않는다.
- `FLOWCHART_GEOM_ENABLED`만 켜고 VLM은 끈 상태로도 동작한다(L2에서 VLM 건너뜀).

---

## 4. 처리 종류 등록 구조

```python
# app/ingest/excel_vlm/registry.py
class VisualHandler(Protocol):
    kind: str                     # "flowchart"
    prompt_version: str           # 프롬프트 바꾸면 올림 → 캐시 무효화
    def prepare(self, result: ParseResult, source_path: str, settings) -> list[VlmTarget]: ...  # L1 + L2
    def render(self, target: VlmTarget, settings) -> list[bytes]: ...                          # L3
    def build_messages(self, target: VlmTarget, images: list[bytes]) -> list[dict]: ...        # L4
    def parse(self, target: VlmTarget, raw: str) -> VlmOutcome: ...                            # L5 검증
    def apply(self, result: ParseResult, target: VlmTarget, outcome: VlmOutcome | None) -> None: ...  # L5 병합 + L6

HANDLERS: dict[str, VisualHandler] = {"flowchart": FlowchartHandler()}

@dataclass(frozen=True)
class VlmTarget:
    kind: str
    sheet_name: str
    sheet_index: int
    render_range: str             # 예: "B7:L45"
    tiles: list[str]              # 나눈 하위 범위
    context: dict                 # 흐름도: 노드(ID 부여)·확정 연결·남은 항목·공정단계 목록
    source_hash: str              # drawing 해시
    needs_vlm: bool               # False면 L1 결과만 적용
    reason: str                   # 판정 근거(로그·요약)
```

공통 코드(`excel_vlm/`): 진입점, 캐시, 렌더링 도구, VLM 호출, 실패 정책, 처리 시간 로그, 요약.
처리기 코드(`excel_vlm/flowchart/`): 좌표 보강, 판정, 노드 ID 표시, 프롬프트, 병합, 청크.

---

## 5. L1 좌표 보강 (VLM 전에 최대한 줄이기)

현재 `Connector.rng`에는 셀 범위만 있어 선 끝점의 정확한 위치를 모른다. 도면 XML을 다시 읽어 실제 좌표(EMU)를 계산한다.

1. **선 끝점:** `xfrm`의 위치(off)·크기(ext)·뒤집기(flipH/flipV)·회전(rot)과 그룹 좌표 변환을 적용해 경로를 구한다. 순서는 뒤집기 → 중심 기준 시계 방향 회전 → 이동. 꺾은선은 모양별 경로(bentConnector2: ㄱ자, bentConnector3: `adj1` 위치에서 꺾는 ㄷ자)를 쓴다.
   - **앵커 보정(1단계 구현 중 추가):** 엑셀은 앵커(셀 위치)로 그리고 `xfrm`은 저장 시점 값이라, 그룹 밖 단독 요소는 `xfrm`이 예전 위치로 남을 수 있다(샘플: 단독 도형 1개가 약 2.7행 어긋남). 그룹들의 앵커↔`xfrm` 관계로 환산 비율을 구하고, 단독 요소의 `xfrm`이 앵커와 반 행 이상 어긋나면 앵커 위치로 옮긴다(회전 요소 제외).
2. **노드에 붙이기:** 끝점이 노드 영역에서 허용 오차(`FLOWCHART_SNAP_TOL_ROWS`, 기본 **0.5행** 높이) 안이면 그 노드에 연결한다. 출처 `source="geom"`. (처음 안 0.1행은 샘플에서 미연결 20개 중 6개가 남아 실측으로 0.5로 정했다. §5.1)
3. **모선 병합:** 끝점이 다른 선의 선분 위에 있으면 하나의 그룹으로 묶는다(합집합 찾기). 그룹 안에서 화살표 머리가 붙은 쪽을 도착 노드로 보고, 나머지 노드에서 도착 노드로 가는 연결을 만든다. 방향이 애매하면 남긴다.
4. **OK/NG 라벨:** 판단 노드에 **닿는** 선(나가는 선 + 들어오는 선) 가운데 라벨 도형 중심과 가장 가까운 선분에 붙인다. 거리가 기준값(라벨 긴 변 + 허용 오차)을 넘으면 남긴다. 샘플은 "OK는 아래로, NG는 위 판단 노드로 되돌아가는 선"으로 그려져 있어 들어오는 선도 후보에 넣는다. 의미 해석(되돌아감인지)은 VLM·md 검수에서 확인한다.
5. **공정단계 매핑:** 노드 영역의 세로 범위와 겹치는 비율이 가장 큰 공정단계 행으로 다시 정한다(3~8단계 어긋남 대응). 원래 값은 `stage_no_xml`로 보존.

이 단계에서 남는 것이 VLM 대상이다. **구현은 이 단계부터 시작한다**(VLM 없이도 효과가 있고, VLM에 넘길 양을 먼저 확인).

### 5.1 1단계 실측 (2026-11-26, `scripts/try_excel_vlm.py`)
| 허용 오차(행) | 미연결 선 | 추가 연결 | OK/NG 부착 | 고립 노드 | 분기 부족 판단 노드 |
|---|---|---|---|---|---|
| (XML만) | 20 | — | 0/8 | 12 | — |
| 0.1 | 6 | 14 | 4/8 | 3 | 2 |
| 0.25 | 1 | 19 | 7/8 | 1 | 1 |
| **0.5** | **0** | **20** | **8/8** | **1** | **1** |
| 1.0 | 0 | 20 | 8/8 | 1 | 1 |

- 0.5와 1.0의 결과가 같아 0.5에서 결과가 안정된다. 공정단계 재매핑 4개, 앵커 보정 1개, 좌표 보강 시간 7~15ms.
- VLM에 남는 것: 판단 노드 1개의 나머지 분기(NG), 연결선이 아예 없는 상자 1개.

---

## 6. L2 VLM 호출 판정

> **2026-11-26 A안(사용자 결정, 보고서 flowchart-vlm-3.md §6-1·flowchart-vlm-4.md):** 적재는 L1 좌표 보강 + 공정단계 이름 매칭만 한다. 아래 5·7번 조건은 **"좌표로 못 찾은 선이 남았는가"** 하나로 좁혔다(`decide.needs_vlm`). 선이 없는 판단 노드·고립 노드·미부착 라벨만 남으면 그림에 근거가 없으므로 부르지 않는다(`skipped:not_needed`, 근거 `no_line_left:…`). 선이 남아도 `EXCEL_VLM_ENABLED=false`면 `skipped:disabled`, 켜져 있어도 적재 중 VLM 호출은 아직 연결하지 않아 `pending(vlm)`으로 남긴다.

| 순서 | 조건 | 처리 | `vlm_status` |
|---|---|---|---|
| 1 | `EXCEL_VLM_ENABLED=false`(기본) 또는 `flowchart`가 `EXCEL_VLM_KINDS`에 없음 | 호출 안 함(L1만 적용 가능) | `skipped:disabled` |
| 2 | 시트 유형이 `flowchart`가 아님 / `flow_graph` 없음 | 대상 아님 | (없음) |
| 3 | 숨김 시트 | 대상 아님(`EXCEL_VLM_INCLUDE_HIDDEN`로 변경) | (없음) |
| 4 | 원본 해시·시트·범위·`source_hash`·모델·프롬프트 버전이 같은 이전 결과 | 재사용. **검수가 끝난 결과면 검수 상태도 유지**(R3-5 "다시 등록해도 유지") | `cached` |
| 5 | L1 이후 미해결 선 0, 연결 없는 노드 0, **판단 노드마다 나가는 선 2개 이상 + OK/NG 모두 붙음** | 호출 안 함 | `skipped:xml_complete` |
| 6 | VLM 서버 상태 확인(`/v1/models`) 실패 | 렌더링도 하지 않음 | `skipped:vlm_unavailable` |
| 7 | 5번 조건 가운데 하나라도 남음 | **호출** | `done` / `partial` |
| 8 | 노드가 `FLOWCHART_VLM_MAX_NODES`(기본 80)를 넘음 | 건너뛰지 않고 공정단계 경계로 겹치게 나눠 여러 번 호출 | `done` / `partial` |
| 9 | 렌더링 실패·시간 초과·JSON 형식 오류(1회 재시도 후) | XML·좌표 결과로 계속 적재 | `failed:render` / `failed:call` / `failed:parse` |

- 문서 하나당 대상 수 상한 없음(§0).
- `partial`: VLM 응답은 받았지만 남은 항목 일부가 `unknown`으로 돌아온 경우.

---

## 7. L3 렌더링

- **노드 ID 표시:** 원본은 건드리지 않는다. **임시 사본**의 도형 텍스트 앞에 `[N12]` 같은 짧은 ID를 붙여 렌더링한다. VLM이 그림 속 위치를 ID로 정확히 짚게 하는 핵심 장치다(문구로 맞추면 같은 문구가 반복될 때 틀어진다).
  - 사본은 drawing XML의 `a:t` 앞에만 ID를 넣는다(글꼴·크기 그대로). 글자가 길어져 줄바꿈이 바뀌는지는 사전 실험에서 확인(§12).
  - 사본·렌더링 결과는 작업 임시 폴더에서 만들고 끝나면 지운다. 확인용 md 출력이 켜져 있을 때만 `{md_save_dir}/excel/{doc_key}/{job_id}/vlm/`에 PNG를 남긴다. DB·청크·API로는 내보내지 않는다(권한 규칙 8 범위를 넓히지 않음).
- **범위:** 모든 노드 영역을 합친 셀 범위 + **공정단계 표의 No·공정단계 열과 머리글 행**(노드↔단계 대응을 VLM이 보게) + 여백. 샘플은 `B7:L45` 부근. M~W열은 넣지 않는다(이미 텍스트 청크로 있고, 넣으면 글자가 작아짐).
- **렌더러:** `sheet_preview_service._render_sheet_preview()`(운영 중인 LibreOffice UNO 워커)를 재사용한다. 2단계 확인: 범위 지정 시 도형·연결선·OK/NG가 모두 나온다. 미리보기 강조 도형이 항상 들어가 `--no-highlight` 인자를 추가했다(기본은 기존처럼 강조). PDF 1장 약 4초, PNG 변환 약 1초.
- **PDF → PNG:** `pypdfium2`로 `FLOWCHART_RENDER_DPI`(기본 200) 렌더링 → Pillow로 여백 자르기.
- **나누기(2단계 실험으로 변경):** 긴 변이 `FLOWCHART_RENDER_MAX_PX`(기본 2048)를 넘으면 **전체를 한 번 렌더링한 이미지를 잘라** 나눈다(`render.split_image`). 같은 높이로 나눌 위치 ±8% 안에서 어두운 점이 가장 적은 가로줄(도형이 덜 지나가는 줄)을 찾아 자르고, 앞뒤를 높이의 6%씩 겹친다. 노드 ID가 그림에 찍혀 있어 조각 경계가 단계와 맞지 않아도 VLM이 이어 볼 수 있다. 샘플: 2143×5796 → 3장(1828×2048, 1491×2048, 2048×1761), 노드 46개 모두 적어도 한 장에 온전히 들어감.
  - 처음 안(공정단계 경계 범위로 다시 렌더링)은 버렸다: 워커가 범위 밖 행을 숨기면 LibreOffice가 숨긴 행에 걸친 그룹 도형을 통째로 그리거나 빠뜨린다(조각 2·3이 빈 흐름도로 나옴).
  - 행 높이 비율로 자르는 안도 버렸다: 높이를 지정하지 않은 행은 LibreOffice가 글자에 맞춰 늘려 그려 이미지 위치와 맞지 않는다.
  - "한 요청에 나눈 이미지 함께" vs "조각마다 따로 호출 후 병합"은 3단계 Gemma 실험으로 정한다.
- **공정단계 매핑 주의(2단계 렌더링으로 확인):** 샘플은 4~8단계 표 행이 낮고 흐름도 도형은 그보다 길게 그려져, 판단 노드(중간 검수·출하 검사)가 그림에서 4단계 칸 옆에 있다. 위치 기준(XML·좌표) 매핑은 이 구간에서 틀린다. VLM 프롬프트에서 노드↔단계는 **단계 이름과 도형 문구의 뜻으로** 맞추게 하고, 위치 값은 참고로만 준다.

---

## 8. L4 Gemma 호출

### 8.1 설정값 (기본값은 기존 동작 유지)

VLM 서버(2026-11-26 사용자 지정, 3단계 구현): 기존 `.env`의 **`VLM_API_URL`·`VLM_API_KEY`·`VLM_MODEL_NAME`**(현재 `gemma-4-12B-it`)을 쓴다. 챗봇 답변 모델(`VLLM_*`)과 별개다. 비어 있으면 VLM 단계를 건너뛴다(`skipped:vlm_unconfigured`). (처음 안의 `EXCEL_VLM_API_URL` → `VLLM_*` 대체 방식은 쓰지 않는다.)

공통(`EXCEL_VLM_*`, ✓ = 3단계에서 `config.py`에 추가):

| 이름 | 기본 | 설명 |
|---|---|---|
| `EXCEL_VLM_ENABLED` ✓ | `false` | 전체 스위치 |
| `EXCEL_VLM_KINDS` | `flowchart` | 켤 처리기 목록(쉼표) |
| `EXCEL_VLM_TIMEOUT` ✓ | `180` | 초 |
| `EXCEL_VLM_MAX_TOKENS` ✓ | `4096` | |
| `EXCEL_VLM_ON_FAILURE` | `keep_xml` | `keep_xml`(등록 성공 + 경고) / `fail`(등록 실패) |
| `EXCEL_VLM_CACHE` | `true` | 결과 캐시 |
| `EXCEL_VLM_INCLUDE_HIDDEN` | `false` | 숨김 시트 포함 |

흐름도 전용(`FLOWCHART_*`):

| 이름 | 기본 | 설명 |
|---|---|---|
| `FLOWCHART_GEOM_ENABLED` | `false` | L1 좌표 보강 + 공정단계 이름 매칭 + 흐름 청크(VLM과 따로 켬) ✓ 4단계 구현 |
| `FLOWCHART_SNAP_TOL_ROWS` | `0.5` | L1 허용 오차(기본 행 높이 비율, §5.1) |
| `FLOWCHART_RENDER_DPI` | `200` | |
| `FLOWCHART_RENDER_MAX_PX` | `2048` | 이미지 긴 변 최대 |
| `FLOWCHART_VLM_MAX_NODES` | `80` | 넘으면 나눠 호출 |
| `FLOWCHART_VLM_VOTES` | `1` | 2면 두 번 물어 일치한 연결만 `confidence=high` |
| `FLOWCHART_APPEND_STAGE_FLOW` | `true` | `flow_stage` 청크에 이전·다음·분기 줄 추가 |
| `FLOWCHART_IMAGE_ENABLED` | `false` | 흐름도 구역별 PNG를 답변 사진으로 연결(5단계, `FLOWCHART_GEOM_ENABLED` 필요) |
| `FLOWCHART_IMAGE_DPI` | `150` | 흐름도 그림 해상도 |
| `FLOWCHART_PROMPT_VERSION` | `0.2` | 캐시 키에 포함 |

**모델 설정 주의:** 모델 이름은 코드에 박지 않는다(변경로그에 VLM 용도가 Qwen3-VL-8B 시범으로 남아 있음). `VLM_*`은 수동 도구 `tests/test_qwen_vl_image.py`도 읽는다. `tb_model_config`의 VLM 활성 모델 연동은 §13 결정 8.

### 8.2 호출
- OpenAI 호환 `/v1/chat/completions`에 base64 PNG(`image_url`)를 넣는다. `temperature=0`, `response_format` json_schema로 형식 강제. 서버가 거부하면(400) 한 번 빼고 다시 부르고 응답에서 JSON 부분만 잘라 파싱한다.
- 클라이언트: `app/ingest/excel_vlm/client.py`(`VisionClient`, 3단계 구현). 답변용 `LLMClient.chat()`은 `stop`·`enable_thinking`을 고정으로 넣으므로 쓰지 않는다. 호출마다 `httpx.AsyncClient`를 열어 이벤트 루프와 무관하게 쓴다.
- 재시도 1회(시간 초과·5xx). 문서 단위로 동시에 1건만 호출(GPU 3번은 TTS와 같이 씀).

### 8.3 프롬프트에 넣는 것
1. 공정단계 목록: `1. … / 2. … / … / 13. …`
2. 노드 목록: `N12 | 판단 | "<도형 문구>"` (이미지에도 `[N12]`로 표시돼 있음을 알림)
3. 이미 확정된 연결(XML·좌표): 참고용이며 바꾸지 말라고 명시
4. 물어볼 것: 연결 대상이 없는 선의 대략적 위치, 나가는 선이 부족한 판단 노드, 아직 붙지 않은 OK/NG 라벨, 단계 매핑이 불확실한 노드

### 8.4 답 형식(JSON)
```json
{"edges": [{"from": "N12", "to": "N15", "label": "OK|NG|null",
            "confidence": "high|medium|low", "evidence": "짧은 근거"}],
 "node_stage": [{"node": "N12", "stage_no": 3}],
 "conflicts": [{"from": "N03", "to": "N04", "reason": "…"}],
 "unknown": ["N30"]}
```
지켜야 할 규칙: 목록에 없는 ID는 쓰지 않는다. 확신이 없으면 `unknown`에 넣는다. 노드 문구를 새로 만들지 않는다. 확정 연결이 틀려 보이면 `conflicts`에만 적는다.

---

## 9. L5 병합·검증 → L6 청크 → L7 저장

### 9.1 병합·검증
- **형식 검사:** JSON 파싱·스키마 실패 → `failed:parse`.
- **ID 검사:** 목록에 없는 ID, 자기 자신으로 가는 연결, 중복 연결은 버리고 버린 건수를 기록한다.
- **앞 단계 연결 보존:** XML·좌표 연결과 반대되는 답은 덮어쓰지 않고 `conflicts`에 기록한다.
- **그래프 규칙:**
  - 시작 노드에서 모든 노드에 도달할 수 있는지
  - 판단 노드마다 OK·NG가 각각 하나인지
  - 순환은 NG 재작업처럼 판단 노드에서 시작하는 것만 허용
  - 규칙을 어긴 연결은 `confidence=low`
- **공정단계:** `stage_no`가 1~단계 수 밖이면 버리고 L1 값 유지. VLM 값을 쓰면 `stage_source="vlm"`.
- **연결 출처:** `xml` / `geom` / `vlm`. VLM 연결은 모두 `verified=false`.
- **검수 상태:** VLM 연결이 하나라도 있으면 `review_status=needs_review`. 관리자가 md로 확인하면 `md_checked`(기존 값).

### 9.2 청크 (Qdrant에 들어가는 텍스트)
> 4단계 구현(2026-11-26, `flowchart/chunks.py`): 아래 표대로 만든다. 판단 노드 분기 줄은 나가는 연결(`OK → 다음 작업`, 라벨 없으면 `→ 다음 작업 (OK/NG 표시 없음)`)과 라벨 붙은 들어오는 연결(`NG 표시 연결: A → 판단`, 다른 판단 노드에서 오는 것은 제외)이다. 위치는 A1 범위 `shape_range`로, 모든 흐름 청크가 흐름도 열만의 전체 범위(노드 왼쪽~오른쪽 끝 열 × 머리글 행~마지막 단계 행, 샘플 `D7:L45`)를 쓴다(부분 범위는 시트 미리보기가 범위 밖 행을 숨겨 그룹 도형이 빠짐). 행 범위 형식이 아니라 답변 사진 보충 규칙(행 범위 형식만)에는 걸리지 않는다. 새 청크는 목록 끝에 붙인다(사진 연결이 청크 순번을 씀). 문구 끝에 "※ 도형 연결선 기준 자동 해석(관리자 검수 전)".

| 청크 | 처리 | 내용 예 | 용도 |
|---|---|---|---|
| `flow_overview` | 기존 것을 **교체** | `[모델 > 제조공정도 > 공정 흐름]` + 주 흐름 순서, 판단 지점 요약, "※ 일부 연결 VLM 보강·검수 전" | "전체 공정 순서" 질문 |
| `flow_branch` | 신규(판단 노드마다 1개) | `<판단 노드>(3단계): OK → <다음 노드> / NG → <재작업 노드> → <판단 노드>` | "NG 나면 어디로?" 질문 |
| `flow_stage` | 기존 청크에 줄 추가(`FLOWCHART_APPEND_STAGE_FLOW`) | `이전 공정: … / 다음 공정: … / 분기: OK → …, NG → …` | 단계 이름으로 묻는 질문 |

- 청크 텍스트는 **병합된 그래프에서 코드로 만든다.** VLM이 쓴 자유 문장은 청크에 넣지 않는다(지어낸 문장이 검색·답변에 섞이는 것 방지).
- `source_key`: `NN:flow_branch:N12` 형식. 노드 ID는 도형 ID 기반이라 버전이 바뀌어도 같은 키가 유지된다.
- 신뢰도 낮은 연결은 문장에 "(확인 필요)"를 붙인다. 검수 전 VLM 연결을 답변에 쓸지는 §13 결정 2.
- 메타데이터: 기존 이름(`sheet_name`·`chunk_key`·`source_key`·`section_type`) + `vlm_status`, `vlm_model`. `source_range`는 렌더링 범위로 두어 기존 시트 미리보기(출처 보기)에서 흐름도 영역이 열린다.

### 9.3 저장
- `tb_flow_graphs.edges_json`에 연결별 출처·신뢰도·라벨·근거, `nodes_json`에 `stage_no`·`stage_source`, `vlm_status`에 §6 상태값 → **마이그레이션 없이 가능.**
- 모델·프롬프트 버전·처리 시간 등 메타는 `excel_ingest` 요약 JSON(`summary.vlm`)에 둔다. `vlm_meta_json` 컬럼을 Alembic으로 추가할지는 §13 결정 7.
- 캐시: `{md_save_dir}/excel/_vlm_cache/{key}.json`, 키 = `sha256(원본 해시 | 시트 | 렌더 범위 | source_hash | 모델 | prompt_version)`.
- 확인용 md: excel_ingest의 md는 고칠 수 없으므로 같은 폴더에 `flow_<시트>.md`(mermaid, XML=실선 / 좌표=굵은 선 / VLM=점선, 신뢰도 낮음 표시)를 따로 쓴다.

### 9.4 실패 시
| 상황 | `vlm_status` | 적재 |
|---|---|---|
| 꺼짐·대상 아님 | `skipped:disabled` 등 | XML(+좌표) 청크 |
| VLM 서버 응답 없음 | `skipped:vlm_unavailable` | XML(+좌표) 청크 |
| 렌더링·호출·형식 실패 | `failed:render|call|parse` | XML(+좌표) 청크 |
| `EXCEL_VLM_ON_FAILURE=fail` | 위와 같음 | **등록 실패**(작업 실패 사유에 표시) |

등록 결과 요약(`summary.vlm`)에 대상 수·성공·실패·추가 연결 수·버린 연결 수·처리 시간을 남겨 문서 관리 화면(UI-12) 등록 결과에 경고로 보인다.

---

## 10. 처리 시간 로그

기존 로그(`[EXCEL][step=parse] 완료 filename=… summary=…`)와 같은 형식으로 `step=vlm`을 남긴다. `time.perf_counter()`로 재고 밀리초 정수로 쓴다.

> 4단계 구현(A안, VLM 호출 없음): `[EXCEL][step=flowchart] 대상 완료 filename=… sheet=… status=done geom_ms= name_ms= chunk_ms= total_ms= unresolved=20->0 edges_geom= labels=8/8 stage_geom= stage_name= branches= stage_lines= overview_replaced= vlm=skipped:not_needed reason=…`, 문서 끝에 `[EXCEL][step=flowchart] 완료 … targets= done= failed= total_ms= parse_ms=`. 등록 요약은 `summary.flowchart`. VLM 호출을 연결하면 아래 `step=vlm` 형식을 더한다.

**대상 1건마다 (INFO, 성공·실패·캐시 적중 모두)**
```
[EXCEL][step=vlm] 대상 완료 job_id=… filename=… kind=flowchart sheet=제조공정도 range=B7:L45 status=done
  cache=miss geom_ms=35 health_ms=40 render_ms=8420 call_ms=31250 validate_ms=4 apply_ms=2 total_ms=39751
  tiles=3 image_px=1600x2480 prompt_tokens=… completion_tokens=… model=gemma-4-12B-it
  unresolved_before=20 resolved_geom=… resolved_vlm=… edges_dropped=1 conflicts=0
```
- `geom_ms`: L1 좌표 보강. `health_ms`: VLM 서버 상태 확인. `render_ms`: ID 표시 사본 + PDF + PNG + 나누기. `call_ms`: 호출 시작~응답(재시도 포함, 재시도가 있으면 `retries`·`call_ms_first`도).
- 캐시 적중: `cache=hit`, `render_ms`·`call_ms`는 0, `cache_ms`만.
- 실패: WARNING, 실패 시점까지 잰 값을 남긴다(시간 초과면 `call_ms`가 `EXCEL_VLM_TIMEOUT`에 가깝게 찍힘).
- 토큰 수는 응답 `usage`가 있을 때만.

**문서 1건마다 (INFO, 끝에 한 번)**
```
[EXCEL][step=vlm] 완료 job_id=… filename=… targets=1 done=1 partial=0 failed=0 skipped=0 cache_hit=0
  detect_ms=1 total_ms=39763 parse_ms=2310
```
- `parse_ms`(excel_ingest 파싱 시간)를 같은 줄에 넣어 등록 시간 중 VLM 몫을 바로 비교한다. 현재 `run_excel_ingest`는 파싱 시간을 따로 재지 않으므로 `_run_excel_ingest`에서 재서 넘긴다.
- `EXCEL_VLM_ENABLED=false`이고 `FLOWCHART_GEOM_ENABLED=false`면 로그를 남기지 않는다(기존 로그량 유지). 대상에서 빠진 시트는 DEBUG.

**등록 결과 요약에도 저장(`summary.vlm`)**
```json
"vlm": {"total_ms": 39763, "targets": [{"kind": "flowchart", "sheet": "제조공정도", "status": "done", "cache": "miss",
        "geom_ms": 35, "render_ms": 8420, "call_ms": 31250, "total_ms": 39751, "model": "gemma-4-12B-it",
        "unresolved_before": 20, "resolved_geom": 0, "resolved_vlm": 0}]}
```

**로그에 남기지 않는 것**(절대 규칙 3): 이미지 base64, 프롬프트 본문, VLM 응답 원문, 도형 문구, `VLM_API_URL`·`VLM_API_KEY` 값. 응답 원문은 확인용 md 폴더(`vlm/`)에만 둔다.

---

## 11. 추후 처리 종류 추가

| kind(예정) | 대상 판정 | 입력 이미지 | 결과 |
|---|---|---|---|
| `flowchart`(이번) | `section_type=flowchart` + 그래프 빈 곳 | 시트 범위 렌더링(ID 표시) | 그래프 병합 + 흐름 청크 |
| `figure` | excel_ingest `_vlm_decision`이 `pending`인 이미지(성적서·체크시트 안 그림, 주변 글 부족) | 추출 이미지 그대로 | `image` 청크 본문 보강 |
| `shape_diagram` | 흐름도가 아닌 시트에서 글자 도형이 많고 연결선 < 8 | 시트 범위 렌더링 | 도식 설명 청크 |
| `table_image` | 표를 캡처해 붙인 그림 | 추출 이미지 | 표 텍스트화 청크 |

추가 절차: ① `VisualHandler` 구현 클래스 ② `HANDLERS` 등록 ③ `EXCEL_VLM_KINDS`에 이름 추가 ④ 처리기별 테스트. 렌더링·호출·캐시·실패 처리·로그·요약은 공통 코드.

---

## 12. 파일·테스트·평가·구현 순서

### 12.1 파일
| 구분 | 파일 | 내용 |
|---|---|---|
| 신규 | `adrag_backend/app/ingest/excel_vlm/__init__.py` | `enrich_excel_visuals()` 진입점, 처리기 순회, 문서 단위 로그·요약 |
| 신규 | `adrag_backend/app/ingest/excel_vlm/registry.py` | `VisualHandler`·`VlmTarget`·`VlmOutcome`·`HANDLERS` |
| 신규(2단계 완료) | `adrag_backend/app/ingest/excel_vlm/render.py` | 범위 → PDF(강조 없음) → PNG(pypdfium2), 이미지 나누기 |
| 신규(2단계 완료) | `adrag_backend/app/ingest/excel_vlm/flowchart/render_plan.py` | 렌더링 범위(A열~노드 오른쪽 끝, 머리글 행~마지막 단계) |
| 신규 | `adrag_backend/app/ingest/excel_vlm/client.py` | VLM 호출·상태 확인(또는 `openai_client.py` 감싸기) |
| 신규 | `adrag_backend/app/ingest/excel_vlm/cache.py` | 결과 캐시 |
| 신규 | `adrag_backend/app/ingest/excel_vlm/timing.py` | 단계별 시간 측정·로그 |
| 신규(1단계 완료) | `adrag_backend/app/ingest/excel_vlm/flowchart/geometry.py` | L1 |
| 신규(1단계 완료) | `adrag_backend/app/ingest/excel_vlm/flowchart/decide.py` | L2(그래프 완결 판정) |
| 신규(2단계 완료) | `adrag_backend/app/ingest/excel_vlm/flowchart/label_copy.py` | L3 노드 ID 표시 임시 사본 |
| 신규 | `adrag_backend/app/ingest/excel_vlm/flowchart/prompt.py` | L4 프롬프트·스키마 |
| 신규 | `adrag_backend/app/ingest/excel_vlm/flowchart/merge.py` | L5 |
| 신규(4단계 완료) | `adrag_backend/app/ingest/excel_vlm/flowchart/chunks.py` | L6 |
| 신규(4단계 완료) | `adrag_backend/app/ingest/excel_vlm/pipeline.py` | 적재 진입점 `enrich_flowcharts()`(좌표 + 이름 매칭 + 청크, 시트별 실패 시 XML 유지), 확인용 md |
| 수정(4단계 완료) | `adrag_backend/app/ingest/excel_runner.py`, `app/ingest/records.py` | 변환본이 남아 있는 동안 보강, `parse_ms`, `summary.flowchart`, `tb_flow_graphs` 보강본 저장 |
| 신규(4단계 완료) | `adrag_backend/scripts/eval_flowchart_retrieval.py` | 끄기/켜기 dense Top-k 비교(DB·Qdrant 안 씀) |
| 신규(1단계 완료) | `adrag_backend/app/ingest/excel_vlm/flowchart/mermaid.py` | 확인용 md(mermaid) |
| 수정 | `adrag_backend/app/core/config.py` | `EXCEL_VLM_*`·`FLOWCHART_*` |
| 수정 | `adrag_backend/app/services/ingest_pipeline.py` | 진입점 호출 1곳, `context.data["excel_vlm"]`, `parse_ms` |
| 수정(2단계 완료) | `adrag_backend/scripts/sheet_preview_worker.py`, `app/services/sheet_preview_service.py` | `--no-highlight`(기본은 기존처럼 강조), `_render_sheet_preview(highlight=True)` |
| 수정 | `.env.example`(이름만) | 새 설정 이름 |
| 신규 | `adrag_backend/scripts/try_excel_vlm.py` | 개발용: 파일 1개로 L1~L5만 실행하고 결과 md 출력(적재 안 함) |
| 신규 | `adrag_backend/tests/test_excel_vlm_*.py` | 아래 테스트 |
| 변경 없음 | `adrag_backend/excel_ingest/*`, DB 스키마 | 절대 규칙 5, `tb_flow_graphs` 기존 컬럼 사용 |

모든 수정 위치에 `2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강` 형식 주석.

### 12.2 테스트
- 좌표 붙이기·모선 병합·라벨 붙이기·단계 재매핑: 합성 도형 데이터로 단위 테스트.
- VLM: 가짜 서버로 ① 목록 밖 ID ② 깨진 JSON ③ 시간 초과 ④ 서버 꺼짐(`skipped:vlm_unavailable`, 렌더링 안 함) ⑤ `fail` 정책 ⑥ 캐시 적중 + 검수 상태 유지.
- 그래프 규칙 위반 → `confidence=low`, XML 연결과 반대되는 답 → `conflicts`.
- 꺼져 있을 때 청크가 지금과 **완전히 같음**.
- 처리 시간 로그: 성공·실패·캐시 적중마다 `step=vlm` 줄과 `*_ms`가 찍히고 `summary.vlm`에 같은 값, 이미지·응답 원문이 로그에 없음(caplog).
- 샘플 파일 테스트는 기존처럼 `NEOCON_SAMPLE_XLSX`가 없으면 건너뜀. 원본 내용을 테스트 데이터로 옮기지 않는다.

### 12.3 사전 실험 (`try_excel_vlm.py`, VLM 연동 전)
- 렌더링 PNG에 도형·연결선·OK/NG·`[N..]` ID가 모두 보이는지, ID를 붙여 줄바꿈이 바뀌는지, LibreOffice가 그룹 도형 위치를 어긋나게 그리지 않는지.
- 한 장 vs 나눈 이미지 정확도·응답 시간·토큰.
- `gemma-4-12B-it` 서빙이 `response_format` json_schema를 받는지.

### 12.3.1 3단계 Gemma 실측 (2026-11-26, `try_excel_vlm.py --render --vlm`, 보고서 flowchart-vlm-3.md)
| 조건 | 추가 연결(실제 선 없음) | 단계 맞음(바뀌어야 할 13개) | 단계 잘못 바뀜 | 호출 시간 |
|---|---|---|---|---|
| 좌표만(위치 기준) | — | 1 | 0 | — |
| VLM 프롬프트 0.2, 한 요청 | 1(지어냄) | 12 | 4 | 18초 |
| VLM 프롬프트 0.2, 조각별 | 3(지어냄) | 12 | 8 | 54초 |
| VLM 프롬프트 0.3(선 없으면 금지·위치 단계 기본) | 0 | 1 | 0 | 27초 |
| **좌표 + 이름 매칭(결정적, VLM 없음)** | **0** | **11** | **0** | **0** |
| 좌표 + 이름 매칭 + VLM 0.3 | 0 | 11 | 0 | 16초 |

- 기준(13개)은 렌더링 그림과 단계 이름을 보고 검토자(Claude)가 정한 것이며 사용자 확인이 필요하다(정답 목록, 결정 9). 저장소에는 넣지 않았다.
- 결론: 이 샘플에서는 L1 좌표 보강 + 공정단계 이름 매칭(`flowchart/stage_match.py`)으로 선 20/20·라벨 8/8·단계 11/13을 얻고, VLM은 더할 것이 없다. 자유롭게 물으면 그럴듯한 선을 지어내고(남은 항목의 정답이 "선 없음"), 엄격하게 물으면 아무것도 바꾸지 않는다.
- 반영: 좌표로 못 찾은 선이 0개면 VLM 추가 연결은 `confidence=low`·`rule=no_line_evidence`. VLM 단계는 노드의 도형 묶음이 걸친 행 안의 단계만 받는다. 짧은 ID는 공정단계가 아니라 도형 위치 순서로 매긴다.

### 12.4 정확도 평가
- 사용자가 제조공정도 정답 연결 목록(노드 ID 쌍 + 라벨)을 확인용 md를 보며 한 번 만든다(**로컬에만 두고 저장소에 넣지 않음**).
- 단계별(XML만 → +좌표 → +VLM) 연결 재현율·정밀도, OK/NG 라벨 정확도, 단계 매핑 정확도, 버린 연결 수를 보고한다. 통과 기준 제안: 연결 재현율 ≥ 0.9, 잘못된 추가 연결 ≤ 2건.
- 검색: `scripts/eval_excel_retrieval.py`에 흐름 질문 5~10개(분기·다음 공정·되돌아가기) 추가 → 켜기 전/후 Recall@5 비교.

### 12.5 구현 순서
1. L1 좌표 보강 + mermaid md + `try_excel_vlm.py`(VLM 없이) → 남은 미해결 수 보고
2. L3 렌더링(노드 ID 표시) 사전 실험 → 이미지 확인
3. L4·L5 Gemma 호출·병합 → 정확도 수치
4. L6 청크 + 파이프라인 연결 + 처리 시간 로그 → 검색 평가
5. 보고서 `docs/design/reports/` 작성 후 멈춤

---

## 13. 결정이 필요한 것

| # | 질문 | 선택지 | 권고 | 필요 시점 |
|---|---|---|---|---|
| 1 | D-08 범위 변경을 변경로그에 기록할지 | 기록 / 기록 안 함 | **결정: 기록(D-24, 11-26)** | 구현 시작 전 |
| 2 | 검수 전 VLM 연결을 답변에 쓸지 | (a) "(확인 필요)" 붙여 사용 (b) 검수 끝날 때까지 XML·좌표 연결만 | **A안으로 해당 없음(VLM 연결 없음). "(확인 필요)" 규칙만 코드에 유지** | 청크 단계(4) 전 |
| 3 | 기존 `flow_overview` 청크 | 교체 / XML판과 함께 둠 | **교체로 구현(11-26, 권고대로)**. 켜면 `tb_flow_graphs`에는 보강본, XML판은 excel_ingest md(`ir.json`)에 남음 | 청크 단계(4) 전 |
| 4 | VLM 실패 시 등록 | 성공 + 경고(`keep_xml`) / 실패(`fail`) | **결정: `keep_xml`(11-26)** | 구현 시작 전 |
| 5 | 운영 Gemma 8111 상시 기동 | 자동 시작으로 변경 / 꺼져 있으면 건너뜀 | 개발 서버 검증 후 결정(그동안 건너뜀) | 운영 반영 전 |
| 6 | 실행 방식 | 적재 작업 안에서 바로 호출 / 적재 후 별도 보강 작업으로 흐름도 청크만 다시 임베딩 | **결정: 적재 작업 안(11-26)** | 구현 시작 전 |
| 7 | `vlm_meta_json` 컬럼 | Alembic으로 추가 / 등록 요약(`summary.vlm`)에만 | 요약에만(마이그레이션 없음) | 저장 단계 전 |
| 8 | 모델 설정 기준 | 설정값 / `tb_model_config` VLM 활성 모델 우선 | **결정: 설정값 `VLM_API_URL`·`VLM_API_KEY`·`VLM_MODEL_NAME`(11-26 사용자 지정), `tb_model_config` 연동은 모델 관리 작업 때** | 구현 시작 전 |
| 9 | 정답 연결 목록 작성 | 사용자 작성 / 생략(수치 평가 없이 md 눈 검수만) | 사용자 작성(1단계 끝난 뒤 md를 보며) | 정확도 평가(3) 전 |

확정: 문서 하나당 VLM 대상 수 상한 없음, 결정 1·4·6·8 권고대로(2026-11-26, 변경로그 D-24). 3단계 뒤 VLM 역할은 A안(좌표 + 이름 매칭만 적재). 4단계에서 3 교체·2 해당 없음·7 요약에만(마이그레이션 없음)으로 구현. 9(정답 목록)는 남음.

## 14. 요구사항 정의서·기능 목록에 반영할 것
- R3-4 비고: "XML + 좌표 보강 + VLM 선별 보강(미해결 연결·OK/NG 분기만), `EXCEL_VLM_ENABLED`·`FLOWCHART_GEOM_ENABLED`로 켬" 추가.
- 1차/2차 구분표(`00_요구사항_기준_1차_v0.7.md` 이미지·흐름도 행): 결정 1에 따라 "흐름도 분기 자동 해석" 위치 조정.
- 기능 목록: 엑셀 처리기 하위에 "시각 요소 VLM 해석(처리 종류 등록식, 1단계 flowchart)" 추가.
