"""
마크다운 → LCDocument 변환
레퍼런스: reference_code/Chatbot_Backend_v1/app/services/pdf_chunking/document/converter.py
"""

from typing import List, Dict, Any, Optional

from ..models import LCDocument
from .text_cleaner import rm_unnecessary_char, format_table_with_line_breaks, remove_table_header_rule, strip_bold_law_markers
from .header_promoter import promote_headers, PROMOTED_PATTERNS

_CHAPTER_PATTERN = PROMOTED_PATTERNS["chapter"]
_SECTION_PATTERN = PROMOTED_PATTERNS["section"]
_ARTICLE_PATTERN = PROMOTED_PATTERNS["article"]


def _parse_header_matches(lines: List[str]):
    chapter = section = article = None
    for line in lines:
        if m := _CHAPTER_PATTERN.match(line):
            chapter = f"제{m.group(1)}장"
            section = article = None
        if m := _SECTION_PATTERN.match(line):
            section = f"제{m.group(1)}절"
            article = None
        if m := _ARTICLE_PATTERN.match(line):
            article = f"제{m.group(1)}조"
    return chapter, section, article


def _build_path_from_parts(chapter, section, article) -> Optional[str]:
    if article:
        if chapter and section:
            return f"{chapter} > {section} > {article}"
        if chapter:
            return f"{chapter} > {article}"
        if section:
            return f"{section} > {article}"
        return article
    if section:
        return f"{chapter} > {section}" if chapter else section
    return chapter


def extract_header_path_from_text(text: str, current_header_path: Optional[str] = None) -> Optional[str]:
    lines = text.splitlines()
    path = _build_path_from_parts(*_parse_header_matches(lines))
    return path if path is not None else current_header_path


# 2026.12.14(sooyeon.choi) 추가 - 페이지 한 장의 정제·헤더 승격
def _preprocess_page(text: str) -> str:
    cleaned = rm_unnecessary_char(format_table_with_line_breaks(text or ""))
    # Docling이 DOCX를 **제1조(목적)** 볼드 형식으로 출력하는 경우 제거 후 promote_headers 적용
    return promote_headers(strip_bold_law_markers(cleaned))


def markdown_to_langchain(
    markdown_meta: List[Dict[str, Any]],
    *,
    flatten_tables: bool = False,
    source_path: Optional[str] = None,
    extract_header_path: bool = True,
) -> List[LCDocument]:
    """
    페이지별 마크다운 메타데이터를 LCDocument 리스트로 변환.

    Args:
        markdown_meta: 로더가 반환한 List[{"text": str, "metadata": dict}]
        flatten_tables: 표 헤더 구분선 제거 여부
        source_path: 원본 파일 경로 (메타데이터용)
        extract_header_path: 법령 헤더 경로 추출 여부
    """
    docs: List[LCDocument] = []
    current_header_path = None

    # 2026.12.14(sooyeon.choi) 수정 - 전체 결합 후 페이지 줄 범위로 다시 자르던 방식 제거(빈 페이지마다 줄 범위가 어긋나 본문 줄이 사라짐). 페이지마다 따로 정제·승격한다
    for item in markdown_meta:
        md = item.get("metadata", {}) or {}
        page_promoted_text = _preprocess_page(item.get("text", ""))

        if flatten_tables:
            page_promoted_text = remove_table_header_rule(page_promoted_text)

        header_path = None
        if extract_header_path:
            header_path = extract_header_path_from_text(page_promoted_text, current_header_path)
            if header_path:
                current_header_path = header_path

        meta = {
            "source": md.get("file_path") or source_path,
            "total_pages": md.get("page_count"),
            "page": md.get("page"),
            "page_label": md.get("page"),
            "header_path": header_path,
            # 원본 메타에 있는 추가 필드 보존 (파일 형식별 확장)
            "file_type": md.get("file_type"),
        }
        docs.append(LCDocument(page_content=page_promoted_text, metadata=meta))

    return docs