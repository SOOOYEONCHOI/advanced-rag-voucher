"""사용자 권한 및 접속 로그 관리 API (레거시 호환용 - 로그 조회만 유지)."""

from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.repositories.metadata_repository import MetadataRepository
from app.utils.datetime import format_kst_datetime
from app.utils.security import get_current_admin

router = APIRouter(prefix="/admin", tags=["Admin Logs"])


@router.get("/logs")
async def get_query_logs(
    user_id: Optional[str] = Query(default=None),
    session_id: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    current_admin: dict = Depends(get_current_admin),
):
    """접속/질의 로그를 조회한다."""
    repo = MetadataRepository()
    logs = []
    for log in repo.get_query_history(user_id=user_id, session_id=session_id, limit=limit):
        logs.append({
            **log,
            "created_at": format_kst_datetime(log.get("created_at")),
        })
    return {"logs": logs}
