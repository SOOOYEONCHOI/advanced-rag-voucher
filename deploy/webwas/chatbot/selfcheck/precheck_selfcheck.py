# 2026.12.07(sooyeon.choi) 추가 - 자체검증 실행 전/후 상태 점검 (운영: psql 없이 컨테이너 안에서 실행)
"""자체검증 실행에 필요한 상태를 한 번에 출력한다(읽기 전용).

운영 WAS 에는 psql 클라이언트가 없다(폐쇄망). 운영 가이드와 같은 방식으로 컨테이너 안에서
psycopg 로 접속하며, 접속 정보는 컨테이너 환경변수(POSTGRES_*)에서 읽는다. 비밀번호를 인자에 쓰지 않는다.

출력
  max_log_id   : 실행 전에는 baseline, 실행 후에는 그 데이터셋의 끝점. 검증 명령의 --from/--to 에 쓴다
  계정         : 질의 계정이 있고 활성인지 (tb_query_logs.user_id 는 ON DELETE RESTRICT FK)
  대화 주제    : qdrant_name 목록 — 실행 명령의 --collection 에 그대로 넣는다
  문서         : 근거 문서가 ready 이고 청크가 있는지

사용법
    sudo docker exec chatbot_backend python /data/selfcheck/precheck_selfcheck.py
    sudo docker exec chatbot_backend python /data/selfcheck/precheck_selfcheck.py --user yest_test
"""

import argparse
import os

import psycopg

DOCUMENT_PREFIX = "NEOCON C2"


def main() -> int:
    p = argparse.ArgumentParser(description="자체검증 사전/사후 점검(읽기 전용)")
    p.add_argument("--user", default="yest_test", help="질의 계정")
    p.add_argument("--document-prefix", default=DOCUMENT_PREFIX, help="근거 문서 파일명 앞부분")
    a = p.parse_args()

    missing = [k for k in ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD")
               if not os.environ.get(k)]
    if missing:
        raise SystemExit(f"환경변수가 없습니다: {', '.join(missing)}")

    conn = psycopg.connect(
        host=os.environ["POSTGRES_HOST"], port=os.environ["POSTGRES_PORT"],
        dbname=os.environ["POSTGRES_DB"], user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"], autocommit=True,
    )
    conn.read_only = True
    conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            print(f"DB            : {os.environ['POSTGRES_DB']} @ {os.environ['POSTGRES_HOST']}:{os.environ['POSTGRES_PORT']}")

            cur.execute("SELECT coalesce(max(log_id), 0), count(*) FROM tb_query_logs")
            max_log_id, total = cur.fetchone()
            print(f"max_log_id    : {max_log_id}   (현재 로그 {total}건)")

            cur.execute("SELECT user_id, user_name, role, is_active, created_at FROM tb_users WHERE user_id = %s",
                        (a.user,))
            rows = cur.fetchall()
            print("계정          : " + (
                "\n                ".join(f"{r[0]} / {r[1]} / role={r[2]} / is_active={r[3]} / 생성 {r[4]}" for r in rows)
                if rows else f"{a.user} 없음 — 관리자 화면에서 먼저 만든다"))

            cur.execute("SELECT collection_id, display_name, qdrant_name FROM tb_collections ORDER BY collection_id")
            print("대화 주제     : " + "\n                ".join(
                f"[{r[0]}] {r[1]}  →  --collection '{r[2]}'" for r in cur.fetchall()))

            cur.execute("""
                SELECT d.original_filename, d.status, d.collection_id, d.created_at,
                       (SELECT count(*) FROM tb_chunks c WHERE c.document_id = d.document_id) AS chunks
                  FROM tb_documents d
                 WHERE d.original_filename LIKE %s AND d.status <> 'deleted'
                 ORDER BY d.created_at
            """, (a.document_prefix + "%",))
            rows = cur.fetchall()
            print("문서          : " + (
                "\n                ".join(f"{r[0]} / status={r[1]} / collection_id={r[2]} / 청크 {r[4]} / 적재 {r[3]}" for r in rows)
                if rows else f"'{a.document_prefix}...' 문서 없음 — 먼저 적재한다"))
        conn.commit()
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
