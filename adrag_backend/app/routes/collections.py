"""
컬렉션 관리 API 엔드포인트.

컬렉션 CRUD 및 목록 조회를 제공한다.
"""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

import logging
from app.services.collection_service import (
    CollectionDeletionConflict,
    CollectionService,
)
from app.services.start_question_service import StartQuestionService
from app.repositories.collection_repository import CollectionRepository
from app.repositories.department_repository import DepartmentRepository
from app.repositories.vector_repository import VectorRepository
from app.repositories.database import get_database_manager
from app.core.config import get_settings
from app.utils.datetime import format_kst_datetime
from app.utils.security import (
    can_manage_department,
    get_current_principal,
    is_manager,
    require_content_manager,
    require_department_manager,
    require_department_scope,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/collections", tags=["collections"])


class CollectionCreateRequest(BaseModel):
    name: str
    description: str = ""
    # 컬렉션 대화 주제 (부서 허용 주제 중 하나)
    topic_name: Optional[str] = None


class CollectionUpdateRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None


class CollectionConfigResponse(BaseModel):
    collection_id: int
    collection_name: str   # 표시명 (display_name 매핑)
    collection_desc: str   # 설명 (description 매핑)
    qdrant_name: str = ""
    qdrant_exists: bool = False
    document_count: int = 0
    created_by: str = ""
    owned_by_me: bool = False
    can_update: bool = False
    can_delete: bool = False
    other_user_document_count: int = 0
    created_at: str
    updated_at: str


class CollectionListResponse(BaseModel):
    collections: List[CollectionConfigResponse]
    total: int


# 채팅 시작 화면 질문 저장 요청 (개수·길이 상세 검증은 StartQuestionService)
class StartQuestionSettingsRequest(BaseModel):
    recommended: List[str] = Field(default_factory=list, max_length=20)
    hidden: List[str] = Field(default_factory=list, max_length=100)


# 컬렉션 수정·삭제 권한 검증: 소속 부서 운영관리자 또는 관리자
def _require_collection_manager(
    collection_id: int,
    principal: dict,
    repo: CollectionRepository,
    read_only: bool = False,
):
    collection = repo.get_by_id(collection_id)
    if collection is None:
        raise HTTPException(status_code=404, detail="대화 주제를 찾을 수 없습니다.")
    # 조회는 비활성 부서 운영관리자도 허용(읽기 전용)
    if read_only:
        require_department_scope(principal, collection.department_id)
    else:
        require_department_manager(principal, collection.department_id)
    return collection


@router.post("", status_code=201, response_model=CollectionConfigResponse)
async def create_collection(
    request: CollectionCreateRequest,
    principal: dict = Depends(get_current_principal),
):
    """컬렉션을 생성한다.

        컬렉션 권한은 topic 기반으로 자동 결정된다. topic_name이 주어지면 effective_topics 범위 내인지 검증한다.
    """
    # 대화 주제 생성은 부서 운영관리자(또는 관리자)만
    require_content_manager(principal)
    try:
        topic_name = request.topic_name or None
        department_id: Optional[str] = None
        department_name = ""

        if principal["user_id"]:
            db = get_database_manager()
            user_rows = db.execute_query(
                "SELECT department_id, department_name FROM tb_users WHERE user_id = %s",
                (principal["user_id"],),
            )
            if user_rows and user_rows[0]["department_id"]:
                department_id = user_rows[0]["department_id"]
                department_name = user_rows[0]["department_name"] or ""

        service = CollectionService()
        config = service.create_collection(
            name=request.name,
            description=request.description,
            created_by=principal["user_id"],
            topic_name=topic_name,
            department_id=department_id,
            department_name=department_name,
        )

        # 비관리자가 topic_name을 지정한 경우 부서 allowed_topics에 자동 반영
        if topic_name and department_id and not principal.get("is_admin"):
            dept_repo = DepartmentRepository()
            dept = dept_repo.get_by_id(department_id)
            if dept and topic_name not in dept["allowed_topics"]:
                dept_repo.update(
                    department_id=department_id,
                    allowed_topics=dept["allowed_topics"] + [topic_name],
                )
                logger.info("event=department.topic_add status=completed department_id=%s topic=%s", department_id, topic_name)

        logger.info("event=collection.create status=completed collection=%s topic=%s user_id=%s", config.display_name, topic_name, principal["user_id"])

        return CollectionConfigResponse(
            collection_id=config.collection_id,
            collection_name=config.display_name,
            collection_desc=config.description,
            qdrant_name=config.qdrant_name,
            qdrant_exists=True,
            document_count=0,
            created_by=config.created_by or "",
            owned_by_me=True,
            can_update=True,
            can_delete=True,
            created_at=format_kst_datetime(config.created_at),
            updated_at=format_kst_datetime(config.updated_at),
        )
    except HTTPException:
        raise
    except ValueError as e:
        msg = str(e)
        if "유효한 컬렉션 이름을 입력해주세요" in msg:
            raise HTTPException(status_code=400, detail=msg)
        elif "최대" in msg and "등록 가능합니다" in msg:
            raise HTTPException(status_code=400, detail=msg)
        elif "이미 등록된 컬렉션 이름입니다" in msg:
            raise HTTPException(status_code=409, detail=msg)
        # Qdrant 남은 데이터로 생성 거부
        elif "데이터" in msg and "남아 있어" in msg:
            raise HTTPException(status_code=409, detail=msg)
        raise HTTPException(status_code=400, detail=msg)
    except Exception as e:
        logger.exception("event=collection.create status=failed error=%s", e)
        raise HTTPException(status_code=503, detail="벡터 데이터베이스 연결에 실패했습니다")


@router.get("", response_model=CollectionListResponse)
async def list_collections(
    include_all: bool = Query(False, description="True면 사용자 필터 없이 전체 반환"),
    principal: dict = Depends(get_current_principal),
):
    """등록된 컬렉션 목록을 조회한다."""
    try:
        settings = get_settings()
        repo = CollectionRepository()

        # 일반 사용자는 실질 접근 컬렉션만 조회
        if principal.get("is_admin"):
            collections = repo.get_all() if include_all else repo.get_by_owner(principal["user_id"])
        # 부서 운영관리자는 자기 부서 대화 주제 전체(관리 대상)
        elif is_manager(principal) and not include_all:
            collections = repo.get_by_department(principal["department_id"])
        else:
            if include_all:
                raise HTTPException(
                    status_code=403,
                    detail="전체 대화 주제 조회 권한이 없습니다.",
                )
            collections = repo.get_accessible_by_user(principal["user_id"])

        db = get_database_manager()
        qdrant_names = set(VectorRepository(
            host=settings.qdrant_host,
            port=settings.qdrant_port,
        ).list_collections())

        result: List[CollectionConfigResponse] = []
        for col in collections:
            # tb_collections와 실제 Qdrant 컬렉션 교집합만 노출
            if col.qdrant_name not in qdrant_names:
                logger.warning(
                    "event=collection.list status=missing_in_qdrant collection_id=%s qdrant_name=%s",
                    col.collection_id,
                    col.qdrant_name,
                )
                continue
            document_count = 0
            other_user_document_count = 0
            try:
                rows = db.execute_query(
                    """
                    SELECT COUNT(*) AS document_count,
                           SUM(CASE
                               WHEN uploaded_by IS NULL OR uploaded_by <> %s THEN 1
                               ELSE 0
                           END) AS other_user_document_count
                    FROM tb_documents
                    WHERE collection_id = %s AND deleted_at IS NULL
                    """,
                    (principal["user_id"], col.collection_id),
                )
                if rows:
                    document_count = rows[0]["document_count"]
                    other_user_document_count = rows[0]["other_user_document_count"] or 0
            except Exception:
                pass
            owned_by_me = col.created_by == principal["user_id"]
            # 수정·삭제 권한은 부서 기준
            can_manage = can_manage_department(principal, col.department_id)
            result.append(CollectionConfigResponse(
                collection_id=col.collection_id,
                collection_name=col.display_name,
                collection_desc=col.description,
                qdrant_name=col.qdrant_name,
                qdrant_exists=True,
                document_count=document_count,
                created_by=col.created_by or "",
                owned_by_me=owned_by_me,
                can_update=can_manage,
                can_delete=can_manage,
                other_user_document_count=other_user_document_count,
                created_at=format_kst_datetime(col.created_at),
                updated_at=format_kst_datetime(col.updated_at),
            ))

        return CollectionListResponse(collections=result, total=len(result))
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("event=collection.list status=failed error=%s", e)
        raise HTTPException(status_code=500, detail="내부 서버 오류가 발생했습니다")


@router.put("/{collection_id}", response_model=CollectionConfigResponse)
async def update_collection(
    collection_id: int,
    request: CollectionUpdateRequest,
    principal: dict = Depends(get_current_principal),
):
    """컬렉션 설정을 수정한다."""
    try:
        repo = CollectionRepository()
        existing = _require_collection_manager(collection_id, principal, repo)
        service = CollectionService()
        config = service.update_collection(
            collection_id=collection_id,
            name=request.name,
            description=request.description,
        )
        return CollectionConfigResponse(
            collection_id=config.collection_id,
            collection_name=config.display_name,
            collection_desc=config.description,
            qdrant_name=config.qdrant_name,
            qdrant_exists=config.qdrant_name in set(service.vector_repo.list_collections()),
            document_count=0,
            created_by=existing.created_by or "",
            owned_by_me=existing.created_by == principal["user_id"],
            can_update=True,
            can_delete=True,
            created_at=format_kst_datetime(config.created_at),
            updated_at=format_kst_datetime(config.updated_at),
        )
    except HTTPException:
        raise
    except ValueError as e:
        msg = str(e)
        if "컬렉션을 찾을 수 없습니다" in msg:
            raise HTTPException(status_code=404, detail=msg)
        raise HTTPException(status_code=400, detail=msg)
    except Exception as e:
        logger.exception("event=collection.update status=failed error=%s", e)
        raise HTTPException(status_code=500, detail="내부 서버 오류가 발생했습니다")


@router.get("/{collection_id}/start-questions")
async def get_start_question_settings(
    collection_id: int,
    principal: dict = Depends(get_current_principal),
):
    """대화 주제의 채팅 시작 화면 질문 설정을 조회한다 (소속 부서 운영관리자 또는 관리자)."""
    _require_collection_manager(collection_id, principal, CollectionRepository(), read_only=True)
    try:
        return StartQuestionService().get_settings(collection_id)
    except Exception as e:
        logger.exception("event=collection.start_questions status=failed reason=read error=%s", e)
        raise HTTPException(status_code=500, detail="내부 서버 오류가 발생했습니다")


@router.put("/{collection_id}/start-questions")
async def save_start_question_settings(
    collection_id: int,
    request: StartQuestionSettingsRequest,
    principal: dict = Depends(get_current_principal),
):
    """추천 질문(등록 순서 = 노출 순서)과 숨긴 질문을 통째로 교체 저장한다 (소속 부서 운영관리자 또는 관리자)."""
    _require_collection_manager(collection_id, principal, CollectionRepository())
    try:
        result = StartQuestionService().save_settings(
            collection_id,
            recommended=request.recommended,
            hidden=request.hidden,
            user_id=principal["user_id"],
        )
        logger.info(
            "event=collection.start_questions status=completed collection_id=%s user_id=%s recommended=%s hidden=%s",
            collection_id,
            principal["user_id"],
            len(result["recommended"]),
            len(result["hidden"]),
        )
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception("event=collection.start_questions status=failed reason=save error=%s", e)
        raise HTTPException(status_code=500, detail="내부 서버 오류가 발생했습니다")


# Qdrant 벡터 데이터 + DB 레코드 함께 삭제
# tb_user_collection_permissions는 collection_id ON DELETE CASCADE로 함께 지워진다
@router.delete("/{collection_id}")
async def delete_collection(
    collection_id: int,
    principal: dict = Depends(get_current_principal),
):
    """컬렉션을 완전 삭제한다. Qdrant 벡터 데이터 + DB 레코드를 모두 제거한다."""
    try:
        # 생성자는 타인 업로드 문서를 포함해 컬렉션 전체 삭제 가능
        settings = get_settings()
        repo = CollectionRepository()
        _require_collection_manager(collection_id, principal, repo)
        db = get_database_manager()
        count_rows = db.execute_query(
            """
            SELECT SUM(CASE
                       WHEN uploaded_by IS NULL OR uploaded_by <> %s THEN 1
                       ELSE 0
                   END) AS other_user_document_count
            FROM tb_documents
            WHERE collection_id = %s AND deleted_at IS NULL
            """,
            (principal["user_id"], collection_id),
        )
        deleted_other_user_document_count = (
            (count_rows[0]["other_user_document_count"] or 0) if count_rows else 0
        )
        service = CollectionService()
        result = service.delete_collection(collection_id)
        logger.info(
            "event=collection.delete status=completed collection=%s user_id=%s documents=%s other_user_documents=%s",
            result["collection_name"],
            principal["user_id"],
            result["deleted_document_count"],
            deleted_other_user_document_count,
        )
        return {
            "status": "deleted",
            "message": "대화 주제가 삭제되었습니다.",
            "collection_id": result["collection_id"],
            "deleted_document_count": result["deleted_document_count"],
            "deleted_other_user_document_count": deleted_other_user_document_count,
            "qdrant_collection_deleted": result["qdrant_collection_deleted"],
            "remaining_qdrant_collection": result["remaining_qdrant_collection"],
            "reconciled": result["reconciled"],
        }
    except HTTPException:
        raise
    except CollectionDeletionConflict as e:
        logger.info(
            "event=collection.delete status=blocked collection_id=%s code=%s details=%s",
            collection_id,
            e.error_code,
            e.details,
        )
        raise HTTPException(
            status_code=409,
            detail={
                "message": e.message,
                "error_code": e.error_code,
                **e.details,
                "retryable": e.error_code == "COLLECTION_HAS_RUNNING_JOB",
            },
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except RuntimeError as e:
        logger.exception("event=collection.delete status=failed error=%s", e)
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        logger.exception("event=collection.delete status=failed error=%s", e)
        raise HTTPException(status_code=500, detail="내부 서버 오류가 발생했습니다")
