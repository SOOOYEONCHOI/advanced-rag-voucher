"""오류 관리(오류 정제 로그) 코드 정의와 원본 신호 → (code, sub_code) 대응.

# 2026.12.03(sooyeon.choi) 추가 - 오류 관리 코드 7종(E01~E06, E99)
#   설계: docs/design/오류관리_정제로그_설계_초안_v0.1.md 2절
#   - code는 'E01' 형태(대분류)만, 세부 번호는 sub_code('01', '02' …, '00' = 대분류 행)
#   - tb_error_code 초기 데이터(migrations/versions/0016_error_log.py)와 ERROR_CODE_ROWS는 같아야 한다
#     (tests/test_error_log.py가 비교한다)
#   - 이 모듈은 무거운 모듈을 import하지 않는다(예외 종류는 클래스 이름으로 판별)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator, Optional


@dataclass(frozen=True)
class ErrorCode:
    code: str
    sub_code: str
    name: str
    severity: Optional[str]  # high / medium / low, E99는 None
    review_required: bool
    handling_rule: str
    close_rule: str


# 대분류 행(sub_code='00')의 처리 기준·종결 조건을 세부 행이 이어 쓴다.
_CATEGORIES = {
    "E01": ("등록·입력 오류", "low", False,
            "등록 거부 → 등록자 수정 후 재등록", "관리자 확인 후 종결"),
    "E02": ("파싱·청킹 오류", "medium", True,
            "원본 파일 확인·수정 → 재처리 → 검수 승인", "관리자 검수 승인"),
    "E03": ("외부 연동·인프라 오류", "high", False,
            "서비스 상태 확인·정상화 → 실패 작업 재실행", "재실행 성공 확인 후 관리자 종결"),
    "E04": ("검색 오류", "medium", False,
            "반복되는 질문을 확인 → 문서 보완·용어 사전·검색 설정 조정(수동) → 같은 질문으로 재확인",
            "관리자 확인 후 종결"),
    "E05": ("도면 오류", "medium", True,
            "원본 확인 후 재처리 또는 메타데이터 보정 → 검수 승인", "관리자 검수 승인"),
    "E06": ("음성 인식 서버 오류", "high", False,
            "음성 인식 서버 상태 확인·정상화", "정상화 확인 후 관리자 종결"),
    "E99": ("미분류", None, False,
            "원인 확인 후 해당 코드로 재분류", "재분류(재분류한 코드의 종결 기준을 따른다)"),
}

_SUB_CODES = {
    "E01": {"01": "문서 유형 불일치", "02": "같은 파일 재등록", "03": "지원하지 않는 형식·크기 초과·손상"},
    "E02": {"01": "엑셀 읽기·변환 실패", "02": "그 밖의 파싱·청크 생성 실패"},
    "E03": {"01": "벡터 DB 검색 장애", "02": "답변 생성(LLM) 실패", "03": "질의 처리 중 시스템 오류",
            "04": "적재 중 외부 서버 연결 실패·시간 초과"},
    "E04": {"01": "근거 문서를 찾지 못함"},
    "E05": {"01": "도면 읽기 실패", "02": "도면 변환 실패", "03": "표제란 누락·글자 깨짐"},
    "E06": {"01": "STT 서버 응답 실패·미연결"},
    "E99": {},
}


def _build_rows() -> tuple[ErrorCode, ...]:
    rows: list[ErrorCode] = []
    for code, (name, severity, review, handling, close) in _CATEGORIES.items():
        rows.append(ErrorCode(code, "00", name, severity, review, handling, close))
        for sub_code, sub_name in _SUB_CODES[code].items():
            rows.append(ErrorCode(code, sub_code, sub_name, severity, review, handling, close))
    return tuple(rows)


ERROR_CODE_ROWS: tuple[ErrorCode, ...] = _build_rows()
ERROR_CODES: dict[tuple[str, str], ErrorCode] = {(row.code, row.sub_code): row for row in ERROR_CODE_ROWS}

# ── 원본 신호 대응표 (설계 2.2절) ─────────────────────────────────────────────

# 질의 결과 outcome_code → (code, sub_code, 하루 1행 집계 여부)
QUERY_OUTCOME_CODES: dict[str, tuple[str, str, bool]] = {
    "retrieval_error": ("E03", "01", True),
    "llm_error": ("E03", "02", True),
    "system_error": ("E03", "03", True),
    "no_context": ("E04", "01", False),  # 검색 오류는 질문마다 1행(12-03 결정)
}

# 도면 처리 오류 코드(E_…) → (code, sub_code)
DRAWING_ERROR_CODES: dict[str, tuple[str, str]] = {
    "E_UNSUPPORTED_FORMAT": ("E01", "03"),
    "E_FILE_TOO_LARGE": ("E01", "03"),
    "E_DXF_LOAD": ("E05", "01"),
    "E_EMPTY_DRAWING": ("E05", "01"),
    "E_CONVERT_FAILED": ("E05", "02"),
    "E_CONVERT_TIMEOUT": ("E05", "02"),
}

# 도면 경고 중 오류로 기록하는 코드(E05 03). 나머지 W_…는 거의 모든 도면에 붙는 안내성 경고라 제외
DRAWING_WARNING_CODES: frozenset[str] = frozenset({"W_TITLE_MISSING", "W_ENCODING"})

# 질의 오류를 기록하지 않는 입력 경로(시험용 일괄 질의 — 통계와 같은 기준)
EXCLUDED_INPUT_MODES: frozenset[str] = frozenset({"batch_eval"})


# ── 적재 실패 분류 (설계 2.2절 "적재 실패 분류 순서") ───────────────────────────

def _exception_chain(exc: BaseException) -> Iterator[BaseException]:
    seen: set[int] = set()
    current: Optional[BaseException] = exc
    while current is not None and id(current) not in seen and len(seen) < 10:
        seen.add(id(current))
        yield current
        current = current.__cause__ or current.__context__


def _has_class_name(exc: BaseException, name: str) -> bool:
    return any(cls.__name__ == name for cls in type(exc).__mro__)


def _connection_error_types() -> tuple[type, ...]:
    types: list[type] = [ConnectionError, TimeoutError]
    try:
        import httpx

        types += [httpx.TimeoutException, httpx.NetworkError]
    except ImportError:  # pragma: no cover - httpx는 기본 의존성
        pass
    try:
        import requests

        types += [requests.exceptions.ConnectionError, requests.exceptions.Timeout]
    except ImportError:  # pragma: no cover
        pass
    return tuple(types)


def is_connection_error(exc: BaseException) -> bool:
    types = _connection_error_types()
    return any(isinstance(item, types) for item in _exception_chain(exc))


def classify_ingest_failure(exc: BaseException, step: Optional[str]) -> tuple[str, str, str]:
    """적재 작업 실패를 (code, sub_code, source_code)로 분류한다. 처음 맞는 규칙 하나만 쓴다.

    1. 연결·시간 초과 예외 → E03 04
    2. 문서 유형 불일치 → E01 01
    3. 도면 오류 코드(E_…) → 대응표
    4. 엑셀 읽기·변환 실패(ExcelIngestError) → E02 01
    5. chunk 단계(파서 호출 + 청크 생성) 실패 → E02 02
    6. 그 밖 → E99 00 (파일 저장 단계 'parse' 실패 포함)
    """
    chain = list(_exception_chain(exc))
    types = _connection_error_types()
    for item in chain:
        if isinstance(item, types):
            return "E03", "04", type(item).__name__
    for item in chain:
        if _has_class_name(item, "DocumentTypeMismatchError"):
            return "E01", "01", "DOCUMENT_TYPE_MISMATCH"
    for item in chain:
        drawing_code = getattr(item, "error_code", None) if _has_class_name(item, "DrawingError") else None
        if drawing_code in DRAWING_ERROR_CODES:
            code, sub_code = DRAWING_ERROR_CODES[drawing_code]
            return code, sub_code, drawing_code
    for item in chain:
        if _has_class_name(item, "ExcelIngestError"):
            return "E02", "01", "ExcelIngestError"
    if step == "chunk":
        return "E02", "02", type(exc).__name__
    return "E99", "00", getattr(exc, "error_code", None) or type(exc).__name__
