"""질의셋 업로드 → 평가 데이터셋 테스트 (2026.12.04(sooyeon.choi) 추가).

설계: docs/design/reports/eval-dataset-import-design-v0.1.md 7장 (TST-02, F-6-05, UI-16, API-EVAL-*)
라이브 LLM·Qdrant 없이 검증한다(파일 읽기 → 근거 자동 매칭 → 적재는 모두 DB·문자열 대조).
  - 열 별칭 인식, 행 오류 시 아무것도 만들지 않음
  - 질의 유형 매핑(한국어 5종 → question_type·expected_behavior·tags)
  - 근거 자동 매칭: 근거 내용 있으면 auto, 정답 답변으로 대조하면 auto_weak, 못 찾으면 unmatched
  - **gold_chunk_ids = tb_chunks.point_id 문자열**(검색 결과 chunk_id와 같은 ID 체계 고정)
  - 청크ID 직접 지정 확정 / 대화 주제에 없는 청크ID 거절
  - PATCH /eval/items/{qa_id}로 근거를 바꾸면 본문·문서ID도 함께 갱신
  - import → finalize → 골드셋 스냅샷에 근거가 실린다
"""

import io
import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.repositories import database

COLLECTION = "import_coll"
DOC_FILENAME = "NEOCON C2 제조 관리 문서 대장.xlsx"
# 정답 근거 청크ID는 Qdrant 포인트 ID다(tb_chunks.chunk_id가 아니다)
POINT_STEP1 = "aaaaaaaa-1111-4111-8111-111111111111"
POINT_STEP2 = "bbbbbbbb-2222-4222-8222-222222222222"
POINT_CHECK = "cccccccc-3333-4333-8333-333333333333"

STEP1_TEXT = "FAN Module을 올리고 고정 볼트를 25N·m로 체결한다."
STEP2_TEXT = "커버를 덮고 나사 4개를 조인 뒤 외관을 확인한다."
CHECK_TEXT = "절연 저항은 10MΩ 이상이어야 하며 측정값을 기록한다."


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


def _import_settings(**overrides):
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
        # 2026.12.04(sooyeon.choi) 추가 - 자동 채움 설정(이 파일은 근거 표기 매칭 방식만 검증한다)
        eval_import_auto_fill_enabled=True,
        eval_import_auto_fill_top_k=10,
        eval_import_auto_fill_gold_count=3,
        eval_import_auto_fill_answer=True,
        eval_import_auto_fill_concurrency=4,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def _seed_collection_with_chunks():
    db = database.get_database_manager()
    db.execute_update(
        "INSERT INTO tb_collections (display_name, qdrant_name) VALUES (%s, %s)",
        ("질의셋 컬렉션", COLLECTION),
    )
    collection_id = db.execute_query(
        "SELECT collection_id FROM tb_collections WHERE qdrant_name = %s", (COLLECTION,)
    )[0]["collection_id"]
    db.execute_update(
        """INSERT INTO tb_documents (document_id, collection_id, original_filename, source_path, status, version_no)
           VALUES (%s, %s, %s, %s, %s, %s)""",
        ("docA", collection_id, DOC_FILENAME, "/tmp/a.xlsx", "ready", 1),
    )
    db.execute_update(
        "INSERT INTO tb_document_versions (document_id, version_no, source_path) VALUES (%s, %s, %s)",
        ("docA", 1, "/tmp/a.xlsx"),
    )
    rows = (
        ("docA:1:fan:step:1#0", POINT_STEP1, "FAN Module 조립", 1, STEP1_TEXT),
        ("docA:1:fan:step:2#0", POINT_STEP2, "FAN Module 조립", 2, STEP2_TEXT),
        ("docA:1:check:1#0", POINT_CHECK, "8계통 Check Sheet", None, CHECK_TEXT),
    )
    for chunk_id, point_id, sheet, step, text in rows:
        db.execute_update(
            """INSERT INTO tb_chunks (chunk_id, document_id, version_no, collection_id, point_id, source_key,
                                      part_no, point_type, sheet_name, step_no, chunk_text)
               VALUES (%s, %s, 1, %s, %s::uuid, %s, 0, 'text', %s, %s, %s)""",
            (chunk_id, "docA", collection_id, point_id, chunk_id, sheet, step, text),
        )
    return collection_id


@pytest.fixture
def import_client(monkeypatch):
    import app.routes.evaluation as route_module

    collection_id = _seed_collection_with_chunks()
    monkeypatch.setattr(route_module, "get_settings", lambda: _import_settings())

    from app.utils.security import get_current_admin

    app = FastAPI()
    app.include_router(route_module.router, prefix="/api")
    app.dependency_overrides[get_current_admin] = lambda: {"admin_id": "admin", "is_superadmin": False}
    client = TestClient(app)
    client._collection_id = collection_id
    return client


def _xlsx(headers, rows):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(list(headers))
    for row in rows:
        sheet.append(list(row))
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _upload(client, content, *, filename="DS-01.xlsx", collection_id=None, name=None, threshold=None):
    data = {"collection_id": str(collection_id if collection_id is not None else client._collection_id)}
    if name is not None:
        data["name"] = name
    if threshold is not None:
        data["match_threshold"] = str(threshold)
    return client.post(
        "/api/eval/datasets/import",
        files={"file": (filename, content, "application/octet-stream")},
        data=data,
    )


def _items(client, dataset_id):
    resp = client.get(f"/api/eval/datasets/{dataset_id}/items", params={"page_size": 200})
    assert resp.status_code == 200, resp.text
    return resp.json()["items"]


def _meta(item):
    raw = item.get("source_meta_json")
    return json.loads(raw) if isinstance(raw, str) else (raw or {})


def _as_list(value):
    return json.loads(value) if isinstance(value, str) else (value or [])


# ── 파일 읽기·검증 ──────────────────────────────────────────────────────────

def test_import_reads_korean_and_english_column_aliases(import_client):
    content = _xlsx(
        ["query_id", " 질의문 ", "정답 답변", "질의 유형", "근거 문서명", "근거 시트명", "핵심 요소", "기대 사진"],
        [["Q001", "FAN Module 조립 1단계는?", "볼트를 25N·m로 체결", "작업 단계·공정 순서",
          DOC_FILENAME, "FAN Module 조립 Step 1", "25N·m", "fan1.png"]],
    )
    resp = _upload(import_client, content, name="DS-01 v1.0")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["total"] == 1 and body["name"] == "DS-01 v1.0"
    assert body["columns"]["query_key"] == "query_id"
    assert body["columns"]["question"] == "질의문"       # 앞뒤 공백 무시
    assert body["columns"]["key_points"] == "핵심 요소"
    assert body["columns"]["evidence_text"] is None      # 없는 열은 None
    assert body["file"]["sha256"]


def test_import_uses_filename_when_name_is_blank(import_client):
    content = _xlsx(["질의ID", "질의문"], [["Q001", "질의 하나"]])
    resp = _upload(import_client, content, filename="DS-01 검증 질의셋.xlsx")
    assert resp.status_code == 201, resp.text
    assert resp.json()["name"] == "DS-01 검증 질의셋"


def test_import_rejects_row_errors_and_creates_nothing(import_client):
    content = _xlsx(
        ["질의ID", "질의문"],
        [["Q001", "첫 질의"], ["Q001", "중복 질의"], ["", "질의ID 없음"], ["Q004", ""]],
    )
    resp = _upload(import_client, content)
    assert resp.status_code == 400, resp.text
    detail = resp.json()["detail"]
    reasons = [(err["row"], err["column"]) for err in detail["errors"]]
    assert (3, "질의ID") in reasons and (4, "질의ID") in reasons and (5, "질의문") in reasons
    # 한 건이라도 오류면 데이터셋을 만들지 않는다
    assert import_client.get("/api/eval/datasets").json()["items"] == []


def test_import_rejects_file_without_required_headers(import_client):
    content = _xlsx(["문서명", "내용"], [["a", "b"]])
    resp = _upload(import_client, content)
    assert resp.status_code == 400
    assert "질의ID" in resp.json()["detail"]["message"]


def test_import_rejects_row_count_over_limit(monkeypatch, import_client):
    import app.routes.evaluation as route_module

    monkeypatch.setattr(route_module, "get_settings", lambda: _import_settings(eval_import_max_rows=2))
    content = _xlsx(["질의ID", "질의문"], [[f"Q{i}", f"질의 {i}"] for i in range(1, 4)])
    resp = _upload(import_client, content)
    assert resp.status_code == 400
    assert "최대 2건" in resp.json()["detail"]["errors"][0]["reason"]


def test_import_rejects_unknown_collection(import_client):
    content = _xlsx(["질의ID", "질의문"], [["Q001", "질의"]])
    resp = _upload(import_client, content, collection_id=99999)
    assert resp.status_code == 404


def test_import_api_is_404_when_disabled(monkeypatch, import_client):
    import app.routes.evaluation as route_module

    monkeypatch.setattr(route_module, "get_settings", lambda: _import_settings(eval_dataset_import_enabled=False))
    content = _xlsx(["질의ID", "질의문"], [["Q001", "질의"]])
    assert _upload(import_client, content).status_code == 404
    # 목록 응답의 버튼 표시 플래그도 꺼진다
    assert import_client.get("/api/eval/datasets").json()["import_enabled"] is False


# ── 질의 유형 매핑 ──────────────────────────────────────────────────────────

def test_import_maps_korean_query_types_to_schema_values(import_client):
    types = [
        "작업 단계·공정 순서", "검사 기준·수치", "품번·규격", "사진 포함",
        "근거 없음(문서 범위 밖)", "",
    ]
    content = _xlsx(
        ["질의ID", "질의문", "질의 유형"],
        [[f"Q{i:03d}", f"질의 {i}", label] for i, label in enumerate(types, start=1)],
    )
    resp = _upload(import_client, content)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["types"]["작업 단계·공정 순서"] == 1 and body["types"]["(미지정)"] == 1

    items = {_meta(item)["query_key"]: item for item in _items(import_client, body["dataset_id"])}
    assert items["Q001"]["question_type"] == "procedural"
    assert _as_list(items["Q001"]["tags"]) == ["src:work_step"]
    assert items["Q002"]["question_type"] == "factual"
    assert _as_list(items["Q002"]["tags"]) == ["src:inspection_spec"]
    assert _as_list(items["Q003"]["tags"]) == ["src:part_spec"]
    assert _as_list(items["Q004"]["tags"]) == ["src:with_image"]
    assert _as_list(items["Q006"]["tags"]) == ["src:unmapped"]
    # 원본 유형 문자열은 그대로 보존한다
    assert _meta(items["Q001"])["query_type"] == "작업 단계·공정 순서"


def test_import_no_evidence_type_expects_refusal_without_gold_chunks(import_client):
    content = _xlsx(
        ["질의ID", "질의문", "질의 유형", "근거 문서명"],
        [["Q001", "회사 식단은?", "근거 없음(문서 범위 밖)", ""]],
    )
    resp = _upload(import_client, content)
    assert resp.status_code == 201, resp.text
    assert resp.json()["no_evidence"] == 1

    item = _items(import_client, resp.json()["dataset_id"])[0]
    assert item["expected_behavior"] == "not_enough_info"
    assert _as_list(item["gold_chunk_ids"]) == []
    assert "match" not in _meta(item)  # 매칭을 시도하지 않는다


# ── 근거 청크 자동 매칭 ─────────────────────────────────────────────────────

def test_import_matches_evidence_text_and_keeps_point_id_as_gold(import_client):
    content = _xlsx(
        ["질의ID", "질의문", "근거 문서명", "근거 시트명", "근거 내용"],
        [["Q001", "FAN Module 1단계 체결 토크는?", DOC_FILENAME, "FAN Module 조립 Step 1", STEP1_TEXT]],
    )
    resp = _upload(import_client, content)
    assert resp.status_code == 201, resp.text
    assert resp.json()["matched"] == 1 and resp.json()["matched_weak"] == 0

    item = _items(import_client, resp.json()["dataset_id"])[0]
    # ID 체계 고정: 정답 근거는 Qdrant 포인트 ID(검색 결과 chunk_id와 같은 값)
    assert _as_list(item["gold_chunk_ids"]) == [POINT_STEP1]
    assert _as_list(item["gold_document_ids"]) == ["docA"]
    assert _as_list(item["gold_chunk_texts"]) == [STEP1_TEXT]
    assert _meta(item)["match"]["status"] == "auto"
    assert _meta(item)["match"]["fallback_input"] is False


def test_gold_chunk_ids_are_point_ids_not_tb_chunks_chunk_ids(import_client):
    """0012에서 한 번 사고가 난 지점 — tb_chunks.chunk_id가 들어가면 Recall이 항상 0이 된다."""
    content = _xlsx(
        ["질의ID", "질의문", "근거 문서명", "근거 내용"],
        [["Q001", "절연 저항 기준은?", DOC_FILENAME, CHECK_TEXT]],
    )
    resp = _upload(import_client, content)
    assert resp.status_code == 201, resp.text
    gold_ids = _as_list(_items(import_client, resp.json()["dataset_id"])[0]["gold_chunk_ids"])

    db = database.get_database_manager()
    point_ids = {row["point_id"] for row in db.execute_query("SELECT point_id::text AS point_id FROM tb_chunks")}
    chunk_keys = {row["chunk_id"] for row in db.execute_query("SELECT chunk_id FROM tb_chunks")}
    assert gold_ids and set(gold_ids) <= point_ids
    assert not (set(gold_ids) & chunk_keys)


def test_import_without_evidence_column_uses_answer_as_weak_match(import_client):
    """DS-01처럼 '근거 내용' 열이 없으면 정답 답변+핵심 요소로 대조하고 auto_weak로 표시한다."""
    content = _xlsx(
        ["질의ID", "질의문", "정답 답변", "근거 문서명", "근거 시트명", "핵심 요소"],
        [["Q001", "FAN Module 2단계는?", "커버를 덮고 나사 4개를 조인다", DOC_FILENAME,
          "FAN Module 조립", "커버, 나사 4개, 외관 확인"]],
    )
    resp = _upload(import_client, content)
    assert resp.status_code == 201, resp.text
    assert resp.json()["matched_weak"] == 1 and resp.json()["matched"] == 0

    item = _items(import_client, resp.json()["dataset_id"])[0]
    assert _as_list(item["gold_chunk_ids"]) == [POINT_STEP2]
    match = _meta(item)["match"]
    assert match["status"] == "auto_weak" and match["fallback_input"] is True
    assert match["threshold"] == pytest.approx(0.35)


def test_import_unmatched_keeps_candidates_for_review(import_client):
    content = _xlsx(
        ["질의ID", "질의문", "근거 문서명", "근거 내용"],
        [["Q001", "창고 재고는?", "있지도 않은 문서.xlsx", "우리 문서에 전혀 없는 근거 문장입니다"]],
    )
    resp = _upload(import_client, content)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["unmatched"] == 1 and body["document_not_found"] == 1

    item = _items(import_client, body["dataset_id"])[0]
    assert _as_list(item["gold_chunk_ids"]) == []
    match = _meta(item)["match"]
    assert match["status"] == "unmatched" and match["doc_match"] == "none"
    assert match["candidates"], "검수에서 고를 후보는 남겨 둔다"
    assert len(match["candidates"][0]["text"]) <= 300


def test_import_threshold_form_value_overrides_setting(import_client):
    content = _xlsx(
        ["질의ID", "질의문", "근거 문서명", "근거 내용"],
        [["Q001", "FAN Module 1단계는?", DOC_FILENAME, "고정 볼트를 체결"]],
    )
    assert _upload(import_client, content, threshold=1.0).json()["unmatched"] == 1
    assert _upload(import_client, content, threshold=0.2).json()["matched"] == 1


# ── 청크ID 직접 지정 ────────────────────────────────────────────────────────

def test_import_confirms_rows_with_explicit_chunk_ids(import_client):
    content = _xlsx(
        ["질의ID", "질의문", "청크ID"],
        [["Q001", "FAN Module 1·2단계는?", f"{POINT_STEP1}, {POINT_STEP2}"]],
    )
    resp = _upload(import_client, content)
    assert resp.status_code == 201, resp.text
    assert resp.json()["confirmed"] == 1

    item = _items(import_client, resp.json()["dataset_id"])[0]
    assert _as_list(item["gold_chunk_ids"]) == [POINT_STEP1, POINT_STEP2]
    assert _as_list(item["gold_chunk_texts"]) == [STEP1_TEXT, STEP2_TEXT]
    assert _meta(item)["match"]["status"] == "confirmed"


def test_import_rejects_chunk_ids_outside_collection(import_client):
    content = _xlsx(
        ["질의ID", "질의문", "청크ID"],
        [["Q001", "질의", "99999999-9999-4999-8999-999999999999"]],
    )
    resp = _upload(import_client, content)
    assert resp.status_code == 400
    assert resp.json()["detail"]["errors"][0]["column"] == "청크ID"
    assert import_client.get("/api/eval/datasets").json()["items"] == []


# ── 검수에서 근거 교체 (PATCH) ──────────────────────────────────────────────

def test_patch_item_refreshes_gold_texts_and_document_ids(import_client):
    content = _xlsx(
        ["질의ID", "질의문", "근거 문서명", "근거 내용"],
        [["Q001", "FAN Module 1단계는?", DOC_FILENAME, STEP1_TEXT]],
    )
    dataset_id = _upload(import_client, content).json()["dataset_id"]
    qa_id = _items(import_client, dataset_id)[0]["qa_id"]

    resp = import_client.patch(f"/api/eval/items/{qa_id}", json={"gold_chunk_ids": [POINT_CHECK]})
    assert resp.status_code == 200, resp.text

    item = _items(import_client, dataset_id)[0]
    assert _as_list(item["gold_chunk_ids"]) == [POINT_CHECK]
    assert _as_list(item["gold_chunk_texts"]) == [CHECK_TEXT]   # 본문도 함께 갱신
    assert _as_list(item["gold_document_ids"]) == ["docA"]
    assert item["review_status"] == "edited"


def test_patch_item_clearing_gold_chunks_empties_texts(import_client):
    content = _xlsx(["질의ID", "질의문", "청크ID"], [["Q001", "질의", POINT_STEP1]])
    dataset_id = _upload(import_client, content).json()["dataset_id"]
    qa_id = _items(import_client, dataset_id)[0]["qa_id"]

    assert import_client.patch(f"/api/eval/items/{qa_id}", json={"gold_chunk_ids": []}).status_code == 200
    item = _items(import_client, dataset_id)[0]
    assert _as_list(item["gold_chunk_ids"]) == [] and _as_list(item["gold_chunk_texts"]) == []


def test_patch_item_rejects_chunk_id_outside_collection(import_client):
    content = _xlsx(["질의ID", "질의문", "청크ID"], [["Q001", "질의", POINT_STEP1]])
    dataset_id = _upload(import_client, content).json()["dataset_id"]
    qa_id = _items(import_client, dataset_id)[0]["qa_id"]

    resp = import_client.patch(
        f"/api/eval/items/{qa_id}",
        json={"gold_chunk_ids": ["99999999-9999-4999-8999-999999999999"]},
    )
    assert resp.status_code == 400
    assert _as_list(_items(import_client, dataset_id)[0]["gold_chunk_ids"]) == [POINT_STEP1]


# ── 확정까지 이어지는지 ─────────────────────────────────────────────────────

def test_imported_dataset_is_ready_for_review_and_finalize(import_client):
    content = _xlsx(
        ["질의ID", "질의문", "정답 답변", "질의 유형", "근거 문서명", "근거 내용"],
        [
            ["Q001", "FAN Module 1단계는?", "볼트 25N·m", "작업 단계·공정 순서", DOC_FILENAME, STEP1_TEXT],
            ["Q002", "회사 식단은?", "찾을 수 없습니다", "근거 없음(문서 범위 밖)", "", ""],
        ],
    )
    dataset_id = _upload(import_client, content).json()["dataset_id"]

    dataset = import_client.get(f"/api/eval/datasets/{dataset_id}").json()
    assert dataset["status"] == "review"           # 생성 중 단계가 없다(동기 처리)
    listed = next(d for d in import_client.get("/api/eval/datasets").json()["items"]
                  if d["dataset_id"] == dataset_id)
    assert listed["item_count"] == 2
    config = dataset["gen_config_json"]
    config = json.loads(config) if isinstance(config, str) else config
    assert config["source"] == "import" and config["import"]["rows"] == 2

    for item in _items(import_client, dataset_id):
        assert import_client.post(f"/api/eval/items/{item['qa_id']}/approve").status_code == 200

    resp = import_client.post(f"/api/eval/datasets/{dataset_id}/finalize", json={"note": "DS-01 v1.0"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["goldset_id"]

    goldset = import_client.get("/api/eval/goldsets", params={"dataset_id": dataset_id}).json()["items"][0]
    assert goldset["item_count"] == 2
    # 골드셋 스냅샷에 근거 청크(포인트 ID)가 실려 평가 실행이 Recall을 계산할 수 있다
    db = database.get_database_manager()
    items_json = db.execute_query(
        "SELECT items_snapshot_json FROM tb_eval_goldsets WHERE goldset_id = %s", (goldset["goldset_id"],)
    )[0]["items_snapshot_json"]
    items = json.loads(items_json) if isinstance(items_json, str) else items_json
    assert any(POINT_STEP1 in (item.get("gold_chunk_ids") or []) for item in items)
