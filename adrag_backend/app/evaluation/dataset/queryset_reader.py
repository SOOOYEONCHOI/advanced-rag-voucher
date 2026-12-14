# 2026.12.04(sooyeon.choi) 추가 - 질의셋 파일(xlsx/CSV) 읽기·검증 (설계 3장, TST-02, F-6-05)
"""사람이 만든 질의셋 파일을 읽어 행 목록·행 단위 오류·열 인식 결과를 돌려준다.

- 파일 읽기(CSV 인코딩 판별·xlsx 첫 시트)는 일괄 질의의 ``batch/file_reader.read_table``을 그대로 쓴다.
- 열 이름은 별칭으로 흡수한다(공백·대소문자 무시). 질의ID·질의문만 필수.
- 검증: 행 수 1~max_rows, 질의ID 중복·빈 값 금지, 질의문 빈 값·길이 초과 금지.
- 유형 매핑·근거 청크 매칭은 여기서 하지 않는다(``dataset/importer.py``).
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

# 내부 재사용: 일괄 질의에서 검증된 파일 읽기·머리글 정규화를 그대로 쓴다(batch 쪽 코드는 수정하지 않는다)
from app.evaluation.batch.file_reader import (  # noqa: F401
    QueryFileError,
    _cell_text as cell_text,
    _norm_header as norm_header,
    read_table,
)
from app.evaluation.batch.recall import parse_chunk_ids

# 설계 3장 표 — 역할별 열 이름 별칭(먼저 적힌 별칭이 우선)
COLUMN_ALIASES: Dict[str, Sequence[str]] = {
    "query_key": ("질의id", "질의번호", "query_id", "queryid", "id", "qid"),
    "question": ("질의문", "질의", "질문", "query", "question", "query_text"),
    "gold_answer": ("정답답변", "정답", "기대답변", "모범답안", "gold_answer", "answer", "expected_answer"),
    "query_type": ("질의유형", "유형", "분류", "query_type", "type", "category"),
    "source_doc": ("근거문서명", "근거문서", "문서명", "source_doc", "document", "doc"),
    "source_loc": ("근거시트명", "근거시트", "근거위치", "근거구간", "위치", "출처", "source_loc", "location", "sheet"),
    "evidence_text": ("근거내용", "근거원문", "근거", "내용", "evidence", "evidence_text"),
    "chunk_ids": ("청크id", "정답청크id", "근거청크id", "확정청크id", "chunk_id", "chunk_ids", "chunkid"),
    "key_points": ("정답판정핵심요소", "판정핵심요소", "핵심요소", "핵심내용", "key_points", "keypoints"),
    "expected_image": ("기대사진", "기대이미지", "사진", "이미지", "expected_image", "image"),
}
REQUIRED_ROLES = ("query_key", "question")
_TEXT_ROLES = tuple(role for role in COLUMN_ALIASES if role != "chunk_ids")


@dataclass
class QuerysetRow:
    """질의셋 1행(원문 그대로. 유형 매핑·매칭은 importer가 한다)."""

    row_no: int
    query_key: str
    question: str
    gold_answer: str = ""
    query_type: str = ""
    source_doc: str = ""
    source_loc: str = ""
    evidence_text: str = ""
    key_points: str = ""
    expected_image: str = ""
    chunk_ids: List[str] = field(default_factory=list)


@dataclass
class QuerysetFileResult:
    rows: List[QuerysetRow] = field(default_factory=list)
    errors: List[Dict[str, Any]] = field(default_factory=list)
    # 역할 → 파일의 실제 머리글 이름(인식 못 한 역할은 None). 업로드 모달의 '열 인식 결과'에 쓴다
    columns: Dict[str, Optional[str]] = field(default_factory=dict)


def _resolve_columns(headers: Sequence[str]) -> Dict[str, Optional[int]]:
    """역할 → 열 번호. 한 열이 두 역할에 배정되지 않게 먼저 찾은 역할이 차지한다."""
    normalized = [norm_header(h) for h in headers]
    resolved: Dict[str, Optional[int]] = {}
    taken: set = set()
    for role, aliases in COLUMN_ALIASES.items():
        index = None
        for alias in aliases:
            for position, header in enumerate(normalized):
                if header == alias and position not in taken:
                    index = position
                    break
            if index is not None:
                break
        if index is not None:
            taken.add(index)
        resolved[role] = index
    return resolved


def parse_queryset_rows(
    rows: List[List[Any]],
    *,
    max_rows: int,
    max_chars: int,
) -> QuerysetFileResult:
    if not rows:
        raise QueryFileError("빈 파일입니다")
    headers = [cell_text(h) for h in rows[0]]
    columns = _resolve_columns(headers)
    missing = [role for role in REQUIRED_ROLES if columns[role] is None]
    if missing:
        raise QueryFileError("머리글에 '질의ID'와 '질의문' 열이 필요합니다")

    result = QuerysetFileResult(
        columns={
            role: (headers[index] if index is not None and index < len(headers) else None)
            for role, index in columns.items()
        }
    )
    width = max(index for index in columns.values() if index is not None) + 1
    seen: Dict[str, int] = {}
    for row_no, raw in enumerate(rows[1:], start=2):
        cells = list(raw) + [None] * (width - len(raw))

        def value(role: str) -> str:
            index = columns[role]
            return cell_text(cells[index]) if index is not None else ""

        data = {role: value(role) for role in _TEXT_ROLES}
        chunk_ids = parse_chunk_ids(value("chunk_ids")) if columns["chunk_ids"] is not None else []
        if not any(data.values()) and not chunk_ids:
            continue  # 빈 행은 건너뜀
        if not data["query_key"]:
            result.errors.append({"row": row_no, "column": "질의ID", "reason": "빈 값"})
            continue
        if not data["question"]:
            result.errors.append({"row": row_no, "column": "질의문", "reason": "빈 값"})
            continue
        if len(data["question"]) > max_chars:
            result.errors.append({"row": row_no, "column": "질의문", "reason": f"{max_chars}자 초과"})
            continue
        if data["query_key"] in seen:
            result.errors.append({
                "row": row_no,
                "column": "질의ID",
                "reason": f"중복({seen[data['query_key']]}행과 같음)",
            })
            continue
        seen[data["query_key"]] = row_no
        result.rows.append(QuerysetRow(row_no=row_no, chunk_ids=chunk_ids, **data))

    if not result.rows and not result.errors:
        result.errors.append({"row": None, "column": None, "reason": "질의 행이 없습니다"})
    if len(result.rows) > max_rows:
        result.errors.append({
            "row": None,
            "column": None,
            "reason": f"질의는 최대 {max_rows}건까지 등록할 수 있습니다",
        })
    return result


def read_queryset_file(
    filename: str,
    content: bytes,
    *,
    max_rows: int,
    max_chars: int,
    sheet_name: Optional[str] = None,
) -> QuerysetFileResult:
    return parse_queryset_rows(
        read_table(filename, content, sheet_name=sheet_name),
        max_rows=max_rows,
        max_chars=max_chars,
    )
