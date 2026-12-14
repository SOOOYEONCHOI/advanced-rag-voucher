"""Qdrant 미등록 데이터 정리(app/services/qdrant_unregistered_cleanup.py) 테스트 (2026.12.01(sooyeon.choi) 추가 - DB 재생성 후 Qdrant 정리 절차).

Qdrant는 메모리 안의 가짜 클라이언트로, DB 판정(빈 DB·dev 이름·적재 중)은 테스트 DB와 가짜 DB로 확인한다.
"""

from types import SimpleNamespace

import pytest

from app.repositories import database
from app.services import qdrant_unregistered_cleanup as cleanup


class FakeQdrant:
    def __init__(self, collections: dict[str, list[str | None]]):
        # 컬렉션 → 포인트별 document_id
        self.collections = {name: list(docs) for name, docs in collections.items()}

    def get_collections(self):
        return SimpleNamespace(collections=[SimpleNamespace(name=n) for n in self.collections])

    def scroll(self, collection_name, limit, offset, with_payload, with_vectors):
        start = offset or 0
        docs = self.collections[collection_name]
        page = [SimpleNamespace(payload={"document_id": d} if d else {}) for d in docs[start:start + limit]]
        nxt = start + limit if start + limit < len(docs) else None
        return page, nxt

    def delete_collection(self, collection_name):
        del self.collections[collection_name]

    def delete(self, collection_name, points_selector, wait):
        ids = set(points_selector.filter.must[0].match.any)
        self.collections[collection_name] = [d for d in self.collections[collection_name] if d not in ids]


class FakeDb:
    # deleted_documents: 삭제 표시(deleted_at)된 문서 — "deleted_at IS NULL" 조건이 없는 조회에만 나온다
    def __init__(self, name="rag_chatbot_dev", collections=(), documents=(), active_jobs=0, deleted_documents=()):
        self.url = SimpleNamespace(database=name)
        self._deleted = [(d,) for d in deleted_documents]
        self._rows = {
            "tb_ingest_jobs": [(active_jobs,)],
            "tb_collections": [(c,) for c in collections],
            "tb_documents": [(d,) for d in documents],
        }

    def execute_query(self, sql, params=None):
        rows = next(rows for table, rows in self._rows.items() if table in sql)
        if "tb_documents" in sql and "deleted_at IS NULL" not in sql:
            rows = rows + self._deleted
        return rows


def test_plan_drops_unregistered_collections_and_unregistered_documents():
    client = FakeQdrant({"AIE_A": ["d1", "d1", "old", "old", "old"], "AIE_OLD": ["x"]})

    plan = cleanup.plan_cleanup(client, {"AIE_A"}, {"d1"})

    assert plan.drop_collections == ["AIE_OLD"]
    assert plan.unregistered_points == {"AIE_A": {"old": 3}}


def test_scroll_pages_are_all_counted(monkeypatch):
    monkeypatch.setattr(cleanup, "_SCROLL_LIMIT", 2)
    client = FakeQdrant({"AIE_A": ["d1", "old", "old", "d1", "old"]})

    assert cleanup.plan_cleanup(client, {"AIE_A"}, {"d1"}).unregistered_points == {"AIE_A": {"old": 3}}


def test_points_without_document_id_are_kept():
    client = FakeQdrant({"AIE_A": ["d1", None]})
    plan = cleanup.plan_cleanup(client, {"AIE_A"}, {"d1"})

    assert plan.is_empty
    cleanup.apply_cleanup(client, plan)
    assert client.collections == {"AIE_A": ["d1", None]}


def test_apply_removes_only_planned_targets():
    client = FakeQdrant({"AIE_A": ["d1", "old", "d2"], "AIE_OLD": ["x"]})

    result, plan, _ = cleanup.cleanup_unregistered(FakeDb(collections=["AIE_A"], documents=["d1", "d2"]), client, apply=True)

    assert result == "applied"
    assert client.collections == {"AIE_A": ["d1", "d2"]}
    assert plan.describe() == ["컬렉션 삭제: AIE_OLD", "포인트 삭제: AIE_A / document_id=old / 1개"]


def test_fresh_database_empties_everything():
    client = FakeQdrant({"AIE_A": ["d1"], "AIE_B": ["d2"]})

    result, _, _ = cleanup.cleanup_unregistered(FakeDb(), client, apply=True)

    assert result == "applied"
    assert client.collections == {}


def test_dry_run_deletes_nothing():
    client = FakeQdrant({"AIE_A": ["old"]})

    result, plan, _ = cleanup.cleanup_unregistered(FakeDb(collections=["AIE_A"]), client, apply=False)

    assert result == "planned"
    assert plan.unregistered_points == {"AIE_A": {"old": 1}}
    assert client.collections == {"AIE_A": ["old"]}


def test_nothing_to_clean():
    client = FakeQdrant({"AIE_A": ["d1"]})

    result, _, _ = cleanup.cleanup_unregistered(FakeDb(collections=["AIE_A"], documents=["d1"]), client, apply=True)

    assert result == "nothing"


@pytest.mark.parametrize("name", ["rag_chatbot_test", "yest_chat", "rag_chatbot_prod"])
def test_refuses_non_dev_database(name):
    client = FakeQdrant({"AIE_A": ["d1"]})

    result, plan, message = cleanup.cleanup_unregistered(FakeDb(name=name), client, apply=True)

    assert (result, plan) == ("refused", None)
    assert "dev 전용" in message
    assert client.collections == {"AIE_A": ["d1"]}


def test_refuses_while_ingest_jobs_active():
    client = FakeQdrant({"AIE_A": ["building"]})

    result, _, message = cleanup.cleanup_unregistered(FakeDb(collections=["AIE_A"], active_jobs=2), client, apply=True)

    assert result == "refused"
    assert "2건" in message
    assert client.collections == {"AIE_A": ["building"]}


@pytest.fixture
def db():
    database.close_database_manager()
    manager = database.get_database_manager()
    yield manager
    database.close_database_manager()


def test_migrated_test_database_is_not_fresh(db):
    assert cleanup.is_fresh_database(db) is False


def test_real_test_database_is_refused(db):
    assert "dev 전용" in cleanup.refusal_reason(db)


# 2026.12.01(sooyeon.choi) 추가 - 삭제 표시된 문서의 포인트도 지운다
def test_soft_deleted_document_points_are_removed():
    client = FakeQdrant({"AIE_A": ["live", "gone", "gone"]})

    result, plan, _ = cleanup.cleanup_unregistered(
        FakeDb(collections=["AIE_A"], documents=["live"], deleted_documents=["gone"]), client, apply=True)

    assert result == "applied"
    assert plan.unregistered_points == {"AIE_A": {"gone": 2}}
    assert client.collections == {"AIE_A": ["live"]}


# 2026.12.01(sooyeon.choi) 추가 - 운영 DB는 --database에 실제 이름을 적었을 때만
def test_production_database_runs_only_with_matching_name():
    client = FakeQdrant({"AIE_A": ["old"]})
    db = FakeDb(name="yest_chat", collections=["AIE_A"])

    assert cleanup.cleanup_unregistered(db, client, apply=True)[0] == "refused"
    assert cleanup.cleanup_unregistered(db, client, apply=True, allowed_database="other_db")[0] == "refused"
    assert client.collections == {"AIE_A": ["old"]}

    result, _, _ = cleanup.cleanup_unregistered(db, client, apply=True, allowed_database="yest_chat")
    assert result == "applied"
    assert client.collections == {"AIE_A": []}


def test_production_database_still_refused_while_ingesting():
    client = FakeQdrant({"AIE_A": ["building"]})
    db = FakeDb(name="yest_chat", collections=["AIE_A"], active_jobs=1)

    assert cleanup.cleanup_unregistered(db, client, apply=True, allowed_database="yest_chat")[0] == "refused"
    assert client.collections == {"AIE_A": ["building"]}
