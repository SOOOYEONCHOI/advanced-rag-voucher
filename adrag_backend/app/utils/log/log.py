"""날짜별 애플리케이션 로그 설정.

진입점(main.py, init_database.py)에서 configure_logging()을 한 번 호출하고,
각 모듈은 logging.getLogger(__name__)만 쓴다.
"""

import json
import logging
import logging.config
import os
import re
import sys
from contextvars import ContextVar
from datetime import date, datetime, timedelta
from pathlib import Path

# 요청·작업 단위로 로그 줄을 묶는 값(HTTP 요청은 미들웨어, 적재 작업은 job-<id>)
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

# 접근 로그에서 뺄 경로(헬스 체크, 답변 사진·원문 파일, 적재 진행 조회). 실패 응답은 남긴다
_ACCESS_LOG_SKIP_PREFIXES = (
    "/health",
    "/api/health",
    "/api/spreadsheet-resources/",
    "/api/ingest/manual-display/file/",
    "/api/ingest/jobs/",
)


class DailyFileHandler(logging.Handler):
    """YYYYMMDD_LOG_<LABEL>.log에 바로 쓰고 자정에 파일을 바꾼다."""

    _NAME_RE = re.compile(r"^(\d{8})_LOG_(DEBUG|INFO|ERROR)\.log$")

    def __init__(self, directory: str, label: str, retention_days: int, encoding="utf-8"):
        super().__init__()
        self.directory = Path(directory)
        self.label = label.upper()
        self.retention_days = int(retention_days)
        self.encoding = encoding
        self.terminator = "\n"
        self._date = ""
        self._stream = None
        self.directory.mkdir(parents=True, exist_ok=True)
        self._delete_expired()

    def emit(self, record):
        try:
            current_date = datetime.now().strftime("%Y%m%d")
            if current_date != self._date:
                self._switch_file(current_date)
            self._stream.write(self.format(record) + self.terminator)
            self._stream.flush()
        except Exception:
            self.handleError(record)

    def _switch_file(self, current_date: str) -> None:
        if self._stream:
            self._stream.close()
        path = self.directory / f"{current_date}_LOG_{self.label}.log"
        self._stream = path.open("a", encoding=self.encoding)
        self._date = current_date
        self._delete_expired()

    def _delete_expired(self) -> None:
        cutoff = date.today() - timedelta(days=self.retention_days)
        for path in self.directory.glob(f"*_LOG_{self.label}.log"):
            match = self._NAME_RE.fullmatch(path.name)
            if not match:
                continue
            try:
                file_date = datetime.strptime(match.group(1), "%Y%m%d").date()
                if file_date < cutoff:
                    path.unlink()
            except (OSError, ValueError):
                continue

    def close(self) -> None:
        if self._stream:
            self._stream.close()
            self._stream = None
        super().close()


class DebugOnlyFilter(logging.Filter):
    def filter(self, record):
        return record.levelno == logging.DEBUG


class InfoWarningFilter(logging.Filter):
    def filter(self, record):
        return logging.INFO <= record.levelno < logging.ERROR


class RequestIdFilter(logging.Filter):
    """레코드에 request_id를 붙인다(포맷의 %(request_id)s)."""

    def filter(self, record):
        record.request_id = request_id_var.get()
        return True


class AccessLogPathFilter(logging.Filter):
    """uvicorn 접근 로그에서 자주 호출되는 정상 응답 경로를 뺀다."""

    def filter(self, record):
        args = record.args
        if not isinstance(args, tuple) or len(args) < 5:
            return True
        path, status = str(args[2]), args[4]
        try:
            if int(status) >= 400:
                return True
        except (TypeError, ValueError):
            return True
        return not path.startswith(_ACCESS_LOG_SKIP_PREFIXES)


_configured = False


def configure_logging() -> None:
    """logger.json을 읽어 로그를 설정한다. 두 번째 호출부터는 아무것도 하지 않는다."""
    global _configured
    if _configured:
        return
    from app.core.config import LOG_ERROR_RETENTION_DAYS, LOG_PATH, LOG_RETENTION_DAYS

    try:
        level = os.getenv("LOG_LEVEL", "INFO").strip().upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError(f"Invalid LOG_LEVEL: {level}")
        with (Path(__file__).parent / "logger.json").open(encoding="utf-8") as handle:
            config = json.load(handle)
        for name in ("file_debug", "file_info", "file_error"):
            config["handlers"][name]["directory"] = LOG_PATH

        config["handlers"]["file_debug"]["retention_days"] = LOG_RETENTION_DAYS
        config["handlers"]["file_info"]["retention_days"] = LOG_RETENTION_DAYS
        config["handlers"]["file_error"]["retention_days"] = LOG_ERROR_RETENTION_DAYS
        config["handlers"]["console"]["level"] = level
        config["root"]["level"] = level
        logging.config.dictConfig(config)
        logging.getLogger("uvicorn.access").addFilter(AccessLogPathFilter())
    except Exception as exc:
        logging.basicConfig(
            level=logging.INFO,
            format="[%(asctime)s][%(levelname)s][%(name)s] %(message)s",
            handlers=[logging.StreamHandler(sys.stderr)],
            force=True,
        )
        logging.getLogger(__name__).exception("event=config.logging status=failed error=%s", exc)
    _configured = True
