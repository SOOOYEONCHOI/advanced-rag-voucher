"""질의셋 자동 채움 테스트 (2026.12.04(sooyeon.choi) 추가).

설계: docs/design/reports/eval-dataset-import-design-v0.1.md 4.5 (TST-02, F-6-05, UI-16)
질의문만 적은 질의셋을 올렸을 때
  - 질의문으로 검색한 상위 결과가 근거(gold_chunk_ids)로 들어가고 **그 값이 Qdrant 포인트 ID**인지
  - 정답 답변 칸이 비면 LLM 초안이 들어가고, 적혀 있으면 파일 값을 그대로 쓰는지
  - '근거 없음(문서 범위 밖)' 유형은 검색하지 않는지
  - 청크ID를 직접 적은 행은 검색 없이 확정되는지
  - 검색 결과가 없거나 한 행이 실패해도 나머지가 끝까지 적재되는지
  - 끝나면 상태가 review로 바뀌고 요약이 gen_config에 남는지
  - 라우터는 백그라운드로 넘기고 status=generating을 돌려주는지
검색기·LLM은 가짜 객체를 주입한다(Qdrant·vLLM 없이 검증).
"""

import asyncio
import io
import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.repositories import database

COLLECTION = "autofill_coll"
DOC_FILENAME = "NEOCON C2 제조 관리 문서 대장.xlsx"
# 정답 근거 청크ID는 Qdrant 포인트 ID다(tb_chunks.chunk_id가 아니다)
POINT_STEP1 = "dddddddd-1111-4111-8111-111111111111"
POINT_STEP2 = "eeeeeeee-2222-4222-8222-222222222222"
POINT_CHECK = "ffffffff-3333-4333-8333-333333333333"

STEP1_TEXT = "FAN Module을 올리고 고정 볼트를 25N·m로 체결한다."
STEP2_TEXT = "커버를 덮고 나사 4개를 조인 뒤 외관을 확인한다."
CHECK_TEXT = "절연 저항은 10MΩ 이상이어야 하며 측정값을 기록한다."

LLM_ANSWER = "고정 볼트를 25N·m로 체결합니다."


@pytest.fixture(autouse=True)
def reset_database_singletons():
    database._db_manager = None
    database.DatabaseManager._instance = None
    yield
    manager = database.DatabaseManager._instance
    if manager is not None:
        manager.close_all_connections()
    database._db_manager = None
    database.DatabaseManager._instance = None


def _settings(**overrides):
    """기존 테스트가 app.core.config를 stub으로 바꿔 둘 수 있으므로 필요한 설정만 직접 주입한다."""
    values = dict(
        eval_dataset_import_enabled=True,
        eval_import_max_rows=500,
        eval_import_query_max_chars=2000,
        eval_import_upload_max_mb=10,
        eval_import_match_threshold=0.6,
        eval_import_match_threshold_fallback=0.35,
        eval_import_sync_max_pairs=2_000_000,
        eval_dataset_merge_enabled=True,
        eval_import_auto_fill_enabled=True,
        eval_import_auto_fill_top_k=10,
        eval_import_auto_fill_gold_count=2,
        eval_import_auto_fill_answer=True,
        eval_import_auto_fill_concurrency=2,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def _seed_collection():
    db = database.get_database_manager()
    db.execute_update(
        "INSERT INTO tb_collections (display_name, qdrant_name) VALUES (%s, %s)",
        ("자동 채움 컬렉션", COLLECTION),
    )
    collection_id = db.execute_query(
        "SELECT collection_id FROM tb_collections WHERE qdrant_name = %s", (COLLECTION,)
    )[0]["collection_id"]
    db.execute_update(
        """INSERT INTO tb_documents (document_id, collection_id, original_filename, source_path, status, version_no)
           VALUES (%s, %s, %s, %s, %s, %s)""",
        ("docF", collection_id, DOC_FILENAME, "/tmp/f.xlsx", "ready", 1),
    )
    db.execute_update(
        "INSERT INTO tb_document_versions (document_id, version_no, source_path) VALUES (%s, %s, %s)",
        ("docF", 1, "/tmp/f.xlsx"),
    )
    rows = (
        ("docF:1:fan:step:1#0", POINT_STEP1, "FAN Module 조립", 1, STEP1_TEXT),
        ("docF:1:fan:step:2#0", POINT_STEP2, "FAN Module 조립", 2, STEP2_TEXT),
        ("docF:1:check:1#0", POINT_CHECK, "8계통 Check Sheet", None, CHECK_TEXT),
    )
    for chunk_id, point_id, sheet, step, text in rows:
        db.execute_update(
            """INSERT INTO tb_chunks (chunk_id, document_id, version_no, collection_id, point_id, source_key,
                                      part_no, point_type, sheet_name, step_no, chunk_text)
               VALUES (%s, %s, 1, %s, %s::uuid, %s, 0, 'text', %s, %s, %s)""",
            (chunk_id, "docF", collection_id, point_id, chunk_id, sheet, step, text),
        )
    return collection_id


class FakeRetriever:
    """search_rrf만 흉내 내는 가짜 검색기. hits는 (chunk_id, score, payload) 목록."""

    def __init__(self, hits=None, error=None):
        self.hits = hits if hits is not None else _default_hits()
        self.error = error
        self.calls = []

    async def search_rrf(self, query, top_k, collection_name, profile=None):
        self.calls.append((query, top_k, collection_name))
        if self.error:
            raise self.error
        return self.hits[:top_k]


class FakeLLM:
    def __init__(self, content=None, error=None):
        self.content = content if content is not None else json.dumps(
            {"question": "q", "answer": LLM_ANSWER}, ensure_ascii=False
        )
        self.error = error
        self.calls = []

    async def chat(self, messages, *, temperature=0.0, max_tokens=None, backend="vllm"):
        self.calls.append(messages)
        if self.error:
            raise self.error
        return self.content


def _payload(point_id, text, sheet):
    return {
        "document_id": "docF",
        "original_filename": DOC_FILENAME,
        "section_title": sheet,
        "text": text,
    }


def _default_hits():
    return [
        (POINT_STEP1, 0.91, _payload(POINT_STEP1, STEP1_TEXT, "FAN Module 조립 Step 1")),
        (POINT_STEP2, 0.72, _payload(POINT_STEP2, STEP2_TEXT, "FAN Module 조립 Step 2")),
        (POINT_CHECK, 0.51, _payload(POINT_CHECK, CHECK_TEXT, "8계통 Check Sheet")),
    ]


def _rows(specs):
    """specs: (query_key, question, gold_answer, query_type, chunk_ids) 일부 생략 가능."""
    from app.evaluation.dataset.queryset_reader import QuerysetRow

    rows = []
    for index, spec in enumerate(specs, start=2):
        key, question = spec[0], spec[1]
        rows.append(
            QuerysetRow(
                row_no=index,
                query_key=key,
                question=question,
                gold_answer=spec[2] if len(spec) > 2 else "",
                query_type=spec[3] if len(spec) > 3 else "",
                source_doc="",
                source_loc="",
                evidence_text="",
                key_points="",
                expected_image="",
                chunk_ids=tuple(spec[4]) if len(spec) > 4 else (),
            )
        )
    return rows


def _run(dataset_id, rows, *, retriever, llm, settings=None, monkeypatch=None):
    from app.evaluation.dataset import auto_fill

    if settings is not None:
        monkeypatch.setattr(auto_fill, "get_settings", lambda: settings)
    return asyncio.run(
        auto_fill.run_auto_fill(
            dataset_id,
            rows,
            qdrant_name=COLLECTION,
            file_info={"filename": "DS-01.xlsx", "sha256": "abc"},
            retriever=retriever,
            llm=llm,
        )
    )


def _shell(collection_id, rows, settings, monkeypatch):
    from app.evaluation.dataset import auto_fill

    monkeypatch.setattr(auto_fill, "get_settings", lambda: settings)
    return auto_fill.create_dataset_shell(
        name="DS-01 자동 채움",
        collection={"collection_id": collection_id, "qdrant_name": COLLECTION},
        parsed=SimpleNamespace(rows=rows, columns={"query_key": "질의ID", "question": "질의문"}),
        filename="DS-01.xlsx",
        sha256="abc",
        created_by="admin",
    )


def _items(dataset_id):
    from app.repositories.evaluation_repository import EvalRepository

    return EvalRepository().list_qa_items(dataset_id, page_size=200)["items"]


def _meta(item):
    raw = item.get("source_meta_json")
    return json.loads(raw) if isinstance(raw, str) else (raw or {})


def _as_list(value):
    return json.loads(value) if isinstance(value, str) else (value or [])


def _dataset(dataset_id):
    from app.repositories.evaluation_repository import EvalRepository

    return EvalRepository().get_dataset(dataset_id)


def _gen_config(dataset):
    raw = dataset.get("gen_config_json")
    return json.loads(raw) if isinstance(raw, str) else (raw or {})


# ── 검색으로 근거 채우기 ────────────────────────────────────────────────────

def test_search_fills_gold_chunks_and_llm_answer(monkeypatch):
    collection_id = _seed_collection()
    settings = _settings()
    rows = _rows([("Q001", "FAN Module 조립 1단계는 무엇인가요?", "", "작업 단계·공정 순서")])
    dataset_id = _shell(collection_id, rows, settings, monkeypatch)
    retriever, llm = FakeRetriever(), FakeLLM()

    summary = _run(dataset_id, rows, retriever=retriever, llm=llm, settings=settings, monkeypatch=monkeypatch)

    assert retriever.calls == [("FAN Module 조립 1단계는 무엇인가요?", 10, COLLECTION)]
    assert summary["mode"] == "auto_fill"
    assert summary == {**summary, "total": 1, "matched": 1, "answer_llm": 1, "unmatched": 0}

    item = _items(dataset_id)[0]
    # gold_count=2 → 검색 상위 2건만 근거로 들어간다
    assert _as_list(item["gold_chunk_ids"]) == [POINT_STEP1, POINT_STEP2]
    assert _as_list(item["gold_chunk_texts"]) == [STEP1_TEXT, STEP2_TEXT]
    assert _as_list(item["gold_document_ids"]) == ["docF"]
    assert item["gold_answer"] == LLM_ANSWER
    assert item["question_type"] == "procedural"
    assert item["expected_behavior"] == "answer"
    assert item["review_status"] == "pending"      # 검수를 건너뛸 수 없다
    assert item["self_valid_rank"] is None         # 검색으로 정한 근거라 순위는 품질 근거가 못 된다

    meta = _meta(item)
    assert meta["match"]["status"] == "auto_search"
    assert meta["match"]["method"] == "search"
    assert meta["match"]["answer_source"] == "llm"
    assert meta["match"]["top_k"] == 10 and meta["match"]["gold_count"] == 2
    assert [hit["rank"] for hit in meta["match"]["hits"]] == [1, 2, 3]
    assert meta["match"]["hits"][0]["chunk_id"] == POINT_STEP1
    assert meta["query_id"] == "Q001" and meta["imported_from"]["row"] == 2
    assert _as_list(item["tags"]) == ["src:work_step"]


def test_gold_chunk_ids_are_point_ids_not_tb_chunks_chunk_ids(monkeypatch):
    """ID 체계 고정 — tb_chunks.chunk_id를 넣으면 평가 Recall이 항상 0이 된다."""
    collection_id = _seed_collection()
    settings = _settings()
    rows = _rows([("Q001", "절연 저항 기준은?", "", "검사 기준·수치")])
    dataset_id = _shell(collection_id, rows, settings, monkeypatch)

    _run(dataset_id, rows, retriever=FakeRetriever(), llm=FakeLLM(), settings=settings, monkeypatch=monkeypatch)

    gold = _as_list(_items(dataset_id)[0]["gold_chunk_ids"])
    assert gold and all("#" not in chunk_id for chunk_id in gold)
    rows_db = database.get_database_manager().execute_query(
        "SELECT point_id::text AS point_id FROM tb_chunks WHERE point_id::text = ANY(%s)", (gold,)
    )
    assert len(rows_db) == len(gold)


def test_file_answer_is_kept_and_llm_not_called(monkeypatch):
    collection_id = _seed_collection()
    settings = _settings()
    rows = _rows([("Q001", "체결 토크는?", "25N·m로 체결합니다.", "검사 기준·수치")])
    dataset_id = _shell(collection_id, rows, settings, monkeypatch)
    llm = FakeLLM()

    summary = _run(dataset_id, rows, retriever=FakeRetriever(), llm=llm, settings=settings, monkeypatch=monkeypatch)

    assert llm.calls == []
    assert summary["answer_file"] == 1 and summary["answer_llm"] == 0
    item = _items(dataset_id)[0]
    assert item["gold_answer"] == "25N·m로 체결합니다."
    assert _meta(item)["match"]["answer_source"] == "file"


def test_answer_generation_can_be_disabled(monkeypatch):
    collection_id = _seed_collection()
    settings = _settings(eval_import_auto_fill_answer=False)
    rows = _rows([("Q001", "체결 토크는?", "", "검사 기준·수치")])
    dataset_id = _shell(collection_id, rows, settings, monkeypatch)
    llm = FakeLLM()

    summary = _run(dataset_id, rows, retriever=FakeRetriever(), llm=llm, settings=settings, monkeypatch=monkeypatch)

    assert llm.calls == []
    assert summary["answer_missing"] == 1
    item = _items(dataset_id)[0]
    assert item["gold_answer"] == ""
    assert _as_list(item["gold_chunk_ids"]) == [POINT_STEP1, POINT_STEP2]  # 근거는 그대로 채운다


def test_llm_failure_leaves_answer_empty(monkeypatch):
    collection_id = _seed_collection()
    settings = _settings()
    rows = _rows([("Q001", "체결 토크는?", "", "검사 기준·수치")])
    dataset_id = _shell(collection_id, rows, settings, monkeypatch)

    summary = _run(
        dataset_id, rows,
        retriever=FakeRetriever(), llm=FakeLLM(error=RuntimeError("vllm down")),
        settings=settings, monkeypatch=monkeypatch,
    )

    assert summary["answer_missing"] == 1 and summary["matched"] == 1
    item = _items(dataset_id)[0]
    assert item["gold_answer"] == ""
    assert _meta(item)["match"]["answer_source"] == "none"


def test_unparsable_llm_response_leaves_answer_empty(monkeypatch):
    collection_id = _seed_collection()
    settings = _settings()
    rows = _rows([("Q001", "체결 토크는?", "", "검사 기준·수치")])
    dataset_id = _shell(collection_id, rows, settings, monkeypatch)

    _run(
        dataset_id, rows,
        retriever=FakeRetriever(), llm=FakeLLM(content='{"question": null, "answer": null}'),
        settings=settings, monkeypatch=monkeypatch,
    )

    assert _items(dataset_id)[0]["gold_answer"] == ""


# ── 검색하지 않는 행 ────────────────────────────────────────────────────────

def test_no_evidence_type_skips_search(monkeypatch):
    collection_id = _seed_collection()
    settings = _settings()
    rows = _rows([("Q001", "구내식당 메뉴 알려주세요", "", "근거 없음(문서 범위 밖)")])
    dataset_id = _shell(collection_id, rows, settings, monkeypatch)
    retriever, llm = FakeRetriever(), FakeLLM()

    summary = _run(dataset_id, rows, retriever=retriever, llm=llm, settings=settings, monkeypatch=monkeypatch)

    assert retriever.calls == [] and llm.calls == []
    assert summary["no_evidence"] == 1 and summary["matched"] == 0
    item = _items(dataset_id)[0]
    assert _as_list(item["gold_chunk_ids"]) == []
    assert item["expected_behavior"] == "not_enough_info"
    assert item["gold_answer"]  # 채점 기준이 있어야 하므로 기본 문구를 넣는다
    assert _meta(item)["match"]["status"] == "no_evidence"


def test_direct_chunk_ids_are_confirmed_without_search(monkeypatch):
    collection_id = _seed_collection()
    settings = _settings()
    rows = _rows([("Q001", "절연 저항 기준은?", "", "검사 기준·수치", [POINT_CHECK])])
    dataset_id = _shell(collection_id, rows, settings, monkeypatch)
    retriever, llm = FakeRetriever(), FakeLLM()

    summary = _run(dataset_id, rows, retriever=retriever, llm=llm, settings=settings, monkeypatch=monkeypatch)

    assert retriever.calls == []        # 사람이 지정한 근거를 검색으로 덮지 않는다
    assert summary["confirmed"] == 1
    item = _items(dataset_id)[0]
    assert _as_list(item["gold_chunk_ids"]) == [POINT_CHECK]
    assert _as_list(item["gold_chunk_texts"]) == [CHECK_TEXT]
    assert item["gold_answer"] == LLM_ANSWER   # 정답 칸이 비면 그 근거로 초안을 만든다
    assert _meta(item)["match"]["status"] == "confirmed"


def test_no_search_hits_becomes_unmatched(monkeypatch):
    collection_id = _seed_collection()
    settings = _settings()
    rows = _rows([("Q001", "검색이 안 되는 질의", "", "검사 기준·수치")])
    dataset_id = _shell(collection_id, rows, settings, monkeypatch)
    llm = FakeLLM()

    summary = _run(
        dataset_id, rows, retriever=FakeRetriever(hits=[]), llm=llm,
        settings=settings, monkeypatch=monkeypatch,
    )

    assert llm.calls == []
    assert summary["unmatched"] == 1
    item = _items(dataset_id)[0]
    assert _as_list(item["gold_chunk_ids"]) == []
    assert _meta(item)["match"]["status"] == "unmatched"


def test_blank_text_hits_are_ignored(monkeypatch):
    """본문이 빈 포인트(사진 등)는 근거로 넣지 않는다."""
    collection_id = _seed_collection()
    settings = _settings()
    rows = _rows([("Q001", "체결 토크는?", "", "검사 기준·수치")])
    dataset_id = _shell(collection_id, rows, settings, monkeypatch)
    hits = [
        (POINT_CHECK, 0.9, {**_payload(POINT_CHECK, "", "사진"), "text": "   "}),
        (POINT_STEP1, 0.8, _payload(POINT_STEP1, STEP1_TEXT, "Step 1")),
    ]

    _run(dataset_id, rows, retriever=FakeRetriever(hits=hits), llm=FakeLLM(),
         settings=settings, monkeypatch=monkeypatch)

    assert _as_list(_items(dataset_id)[0]["gold_chunk_ids"]) == [POINT_STEP1]


def test_searches_do_not_overlap(monkeypatch):
    """2026.12.04 - Qdrant BM25 sparse 인코딩이 동시 호출에 안전하지 않아 검색은 직렬이어야 한다.

    실제로 병렬 검색 때문에 "dictionary changed size during iteration" 등으로 4건이 실패했다.
    """
    collection_id = _seed_collection()
    settings = _settings(eval_import_auto_fill_concurrency=4)
    rows = _rows([(f"Q{i:03d}", f"질의 {i}", "", "검사 기준·수치") for i in range(1, 9)])
    dataset_id = _shell(collection_id, rows, settings, monkeypatch)

    class ConcurrencyWatcher(FakeRetriever):
        inside = 0
        overlapped = False

        async def search_rrf(self, query, top_k, collection_name, profile=None):
            self.calls.append((query, top_k, collection_name))
            ConcurrencyWatcher.inside += 1
            if ConcurrencyWatcher.inside > 1:
                ConcurrencyWatcher.overlapped = True
            await asyncio.sleep(0)  # 다른 태스크에 양보 — 락이 없으면 여기서 겹친다
            ConcurrencyWatcher.inside -= 1
            return self.hits[:top_k]

    retriever = ConcurrencyWatcher()
    summary = _run(dataset_id, rows, retriever=retriever, llm=FakeLLM(),
                   settings=settings, monkeypatch=monkeypatch)

    assert ConcurrencyWatcher.overlapped is False
    assert len(retriever.calls) == 8 and summary["matched"] == 8


# ── 끝까지 적재 / 요약 ──────────────────────────────────────────────────────

def test_one_failed_row_does_not_stop_the_rest(monkeypatch):
    collection_id = _seed_collection()
    settings = _settings(eval_import_auto_fill_concurrency=1)
    rows = _rows([
        ("Q001", "첫 질의", "", "검사 기준·수치"),
        ("Q002", "둘째 질의", "파일 정답", "검사 기준·수치"),
    ])
    dataset_id = _shell(collection_id, rows, settings, monkeypatch)

    class FlakyRetriever(FakeRetriever):
        async def search_rrf(self, query, top_k, collection_name, profile=None):
            self.calls.append((query, top_k, collection_name))
            if query == "첫 질의":
                raise RuntimeError("qdrant timeout")
            return self.hits[:top_k]

    summary = _run(dataset_id, rows, retriever=FlakyRetriever(), llm=FakeLLM(),
                   settings=settings, monkeypatch=monkeypatch)

    assert summary["total"] == 2 and summary["unmatched"] == 1 and summary["matched"] == 1
    items = sorted(_items(dataset_id), key=lambda row: _meta(row)["query_id"])
    assert _meta(items[0])["match"]["status"] == "unmatched"
    assert "qdrant timeout" in _meta(items[0])["match"]["error"]
    assert items[1]["gold_answer"] == "파일 정답"
    assert _dataset(dataset_id)["status"] == "review"


def test_dataset_becomes_review_with_progress_and_summary(monkeypatch):
    collection_id = _seed_collection()
    settings = _settings()
    rows = _rows([
        ("Q001", "첫 질의", "", "작업 단계·공정 순서"),
        ("Q002", "둘째 질의", "", "검사 기준·수치"),
        ("Q003", "구내식당 메뉴", "", "근거 없음(문서 범위 밖)"),
    ])
    dataset_id = _shell(collection_id, rows, settings, monkeypatch)

    # 적재 전: 상태 generating, 진행률 0/3
    before = _dataset(dataset_id)
    assert before["status"] == "generating"
    assert (before["progress_done"], before["progress_total"]) == (0, 3)

    _run(dataset_id, rows, retriever=FakeRetriever(), llm=FakeLLM(), settings=settings, monkeypatch=monkeypatch)

    after = _dataset(dataset_id)
    assert after["status"] == "review"
    assert (after["progress_done"], after["progress_total"]) == (3, 3)
    config = _gen_config(after)
    assert config["source"] == "import"
    assert config["import"]["mode"] == "auto_fill"
    assert config["import"]["top_k"] == 10 and config["import"]["answer_llm"] is True
    summary = config["import"]["summary"]
    assert summary["total"] == 3 and summary["matched"] == 2 and summary["no_evidence"] == 1
    assert summary["types"] == {"작업 단계·공정 순서": 1, "검사 기준·수치": 1, "근거 없음(문서 범위 밖)": 1}
    assert summary["finished_at"]
    # 파일 행 순서가 유지된다
    assert [_meta(item)["query_id"] for item in _items(dataset_id)] == ["Q001", "Q002", "Q003"]


def test_failure_marks_dataset_failed(monkeypatch):
    collection_id = _seed_collection()
    settings = _settings()
    rows = _rows([("Q001", "첫 질의", "", "검사 기준·수치")])
    dataset_id = _shell(collection_id, rows, settings, monkeypatch)

    from app.evaluation.dataset import auto_fill

    monkeypatch.setattr(auto_fill, "get_settings", lambda: settings)

    async def boom(*args, **kwargs):
        raise RuntimeError("DB 끊김")

    monkeypatch.setattr(auto_fill, "run_auto_fill", boom)
    asyncio.run(auto_fill._run_auto_fill_task(dataset_id, rows))

    dataset = _dataset(dataset_id)
    assert dataset["status"] == "failed" and "DB 끊김" in (dataset["error_message"] or "")


# ── 라우터 ──────────────────────────────────────────────────────────────────

def _xlsx(headers, rows):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(list(headers))
    for row in rows:
        sheet.append(list(row))
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


@pytest.fixture
def client(monkeypatch):
    import app.routes.evaluation as route_module

    collection_id = _seed_collection()
    monkeypatch.setattr(route_module, "get_settings", lambda: _settings())

    from app.utils.security import get_current_admin

    app = FastAPI()
    app.include_router(route_module.router, prefix="/api")
    app.dependency_overrides[get_current_admin] = lambda: {"admin_id": "admin", "is_superadmin": False}
    test_client = TestClient(app)
    test_client._collection_id = collection_id
    return test_client


def test_route_hands_auto_fill_to_background(client, monkeypatch):
    from app.evaluation.dataset import auto_fill

    started = {}

    def fake_start(dataset_id, rows, **kwargs):
        started["dataset_id"] = dataset_id
        started["rows"] = list(rows)
        started["kwargs"] = kwargs

    monkeypatch.setattr(auto_fill, "start_auto_fill", fake_start)
    content = _xlsx(["질의ID", "질의문", "질의 유형"],
                    [["Q001", "FAN Module 조립 1단계는?", "작업 단계·공정 순서"],
                     ["Q002", "절연 저항 기준은?", "검사 기준·수치"]])

    resp = client.post(
        "/api/eval/datasets/import",
        files={"file": ("DS-01.xlsx", content, "application/octet-stream")},
        data={"collection_id": str(client._collection_id), "auto_fill": "true"},
    )

    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "generating" and body["auto_fill"] is True and body["total"] == 2
    assert body["columns"]["question"] == "질의문"
    assert started["dataset_id"] == body["dataset_id"]
    assert [row.query_key for row in started["rows"]] == ["Q001", "Q002"]
    assert started["kwargs"]["qdrant_name"] == COLLECTION

    dataset = _dataset(body["dataset_id"])
    assert dataset["status"] == "generating"
    assert (dataset["progress_done"], dataset["progress_total"]) == (0, 2)
    # 자동 채움 전에는 항목이 없다(백그라운드가 채운다)
    assert _items(body["dataset_id"]) == []


def test_route_rejects_row_errors_before_starting(client, monkeypatch):
    from app.evaluation.dataset import auto_fill

    calls = []
    monkeypatch.setattr(auto_fill, "start_auto_fill", lambda *a, **k: calls.append(a))
    content = _xlsx(["질의ID", "질의문"], [["Q001", "첫 질의"], ["Q001", "중복 질의ID"]])

    resp = client.post(
        "/api/eval/datasets/import",
        files={"file": ("DS-01.xlsx", content, "application/octet-stream")},
        data={"collection_id": str(client._collection_id), "auto_fill": "true"},
    )

    assert resp.status_code == 400
    assert calls == []


def test_route_refuses_when_auto_fill_disabled(monkeypatch):
    import app.routes.evaluation as route_module

    collection_id = _seed_collection()
    monkeypatch.setattr(
        route_module, "get_settings", lambda: _settings(eval_import_auto_fill_enabled=False)
    )

    from app.utils.security import get_current_admin

    app = FastAPI()
    app.include_router(route_module.router, prefix="/api")
    app.dependency_overrides[get_current_admin] = lambda: {"admin_id": "admin", "is_superadmin": False}
    test_client = TestClient(app)
    content = _xlsx(["질의ID", "질의문"], [["Q001", "첫 질의"]])

    resp = test_client.post(
        "/api/eval/datasets/import",
        files={"file": ("DS-01.xlsx", content, "application/octet-stream")},
        data={"collection_id": str(collection_id), "auto_fill": "true"},
    )

    assert resp.status_code == 400
    # 자동 채움을 끄면 기존 방식(근거 표기 매칭)은 그대로 된다
    ok = test_client.post(
        "/api/eval/datasets/import",
        files={"file": ("DS-01.xlsx", content, "application/octet-stream")},
        data={"collection_id": str(collection_id)},
    )
    assert ok.status_code == 201 and ok.json()["total"] == 1


def test_datasets_endpoint_reports_auto_fill_flag(client):
    resp = client.get("/api/eval/datasets")
    assert resp.status_code == 200
    assert resp.json()["import_auto_fill_enabled"] is True
