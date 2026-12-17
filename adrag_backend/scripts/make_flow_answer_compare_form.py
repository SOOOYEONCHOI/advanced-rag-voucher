# -*- coding: utf-8 -*-
"""흐름도 보강(VLM 분기 처리) 적용 전/후 답변 비교 기록 양식 생성.

출력: docs/design/흐름도보강_답변비교_양식_v0.2.xlsx

질의 30개는 샘플 엑셀(NEOCON C2 제조 관리 문서 대장, 시트 18개)을 excel_ingest로 읽어
흐름도 시트(02 제조공정도)와 나머지 시트를 함께 보고 뽑았다. 구분 3가지:
  흐름 질문(10) — 흐름도만으로 답하는 분기·순서 질문
  교차 질문(12) — 흐름도의 검사·작업 노드가 가리키는 다른 시트(성적서·Check Sheet·SOP·기준표)까지 함께 봐야 하는 질문
  무관 질문(회귀, 8) — 흐름도가 끼어들면 안 되는 시트 단독 질문(6단계 영향 확인 질문 포함)
"""
from pathlib import Path

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

OUT = Path(r"D:\Dev\SVNLocal\advanced-rag-voucher\docs\design\흐름도보강_답변비교_양식_v0.2.xlsx")

FONT = "맑은 고딕"
HDR_FILL = PatternFill("solid", fgColor="2D6CB3")
SUB_BEFORE = PatternFill("solid", fgColor="EDF3FA")
SUB_AFTER = PatternFill("solid", fgColor="EFF6EC")
INPUT_FILL = PatternFill("solid", fgColor="FFF9DB")
EX_FILL = PatternFill("solid", fgColor="F2F2F2")
CALC_FILL = PatternFill("solid", fgColor="FAFAFA")
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
BLUE = Font(name=FONT, size=10, color="0000FF")
BODY = Font(name=FONT, size=10)
BOLD = Font(name=FONT, size=10, bold=True)
HDR_FONT = Font(name=FONT, size=10, bold=True, color="FFFFFF")
EX_FONT = Font(name=FONT, size=10, italic=True, color="808080")
DATE_FMT = "yyyy-mm-dd hh:mm"

FLOW_QUESTIONS = [
    ("중간 검수에서 NG가 나면 어디로 가?", "중간 검수 판단의 NG 경로"),
    ("출하 검사에서 NG 나면 어디로 되돌아가?", "출하 검사 판단 → NG 경로(중간 검수 방향)"),
    ("출하 검사 통과하면 다음 공정은 뭐야?", "출하 검사 OK → 해체 & 포장"),
    ("판/가공품 수입 검사에서 불합격이면 어떻게 처리해?", "판/가공품 수입 검사 판단의 NG 경로"),
    ("Rotor 입고 검수와 전장 BOX 사전 검수 다음에는 뭘 해?", "두 판단 노드의 OK 경로(자재 반입 이후)"),
    ("Turn On 및 I/O Check 다음 작업은?", "Turn On·I/O Check → 다음 노드(Interlock Check 및 성능 TEST)"),
    ("해체 & 포장이 끝나면 다음은 뭐야?", "해체 & 포장 → 작업 완료 / NEOCON 출하"),
    ("제조 작업 시작부터 NEOCON 출하까지 전체 순서를 알려줘", "공정 흐름 전체(원류 관리~출하)"),
    ("Set up 준비 단계에서 하는 일을 순서대로 알려줘", "Set up 준비 → 필요 서류 확인·OHT 정지·양산 정지·작업 구획·TBM → Set up 시작"),
    ("VOC가 접수되면 어떤 순서로 처리해?", "VOC 접수 → 조치 완료 → 조치 보고서 → 횡전개"),
]

CROSS_QUESTIONS = [
    ("출하 검사에서 NG가 나면 어디로 가고, 그때 쓰는 성적서는 뭐야?",
     "흐름도 NG 경로 + 중간 검수 성적서"),
    ("출하 검수 단계에서 하는 검사 항목을 전부 알려줘",
     "흐름도 출하 검수 노드들 + 출하검수Sheet 검사항목 표"),
    ("안전라벨 부착 여부는 어느 단계에서 어떤 Sheet로 확인하고 몇 POINT를 봐?",
     "흐름도 '안전라벨 부착 여부 확인' + 출하검수Sheet 안전표기 항목·SPEC"),
    ("CTQ 검사는 어느 공정단계이고 무엇을 확인해?",
     "흐름도 CTQ 검사 노드 + 출하검수Sheet 해당 항목"),
    ("인터락 검사와 발열·토크 검사의 판정 기준은?",
     "흐름도 인터락·발열검사 노드 + 기준표(발열온도·Torque 판정기준)"),
    ("8계통 검사는 흐름도 어디에서 하고 점검 항목은 뭐야?",
     "흐름도 8계통 검사 노드 + 8계통 Check Sheet 항목"),
    ("판/가공품 수입 검사에 쓰는 성적서 문서번호와 검사 항목은?",
     "흐름도 수입 검사 판단 + 수입검사성적서(가공품) 문서번호·공통 검사 항목"),
    ("Rotor 입고 검수에서 보는 성적서 항목을 알려줘",
     "흐름도 Rotor 입고 검수 + Rotor Assy 성적서(갑지·을지) 항목"),
    ("전장 BOX 사전 검수는 어떤 Check Sheet로 하고 무엇을 보나?",
     "흐름도 전장 BOX 사전 검수 + 전장 ASSY Check Sheet 항목"),
    ("기구 Part 단계에서 조립하는 모듈과 각 모듈의 조립 순서를 알려줘",
     "흐름도 기구 Part 노드 + FAN/제습 Rotor/재생 Heater Module 조립 SOP"),
    ("자재 반입 단계에서 하는 작업을 순서대로 알려줘",
     "흐름도 자재 반입 + 수량 파악 및 자재 이동 SOP Step 1~5"),
    ("중간 검수에서 보는 항목과 성적서 작성 방법을 알려줘",
     "흐름도 중간 검수 판단 + 중간 검수 성적서 항목·작성법"),
]

REGRESSION_QUESTIONS = [
    ("FAN Module 조립 순서를 알려줘", "FAN Module 조립 시트 Step 1~11"),
    ("제습 Rotor Module 조립 전체 순서", "제습 Rotor Module 조립 시트 Step 1~6"),
    ("재생 Heater Module 조립에서 HEATER A'ssy 조립 체크포인트는?", "재생 Heater Module 조립 시트 Step 8~9"),
    ("Main Frame 조립 시 주의사항은?", "Main Frame 조립 시트 내용"),
    ("출하 검사 항목을 알려줘", "출하검수Sheet 검사항목 표 · 6단계 영향 확인 질문"),
    ("전장 BOX 사전 검수 항목", "전장 ASSY Check Sheet 항목 · 6단계에서 답변이 나빠졌던 질문"),
    ("Rotor 수입검사 항목은?", "Rotor Assy 성적서 항목 표 · 6단계 영향 확인 질문"),
    ("중간 검수 성적서 작성 방법", "중간 검수 성적서 작성 기준 · 6단계 영향 확인 질문"),
]

HEADERS = [
    ("No", 5), ("질문ID", 9), ("구분", 14), ("질문", 34), ("기대 답변 핵심(정답 근거)", 30),
    ("[전] 답변 생성일시", 17), ("[전] 답변(붙여넣기)", 46), ("[전] 문맥 흐름청크 수", 11),
    ("[전] 판정", 11), ("[전] 메모", 22),
    ("[후] 답변 생성일시", 17), ("[후] 답변(붙여넣기)", 46), ("[후] 문맥 흐름청크 수", 11),
    ("[후] 판정", 11), ("[후] 메모", 22),
    ("변화(자동)", 11), ("조치·비고", 24), ("기록자", 10),
    ("전 점수(계산용)", 11), ("후 점수(계산용)", 11),
]
FIRST_ROW = 3                      # 1=머리글, 2=예시 행
LAST_ROW = FIRST_ROW + len(FLOW_QUESTIONS) + len(CROSS_QUESTIONS) + len(REGRESSION_QUESTIONS) - 1
MAX_ROW = 200                      # 집계 수식 범위(질문을 더 넣어도 자동 반영)

wb = Workbook()

# ────────────────────────────────── 안내 ──────────────────────────────────
g = wb.active
g.title = "안내"
g.sheet_view.showGridLines = False
g.column_dimensions["A"].width = 3
g.column_dimensions["B"].width = 26
g.column_dimensions["C"].width = 104

rows = [
    ("title", "흐름도 보강(VLM 분기 처리) 적용 전/후 답변 비교 기록 양식 v0.2", ""),
    ("meta", "작성", "2026-12-01 · 근거: 변경로그 D-24, 보고서 flowchart-vlm-6.md §3~4 / flowchart-vlm-7.md · 관련 ID: R3-4, R4-3, SC-05"),
    ("meta", "목적", "같은 질문을 설정 적용 전·후로 각각 물어 답변이 좋아졌는지/나빠졌는지 기록하고 집계한다."),
    ("meta", "주의", "사내용. 답변 전문에는 문서 내용이 들어가므로 사외로 보내지 않는다(절대 규칙 3·7)."),
    ("gap", "", ""),
    ("head", "작성 순서", ""),
    ("step", "1", "[시험조건] 탭에 적용 전·후 환경과 설정값을 적는다. 두 열의 차이가 '무엇을 비교하는지'를 정의한다."),
    ("step", "2", "적용 전 설정으로 챗봇에 질문하고 [답변비교] 탭의 [전] 칸(F~J열)을 채운다. 답변 생성일시는 질문한 시각."),
    ("step", "3", "설정을 바꾸고(필요하면 재등록) 같은 질문을 다시 물어 [후] 칸(K~O열)을 채운다."),
    ("step", "4", "판정은 드롭다운에서 고른다. '변화(P열)'와 [요약] 탭은 자동 계산된다."),
    ("step", "5", "악화된 질문은 '조치·비고'에 원인과 다음 조치를 적는다(낱말 목록 조정, 설정 끄기 등)."),
    ("gap", "", ""),
    ("head", "판정 기준", ""),
    ("step", "정답", "기대 답변 핵심을 모두 맞게 말함"),
    ("step", "부분 정답", "맞지만 일부가 빠지거나 불필요한 내용이 섞임"),
    ("step", "오답", "틀린 내용을 말함(없는 경로·다른 공정 등)"),
    ("step", "근거 없음", "모른다고 하거나 출처 없이 일반론만 말함"),
    ("step", "미실행", "아직 묻지 않음 — 변화 계산에서 빠진다"),
    ("gap", "", ""),
    ("head", "색 범례", ""),
    ("step", "노란 칸", "사람이 채우는 입력 칸"),
    ("step", "회색 기울임 행", "예시 행(2행). 실제 기록 전에 지운다"),
    ("step", "연한 회색 열", "자동 계산(수식) — 직접 고치지 않는다"),
    ("gap", "", ""),
    ("head", "참고", ""),
    ("step", "질문 목록", "[답변비교] 질의 30개 — 흐름 질문 10(F01~F10) · 교차 질문 12(X01~X12, 흐름도 + 성적서·Check Sheet·SOP·기준표) · 무관 질문 8(R01~R08, 회귀. 6단계 영향 질문 4개 포함)."),
    ("step", "질문 추가", "맨 아래 행에 이어서 적으면 [요약] 집계에 자동 반영된다(200행까지)."),
    ("step", "문맥 흐름청크 수", "답변의 문맥에 들어간 flow_overview·flow_branch 청크 수. LOG_LEVEL=DEBUG 로그(event=rag.node node=assemble_context)나 출처 패널로 센다."),
    ("gap", "", ""),
    ("head", "자동 기록 스크립트", ""),
    ("step", "실행", "adrag_backend 폴더에서: python scripts/compare_flow_answers.py --collection <대화 주제> --phase before (또는 after)"),
    ("step", "채우는 칸", "[전]/[후]의 답변 생성일시·답변·문맥 흐름청크 수·메모를 자동으로 채운다. 판정은 사람이 고른다."),
    ("step", "주의", "스크립트는 설정을 바꾸지 않는다. 전→후 전환은 .env 수정 + 백엔드 재기동(FLOWCHART_GEOM_ENABLED는 재등록까지) 뒤 다시 실행한다."),
    ("step", "옵션", "--dry-run(목록만) · --only F02,R14 · --kinds flow|regression · --overwrite(이미 적힌 칸 덮어쓰기) · --no-conditions"),
]
r = 1
for kind, b, c in rows:
    if kind == "title":
        g.cell(r, 2, b).font = Font(name=FONT, size=14, bold=True, color="1F3864")
        g.merge_cells(start_row=r, start_column=2, end_row=r, end_column=3)
        g.row_dimensions[r].height = 24
    elif kind == "head":
        g.cell(r, 2, b).font = Font(name=FONT, size=11, bold=True, color="2D6CB3")
        g.merge_cells(start_row=r, start_column=2, end_row=r, end_column=3)
    elif kind in ("meta", "step"):
        g.cell(r, 2, b).font = BOLD
        cell = g.cell(r, 3, c)
        cell.font = BODY
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    r += 1

# ──────────────────────────────── 시험조건 ────────────────────────────────
s = wb.create_sheet("시험조건")
s.sheet_view.showGridLines = False
s.column_dimensions["A"].width = 3
s.column_dimensions["B"].width = 34
s.column_dimensions["C"].width = 40
s.column_dimensions["D"].width = 40
s.column_dimensions["E"].width = 44

s.cell(2, 2, "시험 조건 — 두 열의 차이가 비교 대상이다").font = Font(name=FONT, size=12, bold=True, color="1F3864")
for col, text, fill in ((2, "항목", HDR_FILL), (3, "적용 전", HDR_FILL), (4, "적용 후", HDR_FILL), (5, "비고", HDR_FILL)):
    c = s.cell(4, col, text)
    c.font, c.fill, c.border = HDR_FONT, fill, BORDER
    c.alignment = Alignment(horizontal="center", vertical="center")

conditions = [
    ("실행 일시", "", "", "예: 2026-12-02 10:30"),
    ("실행자", "", "", ""),
    ("환경", "dev", "dev", "운영에서는 하지 않는다"),
    ("백엔드 브랜치·커밋", "", "", ""),
    ("대상 문서(파일명)", "", "", "샘플 엑셀 1개"),
    ("문서 버전(version_no)", "", "", "설정을 바꾼 뒤 재등록했다면 올라간다"),
    ("대화 주제(컬렉션)", "", "", ""),
    ("FLOWCHART_GEOM_ENABLED", "false", "true", "흐름도 좌표 보강 + 이름 매칭. 바꾸면 재등록 필요"),
    ("FLOWCHART_APPEND_STAGE_FLOW", "true", "true", "기본값"),
    ("FLOWCHART_IMAGE_ENABLED", "false", "false", "흐름도 그림(LibreOffice 필요)"),
    ("EXCEL_VLM_ENABLED", "false", "false", "적재 중 VLM 호출은 아직 미연결"),
    ("FLOW_CHUNK_FILTER_ENABLED", "false", "true", "흐름 청크 질문 의도 필터(A안). 재등록 불필요"),
    ("FLOW_CHUNK_FILTER_MODE", "-", "demote", "demote / drop"),
    ("FLOW_CHUNK_FILTER_KEYWORDS", "-", "(기본 목록)", "바꿨으면 그대로 적는다"),
    ("답변 모델", "", "", ""),
    ("리랭커 사용", "", "", ""),
    ("context_top_k", "", "", "문맥 청크 수"),
    ("재등록 여부", "", "", "설정 변경 후 문서를 다시 올렸는지"),
    ("비고", "", "", ""),
]
row = 5
for name, before, after, note in conditions:
    c = s.cell(row, 2, name)
    c.font, c.border, c.alignment = BOLD, BORDER, Alignment(vertical="center")
    for col, value in ((3, before), (4, after)):
        cell = s.cell(row, col, value)
        cell.font, cell.fill, cell.border = BLUE, INPUT_FILL, BORDER
        cell.alignment = Alignment(vertical="center")
    cell = s.cell(row, 5, note)
    cell.font, cell.border = BODY, BORDER
    cell.alignment = Alignment(wrap_text=True, vertical="center")
    row += 1
s.cell(row + 1, 2, "노란 칸이 입력 칸이다. 파란 글씨 = 사람이 적는 값.").font = EX_FONT

# ───────────────────────────────── 목록 ──────────────────────────────────
lst = wb.create_sheet("목록")
lst.column_dimensions["A"].width = 14
lst.column_dimensions["B"].width = 8
lst.column_dimensions["D"].width = 18
lst.column_dimensions["F"].width = 10
for col, text in ((1, "판정"), (2, "점수"), (4, "구분"), (6, "변화")):
    c = lst.cell(1, col, text)
    c.font, c.fill = HDR_FONT, HDR_FILL
for i, (name, score) in enumerate([("정답", 3), ("부분 정답", 2), ("오답", 1), ("근거 없음", 0)], start=2):
    lst.cell(i, 1, name).font = BODY
    lst.cell(i, 2, score).font = BODY
lst.cell(6, 1, "미실행").font = BODY          # 점수 없음 → 변화 계산에서 제외
for i, name in enumerate(["흐름 질문", "교차 질문", "무관 질문(회귀)"], start=2):
    lst.cell(i, 4, name).font = BODY
for i, name in enumerate(["개선", "동일", "악화"], start=2):
    lst.cell(i, 6, name).font = BODY
lst.cell(8, 1, "※ '미실행'은 점수가 없어 변화가 빈칸으로 남는다.").font = EX_FONT

# ──────────────────────────────── 답변비교 ────────────────────────────────
d = wb.create_sheet("답변비교", 1)
d.sheet_view.showGridLines = False
for idx, (title, width) in enumerate(HEADERS, start=1):
    col = get_column_letter(idx)
    d.column_dimensions[col].width = width
    cell = d.cell(1, idx, title)
    cell.font, cell.border = HDR_FONT, BORDER
    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    if 6 <= idx <= 10:
        cell.fill = PatternFill("solid", fgColor="4A7EBB")
    elif 11 <= idx <= 15:
        cell.fill = PatternFill("solid", fgColor="4E8A52")
    else:
        cell.fill = HDR_FILL
d.row_dimensions[1].height = 32
d.freeze_panes = "E3"

example = [
    1, "예시", "흐름 질문", "출하 검사에서 NG 나면 어디로 가?", "출하 검사 판단 → NG: 중간 검수",
    "2026-12-02 10:30", "출하 검사에서 불합격이면 해체 & 포장으로 넘어갑니다.", 1, "오답", "NG 경로를 OK 경로로 설명",
    "2026-12-02 14:05", "출하 검사 NG는 중간 검수로 되돌아갑니다. OK면 해체 & 포장으로 진행합니다.", 2, "정답",
    "NG/OK 모두 맞음", "개선", "낱말 '되돌' 적중", "sooyeon.choi",
]
for idx, value in enumerate(example, start=1):
    cell = d.cell(2, idx, value)
    cell.font, cell.fill, cell.border = EX_FONT, EX_FILL, BORDER
    cell.alignment = Alignment(wrap_text=True, vertical="top")
    if idx in (6, 11):
        cell.number_format = DATE_FMT
d.cell(2, 17).value = "예시 행 — 기록 전에 이 행을 지우세요"

questions = [("F%02d" % i, "흐름 질문", q, e) for i, (q, e) in enumerate(FLOW_QUESTIONS, start=1)]
questions += [("X%02d" % i, "교차 질문", q, e) for i, (q, e) in enumerate(CROSS_QUESTIONS, start=1)]
questions += [("R%02d" % i, "무관 질문(회귀)", q, e) for i, (q, e) in enumerate(REGRESSION_QUESTIONS, start=1)]

for n, (qid, kind, question, expect) in enumerate(questions):
    row = FIRST_ROW + n
    values = {1: n + 1, 2: qid, 3: kind, 4: question, 5: expect}
    for idx in range(1, len(HEADERS) + 1):
        cell = d.cell(row, idx, values.get(idx))
        cell.border = BORDER
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        if idx <= 5:
            cell.font = BODY
        elif idx in (16, 19, 20):
            cell.font, cell.fill = BODY, CALC_FILL
        else:
            cell.font, cell.fill = BLUE, INPUT_FILL
        if idx in (6, 11):
            cell.number_format = DATE_FMT
        if idx in (1, 8, 13, 16, 19, 20):
            cell.alignment = Alignment(horizontal="center", vertical="top")
    d.cell(row, 19, f'=IFERROR(INDEX(목록!$B$2:$B$5,MATCH(I{row},목록!$A$2:$A$5,0)),"")')
    d.cell(row, 20, f'=IFERROR(INDEX(목록!$B$2:$B$5,MATCH(N{row},목록!$A$2:$A$5,0)),"")')
    d.cell(row, 16, f'=IF(OR(S{row}="",T{row}=""),"",IF(T{row}>S{row},"개선",IF(T{row}=S{row},"동일","악화")))')
    d.row_dimensions[row].height = 46

d.auto_filter.ref = f"A1:R{LAST_ROW}"
d.column_dimensions["S"].hidden = True
d.column_dimensions["T"].hidden = True

judge_dv = DataValidation(type="list", formula1="목록!$A$2:$A$6", allow_blank=True, showDropDown=False)
kind_dv = DataValidation(type="list", formula1="목록!$D$2:$D$4", allow_blank=True, showDropDown=False)
count_dv = DataValidation(type="whole", operator="greaterThanOrEqual", formula1="0", allow_blank=True)
count_dv.error = "0 이상의 정수를 적으세요."
for dv in (judge_dv, kind_dv, count_dv):
    d.add_data_validation(dv)
judge_dv.add(f"I{FIRST_ROW}:I{MAX_ROW}")
judge_dv.add(f"N{FIRST_ROW}:N{MAX_ROW}")
kind_dv.add(f"C{FIRST_ROW}:C{MAX_ROW}")
count_dv.add(f"H{FIRST_ROW}:H{MAX_ROW}")
count_dv.add(f"M{FIRST_ROW}:M{MAX_ROW}")

d.conditional_formatting.add(
    f"P{FIRST_ROW}:P{MAX_ROW}",
    CellIsRule(operator="equal", formula=['"악화"'], fill=PatternFill("solid", fgColor="F8CBAD"),
               font=Font(name=FONT, size=10, bold=True, color="9C0006")))
d.conditional_formatting.add(
    f"P{FIRST_ROW}:P{MAX_ROW}",
    CellIsRule(operator="equal", formula=['"개선"'], fill=PatternFill("solid", fgColor="C6EFCE"),
               font=Font(name=FONT, size=10, color="006100")))

# ────────────────────────────────── 요약 ──────────────────────────────────
m = wb.create_sheet("요약")
m.sheet_view.showGridLines = False
m.column_dimensions["A"].width = 3
m.column_dimensions["B"].width = 18
for col in "CDEFGHIJ":
    m.column_dimensions[col].width = 15

m.cell(2, 2, "요약 (자동 계산)").font = Font(name=FONT, size=12, bold=True, color="1F3864")
m.cell(3, 2, "[답변비교] 3~200행을 집계한다. 예시 행(2행)은 들어가지 않는다.").font = EX_FONT

R = f"답변비교!$C${FIRST_ROW}:$C${MAX_ROW}"
BEFORE = f"답변비교!$I${FIRST_ROW}:$I${MAX_ROW}"
AFTER = f"답변비교!$N${FIRST_ROW}:$N${MAX_ROW}"
CHANGE = f"답변비교!$P${FIRST_ROW}:$P${MAX_ROW}"

m.cell(5, 2, "판정 분포").font = Font(name=FONT, size=11, bold=True, color="2D6CB3")
heads = ["판정", "전체 [전]", "전체 [후]", "흐름 [전]", "흐름 [후]", "교차 [전]", "교차 [후]", "무관 [전]", "무관 [후]"]
for i, text in enumerate(heads):
    c = m.cell(6, 2 + i, text)
    c.font, c.fill, c.border = HDR_FONT, HDR_FILL, BORDER
    c.alignment = Alignment(horizontal="center", wrap_text=True)
for i, judge in enumerate(["정답", "부분 정답", "오답", "근거 없음", "미실행"]):
    row = 7 + i
    c = m.cell(row, 2, judge)
    c.font, c.border = BOLD, BORDER
    formulas = [
        f'=COUNTIF({BEFORE},$B{row})',
        f'=COUNTIF({AFTER},$B{row})',
        f'=COUNTIFS({R},"흐름 질문",{BEFORE},$B{row})',
        f'=COUNTIFS({R},"흐름 질문",{AFTER},$B{row})',
        f'=COUNTIFS({R},"교차 질문",{BEFORE},$B{row})',
        f'=COUNTIFS({R},"교차 질문",{AFTER},$B{row})',
        f'=COUNTIFS({R},"무관 질문(회귀)",{BEFORE},$B{row})',
        f'=COUNTIFS({R},"무관 질문(회귀)",{AFTER},$B{row})',
    ]
    for j, f in enumerate(formulas):
        cell = m.cell(row, 3 + j, f)
        cell.font, cell.border, cell.fill = BODY, BORDER, CALC_FILL
        cell.alignment = Alignment(horizontal="center")

m.cell(13, 2, "변화").font = Font(name=FONT, size=11, bold=True, color="2D6CB3")
for i, text in enumerate(["변화", "전체", "흐름 질문", "교차 질문", "무관 질문"]):
    c = m.cell(14, 2 + i, text)
    c.font, c.fill, c.border = HDR_FONT, HDR_FILL, BORDER
    c.alignment = Alignment(horizontal="center")
for i, change in enumerate(["개선", "동일", "악화"]):
    row = 15 + i
    c = m.cell(row, 2, change)
    c.font, c.border = BOLD, BORDER
    for j, f in enumerate([
        f'=COUNTIF({CHANGE},$B{row})',
        f'=COUNTIFS({R},"흐름 질문",{CHANGE},$B{row})',
        f'=COUNTIFS({R},"교차 질문",{CHANGE},$B{row})',
        f'=COUNTIFS({R},"무관 질문(회귀)",{CHANGE},$B{row})',
    ]):
        cell = m.cell(row, 3 + j, f)
        cell.font, cell.border, cell.fill = BODY, BORDER, CALC_FILL
        cell.alignment = Alignment(horizontal="center")

m.cell(19, 2, "기록 진행").font = Font(name=FONT, size=11, bold=True, color="2D6CB3")
progress = [
    ("질문 수", f'=COUNTA(답변비교!$D${FIRST_ROW}:$D${MAX_ROW})'),
    ("[전] 기록 수", f'=COUNT(답변비교!$F${FIRST_ROW}:$F${MAX_ROW})'),
    ("[후] 기록 수", f'=COUNT(답변비교!$K${FIRST_ROW}:$K${MAX_ROW})'),
    ("문맥 흐름청크 평균 [전]", f'=IFERROR(AVERAGE(답변비교!$H${FIRST_ROW}:$H${MAX_ROW}),"")'),
    ("문맥 흐름청크 평균 [후]", f'=IFERROR(AVERAGE(답변비교!$M${FIRST_ROW}:$M${MAX_ROW}),"")'),
]
for i, (label, formula) in enumerate(progress):
    row = 20 + i
    c = m.cell(row, 2, label)
    c.font, c.border = BOLD, BORDER
    cell = m.cell(row, 3, formula)
    cell.font, cell.border, cell.fill = BODY, BORDER, CALC_FILL
    cell.alignment = Alignment(horizontal="center")
    if i >= 3:
        cell.number_format = "0.0"

m.cell(26, 2, "악화가 1건이라도 있으면 [답변비교]의 '조치·비고'를 보고 낱말 목록·설정을 조정한다.").font = EX_FONT

OUT.parent.mkdir(parents=True, exist_ok=True)
wb.save(OUT)
print("saved:", OUT, "rows:", FIRST_ROW, "-", LAST_ROW)
