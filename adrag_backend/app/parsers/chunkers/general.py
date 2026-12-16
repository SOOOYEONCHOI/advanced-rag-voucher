"""
일반 문서 청킹 (RecursiveCharacterTextSplitter)
레퍼런스: reference_code/Chatbot_Backend_v1/app/services/pdf_chunking/document/chunker.py
"""

import re
from bisect import bisect_right
from typing import List, Tuple

from langchain_text_splitters import RecursiveCharacterTextSplitter

from ..models import LCDocument
from ..config import DEFAULT_CONFIG

from app.utils.log.log import LoggingLogger

# 로거 초기화
# 2026.07.16(sooyeon.choi) 수정 - 모듈별 named logger 적용
logger = LoggingLogger().getLogger(__name__)

# ── 타입 별칭 ───────────────────────────────────────────────────────────────
SectionIndex = List[Tuple[int, str]]

# ── 헤더 인식 패턴 (모듈 수준 상수) ─────────────────────────────────────────
# 마크다운 헤더 패턴 (# ~ ###)
_MD_HEADER_RE = re.compile(r"^(#{1,3})\s+(.+)", re.MULTILINE)
# 번호 제목 패턴: 라인 전체를 직접 매칭 (Ⅰ., 1., 가., (1) 등 + 본문 최대 75자)
_NUMBERED_TITLE_LINE_RE = re.compile(
    r"^(?:[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+\."
    r"|\d{1,2}\.\s"
    r"|[가나다라마바사아자차카타파하]\.\s"
    r"|\(\d+\)\s)"
    r".{0,75}$",
    re.MULTILINE,
)
# 볼드 텍스트 제목 패턴 (**제목**)
_BOLD_TITLE_RE = re.compile(r"^\*\*(.+?)\*\*\s*$", re.MULTILINE)
# 밑줄 헤더 패턴 (제목\n=== 또는 제목\n---)
_UNDERLINE_HEADER_RE = re.compile(r"^(.+)\n([=\-]{3,})\s*$", re.MULTILINE)


def build_section_index(full_text: str) -> SectionIndex:
    """전체 텍스트에서 섹션 헤더 위치 인덱스를 구성한다.

    마크다운 헤더, 번호 제목, 볼드 제목, 밑줄 헤더 패턴을 스캔하여
    (char_offset, section_title) 쌍의 정렬된 리스트를 반환한다.
    동일 위치에 여러 패턴이 매칭되면 마크다운 헤더를 우선 채택한다.

    Returns:
        문자 오프셋 기준 오름차순 정렬된 (offset, title) 리스트.
        헤더가 없으면 빈 리스트.
    """
    if not full_text:
        return []

    # offset → title 매핑 (중복 위치 처리용)
    entries: dict[int, str] = {}

    # 1) 마크다운 헤더 (최우선)
    for m in _MD_HEADER_RE.finditer(full_text):
        entries[m.start()] = m.group(2).strip()

    # 2) 밑줄 헤더 (제목\n=== 또는 제목\n---)
    for m in _UNDERLINE_HEADER_RE.finditer(full_text):
        offset = m.start()
        if offset not in entries:
            entries[offset] = m.group(1).strip()

    # 3) 볼드 제목 (**제목**)
    for m in _BOLD_TITLE_RE.finditer(full_text):
        offset = m.start()
        if offset not in entries:
            title = m.group(1).strip()
            if len(title) <= 80:
                entries[offset] = title

    # 4) 번호 제목: 라인 전체 매칭 정규식으로 직접 탐색 (줄 순회 + 2차 검증 불필요)
    for m in _NUMBERED_TITLE_LINE_RE.finditer(full_text):
        offset = m.start()
        if offset not in entries:
            title = m.group().strip()
            if len(title) <= 80:
                entries[offset] = title

    return sorted(entries.items(), key=lambda x: x[0])


# ── 2026.12.14(sooyeon.choi) 추가 - docling 헤더 기반 절 분할 ────────────────
# 헤더 줄(# 개수는 수준 판단에 쓰지 않는다)
_HEADING_LINE_RE = re.compile(r"^#{1,6}\s+(.+?)\s*$", re.MULTILINE)
# 번호 종류와 고정 순위(작을수록 상위). 2026.12.14(sooyeon.choi) 수정 - 문서에서 처음 나온 순서가 아니라 고정 순위로
# 깊이를 정한다(머리말의 "1."이 Ⅰ장보다 먼저 나와도 경로가 뒤집히지 않음)
_HEADING_KINDS = [
    (0, re.compile(r"^[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+\.")),          # Ⅰ.
    (1, re.compile(r"^제\s*\d+\s*장")),                 # 제1장
    (2, re.compile(r"^제\s*\d+\s*절")),                 # 제1절
    (3, re.compile(r"^제\s*\d+\s*조")),                 # 제1조
    (4, re.compile(r"^\d{1,2}\s+(?!\.)")),              # 1 제목
    (5, re.compile(r"^\d{1,2}\.")),                     # 1.
    (6, re.compile(r"^[가나다라마바사아자차카타파하]\.")),  # 가.
    (7, re.compile(r"^\(\d+\)")),                       # (1)
]
# 번호 없는 헤더(잎)의 순위
_LEAF_RANK = 99
# 본문 없이 형제 헤더가 이어질 때 이 길이 미만이면 목차·빈 제목으로 보고 청크로 남기지 않는다
_SHORT_HEADING_LEN = 30


# 번호 없는 부록·법령 전문 제목. 앞 절 아래 잎이 아니라 새 최상위 경로로 시작한다
_APPENDIX_HEADING_RE = re.compile(r"^(?:부록|별첨)|참고\s*자료$|(?:법률|시행령|시행규칙)$")


def _heading_rank(title: str):
    return next((rank for rank, pat in _HEADING_KINDS if pat.match(title)), None)


def heading_sections(full_text: str) -> List[Tuple[int, int, List[str]]]:
    """docling 헤더로 절을 나눈다. (절 시작 offset, 절 끝 offset, header_path) 목록.

    - 번호 있는 헤더: 같거나 낮은 순위의 경로를 떼고 붙인다.
    - 번호 없는 헤더: 현재 경로 끝의 잎으로 붙고, 다음 번호 없는 헤더가 그 잎을 교체한다.
    - 본문 없이 헤더만 있는 절은 다음 헤더가 하위이거나 제목이 짧으면 넣지 않는다.
    - 첫 헤더 앞 텍스트는 경로 [] 절이다. 헤더가 없으면 빈 목록.
    """
    matches = list(_HEADING_LINE_RE.finditer(full_text))
    if not matches:
        return []

    stack: List[Tuple[int, str]] = []  # (순위, 제목)
    sections: List[Tuple[int, int, List[str]]] = []

    if full_text[:matches[0].start()].strip():
        sections.append((0, matches[0].start(), []))

    paths: List[List[str]] = []
    for m in matches:
        title = m.group(1).strip()
        rank = _heading_rank(title)
        if rank is not None:
            stack = [s for s in stack if s[0] < rank]
            stack.append((rank, title))
        elif _APPENDIX_HEADING_RE.search(title):
            stack = [(0, title)]
        else:
            stack = [s for s in stack if s[0] != _LEAF_RANK]
            stack.append((_LEAF_RANK, title))
        paths.append([s[1] for s in stack])

    pending_start = None  # 다음 절 앞에 붙일 짧은 헤더 줄의 시작 offset
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(full_text)
        is_parent_of_next = i + 1 < len(matches) and paths[i + 1][:len(paths[i])] == paths[i]
        is_short = len(m.group(1).strip()) < _SHORT_HEADING_LEN
        if full_text[m.end():end].strip() or not (is_parent_of_next or is_short):
            # 본문이 있거나, 본문을 품은 긴 헤더 줄("제1조(목적) 이 영은…" 등)
            sections.append((m.start() if pending_start is None else pending_start, end, paths[i]))
            pending_start = None
        elif not is_parent_of_next and pending_start is None:
            # 2026.12.14(sooyeon.choi) 추가 - 본문 없는 짧은 형제 헤더(목차·문서 제목)는 제목만 있는 청크를 만들지 않고 다음 절 앞에 붙인다
            pending_start = m.start()
        # 본문 없는 상위 헤더는 건너뛴다(제목이 다음 절 경로에 남음)

    if pending_start is not None:
        # 문서 끝까지 본문이 없으면 앞 절 끝에 붙인다
        if sections:
            sections[-1] = (sections[-1][0], len(full_text), sections[-1][2])
        else:
            sections.append((pending_start, len(full_text), paths[-1]))

    return sections


# 2026.12.15(sooyeon.choi) 추가 - 짧은 절 합치기
# 이 길이 미만인 제목("A", "답변")은 표지로 보고 경로에 쓰지 않는다
_LABEL_HEADING_LEN = 5


def merge_short_sections(
    full_text: str, sections: List[Tuple[int, int, List[str]]], max_len: int
) -> List[Tuple[int, int, List[str]]]:
    """짧은 절을 합친 길이가 max_len 이하일 때까지 한 절로 묶는다.

    - 같은 상위 절 아래: 첫 절의 상위 경로(path[:-1]) 안에 있는 절만 붙인다(상위 절·최상위 절 경계는 넘지 않음).
      경로는 묶인 절 경로들의 공통 앞부분이고, 각 절 제목은 본문의 헤더 줄로 남는다.
    - 헤더 줄만 있는 절(FAQ 질문 "## 질문…" 뒤 "## A" 답변 등): 길이·상위 관계와 관계없이 바로 다음 절과 묶는다.
      다음 절 제목이 "A"·"답변" 같은 짧은 표지면 경로는 헤더 절(질문)의 경로, 아니면 다음 절의 경로다.
      묶은 절이 max_len을 넘으면 뒤에서 나눠지고, 나뉜 청크마다 같은 경로가 붙는다.
    """
    merged: List[Tuple[int, int, List[str]]] = []
    group: List[Tuple[int, int, List[str]]] = []
    heading_led = False  # 헤더 줄만 있는 절로 시작한 묶음

    def heading_only(sec) -> bool:
        lines = [l for l in full_text[sec[0]:sec[1]].splitlines() if l.strip()]
        return bool(lines) and all(_HEADING_LINE_RE.match(l) for l in lines)

    def flush():
        if not group:
            return
        common = group[0][2]
        for _, _, p in group[1:]:
            n = 0
            while n < min(len(common), len(p)) and common[n] == p[n]:
                n += 1
            common = common[:n]
        if not common:
            last = group[-1][2]
            is_label = not last or len(last[-1]) < _LABEL_HEADING_LEN
            common = group[0][2] if is_label else last
        merged.append((group[0][0], group[-1][1], list(common)))
        group.clear()

    for sec in sections:
        start, end, path = sec
        if group:
            fits = end - group[0][0] <= max_len
            if heading_led:
                # 헤더 절 하나는 길이와 관계없이 다음 절에 붙이고, 그 뒤로는 max_len 안에서만 잇는다
                if fits or len(group) == 1:
                    group.append(sec)
                    if not heading_only(sec) or not fits:  # 본문이 붙거나 길이를 넘으면 묶음을 닫는다
                        flush()
                    continue
            else:
                parent = group[0][2][:-1]
                if fits and path[:len(parent)] == parent and len(path) > len(parent):
                    group.append(sec)
                    continue
            flush()
        if heading_only(sec):
            group.append(sec)
            heading_led = True
        elif end - start <= max_len and len(path) >= 2:
            group.append(sec)  # 상위 절이 있는 짧은 절만 형제 묶음을 시작한다
            heading_led = False
        else:
            merged.append(sec)
    flush()
    return merged


# ── 내부 헬퍼 ───────────────────────────────────────────────────────────────

def _find_chunk_position(full_text: str, chunk_text: str, search_start: int) -> int:
    """청크 텍스트의 전체 텍스트 내 시작 위치를 3단계 폴백으로 탐색한다.

    Returns:
        찾은 위치(0-based). 모든 폴백에서 실패하면 -1.
    """
    pos = full_text.find(chunk_text, search_start)
    if pos != -1:
        return pos
    pos = full_text.find(chunk_text[:min(100, len(chunk_text))], search_start)
    if pos != -1:
        return pos
    if len(chunk_text) > 50:
        return full_text.find(chunk_text[:50])
    return full_text.find(chunk_text)


def _resolve_page_info(
    chunk_start: int,
    chunk_end: int,
    chunk_pos: int,
    page_boundaries: list,
) -> tuple:
    """청크 위치에 해당하는 (start_page_info, end_page_info)를 반환한다.

    4단계 폴백:
        1) chunk_start가 속한 페이지
        2) chunk 중간 지점이 속한 페이지
        3) chunk_pos가 속한 페이지
        4) 첫 번째 페이지

    Returns:
        (start_page_info, end_page_info) — 둘 다 None일 수 없음 (page_boundaries 비어있지 않으면).
    """
    start_page_info = None
    end_page_info = None

    for page_info in page_boundaries:
        if page_info["start"] <= chunk_start < page_info["end"]:
            start_page_info = page_info
            break
    for page_info in page_boundaries:
        if page_info["start"] <= chunk_end <= page_info["end"]:
            end_page_info = page_info
            break

    if not start_page_info:
        chunk_mid = chunk_pos + (chunk_end - chunk_start) // 2 if chunk_pos != -1 else 0
        for page_info in page_boundaries:
            if page_info["start"] <= chunk_mid < page_info["end"]:
                start_page_info = page_info
                break

    if not start_page_info and chunk_pos != -1:
        for page_info in page_boundaries:
            if page_info["start"] <= chunk_pos < page_info["end"]:
                start_page_info = page_info
                break

    if not start_page_info and page_boundaries:
        start_page_info = page_boundaries[0]
    if not end_page_info:
        end_page_info = start_page_info

    return start_page_info, end_page_info


def split_general_markdown(
    docs: List[LCDocument],
    chunk_size: int = DEFAULT_CONFIG.general_chunk_size,
    chunk_overlap: int = DEFAULT_CONFIG.general_chunk_overlap,
    include_header_path: bool = DEFAULT_CONFIG.include_header_path_in_content,
    header_path_format: str = DEFAULT_CONFIG.header_path_format,
) -> List[LCDocument]:
    """
    일반 문서를 RecursiveCharacterTextSplitter로 청킹.
    페이지 경계를 넘어서는 문맥 보존을 위해 전체 텍스트를 합쳐서 처리.
    """
    if not docs:
        return []

    full_text_parts: List[str] = []
    page_boundaries = []
    current_pos = 0

    for doc in docs:
        page_content = doc.page_content
        page_num = (doc.metadata or {}).get("page")
        header_path = (doc.metadata or {}).get("header_path")

        if full_text_parts:
            full_text_parts.append("\n\n")
            current_pos += 2

        start_pos = current_pos
        full_text_parts.append(page_content)
        end_pos = current_pos + len(page_content)

        page_boundaries.append({
            "start": start_pos,
            "end": end_pos,
            "page": page_num,
            "metadata": doc.metadata.copy() if doc.metadata else {},
            "header_path": header_path,
        })
        current_pos = end_pos

    full_text = "".join(full_text_parts)

    # ── SectionIndex 구성 + offsets 캐싱 (루프 외부에서 한 번만) ──
    section_index = build_section_index(full_text)
    sec_offsets = [entry[0] for entry in section_index]

    rc = RecursiveCharacterTextSplitter(chunk_size=chunk_size, chunk_overlap=chunk_overlap)

    # 2026.12.14(sooyeon.choi) 수정 - docling 헤더가 있으면 절마다 따로 분할(겹침은 절 안에서만)하고 절 경로를 붙인다.
    # 헤더가 없으면 전체 텍스트를 한 번에 분할하던 기존 방식 그대로(header_path [])
    # 2026.12.15(sooyeon.choi) 수정 - 같은 상위 절 아래 짧은 절은 chunk_size까지 합친다
    sections = merge_short_sections(full_text, heading_sections(full_text), chunk_size)
    if sections:
        text_chunks = [
            (chunk_text, path, start)
            for start, end, path in sections
            for chunk_text in rc.split_text(full_text[start:end])
        ]
    else:
        text_chunks = [(chunk_text, [], 0) for chunk_text in rc.split_text(full_text)]

    out: List[LCDocument] = []
    search_start = 0

    for chunk_text, path, section_start in text_chunks:
        search_start = max(search_start, section_start)
        chunk_pos = _find_chunk_position(full_text, chunk_text, search_start)
        chunk_start = chunk_pos if chunk_pos != -1 else 0
        chunk_end = chunk_pos + len(chunk_text)

        start_page_info, end_page_info = _resolve_page_info(
            chunk_start, chunk_end, chunk_pos, page_boundaries
        )

        if start_page_info:
            metadata = start_page_info["metadata"].copy()
            page_start = start_page_info["page"]
            page_end = end_page_info["page"] if end_page_info else page_start
            metadata["page"] = page_start
            metadata["page_start"] = page_start
            metadata["page_end"] = page_end
            metadata["pages_display"] = (
                str(page_start) if page_start == page_end else f"{page_start}–{page_end}"
            )
        else:
            metadata = docs[0].metadata.copy() if docs else {}
            default_page = metadata.get("page", 1)
            metadata["page"] = default_page
            metadata["page_start"] = default_page
            metadata["page_end"] = default_page
            metadata["pages_display"] = str(default_page)

        # 2026.12.14(sooyeon.choi) 수정 - header_path는 docling 헤더 절 경로(페이지의 법령 경로를 쓰지 않음), section_title은 경로 끝
        metadata["header_path"] = list(path)
        if path:
            metadata["section_title"] = path[-1]
        else:
            # section_title: 캐싱된 sec_offsets로 bisect (리스트 재생성 없음)
            idx = bisect_right(sec_offsets, chunk_start)
            if idx > 0:
                metadata["section_title"] = section_index[idx - 1][1]

        if chunk_pos != -1:
            metadata["char_start_offset"] = chunk_start
            metadata["char_end_offset"] = chunk_end

        # 2026.12.14(sooyeon.choi) 추가 - 본문 앞에 위치 접두어(기존 설정 include_header_path_in_content·header_path_format 연결)
        content = chunk_text
        if include_header_path and path:
            content = header_path_format.format(path=" > ".join(path)) + "\n\n" + chunk_text

        out.append(LCDocument(page_content=content, metadata=metadata))

        if chunk_pos != -1:
            search_start = chunk_pos + len(chunk_text) - chunk_overlap

    return out
