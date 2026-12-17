"""스프레드시트 resource 메타데이터 저장소."""

from __future__ import annotations

import json
from typing import Any

from app.repositories.database import DatabaseManager, get_database_manager


class SpreadsheetResourceRepository:
    def __init__(self, db: DatabaseManager | None = None) -> None:
        self.db = db or get_database_manager()

    def get(self, resource_id: str) -> dict[str, Any] | None:
        rows = self.db.execute_query(
            "SELECT * FROM tb_spreadsheet_resources WHERE resource_id=%s",
            (resource_id,),
        )
        if not rows:
            return None
        return self._decode(dict(rows[0]))

    def list_by_document(self, document_id: str, include_deleted: bool = False) -> list[dict[str, Any]]:
        query = "SELECT * FROM tb_spreadsheet_resources WHERE document_id=%s"
        if not include_deleted:
            query += " AND status!='deleted'"
        return [self._decode(dict(row)) for row in self.db.execute_query(query, (document_id,))]

    # 삭제된 document에 남아 있는 재시도 대상 조회
    def list_documents_pending_deletion(self) -> list[str]:
        rows = self.db.execute_query(
            """SELECT DISTINCT r.document_id
               FROM tb_spreadsheet_resources r
               LEFT JOIN tb_documents d ON d.document_id = r.document_id
               WHERE r.status != 'deleted'
                 AND (d.document_id IS NULL OR d.deleted_at IS NOT NULL)""",
        )
        return [dict(row)["document_id"] for row in rows]

    def mark_deleted_by_document(self, document_id: str) -> None:
        self.db.execute_update(
            """UPDATE tb_spreadsheet_resources
               SET status='deleted', updated_at=CURRENT_TIMESTAMP WHERE document_id=%s""",
            (document_id,),
        )

    @staticmethod
    def _decode(item: dict[str, Any]) -> dict[str, Any]:
        item["linked_record_ids"] = json.loads(item.get("linked_record_ids") or "[]")
        return item
