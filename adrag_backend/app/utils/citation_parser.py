"""답변 본문의 인라인 Citation 번호 파싱 유틸리티."""

import re


# 2026.07.10(sooyeon.choi) 수정 - 인용 앞 공백은 허용하고 줄 시작 번호 목록만 제외
_CITATION_TOKEN_RE = re.compile(r"\[(\d+)\]")
_LIST_PREFIX_RE = re.compile(r"^[ \t]*(?:[-*+][ \t]*)?$")
_LIST_ITEM_SUFFIX_RE = re.compile(r"[ \t]+\S")


def extract_citation_ids(text: str) -> list[int]:
    """인라인 ``[N]`` 인용 번호를 등장 순서대로 반환한다.

    줄 시작(선택적 Markdown bullet 포함)의 ``[N] 항목`` 형식은 번호
    목록으로 간주해 제외한다. 번호의 컨텍스트 범위 검증은 호출 측이 맡는다.
    """
    citation_ids: list[int] = []
    source = text or ""

    for match in _CITATION_TOKEN_RE.finditer(source):
        line_start = source.rfind("\n", 0, match.start()) + 1
        line_prefix = source[line_start:match.start()]
        suffix = source[match.end():]
        is_numbered_list = (
            _LIST_PREFIX_RE.fullmatch(line_prefix) is not None
            and _LIST_ITEM_SUFFIX_RE.match(suffix) is not None
        )
        if is_numbered_list:
            continue

        citation_ids.append(int(match.group(1)))

    return citation_ids


# 2026.12.09(sooyeon.choi) 추가 - 답변 [n] 인용 번호 정리(CITATION_COMPACT_ENABLED)
_CITATION_CLUSTER_RE = re.compile(r"\[\d+\](?:[ \t]*\[\d+\])*")
_FENCE_RE = re.compile(r"^[ \t]*(```|~~~)")
# 2026.12.10(sooyeon.choi) 수정 - 정리 단위를 줄 → 묶음(빈 줄·제목·코드 블록으로 나뉜 문단·목록·표)으로 변경
#   dev 답변 40건 실측: 줄 단위는 목록 항목마다 같은 [1][2]가 남아 인용 401개 그대로 → 묶음 단위 188개
_HEADING_RE = re.compile(r"^[ \t]*#{1,6}[ \t]")


def _is_list_marker(text: str, match: re.Match) -> bool:
    """줄 시작의 ``[N] 항목`` 번호 목록이면 True(extract_citation_ids와 같은 기준)."""
    line_start = text.rfind("\n", 0, match.start()) + 1
    return (
        _LIST_PREFIX_RE.fullmatch(text[line_start:match.start()]) is not None
        and _CITATION_TOKEN_RE.fullmatch(match.group(0)) is not None
        and _LIST_ITEM_SUFFIX_RE.match(text[match.end():]) is not None
    )


def _compact_block(block: str) -> str:
    clusters = [m for m in _CITATION_CLUSTER_RE.finditer(block) if not _is_list_marker(block, m)]
    if not clusters:
        return block
    # 같은 번호는 묶음(문단·목록·표) 안에서 마지막으로 나온 자리에만 남긴다
    last_cluster: dict[int, int] = {}
    for index, match in enumerate(clusters):
        for citation_id in _CITATION_TOKEN_RE.findall(match.group(0)):
            last_cluster[int(citation_id)] = index

    parts: list[str] = []
    cursor = 0
    for index, match in enumerate(clusters):
        ids = sorted({int(n) for n in _CITATION_TOKEN_RE.findall(match.group(0)) if last_cluster[int(n)] == index})
        parts.append(block[cursor:match.start()])
        parts.append("".join(f"[{citation_id}]" for citation_id in ids))
        cursor = match.end()
    parts.append(block[cursor:])
    compacted = "".join(parts)
    if compacted != block:
        # 묶음을 지운 자리에 남은 공백 정리("입니다 ." → "입니다.")
        compacted = re.sub(r"[ \t]+([.,。])", r"\1", re.sub(r"(?<=\S)[ \t]{2,}(?=\S)", " ", compacted))
    return compacted


def compact_citations(text: str) -> str:
    """답변 본문의 ``[N]`` 인용을 정리한다. 인용된 번호의 종류는 바꾸지 않는다.

    - 이어 붙은 묶음은 중복을 없애고 오름차순으로(``[3][1][1]`` → ``[1][3]``)
    - 묶음(빈 줄·제목 줄·코드 블록으로 나뉜 문단·목록·표) 안에서 같은 번호는 마지막 자리에만 남긴다
    - 줄 시작 번호 목록(``[1] 항목``)과 코드 블록 안은 그대로 둔다
    """
    if not text:
        return text or ""
    output: list[str] = []
    block: list[str] = []

    def flush() -> None:
        if block:
            output.extend(_compact_block("\n".join(block)).split("\n"))
            block.clear()

    in_fence = False
    for line in text.split("\n"):
        if _FENCE_RE.match(line):
            flush()
            in_fence = not in_fence
            output.append(line)
        elif in_fence:
            output.append(line)
        elif not line.strip():
            flush()
            output.append(line)
        elif _HEADING_RE.match(line):
            flush()
            output.append(_compact_block(line))
        else:
            block.append(line)
    flush()
    return "\n".join(output)
