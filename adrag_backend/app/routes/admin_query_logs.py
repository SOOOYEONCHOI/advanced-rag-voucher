# 2026.12.03(woojin.jung) 추가 - 질의 로그 조회 · 피드백 보기 · 엑셀 다운로드 API
#   목업: adrag_frontend/docs/admin_UI-질의로그_피드백_20261203.html
"""
관리자 · 부서 운영관리자 공용 질의 로그 API.
관리자는 전체, 부서 운영관리자는 질의한 사용자의 현재 소속 부서가 자기 부서인 질의만 본다(요청한 부서 값은 무시).

GET /admin/query-logs            — 목록(20건씩, 상세 모달도 이 값 사용) + 요약(피드백 필터를 뺀 같은 조건)
GET /admin/query-logs/options    — 부서 · 대화 주제 선택지
GET /admin/query-logs/export     — 현재 조건 그대로 엑셀 다운로드(최대 50,000건)
"""

import logging
from datetime import date, timedelta
from typing import Literal, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from app.repositories.query_log_admin_repository import QueryLogAdminRepository
from app.services.query_log_export import build_filename, build_query_log_workbook, outcome_label
from app.utils.security import get_current_principal, is_manager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin/query-logs", tags=["Query Logs"])

MAX_EXPORT_ROWS = 50_000
FeedbackFilter = Optional[Literal["like", "dislike", "comment", "none"]]


async def get_log_viewer(principal: dict = Depends(get_current_principal)) -> dict:
    """관리자 또는 부서 운영관리자(소속 부서가 비활성이어도 조회는 허용)."""
    if not (principal["is_admin"] or is_manager(principal)):
        raise HTTPException(status_code=403, detail="관리자 또는 부서 운영관리자만 사용할 수 있습니다.")
    return principal


def _scope_department(viewer: dict, requested: Optional[str]) -> Optional[str]:
    return (requested or None) if viewer["is_admin"] else viewer["department_id"]


def _where(viewer: dict, start_date: date, end_date: date, department_id, collection_id, feedback, search):
    if end_date < start_date:
        raise HTTPException(status_code=400, detail="종료일이 시작일보다 빠릅니다.")
    return QueryLogAdminRepository.build_where(
        start=f"{start_date.isoformat()}T00:00:00+09:00",
        end=f"{(end_date + timedelta(days=1)).isoformat()}T00:00:00+09:00",
        department_id=_scope_department(viewer, department_id),
        collection_id=collection_id,
        feedback=feedback,
        search=(search or "").strip() or None,
    )


def _with_label(item: dict) -> dict:
    # 2026.12.09(sooyeon.choi) 수정 - 가드레일 인사 응답 구분(B-2)
    return {**item, "outcome_label": outcome_label(item["outcome_code"], item.get("guardrail_intent"))}


@router.get("")
async def list_query_logs(
    start_date: date = Query(...),
    end_date: date = Query(...),
    department_id: Optional[str] = Query(None),
    collection_id: Optional[int] = Query(None),
    feedback: FeedbackFilter = Query(None),
    search: Optional[str] = Query(None, max_length=200),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    viewer: dict = Depends(get_log_viewer),
):
    repo = QueryLogAdminRepository()
    where, params = _where(viewer, start_date, end_date, department_id, collection_id, feedback, search)
    summary_where, summary_params = _where(viewer, start_date, end_date, department_id, collection_id, None, search)
    return {
        "items": [_with_label(item) for item in repo.fetch_page(where, params, size, (page - 1) * size)],
        "total": repo.count(where, params),
        "page": page,
        "size": size,
        "summary": repo.summary(summary_where, summary_params),
    }


@router.get("/options")
async def query_log_options(viewer: dict = Depends(get_log_viewer)):
    repo = QueryLogAdminRepository()
    scope = _scope_department(viewer, None)
    departments = repo.departments(scope)
    return {
        "is_admin": viewer["is_admin"],
        "department": None if viewer["is_admin"] else (departments[0] if departments else None),
        "departments": departments if viewer["is_admin"] else [],
        "collections": repo.collections(scope),
    }


@router.get("/export")
async def export_query_logs(
    start_date: date = Query(...),
    end_date: date = Query(...),
    department_id: Optional[str] = Query(None),
    collection_id: Optional[int] = Query(None),
    feedback: FeedbackFilter = Query(None),
    search: Optional[str] = Query(None, max_length=200),
    viewer: dict = Depends(get_log_viewer),
):
    repo = QueryLogAdminRepository()
    where, params = _where(viewer, start_date, end_date, department_id, collection_id, feedback, search)
    total = repo.count(where, params)
    if total == 0:
        raise HTTPException(status_code=400, detail="내려받을 질의가 없습니다.")
    if total > MAX_EXPORT_ROWS:
        raise HTTPException(
            status_code=400,
            detail=f"한 번에 최대 {MAX_EXPORT_ROWS:,}건까지 내려받을 수 있습니다. (현재 {total:,}건) 기간을 나눠 주세요.",
        )

    scope = _scope_department(viewer, department_id)
    departments = repo.departments(scope) if scope else []
    scope_name = departments[0]["name"] if departments else (scope or "전체부서")
    filename = build_filename(scope_name, start_date.isoformat(), end_date.isoformat())
    stream = build_query_log_workbook(repo.fetch_page(where, params, MAX_EXPORT_ROWS))
    logger.info(
        "질의 로그 엑셀 다운로드: user=%s department=%s rows=%s period=%s~%s",
        viewer["user_id"], scope or "ALL", total, start_date, end_date,
    )
    return StreamingResponse(
        stream,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="query_logs.xlsx"; filename*=UTF-8\'\'{quote(filename)}',
            "Cache-Control": "no-store",
        },
    )
