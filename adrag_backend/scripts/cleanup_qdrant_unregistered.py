"""Qdrant 미등록 데이터 정리 — DB에 없는 컬렉션·문서 포인트 삭제 (2026.12.01(sooyeon.choi) 추가 - DB 재생성 후 Qdrant 정리 절차).

dev DB를 새로 만든 뒤 예전 Qdrant 포인트가 검색에 섞일 때 수동으로 실행한다(규칙은 app/services/qdrant_unregistered_cleanup.py).
dev 컨테이너는 빈 DB로 기동하면 init_database.py가 같은 정리를 자동으로 한다(DEV_RESET_QDRANT_ON_FRESH_DB=true).
- DB 이름이 _dev로 끝날 때만, 적재 작업이 대기·실행 중이 아닐 때만 실행한다.
- 기본은 읽기 전용(미리보기). --apply일 때만 삭제한다.
- 2026.12.01(sooyeon.choi) 추가 - 운영 DB는 --database에 실제 DB 이름을 그대로 적었을 때만 실행한다(다르면 거부).
  운영 절차(스냅샷 백업 포함): docs/design/운영_Qdrant_미등록데이터_정리_절차_v1.0.md

사용법 (WSL, dev 컨테이너 안에서 — 컨테이너 환경의 QDRANT_HOST·POSTGRES_HOST를 그대로 쓴다)
    docker exec -w /app rag-backend-dev python scripts/cleanup_qdrant_unregistered.py            # 지울 대상 확인
    docker exec -w /app rag-backend-dev python scripts/cleanup_qdrant_unregistered.py --apply    # 삭제
운영 (WAS)
    sudo docker exec chatbot_backend python scripts/cleanup_qdrant_unregistered.py --database <운영 DB 이름> [--apply]
로컬 Python(adrag_backend 폴더)으로 실행할 때는 QDRANT_HOST=localhost를 앞에 붙인다(.env 값은 컨테이너 서비스 이름).
출력에는 컬렉션 이름·document_id·건수만 쓴다(서버 주소 미출력).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main() -> int:
    parser = argparse.ArgumentParser(description="Qdrant 미등록 데이터 정리(기본 읽기 전용)")
    parser.add_argument("--apply", action="store_true", help="삭제 실행")
    # 2026.12.01(sooyeon.choi) 추가 - 운영 DB 실행 확인(실제 DB 이름과 같아야 함)
    parser.add_argument("--database", default=None, help="운영 DB에서 실행할 때 그 DB 이름(_dev DB는 생략)")
    args = parser.parse_args()

    from qdrant_client import QdrantClient

    from app.core.config import get_settings
    from app.repositories.database import get_database_manager
    from app.services.qdrant_unregistered_cleanup import cleanup_unregistered

    settings = get_settings()
    client = QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port)
    result, plan, message = cleanup_unregistered(get_database_manager(), client, apply=args.apply,
                                                 allowed_database=args.database)
    for line in plan.describe() if plan else []:
        print(line)
    print(f"\n[{result}] {message}")
    return 1 if result == "refused" else 0


if __name__ == "__main__":
    sys.exit(main())
