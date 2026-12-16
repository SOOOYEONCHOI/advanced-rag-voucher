"""
법령 문서 헤더 승격 + 패턴 정의
레퍼런스: reference_code/Chatbot_Backend_v1/app/services/pdf_chunking/law/patterns.py
레퍼런스: reference_code/Chatbot_Backend_v1/app/services/pdf_chunking/law/header_promoter.py
"""

import re


# ── 법령 구조 패턴 ──────────────────────────────────────────────────────────
LAW_PATTERNS = {
    "편": re.compile(r"^\s*제?\s*\d+\s*편", re.M),
    "장": re.compile(r"^\s*제?\s*\d+\s*장", re.M),
    "절": re.compile(r"^\s*제?\s*\d+\s*절", re.M),
    "관": re.compile(r"^\s*제?\s*\d+\s*관", re.M),
    "조": re.compile(r"(?m)(?:^|[\s\.\:\;])제\s*\d+\s*조(?:\s|$|[\(\)])", re.M),
    "항": re.compile(r"(?m)(^\s*[①-⑳]\s)|(?:제\s*\d+\s*조.*?[①-⑳]\s)"),
    "호": re.compile(r"(?m)^\s*\d+\.\s"),
    "목": re.compile(r"(?m)^\s*(?:가|나|다|라|마|바|사|아|자|차|카|타|파|하)\.\s"),
    "별표": re.compile(r"(?m)[\-■※].*?\[\s*별표\s*\d+\s*\]"),
    "별지": re.compile(r"(?m)[\-■※].*?\[\s*별지\s*제?\s*\d+\s*호서식\s*\]"),
}

# 2026.12.14(sooyeon.choi) 추가 - 부칙 줄 패턴. 공포번호가 붙은 "부칙 <제30256호,2019. 12. 24.>"와 본문이 이어지는 줄까지 인식하고, 본문의 "부칙 제2조제4항" 인용은 맞지 않는다
# 2026.12.16(sooyeon.choi) 수정 - 공포번호 꺾쇠 보존("부칙 <제30256호, …>")에 맞춰 "<" 허용
SUPPLEMENT_LINE = r"부칙(?:\s*\d+)?(?:\s*<?\s*제\s*\d+\s*호\b.*)?"

# ── 승격 후 패턴 (promote_headers 거친 뒤 텍스트 매칭) ──────────────────────
PROMOTED_PATTERNS = {
    "chapter": re.compile(r'^#\s+제\s*(\d+)\s*장'),
    "section": re.compile(r'^##\s+제\s*(\d+)\s*절'),
    "article": re.compile(r'^###\s+제\s*(\d+)\s*조(?:의\s*\d+)?'),
    # 2026.12.14(sooyeon.choi) 수정 - 부칙 패턴을 SUPPLEMENT_LINE으로 넓힘
    "annex_heading": re.compile(r'^\s*#{1,6}\s*' + SUPPLEMENT_LINE + r'\s*$'),
    "annex_plain": re.compile(r'^\s*' + SUPPLEMENT_LINE + r'\s*$'),
    "annex": re.compile(r'^##\s*[\-■※]\s*.*?\[\s*별표\s*(\d+)\s*\].*'),
    "annex_form": re.compile(r'^##\s*[\-■※]\s*.*?\[\s*별지\s*제?\s*(\d+)\s*호서식\s*\].*'),
    "annex_header": re.compile(r'^##\s*[\-■※]\s*.*?\[\s*별표\s*\d+\s*\].*', re.M),
    "annex_form_header": re.compile(r'^##\s*[\-■※]\s*.*?\[\s*별지\s*제?\s*\d+\s*호서식\s*\].*', re.M),
}

# ── 목차 구조 패턴 ──────────────────────────────────────────────────────────
TOC_PATTERNS = {
    "article": re.compile(r'제\s*\d+\s*조\s*\([^)]+\)', re.M),
    "chapter": re.compile(r'제\s*\d+\s*장', re.M),
    "section": re.compile(r'제\s*\d+\s*절', re.M),
}

# ── 헤더 승격 규칙 ──────────────────────────────────────────────────────────
HEADER_RULES = [
    # 2026.12.14(sooyeon.choi) 수정 - "제" 없는 편·장·절·관은 뒤에 공백·줄 끝이 올 때만("3 관리감독자는…", "2 장비 점검은…" 본문 줄 제외)
    (re.compile(r"(?m)^\s*(?:제\s*\d+\s*편|\d+\s*편(?=\s|$)).*$"), 1),
    (re.compile(r"(?m)^\s*(?:제\s*\d+\s*장|\d+\s*장(?=\s|$)).*$"), 1),
    (re.compile(r"(?m)^\s*(?:제\s*\d+\s*절|\d+\s*절(?=\s|$)).*$"), 2),
    (re.compile(r"(?m)^\s*(?:제\s*\d+\s*관|\d+\s*관(?=\s|$)).*$"), 2),
    (re.compile(r"(?m)^\s*제\s*\d+\s*조(?:의\s*\d+)?(?!\s*제\s*\d+\s*항)\s*(?:\(|$).*$"), 3),
    (re.compile(r"(?m)^\s*" + SUPPLEMENT_LINE + r"\s*$"), 1),  # 2026.12.14(sooyeon.choi) 수정 - 공포번호 붙은 부칙 줄 인식
    # 2026.12.14(sooyeon.choi) 수정 - 별표·별지 본문 제목은 ■·※가 있는 줄만(앞 번호 "8. "·"- " 허용). ■ 없는 "- [별표 N] 제목"은 별표 목록 줄이라 승격하지 않는다
    (re.compile(r"(?m)^\s*(?:\d+\.\s*)?(?:-\s*)?[■※].*?\[\s*별표\s*\d+\s*\].*$"), 2),
    (re.compile(r"(?m)^\s*(?:\d+\.\s*)?(?:-\s*)?[■※].*?\[\s*별지\s*제?\s*\d+\s*호서식\s*\].*$"), 2),
]

# 2026.12.14(sooyeon.choi) 추가 - 별표·별지 제목 앞에 붙은 번호·글머리표("8. ", "- ")
_ANNEX_TITLE_PREFIX = re.compile(r"^(?:\d+\.\s*)?(?:-\s*)?(?=[■※])")


def _promote_line(text: str):
    """법령 규칙에 맞으면 승격한 줄, 아니면 None."""
    for pat, level in HEADER_RULES:
        if pat.match(text):
            return ("#" * level) + " " + _ANNEX_TITLE_PREFIX.sub("", text, count=1)
    return None


def promote_headers(markdown_text: str) -> str:
    """각 라인을 HEADER_RULES에 따라 #~### 승격.

    2026.12.14(sooyeon.choi) 수정 - docling 헤더(#로 시작하는 줄)를 유지하지 않고 다시 매긴다.
    법령 규칙에 맞으면 그 수준으로, 아니면 "## "(docling 헤더)로 통일한다. #만 있는 줄은 빈 줄.
    """
    out_lines = []
    for line in markdown_text.splitlines():
        raw = line.rstrip("\r")
        stripped = raw.strip()

        if stripped.startswith("#"):
            text = stripped.lstrip("#").strip()
            if not text:
                out_lines.append("")
                continue
            out_lines.append(_promote_line(text) or "## " + text)
            continue

        out_lines.append(_promote_line(stripped) or raw)

    return "\n".join(out_lines)


# 2026.12.14(sooyeon.choi) 추가 - 법령 청커가 구조로 쓰는 헤더(편·장·절·관·조·부칙·별표·별지) 판정
_LAW_HEADING_PATTERNS = [
    PROMOTED_PATTERNS["chapter"],
    PROMOTED_PATTERNS["section"],
    PROMOTED_PATTERNS["article"],
    PROMOTED_PATTERNS["annex_heading"],
    PROMOTED_PATTERNS["annex"],
    PROMOTED_PATTERNS["annex_form"],
    re.compile(r"^#\s+(?:제\s*\d+\s*편|\d+\s*편(?=\s|$))"),
    re.compile(r"^##\s+(?:제\s*\d+\s*관|\d+\s*관(?=\s|$))"),
]


def is_law_heading(line: str) -> bool:
    stripped = line.strip()
    return any(p.match(stripped) for p in _LAW_HEADING_PATTERNS)


# 2026.12.14(sooyeon.choi) 추가 - 법령 헤더가 아닌 docling 헤더의 # 표시를 뗀다.
# 유형 판정·법령 청커·매뉴얼 청커가 docling 헤더를 지우던 수정 전과 같은 입력을 보게 한다
def strip_docling_heading_marks(text: str) -> str:
    out = []
    for line in text.split("\n"):
        if line.lstrip().startswith("#") and not is_law_heading(line):
            out.append(line.lstrip().lstrip("#").lstrip())
        else:
            out.append(line)
    return "\n".join(out)
