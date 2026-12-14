"""오류 관리(오류 정제 로그) 관리자 스크립트 — 화면 대신 목록·집계·상태 변경·승인·내보내기.

2026.12.03(sooyeon.choi) 추가 - 오류 관리 코드 7종(설계 docs/design/오류관리_정제로그_설계_초안_v0.1.md 5.2절)

사용법 (adrag_backend 폴더에서, 운영은 backend 컨테이너 안에서). 모든 명령에 --admin <관리자ID>가 필요하다.
    python scripts/error_log_admin.py list --admin <ID> [--code E04] [--status open] [--days 7] [--limit 100]
    python scripts/error_log_admin.py summary --admin <ID> [--month 2026-12]
    python scripts/error_log_admin.py top-questions --admin <ID> [--days 30] [--limit 20]
    python scripts/error_log_admin.py set-status --admin <ID> <error_id> analyzing [--note "..."]
    python scripts/error_log_admin.py reclassify --admin <ID> <error_id> --code E02 --sub 02
    python scripts/error_log_admin.py approve --admin <ID> <error_id> [--note "..."] [--reject]
    python scripts/error_log_admin.py export --admin <ID> --month 2026-12 --out <경로>.xlsx

- 조회(list·summary·top-questions·export)도 관리자 로그인 후에만 실행한다.
- 비밀번호는 프롬프트로 입력한다. 비대화형 실행 시 셸 환경변수 ERROR_LOG_ADMIN_PASSWORD로 전달한다
  (명령행 인자로 받지 않는다. 서버 .env에 넣지 않는다).
- top-questions는 근거를 찾지 못한 질문(E04)을 질의 로그에서 읽어 화면에만 보여 준다(오류 테이블에 저장하지 않음).
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.error_codes import ERROR_CODES  # noqa: E402
from app.repositories.database import get_database_manager  # noqa: E402
from app.repositories.error_log_repository import OPEN_STATUSES, ErrorLogRepository  # noqa: E402
from app.services.error_log_service import ErrorLogError, ErrorLogService, month_range  # noqa: E402
from app.utils.datetime import now_kst  # noqa: E402
from app.utils.security import verify_password  # noqa: E402


def login(admin_id: str) -> str:
    password = os.environ.get("ERROR_LOG_ADMIN_PASSWORD")
    if password is None:
        password = getpass.getpass(f"{admin_id} 비밀번호: ")
    rows = get_database_manager().execute_query(
        "SELECT user_pwd, role, is_active FROM tb_users WHERE user_id = %s", (admin_id,)
    )
    if not rows or rows[0]["role"] != "admin" or not rows[0]["is_active"] or not verify_password(
        password, rows[0]["user_pwd"]
    ):
        raise SystemExit("관리자 로그인에 실패했습니다.")
    return admin_id


def _print_rows(rows: list[dict], columns: list[str]) -> None:
    if not rows:
        print("(없음)")
        return
    print("\t".join(columns))
    for row in rows:
        print("\t".join("" if row.get(col) is None else str(row.get(col)) for col in columns))


def cmd_list(service: ErrorLogService, args) -> int:
    rows = service.repository.list(code=args.code, status=args.status, days=args.days, limit=args.limit)
    _print_rows(rows, ["error_id", "code", "sub_code", "code_name", "status", "occurrence_count",
                       "document_id", "version_no", "last_seen_at", "message"])
    return 0


def cmd_summary(service: ErrorLogService, args) -> int:
    start, end = month_range(args.month)
    print(f"[{args.month}] 코드별·상태별 (행 수 / 발생 횟수)")
    _print_rows(service.repository.summary(start=start, end=end),
                ["code", "code_name", "status", "row_count", "occurrence_total"])
    return 0


def cmd_top_questions(service: ErrorLogService, args) -> int:
    rows = service.repository.top_questions(code="E04", sub_code="01", days=args.days, limit=args.limit)
    print(f"근거를 찾지 못한 질문(E04, 처리 중, 최근 {args.days}일) 반복 순서 — 조치는 수동(문서 보완·용어 사전·검색 설정)")
    _print_rows(rows, ["times", "last_seen_at", "question", "error_ids"])
    return 0


def cmd_set_status(service: ErrorLogService, args) -> int:
    row = service.set_status(args.error_id, args.status, actor=args.admin, note=args.note)
    print(f"{row['error_id']} {row['code']} {row['sub_code']} → {row['status']}")
    return 0


def cmd_reclassify(service: ErrorLogService, args) -> int:
    row = service.reclassify(args.error_id, code=args.code, sub_code=args.sub, actor=args.admin)
    print(f"{row['error_id']} 재분류 → {row['code']} {row['sub_code']}")
    return 0


def cmd_approve(service: ErrorLogService, args) -> int:
    row = service.approve(args.error_id, actor=args.admin, note=args.note, reject=args.reject)
    print(f"{row['error_id']} {row['code']} {row['sub_code']} → {row['status']} (승인 {row['approved_by']})")
    return 0


def cmd_export(service: ErrorLogService, args) -> int:
    from openpyxl import Workbook

    start, end = month_range(args.month)
    workbook = Workbook()
    summary_sheet = workbook.active
    summary_sheet.title = "코드별 집계"
    summary_columns = ["code", "code_name", "status", "row_count", "occurrence_total"]
    summary_sheet.append(["코드", "오류 유형", "상태", "행 수", "발생 횟수"])
    for row in service.repository.summary(start=start, end=end):
        summary_sheet.append([row.get(col) for col in summary_columns])
    detail_sheet = workbook.create_sheet("오류 목록")
    columns = ["error_id", "code", "sub_code", "code_name", "severity", "source_type", "source_ref", "source_code",
               "document_id", "version_no", "message", "occurrence_count", "first_seen_at", "last_seen_at",
               "status", "action_note", "handled_by", "approved_by", "approved_at"]
    detail_sheet.append(columns)
    for row in service.repository.rows_between(start=start, end=end):
        detail_sheet.append([row.get(col) for col in columns])
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(out)
    print(f"저장: {out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    this_month = now_kst().strftime("%Y-%m")

    def add(name: str, handler, help_text: str) -> argparse.ArgumentParser:
        command = sub.add_parser(name, help=help_text)
        command.add_argument("--admin", required=True, help="관리자 계정 ID(비밀번호는 프롬프트)")
        command.set_defaults(handler=handler)
        return command

    p = add("list", cmd_list, "오류 목록")
    p.add_argument("--code", choices=sorted({code for code, _ in ERROR_CODES}))
    p.add_argument("--status", choices=[*OPEN_STATUSES, "closed", "rejected"])
    p.add_argument("--days", type=int)
    p.add_argument("--limit", type=int, default=100)

    p = add("summary", cmd_summary, "월간 코드별·상태별 건수")
    p.add_argument("--month", default=this_month, help="YYYY-MM (기본: 이번 달)")

    p = add("top-questions", cmd_top_questions, "근거를 찾지 못한 질문 반복 순서(E04)")
    p.add_argument("--days", type=int, default=30)
    p.add_argument("--limit", type=int, default=20)

    p = add("set-status", cmd_set_status, "상태 변경(종결·반려 제외)")
    p.add_argument("error_id", type=int)
    p.add_argument("status", choices=list(OPEN_STATUSES))
    p.add_argument("--note")

    p = add("reclassify", cmd_reclassify, "미분류(E99) 재분류")
    p.add_argument("error_id", type=int)
    p.add_argument("--code", required=True)
    p.add_argument("--sub", default="00")

    p = add("approve", cmd_approve, "종결(또는 --reject 반려) 승인")
    p.add_argument("error_id", type=int)
    p.add_argument("--note")
    p.add_argument("--reject", action="store_true", help="오류 아님으로 반려")

    p = add("export", cmd_export, "월간 엑셀 내보내기")
    p.add_argument("--month", default=this_month)
    p.add_argument("--out", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    login(args.admin)
    service = ErrorLogService(ErrorLogRepository())
    try:
        return args.handler(service, args)
    except ErrorLogError as exc:
        print(f"처리할 수 없습니다: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
