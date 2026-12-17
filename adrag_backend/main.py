import asyncio
import logging
import time
from contextlib import asynccontextmanager

from app.utils.log import configure_logging

configure_logging()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import find_ignored_env_keys, get_settings
from app.core.http import close_shared_async_client
from app.routes.chat import router as chat_router
from app.routes.collections import router as collections_router
from app.routes.ingest import router as ingest_router
from app.routes.drawings import router as drawings_router
from app.routes.parse import router as parse_router
from app.routes.query import router as query_router
from app.routes.voice import router as voice_router
from app.routes.auth import router as auth_router
from app.routes.user_permissions import router as user_permissions_router
from app.routes.models import router as models_router
from app.routes.user_settings import router as user_settings_router
from app.routes.ui_settings import router as ui_settings_router
from app.routes.admin_stats import router as admin_stats_router
from app.routes.user_stats import router as user_stats_router
from app.routes.admin_departments import router as admin_departments_router
from app.routes.manager_members import router as manager_members_router
from app.routes.admin_users import router as admin_users_router
from app.routes.admin_settings import router as admin_settings_router
from app.routes.admin_query_logs import router as admin_query_logs_router
from app.routes.evaluation import router as eval_router
from app.routes.eval_batch import router as eval_batch_router
from app.routes.spreadsheet_resources import router as spreadsheet_resources_router
from app.repositories.metadata_repository import MetadataRepository
from app.utils.kiwi_tokenizer import get_kiwi
from app.services.ingest_jobs import get_ingest_job_manager
from app.repositories.database import close_database_manager, ensure_schema_ready
from app.repositories.spreadsheet_resource_repository import SpreadsheetResourceRepository
from app.services.spreadsheet_resource_service import SpreadsheetResourceService
from app.services.dependency_health import get_dependency_monitor
from app.utils.log.middleware import RequestIdMiddleware
from pathlib import Path

logger = logging.getLogger(__name__)

settings = get_settings()

_SESSION_CLEANUP_INTERVAL_SECONDS = 60 * 60 * 24


def _cleanup_spreadsheet_resources() -> None:
    """삭제 실패 resource 재시도와 resource 저장소 사용량 기록."""
    started = time.perf_counter()
    root = Path(settings.resource_storage_root)
    if not root.is_absolute():
        root = Path(__file__).resolve().parent / root
    service = SpreadsheetResourceService(root, SpreadsheetResourceRepository())
    deletion = service.retry_pending_deletions()
    usage = service.usage()
    logger.info(
        "event=scheduler.resource_cleanup status=completed retried_deletions=%s "
        "removed_orphan_dirs=%s resource_count=%s disk_bytes=%s elapsed_ms=%s",
        deletion["retried_documents"],
        deletion["removed_orphan_dirs"],
        usage["resource_count"],
        usage["disk_bytes"],
        int((time.perf_counter() - started) * 1000),
    )


# 최신본 변경 후 지우지 못한 이전 버전 Qdrant 포인트를 다시 정리한다.
#   정리 전에도 검색 제외 조건(version_visibility)이 가리므로 검색에는 나오지 않는다.
def _purge_inactive_version_points() -> None:
    from app.repositories.ingest_record_repository import IngestRecordRepository
    from app.repositories.vector_repository import VectorRepository

    # 이전 버전 복원: 보존이 켜져 있으면 정리하지 않는다.
    #   꺼져 있어도 봉인된(available) 정상 버전은 대상에서 빠진다(documents_needing_purge) — 설정 OFF로 보존 데이터를 지우지 않음
    if getattr(settings, "document_version_vector_retention_enabled", False):
        return
    repo = IngestRecordRepository()
    targets = repo.documents_needing_purge()
    if not targets:
        return
    vector_repo = VectorRepository(
        host=settings.qdrant_host, port=settings.qdrant_port,
        sparse_encoder_type=settings.sparse_encoder_type, kiwi_bm25_vector_name=settings.kiwi_bm25_vector_name,
    )
    purged = 0
    for document_id, active_version, collection in targets:
        if vector_repo.delete_document_version_points(document_id, collection, keep_version_no=active_version):
            purged += repo.mark_inactive_versions_purged(document_id)
    logger.info("event=scheduler.version_purge status=completed documents=%s versions=%s", len(targets), purged)


# 기동 시 DB와 Qdrant 비교: DB에 없는(또는 삭제 표시된) 문서·대화 주제 데이터 건수만 경고한다.
#   읽기만 하고 지우지 않는다(정리는 scripts/cleanup_qdrant_unregistered.py). 실패해도 기동과 무관(QDRANT_STARTUP_CONSISTENCY_CHECK)
def _check_qdrant_consistency() -> None:
    from qdrant_client import QdrantClient

    from app.repositories.database import get_database_manager
    from app.services.qdrant_unregistered_cleanup import plan_for

    try:
        plan = plan_for(get_database_manager(), QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port))
    except Exception as exc:
        logger.warning("event=startup.qdrant_consistency status=failed error=%s", exc)
        return
    if plan.is_empty:
        logger.info("event=startup.qdrant_consistency status=ok")
        return
    points = sum(sum(docs.values()) for docs in plan.unregistered_points.values())
    logger.warning(
        "event=startup.qdrant_consistency status=mismatch collections=%d documents=%d points=%d "
        "detail='DB에 없는 Qdrant 데이터(적재 중인 문서가 섞여 있을 수 있음). scripts/cleanup_qdrant_unregistered.py로 확인'",
        len(plan.drop_collections), sum(len(d) for d in plan.unregistered_points.values()), points,
    )


async def _session_cleanup_loop() -> None:
    """만료된 세션 컨텍스트를 매 24시간마다 삭제하는 백그라운드 태스크."""
    while True:
        try:
            await asyncio.sleep(_SESSION_CLEANUP_INTERVAL_SECONDS)
            repo = MetadataRepository()
            deleted = repo.delete_expired_query_contexts()
            logger.info("event=scheduler.session_cleanup status=completed deleted=%s", deleted)
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("event=scheduler.session_cleanup status=failed")


async def _resource_cleanup_loop() -> None:
    """만료된 spreadsheet resource를 설정된 주기로 정리한다."""
    while True:
        try:
            await asyncio.sleep(settings.resource_cleanup_interval_seconds)
            await asyncio.to_thread(_cleanup_spreadsheet_resources)
            await asyncio.to_thread(_purge_inactive_version_points)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("event=scheduler.resource_cleanup status=failed")


# 오류 관리 보관 기간 정리(기동 직후 1회, 이후 24시간마다). ERROR_LOG_ENABLED일 때만
async def _error_log_cleanup_loop() -> None:
    from app.services.error_log_service import get_error_log_service

    while True:
        try:
            await asyncio.to_thread(get_error_log_service().purge_expired)
            await asyncio.sleep(24 * 60 * 60)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("event=scheduler.error_log_purge status=failed")
            await asyncio.sleep(24 * 60 * 60)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """앱 시작 시 백그라운드 정리 태스크를 시작하고, 종료 시 취소한다."""
    started = time.perf_counter()
    # DB 스키마가 Alembic head가 아니면 기동하지 않는다(자동 변경 없음)
    revision = await asyncio.to_thread(ensure_schema_ready)
    logger.info("event=startup.schema status=ok revision=%s", revision)
    # 외부 서버 점검: 실패해도 기동은 계속하고, 대상별 1줄씩 남긴다
    dependency_results = await get_dependency_monitor().check_all(settings)
    # 읽지 않는 설정 키(내부 기본값·삭제 키)가 환경 변수·.env 에 남아 있으면 키 이름만 경고
    ignored_keys = find_ignored_env_keys()
    if ignored_keys:
        logger.warning(
            "event=config.ignored_keys status=warning count=%d keys=%s detail='.env 에서 지워도 됨'",
            len(ignored_keys), ",".join(ignored_keys),
        )
    # Kiwi 워밍업: 첫 요청 시 초기화로 발생하는 ~2100ms 지연 방지
    await asyncio.to_thread(get_kiwi)
    # 한자 차단 토큰 목록 워밍업(첫 질문에서 토크나이저 전체를 훑는 지연 방지)
    if settings.answer_cjk_guard_enabled and settings.answer_cjk_tokenizer_path:
        try:
            from app.utils.cjk_guard import load_cjk_tokens
            await asyncio.to_thread(load_cjk_tokens, settings.answer_cjk_tokenizer_path)
        except Exception as exc:
            logger.warning(
                "event=startup.warmup target=cjk_tokens status=failed error=%s detail='생성 단계 한자 차단 없이 진행'", exc
            )
    await asyncio.to_thread(_cleanup_spreadsheet_resources)
    cleanup_task = asyncio.create_task(_session_cleanup_loop())
    resource_cleanup_task = asyncio.create_task(_resource_cleanup_loop())
    error_log_cleanup_task = (
        asyncio.create_task(_error_log_cleanup_loop()) if getattr(settings, "error_log_enabled", False) else None
    )
    await get_ingest_job_manager().start()
    # DB·Qdrant 불일치 경고(백그라운드, 기동을 늦추지 않음). 참조를 잡아 두어야 작업이 중간에 사라지지 않는다
    consistency_task = (
        asyncio.create_task(asyncio.to_thread(_check_qdrant_consistency))
        if getattr(settings, "qdrant_startup_consistency_check", True) else None
    )
    try:
        from app.repositories.evaluation_repository import EvalRepository
        orphaned = EvalRepository().mark_orphan_runs_failed()
        if orphaned:
            logger.info("event=eval.recover target=run status=completed failed=%s", orphaned)
    except Exception as exc:
        logger.warning("event=eval.recover target=run status=failed error=%s", exc)
    # 일괄 질의: 재기동 전 running 작업은 failed(완료분 보존), 대기 작업은 이어서 실행
    if settings.eval_batch_query_enabled:
        try:
            from app.evaluation.batch import runner as eval_batch_runner
            from app.repositories.eval_batch_repository import EvalBatchRepository
            interrupted = EvalBatchRepository().mark_interrupted_jobs_failed()
            if interrupted:
                logger.info("event=eval.recover target=batch_job status=completed failed=%s", interrupted)
            eval_batch_runner.kick()
        except Exception as exc:
            logger.warning("event=eval.recover target=batch_job status=failed error=%s", exc)
    statuses = list(dependency_results.values())
    logger.info(
        "event=startup status=completed dependencies_ok=%s dependencies_failed=%s dependencies_disabled=%s elapsed_ms=%s",
        statuses.count("ok"), statuses.count("down"), statuses.count("disabled"),
        int((time.perf_counter() - started) * 1000),
    )
    try:
        yield
    finally:
        cleanup_task.cancel()
        resource_cleanup_task.cancel()
        try:
            await cleanup_task
        except asyncio.CancelledError:
            pass
        try:
            await resource_cleanup_task
        except asyncio.CancelledError:
            pass
        if error_log_cleanup_task is not None:
            error_log_cleanup_task.cancel()
            try:
                await error_log_cleanup_task
            except asyncio.CancelledError:
                pass
        await close_shared_async_client()
        await get_ingest_job_manager().stop()
        close_database_manager()
        logger.info("event=shutdown status=completed")


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Production-ready RAG system with multi-format document ingestion and hybrid retrieval",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins.split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestIdMiddleware)

# ── API 라우터 등록 ──────────────────────────────────────
app.include_router(chat_router, prefix="/api")
app.include_router(collections_router, prefix="/api")
app.include_router(ingest_router, prefix="/api")
app.include_router(drawings_router, prefix="/api")
app.include_router(parse_router, prefix="/api")
app.include_router(query_router, prefix="/api")
app.include_router(voice_router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(user_permissions_router, prefix="/api")
app.include_router(models_router, prefix="/api")
app.include_router(user_settings_router, prefix="/api")
app.include_router(ui_settings_router, prefix="/api")
app.include_router(admin_stats_router, prefix="/api")
app.include_router(user_stats_router, prefix="/api")
# admin_departments_router보다 admin_users_router를 먼저 등록하여 /admin/summary 경로 우선순위 확보
app.include_router(admin_departments_router, prefix="/api")
app.include_router(admin_users_router, prefix="/api")
app.include_router(manager_members_router, prefix="/api")
app.include_router(admin_settings_router, prefix="/api")
app.include_router(admin_query_logs_router, prefix="/api")
app.include_router(eval_router, prefix="/api")
app.include_router(eval_batch_router, prefix="/api")
# internal upload는 /api prefix 없이 정본 경로 사용
app.include_router(spreadsheet_resources_router)


@app.get("/")
async def root():
    return {"message": "Advanced RAG Framework API", "status": "running"}


@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": "backend"}


@app.get("/api/health")
async def api_health_check():
    """외부 서버 상태. 필수 대상(PostgreSQL·Qdrant·임베딩·LLM) 중 하나라도 장애면 503."""
    monitor = get_dependency_monitor()
    await monitor.recheck_down(settings)
    down = monitor.required_down()
    body = {"status": "unhealthy" if down else "healthy", "dependencies": monitor.snapshot()}
    return JSONResponse(body, status_code=503 if down else 200)
