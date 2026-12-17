"""Spreadsheet resource 조회·다운로드·삭제 계약 테스트."""

# 2026.08.27(sooyeon.choi) 추가 - 단계 6 resource 회귀 테스트
# 2026.12.16(sooyeon.choi) 수정 - 파서 staging 업로드·commit·rollback·만료 정리·내부 업로드 API 테스트 삭제
#   (docling 스프레드시트 경로 삭제). 확정 resource 행을 직접 만들어 조회·다운로드 권한과 삭제 재시도만 검증한다.
import hashlib
import json

import pytest
from fastapi import HTTPException

from app.repositories.database import DatabaseManager
from app.repositories.spreadsheet_resource_repository import SpreadsheetResourceRepository
from app.services import spreadsheet_resource_service as resource_service_module
from app.services.spreadsheet_resource_service import SpreadsheetResourceService


def _ensure_document(db, document_id="doc-1"):
    """2026.10.01 추가 - Phase 2: placement는 문서 행을 FK로 참조하므로 먼저 만든다."""
    db.execute_update(
        "INSERT INTO tb_collections (display_name, qdrant_name) VALUES ('parts', 'parts') "
        "ON CONFLICT DO NOTHING"
    )
    collection_id = db.execute_query("SELECT collection_id FROM tb_collections WHERE qdrant_name='parts'")[0][0]
    db.execute_update(
        "INSERT INTO tb_documents (document_id, collection_id, source_path, status) VALUES (%s,%s,%s,'ready') "
        "ON CONFLICT DO NOTHING",
        (document_id, collection_id, f"data/{document_id}.xlsx"),
    )


def _service(tmp_path):
    DatabaseManager._instance = None
    db = DatabaseManager()
    _ensure_document(db)
    return SpreadsheetResourceService(tmp_path / "storage", SpreadsheetResourceRepository(db=db)), db


def _close(db):
    db.close_all_connections()
    DatabaseManager._instance = None


def _commit(service, db, resource_id="resource-1", content=b"image-bytes"):
    """확정 resource 파일과 행을 만든다(엑셀 사진 저장과 같은 경로 규칙)."""
    digest = hashlib.sha256(content).hexdigest()
    relative = f"documents/doc-1/resources/{resource_id}/original/{digest}.png"
    destination = service.resolve_relative_path(relative)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(content)
    db.execute_update(
        """INSERT INTO tb_spreadsheet_resources(
            resource_id, document_id, parse_job_id, resource_type, resource_path, content_hash, mime_type,
            file_size, sheet_id, sheet_name, from_cell, to_cell, linked_block_id, linked_record_ids,
            surrounding_range, surrounding_text, status
        ) VALUES(%s,'doc-1','excel-job','image',%s,%s,'image/png',%s,'sheet-1','부품','D2','D4',
                 'sheet-1:block-1',%s,'A1:F5','모터 사진','committed')""",
        (resource_id, relative, f"sha256:{digest}", len(content), json.dumps(["sheet-1:row-2"])),
    )


def test_usage_counts_committed_resources_from_db(tmp_path):
    service, db = _service(tmp_path)
    try:
        before = service.usage()
        _commit(service, db, resource_id="resource-usage-1", content=b"a" * 10)
        _commit(service, db, resource_id="resource-usage-2", content=b"b" * 7)
        db.execute_update(
            "UPDATE tb_spreadsheet_resources SET status='deleted' WHERE resource_id='resource-usage-2'"
        )
        after = service.usage()
        assert after["resource_count"] - before["resource_count"] == 1
        assert after["disk_bytes"] - before["disk_bytes"] == 10
    finally:
        db.execute_update(
            "DELETE FROM tb_spreadsheet_resources WHERE resource_id IN ('resource-usage-1', 'resource-usage-2')"
        )
        _close(db)


@pytest.mark.asyncio
async def test_download_applies_document_permission_and_hides_absolute_path(monkeypatch, tmp_path):
    from app.routes import spreadsheet_resources as resource_routes

    service, db = _service(tmp_path)
    _commit(service, db, resource_id="resource-download")
    monkeypatch.setattr(resource_routes, "_service", lambda: service)
    monkeypatch.setattr(
        resource_routes,
        "get_settings",
        lambda: type("Settings", (), {"instance_dir": str(tmp_path)})(),
    )
    monkeypatch.setattr(
        resource_routes,
        "get_database_manager",
        lambda *_: type("DB", (), {"execute_query": lambda self, query, params: [{
            "security_level": "public", "source_collection": "parts"
        }]})(),
    )
    monkeypatch.setattr(
        resource_routes,
        "MetadataRepository",
        lambda *_: type("Metadata", (), {"get_user_permissions": lambda self, user_id: None})(),
    )
    try:
        with pytest.raises(HTTPException) as denied:
            await resource_routes.download_resource(
                "resource-download", principal={"user_id": "user-1", "is_admin": False}
            )
        assert denied.value.status_code == 403

        response = await resource_routes.download_resource(
            "resource-download", principal={"user_id": "admin", "is_admin": True}
        )
        assert response.filename == "resource-download.png"
        assert str(service.root) not in response.headers.get("content-disposition", "")
    finally:
        _close(db)


# 2026.08.27(sooyeon.choi) 추가 - 삭제 실패는 재시도 가능한 상태로 남고 cleanup이 재처리한다.
# 2026.12.16(sooyeon.choi) 수정 - 확정 resource 행을 직접 만들고(파서 staging 삭제) 현재 삭제 방식(status='deleted')으로 검증
@pytest.mark.asyncio
async def test_delete_failure_stays_retryable_until_cleanup(monkeypatch, tmp_path):
    service, db = _service(tmp_path)
    try:
        _commit(service, db)
        document_root = service.resolve_relative_path("documents/doc-1")

        def _fail(*args, **kwargs):
            raise OSError("파일이 사용 중입니다.")

        monkeypatch.setattr(resource_service_module.shutil, "rmtree", _fail)
        assert service.delete_document_resources("doc-1") == "pending"
        # 삭제 실패 시 placement를 지우지 않아 재시도 대상으로 남는다.
        assert service.repository.get("resource-1")["status"] == "committed"
        assert document_root.exists()

        monkeypatch.undo()
        # 문서가 삭제(soft delete)된 뒤 cleanup이 남은 placement를 재처리한다.
        db.execute_update("UPDATE tb_documents SET deleted_at = now() WHERE document_id = 'doc-1'")
        # 고아 디렉터리도 같은 cleanup에서 함께 제거한다.
        orphan = service.resolve_relative_path("documents/ghost-doc/resources")
        orphan.mkdir(parents=True)
        result = service.retry_pending_deletions()
        assert result == {"retried_documents": 1, "removed_orphan_dirs": 1}
        assert not document_root.exists()
        assert not orphan.parent.exists()
        assert service.repository.get("resource-1")["status"] == "deleted"
    finally:
        _close(db)


# 2026.08.27(sooyeon.choi) 추가 - document resource 목록 조회 권한과 경로 비노출 검증
@pytest.mark.asyncio
async def test_list_api_applies_permission_and_hides_absolute_path(monkeypatch, tmp_path):
    from app.routes import spreadsheet_resources as resource_routes

    service, db = _service(tmp_path)
    _commit(service, db)
    monkeypatch.setattr(resource_routes, "_service", lambda: service)
    monkeypatch.setattr(
        resource_routes,
        "get_settings",
        lambda: type("Settings", (), {"instance_dir": str(tmp_path)})(),
    )
    monkeypatch.setattr(
        resource_routes,
        "get_database_manager",
        lambda *_: type("DB", (), {"execute_query": lambda self, query, params: [{
            "security_level": "public", "source_collection": "parts"
        }]})(),
    )
    monkeypatch.setattr(
        resource_routes,
        "MetadataRepository",
        lambda *_: type("Metadata", (), {"get_user_permissions": lambda self, user_id: None})(),
    )
    try:
        with pytest.raises(HTTPException) as denied:
            await resource_routes.list_document_resources(
                "doc-1", principal={"user_id": "user-1", "is_admin": False}
            )
        assert denied.value.status_code == 403

        response = await resource_routes.list_document_resources(
            "doc-1", principal={"user_id": "admin", "is_admin": True}
        )
        assert response["total"] == 1
        item = response["resources"][0]
        assert item["download_url"] == "/api/spreadsheet-resources/resource-1"
        assert item["sheet_name"] == "부품"
        assert item["linked_record_ids"] == ["sheet-1:row-2"]
        assert "resource_path" not in item
        assert str(service.root) not in json.dumps(response, ensure_ascii=False)
    finally:
        _close(db)
