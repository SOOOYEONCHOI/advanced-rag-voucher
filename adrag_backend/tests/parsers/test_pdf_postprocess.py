"""PDF 후처리 헤더 보존·본문 누락 수정 단위 테스트.

2026.12.14(sooyeon.choi) 추가 - docs/design/PDF_후처리_헤더보존_수정계획_v1.0.md Task 1~6.
실제 문서 원문은 쓰지 않고 합성 문자열만 쓴다(CLAUDE.md 규칙 3).
"""

from app.parsers.utils.converter import markdown_to_langchain
from app.parsers.utils.text_cleaner import format_table_with_line_breaks, rm_unnecessary_char
from app.parsers.chunkers.law import split_law_markdown
from app.parsers.metadata_extractor import normalize_header_path
from app.parsers.chunkers.manual import split_manual_markdown
from app.parsers.chunkers.general import split_general_markdown
from app.parsers.config import ChunkingConfig
from app.parsers.processor import _chunk_general
from app.parsers.loaders.docling_loader import DoclingApiLoader
from app.parsers.models import LCDocument
from app.parsers.utils.header_promoter import promote_headers, strip_docling_heading_marks


def _meta(pages):
    return [{"text": t, "metadata": {"page": i + 1, "page_count": len(pages), "file_type": "pdf"}}
            for i, t in enumerate(pages)]


# ── Task 1: 페이지별 처리 ────────────────────────────────────────────────────

def test_empty_pages_do_not_drop_following_lines():
    pages = ["가 문단 첫 줄\n\n가 문단 둘째 줄", "", "<!-- image -->", "나 페이지 첫 줄\n나 페이지 둘째 줄", "다 페이지 첫 줄"]
    docs = markdown_to_langchain(_meta(pages), source_path="x.pdf")
    text = {d.metadata["page"]: d.page_content for d in docs}
    assert "나 페이지 첫 줄" in text[4] and "나 페이지 둘째 줄" in text[4]
    assert "다 페이지 첫 줄" in text[5]
    assert "나 페이지 첫 줄" not in text[1] + text[2] + text[3]


def test_consecutive_empty_pages_keep_all_lines():
    pages = ["표지", "", "", "본문 첫 줄\n본문 둘째 줄\n본문 셋째 줄"]
    docs = markdown_to_langchain(_meta(pages), source_path="x.pdf")
    assert docs[3].page_content.splitlines() == ["본문 첫 줄", "본문 둘째 줄", "본문 셋째 줄"]


def test_page_count_and_order_kept():
    docs = markdown_to_langchain(_meta(["a1", "", "c1"]), source_path="x.pdf")
    assert [d.metadata["page"] for d in docs] == [1, 2, 3]


# ── Task 2: 문단 빈 줄 유지 ──────────────────────────────────────────────────

def test_paragraph_blank_line_is_kept():
    out = rm_unnecessary_char(format_table_with_line_breaks("첫 문단\n\n둘째 문단\n\n\n\n셋째 문단"))
    assert out == "첫 문단\n\n둘째 문단\n\n셋째 문단"


def test_br_in_plain_text_still_becomes_newline():
    assert format_table_with_line_breaks("가<br>나") == "가\n나"


# ── Task 3: 부칙 인식과 부칙 경로 ────────────────────────────────────────────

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


# ── Task 4: docling 헤더 보존과 정규화, 장·절 제목 유지 ──────────────────────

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


def test_section_title_in_law_header_path():
    chunks = _law_chunks(["제2장 안전보건관리체제 등\n제2절 안전보건관리규정 <개정 2020. 5. 26.>\n"
                          "제13조(안전보건관리규정의 작성) 법 제25조제3항에 따라 안전보건관리규정을 작성해야 하는 사업의 종류는 별표 2와 같다.\n"])
    assert normalize_header_path(chunks[0].metadata["header_path"]) == ["제2장 안전보건관리체제 등", "제2절 안전보건관리규정", "제13조"]


def test_law_chunk_has_no_docling_heading_marks():
    chunks = _law_chunks(["제1조(목적) 이 영은 법에서 위임된 사항과 그 시행에 필요한 사항을 규정한다.\n## 참고 제목\n본문 계속 문장이다."])
    assert "## 참고 제목" not in chunks[0].page_content and "참고 제목" in chunks[0].page_content


def test_manual_menu_path_heading_still_detected():
    docs = [LCDocument(page_content="## 공사 및 작업허가 > 위험성평가 > 위험성평가 등록\n\n1. 상세정보를 등록한다.", metadata={"page": 1})]
    assert split_manual_markdown(docs)[0].metadata["header_path"] == ["공사 및 작업허가", "위험성평가", "위험성평가 등록"]


# ── Task 5: 일반 문서 docling 헤더로 절 분할·header_path·위치 접두어 ─────────

GEN = ("표지 문구\n\n## Ⅰ. 법의 목적\n\n목적 본문이다.\n\n## 1. 제정 이유\n\n제정 이유 본문이다.\n\n"
       "## Ⅱ. 정의\n\n## 1. 개념\n\n## 산업재해\n\n산업재해 설명.\n\n## 중대산업재해\n\n중대산업재해 설명.")


def _gen(text, **kw):
    return split_general_markdown([LCDocument(page_content=text, metadata={"page": 1})], **kw)


def test_general_header_path_from_docling_headings():
    by = {c.page_content.split("\n\n", 1)[-1]: c.metadata["header_path"] for c in _gen(GEN)}
    assert by["## 1. 제정 이유\n\n제정 이유 본문이다."] == ["Ⅰ. 법의 목적", "1. 제정 이유"]
    # 2026.12.15 - 짧은 형제 절 "산업재해"·"중대산업재해"는 상위 경로로 합쳐진다
    assert by["## 산업재해\n\n산업재해 설명.\n\n## 중대산업재해\n\n중대산업재해 설명."] == ["Ⅱ. 정의", "1. 개념"]


def test_general_content_has_location_prefix():
    c = next(c for c in _gen(GEN) if "제정 이유 본문" in c.page_content)
    assert c.page_content.startswith("[목차: Ⅰ. 법의 목적 > 1. 제정 이유]\n\n")
    assert c.metadata["section_title"] == "1. 제정 이유"


def test_heading_only_section_makes_no_chunk():
    assert not any(c.page_content.rstrip().endswith("## Ⅱ. 정의") for c in _gen(GEN))


def test_general_without_headings_keeps_previous_behavior():
    cs = _gen("1. 첫째 항목\n본문 하나.\n\n2. 둘째 항목\n본문 둘.")
    assert all(c.metadata["header_path"] == [] for c in cs) and cs[0].metadata["section_title"] == "1. 첫째 항목"
    assert not cs[0].page_content.startswith("[목차:")


def test_general_offsets_point_to_raw_text():
    docs = [LCDocument(page_content=GEN, metadata={"page": 1})]
    c = next(c for c in split_general_markdown(docs) if "제정 이유 본문" in c.page_content)
    s, e = c.metadata["char_start_offset"], c.metadata["char_end_offset"]
    assert GEN[s:e] == "## 1. 제정 이유\n\n제정 이유 본문이다."


def test_processor_keeps_general_header_path():
    # processor._chunk_general이 header_path를 None으로 덮지 않는다
    out = _chunk_general([LCDocument(page_content=GEN, metadata={"page": 1, "header_path": "무시"})], ChunkingConfig())
    assert any(c.metadata["header_path"] for c in out)


# ── Task 6: 별표 경계 보완 ───────────────────────────────────────────────────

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


def test_dash_annex_header_promoted_without_dash():
    assert promote_headers("- ■ 산업안전보건법 시행령 [별표 6]") == "## ■ 산업안전보건법 시행령 [별표 6]"
    assert promote_headers("## 2. ■ 산업안전보건법 시행령 [별표 8]") == "## ■ 산업안전보건법 시행령 [별표 8]"


def test_appendix_heading_starts_new_top_level_path():
    text = ("## Ⅹ. 지원 및 보고\n\n## 3. 국회에 대한 보고\n\n보고 본문이다.\n\n"
            "## 시행령 제2조 별표1 직업성질병 참고자료\n\n## 2 납이나 그 화합물에 노출되어 발생한 중독\n\n"
            "## 증상 및 진단\n\n납 중독 증상 설명.")
    c = next(c for c in _gen(text) if "납 중독 증상" in c.page_content)
    assert c.metadata["header_path"] == ["시행령 제2조 별표1 직업성질병 참고자료", "2 납이나 그 화합물에 노출되어 발생한 중독", "증상 및 진단"]


def test_annex_title_heading_mid_page_recovered():
    pages = [
        "- [별표 26] 앞 별표 제목이다(제80조 관련)\n- [별표 27] 석면조사기관의 인력 기준(제90조 관련)",
        "## 앞 별표 제목이다(제80조 관련)\n앞 별표 본문 내용이 길게 이어진다.",
        "앞 별표 비고 문장이 이어진다.\n\n## 석면조사기관의 인력 기준(제90조 관련)\n| 인력 | 시설 |\n|---|---|\n| 1명 | 실험실 |",
    ]
    c = next(c for c in _law_chunks(pages) if normalize_header_path(c.metadata["header_path"])[0] == "별표 27")
    assert "실험실" in c.page_content


def test_heading_only_sibling_section_keeps_its_text():
    text = ("## Ⅰ. 시행령 전문\n\n### 제1조(목적) 이 영은 법에서 위임된 사항을 규정함을 목적으로 한다.\n"
            "### 제2조(정의) 이 영에서 사용하는 용어의 뜻은 다음과 같다.\n본문 계속.")
    assert any("이 영은 법에서 위임된 사항" in c.page_content for c in _gen(text))


def test_law_title_heading_starts_new_top_level_path():
    text = ("## 참고자료\n\n## 24 열사병\n\n열사병 설명.\n\n## 중대재해 처벌 등에 관한 법률\n\n"
            "### 제1조(목적) 이 법은 사업장에서 발생한 중대재해를 예방하는 것을 목적으로 한다.\n본문 계속.")
    c = next(c for c in _gen(text) if "중대재해를 예방" in c.page_content)
    assert c.metadata["header_path"][0] == "중대재해 처벌 등에 관한 법률"


# ── 최종 검토 반영 ───────────────────────────────────────────────────────────

def test_doc_title_ignores_location_prefix():
    from app.parsers.metadata_extractor import extract_doc_title
    cs = _gen("## 2026 설비 점검 지침\n\n## Ⅰ. 개요\n\n개요 본문 문장입니다.")
    assert extract_doc_title(cs[0].page_content, "general") == "2026 설비 점검 지침"


def test_body_line_starting_with_number_and_unit_word_is_not_heading():
    text = ("안전 점검 안내문입니다.\n3 관리감독자는 매일 작업 전 설비를 점검하고 기록을 남겨야 한다.\n"
            "점검 결과를 보고한다.\n2 장비 점검은 주 1회 실시한다.\n1 절차서를 비치한다.\n나머지 본문.")
    assert promote_headers(text) == text
    docs = markdown_to_langchain(_meta([text]), source_path="x.pdf")
    assert all(c.metadata["header_path"] == [] for c in split_general_markdown(docs))
    assert strip_docling_heading_marks("## 3 관리감독자 지정") == "3 관리감독자 지정"


def test_toc_heading_run_makes_no_title_only_chunks():
    text = "## 목차\n## Ⅰ. 개요\n## Ⅱ. 정의\n## Ⅲ. 절차\n\n절차 본문 문장이다."
    cs = _gen(text)
    # 짧은 형제 헤더는 다음 절 앞에 붙는다(제목만 있는 청크 없음, 텍스트 손실 없음)
    assert [c.metadata["header_path"] for c in cs] == [["Ⅲ. 절차"]]
    assert cs[0].page_content == "[목차: Ⅲ. 절차]\n\n" + text


def test_heading_depth_uses_fixed_rank_not_first_appearance():
    text = "## 1. 발간 목적\n\n머리말.\n\n## Ⅰ. 개요\n\n개요.\n\n## 1. 목적\n\n목적.\n\n## Ⅱ. 정의\n\n정의."
    by = {c.page_content.rsplit("\n\n", 1)[-1]: c.metadata["header_path"] for c in _gen(text)}
    assert by["머리말."] == ["1. 발간 목적"]
    assert by["목적."] == ["Ⅰ. 개요", "1. 목적"]
    assert by["정의."] == ["Ⅱ. 정의"]


# ── 짧은 절 합치기 ───────────────────────────────────────────────────────────

LONG_BODY = "비상 대피 경로와 집결지를 확인하고 대피 훈련을 정기적으로 실시한다. " * 19


def test_short_sibling_sections_are_merged_up_to_chunk_size():
    text = ("## Ⅲ. 안전수칙\n\n## 1. 보호구 착용\n\n보호구를 착용한다.\n\n## 2. 작업 전 점검\n\n설비를 점검한다.\n\n"
            "## 3. 정리정돈\n\n통로를 정리한다.\n\n## 4. 비상 대피\n\n" + LONG_BODY)
    cs = _gen(text)
    assert len(cs) == 2
    assert cs[0].metadata["header_path"] == ["Ⅲ. 안전수칙"]
    assert cs[0].metadata["section_title"] == "Ⅲ. 안전수칙"
    assert cs[0].page_content.startswith("[목차: Ⅲ. 안전수칙]\n\n## 1. 보호구 착용\n\n보호구를 착용한다.")
    assert "## 3. 정리정돈\n\n통로를 정리한다." in cs[0].page_content
    assert cs[1].metadata["header_path"] == ["Ⅲ. 안전수칙", "4. 비상 대피"]


def test_sections_under_different_parents_are_not_merged():
    text = "## Ⅰ. 개요\n\n## 1. 목적\n\n목적 본문.\n\n## Ⅱ. 정의\n\n## 1. 용어\n\n용어 본문."
    assert [c.metadata["header_path"] for c in _gen(text)] == [["Ⅰ. 개요", "1. 목적"], ["Ⅱ. 정의", "1. 용어"]]


def test_top_level_sections_are_not_merged():
    text = "## Ⅰ. 개요\n\n개요 본문.\n\n## Ⅱ. 정의\n\n정의 본문."
    assert [c.metadata["header_path"] for c in _gen(text)] == [["Ⅰ. 개요"], ["Ⅱ. 정의"]]


def test_heading_only_question_is_merged_with_its_answer():
    q1 = "상시 근로자 수가 5명 미만인 사업장도 이 법이 적용되는지 궁금합니다"
    q2 = "건설업의 경우 법 적용이 유예되는 기간이 언제까지인지 궁금합니다"
    text = f"## {q1}\n\n## A\n\n적용되지 않는다는 답변 본문.\n\n## {q2}\n\n## A\n\n유예 기간 답변 본문."
    cs = _gen(text)
    assert [c.metadata["header_path"] for c in cs] == [[q1], [q2]]
    assert cs[0].page_content == f"[목차: {q1}]\n\n## {q1}\n\n## A\n\n적용되지 않는다는 답변 본문."


def test_long_answer_chunks_all_carry_question_path():
    q = "상시 근로자 수가 5명 미만인 사업장도 이 법이 적용되는지 궁금합니다"
    cs = _gen(f"## {q}\n\n## A\n\n" + LONG_BODY + LONG_BODY)
    assert len(cs) >= 2 and all(c.metadata["header_path"] == [q] for c in cs)
    assert f"## {q}" in cs[0].page_content


def test_heading_only_section_before_titled_section_uses_that_section_path():
    q = "상시 근로자 수가 50명이 넘어도 법인이 아니라면 적용되지 않는지 궁금합니다"
    cs = _gen(f"## {q}\n\n## 안전 및 보건 확보의무\n\n확보의무 본문 문장이다.")
    assert [c.metadata["header_path"] for c in cs] == [["안전 및 보건 확보의무"]]
    assert f"## {q}" in cs[0].page_content


def test_heading_only_article_run_is_not_merged_beyond_chunk_size():
    arts = "".join(f"### 제{i}조(조문 {i}) " + "이 조문은 법에서 위임된 사항과 그 시행에 필요한 사항을 규정한다. " * 3 + "\n"
                   for i in range(1, 21))
    cs = _gen("## Ⅰ. 시행령 전문\n\n" + arts)
    bodies = [c.page_content.split("\n\n", 1)[-1] for c in cs]
    assert len(cs) >= 4 and all(len(b) <= 800 for b in bodies)
    # 조문 묶음이 chunk_size 안에서 끝나 겹침으로 중복되는 조문 헤더가 없다
    assert sum(b.count("### 제") for b in bodies) == 20


def test_merged_chunk_offsets_point_to_raw_text():
    text = "## Ⅲ. 안전수칙\n\n## 1. 보호구 착용\n\n보호구를 착용한다.\n\n## 2. 작업 전 점검\n\n설비를 점검한다."
    c = _gen(text)[0]
    assert text[c.metadata["char_start_offset"]:c.metadata["char_end_offset"]] == \
        "## 1. 보호구 착용\n\n보호구를 착용한다.\n\n## 2. 작업 전 점검\n\n설비를 점검한다."


# ── 개정 표기 꺾쇠 보존 ──────────────────────────────────────────────────────

def test_revision_brackets_are_kept():
    assert rm_unnecessary_char("제1장 총칙 &lt;개정 2020. 9. 8., 2022. 8. 16.&gt;") == "제1장 총칙 <개정 2020. 9. 8., 2022. 8. 16.>"
    for mark in ("<신설 2021. 1. 5.>", "<삭제 2019. 12. 24.>", "<전문개정 2019. 12. 24.>", "[전문개정 2019. 12. 24.]"):
        assert rm_unnecessary_char("제5조 " + mark) == "제5조 " + mark


def test_supplement_promulgation_brackets_are_kept():
    assert rm_unnecessary_char("부칙 &lt;제30256호, 2019. 12. 24.&gt;") == "부칙 <제30256호, 2019. 12. 24.>"


def test_revision_brackets_survive_both_cleaning_passes():
    page = "제1장 총칙 &lt;개정 2020. 9. 8.&gt;\n제1조(목적) 이 영은 목적으로 한다. &lt;개정 2022. 8. 16.&gt;"
    once = rm_unnecessary_char(page)                                   # 로더
    twice = rm_unnecessary_char(format_table_with_line_breaks(once))   # 변환기
    assert twice == "제1장 총칙 <개정 2020. 9. 8.>\n제1조(목적) 이 영은 목적으로 한다. <개정 2022. 8. 16.>"


def test_revision_in_table_cell_is_kept():
    out = format_table_with_line_breaks("| 1 | 과태료 기준 <개정 2020. 9. 8.> |")
    assert out == "| 1 | 과태료 기준 <개정 2020. 9. 8.> |"


def test_other_html_tags_are_still_removed():
    assert rm_unnecessary_char("<span>본문</span> 내용<sup>1</sup>") == "본문 내용1"
    assert format_table_with_line_breaks("| <b>굵게</b> | 가<br>나 |") == "| 굵게 | 가<br>나 |"


def test_law_chunks_keep_revision_brackets_and_paths():
    pages = ["제1장 총칙 <개정 2020. 9. 8.>\n"
             "제1조(목적) 이 영은 법에서 위임된 사항과 그 시행에 필요한 사항을 규정함을 목적으로 한다. <개정 2022. 8. 16.>\n"
             "부칙 <제30256호, 2019. 12. 24.>\n"
             "제1조(시행일) 이 영은 2020년 1월 16일부터 시행한다. 다만 일부 규정은 2021년 1월 1일부터 시행한다.\n"]
    chunks = _law_chunks(pages)
    paths = [normalize_header_path(c.metadata["header_path"]) for c in chunks]
    assert ["제1장 총칙", "제1조"] in paths and ["부칙(제30256호)", "제1조"] in paths
    assert "<개정 2022. 8. 16.>" in "\n".join(c.page_content for c in chunks)
    # 블록 헤더(장·부칙 줄)는 경로로 남고, 변환 결과에는 꺾쇠가 그대로 있다
    docs = markdown_to_langchain(_meta(pages), source_path="x.pdf")
    assert "# 부칙 <제30256호, 2019. 12. 24.>" in docs[0].page_content
    # 조문 없는 부칙은 본문 청크에 부칙 줄이 꺾쇠째 남는다
    c = next(c for c in _law_chunks(LAW_PAGES) if normalize_header_path(c.metadata["header_path"]) == ["부칙(제30509호)"])
    assert "부칙 <제30509호,2020. 3. 3.>" in c.page_content
