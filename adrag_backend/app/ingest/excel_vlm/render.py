"""시트 범위 → PNG 렌더링 (2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강, R3-4).

- PDF: 시트 미리보기 워커(``scripts/sheet_preview_worker.py``, LibreOffice UNO 별도 프로세스)를 강조 없이(``--no-highlight``) 부른다.
- PNG: ``pypdfium2``로 첫 페이지를 ``dpi``로 그리고 흰 여백을 잘라 낸다(새 패키지 없음).
- 나누기: 긴 변이 ``max_px``를 넘으면 **전체 이미지를 잘라** 나눈다(설계 v0.2 §7, 2026-11-26 실험으로 변경).
  - 범위를 다시 정해 렌더링하지 않는다: 워커가 범위 밖 행을 숨기면 LibreOffice가 숨긴 행에 걸친 그룹 도형을
    통째로 그리거나 빠뜨린다.
  - 공정단계 행 경계로 자르지 않는다: 높이를 지정하지 않은 행은 LibreOffice가 글자에 맞춰 늘려 그려,
    시트의 행 높이 비율과 이미지 위치가 맞지 않는다.
  - 대신 같은 높이로 나눌 위치 근처(±8%)에서 어두운 점이 가장 적은 가로줄(도형이 덜 지나가는 줄)을 찾아 자르고,
    앞뒤 조각을 ``overlap`` 비율만큼 겹친다. 노드 ID가 그림에 찍혀 있어 VLM이 조각을 이어 볼 수 있다.
렌더링 결과는 DB·청크·API로 내보내지 않는다(권한 규칙 8).
"""
from __future__ import annotations

import io
import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from app.services.sheet_preview_service import _render_sheet_preview

BACKEND_ROOT = Path(__file__).resolve().parents[3]
WORKER_PATH = BACKEND_ROOT / "scripts" / "sheet_preview_worker.py"


class RenderError(RuntimeError):
    """렌더링 실패(LibreOffice 없음·시간 초과·빈 결과). ``vlm_status=failed:render``."""


@dataclass
class RenderedImage:
    cell_range: str
    png: bytes
    width: int
    height: int
    pdf_ms: int
    raster_ms: int


def pdf_to_png(pdf: bytes, dpi: int, max_px: int = 0) -> tuple[bytes, int, int]:
    """PDF 첫 페이지 → 여백 자른 PNG. ``max_px``가 있으면 긴 변을 그 이하로 줄인다."""
    import pypdfium2 as pdfium
    from PIL import Image, ImageChops

    doc = pdfium.PdfDocument(pdf)
    try:
        image = doc[0].render(scale=dpi / 72).to_pil().convert("RGB")
    finally:
        doc.close()
    bbox = ImageChops.difference(image, Image.new("RGB", image.size, "white")).getbbox()
    if bbox:
        pad = 8
        image = image.crop((max(bbox[0] - pad, 0), max(bbox[1] - pad, 0),
                            min(bbox[2] + pad, image.width), min(bbox[3] + pad, image.height)))
    if max_px and max(image.size) > max_px:
        ratio = max_px / max(image.size)
        image = image.resize((max(1, round(image.width * ratio)), max(1, round(image.height * ratio))), Image.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue(), image.width, image.height


def render_range_png(
    xlsx_path: str,
    sheet_name: str,
    cell_range: str,
    *,
    work_root: str,
    python_executable: str,
    soffice_executable: str,
    timeout_seconds: int,
    dpi: int = 200,
    max_px: int = 0,
) -> RenderedImage:
    root = Path(work_root)
    if not root.is_absolute():
        root = (BACKEND_ROOT / root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    try:
        pdf = _render_sheet_preview(
            Path(xlsx_path), sheet_name, cell_range,
            work_root=root, worker_path=WORKER_PATH, python_executable=python_executable,
            soffice_executable=soffice_executable, timeout_seconds=timeout_seconds, highlight=False,
        )
    except Exception as exc:  # 미리보기 서비스 예외 종류와 무관하게 렌더링 실패로 묶는다
        raise RenderError(str(exc)) from exc
    pdf_ms = round((time.perf_counter() - started) * 1000)
    started = time.perf_counter()
    png, width, height = pdf_to_png(pdf, dpi, max_px)
    return RenderedImage(cell_range, png, width, height, pdf_ms, round((time.perf_counter() - started) * 1000))


def _cut_rows(image, parts: int, window: float = 0.08) -> list[int]:
    """같은 높이로 나눌 위치 근처에서 어두운 점이 가장 적은 가로줄."""
    gray = image.convert("L")
    width, height = gray.size
    data = gray.tobytes()
    dark = [sum(1 for v in data[y * width:(y + 1) * width] if v < 160) for y in range(height)]
    cuts = []
    for k in range(1, parts):
        target = round(height * k / parts)
        lo, hi = max(target - round(height * window), 1), min(target + round(height * window), height - 1)
        cuts.append(min(range(lo, hi), key=lambda y: (dark[y], abs(y - target))))
    return cuts


def split_image(png: bytes, max_px: int, overlap: float = 0.06) -> list[tuple[tuple[int, int], bytes, int, int]]:
    """긴 변이 ``max_px`` 이하가 되도록 세로로 나눈다. ((시작 y, 끝 y), PNG, 너비, 높이) 목록.
    나누지 않아도 되면 원본 1장을 돌려준다(가로가 ``max_px``를 넘으면 줄이기만 한다)."""
    from PIL import Image

    image = Image.open(io.BytesIO(png)).convert("RGB")
    parts = max(1, math.ceil(image.height / max_px)) if max_px else 1
    edges = [0, *(_cut_rows(image, parts) if parts > 1 else []), image.height]
    pad = round(image.height * overlap) if parts > 1 else 0
    out = []
    for y1, y2 in zip(edges, edges[1:]):
        top, bottom = max(y1 - pad, 0), min(y2 + pad, image.height)
        tile = image.crop((0, top, image.width, bottom))
        if max_px and max(tile.size) > max_px:
            ratio = max_px / max(tile.size)
            tile = tile.resize((max(1, round(tile.width * ratio)), max(1, round(tile.height * ratio))), Image.LANCZOS)
        buffer = io.BytesIO()
        tile.save(buffer, format="PNG", optimize=True)
        out.append(((top, bottom), buffer.getvalue(), tile.width, tile.height))
    return out
