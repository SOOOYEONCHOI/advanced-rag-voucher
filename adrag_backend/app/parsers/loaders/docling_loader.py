"""
Docling API 기반 범용 문서 로더
레퍼런스: reference_code/Chatbot_Backend_v1/app/services/pdf_chunking/document/pdf_loader.py
         (load_pdf_with_docling_api, _map_docling_result)

GPU 서버의 Docling API를 호출하여 PDF/DOCX/PPTX/이미지 등을 파싱합니다.
2026.12.16(sooyeon.choi) 수정 - 엑셀은 엑셀 전용 처리기에서만 처리한다(스프레드시트 IR 매퍼·resource 회신 설정 삭제).
비동기 Job 폴링 방식으로 처리합니다.
"""

import time
import logging
from pathlib import Path
# 2026.11.09(sooyeon.choi) 삭제 - 미사용 import(typing.List)

import requests

from .base import BaseDocumentLoader, MdMeta
from ..utils.text_cleaner import normalize_markdown_table_separators, rm_unnecessary_char

logger = logging.getLogger(__name__)

# 2026.12.16(sooyeon.choi) 수정 - 환경 변수 직접 읽기(DOCLING_PARSER_HOST·DOCLING_API_KEY) 삭제.
#   인자가 없으면 설정 객체(app.core.config)의 값을 쓴다
# 2026.12.16(sooyeon.choi) 수정 - resource 회신(callback_url·resource_delivery 설정) 삭제: resource를 만드는 것은
#   파서의 스프레드시트 경로뿐이고 엑셀은 백엔드 excel_ingest가 처리한다. 파서는 resource_delivery가 없으면 push로 보고
#   콜백 주소를 검사하므로 pull을 고정으로 보낸다(보관할 resource가 없어 아무것도 남지 않음).
_RESOURCE_DELIVERY = "pull"

_API_PARSE = "/api/parse"
_API_JOB   = "/api/job"

class DoclingApiLoader(BaseDocumentLoader):
    """
    GPU 서버의 Docling API를 사용하는 범용 문서 로더.

    지원 포맷: PDF, DOCX, PPTX, PNG/JPG/TIFF/BMP/WEBP
    모든 포맷을 마크다운으로 변환하여 반환.
    """

    def __init__(
        self,
        host: str = "",
        api_key: str = "",
        poll_interval: float = 2.0,   # 폴링 간격(초)
        max_wait_seconds: int = 1200,
        connect_timeout: int = 10,
        read_timeout: int = 1200,
    ):
        from app.core.config import get_settings

        settings = get_settings()
        self.host = host or getattr(settings, "docling_parser_host", "")
        self.api_key = api_key or getattr(settings, "docling_api_key", "")
        self.poll_interval = poll_interval
        self.max_retries = int(max_wait_seconds / poll_interval)
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout

        if not self.host:
            raise ValueError(
                "Docling API 호스트가 설정되지 않았습니다. "
                "환경변수 DOCLING_PARSER_HOST를 설정하거나 host 파라미터를 전달하세요."
            )

    def load(self, file_path: str) -> MdMeta:
        """
        파일을 Docling API로 파싱하여 페이지별 마크다운 메타데이터 반환.

        Args:
            file_path: 처리할 파일 경로

        Returns:
            MdMeta (List[{"text": str, "metadata": dict}])
        """
        ext = Path(file_path).suffix.lstrip(".").lower()
        load_start = time.perf_counter()
        logger.info("[PARSE][step=docling_api] 시작 file=%s ext=%s", file_path, ext)

        headers = {}
        if self.api_key:
            headers["X-API-KEY"] = self.api_key

        # 1. 파일 업로드 및 Job 생성
        try:
            job_id = self._submit_job(file_path, headers)
        except _SyncResponse as e:
            mapped = self._map_result(e.results, file_path, ext)
            logger.info(
                "[PARSE][step=docling_api] 완료 mode=sync pages=%s elapsed=%.2fs",
                len(mapped),
                time.perf_counter() - load_start,
            )
            return mapped

        # 2. Job 폴링
        result_data = self._poll_job(job_id, headers)

        # 3. 결과 매핑
        mapped = self._map_result(result_data, file_path, ext)
        logger.info(
            "[PARSE][step=docling_api] 완료mode=job job_id=%s pages=%s elapsed=%.2fs",
            job_id,
            len(mapped),
            time.perf_counter() - load_start,
        )
        return mapped

    def _submit_job(self, file_path: str, headers: dict) -> str:
        """파일을 업로드하고 Job ID를 반환"""
        api_url = f"{self.host}{_API_PARSE}"
        submit_start = time.perf_counter()
        form_data = {"resource_delivery": _RESOURCE_DELIVERY}
        try:
            with open(file_path, "rb") as f:
                response = requests.post(
                    api_url,
                    files={"file": f},
                    data=form_data,
                    headers=headers,
                    timeout=(self.connect_timeout, self.read_timeout),
                )
        except FileNotFoundError:
            raise FileNotFoundError(f"파일을 찾을 수 없습니다: {file_path}")

        if response.status_code not in (200, 202):
            raise RuntimeError(f"Docling API 요청 실패: {response.status_code} - {response.text}")

        res_data = response.json()
        job_id = res_data.get("job_id")

        if not job_id:
            # 동기 응답인 경우 (예외적 상황)
            if "results" in res_data:
                logger.info(
                    "[PARSE][step=docling_submit] 완료 mode=sync status_code=%s elapsed=%.2fs",
                    response.status_code,
                    time.perf_counter() - submit_start,
                )
                raise _SyncResponse(res_data["results"])
            raise RuntimeError(f"Job ID를 응답받지 못했습니다: {res_data}")

        logger.info(
            "[PARSE][step=docling_submit] 완료job_id=%s status_code=%s elapsed=%.2fs",
            job_id,
            response.status_code,
            time.perf_counter() - submit_start,
        )
        return job_id

    def _poll_job(self, job_id: str, headers: dict) -> dict:
        """Job이 완료될 때까지 폴링하여 결과 데이터 반환"""
        status_url = f"{self.host}{_API_JOB}/{job_id}"
        result_url = f"{self.host}{_API_JOB}/{job_id}/result"
        poll_start = time.perf_counter()

        for _ in range(self.max_retries):
            time.sleep(self.poll_interval)
            try:
                status_res = requests.get(status_url, headers=headers, timeout=60)
                if status_res.status_code != 200:
                    logger.info(f"상태 조회 실패 (Code: {status_res.status_code})")
                    continue

                data = status_res.json()
                status = data.get("status")

                if status == "completed":
                    logger.info(
                        "[PARSE][step=docling_poll] 완료 job_id=%s elapsed=%.2fs",
                        job_id,
                        time.perf_counter() - poll_start,
                    )
                    result_res = requests.get(result_url, headers=headers, timeout=self.read_timeout)
                    if result_res.status_code == 200:
                        return result_res.json()
                    raise RuntimeError(f"결과 조회 실패: {result_res.status_code} - {result_res.text}")
                elif status == "failed":
                    raise RuntimeError(f"Docling Job 실패: {data.get('error')}")
                else:
                    logger.debug(f"Job 진행 중... ({status})")

            except requests.exceptions.RequestException as e:
                logger.info(f"폴링 중 통신 오류 (재시도): {e}")
                continue

        raise TimeoutError(f"Docling Job 시간 초과 (최대 {self.max_retries * self.poll_interval}초)")

    def _map_result(self, docling_output: dict, file_path: str, file_type: str) -> MdMeta:
        """
        Docling API 응답을 내부 MdMeta 포맷으로 변환.

        예상 응답 구조:
        {
            "pages": [{"page_no": 1, "markdown": "..."}, ...],
            "num_pages": 10
        }

        헤더(#) 처리 전략:
        - 2026.12.14(sooyeon.choi) 수정 - 모든 형식에서 docling 헤더를 지우지 않는다.
          promote_headers()가 법령 패턴이면 법령 수준으로, 아니면 "## "로 다시 매기고,
          법령·매뉴얼 청커와 유형 판정은 strip_docling_heading_marks()로 표시를 떼고 본다.
        """
        result: MdMeta = []
        pages = docling_output.get("pages", [])
        total_pages = docling_output.get("num_pages", len(pages))

        for page_item in pages:
            page_num = page_item.get("page_no")
            md_text = page_item.get("markdown", "")

            if md_text:
                # 2026.12.14(sooyeon.choi) 수정 - PDF/DOCX/이미지의 # 헤더 제거 삭제(docling 헤더 보존)
                final_text = rm_unnecessary_char(normalize_markdown_table_separators(md_text))
            else:
                final_text = ""

            page_metadata = dict(page_item.get("metadata", {}))
            page_metadata.update({
                "page": page_num,
                "page_count": total_pages,
                "file_path": file_path,
                "file_type": file_type,
            })
            result.append({
                "text": final_text,
                "metadata": page_metadata,
            })

        logger.info(
            "[PARSE][step=docling_map] 완료 pages=%s file_type=%s",
            len(result),
            file_type,
        )
        return result


class _SyncResponse(Exception):
    """Docling API 동기 응답 처리용 내부 예외"""
    def __init__(self, results):
        self.results = results
