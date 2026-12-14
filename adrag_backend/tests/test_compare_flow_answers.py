"""답변 비교 기록 스크립트 테스트 (2026.12.01(sooyeon.choi) 추가 - R3-4, D-24).

RAG 그래프는 부르지 않고(가짜 실행기) 엑셀 읽기·쓰기·건너뛰기 규칙만 검증한다.
"""
import importlib.util
import shutil
from pathlib import Path

import pytest
from openpyxl import load_workbook

BACKEND_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = BACKEND_ROOT.parent / "docs" / "design" / "흐름도보강_답변비교_양식_v0.2.xlsx"


def _module():
    spec = importlib.util.spec_from_file_location(
        "compare_flow_answers", BACKEND_ROOT / "scripts" / "compare_flow_answers.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mod = _module()
pytestmark = pytest.mark.skipif(not TEMPLATE.is_file(), reason="답변 비교 양식이 없음")


def _result(answer, flow_keys, context_total=10):
    chunks = [{"metadata": {"content_type": "flow_branch", "source_key": key}} for key in flow_keys]
    chunks += [{"metadata": {"content_type": "table", "source_key": f"03:table:{i}"}}
               for i in range(context_total - len(flow_keys))]
    return {"answer": answer, "context_chunks": chunks, "latency_ms": 3400, "outcome_code": "success"}


def _fake_runner(answers):
    def make(collection, rerank_top_k):           # make_runner와 같은 서명
        def run(question):
            return answers[question]
        return run
    return make


def _copy(tmp_path):
    target = tmp_path / "비교.xlsx"
    shutil.copy(TEMPLATE, target)
    return target


def test_flow_chunk_keys_counts_only_flow_chunks():
    result = _result("답", ["02:flow_branch:191"], context_total=4)
    assert mod.flow_chunk_keys(result["context_chunks"]) == ["02:flow_branch:191"]
    assert "문맥 4개(흐름 1)" in mod.auto_memo(result) and "응답 3.4s" in mod.auto_memo(result)


def test_records_before_columns(tmp_path, monkeypatch):
    path = _copy(tmp_path)
    question = "출하 검사에서 NG 나면 어디로 되돌아가?"
    monkeypatch.setattr(mod, "make_runner", _fake_runner(
        {question: _result("NG는 중간 검수로 되돌아갑니다.", ["02:flow_branch:191", "02:flow_overview:0"])}))

    assert mod.main(["--collection", "c1", "--phase", "before", "--xlsx", str(path),
                     "--only", "F02", "--no-conditions"]) == 0

    sheet = load_workbook(path)["답변비교"]
    columns = mod.column_map(sheet)
    row = next(r for r in range(3, sheet.max_row + 1) if sheet.cell(r, columns["질문ID"]).value == "F02")
    assert sheet.cell(row, columns["질문"]).value == question
    assert sheet.cell(row, columns["[전] 답변(붙여넣기)"]).value.startswith("NG는 중간 검수로")
    assert sheet.cell(row, columns["[전] 문맥 흐름청크 수"]).value == 2
    assert sheet.cell(row, columns["[전] 답변 생성일시"]).value is not None
    assert "흐름 2" in sheet.cell(row, columns["[전] 메모"]).value
    # [후] 칸과 다른 행은 건드리지 않는다
    assert sheet.cell(row, columns["[후] 답변(붙여넣기)"]).value is None
    other = next(r for r in range(3, sheet.max_row + 1) if sheet.cell(r, columns["질문ID"]).value == "F01")
    assert sheet.cell(other, columns["[전] 답변(붙여넣기)"]).value is None
    # 변화 수식은 그대로 남는다
    assert str(sheet.cell(row, columns["변화(자동)"]).value).startswith("=IF(OR(")


def test_does_not_overwrite_without_flag(tmp_path, monkeypatch):
    path = _copy(tmp_path)
    question = "해체 & 포장이 끝나면 다음은 뭐야?"
    monkeypatch.setattr(mod, "make_runner", _fake_runner({question: _result("두 번째 답", [])}))
    book = load_workbook(path)
    sheet = book["답변비교"]
    columns = mod.column_map(sheet)
    row = next(r for r in range(3, sheet.max_row + 1) if sheet.cell(r, columns["질문ID"]).value == "F07")
    sheet.cell(row, columns["[후] 답변(붙여넣기)"]).value = "처음 답"
    book.save(path)

    mod.main(["--collection", "c1", "--phase", "after", "--xlsx", str(path), "--only", "F07", "--no-conditions"])
    sheet = load_workbook(path)["답변비교"]
    assert sheet.cell(row, columns["[후] 답변(붙여넣기)"]).value == "처음 답"

    mod.main(["--collection", "c1", "--phase", "after", "--xlsx", str(path), "--only", "F07",
              "--no-conditions", "--overwrite"])
    sheet = load_workbook(path)["답변비교"]
    assert sheet.cell(row, columns["[후] 답변(붙여넣기)"]).value == "두 번째 답"


def test_failed_question_is_recorded_and_others_continue(tmp_path, monkeypatch):
    path = _copy(tmp_path)
    good = "중간 검수에서 NG가 나면 어디로 가?"

    def make(collection, rerank_top_k):
        def run(question):
            if question == good:
                return _result("정상 답", ["02:flow_stage:6"])
            raise RuntimeError("서버 없음")
        return run

    monkeypatch.setattr(mod, "make_runner", make)
    mod.main(["--collection", "c1", "--phase", "before", "--xlsx", str(path),
              "--only", "F01,F02", "--no-conditions"])

    sheet = load_workbook(path)["답변비교"]
    columns = mod.column_map(sheet)
    rows = {sheet.cell(r, columns["질문ID"]).value: r for r in range(3, sheet.max_row + 1)}
    assert sheet.cell(rows["F01"], columns["[전] 답변(붙여넣기)"]).value == "정상 답"
    assert "실행 실패(RuntimeError)" in sheet.cell(rows["F02"], columns["[전] 메모"]).value
    assert sheet.cell(rows["F02"], columns["[전] 답변(붙여넣기)"]).value is None


def test_targets_skip_example_row_and_filter_kinds(tmp_path):
    sheet = load_workbook(_copy(tmp_path))["답변비교"]
    columns = mod.column_map(sheet)
    every = mod.targets(sheet, columns, None, "all")
    assert len(every) == 30 and all(qid != "예시" for _, qid, _, _ in every)
    assert len(mod.targets(sheet, columns, None, "flow")) == 10
    assert len(mod.targets(sheet, columns, None, "cross")) == 12
    assert len(mod.targets(sheet, columns, None, "regression")) == 8
    assert [qid for _, qid, _, _ in mod.targets(sheet, columns, {"R06"}, "all")] == ["R06"]


def test_dry_run_writes_nothing(tmp_path, monkeypatch):
    path = _copy(tmp_path)
    before = path.read_bytes()
    monkeypatch.setattr(mod, "make_runner", _fake_runner({}))
    assert mod.main(["--collection", "c1", "--phase", "before", "--xlsx", str(path), "--dry-run"]) == 0
    assert path.read_bytes() == before
