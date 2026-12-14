"""오류 관리(오류 정제 로그) 저장소 — tb_error_code, tb_error_log.

# 2026.12.03(sooyeon.choi) 추가 - 오류 관리 저장·조회·상태 변경·보관 기간 정리
#   - 같은 dedup_key의 처리 중인 행이 있으면 횟수만 올린다(부분 유니크 인덱스 uq_error_log_dedup_open)
#   - 종결·반려된 행은 다시 열지 않는다. 같은 키로 다시 나면 새 행이 생긴다
"""

from __future__ import annotations

import json
from typing import Any, Optional

from app.repositories.database import get_database_manager

# 하루 1행 집계 행이 detail.log_ids에 담는 대표 질의 log_id 최대 개수
MAX_SAMPLE_LOG_IDS = 20

OPEN_STATUSES = ("open", "analyzing", "action", "review", "hold")
FINAL_STATUSES = ("closed", "rejected")

_UPSERT_COLUMNS = """
    INSERT INTO tb_error_log (
        code, sub_code, severity, source_type, source_ref, source_code,
        document_id, version_no, message, detail, dedup_key
    )
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)
    ON CONFLICT (dedup_key) WHERE status NOT IN ('closed', 'rejected')
"""

# 적재·업로드·도면: 마지막 발생 내용으로 갱신
_UPSERT_LATEST = _UPSERT_COLUMNS + """
    DO UPDATE SET
        occurrence_count = tb_error_log.occurrence_count + 1,
        last_seen_at = now(),
        updated_at = now(),
        source_ref = EXCLUDED.source_ref,
        source_code = EXCLUDED.source_code,
        message = EXCLUDED.message,
        detail = tb_error_log.detail || EXCLUDED.detail
    RETURNING error_id
"""

# 하루 1행 집계(질의 장애·음성 서버 오류): 첫 내용 유지, 대표 log_id만 덧붙인다
_UPSERT_AGGREGATE = _UPSERT_COLUMNS + f"""
    DO UPDATE SET
        occurrence_count = tb_error_log.occurrence_count + 1,
        last_seen_at = now(),
        updated_at = now(),
        detail = CASE
            WHEN EXCLUDED.source_ref IS NULL
              OR jsonb_array_length(COALESCE(tb_error_log.detail->'log_ids', '[]'::jsonb)) >= {MAX_SAMPLE_LOG_IDS}
            THEN tb_error_log.detail
            ELSE jsonb_set(tb_error_log.detail, '{{log_ids}}',
                           COALESCE(tb_error_log.detail->'log_ids', '[]'::jsonb) || to_jsonb(EXCLUDED.source_ref))
        END
    RETURNING error_id
"""


class ErrorLogRepository:
    def __init__(self, db=None) -> None:
        self.db = db or get_database_manager()

    # ── 기록 ──────────────────────────────────────────────────────────────────

    def upsert(
        self,
        *,
        code: str,
        sub_code: str,
        severity: Optional[str],
        source_type: str,
        dedup_key: str,
        source_ref: Optional[str] = None,
        source_code: Optional[str] = None,
        document_id: Optional[str] = None,
        version_no: Optional[int] = None,
        message: str = "",
        detail: Optional[dict[str, Any]] = None,
        aggregate: bool = False,
    ) -> Optional[int]:
        detail = dict(detail or {})
        if aggregate and source_ref is not None:
            detail.setdefault("log_ids", [source_ref])
        with self.db.get_connection() as conn:
            row = conn.execute(
                _UPSERT_AGGREGATE if aggregate else _UPSERT_LATEST,
                (
                    code, sub_code, severity, source_type, source_ref, source_code,
                    document_id, version_no, message, json.dumps(detail, ensure_ascii=False), dedup_key,
                ),
            ).fetchone()
        return int(row["error_id"]) if row else None

    # ── 조회 ──────────────────────────────────────────────────────────────────

    def get(self, error_id: int) -> Optional[dict[str, Any]]:
        rows = self.db.execute_query("SELECT * FROM tb_error_log WHERE error_id = %s", (error_id,))
        return _to_dict(rows[0]) if rows else None

    def get_code(self, code: str, sub_code: str) -> Optional[dict[str, Any]]:
        rows = self.db.execute_query(
            "SELECT * FROM tb_error_code WHERE code = %s AND sub_code = %s", (code, sub_code)
        )
        return dict(rows[0]) if rows else None

    def list(
        self,
        *,
        code: Optional[str] = None,
        status: Optional[str] = None,
        days: Optional[int] = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        where, params = [], []
        if code:
            where.append("l.code = %s")
            params.append(code)
        if status:
            where.append("l.status = %s")
            params.append(status)
        if days:
            where.append("l.last_seen_at >= now() - (%s * interval '1 day')")
            params.append(int(days))
        sql = (
            "SELECT l.*, c.name AS code_name FROM tb_error_log l "
            "JOIN tb_error_code c ON c.code = l.code AND c.sub_code = l.sub_code"
            + (" WHERE " + " AND ".join(where) if where else "")
            + " ORDER BY l.last_seen_at DESC, l.error_id DESC LIMIT %s"
        )
        params.append(int(limit))
        return [_to_dict(row) for row in self.db.execute_query(sql, tuple(params))]

    def summary(self, *, start: str, end: str) -> list[dict[str, Any]]:
        """기간(마지막 발생 기준) 안의 코드별·상태별 행 수와 발생 횟수 합계."""
        rows = self.db.execute_query(
            """
            SELECT l.code, c.name AS code_name, l.status,
                   COUNT(*) AS row_count, SUM(l.occurrence_count) AS occurrence_total
            FROM tb_error_log l
            JOIN tb_error_code c ON c.code = l.code AND c.sub_code = '00'
            WHERE l.last_seen_at >= %s::timestamptz AND l.last_seen_at < %s::timestamptz
            GROUP BY l.code, c.name, l.status
            ORDER BY l.code, l.status
            """,
            (start, end),
        )
        return [dict(row) for row in rows]

    def rows_between(self, *, start: str, end: str) -> list[dict[str, Any]]:
        rows = self.db.execute_query(
            """
            SELECT l.error_id, l.code, l.sub_code, c.name AS code_name, l.severity, l.source_type,
                   l.source_ref, l.source_code, l.document_id, l.version_no, l.message,
                   l.occurrence_count, l.first_seen_at, l.last_seen_at, l.status, l.action_note,
                   l.handled_by, l.approved_by, l.approved_at
            FROM tb_error_log l
            JOIN tb_error_code c ON c.code = l.code AND c.sub_code = l.sub_code
            WHERE l.last_seen_at >= %s::timestamptz AND l.last_seen_at < %s::timestamptz
            ORDER BY l.code, l.sub_code, l.last_seen_at
            """,
            (start, end),
        )
        return [dict(row) for row in rows]

    def top_questions(self, *, code: str, sub_code: str, days: int, limit: int) -> list[dict[str, Any]]:
        """근거를 찾지 못한 질문 중 반복 횟수가 많은 순서. 질문 원문은 질의 로그에서 읽어 돌려준다(저장하지 않음)."""
        rows = self.db.execute_query(
            """
            SELECT lower(btrim(q.query_text)) AS question, COUNT(*) AS times,
                   MAX(l.last_seen_at) AS last_seen_at, array_agg(l.error_id ORDER BY l.error_id) AS error_ids
            FROM tb_error_log l
            JOIN tb_query_logs q ON q.log_id::text = l.source_ref
            WHERE l.code = %s AND l.sub_code = %s AND l.status NOT IN ('closed', 'rejected')
              AND l.last_seen_at >= now() - (%s * interval '1 day')
            GROUP BY lower(btrim(q.query_text))
            ORDER BY times DESC, last_seen_at DESC
            LIMIT %s
            """,
            (code, sub_code, int(days), int(limit)),
        )
        return [dict(row) for row in rows]

    def user_role(self, user_id: str) -> Optional[str]:
        rows = self.db.execute_query(
            "SELECT role FROM tb_users WHERE user_id = %s AND is_active = TRUE", (user_id,)
        )
        return rows[0]["role"] if rows else None

    # ── 상태 변경 ──────────────────────────────────────────────────────────────

    def update_status(
        self,
        error_id: int,
        *,
        status: str,
        actor: str,
        note: Optional[str],
        approved: bool = False,
    ) -> int:
        approved_sql = ", approved_by = %s, approved_at = now()" if approved else ""
        params: list[Any] = [status, actor, note]
        if approved:
            params.append(actor)
        params.append(error_id)
        return self.db.execute_update(
            f"""
            UPDATE tb_error_log
            SET status = %s, handled_by = %s,
                action_note = COALESCE(%s::text, action_note),
                updated_at = now(){approved_sql}
            WHERE error_id = %s AND status NOT IN ('closed', 'rejected')
            """,
            tuple(params),
        )

    def reclassify(self, error_id: int, *, code: str, sub_code: str, severity: Optional[str], actor: str,
                   previous: dict[str, str]) -> int:
        return self.db.execute_update(
            """
            UPDATE tb_error_log
            SET code = %s, sub_code = %s, severity = %s, handled_by = %s, updated_at = now(),
                detail = detail || jsonb_build_object('reclassified_from', %s::jsonb)
            WHERE error_id = %s AND code = 'E99' AND status NOT IN ('closed', 'rejected')
            """,
            (code, sub_code, severity, actor, json.dumps(previous), error_id),
        )

    # ── 보관 기간 정리 (설계 6절) ───────────────────────────────────────────────

    def purge_expired(self, *, retention_days: int, detail_retention_days: int) -> tuple[int, int]:
        """종결·반려 후 retention_days가 지난 행을 지우고, detail_retention_days가 지난 행의 detail을 비운다."""
        with self.db.get_connection() as conn:
            deleted = conn.execute(
                """
                DELETE FROM tb_error_log
                WHERE status IN ('closed', 'rejected')
                  AND COALESCE(approved_at, updated_at) < now() - (%s * interval '1 day')
                """,
                (int(retention_days),),
            ).rowcount
            cleared = conn.execute(
                """
                UPDATE tb_error_log SET detail = '{}'::jsonb
                WHERE detail <> '{}'::jsonb AND last_seen_at < now() - (%s * interval '1 day')
                """,
                (int(detail_retention_days),),
            ).rowcount
        return deleted, cleared


def _to_dict(row) -> dict[str, Any]:
    item = dict(row)
    if isinstance(item.get("detail"), str):
        try:
            item["detail"] = json.loads(item["detail"])
        except ValueError:
            pass
    return item
