import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core.storage_paths import get_chunk_output_dir, get_file_storage_dir, get_ingest_queue_dir


@pytest.mark.parametrize(
    "uploaded, chunk, queue",
    [
        ("/data/data", "/data/chunk", "/data/db/ingest_jobs"),                 # 운영 .env 값
        ("instance/data", "instance/chunk", "instance/db/ingest_jobs"),        # 로컬·dev 기본값
    ],
)
def test_default_folders(uploaded, chunk, queue):
    settings = SimpleNamespace(uploaded_files_base_dir=uploaded, chunk_output_dir="", ingest_queue_dir="")
    assert get_file_storage_dir(settings) == Path(uploaded)
    assert get_chunk_output_dir(settings) == Path(chunk)
    assert get_ingest_queue_dir(settings) == Path(queue)


def test_explicit_dirs_override_defaults(tmp_path):
    settings = SimpleNamespace(
        uploaded_files_base_dir=str(tmp_path / "data"),
        chunk_output_dir=str(tmp_path / "elsewhere" / "chunk"),
        ingest_queue_dir=str(tmp_path / "queue"),
    )
    assert get_chunk_output_dir(settings) == tmp_path / "elsewhere" / "chunk"
    assert get_ingest_queue_dir(settings) == tmp_path / "queue"


def test_settings_without_new_fields_use_defaults():
    """테스트용 가짜 settings처럼 새 항목이 없어도 기본 규칙으로 계산한다."""
    settings = SimpleNamespace(uploaded_files_base_dir="/data/data")
    assert get_chunk_output_dir(settings) == Path("/data/chunk")
    assert get_ingest_queue_dir(settings) == Path("/data/db/ingest_jobs")


def test_settings_defaults():
    """config.py의 폴더 항목 기본값을 확인한다.

    다른 테스트가 sys.modules의 app.core.config를 가짜로 바꿔 끼울 수 있어서 파일에서 직접 읽는다.
    """
    path = Path(__file__).resolve().parents[1] / "app" / "core" / "config.py"
    spec = importlib.util.spec_from_file_location("_config_for_storage_paths_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fields = module.Settings.model_fields
    # 2026.12.16(sooyeon.choi) 수정 - CHUNK_OUTPUT_DIR·INGEST_QUEUE_DIR 설정 삭제(원본 보관 폴더 기준 계산으로 고정)
    assert "chunk_output_dir" not in fields and "ingest_queue_dir" not in fields
    assert {"chunk_output_dir", "ingest_queue_dir"} <= module.REMOVED_ENV_KEYS
    assert fields["uploaded_files_base_dir"].default == "instance/data"
