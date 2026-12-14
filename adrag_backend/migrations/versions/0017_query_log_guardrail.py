"""질의 로그 가드레일 판별 기록 — tb_query_logs 컬럼 4개.

# 2026.12.09(sooyeon.choi) 추가 - 가드레일 보완 2단계(질의처리 보완 G-8, 분석 B-2·I-7)
#   - guardrail_intent: 판별 의도(greeting/smalltalk/irrelevant/unsafe/empty_or_invalid/rag_query)
#     → 인사·감사가 '차단됨'으로 섞여 보이던 문제를 결과 코드는 그대로 두고 이 컬럼으로 구분한다
#   - guardrail_route: 판별 경로 rule(규칙)/llm(LLM 분류)/llm_failed(LLM 실패로 통과)/default(LLM 끔)/disabled(가드레일 끔)
#   - guardrail_reason: 판별 사유(예: "금지 키워드 포함: 비밀번호")
#   - guardrail_ms: 가드레일 노드 처리 시간(ms)
#   전부 NULL 허용(이전 로그·입력 검증 실패·시험용 일괄 질의는 비어 있다).
#   downgrade: 컬럼 4개 삭제(기록도 함께 사라진다)
"""

from alembic import op

revision = "0017_query_log_guardrail"
down_revision = "0016_error_log"
branch_labels = None
depends_on = None

GUARDRAIL_ROUTES = ("rule", "llm", "llm_failed", "default", "disabled")


def upgrade() -> None:
    routes = ", ".join(f"'{route}'" for route in GUARDRAIL_ROUTES)
    op.execute("ALTER TABLE tb_query_logs ADD COLUMN guardrail_intent text NULL")
    op.execute(
        "ALTER TABLE tb_query_logs ADD COLUMN guardrail_route text NULL "
        f"CONSTRAINT ck_query_logs_guardrail_route CHECK (guardrail_route IN ({routes}))"
    )
    op.execute("ALTER TABLE tb_query_logs ADD COLUMN guardrail_reason text NULL")
    op.execute("ALTER TABLE tb_query_logs ADD COLUMN guardrail_ms numeric(10, 2) NULL")


def downgrade() -> None:
    for column in ("guardrail_ms", "guardrail_reason", "guardrail_route", "guardrail_intent"):
        op.execute(f"ALTER TABLE tb_query_logs DROP COLUMN IF EXISTS {column}")
