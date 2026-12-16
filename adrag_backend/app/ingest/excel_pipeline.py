"""엑셀 적재 조립 — excel_ingest 결과를 적재 파이프라인의 parse_result·사진 배치로 바꾼다 (F-3-01~04 / R2-1~3·R3-1·R3-2).

2026.12.16(sooyeon.choi) 추가 - ``ChunkStep._run_excel_ingest``(app/services/ingest_pipeline.py)에 있던 조립 로직을 옮겼다(동작 동일).
  순서: 엑셀 처리(run_excel_ingest) → 사진 배치 계획(resource_id 발급) → 흐름도 구역 그림 → 셀 위치 기준 사진 연결
  → 적재 청크 변환(긴 청크 분할) → parse_result·요약. 사진 파일 저장과 DB 기록은 IndexStep이 한 트랜잭션에서 한다.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Optional

from app.ingest.excel_chunks import EXCEL_ENGINE, excel_chunks_to_documents
from app.ingest.excel_images import ExcelImagePlan, add_flow_images, link_excel_images, plan_excel_images
from app.ingest.excel_runner import ExcelIngestOptions, run_excel_ingest
from app.ingest.records import flow_graph_rows

logger = logging.getLogger(__name__)


@dataclass
class ExcelParseOutput:
    parse_result: dict[str, Any]          # EmbedStep·IndexStep이 쓰는 형식(docling 경로와 같은 키)
    image_plan: ExcelImagePlan            # 사진 자원 행·원본 바이트(IndexStep에서 저장)
    flow_graphs: list[dict[str, Any]]     # tb_flow_graphs 행
    doc_key: str
    summary: dict[str, Any]               # 작업 결과(tb_ingest_jobs.result_json)·버전 요약


def build_excel_parse_result(
    file_path: str,
    filename: str,
    *,
    document_id: str,
    version_no: int,
    job_id: str,
    settings,
    product_model: Optional[str] = None,
    requested_doc_type: str = "auto",
) -> ExcelParseOutput:
    """엑셀 파일 하나를 처리해 적재용 결과를 만든다. 적재할 청크가 없으면 ``ValueError``."""
    output = run_excel_ingest(
        file_path, filename, job_id, settings.md_save_dir,
        model=product_model, options=ExcelIngestOptions.from_settings(settings),
    )
    # 2026.10.16 추가 - Phase 2: 사진 배치(resource_id 발급)·청크↔사진 연결·긴 청크 분할
    # 2026.10.19 수정 - 사진 ID·청크 ID에 실제 버전 사용(최신본 변경)
    parse_job_id = f"excel-{job_id}"
    image_plan = plan_excel_images(output.result, document_id, version_no, parse_job_id=parse_job_id)
    # 2026.11.26(sooyeon.choi) 추가 - 흐름도 구역 그림을 사진 자원 행으로(흐름 청크에만 연결)
    flow_image_resources = add_flow_images(
        image_plan, output.flow_images, document_id, version_no, parse_job_id=parse_job_id,
    )
    # 2026.10.22(sooyeon.choi) 추가 - 장식·양식 머리글을 뺀 모든 사진을 셀 위치 기준으로 청크에 연결
    image_links = link_excel_images(output.result, image_plan)
    if image_links.summary["unlinked"]:
        logger.warning("[INGEST][excel] 청크에 연결하지 못한 사진 %d건: %s",
                       image_links.summary["unlinked"], image_links.summary["unlinked_resource_ids"])
    chunks = excel_chunks_to_documents(
        output.result.chunks,
        max_chunk_size=settings.max_chunk_size or 0,
        resource_ids_by_index=image_links.by_chunk,
        keep_indexes=image_links.keep_image_chunks,
        flow_image_resources=flow_image_resources,
    )
    if not chunks:
        raise ValueError("엑셀에서 적재할 내용을 찾지 못했습니다. 시트 내용을 확인해 주세요.")
    summary = output.summary()
    summary["image_links"] = image_links.summary
    return ExcelParseOutput(
        parse_result={
            "chunks": chunks,
            "doc_type": "spreadsheet",
            "requested_doc_type": requested_doc_type,
            "doc_type_source": EXCEL_ENGINE,
            "detection_details": None,
            "is_law": False,
            "is_manual": False,
            "total_pages": summary["sheet_count"],
            "chunk_count": len(chunks),
        },
        image_plan=image_plan,
        # 2026.11.26(sooyeon.choi) 수정 - 흐름도 보강본이 있으면 그 그래프를 저장
        flow_graphs=flow_graph_rows(output.result.ir, output.flow_graphs),
        doc_key=output.doc_key,
        summary=summary,
    )
