"""Spreadsheet resource lookup and cleanup."""

# 2026.08.27(sooyeon.choi) 추가 - backend resource 저장 서비스
# 2026.12.16(sooyeon.choi) 삭제 - 파서 staging 수신·commit·rollback·만료 정리, 실행 중 job 표시, 분석 결과 등록·조회.
#   resource를 보내는 것은 docling 스프레드시트 경로뿐이었고(엑셀은 excel_ingest가 사진을 바로 확정 저장),
#   분석 등록 API는 호출하는 곳이 없었다. 확정 resource 조회·삭제·경로 계산만 남긴다.
from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path
from typing import Any

from app.repositories.spreadsheet_resource_repository import SpreadsheetResourceRepository
from app.services.resource_labels import is_displayable, resource_title


_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,160}$")

logger = logging.getLogger(__name__)


class SpreadsheetResourceService:
    def __init__(
        self,
        root: str | Path,
        repository: SpreadsheetResourceRepository,
    ) -> None:
        self.root = Path(root).resolve()
        self.repository = repository
        self.root.mkdir(parents=True, exist_ok=True)

    # 2026.08.27(sooyeon.choi) 수정 - 삭제 실패를 재시도 가능한 상태로 기록한다.
    def delete_document_resources(self, document_id: str) -> str:
        """document resource 파일과 metadata를 삭제하고 결과 상태를 반환한다.

        파일 삭제에 실패하면 metadata를 deleted로 바꾸지 않는다. 남은 resource는
        retry_pending_deletions()가 다시 처리하므로 고아 파일이 남지 않는다.
        """
        self._validate_id("document_id", document_id)
        document_root = self.resolve_relative_path(f"documents/{document_id}")
        if document_root.exists():
            try:
                shutil.rmtree(document_root)
            except OSError as exc:
                logger.error(
                    "[RESOURCE][delete] 재시도 대기 document_id=%s error=%s", document_id, exc
                )
                return "pending"
        self.repository.mark_deleted_by_document(document_id)
        logger.info("[RESOURCE][delete] 완료 document_id=%s", document_id)
        return "deleted"

    # 2026.08.27(sooyeon.choi) 추가 - 실패로 남은 삭제 대상과 고아 디렉터리를 정리한다.
    def retry_pending_deletions(self) -> dict[str, int]:
        retried = 0
        removed_orphans = 0
        for document_id in self.repository.list_documents_pending_deletion():
            if self.delete_document_resources(document_id) == "deleted":
                retried += 1
        documents_root = self.resolve_relative_path("documents")
        if documents_root.exists():
            for directory in documents_root.iterdir():
                if not directory.is_dir() or self.repository.list_by_document(directory.name):
                    continue
                try:
                    shutil.rmtree(directory)
                    removed_orphans += 1
                except OSError as exc:
                    logger.error(
                        "[RESOURCE][orphan] 정리 실패 document_id=%s error=%s", directory.name, exc
                    )
        return {"retried_documents": retried, "removed_orphan_dirs": removed_orphans}

    # 2026.08.27(sooyeon.choi) 추가 - 서버 절대 경로를 노출하지 않는 조회 응답 변환
    def list_document_resources(self, document_id: str) -> list[dict[str, Any]]:
        self._validate_id("document_id", document_id)
        fields = (
            "resource_id", "document_id", "resource_type", "content_hash", "mime_type",
            "file_size", "sheet_id", "sheet_name", "from_cell", "to_cell", "linked_block_id",
            "linked_record_ids", "surrounding_range", "surrounding_text", "status", "created_at",
        )
        # 2026.10.19 추가 - 출처 패널 "연결된 이미지"(UI-05·ANS-03): 답변 사진과 같은 제목·역할·표시 가능 여부
        return [
            {
                **{field: item.get(field) for field in fields},
                "download_url": f"/api/spreadsheet-resources/{item['resource_id']}",
                "title": resource_title(item),
                "role": item.get("role_cd"),
                "step_no": item.get("step_no"),
                "step_title": item.get("step_title"),
                "version_no": item.get("version_no"),
                "in_print_area": None if item.get("in_print_area") is None else bool(item.get("in_print_area")),
                "review_status": item.get("review_status"),
                "displayable": is_displayable(item),
            }
            for item in self.repository.list_by_document(document_id)
        ]

    def resolve_resource(self, resource_id: str) -> tuple[dict[str, Any], Path]:
        self._validate_id("resource_id", resource_id)
        metadata = self.repository.get(resource_id)
        if not metadata or metadata["status"] == "deleted":
            raise FileNotFoundError(resource_id)
        path = self.resolve_relative_path(metadata["resource_path"])
        if not path.is_file():
            raise FileNotFoundError(resource_id)
        return metadata, path

    def usage(self) -> dict[str, int]:
        files = [path for path in self.root.rglob("*") if path.is_file()]
        return {"resource_count": len(files), "disk_bytes": sum(path.stat().st_size for path in files)}

    def resolve_relative_path(self, relative_path: str) -> Path:
        candidate = (self.root / relative_path).resolve()
        try:
            candidate.relative_to(self.root)
        except ValueError as exc:
            raise ValueError("resource path traversal이 감지되었습니다.") from exc
        return candidate

    @staticmethod
    def _validate_id(name: str, value: str) -> None:
        if not _SAFE_ID_RE.fullmatch(value or ""):
            raise ValueError(f"잘못된 {name}입니다.")
