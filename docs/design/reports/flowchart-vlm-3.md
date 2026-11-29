# 흐름도 VLM 보강 3단계 보고서 — Gemma-4-12B-it 호출 실험 (2026-11-26)

> 설계: `docs/design/흐름도_VLM_보강_설계_v0.2.md` §8·§9.1·§12.3.1 · 이전: `flowchart-vlm-2.md` · 결정: 변경로그 D-24
> 관련 ID: R3-4, R7-1(용도별 모델 설정), D-24

## 1. 변경 파일
| 구분 | 파일 | 내용 |
|---|---|---|
| 수정 | `.env`(로컬, 저장소 밖 값) | `VLM_API_URL`·`VLM_MODEL_NAME`을 Gemma-4-12B-it 서버로 변경, 이전 Qwen3-VL 값은 주석으로 보존 |
| 수정 | `.env.example` | VLM 절에 `VLM_MODEL_NAME=gemma-4-12B-it` 예시, `EXCEL_VLM_ENABLED`·`EXCEL_VLM_TIMEOUT`·`EXCEL_VLM_MAX_TOKENS`(이름만) |
| 수정 | `adrag_backend/app/core/config.py` | `vlm_api_url`·`vlm_api_key`·`vlm_model_name`(기본 빈 값), `excel_vlm_enabled`(기본 false)·`excel_vlm_timeout`·`excel_vlm_max_tokens` |
| 신규 | `adrag_backend/app/ingest/excel_vlm/client.py` | `VisionClient`: 상태 확인(`/v1/models`), 이미지 입력 호출, json_schema 강제(400이면 빼고 재시도), 시간 초과·5xx 1회 재시도 |
| 신규 | `adrag_backend/app/ingest/excel_vlm/flowchart/prompt.py` | 프롬프트 0.3(노드 ID·위치 단계·확정 연결·남은 항목), 답 스키마(노드 ID·단계 번호 enum) |
| 신규 | `adrag_backend/app/ingest/excel_vlm/flowchart/merge.py` | VLM 답 검증·병합(목록 밖 ID·자기 자신·중복·확정 연결 뒤집기 버림, 순환·라벨 중복·선 근거 없음 → 신뢰도 낮음, 단계는 도형 묶음 행 안만) |
| 신규 | `adrag_backend/app/ingest/excel_vlm/flowchart/stage_match.py` | 공정단계 이름 매칭(결정적): 노드 문구에 단계 이름(셀 전체)이 들어 있으면 그 단계, 도형 묶음 행 안만 |
| 수정 | `adrag_backend/app/ingest/excel_vlm/flowchart/geometry.py` | 노드마다 도형 묶음(`block`, 최상위 앵커 순번) 기록 |
| 수정 | `adrag_backend/app/ingest/excel_vlm/flowchart/label_copy.py` | 짧은 ID를 공정단계가 아니라 도형 위치 순서(행→열)로 매김 |
| 수정 | `adrag_backend/scripts/try_excel_vlm.py` | 이름 매칭 적용, `--vlm`·`--vlm-mode together|per-tile|both`·`--no-schema` |
| 신규 | `adrag_backend/tests/test_excel_vlm_merge.py` | 단위 테스트 10개 |
| 수정 | `adrag_backend/tests/test_excel_vlm_render.py` | 짧은 ID 순서 기대값(위치 순서) |
| 수정 | `docs/design/흐름도_VLM_보강_설계_v0.2.md`, `docs/design/01_결정사항_변경로그.md` | VLM 설정 이름(`VLM_*`), 3단계 실측(§12.3.1) |

- 적재 파이프라인은 아직 연결하지 않았다. `EXCEL_VLM_ENABLED` 기본값 false, 새 설정을 읽는 곳은 개발용 스크립트뿐이라 현재 등록 동작은 같다.
- dev 백엔드 컨테이너는 새 `.env`를 읽도록 다시 만들었다(`docker-compose -f docker-compose.dev.yml up -d --no-deps backend`, 정상 기동 확인).

## 2. 요약
- `VLM_API_URL`·`VLM_API_KEY`·`VLM_MODEL_NAME`(사용자 지정)으로 Gemma-4-12B-it를 호출했다. 로컬·컨테이너 모두 접속, 모델 최대 길이 32768, **json_schema 구조화 출력을 받아 줬다**(재시도 없음). 이미지 3장 + 노드 46개 프롬프트가 약 2.3~2.8천 토큰, 응답 0.9~1.5천 토큰, 16~27초.
- **실험 결론: 이 샘플에서는 VLM이 더하는 것이 없다.**
  - 프롬프트 0.2(자유): 공정단계를 뜻으로 12개 맞혔지만, 그림에 없는 연결을 지어냈다("중간 검수 → (NG) Interlock" 등). 좌표 보강으로 그려진 선 20개를 이미 모두 찾았으므로 남은 항목(판단 노드 1개의 분기, 선 없는 상자 1개)의 정답은 "선 없음"인데 그럴듯한 선을 만들었다. 단계도 4개를 잘못 바꿨다. 조각별 호출은 더 나빴다(지어낸 선 3, 잘못 바뀐 단계 8, 54초).
  - 프롬프트 0.3(선 없으면 금지, 위치 단계 기본): 지어낸 선은 0이 됐지만 단계도 하나도 바꾸지 않았다.
  - VLM이 맞힌 단계는 대부분 **노드 문구에 단계 이름이 그대로 들어 있는 경우**였다. 이것을 결정적 이름 매칭으로 옮기니 **단계 11/13, 잘못 바뀜 0, 시간 0**이었다. 그 위에 VLM을 더해도 변화가 없었다(16초).
- 반영한 안전장치: 좌표로 못 찾은 선이 0개면 VLM 추가 연결은 `confidence=low`(`no_line_evidence`), VLM 단계는 노드가 속한 도형 묶음의 행 안에서만, 확정 연결을 뒤집는 답은 버림.

## 3. 완료 기준 충족 근거

### 3.1 실측 (컨테이너, `python scripts/try_excel_vlm.py --sample <사본> --out /tmp/try_vlm --render --vlm --vlm-mode both`)
| 조건 | 추가 연결(실제 선 없음) | 단계 맞음(바뀌어야 할 13개) | 단계 잘못 바뀜 | 호출 시간 |
|---|---|---|---|---|
| 좌표만(위치 기준) | — | 1 | 0 | — |
| VLM 프롬프트 0.2, 한 요청 | 1(지어냄) | 12 | 4 | 18초 |
| VLM 프롬프트 0.2, 조각별 3회 | 3(지어냄) | 12 | 8 | 54초 |
| VLM 프롬프트 0.3, 한 요청 | 0 | 1 | 0 | 27초 |
| **좌표 + 이름 매칭(VLM 없음)** | **0** | **11** | **0** | **0** |
| 좌표 + 이름 매칭 + VLM 0.3, 한 요청 | 0 | 11 | 0 | 16초 |

- "바뀌어야 할 13개"는 렌더링 그림과 단계 이름을 보고 검토자(Claude)가 정한 기준이다(저장소에 넣지 않음). 사용자 확인이 필요하다(결정 9 정답 목록).
- 이름 매칭으로 못 맞힌 2개: "출하 검사" 판단 노드(단계 이름은 "출하 검수"), "작업 완료"(8단계로 볼지 판단 필요).
- VLM 답 원문·병합 결과·확인용 md는 컨테이너 임시 폴더에 만들고 작업 임시 폴더로 옮겨 확인한 뒤 컨테이너 쪽은 지웠다.

### 3.2 테스트
```
pytest -q tests/test_excel_vlm_merge.py tests/test_excel_vlm_render.py tests/test_excel_vlm_flowchart_geometry.py --noconftest   # 로컬·컨테이너
32 passed
pytest -q (위 3개 + test_excel_ingest_routing, test_excel_image_links, test_spreadsheet_resource_service) --basetemp=<짧은 경로>
70 passed, 4 skipped
```
새 테스트 10개: 이름 매칭(셀 전체·짧은 이름 제외·묶음 제한 2), 프롬프트·스키마 enum, JSON 파싱, 병합(버림 4종·충돌·unknown, 선 근거 없음, 순환·라벨 중복, 단계 제한), 호출(400 → 스키마 빼고 재시도·인증 머리말, 5xx 오류·상태 확인·설정 없음).

## 4. 마이그레이션
없음.

## 5. 되돌리는 방법
- `.env`의 VLM 세 줄을 주석의 이전 값으로 되돌리고 dev 백엔드 컨테이너를 다시 만든다.
- `config.py`의 `2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강` 블록, 신규 파일 4개(`client.py`, `prompt.py`, `merge.py`, `stage_match.py`)와 `tests/test_excel_vlm_merge.py`를 지운다. 다른 코드가 부르지 않는다.

## 6. 남은 이슈·결정 필요
1. **VLM 역할 재검토(결정 필요)** — 설계는 "XML → 좌표 → VLM"이었지만, 이 샘플에서는 좌표 + 이름 매칭으로 충분하고 VLM은 지어내거나 아무것도 하지 않았다. 제안:
   - (A, 권고) 다음 단계(청크·파이프라인 연결)는 **좌표 보강 + 이름 매칭만** 켠다(`FLOWCHART_GEOM_ENABLED`). VLM은 `EXCEL_VLM_ENABLED=false` 그대로 두고, 판정 규칙을 "좌표로 못 찾은 선이 남았을 때만 VLM 호출"로 좁힌다(선이 없는 판단 노드·고립 노드만 남은 경우는 VLM이 근거 없이 추측할 뿐이므로 부르지 않음). 다른 파일에서 선이 남는 경우와 다른 처리 종류(성적서 그림 등)를 위해 VLM 코드는 유지한다.
   - (B) VLM을 계속 켜되 결과는 `vlm_conflicts`(그림과 다른 확정 연결 알림)와 검수 md 표시용으로만 쓰고 청크에는 넣지 않는다.
   - (C) 프롬프트를 더 다듬어 단계 매핑을 VLM에 맡긴다(이 샘플 기준으로는 이름 매칭보다 나은 점이 확인되지 않음).
2. 정답 목록(결정 9): "출하 검사"·"작업 완료"의 단계와, 1단계 보고서의 의미 확인 2건(NG 되돌아감, 입고 방향)을 함께 확인해 주시면 정확도를 확정한다.
3. 이름 매칭의 동의어("검사"≈"검수")는 넣지 않았다. 고객 문서마다 표현이 달라 규칙을 늘리면 잘못 바뀔 위험이 있다. 필요하면 용어·동의어 사전(D-03)과 연결하는 방안을 검토한다.
4. Gemma 응답 16~27초(이미지 3장). 적재 작업 안에서 부르는 결정(결정 6)이면 흐름도 1장당 등록 시간이 그만큼 늘어난다.
5. 구현 중 결정할 것(설계 §13): 2·3·7·9. 로컬 커밋 안 함(1단계와 같은 이유).

## 7. 요구사항 정의서·기능 목록에 반영할 것
- R3-4 비고(제안): "XML + 좌표 보강 + 공정단계 이름 매칭. VLM 보강은 선택(설정)" — 결정 1 결과에 따라 확정.
