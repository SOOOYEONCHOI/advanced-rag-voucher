"""
Database initialization script (개발 환경).

PostgreSQL에 ``alembic upgrade head``를 실행한다.
dev 이미지 CMD(``python init_database.py && uvicorn …``)가 기동 시 호출한다.
운영 이미지는 이 스크립트를 실행하지 않고, 앱 기동 시 스키마 버전만 확인한다(N-10).
관리자 계정은 ``python scripts/create_admin.py``로 만든다(고정 관리자 시드 없음).
2026.10.20 추가 - DEV_BOOTSTRAP_ADMIN=true(dev compose만)이면 upgrade 후 활성 관리자가 없을 때
``ADMIN_PASSWORD``로 관리자를 자동 생성한다(D-19). 실패해도 기동은 계속한다.
2026.12.01(sooyeon.choi) 추가 - DEV_RESET_QDRANT_ON_FRESH_DB=true(dev compose만)이고 upgrade 전 DB가 비어 있었으면
DB에 등록되지 않은 Qdrant 데이터(컬렉션·문서 포인트)를 지운다(app/services/qdrant_unregistered_cleanup.py). 실패해도 기동은 계속한다.
"""

import os
import sys
from pathlib import Path

# Add app directory to path
sys.path.insert(0, str(Path(__file__).parent))

import logging

from app.utils.log import configure_logging
from app.repositories.database import (
    alembic_head,
    close_database_manager,
    get_database_manager,
    initialize_database,
)

configure_logging()
logger = logging.getLogger("init_database")


def _env_on(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes")


# 2026.12.01(sooyeon.choi) 추가 - 빈 DB로 기동했으면 Qdrant 미등록 데이터 정리(기본 꺼짐 = 기존 동작)
def _reset_qdrant_unregistered(manager) -> None:
    from qdrant_client import QdrantClient

    from app.core.config import get_settings
    from app.services.qdrant_unregistered_cleanup import cleanup_unregistered

    settings = get_settings()
    client = QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port)
    result, plan, message = cleanup_unregistered(manager, client, apply=True)
    log = logger.warning if result == "refused" else logger.info
    log("event=startup.qdrant_reset status=%s detail=%r", result, message)
    for line in plan.describe() if plan and result == "applied" else []:
        logger.info("event=startup.qdrant_reset status=applied detail=%r", line)


if __name__ == "__main__":
    reset_qdrant = _env_on("DEV_RESET_QDRANT_ON_FRESH_DB")
    fresh_db = False
    if reset_qdrant:
        from app.services.qdrant_unregistered_cleanup import is_fresh_database

        try:
            fresh_db = is_fresh_database(get_database_manager())
        except Exception as exc:
            logger.warning("event=startup.qdrant_reset status=skipped reason=fresh_db_check_failed error=%s", exc)
    manager = initialize_database()
    logger.info("event=startup.migrate status=completed revision=%s", alembic_head())
    # 2026.10.20(sooyeon.choi) 수정 - dev 관리자 자동 생성. 기본값 꺼짐 = 기존 동작
    if os.environ.get("DEV_BOOTSTRAP_ADMIN", "").strip().lower() in ("1", "true", "yes"):
        from app.services.admin_bootstrap import ensure_dev_admin

        try:
            result, message = ensure_dev_admin(
                manager,
                os.environ.get("DEV_BOOTSTRAP_ADMIN_ID", "").strip() or "admin",
                "관리자",
                os.environ.get("ADMIN_PASSWORD"),
            )
            if result in ("created", "skipped_admin_exists"):
                logger.info("event=startup.dev_admin status=%s detail=%r", result, message)
            else:
                logger.warning("event=startup.dev_admin status=%s detail=%r", result, message)
        except Exception as exc:
            logger.warning("event=startup.dev_admin status=failed error=%s", exc)
    if fresh_db:
        try:
            _reset_qdrant_unregistered(manager)
        except Exception as exc:
            logger.warning("event=startup.qdrant_reset status=failed error=%s", exc)
    close_database_manager()
