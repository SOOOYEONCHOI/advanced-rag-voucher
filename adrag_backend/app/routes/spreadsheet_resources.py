"""스프레드시트 resource 목록·다운로드 API(인증 필요)."""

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
from app.utils.security import document_scope, get_current_principal, in_document_scope


router = APIRouter(tags=["spreadsheet-resources"])


def _service() -> SpreadsheetResourceService:
    settings = get_settings()
    root = Path(settings.resource_storage_root)
    if not root.is_absolute():
        root = Path(__file__).resolve().parents[2] / root
    return SpreadsheetResourceService(root=root, repository=SpreadsheetResourceRepository())


# 다운로드와 목록 조회가 동일한 document 권한을 사용한다.
def _authorize_document(document_id: str, principal: dict) -> None:
    settings = get_settings()
    # DB 계층은 경로를 쓰지 않는다(설정 stub과 무관하게 동작)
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
    if not in_document_scope(document_scope(permissions), document["source_collection"], document["security_level"]):
        raise HTTPException(status_code=403, detail="Resource access denied")


# document에 연결된 resource 목록 조회 (절대 경로 비노출)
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
    # 이전 버전 사진이 보존되므로 기본은 현재 적용 버전만(version_no로 특정 버전 조회).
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
