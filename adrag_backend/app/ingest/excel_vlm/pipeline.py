"""적재 파이프라인용 흐름도 보강 진입점.

적재에서는 **L1 좌표 보강 + 공정단계 이름 매칭**만 한다(결정적, VLM 없음).
- ``flowchart_geom_enabled=false``면 이 모듈을 부르지 않는다 → 청크·``tb_flow_graphs``·로그가 바뀌지 않는다.
- VLM 판정(``needs_vlm``)은 좌표로 못 찾은 선이 남았을 때만 참. 적재 중 VLM 호출은 아직 연결하지 않았다
  (``EXCEL_VLM_ENABLED``여도 ``pending(vlm)``으로 남김). TODO(결정필요: 다른 파일에서 선이 남는 경우가 나오면 적재 중 VLM 호출 연결)
- 시트 하나가 실패해도 그 시트는 excel_ingest 결과(XML 청크) 그대로 두고 적재는 계속한다(``keep_xml``).
- 로그에는 건수·시간만 남긴다(도형 문구·이미지·응답 원문 없음).
- 흐름도 그림(``image_options``, FLOWCHART_IMAGE_ENABLED): 흐름도를 도형 묶음 구역마다 PNG로
  렌더링(LibreOffice, 시트 미리보기 워커)하고 흐름 청크 ``meta.flow_image_keys``에 구역 키를 단다. 사진 자원 행·resource_id는
  문서 ID·버전을 아는 적재 파이프라인에서 만든다(``app.ingest.excel_images.add_flow_images``). 렌더링 실패는 그림 없이 계속.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from app.ingest.excel_vlm.flowchart.chunks import build_flow_chunks
from app.ingest.excel_vlm.flowchart.decide import needs_vlm
from app.ingest.excel_vlm.flowchart.geometry import load_sheet_xml, reinforce_flow_graph
from app.ingest.excel_vlm.flowchart.mermaid import write_markdown
from app.ingest.excel_vlm.flowchart.render_plan import image_segments
from app.ingest.excel_vlm.flowchart.stage_match import match_stages_by_name

logger = logging.getLogger(__name__)


@dataclass
class FlowchartImageOptions:
    """흐름도 그림 렌더링 설정(시트 미리보기 워커와 같은 실행 파일)."""
    work_root: str
    python_executable: str
    soffice_executable: str
    timeout_seconds: int
    dpi: int = 150


@dataclass
class FlowchartEnrichment:
    graphs: dict[str, dict[str, Any]] = field(default_factory=dict)   # 시트명 → 보강 그래프(tb_flow_graphs 저장용)
    summary: dict[str, Any] = field(default_factory=dict)              # 등록 결과 요약 summary["flowchart"]
    # 흐름도 그림: {"key", "sheet", "range", "rows", "label", "png", "width", "height"} (구역 순서)
    images: list[dict[str, Any]] = field(default_factory=list)


def _ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


def enrich_flowcharts(
    result,
    source_path: str,
    *,
    doc_key: str,
    model: Optional[str] = None,
    filename: str = "",
    append_stage_flow: bool = True,
    vlm_enabled: bool = False,
    image_options: Optional[FlowchartImageOptions] = None,
) -> FlowchartEnrichment:
    """``result.chunks``를 흐름도 청크로 바꿔 넣는다(``ParseResult`` 객체의 청크 목록만 교체, IR은 그대로)."""
    started = time.perf_counter()
    enrichment = FlowchartEnrichment()
    targets = []
    for section in result.ir.get("sections", []):
        if section.get("section_type") != "flowchart" or not section.get("flow_graph"):
            continue
        sheet = section["name"]
        target: dict[str, Any] = {"kind": "flowchart", "sheet": sheet, "status": "done"}
        t0 = time.perf_counter()
        try:
            loaded = load_sheet_xml(source_path, sheet)
            if loaded is None:
                raise ValueError("drawing 없음")
            graph = reinforce_flow_graph(section["flow_graph"], *loaded, steps=section.get("steps"))
            target["geom_ms"] = _ms(t0)
            t1 = time.perf_counter()
            graph, by_name = match_stages_by_name(graph, section.get("steps") or [])
            target["name_ms"] = _ms(t1)
            need, reason = needs_vlm(graph)
            graph["vlm_status"] = ("pending(vlm)" if vlm_enabled else "skipped:disabled") if need else "skipped:not_needed"
            graph["vlm_reason"] = reason
            # 적재 중 VLM 호출은 아직 없다. 호출을 연결하면 vlm_called·vlm_ms를 실제 값으로 채운다.
            target.update(vlm_needed=need, vlm_called=False, vlm_ms=0)
            logger.info(
                "event=ingest.excel step=flowchart_vlm status=%s filename=%s sheet=%s needed=%s called=%s vlm_ms=%d reason='%s'",
                graph["vlm_status"], filename, sheet, need, target["vlm_called"], target["vlm_ms"], reason,
            )
            t2 = time.perf_counter()
            chunks, counts = build_flow_chunks(result.chunks, section, graph, doc_key=doc_key, model=model,
                                               append_stage_flow=append_stage_flow)
            target["chunk_ms"] = _ms(t2)
            if image_options is not None:
                chunks = _add_images(enrichment, target, chunks, source_path, section, graph, loaded[0], image_options,
                                     filename)
        except Exception as exc:  # 시트 단위로 XML 결과 유지
            target.update(status="failed", error=type(exc).__name__, total_ms=_ms(t0))
            logger.warning("event=ingest.excel step=flowchart status=degraded detail='XML 결과 유지' filename=%s sheet=%s error=%s total_ms=%d",
                           filename, sheet, type(exc).__name__, target["total_ms"], exc_info=True)
            targets.append(target)
            continue
        result.chunks = chunks
        enrichment.graphs[sheet] = graph
        geom = graph["geom"]
        target.update(
            total_ms=_ms(t0), unresolved_before=geom["unresolved_before"], unresolved_after=geom["unresolved_after"],
            edges_geom=geom["edges_added"], labels=f"{geom['labels_attached']}/{geom['labels_total']}",
            stage_geom=geom["stage_changed"], stage_name=by_name, vlm_status=graph["vlm_status"], **counts,
        )
        logger.debug(
            "event=ingest.excel step=flowchart status=target_done filename=%s sheet=%s geom_ms=%d name_ms=%d chunk_ms=%d total_ms=%d "
            "unresolved=%d->%d edges_geom=%d labels=%s stage_geom=%d stage_name=%d branches=%d stage_lines=%d "
            "overview_replaced=%d vlm=%s reason=%s images=%s image_ms=%s",
            filename, sheet, target["geom_ms"], target["name_ms"], target["chunk_ms"], target["total_ms"],
            geom["unresolved_before"], geom["unresolved_after"], geom["edges_added"], target["labels"],
            geom["stage_changed"], by_name, counts["branches"], counts["stage_lines"], counts["overview_replaced"],
            graph["vlm_status"], reason, target.get("images", "-"), target.get("image_ms", "-"),
        )
        targets.append(target)
    enrichment.summary = {"total_ms": _ms(started), "targets": targets}
    return enrichment


def _add_images(enrichment, target, chunks, source_path, section, graph, drawing_root, options, filename):
    """구역별 PNG를 만들고 흐름 청크에 구역 키를 단다. 실패하면 그림 없이 청크를 그대로 돌려준다."""
    from app.ingest.excel_vlm.render import render_range_png  # LibreOffice 워커(무거운 의존성)는 켰을 때만

    started = time.perf_counter()
    sheet = section["name"]
    segments = image_segments(drawing_root, graph)
    if not segments:  # 구역을 못 나누면 흐름도 전체 한 장(흐름 청크 범위)
        whole = next((c["meta"].get("shape_range") for c in chunks
                      if c.get("sheet") == sheet and c.get("content_type") == "flow_overview"), None)
        segments = [{"rows": None, "range": whole, "node_ids": [n["id"] for n in graph.get("nodes") or []]}] if whole else []
    images: list[dict[str, Any]] = []
    node_key: dict[str, str] = {}
    try:
        stage_of = {n["id"]: n.get("stage_no") for n in graph.get("nodes") or []}
        for i, segment in enumerate(segments, 1):
            rendered = render_range_png(source_path, sheet, segment["range"], work_root=options.work_root,
                                        python_executable=options.python_executable,
                                        soffice_executable=options.soffice_executable,
                                        timeout_seconds=options.timeout_seconds, dpi=options.dpi)
            stages = sorted({stage_of[sid] for sid in segment["node_ids"] if stage_of.get(sid) is not None})
            span = f" (공정단계 {stages[0]}~{stages[-1]})" if len(stages) > 1 else (f" (공정단계 {stages[0]})" if stages else "")
            key = f"{sheet}#{i}"
            images.append({"key": key, "sheet": sheet, "range": segment["range"], "rows": segment["rows"],
                           "label": f"공정 흐름도 {i}/{len(segments)}{span}", "png": rendered.png,
                           "width": rendered.width, "height": rendered.height})
            node_key.update({sid: key for sid in segment["node_ids"]})
    except Exception as exc:  # 그림은 부가 정보 — 청크는 그대로
        target.update(images=0, image_ms=_ms(started), image_error=type(exc).__name__)
        logger.warning("event=ingest.excel step=flowchart status=degraded reason=render_failed filename=%s sheet=%s error=%s image_ms=%d",
                       filename, sheet, type(exc).__name__, target["image_ms"])
        return chunks
    for chunk in chunks:
        kind = chunk.get("content_type")
        if chunk.get("sheet") != sheet or kind not in ("flow_overview", "flow_branch", "flow_stage"):
            continue
        if kind == "flow_overview":
            keys = [img["key"] for img in images]
        elif kind == "flow_branch":
            keys = [node_key[sid] for sid in [chunk["chunk_id"].rsplit(":", 1)[-1]] if sid in node_key]
        else:
            step_no = (chunk.get("meta") or {}).get("step_no")
            keys = [node_key[sid] for sid in sorted(node_key) if stage_of.get(sid) == step_no]
            keys = sorted(set(keys), key=lambda k: int(k.rsplit("#", 1)[-1]))
        if keys:
            chunk.setdefault("meta", {})["flow_image_keys"] = keys
    enrichment.images.extend(images)
    target.update(images=len(images), image_ms=_ms(started), image_px=[f"{i['width']}x{i['height']}" for i in images])
    return chunks


def write_flow_markdown(md_dir: Optional[str], graphs: dict[str, dict[str, Any]], filename: str = "") -> None:
    """확인용 md(mermaid) ``flow_<시트>.md``를 excel_ingest md 폴더에 쓴다. 실패해도 적재는 계속한다."""
    if not md_dir:
        return
    for sheet, graph in graphs.items():
        try:
            write_markdown(Path(md_dir), sheet, graph)
        except OSError as exc:
            logger.warning("event=ingest.excel step=flowchart status=md_failed filename=%s sheet=%s error=%s", filename, sheet, exc)
