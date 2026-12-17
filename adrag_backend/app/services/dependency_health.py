"""외부 서버(DB·벡터 저장소·모델 서버) 상태 점검과 상태 변화 기록.

- 기동 시 check_all()로 대상마다 한 번씩 확인하고 대상별 1줄을 남긴다.
- 운영 중에는 클라이언트가 호출 결과를 record_call()로 알려 주고, 상태가 바뀔 때만 로그를 남긴다
  (호출마다 남기면 같은 실패가 수백 줄 쌓인다).
- /api/health는 snapshot()을 돌려준다. 장애 상태인 대상은 요청 시 다시 확인한다(30초 간격 제한).
"""

import asyncio
import logging
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Awaitable, Callable, Optional

import httpx

from app.core.http import get_shared_async_client

logger = logging.getLogger(__name__)

# 하나라도 장애면 /api/health가 503
REQUIRED_TARGETS = ("postgres", "qdrant", "embedding", "llm")
CHECK_TIMEOUT_SECONDS = 5.0
RECHECK_INTERVAL_SECONDS = 30.0


@dataclass
class DependencyStatus:
    target: str
    status: str = "unknown"  # ok / down / disabled / unknown
    model: str = ""
    error: str = ""
    checked_at: Optional[datetime] = None
    down_since: Optional[float] = field(default=None, repr=False)
    last_probe: float = field(default=0.0, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "model": self.model or None,
            "error": self.error or None,
            "checked_at": self.checked_at.isoformat(timespec="seconds") if self.checked_at else None,
        }


def _error_text(exc: BaseException) -> str:
    """로그·상태 응답용 오류 요약. 주소가 들어 있는 HTTP 예외 메시지는 쓰지 않는다."""
    name = type(exc).__name__
    if isinstance(exc, httpx.HTTPStatusError):
        return f"{name}: HTTP {exc.response.status_code}"
    if isinstance(exc, httpx.HTTPError):
        return name
    message = " ".join(str(exc).split())
    return f"{name}: {message[:200]}" if message else name


def _is_server_failure(exc: BaseException) -> bool:
    """서버가 응답하지 않거나 5xx를 돌려준 경우만 장애로 본다(4xx는 서버는 살아 있음)."""
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code >= 500
    if isinstance(exc, httpx.TransportError):
        return True
    try:
        import requests
    except ImportError:  # pragma: no cover
        return False
    if isinstance(exc, requests.HTTPError):
        return exc.response is not None and exc.response.status_code >= 500
    return isinstance(exc, (requests.ConnectionError, requests.Timeout))


def _models_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    return f"{base}/models" if base.endswith("/v1") else f"{base}/v1/models"


class DependencyMonitor:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._statuses: dict[str, DependencyStatus] = {}

    def _get(self, target: str) -> DependencyStatus:
        status = self._statuses.get(target)
        if status is None:
            status = self._statuses[target] = DependencyStatus(target=target)
        return status

    def record_call(self, target: str, exc: Optional[BaseException] = None, *, down: Optional[bool] = None) -> None:
        """클라이언트 호출 결과를 반영한다. 상태가 바뀔 때만 로그를 남긴다.

        down을 주지 않으면 exc가 연결 실패·시간 초과·5xx일 때만 장애로 본다.
        """
        if down is None:
            down = exc is not None and _is_server_failure(exc)
        if not down:
            exc = None
        elif exc is None:
            exc = RuntimeError("server error")
        with self._lock:
            status = self._get(target)
            previous = status.status
            status.checked_at = datetime.now()
            if exc is None:
                status.status, status.error = "ok", ""
                down_since, status.down_since = status.down_since, None
            else:
                status.status, status.error = "down", _error_text(exc)
                if previous != "down":
                    status.down_since = time.monotonic()
        if exc is None and previous == "down":
            down_seconds = int(time.monotonic() - down_since) if down_since else 0
            logger.info("event=dependency.state target=%s status=up down_seconds=%s", target, down_seconds)
        elif exc is not None and previous != "down":
            logger.warning("event=dependency.state target=%s status=down error=%s", target, status.error)

    def _set_checked(self, target: str, state: str, model: str, error: str) -> tuple[str, Optional[float]]:
        """반환: (직전 상태, 장애 시작 시각)."""
        with self._lock:
            status = self._get(target)
            previous, down_since = status.status, status.down_since
            if state == "down" and status.status != "down":
                status.down_since = time.monotonic()
            elif state != "down":
                status.down_since = None
            status.status, status.model, status.error = state, model, error
            status.checked_at = datetime.now()
            status.last_probe = time.monotonic()
        return previous, down_since

    async def _probe(
        self,
        target: str,
        model: str,
        probe: Optional[Callable[[], Awaitable[Any]]],
        *,
        recheck: bool = False,
    ) -> str:
        """recheck=True이면 dependency.check 줄 없이 상태가 바뀔 때만 dependency.state를 남긴다."""
        if probe is None:
            self._set_checked(target, "disabled", model, "")
            logger.info("event=dependency.check target=%s status=disabled", target)
            return "disabled"
        started = time.perf_counter()
        try:
            extra = await asyncio.wait_for(probe(), timeout=CHECK_TIMEOUT_SECONDS)
        except Exception as exc:
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            error = _error_text(exc) if not isinstance(exc, asyncio.TimeoutError) else "Timeout"
            self._set_checked(target, "down", model, error)
            if recheck:
                return "down"
            logger.warning(
                "event=dependency.check target=%s status=failed model=%s error=%s elapsed_ms=%s",
                target, model or "-", error, elapsed_ms,
            )
            return "down"
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        previous, down_since = self._set_checked(target, "ok", model, "")
        if previous == "down":
            down_seconds = int(time.monotonic() - down_since) if down_since else 0
            logger.info("event=dependency.state target=%s status=up down_seconds=%s", target, down_seconds)
        if recheck:
            return "ok"
        suffix = f" {extra}" if isinstance(extra, str) and extra else ""
        logger.info(
            "event=dependency.check target=%s status=ok model=%s elapsed_ms=%s%s",
            target, model or "-", elapsed_ms, suffix,
        )
        return "ok"

    async def check_all(self, settings) -> dict[str, str]:
        """모든 대상을 동시에 확인한다. 반환: {target: ok/down/disabled}."""
        probes = _build_probes(settings)
        results = await asyncio.gather(
            *(self._probe(target, model, probe) for target, (model, probe) in probes.items())
        )
        return dict(zip(probes.keys(), results))

    async def recheck_down(self, settings) -> None:
        """장애 상태인 대상만 다시 확인한다(대상별 RECHECK_INTERVAL_SECONDS 간격 제한)."""
        now = time.monotonic()
        with self._lock:
            targets = [
                s.target for s in self._statuses.values()
                if s.status == "down" and now - s.last_probe >= RECHECK_INTERVAL_SECONDS
            ]
        if not targets:
            return
        probes = _build_probes(settings)
        await asyncio.gather(*(self._probe(t, *probes[t], recheck=True) for t in targets if t in probes))

    def snapshot(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return {target: status.to_dict() for target, status in sorted(self._statuses.items())}

    def required_down(self) -> list[str]:
        with self._lock:
            return [t for t in REQUIRED_TARGETS if self._statuses.get(t, DependencyStatus(t)).status == "down"]


def _http_probe(url: str, headers: Optional[dict[str, str]] = None) -> Callable[[], Awaitable[None]]:
    async def probe() -> None:
        response = await get_shared_async_client().get(url, headers=headers or {}, timeout=CHECK_TIMEOUT_SECONDS)
        response.raise_for_status()
    return probe


def _bearer(key: Optional[str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"} if key else {}


def _build_probes(settings) -> dict[str, tuple[str, Optional[Callable[[], Awaitable[Any]]]]]:
    """대상 → (모델 이름, 확인 함수). 주소가 비어 있으면 확인 함수 None(disabled)."""

    async def postgres() -> str:
        from app.repositories.database import get_database_manager
        await asyncio.to_thread(get_database_manager().execute_query, "SELECT 1")
        return ""

    def model_server(url: Optional[str], key: Optional[str]):
        return _http_probe(_models_url(url), _bearer(key)) if url else None

    qdrant_url = f"http://{settings.qdrant_host}:{settings.qdrant_port}/readyz" if settings.qdrant_host else None
    docling_host = (getattr(settings, "docling_parser_host", "") or "").rstrip("/")
    return {
        "postgres": ("", postgres),
        "qdrant": ("", _http_probe(qdrant_url) if qdrant_url else None),
        "embedding": (settings.embedding_model_name, model_server(settings.embedding_api_url, settings.embedding_api_key)),
        "llm": (settings.vllm_model_name, model_server(settings.vllm_api_url, settings.vllm_api_key)),
        "reranker": (settings.reranker_model_name, model_server(settings.reranker_api_url, settings.reranker_api_key)),
        "vlm": (
            getattr(settings, "vlm_model_name", ""),
            model_server(getattr(settings, "vlm_api_url", ""), getattr(settings, "vlm_api_key", "")),
        ),
        # ASR 클라이언트와 같이 키가 없으면 LLM 키를 쓴다
        "asr": (
            getattr(settings, "voice_asr_model_name", ""),
            model_server(
                getattr(settings, "voice_asr_api_url", None),
                getattr(settings, "voice_asr_api_key", None) or settings.vllm_api_key,
            ),
        ),
        "docling": ("", _http_probe(f"{docling_host}/health") if docling_host else None),
    }


_monitor = DependencyMonitor()


def get_dependency_monitor() -> DependencyMonitor:
    return _monitor


def record_call(target: str, exc: Optional[BaseException] = None, *, down: Optional[bool] = None) -> None:
    _monitor.record_call(target, exc, down=down)


@asynccontextmanager
async def tracked_call(target: str):
    """블록 안의 HTTP 호출 결과를 상태 감시에 반영한다."""
    try:
        yield
    except Exception as exc:
        _monitor.record_call(target, exc)
        raise
    _monitor.record_call(target)
