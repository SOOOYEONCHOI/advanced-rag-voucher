"""로그인 감사 이력 저장소."""

import logging
from typing import Optional

from app.repositories.database import get_database_manager

logger = logging.getLogger(__name__)


class LoginHistoryRepository:
    """로그인 성공·실패 감사 행을 저장한다.

        감사 기록은 최선 노력 방식이다. 실패해도 로그만 남기고 인증을 막지 않는다.
    """

    def __init__(self):
        self.db = get_database_manager()

    def record(
        self,
        *,
        attempted_user_id: str,
        user_id: Optional[str] = None,
        user_role: Optional[str] = None,
        department_snapshot: Optional[str] = None,
        success: bool,
        failure_reason: Optional[str] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
        auth_session_id: Optional[str] = None,
    ) -> None:
        try:
            self.db.execute_update(
                """
                INSERT INTO tb_login_history (
                    attempted_user_id,
                    user_id,
                    user_role,
                    department_snapshot,
                    success,
                    failure_reason,
                    ip_address,
                    user_agent,
                    auth_session_id
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    attempted_user_id,
                    user_id,
                    user_role,
                    department_snapshot,
                    bool(success),
                    failure_reason,
                    ip_address,
                    user_agent,
                    auth_session_id,
                ),
            )
        except Exception:
            logger.exception("event=auth.login_history status=failed user=%s", attempted_user_id)
