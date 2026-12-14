# 2026.12.07(sooyeon.choi) 추가 - 자체검증 증빙 채팅 로그 검증 (운영: psql 없이 컨테이너 안에서 실행)
"""tb_query_logs 의 자체검증 실행분을 데이터셋 구간별로 집계해 출력한다(읽기 전용).

운영 WAS 에는 psql 클라이언트가 없다(폐쇄망). 운영 가이드와 같은 방식으로
백엔드 컨테이너 안에서 psycopg 로 접속하며, 접속 정보는 컨테이너 환경변수(POSTGRES_*)에서 읽는다.
비밀번호를 인자·로그에 남기지 않는다.

트랜잭션: READ ONLY + REPEATABLE READ 한 건으로 ①~⑦을 모두 읽는다.
          쓰기가 불가능하고, 집계 도중 로그가 늘어도 항목끼리 숫자가 어긋나지 않는다.

사용법 (운영)
    sudo docker exec chatbot_backend python /data/selfcheck/verify_selfcheck.py \
        --label DS-01 --from-log-id <실행 전 max> --to-log-id <실행 후 max> --rounds 3
"""

import argparse
import json
import os
from pathlib import Path

import psycopg

DOCUMENT = "NEOCON C2 제조 관리 문서 대장.xlsx"


def _args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="자체검증 채팅 로그 검증(읽기 전용)")
    p.add_argument("--label", required=True, help="데이터셋 이름(예: DS-01)")
    p.add_argument("--from-log-id", type=int, required=True, help="구간 시작(이 값 초과부터)")
    p.add_argument("--to-log-id", type=int, required=True, help="구간 끝(이 값까지)")
    p.add_argument("--rounds", type=int, required=True, help="질의셋 반복 횟수(DS-01=3, DS-02=1)")
    p.add_argument("--user", default="yest_test", help="질의 계정")
    p.add_argument("--document", default=DOCUMENT, help="근거 문서 파일명(⑥ 정합성 확인용)")
    p.add_argument("--out", default=None, help="결과 JSON 저장 경로(선택)")
    return p.parse_args()


def _connect() -> psycopg.Connection:
    missing = [k for k in ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD")
               if not os.environ.get(k)]
    if missing:
        raise SystemExit(f"환경변수가 없습니다: {', '.join(missing)}")
    conn = psycopg.connect(
        host=os.environ["POSTGRES_HOST"], port=os.environ["POSTGRES_PORT"],
        dbname=os.environ["POSTGRES_DB"], user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"], autocommit=True,
    )
    # 읽기 전용·반복 읽기 수준을 연 뒤 트랜잭션을 시작한다
    conn.read_only = True
    conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
    conn.autocommit = False
    return conn


def _show(title: str, cur) -> list:
    rows = cur.fetchall()
    cols = [d.name for d in cur.description]
    print(f"\n── {title} " + "─" * max(0, 60 - len(title)))
    if not rows:
        print("(0행)")
        return []
    widths = [max(len(str(c)), *(len(str(r[i])) for r in rows)) for i, c in enumerate(cols)]
    print(" | ".join(str(c).ljust(widths[i]) for i, c in enumerate(cols)))
    print("-+-".join("-" * w for w in widths))
    for r in rows:
        print(" | ".join(str(v).ljust(widths[i]) for i, v in enumerate(r)))
    return [dict(zip(cols, r)) for r in rows]


def main() -> int:
    a = _args()
    rng = (a.from_log_id, a.to_log_id, a.user)
    result = {"label": a.label, "from_log_id": a.from_log_id, "to_log_id": a.to_log_id,
              "rounds": a.rounds, "user_id": a.user}
    conn = _connect()
    try:
        with conn.cursor() as cur:
            print(f"=== {a.label}: log_id {a.from_log_id} 초과 ~ {a.to_log_id} 이하 / 계정 {a.user} / 반복 {a.rounds}회 ===")

            cur.execute("""
                SELECT count(*) AS 로그_건수, count(DISTINCT query_text) AS 서로_다른_질의문,
                       count(*) FILTER (WHERE outcome_code='success')    AS 성공,
                       count(*) FILTER (WHERE outcome_code='no_context') AS 근거없음,
                       count(*) FILTER (WHERE outcome_code NOT IN ('success','no_context')) AS 오류,
                       min(created_at) AS 처음_기록, max(created_at) AS 마지막_기록
                  FROM tb_query_logs
                 WHERE log_id > %s AND log_id <= %s AND user_id = %s
            """, rng)
            result["counts"] = _show("① 적재 건수", cur)

            cur.execute("""
                SELECT left(query_text, 50) AS 질의문, count(*) AS 실행횟수
                  FROM tb_query_logs
                 WHERE log_id > %s AND log_id <= %s AND user_id = %s
                 GROUP BY query_text HAVING count(*) <> %s ORDER BY count(*)
            """, (*rng, a.rounds))
            result["round_mismatch"] = _show(f"② 반복 {a.rounds}회 불일치 (0행이면 정상)", cur)

            cur.execute("""
                SELECT count(*) AS 성공_건수, round(avg(response_time_ms)) AS 평균,
                       round(min(response_time_ms)) AS 최소, round(max(response_time_ms)) AS 최대,
                       round(percentile_cont(0.5)  WITHIN GROUP (ORDER BY response_time_ms)) AS 중앙값,
                       round(percentile_cont(0.95) WITHIN GROUP (ORDER BY response_time_ms)) AS p95
                  FROM tb_query_logs
                 WHERE log_id > %s AND log_id <= %s AND user_id = %s AND outcome_code = 'success'
            """, rng)
            result["response_time_ms"] = _show("③ 응답 시간(ms, 성공 건만)", cur)

            cur.execute("""
                SELECT count(*) AS 건수,
                       count(*) FILTER (WHERE c.출처수 > 0) AS 출처_있음,
                       count(*) FILTER (WHERE c.출처수 = 0) AS 출처_없음,
                       round(avg(c.출처수), 2) AS 평균_출처수,
                       round(avg(l.chunks_retrieved), 2) AS 평균_검색청크수
                  FROM tb_query_logs l
                  JOIN LATERAL (SELECT count(*) AS 출처수 FROM tb_query_citations q WHERE q.log_id = l.log_id) c ON TRUE
                 WHERE l.log_id > %s AND l.log_id <= %s AND l.user_id = %s
            """, rng)
            result["citations"] = _show("④ 출처", cur)

            cur.execute("""
                SELECT q.original_filename AS 문서명, count(*) AS 인용_건수
                  FROM tb_query_citations q JOIN tb_query_logs l ON l.log_id = q.log_id
                 WHERE l.log_id > %s AND l.log_id <= %s AND l.user_id = %s
                 GROUP BY q.original_filename ORDER BY count(*) DESC
            """, rng)
            result["cited_documents"] = _show("⑤ 인용 문서", cur)

            cur.execute("""
                WITH 질의 AS (
                    SELECT min(created_at) AS 첫질의, max(created_at) AS 끝질의
                      FROM tb_query_logs
                     WHERE log_id > %s AND log_id <= %s AND user_id = %s
                )
                SELECT u.created_at AS 계정_생성, d.created_at AS 문서_적재,
                       질의.첫질의, 질의.끝질의,
                       (d.created_at < 질의.첫질의) AS 문서가_질의보다_먼저, d.status AS 문서_상태
                  FROM 질의, tb_users u, tb_documents d
                 WHERE u.user_id = %s AND d.original_filename = %s AND d.status = 'ready'
            """, (*rng, a.user, a.document))
            result["timeline"] = _show("⑥ 시각 정합성", cur)

            cur.execute("""
                SELECT left(query_text, 60) AS 질의문, count(*) AS 발생횟수
                  FROM tb_query_logs
                 WHERE log_id > %s AND log_id <= %s AND user_id = %s AND outcome_code = 'no_context'
                 GROUP BY query_text ORDER BY count(*) DESC, 1
            """, rng)
            result["no_context"] = _show("⑦ 근거없음 질의(품질 개선 대상)", cur)

            cur.execute("""
                SELECT left(query_text, 60) AS 질의문, outcome_code AS 결과,
                       round(response_time_ms) AS 응답시간_ms, created_at AS 기록시각
                  FROM tb_query_logs
                 WHERE log_id > %s AND log_id <= %s AND user_id = %s
                   AND outcome_code NOT IN ('success','no_context')
                 ORDER BY log_id
            """, rng)
            result["errors"] = _show("⑧ 오류 질의(재실행 대상)", cur)
        conn.commit()
    finally:
        conn.close()

    if a.out:
        Path(a.out).write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        print(f"\n결과 저장: {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
