# 2026.12.03(woojin.jung) 추가 - 질의 로그 조회 · 피드백 보기 · 엑셀 다운로드 (관리자 · 부서 운영관리자)
#   목업: adrag_frontend/docs/admin_UI-질의로그_피드백_20261203.html
#   - 관리자: 전체 / 부서 운영관리자: 질의한 사용자의 "현재" 소속 부서(tb_users.department_id)가 자기 부서인 것만
#   - 시험용 일괄 질의(input_mode = 'batch_eval')는 통계와 같이 제외
"""질의 로그 조회 전용 Repository (tb_query_logs 읽기)."""

import json
from typing import Any, Dict, List, Optional, Tuple

from app.repositories.database import get_database_manager

FEEDBACK_FILTERS = ("like", "dislike", "comment", "none")

_FROM = """
    FROM tb_query_logs l
    JOIN tb_users u ON u.user_id = l.user_id
    LEFT JOIN tb_departments d ON d.department_id = u.department_id
"""

_COLUMNS = """
    l.log_id, l.created_at, l.user_id, u.user_name, d.department_name,
    l.collection_id, l.collection_name_snapshot, l.query_text, l.answer_text,
    l.outcome_code, l.response_time_s, l.model_id,
    l.feedback, l.feedback_reasons, l.feedback_comment, l.feedback_at,
    l.guardrail_intent, l.guardrail_route, l.guardrail_reason
"""
# 2026.12.09(sooyeon.choi) 수정 - 가드레일 판별 기록 컬럼 조회 추가(0017)


def _feedback_label(value: Optional[int]) -> Optional[str]:
    return "like" if value == 1 else "dislike" if value == 0 else None


def _row_to_item(r) -> Dict[str, Any]:
    return {
        "log_id": r["log_id"],
        "created_at": r["created_at"],
        "user_id": r["user_id"],
        "user_name": r["user_name"] or "",
        "department_name": r["department_name"] or "",
        "collection_id": r["collection_id"],
        "collection_name": r["collection_name_snapshot"] or "",
        "query_text": r["query_text"],
        "answer_text": r["answer_text"] or "",
        "outcome_code": r["outcome_code"],
        "response_time_s": r["response_time_s"],
        "model_id": r["model_id"] or "",
        "feedback": _feedback_label(r["feedback"]),
        "feedback_reasons": json.loads(r["feedback_reasons"]) if r["feedback_reasons"] else [],
        "feedback_comment": r["feedback_comment"] or "",
        "feedback_at": r["feedback_at"],
        # 2026.12.09(sooyeon.choi) 추가 - 가드레일 판별 기록(인사 응답 구분 B-2)
        "guardrail_intent": r["guardrail_intent"],
        "guardrail_route": r["guardrail_route"],
        "guardrail_reason": r["guardrail_reason"],
    }


class QueryLogAdminRepository:
    def __init__(self):
        self.db = get_database_manager()

    @staticmethod
    def build_where(
        *,
        start: str,
        end: str,
        department_id: Optional[str] = None,
        collection_id: Optional[int] = None,
        feedback: Optional[str] = None,
        search: Optional[str] = None,
    ) -> Tuple[str, list]:
        """start 이상 end 미만(KST ISO 문자열). department_id 는 호출하는 쪽에서 권한 범위를 강제한다."""
        cond = ["l.created_at >= %s", "l.created_at < %s", "l.input_mode <> 'batch_eval'"]
        params: list = [start, end]
        if department_id:
            cond.append("u.department_id = %s")
            params.append(department_id)
        if collection_id is not None:
            cond.append("l.collection_id = %s")
            params.append(collection_id)
        if feedback == "like":
            cond.append("l.feedback = 1")
        elif feedback == "dislike":
            cond.append("l.feedback = 0")
        elif feedback == "comment":
            cond.append("COALESCE(l.feedback_comment, '') <> ''")
        elif feedback == "none":
            cond.append("l.feedback IS NULL")
        if search:
            cond.append("(l.user_id ILIKE %s OR u.user_name ILIKE %s OR l.query_text ILIKE %s)")
            params += [f"%{search}%"] * 3
        return "WHERE " + " AND ".join(cond), params

    def summary(self, where: str, params: list) -> Dict[str, int]:
        rows = self.db.execute_query(
            f"""
            SELECT COUNT(*) AS total,
                   COUNT(DISTINCT l.user_id) AS users,
                   COUNT(l.feedback) AS responded,
                   COUNT(*) FILTER (WHERE l.feedback = 1) AS likes,
                   COUNT(*) FILTER (WHERE l.feedback = 0) AS dislikes,
                   COUNT(*) FILTER (WHERE COALESCE(l.feedback_comment, '') <> '') AS comments
            {_FROM} {where}
            """,
            tuple(params),
        )
        r = rows[0]
        return {key: int(r[key] or 0) for key in ("total", "users", "responded", "likes", "dislikes", "comments")}

    def count(self, where: str, params: list) -> int:
        rows = self.db.execute_query(f"SELECT COUNT(*) AS cnt {_FROM} {where}", tuple(params))
        return int(rows[0]["cnt"])

    def fetch_page(self, where: str, params: list, limit: int, offset: int = 0) -> List[Dict[str, Any]]:
        rows = self.db.execute_query(
            f"SELECT {_COLUMNS} {_FROM} {where} ORDER BY l.created_at DESC, l.log_id DESC LIMIT %s OFFSET %s",
            tuple(params) + (limit, offset),
        )
        return [_row_to_item(r) for r in rows]

    def departments(self, department_id: Optional[str] = None) -> List[Dict[str, str]]:
        sql = "SELECT department_id, department_name FROM tb_departments"
        params: tuple = ()
        if department_id:
            sql += " WHERE department_id = %s"
            params = (department_id,)
        rows = self.db.execute_query(sql + " ORDER BY department_name", params)
        return [{"id": r["department_id"], "name": r["department_name"]} for r in rows]

    def collections(self, department_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """질의 기록이 있는 대화 주제(현재 이름). 운영관리자는 자기 부서 사용자가 질의한 주제만."""
        sql = f"""
            SELECT DISTINCT c.collection_id, c.display_name
            {_FROM}
            JOIN tb_collections c ON c.collection_id = l.collection_id
            WHERE l.input_mode <> 'batch_eval'
        """
        params: tuple = ()
        if department_id:
            sql += " AND u.department_id = %s"
            params = (department_id,)
        rows = self.db.execute_query(sql + " ORDER BY c.display_name", params)
        return [{"id": r["collection_id"], "name": r["display_name"]} for r in rows]
