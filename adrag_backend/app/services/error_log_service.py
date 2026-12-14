"""오류 관리(오류 정제 로그) 서비스 — 기록·정제·관리자 처리·보관 기간 정리.

# 2026.12.03(sooyeon.choi) 추가 - 오류 관리 코드 7종 자동 기록
#   - ERROR_LOG_ENABLED=false(기본)면 아무것도 기록하지 않는다(기존 동작 그대로)
#   - 기록은 실패해도 예외를 밖으로 내보내지 않는다(적재·답변·음성 처리를 막지 않음)
#   - message·detail은 정제해서 남긴다: 내부 IP·URL·비밀값을 가리고 500자로 자른다. 질문·문서 원문은 넣지 않는다
#   - 상태 변경·승인은 관리자(role='admin')만. E02·E05는 검수 대기(review)를 거쳐야 종결
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any, Optional

from app.core.config import get_settings
from app.core.error_codes import (
    DRAWING_WARNING_CODES,
    ERROR_CODES,
    EXCLUDED_INPUT_MODES,
    QUERY_OUTCOME_CODES,
    classify_ingest_failure,
)
from app.repositories.error_log_repository import FINAL_STATUSES, OPEN_STATUSES, ErrorLogRepository
from app.utils.datetime import now_kst
from app.utils.log.log import LoggingLogger

logger = LoggingLogger().getLogger(__name__)

MESSAGE_MAX_LENGTH = 500

_URL_RE = re.compile(r"\b[a-zA-Z][a-zA-Z0-9+.-]*://[^\s'\"<>]+")
_IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b")
_SECRET_RE = re.compile(
    r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key|authorization)\b(\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|\S+)"
)
_BEARER_RE = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+")


def sanitize_text(value: Any, max_length: int = MESSAGE_MAX_LENGTH) -> str:
    """사람이 읽을 요약만 남긴다. URL·내부 IP·비밀값을 가리고 공백을 줄여 max_length로 자른다."""
    text = "" if value is None else str(value)
    text = _URL_RE.sub("<url>", text)
    text = _IPV4_RE.sub("<ip>", text)
    text = _BEARER_RE.sub("Bearer ***", text)  # 'Authorization: Bearer <토큰>'에서 토큰까지 가리도록 먼저
    text = _SECRET_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}***", text)
    text = " ".join(text.split())
    return text if len(text) <= max_length else text[: max_length - 1] + "…"


def _sanitize_detail(detail: Optional[dict[str, Any]]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for key, value in (detail or {}).items():
        if value is None:
            continue
        if isinstance(value, str):
            clean[key] = sanitize_text(value, 200)
        elif isinstance(value, (list, tuple)):
            clean[key] = [sanitize_text(item, 200) if isinstance(item, str) else item for item in value][:50]
        else:
            clean[key] = value
    return clean


def _file_ext(filename: Optional[str]) -> Optional[str]:
    suffix = Path(filename or "").suffix.lower().lstrip(".")
    return suffix or None


def _today() -> str:
    return now_kst().date().isoformat()


class ErrorLogError(ValueError):
    """관리자 처리 요청이 규칙에 맞지 않을 때(권한·상태·코드)."""


class ErrorLogService:
    def __init__(self, repository: Optional[ErrorLogRepository] = None, settings=None) -> None:
        self._repository = repository
        self._settings = settings

    @property
    def settings(self):
        return self._settings or get_settings()

    @property
    def repository(self) -> ErrorLogRepository:
        if self._repository is None:
            self._repository = ErrorLogRepository()
        return self._repository

    @property
    def enabled(self) -> bool:
        return bool(getattr(self.settings, "error_log_enabled", False))

    # ── 기록 ──────────────────────────────────────────────────────

    def record(
        self,
        *,
        code: str,
        sub_code: str = "00",
        source_type: str,
        dedup_key: str,
        source_ref: Optional[str] = None,
        source_code: Optional[str] = None,
        document_id: Optional[str] = None,
        version_no: Optional[int] = None,
        message: Any = "",
        detail: Optional[dict[str, Any]] = None,
        aggregate: bool = False,
    ) -> Optional[int]:
        """오류 1건을 기록한다. 꺼져 있거나 실패하면 None(예외를 내보내지 않는다)."""
        if not self.enabled:
            return None
        try:
            definition = ERROR_CODES.get((code, sub_code))
            if definition is None:
                raise ValueError(f"정의되지 않은 오류 코드: {code} {sub_code}")
            return self.repository.upsert(
                code=code,
                sub_code=sub_code,
                severity=definition.severity,
                source_type=source_type,
                dedup_key=dedup_key,
                source_ref=None if source_ref is None else str(source_ref),
                source_code=source_code,
                document_id=document_id,
                version_no=version_no,
                message=sanitize_text(message),
                detail=_sanitize_detail(detail),
                aggregate=aggregate,
            )
        except Exception:
            logger.exception("event=error_log_record status=failed code=%s sub_code=%s", code, sub_code)
            return None

    def record_ingest_failure(self, *, job_id: str, step: Optional[str], exc: BaseException,
                              request: Optional[dict[str, Any]] = None) -> Optional[int]:
        """적재 작업 실패 — E01 01·03, E02, E03 04, E05 01·02, E99."""
        if not self.enabled:
            return None
        request = request or {}
        try:
            code, sub_code, source_code = classify_ingest_failure(exc, step)
        except Exception:
            logger.exception("event=error_log_classify status=failed job_id=%s", job_id)
            code, sub_code, source_code = "E99", "00", type(exc).__name__
        version_no = request.get("version_no")
        return self.record(
            code=code,
            sub_code=sub_code,
            source_type="ingest",
            dedup_key=f"{code}:{sub_code}:{job_id}",
            source_ref=job_id,
            source_code=source_code,
            document_id=request.get("target_document_id"),
            version_no=int(version_no) if version_no is not None else None,
            message=exc,
            detail={
                "step": step,
                "exception": type(exc).__name__,
                "file_ext": _file_ext(request.get("filename")),
                "document_type": request.get("document_type"),
            },
        )

    def record_upload_rejected(self, *, sub_code: str, source_code: str, message: Any,
                               filename: Optional[str] = None, document_id: Optional[str] = None,
                               version_no: Optional[int] = None) -> Optional[int]:
        """작업을 만들기 전에 거부한 업로드 — E01 01·02·03."""
        return self.record(
            code="E01",
            sub_code=sub_code,
            source_type="upload",
            dedup_key=f"E01:{sub_code}:upload:{uuid.uuid4()}",
            source_code=source_code,
            document_id=document_id,
            version_no=version_no,
            message=message,
            detail={"file_ext": _file_ext(filename)},
        )

    def record_drawing_warnings(self, *, document_id: str, version_no: int, warnings: list[dict[str, Any]],
                                job_id: Optional[str] = None) -> Optional[int]:
        """도면 적재 완료 후 경고 — 표제란 누락·글자 깨짐만 E05 03(문서 버전마다 1행)."""
        if not self.enabled:
            return None
        hits = [item for item in warnings or [] if (item or {}).get("code") in DRAWING_WARNING_CODES]
        if not hits:
            return None
        codes = sorted({item["code"] for item in hits})
        missing = sorted({field for item in hits for field in (item.get("missing_fields") or [])})
        return self.record(
            code="E05",
            sub_code="03",
            source_type="ingest",
            dedup_key=f"E05:03:{document_id}:{version_no}",
            source_ref=job_id,
            source_code=",".join(codes),
            document_id=document_id,
            version_no=version_no,
            message="; ".join(str(item.get("message") or item["code"]) for item in hits),
            detail={"warning_codes": codes, "missing_fields": missing},
        )

    def record_query_outcome(self, *, outcome_code: Optional[str], log_id: Optional[int],
                             input_mode: Optional[str] = None, error_message: Any = None) -> Optional[int]:
        """질의 결과 — 장애(E03 01~03)는 코드별 하루 1행, 근거 없음(E04 01)은 질문마다 1행."""
        mapped = QUERY_OUTCOME_CODES.get(outcome_code or "")
        if mapped is None or (input_mode or "") in EXCLUDED_INPUT_MODES:
            return None
        code, sub_code, aggregate = mapped
        if aggregate:
            dedup_key = f"{code}:{sub_code}:{_today()}"
        else:
            dedup_key = f"{code}:{sub_code}:{log_id if log_id is not None else uuid.uuid4()}"
        return self.record(
            code=code,
            sub_code=sub_code,
            source_type="query",
            dedup_key=dedup_key,
            source_ref=None if log_id is None else str(log_id),
            source_code=outcome_code,
            message=error_message or ERROR_CODES[(code, sub_code)].name,
            aggregate=aggregate,
        )

    def record_voice_failure(self, *, http_status: int, source_code: str, message: Any = "") -> Optional[int]:
        """음성 인식 서버 응답 실패·미연결 — E06 01, 하루 1행."""
        return self.record(
            code="E06",
            sub_code="01",
            source_type="voice",
            dedup_key=f"E06:01:{_today()}",
            source_code=source_code,
            message=message or source_code,
            detail={"http_status": http_status},
            aggregate=True,
        )

    # ── 관리자 처리 ──────────────────────────────────────────────

    def _require_admin(self, actor: str) -> None:
        if self.repository.user_role(actor) != "admin":
            raise ErrorLogError(f"관리자 계정만 처리할 수 있습니다: {actor}")

    def _require_open(self, error_id: int) -> dict[str, Any]:
        row = self.repository.get(error_id)
        if row is None:
            raise ErrorLogError(f"오류 기록이 없습니다: {error_id}")
        if row["status"] in FINAL_STATUSES:
            raise ErrorLogError(f"이미 {row['status']} 상태라 바꿀 수 없습니다: {error_id}")
        return row

    def set_status(self, error_id: int, status: str, *, actor: str, note: Optional[str] = None) -> dict[str, Any]:
        """처리 중 상태(open·analyzing·action·review·hold)로 바꾼다. 종결·반려는 approve()로만."""
        if status not in OPEN_STATUSES:
            raise ErrorLogError(f"바꿀 수 있는 상태가 아닙니다: {status} (종결·반려는 approve 사용)")
        self._require_admin(actor)
        self._require_open(error_id)
        self.repository.update_status(error_id, status=status, actor=actor, note=note)
        return self.repository.get(error_id)

    def approve(self, error_id: int, *, actor: str, note: Optional[str] = None,
                reject: bool = False) -> dict[str, Any]:
        """관리자 종결(closed) 또는 반려(rejected, 오류 아님). 검수 필수 코드는 review 상태에서만 종결된다."""
        self._require_admin(actor)
        row = self._require_open(error_id)
        if not reject:
            definition = ERROR_CODES.get((row["code"], row["sub_code"]))
            if row["code"] == "E99":
                raise ErrorLogError("미분류(E99)는 종결하지 않고 재분류합니다(반려는 가능)")
            if definition and definition.review_required and row["status"] != "review":
                raise ErrorLogError(f"{row['code']}는 검수 대기(review)를 거쳐야 종결할 수 있습니다")
        self.repository.update_status(
            error_id, status="rejected" if reject else "closed", actor=actor, note=note, approved=True
        )
        return self.repository.get(error_id)

    def reclassify(self, error_id: int, *, code: str, sub_code: str, actor: str) -> dict[str, Any]:
        """미분류(E99) 기록을 다른 코드로 옮긴다. 이전 코드는 detail.reclassified_from에 남긴다."""
        self._require_admin(actor)
        row = self._require_open(error_id)
        if row["code"] != "E99":
            raise ErrorLogError("미분류(E99) 기록만 재분류할 수 있습니다")
        definition = ERROR_CODES.get((code, sub_code))
        if definition is None or code == "E99":
            raise ErrorLogError(f"재분류할 수 없는 코드입니다: {code} {sub_code}")
        self.repository.reclassify(
            error_id, code=code, sub_code=sub_code, severity=definition.severity, actor=actor,
            previous={"code": row["code"], "sub_code": row["sub_code"]},
        )
        return self.repository.get(error_id)

    # ── 보관 기간 정리 ───────────────────────────────────────────────

    def purge_expired(self) -> tuple[int, int]:
        settings = self.settings
        deleted, cleared = self.repository.purge_expired(
            retention_days=int(getattr(settings, "error_log_retention_days", 365)),
            detail_retention_days=int(getattr(settings, "error_log_detail_retention_days", 90)),
        )
        logger.info("event=error_log_purge status=completed deleted=%s detail_cleared=%s", deleted, cleared)
        return deleted, cleared


def month_range(month: str) -> tuple[str, str]:
    """'2026-12' → ('2026-12-01T00:00:00+09:00', '2027-01-01T00:00:00+09:00')."""
    start = datetime.strptime(month, "%Y-%m").date()
    end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return f"{start.isoformat()}T00:00:00+09:00", f"{end.isoformat()}T00:00:00+09:00"


def get_error_log_service() -> ErrorLogService:
    return ErrorLogService()
