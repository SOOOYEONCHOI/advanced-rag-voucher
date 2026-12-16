"""일반 엑셀 자동 분기 단위 테스트 (2026.12.10, 설계 엑셀_일반엑셀_분기_설계_v1.0.md / F-3-01 / R2-1).

테스트용 xlsx는 openpyxl로 만든다(원본 샘플을 테스트 데이터로 복사하지 않는다). 값은 모두 가짜다.
"""

from pathlib import Path

import openpyxl
import pytest
from openpyxl.drawing.image import Image as XLImage

from app.ingest import excel_runner
from app.ingest.excel_runner import ExcelIngestOptions
from app.ingest.excel_general import PROFILE_GENERAL, PROFILE_SOP, detect_profile, fmt_cell, rebuild_table_chunks
from app.ingest.excel_images import link_excel_images, plan_excel_images
from excel_ingest.parser import parse_workbook


def make_general_workbook(path: Path) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "실적_11월"
    # 1~2행: 상태별 건수 요약 블록 → 빈 행 1개 → 4행 제목 → 5행 머리글 → 6~8행 본 표
    ws.append(["완료", "진행", "지연"])
    ws.append([3, 5, 1])
    ws.append([])
    ws.append(["과제별 추진 실적"])
    ws.append(["구분", "과제", "담당", "진척률", "금액", "비고"])
    ws.append(["분류1", "과제X", "담당자1", 0.8333, 1234567, "-"])
    ws.append([None, "과제Y", "담당자2", 1, 2000, "확인 필요"])
    ws.append(["분류2", "과제Z", "담당자3", 0.4, 300, None])
    ws.merge_cells("A6:A7")   # 세로 병합 "구분"
    for r in range(6, 9):
        ws.cell(r, 4).number_format = "0%"
        ws.cell(r, 5).number_format = "#,##0"

    # 2단 머리글(연도 가로 병합 / 월) + 데이터
    plan = wb.create_sheet("계획")
    plan.append(["과제", "2026", None, None, "완료예정\n(기존)"])
    plan.append(["과제", "1월", "2월", "3월", None])
    plan.append(["과제X", "계획", "실적", None, "경영\n지원"])
    plan.merge_cells("B1:D1")
    plan.merge_cells("A1:A2")
    plan.merge_cells("E1:E2")   # 줄바꿈 있는 세로 병합 머리글

    # 2열 정보 표(머리글 없음)
    info = wb.create_sheet("문서정보")
    info.append(["작성자", "담당자1"])
    info.append(["작성일", "2026-11-30"])
    wb.save(path)
    return path


def make_sop_workbook(path: Path) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "작업표준"
    ws.append(["No", "작업내용", "Check Point"])
    ws.append([1, "FAN 모듈 조립", "볼트 체결 토크 확인"])
    ws.append([2, "배선 정리", "케이블 타이 고정"])
    wb.create_sheet("기타").append(["항목", "값"])
    wb.save(path)
    return path


def _table_chunks(result, sheet):
    return [c for c in result.chunks if c["sheet"] == sheet and c["content_type"] == "table_section"]


# ── 판정 ──────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("types, expected", [
    (["sop", "other"], PROFILE_SOP),
    (["flowchart"], PROFILE_SOP),
    (["register", "list"], PROFILE_SOP),
    (["other", "list", "reference", "inspection"], PROFILE_GENERAL),
    ([], PROFILE_GENERAL),
])
def test_detect_profile(types, expected):
    profile, reason = detect_profile({"sections": [{"section_type": t} for t in types]})
    assert profile == expected and reason


@pytest.mark.parametrize("value, fmt, expected", [
    (0.8333, "0%", "83%"),
    (0.8333, "0.0%", "83.3%"),
    (1234567, "#,##0", "1,234,567"),
    (1234.5, "#,##0.00", "1,234.50"),
    (3.0, "General", "3"),
    ("문자", "0%", "문자"),
    (True, "0%", "True"),
])
def test_fmt_cell(value, fmt, expected):
    assert fmt_cell(value, fmt) == expected


# ── 표 청크 ───────────────────────────────────────────────────────────────────

def test_rebuild_table_chunks_general_workbook(tmp_path):
    xlsx = make_general_workbook(tmp_path / "실적.xlsx")
    result = parse_workbook(str(xlsx), doc_key="doc", model="모델A")
    assert detect_profile(result.ir)[0] == PROFILE_GENERAL

    stats = rebuild_table_chunks(str(xlsx), result, model="모델A", chunk_chars=800)
    assert stats["table_count"] == 4

    summary, main = _table_chunks(result, "실적_11월")
    # 요약 블록과 본 표가 빈 행 1개로 나뉜다
    assert summary["meta"]["rows"] == [1, 2]
    assert "(열: 완료 | 진행 | 지연)" in summary["text"]
    assert "완료: 3; 진행: 5; 지연: 1" in summary["text"]
    # 제목 행·머리글·세로 병합 채우기·서식·"-" 생략
    assert main["text"].startswith("[모델A > 실적_11월 > 과제별 추진 실적]")
    assert "(열: 구분 | 과제 | 담당 | 진척률 | 금액 | 비고)" in main["text"]
    assert "구분: 분류1; 과제: 과제X; 담당: 담당자1; 진척률: 83%; 금액: 1,234,567" in main["text"]
    assert "비고: -" not in main["text"]
    assert "구분: 분류1; 과제: 과제Y; 담당: 담당자2; 진척률: 100%; 금액: 2,000; 비고: 확인 필요" in main["text"]
    assert main["meta"]["rows"] == [4, 8]
    assert main["meta"]["excel_profile"] == PROFILE_GENERAL
    assert main["chunk_id"] == "doc:01:table_section:1.0"

    (plan,) = _table_chunks(result, "계획")
    assert "(열: 과제 | 2026 / 1월 | 2026 / 2월 | 2026 / 3월 | 완료예정 (기존))" in plan["text"]
    assert "과제: 과제X; 2026 / 1월: 계획; 2026 / 2월: 실적; 완료예정 (기존): 경영 지원" in plan["text"]

    (info,) = _table_chunks(result, "문서정보")
    assert "작성자: 담당자1\n작성일: 2026-11-30" in info["text"]
    assert "(열:" not in info["text"]


def test_chunk_chars_splits_on_row_boundary(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "목록"
    ws.append(["번호", "이름", "설명"])
    for i in range(1, 21):
        ws.append([i, f"항목{i}", "설명 " * 10])
    wb.save(tmp_path / "a.xlsx")
    result = parse_workbook(str(tmp_path / "a.xlsx"), doc_key="doc")
    rebuild_table_chunks(str(tmp_path / "a.xlsx"), result, chunk_chars=200)

    chunks = _table_chunks(result, "목록")
    assert len(chunks) > 1
    rows = [c["meta"]["rows"] for c in chunks]
    assert rows[0][0] == 1 and rows[-1][1] == 21
    for prev, nxt in zip(rows, rows[1:]):
        assert nxt[0] == prev[1] + 1   # 행 단위로 빈틈·겹침 없이 이어진다
    for c in chunks:
        assert "(열: 번호 | 이름 | 설명)" in c["text"]


def test_non_table_chunks_are_kept(tmp_path):
    xlsx = make_general_workbook(tmp_path / "a.xlsx")
    result = parse_workbook(str(xlsx), doc_key="doc")
    result.chunks.append({"chunk_id": "doc:01:guide_note:0", "sheet": "실적_11월", "content_type": "guide_note",
                          "text": "작성 안내", "meta": {}})
    rebuild_table_chunks(str(xlsx), result)
    kinds = [(c["sheet"], c["content_type"]) for c in result.chunks]
    assert ("실적_11월", "guide_note") in kinds
    # 시트 순서 유지, 시트 안에서는 표 청크가 먼저
    assert kinds.index(("실적_11월", "guide_note")) < kinds.index(("계획", "table_section"))
    assert kinds.index(("실적_11월", "table_section")) < kinds.index(("실적_11월", "guide_note"))


def test_images_link_to_general_table_chunk(tmp_path):
    import os

    from PIL import Image as PILImage

    png = tmp_path / "p.png"   # 15KB 이상이어야 장식(decoration)으로 빠지지 않는다
    PILImage.frombytes("RGB", (200, 150), os.urandom(200 * 150 * 3)).save(png)
    xlsx = make_general_workbook(tmp_path / "a.xlsx")
    wb = openpyxl.load_workbook(xlsx)
    ws = wb["실적_11월"]
    for r in range(9, 12):   # 사진이 들어갈 자리 아래에 행을 추가해 둔다
        ws.cell(r, 2, f"과제{r}")
    ws.add_image(XLImage(str(png)), "G7")
    wb.save(xlsx)

    result = parse_workbook(str(xlsx), doc_key="doc")
    rebuild_table_chunks(str(xlsx), result)
    plan = plan_excel_images(result, "doc-1", 1, parse_job_id="t")
    links = link_excel_images(result, plan)
    linked = [result.chunks[i] for i, ids in links.by_chunk.items() if ids]
    assert any(c["content_type"] == "table_section" and c["sheet"] == "실적_11월" for c in linked)


# ── run_excel_ingest ─────────────────────────────────────────────────────────

def test_run_excel_ingest_general_auto(tmp_path):
    xlsx = make_general_workbook(tmp_path / "실적.xlsx")
    output = excel_runner.run_excel_ingest(str(xlsx), "실적.xlsx", "job-1", "", options=ExcelIngestOptions(general_mode="auto"))
    profile = output.summary()["excel_profile"]
    assert profile["profile"] == PROFILE_GENERAL and profile["table_count"] == 4
    assert all(c["meta"].get("excel_profile") == PROFILE_GENERAL
               for c in output.result.chunks if c["content_type"] == "table_section")


def test_run_excel_ingest_off_keeps_summary(tmp_path):
    xlsx = make_general_workbook(tmp_path / "실적.xlsx")
    output = excel_runner.run_excel_ingest(str(xlsx), "실적.xlsx", "job-1", "")
    assert "excel_profile" not in output.summary()
    assert not any(c["meta"].get("excel_profile") for c in output.result.chunks)


def test_sop_workbook_unchanged_with_auto(tmp_path):
    xlsx = make_sop_workbook(tmp_path / "작업.xlsx")
    off = excel_runner.run_excel_ingest(str(xlsx), "작업.xlsx", "job-1", "")
    auto = excel_runner.run_excel_ingest(str(xlsx), "작업.xlsx", "job-2", "", options=ExcelIngestOptions(general_mode="auto"))
    assert auto.summary()["excel_profile"]["profile"] == PROFILE_SOP
    assert auto.result.chunks == off.result.chunks


def test_general_failure_keeps_excel_ingest_chunks(tmp_path, monkeypatch, caplog):
    xlsx = make_general_workbook(tmp_path / "실적.xlsx")
    off = excel_runner.run_excel_ingest(str(xlsx), "실적.xlsx", "job-1", "")

    def broken(*args, **kwargs):
        raise ValueError("boom")

    monkeypatch.setattr(excel_runner, "rebuild_table_chunks", broken)
    auto = excel_runner.run_excel_ingest(str(xlsx), "실적.xlsx", "job-2", "", options=ExcelIngestOptions(general_mode="auto"))
    assert auto.result.chunks == off.result.chunks
    assert auto.summary()["excel_profile"]["error"] == "boom"
    assert "step=general" in caplog.text
