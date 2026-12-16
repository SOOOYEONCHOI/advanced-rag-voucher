# PDF 후처리 헤더 보존·본문 누락 수정 — 2026-12-15

관련 ID: 변경로그 D-30, R2(문서 등록·파싱), SFR-048(법령 조문 경계 보정), 계획서 `docs/design/PDF_후처리_헤더보존_수정계획_v1.0.md` Task 0~7

## 1. 요약

docling-parser가 준 페이지별 markdown을 백엔드가 후처리하면서 헤더와 본문을 잃던 문제 5가지를 고쳤다. 설정값(토글) 없이 항상 적용된다(12-11 사용자 결정, CLAUDE.md 규칙 6 삭제).

| 문제 | 수정 전 | 수정 후 |
|---|---|---|
| ① PDF·DOCX·이미지의 docling `#` 헤더 | 로더가 모두 지움(해설서 457개 → 0개) | 지우지 않음. 승격 단계에서 법령 패턴이면 법령 수준, 아니면 `## `로 통일 |
| ② 빈 페이지 뒤 본문 줄 | 페이지를 합쳐 정제한 뒤 줄 수로 다시 잘라 줄 범위가 밀림(해설서 159줄, 시행령 3줄 누락) | 페이지마다 따로 정제·승격(`converter._preprocess_page`), 누락 0 |
| ③ 문단 사이 빈 줄 | `\n\n` → `\n`으로 없어짐 | 유지(`\n{3,}`만 `\n\n`으로 줄임) |
| ④ 부칙 `부칙 <제30256호,…>` | 부칙으로 인식 못 해 부칙 조문이 `제11장 > 제N조`로 귀속(부칙 청크 0) | `부칙(제30256호) > 제1조` 경로, 조문 없는 부칙 본문도 남김(부칙 청크 75, 블록 18) |
| ⑤ 법령 장·절 제목, 별표 경계 | 경로가 `제1장`뿐, 별표 목록 줄이 별표 경계로 잡히고 머리글로 빠진 별표 제목을 놓침(별표 31종) | 경로 `제1장 총칙`, 목록 줄은 `별표 목록` 블록, 빠진 별표 시작 복원(별표 1~35 전부) |

일반 문서는 이제 docling 헤더로 절을 나누고, 같은 상위 절 아래 짧은 절은 800자까지 합친 뒤, 절마다 800자/160자로 다시 나눈다(3.5절). 청크마다 `header_path`(절 경로)를 채우고 본문 앞에 기존 설정 `header_path_format`의 `[목차: Ⅰ. 법의 목적 > 1. 제정 이유]`를 붙인다. 헤더가 없는 문서는 기존 방식 그대로 나눈다.

## 2. 변경 파일

| 파일 | 내용 |
|---|---|
| `adrag_backend/app/parsers/loaders/docling_loader.py` | `PRESERVE_HEADERS_FOR`와 `#` 제거 루프 삭제. 모든 형식에 표 구분선 정리·불필요 문자 제거만 적용 |
| `adrag_backend/app/parsers/utils/converter.py` | `_preprocess_page` 추가, `markdown_to_langchain`을 페이지별 처리로 변경 |
| `adrag_backend/app/parsers/utils/text_cleaner.py` | 문단 빈 줄 제거(`\n{2}` → `\n`) 삭제, 법령 개정 표기·부칙 공포번호 꺾쇠 보존(`_remove_tags_keep_revisions`, 3.7절) |
| `adrag_backend/app/parsers/utils/header_promoter.py` | `SUPPLEMENT_LINE`(공포번호 붙은 부칙, 꺾쇠 허용), 별표 앞 번호·글머리표 허용, docling 헤더 재승격, "제" 없는 편·장·절·관은 뒤에 공백 필요, `is_law_heading`·`strip_docling_heading_marks` 추가 |
| `adrag_backend/app/parsers/chunkers/law.py` | 장·절 제목 경로, 부칙 블록(`부칙(제N호)`), 별표 목록 블록과 별표 시작 복원(`_recover_annex_headings`) |
| `adrag_backend/app/parsers/chunkers/general.py` | `heading_sections`(번호 종류 고정 순위, 부록·법령 전문은 새 최상위, 본문 없는 짧은 형제 헤더는 다음 절 앞에 붙임), `merge_short_sections`(짧은 절 합치기), 절 단위 분할과 위치 접두어 |
| `adrag_backend/app/parsers/chunkers/manual.py` | 페이지마다 `strip_docling_heading_marks` 적용(판정·결과가 수정 전과 같게) |
| `adrag_backend/app/parsers/processor.py` | 유형 판정 입력에 `strip_docling_heading_marks` 적용, `_chunk_general`이 `header_path`를 `None`으로 덮던 루프 삭제 |
| `adrag_backend/app/parsers/metadata_extractor.py` | `extract_doc_title`이 `[목차: …]` 줄을 건너뛰고 `## ` 헤더도 제목 후보로 봄 |
| `adrag_backend/tests/parsers/test_pdf_postprocess.py` (새 파일) | 합성 문자열 단위 테스트 48개 |
| `adrag_backend/tests/parsers/baseline_parse_snapshot.json` | 파싱 기준선 18건 갱신 |
| `adrag_backend/scripts/check_pdf_postprocess.py` (새 파일) | 파서 원본 JSON으로 단계별 손실을 재는 dev 도구. 표준 출력은 숫자·경로 이름만, 원문은 `--out` 폴더에만 씀 |
| `docs/design/01_결정사항_변경로그.md` | D-30 |

## 3. 완료 기준 충족 근거

### 3.1 실제 문서 2종 (`scripts/check_pdf_postprocess.py`, 파서 원본 응답 기준)

| 지표 | 시행령(154쪽, law) 전 → 후 | 해설서(249쪽, general) 전 → 후 |
|---|---|---|
| 청크 수 | 374 → 398 | 294 → 365 |
| 페이지 매핑 후 사라진 본문 줄 | 3 → 0 | 159 → 0 |
| 청크에 없는 본문 줄 | 37 → 37 (표지 머리글, 수정 전과 같음) | 0 |
| 원본 헤더가 청크 본문에 남은 수 | — | 457/457 |
| 원본 헤더가 `header_path`에 들어간 수 | — | 0 → 309/457 (나머지는 짧은 절 합치기로 상위 경로에 묶인 절 제목으로, 본문 헤더 줄에는 남음) |
| 부칙 청크 / 블록 | 0 → 75 / 18 | — |
| 별표 번호 | 31종 → 35종(1~35) | — |
| `제11장 벌칙` 경로 | 부칙 조문까지 귀속 → 제119조 하나 | — |

### 3.2 파싱 기준선 18건 (`tests/parsers/make_parse_baseline.py --check`)

- 문서 유형(doc_type) 변화 0건, 법령 문서 조문 유실 0건.
- 일반 문서는 `header_path`가 생기면서 경로 문자열에서 조문 번호가 잡히기 시작했다(0 → N). 이것은 해설서에 옮겨 실은 법령 전문과 제목 속 인용("…(제174조)")에서 나온 값이며 법령 조문 구조가 아니다. 짧은 절 합치기 후에는 짧은 조문 절이 상위 경로로 묶여 이 값이 다시 줄었다(일반 문서 5건).
- 기준선 파일은 수정 후 결과로 갱신했다.

### 3.3 일반 문서 청크 길이 (기준선 일반 문서 8건, 접두어 제외 글자 수)

| 문서 | 쪽 | 청크 수정 전 → 절 분할 → 합치기 후 | 중앙값 | 100자 미만 |
|---|---|---|---|---|
| 해설서 A | 249 | 321 → 541 → 396 | 609 → 303 → 525 | 14 → 63 → 30 |
| 가이드 B | 209 | 270 → 443 → 341 | 602 → 358 → 496 | 4 → 76 → 28 |
| 가이드 C | 209 | 350 → 506 → 392 | 574 → 318 → 504 | 24 → 77 → 36 |
| 가이드북 D | 154 | 122 → 283 → 186 | 608 → 203 → 369 | 0 → 50 → 22 |
| 해설서 E | 134 | 180 → 280 → 225 | 617 → 392 → 536 | 2 → 51 → 26 |
| FAQ F | 54 | 24 → 62 → 44 | 668 → 236 → 370 | 0 → 20 → 2 |
| 수칙 G | 26 | 9 → 37 → 21 | 694 → 152 → 192 | 0 → 8 → 2 |
| 질의회시 H | 8 | 8 → 9 → 9 | 700 → 681 → 681 | 0 → 0 → 0 |

절 경계에서 청크를 끊으면서 청크가 짧아졌던 것을 짧은 절 합치기로 대부분 되돌렸다(중앙값 약 600자 → 150~400자 → 190~540자). 수칙 G는 절마다 내용이 실제로 짧은 문서라 중앙값이 낮게 남는다. 검색 품질 영향은 재적재 후 Gold Set으로 비교해야 한다(6절).

### 3.4 테스트

| 검증 | 결과 |
|---|---|
| 새 단위 테스트 `tests/parsers/test_pdf_postprocess.py` | 48 passed |
| 표적 회귀(`test_parse_regression`·`test_pdf_postprocess`·`test_citation_mapping`·`test_document_type_selection`·`test_eval_law_testset`·`test_excel_docling_mapping`·`test_ingest_pipeline`·`test_law_detector`·`test_manual_detector`) | 기준선 갱신 전: 실패는 기준선 비교 7건(갱신 대상)과 `test_eval_law_testset` 2건. `test_eval_law_testset` 2건은 수정 전 코드(HEAD)에서도 똑같이 실패하는 기존 실패 |
| 전체 테스트(로컬, `-m "not e2e and not voice"`, 꺾쇠 보존·기준선 갱신 후, 12-16) | 983 passed / 36 failed / 24 skipped / 14 errors, 31분 52초. 실패·오류 목록은 기준선(`_pytest_tmp/baseline_g0_fail.txt`)과 같고(기존 실패였던 `test_no_fixture_disappeared_silently`는 통과), 새 실패 1건 `tests/test_storage_paths.py::test_settings_defaults`는 같은 날 별도 작업의 `app/core/config.py` 설정 정리(`chunk_output_dir`를 `REMOVED_ENV_KEYS`로 이동)에 테스트가 아직 맞춰지지 않은 것으로 이번 변경과 무관. 짧은 절 합치기 직후 978 passed |

### 3.5 최종 코드 검토 반영

전체 변경을 별도 검토자(읽기 전용)가 검토했다. 반드시 고칠 것은 0건이었고, 고치는 게 좋은 것 4건을 모두 고쳤다. 고칠 때마다 실패하는 테스트를 먼저 만들었다.

| 지적 | 수정 | 테스트 |
|---|---|---|
| 일반 문서 제목이 `[위치: …]`로 저장됨(출처 화면 제목) | `extract_doc_title`이 위치 접두어 줄을 건너뛰고 `## ` 헤더를 제목 후보로 봄 | `test_doc_title_ignores_location_prefix` |
| 헤더 없는 문서의 본문 줄 "3 관리감독자는…"이 절 헤더가 됨 | "제" 없는 편·장·절·관은 뒤에 공백·줄 끝 필요 | `test_body_line_starting_with_number_and_unit_word_is_not_heading` |
| 목차처럼 본문 없는 형제 헤더가 제목만 있는 청크가 됨 | 30자 미만이면 다음 절 앞에 붙임(텍스트 손실 없음) | `test_toc_heading_run_makes_no_title_only_chunks` |
| 머리말 "1."이 Ⅰ장보다 먼저 나오면 경로가 뒤집힘 | 번호 종류 깊이를 고정 순위로 정함 | `test_heading_depth_uses_fixed_rank_not_first_appearance` |

### 3.6 짧은 절 합치기 (12-15 사용자 요청으로 추가)

`general.merge_short_sections`가 `heading_sections` 결과를 받아 묶는다.

| 규칙 | 내용 |
|---|---|
| 형제 묶음 | 상위 경로가 있는 짧은 절에서 시작해, 그 상위 경로 안의 다음 절을 합친 길이가 800자 이하인 동안 붙인다. 상위 절·최상위 절(Ⅰ·Ⅱ, 부록) 경계는 넘지 않는다. 경로는 묶인 절들의 공통 상위 경로이고, 각 절 제목은 본문의 `##` 줄로 남는다 |
| 헤더 줄만 있는 절 | FAQ의 `## 질문…` 뒤 `## A` 답변처럼 헤더 줄만 있는 절은 길이와 관계없이 바로 다음 절에 붙인다(그 뒤로는 800자 안에서만 잇는다). 다음 절 제목이 5자 미만 표지("A", "답변")면 경로는 질문, 아니면 다음 절의 경로다. 답변이 길어 여러 청크로 나뉘어도 청크마다 `[목차: 질문]`이 붙는다 |

수정 전에는 FAQ 문서에서 질문이 제목만 있는 청크(61자 등)가 되고 답변은 경로 `['A']`인 별도 청크가 되어, 답변 청크에 질문이 빠져 있었다. 합치기 후에는 질문과 답이 한 청크(또는 같은 질문 경로)에 들어간다.

| 테스트 | 확인 내용 |
|---|---|
| `test_short_sibling_sections_are_merged_up_to_chunk_size` | 짧은 형제 절 3개가 한 청크, 긴 절은 따로 |
| `test_sections_under_different_parents_are_not_merged`, `test_top_level_sections_are_not_merged` | 상위 경계를 넘지 않음 |
| `test_heading_only_question_is_merged_with_its_answer`, `test_long_answer_chunks_all_carry_question_path` | FAQ 질문·답 묶음과 경로 |
| `test_heading_only_section_before_titled_section_uses_that_section_path` | 답 없는 질문 뒤 장 제목이면 장 경로 |
| `test_heading_only_article_run_is_not_merged_beyond_chunk_size` | "제N조(…) 본문" 헤더 줄이 이어져도 800자 넘게 묶지 않음 |
| `test_merged_chunk_offsets_point_to_raw_text` | 합친 청크 offset이 원문 기준 |

### 3.7 법령 개정 표기 꺾쇠 보존 (12-16 사용자 요청으로 추가)

docling 원본의 `&lt;개정 2020. 9. 8., 2022. 8. 16.&gt;`가 청크에서 `개정 2020. 9. 8., 2022. 8. 16.`으로 꺾쇠 없이 나오던 문제다. 원인은 처음 가져온 소스부터 있던 `text_cleaner.py`의 정제 코드였다.

| 원인 | 수정 |
|---|---|
| `rm_unnecessary_char`·`preserve_line_breaks_in_text`가 개정 표기를 HTML 태그 제거에서 보호한 뒤 되돌릴 때 `original[1:-1]`로 꺾쇠를 잘라냄(의도된 동작이었음) | 원문 그대로 되돌림. 두 함수와 표 줄 처리가 공통 함수 `_remove_tags_keep_revisions`를 씀 |
| 보호 패턴 `[개정신설삭제전부개정]`이 단어가 아닌 글자 하나를 뜻하는 문자 클래스라 `<제30256호, …>`도 첫 글자 "제"로 걸림 | 단어 단위 패턴 `_REVISION_MARK`(개정·전문개정·전부개정·일부개정·신설·삭제, 부칙 공포번호 `제N호`) |
| 표 줄은 보호 없이 `<…>`를 지워 표 칸 안 개정 표기가 내용째 사라짐 | 표 줄도 같은 보호 적용 |
| 부칙 줄 인식 `SUPPLEMENT_LINE`이 꺾쇠 없는 `부칙 제N호`만 인식 | `부칙 <제N호 …>`도 인식(`<?` 허용) |

- 시행령(154쪽): 원본 `&lt;개정`·`&lt;신설`이 청크에 `<개정 …>` 54곳, `<신설 …>` 6곳으로 꺾쇠째 남는다. 청크 398·별표 35종 그대로, 부칙 블록 18 → 19.
- 기준선: 법령 문서 3건 청크 수 ±2(384→382, 804→805, 852→854), 유형 변화·조문 유실 0.
- 장 제목 줄(`제1장 총칙 <개정 …>`)과 부칙 줄은 원래처럼 청크 본문이 아니라 경로(`제1장 총칙`, `부칙(제30256호)`)로 남는다. 조문 끝의 개정 표기는 본문에 꺾쇠째 남는다.
- 화면: 출처 미리보기(`CitationPanel.vue`)는 PDF 청크를 `escapeHtml`로 이스케이프하므로 `<개정 …>`가 그대로 보인다. 화면 수정 없음.
- 테스트 6개 추가(`test_revision_brackets_are_kept`, `test_supplement_promulgation_brackets_are_kept`, `test_revision_brackets_survive_both_cleaning_passes`, `test_revision_in_table_cell_is_kept`, `test_other_html_tags_are_still_removed`, `test_law_chunks_keep_revision_brackets_and_paths`).

### 3.8 접두어 라벨 "위치" → "목차" (12-16 사용자 결정)

일반 청크 본문 앞 접두어를 `[위치: …]`에서 `[목차: …]`로 바꿨다(`app/parsers/config.py`의 `header_path_format` 기본값). 접두어는 모든 일반 청크와 임베딩·BM25 색인에 들어가는데, "위치"는 "소화기 위치", "비상구 위치"처럼 질문에 자주 나오는 단어라 검색 잡음이 되고, 물리적 위치로 오해될 수 있다. "문서 계층"도 검토했으나 "문서"가 질문에 자주 나와 같은 문제가 있어 제외했다.

- `extract_doc_title`의 접두어 판정은 하드코딩(`"[위치:"`) 대신 `header_path_format`의 앞뒤 문자열로 한다. 형식을 다시 바꿔도 제목 추출이 깨지지 않는다.
- 기준선: 일반 문서 7건의 본문 텍스트만 바뀜(청크 수·경로 변화 없음), 법령·매뉴얼 변화 없음.
- 3.5절 최종 검토 표의 `[위치: …]`는 당시 표기다.

## 4. 마이그레이션 여부

없음. DB 스키마·Qdrant 컬렉션 구조·설정값을 바꾸지 않았다. 다만 **이미 적재된 PDF·DOCX·이미지 문서는 재등록해야** 새 청크 구조가 반영된다. Excel 경로와 docling-parser 서버 코드는 바꾸지 않았다.

## 5. 되돌리는 방법

변경 파일(2절)을 SVN 기준본으로 되돌리고(`svn revert` 또는 로컬 git의 HEAD 파일로 복원), 새 파일 2개(`tests/parsers/test_pdf_postprocess.py`, `scripts/check_pdf_postprocess.py`)를 지운다. 그 사이 재등록한 문서가 있으면 되돌린 코드로 다시 등록해야 청크가 이전 구조로 돌아간다.

## 6. 남은 이슈

1. **합친 청크의 위치 정보**: 짧은 절을 합친 청크는 경로가 공통 상위 경로라서 출처에 표시되는 절 이름이 한 단계 거칠어진다(예: `Ⅲ. 안전수칙 > 1. 보호구 착용` → `Ⅲ. 안전수칙`). Gold Set 비교 때 출처 정확도도 함께 본다.
2. **재적재·Gold Set 비교**: dev에서 PDF 문서를 재등록하고 법령·일반 질문 세트로 전후를 비교해야 한다. 운영 반영은 그 결과를 보고 결정한다.
3. **DOCX·이미지에도 적용됨**: 로더가 형식 구분 없이 docling 헤더를 남긴다. DOCX·이미지의 실제 docling 헤더 품질은 실물로 확인하지 못했다.
4. **운영배포 가이드 v1.1 42행**: 삭제된 CLAUDE.md 규칙 6("새 기능은 설정값으로") 문구가 남아 있다. 문서 정리 때 함께 고친다.
5. **미룬 사소한 지적**(최종 검토 Minor 9건): `1.1` 번호가 `1.`과 같은 깊이로 취급됨, 조문 헤더 제목이 본문 첫 문장까지 경로에 들어감, 줄 첫머리 "부칙 제3호 …" 인용 오인, 50자 미만 부칙 본문 누락, 앞 15자가 같은 별표 복원, "[별표 3]에 따른…" 본문 줄의 별표 목록 오인, 공백 없는 `#1` 라벨 승격, "…법률"로 끝나는 일반 소제목의 최상위 승격, 출처·LLM 문맥에 `[위치]`와 `##` 표시 중복.

## 7. 요구사항 정의서·기능 목록에 반영할 것

- R2(문서 등록·파싱): "PDF 헤더 구조를 청크 위치 정보(`header_path`)로 보존하고, 법령 부칙은 공포번호별 경로로 나눈다."
