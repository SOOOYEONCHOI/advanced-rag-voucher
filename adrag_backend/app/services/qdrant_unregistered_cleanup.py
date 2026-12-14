"""dev DB를 새로 만들 때 Qdrant 미등록 데이터 정리 (2026.12.01(sooyeon.choi) 추가 - DB 재생성 후 Qdrant 정리 절차).

dev DB(postgres 볼륨)를 새로 만들어도 Qdrant 볼륨은 남는다. 같은 이름으로 대화 주제(컬렉션)를 다시 만들면 예전 포인트를
그대로 이어받고, 검색의 비활성 버전 필터(``version_visibility``)는 DB에 있는 문서만 보므로 DB에 없는 문서의 포인트가
검색 상위에 섞인다(사진은 DB 조회라 0장). 이 모듈은 DB를 기준으로 미등록 데이터를 지운다.
- ``tb_collections.qdrant_name``에 없는 Qdrant 컬렉션 → 컬렉션 삭제
- 등록된 컬렉션 안에서 ``tb_documents``에 행이 없는 ``document_id`` 포인트 → 포인트 삭제
빈 DB에서는 결과적으로 Qdrant 전체가 비워진다.
2026.12.01(sooyeon.choi) 수정 - 삭제 표시된 문서(``deleted_at``)의 포인트도 지운다(화면 삭제는 Qdrant를 먼저 지우므로 정상이면
0건, 남아 있으면 지울 대상). 운영 DB는 ``allowed_database``로 DB 이름을 직접 받았을 때만 실행(수동 도구 ``--database``).

안전장치: DB 이름이 ``_dev``로 끝나거나 ``allowed_database``와 같을 때만 실행. 적재 작업이 대기·실행 중이면 거부
(문서 행은 적재 끝에 생기므로 적재 중인 포인트를 미등록 데이터로 오인하지 않게).
호출: init_database.py(빈 DB + ``DEV_RESET_QDRANT_ON_FRESH_DB=true``, dev compose만), scripts/cleanup_qdrant_unregistered.py(수동),
main.py 기동 점검(``plan_for``로 건수만 경고, 삭제 안 함).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from qdrant_client.models import FieldCondition, Filter, FilterSelector, MatchAny

DEV_DATABASE_SUFFIX = "_dev"
_SCROLL_LIMIT = 1000
_DELETE_BATCH = 100


@dataclass
class CleanupPlan:
    drop_collections: list[str] = field(default_factory=list)              # DB에 없는 컬렉션
    unregistered_points: dict[str, dict[str, int]] = field(default_factory=dict)  # 컬렉션 → {document_id: 포인트 수}

    @property
    def is_empty(self) -> bool:
        return not self.drop_collections and not self.unregistered_points

    def describe(self) -> list[str]:
        lines = [f"컬렉션 삭제: {name}" for name in self.drop_collections]
        for name, documents in self.unregistered_points.items():
            for document_id, count in sorted(documents.items()):
                lines.append(f"포인트 삭제: {name} / document_id={document_id} / {count}개")
        return lines or ["정리할 미등록 데이터 없음"]


def is_fresh_database(db) -> bool:
    """alembic이 한 번도 실행되지 않은 빈 DB인지(``alembic upgrade head`` 전에 호출)."""
    rows = db.execute_query("SELECT to_regclass('public.alembic_version') AS name")
    if not rows or rows[0][0] is None:
        return True
    return not db.execute_query("SELECT 1 FROM alembic_version LIMIT 1")


def refusal_reason(db, allowed_database: str | None = None) -> str | None:
    """정리하면 안 되는 이유. 없으면 None."""
    name = db.url.database or ""
    if not name.endswith(DEV_DATABASE_SUFFIX) and name != (allowed_database or None):
        return (f"DB 이름 {name!r}이 '{DEV_DATABASE_SUFFIX}'로 끝나지 않아 Qdrant 정리를 하지 않습니다(dev 전용). "
                "운영 DB는 --database에 DB 이름을 그대로 적어야 실행됩니다.")
    active = db.execute_query("SELECT count(*) FROM tb_ingest_jobs WHERE status IN ('queued', 'running')")
    if active and active[0][0]:
        return f"적재 작업 {active[0][0]}건이 대기·실행 중이라 Qdrant 정리를 하지 않습니다. 적재가 끝난 뒤 다시 실행하세요."
    return None


def _document_counts(client, collection: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    offset = None
    while True:
        points, offset = client.scroll(collection_name=collection, limit=_SCROLL_LIMIT, offset=offset,
                                       with_payload=["document_id"], with_vectors=False)
        for point in points:
            document_id = (point.payload or {}).get("document_id")
            if document_id:
                counts[document_id] = counts.get(document_id, 0) + 1
        if offset is None:
            return counts


def plan_cleanup(client, registered_collections: set[str], known_document_ids: set[str]) -> CleanupPlan:
    plan = CleanupPlan()
    for collection in sorted(c.name for c in client.get_collections().collections):
        if collection not in registered_collections:
            plan.drop_collections.append(collection)
            continue
        unregistered = {doc: n for doc, n in _document_counts(client, collection).items() if doc not in known_document_ids}
        if unregistered:
            plan.unregistered_points[collection] = unregistered
    return plan


def apply_cleanup(client, plan: CleanupPlan) -> None:
    for collection in plan.drop_collections:
        client.delete_collection(collection_name=collection)
    for collection, documents in plan.unregistered_points.items():
        ids = sorted(documents)
        for start in range(0, len(ids), _DELETE_BATCH):
            selector = FilterSelector(filter=Filter(must=[
                FieldCondition(key="document_id", match=MatchAny(any=ids[start:start + _DELETE_BATCH]))
            ]))
            client.delete(collection_name=collection, points_selector=selector, wait=True)


def plan_for(db, client) -> CleanupPlan:
    """DB 기준 정리 계획(읽기만). 삭제 표시된 문서는 등록되지 않은 것으로 본다."""
    registered = {row[0] for row in db.execute_query("SELECT qdrant_name FROM tb_collections") if row[0]}
    known = {row[0] for row in db.execute_query("SELECT document_id FROM tb_documents WHERE deleted_at IS NULL")}
    return plan_cleanup(client, registered, known)


def cleanup_unregistered(db, client, *, apply: bool,
                         allowed_database: str | None = None) -> tuple[str, CleanupPlan | None, str]:
    """(결과 코드, 계획, 로그 문구). 결과 코드: refused / nothing / planned(미리보기) / applied."""
    reason = refusal_reason(db, allowed_database)
    if reason:
        return "refused", None, reason
    plan = plan_for(db, client)
    if plan.is_empty:
        return "nothing", plan, "정리할 Qdrant 미등록 데이터가 없습니다."
    if not apply:
        return "planned", plan, "미리보기만 했습니다(삭제하려면 --apply)."
    apply_cleanup(client, plan)
    return "applied", plan, "Qdrant 미등록 데이터를 정리했습니다."
