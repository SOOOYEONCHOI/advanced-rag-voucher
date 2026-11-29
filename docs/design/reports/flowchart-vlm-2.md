# 흐름도 VLM 보강 2단계 보고서 — 렌더링 사전 실험 (2026-11-26)

> 설계: `docs/design/흐름도_VLM_보강_설계_v0.2.md` §7·§12.3·§12.5-2 · 이전: `flowchart-vlm-1.md` · 결정: 변경로그 D-24
> 관련 ID: R3-4, D-24

## 1. 변경 파일
| 구분 | 파일 | 내용 |
|---|---|---|
| 신규 | `adrag_backend/app/ingest/excel_vlm/flowchart/label_copy.py` | 짧은 노드 ID(N01…) 부여, 도형 글자 앞에 `[N..]`를 붙인 임시 사본 |
| 신규 | `adrag_backend/app/ingest/excel_vlm/flowchart/render_plan.py` | 렌더링 범위(A열~노드 오른쪽 끝 열, 표 머리글 행~마지막 공정단계 행) |
| 신규 | `adrag_backend/app/ingest/excel_vlm/render.py` | 시트 범위 → PDF(강조 없음) → PNG(pypdfium2, 여백 자르기), 이미지 나누기(빈 가로줄에서 자르고 겹침) |
| 수정 | `adrag_backend/scripts/sheet_preview_worker.py` | `--no-highlight` 인자(없으면 기존처럼 강조) |
| 수정 | `adrag_backend/app/services/sheet_preview_service.py` | `_render_sheet_preview(..., highlight=True)` 인자 전달(기본값 = 기존 동작) |
| 수정 | `adrag_backend/scripts/try_excel_vlm.py` | `--render`, `--dpi`, `--max-px`, `--compare-unlabeled` |
| 신규 | `adrag_backend/tests/test_excel_vlm_render.py` | 단위 테스트 9개 |
| 수정 | `docs/design/흐름도_VLM_보강_설계_v0.2.md` | §7 렌더러·나누기 방식 변경, 공정단계 매핑 주의, §12.1 파일 목록 |

- 적재 파이프라인·설정·DB는 여전히 바꾸지 않았다. 시트 미리보기 기능은 인자 기본값이 기존과 같아 동작이 같다.

## 2. 요약
- dev 컨테이너(`rag-backend-dev`, LibreOffice·한글 글꼴·pypdfium2 있음)에서 샘플 「제조공정도」를 노드 ID 사본으로 렌더링했다.
- **도형·연결선·OK/NG 글자·노드 ID 46개가 모두 읽을 수 있게 나온다.** ID를 붙여 줄바꿈이 한 줄 늘어난 상자가 있지만 상자를 넘치지 않았다. LibreOffice가 단독 도형을 앵커 위치에 그려, 1단계의 앵커 보정 판단이 맞았음을 확인했다.
- 나누기 방식은 실험 결과 두 번 바꿨다.
  1. 공정단계 경계 범위로 다시 렌더링 → **실패**. 워커가 범위 밖 행을 숨기면 LibreOffice가 숨긴 행에 걸친 그룹 도형을 통째로 그리거나 빠뜨렸다(조각 2·3이 빈 흐름도).
  2. 전체 이미지를 시트 행 높이 비율로 자르기 → **위치 어긋남**. 높이를 지정하지 않은 행은 LibreOffice가 글자에 맞춰 늘려 그린다.
  3. **채택**: 전체 이미지를 같은 높이로 나눌 위치 ±8% 안에서 어두운 점이 가장 적은 가로줄로 자르고 6%씩 겹친다. 노드 46개 모두 적어도 한 조각에 온전히 들어갔다.
- **새로 확인한 문제**: 4~8단계 표 행은 낮고 도형은 길게 그려져, 판단 노드(중간 검수·출하 검사)가 그림에서 4단계 칸 옆에 있다. 위치 기준 단계 매핑(XML·좌표 모두)은 이 구간에서 틀린다. 3단계 프롬프트에서 단계는 이름·문구의 뜻으로 맞추게 한다(설계 §7에 반영).

## 3. 완료 기준 충족 근거

### 3.1 컨테이너 실측 (`python scripts/try_excel_vlm.py --sample <사본> --out /tmp/try_render --render --compare-unlabeled`)
| 항목 | 값 |
|---|---|
| 렌더링 범위 | `A7:L45` |
| 노드 ID 붙임 | 46 / 46 |
| 사본 만들기 | 109~133ms |
| PDF(LibreOffice) | 3.9~4.9초 / 장 |
| PNG 변환(200dpi, 여백 자르기) | 0.9~1.1초 |
| 전체 이미지 | 2143 × 5796 px |
| 나누기(긴 변 2048) | 3장: 1828×2048, 1491×2048, 2048×1761 · 1.3~1.6초 |
| 노드가 온전히 보이는 조각 | 46개 모두 1장 이상 |

- 렌더링 이미지는 작업 임시 폴더에서 눈으로 확인했고 저장소에는 넣지 않았다. 컨테이너에 복사한 샘플과 결과 폴더는 확인 후 지웠다.
- 이번 단계는 VLM을 부르지 않았다.

### 3.2 테스트
```
pytest -q tests/test_excel_vlm_render.py tests/test_excel_vlm_flowchart_geometry.py --noconftest   # 로컬 Windows·dev 컨테이너 둘 다
22 passed
pytest -q (위 2개 + test_excel_ingest_routing, test_excel_image_links, test_spreadsheet_resource_service) --basetemp=<짧은 경로>
60 passed, 4 skipped
```
새 테스트 9개: 짧은 ID 순서, 첫 글자 조각에만 ID, 사본의 다른 부분은 그대로·원본은 안 바뀜·없는 시트는 0, 렌더링 범위, PDF→PNG 여백 자르기, 빈 줄에서 자르고 겹치기, 작은 이미지는 1장, 워커 `--no-highlight` 전달(2가지).

## 4. 마이그레이션
없음.

## 5. 되돌리는 방법
- 신규 파일 4개(`label_copy.py`, `render_plan.py`, `render.py`, `tests/test_excel_vlm_render.py`)를 지운다.
- `sheet_preview_worker.py`·`sheet_preview_service.py`에서 `2026.11.26(sooyeon.choi)` 주석이 붙은 줄을 되돌린다. 기본값이 기존 동작이라 되돌리지 않아도 미리보기 기능은 같다.
- `try_excel_vlm.py`의 `--render` 관련 부분을 지운다.

## 6. 남은 이슈
1. **다음 단계(설계 §12.5-3)**: Gemma-4-12B-it 호출 실험.
   - 서버 주소: 설계대로 `EXCEL_VLM_API_URL`이 비면 `VLLM_API_URL`을 쓴다. 현재 `.env`의 `VLLM_API_URL`이 Gemma를 서빙하는 서버(GPU 3번 8111 등)를 가리키는지 확인이 필요하다(값은 보고서에 쓰지 않음).
   - 확인할 것: 이미지 입력·`response_format` json_schema 지원 여부, 한 요청에 3장 vs 조각별 호출의 정확도·시간·토큰, 남은 2개 항목(판단 노드 NG 분기, 연결 없는 상자)을 맞히는지, 단계 매핑을 뜻으로 맞추는지.
2. 연결선 없는 상자(VOC 블록 시작)는 그림에도 선이 없다. VLM도 "선 없음"이 정답일 수 있으므로, 3단계에서 `unknown` 처리 규칙을 확인한다.
3. 1단계 보고서의 남은 이슈 2·3(NG 되돌아감의 의미, 입고 방향)은 그대로다.
4. 구현 중 결정할 것(설계 §13): 2·3·7·9.
5. 로컬 커밋 안 함(1단계와 같은 이유).

## 7. 요구사항 정의서·기능 목록에 반영할 것
- 없음(1단계 보고서 §7과 같음).
