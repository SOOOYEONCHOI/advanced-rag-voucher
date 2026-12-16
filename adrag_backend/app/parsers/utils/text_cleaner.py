"""
텍스트 정제 유틸리티
레퍼런스: reference_code/Chatbot_Backend_v1/app/services/pdf_chunking/utils/text_cleaner.py
"""

import html
import re


# 2026.12.16(sooyeon.choi) 추가 - 법령 개정 표기(<개정 …>, <신설 …>, <삭제 …>, <전문개정 …>)와
# 부칙 공포번호(<제30256호, 2019. 12. 24.>)는 HTML 태그로 보지 않고 꺾쇠까지 그대로 둔다.
# (기존 [개정신설삭제전부개정]은 글자 하나를 뜻하는 문자 클래스였고, 되돌릴 때 꺾쇠를 잘라냈다)
_REVISION_MARK = re.compile(r'<\s*(?:전부개정|전문개정|일부개정|개정|신설|삭제|제\s*\d+\s*호)[^<>\n]*>')
_TAG_EXCEPT_BR = re.compile(r'<(?!br\s*/?>)[^>]+>', re.IGNORECASE)
_ANY_TAG = re.compile(r'<[^>]+>')


def _remove_tags_keep_revisions(text: str, tag_pattern: re.Pattern) -> str:
    """법령 개정 표기를 자리표시자로 빼 두고 태그를 지운 뒤 원문 그대로 되돌린다."""
    kept: list = []

    def keep(match):
        kept.append(match.group(0))
        return f"\x00REV{len(kept) - 1}\x00"

    t = tag_pattern.sub("", _REVISION_MARK.sub(keep, text))
    return re.sub(r"\x00REV(\d+)\x00", lambda m: kept[int(m.group(1))], t)


def rm_unnecessary_char(text: str) -> str:
    """불필요 공백/개행 정리 + 특수문자 정규화 (헤더 패턴 보존)"""
    t = text

    # 2026.05.22(sooyeon.choi) 추가 - HTML 엔티티 디코딩
    # Docling이 마크다운 변환 시 &lt; &gt; &amp; 등을 그대로 남기는 경우 처리.
    # 디코딩 후 기존 법령 개정 패턴(<개정...>) 보존 로직이 정상 동작한다.
    t = html.unescape(t)

    # HTML 태그 제거 (<br> 제외). 2026.12.16(sooyeon.choi) 수정 - 법령 개정 표기는 꺾쇠까지 보존
    t = _remove_tags_keep_revisions(t, _TAG_EXCEPT_BR)

    # NBSP, Zero-width 문자 제거
    t = t.replace("\u00a0", " ")
    t = t.replace("\u200b", "")

    # 라인별 처리 (헤더 패턴 보존)
    lines = t.splitlines()
    cleaned_lines = []
    for line in lines:
        if re.match(r"^\s*제?\s*\d+\s*(편|장|절|관|조)", line):
            cleaned_lines.append(line.strip())
        else:
            cleaned_line = re.sub(r"[ \t]+", " ", line)
            cleaned_lines.append(cleaned_line.strip())

    t = "\n".join(cleaned_lines)
    t = re.sub(r"\n{3,}", "\n\n", t)
    t = re.sub(r"(?m)^\s*[-•·]\s+(?=제?\s*\d+\s*(?:편|장|절|관)|제\s*\d+\s*조)", "", t)
    return t.strip()


def remove_table_header_rule(markdown: str) -> str:
    """Markdown 표의 헤더 구분선(| --- |) 라인 제거"""
    header_rule = re.compile(r"(?m)^\s*\|(?:\s*:?-+:?\s*\|)+\s*$")
    return header_rule.sub('', markdown)


_TABLE_SEPARATOR_ROW_RE = re.compile(r"^\|(?:\s*:?-{3,}:?\s*\|)+\s*$")
_TABLE_SEPARATOR_CELL_RE = re.compile(r"^\s*(:?)-{3,}(:?)\s*$")


def normalize_markdown_table_separators(markdown: str) -> str:
    """Markdown table separator row의 긴 dash 구간을 최소 표현으로 축약한다."""
    if not markdown:
        return ""

    normalized_lines = []
    in_fenced_code_block = False

    for line in markdown.splitlines():
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fenced_code_block = not in_fenced_code_block
            normalized_lines.append(line)
            continue

        if in_fenced_code_block or not _TABLE_SEPARATOR_ROW_RE.match(stripped):
            normalized_lines.append(line)
            continue

        cells = stripped.split("|")[1:-1]
        compact_cells = []
        valid_separator_row = True

        for cell in cells:
            match = _TABLE_SEPARATOR_CELL_RE.match(cell)
            if not match:
                valid_separator_row = False
                break

            left_align, right_align = match.groups()
            compact_cells.append(f"{left_align}---{right_align}")

        if valid_separator_row:
            normalized_lines.append("|" + "|".join(compact_cells) + "|")
        else:
            normalized_lines.append(line)

    return "\n".join(normalized_lines)


def preserve_line_breaks_in_text(text: str) -> str:
    """텍스트 내의 <br> 태그를 개행으로 변환"""
    if not text:
        return ""

    t = text.replace('<br>', '\n').replace('<br/>', '\n').replace('<br />', '\n')
    t = t.replace('<BR>', '\n').replace('<BR/>', '\n').replace('<BR />', '\n')

    # 2026.12.16(sooyeon.choi) 수정 - 법령 개정 표기는 꺾쇠까지 보존하고 나머지 태그만 제거
    return _remove_tags_keep_revisions(t, _ANY_TAG)


# 볼드 처리된 법령 구조 마커 정규식 (** 제N조(제목) ** 형태)
_BOLD_LAW_MARKER = re.compile(
    r'\*\*(제\s*\d+\s*(?:편|장|절|관|조(?:의\s*\d+)?)(?:\s*[^*\n]{0,60})?)\*\*'
)


def strip_bold_law_markers(text: str) -> str:
    """
    볼드(**) 처리된 법령 구조 마커를 일반 텍스트로 변환.
    Docling이 DOCX Word 스타일을 **제1조(목적)** 형태의 볼드로 출력할 때,
    promote_headers()가 올바르게 작동하도록 ** 제거.

    예: **제1장 총칙** → 제1장 총칙
        **제1조(목적)** → 제1조(목적)
    """
    return _BOLD_LAW_MARKER.sub(r'\1', text)


def format_table_with_line_breaks(text: str) -> str:
    """표 내부 텍스트 처리 (표 라인은 <br> 유지, 일반 텍스트는 개행 변환)"""
    if not text:
        return ""

    lines = text.splitlines()
    result_lines = []

    for line in lines:
        stripped = line.strip()
        is_table_line = bool(re.match(r'^\s*\|', stripped))

        if is_table_line:
            # 2026.12.16(sooyeon.choi) 수정 - 표 칸 안의 법령 개정 표기도 보존
            processed_line = _remove_tags_keep_revisions(line, _TAG_EXCEPT_BR)
            processed_line = re.sub(r' {2,}', ' ', processed_line)
            result_lines.append(processed_line)
        else:
            result_lines.append(preserve_line_breaks_in_text(line))

    result = "\n".join(result_lines)
    # 2026.12.14(sooyeon.choi) 수정 - 문단 경계 빈 줄(\n\n)을 \n으로 줄이던 치환 삭제. 3줄 이상 빈 줄만 축약
    result = re.sub(r'\n{3,}', '\n\n', result)
    return result
