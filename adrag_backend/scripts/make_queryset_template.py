# 2026.12.04(sooyeon.choi) 추가 - 질의셋 업로드 양식(xlsx) 생성 스크립트
"""평가 데이터셋 [질의셋 업로드]에 쓸 빈 양식을 만든다.

사용:
    python scripts/make_queryset_template.py [출력경로]

시트 구성
  1) 질의셋      — 실제로 채우는 시트(머리글 + 유형 드롭다운). 업로드는 **첫 시트만** 읽는다
  2) 작성 예시    — 채워진 예시
  3) 작성 안내    — 열 설명·검증 규칙·근거 매칭 방식
  4) 근거 목록    — 등록된 문서·시트 목록(선택: --from-db 로 dev DB에서 채운다)

설계: docs/design/reports/eval-dataset-import-design-v0.1.md 3장
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # scripts/ 에서 실행해도 app 패키지를 찾게

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

HEADERS = [
    ("질의ID", 12, True),
    ("질의문", 46, True),
    ("질의 유형", 22, False),
    ("정답 답변", 46, False),
    ("근거 문서명", 34, False),
    ("근거 시트명", 24, False),
    ("근거 내용", 46, False),
    ("정답 판정 핵심 요소", 30, False),
    ("기대 사진", 16, False),
    ("청크ID", 20, False),
]

QUERY_TYPES = [
    "작업 단계·공정 순서",
    "검사 기준·수치",
    "품번·규격",
    "사진 포함",
    "근거 없음(문서 범위 밖)",
]

EXAMPLES = [
    ["Q001", "FAN Module 조립 3단계에서 무엇을 하나요?", "작업 단계·공정 순서",
     "방열판을 올린 뒤 고정 볼트를 토크 12N·m로 체결합니다.",
     "NEOCON C2 제조 관리 문서 대장.xlsx", "FAN Module 조립 Step 3",
     "", "방열판, 고정 볼트, 12N·m", "fan_step3.png", ""],
    ["Q002", "8계통 절연 저항 판정 기준은 얼마인가요?", "검사 기준·수치",
     "절연 저항은 10MΩ 이상이어야 합니다.",
     "NEOCON C2 제조 관리 문서 대장.xlsx", "8계통 Check Sheet",
     "", "10MΩ 이상", "", ""],
    ["Q003", "제습 Rotor Module 조립에 쓰는 부품 품번은?", "품번·규격",
     "품번 NC-R-2201, 규격 Φ320 × 200t 입니다.",
     "NEOCON C2 제조 관리 문서 대장.xlsx", "제습 Rotor Module 조립",
     "", "NC-R-2201, Φ320", "", ""],
    ["Q004", "구내식당 이번 주 메뉴 알려주세요", "근거 없음(문서 범위 밖)",
     "작업표준 문서에서 찾을 수 없습니다.", "", "", "", "", "", ""],
]

GUIDE_ROWS = [
    ("열", "필수", "쓰는 곳", "비고"),
    ("질의ID", "필수", "질의 식별 · 결과 Excel의 질의ID", "중복 금지. Q001처럼 자유롭게"),
    ("질의문", "필수", "평가할 질문 그대로", "2000자 이하. 자동 채움을 쓰면 이 열만 채워도 된다"),
    ("질의 유형", "", "유형별 정답률 집계", "드롭다운 5종. 비우면 '유형 미지정'"),
    ("정답 답변", "", "답변 정확도 채점 기준", "근거 내용이 없을 때 근거 청크를 찾는 데도 쓴다"),
    ("근거 문서명", "", "근거 청크 찾기 1단계", "등록된 파일명과 같게(확장자·버전 표기는 무시)"),
    ("근거 시트명", "", "근거 청크 찾기 2단계", "시트명 + 단계 번호(예: FAN Module 조립 Step 3)"),
    ("근거 내용", "", "근거 청크 찾기 3단계", "원문을 그대로 넣으면 자동 매칭이 가장 정확하다"),
    ("정답 판정 핵심 요소", "", "사람이 정답을 판정할 때 보는 값", "수치·품번·규격. 근거 찾기에도 함께 쓴다"),
    ("기대 사진", "", "사진이 함께 나와야 하는 질의 표시", "파일명·설명 자유. 1차에서는 보관만 한다"),
    ("청크ID", "", "근거를 직접 지정", "값이 있으면 자동 매칭 없이 그대로 확정"),
]

RULES = [
    "■ 질의문만 채워서 올리기 (자동 채움)",
    "   · 업로드 화면에서 [근거·정답을 자동으로 채우기]를 체크하면 질의ID·질의문만 있어도 된다.",
    "   · 질의문으로 문서를 검색해 상위 결과를 근거로 넣고, 정답 답변이 빈 질의는 그 근거로 초안을 만든다.",
    "   · 근거·정답을 추정한 것이므로 QA 검토에서 전부 확인해야 골드셋을 확정할 수 있다.",
    "   · '근거 없음(문서 범위 밖)' 유형은 검색하지 않는다. 질의 유형만 적어 두면 된다.",
    "   · 정답 답변·근거 내용·청크ID를 적어 두면 그 값을 그대로 쓰고 검색으로 덮지 않는다.",
    "",
    "■ 파일 형식",
    "   · xlsx 또는 CSV(UTF-8·CP949). xlsx는 첫 번째 시트만 읽는다 — 이 양식의 '질의셋' 시트를 쓰면 된다.",
    "   · 10MB 이하, 500행 이하. 빈 행은 건너뛴다.",
    "   · 열 순서는 상관없고, 열 이름의 공백·대소문자는 무시한다(영문 query_id·question 등도 인식).",
    "",
    "■ 한 행이라도 아래에 걸리면 아무것도 등록되지 않고 행 번호·사유가 표시된다",
    "   · 질의ID가 비었거나 중복 / 질의문이 비었거나 2000자 초과 / 501행 이상",
    "   · 청크ID를 적었는데 그 대화 주제에 없는 ID",
    "",
    "■ 근거 청크를 얼마나 잘 찾는지",
    "   · 청크ID를 적음                      → 확정(매칭하지 않음)",
    "   · 근거 문서명 + 시트명 + 근거 내용   → 자동 매칭(가장 정확)",
    "   · 근거 문서명 + 시트명 (근거 내용 X) → 정답 답변·핵심 요소로 대조 → '근거 확인 필요'로 표시",
    "   · 문서명을 못 찾음                   → 후보만 남고 검수에서 사람이 고른다",
    "",
    "■ '근거 없음(문서 범위 밖)' 유형",
    "   · 근거를 찾지 않고, 챗봇이 \"찾을 수 없습니다\"라고 답해야 정답으로 채점한다.",
    "   · 근거 문서명·시트명·내용은 비워 둔다.",
    "",
    "■ 올린 뒤",
    "   · 평가 데이터셋 화면 > [질의셋 업로드] > 파일·대화 주제 선택 > (자동 채움 체크) > [올리기]",
    "   · 자동 채움은 검색·답변 생성에 시간이 걸려 진행률이 표시된다(끝나면 상태가 '검토 중'으로 바뀐다).",
    "   · 등록 결과(자동 확정 / 확인 필요 / 못 찾음 / 근거 없음)를 확인하고,",
    "     QA 검토에서 승인한 뒤 골드셋을 확정하면 평가를 실행할 수 있다.",
]

HEAD_REQUIRED = PatternFill("solid", fgColor="DBEAFE")
HEAD_OPTIONAL = PatternFill("solid", fgColor="F1F5F9")
HEAD_TITLE = PatternFill("solid", fgColor="E2E8F0")
THIN = Side(style="thin", color="CBD5E1")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def _write_headers(sheet, rows=200):
    for index, (name, width, required) in enumerate(HEADERS, start=1):
        cell = sheet.cell(row=1, column=index, value=name)
        cell.font = Font(bold=True, color="1E293B")
        cell.fill = HEAD_REQUIRED if required else HEAD_OPTIONAL
        cell.border = BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center")
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.row_dimensions[1].height = 24
    sheet.freeze_panes = "A2"
    validation = DataValidation(
        type="list", formula1='"' + ",".join(QUERY_TYPES) + '"', allow_blank=True,
        showErrorMessage=False,  # 목록에 없는 유형도 적을 수 있게(원본 표기 보존)
    )
    sheet.add_data_validation(validation)
    validation.add(f"C2:C{rows}")


def build(path: Path, db_rows=None) -> None:
    workbook = Workbook()

    sheet = workbook.active
    sheet.title = "질의셋"
    _write_headers(sheet)

    example = workbook.create_sheet("작성 예시")
    _write_headers(example, rows=len(EXAMPLES) + 1)
    for row_index, row in enumerate(EXAMPLES, start=2):
        for col_index, value in enumerate(row, start=1):
            cell = example.cell(row=row_index, column=col_index, value=value)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = BORDER

    guide = workbook.create_sheet("작성 안내")
    for col_index, width in enumerate((22, 8, 34, 52), start=1):
        guide.column_dimensions[get_column_letter(col_index)].width = width
    for row_index, row in enumerate(GUIDE_ROWS, start=1):
        for col_index, value in enumerate(row, start=1):
            cell = guide.cell(row=row_index, column=col_index, value=value)
            cell.border = BORDER
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            if row_index == 1:
                cell.font = Font(bold=True)
                cell.fill = HEAD_TITLE
            elif col_index == 2 and value:
                cell.font = Font(bold=True, color="B91C1C")
    start = len(GUIDE_ROWS) + 2
    for offset, line in enumerate(RULES):
        cell = guide.cell(row=start + offset, column=1, value=line)
        cell.alignment = Alignment(vertical="center")
        if line.startswith("■"):
            cell.font = Font(bold=True, color="1E293B")

    if db_rows:
        source = workbook.create_sheet("근거 목록")
        for col_index, width in enumerate((34, 30, 10, 14), start=1):
            source.column_dimensions[get_column_letter(col_index)].width = width
        for col_index, name in enumerate(("문서명", "시트명", "청크 수", "단계 번호"), start=1):
            cell = source.cell(row=1, column=col_index, value=name)
            cell.font = Font(bold=True)
            cell.fill = HEAD_TITLE
            cell.border = BORDER
        for row_index, row in enumerate(db_rows, start=2):
            for col_index, value in enumerate(row, start=1):
                cell = source.cell(row=row_index, column=col_index, value=value)
                cell.border = BORDER

    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)


def load_db_rows():
    """dev DB에서 (문서명, 시트명, 청크 수, 단계 범위)를 읽는다. 실패하면 None."""
    try:
        import psycopg

        from app.core.db_config import get_database_settings

        settings = get_database_settings()
        dsn = (f"host={settings.postgres_host} port={settings.postgres_port} dbname=rag_chatbot_dev "
               f"user={settings.postgres_user} password={settings.postgres_password}")
        with psycopg.connect(dsn, connect_timeout=5) as conn:
            rows = conn.cursor().execute(
                """SELECT d.original_filename, ch.sheet_name, count(*)::int,
                          min(ch.step_no)::int, max(ch.step_no)::int
                   FROM tb_chunks ch
                   JOIN tb_documents d ON d.document_id = ch.document_id AND d.version_no = ch.version_no
                   WHERE ch.point_type = 'text' AND d.deleted_at IS NULL AND ch.sheet_name IS NOT NULL
                   GROUP BY 1, 2 ORDER BY 1, 3 DESC"""
            ).fetchall()
        return [
            (name, sheet, count, f"{lo}~{hi}" if lo is not None else "")
            for name, sheet, count, lo, hi in rows
        ]
    except Exception as exc:  # DB가 없어도 양식은 만든다
        print(f"[안내] 근거 목록 시트는 넣지 않습니다({type(exc).__name__}).")
        return None


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("docs/design/templates/질의셋_업로드_양식_v1.xlsx")
    build(target, load_db_rows())
    print(f"만들었습니다: {target.resolve()}")
