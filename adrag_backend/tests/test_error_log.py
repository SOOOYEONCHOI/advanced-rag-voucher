"""오류 관리(오류 정제 로그) — 코드 분류·기록·중복·정제·관리자 승인·보관 기간 정리.

2026.12.03(sooyeon.choi) 추가 - 설계 docs/design/오류관리_정제로그_설계_초안_v0.1.md
"""

import asyncio
import time
from types import SimpleNamespace

import pytest

from app.core.error_codes import ERROR_CODE_ROWS, classify_ingest_failure
from app.ingest.drawing.common import DrawingError
from app.parsers.document_types import DocumentTypeMismatchError
from app.repositories import database
from app.repositories.error_log_repository import ErrorLogRepository
from app.services.error_log_service import ErrorLogError, ErrorLogService, sanitize_text


def load_error_log_migration():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "0016_error_log.py"
    spec = importlib.util.spec_from_file_location("migration_0016_error_log_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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


def _settings(enabled=True, retention=365, detail_retention=90):
    return SimpleNamespace(
        error_log_enabled=enabled,
        error_log_retention_days=retention,
        error_log_detail_retention_days=detail_retention,
    )


@pytest.fixture
def service():
    return ErrorLogService(ErrorLogRepository(), settings=_settings())


def _rows(service):
    return service.repository.db.execute_query("SELECT * FROM tb_error_log ORDER BY error_id")


def _add_user(service, user_id, role):
    service.repository.db.execute_update(
        "INSERT INTO tb_users (user_id, user_pwd, user_name, role) VALUES (%s, '!x', %s, %s)", (user_id, user_id, role)
    )


# ── 코드 정의 ─────────────────────────────────────────────────────────────────

def test_migration_seed_matches_code_constants():
    migration = load_error_log_migration()
    seeded = {(row["code"], row["sub_code"]): row for row in migration.seed_rows()}
    constants = {(row.code, row.sub_code): row for row in ERROR_CODE_ROWS}
    assert seeded.keys() == constants.keys()
    assert len(seeded) == 21
    for key, row in constants.items():
        seed = seeded[key]
        assert (seed["name"], seed["severity"], seed["review_required"], seed["handling_rule"], seed["close_rule"]) == (
            row.name, row.severity, row.review_required, row.handling_rule, row.close_rule
        )


def test_code_format_is_category_only(service):
    rows = service.repository.db.execute_query("SELECT code, sub_code FROM tb_error_code")
    assert {row["code"] for row in rows} == {"E01", "E02", "E03", "E04", "E05", "E06", "E99"}
    assert all(len(row["sub_code"]) == 2 for row in rows)


# ── 적재 실패 분류 순서 (설계 2.2절) ───────────────────────────────────────────

def _wrapped(inner: BaseException) -> RuntimeError:
    try:
        try:
            raise inner
        except BaseException as exc:
            raise RuntimeError("파이프라인 실패") from exc
    except RuntimeError as outer:
        return outer


class ExcelIngestError(RuntimeError):
    """app.ingest.excel_runner.ExcelIngestError와 같은 이름(분류는 클래스 이름으로 한다)."""


@pytest.mark.parametrize(
    "exc, step, expected",
    [
        (_wrapped(ConnectionError("refused")), "chunk", ("E03", "04")),
        (_wrapped(TimeoutError()), "embed", ("E03", "04")),
        (DocumentTypeMismatchError("x"), "chunk", ("E01", "01")),
        (DrawingError("E_UNSUPPORTED_FORMAT"), "drawing_convert", ("E01", "03")),
        (DrawingError("E_DXF_LOAD"), "drawing_extract", ("E05", "01")),
        (DrawingError("E_CONVERT_TIMEOUT"), "drawing_convert", ("E05", "02")),
        (_wrapped(ExcelIngestError("엑셀 파일을 읽지 못했습니다")), "chunk", ("E02", "01")),
        (ValueError("청크 없음"), "chunk", ("E02", "02")),
        (OSError("disk"), "parse", ("E99", "00")),
        (ValueError("?"), "index", ("E99", "00")),
    ],
)
def test_classify_ingest_failure_order(exc, step, expected):
    assert classify_ingest_failure(exc, step)[:2] == expected


def test_connection_error_has_priority_over_chunk_step():
    import httpx

    exc = _wrapped(httpx.ConnectError("parser down"))
    assert classify_ingest_failure(exc, "chunk") == ("E03", "04", "ConnectError")


# ── 기록 ──────────────────────────────────────────────────────────────────────

def test_disabled_records_nothing():
    disabled = ErrorLogService(ErrorLogRepository(), settings=_settings(enabled=False))
    assert disabled.record_ingest_failure(job_id="j1", step="chunk", exc=ValueError("x")) is None
    assert disabled.record_query_outcome(outcome_code="llm_error", log_id=1) is None
    assert disabled.record_voice_failure(http_status=502, source_code="X") is None
    assert disabled.repository.db.execute_query("SELECT COUNT(*) AS n FROM tb_error_log")[0]["n"] == 0


def test_ingest_failure_retry_increments_same_row(service):
    request = {"filename": "SOP.xlsx", "target_document_id": "DOC-1", "version_no": 2, "document_type": "auto"}
    first = service.record_ingest_failure(job_id="job-1", step="chunk", exc=ValueError("청크 실패"), request=request)
    second = service.record_ingest_failure(job_id="job-1", step="chunk", exc=ValueError("또 실패"), request=request)
    assert first == second
    (row,) = _rows(service)
    assert (row["code"], row["sub_code"], row["source_type"]) == ("E02", "02", "ingest")
    assert row["occurrence_count"] == 2
    assert row["message"] == "또 실패"
    assert (row["document_id"], row["version_no"], row["severity"]) == ("DOC-1", 2, "medium")
    detail = service.repository.get(first)["detail"]
    assert detail == {"step": "chunk", "exception": "ValueError", "file_ext": "xlsx", "document_type": "auto"}


def test_query_errors_aggregate_daily_and_no_context_per_question(service):
    for log_id in (11, 12, 13):
        service.record_query_outcome(outcome_code="llm_error", log_id=log_id, error_message="vLLM 응답 없음")
    service.record_query_outcome(outcome_code="no_context", log_id=21)
    service.record_query_outcome(outcome_code="no_context", log_id=22)
    rows = _rows(service)
    llm = [row for row in rows if row["code"] == "E03"]
    assert len(llm) == 1 and llm[0]["sub_code"] == "02" and llm[0]["occurrence_count"] == 3
    assert service.repository.get(llm[0]["error_id"])["detail"]["log_ids"] == ["11", "12", "13"]
    no_context = [row for row in rows if row["code"] == "E04"]
    assert sorted(row["source_ref"] for row in no_context) == ["21", "22"]


@pytest.mark.parametrize("outcome", ["success", "validation_error", "guardrail_blocked", "cancelled", "unknown"])
def test_non_error_outcomes_are_not_recorded(service, outcome):
    assert service.record_query_outcome(outcome_code=outcome, log_id=1) is None
    assert _rows(service) == []


def test_batch_eval_queries_are_excluded(service):
    assert service.record_query_outcome(outcome_code="llm_error", log_id=1, input_mode="batch_eval") is None
    assert _rows(service) == []


def test_closed_row_recurrence_creates_new_row(service):
    _add_user(service, "boss", "admin")
    error_id = service.record_voice_failure(http_status=502, source_code="ReadTimeout")
    service.approve(error_id, actor="boss", note="서버 재시작")
    again = service.record_voice_failure(http_status=502, source_code="ReadTimeout")
    assert again != error_id
    assert [row["status"] for row in _rows(service)] == ["closed", "open"]


def test_drawing_warnings_only_title_missing_and_encoding(service):
    noisy = [{"code": "W_CONVERTER_WARN"}, {"code": "W_SANITIZED"}, {"code": "W_TABLE_PARSE"}]
    assert service.record_drawing_warnings(document_id="D1", version_no=1, warnings=noisy) is None
    service.record_drawing_warnings(
        document_id="D1", version_no=1,
        warnings=noisy + [{"code": "W_TITLE_MISSING", "message": "표제란 누락", "missing_fields": ["rev"]},
                          {"code": "W_ENCODING", "message": "글자 깨짐"}],
    )
    (row,) = _rows(service)
    assert (row["code"], row["sub_code"], row["source_code"]) == ("E05", "03", "W_ENCODING,W_TITLE_MISSING")
    assert service.repository.get(row["error_id"])["detail"]["missing_fields"] == ["rev"]


def test_upload_rejections_are_separate_rows(service):
    service.record_upload_rejected(sub_code="03", source_code="UNSUPPORTED_EXTENSION", message="x", filename="a.hwp")
    service.record_upload_rejected(sub_code="03", source_code="UNSUPPORTED_EXTENSION", message="x", filename="b.hwp")
    rows = _rows(service)
    assert len(rows) == 2 and {row["source_type"] for row in rows} == {"upload"}


def test_record_failure_never_raises(service, monkeypatch):
    def boom(**kwargs):
        raise RuntimeError("db down")

    monkeypatch.setattr(service.repository, "upsert", boom)
    assert service.record_query_outcome(outcome_code="system_error", log_id=1) is None
    assert service.record(code="E77", source_type="query", dedup_key="k") is None


# ── 정제 ──────────────────────────────────────────────────────────────────────

def test_sanitize_masks_ip_url_and_secrets():
    raw = ("connect to http://10.10.10.110:8007/v1 failed; host 192.168.0.5:5432 "
           "password=hunter2 api_key: abc123 Authorization: Bearer eyJhbGciOi.x.y")
    text = sanitize_text(raw)
    for secret in ("10.10.10.110", "192.168.0.5", "hunter2", "abc123", "eyJhbGciOi"):
        assert secret not in text
    assert "<url>" in text and "<ip>" in text
    assert len(sanitize_text("가" * 900)) == 500


def test_stored_message_is_sanitized(service):
    service.record_ingest_failure(job_id="j", step="embed", exc=ConnectionError("http://10.0.0.1:8001 refused"))
    (row,) = _rows(service)
    assert "10.0.0.1" not in row["message"] and (row["code"], row["sub_code"]) == ("E03", "04")


# ── 관리자 처리 (설계 4절) ─────────────────────────────────────────────────────

def test_only_admin_can_change_status(service):
    _add_user(service, "worker", "user")
    error_id = service.record_query_outcome(outcome_code="no_context", log_id=5)
    with pytest.raises(ErrorLogError):
        service.set_status(error_id, "analyzing", actor="worker")
    with pytest.raises(ErrorLogError):
        service.approve(error_id, actor="worker")


def test_review_required_codes_need_review_before_close(service):
    _add_user(service, "boss", "admin")
    error_id = service.record_ingest_failure(job_id="j2", step="chunk", exc=ValueError("x"))  # E02
    with pytest.raises(ErrorLogError):
        service.approve(error_id, actor="boss")
    service.set_status(error_id, "review", actor="boss", note="재처리 완료")
    row = service.approve(error_id, actor="boss", note="검수 확인")
    assert (row["status"], row["approved_by"], row["action_note"]) == ("closed", "boss", "검수 확인")
    assert row["approved_at"]
    with pytest.raises(ErrorLogError):
        service.set_status(error_id, "open", actor="boss")


def test_non_review_code_can_close_directly_and_reject(service):
    _add_user(service, "boss", "admin")
    upload_id = service.record_upload_rejected(sub_code="02", source_code="DUPLICATE_FILE", message="같은 파일")
    assert service.approve(upload_id, actor="boss")["status"] == "closed"
    query_id = service.record_query_outcome(outcome_code="no_context", log_id=9)
    assert service.approve(query_id, actor="boss", reject=True)["status"] == "rejected"


def test_set_status_rejects_final_status(service):
    _add_user(service, "boss", "admin")
    error_id = service.record_query_outcome(outcome_code="no_context", log_id=3)
    with pytest.raises(ErrorLogError):
        service.set_status(error_id, "closed", actor="boss")


def test_reclassify_unclassified(service):
    _add_user(service, "boss", "admin")
    error_id = service.record_ingest_failure(job_id="j3", step="index", exc=ValueError("?"))
    with pytest.raises(ErrorLogError):
        service.approve(error_id, actor="boss")  # E99는 종결하지 않고 재분류
    row = service.reclassify(error_id, code="E02", sub_code="02", actor="boss")
    assert (row["code"], row["sub_code"], row["severity"]) == ("E02", "02", "medium")
    assert row["detail"]["reclassified_from"] == {"code": "E99", "sub_code": "00"}
    with pytest.raises(ErrorLogError):
        service.reclassify(error_id, code="E03", sub_code="01", actor="boss")


# ── 보관 기간 정리 (설계 6절) ───────────────────────────────────────────────────

def test_purge_deletes_old_final_rows_and_clears_old_detail(service):
    _add_user(service, "boss", "admin")
    old_closed = service.record_upload_rejected(sub_code="03", source_code="X", message="a", filename="a.hwp")
    service.approve(old_closed, actor="boss")
    old_open = service.record_ingest_failure(job_id="j4", step="chunk", exc=ValueError("b"))
    recent_closed = service.record_upload_rejected(sub_code="03", source_code="X", message="c", filename="c.hwp")
    service.approve(recent_closed, actor="boss")
    db = service.repository.db
    db.execute_update(
        "UPDATE tb_error_log SET approved_at = now() - interval '400 days', last_seen_at = now() - interval '400 days' "
        "WHERE error_id = %s", (old_closed,))
    db.execute_update("UPDATE tb_error_log SET last_seen_at = now() - interval '400 days' WHERE error_id = %s",
                      (old_open,))

    deleted, cleared = service.purge_expired()

    remaining = {row["error_id"]: row for row in _rows(service)}
    assert deleted == 1 and old_closed not in remaining
    assert old_open in remaining and recent_closed in remaining  # 처리 중인 행은 지우지 않는다
    assert cleared == 1 and service.repository.get(old_open)["detail"] == {}
    assert remaining[old_open]["message"] == "b"


# ── 기록 지점 연결 ─────────────────────────────────────────────────────────────

def test_query_recorder_records_error_outcome(monkeypatch):
    from app.services import query_recorder as module

    calls = []

    class FakeService:
        def record_query_outcome(self, **kwargs):
            calls.append(kwargs)

    class FakeRepository:
        def log_query(self, **kwargs):
            return 77

    monkeypatch.setattr(module, "get_error_log_service", lambda: FakeService())
    recorder = module.QueryRecorder(FakeRepository())
    request = module.QueryRecord(query="q", user_id="admin", started_at=time.time(), input_mode="voice")
    asyncio.run(recorder.record(request, {"outcome_code": "llm_error", "error": "timeout"}))
    asyncio.run(recorder.record(request, {"outcome_code": "success"}))
    assert calls == [{"outcome_code": "llm_error", "log_id": 77, "input_mode": "voice", "error_message": "timeout"}]


def test_voice_route_records_unavailable_server(monkeypatch):
    import importlib
    import sys

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    # 일부 기존 테스트가 수집 단계에서 sys.modules["app.core.config"]를 stub(Settings 없음)으로 바꿔 둔다.
    # 이 테스트 동안만 실제 설정 모듈을 쓰고, 끝나면 monkeypatch가 되돌린다.
    config_stub = sys.modules.get("app.core.config")
    if config_stub is not None and not hasattr(config_stub, "Settings"):
        monkeypatch.delitem(sys.modules, "app.core.config")
        for name in ("app.routes.voice", "app.utils.security"):
            if name in sys.modules:
                monkeypatch.delitem(sys.modules, name)
        importlib.import_module("app.core.config")
    voice = importlib.import_module("app.routes.voice")
    from app.utils.security import get_current_principal

    calls = []

    class FakeService:
        def record_voice_failure(self, **kwargs):
            calls.append(kwargs)

    monkeypatch.setattr(voice, "_asr_client", None)
    monkeypatch.setattr(voice, "get_error_log_service", lambda: FakeService())
    app = FastAPI()
    app.include_router(voice.router)
    app.dependency_overrides[get_current_principal] = lambda: {"user_id": "admin"}
    response = TestClient(app).post(
        "/voice/transcriptions", files={"audio": ("a.webm", b"123", "audio/webm")}
    )
    assert response.status_code == 503
    assert calls and calls[0]["http_status"] == 503
    # 형식 오류(415)는 사용자 입력 문제라 기록하지 않는다
    calls.clear()
    response = TestClient(app).post("/voice/transcriptions", files={"audio": ("a.txt", b"1", "text/plain")})
    assert response.status_code == 415 and calls == []
