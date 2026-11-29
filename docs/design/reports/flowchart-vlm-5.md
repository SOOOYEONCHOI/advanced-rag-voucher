# 흐름도 보강 5단계 보고서 — 흐름도 그림 답변 표시(FLOWCHART_IMAGE_ENABLED) (2026-11-26)

> 설계: `docs/design/흐름도_VLM_보강_설계_v0.2.md` §8.1 · 이전: `flowchart-vlm-4.md` · 결정: 변경로그 D-24(보완)
> 관련 ID: R3-4, R4-3(답변 사진), UI-03·UI-05, D-23, D-24

## 1. 변경 파일
| 구분 | 파일 | 내용 |
|---|---|---|
| 수정 | `adrag_backend/app/ingest/excel_vlm/flowchart/render_plan.py` | `image_segments()`: 최상위 도형 묶음(앵커) 행 범위가 겹치는 것끼리 합친 구역, 열은 노드 왼쪽~오른쪽 끝 |
| 수정 | `adrag_backend/app/ingest/excel_vlm/pipeline.py` | `FlowchartImageOptions`, 구역마다 PNG 렌더링(강조 없음), 흐름 청크 `meta.flow_image_keys`, 실패 시 그림 없이 계속 |
| 수정 | `adrag_backend/app/ingest/excel_vlm/flowchart/chunks.py` | 모든 흐름 청크의 출처 범위를 **흐름도 열 전체**(샘플 `D7:L45`)로(부분 범위는 그룹 도형이 빠져 빈 그림) |
| 수정 | `adrag_backend/app/ingest/excel_runner.py` | `flowchart_image` 인자, `output.flow_images` |
| 수정 | `adrag_backend/app/ingest/excel_images.py` | `add_flow_images()`: 구역 그림 → 사진 자원 행(역할 `flowchart`, ID `{문서}-v{버전}-f{순번}`) |
| 수정 | `adrag_backend/app/ingest/excel_chunks.py` | 흐름 청크 `resource_ids` 맨 앞에 흐름도 그림 |
| 수정 | `adrag_backend/app/services/ingest_pipeline.py` | 설정 → 렌더링 옵션(시트 미리보기 워커 설정 재사용), 그림 자원 행 추가 |
| 수정 | `adrag_backend/app/core/config.py`, `.env.example` | `FLOWCHART_IMAGE_ENABLED`(기본 false), `FLOWCHART_IMAGE_DPI`(기본 150) |
| 수정 | `adrag_backend/tests/test_excel_vlm_chunks.py` | 테스트 5개 추가(구역 나누기, 청크별 그림 키, 렌더링 실패, 자원 행·사진 순서, 설정 조합), 범위 기대값 수정 |
| 수정 | 설계 v0.2 §8.1, 변경로그 D-24, `flowchart-vlm-4.md` §4 | 설정·범위 반영 |

- excel_ingest·DB 스키마 변경 없음(기존 `tb_spreadsheet_resources` 컬럼, 역할 `flowchart`와 라벨 "흐름도"는 이미 있음). 마이그레이션 없음.
- `FLOWCHART_IMAGE_ENABLED=false`(기본) 또는 `FLOWCHART_GEOM_ENABLED=false`면 렌더링하지 않는다 → 4단계와 같음.

## 2. 요약
- 등록할 때 흐름도를 **구역마다** PNG로 렌더링해 사진 자원으로 저장하고, 흐름 청크에 연결한다. 흐름 청크가 답변 근거가 되면 기존 답변 사진([관련 이미지], 클릭하면 크게 보기)으로 흐름도 그림이 나온다.
  - 판단 청크(`flow_branch`): 그 판단 노드가 있는 구역 1장
  - 공정단계 청크(`flow_stage`): 그 단계 노드가 있는 구역(들)
  - 전체 흐름 청크(`flow_overview`): 구역 전부(순서대로)
- 구역 = 최상위 도형 묶음의 행 범위가 겹치는 것끼리 합친 것. 시트 미리보기는 범위 밖 행을 숨기므로, 그룹 도형을 가로지르지 않게 잘라야 도형이 빠지지 않는다(판단 주변·단계 한 칸 범위로 그리면 빈 그림이 나오는 것을 dev에서 확인). 공정단계 번호·이름 열은 빼서 흐름도가 그림 폭을 다 쓴다.
- 구역을 못 나누면(노드가 어느 묶음에도 안 들어감) 흐름도 전체 한 장. 렌더링이 실패하면 그림 없이 청크만 적재(경고 로그 `그림 렌더링 실패`).

## 3. 완료 기준 충족 근거

### 3.1 샘플 실측 (dev 컨테이너, LibreOffice, 150dpi)
| 구역 | 범위 | 크기(px) | 파일 | 연결된 청크 |
|---|---|---|---|---|
| 1 입고~작업 완료 | D9:L34 | 1376×2451 | 274KB | 판단 5개, 공정단계 1·3~8 |
| 2 출하~Set up | D35:L42 | 1376×1322 | 87KB | 공정단계 9~12 |
| 3 VOC | D43:L45 | 1376×501 | 26KB | 공정단계 13 |

- 전체 흐름 청크(800자 분할 4조각)는 3장 모두. 공정단계 2(흐름도 노드 없음)는 그림 없음.
- 세 구역 모두 도형·연결선·OK/NG가 빠짐없이 그려진 것을 눈으로 확인했다.
- 렌더링 시간: 단독 실행 14.5초(3장), 등록 흐름 안에서 43초(`image_ms=43407`, 같은 실행에서 파싱도 33초로 로컬 14초보다 느림 — 컨테이너 부하). **흐름도 1장당 등록 시간이 15~45초 늘어난다.**
- 로그: `[EXCEL][step=flowchart] 대상 완료 … images=3 image_ms=…`, 요약 `summary.flowchart.targets[].images·image_ms·image_px`.

### 3.2 테스트
```
pytest -q tests/test_excel_vlm_*.py --noconftest            # dev 컨테이너 43 passed, 1 skipped(샘플 없음)
pytest -q (test_excel_vlm_* + excel_ingest_routing·image_links·spreadsheet_resource_service·pipeline_sample) --basetemp=<짧은 경로>
84 passed, 4 skipped
```
- 실제 DB에 그림 자원 행을 넣는 통합 테스트는 없다(로컬 Windows에 LibreOffice가 없어 렌더링 불가). 행 형식은 `tb_spreadsheet_resources` 제약(상태 `committed`, 검수 상태 `auto`, 연결 신뢰도 0~1)과 대조했다.

## 4. 마이그레이션
없음.

## 5. 되돌리는 방법
- 설정: `FLOWCHART_IMAGE_ENABLED=false`(기본)로 두고 다시 등록.
- 코드: 위 파일의 `2026.11.26(sooyeon.choi) 추가 - 흐름도 그림` 블록 제거.

## 6. 남은 이슈·결정 필요
1. **등록 시간**: 흐름도 1장당 15~45초 늘어난다. 괜찮은지, 아니면 적재 후 별도 작업으로 돌릴지(결정 6과 같은 문제).
2. 구역 1(입고~작업 완료)이 세로로 길다(1376×2451). 답변 사진 칸에서는 작게 보이고 클릭하면 크게 보인다. 더 잘게 자르려면 그룹 안을 잘라야 해서 지금 방식(범위 다시 그리기)으로는 안 되고, 전체 그림을 픽셀로 자르는 방식이 필요하다.
3. dev 확인: `.env`에 `FLOWCHART_IMAGE_ENABLED=true` 추가 → 백엔드 컨테이너 다시 만들기 → 샘플 다시 등록 → 챗봇에서 "출하 검사 NG면?" 질문으로 답변 사진·출처 보기 확인.
4. 4단계 남은 이슈(정답 확인, 통합 테스트 정리)는 그대로.
5. 로컬 커밋 안 함(이전 단계와 같은 이유).

## 7. 요구사항 정의서·기능 목록에 반영할 것
- R4-3 비고: "흐름도는 등록 때 구역별 그림을 만들어 흐름 관련 답변의 사진으로 표시(`FLOWCHART_IMAGE_ENABLED`)".
