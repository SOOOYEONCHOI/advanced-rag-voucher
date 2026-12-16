"""Spreadsheet resource authenticated list and download APIs."""

# 2026.08.27(sooyeon.choi) 추가 - resource API
# 2026.12.16(sooyeon.choi) 삭제 - 내부 API(파서 resource 업로드 /internal/ingest-jobs/{id}/resources,
#   분석 결과 등록·조회 /internal·/api/spreadsheet-resources/{id}/analyses): 파서가 resource를 보내는 docling
#   스프레드시트 경로를 없앴고, 분석 API는 호출하는 곳이 없었다.
from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from app.core.config import get_settings
from app.repositories.database import get_database_manager
from app.repositories.metadata_repository import MetadataRepository
from app.repositories.spreadsheet_resource_repository import SpreadsheetResourceRepository
from app.services.spreadsheet_resource_service import SpreadsheetResourceService
# 2026.11.09(sooyeon.choi) 수정 - 열람 범위는 공통 함수로 판정
from app.utils.security import document_scope, get_current_principal, in_document_scope


router = APIRouter(tags=["spreadsheet-resources"])


def _service() -> SpreadsheetResourceService:
    settings = get_settings()
    root = Path(settings.resource_storage_root)
    if not root.is_absolute():
        root = Path(__file__).resolve().parents[2] / root
    return SpreadsheetResourceService(root=root, repository=SpreadsheetResourceRepository())


# 2026.08.27(sooyeon.choi) 추가 - 다운로드와 목록 조회가 동일한 document 권한을 사용한다.
def _authorize_document(document_id: str, principal: dict) -> None:
    settings = get_settings()
    # 2026.10.16 수정 - Phase 2: DB 계층은 경로를 쓰지 않는다(Q-15.7) — 설정 stub과 무관하게 동작
    rows = get_database_manager().execute_query(
        """SELECT d.security_level, c.qdrant_name AS source_collection
           FROM tb_documents d JOIN tb_collections c ON c.collection_id=d.collection_id
           WHERE d.document_id=%s AND d.deleted_at IS NULL""",
        (document_id,),
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Document not found")
    document = dict(rows[0])
    if principal.get("is_admin"):
        return
    permissions = MetadataRepository().get_user_permissions(principal["user_id"])
    # 2026.11.09(sooyeon.choi) 수정 - 열람 범위 공통 함수 사용
    if not in_document_scope(document_scope(permissions), document["source_collection"], document["security_level"]):
        raise HTTPException(status_code=403, detail="Resource access denied")


# 2026.08.27(sooyeon.choi) 추가 - document에 연결된 resource 목록 조회 (절대 경로 비노출)
@router.get("/api/documents/{document_id}/spreadsheet-resources")
async def list_document_resources(
    document_id: str,
    version_no: Optional[int] = None,
    principal: dict = Depends(get_current_principal),
):
    _authorize_document(document_id, principal)
    try:
        resources = _service().list_document_resources(document_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid document_id")
    # 2026.11.06(sooyeon.choi) 수정 - 이전 버전 사진이 보존되므로 기본은 현재 적용 버전만(version_no로 특정 버전 조회).
    #   버전 정보가 없는 과거 리소스(version_no NULL)는 그대로 둔다
    if version_no is None:
        rows = get_database_manager().execute_query(
            "SELECT version_no FROM tb_documents WHERE document_id = %s", (document_id,)
        )
        version_no = (dict(rows[0]).get("version_no") if rows else None) or 1
    resources = [r for r in resources if r.get("version_no") in (None, version_no)]
    return {"document_id": document_id, "total": len(resources), "resources": resources}


@router.get("/api/spreadsheet-resources/{resource_id}")
async def download_resource(
    resource_id: str,
    principal: dict = Depends(get_current_principal),
):
    try:
        metadata, path = _service().resolve_resource(resource_id)
    except (FileNotFoundError, ValueError):
        raise HTTPException(status_code=404, detail="Resource not found")

    _authorize_document(metadata["document_id"], principal)
    return FileResponse(
        path=str(path),
        media_type=metadata["mime_type"],
        filename=f"{resource_id}{path.suffix}",
    )
