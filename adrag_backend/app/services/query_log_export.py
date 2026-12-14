# 2026.12.03(woojin.jung) 추가 - 질의 로그 엑셀 다운로드 (시트 1개 "질의 로그", 12개 항목, 최신순)
"""질의 로그를 Excel 통합 문서로 변환한다."""

import re
from io import BytesIO
from typing import Any, Dict, Iterable, Optional

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill

from app.evaluation.excel_exporter import MAX_CELL_TEXT, TRUNCATION_MARKER, safe_excel_text

OUTCOME_LABELS = {
    "success": "성공",
    "no_context": "검색 실패",
    "guardrail_blocked": "차단됨",
    "validation_error": "입력 오류",
    "retrieval_error": "검색 처리 오류",
    "llm_error": "답변 생성 오류",
    "system_error": "시스템 오류",
    "cancelled": "취소됨",
    "unknown": "알 수 없음",
}

# adrag_frontend/src/constants/feedbackReasons.js 와 같아야 함
FEEDBACK_REASON_LABELS = {
    "like": {
        "accurate": "정확한 수치·절차",
        "source_clear": "출처 확인이 쉬움",
        "image_helpful": "관련 이미지가 유용함",
        "actionable": "현장에 바로 적용 가능",
        "other": "기타",
    },
    "dislike": {
        "incorrect": "수치·내용이 틀림",
        "wrong_source": "출처·위치가 맞지 않음",
        "wrong_image": "이미지가 맞지 않음",
        "irrelevant": "질문과 관련 없음",
        "insufficient": "내용이 부족함",
        "other": "기타",
    },
}

HEADERS = ["질의 일시", "로그인ID", "이름", "부서", "대화 주제", "질의", "답변", "처리결과", "응답시간(초)", "피드백", "피드백 사유", "피드백 의견"]
WIDTHS = [20, 14, 12, 14, 18, 40, 60, 14, 12, 10, 28, 40]
WRAP_COLUMNS = {6, 7, 11, 12}


# 2026.12.09(sooyeon.choi) 수정 - 가드레일 인사 응답은 '차단됨' 대신 '인사 응답'(B-2, 결과 코드는 그대로)
GREETING_OUTCOME_LABEL = "인사 응답"


def outcome_label(code: str, guardrail_intent: Optional[str] = None) -> str:
    if code == "guardrail_blocked" and guardrail_intent == "greeting":
        return GREETING_OUTCOME_LABEL
    return OUTCOME_LABELS.get(code, code or "")


def _cell(value: Any) -> Any:
    if value is None or isinstance(value, (int, float)):
        return value
    text = ILLEGAL_CHARACTERS_RE.sub("", safe_excel_text(value))
    if len(text) > MAX_CELL_TEXT:
        text = text[: MAX_CELL_TEXT - len(TRUNCATION_MARKER)] + TRUNCATION_MARKER
    return text


def _excel_time(value: str) -> str:
    """'2026-12-03T14:22:00+09:00' → '2026-12-03 14:22:00'."""
    return (value or "")[:19].replace("T", " ")


def build_query_log_workbook(items: Iterable[Dict[str, Any]]) -> BytesIO:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "질의 로그"
    sheet.append(HEADERS)
    for item in items:
        feedback = item["feedback"]
        reasons = FEEDBACK_REASON_LABELS.get(feedback, {})
        sheet.append([_cell(v) for v in (
            _excel_time(item["created_at"]),
            item["user_id"],
            item["user_name"],
            item["department_name"],
            item["collection_name"],
            item["query_text"],
            item["answer_text"],
            outcome_label(item["outcome_code"], item.get("guardrail_intent")),
            round(item["response_time_s"], 1) if item["response_time_s"] is not None else None,
            "좋아요" if feedback == "like" else "별로에요" if feedback == "dislike" else "",
            ", ".join(reasons.get(code, code) for code in item["feedback_reasons"]),
            item["feedback_comment"],
        )])

    header_fill = PatternFill("solid", fgColor="D9EAF7")
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = header_fill
    sheet.freeze_panes = "A2"
    for index, width in enumerate(WIDTHS, start=1):
        sheet.column_dimensions[sheet.cell(1, index).column_letter].width = width
    wrap = Alignment(wrap_text=True, vertical="top")
    top = Alignment(vertical="top")
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = wrap if cell.column in WRAP_COLUMNS else top

    stream = BytesIO()
    workbook.save(stream)
    stream.seek(0)
    return stream


def build_filename(scope_name: str, start_date: str, end_date: str) -> str:
    """질의로그_{부서}_{시작일}-{종료일}.xlsx (날짜는 YYYYMMDD)."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", scope_name).strip(" .")[:40] or "전체부서"
    return f"질의로그_{name}_{start_date.replace('-', '')}-{end_date.replace('-', '')}.xlsx"
