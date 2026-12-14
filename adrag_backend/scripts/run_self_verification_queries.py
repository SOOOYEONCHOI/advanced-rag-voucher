# 2026.12.07(sooyeon.choi) 추가 - 자체 검증 증빙용 Gold Set DS-01 질의 반복 실행 스크립트
"""Gold Set DS-01의 질의문을 운영 질의 API(POST /api/query/)로 N회 반복 실행한다.

목적
----
자체 검증 증빙용 채팅 로그(tb_query_logs·tb_query_citations)를 **실제 실행 결과로** 남긴다.
답변·출처·응답 시간을 사람이 만들어 넣지 않고, 챗봇 화면과 똑같은 경로(RAGService.query)를 호출해
서버가 기록하게 한다. 기록 시각은 실제 실행 시각이다.

경로
----
- 로그인 대신 앱과 같은 방식으로 사용자 토큰을 직접 발급한다(create_user_access_token).
  비밀번호를 스크립트·로그·인자에 남기지 않기 위한 것이며, 로컬 dev 서버에서만 쓴다.
- 질의 1건씩 순차 호출(비스트리밍). 서버가 질의별로 tb_query_logs 1행 + 출처를 tb_query_citations에 남긴다.
- input_mode='text' (챗봇 직접 입력과 동일).

사용법
------
    docker exec rag-backend-dev python /app/scripts/run_self_verification_queries.py \
        --queries /app/outputs/self_verification_20261207/queries.json \
        --out /app/outputs/self_verification_20261207 \
        --collection "AIE_NEOCON C2" --user yest_test --rounds 3

출력: run_log.csv(질의별 1행: 회차·질의ID·log_id·HTTP 상태·응답시간·답변 길이·출처 수), summary.json
"""

import argparse
import csv
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx

sys.path.insert(0, "/app")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Gold Set 질의 반복 실행(자체 검증 증빙)")
    parser.add_argument("--queries", required=True, help="질의 JSON 경로(query_key·question 목록)")
    parser.add_argument("--out", required=True, help="결과 저장 폴더")
    parser.add_argument("--collection", required=True, help="대화 주제 qdrant_name")
    parser.add_argument("--user", required=True, help="질의를 남길 계정(user_id)")
    # 2026.12.07(sooyeon.choi) 수정 - localhost 가 이름 해석에 실패하는 컨테이너가 있어 127.0.0.1 로 고정
    parser.add_argument("--base-url", default="http://127.0.0.1:8081")
    parser.add_argument("--rounds", type=int, default=3, help="질의셋 반복 횟수")
    parser.add_argument("--timeout", type=float, default=300.0, help="질의 1건 타임아웃(초)")
    parser.add_argument("--sleep", type=float, default=0.0, help="질의 사이 대기(초)")
    return parser.parse_args()


def _issue_token(user_id: str) -> str:
    """앱과 같은 방식으로 사용자 access 토큰을 발급한다(비밀번호 사용 안 함)."""
    from app.utils.security import create_user_access_token

    return create_user_access_token(user_id)


def _check_collection(client: httpx.Client, collection: str) -> None:
    """계정이 접근할 수 있는 대화 주제인지 먼저 확인한다(권한 경로는 서버 그대로 사용)."""
    resp = client.get("/api/query/collections")
    if resp.status_code != 200:
        sys.exit(f"대화 주제 목록 조회 실패: HTTP {resp.status_code}")
    names = [c.get("qdrant_name") for c in resp.json().get("collections", [])]
    if collection not in names:
        sys.exit(f"'{collection}'은 이 계정이 접근할 수 없습니다. 접근 가능: {names}")


def main() -> int:
    args = _parse_args()
    queries = json.loads(Path(args.queries).read_text(encoding="utf-8"))
    if not queries:
        sys.exit("질의 목록이 비어 있습니다.")

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "run_log.csv"
    summary_path = out_dir / "summary.json"

    headers = {"Authorization": f"Bearer {_issue_token(args.user)}"}
    started_at = datetime.now().astimezone()
    total = len(queries) * args.rounds
    done = 0
    failed = 0
    elapsed_all: list[float] = []

    with httpx.Client(base_url=args.base_url, headers=headers, timeout=args.timeout) as client:
        _check_collection(client, args.collection)
        print(f"시작 {started_at.isoformat()} · 질의 {len(queries)}개 × {args.rounds}회 = {total}건", flush=True)

        with csv_path.open("w", encoding="utf-8-sig", newline="") as fp:
            writer = csv.writer(fp)
            writer.writerow([
                "round", "seq", "query_key", "log_id", "http_status",
                "elapsed_ms", "answer_chars", "citation_count", "requested_at",
            ])
            for rnd in range(1, args.rounds + 1):
                for seq, item in enumerate(queries, start=1):
                    body = {
                        "query": item["question"],
                        "collection_name": args.collection,
                        "input_mode": "text",
                    }
                    requested_at = datetime.now().astimezone().isoformat(timespec="seconds")
                    start = time.monotonic()
                    log_id = ""
                    answer_chars = 0
                    citation_count = 0
                    try:
                        resp = client.post("/api/query/", json=body)
                        status = resp.status_code
                        if status == 200:
                            payload = resp.json()
                            log_id = payload.get("log_id") or ""
                            answer_chars = len(payload.get("answer") or "")
                            citation_count = len(payload.get("citations") or [])
                        else:
                            failed += 1
                    except Exception as exc:  # 타임아웃·연결 오류도 증빙에 남긴다
                        status = f"ERROR:{type(exc).__name__}"
                        failed += 1
                    elapsed_ms = (time.monotonic() - start) * 1000
                    elapsed_all.append(elapsed_ms)
                    writer.writerow([
                        rnd, seq, item["query_key"], log_id, status,
                        round(elapsed_ms, 1), answer_chars, citation_count, requested_at,
                    ])
                    fp.flush()
                    done += 1
                    if done % 10 == 0 or done == total:
                        avg = sum(elapsed_all) / len(elapsed_all)
                        print(
                            f"[{done}/{total}] 회차 {rnd} · 평균 {avg:.0f}ms · 실패 {failed}",
                            flush=True,
                        )
                    if args.sleep:
                        time.sleep(args.sleep)

    finished_at = datetime.now().astimezone()
    summary = {
        "user_id": args.user,
        "collection": args.collection,
        "queryset": str(args.queries),
        "query_count": len(queries),
        "rounds": args.rounds,
        "total_requests": total,
        "failed": failed,
        "started_at": started_at.isoformat(timespec="seconds"),
        "finished_at": finished_at.isoformat(timespec="seconds"),
        "avg_elapsed_ms": round(sum(elapsed_all) / len(elapsed_all), 1) if elapsed_all else None,
        "min_elapsed_ms": round(min(elapsed_all), 1) if elapsed_all else None,
        "max_elapsed_ms": round(max(elapsed_all), 1) if elapsed_all else None,
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
