# PDF 후처리 헤더 보존·본문 누락 수정 구현 계획 v1.0 (2026-12-11)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** docling-parser가 준 PDF markdown을 백엔드가 후처리할 때 헤더·본문이 사라지거나 잘못 귀속되는 문제 5가지를 설정값 없이 항상 적용되는 방식으로 고친다.

**Architecture:** 로더(`_map_result`)는 docling 헤더를 지우지 않는다. 변환기(`markdown_to_langchain`)는 페이지마다 따로 정제·헤더 정규화를 하고 이어 붙이지 않는다(페이지 줄 범위 계산 제거). 헤더 정규화는 법령 패턴에 맞으면 법령 수준(`#`/`##`/`###`)으로, 아니면 docling 헤더(`##`)로 통일한다. 법령·매뉴얼 청커와 유형 판정은 docling 헤더 표시를 떼고 기존과 같은 입력을 보고, 일반 청커만 docling 헤더로 절을 나누고 `header_path`를 만든다.

**Tech Stack:** Python 3.12, langchain_text_splitters, pytest

**근거 분석:** 2026-12-11 대화 분석(해설서 249쪽·시행령 제36540호 154쪽 재현). 요약은 메모리 `pdf-postprocess-heading-loss`.

## Global Constraints

- 설정값(토글)을 새로 만들지 않는다. 사용자 지시(2026-12-11): "설정값은 필요없고 무조건 수정방향만 적용". CLAUDE.md 절대 규칙 6은 같은 날 삭제되었다. 변경로그 D-30에 결정으로 남긴다.
- 기존 설정 `include_header_path_in_content`(기본 True)·`header_path_format`(`"[위치: {path}]"`)은 지금 쓰이지 않는 값이며, 일반 청커가 이 값을 그대로 쓰도록 연결만 한다(새 설정 아님).
- docling-parser 서버 코드는 수정하지 않는다(CLAUDE.md 규칙 5).
- Excel(`OOXML_SPREADSHEET_EXTENSIONS`) 경로는 건드리지 않는다.
- 수정 주석: `# 2026.12.11(sooyeon.choi) 수정 - 설명` / `추가 - 설명`(메모리 `frontend-change-comment`).
- 테스트에 실제 문서 원문·이미지를 넣지 않는다. 합성 문자열만 쓴다(CLAUDE.md 규칙 3).
- 커밋하지 않는다. `docling_loader.py` 등에 이미 미커밋 변경이 있어 작업 단위 커밋이 남의 변경을 섞는다. 사용자가 요청하면 로컬 커밋만 한다.
- 테스트 실행: `cd adrag_backend && pytest -q <경로> --basetemp=<짧은 경로>` (rag_chatbot_test 동시 실행 금지, 경로 명시).

## Review Focus

1. **빈 페이지가 연속으로 여러 개**(표지·간지) → 이후 페이지의 모든 줄이 자기 페이지에 그대로 남아야 한다. Task 1 테스트에 빈 페이지 2개 연속 사례를 넣는다.
2. **본문 안에서 "부칙 제2조제4항에 따라…"처럼 부칙을 인용하는 줄** → 부칙 헤더로 오인하면 안 된다. Task 3 테스트.
3. **docling이 법령 헤더를 `## 제1장 총칙`처럼 이미 헤더로 준 경우** → `## `가 아니라 법령 수준 `# 제1장 총칙`으로 다시 매겨져야 장 인식이 유지된다. Task 4 테스트.
4. **docling 헤더가 연속으로 붙어 나오고 본문이 없는 경우**(`## Ⅱ. 정의` 바로 뒤 `## 1. 개념`) → 제목만 있는 빈 청크를 만들지 않고 다음 절 경로에 상위로 들어가야 한다. Task 5 테스트.
5. **docling 헤더가 전혀 없는 PDF**(pdfplumber 경로, 텍스트 위주 문서) → 일반 청커가 기존 번호 추정 방식(`build_section_index`)으로 동작하고 `header_path`는 빈 목록이어야 한다. Task 5 테스트.

---

## 파일 구조

| 파일 | 책임 | 작업 |
|---|---|---|
| `adrag_backend/app/parsers/utils/converter.py` | 페이지별 정제·헤더 정규화 후 LCDocument 생성 | Task 1 |
| `adrag_backend/app/parsers/utils/text_cleaner.py` | 문단 빈 줄 유지 | Task 2 |
| `adrag_backend/app/parsers/utils/header_promoter.py` | 부칙·별표 규칙 확장, docling 헤더 정규화·표시 제거 함수 | Task 3, 4, 6 |
| `adrag_backend/app/parsers/chunkers/law.py` | 부칙 경로, 장·절 제목, docling 헤더 제거, 별표 경계 보완 | Task 3, 4, 6 |
| `adrag_backend/app/parsers/loaders/docling_loader.py` | `#` 제거 로직 삭제 | Task 4 |
| `adrag_backend/app/parsers/processor.py` | 판정 입력 보정, 일반 문서 `header_path` 초기화 제거 | Task 4, 5 |
| `adrag_backend/app/parsers/chunkers/manual.py` | 메뉴 경로 인식 전 docling 헤더 표시 제거 | Task 4 |
| `adrag_backend/app/parsers/chunkers/general.py` | docling 헤더 기반 절 분할·`header_path`·본문 위치 접두어 | Task 5 |
| `adrag_backend/tests/parsers/test_pdf_postprocess.py` | 이 계획의 단위 테스트(신규) | 전 Task |
| `adrag_backend/scripts/check_pdf_postprocess.py` | 파서 원본 JSON으로 단계별 손실 측정(dev 도구, 신규) | Task 7 |
| `adrag_backend/tests/parsers/baseline_parse_snapshot.json` | 회귀 기준선 갱신 | Task 0, 7 |
| `docs/design/01_결정사항_변경로그.md`, `docs/design/reports/pdf-postprocess-heading.md` | D-30, 보고서 | Task 7 |

---

### Task 0: 수정 전 기준선 확정

현재 기준선은 이미 어긋나 있다(`make_parse_baseline.py --check`에서 md 픽스처 4건 사라짐·새 문서). 수정 영향만 보이도록 현재 코드 기준으로 먼저 맞춘다.

- [ ] **Step 1:** `cd adrag_backend && python tests/parsers/make_parse_baseline.py --check > <scratch>/baseline_before_check.txt` 로 현재 차이를 보관한다.
- [ ] **Step 2:** `python tests/parsers/make_parse_baseline.py` 로 현재 코드 기준선을 기록한다.
- [ ] **Step 3:** `pytest -q tests/parsers/test_parse_regression.py --basetemp=<scratch>/bt0` → PASS.
- [ ] **Step 4:** `scripts/check_pdf_postprocess.py`(Task 7에서 작성)를 아직 없으므로, 대화에서 받은 원본 JSON 2건(scratchpad `raw/general.json`, `raw/law.json`)을 `<scratch>`에 복사해 둔다. 원본이 없으면 dev 파서로 다시 받는다(분석 때와 같은 방법, pull 방식).

---

### Task 1: 페이지별 처리로 본문 줄 누락 제거

**Files:**
- Modify: `adrag_backend/app/parsers/utils/converter.py:51-124`
- Test: `adrag_backend/tests/parsers/test_pdf_postprocess.py`

**Interfaces:**
- Produces: `markdown_to_langchain(...)` 시그니처·반환 형식은 그대로. 내부에 `_preprocess_page(text: str) -> str` (format_table_with_line_breaks → rm_unnecessary_char → strip_bold_law_markers → promote_headers) 를 둔다. Task 4에서 promote_headers 동작이 바뀌어도 이 함수는 그대로 쓴다.

- [ ] **Step 1: 실패 테스트 작성**

```python
def _meta(pages):
    return [{"text": t, "metadata": {"page": i + 1, "page_count": len(pages), "file_type": "pdf"}}
            for i, t in enumerate(pages)]

def test_empty_pages_do_not_drop_following_lines():
    pages = ["가 문단 첫 줄\n\n가 문단 둘째 줄", "", "<!-- image -->", "나 페이지 첫 줄\n나 페이지 둘째 줄", "다 페이지 첫 줄"]
    docs = markdown_to_langchain(_meta(pages), source_path="x.pdf")
    text = {d.metadata["page"]: d.page_content for d in docs}
    assert "나 페이지 첫 줄" in text[4] and "나 페이지 둘째 줄" in text[4]
    assert "다 페이지 첫 줄" in text[5]
    assert "나 페이지 첫 줄" not in text[1] + text[2] + text[3]

def test_page_count_and_order_kept():
    docs = markdown_to_langchain(_meta(["a1", "", "c1"]), source_path="x.pdf")
    assert [d.metadata["page"] for d in docs] == [1, 2, 3]
```

- [ ] **Step 2:** `pytest -q tests/parsers/test_pdf_postprocess.py -k "empty_pages or page_count" --basetemp=<scratch>/bt1` → 첫 테스트 FAIL(줄이 사라지거나 앞 페이지에 붙음).
- [ ] **Step 3:** `markdown_to_langchain`에서 전체 결합·`page_line_counts` 계산·슬라이싱을 없애고, 페이지마다 `_preprocess_page`를 적용한 결과를 그 페이지의 `page_content`로 쓴다. `flatten_tables`·`extract_header_path`(이전 페이지 경로 이어받기)는 지금처럼 페이지 단위로 적용한다.
- [ ] **Step 4:** 같은 명령 → PASS. `pytest -q tests/test_law_detector.py tests/test_manual_detector.py tests/test_document_type_selection.py --basetemp=<scratch>/bt1b` → PASS.

---

### Task 2: 문단 빈 줄 유지

**Files:**
- Modify: `adrag_backend/app/parsers/utils/text_cleaner.py:177` (`re.sub(r'\n{2}', '\n', result)` 삭제)
- Test: `adrag_backend/tests/parsers/test_pdf_postprocess.py`

- [ ] **Step 1: 실패 테스트 작성**

```python
def test_paragraph_blank_line_is_kept():
    out = rm_unnecessary_char(format_table_with_line_breaks("첫 문단\n\n둘째 문단\n\n\n\n셋째 문단"))
    assert out == "첫 문단\n\n둘째 문단\n\n셋째 문단"

def test_br_in_plain_text_still_becomes_newline():
    assert format_table_with_line_breaks("가<br>나") == "가\n나"
```

- [ ] **Step 2:** 실행 → 첫 테스트 FAIL(`\n\n`이 `\n`으로 줄어듦).
- [ ] **Step 3:** 177행 치환을 지운다. `\n{3,}` → `\n\n` 축약(178행)은 유지한다.
- [ ] **Step 4:** 실행 → PASS.

---

### Task 3: 부칙 인식과 부칙 경로

**Files:**
- Modify: `adrag_backend/app/parsers/utils/header_promoter.py:29-30, 51`
- Modify: `adrag_backend/app/parsers/chunkers/law.py:24-25, 93-115, 576-588`
- Test: `adrag_backend/tests/parsers/test_pdf_postprocess.py`

**Interfaces:**
- Produces: 부칙 정규식(한 곳에 정의해 law.py가 import) — `SUPPLEMENT_LINE = r"부칙(?:\s*\d+)?(?:\s*제\s*\d+\s*호\b.*)?"`. `HEADER_RULES` 부칙 규칙, `PROMOTED_PATTERNS["annex_heading"]`(`^\s*#{1,6}\s*` + 위 식 + `$`), `["annex_plain"]`(`^\s*` + 위 식 + `$`)가 이것을 쓴다.
- Produces: law.py `_supplement_label(line: str) -> str` — 공포번호가 있으면 `"부칙(제30256호)"`, 없으면 `"부칙"`.

- [ ] **Step 1: 실패 테스트 작성** (법령 청커 입력은 `markdown_to_langchain` 결과를 쓴다)

```python
LAW_PAGES = [
    "제11장 벌칙\n제119조(과태료의 부과기준) 법 제175조에 따른 과태료의 부과기준은 별표 35와 같다.\n"
    "부칙 <제30256호,2019. 12. 24.>\n"
    "제1조(시행일) 이 영은 2020년 1월 16일부터 시행한다. 다만 일부 규정은 2021년 1월 1일부터 시행한다.\n"
    "제2조(적용례) 부칙 제2조제4항에 따라 별표 3의 개정규정은 이 영 시행 이후 착공하는 공사부터 적용한다.\n"
    "부칙 <제30509호,2020. 3. 3.>(규제 재검토기한 해제 등을 위한 144개 대통령령의 일부개정에 관한 대통령령) 이 영은 공포한 날부터 시행한다.\n"
]

def _law_chunks(pages):
    return split_law_markdown(markdown_to_langchain(_meta(pages), source_path="x.pdf"))

def test_supplement_articles_get_supplement_path():
    paths = [normalize_header_path(c.metadata["header_path"]) for c in _law_chunks(LAW_PAGES)]
    assert ["부칙(제30256호)", "제1조"] in paths
    assert ["부칙(제30256호)", "제2조"] in paths
    assert not any(p and p[0].startswith("제11장") and p[-1] in ("제1조", "제2조") for p in paths)

def test_supplement_reference_in_body_is_not_heading():
    chunk = next(c for c in _law_chunks(LAW_PAGES) if "제2조" in normalize_header_path(c.metadata["header_path"]))
    assert "부칙 제2조제4항에 따라" in chunk.page_content

def test_supplement_without_articles_keeps_body():
    chunks = _law_chunks(LAW_PAGES)
    c = next(c for c in chunks if normalize_header_path(c.metadata["header_path"]) == ["부칙(제30509호)"])
    assert "이 영은 공포한 날부터 시행한다" in c.page_content
    assert "#" not in c.page_content.splitlines()[2]   # 부칙 줄 자체에 # 표시가 남지 않는다
```

- [ ] **Step 2:** 실행 → FAIL(현재는 `제11장 > 제1조`, 부칙 본문은 제119조에 붙음).
- [ ] **Step 3:** 구현
  - header_promoter: 부칙 규칙을 `SUPPLEMENT_LINE`으로 바꾼다(수준 1 유지).
  - law.py 부칙 분기(576행): 지금처럼 이전 조문 저장·장·절 초기화 후, `current_supplement = _supplement_label(line)`, `current_header_path = current_supplement`, `current_article = [부칙 줄에서 '#' 뗀 텍스트]`, 페이지 기록. 그래서 조문 없는 부칙도 `_clean_article_text_without_header` 경로로 본문이 남는다(50자 기준 유지).
  - `_build_header_path`: `current_annex and article_num` 분기에서 `"부칙"` 대신 `current_supplement`를 쓴다. 장·절·별표 분기에서 `current_supplement`를 None으로 되돌린다.
- [ ] **Step 4:** 실행 → PASS. `pytest -q tests/test_eval_law_testset.py tests/test_eval_dataset.py --basetemp=<scratch>/bt3` → PASS(`single_source.py:163`의 `startswith("부칙")`은 새 표기에서도 성립).

---

### Task 4: docling 헤더 보존과 헤더 정규화, 장·절 제목 유지

**Files:**
- Modify: `adrag_backend/app/parsers/loaders/docling_loader.py:204-271`
- Modify: `adrag_backend/app/parsers/utils/header_promoter.py:57-78`
- Modify: `adrag_backend/app/parsers/chunkers/law.py:32-39, 590-615`
- Modify: `adrag_backend/app/parsers/chunkers/manual.py:195`
- Modify: `adrag_backend/app/parsers/processor.py:273-276`
- Test: `adrag_backend/tests/parsers/test_pdf_postprocess.py`

**Interfaces:**
- Produces: `promote_headers(markdown_text: str) -> str` — `#`로 시작하는 줄도 `#`를 뗀 뒤 `HEADER_RULES`에 맞으면 그 수준으로, 맞지 않으면 `"## " + 텍스트`(docling 헤더)로 바꾼다. `#`만 있는 빈 헤더는 빈 줄로 바꾼다. `#`가 없는 줄은 지금과 같다.
- Produces: `is_law_heading(line: str) -> bool` — `PROMOTED_PATTERNS`의 chapter·section·article·annex_heading·annex·annex_form 중 하나에 맞으면 True. 편·관 승격 줄(`^#\s+제?\s*\d+\s*편`, `^##\s+제?\s*\d+\s*관`)도 True.
- Produces: `strip_docling_heading_marks(text: str) -> str` — 헤더 줄 중 `is_law_heading`이 False인 줄의 `#`와 뒤 공백을 뗀다. 유형 판정·법령 청커·매뉴얼 청커가 이것으로 "수정 전과 같은 입력"을 얻는다.
- Produces: law.py 장·절 경로 문자열은 제목까지 포함한다: `"제1장 총칙"`, `"제2절 안전보건관리규정"`. 제목 끝의 개정 표기(`\s*(?:전문개정|개정|신설)\s*\d{4}\..*$`)는 뗀다.

- [ ] **Step 1: 실패 테스트 작성**

```python
def test_pdf_mapping_keeps_docling_headings():
    loader = DoclingApiLoader.__new__(DoclingApiLoader)
    out = loader._map_result({"pages": [{"page_no": 1, "markdown": "## 1. 제정 이유\n\n본문"}], "num_pages": 1}, "x.pdf", "pdf")
    assert out[0]["text"].splitlines()[0] == "## 1. 제정 이유"

def test_docling_law_heading_gets_law_level():
    assert promote_headers("## 제1장 총칙\n## 제1조(목적) 이 영은") == "# 제1장 총칙\n### 제1조(목적) 이 영은"

def test_docling_plain_heading_normalized_to_level2():
    assert promote_headers("### 산업재해\n#\n본문") == "## 산업재해\n\n본문"

def test_strip_docling_heading_marks_keeps_law_headings():
    assert strip_docling_heading_marks("# 제1장 총칙\n## 1항 관련)\n### 제1조(목적)") == "# 제1장 총칙\n1항 관련)\n### 제1조(목적)"

def test_chapter_title_in_law_header_path():
    chunks = _law_chunks(["## 제1장 총칙 <개정 2020. 5. 26.>\n제1조(목적) 이 영은 「산업안전보건법」에서 위임된 사항과 그 시행에 필요한 사항을 규정함을 목적으로 한다.\n"])
    assert normalize_header_path(chunks[0].metadata["header_path"]) == ["제1장 총칙", "제1조"]
    assert chunks[0].page_content.startswith("제1장 총칙 > 제1조")

def test_law_chunk_has_no_docling_heading_marks():
    chunks = _law_chunks(["제1조(목적) 이 영은 법에서 위임된 사항과 그 시행에 필요한 사항을 규정한다.\n## 참고 제목\n본문 계속 문장이다."])
    assert "## 참고 제목" not in chunks[0].page_content and "참고 제목" in chunks[0].page_content

def test_manual_menu_path_heading_still_detected():
    docs = [LCDocument(page_content="## 공사 및 작업허가 > 위험성평가 > 위험성평가 등록\n\n1. 상세정보를 등록한다.", metadata={"page": 1})]
    assert split_manual_markdown(docs)[0].metadata["header_path"] == ["공사 및 작업허가", "위험성평가", "위험성평가 등록"]
```

- [ ] **Step 2:** 실행 → FAIL.
- [ ] **Step 3:** 구현
  - docling_loader `_map_result`: `PRESERVE_HEADERS_FOR`·`preserve_headers` 분기와 `#` 제거 루프를 지우고 모든 형식에 `rm_unnecessary_char(normalize_markdown_table_separators(md_text))`만 적용한다. 214-218행 docstring과 266-270행 로그(`preserve_headers=`)를 새 동작에 맞게 고친다.
  - header_promoter: `promote_headers`를 위 Interfaces대로 바꾸고 `is_law_heading`, `strip_docling_heading_marks`를 추가한다.
  - processor `process()`: 유형 판정용 `first_page_text`·`sample_text`에 `strip_docling_heading_marks`를 적용한다(청크 입력 `docs`는 그대로).
  - law.py `_prepare_promoted_lines`: 줄마다 `strip_docling_heading_marks`를 적용한다(Task 6의 별표 보완은 이 함수 안에서 그 전에 수행). 장·절 분기에서 경로 문자열을 제목 포함으로 만든다.
  - manual.py 195행: `full_text`에 `strip_docling_heading_marks`를 먼저 적용한다(매뉴얼 결과는 수정 전과 같아야 한다).
- [ ] **Step 4:** 실행 → PASS. `pytest -q tests/test_law_detector.py tests/test_manual_detector.py tests/test_document_type_selection.py tests/test_excel_docling_mapping.py --basetemp=<scratch>/bt4` → PASS.

---

### Task 5: 일반 문서 — docling 헤더로 절 분할·`header_path`·위치 접두어

**Files:**
- Modify: `adrag_backend/app/parsers/chunkers/general.py:157-252`
- Modify: `adrag_backend/app/parsers/processor.py:136-147`
- Test: `adrag_backend/tests/parsers/test_pdf_postprocess.py`

**Interfaces:**
- Consumes: Task 4의 `promote_headers` 결과(docling 헤더는 `## `, 법령 헤더는 `#`/`##`/`###`).
- Produces: `heading_sections(full_text: str) -> List[Tuple[int, int, List[str]]]` — (절 시작 offset, 절 끝 offset, header_path). 헤더 줄은 `^#{1,6}\s+(.+)$`.
- Produces: `split_general_markdown(...)` 시그니처 그대로. 각 청크 metadata에 `header_path: List[str]`, `section_title = header_path[-1]`(없으면 기존 방식). `include_header_path`가 True이고 경로가 있으면 `page_content = header_path_format.format(path=" > ".join(path)) + "\n\n" + 청크`. `char_start_offset`·`char_end_offset`는 접두어 없는 원문 기준.

수준 매기기 규칙(구현자가 임의로 정하지 않도록 고정):

| 번호 종류 | 정규식(헤더 텍스트 앞부분) |
|---|---|
| 로마 숫자 | `^[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+\.` |
| 숫자+공백(장 번호 상자) | `^\d{1,2}\s+(?!\.)` |
| 숫자+마침표 | `^\d{1,2}\.` |
| 한글 목 | `^[가-하]\.` |
| 괄호 숫자 | `^\(\d+\)` |
| 법령 장 / 절 / 조(본문에 법령을 옮겨 실은 경우) | `^제\s*\d+\s*장` / `^제\s*\d+\s*절` / `^제\s*\d+\s*조` (각각 별도 종류) |

비교는 헤더 줄에서 `#`와 공백을 뗀 텍스트로 한다. `#` 개수는 수준 판단에 쓰지 않는다.

- 문서에서 **처음 등장한 순서대로** 번호 종류에 깊이 0, 1, 2…를 준다. 이미 깊이가 정해진 종류가 다시 나오면 경로를 그 깊이까지 자르고 새 제목을 붙인다.
- 번호 없는 헤더는 "현재 경로 + 1" 깊이의 잎으로 붙고, 다음 번호 없는 헤더가 오면 그 잎을 교체한다(쌓지 않는다).
- 본문이 비어 있는 절(헤더 바로 다음이 헤더)은 청크를 만들지 않는다. 그 제목은 경로에만 남는다.
- 첫 헤더 앞 텍스트(표지·목차)는 경로 `[]`로 청크를 만든다.
- 헤더가 하나도 없으면 지금 동작(전체 텍스트 RecursiveCharacterTextSplitter, `build_section_index` 기반 `section_title`, `header_path` `[]`, 접두어 없음)을 그대로 쓴다.
- 절마다 따로 `RecursiveCharacterTextSplitter(chunk_size, chunk_overlap)`로 나눈다(겹침은 절 안에서만).

- [ ] **Step 1: 실패 테스트 작성**

```python
GEN = ("표지 문구\n\n## Ⅰ. 법의 목적\n\n목적 본문이다.\n\n## 1. 제정 이유\n\n제정 이유 본문이다.\n\n"
       "## Ⅱ. 정의\n\n## 1. 개념\n\n## 산업재해\n\n산업재해 설명.\n\n## 중대산업재해\n\n중대산업재해 설명.")

def _gen(text, **kw):
    return split_general_markdown([LCDocument(page_content=text, metadata={"page": 1})], **kw)

def test_general_header_path_from_docling_headings():
    by = {c.page_content.split("\n\n", 1)[-1]: c.metadata["header_path"] for c in _gen(GEN)}
    assert by["## 1. 제정 이유\n\n제정 이유 본문이다."] == ["Ⅰ. 법의 목적", "1. 제정 이유"]
    assert by["## 산업재해\n\n산업재해 설명."] == ["Ⅱ. 정의", "1. 개념", "산업재해"]
    assert by["## 중대산업재해\n\n중대산업재해 설명."] == ["Ⅱ. 정의", "1. 개념", "중대산업재해"]

def test_general_content_has_location_prefix():
    c = next(c for c in _gen(GEN) if "제정 이유 본문" in c.page_content)
    assert c.page_content.startswith("[위치: Ⅰ. 법의 목적 > 1. 제정 이유]\n\n")
    assert c.metadata["section_title"] == "1. 제정 이유"

def test_heading_only_section_makes_no_chunk():
    assert not any(c.page_content.rstrip().endswith("## Ⅱ. 정의") for c in _gen(GEN))

def test_general_without_headings_keeps_previous_behavior():
    cs = _gen("1. 첫째 항목\n본문 하나.\n\n2. 둘째 항목\n본문 둘.")
    assert all(c.metadata["header_path"] == [] for c in cs) and cs[0].metadata["section_title"] == "1. 첫째 항목"
    assert not cs[0].page_content.startswith("[위치:")

def test_processor_keeps_general_header_path():
    # processor._chunk_general이 header_path를 None으로 덮지 않는다
    out = _chunk_general([LCDocument(page_content=GEN, metadata={"page": 1, "header_path": "무시"})], ChunkingConfig())
    assert any(c.metadata["header_path"] for c in out)
```

- [ ] **Step 2:** 실행 → FAIL.
- [ ] **Step 3:** 구현 — `heading_sections`를 general.py에 추가하고 `split_general_markdown`을 절 단위 분할로 바꾼다. 페이지 경계(`page_boundaries`)·`_resolve_page_info`·offset 계산은 기존 함수를 재사용한다. processor `_chunk_general`의 `header_path = None` 루프를 지운다.
- [ ] **Step 4:** 실행 → PASS.

---

### Task 6: 별표 경계 보완(번호 붙은 별표 제목, 별표 목록 제외, 제목으로 복원)

**Files:**
- Modify: `adrag_backend/app/parsers/utils/header_promoter.py:31-34, 52-53`
- Modify: `adrag_backend/app/parsers/chunkers/law.py:26-29, 32-39, 518-575`
- Test: `adrag_backend/tests/parsers/test_pdf_postprocess.py`

근거: 기존 법령 원본 4종 모두 별표 본문 제목에는 `■`가 있고, 별표 목록 줄(`- [별표 N] 제목`, 문서당 25~36개)에는 없다. `8. ■ … [별표 7]`처럼 번호가 붙은 본문 제목이 문서당 1~6개 있다. 시행령 제36540호는 별표 2 등의 `■` 줄을 docling이 머리글로 빼서 원본에 없다.

**Interfaces:**
- Produces: 별표·별지 승격 규칙 — `^\s*(?:\d+\.\s*)?(?:-\s*)?[■※].*?\[\s*별표\s*\d+\s*\].*$` (별지는 `별지\s*제?\s*\d+\s*호서식`). 승격 결과에서 앞 번호(`\d+\.\s*`)와 `- `는 떼고 `"## " + "■…"` 형태로 쓴다. law.py `_ANNEX_*` 패턴은 지금처럼 `^##\s*[\-■※]`로 둔다.
- Produces: law.py `_recover_annex_headings(lines: List[Tuple[str, Optional[int]]]) -> List[Tuple[str, Optional[int]]]`
  - 별표 목록 줄 `^\s*-?\s*\[\s*별표\s*(\d+)\s*\]\s*(.+)$`(■ 없음)에서 {제목 앞 15자(공백 제거): 번호} 표를 만든다.
  - 이미 `## ■ … [별표 N]` 헤더가 있는 번호는 제외한다.
  - 목록 줄 이후에 나오는 줄 중 **해당 페이지의 첫 비어 있지 않은 줄**이면서(docling 헤더든 일반 줄이든) `#`와 공백을 뗀 앞 15자가 표에 있으면, 그 줄을 `"## ■ [별표 N] " + 원래 텍스트`로 바꾼다. 번호당 한 번만 바꾼다.
  - 별표 목록 줄 자체는 첫 목록 줄에서 이전 조문을 저장하고 header_path `"별표 목록"` 블록으로 모은다(부칙 마지막 조문에 붙지 않게).

- [ ] **Step 1: 실패 테스트 작성**

```python
ANNEX_PAGES = [
    "부칙 <제36540호,2026. 7. 28.>\n이 영은 2026년 8월 1일부터 시행한다. 다만 일부 개정규정은 공포 후 6개월이 지난 날부터 시행한다.\n"
    "- [별표 1] 법의 일부를 적용하지 않는 사업 또는 사업장(제2조제1항 관련)\n- [별표 2] 안전보건관리책임자를 두어야 하는 사업의 종류(제14조제1항 관련)\n- [별표 7] 안전관리전문기관의 인력 기준(제27조제1항 관련)",
    "법의 일부를 적용하지 않는 사업 또는 사업장(제2조제1항 관련)\n| 대상 사업 | 적용 제외 규정 |\n|---|---|\n| 가 사업 | 제15조 |",
    "## 안전보건관리책임자를 두어야 하는 사업의 종류(제14조제1항 관련)\n| 사업의 종류 | 상시근로자 수 |\n|---|---|\n| 토사석광업 | 50명 이상 |",
    "8. ■ 산업안전보건법 시행령 [별표 7] <개정 2023. 6. 27.>\n안전관리전문기관의 인력 기준(제27조제1항 관련)\n1. 인력기준 본문 내용이다.",
]

def test_annex_boundaries_recovered():
    names = [normalize_header_path(c.metadata["header_path"])[0] for c in _law_chunks(ANNEX_PAGES)]
    assert {"별표 1", "별표 2", "별표 7"} <= set(names)
    assert names.count("별표 1") >= 1 and "별표 목록" in names

def test_annex_list_line_is_not_annex_boundary():
    chunks = _law_chunks(ANNEX_PAGES)
    c1 = next(c for c in chunks if normalize_header_path(c.metadata["header_path"])[0] == "별표 1")
    assert "적용 제외 규정" in c1.page_content     # 목록 줄이 아니라 본문 페이지가 별표 1이 된다

def test_numbered_annex_header_promoted():
    assert promote_headers("8. ■ 산업안전보건법 시행령 [별표 7] 개정 2023. 6. 27.").startswith("## ■ 산업안전보건법 시행령 [별표 7]")
```

- [ ] **Step 2:** 실행 → FAIL.
- [ ] **Step 3:** 구현 — 위 Interfaces대로 승격 규칙과 `_recover_annex_headings`를 추가하고 `_prepare_promoted_lines`에서 `strip_docling_heading_marks` 전에 호출한다. 목록 블록 처리는 `split_law_markdown` 메인 루프의 별표 분기 앞에 둔다.
- [ ] **Step 4:** 실행 → PASS. 전체 `pytest -q tests/parsers/test_pdf_postprocess.py --basetemp=<scratch>/bt6` → PASS.

---

### Task 7: 실제 문서 검증, 기준선 갱신, 문서화

**Files:**
- Create: `adrag_backend/scripts/check_pdf_postprocess.py`
- Modify: `adrag_backend/tests/parsers/baseline_parse_snapshot.json`
- Modify: `docs/design/01_결정사항_변경로그.md` (D-30 추가)
- Create: `docs/design/reports/pdf-postprocess-heading.md`

**Interfaces:**
- Produces: `python scripts/check_pdf_postprocess.py <파서 원본 JSON> [--out <폴더>]` — 대화 분석 때와 같은 지표를 출력한다: 원본 헤더 수, 정규화 후 헤더 수, 판정 유형·청크 수, `1_mapped` 대비 `2_docs`에서 사라진 본문 줄 수, 원본 헤더별 생존(본문/청크/메타), header_path 상위 분포. 원문은 `--out`에만 쓰고 표준 출력에는 숫자와 header_path 이름만 쓴다.

- [ ] **Step 1:** 스크립트 작성 후 두 원본 JSON으로 실행한다. 완료 기준:
  - 해설서·시행령 모두 "사라진 본문 줄" **0**.
  - 해설서: 판정 유형 `general` 유지. 원본 docling 헤더 457개 중 청크 `header_path`에 들어간 수를 기록(수정 전 메타 반영 131개). "1. 제정 이유" 절의 본문이 청크에 있고 경로가 `["Ⅰ. 법의 목적", "1. 제정 이유"]`.
  - 시행령: 판정 유형 `law` 유지. `header_path`가 `제11장 벌칙`으로 시작하는 청크는 제119조만. `부칙(제…호)`로 시작하는 청크 수 기록. 별표 경로의 서로 다른 번호 수 before/after 기록(수정 전 25종).
- [ ] **Step 2:** `python tests/parsers/make_parse_baseline.py --check` 차이를 보고서에 붙이고, 차이가 Task 1~6의 의도(부칙 경로·장 제목·별표·일반 문서 경로·줄 누락 해소)로만 설명되는지 확인한 뒤 `python tests/parsers/make_parse_baseline.py`로 갱신한다.
- [ ] **Step 3:** 회귀 테스트: `pytest -q tests/parsers tests/test_law_detector.py tests/test_manual_detector.py tests/test_document_type_selection.py tests/test_excel_docling_mapping.py tests/test_ingest_pipeline.py tests/test_citation_mapping.py tests/test_eval_law_testset.py --basetemp=<scratch>/bt7` → PASS. 이어서 일반 묶음 `pytest -q -m "not e2e and not voice" tests --basetemp=<scratch>/bt7all` 결과를 12-10 기준선(918 passed / 36 / 29 / 14)과 비교해 보고서에 적는다.
- [ ] **Step 4:** 변경로그 D-30(설정값 없이 적용, CLAUDE.md 규칙 6 삭제 기록, 재적재 필요)과 보고서(변경 파일 / 요약 / 완료 기준 수치 / 마이그레이션 없음 / 되돌리는 방법 / 남은 이슈)를 쓰고 **멈춘다**.

## 운영·데이터 영향

- DB 스키마 변경 없음(Alembic revision 없음).
- 이미 적재된 PDF·DOCX·이미지 문서의 청크는 바뀌지 않는다. 반영하려면 문서를 재등록(재적재)해야 한다. 대상·순서는 보고서에서 사용자 결정으로 남긴다.
- 일반 문서 청크 본문에 `[위치: …]` 접두어가 들어가므로 임베딩·BM25 입력이 바뀐다. 재적재 후 Gold Set 비교가 필요하다.
- 되돌리기: 이 계획이 바꾼 파일만 이전 내용으로 되돌리고 기준선 JSON을 Task 0 시점으로 되돌린 뒤 재적재.
