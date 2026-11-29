"""흐름도 VLM 보강 개발용 실행 (2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강, R3-4).

엑셀 파일 1개를 excel_ingest로 파싱하고 흐름도 시트마다 L1 좌표 보강을 돌려 확인용 md(mermaid)를 만든다.
적재·DB·Qdrant는 건드리지 않는다. 화면에는 건수만 출력한다(도형 문구는 md 파일에만, 절대 규칙 3).
1단계는 VLM을 부르지 않는다(렌더링·호출은 다음 단계에서 이 스크립트에 붙인다).
2단계(--render): 노드 ID를 붙인 임시 사본을 LibreOffice로 렌더링해 PNG를 만든다(LibreOffice가 있는 dev 컨테이너에서 실행).
3단계(--vlm): 렌더링 이미지로 VLM(VLM_API_URL·VLM_MODEL_NAME)을 불러 병합 결과 md를 만든다.
  --vlm-mode together(나눈 이미지를 한 요청에) / per-tile(조각마다 따로 호출 후 차례로 병합) / both.
  VLM 답 원문은 --out 폴더에만 저장한다(화면에는 건수·시간만).

사용법 (adrag_backend 폴더에서)
    python scripts/try_excel_vlm.py --out <임시 폴더>
    python scripts/try_excel_vlm.py --sample <파일.xlsx> --out <임시 폴더> --tol 0.1,0.25,0.5
    python scripts/try_excel_vlm.py --sample /tmp/x.xlsx --out /tmp/try --render --max-px 2048 --compare-unlabeled
    python scripts/try_excel_vlm.py --sample /tmp/x.xlsx --out /tmp/try --render --vlm --vlm-mode both
샘플 경로: --sample, 없으면 환경변수 NEOCON_SAMPLE_XLSX, 없으면 저장소 루트 NEOCON_SAMPLE_XLSX.xlsx.
--out을 주지 않으면 OS 임시 폴더에 만든다(저장소 안에 쓰지 않는다).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
import time
import warnings
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from excel_ingest.parser import parse_workbook  # noqa: E402

from app.ingest.excel_vlm.flowchart.decide import needs_vlm, remaining_items  # noqa: E402
from app.ingest.excel_vlm.flowchart.geometry import reinforce_sections  # noqa: E402
from app.ingest.excel_vlm.flowchart.mermaid import write_markdown  # noqa: E402
from app.ingest.excel_vlm.flowchart.label_copy import assign_short_ids, make_labeled_copy  # noqa: E402
from app.ingest.excel_vlm.flowchart.render_plan import render_range  # noqa: E402
from app.ingest.excel_vlm.render import render_range_png, split_image  # noqa: E402
from app.ingest.excel_vlm.client import VisionClient, VlmCallError  # noqa: E402
from app.ingest.excel_vlm.flowchart.merge import VlmParseError, merge_vlm, parse_json  # noqa: E402
from app.ingest.excel_vlm.flowchart.prompt import build_messages, response_schema  # noqa: E402
from app.ingest.excel_vlm.flowchart.stage_match import match_stages_by_name  # noqa: E402


def _sample(arg: str | None) -> Path:
    return Path(arg or os.environ.get("NEOCON_SAMPLE_XLSX") or BACKEND_ROOT.parent / "NEOCON_SAMPLE_XLSX.xlsx")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--sample")
    parser.add_argument("--out")
    parser.add_argument("--tol", default="0.5", help="허용 오차(기본 행 높이 비율), 쉼표로 여러 값 비교")
    parser.add_argument("--render", action="store_true", help="노드 ID 사본을 렌더링해 PNG 저장(첫 --tol 값 기준)")
    parser.add_argument("--dpi", type=int, default=200)
    parser.add_argument("--max-px", type=int, default=2048, help="이미지 긴 변 최대. 넘으면 공정단계 경계로 나눈다")
    parser.add_argument("--compare-unlabeled", action="store_true", help="ID 없는 원본 렌더링도 함께 저장")
    parser.add_argument("--vlm", action="store_true", help="렌더링 이미지로 VLM 호출(--render 필요)")
    parser.add_argument("--vlm-mode", choices=["together", "per-tile", "both"], default="together")
    parser.add_argument("--no-schema", action="store_true", help="response_format(json_schema) 없이 호출")
    args = parser.parse_args()

    sample = _sample(args.sample)
    if not sample.is_file():
        print(f"샘플 파일 없음: {sample}")
        return 2
    out_root = Path(args.out or tempfile.mkdtemp(prefix="try_excel_vlm_"))
    warnings.filterwarnings("ignore")

    started = time.perf_counter()
    result = parse_workbook(str(sample), doc_key="try")
    parse_ms = round((time.perf_counter() - started) * 1000)
    print(f"[parse] parse_ms={parse_ms}")

    for raw in args.tol.split(","):
        fraction = float(raw)
        graphs = _with_names(result, reinforce_sections(result, str(sample), tol_row_fraction=fraction))
        for sheet, graph in graphs.items():
            geom = graph["geom"]
            need, reason = needs_vlm(graph)
            items = remaining_items(graph)
            print(
                f"[geom] tol={fraction} sheet_index={next(s['index'] for s in result.ir['sections'] if s['name'] == sheet)}"
                f" unresolved={geom['unresolved_before']}->{geom['unresolved_after']}"
                f" edges_added={geom['edges_added']} bus_groups={geom['bus_groups']}"
                f" snapped={geom['endpoints_snapped']} labels={geom['labels_attached']}/{geom['labels_total']}"
                f" isolated={len(items['isolated_nodes'])} decisions_missing={len(items['decisions_missing_branch'])}"
                f" stage_changed={geom['stage_changed']} direction_assumed={geom['direction_assumed']}"
                f" group_tf_unsupported={geom['unsupported_group_transforms']} anchor_corrected={geom['anchor_corrected']} geom_ms={geom['geom_ms']}"
                f" stage_by_name={graph['stage_by_name']} needs_vlm={need} reason={reason}"
            )
            out_dir = out_root / f"tol_{fraction}"
            md = write_markdown(out_dir, sheet, graph)
            (out_dir / f"{md.stem}.json").write_text(json.dumps(graph, ensure_ascii=False, indent=1), encoding="utf-8")
    if args.render:
        _render_all(result, sample, out_root, float(args.tol.split(",")[0]), args)
    print(f"[out] {out_root}")
    return 0


def _with_names(result, graphs: dict) -> dict:
    """좌표 보강 뒤 공정단계 이름 매칭(결정적)을 적용한다."""
    out = {}
    for section in result.ir["sections"]:
        if section["name"] in graphs:
            graph, changed = match_stages_by_name(graphs[section["name"]], section.get("steps") or [])
            graph["stage_by_name"] = changed
            out[section["name"]] = graph
    return out


def _render_settings() -> dict:
    try:
        from app.core.config import get_settings

        s = get_settings()
        return {"work_root": s.sheet_preview_work_root, "python_executable": s.sheet_preview_python,
                "soffice_executable": s.sheet_preview_soffice, "timeout_seconds": s.sheet_preview_timeout_seconds}
    except Exception:  # 설정을 못 읽는 환경(로컬 단독 실행)은 컨테이너 기본값
        return {"work_root": "instance/sheet_preview", "python_executable": "/usr/bin/python3",
                "soffice_executable": "/usr/bin/soffice", "timeout_seconds": 120}


def _render_all(result, sample: Path, out_root: Path, fraction: float, args) -> None:
    cfg = _render_settings()
    graphs = _with_names(result, reinforce_sections(result, str(sample), tol_row_fraction=fraction))
    for section in result.ir["sections"]:
        graph = graphs.get(section["name"])
        if graph is None:
            continue
        out_dir = out_root / f"render_s{section['index']:02d}"
        out_dir.mkdir(parents=True, exist_ok=True)
        short_ids = assign_short_ids(graph)
        (out_dir / "short_ids.json").write_text(json.dumps(short_ids, indent=1), encoding="utf-8")
        with tempfile.TemporaryDirectory(prefix="flow_label_") as tmp:
            labeled = Path(tmp) / "labeled.xlsx"
            started = time.perf_counter()
            count = make_labeled_copy(str(sample), str(labeled), section["name"], short_ids)
            copy_ms = round((time.perf_counter() - started) * 1000)
            full_range = render_range(section, graph)
            full = render_range_png(str(labeled), section["name"], full_range, dpi=args.dpi, **cfg)
            (out_dir / "full.png").write_bytes(full.png)
            print(f"[render] sheet_index={section['index']} range={full_range} labeled={count}/{len(short_ids)}"
                  f" copy_ms={copy_ms} pdf_ms={full.pdf_ms} raster_ms={full.raster_ms} image_px={full.width}x{full.height}")
            started = time.perf_counter()
            tiles = split_image(full.png, args.max_px)
            split_ms = round((time.perf_counter() - started) * 1000)
            for i, (span, png, width, height) in enumerate(tiles, 1):
                (out_dir / f"tile_{i}.png").write_bytes(png)
                print(f"[render] tile={i}/{len(tiles)} y={span[0]}-{span[1]} image_px={width}x{height}")
            print(f"[render] split_ms={split_ms}")
            if args.vlm:
                asyncio.run(_vlm_all(section, graph, short_ids, [t[1] for t in tiles], out_dir, args))
            if args.compare_unlabeled:
                plain = render_range_png(str(sample), section["name"], full_range, dpi=args.dpi, **cfg)
                (out_dir / "full_unlabeled.png").write_bytes(plain.png)
                print(f"[render] unlabeled pdf_ms={plain.pdf_ms} image_px={plain.width}x{plain.height}")



async def _vlm_all(section, graph, short_ids, images, out_dir: Path, args) -> None:
    from app.core.config import get_settings

    client = VisionClient.from_settings(get_settings())
    started = time.perf_counter()
    healthy = await client.health()
    print(f"[vlm] model={client.model} health={healthy} health_ms={round((time.perf_counter() - started) * 1000)}")
    if not healthy:
        return
    steps = section.get("steps") or []
    schema = None if args.no_schema else response_schema(short_ids, steps)
    modes = ["together", "per-tile"] if args.vlm_mode == "both" else [args.vlm_mode]
    for mode in modes:
        batches = [images] if mode == "together" else [[png] for png in images]
        merged, total_ms, notes = graph, 0, []
        for i, batch in enumerate(batches, 1):
            try:
                resp = await client.chat(build_messages(merged, short_ids, steps, batch), schema=schema)
            except VlmCallError as exc:
                print(f"[vlm] mode={mode} part={i} status=failed:call {exc}")
                break
            total_ms += resp.call_ms
            (out_dir / f"vlm_{mode}_{i}.txt").write_text(resp.text, encoding="utf-8")
            try:
                answer = parse_json(resp.text)
            except VlmParseError as exc:
                print(f"[vlm] mode={mode} part={i} status=failed:parse {exc}")
                continue
            merged, stats = merge_vlm(merged, answer, short_ids, steps)
            notes.append(stats.as_dict())
            print(f"[vlm] mode={mode} part={i}/{len(batches)} call_ms={resp.call_ms} retries={resp.retries}"
                  f" schema={resp.used_response_format} prompt_tokens={resp.prompt_tokens}"
                  f" completion_tokens={resp.completion_tokens} merge={stats.as_dict()}")
        need, reason = needs_vlm(merged)
        print(f"[vlm] mode={mode} total_call_ms={total_ms} after: needs_vlm={need} reason={reason}")
        write_markdown(out_dir / f"vlm_{mode}", section["name"], merged)
        (out_dir / f"vlm_{mode}.json").write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
