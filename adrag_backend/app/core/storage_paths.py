"""파일 저장 폴더 계산.

원본 보관 폴더 UPLOADED_FILES_BASE_DIR(<데이터>/data)를 기준으로 정한다.

    원본 보관 = UPLOADED_FILES_BASE_DIR                         (예: /data/data)
    청크 결과 = <상위 폴더>/chunk          (예: /data/chunk)
    적재 대기 = <상위 폴더>/db/ingest_jobs (예: /data/db/ingest_jobs)

2026.12.16(sooyeon.choi) 수정 - CHUNK_OUTPUT_DIR·INGEST_QUEUE_DIR 환경 설정 삭제(설정값 정비).
설정 객체에 chunk_output_dir·ingest_queue_dir 속성이 있으면(테스트용 가짜 설정) 그 값을 먼저 쓴다.

테스트가 ``app.core.config`` 모듈을 가짜로 바꿔 끼우는 경우가 있어서 config에 두지 않고 따로 둔다.
"""

from pathlib import Path


def get_file_storage_dir(settings) -> Path:
    """원본 업로드 파일 보관 폴더."""
    return Path(settings.uploaded_files_base_dir)


def _data_root(settings) -> Path:
    return get_file_storage_dir(settings).parent


def get_chunk_output_dir(settings) -> Path:
    """청크 결과 저장 폴더."""
    value = getattr(settings, "chunk_output_dir", "") or ""
    return Path(value) if value.strip() else _data_root(settings) / "chunk"


def get_ingest_queue_dir(settings) -> Path:
    """업로드 파일을 잠시 두는 적재 대기 폴더."""
    value = getattr(settings, "ingest_queue_dir", "") or ""
    return Path(value) if value.strip() else _data_root(settings) / "db" / "ingest_jobs"
